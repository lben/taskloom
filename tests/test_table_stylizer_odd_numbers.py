"""The Table Stylizer's totals rows (TS-15) and colour scales (TS-16) on a number column holding NaN or an infinite
float, measured against what 8a's number rules (TS-3) do with the same values; and Validate refusing a colour scale
typed by hand with a setting a scale does not use (the no-surprises rule, as 8a refuses an unknown setting).

What 8a does, found through real runs (a Python Code block's float column, its cells into a Stylizer, every number
format: general, number, currency, custom): the cell shows the value as Python writes it, "nan", "inf" or "-inf", so
it is not an empty cell ("is empty" does not fill it, "is not empty" does). The run does not fail. The rules see it as
DuckDB orders it: infinity above every number and minus infinity below, NaN above every number ("above 5" and a SQL
'"n" > 5' fill nan and inf; "below 5" fills -inf; "between 0 and 100", "equal to" and "is one of" fill none of
them).

Decided (2026-12-12), staying with what 8a does (the value shown "nan", "inf" or "-inf", not empty, in DuckDB's
order), for the docs:
- Totals rows treat such a value as those rules do: the run succeeds (today several metrics end it in a raw
  decimal.InvalidOperation). Each total is worked out as DuckDB works it out and shows as 8a shows such a value in
  that column ("nan", "inf", "-inf" in any format; a finite total in the column's format, as before):
  - Sum, Average, Range, Standard deviation and Variance follow IEEE: any nan gives nan, inf gives inf (Range: the
    highest less the lowest, so inf and -inf give inf), inf with -inf in a sum gives nan; Standard deviation and
    Variance of a column holding nan, inf or -inf are nan (DuckDB's own STDDEV_SAMP refuses them: out of range).
  - Minimum, Maximum, Median, Percentile and Most common take DuckDB's order, nan the greatest (Percentile between a
    number and nan or inf: nan or inf); two nan cells are one value (DuckDB's count distinct and mode).
  - Count of values and Count distinct count such a cell; Count empty does not.
- A colour scale takes its ends and median from the data's finite numbers only. nan and inf lie past every finite
  number and take the highest colour, -inf the lowest, as a number past a typed end does (TS-16), and as 8a's rules
  put them past typed ends; with no finite number left, each such cell still takes its end's colour (today such a cell
  gets no fill).
The expected totals were worked out by hand and match DuckDB's own sum, avg, median, min, max, max - min, count,
count(DISTINCT), mode and quantile_cont on the same values.

Through the real entry points: the engine's run of a flow file into Send Email (the test SMTP server), its Html and
email read with tests/table_stylizer_output.py; `taskloom validate`; the editor window (the `win` fixture), its rule
editor in Properties. Made-up data from a Python Code block.

What the implementer must give:
- A totals row of any number metric over a column holding nan, inf or -inf: the run succeeds, the Html and the email
  agree, each total as decided above.
- A colour scale: a cell the rules put above the typed highest (inf, nan) takes the highest colour, one they put
  below the typed lowest (-inf) the lowest colour, 2 colours or 3; with ends from the data, as decided above.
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

from tests.table_stylizer_output import python_table, styled, stylizer, stylizer_flow  # noqa: E402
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


def floats(*values, names=("n",)) -> str:
    """A Python Code block's table: float columns `names`, each of `values` (a text: that float, e.g. "nan"; None:
    empty)."""
    items = ", ".join("None" if v is None else f'float("{v}")' if isinstance(v, str) else repr(float(v))
                      for v in values)
    columns = ", ".join(f'"{name}": [{items}]' for name in names)
    schema = ", ".join(f'"{name}": pl.Float64' for name in names)
    return f"table = pl.DataFrame({{{columns}}}, schema={{{schema}}})\n"


def fills_of(cells) -> list:
    return [cell.style.get("background-color") for cell in cells]


# --- totals rows (TS-15) ----------------------------------------------------------------------------------------------

NUMBER_METRICS = ["sum", "average", "median", "minimum", "maximum", "range", "count", "count_distinct", "count_empty",
                  "most_common", "standard_deviation", "variance", "percentile"]
ODD_TEXTS = ("nan", "inf", "-inf")  # how 8a shows such a value, in any number format
ODD = {  # id: (the values of n and c, an empty cell last; each total, in NUMBER_METRICS' order, as n shows it)
    "NaN": ((1, "nan", 10, None),
            ["nan", "nan", "10.00", "1.00", "nan", "nan", "3", "3", "1", "1.00", "nan", "nan", "nan"]),
    "infinity": ((1, "inf", 10, None),
                 ["inf", "inf", "10.00", "1.00", "inf", "inf", "3", "3", "1", "1.00", "nan", "nan", "inf"]),
    "minus infinity": ((1, "-inf", 10, None),
                       ["-inf", "-inf", "1.00", "-inf", "10.00", "inf", "3", "3", "1", "1.00", "nan", "nan", "8.20"]),
    "infinity and minus infinity": ((1, "inf", "-inf", None),
                                    ["nan", "nan", "1.00", "-inf", "inf", "inf", "3", "3", "1", "1.00", "nan", "nan",
                                     "inf"]),
    "NaN twice": (("nan", 1, "nan", None),
                  ["nan", "nan", "nan", "1.00", "nan", "nan", "3", "2", "1", "nan", "nan", "nan", "nan"]),
}
CURRENCY = {"number": {"format": "currency"}}


def in_currency(text: str) -> str:
    """A total of n as c (the same values, in currency) shows it: a count or a value 8a shows as it is unchanged."""
    return text if text in ODD_TEXTS or text.isdigit() else "$" + text


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(ODD))
def test_totals_of_a_column_holding_nan_or_infinity_are_worked_out_as_duckdb_does_and_shown_as_8a_shows_them(
        env, smtp, case):
    """TS-15 with what TS-3's number rules do with the same value (the decisions above): n holds 1, a NaN or an
    infinite float (or both infinities, or NaN twice), 10 and an empty cell; c the same, in currency; a totals row per
    number metric (Percentile at 90). 8a shows such a cell "nan", "inf" or "-inf" in either column, and its rules run
    on it without failing; so the run succeeds, Html and email showing the same table (today several metrics end it
    in a raw decimal.InvalidOperation), and each total is DuckDB's, shown as 8a shows such a value: Sum, Average,
    Range, Standard deviation and Variance as IEEE; Minimum, Maximum, Median, Percentile and Most common in DuckDB's
    order, nan the greatest; such a cell counted as a value, two nan cells as one distinct value."""
    values, expected = ODD[case]
    rows = [{name: {"metric": m, **({"p": 90} if m == "percentile" else {})} for name in ("n", "c")}
            for m in NUMBER_METRICS]
    got = styled(env, smtp, floats(*values, names=("n", "c")), {"columns": {"c": CURRENCY}, "totals_rows": rows})

    for name in ("n", "c"):
        body = [cell.text for cell in got.column(name)][:len(values)]
        assert [t for v, t in zip(values, body) if isinstance(v, str)] == [v for v in values if isinstance(v, str)], (
            f"8a's cells of {name}: {body}")
    totals = got.texts()[len(values):]
    assert dict(zip(NUMBER_METRICS, [n for n, _ in totals])) == dict(zip(NUMBER_METRICS, expected)), totals
    assert [c for _, c in totals] == [in_currency(t) for t in expected], totals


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


FROM_DATA = {  # id: (the values of n, the scale's colours, each cell's fill)
    "2 colours": ((50, "inf", "-inf", "nan", None, 100, 0), [R, G], ["#ae9473", G, R, G, None, G, R]),
    "3 colours": ((50, "inf", "-inf", "nan", None, 100, 0), EXCEL, [Y, G, R, G, None, G, R]),
    "2 colours, no finite number": (("nan", "inf", "-inf", None), [R, G], [G, G, R, None]),
    "3 colours, no finite number": (("nan", "inf", "-inf", None), EXCEL, [G, G, R, None]),
}


@pytest.mark.invariant("TS-16")
@pytest.mark.invariant("TS-3")
@pytest.mark.parametrize("case", list(FROM_DATA))
def test_a_scale_from_the_data_takes_its_ends_from_the_finite_numbers_and_puts_nan_and_infinity_past_them(
        env, smtp, case):
    """TS-16 with its ends and middle from the data (the decisions above): n holds 50, inf, -inf, nan, an empty cell,
    100 and 0. The ends and the median are of the finite numbers only (0, 50 and 100: 50 is the blend halfway, or the
    middle colour), nan and inf lie past every finite number and take the highest colour, -inf the lowest; the empty
    cell none. With no finite number (nan, inf, -inf, empty), each still takes its end's colour (today such a cell
    gets no fill)."""
    values, colours, expected = FROM_DATA[case]
    got = styled(env, smtp, floats(*values), {**NO_STRIPES, "rules": [{"columns": ["n"], "kind": "colour_scale",
                                                                       "colours": colours}]})

    texts = [cell.text for cell in got.column("n")]
    assert fills_of(got.column("n")) == expected, (
        f"the fills of n {texts}: {fills_of(got.column('n'))}, not {expected}")


# --- a whole number past every float, written by hand (FX-5) ---------------------------------------------------------

BIG = 10 ** 400  # (a whole number of 401 digits: Python cannot make it a float)
REFUSED = {  # id: (a setting written by hand as BIG, what the refusal says of it)
    "a letter spacing": ({"table": {"letter_spacing": BIG}}, r"Table: letter_spacing: 10{400} is not a number from 0"),
    "a percentile": ({"totals_rows": [{"n": {"metric": "percentile", "p": BIG}}]},
                     r"Totals rows: row 1, n: p: 10{400} is not a number from 0 to 100"),
}
STYLED = {  # id: (a rule holding BIG, the rows of n, 50, -20 and an empty cell, it fills)
    "above": ({"kind": "above", "a": BIG}, []),
    "below": ({"kind": "below", "a": BIG}, [0, 1]),
    "between": ({"kind": "between", "a": -BIG, "b": BIG}, [0, 1]),
    "equal to": ({"kind": "equal_to", "a": BIG}, []),
    "is one of": ({"kind": "is_one_of", "values": [BIG, 50]}, [0]),
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_a_run_with_a_number_of_401_digits_where_it_is_too_large_is_refused_naming_the_setting(env, smtp, case):
    """A letter spacing or a percentile of 10^400: `taskloom validate` and `taskloom run` refuse it in plain words,
    naming the setting, and no email goes out (it ended both with Python's own OverflowError)."""
    config, says = REFUSED[case]
    path = stylizer_flow(env, floats(1, 2), config)

    for command in ("validate", "run"):
        done = env.taskloom(command, path)
        said = done.stdout + done.stderr
        assert done.returncode != 0 and re.search(says, said), f"{command}: {said[-1500:]}"
        assert not re.search("OverflowError|Traceback", said), f"{command}: {said[-1500:]}"
    assert smtp.messages == []


@pytest.mark.parametrize("case", list(STYLED))
def test_a_rule_holding_a_number_of_401_digits_fills_the_cells_that_meet_it(env, smtp, case):
    """A rule may hold any number: with 10^400 (and -10^400) the run succeeds and fills exactly the cells of n (50,
    -20, an empty cell) that meet the rule."""
    rule, expected = STYLED[case]

    got = styled(env, smtp, floats(50, -20, None), {**NO_STRIPES, "rules": [{"columns": ["n"], "fill": HIGH, **rule}]})

    assert [i for i, fill in enumerate(fills_of(got.column("n"))) if fill == HIGH] == expected


def test_a_colour_scale_typed_from_minus_to_plus_a_number_of_401_digits_blends_between_them(env, smtp):
    """A scale typed from -10^400 to 10^400, red to green: 50 and -20 are at its middle, so each takes the blend
    halfway; the empty cell none."""
    rule = {"columns": ["n"], "kind": "colour_scale", "colours": [R, G], "low": -BIG, "high": BIG}

    got = styled(env, smtp, floats(50, -20, None), {**NO_STRIPES, "rules": [rule]})

    assert fills_of(got.column("n")) == ["#ae9473", "#ae9473", None]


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
