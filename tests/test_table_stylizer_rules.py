"""The Table Stylizer's rules (TS-3) and the maintainer's example (TS-9): through flow files run by the engine's
public run (taskloom.engine.run_flow) and by `taskloom run`, `taskloom validate`, the Html the block gives and the
email as Send Email builds it (sent to the test SMTP server). The data are made up by a Python Code block.

What the tests take as given (the contract, notes/stages/stage-08-schema.md, sections 2 to 5):
- The settings as the flow file writes them: `columns: {name: {number: {...}}}` and `rules: [{columns, row, kind, a,
  a_in, b, b_in, values, sql, fill, color, bold, italic, line}]`, the kinds above, below, between, equal_to, is_empty,
  is_not_empty, is_one_of and sql.
- A cell's look is in its style attribute: a rule's fill as background-color, its text colour as color, bold as
  font-weight:bold, italic as font-style:italic, its line as text-decoration (underline, line-through); colours
  written #rrggbb in lower case. The header row's cells are <th>, the body's <td>, one body row per row of the table,
  in its order; a header cell's text is the column's data name unless its header text is set.
- The line a picked condition writes, which Check Table checks the same way (section 5): above "c" > a (>= with
  a_in), below "c" < a (<= with a_in), between "c" > a AND "c" < b (>= and <= with the ticks), equal_to "c" = a,
  is_empty "c" IS NULL OR trim(CAST("c" AS VARCHAR)) = '', is_not_empty its opposite, is_one_of "c" IN (v1, v2), sql
  as written. Check Table says which rows break a condition (it is not true there) and shows up to 5 of them.
- A run failed by a rule, and Validate refusing one, name the rule by its number in the list and its kind (e.g.
  "rule 2 (between)", the kind as written or with spaces), and the column when the run fails on one.
- An empty cell is what Check Table counts as missing with "Count empty text as missing" ticked: a missing value, an
  empty text, or a text of only spaces (trim(c) = ''). So is empty matches a text of only spaces too, and a rule
  whose value is such a text (equal to, or an item of is one of), which would match empty cells, is refused by
  Validate, saying to use "is empty"."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
import yaml

from taskloom.config import Home
from taskloom.engine import run_flow
from taskloom.flow import FlowError, load_flow
from taskloom.history import History
from taskloom.registry import discover

STYLIZER = "reports.table_stylizer"
GREEN, AMBER, RED = "#c6efce", "#ffeb9c", "#ffc7ce"  # the contract's example (Excel's own good, neutral and bad)
MARK, OTHER, INK2 = "#abcdef", "#123456", "#7a0c4d"  # fills and a text colour no look of Taskloom's has

# The maintainer's example as the contract writes it (section 2): no code, every rule picked.
EXAMPLE = {
    "table": {"size": 15, "padding_top": 15, "padding_bottom": 15, "padding_left": 15, "padding_right": 15,
              "borders": "grid", "border": {"width": 1, "style": "solid", "color": "#000000"}},
    "columns": {"success_pct": {"header": "Success %",
                                "number": {"format": "number", "decimals": 2, "thousands": False}}},
    "rules": [
        {"columns": ["success_pct"], "kind": "above", "a": 95, "fill": GREEN},
        {"columns": ["success_pct"], "kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True, "fill": AMBER},
        {"columns": ["success_pct"], "kind": "below", "a": 80, "fill": RED},
    ],
}


# --- the flow and its run -------------------------------------------------------------------------------------------

@pytest.fixture
def home(env, monkeypatch) -> Home:
    """The test's own Taskloom home (TASKLOOM_HOME), in this process too."""
    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    return Home(env.home)


def data(**columns) -> dict:
    """A Python Code block whose output `table` has these columns ({name: [values]}, written as Python literals)."""
    code = ("import datetime\n"
            f"table = pl.DataFrame({{{', '.join(f'{k!r}: {v!r}' for k, v in columns.items())}}}, strict=False)\n")
    return {"type": "logic.python", "config": {"inputs": [], "outputs": ["table"], "code": code}}


def stylizer(**config) -> dict:
    return {"type": STYLIZER, "config": config}


def check_table(line: str) -> dict:
    """A Check Table with one condition every row must meet, `line`, that warns when rows break it (so the run goes
    on and its results say which rows)."""
    return {"type": "checks.check_table",
            "config": {"conditions": True, "rules": [line], "conditions_fails": "warn"}}


def write_flow(path: Path, blocks: dict, edges=()) -> Path:
    path.write_text(yaml.safe_dump({"blocks": blocks, "edges": list(edges)}, sort_keys=False), encoding="utf-8")
    return path


def run(env, home: Home, blocks: dict, edges=(), name="flow"):
    """The engine's run of a flow file holding `blocks`: its RunResult."""
    return run_flow(load_flow(write_flow(env.root / f"{name}.yaml", blocks, edges)), discover(home.blocks_dir), home)


def styled(env, home: Home, table: dict, **config) -> str:
    """The HTML the Stylizer gives for the table of `table` (a data block) with these settings, after a run that
    succeeded."""
    result = run(env, home, {"data": table, "stylize": stylizer(**config)}, ["data.table -> stylize.table"])
    assert result.status == "success", errors_of(home, result.run_id)
    return str(result.outputs[("stylize", "html")])


def errors_of(home: Home, run_id: int) -> dict:
    history = History(home.history_db)
    try:
        return {block: info["error"] for block, info in history.blocks(run_id).items() if info["error"]}
    finally:
        history.close()


def refusals(env, blocks: dict, edges=()) -> list[str]:
    """What `taskloom validate` says is wrong with a flow of `blocks`: its error lines (it must refuse it)."""
    checked = env.taskloom("validate", write_flow(env.root / "flow.yaml", blocks, edges))
    lines = [line for line in checked.stderr.splitlines() if line.startswith("error:")]
    assert checked.returncode != 0 and lines, f"Validate accepted it: {checked.stdout}{checked.stderr}"
    return lines


# --- reading the HTML -------------------------------------------------------------------------------------------------

def declarations(style: str) -> dict:
    """{property: value} of a style attribute, in lower case, spaces collapsed; a later declaration wins."""
    found = {}
    for item in style.split(";"):
        prop, _, value = item.partition(":")
        if prop.strip():
            found[prop.strip().lower()] = " ".join(value.split()).lower()
    return found


class _Tables(HTMLParser):
    """Every <table> of a page: its rows, each a list of its cells {"tag", "style", "text"}; a cell belongs to the
    innermost table around it (an email's layout table holds the Stylizer's); <br> is a line break of its text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.open, self.cell = [], [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.open.append({"rows": []})
            self.tables.append(self.open[-1])
        elif tag == "tr" and self.open:
            self.open[-1]["rows"].append([])
        elif tag in ("td", "th") and self.open and self.open[-1]["rows"]:
            self.cell = {"tag": tag, "style": declarations(attrs.get("style") or ""), "text": ""}
            self.open[-1]["rows"][-1].append(self.cell)
        elif tag == "br" and self.cell is not None:
            self.cell["text"] += "\n"

    def handle_endtag(self, tag):
        if tag in ("td", "th", "table"):
            self.cell = None
        if tag == "table" and self.open:
            self.open.pop()

    def handle_data(self, text):
        if self.cell is not None:
            self.cell["text"] += text


class Grid:
    """The Stylizer's table in a page: its header cells and its body rows (each a list of cells)."""

    def __init__(self, page: str):
        parser = _Tables()
        parser.feed(page)
        found = [t for t in parser.tables if any(c["tag"] == "th" for r in t["rows"] for c in r)]
        assert len(found) == 1, f"{len(found)} tables with a header row in:\n{page[:3000]}"
        rows = [r for r in found[0]["rows"] if r]
        assert rows and all(c["tag"] == "th" for c in rows[0]), f"no header row first: {rows[:1]}"
        self.header, self.body = rows[0], rows[1:]
        self.names = [c["text"].strip() for c in self.header]

    def cells(self, name: str) -> list[dict]:
        """The body's cells of the column whose header text is `name`."""
        assert name in self.names, f"no column {name!r}: {self.names}"
        i = self.names.index(name)
        return [r[i] for r in self.body]

    def all_cells(self) -> list[dict]:
        return [*self.header, *(c for r in self.body for c in r)]


def fills(cells) -> list:
    return [c["style"].get("background-color") for c in cells]


def texts(cells) -> list[str]:
    return [c["text"] for c in cells]


def marked(cells, fill=MARK) -> list[int]:
    """The rows (from 1) whose cell has the fill `fill`."""
    return [i for i, f in enumerate(fills(cells), 1) if f == fill]


def colour_names(cells) -> list[str]:
    """Each cell's rule colour: green, amber, red, or - (none of them)."""
    return [{GREEN: "green", AMBER: "amber", RED: "red"}.get(f, "-") for f in fills(cells)]


# --- TS-9: the maintainer's example -----------------------------------------------------------------------------------

SUCCESS = data(job=["load", "clean", "match", "post", "send", "archive"],
               success_pct=[99.5, 95.0, 87.25, 80.0, 79.5, 12.0])


def looks_as_the_example(grid: Grid, where: str):
    pct = [r[1] for r in grid.body]
    assert colour_names(pct) == ["green", "amber", "amber", "amber", "red", "red"], (
        f"{where}: above 95 green, 80 to 95 (both included) amber, below 80 red: {list(zip(texts(pct), fills(pct)))}")
    assert colour_names(r[0] for r in grid.body) == ["-"] * 6, f"{where}: the job cells have no rule's colour"
    wrong = []
    for cell in grid.all_cells():
        style = cell["style"]
        want = {**{f"padding-{s}": "15px" for s in ("top", "right", "bottom", "left")}, "font-size": "15px",
                **{f"border-{s}": "1px solid #000000" for s in ("top", "right", "bottom", "left")}}
        got = {k: style.get(k) for k in want}
        if got != want:
            wrong.append((cell["tag"], cell["text"], {k: v for k, v in got.items() if v != want[k]}))
    assert wrong == [], f"{where}: every cell padded 15px, font 15px, 1px black borders on each side: {wrong}"


@pytest.mark.invariant("TS-9")
def test_the_maintainers_example_gives_its_colours_padding_font_and_borders_in_the_html_and_in_the_email(
        env, home, smtp):
    """TS-9: the example set up with picked rules only (the contract's flow file) gives above 95 green, 80 to 95
    (both ends included) amber, below 80 red, and every cell padding 15px, font 15px and 1px black borders: in the
    Html the block gives and in the email Send Email builds from it."""
    mail = {"type": "email.send", "config": {"connection": "mailer", "to": ["team@example.com"],
                                             "subject": "Success rates"}}
    result = run(env, home, {"data": SUCCESS, "stylize": stylizer(**EXAMPLE), "mail": mail},
                 ["data.table -> stylize.table", "stylize.html -> mail.body"])
    assert result.status == "success", errors_of(home, result.run_id)
    looks_as_the_example(Grid(str(result.outputs[("stylize", "html")])), "the Html")
    assert len(smtp.messages) == 1
    sent = smtp.messages[0].get_body(preferencelist=("html",)).get_content()
    looks_as_the_example(Grid(sent), "the email")


# --- combinations row 1: the example on edge values, rounded, cut and General -----------------------------------------

EDGES = [95.0, 95.0001, 94.9999, 80.0, 79.9999, None, -5.0, 100.0, 0.0]
# Each format: its number settings (None: unset), each cell's colour, and the texts asserted (None: not asserted).
SHOWN = {
    "rounded": ({"format": "number", "decimals": 2},
                ["amber", "amber", "amber", "amber", "amber", "-", "red", "green", "red"],
                ["95.00", "95.00", "95.00", "80.00", "80.00", "", "-5.00", "100.00", "0.00"]),
    "cut": ({"format": "number", "decimals": 2, "rounding": "cut"},
            ["amber", "amber", "amber", "amber", "red", "-", "red", "green", "red"],
            ["95.00", "95.00", "94.99", "80.00", "79.99", "", "-5.00", "100.00", "0.00"]),
    "general": ({"format": "general"},
                ["amber", "green", "amber", "amber", "red", "-", "red", "green", "red"],
                [None, "95.0001", "94.9999", None, "79.9999", "", None, None, None]),
    # Unset (contract 6a): a float shows as Number with 2 decimals, rounded as Excel.
    "unset": (None,
              ["amber", "amber", "amber", "amber", "amber", "-", "red", "green", "red"],
              ["95.00", "95.00", "95.00", "80.00", "80.00", "", "-5.00", "100.00", "0.00"]),
}


@pytest.mark.invariant("TS-9")
@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-13")
@pytest.mark.parametrize("shown", list(SHOWN))
def test_each_cell_of_the_example_takes_the_colour_of_the_number_it_shows(env, home, shown):
    """Combinations row 1 (TS-3: a rule tests a number as shown, rounded or cut, an empty cell matches only "is
    empty"; TS-13: rules use the number the text shows): 95.0, 95.0001, 94.9999, 80, 79.9999, empty, a negative, 100
    and 0 with the example's rules, at 2 decimals rounded (79.9999 shows 80.00: amber), cut (79.99: red), General
    (95.0001: green) and unset."""
    number, colours, want = SHOWN[shown]
    columns = {"success_pct": {"number": number}} if number else {}
    grid = Grid(styled(env, home, data(success_pct=EDGES), columns=columns, rules=EXAMPLE["rules"]))
    cells = grid.cells("success_pct")
    got = texts(cells)
    assert [g if w is not None else None for g, w in zip(got, want)] == want, f"the texts shown: {got}"
    assert colour_names(cells) == colours, f"each cell's colour, for {list(zip(got, fills(cells)))}"


# --- combinations row 2: a number rule on a column that arrived as text ------------------------------------------------

TEXT_RULES = {"above": ({"a": 95}, '"status" > 95'), "below": ({"a": 80}, '"status" < 80'),
              "between": ({"a": 80, "b": 95}, '"status" > 80 AND "status" < 95')}


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("kind", list(TEXT_RULES))
def test_a_number_rule_on_a_column_that_arrived_as_text_fails_the_run_naming_the_rule_and_the_column(env, home, kind):
    """Combinations row 2 (TS-3: a number rule on a column whose values are text fails the run, as Check Table does,
    naming the rule and the column): `status` holds "96.1", "85" and "n/a" as text; rule 2 is a number rule on it.
    `taskloom run` fails; the Stylizer's error names rule 2, its kind and the column, with what DuckDB said, as Check
    Table says it for the same line on the same table."""
    extra, line = TEXT_RULES[kind]
    blocks = {"data": data(job=["load", "post", "send"], status=["96.1", "85", "n/a"]),
              "stylize": stylizer(rules=[{"columns": ["job"], "kind": "is_not_empty", "bold": True},
                                         {"columns": ["status"], "kind": kind, **extra, "fill": RED}]),
              "check": check_table(line)}
    result = env.taskloom("run", write_flow(env.root / "flow.yaml", blocks,
                                            ["data.table -> stylize.table", "data.table -> check.table"]))
    run_id, status = env.last_run()
    assert result.returncode != 0 and status == "failed", (
        f"the run did not fail ({status}): {result.stdout[-1500:]}{result.stderr[-1500:]}")
    errors = errors_of(home, run_id)
    said = errors.get("stylize", "")
    assert re.search(rf"\brule 2\b.*\b{kind}\b", said) and "status" in said, (
        f"the Stylizer's error names rule 2 ({kind}) and the column status: {errors}")
    checked = errors.get("check", "")
    assert "is not a condition DuckDB can check on this table: " in checked, checked
    duckdb_says = checked.split("check on this table: ", 1)[1].strip()
    assert duckdb_says in said, f"Check Table's DuckDB message {duckdb_says!r} is not in the Stylizer's: {said!r}"


# A table with no rows: job and status are text columns, amount a number column.
NO_ROWS = {"type": "logic.python", "config": {"inputs": [], "outputs": ["table"], "code": (
    'table = pl.DataFrame(schema={"job": pl.String, "status": pl.String, "amount": pl.Float64})\n')}}


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("kind", list(TEXT_RULES))
def test_a_number_rule_on_a_text_column_of_an_empty_table_fails_the_run_as_on_a_table_with_rows(env, home, kind):
    """TS-3 (a rule's line gives the same answer as Check Table for the same data; a number rule on a column whose
    values are text fails the run, as Check Table does, naming the rule and the column), on a table with no rows: as
    on the table with rows above, `taskloom run` fails; the Stylizer's error names rule 2, its kind and the column
    status, with what DuckDB said, as Check Table says it for the same line on the same empty table."""
    extra, line = TEXT_RULES[kind]
    blocks = {"data": NO_ROWS,
              "stylize": stylizer(rules=[{"columns": ["job"], "kind": "is_not_empty", "bold": True},
                                         {"columns": ["status"], "kind": kind, **extra, "fill": RED}]),
              "check": check_table(line)}
    result = env.taskloom("run", write_flow(env.root / "flow.yaml", blocks,
                                            ["data.table -> stylize.table", "data.table -> check.table"]))
    run_id, status = env.last_run()
    errors = errors_of(home, run_id)
    checked = errors.get("check", "")
    assert "is not a condition DuckDB can check on this table: " in checked, (
        f"Check Table does not refuse {line!r} on the empty table: {errors}")
    assert result.returncode != 0 and status == "failed", (
        f"the run did not fail ({status}): {result.stdout[-1500:]}{result.stderr[-1500:]}")
    said = errors.get("stylize", "")
    assert re.search(rf"\brule 2\b.*\b{kind}\b", said) and "status" in said, (
        f"the Stylizer's error does not name rule 2 ({kind}) and the column status: {errors}")
    duckdb_says = checked.split("check on this table: ", 1)[1].strip()
    assert duckdb_says in said, f"Check Table's DuckDB message {duckdb_says!r} is not in the Stylizer's: {said!r}"


@pytest.mark.invariant("TS-3")
def test_rules_that_are_valid_on_the_columns_of_an_empty_table_let_the_run_succeed_showing_no_rows(env, home):
    """TS-3 (a rule is checked on an empty table as on any other) with TS-7 (a table with no rows shows its header and
    "no rows"): on the same empty table, rules valid on its columns (above on the number column amount; is one of, is
    empty and a condition written by hand on the text column status; a whole-row rule): the run succeeds and the Html
    shows the header row and the one line "no rows"."""
    rules = [{"columns": ["amount"], "kind": "above", "a": 95, "fill": MARK},
             {"columns": ["status"], "kind": "is_one_of", "values": ["late", "lost"], "fill": OTHER},
             {"columns": ["status"], "kind": "is_empty", "bold": True},
             {"columns": ["status"], "kind": "sql", "sql": "\"status\" LIKE 'l%' AND \"amount\" < 10", "italic": True},
             {"columns": ["amount"], "row": True, "kind": "below", "a": 80, "fill": RED}]
    grid = Grid(styled(env, home, NO_ROWS, rules=rules))

    assert grid.names == ["job", "status", "amount"], grid.names
    assert [[c["text"].strip() for c in row] for row in grid.body] == [["no rows"]], grid.body


# --- combinations row 3: two rules on one cell, three columns, a whole row, the order -----------------------------------

def style_of(cell) -> dict:
    """What the rules can change on a cell, as it shows."""
    s = cell["style"]
    return {"fill": s.get("background-color"), "color": s.get("color"), "bold": s.get("font-weight") == "bold",
            "italic": s.get("font-style") == "italic", "line": s.get("text-decoration", "none")}


TWO = [{"columns": ["amount"], "kind": "above", "a": 10, "fill": MARK, "bold": True},
       {"columns": ["amount"], "kind": "above", "a": 50, "fill": OTHER, "italic": True, "color": INK2,
        "line": "underline"}]


@pytest.mark.invariant("TS-3")
def test_two_rules_on_one_cell_the_lower_wins_what_both_change_and_both_change_the_rest(env, home):
    """Combinations row 3 (TS-3: the lower rule wins): rule 1 (above 10) fills and bolds, rule 2 (above 50) fills
    otherwise, italicises, colours and underlines. 60 meets both: rule 2's fill, rule 1's bold and rule 2's italic,
    colour and underline; 20 meets rule 1 only; 5 and an empty cell neither."""
    grid = Grid(styled(env, home, data(amount=[5.0, 20.0, 60.0, None]), rules=TWO))
    five, twenty, sixty, empty = map(style_of, grid.cells("amount"))
    assert (twenty["fill"], twenty["bold"], twenty["italic"]) == (MARK, True, False), twenty
    assert (sixty["fill"], sixty["bold"], sixty["italic"], sixty["color"], sixty["line"]) == (
        OTHER, True, True, INK2, "underline"), sixty
    for cell in (five, empty):
        assert cell["fill"] not in (MARK, OTHER) and not cell["bold"] and not cell["italic"] \
            and cell["color"] != INK2 and cell["line"] == "none", cell


@pytest.mark.invariant("TS-3")
def test_moving_a_rule_below_the_other_makes_it_win(env, home):
    """Combinations row 3 (TS-3: rules are dragged into order, the lower wins): the two rules above in the other
    order: 60 now takes rule 1's fill (above 10, now the lower), still with both rules' other changes."""
    grid = Grid(styled(env, home, data(amount=[5.0, 20.0, 60.0, None]), rules=[TWO[1], TWO[0]]))
    sixty = style_of(grid.cells("amount")[2])
    assert (sixty["fill"], sixty["bold"], sixty["italic"], sixty["color"], sixty["line"]) == (
        MARK, True, True, INK2, "underline"), sixty


@pytest.mark.invariant("TS-3")
def test_a_rule_on_three_columns_styles_each_of_their_cells_that_meets_it(env, home):
    """Combinations row 3 (TS-3: a rule styles the cells of one or more columns): above 50 on q1, q2 and q3 fills
    each cell of theirs over 50, by its own value, and none of q4 (not listed), whose values are all over 50."""
    table = data(q1=[60.0, 10.0, 51.0], q2=[10.0, 55.0, 50.0], q3=[70.0, 20.0, 99.0], q4=[90.0, 99.0, 75.0])
    grid = Grid(styled(env, home, table, rules=[{"columns": ["q1", "q2", "q3"], "kind": "above", "a": 50,
                                                 "fill": MARK}]))
    assert {name: marked(grid.cells(name)) for name in ("q1", "q2", "q3", "q4")} == {
        "q1": [1, 3], "q2": [2], "q3": [1, 3], "q4": []}


ROW_RULE = {"columns": ["region", "backup"], "row": True, "kind": "equal_to", "a": "north", "fill": MARK,
            "italic": True}
CELL_RULE = {"columns": ["amount"], "kind": "above", "a": 50, "fill": OTHER}
REGIONS = data(region=["north", "south", "north", "east", "west"], backup=[None, None, None, "north", None],
               amount=[60.0, 70.0, 10.0, 5.0, 1.0])


@pytest.mark.invariant("TS-3")
def test_a_whole_row_rule_and_a_cell_rule_on_one_cell(env, home):
    """Combinations row 3 (TS-3: a rule styles the whole row when its condition is met in any listed column; the
    lower wins): the row rule (region or backup is north: fill and italic) then a cell rule (amount above 50:
    another fill). Rows 1, 3 and 4 (north in region or in backup) are filled and italic in every cell, but row 1's
    amount (60) takes the cell rule's fill and stays italic; row 2's amount (70) has the cell rule's fill only; row 5
    nothing. With the cell rule first, the row rule wins row 1's amount."""
    def looks(row):
        return [("row" if style_of(c)["fill"] == MARK else "cell" if style_of(c)["fill"] == OTHER else "-",
                 style_of(c)["italic"]) for c in row]

    grid = Grid(styled(env, home, REGIONS, rules=[ROW_RULE, CELL_RULE]))
    north, none = ("row", True), ("-", False)
    assert [looks(r) for r in grid.body] == [[north, north, ("cell", True)], [none, none, ("cell", False)],
                                             [north, north, north], [north, north, north], [none, none, none]]

    grid = Grid(styled(env, home, REGIONS, rules=[CELL_RULE, ROW_RULE]))
    assert [looks(r) for r in grid.body[:2]] == [[north, north, north], [none, none, ("cell", False)]]


# --- combinations row 4: every kind against Check Table on the same data -------------------------------------------------

AMOUNTS = [12.5, 40.0, None, 7.25, 100.0, None, 3.0, 18.0, 0.0, 55.5]  # (2 decimals: shown as they are)
PLACES = ["north", "south", "north", "east", "", None, "o'hara", "north", "south", "north"]
KINDS = {  # id: (the column, the rule's condition, the line it writes, as the contract says)
    "above": ("amount", {"kind": "above", "a": 40}, '"amount" > 40'),
    "above, included": ("amount", {"kind": "above", "a": 40, "a_in": True}, '"amount" >= 40'),
    "below": ("amount", {"kind": "below", "a": 12.5}, '"amount" < 12.5'),
    "below, included": ("amount", {"kind": "below", "a": 12.5, "a_in": True}, '"amount" <= 12.5'),
    "between": ("amount", {"kind": "between", "a": 7.25, "b": 55.5}, '"amount" > 7.25 AND "amount" < 55.5'),
    "between, a included": ("amount", {"kind": "between", "a": 7.25, "a_in": True, "b": 55.5},
                            '"amount" >= 7.25 AND "amount" < 55.5'),
    "between, b included": ("amount", {"kind": "between", "a": 7.25, "b": 55.5, "b_in": True},
                            '"amount" > 7.25 AND "amount" <= 55.5'),
    "between, both included": ("amount", {"kind": "between", "a": 7.25, "a_in": True, "b": 55.5, "b_in": True},
                               '"amount" >= 7.25 AND "amount" <= 55.5'),
    "equal to a number": ("amount", {"kind": "equal_to", "a": 40}, '"amount" = 40'),
    "equal to a text": ("region", {"kind": "equal_to", "a": "north"}, "\"region\" = 'north'"),
    "is empty, numbers": ("amount", {"kind": "is_empty"},
                          '"amount" IS NULL OR trim(CAST("amount" AS VARCHAR)) = \'\''),
    "is empty, texts": ("region", {"kind": "is_empty"}, '"region" IS NULL OR trim(CAST("region" AS VARCHAR)) = \'\''),
    "is not empty, numbers": ("amount", {"kind": "is_not_empty"},
                              'NOT ("amount" IS NULL OR trim(CAST("amount" AS VARCHAR)) = \'\')'),
    "is not empty, texts": ("region", {"kind": "is_not_empty"},
                            'NOT ("region" IS NULL OR trim(CAST("region" AS VARCHAR)) = \'\')'),
    "is one of, numbers": ("amount", {"kind": "is_one_of", "values": [40, 0, 3]}, '"amount" IN (40, 0, 3)'),
    "is one of, texts": ("region", {"kind": "is_one_of", "values": ["east", "o'hara"]},
                         "\"region\" IN ('east', 'o''hara')"),
    # "Edit SQL" on above 10 gives "amount" > 10; then edited by hand:
    "sql edited by hand": ("amount", {"kind": "sql", "sql": "\"amount\" > 10 AND \"region\" = 'north'"},
                           "\"amount\" > 10 AND \"region\" = 'north'"),
    "sql written by hand": ("region", {"kind": "sql", "sql": "amount between 3 and 18 or region is null"},
                            "amount between 3 and 18 or region is null"),
}


def broken_rows(results) -> tuple[int, list[int]]:
    """From a Check Table's results with one condition: how many rows break it and those it shows (up to 5)."""
    [row] = results.scan().collect().to_dicts()
    details = str(row["details"] or "")
    shown = details.split(" break it: ", 1)[1] if " break it: " in details else ""
    return int(row["rows"] or 0), [int(n.replace(",", "")) for n in re.findall(r"\brow ([\d,]+)", shown)]


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(KINDS))
def test_a_rule_styles_the_rows_check_table_finds_with_its_line_on_the_same_data(env, home, case):
    """Combinations row 4 (TS-3: the line runs through Check Table's own code, so it gives the same answer as Check
    Table for the same data, empty cells included; an empty cell matches only "is empty"): each kind (above, below,
    between with each tick, equal to, is empty, is not empty, is one of) and "Edit SQL" then a hand edit, on 10 rows
    with empty numbers, an empty text, a missing text and a quote, the numbers at 2 decimals (shown as they are).
    The rows whose cell the rule fills are the rows where Check Table finds its line true, by two Check Tables on the
    same table: one with the line (the rows it does not style break it) and one with (line) IS NOT TRUE (the rows it
    styles break it)."""
    column, condition, line = KINDS[case]
    blocks = {"data": data(amount=AMOUNTS, region=PLACES),
              "stylize": stylizer(columns={"amount": {"number": {"format": "number", "decimals": 2}}},
                                  rules=[{"columns": [column], **condition, "fill": MARK}]),
              "unstyled": check_table(line), "styled": check_table(f"({line}) IS NOT TRUE")}
    result = run(env, home, blocks, [f"data.table -> {b}.table" for b in ("stylize", "unstyled", "styled")])
    assert result.status == "success", errors_of(home, result.run_id)

    met, shown_met = broken_rows(result.outputs[("styled", "results")])
    unmet, shown_unmet = broken_rows(result.outputs[("unstyled", "results")])
    assert met + unmet == len(AMOUNTS), (met, unmet)
    expected = shown_met if met <= 5 else [r for r in range(1, len(AMOUNTS) + 1) if r not in shown_unmet]
    assert 0 < len(expected) < len(AMOUNTS), f"the test's data does not tell this kind apart: {expected}"

    grid = Grid(str(result.outputs[("stylize", "html")]))
    assert marked(grid.cells(column)) == expected, (
        f"{line}: the cells filled (rows from 1) are not the rows where Check Table finds it true; the column shows "
        f"{texts(grid.cells(column))}")


# --- Validate: rules that cannot run --------------------------------------------------------------------------------------

USE_IS_EMPTY = r"\b(use|pick|choose)\b.*\bis[ _]empty\b"  # (what Validate says of a value that is an empty text)
EMPTY_VALUES = {  # id: a rule whose value is an empty text or a text of only spaces (it would match empty cells)
    "equal to an empty text": {"columns": ["region"], "kind": "equal_to", "a": ""},
    "equal to only spaces": {"columns": ["region"], "kind": "equal_to", "a": "   "},
    "is one of with an empty text": {"columns": ["region"], "kind": "is_one_of", "values": ["north", ""]},
    "is one of with only spaces": {"columns": ["region"], "kind": "is_one_of", "values": ["north", "   "]},
}
BAD_RULES = {  # id: (rule 2, what its message must have besides its number and kind)
    "no columns": ({"columns": [], "kind": "above", "a": 5}, r"column"),
    "above without a number": ({"columns": ["amount"], "kind": "above"}, r"\ba\b|number|value"),
    "between without b": ({"columns": ["amount"], "kind": "between", "a": 1}, r"\bb\b|number|value"),
    "equal to without a value": ({"columns": ["region"], "kind": "equal_to"}, r"\ba\b|value|number|text"),
    "is one of without values": ({"columns": ["region"], "kind": "is_one_of", "values": []}, r"value"),
    "between with a above b": ({"columns": ["amount"], "kind": "between", "a": 95, "b": 80}, r"95.*80|80.*95"),
    "a blank condition": ({"columns": ["amount"], "kind": "sql", "sql": "   "}, r"sql|condition|blank|empty"),
    "a condition of comments only": ({"columns": ["amount"], "kind": "sql",
                                      "sql": "-- nothing here\n/* nor here */"}, r"sql|condition|comment|empty"),
    **{case: (rule, USE_IS_EMPTY) for case, rule in EMPTY_VALUES.items()},
}


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(BAD_RULES))
def test_validate_refuses_a_rule_that_cannot_run_naming_it(env, case):
    """Contract section 3 (TS-3's rules): Validate refuses a rule with no columns, without the value its kind needs,
    a between whose a is above its b, a condition written by hand that is blank or only comments, and (TS-3: an empty
    cell matches only "is empty") an equal to or an is one of whose value is an empty text or only spaces: its
    message names the block, Rules, rule 2 with its kind, and why (for an empty value: to use "is empty")."""
    rule, why = BAD_RULES[case]
    rules = [{"columns": ["amount"], "kind": "is_empty", "fill": MARK}, {**rule, "fill": OTHER}]
    lines = refusals(env, {"data": data(amount=[1.0], region=["north"]), "stylize": stylizer(rules=rules)},
                     ["data.table -> stylize.table"])
    kind = rule["kind"].replace("_", "[ _]")
    named = [line for line in lines if "stylize" in line and re.search(rf"\brule 2\b.*\b{kind}\b", line, re.I)]
    assert named and any(re.search(why, line.split("rule 2", 1)[1], re.I) for line in named), lines


# --- TS-3: an empty cell matches only "is empty" ----------------------------------------------------------------------

@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(EMPTY_VALUES))
def test_a_run_of_a_rule_whose_value_is_an_empty_text_is_refused_and_styles_no_empty_cell(env, home, case):
    """TS-3 (an empty cell matches only "is empty"): a flow whose rule 1 is an equal to or an is one of with an empty
    text or a text of only spaces, on region (north, an empty text, a missing value, only spaces, south). The
    engine's run refuses the flow before it starts, as Validate does, naming rule 1 with its kind and saying to use
    "is empty"; so the rule styles no empty cell."""
    rule = {**EMPTY_VALUES[case], "fill": MARK}
    blocks = {"data": data(region=["north", "", None, "   ", "south"]), "stylize": stylizer(rules=[rule])}
    try:
        result = run(env, home, blocks, ["data.table -> stylize.table"])
    except FlowError as e:
        said = e.errors
    else:
        done = (f"the rule filled rows {marked(Grid(str(result.outputs[('stylize', 'html')])).cells('region'))} "
                "(from 1)" if result.status == "success" else errors_of(home, result.run_id))
        pytest.fail(f"the run was not refused ({result.status}): {done}")
    kind = rule["kind"].replace("_", "[ _]")
    named = [line for line in said if line.startswith("stylize: ")
             and re.search(rf"\brule 1\b.*\b{kind}\b", line, re.I)]
    assert any(re.search(USE_IS_EMPTY, line.split("rule 1", 1)[1], re.I) for line in named), said


@pytest.mark.invariant("TS-3")
def test_a_cell_of_only_spaces_is_empty_as_check_table_counts_it_and_matches_only_is_empty(env, home):
    """TS-3 (the same answer as Check Table, empty cells included; an empty cell matches only "is empty"): Check
    Table's "No missing values" with "Count empty text as missing" ticked counts a missing value, an empty text and a
    text of only spaces as missing, alike (spaces around a word are not). On region (north, an empty text, a missing
    value, only spaces, south, " east "), is empty fills the rows Check Table counts as missing; on a copy of it, is
    not empty fills the others."""
    places = ["north", "", None, "   ", "south", " east "]
    missing = {"type": "checks.check_table",
               "config": {"missing": True, "missing_columns": ["region"], "empty_text": True, "missing_fails": "warn"}}
    blocks = {"data": data(region=places, again=places),
              "stylize": stylizer(rules=[{"columns": ["region"], "kind": "is_empty", "fill": MARK},
                                         {"columns": ["again"], "kind": "is_not_empty", "fill": OTHER}]),
              "check": missing}
    result = run(env, home, blocks, ["data.table -> stylize.table", "data.table -> check.table"])
    assert result.status == "success", errors_of(home, result.run_id)
    [found] = result.outputs[("check", "results")].scan().collect().to_dicts()
    empty = [int(n) for n in re.findall(r"\brow (\d+)", str(found["details"]))]
    assert found["rows"] == 3 and empty == [2, 3, 4], f"Check Table's missing values: {found}"

    grid = Grid(str(result.outputs[("stylize", "html")]))
    assert marked(grid.cells("region")) == empty, (
        f"is empty fills rows {marked(grid.cells('region'))}, not those Check Table counts as missing, {empty}; the "
        f"cells: {texts(grid.cells('region'))}")
    assert marked(grid.cells("again"), OTHER) == [1, 5, 6], (
        f"is not empty fills rows {marked(grid.cells('again'), OTHER)}, not 1, 5 and 6; the cells: "
        f"{texts(grid.cells('again'))}")


# --- TS-3: a rule sees only its table ---------------------------------------------------------------------------------
# (notes/stages/stage-08-schema.md, "Rules see only their table": a rule opens no file, reads none and writes none, in
# the run as in the sample; a condition is one expression, so Validate refuses one DuckDB reads as more statements)

def sql_text(path: Path) -> str:
    """A path as an SQL text: in single quotes, a quote in it doubled."""
    return "'" + str(path).replace("'", "''") + "'"


def two_statements(target: Path) -> str:
    """A condition that closes the rule's own query, writes `target` (COPY) and opens a query again."""
    return f"true) IS TRUE; COPY (SELECT 42) TO {sql_text(target)}; SELECT 1 AS file_row_number WHERE (true"


def file_readers(folder: Path) -> dict:
    """id: a condition that is one expression, true for n = 3 only when it reads one of the files it makes in
    `folder` (each says 2)."""
    (folder / "limit.txt").write_text("2\n", encoding="utf-8")
    (folder / "limit.csv").write_text("limit_value\n2\n", encoding="utf-8")
    (folder / "two.bin").write_bytes(b"ab")
    (folder / "listed").mkdir()
    for name in ("a.txt", "b.txt"):
        (folder / "listed" / name).write_text("x", encoding="utf-8")
    return {
        "read_text": f'"n" > (SELECT CAST(trim(content) AS INTEGER) FROM read_text({sql_text(folder / "limit.txt")}))',
        "read_csv": f'"n" > (SELECT max(limit_value) FROM read_csv({sql_text(folder / "limit.csv")}))',
        "a file named in FROM": f'"n" > (SELECT max(limit_value) FROM {sql_text(folder / "limit.csv")})',
        "read_blob": f'"n" > (SELECT octet_length(content) FROM read_blob({sql_text(folder / "two.bin")}))',
        "glob": f'"n" > (SELECT count(*) FROM glob({sql_text(folder / "listed")} || \'/*.txt\'))',
    }


def failed_naming(env, home: Home, blocks: dict, edges, rule: str) -> str:
    """Run the flow (the engine's run): it must be refused before it starts or fail at the Stylizer, naming `rule`
    (e.g. r"rule 1\\b.*\\bsql"). What it said."""
    try:
        result = run(env, home, blocks, edges)
    except FlowError as e:
        said = "\n".join(line for line in e.errors if line.startswith("stylize: "))
    else:
        if result.status == "success":
            grid = Grid(str(result.outputs[("stylize", "html")]))
            pytest.fail(f"the run succeeded; the body's fills, row by row: {[fills(r) for r in grid.body]}")
        said = errors_of(home, result.run_id).get("stylize", "")
    assert re.search(rule, said, re.I), f"the refusal or the Stylizer's error does not name {rule!r}: {said!r}"
    return said


@pytest.mark.invariant("TS-3")
def test_validate_refuses_a_condition_of_more_than_one_statement_naming_the_rule_and_writes_no_file(env, tmp_path):
    """A rule sees only its table: rule 2's condition, written by hand, closes the rule's query and adds a COPY that
    writes a file. `taskloom validate` refuses it, naming the block, rule 2 (sql) and why (a condition is one
    expression, not more statements); the file is not written."""
    target = tmp_path / "written.csv"
    rules = [{"columns": ["amount"], "kind": "is_empty", "fill": MARK},
             {"columns": ["amount"], "kind": "sql", "sql": two_statements(target), "fill": OTHER}]
    lines = refusals(env, {"data": data(amount=[1.0, 2.0]), "stylize": stylizer(rules=rules)},
                     ["data.table -> stylize.table"])

    named = [line for line in lines if "stylize" in line and re.search(r"\brule 2\b.*\bsql\b", line, re.I)]
    assert named and any(re.search(r"statement|one (condition|expression)|;", line.split("rule 2", 1)[1], re.I)
                         for line in named), lines
    assert not target.exists(), "Validate wrote the file"


@pytest.mark.invariant("TS-3")
def test_a_run_with_a_condition_of_more_than_one_statement_writes_no_file_and_names_the_rule(env, home, tmp_path):
    """A rule sees only its table: the same condition (it writes a file with COPY) as rule 2. The engine's run is
    refused before it starts or fails at the Stylizer, naming rule 2 (sql); the file is not written."""
    target = tmp_path / "written.csv"
    rules = [{"columns": ["amount"], "kind": "is_empty", "fill": MARK},
             {"columns": ["amount"], "kind": "sql", "sql": two_statements(target), "fill": OTHER}]
    blocks = {"data": data(amount=[1.0, 2.0]), "stylize": stylizer(rules=rules)}
    try:
        failed_naming(env, home, blocks, ["data.table -> stylize.table"], r"\brule 2\b.*\bsql\b")
    finally:  # (the file written is the failure, whatever the run said)
        assert not target.exists(), f"the run wrote {target.name}: {target.read_text(encoding='utf-8')!r}"


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("reader", ["read_text", "read_csv", "a file named in FROM", "read_blob", "glob"])
def test_a_condition_that_reads_a_file_fails_the_run_naming_the_rule(env, home, tmp_path, reader):
    """A rule sees only its table: rule 1's condition, written by hand and one expression, is true for n = 3 only if
    it reads a file made for the test (with read_text, read_csv, a file named in FROM, read_blob, or glob listing a
    folder). The engine's run fails at the Stylizer (or is refused), naming rule 1 (sql); it does not style the row
    from what the file says."""
    line = file_readers(tmp_path)[reader]
    blocks = {"data": data(n=[1, 2, 3]),
              "stylize": stylizer(rules=[{"columns": ["n"], "kind": "sql", "sql": line, "fill": MARK}])}

    failed_naming(env, home, blocks, ["data.table -> stylize.table"], r"\brule 1\b.*\bsql\b")


@pytest.mark.invariant("TS-3")
def test_a_condition_holding_a_semicolon_in_a_text_or_a_comment_is_one_statement_and_runs(env, home):
    """Refusing more statements does not refuse one: a condition whose text value holds a semicolon, with a comment
    holding one too, is one expression. Validate takes it and the run fills the row whose region is "a;b"."""
    line = "\"region\" = 'a;b' -- north; south"
    blocks = {"data": data(region=["north", "a;b", "south"]),
              "stylize": stylizer(rules=[{"columns": ["region"], "kind": "sql", "sql": line, "fill": MARK}])}
    checked = env.taskloom("validate", write_flow(env.root / "flow.yaml", blocks, ["data.table -> stylize.table"]))
    assert checked.returncode == 0, f"Validate refused it: {checked.stdout}{checked.stderr}"

    grid = Grid(styled(env, home, blocks["data"], rules=blocks["stylize"]["config"]["rules"]))
    assert marked(grid.cells("region")) == [2], f"the rule fills rows {marked(grid.cells('region'))}, not 2"

