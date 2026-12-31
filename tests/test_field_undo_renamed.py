"""Undo in a field once what it is of is called otherwise (docs/promises/field-undo.yaml, UN-1): a field is the same one
whatever the words beside it say now: a block's name, an input's, a column's header, a question, what a window says of
its state. And it is not another's that has the same words.

In the editor's window and its windows, with keys and clicks."""

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractSpinBox, QDialog, QFileDialog, QLineEdit, QToolButton

import taskloom.editor.field_undo
import test_field_undo as field_undo
from test_editor import add_from_palette, drag_port_to_port
from test_field_undo import TYPED, Field, fields_in, go_into, key, leave_for_another, replace, shown, steps, undo
from test_field_undo_rest import START, bar_list, click_button, in_form, into_it, pick, run_until_it_ends, two_of_them
from test_paths_editor_editing import clean, flow_file, menu, select_only, settle
from test_save_and_commit import windows_opened
from test_table_stylizer_clicks import bar, bars, click_sample, more, on_text, ran, set_scope
from test_table_stylizer_editor import body, more_for, one, set_header_text, table_code, untick_show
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


@UN1
def test_the_percentile_of_a_totals_cell_in_the_bar_is_not_that_of_the_one_below(win, qtbot, tmp_path):
    """Two totals cells of a column, each a Percentile. Type two numbers for the upper one in the bar: in the box of the
    one below there is nothing to undo. With the last totals row removed, Undo in the upper one's goes back through what
    was typed."""
    ran(win, qtbot, tmp_path, table_code({"rows": [5, 50]}), {
        "totals_rows": [{"rows": {"metric": "percentile", "p": p}} for p in (50, 90)]})

    def into(row):
        click_sample(win, on_text("rows", 2 + row))
        into_it(lambda: one(bar(win).findChildren(QAbstractSpinBox), QAbstractSpinBox, "Percentile"))

    for text in ("60.00", "70.00"):
        into(1)
        replace(text)
        key(Qt.Key_Return)
    into(2)
    assert [shown(), *steps(undo, 1)] == ["90.00"] * 2
    click_button(win.properties, "Remove the last")
    into(1)
    assert [shown(), *steps(undo, 3)] == ["70.00", "60.00", "50.00", "50.00"]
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


# --- the windows Qt makes --------------------------------------------------------------------------------------------

@pytest.fixture
def file_windows(monkeypatch):
    """Where Taskloom shows Qt's own windows to choose a file (a Linux desktop without its own), windows made here stand
    for them, as Qt's write the last folder in the computer's own settings of Qt."""
    class Window(QDialog):
        pass

    def ask(parent, title, path, _, options=None):
        window = Window(parent, windowTitle=title)
        QLineEdit("" if title == "Open flow" else Path(path).name, window)
        window.exec()
        return "", ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(ask))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(ask))
    monkeypatch.setattr(taskloom.editor.field_undo, "QFileDialog", Window)


def typed_in_the_first(win, opens: list, texts=TYPED, field: str = "") -> list[list[str]]:
    """Open each of the windows (`opens`: what opens it), then Cancel; in the first, type the texts in its `field` (its
    only one). What that shows in each of the others as it opens, and after each Undo."""
    seen = []

    def do(window):
        go_into(lambda: [window], field or next(iter(fields_in(window))))
        seen.append([shown(), *steps(undo, len(texts) + 1)] if seen else [replace(text) for text in texts])

    for open_it in opens:
        assert len(windows_opened(win, open_it, do)) == 1
        settle()
    return seen[1:]


@UN1
@pytest.mark.usefixtures(file_windows.__name__)
def test_the_file_name_typed_in_open_flow_is_not_that_of_save_flow(win, tmp_path):
    """Type three names in the window of Open…, then Cancel: in that of Save as…, which only its title tells from it,
    there is nothing to undo; in that of Open… again, Undo goes back through what was typed."""
    win.open_flow(flow_file(tmp_path / "flow.yaml", {"start": START}))
    seen = typed_in_the_first(win, [menu(win, name).trigger for name in ("Open…", "Save as…", "Open…")])
    assert seen == [["flow.yaml"] * 5, ["", *TYPED[::-1], ""]]


@UN1
@pytest.mark.parametrize("other", [("a", "Save to"), ("b", "File to send")], ids=["the block's other", "another block's"])
@pytest.mark.usefixtures(file_windows.__name__)
def test_a_file_name_typed_for_a_field_is_not_that_of_another_field_or_block(win, tmp_path, other):
    """Two API Requests, each with a file to send and one to save the answer to. Type three names in the window of the
    … button beside one's File to send, then Cancel: in that of its Save to, or of the other's File to send, there is
    nothing to undo; in the first one's again, Undo goes back through what was typed."""
    request = {"type": "servers.api_request", "config": {"body": "file", "response_as": "file"}}
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"a": request, "b": request}))

    def press(block, field):
        select_only(tab, block)
        fields_in(win.properties)[field].widget.parentWidget().findChild(QToolButton).click()

    first = "a", "File to send"
    seen = typed_in_the_first(win, [lambda of=of: press(*of) for of in (first, other, first)])
    assert seen == [[""] * 5, ["", *TYPED[::-1], ""]]


@UN1
@pytest.mark.parametrize("begins, block, press", [
    ("flow.yaml", "ask", lambda win: menu(win, "Save as…").trigger()),
    ("", "ask", lambda win: fields_in(win.properties)["File to send"].widget.parentWidget().findChild(
        QToolButton).click()),
    ("", "look", lambda win: click_button(win.properties, "Import look from file…")),
], ids=["Save as", "a field's", "Import look"])
@pytest.mark.usefixtures(file_windows.__name__)
def test_a_file_name_typed_for_a_flow_is_not_that_of_another_flow(win, tmp_path, begins, block, press):
    """Two flows, each the file flow.yaml of its own folder. Type three names in a window to choose a file opened for
    one, then Cancel: in the same one opened for the other there is nothing to undo; in the first one's again, Undo
    goes back through what was typed."""
    tabs = []
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        tabs.append(win.open_flow(flow_file(tmp_path / folder / "flow.yaml", {
            "ask": {"type": "servers.api_request", "config": {"body": "file"}},
            "look": {"type": "reports.table_stylizer"}})))

    def open_it(tab):
        win.tabs.setCurrentWidget(tab)
        settle()
        select_only(tab, block)
        press(win)

    seen = typed_in_the_first(win, [lambda tab=tab: open_it(tab) for tab in (tabs[0], tabs[1], tabs[0])])
    assert seen == [[begins] * 5, [begins, *TYPED[::-1], begins]]


def more_of(win, column):
    more_for(win, column, column)
    return more(win)


def bar_of(win, column):
    click_sample(win, on_text(column, 1))
    return bar(win)


def bar_of_the_header_row(win):
    """The header row chosen in Scope, whichever column is selected."""
    if not bars(win):
        bar_of(win, "team")
    set_scope(win, "The header row")
    return bar(win)


@UN1
@pytest.mark.parametrize("first, second", [
    ((body, "Fill"), (body, "Text")),
    ((body, "Border colour"), (body, "Stripes' fill")),
    ((more_of, "Left border colour", "team"), (more_of, "Right border colour", "team")),
    ((more_of, "Left border colour", "team"), (more_of, "Left border colour", "town")),
    ((bar_of, "Fill", "team"), (bar_of, "Fill", "town")),
    ((bar_of_the_header_row, "Fill"), (bar_of, "Fill", "town")),
], ids=["side by side", "of two rows", "of two sides", "of two columns", "of two columns in the bar",
        "of the header row and a column in the bar"])
def test_a_colour_typed_in_its_window_is_not_that_of_another(win, qtbot, tmp_path, first, second):
    """Type two colours in the window of Other colour… of one of the Table Stylizer's colours (Qt's own on Windows),
    then Cancel: in that of another there is nothing to undo; in the first one's again, Undo goes back through what was
    typed."""
    ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {})

    def press(where, name, *of):
        button, = [b for b in where(win, *of).findChildren(QToolButton) if b.accessibleName() == name and b.isVisible()]
        next(a for a in button.menu().actions() if a.text() == "Other colour…").trigger()

    seen, again = typed_in_the_first(win, [lambda of=of: press(*of) for of in (first, second, first)],
                                     ("#111111", "#222222"), "qt_colorname_lineedit")
    assert (seen, again) == ([seen[0]] * 4, [again[0], "#222222", "#111111", again[-1]])
    assert not {seen[0], again[0], again[-1]} & {"#111111", "#222222"}
