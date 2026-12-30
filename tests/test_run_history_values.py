"""Run history says what came into a block and what went out of it (docs/promises/run-values.yaml, RH-1 to RH-3, and
CX-2 of docs/promises/panels-in-context.yaml): with a block selected, each run's row has a line for every input hole
and every output hole, never a secret; and a click on a row shows that run's outputs in Data preview.

Through real runs (the editor's Run now, `taskloom run`, the scheduler service) and the real editor: the block is
clicked on the canvas, the rows are read as Run history shows them. The history file itself is only opened to search it
for secrets, to make it one that Taskloom 0.48 wrote, to make 10,000 runs of one, and to make a run years old."""

import contextlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication  # noqa: E402

from taskloom.registry import discover  # noqa: E402
from tests.ports import closed_port  # noqa: E402
from tests.test_history_list_scheduled import double_click, finished_runs, scheduler_service  # noqa: E402
from tests.test_lines import click_row, run_elsewhere, shown, wait_runs  # noqa: E402
from tests.test_log_in_context import run_now, under  # noqa: E402
from tests.test_log_runs_from_elsewhere import TWO_LOOKS  # noqa: E402
from tests.test_loop_container import INSIDE, at_the_same_time, inside  # noqa: E402
from tests.test_panels_in_context import (click_empty_canvas, history_rows, nothing_in_the_preview,  # noqa: E402
                                          preview_data, runs_listed, texts)
from tests.test_paths_editor_running import MANUAL, eventually, open_the_editor, write_blocks  # noqa: E402

NONE = ["–"]  # no inputs, or no outputs
NOT_KEPT = ["not kept"]  # the inputs of a run that an earlier Taskloom wrote
ORDER = ("after", "done", "error")  # holes that only set the order, or that a run that went well does not use
BLOCKS_RUNS = ["Run", "Started", "Started by", "Status", "Duration", "Tries", "Inputs", "Outputs", "Error"]
BACK = "Back to the latest"  # the button in Data preview while it shows an earlier run
ROWS = "table, 2 rows × 2 columns"


# --- what Run history and Data preview show ---------------------------------------------------------------------------

def row_of(win, run: int) -> dict[str, str]:
    """The row of `run` in Run history as it is on screen, {column: text}."""
    (row,) = [row for row in history_rows(win) if row["Run"] == str(run)]
    return row


def values(win, run: int, column: str) -> list[str]:
    """What the row of `run` says in the column Inputs or Outputs: a line for each hole that had a value ("rows: table,
    1,204 rows × 8 columns"), or NONE, or NOT_KEPT. Lines of the holes that only set the order are left out here: Run
    history may list them or not. The columns are there with a block selected; a cell's text has a hole on each line."""
    row = row_of(win, run)
    assert column in row, f"Run history has no column {column} with a block selected, only {list(row)}"
    lines = row[column].split("\n")
    return [line for line in lines if not line.startswith(tuple(f"{hole}: " for hole in ORDER))] or NONE


def came(win, run: int) -> list[str]:
    return values(win, run, "Inputs")


def went(win, run: int) -> list[str]:
    return values(win, run, "Outputs")


def previewed_run(win) -> int | None:
    """The run Data preview says its contents are of ("run #129 · 2026-12-27 07:00:00"); None: it names none."""
    named = {int(n) for n in re.findall(r"run #(\d+) · \d{4}-\d\d-\d\d \d\d:\d\d:\d\d", texts(win.preview))}
    assert len(named) < 2, f"Data preview names several runs: {named}"
    return named.pop() if named else None


def way_back(win) -> QAbstractButton | None:
    """The button in Data preview that goes back to the latest run; None: not offered."""
    return next((button for button in win.preview.findChildren(QAbstractButton)
                 if button.text() == BACK and button.isVisibleTo(win.preview)), None)


# --- what the user does -----------------------------------------------------------------------------------------------

def look_at(win, qtbot, tab, block: str, run: int):
    """Open Run history and click `block` on the canvas; the row of `run` is listed (one of elsewhere within 6 s)."""
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    under(win, qtbot, tab, block)
    assert eventually(qtbot, lambda: run in runs_listed(win)), f"run {run} is not among {runs_listed(win)}"


def click_run(win, run: int):
    """Click the row of `run` in Run history, once."""
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    QApplication.processEvents()  # (a look at the history now; then none between finding the row and the click)
    table, row = win.history_panel.table, runs_listed(win).index(run)
    table.scrollToItem(table.item(row, 0))
    click_row(table, row)


# --- the flows --------------------------------------------------------------------------------------------------------

def python(code: str, takes=(), gives=()) -> dict:
    return {"type": "logic.python", "config": {"inputs": list(takes), "outputs": list(gives), "code": code}}


def flow_of(path: Path, blocks: dict, edges: list, **top) -> Path:
    """manual and `blocks`, side by side on the canvas, six to a row, and one inside a Loop in its box."""
    placed = {name: {**spec, "ui": {"x": 560 * (n % 6), "y": 420 * (n // 6)}}
              for n, (name, spec) in enumerate({"manual": MANUAL, **blocks}.items())}
    for spec in placed.values():
        if INSIDE in spec:
            box = placed[spec[INSIDE]]["ui"]
            spec["ui"] = {"x": box["x"] + 60, "y": box["y"] + 110}
    write_blocks(path, placed, edges)
    if top:
        path.write_text(yaml.safe_dump({**top, **yaml.safe_load(path.read_text())}, sort_keys=False))
    return path


def says_the_file(path: Path) -> Path:
    """manual -> reads, which gives the text of says.txt once go.txt is there, and fails when that is "nothing"; and
    manual -> beside, which always gives it."""
    code = ("import os, time\nwhile not os.path.exists('go.txt'):\n    time.sleep(0.05)\n"
            "text = open('says.txt').read()\nif text == 'nothing':\n    raise ValueError('nothing to read')")
    (path.parent / "go.txt").write_text("")
    return flow_of(path, {"reads": python(code, gives=["text"]),
                          "beside": python("text = 'beside: ' + open('says.txt').read()", gives=["text"])},
                   ["manual.start -> reads.after", "manual.start -> beside.after"])


def ran_saying(win, qtbot, tab, *said: str) -> list[int]:
    """A run of says_the_file's flow for each text; their numbers."""
    runs = []
    for text in said:
        (tab.doc.path.parent / "says.txt").write_text(text)
        runs.append(run_now(win, qtbot, tab))
    return runs


# --- RH-1: every type of block ----------------------------------------------------------------------------------------

class Of(NamedTuple):
    """A type of block in the flow of every_type: its settings; {input hole: (the output it is connected to, how its
    line goes on)}; {output hole: how its line goes on}; the outputs that may have a value or not; and that it fails,
    for one that needs a server that is not here (its inputs came, nothing went out)."""
    config: dict
    takes: dict = {}
    gives: dict = {}
    either: tuple = ()
    fails: bool = False


WORDS, NUMBERS, ITEMS = "source.text", "source.numbers", "source.items"
TABLE = {"table": ("source.rows", ROWS)}
NOWHERE = {"connection": "nowhere"}  # (a server that is down)


def about(pattern: str) -> re.Pattern:
    """A line that goes on with something of `pattern` in it (how a dictionary, a list or a chart reads is free)."""
    return re.compile(pattern)


def every_kind(url: str) -> dict[str, Of]:
    """Each type of block that runs, with every input hole that takes a value connected."""
    return {
        "logic.python": Of({"inputs": ["value"], "outputs": ["out"], "code": "out = value.upper()"},
                           {"value": ("splitter.lines", "words")}, {"out": "WORDS"}),
        "logic.if": Of({"condition": "True"}, {"value": (WORDS, "words")}, {"true": "words"}),
        "logic.wait": Of({"seconds": 0}, {"value": (WORDS, "words")}, {"value": "words"}),
        "logic.splitter": Of({}, {"value": (WORDS, "words")}, {"lines": "words"}),
        "logic.merger": Of({}, {"lines": ("python.out", about("WORDS"))}, {"value": about("WORDS")}),
        "logic.ask_user": Of({"prompt": "Which month?", "default": "May"}, {"value": (WORDS, "words")},
                             {"answer": "May"}),
        "logic.loop": Of({}, {"items": (ITEMS, about("4.*5"))}, {"results": about("40.*50")}, ("item", "index")),
        "logic.inspect": Of({}, {"value": (WORDS, "words")}, {"value": "words"}),
        "data.duckdb_sql": Of({"sql": "select * from input"}, {"input": ("source.rows", ROWS)}, {"result": ROWS}),
        "data.polars": Of({"code": "df"}, TABLE, {"table": ROWS}),
        "data.read_file": Of({"path": "in.csv"}, {}, {"table": ROWS}),
        "data.write_file": Of({"path": "out.csv"}, TABLE, {"file": about(r"out\.csv")}),
        "data.statistics": Of({}, {**TABLE, "extra": (NUMBERS, about("north.*7"))},
                              {"stats": about(r"^table, 2 rows × \d+ columns$"), "charts": about(".")}, ("custom",)),
        "data.detect_anomalies": Of({"date_column": "day", "number_columns": ["n"]}, TABLE,
                                    {"table": about(r"^table, 2 rows × \d+ columns$"), "count": "0",
                                     "anomalies": about(r"^table, 0 rows × \d+ columns$"), "charts": about(".")}),
        "checks.check_file": Of({"path": "in.csv"}, {}, {"files": about(r"in\.csv"), "results": about("^table, ")}),
        "checks.check_table": Of({"row_count": True, "at_least": 1}, TABLE,
                                 {"table": ROWS, "results": about("^table, ")}),
        "db.run_query": Of({"connection": "warehouse", "sql": "select 1"}, {"params": (NUMBERS, about("north.*7"))},
                           fails=True),
        "files.copy": Of({"source": "in.csv", "destination": "copy.csv"}, {}, {"files": about(r"copy\.csv")}),
        "files.move": Of({"source": "old.csv", "destination": "moved.csv"}, {}, {"files": about(r"moved\.csv")}),
        "files.delete": Of({"path": "older.csv"}, {}, {"deleted": about(r"older\.csv")}),
        "servers.ssh_command": Of({"connection": "appserver", "command": "echo hello"}, {},
                                  {"stdout": "hello", "exit_code": "0"}),
        "servers.start_process": Of({**NOWHERE, "command": "ls"}, fails=True),
        "servers.stop_process": Of(NOWHERE, fails=True),
        "servers.health_check": Of({"url": url}, {}, {"healthy": about("url"), "result": about("url")}),
        "servers.remote_extract": Of({**NOWHERE, "archive": "a.zip", "destination": "out"}, fails=True),
        "servers.api_request": Of({"url": url}, {"body": (NUMBERS, about("north.*7"))},
                                  {"response": about("sunny"), "status": "200", "headers": about("(?i)server")}),
        "reports.chart": Of({"x": "day", "y": ["n"]}, TABLE, {"image": about(".")}),
        "reports.html_template": Of({"template": ""}, {"data": (WORDS, about("words"))}, {"html": about("words|<")}),
        "reports.excel": Of({"path": "out.xlsx"}, TABLE, {"file": about(r"out\.xlsx")}),
        "email.send": Of({"connection": "mailer", "to": ["ana@example.com"]},
                         {"body": (WORDS, about("words")), "subject": (WORDS, "words"),
                          "attachments": ("write_file.file", about(r"out\.csv"))}, {"sent": about("ana@example.com")}),
        "reports.table_stylizer": Of({}, TABLE, {"html": about("<")}),
    }


# (a start block takes nothing in; it gives the time it started)
STARTS = {"trigger.manual": {}, "trigger.schedule": {"cron": "0 2 1 1 *"}}
LEFT_OUT = {
    "servers.api_session": "a Session is a box around blocks: it does not run, so no run has a row for it",
}


def every_type(folder: Path, kinds: dict[str, Of]) -> Path:
    """A flow with a block of every type, named after it: the Manual Start starts all but one, which is the
    Schedule's."""
    for name in ("in.csv", "old.csv", "older.csv"):
        (folder / name).write_text("day,n\n2026-01-01,1\n2026-01-02,2\n")
    blocks = {name.split(".")[1]: {"type": name, "config": config} for name, config in STARTS.items()}
    blocks["source"] = python(
        "import datetime as dt\nimport polars as pl\ntext, numbers, items = 'words', {'north': 7}, [4, 5]\n"
        "rows = pl.DataFrame({'day': [dt.date(2026, 1, 1), dt.date(2026, 1, 2)], 'n': [1, 2]})",
        gives=["text", "numbers", "items", "rows"])
    blocks["yearly"] = python("pass")
    edges = ["manual.start -> source.after", "schedule.start -> yearly.after"]
    for type_id, kind in kinds.items():
        name = type_id.split(".")[1]
        blocks[name] = {"type": type_id, "config": kind.config}
        edges += ([f"{source} -> {name}.{hole}" for hole, (source, _) in kind.takes.items()]
                  or [f"manual.start -> {name}.after"])
    blocks["tenfold"] = inside("loop", python("out = item * 10", ["item"], ["out"]))
    edges += ["loop.item -> tenfold.item", "tenfold.out -> loop.result"]
    return flow_of(folder / "every_type.yaml", blocks, edges)


def wrong_lines(lines: list[str], expected: dict, either=()) -> str:
    """'' when `lines` are those of the holes `expected` ({hole: how its line goes on}), in any order; else what is not.
    The holes `either` may be there or not, and a hole without a value may be there with a dash."""
    found = dict(line.split(": ", 1) if ": " in line else (line, "") for line in lines if line not in NONE)
    if not expected and lines != NONE:
        return f"{lines}, not a dash"
    if extra := {hole: said for hole, said in found.items() if hole not in (*expected, *either) and said not in NONE}:
        return f"what no hole had: {extra}"
    return "".join(f"{hole}: {found.get(hole)!r}, not {says!r}; " for hole, says in expected.items()
                   if hole not in found or not (found[hole] == says if isinstance(says, str)
                                                else says.search(found[hole])))


@pytest.fixture
def web():
    """The address of a web server of this computer that answers every request with JSON: the weather, and the headers
    it was sent."""
    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"weather": "sunny", "heard": dict(self.headers)}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    served = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=served.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{served.server_port}/"
    served.shutdown()
    served.server_close()


@pytest.mark.invariant("RH-1")
@pytest.mark.usefixtures("server", "smtp")
def test_every_type_of_block_says_what_came_into_each_hole_and_what_went_out_of_each(web, win, qtbot, tmp_path):
    """A flow with every type of block Taskloom has runs (a new type is in the table above, or this test fails). You
    click one block after the other: Run history says, a line per hole, what came in and what went out, and a dash where
    nothing did. A block whose server is down says what came in, and a dash for what went out."""
    kinds = every_kind(web)
    types = set(discover(None).blocks)
    assert types == {*kinds, *STARTS, *LEFT_OUT}, "a type of block this test does not know"
    with (win.home.root / "connections.yaml").open("a") as connections:  # (after the servers of the fixtures)
        connections.write(yaml.safe_dump({
            "nowhere": {"kind": "ssh", "host": "127.0.0.1", "port": closed_port(), "username": "me",
                        "password": "none"},
            "warehouse": {"kind": "jdbc", "driver": "com.example.Driver", "url": "jdbc:none://127.0.0.1/x"}}))
    flow = every_type(tmp_path, kinds)
    manual = run_elsewhere(win, flow, "--trigger", "manual")
    schedule = run_elsewhere(win, flow, "--trigger", "schedule")
    tab = win.open_flow(flow)

    wrong = {}
    started = Of({}, gives={"start": about(r"\d{4}-\d\d-\d\d")})
    for type_id, kind, run in [*((type_id, kind, manual) for type_id, kind in kinds.items()),
                               ("trigger.manual", started, manual), ("trigger.schedule", started, schedule)]:
        look_at(win, qtbot, tab, type_id.split(".")[1], run)
        row = row_of(win, run)
        if row["Status"] != ("failed" if kind.fails else "success"):
            wrong[type_id] = f"it ended {row['Status']}: {row['Error']}"
            continue
        inputs = wrong_lines(came(win, run), {hole: says for hole, (_, says) in kind.takes.items()})
        outputs = wrong_lines(went(win, run), kind.gives, kind.either)
        if inputs or outputs:
            wrong[type_id] = f"came in: {inputs or 'right'}; went out: {outputs or 'right'}"
    assert not wrong, f"{len(wrong)} of {len(kinds) + len(STARTS)} types: {wrong}"


# --- RH-1 and CX-2: the lines -----------------------------------------------------------------------------------------

@pytest.mark.invariant("CX-2")
def test_a_blocks_run_history_has_inputs_and_outputs_before_the_error(win, qtbot, tmp_path):
    """You click a block: its runs have the columns Inputs and Outputs, between Tries and Error. You click the empty
    canvas: the flow's runs are listed again, with the columns they had."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    (run,) = ran_saying(win, qtbot, tab, "Monday")
    click_empty_canvas(win, qtbot, tab)
    flows = list(row_of(win, run))
    look_at(win, qtbot, tab, "reads", run)
    assert list(row_of(win, run)) == BLOCKS_RUNS
    click_empty_canvas(win, qtbot, tab)
    assert list(row_of(win, run)) == flows
    assert not {"Inputs", "Outputs"} & set(flows)


@pytest.mark.invariant("RH-1")
def test_a_table_a_text_a_number_a_dictionary_and_nothing_have_a_line_each(win, qtbot, tmp_path):
    """One block gives a table, a text of two lines, a number, a dictionary and nothing (None) through five holes to
    the next: a line per hole, in the order of the holes, going out of the first and coming into the second. The first
    takes nothing in and the second gives nothing: a dash."""
    holes = ["rows", "note", "count", "held", "empty"]
    code = ("import polars as pl\nrows = pl.DataFrame({f'c{n}': range(1204) for n in range(8)})\n"
            "note = 'First line\\nSecond line'\ncount = 3\nheld = {'north': 12}\nempty = None")
    tab = win.open_flow(flow_of(tmp_path / "holes.yaml", {"makes": python(code, gives=holes),
                                                          "takes": python("pass", takes=holes)},
                                ["manual.start -> makes.after", *(f"makes.{h} -> takes.{h}" for h in holes)]))
    run = run_now(win, qtbot, tab)
    for block, column, other in (("makes", went, came), ("takes", came, went)):
        look_at(win, qtbot, tab, block, run)
        lines = column(win, run)
        assert [line.split(":")[0] for line in lines] == holes, lines
        rows, note, count, held, _ = lines
        assert (rows, count) == ("rows: table, 1,204 rows × 8 columns", "count: 3")
        assert note.startswith("note: First line")
        assert "north" in held and "12" in held
        assert other(win, run) == NONE


@pytest.mark.invariant("RH-1")
def test_a_long_text_shows_its_first_60_characters_and_an_ellipsis(win, qtbot, tmp_path):
    """A text of 1 MB, one of 61 characters and one of 60 go from a block to the next: the first two show their first
    60 characters and "…", the last is whole."""
    code = "long = '0123456789' * 100_000\nover = long[:61]\nfits = long[:60]"
    holes = ["long", "over", "fits"]
    tab = win.open_flow(flow_of(tmp_path / "long.yaml", {"makes": python(code, gives=holes),
                                                         "takes": python("pass", takes=holes)},
                                ["manual.start -> makes.after", *(f"makes.{h} -> takes.{h}" for h in holes)]))
    run, first = run_now(win, qtbot, tab), "0123456789" * 6
    for block, column in (("makes", went), ("takes", came)):
        look_at(win, qtbot, tab, block, run)
        assert column(win, run) == [f"long: {first}…", f"over: {first}…", f"fits: {first}"]


@pytest.mark.invariant("RH-1")
def test_a_block_in_a_loop_shows_the_last_item_to_end_and_says_so(win, qtbot, tmp_path):
    """A Loop runs its 12 items at the same time, and item 5 ends last: the block inside shows what came in and went
    out for item 5, and that this is the last of 12 items."""
    code = ("import glob, time\nif item == 5:\n    while len(glob.glob('ended_*')) < 11:\n        time.sleep(0.05)\n"
            "    time.sleep(1.5)  # (each has told the run that it ended)\n"
            "open(f'ended_{item}', 'w').close()\nout = f'gave {item}'")
    flow = flow_of(tmp_path / "loop.yaml", {
        "makes": python("items = list(range(1, 13))", gives=["items"]),
        "loop": {"type": "logic.loop", "config": {at_the_same_time(): 12}},
        "work": inside("loop", python(code, ["item"], ["out"]))},
        ["manual.start -> makes.after", "makes.items -> loop.items", "loop.item -> work.item",
         "work.out -> loop.result"])
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    look_at(win, qtbot, tab, "work", run)
    inputs, outputs = "\n".join(came(win, run)), "\n".join(went(win, run))
    assert re.search(r"^item: 5\b", inputs, re.M), inputs
    assert re.search(r"^out: gave 5\b", outputs, re.M), outputs
    assert "last of 12 items" in inputs + outputs


@pytest.mark.invariant("RH-1")
def test_a_block_that_failed_before_it_read_its_input_shows_a_dash_and_its_error(win, qtbot, tmp_path):
    """A Wait block whose Seconds is the flow's month, "May": it fails before it reads the text that came to it. Run
    history shows a dash for what came in and went out, and the error."""
    flow = flow_of(tmp_path / "wait.yaml", {
        "makes": python("text = 'words'", gives=["text"]),
        "waits": {"type": "logic.wait", "config": {"seconds": "{{month}}"}}},
        ["manual.start -> makes.after", "makes.text -> waits.value"],
        params={"month": {"type": "text", "value": "May"}})
    run = run_elsewhere(win, flow)
    tab = win.open_flow(flow)
    look_at(win, qtbot, tab, "waits", run)
    row = row_of(win, run)
    assert row["Status"] == "failed" and "May" in row["Error"], row
    assert (came(win, run), went(win, run)) == (NONE, NONE)


@pytest.mark.invariant("RH-1")
@pytest.mark.invariant("CX-2")
def test_a_block_whose_process_died_shows_what_had_come_into_it(win, qtbot, tmp_path):
    """The run's process is killed from outside while the block works, and in the next run the block's own code crashes
    it. The row of each run, the latest and the older one, has the text that had come into the block, a dash for what
    went out, and the error. You click the older run's row, then the latest's: each row stays as it is, and Data preview
    has the error of the run you clicked, named when it is the older one."""
    code = ("import os, time\nif text == 'Tuesday':\n    os._exit(3)\nopen('began.txt', 'w').close()\ntime.sleep(60)\n"
            "out = text")
    flow = flow_of(tmp_path / "dies.yaml", {
        "makes": python("text = open('says.txt').read()", gives=["text"]), "dies": python(code, ["text"], ["out"])},
        ["manual.start -> makes.after", "makes.text -> dies.text"])
    tab = win.open_flow(flow)
    (tmp_path / "says.txt").write_text("Monday")
    win.run_action.trigger()
    assert eventually(qtbot, (tmp_path / "began.txt").exists, 30_000)
    tab.runs[-1].proc.kill()
    older = wait_runs(qtbot, tab, 1)
    (tmp_path / "says.txt").write_text("Tuesday")
    latest = run_now(win, qtbot, tab)

    look_at(win, qtbot, tab, "dies", latest)
    for run in (None, older, latest):  # (None: as it opens, the latest)
        if run:
            click_run(win, run)
        for listed, text in ((latest, "text: Tuesday"), (older, "text: Monday")):
            assert (row_of(win, listed)["Status"], came(win, listed), went(win, listed)) == ("failed", [text], NONE)
            assert "the run process stopped unexpectedly" in row_of(win, listed)["Error"]
        assert "the run process stopped unexpectedly" in preview_data(win)
        assert previewed_run(win) == (older if run == older else None)


@pytest.mark.invariant("RH-1")
def test_a_block_that_an_if_skipped_shows_a_dash_for_what_came_in_and_went_out(win, qtbot, tmp_path):
    """The If sends the text down true: the block on false is skipped, and has a dash in both columns, not the reason it
    was skipped for; so has the block after it. The If itself says that the text went out of true."""
    copy = python("out = text", ["text"], ["out"])
    tab = win.open_flow(flow_of(tmp_path / "if.yaml", {
        "makes": python("text = 'words'", gives=["text"]),
        "if": {"type": "logic.if", "config": {"condition": "value == 'words'"}},
        "yes": copy, "no": copy, "after_no": copy},
        ["manual.start -> makes.after", "makes.text -> if.value", "if.true -> yes.text", "if.false -> no.text",
         "no.out -> after_no.text"]))
    run = run_now(win, qtbot, tab)
    found = {}
    for block in ("if", "yes", "no", "after_no"):
        look_at(win, qtbot, tab, block, run)
        found[block] = (row_of(win, run)["Status"], came(win, run),
                        [line for line in went(win, run) if line != "false: –"])
    assert found == {"if": ("success", ["value: words"], ["true: words"]),
                     "yes": ("success", ["text: words"], ["out: words"]),
                     "no": ("skipped", NONE, NONE), "after_no": ("skipped", NONE, NONE)}


# what the tables of a history file of Taskloom 0.48 hold (docs: "a run of before this release")
OF_0_48 = {
    "runs": "id flow flow_path params status started finished pid started_by counts_for version began schedule "
            "started_from blocks",
    "blocks": "run_id block status started finished attempts error summary tables previews query items doing said",
    "logs": "run_id block ts level message show"}
AS_THEY_ARE = {"block_ids", "keeps", "carried_on", "sqlite_sequence"}  # its other tables, and one of SQLite itself


def as_0_48_wrote_it(history_db: Path):
    """The history file without what a newer Taskloom adds to it: as Taskloom 0.48 wrote it."""
    with contextlib.closing(sqlite3.connect(history_db)) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if table not in {*OF_0_48, *AS_THEY_ARE}:
                db.execute(f"DROP TABLE {table}")
        for table, kept in OF_0_48.items():
            for (name,) in db.execute("SELECT name FROM pragma_table_info(?)", (table,)).fetchall():
                if name not in kept.split():
                    db.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
        db.commit()


@pytest.mark.invariant("RH-1")
def test_a_run_of_an_older_taskloom_says_not_kept_for_its_inputs_and_shows_its_outputs(win, qtbot, tmp_path):
    """You update Taskloom and open a flow that ran before: what came in was not kept then, and Run history says so;
    what went out it shows. A run made now shows both."""
    code = "import polars as pl\nrows = pl.DataFrame({'a': [1, 2, 3], 'b': [4, 5, 6]})\nnote = text + ' of March'"
    flow = flow_of(tmp_path / "older.yaml", {
        "makes": python("text = 'Prices'", gives=["text"]), "adds": python(code, ["text"], ["rows", "note"])},
        ["manual.start -> makes.after", "makes.text -> adds.text"])
    tab = win.open_flow(flow)
    older = run_now(win, qtbot, tab)
    win.close()
    as_0_48_wrote_it(win.home.history_db)

    window = open_the_editor(qtbot, win.home)
    tab = window.open_flow(flow)
    newer = run_now(window, qtbot, tab)
    look_at(window, qtbot, tab, "adds", older)
    assert came(window, older) == NOT_KEPT
    rows, note = went(window, older)
    assert rows.startswith("rows: ") and "3 rows × 2 columns" in rows
    assert note.startswith("note: ") and "Prices of March" in note
    assert (came(window, newer), went(window, newer)) == (
        ["text: Prices"], ["rows: table, 3 rows × 2 columns", "note: Prices of March"])


@pytest.mark.invariant("RH-1")
def test_runs_of_a_terminal_and_of_the_scheduler_service_say_the_same_as_yours(win, qtbot, tmp_path):
    """The same flow runs by your Run now, by `taskloom run` in a terminal, and by the scheduler service when its time
    comes: each run's row says the same of what came in and went out."""
    works = ["start.start -> makes.after", "start.start -> doubles.after", "makes.numbers -> doubles.numbers"]
    flow = write_blocks(tmp_path / "nightly.yaml", {
        "start": {"type": "trigger.schedule", "config": {"every": "1 minute"}, "ui": {"x": 0, "y": 0}},
        "makes": {**python("numbers = 21", gives=["numbers"]), "ui": {"x": 300, "y": 0}},
        "doubles": {**python("twice = numbers * 2", ["numbers"], ["twice"]), "ui": {"x": 600, "y": 0}}}, works)
    tab = win.open_flow(flow)
    assert win.save(tab)
    runs = [run_now(win, qtbot, tab), run_elsewhere(win, flow)]
    with scheduler_service(win, qtbot):  # (its first run comes right away)
        qtbot.waitUntil(lambda: len(finished_runs(win, flow)) == 3, timeout=60_000)
    runs.append(int(finished_runs(win, flow)[0][0]))
    look_at(win, qtbot, tab, "doubles", runs[-1])
    assert {run: (came(win, run), went(win, run)) for run in runs} == {
        run: (["numbers: 21"], ["twice: 42"]) for run in runs}


# --- RH-1: 10,000 runs ------------------------------------------------------------------------------------------------

def ten_thousand(history_db: Path, run: int):
    """The history file after 9,999 more runs like `run`, each with a row for every row that one has; the newest 200
    runs have results of 300 KB, as a block that gives an HTML page has."""
    copies = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 9999)"
    with contextlib.closing(sqlite3.connect(history_db)) as db:
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            columns = [name for (name,) in db.execute("SELECT name FROM pragma_table_info(?)", (table,))]
            number = "id" if table == "runs" else "run_id"
            if number in columns:
                taken = ", ".join(f"{name} + i" if name == number else name for name in columns)
                db.execute(f"INSERT INTO {table} ({', '.join(columns)}) {copies} SELECT {taken} FROM {table}, n "
                           f"WHERE {number} = ?", (run,))
        db.execute("UPDATE blocks SET previews = previews || printf('%*s', 300000, '') WHERE run_id > ?",
                   (run + 9_999 - 200,))
        db.commit()


@pytest.mark.invariant("RH-1")
def test_with_10_000_runs_run_history_opens_for_a_block_as_quickly_as_before(win, qtbot, tmp_path):
    """The flow has run 10,000 times. With Run history in front, you click a block: its runs, with what came in and
    went out, are there in at most twice the time the flow's own list takes on this computer (before these columns
    came, a block's list took as long as the flow's), plus 0.9 s for a pause of the computer."""
    flow = flow_of(tmp_path / "often.yaml", {"makes": python("text = 'words'", gives=["text"]),
                                             "takes": python("out = text", ["text"], ["out"])},
                   ["manual.start -> makes.after", "makes.text -> takes.text"])
    first = run_elsewhere(win, flow)
    ten_thousand(win.home.history_db, first)
    tab = win.open_flow(flow)
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    under(win, qtbot, tab, "makes")

    def seconds(click) -> float:
        began = time.perf_counter()
        click()
        QApplication.processEvents()
        return time.perf_counter() - began

    newest, flows, blocks = first + 9_999, [], []
    for _ in range(3):
        flows.append(seconds(lambda: click_empty_canvas(win, qtbot, tab)))
        assert max(runs_listed(win)) == newest
        blocks.append(seconds(lambda: under(win, qtbot, tab, "takes")))
        assert max(runs_listed(win)) == newest
    print(f"10,000 runs: the flow's list {min(flows):.3f} s, a block's {min(blocks):.3f} s")
    assert min(blocks) <= 2 * min(flows) + 0.9
    assert (came(win, newest), went(win, newest)) == (["text: words"], ["out: words"])


# --- RH-2: no secret --------------------------------------------------------------------------------------------------

SECRET = "zq7-PlumTree-0931-river"


@pytest.mark.invariant("RH-2")
def test_a_secret_is_neither_in_the_columns_nor_in_the_history_file(web, win, qtbot, tmp_path):
    """The stored secret UAT.token comes into the run by an Ask User block of kind password, by an API Request's
    password setting (the server sends it back), by secret() in a Python block and by a value typed for a hole. The
    Python block passes it on whole, inside a longer text, inside a dictionary, and across the 60th character of a
    long text. Run history shows *** in its place under every block, and the history file holds nothing of it."""
    win.home.set_secret("UAT.token", SECRET)
    holes = ["key", "text", "held", "cut"]
    flow = flow_of(tmp_path / "secret.yaml", {
        "asks": {"type": "logic.ask_user", "config": {"prompt": "Token?", "kind": "password", "secret": "UAT.token"}},
        "calls": {"type": "servers.api_request",
                  "config": {"url": web, "auth": "Bearer token", "secret": "UAT.token"}},
        "reads": python("key = secret('UAT.token')\ntext = f'Bearer {key} is mine'\nheld = {'token': [key]}\n"
                        "cut = 'x' * 50 + key", gives=holes),
        "typed": {**python("out = value", ["value"], ["out"]),
                  "inputs": {"value": {"type": "text", "value": "{{secret:UAT.token}}"}}},
        "after": python("key, text, held, cut = key, text, held, cut", holes, holes),
        "last": python("out = [a, b]", ["a", "b"], ["out"])},
        [*(f"manual.start -> {block}.after" for block in ("asks", "calls", "reads", "typed")),
         *(f"reads.{hole} -> after.{hole}" for hole in holes), "asks.answer -> last.a", "calls.response -> last.b"])
    run = run_elsewhere(win, flow)  # (nobody is there to answer: Ask User takes the stored secret)
    tab = win.open_flow(flow)

    def nothing_of_it():
        # (its last writes may still be in the file beside it, not in it)
        kept = b"".join(path.read_bytes() for path in (win.home.history_db, Path(f"{win.home.history_db}-wal"))
                        if path.exists())
        assert b"Bearer *** is mine" in kept  # (this is where the run's results are)
        assert SECRET[:8].encode() not in kept, "the history file holds the secret"

    nothing_of_it()
    found, cells = {}, {}
    for block in ("asks", "calls", "reads", "typed", "after", "last"):
        look_at(win, qtbot, tab, block, run)
        assert row_of(win, run)["Status"] == "success", row_of(win, run)
        found[block], cells[block] = (came(win, run), went(win, run)), texts(win.history_panel)
    assert [block for block, text in cells.items() if SECRET[:4] in text] == []
    passed = ["key: ***", "text: Bearer *** is mine", f"cut: {'x' * 50}***"]
    for block, side in (("reads", 1), ("after", 0), ("after", 1)):
        key, text, held, cut = found[block][side]
        assert [key, text, cut] == passed and "***" in held, (block, found[block])
    assert found["asks"][1] == ["answer: ***"]
    assert found["typed"] == (["value: ***"], ["out: ***"])
    assert found["last"][0][0] == "a: ***" and "***" in found["last"][1][0]
    nothing_of_it()


# --- RH-3: a click on a run -------------------------------------------------------------------------------------------

@pytest.mark.invariant("RH-3")
def test_a_click_on_an_older_run_shows_its_outputs_and_a_way_back_and_you_stay_on_run_history(win, qtbot, tmp_path):
    """Two runs gave different texts. You click the older one's row: Data preview has what that run gave and says which
    run it is, with "Back to the latest"; Run history stays in front and the canvas shows the latest run as before,
    also once the editor has looked at the history twice more. You press "Back to the latest": what the latest gave,
    and no other run is named."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    older, latest = ran_saying(win, qtbot, tab, "Monday", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    canvas = shown(tab)
    assert (preview_data(win), way_back(win)) == ("Tuesday", None)

    click_run(win, older)
    for pause in (0, TWO_LOOKS):
        qtbot.wait(pause)
        assert (preview_data(win), previewed_run(win)) == ("Monday", older)
        assert way_back(win), "Data preview offers no way back to the latest run"
        assert win.bottom_tabs.currentWidget() is win.history_panel
        assert shown(tab) == canvas
        assert tab.scene.selected_block_ids() == ["reads"]

    win.bottom_tabs.setCurrentWidget(win.preview)
    QTest.mouseClick(way_back(win), Qt.LeftButton)
    QApplication.processEvents()
    assert (preview_data(win), way_back(win)) == ("Tuesday", None)
    assert previewed_run(win) in (None, latest)


@pytest.mark.invariant("RH-3")
def test_a_new_run_empties_the_preview_of_an_older_run_and_then_shows_its_own(win, qtbot, tmp_path):
    """You look at an older run in Data preview and press Run now: Data preview empties, and once the run has ended it
    shows what the new run gave, and no longer names the older one."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    older, latest = ran_saying(win, qtbot, tab, "Monday", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    click_run(win, older)
    assert (preview_data(win), previewed_run(win)) == ("Monday", older)

    (tmp_path / "go.txt").unlink()
    (tmp_path / "says.txt").write_text("Wednesday")
    win.run_action.trigger()
    empties = eventually(qtbot, lambda: not nothing_in_the_preview(win), timeout=30_000)
    held, offered = nothing_in_the_preview(win), way_back(win)
    (tmp_path / "go.txt").write_text("")
    qtbot.waitUntil(lambda: not tab.running, timeout=60_000)
    assert empties, f"while the new run goes on, Data preview shows {held}"
    assert offered is None
    assert eventually(qtbot, lambda: preview_data(win) == "Wednesday"), preview_data(win)
    assert way_back(win) is None and previewed_run(win) in (None, tab.runs[-1].run_id)


@pytest.mark.invariant("RH-3")
def test_a_click_on_a_run_whose_files_were_cleaned_up_says_so(win, qtbot, tmp_path):
    """The older run's result files are gone (as Keep runs cleans them up). You click its row and look at its table:
    Data preview says the runs are cleaned up, names the run, and shows nothing of the latest one."""
    flow = flow_of(tmp_path / "rows.yaml", {"reads": python(
        "import polars as pl\nrows = pl.DataFrame({'said': [open('says.txt').read()]})", gives=["rows"])},
        ["manual.start -> reads.after"])
    tab = win.open_flow(flow)
    older, latest = ran_saying(win, qtbot, tab, "Monday", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    assert "Tuesday" in preview_data(win)
    shutil.rmtree(win.home.runs_dir / str(older))
    click_run(win, older)
    assert "cleaned up" in preview_data(win) and "Tuesday" not in preview_data(win), preview_data(win)
    assert previewed_run(win) == older and way_back(win)


@pytest.mark.invariant("RH-3")
def test_a_clicked_run_that_keep_runs_removes_gives_way_to_the_latest(win, qtbot, tmp_path):
    """You look at an older run. It is older than Settings keeps runs for, and a run of another flow, in a terminal,
    removes it while the editor is open. The blocks did run in it, so Data preview must not say that they did not: the
    block beside, and then the same block again, show what the latest run gave, as after "Back to the latest"."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    older, latest = ran_saying(win, qtbot, tab, "Monday", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    click_run(win, older)
    assert (preview_data(win), previewed_run(win)) == ("Monday", older)

    with contextlib.closing(sqlite3.connect(win.home.history_db)) as db, db:
        db.execute("UPDATE runs SET started='2020-01-01T00:00:00' WHERE id=?", (older,))
    run_elsewhere(win, flow_of(tmp_path / "other.yaml", {"says": python("text = 'other'", gives=["text"])},
                               ["manual.start -> says.after"]))
    assert eventually(qtbot, lambda: runs_listed(win) == [latest]), f"Keep runs left {runs_listed(win)}"

    for block, said in (("beside", "beside: Tuesday"), ("reads", "Tuesday")):
        under(win, qtbot, tab, block)
        assert "did not run" not in texts(win.preview), f"{block}: {texts(win.preview)}"
        assert (preview_data(win), previewed_run(win), way_back(win)) == (said, None, None)


@pytest.mark.invariant("RH-3")
def test_a_click_on_a_run_that_gave_nothing_leaves_no_other_runs_output(win, qtbot, tmp_path):
    """The block failed in an older run. You click that run's row: Data preview has nothing of the latest run nor of
    the run clicked before. Then you select the block beside it: Data preview has what that block gave, in the run it
    names, or in the latest when it names none."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    first, failed, latest = ran_saying(win, qtbot, tab, "Monday", "nothing", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    click_run(win, first)
    assert (preview_data(win), previewed_run(win)) == ("Monday", first)
    click_run(win, failed)
    assert not re.search("Monday|Tuesday", texts(win.preview)), texts(win.preview)
    assert previewed_run(win) == failed and way_back(win)

    click_run(win, first)
    under(win, qtbot, tab, "beside")
    said = {first: "beside: Monday", latest: "beside: Tuesday"}
    assert preview_data(win) == said[previewed_run(win) or latest]


@pytest.mark.invariant("RH-3")
def test_a_double_click_on_a_run_shows_it_on_the_canvas_as_before(win, qtbot, tmp_path):
    """You double-click an older run's row (its first click is a click on the run too): the canvas shows that run, and
    Data preview what the selected block gave in it."""
    tab = win.open_flow(says_the_file(tmp_path / "talk.yaml"))
    older, latest = ran_saying(win, qtbot, tab, "Monday", "Tuesday")
    look_at(win, qtbot, tab, "reads", latest)
    double_click(win, older)
    assert shown(tab, ["reads"]) == {"reads": ("success", older)}
    assert tab.scene.selected_block_ids() == ["reads"]
    assert preview_data(win) == "Monday"
