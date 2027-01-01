"""Run history's rows that are higher than the table, and Data preview of a block with a long name, in small windows
(docs/promises/run-values.yaml, RH-1 and RH-3). A block's run has a line for each of its outputs, so its row can be
higher than Run history has room for: you read it to its end with the wheel, the scroll bar and the keys, and it stays
where you read as runs come in and as you click it; the find bar goes to the line it found. A long name is cut with
"…": it does not keep the window wide.

Through real runs in the real editor window (the `win` fixture), with mouse, wheel and key events."""

import math
import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFontMetricsF, QHelpEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractSlider, QApplication, QStyle, QStyleOptionSlider, QToolTip  # noqa: E402

from tests.test_code_editor import drawn_texts  # noqa: E402
from tests.test_data_preview_html import PAGE, SOURCE, buttons, press, shows, template  # noqa: E402
from tests.test_find_bar import focus, open_find  # noqa: E402
from tests.test_history_selection import selected  # noqa: E402
from tests.test_lines import run_elsewhere  # noqa: E402
from tests.test_log_in_context import run_now  # noqa: E402
from tests.test_panels_in_context import runs_listed  # noqa: E402
from tests.test_paths_editor_running import eventually  # noqa: E402
from tests.test_long_output_rest import press_show_all  # noqa: E402
from tests.test_run_history_values import BACK, click_run, flow_of, look_at, previewed_run, python  # noqa: E402
from tests.test_typed_values_editor import settle  # noqa: E402
from tests.test_zoom import wheel  # noqa: E402

LAPTOP, SMALLEST, LARGE = (1093, 614), (1, 1), (1440, 900)  # (a screen of 1366 x 768 at 125 %; as small as it goes)
SMALL = pytest.mark.parametrize("size", [LAPTOP, SMALLEST], ids=["a laptop's screen", "the smallest window"])

# --- a row higher than the table --------------------------------------------------------------------------------------


def high_rows(win, qtbot, folder, size, outputs: int = 10, runs: int = 3):
    """Run history of a block with so many outputs (more, where the table is as high as their lines), run so many times,
    in a window of that size: its table, the runs as listed, the latest first, and how many outputs it has."""
    win.resize(*size)
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    settle()
    table = win.history_panel.table
    outputs = max(outputs, table.viewport().height() // table.fontMetrics().height() + 3)
    code = "\n".join(f"value_{n:02} = 'text {n:02}'" for n in range(1, outputs + 1))
    tab = win.open_flow(flow_of(folder / "values.yaml", {
        "gives": python(code, gives=[f"value_{n:02}" for n in range(1, outputs + 1)])},
        ["manual.start -> gives.after"]))
    ran = [run_now(win, qtbot, tab) for _ in range(runs)]
    look_at(win, qtbot, tab, "gives", ran[-1])
    settle()
    assert runs_listed(win) == ran[::-1]
    assert table.rowHeight(0) > table.viewport().height(), "the row is not higher than the table: nothing to try"
    return table, ran[::-1], outputs


def lines_seen(win, run: int) -> list[str]:
    """The lines of the run's row that are painted whole in the table now, top to bottom."""
    table, row = win.history_panel.table, runs_listed(win).index(run)
    top, metrics = table.rowViewportPosition(row), QFontMetricsF(table.font())
    bottom = min(top + table.rowHeight(row), table.viewport().height())
    return [text for y, text in sorted((y, text) for _, y, text in drawn_texts(table.viewport()))
            if y - metrics.ascent() > max(top, 0) - 1 and y + metrics.descent() < bottom + 1]


def outputs_seen(win, run: int) -> list[int]:
    """The numbers of the run's outputs whose line is seen whole now."""
    return [int(found[1]) for line in lines_seen(win, run) if (found := re.match(r"value_(\d+): text", line))]


def click_arrow(table, down: bool):
    """Click an arrow of the list's scroll bar (in a style without them, what a click there would do)."""
    bar, option = table.verticalScrollBar(), QStyleOptionSlider()
    bar.initStyleOption(option)
    arrow = bar.style().subControlRect(QStyle.CC_ScrollBar, option, QStyle.SC_ScrollBarAddLine if down else
                                       QStyle.SC_ScrollBarSubLine, bar)
    if arrow.isEmpty():
        bar.triggerAction(QAbstractSlider.SliderSingleStepAdd if down else QAbstractSlider.SliderSingleStepSub)
    else:
        QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, arrow.center())


def click_in(win, run: int, x: int = 30):
    """Click the run's row in the middle of what is seen of it."""
    table, row = win.history_panel.table, runs_listed(win).index(run)
    top = max(table.rowViewportPosition(row), 0)
    bottom = min(table.rowViewportPosition(row) + table.rowHeight(row), table.viewport().height())
    assert top < bottom, f"nothing of the row of run {run} is in view"
    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, (top + bottom) // 2))
    settle()


STEPS = {"the wheel": lambda table, down: wheel(table, up=not down, at=QPoint(30, 30)),
         "the scroll bar": click_arrow,
         "Page Down and Page Up": lambda table, down: QTest.keyClick(table, Qt.Key_PageDown if down else Qt.Key_PageUp),
         "Down and Up": lambda table, down: QTest.keyClick(table, Qt.Key_Down if down else Qt.Key_Up)}


@pytest.mark.invariant("RH-1")
@pytest.mark.parametrize("size, outputs", [(LAPTOP, 10), (SMALLEST, 10), (LARGE, 30)],
                         ids=["a laptop's screen", "the smallest window", "30 outputs in a large window"])
@pytest.mark.parametrize("with_", STEPS)
def test_a_row_higher_than_the_table_is_read_to_its_end(win, qtbot, tmp_path, size, outputs, with_):
    """A block gives more values than Run history has room for under each other. Go down the list with the wheel, the
    scroll bar's arrow, Page Down or Down, and up again: each line of each run is seen whole at some step. With the keys
    the run you read stays the selected one until you are through with it, then the next one is."""
    table, runs, outputs = high_rows(win, qtbot, tmp_path, size, outputs)
    focus(win, qtbot, table)
    click_in(win, runs[0])
    keys, every = "Down" in with_, list(range(1, outputs + 1))

    for down, order in ((True, runs), (False, runs[::-1])):
        seen, chosen = {run: set() for run in runs}, []
        for _ in range(200):
            for run in runs:
                now = outputs_seen(win, run)
                seen[run].update(now if not keys or selected(win) == [str(run)] else ())
            chosen += [run for run in selected(win) if run not in chosen[-1:]]
            before = (table.verticalScrollBar().value(), selected(win))
            STEPS[with_](table, down)
            settle()
            if (table.verticalScrollBar().value(), selected(win)) == before:
                break
        assert {run: sorted(lines) for run, lines in seen.items()} == {run: every for run in runs}, (with_, down)
        assert chosen == ([str(run) for run in order] if keys else [str(runs[0])]), (with_, down)


@pytest.mark.invariant("RH-1")
@pytest.mark.invariant("RH-3")
@SMALL
def test_what_you_read_of_a_high_row_stays_as_you_click_it_and_as_runs_come_in(win, qtbot, tmp_path, size):
    """Scroll until the third line of the second run's row is the first you see, until its last line is the last you
    see, and until that is the first, and click the row there: the list stays where it is, and Data preview has that
    run. Right and Left go to its other cells and leave what you read in view. Runs that come in meanwhile leave you
    there too, with that run selected; so does one that comes while you read the latest run's row."""
    table, runs, outputs = high_rows(win, qtbot, tmp_path, size)
    focus(win, qtbot, table)
    flow = tmp_path / "values.yaml"

    def place(run: int) -> int:
        return table.rowViewportPosition(runs_listed(win).index(run))

    line, height = math.ceil(QFontMetricsF(table.font()).height()), table.rowHeight(0)
    first = (height - outputs * line) // 2  # (the lines are in the middle of their row)
    third, end, last = -first - 2 * line, table.viewport().height() - height, -first - (outputs - 1) * line
    for run, was in ((runs[1], third), (runs[1], end), (runs[1], last), (runs[0], third)):
        table.verticalScrollBar().setValue(table.verticalScrollBar().value() + place(run) - was)
        settle()
        reading = outputs_seen(win, run)
        assert reading and place(run) == was, (reading, place(run), was)

        click_in(win, run)
        assert (place(run), selected(win)) == (was, [str(run)])
        assert previewed_run(win) == run
        for key in (Qt.Key_Right, Qt.Key_Left):
            QTest.keyClick(table, key)
            settle()
            assert set(reading) <= set(outputs_seen(win, run)), (reading, outputs_seen(win, run))
        was = place(run)
        new = run_elsewhere(win, flow)
        assert eventually(qtbot, lambda: runs_listed(win)[0] == new, timeout=10_000), runs_listed(win)
        settle()
        assert (place(run), selected(win)) == (was, [str(run)]), f"run {new} came"


@pytest.mark.invariant("RH-1")
@SMALL
def test_the_find_bar_goes_to_the_line_it_found_in_a_high_row(win, qtbot, tmp_path, size):
    """Ctrl+F in Run history for the text of the last output but one of each run's row, then of the first, then for its
    status, one line in the middle of the row: each time you press Enter or Shift+Enter, the line found is seen whole,
    and its run is the one selected."""
    table, runs, outputs = high_rows(win, qtbot, tmp_path, size)
    bar = open_find(win, qtbot, table)
    for text in (f"text {outputs - 1:02}", "text 01", "success"):
        bar.type(text)
        before = 0
        for at in (0, 1, 2, 1):
            if at != before:
                bar.key(Qt.Key_Return, Qt.NoModifier if at > before else Qt.ShiftModifier)
            before = at
            assert bar.count() == f"{at + 1}/3"
            lines = lines_seen(win, runs[at])
            assert any(text in line for line in lines), (text, runs[at], lines)
            assert selected(win) == [str(runs[at])]


# --- a block with a long name -----------------------------------------------------------------------------------------

ORDINARY = "customer_orders"
ROUNDING = 2  # px: letters are parts of a pixel wide
LONG = pytest.mark.parametrize("letters", [70, 120])


def long_name(letters: int) -> str:
    return (ORDINARY + "_of_every_region_and_quarter" * 5)[:letters]


def painted(widget) -> str:
    """The words of `widget` as they are on screen now, all on one line in it, without the spaces between them."""
    drawn, metrics = sorted(drawn_texts(widget)), QFontMetricsF(widget.font())
    lines = {y for _, y, text in drawn if text.strip()}
    assert max(lines) - min(lines) < 2, f"on more than one line: {drawn}"
    assert min(lines) - metrics.ascent() > -2 and max(lines) + metrics.descent() < widget.height() + 2, drawn
    return re.sub(r"\s", "", "".join(text for _, _, text in drawn))


def cut_name(words: str, name: str) -> str | None:
    """`words` with the name whole again where they have only its first letters, 10 or more, and then "…"; None: they
    do not."""
    found = re.search(r"(customer\w\w+)…", words)
    return words.replace(found[0], name) if found and name.startswith(found[1]) else None


def tip(qtbot, widget) -> str:
    """The tooltip with the mouse over the middle of `widget`; "": none."""
    QToolTip.hideText()
    qtbot.waitUntil(lambda: not QToolTip.isVisible(), timeout=5_000)  # (the one before)
    at = widget.rect().center()
    QApplication.sendEvent(widget, QHelpEvent(QEvent.ToolTip, at, widget.mapToGlobal(at)))
    return QToolTip.text() if QToolTip.isVisible() else ""


def smallest_width(win, *panels) -> dict[str, int]:
    """How narrow the window can be made with each of these panels in front, once each was."""
    widths = {}
    for panel in panels * 2:
        win.bottom_tabs.setCurrentWidget(panel)
        settle()
        win.resize(*SMALLEST)
        settle()
        widths[type(panel).__name__] = win.width()
    return widths


def whole(win, *names):
    """Each of these buttons of Data preview is on screen, all of it."""
    for name in names:
        button = buttons(win)[name]
        place = button.rect().translated(button.mapTo(win.preview, QPoint(0, 0)))
        assert win.preview.rect().contains(place) and button.width() >= button.sizeHint().width(), (name, place)


@pytest.mark.invariant("RH-3")
@pytest.mark.invariant("RH-1")
@LONG
@pytest.mark.parametrize("kind", ["tables", "a page"])
def test_a_long_block_name_does_not_keep_the_window_wide(win, qtbot, tmp_path, letters, kind):
    """Click an earlier run of a block whose name has 70 or 120 letters, one that gives two tables and one that gives a
    page: with Run history, Data preview or the Log in front, the window is made as narrow as with an ordinary name.
    There the name ends in "…", what is after it (the output, its rows) is still there, and the tooltip has it whole;
    Back to the latest and Page | Source are whole and work. In a wide window the name is whole, with no tooltip."""
    name = long_name(letters)
    block = template("<p>Good morning</p>") if kind == "a page" else python(
        "import polars as pl\norders = pl.DataFrame({'n': range(300)})\nlate = orders.head(3)",
        gives=["orders", "late"])
    edges = [f"manual.start -> {block_name}.after" for block_name in (ORDINARY, name)]
    tab = win.open_flow(flow_of(tmp_path / "names.yaml", {ORDINARY: block, name: block}, edges))
    earlier, latest = run_now(win, qtbot, tab), run_now(win, qtbot, tab)
    panels = (win.history_panel, win.preview, win.log)
    widths = {}
    for shown in (ORDINARY, name):
        win.resize(1600, 900)
        look_at(win, qtbot, tab, shown, latest)
        click_run(win, earlier)
        widths[shown] = smallest_width(win, *panels)
    assert all(width <= widths[ORDINARY][panel] + ROUNDING for panel, width in widths[name].items()), widths

    lines = {win.history_panel.showing: f"Showing{name}", win.log.showing: f"Showing{name}",
             win.preview.label: f"{name}.html:" if kind == "a page" else
             f"{name}.orders:300rows×1columns(showingfirst200)"}
    for panel, (line, words) in zip((win.history_panel, win.log, win.preview), lines.items()):
        win.bottom_tabs.setCurrentWidget(panel)
        settle()
        if panel is win.log and painted(line) == words:  # (beside it in the Log there is room for 70 letters)
            assert letters == 70 and not tip(qtbot, line)
        else:
            assert (cut_name(painted(line), name), tip(qtbot, line)) == (words, name), painted(line)
    whole(win, BACK, *((PAGE, SOURCE) if kind == "a page" else ()))
    assert previewed_run(win) == earlier
    if kind == "a page":
        press(win, SOURCE)
        assert shows(win) == SOURCE
    press(win, BACK)
    assert previewed_run(win) is None

    win.resize(4000, 900)
    for panel, (line, words) in zip((win.history_panel, win.log, win.preview), lines.items()):
        win.bottom_tabs.setCurrentWidget(panel)
        settle()
        assert (painted(line), tip(qtbot, line)) == (words, "")


@pytest.mark.invariant("RH-3")
def test_the_log_message_of_a_block_with_a_long_name_does_not_keep_the_window_wide(win, qtbot, tmp_path):
    """Press "show all" under a long message in the Log: Data preview has it whole, named by its block. Of a block whose
    name has 120 letters too the window is made as narrow as before, the name cut with "…" and whole in the tooltip."""
    name = long_name(120)
    tab = win.open_flow(flow_of(tmp_path / "says.yaml", {name: python("print('line\\n' * 300)")},
                                [f"manual.start -> {name}.after"]))
    run_now(win, qtbot, tab)
    before = smallest_width(win, win.log)
    press_show_all(win)
    settle()
    assert win.bottom_tabs.currentWidget() is win.preview
    assert smallest_width(win, win.preview)["PreviewPanel"] <= before["LogPanel"] + ROUNDING
    said = painted(win.preview.label)
    assert re.fullmatch(rf"Logmessageof{name},\d\d:\d\d:\d\d:30\dlines", cut_name(said, name) or ""), said
    assert tip(qtbot, win.preview.label) == name
