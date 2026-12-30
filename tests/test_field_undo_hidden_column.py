"""Undo of what you type in the Table Stylizer's totals rows (docs/promises/field-undo.yaml, UN-1): which of the lists
beside each other a change was in, also once a column is hidden and the lists of the others move over."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox

import test_field_undo as field_undo
from test_field_undo import CTRL, here, key, replace, shown, steps, undo
from test_field_undo_rest import into_it
from test_paths_editor_editing import clean, settle
from test_table_stylizer_clicks import ran
from test_table_stylizer_editor import config_of, table_code, untick_show

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)


def into_the_total_of(win, column: str):
    def its_list():
        (found,) = [w for w in win.properties.findChildren(QComboBox)
                    if w.isVisible() and w.accessibleName() == f"Totals row 1, {column}"]
        return found

    into_it(its_list)


@pytest.mark.invariant("UN-1")
def test_the_total_that_takes_a_hidden_columns_place_has_none_of_its_steps(win, qtbot, tmp_path):
    """Type the first column's total and hide that column: the second one's total is now where the first one's was, and
    Undo in it brings back nothing of what you typed in the first one's."""
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {
        "totals_rows": [{"team": {"text": "Total"}}]})

    into_the_total_of(win, "team")
    replace("All")
    key(Qt.Key_Return)
    settle()
    typed = [{"team": {"text": "All"}}]
    assert config_of(tab)["totals_rows"] == typed
    assert untick_show(win, "team")
    settle()
    assert config_of(tab)["columns"]["team"]["show"] is False
    into_the_total_of(win, "town")
    now = shown()
    assert steps(undo, 2) == [now, now]
    assert config_of(tab)["totals_rows"] == typed
    clean(win)


@pytest.mark.invariant("UN-1")
@pytest.mark.parametrize("leave", ["a click", "Tab"])
def test_a_total_completed_and_left_for_the_one_beside_it_keeps_its_step(win, qtbot, tmp_path, leave):
    """Type the first letter of a metric in the first column's total: its list completes it. Go straight to the second
    one's, with a click or with Tab: there is nothing to undo there, and back in the first, one Undo gives back what it
    held before."""
    ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "town": ["c", "d"]}), {
        "totals_rows": [{"team": {"text": "Total"}}]})
    into_the_total_of(win, "team")
    key(Qt.Key_A, CTRL)
    QTest.keyClicks(here(), "c")
    assert (shown(), here().lineEdit().selectedText()) == ("count", "ount")
    if leave == "Tab":
        key(Qt.Key_Tab)
        settle()
    into_the_total_of(win, "town")
    beside = [shown(), *steps(undo, 2)]
    into_the_total_of(win, "team")
    assert [beside, shown(), *steps(undo, 2)] == [[beside[0]] * 3, "Count", "Total", "Total"]
    clean(win)
