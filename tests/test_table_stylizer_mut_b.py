"""The open rule's editor in the Table Stylizer's Properties (TS-3, with TS-6 for text shown as typed): what each of its
rows shows of the rule as the flow file holds it, and what each click, choice and typed value writes into the flow.

Driven through the real editor window as tests/test_table_stylizer_editor.py drives it (its helpers and names), with
no run: the rules are read from the flow file, so the form shows them before the first run. The expected texts are
the approved mockup's (notes/stages/stage-08-mockup, 7-rules.png and 7b-rule-kinds.png): "Column:" (the columns'
header texts, then the button "+ column"), "When it is:", "Value:" or "Values:" (Between: "from", a box, an
"included" tick, "to", a box, a tick), "Reads:", "Check Table line:" with "Edit SQL" and the line under them, "Then:"
(Fill, Text, B with the tooltip "Bold", I with "Italic"; a colour button's tooltip "<its name>: <its colour>"),
"Line:" (None, Underline, Strikethrough) and "Style:" ("the cells of <the columns>" or "the whole row"). The columns
are joined with "or", as the rule's sentence joins them, and an Is one of's values with ", ", as its sentence lists
them."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QLabel, QLineEdit, QRadioButton,  # noqa: E402
                               QToolButton)
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_editor import (GREEN, NO_COLOUR, SQL_KIND, button, choose, click,  # noqa: E402
                                              config_of, enter, flow, line_under, lines_shown, one, open_rule, opened,
                                              pick_colour, plain, row, rule_box, table_code, visible)

DARK_RED = "#9c0006"
DATA = table_code({"team": ["Ingest", "Billing"], "runs": [97, 12], "errors": [3, 0], "cost": [1.5, 2.25]})
LINES = ["None", "Underline", "Strikethrough"]  # TS-2: one line (none, underline or strikethrough)
PLUS_COLUMN = "+ column"  # (after the columns in the Column: row, as the approved mockup draws it)


def describe(widget) -> str:
    """A widget as a user reads it: a label's text, a box's text in [ ], a tick or a choice with on or off, a list's
    current choice in < >, a button's text (a toggle: with " on" when pressed in)."""
    if isinstance(widget, QLabel):
        return plain(widget)
    if isinstance(widget, QLineEdit):
        return f"[{widget.text()}]"
    if isinstance(widget, (QCheckBox, QRadioButton)):
        return f"{widget.text()} {'on' if widget.isChecked() else 'off'}"
    if isinstance(widget, QComboBox):
        return f"<{widget.currentText()}>"
    if isinstance(widget, QAbstractButton):
        return widget.text() + (" on" if widget.isChecked() else "")
    return type(widget).__name__


def shown(box, label: str) -> list[str]:
    """The row labelled `label` in the rule's editor, left to right, as describe() reads each of its parts."""
    field = row(box, label)[0]
    layout = field.layout()
    if layout is None:
        return [describe(field)]
    parts = [layout.itemAt(i).widget() for i in range(layout.count())]
    return [describe(w) for w in parts if w is not None and visible(w)]


def then_buttons(box) -> dict[str, QAbstractButton]:
    return {b.text(): b for b in row(box, "Then:") if isinstance(b, QToolButton) and visible(b)}


def value_box(box, label: str = "Value:") -> QLineEdit:
    return one(row(box, label), QLineEdit)


def no_error(win) -> bool:
    error = win.properties.error
    return error.isHidden() or not error.text()


# The rules as the flow file holds them, and what the open rule's editor shows of each.
RULES = [
    {"columns": ["runs", "errors"], "kind": "above", "a": 5, "a_in": True, "fill": GREEN, "color": DARK_RED,
     "bold": True, "italic": True, "line": "underline", "row": True},
    {"columns": ["runs"], "kind": "between", "a": 80, "b": 95, "b_in": True},
    {"columns": ["cost"], "kind": "equal_to", "a": "<b>x</b>"},
    {"columns": ["team"], "kind": "is_one_of", "values": ["Ingest", "Billing", 3]},
    {"columns": ["team"], "kind": "sql"},
    {"columns": ["runs"], "kind": "above"},
]
COLUMNS = {"cost": {"header": "<b>Cost</b>"}}


@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-6")
def test_each_rule_opens_showing_its_columns_values_line_changes_and_style_as_the_flow_holds_them(win, qtbot,
                                                                                               tmp_path):
    """Each rule, clicked in the Rules list, shows in its editor: its columns' header texts as typed (a <b> shows as
    typed), joined with "or", then + column; its kind; its values in their boxes and its "included" ticks (Above and
    Below: one box and a tick, Between: from, a box, a tick, to, a box, a tick, Equal to: one box and no tick, Is one
    of: one box listing them, with an example list when empty; a value not set: an empty box); the Check Table line,
    one per column, under "Check Table line:", as typed, and Edit SQL (off when there is no line yet, as no value is
    set); after Write the condition yourself, the Condition box (empty when the flow holds none); Then: Fill and Text
    showing their colours in their tooltips, B and I pressed in when set; Line: its choice among None, Underline and
    Strikethrough; Style: the cells of its columns or the whole row, the one set chosen."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"columns": COLUMNS, "rules": RULES}))
    with qtbot.captureExceptions() as raised:
        box = open_rule(win, 0)
        assert shown(box, "Column:") == ["runs or errors", PLUS_COLUMN]
        assert shown(box, "When it is:") == ["<Above>"]
        assert shown(box, "Value:") == ["[5]", "included on"]
        assert '"runs" >= 5\n"errors" >= 5' in [t.text() for t in box.findChildren(QLabel) if visible(t)], (
            lines_shown(box))
        assert button(box, "Edit SQL").isEnabled()
        assert shown(box, "Then:") == ["Fill", "Text", "B on", "I on"]
        tools = then_buttons(box)
        assert (tools["Fill"].toolTip(), tools["Text"].toolTip()) == (f"Fill: {GREEN}", f"Text: {DARK_RED}")
        assert (tools["B"].toolTip(), tools["I"].toolTip()) == ("Bold", "Italic")
        assert shown(box, "Line:") == ["<Underline>"]
        offered = one(row(box, "Line:"), QComboBox)
        assert [offered.itemText(i) for i in range(offered.count())] == LINES
        assert shown(box, "Style:") == ["the cells of runs or errors off", "the whole row on"]

        box = open_rule(win, 1)
        assert shown(box, "Values:") == ["from", "[80]", "included off", "to", "[95]", "included on"]

        box = open_rule(win, 2)
        assert shown(box, "Column:") == ["<b>Cost</b>", PLUS_COLUMN]
        assert shown(box, "Value:") == ["[<b>x</b>]"]
        assert line_under(box, "\"cost\" = '<b>x</b>'"), lines_shown(box)
        assert shown(box, "Then:") == ["Fill", "Text", "B", "I"]
        tools = then_buttons(box)
        assert all(t.toolTip().startswith(f"{name}: ") and "#" not in t.toolTip()
                   for name, t in (("Fill", tools["Fill"]), ("Text", tools["Text"]))), (
            tools["Fill"].toolTip(), tools["Text"].toolTip())
        assert shown(box, "Line:") == ["<None>"]
        assert shown(box, "Style:") == ["the cells of <b>Cost</b> on", "the whole row off"]

        box = open_rule(win, 3)
        assert shown(box, "Values:") == ["[Ingest, Billing, 3]"]
        example = value_box(box, "Values:").placeholderText()
        assert len([part for part in example.split(",") if part.strip()]) > 1, (
            f"an empty Values box shows no example list: {example!r}")

        box = open_rule(win, 4)
        assert shown(box, "When it is:") == [f"<{SQL_KIND}>"]
        assert shown(box, "Condition:") == ["[]"]

        box = open_rule(win, 5)
        assert shown(box, "Value:") == ["[]", "included off"]
        assert not button(box, "Edit SQL").isEnabled(), "Edit SQL can be clicked with no line to edit"
    assert not raised, f"Properties raised:\n{format_captured_exceptions(raised)}"
    assert config_of(tab)["rules"] == RULES, "opening the rules changed them"
    clean(win)


@pytest.mark.invariant("TS-3")
def test_each_change_in_the_open_rule_writes_the_flows_rule_and_taking_it_back_removes_the_setting(win, qtbot,
                                                                                                tmp_path):
    """In the open rule: B, I, a Text colour, Line Strikethrough and the whole row each write their setting into the
    flow's rule; B and I again, Text's Back to Taskloom's own look, Line None and the cells of its column take each one
    out again (Line None again changes nothing). A number typed in Above's box is its value; a text there is refused on
    Properties' error line, naming the rule and the value as Validate does, and the rule is kept; an empty box takes the
    value out (and again changes nothing). A text in Equal to's box is its value; Is one of's box takes its values
    separated by commas, numbers as numbers, and shows them so when the rule opens again. Picking Write the condition
    yourself is Edit SQL: the Condition box holds the rule's line."""
    rules = [{"columns": ["runs"], "kind": "above", "a": 5},
             {"columns": ["team"], "kind": "equal_to", "a": "Billing"},
             {"columns": ["team"], "kind": "is_one_of", "values": ["Ingest"]}]
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": rules}))
    expected = [dict(rule) for rule in rules]

    def rule_is(i: int, what: str):
        assert config_of(tab)["rules"] == expected, f"after {what}: {config_of(tab)['rules'][i]}"

    def own_colour(colour_button):
        found = [a for a in colour_button.menu().actions() if a.text() == NO_COLOUR]
        assert found, [a.text() for a in colour_button.menu().actions()]
        found[0].trigger()
        settle()

    with qtbot.captureExceptions() as raised:
        open_rule(win, 0)
        for what, action, change in (
                ("B", lambda: click(then_buttons(rule_box(win))["B"]), {"bold": True}),
                ("I", lambda: click(then_buttons(rule_box(win))["I"]), {"italic": True}),
                ("a Text colour", lambda: pick_colour(then_buttons(rule_box(win))["Text"], DARK_RED),
                 {"color": DARK_RED}),
                ("Line Strikethrough", lambda: choose(one(row(rule_box(win), "Line:"), QComboBox), "Strikethrough"),
                 {"line": "strikethrough"}),
                ("the whole row", lambda: click(one(row(rule_box(win), "Style:"), QRadioButton, "the whole row")),
                 {"row": True})):
            action()
            expected[0].update(change)
            rule_is(0, what)
        assert shown(rule_box(win), "Then:") == ["Fill", "Text", "B on", "I on"]
        for what, action, key in (
                ("B again", lambda: click(then_buttons(rule_box(win))["B"]), "bold"),
                ("I again", lambda: click(then_buttons(rule_box(win))["I"]), "italic"),
                ("Text's Taskloom's own", lambda: own_colour(then_buttons(rule_box(win))["Text"]), "color"),
                ("Line None", lambda: choose(one(row(rule_box(win), "Line:"), QComboBox), "None"), "line"),
                ("the cells of runs",
                 lambda: click(one(row(rule_box(win), "Style:"), QRadioButton, "the cells of runs")), "row")):
            action()
            expected[0].pop(key)
            rule_is(0, what)
        choose(one(row(rule_box(win), "Line:"), QComboBox), "None")
        rule_is(0, "Line None again")

        enter(value_box(rule_box(win)), "90")
        expected[0]["a"] = 90
        rule_is(0, "90 typed")
        enter(value_box(rule_box(win)), "abc")
        rule_is(0, "abc typed")
        error = win.properties.error
        assert not error.isHidden() and re.search(r"\brule 1: a: 'abc' is not a number", error.text()), (
            f"Properties' error line: {error.text()!r}")
        enter(value_box(rule_box(win)), "")
        expected[0].pop("a")
        rule_is(0, "the box emptied")
        assert "is not a number" not in win.properties.error.text()
        enter(value_box(rule_box(win)), "")
        rule_is(0, "the box emptied again")
        enter(value_box(rule_box(win)), "90")
        expected[0]["a"] = 90
        rule_is(0, "90 typed again")

        open_rule(win, 1)
        enter(value_box(rule_box(win)), "Failed")
        expected[1]["a"] = "Failed"
        rule_is(1, "Failed typed in Equal to's box")
        assert "is not a number" not in win.properties.error.text(), win.properties.error.text()

        open_rule(win, 2)
        enter(value_box(rule_box(win), "Values:"), "Ingest, 3, Billing")
        expected[2]["values"] = ["Ingest", 3, "Billing"]
        rule_is(2, "Ingest, 3, Billing typed in Is one of's box")
        open_rule(win, 1)
        assert shown(open_rule(win, 2), "Values:") == ["[Ingest, 3, Billing]"]

        open_rule(win, 0)
        choose(one(row(rule_box(win), "When it is:"), QComboBox), SQL_KIND)
        written = config_of(tab)["rules"][0]
        assert (written["kind"], written.get("sql")) == ("sql", '"runs" > 90'), written
        assert shown(rule_box(win), "Condition:") == ['["runs" > 90]']
    assert not raised, f"Properties raised:\n{format_captured_exceptions(raised)}"
    clean(win)


@pytest.mark.invariant("TS-3")
def test_a_long_rule_reads_in_full_within_the_width_of_properties(win, tmp_path):
    """An Is one of with forty values: its sentence under "Reads:" and its Check Table line (each well over 2,000 px
    on one line, wider than Properties on any screen) wrap onto more lines, within Properties' width."""
    rule = {"columns": ["n"], "kind": "is_one_of", "values": [f"value{i}" for i in range(40)]}
    opened(win, flow(tmp_path / "flow.yaml", table_code({"n": ["value1", "other"]}), {"rules": [rule]}))
    box = open_rule(win, 0)
    view = win.properties.viewport()
    reads = one(row(box, "Reads:"), QLabel)
    line = [t for t in box.findChildren(QLabel) if visible(t) and plain(t).startswith('"n" IN (')]
    assert len(line) == 1, lines_shown(box)
    for what, label in (("Reads", reads), ("the Check Table line", line[0])):
        right = label.mapTo(view, QPoint(label.width(), 0)).x()
        assert label.height() >= 2 * label.fontMetrics().height(), (
            f"{what} runs on one line: {label.width()} x {label.height()} px, its right edge at {right} px of "
            f"Properties' {view.width()}")
    clean(win)


@pytest.mark.invariant("TS-3")
def test_the_style_row_names_the_columns_by_their_header_texts(win, tmp_path):
    """A rule on success_pct, whose header text is Success %: its Column: row (Success %, then + column) and its Style
    row both name it Success %, as the approved mockup shows ("the cells of Success %")."""
    rule = {"columns": ["success_pct"], "kind": "above", "a": 95}
    config = {"columns": {"success_pct": {"header": "Success %"}}, "rules": [rule]}
    opened(win, flow(tmp_path / "flow.yaml", table_code({"success_pct": [99.2, 72.5]}), config))
    box = open_rule(win, 0)
    try:
        assert shown(box, "Column:") == ["Success %", PLUS_COLUMN]
        assert shown(box, "Style:") == ["the cells of Success % on", "the whole row off"]
    finally:
        clean(win)
