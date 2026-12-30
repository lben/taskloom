"""Undo in a text field never makes Taskloom crash (docs/promises/field-undo.yaml, UN-1): not when the form you type in
is drawn again under the keyboard, not when its window is answered and gone, not when the next window opens.

A crash ends Python here, and with it the whole run of the tests: the last line it prints names the form and the field.
Found by one: the undo held the window of a question once it was answered, and let go of it (so Qt deleted it) in the
middle of the next window's opening."""

import copy

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDockWidget, QInputDialog, QLineEdit, QMessageBox, QTabWidget

import test_field_undo as walked
from taskloom.editor.theme import THEMES
from test_field_undo import (BLOCKS, CONNECTIONS, WINDOWS, fields_in, flow_now, flow_put_back, go_into, looks,
                             ready_for_windows, replace, shown, shown_in_properties, takes_typing, three_values, undo)
from test_paths_editor_editing import PYTHON, clean, flow_file, menu, select_only, settle
from test_save_and_commit import needs_git
from test_stylizer_form_any_number import BASE, let_go, parts
from test_table_look import click_cell, look_bar, look_more
from test_table_stylizer_editor import flow as stylizer_flow
from test_table_stylizer_editor import opened as stylizer_opened

git_config, taskloom_home = walked.git_config, walked.taskloom_home  # autouse fixtures
win = walked.win
UN1 = pytest.mark.invariant("UN-1")
OTHER = {**PYTHON, "position": [600, 0]}


# --- a form drawn again while you type in it --------------------------------------------------------------------------

def theme(win):
    """The next theme, chosen as Settings does."""
    now = win.settings.value("theme")
    win.settings.setValue("theme", THEMES[(THEMES.index(now) + 1 if now in THEMES else 0) % len(THEMES)])
    win.apply_theme()


def ways(win, tab) -> dict:
    """What draws a form of the flow again while the keyboard is in it, by its name (a block is selected)."""
    def elsewhere():
        (block,) = tab.scene.selected_block_ids()
        now = tab.doc.blocks[block].get("timeout")
        tab.doc.set_block_values(block, {}, {"timeout": "8m" if now == "7m" else "7m"})

    def another_block():
        select_only(tab, "other")
        settle()
        select_only(tab, next(block for block in tab.doc.blocks if block not in ("first", "other")))

    return {"a value changed elsewhere": elsewhere, "Undo on the canvas": lambda: menu(win, "Undo").trigger(),
            "another block": another_block, "the theme": lambda: theme(win)}


def typed_in(roots, name: str) -> str:
    """Type in the field called `name`, and stay in it: what it showed before."""
    go_into(roots, name)
    start = shown()
    replace(three_values(fields_in(*roots())[name], None)[0])  # (the click may have had the form drawn again)
    return start


def taken_back(roots, name: str, start: str) -> str | None:
    """In the field again, Undo until it shows what it did before you typed: what is wrong, if it never does."""
    go_into(roots, name)
    seen = [shown()]
    while seen[-1] != start and len(seen) < 7:
        undo()
        seen.append(shown())
    return None if seen[-1] == start else f"Undo shows {seen}, not {start!r}"


def drawn_again(form: str, roots, ways: dict, put_back=lambda before: None, holds=lambda: None, but=()) -> list[str]:
    """In every field of `roots()`: type, stay in it, and have the form drawn again in each of the `ways`; press Undo
    where the keyboard is then; go back into the field, and take back what you typed. What is wrong."""
    wrong, names = [], [name for name in fields_in(*roots()) if name not in but]
    assert names or but, f"{form}: no text field was found"
    for name in names:
        for way, again in ways.items():
            print(f"{form}: {name}: {way}", flush=True)
            before = copy.deepcopy(holds())
            if name not in fields_in(*roots()):
                wrong.append(f"{form}: {name}: gone before {way}")
                break
            start = typed_in(roots, name)
            again()
            if (now := QApplication.focusWidget()) is not None and takes_typing(now):
                undo()
            settle()
            let_go()  # (the form there was is deleted)
            if name in fields_in(*roots()) and (problem := taken_back(roots, name, start)):
                wrong.append(f"{form}: {name}: {way}: {problem}")
            put_back(before)
    return wrong


@UN1
@pytest.mark.parametrize("type_id", sorted(t for t, cls in BLOCKS.items()
                                           if not any(getattr(f, "own_panel", False) for f in cls.config.values())))
def test_a_blocks_properties_drawn_again_while_you_type(win, tmp_path, type_id):
    """In each field of the Properties of each block type, with each choice that shows other fields."""
    wrong, reached = [], set()
    for config in looks(BLOCKS[type_id]):
        tab = shown_in_properties(win, tmp_path, BLOCKS[type_id], config)
        if fresh := set(fields_in(win.properties)) - reached:
            tab.doc.data["blocks"]["other"] = copy.deepcopy(OTHER)
            tab.scene.rebuild()
            select_only(tab, "it")
            settle()
            wrong += drawn_again(f"{type_id} {config}", lambda: [win.properties], ways(win, tab),
                                 flow_put_back(win, "it"), lambda tab=tab: flow_now(tab), but=reached)
        reached |= fresh
        clean(win)
        win.close_tab(tab)
    assert not wrong, "\n".join(wrong)


@UN1
def test_the_table_stylizers_form_drawn_again_while_you_type(win, tmp_path):
    """In each field of its form: as it opens, with More… open for each thing it styles, and in each rule."""
    path = stylizer_flow(tmp_path / "table.yaml", "output = [{'a': 1, 'b': 2}]", copy.deepcopy(BASE))
    tab = stylizer_opened(win, path)
    drawn = ways(win, tab)
    del drawn["another block"]  # (that closes More… and the rule)
    wrong, reached = [], set()
    for part, roots in parts(win):
        names = set(fields_in(*roots()))
        wrong += drawn_again(part, roots, drawn, flow_put_back(win, "stylize"), lambda: flow_now(tab),
                             but=reached if part.startswith("More") else ())
        reached |= names if part.startswith("More") else set()
    assert not wrong, "\n".join(wrong)


@UN1
def test_the_panels_drawn_again_while_you_type(win, tmp_path):
    """In the search of the blocks tree, Parameters, Flow settings and each other panel at the window's sides."""
    path = flow_file(tmp_path / "panels.yaml", {
        "code": {"type": "logic.python", "position": [0, 0], "config": {"inputs": ["n"], "code": "output = n"},
                 "inputs": {"n": {"type": "int", "value": 4}}}, "other": OTHER},
        name="panels", params={"day": {"type": "text", "value": "today"}})
    win.resize(1500, 1000)
    tab, wrong = win.open_flow(path), []
    for dock in win.findChildren(QDockWidget):
        dock.show()
        dock.raise_()
        pages = [(tabs, i) for tabs in dock.findChildren(QTabWidget) for i in range(tabs.count())]
        for tabs, i in pages or [(None, 0)]:
            def page(tabs=tabs, i=i, dock=dock):  # (in front: selecting a block shows its Properties)
                if tabs is not None and tabs.currentIndex() != i:
                    tabs.setCurrentIndex(i)
                    settle()
                return [tabs.widget(i) if tabs is not None else dock]

            select_only(tab, "code")
            if fields_in(*page()):
                wrong += drawn_again(tabs.tabText(i) if tabs is not None else dock.windowTitle(), page,
                                     ways(win, tab), flow_put_back(win, "code"), lambda: flow_now(tab))
    assert not wrong, "\n".join(wrong)


# --- a window: while it is open, once it is answered, and the next one ------------------------------------------------

def ask(parent, asks: str) -> list:
    """Ask in a small window over `parent`, as the editor does, and answer it with the keyboard: a list that says once
    the window is deleted, which is when whoever asked has its answer and lets go of the window."""
    box = QMessageBox(QMessageBox.Question, "Asked", "Go on?", QMessageBox.Yes | QMessageBox.No, parent)
    if asks == "a text":
        box = QInputDialog(parent)
    gone, kind = [], type(box)
    box.destroyed.connect(lambda: gone.append(True))

    def answer():
        window = QApplication.activeModalWidget()
        assert isinstance(window, kind), f"in front: {window}"
        assert QTest.qWaitForWindowActive(window)
        if asks == "a text":
            QTest.mouseClick(window.findChild(QLineEdit), Qt.LeftButton)
            replace("typed")
            undo()
        window.reject()

    QTimer.singleShot(0, answer)
    box.exec()
    return gone


@UN1
@pytest.mark.parametrize("asks", ["a question", "a text"])
def test_a_window_is_gone_once_it_is_answered(win, tmp_path, asks):
    """Asked three times in a row, from a field you type in. Taskloom's undo is not what keeps the window: it would let
    go of it as the next one opens, in the middle of Qt's own work with its windows, and Qt would crash."""
    tab = walked.code_flow(win, tmp_path / "flow.yaml")
    walked.enter_code(win, tab)
    replace("typed")
    assert [ask(win, asks) for _ in range(3)] == [[True]] * 3
    go_into(lambda: [win.properties], walked.CODE_FIELD)
    undo()
    assert shown() == "start"


@UN1
@needs_git
@pytest.mark.parametrize("name", sorted(WINDOWS))
def test_a_window_drawn_again_and_closed_while_you_type(win, tmp_path, name):
    """In each field of the window: type, stay in it; the theme changes, something is asked over the window, and (in
    Connections) another connection is chosen. Then the window is closed with the keyboard in the field, and opened
    again, twice. No password is looked at again: its typing is forgotten."""
    ready_for_windows(win, tmp_path)
    wrong, opened = [], []

    def typed(window):
        opened.append(type(window).__name__)
        drawn = {"the theme": lambda: theme(win), "a question": lambda: ask(window, "a question"),
                 "a text asked for": lambda: ask(window, "a text")}
        for part, roots in window_parts(window, name):
            passwords = {field for field, it in fields_in(*roots()).items() if it.secret}
            if name == "ConnectionsDialog":
                drawn["another connection"] = lambda: another_connection(window)
            if len(opened) == 1:
                wrong.extend(drawn_again(part, roots, drawn, but=passwords))
            for field in fields_in(*roots()):
                typed_in(roots, field)

    for _ in range(3):
        WINDOWS[name](win, typed)
        let_go()
    win.message_boxes.clear()  # (Connections asks to keep what was changed: no)
    assert opened == [name] * 3
    assert not wrong, "\n".join(wrong)


def window_parts(window, name: str):
    """Each part of the window with fields, shown in turn: its name, what gives its widgets."""
    if name == "ConnectionsDialog":
        for i, connection in enumerate(sorted(CONNECTIONS)):
            window.names.setCurrentRow(i)
            settle()
            yield connection, lambda: [window]
    elif name == "LookWindow":
        click_cell(window, 0, 0)
        yield "Table look", lambda: [look_bar(window), look_more(window)]
    else:
        if name == "CatchUpDialog":
            window.latest.click()
        yield name, lambda: [window]


def another_connection(window):
    now = window.names.currentRow()
    window.names.setCurrentRow((now + 1) % window.names.count())
    settle()
    window.names.setCurrentRow(now)
