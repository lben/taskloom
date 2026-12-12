"""The Table Stylizer's totals rows (TS-15) and colour scales (TS-16) on a number column holding NaN or an infinite
float, measured against what 8a's number rules (TS-3) do with the same values; and Validate refusing a colour scale
typed by hand with a setting a scale does not use (the no-surprises rule, as 8a refuses an unknown setting).

What 8a does, found through real runs (a Python Code block's float column, its cells into a Stylizer, every number
format: general, number, currency, custom): the cell shows the value as Python writes it, "nan", "inf" or "-inf", so
it is not an empty cell ("is empty" does not fill it, "is not empty" does). The run does not fail. The rules see it as
DuckDB orders it: infinity above every number and minus infinity below, NaN above every number ("above 5" and a SQL
'"n" > 5' fill nan and inf; "below 5" fills -inf; "between 0 and 100", "equal to" and "is one of" fill none of
them).

So, treated as those rules treat it: a totals row over such a column ends the run as the rules do, in success (today
several metrics end it in a raw decimal.InvalidOperation), counting the cell as a value, not an empty one; and a colour
scale gives each such cell the colour of the typed end the rules put it past (TS-16: a number past a typed end takes
that end's colour; today such a cell gets no fill). What the other totals should show of such a column (Sum, Average,
Minimum...) and where a scale with its ends from the data puts its ends are left to the user: these tests do not fix
them.

Through the real entry points: the engine's run of a flow file into Send Email (the test SMTP server), its Html and
email read with tests/table_stylizer_output.py; `taskloom validate`; the editor window (the `win` fixture), its rule
editor in Properties. Made-up data from a Python Code block.

What the implementer must give:
- A totals row of any number metric over a column holding nan, inf or -inf: the run succeeds, the Html and the email
  agree; Count of values counts that cell, Count empty does not.
- A colour scale with typed ends: a cell the rules put above the typed highest (inf, nan) takes the highest colour,
  one they put below the typed lowest (-inf) the lowest colour, 2 colours or 3.
- Validate refuses a colour scale holding a setting a scale does not use (a, a_in, b, b_in, values, sql, fill, color,
  bold, italic, line), naming the block, the rule by number and kind, and "unknown setting '<key>'" as 8a writes it;
  and a scale of 2 colours holding a typed middle (mid), naming mid.
- So the editor never saves what Validate refuses: a rule switched to "Colour scale" in the rule editor keeps only
  what a scale uses (its column, its kind, its colours)."""

import os
import re

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QComboBox  # noqa: E402

from tests.table_stylizer_output import python_table, styled, stylizer  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, settle  # noqa: E402
from tests.test_table_stylizer_editor import (choose, flow, one, open_rule, opened, row, rule_box,  # noqa: E402
                                              table_code)
from tests.test_table_stylizer_rules import refusals  # noqa: E402

R, Y, G = "#f8696b", "#ffeb84", "#63be7b"  # Excel's red, yellow and green, the mockup's
EXCEL = [R, Y, G]
HIGH, LOW = "#abcdef", "#fedcba"  # fills no look of Taskloom's has
KIND = r"colour[ _]scale"  # (how Validate names the kind)
NO_STRIPES = {"stripes": {"fill": "none"}}  # (so a body cell no rule fills has no background-color)


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The test's own Taskloom folder (the `env` and `win` fixtures'), for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def floats(*values) -> str:
    """A Python Code block's table: one float column n of `values` (a text: that float, e.g. "nan"; None: empty)."""
    items = ", ".join("None" if v is None else f'float("{v}")' if isinstance(v, str) else repr(float(v))
                      for v in values)
    return f"table = pl.DataFrame({{\"n\": [{items}]}}, schema={{\"n\": pl.Float64}})\n"


def fills_of(cells) -> list:
    return [cell.style.get("background-color") for cell in cells]


# --- totals rows (TS-15) ----------------------------------------------------------------------------------------------

NUMBER_METRICS = ["sum", "average", "median", "minimum", "maximum", "range", "count", "count_distinct", "count_empty",
                  "most_common", "standard_deviation", "variance", "percentile"]
ODD = {  # id: the values of n, each odd one beside 1, 10 (or one more odd one) and an empty cell
    "NaN": (1, "nan", 10, None),
    "infinity": (1, "inf", 10, None),
    "minus infinity": (1, "-inf", 10, None),
    "infinity and minus infinity": (1, "inf", "-inf", None),
}


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(ODD))
def test_totals_of_a_column_holding_nan_or_infinity_end_the_run_as_its_rules_do_and_count_the_cell_as_a_value(
        env, smtp, case):
    """TS-15 with what TS-3's number rules do with the same value: n holds 1, a NaN or an infinite float (or both
    infinities), 10 and an empty cell; a totals row per number metric (Percentile at 90). The rules run on such a
    column without failing and do not see the cell as empty, its cell showing "nan", "inf" or "-inf"; so the run with
    the totals rows succeeds, Html and email showing the same table (today several metrics end it in a raw
    decimal.InvalidOperation); Count of values counts the cell (3) and Count empty does not (1)."""
    values = ODD[case]
    rows = [{"n": {"metric": m, **({"p": 90} if m == "percentile" else {})}} for m in NUMBER_METRICS]
    got = styled(env, smtp, floats(*values), {"totals_rows": rows})

    body = [cell.text for cell in got.column("n")][:len(values)]
    assert [text for v, text in zip(values, body) if isinstance(v, str)] == [v for v in values if isinstance(v, str)], (
        f"8a's cells of n: {body}")
    totals = dict(zip(NUMBER_METRICS, [r[0] for r in got.texts()[len(values):]]))
    assert (totals["count"], totals["count_empty"]) == ("3", "1"), totals


# --- colour scales (TS-16) --------------------------------------------------------------------------------------------

SCALED = (50, "inf", "-inf", "nan", None, 150, -20)  # n: within the typed ends, the odd ones, empty, past each end
PAST = {"above": {1, 3, 5}, "below": {2, 6}}  # the rows 8a's rules put above 100 (the typed highest), below 0
TYPED = {  # id: (the scale, each cell's fill: 50 blended, then each odd one, empty, past each end as the rules put it)
    "2 colours, typed 0 and 100": (
        {"colours": [R, G], "low": 0, "high": 100}, ["#ae9473", G, R, G, None, G, R]),
    "3 colours, typed 0, 50 and 100": (
        {"colours": EXCEL, "low": 0, "mid": 50, "high": 100}, [Y, G, R, G, None, G, R]),
}


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(TYPED))
def test_a_scale_gives_nan_and_infinity_the_colour_of_the_typed_end_the_rules_put_them_past(env, smtp, case):
    """TS-16 (a number past a typed end takes that end's colour) with TS-3: n holds 50, inf, -inf, nan, an empty
    cell, 150 and -20. 8a's rules "above 100" and "below 0" put inf, nan and 150 above the typed highest and -inf and
    -20 below the typed lowest. A scale with its ends typed at 0 and 100 treats them so: inf and nan take the highest
    colour, -inf the lowest, as 150 and -20 do; 50 its blend; the empty cell none (today the odd ones get no fill)."""
    rule, expected = TYPED[case]
    code = floats(*SCALED)
    rules = [{"columns": ["n"], "kind": "above", "a": 100, "fill": HIGH},
             {"columns": ["n"], "kind": "below", "a": 0, "fill": LOW}]
    marked = fills_of(styled(env, smtp, code, {**NO_STRIPES, "rules": rules}).column("n"))
    past = {where: {i for i, fill in enumerate(marked) if fill == mark} for where, mark in (("above", HIGH),
                                                                                           ("below", LOW))}
    assert past == PAST, f"8a's rules put other rows past the ends than these tests take: {marked}"

    got = styled(env, smtp, code, {**NO_STRIPES, "rules": [{"columns": ["n"], "kind": "colour_scale", **rule}]})

    texts = [cell.text for cell in got.column("n")]
    assert fills_of(got.column("n")) == expected, (
        f"the fills of n {texts}: {fills_of(got.column('n'))}, not {expected}")


# --- a scale typed by hand with a setting it does not use (Validate) -------------------------------------------------

NUMBERS = python_table(table_code({"n": [1, 2], "m": [3, 4]}))
SCALE = {"columns": ["n"], "kind": "colour_scale", "colours": EXCEL}
NOT_A_SCALES = {  # a setting of the other kinds, with a value they take
    "a": 100, "a_in": True, "b": 200, "b_in": True, "values": [1, 2], "sql": '"n" > 1',
    "fill": "#abcdef", "color": "#123456", "bold": True, "italic": True, "line": "underline",
}


def scale_refusals(env, rule: dict) -> list[str]:
    """Validate's lines on rule 2 of the Stylizer (rule 1 a plain one), each from after its kind on."""
    rules = [{"columns": ["n"], "kind": "is_empty", "fill": HIGH}, rule]
    lines = refusals(env, {"data": NUMBERS, "stylize": stylizer({"rules": rules})}, ["data.table -> stylize.table"])
    named = [line for line in lines if "stylize" in line and re.search(rf"\brule 2\b.*\b{KIND}\b", line, re.I)]
    assert named, f"no line names the Stylizer's rule 2 ({KIND}): {lines}"
    return [re.split(KIND, line.split("rule 2", 1)[1], maxsplit=1, flags=re.I)[1] for line in named]


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("key", list(NOT_A_SCALES))
def test_validate_refuses_a_scale_holding_a_setting_a_scale_does_not_use_as_an_unknown_setting(env, key):
    """The no-surprises rule, as 8a refuses an unknown setting: a colour scale typed by hand with a setting only the
    other kinds use (a, a_in, b, b_in, values, sql, fill, color, bold, italic, line), which the scale would ignore.
    Validate refuses it, naming the Stylizer, rule 2 (colour_scale) and "unknown setting '<key>'"."""
    after = scale_refusals(env, {**SCALE, key: NOT_A_SCALES[key]})

    assert any(re.search(rf"\bunknown settings?\b[^;]*'{key}'", rest) for rest in after), after


@pytest.mark.invariant("TS-16")
def test_validate_refuses_a_scale_of_2_colours_holding_a_typed_middle(env):
    """A scale of 2 colours has no middle (the form shows no Middle row with 2): one typed by hand with mid: 5 would
    blend as if it had none. Validate refuses it, naming the Stylizer, rule 2 (colour_scale) and mid."""
    after = scale_refusals(env, {**SCALE, "colours": [R, G], "mid": 5})

    assert any(re.search(r"\bmid\b", rest) for rest in after), after


# --- so the editor never saves what Validate refuses ------------------------------------------------------------------

SWITCHED = {  # id: a rule the form makes, before "Colour scale" is picked for it
    "between, both ends ticked, with every change of look": {
        "columns": ["n"], "kind": "between", "a": 1, "a_in": True, "b": 100, "b_in": True, "fill": HIGH,
        "color": "#123456", "bold": True, "italic": True, "line": "underline"},
    "is one of, bold": {"columns": ["n"], "kind": "is_one_of", "values": [1, 2], "bold": True},
    "written by hand, filled": {"columns": ["n"], "kind": "sql", "sql": '"n" > 1', "fill": HIGH},
}


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(SWITCHED))
def test_a_rule_switched_to_a_colour_scale_in_the_form_keeps_only_what_a_scale_uses(env, win, tmp_path, case):
    """With Validate refusing a scale that holds another kind's settings, the form must not write one: a rule with
    its values and its look (fill, text colour, bold, italic, line), opened in the Rules list and switched to "Colour
    scale" in "When it is:", is saved as a scale of Excel's three colours on its column and nothing else, and Validate
    takes the saved flow (today the rule keeps the other kind's settings)."""
    path = flow(tmp_path / "flow.yaml", table_code({"n": [1, 50, 120]}), {**NO_STRIPES, "rules": [SWITCHED[case]]})
    opened(win, path)
    try:
        open_rule(win, 0)
        choose(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")
        menu(win, "Save").trigger()
        settle()
    finally:  # (a failure is the test's, not the closing window's question about unsaved changes)
        clean(win)

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"]["config"]["rules"]
    checked = env.taskloom("validate", path)
    assert checked.returncode == 0, f"Validate refused the saved flow: {checked.stdout}{checked.stderr}"
    assert saved == [{"columns": ["n"], "kind": "colour_scale", "colours": EXCEL}], saved
