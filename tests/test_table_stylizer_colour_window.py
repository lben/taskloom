"""The Table Stylizer's window for a colour of your own ("Other colour…", Qt's own window) while something else ends: a
run whose table has another column, or a look being imported. Both build the form again, and the button the window was
opened from with it: that waits until you have answered the window (docs/promises/table-stylizer.yaml).

In the editor's window and its windows, with the real colour window, offscreen."""

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QColorDialog, QToolButton  # noqa: E402

from taskloom import look_import  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, settle  # noqa: E402
from tests.test_table_look import (IMPORT, buttons_reading, click_cell, finish, header_fill,  # noqa: E402
                                   in_look_window, look_as_found, picks, said, showing, this_computer)
from tests.test_table_stylizer_clicks import bar, click_sample, on_text, ran  # noqa: E402
from tests.test_table_stylizer_editor import click, columns_view, config_of, group, one, wait_for  # noqa: E402
from tests.test_table_stylizer_editor import said as said_in_properties  # noqa: E402
from tests.test_table_stylizer_import import import_button, open_flow, reference  # noqa: E402

assert look_as_found and this_computer  # (fixtures: `this_computer` runs by itself, the Taskloom folder a made-up one)

MINE, THEIRS = "#123456", "#1f4e79"  # the colour picked in the window; the one of the look imported
WAIT = 60  # seconds a run or an import may take to end


def answered(where, end, ok: bool = True) -> bool:
    """Other colour… in the list of the first button Fill, and in its window the colour MINE. While it is open, what
    goes on ends (end(): lets it, and says whether it has), and most of a second goes by; then OK, or Cancel. Whether
    the window was still there to be answered."""
    since, there, began = [], [], time.monotonic()

    def look():
        window = QApplication.activeModalWidget()
        if not isinstance(window, QColorDialog):
            return
        if since or end():
            since.append(time.monotonic())
        if since and since[-1] - since[0] > 0.9 or time.monotonic() - began > WAIT:
            window.setCurrentColor(QColor(MINE))
            there.append(bool(since))
            window.accept() if ok else window.reject()

    button = next(b for b in where.findChildren(QToolButton) if b.accessibleName() == "Fill" and b.isVisible())
    other = next(a for a in button.menu().actions() if a.text() == "Other colour…")
    timer = QTimer(interval=30)
    timer.timeout.connect(look)
    timer.start()
    other.trigger()
    timer.stop()
    settle()  # (the form built again shows a turn later)
    return there == [True]


def columns_listed(win) -> int:
    """How many columns the Columns list shows; 0 while it is not there (a form built again shows a turn later)."""
    try:
        return columns_view(win).model().rowCount()
    except AssertionError:
        return 0


@pytest.mark.invariant("TS-11")
@pytest.mark.parametrize("of, ok, fills", [
    ("the form", True, {"header": {"fill": MINE}}),
    ("the bar", True, {"columns": {"team": {"fill": MINE}}}),
    ("the form", False, {}),
], ids=["the form's", "the bar's", "Cancel"])
def test_the_window_for_a_colour_stays_open_when_a_run_ends_with_another_column(win, qtbot, tmp_path, of, ok, fills):
    """The flow runs again while you choose a colour, and its table has a column more: the window stays until you
    answer it, and the colour chosen is set (Cancel: none is). Then the Columns list shows the new column."""
    ran_once, ended = tmp_path / "ran once", tmp_path / "ended"
    tab = ran(win, qtbot, tmp_path, "\n".join([
        "import pathlib, time",
        f"ran_once, ended = pathlib.Path({str(ran_once)!r}), pathlib.Path({str(ended)!r})",
        "again = ran_once.exists()",
        "ran_once.touch()",
        "while again and not ended.exists():",
        "    time.sleep(0.05)",
        "table = pl.DataFrame({'team': ['a', 'b'], **({'town': ['c', 'd']} if again else {})})",
        ""]))
    if of == "the bar":
        click_sample(win, on_text("team", 1))
    win.run_flow(tab)

    def end():
        ended.touch()
        return not tab.running

    stayed = answered(bar(win) if of == "the bar" else group(win, "Table settings"), end, ok)

    wait_for(lambda: columns_listed(win) == 2, WAIT, lambda: f"the Columns list shows {columns_listed(win)}, not 2")
    now = config_of(tab)
    clean(win)
    assert (stayed, now) == (True, fills)


class HeldImport:
    """Importing a look, held until end() lets it go on."""

    def __init__(self, monkeypatch, tmp_path):
        self.path = reference(tmp_path, "look.css", f"th {{ background-color: {THEIRS}; }}")
        picks(monkeypatch, self.path)
        self.go, self.is_read, read = threading.Event(), threading.Event(), look_import.read

        def held(path):
            self.go.wait(WAIT)
            try:
                return read(path)
            finally:
                self.is_read.set()

        monkeypatch.setattr(look_import, "read", held)

    def end(self) -> bool:
        self.go.set()
        return self.is_read.is_set()


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-12")
def test_the_window_for_a_colour_stays_open_when_an_import_ends(win, tmp_path, monkeypatch):
    """Import look from file… is still reading when you choose a colour: the window stays until you answer it. The
    colour chosen is set, then the look imported; one Undo leaves the colour chosen."""
    importing = HeldImport(monkeypatch, tmp_path)
    tab = open_flow(win, tmp_path)
    click(import_button(win))

    stayed = answered(group(win, "Table settings"), importing.end)

    wait_for(lambda: f"Imported the look of {importing.path.name}" in said_in_properties(win), WAIT,
             lambda: said_in_properties(win))
    fills = [config_of(tab)["header"]["fill"]]
    menu(win, "Undo").trigger()
    fills.append((config_of(tab).get("header") or {}).get("fill"))
    clean(win)
    assert (stayed, fills) == (True, [THEIRS, MINE])


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-12")
def test_the_window_for_a_colour_stays_open_when_an_import_ends_in_the_table_look_window(win, tmp_path, monkeypatch):
    """The same in the window of Table look: Edit… (Settings), whose Import from a file… is still reading."""
    importing, seen = HeldImport(monkeypatch, tmp_path), []

    def do(window):
        showing(window)
        click_cell(window, 0, 0)
        click(one(buttons_reading(window, IMPORT), QAbstractButton))
        seen.append(answered(window, importing.end))
        wait_for(lambda: f"Imported the look of {importing.path.name}" in " ".join(said(window).split()), WAIT,
                 lambda: said(window))
        seen.append(header_fill(window))
        finish(window, "Cancel")

    in_look_window(win, do, "Cancel")
    assert seen == [True, THEIRS]
