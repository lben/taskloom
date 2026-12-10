"""The Table Stylizer's words where mutation run 2 of stage 8a left them unguarded: what pointing at a colour button
says (the style bar's, the form's Header row and Rows, an open rule's), Is one of's empty value box, and Validate's
words for a condition of more than one statement (docs/promises/table-stylizer.yaml: TS-2, TS-3, TS-11).

Through the real editor window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block, run
once for the sample to click, or through a Check Table so the Stylizer knows its columns before any run: check,
outcome, rows, details) and Validate (flow.validate, as `taskloom validate` calls it).

What the tests take as given: a colour button's tooltip reads "<its name>: <its words>" (tests/test_table_stylizer_
mut_d.py); only the words after ": " are checked here. The guide: pointing at the bar's Fill or Text colour names the
colour the selection shows, Taskloom's own look included (`none` for no fill; its text colour #1c2530). The approved
mockup (notes: stage-08-mockup, stylizer_mockup.py, colour_button and the form) for a button with no colour: the Header
row's Fill and the Rows' Fill "no fill", the Header row's Text "as the table", an open rule's Fill "no fill" and Text
"as it is". The form shows a value of another type as unset (the contract), with no colour
(tests/test_table_stylizer_mut_i.py); with nothing set, the form names Taskloom's own look
(tests/test_table_stylizer_mut_d.py), so a value of another type is how its Header row and Rows show no colour. Add
rule… adds a rule with no fill and no text colour. Is one of's empty box shows `a, b, c` (the guide); Validate refuses
a condition DuckDB reads as more than one statement, saying `a condition is one expression, with no ; ending it` (the
guide), in an error of the contract's shape (stage-08-schema.md, section 3: `<block id>: <setting label>: <where>:
<why>`).

Not tested: the bar's "as the table" for no text colour. No user reaches it: every look Validate takes has a text
colour (Taskloom's own, #1c2530, at least: a colour is #rrggbb, and "Taskloom's own" in a colour list unsets it), and
with a value Validate refuses Run now stops and the sample shows no table to click, so the bar never shows."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QLineEdit, QToolButton  # noqa: E402

from tests.table_stylizer_output import STYLIZE  # noqa: E402
from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_table_stylizer_clicks import in_bar, ran  # noqa: E402
from tests.test_table_stylizer_editor import (GREEN, RED, add_rule, config_of, flow, one, opened,  # noqa: E402
                                              row, rule_box, table_settings)
from tests.test_table_stylizer_invalid import DATA, shows_the_form  # noqa: E402
from tests.test_table_stylizer_mut_d import DATA as TEAMS_RUNS, select  # noqa: E402
from tests.test_table_stylizer_safety import problems  # noqa: E402

TASKLOOM_INK = "#1c2530"  # (Taskloom's own text colour, as the sample shows it)
TWO_STATEMENTS = "true) IS TRUE; SELECT 1 WHERE (true"  # (ends the rule's query and starts a second: two in all)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def words(buttons) -> list[str]:
    """What pointing at each button says after its name: the words after the first ": " of its tooltip."""
    return [b.toolTip().partition(": ")[2] for b in buttons]


def bar_words(win) -> list[str]:
    return words(in_bar(win, QToolButton, name) for name in ("Fill", "Text colour"))


@pytest.mark.invariant("TS-11")
def test_pointing_at_the_bars_fill_and_text_colour_names_the_colour_shown_taskloom_s_own_included(win, qtbot,
                                                                                                    tmp_path):
    """team filled green with red text, runs with no look set, the flow run once. A click on a runs cell: pointing at
    the bar's Fill says none (Taskloom's own look has no body fill) and at Text colour #1c2530 (its text colour). A
    click on a team cell: green and red."""
    ran(win, qtbot, tmp_path, TEAMS_RUNS, {"columns": {"team": {"fill": GREEN, "color": RED}}})
    try:
        select(win, "runs")
        own = bar_words(win)
        select(win, "team")
        named = bar_words(win)
    finally:
        clean(win)

    assert own == ["none", TASKLOOM_INK], f"with no look set, the bar's Fill and Text colour say {own}"
    assert named == [GREEN, RED], f"with {GREEN} on {RED} set, the bar's Fill and Text colour say {named}"


@pytest.mark.invariant("TS-2")
def test_the_header_rows_and_rows_colour_buttons_with_no_colour_say_no_fill_and_as_the_table(win, qtbot, tmp_path):
    """The Header row's fill and text colour and the stripes' fill each 5 in the flow file, a value of another type,
    which the form shows with no colour. Pointing at Table settings' Header row Fill says no fill, at its Text as the
    table, and at the Rows' Fill no fill."""
    config = {"header": {"fill": 5, "color": 5}, "stripes": {"fill": 5}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        header, rows = table_settings(win, "Header row:"), table_settings(win, "Rows:")
        said = words([one(header, QToolButton, "Fill"), one(header, QToolButton, "Text"), one(rows, QToolButton,
                                                                                              "Fill")])
    finally:
        clean(win)

    assert said == ["no fill", "as the table", "no fill"], f"Header row Fill, Text and Rows' Fill say {said}"


@pytest.mark.invariant("TS-3")
def test_a_new_rules_fill_and_text_say_no_fill_and_as_it_is(win, qtbot, tmp_path):
    """outcome selected in the Columns list, then Add rule…: the rule holds no fill and no text colour, and pointing
    at its Fill says no fill and at its Text as it is."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        add_rule(win, "outcome", "Above")
        rule = config_of(tab)["rules"][0]
        then = row(rule_box(win), "Then:")
        said = words([one(then, QToolButton, "Fill"), one(then, QToolButton, "Text")])
    finally:
        clean(win)

    assert "fill" not in rule and "color" not in rule, f"Add rule… wrote {rule}"
    assert said == ["no fill", "as it is"], f"the new rule's Fill and Text say {said}"


@pytest.mark.invariant("TS-3")
def test_is_one_of_picked_for_a_new_rule_shows_a_b_c_in_its_empty_value_box(win, qtbot, tmp_path):
    """outcome selected in the Columns list, Add rule…, and Is one of picked in When it is: the rule's Values box is
    empty and shows a, b, c."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        add_rule(win, "outcome", "Is one of")
        kind = config_of(tab)["rules"][0].get("kind")
        box = one(row(rule_box(win), "Values:"), QLineEdit)
        shown = (box.text(), box.placeholderText())
    finally:
        clean(win)

    assert kind == "is_one_of", f"picking Is one of wrote the kind {kind!r}"
    assert shown == ("", "a, b, c"), f"Is one of's empty box holds {shown[0]!r} and shows {shown[1]!r}"


@pytest.mark.invariant("TS-3")
def test_validate_refuses_a_condition_of_two_statements_saying_it_is_one_expression_with_no_semicolon_ending_it(env):
    """A condition written by hand that DuckDB reads as two statements: Validate's one error names rule 1 (sql) and
    its sql, and says "a condition is one expression, with no ; ending it"."""
    rule = {"columns": ["Stores"], "kind": "sql", "sql": TWO_STATEMENTS, "fill": "#abcdef"}
    errors = problems(env, {"rules": [rule]})

    start = f"{STYLIZE}: Rules: rule 1 (sql): sql: "
    assert len(errors) == 1 and errors[0].startswith(start), f"not one error starting {start!r}: {errors}"
    assert "a condition is one expression, with no ; ending it" in errors[0], errors[0]
