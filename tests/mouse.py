"""The mouse of a test, as you use it."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def double_click_at(widget, at):
    """The second click of a double-click, and the button let go. Qt's own test double-click leaves it down, also for
    the tests that come after, and with a button down nothing that waits for the mouse to rest on it opens."""
    QTest.mouseDClick(widget, Qt.LeftButton, Qt.NoModifier, at)
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, at)
