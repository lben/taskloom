"""Undo and Redo of what you type (docs/promises/field-undo.yaml, UN-1 and UN-2), to the letter: which letters are one
step, where the cursor is after each Undo and Redo, what a number not set goes back to, and which of two fields that
look alike a step belongs to.

All in the editor's window and its windows, with keys and clicks. Places are counted as Qt does: an emoji is 2."""

import copy

import pytest
import yaml
from PySide6.QtCore import QDate, QPointF, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDateEdit, QGraphicsTextItem, QInputDialog,
                               QLineEdit, QPlainTextEdit, QPushButton, QTabWidget, QWidget)

import test_credentials_window as credentials
import test_field_undo as field_undo
import test_source_diff as source_diff
from taskloom.editor.document import FlowDocument
from test_field_undo import (CODE_BLOCK, CODE_FIELD, CTRL, SHIFT, WINDOWS, WITH_A_PASSWORD, Field, adds_a_row, beside,
                             click_the_canvas, fields_in, flow_now, go_into, here, in_a_password, kept_in_memory, key,
                             leave_for_another, password_field, ready_for_windows, redo, replace, shown, steps, undo)
from test_field_undo_rest import (FOR_A_FLOW, NamesAndValues, click_button, in_front, into_it, number_format,
                                  of_the_column, pick, show_tab, two_flows, two_of_them)
from test_find_bar import open_find
from test_html_template_formatting import button, template
from test_paste_at_cursor import choose_from_edit_menu
from test_paths_editor_editing import clean, error_shown, flow_file, menu, right_click, saved, select_only, settle
from test_save_and_commit import needs_git, windows_opened
from test_stylizer_form_any_number import BASE
from test_table_look import click_cell, look_bar, look_more, look_scope
from test_table_stylizer_clicks import ran
from test_table_stylizer_editor import choose, config_of, open_rule, rule_box, table_code
from test_table_stylizer_editor import flow as stylizer_flow
from test_table_stylizer_editor import opened as stylizer_opened
from test_zoom import wheel
from tests.mouse import double_click_at

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)

UN1, UN2 = pytest.mark.invariant("UN-1"), pytest.mark.invariant("UN-2")
HARD_SPACE = "\xa0"


# --- typing, and what the field shows then ---------------------------------------------------------------------------

def type_in(text: str):
    QTest.keyClicks(here(), text)
    settle()


def paste(text: str):
    QApplication.clipboard().setText(text)
    QTest.keySequence(here(), QKeySequence(QKeySequence.Paste))
    settle()


def seen_now() -> tuple[str, int]:
    """What the field shows, and where its cursor is."""
    w = here()
    if isinstance(w, QPlainTextEdit):
        return shown(), w.textCursor().position()
    return shown(), (w if isinstance(w, QLineEdit) else w.findChild(QLineEdit)).cursorPosition()


def after(press, times: int = 1) -> list[tuple[str, int]]:
    """What it shows, and where the cursor is, after each of `times` presses."""
    seen = []
    for _ in range(times):
        press()
        seen.append(seen_now())
    return seen


def field_with(win, tmp_path, label: str, text: str):
    """The keyboard in the field `label` of a block, a text of many lines (Code) or a line (Path), holding `text`."""
    spec = {**CODE_BLOCK, "config": {"inputs": [], "code": text}} if label == CODE_FIELD else {
        "type": "data.read_file", "position": [0, 0], "config": {"path": text}}
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": spec}))
    win.resize(1400, 900)
    select_only(tab, "it")
    go_into(lambda: [win.properties], label)
    return tab


def leave_and_come_back(panel, label: str):
    leave_for_another(panel, but=label)
    go_into(lambda: [panel], label)


def show_panel(win, panel):
    """Click the tab of a panel that shares its place with others."""
    tabs = next(t for t in win.findChildren(QTabWidget) if t.indexOf(panel) >= 0)
    tabs.setCurrentWidget(panel)
    settle()


BOTH = pytest.mark.parametrize("label", [CODE_FIELD, "Path"])


@pytest.fixture
def only_one_redo_key(monkeypatch):
    """A system whose own Redo is Ctrl+Shift+Z alone, as a Mac's."""
    monkeypatch.setattr(QKeySequence, "keyBindings", staticmethod(lambda _key: [QKeySequence("Ctrl+Shift+Z")]))


@UN1
def test_ctrl_y_redoes_where_the_system_has_another_key_for_it(only_one_redo_key, win, tmp_path):
    """Where the system's own Redo is Ctrl+Shift+Z alone, Ctrl+Y brings back what Undo took, in a field and on the
    canvas."""
    tab = field_with(win, tmp_path, "Path", "x")
    replace("y")
    seen = [*steps(undo, 1), *steps(lambda: redo("Ctrl+Y"), 1)]
    menu(win, "Delete").trigger()
    click_the_canvas(tab)
    undo()
    seen.append(list(tab.doc.blocks))
    redo("Ctrl+Y")
    assert [*seen, list(tab.doc.blocks)] == ["x", "y", ["it"], []]
    clean(win)


# --- which letters are one step, and where the cursor is -------------------------------------------------------------

@UN1
@BOTH
def test_letters_typed_before_others_are_one_step_with_the_cursor_where_they_went(win, tmp_path, label):
    """Type xyz in the middle of "one two": Undo takes the three away and leaves the cursor there, Redo brings them back
    with the cursor after them. The same for a letter typed at the start, though the text begins with that very one."""
    field_with(win, tmp_path, label, "one two")
    key(Qt.Key_Home)
    for _ in "one":
        key(Qt.Key_Right)
    type_in("xyz")
    typed, start = ("onexyz two", 6), ("one two", 3)
    assert (seen_now(), after(undo), after(redo)) == (typed, [start], [typed])
    key(Qt.Key_Home)
    type_in("o")
    twice = ("oonexyz two", 1)
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (twice, [("onexyz two", 0), start], [typed, twice])
    clean(win)


@UN1
@BOTH
def test_the_cursor_is_after_the_emoji_that_what_is_typed_came_after(win, tmp_path, label):
    """Type xyz after an accent and an emoji: Undo leaves the cursor after the emoji, Redo after the z."""
    field_with(win, tmp_path, label, "é😀")
    key(Qt.Key_End)
    type_in("xyz")
    typed = ("é😀xyz", 6)
    assert (seen_now(), after(undo), after(redo)) == (typed, [("é😀", 3)], [typed])
    clean(win)


@UN1
@BOTH
def test_a_letter_typed_over_a_word_that_ends_in_it_leaves_the_cursor_after_it(win, tmp_path, label):
    """Type o over the word two: Undo brings the word back with the cursor after it, Redo leaves it after the o."""
    field_with(win, tmp_path, label, "one two x")
    key(Qt.Key_Home)
    for _ in "one ":
        key(Qt.Key_Right)
    for _ in "two":
        key(Qt.Key_Right, SHIFT)
    type_in("o")
    typed = ("one o x", 5)
    assert (seen_now(), after(undo), after(redo)) == (typed, [("one two x", 7)], [typed])
    clean(win)


@UN1
def test_undo_of_a_change_made_on_the_canvas_leaves_the_cursor_at_the_end(win, tmp_path):
    """Type "six two" over "one two" and take it back with Undo on the canvas. Back in the field, Undo shows what was
    typed, with the cursor at its end, though its last letters are the same."""
    tab = field_with(win, tmp_path, "Path", "one two")
    replace("six two")
    click_the_canvas(tab)
    undo()
    select_only(tab, "it")
    go_into(lambda: [win.properties], "Path")
    assert (shown(), after(undo)) == ("one two", [("six two", 7)])
    clean(win)


@UN1
@BOTH
def test_letters_deleted_one_after_another_are_one_step(win, tmp_path, label):
    """Backspace three times at the end: one Undo brings the three back, Redo takes them away. Delete twice at the
    start: one step too. A Backspace elsewhere is a step of its own, and so is one right after typing."""
    field_with(win, tmp_path, label, "one two")
    key(Qt.Key_End)
    for _ in "two":
        key(Qt.Key_Backspace)
    assert (after(undo), after(redo), after(undo)) == ([("one two", 7)], [("one ", 4)], [("one two", 7)])
    key(Qt.Key_Home)
    for _ in "on":
        key(Qt.Key_Delete)
    assert (after(undo), after(redo)) == ([("one two", 2)], [("e two", 0)])
    key(Qt.Key_End)
    key(Qt.Key_Backspace)
    assert (after(undo, 2), after(redo, 2)) == ([("e two", 5), ("one two", 2)], [("e two", 0), ("e tw", 4)])
    type_in("ab")
    key(Qt.Key_Backspace)
    deleted, typed = ("e twa", 5), ("e twab", 6)
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (deleted, [typed, ("e tw", 4)], [typed, deleted])
    clean(win)


@UN1
@BOTH
def test_what_is_typed_after_an_undo_or_a_visit_elsewhere_is_a_step_of_its_own(win, tmp_path, label):
    """Type ab, an x before it, Undo, then a c at the end: Undo takes away the c, then ab. Go to another field, come
    back and type a d right after the c: it is a step of its own."""
    field_with(win, tmp_path, label, "")
    type_in("ab")
    key(Qt.Key_Home)
    type_in("x")
    assert after(undo) == [("ab", 0)]
    key(Qt.Key_End)
    type_in("c")
    assert (after(undo, 2), after(redo, 2)) == ([("ab", 2), ("", 0)], [("ab", 2), ("abc", 3)])
    leave_and_come_back(win.properties, label)
    key(Qt.Key_End)
    type_in("d")
    assert (seen_now(), after(undo, 3)) == (("abcd", 4), [("abc", 3), ("ab", 2), ("", 0)])
    clean(win)


@UN1
@BOTH
@pytest.mark.parametrize("how", ["the key", "the menu"])
def test_a_paste_is_a_step_of_its_own(win, tmp_path, label, how):
    """Paste k in an empty field, then type l: two steps. Type ab, paste a c, type de: three."""
    def pasted(text):
        if how == "the key":
            return paste(text)
        QApplication.clipboard().setText(text)
        here().paste()  # (what the item of its right-click menu does)
        settle()

    field_with(win, tmp_path, label, "")
    pasted("k")
    type_in("l")
    assert (seen_now(), after(undo, 3)) == (("kl", 2), [("k", 1), ("", 0), ("", 0)])
    type_in("ab")
    pasted("c")
    type_in("de")
    assert (seen_now(), after(undo, 4)) == (("abcde", 5), [("abc", 3), ("ab", 2), ("", 0), ("", 0)])
    clean(win)


@UN1
@BOTH
def test_undo_of_the_edit_menu_takes_back_what_was_just_typed(win, qtbot, tmp_path, label):
    """Type in a field and, without leaving it, click Edit in the menu bar: the flow holds what was typed as the menu
    opens, as it does when you leave the field, so its Undo takes that back, and its Redo brings it again."""
    tab = field_with(win, tmp_path, label, "x")
    (key_of,) = {"code", "path"} & set(tab.doc.blocks["it"]["config"])
    type_in("yz")
    seen = [tab.doc.blocks["it"]["config"][key_of]]
    for words in ("Undo", "Redo"):
        choose_from_edit_menu(win, qtbot, words)
        seen.append(tab.doc.blocks["it"]["config"][key_of])
    assert seen == ["x", "x", "xyz"]
    clean(win)


@UN1
def test_a_new_line_begins_a_step(win, tmp_path):
    """Type ab, Enter and cd in a code: the new line and cd are one step, ab the one before."""
    field_with(win, tmp_path, CODE_FIELD, "")
    type_in("ab")
    key(Qt.Key_Return)
    type_in("cd")
    typed = ("ab\ncd", 5)
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (typed, [("ab", 2), ("", 0)], [("ab", 2), typed])
    clean(win)


@UN1
def test_a_letter_typed_with_altgr_goes_on_with_the_typing(win, tmp_path):
    """On a keyboard whose @ is typed with AltGr (Ctrl and Alt, as Windows tells it), a@b is one step."""
    field_with(win, tmp_path, "Path", "")
    type_in("a")
    QTest.keyClick(here(), "@", CTRL | Qt.AltModifier)
    type_in("b")
    assert (seen_now(), after(undo), after(redo)) == (("a@b", 3), [("", 0)], [("a@b", 3)])
    clean(win)


@UN1
@pytest.mark.parametrize("start", ["", "northern"])
def test_a_word_completed_is_one_step_with_the_letters_typed(win, tmp_path, start):
    """Flow settings' Calendar completes the "no" you type to north. End, and xy after it: one Undo gives back what the
    field held before, and there is nothing more to undo. Type an n and leave it completed: one step as well."""
    win.home.calendars_dir.mkdir(parents=True, exist_ok=True)
    for name in ("north", "northern"):
        (win.home.calendars_dir / f"{name}.yaml").write_text("holidays: []\n")
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}, **({"calendar": start} if start else {})))
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Calendar")
    before = (start, len(start))
    key(Qt.Key_A, CTRL)
    type_in("no")
    assert (seen_now(), here().lineEdit().selectedText()) == (("north", 2), "rth")
    key(Qt.Key_End)
    type_in("xy")
    typed = ("northxy", 7)
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (typed, [before] * 2, [typed] * 2)
    undo()
    key(Qt.Key_A, CTRL)
    type_in("n")
    leave_and_come_back(win.flow_settings, "Calendar")
    completed = ("north", 5)
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (completed, [before] * 2, [completed] * 2)
    assert tab.doc.data["calendar"] == "north"
    clean(win)


@UN1
@pytest.mark.parametrize("start", ["", "north"])
def test_a_word_completed_is_one_step_also_when_another_window_comes_in_front(win, tmp_path, start):
    """Flow settings' Calendar completes the "no" you type to north. Go to another window and come back: one Undo gives
    back what the field held before, and Redo north. Typed over that very north, nothing changed: there is no step."""
    win.home.calendars_dir.mkdir(parents=True, exist_ok=True)
    (win.home.calendars_dir / "north.yaml").write_text("holidays: []\n")
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}, **({"calendar": start} if start else {})))
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Calendar")
    key(Qt.Key_A, CTRL)
    type_in("no")
    assert (shown(), here().lineEdit().selectedText()) == ("north", "rth")
    other = QWidget()
    try:
        for window in (other, win):
            window.show()
            window.activateWindow()
            assert QTest.qWaitForWindowActive(window)
            settle()
    finally:
        other.deleteLater()
    assert (shown(), steps(undo, 2), steps(redo, 2)) == ("north", [start] * 2, ["north"] * 2)


@UN1
def test_a_line_you_left_is_written_anew_while_you_are_in_a_code(win, tmp_path):
    """Type a Calendar in Flow settings, then a code, and leave it: the flow takes the code, and Flow settings writes
    all its fields anew, the keyboard still in the code. Each of the two has its own step."""
    tab = field_with(win, tmp_path, CODE_FIELD, "x = 1")
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Calendar")
    replace("US")
    show_panel(win, win.properties)
    go_into(lambda: [win.properties], CODE_FIELD)
    replace("x = 2")
    leave_and_come_back(win.properties, CODE_FIELD)
    seen = [tab.doc.data["calendar"], tab.doc.blocks["it"]["config"]["code"], *steps(undo, 2)]
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Calendar")
    assert [*seen, *steps(undo, 2)] == ["US", "x = 2", "x = 1", "x = 1", "", ""]
    clean(win)


# --- what a key or a button writes over several lines ----------------------------------------------------------------

def every_line(top_first: bool = True):
    """Select every line, from the top or from the end."""
    key(Qt.Key_Home if top_first else Qt.Key_End, CTRL)
    key(Qt.Key_End if top_first else Qt.Key_Home, CTRL | SHIFT)


@UN1
@pytest.mark.parametrize("text, top_first, undone, redone", [
    ("aa\nbb\ncc", True, ("aa\nbb\ncc", 6), ("    aa\n    bb\n    cc", 18)),
    ("a\n😀\ncc", False, ("a\n😀\ncc", 5), ("    a\n    😀\n    cc", 17))], ids=["from the top", "from the end"])
def test_tab_over_several_lines_is_one_step(win, tmp_path, text, top_first, undone, redone):
    """Select every line of a code and press Tab before anything else: they move in. One Undo moves all of them back,
    Redo in again, with the cursor in the last line changed."""
    field_with(win, tmp_path, CODE_FIELD, text)
    every_line(top_first)
    key(Qt.Key_Tab)
    assert (shown(), after(undo), after(redo)) == (redone[0], [undone], [redone])
    clean(win)


@UN1
def test_a_line_broken_by_shift_enter_and_a_hard_space_keep_their_places(win, tmp_path):
    """Type a code with a line begun by Shift+Enter and with a hard space pasted in; Tab over all of it, Undo, Redo:
    each step before is still taken back to the letter, with the cursor in its place."""
    field_with(win, tmp_path, CODE_FIELD, "")
    type_in("aa")
    key(Qt.Key_Return)
    type_in("bb")
    key(Qt.Key_Return, SHIFT)
    type_in("b")
    paste(HARD_SPACE)
    type_in("b")
    key(Qt.Key_Return)
    type_in("cc")
    text = "aa\nbb\nb b\ncc"  # (Qt gives a hard space as a space)
    assert seen_now() == (text, 12)
    every_line()
    key(Qt.Key_Tab)
    moved = "    " + text.replace("\nbb", "\n    bb").replace("\ncc", "\n    cc")
    assert (seen_now(), after(undo), after(redo)) == ((moved, 24), [(text, 10)], [(moved, 22)])
    assert after(undo, 6) == [(text, 10), (text[:9], 9), (text[:8], 8), (text[:7], 7), ("aa\nbb", 5), ("aa", 2)]
    clean(win)


@UN1
def test_a_line_broken_by_shift_enter_is_as_it_was_on_coming_back(win, tmp_path):
    """The same text, left at its hard space: coming back adds no step, and each before is taken back."""
    field_with(win, tmp_path, CODE_FIELD, "")
    type_in("a")
    key(Qt.Key_Return, SHIFT)
    type_in("b")
    paste(HARD_SPACE)
    leave_and_come_back(win.properties, CODE_FIELD)
    assert (seen_now(), after(undo, 4)) == (("a\nb ", 4), [("a\nb", 3), ("a", 1), ("", 0), ("", 0)])
    clean(win)


@UN1
@pytest.mark.parametrize("away", [False, True], ids=["at once", "after the keyboard was away"])
def test_what_the_bold_button_writes_is_one_step(win, tmp_path, away):
    """Select an e-mail template's text and press B: one Undo takes both of its tags away, and Redo brings them back;
    also where the keyboard had left the window in between."""
    tab = win.open_flow(flow_file(tmp_path / "email.yaml", {"it": template("<b>team</b>")}))
    select_only(tab, "it")
    go_into(lambda: [win.properties], "Template")
    key(Qt.Key_A, CTRL)
    if away:
        box = here()
        box.clearFocus()
        box.setFocus(Qt.ActiveWindowFocusReason)
    QTest.mouseClick(button(win, "B"), Qt.LeftButton)
    settle()
    bold = "<b><b>team</b></b>"
    assert (seen_now(), after(undo), after(redo)) == ((bold, 14), [("<b>team</b>", 11)], [(bold, 18)])
    clean(win)


# --- numbers, dates and values not set -------------------------------------------------------------------------------

@UN1
def test_a_date_typed_part_by_part_is_taken_back_and_brought_again(win, tmp_path):
    """In Parameters' Preview as of, type the day, a letter a step; go away, come back and type a year. Undo passes
    over the years half typed, which the box does not show, and goes on through the day's letters; so does Redo."""
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}, params={"day": {"type": "date", "value": ""}}))
    win.resize(1500, 1000)
    show_panel(win, win.parameters)
    box = win.parameters.as_of
    box.setDate(QDate(2031, 3, 14))
    name = next(name for name, field in fields_in(win.parameters).items() if field.widget is box)

    def said(year, day):
        return box.locale().toString(QDate(year, 3, day), box.displayFormat())

    def at_the_end(text):
        return text, len(text)

    go_into(lambda: [win.parameters], name)
    box.setSelectedSection(QDateEdit.DaySection)
    type_in("15")
    start, half, typed = at_the_end(said(2031, 14)), at_the_end(said(2031, 14)[:-1]), at_the_end(said(2031, 15))
    assert (seen_now(), after(undo, 2), after(redo, 2)) == (typed, [half, start], [half, typed])
    leave_and_come_back(win.parameters, name)
    box.setSelectedSection(QDateEdit.YearSection)
    type_in("2032")
    year, before_it = (said(2032, 15), len(typed[0]) - 5), (typed[0], len(typed[0]) - 6)  # (after 2032-, after 2031)
    assert (seen_now(), after(undo, 3), after(redo, 3)) == (year, [before_it, half, start], [half, typed, year])
    clean(win)


TRIES_WRONG = "Tries: write a whole number, 1 or more (without a limit it might never end)"


@UN1
@pytest.mark.parametrize("tries", [None, 4])
def test_undo_back_to_a_number_not_set_is_no_mistake(win, tmp_path, tries):
    """A Splitter's Tries must be a number once you write one. Not set in the flow, a 5 typed and taken back again is no
    mistake, and it is not set after. Emptied by hand it is one, also right after an Undo, and the flow keeps what it
    held."""
    config = {"if_one_fails": "try it again after the others", **({"tries": tries} if tries else {})}
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.splitter", "position": [0, 0], "config": config}}))
    select_only(tab, "it")
    label = next(name for name in fields_in(win.properties) if "Tries" in name)

    def left():
        leave_for_another(win.properties, but=label)
        said = error_shown(win)
        return said, tab.doc.blocks["it"]["config"].get("tries")

    go_into(lambda: [win.properties], label)
    start = str(tries or "")
    type_in("5")
    assert (seen_now(), after(undo)) == ((start + "5", len(start) + 1), [(start, len(start))])
    assert left() == ("", tries)
    go_into(lambda: [win.properties], label)
    type_in("5")
    undo()
    type_in("7")
    replace("")
    assert left() == (TRIES_WRONG, tries)
    clean(win)


SIZE = "Font: (2)"


def size_box(win, tmp_path):
    """The Table Stylizer's form, the size of its font not set: the tab, a way into the size's box, and what the flow
    holds as its size once you have left it."""
    tab = stylizer_opened(win, stylizer_flow(tmp_path / "flow.yaml", "table = None", {}))

    def enter():
        go_into(lambda: [win.properties], SIZE)

    def left():
        leave_for_another(win.properties, but=SIZE)
        return config_of(tab).get("table", {}).get("size")

    return tab, enter, left


@UN1
def test_a_number_typed_after_undo_brought_back_that_it_is_not_set_is_the_flows(win, tmp_path):
    """The size of a table's font, not set: type 20 and take it back: it is not set. Type a 20, take it back and type
    15: the flow holds 15. Enter pressed right after an Undo changes nothing and
    leaves the keyboard there, and what is typed then is the flow's too."""
    tab, enter, left = size_box(win, tmp_path)
    enter()
    start = shown()
    replace("20")
    assert (steps(undo, 1), left()) == ([start], None)
    enter()
    replace("20")
    undo()
    replace("15")
    key(Qt.Key_Return)
    assert left() == 15
    enter()
    replace("20")
    undo()
    box, held = here(), flow_now(tab)
    key(Qt.Key_Return)
    assert here() is box and flow_now(tab) == held
    replace("30")
    key(Qt.Key_Return)
    assert left() == 30
    clean(win)


@UN1
def test_typing_after_undo_leaves_the_steps_taken_back_behind(win, tmp_path):
    """Type 10, 20 and 30 as a font's size, leaving the box each time; Undo twice, then type 40 and 50 there: Undo gives
    40, and once you leave, the flow holds 40."""
    _, enter, left = size_box(win, tmp_path)
    for size in (10, 20, 30):
        enter()
        replace(str(size))
        assert left() == size
    enter()
    assert steps(undo, 2) == ["20", "10"]
    replace("40")
    replace("50")
    assert (steps(undo, 1), left()) == (["40"], 40)
    clean(win)


@UN1
def test_past_the_limit_the_first_step_left_holds_its_own_number(win, tmp_path, monkeypatch):
    """With room for two steps in a field: type 15, 16 and 17 as a font's size, which was not set. Undo goes back to 15,
    the oldest left, and no further, and the flow holds 15."""
    monkeypatch.setattr("taskloom.editor.field_undo.STEPS", 2)
    _, enter, left = size_box(win, tmp_path)
    enter()
    for size in ("15", "16", "17"):
        replace(size)
    assert (steps(undo, 3), left()) == (["16", "15", "15"], 15)
    clean(win)


@UN1
def test_a_font_emptied_that_was_not_set_changes_nothing(win, tmp_path):
    """The Stylizer's font, not set: a space typed over it, then Enter, is no font: the flow is as it was."""
    tab = stylizer_opened(win, stylizer_flow(tmp_path / "flow.yaml", "table = None", {}))
    before = flow_now(tab)
    go_into(lambda: [win.properties], "Font:")
    replace(" ")
    key(Qt.Key_Return)
    leave_for_another(win.properties, but="Font:")
    assert flow_now(tab) == before
    clean(win)


@UN1
def test_each_turn_of_the_wheel_is_a_step_of_the_zooms_field(win, tmp_path):
    """The keyboard in the canvas's zoom, turn the mouse wheel over the canvas twice: Undo there goes back through what
    the field showed, one turn at a time."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}))
    win.resize(1400, 900)
    settle()
    percent = tab.view.zoom_bar.percent
    Field(percent).click()
    seen = [shown()]
    for _ in range(2):
        wheel(tab.view, up=True)
        settle()
        seen.append(shown())
    assert here() is percent and len(set(seen)) == 3
    assert steps(undo, 3) == [seen[1], seen[0], seen[0]]
    clean(win)


# --- passwords -------------------------------------------------------------------------------------------------------

@UN2
def test_a_credentials_value_left_and_typed_anew_is_the_one_saved(win):
    """In Credentials, type a value, go to another field, come back and type another one: Save stores the second. The
    eye pressed, which shows the value: Undo takes back what you type and Redo brings it back; once you have left the
    field both do nothing, and the text taken back is nowhere in Taskloom's memory."""
    secrets = ["-".join((which, "value", "typed")) for which in ("first", "second", "third")]
    win.home.set_secret("UAT.key", "a-value-of-uat")
    seen = {}

    def which(texts) -> list[int]:  # (the texts themselves would be in memory)
        return [secrets.index(text) + 1 for text in texts]

    def do(window):
        def row():
            return credentials.row(window, "key")

        for secret in secrets[:2]:
            Field(credentials.value_box(row())).click()
            replace(secret)
            leave_for_another(window, but="")
        QTest.mouseClick(credentials.eye(row()), Qt.LeftButton)
        settle()
        Field(credentials.value_box(row())).click()
        seen["shown"] = which([shown()])
        replace(secrets[2])
        seen["typing"] = which([*steps(undo, 1), *steps(redo, 1), *steps(undo, 1)])
        leave_for_another(window, but="")
        seen["kept"] = kept_in_memory(secrets[2])
        Field(credentials.value_box(row())).click()
        seen["came back"] = which([*steps(undo, 2), *steps(redo, 2)])
        click_button(window, "Save")

    windows_opened(win, lambda: menu(win, "Credentials…").trigger(), do)
    win.message_boxes.clear()
    assert seen == {"shown": [2], "typing": [2, 3, 2], "kept": [], "came back": [2] * 4}
    assert which([win.home.get_secret("UAT.key")]) == [2]


@UN1
@UN2
@pytest.mark.parametrize("ends", ["left", "closed"])
@pytest.mark.parametrize("name", WITH_A_PASSWORD)
def test_what_you_delete_in_a_passwords_field_comes_back_until_you_leave_it(win, tmp_path, name, ends):
    """In a password's field, delete with Backspace the one letter typed, then the last three of a word, then some that
    are selected, then all of it: Undo brings each back and Redo takes it away again, as in any field. Once you leave
    the field, or close the window while you are in it, the word is nowhere in Taskloom's memory, and Undo does
    nothing."""
    ready_for_windows(win, tmp_path)
    word = "-".join(("some", "pass", "word"))
    seen, names = {}, {"": "nothing", "x": "x", word: "the word", word[:-3]: "its start", word[5:]: "its end"}

    def which(texts) -> list[str]:  # (the texts themselves would be in memory)
        return [names.get(text, f"{len(text)} letters") for text in texts]

    def do(window):
        type_in("x")
        key(Qt.Key_Backspace)
        seen["a letter"] = which([shown(), *steps(undo, 2), *steps(redo, 2)])
        type_in(word)
        for _ in range(3):
            key(Qt.Key_Backspace)
        seen["three letters"] = which([shown(), *steps(undo, 1), *steps(redo, 1), *steps(undo, 1)])
        key(Qt.Key_Home)
        for _ in range(5):
            key(Qt.Key_Right, SHIFT)
        key(Qt.Key_Delete)
        seen["some selected"] = which([shown(), *steps(undo, 1), *steps(redo, 1), *steps(undo, 1)])
        replace("")
        seen["all of it"] = which([shown(), *steps(undo, 1), *steps(redo, 1), *steps(undo, 1)])
        replace("another")
        if ends == "left":
            leave_for_another(window, but="")
            next(w for w in window.findChildren(QPushButton) if w.isVisible()).setFocus(Qt.TabFocusReason)
            settle()
            seen["kept"] = kept_in_memory(word)
            password_field(window).click()
            now = shown()
            seen["came back"] = [text for text in [*steps(undo, 2), *steps(redo, 2)] if text != now]

    in_a_password(win, name, do)
    seen["kept once closed"] = kept_in_memory(word)
    assert seen == {"a letter": ["nothing", "x", "nothing", "x", "nothing"],
                    "three letters": ["its start", "the word", "its start", "the word"],
                    "some selected": ["its end", "the word", "its end", "the word"],
                    "all of it": ["nothing", "the word", "nothing", "the word"],
                    **({"kept": [], "came back": []} if ends == "left" else {}), "kept once closed": []}


# --- which field a step belongs to -----------------------------------------------------------------------------------

@UN1
def test_a_field_keeps_its_steps_when_others_come_above_it(win, tmp_path):
    """In a Check Table, type a Date column, then tick Row count, whose settings come above it: Undo in At least, now
    where the Date column was, does nothing; in Date column it takes back what was typed there."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "checks.check_table", "position": [0, 0], "config": {"freshness": True}}}))
    win.resize(1400, 900)
    select_only(tab, "it")
    go_into(lambda: [win.properties], "Date column")
    replace("day")
    (row_count,) = [b for b in win.properties.findChildren(QCheckBox) if b.isVisible()
                    and "Row count" in (b.text(), beside(b))]
    row_count.click()
    settle()
    go_into(lambda: [win.properties], "At least")
    assert steps(undo, 1) == [""]
    go_into(lambda: [win.properties], "Date column")
    assert steps(undo, 2) + steps(redo, 1) == ["", "", "day"]
    clean(win)


@UN1
def test_a_field_keeps_its_steps_when_a_group_comes_above_its_own(win, tmp_path):
    """Type a Python Code block's Timeout, then give the block an input, whose value gets a group of its own above:
    Undo in Timeout still takes back what was typed."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK}))
    win.resize(1400, 1100)
    select_only(tab, "it")
    go_into(lambda: [win.properties], "Timeout")
    replace("5m")
    go_into(lambda: [win.properties], "Inputs")
    replace("x")
    before = list(fields_in(win.properties))
    go_into(lambda: [win.properties], "Timeout")
    assert len(fields_in(win.properties)) > len(before)
    assert steps(undo, 2) + steps(redo, 1) == ["", "", "5m"]
    clean(win)


@UN1
def test_a_size_of_the_table_look_window_keeps_its_steps_when_its_form_is_drawn_again(win):
    """In the window of a table's look, click its header row and type a size: its form is drawn again. Undo in the size
    takes it back."""
    seen = []

    def do(window):
        click_cell(window, 0, 0)
        choose(look_scope(window), "Header row")

        def roots():
            return [look_bar(window), look_more(window)]

        go_into(roots, "Size:")
        seen.append(shown())
        for size in ("20", "21"):
            replace(size)
            leave_for_another(*roots(), but="Size:")
            go_into(roots, "Size:")
        seen.extend(steps(undo, 3))

    WINDOWS["LookWindow"](win, do)
    win.message_boxes.clear()
    assert seen == [seen[0], "20", seen[0], seen[0]] and seen[0] != "20"


@UN1
def test_a_rules_number_keeps_its_steps_when_a_mistake_is_said_above(win, tmp_path):
    """A rule for the numbers between 1 and 3: type 11 for the first one. Properties says above that it is over the 3:
    Undo in that number takes the 11 back, and once you leave it the flow has the 1 again."""
    config = {**copy.deepcopy(BASE), "rules": copy.deepcopy(BASE["rules"][1:2])}
    tab = stylizer_opened(win, stylizer_flow(tmp_path / "flow.yaml", "table = None", config))
    open_rule(win, 0)

    def first_number():
        return next(w for w in rule_box(win).findChildren(QLineEdit) if w.isVisible() and w.text() in ("1", "11"))

    Field(first_number()).click()
    assert shown() == "1"
    replace("11")
    leave_for_another(win.properties, but="")
    assert config_of(tab)["rules"][0]["a"] == 11
    assert "11" in error_shown(win)
    Field(first_number()).click()
    assert (shown(), *steps(undo, 2)) == ("11", "1", "1")
    leave_for_another(win.properties, but="")
    assert config_of(tab)["rules"][0]["a"] == 1
    clean(win)


@UN1
@needs_git
def test_each_find_bar_of_the_source_diffs_has_its_own_steps(win, qtbot, tmp_path):
    """In a source diff, Ctrl+F in one side and type a; Ctrl+F in the other and type b: Undo there takes back the b,
    and nothing of the first. In the source diff of two other versions, opened then, Undo does nothing."""
    versions = [(f"version {n}", source_diff.as_bytes(source_diff.flow_lines(source_diff.code(n)))) for n in (3, 4, 5)]
    _, _, history, _ = source_diff.flow_history(win, qtbot, tmp_path / "flows", versions)

    def find_in(diff, side):
        source_diff.focus(diff, qtbot, side)
        open_find(diff.window, qtbot, side)

    first = source_diff.open_diff(history, qtbot, 0, source_diff.PREVIOUS)
    for side, letter in ((first.left, "a"), (first.right, "b")):
        find_in(first, side)
        replace(letter)
    assert steps(undo, 2) + steps(redo, 1) == ["", "", "b"]
    other = source_diff.open_diff(history, qtbot, 1, source_diff.PREVIOUS)
    assert other.title != first.title
    for side in (other.left, other.right):
        find_in(other, side)
        assert steps(undo, 1) == [""]
    for diff in (first, other):
        diff.window.close()
    settle()


def in_the_question(window, press, do):
    """`press()` a button that asks for a name in a small window, do() there, then Escape."""
    done = []

    def answer():
        box = QApplication.activeModalWidget()
        if isinstance(box, QInputDialog):
            timer.stop()
            try:
                Field(box.findChild(QLineEdit)).click()
                done.append(do())
            finally:
                box.reject()

    timer = QTimer(window, interval=20)
    timer.timeout.connect(answer)
    timer.start()
    press()
    timer.stop()
    assert len(done) == 1
    in_front(window)


@UN1
def test_the_new_name_asked_for_one_connection_is_not_anothers(win):
    """Rename… a connection, type a name, Undo, Redo and cancel; Rename… another one: Undo there does nothing. Rename…
    the first again: Undo goes back through what was typed for it."""
    two_of_them(win)
    seen = {}

    def do(window):
        def asked(name, press):
            pick(window, name)
            in_the_question(window, lambda: click_button(window, "Rename…"), press)

        def type_one():
            replace("x1")
            seen["typing"] = steps(undo, 2) + steps(redo, 1)

        asked("app", type_one)
        asked("far", lambda: seen.update(other=[shown(), *steps(undo, 2)]))
        asked("app", lambda: seen.update(again=[shown(), *steps(undo, 3)]))

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == {"typing": ["app", "app", "x1"], "other": ["far"] * 3, "again": ["app", "x1", "app", "app"]}


@UN1
@needs_git
def test_two_windows_of_one_flow_with_a_field_of_the_same_name_have_their_own_steps(win, qtbot, tmp_path):
    """Save & Commit and Create reusable block both have a Name: type two changes in the first one's, Cancel, and open
    the other for the same flow: Undo there does nothing. Back in the first, it goes back through what was typed."""
    tab, _ = two_flows(win, tmp_path, {"code": CODE_BLOCK})
    seen = []

    def visit(window, *texts):
        def in_it(opened):
            go_into(lambda: [opened], "Name")
            seen.append([shown(), *steps(undo, 1)])
            for text in texts:
                replace(text)
            if texts:
                seen.append([*steps(undo, 2), *steps(redo, 2)])
        show_tab(win, tab)
        assert len(windows_opened(win, lambda: FOR_A_FLOW[window][0](win, qtbot, tab, "code"), in_it)) == 1
        win.message_boxes.clear()

    visit("Save & Commit", "a1", "a2")
    you = seen[0][0]  # (your name, as Git has it)
    visit("Create reusable block")
    visit("Save & Commit")
    assert seen == [[you, you], ["a1", you, "a1", "a2"], ["", ""], [you, "a2"]]


@UN1
def test_two_driver_settings_with_the_same_name_have_their_own_steps(win):
    """Two extra driver settings of a connection, both called mode, and a value typed in each: Undo in either takes back
    its own value."""
    two_of_them(win)
    seen = []

    def do(window):
        def into(row, column):
            go_into(lambda: [window], next(n for n in fields_in(window) if n.endswith(f"row {row} column {column}")))

        pick(window, "base")
        for row, value in ((1, "v1"), (2, "w1")):
            click_button(window, "Add setting")
            into(row, 1)
            replace("mode")
            into(row, 2)
            replace(value)
        for row in (1, 2):
            into(row, 2)
            seen.append([shown(), *steps(undo, 2), *steps(redo, 1)])

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == [["v1", "", "", "v1"], ["w1", "", "", "w1"]]


@UN1
def test_a_parameter_renamed_in_one_flow_leaves_anothers_steps(win, tmp_path):
    """Two open flows, one with the parameters a and b, the other with a and c. Type a value of the second one's a, then
    call the first one's a c: Undo in the second one's c does nothing, and in its a takes back what was typed."""
    first, second = (win.open_flow(flow_file(tmp_path / f"{name}.yaml", {"it": CODE_BLOCK}, params={
        param: {"type": "text", "value": f"{param}0"} for param in params}))
        for name, params in (("one", "ab"), ("two", "ac")))
    win.resize(1500, 1000)

    def into(tab, row, column):
        show_tab(win, tab)
        show_panel(win, win.parameters)
        name = next(n for n in fields_in(win.parameters) if n.endswith(f"row {row} column {column}"))
        go_into(lambda: [win.parameters], name)

    into(first, 1, 4)
    into(second, 1, 4)
    replace("a1")
    key(Qt.Key_Return)
    into(first, 1, 1)
    replace("c")
    key(Qt.Key_Return)
    assert list(first.doc.data["params"]) == ["c", "b"]
    into(second, 2, 4)
    assert [shown(), *steps(undo, 1)] == ["c0", "c0"]
    into(second, 1, 4)
    assert [shown(), *steps(undo, 2)] == ["a1", "a0", "a0"]
    clean(win)


@UN1
def test_what_is_typed_right_after_a_click_on_another_flows_tab_is_that_flows(win, tmp_path):
    """Two open flows with the same Description. The keyboard in it, click the other flow's tab and type on: what is
    typed is the other flow's, Undo takes it back there, and in the first flow's Description it does nothing."""
    first, second = (win.open_flow(flow_file(tmp_path / f"{name}.yaml", {"it": CODE_BLOCK}, description="same"))
                     for name in ("one", "two"))
    show_tab(win, first)
    show_panel(win, win.flow_settings)
    go_into(lambda: [win.flow_settings], "Description")
    show_tab(win, second)
    key(Qt.Key_End)
    type_in("xy")
    assert [shown(), *steps(undo, 2), *steps(redo, 1)] == ["samexy", "same", "same", "samexy"]
    leave_for_another(win.flow_settings, but="Description")
    assert [tab.doc.data["description"] for tab in (first, second)] == ["same", "samexy"]
    show_tab(win, first)
    go_into(lambda: [win.flow_settings], "Description")
    assert steps(undo, 1) == ["same"]
    clean(win)


@UN1
def test_the_totals_of_two_columns_with_the_same_header_have_their_own_steps(win, qtbot, tmp_path):
    """Two columns whose header is N: type a total for the first in the form: Undo in the second one's takes back
    nothing of it, and in the first one's it does."""
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {
        "columns": {"team": {"header": "N"}, "town": {"header": "N"}}, "totals_rows": [{"team": {"text": "Total"}}]})

    def the_list(nth):
        found = [w for w in win.properties.findChildren(QComboBox)
                 if w.isVisible() and w.accessibleName() == "Totals row 1, N"]
        assert len(found) == 2, [w.accessibleName() for w in win.properties.findChildren(QComboBox)]
        return lambda: found[nth]

    into_it(the_list(0))
    replace("All")
    key(Qt.Key_Return)
    into_it(the_list(1))
    now = shown()
    assert steps(undo, 1) == [now]
    into_it(the_list(0))
    assert [shown(), *steps(undo, 2)] == ["All", "Total", "Total"]
    leave_for_another(win.properties, but="")
    assert config_of(tab)["totals_rows"] == [{"team": {"text": "Total"}}]
    clean(win)


@UN1
def test_a_credentials_key_keeps_its_steps_once_the_row_above_it_is_deleted(win):
    """Change the names of a card's two keys and delete the first row: Undo in the other one's name takes back its own
    change."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    for name in ("one", "two"):
        win.home.set_secret(f"UAT.{name}", f"a-value-of-{name}")
    seen = []

    def do(window):
        def into(name):
            Field(credentials.key_box(credentials.row(window, name))).click()

        for name in ("one", "two"):
            into(name)
            replace(f"{name}_b")
            key(Qt.Key_Tab)
        credentials.row_menu(window, credentials.row(window, "one_b"), "Delete row")
        in_front(window)
        into("two_b")
        seen.extend(steps(undo, 2) + steps(redo, 1))

    windows_opened(win, lambda: menu(win, "Credentials…").trigger(), do)
    win.message_boxes.clear()
    assert seen == ["two", "two", "two_b"]


@UN1
def test_a_new_text_on_the_canvas_never_gets_the_number_a_deleted_one_had(win, tmp_path):
    """Add three texts to a flow: the saved file calls them note_1, note_2 and note_3. Delete the last and add another:
    it is note_4, so that Undo in it never shows the deleted one's words."""
    path = flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK})
    tab = win.open_flow(path)
    win.resize(1400, 900)
    names = []
    for n in range(4):
        before = set(tab.doc.notes)
        assert "Add text here" in right_click(tab, QPointF(0, 200 + 100 * n), choose="Add text here")
        names += set(tab.doc.notes) - before
        if n == 2:
            click_the_canvas(tab)
            tab.scene.clearSelection()
            tab.scene.note_items["note_3"].setSelected(True)
            menu(win, "Delete").trigger()
            settle()
    click_the_canvas(tab)
    menu(win, "Save").trigger()
    settle()
    assert (names, sorted(saved(path)["notes"])) == (["note_1", "note_2", "note_3", "note_4"],
                                                     ["note_1", "note_2", "note_4"])


# --- which row of a list is which ------------------------------------------------------------------------------------

def taken_back_and_again(times: int) -> list[str]:
    """What the field shows, and after each of as many Undo; Redo puts all of it back."""
    seen = [shown(), *steps(undo, times)]
    steps(redo, times)
    return seen


@UN1
def test_the_values_of_a_codes_inputs_keep_their_steps_whatever_you_do_to_the_names(win, tmp_path):
    """A code with the input it has when the file names none. Type its value, add three inputs and type theirs. Take two
    out in one go, around the one between them: it keeps its steps, and so does the first. Rename both in one go: each
    has its own still. Undo, Redo and Undo on the canvas: they are called as before, each with its steps."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.python", "position": [0, 0], "config": {"code": "output = 1"}}}))
    win.resize(1400, 940)
    select_only(tab, "it")

    def call_them(names):
        go_into(lambda: [win.properties], "Inputs")
        replace(names)
        key(Qt.Key_Return)

    def their_steps(*names) -> list:
        seen = []
        for name in names:
            go_into(lambda: [win.properties], name)
            seen.append(taken_back_and_again(3))
        return seen

    go_into(lambda: [win.properties], "input")
    for text in ("i1", "i2"):
        replace(text)
    call_them("input, n, m, k")
    for name in "nmk":
        go_into(lambda: [win.properties], name)
        replace(f"{name}1")
    both = [["i2", "i1", "", ""], ["m1", "", "", ""]]
    call_them("input, m")
    seen = [their_steps("input", "m")]
    call_them("a, b")
    seen.append(their_steps("a", "b"))
    click_the_canvas(tab)
    for press in (undo, redo, undo):
        press()
    select_only(tab, "it")
    assert [*seen, their_steps("input", "m")] == [both] * 3
    clean(win)


@UN1
def test_a_pasted_codes_value_has_no_steps_and_one_deleted_and_brought_back_has_its_own(win, tmp_path):
    """Type two values of a code's input, copy the code and paste it on the canvas: the copy has the second, with
    nothing to undo. Delete the first code and take that back there: its input has its steps still."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.python", "position": [0, 0], "config": {"inputs": ["n"], "code": "output = 1"}}}))
    win.resize(1400, 940)
    select_only(tab, "it")
    go_into(lambda: [win.properties], "n")
    for text in ("1", "2"):
        replace(text)
    click_the_canvas(tab)
    select_only(tab, "it")
    for keys in (QKeySequence.Copy, QKeySequence.Paste):
        QTest.keySequence(tab.view, QKeySequence(keys))
        settle()
    pasted = next(block for block in tab.doc.blocks if block != "it")
    seen = []
    for block, times in ((pasted, 1), ("it", 2)):
        select_only(tab, block)
        go_into(lambda: [win.properties], "n")
        seen.append(taken_back_and_again(times))
    click_the_canvas(tab)
    select_only(tab, "it")
    QTest.keyClick(tab.view, Qt.Key_Delete)
    settle()
    assert list(tab.doc.blocks) == [pasted]
    undo()
    select_only(tab, "it")
    go_into(lambda: [win.properties], "n")
    assert [*seen, taken_back_and_again(2)] == [["2", "2"], ["2", "1", ""], ["2", "1", ""]]
    clean(win)


@UN1
def test_a_row_that_reads_like_another_keeps_its_own_steps(win, qtbot, tmp_path):
    """The headers x, y and x of a request: type the last one's value so that it reads as the first, and one for y.
    Remove the first: the last has its steps still. Add one more that reads alike and remove it: so have both."""
    rows, seen = NamesAndValues("servers.api_request", "headers"), []
    rows.blocks["it"]["config"]["headers"] = [{"key": name, "value": value} for name, value in ("x5", "y3", "x9")]

    def do(panel):
        def value(nth):
            rows.go_into(panel, rows.fields(panel, nth)[1])

        def their_steps():
            for nth in (0, 1):
                value(nth)
                seen.append(taken_back_and_again(2))

        for nth, text in ((2, "5"), (1, "2")):
            value(nth)
            replace(text)
            key(Qt.Key_Return)
        rows.remove(panel, 0)
        their_steps()
        lines = [name for name, field in fields_in(panel).items() if adds_a_row(field.widget)]
        go_into(lambda: [panel], lines[rows.nth])
        replace("x=5")
        key(Qt.Key_Return)
        rows.remove(panel, 2)
        their_steps()

    rows.visit(win, qtbot, tmp_path, do)
    assert seen == [["2", "3", "3"], ["5", "9", "9"]] * 2
    clean(win)


@UN1
def test_a_row_found_by_its_name_in_a_file_changed_by_another_program_keeps_its_steps(win, tmp_path):
    """Three parameters and three headers. Type a value for the second and the third, save and close; another program
    takes the first out of the file and gives the second another value. Open it again: Undo goes back over that change
    to what was typed in the second, and the third has its own."""
    names = ("first", "second", "third")
    path = flow_file(tmp_path / "flow.yaml", {"it": {"type": "servers.api_request", "position": [0, 0], "config": {
        "headers": [{"key": name, "value": "1"} for name in names]}}}, params={
        name: {"type": "text", "value": "1"} for name in names})

    def opened():
        tab = win.open_flow(path)
        win.resize(1400, 940)
        select_only(tab, "it")
        return tab

    def into(panel, row):
        if panel is win.parameters:
            show_panel(win, panel)
            name = f"row {row} column 4"
        else:
            name = f"row {row} column 3"
        go_into(lambda: [panel], next(n for n in fields_in(panel) if n.endswith(name)))

    tab, panels = opened(), (win.properties, win.parameters)
    for panel in panels:
        for row in (2, 3):
            into(panel, row)
            replace(f"typed in {row}")
            key(Qt.Key_Return)
    assert win.save(tab) and win.close_tab(tab)
    flow = yaml.safe_load(path.read_text(encoding="utf-8"))
    del flow["params"]["first"], flow["blocks"]["it"]["config"]["headers"][0]
    flow["params"]["second"]["value"] = flow["blocks"]["it"]["config"]["headers"][0]["value"] = "by hand"
    path.write_text(yaml.safe_dump(flow), encoding="utf-8")
    opened()
    seen = []
    for panel in panels:
        for row, times in ((1, 3), (2, 2)):
            into(panel, row)
            seen.append(taken_back_and_again(times))
    assert seen == [["by hand", "typed in 2", "1", "1"], ["typed in 3", "1", "1"]] * 2
    clean(win)


@UN1
def test_the_value_of_an_input_is_taken_back_also_where_the_file_leaves_the_inputs_empty(win, tmp_path):
    """A code whose `inputs:` in the file has nothing after it: what is typed as the value of the input it has is taken
    back, and the flow's tab says that it is not saved."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.python", "position": [0, 0], "config": {"inputs": None, "code": "output = 1"}}}))
    win.resize(1400, 940)
    select_only(tab, "it")
    go_into(lambda: [win.properties], "input")
    replace("1")
    seen = taken_back_and_again(2)
    click_the_canvas(tab)
    assert (seen, win.tabs.tabText(win.tabs.indexOf(tab))) == (["1", "", ""], "flow.yaml *")
    clean(win)


class Counted(str):
    """A text that counts how often one like it is compared with another."""

    times = 0
    __hash__ = str.__hash__

    def __eq__(self, other):
        Counted.times += 1
        return str.__eq__(self, other)

    def __ne__(self, other):
        return not self == other

    def __deepcopy__(self, memo):
        return self


def with_rows(rows: list) -> FlowDocument:
    return FlowDocument({"blocks": {"it": {"type": "test.lists", "config": {"rows": rows}}}})


@UN1
@pytest.mark.parametrize("row", [lambda text: text, lambda text: {"key": text, "value": text},
                                 lambda text: {"columns": [text], "style": {"fill": text}}],
                         ids=["texts", "names and values", "rules"])
def test_each_row_of_a_long_list_keeps_its_number_with_few_comparisons(row):
    """A thousand rows are replaced by a thousand others, then put in the opposite order, then moved down by one more
    at the top. Which row is which is found with a few comparisons a row, not with a thousand (5,000 options pasted
    over others held the window for five seconds)."""
    first, second = ([row(Counted(f"{name} {n}")) for n in range(1000)] for name in ("old", "new"))
    doc = with_rows(first)
    for rows, numbers in ((second, [*range(1000)]), (second[::-1], [*range(999, -1, -1)]),
                          ([row(Counted("top")), *second[::-1]], [*range(999, -1, -1)])):
        Counted.times = 0
        doc.set_block_value("it", "rows", rows)
        assert Counted.times <= 10 * len(rows)
        assert doc.numbers("it", "rows", len(rows))[-1000:] == numbers


@UN1
@pytest.mark.parametrize("old, new, was", [
    (["a", "b", "a", "end"], ["b", "a", "a", "end"], [1, 0, 2, 3]),
    ([{"columns": ["x"], "style": {"bold": True}}, {"columns": ["y"]}, {"columns": ["x", "y"]}],
     [{"columns": ["x", "y"]}, {"columns": ["x"], "style": {"bold": True}}, {"columns": ["y"]}], [2, 0, 1]),
    ([{"top": 1, "widths": [2]}, {"top": 2}], [{"top": 2}, {"widths": [2.0], "top": 1}, {"top": 3}], [1, 0, None]),
    ([{"a", "b"}, None, "x"], ["x", {"b", "a"}, None, "y"], [2, 0, 1, None]),
    ([{"key": "a", "value": 1}, {"key": "b", "value": 2}], [{"key": "b", "value": 3}, {"key": "a", "value": 4}, "c"],
     [1, 0, None]),
    ([{"key": ["a"], "value": 1}, {"key": {"b": 1}, "value": 2}],
     [{"key": {"b": 1}, "value": 3}, {"key": ["a"], "value": 4}, "c"], [1, 0, None]),
    ([{"value": 1}, {"value": 2}], [{"value": 3}], [None]),
    ([{"value": 1}, {"value": 2}], [{"value": 3}, {"value": 4}], [0, 1]),
], ids=["two alike", "rules moved", "keys in another order", "sets and nothing", "named and changed", "names by hand",
        "no name, one fewer", "no name, as many"])
def test_a_row_keeps_its_number_whatever_it_holds(old, new, was):
    """A list of a flow is changed, with rows as a flow's file can hold them, also written by hand: each that is still
    there, equal or of the same name, has the number it had (None: it is a new one), and so has each changed one where
    there are as many rows as before."""
    doc = with_rows(old)
    doc.set_block_value("it", "rows", new)
    assert [n if n >= 0 else None for n in doc.numbers("it", "rows", len(new))] == was


@pytest.mark.invariant("TS-13")
def test_the_first_sign_of_the_list_is_like_any_other(win, tmp_path):
    """A currency with no sign set: its box shows $, the first of its list. Go through it, with Tab or a click: nothing
    is written. One with kr: pick $, then type kr again and leave: the column has kr."""
    for name, how in {"none": {}, "kr": {"symbol": "kr"}}.items():
        tab = stylizer_opened(win, stylizer_flow(tmp_path / f"{name}.yaml", "table = None",
                                                 number_format(format="currency", **how)))
        sign, before = of_the_column("Currency:")(win), flow_now(tab)
        for leave in (lambda: key(Qt.Key_Tab), lambda: leave_for_another(win.properties, but="Currency:")):
            into_it(sign)
            if how:
                choose(sign(), "$")
                into_it(sign)
                replace("kr")
            assert shown() == how.get("symbol", "$")
            leave()
            assert flow_now(tab) == before
        assert tab.doc.dirty == bool(how)
        clean(win)


@UN1
def test_each_text_on_the_canvas_has_its_own_steps(win, tmp_path):
    """Two texts on the canvas: double-click one and type three changes, then the other and type one. Undo in the first
    goes back through its three, and in the other through its one."""
    tab = win.open_flow(flow_file(tmp_path / "notes.yaml", {"it": CODE_BLOCK}, notes={
        "one": {"text": "first", "x": 0, "y": 200}, "two": {"text": "second", "x": 0, "y": 400}}))
    win.resize(1400, 900)
    settle()

    def write_in(text: str):
        click_the_canvas(tab)
        (item,) = [i for i in tab.scene.items() if isinstance(i, QGraphicsTextItem) and i.toPlainText() == text]
        middle = item.mapToScene(item.boundingRect().center())
        tab.view.centerOn(middle)
        settle()
        double_click_at(tab.view.viewport(), tab.view.mapFromScene(middle))
        settle()

    for text, typed in (("first", ("a1", "a2", "a3")), ("second", ("b1",))):
        write_in(text)
        for new in typed:
            replace(new)
    write_in("a3")
    first = steps(undo, 4)
    write_in("b1")
    assert (first, steps(undo, 2)) == (["a2", "a1", "first", "first"], ["second", "second"])
