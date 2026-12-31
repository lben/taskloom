"""Run history and Flow settings as they are on screen, where the tests of the promises read them only in part: each
column of a run's row word for word (how long it took, who started it, its parameters), the status icon, the width of
each column, Show all, the keyboard after the list was refilled; the settings of the flow in front, and nothing once
the last flow is closed.
Through the real editor (the `win` fixture), runs from a terminal, and runs written to the run history as a run writes
them."""

import datetime as dt

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication  # noqa: E402

from taskloom.editor.panels import status_icon  # noqa: E402
from tests.test_history_selection import click_run, show_history  # noqa: E402
from tests.test_lines import run_elsewhere  # noqa: E402
from tests.test_log_in_context import one_job, recorded, run_now, under  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually, printing, write_blocks  # noqa: E402


def row_of(win, run_id: int) -> dict[str, str]:
    """Run history's row of the run: {column: text}."""
    table = win.history_panel.table
    names = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
    (row,) = [r for r in range(table.rowCount()) if table.item(r, 0).text() == str(run_id)]
    return {name: table.item(row, c).text() for c, name in enumerate(names)}


def took(win, flow, seconds: float, status="success") -> int:
    """A run of `flow` that took `seconds`; its number."""
    began = dt.datetime(2026, 11, 20, 9, 0)
    return recorded(win, flow, [(began.isoformat(timespec="milliseconds"), "begins"),
                                ((began + dt.timedelta(seconds=seconds)).isoformat(timespec="milliseconds"), "ends")],
                    status)


def picture(icon) -> bytes:
    image = icon.pixmap(14, 14).toImage()
    return bytes(image.constBits()) if not image.isNull() else b""


def columns_fit(win):
    """Each column but the last is as wide as its widest text (its name's included); the last reaches the right
    edge of the list."""
    table, header = win.history_panel.table, win.history_panel.table.horizontalHeader()
    last = table.columnCount() - 1
    for column in range(last):
        name = table.horizontalHeaderItem(column).text()
        assert table.columnWidth(column) == max(table.sizeHintForColumn(column), header.sectionSizeHint(column)), name
    assert header.sectionViewportPosition(last) + table.columnWidth(last) == table.viewport().width()


@pytest.mark.invariant("CX-2")
def test_run_historys_rows_say_how_long_who_and_with_what_and_its_columns_fit_their_text(win, qtbot, tmp_path):
    """A flow without a start block, with two parameters. Runs that took 119.5 s, 120 s (failed) and 3,630 s: Run
    history says "119.5 s", "2 min 0 s" and "60 min 30 s". A terminal runs it with month=2026-11 region=north: its
    row says no one in Started by (no start block started it) and "month=2026-11 region=north" in Parameters. Only
    the Status column has an icon, the run's: a green dot, a red cross. Each column but the last is as wide as its
    text, the last takes the rest; so too with the block selected, whose runs Run history then lists, with Show all
    to list the flow's again."""
    win.resize(1400, 900)
    flow = write_blocks(tmp_path / "durations.yaml", {"job": printing("job done")}, [])
    flow.write_text("params:\n  month: {type: text, value: '2026-10'}\n  region: {type: text, value: south}\n"
                    + flow.read_text(encoding="utf-8"), encoding="utf-8")
    short, two, hour = took(win, flow, 119.5), took(win, flow, 120, "failed"), took(win, flow, 3630)
    cli = run_elsewhere(win, flow, "--param", "month=2026-11", "--param", "region=north")
    tab = win.open_flow(flow)
    show_history(win)

    assert [row_of(win, run)["Duration"] for run in (short, two, hour)] == ["119.5 s", "2 min 0 s", "60 min 30 s"]
    assert {k: row_of(win, cli)[k] for k in ("Started by", "Status", "Parameters")} == {
        "Started by": "", "Status": "success", "Parameters": "month=2026-11 region=north"}
    table = win.history_panel.table
    for row in range(table.rowCount()):
        status = table.item(row, 3).text()
        assert picture(table.item(row, 3).icon()) == picture(status_icon(status)), status
        assert [c for c in range(table.columnCount()) if not table.item(row, c).icon().isNull()] == [3]
    columns_fit(win)
    assert not [b for b in win.history_panel.findChildren(QAbstractButton) if b.text() == "Show all" and b.isVisible()]

    under(win, qtbot, tab, "job")
    show_history(win)
    assert [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())] == [
        "Run", "Started", "Started by", "Status", "Duration", "Tries", "Inputs", "Outputs", "Error"]
    assert table.rowCount() == 1
    columns_fit(win)
    assert [b for b in win.history_panel.findChildren(QAbstractButton) if b.text() == "Show all" and b.isVisible()]


@pytest.mark.invariant("CX-2")
def test_after_a_new_run_comes_the_arrow_keys_move_through_run_history_and_the_list_follows(win, qtbot, tmp_path):
    """More runs than Run history shows at once; you select the newest. A new run comes (the list is refilled, your
    run stays selected). You press the down arrow until the selected run is below the rows in view: the list
    scrolls with it, the selected row always in view."""
    flow = one_job(tmp_path / "many.yaml")
    for _ in range(40):
        took(win, flow, 1)
    win.open_flow(flow)
    show_history(win)
    table = win.history_panel.table
    first = int(table.item(0, 0).text())
    click_run(win, first)
    newer = took(win, flow, 1)
    assert eventually(qtbot, lambda: table.item(0, 0).text() == str(newer), timeout=10_000)
    assert table.item(table.currentRow(), 0).text() == str(first)

    in_view = table.viewport().height() // table.rowHeight(0)
    for _ in range(in_view + 5):
        QTest.keyClick(table, Qt.Key_Down)
        QApplication.processEvents()
        place = table.rowViewportPosition(table.currentRow())
        assert 0 <= place and place + table.rowHeight(0) <= table.viewport().height(), (
            f"row {table.currentRow()} is out of view")


def settings(win) -> dict:
    """What Flow settings shows: each field's text, the calendars it offers."""
    panel = win.flow_settings
    return {"name": panel.name.text(), "description": panel.description.text(),
            "calendar": panel.calendar.currentText(),
            "time zone": panel.timezone.text(), "overlap": panel.overlap.currentText(),
            "calendars": [panel.calendar.itemText(i) for i in range(panel.calendar.count())]}


@pytest.mark.invariant("CX-2")
def test_a_row_of_a_blocks_runs_is_as_high_as_all_the_values_it_lists(win, qtbot, tmp_path):
    """`work` gives five values, each a line under Outputs in its row of Run history. With work selected, its run's row
    is as high as those five lines: none is cut off."""
    names = ["north", "south", "east", "west", "total"]
    flow = write_blocks(tmp_path / "five.yaml", {"manual": MANUAL, "work": {"type": "logic.python", "config": {
        "inputs": [], "outputs": names, "code": f"{' = '.join(names)} = 1"}}}, ["manual.start -> work.after"])
    tab = win.open_flow(flow)
    run_id = run_now(win, qtbot, tab)
    show_history(win)
    under(win, qtbot, tab, "work")

    table = win.history_panel.table
    assert row_of(win, run_id)["Outputs"].splitlines() == [f"{name}: 1" for name in names]
    assert table.rowHeight(0) >= len(names) * table.fontMetrics().height()


@pytest.mark.invariant("CX-3")
@pytest.mark.invariant("CX-4")
def test_flow_settings_show_the_flow_in_front_and_nothing_once_the_last_flow_is_closed(win, tmp_path):
    """Your own calendar `plant` is in the calendars folder. One flow has a name, a description, the calendar plant,
    the time zone Europe/Madrid, and queues a scheduled run that starts while the last one goes; another has none of
    them. In front, each shows its own; the calendars offered are none, plant, US, GB and NYSE. The last flow closed,
    every field is empty and an overlapping run is skipped (the default)."""
    win.home.calendars_dir.mkdir(parents=True, exist_ok=True)
    (win.home.calendars_dir / "plant.yaml").write_text("add: [2001-01-01]\n")
    named = one_job(tmp_path / "named.yaml")
    named.write_text("name: Daily sales\ndescription: Totals of the day before\ncalendar: plant\n"
                     "timezone: Europe/Madrid\noverlap: queue\n" + named.read_text(encoding="utf-8"), encoding="utf-8")
    plain = one_job(tmp_path / "plain.yaml")
    calendars = ["", "plant", "US", "GB", "NYSE"]
    nothing = {"name": "", "description": "", "calendar": "", "time zone": "", "overlap": "skip the new run",
               "calendars": calendars}

    first = win.open_flow(named)
    assert settings(win) == {"name": "Daily sales", "description": "Totals of the day before", "calendar": "plant",
                             "time zone": "Europe/Madrid", "overlap": "run it after the current one",
                             "calendars": calendars}
    second = win.open_flow(plain)
    assert settings(win) == nothing
    for tab in (first, second):
        win.tabs.tabCloseRequested.emit(win.tabs.indexOf(tab))  # (its close button)
    assert win.tabs.count() == 0
    assert settings(win) == nothing
