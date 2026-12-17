"""Stage 8b's engine, command line and Send to server, where mutation testing left them unguarded: what Validate and a
run say of totals rows and colour scales typed by hand (docs/promises/table-stylizer.yaml: TS-15, TS-16), the totals'
numbers and lines, the scales' fills at their ends, the Table look in Settings in Send Email and HTML Template, which
flows a refused look fails at Validate, `taskloom look status | receive` as the PC runs them on a server, and the Send
to server window's states and buttons (TS-17).

Through the real entry points: `taskloom validate` and `taskloom look` on the command line, a flow file run as
`taskloom run` runs it (in this process, tests/table_stylizer_output.py), and the editor window with real clicks (the
`win` fixture) for Send to server, its servers the tests' SSH servers (tests/test_table_look_send.py). Made-up data
only.

What the tests take as given:
- Validate's and a run's words are the ones the user reads, each line exactly: Validate says every problem it finds,
  one per line, each naming the block and the setting ("Totals rows: row 2, total: ..."; "Rules: rule 1
  (colour_scale): ..."); a run that cannot work out a totals cell or a scale names it and says why.
- docs/guide.md, Totals rows: a count shows as a whole number with the column's thousands separator and marks; any
  other total in the column's format, a column of whole numbers with no format set as a whole number; Standard
  deviation and Variance are of a sample, so two values are enough; the line above the totals is twice the table's
  border (at most 8 px), drawn whatever the borders; with the borders "outside", the outer edge of the table goes
  around the totals rows too, which stand under their columns (numbers to the right, as the body's).
- docs/guide.md, Colour scales: a number at or below the lowest point gets the lowest colour, at or above the highest
  the highest, -inf the lowest, inf and nan the highest; a colour is written #rrggbb in lower case (TS-5's list).
- docs/guide.md, Table look: a look's "none" fill is no fill (a header or stripe of none is white, as the rows); what
  the look sets wins over an HTML Template's own <style>, as a Stylizer's settings do. A value Taskloom refuses in the
  look file fails Validate where a Send Email, HTML Template or Table Stylizer may get a table (design: a Python Code
  output set only to a value written out in its code, or a Stylizer's html, gives none; code Validate cannot read, a
  computed value, code doing more than set names (a loop), an input passed on, a block of your own made from such
  code and any other block may give one).
- `taskloom look status | receive` (the guide's Send to server; the design's "one JSON object each way"): one JSON
  line on standard output, {"ok": false, "why": "bad-input", "message": ...} with `error: <message>` on standard error
  and exit code 2 for what it cannot take; receive copies the look into the Taskloom folder as sent (its keys in their
  order), making the folder if there is none, and {} is Taskloom's own look (no file); status says null for a look
  file Taskloom refuses.
- Picture 17b and the guide's Send to server: each server shows "Asking…" until it answers, its tick not clickable
  meanwhile, and Send waits until all have answered; a Taskloom that does not answer shows "Could not connect: " and
  why, in red, unless its version says it is older than 0.47.0 (a program there that is not Taskloom says no
  version), and a connection lost says so, not that Taskloom did not answer (what Taskloom there said is its answer
  only when it ended before the PC sent its input); an older Taskloom's row is greyed and cannot be ticked; the
  window opens over the Table look window, its two sentences wrapped in it, its column headers whole and its state
  column filling the table; with no SSH connection, or Connections refused, Send to server… says so over the Table
  look window. Its keys are any dialog's, as in Send to server… in the Credentials window: Enter does what Send, the
  default button, does, but on a button Tab gives the focus, which it presses."""

import json
import os
import subprocess
import sys

import paramiko
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402
from shiboken6 import isValid  # noqa: E402

from table_stylizer_output import (MAIL, STYLIZE, declarations, document, html_of, python_table,  # noqa: E402
                                   run_here, styled, stylizer, write_flow)
from taskloom.blocks.logic import write_reusable_block  # noqa: E402
from taskloom.config import Home  # noqa: E402
# (the Send to server window's tests' helpers, their SSH servers and their watch on message boxes, autouse here too)
from test_table_look_send import (COULD_NOT, INTRO, NOT_SENT, NOTE, OLDER, SAME, SERVER,  # noqa: E402, F401
                                  button_of, change_look, click_tick, final, in_send_window, in_table_look, looks,
                                  press, rows, said, servers, states, table_of, tick_only, ticked, wait_for, watch)
assert looks and servers and watch  # (fixtures these tests use)

LOOK_FILE = "table-look.yaml"
LINE = "#d5dce4"  # Taskloom's own border colour (its table look)
REFUSED_LOOK = {"header": {"fill": "blue"}}
TEMPLATE = {"type": "reports.html_template", "config": {"template": "<p>Today</p>{{data}}"}}


def write_look(home, look: dict):
    home.mkdir(parents=True, exist_ok=True)
    (home / LOOK_FILE).write_text(yaml.safe_dump(look, sort_keys=False), encoding="utf-8")


def code(columns: dict) -> str:
    """Python Code making a table of `columns` ({name: its values, as Python writes them})."""
    return "table = pl.DataFrame({" + ", ".join(f"{name!r}: {values}" for name, values in columns.items()) + "})"


def py(source: str, inputs=(), outputs=("table",)) -> dict:
    return {"type": "logic.python", "config": {"inputs": list(inputs), "outputs": list(outputs), "code": source}}


def validated(env, blocks: dict, edges=()) -> tuple[int, list[str]]:
    """`taskloom validate` of a flow of `blocks`: (its exit code, its error lines)."""
    checked = env.taskloom("validate", write_flow(env.root / "flow.yaml", blocks, edges))
    return checked.returncode, [line for line in checked.stderr.splitlines() if line.startswith("error:")]


# --- Validate: totals rows, colour scales and the look file, typed by hand --------------------------------------------

@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-17")
def test_validate_says_each_totals_row_scale_and_look_problem_on_its_own_line_in_its_own_words(env):
    """Four totals rows typed by hand, each wrong in its own way (not a map, a cell with neither metric nor text, a
    column name written as a number, a p on Sum); a scale on two columns and the whole row; one of 2 colours with a
    middle; a scale whose typed lowest, middle and highest are the same number (accepted: none is above another); and a
    look file with an unknown key and a refused colour: each problem is a line of its own, every one said."""
    data = py(code({"region": ["north", "south"], "n": [1, 2], "m": [3, 4]}))
    totals = [["just text", {"total": {}}, {7: {"text": "x"}}, {"total": {"metric": "sum", "p": 50}}]]
    scales = [{"columns": ["n", "m"], "kind": "colour_scale", "colours": ["#ffffff", "#000000"], "row": True},
              {"columns": ["n"], "kind": "colour_scale", "colours": ["#ffffff", "#000000"], "mid": 1}]
    even = [{"columns": ["n"], "kind": "colour_scale", "colours": ["#ffffff", "#808080", "#000000"],
             "low": 1, "mid": 1, "high": 1}]
    write_look(env.home, {"columns": {"n": {"bold": True}}, **REFUSED_LOOK})

    code_, lines = validated(env, {"data": data, "totals": stylizer({"totals_rows": totals[0]}),
                                   "scales": stylizer({"rules": scales}), "even": stylizer({"rules": even})},
                             ["data.table -> totals.table", "data.table -> scales.table", "data.table -> even.table"])

    assert code_ == 2 and lines == [
        "error: totals: Totals rows: row 1: 'just text' is not a map of the columns' names to their cells",
        "error: totals: Totals rows: row 2, total: write a metric or a text, one of them",
        "error: totals: Totals rows: row 3: 7 is not a column name: write it as a text",
        "error: totals: Totals rows: row 4, total: p: Percentile takes a number from 0 to 100, and only Percentile "
        "takes one",
        "error: scales: Rules: rule 1 (colour_scale): columns: a colour scale is on one column: write one",
        "error: scales: Rules: rule 1 (colour_scale): row: a colour scale fills each cell by its own number, never the "
        "whole row",
        "error: scales: Rules: rule 2 (colour_scale): mid: a scale of 2 colours has no middle: take mid away, or give "
        "it 3 colours",
        f"error: the Table look in Settings: {env.home / LOOK_FILE}: unknown key 'columns' (the keys are table, "
        "header, body, stripes); header: fill: 'blue' is not a colour: write #rrggbb or none"], lines


# --- Validate: which flows a refused look fails -----------------------------------------------------------------------

KEEP = "# the table goes on as it came"
MADE = py(code({"Item": ["Paper"]}))
MAY_GIVE = {  # case: (the blocks before the template, the edges between them, its line from `data`, whether a table
    # may come along it)
    "Python Code whose code Validate cannot read": (
        {"data": py("table = pl.DataFrame({'Item': ['Paper']}")}, [], "data.table", True),
    "Python Code setting its output to a computed value": ({"data": MADE}, [], "data.table", True),
    "Python Code making its table in a loop": ({"data": py(
        "items = []\nfor n in range(3):\n    items.append(f'Item {n}')\ntable = pl.DataFrame({'Item': items})")},
        [], "data.table", True),
    "Python Code with no code yet": ({"data": py("")}, [], "data.table", False),
    "Python Code passing on the table it gets": (
        {"made": MADE, "data": py(KEEP, inputs=["table"])}, ["made.table -> data.table"], "data.table", True),
    "a block of your own passing on the table it gets": (
        {"made": MADE, "data": {"type": "user.keep_the_table", "config": {}}}, ["made.table -> data.table"],
        "data.table", True),
    "DuckDB SQL": ({"data": {"type": "data.duckdb_sql", "config": {"inputs": [], "sql": "select 'Paper' as item"}}},
                   [], "data.result", True),
    "a Table Stylizer's html": (
        {"count": py("stores = 42", outputs=["stores"]), "data": stylizer({})}, ["count.stores -> data.table"],
        "data.html", False),
}


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("case", list(MAY_GIVE))
def test_a_refused_look_fails_validate_only_where_a_line_may_bring_a_table_to_html_template(env, case):
    blocks, edges, line, may = MAY_GIVE[case]
    write_look(env.home, REFUSED_LOOK)
    write_reusable_block(Home(env.home).blocks_dir, "Keep the table", "Passes its table on", "table: a table",
                         {"inputs": ["table"], "outputs": ["table"], "use_environment": False, "code": KEEP})

    code_, lines = validated(env, {**blocks, "body": TEMPLATE}, [*edges, f"{line} -> body.data"])

    refused = (f"error: the Table look in Settings: {env.home / LOOK_FILE}: header: fill: 'blue' is not a colour: "
               "write #rrggbb or none")
    if may:
        assert code_ == 2 and lines == [refused], lines
    else:
        assert code_ == 0 and lines == [], lines


# --- a run: what it cannot work out -----------------------------------------------------------------------------------

CANNOT = {  # case: (the table's columns, the Stylizer's settings, what the run says)
    "a colour scale on a text column": (
        {"region": ["north", "south"], "n": [1, 2]},
        {"rules": [{"columns": ["region"], "kind": "colour_scale", "colours": ["#ffffff", "#000000"]}]},
        'Rules: rule 1 (colour_scale) on "region": a colour scale blends numbers, and this column holds text: pick a '
        "column of numbers, or make it one first (e.g. in a DuckDB SQL block)"),
    "Sum of a text column": (
        {"region": ["north", "south"], "n": [1, 2]},
        {"totals_rows": [{"region": {"text": "Total"}}, {"region": {"metric": "sum"}}]},
        "Totals rows: row 2, region: sum is not a metric of a text column (its metrics: count, count_distinct, "
        "count_empty, most_common)"),
    "a totals cell on a column the table lacks": (
        {"region": ["north", "south"], "n": [1, 2]},
        {"totals_rows": [{"n": {"metric": "sum"}}, {"units": {"metric": "sum"}}]},
        "Totals rows: row 2: units is not in this table (its columns: region, n)"),
}


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-16")
@pytest.mark.parametrize("case", list(CANNOT))
def test_a_run_says_which_totals_cell_or_scale_it_cannot_work_out_and_why(env, smtp, case):
    columns, settings, message = CANNOT[case]
    blocks = {"data": python_table(code(columns)), STYLIZE: stylizer(settings), "mail": MAIL}
    path = write_flow(env.root / "flow.yaml", blocks, ["data.table -> stylize.table", "stylize.html -> mail.body"])

    result, failed = run_here(env, path)

    assert result.status == "failed" and failed.get(STYLIZE) == message, failed


# --- totals: their numbers and their lines ----------------------------------------------------------------------------

@pytest.mark.invariant("TS-15")
def test_totals_show_counts_with_the_columns_marks_sums_in_their_format_and_a_sample_spread_of_two_values(env, smtp):
    """1,200 rows, the first 3 shown: Count and Sum of a column of whole numbers with no thousands separator; Count of
    one written 1.234,56; Sum of whole numbers set to 2 decimals; Standard deviation and Variance of a column holding
    only two numbers (1 and 3: sqrt 2 and 2)."""
    data = code({"plain": "list(range(1, 1201))", "dotted": "[1] * 1200", "money": "[1] * 1200",
                 "pair": "[1.0, 3.0] + [None] * 1198"})
    config = {"first_rows": 3,
              "columns": {"plain": {"number": {"thousands": False}}, "dotted": {"number": {"marks": "1.234,56"}},
                          "money": {"number": {"format": "number", "decimals": 2}}},
              "totals_rows": [{"plain": {"metric": "count"}, "dotted": {"metric": "count"},
                               "money": {"metric": "sum"}, "pair": {"metric": "standard_deviation"}},
                              {"plain": {"metric": "sum"}, "pair": {"metric": "variance"}}]}

    table = styled(env, smtp, data, config)

    assert table.texts()[3:] == [["1200", "1.200", "1,200.00", "1.41"], ["720600", "", "", "2.00"]], table.texts()
    assert table.note == "Showing 3 of 1,200 rows; totals cover all 1,200.", table.note


def sides(cell) -> dict:
    return {side: cell.style.get(f"border-{side}") for side in ("top", "right", "bottom", "left")}


@pytest.mark.invariant("TS-15")
def test_the_outside_border_goes_around_two_totals_rows_with_the_line_above_twice_the_border(env, smtp):
    """Borders "outside", Taskloom's own 1 px border: the header's top, each row's ends and the last totals row's
    bottom are drawn, nothing else but the line above the totals (2 px); a totals cell under a number column is to
    the right, as that column's body. A 6 px border: the line above is 8 px, its most."""
    data = code({"region": ["north", "south", "east"], "runs": [12, 7, 30], "share": [0.25, 0.5, 0.25]})
    totals = [{"region": {"text": "Total"}, "runs": {"metric": "sum"}, "share": {"metric": "sum"}},
              {"region": {"text": "Average"}, "runs": {"metric": "average"}, "share": {"metric": "average"}}]

    table = styled(env, smtp, data, {"table": {"borders": "outside"}, "totals_rows": totals})

    edge, line = f"1px solid {LINE}", f"2px solid {LINE}"
    grid = [table.header] + table.rows
    assert len(grid) == 6, table.texts()
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            top = edge if r == 0 else line if r == 4 else "none"
            wanted = {"top": top, "right": edge if c == 2 else "none", "bottom": edge if r == 5 else "none",
                      "left": edge if c == 0 else "none"}
            assert sides(cell) == wanted, f"row {r}, column {c} ({cell.text!r}): {sides(cell)}"
    for k in (3, 4):
        assert [cell.style.get("text-align") for cell in table.rows[k]] == ["left", "right", "right"], table.rows[k]

    thick = {"borders": "outside", "border": {"width": 6, "style": "solid", "color": "#000000"}}
    table = styled(env, smtp, data, {"table": thick, "totals_rows": totals})

    assert [sides(cell)["top"] for cell in table.rows[3]] == ["8px solid #000000"] * 3, table.rows[3]


# --- colour scales at their ends --------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-16")
def test_a_scale_gives_its_end_colours_in_lower_case_at_and_past_its_ends_when_the_middle_is_an_end(env, smtp):
    """A 3-colour scale typed in capitals on three columns: one whose median is its lowest number, one whose median is
    its highest, and one of -inf, inf, nan, 1 and 2."""
    colours = ["#FF0000", "#FFFF00", "#00FF00"]
    data = code({"low": [0, 0, 0, 0, 10], "high": [0, 10, 10, 10, 10],
                 "odd": "[float('-inf'), float('inf'), float('nan'), 1.0, 2.0]"})
    rules = [{"columns": [name], "kind": "colour_scale", "colours": colours} for name in ("low", "high", "odd")]

    table = styled(env, smtp, data, {"rules": rules})

    red, green = "#ff0000", "#00ff00"
    fills = {name: [cell.style.get("background-color") for cell in table.column(name)] for name in table.names}
    assert fills == {"low": [red, red, red, red, green], "high": [red, green, green, green, green],
                     "odd": [red, green, green, red, green]}, fills


# --- the Table look in Send Email and HTML Template -------------------------------------------------------------------

def data_table(html: str):
    """The email's one data table: the table with header cells, holding no other."""
    found = [t for t in document(html).all("table") if not t.all("table") and t.all("th")]
    assert len(found) == 1, f"{len(found)} data tables in {html[:500]}"
    return found[0]


def style_of(element) -> dict:
    return dict(declarations(element.attrs.get("style") or ""))


@pytest.mark.invariant("TS-17")
def test_a_look_of_no_header_fill_and_no_stripes_gives_send_email_a_white_header_and_white_rows(env, smtp):
    write_look(env.home, {"header": {"fill": "none"}, "stripes": {"fill": "none"}})
    path = write_flow(env.root / "flow.yaml", {"data": python_table(code({"Item": ["Paper", "Toner", "Labels"],
                                                                         "Count": [1200, 14, 350]})), "mail": MAIL},
                      ["data.table -> mail.body"])

    done = env.taskloom("run", path)

    assert done.returncode == 0, done.stderr
    table = data_table(html_of(smtp.messages[-1]))
    heads = [(th.attrs.get("bgcolor"), style_of(th).get("background-color")) for th in table.all("th")]
    assert heads == [("#ffffff", "#ffffff")] * 2, heads
    lines = [tr.attrs.get("bgcolor") for tr in table.all("tr") if tr.all("td")]
    assert lines == ["#ffffff"] * 3, lines


@pytest.mark.invariant("TS-17")
def test_the_looks_stripes_win_over_an_html_templates_own_cell_fill(env, smtp):
    write_look(env.home, {"stripes": {"fill": "#ddeeff"}})
    template = {"type": "reports.html_template",
                "config": {"template": "<style>td {background-color: #fafafa}</style>{{data}}"}}
    path = write_flow(env.root / "flow.yaml", {
        "data": python_table(code({"Item": ["Paper", "Toner", "Labels"], "Count": [1200, 14, 350]})),
        "body": template, "mail": MAIL}, ["data.table -> body.data", "body.html -> mail.body"])

    done = env.taskloom("run", path)

    assert done.returncode == 0, done.stderr
    table = data_table(html_of(smtp.messages[-1]))
    fills = [[style_of(td).get("background-color") for td in tr.all("td")] for tr in table.all("tr") if tr.all("td")]
    assert fills == [["#fafafa"] * 2, ["#ddeeff"] * 2, ["#fafafa"] * 2], fills


# --- taskloom look status | receive, as the PC runs them on a server --------------------------------------------------

def look_command(env, words: str, given: str, home=None) -> subprocess.CompletedProcess:
    """`taskloom look <words>` with `given` on standard input, in the Taskloom folder `home` (the env's if None)."""
    folder = env.home if home is None else home
    return subprocess.run([sys.executable, "-m", "taskloom.cli", "look", *words.split()], input=given, text=True,
                          capture_output=True, cwd=env.root, timeout=120,
                          env={**env.env, "TASKLOOM_HOME": str(folder)})


def answer(done: subprocess.CompletedProcess):
    """Its one JSON line."""
    assert done.stdout.count("\n") == 1, f"not one line: {done.stdout!r}"
    return json.loads(done.stdout)


BAD_INPUT = {  # case: (words, what came on standard input, what it says)
    "status of what is not JSON": ("status", "look please", "what came on standard input is not one JSON object"),
    "receive of a list": ("receive", "[1]", "what came on standard input has no look"),
    "receive of a look with two refused values": (
        "receive", json.dumps({"look": {"header": {"fill": "blue"}, "stripes": {"fill": "#12345"}}}),
        "the look sent: header: fill: 'blue' is not a colour: write #rrggbb or none; stripes: fill: '#12345' is not "
        "a colour: write #rrggbb or none"),
}


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("case", list(BAD_INPUT))
def test_taskloom_look_says_what_it_cannot_take_in_one_json_line_and_on_standard_error(env, case):
    words, given, message = BAD_INPUT[case]

    done = look_command(env, words, given)

    assert (done.returncode, answer(done), done.stderr) == (
        2, {"ok": False, "why": "bad-input", "message": message}, f"error: {message}\n"), done
    assert not (env.home / LOOK_FILE).exists(), "a look was kept"


@pytest.mark.invariant("TS-17")
def test_taskloom_look_receive_copies_the_look_as_sent_into_a_new_taskloom_folder_and_status_reads_it(env):
    home = env.root / "server" / "people" / ".taskloom"
    look = {"table": {"size": 14, "fill": "#eef3f8"}, "header": {"fill": "#1f4e79", "bold": False}}

    done = look_command(env, "receive", json.dumps({"look": look}), home)

    assert (done.returncode, answer(done)) == (0, {"ok": True, "look": look}), done
    kept = yaml.safe_load((home / LOOK_FILE).read_text(encoding="utf-8"))
    assert kept == look and [list(kept), list(kept["table"]), list(kept["header"])] == [
        ["table", "header"], ["size", "fill"], ["fill", "bold"]], kept
    assert answer(look_command(env, "status", "{}", home)) == {"ok": True, "look": look}

    for _ in range(2):  # (Taskloom's own: no file, whether there was one or not)
        done = look_command(env, "receive", json.dumps({"look": {}}), home)
        assert (done.returncode, answer(done)) == (0, {"ok": True, "look": {}}), done
        assert not (home / LOOK_FILE).exists()

    write_look(home, REFUSED_LOOK)
    done = look_command(env, "status", "{}", home)
    assert (done.returncode, answer(done)) == (0, {"ok": True, "look": None}), done


# --- Send to server… in the Table look window -------------------------------------------------------------------------

# A Taskloom of 0.47.0 on a server that takes 4 s to answer `look`, and then fails with an error line.
SLOW = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "taskloom 0.47.0"; exit 0; fi
sleep 4
echo "taskloom: the Taskloom folder is being moved" >&2
exit 1
"""
# Another program where Taskloom's command should be: it says a version, not as Taskloom does, and has no `look`.
OTHER = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "report-tool 0.9"; exit 0; fi
echo "report-tool: unknown command '$1'" >&2
exit 2
"""
NO_ANSWER = COULD_NOT + "Taskloom on the server did not answer ({})"
ASKING = "Asking…"


def as_command(server, script: str):
    """`script` as the server's ~/taskloom/taskloom (the command of a server with no keeper entry)."""
    command = server.home / "taskloom" / "taskloom"
    command.write_text(script, encoding="utf-8")
    command.chmod(0o755)


def state_item(dialog, name: str):
    table = table_of(dialog)
    (r,) = [r for r in range(table.rowCount()) if table.item(r, 0).text() == name]
    return table.item(r, 1)


def red(dialog, name: str) -> bool:
    """Whether the row's state is written in red."""
    colour = state_item(dialog, name).data(Qt.ForegroundRole)
    if colour is None:
        return False
    colour = colour.color() if hasattr(colour, "color") else colour
    return colour.red() > 150 and colour.green() < 100 and colour.blue() < 100


def greyed(dialog, name: str) -> bool:
    return not state_item(dialog, name).flags() & Qt.ItemIsEnabled


@SERVER
@pytest.mark.invariant("TS-17")
def test_a_server_still_asked_says_asking_its_tick_and_send_wait_and_cancel_then_leaves_no_error(
        env, smtp, servers, looks, win, monkeypatch):
    """quick-01 answers at once (Not sent yet: this computer has a look, it none); slow-01 answers after 4 s, and then
    that its Taskloom did not answer, though its version is 0.47.0: while it is asked its row says so, a click on its
    tick changes nothing and Send waits, though quick-01 is ticked. The second time the window is left with Cancel
    while the servers are asked: their late answers change nothing and raise nothing."""
    quick, slow = servers("quick-01", "slow-01", older=("slow-01",))
    as_command(slow, SLOW)
    change_look(win, monkeypatch, looks[0])

    def first(dialog, session):
        wait_for(lambda: rows(dialog)["quick-01"].state == NOT_SENT, 60, "quick-01 never answered")
        assert rows(dialog)["slow-01"].state == ASKING, rows(dialog)
        assert rows(dialog)["quick-01"].ticked and not button_of(dialog, "Send").isEnabled(), "Send did not wait"
        click_tick(dialog, "slow-01")
        assert not rows(dialog)["slow-01"].ticked, "the tick of a server still asked was clicked"
        assert rows(dialog)["slow-01"].state == ASKING, "slow-01 answered too soon for this test"

        shown = states(dialog)
        assert said(shown) == {"quick-01": NOT_SENT,
                               "slow-01": NO_ANSWER.format("taskloom: the Taskloom folder is being moved")}, shown
        assert [red(dialog, "quick-01"), red(dialog, "slow-01")] == [False, True]
        assert [greyed(dialog, "quick-01"), greyed(dialog, "slow-01")] == [False, False]
        assert button_of(dialog, "Send").isEnabled()
        click_tick(dialog, "quick-01")
        assert not button_of(dialog, "Send").isEnabled(), "Send stayed enabled with nothing ticked"
        click_tick(dialog, "quick-01")
        assert button_of(dialog, "Send").isEnabled()
        press(dialog, "Cancel")

    in_send_window(win, first)

    def second(dialog, session):
        assert said(rows(dialog)) == {"quick-01": ASKING, "slow-01": ASKING}
        press(dialog, "Cancel")

    in_send_window(win, second)
    QTest.qWait(9000)  # (quick-01's answer, then slow-01's 4 s, come to a window that is gone)
    assert not (quick.folder / LOOK_FILE).exists() and not (slow.folder / LOOK_FILE).exists()


@SERVER
@pytest.mark.invariant("TS-17")
def test_a_program_that_is_not_taskloom_cannot_connect_and_an_older_taskloom_is_greyed_in_a_window_over_the_look(
        env, smtp, servers, win):
    """other-01's command is another program, which says its own version and has no `look`; archive-01 runs Taskloom
    0.46.1. Taskloom's own look here."""
    other, _ = servers("other-01", "archive-01", older=("other-01", "archive-01"))
    as_command(other, OTHER)

    def steps(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"other-01": NO_ANSWER.format("report-tool: unknown command 'look'"),
                               "archive-01": OLDER}, shown
        assert [red(dialog, "other-01"), red(dialog, "archive-01")] == [True, False]
        assert [greyed(dialog, "other-01"), greyed(dialog, "archive-01")] == [False, True]

        parent = dialog.parentWidget()
        assert parent is not None and parent.windowTitle() == "Table look", parent
        table = table_of(dialog)
        header = table.horizontalHeader()
        assert table.columnWidth(0) >= header.sectionSizeHint(0), "the header Server connection is cut off"
        older = table.visualItemRect(state_item(dialog, "archive-01"))
        assert older.width() >= QFontMetrics(table.font()).horizontalAdvance(OLDER), "the older state is cut off"
        for words in (INTRO, NOTE):
            (label,) = [w for w in dialog.findChildren(QLabel) if w.text() == words]
            metrics = QFontMetrics(label.font())
            assert dialog.width() < metrics.horizontalAdvance(words), (
                f"the window is {dialog.width()} px wide: {words[:30]}… is not wrapped in it")
            assert label.height() >= 2 * metrics.lineSpacing(), f"{words[:30]}… is on one line"

    in_send_window(win, steps)


@SERVER
@pytest.mark.invariant("TS-17")
def test_a_connection_lost_before_the_look_goes_says_so_not_that_taskloom_did_not_answer(
        env, smtp, servers, looks, win, monkeypatch):
    """lost-01's connection is lost after `taskloom look receive` started there but before the PC sent it the look,
    as a PC on a network that drops gets it: its row says the connection was lost, and the look stays as it was."""
    (lost,) = servers("lost-01")
    change_look(win, monkeypatch, looks[0])
    sendall = paramiko.Channel.sendall

    def dropped(channel, data):
        channel.get_transport().close()
        wait_for(lambda: channel.closed, 30, "the connection stayed open")
        return sendall(channel, data)

    def steps(dialog, session):
        assert said(states(dialog)) == {"lost-01": NOT_SENT}
        monkeypatch.setattr(paramiko.Channel, "sendall", dropped)
        press(dialog, "Send")
        wait_for(lambda: final(rows(dialog)["lost-01"].state), 60, "lost-01's row never said what came of it")
        monkeypatch.setattr(paramiko.Channel, "sendall", sendall)
        assert said(rows(dialog)) == {"lost-01": COULD_NOT + "Socket is closed"}
        assert red(dialog, "lost-01")
        press(dialog, "Cancel")

    in_send_window(win, steps)
    assert not (lost.folder / LOOK_FILE).exists()


def shown(dialog) -> bool:
    return isValid(dialog) and dialog.isVisible()


def enter(dialog):
    """Enter pressed, as a person presses it, where the focus is in the window."""
    focus = QApplication.focusWidget()
    assert focus is not None and focus.window() is dialog, f"nothing in the window has the focus: {focus!r}"
    QTest.keyClick(focus, Qt.Key_Return)


def tab_to(widget):
    """Tab pressed, as a person presses it, until `widget` has the focus."""
    for _ in range(20):
        if widget.hasFocus():
            return
        QTest.keyClick(QApplication.focusWidget() or widget.window(), Qt.Key_Tab)
        QTest.qWait(10)
    raise AssertionError(f"Tab never gives {widget.text()} the focus")


@SERVER
@pytest.mark.invariant("TS-17")
def test_enter_sends_the_look_to_the_ticked_server_and_on_cancel_given_the_focus_by_tab_closes_the_window(
        env, smtp, servers, looks, win, monkeypatch):
    """Once the servers have answered and send-01 is ticked, Enter does what Send does: send-01 gets the look and its
    row says so, keep-01, not ticked, gets nothing, and the window stays open. In the window opened again, keep-01
    ticked, Tab to Cancel and Enter close the window, sending nothing."""
    sent, kept = servers("send-01", "keep-01")
    change_look(win, monkeypatch, looks[0])
    here = yaml.safe_load((env.home / LOOK_FILE).read_text(encoding="utf-8"))

    def enter_sends(dialog, session):
        assert said(states(dialog)) == {"send-01": NOT_SENT, "keep-01": NOT_SENT}
        tick_only(dialog, ["send-01"])
        assert button_of(dialog, "Send").isEnabled()
        enter(dialog)

        def over() -> bool:
            if not shown(dialog):
                return True
            state = rows(dialog)["send-01"].state
            return final(state) and state != NOT_SENT

        wait_for(over, 90, "after Enter the window neither closed nor showed send-01's new state")
        assert shown(dialog), (f"Enter closed the window; send-01 "
                               f"{'got' if (sent.folder / LOOK_FILE).exists() else 'did not get'} the look")
        assert said(rows(dialog)) == {"send-01": SAME, "keep-01": NOT_SENT}
        press(dialog, "Cancel")

    in_send_window(win, enter_sends)
    assert yaml.safe_load((sent.folder / LOOK_FILE).read_text(encoding="utf-8")) == here
    assert not (kept.folder / LOOK_FILE).exists()

    def tab_to_cancel(dialog, session):
        shown_ = states(dialog)
        assert said(shown_) == {"send-01": SAME, "keep-01": NOT_SENT} and ticked(shown_) == {"keep-01"}, shown_
        assert button_of(dialog, "Send").isEnabled()
        tab_to(button_of(dialog, "Cancel"))
        enter(dialog)
        wait_for(lambda: not shown(dialog), 30, "Enter on Cancel left the window open")

    in_send_window(win, tab_to_cancel)
    assert not (kept.folder / LOOK_FILE).exists(), "Enter on Cancel sent the look"


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("connections, message", [
    ("mailer:\n  kind: smtp\n  host: 127.0.0.1\n",
     "No server in Connections: add an SSH connection to the server first"),
    ("mailer: just text\n",
     "connections.yaml: connection 'mailer' needs a 'kind'\n\nIt is in {home}: put it right, then try again."),
], ids=["no SSH connection", "Connections refused"])
def test_send_to_server_says_over_the_table_look_window_when_there_is_no_server_to_send_to(
        env, win, monkeypatch, connections, message):
    told = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a: told.append(a) or QMessageBox.Ok))

    def steps(window):
        (env.home / "connections.yaml").write_text(connections, encoding="utf-8")
        press(window, "Send to server…")
        assert told == [(window, "Send to server", message.format(home=env.home))], told
        press(window, "Cancel")

    in_table_look(win, steps)
