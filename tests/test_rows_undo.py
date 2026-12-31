"""Undo in the rows of a block's list in Properties: what mutation testing of the lists
(docs/promises/rows.mutants.yaml) found no test for. In the real editor, with the mouse and the keys, as
tests/test_rows.py does it (with its helpers)."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_curl_import import editing  # noqa: E402
from tests.test_paths_editor_editing import settle  # noqa: E402
from tests.test_rows import (HEADERS, add_line, open_cell, open_list, press, select_row, shown, table,  # noqa: E402
                             type_over)


@pytest.mark.invariant("UN-1")
def test_a_row_added_with_the_name_of_a_deleted_one_has_nothing_to_undo_in_its_value(qtbot, win, tmp_path):
    """Change the value of the header Accept twice, delete the row, and add a header Accept again by the line under the
    list. In its value, Ctrl+Z brings back nothing: what you had typed was in the row you deleted."""
    with editing(win):
        name, value = HEADERS.rows[0]
        open_list(qtbot, win, tmp_path, HEADERS, rows=HEADERS.rows[:1])
        for text in ("text/csv", "text/plain"):
            type_over(table(win, HEADERS), 0, "Value", text)
        select_row(table(win, HEADERS), 0)
        press(table(win, HEADERS), Qt.Key_Delete)
        assert shown(table(win, HEADERS)) == []
        line = add_line(win, HEADERS)
        QTest.mouseClick(line, Qt.LeftButton)
        QTest.keyClicks(line, f"{name}: {value}")
        QTest.keyClick(line, Qt.Key_Return)
        settle()

        cell, held = open_cell(table(win, HEADERS), 0, "Value"), []
        for _ in range(3):
            QTest.keySequence(cell, QKeySequence(QKeySequence.Undo))
            settle()
            held.append(cell.text())
        assert held == [value] * 3
        assert shown(table(win, HEADERS)) == [(name, value)]
