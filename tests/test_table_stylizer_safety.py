"""The Table Stylizer's safety (docs/promises/table-stylizer.yaml: TS-6; rows 14 and 17 of "Combinations and edge
values, 0.46.0"): a setting's value never becomes HTML or extra CSS, Validate refuses any value off its list naming
the setting (stage 8a's contract, stage-08-schema.md, section 3: `<block id>: <setting label>: <where>: <why>`), a
flow with such a value cannot run, and every text shows as text. Through Validate (flow.validate, as `taskloom
validate` and the editor call it), a flow file run as `taskloom run` runs it (in this process, and once as the
command), the Html the block gives and the email Send Email sends with it (a local mail server).

What the tests take as given: past `<setting label>: ` (and the column's data name, for a column's setting) the
wording of `<where>` (a key "by its form wording") is not settled, so only the label, the column and the value refused
are checked; a currency without decimals set shows 2, with thousands separators, the symbol before with no space."""

import datetime
import math

import pytest

from tests.table_stylizer_output import (STYLIZE, assert_on_the_fixed_list, python_table, run_here, styled, stylizer,
                                         stylizer_flow, write_flow)

BASIC = 'table = pl.DataFrame({"Region": ["north east", "South"], "Stores": [1234, 2]})'
BLACK = {"width": 1, "style": "solid", "color": "#000000"}


def problems(env, settings: dict, **top) -> list[str]:
    """Validate's errors for the flow file of a table into a Stylizer set as `settings` (`top`: the file's other
    keys, e.g. params)."""
    from taskloom.config import Home
    from taskloom.flow import load_flow, validate
    from taskloom.registry import discover

    path = write_flow(env.root / "check.yaml", {"data": python_table(BASIC), STYLIZE: stylizer(settings)},
                      ["data.table -> stylize.table"], **top)
    errors, _ = validate(load_flow(path), discover(None), Home(env.home))
    return errors


# id: (the settings, what the error starts with, a text it holds: the value refused, as typed)
REFUSED = {
    "a colour that closes the style and opens a script": (
        {"table": {"color": "red;}</style><script>alert(1)</script>"}}, "Table: ", "red;}</style><script>"),
    "a colour of three digits": ({"header": {"fill": "#fff"}}, "Header: ", "#fff"),
    "a colour in capitals of three digits": ({"body": {"color": "#FFF"}}, "Body: ", "#FFF"),
    "a colour as rgb()": ({"body": {"color": "rgb(255, 0, 0)"}}, "Body: ", "rgb(255, 0, 0)"),
    "a colour by name": ({"columns": {"Stores": {"fill": "navy"}}}, "Columns: Stores: ", "navy"),
    "a colour with a letter past f": ({"stripes": {"fill": "#12345g"}}, "Stripes: ", "#12345g"),
    "a border's colour of five digits": (
        {"table": {"border": {**BLACK, "color": "#00000"}}}, "Table: ", "#00000"),
    "a rule's fill by name": (
        {"rules": [{"columns": ["Stores"], "kind": "above", "a": 1, "fill": "red"}]}, "Rules: rule 1 (above)", "red"),
    "a font with a quote": ({"table": {"font": "Arial', sans-serif"}}, "Table: ", "Arial', sans-serif"),
    "a font with a double quote": ({"table": {"font": 'Arial", serif'}}, "Table: ", 'Arial", serif'),
    "a font with <": ({"header": {"font": "Arial<x>"}}, "Header: ", "Arial<x>"),
    "a font with ;": ({"body": {"font": "Arial; color: red"}}, "Body: ", "Arial; color: red"),
    "system-ui": ({"table": {"font": "system-ui"}}, "Table: ", "system-ui"),
    "ui-monospace in capitals": ({"columns": {"Stores": {"font": "UI-Monospace"}}}, "Columns: Stores: ",
                                 "UI-Monospace"),
    "a font of 41 letters": ({"table": {"font": "A" * 41}}, "Table: ", "A" * 41),
    "a negative padding": ({"table": {"padding_top": -1}}, "Table: ", "-1"),
    "a huge padding": ({"body": {"padding_left": 10000}}, "Body: ", "10000"),
    "a padding of 51": ({"header": {"padding_bottom": 51}}, "Header: ", "51"),
    "a border of 9 px": ({"table": {"border": {**BLACK, "width": 9}}}, "Table: ", "9"),
    "a side's border of -1 px": ({"header": {"border_top": {**BLACK, "width": -1}}}, "Header: ", "-1"),
    "a column width of 0": ({"columns": {"Stores": {"width": 0}}}, "Columns: Stores: ", "0"),
    "a column width of 2001": ({"columns": {"Stores": {"width": 2001}}}, "Columns: Stores: ", "2001"),
    "a size of 5": ({"table": {"size": 5}}, "Table: ", "5"),
    "a size of 73": ({"body": {"size": 73}}, "Body: ", "73"),
    "a size as true": ({"table": {"size": True}}, "Table: ", ""),
    "a size as NaN": ({"table": {"size": math.nan}}, "Table: ", ""),
    "a size as infinity": ({"table": {"size": math.inf}}, "Table: ", ""),
    "a size with its unit": ({"table": {"size": "15px"}}, "Table: ", "15px"),
    "a letter spacing of 21": ({"header": {"letter_spacing": 21}}, "Header: ", "21"),
    "a line height of 101": ({"body": {"line_height": 101}}, "Body: ", "101"),
    "a line height of 7": ({"body": {"line_height": 7}}, "Body: ", "7"),
    "a border style not offered": ({"table": {"border": {**BLACK, "style": "groove"}}}, "Table: ", "groove"),
    "an alignment not offered": ({"columns": {"Stores": {"align": "justify"}}}, "Columns: Stores: ", "justify"),
    "a vertical alignment not offered": ({"body": {"valign": "baseline"}}, "Body: ", "baseline"),
    "a border pattern not offered": ({"table": {"borders": "all"}}, "Table: ", "all"),
    "a table width not offered": ({"table": {"width": "auto"}}, "Table: ", "auto"),
    "a position not offered": ({"table": {"position": "right"}}, "Table: ", "right"),
    "a case not offered": ({"header": {"case": "title"}}, "Header: ", "title"),
    "a line not offered": ({"body": {"line": "overline"}}, "Body: ", "overline"),
    "a wrap not offered": ({"columns": {"Region": {"wrap": "nowrap"}}}, "Columns: Region: ", "nowrap"),
    "a fill for the stripes not a colour": ({"stripes": {"fill": "transparent"}}, "Stripes: ", "transparent"),
    "an unknown setting for the table": ({"table": {"colour": "#000000"}}, "Table: ", "unknown setting 'colour'"),
    "an unknown setting for a column": (
        {"columns": {"Stores": {"background": "#000000"}}}, "Columns: Stores: ", "unknown setting 'background'"),
    "a header row's width (the table's only)": ({"header": {"width": "full"}}, "Header: ", "width"),
    "a column's padding above (the levels' only)": ({"columns": {"Stores": {"padding_top": 4}}}, "Columns: Stores: ",
                                                    "padding_top"),
    "a currency symbol of 9 characters": (
        {"columns": {"Stores": {"number": {"format": "currency", "symbol": "123456789"}}}}, "Columns: Stores: ",
        "123456789"),
    "a date format with <b>, not offered": (
        {"columns": {"Stores": {"number": {"format": "date", "date": "<b>%Y</b>"}}}}, "Columns: Stores: ",
        "<b>%Y</b>"),
    "a custom number reaching into Python": (
        {"columns": {"Stores": {"number": {"format": "custom", "custom": "{0.__class__}"}}}}, "Columns: Stores: ",
        "{0.__class__}"),
    "the order naming a column twice": ({"order": ["Stores", "Region", "Stores"]}, "Order: ", "Stores"),
    "only the first 0 rows": ({"first_rows": 0}, "Only the first N rows: ", ""),
    "a column's settings under a name that is not a text": ({"columns": {1: {"bold": True}}}, "Columns: ", "1"),
}


@pytest.mark.invariant("TS-6")
@pytest.mark.parametrize("settings, label, refused", list(REFUSED.values()), ids=list(REFUSED))
def test_validate_refuses_a_value_off_its_list_naming_the_setting(env, settings, label, refused):
    """TS-6 (a setting's value never becomes HTML or extra CSS: a colour is #rrggbb, a size a number within its range,
    a font from the list or a name of letters, digits, spaces and hyphens, not system-ui; a date or number format one
    offered or a custom one TS-13 accepts; Validate refuses any other value and names the setting) and row 14 (typed
    values: colour red;}</style><script>; a font with a quote, < and ;; system-ui; negative and huge padding; border
    9 px; width 0; a date format with <b>; custom {0.__class__}): Validate gives an error naming the Stylizer, the
    setting (and the column, or the rule by number and kind) and the value refused."""
    errors = problems(env, settings)

    mine = [e for e in errors if e.startswith(f"{STYLIZE}: {label}")]
    assert mine, f"no error starting {STYLIZE + ': ' + label!r}: {errors}"
    assert any(refused in e for e in mine), f"no error holding {refused!r}: {mine}"


@pytest.mark.invariant("TS-6")
def test_validate_refuses_a_placeholder_in_only_the_first_n_rows_which_takes_none(env):
    """TS-6 (Validate refuses any value off its list, naming the setting) and the contract's decision h (no
    placeholders in the Stylizer's settings): first_rows "{{n}}", with the flow parameter n set to 2: Validate gives an
    error naming the Stylizer and "Only the first N rows" (so the run never reads "{{n}}" as a number of rows)."""
    errors = problems(env, {"first_rows": "{{n}}"}, params={"n": {"type": "int", "value": 2}})

    label = f"{STYLIZE}: Only the first N rows"
    assert any(e.startswith(label) for e in errors), f"no error starting {label!r}: {errors}"


RULE = {"columns": ["Stores"], "kind": "above", "a": 1}
SCALE = {"columns": ["Stores"], "kind": "colour_scale", "colours": ["#000000", "#ffffff", "#ff0000"]}
# id: (the settings, holding true where Validate takes no true (null for a name: a flow file's name true is a text),
#      what each error starts with)
TRUE = {
    "a whole number": ({"table": {"padding_top": True}}, "Table: padding_top: true is not a whole number from 0 to 50"),
    "a number": ({"table": {"letter_spacing": True}},
                 "Table: letter_spacing: true is not a number from 0 to 20 with at most one decimal"),
    "a colour": ({"table": {"color": True}}, "Table: color: true is not a colour: write #rrggbb"),
    "a fill": ({"header": {"fill": True}}, "Header: fill: true is not a colour: write #rrggbb or none"),
    "a font": ({"table": {"font": True}}, "Table: font: true is not a font from the list ("),
    "a choice": ({"table": {"borders": True}}, "Table: borders: true is not one of grid, rows, outside, none"),
    "a border": ({"table": {"border": True}}, "Table: border: true is not a map of settings"),
    "a setting's name": ({"table": {None: 5}}, "Table: unknown setting null"),
    "the columns": ({"columns": True}, "Columns: true is not a map of the columns' names to their settings"),
    "a column's name": ({"columns": {None: {"bold": 1}}},
                        "Columns: null is not a column name: write it as a text", "Columns: null: bold: 1 is not true"),
    "a header text": ({"columns": {"Stores": {"header": True}}}, "Columns: Stores: header: true is not a text"),
    "a custom format": ({"columns": {"Stores": {"number": {"format": "custom", "custom": True}}}},
                        "Columns: Stores: number: custom: true is not a text"),
    "the order": ({"order": True}, "Order: true is not a list of column names"),
    "the rules": ({"rules": True}, "Rules: true is not a list of rules"),
    "a rule": ({"rules": [True]}, "Rules: rule 1: true is not a map of settings"),
    "a rule's columns": ({"rules": [{**RULE, "columns": True}]},
                         "Rules: rule 1 (above): columns: true is not a list of column names, at least one"),
    "a rule's kind": ({"rules": [{**RULE, "kind": True}]}, "Rules: rule 1 (true): kind: true is not one of above, "),
    "a rule's value": ({"rules": [{**RULE, "a": True}]}, "Rules: rule 1 (above): a: true is not a number or a text"),
    "a rule's second value": ({"rules": [{**RULE, "kind": "between", "b": True}]},
                              "Rules: rule 1 (between): b: true is not a number"),
    "a rule's list of values": ({"rules": [{"columns": ["Stores"], "kind": "is_one_of", "values": True}]},
                                "Rules: rule 1 (is_one_of): values: true is not a list of numbers or texts, at least "),
    "a scale's colours": ({"rules": [{**SCALE, "colours": True}]},
                          "Rules: rule 1 (colour_scale): colours: true is not a list of 2 or 3 colours"),
    "a scale's lowest": ({"rules": [{**SCALE, "low": True}]},
                         "Rules: rule 1 (colour_scale): low: true is not a number"),
    "the totals rows": ({"totals_rows": True}, "Totals rows: true is not a list of totals rows"),
    "a totals row": ({"totals_rows": [True]},
                     "Totals rows: row 1: true is not a map of the columns' names to their cells"),
    "a totals row's column": ({"totals_rows": [{None: {"text": 5}}]},
                              "Totals rows: row 1: null is not a column name: write it as a text",
                              "Totals rows: row 1, null: text: 5 is not a text"),
    "a percentile": ({"totals_rows": [{"Stores": {"metric": "percentile", "p": True}}]},
                     "Totals rows: row 1, Stores: p: true is not a number from 0 to 100"),
    "the rows shown": ({"first_rows": True}, "Only the first N rows: expected an integer, got true"),
}
# id: (a value in place of the table's text size, as the flow file has it)
WRITTEN = {
    "false": (False, "false"), "nothing": (None, "null"), "a decimal": (1e-05, "1.0e-05"), "nan": (math.nan, ".nan"),
    "a list": ([1, "north", True, None], "[1, north, true, null]"), "a map": ({"px": False}, "{px: false}"),
    "a date": (datetime.date(2026, 12, 30), "2026-12-30"), "a text, in quotes": ("true", "'true'"),
}


@pytest.mark.invariant("TS-6")
@pytest.mark.parametrize("settings, expected", [
    *(pytest.param(settings, expected, id=case) for case, (settings, *expected) in TRUE.items()),
    *(pytest.param({"table": {"size": value}}, [f"Table: size: {text} is not a whole number from 6 to 72"], id=case)
      for case, (value, text) in WRITTEN.items()),
    pytest.param({"rules": [{**RULE, "kind": "between", "a": 2.5, "b": 1e-05}]},
                 ["Rules: rule 1 (between): a (2.5) is above b (1.0e-05)"], id="a between's two values"),
    pytest.param({"rules": [{**SCALE, "low": 2.5, "mid": 7e-05, "high": 1e-05}]},
                 ["Rules: rule 1 (colour_scale): low (2.5) is above high (1.0e-05)",
                  "Rules: rule 1 (colour_scale): mid (7.0e-05) is outside the typed low and high"],
                 id="a scale's ends")])
def test_validate_names_a_refused_value_as_the_flow_file_has_it(env, settings, expected):
    """TS-6 (Validate refuses any other value and names the setting): a value written by hand where Validate does not
    take it, padding_top: true among them, is named as the flow file has it (true, false, null, 1.0e-05, [1, north,
    true]), never as Python would write it (True, None, 1e-05), so you find it in the file; a text stays in quotes."""
    errors = problems(env, settings)

    missing = [line for line in expected if not any(e.startswith(f"{STYLIZE}: {line}") for e in errors)]
    assert not missing, f"no error starting {missing}: {errors}"


ACCEPTED = {
    "every list font": [{"table": {"font": f}} for f in ("Arial", "Verdana", "Tahoma", "Trebuchet MS", "Georgia",
                                                          "Times New Roman", "Courier New")],
    "typed fonts of letters, digits, spaces and hyphens": [
        {"table": {"font": "Segoe UI"}}, {"body": {"font": "Noto Sans-3"}}, {"header": {"font": "A" * 40}}],
    "the ends of each range": [{"table": {"size": 6, "padding_top": 0, "padding_left": 50, "letter_spacing": 20,
                                          "line_height": 8, "border": {**BLACK, "width": 0}}},
                               {"body": {"size": 72, "line_height": 100, "letter_spacing": 0.5,
                                         "border_top": {**BLACK, "width": 8}, "border_left": "none"}},
                               {"columns": {"Stores": {"width": 1}, "Region": {"width": 2000}}}],
    "colours in capitals and none": [{"table": {"color": "#ABCDEF", "fill": "none"}}, {"stripes": {"fill": "none"}}],
    "a text holding <b> wherever a text is typed": [
        {"columns": {"Stores": {"header": "<b>x</b>", "number": {"format": "currency", "symbol": "<b>"}}},
         "empty_text": "<script>alert(1)</script>"}],
}


@pytest.mark.invariant("TS-6")
@pytest.mark.parametrize("cases", list(ACCEPTED.values()), ids=list(ACCEPTED))
def test_validate_takes_every_value_on_its_list(env, cases):
    """TS-6, the other side: the fonts of the list, typed names of the pattern, every range's ends, colours typed in
    capitals and none, and texts holding <b> (text is never refused for it: it is shown as text) give no error. With
    the cases above this shows Validate refuses what is off the list, not all it does not know."""
    for settings in cases:
        assert problems(env, settings) == [], settings


@pytest.mark.invariant("TS-6")
def test_a_flow_holding_a_refused_value_does_not_run_and_sends_nothing(env, smtp):
    """TS-6 and row 14 (Validate names the setting, the run is refused): `taskloom validate` says the error and fails;
    `taskloom run` runs no block and sends no email; run in this process, the flow is refused with the same error."""
    from taskloom.flow import FlowError

    path = stylizer_flow(env, BASIC, {"table": {"color": "red;}</style><script>alert(1)</script>"}})

    checked = env.taskloom("validate", path)
    errors = [line for line in checked.stderr.splitlines() if line.startswith("error:")]
    assert checked.returncode != 0 and any(f"{STYLIZE}: Table: " in line and "red;}</style>" in line
                                           for line in errors), checked.stdout + checked.stderr
    ran = env.taskloom("run", path)
    assert ran.returncode != 0 and f"{STYLIZE}: Table: " in ran.stdout + ran.stderr, ran.stdout + ran.stderr
    assert smtp.messages == []
    with pytest.raises(FlowError) as refused:
        run_here(env, path)
    assert any(e.startswith(f"{STYLIZE}: Table: ") for e in refused.value.errors), refused.value.errors
    assert smtp.messages == []


# --- every text shows as text ---------------------------------------------------------------------------------------

def assert_no_markup_of_its_own(html: str):
    """No <b>, <i> or <script> element and no attribute from a text: each shows escaped."""
    for tag in ("<b>", "<i>", "<script"):
        assert tag not in html.lower(), f"{tag} written as HTML: {html[:2000]}"


@pytest.mark.invariant("TS-6")
def test_cell_texts_and_column_names_holding_markup_show_as_typed(env, smtp):
    """TS-6 (cell text and column names show as text: a <b> or a script shows as typed and does nothing): cells and
    names holding <b>, <script>, & and a quote show as typed in the Html and the email, and no element comes of them
    (styled checks both are on the fixed list: only text, &nbsp; and <br> in a cell)."""
    code = ('table = pl.DataFrame({"<b>Name</b> & \'co\'": ["<b>bold</b>", "<script>alert(1)</script>", "a &amp; b"],'
            ' "<i>n</i>": [1, 2, 3]})')

    s = styled(env, smtp, code)

    assert s.names == ["<b>Name</b> & 'co'", "<i>n</i>"]
    assert [row[0] for row in s.texts()] == ["<b>bold</b>", "<script>alert(1)</script>", "a &amp; b"]
    assert_no_markup_of_its_own(s.html)


@pytest.mark.invariant("TS-6")
def test_header_texts_currency_symbols_and_the_text_around_a_custom_field_show_as_typed(env, smtp):
    """TS-6 (header texts, currency symbols and the text around a custom format's field show as text) and row 14 (header
    text, currency symbol, text around a custom field with <b> shown as text): the header text, the symbol (before
    the number with no space, 2 decimals) and the text around a number's and a date's custom field show as typed."""
    code = ('import datetime as dt\n'
            'table = pl.DataFrame({"cost": [1234.5, 2.0], "weight": [1234.5, 2.0], '
            '"day": [dt.date(2026, 12, 8), dt.date(2026, 1, 2)]})')
    settings = {"columns": {
        "cost": {"header": "<i>Cost</i> & <script>x</script>", "number": {"format": "currency", "symbol": "<b>"}},
        "weight": {"number": {"format": "custom", "custom": "<b>{:,.2f}</b> kg"}},
        "day": {"number": {"format": "date", "date": "custom", "date_custom": "<i>{:%Y}</i>"}},
    }}

    s = styled(env, smtp, code, settings)

    assert s.names == ["<i>Cost</i> & <script>x</script>", "weight", "day"]
    assert s.texts() == [["<b>1,234.50", "<b>1,234.50</b> kg", "<i>2026</i>"],
                         ["<b>2.00", "<b>2.00</b> kg", "<i>2026</i>"]]
    assert_no_markup_of_its_own(s.html)


@pytest.mark.invariant("TS-6")
def test_the_empty_tables_text_holding_a_script_shows_as_typed(env, smtp):
    """TS-6 (the empty-table text shows as text)."""
    code = 'table = pl.DataFrame({"a": []}, schema={"a": pl.Utf8})'
    settings = {"empty_text": "<script>alert('x')</script>"}

    s = styled(env, smtp, code, settings)

    assert s.texts() == [["<script>alert('x')</script>"]]
    assert_no_markup_of_its_own(s.html)


@pytest.mark.invariant("TS-5")
@pytest.mark.invariant("TS-6")
def test_the_fixed_list_checker_finds_what_is_off_the_list(env, smtp):
    """Row 17's checker (every style property and attribute in every output is on the fixed list, #rrggbb only) is
    what the other tests call: it passes a table written as the contract lists and refuses each thing section 4 rules
    out, so a test passing through it means what it says. Its own check, through no block."""
    good = ('<table cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse" width="100%" '
            'align="center"><tr><th style="background-color:#2c5d8f;color:#ffffff;font-family:\'Segoe UI\', Arial, '
            'Helvetica, sans-serif;font-size:13px;font-weight:bold;letter-spacing:1.5px;line-height:20px;'
            'mso-line-height-rule:exactly;text-align:left;vertical-align:middle;padding-top:6px;padding-right:10px;'
            'padding-bottom:6px;padding-left:10px;border-top:1px solid #d5dce4;border-right:8px double #000000;'
            'border-bottom:none;border-left:2px dashed #abcdef" width="120">a</th></tr><tr><td style="color:#1c2530;'
            'font-style:italic;text-decoration:line-through" colspan="1">x&nbsp;y<br>z</td></tr></table>'
            '<p style="font-family:Arial, Helvetica, sans-serif;font-size:12px;color:#5f6d7c;margin:6px 0 0;">'
            'Showing 1 of 2 rows.</p>')
    assert_on_the_fixed_list(good)
    bad = {
        "#fff": good.replace("color:#ffffff", "color:#fff"),
        "a colour in capitals": good.replace("#2c5d8f", "#2C5D8F"),
        "rgb()": good.replace("color:#1c2530", "color:rgb(0,0,0)"),
        "a shorthand": good.replace("padding-top:6px;", "padding:6px;"),
        "white-space": good.replace("text-align:left;", "white-space:nowrap;text-align:left;"),
        "text-transform": good.replace("text-align:left;", "text-transform:uppercase;text-align:left;"),
        "em": good.replace("font-size:13px", "font-size:1em"),
        "line-height without its mso rule": good.replace("mso-line-height-rule:exactly;", ""),
        "data-taskloom-table": good.replace('border="0" style', 'border="0" data-taskloom-table style'),
        "bgcolor on a cell": good.replace(' width="120"', ' bgcolor="#ffffff"'),
        "a class": good.replace("<tr><td", '<tr><td class="x"'),
        "a <b> in a cell": good.replace(">a</th>", "><b>a</b></th>"),
        "a <style>": "<style>td{color:#000000}</style>" + good,
        "a border of 9 px": good.replace("8px double", "9px double"),
        "a border style not listed": good.replace("8px double", "8px groove"),
        "system-ui": good.replace("'Segoe UI'", "system-ui"),
        "an attribute on <tr>": good.replace("<tr><td", '<tr style="color:#000000"><td'),
        "a property twice": good.replace("font-style:italic", "font-style:italic;font-style:normal"),
        "!important": good.replace("font-style:italic", "font-style:italic !important"),
        "another note": good.replace("Showing 1 of 2 rows.", "Only some rows."),
    }
    for why, html in bad.items():
        try:
            assert_on_the_fixed_list(html)
        except AssertionError as e:
            assert "not on the fixed list" in str(e), (why, e)
        else:
            raise AssertionError(f"the checker took {why}")
