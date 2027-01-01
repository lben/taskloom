"""The screenshots of the proofs (Proof.shot in tests/proofs/conftest.py): one that cannot be made fails its own proof
and leaves nothing behind. A picture whose painter is still open when the error leaves is freed by Python later, in
the middle of another test: Qt says "Cannot destroy paint device that is being painted" there, and may crash. And the
frame that says where a close-up is from is seen in every theme."""

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QLabel, QPlainTextEdit

from tests.proofs.conftest import ZOOM_MARGIN, Proof
from tests.test_find_bar import contrast


class NoPicture(QPlainTextEdit):
    def grab(self):
        raise RuntimeError("no picture of it")


@pytest.mark.parametrize("shown, asked_for, error", [
    (QPlainTextEdit, lambda box: {"highlight": [(box, "not in the box")]}, "no line shows 'not in the box'"),
    (QPlainTextEdit, lambda box: {"zoom": (box, "not in the box")}, "no line shows 'not in the box'"),
    (QPlainTextEdit, lambda box: {"highlight": [box], "badges": [1, 2]}, "a badge for each outline"),
    (NoPicture, lambda box: {"over": QPlainTextEdit()}, "no picture of it"),
], ids=["outline", "zoom", "badges", "over"])
def test_a_screenshot_that_fails_leaves_no_picture_being_drawn(qtbot, request, shown, asked_for, error):
    """A proof asks for the outline of a text that is not there (or a zoom on it, a badge too many, a menu that cannot
    be drawn over the window): it fails and says so, and no picture it was making is still being drawn on."""
    box = shown()
    qtbot.addWidget(box)
    with pytest.raises((AssertionError, RuntimeError), match=error) as failed:
        Proof(request.node, "A title", "what was asked").shot(box, "A caption", **asked_for(box))
    pictures = [value for entry in failed.traceback for value in entry.locals.values() if isinstance(value, QImage)]
    assert pictures and not any(picture.paintingActive() for picture in pictures)


@pytest.mark.parametrize("ground", ["#ffffff", "#1e1f22"], ids=["light", "dark"])
def test_the_frame_of_a_close_up_is_seen_on_a_light_and_on_a_dark_picture(qtbot, request, tmp_path, ground):
    """A proof shows a part of the window bigger, in the light or in the dark theme: along each side of the frame that
    says where the part is from, no 30 pixels in a row look like the window behind it."""
    window, shown = QLabel(), QPixmap(400, 300)
    qtbot.addWidget(window)
    shown.fill(QColor(ground))
    window.setPixmap(shown)
    p = Proof(request.node, "A title", "what was asked")
    p.folder = tmp_path
    p.shot(window, "A caption", zoom=QRect(100, 100, 200, 100))
    picture = QImage(str(tmp_path / "01.png"))
    frame = QRect(100, 100, 200, 100).adjusted(-ZOOM_MARGIN, -ZOOM_MARGIN, ZOOM_MARGIN, ZOOM_MARGIN)
    across, down = range(frame.left() + 1, frame.right()), range(frame.top() + 1, frame.bottom())
    sides = {"top": [(x, frame.top() + 1) for x in across], "bottom": [(x, frame.bottom() - 1) for x in across],
             "left": [(frame.left() + 1, y) for y in down], "right": [(frame.right() - 1, y) for y in down]}
    for side, points in sides.items():
        seen = [contrast(picture.pixelColor(x, y), QColor(ground)) >= 3 for x, y in points]
        assert all(any(seen[k:k + 30]) for k in range(len(seen) - 29)), f"the frame's {side} side is not seen"
