"""Moving on the canvas (docs/promises/canvas.yaml, PN-1 to PN-4; docs/promises/zoom.yaml, ZM-3; agreed 2026-12-29): the
hand button with which the left button drags the canvas, the zoom and place each flow opens with, the menu of a Loop
anywhere inside its box, and the Fit button. Through the real editor window, with mouse and key events on the canvas's
viewport; what is measured is where things are on the screen (pixels of the canvas) and what the flow file holds.

What the implementation gives (the approved picture: notes stage-08d-mockup/1-hand-button.png), in the zoom bar:
- the hand button, a button that stays pressed (checkable), left of the magnifier, with "hand" or "drag" in its tooltip
  or its accessible name;
- the Fit button, with the text "Fit", right of the minus.
The shapes (DR-1 to DR-3) have their own tests: here "the whole flow" is its blocks and its texts."""

import copy
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel  # noqa: E402

from taskloom.config import Home  # noqa: E402
from taskloom.editor.canvas import BLOCK_MIME, HANDLE, HEADER_H, LOOP_H, LOOP_W, NODE_W  # noqa: E402
from taskloom.editor.window import MainWindow  # noqa: E402
from tests.mouse import double_click_at  # noqa: E402
from tests.test_loop_container import inside  # noqa: E402
from tests.test_paths_editor_editing import clean, drag_over_and_drop, flow_file, menu, save_as  # noqa: E402
from tests.test_paths_editor_editing import right_click as menu_at  # noqa: E402
from tests.test_typed_values_editor import (at, box_for, check_beside, context_menu, fill_in, offers,  # noqa: E402
                                            open_box, part, python, settle, unchanged, zoom)
from tests.test_typed_values_editor import VALUE_FIELD, QLineEdit  # noqa: E402
from tests.test_zoom import exact_middle, rect_in  # noqa: E402
from tests.test_zoom_panes import NEW_EDITOR, REPO, closed  # noqa: E402

ADD_TEXT, PASTE = "Add text here", "Paste"


# --- the buttons ------------------------------------------------------------------------------------------------------

def hand_button(tab) -> QAbstractButton:
    """The hand button over the flow's canvas, found by its tooltip or accessible name."""
    found = [b for b in tab.view.findChildren(QAbstractButton) if b.isVisible() and b.isCheckable()
             and any(word in f"{b.toolTip()} {b.accessibleName()}".lower() for word in ("hand", "drag"))]
    assert len(found) == 1, f"{len(found)} hand buttons over the canvas (a checkable button with that tooltip or name)"
    return found[0]


def hand(tab, on: bool):
    """Click the hand button so that it is on, or off."""
    button = hand_button(tab)
    if button.isChecked() != on:
        QTest.mouseClick(button, Qt.LeftButton)
        settle()
    assert button.isChecked() == on, f"the hand button is {'off' if on else 'on'} after a click on it"


def fit_button(tab) -> QAbstractButton:
    """The Fit button over the flow's canvas."""
    found = [b for b in tab.view.findChildren(QAbstractButton) if b.isVisible() and b.text().replace("&", "") == "Fit"]
    assert len(found) == 1, f"{len(found)} Fit buttons over the canvas"
    return found[0]


def click_fit(tab):
    QTest.mouseClick(fit_button(tab), Qt.LeftButton)
    settle()


# --- the flows --------------------------------------------------------------------------------------------------------

def nightly(folder):
    """A flow with one of everything you can grab: start -> load -> filter (its hole threshold has no line), a text over
    them and, under them, the Loop `each` with `work` inside it."""
    blocks = {
        "start": {"type": "trigger.manual", **at(0, 0)},
        "load": {**python([], "output = [1, 2, 3]"), **at(260, 0)},
        "filter": {**python(["rows", "threshold"], "output = rows"), **at(560, 0)},
        "each": {"type": "logic.loop", **at(0, 220)},
        "work": inside("each", {**python(["item"], "output = item"), **at(200, 330)}),
    }
    return flow_file(folder / "nightly.yaml", blocks,
                     ["start.start -> load.after", "load.output -> filter.rows", "load.output -> each.items",
                      "each.item -> work.item", "work.output -> each.result"],
                     notes={"note_1": {"text": "Nightly orders", "x": 0, "y": -120}})


def one_block(path, x=0, y=0):
    return flow_file(path, {"start": {"type": "trigger.manual", **at(x, y)}})


def open_wide(win, flow):
    """The flow opened with the canvas nearly as wide as the window: the panels beside and below it are hidden."""
    win.resize(1400, 940)
    for panel in (win.blocks_dock, win.inspector, win.output):
        panel.hide()
    tab = win.open_flow(flow)
    settle()
    return tab


class AsItWas:
    """The flow of a tab without unsaved changes, before you do something with it; `check` afterwards."""

    def __init__(self, win, tab):
        self.win, self.tab = win, tab
        menu(win, "Save").trigger()  # (as the editor writes it, to compare with what it writes later)
        settle()
        self.data, self.file = copy.deepcopy(tab.doc.data), tab.doc.path.read_bytes()

    def check(self, what: str):
        """Nothing in the flow changed: no unsaved change, no step for Undo to take back, the same file when saved."""
        assert self.win.current is self.tab
        settle()
        assert self.tab.doc.data == self.data, f"{what} changed the flow"
        assert unchanged(self.win, self.tab), f"after {what} the flow has unsaved changes"
        menu(self.win, "Undo").trigger()
        settle()
        assert self.tab.doc.data == self.data and unchanged(self.win, self.tab), f"{what} left a step for Undo"
        menu(self.win, "Save").trigger()
        settle()
        assert self.tab.doc.path.read_bytes() == self.file, f"{what} changed the file"


# --- where things are on the canvas -----------------------------------------------------------------------------------

def grab_point(tab, what: str) -> QPointF:
    """The spot of the flow of nightly() you press on to grab `what`."""
    nodes, note = tab.scene.nodes, tab.scene.note_items["note_1"]

    def title(block):
        return nodes[block].mapToScene(QPointF(NODE_W / 2, HEADER_H / 2))

    if what == "a line":
        (line,) = [e for e in tab.scene.edge_items if e.text == "load.output -> filter.rows"]
        return line.path().pointAtPercent(0.5)
    corner = note.mapToScene(note._text_rect().bottomRight()) + QPointF(HANDLE / 2, HANDLE / 2)
    return {"a block": lambda: title("load"),
            "a hole": lambda: nodes["filter"].ports[("threshold", False)].scenePos(),
            "an output hole": lambda: nodes["load"].ports[("output", True)].scenePos(),
            "the empty canvas": lambda: QPointF(620, 300),
            "a text": lambda: note.mapToScene(note._text_rect().center()),
            "the corner of a selected text": lambda: corner,
            "a Loop's title": lambda: title("each"),
            "a Loop's corner": lambda: nodes["each"].drawn_rect().bottomRight() - QPointF(5, 5),
            "the inside of a Loop": lambda: QPointF(430, 440),
            "a block in a Loop": lambda: title("work")}[what]()


GRABS = ["a block", "a hole", "an output hole", "a line", "the empty canvas", "a text", "the corner of a selected text",
         "a Loop's title", "a Loop's corner", "the inside of a Loop", "a block in a Loop"]


def on_canvas(tab, spot: QPointF) -> QPoint:
    """The flow's spot as a pixel of the canvas (it shows there, with nothing over it)."""
    point, viewport = tab.view.mapFromScene(spot), tab.view.viewport()
    assert viewport.rect().contains(point), f"{spot} does not show: it is at {point} of {viewport.size()}"
    assert viewport.childAt(point) is None and not rect_in(tab.view.zoom_bar, viewport).contains(point), spot
    return point


def near(a: QPoint, b: QPoint, by: int = 2) -> bool:
    return abs(a.x() - b.x()) <= by and abs(a.y() - b.y()) <= by


def drag(tab, a: QPoint, b: QPoint, button=Qt.LeftButton, steps: int = 4, look=None):
    """Press the button at `a`, move to `b` in steps, let go there; `look()` is called after each move."""
    viewport = tab.view.viewport()
    QTest.mousePress(viewport, button, Qt.NoModifier, a)
    try:
        for i in range(1, steps + 1):
            QTest.mouseMove(viewport, a + (b - a) * i / steps)
            settle()
            if look is not None:
                look()
    finally:  # (let go also when `look` fails: QTest would hold the button down in the tests after this one)
        QTest.mouseRelease(viewport, button, Qt.NoModifier, b)
    settle()


def dragged(tab, what: str, spot: QPointF, by: QPoint, button=Qt.LeftButton):
    """Drag the canvas from the flow's `spot`: that spot is where the mouse is, all along the way."""
    a = on_canvas(tab, spot)
    drag(tab, a, a + by, button)
    now = tab.view.mapFromScene(spot)
    assert near(now, a + by), (f"dragged by {by.x()},{by.y()} from {what} at {a.x()},{a.y()}, the canvas moved by "
                               f"{now.x() - a.x()},{now.y() - a.y()}")


# --- PN-1: the hand button --------------------------------------------------------------------------------------------

@pytest.mark.invariant("PN-1")
def test_the_hand_button_is_left_of_the_zoom_controls_and_off_in_each_flow_that_opens(win, tmp_path):
    """The hand button is over the canvas, on the row of the zoom controls and left of all of them. It is off when a
    flow opens: also while it is on in another flow, and when the flow it was on in is closed and opened again."""
    tab = open_wide(win, nightly(tmp_path))
    bar, button = tab.view.zoom_bar, hand_button(tab)
    assert not button.isChecked()
    hand_rect = rect_in(button, tab.view)
    controls = [bar.percent, bar.plus, bar.step, bar.minus,
                *(label for label in bar.findChildren(QLabel) if not label.pixmap().isNull())]
    for control in controls:
        rect = rect_in(control, tab.view)
        assert hand_rect.right() < rect.left(), (hand_rect, rect)
        assert hand_rect.top() <= rect.center().y() <= hand_rect.bottom(), (hand_rect, rect)

    hand(tab, True)
    other = win.open_flow(one_block(tmp_path / "other.yaml"))
    settle()
    assert not hand_button(other).isChecked()

    win.tabs.setCurrentWidget(tab)
    settle()
    assert hand_button(tab).isChecked()  # (each canvas has its own)
    win.close_tab(tab)
    again = win.open_flow(tmp_path / "nightly.yaml")
    settle()
    assert not hand_button(again).isChecked()


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("what", GRABS)
def test_with_the_hand_on_a_drag_from_anywhere_moves_the_canvas_and_changes_nothing(win, tmp_path, what):
    """Turn the hand on and drag with the left button from a block, a hole, a line, a text, a Loop or the empty canvas:
    the canvas moves with the mouse, there and back. No block moves, no line is drawn (from an output hole onto the
    place of an input hole neither), nothing is resized: no unsaved change, nothing to undo, the same file."""
    tab = open_wide(win, nightly(tmp_path))
    before = AsItWas(win, tab)
    spot = grab_point(tab, what)
    if "selected" in what:  # (a text shows its corner to resize it by once it is selected)
        QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, on_canvas(tab, grab_point(tab, "a text")))
        settle()
        assert tab.scene.selected_note_ids() == ["note_1"]
    hand(tab, True)

    by = QPoint(130, 90)
    if what == "an output hole":  # (with the hand off this draws a line)
        by = on_canvas(tab, grab_point(tab, "a hole")) - on_canvas(tab, spot)
    dragged(tab, what, spot, by)
    before.check(f"a drag from {what} with the hand on")
    dragged(tab, what, spot, -by)
    before.check(f"a drag back from {what} with the hand on")


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("what", GRABS)
def test_with_the_hand_on_a_click_and_a_double_click_change_nothing(win, tmp_path, what):
    """With the hand on, click, then double-click, a block, a hole, a line, a text, a Loop or the empty canvas, and then
    type 7 and Enter: nothing in the flow changes (no value of the hole, no other words in the text), and the canvas
    stays where it is."""
    tab = open_wide(win, nightly(tmp_path))
    before = AsItWas(win, tab)
    hand(tab, True)
    spot, viewport = grab_point(tab, what), tab.view.viewport()
    point = on_canvas(tab, spot)

    QTest.mouseClick(viewport, Qt.LeftButton, Qt.NoModifier, point)
    settle()
    assert near(tab.view.mapFromScene(spot), point), f"a click on {what} moved the canvas"
    before.check(f"a click on {what} with the hand on")

    double_click_at(viewport, point)
    settle()
    for which in (Qt.Key_7, Qt.Key_Return):
        QTest.keyClick(QApplication.focusWidget() or tab.view, which)
        settle()
    hand_button(tab).setFocus()  # (what was typed in a text goes into the flow when the focus leaves it)
    settle()
    assert near(tab.view.mapFromScene(spot), point), f"a double-click on {what} moved the canvas"
    before.check(f"a double-click on {what} and typing, with the hand on,")


@pytest.mark.invariant("PN-1")
def test_with_the_hand_off_again_the_left_button_does_what_it_did(win, tmp_path):
    """Turn the hand on and off again. A drag on the empty canvas round two blocks selects them and leaves the canvas
    where it is; a drag of a block moves the block, not the canvas, and Undo takes it back."""
    tab = open_wide(win, nightly(tmp_path))
    hand(tab, True)
    hand(tab, False)
    middle = exact_middle(tab.view)

    drag(tab, on_canvas(tab, QPointF(240, -30)), on_canvas(tab, QPointF(780, 170)))
    assert sorted(tab.scene.selected_block_ids()) == ["filter", "load"]
    assert exact_middle(tab.view) == middle
    tab.scene.clearSelection()

    title = on_canvas(tab, grab_point(tab, "a block"))
    zoomed = tab.view.transform().m11()
    drag(tab, title, title + QPoint(20, 60))
    ui = tab.doc.blocks["load"]["ui"]
    assert abs(ui["x"] - (260 + 20 / zoomed)) <= 2 and abs(ui["y"] - 60 / zoomed) <= 2, ui
    assert exact_middle(tab.view) == middle
    menu(win, "Undo").trigger()
    assert tab.doc.blocks["load"]["ui"] == {"x": 260, "y": 0}
    clean(win)


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("on", [False, True], ids=["hand off", "hand on"])
def test_the_middle_button_moves_the_canvas_with_the_hand_on_and_off(win, tmp_path, on):
    """A drag with the middle button from a block moves the canvas, whether the hand is on or off, and changes nothing;
    the hand stays as it was."""
    tab = open_wide(win, nightly(tmp_path))
    before = AsItWas(win, tab)
    hand(tab, on)

    dragged(tab, "a block", grab_point(tab, "a block"), QPoint(-90, 120), Qt.MiddleButton)

    before.check("a drag with the middle button")
    assert hand_button(tab).isChecked() == on


def pointer(tab) -> Qt.CursorShape:
    """The mouse pointer the canvas shows now."""
    return tab.view.viewport().cursor().shape()


def pointers(tab) -> dict[str, Qt.CursorShape]:
    """The mouse pointer over each thing on the canvas, the mouse moved from one to the next, no button held."""
    empty = on_canvas(tab, grab_point(tab, "the empty canvas"))
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, empty)  # (QTest holds a double-click's button)
    shown = {}
    for what in GRABS:
        QTest.mouseMove(tab.view.viewport(), on_canvas(tab, grab_point(tab, what)))
        settle()
        shown[what] = pointer(tab)
    return shown


@pytest.mark.invariant("PN-1")
def test_the_mouse_pointer_over_the_canvas_is_a_hand_while_the_hand_is_on(win, tmp_path):
    """The mouse pointer is an arrow over the empty canvas and the one of sizing over a Loop's corner. Turn the hand on:
    over everything on the canvas it is an open hand, at once and as you move the mouse; while you drag, a closed one;
    let go, an open one again. Turn the hand off: it is as before everywhere."""
    tab = open_wide(win, nightly(tmp_path))
    before = pointers(tab)
    assert before["the empty canvas"] == Qt.ArrowCursor and before["a Loop's corner"] == Qt.SizeFDiagCursor, before

    hand(tab, True)
    assert pointer(tab) == Qt.OpenHandCursor
    now = pointers(tab)
    assert set(now.values()) == {Qt.OpenHandCursor}, now
    for what in ("the empty canvas", "a block", "a hole"):
        for by in (QPoint(-60, -40), QPoint(60, 40)):  # (there and back)
            a, during = on_canvas(tab, grab_point(tab, what)), []
            drag(tab, a, a + by, look=lambda: during.append(pointer(tab)))
            assert set(during) == {Qt.ClosedHandCursor}, f"dragged from {what}: {during}"
            assert pointer(tab) == Qt.OpenHandCursor, f"after a drag from {what}"

    hand(tab, False)
    assert pointer(tab) == Qt.ArrowCursor
    assert pointers(tab) == before


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("on", [False, True], ids=["hand off", "hand on"])
def test_the_mouse_pointer_is_a_closed_hand_while_the_middle_button_drags(win, tmp_path, on):
    """Drag the canvas with the middle button: the mouse pointer is a closed hand all along the way. Let go: it is the
    one from before, an arrow with the hand off and an open hand with it on."""
    tab = open_wide(win, nightly(tmp_path))
    hand(tab, on)
    a, during = on_canvas(tab, grab_point(tab, "the empty canvas")), []
    drag(tab, a, a + QPoint(-90, 60), Qt.MiddleButton, look=lambda: during.append(pointer(tab)))
    assert set(during) == {Qt.ClosedHandCursor}, during
    assert pointer(tab) == (Qt.OpenHandCursor if on else Qt.ArrowCursor)


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("what", ["a block", "an output hole", "the empty canvas"])
def test_esc_while_dragging_with_the_hand_on_ends_well(win, tmp_path, what):
    """With the hand on, press Esc in the middle of a drag and let go of the button: nothing in the flow changes, the
    mouse moved with no button held moves nothing, the hand is still on and the next drag moves the canvas."""
    tab = open_wide(win, nightly(tmp_path))
    before = AsItWas(win, tab)
    hand(tab, True)
    viewport, spot = tab.view.viewport(), grab_point(tab, what)
    a = on_canvas(tab, spot)

    QTest.mousePress(viewport, Qt.LeftButton, Qt.NoModifier, a)
    QTest.mouseMove(viewport, a + QPoint(40, 30))
    QTest.keyClick(QApplication.focusWidget() or tab.view, Qt.Key_Escape)
    settle()
    QTest.mouseMove(viewport, a + QPoint(70, 50))
    QTest.mouseRelease(viewport, Qt.LeftButton, Qt.NoModifier, a + QPoint(70, 50))
    settle()

    before.check("a drag with Esc pressed on the way")
    rest = tab.view.mapFromScene(spot)
    QTest.mouseMove(viewport, a + QPoint(-60, 100))
    settle()
    assert tab.view.mapFromScene(spot) == rest, "the canvas follows the mouse with no button held"
    assert hand_button(tab).isChecked()
    dragged(tab, what, spot, QPoint(-50, 40))
    before.check("the next drag")


@pytest.mark.invariant("PN-1")
def test_with_the_hand_on_right_clicks_and_blocks_dragged_in_work_as_with_it_off(win, qtbot, tmp_path):
    """With the hand on: a right-click on the empty canvas offers Add text here, which puts a text there; on a block,
    its menu; on a hole, Set value…; a Wait dragged in from the list of blocks is added where you drop it. The hand is
    still on."""
    tab = open_wide(win, nightly(tmp_path))
    off = [context_menu(qtbot, win, tab, on_canvas(tab, grab_point(tab, what)))[0] for what in ("a block", "a hole")]
    assert offers(off[1], "Set value…") and "Results of this block…" in off[0]
    hand(tab, True)

    on = [context_menu(qtbot, win, tab, on_canvas(tab, grab_point(tab, what)))[0] for what in ("a block", "a hole")]
    assert on == off
    empty = QPointF(620, 300)
    found, _ = context_menu(qtbot, win, tab, on_canvas(tab, empty), ADD_TEXT)
    assert list(found) == [ADD_TEXT, PASTE]
    (added,) = set(tab.doc.notes) - {"note_1"}
    assert at_spot(tab, tab.doc.notes[added], empty)

    mime = QMimeData()
    mime.setData(BLOCK_MIME, b"logic.wait")
    blocks = set(tab.doc.blocks)
    where = QPointF(700, 420)
    assert drag_over_and_drop(tab, mime, on_canvas(tab, where))
    (wait,) = set(tab.doc.blocks) - blocks
    assert tab.doc.blocks[wait]["type"] == "logic.wait"
    assert tab.scene.nodes[wait].drawn_rect().contains(where)
    assert hand_button(tab).isChecked()
    clean(win)


def at_spot(tab, ui: dict, spot: QPointF) -> bool:
    """`ui` (x, y as the flow file has them) is the flow's `spot`, to within a pixel of the screen."""
    pixel = 1 / tab.view.transform().m11()
    return abs(ui["x"] - spot.x()) <= pixel + 1 and abs(ui["y"] - spot.y()) <= pixel + 1


@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("VB-1")
@pytest.mark.invariant("VB-2")
def test_the_value_box_moves_with_its_hole_while_the_hand_moves_the_canvas(win, qtbot, tmp_path):
    """Open the box of a hole and type 25, turn the hand on and drag: the box stays open, beside its hole at every step
    of the way, with what you typed. Dragged until the hole is out of view it hides; dragged back, it is there again.
    After Fit it is beside its hole too. A click on the canvas (no drag), the hand still on, closes it and changes
    nothing."""
    tab = open_wide(win, nightly(tmp_path))
    before = AsItWas(win, tab)
    box = box_for(qtbot, win, tab, "filter", "threshold")
    fill_in(box, "int", "25")
    hand(tab, True)

    def beside():
        box = open_box(win)
        assert box is not None, "the box is gone"
        assert part(box, QLineEdit, VALUE_FIELD).text() == "25"
        check_beside(tab, box, "filter", "threshold")

    beside()
    size = tab.view.viewport().size()
    low = QPoint(60, size.height() - 40)  # (left of the box and below it, on the empty canvas or a Loop)
    drag(tab, low, low + QPoint(180, -150), look=beside)
    beside()
    drag(tab, low + QPoint(180, -150), low, look=beside)
    beside()

    hole = on_canvas(tab, grab_point(tab, "a hole"))
    right = QPoint(size.width() - 30, size.height() - 40)
    out = QPoint(hole.x() + 60, 0)  # (so far left that the hole is 60 px out of view)
    drag(tab, right, right - out)
    assert tab.view.mapFromScene(grab_point(tab, "a hole")).x() < -40
    assert open_box(win) is None, "the box still shows with its hole out of view"
    drag(tab, right - out, right)
    beside()
    look_at(tab, 130, grab_point(tab, "a line"))
    click_fit(tab)
    beside()

    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, low)
    settle()
    assert open_box(win) is None, "a click on the canvas with the hand on left the box open"
    before.check("the box moved along and closed with a click")


# --- PN-2: each flow opens with the zoom and at the place you left it -------------------------------------------------

def view_of(tab) -> tuple[float, QPointF]:
    """The canvas's zoom in percent, and the spot of the flow in the middle of it."""
    return 100 * tab.view.transform().m11(), exact_middle(tab.view)


def look_at(tab, percent: int, spot: QPointF):
    """Type the zoom, then scroll so that `spot` is in the middle of the canvas."""
    zoom(tab, percent)
    view = tab.view
    away = view.mapFromScene(spot) - view.viewport().rect().center()
    view.horizontalScrollBar().setValue(view.horizontalScrollBar().value() + away.x())
    view.verticalScrollBar().setValue(view.verticalScrollBar().value() + away.y())
    settle()
    assert near(view.mapFromScene(spot), view.viewport().rect().center(), 1)


def assert_view(tab, left: tuple[float, QPointF], what: str):
    """The canvas is at the zoom and the place of `left` (to two pixels of the screen), and says so."""
    percent, middle = view_of(tab)
    assert abs(percent - left[0]) < 0.1, f"{what} shows at {percent:.0f} %, not at {left[0]:.0f} %"
    assert tab.view.zoom_bar.percent.text() == f"{round(left[0])}%"
    off = (middle - left[1]) * percent / 100
    assert max(abs(off.x()), abs(off.y())) <= 2, f"{what} shows {off.x():.0f},{off.y():.0f} px from where it was left"


def rects(tab) -> dict[str, QRect]:
    """Where each block, Loop and text of the flow is drawn, in pixels of the canvas."""
    drawn = {name: node.drawn_rect() for name, node in tab.scene.nodes.items()}
    drawn |= {name: note.mapRectToScene(note._text_rect()) for name, note in tab.scene.note_items.items()}
    return {name: tab.view.mapFromScene(rect).boundingRect() for name, rect in drawn.items()}


def assert_whole_flow(tab, what: str):
    """Every block and text lies in the visible canvas, at 100 % at most and no smaller than it takes: at 100 %, or
    with the flow filling most of the canvas's width or height."""
    canvas, percent, shown = tab.view.viewport().rect(), 100 * tab.view.transform().m11(), rects(tab)
    for name, rect in shown.items():
        assert canvas.adjusted(-1, -1, 1, 1).contains(rect), f"{what} ({percent:.0f} %): {name} at {rect} of {canvas}"
    assert percent <= 100.01, f"{what}: shown at {percent:.0f} %"
    if percent < 99.9:
        whole = QRect()
        for rect in shown.values():
            whole = whole.united(rect)
        filled = max(whole.width() / canvas.width(), whole.height() / canvas.height())
        assert filled > 0.7, f"{what} ({percent:.0f} %): the flow fills {filled:.0%} of the canvas"


def started_again(qtbot, home) -> MainWindow:
    """Taskloom started on the settings folder `home`, as its program does: its window, with the flows left open."""
    again = MainWindow(Home(home))
    qtbot.addWidget(again)
    again.show()
    again.restore_session()
    settle()
    return again


def tab_of(win, flow):
    """The flow's tab, clicked: what you see is its canvas."""
    (tab,) = [t for t in win.tabs_list() if t.doc.path == flow.resolve()]
    bar = win.tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(win.tabs.indexOf(tab)).center())
    settle()
    assert win.current is tab
    return tab


@pytest.mark.invariant("PN-2")
@pytest.mark.invariant("ZM-3")
@pytest.mark.parametrize("how", ["closed and opened again", "Taskloom started again", "Taskloom updated"])
def test_each_flow_opens_with_the_zoom_and_at_the_place_you_left_it(win, qtbot, tmp_path, how):
    """Two flows, one zoomed in on a corner of it, the other zoomed out and moved aside. Close both and open them again;
    or quit Taskloom and start it, or a newer version of it, which opens them itself: each shows at its own zoom and
    place, the one on screen and the one behind it."""
    far = {"start": {"type": "trigger.manual", **at(3000, 1000)},
           "load": {**python([], "output = 1"), **at(3260, 1000)}}
    flows = [nightly(tmp_path), flow_file(tmp_path / "other.yaml", far, ["start.start -> load.after"])]
    left = []
    for flow, percent, spot in zip(flows, (170, 45), (QPointF(610, 90), QPointF(3250, 900))):
        tab = win.open_flow(flow)
        settle()
        look_at(tab, percent, spot)
        left.append(view_of(tab))
    assert_view(tab_of(win, flows[0]), left[0], "the first flow, back on it,")

    if how == "closed and opened again":
        for flow in flows:
            assert win.close_tab(tab_of(win, flow))
        window = win
        for flow in flows:
            window.open_flow(flow)
        settle()
    else:
        closed(win)
        if how == "Taskloom updated":
            win.settings.setValue("checked_version", "0.0.1")  # (an older version was the last to start)
        window = started_again(qtbot, win.home.root)
    try:
        for i in (1, 0, 1):
            assert_view(tab_of(window, flows[i]), left[i], f"flow {i + 1} ({how})")
    finally:
        closed(window)


@pytest.mark.invariant("PN-2")
def test_a_flow_you_did_not_look_at_keeps_its_place_for_the_next_start(win, qtbot, tmp_path):
    """Quit with two flows open, start Taskloom and quit again without a look at the flow behind; start it once more:
    that flow still shows at the zoom and the place you left it."""
    behind, front = nightly(tmp_path), one_block(tmp_path / "other.yaml")
    tab = win.open_flow(behind)
    settle()
    look_at(tab, 170, QPointF(610, 90))
    left = view_of(tab)
    win.open_flow(front)
    settle()
    closed(win)
    second = started_again(qtbot, win.home.root)
    assert second.current.doc.path == front.resolve()
    closed(second)
    third = started_again(qtbot, win.home.root)
    try:
        assert_view(tab_of(third, behind), left, "the flow behind, at the second start,")
    finally:
        closed(third)


def shown_views(home, _folder, _kind) -> list:
    """Taskloom started on the settings folder `home`: the zoom and the middle of each flow that opens."""
    window = MainWindow(Home(home))
    window.show()
    window.restore_session()
    settle()
    views = []
    for tab in window.tabs_list():
        window.tabs.setCurrentWidget(tab)
        settle()
        percent, middle = view_of(tab)
        views.append((percent, middle.x(), middle.y()))
    closed(window)
    return views


@pytest.mark.invariant("PN-2")
@pytest.mark.invariant("ZM-3")
def test_a_new_process_shows_the_flow_at_the_zoom_and_place_you_left_it(win, tmp_path):
    """Quit Taskloom and start its program again: only what its settings folder holds carries over, and the flow shows
    at the zoom and the place you left it."""
    tab = win.open_flow(nightly(tmp_path))
    settle()
    look_at(tab, 140, QPointF(300, 300))
    percent, middle = view_of(tab)
    closed(win)

    paths = [str(REPO), str(REPO / "tests"), *filter(None, [os.environ.get("PYTHONPATH")])]
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "TASKLOOM_HOME": str(win.home.root),
           "PYTHONPATH": os.pathsep.join(paths)}
    script = NEW_EDITOR.replace("test_zoom_panes import shown_size", "test_canvas_hand_and_view import shown_views"
                                ).replace("shown_size(", "shown_views(")
    ran = subprocess.run([sys.executable, "-c", script, str(win.home.root), str(tmp_path), "canvas"], cwd=REPO, env=env,
                         capture_output=True, text=True, timeout=180)
    said = [line for line in ran.stdout.splitlines() if line.startswith("SIZE ")]
    assert ran.returncode == 0 and said and "message box:" not in ran.stderr, ran.stderr[-3000:]
    ((again, x, y),) = json.loads(said[0][len("SIZE "):])
    assert abs(again - percent) < 0.1, f"the flow shows at {again:.0f} %, not at {percent:.0f} %"
    assert abs(x - middle.x()) * percent / 100 <= 2 and abs(y - middle.y()) * percent / 100 <= 2, (x, y, middle)


def rewrite(flow, change):
    """The flow file changed by another program (Git, a colleague's Taskloom) while the flow is closed."""
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    change(data)
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def moved_away(data):
    for spec in (*data["blocks"].values(), *data["notes"].values()):
        ui = spec.get("ui", spec)
        ui["x"], ui["y"] = ui["x"] - 3500, ui["y"] + 2500


def nearly_all_deleted(data):
    data["blocks"] = {"filter": data["blocks"]["filter"]}
    data["edges"], data["notes"] = [], {}


@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("meanwhile", ["its blocks moved away", "the blocks there deleted", "left at an empty place"])
@pytest.mark.parametrize("how", ["closed and opened again", "Taskloom started again"])
def test_a_flow_whose_place_shows_nothing_now_opens_showing_the_whole_flow(win, qtbot, tmp_path, meanwhile, how):
    """Left zoomed in on a block, whose blocks were then all moved far away, or deleted but for one elsewhere, in the
    file; or left where the canvas is empty: the flow opens showing all of it, at 100 % at most."""
    flow = nightly(tmp_path)
    tab = win.open_flow(flow)
    settle()
    start = tab.scene.nodes["start"].drawn_rect().center()
    look_at(tab, 250, QPointF(2500, -1500) if meanwhile == "left at an empty place" else start)
    assert win.close_tab(tab) if how == "closed and opened again" else True
    if how == "Taskloom started again":
        closed(win)
    if meanwhile != "left at an empty place":
        rewrite(flow, moved_away if meanwhile == "its blocks moved away" else nearly_all_deleted)
    window = win if how == "closed and opened again" else started_again(qtbot, win.home.root)
    try:
        window.open_flow(flow)
        settle()
        assert_whole_flow(tab_of(window, flow), f"the flow with {meanwhile}")
    finally:
        closed(window)


WRONG_PLACES = {"no numbers": "somewhere", "two numbers": "[170, 610.0]", "a word among them": "[170, left, 90.0]",
                "a text among them": r'[170, \"left\", 90.0]', "no zoom": "[0, 610.0, 90.0]",
                "a zoom below 0": "[-170, 610.0, 90.0]", "a zoom far too large": "[17000, 610.0, 90.0]",
                "too far away": "[170, 1e300, 90.0]", "not a number": "[170, NaN, 90.0]"}
WRONG_LINES = {"words": "views=somewhere, or nowhere", "a list": "views=[170, 610.0, 90.0]",
               "a JSON list": r'views="[170, 610.0, 90.0]"', "nothing": "views="}


@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("wrong", [*WRONG_PLACES, *WRONG_LINES])
def test_a_place_written_wrongly_in_the_settings_opens_the_flow_whole(win, qtbot, tmp_path, wrong):
    """Leave a flow zoomed in on a hole of a block and quit. In the line `views` of editor.ini, write the flow's place
    wrongly, or the whole line, and start Taskloom: the flow opens showing all of it. Go elsewhere in it, quit and
    start once more: it opens where you left it now."""
    flow, settings = nightly(tmp_path), win.home.root / "editor.ini"
    tab = win.open_flow(flow)
    settle()
    look_at(tab, 170, QPointF(610, 90))
    closed(win)

    lines = settings.read_text(encoding="utf-8").splitlines()
    (i,) = [i for i, line in enumerate(lines) if line.startswith("views=")]
    place = re.search(r"\[[^][]*\]", lines[i])
    assert place is not None and flow.name in lines[i], lines[i]
    lines[i] = WRONG_LINES.get(wrong) or lines[i].replace(place[0], WRONG_PLACES[wrong])
    settings.write_text("\n".join(lines) + "\n", encoding="utf-8")

    again = started_again(qtbot, win.home.root)
    try:
        tab = tab_of(again, flow)
        assert_whole_flow(tab, f"the flow with {wrong} for its place")
        look_at(tab, 140, QPointF(300, 300))
        left = view_of(tab)
    finally:
        closed(again)
    third = started_again(qtbot, win.home.root)
    try:
        assert_view(tab_of(third, flow), left, "the flow at the second start")
    finally:
        closed(third)


@pytest.mark.invariant("PN-2")
def test_a_place_with_only_a_text_in_view_is_kept(win, tmp_path):
    """Leave a flow at a text far from its blocks: there is something to see there, so it opens there again."""
    flow = flow_file(tmp_path / "remarks.yaml", {"load": {**python([], "output = 1"), **at(0, 0)}},
                     notes={"note_1": {"text": "What to do when it fails", "x": 2500, "y": 1500}})
    tab = win.open_flow(flow)
    settle()
    look_at(tab, 130, QPointF(2520, 1510))
    left = view_of(tab)
    assert win.close_tab(tab)
    tab = win.open_flow(flow)
    settle()
    assert_view(tab, left, "the flow left at its text")


@pytest.mark.invariant("PN-2")
def test_in_a_smaller_window_where_the_place_shows_nothing_the_whole_flow_is_shown(win, tmp_path):
    """Leave a flow in a large window with its blocks just in the bottom right corner of the canvas. In a window so much
    smaller that nothing of them would be seen there, it opens showing the whole flow."""
    tab = open_wide(win, one_block(tmp_path / "one.yaml"))
    size = tab.view.viewport().size()
    corner = tab.scene.nodes["start"].drawn_rect().bottomRight()
    look_at(tab, 100, corner - QPointF(size.width() / 2 - 20, size.height() / 2 - 20))
    assert tab.view.viewport().rect().contains(rects(tab)["start"])
    flow = tab.doc.path
    assert win.close_tab(tab)

    win.resize(700, 560)
    settle()
    tab = win.open_flow(flow)
    settle()
    small = tab.view.viewport().size()
    assert small.width() < size.width() - 300 and small.height() < size.height() - 200, (size, small)
    assert_whole_flow(tab, "the flow in the smaller window")


@pytest.mark.invariant("PN-2")
def test_a_flow_never_opened_before_shows_whole_however_large_it_is(win, tmp_path):
    """Open for the first time a flow 2.6 times as wide as the canvas, with a Loop and a text at its ends: all of it is
    in view, smaller than 50 %."""
    width = open_wide(win, one_block(tmp_path / "one.yaml")).view.viewport().width()
    tab = open_wide(win, large_flow(tmp_path / "large.yaml", round(2.6 * width)))
    assert_whole_flow(tab, "a large flow opened for the first time")


def large_flow(path, width: int):
    """A flow `width` wide: a text at its left end, blocks along it, a Loop at its right end."""
    blocks = {f"step_{i}": {**python([], "output = 1"), **at(100 + i * (width - 900) // 5, 150 * (i % 3))}
              for i in range(6)}
    blocks["each"] = {"type": "logic.loop", **at(width - LOOP_W, 100)}
    return flow_file(path, blocks, notes={"note_1": {"text": "Nightly orders", "x": 0, "y": -160}})


@pytest.mark.invariant("PN-2")
def test_a_copy_made_by_save_as_begins_with_the_originals_view_and_then_has_its_own(win, tmp_path, monkeypatch):
    """Zoom in on a place, then File > Save as…: the copy shows at the same zoom and place. Look elsewhere in the
    copy, close both and open them again: each shows where you left that one."""
    flow, copied = nightly(tmp_path), tmp_path / "copy.yaml"
    tab = win.open_flow(flow)
    settle()
    look_at(tab, 170, QPointF(610, 90))
    left = view_of(tab)
    save_as(monkeypatch, copied)
    menu(win, "Save as…").trigger()
    settle()
    assert win.current.doc.path == copied.resolve()
    assert_view(win.current, left, "the copy")

    look_at(win.current, 80, QPointF(100, 300))
    copys = view_of(win.current)
    for each in list(win.tabs_list()):
        assert win.close_tab(each)
    win.open_flow(copied)
    win.open_flow(flow)
    settle()
    assert_view(tab_of(win, copied), copys, "the copy, opened again,")
    assert_view(tab_of(win, flow), left, "the original, opened again,")


@pytest.mark.invariant("PN-2")
def test_a_new_flow_saved_for_the_first_time_opens_where_you_left_it(win, tmp_path, monkeypatch):
    """Zoom and move in a new flow, save it (its first file), close it and open that file: the same zoom and place."""
    tab = win.new_flow()
    settle()
    look_at(tab, 130, tab.scene.nodes["start"].drawn_rect().center() + QPointF(60, 40))
    left = view_of(tab)
    save_as(monkeypatch, tmp_path / "new.yaml")
    menu(win, "Save").trigger()
    settle()
    assert win.close_tab(win.current)
    tab = win.open_flow(tmp_path / "new.yaml")
    settle()
    assert_view(tab, left, "the new flow, saved and opened again,")


# --- PN-4: the Fit button ---------------------------------------------------------------------------------------------

@pytest.mark.invariant("PN-4")
def test_the_fit_button_is_right_beside_the_zoom_controls(win, tmp_path):
    """Fit is on the row of the zoom controls, just right of the minus, wholly in the visible canvas."""
    tab = open_wide(win, one_block(tmp_path / "one.yaml"))
    fit, minus = rect_in(fit_button(tab), tab.view), rect_in(tab.view.zoom_bar.minus, tab.view)
    assert 0 < fit.left() - minus.right() <= 40 and fit.top() <= minus.center().y() <= fit.bottom(), (fit, minus)
    assert tab.view.viewport().geometry().contains(fit)


def only_a_text(path, width):
    return flow_file(path, {}, notes={"note_1": {"text": "What to do when it fails", "x": 900, "y": 700}})


def text_far_from_its_block(path, width):
    return flow_file(path, {"load": {**python([], "output = 1"), **at(0, 0)}},
                     notes={"note_1": {"text": "What to do when it fails", "x": 200, "y": round(0.9 * width)}})


@pytest.mark.invariant("PN-4")
@pytest.mark.parametrize("make", [lambda path, width: flow_file(path, {}),
                                  lambda path, width: one_block(path, 700, -300),
                                  lambda path, width: large_flow(path, round(2.6 * width)), only_a_text,
                                  text_far_from_its_block],
                         ids=["empty", "one block", "large", "only a text", "a text far from its block"])
def test_fit_shows_the_whole_flow_at_100_percent_at_most_and_changes_nothing(win, tmp_path, make):
    """In a flow with nothing in it, one block, many blocks and a Loop wider than the canvas, only a text, or a text far
    from its block, go to 300 % and look far away, then click Fit: every block and text is in view, at 100 % at most;
    the percent box says the zoom. The same from 20 %. Nothing in the flow changes."""
    width = open_wide(win, one_block(tmp_path / "first.yaml")).view.viewport().width()
    tab = open_wide(win, make(tmp_path / "flow.yaml", width))
    before = AsItWas(win, tab)
    for percent, spot in ((300, QPointF(-3000, 2000)), (20, QPointF(-1200, 1500))):
        look_at(tab, percent, spot)
        click_fit(tab)
        assert_whole_flow(tab, f"Fit from {percent} %")
        assert tab.view.zoom_bar.percent.text() == f"{round(100 * tab.view.transform().m11())}%"
    before.check("Fit")


# --- PN-3: a right-click anywhere inside a Loop -----------------------------------------------------------------------

def boxes_flow(folder):
    """The Loop `outer` with, inside it, the Loop `inner` (with `work` inside it, a line into it) and a text; right of
    it the Session `shop` with the Loop `pages` inside it."""
    blocks = {
        "outer": {"type": "logic.loop", "ui": {"x": 0, "y": 0, "width": 860, "height": 620}},
        "inner": inside("outer", {"type": "logic.loop", "ui": {"x": 200, "y": 60, "width": 560, "height": 300}}),
        "work": inside("inner", {**python(["item"], "output = item"), **at(420, 180)}),
        "shop": {"type": "servers.api_session", "ui": {"x": 1000, "y": 0, "width": 860, "height": 620}},
        "pages": inside("shop", {"type": "logic.loop", "ui": {"x": 1200, "y": 200, "width": LOOP_W, "height": LOOP_H}}),
    }
    return flow_file(folder / "boxes.yaml", blocks, ["inner.item -> work.item"],
                     notes={"note_1": {"text": "One page each", "x": 300, "y": 480}})


def look_for_menu(qtbot, win, tab, spot: QPointF, choose: str | None = None) -> dict:
    """Right-click the flow's `spot`, scrolled into view: the menu's items, {text: (enabled, tooltip)}."""
    tab.view.centerOn(spot)
    settle()
    return context_menu(qtbot, win, tab, on_canvas(tab, spot), choose)[0]


def title_of(tab, box: str) -> QPointF:
    rect = tab.scene.nodes[box].drawn_rect()
    return QPointF(rect.center().x(), rect.top() + HEADER_H / 2)


OUTER = [QPointF(400, 560), QPointF(110, 300), QPointF(820, 350), QPointF(500, 420)]  # empty, inside outer only
INNER = [QPointF(500, 320), QPointF(330, 290), QPointF(690, 150)]  # empty, inside inner


@pytest.mark.invariant("PN-3")
def test_a_right_click_anywhere_inside_a_loop_opens_its_menu_with_add_text_and_paste_at_the_end(win, qtbot, tmp_path):
    """Right-click the empty middle of a Loop, near its sides and under the Loop inside it: the Loop's own menu opens,
    as on its title, with Add text here and Paste at its end. Inside the Loop in it, the menu is that inner Loop's."""
    tab = open_wide(win, boxes_flow(tmp_path))
    menus = {}
    for box, spots in (("outer", OUTER), ("inner", INNER)):
        menus[box] = look_for_menu(qtbot, win, tab, title_of(tab, box))
        for spot in spots:
            found = look_for_menu(qtbot, win, tab, spot)
            assert "Results of this block…" in found, (box, spot, list(found))
            assert list(found)[-2:] == [ADD_TEXT, PASTE], (box, spot, list(found))
            assert offers(found, ADD_TEXT) and offers(found, PASTE), (box, spot)
            assert found == menus[box], (box, spot)
    run = "Run only this block, with inputs I choose…"
    assert offers(menus["outer"], run)  # (a Loop in a Loop is not run on its own: its menu says in which Loop it is)
    assert not offers(menus["inner"], run) and "inner is inside the loop outer" in menus["inner"][run][1]


@pytest.mark.invariant("PN-3")
def test_add_text_here_and_paste_in_a_loops_menu_put_them_where_you_right_clicked(win, qtbot, tmp_path):
    """Right-click an empty spot inside a Loop and choose Add text here: the text is there. Copy a block, right-click
    another empty spot inside the Loop and choose Paste: the copy's corner is there."""
    tab = open_wide(win, boxes_flow(tmp_path))

    look_for_menu(qtbot, win, tab, OUTER[0], ADD_TEXT)
    added = set(tab.doc.notes) - {"note_1"}
    assert len(added) == 1 and at_spot(tab, tab.doc.notes[added.pop()], OUTER[0]), tab.doc.notes

    tab.scene.clearSelection()
    tab.scene.nodes["work"].setSelected(True)
    tab.view.setFocus()
    menu(win, "Copy").trigger()
    blocks = set(tab.doc.blocks)
    look_for_menu(qtbot, win, tab, OUTER[1], PASTE)
    added = set(tab.doc.blocks) - blocks
    assert len(added) == 1 and at_spot(tab, tab.doc.blocks[added.pop()]["ui"], OUTER[1]), tab.doc.blocks
    clean(win)


@pytest.mark.invariant("PN-3")
def test_blocks_holes_lines_and_texts_inside_a_loop_keep_their_own_menus(win, qtbot, tmp_path):
    """Right-click a block inside a Loop: its own menu, without Add text here; its hole: with Set value… first; a line
    or a text inside the Loop: no menu, as everywhere."""
    tab = open_wide(win, boxes_flow(tmp_path))
    work = tab.scene.nodes["work"]

    found = look_for_menu(qtbot, win, tab, work.mapToScene(QPointF(NODE_W / 2, HEADER_H / 2)))
    assert "Create reusable block…" in found and not {ADD_TEXT, PASTE} & set(found), list(found)  # (a Python Code's)
    found = look_for_menu(qtbot, win, tab, work.ports[("item", False)].scenePos())
    assert list(found)[0] == "Set value…" and "Create reusable block…" in found, list(found)

    (line,) = tab.scene.edge_items
    note = tab.scene.note_items["note_1"]
    for what, spot in (("the line", line.path().pointAtPercent(0.5)),
                       ("the text", note.mapToScene(note._text_rect().center()))):
        assert menu_at(tab, spot) == [], what


@pytest.mark.invariant("PN-3")
def test_a_session_keeps_the_canvas_menu_and_a_loop_inside_it_has_its_own(win, qtbot, tmp_path):
    """Right-click the empty middle of a Session: Add text here and Paste, as today. In a Loop inside the Session: the
    Loop's menu, with both at its end."""
    tab = open_wide(win, boxes_flow(tmp_path))

    assert list(look_for_menu(qtbot, win, tab, QPointF(1100, 400))) == [ADD_TEXT, PASTE]
    found = look_for_menu(qtbot, win, tab, QPointF(1450, 400))
    assert "Results of this block…" in found and list(found)[-2:] == [ADD_TEXT, PASTE], list(found)
