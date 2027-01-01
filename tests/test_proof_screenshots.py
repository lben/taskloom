"""The screenshots of the proofs (Proof.shot in tests/proofs/conftest.py): one that cannot be made fails its own proof
and leaves nothing behind. A picture whose painter is still open when the error leaves is freed by Python later, in
the middle of another test: Qt says "Cannot destroy paint device that is being painted" there, and may crash."""

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QPlainTextEdit

from tests.proofs.conftest import Proof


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
