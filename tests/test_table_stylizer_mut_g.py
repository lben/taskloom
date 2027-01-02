"""The Table Stylizer's output, its number and date formats, its Validate and its run's errors, where mutation run 1
of stage 8a found them unguarded (docs/promises/table-stylizer.yaml: TS-2, TS-3, TS-5, TS-6, TS-7, TS-10, TS-13).
Through a flow file run as `taskloom run` runs it (in this process), the Html the block gives and the email Send Email
sends with it (a local mail server), and Validate (flow.validate, as `taskloom validate` calls it).

What the tests take as given: the contract's fixed list (stage-08-schema.md, section 4) writes tags, attributes and
style properties as it names them, in lower case; Validate's message shape is the contract's (section 3:
`<block id>: <setting label>: <where>: <why>`) and a run's error for a missing column is the contract's
(`Columns: Cost is not in this table (its columns: ...)`); the defaults are the contract's (section 2: a date
2026-12-08, a custom number {:,.2f}, a custom date {:%d %b %Y, %H:%M}, as the form's box shows it greyed); "outside
only" draws the table's outline and nothing inside it; a number column's header goes right with its cells (the
approved picture 1-at-rest.png)."""

import re

import pytest

from tests.table_stylizer_output import STYLIZE, outputs, read, run_here, styled, stylizer_flow
from tests.test_table_stylizer_safety import problems

NBSP = " "
LINE = "1px solid #d5dce4"  # Taskloom's own grid line
SIDES = ("top", "right", "bottom", "left")
MARK = "#abcdef"
BASIC = 'table = pl.DataFrame({"Region": ["north east", "South", "west", "EU"], "Stores": [1234, 2, 30, 4]})'

# The contract's fixed list (section 4), as written: the tags, the attributes and a cell's style properties.
TAGS = {"table", "tr", "th", "td", "br", "p"}
ATTRIBUTES = {"cellpadding", "cellspacing", "border", "style", "width", "align", "colspan", "nowrap"}
PROPERTIES = {"background-color", "color", "font-family", "font-size", "font-weight", "font-style", "text-decoration",
              "letter-spacing", "line-height", "mso-line-height-rule", "text-align", "vertical-align",
              *(f"padding-{side}" for side in SIDES), *(f"border-{side}" for side in SIDES)}


def sides_drawn(cell) -> tuple:
    """The sides of a cell with a line, each Taskloom's own grid line; the others none."""
    assert all(cell.style[f"border-{side}"] in (LINE, "none") for side in SIDES), cell.style
    return tuple(side for side in SIDES if cell.style[f"border-{side}"] == LINE)


# --- TS-5: the HTML is written as the fixed list names it -------------------------------------------------------------

@pytest.mark.invariant("TS-5")
def test_the_html_writes_tags_attributes_and_style_properties_as_the_fixed_list_names_them(env, smtp):
    """TS-5 (the block writes only styles from a fixed list): in the Html the block gives, every tag, attribute and
    cell style property is written as the list names it, in lower case, each property with a value; with a fill, a
    line height, italic, underline and a full-width table, every property of the list is there. A line break in a
    value, written \\n or \\r\\n, is written <br> and nothing else, so the cell shows two lines."""
    code = ('table = pl.DataFrame({"Region": ["north\\r\\neast", "south\\nwest"], "Stores": [1234, 2]})')
    config = {"table": {"width": "full", "line_height": 20}, "body": {"fill": "#fafad2", "italic": True,
                                                                      "line": "underline"}}
    html, _ = outputs(env, smtp, code, config)

    assert set(re.findall(r"</?([A-Za-z]+)", html)) <= TAGS, html
    assert set(re.findall(r"\s([A-Za-z-]+)=\"", html)) <= ATTRIBUTES, html
    written = set()
    for style in re.findall(r'<t[hd] style="([^"]*)"', html):
        for part in filter(str.strip, style.split(";")):
            name, colon, value = part.partition(":")
            assert colon and value.strip(), part
            written.add(name.strip())
    assert written == PROPERTIES, sorted(written ^ PROPERTIES)
    cells = re.findall(r"<td [^>]*>(.*?)</td>", html)
    assert cells[0] == "north<br>east" and cells[2] == "south<br>west", cells
    s = read(html)
    assert s.texts() == [["north\neast", "1,234"], ["south\nwest", "2"]]


# --- TS-2: borders, stripes and a number column's header --------------------------------------------------------------

@pytest.mark.invariant("TS-2")
def test_lines_between_rows_draw_each_cells_top_and_bottom_only(env, smtp):
    """TS-2 (borders: a pattern, then width, colour and style): "lines between rows" draws a line above and below
    every cell, the header's too, and none at its left or right."""
    s = styled(env, smtp, BASIC, {"table": {"borders": "rows"}})

    assert [sides_drawn(c) for c in [*s.header, *(c for row in s.rows for c in row)]] == [("top", "bottom")] * 10


@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-7")
def test_outside_only_draws_the_tables_outline_with_one_row_and_with_none(env, smtp):
    """TS-2 (the borders pattern "outside only") and TS-7 (a table with no rows shows its header and one line): the
    line runs round the table and nowhere inside it. With one body row, that row's cells have the line below them;
    with no rows, the one "no rows" cell across the columns has it left, right and below, not above."""
    one = styled(env, smtp, 'table = pl.DataFrame({"Region": ["EU"], "Stores": [4]})',
                 {"table": {"borders": "outside"}})
    empty = styled(env, smtp, 'table = pl.DataFrame(schema={"Region": pl.Utf8, "Stores": pl.Int64})',
                   {"table": {"borders": "outside"}})

    for s in (one, empty):
        assert [sides_drawn(c) for c in s.header] == [("top", "left"), ("top", "right")]
    assert [sides_drawn(c) for c in one.rows[0]] == [("bottom", "left"), ("right", "bottom")]
    assert empty.texts() == [["no rows"]] and empty.rows[0][0].attrs.get("colspan") == "2"
    assert sides_drawn(empty.rows[0][0]) == ("right", "bottom", "left")


@pytest.mark.invariant("TS-2")
def test_stripes_set_to_none_leave_every_body_row_the_bodys_fill_and_a_number_header_goes_right(env, smtp):
    """TS-2 (stripes: their fill, or none; numbers go right unless you change it; the column gives its header cell
    alignment): with the body filled and the stripes none, the 2nd and 4th rows have the body's fill too; the header
    of the number column is aligned right, as its cells and as the approved picture shows it, the text column's left."""
    s = styled(env, smtp, BASIC, {"body": {"fill": "#fafad2"}, "stripes": {"fill": "none"}})

    assert [c.style.get("background-color") for row in s.rows for c in row] == ["#fafad2"] * 8
    assert [s.head(name).style["text-align"] for name in ("Region", "Stores")] == ["left", "right"]


# --- TS-13: number and date formats -----------------------------------------------------------------------------------

UNSET = """import datetime, decimal
table = pl.DataFrame({
    "whole": [1234, 2],
    "fraction": [1234.5, 0.5],
    "exact": pl.Series([decimal.Decimal("1234.5"), decimal.Decimal("0.5")], dtype=pl.Decimal(10, 2)),
    "day": [datetime.date(2026, 12, 8), datetime.date(2026, 1, 2)],
    "at": [datetime.datetime(2026, 12, 8, 14, 30), datetime.datetime(2026, 1, 2, 9, 5)],
    "ok": [True, False],
})"""


@pytest.mark.invariant("TS-13")
def test_with_no_format_set_numbers_dates_times_and_true_or_false_show_as_the_guide_says(env, smtp):
    """The guide's Number and date formats: with none set, whole numbers show as 1,234, other numbers (a Decimal too)
    with 2 decimals and a thousands separator, dates as 2026-12-08, with HH:MM when there is a time, and true or false
    as yes or no."""
    s = styled(env, smtp, UNSET)

    assert s.texts() == [["1,234", "1,234.50", "1,234.50", "2026-12-08", "2026-12-08 14:30", "yes"],
                         ["2", "0.50", "0.50", "2026-01-02", "2026-01-02 09:05", "no"]]


PARTLY = """import datetime
table = pl.DataFrame({
    "day": [datetime.date(2026, 12, 8), datetime.date(2026, 1, 2)],
    "at": [datetime.datetime(2026, 12, 8, 14, 30), datetime.datetime(2026, 1, 2, 9, 5)],
    "hours": [datetime.date(2026, 12, 8), datetime.date(2026, 1, 2)],
    "custom": [1234.5, 0.125],
    "as_text": [1234.5, 0.5],
    "money": [1234.5, 2.25],
    "small": [0.0, 0.5],
    "whole": [1234.6, 2.5],
    "sci": [1234.5, 0.000123],
    "pct": [95.5, 50.0],
})"""
PARTLY_FORMATS = {
    "day": {"format": "date"},
    "at": {"format": "date", "date": "custom"},
    "hours": {"format": "date", "date": "custom", "date_custom": "{:%H:%M %I %p}"},
    "custom": {"format": "custom"},
    "as_text": {"format": "text"},
    "money": {"format": "currency", "decimals": 0},
    "small": {"format": "currency", "negatives": "brackets"},
    "whole": {"format": "custom", "custom": "{:,d}"},
    "sci": {"format": "custom", "custom": "{:.2E}"},
    "pct": {"format": "percent", "percent": "hundred", "decimals": 1},
}


@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-3")
def test_each_format_shows_its_defaults_where_left_unset_and_its_settings_where_set(env, smtp):
    """TS-13 and the contract's defaults: Date with no date picked shows 2026-12-08; a custom date with no format
    written shows as {:%d %b %Y, %H:%M}; Python's %H, %I and %p on a date with no time show midnight; a custom number
    with no format written shows as {:,.2f} (rounded half up on the number as written: 0.125 shows 0.13); Text shows
    the value as it is; a currency with no symbol has $, with 0 decimals none; zero and a half are not negatives, so
    not in brackets; d rounds to a whole number first; {:.2E} writes an exponent of two digits, as Python does; a
    percent of values already 0 to 100 shows 95.5 %, and a rule above 90 tests 95.5, the number shown (TS-3)."""
    config = {"columns": {name: {"number": number} for name, number in PARTLY_FORMATS.items()},
              "rules": [{"columns": ["pct"], "kind": "above", "a": 90, "fill": MARK}]}
    s = styled(env, smtp, PARTLY, config)

    assert [[c.replace(NBSP, " ") for c in row] for row in s.texts()] == [
        ["2026-12-08", "08 Dec 2026, 14:30", "00:00 12 AM", "1,234.50", "1234.5", "$1,235", "$0.00", "1,235",
         "1.23E+03", "95.5 %"],
        ["2026-01-02", "02 Jan 2026, 09:05", "00:00 12 AM", "0.13", "0.5", "$2", "$0.50", "3", "1.23E-04",
         "50.0 %"]]
    assert [c.style.get("background-color") == MARK for c in s.column("pct")] == [True, False]


# --- TS-6, TS-13: what Validate refuses, in its words -----------------------------------------------------------------

def custom(spec: str, key: str = "custom") -> dict:
    return {"columns": {"Stores": {"number": {"format": "date" if key == "date_custom" else "custom",
                                              **({"date": "custom"} if key == "date_custom" else {}), key: spec}}}}


def rule(**keys) -> dict:
    return {"rules": [{"fill": MARK, **keys}]}


CUSTOM = "stylize: Columns: Stores: number: custom: "
DATE = "stylize: Columns: Stores: number: date_custom: "
CODES = ("is not one of the codes allowed, %Y %y %m %d %H %I %M %S %p %B %b %A %a %j %%, the ones that give the same text "
         "on Windows, Linux and macOS")
SIZES = "at most 10 decimals (d none) and a width of at most 40"
# id: (the settings, the error lines expected: each one exact (a text), or (for a rule that has no kind to name) its
# start, then each part after a ": ", the last part ending the line)
REFUSED = {
    "rules not a list": ({"rules": "every row"}, ["stylize: Rules: 'every row' is not a list of rules"]),
    "a rule not a map": ({"rules": ["above 5"]}, [("stylize: Rules: rule 1", "'above 5' is not a map of settings")]),
    "a rule with no kind": (rule(columns=["Stores"]), [("stylize: Rules: rule 1", "kind: missing")]),
    "a rule with neither columns nor its value": (
        rule(kind="above"), ["stylize: Rules: rule 1 (above): columns: missing",
                             "stylize: Rules: rule 1 (above): a: missing"]),
    "a rule with no column": (
        rule(columns=[], kind="above", a=1),
        ["stylize: Rules: rule 1 (above): columns: [] is not a list of column names, at least one"]),
    "above a text": (rule(columns=["Stores"], kind="above", a="ten"),
                     ["stylize: Rules: rule 1 (above): a: 'ten' is not a number"]),
    "below a text": (rule(columns=["Stores"], kind="below", a="ten"),
                     ["stylize: Rules: rule 1 (below): a: 'ten' is not a number"]),
    "a condition of comments only": (
        rule(columns=["Stores"], kind="sql", sql="  -- nothing here"),
        ['stylize: Rules: rule 1 (sql): sql: the condition is blank or only comments: write one, e.g. "amount" > 10']),
    "the order not a list": ({"order": "Region"}, ["stylize: Order: 'Region' is not a list of column names"]),
    "the order naming two columns twice": ({"order": ["Region", "Stores", "Region", "Stores"]},
                                           ["stylize: Order: Region, Stores named more than once"]),
    "a border with two wrong values": (
        {"table": {"border": {"width": 9, "style": "groove", "color": "#000000"}}},
        ["stylize: Table: border: width: 9 is not a whole number from 0 to 8; "
         "style: 'groove' is not one of solid, dashed, dotted, double"]),
    "a font off the pattern": ({"table": {"font": "Arial;"}}, [
        "stylize: Table: font: 'Arial;' is not a font from the list (Arial, Verdana, Tahoma, Trebuchet MS, Georgia, "
        "Times New Roman, Courier New) nor a name of up to 40 letters, digits, spaces and hyphens (not system-ui nor "
        "ui-...)"]),
    "a column named by a year": (
        {"columns": {"2024": {"size": 200}}}, ["stylize: Columns: 2024: size: 200 is not a whole number from 6 to 72"]),
    "a letter spacing of two decimals": (
        {"body": {"letter_spacing": 1.25}},
        ["stylize: Body: letter_spacing: 1.25 is not a number from 0 to 20 with at most one decimal"]),
    "a type not offered": (custom("{:X}"), [
        CUSTOM + "'{:X}': the type 'X' is not offered: write f, F, e, E, g, G, % or d, or none"]),
    "a width over 40": (custom("{:41.2f}"), [CUSTOM + "'{:41.2f}': " + SIZES]),
    "11 decimals": (custom("{:.11f}"), [CUSTOM + "'{:.11f}': " + SIZES]),
    "decimals on d": (custom("{:.2d}"), [CUSTOM + "'{:.2d}': " + SIZES]),
    "a field in the field": (custom("{:{w}.2f}"), [
        CUSTOM + "'{:{w}.2f}': write the field as {:...}, with no name or index, no !conversion and no field in it"]),
    "a date code that differs between systems": (custom("{:%Y %q}", "date_custom"),
                                                 [DATE + "'{:%Y %q}': %q " + CODES]),
    "a % before a line break": (custom("{:%Y%\n}", "date_custom"), [DATE + "'{:%Y%\\n}': %\n " + CODES]),
}


@pytest.mark.invariant("TS-6")
@pytest.mark.invariant("TS-13")
@pytest.mark.parametrize("settings, expected", list(REFUSED.values()), ids=list(REFUSED))
def test_validate_refuses_a_wrong_value_saying_what_is_wrong(env, settings, expected):
    """TS-6 (Validate refuses any other value and names the setting) and TS-13 (a custom format: one field with no
    name, of type f, e, g, % or d, capitals too, or none, at most 10 decimals and a width of at most 40, d with none;
    a custom date's codes only those that give the same text on Windows, Linux and macOS; refused saying why): each
    error line, in the contract's shape, says what is wrong in plain words, a list of names joined by commas, a
    column's name as it is (2024, with no quotes); the value refused shows as typed (a line break as \\n)."""
    errors = problems(env, settings)

    for want in expected:
        if isinstance(want, str):
            assert want in errors, f"no error {want!r}: {errors}"
        else:
            pattern = re.escape(want[0]) + "".join(".*?: " + re.escape(part) for part in want[1:])
            assert any(re.fullmatch(pattern, e, re.S) for e in errors), f"no error {want}: {errors}"


@pytest.mark.invariant("TS-6")
@pytest.mark.invariant("TS-13")
def test_validate_takes_the_values_at_the_ends_of_their_ranges_and_each_type_offered(env):
    """TS-13 (types f, F, e, E, g, G, % or d, or none; at most 10 decimals; a width of at most 40), the guide's
    letter spacing from 0 and a rule between two equal ends (only a above b is refused): Validate accepts them."""
    specs = ["{:,}", "{:.2}", "{:.2F}", "{:.2E}", "{:.2G}", "{:.10f}", "{:40.2f}", "{:,d}"]
    settings = {"body": {"letter_spacing": 0},
                "columns": {f"c{n}": {"number": {"format": "custom", "custom": spec}} for n, spec in enumerate(specs)},
                "rules": [{"columns": ["Stores"], "kind": "between", "a": 80, "a_in": True, "b": 80, "b_in": True,
                           "fill": MARK}]}

    assert problems(env, settings) == []


# --- TS-3, TS-10: what a run's error says ------------------------------------------------------------------------------

def failure(env, code: str, config: dict) -> str:
    result, failed = run_here(env, stylizer_flow(env, code, config))
    assert result.status == "failed" and list(failed) == [STYLIZE], failed
    return failed[STYLIZE]


@pytest.mark.invariant("TS-10")
def test_a_run_naming_columns_the_table_lacks_names_each_one_in_plain_english(env, smtp):
    """TS-10 (fails the run, naming the setting and the column), as the contract writes it: one column "is" not in
    this table, two "are", and the table's own columns follow; nothing is sent."""
    one = failure(env, BASIC, {"columns": {"Cost": {"bold": True}}})
    two = failure(env, BASIC, {"columns": {"Cost": {"bold": True}, "Tax": {"bold": True}}})

    assert one == "Columns: Cost is not in this table (its columns: Region, Stores)"
    assert two == "Columns: Cost, Tax are not in this table (its columns: Region, Stores)"
    assert smtp.messages == []


@pytest.mark.invariant("TS-3")
def test_a_rule_duckdb_cannot_check_fails_the_run_with_its_line_and_duckdbs_reason(env, smtp):
    """TS-3 (the line runs through Check Table's own code) and the contract's message for a condition DuckDB cannot
    check: the error names the rule, the column, the line as written and DuckDB's own reason."""
    error = failure(env, BASIC, rule(columns=["Stores"], kind="sql", sql='"nope" > 1'))

    start = 'Rules: rule 1 (sql) on "Stores": \'"nope" > 1\' is not a condition DuckDB can check on this table: '
    assert error.startswith(start), error
    assert re.search(r'column "nope" not found', error[len(start):]), error


@pytest.mark.invariant("TS-1")
@pytest.mark.invariant("TS-3")
def test_a_column_named_file_row_number_is_styled_and_only_a_rule_asks_to_rename_it(env, smtp):
    """TS-1 (takes one table and gives HTML): a table with a column named file_row_number is styled when no rule is
    set; with a rule, which numbers the rows by that name, the run fails, naming the column and saying to rename it
    first, e.g. in a DuckDB SQL block (the block's name as Taskloom writes it)."""
    code = 'table = pl.DataFrame({"file_row_number": [7, 8], "Stores": [3, 4]})'
    s = styled(env, smtp, code)
    error = failure(env, code, rule(columns=["Stores"], kind="above", a=3))

    assert s.texts() == [["7", "3"], ["8", "4"]]
    assert error == ("the table has a column named file_row_number, the name DuckDB gives a row's number in the "
                     "table's file, by which the rules number the rows: rename it first (e.g. in a DuckDB SQL block)")
