"""Six faults of the canvas (docs/promises/canvas.yaml), each seen in the real editor window with mouse and key events:
the keyboard after a click on a type in the box for a value, the mouse pointer while the canvas is dragged (and the
wheel with the hand on), a kept zoom at which nothing can be seen, the two messages of one paste, blocks without a
place that come into an open flow, and the hand, the zoom and Fit over a small canvas."""

import copy
import os
import subprocess
import sys

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractSlider, QApplication, QLineEdit, QListWidget, QStyle  # noqa: E402

from tests.test_canvas_hand_and_view import (GRABS, AsItWas, assert_view, assert_whole_flow,  # noqa: E402
                                             click_fit, fit_button, grab_point, hand, hand_button, large_flow, look_at,
                                             near, nightly, on_canvas, one_block, open_wide, pointer, started_again,
                                             tab_of, view_of)
from tests.test_commit_history import dates, flow_bytes, make_history, needs_git, open_history, python  # noqa: E402
from tests.test_load_state import bars, load_state  # noqa: E402
from tests.test_local_blocks import SHOUT  # noqa: E402
from tests.test_local_blocks_editor import RENAMED, greetings, own_git, status_bar  # noqa: E402
from tests.test_paste_at_cursor import ctrl_v  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, saved, when_dialog_shows  # noqa: E402
from tests.test_rerun_carries_on import full_run  # noqa: E402
from tests.test_shapes import PLAIN, grab, handle  # noqa: E402
from tests.test_theme import as_found  # noqa: E402
from tests.test_theme import choose as choose_theme  # noqa: E402
from tests.test_typed_values import typed  # noqa: E402
from tests.test_typed_values_editor import (TYPE_LIST, VALUE_FIELD, box_for, filter_flow, open_box,  # noqa: E402
                                            open_in, part, put_hole_at, settle, zoom)
from tests.test_zoom import assert_shows, click, click_arrow, rect_in, wheel  # noqa: E402
from tests.test_zoom_panes import closed  # noqa: E402

assert own_git and as_found  # (fixtures these tests use)

# --- the box for a value: a click on a type ---------------------------------------------------------------------------

A_VALUE = {"text": "north", "int": "1250", "float": "12.75", "bool": "true", "date": "2026-01-31",
           "datetime": "2026-01-31 08:30", "list": "north, south"}


def type_and_choose(qtbot, win, tab, type_: str) -> str:
    """Double-click the hole, type a value of that type but for one letter in its middle, put the cursor there and click
    the type in the list. You are still in the value field, with what you typed and the cursor where it was. The letter
    that is missing."""
    box = box_for(qtbot, win, tab, "filter", "threshold")
    field, types = part(box, QLineEdit, VALUE_FIELD), part(box, QListWidget, TYPE_LIST)
    text, middle = A_VALUE[type_], len(A_VALUE[type_]) // 2
    QTest.keyClick(field, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(field, text[:middle] + text[middle + 1:])
    for _ in text[middle + 1:]:
        QTest.keyClick(field, Qt.Key_Left)
    typed_so_far = (field.text(), field.cursorPosition())
    assert typed_so_far == (text[:middle] + text[middle + 1:], middle)

    (item,) = types.findItems(type_, Qt.MatchExactly)
    QTest.mouseClick(types.viewport(), Qt.LeftButton, Qt.NoModifier, types.visualItemRect(item).center())
    settle()

    assert types.currentItem() is item
    assert QApplication.focusWidget() is field, f"the keyboard goes to {QApplication.focusWidget()}"
    assert (field.text(), field.cursorPosition()) == typed_so_far
    return text[middle]


@pytest.mark.invariant("VB-2")
@pytest.mark.parametrize("type_", A_VALUE)
def test_a_click_on_a_type_leaves_you_in_the_value_field(win, qtbot, tmp_path, type_):
    """Type a value in the box and click its type in the list: you go on typing where you were. Esc drops the value and
    the type; Enter keeps both."""
    before = typed("int" if type_ == "text" else "text", "7")  # (another type than the one clicked)
    tab = open_in(win, filter_flow(tmp_path, {"threshold": before})[0])
    unchanged = AsItWas(win, tab)

    type_and_choose(qtbot, win, tab, type_)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Escape)
    settle()
    assert open_box(win) is None
    unchanged.check("a type clicked, then Esc")

    missing = type_and_choose(qtbot, win, tab, type_)
    QTest.keyClicks(QApplication.focusWidget(), missing)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Return)
    settle()
    assert open_box(win) is None
    menu(win, "Save").trigger()
    settle()
    assert saved(tab.doc.path)["blocks"]["filter"]["inputs"]["threshold"] == typed(type_, A_VALUE[type_])


# --- the mouse pointer while the canvas is dragged --------------------------------------------------------------------

class Pointers(QObject):
    """Every mouse pointer the canvas has from now on, however short, in `seen`."""

    def __init__(self, tab):
        super().__init__()
        self.tab, self.seen = tab, [pointer(tab)]
        tab.view.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.CursorChange:
            self.seen.append(pointer(self.tab))
        return False


def pointers_of_a_drag(tab, button, a: QPoint, b: QPoint, turn: bool = False) -> set:
    """Move the mouse to `a`, press the button, move to `b` in steps (`turn`: with a turn of the wheel after each), let
    go: the mouse pointers shown from the press until then."""
    viewport = tab.view.viewport()
    QTest.mouseMove(viewport, a)
    settle()
    QTest.mousePress(viewport, button, Qt.NoModifier, a)
    try:
        shown = Pointers(tab)
        for i in range(1, 7):
            QTest.mouseMove(viewport, a + (b - a) * i / 6)
            settle()
            if turn:
                wheel(tab.view, up=i % 2 == 1, at=a + (b - a) * i / 6)
                settle()
        viewport.removeEventFilter(shown)
    finally:  # (QTest would hold the button down in the tests after this one)
        QTest.mouseRelease(viewport, button, Qt.NoModifier, b)
    settle()
    return set(shown.seen)


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("what", GRABS)
@pytest.mark.parametrize("on, button", [(True, Qt.LeftButton), (True, Qt.MiddleButton), (False, Qt.MiddleButton)],
                         ids=["hand on", "hand on, middle button", "hand off, middle button"])
def test_the_closed_hand_stays_for_the_whole_drag(win, tmp_path, what, on, button):
    """Drag the canvas from a thing on it, there and back; from the empty canvas, so far that the thing comes to where
    the drag began; and with the mouse wheel turned on the way. From the press until you let go the mouse pointer is a
    closed hand, with no other for a moment; with the hand on it is an open one after, and when you then turn the
    wheel."""
    tab = open_wide(win, nightly(tmp_path))
    hand(tab, on)
    empty, thing = (on_canvas(tab, grab_point(tab, name)) for name in ("the empty canvas", what))
    away, there = thing + QPoint(60, 40), empty + (empty - thing)
    for how, a, b, turn in ((f"from {what}", thing, away, False), ("back", away, thing, False),
                            (f"until {what} is where the drag began", empty, there, False),
                            ("back from there", there, empty, False),
                            ("with the wheel turned", thing, away, True)):
        assert pointers_of_a_drag(tab, button, a, b, turn) == {Qt.ClosedHandCursor}, f"a drag {how}"
        assert not on or pointer(tab) == Qt.OpenHandCursor, f"after a drag {how}"
    wheel(tab.view, up=False, at=away)
    settle()
    assert not on or pointer(tab) == Qt.OpenHandCursor, "after a turn of the wheel"


AN_ARROW = {"shape": "arrow", "x": 620, "y": -170, "width": 120, "height": 60}
# The mouse pointer over each with the hand off (the text and the arrow are selected: they show their handles).
OWN = {"a line": Qt.ArrowCursor, "a text": Qt.ArrowCursor, "a Loop's title": Qt.ArrowCursor,
       "a Loop's corner": Qt.SizeFDiagCursor, "the corner of a selected text": Qt.SizeFDiagCursor,
       "the end of a selected arrow": Qt.SizeAllCursor}
WAYS = {"the + button": lambda tab, at: QTest.mouseClick(tab.view.zoom_bar.plus, Qt.LeftButton),
        "the minus button": lambda tab, at: QTest.mouseClick(tab.view.zoom_bar.minus, Qt.LeftButton),
        "the wheel": lambda tab, at: wheel(tab.view, True, at),
        "a scroll bar": lambda tab, at: tab.view.verticalScrollBar().triggerAction(QAbstractSlider.SliderSingleStepAdd),
        "the Fit button": lambda tab, at: click_fit(tab)}


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("what", OWN)
def test_with_the_hand_on_the_pointer_is_the_hand_whatever_moves_the_canvas(win, tmp_path, what, way):
    """Rest the mouse on a thing on the canvas, turn the hand on, and zoom or scroll, before and after you move the
    mouse to the thing again: the mouse pointer is an open hand, with no other for a moment. With the hand off, before
    and after, it is the thing's own, also once the canvas moved."""
    flow = nightly(tmp_path)
    data = saved(flow)
    data["notes"]["note_2"] = AN_ARROW
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    tab = open_wide(win, flow)
    tab.view.zoom_to(80)

    def rest_on_it() -> QPoint:
        at = on_canvas(tab, handle(AN_ARROW, "end") if "arrow" in what else grab_point(tab, what))
        for spot in (at + QPoint(30, 30), at):  # (from beside it: Qt tells nothing of a move to where the mouse is)
            QTest.mouseMove(tab.view.viewport(), spot)
            settle()
        return at

    if "selected" in what:
        at = on_canvas(tab, grab(AN_ARROW) if "arrow" in what else grab_point(tab, "a text"))
        QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, at)
        settle()
        assert len(tab.scene.selected_note_ids()) == 1

    at = rest_on_it()
    assert pointer(tab) == OWN[what]
    hand(tab, True)
    shown, before = Pointers(tab), view_of(tab)
    for again in (False, True):
        at = rest_on_it() if again else at
        WAYS[way](tab, at)
        settle()
        assert set(shown.seen) == {Qt.OpenHandCursor}, f"{way} with the mouse on {what}{' again' * again}"
        assert again or view_of(tab) != before, f"{way} moved nothing"
    hand(tab, False)
    WAYS[way](tab, rest_on_it())
    settle()
    rest_on_it()
    assert pointer(tab) == OWN[what]


@pytest.mark.invariant("PN-1")
@pytest.mark.parametrize("on, button", [(True, Qt.LeftButton), (False, Qt.MiddleButton)], ids=["hand on", "hand off"])
def test_the_wheel_zooms_around_the_mouse_with_the_hand_on_as_with_it_off(win, tmp_path, on, button):
    """Move the mouse to a spot and turn the wheel; elsewhere, again; drag the canvas and turn it without moving the
    mouse. The spot of the flow under the mouse stays there, to two pixels."""
    tab = open_wide(win, nightly(tmp_path))
    hand(tab, on)
    viewport = tab.view.viewport()

    def assert_the_spot_stays(at: QPoint, what: str):
        QCursor.setPos(viewport.mapToGlobal(at))  # (where the system says the mouse is)
        for up in (True, True, False):
            spot = tab.view.mapToScene(at)
            wheel(tab.view, up, at)
            settle()
            assert near(tab.view.mapFromScene(spot), at, 2), f"{what}: {tab.view.mapFromScene(spot)}, not {at}"

    for at in (QPoint(300, 300), QPoint(900, 200)):
        QTest.mouseMove(viewport, at)
        settle()
        assert_the_spot_stays(at, "after moving the mouse")
    pointers_of_a_drag(tab, button, QPoint(500, 350), QPoint(620, 280))
    assert_the_spot_stays(QPoint(620, 280), "after a drag")


# --- a kept zoom at which nothing can be seen -------------------------------------------------------------------------

# Both shorter than 170.0: Qt sees no change of a file in the millisecond it was written if its size is the same.
@pytest.mark.invariant("PN-2")
@pytest.mark.parametrize("percent", ["0.01", "0.9"])
def test_a_flow_kept_at_a_zoom_that_shows_nothing_opens_whole(win, qtbot, tmp_path, percent):
    """Leave a flow and quit; in the line `views` of editor.ini its zoom is then so small that no block could be seen.
    Taskloom started again opens the flow showing all of it."""
    flow, settings = nightly(tmp_path), win.home.root / "editor.ini"
    look_at(open_wide(win, flow), 170, QPointF(610, 90))
    closed(win)
    written = settings.read_text(encoding="utf-8")
    assert written.count("[170.0, ") == 1, written
    settings.write_text(written.replace("[170.0, ", f"[{percent}, "), encoding="utf-8")

    again = started_again(qtbot, win.home.root)
    try:
        assert_whole_flow(tab_of(again, flow), f"the flow kept at {percent} %")
    finally:
        closed(again)


@pytest.mark.invariant("PN-2")
def test_a_very_large_flow_opens_at_the_small_zoom_you_left_it_at(win, tmp_path):
    """A flow 29 times as wide as the canvas shows whole at 3 %. Zoom to 4 % and scroll to its right end: it opens there
    again."""
    flow = large_flow(tmp_path / "large.yaml", 40_000)
    tab = open_wide(win, flow)
    whole, bar = view_of(tab), tab.view.horizontalScrollBar()
    assert 1 < whole[0] < 4, whole
    zoom(tab, 4)
    bar.setValue(bar.maximum())
    left = view_of(tab)
    assert left[1].x() > whole[1].x() + 1000, (left, whole)
    assert win.close_tab(tab)
    assert_view(open_wide(win, flow), left, "the large flow")


# --- a paste with two things to tell ----------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
@pytest.mark.invariant("RB-6")
def test_a_paste_says_both_that_a_block_got_a_new_name_and_that_notes_is_wrong(win, tmp_path):
    """Copy an arrow, a Box and a copy of a Local block, and paste them into a flow that has other code under the
    block's name and only a text under `notes`: the status bar names the block's new name and says what is wrong with
    `notes` and how to write it. The block is there, no shape, and `notes` is as you wrote it."""
    source = greetings(tmp_path / "a", ["ana"])[0]
    target = greetings(tmp_path / "b", ["bo"], definition={**SHOUT, "code": "loud = word + '...'\n"})[0]
    shapes = dict(zip(("note_1", "note_2"), PLAIN.values()))
    for flow, notes in ((source, shapes), (target, "Ask before you change this")):
        flow.write_text(yaml.safe_dump({**saved(flow), "notes": notes}, sort_keys=False), encoding="utf-8")
    tab = open_in(win, source)
    for item in (tab.scene.nodes["greet_ana"], *tab.scene.note_items.values()):
        item.setSelected(True)
    menu(win, "Copy").trigger()
    tab = open_in(win, target)

    ctrl_v(win, tab)

    said = status_bar(win)
    assert RENAMED.format(old="shout", new="shout_2") in said, said
    assert "notes" in said and "Ask before you change this" in said and "shape: box" in said, said
    menu(win, "Save").trigger()
    settle()
    data = saved(target)
    assert data["notes"] == "Ask before you change this"
    assert [spec["type"] for spec in data["blocks"].values()].count("local.shout_2") == 1


# --- blocks without a place that come into an open flow ---------------------------------------------------------------

EDGES = ["start.start -> load.after", "load.output -> filter.rows"]


def flow_of(places: dict) -> bytes:
    """A flow's file as Taskloom writes it, those of its four blocks that are in `places` with their place."""
    blocks = {"start": {"type": "trigger.manual"}, "load": python("output = 1", 0),
              "filter": python("output = rows", 0, ["rows"]), "alone": python("output = 2", 0)}
    for block, spec in blocks.items():
        spec.pop("ui", None)
        if block in places:
            spec["ui"] = dict(zip("xy", places[block]))
    return flow_bytes(blocks, EDGES)


def places(tab) -> dict:
    return {block: (round(node.x()), round(node.y())) for block, node in tab.scene.nodes.items()}


ONE, EVERY = {"alone": (40, 500)}, {"start": (0, 0), "load": (-300, 5), "filter": (7, 290), "alone": (333, -90)}
NOW = flow_of({"start": (-90, 30), "load": (210, 330), "filter": (510, 30), "alone": (210, 630)})  # in the open flow


def restored(win, qtbot, folder, text: bytes):
    """Commit History's "Restore this version", of a version that says `text`; its preview draws the blocks there too.
    The window, the flow's tab, and what the flow was before."""
    when = dates(2)
    ids = make_history(folder / "flows", [("By hand", {"report.yaml": text}, when[0]),
                                          ("Now", {"report.yaml": NOW}, when[1])])
    tab = win.open_flow(folder / "flows" / "report.yaml")
    before, window = copy.deepcopy(tab.doc.data), open_history(win, qtbot, "report.yaml")
    window.click_card(1)
    qtbot.waitUntil(lambda: window.selected_id(ids) == ids[0], timeout=3_000)
    preview = window.drawn()["blocks"]
    QTest.mouseClick(window.restore, Qt.LeftButton)
    settle()
    assert places(tab) == preview
    return win, tab, before


def fixed(win, qtbot, folder, text: bytes):
    """Check flows, for a file that has one line too many: once that is fixed it says `text`."""
    flow, data = folder / "report.yaml", yaml.safe_load(text)
    data["edges"].append("load.gone -> alone.after")
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    tab = win.open_flow(flow)
    before = copy.deepcopy(tab.doc.data)
    when_dialog_shows(win, lambda dialog: dialog.accept())
    win.check_flows()
    settle()
    assert "Fixed:" in win.message_boxes.pop()[1][1] and flow.read_bytes() == text
    return win, tab, before


def recovered(win, qtbot, folder, text: bytes):
    """Taskloom started again after a crash that left the unsaved flow `text`, as one just restored was in 0.48.0."""
    flow = folder / "report.yaml"
    flow.write_bytes(NOW)
    before = copy.deepcopy(win.open_flow(flow).doc.data)
    closed(win)
    crashed = subprocess.Popen([sys.executable, "-c", ""])
    crashed.wait()
    (win.home.root / "recovery" / f"{crashed.pid}-1.yaml").write_text(
        yaml.safe_dump({"path": str(flow.resolve()), "data": yaml.safe_load(text)}, sort_keys=False), encoding="utf-8")
    again = started_again(qtbot, win.home.root)
    assert "report.yaml" in win.message_boxes.pop()[1][1]
    return again, tab_of(again, flow), before


@needs_git
@pytest.mark.usefixtures(own_git.__name__)
@pytest.mark.parametrize("given", [ONE, EVERY], ids=["one block's place", "every place"])
@pytest.mark.parametrize("comes_in", [restored, fixed, recovered])
def test_blocks_without_a_place_go_where_opening_the_file_puts_them(win, qtbot, tmp_path, comes_in, given):
    """An older version restored, a flow fixed by Check flows, unsaved changes back after a crash: blocks that have no
    place there (a flow written by hand) lie where they do when you open a file that says the same; saved, the flow is
    the file that opening and saving it gives, byte for byte: that very text, if each block has a place. One Undo gives
    back the flow as it was.
    Without one it never worked, up to 0.48.0: all those blocks lay on each other at 0,0, and were saved there."""
    text = flow_of(given)
    (tmp_path / "opened.yaml").write_bytes(text)
    opened = win.open_flow(tmp_path / "opened.yaml")
    there = places(opened)
    assert {block: there[block] for block in given} == given
    assert len(set(there.values())) == 4, "two blocks lie on each other in the opened flow"
    menu(win, "Save").trigger()
    settle()
    opened_and_saved = opened.doc.path.read_bytes()
    assert opened_and_saved == text or given is ONE
    assert win.close_tab(opened)

    window = win
    try:
        window, tab, before = comes_in(win, qtbot, tmp_path, text)
        assert places(tab) == there
        window.tabs.setCurrentWidget(tab)
        menu(window, "Save").trigger()
        settle()
        assert tab.doc.path.read_bytes() == opened_and_saved
        menu(window, "Undo").trigger()
        assert tab.doc.data == before
    finally:
        clean(window)
        if window is not win:
            closed(window)


# --- the hand, the zoom and Fit over a small canvas -------------------------------------------------------------------

def controls(tab) -> dict:
    """What you can use over the canvas, by its name."""
    bar = tab.view.zoom_bar
    return {"the hand": hand_button(tab), "the zoom": bar.percent, "+": bar.plus, "the step": bar.step,
            "\N{MINUS SIGN}": bar.minus, "Fit": fit_button(tab)}


def seen_whole(win, tab, when: str) -> dict:
    """Each control lies wholly in the visible canvas and is what a click there reaches; the hand is left of the zoom,
    on its row. Where each is, from the canvas's top-right corner."""
    canvas, places = tab.view.viewport().geometry(), {}
    for name, control in controls(tab).items():
        place = places[name] = rect_in(control, tab.view)
        assert canvas.contains(place), f"{when}: {name} is cut off: it is at {place}, the canvas at {canvas}"
        for spot in (place.topLeft(), place.center(), place.bottomRight()):
            there = win.childAt(tab.view.mapTo(win, spot))
            assert there is control or control.isAncestorOf(there), f"{when}: {there} is over {name}"
    hand_, zoom_ = places["the hand"], places["the zoom"]
    assert hand_.right() < zoom_.left() and hand_.top() <= zoom_.center().y() <= hand_.bottom(), (when, places)
    return {name: place.translated(-canvas.topRight()) for name, place in places.items()}


def type_zoom(tab, text: str):
    percent = tab.view.zoom_bar.percent
    QTest.mouseClick(percent, Qt.LeftButton)
    QTest.keyClicks(percent, text)


def smallest_loaded(win, qtbot, folder):
    """The window as small as it goes, with a run's state loaded, whose bar takes from the canvas's height."""
    tab, run = full_run(win, qtbot, folder)
    load_state(win, qtbot, run.run)
    assert bars(tab)
    win.resize(1, 1)
    settle()
    return tab


@pytest.mark.usefixtures(own_git.__name__)
@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("PN-4")
@pytest.mark.parametrize("size, look", [((1093, 614), None), ((1, 1), None), (None, None), (None, "Windows")],
                         ids=["a screen of 1366 x 768 at 125 %", "the smallest window",
                              "the smallest window, a run's state loaded", "the same in Qt's classic Windows look"])
def test_every_control_over_a_small_canvas_is_seen_whole(win, qtbot, tmp_path, size, look):
    """With the panels as they open, make the window as large as a laptop's screen of 1366 x 768 at 125 %, or as small
    as it goes, also with a run's state loaded, and then with Properties taken out of the window and Blocks dragged as
    wide as it goes (the canvas is lowest then). The hand, the zoom, +, the step, − and Fit are each seen whole, also
    after Dark and after Light again."""
    if look:
        QApplication.setStyle(look)  # (as_found puts the former one back)
    if size:
        tab = win.open_flow(one_block(tmp_path / "one.yaml"))
        win.resize(*size)
        settle()
    else:
        tab = smallest_loaded(win, qtbot, tmp_path)
    seen_whole(win, tab, f"{win.size()}")
    for theme in ("Dark", "Light"):
        choose_theme(win, theme)
        settle()
        seen_whole(win, tab, f"{win.size()}, {theme}")
    if not size:
        win.inspector.setFloating(True)
        settle()
        win.resize(1, 1)
        settle()
        win.resizeDocks([win.blocks_dock], [2000], Qt.Horizontal)
        settle()
        seen_whole(win, tab, f"{win.size()}, Properties elsewhere")


@pytest.mark.usefixtures(own_git.__name__)
@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("PN-4")
def test_every_control_over_the_smallest_canvas_works(win, qtbot, tmp_path):
    """In the smallest window, with a run's state loaded, press the hand on and off, type 150 in the zoom, click +, the
    step's upper arrow, − and Fit: each does what it does over a large canvas, and all are still seen whole."""
    tab = smallest_loaded(win, qtbot, tmp_path)
    view, bar = tab.view, tab.view.zoom_bar
    hand(tab, True)
    assert pointer(tab) == Qt.OpenHandCursor
    hand(tab, False)
    type_zoom(tab, "150")
    QTest.keyClick(bar.percent, Qt.Key_Return)
    assert_shows(view, 150)
    click(bar.plus)
    assert_shows(view, 155)
    click_arrow(bar.step, QStyle.SC_SpinBoxUp)
    click(bar.minus)
    assert_shows(view, 149)
    click_fit(tab)
    assert_whole_flow(tab, "Fit")
    seen_whole(win, tab, "once used")


@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("PN-4")
def test_the_controls_over_the_canvas_are_in_one_row_again_once_it_is_wide_enough(win, tmp_path):
    """Click the zoom and type 15, then make the window narrower in steps, down to the smallest, and wider again. At
    each step every control is seen whole; where the canvas has the width for their row, each is where it was in the
    wide window. You are still typing: 0 and Enter zoom to 150 %; Tab then goes along the row."""
    win.resize(1400, 900)
    tab = win.open_flow(one_block(tmp_path / "one.yaml"))
    settle()
    percent, viewport = tab.view.zoom_bar.percent, tab.view.viewport()
    row = seen_whole(win, tab, "the wide window")
    need = -min(place.left() for place in row.values()) + 20
    assert max(place.top() for place in row.values()) < min(place.bottom() for place in row.values()), row
    assert need < viewport.width(), row
    type_zoom(tab, "15")

    widths, seen = range(1400, 760, -40), set()
    for width in (*widths, *reversed(widths)):
        win.resize(width, 900)
        settle()
        now = seen_whole(win, tab, f"a canvas of {viewport.size()}")
        assert viewport.width() < need or now == row, f"a canvas of {viewport.size()}: {now}"
        assert (percent.text(), percent.hasFocus()) == ("15", True), f"a canvas of {viewport.size()}"
        seen.add(viewport.width() < need)
    assert seen == {True, False}, "the canvas was never narrower than the row"
    QTest.keyClicks(percent, "0")
    QTest.keyClick(percent, Qt.Key_Return)
    assert_shows(tab.view, 150)
    for name in ("+", "the step", "\N{MINUS SIGN}", "Fit"):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
        assert controls(tab)[name].hasFocus(), f"Tab goes to {QApplication.focusWidget()}, not to {name}"


def free_spot(tab) -> QPoint:
    """A place of the visible canvas, for a hole, that the hand, the zoom and Fit leave free: halfway between its left
    edge and them, if there is room for a hole there, else close under them."""
    canvas = tab.view.viewport().geometry()
    bar = rect_in(tab.view.zoom_bar, tab.view).translated(-canvas.topLeft())
    return QPoint(bar.left() // 2, 20) if bar.left() >= 30 else QPoint(canvas.width() // 2, bar.bottom() + 15)


@pytest.mark.invariant("VB-1")
@pytest.mark.parametrize("size", [(1093, 614), (1, 1)],
                         ids=["a screen of 1366 x 768 at 125 %", "the smallest window"])
def test_the_value_box_is_over_the_zoom_where_a_small_canvas_has_no_room_beside_it(win, qtbot, tmp_path, size):
    """Double-click a hole beside or under the zoom: its box has room only where the zoom is. The field for the value,
    as much of it as the canvas is wide, is over the zoom, also once the canvas was scrolled a little (the smallest
    one: the box covers all of the zoom then) or until the box hid, and back. With the box hidden, and once Enter has
    kept the value, the hand, the zoom and Fit are all seen whole."""
    flow, _ = filter_flow(tmp_path)
    tab = open_in(win, flow)
    win.resize(*size)
    settle()
    zoom(tab, 100)
    spot = free_spot(tab)
    put_hole_at(tab, "filter", "threshold", spot.x(), spot.y())
    assert win.childAt(tab.view.viewport().mapTo(win, spot)) is tab.view.viewport(), "the hole is covered"
    field = part(box_for(qtbot, win, tab, "filter", "threshold", centre=False), QLineEdit, VALUE_FIELD)

    def field_is_on_top(when: str):
        canvas = tab.view.viewport().geometry()
        shown = rect_in(field, tab.view) & canvas
        assert shown.height() == field.height(), f"{when}: {shown} in {canvas}"
        assert shown.width() >= min(field.width(), canvas.width() - 30), f"{when}: {shown} in {canvas}"
        assert rect_in(tab.view.zoom_bar, tab.view).intersects(shown), f"{when}: the zoom is elsewhere"
        for at in (shown.topLeft(), shown.topRight(), shown.center(), shown.bottomLeft(), shown.bottomRight()):
            there = win.childAt(tab.view.mapTo(win, at))
            assert there is field, f"{when}: {there} is over the field"

    field_is_on_top("opened")
    down = tab.view.verticalScrollBar()
    top = down.value()
    down.setValue(top + 15)
    settle()
    field_is_on_top("scrolled a little")
    down.setValue(top + spot.y() + 45)
    settle()
    assert open_box(win) is None
    seen_whole(win, tab, "the box hidden with its hole")
    down.setValue(top)
    settle()
    field_is_on_top("back in view")
    QTest.keyClicks(QApplication.focusWidget(), "25")
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Return)
    settle()
    assert open_box(win) is None and tab.doc.blocks["filter"]["inputs"] == {"threshold": typed("text", "25")}
    seen_whole(win, tab, "the value kept")
    clean(win)
