"""Undo in a field once what it is of is called otherwise (docs/promises/field-undo.yaml, UN-1): a field is the same one
whatever the words beside it say now: a block's name, an input's, a column's header, a question, what a window says of
its state. And it is not another's that has the same words.

In the editor's window and its windows, with keys and clicks."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit

import test_field_undo as field_undo
from test_editor import add_from_palette, drag_port_to_port
from test_field_undo import TYPED, Field, fields_in, go_into, key, leave_for_another, replace, shown, steps, undo
from test_field_undo_rest import START, bar_list, click_button, in_form, into_it, pick, run_until_it_ends, two_of_them
from test_paths_editor_editing import clean, flow_file, menu, select_only, settle
from test_save_and_commit import windows_opened
from test_table_stylizer_clicks import click_sample, on_text, ran
from test_table_stylizer_editor import set_header_text, table_code, untick_show
from test_typed_values_editor import VALUE_FIELD, box_for, fill_in, part
from test_typed_values_editor import key as key_in_box

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)

UN1 = pytest.mark.invariant("UN-1")


def set_in_properties(win, tab, block, label: str, text: str):
    """Click the block, type `text` in its field in Properties, then Enter."""
    select_only(tab, block)
    name = label or next(iter(fields_in(win.properties)))  # (its name: Properties' first box)
    go_into(lambda: [win.properties], name)
    replace(text)
    key(Qt.Key_Return)


def rename(win, tab, block: str, name: str):
    set_in_properties(win, tab, block, "", name)
    assert name in tab.doc.blocks and block not in tab.doc.blocks


# --- the box for a value on the canvas -------------------------------------------------------------------------------

def codes(win, tmp_path, *blocks, inputs=("n",)):
    """A flow of Python Codes with these inputs, one under the other."""
    win.resize(1400, 940)
    return win.open_flow(flow_file(tmp_path / "flow.yaml", {
        block: {"type": "logic.python", "ui": {"x": 0, "y": 200 * i},
                "config": {"inputs": list(inputs), "code": "output = 1"}} for i, block in enumerate(blocks)}))


def keep(win, qtbot, tab, block, hole, *texts):
    """Each of the texts typed in the box beside the hole, opened for it and closed with Enter."""
    for text in texts:
        box = box_for(qtbot, win, tab, block, hole)
        fill_in(box, "text", text)
        key_in_box(win, box, Qt.Key_Return)
        assert tab.doc.blocks[block]["inputs"][hole]["value"] == text


def undone_in_box(win, qtbot, tab, block, hole, times: int) -> list[str]:
    """What the box beside the hole shows as it opens and after each Undo; it is closed with Escape."""
    box = box_for(qtbot, win, tab, block, hole)
    part(box, QLineEdit, VALUE_FIELD).setFocus()
    settle()
    seen = [shown(), *steps(undo, times)]
    key_in_box(win, box, Qt.Key_Escape)
    return seen


@UN1
@pytest.mark.parametrize("what", ["the block", "the input", "both"])
def test_the_box_for_a_value_keeps_its_steps_once_what_it_is_of_is_renamed(win, qtbot, tmp_path, what):
    """Keep 1 and then 2 in the box beside a hole on the canvas; give the block, its input, or both another name in
    Properties. In the box, opened again, Undo shows 1, then nothing."""
    tab, block, hole = codes(win, tmp_path, "it"), "it", "n"
    keep(win, qtbot, tab, block, hole, "1", "2")
    if what != "the input":
        rename(win, tab, block, block := "renamed")
    if what != "the block":
        set_in_properties(win, tab, block, "Inputs", hole := "m")
    assert undone_in_box(win, qtbot, tab, block, hole, 3) == ["2", "1", "", ""]


@UN1
def test_the_box_for_a_value_has_no_steps_of_another_hole_or_block(win, qtbot, tmp_path):
    """Keep 1 and 2 in the box of one of a block's two holes, 3 in the other's, and 4 in the box of another block's hole
    of the same name: in each, Undo goes back through its own. Delete the first block and give the other its name: in
    its box, Undo goes back through its own still, and in that of its second hole there is nothing to undo."""
    tab = codes(win, tmp_path, "it", "b", inputs=("n", "m"))
    for block, hole, *texts in (("it", "n", "1", "2"), ("it", "m", "3"), ("b", "n", "4")):
        keep(win, qtbot, tab, block, hole, *texts)
    seen = [undone_in_box(win, qtbot, tab, *of, 2) for of in (("it", "n"), ("it", "m"), ("b", "n"))]
    assert seen == [["2", "1", ""], ["3", "", ""], ["4", "", ""]]
    select_only(tab, "it")
    tab.view.setFocus()
    key(Qt.Key_Delete)
    assert list(tab.doc.blocks) == ["b"]
    rename(win, tab, "b", "it")
    assert [undone_in_box(win, qtbot, tab, "it", hole, 2) for hole in "nm"] == [["4", "", ""], ["", "", ""]]


# --- a question of a run ---------------------------------------------------------------------------------------------

def asks(prompt: str, **more) -> dict:
    return {"type": "logic.ask_user", "config": {"prompt": prompt, "kind": "text"}, **more}


def answer(win, qtbot, tab, do):
    """Run now, do() in the question, then Don't answer."""
    def in_it(window):
        go_into(lambda: [window], next(iter(fields_in(window))))
        do()

    assert len(windows_opened(win, lambda: run_until_it_ends(win, qtbot, tab, None), in_it)) == 1


@UN1
@pytest.mark.parametrize("what, more", [("the block", {}), ("the block", {"id": "b-1"}), ("the question", {})],
                         ids=["a block written by hand", "a block made in the editor", "the question"])
def test_a_questions_answer_keeps_its_steps_once_what_it_is_of_is_called_otherwise(win, qtbot, tmp_path, what, more):
    """Run a flow that asks which day, type three answers; give the Ask User block another name, or change what it
    asks; run it again: Undo in the answer goes back through what was typed."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "start": START, "ask": asks("Which day?", **more)}, ["start.start -> ask.after"]))
    answer(win, qtbot, tab, lambda: [replace(text) for text in TYPED])
    if what == "the block":
        rename(win, tab, "ask", "renamed")
    else:
        set_in_properties(win, tab, "ask", "Prompt", "Which day of the week?")
    seen = []
    answer(win, qtbot, tab, lambda: seen.extend([shown(), *steps(undo, 4)]))
    assert seen == ["", *TYPED[::-1], ""]


@UN1
def test_a_new_blocks_question_has_no_steps_of_a_deleted_one_with_its_name(win, qtbot, tmp_path):
    """Run a flow that asks which day, type three answers; delete the Ask User block, add another, which gets its name
    and asks the same. Run it: there is nothing to undo in the answer."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"start": START, "ask_user": asks("Which day?")},
                                  ["start.start -> ask_user.after"]))
    answer(win, qtbot, tab, lambda: [replace(text) for text in TYPED])
    select_only(tab, "ask_user")
    menu(win, "Delete").trigger()
    assert "ask_user" not in tab.doc.blocks
    add_from_palette(win, "Ask User")
    settle()
    assert set(tab.doc.blocks) == {"start", "ask_user"}
    drag_port_to_port(tab, "start", "start", "ask_user", "after")
    set_in_properties(win, tab, "ask_user", "Prompt", "Which day?")
    seen = []
    answer(win, qtbot, tab, lambda: seen.extend([shown(), *steps(undo, 1)]))
    assert seen == ["", ""]


# --- a column of the Table Stylizer ----------------------------------------------------------------------------------

@UN1
@pytest.mark.parametrize("where", ["the form", "the bar"])
def test_a_totals_cell_keeps_its_steps_once_its_column_has_another_header(win, qtbot, tmp_path, where):
    """Type two totals for a column in its totals cell, in the form or in the bar; type another header for the column:
    in the totals cell, Undo goes back through what was typed. The other column's has nothing to undo."""
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {
        "totals_rows": [{"team": {"text": "Total"}}]})

    def the_list(header):
        if where == "the form":
            return lambda: in_form(win, 1, header)
        click_sample(win, on_text(header, 3))
        return lambda: bar_list(win, 1, header)

    find = the_list("team")
    for text in ("All", "In all"):
        into_it(find)
        replace(text)
        key(Qt.Key_Return)
    set_header_text(win, "team", "Group")
    into_it(the_list("Group"))
    seen = [shown(), *steps(undo, 3)]
    into_it(the_list("town"))
    now = shown()
    assert (seen, steps(undo, 1)) == (["In all", "All", "Total", "Total"], [now])
    leave_for_another(win.properties, but="")
    assert tab.doc.blocks["stylize"]["config"]["totals_rows"] == [{"team": {"text": "Total"}}]
    clean(win)


@UN1
def test_a_totals_cell_keeps_its_steps_once_the_column_before_it_is_hidden(win, qtbot, tmp_path):
    """Type two totals for the second column in the form, then hide the first column: Undo in the totals cell, now the
    first one, goes back through what was typed."""
    ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {
        "totals_rows": [{"town": {"text": "Total"}}]})
    for text in ("All", "In all"):
        into_it(lambda: in_form(win, 1, "town"))
        replace(text)
        key(Qt.Key_Return)
    untick_show(win, "team")
    into_it(lambda: in_form(win, 1, "town"))
    assert [shown(), *steps(undo, 3)] == ["In all", "All", "Total", "Total"]
    clean(win)


# --- the words of a window -------------------------------------------------------------------------------------------

@UN1
def test_the_login_time_limit_keeps_its_steps_once_a_password_is_saved(win):
    """Type three login time limits for a connection to a database that has no password, then a password, and Save. Open
    Connections again: over the time limit it says now that a password is saved. Undo in the time limit goes back
    through what was typed."""
    two_of_them(win)
    said, seen = [], []

    def do(window):
        pick(window, "base")
        said.append(window.password_status.text())
        Field(window.login_limit).click()
        if seen:
            seen.extend(steps(undo, 3))
            return
        for text in ("10", "20", "30"):
            replace(text)
        seen.append(shown())
        Field(window.password).click()
        replace("made-up")
        click_button(window, "Save")

    for _ in range(2):
        windows_opened(win, lambda: menu(win, "Connections…").trigger(), do)
        win.message_boxes.clear()
    assert ("No password" in said[0], "is saved" in said[1], seen) == (True, True, ["30", "20", "10", ""])


@UN1
def test_the_python_to_create_an_environment_from_keeps_its_steps_once_there_is_one(win, qtbot, monkeypatch):
    """Type three Pythons to create an environment from, then choose an environment there is: the line over the field
    says now which one is in use. Undo in the field goes back through what was typed."""
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: sys.prefix))
    seen = []

    def do(window):
        name = next(iter(fields_in(window)))
        go_into(lambda: [window], name)
        for text in TYPED:
            replace(text)
        click_button(window, "Use an existing environment…")
        qtbot.waitUntil(lambda: window.proc is None, timeout=60_000)
        assert "In use:" in window.status.text()
        go_into(lambda: [window], next(iter(fields_in(window))))
        seen.extend([shown(), *steps(undo, 3)])

    windows_opened(win, lambda: menu(win, "Python environment…").trigger(), do)
    assert seen == [*TYPED[::-1], ""]


@UN1
def test_the_file_name_typed_in_open_flow_is_not_that_of_save_flow(win, tmp_path, monkeypatch):
    """Where Taskloom shows Qt's own windows to choose a file (a Linux desktop without its own), the one of Open… and
    the one of Save as… are of one kind, and only their titles differ. Type three names in that of Open…, then Cancel:
    in that of Save as… there is nothing to undo; in that of Open… again, Undo goes back through what was typed. (Two
    windows made here stand for them, as Qt's write the last folder in the computer's own settings of Qt.)"""
    def ask(parent, title, path, _):
        window = QDialog(parent, windowTitle=title)
        QLineEdit(Path(path).name if title == "Save flow" else "", window)
        window.exec()
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(ask))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(ask))
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"start": START}))
    seen = []

    def do(window):
        go_into(lambda: [window], next(iter(fields_in(window))))
        seen.append((window.windowTitle(), [shown(), *steps(undo, 4)] if seen else [replace(text) for text in TYPED]))

    for name in ("Open…", "Save as…", "Open…"):
        assert len(windows_opened(win, menu(win, name).trigger, do)) == 1
    assert seen[1:] == [("Save flow", ["flow.yaml"] * 5), ("Open flow", ["", *TYPED[::-1], ""])]
