"""A flow file holding a Table Stylizer setting Validate refuses (saved by hand, or by an older build): Properties still
shows the Stylizer's form, as it does any other block's, so the user can see the value and fix it there.

For one value of each kind Validate refuses (notes/stages/stage-08-schema.md, section 3), opened in the real editor
(the `win` fixture, its own Taskloom folder; made-up data from a Python Code block, through a Check Table whose
results the Stylizer gets, so the Stylizer knows its columns before any run: check, outcome, rows, details):
- selecting the block raises nothing and Properties shows the form: its groups "Table settings", "Columns", "Rules"
  and "Rows";
- showing it changes nothing: the flow file's bytes, the flow's settings in the editor, and the flow is not marked
  changed (no silent correction);
- Properties' error line names the setting and the value, as it does for other blocks, and Validate lists the same
  problem as today (`stylize: <setting>: <where>: <why>`);
- the value changed in the form and the flow saved, Validate finds no problems and the file holds the new value.
The same, but for the change, for a value of the wrong type wherever the form reads it (as the block is selected, as
More… for a column opens, as a rule opens); and the error line shows a column name like <b>x</b> as written.
A rule naming a column the table lacks is not Validate's to find (it cannot know the table): the run fails naming the
rule and the column, the form shows before and after that run, and the rule removed in the form, the flow runs.
A rule whose value is an empty text or only spaces (TS-3: an empty cell matches only "is empty"), as written in the
file or typed in the open rule's value box, shows Validate's error in Properties' error line: the rule, and to use
"is empty".

Controls are found and set as in tests/test_table_stylizer_editor.py (its names and helpers); besides those, the
Table settings' border style is the list offering solid, dashed, dotted and double, and More… for a column has the
rows "Marks:" (a list: "1,234.56", "1.234,56", "1 234,56") and "Custom:" (a text box, taken on Enter).

Where a kind has values that the form shows without trouble and values that make it raise today, the case is one of
the latter where one was found: number marks and a custom number format on a column a rule tests (the rule's sentence
shows its value in that column's format)."""

import os
import re

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QAbstractButton, QCheckBox, QComboBox, QLineEdit, QSpinBox  # noqa: E402
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, GREEN, NOT_HERE, RED, body, button, click,  # noqa: E402
                                              choose, config_of, enter, flow, group, in_combo, in_spin_box,
                                              more_for, number_boxes, one, open_rule, opened, pick_colour, plain,
                                              row, rule_box, rule_items, run_now, set_header_text, table_code,
                                              table_settings, visible)

GROUPS = ("Table settings", "Columns", "Rules", "Rows")
DATA = table_code({"n": [1, 2, 3]})  # (Check Table's results, the Stylizer's table: check, outcome, rows, details)
RULE = {"columns": ["rows"], "kind": "above", "a": 3, "fill": GREEN}  # (its sentence shows 3 in the column's format)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


# --- what the user does and sees ------------------------------------------------------------------------------------

def shows_the_form(win, qtbot, tab):
    """Select the Stylizer, as a click on it does: nothing raises, and Properties shows the Stylizer's form."""
    with qtbot.captureExceptions() as raised:
        select_only(tab, "stylize")
    assert not raised, f"Properties raised showing the Stylizer:\n{format_captured_exceptions(raised)}"
    for title in GROUPS:
        group(win, title)


def left_as_written(tab, path, written: bytes, config: dict):
    assert path.read_bytes() == written, "showing the block changed the flow file"
    assert not tab.doc.dirty, "showing the block marked the flow as changed"
    assert config_of(tab) == config, f"showing the block changed its settings: {config_of(tab)}"


def validate(win) -> str:
    """Validate, as from the menu: the text of the box listing the flow's problems ("": none found)."""
    menu(win, "Validate").trigger()
    settle()
    boxes = list(win.message_boxes)
    win.message_boxes.clear()
    assert [(kind, title) for kind, (title, _) in boxes] in ([], [("warning", "The flow has problems")]), boxes
    return boxes[0][1][1] if boxes else ""


def holds(value, wanted) -> bool:
    """`value` has every key `wanted` has, at the same value (lists item by item)."""
    if isinstance(wanted, dict):
        return isinstance(value, dict) and all(k in value and holds(value[k], v) for k, v in wanted.items())
    if isinstance(wanted, list):
        return isinstance(value, list) and len(value) == len(wanted) and all(map(holds, value, wanted))
    return value == wanted


def saved_settings(path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"].get("config") or {}


# --- each kind of value Validate refuses, and how the user changes it in the form ----------------------------------

def first_rows_20(win):
    enter(one(row(group(win, "Rows"), "Rows:"), QSpinBox), 20)


def padding_15(win):
    enter(one(table_settings(win, "Padding:"), QSpinBox), 15)


def header_fill_amber(win):
    pick_colour(one(table_settings(win, "Header row:"), QAbstractButton, "Fill"), AMBER)


def border_style_solid(win):
    styles = [c for c in group(win, "Table settings").findChildren(QComboBox) if visible(c) and not in_combo(c)
              and [c.itemText(i).lower() for i in range(c.count())] == ["solid", "dashed", "dotted", "double"]]
    assert len(styles) == 1, f"Table settings show {len(styles)} lists of border styles"
    choose(styles[0], next(styles[0].itemText(i) for i in range(4) if styles[0].itemText(i).lower() == "solid"))


def font_georgia(win):
    choose(one(table_settings(win, "Font:"), QComboBox), "Georgia")


def size_15(win):
    enter(one(table_settings(win, "Font:"), QSpinBox), 15)


def border_width_1(win):
    enter(one(table_settings(win, "Borders:"), QSpinBox), 1)


def header_bold(win):
    """Tick the header row's Bold so it ends ticked (a click on a ticked box first unticks it)."""
    if one(table_settings(win, "Header row:"), QCheckBox, "Bold").isChecked():
        click(one(table_settings(win, "Header row:"), QCheckBox, "Bold"))
    click(one(table_settings(win, "Header row:"), QCheckBox, "Bold"))  # (Properties is built again after a change)


def marks_dot(win):
    more_for(win, "rows", "rows")
    choose(one([w for w in row(body(win), "Marks:") if isinstance(w, QComboBox) and w.isEnabled()], QComboBox),
           "1,234.56")


def custom_box(win) -> QLineEdit:
    return one([w for w in row(body(win), "Custom:") if isinstance(w, QLineEdit) and w.isEnabled()
                and not in_combo(w) and not in_spin_box(w)], QLineEdit)


def custom_number(win):
    more_for(win, "rows", "rows")
    enter(custom_box(win), "{:,.0f} checks")


def custom_date(win):
    more_for(win, "rows", "rows")
    enter(custom_box(win), "{:%d %b}")


def kind_above_3(win):
    choose(one(row(open_rule(win, 0), "When it is:"), QComboBox), "Above")
    enter(number_boxes(rule_box(win))[0], 3)


def from_70(win):
    open_rule(win, 0)
    enter(number_boxes(rule_box(win))[0], 70)


def header_text(win):
    set_header_text(win, "rows", "Rows checked")


def value_passed(win):
    open_rule(win, 0)
    enter(number_boxes(rule_box(win))[0], "passed")


def values_passed_warned(win):
    open_rule(win, 0)
    enter(number_boxes(rule_box(win))[0], "passed, warned")


# (the settings as written by hand; what Validate's line names: the setting and where, then the value; the change
# made in the form; what the saved settings then hold)
INVALID = [
    pytest.param({"first_rows": -3}, ("Only the first N rows", "-3"), first_rows_20, {"first_rows": 20},
                 marks=pytest.mark.invariant("TS-7"), id="a number out of range: first_rows -3"),
    pytest.param({"first_rows": 20_000_000}, ("Only the first N rows", "20000000"), first_rows_20, {"first_rows": 20},
                 marks=pytest.mark.invariant("TS-7"), id="a number out of range: first_rows 20000000"),
    pytest.param({"table": {"padding_left": 500}}, ("Table: padding_left", "500"), padding_15,
                 {"table": {"padding_left": 15}},
                 marks=pytest.mark.invariant("TS-2"), id="a number out of range: padding 500"),
    pytest.param({"header": {"fill": "red;}</style>"}}, ("Header: fill", "'red;}</style>'"), header_fill_amber,
                 {"header": {"fill": AMBER}},
                 marks=pytest.mark.invariant("TS-2"), id="a colour that is not #rrggbb"),
    pytest.param({"table": {"border": {"width": 1, "style": "wavy", "color": "#000000"}}},
                 ("Table: border: style", "'wavy'"), border_style_solid,
                 {"table": {"border": {"width": 1, "style": "solid", "color": "#000000"}}},
                 marks=pytest.mark.invariant("TS-2"), id="an unknown choice: border style"),
    pytest.param({"table": {"font": "Comic Sans; x"}}, ("Table: font", "'Comic Sans; x'"), font_georgia,
                 {"table": {"font": "Georgia"}},
                 marks=pytest.mark.invariant("TS-2"), id="an unknown choice: font"),
    pytest.param({"columns": {"rows": {"number": {"format": "number", "marks": "1'234.56"}}}, "rules": [RULE]},
                 ("Columns: rows: number: marks", "1'234.56"), marks_dot,
                 {"columns": {"rows": {"number": {"format": "number", "marks": "1,234.56"}}}, "rules": [RULE]},
                 marks=pytest.mark.invariant("TS-13"), id="an unknown choice: number marks, on a column a rule tests"),
    pytest.param({"columns": {"rows": {"number": {"format": "custom", "custom": "{:,.2f"}}}, "rules": [RULE]},
                 ("Columns: rows: number: custom", "'{:,.2f'"), custom_number,
                 {"columns": {"rows": {"number": {"format": "custom", "custom": "{:,.0f} checks"}}}, "rules": [RULE]},
                 marks=pytest.mark.invariant("TS-13"), id="a bad custom number format, on a column a rule tests"),
    pytest.param({"columns": {"rows": {"number": {"format": "date", "date": "custom", "date_custom": "{:%-d %b}"}}}},
                 ("Columns: rows: number: date_custom", "%-"), custom_date,
                 {"columns": {"rows": {"number": {"format": "date", "date": "custom", "date_custom": "{:%d %b}"}}}},
                 marks=pytest.mark.invariant("TS-13"), id="a bad custom date format"),
    pytest.param({"rules": [{"columns": ["rows"], "kind": "wavy", "fill": GREEN}]},
                 ("Rules: rule 1 (wavy): kind", "'wavy'"), kind_above_3,
                 {"rules": [{"columns": ["rows"], "kind": "above", "a": 3, "fill": GREEN}]},
                 marks=pytest.mark.invariant("TS-3"), id="a rule of an unknown kind"),
    pytest.param({"rules": [{"columns": ["rows"], "kind": "between", "a": 95, "b": 80, "fill": AMBER}]},
                 ("Rules: rule 1 (between)", "a (95) is above b (80)"), from_70,
                 {"rules": [{"columns": ["rows"], "kind": "between", "a": 70, "b": 80, "fill": AMBER}]},
                 marks=pytest.mark.invariant("TS-3"), id="a between with a above b"),
    pytest.param({"rules": [{"columns": ["outcome"], "kind": "equal_to", "a": "", "fill": RED}]},
                 ("Rules: rule 1 (equal_to)", "empty"), value_passed,
                 {"rules": [{"columns": ["outcome"], "kind": "equal_to", "a": "passed", "fill": RED}]},
                 marks=pytest.mark.invariant("TS-3"), id="an equal to an empty text"),
    pytest.param({"rules": [{"columns": ["outcome"], "kind": "is_one_of", "values": ["passed", "   "], "fill": RED}]},
                 ("Rules: rule 1 (is_one_of)", "empty"), values_passed_warned,
                 {"rules": [{"columns": ["outcome"], "kind": "is_one_of", "values": ["passed", "warned"],
                             "fill": RED}]},
                 marks=pytest.mark.invariant("TS-3"), id="an is one of holding only spaces"),
    pytest.param({"columns": ["rows"]}, ("Columns", "['rows'] is not a map"), header_text,
                 {"columns": {"rows": {"header": "Rows checked"}}},
                 marks=pytest.mark.invariant("TS-14"), id="a list where a map goes: columns"),
    pytest.param({"table": {"size": "big"}}, ("Table: size", "'big'"), size_15, {"table": {"size": 15}},
                 marks=pytest.mark.invariant("TS-2"), id="a text where a number goes: size"),
    pytest.param({"header": {"bold": "yes"}}, ("Header: bold", "'yes'"), header_bold, {"header": {"bold": True}},
                 marks=pytest.mark.invariant("TS-2"), id="a text where true or false goes: header bold"),
    pytest.param({"table": {"border": {"width": "x", "style": "solid", "color": "#000000"}}},
                 ("Table: border: width", "'x'"), border_width_1,
                 {"table": {"border": {"width": 1, "style": "solid", "color": "#000000"}}},
                 marks=pytest.mark.invariant("TS-2"), id="a text where a number goes: border width"),
]


@pytest.mark.parametrize("config, named, change, fixed", INVALID)
def test_a_setting_validate_refuses_shows_in_the_form_unchanged_and_changed_there_the_flow_is_valid(
        win, qtbot, tmp_path, config, named, change, fixed):
    """The flow file holds the setting as written by hand. Selecting the Stylizer raises nothing and shows its form;
    the file, the flow's settings and its changed mark stay as they were; Properties' error line and Validate name the
    setting and the value. Then the value changed in the form, and the flow saved: Validate finds no problems, and the
    file holds the new value."""
    where, what = named
    path = flow(tmp_path / "flow.yaml", DATA, config, after_checks=True)
    written = path.read_bytes()
    tab = opened(win, path, select=None)

    shows_the_form(win, qtbot, tab)

    left_as_written(tab, path, written, config)
    error = win.properties.error
    assert not error.isHidden() and where in error.text() and what in error.text(), (
        f"Properties' error line does not name {where} and {what}: {error.text()!r}")
    problems = validate(win)
    assert any(line.startswith(f"stylize: {where}") and what in line for line in problems.splitlines()), (
        f"Validate does not name {where} and {what}: {problems!r}")
    left_as_written(tab, path, written, config)

    with qtbot.captureExceptions() as raised:
        change(win)
        menu(win, "Save").trigger()
        settle()
    assert not raised, f"Properties raised as the value was changed:\n{format_captured_exceptions(raised)}"
    assert holds(saved_settings(path), fixed), saved_settings(path)
    assert validate(win) == "", "Validate still finds problems after the change"
    assert win.statusBar().currentMessage() == "flow.yaml: no problems found", win.statusBar().currentMessage()
    error = win.properties.error  # (Properties is built again after each change)
    assert error.isHidden() or not error.text(), error.text()
    clean(win)


# --- a value of the wrong type, wherever the form reads it -----------------------------------------------------------

def opens_more(win):
    more_for(win, "rows", "rows")


def opens_rule(win):
    open_rule(win, 0)


def wrong(config, where, what, invariant, opens=None, case=""):
    return pytest.param(config, (where, what), opens, marks=pytest.mark.invariant(invariant), id=case)


def _border(**over):
    return {"width": 1, "style": "solid", "color": "#000000", **over}


def _number(**over):
    return {"columns": {"rows": {"number": over}}}


RULE_ROWS = {"columns": ["rows"], "kind": "above", "a": 3}
RULE_ONE_OF = {"columns": ["outcome"], "kind": "is_one_of", "values": ["passed"]}

# (the settings as written by hand; what Validate's line names: the setting and where, then the value; what opens the
# part of the form that reads it, besides selecting the block: More… for the column rows, or the rule)
WRONG_TYPES = [
    wrong({"table": {"padding_left": "x"}}, "Table: padding_left", "'x'", "TS-2", case="table padding"),
    wrong({"table": {"font": 12}}, "Table: font", "12", "TS-2", case="table font"),
    wrong({"table": {"color": [1]}}, "Table: color", "[1]", "TS-2", case="table text colour"),
    wrong({"table": {"bold": "yes"}}, "Table: bold", "'yes'", "TS-2", case="table bold"),
    wrong({"table": {"border": "x"}}, "Table: border", "'x'", "TS-2", case="table border"),
    wrong({"table": {"border": _border(color=5)}}, "Table: border: color", "5", "TS-2", case="border colour"),
    wrong({"table": {"border": _border(style=[1])}}, "Table: border: style", "[1]", "TS-2", case="border style"),
    wrong({"table": {"borders": [1]}}, "Table: borders", "[1]", "TS-2", case="table borders"),
    wrong({"table": {"width": [1]}}, "Table: width", "[1]", "TS-2", case="table width"),
    wrong({"table": {"position": [1]}}, "Table: position", "[1]", "TS-2", case="table position"),
    wrong({"table": {"letter_spacing": "x"}}, "Table: letter_spacing", "'x'", "TS-2", opens_more,
          case="table letter spacing, in More…"),
    wrong({"header": {"fill": [1]}}, "Header: fill", "[1]", "TS-2", case="header fill"),
    wrong({"header": {"color": [1]}}, "Header: color", "[1]", "TS-2", case="header text colour"),
    wrong({"header": {"case": [1]}}, "Header: case", "[1]", "TS-2", case="header case"),
    wrong({"stripes": {"fill": [1]}}, "Stripes: fill", "[1]", "TS-2", case="stripes fill"),
    wrong({"columns": {"rows": "x"}}, "Columns: rows", "'x'", "TS-14", case="a column's settings"),
    wrong({"columns": {"rows": {"header": [1]}}}, "Columns: rows: header", "[1]", "TS-14", case="header text"),
    wrong({"columns": {"rows": {"align": [1]}}}, "Columns: rows: align", "[1]", "TS-2", case="column alignment"),
    wrong({"columns": {"rows": {"number": "x"}}}, "Columns: rows: number", "'x'", "TS-13", case="number settings"),
    wrong(_number(format=[1]), "Columns: rows: number: format", "[1]", "TS-13", case="number format"),
    wrong({"columns": {"rows": {"letter_spacing": "x"}}}, "Columns: rows: letter_spacing", "'x'", "TS-2", opens_more,
          case="column letter spacing"),
    wrong({"columns": {"rows": {"size": "x"}}}, "Columns: rows: size", "'x'", "TS-2", opens_more,
          case="column size"),
    wrong({"columns": {"rows": {"font": 12}}}, "Columns: rows: font", "12", "TS-2", opens_more, case="column font"),
    wrong({"columns": {"rows": {"fill": [1]}}}, "Columns: rows: fill", "[1]", "TS-2", opens_more,
          case="column fill"),
    wrong({"columns": {"rows": {"line_height": "x"}}}, "Columns: rows: line_height", "'x'", "TS-2", opens_more,
          case="column line height"),
    wrong({"columns": {"rows": {"valign": [1]}}}, "Columns: rows: valign", "[1]", "TS-2", opens_more,
          case="column vertical alignment"),
    wrong({"columns": {"rows": {"case": [1]}}}, "Columns: rows: case", "[1]", "TS-2", opens_more,
          case="column case"),
    wrong({"columns": {"rows": {"wrap": [1]}}}, "Columns: rows: wrap", "[1]", "TS-2", opens_more,
          case="column wrap"),
    wrong({"columns": {"rows": {"padding_left": "x"}}}, "Columns: rows: padding_left", "'x'", "TS-2", opens_more,
          case="column padding"),
    wrong({"columns": {"rows": {"border_top": _border(width="x")}}}, "Columns: rows: border_top: width", "'x'",
          "TS-2", opens_more, case="column side's border width"),
    wrong(_number(format="number", decimals="x"), "Columns: rows: number: decimals", "'x'", "TS-13", opens_more,
          case="decimals"),
    wrong(_number(format="number", thousands="yes"), "Columns: rows: number: thousands", "'yes'", "TS-13",
          opens_more, case="thousands separator"),
    wrong(_number(format="number", rounding=[1]), "Columns: rows: number: rounding", "[1]", "TS-13", opens_more,
          case="rounding"),
    wrong(_number(format="number", marks=[1]), "Columns: rows: number: marks", "[1]", "TS-13", opens_more,
          case="marks"),
    wrong(_number(format="currency", symbol=5), "Columns: rows: number: symbol", "5", "TS-13", opens_more,
          case="currency symbol"),
    wrong(_number(format="currency", negatives_red="yes"), "Columns: rows: number: negatives_red", "'yes'", "TS-13",
          opens_more, case="negatives in red"),
    wrong(_number(format="date", time="yes"), "Columns: rows: number: time", "'yes'", "TS-13", opens_more,
          case="date with its time"),
    wrong(_number(format="custom", custom=5), "Columns: rows: number: custom", "5", "TS-13", opens_more,
          case="custom number format"),
    wrong(_number(format="date", date_custom=5), "Columns: rows: number: date_custom", "5", "TS-13", opens_more,
          case="custom date format"),
    wrong({"rules": ["x"]}, "Rules: rule 1", "'x'", "TS-3", case="a rule"),
    wrong({"rules": [{**RULE_ROWS, "columns": [1]}]}, "Rules: rule 1 (above): columns", "[1]", "TS-3",
          case="rule columns"),
    wrong({"rules": [{**RULE_ROWS, "fill": [1]}]}, "Rules: rule 1 (above): fill", "[1]", "TS-3", case="rule fill"),
    wrong({"rules": [{**RULE_ROWS, "line": 5}]}, "Rules: rule 1 (above): line", "5", "TS-3", case="rule line"),
    wrong({"rules": [{**RULE_ROWS, "kind": [1]}]}, "Rules: rule 1 ([1]): kind", "[1]", "TS-3", opens_rule,
          case="rule kind, opened"),
    wrong({"rules": [{**RULE_ROWS, "a": [1]}]}, "Rules: rule 1 (above): a", "[1]", "TS-3", opens_rule,
          case="rule value, opened"),
    wrong({"rules": [{**RULE_ROWS, "a_in": "yes"}]}, "Rules: rule 1 (above): a_in", "'yes'", "TS-3", opens_rule,
          case="rule's or equal, opened"),
    wrong({"rules": [{"columns": ["rows"], "kind": "between", "a": 1, "b": 3, "b_in": "yes"}]},
          "Rules: rule 1 (between): b_in", "'yes'", "TS-3", opens_rule, case="between's second or equal, opened"),
    wrong({"rules": [{"columns": ["rows"], "kind": "sql", "sql": 5}]}, "Rules: rule 1 (sql): sql", "5", "TS-3",
          opens_rule, case="rule's condition, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": 5}]}, "Rules: rule 1 (is_one_of): values", "5", "TS-3", opens_rule,
          case="is one of's values a number, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": True}]}, "Rules: rule 1 (is_one_of): values", "True", "TS-3",
          opens_rule, case="is one of's values true, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": "passed"}]}, "Rules: rule 1 (is_one_of): values", "'passed'", "TS-3",
          opens_rule, case="is one of's values a text, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": {"passed": 1}}]}, "Rules: rule 1 (is_one_of): values",
          "{'passed': 1}", "TS-3", opens_rule, case="is one of's values a map, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": [[1], "passed"]}]}, "Rules: rule 1 (is_one_of): values",
          "[[1], 'passed']", "TS-3", opens_rule, case="is one of's value a list, opened"),
    wrong({"rules": [{**RULE_ONE_OF, "values": [True]}]}, "Rules: rule 1 (is_one_of): values", "[True]", "TS-3",
          opens_rule, case="is one of's value true, opened"),
    wrong({"rules": [{**RULE_ROWS, "columns": 5}]}, "Rules: rule 1 (above): columns", "5", "TS-3", opens_rule,
          case="rule columns a number, opened"),
    wrong({"rules": [{**RULE_ROWS, "columns": "rows"}]}, "Rules: rule 1 (above): columns", "'rows'", "TS-3",
          opens_rule, case="rule columns a text, opened"),
    wrong({"rules": [{**RULE_ROWS, "columns": {"rows": 1}}]}, "Rules: rule 1 (above): columns", "{'rows': 1}", "TS-3",
          opens_rule, case="rule columns a map, opened"),
    wrong({"rules": [{**RULE_ROWS, "kind": 5}]}, "Rules: rule 1 (5): kind", "5", "TS-3", opens_rule,
          case="rule kind a number, opened"),
    wrong({"rules": [{**RULE_ROWS, "row": "yes"}]}, "Rules: rule 1 (above): row", "'yes'", "TS-3", opens_rule,
          case="rule's whole row, opened"),
    wrong({"rules": [{**RULE_ROWS, "a": True}]}, "Rules: rule 1 (above): a", "True", "TS-3", opens_rule,
          case="rule value true, opened"),
    wrong({"rules": [{**RULE_ROWS, "a": None}]}, "Rules: rule 1 (above): a", "None", "TS-3", opens_rule,
          case="rule value empty, opened"),
    wrong({"rules": [{"columns": ["rows"], "kind": "between", "a": 1, "b": "x"}]}, "Rules: rule 1 (between): b",
          "'x'", "TS-3", opens_rule, case="between's second value, opened"),
    wrong({"rules": [{"columns": ["rows"], "kind": "between", "a": 1, "b": [3]}]}, "Rules: rule 1 (between): b",
          "[3]", "TS-3", opens_rule, case="between's second value a list, opened"),
    wrong({"rules": [{"columns": ["rows"], "kind": "sql", "sql": ["\"rows\" > 1"]}]}, "Rules: rule 1 (sql): sql",
          "['\"rows\" > 1']", "TS-3", opens_rule, case="rule's condition a list, opened"),
    wrong({"rules": [{**RULE_ROWS, "fill": 5}]}, "Rules: rule 1 (above): fill", "5", "TS-3", opens_rule,
          case="rule fill a number, opened"),
    wrong({"rules": [{**RULE_ROWS, "color": [1]}]}, "Rules: rule 1 (above): color", "[1]", "TS-3", opens_rule,
          case="rule text colour, opened"),
    wrong({"rules": [{**RULE_ROWS, "bold": "yes"}]}, "Rules: rule 1 (above): bold", "'yes'", "TS-3", opens_rule,
          case="rule bold, opened"),
    wrong({"rules": [{**RULE_ROWS, "italic": 1}]}, "Rules: rule 1 (above): italic", "1", "TS-3", opens_rule,
          case="rule italic, opened"),
    wrong({"rules": [{**RULE_ROWS, "line": [1]}]}, "Rules: rule 1 (above): line", "[1]", "TS-3", opens_rule,
          case="rule line a list, opened"),
]


@pytest.mark.parametrize("config, named, opens", WRONG_TYPES)
def test_a_value_of_the_wrong_type_shows_in_the_form_unchanged_and_the_error_line_names_it(
        win, qtbot, tmp_path, config, named, opens):
    """A value of a type its setting does not take (a text for a number or for true or false, a list or a number for
    a choice, a colour or a text, a text for a map), read by the form as the block is selected, or as More… for the
    column or the rule is opened: nothing raises and Properties shows the form; the file, the flow's settings and its
    changed mark stay as they were; Properties' error line and Validate name the setting and the value."""
    where, what = named
    path = flow(tmp_path / "flow.yaml", DATA, config, after_checks=True)
    written = path.read_bytes()
    tab = opened(win, path, select=None)

    shows_the_form(win, qtbot, tab)
    if opens:
        with qtbot.captureExceptions() as raised:
            try:
                opens(win)
            finally:  # (what raised is the failure, rather than what the form then lacks)
                assert not raised, f"Properties raised opening it:\n{format_captured_exceptions(raised)}"

    left_as_written(tab, path, written, config)
    error = win.properties.error
    assert not error.isHidden() and where in error.text() and what in error.text(), (
        f"Properties' error line does not name {where} and {what}: {error.text()!r}")
    problems = validate(win)
    assert any(line.startswith(f"stylize: {where}") and what in line for line in problems.splitlines()), (
        f"Validate does not name {where} and {what}: {problems!r}")
    clean(win)


def rows_shown(win) -> dict:
    """What the Rows group's "Rows:" row shows: its list's choice, and its count box's number and whether it is on."""
    shown = row(group(win, "Rows"), "Rows:")
    count = one(shown, QSpinBox)
    return {"list": one(shown, QComboBox).currentText(), "count": count.text(), "count on": count.isEnabled()}


# (first_rows as written by hand; the value as Validate's line names it)
FIRST_ROWS_WRONG = [
    pytest.param("ten", "'ten'", id="first_rows a text"),
    pytest.param(2.5, "2.5", id="first_rows a decimal"),
    pytest.param(True, "True", id="first_rows true"),
    pytest.param([1], "[1]", id="first_rows a list"),
]


@pytest.mark.invariant("TS-7")
@pytest.mark.parametrize("value, what", FIRST_ROWS_WRONG)
def test_only_the_first_n_rows_of_the_wrong_type_shows_in_the_form_as_unset(win, qtbot, tmp_path, value, what):
    """TS-7: first_rows written by hand as a text, a decimal, true or a list (a type it does not take): the Rows row
    shows what it shows for a flow without first_rows (opened first, in the same editor), not "Only the first" as if
    set; the file, the flow's settings and its changed mark stay as written; Properties' error line and Validate name
    Only the first N rows and the value."""
    unset = opened(win, flow(tmp_path / "unset.yaml", DATA, {}, after_checks=True), select=None)
    shows_the_form(win, qtbot, unset)
    as_unset = rows_shown(win)

    config = {"first_rows": value}
    path = flow(tmp_path / "flow.yaml", DATA, config, after_checks=True)
    written = path.read_bytes()
    tab = opened(win, path, select=None)
    assert win.tabs.currentWidget() is tab, "the flow opened is not the one shown"
    shows_the_form(win, qtbot, tab)

    assert rows_shown(win) == as_unset, f"first_rows {value!r} shows {rows_shown(win)}, not as unset: {as_unset}"
    left_as_written(tab, path, written, config)
    error = win.properties.error
    assert not error.isHidden() and "Only the first N rows" in error.text() and what in error.text(), (
        f"Properties' error line does not name Only the first N rows and {what}: {error.text()!r}")
    problems = validate(win)
    assert any(line.startswith("stylize: Only the first N rows") and what in line for line in problems.splitlines()), (
        f"Validate does not name Only the first N rows and {what}: {problems!r}")
    clean(win)


@pytest.mark.invariant("TS-6")
def test_the_error_line_shows_a_column_name_like_markup_as_written(win, qtbot, tmp_path):
    """TS-6 (every text shows as text): a column named <b>x</b> whose fill Validate refuses: Properties' error line
    shows "Columns: <b>x</b>: fill" as written, not x in bold."""
    config = {"columns": {"<b>x</b>": {"fill": "red"}}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True), select=None)

    shows_the_form(win, qtbot, tab)

    error = win.properties.error
    assert not error.isHidden() and "Columns: <b>x</b>: fill" in plain(error), (
        f"Properties' error line shows {plain(error)!r} (its text: {error.text()!r})")
    clean(win)


@pytest.mark.invariant("TS-10")
def test_a_rule_naming_a_column_the_table_lacks_shows_in_the_form_the_run_names_it_and_removed_there_the_flow_runs(
        win, qtbot, tmp_path):
    """A rule on "cost", which the table (check, outcome, rows, details) lacks. Before any run and after the run, the
    form shows, the rule saying "not in this table", and the file and settings stay as written; the run fails at the
    Stylizer naming the rule and the column. The rule removed in the form and the flow saved, the next run succeeds."""
    config = {"rules": [{"columns": ["cost"], "kind": "above", "a": 100, "fill": RED}]}
    path = flow(tmp_path / "flow.yaml", DATA, config, after_checks=True)
    written = path.read_bytes()
    tab = opened(win, path, select=None)

    shows_the_form(win, qtbot, tab)
    assert len(rule_items(win)) == 1 and NOT_HERE in rule_items(win)[0], rule_items(win)
    left_as_written(tab, path, written, config)

    run_now(win, qtbot, tab)
    failed = tab.block_info.get("stylize") or {}
    assert failed.get("status") == "failed", failed
    assert failed["error"].startswith("Rules: rule 1 (above)") and "cost" in failed["error"] and NOT_HERE in failed[
        "error"], failed["error"]
    shows_the_form(win, qtbot, tab)
    assert len(rule_items(win)) == 1 and NOT_HERE in rule_items(win)[0], rule_items(win)
    left_as_written(tab, path, written, config)

    open_rule(win, 0)
    click(button(group(win, "Rules"), "Remove"))
    menu(win, "Save").trigger()
    settle()
    assert not saved_settings(path).get("rules"), saved_settings(path)
    run_now(win, qtbot, tab)
    assert (tab.block_info.get("stylize") or {}).get("status") == "success", tab.block_info.get("stylize")
    clean(win)


# (the rule as the file holds it; what is typed in its value box, then Enter)
TYPED_EMPTY = [
    pytest.param({"columns": ["outcome"], "kind": "equal_to", "a": "passed", "fill": RED}, "",
                 id="equal to, its value cleared"),
    pytest.param({"columns": ["outcome"], "kind": "is_one_of", "values": ["passed", "warned"], "fill": RED},
                 "passed, , warned", id="is one of, an empty value between two commas"),
]


@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("rule, typed", TYPED_EMPTY)
def test_an_empty_value_typed_in_the_rule_form_shows_the_error_to_use_is_empty(win, qtbot, tmp_path, rule, typed):
    """TS-3 (an empty cell matches only "is empty"): the open rule's value box of an equal to cleared, or an empty
    value typed between two commas in an is one of's: nothing raises, and Properties' error line names rule 1 and
    says to use "is empty", as Validate says of such a rule in the file."""
    path = flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}, after_checks=True)
    tab = opened(win, path, select=None)
    shows_the_form(win, qtbot, tab)

    with qtbot.captureExceptions() as raised:
        open_rule(win, 0)
        enter(number_boxes(rule_box(win))[0], typed)
    assert not raised, f"Properties raised as the value was typed:\n{format_captured_exceptions(raised)}"
    error = win.properties.error
    assert not error.isHidden() and re.search(r"\brule 1\b.*\b(use|pick|choose)\b.*\bis[ _]empty\b", error.text(),
                                              re.I | re.S), (
        f"Properties' error line does not name rule 1 and say to use is empty: {error.text()!r} (the rule now: "
        f"{config_of(tab).get('rules')})")
    clean(win)
