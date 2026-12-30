"""The panels show where you are (docs/promises/panels-in-context.yaml, CX-1 to CX-4): Data preview, Run history and
every other place of the window that shows a run's results show those of the flow you look at and the block you selected
in it, and nothing of another. The Log's own promises are in tests/test_log_in_context.py.

Driven through the real editor (the `win` fixture) and real runs. What a place shows is read from its widgets as they
are on screen (`texts`), whatever kind they are, so that a panel changed or added later is read too."""

import datetime as dt
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QComboBox, QDockWidget,  # noqa: E402
                               QLabel, QLineEdit, QListView, QPlainTextEdit, QSizeGrip, QTabWidget, QTextEdit,
                               QTreeView, QWidget)

from taskloom.editor.dialogs import RunDialog  # noqa: E402
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_lines import menu_action, start_from, wait_runs  # noqa: E402
from tests.test_log_in_context import messages, one_job, run_now, runs_shown  # noqa: E402
from tests.test_log_runs_from_elsewhere import TWO_LOOKS, going, open_gate, speaks_twice, written  # noqa: E402
from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, eventually, printing, wait_without_the_editor,  # noqa: E402
                                             write_blocks)
from tests.test_rerun_carries_on import RUN_ONLY, plain  # noqa: E402
from tests.test_rerun_refusal_seen import select  # noqa: E402

# --- what a place of the window shows ---------------------------------------------------------------------------------


def _cells(view: QAbstractItemView) -> list[str]:
    model, found = view.model(), []

    def columns(parent):
        return range(1 if isinstance(view, QListView) else model.columnCount(parent))  # (a list has no columns)

    def of(parent):
        for row in range(model.rowCount(parent)):
            for column in columns(parent):
                index = model.index(row, column, parent)
                found.extend(str(index.data(role) or "") for role in (Qt.DisplayRole, Qt.ToolTipRole))
            if isinstance(view, QTreeView):  # (a table has no rows inside its rows)
                of(model.index(row, 0, parent))
    if model is not None:
        of(view.rootIndex())
        found += [str(model.headerData(c, Qt.Horizontal) or "") for c in columns(view.rootIndex())]
    return found


def texts(place: QWidget) -> str:
    """Every text `place` shows or would show when it is in front, a line each: its labels, buttons, boxes, lists and
    tables, and the help over them; not what it holds hidden."""
    found = []
    for widget in (place, *place.findChildren(QWidget)):
        if widget is not place and not widget.isVisibleTo(place):
            continue
        found.append(widget.toolTip())
        if isinstance(widget, (QLabel, QAbstractButton, QLineEdit)):
            found.append(plain(widget.text()) if isinstance(widget, QLabel) else widget.text())
        elif isinstance(widget, QComboBox):
            found += [widget.itemText(n) for n in range(widget.count())]
        elif isinstance(widget, (QPlainTextEdit, QTextEdit)):
            found.append(widget.toPlainText())
        elif isinstance(widget, QAbstractItemView):
            found += _cells(widget)
    return "\n".join(text for text in found if text)


def canvas_texts(tab, block: str | None = None) -> str:
    """Every text the canvas shows (`block`: that block's box only), and what its tips say."""
    node = tab.scene.nodes.get(block)
    items = [item for item in tab.scene.items() if node is None or node in (item, item.parentItem())]
    found = [getattr(tab.scene.nodes[b], "status_text", "") or "" for b in tab.scene.nodes if block in (None, b)]
    for item in items:
        found.append(item.toolTip())
        for text in ("toPlainText", "text"):
            shows = getattr(item, text, None)
            if callable(shows):
                found.append(str(shows()))
    return "\n".join(found)


def history_rows(win) -> list[dict[str, str]]:
    """Run history as it is on screen: a row each, {column: text}."""
    table = win.history_panel.table
    names = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
    return [{name: table.item(r, c).text() if table.item(r, c) else "" for c, name in enumerate(names)}
            for r in range(table.rowCount())]


def runs_listed(win) -> list[int]:
    return [int(row["Run"]) for row in history_rows(win)]


def preview_data(win) -> str:
    """What Data preview shows of a result: its table's cells and its box's text (not the label over them)."""
    view, box = win.preview.view, win.preview.text
    shows = _cells(view) if view.isVisibleTo(win.preview) else []
    return "\n".join([*filter(None, shows), box.toPlainText() if box.isVisibleTo(win.preview) else ""]).strip()


def nothing_in_the_preview(win) -> str:
    """'' when Data preview shows nothing; else what it shows and what its label says."""
    label = win.preview.label.text()
    data = preview_data(win)
    return "" if not data and label in ("", win.preview.HINT) else f"{label!r}: {data[:80]!r}"


# --- what the user does -----------------------------------------------------------------------------------------------

def click_empty_canvas(win, qtbot, tab):
    """Click where the canvas has nothing: no block is selected."""
    qtbot.waitExposed(win)
    view, area = tab.view, tab.view.viewport().rect()
    at = next(QPoint(x, y) for y in range(area.height() - 12, 0, -20) for x in range(12, area.width(), 20)
              if view.itemAt(x, y) is None and view.viewport().childAt(x, y) is None)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    QApplication.processEvents()
    assert tab.scene.selected_block_ids() == []


def select_several(tab, *blocks):
    """Select `blocks` together (as Ctrl+click does)."""
    tab.scene.clearSelection()
    for block in blocks:
        tab.scene.nodes[block].setSelected(True)
    QApplication.processEvents()


def go(win, qtbot, tab, selected: str | tuple | None):
    """In the flow you look at, select one block, several (a tuple) or none (a click on the empty canvas)."""
    if selected is None:
        click_empty_canvas(win, qtbot, tab)
    elif isinstance(selected, tuple):
        select_several(tab, *selected)
    else:
        select(win, qtbot, tab, selected)


def gives(text: str) -> dict:
    """A block that gives the text `text`."""
    return {"type": "logic.python", "config": {"inputs": [], "code": f"output = {text!r}"}}


def placed(blocks: dict) -> dict:
    """The same blocks beside each other, with room between them."""
    return {block: {**spec, "ui": {"x": 300 * n, "y": 0}} for n, (block, spec) in enumerate(blocks.items())}


def two_blocks(path: Path, says="") -> Path:
    """start -> first and second, which give "<says>first gave" and "<says>second gave"."""
    return write_blocks(path, placed({"start": MANUAL, "first": gives(f"{says}first gave"),
                                      "second": gives(f"{says}second gave")}),
                        ["start.start -> first.after", "start.start -> second.after"])


# --- CX-3: every place of the window, with two flows open that have run -----------------------------------------------

SHOWS_RESULTS = {"Log", "Data preview", "Run history", "Properties", "the canvas"}
LEFT_OUT = {  # (read too: they must show no result)
    "Blocks": "the list of the types of block: it is the same whatever ran",
    "Parameters": "the flow's settings, not a run's results",
    "Flow": "the flow's settings, not a run's results",
    "the canvas's own bars": "Find and the loaded state's bar: a run's number and its times, no result",
}
NOT_READ = {
    "Documentation": "the documentation: it is the same whatever ran",
    "running_flows": "it lists the flows that run whichever you look at, on purpose (docs/promises/running-flows.yaml)",
    # Windows of their own, opened for one flow or block that their title names, not places of this window: Commit
    # History, a block's results over its runs, the run with inputs you choose, and the question of an Ask block.
}
MARK = re.compile(r"(north|south)/(\w+)/(printed|gave|broke)")
READS_FROM = {"look": "load", "styled": "clean"}  # what these show of their own is what they got from that block


def places(win) -> dict[str, QWidget]:
    """Every place of the window, found from the window itself: each page of its panels, by the name on its tab, each
    panel without tabs, by its title, and each thing in the bar at the bottom, by its name in the window."""
    found = {}
    for dock in win.findChildren(QDockWidget):
        inside = dock.widget()
        if isinstance(inside, QTabWidget):
            found.update({inside.tabText(n): inside.widget(n) for n in range(inside.count())})
        else:
            found[dock.windowTitle() or type(dock).__name__] = dock
    for widget in win.statusBar().findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
        if not isinstance(widget, QSizeGrip) and (widget.isVisibleTo(win) or isinstance(widget, QAbstractButton)):
            found[next((name for name, value in vars(win).items() if value is widget), type(widget).__name__)] = widget
    found["the canvas"] = found["the canvas's own bars"] = win.tabs.currentWidget()
    return found


def marked(path: Path) -> Path:
    """A flow whose blocks name the flow and themselves in all they print, give and fail with (their code does not hold
    those words): load and clean give a text and a table, look (Inspect) shows load's text on the canvas, styled shows
    clean's table in Properties, broken fails."""
    def says(block: str, code: str, **config) -> dict:
        return {"type": "logic.python", "config": {
            "inputs": [], **config, "code": f"mark = '/'.join(['{path.stem}', '{block}', ''])\n"
                                            f"print(mark + 'printed')\n{code}"}}
    blocks = {"start": MANUAL, "load": says("load", "output = mark + 'gave'"),
              "clean": says("clean", "import polars as pl\noutput = pl.DataFrame({'said': [mark + 'gave']})"),
              "look": {"type": "logic.inspect"}, "styled": {"type": "reports.table_stylizer"},
              "broken": says("broken", "raise ValueError(mark + 'broke')", outputs=[])}
    look_in, styled_in = "value", "table"
    return write_blocks(path, placed(blocks), [
        "start.start -> load.after", "start.start -> clean.after", "start.start -> broken.after",
        f"load.output -> look.{look_in}", f"clean.output -> styled.{styled_in}"])


def runs_of(win, flow: Path, block: str | None) -> list[int]:
    """The flow's runs (`block`: those it took part in), the newest first, from the run history itself."""
    with closing(sqlite3.connect(win.home.history_db)) as db:
        return [run for (run,) in db.execute(
            "SELECT id FROM runs WHERE flow_path = ? AND "
            "(? IS NULL OR id IN (SELECT run_id FROM blocks WHERE block = ?)) ORDER BY id DESC",
            (str(flow.resolve()), block, block))]


def not_its_own(win, tab, place: str, widget: QWidget, seen: dict) -> list[str]:
    """What `place` shows of a flow or a block other than where you are."""
    flow, selected = tab.doc.path.stem, tab.scene.selected_block_ids()
    block = selected[0] if len(selected) == 1 else None
    shows = canvas_texts(tab) if place == "the canvas" else texts(widget)
    marks = set(MARK.findall(shows))
    seen.setdefault(place, set()).update(mark[0] for mark in marks)

    def own(mark) -> bool:
        whose, by, kind = mark
        if whose != flow:
            return False
        if place == "the canvas" or block is None:  # (with no block, or several: only the Log and Run history show)
            return place in ("the canvas", "Log", "Run history")
        return by == block or (by == READS_FROM.get(block) and kind == "gave")

    wrong = ["/".join(mark) for mark in sorted(marks) if not own(mark)]
    if place == "Run history":
        others = set(runs_listed(win)) - set(runs_of(win, tab.doc.path, block))
        wrong += [f"run #{run}" for run in sorted(others)]
    if place == "the canvas":
        for name in tab.scene.nodes:
            wrong += [f"{'/'.join(mark)} on {name}" for mark in MARK.findall(canvas_texts(tab, name))
                      if mark[1] not in (name, READS_FROM.get(name))]
    return wrong


@pytest.mark.invariant("CX-3")
def test_no_place_of_the_window_ever_shows_a_result_of_another_flow_or_block(win, qtbot, tmp_path):
    """Two flows with blocks of the same names are open and have run, one of them a second time with one block only.
    You go from every place you can be in (either flow, with no block, one or two selected) to every other: no panel,
    nor the canvas, shows a line, an output or a run of another flow or block. The panels are found from the window: a
    new one is in this test, or named above with why not."""
    tabs = {name: win.open_flow(marked(tmp_path / f"{name}.yaml")) for name in ("north", "south")}
    for name, runs in (("north", 1), ("south", 1), ("north", 2)):
        win.tabs.setCurrentWidget(tabs[name])
        if runs == 2:
            menu_action(win, tabs[name], "load", RUN_ONLY).trigger()
        else:
            start_from(win, tabs[name], "start")
        wait_runs(qtbot, tabs[name], runs)
    known = {*SHOWS_RESULTS, *LEFT_OUT, *NOT_READ}
    assert set(places(win)) == known, "a place of the window this test does not know (or one that is gone)"

    stops = [(name, selected) for name in tabs for selected in (None, "load", "look", "styled", "broken",
                                                                ("load", "clean"))]
    wrong, seen = {}, {}

    def look(where: str):
        tab = win.tabs.currentWidget()
        for place, widget in places(win).items():
            if place not in NOT_READ and place != "the canvas's own bars":
                for what in not_its_own(win, tab, place, widget, seen):
                    wrong.setdefault((place, where, what), None)

    for start in stops:
        for end in stops:
            for name, selected in (start, end):
                win.tabs.setCurrentWidget(tabs[name])
                QApplication.processEvents()
                look(f"{name}, as you come to its tab with {tabs[name].scene.selected_block_ids()} selected")
                go(win, qtbot, tabs[name], selected)
                look(f"{name} with {selected} selected")

    by_place = {place: [f"{where}: {what}" for p, where, what in wrong if p == place] for place in known}
    assert not wrong, {place: (len(found), found[:3]) for place, found in by_place.items() if found}
    assert {place for place, flows in seen.items() if flows == {"north", "south"}} == SHOWS_RESULTS, \
        f"a place whose results this test never saw, or one that shows some and should not: {seen}"


# --- CX-1: Data preview -----------------------------------------------------------------------------------------------

LEAVES = {
    "you click the empty canvas": lambda win, qtbot, tab, other: click_empty_canvas(win, qtbot, tab),
    "you select two blocks": lambda win, qtbot, tab, other: select_several(tab, "first", "second"),
    "you delete the block": lambda win, qtbot, tab, other: (tab.view.setFocus(),
                                                            QTest.keyClick(tab.view, Qt.Key_Delete)),
    "you go to a flow with nothing selected": lambda win, qtbot, tab, other: win.tabs.setCurrentWidget(other),
}


@pytest.mark.invariant("CX-1")
@pytest.mark.parametrize("then", LEAVES)
def test_the_preview_empties_when_its_block_is_no_longer_the_one_selected(win, qtbot, tmp_path, then):
    """A block is selected and Data preview shows its output. Then you click the empty canvas, select a second block
    too, delete the block, or go to another flow where nothing is selected: the preview shows nothing."""
    other = win.open_flow(two_blocks(tmp_path / "other.yaml", "the other's "))
    run_now(win, qtbot, other)
    tab = win.open_flow(two_blocks(tmp_path / "flow.yaml"))
    run_now(win, qtbot, tab)
    select(win, qtbot, tab, "first")
    assert preview_data(win) == "first gave"

    LEAVES[then](win, qtbot, tab, other)
    QApplication.processEvents()
    clean(win)

    assert nothing_in_the_preview(win) == ""


@pytest.mark.invariant("CX-1")
def test_back_on_a_flows_tab_the_preview_shows_that_tabs_own_block(win, qtbot, tmp_path):
    """In each of two flows with blocks of the same names you select one. Going from tab to tab and back, the preview
    shows each time the output of the block selected in the flow you look at."""
    tabs = {says: win.open_flow(two_blocks(tmp_path / f"{says}.yaml", f"{says} ")) for says in ("one", "two")}
    for tab in tabs.values():
        win.tabs.setCurrentWidget(tab)
        run_now(win, qtbot, tab)
    win.tabs.setCurrentWidget(tabs["one"])
    select(win, qtbot, tabs["one"], "first")
    win.tabs.setCurrentWidget(tabs["two"])
    select(win, qtbot, tabs["two"], "second")

    shown = []
    for says in ("one", "two", "one"):
        win.tabs.setCurrentWidget(tabs[says])
        QApplication.processEvents()
        shown.append(preview_data(win))
    assert shown == ["one first gave", "two second gave", "one first gave"]


@pytest.mark.invariant("CX-1")
def test_a_log_message_leaves_the_preview_when_you_select_a_block_and_then_none(win, qtbot, tmp_path):
    """You open a long message of the Log ("show all"): it is in Data preview. You select a block: its output is there
    instead; you click the empty canvas: neither is. A message you open and leave by a change of tab is gone too."""
    flow = write_blocks(tmp_path / "long.yaml", placed({
        "start": MANUAL, "talk": printing("\n".join(f"line {n}" for n in range(300))), "job": gives("job gave")}),
        ["start.start -> talk.after", "start.start -> job.after"])
    other = win.open_flow(one_job(tmp_path / "other.yaml"))
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)

    def show_all():
        win.bottom_tabs.setCurrentWidget(win.log)
        view = win.log.text
        found = view.document().find("show all")
        view.setTextCursor(found)
        view.ensureCursorVisible()
        QApplication.processEvents()
        QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.cursorRect(found).center() - QPoint(12, 0))
        QApplication.processEvents()
        assert "line 299" in preview_data(win), "the message did not open in Data preview"

    show_all()
    select(win, qtbot, tab, "job")
    with_a_block = preview_data(win)
    click_empty_canvas(win, qtbot, tab)
    with_none = nothing_in_the_preview(win)
    show_all()
    win.tabs.setCurrentWidget(other)
    QApplication.processEvents()

    assert (with_a_block, with_none, nothing_in_the_preview(win)) == ("job gave", "", "")


@pytest.mark.invariant("CX-1")
def test_with_an_earlier_run_open_each_block_you_select_shows_its_output_of_that_run(win, qtbot, tmp_path):
    """The flow ran twice, with other outputs each time. You open the first run from Run history with `first` selected,
    then select `second`: the preview shows what each gave in the first run, not in the last."""
    flow = two_blocks(tmp_path / "flow.yaml", "old ")
    tab = win.open_flow(flow)
    old = run_now(win, qtbot, tab)
    for block in ("first", "second"):
        tab.doc.set_block_value(block, "code", f"output = 'new {block} gave'")
    assert win.save(tab)
    run_now(win, qtbot, tab)
    select(win, qtbot, tab, "first")
    assert preview_data(win) == "new first gave"

    double_click(win, old)
    first = preview_data(win)
    select(win, qtbot, tab, "second")
    assert (first, preview_data(win)) == ("old first gave", "old second gave")


@pytest.mark.invariant("CX-1")
@pytest.mark.invariant("CX-2")
def test_a_flow_that_never_ran_shows_empty_panels_after_one_that_did(win, qtbot, tmp_path):
    """You go from a flow that ran, with a block selected, to a new one that never ran, and select its block of the
    same name: Log, Data preview and Run history are empty, before you select it and after."""
    ran = win.open_flow(two_blocks(tmp_path / "ran.yaml"))
    run_now(win, qtbot, ran)
    select(win, qtbot, ran, "first")

    new = win.open_flow(two_blocks(tmp_path / "new.yaml"))
    opened = (messages(win), nothing_in_the_preview(win), history_rows(win))
    select(win, qtbot, new, "first")

    assert opened == ([], "", [])
    assert (messages(win), nothing_in_the_preview(win), history_rows(win)) == ([], "", [])


# --- CX-2: Run history ------------------------------------------------------------------------------------------------

BLOCKS_COLUMNS = ["Run", "Started", "Started by", "Status", "Duration", "Tries", "Inputs", "Outputs", "Error"]


def block_record(win, run: int, block: str) -> tuple[str, str, str]:
    """What the run history holds of `block` in `run`: when the run started, and how long the block itself took, as Run
    history writes them, and its tries."""
    with closing(sqlite3.connect(win.home.history_db)) as db:
        ((began, started, finished, tries),) = db.execute(
            "SELECT r.started, b.started, b.finished, b.attempts FROM runs r JOIN blocks b ON b.run_id = r.id "
            "WHERE r.id = ? AND b.block = ?", (run, block))
    took = (dt.datetime.fromisoformat(finished) - dt.datetime.fromisoformat(started)).total_seconds()
    return began.replace("T", " ")[:19], f"{took:.1f} s", str(tries)


@pytest.mark.invariant("CX-2")
def test_run_history_lists_the_selected_blocks_runs_with_its_own_status_time_tries_and_error(win, qtbot, tmp_path):
    """load takes 1.5 seconds, clean fails twice, report is skipped, and other hangs on a second start block. The flow
    runs from each start block and then load alone. The moment you click a block, Run history lists only the runs it
    took part in, with its own status, duration, tries and error; with none or two selected, or after Show all, the
    flow's three runs with the flow's columns."""
    flow = write_blocks(tmp_path / "lines.yaml", placed({
        "start": MANUAL, "load": {"type": "logic.python", "config": {
            "inputs": [], "code": "import time\ntime.sleep(1.5)\noutput = 1"}},
        "clean": {"type": "logic.python", "retry": {"policy": "fixed", "max_attempts": 2, "delay": 0},
                  "config": {"code": "raise ValueError('no sales today')"}},
        "report": {"type": "logic.python", "config": {"code": "output = input"}},
        "start_2": MANUAL, "other": gives("other gave")}),
        ["start.start -> load.after", "load.output -> clean.input", "clean.output -> report.input",
         "start_2.start -> other.after"])
    tab = win.open_flow(flow)
    start_from(win, tab, "start")
    first = wait_runs(qtbot, tab, 1)
    start_from(win, tab, "start_2")
    second = wait_runs(qtbot, tab, 2)
    menu_action(win, tab, "load", RUN_ONLY).trigger()
    third = wait_runs(qtbot, tab, 3)
    click_empty_canvas(win, qtbot, tab)
    flows = history_rows(win)
    assert [int(row["Run"]) for row in flows] == [third, second, first] and "Parameters" in flows[0]

    listed = {}
    for block in ("load", "clean", "report", "other"):
        select(win, qtbot, tab, block)
        listed[block] = history_rows(win)
    assert {block: [int(row["Run"]) for row in found] for block, found in listed.items()} == {
        "load": [third, first], "clean": [first], "report": [first], "other": [second]}
    assert list(listed["clean"][0]) == BLOCKS_COLUMNS

    began, took, tries = block_record(win, first, "clean")
    (cleans,) = listed["clean"]
    assert "no sales today" in cleans.pop("Error")
    assert cleans == {"Run": str(first), "Started": began, "Started by": "start", "Status": "failed", "Duration": took,
                      "Tries": tries, "Inputs": "input: 1", "Outputs": "–"} and tries == "2"
    assert [(row["Status"], row["Started by"], row["Duration"], row["Tries"], row["Error"]) for row in listed["load"]] \
        == [("success", "only load", block_record(win, third, "load")[1], "1", ""),
            ("success", "start", block_record(win, first, "load")[1], "1", "")]
    (reports,) = listed["report"]
    assert (reports["Status"], reports["Duration"], reports["Tries"]) == ("skipped", "", "")

    (show_all,) = [b for b in win.history_panel.findChildren(QAbstractButton) if b.text() == "Show all"]
    assert "Showing other" in texts(win.history_panel)
    QTest.mouseClick(show_all, Qt.LeftButton)
    assert history_rows(win) == flows and tab.scene.selected_block_ids() == []
    select_several(tab, "load", "clean")
    assert history_rows(win) == flows


@pytest.mark.invariant("CX-2")
def test_a_run_opened_from_a_blocks_run_history_is_shown_with_the_block_still_selected(win, qtbot, tmp_path):
    """With `first` selected you double-click the older of its two runs: the Log and Data preview show the block in
    that run, and Run history goes on listing the block's runs."""
    tab = win.open_flow(two_blocks(tmp_path / "flow.yaml"))
    old = run_now(win, qtbot, tab)
    tab.doc.set_block_value("first", "code", "print('new')\noutput = 'first gave more'")
    assert win.save(tab)
    new = run_now(win, qtbot, tab)
    select(win, qtbot, tab, "first")

    double_click(win, old)

    assert tab.scene.selected_block_ids() == ["first"]
    assert (preview_data(win), messages(win), runs_listed(win)) == ("first gave", [], [new, old])
    assert list(history_rows(win)[0]) == BLOCKS_COLUMNS


# --- CX-4: a new run, and no flow left --------------------------------------------------------------------------------

@pytest.mark.invariant("CX-4")
@pytest.mark.parametrize("started", ["here", "elsewhere"])
def test_a_new_run_takes_the_output_of_the_run_before_out_of_the_preview(win, qtbot, tmp_path, started):
    """Data preview shows what `job` gave. A new run starts, here or in a terminal: while `job` waits for the block
    before it, and while it runs, the preview shows nothing of the run before; when it ends, its new output."""
    waits = ("import os, time\nprint('{0} begins')\nwhile not os.path.exists('{0}.txt'):\n    time.sleep(0.05)\n"
             "output = open('says.txt').read()")
    flow = write_blocks(tmp_path / "again.yaml", placed({
        "manual": MANUAL, "one": {"type": "logic.python", "config": {"inputs": [], "code": waits.format("one")}},
        "job": {"type": "logic.python", "config": {"inputs": [], "code": waits.format("job")}}}),
        ["manual.start -> one.after", "one.done -> job.after"])
    gates = [tmp_path / "one.txt", tmp_path / "job.txt"]
    for gate in gates:
        gate.write_text("")
    (tmp_path / "says.txt").write_text("the first output")
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    select(win, qtbot, tab, "job")
    assert preview_data(win) == "the first output"
    for gate in gates:
        gate.unlink()
    (tmp_path / "says.txt").write_text("the second output")

    def begun(block: str) -> bool:  # (in the run history: the canvas may not follow the run)
        return eventually(qtbot, lambda: len(written(win, f"{block} begins")) == 2, timeout=30_000)

    def goes_on():
        assert begun("one")
        gone = [eventually(qtbot, lambda: "the first output" not in preview_data(win), timeout=6_000)]
        gates[0].write_text("")
        assert begun("job")
        qtbot.wait(3_000)  # (the editor looks at the history every 2 seconds)
        gone.append("the first output" not in preview_data(win))
        gates[1].write_text("")
        assert eventually(qtbot, lambda: preview_data(win) == "the second output", timeout=30_000), preview_data(win)
        assert gone == [True, True], "while job waits for the block before it, and while it runs"

    if started == "here":
        win.run_action.trigger()
        try:
            goes_on()
        finally:
            for gate in gates:
                gate.write_text("")
            wait_runs(qtbot, tab, 2)
    else:
        with going(win, flow, gates=("one", "job")):
            goes_on()


def says_what_the_file_says(path: Path) -> Path:
    """manual -> first -> job -> last: `first` and `last` wait for their files; `job` gives the text in says.txt."""
    return write_blocks(path, placed({
        "manual": MANUAL, "first": speaks_twice("first"),
        "job": {"type": "logic.python", "config": {"inputs": [], "code": "output = open('says.txt').read()"}},
        "last": speaks_twice("last")}),
        ["manual.start -> first.after", "first.done -> job.after", "job.done -> last.after"])


def ran_with(win, qtbot, tab, *texts: str) -> list[int]:
    """The flow of says_what_the_file_says ran once for each text, and its next run will wait; the runs' numbers."""
    folder, runs = tab.doc.path.parent, []
    for gate in ("first", "last"):
        open_gate(tab.doc.path, gate)
    for text in texts:
        (folder / "says.txt").write_text(text)
        runs.append(run_now(win, qtbot, tab))
    for gate in ("first", "last"):
        (folder / f"{gate}.txt").unlink()
    return runs


@pytest.mark.invariant("CX-4")
def test_back_from_an_older_run_the_preview_shows_what_the_canvas_does_while_a_run_goes_elsewhere(win, qtbot, tmp_path):
    """The flow ran twice. You open the first run from Run history and look at what `job` gave in it, while a terminal
    runs the flow a third time. You double-click the second, the newest that has ended, so that the canvas follows the
    latest again, and `job` still waits in the third: neither the canvas nor the preview shows what the second gave.
    Then comes what `job` gives in the third, as soon as it has, and it stays while the run goes on."""
    flow = says_what_the_file_says(tmp_path / "back.yaml")
    tab = win.open_flow(flow)
    first, second = ran_with(win, qtbot, tab, "run 1 gave", "run 2 gave")
    double_click(win, first)
    select(win, qtbot, tab, "job")
    assert preview_data(win) == "run 1 gave"
    (tmp_path / "says.txt").write_text("run 3 gave")

    with going(win, flow, gates=("first", "last")):
        assert eventually(qtbot, lambda: len(written(win, "first begins")) == 3, timeout=30_000)
        qtbot.wait(TWO_LOOKS)
        assert preview_data(win) == "run 1 gave"  # (the run you opened stays)
        double_click(win, second)
        assert tab.scene.selected_block_ids() == ["job"]
        assert (tab.scene.nodes["job"].status, preview_data(win)) == (None, "")
        open_gate(flow, "first")
        assert eventually(qtbot, lambda: preview_data(win) == "run 3 gave", timeout=30_000), preview_data(win)
        qtbot.wait(TWO_LOOKS)
        assert preview_data(win) == "run 3 gave" and tab.scene.nodes["last"].status == "running"


@pytest.mark.invariant("CX-4")
def test_what_a_run_of_elsewhere_gave_before_the_editor_saw_it_begin_stays_in_the_preview(win, qtbot, tmp_path):
    """Data preview shows what `job` gave. A terminal runs the flow, and `job` has already given its output when the
    editor first sees that run: the new output is in the preview, and stays while the run goes on."""
    flow = says_what_the_file_says(tmp_path / "quick.yaml")
    tab = win.open_flow(flow)
    ran_with(win, qtbot, tab, "run 1 gave")
    select(win, qtbot, tab, "job")
    assert preview_data(win) == "run 1 gave"
    (tmp_path / "says.txt").write_text("run 2 gave")
    open_gate(flow, "first")

    with going(win, flow, gates=("last",)):
        wait_without_the_editor(lambda: len(written(win, "last begins")) == 2)
        assert eventually(qtbot, lambda: preview_data(win) == "run 2 gave", timeout=6_000), preview_data(win)
        qtbot.wait(TWO_LOOKS)
        assert preview_data(win) == "run 2 gave" and tab.scene.nodes["last"].status == "running"


@pytest.mark.invariant("CX-4")
def test_a_new_run_empties_the_preview_of_a_block_that_takes_no_part_in_it_too(win, qtbot, tmp_path):
    """Two start blocks, each with a block of its own. Data preview shows what `first` gave, and you run the other
    line: from then on the preview shows nothing of the run before, also when the new run has ended. Select `second`,
    then `first`: each shows its own latest output."""
    flow = write_blocks(tmp_path / "two_lines.yaml", placed({
        "north": MANUAL, "first": gives("first gave"), "south": MANUAL, "second": gives("second gave")}),
        ["north.start -> first.after", "south.start -> second.after"])
    tab = win.open_flow(flow)
    start_from(win, tab, "north")
    wait_runs(qtbot, tab, 1)
    select(win, qtbot, tab, "first")
    assert preview_data(win) == "first gave"
    start_from(win, tab, "south")
    assert eventually(qtbot, lambda: nothing_in_the_preview(win) == "", timeout=6_000), nothing_in_the_preview(win)
    wait_runs(qtbot, tab, 2)
    assert tab.scene.selected_block_ids() == ["first"] and nothing_in_the_preview(win) == ""

    for block in ("second", "first"):
        select(win, qtbot, tab, block)
        assert preview_data(win) == f"{block} gave"


@pytest.mark.invariant("CX-4")
def test_when_the_last_flow_is_closed_every_panel_is_empty(win, qtbot, tmp_path, monkeypatch):
    """Two flows with a parameter and a description have run. You close one: the panels show the other. You close that
    one: nothing in the window tells of either any more, and Run history lists no run."""
    monkeypatch.setattr(RunDialog, "exec", lambda dialog: True)  # (Run, with the value written)
    tabs = []
    for name in ("north", "south"):
        flow = marked(tmp_path / f"{name}.yaml")
        flow.write_text(f"description: the {name} sales\nparams:\n  {name}_month: {{type: text, value: {name}ern}}\n"
                        + flow.read_text())
        tabs.append(win.open_flow(flow))
        start_from(win, tabs[-1], "start")
        wait_runs(qtbot, tabs[-1], 1)
    select(win, qtbot, tabs[1], "load")

    def telling_of(word: str) -> set[str]:
        return {place for place, widget in places(win).items() if widget is not None and place not in NOT_READ
                and not place.startswith("the canvas") and word in texts(widget)}

    assert telling_of("south") >= {"Log", "Data preview", "Parameters", "Flow"} and runs_shown(win) == []
    win.close_tab(tabs[1])
    QApplication.processEvents()
    assert telling_of("south") == set() and "Log" in telling_of("north")
    win.close_tab(tabs[0])
    QApplication.processEvents()

    assert win.tabs.count() == 0
    assert (telling_of("north"), telling_of("south"), history_rows(win), messages(win)) == (set(), set(), [], [])
    assert nothing_in_the_preview(win) == ""
