"""Undo of what you type (docs/promises/field-undo.yaml, UN-1), where the walk of tests/test_field_undo.py does not go:
Undo and Redo of a field's right-click menu; the fields of a card or a connection that was renamed; a window or a panel
that shows now one flow, now another; the Table Stylizer's boxes for a currency, a date or a format of your own, a
condition in SQL and the totals; and the limits, 1,000 steps for a field and 32 MB for all of them.

In the editor's window, with its own keys, menus and buttons."""

import copy

import pytest
from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtGui import QCursor, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QGraphicsTextItem, QInputDialog, QLineEdit,
                               QListWidget, QMessageBox, QPushButton, QTableWidget)

import test_field_undo as field_undo
import test_local_blocks_editor as local_blocks
from taskloom.block import applies, fields
from test_credentials_window import row_menu
from test_credentials_window import rows as card_rows
from test_editor import drag_port_to_port
from test_field_undo import (BLOCKS, CODE_BLOCK, CODE_FIELD, CTRL, OTHER, SAVE_AND_COMMIT, TYPED, WINDOWS, Field,
                             adds_a_row, by_the_menu, click_the_canvas, code_flow, enter_code, fields_in, flow_now,
                             go_into, here, key, leave_for_another, looks, password_field, redo, replace, shown, steps,
                             three_values, undo)
from test_paths_editor_editing import (click_a_day_in_the_calendar_of, flow_file, menu, press_new, select_only,
                                       settle)
from test_paths_editor_running import right_click
from test_save_and_commit import needs_git, new_repo, windows_opened
from test_stylizer_form_any_number import BASE
from test_table_stylizer_clicks import bar, click_sample, more, on_text, ran
from test_table_stylizer_clicks import named as in_more_named
from test_table_stylizer_editor import (choose, config_of, drag_rule, more_for, one, open_rule, rule_box, run_now,
                                        table_code, wait_for_grid)
from test_table_stylizer_editor import flow as stylizer_flow
from test_table_stylizer_editor import opened as stylizer_opened
from test_table_stylizer_totals import bar_list, in_form
from test_typed_values_editor import VALUE_FIELD, box_for, fill_in, finish_if_open, open_box, part
from test_typed_values_editor import key as key_in_box
from tests.mouse import double_click_at

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)
global_shout = local_blocks.global_shout

UN1, UN2 = pytest.mark.invariant("UN-1"), pytest.mark.invariant("UN-2")


# --- the right-click menu --------------------------------------------------------------------------------------------

def in_front(window):
    """(Offscreen, no window is in front once a menu's or a small one closed.)"""
    settle()
    if QApplication.activeWindow() is None:
        window.activateWindow()
        QTest.qWaitForWindowActive(window)


@UN1
@pytest.mark.parametrize("label, texts", [(CODE_FIELD, TYPED), ("Path", TYPED), ("Rows:", ["11", "12", "13"])],
                         ids=["a code", "a line of text", "a number"])
def test_undo_and_redo_of_the_right_click_menu_do_as_the_keys(win, tmp_path, label, texts):
    """Type three changes in a code, a line of text or a number, click another field and come back; then, going to
    another field and coming back before each: Undo of the field's right-click menu, Ctrl+Z, and the menu's Undo again
    bring back each text before. There the menu's Undo is grey; its Redo, Ctrl+Y, and its Redo again bring back each
    change, and then Redo is grey. The flow holds what is shown."""
    if label == "Rows:":
        tab = stylizer_opened(win, stylizer_flow(tmp_path / "flow.yaml", "table = None", copy.deepcopy(BASE)))
    else:
        read = {"type": "data.read_file", "config": {"path": "x.csv"}}
        tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK if label == CODE_FIELD else read}))
        select_only(tab, "it")
    roots, before, held = (lambda: [win.properties]), flow_now(tab), []

    def after_coming_back(do):
        leave_for_another(win.properties, but=label)
        held.append(flow_now(tab))
        go_into(roots, label)
        return do()

    go_into(roots, label)
    start = shown()
    for text in texts:
        replace(text)
    undone, redone = ([after_coming_back(do) for do in (lambda: by_the_menu(words), lambda: steps(key_, 1)[0],
                                                        lambda: by_the_menu(words), lambda: by_the_menu(words))]
                      for words, key_ in (("Undo", undo), ("Redo", redo)))
    assert (undone, redone) == ([texts[1], texts[0], start, "grey"], [*texts, "grey"])
    assert held[3] == held[4] == before and held[7] == held[0] != before


@UN1
@pytest.mark.parametrize("label, value, block, wrote", [
    (CODE_FIELD, "a1", CODE_BLOCK, {"inputs": [], "code": "a1"}),
    ("At minute", "11", {"type": "trigger.schedule", "config": {"cron": "15 * * * *"}}, {"cron": "11 * * * *"})],
    ids=["a code", "a number"])
def test_what_you_typed_is_kept_when_you_leave_the_field_after_its_menu(win, tmp_path, label, value, block, wrote):
    """Type in a code or in a number, right-click in it, choose Select All in the menu, which stays open for that, and
    click another field: the flow holds what you typed, and Undo, once you are back, brings the text before."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": block}))
    select_only(tab, "it")
    go_into(lambda: [win.properties], label)
    start, before = shown(), flow_now(tab)
    replace(value)
    assert (by_the_menu("Select All"), flow_now(tab)) == (value, before)
    leave_for_another(win.properties, but=label)
    assert tab.doc.blocks["it"]["config"] == wrote
    go_into(lambda: [win.properties], label)
    assert steps(undo, 1) == [start]


@UN1
def test_the_calendar_of_a_date_just_typed_opens_and_what_is_picked_there_is_a_step(win, tmp_path):
    """Type a date and time over a schedule's "On", then click its arrow: the calendar opens and stays. Click a day in
    it and another field: the flow holds that day at the time typed, and Undo brings back the date typed."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "schedule": {"type": "trigger.schedule", "config": {"at": "2031-03-14 15:30"}}}))
    win.resize(1400, 940)
    select_only(tab, "schedule")
    field = go_into(lambda: [win.properties], "On")
    replace(field.widget.locale().toString(QDateTime(2031, 3, 17, 9, 45, 0), field.widget.displayFormat()))
    typed = shown()
    click_a_day_in_the_calendar_of(field.widget, 21)
    leave_for_another(win.properties, but="On")
    held = tab.doc.blocks["schedule"]["config"]["at"]
    go_into(lambda: [win.properties], "On")
    assert (held, steps(undo, 1)) == ("2031-03-21 09:45", [typed])


@UN1
def test_the_menu_of_the_box_for_a_value_on_the_canvas_takes_back_what_was_typed(win, qtbot, tmp_path):
    """Double-click an input's hole, type 1 and then 2 in the box that opens, and right-click there: its Undo shows 1,
    the box stays open, and Enter sets 1."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.python", "position": [0, 0], "config": {"inputs": ["n"], "code": "output = n"}}}))
    win.resize(1400, 940)
    box = box_for(qtbot, win, tab, "it", "n")
    fill_in(box, "text", "1")
    fill_in(box, text="2")
    part(box, QLineEdit, VALUE_FIELD).setFocus()
    seen = by_the_menu("Undo")
    assert open_box(win) is box
    key_in_box(win, box, Qt.Key_Return)
    assert (seen, tab.doc.data["blocks"]["it"]["inputs"]["n"]["value"]) == ("1", "1")


@UN2
def test_undo_of_the_right_click_menu_in_a_passwords_field_forgets_it_too(win):
    """In a password's field, Undo of its right-click menu takes away what you typed, as Ctrl+Z there does. Type again,
    go to another field and come back: the menu's Undo is grey, and the password stays."""
    two_of_them(win)
    seen = []

    def do(window):
        pick(window, "base")
        password_field(window).click()
        replace("abc")
        seen.append(by_the_menu("Undo"))
        replace("abcd")
        leave_for_another(window, but="")
        password_field(window).click()
        seen.extend([len(shown()), by_the_menu("Undo"), len(shown())])

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == ["", 4, "grey", 4]


# --- a card and a connection renamed in their window -----------------------------------------------------------------

def pick(window, name: str):
    """Click the card or the connection in the window's list."""
    listed = window.findChild(QListWidget)
    (item,) = listed.findItems(name, Qt.MatchExactly)
    QTest.mouseClick(listed.viewport(), Qt.LeftButton, Qt.NoModifier, listed.visualItemRect(item).center())
    settle()


def named(window, press, name: str):
    """`press()` a button that asks for a name in a small window; type `name` there, then Enter."""
    done = []

    def answer():
        box = QApplication.activeModalWidget()
        if isinstance(box, QInputDialog):
            timer.stop()
            try:
                Field(box.findChild(QLineEdit)).click()
                replace(name)
                key(Qt.Key_Return)
                done.append(box.result())
            finally:
                if box.isVisible():
                    box.reject()

    timer = QTimer(window, interval=20)
    timer.timeout.connect(answer)
    timer.start()
    press()
    settle()
    timer.stop()
    assert done == [QInputDialog.Accepted]
    in_front(window)


def click_button(window, text: str):
    (found,) = [b for b in window.findChildren(QPushButton) if b.text().replace("&", "") == text and b.isVisible()]
    QTest.mouseClick(found, Qt.LeftButton)
    settle()


# the window: (two of its cards or connections, the field to type in)
RENAMED = {"ConnectionsDialog": (("app", "far"), "Host"),
           "CredentialsDialog": (("UAT", "PROD"), "key")}


def two_of_them(win):
    """Two connections to servers and one to a database; two cards, each with a key."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "connections.yaml").write_text(
        "app: {kind: ssh, host: first.example, user: ana}\nfar: {kind: ssh, host: second.example, user: ana}\n"
        "base: {kind: jdbc, url: 'jdbc:h2:mem:base', user: ana}\n",
        encoding="utf-8")
    for card in ("UAT", "PROD"):
        win.home.set_secret(f"{card}.key", f"a-value-of-{card}")


@UN1
@pytest.mark.parametrize("button", ["Save", "Cancel"])
@pytest.mark.parametrize("name", sorted(RENAMED))
def test_a_renamed_card_or_connection_keeps_the_steps_of_its_fields(win, name, button):
    """Type three changes in a field of a card (a row's key) or of a connection (its host), and one in the same field of
    another; press Rename… twice and give the first another name each time: Undo and Redo in its field go through its
    three, and in the other's through its one. The window closed with Save, or with Cancel (the old name is back), and
    opened again: Undo there still goes back through them."""
    two_of_them(win)
    (first, second), label = RENAMED[name]
    starts, seen = {}, {}

    def into(window, which):
        pick(window, which)
        go_into(lambda: [window], label)

    def rename_it(window):
        for which, texts in ((first, TYPED), (second, ["b1"])):
            into(window, which)
            starts[which] = shown()
            for text in texts:
                replace(text)
        for name_now, new in ((first, "for_a_while"), ("for_a_while", "renamed")):
            pick(window, name_now)
            named(window, lambda: click_button(window, "Rename…"), new)
        into(window, "renamed")
        seen["renamed"] = [steps(undo, 4), steps(redo, 3)]
        into(window, second)
        seen["the other"] = [steps(undo, 2), steps(redo, 2)]
        click_button(window, button)

    def look_again(window):
        into(window, "renamed" if button == "Save" else first)
        now = shown()
        seen["opened again"] = [now, *steps(undo, 3 if button == "Save" else 4)]

    for do in (rename_it, look_again):
        assert len(windows_opened(win, lambda: menu(win, f"{name.removesuffix('Dialog')}…").trigger(), do)) >= 1
        win.message_boxes.clear()  # (Connections: flows that use the old name need the new one)
    start, other = starts[first], starts[second]
    assert seen["renamed"] == [["a2", "a1", start, start], TYPED]
    assert seen["the other"] == [[other, other], ["b1", "b1"]]
    assert seen["opened again"] == ["a3", "a2", "a1", start] if button == "Save" else [start, *TYPED[::-1], start]


def add_one(window, kind: str, name: str):
    """A new card, or a new connection of this kind, called `name`."""
    named(window, lambda: click_button(window, "Add…") if kind == "card" else press_new(window, kind), name)


@UN1
@pytest.mark.parametrize("gone", ["renamed", "deleted", "deleted, saved and opened again"])
@pytest.mark.parametrize("kind", ["card", "ssh", "jdbc", "smtp", "api"])
def test_a_new_card_or_connection_with_a_name_that_was_there_before_has_no_steps(win, kind, gone):
    """Add a card, or a connection of each kind, and type three changes in each of its fields; rename it or delete it,
    and add one with the name it had: in each field of the new one, nothing is left to undo."""
    seen = {}

    def fill(window):
        add_one(window, kind, "it")
        for label in ["key"] if kind == "card" else fields_in(window):  # (then a row more: its value is a password)
            field = go_into(lambda: [window], label)
            for text in three_values(field, None):
                replace(text)
        if gone == "renamed":
            named(window, lambda: click_button(window, "Rename…"), "renamed")
        else:
            click_button(window, "Delete" if kind == "card" else "Remove")
        if gone.endswith("again"):
            click_button(window, "Save")
        else:
            add_again(window)

    def add_again(window):
        add_one(window, kind, "it")
        for label in ["key"] if kind == "card" else fields_in(window):
            go_into(lambda: [window], label)
            seen[label] = {shown(), *steps(undo, 3)}
        if kind == "card":  # (the same row as the other one had)
            replace("a3")
            leave_for_another(window, but="key")
            go_into(lambda: [window], "key")
            seen["the row's key"] = set(steps(undo, 3))

    for do in [fill, add_again] if gone.endswith("again") else [fill]:
        windows_opened(win, lambda: menu(win, "Credentials…" if kind == "card" else "Connections…").trigger(), do)
        win.message_boxes.clear()  # (Connections: flows that use the old name need the new one)
    assert seen and all(texts == {""} for texts in seen.values()), seen


@UN1
@pytest.mark.parametrize("name", sorted(RENAMED))
def test_what_a_new_one_took_the_name_of_has_its_steps_again_once_the_window_is_cancelled(win, name):
    """Type three changes in a field of a card or a connection, rename it, add one with its old name and type in that
    one's field; Cancel, and open the window again: the first is back under its name, and Undo in its field goes
    through its three changes, with nothing of the other's."""
    two_of_them(win)
    (first, _), label = RENAMED[name]
    seen = []

    def type_in_both(window):
        pick(window, first)
        go_into(lambda: [window], label)
        seen.append(shown())
        for text in TYPED:
            replace(text)
        named(window, lambda: click_button(window, "Rename…"), "renamed")
        add_one(window, "card" if name == "CredentialsDialog" else "ssh", first)
        go_into(lambda: [window], label)
        replace("b1")
        click_button(window, "Cancel")

    def look_again(window):
        pick(window, first)
        go_into(lambda: [window], label)
        seen.extend([shown(), *steps(undo, 4)])

    for do in (type_in_both, look_again):
        windows_opened(win, lambda: menu(win, f"{name.removesuffix('Dialog')}…").trigger(), do)
        win.message_boxes.clear()
    start = seen.pop(0)
    assert seen == [start, *TYPED[::-1], start]


@UN1
@pytest.mark.parametrize("column", [1, 2])
def test_a_tables_row_keeps_its_steps_once_the_row_above_it_is_removed(win, column):
    """A connection's extra driver settings: add two rows, type three changes in the second one's name (or in its value,
    the names left empty) and one in the first one's: Undo and Redo go through each cell's own. Remove the first row:
    those of the other, now the first, stay its own."""
    two_of_them(win)
    seen = []

    def do(window):
        def cell(row):
            return next(n for n in fields_in(window) if n.endswith(f"row {row} column {column}"))

        def into(row):
            go_into(lambda: [window], cell(row))

        pick(window, "base")
        for _ in range(2):
            click_button(window, "Add setting")
        for row, texts in ((2, TYPED), (1, ["b1"])):
            into(row)
            for text in texts:
                replace(text)
        for row, times in ((2, 4), (1, 2)):
            into(row)
            seen.append([*steps(undo, times), *steps(redo, times)])
        click_button(window, "Remove setting")  # (the row you are in: the first)
        into(1)
        seen.append(steps(undo, 4))

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == [["a2", "a1", "", "", *TYPED, "a3"], ["", "", "b1", "b1"], ["a2", "a1", "", ""]]


# --- the rows of a window's table: which is which --------------------------------------------------------------------

def into_cell(window, row: int, column: int):
    go_into(lambda: [window], next(n for n in fields_in(window) if n.endswith(f"row {row} column {column}")))


@UN1
def test_a_tables_row_keeps_its_steps_once_the_one_above_it_was_not_saved(win):
    """A connection's extra driver settings: add two rows, the first with only a value, the second with that text as its
    name, typed in three changes, and as its value. Save: a row without a name is not kept, so the second is the first
    when the window is opened again. In each of its cells Undo goes back through its own changes, not the other
    row's."""
    two_of_them(win)
    seen = {}

    def fill(window):
        pick(window, "base")
        for row, typed in ((1, {2: ["b1", "same"]}), (2, {1: ["a1", "a2", "same"], 2: ["same"]})):
            click_button(window, "Add setting")
            for column, texts in typed.items():
                into_cell(window, row, column)
                for text in texts:
                    replace(text)
        click_button(window, "Save")

    def look_again(window):
        pick(window, "base")
        for column in (1, 2):
            into_cell(window, 1, column)
            seen[column] = [shown(), *steps(undo, 4)]
            steps(redo, 4)

    for do in (fill, look_again):
        windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
        win.message_boxes.clear()
    assert seen == {1: ["same", "a2", "a1", "", ""], 2: ["same", "", "", "", ""]}


@UN1
def test_a_tables_row_keeps_its_steps_once_one_of_the_same_name_above_it_is_removed(win):
    """A connection's extra driver settings: two rows given the same name by mistake, the first in two changes, the
    second in three. Remove the first: Undo in the other goes back through its own three."""
    two_of_them(win)
    seen = []

    def do(window):
        pick(window, "base")
        for row, texts in ((1, ["b1", "same"]), (2, ["a1", "a2", "same"])):
            click_button(window, "Add setting")
            into_cell(window, row, 1)
            for text in texts:
                replace(text)
        into_cell(window, 1, 1)
        click_button(window, "Remove setting")  # (the row you are in)
        into_cell(window, 1, 1)
        seen.extend([shown(), *steps(undo, 4)])

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == ["same", "a2", "a1", "", ""]


@UN1
def test_a_tables_row_keeps_its_steps_once_one_of_its_name_in_another_table_is_renamed(win):
    """Two connections, each with a row of the same name in its table: type the name of one in three changes, then the
    other's, and give the other another name. Undo in the first still goes back through its three."""
    two_of_them(win)
    with open(win.home.root / "connections.yaml", "a", encoding="utf-8") as file:
        file.write("web: {kind: api, base_url: 'https://api.example'}\n")
    seen = []

    def do(window):
        for connection, add, texts in (("base", "Add setting", TYPED), ("web", "Add header", ["a3", "b1"])):
            pick(window, connection)
            click_button(window, add)
            into_cell(window, 1, 1)
            for text in texts:
                replace(text)
                go_into(lambda: [window], next(n for n in fields_in(window) if n.endswith("row 1 column 2")))
                into_cell(window, 1, 1)
        pick(window, "base")
        into_cell(window, 1, 1)
        seen.extend([shown(), *steps(undo, 4)])

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == [*TYPED[::-1], "", ""]


@UN1
def test_the_other_row_keeps_its_steps_when_a_button_does_not_take_the_keyboard(win):
    """As on a Mac, where a click on a button leaves the keyboard in the field: two rows of a connection's settings,
    three changes in the name of the first and two in the second's. Remove the first while you are in it: the other is
    the first now, and Undo in it goes back through its own two."""
    two_of_them(win)
    seen = []

    def do(window):
        pick(window, "base")
        for button in window.findChildren(QPushButton):
            button.setFocusPolicy(Qt.TabFocus)
        for _ in range(2):
            click_button(window, "Add setting")
        for row, texts in ((1, TYPED), (2, ["b1", "b2"])):
            into_cell(window, row, 1)
            for text in texts:
                replace(text)
        into_cell(window, 1, 1)
        click_button(window, "Remove setting")
        into_cell(window, 1, 1)
        seen.extend([shown(), *steps(undo, 3)])

    windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
    win.message_boxes.clear()
    assert seen == ["b2", "b1", "", ""]


# --- one window, one panel, for two flows ----------------------------------------------------------------------------

def from_its_menu(words: str):
    def right_click_it(win, qtbot, tab, block):
        in_front(win)
        QCursor.setPos(win.mapToGlobal(win.rect().center()))  # (left where the last window was, the click would miss)
        settle()
        right_click(qtbot, win, tab, block, "title", words)
    return right_click_it


def run_until_it_ends(win, qtbot, tab, _block):
    """Run now; its question is answered, and the run ends."""
    count = len(tab.runs)
    menu(win, "▶ Run now").trigger()
    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running, timeout=60_000)


START = {"type": "trigger.manual", "ui": {"x": -300, "y": 0}}
HOLE = {"type": "logic.python", "config": {"inputs": ["n"], "code": "output = n"}}
ASKS = ({"start": START, "ask": {"type": "logic.ask_user", "ui": {"x": 0, "y": 0},
                                 "config": {"prompt": "Which day?", "kind": "text"}}},
        ["start.start -> ask.after"], {})
ALL_KINDS = ({"start": START, "one": {"type": "logic.python", "config": {"code": "output = 1"}},
              "code": {**HOLE, "ui": {"x": 300, "y": 0}}, "more": {**HOLE, "ui": {"x": 300, "y": 200}},
              "loud": {"type": "local.loud", "ui": {"x": 0, "y": 200}}},
             ["start.start -> one.after", "start.start -> loud.after", "one.output -> code.n", "one.output -> more.n"],
             {"local_blocks": {"loud": {"title": "Loud", "inputs": [], "outputs": ["said"], "code": "said = 1"}},
              "params": {"day": {"type": "text", "value": "today"}}})
WITH_INPUTS = "Run only this block, with inputs I choose…"
# the window: (how it is opened for a flow, or for a block of it; the block of the other flow; the first of its fields)
FOR_A_FLOW = {
    "Save & Commit": (lambda win, qtbot, tab, block: menu(win, SAVE_AND_COMMIT).trigger(), "code", "Message"),
    "the parameters of Run now": (lambda win, qtbot, tab, block: menu(win, "▶ Run now").trigger(), "code", ""),
    "a question of a run": (run_until_it_ends, "code", ""),
    "Create reusable block": (from_its_menu("Create reusable block"), "code", "Name"),
    "Promote to global reusable block": (from_its_menu("Promote to global"), "loud", "Name"),
    WITH_INPUTS: (from_its_menu(WITH_INPUTS), "code", ""),
    f"{WITH_INPUTS} Two blocks of one flow": (from_its_menu(WITH_INPUTS), "more", ""),
}


def two_flows(win, tmp_path, blocks: dict, edges=(), top=None) -> list:
    """Two saved flows alike, open, in one Git repository."""
    repo = new_repo(tmp_path / "flows")
    win.resize(1400, 900)
    return [win.open_flow(flow_file(repo / f"{name}.yaml", copy.deepcopy(blocks), edges, **copy.deepcopy(top or {})))
            for name in ("one", "two")]


def show_tab(win, tab):
    """Click the flow's tab."""
    tabs = win.tabs.tabBar()
    QTest.mouseClick(tabs, Qt.LeftButton, Qt.NoModifier, tabs.tabRect(win.tabs.indexOf(tab)).center())
    settle()
    assert win.tabs.currentWidget() is tab


@UN1
@needs_git
@pytest.mark.parametrize("name", FOR_A_FLOW)
def test_a_window_opened_for_two_flows_keeps_the_steps_of_each_apart(global_shout, win, qtbot, tmp_path, monkeypatch,
                                                                    name):
    """Open the window for one flow (or one block), type three changes in a field, Cancel; open it for another flow (or
    block): Undo and Redo there do nothing; type one change, Cancel. Open it for each again: Undo goes back through
    its own, and only its own."""
    open_it, block, label = FOR_A_FLOW[name]
    blocks, edges, top = copy.deepcopy(ASKS if "question" in name else ALL_KINDS)
    if block == "loud":  # (its title is a Global block's: Promote opens its window, for another name)
        top["local_blocks"]["loud"]["title"] = "Shout"
    first, second = two_flows(win, tmp_path, blocks, edges, top)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))  # (Promote asks)
    places = [(first, "loud" if block == "loud" else "code"), (first if block == "more" else second, block)]
    starts, seen = [], []

    def visit(place, do):
        def in_it(window):
            go_into(lambda: [window], next(n for n in fields_in(window) if n.startswith(label)))
            do()
        show_tab(win, place[0])
        windows = windows_opened(win, lambda: open_it(win, qtbot, *place), in_it)
        assert len(windows) == 1, f"{len(windows)} windows opened"
        win.message_boxes.clear()

    def type_in_it(*texts):
        starts.append(shown())
        seen.append([*steps(undo, 1), *steps(redo, 1)])
        for text in texts:
            replace(text)

    visit(places[0], lambda: type_in_it("a1", "a2", "a3"))
    visit(places[1], lambda: type_in_it("b1"))
    visit(places[0], lambda: seen.append(steps(undo, 5)))
    visit(places[1], lambda: seen.append(steps(undo, 3)))
    (one_, two), (a, b) = seen[:2], starts
    assert (one_, two) == ([a, a], [b, b])
    assert seen[2:] == [["a3", "a2", "a1", a, a], ["b1", b, b]]


def on_the_canvas(tab):
    """Double-click the flow's text on the canvas."""
    (text,) = [i for i in tab.scene.items() if isinstance(i, QGraphicsTextItem) and i.isVisible()
               and i.toPlainText() in ("a note", *TYPED, "b1")]
    middle = text.mapToScene(text.boundingRect().center())
    tab.view.centerOn(middle)
    settle()
    double_click_at(tab.view.viewport(), tab.view.mapFromScene(middle))
    settle()


@UN1
@needs_git
@pytest.mark.parametrize("where", ["Flow settings", "Parameters", "a text on the canvas"])
def test_a_panel_that_shows_another_flow_keeps_the_steps_of_each_apart(win, tmp_path, where):
    """Type three changes in a field of Flow settings, of Parameters, or in the text on the canvas, for one flow; go to
    another field and come back. Click another flow's tab and press Undo and Redo at once, wherever the keyboard is: the
    other flow does not change. There, in the same field, they do nothing; type one change. Back in each: Undo goes back
    through its own, and only its own."""
    tabs = two_flows(win, tmp_path, {"code": CODE_BLOCK}, top={
        "params": {"day": {"type": "text", "value": "today"}}, "notes": {"note": {"text": "a note", "x": 0, "y": 200}}})
    panel, label = {"Flow settings": (win.flow_settings, "Description"), "Parameters": (win.parameters, "column 4"),
                    "a text on the canvas": (None, "")}[where]

    def into(tab):
        if panel is None:
            return on_the_canvas(tab)
        win.right_tabs.setCurrentWidget(panel)
        settle()
        go_into(lambda: [panel], next(n for n in fields_in(panel) if n.endswith(label)))

    def type_there(tab, *texts):
        into(tab)
        for text in texts:
            replace(text)
        Field(win.palette_panel.search).click()

    show_tab(win, tabs[0])
    into(tabs[0])
    a = shown()
    type_there(tabs[0], *TYPED)
    into(tabs[0])
    before = flow_now(tabs[1])
    show_tab(win, tabs[1])
    if QApplication.focusWidget() is not None:
        for press in (undo, redo):
            press()
    into(tabs[1])
    b, seen = shown(), [*steps(undo, 1), *steps(redo, 1)]
    Field(win.palette_panel.search).click()
    held = flow_now(tabs[1])
    type_there(tabs[1], "b1")
    found = []
    for tab, times in zip(tabs, (4, 2)):
        show_tab(win, tab)
        into(tab)
        found.append(steps(undo, times))
        Field(win.palette_panel.search).click()
    assert (seen, held) == ([b, b], before)
    assert found == [["a2", "a1", a, a], [b, b]]


# --- the Table Stylizer's fields the walk does not open --------------------------------------------------------------

def number_format(**number) -> dict:
    return {"columns": {"rows": {"number": number}}}


def of_the_column(label: str):
    """The field of More… for the column rows whose row is `label`."""
    def there(win):
        more_for(win, "rows", "rows")
        return lambda: next(f for name, f in fields_in(more(win)).items() if name == label).widget
    return there


def the_condition(win):
    open_rule(win, 0)
    return lambda: fields_in(rule_box(win))["Condition:"].widget


# the field: (the Stylizer's settings, how it is opened, three texts to type, where each is set)
STYLIZER_FIELDS = {
    "a font": ({"table": {"font": "Futura"}}, lambda win: lambda: fields_in(win.properties)["Font:"].widget,
               ["Optima", "Zapfino", "Papyrus"], ("table", "font")),
    "currency": (number_format(format="currency"), of_the_column("Currency:"), ["kr", "SEK", "CHF"],
                 ("columns", "rows", "number", "symbol")),
    "a date of your own": (number_format(format="date"), of_the_column("Custom:"), ["{:%Y}", "{:%m/%Y}", "{:%d %b}"],
                           ("columns", "rows", "number", "date_custom")),
    "a format of your own": (number_format(format="custom", custom="{:,.0f} kg"), of_the_column("Custom:"),
                             ["{:,.1f} kg", "{:,.2f} kg", "{:,.3f} t"], ("columns", "rows", "number", "custom")),
    "a condition in SQL": ({"rules": [{"columns": ["rows"], "kind": "sql", "sql": '"rows" > 1', "fill": "#FF0000"}]},
                           the_condition, ['"rows" > 2', '"rows" > 3', '"rows" IS NULL'], ("rules", 0, "sql")),
}


def set_at(tab, path: tuple):
    """What the Stylizer's settings hold there (None: not set)."""
    now = config_of(tab)
    for step in path:
        now = now[step] if isinstance(now, list) else (now or {}).get(step)
    return now


def into_it(find):
    go_into(lambda: [find()], next(iter(fields_in(find()))))


def three_with_enter(win, tab, find, texts, path, held):
    """Type each of the texts, then Enter; go to another field; come back: Undo and Redo three times go through them,
    and each time you leave, the Stylizer holds what is shown (`held`: what it holds for each text)."""
    def leave():
        leave_for_another(win.properties, but="")
        return set_at(tab, path), flow_now(tab)

    before = set_at(tab, path), flow_now(tab)
    into_it(find)
    texts_shown, found = [shown()], []
    assert texts_shown[0] == (before[0] if isinstance(before[0], str) else texts_shown[0])
    for text in texts:
        into_it(find)
        replace(text)
        key(Qt.Key_Return)
        found.append(set_at(tab, path))
        into_it(find)
        texts_shown.append(shown())
    assert found == held
    after = leave()
    into_it(find)
    undone = steps(undo, 4)
    at_the_start = leave()
    into_it(find)
    redone = steps(redo, 4)
    at_the_end = leave()
    assert undone == [*texts_shown[-2::-1], texts_shown[0]] and redone == [*texts_shown[1:], texts_shown[-1]]
    assert at_the_start == before and at_the_end == after
    into_it(find)
    steps(undo, 1)
    assert leave()[0] == held[1]


@UN1
@pytest.mark.parametrize("name", STYLIZER_FIELDS)
def test_a_field_of_the_stylizer_shown_by_a_choice_takes_back_what_was_typed(win, tmp_path, name):
    """A font, a currency's sign, a date's and a number's format of your own, a rule's condition in SQL: three
    changes, each with Enter, then another field; back in it, Undo and Redo go through them, and the Stylizer holds what
    is shown: with all of them taken back, what it held before (nothing, where nothing was set)."""
    settings, there, texts, path = STYLIZER_FIELDS[name]
    tab = stylizer_opened(win, stylizer_flow(tmp_path / "table.yaml", "table = None", settings))
    three_with_enter(win, tab, there(win), texts, path, texts)


@UN1
@pytest.mark.parametrize("own, shows", [({}, ("$", "", "")), (
    {"symbol": "kr", "date_custom": "{:%Y}", "custom": "{:,.0f} t"}, ("kr", "{:%Y}", "{:,.0f} t"))],
    ids=["none set", "each set"])
def test_the_boxes_of_a_number_format_show_what_undo_goes_back_to(win, tmp_path, own, shows):
    """More… for a column shown as a currency, a date or in a format of your own: its box shows the sign or the format
    that is set; where none is, $, or nothing but an example in grey. The list of the signs offers four."""
    seen = []
    for i, (kind, label) in enumerate([("currency", "Currency:"), ("date", "Custom:"), ("custom", "Custom:")]):
        settings = number_format(format=kind, **own)
        stylizer_opened(win, stylizer_flow(tmp_path / f"{kind}.yaml", "table = None", settings))
        box = of_the_column(label)(win)()
        seen.append(box.currentText() if i == 0 else box.text())
        if i == 0:
            assert [box.itemText(k) for k in range(box.count())] == ["$", "€", "£", "¥"]
        else:
            assert box.placeholderText() == ("{:%d %b %Y, %H:%M}" if kind == "date" else "{:,.2f} kg")
    assert tuple(seen) == shows


@UN1
def test_a_totals_cell_takes_back_what_was_typed_in_the_form_and_in_the_bar(win, qtbot, tmp_path):
    """After a run, a totals cell's list in the form; then the cell clicked in the sample, which the bar shows with the
    number of its Percentile: three changes in each are taken back and brought again as above. Then click another
    totals cell: Undo in its list, the same box of the bar, takes back nothing of the first cell's."""
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b", "c"], "rows": [5, 50, 500]}), {
        "totals_rows": [{"team": {"text": "Total"}, "rows": {"metric": "percentile", "p": 50}}]})

    def the_list(header):
        return lambda: bar_list(win, 1, header)

    three_with_enter(win, tab, lambda: in_form(win, 1, "team"), ["All", "Lowest", "In all"], ("totals_rows", 0, "team"),
                     [{"text": "All"}, {"text": "Lowest"}, {"text": "In all"}])
    click_sample(win, on_text("rows", 4))
    three_with_enter(win, tab, lambda: one(bar(win).findChildren(QAbstractSpinBox), QAbstractSpinBox, "Percentile"),
                     ["60.00", "70.00", "75.50"], ("totals_rows", 0, "rows"),
                     [{"metric": "percentile", "p": p} for p in (60, 70, 75.5)])
    three_with_enter(win, tab, the_list("rows"), ["Sum", "Percentile 90", "none"], ("totals_rows", 0, "rows"),
                     [{"metric": "sum"}, {"metric": "percentile", "p": 90}, {"text": "none"}])
    click_sample(win, on_text("team", 4))
    into_it(the_list("team"))
    before = flow_now(tab)
    assert steps(undo, 2) + steps(redo, 1) == [shown()] * 3 == ["Lowest"] * 3
    leave_for_another(win.properties, but="")
    assert flow_now(tab) == before


@UN1
def test_a_borders_width_taken_back_leaves_the_rest_of_the_line_as_chosen_since(win, qtbot, tmp_path):
    """Two columns with a line above of 1 and of 3 pixels, both selected: More…'s width of the line above typed over
    with 5, then its style chosen dashed. Undo in the width: each column has its own width again and the line stays
    dashed; Redo: both have 5, dashed. Undo again, then another style: it goes with the width that is shown."""
    line = {"width": 1, "color": "#112233", "style": "solid"}
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "rows": [5, 50]}),
              {"columns": {"team": {"border_top": line}, "rows": {"border_top": {**line, "width": 3}}}})
    click_sample(win, on_text("team", 1))
    click_sample(win, on_text("rows", 1), Qt.ControlModifier)

    def width():
        return in_more_named(win, QAbstractSpinBox, "Top border width")

    def lines():
        leave_for_another(win.properties, but="")
        return [(now["width"], now["style"]) for now in (set_at(tab, ("columns", c, "border_top")) for c in both)]

    def style(which):
        choose(in_more_named(win, QComboBox, "Top border style"), which)

    both, seen = ("team", "rows"), []
    into_it(width)
    replace("5")
    seen.append(lines())
    style("dashed")
    for press in (undo, redo, undo):
        into_it(width)
        seen.append((steps(press, 1), lines()))
    style("dotted")
    seen.append(lines())
    assert seen == [[(5, "solid")] * 2, (["1"], [(1, "dashed"), (3, "dashed")]), (["5"], [(5, "dashed")] * 2),
                    (["1"], [(1, "dashed"), (3, "dashed")]), [(1, "dotted")] * 2]


@UN1
def test_one_click_goes_on_from_a_currency_taken_back_to_the_next_field(win, tmp_path):
    """Type a currency's sign, go to another field, come back and press Undo; then one click on Decimals: the keyboard
    is there, what you type is its number, and the sign is as it was before."""
    tab = stylizer_opened(win, stylizer_flow(tmp_path / "table.yaml", "table = None",
                                             number_format(format="currency", symbol="kr")))
    currency = of_the_column("Currency:")(win)
    into_it(currency)
    replace("SEK")
    leave_for_another(win.properties, but="")
    into_it(currency)
    assert steps(undo, 1) == ["kr"]
    fields_in(more(win))["Decimals:"].click()
    replace("4")
    assert shown() == "4"
    leave_for_another(win.properties, but="")
    assert set_at(tab, ("columns", "rows", "number")) == {"format": "currency", "symbol": "kr", "decimals": 4}


# --- rows that can be added and removed ------------------------------------------------------------------------------

OTHER_CODE = {"type": "logic.python", "config": {"inputs": [], "code": "output = 1"}}


class Rows:
    first_to_go = 0  # which of two rows is removed

    def within(self, root, do):
        """do(), where the rows' fields are (in a window that asks for something: while it is open)."""
        do()

    def look_again(self, win):
        """Where the rows are, after a click on the canvas."""
        select_only(self.tab, self.block_id)

    def texts(self, field: Field) -> list[str]:
        """Three to type in the field."""
        return three_values(field, None)

    def in_each(self, root, nth: int, do) -> dict:
        """do(field) in each field of the row: what it gave, by the field's name."""
        gave = {}
        self.within(root, lambda: gave.update({name: do(name) for name in self.fields(root, nth)}))
        assert gave, f"row {nth + 1} has no fields"
        return gave

    def go_into(self, root, name: str) -> Field:
        return go_into(lambda: self.roots(root), name)


class InAWindow(Rows):
    """The rows of a table in a window of the editor, which its buttons add and remove."""

    def __init__(self, words: str, add: str, remove: str, pick_first: str | None = None):
        self.words, self.buttons, self.pick_first = words, (add, remove), pick_first

    def visit(self, win, qtbot, tmp_path, do):
        if not (win.home.root / "connections.yaml").exists():
            two_of_them(win)
            with open(win.home.root / "connections.yaml", "a", encoding="utf-8") as file:
                file.write("web: {kind: api, base_url: 'https://api.example'}\n")

        def look(window):
            if self.pick_first:
                pick(window, self.pick_first)
            do(window)

        windows_opened(win, lambda: menu(win, self.words).trigger(), look)
        win.message_boxes.clear()

    def close(self, window, save: bool):
        click_button(window, "Save" if save else "Cancel")

    def roots(self, window) -> list:
        return [window]

    def add(self, window):
        click_button(window, self.buttons[0])

    def remove(self, window, nth: int):
        go_into(lambda: [window], self.fields(window, nth)[0])
        click_button(window, self.buttons[1])

    def fields(self, window, nth: int) -> list[str]:
        return [name for name in fields_in(window) if f", row {nth + 1} column" in name]


class ACardsRows(InAWindow):
    """A card's rows: the empty one at the end is there for the next (its value is a password)."""

    def __init__(self):
        super().__init__("Credentials…", "", "", "UAT")

    def add(self, window):
        go_into(lambda: [window], "key")  # (the empty row is one once its key is left)

    def remove(self, window, nth: int):
        self.add(window)
        row_menu(window, card_rows(window)[nth + 1], "Delete row")
        in_front(window)

    def fields(self, window, nth: int) -> list[str]:
        return [name for name in fields_in(window) if name.startswith("key")][nth + 1:nth + 2]  # (UAT has one row)

    def go_into(self, window, name: str) -> Field:
        super().go_into(window, "key")  # (from a new row's key, just typed, the first click goes to the empty row)
        return super().go_into(window, name)


class InAFlow(Rows):
    """Rows in Properties of one block."""

    block_id = "it"

    def __init__(self, block: dict = OTHER_CODE):
        self.blocks = {"start": {"type": "trigger.manual"}, "it": block}

    def visit(self, win, qtbot, tmp_path, do):
        self.win, self.qtbot, path = win, qtbot, tmp_path / "flow.yaml"
        self.tab = win.open_flow(path if path.exists() else flow_file(path, copy.deepcopy(self.blocks)))
        win.resize(1400, 940)
        select_only(self.tab, "it")
        do(win.properties)

    def close(self, panel, save: bool):
        if save:
            assert self.win.save(self.tab)
        assert self.win.close_tab(self.tab)
        self.win.message_boxes.clear()  # (Save changes?)

    def roots(self, panel) -> list:
        return [panel]


class TheParameters(InAFlow):
    """The flow's, in their panel."""

    def visit(self, win, qtbot, tmp_path, do):
        super().visit(win, qtbot, tmp_path, lambda _: self.look_again(win))
        do(win.parameters)

    def look_again(self, win):
        win.right_tabs.setCurrentWidget(win.parameters)

    fields = InAWindow.fields

    def add(self, panel):
        click_button(panel, "Add")

    def remove(self, panel, nth: int):
        go_into(lambda: [panel], self.fields(panel, nth)[0])
        click_button(panel, "Remove")


class WhatRunNowAsks(TheParameters):
    """The same, each with a field for its value in the window that Run now opens."""

    def within(self, panel, do):
        def look(dialog):
            self.dialog = dialog
            do()

        windows_opened(self.win, self.ask, look)

    def ask(self):
        menu(self.win, "▶ Run now").trigger()

    def roots(self, panel) -> list:
        return [self.dialog]

    def fields(self, panel, nth: int) -> list[str]:
        return list(fields_in(self.dialog))[nth:nth + 1]

    def remove(self, panel, nth: int):
        self.win.parameters.table.setCurrentCell(nth, 0)
        click_button(panel, "Remove")


class NamesAndValues(InAFlow):
    """A block's setting that is a table of names and values: the line under it adds a row, Delete removes one."""

    def __init__(self, type_id: str, key: str):
        cls = BLOCKS[type_id]
        config = next(look for look in reversed(looks(cls)) if applies(cls, key, look))
        tables = [k for k, f in cls.config.items() if isinstance(f, fields.KeyValues) and applies(cls, k, config)]
        self.nth = tables.index(key)
        super().__init__({"type": type_id, "config": {k: v for k, v in config.items() if k not in tables}})

    def table(self, panel):
        return [t for t in panel.findChildren(QTableWidget) if t.isVisibleTo(panel)][self.nth]

    def add(self, panel):
        lines = [name for name, field in fields_in(panel).items() if adds_a_row(field.widget)]
        line = go_into(lambda: [panel], lines[self.nth]).widget
        replace(line.placeholderText().removeprefix("add a row: ").removesuffix(", then Enter"))
        key(Qt.Key_Return)

    def remove(self, panel, nth: int):
        go_into(lambda: [panel], self.fields(panel, nth)[0])
        key(Qt.Key_Escape)
        QTest.keyClick(self.table(panel), Qt.Key_Delete)
        settle()

    def fields(self, panel, nth: int) -> list[str]:
        table = self.table(panel)
        return [name for name, field in fields_in(panel).items() if field.widget is table and field.cell.row() == nth]


class TheRules(InAFlow):
    """The Table Stylizer's."""

    block_id = "stylize"

    def visit(self, win, qtbot, tmp_path, do):
        self.win, path = win, tmp_path / "flow.yaml"
        if not path.exists():
            stylizer_flow(path, table_code({"rows": [1, 2]}))
        self.tab = stylizer_opened(win, path, select=None)
        run_now(win, qtbot, self.tab)
        select_only(self.tab, "stylize")
        wait_for_grid(win, lambda grid: grid, "the sample shows no table")
        do(win.properties)

    def leave_the_field(self):
        """(The first press on something else in Properties after typing there is lost.)"""
        in_front(self.win)
        click_the_canvas(self.tab)
        self.look_again(self.win)

    def add(self, panel):
        self.leave_the_field()
        click_button(panel, "Add rule…")

    def remove(self, panel, nth: int):
        self.leave_the_field()
        open_rule(self.win, nth)
        click_button(panel, "Remove")

    def texts(self, field) -> list[str]:
        return ["1", "2", "3"]  # (a value to compare with)

    def roots(self, panel) -> list:
        return [rule_box(self.win)]

    def fields(self, panel, nth: int) -> list[str]:
        self.leave_the_field()
        open_rule(self.win, nth)
        return list(fields_in(rule_box(self.win)))


class TheTotalsRows(TheRules):
    """The Table Stylizer's: the last is removed."""

    first_to_go = 1

    def add(self, panel):
        click_button(panel, "Add a totals row")

    def remove(self, panel, nth: int):
        click_button(panel, "Remove the last")

    def roots(self, panel) -> list:
        return [panel]

    def fields(self, panel, nth: int) -> list[str]:
        cell = in_form(self.win, nth + 1, "rows")
        return [name for name, field in fields_in(panel).items() if field.widget is cell]


class TheInputs(InAFlow):
    """A code's inputs (after its first, "always"), each with a field for a value: their names are typed in one line."""

    def __init__(self):
        super().__init__({"type": "logic.python", "config": {"inputs": ["always"], "code": "output = 1"}})

    def names(self) -> list[str]:
        return self.tab.doc.blocks["it"]["config"]["inputs"][1:]

    def type_names(self, panel, names: list[str]):
        select_only(self.tab, "it")
        go_into(lambda: [panel], "Inputs")
        replace(", ".join(["always", *names]))
        key(Qt.Key_Return)
        assert self.names() == names

    def add(self, panel):
        self.type_names(panel, [*self.names(), next(n for n in ("n", "m") if n not in self.names())])

    def remove(self, panel, nth: int):
        self.type_names(panel, [name for i, name in enumerate(self.names()) if i != nth])

    def fields(self, panel, nth: int) -> list[str]:
        return [self.names()[nth]]


class InTheBoxOnTheCanvas(TheInputs):
    """The same value, in the box that a double-click on the input's hole opens."""

    def roots(self, panel) -> list:
        return [open_box(self.win)]

    def type_names(self, panel, names):
        finish_if_open(self.win)
        super().type_names(panel, names)

    def fields(self, panel, nth: int) -> list[str]:
        finish_if_open(self.win)
        return list(fields_in(box_for(self.qtbot, self.win, self.tab, "it", self.names()[nth])))


class WhatItsRunAsks(TheInputs):
    """The same inputs, each with a field in the window of "Run only this block, with inputs I choose…"."""

    within = WhatRunNowAsks.within

    def ask(self):
        from_its_menu(WITH_INPUTS)(self.win, self.qtbot, self.tab, "it")

    def roots(self, panel) -> list:
        return [self.dialog]


class TheNamesOfWhatComesIn(InAFlow):
    """An HTML Template's Inputs, a name for each output connected: its line is drawn, and deleted, on the canvas."""

    def __init__(self):
        self.blocks = {"a": {**CODE_BLOCK, "ui": {"x": 0, "y": 0}}, "b": {**CODE_BLOCK, "ui": {"x": 0, "y": 200}},
                       "it": {"type": "reports.html_template", "config": {}, "ui": {"x": 300, "y": 0}}}

    def connected(self) -> list[str]:
        return [edge.split(".")[0] for edge in self.tab.doc.data["edges"]]

    def add(self, panel):
        drag_port_to_port(self.tab, next(b for b in "ab" if b not in self.connected()), "output", "it", "data")
        settle()
        select_only(self.tab, "it")

    def remove(self, panel, nth: int):
        self.tab.scene.clearSelection()
        next(e for e in self.tab.scene.edge_items if e.text.startswith(self.connected()[nth])).setSelected(True)
        self.tab.view.setFocus()
        QTest.keyClick(self.tab.view, Qt.Key_Delete)
        settle()
        select_only(self.tab, "it")

    def fields(self, panel, nth: int) -> list[str]:
        return [f"from {self.connected()[nth]}.output"]


LISTS = {"a connection's settings": InAWindow("Connections…", "Add setting", "Remove setting", "base"),
         "an API connection's headers": InAWindow("Connections…", "Add header", "Remove header", "web"),
         "the servers in Settings": InAWindow("Settings…", "Add server", "Remove server"),
         "a card's rows": ACardsRows(),
         "the parameters": TheParameters(),
         "the values Run now asks for": WhatRunNowAsks(),
         **{f"{type_id} {key}": NamesAndValues(type_id, key) for type_id, cls in sorted(BLOCKS.items())
            for key, f in cls.config.items() if isinstance(f, fields.KeyValues)},
         "the Stylizer's rules": TheRules(),
         "the Stylizer's totals rows": TheTotalsRows(),
         "the values of a code's inputs": TheInputs(),
         "the values of a code's inputs, on the canvas": InTheBoxOnTheCanvas(),
         "the values you choose for its inputs": WhatItsRunAsks(),
         "the names of what is connected": TheNamesOfWhatComesIn()}


def type_in(rows, root, nth: int, times: int = 3) -> dict:
    """Type as many changes in each field of the row: what each shows now, and then after each Undo."""
    def typed(name) -> list[str]:
        field = rows.go_into(root, name)
        showed = [shown()]
        for text in rows.texts(field)[:times]:
            replace(text)
            showed.insert(0, shown())
            if isinstance(field.widget, QComboBox):  # (a text typed there counts with Enter)
                key(Qt.Key_Return)
                field = rows.go_into(root, name)
        return showed

    return rows.in_each(root, nth, typed)


def undone(rows, root, nth: int) -> dict:
    """What each field of the row shows, and then after each Undo; Redo puts all of it back."""
    def look(name) -> list[str]:
        rows.go_into(root, name)
        showed = [shown(), *steps(undo, 4)]
        steps(redo, 4)
        return [text for i, text in enumerate(showed) if i == 0 or text != showed[i - 1]]

    return rows.in_each(root, nth, look)


@UN1
@pytest.mark.parametrize("name", LISTS)
def test_a_row_added_after_one_was_removed_has_no_steps(win, qtbot, tmp_path, name):
    """In every list where rows are added and removed: add one, type three changes in each of its fields, remove it
    and add one again: each of its fields shows what a new one's does, and there is nothing to undo."""
    rows, seen = LISTS[name], []

    def do(root):
        rows.add(root)
        typed = type_in(rows, root, 0)
        rows.remove(root, 0)
        rows.add(root)
        seen.extend([undone(rows, root, 0), {name: showed[-1:] for name, showed in typed.items()}])

    rows.visit(win, qtbot, tmp_path, do)
    assert seen[0] == seen[1]


def two_rows(rows, root) -> list[list]:
    """Add two rows and type in each field, three changes in the first and two in the second: what each row's fields
    then show, and after each Undo."""
    for nth, times in enumerate((3, 2)):
        rows.add(root)
        type_in(rows, root, nth, times)
    first, second = their_steps(rows, root, 2)
    assert all(len(showed) > 3 for showed in first) and all(len(showed) > 2 for showed in second), (first, second)
    assert first != second
    return [first, second]


def their_steps(rows, root, count: int) -> list[list]:
    return [list(undone(rows, root, nth).values()) for nth in range(count)]


@UN1
@pytest.mark.parametrize("name", LISTS)
def test_the_other_row_keeps_its_steps_and_a_removed_one_that_comes_back_too(win, qtbot, tmp_path, name):
    """In every list where rows are added and removed: add two, type in both, and remove one: the other's fields have
    their own steps. In a flow, Undo on the canvas brings the removed one back with the steps it had."""
    rows, seen = LISTS[name], {}

    def do(root):
        both = two_rows(rows, root)
        rows.remove(root, rows.first_to_go)
        if tab := getattr(rows, "tab", None):
            in_front(win)
            click_the_canvas(tab)
            undo()
            rows.look_again(win)
            seen["brought back"] = (their_steps(rows, root, 2), both)
            rows.remove(root, rows.first_to_go)
        seen["removed"] = (their_steps(rows, root, 1), [both[1 - rows.first_to_go]])

    rows.visit(win, qtbot, tmp_path, do)
    assert seen and all(shows == right for shows, right in seen.values()), seen


@UN1
@pytest.mark.parametrize("name", LISTS)
def test_rows_have_their_own_steps_after_closing_too(win, qtbot, tmp_path, monkeypatch, name):
    """In every list where rows are added and removed: add two, type in both, save, close and open again. Then remove
    one and close without saving: both are there again, each with its own steps. Remove one, save and close: the other
    has its own, and a new one none."""
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Discard))
    rows, seen = LISTS[name], {}

    def first(root):
        seen["typed"] = two_rows(rows, root)
        rows.close(root, save=True)

    def second(root):
        seen["saved"] = their_steps(rows, root, 2)
        rows.remove(root, rows.first_to_go)
        rows.close(root, save=False)

    def third(root):
        seen["not saved"] = their_steps(rows, root, 2)
        rows.remove(root, rows.first_to_go)
        rows.close(root, save=True)

    def fourth(root):
        seen["the other"] = their_steps(rows, root, 1)
        rows.add(root)
        (seen["a new one"],) = their_steps(rows, root, 2)[1:]

    for do in (first, second, third, fourth):
        rows.visit(win, qtbot, tmp_path, do)
    assert seen["saved"] == seen["not saved"] == seen["typed"]
    assert seen["the other"] == [seen["typed"][1 - rows.first_to_go]]
    assert all(len(showed) == 1 for showed in seen["a new one"]), seen["a new one"]


@UN1
@pytest.mark.parametrize("name", [name for name, rows in LISTS.items() if type(rows) is InAWindow])
def test_a_tables_row_added_after_one_was_cancelled_has_no_steps(win, qtbot, tmp_path, name):
    """Add a row to a table of a window, type three changes in each of its cells and press Cancel. Open the window and
    add a row again: it is a new one, with nothing to undo."""
    rows, seen = LISTS[name], {}

    def cancelled(root):
        rows.add(root)
        type_in(rows, root, 0)
        rows.close(root, save=False)

    def again(root):
        rows.add(root)
        seen.update(undone(rows, root, 0))

    for do in (cancelled, again):
        rows.visit(win, qtbot, tmp_path, do)
    assert seen and all(len(showed) == 1 for showed in seen.values()), seen


@UN1
def test_the_other_rows_keep_their_steps_once_a_rule_of_the_stylizer_is_moved(win, qtbot, tmp_path):
    """Add three rules, one right after another, and type in the last, then in the one before it, then in the first:
    one, two and three changes. Each has its own steps. Drag the first below the second: each still has its own."""
    rows, seen = LISTS["the Stylizer's rules"], []

    def do(panel):
        for _ in range(3):
            rows.add(panel)
        for nth, times in ((2, 1), (1, 2), (0, 3)):
            type_in(rows, panel, nth, times)
        seen.append(their_steps(rows, panel, 3))
        rows.leave_the_field()
        drag_rule(win, 0, 1)
        seen.append(their_steps(rows, panel, 3))

    rows.visit(win, qtbot, tmp_path, do)
    typed, moved = seen
    assert [[len(showed) for showed in row] for row in typed] == [[4], [3], [2]], typed
    assert moved == [typed[1], typed[0], typed[2]]


# --- the limits ------------------------------------------------------------------------------------------------------

def paste(text: str):
    """Ctrl+V: a step of its own, however long the text."""
    QApplication.clipboard().setText(text)
    QTest.keySequence(here(), QKeySequence(QKeySequence.Paste))


@UN1
def test_past_1000_steps_in_a_field_the_oldest_go(win, tmp_path):
    """Paste 1,005 lines in a block's code, one after another, go to another field and come back: Undo takes back the
    last 1,000, newest first, and no more; Redo brings all of them again."""
    tab, lines = code_flow(win, tmp_path / "flow.yaml", b=OTHER), [f"line {n}\n" for n in range(1005)]
    enter_code(win)
    key(Qt.Key_End, CTRL)
    for line in lines:
        paste(line)
    settle()
    leave_for_another(win.properties, but=CODE_FIELD)
    enter_code(win)
    held = ["start" + "".join(lines[:n]) for n in range(1006)]
    assert shown() == held[-1]
    undone, redone = [], []
    for seen, keys in ((undone, QKeySequence.Undo), (redone, QKeySequence.Redo)):
        for _ in range(1003):
            QTest.keySequence(here(), QKeySequence(keys))
            seen.append(shown())
    assert undone == [*held[-2:4:-1], *[held[5]] * 3]
    assert redone == [*held[6:], *[held[-1]] * 3]
    leave_for_another(win.properties, but=CODE_FIELD)
    assert tab.doc.data["blocks"]["it"]["config"]["code"] == held[-1]


FIRST, SECOND, HUGE = 3_200_000, 3_500_000, 4_400_000  # characters


def big(letter: str) -> str:
    """A long text of one letter (a small one: with an emoji at its start, for which Python holds 4 bytes for each
    character of the text, about 17 MB)."""
    if letter.islower():
        return chr(0x1F600 + ord(letter) - ord("a")) + (letter * 99 + "\n") * (HUGE // 100)
    return (letter * 99 + "\n") * ((FIRST if letter < "I" else SECOND) // 100)


def paste_over(letters: str):
    """All of the field's text replaced by a long one, pasted, for each of the letters: one step each."""
    for letter in letters:
        key(Qt.Key_A, CTRL)
        paste(big(letter))
        settle()


def letters_after(press, times: int) -> str:
    """The letter of the long text shown after each press (-: no text)."""
    seen = ""
    for _ in range(times):
        press()
        text = shown()
        assert not text or text == big(text[1])
        seen += text[1:2] or "-"
    return seen


@UN1
def test_past_32_mb_the_oldest_steps_go_and_the_newest_stay_right(win):
    """In a window with a line and two long texts. A change that puts 3.2 million characters in place of as many takes
    6.4 MB: of six in the first text, and of eight, those of the last 32 MB stay, four, right to the letter, and Redo
    brings them again. Type three changes in the line, then paste two such texts in the second: the first text's steps
    go, as it is the field you left longest ago, not the line's. Paste six more: the line's are gone too, and of the
    second text's own the newest four stay. A single change larger than all of the 32 MB is taken back all the same, and
    only the last of two. What is typed after that is taken back as ever."""
    seen = {}

    def do(window):
        line, first, second = fields_in(window)

        def into(name):
            go_into(lambda: [window], name)

        into(first)
        paste_over("ABCDEF")
        seen["six in the first"] = letters_after(undo, 5), letters_after(redo, 5)
        paste_over("GH")
        seen["eight in the first"] = letters_after(undo, 5), letters_after(redo, 5)
        into(line)
        for text in TYPED:
            replace(text)
        into(second)
        paste_over("IJ")
        into(line)
        seen["the line"] = steps(undo, 2), steps(redo, 2)
        into(first)
        seen["the first, then"] = letters_after(undo, 1)
        into(second)
        paste_over("KLMNOP")
        seen["eight in the second"] = letters_after(undo, 5), letters_after(redo, 5)
        into(line)
        seen["the line, then"] = steps(undo, 1)
        into(first)
        paste_over("a")
        seen["a huge one"] = letters_after(undo, 1), letters_after(redo, 1)
        paste_over("b")
        seen["two huge ones"] = letters_after(undo, 2)
        into(line)
        replace("more")
        into(first)
        into(line)
        seen["typed since"] = steps(undo, 2)

    WINDOWS["ReusableBlockDialog"](win, do)
    assert seen == {
        "six in the first": ("EDCBB", "CDEFF"), "eight in the first": ("GFEDD", "EFGHH"),
        "the line": (["a2", "a1"], ["a2", "a3"]), "the first, then": "H",
        "eight in the second": ("ONMLL", "MNOPP"), "the line, then": ["a3"], "a huge one": ("H", "a"),
        "two huge ones": "aa", "typed since": ["a3", "a3"]}


@UN1
def test_past_32_mb_the_oldest_steps_go_while_you_stay_in_the_field(win):
    """Paste over all of a long text 90 times without leaving its field, each time 49,900 emojis (Python holds 4 bytes
    for each, so a step takes 0.4 MB): Undo takes back the last 83, all that 32 MB hold beside the text. Go to another
    field and type there, while the text is changed from elsewhere, and come back: that is one more step, and only the
    oldest is gone, before you type again."""
    texts, seen = ["", *((chr(0x1F600 + n) * 99 + "\n") * 499 for n in range(91))], []

    def back():
        """Which of the texts Undo goes back to, and Redo on to."""
        for press in (undo, redo):
            for _ in range(92):
                press()
            seen.append(texts.index(shown()))

    def do(window):
        line, long, _ = fields_in(window)
        go_into(lambda: [window], long)
        for text in texts[1:91]:
            key(Qt.Key_A, CTRL)
            paste(text)
        back()
        box = here()
        go_into(lambda: [window], line)
        replace(TYPED[0])
        box.setPlainText(texts[91])
        go_into(lambda: [window], long)
        back()

    WINDOWS["ReusableBlockDialog"](win, do)
    assert seen == [7, 90, 8, 91]


@UN1
def test_the_room_is_looked_at_after_undo_too_as_the_text_it_brings_back_is_held(win, monkeypatch):
    """With room for a million letters: type in a line, then in another field paste 400,000 and type an a over them. All
    of it is held. Undo there: the long text is in the field again, beside its two steps, which is too much, so the
    line's step goes, as the oldest. The long text's own two stay."""
    monkeypatch.setattr("taskloom.editor.field_undo.ROOM", 1_000_000)
    text, seen = ("x" * 99 + "\n") * 4000, []

    def do(window):
        line, long, _ = fields_in(window)
        go_into(lambda: [window], line)
        replace(TYPED[0])
        go_into(lambda: [window], long)
        paste(text)
        replace("a")
        go_into(lambda: [window], line)
        seen.append(steps(undo, 1) != steps(redo, 1) == [TYPED[0]])
        go_into(lambda: [window], long)
        undo()
        go_into(lambda: [window], line)
        seen.append(steps(undo, 1) == [TYPED[0]])
        go_into(lambda: [window], long)
        seen.append(steps(undo, 1) + steps(redo, 2) == ["", text, "a"])

    WINDOWS["ReusableBlockDialog"](win, do)
    assert seen == [True, True, True]


@UN1
def test_past_32_mb_a_field_whose_oldest_step_went_keeps_the_rest_while_you_type_in_another(win, monkeypatch):
    """With room for a million letters: paste 300,000 in a field and another 300,000 over them. The first step goes, and
    what is left takes 900,000. Type in a line: there is room for it, so the field's last step is still there."""
    monkeypatch.setattr("taskloom.editor.field_undo.ROOM", 1_000_000)
    first, second = ((letter * 99 + "\n") * 3000 for letter in "xy")
    seen = []

    def do(window):
        line, long, _ = fields_in(window)
        go_into(lambda: [window], long)
        paste(first)
        key(Qt.Key_A, CTRL)
        paste(second)
        go_into(lambda: [window], line)
        replace(TYPED[0])
        go_into(lambda: [window], long)
        seen.extend(["", first, second].index(text) for text in steps(undo, 2) + steps(redo, 1))

    WINDOWS["ReusableBlockDialog"](win, do)
    assert seen == [1, 1, 2]
