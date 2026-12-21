"""The Table Stylizer's colour scales (stage 8b, TS-16) and row 4 of the combinations of 0.47.0: 2 and 3 colours; ends
from the data and typed; the middle from the median and typed; a number past a typed end; all numbers equal; empty
cells; the scale on the number as shown (rounded or cut); a scale and a cell rule on one cell (the lower wins); a scale
on a text column (refused like any number rule); every blended colour written as #rrggbb.

Through the real entry points: the engine's run of a flow file into Send Email (the test SMTP server), its Html and
email read with tests/table_stylizer_output.py as the 8a tests read them; `taskloom validate` and `taskloom run`; the
editor window (the `win` fixture) with the rules list in Properties, as tests/test_table_stylizer_editor.py drives it.
Made-up data from a Python Code block.

The approved reference is the mockup (notes/stages/stage-08-mockup, picture 16 and its code): Excel's three colours
red #f8696b, yellow #ffeb84, green #63be7b; the ends are the lowest and highest numbers the column shows (rounded or
cut by its format) of the rows the table shows, or typed numbers; the middle their median (of an even count, the mean
of the two middle numbers) or a typed number; a number at or below the middle blends between the lowest and the middle
colour, above it between the middle and the highest; a number past an end takes that end's colour; an empty cell gets
no fill of the scale. Where every number is the same (so too a single row with its ends from the data) the mockup's
blend gives the lowest colour. How a blend is rounded the mockup does not fix (its code rounds half to even): these
tests take the plain reading, per RGB channel, linear, the exact value rounded half up (2.5 is 3). Every expected
colour below but the tie case is the same under both readings.

What the implementer must give (names from the mockup, the rest the plain choice):
- The rule as the flow file writes it: `{"columns": [<one number column>], "kind": "colour_scale", "colours":
  [2 or 3 "#rrggbb"], "low": <number>, "mid": <number>, "high": <number>}`, low, mid and high left out (or null) when
  from the data. Validate names it "rule <n> (colour_scale)" (or "colour scale") and refuses: fewer than 2 or more
  than 3 colours, a colour that is not #rrggbb, a low, mid or high that is not a number, a typed low above a typed
  high, a typed middle outside typed ends, more than one column, the whole row (the mockup's scale editor has neither
  "+ column" nor "Style:").
- A run with a scale on a column of text fails, its error naming the rule ("rule <n>", its kind) and the column.
- In the open rule's editor: "When it is:" offers "Colour scale" (not to be picked, or not there, for a text column);
  picking it writes Excel's three colours. Rows "Colours:" (radio buttons "2" and "3": 2 keeps the first and last
  colour, 3 puts yellow back in the middle), "Lowest:", "Middle:" (only with 3) and "Highest:", each a colour button
  (its list as every colour button's), a list "the lowest value" / "the median" / "the highest value" and "a number",
  and a number box, which can be typed in only with "a number" and starts at the number the data gives; "Reads:"
  "<header>: colour scale, Soft red → Soft yellow → Soft green" (a colour of Excel's three by its name, another by its
  #rrggbb).
- In the Rules list, the scale's item holds that sentence and "fill blended: lowest 12, median 512, highest 2,315"
  (the numbers in the column's format).

Decided (2026-12-12), for the docs:
- A blend is rounded per RGB channel, linear, half up (2.5 is 3).
- Where every number is the same (a single row too, with its ends from the data), each cell gets the lowest colour.
- The median of an even count is the mean of the two middle numbers.
- The ends and the median are of the rows the table shows: every row, or the first N with "only the first N rows".
  The sample takes them from those same rows, not from the 50 it shows, so it fills as the email does (a scale is not
  TS-5's one exception, as totals are not).
- Validate refuses, rather than guess: a scale on more than one column, a scale on the whole row, a typed lowest above
  a typed highest, a typed middle outside the typed ends.

Totals rows (TS-15) take their names from tests/test_table_stylizer_totals.py: `totals_rows`, a cell
`{metric: sum}` or `{text: ...}`, the totals rows the table's last rows."""

import os
import re
import sqlite3

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QRadioButton  # noqa: E402

from taskloom.config import Home  # noqa: E402
from tests.table_stylizer_output import (MAIL, STYLIZE, html_of, python_table, read, styled, stylizer,  # noqa: E402
                                         write_flow)
from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_stylizer_editor import (BLACK, FIRST, QUICK, RUNS, button, choose, click, config_of,  # noqa: E402
                                              drag_rule, engine_html, enter, fills, flow, grid, group, in_combo,
                                              in_spin_box, one, opened, pick_colour, reads, row, rule_box,
                                              rule_items, said, select_column, table_code, visible, wait_for)
from tests.test_table_stylizer_rules import errors_of, refusals  # noqa: E402
from tests.test_table_stylizer_sample import mailing_flow, sample_and_email  # noqa: E402

R, Y, G = "#f8696b", "#ffeb84", "#63be7b"  # Excel's red, yellow and green, the mockup's
EXCEL = [R, Y, G]
WHITE = "#ffffff"
MARK = "#abcdef"  # a fill no look of Taskloom's has
KIND = r"colour[ _]scale"  # (how Validate and a failed run name the kind)
NO_STRIPES = {"stripes": {"fill": "none"}}  # (so a body cell no rule fills has no background-color)
HEX = re.compile(r"#[0-9a-f]{6}")


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The test's own Taskloom folder (the `env` and `win` fixtures'), for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def scale(column: str = "n", colours=EXCEL, **typed) -> dict:
    return {"columns": [column], "kind": "colour_scale", "colours": list(colours), **typed}


def written(rule: dict) -> dict:
    """A rule as written, less the keys left at null or false (the user need not set what is not set)."""
    return {k: v for k, v in rule.items() if v is not None and v is not False}


def fills_of(cells) -> list:
    return [cell.style.get("background-color") for cell in cells]


# --- the blend, in the Html and the email of a real run ---------------------------------------------------------------

# id: (the numbers of n, the rule, more settings, each cell's fill), worked out per RGB channel, linear, half up.
SCALES = {
    "3 colours, ends and middle from the data (the mockup's Runs)": (
        RUNS, scale(), {}, ["#c0d980", "#e1e282", G, "#f97f6f", Y, "#fed07f", R]),
    "3 colours, an even count: the middle is the mean of the two middle numbers": (
        [0, 12, 30, 100], scale(), {}, [R, "#fcb379", "#ede683", G]),
    "3 colours, the middle typed": (
        [0, 12, 30, 100], scale(mid=25), {}, [R, "#fba777", "#f5e883", G]),
    "3 colours, the ends typed, the middle the median": (
        [10, 25, 90], scale(low=0, high=100), {}, ["#fb9d75", Y, "#78c47c"]),
    "3 colours, all typed, numbers at and past both ends": (
        [-5, 0, 30, 50, 80, 100, 130], scale(low=0, mid=50, high=100), {}, [R, R, "#fcb77a", Y, "#a1d07f", G, G]),
    "2 colours, ends from the data": (
        [0, 12, 31, 100], scale(colours=[R, G]), {}, [R, "#e6736d", "#ca8370", G]),
    "2 colours, the ends typed, numbers at and past both ends": (
        [-20, 0, 25, 100, 150], scale(colours=[R, G], low=0, high=100), {}, [R, R, "#d37e6f", G, G]),
    "2 colours, the lowest typed, the highest from the data": (
        [-10, 20, 60, 100], scale(colours=[R, G], low=0), {}, [R, "#da7a6e", "#9f9c75", G]),
    "3 colours, every number the same": (
        [7, 7, 7], scale(), {}, [R, R, R]),
    "2 colours of the user's own, every number the same": (
        [7, 7, 7], scale(colours=["#123456", MARK]), {}, ["#123456"] * 3),
    "a single row, ends from the data": (
        [42], scale(), {}, [R]),
    "a single row, the ends typed": (
        [42], scale(colours=[R, G], low=0, high=100), {}, ["#b98d72"]),
    "only the first 3 rows: their lowest, median and highest": (
        RUNS, scale(), {"first_rows": 3}, [Y, R, G]),
}


@pytest.mark.invariant("TS-16")
@pytest.mark.parametrize("case", list(SCALES))
def test_each_cell_gets_the_fill_blended_by_its_number(env, smtp, case):
    """TS-16: each cell of the column gets the fill blended between the scale's colours by its number, the ends the
    column's lowest and highest numbers or typed ones, the middle the median or a typed one, a number past a typed end
    that end's colour; 2 and 3 colours, every number the same, a single row, only the first rows shown. The Html and
    the email show the same table on the fixed list, each fill written #rrggbb."""
    values, rule, more, expected = SCALES[case]
    got = styled(env, smtp, table_code({"n": values}), {**NO_STRIPES, **more, "rules": [rule]})

    shown = fills_of(got.column("n"))
    assert shown == expected, f"the fills of n {values[:len(shown)]}: {shown}, not {expected}"
    assert all(HEX.fullmatch(fill) for fill in shown), shown


ROUNDED = [0.4, 9.6, 5.5, 3.5]
SHOWN = {  # how: (what n shows at 0 decimals, each cell's fill on 2 colours from the data)
    "round": (["0", "10", "6", "4"], [R, G, "#9f9c75", "#bc8b71"]),
    "cut": (["0", "9", "5", "3"], [R, G, "#a59874", "#c68570"]),
}


@pytest.mark.invariant("TS-16")
@pytest.mark.parametrize("how", list(SHOWN))
def test_the_scale_is_on_the_number_as_shown_rounded_or_cut(env, smtp, how):
    """TS-16 (the ends are the column's lowest and highest shown numbers): 0.4, 9.6, 5.5 and 3.5 at 0 decimals show
    0, 10, 6, 4 rounded and 0, 9, 5, 3 cut; the ends and each blend are of those numbers, not of the numbers stored
    (cut, the highest is 9 and 3 is a third of the way)."""
    texts, expected = SHOWN[how]
    columns = {"n": {"number": {"format": "number", "decimals": 0, "rounding": how}}}
    config = {**NO_STRIPES, "columns": columns, "rules": [scale(colours=[R, G])]}
    got = styled(env, smtp, table_code({"n": ROUNDED}), config)

    assert [cell.text for cell in got.column("n")] == texts, got.texts()
    assert fills_of(got.column("n")) == expected, fills_of(got.column("n"))


@pytest.mark.invariant("TS-16")
def test_a_blend_halfway_between_two_channel_values_is_rounded_half_up(env, smtp):
    """The rounding these tests take (the mockup does not fix it): per RGB channel, linear, rounded half up. 5 on a
    scale from 0 to 510 is 2.5 of 255: black to white gives #030303, white to black #fdfdfd (252.5 up to 253)."""
    rules = [scale("up", [BLACK, WHITE]), scale("down", [WHITE, BLACK])]
    got = styled(env, smtp, table_code({"up": [0, 5, 510], "down": [0, 5, 510]}), {**NO_STRIPES, "rules": rules})

    assert fills_of(got.column("up")) == [BLACK, "#030303", WHITE], fills_of(got.column("up"))
    assert fills_of(got.column("down")) == [WHITE, "#fdfdfd", BLACK], fills_of(got.column("down"))


@pytest.mark.invariant("TS-16")
def test_an_empty_cell_gets_no_fill_of_the_scale_and_keeps_its_own_look(env, smtp):
    """TS-16 (an empty cell none): n holds 10, empty, 30, empty, 20, the empty ones on striped rows. With a scale of 3
    colours from the data, 10 is red, 30 green and 20 (the median) yellow; each empty cell is styled as without the
    scale, its stripe kept, and its number is not counted (the median of 10, 30 and 20)."""
    code = table_code({"n": [10, None, 30, None, 20]})
    before = styled(env, smtp, code, {}).column("n")
    after = styled(env, smtp, code, {"rules": [scale()]}).column("n")

    assert fills_of(after[0::2]) == [R, G, Y], fills_of(after)
    assert [after[1].text, after[3].text] == ["", ""], [cell.text for cell in after]
    assert [after[1].style, after[3].style] == [before[1].style, before[3].style], (
        f"an empty cell's look changed with the scale: {after[1].raw!r}, before {before[1].raw!r}")


NOTHING_TO_BLEND = {
    "every cell empty": 'table = pl.DataFrame({"n": [None, None, None]}, schema={"n": pl.Int64})\n',
    "no rows": 'table = pl.DataFrame(schema={"n": pl.Int64})\n',
}


@pytest.mark.invariant("TS-16")
@pytest.mark.parametrize("case", list(NOTHING_TO_BLEND))
def test_a_number_column_with_no_number_to_blend_runs_and_fills_nothing(env, smtp, case):
    """TS-16 with an empty cell none, where the column has no number at all (every cell empty, or no rows): the run
    succeeds; no cell gets a fill (with no rows, the table says "no rows")."""
    got = styled(env, smtp, NOTHING_TO_BLEND[case], {**NO_STRIPES, "rules": [scale(), scale(colours=[R, G], low=0,
                                                                                            high=10)]})

    cells = [cell for r in got.rows for cell in r]
    assert all("background-color" not in cell.style for cell in cells), [cell.raw for cell in cells]
    if case == "no rows":
        assert got.texts() == [["no rows"]], got.texts()


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
def test_a_rule_lower_in_the_list_wins_over_a_scale_and_a_scale_lower_wins_over_a_rules_fill(env, smtp):
    """TS-3 (the lower rule wins) with TS-16 (it sits in the rules list like any rule): rule 1 the scale, rule 2
    "above 1000" filling MARK in bold: 1240 and 2315 take MARK, the rest their blend. In the other order the scale
    is lower: every cell takes its blend, and 1240 and 2315 stay bold (a scale changes only the fill)."""
    blends = SCALES["3 colours, ends and middle from the data (the mockup's Runs)"][3]
    above = {"columns": ["n"], "kind": "above", "a": 1000, "fill": MARK, "bold": True}
    code = table_code({"n": RUNS})

    under = styled(env, smtp, code, {**NO_STRIPES, "rules": [scale(), above]}).column("n")
    over = styled(env, smtp, code, {**NO_STRIPES, "rules": [above, scale()]}).column("n")

    assert fills_of(under) == [MARK, blends[1], MARK, *blends[3:]], fills_of(under)
    assert fills_of(over) == blends, fills_of(over)
    for cells in (under, over):
        assert [i for i, cell in enumerate(cells) if cell.style.get("font-weight") == "bold"] == [0, 2], (
            [cell.raw for cell in cells])


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-15")
def test_a_scale_does_not_style_the_totals_rows_nor_count_them(env, smtp):
    """TS-15 (rules do not style the totals rows) with TS-16: n holds 10, 20, 30 and a totals row sums them (60).
    With a scale of 3 colours from the data, 10 is red, 20 yellow and 30 green: the 60 is not one of the numbers the
    ends and the median are taken from (were it, 30 would not be green). The totals row looks as it does without the
    scale."""
    code = table_code({"team": ["a", "b", "c"], "n": [10, 20, 30]})
    totals = {"totals_rows": [{"team": {"text": "Total"}, "n": {"metric": "sum"}}]}
    after = styled(env, smtp, code, {**NO_STRIPES, **totals, "rules": [scale()]})
    before = styled(env, smtp, code, {**NO_STRIPES, **totals})

    assert after.texts()[-1] == ["Total", "60"], after.texts()
    assert fills_of(after.column("n")[:3]) == [R, Y, G], fills_of(after.column("n"))
    assert [cell.style for cell in after.rows[-1]] == [cell.style for cell in before.rows[-1]], (
        f"the totals row's look changed with the scale: {[c.raw for c in after.rows[-1]]}, "
        f"before {[c.raw for c in before.rows[-1]]}")


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
def test_a_scale_on_a_column_that_arrived_as_text_fails_the_run_naming_the_rule_and_the_column(env):
    """Combinations row 4 (a scale on a text column is refused like any number rule; TS-3: such a rule fails the run
    naming the rule and the column): status holds "96.1", "85" and "n/a" as text; rule 2 is a colour scale on it.
    `taskloom run` fails; the Stylizer's error names rule 2, its kind and the column status."""
    blocks = {"data": python_table(table_code({"job": ["load", "post", "send"], "status": ["96.1", "85", "n/a"]})),
              "stylize": stylizer({"rules": [{"columns": ["job"], "kind": "is_not_empty", "bold": True},
                                             scale("status")]})}
    result = env.taskloom("run", write_flow(env.root / "flow.yaml", blocks, ["data.table -> stylize.table"]))
    try:
        runs = env.query("SELECT id, status FROM runs ORDER BY id DESC LIMIT 1")
    except sqlite3.OperationalError:  # (no history at all: no run started)
        runs = []
    assert runs, f"no run started: {result.stdout[-1500:]}{result.stderr[-1500:]}"
    run_id, status = runs[0]
    assert result.returncode != 0 and status == "failed", (
        f"the run did not fail ({status}): {result.stdout[-1500:]}{result.stderr[-1500:]}")
    errors = errors_of(Home(env.home), run_id)
    said = errors.get("stylize", "")
    assert re.search(rf"\brule 2\b.*\b{KIND}\b", said, re.I) and "status" in said, (
        f"the Stylizer's error does not name rule 2 ({KIND}) and the column status: {errors}")


# --- settings typed by hand -------------------------------------------------------------------------------------------

NUMBERS = python_table(table_code({"n": [1, 2], "m": [3, 4]}))
GOOD = [scale(), scale(colours=[R, G]), scale(low=0, mid=50, high=100), scale(colours=[R, G], low=-5.5, high=1e6),
        scale(mid=10), scale(colours=["#123456", MARK], high=3)]


@pytest.mark.invariant("TS-16")
def test_validate_takes_each_scale_the_form_can_make(env):
    """2 and 3 colours, Excel's or the user's own; each end and the middle from the data or typed (whole or decimal,
    below zero): Validate finds no problem."""
    rules = [{"columns": ["n"], "kind": "is_empty", "fill": MARK}, *GOOD]
    path = write_flow(env.root / "flow.yaml", {"data": NUMBERS, "stylize": stylizer({"rules": rules})},
                      ["data.table -> stylize.table"])
    checked = env.taskloom("validate", path)

    assert checked.returncode == 0, f"Validate refused it: {checked.stdout}{checked.stderr}"


BAD = {  # id: (rule 2, what its message must have after its number and kind)
    "one colour": (scale(colours=[R]), r"\bcolours?\b"),
    "four colours": (scale(colours=[R, Y, G, BLACK]), r"\bcolours?\b"),
    "no colours": ({"columns": ["n"], "kind": "colour_scale"}, r"\bcolours?\b"),
    "a colour by its name": (scale(colours=[R, "yellow", G]), r"\byellow\b"),
    "a colour of 3 digits": (scale(colours=["#fff", G]), r"#fff\b"),
    "a colour holding markup": (scale(colours=[R, "#fff;}</style><script>"]), r"\bcolours?\b"),
    "the lowest a text": (scale(low="10"), r"\blow\b"),
    "the lowest true": (scale(low=True), r"\blow\b"),
    "the highest not a number": (scale(high=float("nan")), r"\bhigh\b"),
    "the lowest above the highest": (scale(low=100, high=0), r"(?=.*\blow\b)(?=.*\bhigh\b)"),
    "the middle outside the typed ends": (scale(low=0, mid=150, high=100), r"\bmid\b|\bmiddle\b"),
    "two columns": ({**scale(), "columns": ["n", "m"]}, r"\bcolumns?\b"),
    "the whole row": (scale(row=True), r"\brow\b"),
}
OWN_UNKNOWN = r"unknown setting '(colours|low|mid|high)'"  # (a scale's own settings are not unknown to it)


@pytest.mark.invariant("TS-16")
@pytest.mark.parametrize("case", list(BAD))
def test_validate_refuses_a_scale_that_cannot_run_naming_the_rule_and_the_setting(env, case):
    """A scale typed by hand that cannot run: fewer than 2 or more than 3 colours, a colour not #rrggbb, a typed end
    or middle not a number, the lowest above the highest, the middle outside the ends, more than one column, the whole
    row. Validate's message names the block, rule 2 with its kind, and then the setting."""
    rule, why = BAD[case]
    rules = [{"columns": ["n"], "kind": "is_empty", "fill": MARK}, rule]
    lines = refusals(env, {"data": NUMBERS, "stylize": stylizer({"rules": rules})}, ["data.table -> stylize.table"])

    named = [line for line in lines if "stylize" in line and re.search(rf"\brule 2\b.*\b{KIND}\b", line, re.I)]
    after = [re.split(KIND, line.split("rule 2", 1)[1], maxsplit=1, flags=re.I)[1] for line in named]
    assert not any(re.search(r"\bkind\b.*\bnot one of\b", rest) for rest in after), f"the kind is refused: {lines}"
    assert any(re.search(why, rest, re.I) and not re.search(OWN_UNKNOWN, rest) for rest in after), lines


# --- in the editor: the rules list in Properties ----------------------------------------------------------------------

TEAMS = ["Ingest", "Billing", "Search", "Reports", "Payroll", "Mobile", "Archive"]
RUNS_TABLE = table_code({"Team": TEAMS, "Runs": RUNS})
BLENDS = {  # each Runs cell's fill (RUNS: 1240, 860, 2315, 97, 512, 410, 12), as the settings change in the form
    "3 from the data": ["#c0d980", "#e1e282", G, "#f97f6f", Y, "#fed07f", R],
    "2 from the data": ["#a99674", "#c18871", G, "#f36c6c", "#d87b6e", "#de786e", R],
    "2, typed 100 and 2000": ["#9f9c75", "#bc8b71", G, R, "#d87b6e", "#e0776e", R],
    "3, typed 100, 500 and 2000": ["#b2d580", "#dae082", G, R, "#feeb84", "#fdce7e", R],
    "black lowest": ["#b2d580", "#dae082", G, BLACK, "#feeb84", "#c6b666", BLACK],
    "highest from the data": ["#bfd980", "#e0e282", G, BLACK, "#feeb84", "#c6b666", BLACK],
}
AUTO = {"Lowest:": "the lowest value", "Middle:": "the median", "Highest:": "the highest value"}
TYPED = "a number"


def has_row(label: str, box) -> bool:
    try:
        row(box, label)
        return True
    except AssertionError:
        return False


def place(win, label: str):
    """The open scale's row `label` ("Lowest:", "Middle:", "Highest:"): its colour button, its list (the data's
    value or a number) and its number box."""
    widgets = row(rule_box(win), label)
    own = [w for w in widgets if not in_combo(w) and not in_spin_box(w)]
    boxes = list(dict.fromkeys(w for w in own if isinstance(w, (QLineEdit, QAbstractSpinBox)) and visible(w)))
    assert len(boxes) == 1, f"{len(boxes)} number boxes in the row {label!r}"
    return one(own, QAbstractButton), one(widgets, QComboBox), boxes[0]


def number_in(box) -> float:
    return float(box.text().replace(",", "").replace(" ", "").replace(" ", ""))


def offered(combo: QComboBox, text: str) -> bool:
    """The list offers `text`, to be picked."""
    texts = [combo.itemText(i) for i in range(combo.count())]
    return text in texts and bool(combo.model().flags(combo.model().index(texts.index(text), 0)) & Qt.ItemIsEnabled)


def run_now(win, qtbot, tab):
    """Run now, as tests/test_table_stylizer_editor.py's run_now does; when the editor will not start the run (its box
    saying the flow has problems), the test fails at once saying what the box says."""
    count = len(tab.runs)
    win.run_flow(tab)
    settle()
    refused = list(win.message_boxes)
    win.message_boxes.clear()
    assert not refused, f"Run now did not start the run: {refused}"
    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    qtbot.wait(300)  # (the editor's own follow-up: the history, the canvas)


def the_scale(tab) -> dict:
    return written(config_of(tab)["rules"][0])


def wait_for_blend(win, name: str):
    wait_for(lambda: fills(win, "Runs") == BLENDS[name], QUICK,
             lambda: f"the sample's Runs fills, for {name}: {fills(win, 'Runs')}, not {BLENDS[name]}")


@pytest.mark.invariant("TS-16")
def test_a_colour_scale_set_up_in_the_rules_list_fills_the_sample_as_the_email(win, qtbot, tmp_path):
    """TS-16 through the form, as the mockup (picture 16) shows it: on Runs (1240, 860, 2315, 97, 512, 410, 12),
    Add rule… then "Colour scale": the rule is Excel's red, yellow and green, each place from the data; it reads
    "Runs: colour scale, Soft red → Soft yellow → Soft green" and its item in the list adds "fill blended: lowest 12,
    median 512, highest 2,315"; the sample fills 12 red, 512 yellow and 2315 green, the rest blended. Then, each change
    showing in the sample at once: 2 colours (no Middle row); the lowest and the highest "a number" (each box starting
    at the data's number), typed 100 and 2000 (97 and 12 below 100 red, 2315 above 2000 green); 3 colours, the middle
    typed 500; the lowest colour picked black; the highest from the data again. Saved, the flow holds that rule, and an
    engine run's Html fills Runs as the sample does."""
    path = flow(tmp_path / "flow.yaml", RUNS_TABLE, NO_STRIPES)
    tab = opened(win, path, select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        set_up_in_the_form(win, tab)
    finally:  # (a failure is the test's, not the closing window's question about unsaved changes)
        clean(win)

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"]["config"]["rules"]
    assert [written(rule) for rule in saved] == [scale("Runs", [BLACK, Y, G], low=100, mid=500)], saved
    email = fills_of(read(engine_html(win, path)).column("Runs"))
    assert email == BLENDS["highest from the data"], (
        f"the engine's Runs fills: {email}, not the sample's {BLENDS['highest from the data']}")


SCALE_READS = "Runs: colour scale, Soft red → Soft yellow → Soft green"


def set_up_in_the_form(win, tab):
    """The steps of the test above, in the form, ending with Save."""
    select_column(win, "Runs")
    click(button(group(win, "Rules"), "Add rule…"))
    choose(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")

    assert the_scale(tab) == scale("Runs"), config_of(tab)["rules"]
    assert reads(rule_box(win)) == SCALE_READS, reads(rule_box(win))
    item = rule_items(win)[0]
    assert SCALE_READS in item, item
    assert "fill blended: lowest 12, median 512, highest 2,315" in item, item
    for label, auto in AUTO.items():
        _, at, number = place(win, label)
        assert at.currentText() == auto and not number.isEnabled(), (label, at.currentText(), number.isEnabled())
    wait_for_blend(win, "3 from the data")

    click(one(row(rule_box(win), "Colours:"), QRadioButton, "2"))
    assert the_scale(tab) == scale("Runs", [R, G]), config_of(tab)["rules"]
    assert not has_row("Middle:", rule_box(win)), "with 2 colours the scale still shows a Middle row"
    assert reads(rule_box(win)) == "Runs: colour scale, Soft red → Soft green", reads(rule_box(win))
    wait_for_blend(win, "2 from the data")

    for label, key, starts, value in (("Lowest:", "low", 12, 100), ("Highest:", "high", 2315, 2000)):
        choose(place(win, label)[1], TYPED)
        number = place(win, label)[2]
        assert number.isEnabled() and number_in(number) == starts, (label, number.isEnabled(), number.text())
        assert the_scale(tab).get(key) == starts, config_of(tab)["rules"]
        enter(number, value)
        assert the_scale(tab).get(key) == value, config_of(tab)["rules"]
    wait_for_blend(win, "2, typed 100 and 2000")

    click(one(row(rule_box(win), "Colours:"), QRadioButton, "3"))
    assert the_scale(tab)["colours"] == EXCEL, config_of(tab)["rules"]
    assert place(win, "Middle:")[1].currentText() == AUTO["Middle:"]
    choose(place(win, "Middle:")[1], TYPED)
    assert the_scale(tab).get("mid") == 512, config_of(tab)["rules"]
    enter(place(win, "Middle:")[2], 500)
    wait_for_blend(win, "3, typed 100, 500 and 2000")

    pick_colour(place(win, "Lowest:")[0], BLACK)
    assert the_scale(tab)["colours"] == [BLACK, Y, G], config_of(tab)["rules"]
    wait_for_blend(win, "black lowest")

    choose(place(win, "Highest:")[1], AUTO["Highest:"])
    assert "high" not in the_scale(tab), config_of(tab)["rules"]
    wait_for_blend(win, "highest from the data")

    menu(win, "Save").trigger()
    settle()


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
def test_dragging_a_scale_in_the_rules_list_changes_which_one_wins(win, qtbot, tmp_path):
    """TS-16 (it sits in the rules list like any rule) with TS-3 (the lower wins): rule 1 the scale on Runs, rule 2
    "above 1000" filling MARK: the sample fills 1240 and 2315 MARK, the rest their blend. Dragging the scale below the
    other rule: the flow's rules are in the new order and the sample fills every cell with its blend."""
    above = {"columns": ["Runs"], "kind": "above", "a": 1000, "fill": MARK}
    tab = opened(win, flow(tmp_path / "flow.yaml", RUNS_TABLE, {**NO_STRIPES, "rules": [scale("Runs"), above]}),
                 select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    blends = BLENDS["3 from the data"]
    try:
        wait_for(lambda: fills(win, "Runs") == [MARK, blends[1], MARK, *blends[3:]], QUICK,
                 lambda: f"before the drag: {fills(win, 'Runs')}")

        drag_rule(win, 0, 1)

        assert [written(rule) for rule in config_of(tab)["rules"]] == [above, scale("Runs")], config_of(tab)["rules"]
        items = rule_items(win)
        assert "above" in items[0] and "colour scale" in items[1], items
        wait_for_blend(win, "3 from the data")
    finally:
        clean(win)


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
def test_a_scale_is_offered_for_a_number_column_only_and_one_on_text_shows_its_error(win, qtbot, tmp_path):
    """Combinations row 4 (a scale on a text column is refused like any number rule) in the editor: rule 2, typed by
    hand, is a scale on status, which holds text ("96.1", "85", "n/a"). After Run now, the Stylizer selected,
    Properties shows a line naming rule 2 and status. A rule added on status does not offer "Colour scale" to pick;
    one added on Runs, a number column, does."""
    code = table_code({"Team": TEAMS[:3], "status": ["96.1", "85", "n/a"], "Runs": [1, 2, 3]})
    rules = [{"columns": ["Team"], "kind": "is_not_empty", "bold": True}, scale("status")]
    tab = opened(win, flow(tmp_path / "flow.yaml", code, {"rules": rules}), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: any("rule 2" in line and "status" in line for line in said(win).splitlines()), 10,
                 lambda: f"Properties shows no line naming rule 2 and status: {said(win)!r}")

        select_column(win, "status")
        click(button(group(win, "Rules"), "Add rule…"))
        on_text = offered(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")
        select_column(win, "Runs")
        click(button(group(win, "Rules"), "Add rule…"))
        on_number = offered(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")
    finally:
        clean(win)

    assert (on_text, on_number) == (False, True), (
        f"Colour scale offered on the text column: {on_text}; on the number column: {on_number}")


@pytest.mark.invariant("TS-16")
def test_a_scale_is_on_one_column_so_its_plus_column_is_greyed_out(win, qtbot, tmp_path):
    """TS-16 (a colour scale is a rule kind for a number column), as picture 16 of the mockup draws it: after a run
    gave the table's columns, a rule added on Runs offers "+ column" (Team is there to add); switched to Colour scale,
    its "+ column" is greyed out, so the scale cannot be given a second column."""
    tab = opened(win, flow(tmp_path / "flow.yaml", RUNS_TABLE), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        select_column(win, "Runs")
        click(button(group(win, "Rules"), "Add rule…"))
        on_the_rule = one(row(rule_box(win), "Column:"), QAbstractButton, "+ column").isEnabled()
        choose(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")
        on_the_scale = one(row(rule_box(win), "Column:"), QAbstractButton, "+ column").isEnabled()
    finally:
        clean(win)

    assert (on_the_rule, on_the_scale) == (True, False), (
        f'"+ column" can be clicked on the new rule: {on_the_rule}; on the scale: {on_the_scale}')


# --- the sample and the email agree -----------------------------------------------------------------------------------

STORES = {  # each Stylizer of the mailing flow (Stores: 1234, -2, 30, 4), and the fills of its Stores cells
    "scale_3": ({"rules": [scale("Stores")]}, [G, R, "#fdeb84", "#fa9273"]),
    "scale_2_typed": ({"rules": [scale("Stores", [R, G], low=0, high=200)]}, [G, R, "#e2766d", "#f56b6b"]),
    "under_a_rule": ({"rules": [scale("Stores"), {"columns": ["Stores"], "kind": "below", "a": 10, "fill": MARK}]},
                     [G, MARK, "#fdeb84", MARK]),
}


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-5")
def test_the_sample_of_a_scale_holds_the_emails_page(env, smtp, win, qtbot):
    """TS-5 (the sample shows what the email will) with TS-16: three Stylizers on Stores (1234, -2, 30, 4, on
    Taskloom's stripes): 3 colours from the data; 2 colours typed 0 to 200; the scale under a cell rule. Run from the
    editor, each into its own Send Email: each email fills Stores with its blends, and each Stylizer's sample holds
    the same page as its email."""
    stylizers = {name: config for name, (config, _) in STORES.items()}
    checked = env.taskloom("validate", mailing_flow(env.root / "valid.yaml", stylizers))
    assert checked.returncode == 0, f"Validate refused the flow: {checked.stdout}{checked.stderr}"
    problems = sample_and_email(win, qtbot, smtp, env.root / "scales.yaml", stylizers)

    sent = {m["subject"]: read(html_of(m)) for m in smtp.messages}
    for name, (_, expected) in STORES.items():
        assert fills_of(sent[name].column("Stores")) == expected, (name, fills_of(sent[name].column("Stores")))
    assert not problems, "\n".join(problems)


SIXTY_RUNS = [600 if i == 55 else i for i in range(1, 61)]  # n 1 to 60, row 55 the highest (600)


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-5")
def test_with_more_rows_than_the_sample_shows_its_scale_is_of_every_row_as_the_emails(env, smtp, win, qtbot):
    """TS-5 with TS-16: the last run gave 60 rows, the highest in row 55 (600), out of the 50 the sample shows. A scale
    of 3 colours from the data, run from the editor into Send Email: the email's lowest (1) is red and row 55 green.
    The Stylizer selected, its sample's 50 cells take the fills of the same cells of the email: the ends and the median
    are of every row, not of the 50 shown (were they, row 50 would be green); a scale is not TS-5's one exception."""
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table(table_code({"n": SIXTY_RUNS})),
              STYLIZE: stylizer({**NO_STRIPES, "rules": [scale()]}), "mail": MAIL}
    edges = ["manual.start -> data.after", f"data.table -> {STYLIZE}.table", f"{STYLIZE}.html -> mail.body"]
    tab = opened(win, write_flow(env.root / "flow.yaml", blocks, edges), select=None)
    try:
        run_now(win, qtbot, tab)
        assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
        assert len(smtp.messages) == 1, f"{len(smtp.messages)} emails sent"
        emailed = fills_of(read(html_of(smtp.messages[0])).column("n"))
        assert len(emailed) == 60 and emailed[0] == R and emailed[54] == G and G not in emailed[:FIRST], emailed

        select_only(tab, STYLIZE)
        wait_for(lambda: len(grid(win)) == 1 + FIRST and fills(win, "n") == emailed[:FIRST], QUICK,
                 lambda: f"the sample's n fills {fills(win, 'n')}, not the email's first {FIRST} {emailed[:FIRST]}")
    finally:
        clean(win)
