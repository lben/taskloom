"""The Table Stylizer's form on numbers and rules written into the flow file by hand (FX-5): word for word what a number
box says of a value it cannot show, that such a box still takes every number it allows, and how a rule's values read in
its boxes and in its sentence.

Through the real editor window, with no run, the form found and set as in tests/test_table_stylizer_editor.py. These
are the tests for bugs that mutation testing planted in the form and no test noticed."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLabel  # noqa: E402

from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import in_more  # noqa: E402
from tests.test_table_stylizer_editor import (click, config_of, enter, flow, group, included, more_for,  # noqa: E402
                                              number_boxes, one, open_rule, opened, plain, reads, row, rule_box,
                                              table_code, table_settings, values_row)

DATA = table_code({"n": [1, 2, 3]})


def size_box(win) -> QAbstractSpinBox:
    """The size of the table's text, in Table settings: it takes 6 to 72."""
    return one(table_settings(win, "Font:"), QAbstractSpinBox)


def down(box):
    """The Down arrow key, in the box: one less, as its small arrow does."""
    box.setFocus()
    QTest.keyClick(box, Qt.Key_Down)
    settle()


# --- a number box -----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-5")
def test_a_number_box_says_word_for_word_what_the_file_holds(win, tmp_path):
    """The size of the table's text (6 to 72) as the file has it: a size it can show, 72 and the whole 8.0 too, shows
    with px; 7.5 as it is written; anything else as it is written, with what the box takes. One of up to 24 characters
    is there whole; a longer one by its first 11 and how many digits a number has (the minus is none), how many
    characters a text."""
    said = {12: "12 px", 72: "72 px", 8.0: "8 px", 7.5: "7.5", True: "true: not 6 to 72", 73: "73: not 6 to 72",
            10**23: f"1{'0' * 23}: not 6 to 72", 10**24: "10000000000… (25 digits): not 6 to 72",
            -10**29: "-1000000000… (30 digits): not 6 to 72",
            "as large as the letterhead": "as large as… (26 characters): not 6 to 72"}
    shown = []
    for i, size in enumerate(said):
        opened(win, flow(tmp_path / f"flow{i}.yaml", DATA, {"table": {"size": size}}))
        shown.append(size_box(win).text())
    assert shown == list(said.values())


@pytest.mark.invariant("FX-5")
def test_a_number_box_that_names_a_value_still_takes_its_smallest_number(win, tmp_path):
    """The file has `size: true`. You type 6, the smallest size, over what the box says: the flow has 6, and the box
    says so. The Down arrow leaves it at 6."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"table": {"size": True}}))
    enter(size_box(win), 6)
    assert (config_of(tab)["table"], size_box(win).text()) == ({"size": 6}, "6 px")
    down(size_box(win))
    assert (config_of(tab)["table"], size_box(win).text()) == ({"size": 6}, "6 px")
    clean(win)


@pytest.mark.invariant("FX-5")
def test_one_step_under_the_smallest_line_height_is_normal_which_the_file_does_not_hold(win, tmp_path):
    """A column's line height is 8 px, the smallest. The Down arrow in its box: it says normal, and the column has no
    line height in the flow any more, rather than one of 7."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"columns": {"n": {"line_height": 8, "bold": True}}}))
    more_for(win, "n", "n")
    down(in_more(win, "Line height:", QAbstractSpinBox))
    assert in_more(win, "Line height:", QAbstractSpinBox).text() == "normal"
    assert config_of(tab)["columns"] == {"n": {"bold": True}}
    clean(win)


@pytest.mark.invariant("FX-5")
def test_a_long_text_for_the_first_rows_is_named_beside_the_box_by_its_start_and_length(win, tmp_path):
    """The file has a text of 26 characters where the number of rows goes: beside the box, its start and its length."""
    opened(win, flow(tmp_path / "flow.yaml", DATA, {"first_rows": "the first two hundred rows"}))
    assert "rows (the file has the first t… (26 characters): not a number)" in [
        plain(w) for w in row(group(win, "Rows"), "Rows:") if isinstance(w, QLabel)]


# --- a rule's values --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-5")
def test_a_rule_reads_its_values_as_the_column_shows_them_or_as_the_file_has_them(win, tmp_path):
    """The sentence of each rule on a column of two decimals: a number as the column shows it, up to 24 digits; one the
    column would show as another number (79.995) as it is written; a longer one by its first digits and how many it
    has; a text as it is written; a value not set as …. "Is one of" with one value and no list has that value; with
    none, none."""
    long = "[[Café, " + ", ".join(f"value{i}" for i in range(20)) + "], [2]]"  # (over 80 characters: still one line)
    rules = [({"kind": "above", "a": 95.5}, ["95.5"], "n above 95.50"),
             ({"kind": "above", "a": 79.995}, ["79.995"], "n above 79.995"),
             ({"kind": "above", "a": 10**23}, [f"1{'0' * 23}"], "n above 100,000,000,000,000,000,000,000.00"),
             ({"kind": "above", "a": 10**24}, [f"1{'0' * 24}"], "n above 10000000000… (25 digits)"),
             ({"kind": "above"}, [""], "n above …"),
             ({"kind": "between", "b": 3}, ["", "3"], "n above … and up to but not including 3.00"),
             ({"kind": "equal_to", "a": "yes"}, ["yes"], "n is yes"),
             ({"kind": "equal_to", "a": [["Café", *(f"value{i}" for i in range(20))], [2]]}, [long],
              f"n is [[Café, val… ({len(long)} characters)"),
             ({"kind": "is_one_of", "values": [1, 2]}, ["1, 2"], "n is one of 1.00, 2.00"),
             ({"kind": "is_one_of", "values": 3}, ["3"], "n is one of 3.00"),
             ({"kind": "is_one_of"}, [""], "n is one of")]
    number = {"format": "number", "decimals": 2, "thousands": True}
    opened(win, flow(tmp_path / "flow.yaml", DATA, {"columns": {"n": {"number": number}},
                                                    "rules": [{"columns": ["n"], **rule} for rule, _, _ in rules]}))
    shown = []
    for i in range(len(rules)):
        box = open_rule(win, i)
        shown.append(([b.text() for b in number_boxes(box)], reads(box).strip()))
    assert shown == [(boxes, sentence) for _, boxes, sentence in rules]


@pytest.mark.invariant("FX-5")
def test_an_ends_included_tick_shows_and_writes_whether_the_end_counts(win, tmp_path):
    """Above and Below have a tick "included" after their number, Between one after each of its two, Equal to none: on
    as the file has it. A click on it writes it into the flow, another takes it out again; the other end's stays."""
    rules = [{"columns": ["n"], "kind": "between", "a": 1, "b": 3, "b_in": True},
             {"columns": ["n"], "kind": "equal_to", "a": 3}]
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": rules}))
    open_rule(win, 1)
    assert included(rule_box(win)) == [] and len(number_boxes(rule_box(win))) == 1
    open_rule(win, 0)

    def ticks() -> list[bool]:
        assert [plain(w) for w in values_row(rule_box(win)) if isinstance(w, QLabel)] == ["from", "to"]
        return [tick.isChecked() for tick in included(rule_box(win))]

    assert ticks() == [False, True]
    for end, on, expected in ((0, [True, True], {"a_in": True, "b_in": True}), (1, [True, False], {"a_in": True}),
                              (0, [False, False], {}), (1, [False, True], {"b_in": True})):
        click(included(rule_box(win))[end])
        assert ticks() == on
        assert config_of(tab)["rules"] == [{"columns": ["n"], "kind": "between", "a": 1, "b": 3, **expected}, rules[1]]
    clean(win)


@pytest.mark.invariant("FX-5")
def test_ctrl_z_in_a_rules_box_takes_its_number_back_in_the_flow_too(win, tmp_path):
    """You type 9 over a rule's 5 and press Enter; Ctrl+Z in the box: it says 5 again, and the flow has 5."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [{"columns": ["n"], "kind": "above", "a": 5}]}))
    (box,) = number_boxes(open_rule(win, 0))
    win.activateWindow()
    QTest.mouseClick(box, Qt.LeftButton)
    box.selectAll()
    QTest.keyClicks(box, "9")
    QTest.keyClick(box, Qt.Key_Return)
    settle()
    assert config_of(tab)["rules"][0]["a"] == 9
    QTest.keySequence(QApplication.focusWidget(), QKeySequence(QKeySequence.Undo))
    settle()
    (box,) = number_boxes(rule_box(win))
    assert (box.text(), config_of(tab)["rules"][0]["a"]) == ("5", 5)
    clean(win)


@pytest.mark.invariant("FX-5")
@pytest.mark.parametrize("kind, end", [("above", "a"), ("between", "b")])
def test_ctrl_z_in_a_rules_box_puts_back_what_the_file_held_not_what_the_box_says_of_it(win, tmp_path, kind, end):
    """The file has a rule's number in quotes, "80", so as a text. You type 90 over it and press Enter; Ctrl+Z in the
    box and Enter: the flow has the text again, as it was written, and not the number 80. The same for the second number
    of a rule for those between two."""
    rule = {"columns": ["n"], "kind": kind, "a": 5, end: "80"}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}))
    box = number_boxes(open_rule(win, 0))[-1]
    assert box.text() == "80"
    win.activateWindow()
    QTest.mouseClick(box, Qt.LeftButton)
    box.selectAll()
    QTest.keyClicks(box, "90")
    QTest.keyClick(box, Qt.Key_Return)
    settle()
    assert config_of(tab)["rules"][0][end] == 90
    QTest.keySequence(QApplication.focusWidget(), QKeySequence(QKeySequence.Undo))
    settle()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Return)
    settle()
    assert (number_boxes(rule_box(win))[-1].text(), config_of(tab)["rules"]) == ("80", [rule])
    clean(win)
