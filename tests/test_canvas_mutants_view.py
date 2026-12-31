"""The canvas's view, the box for a typed value and the icons beside the zoom, in the cases that the tests of the
promises (tests/test_canvas_hand_and_view.py, tests/test_value_box_stays.py) leave out: a flow with nothing in it and
one that is high rather than wide, the ends of what editor.ini may hold, a mouse that trembles, a button that comes up
late. Through the real editor window, with mouse and key events, and in the pixels painted."""

import json

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QSettings, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QCursor, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.editor.canvas import ICONS  # noqa: E402
from tests.test_canvas_hand_and_view import (assert_view, assert_whole_flow, hand_button, large_flow,  # noqa: E402
                                             look_at, near, nightly, one_block, open_wide, started_again, tab_of,
                                             view_of)
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_shapes import box  # noqa: E402
from tests.test_typed_values_editor import (SET, at, fill_in, hole_point, open_box, python, settle,  # noqa: E402
                                            the_box, zoom)
from tests.test_value_box_stays import click_spot, open_flow, typed_text, typing  # noqa: E402
from tests.test_zoom import assert_shows, wheel  # noqa: E402
from tests.test_zoom_panes import closed  # noqa: E402


# --- how a flow opens -------------------------------------------------------------------------------------------------

@pytest.mark.invariant("PN-2")
def test_an_empty_flow_opens_at_100_percent_with_room_right_and_down_of_the_corner(win, tmp_path):
    """A flow with nothing in it: its canvas shows at 100 %, with the spot 400 px right and 200 px down of where a flow
    begins in its middle, to the pixel."""
    tab = open_wide(win, flow_file(tmp_path / "empty.yaml", {}, []))
    percent, middle = view_of(tab)
    assert percent == 100 and tab.view.zoom_bar.percent.text() == "100%"
    assert abs(middle.x() - 400) < 1 and abs(middle.y() - 200) < 1, middle


@pytest.mark.invariant("PN-2")
def test_a_flow_higher_than_the_canvas_opens_showing_all_of_it(win, tmp_path):
    """Three blocks far below each other, more than the canvas is high: opened for the first time, all show."""
    tab = open_wide(win, flow_file(tmp_path / "high.yaml", {
        f"step_{i}": {**python([], "output = 1"), **at(100, 900 * i)} for i in range(3)}))
    assert view_of(tab)[0] < 60
    assert_whole_flow(tab, "the flow")


@pytest.mark.invariant("PN-2")
def test_a_flow_opens_with_what_is_in_it_in_the_middle(win, tmp_path):
    """A flow with only a Box on the canvas, away from where a flow begins: opened for the first time, the Box's middle
    is in the middle of the canvas, to 2 px."""
    tab = open_wide(win, flow_file(tmp_path / "box.yaml", {}, [], notes={"note_1": box(1500, 1000, 240, 160)}))
    percent, middle = view_of(tab)
    assert percent == 100
    assert abs(middle.x() - 1620) <= 2 and abs(middle.y() - 1080) <= 2, middle


# --- the zoom and the place that editor.ini keeps ---------------------------------------------------------------------

def rewrite_views(home, change):
    """Taskloom is closed: change what the line `views` of editor.ini holds, the zoom and place of each flow."""
    settings = QSettings(str(home.root / "editor.ini"), QSettings.IniFormat)
    views = json.loads(settings.value("views"))
    settings.setValue("views", json.dumps(change(views)))
    settings.sync()


@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("percent, kept", [(300, True), (302, False), (1, True), (0, False)])
def test_the_largest_and_the_smallest_zoom_that_a_flow_opens_with_again(win, qtbot, tmp_path, percent, kept):
    """Leave a flow and quit. With its zoom in editor.ini at 300 %, the largest there is, or at 1 %, it opens at that
    zoom; with one beyond them, it opens showing all of it."""
    flow = nightly(tmp_path)
    look_at(open_wide(win, flow), 170, QPointF(610, 90))
    closed(win)
    rewrite_views(win.home, lambda views: {path: [percent, *place] for path, (_, *place) in views.items()})

    again = started_again(qtbot, win.home.root)
    try:
        tab = tab_of(again, flow)
        if kept:
            assert abs(view_of(tab)[0] - percent) < 0.01 and tab.view.zoom_bar.percent.text() == f"{percent}%"
        else:
            assert_whole_flow(tab, f"the flow with {percent} % in editor.ini")
    finally:
        closed(again)


@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("left_at", [None, 4, 10, 19], ids=["never opened", "left at 4 %", "left at 10 %", "at 19 %"])
def test_from_a_zoom_under_20_percent_the_wheel_zooms_in_a_step_at_a_time(win, tmp_path, left_at):
    """A very large flow, opened showing all of it at 3 %, or at the small zoom and at its right end, where you left it.
    With the mouse on the Loop at that end, turn the wheel down: nothing changes. Turn it up: the first turn zooms in by
    the same step as anywhere, not at once to 20 %, and so does the next; the Loop stays under the mouse, to two
    pixels."""
    flow = large_flow(tmp_path / "large.yaml", 40_000)
    tab = open_wide(win, flow)
    if left_at is not None:
        zoom(tab, left_at)
        tab.view.horizontalScrollBar().setValue(tab.view.horizontalScrollBar().maximum())
        assert win.close_tab(tab)
        tab = open_wide(win, flow)
    percent, middle = view_of(tab)
    assert 1 < percent < 4 if left_at is None else percent == pytest.approx(left_at)
    viewport, at_mouse = tab.view.viewport(), tab.view.mapFromScene(tab.scene.nodes["each"].drawn_rect().center())
    assert viewport.width() * 0.6 < at_mouse.x() < viewport.width(), at_mouse  # (not the middle of the canvas)
    QCursor.setPos(viewport.mapToGlobal(at_mouse))  # (where the system says the mouse is)
    QTest.mouseMove(viewport, at_mouse)
    settle()

    wheel(tab.view, False, at_mouse)
    settle()
    assert_view(tab, (percent, middle), "the flow after a turn down")
    for turn in (1, 2):
        spot = tab.view.mapToScene(at_mouse)
        wheel(tab.view, True, at_mouse)
        settle()
        assert_shows(tab.view, percent * 1.15 ** turn)
        now = tab.view.mapFromScene(spot)
        assert near(now, at_mouse, 2), f"turn {turn}: what was under the mouse is at {now}, not {at_mouse}"


@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("across, kept", [(999_999, True), (1_000_000, False)])
def test_a_place_a_million_px_away_is_none(win, qtbot, tmp_path, across, kept):
    """A flow whose only block is more than a million px from where flows begin. With a place in editor.ini nearer than
    that, it opens there; with one that is a million px away, it opens showing all of it."""
    flow = one_block(tmp_path / "far.yaml", 1_000_100, 100)
    open_wide(win, flow)
    closed(win)
    rewrite_views(win.home, lambda views: {path: [300, across, 100] for path in views})

    again = started_again(qtbot, win.home.root)
    try:
        tab = tab_of(again, flow)
        if kept:
            assert_view(tab, (300, QPointF(across, 100)), "the flow left there")
        else:
            assert_whole_flow(tab, "the flow with a place too far away")
    finally:
        closed(again)


@pytest.mark.invariant("PN-2")
def test_a_flow_closed_again_is_not_the_first_to_be_forgotten(win, qtbot, tmp_path):
    """Taskloom keeps the zoom and place of the 200 flows closed last. Leave a flow, then close 199 others; open the
    first one again, leave it elsewhere and close it, then close one more flow: the first one still opens where you left
    it now (the one closed longest ago gave way)."""
    flow = nightly(tmp_path)
    look_at(open_wide(win, flow), 170, QPointF(610, 90))
    closed(win)
    rewrite_views(win.home, lambda views: views | {str(tmp_path / f"flow_{i}.yaml"): [100, 0, 0] for i in range(199)})

    again = started_again(qtbot, win.home.root)
    try:
        tab = tab_of(again, flow)
        look_at(tab, 140, QPointF(300, 300))
        left = view_of(tab)
        assert again.close_tab(tab) and again.close_tab(open_wide(again, one_block(tmp_path / "other.yaml")))
        assert_view(open_wide(again, flow), left, "the flow closed last but one")
    finally:
        closed(again)


# --- the box for a typed value, and the mouse on the canvas -----------------------------------------------------------

@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("what", ["a click", "a drag"])
def test_a_click_that_trembles_closes_the_box_and_a_drag_does_not(win, qtbot, tmp_path, what):
    """With a hole's box open, press the mouse on the empty canvas, move it a little and let it go: still a click, the
    box closes. Moved as far as a drag needs on this computer: a drag, the box stays, with what you typed."""
    tab = open_flow(win, tmp_path, wide=True)
    zoom(tab, 80)
    typing(qtbot, win, tab)
    canvas, start = tab.view.viewport(), click_spot(tab, "the empty canvas")
    far = QApplication.startDragDistance() - (1 if what == "a click" else 0)
    end = start + QPoint(far - 2, 2)
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(canvas, end)
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, end)
    settle()
    assert typed_text(win) == (None if what == "a click" else "25")


@pytest.mark.invariant("VB-2")
def test_the_box_stays_as_the_button_of_the_double_click_comes_up(win, qtbot, tmp_path):
    """Double-click a hole and keep the button down until its box shows: the box stays as you let it go."""
    tab = open_flow(win, tmp_path)
    canvas, spot = tab.view.viewport(), hole_point(tab, "filter", "threshold")
    QTest.mouseDClick(canvas, Qt.LeftButton, Qt.NoModifier, spot)  # (this leaves the button down)
    fill_in(the_box(qtbot, win, "a double-click"), "int", "25")
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, spot)
    settle()
    assert typed_text(win) == "25"


@pytest.mark.invariant("VB-2")
def test_the_box_stays_as_the_right_button_that_opened_the_menu_comes_up(win, qtbot, tmp_path):
    """Press the right button on a hole and choose Set value… in the menu while it is down: the box opens, and stays
    as you let the button go."""
    tab = open_flow(win, tmp_path)
    canvas, spot = tab.view.viewport(), hole_point(tab, "filter", "threshold")

    def choose():
        popup = QApplication.activePopupWidget()
        (item,) = [a for a in popup.actions() if a.text().replace("&", "") == SET]
        QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(item).center())

    QTest.mousePress(canvas, Qt.RightButton, Qt.NoModifier, spot)
    QTimer.singleShot(0, choose)
    QApplication.sendEvent(canvas, QContextMenuEvent(QContextMenuEvent.Mouse, spot, canvas.mapToGlobal(spot)))
    the_box(qtbot, win, "Set value…")
    QTest.mouseRelease(canvas, Qt.RightButton, Qt.NoModifier, spot)
    settle()
    assert open_box(win) is not None


# --- the icons beside the zoom ----------------------------------------------------------------------------------------

def alpha(image: QImage) -> np.ndarray:
    """How much of each pixel is painted, 0 to 1."""
    image = image.convertToFormat(QImage.Format_ARGB32)
    return (np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.width()) >> 24) / 255


@pytest.mark.invariant("PN-1")
def test_the_magnifier_and_the_hand_beside_the_zoom_are_drawn_as_they_should(win):
    """The magnifier is a circle of 8 px with a handle of 4 px down to the right, the same seen from either side of it,
    its line 1.6 px thick. The hand is the drawing hand-stop, 16 px high and sharp on a screen scaled to 200 %."""
    tab = win.new_flow()
    settle()
    bar = tab.view.zoom_bar
    magnifier = alpha(bar.magnifier.pixmap().toImage())
    assert magnifier.shape == (14, 14)
    assert abs(magnifier - magnifier.T).max() < 0.2, "it leans to one side"
    length = np.pi * 8 + 4 * np.sqrt(2)
    assert abs(magnifier.sum() / length - 1.6) < 0.2, f"its line is {magnifier.sum() / length:.1f} px thick"

    drawing = QImage(32, 32, QImage.Format_ARGB32_Premultiplied)
    drawing.fill(Qt.transparent)
    painter = QPainter(drawing)
    QSvgRenderer(str(ICONS / "hand-stop.svg")).render(painter)
    painter.end()
    hand = alpha(hand_button(tab).icon().pixmap(QSize(16, 16), 2.0).toImage())
    assert hand.shape == (32, 32) and abs(hand - alpha(drawing)).max() < 0.05
