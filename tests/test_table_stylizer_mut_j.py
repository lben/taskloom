"""The Table Stylizer where mutation run 2 of stage 8a left the form unguarded: the Rows group's count box, whose top is
the most Validate takes, and the block's other rows in Properties after a currency symbol is typed in More…
(docs/promises/table-stylizer.yaml: TS-7, TS-13).

Through the real editor window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block,
through a Check Table, so the Stylizer knows its columns before any run: check, outcome, rows, details), with real
keys typed into its boxes.

What the tests take as given: Validate refuses an "Only the first N rows" above 10,000,000, as it refuses one below 1
(the maintainer's decision, after mutation run 2), and the form writes no value Validate refuses; Properties shows the
block as the flow holds it after each edit there: its name as the canvas has it (a name is letters, digits and _:
typed with a space after it, the block gets the name without the space) and its timeout as written."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QComboBox, QLineEdit, QSpinBox  # noqa: E402

from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import more  # noqa: E402
from tests.test_table_stylizer_editor import (body, choose, config_of, flow, group, more_for, one, opened,  # noqa: E402
                                              row)
from tests.test_table_stylizer_invalid import DATA, validate  # noqa: E402

MOST_ROWS = 10_000_000  # (the most "Only the first N rows" Validate takes)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def typed(box, text: str):
    """Click into `box`, select what it holds, type `text` and press Enter."""
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, text)
    QTest.keyClick(box, Qt.Key_Return)
    settle()


def count_box(win) -> QSpinBox:
    return one(row(group(win, "Rows"), "Rows:"), QSpinBox)


@pytest.mark.invariant("TS-7")
def test_the_rows_count_box_goes_up_to_the_most_validate_takes_and_no_further(win, tmp_path):
    """Only the first chosen in the Rows group, 10000000 typed into its count box: the flow holds 10,000,000. The up
    arrow pressed there then leaves the box and the flow at 10,000,000, and Validate finds no problems."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True))
    try:
        choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "Only the first")
        typed(count_box(win), str(MOST_ROWS))
        assert config_of(tab).get("first_rows") == MOST_ROWS, f"typing {MOST_ROWS} wrote {config_of(tab)}"

        QTest.keyClick(count_box(win), Qt.Key_Up)
        settle()
        assert config_of(tab).get("first_rows") == MOST_ROWS, f"the up arrow at {MOST_ROWS} wrote {config_of(tab)}"
        assert count_box(win).value() == MOST_ROWS, f"the count box shows {count_box(win).value()}"
        assert validate(win) == "", "Validate finds problems in what the Rows group wrote"
    finally:
        clean(win)  # (a failure leaves no unsaved changes to ask about)


@pytest.mark.invariant("TS-13")
def test_after_a_currency_symbol_is_typed_properties_shows_the_blocks_new_timeout_and_name_as_the_flow_holds_them(
        win, tmp_path):
    """rows made Currency in More… and CHF typed as its symbol (then Enter): the flow holds CHF. Then, in the same
    Properties, "5m " typed as the block's Timeout: the flow holds 5m and the Timeout box reads 5m; and "report " typed
    as its Name: the block is named report, and the Name box reads report."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True))
    try:
        more_for(win, "rows", "rows")
        choose(one(row(more(win), "Format:"), QComboBox), "Currency")
        symbol = one([w for w in row(more(win), "Currency:") if isinstance(w, QComboBox) and w.isEditable()],
                     QComboBox)
        typed(symbol.lineEdit(), "CHF")
        assert config_of(tab)["columns"]["rows"]["number"].get("symbol") == "CHF", f"wrote {config_of(tab)['columns']}"

        typed(one(row(group(win, "Retry and timeout"), "Timeout"), QLineEdit), "5m ")
        assert tab.doc.blocks["stylize"].get("timeout") == "5m", f"the flow's timeout: {tab.doc.blocks['stylize']}"
        shown = one(row(group(win, "Retry and timeout"), "Timeout"), QLineEdit).text()
        assert shown == "5m", f"the Timeout box reads {shown!r}, the flow holds '5m'"

        typed(one(row(body(win), "Name"), QLineEdit), "report ")
        assert "report" in tab.doc.blocks and "stylize" not in tab.doc.blocks, f"the blocks: {list(tab.doc.blocks)}"
        shown = one(row(body(win), "Name"), QLineEdit).text()
        assert shown == "report", f"the Name box reads {shown!r}, the block is named 'report'"
    finally:
        clean(win)  # (a failure leaves no unsaved changes to ask about)
