"""The Table Stylizer where mutation run 2 of stage 8a found it unguarded outside the editor's own methods: Validate's
words for a placeholder, a condition of two statements, one DuckDB cannot read and a rule with no kind; a custom
format's rounding with no decimals; the form's colour buttons and Columns list for values Validate refuses or that
mean no colour; the open rule's Check Table line; the sample's note and a middle click on it
(docs/promises/table-stylizer.yaml: TS-2, TS-3, TS-5, TS-6, TS-11, TS-13).

Through Validate (flow.validate, as `taskloom validate` calls it), a flow run by the engine, and the real editor
window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block, through a Check Table when
the Stylizer must know its columns before any run: check, outcome, rows, details).

What the tests take as given: Validate's message shape is the contract's (stage-08-schema.md, section 3:
`<block id>: <setting label>: <where>: <why>`, `<where>` naming the rule by number and kind), and past it only the
contract's own words are checked ("DuckDB reads as more than one statement", "a condition is one expression"); the
form shows a value of another type as unset (the contract); rounding works on the number as written, as Excel does
(the guide); the email's page is white (TS-8: white in either theme), the colour under a cell with no fill; the Check
Table line is shown in a fixed-width font (the approved mockup), Courier New being the fixed-width one of the
contract's fonts on Windows and Mac (decision e); a click or a right-click on the sample selects (TS-11), a middle
click is neither."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QToolButton  # noqa: E402

from tests.table_stylizer_output import STYLIZE, python_table, stylizer, write_flow  # noqa: E402
from tests.test_paths_editor_editing import clean, select_only, settle  # noqa: E402
from tests.test_table_stylizer_clicks import on_text, ran, reach, selection_of  # noqa: E402
from tests.test_table_stylizer_editor import (BLACK, GREEN, cell_texts, columns_view, config_of, flow,  # noqa: E402
                                              headers, lines_shown, one, open_rule, opened, plain, row, run_now,
                                              sample, table_code, table_settings, visible, wait_for_grid)
from tests.test_table_stylizer_invalid import DATA, shows_the_form  # noqa: E402
from tests.test_table_stylizer_mut_d import MARK, other_colour, swatch  # noqa: E402
from tests.test_table_stylizer_numbers import formatted, home, shown  # noqa: E402
from tests.test_table_stylizer_safety import problems  # noqa: E402
from tests.test_table_stylizer_sample import HIGHEST, MARKED, OTHER_ROWS, marked, under_the_sample  # noqa: E402

__all__ = ["home"]  # (a fixture the tests below take)

RULE = {"columns": ["Stores"], "fill": "#abcdef"}  # (a rule on the Validate tests' table: Region, Stores)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


# --- Validate ---------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-6")
def test_validate_names_the_placeholder_it_refuses_in_only_the_first_n_rows(env):
    """TS-6 (Validate refuses a value off its list, naming the setting and the value as typed) and the contract (no
    setting takes {{name}} placeholders): first_rows "{{n}}", the flow parameter n set to 2: the error names "Only the
    first N rows" and holds "{{n}}" as typed."""
    errors = problems(env, {"first_rows": "{{n}}"}, params={"n": {"type": "int", "value": 2}})

    label = f"{STYLIZE}: Only the first N rows: "
    assert any(e.startswith(label) and "{{n}}" in e for e in errors), f"none is {label!r}... {{{{n}}}}: {errors}"


@pytest.mark.invariant("TS-3")
def test_validate_refuses_a_condition_of_two_statements_in_the_contracts_words(env):
    """The contract (section 2: a condition is one expression; Validate refuses a condition that DuckDB reads as more
    than one statement, naming the rule): a condition written by hand that ends the rule's query and starts a second
    one, two statements in all. Validate's one error names rule 1 (sql) and its sql, and says DuckDB reads it as more
    than one statement, a condition being one expression."""
    errors = problems(env, {"rules": [{**RULE, "kind": "sql", "sql": "true) IS TRUE; SELECT 1 WHERE (true"}]})

    start = f"{STYLIZE}: Rules: rule 1 (sql): sql: "
    named = [e for e in errors if e.startswith(start)]
    assert len(named) == 1 and len(errors) == 1, f"not one error starting {start!r}: {errors}"
    assert "DuckDB reads it as more than one statement" in named[0] and "a condition is one expression" in named[0], (
        named[0])


@pytest.mark.invariant("TS-3")
def test_validate_does_not_call_a_condition_duckdb_cannot_read_more_than_one_statement(env):
    """The contract refuses a condition DuckDB reads as more than one statement: one it cannot read at all ("Stores" >
    with nothing after it) is not that, and Validate says nothing of statements about it (the run says why)."""
    errors = problems(env, {"rules": [{**RULE, "kind": "sql", "sql": '"Stores" >'}]})

    assert not any("statement" in e for e in errors), errors


@pytest.mark.invariant("TS-3")
def test_validate_names_a_rule_with_no_kind_by_its_number_alone(env):
    """The contract's `<where>` names a rule by its number and kind: a rule with no kind has none to name, and the
    error says "rule 1", not a kind it does not have."""
    errors = problems(env, {"rules": [RULE]})

    assert any(e.startswith(f"{STYLIZE}: Rules: rule 1: ") for e in errors) and not any("None" in e for e in errors), (
        errors)


# --- a custom number format -------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-13")
def test_a_custom_format_with_no_decimals_rounds_half_away_from_zero_as_written(env, home):
    """The guide: rounding works on the number as written, as Excel does (half away from zero). 2.5 and -2.5 with the
    custom {:.0e} show 3e+00 and -3e+00, and with {:.0g} 3 and -3 (Python itself shows 2e+00 and 2)."""
    grid = formatted(env, home, {"e": [2.5, -2.5], "g": [2.5, -2.5]},
                     {"e": {"format": "custom", "custom": "{:.0e}"}, "g": {"format": "custom", "custom": "{:.0g}"}})

    assert shown(grid, ("e", "g")) == {"e": ["3e+00", "-3e+00"], "g": ["3", "-3"]}


# --- the form: values Validate refuses, and colours ------------------------------------------------------------------

def column_names(win) -> list[str]:
    """The Columns list's Column cells, top to bottom."""
    view = columns_view(win)
    at = headers(view).index("Column")
    return [cell_texts(view, r)[at] for r in range(view.model().rowCount())]


@pytest.mark.invariant("TS-6")
def test_the_form_shows_an_order_holding_a_number_as_unset_its_columns_in_the_tables_order(win, qtbot, tmp_path):
    """The form shows a value of another type as unset (the contract): an order of [5, "rows"] in the file, a number
    among the column names. The Columns list shows the table's columns in its own order, and no row for 5."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"order": [5, "rows"]}, after_checks=True), select=None)
    shows_the_form(win, qtbot, tab)
    listed = column_names(win)
    clean(win)

    assert listed == ["check", "outcome", "rows", "details"], f"the Columns list shows {listed}"


@pytest.mark.invariant("TS-2")
def test_the_form_shows_a_fill_of_none_or_blank_with_no_colour_and_a_colour_of_another_type_as_unset(win, qtbot,
                                                                                                    tmp_path):
    """The stripes' fill "none" (no fill: Validate takes it) and the header row's fill "" (Validate refuses it, the form
    shows it as written): both Fill buttons show a swatch of no colour, not black. The header row's text colour 5, of
    another type, shows as unset: its button's tip does not give 5 as its colour, and its swatch has no colour."""
    config = {"header": {"fill": "", "color": 5}, "stripes": {"fill": "none"}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True), select=None)
    shows_the_form(win, qtbot, tab)
    header, rows = table_settings(win, "Header row:"), table_settings(win, "Rows:")
    fill, text, stripes = one(header, QToolButton, "Fill"), one(header, QToolButton, "Text"), one(rows, QToolButton,
                                                                                                    "Fill")
    seen = {"header fill": swatch(fill), "stripes' fill": swatch(stripes), "text": swatch(text), "tip": text.toolTip()}
    clean(win)

    assert seen["header fill"] is None and seen["stripes' fill"] is None, f"a fill of no colour shows a colour: {seen}"
    assert seen["text"] is None and not re.search(r"\b5\b", seen["tip"]), f"the text colour 5 shows as set: {seen}"


@pytest.mark.invariant("TS-3")
def test_the_form_shows_a_rules_fill_button_with_its_word_and_opens_other_colour_at_white_when_unset(win, qtbot,
                                                                                                     tmp_path):
    """A rule with a text colour and no fill. Its Fill button shows its word beside its swatch, not the swatch alone;
    Other colour… in its list opens the colour dialog at white, the email page's colour under a cell with no fill
    (TS-8: white in either theme), and the colour picked there is the rule's fill."""
    rule = {"columns": ["rows"], "kind": "above", "a": 3, "color": BLACK}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}, after_checks=True), select=None)
    shows_the_form(win, qtbot, tab)
    fill = one(row(open_rule(win, 0), "Then:"), QToolButton, "Fill")
    beside = fill.toolButtonStyle()
    seen = other_colour(win, fill, MARK)
    written = config_of(tab)["rules"][0].get("fill")
    clean(win)

    assert beside != Qt.ToolButtonIconOnly, "the rule's Fill button shows its swatch alone, not the word Fill"
    assert (seen["start"], written) == ("#ffffff", MARK), (
        f"Other colour… opened at {seen['start']} (not white) and wrote {written!r} (not {MARK})")


# --- the open rule's editor -------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-3")
def test_the_rule_editor_shows_the_check_table_line_in_capitals_and_a_fixed_width_font(win, qtbot, tmp_path):
    """TS-3 (the Check Table line a rule writes shows under it): rows from 1 to 3, both included, shows the guide's
    line "rows" >= 1 AND "rows" <= 3 (its keyword in capitals), in a fixed-width font as the approved mockup shows it:
    Courier New (the contract's fixed-width font on Windows and Mac) or a font this platform draws fixed-width."""
    rule = {"columns": ["rows"], "kind": "between", "a": 1, "a_in": True, "b": 3, "b_in": True, "fill": GREEN}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}, after_checks=True), select=None)
    shows_the_form(win, qtbot, tab)
    box = open_rule(win, 0)
    line = '"rows" >= 1 AND "rows" <= 3'
    found = [t for t in box.findChildren(QLabel) if visible(t) and plain(t) == line]
    texts = lines_shown(box)
    font = found[0].font() if found else None
    fixed = bool(found) and QFontInfo(font).fixedPitch()
    clean(win)

    assert found, f"{line!r} is not shown in rule 1's editor: {texts}"
    assert font.family().lower() == "courier new" or fixed, f"the line shows in {font.family()!r}, not fixed-width"


# --- the sample -------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-5")
def test_a_subquery_rule_on_a_table_the_sample_shows_whole_gives_no_note(win, qtbot, tmp_path):
    """TS-5's one exception holds only when the sample leaves rows out: n holds 1 to 50, all of which the sample shows,
    and rule 1, written by hand, fills the cell of the largest n by a subquery. The sample fills row 50, as the email
    does, and under it there is no note that the email may mark other rows."""
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table("table = pl.DataFrame({'n': range(1, 51)})"),
              "stylize": stylizer({"rules": [{"columns": ["n"], "kind": "sql", "sql": HIGHEST, "fill": MARKED}]})}
    path = write_flow(tmp_path / "flow.yaml", blocks, ["manual.start -> data.after", "data.table -> stylize.table"])
    tab = opened(win, path, select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["n", *map(str, range(1, 51))], "the sample does not show n 1-50")
    in_sample, under = marked(win), under_the_sample(win)
    clean(win)

    assert (in_sample, OTHER_ROWS in under) == ([50], False), (
        f"of n 1 to 50, the sample fills {in_sample}, not [50]; under it: {under!r}")


@pytest.mark.invariant("TS-11")
def test_a_middle_click_on_a_cell_of_the_sample_selects_nothing(win, qtbot, tmp_path):
    """TS-11: a click on a cell of the sample selects its column (a right-click too, for its menu); a middle click on
    a cell, nothing being selected, leaves nothing selected: no style bar shows."""
    ran(win, qtbot, tmp_path, table_code({"team": ["Ingest", "Billing"], "runs": [1240, 860]}))
    before = selection_of(win)
    QTest.mouseClick(sample(win).viewport(), Qt.MiddleButton, Qt.NoModifier, reach(win, on_text("team", 1)))
    settle()
    after = selection_of(win)
    clean(win)

    assert (before, after) == (None, None), f"selected before the middle click: {before!r}; after it: {after!r}"
