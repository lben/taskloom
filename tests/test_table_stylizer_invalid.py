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

from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QSpinBox  # noqa: E402
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, GREEN, NOT_HERE, RED, body, button, click,  # noqa: E402
                                              choose, config_of, enter, flow, group, in_combo, in_spin_box,
                                              more_for, number_boxes, one, open_rule, opened, pick_colour, row,
                                              rule_box, rule_items, run_now, set_header_text, table_code,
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
