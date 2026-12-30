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
                               QListWidget, QMessageBox, QPushButton)

import test_field_undo as field_undo
import test_local_blocks_editor as local_blocks
from test_field_undo import (CODE_BLOCK, CODE_FIELD, CTRL, OTHER, SAVE_AND_COMMIT, TYPED, WINDOWS, Field, by_the_menu,
                             code_flow, enter_code, fields_in, flow_now, go_into, here, key, leave_for_another,
                             password_field, redo, replace, shown, steps, three_values, undo)
from test_paths_editor_editing import (click_a_day_in_the_calendar_of, flow_file, menu, press_new, select_only,
                                       settle)
from test_paths_editor_running import right_click
from test_save_and_commit import needs_git, new_repo, windows_opened
from test_stylizer_form_any_number import BASE
from test_table_stylizer_clicks import bar, click_sample, more, on_text, ran
from test_table_stylizer_clicks import named as in_more_named
from test_table_stylizer_editor import choose, config_of, more_for, one, open_rule, rule_box, table_code
from test_table_stylizer_editor import flow as stylizer_flow
from test_table_stylizer_editor import opened as stylizer_opened
from test_table_stylizer_totals import bar_list, in_form
from test_typed_values_editor import VALUE_FIELD, box_for, fill_in, open_box, part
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
    6.4 MB: of eight in the first text, those of the last 32 MB stay, four, right to the letter, and Redo brings them
    again. Type three changes in the line, then paste two such texts in the second: the first text's steps go, as it is
    the field you left longest ago, not the line's. Paste six more: the line's are gone too, and of the second text's
    own the newest four stay. A single change larger than all of the 32 MB is taken back all the same, and only the last
    of two. What is typed after that is taken back as ever."""
    seen = {}

    def do(window):
        line, first, second = fields_in(window)

        def into(name):
            go_into(lambda: [window], name)

        into(first)
        paste_over("ABCDEFGH")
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
        "eight in the first": ("GFEDD", "EFGHH"), "the line": (["a2", "a1"], ["a2", "a3"]), "the first, then": "H",
        "eight in the second": ("ONMLL", "MNOPP"), "the line, then": ["a3"], "a huge one": ("H", "a"),
        "two huge ones": "aa", "typed since": ["a3", "a3"]}
