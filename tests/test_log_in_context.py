"""The Log shows where you are (docs/promises/panels-in-context.yaml, LG-1 to LG-5 and LG-7): with a block selected only
that block's lines, every line with its date and time, the latest run (with a switch the earlier runs too), Clear log,
and each warning once per run.

Driven through the real editor (the `win` fixture) and real runs: blocks are clicked on the canvas, runs started with
Run now, the menus' entries chosen. What the Log shows is read from its text on screen, line by line (`log_lines`),
never from what the editor holds. The runs of elsewhere are in tests/test_log_runs_from_elsewhere.py."""

import ctypes
import datetime as dt
import os
import re
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (QAbstractNativeEventFilter, QEvent, QObject, QPointF, QProcess, QRectF,  # noqa: E402
                            QSizeF, Qt, QTimer, Signal)
from PySide6.QtGui import QContextMenuEvent, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication  # noqa: E402

from taskloom.block import all_ports  # noqa: E402
from taskloom.editor import panels, runs, theme  # noqa: E402
from taskloom.history import History  # noqa: E402
from taskloom.registry import discover  # noqa: E402
from tests.ports import closed_port  # noqa: E402
from tests.test_find_bar import look_kept, open_find  # noqa: E402
from tests.test_history_list_scheduled import double_click, rows  # noqa: E402
from tests.test_lines import menu_action, shown, start_from, wait_runs  # noqa: E402
from tests.test_load_state import keep_last, load_state  # noqa: E402
from tests.test_paths_editor_editing import field, menu, type_in  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, eventually, gated, printing, run_elsewhere,  # noqa: E402
                                             wait_without_the_editor, write_blocks)
from tests.test_rerun_carries_on import RUN_ONLY, full_run, load_orders_alone, orders_flow, plain  # noqa: E402
from tests.test_rerun_refusal_seen import right_click_and_choose, select  # noqa: E402

assert look_kept  # (a fixture these tests use)
LATEST, EARLIER = "Latest run", "Earlier runs too"  # the switch
ENTRY = re.compile(r"(?:(\d{4}-\d\d-\d\d) )?(\d\d:\d\d:\d\d)(?: \[([^\]]+)\])? ([A-Z]+)(?: (.*))?")
RUN_LINE = re.compile(r"run #(\d+) ")  # how a run's first and last lines start


# --- the Log as it is on screen --------------------------------------------------------------------------------------

class Line(NamedTuple):
    date: str | None  # None: the line shows no date
    time: str
    block: str | None  # the [block] it is marked with
    level: str
    message: str  # all of it, its further lines too

    @property
    def run(self) -> int | None:
        """The run whose start or end this line says."""
        said = RUN_LINE.match(self.message) if self.block is None else None
        return int(said[1]) if said else None


def log_lines(win) -> list[Line]:
    """The Log's lines on screen, top to bottom (a message of several lines is one)."""
    found = []
    for text in win.log.text.toPlainText().splitlines():
        entry = ENTRY.fullmatch(text)
        if entry:
            found.append(Line(*entry.groups(default=None)[:4], entry[5] or ""))
        elif found:
            found[-1] = found[-1]._replace(message=f"{found[-1].message}\n{text}")
    return found


def messages(win) -> list[str]:
    return [line.message for line in log_lines(win)]


def runs_shown(win) -> list[int]:
    """The runs whose first line the Log shows, top to bottom."""
    return [line.run for line in log_lines(win) if line.run is not None and " started" in line.message]


def button(win, text: str) -> QAbstractButton:
    """The Log's button `text`, showing."""
    found = [b for b in win.log.findChildren(QAbstractButton) if b.text().replace("&", "") == text and b.isVisible()]
    assert len(found) == 1, f"the Log has {len(found)} buttons {text!r}"
    return found[0]


def press(win, text: str):
    QTest.mouseClick(button(win, text), Qt.LeftButton)
    QApplication.processEvents()


def under(win, qtbot, tab, block: str) -> list[Line]:
    """Click the name of `block` on the canvas (the middle of a Loop is the place of the blocks inside it): the lines
    the Log shows."""
    qtbot.waitExposed(win)
    name = QRectF(tab.scene.nodes[block].sceneBoundingRect().topLeft() + QPointF(50, 14), QSizeF(30, 8))
    tab.view.ensureVisible(name)
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, tab.view.mapFromScene(name.center()))
    QApplication.processEvents()
    assert plain(win.log.showing.text()) == f"Showing {block}"
    return log_lines(win)


def all_blocks(win) -> list[Line]:
    """Press Show all: the lines the Log shows."""
    if not win.log.clear_filter.isHidden():
        press(win, "Show all")
    return log_lines(win)


def choose_in_the_log(win, qtbot, words: str) -> str:
    """Right-click in the Log and choose the entry `words` (its keyboard letter apart); gives the entry's help."""
    qtbot.waitExposed(win)
    seen, tips = [], []

    def act():
        popup = QApplication.activePopupWidget()
        if popup is None or seen:
            return
        timer.stop()
        seen.extend(a.text().replace("&", "") for a in popup.actions())
        found = [a for a in popup.actions() if a.text().replace("&", "") == words]
        if found:
            tips.append(found[0].toolTip() if popup.toolTipsVisible() else "")
            QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(found[0]).center())
        if popup.isVisible():  # nothing chosen: the right-click would wait for a choice forever
            popup.close()

    timer = QTimer(interval=20)
    timer.timeout.connect(act)
    timer.start()
    view = win.log.text.viewport()
    at = view.rect().center()
    QApplication.sendEvent(view, QContextMenuEvent(QContextMenuEvent.Mouse, at, view.mapToGlobal(at)))
    qtbot.waitUntil(lambda: bool(seen), timeout=10_000)
    timer.stop()
    assert words in seen, f"the Log's menu has no {words!r}: {seen}"
    QApplication.processEvents()
    return tips[0]


def run_now(win, qtbot, tab) -> int:
    """Press Run now and wait for the run to end; its number."""
    count = len(tab.runs)
    win.run_action.trigger()
    return wait_runs(qtbot, tab, count + 1)


def recorded(win, flow: Path, lines: list, status="success", block="job") -> int:
    """A run of `flow` that ended before the editor looks: its `lines` (time, message) of `block`, the first and the
    last also when it began and ended (its times are the test's: no real run passes midnight when a test needs it)."""
    history = History(win.home.history_db)
    try:
        run_id = history.start_run(flow.stem, str(flow.resolve()), {}, lines[0][0], "manual")
        for ts, message in lines:
            history({"event": "log", "run_id": run_id, "ts": ts, "block": block, "level": "INFO", "message": message})
        history({"event": "run_finished", "run_id": run_id, "ts": lines[-1][0], "status": status})
    finally:
        history.close()
    return run_id


def one_job(path: Path, text="the job speaks") -> Path:
    """manual -> job, which prints `text`."""
    return write_blocks(path, {"manual": MANUAL, "job": printing(text)}, ["manual.start -> job.after"])


# --- LG-1: with a block selected, only its lines, for every type of block ---------------------------------------------

SSH = {"connection": "box"}
# What each type of block needs to say something in a run: some do their work, some fail (a failure is a line too).
SAYS = {
    "logic.python": {"inputs": [], "outputs": [], "code": "print('hello')"},
    "logic.if": {"condition": "1 / 0"},
    "logic.wait": {"seconds": 0.1},
    "logic.splitter": {},
    "logic.merger": {},
    "logic.ask_user": {"prompt": "Which month?"},  # (nobody answers in time)
    "logic.loop": {},
    "logic.inspect": {},
    "data.duckdb_sql": {"sql": "select * from input"},
    "data.polars": {"code": "output = table"},
    "data.read_file": {"path": "in.csv"},
    "data.write_file": {"path": "out.csv"},
    "data.statistics": {},
    "data.detect_anomalies": {"date_column": "day", "number_columns": ["n"]},
    "checks.check_file": {"path": "in.csv"},
    "checks.check_table": {"row_count": True, "at_least": 1},
    "db.run_query": {"connection": "warehouse", "sql": "select 1"},
    "files.copy": {"source": "in.csv", "destination": "copy.csv"},
    "files.move": {"source": "gone.csv", "destination": "moved.csv"},
    "files.delete": {"path": "gone.csv"},
    "servers.ssh_command": {**SSH, "command": "ls"},
    "servers.start_process": {**SSH, "command": "ls"},
    "servers.stop_process": SSH,
    "servers.health_check": {"url": f"http://127.0.0.1:{closed_port()}/"},
    "servers.remote_extract": {**SSH, "archive": "a.zip", "destination": "out"},
    "servers.api_request": {"url": f"http://127.0.0.1:{closed_port()}/"},
    "reports.chart": {"x": "day", "y": ["gone"]},
    "reports.html_template": {"template": "{{source:,.2f}}"},
    "reports.excel": {"path": "out.xlsx"},
    "email.send": {"connection": "mailer"},
    "reports.table_stylizer": {},
}
# (a start block does nothing in a run but start it, so it writes no line; the warning about it is checked)
START_BLOCKS = {"trigger.manual": {}, "trigger.schedule": {"cron": "0 2 1 1 *"}}
LEFT_OUT = {
    "servers.api_session": "a Session is a box around blocks: it does not run and no problem is ever found in it",
}
TAKES_A_TEXT = ("reports.table_stylizer",)  # (which it refuses)
PLACES = [{"x": 560 * (n % 9), "y": 320 * (n // 9)} for n in range(90)]  # side by side, a Loop too


def every_type(folder: Path) -> tuple[Path, dict, dict]:
    """A flow with every type of block twice: <type>_on takes part in a run and has something to say in it; <type>_off
    is connected to nothing and holds a mistake of its own. Gives (its file, {block: its type} of the first, {block:
    what only the warning about it says} of the others)."""
    (folder / "in.csv").write_text("day,n\n2026-01-01,1\n2026-01-02,2\n")
    blocks = {"start": MANUAL, "source": {"type": "logic.python", "config": {
        "inputs": [], "outputs": ["rows", "text"],
        "code": "import datetime as dt\nimport polars as pl\ntext = 'words'\n"
                "rows = pl.DataFrame({'day': [dt.date(2026, 1, 1), dt.date(2026, 1, 2)], 'n': [1, 2]})"}}}
    edges, on, off = ["start.start -> source.after"], {}, {}
    for number, (type_id, config) in enumerate({**START_BLOCKS, **SAYS}.items()):
        name = type_id.split(".")[1]
        if type_id in START_BLOCKS:
            blocks[f"{name}_off"] = {"type": type_id, "config": config}
            off[f"{name}_off"] = f"{name}_off is not connected"
            continue
        blocks[f"{name}_on"] = {"type": type_id, "config": config}
        if type_id == "logic.ask_user":
            blocks[f"{name}_on"]["timeout"] = 1
        blocks[f"{name}_off"] = {"type": type_id, "config": {**config, f"no_such_{number}_setting": 1}}
        on[f"{name}_on"], off[f"{name}_off"] = type_id, f"no_such_{number}_setting"
        cls = discover(None).get(type_id)
        inputs, _ = all_ports(cls, {**{key: setting.default for key, setting in cls.config.items()}, **config})
        takes = [port for port in inputs if port != "after"]
        gives = "text" if type_id in TAKES_A_TEXT else "rows"
        edges.append(f"source.{gives} -> {name}_on.{takes[0]}" if takes else f"start.start -> {name}_on.after")
    for place, spec in zip(PLACES, blocks.values()):
        spec["ui"] = place
    return write_blocks(folder / "every_type.yaml", blocks, edges), on, off


@pytest.mark.invariant("LG-1")
def test_every_type_of_block_has_its_warning_and_its_lines_of_a_run_under_it_only(win, qtbot, tmp_path):
    """A flow with every type of block Taskloom has (a new type is in the table above, or this test fails) runs. You
    click one block after the other: under a block with a mistake the Log shows the warning about it and nothing else;
    under a block that ran, all of its lines and nothing else; under the start block, which says nothing, nothing."""
    types = set(discover(None).blocks)
    assert types == {*SAYS, *START_BLOCKS, *LEFT_OUT}, "a type of block this test does not know"
    (win.home.root / "connections.yaml").write_text(yaml.safe_dump({
        "box": {"kind": "ssh", "host": "127.0.0.1", "port": closed_port(), "username": "me", "password": "not-real"},
        "mailer": {"kind": "smtp", "host": "127.0.0.1", "port": closed_port(), "sender": "taskloom@example.com"},
        "warehouse": {"kind": "jdbc", "driver": "com.example.Driver", "url": "jdbc:none://127.0.0.1/x"}}))
    flow, on, off = every_type(tmp_path)
    tab = win.open_flow(flow)
    start_from(win, tab, "start")
    wait_runs(qtbot, tab, 1)

    whole, wrong = all_blocks(win), {}
    for block, says in off.items():
        found = under(win, qtbot, tab, block)
        about = [line for line in found if says in line.message]
        # (a Splitter or Merger with no lines is told so too)
        no_lines = [line for line in found if line.message.startswith((f"{block}: a Splitter with 0 lines",
                                                                       f"{block}: a Merger with 0 connections"))]
        if len(about) != 1 or len(found) != 1 + len(no_lines) or bool(no_lines) != (
                block in ("splitter_off", "merger_off")):
            wrong[block] = f"{len(found)} lines, not the one that says {says!r}"
    if found := under(win, qtbot, tab, "start"):
        wrong["start"] = f"{len(found)} lines, and it says nothing: {found[:2]}"
    for block in on:
        found, its = under(win, qtbot, tab, block), [line for line in whole if line.block == block]
        others = [line for line in found if line.block != block and not line.message.startswith(f"{block}: ")]
        if others or not its or [line for line in found if line in its] != its:
            wrong[block] = f"{len(its)} lines of it in all, {len(others)} of others under it: {others[:2]}"
    assert not wrong, f"{len(wrong)} of {len(on) + len(off) + 1} blocks, the first: {list(wrong.items())[:4]}"


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-2")
def test_a_selected_blocks_log_shows_only_its_lines_before_during_and_after_a_run(win, qtbot, tmp_path):
    """You select `second` before you press Run now, look while it runs and look when the run has ended: only what
    second says is there each time, and never the lines that say a run starts or ends."""
    second = gated("go.txt", "print('second ends')")
    second["config"]["code"] = "print('second begins')\n" + second["config"]["code"]
    flow = write_blocks(tmp_path / "talk.yaml", {
        "manual": MANUAL, "first": printing("first speaks"), "second": second},
        ["manual.start -> first.after", "first.done -> second.after"])
    tab = win.open_flow(flow)
    assert under(win, qtbot, tab, "second") == []

    win.run_action.trigger()
    begins = eventually(qtbot, lambda: "second begins" in messages(win), timeout=60_000)
    during = messages(win)
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 1)
    after = messages(win)

    assert begins, during
    assert during == ["second begins"]
    assert after == ["second begins", "second ends"]
    assert [line.message for line in under(win, qtbot, tab, "first")] == ["first speaks"]


@pytest.mark.invariant("LG-1")
def test_a_loop_and_a_block_inside_it_each_show_their_own_lines(win, qtbot, tmp_path):
    """You click a Loop, then the block inside it: the Loop's own lines (how many items, that they are done), then what
    the block inside said for each item; never the other's, nor a run's start and end."""
    flow = write_blocks(tmp_path / "loop.yaml", {
        "manual": {**MANUAL, "ui": {"x": -700, "y": 0}},
        "names": {"type": "logic.python", "ui": {"x": -400, "y": 0},
                  "config": {"inputs": [], "code": "output = ['ana', 'ben']"}},
        "each": {"type": "logic.loop", "ui": {"x": 0, "y": 0}},
        "greet": {"type": "logic.python", "inside": "each", "ui": {"x": 60, "y": 120},
                  "config": {"inputs": ["name"], "outputs": [], "code": "print(f'hello {name}')"}},
    }, ["manual.start -> names.after", "names.output -> each.items", "each.item -> greet.name"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    whole = log_lines(win)

    its = under(win, qtbot, tab, "greet")
    assert [line.message for line in its if "hello" in line.message] == ["[item 1/2] hello ana", "[item 2/2] hello ben"]
    assert {line.block for line in its} == {"greet"}, its
    tab.scene.clearSelection()
    tab.scene.nodes["each"].setSelected(True)  # (a click in the middle of its box is on the block inside it)
    loops = log_lines(win)
    assert loops and {line.block for line in loops} == {"each"}, loops
    assert loops == [line for line in whole if line.block == "each"]


CYCLE = {"manual": MANUAL, "job": printing("the job speaks"),
         "ping": {"type": "logic.python", "config": {"code": "output = input"}},
         "pong": {"type": "logic.python", "config": {"code": "output = input"}}}


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-7")
def test_a_warning_about_two_blocks_is_under_both_and_once_in_all_blocks(win, qtbot, tmp_path):
    """Two blocks that lead back to each other take no part in the run, and one warning says so of both: it is under
    each of the two, not under the block that runs, and once under All blocks, also once the run has ended."""
    flow = write_blocks(tmp_path / "cycle.yaml", CYCLE, ["manual.start -> job.after", "ping.output -> pong.input",
                                                         "pong.output -> ping.input"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)

    about = {block: [m for m in (line.message for line in under(win, qtbot, tab, block)) if "cycle" in m]
             for block in ("ping", "pong", "job")}
    assert len(about["ping"]) == 1 and "ping" in about["ping"][0] and "pong" in about["ping"][0], about
    assert about["pong"] == about["ping"] and about["job"] == [], about
    assert [m for m in (line.message for line in all_blocks(win)) if "cycle" in m] == about["ping"]


WRONG = {  # what is wrong with `clean`, and what the line about it says
    "a setting it does not have": ({"config": {"code": "output = 1", "colour": 3}}, "colour"),
    "an input that is not connected": ({"type": "data.duckdb_sql", "config": {"sql": "select 1"}}, "is not connected"),
    "a word its file cannot hold": ({"colour": 3}, "colour"),
}


@pytest.mark.invariant("LG-1")
@pytest.mark.parametrize("wrong", WRONG)
def test_a_problem_that_stops_a_run_is_under_the_block_it_is_about_only(win, qtbot, tmp_path, wrong):
    """You press Run now on a flow whose block `clean` has a mistake: nothing runs, and the Log says why under clean
    and under All blocks, not under the block before it."""
    changes, says = WRONG[wrong]
    clean = {"type": "logic.python", "config": {"code": "output = 1"}, **changes}
    flow = write_blocks(tmp_path / "wrong.yaml", {"manual": MANUAL, "load": printing("load speaks"), "clean": clean},
                        ["manual.start -> load.after", "load.done -> clean.after"])
    tab = win.open_flow(flow)

    win.run_action.trigger()
    assert [kind for kind, _ in win.message_boxes] == ["warning"], win.message_boxes  # (it says so in a box too)
    win.message_boxes.clear()

    assert tab.runs == []
    (whole,) = [line for line in all_blocks(win) if line.level == "ERROR"]
    assert "clean" in whole.message and says in whole.message, whole
    assert under(win, qtbot, tab, "clean") == [whole]
    assert under(win, qtbot, tab, "load") == []


@pytest.mark.invariant("LG-1")
def test_a_renamed_block_keeps_its_earlier_lines(win, qtbot, tmp_path):
    """The flow has run; you rename `job` to `load_sales` in Properties. Its lines of that run are under it still, and
    also when Undo has given it its old name back."""
    tab = win.open_flow(one_job(tmp_path / "rename.yaml"))
    run_now(win, qtbot, tab)
    assert "the job speaks" in [line.message for line in under(win, qtbot, tab, "job")]

    type_in(field(win, "Name"), "load_sales")
    renamed = [line.message for line in under(win, qtbot, tab, "load_sales")]
    menu(win, "Undo").trigger()
    undone = [line.message for line in under(win, qtbot, tab, "job")]
    tab.doc.dirty = False

    assert "the job speaks" in renamed, renamed
    assert "the job speaks" in undone, undone


@pytest.mark.invariant("LG-1")
def test_going_from_all_blocks_to_a_block_and_back_loses_and_doubles_nothing(win, qtbot, tmp_path):
    """While a run goes you look at one block, then at all of them again, while lines go on coming: All blocks has every
    line once, in order."""
    flow = write_blocks(tmp_path / "back.yaml", {
        "manual": MANUAL, "first": printing("first speaks"), "second": gated("go.txt", "print('second speaks')"),
        "third": printing("third speaks")},
        ["manual.start -> first.after", "first.done -> second.after", "second.done -> third.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: "first speaks" in messages(win), timeout=60_000), messages(win)

    select(win, qtbot, tab, "first")
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 1)

    said = [line.message for line in all_blocks(win) if line.block]
    assert said == ["first speaks", "second speaks", "third speaks"]
    assert [line.run for line in log_lines(win) if line.run] == [tab.runs[0].run_id] * 2  # (its start and its end)


# --- LG-2, LG-7: the lines about no block; each warning once ----------------------------------------------------------

@pytest.mark.invariant("LG-2")
@pytest.mark.invariant("LG-7")
def test_a_warning_about_the_whole_flow_shows_once_and_under_all_blocks_only(win, qtbot, tmp_path):
    """The flow's calendar lists no holidays for this year. Run now: the Log says so once, under All blocks, with the
    run's start and end; under the block that ran none of the three is there. Opened again from Run history, the run
    still says it once."""
    win.home.calendars_dir.mkdir(parents=True, exist_ok=True)
    (win.home.calendars_dir / "plant.yaml").write_text("add: [2001-01-01]\n")
    flow = one_job(tmp_path / "calendar.yaml")
    flow.write_text("calendar: plant\n" + flow.read_text(encoding="utf-8"), encoding="utf-8")
    tab = win.open_flow(flow)
    run_id = run_now(win, qtbot, tab)

    whole = log_lines(win)
    assert [line.block for line in whole if "lists no holidays" in line.message] == [None], whole
    assert [line.message for line in under(win, qtbot, tab, "job")] == ["the job speaks"]
    all_blocks(win)
    double_click(win, run_id)
    assert len([m for m in messages(win) if "lists no holidays" in m]) == 1, messages(win)


@pytest.mark.invariant("LG-7")
def test_each_run_says_a_warning_once_and_so_do_two_runs_side_by_side(win, qtbot, tmp_path):
    """A block nothing leads to has a mistake. You press Run now twice: the Log of the second run says so once, and with
    Earlier runs too once for each of the two runs."""
    flow = write_blocks(tmp_path / "twice.yaml", {
        "manual": MANUAL, "job": printing("the job speaks"),
        "spare": {"type": "logic.python", "config": {"code": "output = 1", "colour": 3}}},
        ["manual.start -> job.after"])
    tab = win.open_flow(flow)
    first, second = run_now(win, qtbot, tab), run_now(win, qtbot, tab)

    assert len([m for m in messages(win) if "colour" in m]) == 1, messages(win)
    press(win, EARLIER)
    assert runs_shown(win) == [first, second]
    assert len([m for m in messages(win) if "colour" in m]) == 2, messages(win)


# --- case 17 of the same two promises: what a refused re-run says -----------------------------------------------------

@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-7")
def test_a_refused_rerun_says_why_once_under_the_block_you_ran_again(win, qtbot, tmp_path):
    """load_orders was run again alone, so clean holds older data. You right-click report and run only it: refused. Why
    is in the Log once, under report and under All blocks, not under load_orders."""
    tab, full = full_run(win, qtbot, tmp_path, rows=10)
    assert load_orders_alone(win, qtbot, tab, tmp_path, rows=12).status == full.status == "success"

    step = right_click_and_choose(win, qtbot, tab, "report", RUN_ONLY)

    assert step.run is None, step  # (refused before a run was recorded)
    why = "clean still holds what it made from older data"
    assert len([m for m in messages(win) if why in m]) == 1, messages(win)
    assert len([line for line in under(win, qtbot, tab, "report") if why in line.message]) == 1
    assert [line for line in under(win, qtbot, tab, "load_orders") if why in line.message] == []


@pytest.mark.invariant("LG-1")
def test_a_block_that_was_not_run_says_so_once_under_it_only(win, qtbot, tmp_path):
    """The files of the run whose state you loaded have been cleaned up. You run only clean from it: "clean was not run"
    is in the Log once, under clean and under All blocks, not under report."""
    (tmp_path / "orders.txt").write_text("10")
    tab = win.open_flow(keep_last(orders_flow(tmp_path), 1))
    first = run_now(win, qtbot, tab)
    load_state(win, qtbot, first)
    run_elsewhere(win, tab.doc.path)
    assert not (win.home.runs_dir / str(first)).exists(), "Keep runs did not clean the first run up"

    menu_action(win, tab, "clean", RUN_ONLY).trigger()

    assert len([m for m in messages(win) if "clean was not run" in m]) == 1, messages(win)
    assert len([line for line in under(win, qtbot, tab, "clean") if "clean was not run" in line.message]) == 1
    assert [line for line in under(win, qtbot, tab, "report") if "clean was not run" in line.message] == []


# --- LG-3: every line shows its date and time -------------------------------------------------------------------------

@pytest.mark.invariant("LG-3")
def test_every_line_of_a_run_shows_its_date_and_time(win, qtbot, tmp_path):
    """Run now on a flow with a warning, a table and a block that fails: each line of the Log, whatever it says, starts
    with a date and a time from the moment you pressed it to the moment the run ended."""
    flow = write_blocks(tmp_path / "lines.yaml", {
        "manual": MANUAL, "talk": printing("hello"),
        "rows": {"type": "logic.python", "config": {
            "inputs": [], "code": "import polars as pl\noutput = pl.DataFrame({'n': [1, 2]})"}},
        "broken": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": "raise ValueError('no')"}},
        "spare": {"type": "logic.python", "config": {"code": "output = 1", "colour": 3}}},
        ["manual.start -> talk.after", "manual.start -> rows.after", "manual.start -> broken.after"])
    tab = win.open_flow(flow)
    began = dt.datetime.now().replace(microsecond=0)
    run_now(win, qtbot, tab)

    found = log_lines(win)
    assert {line.block for line in found} >= {None, "talk", "rows", "broken"}, found
    assert [line for line in found if line.date is None] == []
    whens = [dt.datetime.fromisoformat(f"{line.date} {line.time}") for line in found]
    assert all(began <= when <= dt.datetime.now() for when in whens), found


@pytest.mark.invariant("LG-3")
def test_each_line_of_a_run_that_passed_midnight_shows_its_own_date(win, qtbot, tmp_path):
    """You open a run that began at 23:59 and ended after midnight from Run history: the lines of the evening show that
    day's date, the ones after midnight the next day's."""
    flow = one_job(tmp_path / "night.yaml")
    run_id = recorded(win, flow, [("2026-12-18T23:59:58.100", "before midnight"),
                                  ("2026-12-19T00:00:01.200", "after midnight")])
    win.open_flow(flow)
    double_click(win, run_id)

    assert [(line.date, line.time) for line in log_lines(win)] == [
        ("2026-12-18", "23:59:58"), ("2026-12-18", "23:59:58"),  # (the run's start, then its first line)
        ("2026-12-19", "00:00:01"), ("2026-12-19", "00:00:01")]


# --- LG-4: the latest run, and with the switch the earlier ones too ---------------------------------------------------

@pytest.mark.invariant("LG-4")
def test_the_log_shows_the_latest_run_and_earlier_runs_too_adds_the_others(win, qtbot, tmp_path):
    """You press Run now three times. The switch is on Latest run: the Log shows the third run only. Earlier runs too
    adds the other two above it, in order, each line once; under a block its lines of all three, no line of a run's
    start or end; Latest run shows the third alone again."""
    tab = win.open_flow(one_job(tmp_path / "three.yaml"))
    ids = [run_now(win, qtbot, tab) for _ in range(3)]
    assert (button(win, LATEST).isChecked(), button(win, EARLIER).isChecked()) == (True, False)
    assert runs_shown(win) == ids[-1:]
    latest = log_lines(win)

    press(win, EARLIER)
    assert (button(win, LATEST).isChecked(), button(win, EARLIER).isChecked()) == (False, True)
    assert runs_shown(win) == ids
    assert messages(win).count("the job speaks") == 3
    assert log_lines(win)[-len(latest):] == latest
    assert [line.message for line in under(win, qtbot, tab, "job")] == ["the job speaks"] * 3
    all_blocks(win)

    press(win, LATEST)
    assert log_lines(win) == latest


def framed(shown: QAbstractButton) -> bool:
    """Whether the button is drawn with a frame round it, not as text on the panel."""
    image = shown.grab().toImage()
    side = [image.pixelColor(x, image.height() // 2) for x in range(round(4 * image.devicePixelRatio()))]
    return any(colour != shown.palette().color(QPalette.Window) for colour in side)


@pytest.mark.invariant("LG-4")
@pytest.mark.usefixtures(look_kept.__name__)
@pytest.mark.parametrize("name", ["Light", "Dark"])
def test_the_switch_shows_which_side_is_pressed_in_light_and_dark(win, qtbot, tmp_path, name):
    """In the theme chosen, only the pressed one of Latest run and Earlier runs too has a frame, whichever you press,
    as the find bar's .* and Aa: with both framed, their shades hardly differed in Dark."""
    theme.apply(name)
    win.open_flow(one_job(tmp_path / "job.yaml"))
    bar = open_find(win, qtbot, win.log.text)
    assert (framed(button(win, ".*")), framed(button(win, "Aa"))) == (True, False)
    bar.key(Qt.Key_Escape)

    for pressed, other in ((LATEST, EARLIER), (EARLIER, LATEST), (LATEST, EARLIER)):
        press(win, pressed)
        assert (framed(button(win, pressed)), framed(button(win, other))) == (True, False), pressed


@pytest.mark.invariant("LG-4")
def test_earlier_runs_too_goes_as_far_back_as_run_history(win, qtbot, tmp_path):
    """The flow ran 30 times before you opened it. The Log shows the last of them; Earlier runs too shows what all 30
    said, the oldest first."""
    flow = one_job(tmp_path / "many.yaml")
    ids = [recorded(win, flow, [(f"2026-11-{day:02d}T07:00:00.000", f"day {day}")]) for day in range(1, 31)]
    win.open_flow(flow)
    assert runs_shown(win) == ids[-1:]

    press(win, EARLIER)
    assert runs_shown(win) == ids
    assert [m for m in messages(win) if m.startswith("day ")] == [f"day {day}" for day in range(1, 31)]


@pytest.mark.invariant("LG-4")
def test_the_latest_run_is_the_one_that_ended_last_not_the_one_that_began_last(win, qtbot, tmp_path):
    """One run went from 07:00 to 09:00, another from 08:00 to 08:10. You open the flow: the Log shows the first."""
    flow = one_job(tmp_path / "overlap.yaml")
    long = recorded(win, flow, [("2026-11-02T07:00:00.000", "the long one begins"),
                                ("2026-11-02T09:00:00.000", "the long one ends")])
    recorded(win, flow, [("2026-11-02T08:00:00.000", "the short one begins"),
                         ("2026-11-02T08:10:00.000", "the short one ends")])
    win.open_flow(flow)

    assert runs_shown(win) == [long], messages(win)
    assert [m for m in messages(win) if "one" in m.split()] == ["the long one begins", "the long one ends"]


@pytest.mark.invariant("LG-4")
def test_a_flow_that_never_ran_opens_with_an_empty_log(win, tmp_path):
    """You open a flow that never ran, right after one that did: its Log is empty, also with Earlier runs too."""
    ran = one_job(tmp_path / "ran.yaml")
    recorded(win, ran, [("2026-11-02T07:00:00.000", "the job speaks")])
    win.open_flow(ran)
    win.open_flow(one_job(tmp_path / "new.yaml"))

    assert win.log.text.toPlainText() == ""
    press(win, EARLIER)
    assert win.log.text.toPlainText() == ""


@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("seen", [True, False], ids=["a_run_you_saw", "a_run_while_it_was_closed"])
def test_opening_a_flow_shows_its_latest_run_in_the_log_and_no_marks_on_the_canvas(win, tmp_path, seen):
    """The flow ran, before you closed it or since. You open it: the Log shows what that run said; the canvas shows its
    blocks as if they had never run (no tick or cross, no time, no output) until you open that run."""
    flow = one_job(tmp_path / "opened.yaml")
    win.close_tab(win.open_flow(flow))
    run_id = run_elsewhere(win, flow)
    if seen:
        win.close_tab(win.open_flow(flow))

    tab = win.open_flow(flow)

    clean = {"manual": (None, None), "job": (None, None)}
    assert (runs_shown(win), shown(tab)) == ([run_id], clean)
    assert "the job speaks" in messages(win)
    double_click(win, run_id)
    assert shown(tab) == {"manual": ("success", run_id), "job": ("success", run_id)}


@pytest.mark.invariant("LG-4")
def test_a_run_you_open_from_run_history_is_the_one_the_log_shows_until_the_next_run(win, qtbot, tmp_path):
    """Three runs; you double-click the first in Run history: the Log shows that run only. You press Run now: the Log is
    back on Latest run and shows the new run only."""
    tab = win.open_flow(one_job(tmp_path / "older.yaml"))
    ids = [run_now(win, qtbot, tab) for _ in range(3)]
    double_click(win, ids[0])
    assert runs_shown(win) == ids[:1]
    assert messages(win).count("the job speaks") == 1

    new = run_now(win, qtbot, tab)
    assert runs_shown(win) == [new]
    assert messages(win).count("the job speaks") == 1
    assert button(win, LATEST).isChecked()


# --- LG-5: Clear log --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("LG-5")
def test_clear_log_during_a_run_empties_the_log_and_deletes_nothing(win, qtbot, tmp_path):
    """While a run goes you right-click the Log and choose Clear log, whose help says Run history keeps every run: the
    Log is empty, what the run says after that still comes, and Run history lists the same runs with all their lines.
    Earlier runs too shows nothing of what you cleared; closing and opening the flow does."""
    flow = write_blocks(tmp_path / "clear.yaml", {
        "manual": MANUAL, "first": printing("first speaks"), "second": gated("go.txt", "print('second speaks')")},
        ["manual.start -> first.after", "first.done -> second.after"])
    tab = win.open_flow(flow)
    (tmp_path / "go.txt").write_text("")
    before = run_now(win, qtbot, tab)
    (tmp_path / "go.txt").unlink()
    win.run_action.trigger()
    assert eventually(qtbot, lambda: tab.scene.nodes["second"].status == "running", timeout=60_000)
    assert "first speaks" in messages(win)

    try:
        help_text = choose_in_the_log(win, qtbot, "Clear log")
        emptied = win.log.text.toPlainText()
    finally:  # (the run ends, whatever happened)
        (tmp_path / "go.txt").write_text("")
        now = wait_runs(qtbot, tab, 2)

    assert "Run history" in help_text, help_text
    assert emptied == ""
    said = messages(win)
    assert "second speaks" in said and "first speaks" not in said, said
    press(win, EARLIER)
    assert "first speaks" not in messages(win) and before not in runs_shown(win), messages(win)
    assert eventually(qtbot, lambda: [int(row[0]) for row in rows(win)] == [now, before]), rows(win)
    for run_id in (before, now):
        double_click(win, run_id)
        assert messages(win).count("first speaks") == 1, messages(win)

    win.close_tab(tab)
    win.open_flow(flow)
    press(win, EARLIER)
    assert runs_shown(win) == [before, now]
    assert messages(win).count("first speaks") == 2


@pytest.mark.invariant("LG-5")
def test_clear_log_clears_this_flows_log_only(win, qtbot, tmp_path):
    """Two flows are open and have run. You clear the Log of one: the other's Log has its lines still."""
    one, two = (win.open_flow(one_job(tmp_path / f"{name}.yaml", f"{name} speaks")) for name in ("one", "two"))
    for tab in (one, two):
        win.tabs.setCurrentWidget(tab)
        run_now(win, qtbot, tab)

    choose_in_the_log(win, qtbot, "Clear log")

    assert win.log.text.toPlainText() == ""
    win.tabs.setCurrentWidget(one)
    assert "one speaks" in messages(win)
    win.tabs.setCurrentWidget(two)
    assert win.log.text.toPlainText() == ""


# --- LG-4: a long Log, and the find bar -------------------------------------------------------------------------------

class Turns(QObject):
    """What the window's thread does as a run's lines come into the Log: for the message of a test that fails. A turn
    tells some of them; Qt goes on to the next, to timers and to repaints."""

    def __init__(self, win, monkeypatch):
        super().__init__(win)
        self.lines = win.log.text.document().blockCount
        self.done = []  # (what, when, its start, its end, the lines the Log had more after it)
        for owner, what in ((runs.RunProcess, "_read_stdout"), (runs.RunProcess, "_tell"), (panels.LogPanel, "append"),
                            (panels.LogPanel, "_entry"), (panels.LogPanel, "_render")):
            monkeypatch.setattr(owner, what, self.timed(what, getattr(owner, what)))
        self.precise = QTimer(self, interval=50, timerType=Qt.PreciseTimer)
        self.precise.timeout.connect(self.timed("precise", lambda: None))
        self.precise.start()
        win.log.text.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Paint:
            self.timed("paint", lambda: None)()
        return False

    def timed(self, what: str, does):
        def do(*args):
            when, start, lines = time.monotonic(), time.perf_counter(), self.lines()
            try:
                return does(*args)
            finally:
                self.done.append((what, when, start, time.perf_counter(), self.lines() - lines))
        return do

    def between(self, begin: float, end: float) -> str:
        """What was done from `begin` to `end` (time.monotonic)."""
        parts = {what: [] for what in ("_read_stdout", "_tell", "append", "_entry", "_render", "precise", "paint")}
        for what, when, *part in self.done:
            if begin <= when <= end:
                parts[what].append(part)

        def spent(what, within=(float("-inf"), float("inf"))):
            return sum(b - a for a, b, _ in parts[what] if within[0] <= a <= within[1])

        turns = parts["_tell"]
        start, stop, lines = max(turns, key=lambda turn: turn[1] - turn[0], default=(0, 0, 0))
        reading = sum(b - a - spent("_tell", (a, b)) for a, b, _ in parts["_read_stdout"])
        after = [b[0] - a[1] for a, b in zip(turns, turns[1:])]
        return (f"{len(turns)} turns told lines, the longest {stop - start:.2f} s and {lines:,} lines, of which "
                f"{spent('_entry', (start, stop)):.2f} s writing them and "
                f"{spent('append', (start, stop)) - spent('_entry', (start, stop)):.2f} s layout and scrolling; all "
                f"the turns {spent('_tell'):.2f} s; reading {reading:.2f} s; from a turn to the next "
                f"{sum(after):.2f} s in all, {max(after, default=0):.2f} s at the longest; {len(parts['paint'])} "
                f"repaints; the Log drawn again {len(parts['_render'])} times; a precise timer of 50 ms fired "
                f"{len(parts['precise'])} times")


class MouseMoves(QAbstractNativeEventFilter):
    """On Windows, what you do comes to the editor through the queue that Windows keeps for its thread. Here a mouse
    move comes into that queue every 50 ms, also while the window is busy; `taken`: when Qt took each from there."""
    WM_MOUSEMOVE, OURS = 0x0200, 0x7461

    def __init__(self):
        super().__init__()
        self.taken = []
        self.over = threading.Event()
        self.moving = threading.Thread(target=self.move, args=(threading.get_native_id(),), daemon=True)

    def move(self, thread: int):
        while not self.over.wait(0.05):
            ctypes.windll.user32.PostThreadMessageW(thread, self.WM_MOUSEMOVE, self.OURS, 0)

    def nativeEventFilter(self, kind, message):
        said = wintypes.MSG.from_address(int(message))
        if (said.message, said.wParam) == (self.WM_MOUSEMOVE, self.OURS):
            self.taken.append(time.monotonic())
        return False, 0

    def longest_wait(self, begin: float, end: float) -> float:
        """How long, from `begin` to `end`, none was taken."""
        taken = [begin, *(when for when in self.taken if begin < when < end), end]
        return max(b - a for a, b in zip(taken, taken[1:]))


@pytest.fixture
def mouse():
    """The mouse moves over the editor all the while (on Windows; None elsewhere, where Qt gives what you do and its
    timers their turn together)."""
    if sys.platform != "win32":
        yield None
        return
    moves, app = MouseMoves(), QApplication.instance()
    app.installNativeEventFilter(moves)
    moves.moving.start()
    yield moves
    moves.over.set()
    moves.moving.join()
    app.removeNativeEventFilter(moves)


@pytest.mark.invariant("LG-4")
def test_with_ten_thousand_lines_and_the_find_bar_open_a_new_line_still_comes_at_once(win, qtbot, tmp_path,
                                                                                      monkeypatch, mouse):
    """A run writes 10,000 lines: all the while the window goes on answering. Then the find bar is open on a word of
    them, and the block writes one line more: it is in the Log within 2 seconds, and the find bar counts it. With the
    block selected, the same."""
    code = ("import os, time\nfor n in range(10_000):\n    print('line', n)\n"
            "for name in ('one', 'two'):\n    while not os.path.exists(f'{name}.txt'):\n        time.sleep(0.02)\n"
            "    print('line', name)\n")
    flow = write_blocks(tmp_path / "long.yaml", {
        "manual": MANUAL, "talk": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> talk.after"])
    tab, turns = win.open_flow(flow), Turns(win, monkeypatch)
    answered = [time.monotonic()]
    ticking = QTimer(win, interval=50)
    ticking.timeout.connect(lambda: answered.append(time.monotonic()))
    ticking.start()
    win.run_action.trigger()
    # The run saves each line to Run history as it comes: on Windows CI 5 ms a line, about a minute for all of them.
    assert eventually(qtbot, lambda: "line 9999" in win.log.text.toPlainText(), timeout=240_000)
    ticking.stop()
    now = time.monotonic()
    waited, since = max((b - a, a) for a, b in zip(answered, [*answered[1:], now]))
    moved = mouse.longest_wait(answered[0], now) if mouse else 0
    assert max(waited, moved) < 2, (f"the window did not answer a timer for {waited:.1f} s and the mouse for "
                                    f"{moved:.1f} s while the lines came. In the time of the timer "
                                    f"{turns.between(since, since + waited)}")
    bar = open_find(win, qtbot, win.log.text)
    bar.type("line")
    assert bar.total() == 10_000

    for number, name in enumerate(("one", "two"), 1):
        if name == "two":
            select(win, qtbot, tab, "talk")
        written = time.monotonic()
        (tmp_path / f"{name}.txt").write_text("")
        qtbot.waitUntil(lambda: f"line {name}" in win.log.text.toPlainText(), timeout=30_000)
        # The find bar counts anew a moment after the text changes.
        assert eventually(qtbot, lambda: bar.total() == 10_000 + number, timeout=5_000), bar.total()
        assert time.monotonic() - written < 2, f"{time.monotonic() - written:.1f} s"
    wait_runs(qtbot, tab, 1)


class ReadAhead(QProcess):
    """A run's process whose output is all there when the window's thread comes back to it, however much it is. On
    macOS and Linux a run that prints waits at the end of a full pipe (64 KB) until the window reads it; here it prints
    to a file, and each reading takes all that is in it by then."""
    readyReadStandardOutput = Signal()

    def start(self, *args):
        self.file, self.taken = f"{self.processEnvironment().value('TASKLOOM_HOME')}/stdout.txt", 0
        self.setStandardOutputFile(self.file)
        super().start(*args)
        looking = QTimer(self, interval=1)
        looking.timeout.connect(lambda: os.path.getsize(self.file) > self.taken and self.readyReadStandardOutput.emit())
        looking.start()

    def readAllStandardOutput(self):
        with open(self.file, "rb") as file:
            file.seek(self.taken)
            new = file.read()
        self.taken += len(new)
        return new


@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("one_loop", [True, False], ids=["in one event loop", "in many short ones"])
def test_the_window_answers_while_the_log_catches_up_with_the_many_lines_that_were_waiting(
        win, qtbot, tmp_path, monkeypatch, mouse, one_loop):
    """A run writes 20,000 lines and ends while the window is busy with something else. As the window comes back to
    them it never stops answering for 1.5 seconds, neither the mouse nor its timers, and when it says that the run has
    ended the Log has every line, in order. So it is in one event loop, as the editor runs, and in loops of 10 ms one
    after another, as the other tests wait."""
    count = 20_000
    if sys.platform != "win32":  # (on Windows Qt reads a run's output meanwhile, whatever the window does)
        monkeypatch.setattr(runs, "QProcess", ReadAhead)
    code = f"for n in range({count}):\n    print('line', n)\nopen('all.txt', 'w').close()\n"
    flow = write_blocks(tmp_path / "long.yaml", {
        "manual": MANUAL, "talk": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> talk.after"])
    tab, turns = win.open_flow(flow), Turns(win, monkeypatch)
    ticks, at_end = [], []

    def tick():  # when, how long the window's thread has worked, and the Log's lines
        ticks.append((time.monotonic(), time.thread_time(), win.log.text.document().blockCount()))

    def ended(status):
        tick()
        ticking.stop()
        at_end.append((status, [said for said in messages(win) if said.startswith("line ")]))

    ticking = QTimer(win, interval=50)
    ticking.timeout.connect(tick)
    win.run_action.trigger()
    tab.runs[-1].finished.connect(ended)
    wait_without_the_editor((tmp_path / "all.txt").exists)  # (timed out: the run waited until the window read it)
    tick()
    ticking.start()
    if one_loop:
        qtbot.waitSignal(tab.runs[-1].finished, timeout=60_000, raising=False).wait()
    assert eventually(qtbot, lambda: bool(at_end), timeout=60_000), "the run did not end"

    silent, worked, lines, since = max((b[0] - a[0], b[1] - a[1], b[2] - a[2], a[0]) for a, b in zip(ticks, ticks[1:]))
    moved = mouse.longest_wait(ticks[0][0], ticks[-1][0]) if mouse else 0
    assert max(silent, moved) < 1.5, (
        f"the window did not answer a timer for {silent:.1f} s and the mouse for {moved:.1f} s. In the time of the "
        f"timer its thread worked {worked:.1f} s and wrote {lines:,} lines to the Log: "
        f"{turns.between(since, since + silent)}")
    status, said = at_end[0]
    whole = said == [f"line {n}" for n in range(count)]
    assert status == "success" and whole, f"{status}: the Log had {len(said):,} of {count:,} lines, or in another order"


def still_coming(win, qtbot, tmp_path, monkeypatch, then: str):
    """The tab of a run that wrote 20,000 lines while the window was busy with something else, as the window has shown
    the first of them; its block goes on with the code `then`."""
    if sys.platform != "win32":
        monkeypatch.setattr(runs, "QProcess", ReadAhead)
    code = ("import os, time\nfor n in range(20_000):\n    print('line', n)\nopen('all.txt', 'w').close()\n" + then)
    tab = win.open_flow(write_blocks(tmp_path / "long.yaml", {
        "manual": MANUAL, "talk": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> talk.after"]))
    win.run_action.trigger()
    wait_without_the_editor((tmp_path / "all.txt").exists)
    assert eventually(qtbot, lambda: "line 0" in messages(win)), messages(win)[-3:]
    return tab


def ended_as(win, run) -> str:
    """The run's status in Run history."""
    history = History(win.home.history_db)
    try:
        return next(r["status"] for r in history.runs() if r["id"] == run.run_id)
    finally:
        history.close()


@pytest.mark.invariant("FX-2")
@pytest.mark.parametrize("how, ends", [("stopped", "cancelled"), ("killed", "failed")])
def test_a_run_ends_at_once_with_many_of_its_lines_still_to_come_and_the_log_gets_them_all(
        win, qtbot, tmp_path, monkeypatch, how, ends):
    """While the Log catches up with a run's 20,000 lines, a program of its block writes an error, and then you press
    Stop, or the run's process is killed. The run has ended, in Run history too, before the Log has its last line. Then
    the Log has every line, the program's error after them, and last how the run ended."""
    tab = still_coming(win, qtbot, tmp_path, monkeypatch, "while not os.path.exists('go.txt'):\n    time.sleep(0.02)\n"
                       "os.write(2, b'a driver complains\\n')\nopen('said.txt', 'w').close()\n"
                       "while True:\n    time.sleep(0.02)\n")
    (tmp_path / "go.txt").write_text("")
    wait_without_the_editor((tmp_path / "said.txt").exists)
    run = tab.runs[-1]

    if how == "stopped":
        win.stop_action.trigger()
    else:
        run.proc.kill()

    qtbot.waitUntil(lambda: ended_as(win, run) != "running", timeout=30_000)
    assert "line 19999" not in messages(win), "the run ended only after the Log had all its lines"
    assert ended_as(win, run) == ends
    wait_runs(qtbot, tab, 1)
    said = messages(win)
    first = said.index("line 0")
    whole = said[first:first + 20_000] == [f"line {n}" for n in range(20_000)]
    assert whole, "lines are missing or in another order"
    assert said[first + 20_000] == "a driver complains", said[first + 20_000:]
    assert ("cancelled" if how == "stopped" else "the run process stopped unexpectedly") in said[-1], said[-1]
    assert run.status == ends


@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("how, ends", [("by itself", "success"), ("killed", "failed")])
def test_the_editor_quits_at_once_with_many_lines_of_a_run_still_to_come(
        win, qtbot, tmp_path, monkeypatch, how, ends):
    """A run has ended by itself, or its process was killed, and the Log still catches up with its 20,000 lines. You
    quit: the editor closes at once and does not ask whether to stop the run (the win fixture allows no question). Run
    history says how the run ended."""
    tab = still_coming(win, qtbot, tmp_path, monkeypatch, "while True:\n    time.sleep(0.02)\n" * (how == "killed"))
    run = tab.runs[-1]
    if how == "killed":
        run.proc.kill()
    qtbot.waitUntil(lambda: run.proc.state() == QProcess.NotRunning, timeout=30_000)
    assert "line 19999" not in messages(win)

    asked = time.monotonic()
    assert win.close()

    assert time.monotonic() - asked < 1.5, f"{time.monotonic() - asked:.1f} s"
    assert ended_as(win, run) == ends


@pytest.mark.invariant("FX-2")
def test_a_number_that_a_blocks_library_writes_itself_is_a_line_of_the_log_as_any_other(win, qtbot, tmp_path):
    """A program that a block uses writes a line that is only a number. The Log has it in its place, then the lines
    printed after it, and last how the run ended."""
    code = "import os\nprint('before')\nos.write(1, b'100\\n')\nprint('after')\n"
    tab = win.open_flow(write_blocks(tmp_path / "number.yaml", {
        "manual": MANUAL, "talk": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> talk.after"]))
    win.run_action.trigger()
    assert eventually(qtbot, lambda: not tab.runs[-1].running), messages(win)
    said = messages(win)
    assert said[1:] == ["before", "100", "after", f"run #{tab.runs[-1].run_id} success"], said
