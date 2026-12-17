"""The Table Stylizer's totals rows (stage 8b, TS-15), and every case of row 3 of "Combinations and edge values,
0.47.0": every metric at least once on numbers, dates and text; two totals rows with different metrics per column; a
typed label; computed from the values as shown (2 decimals rounded and cut: the total differs from the stored sum and
equals the sum of what is shown); exact decimals; a column of empties; Percentile 0, 50, 90 and 100 against Excel's
PERCENTILE.INC; Standard deviation and Variance of one value (empty); Most common with a tie (the first in the table);
with only the first N rows on (every row counted, the note says so); in each number format (counts as whole numbers);
the totals rows' own look; rules not styling them; no rows (Sum and the counts 0, the others empty); a hidden column
has no totals cell; 10,000 rows (time measured). The expected values are worked out by hand from the promise: on the
numbers the cells show, in exact decimals; standard deviation and variance of a sample (n - 1), as Excel's STDEV.S and
VAR.S; Percentile as PERCENTILE.INC (between the two nearest values); a total shown in the column's format, rounded as
the column rounds (half away from zero, as TS-13).

Through the real entry points: flow files run by the engine's public run, the Html checked with
tests/table_stylizer_output.py against the fixed list and against the email Send Email sent; `taskloom validate`; the
editor window (Properties' form, clicks on the sample, the style bar), its sample compared with the email.

What the implementer must give (the words are the approved mockup's, notes/stages/stage-08-mockup, picture 15):
- The flow file: `totals_rows`, a list of totals rows, each a map {a column's name in the data: its cell}; a cell is
  `{metric: <id>}`, `{metric: percentile, p: <a number from 0 to 100>}` or `{text: <a typed text>}`; a column left out
  shows nothing. Metric ids: sum, average, median, minimum, maximum, range, count ("Count of values" for numbers,
  "Count" for dates and text), count_distinct, count_empty, most_common, standard_deviation, variance, percentile,
  earliest, latest. `totals`: the totals rows' look (the look keys of the header row and the body) and `line_above`
  (yes or no; yes when left out).
- The Html: each totals row a <tr> of <td> cells under the body rows (under the "no rows" line when there are none),
  one cell per column shown; bold, and a line above them: the first totals row's top border, wider than a line of the
  table's grid. With rows cut the note reads "Showing N of M rows; totals cover all M.".
- Validate's message for a totals cell names "Totals rows", the column and the value it refuses.
- Properties: a group "Totals rows" with the buttons "Add a totals row" (a row with Total in the first column shown)
  and "Remove the last" (not to be clicked with no totals rows), and the tick "Line above them"; per totals cell an
  editable QComboBox whose accessible name is "Totals row <k>, <header text>" (or whose tooltip starts with that and a
  colon), listing "–" (nothing), then the metrics of the column's kind in the promise's order ("Percentile…" for
  Percentile); a typed "Percentile 50" then Enter is Percentile 50, any other typed text then Enter is that text.
- The style bar: a click on a totals cell in the sample selects the scope "The totals rows" (an item of the Scope box,
  not to be chosen while there are no totals rows); the bar then shows the label "Totals row <k>, <header text>:" and
  that cell's list (named as in the form), and for Percentile one spin box for its number. More…'s title for the scope
  is "More for the totals rows"."""

import datetime as dt
import os
import re
from decimal import Decimal

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextDocument  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QCheckBox, QComboBox, QLabel  # noqa: E402

from tests.table_stylizer_output import (MAIL, STYLIZE, assert_on_the_fixed_list, html_of, python_table,  # noqa: E402
                                         read, run_here, styled, stylizer, stylizer_flow, write_flow)
from tests.test_paths_editor_editing import clean, select_only, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (bar, bar_colour, bar_press, click_sample, in_bar,  # noqa: E402
                                              more_title, on_text, ran, scope_box, selection_of, selects, set_scope)
from tests.test_table_stylizer_editor import (AMBER, BLACK, FIRST, GREEN, PERCENT, QUICK, RED, button,  # noqa: E402
                                              choose, click, config_of, data_table, enter, fill_of, grid, group, one,
                                              opened, plain, run_now, table_code, untick_show, visible, wait_for,
                                              wait_for_grid)
from tests.test_table_stylizer_rules import refusals  # noqa: E402
from tests.test_table_stylizer_sample import SIXTY, difference, show  # noqa: E402

NBSP = " "
NOTHING = "–"  # a totals cell's "nothing", first in its list (the mockup's)
TOTALS = "Totals rows"
TOTALS_SCOPE = "The totals rows"
TWO = {"format": "number", "decimals": 2}
TWO_CUT = {"format": "number", "decimals": 2, "rounding": "cut"}
WHOLE = {"format": "number", "decimals": 0}
DAY = {"format": "date", "date": "8 Dec 2026"}
USD = {"format": "currency", "decimals": 2, "symbol": "$", "symbol_at": "before"}
SHARE = {"format": "percent", "decimals": 1}
NUMBER_ITEMS = [NOTHING, "Sum", "Average", "Median", "Minimum", "Maximum", "Range", "Count of values",
                "Count distinct", "Count empty", "Most common", "Standard deviation", "Variance", "Percentile"]
DATE_ITEMS = [NOTHING, "Earliest", "Latest", "Count", "Count distinct", "Count empty", "Most common"]
TEXT_ITEMS = [NOTHING, "Count", "Count distinct", "Count empty", "Most common"]


def m(metric: str, p=None) -> dict:
    """A totals cell holding a metric (Percentile with its number p)."""
    return {"metric": metric} if p is None else {"metric": metric, "p": p}


def text(words: str) -> dict:
    return {"text": words}


def formats(**columns) -> dict:
    """The `columns` setting giving each named column these number settings."""
    return {name: {"number": number} for name, number in columns.items()}


def as_read(texts: list) -> list:
    """Cells' texts with U+00A0 read as a space (the percent's space may be either)."""
    return [[t.replace(NBSP, " ") for t in row] for row in texts]


def totals_of(s, n: int) -> list[list[str]]:
    """The texts of the table's last n rows: its totals rows."""
    return as_read(s.texts()[-n:])


def pct(number: str) -> str:
    return PERCENT.format(number).replace(NBSP, " ")


# --- every metric, from the values as shown ---------------------------------------------------------------------------

NUMBERS_CODE = ("table = pl.DataFrame({'what': list('abcdef'), 'amount': [1.005, 2.5, 4.0, 2.504, 10.125, None], "
                "'none': pl.Series([None] * 6, dtype=pl.Float64), 'one': [None, 4.0, None, None, None, None]})\n")
# amount shows 1.01, 2.50, 4.00, 2.50, 10.13 and an empty cell (1.005 and 10.125 rounded as written, 2.504 shows 2.50);
# none is a column of empties; one holds one value. Each row: (the cell, the label typed beside it, amount, none, one).
EVERY_NUMBER = [
    (m("sum"), "Sum", "20.14", "0.00", "4.00"),  # (the stored values' sum is 20.134: 20.13)
    (m("average"), "Average", "4.03", "", "4.00"),  # 20.14 / 5 = 4.028
    (m("median"), "Median", "2.50", "", "4.00"),
    (m("minimum"), "Minimum", "1.01", "", "4.00"),
    (m("maximum"), "Maximum", "10.13", "", "4.00"),
    (m("range"), "Range", "9.12", "", "0.00"),
    (m("count"), "Count of values", "5", "0", "1"),
    (m("count_distinct"), "Count distinct", "4", "0", "1"),  # (2.5 and 2.504 both show 2.50)
    (m("count_empty"), "Count empty", "1", "6", "5"),
    (m("most_common"), "Most common", "2.50", "", "4.00"),  # (2.50 shown twice)
    (m("standard_deviation"), "Standard deviation", "3.57", "", ""),  # sqrt(51.01308 / 4) = 3.5712
    (m("variance"), "Variance", "12.75", "", ""),  # 51.01308 / 4 = 12.75327 (of a sample, as Excel's VAR.S)
    (m("percentile", 90), "Percentile 90", "7.68", "", "4.00"),  # 4.00 + 0.6 x (10.13 - 4.00) = 7.678
]


@pytest.mark.invariant("TS-15")
def test_every_number_metric_is_worked_out_from_the_values_shown_on_a_column_of_empties_and_of_one_value(env, smtp):
    """Thirteen totals rows, one per metric for numbers, each labelled by a typed text in the first column, on three
    columns of 2 decimals: amount (values that round, two that show the same 2.50, an empty cell), a column of empties
    and a column of one value. Each total is worked out from the numbers the cells show, empty cells skipped; counts are
    whole numbers, the rest in the column's format; standard deviation and variance are of a sample (one value: empty);
    on no values Sum and the counts are 0 and the rest empty. The body rows are as without totals."""
    config = {"columns": formats(amount=TWO, none=TWO, one=TWO),
              "totals_rows": [{"what": text(label), "amount": cell, "none": cell, "one": cell}
                              for cell, label, *_ in EVERY_NUMBER]}

    s = styled(env, smtp, NUMBERS_CODE, config)

    assert s.texts()[:6] == [["a", "1.01", "", ""], ["b", "2.50", "", "4.00"], ["c", "4.00", "", ""],
                             ["d", "2.50", "", ""], ["e", "10.13", "", ""], ["f", "", "", ""]]
    assert len(s.rows) == 6 + len(EVERY_NUMBER), s.texts()
    assert totals_of(s, len(EVERY_NUMBER)) == [[label, *values] for _, label, *values in EVERY_NUMBER]


@pytest.mark.invariant("TS-15")
def test_percentile_0_50_90_and_100_are_excels_percentile_inc_of_the_values_shown(env, smtp):
    """Combinations row 3 (Percentile 0, 50, 90, 100 against Excel's PERCENTILE.INC): the values 10.00, 1.50, an empty
    cell, 7.00 and 3.25, sorted 1.50, 3.25, 7.00, 10.00. PERCENTILE.INC takes the value at place p x (n - 1), between
    the two nearest: 0 gives 1.50; 50 gives 3.25 + 0.5 x 3.75 = 5.125, shown 5.13 (rounded half away from zero, as the
    column rounds); 90 gives 7.00 + 0.7 x 3.00 = 9.10; 100 gives 10.00."""
    code = "table = pl.DataFrame({'what': list('abcde'), 'x': [10.0, 1.5, None, 7.0, 3.25]})\n"
    rows = [(0, "1.50"), (50, "5.13"), (90, "9.10"), (100, "10.00")]
    config = {"columns": formats(x=TWO),
              "totals_rows": [{"what": text(f"Percentile {p}"), "x": m("percentile", p)} for p, _ in rows]}

    s = styled(env, smtp, code, config)

    assert totals_of(s, 4) == [[f"Percentile {p}", shown] for p, shown in rows]


@pytest.mark.invariant("TS-15")
def test_every_date_metric_shows_in_the_columns_date_format_and_a_tied_most_common_is_the_first_in_the_table(
        env, smtp):
    """Metrics for dates (Earliest, Latest, Count, Count distinct, Count empty, Most common) on 8 Dec 2026, 30 Nov 2026,
    an empty cell, 8 Dec 2026, 2 Jan 2027 and 30 Nov 2026: Earliest and Latest in the column's date format, counts as
    whole numbers; 8 Dec 2026 and 30 Nov 2026 are both there twice, and Most common is the first of them in the table
    (as Excel's MODE)."""
    code = ("import datetime\nd = datetime.date\n"
            "table = pl.DataFrame({'day': [d(2026, 12, 8), d(2026, 11, 30), None, d(2026, 12, 8), d(2027, 1, 2), "
            "d(2026, 11, 30)]})\n")
    rows = [("earliest", "30 Nov 2026"), ("latest", "2 Jan 2027"), ("count", "5"), ("count_distinct", "3"),
            ("count_empty", "1"), ("most_common", "8 Dec 2026")]
    config = {"columns": formats(day=DAY), "totals_rows": [{"day": m(metric)} for metric, _ in rows]}

    s = styled(env, smtp, code, config)

    assert totals_of(s, len(rows)) == [[shown] for _, shown in rows]


@pytest.mark.invariant("TS-15")
def test_text_metrics_count_skip_empty_and_blank_cells_and_a_tied_most_common_is_the_first_in_the_table(env, smtp):
    """Metrics for text (Count, Count distinct, Count empty, Most common) on b, a, "", a, an empty cell, b, "   " and
    c: the empty cell and the texts of no or only spaces are empty (3, as the rules' "is empty" counts them); b and a
    are both there twice, and Most common is b, the first in the table. Beside it a whole-number column with 3, 1 and
    5 each twice: Most common is 3, the first in the table."""
    code = ("table = pl.DataFrame({'status': ['b', 'a', '', 'a', None, 'b', '   ', 'c'], "
            "'score': [3, 1, None, 1, 3, 5, 5, 7]})\n")
    rows = [("count", "5", "7"), ("count_distinct", "3", "4"), ("count_empty", "3", "1"), ("most_common", "b", "3")]
    config = {"columns": formats(score=WHOLE),
              "totals_rows": [{"status": m(metric), "score": m(metric)} for metric, *_ in rows]}

    s = styled(env, smtp, code, config)

    assert totals_of(s, len(rows)) == [[status, score] for _, status, score in rows]


# --- two totals rows, in each number format ---------------------------------------------------------------------------

FORMATS_CODE = ("import datetime\nd = datetime.date\n"
                "table = pl.DataFrame({'team': ['Ingest', 'Billing', 'Search', 'Mobile'], "
                "'runs': [1240, 860, None, 2315], 'cost': [1234.5, 99.999, 0.5, None], "
                "'share': [0.955, 0.5, 0.25, 0.8], "
                "'day': [d(2026, 12, 8), d(2026, 11, 30), None, d(2027, 1, 2)]})\n")


@pytest.mark.invariant("TS-15")
def test_two_totals_rows_pick_their_own_metric_per_column_in_each_columns_format(env, smtp):
    """Two totals rows with different metrics per column: row 1 a typed "Total", Sum of runs (whole numbers), Sum of
    cost (currency: $1,234.50 + $100.00 + $0.50), Average of share (percent: 95.5, 50.0, 25.0 and 80.0 % give 62.625,
    shown 62.6 %), Latest day; row 2 nothing in team, Average of runs (4,415 / 3, shown 1,472), Count of cost and Count
    distinct of share (whole numbers, not currency or percent), Earliest day. Empty cells are skipped."""
    config = {"columns": formats(runs=WHOLE, cost=USD, share=SHARE, day=DAY),
              "totals_rows": [
                  {"team": text("Total"), "runs": m("sum"), "cost": m("sum"), "share": m("average"),
                   "day": m("latest")},
                  {"runs": m("average"), "cost": m("count"), "share": m("count_distinct"), "day": m("earliest")}]}

    s = styled(env, smtp, FORMATS_CODE, config)

    assert as_read(s.texts()[:4]) == [["Ingest", "1,240", "$1,234.50", pct("95.5"), "8 Dec 2026"],
                                      ["Billing", "860", "$100.00", pct("50.0"), "30 Nov 2026"],
                                      ["Search", "", "$0.50", pct("25.0"), ""],
                                      ["Mobile", "2,315", "", pct("80.0"), "2 Jan 2027"]]
    assert totals_of(s, 2) == [["Total", "4,415", "$1,335.00", pct("62.6"), "2 Jan 2027"],
                               ["", "1,472", "3", "4", "30 Nov 2026"]]


# --- the values as shown, in exact decimals ---------------------------------------------------------------------------

@pytest.mark.invariant("TS-15")
def test_a_sum_is_the_sum_of_what_the_cells_show_in_exact_decimals_not_of_the_stored_values(env, smtp):
    """Combinations row 3 (computed from the shown values; exact decimals): at 2 decimals, 1.005, 2.005 and 3.005
    rounded show 1.01, 2.01 and 3.01, Sum 6.03 (the stored sum, 6.015, would show 6.02); 1.239, 2.239 and 3.239 cut show
    1.23, 2.23 and 3.23, Sum 6.69 (stored: 6.71); 0.70, 0.10 and 0.10 cut, Sum 0.90 (a float sum, 0.8999999999999999,
    cut shows 0.89); 0.1 and 0.2 with no format set, Sum 0.30, never 0.30000000000000004. Each Sum is what a reader
    adds up from the cells above it."""
    code = ("table = pl.DataFrame({'rounded': [1.005, 2.005, 3.005], 'cut': [1.239, 2.239, 3.239], "
            "'tenths': [0.7, 0.1, 0.1], 'plain': [0.1, 0.2, None]})\n")
    config = {"columns": formats(rounded=TWO, cut=TWO_CUT, tenths=TWO_CUT),
              "totals_rows": [{name: m("sum") for name in ("rounded", "cut", "tenths", "plain")}]}

    s = styled(env, smtp, code, config)

    body = s.texts()[:3]
    assert [row[:3] for row in body] == [["1.01", "1.23", "0.70"], ["2.01", "2.23", "0.10"], ["3.01", "3.23", "0.10"]]
    assert totals_of(s, 1) == [["6.03", "6.69", "0.90", "0.30"]]
    added = [f"{sum(Decimal(row[c]) for row in body if row[c]):.2f}" for c in range(4)]
    assert totals_of(s, 1) == [added], f"a reader adds up {added} from the cells shown"
    assert "0.30000000000000004" not in s.html and "0.8999999999999999" not in s.html


# --- no rows; only the first N rows; a hidden column ------------------------------------------------------------------

@pytest.mark.invariant("TS-15")
def test_with_no_rows_sum_and_the_counts_are_0_and_the_other_metrics_empty(env, smtp):
    """Combinations row 3 (no rows: Sum and Counts 0, the others empty): an empty table of a text, a number (2
    decimals) and a date column; under its "no rows" line, totals rows: a typed Total, Sum 0.00 (in the column's
    format), Count, Count distinct and Count empty 0 (whole numbers), and Average, Earliest, Most common, Latest,
    Percentile 50 and Standard deviation empty."""
    code = "table = pl.DataFrame(schema={'label': pl.Utf8, 'n': pl.Float64, 'day': pl.Date})\n"
    totals = [({"label": text("Total"), "n": m("sum"), "day": m("count")}, ["Total", "0.00", "0"]),
              ({"n": m("count"), "day": m("count_empty")}, ["", "0", "0"]),
              ({"n": m("count_distinct"), "day": m("earliest")}, ["", "0", ""]),
              ({"n": m("average"), "day": m("most_common")}, ["", "", ""]),
              ({"n": m("count_empty"), "day": m("latest")}, ["", "0", ""]),
              ({"n": m("percentile", 50), "day": m("count_distinct")}, ["", "", "0"]),
              ({"n": m("standard_deviation")}, ["", "", ""])]
    config = {"columns": formats(n=TWO, day=DAY), "totals_rows": [cells for cells, _ in totals]}

    s = styled(env, smtp, code, config)

    assert len(s.rows) == 1 + len(totals) and len(s.rows[0]) == 1, s.texts()  # (the "no rows" line, then the totals)
    assert totals_of(s, len(totals)) == [shown for _, shown in totals]


@pytest.mark.invariant("TS-15")
def test_with_only_the_first_rows_shown_the_totals_cover_every_row_and_the_note_says_so(env, smtp):
    """Only the first 2 of 5 rows shown: Sum (150) and Count (5) are of all 5 rows, and the note under the table reads
    "Showing 2 of 5 rows; totals cover all 5."."""
    code = table_code({"team": ["t1", "t2", "t3", "t4", "t5"], "n": [10, 20, 30, 40, 50]})
    config = {"first_rows": 2, "columns": formats(n=WHOLE),
              "totals_rows": [{"team": text("Total"), "n": m("sum")}, {"n": m("count")}]}

    s = styled(env, smtp, code, config)

    assert s.texts() == [["t1", "10"], ["t2", "20"], ["Total", "150"], ["", "5"]]
    assert s.note == "Showing 2 of 5 rows; totals cover all 5.", s.note


@pytest.mark.invariant("TS-15")
def test_a_hidden_column_has_no_totals_cell(env, smtp):
    """A totals row with a Sum set on a column whose Show is off: the totals row has a cell only for each column shown,
    and the hidden column's sum shows nowhere."""
    code = table_code({"team": ["a", "b", "c"], "n": [10, 20, 30], "secret": [7001, 7002, 7003]})
    config = {"columns": {"n": {"number": WHOLE}, "secret": {"show": False}},
              "totals_rows": [{"team": text("Total"), "n": m("sum"), "secret": m("sum")}]}

    s = styled(env, smtp, code, config)

    assert s.names == ["team", "n"]
    assert totals_of(s, 1) == [["Total", "60"]]
    assert "21006" not in s.html and "21,006" not in s.html


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-10")
def test_a_totals_cell_on_a_column_the_table_lacks_fails_the_run_naming_it(env, smtp):
    """TS-10 (a setting naming a column the table does not have fails the run naming it) for a totals cell: Sum on
    ghost, which the table does not have."""
    code = table_code({"team": ["a", "b"], "n": [1, 2]})
    path = stylizer_flow(env, code, {"totals_rows": [{"team": text("Total"), "ghost": m("sum")}]})

    result, failed = run_here(env, path)

    assert result.status != "success" and STYLIZE in failed, failed
    assert "ghost" in failed[STYLIZE] and "not in this table" in failed[STYLIZE], failed[STYLIZE]


# --- their look; rules do not style them ------------------------------------------------------------------------------

def top_border(cell) -> tuple[int, str]:
    """(width, style) of a cell's top border as written; (0, "none") when it has none."""
    found = re.fullmatch(r"(\d)px (solid|dashed|dotted|double) #[0-9a-f]{6}", cell.style.get("border-top", "none"))
    return (int(found.group(1)), found.group(2)) if found else (0, "none")


LOOK_CODE = table_code({"team": ["a", "b", "c"], "n": [5, 50, 500]})
LOOK_TOTALS = [{"team": text("Total"), "n": m("sum")}, {"n": m("count")}]


@pytest.mark.invariant("TS-15")
def test_totals_rows_are_bold_with_a_line_above_and_leave_the_header_and_body_as_they_were(env, smtp):
    """Taskloom's look (a grid of lines) with two totals rows: their cells are bold, the body's are not; the first
    totals row's top border is a line wider than the grid's line above a body row, the second's as a body row's; the
    header and the body rows are just as with no totals rows."""
    base = {"columns": formats(n=WHOLE)}
    without = styled(env, smtp, LOOK_CODE, base)

    s = styled(env, smtp, LOOK_CODE, {**base, "totals_rows": LOOK_TOTALS})

    assert s.header == without.header and s.rows[:3] == without.rows, "totals rows changed the header or the body"
    assert totals_of(s, 2) == [["Total", "555"], ["", "3"]]
    first, second = s.rows[3], s.rows[4]
    assert all(c.style.get("font-weight") == "bold" for c in first + second), [c.raw for c in first + second]
    assert all(c.style.get("font-weight", "normal") == "normal" for row in s.rows[:3] for c in row)
    grid_line = top_border(s.rows[1][0])
    assert grid_line[0] >= 1, f"Taskloom's look draws no line between body rows: {s.rows[1][0].raw}"
    assert all(top_border(c)[0] > grid_line[0] for c in first), (
        f"no line above the totals, wider than the grid's {grid_line}: {[c.raw for c in first]}")
    assert all(top_border(c) == grid_line for c in second), [c.raw for c in second]


@pytest.mark.invariant("TS-15")
def test_with_no_borders_the_line_above_the_totals_is_still_drawn_and_line_above_off_takes_it_away(env, smtp):
    """Borders "none": the body rows have no top border, the first totals row has a line above it (the second none);
    with the totals rows' line_above off, none of them has one."""
    config = {"table": {"borders": "none"}, "columns": formats(n=WHOLE), "totals_rows": LOOK_TOTALS}

    s = styled(env, smtp, LOOK_CODE, config)
    off = styled(env, smtp, LOOK_CODE, {**config, "totals": {"line_above": False}})

    assert all(top_border(c) == (0, "none") for row in s.rows[:3] for c in row)
    assert all(top_border(c)[0] >= 1 for c in s.rows[3]), [c.raw for c in s.rows[3]]
    assert all(top_border(c) == (0, "none") for c in s.rows[4]), [c.raw for c in s.rows[4]]
    assert all(top_border(c) == (0, "none") for row in off.rows for c in row), [c.raw for c in off.rows[3]]


@pytest.mark.invariant("TS-15")
def test_the_totals_rows_own_look_styles_them_and_nothing_else(env, smtp):
    """The totals rows' own look set in the flow file (fill amber, text black, not bold): every totals cell has it; no
    header or body cell is amber."""
    config = {"columns": formats(n=WHOLE), "totals_rows": LOOK_TOTALS,
              "totals": {"fill": AMBER, "color": BLACK, "bold": False}}

    s = styled(env, smtp, LOOK_CODE, config)

    for c in s.rows[3] + s.rows[4]:
        assert (c.style.get("background-color"), c.style.get("color"), c.style.get("font-weight", "normal")) == (
            AMBER, BLACK, "normal"), c.raw
    assert all(c.style.get("background-color") != AMBER for c in s.header + [c for r in s.rows[:3] for c in r])


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-3")
def test_rules_do_not_style_the_totals_rows(env, smtp):
    """A rule filling n green above 0 and a whole-row rule filling red and italic where n is above 100 style the body
    rows; the totals row (Sum 555, above both) is neither filled nor italic."""
    config = {"columns": formats(n=WHOLE), "totals_rows": [{"team": text("Total"), "n": m("sum")}],
              "rules": [{"columns": ["n"], "kind": "above", "a": 0, "fill": GREEN},
                        {"columns": ["n"], "row": True, "kind": "above", "a": 100, "fill": RED, "italic": True}]}

    s = styled(env, smtp, LOOK_CODE, config)

    assert [s.rows[r][1].style.get("background-color") for r in range(3)] == [GREEN, GREEN, RED]
    assert s.rows[2][0].style.get("background-color") == RED
    assert totals_of(s, 1) == [["Total", "555"]]
    for c in s.rows[3]:
        assert c.style.get("background-color") not in (GREEN, RED) and c.style.get("font-style") != "italic", c.raw


# --- settings typed by hand that Validate refuses ---------------------------------------------------------------------

REFUSED = {  # case: (the cell typed by hand, a pattern of the value the message names)
    "an unknown metric": (m("total"), r"\btotal\b"),
    "a percentile above 100": (m("percentile", 101), r"\b101\b"),
    "a percentile below 0": (m("percentile", -1), r"-1\b"),
    "a percentile that is not a number": (m("percentile", "ninety"), r"\bninety\b"),
}


@pytest.mark.invariant("TS-15")
@pytest.mark.parametrize("case", list(REFUSED))
def test_validate_refuses_a_totals_cell_typed_by_hand_naming_totals_rows_the_column_and_the_value(env, case):
    cell, named = REFUSED[case]
    lines = refusals(env, {"data": python_table(table_code({"runs": [1, 2]})),
                           STYLIZE: stylizer({"totals_rows": [{"runs": cell}]})}, ["data.table -> stylize.table"])

    assert any(STYLIZE in line and TOTALS in line and "runs" in line and re.search(named, line.replace(TOTALS, ""))
               for line in lines), lines


@pytest.mark.invariant("TS-15")
def test_validate_takes_every_metric_percentile_0_to_100_a_typed_text_and_the_totals_look(env):
    """The settings as the flow file writes them: every metric id, Percentile 0, 12.5 and 100, a typed text, a column
    left out, and the totals rows' look with line_above off: `taskloom validate` accepts the flow."""
    metrics = ["sum", "average", "median", "minimum", "maximum", "range", "count", "count_distinct", "count_empty",
               "most_common", "standard_deviation", "variance", "earliest", "latest"]
    rows = [{"label": text("Total"), "n": m(metric)} for metric in metrics]
    rows += [{"n": m("percentile", p)} for p in (0, 12.5, 100)]
    path = write_flow(env.root / "flow.yaml", {
        "data": python_table(table_code({"label": ["a"], "n": [1.5]})),
        STYLIZE: stylizer({"totals_rows": rows, "totals": {"fill": AMBER, "bold": False, "line_above": False}})},
        ["data.table -> stylize.table"])

    checked = env.taskloom("validate", path)

    assert checked.returncode == 0, checked.stdout + checked.stderr


# --- 10,000 rows ------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-15")
def test_totals_of_ten_thousand_rows_are_right_and_written_in_bounded_time(env, smtp, record_property):
    """Combinations row 3 (10,000 rows, time measured): n is 0, 0.5, ... 4,999.5 at 1 decimal, team t0 to t6 in turn.
    Sum 24,997,500.0; Median 2,499.75, shown 2,499.8; Percentile 90 4,499.55, shown 4,499.6; Standard deviation
    1,443.4478, shown 1,443.4; Variance 2,083,541.67, shown 2,083,541.7; 7 distinct teams; t0 to t3 are there 1,429
    times each and t0 is the first. The Stylizer's own run takes under 10 s (as TS-7's 10,000 rows; the time is kept in
    the test's report)."""
    code = ("table = pl.DataFrame({'team': [f't{i % 7}' for i in range(10000)], "
            "'n': [i * 0.5 for i in range(10000)]})\n")
    config = {"columns": formats(n={"format": "number", "decimals": 1}),
              "totals_rows": [{"team": text("Total"), "n": m("sum")},
                              {"team": m("count_distinct"), "n": m("median")},
                              {"team": m("most_common"), "n": m("percentile", 90)},
                              {"team": m("count_empty"), "n": m("standard_deviation")},
                              {"n": m("variance")}]}
    sent = len(smtp.messages)

    result, failed = run_here(env, stylizer_flow(env, code, config))

    assert result.status == "success" and failed == {}, failed
    [(started, finished)] = env.query("SELECT started, finished FROM blocks WHERE run_id=? AND block=?",
                                      result.run_id, STYLIZE)
    seconds = (dt.datetime.fromisoformat(finished) - dt.datetime.fromisoformat(started)).total_seconds()
    record_property("stylizer_seconds", seconds)
    html = result.outputs[STYLIZE, "html"].html
    assert_on_the_fixed_list(html)
    s = read(html)
    assert len(s.rows) == 10_000 + 5
    assert totals_of(s, 5) == [["Total", "24,997,500.0"], ["7", "2,499.8"], ["t0", "4,499.6"], ["0", "1,443.4"],
                               ["", "2,083,541.7"]]
    assert seconds < 10, f"the Stylizer took {seconds:.1f} s for 10,000 rows with totals"
    assert totals_of(read(html_of(smtp.messages[sent])), 5) == totals_of(s, 5)


# --- the editor: the form, clicks on the sample, the style bar -------------------------------------------------------

EDITOR_CODE = "import datetime\n" + table_code({
    "team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315],
    "day": [dt.date(2026, 12, 8), dt.date(2027, 1, 2), dt.date(2026, 11, 30)]})
EDITOR_CONFIG = {"columns": formats(runs=WHOLE, day=DAY)}


def cell_list(root, k: int, header: str) -> QComboBox:
    """The list of totals row k's cell under the column whose header shows `header` (k from 1), in `root`."""
    name = f"Totals row {k}, {header}"
    found = list(dict.fromkeys(w for w in root.findChildren(QComboBox) if visible(w) and (
        w.accessibleName() == name or w.toolTip().startswith(name + ":"))))
    assert len(found) == 1, (f"{len(found)} lists {name!r} here (a QComboBox so named, or its tooltip starting "
                             f"{name + ':'!r})")
    return found[0]


def in_form(win, k: int, header: str) -> QComboBox:
    return cell_list(group(win, TOTALS), k, header)


def offered(combo: QComboBox) -> list[str]:
    return [combo.itemText(i).removesuffix("…") for i in range(combo.count())]


def type_in(combo: QComboBox, words: str):
    """Type `words` into the list's text box, as a user does (replacing what it shows), then press Enter."""
    line = combo.lineEdit()
    assert combo.isEditable() and line is not None, "a text cannot be typed in this list"
    line.setFocus()
    line.selectAll()
    QTest.keyClicks(line, words)
    QTest.keyClick(line, Qt.Key_Return)
    settle()


def totals_now(tab) -> list:
    return config_of(tab).get("totals_rows", [])


def wait_for_totals(tab, expected, what: str):
    wait_for(lambda: totals_now(tab) == expected, QUICK, lambda: f"{what}: the flow holds {totals_now(tab)}")


@pytest.mark.invariant("TS-15")
def test_totals_rows_are_added_and_each_cell_set_in_the_form_and_the_sample_shows_them(win, qtbot, tmp_path):
    """Properties' Totals rows group, after a run: Remove the last cannot be clicked with no totals rows; Add a totals
    row adds one with Total in the first column; each cell's list offers nothing, then the metrics of its column's
    kind (numbers, dates, text) in the promise's order; Sum and Latest chosen, a second row added, Middle typed into its
    team cell and "Percentile 50" into its runs cell; nothing chosen; Line above them unticked; the last row removed; a
    column hidden has no cell. Each change is written to the flow file and the sample shows it at once."""
    tab = ran(win, qtbot, tmp_path, EDITOR_CODE, EDITOR_CONFIG)
    box = group(win, TOTALS)
    assert not button(box, "Remove the last").isEnabled(), "Remove the last can be clicked with no totals rows"

    click(button(group(win, TOTALS), "Add a totals row"))
    wait_for_totals(tab, [{"team": text("Total")}], "Add a totals row")
    wait_for_grid(win, lambda g: len(g) == 5 and g[-1] == ["Total", "", ""], "the sample shows no totals row Total")
    assert offered(in_form(win, 1, "runs")) == NUMBER_ITEMS
    assert offered(in_form(win, 1, "day")) == DATE_ITEMS
    assert offered(in_form(win, 1, "team")) == TEXT_ITEMS
    assert in_form(win, 1, "team").currentText() == "Total" and in_form(win, 1, "runs").currentText() == NOTHING

    choose(in_form(win, 1, "runs"), "Sum")
    choose(in_form(win, 1, "day"), "Latest")
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum"), "day": m("latest")}], "Sum and Latest chosen")
    wait_for_grid(win, lambda g: g[-1] == ["Total", "4,415", "2 Jan 2027"], "the sample does not show Sum and Latest")

    click(button(group(win, TOTALS), "Add a totals row"))
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum"), "day": m("latest")}, {"team": text("Total")}],
                    "a second Add a totals row")
    type_in(in_form(win, 2, "team"), "Middle")
    type_in(in_form(win, 2, "runs"), "Percentile 50")
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum"), "day": m("latest")},
                          {"team": text("Middle"), "runs": m("percentile", 50)}], "a text and Percentile 50 typed")
    assert in_form(win, 2, "runs").currentText() == "Percentile 50"
    wait_for_grid(win, lambda g: g[-2:] == [["Total", "4,415", "2 Jan 2027"], ["Middle", "1,240", ""]],
                  "the sample does not show the second totals row")

    choose(in_form(win, 1, "day"), NOTHING)
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum")},
                          {"team": text("Middle"), "runs": m("percentile", 50)}], "nothing chosen for day")
    line = one(group(win, TOTALS).findChildren(QCheckBox), QCheckBox, "Line above them")
    assert line.isChecked(), "Line above them is not ticked at first"
    click(line)
    wait_for(lambda: config_of(tab).get("totals") == {"line_above": False}, QUICK,
             lambda: f"Line above them unticked: the totals look is {config_of(tab).get('totals')}")

    click(button(group(win, TOTALS), "Remove the last"))
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum")}], "Remove the last")
    wait_for_grid(win, lambda g: len(g) == 5 and g[-1] == ["Total", "4,415", ""], "the sample keeps a removed row")

    assert untick_show(win, "day"), "day's Show cannot be unticked"
    wait_for_grid(win, lambda g: g[-1] == ["Total", "4,415"], "the hidden column keeps a totals cell in the sample")
    assert not [w for w in group(win, TOTALS).findChildren(QComboBox) if visible(w) and (
        w.accessibleName().startswith("Totals row 1, day") or w.toolTip().startswith("Totals row 1, day:"))]
    clean(win)


def bar_list(win, k: int, header: str) -> QComboBox:
    return cell_list(bar(win), k, header)


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-11")
def test_a_click_on_a_totals_cell_picks_its_metric_in_the_bar_and_the_scope_the_totals_rows_styles_them(
        win, qtbot, tmp_path):
    """With no totals rows the Scope box's "The totals rows" cannot be chosen. A totals row added, a click on its runs
    cell selects The totals rows and the bar shows "Totals row 1, runs:" with that cell's list: Sum chosen there, then
    Percentile… and 75 in its number box (1,240 + 0.5 x 1,075 = 1,777.5, shown 1,778). The bar's Bold is on (totals
    rows are bold); Fill amber and Bold off are the totals rows' look, and the sample fills the totals cells only. A
    click on a body cell, then The totals rows in the Scope box: More… is "More for the totals rows"."""
    tab = ran(win, qtbot, tmp_path, EDITOR_CODE, EDITOR_CONFIG)
    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on a team cell")
    items = [scope_box(win).itemText(i) for i in range(scope_box(win).count())]
    assert TOTALS_SCOPE in items, items
    model = scope_box(win).model()
    assert not model.flags(model.index(items.index(TOTALS_SCOPE), 0)) & Qt.ItemIsEnabled, (
        f"{TOTALS_SCOPE!r} can be chosen with no totals rows")

    click(button(group(win, TOTALS), "Add a totals row"))
    wait_for_grid(win, lambda g: len(g) == 5, "the sample shows no totals row")
    click_sample(win, on_text("runs", 4))
    selects(win, TOTALS_SCOPE, "a click on a totals cell")
    labels = [plain(w) for w in bar(win).findChildren(QLabel) if visible(w)]
    assert "Totals row 1, runs:" in labels, labels
    assert bar_list(win, 1, "runs").currentText() == NOTHING

    choose(bar_list(win, 1, "runs"), "Sum")
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("sum")}], "Sum chosen in the bar")
    wait_for_grid(win, lambda g: g[-1][:2] == ["Total", "4,415"], "the sample does not show the Sum")
    listed = bar_list(win, 1, "runs")
    choose(listed, next(t for t in (listed.itemText(i) for i in range(listed.count())) if t.startswith("Percentile")))
    numbers = [w for w in bar(win).findChildren(QAbstractSpinBox) if visible(w)]
    assert len(numbers) == 1, f"the bar shows {len(numbers)} number boxes for Percentile, not 1"
    enter(numbers[0], 75)
    wait_for_totals(tab, [{"team": text("Total"), "runs": m("percentile", 75)}], "Percentile 75 set in the bar")
    wait_for_grid(win, lambda g: g[-1][:2] == ["Total", "1,778"], "the sample does not show Percentile 75")

    assert selection_of(win) == TOTALS_SCOPE, selection_of(win)
    assert in_bar(win, QAbstractButton, "Bold").isChecked(), "the bar's Bold is off on bold totals rows"
    bar_colour(win, "Fill", AMBER)
    bar_press(win, "Bold")
    wait_for(lambda: config_of(tab).get("totals") == {"fill": AMBER, "bold": False}, QUICK,
             lambda: f"Fill and Bold in the bar: the totals look is {config_of(tab).get('totals')}")
    wait_for(lambda: [fill_of(data_table(win), 4, c) for c in range(3)] == [AMBER] * 3, QUICK,
             lambda: f"the sample's totals cells are filled {[fill_of(data_table(win), 4, c) for c in range(3)]}")
    assert all(fill_of(data_table(win), r, c) != AMBER for r in range(4) for c in range(3))

    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on a team cell")
    set_scope(win, TOTALS_SCOPE)
    assert more_title(win) == "More for the totals rows", more_title(win)
    clean(win)


SAMPLE_CODE = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315],
                          "cost": [1234.5, None, 0.5]})
SAMPLE_TOTALS = [{"team": text("Total"), "runs": m("sum"), "cost": m("sum")},
                 {"runs": m("average"), "cost": m("count")}]
SAMPLED = {  # name: (settings, rows the sample shows: the header, the body rows shown and the totals rows)
    "totals": ({"columns": formats(runs=WHOLE, cost=USD), "totals_rows": SAMPLE_TOTALS}, 6),
    "totals_styled": ({"columns": formats(runs=WHOLE, cost=USD), "totals_rows": SAMPLE_TOTALS, "first_rows": 2,
                       "totals": {"fill": AMBER, "color": BLACK, "bold": False, "line_above": False},
                       "rules": [{"columns": ["runs"], "kind": "above", "a": 0, "fill": GREEN}]}, 5),
}


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-5")
def test_the_sample_holds_the_emails_page_with_totals_rows(env, smtp, win, qtbot):
    """Two Stylizers with two totals rows, run from the editor, each into its own Send Email: one in Taskloom's look,
    one with the totals rows' own look, a rule and only the first 2 rows (its note). Each Stylizer's sample holds the
    same page as its email (compared as Qt writes each back)."""
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table(SAMPLE_CODE)}
    edges = ["manual.start -> data.after"]
    for name, (config, _) in SAMPLED.items():
        blocks[name] = stylizer(config)
        blocks[f"mail_{name}"] = {**MAIL, "config": {**MAIL["config"], "subject": name}}
        edges += [f"data.table -> {name}.table", f"{name}.html -> mail_{name}.body"]
    tab = opened(win, write_flow(env.root / "totals.yaml", blocks, edges), select=None)

    run_now(win, qtbot, tab)

    assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
    sent = {message["subject"]: html_of(message) for message in smtp.messages}
    assert set(sent) == set(SAMPLED), sorted(sent)
    problems, before = [], None
    for name, (_, rows) in SAMPLED.items():
        shown = show(win, tab, name, rows, before)
        before = shown.html
        email = QTextDocument()
        email.setDefaultFont(shown.font)
        email.setHtml(sent[name])
        if shown.html != email.toHtml():
            problems.append(difference(name, shown.html, email.toHtml()))
    assert totals_of(read(sent["totals"]), 2) == [["Total", "4,415", "$1,235.00"], ["", "1,472", "2"]]
    assert read(sent["totals_styled"]).note == "Showing 2 of 3 rows; totals cover all 3."
    clean(win)
    assert not problems, "\n".join(problems)


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-5")
def test_with_more_rows_than_the_sample_shows_its_totals_cover_every_row_as_the_emails_do(
        env, smtp, win, qtbot, monkeypatch):
    """n holds 1 to 60 and a totals row sums it. Run from the editor into Send Email: the email's Sum is 1,830. The
    Stylizer selected, its sample shows its first 50 rows, n 1 to 50, and under them the same Sum, 1,830, of every row
    of the table (not 1,275, the sum of the 50 shown): totals are not TS-5's one exception."""
    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))  # (the `win` fixture's Taskloom folder)
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table(SIXTY),
              STYLIZE: stylizer({"totals_rows": [{"n": m("sum")}]}), "mail": MAIL}
    edges = ["manual.start -> data.after", f"data.table -> {STYLIZE}.table", f"{STYLIZE}.html -> mail.body"]
    tab = opened(win, write_flow(env.root / "flow.yaml", blocks, edges), select=None)
    run_now(win, qtbot, tab)
    assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
    assert len(smtp.messages) == 1, f"{len(smtp.messages)} emails sent"
    email = read(html_of(smtp.messages[0]))
    assert len(email.rows) == 60 + 1 and email.texts()[-1] == ["1,830"], email.texts()[-3:]

    select_only(tab, STYLIZE)
    wait_for_grid(win, lambda g: len(g) == 1 + FIRST + 1 and [r[0] for r in g[:FIRST + 1]] == [
        "n", *map(str, range(1, FIRST + 1))], f"the sample does not show n 1 to {FIRST} and a totals row")
    in_sample = grid(win)[-1]
    clean(win)

    assert in_sample == email.texts()[-1], f"the sample's Sum is {in_sample}, the email's {email.texts()[-1]}"

