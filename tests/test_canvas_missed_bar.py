"""The hand, the zoom and Fit over the smallest canvas the window gives them (docs/promises/canvas.yaml), seen in the
real editor window: when their row becomes two, and that the window never gets too small for them, nor stays larger than
they need, also with small and large text."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.test_canvas_faults import seen_whole, smallest_loaded  # noqa: E402
from tests.test_canvas_hand_and_view import one_block  # noqa: E402
from tests.test_local_blocks_editor import own_git  # noqa: E402
from tests.test_theme import as_found  # noqa: E402
from tests.test_typed_values_editor import settle  # noqa: E402
from tests.test_zoom import rect_in, room_for_the_canvas  # noqa: E402

assert own_git and as_found and room_for_the_canvas  # (fixtures these tests use: the panels float)


@pytest.fixture
def text(request, qapp):
    """The size of all text, in points, as a person sets it for the whole computer; then as it was."""
    before = QApplication.font()
    font = QFont(before)
    font.setPointSizeF(request.param)
    QApplication.setFont(font)
    yield
    QApplication.setFont(before)


def bar_whole(win, tab, when: str) -> tuple:
    """Where the hand, the zoom and Fit are, with the edge round them, and the visible canvas: they lie in it whole."""
    bar, canvas = rect_in(tab.view.zoom_bar, tab.view), tab.view.viewport().geometry()
    assert canvas.contains(bar), f"{when}: cut off: the hand, the zoom and Fit are at {bar}, the canvas at {canvas}"
    seen_whole(win, tab, when)
    return bar, canvas


@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("PN-4")
def test_the_controls_stay_in_one_row_until_the_canvas_has_no_room_for_it(win, tmp_path):
    """Open a flow in a wide window, then make the window narrower until the row of the hand, the zoom and Fit, as far
    from the canvas's right edge as before, reaches its left edge: it is still one row. One pixel less, and the row has
    no room: Fit goes under the others, and all of it is seen whole."""
    win.resize(1000, 700)
    tab = win.open_flow(one_block(tmp_path / "one.yaml"))
    settle()
    row, canvas = bar_whole(win, tab, "the wide window")
    white = canvas.right() - row.right()

    win.resize(win.width() - (row.left() - canvas.left()), win.height())
    settle()
    just, canvas = bar_whole(win, tab, "just room for the row")
    assert canvas.width() == row.width() + white, (canvas, row)
    assert just == row.translated(canvas.left() - row.left(), 0), f"{just} in {canvas}, not one row as {row}"

    win.resize(win.width() - 1, win.height())
    settle()
    two, canvas = bar_whole(win, tab, "a pixel too narrow for the row")
    assert two.height() > row.height() and two.width() < row.width(), f"{two} in {canvas}, not two rows of {row}"


@pytest.mark.usefixtures(own_git.__name__)
@pytest.mark.invariant("PN-1")
@pytest.mark.invariant("PN-4")
@pytest.mark.parametrize("look", [None, "Windows"], ids=["as it opens", "Qt's classic Windows look"])
@pytest.mark.parametrize("loaded", [False, True], ids=["today's flow", "a run's state loaded"])
@pytest.mark.parametrize("text", [6, 19], ids=["small text", "large text"], indirect=True)
def test_the_smallest_window_has_room_for_the_controls_whatever_the_size_of_the_text(win, qtbot, tmp_path, text, loaded,
                                                                                  look):
    """Set the text of your computer small or large, float the panels and make the window as small as it goes, also with
    a run's state loaded, whose bar shares the height with the canvas: the hand, the zoom and Fit are seen whole. Of
    the height they share, the canvas has no more than they need: less than half their own height is left empty."""
    if look:
        QApplication.setStyle(look)  # (as_found puts the former one back)
    if loaded:
        tab = smallest_loaded(win, qtbot, tmp_path)
    else:
        tab = win.open_flow(one_block(tmp_path / "one.yaml"))
        win.resize(1, 1)
        settle()
    bar, canvas = bar_whole(win, tab, "the smallest window")
    assert not loaded or canvas.height() - bar.height() < bar.height() / 2, f"{canvas} for {bar}"
