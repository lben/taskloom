"""What the editor window does that docs/promises/panels-in-context.yaml promises, where the first mutation run found no
test that would see it go wrong: the Log of runs started here and elsewhere (LG-4, LG-6, LG-8), each flow's things in
its own tab (CX-1, CX-2, CX-3). Each test drives the real window as a user does (clicks, menus, Run now, runs started
from a terminal or by the scheduler) and reads what is on screen."""

import contextlib
import datetime as dt
import os
import sqlite3
import time

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.blocks.logic import write_reusable_block  # noqa: E402
from taskloom.config import Home  # noqa: E402

from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_lines import click_row, run_elsewhere, tooltip_lines, wait_runs  # noqa: E402
from tests.test_log_in_context import (EARLIER, LATEST, button, choose_in_the_log, log_lines, messages, press,  # noqa: E402
                                       run_now, runs_shown, under)
from taskloom.editor.panels import CodeEdit  # noqa: E402
from tests.test_log_runs_from_elsewhere import (SAID, SOON, SPARE, TWO_LOOKS, comes, going, nightly_flow,  # noqa: E402
                                                open_gate, query, run_ends, said, speaks_twice, two_lines, validated)
from tests.test_long_output_log import box, label  # noqa: E402
from tests.test_panels_in_context import (click_empty_canvas, gives, nothing_in_the_preview, preview_data,  # noqa: E402
                                         runs_listed, select_several)
from tests.test_paths_editor_editing import field, type_in  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, NIGHTLY, eventually, printing, running_run,  # noqa: E402
                                             start_elsewhere, stop_elsewhere, wait_without_the_editor, write_blocks)
from tests.test_rerun_carries_on import OLD_BETWEEN, RUN_ON, RUN_ONLY, full_run, load_orders_alone  # noqa: E402
from tests.test_rerun_refusal_seen import right_click_and_choose, select  # noqa: E402
from tests.test_wait_countdown import counting, line  # noqa: E402

MANY = 9_000  # lines: more than four looks' worth (the editor reads 2000 of a run's lines at a time)
WRITTEN_WITHIN = 300  # s: a run makes one synced commit per printed line (history.py:52), about 5 ms on Windows CI


def one_job(path, code: str):
    """manual -> job, a Python Code block running `code`."""
    return write_blocks(path, {"manual": MANUAL, "job": {"type": "logic.python", "config": {
        "inputs": [], "outputs": [], "code": code}}}, ["manual.start -> job.after"])


def lines_written(win, run_id) -> int:
    return query(win, "SELECT count(*) FROM logs WHERE run_id = ?", run_id)[0][0]


def status_message(win) -> str:
    return win.statusBar().currentMessage()


# --- LG-6: a run of elsewhere's lines come within 3 seconds, however many -------------------------------------------

@pytest.mark.invariant("LG-6")
def test_a_run_of_elsewhere_that_printed_9000_lines_is_whole_in_its_log_within_3_seconds(win, qtbot, tmp_path):
    """Two flows are open; the first, in front, runs from a terminal and prints 9000 lines at once. Within 3 seconds
    of the editor's next look all 9000 are in its Log, each once and in order (the editor reads them a piece at a
    time, answering in between, and does not wait for its next look to read the next piece)."""
    flow = one_job(tmp_path / "many.yaml", "import os, time\nfor i in range(%d):\n    print(f'line {i}')\n"
                   "while not os.path.exists('done.txt'):\n    time.sleep(0.05)\n" % MANY)
    tab = win.open_flow(flow)
    win.open_flow(one_job(tmp_path / "other.yaml", "print('other')"))
    win.tabs.setCurrentWidget(tab)
    with going(win, flow, gates=("done",)):
        run_id = wait_without_the_editor(lambda: running_run(win, flow))
        wait_without_the_editor(lambda: lines_written(win, run_id) >= MANY, timeout=WRITTEN_WITHIN)
        began = time.monotonic()
        qtbot.waitUntil(lambda: len(said(win)) >= MANY, timeout=30_000)
        took = time.monotonic() - began

    assert said(win) == [f"line {i}" for i in range(MANY)]
    assert took < SOON, f"{took:.1f} s"


# --- CX-3: a flow behind shows nothing in the flow in front -----------------------------------------------------------

@pytest.mark.invariant("CX-3")
def test_a_run_of_elsewhere_of_the_flow_behind_shows_nothing_in_the_log_or_run_history_of_the_flow_in_front(
        win, qtbot, tmp_path):
    """Flows A and B are open, B in front. A runs from the scheduler, speaks and ends: B's Log and Run history show
    nothing of it, while it goes and after; changing to A shows its lines and its run."""
    a = nightly_flow(tmp_path / "a.yaml")
    a_tab = win.open_flow(a)
    b_tab = win.open_flow(one_job(tmp_path / "b.yaml", "print('b speaks')"))
    b_run = run_now(win, qtbot, b_tab)
    with going(win, a, "--trigger", "nightly") as proc:
        qtbot.waitUntil(lambda: bool(query(win, "SELECT 1 FROM logs WHERE message = 'two begins'")), timeout=30_000)
        qtbot.wait(TWO_LOOKS)
        going_then = (said(win), runs_listed(win))
        open_gate(a)
        assert proc.wait(60) == 0
    qtbot.wait(TWO_LOOKS)

    assert going_then == (["b speaks"], [b_run])
    assert (said(win), runs_listed(win)) == (["b speaks"], [b_run])
    win.tabs.setCurrentWidget(a_tab)
    assert eventually(qtbot, lambda: said(win) == SAID), messages(win)
    assert runs_listed(win) == [run for (run,) in query(win, "SELECT id FROM runs WHERE flow_path = ?", str(a.resolve()))]


# --- LG-4: a run opened from Run history, then a new run ---------------------------------------------------------------

def cleared_and_opened(win, qtbot, tab) -> int:
    """Run the flow, Clear log, then double-click that run in Run history: the Log shows it alone; its number."""
    first = run_now(win, qtbot, tab)
    choose_in_the_log(win, qtbot, "Clear log")
    assert messages(win) == []
    double_click(win, first)
    QApplication.processEvents()
    assert runs_shown_now(win) == [first] and not button(win, LATEST).isChecked()
    return first


def runs_shown_now(win) -> list[int]:
    return [line.run for line in log_lines(win) if line.run is not None and " started" in line.message]


@pytest.mark.invariant("LG-4")
def test_after_clear_log_a_run_opened_from_run_history_stays_until_a_run_of_elsewhere_brings_latest_run_back(
        win, qtbot, tmp_path):
    """You ran the flow, cleared the Log and double-clicked that run in Run history: the Log shows it, and still does
    after the editor has looked twice; the status bar says which run it shows. The scheduler's run starts: the Log
    changes to it alone, on Latest run."""
    flow = write_blocks(tmp_path / "back.yaml", {
        "manual": MANUAL, "mine": printing("mine speaks"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    first = cleared_and_opened(win, qtbot, tab)
    assert status_message(win).startswith(f"Showing run #{first}")
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown_now(win), said(win)) == ([first], ["mine speaks"])

    with going(win, flow, "--trigger", "nightly"):
        comes(win, qtbot, "two begins")
        scheduled = running_run(win, flow)
        assert (runs_shown_now(win), said(win)) == ([scheduled], ["two begins"])
        assert button(win, LATEST).isChecked()


@pytest.mark.invariant("LG-4")
def test_after_clear_log_a_run_opened_from_run_history_gives_way_to_your_next_run_now(win, qtbot, tmp_path):
    """You ran the flow, cleared the Log and double-clicked that run in Run history. You press Run now: the Log shows
    the new run alone, on Latest run, while it goes and when it has ended."""
    flow = one_job(tmp_path / "again.yaml", "import os, time\nprint('job begins')\n"
                   "while not os.path.exists('go.txt'):\n    time.sleep(0.05)\nprint('job ends')")
    (tmp_path / "go.txt").write_text("")
    tab = win.open_flow(flow)
    first = cleared_and_opened(win, qtbot, tab)
    (tmp_path / "go.txt").unlink()
    win.run_action.trigger()
    assert eventually(qtbot, lambda: said(win) == ["job begins"], timeout=30_000), messages(win)
    second = tab.runs[-1].run_id
    assert runs_shown_now(win) == [second] and button(win, LATEST).isChecked()
    (tmp_path / "go.txt").write_text("")
    assert wait_runs(qtbot, tab, 2) == second != first
    assert (runs_shown_now(win), said(win)) == ([second], ["job begins", "job ends"])


@pytest.mark.invariant("LG-4")
def test_an_older_run_opened_from_run_history_stays_in_the_log_while_a_run_of_elsewhere_goes(win, qtbot, tmp_path):
    """You ran the flow twice and double-clicked the older run in Run history (its results on the canvas). The
    scheduler's run starts and goes: the Log still shows the older run alone, neither switch on."""
    flow = write_blocks(tmp_path / "older.yaml", {
        "manual": MANUAL, "mine": printing("mine speaks"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    first = run_now(win, qtbot, tab)
    run_now(win, qtbot, tab)
    double_click(win, first)
    QApplication.processEvents()
    assert runs_shown_now(win) == [first]
    with going(win, flow, "--trigger", "nightly"):
        qtbot.waitUntil(lambda: bool(query(win, "SELECT 1 FROM logs WHERE message = 'two begins'")), timeout=30_000)
        qtbot.wait(TWO_LOOKS)
        assert (runs_shown_now(win), said(win)) == ([first], ["mine speaks"])
        assert not button(win, LATEST).isChecked() and not button(win, EARLIER).isChecked()


@pytest.mark.invariant("LG-4")
def test_your_run_and_a_scheduled_one_at_once_the_log_shows_yours_alone_once_both_have_ended(win, qtbot, tmp_path):
    """You press Run now and your block waits; the scheduler's run of the flow starts, speaks and ends first. The Log
    then shows your run alone, and still when yours has ended (it said the last line); Earlier runs too shows both."""
    flow = write_blocks(tmp_path / "both.yaml", {
        "manual": MANUAL, "mine": speaks_twice("mine"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: "mine begins" in said(win), timeout=30_000), messages(win)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        open_gate(flow)
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: said(win) == ["mine begins"], timeout=10_000), messages(win)
    open_gate(flow, "mine")
    mine = wait_runs(qtbot, tab, 1)
    qtbot.wait(TWO_LOOKS)

    assert (runs_shown_now(win), said(win)) == ([mine], ["mine begins", "mine ends"])
    press(win, EARLIER)
    assert sorted(said(win)) == ["mine begins", "mine ends", "two begins", "two ends"]


@pytest.mark.invariant("LG-4")
def test_text_selected_in_the_log_during_a_run_stays_selected_when_the_run_ends(win, qtbot, tmp_path):
    """Your run goes and you select the Log's text (Ctrl+A in it): when the run ends, its last line comes below and
    what you selected is still selected (the Log is not drawn again)."""
    flow = one_job(tmp_path / "select.yaml", "import os, time\nprint('job begins')\n"
                   "while not os.path.exists('go.txt'):\n    time.sleep(0.05)\nprint('job ends')")
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: said(win) == ["job begins"], timeout=30_000), messages(win)
    win.log.text.setFocus()
    QTest.keyClick(win.log.text, Qt.Key_A, Qt.ControlModifier)
    chosen = win.log.text.textCursor().selectedText()
    assert "job begins" in chosen
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 1)
    qtbot.wait(TWO_LOOKS)

    assert said(win) == ["job begins", "job ends"]
    assert win.log.text.textCursor().selectedText().startswith(chosen)


@pytest.mark.invariant("LG-4")
def test_text_selected_in_the_log_stays_selected_when_another_run_goes_between_two_looks_beside_the_one_that_goes(
        win, qtbot, tmp_path):
    """The night line of the flow goes, on Latest run, and you select the Log's text (Ctrl+A in it). The day line
    starts and ends in a terminal between two looks of the editor: two looks later the Log still shows the night run
    alone, and what you selected is still selected (the Log is not drawn again)."""
    flow = two_lines(tmp_path / "select.yaml")
    win.open_flow(flow)
    open_gate(flow, "day")
    with going(win, flow, "--trigger", "nightly"):
        assert eventually(qtbot, lambda: said(win) == SAID[:2], timeout=30_000), messages(win)
        night = running_run(win, flow)
        win.log.text.setFocus()
        QTest.keyClick(win.log.text, Qt.Key_A, Qt.ControlModifier)
        chosen = win.log.text.textCursor().selectedText()
        assert "two begins" in chosen
        run_elsewhere(win, flow, "--trigger", "daily")  # (the editor gets no turn meanwhile)
        qtbot.wait(TWO_LOOKS)

        assert (runs_shown(win), said(win)) == ([night], SAID[:2])
        assert win.log.text.textCursor().selectedText() == chosen


# --- LG-1, LG-8: what a block writes to the run's own error output ---------------------------------------------------

@pytest.mark.invariant("LG-8")
def test_what_a_block_writes_to_the_runs_error_output_is_its_lines_and_leaves_data_preview_in_front(
        win, qtbot, tmp_path):
    """No block is selected and you look at Data preview while a block writes to the run's own error output (as a
    library may): a plain line that starts with job's name, then 'error: job: disk full'. Data preview stays in front
    and no block becomes selected. In the Log, the plain line is OUTPUT and the error ERROR, both still there once the
    run has ended; with job selected the error shows (a plain line is about no block, whatever its words), with manual
    selected neither."""
    flow = one_job(tmp_path / "raw.yaml", "import os, time\nwhile not os.path.exists('go.txt'):\n    time.sleep(0.05)\n"
                   "os.write(2, b'job: plain words\\n')\nos.write(2, b'error: job: disk full\\n')\ntime.sleep(0.5)")
    tab = win.open_flow(flow)
    win.run_action.trigger()
    qtbot.waitUntil(lambda: tab.scene.nodes["job"].status == "running", timeout=30_000)
    win.bottom_tabs.setCurrentWidget(win.preview)
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 1)
    qtbot.wait(TWO_LOOKS)

    assert win.bottom_tabs.currentWidget() is win.preview and tab.scene.selected_block_ids() == []
    raw = [(line.level, line.message) for line in log_lines(win) if "words" in line.message or "disk" in line.message]
    assert raw == [("OUTPUT", "job: plain words"), ("ERROR", "error: job: disk full")]
    select(win, qtbot, tab, "job")
    assert "error: job: disk full" in messages(win) and "job: plain words" not in messages(win)
    select(win, qtbot, tab, "manual")
    assert not {"job: plain words", "error: job: disk full"} & set(messages(win))


# --- LG-5: Clear log after a run of elsewhere ended, before the editor looked ------------------------------------------

@pytest.mark.invariant("LG-5")
def test_clear_log_after_a_run_of_elsewhere_ended_unseen_leaves_the_log_empty(win, qtbot, tmp_path):
    """The scheduler's run is in the Log while it goes; it ends, and before the editor looks again you choose Clear
    log: the Log is empty, and still after two more looks."""
    flow = nightly_flow(tmp_path / "unseen.yaml")
    win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None)
        win.log.text.clear_log.trigger()  # (its entry in the Log's menu, without the menu's own wait)
        qtbot.wait(TWO_LOOKS)

    assert messages(win) == [] and run_ends(win) == []


# --- CX-3: the status bar of a run opened from Run history ----------------------------------------------------------

@pytest.mark.invariant("CX-3")
def test_showing_run_in_the_status_bar_leaves_with_the_flow_and_after_5_seconds(win, qtbot, tmp_path):
    """You double-click a run of flow A in Run history: the status bar says Showing run #… . You change to flow B: it
    no longer says so. Back on A, double-click again: it says so, and 5 seconds later no longer."""
    a = one_job(tmp_path / "a.yaml", "print('a speaks')")
    a_tab = win.open_flow(a)
    run = run_now(win, qtbot, a_tab)
    b_tab = win.open_flow(one_job(tmp_path / "b.yaml", "print('b speaks')"))
    win.tabs.setCurrentWidget(a_tab)
    double_click(win, run)
    assert status_message(win).startswith(f"Showing run #{run}")
    win.tabs.setCurrentWidget(b_tab)
    assert not status_message(win).startswith("Showing run")
    win.tabs.setCurrentWidget(a_tab)
    double_click(win, run)
    assert status_message(win).startswith(f"Showing run #{run}")
    qtbot.wait(5_000 + 900)
    assert status_message(win) == ""


# --- CX-1, CX-2: a block chosen, and the right panel and Run history ------------------------------------------------

@pytest.mark.invariant("CX-1")
def test_clicking_a_block_brings_properties_to_the_front_and_clicking_the_empty_canvas_leaves_the_tab_you_chose(
        win, qtbot, tmp_path):
    """You look at the Flow tab of the right panel and click the empty canvas: Flow stays in front. You click the
    block job: Properties comes to the front, showing it. You go to the Flow tab again and click the empty canvas,
    which unselects job: Flow stays in front."""
    tab = win.open_flow(one_job(tmp_path / "choose.yaml", "print('x')"))
    win.right_tabs.setCurrentWidget(win.flow_settings)
    click_empty_canvas(win, qtbot, tab)
    assert win.right_tabs.currentWidget() is win.flow_settings
    select(win, qtbot, tab, "job")
    assert win.right_tabs.currentWidget() is win.properties
    win.right_tabs.setCurrentWidget(win.flow_settings)
    click_empty_canvas(win, qtbot, tab)
    assert tab.scene.selected_block_ids() == [] and win.right_tabs.currentWidget() is win.flow_settings


@pytest.mark.invariant("CX-2")
def test_a_block_selected_in_a_flow_never_run_gives_run_history_of_that_block_with_its_columns(win, qtbot, tmp_path):
    """No flow has run yet (there is no run history at all). You select the block job: Run history says Showing job
    and has a block's columns, Tries and Error among them, and no rows."""
    tab = win.open_flow(one_job(tmp_path / "never.yaml", "print('x')"))
    assert not win.home.history_db.exists()
    select(win, qtbot, tab, "job")
    table = win.history_panel.table
    columns = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]

    assert columns == ["Run", "Started", "Started by", "Status", "Duration", "Tries", "Inputs", "Outputs",
                       "Error"]
    assert win.history_panel.showing.text().replace("<b>", "").replace("</b>", "") == "Showing job"
    assert table.rowCount() == 0


# --- CX-3: the tab's tooltip says how the flow's own runs ended ------------------------------------------------------

@pytest.mark.invariant("CX-3")
def test_a_flow_without_start_blocks_open_beside_one_that_runs_still_says_not_run_yet(win, qtbot, tmp_path):
    """Flow A has no start block and has never run; flow B, open beside it, runs from the scheduler. A's tab still
    says not run yet; B's tab says how its line ended."""
    a = write_blocks(tmp_path / "a.yaml", {"job": printing("a")}, [])
    a_tab = win.open_flow(a)
    b = nightly_flow(tmp_path / "b.yaml")
    b_tab = win.open_flow(b)
    open_gate(b)
    with going(win, b, "--trigger", "nightly") as proc:
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: tooltip_lines(win, b_tab)[1:] != ["nightly: not run yet"], timeout=10_000)
    qtbot.wait(TWO_LOOKS)

    assert tooltip_lines(win, a_tab)[1:] == ["not run yet"]
    assert tooltip_lines(win, b_tab)[1].startswith("nightly: ok ")


# --- LG-1, LG-8: a block run again that is refused ------------------------------------------------------------------

@pytest.mark.invariant("LG-1")
def test_a_refused_block_with_two_blocks_selected_and_data_preview_in_front_brings_its_error_line_to_the_front(
        win, qtbot, tmp_path):
    """Two blocks are selected, report among them, and you look at Data preview. You run report alone past an old
    block: it is refused. report is then the one block selected, the Log comes to the front showing report's lines,
    and the refusal is there as an ERROR line."""
    tab, full = full_run(win, qtbot, tmp_path, rows=10)
    alone = load_orders_alone(win, qtbot, tab, tmp_path, rows=12)
    assert (full.status, alone.status) == ("success", "success"), alone.log
    select_several(tab, "report", "clean")
    win.bottom_tabs.setCurrentWidget(win.preview)

    right_click_and_choose(win, qtbot, tab, "report", RUN_ONLY)

    assert tab.scene.selected_block_ids() == ["report"] and win.bottom_tabs.currentWidget() is win.log
    assert win.log.showing.text().replace("<b>", "").replace("</b>", "") == "Showing report"
    refusal = [line for line in log_lines(win) if OLD_BETWEEN.format("clean") in line.message]
    assert [line.level for line in refusal] == ["ERROR"]


# --- LG-4, LG-6: runs of elsewhere the editor sees late ---------------------------------------------------------------

@pytest.mark.invariant("LG-4")
def test_a_run_from_a_terminal_that_starts_and_ends_between_two_looks_takes_the_log_from_your_run(
        win, qtbot, tmp_path):
    """You ran the flow; then it runs from a terminal, start to end, between two looks of the editor. The Log changes
    to that run alone, on Latest run."""
    flow = one_job(tmp_path / "between.yaml", "print('job speaks')")
    tab = win.open_flow(flow)
    mine = run_now(win, qtbot, tab)
    theirs = run_elsewhere(win, flow)
    assert eventually(qtbot, lambda: runs_shown_now(win) == [theirs]), (mine, messages(win))
    assert said(win) == ["job speaks"] and button(win, LATEST).isChecked()


@pytest.mark.invariant("LG-4")
def test_your_run_ending_just_before_a_run_from_a_terminal_between_two_looks_leaves_the_log_to_that_run_alone(
        win, qtbot, tmp_path):
    """Your run's job waits; you let it go and, before the editor looks again, it writes a line to the run's own error
    output (as a library may) and your run ends; then the flow runs from a terminal, start to end. That run ended last:
    the Log changes to it alone, on Latest run, without the line your run wrote."""
    flow = one_job(tmp_path / "last.yaml", "import os, time\nif not os.path.exists('theirs.txt'):\n"
                   "    while not os.path.exists('go.txt'):\n        time.sleep(0.05)\n"
                   "    os.write(2, b'words of your run\\n')\nprint('job speaks')")
    tab = win.open_flow(flow)
    win.run_action.trigger()
    qtbot.waitUntil(lambda: tab.scene.nodes["job"].status == "running", timeout=30_000)
    (tmp_path / "go.txt").write_text("")
    wait_without_the_editor(lambda: not query(win, "SELECT id FROM runs WHERE status = 'running'"))
    (tmp_path / "theirs.txt").write_text("")
    theirs = run_elsewhere(win, flow)

    assert eventually(qtbot, lambda: runs_shown_now(win) == [theirs]), messages(win)
    assert "words of your run" not in messages(win) and button(win, LATEST).isChecked(), messages(win)


@pytest.mark.invariant("LG-6")
def test_with_earlier_runs_too_a_run_of_elsewhere_seen_late_shows_each_of_its_lines_once(win, qtbot, tmp_path):
    """You ran the flow and chose Earlier runs too. The scheduler's run starts and says its first lines before the
    editor looks: then the Log has your run above it, and each of its lines once."""
    flow = write_blocks(tmp_path / "once.yaml", {
        "manual": MANUAL, "mine": printing("mine speaks"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    mine = run_now(win, qtbot, tab)
    press(win, EARLIER)
    with going(win, flow, "--trigger", "nightly"):
        wait_without_the_editor(lambda: query(win, "SELECT 1 FROM logs WHERE message = 'two begins'"))
        scheduled = running_run(win, flow)
        assert eventually(qtbot, lambda: "two begins" in said(win)), messages(win)
        qtbot.wait(TWO_LOOKS)
        assert (runs_shown_now(win), said(win)) == ([mine, scheduled], ["mine speaks", "two begins"])


# --- LG-5: Clear log while a run's lines are still unread ---------------------------------------------------------------

@pytest.mark.invariant("LG-5")
def test_clear_log_while_9000_lines_of_a_run_of_elsewhere_are_unread_its_next_line_comes_within_3_seconds_alone(
        win, qtbot, tmp_path):
    """A run from a terminal prints 9000 lines before the editor looks, and you choose Clear log: the line it prints
    next is in the Log within 3 seconds, alone (the editor reads the cleared lines a piece at a time without waiting
    for its next look, and shows none of them)."""
    flow = one_job(tmp_path / "cleared.yaml", "import os, time\nfor i in range(%d):\n    print(f'line {i}')\n"
                   "while not os.path.exists('done.txt'):\n    time.sleep(0.05)\nprint('after')\n"
                   "while not os.path.exists('end.txt'):\n    time.sleep(0.05)\n" % MANY)
    win.open_flow(flow)
    with going(win, flow, gates=("done", "end")):  # (it goes on after its line: the editor reads it as it goes)
        run_id = wait_without_the_editor(lambda: running_run(win, flow))
        wait_without_the_editor(lambda: lines_written(win, run_id) >= MANY, timeout=WRITTEN_WITHIN)
        win.log.text.clear_log.trigger()  # (its entry in the Log's menu, without the menu's own wait)
        open_gate(flow, "done")
        took = comes(win, qtbot, "after")

    assert said(win) == ["after"]
    assert took < SOON, f"{took:.1f} s"


def talks(win, after: str, lines: int):
    """The block that said `after` says `lines` lines more ("talk 0", "talk 1", …), as its run writes them to the run
    history, all in one go (a run that prints them on Windows writes each to the disk alone: 30,000 take minutes)."""
    now = dt.datetime.now().isoformat(timespec="milliseconds")
    with contextlib.closing(sqlite3.connect(win.home.history_db, timeout=30)) as db, db:
        (run_id, block, level, show), = db.execute("SELECT run_id, block, level, show FROM logs WHERE message = ?",
                                                   (after,)).fetchall()
        db.executemany("INSERT INTO logs (run_id, block, ts, level, message, show) VALUES (?, ?, ?, ?, ?, ?)",
                       [(run_id, block, now, level, f"talk {i}", show) for i in range(lines)])


@pytest.mark.invariant("LG-5")
def test_your_run_after_clear_log_of_30000_unread_lines_of_a_run_of_elsewhere_that_ended_stays_in_the_log_when_it_ends(
        win, qtbot, tmp_path):
    """The scheduler's run prints 30,000 lines and ends before the editor looks again, and you choose Clear log; two
    looks later you press Run now. When your run has ended the Log shows its line and its end, and still does two looks
    later, with none of the cleared lines (the editor reads those at once, a piece at a time, so that the run they are
    of has left before yours ends, and does not keep the Log on it)."""
    flow = write_blocks(tmp_path / "talked.yaml", {
        "manual": MANUAL, "mine": printing("mine speaks"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        talks(win, "two begins", 30_000)
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None)
        win.log.text.clear_log.trigger()  # (its entry in the Log's menu, without the menu's own wait)
    qtbot.wait(TWO_LOOKS)
    mine = run_now(win, qtbot, tab)
    ended = said(win), run_ends(win)
    qtbot.wait(TWO_LOOKS)

    assert ended == (["mine speaks"], [(mine, "success")]), messages(win)[:5]
    assert (said(win), run_ends(win)) == ended


# --- CX-1: the output you chose in Data preview, while a run of elsewhere goes on -------------------------------------

@pytest.mark.invariant("CX-1")
def test_the_output_you_chose_in_data_preview_stays_there_while_a_run_of_elsewhere_goes_on(win, qtbot, tmp_path):
    """The scheduler's run has made both outputs of maker and goes on in two. You select maker and choose its second
    output, count, in Data preview: count is still there two looks later."""
    flow = write_blocks(tmp_path / "chosen.yaml", {
        "nightly": NIGHTLY, "maker": {"type": "logic.python", "config": {
            "inputs": [], "outputs": ["orders", "count"], "code": 'orders = {"orders": [1, 2, 3]}\ncount = 3'}},
        "two": speaks_twice("two")}, ["nightly.start -> maker.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly"):
        comes(win, qtbot, "two begins")
        assert eventually(qtbot, lambda: tab.scene.nodes["maker"].status == "success"), tab.scene.nodes["maker"].status
        select(win, qtbot, tab, "maker")
        win.bottom_tabs.setCurrentWidget(win.preview)
        win.preview.ports.setCurrentText("count")  # as chosen in the box of outputs
        assert (label(win), box(win)) == ("maker.count:", "3")
        qtbot.wait(TWO_LOOKS)

        assert (label(win), box(win), win.preview.ports.currentText()) == ("maker.count:", "3", "count")


@pytest.mark.invariant("CX-1")
def test_a_run_from_a_terminal_of_the_flow_behind_leaves_data_preview_on_the_block_you_selected(win, qtbot, tmp_path):
    """Flow a is open behind flow b. b has run and you select its maker: Data preview shows its count. Flow a then runs
    from a terminal: two looks later, Data preview still shows b's maker's count."""
    a_flow = one_job(tmp_path / "a.yaml", "print('a speaks')")
    win.open_flow(a_flow)
    maker = {"type": "logic.python", "config": {"inputs": [], "outputs": ["count"], "code": "count = 3"}}
    b_tab = win.open_flow(write_blocks(tmp_path / "b.yaml", {"manual": MANUAL, "maker": maker},
                                       ["manual.start -> maker.after"]))
    run_now(win, qtbot, b_tab)
    select(win, qtbot, b_tab, "maker")
    win.bottom_tabs.setCurrentWidget(win.preview)
    assert (label(win), box(win)) == ("maker.count:", "3")

    run_elsewhere(win, a_flow)
    qtbot.wait(TWO_LOOKS)

    assert (label(win), box(win)) == ("maker.count:", "3")


# --- CX-3: a text selected on the canvas, after a change of tab --------------------------------------------------------

def properties_texts(win) -> list[str]:
    """The texts Properties shows in its text boxes (a text's words, a Python Code block's code)."""
    QApplication.processEvents()
    return [edit.toPlainText() for edit in win.properties.findChildren(CodeEdit) if edit.isVisibleTo(win.properties)]


@pytest.mark.invariant("CX-3")
def test_a_text_selected_in_a_flow_is_in_properties_again_when_you_come_back_to_its_tab(win, qtbot, tmp_path):
    """In flow A you put a text on the canvas, write its words and save (it stays selected); in flow B you select a
    block. Back on A, Properties shows A's text, and nothing of B's block nor of A's own."""
    a = win.open_flow(one_job(tmp_path / "a.yaml", "print('code of A')"))
    win.add_text(a, QPointF(0, -150))
    words = win.properties.findChild(CodeEdit)
    words.setPlainText("words of A")
    words.editing_finished.emit()
    assert win.save(a)
    b = win.open_flow(one_job(tmp_path / "b.yaml", "print('code of B')"))
    select(win, qtbot, b, "job")
    assert "print('code of B')" in properties_texts(win)

    win.tabs.setCurrentWidget(a)

    texts = properties_texts(win)
    assert "words of A" in texts and not any("code of" in text for text in texts), texts


# --- LG-6: the waits and tries of a run on the canvas, as for a run started here -------------------------------------

@pytest.mark.invariant("LG-6")
def test_your_runs_wait_keeps_counting_down_when_the_scheduler_runs_the_flows_other_start(win, qtbot, tmp_path):
    """You press Run now and your run waits 60 seconds in pause; the scheduler's run of the flow's other start goes on
    in two: under pause the time left still counts down."""
    flow = write_blocks(tmp_path / "yours.yaml", {
        "manual": MANUAL, "pause": {"type": "logic.wait", "config": {"seconds": 60}},
        "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> pause.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: counting(line(tab, "pause")), timeout=30_000), line(tab, "pause")
    with going(win, flow, "--trigger", "nightly"):
        comes(win, qtbot, "two begins")
        qtbot.wait(TWO_LOOKS)
        counted = line(tab, "pause")
    win.stop_action.trigger()  # Stop (Shift+F5): your run ends
    wait_runs(qtbot, tab, 1)

    assert counting(counted), counted


TRIED_AGAIN = ("import os, pathlib, time\nif not pathlib.Path('tried.txt').exists():\n"
               "    pathlib.Path('tried.txt').write_text('')\n    raise RuntimeError('the first try fails')\n"
               "while not os.path.exists('go.txt'):\n    time.sleep(0.05)\n")


@pytest.mark.invariant("LG-6")
def test_a_block_of_a_run_of_elsewhere_tried_again_says_so_under_it_and_data_preview_says_it_runs(win, qtbot, tmp_path):
    """The scheduler's run tries job a second time (its Retry allows two tries) and job waits: under job the canvas says
    running · attempt 2, as for a run started here, and with job selected Data preview says it is running."""
    flow = write_blocks(tmp_path / "again.yaml", {"nightly": NIGHTLY, "job": {
        "type": "logic.python", "config": {"inputs": [], "outputs": [], "code": TRIED_AGAIN},
        "retry": {"policy": "fixed", "delay": "0s", "max_attempts": 2}}}, ["nightly.start -> job.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=("go",)):
        node = tab.scene.nodes["job"]
        assert eventually(qtbot, lambda: node.status_text == "running · attempt 2", timeout=30_000), node.status_text
        select(win, qtbot, tab, "job")
        win.bottom_tabs.setCurrentWidget(win.preview)

        assert label(win) == "job: running, no output"


@pytest.mark.invariant("LG-6")
def test_your_run_ends_while_an_older_scheduled_run_goes_and_the_block_both_run_keeps_your_result(win, qtbot, tmp_path):
    """The scheduler's run waits in two, before shared; you press Run now, and your run runs shared and ends. shared
    still shows your run's result two looks later, and after you double-click your run in Run history: the scheduler's
    run, older, has not reached it."""
    flow = write_blocks(tmp_path / "shared.yaml", {
        "manual": MANUAL, "nightly": NIGHTLY, "two": speaks_twice("two"), "shared": printing("shared speaks")},
        ["manual.start -> shared.after", "nightly.start -> two.after", "two.done -> shared.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly"):
        comes(win, qtbot, "two begins")
        mine = run_now(win, qtbot, tab)
        qtbot.wait(TWO_LOOKS)
        assert tab.scene.nodes["shared"].status == "success", tab.scene.nodes["shared"].status
        double_click(win, mine)
        QApplication.processEvents()

        assert tab.scene.nodes["shared"].status == "success", tab.scene.nodes["shared"].status


# --- LG-6, CX-1: when runs have ended ----------------------------------------------------------------------------------

@pytest.mark.invariant("LG-6")
def test_a_run_of_elsewhere_going_when_you_open_its_flow_keeps_its_results_on_the_canvas_once_it_has_ended(
        win, qtbot, tmp_path):
    """The scheduler's run is going when you open its flow; it ends: one and two show its results, two looks later
    too."""
    flow = nightly_flow(tmp_path / "opened.yaml")
    with going(win, flow, "--trigger", "nightly") as proc:
        wait_without_the_editor(lambda: query(win, "SELECT 1 FROM logs WHERE message = 'two begins'"))
        tab = win.open_flow(flow)
        comes(win, qtbot, "two begins")
        open_gate(flow)
        assert proc.wait(60) == 0
    qtbot.wait(TWO_LOOKS)

    assert {block: tab.scene.nodes[block].status for block in ("one", "two")} == {"one": "success", "two": "success"}


@pytest.mark.invariant("CX-1")
def test_the_output_you_chose_in_data_preview_stays_there_after_your_run_has_ended(win, qtbot, tmp_path):
    """Your run made both outputs of maker and ended. You select maker and choose its second output, count, in Data
    preview: count is still there two looks later."""
    flow = write_blocks(tmp_path / "ended.yaml", {"manual": MANUAL, "maker": {"type": "logic.python", "config": {
        "inputs": [], "outputs": ["orders", "count"], "code": 'orders = {"orders": [1, 2, 3]}\ncount = 3'}}},
        ["manual.start -> maker.after"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    qtbot.wait(TWO_LOOKS)
    select(win, qtbot, tab, "maker")
    win.bottom_tabs.setCurrentWidget(win.preview)
    win.preview.ports.setCurrentText("count")  # as chosen in the box of outputs
    assert (label(win), box(win)) == ("maker.count:", "3")
    qtbot.wait(TWO_LOOKS)

    assert (label(win), box(win), win.preview.ports.currentText()) == ("maker.count:", "3", "count")


@pytest.mark.invariant("LG-6")
def test_a_block_inside_a_loop_of_a_run_of_elsewhere_says_how_its_items_ended_once_the_loop_has_ended(
        win, qtbot, tmp_path):
    """A Loop over a, b and c, one at a time; inside it make, then hold, which waits for a.txt on item a. The canvas
    shows make's end on a; a.txt comes, b and c pass, and the block after the Loop waits: make says ✓ 3."""
    hold = "import os, time\nwhile value == 'a' and not os.path.exists('a.txt'):\n    time.sleep(0.05)\noutput = value"
    after = "import os, time\nwhile not os.path.exists('end.txt'):\n    time.sleep(0.05)"
    flow = write_blocks(tmp_path / "items.yaml", {
        "manual": MANUAL,
        "names": {"type": "logic.python", "config": {"inputs": [], "code": "output = ['a', 'b', 'c']"}},
        "each": {"type": "logic.loop", "config": {"at_the_same_time": 1}},
        "make": {"type": "logic.python", "inside": "each", "config": {"inputs": ["item"], "code": "output = item"}},
        "hold": {"type": "logic.python", "inside": "each", "config": {"inputs": ["value"], "code": hold}},
        "after": {"type": "logic.python", "config": {"inputs": ["input"], "code": after}}},
        ["manual.start -> names.after", "names.output -> each.items", "each.item -> make.item",
         "make.output -> hold.value", "hold.output -> each.result", "each.results -> after.input"])
    tab = win.open_flow(flow)
    with going(win, flow, gates=("a", "end")):
        assert eventually(qtbot, lambda: tab.scene.nodes["make"].status == "success", timeout=30_000), messages(win)
        open_gate(flow, "a")
        assert eventually(qtbot, lambda: tab.scene.nodes["after"].status == "running"), messages(win)
        qtbot.wait(TWO_LOOKS)

        assert tab.scene.nodes["make"].status_text == "✓ 3", tab.scene.nodes["make"].status_text



# --- CX-3: a flow behind -----------------------------------------------------------------------------------------------

@pytest.mark.invariant("CX-3")
def test_the_tab_of_a_flow_run_by_the_scheduler_says_how_it_ended_as_soon_as_the_log_shows_that_run(
        win, qtbot, tmp_path):
    """The scheduler runs the flow you look at from start to end between two looks of the editor. When its lines come
    in the Log, the tab's tooltip already says how its line ended."""
    flow = nightly_flow(tmp_path / "tab.yaml")
    open_gate(flow)
    tab = win.open_flow(flow)
    run_elsewhere(win, flow, "--trigger", "nightly")
    assert eventually(qtbot, lambda: "two ends" in messages(win), timeout=10_000), messages(win)

    assert tooltip_lines(win, tab)[1].startswith("nightly: ok "), tooltip_lines(win, tab)


@pytest.mark.invariant("CX-3")
def test_the_run_you_selected_in_run_history_stays_selected_when_the_scheduler_runs_a_flow_behind(
        win, qtbot, tmp_path):
    """Flow A ran twice and you select its older run in Run history. The scheduler runs flow B, open behind: the run
    you selected is still the one selected two looks later."""
    b = nightly_flow(tmp_path / "b.yaml")
    open_gate(b)
    b_tab = win.open_flow(b)
    a_tab = win.open_flow(one_job(tmp_path / "a.yaml", "print('a')"))
    first = run_now(win, qtbot, a_tab)
    run_now(win, qtbot, a_tab)
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    table = win.history_panel.table
    (row,) = [r for r in range(table.rowCount()) if table.item(r, 0).text() == str(first)]
    click_row(table, row)
    run_elsewhere(win, b, "--trigger", "nightly")
    assert eventually(qtbot, lambda: tooltip_lines(win, b_tab)[1].startswith("nightly: ok "), timeout=10_000)
    qtbot.wait(TWO_LOOKS)

    assert [table.item(i.row(), 0).text() for i in table.selectionModel().selectedRows()] == [str(first)]


@pytest.mark.invariant("LG-6")
def test_a_block_your_run_has_not_reached_shows_nothing_of_an_older_scheduled_run_that_reaches_it_first(
        win, qtbot, tmp_path):
    """The scheduler's run waits in two, before shared; you press Run now, and your run waits in hold, before shared.
    two goes on and the scheduler's run runs shared: shared shows nothing of it, two looks later. hold goes on: shared
    shows your run's result."""
    flow = write_blocks(tmp_path / "ahead.yaml", {
        "manual": MANUAL, "nightly": NIGHTLY, "hold": speaks_twice("hold"), "two": speaks_twice("two"),
        "shared": printing("shared speaks")},
        ["manual.start -> hold.after", "hold.done -> shared.after", "nightly.start -> two.after",
         "two.done -> shared.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=("two", "hold")):
        comes(win, qtbot, "two begins")
        win.run_action.trigger()
        comes(win, qtbot, "hold begins")
        open_gate(flow, "two")
        wait_without_the_editor(lambda: query(win, "SELECT 1 FROM blocks WHERE block = 'shared' AND status = 'success'"))
        qtbot.wait(TWO_LOOKS)
        theirs = tab.scene.nodes["shared"].status
        open_gate(flow, "hold")
        wait_runs(qtbot, tab, 1)

    assert (theirs, tab.scene.nodes["shared"].status) == (None, "success")


@pytest.mark.invariant("LG-6")
def test_a_block_of_a_scheduled_run_after_one_your_run_has_taken_still_shows_how_it_ends(win, qtbot, tmp_path):
    """The scheduler's run has run shared and waits in two, then rest; you press Run now, and your run waits in hold,
    before shared. two goes on and ends: it says success two looks later, while rest waits."""
    flow = write_blocks(tmp_path / "beside.yaml", {
        "manual": MANUAL, "nightly": NIGHTLY, "shared": printing("shared speaks"), "hold": speaks_twice("hold"),
        "two": speaks_twice("two"), "rest": speaks_twice("rest")},
        ["nightly.start -> shared.after", "nightly.start -> two.after", "manual.start -> hold.after",
         "hold.done -> shared.after", "two.done -> rest.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=("two", "rest", "hold")):
        comes(win, qtbot, "shared speaks")
        comes(win, qtbot, "two begins")
        win.run_action.trigger()
        comes(win, qtbot, "hold begins")
        open_gate(flow, "two")
        comes(win, qtbot, "rest begins")
        qtbot.wait(TWO_LOOKS)
        two = tab.scene.nodes["two"].status
        open_gate(flow, "hold")
        wait_runs(qtbot, tab, 1)

    assert two == "success"


@pytest.mark.invariant("LG-6")
def test_a_block_run_again_alone_from_a_terminal_marks_the_block_after_it_old_on_the_canvas(win, qtbot, tmp_path):
    """You ran the flow whole. From a terminal, one is run again alone (taskloom run --only one) and waits; it ends:
    two, after it, is marked old on the canvas, as after Run only this block here. one is run alone once more and
    waits: two stays marked old meanwhile, as while Run only this block runs here."""
    flow = write_blocks(tmp_path / "again.yaml", {"manual": MANUAL, "one": speaks_twice("one"),
                                                   "two": printing("two speaks")},
                        ["manual.start -> one.after", "one.done -> two.after"])
    open_gate(flow, "one")
    tab = win.open_flow(flow)
    first = run_now(win, qtbot, tab)
    (tmp_path / "one.txt").unlink()
    with going(win, flow, "--only", "one", "--inputs-from", str(first), gates=("one",)) as proc:
        assert eventually(qtbot, lambda: tab.scene.nodes["one"].status == "running", timeout=20_000), messages(win)
        open_gate(flow, "one")
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: tab.scene.nodes["one"].status == "success"), messages(win)
    qtbot.wait(TWO_LOOKS)
    after_one = set(tab.scene.old)
    (tmp_path / "one.txt").unlink()
    with going(win, flow, "--only", "one", "--inputs-from", str(first), gates=("one",)):
        assert eventually(qtbot, lambda: tab.scene.nodes["one"].status == "running", timeout=20_000), messages(win)
        qtbot.wait(TWO_LOOKS)
        meanwhile = set(tab.scene.old)

    assert (after_one, meanwhile) == ({"two"}, {"two"})



@pytest.mark.invariant("CX-4")
def test_a_scheduled_run_of_the_other_line_empties_the_preview_and_it_stays_empty_while_that_run_goes(
        win, qtbot, tmp_path):
    """You ran the manual line and select maker: Data preview shows what it gave. The scheduler runs the other line:
    the preview shows nothing of the run before, two looks later too."""
    flow = write_blocks(tmp_path / "lines.yaml", {"manual": MANUAL, "maker": gives("maker gave"), "nightly": NIGHTLY,
                                                   "two": speaks_twice("two")},
                        ["manual.start -> maker.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    select(win, qtbot, tab, "maker")
    assert preview_data(win) == "maker gave"
    with going(win, flow, "--trigger", "nightly"):  # (the Log shows maker's lines only: two's state on the canvas)
        assert eventually(qtbot, lambda: tab.scene.nodes["two"].status == "running", timeout=20_000)
        qtbot.wait(TWO_LOOKS)

        assert nothing_in_the_preview(win) == "", nothing_in_the_preview(win)


# --- LG-1, LG-2, LG-4, NB-3: what a run writes to its own error output ----------------------------------------------

@pytest.mark.invariant("LG-4")
def test_a_run_you_open_from_run_history_while_yours_goes_gets_nothing_your_run_writes_to_its_error_output(
        win, qtbot, tmp_path):
    """The flow has run once. You run it again and, while job waits, double-click the first run in Run history; job
    then writes a line to the run's own error output (as a library may). Once your run has ended, the Log still shows
    the first run only, without that line; Latest run shows it."""
    tab = win.open_flow(one_job(tmp_path / "opened.yaml", "import os, time\nif os.path.exists('second.txt'):\n"
                                "    while not os.path.exists('go.txt'):\n        time.sleep(0.05)\n"
                                "    os.write(2, b'words of the second run\\n')"))
    first = run_now(win, qtbot, tab)
    (tmp_path / "second.txt").write_text("")
    win.run_action.trigger()
    qtbot.waitUntil(lambda: tab.scene.nodes["job"].status == "running", timeout=30_000)
    # (listed before the double-click: the editor lists a new run at its next look, every 2 s, and the rows move down)
    qtbot.waitUntil(lambda: tab.runs[-1].run_id in runs_listed(win), timeout=10_000)
    double_click(win, first)
    assert runs_shown(win) == [first]
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 2)

    assert runs_shown(win) == [first] and "words of the second run" not in messages(win)
    press(win, LATEST)
    assert "words of the second run" in messages(win)


def click_tab(win, tab) -> None:
    """Click the flow's tab, above the canvas."""
    bar = win.tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(win.tabs.indexOf(tab)).center())
    QApplication.processEvents()


@pytest.mark.invariant("LG-1")
def test_what_validate_says_with_an_older_run_opened_from_run_history_is_there_again_when_you_come_back_to_the_flow(
        win, qtbot, tmp_path):
    """The flow (with spare, connected to no start block) has run. You double-click that run in Run history and press
    Validate, which warns that spare is off; you open another flow and click the first one's tab: the Log shows the run
    you opened and the warning."""
    tab = win.open_flow(write_blocks(tmp_path / "opened.yaml", {"manual": MANUAL, "job": printing("job"),
                                                                 "spare": SPARE}, ["manual.start -> job.after"]))
    first = run_now(win, qtbot, tab)
    double_click(win, first)
    win.validate_action.trigger()  # F7
    assert len(validated(win)) == 1, messages(win)

    win.open_flow(one_job(tmp_path / "other.yaml", "print('other')"))
    click_tab(win, tab)

    assert win.current is tab and runs_shown(win) == [first] and len(validated(win)) == 1, messages(win)


@pytest.mark.invariant("LG-2")
def test_what_a_block_run_again_alone_writes_to_the_runs_error_output_is_a_line_of_that_run_about_no_block(
        win, qtbot, tmp_path):
    """The flow has run; you look at Data preview and run job again alone (right-click, Run only this block). It
    writes a plain line to the run's own error output (as a library may): that is no refusal. Data preview stays in
    front, no block becomes selected, and the line is OUTPUT, once under All blocks and not under job."""
    tab = win.open_flow(one_job(tmp_path / "again.yaml", "import os\nos.write(2, b'plain words\\n')"))
    run_now(win, qtbot, tab)
    win.bottom_tabs.setCurrentWidget(win.preview)

    step = right_click_and_choose(win, qtbot, tab, "job", RUN_ONLY)

    assert step.status == "success" and win.bottom_tabs.currentWidget() is win.preview
    assert tab.scene.selected_block_ids() == []
    assert [(line.level, line.message) for line in log_lines(win) if "words" in line.message] == [
        ("OUTPUT", "plain words")]
    assert "plain words" not in [line.message for line in under(win, qtbot, tab, "job")]


@pytest.fixture
def quiet_block(tmp_path):
    """The Global block Quiet (user.quiet: no inputs, it does nothing), a file in the blocks folder of the home the
    window opens with (ask for it before win)."""
    return write_reusable_block(Home(tmp_path / "home").blocks_dir, "Quiet", "Does nothing.", "",
                                {"inputs": [], "outputs": [], "use_environment": False, "code": "pass"})


@pytest.mark.invariant("LG-2")
def test_a_warning_about_no_block_beside_a_refusal_shows_under_all_blocks_only(quiet_block, win, qtbot, tmp_path):
    """The flow manual -> quiet (a Global block, a file in your blocks folder) has run. The file then gets broken and
    you run quiet again alone: the run refuses, and before why, says the file did not load. quiet is then selected and
    the Log shows why it was refused, not the warning, which is about no block; under All blocks the warning is there
    once."""
    tab = win.open_flow(write_blocks(tmp_path / "quiet.yaml", {"manual": MANUAL, "quiet": {"type": "user.quiet"}},
                                     ["manual.start -> quiet.after"]))
    run_now(win, qtbot, tab)
    quiet_block.write_text("this is not Python\n")

    right_click_and_choose(win, qtbot, tab, "quiet", RUN_ONLY)

    assert tab.scene.selected_block_ids() == ["quiet"]
    shown = messages(win)
    assert any(m.startswith("error: quiet: ") for m in shown), shown
    assert not [m for m in shown if "could not load user block file" in m], shown
    click_empty_canvas(win, qtbot, tab)
    assert len([m for m in messages(win) if "could not load user block file" in m]) == 1, messages(win)


@pytest.mark.invariant("LG-1")
def test_a_block_with_an_id_of_its_own_refused_shows_why_under_it(quiet_block, win, qtbot, tmp_path):
    """The flow manual -> quiet (a Global block whose results are kept by an id of its own, as for a block added in the
    editor) has run. The file then gets broken and you run quiet again alone: the run refuses. quiet is then selected
    and the Log shows why."""
    tab = win.open_flow(write_blocks(tmp_path / "own_id.yaml", {
        "manual": MANUAL, "quiet": {"type": "user.quiet", "id": "b-0123456789ab"}}, ["manual.start -> quiet.after"]))
    run_now(win, qtbot, tab)
    quiet_block.write_text("this is not Python\n")

    right_click_and_choose(win, qtbot, tab, "quiet", RUN_ONLY)

    assert tab.scene.selected_block_ids() == ["quiet"]
    assert any(m.startswith("error: quiet: ") for m in messages(win)), messages(win)


@pytest.mark.invariant("LG-1")
def test_a_block_run_again_refused_for_another_blocks_problem_selects_that_block_with_why(
        quiet_block, win, qtbot, tmp_path):
    """The flow manual -> job -> quiet (quiet a Global block, a file in your blocks folder) has run. quiet's file then
    gets broken and you run from job on again: the run refuses, because of quiet. quiet is then selected and the Log
    shows why."""
    tab = win.open_flow(write_blocks(tmp_path / "other.yaml", {
        "manual": MANUAL, "job": printing("job"), "quiet": {"type": "user.quiet"}},
        ["manual.start -> job.after", "job.done -> quiet.after"]))
    run_now(win, qtbot, tab)
    quiet_block.write_text("this is not Python\n")

    right_click_and_choose(win, qtbot, tab, "job", RUN_ON)

    assert tab.scene.selected_block_ids() == ["quiet"], messages(win)
    assert any(m.startswith("error: quiet: ") for m in messages(win)), messages(win)


@pytest.mark.invariant("CX-1")
def test_a_block_alone_selected_and_refused_leaves_the_tab_you_chose_on_the_right(quiet_block, win, qtbot, tmp_path):
    """The flow manual -> quiet has run; quiet alone is selected and you look at the Flow tab of the right panel.
    quiet's file then gets broken and you run quiet again alone: the run refuses, and Flow stays in front."""
    tab = win.open_flow(write_blocks(tmp_path / "chosen.yaml", {"manual": MANUAL, "quiet": {"type": "user.quiet"}},
                                     ["manual.start -> quiet.after"]))
    run_now(win, qtbot, tab)
    quiet_block.write_text("this is not Python\n")
    select(win, qtbot, tab, "quiet")
    win.right_tabs.setCurrentWidget(win.flow_settings)

    right_click_and_choose(win, qtbot, tab, "quiet", RUN_ONLY)

    assert any(m.startswith("error: quiet: ") for m in messages(win)), messages(win)
    assert tab.scene.selected_block_ids() == ["quiet"] and win.right_tabs.currentWidget() is win.flow_settings


@pytest.mark.invariant("NB-3")
def test_a_block_renamed_while_it_runs_keeps_the_error_it_writes_naming_it(win, qtbot, tmp_path):
    """job (its results kept by an id of its own, as for a block added in the editor) waits; you rename it load_sales
    in Properties while the run goes. It then writes 'error: job: disk full' to the run's own error output: once the
    run has ended, that line is under load_sales."""
    flow = one_job(tmp_path / "renamed.yaml", "import os, time\nwhile not os.path.exists('go.txt'):\n"
                   "    time.sleep(0.05)\nos.write(2, b'error: job: disk full\\n')")
    spec = yaml.safe_load(flow.read_text())
    spec["blocks"]["job"]["id"] = "b-0123456789ab"
    flow.write_text(yaml.safe_dump(spec, sort_keys=False))
    tab = win.open_flow(flow)
    select(win, qtbot, tab, "job")
    win.run_action.trigger()
    qtbot.waitUntil(lambda: tab.scene.nodes["job"].status == "running", timeout=30_000)
    type_in(field(win, "Name"), "load_sales")
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 1)

    assert "error: job: disk full" in [line.message for line in under(win, qtbot, tab, "load_sales")]
    tab.doc.dirty = False


@pytest.mark.invariant("LG-4")
def test_what_validate_said_before_a_run_of_elsewhere_that_went_between_two_looks_leaves_with_the_run_before(
        win, qtbot, tmp_path):
    """You press Validate, which warns about a block; then the scheduler's run of the flow starts and ends between two
    looks of the editor. The Log changes to that run, its lines and its end, without the warning said before it
    began, two looks later too."""
    flow = write_blocks(tmp_path / "before.yaml", {"nightly": NIGHTLY, "two": speaks_twice("two"), "spare": SPARE},
                        ["nightly.start -> two.after"])
    open_gate(flow)
    win.open_flow(flow)
    win.validate_action.trigger()  # F7
    assert len(validated(win)) == 1, messages(win)
    run_id = run_elsewhere(win, flow, "--trigger", "nightly")  # (the editor gets no turn meanwhile)
    qtbot.wait(TWO_LOOKS)

    assert [text for text in said(win) if text in SAID] == ["two begins", "two ends"], messages(win)
    assert run_ends(win) == [(run_id, "success")]
    assert validated(win) == [], messages(win)


@pytest.mark.invariant("LG-4")
def test_what_validate_said_while_a_run_of_elsewhere_went_between_two_looks_stands_where_it_was_said(
        win, qtbot, tmp_path):
    """The scheduler's run of the flow starts and two says it begins; you press Validate, which warns about spare; two
    then ends and so does the run, all before the editor looks again. The Log changes to that run, with the warning
    between "two begins" and "two ends", where it was said."""
    flow = write_blocks(tmp_path / "while.yaml", {"nightly": NIGHTLY, "two": speaks_twice("two"), "spare": SPARE},
                        ["nightly.start -> two.after"])
    win.open_flow(flow)
    proc = start_elsewhere(win, flow, "--trigger", "nightly")
    try:  # (the editor gets no turn meanwhile)
        wait_without_the_editor(lambda: query(win, "SELECT 1 FROM logs WHERE message = 'two begins'"))
        win.validate_action.trigger()  # F7
        (warning,) = validated(win)
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None)
    finally:
        stop_elsewhere(proc)

    assert eventually(qtbot, lambda: "two ends" in messages(win)), messages(win)
    shown = messages(win)
    assert shown.index("two begins") < shown.index(warning) < shown.index("two ends"), shown


@pytest.mark.invariant("LG-4")
def test_what_validate_says_as_soon_as_you_press_run_now_stays_with_that_run(win, qtbot, tmp_path):
    """You press Run now and at once Validate, which warns about spare, before the run has begun in Run history (its
    process is still starting): once the run has ended, the Log shows that run and the warning with it."""
    tab = win.open_flow(write_blocks(tmp_path / "at_once.yaml", {"manual": MANUAL, "job": printing("job"),
                                                                  "spare": SPARE}, ["manual.start -> job.after"]))
    win.run_action.trigger()  # Run now
    win.validate_action.trigger()  # F7, before the editor gets a turn
    warned, begun = validated(win), query(win, "SELECT id FROM runs")
    run_id = wait_runs(qtbot, tab, 1)

    assert len(warned) == 1 and begun == [], (warned, begun, messages(win))
    assert runs_shown(win) == [run_id] and validated(win) == warned, messages(win)
