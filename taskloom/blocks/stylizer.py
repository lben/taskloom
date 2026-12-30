"""Table Stylizer (reports.table_stylizer): a table as HTML for an email, styled by its settings and rules.

Each setting is checked here, key by key, against a fixed list of values, so none becomes HTML or CSS of its own;
report.styled_table writes the table over Taskloom's own look (report.TABLE_LOOK), every cell's style inline. Rules
run as SQL conditions through Check Table's code, on the rows shown, with their values as the cells show them; a colour
scale blends each cell's fill here by its number as shown. Totals rows are worked out here over every row, from the
values as the cells show them, in exact decimals."""

from __future__ import annotations

import json
import math
import re
import string
from collections import Counter
from contextlib import closing
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from pathlib import Path

import duckdb
import polars as pl

from ..block import Block, fields, ports, setting_label
from ..config import _load_yaml
from ..engine import Failed
from ..params import without_comments, written
from ..report import (DATE_CODES, DATE_FORMATS, FONTS, LINES, MARKS, NUMBER_SPEC, SIDES, Html, cell_text,
                      shown_number, styled_table)
from .check_table import ROW, _q, condition, in_range, missing, not_checkable, one_of
from .data import _sql_literal

# The settings below take no {{placeholders}}, so Validate sees every value.
_FIRST_ROWS = fields.Int(required=False, minimum=1, maximum=10_000_000, label="Only the first N rows", help=(
    "Show only this many rows, the first ones, with a note saying how many there are (empty: every row)."),
    examples=["50", "100", "500"])
_EMPTY_TEXT = fields.Text(default="no rows", label="If the table is empty, show", help=(
    "The text shown in place of the rows when the table has none."), examples=["no rows", "Nothing to report today"])
_FIRST_ROWS.template = _EMPTY_TEXT.template = False


# --- what Validate allows: each check gives why a value is refused, or None -----------------------------------------

def _as_written(v) -> str:
    """A setting's value or name as the flow file has it (true, null, [rows, 1]), a text as it is."""
    return v if isinstance(v, str) else written(v)


def _quoted(v) -> str:
    """_as_written, a text in quotes."""
    return repr(v) if isinstance(v, str) else written(v)


def _whole(low: int, high: int):
    def check(v):
        if type(v) is not int or not low <= v <= high:  # (a bool is not a number)
            return f"{_quoted(v)} is not a whole number from {low} to {high}"
    return check


def _one_of(*options: str):
    def check(v):
        if not isinstance(v, str) or v not in options:
            return f"{_quoted(v)} is not one of {', '.join(options)}"
    return check


def _bool(v):
    if type(v) is not bool:
        return f"{_quoted(v)} is not true or false"


def _text(v):
    if not isinstance(v, str):
        return f"{written(v)} is not a text"


def _is_number(v) -> bool:
    return type(v) is int or type(v) is float and math.isfinite(v)  # (math.isfinite fails on an int past any float)


def _colour(v):
    if not (isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
        return f"{_quoted(v)} is not a colour: write #rrggbb"


def _fill(v):
    if v != "none" and _colour(v):
        return f"{_quoted(v)} is not a colour: write #rrggbb or none"


def _spacing(v):
    if not (_is_number(v) and 0 <= v <= 20 and round(v, 1) == v):
        return f"{_quoted(v)} is not a number from 0 to 20 with at most one decimal"


_TYPED_FONT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}")


def _font(v):
    if isinstance(v, str) and (v in FONTS or _TYPED_FONT.fullmatch(v) and not re.match(r"system-ui$|ui-", v, re.I)):
        return None
    return (f"{_quoted(v)} is not a font from the list ({', '.join(FONTS)}) nor a name of up to 40 letters, digits, "
            "spaces and hyphens (not system-ui nor ui-...)")


def _map_problems(value, keys: dict) -> list[str]:
    """What is wrong in a map of settings, key by key, as `keys` ({key: its check}) allows them."""
    if not isinstance(value, dict):
        return [f"{_quoted(value)} is not a map of settings"]
    found = []
    for key, v in value.items():
        if key not in keys:
            found.append(f"unknown setting {_quoted(key)}")
        elif (why := keys[key](v)) is not None:
            found.append(f"{key}: {why}")
    return found


_BORDER = {"width": _whole(0, 8), "style": _one_of("solid", "dashed", "dotted", "double"), "color": _colour}


def _border(v):
    found = _map_problems(v, _BORDER) or [f"{key}: missing (a border has a width, a style and a colour)"
                                          for key in _BORDER if key not in v]
    return "; ".join(found) or None


def _side(v):
    return None if v == "none" else _border(v)


def _names(v, least: int = 0):
    if not (isinstance(v, list) and all(isinstance(n, str) for n in v) and len(v) >= least):
        return f"{_quoted(v)} is not a list of column names" + (", at least one" if least else "")
    twice = sorted({n for n in v if v.count(n) > 1})
    if twice:
        return f"{', '.join(twice)} named more than once"


def _number_spec(text: str, spec: str):
    found = NUMBER_SPEC.fullmatch(spec)
    if not found:
        return f"{text!r}: {spec!r} is not a number format"
    if found["type"] not in ("", *"fFeEgG%d"):
        return f"{text!r}: the type {found['type']!r} is not offered: write f, F, e, E, g, G, % or d, or none"
    if int(found["precision"] or 0) > 10 or int(found["width"] or 0) > 40 or found["type"] == "d" and found[
            "precision"]:
        return f"{text!r}: at most 10 decimals (d none) and a width of at most 40"
    try:  # (Python's own format() says what else it refuses, e.g. z with d)
        cell_text(-1.5, {"number": {"format": "custom", "custom": "{:" + spec + "}"}})
    except ValueError as e:
        return f"{text!r}: {e}"


def _date_spec(text: str, spec: str):
    for code in re.findall("%(.?)", spec, re.S):
        if code not in DATE_CODES:
            return (f"{text!r}: %{code} is not one of the codes allowed, %{' %'.join(DATE_CODES)}, the ones that give "
                    "the same text on Windows, Linux and macOS")


def _custom_check(spec_problem):
    """A custom format's check: one {:...} field with text around it (no name or index, no ! conversion, no field
    inside it), its spec as spec_problem says."""
    def check(text):
        if not isinstance(text, str):
            return f"{written(text)} is not a text"
        try:
            found = [(name, spec, conversion) for _, name, spec, conversion in string.Formatter().parse(text)
                     if name is not None]
        except ValueError as e:
            return f"{text!r}: {e} (a brace of the text is written twice: {{{{ or }}}})"
        if len(found) != 1:
            return f"{text!r} has {len(found)} fields: write one, e.g. {{:,.2f}}"
        [(name, spec, conversion)] = found
        if name or conversion or "{" in spec:
            return f"{text!r}: write the field as {{:...}}, with no name or index, no !conversion and no field in it"
        return spec_problem(text, spec)
    return check


DATES = (*DATE_FORMATS, "custom")
_NUMBER = {"format": _one_of("general", "number", "currency", "percent", "date", "text", "custom"),
           "decimals": _whole(0, 10), "rounding": _one_of("round", "cut"), "thousands": _bool,
           "marks": _one_of(*MARKS), "symbol": lambda v: _text(v) or (
               None if 1 <= len(v) <= 8 else f"{v!r} is not 1 to 8 characters"),
           "symbol_at": _one_of("before", "after"), "negatives": _one_of("minus", "brackets"), "negatives_red": _bool,
           "percent": _one_of("fraction", "hundred"), "date": _one_of(*DATES), "time": _bool,
           "custom": _custom_check(_number_spec), "date_custom": _custom_check(_date_spec)}
_LOOK = {"font": _font, "size": _whole(6, 72), "letter_spacing": _spacing, "color": _colour, "fill": _fill,
         "bold": _bool, "italic": _bool, "line": _one_of(*LINES),
         "case": _one_of("as_typed", "upper", "lower", "capitalize"), "line_height": _whole(8, 100),
         "align": _one_of("left", "center", "right"), "valign": _one_of("top", "middle", "bottom"),
         **{f"padding_{side}": _whole(0, 50) for side in SIDES}, "border": _border,
         **{f"border_{side}": _side for side in SIDES}}
_LEVELS = {"table": {**_LOOK, "borders": _one_of("grid", "rows", "outside", "none"),
                     "cell_space": _whole(0, 20), "width": _one_of("fit", "full"),
                     "position": _one_of("left", "center")},
           "header": _LOOK, "body": _LOOK, "stripes": {"fill": _fill}, "totals": {**_LOOK, "line_above": _bool}}
# The Table look in Settings: this computer's look of every table Taskloom writes, over Taskloom's own and under a
# Table Stylizer's settings, at the scopes it has (TS-17). Its file is the Taskloom folder's.
LOOK_FILE = "table-look.yaml"
LOOK_SCOPES = ("table", "header", "body", "stripes")


def look_problems(look: dict) -> list[str]:
    """What a Table look holds that the Stylizer refuses at its scopes, each naming the setting ([]: nothing)."""
    problems = [f"unknown key {_quoted(key)} (the keys are {', '.join(LOOK_SCOPES)})" for key in look
                if key not in LOOK_SCOPES]
    return problems + [f"{scope}: {why}" for scope in LOOK_SCOPES if look.get(scope) is not None
                       for why in _map_problems(look[scope], _LEVELS[scope])]


def table_look(home) -> dict:
    """The Table look in Settings: {scope: its settings} for each scope it sets ({}: Taskloom's own look). A value the
    Stylizer refuses there raises ValueError naming the file and the setting."""
    path = home.root / LOOK_FILE
    look = _load_yaml(path)
    problems = look_problems(look)
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return {scope: look[scope] for scope in LOOK_SCOPES if look.get(scope)}


_COLUMN = {**{k: v for k, v in _LOOK.items() if k not in ("padding_top", "padding_bottom")}, "header": _text,
           "show": _bool, "width": _whole(1, 2000), "wrap": _one_of("wrap", "one_line"),
           "number": lambda v: "; ".join(_map_problems(v, _NUMBER)) or None}


# --- rules ----------------------------------------------------------------------------------------------------------

def _sql_value(v) -> str:
    return repr(v) if _is_number(v) else _sql_literal(v)


def _range(low: str | None, high: str | None):
    """The line of a rule whose number `low` (a or b) is its lower end and `high` its upper end (None: none), each end
    included when the rule ticks it."""
    def line(c: str, rule: dict) -> str:
        ends, included = zip(*[(None, False) if key is None else (_sql_value(rule[key]), bool(rule.get(f"{key}_in")))
                                for key in (low, high)])
        return in_range(c, *ends, *included)
    return line


# A rule's SQL line on one column (its name quoted), from what the rule picks, by Check Table's own builders (an empty
# cell: null, or a text of only spaces, as Check Table counts it with "Count empty text as missing"); the values the
# kind needs.
_LINES = {
    "above": (_range("a", None), ("a",)),
    "below": (_range(None, "a"), ("a",)),
    "between": (_range("a", "b"), ("a", "b")),
    "equal_to": (lambda c, rule: f"{c} = {_sql_value(rule['a'])}", ("a",)),
    "is_empty": (lambda c, rule: missing(c, True), ()),
    "is_not_empty": (lambda c, rule: f"NOT ({missing(c, True)})", ()),
    "is_one_of": (lambda c, rule: one_of(c, [_sql_value(v) for v in rule["values"]]), ("values",)),
    "sql": (lambda c, rule: rule["sql"], ("sql",)),
}
_CHANGES = ("fill", "color", "bold", "italic", "line")  # what a rule changes on a cell
SCALE = "colour_scale"  # the kind that is no condition: a colour scale blends its column's fills (TS-16)
EXCEL_SCALE = ("#f8696b", "#ffeb84", "#63be7b")  # Excel's red, yellow and green
SCALE_PLACES = ("low", "mid", "high")
_NEEDS = {**{kind: needs for kind, (_, needs) in _LINES.items()}, SCALE: ("colours",)}  # the values each kind needs
_SCALE_KEYS = ("columns", "row", "kind", "colours", *SCALE_PLACES)  # what a colour scale holds (row: never true)


def _scale_colours(v):
    if not (isinstance(v, list) and 2 <= len(v) <= 3):
        return f"{_quoted(v)} is not a list of 2 or 3 colours"
    return next((why for why in map(_colour, v) if why), None)


_RULE = {"columns": lambda v: _names(v, least=1), "row": _bool, "kind": _one_of(*_LINES, SCALE),
         "a": lambda v: None if _is_number(v) or isinstance(v, str) else f"{_quoted(v)} is not a number or a text",
         "a_in": _bool, "b": lambda v: None if _is_number(v) else f"{_quoted(v)} is not a number", "b_in": _bool,
         "values": lambda v: None if isinstance(v, list) and v and all(_is_number(x) or isinstance(x, str) for x in v)
         else f"{_quoted(v)} is not a list of numbers or texts, at least one",
         "sql": _text, **{key: _LOOK[key] for key in _CHANGES}, "colours": _scale_colours,
         **{key: lambda v: None if v is None or _is_number(v) else f"{_quoted(v)} is not a number"
            for key in SCALE_PLACES}}


def _rule_problems(rule) -> list[str]:
    found = _map_problems(rule, _RULE)
    if found:
        return found
    found = [f"{key}: missing" for key in ("columns", "kind") if key not in rule]
    needs = _NEEDS[rule["kind"]] if "kind" in rule else ()
    found += [f"{key}: missing" for key in needs if key not in rule]
    if found:
        return found
    kind = rule["kind"]
    if kind == SCALE:
        return _scale_problems(rule)
    if kind in ("above", "below", "between"):
        found = [f"{key}: {_quoted(rule[key])} is not a number" for key in needs if not _is_number(rule[key])]
        if kind == "between" and not found and rule["a"] > rule["b"]:
            found.append(f"a ({written(rule['a'])}) is above b ({written(rule['b'])})")
    elif kind in ("equal_to", "is_one_of"):  # (a blank value would match empty cells, which only is_empty matches)
        values = rule["values"] if kind == "is_one_of" else [rule["a"]]
        blank = [v for v in values if isinstance(v, str) and not v.strip()]
        if blank:
            found.append(f'{needs[0]}: {blank[0]!r} is blank: to style empty cells, use "is empty"')
    elif kind == "sql" and not without_comments(rule["sql"]).strip():
        found.append("sql: the condition is blank or only comments: write one, e.g. \"amount\" > 10")
    elif kind == "sql" and _statements(rule["sql"]) > 1:
        found.append("sql: DuckDB reads it as more than one statement: a condition is one expression, with no ; "
                     "ending it")
    return found


def _scale_problems(rule: dict) -> list[str]:
    """What a colour scale cannot run with, rather than guess: it fills each cell of one column by that cell's number,
    its typed lowest not above its typed highest, its typed middle between them; and what it would ignore: another
    kind's setting, or a typed middle with 2 colours."""
    found = [f"unknown setting {key!r}" for key in rule if key not in _SCALE_KEYS]
    if len(rule["columns"]) > 1:
        found.append("columns: a colour scale is on one column: write one")
    if rule.get("row"):
        found.append("row: a colour scale fills each cell by its own number, never the whole row")
    low, mid, high = (rule.get(key) for key in SCALE_PLACES)
    if low is not None and high is not None and low > high:
        found.append(f"low ({written(low)}) is above high ({written(high)})")
    if mid is not None and (low is not None and mid < low or high is not None and mid > high):
        found.append(f"mid ({written(mid)}) is outside the typed low and high")
    if mid is not None and len(rule["colours"]) == 2:
        found.append("mid: a scale of 2 colours has no middle: take mid away, or give it 3 colours")
    return found


def _query(line: str) -> str:
    """The query that finds the rows whose values meet a rule's line, in the table the rules load (rule_results)."""
    return f"SELECT {ROW} FROM shown WHERE {condition(line, True)}"


def _statements(line: str) -> int:
    """How many statements DuckDB reads in a line's query (1 when it cannot read it: the run says why)."""
    try:
        return len(duckdb.extract_statements(_query(line)))
    except duckdb.Error:
        return 1


def _subquery(line: str) -> bool:
    """Whether DuckDB reads a subquery in a line, by which it may read other rows than the row it tests (DuckDB's own
    parse, json_serialize_sql, built into its wheel; a line it cannot read: False, the run says why)."""
    with closing(duckdb.connect()) as con:
        parsed = con.execute("SELECT json_serialize_sql(?)", [_query(line)]).fetchone()[0]
    classes = []
    json.loads(parsed, object_hook=lambda node: classes.append(node.get("class")) or node)
    return "SUBQUERY" in classes


def _where(n: int, rule: dict) -> str:
    """The rule as Validate's and the run's lines name it: its number, and its kind when it has one."""
    kind = rule.get("kind")
    return f"Rules: rule {n}" if kind is None else f"Rules: rule {n} ({_as_written(kind)})"


def rule_results(shown: pl.DataFrame, rules: list[dict], workdir: Path) -> list[dict]:
    """For each rule, {column: the rows (from 0) whose value there meets it}, as DuckDB works it out on the rows'
    values (`shown`, written to a Parquet file in `workdir`), with Check Table's conditions (a colour scale, no
    condition: {}). A rule sees only its table: the values loaded, DuckDB reads and writes no file and no network, its
    configuration locked."""
    if ROW in shown.columns:
        raise Failed(f"the table has a column named {ROW}, the name DuckDB gives a row's number in the table's file, "
                     "by which the rules number the rows: rename it first (e.g. in a DuckDB SQL block)")
    workdir.mkdir(exist_ok=True)
    shown.write_parquet(workdir / "shown.parquet")
    results = []
    with closing(duckdb.connect()) as con:
        con.execute(f"CREATE TABLE shown AS SELECT *, {ROW} FROM read_parquet("
                    f"{_sql_literal(str(workdir / 'shown.parquet'))})")
        con.execute("SET enable_external_access = false; SET lock_configuration = true")
        for n, rule in enumerate(rules, 1):
            met = {}
            for column in rule["columns"] if rule["kind"] != SCALE else ():
                line = _LINES[rule["kind"]][0](_q(column), rule)
                try:
                    found = con.execute(_query(line)).fetchall()
                except duckdb.Error as e:
                    raise Failed(f"{_where(n, rule)} on {_q(column)}: {not_checkable(line, e)}") from None
                met[column] = {row for (row,) in found}
            results.append(met)
    return results


def shown_values(frame: pl.DataFrame, columns: dict) -> pl.DataFrame:
    """The rows as their cells show them, the table the rules test: a number column holds the numbers its cells show,
    rounded or cut by its format (report.shown_number); other columns hold their own values. A column whose numbers
    all show as they are is left as it is, so a rule there gives Check Table's answer to the last digit (a whole
    number past 2**53 too)."""
    shown = []
    for name, dtype in frame.schema.items():
        if dtype.is_numeric():
            stored = frame[name].to_list()
            numbers = [v if v is None else shown_number(v, columns.get(name, {})) for v in stored]
            if numbers != stored:
                shown.append(pl.Series(name, [v if v is None else float(v) for v in numbers], dtype=pl.Float64))
    return frame.with_columns(shown)


def _marks(frame: pl.DataFrame, settings: dict, workdir: Path, every: pl.LazyFrame | None = None) -> dict:
    """{(row, column): what the rules met there change}, the lower rule winning; a whole-row rule's on every cell; a
    colour scale's fill on each cell of its column holding a number, its ends and middle of `every`, the rows the table
    shows (None: `frame`'s)."""
    marks, rules = {}, settings["rules"]
    results = rule_results(shown_values(frame, settings["columns"]), rules, workdir)
    for n, (rule, met) in enumerate(zip(rules, results), 1):
        if rule["kind"] == SCALE:
            for row, fill in _scale_fills(n, rule, frame, settings["columns"], every).items():
                marks.setdefault((row, rule["columns"][0]), {})["fill"] = fill
            continue
        look = {key: rule[key] for key in _CHANGES if key in rule}
        for column, rows in met.items():
            for row in rows:
                for name in frame.columns if rule.get("row") else [column]:
                    marks.setdefault((row, name), {}).update(look)
    return marks


# --- colour scales (TS-16) -------------------------------------------------------------------------------------------

def scale_places(rule: dict) -> tuple[str, ...]:
    """Where a colour scale's colours are: its lowest and highest, and with 3 colours its middle."""
    return SCALE_PLACES if len(rule["colours"]) == 3 else ("low", "high")


def scale_points(rule: dict, values: list[Decimal]) -> list[Decimal]:
    """A colour scale's lowest, (middle,) highest, in exact decimals: each typed, else of `values` (its column's
    numbers as shown): their lowest, median (of an even count the mean of the two middle ones) and highest; [] when
    there are no values."""
    def point(key):
        if rule.get(key) is not None:
            return Decimal(repr(rule[key]))
        return min(values) if key == "low" else max(values) if key == "high" else _percentile(sorted(values), 50)

    return [point(key) for key in scale_places(rule)] if values else []


def scale_ends(rows: pl.LazyFrame, rule: dict, columns: dict) -> list[Decimal]:
    """A colour scale's points (scale_points) of `rows`, the rows the table shows, by its column's numbers as shown
    (one not finite, as NaN: not counted)."""
    name = rule["columns"][0]
    values = _as_shown(rows.select(name).collect()[name], columns.get(name, {}), "number")[0]
    return scale_points(rule, [v for v in values if v.is_finite()])


def blend(colours: list[str], points: list[Decimal], v: Decimal) -> str:
    """The fill a colour scale gives the number v: at or below its lowest point the lowest colour, at or above its
    highest the highest (every number the same: the lowest); -inf the lowest colour, inf and nan the highest (past
    every number, as DuckDB orders them), with no points too; else blended in RGB between the colours of the points
    around it (at or below the middle, the lowest and the middle), each channel rounded half up; #rrggbb."""
    if not v.is_finite():
        return (colours[0] if v == Decimal("-Infinity") else colours[-1]).lower()
    if v <= points[0] or v >= points[-1]:
        return (colours[0] if v <= points[0] else colours[-1]).lower()
    i = 0 if len(points) == 2 or v <= points[1] else 1
    t = Fraction(v - points[i]) / Fraction(points[i + 1] - points[i])
    a, b = ([int(c[k:k + 2], 16) for k in (1, 3, 5)] for c in colours[i:i + 2])
    return "#" + "".join(f"{math.floor(x + (y - x) * t + Fraction(1, 2)):02x}" for x, y in zip(a, b))


def _scale_fills(n: int, rule: dict, frame: pl.DataFrame, columns: dict, every: pl.LazyFrame | None) -> dict:
    """{row: its fill} of a colour scale (rule n) on the cells of `frame` holding a number (an empty cell: none; nan,
    inf and -inf their ends' colours, with no finite number too), its points of `every`, the rows the table shows
    (None: of `frame`)."""
    name = rule["columns"][0]
    kind = column_kind(frame.schema[name])
    if kind != "number":
        raise Failed(f"{_where(n, rule)} on {_q(name)}: a colour scale blends numbers, and this column holds {kind}: "
                     "pick a column of numbers, or make it one first (e.g. in a DuckDB SQL block)")
    column = columns.get(name, {})
    points = scale_ends(frame.lazy() if every is None else every, rule, columns)
    shown = [None if v is None else shown_number(v, column) for v in frame[name].to_list()]
    return {row: blend(rule["colours"], points, v) for row, v in enumerate(shown)
            if v is not None and (points or not v.is_finite())}


def worked_out_column(column: dict, dtype, count: bool = False) -> dict:
    """The settings a number worked out of a column's values shows by (a total; a colour scale's lowest, median and
    highest): a count's, a whole number (the column's thousands and marks kept); else the column's, a column of whole
    numbers with no format set showing a whole number."""
    number = column.get("number", {})
    if count:
        return {"number": {key: number[key] for key in ("thousands", "marks") if key in number}}
    if dtype.is_integer() and "format" not in number:
        return {**column, "number": {**number, "decimals": 0}}
    return column


# --- totals rows (TS-15) --------------------------------------------------------------------------------------------

# The metrics a totals cell offers, by its column's kind (any column holding no numbers nor dates: text).
METRICS = {"number": ("sum", "average", "median", "minimum", "maximum", "range", "count", "count_distinct",
                      "count_empty", "most_common", "standard_deviation", "variance", "percentile"),
           "date": ("earliest", "latest", "count", "count_distinct", "count_empty", "most_common"),
           "text": ("count", "count_distinct", "count_empty", "most_common")}
ALL_METRICS = tuple(dict.fromkeys(m for kind in METRICS.values() for m in kind))
COUNTS = ("count", "count_distinct", "count_empty")  # (shown as whole numbers, in any column)
_TOTAL = {"metric": _one_of(*ALL_METRICS),
          "p": lambda v: None if _is_number(v) and 0 <= v <= 100 else f"{_quoted(v)} is not a number from 0 to 100",
          "text": _text}


def column_kind(dtype) -> str:
    return "number" if dtype.is_numeric() else "date" if dtype.is_temporal() else "text"


def _total_problems(cell) -> list[str]:
    found = _map_problems(cell, _TOTAL)
    if found or ("metric" in cell) == ("text" in cell):
        return found or ["write a metric or a text, one of them"]
    if (cell.get("metric") == "percentile") != ("p" in cell):
        return ["p: Percentile takes a number from 0 to 100, and only Percentile takes one"]
    return []


def _totals_problems(rows) -> list[str]:
    if not isinstance(rows, list):
        return [f"{_quoted(rows)} is not a list of totals rows"]
    found = []
    for k, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            found.append(f"row {k}: {_quoted(row)} is not a map of the columns' names to their cells")
            continue
        found += [f"row {k}: {written(name)} is not a column name: write it as a text" for name in row
                  if not isinstance(name, str)]
        found += [f"row {k}, {_as_written(name)}: {why}" for name, cell in row.items() for why in _total_problems(cell)]
    return found


def _order(x):
    """A value's place in DuckDB's order (a number's or a date's): -inf below every number, inf above, nan above them
    all, every nan one value."""
    nan = x != x
    return nan, 0 if nan else x


def _percentile(xs: list, p) -> Decimal:
    """As Excel's PERCENTILE.INC of the values `xs`, sorted in DuckDB's order: at place p x (n - 1), on a value that
    value, else between the two nearest ones as DuckDB's quantile_cont (low x (1 - f) + high x f: inf and nan as
    IEEE)."""
    h = Decimal(repr(p)) / 100 * (len(xs) - 1)
    lo, f = int(h), h - int(h)
    return xs[lo] if f == 0 else xs[lo] * (1 - f) + xs[lo + 1] * f


def _metric(cell: dict, values: list, keys: list, empty: int):
    """A metric of a column's values as shown (empty cells left out: `empty` of them), each showing as its key; None:
    nothing to show (a metric of no values, but Sum and the counts; standard deviation and variance of one)."""
    metric, n = cell["metric"], len(values)
    counts = {"count": n, "count_empty": empty, "count_distinct": len(set(keys))}
    if metric in counts or not values:
        return counts.get(metric, Decimal(0) if metric == "sum" else None)
    if metric == "most_common":  # (a tie: the value first in the table, as Excel's MODE)
        seen = Counter(keys)
        return values[keys.index(max(seen, key=seen.get))]
    if metric in ("minimum", "earliest"):
        return min(values, key=_order)
    if metric in ("maximum", "latest", "range"):
        highest = max(values, key=_order)
        return highest - min(values, key=_order) if metric == "range" else highest
    total = sum(values, Decimal(0))
    if metric in ("sum", "average"):
        return total if metric == "sum" else total / n
    if metric in ("median", "percentile"):
        return _percentile(sorted(values, key=_order), cell.get("p", 50))
    if n < 2:  # (of a sample, as Excel's STDEV.S and VAR.S: two values at least)
        return None
    mean = total / n
    variance = sum(((x - mean) ** 2 for x in values), Decimal(0)) / (n - 1)
    return variance.sqrt() if metric == "standard_deviation" else variance


def _as_shown(series: pl.Series, column: dict, kind: str) -> tuple[list, list, int]:
    """(a column's values as its cells show them, a number as rounded or cut; what each shows, a number by its place
    in DuckDB's order, every nan one value; its empty cells: none, or in a text column a text of no or only spaces, as
    the rules' "is empty")."""
    values, keys, empty = [], [], 0
    for v in series.to_list():
        if v is None or kind == "text" and isinstance(v, str) and not v.strip():
            empty += 1
        elif kind == "number":
            values.append(shown_number(v, column))
            keys.append(_order(values[-1]))
        else:
            values.append(v)
            keys.append(cell_text(v, column))
    return values, keys, empty


def totals_texts(table, settings: dict, shown: list[str]) -> list[list[str]]:
    """Each totals row's cells' texts, one per column `shown`: a metric of every row of `table` (a Table), from the
    values as the cells show them; a text typed; or nothing. A count shows as a whole number, any other metric in its
    column's format (a column of whole numbers with no format set: as a whole number)."""
    rows = settings["totals_rows"]
    used = [name for name in shown if any("metric" in row.get(name, {}) for row in rows)]
    frame = table.scan().select(used).collect() if used else pl.DataFrame()
    found, texts = {}, []
    for k, row in enumerate(rows, 1):
        cells = []
        for name in shown:
            cell, column = row.get(name, {}), settings["columns"].get(name, {})
            if "metric" not in cell:
                cells.append(cell.get("text", ""))
                continue
            kind = column_kind(frame.schema[name])
            if cell["metric"] not in METRICS[kind]:
                raise Failed(f"Totals rows: row {k}, {name}: {cell['metric']} is not a metric of a {kind} column "
                             f"(its metrics: {', '.join(METRICS[kind])})")
            if name not in found:
                found[name] = _as_shown(frame[name], column, kind)
            with localcontext() as ieee:  # (inf less inf: nan, as IEEE and DuckDB, not an error)
                ieee.traps[InvalidOperation] = False
                value = _metric(cell, *found[name])
            if isinstance(value, Decimal) and not value.is_finite():  # (shown as 8a shows such a float: nan, inf)
                value = float(value)
            cells.append(cell_text(value, worked_out_column(column, frame.schema[name], cell["metric"] in COUNTS)))
        texts.append(cells)
    return texts


def _in_table(where: str, wanted, names: list[str]):
    missing = [name for name in wanted if name not in names]
    if missing:
        raise Failed(f"{where}: {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not in this table (its "
                     f"columns: {', '.join(names)})")


def _shown(settings: dict, names: list[str]) -> list[str]:
    """The columns shown, in their order: the order's first, then the others in the table's; none hidden."""
    _in_table("Columns", settings["columns"], names)
    _in_table("Order", settings["order"], names)
    for n, rule in enumerate(settings["rules"], 1):
        _in_table(_where(n, rule), rule["columns"], names)
    for k, row in enumerate(settings["totals_rows"], 1):
        _in_table(f"Totals rows: row {k}", row, names)
    ordered = settings["order"] + [name for name in names if name not in settings["order"]]
    shown = [name for name in ordered if settings["columns"].get(name, {}).get("show", True)]
    if not shown:
        raise Failed("Columns: every column is hidden: show at least one")
    return shown


class TableStylizer(Block):
    type_id = "reports.table_stylizer"
    title = "Table Stylizer"
    description = ("Gives a table as HTML for an email, styled as you set it: fonts, colours, padding and borders for "
                   "the whole table, the header row, the body, the stripes and each column; number formats; and rules "
                   "that style cells or rows by their values; totals rows under it. HTML Template and Send Email show "
                   "it as a table.")
    category = "Reports"
    table_look, table_inputs = staticmethod(table_look), ("table",)
    inputs = {"table": ports.Table()}
    outputs = {"html": ports.Any()}
    config = {
        "table": fields.Field(default={}, help=(
            "The look of the whole table: text, alignment, padding, borders, the space between cells, width and "
            "position (empty: Taskloom's own table look)."),
            examples=["{size: 15, borders: grid}", "{width: full, position: center}", "{cell_space: 4}"]),
        "header": fields.Field(default={}, help="The look of the header row (empty: as the whole table's).",
                               examples=["{fill: '#2c5d8f', color: '#ffffff', bold: true}", "{case: upper}"]),
        "body": fields.Field(default={}, help="The look of the body's rows (empty: as the whole table's).",
                             examples=["{size: 13, valign: top}", "{padding_top: 8, padding_bottom: 8}"]),
        "stripes": fields.Field(default={}, help=(
            "The fill of the 2nd, 4th, 6th... body rows (empty: Taskloom's own stripes)."),
            examples=["{fill: '#f3f6f9'}", "{fill: none}"]),
        "columns": fields.Field(default={}, help=(
            "Each column's look, header text, width, wrap and number format, by its name in the data."),
            examples=["{total: {number: {format: currency, decimals: 2}}}", "{note: {wrap: one_line}}"]),
        "order": fields.Field(default=[], help=(
            "The columns' order, by their names in the data; columns left out follow in the table's order."),
            examples=["[region, total]"]),
        "rules": fields.Field(default=[], help=(
            "Rules that style cells or whole rows whose values meet a condition, or fill a number column's cells on "
            "a colour scale of 2 or 3 colours; the lower rule wins."),
            examples=["[{columns: [total], kind: above, a: 100, fill: '#c6efce'}]"]),
        "first_rows": _FIRST_ROWS,
        "empty_text": _EMPTY_TEXT,
        "totals_rows": fields.Field(default=[], help=(
            "Rows under the table, as Excel's Total Row: in each, a column's cell shows a metric of every row (sum, "
            "average, median, a count...), worked out from the values as the cells show them, or a text you type."),
            examples=["[{region: {text: Total}, total: {metric: sum}}]", "[{total: {metric: percentile, p: 90}}]"]),
        "totals": fields.Field(default={}, label="Totals rows' look", help=(
            "The look of the totals rows (empty: bold, with a line above them; line_above: false takes the line "
            "away)."), examples=["{fill: '#f3f6f9'}", "{bold: false, line_above: false}"]),
    }

    @classmethod
    def problems(cls, config, sources, params):
        def label(key):
            return setting_label(key, cls.config[key])

        found = [f"{label(level)}: {why}" for level, keys in _LEVELS.items() for why in _map_problems(config[level], keys)]
        columns = config["columns"]
        if not isinstance(columns, dict):
            found.append(f"{label('columns')}: {_quoted(columns)} is not a map of the columns' names to their settings")
        else:
            found += [f"{label('columns')}: {written(name)} is not a column name: write it as a text"
                      for name in columns if not isinstance(name, str)]
            found += [f"{label('columns')}: {_as_written(name)}: {why}" for name, column in columns.items()
                      for why in _map_problems(column, _COLUMN)]
        if why := _names(config["order"]):
            found.append(f"{label('order')}: {why}")
        if not isinstance(config["rules"], list):
            found.append(f"{label('rules')}: {_quoted(config['rules'])} is not a list of rules")
        else:
            found += [f"{_where(n, rule if isinstance(rule, dict) else {})}: {why}"
                      for n, rule in enumerate(config["rules"], 1) for why in _rule_problems(rule)]
        return found + [f"{label('totals_rows')}: {why}" for why in _totals_problems(config["totals_rows"])]

    @classmethod
    def may_give_table(cls, config, output):
        return False  # (its HTML)

    def run(self, ctx, table):
        settings = vars(self.config)
        shown = _shown(settings, list(table.schema))
        first = settings["first_rows"]
        frame = (table.scan().head(first) if first else table.scan()).collect()
        marks = _marks(frame, settings, ctx.new_path("rules")) if settings["rules"] else {}
        totals = totals_texts(table, settings, shown)
        return {"html": Html(styled_table(frame.select(shown), settings, marks, table.num_rows, totals,
                                          table_look(ctx.home)))}


for _field in TableStylizer.config.values():
    _field.own_panel = True  # (Properties shows the Stylizer's own form: taskloom/editor/stylizer.py)
