"""Undo of what is written into a field for you (docs/promises/field-undo.yaml, UN-1): what a button, a pick from a list
or a calendar, a file chosen, a paste or a cut changes in a field is a step of its own, not joined with what you type
before or after it, nor with the next one.

In the editor's window, with its own buttons and keys; the window that chooses a file is answered for it."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QFileDialog, QLineEdit, QPlainTextEdit, QStyle, QStyleOptionSpinBox,
                               QTabWidget, QToolButton)

import test_field_undo as field_undo
from test_amend_commit import a_repository, amend_box
from test_field_undo import CODE_FIELD, WINDOWS, here, go_into, key, redo, shown, steps, undo
from test_html_template_formatting import BUTTONS, answer_link, button, select, template
from test_paths_editor_editing import clean, flow_file, settle
from test_save_and_commit import needs_git

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)

UN1 = pytest.mark.invariant("UN-1")


def each_a_step(change, times: int = 2, typed=("a", "bc"), again=lambda: None):
    """In the field the keyboard is in: type a letter, make the change (`times` times), type two letters; Undo takes
    back each of the three alone, and Redo brings each back. (`again`: into the field, where the change took the
    keyboard out of it.)"""
    seen = [shown()]
    for do in (lambda: QTest.keyClicks(here(), typed[0]), *[change] * times, lambda: QTest.keyClicks(here(), typed[1])):
        do()
        settle()
        again()
        seen.append(shown())
    assert all(a != b for a, b in zip(seen, seen[1:])), f"nothing changed: {seen}"
    assert (steps(undo, len(seen) - 1), steps(redo, len(seen) - 1)) == (seen[-2::-1], seen[1:])


def back_into(roots, name: str):
    """Into the field again, where the change took the keyboard out (offscreen, a small window that closed does)."""
    if QApplication.activeWindow() is None or not isinstance(QApplication.focusWidget(), QLineEdit | QPlainTextEdit):
        go_into(roots, name)


@UN1
@pytest.mark.parametrize("over", ["a word selected", "nothing selected"])
@pytest.mark.parametrize("label", BUTTONS)
def test_a_formatting_button_is_a_step_of_its_own(win, tmp_path, label, over):
    """Each button over HTML Template's box, clicked after a letter typed and twice, on a word selected and on none."""
    tab = win.open_flow(flow_file(tmp_path / "email.yaml", {"body": template("Hi team")}))
    select(tab, "body")
    go_into(lambda: [win.properties], "Template")

    def click():
        if over == "a word selected":
            key(Qt.Key_Home)
            for _ in range(2):
                key(Qt.Key_Right, Qt.ShiftModifier)
        if label == "Link…":
            answer_link(win, "https://example.com")
        QTest.mouseClick(button(win, label), Qt.LeftButton)

    each_a_step(click, again=lambda: back_into(lambda: [win.properties], "Template"))
    clean(win)


@UN1
@pytest.mark.parametrize("what", ["words", "a letter", "words cut", "words by its menu"])
@pytest.mark.parametrize("name", [CODE_FIELD, "its name"])
def test_a_paste_and_a_cut_are_steps_of_their_own(win, tmp_path, name, what):
    """Ctrl+V of words and of a single letter, Ctrl+X, and Paste of the field's right-click menu: in the code of a
    block and in a line of text."""
    tab = field_undo.code_flow(win, tmp_path / "flow.yaml")
    assert tab is win.current
    name = name if name == CODE_FIELD else next(iter(field_undo.fields_in(win.properties)))
    go_into(lambda: [win.properties], name)
    key(Qt.Key_End)
    QApplication.clipboard().setText("x" if what == "a letter" else "some words")

    def change():
        if what == "words cut":
            key(Qt.Key_Left, Qt.ShiftModifier)
            QTest.keySequence(here(), QKeySequence(QKeySequence.Cut))
        elif what == "words by its menu":
            here().paste()  # (what its Paste calls)
        else:
            QTest.keySequence(here(), QKeySequence(QKeySequence.Paste))

    each_a_step(change)
    clean(win)


@UN1
def test_a_file_chosen_for_a_block_is_a_step_of_its_own(win, tmp_path, monkeypatch):
    """The … button beside a block's Path, twice, each time another file."""
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (asked.append(1) or f"/data/{len(asked)}.csv", ""))
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"write": {"type": "data.write_file"}}))
    select(tab, "write")
    beside = button(win, "…").parentWidget()
    name = next(n for n, f in field_undo.fields_in(win.properties).items() if f.widget.parentWidget() is beside)
    go_into(lambda: [win.properties], name)

    def choose():
        before = len(asked)
        while len(asked) == before:  # (after typing, the first click only ends the edit: the panel is drawn again)
            QTest.mouseClick(button(win, "…"), Qt.LeftButton)
            settle()

    each_a_step(choose, again=lambda: back_into(lambda: [win.properties], name))
    clean(win)


def in_the_window(win, name: str, do):
    done = []
    WINDOWS[name](win, lambda window: done.append(do(window)))
    win.message_boxes.clear()
    assert done, f"no {name}"


@UN1
def test_a_value_reset_is_a_step_of_its_own(win):
    """Reset beside a parameter, in the window that asks what to run with."""
    def reset(window):
        (name,), (button,) = field_undo.fields_in(window), window.findChildren(QToolButton)
        go_into(lambda: [window], name)
        each_a_step(lambda: QTest.mouseClick(button, Qt.LeftButton), times=1)

    in_the_window(win, "RunDialog", reset)


@UN1
@needs_git
def test_the_message_that_amend_writes_is_a_step_of_its_own(win, tmp_path):
    """Amend ticked, then unticked, in the window that commits: each writes the other message into the box."""
    win.open_flow(a_repository(tmp_path / "flows")[1])

    def tick(window):
        name = next(n for n, f in field_undo.fields_in(window).items() if isinstance(f.widget, QPlainTextEdit))
        go_into(lambda: [window], name)
        each_a_step(amend_box(window).click, again=lambda: back_into(lambda: [window], name))

    in_the_window(win, "CommitDialog", tick)


@UN1
def test_a_numbers_arrow_is_a_step_of_its_own(win):
    """The upper arrow of Settings' number of days, clicked between digits typed."""
    def up(window):
        box = window.keep_runs_for
        go_into(lambda: [window], next(n for n, f in field_undo.fields_in(window).items() if f.widget is box))
        option = QStyleOptionSpinBox()
        box.initStyleOption(option)
        arrow = box.style().subControlRect(QStyle.CC_SpinBox, option, QStyle.SC_SpinBoxUp, box).center()
        key(Qt.Key_A, Qt.ControlModifier)
        each_a_step(lambda: (QTest.mouseClick(box, Qt.LeftButton, pos=arrow), key(Qt.Key_End)), typed=("1", "34"))

    in_the_window(win, "SettingsDialog", up)


@UN1
@pytest.mark.parametrize("way", ["the mouse", "the arrow keys"])
def test_a_pick_from_a_list_that_takes_typing_is_a_step_of_its_own(win, tmp_path, way):
    """The calendar of Flow settings: typed, then one picked from its list, then another, typed on."""
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"code": field_undo.PYTHON}))
    tabs = next(t for t in win.findChildren(QTabWidget) if t.indexOf(win.flow_settings) >= 0)
    tabs.setCurrentWidget(win.flow_settings)
    settle()
    box, picks = go_into(lambda: [win.flow_settings], "Calendar").widget, iter(["GB", "US"])

    def pick():
        if way == "the arrow keys":
            return key(Qt.Key_Down)
        box.showPopup()
        settle()
        view = box.view()
        at = view.visualRect(box.model().index(box.findText(next(picks)), 0)).center()
        QTest.mouseMove(view.viewport(), at)
        QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=at)

    each_a_step(pick, times=1 if way == "the arrow keys" else 2,  # (its list begins anew once one is picked)
                again=lambda: back_into(lambda: [win.flow_settings], "Calendar"))
    clean(win)


@UN1
def test_a_letter_from_an_input_method_goes_on_with_the_typing(win, tmp_path):
    """An accent put on a letter by the system comes as no key, and is typing all the same: one step with the letters
    around it, and a button clicked right after it is one alone."""
    tab = win.open_flow(flow_file(tmp_path / "email.yaml", {"body": template("Hi")}))
    select(tab, "body")
    go_into(lambda: [win.properties], "Template")
    key(Qt.Key_End)

    def accent():
        event = QInputMethodEvent()
        event.setCommitString("é")
        QApplication.sendEvent(here(), event)

    QTest.keyClicks(here(), " caf")
    accent()
    QTest.keyClicks(here(), "s d")
    accent()
    QTest.mouseClick(button(win, "New line"), Qt.LeftButton)
    settle()
    seen = shown()
    assert steps(undo, 3) == ["Hi cafés dé", "Hi", "Hi"] and seen.replace("\n", "") == "Hi cafés dé<br>"
    clean(win)
