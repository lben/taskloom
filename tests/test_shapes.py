"""An Arrow and a Box on the canvas (docs/promises/canvas.yaml, DR-1 to DR-3, and the shapes' part of PN-2 to PN-4;
agreed 2026-12-29): put there from the list of blocks, drawn, moved, resized, changed in Properties, kept in the flow
file; they change nothing in what the flow does; a Box is behind the blocks and is grabbed by its frame. Through the
real editor window, with mouse and key events on the canvas; what is measured is the flow file as saved, and the pixels
painted.

In the flow file a shape is one of its `notes`, as a text is (so a Taskloom from before the shapes opens and runs the
flow):

    notes:
      note_2: {shape: box, x: 240, y: -80, width: 400, height: 200}
      note_3: {shape: arrow, x: 10, y: 20, width: 180, height: -120, heads: both, color: '#ff8c00', thickness: 3,
               dashed: true}

- shape: box or arrow.
- x, y: a Box's top left corner, or where an arrow starts. width, height: a Box's size, or how far right and down of its
  start an arrow ends, where its head is (negative: left, up). Whole numbers.
- heads (an arrow's): one, both or none. color: '#rrggbb'. thickness: 1 to 20 (px). dashed: true. Each is left out while
  it is the default: one, a colour that follows the theme, the usual thickness, not dashed.

What else the implementation gives (the approved pictures: notes stage-08d-mockup/5-annotations.png and
6-annotations-dark.png):
- the group "Annotations", the last of the list of blocks, with the rows Text, Arrow and Box;
- Properties of a shape: its heading is Arrow or Box; the rows Heads (an arrow's: "One end", "Both ends",
  "None (a line)"), Colour (a colour button as the Table Stylizer's) and Thickness (a number), and the tick Dashed; what
  is written wrongly by hand is said in the red line there, as for a block;
- a selected shape shows a handle, HANDLE px wide, at each corner of a Box, just outside it, or at both ends of an
  arrow."""

import contextlib
import copy
import os
import re
import sqlite3

import numpy as np
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QHelpEvent, QImage, QKeySequence, QTextDocument  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QToolTip  # noqa: E402

from taskloom.editor.canvas import HANDLE, HEADER_H  # noqa: E402
from tests.test_canvas_hand_and_view import (ADD_TEXT, PASTE, AsItWas, assert_view, click_fit, drag,  # noqa: E402
                                             dragged, hand, look_at, on_canvas, rewrite, view_of)
from tests.test_editor import drag_port_to_port  # noqa: E402
from tests.test_history_list_scheduled import scheduler_service  # noqa: E402
from tests.test_inspect_mermaid import contrast  # noqa: E402
from tests.test_loop_container import inside  # noqa: E402
from tests.test_paths_editor_editing import (clean, drag_over_and_drop, dragged_from_the_tree,  # noqa: E402
                                             error_shown, field, flow_file, menu, saved, taskloom)
from tests.test_paths_editor_editing import right_click as menu_at  # noqa: E402
from tests.test_paste_at_cursor import ctrl_v  # noqa: E402
from tests.test_rerun_carries_on import RUN_ONLY, run_now  # noqa: E402
from tests.test_rerun_carries_on import choose as choose_in_menu  # noqa: E402
from tests.test_table_stylizer_editor import pick_colour  # noqa: E402
from tests.test_theme import HINT, as_found  # noqa: E402
from tests.test_theme import choose as choose_theme  # noqa: E402
from tests.test_typed_values_editor import at, box_for, python, settle  # noqa: E402

assert as_found  # (a fixture these tests use)

SPOT = QPointF(430, 180)  # the flow's spot in the middle of the canvas, unless a test says otherwise
ORANGE, BLUE = "#ff8c00", "#0070c0"  # two of the colours the colour button lists
WHERE = ("x", "y", "width", "height")


# --- the flows --------------------------------------------------------------------------------------------------------

def box(x, y, width, height, **look) -> dict:
    return {"shape": "box", "x": x, "y": y, "width": width, "height": height, **look}


def arrow(x, y, width, height, **look) -> dict:
    return {"shape": "arrow", "x": x, "y": y, "width": width, "height": height, **look}


FULL = {"arrow": arrow(100, 330, 180, -90, heads="both", color=ORANGE, thickness=3, dashed=True),
        "box": box(380, 230, 260, 130, color=BLUE, thickness=4, dashed=True)}  # (with all that can be set)
PLAIN = {"arrow": arrow(100, 240, 180, 90), "box": box(380, 230, 260, 130)}


def orders(folder, notes: dict | None = None, name: str = "nightly.yaml"):
    """start -> load -> filter in a row (its hole threshold has no line), and `notes` under them."""
    folder.mkdir(exist_ok=True)
    blocks = {"start": {"type": "trigger.manual", **at(0, 0)},
              "load": {**python([], "output = [1, 2, 3]"), **at(260, 0)},
              "filter": {**python(["rows", "threshold"], "output = rows"), **at(560, 0)}}
    return flow_file(folder / name, blocks, ["start.start -> load.after", "load.output -> filter.rows"],
                     **({"notes": copy.deepcopy(notes)} if notes else {}))


def show(win, flow, spot: QPointF = SPOT, percent: int = 100):
    """The flow opened in a wide window with its `spot` in the middle of the canvas, nothing selected."""
    win.resize(2300, 1000)
    win.output.hide()
    tab = win.open_flow(flow)
    settle()
    look_at(tab, percent, spot)
    return tab


def whole(win, tab) -> dict:
    """The flow file after a Save."""
    assert win.current is tab
    menu(win, "Save").trigger()
    settle()
    return saved(tab.doc.path)


def shapes(win, tab) -> dict[str, dict]:
    """The shapes in the flow file after a Save, by id."""
    return {i: note for i, note in (whole(win, tab).get("notes") or {}).items() if "shape" in note}


def the_shape(win, tab) -> dict:
    found = shapes(win, tab)
    assert len(found) == 1, f"{len(found)} shapes in the flow file, not one: {found}"
    return next(iter(found.values()))


def assert_where(note: dict, x, y, width, height, by: int = 1):
    """The shape in the flow file is there, in whole numbers, to within `by`."""
    now = {key: note[key] for key in WHERE}
    assert all(type(value) is int for value in now.values()), f"not whole numbers: {now}"
    assert all(abs(now[key] - value) <= by for key, value in zip(WHERE, (x, y, width, height))), (
        f"{now}, not {(x, y, width, height)}")


def moved(note: dict, by: QPoint) -> dict:
    return {**note, "x": note["x"] + by.x(), "y": note["y"] + by.y()}


def one_step(win, tab, before: dict, what: str) -> dict:
    """Undo takes `what` back in one step and Redo does it again, as the flow file has it; what it is now."""
    after = whole(win, tab)
    assert after != before, f"{what} changed nothing in the flow file"
    menu(win, "Undo").trigger()
    settle()
    assert whole(win, tab) == before, f"one Undo did not take all of it back: {what}"
    menu(win, "Redo").trigger()
    settle()
    assert whole(win, tab) == after, f"Redo did not do it again: {what}"
    return after


# --- the mouse, and what Properties shows ----------------------------------------------------------------------------

def click(tab, spot: QPointF, keys=Qt.NoModifier):
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, keys, on_canvas(tab, spot))
    settle()


def pull(tab, spot: QPointF, by: QPoint):
    """Drag with the left button from the flow's `spot` by so many pixels of the screen."""
    a = on_canvas(tab, spot)
    drag(tab, a, a + by)


def press_key(tab, key):
    tab.view.setFocus()
    QTest.keyClick(tab.view, key)
    settle()


def title_of(tab, block: str) -> QPointF:
    rect = tab.scene.nodes[block].drawn_rect()
    return QPointF(rect.center().x(), rect.top() + HEADER_H / 2)


def line(tab, text: str) -> QPointF:
    """The middle of a line between two blocks."""
    (edge,) = [e for e in tab.scene.edge_items if e.text == text]
    return edge.path().pointAtPercent(0.5)


def side(note: dict, which: str = "top") -> QPointF:
    """The middle of a side of the Box's frame."""
    x, y, width, height = (note[key] for key in WHERE)
    return {"top": QPointF(x + width / 2, y), "bottom": QPointF(x + width / 2, y + height),
            "left": QPointF(x, y + height / 2), "right": QPointF(x + width, y + height / 2)}[which]


def grab(note: dict) -> QPointF:
    """Where you press to grab the shape: the top side of a Box, the middle of an arrow."""
    if note["shape"] == "box":
        return side(note)
    return QPointF(note["x"] + note["width"] / 2, note["y"] + note["height"] / 2)


HANDLES = {"box": ["top left", "top right", "bottom left", "bottom right"], "arrow": ["start", "end"]}


def handle(note: dict, which: str) -> QPointF:
    """Where you press to grab a handle of the shape while it is selected: just past that corner or end."""
    x, y, width, height = (note[key] for key in WHERE)
    if note["shape"] == "box":
        right, bottom = "right" in which, "bottom" in which
        return QPointF(x + width * right + (3 if right else -3), y + height * bottom + (3 if bottom else -3))
    along = QPointF(width, height) / (width ** 2 + height ** 2) ** 0.5
    return QPointF(x, y) - along * 5 if which == "start" else QPointF(x + width, y + height) + along * 5


def about(win) -> set[str]:
    """What Properties says: the first line of each text in it, e.g. its heading Box, or a row's Colour."""
    said = set()
    for label in win.properties.widget().findChildren(QLabel):
        text = QTextDocument()
        text.setHtml(label.text())
        said.add(text.toPlainText().split("\n")[0].strip())
    return said


def assert_selected(win, note: dict):
    """The shape is the one thing selected: Properties shows it."""
    title = note["shape"].capitalize()
    assert title in about(win), f"a click on the {title} did not select it: Properties shows {sorted(about(win))}"


def select(win, tab, note: dict):
    click(tab, grab(note))
    assert_selected(win, note)


def row(win, title: str):
    """The row `title` of the list of blocks."""
    found = win.palette_panel.tree.findItems(title, Qt.MatchExactly | Qt.MatchRecursive)
    assert len(found) == 1, f"{len(found)} rows called {title} in the list of blocks"
    return found[0]


def put(win, tab, title: str, spot: QPointF | None):
    """Drag the row from the list of blocks to the flow's `spot`, or (None) double-click it."""
    tree, item = win.palette_panel.tree, row(win, title)
    if spot is not None:
        assert item.flags() & Qt.ItemIsDragEnabled
        assert drag_over_and_drop(tab, dragged_from_the_tree(item), on_canvas(tab, spot))
        return
    tree.scrollToItem(item)
    settle()
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier, tree.visualItemRect(item).center())
    QTest.mouseDClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier, tree.visualItemRect(item).center())
    settle()


# --- what is painted -------------------------------------------------------------------------------------------------

def picture(win, tab) -> np.ndarray:
    """The pixels of the canvas, a colour (0xffrrggbb) each."""
    win.tabs.setCurrentWidget(tab)
    settle()
    image = tab.view.viewport().grab().toImage().convertToFormat(QImage.Format_RGB32)
    return np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.bytesPerLine() // 4).copy()


def ink(win, tab, bare) -> np.ndarray:
    """What the shapes of `tab` paint at 100 %: the pixels that are not as in `bare`, the same flow without them,
    scrolled to the same place; x and y in the flow, and the colour, a line each."""
    now, corner = picture(win, tab), tab.view.mapToScene(QPoint(0, 0))
    win.tabs.setCurrentWidget(bare)
    settle()
    away = bare.view.mapFromScene(corner)
    for bar, by in ((bare.view.horizontalScrollBar(), away.x()), (bare.view.verticalScrollBar(), away.y())):
        bar.setValue(bar.value() + by)
    without = picture(win, bare)
    assert bare.view.mapToScene(QPoint(0, 0)) == corner and round(100 * tab.view.transform().m11()) == 100
    height, width = np.minimum(now.shape, without.shape)  # (Properties can be wider for one of them)
    ys, xs = np.nonzero(now[:height, :width] != without[:height, :width])
    return np.column_stack([xs + round(corner.x()), ys + round(corner.y()), now[ys, xs]])


def painted(inked: np.ndarray, left, top, right, bottom) -> np.ndarray:
    """The part of the ink in that rectangle of the flow (its sides belong to it)."""
    x, y = inked[:, 0], inked[:, 1]
    return inked[(x >= left) & (x <= right) & (y >= top) & (y <= bottom)]


def span(inked: np.ndarray) -> tuple[int, int]:
    """How wide and how high what is painted is."""
    return (0, 0) if not len(inked) else tuple(int(v) for v in np.ptp(inked[:, :2], axis=0) + 1)


def nearest(inked: np.ndarray) -> QPointF:
    """The painted spot nearest to the middle of it all: of a Box, on its nearest side; of an arrow, on its line."""
    spots = inked[:, :2]
    away = np.abs(spots - (spots.min(axis=0) + spots.max(axis=0)) / 2).sum(axis=1)
    return QPointF(*(float(v) for v in spots[away.argmin()]))


def with_and_without(win, folder, notes: dict):
    """The flow with these shapes and the same flow without, open at the same place; the first is the one shown."""
    bare = show(win, orders(folder, name="bare.yaml"))
    return show(win, orders(folder, notes)), bare


def assert_all_in_view(tab, notes: list[dict]):
    """The shapes are wholly in the visible canvas, at 100 % at most and no smaller than it takes."""
    canvas, percent = tab.view.viewport().rect(), 100 * tab.view.transform().m11()
    rects = [tab.view.mapFromScene(QRectF(*(note[key] for key in WHERE)).normalized()).boundingRect() for note in notes]
    for note, rect in zip(notes, rects):
        assert canvas.contains(rect), f"at {percent:.0f} %, {note} is at {rect} of {canvas}"
    assert percent <= 100.01


# --- DR-1: the group, and putting them there -------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
def test_the_list_of_blocks_ends_with_the_annotations_text_arrow_and_box(win):
    """The last group of the list is called Annotations, says it has 3, and has Text, Arrow and Box; no group is
    called Notes. Arrow and Box have an icon and can be dragged, and pointing at them says that they do not run."""
    tree = win.palette_panel.tree
    groups = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    names = [re.sub(r"\s+", " ", group.text(0)) for group in groups]
    assert names[-1] == "Annotations (3)"
    assert not any(name.startswith("Notes") for name in names)
    assert [groups[-1].child(i).text(0) for i in range(groups[-1].childCount())] == ["Text", "Arrow", "Box"]
    for title in ("Arrow", "Box"):
        item = row(win, title)
        assert not item.icon(0).isNull() and item.flags() & Qt.ItemIsDragEnabled
        assert "does not run" in item.toolTip(0), item.toolTip(0)


def help_card(win, title: str) -> list[str]:
    """Rest the mouse on the row `title` of the list of blocks: the lines of the card that shows."""
    tree, item = win.palette_panel.tree, row(win, title)
    tree.scrollToItem(item)
    settle()
    QToolTip.hideText()
    spot = tree.visualItemRect(item).center()
    QApplication.sendEvent(tree.viewport(), QHelpEvent(QEvent.ToolTip, spot, tree.viewport().mapToGlobal(spot)))
    assert QToolTip.isVisible(), f"the mouse rests on {title} and no card shows"
    text = QTextDocument()
    text.setHtml(QToolTip.text())
    QToolTip.hideText()
    return text.toPlainText().split("\n")


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("title, what_for, grab_it_by", [("Arrow", "to point at something", "its ends"),
                                                         ("Box", "to go around some blocks", "its corners")])
def test_the_card_of_an_arrow_and_a_box_says_what_they_are_for_and_what_you_can_change(
        win, tmp_path, title, what_for, grab_it_by):
    """Rest the mouse on Arrow (Box) in the list of blocks: a card with its name says that it goes on the canvas, what
    for, that it does not run, and what to drag. What the card says Properties has is there once you put one on the
    canvas: the colour and the thickness, and the heads of an arrow only."""
    tab = show(win, orders(tmp_path))
    name, *lines = help_card(win, title)
    card = " ".join(lines)
    assert name == title
    for words in ("on the canvas", what_for, "It does not run", f"Drag {grab_it_by}"):
        assert words in card, f"the card of {title} does not say {words!r}: {card}"

    put(win, tab, title, QPointF(420, 260))
    rows = {"Heads", "Colour", "Thickness"}
    assert {name for name in rows if name.lower() in card} == rows & about(win), card
    clean(win)


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("how", ["double-clicked", "dragged"])
@pytest.mark.parametrize("title", ["Arrow", "Box"])
def test_an_arrow_and_a_box_are_put_on_the_canvas_from_the_list(win, tmp_path, title, how):
    """Double-click Arrow (Box) in the list, or drag it onto the canvas: it is there, wholly in view, where you
    dropped it, selected, and in the flow file under `notes` with its place and size only. The rest of the flow file
    is as it was, so a Taskloom from before the shapes opens and runs it. One Undo takes it away; Redo brings it
    back as it was."""
    tab = show(win, orders(tmp_path, {"note_1": {"text": "Nightly orders", "x": 0, "y": -70}}))
    before, spot = whole(win, tab), QPointF(420, 260)
    put(win, tab, title, spot if how == "dragged" else None)

    note = the_shape(win, tab)
    assert set(note) == {"shape", *WHERE} and note["shape"] == title.lower(), note
    assert all(type(note[key]) is int for key in WHERE), note
    there = QRectF(*(note[key] for key in WHERE)).normalized()
    assert max(there.width(), there.height()) >= 40, note
    assert_all_in_view(tab, [note])
    if how == "dragged":
        assert there.adjusted(-5, -5, 5, 5).contains(spot), f"dropped at {spot}, it is at {note}"
    assert_selected(win, note)

    after = one_step(win, tab, before, f"{title} {how}")
    assert after.pop("notes").items() >= before.pop("notes").items()
    assert after == before, "more than its notes changed in the flow file"
    click(tab, QPointF(420, 480))
    select(win, tab, note)


@pytest.mark.invariant("DR-1")
def test_shapes_come_back_the_same_when_the_flow_is_saved_closed_and_opened_again(win, tmp_path):
    """A flow with an arrow and a Box as they come, and an arrow and a Box with everything set. Saved, closed and
    opened again, the file has the same shapes, key for key, and the canvas shows the same, in the colours
    chosen."""
    notes = {**{f"note_{n}": moved(note, QPoint(0, 180)) for n, note in enumerate(PLAIN.values(), 2)},
             "note_4": FULL["arrow"], "note_5": FULL["box"]}
    tab, bare = with_and_without(win, tmp_path, notes)
    first = ink(win, tab, bare)
    for colour in (ORANGE, BLUE):
        assert QColor(colour).rgb() in first[:, 2], f"nothing on the canvas is {colour}"

    win.tabs.setCurrentWidget(tab)
    assert whole(win, tab)["notes"] == notes
    assert win.close_tab(tab)
    tab = show(win, tmp_path / "nightly.yaml")
    assert np.array_equal(ink(win, tab, bare), first), "the shapes do not look as before"


# --- DR-1: how they look ---------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
def test_a_box_is_a_frame_with_rounded_corners_and_nothing_painted_in_it(win, tmp_path):
    """A Box: a frame along its four sides in its colour, as thick as its thickness says, whose corners are rounded;
    nothing is painted inside it or around it."""
    note = box(300, 200, 240, 160, color=BLUE, thickness=6)
    frame = ink(win, *with_and_without(win, tmp_path, {"note_1": note}))
    for which in ("top", "bottom", "left", "right"):
        spot = side(note, which).toPoint()
        assert QColor(BLUE).rgb() in painted(frame, spot.x() - 1, spot.y() - 1, spot.x() + 1, spot.y() + 1)[:, 2], which
    assert 5 <= len(painted(frame, 420, 180, 420, 220)) <= 8, "not 6 px thick"
    for x, y in ((300, 200), (540, 200), (300, 360), (540, 360)):
        assert not len(painted(frame, x - 1, y - 1, x + 1, y + 1)), f"the corner at {x},{y} is not rounded"
    assert not len(painted(frame, 330, 230, 510, 330)), "something is painted inside the Box"
    assert len(painted(frame, 294, 194, 546, 366)) == len(frame), "something is painted around the Box"


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("heads, at_start, at_end",
                         [("one", False, True), ("both", True, True), ("none", False, False)])
def test_an_arrow_has_its_heads_where_heads_says(win, tmp_path, heads, at_start, at_end):
    """An arrow from left to right: a line, wider at its right end (one head, as it comes), at both ends, or at none
    (a line)."""
    note = arrow(300, 300, 240, 0, **({} if heads == "one" else {"heads": heads}), thickness=2)
    drawn = ink(win, *with_and_without(win, tmp_path, {"note_1": note}))

    def widest(left, right) -> int:
        return max(len(painted(drawn, x, 250, x, 350)) for x in range(left, right + 1))

    assert 1 <= widest(400, 440) <= 4, "its line is not 2 px thick"
    for where, ends, headed in (("start", (299, 325), at_start), ("end", (515, 541), at_end)):
        assert (widest(*ends) >= 7) == headed, f"heads: {heads}: {widest(*ends)} px high at its {where}"


@pytest.mark.invariant("DR-1")
def test_a_dashed_line_has_gaps_and_a_thicker_one_is_thicker(win, tmp_path):
    """Two arrows as they come but for their dashes: one has gaps along its line, the other none. One with thickness
    12 is 12 px thick."""
    drawn = ink(win, *with_and_without(win, tmp_path, {
        "note_1": arrow(300, 200, 300, 0), "note_2": arrow(300, 260, 300, 0, dashed=True),
        "note_3": arrow(300, 340, 300, 0, thickness=12)}))

    def heights(y) -> list[int]:
        return [len(painted(drawn, x, y - 20, x, y + 20)) for x in range(360, 521)]

    assert min(heights(200)) >= 1, "the line that is not dashed has gaps"
    assert min(heights(260)) == 0 < max(heights(260)), "the dashed line has no gaps"
    assert 11 <= min(heights(340)) <= max(heights(340)) <= 14, "not 12 px thick"


@pytest.mark.invariant("DR-1")
@pytest.mark.usefixtures(as_found.__name__)
def test_shapes_stay_readable_when_the_theme_changes(win, tmp_path):
    """A flow with an arrow and a Box as they come and a Box with a colour chosen. In the light theme and, as soon
    as you choose it with the flow open, in the dark one, the first two stand out from the canvas; the chosen colour
    stays."""
    tab, bare = with_and_without(win, tmp_path, {
        "note_1": PLAIN["arrow"], "note_2": PLAIN["box"], "note_3": box(380, 400, 260, 60, color="#9c5700")})
    for theme in ("Light", "Dark", "Light"):
        choose_theme(win, theme)
        drawn = ink(win, tab, bare)
        colours, counts = np.unique(picture(win, bare), return_counts=True)
        canvas = QColor.fromRgb(int(colours[counts.argmax()]))
        for what, rect in (("arrow", (95, 235, 285, 335)), ("Box", (375, 225, 645, 365))):
            colours = np.unique(painted(drawn, *rect)[:, 2])
            best = max((contrast(QColor.fromRgb(int(c)), canvas) for c in colours), default=0)
            assert best >= HINT, f"{theme}: the {what} hardly shows on the canvas {canvas.name()} ({best:.1f}:1)"
        assert QColor("#9c5700").rgb() in painted(drawn, 375, 395, 645, 465)[:, 2], f"{theme}: not the colour chosen"


@pytest.mark.invariant("DR-1")
@pytest.mark.usefixtures(as_found.__name__)
@pytest.mark.parametrize("what", ["arrow", "box", "text", "block", "Loop", "line"])
def test_what_is_selected_stands_out_in_both_themes(win, tmp_path, what):
    """Each handle of a selected arrow or Box stands out from the canvas at 3:1 or more in the light theme and, as soon
    as you choose it, in the dark one. So does what a selected text, block, Loop or line is marked with."""
    boxes = {"inner": BOXED["inner"]}
    bare = show(win, yard(tmp_path, "bare.yaml", boxes))
    tab = show(win, yard(tmp_path, "nightly.yaml", boxes))
    notes = {"arrow": tab.doc.notes["note_2"], "box": tab.doc.notes["inner"]}
    click(tab, grab(notes[what]) if what in notes else {
        "text": lambda: tab.scene.note_items["note_1"].sceneBoundingRect().center(),
        "block": lambda: title_of(tab, "load"), "Loop": lambda: title_of(tab, "each"),
        "line": lambda: line(tab, "load.output -> filter.rows")}[what]())
    for theme in ("Light", "Dark"):
        choose_theme(win, theme)
        colours, counts = np.unique(picture(win, bare), return_counts=True)
        canvas = QColor.fromRgb(int(colours[counts.argmax()]))
        marks, least = {what: ink(win, tab, bare)}, 100  # what is painted only while it is selected
        if what in notes:
            spots = {which: handle(notes[what], which) for which in HANDLES[what]}
            marks = {which: painted(marks[what], at.x() - 1.5, at.y() - 1.5, at.x() + 1.5, at.y() + 1.5)
                     for which, at in spots.items()}
            least = 9
        for mark, inked in marks.items():
            # The colours it is filled with: not the few where its smooth sides, or the lines it crosses, mix with it.
            filled = [QColor.fromRgb(int(c)) for c, n in zip(*np.unique(inked[:, 2], return_counts=True)) if n >= least]
            assert filled, f"{theme}: nothing is painted for the {mark}"
            best, colour = max((contrast(c, canvas), c.name()) for c in filled)
            assert best >= HINT, f"{theme}: {mark}: {colour} on the canvas {canvas.name()} ({best:.2f}:1)"


# --- DR-1: Properties ------------------------------------------------------------------------------------------------

def set_look(win, label: str, value):
    """Change a shape in Properties as you would: pick from the list, pick the colour (None: the list's Back to…),
    type the number and Enter, tick or untick."""
    if label == "Dashed":
        (tick,) = [b for b in win.properties.widget().findChildren(QCheckBox) if b.text() == "Dashed"]
        assert tick.isChecked() != value
        tick.click()
    elif label == "Heads":
        heads = field(win, "Heads")
        assert [heads.itemText(i) for i in range(heads.count())] == ["One end", "Both ends", "None (a line)"]
        heads.setCurrentIndex(heads.findText(value))
        heads.activated.emit(heads.currentIndex())
    elif label == "Thickness":
        number = field(win, "Thickness")
        assert (number.minimum(), number.maximum()) == (1, 20)
        number.setFocus()
        number.selectAll()
        QTest.keyClicks(number, str(value))
        QTest.keyClick(number, Qt.Key_Return)
    else:
        button = field(win, "Colour")
        back = next(a.text() for a in button.menu().actions() if a.text().startswith("Back to"))
        pick_colour(button, value or back)
    settle()


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind, label, value, key, written, usual", [
    ("arrow", "Heads", "Both ends", "heads", "both", "One end"),
    ("arrow", "Heads", "None (a line)", "heads", "none", "One end"),
    ("arrow", "Colour", ORANGE, "color", ORANGE, None), ("box", "Colour", BLUE, "color", BLUE, None),
    ("arrow", "Thickness", 9, "thickness", 9, "as it came"), ("box", "Thickness", 9, "thickness", 9, "as it came"),
    ("arrow", "Dashed", True, "dashed", True, False), ("box", "Dashed", True, "dashed", True, False)])
def test_properties_changes_a_shapes_look(win, tmp_path, kind, label, value, key, written, usual):
    """Click an arrow (a Box) as it comes and change its heads, colour, thickness or dashes in Properties: it looks
    different, and the flow file has that one more setting; one Undo takes it back and Redo sets it again. Set back
    to what it was, the setting is gone from the file."""
    note = PLAIN[kind]
    tab, bare = with_and_without(win, tmp_path, {"note_1": note})
    first = ink(win, tab, bare)
    win.tabs.setCurrentWidget(tab)
    before = whole(win, tab)
    select(win, tab, note)
    assert ("Heads" in about(win)) == (kind == "arrow")
    usual = field(win, "Thickness").value() if usual == "as it came" else usual

    set_look(win, label, value)
    assert the_shape(win, tab) == {**note, key: written}
    one_step(win, tab, before, f"{label}: {value}")
    tab.scene.clearSelection()
    assert not np.array_equal(ink(win, tab, bare), first), f"it looks the same with {label}: {value}"

    win.tabs.setCurrentWidget(tab)
    select(win, tab, note)
    set_look(win, label, usual)
    assert the_shape(win, tab) == note


# --- DR-1: moving and resizing ---------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind", ["arrow", "box"])
def test_a_drag_moves_a_shape_and_leaves_the_rest_where_it_is(win, tmp_path, kind):
    """Drag an arrow by its line, or a Box by its frame, without selecting it first: it is where you dropped it, as
    large and as it looked; nothing else moved. One Undo takes it back, Redo moves it again."""
    tab = show(win, orders(tmp_path, FULL))
    before = whole(win, tab)
    pull(tab, grab(FULL[kind]), QPoint(70, 45))
    after = one_step(win, tab, before, "the drag")
    assert after == {**before, "notes": {**FULL, kind: moved(FULL[kind], QPoint(70, 45))}}
    assert_selected(win, FULL[kind])


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind, which", [(kind, which) for kind, all_of_it in HANDLES.items() for which in all_of_it])
def test_each_handle_resizes_a_shape_and_leaves_the_opposite_one_where_it_is(win, tmp_path, kind, which):
    """Select a Box and drag each corner; select an arrow and drag each end: that corner or end is where you let go,
    the opposite one stays, and nothing else in the file changes. One Undo takes it back, Redo does it again."""
    note, by = FULL[kind], QPoint(-40, 35)
    tab = show(win, orders(tmp_path, {kind: note}))
    before = whole(win, tab)
    select(win, tab, note)
    pull(tab, handle(note, which), by)

    x, y, width, height = (note[key] for key in WHERE)
    if which in ("start", "top left", "bottom left"):
        x, width = x + by.x(), width - by.x()
    else:
        width += by.x()
    if which in ("start", "top left", "top right"):
        y, height = y + by.y(), height - by.y()
    else:
        height += by.y()
    after = one_step(win, tab, before, f"the drag of its {which}")
    now = after["notes"].pop(kind)
    assert_where(now, x, y, width, height, by=7)  # (you press a few px beside the corner)
    for at_first, key, size in (("left", "x", "width"), ("top", "y", "height")):  # (the opposite one, exactly)
        pulled = which == "start" or at_first in which
        was, stays = ((n[key] + n[size] * pulled) for n in (note, now))
        assert abs(was - stays) <= 1, f"the opposite one moved: {note} -> {now}"
    assert {k: v for k, v in now.items() if k not in WHERE} == {k: v for k, v in note.items() if k not in WHERE}
    before["notes"].pop(kind)
    assert after == before


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("beyond", [0, 60], ids=["onto the opposite one", "past the opposite one"])
@pytest.mark.parametrize("kind", ["arrow", "box"])
def test_a_shape_dragged_to_nothing_keeps_a_size_you_can_grab(win, tmp_path, kind, beyond):
    """Drag the end of an arrow onto its start, or a corner of a Box onto the opposite one: it does not become
    nothing, but small, and you can still click it, move it and drag it larger again. A corner dragged past the
    opposite one leaves a Box with a size too."""
    note = {**PLAIN[kind], "thickness": 2}
    tab, bare = with_and_without(win, tmp_path, {kind: note})
    win.tabs.setCurrentWidget(tab)
    select(win, tab, note)
    which = HANDLES[kind][-1]
    past = QPoint(beyond, beyond)
    if kind == "arrow":  # (an arrow turned round is an arrow: only one of no length is too small)
        past = QPoint(0, 0)
    pull(tab, handle(note, which), -QPoint(note["width"], note["height"]) - past)

    small = the_shape(win, tab)
    size = [abs(small["width"]), abs(small["height"])]
    if kind == "box":
        assert small["width"] > 0 and small["height"] > 0, small
    assert (min if kind == "box" else max)(size) >= HANDLE, f"too small to grab: {small}"
    assert max(size) <= 60 + beyond, f"it did not become small: {small}"

    tab.scene.clearSelection()
    spot = nearest(ink(win, tab, bare))
    win.tabs.setCurrentWidget(tab)
    pull(tab, spot, QPoint(80, 40))
    assert_selected(win, note)
    assert the_shape(win, tab) == moved(small, QPoint(80, 40))
    pull(tab, handle(moved(small, QPoint(80, 40)), which), QPoint(90, 70))
    large = the_shape(win, tab)
    assert abs(large["width"]) + abs(large["height"]) > sum(size) + 60, f"dragged larger, it is {large}"


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind", ["arrow", "box"])
def test_a_shape_with_no_size_in_the_file_can_be_seen_and_grabbed(win, tmp_path, kind):
    """A flow file with an arrow of no length, or a Box with no width and height: it opens, the shape is painted, a
    click on it selects it and a drag moves it."""
    note = {**PLAIN[kind], "width": 0, "height": 0}
    tab, bare = with_and_without(win, tmp_path, {kind: note})
    drawn = ink(win, tab, bare)
    assert max(span(drawn)) >= HANDLE, f"only {span(drawn)} px of it are painted"
    win.tabs.setCurrentWidget(tab)
    click(tab, nearest(drawn))
    assert_selected(win, note)
    pull(tab, nearest(drawn), QPoint(50, 30))
    now = the_shape(win, tab)
    assert (now["x"], now["y"]) == (note["x"] + 50, note["y"] + 30)


# --- DR-1: together with blocks: move, copy, paste, delete ------------------------------------------------------------

def select_all_of_it(tab, how: str):
    """Select the blocks load and filter, the arrow and the Box of FULL (all that is in the flow)."""
    if how == "Ctrl+click":
        click(tab, title_of(tab, "load"))
        for spot in (title_of(tab, "filter"), grab(FULL["arrow"]), grab(FULL["box"])):
            click(tab, spot, Qt.ControlModifier)
    else:
        drag(tab, on_canvas(tab, QPointF(60, -60)), on_canvas(tab, QPointF(800, 420)))


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("how", ["Ctrl+click", "a rubber band"])
@pytest.mark.parametrize("what", ["move", "copy and paste", "delete"])
def test_shapes_and_blocks_selected_together_go_together(win, tmp_path, what, how):
    """Select two blocks, an arrow and a Box, each by Ctrl+click, or all with a rubber band around them. Drag one:
    all move as far. Copy and paste: a copy of each, as far from each other as they were and looking the same.
    Delete: all are gone. One Undo takes each of these back, and Redo does it again."""
    flow = orders(tmp_path, FULL)
    rewrite(flow, lambda data: (data["blocks"].pop("start"), data["edges"].pop(0)))
    tab = show(win, flow)
    before = whole(win, tab)
    select_all_of_it(tab, how)
    if what == "move":
        pull(tab, title_of(tab, "load"), QPoint(-50, 65))
    elif what == "delete":
        press_key(tab, Qt.Key_Delete)
    else:
        QTest.keySequence(tab.view, QKeySequence(QKeySequence.Copy))
        ctrl_v(win, tab)
    after = one_step(win, tab, before, what)

    def places(flow: dict, ids) -> list[dict]:
        return [thing.get("ui", thing) for thing in ({**flow["blocks"], **flow["notes"]}[i] for i in ids)]

    if what == "delete":
        assert not after["blocks"] and not after["edges"] and not after.get("notes")
        return
    if what == "move":
        assert after["edges"] == before["edges"] and after["blocks"].keys() == before["blocks"].keys()
        assert after["notes"] == {i: moved(note, QPoint(-50, 65)) for i, note in before["notes"].items()}
        for was, now in zip(places(before, before["blocks"]), places(after, before["blocks"])):
            assert (now["x"], now["y"]) == (was["x"] - 50, was["y"] + 65)
        return
    assert len(after["blocks"]) == 4 and len(after["edges"]) == 2 and len(after["notes"]) == 4
    assert {i: after["notes"][i] for i in before["notes"]} == before["notes"]  # (what was copied stays)
    copies = {note["shape"]: note for i, note in after["notes"].items() if i not in before["notes"]}
    pasted = [spec["ui"] for block, spec in after["blocks"].items() if block not in before["blocks"]]
    ui, was = min(pasted, key=lambda ui: ui["x"]), before["blocks"]["load"]["ui"]  # (load is the leftmost)
    shift = QPoint(ui["x"] - was["x"], ui["y"] - was["y"])
    assert copies == {kind: moved(note, shift) for kind, note in FULL.items()}


@pytest.mark.invariant("DR-1")
def test_a_shape_copied_into_another_flow_is_the_same_there(win, tmp_path):
    """Copy an arrow and a Box with everything set, open another flow and paste: they are in its file with the same
    size and look, as far from each other as before, and one Undo takes both away. The first flow is as it was."""
    tab = show(win, orders(tmp_path, FULL))
    before = AsItWas(win, tab)
    click(tab, grab(FULL["box"]))
    click(tab, grab(FULL["arrow"]), Qt.ControlModifier)
    QTest.keySequence(tab.view, QKeySequence(QKeySequence.Copy))
    before.check("a copy")

    other = show(win, orders(tmp_path, name="other.yaml"))
    empty = whole(win, other)
    ctrl_v(win, other)
    after = one_step(win, other, empty, "the paste")
    pasted = {note["shape"]: note for note in after["notes"].values()}
    assert len(after["notes"]) == 2 and pasted.keys() == FULL.keys()
    shift = QPoint(pasted["box"]["x"] - FULL["box"]["x"], pasted["box"]["y"] - FULL["box"]["y"])
    assert pasted == {kind: moved(note, shift) for kind, note in FULL.items()}
    click(other, QPointF(430, 480))
    click(other, grab(pasted["arrow"]))
    assert_selected(win, pasted["arrow"])


# --- DR-1: written by hand -------------------------------------------------------------------------------------------

LINES = {"box": ["shape: box", "x: 120", "y: 200", "width: 240", "height: 160"],
         "arrow": ["shape: arrow", "x: 120", "y: 200", "width: 200", "height: 120"],
         "text": ["text: Ask before you change this", "x: 120", "y: 200"]}


def by_hand(folder, name: str, lines: list[str]):
    """A flow with one block and one shape or text, its lines written as given."""
    flow = flow_file(folder / name, {"load": {**python([], "output = 1"), **at(620, 0)}})
    if lines:
        with open(flow, "a", encoding="utf-8") as f:
            f.write("notes:\n  note_1:\n" + "".join(f"    {text}\n" for text in lines))
    return flow


def with_line(kind: str, text: str) -> list[str]:
    """The shape's lines with this one, in place of the one of that key."""
    key = text.split(":")[0]
    return [line for line in LINES[kind] if not line.startswith(f"{key}:")] + [text]


def said_about(win, tab, bare) -> str:
    """Click what is painted of the shape: what the red line of Properties says ('' if nothing)."""
    drawn = ink(win, tab, bare)
    assert len(drawn), "nothing of the shape is painted"
    win.tabs.setCurrentWidget(tab)
    click(tab, nearest(drawn))
    assert about(win) & {"Arrow", "Box", "Text"}, "a click on what is painted did not select the shape"
    return re.sub(r"<[^>]*>", "", error_shown(win))


MISTAKES = [  # (the shape, the line as someone writes it, what of it the error must name)
    ("box", "x: left", "left"), ("arrow", "y: 1e30", "1e30"), ("box", "y: 1" + "0" * 400, "1000"),
    ("box", "x: .inf", "inf"), ("arrow", "height: .nan", "nan"), ("box", "width: 240px", "240px"),
    ("box", "width: 1.0e+30", "1e+30"), ("box", "height: true", "rue"), ("arrow", "width: [200, 120]", "200"),
    ("box", "color: blue-ish", "blue-ish"), ("arrow", "color: '#12'", "#12"),
    ("box", "color: #ff0000", ""),  # (without quotes YAML reads nothing: # starts a comment)
    ("arrow", "thickness: 0", "0"), ("box", "thickness: 1000", "1000"), ("box", "thickness: thick", "thick"),
    ("arrow", "heads: two", "two"), ("arrow", "heads: no", "alse"),  # (YAML reads no as false)
    ("box", "dashed: maybe", "maybe"), ("box", "shape: ellipse", "ellipse"),
    ("text", "x: .inf", "inf"), ("text", "y: left", "left"), ("text", "x: [120, 80]", "120"),
    ("text", "y: 1" + "0" * 400, "1000"), ("text", "x: 1.0e+30", "1e+30"),
    ("text", "width: wide", "wide")]


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind, text, named", MISTAKES, ids=[f"{kind}, {text}"[:30] for kind, text, _ in MISTAKES])
def test_a_shape_written_wrongly_by_hand_opens_with_the_default_there_and_says_how_to_write_it(win, tmp_path, kind,
                                                                                              text, named):
    """In the flow file, write one line of a shape wrongly: text for a number, a number past any canvas, a colour
    that is none, a word that is not one of the choices. The flow opens; the shape is painted as without that line
    (an unknown shape: as a Box); selected, Properties says in red which line is wrong, what it says, and how to
    write it, with an example that works. Saved, the file still has the line as it was written.

    The same for the place of a text on the canvas. That never worked, also before there were shapes: with a word, a
    list or a number of 400 digits there the flow did not open, and with .inf the editor froze."""
    key = text.split(":")[0]
    bare = show(win, by_hand(tmp_path, "bare.yaml", []))
    default = "shape: box" if key == "shape" else ""
    usual = show(win, by_hand(tmp_path, "usual.yaml", [line for line in with_line(kind, text) if line != text]
                              + [default] * bool(default)))
    flow = by_hand(tmp_path, "nightly.yaml", with_line(kind, text))
    written = repr(saved(flow)["notes"])
    win.hide()  # (painting a canvas without an end never ends: its size is looked at before it is painted)
    tab = show(win, flow)
    reach = tab.scene.itemsBoundingRect().getCoords()
    assert all(abs(at) < 1_000_000 for at in reach), f"the canvas goes on to {reach}: the editor would hang"
    win.show()
    settle()
    drawn = ink(win, tab, bare)
    assert len(drawn) and np.array_equal(drawn, ink(win, usual, bare)), f"not painted as without the line {text[:40]!r}"
    assert said_about(win, usual, bare) == ""

    said = said_about(win, tab, bare)
    assert key in said and named in said, f"{text[:40]!r}: {said!r}"
    assert len(said) < 400, "a value of hundreds of digits is not repeated in full"
    examples = [found.rstrip(".") for found in re.findall(rf"\b{key}: *('[^']*'|\"[^\"]*\"|[^\s,;)]+)", said)]
    examples = [found for found in examples if f"{key}: {found}" != text]
    assert examples, f"no example of how to write {key}: {said!r}"
    for n, example in enumerate(examples):
        right = show(win, by_hand(tmp_path, f"right_{n}.yaml", with_line(kind, f"{key}: {example}")))
        assert said_about(win, right, bare) == "", f"the example does not work: {key}: {example}"

    win.tabs.setCurrentWidget(tab)
    assert repr(whole(win, tab)["notes"]) == written


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("missing", [["x"], ["y"], ["width"], ["height"], ["x", "y", "width", "height"]],
                         ids=lambda keys: "no " + " ".join(keys))
@pytest.mark.parametrize("kind", ["arrow", "box"])
def test_a_shape_with_a_line_missing_in_the_file_opens_with_the_default_there(win, tmp_path, kind, missing):
    """Leave out the place or the size of a shape in the flow file: the flow opens, the shape is painted large
    enough to see, a click selects it, and a drag gives it its place."""
    bare = show(win, by_hand(tmp_path, "bare.yaml", []))
    there = [text for text in LINES[kind] if text.split(":")[0] not in missing]
    tab = show(win, by_hand(tmp_path, "nightly.yaml", there))
    drawn = ink(win, tab, bare)
    assert max(span(drawn)) >= 2 * HANDLE, f"only {span(drawn)} px of it are painted"
    said_about(win, tab, bare)
    pull(tab, nearest(drawn), QPoint(40, 30))
    now, was = the_shape(win, tab), yaml.safe_load("\n".join(LINES[kind]))
    assert now["x"] == (0 if "x" in missing else was["x"]) + 40 and now["y"] == (0 if "y" in missing else was["y"]) + 30


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("notes, named", [("notes:\n  note_1: box\n", "note_1"), ("notes:\n- shape: box\n", "notes")],
                         ids=["a shape's name alone", "a list"])
def test_notes_that_are_no_notes_do_not_keep_the_flow_from_opening(win, tmp_path, notes, named):
    """In the flow file, write only `box` for a shape, or the shapes as a list: the flow opens with its blocks, and
    the editor says what is wrong and how to write a shape. Saved, the file still has what was written."""
    flow = by_hand(tmp_path, "nightly.yaml", [])
    with open(flow, "a", encoding="utf-8") as f:
        f.write(notes)
    written = saved(flow)["notes"]
    tab = win.open_flow(flow)
    settle()
    assert list(tab.scene.nodes) == ["load"]
    said = f"{win.statusBar().currentMessage()}\n{win.log.text.toPlainText()}"
    assert named in said and "shape: box" in said.replace(notes, ""), f"the editor says only: {said!r}"
    pull(tab, title_of(tab, "load"), QPoint(30, 30))
    assert whole(win, tab)["notes"] == written


def with_notes(folder, notes: str):
    """The flow of orders(), with `notes` written by hand at its end."""
    flow = orders(folder)
    with open(flow, "a", encoding="utf-8") as f:
        f.write(notes)
    return flow


def copied(win, folder, block: str = ""):
    """Copy the arrow and the Box of another flow, with its block `block` if named."""
    tab = show(win, orders(folder, PLAIN, "other.yaml"))
    click(tab, grab(PLAIN["arrow"]))
    for spot in (grab(PLAIN["box"]), *([title_of(tab, block)] if block else [])):
        click(tab, spot, Qt.ControlModifier)
    QTest.keySequence(tab.view, QKeySequence(QKeySequence.Copy))


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("notes", ["notes:\n- shape: box\n  x: 120\n- Ask before you change this\n",
                                   "notes: Ask before you change this\n"], ids=["a list", "a text"])
def test_where_notes_is_written_wrongly_no_shape_is_added_and_you_are_told(win, tmp_path, notes):
    """The flow file has a list, or only a text, under `notes`. Double-click Arrow and Box in the list of blocks, drag
    them onto the canvas, paste both from another flow: each time the status bar says that `notes` is wrong and how to
    write it, and nothing is added: no unsaved change, nothing to undo, the same file. Pasted together with a block, the
    block comes and the same is said. `notes` in the file is what you wrote, all the time."""
    flow = with_notes(tmp_path, notes)
    written = saved(flow)["notes"]
    copied(win, tmp_path / "shapes")
    tab = show(win, flow)
    before = AsItWas(win, tab)
    assert saved(flow)["notes"] == written

    def told_after(what: str, do, *args):
        win.statusBar().clearMessage()
        do(win, tab, *args)
        said = win.statusBar().currentMessage()
        assert win.statusBar().isVisible() and "notes" in said and "shape: box" in said, f"{what}: it says {said!r}"

    for title in ("Arrow", "Box"):
        for how, spot in (("double-clicked", None), ("dragged", QPointF(420, 260))):
            told_after(f"{title} {how}", put, title, spot)
            before.check(f"{title} {how}")
    told_after("two shapes pasted", ctrl_v)
    before.check("two shapes pasted")

    copied(win, tmp_path / "with a block", "load")
    assert show(win, flow) is tab
    without = whole(win, tab)
    told_after("two shapes and a block pasted", ctrl_v)
    after = one_step(win, tab, without, "the paste")
    assert after["notes"] == written
    assert len(after["blocks"]) == len(without["blocks"]) + 1 and after["blocks"].items() >= without["blocks"].items()


@pytest.mark.invariant("DR-1")
def test_shapes_added_beside_one_written_wrongly_leave_it_as_it_is(win, tmp_path):
    """Under `notes` the flow file has one entry that is no shape beside a text. Put an Arrow there from the list of
    blocks, then paste an arrow and a Box from another flow: they come, under names of their own, and one Undo takes
    each step back; what you wrote is still in the file, as it was."""
    flow = with_notes(tmp_path, "notes:\n  note_1: box\n  note_2: {text: Nightly orders, x: 0, y: -70}\n")
    written = saved(flow)["notes"]
    copied(win, tmp_path / "shapes")
    tab = show(win, flow)
    added = []
    for what, do in (("an Arrow double-clicked", lambda: put(win, tab, "Arrow", None)),
                     ("two shapes pasted", lambda: ctrl_v(win, tab))):
        before = whole(win, tab)
        do()
        after = one_step(win, tab, before, what)
        assert after["notes"].items() >= before["notes"].items() and before["notes"].items() >= written.items()
        added += [after["notes"][i]["shape"] for i in after["notes"].keys() - before["notes"].keys()]
    assert added[0] == "arrow" and sorted(added[1:]) == ["arrow", "box"]


# --- DR-2: nothing in what the flow does ------------------------------------------------------------------------------

AROUND = {"note_1": box(-40, -60, 1500, 900), "note_2": box(180, 180, 560, 360, color=BLUE),  # all; the Loop
          "note_3": box(330, 290, 260, 160, dashed=True),  # in the Loop, around `work`
          "note_4": arrow(340, 470, 150, 30), "note_5": arrow(900, 260, 60, 90, heads="both"),  # in it; in the Session
          "note_6": arrow(225, 10, 10, 160)}  # across the line from start to load
WRONG = {"note_1": box("left", None, -5, "1e30", thickness="thick"), "note_2": {"shape": "ellipse", "color": 7},
         "note_3": "box"}


def nightly_run(path, notes=None, last: str = "print(f'{total} rows')", start: dict | None = None):
    """start -> load -> the Loop `each` with `work` in it -> `last`, and `call` in the Session `shop`; `last` runs
    the code given. The Loop's box and the Session's box are as large as AROUND's shapes need."""
    blocks = {
        "start": {**(start or {"type": "trigger.manual"}), **at(0, 0)},
        "load": {**python([], "output = [1, 2, 3]\nprint('three rows')"), **at(260, 0)},
        "each": {"type": "logic.loop", "ui": {"x": 200, "y": 200, "width": 520, "height": 320}},
        "work": inside("each", {**python(["item"], "output = item * 2"), **at(360, 310)}),
        "shop": {"type": "servers.api_session", "config": {}, "ui": {"x": 800, "y": 200, "width": 520, "height": 320}},
        "call": inside("shop", {**python(["rows"], "output = sum(rows)"), **at(980, 310)}),
        "last": {**python(["total"], last, []), **at(1240, 0)},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    return flow_file(path, blocks, ["start.start -> load.after", "load.output -> each.items", "each.item -> work.item",
                                    "work.output -> each.result", "each.results -> call.rows",
                                    "call.output -> last.total"], **({"notes": notes} if notes else {}))


def timeless(text: str, folder) -> str:
    """What a run printed or logged without what differs from run to run: times, how long it took, its number, its
    folder."""
    text = re.sub(r"datetime\.datetime\([\d, ]+\)|(\d{4}-\d\d-\d\d[T ])?\d\d:\d\d:\d\d(\.\d+)?", "<time>", text)
    text = re.sub(r"\d+(\.\d+)? ?(ms|s|seconds?)\b", "<long>", text.replace(str(folder), "<folder>"))
    return re.sub(r'(\brun #?|"run_id": |"(seconds|duration|elapsed)": )[\d.]+', r"\1<n>", text)


def recorded(win, flow):
    """The flow's last run in the run history, without its times: how it ended, its blocks and its log (None: none
    that ended)."""
    with contextlib.closing(sqlite3.connect(win.home.history_db)) as db:
        runs = [r for r in db.execute("SELECT id, flow_path, status, started_by FROM runs WHERE status != 'running' "
                                      "ORDER BY id DESC") if os.path.samefile(r[1], flow)]
        if not runs:
            return None
        run = runs[0][0]
        blocks = db.execute("SELECT block, status, attempts, error, summary, tables, previews FROM blocks "
                            "WHERE run_id=? ORDER BY block", (run,)).fetchall()
        log = db.execute("SELECT block, level, message FROM logs WHERE run_id=? ORDER BY rowid", (run,)).fetchall()
    return runs[0][2:], timeless(repr(blocks), flow.parent), sorted(timeless(repr(entry), flow.parent) for entry in log)


@pytest.mark.invariant("DR-2")
@pytest.mark.parametrize("last, code", [("print(f'{total} rows')", 0), ("raise ValueError('no mail today')", 1)],
                         ids=["it ends well", "a block fails"])
@pytest.mark.parametrize("notes", [AROUND, WRONG, [{"shape": "box"}]],
                         ids=["right", "written wrongly", "written as a list"])
def test_the_command_line_does_the_same_with_and_without_shapes(win, tmp_path, notes, last, code):
    """A flow with a Loop and a Session, with Boxes around them, in them and around everything, and arrows over its
    lines. `taskloom run` (also with --json-events), `taskloom validate` and the run history give what they give
    without the shapes: the same lines, blocks and exit code, also where a block fails, and the shapes are not
    counted as blocks. So they do with shapes written wrongly by hand."""
    plain = nightly_run(tmp_path / "plain" / "nightly.yaml", last=last)
    drawn = nightly_run(tmp_path / "drawn" / "nightly.yaml", notes, last=last)
    for args in (["validate"], ["run"], ["run", "--json-events"]):
        without, with_them = (taskloom(win, args[0], flow, *args[1:]) for flow in (plain, drawn))
        assert without.returncode == (0 if args[0] == "validate" else code), without.stderr
        assert with_them.returncode == without.returncode, with_them.stderr
        for stream in ("stdout", "stderr"):  # (blocks that run at the same time write in any order)
            assert (sorted(timeless(getattr(with_them, stream), drawn.parent).splitlines())
                    == sorted(timeless(getattr(without, stream), plain.parent).splitlines())), (args, stream)
        if args[0] == "run":
            assert recorded(win, plain) is not None and recorded(win, drawn) == recorded(win, plain)


@pytest.mark.invariant("DR-2")
def test_a_scheduled_flow_does_the_same_with_and_without_shapes(win, qtbot, tmp_path):
    """Two flows with the same schedule, one with shapes, opened and saved in the editor. The scheduler service runs
    both: the same result, blocks and log."""
    start = {"type": "trigger.schedule", "config": {"every": "1 minute"}}
    plain = nightly_run(tmp_path / "plain" / "nightly.yaml", start=start)
    drawn = nightly_run(tmp_path / "drawn" / "nightly.yaml", AROUND, start=start)
    for flow in (plain, drawn):
        tab = win.open_flow(flow)
        settle()
        for note in (AROUND["note_2"], AROUND["note_5"]) if flow == drawn else ():
            look_at(tab, 100, grab(note))
            select(win, tab, note)
        assert win.save(tab)
    assert recorded(win, plain) is None and recorded(win, drawn) is None
    with scheduler_service(win, qtbot):
        qtbot.waitUntil(lambda: None not in (recorded(win, plain), recorded(win, drawn)), timeout=100_000)
    assert recorded(win, drawn) == recorded(win, plain)
    assert recorded(win, plain)[0][0] == "success"


@pytest.mark.invariant("DR-2")
def test_in_the_editor_a_run_and_run_only_this_block_do_the_same_with_and_without_shapes(win, qtbot, tmp_path):
    """Run now, then right-click `call`, which is in a Session and in a Box, and choose Run only this block; the
    same in the flow without shapes: the same lines in the Log, the same runs in the history, the same number of
    blocks done. Validate says the same."""
    did = {}
    for name, notes in (("plain", None), ("drawn", AROUND)):
        flow = nightly_run(tmp_path / name / "nightly.yaml", notes)
        tab = win.open_flow(flow)
        settle()
        for note in (notes or {}).values():
            look_at(tab, 100, grab(note))
            click(tab, grab(note))
            assert_selected(win, note)
        tab.scene.clearSelection()
        did[name] = []
        for step in (lambda: run_now(win, qtbot, tab), lambda: choose_in_menu(win, qtbot, tab, "call", RUN_ONLY)):
            done = step()
            did[name].append((done.status, sorted(timeless(text, flow.parent) for text in done.log),
                              recorded(win, flow), sorted(tab.block_info), len(tab.run_blocks)))
        win.log.text.clear()
        menu(win, "Validate").trigger()
        settle()
        did[name].append(timeless(win.log.text.toPlainText(), flow.parent))
    assert did["drawn"] == did["plain"]
    assert did["plain"][0][0] == did["plain"][1][0] == "success"


@pytest.mark.invariant("DR-2")
@pytest.mark.parametrize("what", ["onto a Box's frame", "onto an arrow", "into a Box", "from a Box's frame",
                                  "from an arrow", "from an arrow's end"])
def test_no_line_is_drawn_to_or_from_a_shape(win, tmp_path, what):
    """Drag from an output hole to a Box's frame, into the Box, or to an arrow: no line. Drag from the frame, an
    arrow or an arrow's handle onto an input hole: no line either, the shape moves (the arrow's end is there, and
    stays there when you then move the block: it sticks to nothing)."""
    tab = show(win, orders(tmp_path, FULL))
    before = whole(win, tab)
    kind = "arrow" if "arrow" in what else "box"
    note, edges = FULL[kind], before["edges"]
    ports = tab.scene.nodes["filter"].ports
    hole = QPointF(ports[("threshold", False)].scenePos())
    out = QPointF(tab.scene.nodes["load"].ports[("output", True)].scenePos())
    select(win, tab, note)  # (the shape is there to be hit; an arrow shows its handles)

    if what.startswith("from"):
        spot = handle(note, "end") if "end" in what else grab(note)
        pull(tab, spot, on_canvas(tab, hole) - on_canvas(tab, spot))
        assert whole(win, tab)["edges"] == edges
        now = shapes(win, tab)[kind]
        assert now != note, "the shape did not move"
        if "end" in what:
            pull(tab, title_of(tab, "filter"), QPoint(0, -80))
            assert shapes(win, tab)[kind] == now
        return
    spot = QPointF(note["x"] + 60, note["y"] + 60) if what == "into a Box" else grab(note)
    pull(tab, out, on_canvas(tab, spot) - on_canvas(tab, out))
    assert whole(win, tab) == before


# --- DR-3: what is inside a Box answers as without it ----------------------------------------------------------------

BOXED = {"outer": box(-80, -140, 960, 660), "inner": box(230, -110, 540, 300, color=BLUE, thickness=4)}


def yard(folder, name: str, boxes: dict):
    """start -> load -> filter, over them a text and an arrow, under them the Loop `each` with `work` inside;
    `boxes`: `inner` is around load, filter, the text and the arrow, `outer` around everything, `inner` too."""
    flow = orders(folder, {"note_1": {"text": "Nightly orders", "x": 270, "y": -80}, "note_2": arrow(500, -90, 60, 50),
                           **boxes}, name)

    def add_loop(data):
        data["blocks"]["each"] = {"type": "logic.loop", "ui": {"x": 200, "y": 210, "width": 520, "height": 280}}
        data["blocks"]["work"] = inside("each", {**python(["item"], "output = item"), **at(380, 320)})

    rewrite(flow, add_loop)
    return flow


def chosen(win, tab) -> tuple:
    return sorted(tab.scene.selected_block_ids()), sorted(about(win) & {"Text", "Arrow", "Box"})


def click_on(what):
    def do(qtbot, win, tab):
        click(tab, title_of(tab, what) if isinstance(what, str) else what)
        return chosen(win, tab)
    return do


def drag_a_block(qtbot, win, tab):
    pull(tab, title_of(tab, "load"), QPoint(25, 70))
    return chosen(win, tab)


def double_click_a_hole(qtbot, win, tab):
    value = box_for(qtbot, win, tab, "filter", "threshold")
    QTest.keyClick(QApplication.focusWidget() or value, Qt.Key_Escape)
    settle()


def write_in_a_text(qtbot, win, tab):
    point = on_canvas(tab, QPointF(300, -68))
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    QTest.mouseDClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    settle()
    QTest.keyClicks(tab.view.viewport(), "Weekly")
    click(tab, QPointF(640, -60))


def delete_a_line(qtbot, win, tab):
    click(tab, line(tab, "load.output -> filter.rows"))
    press_key(tab, Qt.Key_Delete)


def draw_a_line(qtbot, win, tab):
    drag_port_to_port(tab, "load", "output", "filter", "threshold")
    settle()


def right_click(spot, item: str = ""):
    def do(qtbot, win, tab):
        return menu_at(tab, title_of(tab, spot) if isinstance(spot, str) else spot, item)
    return do


def rubber_band(qtbot, win, tab):
    drag(tab, on_canvas(tab, QPointF(250, -30)), on_canvas(tab, QPointF(600, 180)))
    return chosen(win, tab)


def drop(spot):
    def do(qtbot, win, tab):
        assert drag_over_and_drop(tab, dragged_from_the_tree(row(win, "Wait")), on_canvas(tab, spot))
    return do


# What you do, all of it inside a Box, and whether it changes the flow.
INSIDE_A_BOX = {
    "click a block": (click_on("load"), False), "click a Loop": (click_on("each"), False),
    "click a block in a Loop": (click_on("work"), False), "click an arrow": (click_on(QPointF(530, -65)), False),
    "click where nothing is": (click_on(QPointF(500, 150)), False), "drag a block": (drag_a_block, True),
    "double-click a hole": (double_click_a_hole, False), "write in a text": (write_in_a_text, True),
    "click a line and press Delete": (delete_a_line, True), "draw a line": (draw_a_line, True),
    "right-click a block": (right_click("load"), False), "right-click a Loop": (right_click("each"), False),
    "right-click inside a Loop": (right_click(QPointF(640, 420)), False),
    "right-click where nothing is": (right_click(QPointF(500, 150), ADD_TEXT), True),
    "drag a rubber band": (rubber_band, False), "drop a block": (drop(QPointF(500, 150)), True),
    "drop a block in a Loop": (drop(QPointF(500, 440)), True)}


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("what", INSIDE_A_BOX)
def test_inside_a_box_the_mouse_reaches_what_is_there(win, qtbot, tmp_path, what):
    """A Box around blocks, their line, a text and an arrow, and one around that Box and a Loop. Click,
    double-click, right-click or drag a block, a hole, a line, a text, the Loop or the empty canvas inside them,
    draw a line, drag a rubber band, drop a block from the list: the same happens as in the flow without the Boxes,
    which stay where they are and are not selected."""
    act, changes = INSIDE_A_BOX[what]
    did = {}
    for name, boxes in (("bare.yaml", {}), ("boxed.yaml", BOXED)):
        tab = show(win, yard(tmp_path, name, boxes), QPointF(400, 180))
        for note in boxes.values():  # (the Boxes are there: each is selected by its frame)
            select(win, tab, note)
        click(tab, QPointF(-110, 180))
        assert not about(win) & {"Arrow", "Box"}
        before = whole(win, tab)
        found = act(qtbot, win, tab)
        after = whole(win, tab)
        assert (after != before) == changes, f"{what} {'changed nothing' if changes else 'changed the flow'}"
        for note in boxes:
            assert after["notes"].pop(note) == boxes[note], f"{what} changed the Box around it"
        for spec in after["blocks"].values():
            spec.pop("id", None)  # (a new block's own)
        did[name] = (found, after)
    assert did["boxed.yaml"] == did["bare.yaml"]


@pytest.mark.invariant("DR-3")
def test_a_box_is_painted_behind_the_blocks_and_their_holes(win, tmp_path):
    """A Box whose frame passes under a block: the block is painted as without the Box, and a click where they cross
    selects the block."""
    note = box(352, 40, 500, 300, thickness=8)
    tab, bare = with_and_without(win, tmp_path, {"note_1": note})
    frame, block = ink(win, tab, bare), tab.scene.nodes["load"].drawn_rect()
    assert len(painted(frame, 340, block.bottom() + 12, 364, 330)), "the Box's left side is not painted under the block"
    over = painted(frame, block.left() + 1, block.top() + 1, block.right() - 1, block.bottom() - 1)
    assert not len(over), f"{len(over)} pixels of the block are painted over"
    win.tabs.setCurrentWidget(tab)
    click(tab, QPointF(352, 60))
    assert tab.scene.selected_block_ids() == ["load"] and not about(win) & {"Box"}


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("which", ["top", "bottom", "left", "right"])
def test_each_side_of_the_frame_selects_and_drags_the_box(win, tmp_path, which):
    """Click a side of a Box's frame: the Box is selected. Drag it by that side: the Box moves as far."""
    note = FULL["box"]
    tab = show(win, orders(tmp_path, {"box": note}))
    click(tab, side(note, which))
    assert_selected(win, note)
    click(tab, QPointF(100, 400))
    pull(tab, side(note, which), QPoint(-60, 40))
    assert the_shape(win, tab) == moved(note, QPoint(-60, 40))


# --- DR-3: moving a Box moves what lies wholly inside ----------------------------------------------------------------

@pytest.mark.invariant("DR-3")
def test_a_box_moved_takes_along_what_lies_wholly_inside_and_one_undo_takes_it_back(win, tmp_path):
    """Drag a Box by its frame. Two blocks, a text, an arrow and another Box inside it go as far as it does. What
    was there only by its frame stays where it is: a block, an arrow and a Box sticking out of it; so do a block
    outside it and one that the Box passes over on the way. One Undo takes all of it back, Redo moves it again."""
    around = {"box": box(220, -100, 600, 380, thickness=2)}
    along = {"note_1": {"text": "Nightly orders", "x": 300, "y": -60}, "in_arrow": arrow(300, 180, 120, 60),
             "in_box": box(520, 160, 160, 90)}
    stays = {"out_arrow": arrow(700, 200, 200, 40), "out_box": box(160, 200, 100, 120)}
    flow = orders(tmp_path, {**stays, **along, **around})

    def add(data):
        data["blocks"]["sticks_out"] = {**python([], "pass", []), **at(760, 20)}
        data["blocks"]["below"] = {**python([], "pass", []), **at(480, 310)}

    rewrite(flow, add)
    tab = show(win, flow)
    before, by = whole(win, tab), QPoint(-30, 130)
    select(win, tab, around["box"])
    click(tab, QPointF(100, 420))
    pull(tab, side(around["box"], "bottom"), by)

    after = one_step(win, tab, before, "the drag of the Box")
    assert after["notes"] == {**stays, **{i: moved(note, by) for i, note in {**along, **around}.items()}}
    for block, spec in before["blocks"].items():
        far = (by.x(), by.y()) if block in ("load", "filter") else (0, 0)
        was, now = spec["ui"], after["blocks"][block]["ui"]
        assert (now["x"] - was["x"], now["y"] - was["y"]) == far, f"{block} moved from {was} to {now}"
    assert after["edges"] == before["edges"]


@pytest.mark.invariant("DR-3")
def test_a_box_around_a_loop_takes_the_loop_and_its_blocks_along(win, tmp_path):
    """Drag a Box with a Loop inside it: the Loop and the block in it go as far, once; the block is still in the
    Loop, the Loop is as large as it was. One Undo takes it back."""
    tab = show(win, yard(tmp_path, "nightly.yaml", {"box": box(170, 180, 590, 340)}))
    before = whole(win, tab)
    pull(tab, side(before["notes"]["box"], "right"), QPoint(50, -40))
    after = one_step(win, tab, before, "the drag of the Box")
    moved_too = copy.deepcopy(before)
    for place in (moved_too["notes"]["box"], *(moved_too["blocks"][block]["ui"] for block in ("each", "work"))):
        place.update(moved(place, QPoint(50, -40)))
    assert after == moved_too


@pytest.mark.invariant("DR-3")
def test_shapes_inside_a_loop_move_with_it_and_a_box_there_moves_its_blocks_in_the_loop(win, tmp_path):
    """In a Loop, a Box around its block and an arrow. Both are painted and grabbed there. Drag the Loop by its
    title: they go along with its block, one Undo takes it all back. Drag the Box by its frame: its block goes along
    and is still in the Loop, which stays."""
    notes = {"box": box(350, 290, 240, 170, thickness=3), "arrow": arrow(230, 300, 90, 120)}
    bare = show(win, yard(tmp_path, "bare.yaml", {}))
    tab = show(win, yard(tmp_path, "nightly.yaml", notes))
    assert len(painted(ink(win, tab, bare), 345, 285, 595, 465)) > 300, "the Box in the Loop is not painted"
    win.tabs.setCurrentWidget(tab)
    before = whole(win, tab)
    for note in notes.values():
        select(win, tab, note)

    def with_moved(by: QPoint, *ids) -> dict:
        after = copy.deepcopy(before)
        for thing in ids:
            place = after["notes"][thing] if thing in notes else after["blocks"][thing]["ui"]
            place.update(moved(place, by))
        return after

    click(tab, QPointF(100, 420))
    pull(tab, title_of(tab, "each"), QPoint(40, 30))
    after = one_step(win, tab, before, "the drag of the Loop")
    assert after == with_moved(QPoint(40, 30), "each", "work", "box", "arrow")
    menu(win, "Undo").trigger()
    settle()

    pull(tab, side(notes["box"]), QPoint(30, 25))
    assert one_step(win, tab, before, "the drag of the Box") == with_moved(QPoint(30, 25), "work", "box")


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("by_what", ["the frame", "a block in it"])
def test_a_box_and_a_block_in_it_selected_together_move_once(win, tmp_path, by_what):
    """Select a Box and one of the two blocks in it and drag the frame, or that block: the Box and both blocks move
    as far as the mouse, not twice as far. One Undo takes it back."""
    note, by = box(230, -60, 560, 260), QPoint(45, 60)
    tab = show(win, orders(tmp_path, {"box": note}))
    before = whole(win, tab)
    select(win, tab, note)
    click(tab, title_of(tab, "load"), Qt.ControlModifier)
    pull(tab, side(note) if by_what == "the frame" else title_of(tab, "load"), by)
    after = one_step(win, tab, before, "the drag")
    assert after["notes"] == {"box": moved(note, by)}
    assert {b: (spec["ui"]["x"], spec["ui"]["y"]) for b, spec in after["blocks"].items()} == {
        "start": (0, 0), "load": (260 + by.x(), by.y()), "filter": (560 + by.x(), by.y())}


@pytest.mark.invariant("DR-3")
def test_a_box_deleted_or_resized_leaves_what_is_inside_where_it_is(win, tmp_path):
    """Drag a corner of a Box with blocks inside: only the Box changes. Select it by its frame and press Delete:
    only the Box is gone. One Undo brings it back."""
    note = box(230, -60, 560, 260)
    tab = show(win, orders(tmp_path, {"box": note}))
    before = whole(win, tab)
    select(win, tab, note)
    pull(tab, handle(note, "bottom right"), QPoint(-300, 60))
    after = one_step(win, tab, before, "the drag of its corner")
    assert after["notes"].pop("box") != note and after["blocks"] == before["blocks"]
    press_key(tab, Qt.Key_Delete)
    now = whole(win, tab)
    assert now["blocks"] == before["blocks"] and now["edges"] == before["edges"] and not now.get("notes")
    menu(win, "Undo").trigger()
    settle()
    assert shapes(win, tab)


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("what", ["a Box's frame", "a Box's corner", "an arrow", "an arrow's end"])
def test_with_the_hand_on_a_drag_from_a_shape_moves_the_canvas_only(win, tmp_path, what):
    """Select a shape, turn the hand on and drag from the frame, the arrow or a handle of it: the canvas moves; the
    shape keeps its place and size, and nothing in the flow changed."""
    tab = show(win, orders(tmp_path, FULL))
    before = AsItWas(win, tab)
    note = FULL["arrow" if "arrow" in what else "box"]
    select(win, tab, note)
    spot = handle(note, "end") if "end" in what else handle(note, "top right") if "corner" in what else grab(note)
    hand(tab, True)
    dragged(tab, what, spot, QPoint(90, 60))
    before.check(f"a drag from {what} with the hand on")


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("percent", [100, 25])
def test_a_line_under_an_arrow_still_takes_its_click(win, tmp_path, percent):
    """An arrow across the line between two blocks, also zoomed far out. Click the line, where they cross and beside
    that: the line is selected, and Delete deletes it, not the arrow. A click on the arrow away from the line
    selects the arrow."""
    text = "load.output -> filter.rows"
    crossing = line(show(win, orders(tmp_path, name="bare.yaml")), text).toPoint()
    note = arrow(crossing.x() - 80, crossing.y() - 180, 160, 360)
    tab = show(win, orders(tmp_path, {"arrow": note}), percent=percent)
    before = whole(win, tab)
    (edge,) = [e for e in tab.scene.edge_items if e.text == text]
    for along in (0.5, 0.4, 0.6):
        click(tab, QPointF(100, 420))
        click(tab, edge.path().pointAtPercent(along))
        assert not about(win) & {"Arrow"}, f"a click {along:.0%} along the line selected the arrow"
        press_key(tab, Qt.Key_Delete)
        after = one_step(win, tab, before, "Delete")
        assert text not in after["edges"] and after["notes"] == before["notes"]
        menu(win, "Undo").trigger()
        settle()
        (edge,) = [e for e in tab.scene.edge_items if e.text == text]
    click(tab, QPointF(note["x"] + 0.12 * note["width"], note["y"] + 0.12 * note["height"]))
    assert_selected(win, note)
    assert whole(win, tab) == before


# --- PN-2 to PN-4: moving on a canvas with shapes --------------------------------------------------------------------

@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("kind", ["arrow", "box"])
def test_a_flow_left_at_a_shape_opens_there_again_and_whole_when_nothing_is_there(win, tmp_path, kind):
    """Leave a flow looking at an arrow (a Box) far from its blocks: there is something to see, so it opens there
    again. With the shape deleted from the file meanwhile nothing would show there: the whole flow is shown, its
    other shape too."""
    far = {**PLAIN[kind], "x": 4000, "y": 2500}
    other = box(-700, -400, 300, 200)
    flow = orders(tmp_path, {"far": far, "near": other})
    tab = show(win, flow, QPointF(4100, 2560), percent=130)
    left = view_of(tab)
    assert win.close_tab(tab)
    tab = win.open_flow(flow)
    settle()
    assert_view(tab, left, f"the flow left at its {kind}")

    assert win.close_tab(tab)
    rewrite(flow, lambda data: data["notes"].pop("far"))
    tab = win.open_flow(flow)
    settle()
    assert_all_in_view(tab, [other])
    block = tab.view.mapFromScene(tab.scene.nodes["filter"].drawn_rect()).boundingRect()
    assert tab.view.viewport().rect().contains(block)


@pytest.mark.invariant("PN-4")
@pytest.mark.parametrize("notes", [{"box": box(3000, -2000, 200, 120)}, {"arrow": arrow(900, 700, -2600, -1900)},
                                   {"box": box(-1500, 200, 3000, 300), "arrow": arrow(0, 1800, 200, 300)}],
                         ids=["a small Box", "a long arrow", "a wide Box and an arrow"])
def test_fit_shows_all_of_a_flow_of_only_shapes(win, tmp_path, notes):
    """A flow with nothing but shapes, looked at from elsewhere, zoomed in: Fit shows them all, at 100 % where they
    fit, else as large as they fit. It changes nothing in the flow."""
    flow = flow_file(tmp_path / "shapes.yaml", {}, notes=copy.deepcopy(notes))
    tab = show(win, flow, QPointF(20, 20), percent=200)
    before = AsItWas(win, tab)
    click_fit(tab)
    assert_all_in_view(tab, list(notes.values()))
    canvas, scale = tab.view.viewport().rect(), tab.view.transform().m11()
    if notes.keys() == {"box"}:
        assert round(100 * scale) == 100
    else:
        shown = QRectF()
        for note in notes.values():
            shown = shown.united(QRectF(*(note[key] for key in WHERE)).normalized())
        assert max(shown.width() * scale / canvas.width(), shown.height() * scale / canvas.height()) > 0.7, scale
    before.check("Fit")


@pytest.mark.invariant("PN-3")
def test_a_right_click_on_a_shape_in_a_loop_is_not_the_loops_and_one_inside_a_box_there_is(win, tmp_path):
    """In a Loop, a Box and an arrow. Right-click inside the Box, where nothing is: the Loop's menu, with Add text
    here and Paste, as anywhere in the Loop. Right-click the Box's frame or the arrow: not the Loop's menu."""
    notes = {"box": box(350, 290, 260, 160), "arrow": arrow(230, 300, 90, 120)}
    tab = show(win, yard(tmp_path, "nightly.yaml", notes))
    for note in notes.values():
        select(win, tab, note)
    loops = menu_at(tab, QPointF(680, 300))
    assert ADD_TEXT in loops and PASTE in loops
    assert menu_at(tab, QPointF(590, 430)) == loops
    for note in notes.values():
        assert ADD_TEXT not in menu_at(tab, grab(note)), f"the Loop's menu opened on the {note['shape']}"
    clean(win)
