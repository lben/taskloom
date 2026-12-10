"""The Table Stylizer's words where mutation run 2 of stage 8a left them unguarded: the style bar's colour buttons
pointed at, Is one of's empty value box, and Validate's words for a condition of more than one statement
(docs/promises/table-stylizer.yaml: TS-3, TS-11).

Through the real editor window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block, run
once for the sample to click, or through a Check Table so the Stylizer knows its columns before any run: check,
outcome, rows, details) and Validate (flow.validate, as `taskloom validate` calls it).

What the tests take as given, the guide's words (docs/guide.md, "Table Stylizer"): pointing at Fill or Text colour
names its colour, or says `as the table` when the selection sets none, a colour button's tooltip reading "<its name>:
<that>" (the form's colour buttons, tests/test_table_stylizer_mut_d.py); Is one of's empty box shows `a, b, c`;
Validate refuses a condition DuckDB reads as more than one statement, saying `a condition is one expression, with no ;
ending it`, in an error of the contract's shape (stage-08-schema.md, section 3: `<block id>: <setting label>: <where>:
<why>`)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QLineEdit, QToolButton  # noqa: E402

from tests.table_stylizer_output import STYLIZE  # noqa: E402
from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_table_stylizer_clicks import in_bar, ran  # noqa: E402
from tests.test_table_stylizer_editor import (GREEN, RED, add_rule, config_of, flow, one, opened,  # noqa: E402
                                              row, rule_box)
from tests.test_table_stylizer_invalid import DATA, shows_the_form  # noqa: E402
from tests.test_table_stylizer_mut_d import DATA as TEAMS_RUNS, select  # noqa: E402
from tests.test_table_stylizer_safety import problems  # noqa: E402

TWO_STATEMENTS = "true) IS TRUE; SELECT 1 WHERE (true"  # (ends the rule's query and starts a second: two in all)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def colour_tips(win) -> list[str]:
    """What pointing at the style bar's Fill and Text colour shows."""
    return [in_bar(win, QToolButton, name).toolTip() for name in ("Fill", "Text colour")]


@pytest.mark.invariant("TS-11")
def test_pointing_at_the_bars_fill_and_text_colour_names_the_colour_or_says_as_the_table(win, qtbot, tmp_path):
    """team filled green with red text, runs with no look set, the flow run once. A click on a runs cell: pointing at
    the bar's Fill and Text colour says "as the table" for each. A click on a team cell: each names its colour."""
    ran(win, qtbot, tmp_path, TEAMS_RUNS, {"columns": {"team": {"fill": GREEN, "color": RED}}})
    try:
        select(win, "runs")
        unset = colour_tips(win)
        select(win, "team")
        named = colour_tips(win)
    finally:
        clean(win)

    assert unset == ["Fill: as the table", "Text colour: as the table"], f"with no colour set the bar says {unset}"
    assert named == [f"Fill: {GREEN}", f"Text colour: {RED}"], f"with {GREEN} on {RED} set the bar says {named}"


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
