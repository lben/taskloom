"""Undo and Redo of what you type (docs/promises/field-undo.yaml, UN-1) in a text that holds an emoji or a letter with
its accent apart: Qt counts an emoji as two places, and one of several parts is up to eleven letters to Python."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtWidgets import QApplication, QGraphicsTextItem

import test_field_undo as field_undo
from test_field_undo import CODE_BLOCK, CODE_FIELD, CTRL, WINDOWS, go_into, here, key, redo, shown, undo
from test_field_undo_mutants import paste, show_panel, type_in
from test_html_template_formatting import template
from test_paths_editor_editing import clean, flow_file, select_only, settle
from tests.mouse import double_click_at

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)

PLAIN = "k"
SIGNS = {"an emoji": "😀", "a family": "👨\u200d👩\u200d👧", "an accent apart": "e\u0301"}


def places(text: str) -> int:
    """Its length as Qt counts."""
    return len(text.encode("utf-16-le")) // 2


def seen_now() -> tuple[str, int]:
    """What the field shows, and where its cursor is, as Qt counts."""
    w = here()
    box = w.scene().focusItem() if hasattr(w, "scene") else w
    return shown(), box.textCursor().position() if hasattr(box, "textCursor") else box.cursorPosition()


def at_once(sign: str):
    """`sign` typed as the system's list of emoji gives it: all of it at once, by no key."""
    event = QInputMethodEvent()
    event.setCommitString(sign)
    QApplication.sendEvent(here(), event)
    settle()


def go_after(text: str):
    """The cursor after `text`, which the field's begins with. (In a password an emoji is two dots: two presses.)"""
    key(Qt.Key_Home)
    for _ in range(places(text)):
        if seen_now()[1] < places(text):
            key(Qt.Key_Right)


def typed_between(sign):
    paste(f"a{sign}b{sign}c")
    go_after(f"a{sign}")
    type_in("xyz")


def typed_itself(sign):
    type_in("x")
    at_once(sign)
    type_in("y")
    at_once(sign)


def typed_in_parts(sign):
    for part in ("x", *sign, "y"):
        at_once(part)


def pasted(sign):
    paste(f"ab{sign}")
    type_in("x")
    go_after("a")
    paste(sign)
    type_in("y")


def deleted(sign):
    paste(f"a{sign}{sign}b{sign}")
    go_after(f"a{sign}{sign}")
    for _ in range(2 * places(sign)):  # (in a line, Backspace takes an emoji of several parts away one by one)
        if shown() != f"ab{sign}":
            key(Qt.Key_Backspace)
    go_after("ab")
    for _ in range(places(sign)):  # (in a password, Delete too)
        if shown() != "ab":
            key(Qt.Key_Delete)


def typed_over(sign):
    paste(f"a{sign}b")
    key(Qt.Key_A, CTRL)
    at_once(sign)
    type_in("x")


WAYS = [typed_between, typed_itself, typed_in_parts, pasted, deleted, typed_over]


def gone_through(sign: str) -> dict[str, list]:
    """What the field shows after each way to write in it, emptied first, and after each Undo back to the beginning,
    each Redo and each Undo again."""
    seen = {}
    for way in WAYS:
        key(Qt.Key_A, CTRL)
        key(Qt.Key_Delete)
        way(sign)
        seen[way.__name__] = [seen_now()]
        for press in [undo] * 6 + [redo] * 6 + [undo] * 6:  # (more than each has steps)
            press()
            seen[way.__name__].append(seen_now())
    return seen


def with_the_sign(seen: dict[str, list], sign: str) -> dict[str, list]:
    """What was seen with the plain letter, had it been `sign`."""
    def put(text):
        return text.replace(PLAIN, sign)

    return {way: [(put(text), places(put(text[:at]))) for text, at in states]
            for way, states in seen.items()}


def a_line(win, tmp_path, do):
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}))
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Description")
    do()


def in_properties(label, spec):
    def field(win, tmp_path, do):
        tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": {"position": [0, 0], **spec}}))
        win.resize(1400, 900)
        select_only(tab, "it")
        go_into(lambda: [win.properties], label)
        do()
    return field


def on_the_canvas(win, tmp_path, do):
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}, notes={
        "note": {"text": "words", "x": 0, "y": 300}}))
    win.resize(1400, 900)
    settle()
    text = next(i for i in tab.scene.items() if isinstance(i, QGraphicsTextItem) and i.toPlainText() == "words")
    middle = text.mapToScene(text.boundingRect().center())
    tab.view.centerOn(middle)
    settle()
    double_click_at(tab.view.viewport(), tab.view.mapFromScene(middle))
    settle()
    do()


def a_secret(win, tmp_path, do):
    def in_it(window):
        next(f for f in field_undo.fields_in(window).values() if f.secret).click()
        do()

    WINDOWS["NewKeyBox"](win, in_it)


FIELDS = {"a line": a_line, "a path": in_properties("Path", {"type": "data.read_file", "config": {"path": ""}}),
          "a code": in_properties(CODE_FIELD, {**CODE_BLOCK, "config": {"inputs": [], "code": ""}}),
          "a text of several lines": in_properties("Template", template("")), "a text on the canvas": on_the_canvas,
          "a secret": a_secret}


@pytest.mark.invariant("UN-1")
@pytest.mark.parametrize("sign", SIGNS)
@pytest.mark.parametrize("field", FIELDS)
def test_an_emoji_in_the_text_is_as_any_letter_to_undo(win, tmp_path, field, sign):
    """Type between two emoji; type an emoji among letters, all of it at once or part by part; paste one; delete one
    with Backspace and with Delete; type one over the whole text: each time Undo and Redo go through the same steps as
    with a plain letter in its place, and leave the cursor at the same letter."""
    seen = {}

    def do():
        for letter in (PLAIN, SIGNS[sign]):
            seen[letter] = gone_through(letter)

    FIELDS[field](win, tmp_path, do)
    assert seen[SIGNS[sign]] == with_the_sign(seen[PLAIN], SIGNS[sign])
    clean(win)


@pytest.mark.invariant("UN-1")
def test_a_passwords_field_goes_through_the_steps_a_line_goes_through(win, tmp_path):
    """The same ways to write, with a plain letter, in a line of text and in a password's field: each Undo and each Redo
    shows the same in both, with the cursor at the same letter."""
    seen = []
    for field in (a_line, a_secret):
        field(win, tmp_path, lambda: seen.append(gone_through(PLAIN)))
    in_a_line, in_a_password = seen
    assert in_a_password == in_a_line
    clean(win)


@pytest.mark.invariant("UN-1")
def test_a_letter_typed_in_the_middle_of_an_emoji_of_a_password(win, tmp_path):
    """In a password an emoji is two dots, and the cursor goes between them. A letter typed there takes the emoji's
    place; taken away again with Backspace, the emoji is back. Undo and Redo go through these steps."""
    seen = []

    def do():
        paste("a😀b")
        for press in (Qt.Key_Home, Qt.Key_Right, Qt.Key_Right):
            key(press)
        type_in("x")
        seen.append(shown())
        key(Qt.Key_Backspace)
        seen.append(shown())
        for press in (undo, undo, undo, redo, redo, redo):
            press()
            seen.append(shown())

    a_secret(win, tmp_path, do)
    assert seen == ["axb", "a😀b", "axb", "a😀b", "", "a😀b", "axb", "a😀b"]
