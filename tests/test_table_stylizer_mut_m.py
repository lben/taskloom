"""The Table Stylizer's words and lines added to match the approved mockup, where mutation run 5 of stage 8a left them
unguarded: the line above the sample, after a run and before the first (docs/promises/table-stylizer.yaml: TS-4), the
open rule's help lines: the number-format line, the empty-cell line and the SQL rule's note (TS-3), and where the
selection's outline starts on a table of thick borders (TS-11).

Through the real editor window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block, run
once for the sample, or through a Check Table so the Stylizer knows its columns before any run: check, outcome, rows,
details).

What the tests take as given: the approved mockup's words (notes/stages/stage-08-mockup, stylizer_mockup.py, its
sample_note and the rule editor; pictures 1, 7, 7c and 9a), as tests/test_table_stylizer_mockup.py reads them, with
a run's time as that file's minutes() writes it. The mockup puts each help line in a row of its own with no label, so
it starts where the rule's fields start (the sentence after "Reads:", the Condition box), under them, not at the
editor's left edge; it shows the empty-cell line on every rule but "is empty", which styles the empty cells. A rule
naming no column (its columns written as 5 in the flow file, which the form reads as unset) opens in the form as any
setting Validate refuses does (tests/test_table_stylizer_invalid.py): it names no column, so it shows no empty-cell
line. The line above the sample counts its table's rows: 2 rows, not "2 row". The outline goes around the selection
at the table's own edges (pictures 2 and 4), measured on the pixels as tests/test_table_stylizer_mockup.py measures it,
against the table's black grid seen before anything is selected; TS-2 allows a border up to 8 px wide, and a column's
outline starts at the grid's outer edge, not inside the first cell, and its side between two columns runs on the
grid's line between them."""

import datetime as dt
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QLabel, QLineEdit  # noqa: E402
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_table_stylizer_clicks import THREE, click_sample, on_text, ran, selects  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, BLACK, GREEN, NO_RUN, NUMBER_2, QUICK, SUCCESS,  # noqa: E402
                                              body, flow, one, open_rule, opened, plain, row, rule_box, sample,
                                              table_code, visible, wait_for)
from tests.test_table_stylizer_invalid import DATA, shows_the_form  # noqa: E402
from tests.test_table_stylizer_mockup import NEAR, SQL_NOTE, grid_box, lines_above_sample, minutes  # noqa: E402
from tests.test_table_stylizer_mut_e import blue_box, outlined, shown  # noqa: E402
from tests.test_table_stylizer_sample import dark, runs  # noqa: E402

NUMBER_LINE = ("In Success %'s number format (Number, 2 decimals, rounded), and it tests the number as shown, so the "
               "colour matches it; on a Percent column of 0 to 1, 0.95 reads 95 %.")
EMPTY_LINE = "An empty Success % matches only “is empty”: this rule leaves it as it is."
AN_EMPTY = "An empty "
THICK = {"table": {"borders": "grid", "border": {"width": 8, "style": "solid", "color": BLACK}}}


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def labels(box) -> list[QLabel]:
    return [w for w in box.findChildren(QLabel) if visible(w)]


def lines(box) -> list[str]:
    return [plain(w) for w in labels(box)]


def line(box, text: str) -> QLabel:
    found = [w for w in labels(box) if plain(w) == text]
    assert len(found) == 1, f"the rule editor shows {len(found)} lines {text!r}: {lines(box)}"
    return found[0]


def x_of(box, widget) -> int:
    """Where `widget` starts, across the rule editor."""
    return widget.mapTo(box, QPoint(0, 0)).x()


def beside(box, label: QLabel) -> list[str]:
    """What the rule editor shows on a level with `label` (a row's label beside it, say)."""
    top = label.mapTo(box, QPoint(0, 0)).y()
    return [plain(w) for w in labels(box) if w is not label and top < w.mapTo(box, QPoint(0, w.height())).y()
            and w.mapTo(box, QPoint(0, 0)).y() < top + label.height()]


# --- TS-4: the line above the sample ----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-4")
def test_after_a_run_of_two_rows_the_line_above_the_sample_says_2_rows_and_when_the_run_gave_them(win, qtbot,
                                                                                                    tmp_path):
    """data gives 2 rows. Above the sample, picture 1's line: the table from data (2 rows), as its last run gave it
    (the day and minute it finished), laid out 900 px wide, and how to click."""
    before = dt.datetime.now()
    try:
        ran(win, qtbot, tmp_path, table_code({"team": ["Ingest", "Billing"], "runs": [3, 4]}))
        after = dt.datetime.now()
        expected = [f"Sample: the table from data (2 rows), as its last run gave it ({when}), laid out 900 px wide as "
                    f"in a reading pane: scroll sideways for the rest. Click a cell or a header to style its column "
                    f"(Ctrl or Shift for more); right-click for rules." for when in minutes(before, after)]
        wait_for(lambda: len(lines_above_sample(win, "Sample")) == 1 and lines_above_sample(win, "Sample")[0]
                 in expected, QUICK, lambda: f"above the sample: {lines_above_sample(win, '')}; expected "
                                             f"{expected[-1]!r}")
    finally:
        clean(win)


@pytest.mark.invariant("TS-4")
def test_before_the_first_run_the_line_above_the_sample_says_what_it_shows_or_only_sample(win, tmp_path):
    """No run yet. The block before knows its columns (a Check Table, checks): above the header row, "Sample: checks
    names its columns before it runs, so they are shown; its rows come with the first run. Click a header to style
    its column." It does not (a Python Code block): above "Run the flow once to see your data here", "Sample"."""
    try:
        opened(win, flow(tmp_path / "checks.yaml", DATA, after_checks=True))
        known = lines_above_sample(win, "Sample")
        opened(win, flow(tmp_path / "python.yaml", DATA))
        waiting = [w for w in body(win).findChildren(QLabel) if visible(w) and NO_RUN in plain(w)]
        assert len(waiting) == 1, f"Properties says {NO_RUN!r} {len(waiting)} times"
        unknown = lines_above_sample(win, "Sample", under=waiting[0])
    finally:
        clean(win)

    assert known == ["Sample: checks names its columns before it runs, so they are shown; its rows come with the first "
                     "run. Click a header to style its column."], f"above the header row: {known}"
    assert unknown == ["Sample"], f"above {NO_RUN!r}: {unknown}"


# --- TS-3: the open rule's help lines ---------------------------------------------------------------------------------

@pytest.mark.invariant("TS-3")
def test_a_number_rules_editor_shows_its_number_format_and_empty_cell_lines_under_its_fields_and_is_empty_none(
        win, qtbot, tmp_path):
    """Success % (success_pct, Number, 2 decimals) above 95, and Success % is empty, the flow run once. The first
    rule's editor: the number-format line and the empty-cell line, each as the mockup words it, starting where the
    sentence after "Reads:" starts, with nothing beside it. The is-empty rule's editor: no empty-cell line."""
    above = {"columns": ["success_pct"], "kind": "above", "a": 95, "fill": GREEN}
    empty = {"columns": ["success_pct"], "kind": "is_empty", "fill": AMBER}
    try:
        ran(win, qtbot, tmp_path, table_code(SUCCESS), {"columns": NUMBER_2, "rules": [above, empty]})
        box = open_rule(win, 0)
        field = x_of(box, one(row(box, "Reads:"), QLabel))
        shown = lines(box)
        assert NUMBER_LINE in shown and EMPTY_LINE in shown, f"the rule editor's lines: {shown}"
        placed = {text: (x_of(box, line(box, text)), beside(box, line(box, text))) for text in (NUMBER_LINE,
                                                                                               EMPTY_LINE)}
        box = open_rule(win, 1)
        is_empty = [text for text in lines(box) if text.startswith(AN_EMPTY)]
    finally:
        clean(win)

    assert placed == {NUMBER_LINE: (field, []), EMPTY_LINE: (field, [])}, \
        f"where each line starts and what is beside it: {placed}; the sentence after Reads: starts at {field}"
    assert is_empty == [], f"the is-empty rule's editor shows {is_empty}"


@pytest.mark.invariant("TS-3")
def test_a_sql_rules_note_reads_as_the_mockups_under_the_condition_box_with_nothing_beside_it(win, tmp_path):
    """A rule on rows written as a line of SQL, no run: its editor shows picture 7c's note, starting where the
    Condition box starts, with nothing beside it."""
    rule = {"columns": ["rows"], "kind": "sql", "sql": '"rows" > 1', "fill": GREEN}
    try:
        opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}, after_checks=True))
        box = open_rule(win, 0)
        shown = lines(box)
        assert SQL_NOTE in shown, f"the rule editor's lines: {shown}"
        note = line(box, SQL_NOTE)
        placed = (x_of(box, note), beside(box, note))
        condition = x_of(box, one(row(box, "Condition:"), QLineEdit))
    finally:
        clean(win)

    assert placed == (condition, []), \
        f"the note starts at {placed[0]} (the Condition box at {condition}), beside it: {placed[1]}"


@pytest.mark.invariant("TS-3")
def test_a_rule_naming_no_column_opens_and_shows_no_empty_cell_line(win, qtbot, tmp_path):
    """Rule 1 above 3 with its columns written as 5 (the form reads it as unset: the rule names no column). Opened,
    nothing raises, its editor shows, and it says nothing of an empty cell of any column."""
    rule = {"columns": 5, "kind": "above", "a": 3, "fill": GREEN}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {"rules": [rule]}, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        with qtbot.captureExceptions() as raised:
            try:
                open_rule(win, 0)
            finally:  # (what raised is the failure, rather than what the form then lacks)
                assert not raised, f"Properties raised opening the rule:\n{format_captured_exceptions(raised)}"
        said = [text for text in lines(rule_box(win)) if text.startswith(AN_EMPTY)]
    finally:
        clean(win)

    assert said == [], f"a rule naming no column says {said}"


# --- TS-11: the outline at the table's own edges ----------------------------------------------------------------------

def lines_down(win) -> list[tuple[float, float]]:
    """(left, right) of each of the table's black grid lines down the sample's view, left to right: its dark runs
    down 40 px or longer (longer than any letter's stroke), as grid_box finds them."""
    image, ratio = shown(win)
    xs = [x for x, along in enumerate(dark(image).T) if any(length >= 40 for _, length in runs(along))]
    found: list[list[int]] = []
    for x in xs:
        if found and x == found[-1][1] + 1:
            found[-1][1] = x
        else:
            found.append([x, x])
    return [(a / ratio, b / ratio) for a, b in found]


@pytest.mark.invariant("TS-11")
def test_on_an_8_px_grid_a_columns_outline_hugs_the_column_and_reaches_the_tables_own_edges(win, qtbot, tmp_path):
    """An 8 px black grid (the widest border), the flow run once: no blue before anything is selected; a click on
    team, the first column, outlines it from the grid's outer left and top edges, each within 3 px, to the grid's
    line between team and region (within 3 px of it), not inside team's text or region's cell; a click on status, the
    last column, outlines it to the grid's outer right and bottom edges, each within 3 px, as on the left and top:
    not inside the table's right and bottom borders."""
    try:
        ran(win, qtbot, tmp_path, table_code(THREE), THICK)
        view = sample(win)
        assert view.horizontalScrollBar().value() == 0 and view.verticalScrollBar().value() == 0, "the test's data"
        table, down = grid_box(win), lines_down(win)
        assert len(down) == 4, f"the test's data: three columns' grid lines, not {down}"
        assert blue_box(win) is None, "the sample shows blue before anything is selected"
        click_sample(win, on_text("team", 1))
        selects(win, ["team"], "a click on team")
        box = outlined(win, "team selected")
        click_sample(win, on_text("status", 1))
        selects(win, ["status"], "a click on status")
        wait_for(lambda: blue_box(win) is not None and blue_box(win)[0] >= down[2][0] - NEAR, QUICK,
                 lambda: f"status selected: the outline is {blue_box(win)}, not around status")
        last = blue_box(win)
    finally:
        clean(win)

    assert abs(box[0] - table[0]) <= NEAR and abs(box[1] - table[1]) <= NEAR, \
        f"team's outline starts at ({box[0]}, {box[1]}); the table at ({table[0]}, {table[1]})"
    assert down[1][0] - NEAR <= box[2] <= down[1][1] + NEAR, \
        f"team's outline's right side is at {box[2]}; the grid's line between team and region spans {down[1]}"
    assert abs(last[2] - table[2]) <= NEAR and abs(last[3] - table[3]) <= NEAR, \
        f"status's outline ends at ({last[2]}, {last[3]}); the table at ({table[2]}, {table[3]})"
