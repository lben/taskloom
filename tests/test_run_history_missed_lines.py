"""Edges of Run history's rows that are higher than the list, and of a block's long name over Run history and Data
preview (docs/promises/run-values.yaml, RH-1 and RH-3): a run just out of view, or with its last pixel in it, as you
press Down or Up; rows exactly as high as the list; a name for which a single pixel is missing, where the cut line
stands, how much of the name it keeps, and how narrow the window gets with it.

Through real runs in the real editor window (the `win` fixture), with mouse and key events."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont, QFontMetricsF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDockWidget  # noqa: E402

from tests.test_code_editor import drawn_texts  # noqa: E402
from tests.test_find_bar import focus  # noqa: E402
from tests.test_history_selection import selected  # noqa: E402
from tests.test_log_in_context import run_now  # noqa: E402
from tests.test_panels_in_context import runs_listed  # noqa: E402
from tests.test_run_history_small_window import (LARGE, LAPTOP, ROUNDING, click_in, cut_name, high_rows,  # noqa: E402
                                                 long_name, outputs_seen, painted, smallest_width, tip)
from tests.test_run_history_values import flow_of, look_at, python  # noqa: E402
from tests.test_typed_values_editor import settle  # noqa: E402

# --- a row higher than the list, or exactly as high -------------------------------------------------------------------


def scroll_to(win, run: int, top: int):
    """Scroll until the run's row begins `top` pixels under the upper edge of the list."""
    table = win.history_panel.table
    row, bar = runs_listed(win).index(run), table.verticalScrollBar()
    bar.setValue(bar.value() + table.rowViewportPosition(row) - top)
    settle()
    assert table.rowViewportPosition(row) == top, "the list does not scroll so far: nothing to try"


@pytest.mark.invariant("RH-1")
@pytest.mark.parametrize("pixels", [0, 1], ids=["just out of view", "its last pixel in view"])
@pytest.mark.parametrize("key", [Qt.Key_Down, Qt.Key_Up], ids=["Down", "Up"])
def test_down_and_up_go_on_in_the_selected_run_only_while_some_of_it_is_in_view(win, qtbot, tmp_path, key, pixels):
    """Click the second of three runs, each with a row higher than the list, and scroll until its row is just below the
    list, or has one pixel in it, and press Down; or just above it, and press Up. With a pixel in view you go on
    reading that run: it stays selected and its lines come in. Out of view, the next run that way is selected, in
    view."""
    table, runs, _ = high_rows(win, qtbot, tmp_path, LAPTOP)
    focus(win, qtbot, table)
    scroll_to(win, runs[1], 0)
    click_in(win, runs[1])
    assert selected(win) == [str(runs[1])]

    down = key == Qt.Key_Down
    scroll_to(win, runs[1], table.viewport().height() - pixels if down else pixels - table.rowHeight(1))
    assert not outputs_seen(win, runs[1]) and selected(win) == [str(runs[1])]
    QTest.keyClick(table, key)
    settle()
    there = runs[1] if pixels else runs[2] if down else runs[0]
    assert selected(win) == [str(there)], f"of the runs {runs}"
    assert outputs_seen(win, there), f"no line of run {there} is in view"


@pytest.mark.invariant("RH-1")
def test_down_goes_to_the_next_run_at_once_where_a_row_is_exactly_as_high_as_the_list(win, qtbot, tmp_path):
    """Take the lower panel out of the window and make it just so high that a run's row fills the list. Scroll until the
    second run, the selected one, begins in the middle of the list and press Down: the row has room, so it is not read
    line by line; the next run is selected and fills the list. Up goes back, and the second run fills it."""
    table, runs, _ = high_rows(win, qtbot, tmp_path, LARGE)
    win.output.setFloating(True)
    settle()
    for _ in range(3):  # (a scroll bar may come or go on the way)
        win.output.resize(win.output.width(), win.output.height() + table.rowHeight(1) - table.viewport().height())
        settle()
    assert table.rowHeight(1) == table.viewport().height(), "the row is not as high as the list: nothing to try"
    focus(win, qtbot, table)
    scroll_to(win, runs[1], 0)
    click_in(win, runs[1])

    scroll_to(win, runs[1], table.viewport().height() // 2)
    for key, run in ((Qt.Key_Down, runs[2]), (Qt.Key_Up, runs[1])):
        QTest.keyClick(table, key)
        settle()
        assert selected(win) == [str(run)], f"of the runs {runs}"
        assert table.rowViewportPosition(runs_listed(win).index(run)) == 0, f"run {run} does not fill the list"


# --- a block with a long name -----------------------------------------------------------------------------------------

@pytest.fixture
def text(request, qapp):
    """The size of all text, in points, as a person sets it for the whole computer; then as it was."""
    before = QApplication.font()
    font = QFont(before)
    font.setPointSizeF(request.param)
    QApplication.setFont(font)
    yield
    QApplication.setFont(before)


def named(win, qtbot, folder, *names, output: str = "orders"):
    """A flow with a block of each name, which gives two outputs, run once; then the last one is clicked, in a window
    wide enough for it, with the panels beside the canvas taken out of it."""
    block = python(f"{output} = late = [1, 2]", gives=[output, "late"])
    tab = win.open_flow(flow_of(folder / "names.yaml", dict.fromkeys(names, block),
                                [f"manual.start -> {name}.after" for name in names]))
    run = run_now(win, qtbot, tab)
    for dock in win.findChildren(QDockWidget):
        if dock is not win.output:
            dock.setFloating(True)
    win.resize(4000, 900)
    look_at(win, qtbot, tab, names[-1], run)
    settle()
    return tab, run


def in_front(win, panel):
    win.bottom_tabs.setCurrentWidget(panel)
    settle()


def width_of(words: str, label, bold: bool = False) -> float:
    font = QFont(label.font())
    font.setBold(bold)
    return QFontMetricsF(font).horizontalAdvance(words)


@pytest.mark.invariant("RH-3")
def test_a_long_name_is_cut_and_whole_in_the_tooltip_from_the_first_pixel_missing(win, qtbot, tmp_path):
    """Make the window narrower, a pixel at a time, with Run history of a block with a long name in front. As long as
    the line over it has room, the name is whole and the mouse over it shows no tooltip; with one pixel too few it ends
    in "…", and the tooltip has it whole."""
    name = long_name(70)
    named(win, qtbot, tmp_path, name)
    in_front(win, win.history_panel)
    line = win.history_panel.showing
    words = f"Showing{name}"
    assert (painted(line), tip(qtbot, line)) == (words, "")

    low, high = smallest_width(win, win.history_panel)["HistoryPanel"], 4000
    while high - low > 1:  # (the narrowest window in which the line has all the width it asks for)
        middle = (low + high) // 2
        win.resize(middle, 900)
        settle()
        low, high = (low, middle) if line.width() >= line.sizeHint().width() else (middle, high)
    win.resize(high, 900)
    settle()
    assert line.width() == line.sizeHint().width()
    assert (painted(line), tip(qtbot, line)) == (words, "")
    win.resize(low, 900)
    settle()
    assert line.width() == line.sizeHint().width() - 1, "more than a pixel is missing: nothing to try"
    assert (cut_name(painted(line), name), tip(qtbot, line)) == (words, name), painted(line)


@pytest.mark.invariant("RH-3")
@pytest.mark.parametrize("text", [7, 19], ids=["small text", "large text"], indirect=True)
def test_a_cut_line_stays_where_it_was_and_keeps_as_much_of_the_name_as_has_room(win, qtbot, tmp_path, text):
    """Make the window as narrow as it goes with Data preview of a block with a long name in front: the line over it
    begins where it did in the wide window and is as high, and it ends within its room, with none left for two letters
    more. So with small text and with large."""
    name = long_name(150)
    named(win, qtbot, tmp_path, name)
    in_front(win, win.preview)
    line = win.preview.label
    (x, y, words), = drawn_texts(line)
    assert words.startswith(f"{name}.orders")

    smallest_width(win, win.preview)
    (cut_x, cut_y, cut), = drawn_texts(line)
    assert cut_name(cut, name) == words, cut
    assert abs(cut_x - x) < 0.5 and abs(cut_y - y) < 0.9, f"the line went from {x, y} to {cut_x, cut_y}"
    room = line.width() - width_of(cut, line)
    assert -ROUNDING < room < width_of("mm", line), f"{room} pixels left of {line.width()} for {cut}"


@pytest.mark.invariant("RH-3")
def test_only_the_name_of_the_block_is_cut_where_its_output_is_called_the_same(win, qtbot, tmp_path):
    """A block with a long name gives an output of the same name. In the narrowest window Data preview names both: the
    block's name ends in "…", and the output's is whole, as there is room for it."""
    name = long_name(60)
    named(win, qtbot, tmp_path, name, output=name)
    in_front(win, win.preview)
    line = win.preview.label
    assert painted(line).startswith(f"{name}.{name}")
    words = painted(line)

    smallest_width(win, win.preview)
    cut, whole = painted(line).split(".", 1)
    assert cut.endswith("…") and f"{cut_name(cut, name)}.{whole}" == words, painted(line)


@pytest.mark.invariant("RH-3")
def test_the_window_gets_narrower_with_a_name_of_12_letters_by_the_dots_it_does_not_need(win, qtbot, tmp_path):
    """Take the panels beside the canvas out of the window and make it as narrow as it goes, with Run history of a block
    whose name has 12 letters, and of one whose long name begins with them. The short name is whole; the long one keeps
    those letters and "…", and the window is wider by these dots and no more."""
    long = long_name(70)
    short = long[:12]
    tab, run = named(win, qtbot, tmp_path, long, short)
    line, widths = win.history_panel.showing, {}
    for name in (short, long):
        look_at(win, qtbot, tab, name, run)
        widths[name] = smallest_width(win, win.history_panel)["HistoryPanel"]
        words = painted(line)
        assert (words if name == short else cut_name(words, name)) == f"Showing{name}", words
    dots = width_of("…", line, bold=True)
    assert abs(widths[long] - widths[short] - dots) <= ROUNDING, (widths, dots)
