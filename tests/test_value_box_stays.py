"""The box in which you type a hole's value on the canvas (docs/promises/canvas.yaml, VB-1 and VB-2; agreed
2026-12-29): it stays beside its hole while the canvas, the window or the block moves, hides while the hole is out of
view, and closes, changing nothing, with Esc wherever the focus is and with a click anywhere on the canvas. Through the
real editor window, with mouse and key events; where the box is, is measured on the screen, in pixels.

A click here is a press and a release at the same spot: a drag of the block, or of the canvas, keeps the box open."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QContextMenuEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit  # noqa: E402

from taskloom.editor.canvas import HEADER_H, NODE_W  # noqa: E402
from tests.mouse import double_click_at  # noqa: E402
from tests.test_canvas_hand_and_view import AsItWas, drag, near, on_canvas  # noqa: E402
from tests.test_find_bar import open_find  # noqa: E402
from tests.test_loop_container import inside  # noqa: E402
from tests.test_paths_editor_editing import clean, field, menu  # noqa: E402
from tests.test_typed_values import python, typed  # noqa: E402
from tests.test_typed_values_editor import (BOX, ERROR_TEXT, VALUE_FIELD, at, box_for, check_beside,  # noqa: E402
                                            click_block, fill_in, filter_flow, key, open_box, open_in, ours, part,
                                            put_hole_at, saved_values, screen_rect, settle, type_into, zoom)
from tests.test_zoom import wheel  # noqa: E402
from tests.test_zoom_panes import IN, fit, focus_on, make_room, pointer_over, press  # noqa: E402

ESC = (Qt.Key_Escape, Qt.NoModifier)


# --- the flow and its box ---------------------------------------------------------------------------------------------

def open_flow(win, folder, wide=False):
    """start -> load -> filter, whose hole threshold holds the int 10; under them the Loop `each` with `work` inside it,
    whose hole limit holds nothing. `wide`: the panels beside and below the canvas are hidden, so that all of the flow
    shows at 80 %."""
    more = {"each": {"type": "logic.loop", **at(-100, 260)},
            "work": inside("each", {**python(["item", "limit"], "output = item"), **at(100, 370)})}
    flow, _ = filter_flow(folder, {"threshold": typed("int", 10)}, more, ["load.rows -> each.items",
                                                                        "each.item -> work.item"])
    if wide:
        for panel in (win.blocks_dock, win.inspector, win.output):
            panel.hide()
    return open_in(win, flow)


def typing(qtbot, win, tab, block="filter", hole="threshold", centre=True):
    """The hole's box, opened with a double-click, with 25 typed in it and not kept yet."""
    box = box_for(qtbot, win, tab, block, hole, centre)
    fill_in(box, "int", "25")
    return box


def typed_text(win) -> str | None:
    """What the open box holds (None: no box shows)."""
    box = open_box(win)
    return part(box, QLineEdit, VALUE_FIELD).text() if box is not None else None


def beside(win, tab, what: str, block="filter", hole="threshold"):
    """The box still shows, beside its hole as on the screen now, with what you typed."""
    settle()
    assert typed_text(win) == "25", f"after {what} the box shows {typed_text(win)!r} (None: no box)"
    check_beside(tab, open_box(win), block, hole)


def hole_at(tab, block="filter", hole="threshold") -> QPoint:
    """The hole on the canvas, in pixels."""
    return tab.view.mapFromScene(tab.scene.nodes[block].ports[(hole, False)].scenePos())


def title(tab, block) -> QPoint:
    """A pixel of the block's title that shows (the box may cover a part of it)."""
    node = tab.scene.nodes[block]
    points = [tab.view.mapFromScene(node.mapToScene(QPointF(x, HEADER_H / 2))) for x in range(NODE_W - 12, 40, -20)]
    viewport = tab.view.viewport()
    free = [p for p in points if viewport.rect().contains(p) and viewport.childAt(p) is None]
    assert free, f"the title of {block} does not show"
    return free[0]


# --- VB-1: beside its hole --------------------------------------------------------------------------------------------

def keys(win, tab, check):
    pointer_over(tab.view, "canvas")
    for _ in range(8):
        press(IN)
        check()


def the_wheel(win, tab, check):
    for up in (True, True, True, False, False, False, False, False):
        wheel(tab.view, up)
        check()


def the_percent_box(win, tab, check):
    for percent in (150, 60):
        zoom(tab, percent)
        check()


def the_scroll_bars(win, tab, check):
    across, down = tab.view.horizontalScrollBar(), tab.view.verticalScrollBar()
    for bar, by in ((across, 90), (down, -120), (across, -200)):
        bar.setValue(bar.value() + by)
        check()


def the_middle_button(win, tab, check):
    drag(tab, QPoint(200, 150), QPoint(40, 40), Qt.MiddleButton, look=check)


def a_drag_of_its_block(win, tab, check):
    start = title(tab, "filter")
    drag(tab, start, start + QPoint(110, 130), look=check)
    assert tab.doc.blocks["filter"]["ui"]["y"] > 100


def undo_of_a_move(win, tab, check):
    focus_on(tab.view)  # (Undo is the flow's, not that of the text you type)
    a_drag_of_its_block(win, tab, check)
    menu(win, "Undo").trigger()
    settle()
    assert tab.doc.blocks["filter"]["ui"] == {"x": 300, "y": 0}


def a_change_in_properties(win, tab, check):
    """Six more inputs above it: the block is drawn again, its hole six rows lower."""
    type_into(field(win, "Inputs"), "rows, a, b, c, d, e, f, threshold")
    settle()


WAYS = {"the zoom keys": keys, "the mouse wheel": the_wheel, "the percent box": the_percent_box,
        "the scroll bars": the_scroll_bars, "a drag with the middle button": the_middle_button,
        "a drag of its block": a_drag_of_its_block, "the undo of that drag": undo_of_a_move,
        "a change in Properties that draws the block again": a_change_in_properties}


@pytest.mark.invariant("VB-1")
@pytest.mark.parametrize("way", WAYS)
def test_the_box_stays_beside_its_hole_when_the_canvas_zooms_or_scrolls_and_its_block_moves(win, qtbot, tmp_path, way):
    """Open a hole's box and type 25. Then zoom with the keys, the wheel or the percent box, scroll, drag the canvas
    with the middle button, drag the block, undo that, or give the block more inputs in Properties: at every step the
    box is beside its hole on the screen, not over it, with what you typed; the flow's value is the one before."""
    tab = open_flow(win, tmp_path)
    if way == "the zoom keys":  # (the pointer can only be over a canvas that is on the screen)
        fit(win)
        make_room(win, "canvas")
    click_block(tab, "filter")
    zoom(tab, 100)
    size = tab.view.viewport().size()
    put_hole_at(tab, "filter", "threshold", size.width() * 3 // 4, size.height() * 5 // 8)
    typing(qtbot, win, tab, centre=False)
    before, spots = hole_at(tab), []
    beside(win, tab, "opening it")

    def check():
        spots.append(hole_at(tab))
        beside(win, tab, f"{way}, step {len(spots)}")

    WAYS[way](win, tab, check)
    beside(win, tab, way)
    spots.append(hole_at(tab))
    assert any(not near(spot, before, 20) for spot in spots), f"{way} did not move the hole: {before}, {spots}"
    assert tab.doc.blocks["filter"]["inputs"] == {"threshold": typed("int", 10)}
    clean(win)


@pytest.mark.invariant("VB-1")
def test_the_box_stays_beside_its_hole_when_the_loop_its_block_is_in_moves(win, qtbot, tmp_path):
    """Open the box of a hole of a block inside a Loop and drag the Loop by its title: the block moves with it, and the
    box with its hole."""
    tab = open_flow(win, tmp_path)
    zoom(tab, 100)
    typing(qtbot, win, tab, "work", "limit")
    before, start = hole_at(tab, "work", "limit"), title(tab, "each")
    drag(tab, start, start + QPoint(90, -70), look=lambda: beside(win, tab, "a step of the drag", "work", "limit"))
    beside(win, tab, "the drag of the Loop", "work", "limit")
    assert not near(hole_at(tab, "work", "limit"), before, 40)
    clean(win)


@pytest.mark.invariant("VB-1")
@pytest.mark.parametrize("way", ["the window", "the panels"])
def test_the_box_stays_beside_its_hole_and_in_view_when_the_canvas_changes_size(win, qtbot, tmp_path, way):
    """Open the box of a hole in the middle of the canvas, then make the window smaller, or the panels beside and below
    the canvas larger, until the box would not fit where it was; then as large as before: each time the box is wholly
    in the visible canvas, beside its hole."""
    tab = open_flow(win, tmp_path, wide=way == "the window")
    viewport = tab.view.viewport()
    large = viewport.size()
    put_hole_at(tab, "filter", "threshold", large.width() // 2, large.height() // 2)
    box = typing(qtbot, win, tab, centre=False)
    beside(win, tab, "opening it")

    def resize(smaller_by: int):
        if way == "the window":
            win.resize(1400, 940 - smaller_by)
        else:
            win.resizeDocks([win.output], [first + smaller_by], Qt.Vertical)
        settle()

    first = win.output.height()
    old = box.geometry()
    resize(large.height() - old.bottom() + 15)  # (the canvas now ends 15 px above the box's old lower edge)
    assert viewport.height() < old.bottom() and viewport.rect().contains(hole_at(tab)), (viewport.size(), old)
    beside(win, tab, f"{way} left less room")
    resize(0)
    beside(win, tab, f"{way} gave the room back")
    assert tab.doc.blocks["filter"]["inputs"] == {"threshold": typed("int", 10)}


@pytest.mark.invariant("VB-1")
@pytest.mark.parametrize("way", ["scrolling", "zooming in elsewhere", "dragging the block out"])
def test_the_box_hides_with_its_hole_and_comes_back_with_it(win, qtbot, tmp_path, way):
    """Type 25 in a hole's box, then scroll, or zoom in on another place, until the hole is out of view, or drag its
    block out over the edge: the box does not show. Bring the hole back: the box is beside it with what you typed, and
    Enter keeps it."""
    tab = open_flow(win, tmp_path)
    zoom(tab, 100)
    size = tab.view.viewport().size()
    left = size.width() // (8 if way == "zooming in elsewhere" else 3)  # (300 % of the middle leaves its sides out)
    put_hole_at(tab, "filter", "threshold", left, size.height() // 2)
    typing(qtbot, win, tab, centre=False)
    beside(win, tab, "opening it")
    down = tab.view.verticalScrollBar()
    top = down.value()

    if way == "scrolling":
        down.setValue(top + size.height() // 2 + 60)
    elif way == "zooming in elsewhere":
        zoom(tab, 300)
    else:
        start = title(tab, "filter")
        drag(tab, start, start + QPoint(0, size.height()))
    settle()
    hole = hole_at(tab)
    assert not tab.view.viewport().rect().adjusted(-40, -40, 40, 40).contains(hole), hole
    assert open_box(win) is None, f"the box shows with its hole out of view, at {hole}"

    if way == "scrolling":
        down.setValue(top)
    elif way == "zooming in elsewhere":
        zoom(tab, 100)
    else:
        down.setValue(top + size.height())
    beside(win, tab, f"{way} and back")
    key(win, open_box(win), Qt.Key_Return)
    assert open_box(win) is None
    assert saved_values(win, tab, "filter") == {"threshold": typed("int", "25")}  # (kept as it was typed)


# --- VB-2: closed, changing nothing -----------------------------------------------------------------------------------

def assert_closed(qtbot, win, tab, before: AsItWas, how: str):
    """No box shows, the flow is as it was, and the hole's box opens again with the value the flow holds."""
    settle()
    assert open_box(win) is None, f"the box is still open after {how}"
    before.check(how)
    assert open_box(win) is None, f"the box came back after {how}"
    box = box_for(qtbot, win, tab, "filter", "threshold")
    assert part(box, QLineEdit, VALUE_FIELD).text() == "10", f"what you typed was kept after {how}"
    key(win, box, Qt.Key_Escape)


@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("where", ["the box", "a field in Properties", "the canvas", "the Log", "the list of blocks"])
def test_esc_closes_the_box_wherever_the_focus_is(win, qtbot, tmp_path, where):
    """Type 25 in a hole's box, click into Properties, the canvas's zoom, the Log or the list of blocks (or stay in the
    box) and press Esc: the box closes and the flow keeps the value before."""
    tab = open_flow(win, tmp_path)
    before = AsItWas(win, tab)
    click_block(tab, "filter")
    win.bottom_tabs.setCurrentWidget(win.log)
    box = typing(qtbot, win, tab)

    focus_on({"the box": lambda: part(box, QLineEdit, VALUE_FIELD),
              "a field in Properties": lambda: field(win, "Inputs"), "the canvas": lambda: tab.view,
              "the Log": lambda: win.log.text, "the list of blocks": lambda: win.palette_panel.tree}[where]())
    assert typed_text(win) == "25"
    press(ESC)

    assert_closed(qtbot, win, tab, before, f"Esc with the focus in {where}")


@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("what", ["a menu", "the find bar"])
def test_esc_closes_an_open_menu_or_find_bar_first_and_the_box_with_the_next(win, qtbot, tmp_path, what):
    """With a hole's box open, right-click a field in Properties for its menu, or open the find bar over the Log. Esc
    closes that and leaves the box; the next Esc closes the box, changing nothing."""
    tab = open_flow(win, tmp_path)
    before = AsItWas(win, tab)
    click_block(tab, "filter")
    win.bottom_tabs.setCurrentWidget(win.log)
    typing(qtbot, win, tab)
    if what == "a menu":
        edit = field(win, "Inputs")
        focus_on(edit)
        middle = edit.rect().center()
        QApplication.sendEvent(edit, QContextMenuEvent(QContextMenuEvent.Mouse, middle, edit.mapToGlobal(middle)))
        qtbot.waitUntil(lambda: QApplication.activePopupWidget() is not None, timeout=5_000)
        shown = QApplication.activePopupWidget().isVisible
    else:
        shown = open_find(win, qtbot, win.log.text).shown
    assert shown() and typed_text(win) == "25"

    press(ESC)
    assert QApplication.activePopupWidget() is None if what == "a menu" else not shown(), f"Esc left {what} open"
    assert typed_text(win) == "25", f"the Esc that closed {what} closed the box too"
    if what == "a menu":
        focus_on(edit)  # (as on a real screen once its menu is closed)
    press(ESC)
    assert_closed(qtbot, win, tab, before, f"the Esc after the one for {what}")


def click_spot(tab, what: str) -> QPoint:
    """The pixel of the canvas you click, for `what`; the box does not cover it."""
    if what in ("its own block", "another block", "a Loop's title"):
        return title(tab, {"its own block": "filter", "another block": "start", "a Loop's title": "each"}[what])
    (line,) = [e for e in tab.scene.edge_items if e.text == "start.start -> load.after"]
    return on_canvas(tab, {"the empty canvas": QPointF(600, 100), "a line": line.path().pointAtPercent(0.25),
                           "the inside of a Loop": QPointF(330, 500),
                           "another hole": tab.scene.nodes["work"].ports[("limit", False)].scenePos()}[what])


@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("what", ["the empty canvas", "its own block", "another block", "a line", "another hole",
                                  "a Loop's title", "the inside of a Loop"])
def test_a_click_anywhere_on_the_canvas_closes_the_box(win, qtbot, tmp_path, what):
    """Type 25 in a hole's box and click the empty canvas, a block, a line, another hole or a Loop: the box closes, no
    other opens, and the flow keeps the value before."""
    tab = open_flow(win, tmp_path, wide=True)
    before = AsItWas(win, tab)
    zoom(tab, 80)
    typing(qtbot, win, tab)

    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, click_spot(tab, what))

    assert_closed(qtbot, win, tab, before, f"a click on {what}")


@pytest.mark.invariant("VB-2")
def test_a_click_on_the_canvas_closes_a_box_that_shows_an_error(win, qtbot, tmp_path):
    """Type abc for an int and press Enter: the box says why not and stays. Click the empty canvas: it closes, and the
    flow keeps the value before."""
    tab = open_flow(win, tmp_path, wide=True)
    before = AsItWas(win, tab)
    zoom(tab, 80)
    box = box_for(qtbot, win, tab, "filter", "threshold")
    fill_in(box, "int", "abc")
    key(win, box, Qt.Key_Return)
    assert open_box(win) is not None and part(box, QLabel, ERROR_TEXT).isVisible()

    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, click_spot(tab, "the empty canvas"))

    assert_closed(qtbot, win, tab, before, "a click outside a box with an error")


@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("how", ["Esc", "a click"])
def test_a_box_hidden_with_its_hole_closes_too_and_does_not_come_back(win, qtbot, tmp_path, how):
    """Type 25 in a hole's box, scroll until its hole is out of view, then press Esc or click the canvas there. Scroll
    back: no box shows, and the flow keeps the value before."""
    tab = open_flow(win, tmp_path)
    before = AsItWas(win, tab)
    typing(qtbot, win, tab)
    down = tab.view.verticalScrollBar()
    top = down.value()
    down.setValue(top - 1500)
    settle()
    assert open_box(win) is None, "the box shows with its hole out of view"

    if how == "Esc":
        focus_on(tab.view)
        press(ESC)
    else:
        QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(60, 60))
    down.setValue(top)

    assert_closed(qtbot, win, tab, before, f"{how} while its hole was out of view")


@pytest.mark.invariant("VB-2")
def test_a_double_click_on_another_hole_opens_that_holes_box_and_closes_the_first(win, qtbot, tmp_path):
    """Type 25 in a hole's box, then double-click another hole: only that hole's box shows, beside it and empty; the
    first hole keeps the value before, not the 25."""
    tab = open_flow(win, tmp_path, wide=True)
    before = AsItWas(win, tab)
    zoom(tab, 80)
    typing(qtbot, win, tab)

    double_click_at(tab.view.viewport(), click_spot(tab, "another hole"))
    settle()

    boxes = [w for w in QApplication.allWidgets() if w.objectName() == BOX and w.isVisible() and ours(win, w)]
    assert len(boxes) == 1, [screen_rect(w) for w in boxes]
    check_beside(tab, boxes[0], "work", "limit")
    assert part(boxes[0], QLineEdit, VALUE_FIELD).text() == ""
    key(win, boxes[0], Qt.Key_Escape)
    assert_closed(qtbot, win, tab, before, "a double-click on another hole")


# --- the block or the flow goes away while the box is open ------------------------------------------------------------

@pytest.mark.invariant("VB-1")
def test_the_box_closes_when_undo_takes_its_block_away(win, qtbot, tmp_path):
    """Copy a block and paste it, open the box of the copy's hole and type 25. Undo takes the copy away, and the box
    with it. Redo brings the copy back as it was pasted, without a box."""
    tab = open_flow(win, tmp_path)
    before = AsItWas(win, tab)
    click_block(tab, "filter")
    focus_on(tab.view)
    menu(win, "Copy").trigger()
    menu(win, "Paste").trigger()
    settle()
    (copy,) = set(tab.doc.blocks) - set(before.data["blocks"])
    typing(qtbot, win, tab, copy, "threshold")
    focus_on(tab.view)  # (Undo is the flow's, not that of the text you type)

    menu(win, "Undo").trigger()
    settle()
    assert copy not in tab.doc.blocks
    assert open_box(win) is None, "the box shows without its block"

    menu(win, "Redo").trigger()
    settle()
    assert tab.doc.blocks[copy]["inputs"] == {"threshold": typed("int", 10)}
    assert open_box(win) is None, "the box came back with the block"
    clean(win)


@pytest.mark.invariant("VB-1")
def test_the_box_closes_when_you_go_to_another_flow(win, qtbot, tmp_path):
    """Type 25 in a hole's box, go to another flow's tab and back: no box shows in either, and the flow keeps the value
    before."""
    tab = open_flow(win, tmp_path)
    before = AsItWas(win, tab)
    typing(qtbot, win, tab)

    win.new_flow()
    settle()
    assert open_box(win) is None, "the box shows over another flow"
    win.tabs.setCurrentWidget(tab)

    assert_closed(qtbot, win, tab, before, "a look at another flow")
