"""An arrow and a Box on the canvas to the pixel, where the tests of the promises (tests/test_shapes.py) look only
roughly: where the line, the heads, the frame and the handles are painted, for each direction, thickness and size; what
lies over what; the mouse pointer and the words where the mouse rests on them; how near a click has to be.
Through the real editor window, with mouse events on the canvas at 300 %; what is measured is the pixels painted, and
the flow file as saved."""

import math

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from taskloom.editor.canvas import HANDLE  # noqa: E402
from tests.test_canvas_hand_and_view import look_at, on_canvas, pointer  # noqa: E402
from tests.test_shapes import (HANDLES, ORANGE, about, arrow, assert_selected, box, click, grab,  # noqa: E402
                               handle, ink, orders, painted, picture, pull, show, the_shape, yard)
from tests.test_typed_values_editor import hover_text, settle  # noqa: E402


# --- what is painted, measured ----------------------------------------------------------------------------------------

class Painted:
    """The canvas at 300 % with the flow's `spot` in the middle, where only shapes of ORANGE are: how much of each pixel
    they paint (0 to 1), and where in the flow it is. 600 px above there the canvas is empty: that is under them."""

    def __init__(self, win, tab, spot: QPointF):
        empty, now = (self.colours(win, tab, spot - QPointF(0, up)) for up in (600, 0))
        ink = [int(ORANGE[i:i + 2], 16) for i in (1, 3, 5)] - empty
        self.much = np.clip(((now - empty) * ink).sum(axis=-1) / (ink * ink).sum(axis=-1), 0, 1)
        corner, (rows, columns) = tab.view.mapToScene(QPoint(0, 0)), np.indices(self.much.shape)
        self.x, self.y = corner.x() + (columns + 0.5) / 3, corner.y() + (rows + 0.5) / 3

    def colours(self, win, tab, spot: QPointF) -> np.ndarray:
        look_at(tab, 300, spot)
        pixels = picture(win, tab)
        return np.stack([(pixels >> shift) & 0xff for shift in (16, 8, 0)], axis=-1).astype(float)

    def across(self, start: QPointF, along: QPointF, begin: float, end: float, reach: float = 60):
        """What is painted from `begin` to `end` px on the way from `start` in the direction `along`, within `reach` px
        of that way: how wide it is on average; where its middle is, on the way and beside it."""
        x, y = self.x - start.x(), self.y - start.y()
        way, beside = x * along.x() + y * along.y(), y * along.x() - x * along.y()
        there = self.much * ((way >= begin) & (way < end) & (abs(beside) < reach))
        ink = there.sum() or 1e-9
        return ink / 9 / (end - begin), (there * way).sum() / ink, (there * beside).sum() / ink


def assert_arrow(paint: Painted, start: QPointF, size: QPointF, thickness: int, heads: str, head: float):
    """What is painted is an arrow from exactly `start` to exactly `size` from there: its line as wide as `thickness`;
    each head `head` px long and as wide, pointed at the end it is at, with the line not seen beside it."""
    long = math.hypot(size.x(), size.y())
    along = size / long

    def width(at: float) -> float:
        if not 0 < at < long:
            return 0
        if heads != "none" and long - at < head:
            return long - at
        return at if heads == "both" and at < head else thickness

    for begin in range(-14, round(long) + 14):
        wide, _, off = paint.across(start, along, begin, begin + 1)
        assert abs(wide - width(begin + 0.5)) < 1 and (wide < 1 or abs(off) < 0.5), (
            f"{begin} px from the start of {round(long)}: {wide:.1f} px wide, not {width(begin + 0.5):.1f}, and "
            f"{off:.1f} px beside")


# Each arrow by its size, its look and how long its heads are: at its usual size, 13 px for a line of 2, more for a
# thicker one; on an arrow too short for that, all of it, or half of it each.
ARROWS = {
    "to the right": (160, 0, {}, 13), "down": (0, 160, {}, 13), "up to the left": (-96, -128, {}, 13),
    "thick, to the right": (160, 0, {"thickness": 20}, 58), "thick, up": (0, -160, {"thickness": 20}, 58),
    "thick, two heads": (160, 0, {"thickness": 20, "heads": "both"}, 58),
    "two heads, down to the left": (-96, 128, {"thickness": 8, "heads": "both"}, 28),
    "thick, no head": (160, 0, {"thickness": 20, "heads": "none"}, 0),
    "no head, up": (0, -160, {"thickness": 6, "heads": "none"}, 0),
    "short, one head": (24, 0, {"thickness": 10}, 24), "short, down, one head": (0, 30, {"thickness": 10}, 30),
    "short, two heads": (30, 0, {"thickness": 6, "heads": "both"}, 15),
    "short, down, two heads": (0, 40, {"thickness": 10, "heads": "both"}, 20)}


@pytest.mark.invariant("DR-1")
def test_an_arrow_is_painted_from_its_start_to_its_end_and_is_pointed_there(win, tmp_path):
    """Arrows in all directions, thin and thick, long and short, with one head, two or none: each begins and ends
    exactly where the flow file says and its line is as thick as it says. Each head is pointed at its end, as wide as it
    is long and larger on a thicker line, and the line does not show beside its point. On a short arrow a head takes all
    of it, or two take half each."""
    places = {what: QPointF(1500 + 400 * (i % 5), 1500 + 1000 * (i // 5)) for i, what in enumerate(ARROWS)}
    tab = show(win, orders(tmp_path, {
        f"note_{i}": arrow(round(at.x()), round(at.y()), *ARROWS[what][:2], color=ORANGE, **ARROWS[what][2])
        for i, (what, at) in enumerate(places.items(), 1)}))
    for what, start in places.items():
        x, y, look, head = ARROWS[what]
        paint = Painted(win, tab, start + QPointF(x, y) / 2)
        try:
            assert_arrow(paint, start, QPointF(x, y), look.get("thickness", 2), look.get("heads", "one"), head)
        except AssertionError as wrong:
            raise AssertionError(f"the arrow {what}: {wrong}") from wrong


@pytest.mark.invariant("DR-1")
def test_the_side_of_a_thick_arrows_head_shows_where_its_line_is_out_of_view(win, tmp_path):
    """An arrow of 20 px, whose head is 29 px wide to each side of its line. Scroll until its line is 25 px above the
    canvas's upper edge: the 4 px of the head that are still in view are painted, 8 px wide at the edge."""
    tab = show(win, orders(tmp_path, {"note_1": arrow(1500, 1500, 160, 0, thickness=20, color=ORANGE)}))
    look_at(tab, 300, QPointF(1580, 1525 + tab.view.viewport().height() / 6))
    paint = Painted(win, tab, QPointF(1580, 1525 + tab.view.viewport().height() / 6))
    wide, middle, _ = paint.across(QPointF(1500, 1526.5), QPointF(1, 0), 98, 108, reach=0.5)
    assert abs(wide * 10 - 5) < 0.7 and middle < 105, f"{wide * 10:.1f} px of the head at {middle:.1f}"


@pytest.mark.invariant("DR-1")
def test_an_arrow_written_too_short_by_hand_is_painted_20_px_long_in_its_direction(win, tmp_path):
    """In the flow file, arrows of 1 px down and of 5 px down to the right, and one with no length: the first two are
    painted 20 px long in that direction, the last to the right, so that you see them and can grab them."""
    small = {(0, 1): (0, 20), (3, 4): (12, 16), (0, 0): (20, 0), (0, -6): (0, -20)}
    tab = show(win, orders(tmp_path, {f"note_{i}": arrow(1500 + 300 * i, 1500, *size, color=ORANGE)
                                      for i, size in enumerate(small)}))
    for i, (written, size) in enumerate(small.items()):
        start = QPointF(1500 + 300 * i, 1500)
        try:
            assert_arrow(Painted(win, tab, start), start, QPointF(*size), 2, "one", 13)
        except AssertionError as wrong:
            raise AssertionError(f"the arrow written {written}: {wrong}") from wrong


def corner_radius(much: np.ndarray) -> float:
    """How round the outside of a frame's corner is: `much`, the painted part of its pixels from that corner on (3 to a
    px of the flow). What a round corner leaves out of a square one is 1 - pi / 4 of its radius squared."""
    out = sum((1 - line[:np.argmax(line >= 0.5) + 1]).sum() if (line >= 0.5).any() else len(line) for line in much)
    return math.sqrt(out / 9 / (1 - math.pi / 4))


# Each Box by its width, height and thickness, and how round its frame's line is at the corners: 12 px inside the frame,
# whatever its thickness; on a Box too narrow or too low for that, as round as it can be.
BOXES = {"thin": (160, 100, 2, 13), "thick": (200, 120, 20, 22), "narrow": (24, 120, 20, 12), "low": (120, 24, 20, 12),
         "small": (30, 40, 4, 14)}


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("what", BOXES)
def test_a_boxs_frame_is_painted_exactly_at_its_sides_with_round_corners(win, tmp_path, what):
    """A Box thin, thick, narrow, low or small: each side of its frame is painted exactly where the flow file has it,
    half of its thickness to each side of there, and the four corners are equally round, as wide as they are high."""
    width, height, thickness, radius = BOXES[what]
    x, y, half = 1500, 1500, thickness / 2
    tab = show(win, orders(tmp_path, {"note_1": box(x, y, width, height, thickness=thickness, color=ORANGE)}))
    paint = Painted(win, tab, QPointF(x + width / 2, y + height / 2))

    middles = {"left": (x, y + height / 2), "right": (x + width, y + height / 2),
               "top": (x + width / 2, y), "bottom": (x + width / 2, y + height)}
    for name, at in middles.items():
        over = QPointF(1, 0) if name in ("left", "right") else QPointF(0, 1)
        # (4 px of that side, seen across it: how much of it is painted is its thickness)
        much, middle, _ = paint.across(QPointF(*at), over, -half - 1.9, half + 1.9, reach=2)
        thick = much * (thickness + 3.8) / 4
        assert abs(thick - thickness) < 0.3 and abs(middle) < 0.3, (
            f"the {name} side is {thick:.1f} px thick, its middle {middle:.1f} px from where the flow file has it")

    left, top = round((x - half - paint.x[0, 0]) * 3 + 0.5), round((y - half - paint.y[0, 0]) * 3 + 0.5)
    frame = paint.much[top:top + 3 * (height + thickness), left:left + 3 * (width + thickness)]
    reach = 3 * min(round(radius + half), (height + thickness) // 2, (width + thickness) // 2)
    corners = {"top left": frame, "top right": frame[:, ::-1], "bottom left": frame[::-1],
               "bottom right": frame[::-1, ::-1]}
    round_by = {name: round(corner_radius(part[:reach, :reach]), 1) for name, part in corners.items()}
    assert all(abs(r - half - radius) < 0.6 for r in round_by.values()), f"{round_by}, not {radius + half}"


# --- its handles, and the mouse over it -------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
def test_the_handles_are_painted_just_outside_a_boxs_corners_and_just_past_an_arrows_ends(win, tmp_path):
    """Select a Box, and arrows to the right, down and up to the left: each handle is a square of 10 px, painted
    touching its corner of the Box from outside, or with its middle 5 px past its end of the arrow, in the arrow's
    direction."""
    notes = {"note_1": box(1500, 1500, 120, 80), "note_2": arrow(1900, 1500, 160, 0),
             "note_3": arrow(2300, 1420, 0, 160), "note_4": arrow(2700, 1580, -96, -128)}
    tab = show(win, orders(tmp_path, notes))
    for note in notes.values():
        middle = QPointF(note["x"] + note["width"] / 2, note["y"] + note["height"] / 2)
        look_at(tab, 300, middle)
        click(tab, grab(note))
        assert_selected(win, note)
        look_at(tab, 300, middle)
        pixels, corner = picture(win, tab), tab.view.mapToScene(QPoint(0, 0))
        for which in HANDLES[note["shape"]]:
            at = handle(note, which)
            if note["shape"] == "box":  # (handle() is where to press: 3 px from the corner; its middle is 5 px from it)
                at += QPointF(2 if "right" in which else -2, 2 if "bottom" in which else -2)
            column, line = round((at.x() - corner.x()) * 3), round((at.y() - corner.y()) * 3)
            around = pixels[line - 36:line + 36, column - 36:column + 36] == pixels[line, column]
            ys, xs = np.nonzero(around)
            seen = [round(float(v), 1) for v in ((xs.min() - 36) / 3, (xs.max() - 35) / 3, (ys.min() - 36) / 3,
                                                 (ys.max() - 35) / 3)]
            half = HANDLE / 2
            assert np.allclose(seen, [-half, half, -half, half], atol=0.5), (
                f"the handle at the {which} of {note} is painted from {seen[:2]} and {seen[2:]} px of its place")


@pytest.mark.invariant("DR-1")
def test_the_mouse_pointer_over_a_handle_says_which_way_it_can_be_dragged(win, tmp_path):
    """Move the mouse over a selected Box's corners: the pointer is a slanted double arrow, along the line between that
    corner and the opposite one. Over a selected arrow's ends it is a cross of arrows: an end goes anywhere. Over the
    frame and the line it is the usual one, and so it is over the place of a handle while nothing is selected."""
    notes = {"note_1": box(300, 180, 160, 120), "note_2": arrow(560, 200, 100, 80)}
    tab = show(win, orders(tmp_path, notes))
    shown = {"top left": Qt.SizeFDiagCursor, "bottom right": Qt.SizeFDiagCursor, "top right": Qt.SizeBDiagCursor,
             "bottom left": Qt.SizeBDiagCursor, "start": Qt.SizeAllCursor, "end": Qt.SizeAllCursor}

    def over(spot: QPointF) -> Qt.CursorShape:
        for by in (QPoint(1, 1), QPoint(0, 0)):  # (it moves over the thing, as a mouse does)
            QTest.mouseMove(tab.view.viewport(), on_canvas(tab, spot) + by)
            settle()
        return pointer(tab)

    for note in notes.values():
        for which in HANDLES[note["shape"]]:
            assert over(handle(note, which)) == Qt.ArrowCursor, f"over the {which}, not selected"
        click(tab, grab(note))
        assert_selected(win, note)
        for which in HANDLES[note["shape"]]:
            assert over(handle(note, which)) == shown[which], f"over the {which} of a selected {note['shape']}"
            assert over(grab(note)) == Qt.ArrowCursor, f"from the {which} to the line or the frame"
        click(tab, QPointF(700, 350))  # (nothing there: nothing is selected)

    thin = notes["note_1"]
    click(tab, grab(thin))
    look_at(tab, 300, QPointF(380, 240))
    for which, by in (("top left", QPointF(-6.5, 0)), ("bottom right", QPointF(6.5, 0))):
        assert over(handle(thin, which) + by) == shown[which], f"half a pixel inside the outer side of the {which}"


@pytest.mark.invariant("DR-1")
def test_resting_the_mouse_on_a_shape_says_how_to_move_and_resize_it(win, qtbot, tmp_path):
    """Rest the mouse on an arrow and on a Box's frame: the words that show say how to move it and how to change its
    size."""
    notes = {"note_1": box(300, 180, 160, 120), "note_2": arrow(560, 200, 100, 80)}
    tab = show(win, orders(tmp_path, notes))
    said = [hover_text(qtbot, tab, grab(note)) for note in notes.values()]
    assert said == ["Box: drag its frame to move it with what is wholly inside. Selected: drag a corner to change its "
                    "size.",
                    "Arrow: drag it to move it. Selected: drag one of its ends to where it should be."]


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("thickness, reach", [(2, 5), (20, 13)])
def test_a_line_is_grabbed_a_few_pixels_beside_it_and_a_thick_one_wherever_it_is_painted(
        win, tmp_path, thickness, reach):
    """At 300 %, click beside an arrow, and beside a side of a Box: up to 5 px from the middle of a thin line, and up to
    3 px beside a thick one, the shape is selected; from there on it is not."""
    notes = {"note_1": arrow(1500, 1500, 160, 0, thickness=thickness),
             "note_2": box(1500, 1600, 160, 100, thickness=thickness)}
    tab = show(win, orders(tmp_path, notes))
    look_at(tab, 300, QPointF(1580, 1550))
    for note, y in zip(notes.values(), (1500, 1600)):
        title = note["shape"].capitalize()
        for away, hit in ((reach - 0.6, True), (reach + 0.4, False)):
            click(tab, QPointF(1580, y - away))
            assert (title in about(win)) == hit, f"clicked {away} px above the middle of the line of the {title}"


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("which", ["bottom right", "end"])
def test_the_corner_or_end_you_do_not_drag_stays_to_the_pixel(win, tmp_path, which):
    """Drag a Box's bottom right corner, or an arrow's end, by 40 px and 25 px: in the flow file its x and y are the
    same and its width and height are as much larger."""
    note = arrow(300, 200, 100, 80) if which == "end" else box(300, 200, 160, 120)
    tab = show(win, orders(tmp_path, {"note_1": note}))
    click(tab, grab(note))
    pull(tab, handle(note, which), QPoint(40, 25))
    assert the_shape(win, tab) == {**note, "width": note["width"] + 40, "height": note["height"] + 25}


# --- what lies over what ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-3")
def test_across_a_loops_side_an_arrow_is_over_its_grey_and_a_box_behind_it(win, tmp_path):
    """An arrow from beside a Loop into it is painted all along, also over the Loop's grey. A Box that a side of the
    Loop crosses is painted beside the Loop and hidden behind it."""
    shapes = {"note_3": arrow(100, 330, 200, 0, thickness=4), "note_4": box(100, 400, 220, 200, thickness=4)}
    bare = show(win, yard(tmp_path, "bare.yaml", {}), QPointF(300, 380))
    tab = show(win, yard(tmp_path, "nightly.yaml", shapes), QPointF(300, 380))
    now = ink(win, tab, bare)
    loop = tab.scene.nodes["each"].drawn_rect()
    for y, inside in ((330, True), (400, False)):
        beside = len(painted(now, 100, y - 2, loop.left() - 4, y + 1))
        over = len(painted(now, loop.left() + 4, y - 2, 290, y + 1))
        assert beside > 300 and (over > 300) == inside and (inside or not over), (y, beside, over)
