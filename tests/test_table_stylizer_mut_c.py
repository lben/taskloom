"""The Table Stylizer's number formats as the form shows and changes them (stage 8a, gate 6, mutation survivors group
C): TS-13 (More…'s Number rows show each setting of the flow, the choices of each list, the decimals' range, and only
the rows the column's format uses can be changed; each choice and a typed currency symbol are written to the flow; a
number of decimals typed with the keys is one change; the bar shows the column's format and its quick buttons keep
the decimals from 0 to 10), TS-2 (More…'s text size: 6 to 72 px) and TS-3 (a rule's value typed with decimals is a
number; "nan" typed in Is one of stays a text and matches the cell "nan").

Driven through the real editor window as tests/test_table_stylizer_editor.py and _clicks.py drive it, with their
helpers. The texts are the approved mockup's (notes/stages/stage-08-mockup, picture 12: "Number", Decimals "2" with a
ticked "thousands separator", "Round (as Excel)", "1,234.56", "$" and "before", "(1,234.10)" with "in red",
"0.955 shows 95.5 %", "2026-12-08" with "with the time"; its caption: "Round as Excel, or Cut extra decimals";
picture 12c: Custom uses the Custom box and Rounding only; picture 12e: Date uses the Date list and the Custom box;
the mockup's other percent choice "the values are already 0 to 100 (95.5 shows 95.5 %)"), TS-13's lists ($, €, £,
¥; -1,234.10 or (1,234.10); 1,234.56, 1.234,56 or 1 234,56) and examples ({:,.2f} kg, {:%d %b %Y, %H:%M}), and the
guide's ranges (decimals 0 to 10, size 6 to 72 px)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QSpinBox  # noqa: E402

from tests.test_paths_editor_editing import clean, menu, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (NUMBER_FORMAT, bar_press, click_sample, fields, in_bar,  # noqa: E402
                                              in_more, more, on_text, ran, selects)
from tests.test_table_stylizer_editor import (GREEN, QUICK, add_rule, choose, config_of, fills, in_combo,  # noqa: E402
                                              in_spin_box, more_for, plain, table_code, visible, wait_for)

ROWS = ["Format:", "Decimals:", "Rounding:", "Marks:", "Currency:", "Negatives:", "Percent:", "Date:", "Custom:"]
ROUNDINGS = ["Round (as Excel)", "Cut extra decimals"]  # picture 12's caption
MARKS = ["1,234.56", "1.234,56", "1 234,56"]  # TS-13
SYMBOLS = ["$", "€", "£", "¥"]  # TS-13
PLACES = ["before", "after"]  # picture 12, the guide
NEGATIVES = ["-1,234.10", "(1,234.10)"]  # TS-13
PERCENTS = ["0.955 shows 95.5 %", "the values are already 0 to 100 (95.5 shows 95.5 %)"]  # picture 12, the mockup
NUMBER_EXAMPLE, DATE_EXAMPLE = "{:,.2f} kg", "{:%d %b %Y, %H:%M}"  # TS-13's first examples
UNSET = {"Decimals:": ["2", "[x] thousands separator"], "Rounding:": [ROUNDINGS[0]], "Marks:": [MARKS[0]],
         "Currency:": ["$", "before"], "Negatives:": [NEGATIVES[0], "[ ] in red"], "Percent:": [PERCENTS[0]],
         "Date:": ["2026-12-08", "[ ] with the time"], "Custom:": [f"<{NUMBER_EXAMPLE}>"]}  # picture 12's unset rows
TWO_TIMES = "[dt.datetime(2026, 12, 8, 7, 0), dt.datetime(2026, 12, 9, 18, 30)]"


def controls(win, label: str) -> list:
    """The controls of More…'s row `label`, left to right."""
    found = [w for w in fields(more(win), label) if isinstance(w, (QComboBox, QSpinBox, QCheckBox, QLineEdit))
             and visible(w) and not in_combo(w) and not in_spin_box(w)]
    return list(dict.fromkeys(found))


def reads(widget) -> str:
    """What a control shows: a list's or a box's text, a tick as [x] or [ ] and its words, an empty text box its grey
    example in < >."""
    if isinstance(widget, QComboBox):
        return widget.currentText()
    if isinstance(widget, QCheckBox):
        return f"[{'x' if widget.isChecked() else ' '}] {widget.text()}"
    if isinstance(widget, QSpinBox):
        return widget.text()
    return widget.text() or f"<{widget.placeholderText()}>"


def number_rows(win) -> tuple[dict, set]:
    """More…'s Number rows as a user reads them, and the rows that can be changed."""
    shown = {label: [reads(w) for w in controls(win, label)] for label in ROWS}
    usable = {label for label in ROWS if controls(win, label) and controls(win, label)[0].isEnabled()}
    return shown, usable


def items(combo: QComboBox) -> list[str]:
    return [combo.itemText(i) for i in range(combo.count())]


def heading_and_rows(win) -> list[str]:
    """The texts of More…'s form rows from the row before "Format:" on: a heading, then the rows' labels."""
    for form in more(win).findChildren(QFormLayout):
        texts = []
        for r in range(form.rowCount()):
            item = form.itemAt(r, QFormLayout.LabelRole) or form.itemAt(r, QFormLayout.SpanningRole)
            texts.append(plain(item.widget()) if item and isinstance(item.widget(), QLabel) else "")
        if "Format:" in texts:
            at = texts.index("Format:")
            return texts[at - 1:at + len(ROWS)]
    raise AssertionError("More… has no row 'Format:'")


@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-2")
def test_more_shows_each_number_setting_of_the_flow_its_choices_and_only_the_rows_its_format_uses(win, qtbot,
                                                                                                  tmp_path):
    """More… for each column, under a heading "Number": item (no format) shows Taskloom's own and picture 12's
    unset values, and only Format can be changed; amount (Number) shows the unset values and uses Decimals, Rounding
    and Marks; cost (Currency, every setting set) shows each of them and uses Currency and Negatives too; share
    (Percent of values already 0 to 100, 1 decimal) uses Decimals, Rounding, Marks and Percent; day (Date, 8 Dec 2026
    with the time) and stamp (a custom date) use the Date list and the Custom box, whose grey example is a date's;
    weight (Custom, cut) uses Rounding and the Custom box. The lists offer TS-13's choices; Decimals goes from 0 to 10
    with no unit, the text size from 6 to 72 px."""
    code = ("import datetime as dt\n"
            f"table = pl.DataFrame({{'item': ['Paper', 'Toner'], 'amount': [1234.5, 99.125], "
            f"'cost': [1234.5, -150.456], 'share': [95.5, 50.0], 'day': {TWO_TIMES}, 'stamp': {TWO_TIMES}, "
            f"'weight': [1234.5, 2.0]}})\n")
    config = {"columns": {
        "amount": {"number": {"format": "number"}},
        "cost": {"number": {"format": "currency", "decimals": 4, "thousands": False, "rounding": "cut",
                            "marks": "1 234,56", "symbol": "£", "symbol_at": "after", "negatives": "brackets",
                            "negatives_red": True}},
        "share": {"number": {"format": "percent", "percent": "hundred", "decimals": 1}},
        "day": {"number": {"format": "date", "date": "8 Dec 2026", "time": True}},
        "stamp": {"number": {"format": "date", "date": "custom", "date_custom": "{:%d %b %Y}"}},
        "weight": {"number": {"format": "custom", "custom": "{:,.1f} kg", "rounding": "cut"}}}}
    ran(win, qtbot, tmp_path, code, config)

    def check(column: str, changed: dict, usable: set, only: tuple = ROWS):
        more_for(win, column, column)
        shown, can = number_rows(win)
        expected = {**UNSET, **changed}
        assert {k: shown[k] for k in only} == {k: expected[k] for k in only}, (column, shown)
        assert can == usable, f"{column}: the rows that can be changed are {sorted(can)}, not {sorted(usable)}"

    check("item", {"Format:": ["Taskloom's own"]}, {"Format:"})
    heading = heading_and_rows(win)
    assert heading[:1] and re.fullmatch(r"Number( .*)?", heading[0]) and heading[1:] == ROWS, heading
    check("amount", {"Format:": ["Number"]}, {"Format:", "Decimals:", "Rounding:", "Marks:"})
    check("cost", {"Format:": ["Currency"], "Decimals:": ["4", "[ ] thousands separator"],
                   "Rounding:": [ROUNDINGS[1]], "Marks:": ["1 234,56"], "Currency:": ["£", "after"],
                   "Negatives:": [NEGATIVES[1], "[x] in red"]},
          {"Format:", "Decimals:", "Rounding:", "Marks:", "Currency:", "Negatives:"})
    lists = {label: [items(w) for w in controls(win, label) if isinstance(w, QComboBox)]
             for label in ("Rounding:", "Marks:", "Currency:", "Negatives:", "Percent:")}
    assert lists == {"Rounding:": [ROUNDINGS], "Marks:": [MARKS], "Currency:": [SYMBOLS, PLACES],
                     "Negatives:": [NEGATIVES], "Percent:": [PERCENTS]}, lists
    decimals = in_more(win, "Decimals:", QSpinBox)
    assert (decimals.minimum(), decimals.maximum(), decimals.suffix()) == (0, 10, ""), "Decimals is not 0 to 10"
    size = in_more(win, "Size:", QSpinBox)
    assert (size.minimum(), size.maximum(), size.suffix()) == (6, 72, " px"), (
        f"the size goes from {size.minimum()} to {size.maximum()}, written {size.suffix()!r}")
    check("share", {"Format:": ["Percent"], "Decimals:": ["1", "[x] thousands separator"], "Percent:": [PERCENTS[1]]},
          {"Format:", "Decimals:", "Rounding:", "Marks:", "Percent:"})
    check("day", {"Format:": ["Date"], "Date:": ["8 Dec 2026", "[x] with the time"], "Custom:": [f"<{DATE_EXAMPLE}>"]},
          {"Format:", "Date:", "Custom:"})
    check("stamp", {"Format:": ["Date"], "Custom:": ["{:%d %b %Y}"]}, {"Format:", "Date:", "Custom:"},
          ("Format:", "Custom:"))
    check("weight", {"Format:": ["Custom"], "Rounding:": [ROUNDINGS[1]], "Custom:": ["{:,.1f} kg"]},
          {"Format:", "Rounding:", "Custom:"})
    clean(win)


@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-11")
def test_more_writes_each_first_choice_a_typed_symbol_and_decimals_typed_with_the_keys_as_one_change(win, qtbot,
                                                                                                    tmp_path):
    """cost is Currency, cut, after, in brackets, 4 decimals; share is Percent of values already 0 to 100. In More…,
    picking Round (as Excel), before, -1,234.10 and 0.955 shows 95.5 % writes round, before, minus and fraction (or
    leaves them unset, which means the same); typing CHF as the symbol and Enter writes CHF; typing 10 in Decimals and
    Enter writes 10, and one Undo gives 4 back."""
    columns = {"item": ["Paper", "Toner"], "cost": [1234.5, -150.456], "share": [95.5, 50.0]}
    config = {"columns": {"cost": {"number": {"format": "currency", "rounding": "cut", "symbol_at": "after",
                                              "negatives": "brackets", "decimals": 4}},
                          "share": {"number": {"format": "percent", "percent": "hundred"}}}}
    tab = ran(win, qtbot, tmp_path, table_code(columns), config)

    def number(column: str) -> dict:
        return config_of(tab)["columns"][column]["number"]

    def combo(label: str, offered: str) -> QComboBox:
        found = [w for w in controls(win, label) if isinstance(w, QComboBox) and offered in items(w)]
        assert len(found) == 1, f"More…'s row {label} has no one list offering {offered!r}"
        return found[0]

    more_for(win, "cost", "cost")
    for label, text, key, value in (("Rounding:", ROUNDINGS[0], "rounding", "round"),
                                    ("Currency:", "before", "symbol_at", "before"),
                                    ("Negatives:", NEGATIVES[0], "negatives", "minus")):
        choose(combo(label, text), text)
        assert number("cost").get(key, value) == value, f"{text!r} wrote {key}: {number('cost').get(key)!r}"

    symbol = combo("Currency:", "€")
    assert symbol.isEditable(), "the currency symbol cannot be typed"
    symbol.lineEdit().selectAll()
    QTest.keyClicks(symbol.lineEdit(), "CHF")
    QTest.keyClick(symbol.lineEdit(), Qt.Key_Return)
    settle()
    assert number("cost").get("symbol") == "CHF", f"typing CHF wrote {number('cost')}"

    box = in_more(win, "Decimals:", QSpinBox)
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, "10")
    QTest.keyClick(box, Qt.Key_Return)
    settle()
    assert number("cost").get("decimals") == 10, f"typing 10 in Decimals wrote {number('cost')}"
    menu(win, "Undo").trigger()
    settle()
    assert number("cost").get("decimals") == 4, f"one Undo after typing 10 left {number('cost')}"

    more_for(win, "share", "share")
    choose(combo("Percent:", PERCENTS[0]), PERCENTS[0])
    assert number("share").get("percent", "fraction") == "fraction", number("share")
    clean(win)


@pytest.mark.invariant("TS-13")
def test_the_bar_shows_the_columns_format_and_its_quick_buttons_keep_the_decimals_from_0_to_10(win, qtbot, tmp_path):
    """cost is Currency with 10 decimals and no thousands separator: clicked, the bar's format list reads Currency;
    .0→.00 leaves 10 decimals (the most); 1,000 puts the separator back. share is Percent with 1 decimal: .00→.0 gives
    0, and again stays 0; the bar's list set to Currency makes it Currency."""
    columns = {"item": ["Paper", "Toner"], "cost": [1234.5, 99.5], "share": [0.955, 0.5]}
    config = {"columns": {"cost": {"number": {"format": "currency", "decimals": 10, "thousands": False}},
                          "share": {"number": {"format": "percent", "decimals": 1}}}}
    tab = ran(win, qtbot, tmp_path, table_code(columns), config)

    def number(column: str) -> dict:
        return config_of(tab)["columns"][column]["number"]

    click_sample(win, on_text("cost", 1))
    selects(win, ["cost"], "a click on cost")
    assert in_bar(win, QComboBox, NUMBER_FORMAT).currentText() == "Currency", (
        in_bar(win, QComboBox, NUMBER_FORMAT).currentText())
    bar_press(win, ".0→.00")
    assert number("cost").get("decimals") == 10, f".0→.00 on 10 decimals wrote {number('cost')}"
    bar_press(win, "1,000")
    assert number("cost").get("thousands", True) is True, f"1,000 on no separator wrote {number('cost')}"

    click_sample(win, on_text("share", 1))
    selects(win, ["share"], "a click on share")
    for _ in range(2):
        bar_press(win, ".00→.0")
        assert number("share").get("decimals") == 0, f".00→.0 from 1 decimal wrote {number('share')}"
    choose(in_bar(win, QComboBox, NUMBER_FORMAT), "Currency")
    assert number("share").get("format") == "currency", f"the bar's Currency wrote {number('share')}"
    clean(win)


@pytest.mark.invariant("TS-3")
def test_a_rule_value_typed_with_decimals_is_a_number_and_nan_typed_in_is_one_of_stays_a_text(win, qtbot, tmp_path):
    """Above 79.5 on rate is written as the number 79.5. Is one of "nan, n/a" on status is written as the texts nan
    and n/a, and its fill shows on the cells nan and n/a."""
    columns = {"rate": [79.5, 80.25, 95.0], "status": ["nan", "OK", "n/a"]}
    tab = ran(win, qtbot, tmp_path, table_code(columns))
    add_rule(win, "rate", "Above", a="79.5", fill=GREEN)
    add_rule(win, "status", "Is one of", a="nan, n/a", fill=GREEN)
    rules = config_of(tab).get("rules", [])
    assert [(r.get("a"), r.get("values")) for r in rules] == [(79.5, None), (None, ["nan", "n/a"])], rules
    wait_for(lambda: fills(win, "status") == [GREEN, fills(win, "status")[1], GREEN], QUICK,
             lambda: f"Is one of nan, n/a: status's fills are {fills(win, 'status')}")
    assert fills(win, "status")[1] != GREEN
    clean(win)
