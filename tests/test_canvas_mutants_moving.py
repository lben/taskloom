"""What moves with what on the canvas, and which Loop a block is in after a drag, in the cases that the tests of the
promises (tests/test_shapes.py) leave out: a text without a place in the flow file, a Loop dropped over another, Loops
in Loops, shapes that stick out by a pixel or two, a handle over a block. Through the real editor window, with mouse
events on the canvas; what is measured is the flow file as saved, and the pixels painted."""

import copy

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402

from tests.test_canvas_hand_and_view import AsItWas, drag, on_canvas, rewrite  # noqa: E402
from tests.test_loop_container import inside  # noqa: E402
from tests.test_paths_editor_editing import flow_file, menu  # noqa: E402
from tests.test_shapes import (BLUE, ORANGE, about, arrow, box, click, handle, ink, moved, one_step,  # noqa: E402
                               orders, painted, picture, pull, select, show, side, title_of, whole, yard)
from tests.test_typed_values_editor import at, python, settle  # noqa: E402

ANOTHER = QPointF(100, 420)  # (nothing is there in the flows of orders() and yard())


def as_moved(flow: dict, by: QPoint, *ids) -> dict:
    """The flow file with these blocks, texts and shapes moved."""
    after = copy.deepcopy(flow)
    for thing in ids:
        place = after["blocks"][thing]["ui"] if thing in after["blocks"] else after["notes"][thing]
        place.update(moved(place, by))
    return after


def loop(x, y, width, height) -> dict:
    return {"type": "logic.loop", "ui": {"x": x, "y": y, "width": width, "height": height}}


# --- without a place in the flow file ---------------------------------------------------------------------------------

@pytest.mark.invariant("DR-2")
def test_a_click_writes_no_place_for_a_text_without_one_and_a_drag_does(win, tmp_path):
    """A flow file written by hand with a text without x and an arrow without y: each is drawn at 0 there. A click on
    each, on a block or beside them changes nothing. A drag of the text writes where it now is, and nothing else."""
    tab = show(win, orders(tmp_path, {"note_1": {"text": "Nightly orders", "y": -70},
                                      "note_2": {"shape": "arrow", "x": 520, "width": 30, "height": 0}}))
    before = AsItWas(win, tab)
    for spot in (title_of(tab, "load"), QPointF(20, -58), QPointF(535, 0), ANOTHER):
        click(tab, spot)
        before.check(f"a click at {spot}")
    was, by = whole(win, tab), QPoint(40, 30)
    pull(tab, QPointF(20, -58), by)
    was["notes"]["note_1"].update(x=40, y=-40)
    assert whole(win, tab) == was


# --- into which Loop --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("boxed", [False, True], ids=["as it is", "with a Box around its block"])
def test_a_loop_dropped_with_its_block_over_another_loop_keeps_its_block(win, tmp_path, boxed):
    """Drag a Loop so that its block comes to lie over a smaller Loop: the block is still in its own Loop, and nothing
    else moved. So it is with a Box around that block, which goes along."""
    notes = {"box": box(230, 290, 260, 170)} if boxed else {}
    flow = orders(tmp_path, notes)

    def add_loops(data):
        data["blocks"]["each"], data["blocks"]["small"] = loop(200, 210, 520, 280), loop(130, 560, 260, 170)
        data["blocks"]["work"] = inside("each", {**python(["item"], "output = item"), **at(270, 320)})

    rewrite(flow, add_loops)
    tab = show(win, flow, QPointF(430, 380))
    for item in tab.scene.note_items.values():
        assert item.drawn_rect().contains(tab.scene.nodes["work"].drawn_rect()), "the block is not all in the Box"
    before, by = whole(win, tab), QPoint(0, 260)
    pull(tab, title_of(tab, "each"), by)
    middle = tab.scene.nodes["work"].drawn_rect().center()
    assert tab.scene.nodes["small"].drawn_rect().contains(middle), "the block does not lie over the small Loop"
    assert one_step(win, tab, before, "the drag of the Loop") == as_moved(before, by, "each", "work", *notes)


@pytest.mark.invariant("DR-3")
def test_a_box_dragged_into_a_loop_puts_its_block_in_the_loop(win, tmp_path):
    """Drag a Box with a block in it into a Loop, by its frame: the block goes along and is in the Loop, as one dragged
    there by itself is. Drag the Box out again: the block is in no Loop."""
    note = box(760, 250, 230, 170)
    flow = yard(tmp_path, "nightly.yaml", {"box": note})
    rewrite(flow, lambda data: data["blocks"].update(lone={**python([], "pass", []), **at(780, 280)}))
    tab = show(win, flow, QPointF(560, 300))
    before, by = whole(win, tab), QPoint(-320, 60)
    pull(tab, side(note), by)
    after = one_step(win, tab, before, "the drag of the Box")
    expected = as_moved(before, by, "box", "lone")
    expected["blocks"]["lone"]["inside"] = "each"
    assert after == expected

    pull(tab, side(after["notes"]["box"]), -by)
    assert whole(win, tab) == before


@pytest.mark.invariant("DR-3")
def test_a_loop_dragged_with_a_loop_in_its_middle_is_in_none(win, tmp_path):
    """Drag a Loop that has another Loop in its middle: both, and the block in the inner one, go as far, and each is in
    the Loop it was in; the outer one in none."""
    tab = show(win, in_each_other(tmp_path / "nightly.yaml"), QPointF(500, 260))
    before, by = whole(win, tab), QPoint(60, 40)
    pull(tab, title_of(tab, "whole"), by)
    assert one_step(win, tab, before, "the drag of the outer Loop") == as_moved(before, by, "whole", "each", "work")


@pytest.mark.invariant("DR-3")
def test_a_box_in_a_loop_takes_a_block_there_that_was_not_in_the_loop(win, tmp_path):
    """A block that the flow file has at a place in a Loop but not in it, with a Box around it. Drag the Loop by its
    title: the Box goes along, and with it the block, which is now in the Loop, as one dropped there is."""
    flow = orders(tmp_path, {"box": box(350, 290, 240, 170)})
    rewrite(flow, lambda data: data["blocks"].update(
        each=loop(200, 210, 520, 280), stray={**python([], "pass", []), **at(380, 320)}))
    tab = show(win, flow)
    before, by = whole(win, tab), QPoint(40, 30)
    pull(tab, title_of(tab, "each"), by)
    expected = as_moved(before, by, "each", "box", "stray")
    expected["blocks"]["stray"]["inside"] = "each"
    assert one_step(win, tab, before, "the drag of the Loop") == expected


# --- what a Box takes along -------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-3")
def test_a_block_dragged_leaves_a_shape_behind_it_where_it_is(win, tmp_path):
    """An arrow and a small Box that a block hides. Drag the block: they stay where they are, and show. Only a Box and a
    Loop take along what is inside them."""
    tab = show(win, orders(tmp_path, {"note_1": arrow(300, 40, 60, 10), "note_2": box(390, 40, 30, 22)}))
    before, by = whole(win, tab), QPoint(30, 160)
    pull(tab, title_of(tab, "load"), by)
    assert whole(win, tab) == as_moved(before, by, "load")


@pytest.mark.invariant("DR-3")
def test_a_thick_line_that_sticks_out_of_a_box_by_two_pixels_is_not_inside_it(win, tmp_path):
    """Thick arrows near each side of a Box: those whose line, as it is painted, sticks out of the Box's frame by 2 px
    stay where they are as you drag the Box, those that are 2 px inside it go along. So it is with the Box's own frame:
    a thick one takes along what lies over it but not beyond."""
    around = {"box": box(300, 100, 400, 300, thickness=2), "thick_box": box(900, 100, 400, 300, thickness=20)}
    # (the frames are painted from 299 to 701 and 99 to 401, and from 890 to 1310 and 90 to 410; an arrow of 20 px of
    # thickness is painted 10 px to each side)
    sticks_out = {"up": arrow(450, 107, 80, 0), "down": arrow(450, 393, 80, 0), "left": arrow(307, 200, 0, 80),
                  "right": arrow(693, 200, 0, 80), "thick_left": arrow(898, 200, 0, 80),
                  "thick_up": arrow(1050, 98, 80, 0)}
    in_it = {"in_up": arrow(560, 111, 80, 0), "in_down": arrow(560, 389, 80, 0), "in_left": arrow(311, 300, 0, 60),
             "in_right": arrow(689, 300, 0, 60), "in_thick_left": arrow(902, 300, 0, 60),
             "in_thick_up": arrow(1180, 102, 80, 0)}
    thick = {name: {**note, "thickness": 20} for name, note in {**sticks_out, **in_it}.items()}
    flow = flow_file(tmp_path / "nightly.yaml", {"start": {"type": "trigger.manual", **at(0, -300)}}, [],
                     notes={**around, **thick})
    tab = show(win, flow, QPointF(800, 300))
    before, by = whole(win, tab), QPoint(20, 250)
    for name in around:
        along = [other for other in in_it if ("thick" in other) == ("thick" in name)]
        pull(tab, side(before["notes"][name], "bottom") + QPointF(-150, 0), by)
        after = whole(win, tab)
        assert after == as_moved(before, by, name, *along), f"after the drag of {name}"
        menu(win, "Undo").trigger()
        settle()
        assert whole(win, tab) == before


# --- handles ----------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("over", ["a block", "a hole"])
def test_an_arrows_end_over_a_block_or_a_hole_is_pulled_and_the_arrow_stays_selected(win, tmp_path, over):
    """An arrow that ends on a block, or just before one of its holes, so that its handle lies there. Select the arrow
    and drag that handle: its end moves, no line is drawn, the block stays, and the arrow is still what is selected."""
    plain_flow = show(win, orders(tmp_path, name="plain.yaml"))
    end = title_of(plain_flow, "filter") if over == "a block" else (
        plain_flow.scene.nodes["filter"].ports[("threshold", False)].scenePos())
    note = arrow(round(end.x()) - 105, round(end.y()), 100, 0)  # (the handle's middle is 5 px past the end)
    if over == "a block":
        note = arrow(round(end.x()) - 35, -150, 0, round(end.y()) + 145)
    tab = show(win, orders(tmp_path, {"note_1": note}))
    before = whole(win, tab)
    select(win, tab, note)
    pull(tab, handle(note, "end"), QPoint(-50, 60))
    after = copy.deepcopy(before)
    after["notes"]["note_1"].update(width=note["width"] - 50, height=note["height"] + 60)
    assert whole(win, tab) == after
    assert "Arrow" in about(win) and tab.scene.selected_block_ids() == []


@pytest.mark.invariant("DR-1")
def test_a_handle_dragged_with_the_right_button_changes_nothing(win, tmp_path):
    """Select a Box and an arrow and drag a handle of each with the right button: nothing changes. With the left one, it
    does."""
    notes = {"note_1": box(300, 180, 160, 120), "note_2": arrow(560, 200, 100, 80)}
    tab = show(win, orders(tmp_path, notes))
    before = AsItWas(win, tab)
    for note, which in ((notes["note_1"], "bottom right"), (notes["note_2"], "end")):
        select(win, tab, note)
        spot = on_canvas(tab, handle(note, which))
        drag(tab, spot, spot + QPoint(40, 30), Qt.RightButton)
        before.check(f"a drag of the {which} with the right button")
    select(win, tab, notes["note_2"])
    pull(tab, handle(notes["note_2"], "end"), QPoint(40, 30))
    assert whole(win, tab)["notes"]["note_2"] == arrow(560, 200, 140, 110)


# --- Loops in Loops ---------------------------------------------------------------------------------------------------

EACH = loop(280, 160, 260, 170)
WORK = inside("each", {**python(["item"], "output = item"), **at(560, 250)})
IN_EACH = {"note_1": {"text": "Nightly orders", "x": 320, "y": 210},
           "note_2": arrow(320, 280, 120, 0, color=ORANGE, thickness=4)}


def in_each_other(path, loops: int = 2, **top):
    """`work` in the Loop `each`, which it makes wider than the file has it; `each` in the middle of the Loop `whole`;
    for more `loops`, `whole` in others. The flow file has the outer ones first, but `work` before all."""
    names = [f"around_{i}" for i in range(loops - 2)] + ["whole", "each"]
    blocks = {"work": WORK}
    for i, name in enumerate(names):
        spec = EACH if name == "each" else loop(80, 60, 700, 420)
        blocks[name] = inside(names[i - 1], spec) if i else spec
    return flow_file(path, blocks, [], **top)


def patch(win, tab, left, top, right, bottom) -> np.ndarray:
    """The pixels of the canvas in that rectangle of the flow, at 100 %."""
    pixels = picture(win, tab)
    a, b = on_canvas(tab, QPointF(left, top)), on_canvas(tab, QPointF(right, bottom))
    return pixels[a.y():b.y(), a.x():b.x()]


@pytest.mark.invariant("DR-3")
@pytest.mark.parametrize("loops", [2, 12])
def test_a_loop_in_a_loop_is_painted_over_it_and_the_outer_one_is_around_it(win, tmp_path, loops):
    """A Loop in another (and twelve in each other): the outer one's box is around all of the inner one, also where that
    is larger than the flow file has it because of its block. The inner Loop's title, its block, and a text and an
    arrow in it are painted as if there were no Loop around them."""
    spot = QPointF(500, 260)
    plain = show(win, flow_file(tmp_path / "alone.yaml", {"work": WORK, "each": EACH}, [], notes=IN_EACH), spot)
    block, title = plain.scene.nodes["work"].drawn_rect(), plain.scene.nodes["each"].drawn_rect()
    spots = {"its block": (block.left() + 12, block.top() + 2, block.right() - 12, block.bottom() - 2),
             "its title": (title.left() + 10, title.top() + 4, title.right() - 10, title.top() + 26),
             "a text in it": (315, 205, 460, 245), "an arrow in it": (315, 265, 445, 295)}
    expected = {what: patch(win, plain, *where) for what, where in spots.items()}
    assert all(len(np.unique(pixels)) > 1 for pixels in expected.values()), "there is nothing to compare"

    tab = show(win, in_each_other(tmp_path / "nightly.yaml", loops, notes=IN_EACH), spot)
    for what, where in spots.items():
        assert np.array_equal(patch(win, tab, *where), expected[what]), f"the inner Loop: {what} is painted otherwise"
    drawn = {name: node.drawn_rect() for name, node in tab.scene.nodes.items()}
    names = [name for name in tab.doc.blocks if name != "work"]
    for around, within in zip(names, [*names[1:], "work"]):
        assert drawn[around].adjusted(10, 10, -10, -10).contains(drawn[within]), f"{around} is not around {within}"


@pytest.mark.invariant("DR-3")
def test_a_box_in_a_loop_is_behind_the_blocks_there(win, tmp_path):
    """In a Loop, a Box whose frame passes under the Loop's block: it is painted beside the block, and the block is
    painted over it."""
    bare = show(win, yard(tmp_path, "bare.yaml", {}))
    tab = show(win, yard(tmp_path, "nightly.yaml", {"box": box(280, 350, 240, 100, thickness=8)}))
    frame, block = ink(win, tab, bare), tab.scene.nodes["work"].drawn_rect()
    assert len(painted(frame, 285, 344, block.left() - 12, 356)) > 300, "the Box in the Loop is not painted"
    over = painted(frame, block.left() + 1, block.top() + 1, block.right() - 1, block.bottom() - 1)
    assert not len(over), f"{len(over)} pixels of the block are painted over"


@pytest.mark.invariant("DR-3")
def test_a_box_in_a_loop_is_behind_the_arrows_and_the_loop_there(win, tmp_path):
    """In a Loop, a Box whose frame passes under an arrow and into another Loop there: the frame is painted beside
    them, the arrow over it, and nothing of it is seen in the inner Loop."""
    over = arrow(120, 200, 120, 0, color=ORANGE, thickness=6)
    bare = show(win, in_each_other(tmp_path / "bare.yaml", notes={"note_1": over}))
    note = box(180, 130, 240, 120, color=BLUE, thickness=8)
    tab = show(win, in_each_other(tmp_path / "nightly.yaml", notes={"note_1": over, "note_2": note}))
    frame, inner = ink(win, tab, bare), tab.scene.nodes["each"].drawn_rect()
    assert inner.contains(QPointF(420, 200)) and not inner.contains(QPointF(180, 200))
    assert tab.scene.nodes["whole"].drawn_rect().contains(tab.scene.note_items["note_2"].drawn_rect())
    assert len(painted(frame, 176, 145, 184, 190)) > 300, "the Box in the Loop is not painted"
    crossing = painted(frame, 177, 198, 183, 202)
    assert not len(crossing), f"{len(crossing)} pixels of the arrow are painted over"
    hidden = painted(frame, inner.left() + 1, inner.top() + 1, inner.right() - 1, inner.bottom() - 1)
    assert not len(hidden), f"{len(hidden)} pixels of the inner Loop are painted over"
