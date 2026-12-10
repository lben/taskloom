"""The Table Stylizer's number and date formats (TS-13): the text each cell shows in the Html the block gives, a rule
testing the number that text shows, and what Validate refuses in a custom format. Through flow files run by the
engine's public run (taskloom.engine.run_flow) and `taskloom validate`; the data are made up by a Python Code block.

What the tests take as given (the contract, notes/stages/stage-08-schema.md, sections 2, 3 and 5):
- A column's format as the flow file writes it: `columns: {name: {number: {format, decimals, rounding, thousands,
  marks, symbol, symbol_at, negatives, negatives_red, percent, date, time, custom, date_custom}}}` with the values
  the contract lists (e.g. format currency, rounding cut, marks "1.234,56", symbol_at after, percent hundred, date
  "8 Dec 2026", date custom with date_custom "{:%d %b %Y}").
- The space of the marks "1 234,56" and before a symbol written after the number is U+00A0; a time is " HH:MM".
- A negative shown red has the colour #c00000 on its cell.
- Percent text: TS-13 writes "95.5 %"; the maintainer is deciding between that and "95.5%" (PERCENT below; a space
  there may be a plain one or U+00A0). A custom format's % is Python's own ("+95.5%").
- Validate's message names the block, Columns and the column, and says why (each case below has the words or the
  piece it must name)."""

import re

import pytest

from taskloom.config import Home
from tests.test_table_stylizer_rules import MARK, Grid, data, fills, marked, refusals, styled, stylizer, texts

PERCENT = "{} %"  # TS-13's "95.5 %" (the open question: "95.5%"); the one place a percent's text is written
NBSP = "\u00a0"
RED_NEGATIVE = "#c00000"


@pytest.fixture
def home(env, monkeypatch) -> Home:
    """The test's own Taskloom home (TASKLOOM_HOME), in this process too."""
    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    return Home(env.home)


def formatted(env, home, values: dict, formats: dict) -> Grid:
    """The Stylizer's table of the columns `values` ({name: [values]}) with each column's number settings
    `formats` ({name: number map}), after a run that succeeded (Validate accepting every format)."""
    return Grid(styled(env, home, data(**values), columns={k: {"number": v} for k, v in formats.items()}))


def dates(columns: dict) -> dict:
    """A data block whose columns hold the dates and times written as Python expressions ({name: [expression]})."""
    block = data()
    block["config"]["code"] = ("import datetime\ntable = pl.DataFrame({"
                               + ", ".join(f"{k!r}: [{', '.join(v)}]" for k, v in columns.items()) + "})\n")
    return block


def shown(grid: Grid, names) -> dict:
    return {name: texts(grid.cells(name)) for name in names}


def as_read(text: str) -> str:
    return text.replace(NBSP, " ")


# --- Number: decimals, thousands and marks ----------------------------------------------------------------------------

NUMBERS = {  # column: (decimals, thousands, marks), its texts of 1234567.891, 1e15 and 1e-7
    "d2_on_en": ((2, True, "1,234.56"), ["1,234,567.89", "1,000,000,000,000,000.00", "0.00"]),
    "d2_on_de": ((2, True, "1.234,56"), ["1.234.567,89", "1.000.000.000.000.000,00", "0,00"]),
    "d2_on_fr": ((2, True, "1 234,56"), [f"1{NBSP}234{NBSP}567,89", NBSP.join(["1", *["000"] * 5]) + ",00", "0,00"]),
    "d2_off_en": ((2, False, "1,234.56"), ["1234567.89", "1000000000000000.00", "0.00"]),
    "d2_off_de": ((2, False, "1.234,56"), ["1234567,89", "1000000000000000,00", "0,00"]),
    "d2_off_fr": ((2, False, "1 234,56"), ["1234567,89", "1000000000000000,00", "0,00"]),
    "d0_on_en": ((0, True, "1,234.56"), ["1,234,568", "1,000,000,000,000,000", "0"]),
    "d0_on_de": ((0, True, "1.234,56"), ["1.234.568", "1.000.000.000.000.000", "0"]),
    "d0_on_fr": ((0, True, "1 234,56"), [f"1{NBSP}234{NBSP}568", NBSP.join(["1", *["000"] * 5]), "0"]),
    "d0_off_en": ((0, False, "1,234.56"), ["1234568", "1000000000000000", "0"]),
    "d0_off_de": ((0, False, "1.234,56"), ["1234568", "1000000000000000", "0"]),
    "d0_off_fr": ((0, False, "1 234,56"), ["1234568", "1000000000000000", "0"]),
}


@pytest.mark.invariant("TS-13")
def test_a_number_shows_with_its_decimals_thousands_separator_and_marks(env, home):
    """Combinations row 5 (TS-13 Number: decimals, thousands separator on or off, marks 1,234.56, 1.234,56 or
    1 234,56): 1234567.891, 1e15 and 1e-7 at 0 and 2 decimals, thousands on and off, in each mark style."""
    values = {name: [1234567.891, 1e15, 1e-7] for name in NUMBERS}
    formats = {name: {"format": "number", "decimals": d, "thousands": on, "marks": marks}
               for name, ((d, on, marks), _) in NUMBERS.items()}
    grid = formatted(env, home, values, formats)
    assert shown(grid, NUMBERS) == {name: want for name, (_, want) in NUMBERS.items()}


@pytest.mark.invariant("TS-13")
def test_rounding_and_cutting_work_on_the_number_as_written(env, home):
    """Combinations row 5 (TS-13: rounded, as Excel, the default, or cut; on the number as written, so 2.675 rounds to
    2.68, 1.13 cut stays 1.13, and {:.2f} shows 0.125 as 0.13, where Python shows 2.67 and 0.12): 2.675, 1.13, 0.125
    and -0.125 at 2 decimals rounded (half away from zero), cut (towards zero) and with the custom {:.2f}."""
    values = {name: [2.675, 1.13, 0.125, -0.125] for name in ("rounded", "cut", "custom")}
    grid = formatted(env, home, values, {"rounded": {"format": "number", "decimals": 2},
                                         "cut": {"format": "number", "decimals": 2, "rounding": "cut"},
                                         "custom": {"format": "custom", "custom": "{:.2f}"}})
    assert shown(grid, values) == {"rounded": ["2.68", "1.13", "0.13", "-0.13"],
                                   "cut": ["2.67", "1.13", "0.12", "-0.12"],
                                   "custom": ["2.68", "1.13", "0.13", "-0.13"]}


@pytest.mark.invariant("TS-13")
def test_a_percent_shows_a_fraction_or_a_value_already_from_0_to_100(env, home):
    """Combinations row 5 (TS-13 Percent: from 0 to 1, 0.955 shows 95.5 %, or values already 0 to 100): 0.5 and 0.955
    as fractions and 50 and 95.5 as hundreds, with 1 decimal: 50.0 % and 95.5 %."""
    grid = formatted(env, home, {"fraction": [0.5, 0.955], "hundred": [50.0, 95.5]},
                     {"fraction": {"format": "percent", "decimals": 1},
                      "hundred": {"format": "percent", "decimals": 1, "percent": "hundred"}})
    want = [PERCENT.format("50.0"), PERCENT.format("95.5")]
    got = shown(grid, ("fraction", "hundred"))
    assert {k: [as_read(t) for t in v] for k, v in got.items()} == {"fraction": want, "hundred": want}, got


@pytest.mark.invariant("TS-13")
def test_a_currency_has_its_symbol_before_or_after_and_its_negatives_in_brackets_and_red_when_ticked(env, home):
    """Combinations row 5 (TS-13 Currency: a symbol before or after the number; negatives as -1,234.10 or (1,234.10),
    with an "in red" tick): $ before with negatives in brackets and red; € after with a minus and not red."""
    grid = formatted(env, home, {"usd": [1234.1, -1234.1], "eur": [1234.1, -1234.1]},
                     {"usd": {"format": "currency", "decimals": 2, "symbol": "$", "symbol_at": "before",
                              "negatives": "brackets", "negatives_red": True},
                      "eur": {"format": "currency", "decimals": 2, "symbol": "€", "symbol_at": "after"}})
    usd, eur = grid.cells("usd"), grid.cells("eur")
    assert texts(usd)[0] == "$1,234.10", texts(usd)
    assert re.fullmatch(r"\(\$1,234\.10\)|\$\(1,234\.10\)", texts(usd)[1]), texts(usd)
    assert texts(eur) == [f"1,234.10{NBSP}€", f"-1,234.10{NBSP}€"], texts(eur)
    colours = [c["style"].get("color") for c in usd + eur]
    assert [c == RED_NEGATIVE for c in colours] == [False, True, False, False], (
        f"only the negative with the tick is red ({RED_NEGATIVE}): {colours}")


@pytest.mark.invariant("TS-13")
def test_a_currency_negative_that_shows_as_zero_is_neither_in_brackets_nor_red(env, home):
    """TS-13 (Currency: negatives in brackets, with an "in red" tick; rounding on the number as written): with
    brackets and red ticked, -0.004 at 2 decimals shows $0.00, without brackets and not red (the shown number is not
    negative); -1.5 shows in brackets and red."""
    grid = formatted(env, home, {"usd": [-0.004, -1.5]},
                     {"usd": {"format": "currency", "decimals": 2, "symbol": "$", "symbol_at": "before",
                              "negatives": "brackets", "negatives_red": True}})
    usd = grid.cells("usd")
    assert texts(usd)[0] == "$0.00", texts(usd)
    assert re.fullmatch(r"\(\$1\.50\)|\$\(1\.50\)", texts(usd)[1]), texts(usd)
    colours = [c["style"].get("color") for c in usd]
    assert [c == RED_NEGATIVE for c in colours] == [False, True], (
        f"only the negative shown as one is red ({RED_NEGATIVE}): {colours}")


DATES = {"2026-12-08": "2026-12-08", "08/12/2026": "08/12/2026", "12/08/2026": "12/08/2026",
         "8 Dec 2026": "8 Dec 2026", "Dec 8, 2026": "Dec 8, 2026"}


@pytest.mark.invariant("TS-13")
def test_a_date_shows_in_each_format_with_or_without_its_time(env, home):
    """Combinations row 5 (TS-13 Dates: 2026-12-08, 08/12/2026, 12/08/2026, 8 Dec 2026 or Dec 8, 2026, with or without
    the time): a time of 8 December 2026 at 14:05 in each format, with and without the time; a date in each."""
    values, formats, want = {}, {}, {}
    for i, (name, text) in enumerate(DATES.items()):
        for time in (False, True):
            column = f"at_{i}_{'time' if time else 'day'}"
            values[column] = ["datetime.datetime(2026, 12, 8, 14, 5)"]
            formats[column] = {"format": "date", "date": name, "time": time}
            want[column] = [text + (" 14:05" if time else "")]
        values[f"day_{i}"] = ["datetime.date(2026, 12, 8)"]
        formats[f"day_{i}"] = {"format": "date", "date": name}
        want[f"day_{i}"] = [text]
    grid = Grid(styled(env, home, dates(values), columns={k: {"number": v} for k, v in formats.items()}))
    assert shown(grid, want) == want


CUSTOM = {  # column: (format, its values, their texts), from TS-13 and combinations row 5
    "kg": ({"custom": "{:,.2f} kg"}, [1234.5], ["1,234.50 kg"]),
    "usd": ({"custom": "USD {:,.0f}"}, [1234.5], ["USD 1,235"]),
    "share": ({"custom": "{:+.1%}"}, [0.955], ["+95.5%"]),
    "sci": ({"custom": "{:.2e}"}, [1e15, 1e-7], ["1.00e+15", "1.00e-07"]),
    "whole": ({"custom": "{:,d}"}, [3.7], ["4"]),
    "whole_cut": ({"custom": "{:,d}", "rounding": "cut"}, [3.7], ["3"]),
    "two": ({"custom": "{:.2f}"}, [2.675, 0.125], ["2.68", "0.13"]),
    "capital": ({"custom": "{:.1F}"}, [2.25], ["2.3"]),
    "no_type": ({"custom": "{:,}"}, [1234.5], ["1,234.5"]),
    "braces": ({"custom": "{{{:.1f}}}"}, [2.5], ["{2.5}"]),
}


@pytest.mark.invariant("TS-13")
def test_a_custom_number_format_is_written_as_in_python_with_text_around_its_field(env, home):
    """Combinations row 5 (TS-13 Custom: one {:...} field with text around it, of type f, e, g, % or d (capitals too)
    or none; d first rounds to a whole number; rounding on the number as written): {:,.2f} kg, USD {:,.0f} on 1234.5
    (USD 1,235), {:+.1%} on 0.955 (+95.5%), {:.2e} on 1e15 and 1e-7, {:,d} on 3.7 (4; cut 3), {:.2f} on 2.675 (2.68)
    and 0.125 (0.13), a capital F, no type, and braces written twice. Validate accepts each (the run starts)."""
    rows = max(len(v) for _, v, _ in CUSTOM.values())
    values = {k: (v * rows)[:rows] for k, (_, v, _) in CUSTOM.items()}
    grid = formatted(env, home, values, {k: {"format": "custom", **f} for k, (f, _, _) in CUSTOM.items()})
    assert {k: v[:len(CUSTOM[k][2])] for k, v in shown(grid, CUSTOM).items()} == {
        k: want for k, (_, _, want) in CUSTOM.items()}


NO_PRECISION = {  # column: (format, its value, its text): Python's 6 decimals (f, e, %) or 6 digits (g)
    "kg": ("{:f} kg", 2.5, "2.500000 kg"),
    "general": ("{:g}", 1234567.0, "1.23457e+06"),
    "sci": ("{:e}", 2.5, "2.500000e+00"),
    "share": ("{:%}", 0.5, "50.000000%"),
    "half_f": ("{:f}", 5e-07, "0.000001"),
    "half_g": ("{:g}", 1234565.0, "1.23457e+06"),
}


@pytest.mark.invariant("TS-13")
def test_a_custom_number_format_without_a_precision_is_written_as_in_python(env, home):
    """TS-13 (Custom: written as in Python; rounding on the number as written): with no precision, f, e and % give
    Python's 6 decimals and g its 6 significant digits: {:f} kg on 2.5 (2.500000 kg), {:g} on 1234567.0
    (1.23457e+06), {:e} on 2.5 (2.500000e+00), {:%} on 0.5 (50.000000%); rounded half up on the number as written,
    {:f} on 5e-07 (0.000001) and {:g} on 1234565.0 (1.23457e+06), where Python shows 0.000000 and 1.23456e+06."""
    grid = formatted(env, home, {k: [v] for k, (_, v, _) in NO_PRECISION.items()},
                     {k: {"format": "custom", "custom": f} for k, (f, _, _) in NO_PRECISION.items()})
    assert shown(grid, NO_PRECISION) == {k: [want] for k, (_, _, want) in NO_PRECISION.items()}


# (a custom format, values on which rounding half up on the number as written and Python's own rounding of the binary
# number agree: no digit dropped is a 5 that ends the number, so Python's text is the one TS-13 promises)
AS_PYTHON = [
    ("{:.2e}", [0.0, 100.0, 1234.0, -1234.0, 0.000123]), ("{:.2e}", [0, 100]),  # (and in a column of whole numbers)
    ("{:10.2e}", [100.0, 0.0, -1234.0]), ("{:010.2e}", [100.0, -1234.0]), ("{:+.2e}", [0.0, 100.0]),
    ("{:e}", [0.0, 100.0, 1234.0]), ("{:.3E}", [1234.0, 0.0]), ("{:.0e}", [0.0, 100.0, 1234.0]),
    ("{:g}", [100.0, 0.0, 1234.0, 1e20, 0.5, 0.000123]), ("{:g}", [100, 0]), ("{:,g}", [1234.0, 100.0]),
    ("{:10g}", [100.0, 0.0]), ("{:010g}", [100.0]), ("{:+g}", [100.0]), ("{:.2g}", [100.0, 0.0, 1234.0, 0.5]),
    ("{:.3g}", [1.0, 10.0, 1234.0, 0.0, 0.25]), ("{:G}", [1e20, 100.0]),
    ("{:}", [1e20, 100.0, 0.5, 1234.5, 0.0]), ("{:10}", [1e20, 100.0]), ("{:+}", [100.0, 1e20]), ("{:,}", [1234.5]),
    ("{:.3}", [1234.0, 100.0, 0.5, 2.5, 0.0, -100.0]), ("{:.0}", [0.0, 100.0, 1234.0]), ("{:10.3}", [1234.0]),
    ("{:f}", [0.0, 100.0, 1234.0]), ("{:.2f}", [0.0, 1234.5678, -100.0]), ("{:10.2f}", [100.0, -1234.5]),
    ("{:010.2f}", [-1234.5]), ("{:+.1f}", [100.0, 0.0]), ("{:,.2f}", [1234567.0]), ("{:.0f}", [100.0, 1234.0]),
    ("{:.1f}", [0]),
    ("{:%}", [0.5, 0.0]), ("{:.1%}", [0.25, 0.0, 1.0]), ("{:+.0%}", [0.5]), ("{:10.1%}", [0.25]),
    ("{:010.1%}", [0.25]),
    ("{:d}", [0.0, 100.0, 1234.0]), ("{:,d}", [1234.0]), ("{:+d}", [100.0]), ("{:10d}", [100.0]),
    ("{:010d}", [-100.0]),
]


@pytest.mark.invariant("TS-13")
def test_a_custom_number_format_gives_pythons_own_text_where_no_rounding_tie_is_in_question(env, home):
    """TS-13 (Custom: a number format written as in Python; rounding on the number as written): on values where
    rounding half up on the number as written and Python's rounding of the binary number agree, each custom format
    gives the text Python's own format gives, for each type (f, e, g, %, d, capitals, none), with and without a
    precision, a width, a sign and zero padding: {:.2e} on 0.0 and on 0 gives 0.00e+00, {:10.2e} on 100.0 is 10
    characters wide, {:g} on 100.0 gives 100 and {:.3} on 1234.0 gives 1.23e+03, as Python writes them. (Where they
    do not agree, 2.675 and 0.125 at 2 decimals, the tests above hold: half up, as written.)"""
    assert "{:.2e}".format(0.0) == "{:.2e}".format(0) == "0.00e+00" and len("{:10.2e}".format(100.0)) == 10
    assert "{:g}".format(100.0) == "100" and "{:.3}".format(1234.0) == "1.23e+03"  # (the cases found, as Python has)
    rows = max(len(values) for _, values in AS_PYTHON)
    names = [f"c{i}" for i in range(len(AS_PYTHON))]
    grid = formatted(env, home, {n: (values * rows)[:rows] for n, (_, values) in zip(names, AS_PYTHON)},
                     {n: {"format": "custom", "custom": spec} for n, (spec, _) in zip(names, AS_PYTHON)})

    wrong = []
    for name, (spec, values) in zip(names, AS_PYTHON):
        python = [spec.format(int(v) if spec.endswith("d}") else v) for v in values]
        written = texts(grid.cells(name))[:len(values)]
        wrong += [f"{spec} on {v!r}: {got!r}, Python gives {want!r}" for v, got, want in zip(values, written, python)
                  if got != want]
    assert not wrong, "\n".join(wrong)


# (a custom format with Python's # (its alternate form), and values: whole numbers, a column of ints, or floats; none
# where rounding half up on the number as written and Python's rounding of the binary number differ)
ALTERNATE = [
    ("{:#}", [5, 0, 1234, -7]), ("{:#} u", [5, 0]), ("{:#,}", [1234, 5]), ("{:#10}", [5, -7]), ("{:#010}", [5, -7]),
    ("{:+#}", [5, 0]), ("{:#d}", [5, 0]), ("{:#,d}", [1234]), ("{:#f}", [5]), ("{:#.2f}", [5, 0]),
    ("{:#.0f}", [5, 1234]), ("{:#e}", [5]), ("{:#.0e}", [100]), ("{:#g}", [100, 0]), ("{:#.0%}", [1]),
    ("{:#}", [2.5, 5.0, 0.0, 1e20]), ("{:#} u", [2.5, 5.0]), ("{:#,}", [1234.5]), ("{:#10}", [2.5]),
    ("{:+#}", [2.5, 0.0]), ("{:#.3}", [1234.0, 100.0, 2.5]), ("{:#.0}", [100.0, 5.0]), ("{:#f}", [2.5]),
    ("{:#.0f}", [5.0, 100.0]), ("{:#.2f}", [2.5, -7.0]), ("{:#e}", [2.5]), ("{:#.0e}", [100.0, 0.0]),
    ("{:#g}", [100.0, 2.5]), ("{:#.3g}", [1234.0, 0.25]), ("{:#.0g}", [100.0]), ("{:#%}", [0.5]),
    ("{:#.0%}", [0.5]), ("{:#E}", [2.5]), ("{:#G}", [100.0]), ("{:#F}", [2.5]),
]


@pytest.mark.invariant("TS-13")
def test_a_custom_number_format_with_pythons_hash_gives_pythons_own_text_on_whole_numbers_and_floats(env, home):
    """TS-13 (Custom: a number format written as in Python): Python's # (alternate form) with no type, with a type
    (d, f, e, g, %, capitals) and with text, a width, zero padding, a sign or a thousands separator, on a column of
    whole numbers and on a column of floats, gives the text Python's own format gives: {:#} u on 5 and 0 gives "5 u"
    and "0 u" (an int has no decimal point to keep), on 2.5 "2.5 u"; {:#.0f} on 5 gives "5." and {:#g} on 100 gives
    "100.000", as Python writes them. Validate accepts each (the run starts)."""
    assert "{:#} u".format(5) == "5 u" and "{:#.0f}".format(5) == "5." and "{:#g}".format(100) == "100.000"
    rows = max(len(values) for _, values in ALTERNATE)
    names = [f"c{i}" for i in range(len(ALTERNATE))]
    grid = formatted(env, home, {n: (values * rows)[:rows] for n, (_, values) in zip(names, ALTERNATE)},
                     {n: {"format": "custom", "custom": spec} for n, (spec, _) in zip(names, ALTERNATE)})

    wrong = []
    for name, (spec, values) in zip(names, ALTERNATE):
        written = texts(grid.cells(name))[:len(values)]
        wrong += [f"{spec} on {v!r}: {got!r}, Python gives {spec.format(v)!r}" for v, got in zip(values, written)
                  if got != spec.format(v)]
    assert not wrong, "\n".join(wrong)


CUSTOM_DATES = {  # column: (date_custom, the value as a Python expression, its text)
    "with_time": ("{:%d %b %Y, %H:%M}", "datetime.datetime(2026, 12, 8, 14, 5)", "08 Dec 2026, 14:05"),
    "without_time": ("{:%d %b %Y}", "datetime.date(2026, 12, 8)", "08 Dec 2026"),
    "percent_sign": ("{:%Y-%m-%d is 100%%}", "datetime.date(2026, 12, 8)", "2026-12-08 is 100%"),
    "every_code": ("{:%A %a %B %b %y %I %p %j %S %m}", "datetime.datetime(2026, 12, 8, 14, 5, 9)",
                   "Tuesday Tue December Dec 26 02 PM 342 09 12"),
    "text_around": ("on {:%d/%m}!", "datetime.date(2026, 12, 8)", "on 08/12!"),
}


@pytest.mark.invariant("TS-13")
def test_a_custom_date_format_uses_pythons_date_codes_with_english_names(env, home):
    """Combinations row 5 (TS-13: a custom date format as in Python, {:%d %b %Y, %H:%M}, with the codes %Y %y %m %d %H
    %I %M %S %p %B %b %A %a %j %%, names in English): with and without a time, %%, every code and text around."""
    values = {k: [expr] for k, (_, expr, _) in CUSTOM_DATES.items()}
    formats = {k: {"format": "date", "date": "custom", "date_custom": f} for k, (f, _, _) in CUSTOM_DATES.items()}
    grid = Grid(styled(env, home, dates(values), columns={k: {"number": v} for k, v in formats.items()}))
    assert shown(grid, CUSTOM_DATES) == {k: [text] for k, (_, _, text) in CUSTOM_DATES.items()}


@pytest.mark.invariant("TS-13")
def test_text_in_a_number_formatted_column_shows_as_it_is(env, home):
    """Combinations row 5 (contract 2: a text value in a number-formatted column shows as is): a column that arrived
    as text, "n/a", "12.5" and "1234.5", formatted as Number with 2 decimals and as Currency with $: shown as typed,
    while a number column with the same Currency shows formatted (so the format is in force)."""
    typed = ["n/a", "12.5", "1234.5"]
    grid = formatted(env, home, {"number": typed, "money": typed, "amount": [1.0, 12.5, 1234.5]},
                     {"number": {"format": "number", "decimals": 2},
                      **{k: {"format": "currency", "symbol": "$"} for k in ("money", "amount")}})
    assert shown(grid, ("number", "money", "amount")) == {"number": typed, "money": typed,
                                                         "amount": ["$1.00", "$12.50", "$1,234.50"]}


# --- a rule on a formatted column tests the number its text shows -------------------------------------------------------

SHOWN_RULES = {  # column: (its format, row 1's value (whose text shows the rule's number), row 2's, the rule's number)
    "cut": ({"format": "number", "decimals": 2, "rounding": "cut"}, 80.009, 81.0, 80),
    "fraction": ({"format": "percent", "decimals": 1}, 0.95549, 0.5, 0.955),
    "kg": ({"format": "custom", "custom": "{:,.2f} kg"}, 2.675, 1.0, 2.68),
    "whole": ({"format": "custom", "custom": "{:,d}"}, 3.7, 5.2, 4),
    "sci": ({"format": "custom", "custom": "{:.2e}"}, 1234.5, 1.0, 1230),
    "share": ({"format": "custom", "custom": "{:+.1%}"}, 0.9549, 0.5, 0.955),
}


@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-3")
def test_a_rule_on_a_formatted_column_tests_the_number_its_text_shows(env, home):
    """Combinations row 5 (TS-13: rules use the number the text shows; TS-3: a rule tests a number as shown): an
    "equal to" rule on each column, with the number row 1's text shows and its stored value does not: 80.009 cut
    (80.00), 0.95549 as a percent (95.5 %: 0.955), 2.675 as {:,.2f} kg (2.68), 3.7 as {:,d} (4), 1234.5 as {:.2e}
    (1.23e+03: 1230) and 0.9549 as {:+.1%} (+95.5%: 0.955). Row 1's cells are filled, row 2's not."""
    values = {k: [one, two] for k, (_, one, two, _) in SHOWN_RULES.items()}
    rules = [{"columns": [k], "kind": "equal_to", "a": a, "fill": MARK} for k, (_, _, _, a) in SHOWN_RULES.items()]
    grid = Grid(styled(env, home, data(**values), rules=rules,
                       columns={k: {"number": f} for k, (f, _, _, _) in SHOWN_RULES.items()}))
    assert {k: marked(grid.cells(k)) for k in SHOWN_RULES} == {k: [1] for k in SHOWN_RULES}, (
        {k: list(zip(texts(grid.cells(k)), fills(grid.cells(k)))) for k in SHOWN_RULES})


# --- Validate: custom formats it refuses ----------------------------------------------------------------------------------

REFUSED_NUMBERS = {  # the custom format, what the message must have to say why
    "a name in the field": ("{0.x}", r"\bname|\bindex|\battribute"),
    "a conversion": ("{!r}", r"conversion|\bconvert"),
    "the type n": ("{:n}", r"'n'|\btype\b"),
    "the type c": ("{:c}", r"'c'|\btype\b"),
    "the type x": ("{:x}", r"'x'|\btype\b"),
    "two fields": ("{:.1f} of {:.1f}", r"\bone\b|\btwo\b|\b2\b|more than|fields"),
    "no field": ("kg", r"field"),
    "an unpaired brace": ("{:.2f} }", r"brace|single|unmatched|unpaired|\{\{|\}\}"),
    "z with the type d": ("{:zd}", r"\bz\b|zero"),
}


@pytest.mark.invariant("TS-13")
@pytest.mark.parametrize("case", list(REFUSED_NUMBERS))
def test_validate_refuses_a_custom_number_format_saying_why(env, case):
    """Combinations row 5 (TS-13: Validate accepts one field with no name and no ! conversion, of type f, e, g, % or d
    or none, and refuses the rest, saying why): {0.x}, {!r}, {:n}, {:c}, {:x}, two fields, no field, an unpaired
    brace and z with d (Python refuses z for whole numbers) are each refused, the message naming the block, Columns,
    the column and why."""
    text, why = REFUSED_NUMBERS[case]
    refused(env, {"format": "custom", "custom": text}, why)


REFUSED_DATES = {"%-d": "{:%-d %b}", "%c": "{:%c}", "%x": "{:%x}", "%X": "{:%X}", "%Z": "{:%H:%M %Z}",
                 "%#d": "{:%#d %b}"}


@pytest.mark.invariant("TS-13")
@pytest.mark.parametrize("code", list(REFUSED_DATES))
def test_validate_refuses_a_date_code_that_differs_between_systems_saying_why(env, code):
    """Combinations row 5 (TS-13: only the codes that give the same text on Windows, Linux and macOS; %-d, %c, %x,
    %X, %Z are refused, saying why; the contract adds %#d): each refused, the message naming the block, Columns, the
    column and the code."""
    why = r"windows|linux|mac|system|allowed|offered|only|codes?\b|supported|not one of"
    refused(env, {"format": "date", "date": "custom", "date_custom": REFUSED_DATES[code]}, why, named=code)


def refused(env, number: dict, why: str, named: str = ""):
    """Validate refuses a flow whose column `when` has these number settings: a message names the block, Columns
    and the column, then says why (`why`, a pattern) and has `named`."""
    lines = refusals(env, {"data": data(when=[1.0]), "stylize": stylizer(columns={"when": {"number": number}})},
                     ["data.table -> stylize.table"])
    found = [line.split("when", 1)[1] for line in lines if "stylize" in line and "Columns" in line and "when" in line]
    assert any(re.search(why, rest, re.I) and named in rest for rest in found), lines
