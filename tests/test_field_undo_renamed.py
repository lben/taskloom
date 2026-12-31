"""Undo in a field once what it is of is called otherwise (docs/promises/field-undo.yaml, UN-1): a field is the same one
whatever the words beside it say now: a block's name, an input's, a column's header. And it is not another's that
has the same words.

In the editor's window, with keys and clicks."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit

import test_field_undo as field_undo
from test_field_undo import fields_in, go_into, key, leave_for_another, replace, shown, steps, undo
from test_field_undo_rest import bar_list, in_form, into_it
from test_paths_editor_editing import clean, flow_file, select_only, settle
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
