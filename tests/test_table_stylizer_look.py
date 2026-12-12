"""The Table Stylizer's look and rows, the output side (docs/promises/table-stylizer.yaml: TS-1, TS-2, TS-5, TS-7, TS-8,
TS-10, TS-14; rows 6, 7, 8, 10, 11, 12, 15, 16 and 17 of "Combinations and edge values, 0.46.0"). Through a flow file
run as `taskloom run` runs it (in this process, engine.run_flow), the Html the block gives, the email Send Email sends
with it (a local mail server) and saves (save_copy), an HTML Template with and without its own <style>, and, for the
theme, the editor's own runs. Every output is checked against the contract's fixed list (tests/table_stylizer_output.py)
and the email must show the same table as the Html.

What the tests take as given (stage 8a's contract, stage-08-schema.md, sections 2 and 4, and its decisions):
- Taskloom's own look (TABLE_LOOK) is under every setting the flow file sets, at any scope, so a padding set for the
  whole table pads the header cells too (as the maintainer's example of TS-9 sets its 15px padding on the table).
- On a header cell, a column's setting is checked only for alignment and width, and the header row's fill, text colour
  and bold only (TS-2 names those); what else a column gives its header cell is not checked. Where the whole table's
  fill, text colour or bold meet Taskloom's own header and stripes, nothing is checked.
- A cell with no fill has no background-color or #ffffff; a look left at its default may be written (font-weight:
  normal, font-style: normal, text-decoration: none, letter-spacing: 0px) or left out, but for the cases where a
  template's own <style> would otherwise win (TS-5: the email shows what the Html says).
- A number column's ints show with thousands separators (1,234), the contract's decision 6a."""

import email
import re
from email import policy

import pytest

from tests.table_stylizer_output import (MAIL, STYLIZE, assert_on_the_fixed_list, families, html_of,
                                         python_table, read, run_here, styled, stylizer, stylizer_flow, write_flow)

ARIAL = "Arial, Helvetica, sans-serif"
INK, LINE, HEADER_BG, STRIPE = "#1c2530", "1px solid #d5dce4", "#2c5d8f", "#f3f6f9"
SIDES = ("top", "right", "bottom", "left")
ANY = object()  # not checked
UNFILLED = {None, "#ffffff"}

# Two columns, a text and a number; four body rows, so the 2nd and 4th are striped.
BASIC = 'table = pl.DataFrame({"Region": ["north east", "South", "west", "EU"], "Stores": [1234, 2, 30, 4]})'
COLUMNS = ("Region", "Stores")


def typed_font(name: str) -> str:
    """A typed font's stack, as the contract writes it."""
    return f"'{name}', {ARIAL}"


def border(width: int, style: str, color: str) -> dict:
    return {"width": width, "style": style, "color": color}


def written(b: dict) -> str:
    return f"{b['width']}px {b['style']} {b['color']}"


def cells(s, columns=COLUMNS):
    """((tag, column, row), cell) of every cell: the header's row 0, the body's from 1."""
    yield from ((("th", name, 0), cell) for name, cell in zip(columns, s.header))
    for r, row in enumerate(s.rows, 1):
        yield from ((("td", name, r), cell) for name, cell in zip(columns, row))


def value(cell, what: str):
    """A cell's text ("text"), attribute (width) or style property (None if not written)."""
    return cell.text if what == "text" else cell.attrs.get(what) if what == "width" else cell.style.get(what)


def assert_cells(s, what: str, expect, columns=COLUMNS):
    """Every cell's `what` is as expect(tag, column, row) says: a value, a set of values one of which, or ANY."""
    wrong = {}
    for key, cell in cells(s, columns):
        want = expect(*key)
        found = value(cell, what)
        if want is not ANY and not (found in want if isinstance(want, set) else found == want):
            wrong[key] = (found, want)
    assert not wrong, f"{what}: {{(cell, column, row): (written, expected)}}: {wrong}"


def drawn(side_value) -> bool:
    found = re.fullmatch(r"(\d)px (solid|dashed|dotted|double) #[0-9a-f]{6}", side_value or "")
    return bool(found) and int(found.group(1)) > 0


# --- TS-2, row 12: nothing set anywhere is Taskloom's own look ------------------------------------------------------

@pytest.mark.invariant("TS-2")
def test_nothing_set_anywhere_gives_tasklooms_own_table_look_on_every_cell(env, smtp):
    """Row 12 (nothing set anywhere): Arial 13px, the header dark (#2c5d8f) with white bold text, padding 6px above
    and below the header's text and 5px the body's, 10px left and right, 1px #d5dce4 lines round every cell, text in
    #1c2530, the 2nd and 4th rows striped #f3f6f9, text left and numbers right, everything middle, no line height; a
    table as wide as it needs, on the left; the rows in the table's order, every row and column."""
    s = styled(env, smtp, BASIC)

    assert s.names == list(COLUMNS)
    assert s.texts() == [["north east", "1,234"], ["South", "2"], ["west", "30"], ["EU", "4"]]
    assert s.note is None
    assert "width" not in s.table and "align" not in s.table, s.table
    assert_cells(s, "font-family", lambda tag, col, row: ARIAL)
    assert_cells(s, "font-size", lambda tag, col, row: "13px")
    assert_cells(s, "color", lambda tag, col, row: "#ffffff" if tag == "th" else INK)
    assert_cells(s, "background-color", lambda tag, col, row: HEADER_BG if tag == "th"
                 else STRIPE if row % 2 == 0 else UNFILLED)
    assert_cells(s, "font-weight", lambda tag, col, row: "bold" if tag == "th" else {None, "normal"})
    assert_cells(s, "font-style", lambda tag, col, row: {None, "normal"})
    assert_cells(s, "text-decoration", lambda tag, col, row: {None, "none"})
    for side in ("top", "bottom"):
        assert_cells(s, f"padding-{side}", lambda tag, col, row: "6px" if tag == "th" else "5px")
    for side in ("left", "right"):
        assert_cells(s, f"padding-{side}", lambda tag, col, row: "10px")
    for side in SIDES:
        assert_cells(s, f"border-{side}", lambda tag, col, row: LINE)
    assert_cells(s, "text-align", lambda tag, col, row: {"left", "right"} if tag == "th"
                 else "right" if col == "Stores" else "left")
    assert_cells(s, "vertical-align", lambda tag, col, row: "middle")
    assert_cells(s, "line-height", lambda tag, col, row: None)


# --- TS-2, row 11: each look setting alone ---------------------------------------------------------------------------

# id: (the settings, [(what is checked, expect(tag, column, row))]); what the setting does not reach keeps Taskloom's
# own look.
ALONE = {
    "a typed font for the whole table": (
        {"table": {"font": "Segoe UI"}}, [("font-family", lambda t, c, r: typed_font("Segoe UI"))]),
    "a typed font for the body": (
        {"body": {"font": "Segoe UI"}},
        [("font-family", lambda t, c, r: ARIAL if t == "th" else typed_font("Segoe UI"))]),
    "the whole table's size": ({"table": {"size": 15}}, [("font-size", lambda t, c, r: "15px")]),
    "the body's size": ({"body": {"size": 15}}, [("font-size", lambda t, c, r: "13px" if t == "th" else "15px")]),
    "the header's letter spacing": (
        {"header": {"letter_spacing": 1.5}},
        [("letter-spacing", lambda t, c, r: "1.5px" if t == "th" else {None, "0px"})]),
    "the body's letter spacing of -0.0, written as 0": (
        {"body": {"letter_spacing": -0.0}}, [("letter-spacing", lambda t, c, r: {None, "0px"})]),
    "the body's text colour": (
        {"body": {"color": "#7f0000"}}, [("color", lambda t, c, r: "#ffffff" if t == "th" else "#7f0000")]),
    "the whole table's text colour on the body": (
        {"table": {"color": "#7f0000"}}, [("color", lambda t, c, r: ANY if t == "th" else "#7f0000")]),
    "the header's fill": (
        {"header": {"fill": "#004400"}},
        [("background-color", lambda t, c, r: "#004400" if t == "th" else STRIPE if r % 2 == 0 else UNFILLED)]),
    "the body's fill": (
        {"body": {"fill": "#fafad2"}},
        [("background-color", lambda t, c, r: HEADER_BG if t == "th" else STRIPE if r % 2 == 0 else "#fafad2")]),
    "the whole table's fill on the body's unstriped rows": (
        {"table": {"fill": "#fafad2"}},
        [("background-color", lambda t, c, r: ANY if t == "th" else STRIPE if r % 2 == 0 else "#fafad2")]),
    "a column's fill": (
        {"columns": {"Stores": {"fill": "#ffff00"}}},
        [("background-color", lambda t, c, r: HEADER_BG if t == "th" else "#ffff00" if c == "Stores"
          else STRIPE if r % 2 == 0 else UNFILLED)]),
    "the body bold": ({"body": {"bold": True}}, [("font-weight", lambda t, c, r: "bold")]),
    "the header not bold": (
        {"header": {"bold": False}}, [("font-weight", lambda t, c, r: "normal" if t == "th" else {None, "normal"})]),
    "the whole table italic": ({"table": {"italic": True}}, [("font-style", lambda t, c, r: "italic")]),
    "the body underlined": (
        {"body": {"line": "underline"}},
        [("text-decoration", lambda t, c, r: {None, "none"} if t == "th" else "underline")]),
    "a column struck through": (
        {"columns": {"Stores": {"line": "strikethrough"}}},
        [("text-decoration", lambda t, c, r: ANY if t == "th" and c == "Stores"
          else "line-through" if c == "Stores" else {None, "none"})]),
    "the header in UPPERCASE": (
        {"header": {"case": "upper"}},
        [("text", lambda t, c, r: c.upper() if t == "th" else ANY)]),
    "the body in lowercase": (
        {"body": {"case": "lower"}},
        [("text", lambda t, c, r: c if t == "th" else ["north east", "south", "west", "eu"][r - 1] if c == "Region"
          else ANY)]),
    "a column in Capitalize Each Word": (
        {"columns": {"Region": {"case": "capitalize"}}},
        [("text", lambda t, c, r: "Stores" if (t, c) == ("th", "Stores") else ANY if t == "th"
          else ["North East", "South", "West", "Eu"][r - 1] if c == "Region" else ANY)]),
    "the body's line height": (
        {"body": {"line_height": 22}},
        [("line-height", lambda t, c, r: None if t == "th" else "22px"),
         ("mso-line-height-rule", lambda t, c, r: None if t == "th" else "exactly")]),
    "a number column centred": (
        {"columns": {"Stores": {"align": "center"}}},
        [("text-align", lambda t, c, r: "center" if c == "Stores" else ANY if t == "th" else "left")]),
    "a text column right": (
        {"columns": {"Region": {"align": "right"}}},
        [("text-align", lambda t, c, r: "right" if c == "Region" else ANY if t == "th" else "right")]),
    "the body at the top": (
        {"body": {"valign": "top"}}, [("vertical-align", lambda t, c, r: "middle" if t == "th" else "top")]),
    "the whole table at the bottom": (
        {"table": {"valign": "bottom"}}, [("vertical-align", lambda t, c, r: "bottom")]),
    "the header's padding above and below": (
        {"header": {"padding_top": 12, "padding_bottom": 2}},
        [("padding-top", lambda t, c, r: "12px" if t == "th" else "5px"),
         ("padding-bottom", lambda t, c, r: "2px" if t == "th" else "5px")]),
    "the whole table's padding above and below": (
        {"table": {"padding_top": 9, "padding_bottom": 9}},
        [("padding-top", lambda t, c, r: "9px"), ("padding-bottom", lambda t, c, r: "9px")]),
    "a column's padding left and right": (
        {"columns": {"Stores": {"padding_left": 20, "padding_right": 0}}},
        [("padding-left", lambda t, c, r: ANY if (t, c) == ("th", "Stores") else "20px" if c == "Stores" else "10px"),
         ("padding-right", lambda t, c, r: ANY if (t, c) == ("th", "Stores") else "0px" if c == "Stores" else "10px")]),
    "the body's padding left": (
        {"body": {"padding_left": 4}}, [("padding-left", lambda t, c, r: "10px" if t == "th" else "4px")]),
    "the whole table's border": (
        {"table": {"border": border(2, "dashed", "#333333")}},
        [(f"border-{side}", lambda t, c, r: "2px dashed #333333") for side in SIDES]),
    "a column's border": (
        {"columns": {"Stores": {"border": border(1, "dotted", "#ff0000")}}},
        [(f"border-{side}", lambda t, c, r: ANY if (t, c) == ("th", "Stores") else "1px dotted #ff0000"
          if c == "Stores" else LINE) for side in SIDES]),
    "the header's bottom side": (
        {"header": {"border_bottom": border(3, "double", "#000000")}},
        [("border-bottom", lambda t, c, r: "3px double #000000" if t == "th" else LINE),
         ("border-top", lambda t, c, r: LINE)]),
    "a column's left side none": (
        {"columns": {"Region": {"border_left": "none"}}},
        [("border-left", lambda t, c, r: ANY if t == "th" else {None, "none"} if c == "Region" else LINE),
         ("border-right", lambda t, c, r: LINE)]),
    "a column's width": (
        {"columns": {"Region": {"width": 180}}}, [("width", lambda t, c, r: "180" if c == "Region" else None)]),
    "the stripes' fill": (
        {"stripes": {"fill": "#eeeeff"}},
        [("background-color", lambda t, c, r: HEADER_BG if t == "th" else "#eeeeff" if r % 2 == 0 else UNFILLED)]),
    "no stripes": (
        {"stripes": {"fill": "none"}},
        [("background-color", lambda t, c, r: HEADER_BG if t == "th" else UNFILLED)]),
}


@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("settings, checks", list(ALONE.values()), ids=list(ALONE))
def test_each_look_setting_alone_styles_the_cells_of_its_scope_and_leaves_the_rest_as_taskloom_has_them(
        env, smtp, settings, checks):
    """Row 11 (every look setting of TS-2 at least once, alone; through the email): each setting at a scope styles
    the cells of that scope, in the Html and the email alike, and the other cells keep Taskloom's own look."""
    s = styled(env, smtp, BASIC, settings)

    for what, expect in checks:
        assert_cells(s, what, expect)


@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("name", ["Arial", "Verdana", "Tahoma", "Trebuchet MS", "Georgia", "Times New Roman",
                                  "Courier New"])
def test_a_font_from_the_list_is_written_as_its_stack_with_fallbacks(env, smtp, name):
    """TS-2 (a font from a list of fonts that come with Windows and Mac, with fallbacks), the contract's decision 6e:
    every cell's font-family starts with the font and falls back to others, the last a generic family."""
    s = styled(env, smtp, BASIC, {"table": {"font": name}})

    for key, cell in cells(s):
        stack = families(cell.style.get("font-family", ""))
        assert stack[0] == name and len(stack) >= 2 and stack[-1] in ("serif", "sans-serif", "monospace"), (
            key, cell.style.get("font-family"))


@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("settings, attributes", [
    ({}, {}),
    ({"table": {"width": "full"}}, {"width": "100%"}),
    ({"table": {"position": "center"}}, {"align": "center"}),
    ({"table": {"width": "full", "position": "center"}}, {"width": "100%", "align": "center"}),
], ids=["fit, left", "full", "centre", "full, centre"])
def test_the_tables_width_and_position_are_its_width_and_align_attributes(env, smtp, settings, attributes):
    """TS-2 (Sizes: the table's width, fit or full, and position, left or centre): full is width="100%", centre
    align="center"; fit and left write neither."""
    s = styled(env, smtp, BASIC, settings)

    assert {k: v for k, v in s.table.items() if k in ("width", "align")} == attributes


# --- TS-2, row 11: at each scope a narrower one overrides it ---------------------------------------------------------

B1, B2, B3, B4 = border(1, "solid", "#111111"), border(2, "dashed", "#222222"), border(3, "dotted", "#333333"), border(
    4, "double", "#444444")


def px(v):
    return f"{v}px"


def same(v):
    return v


def weight(v):
    return "bold" if v else "normal"


def style_of(v):
    return "italic" if v else "normal"


LINES = {"underline": "underline", "strikethrough": "line-through", "none": "none"}

# key: (the whole table's, the header row's, the body's, the column Stores' value, the property it writes, how a value
# is written); None: not at that scope.
CHAIN = {
    "font": ("Calibri", "Segoe UI", "Candara", "Corbel", "font-family", typed_font),
    "size": (15, 18, 11, 9, "font-size", px),
    "letter_spacing": (1.5, 2.5, 0.5, 3.5, "letter-spacing", px),
    "color": ("#111111", "#222222", "#333333", "#444444", "color", same),
    "fill": ("#111111", "#222222", "#333333", "#444444", "background-color", same),
    "bold": (True, False, True, False, "font-weight", weight),
    "italic": (False, True, False, True, "font-style", style_of),
    "line": ("underline", "strikethrough", "none", "underline", "text-decoration", LINES.get),
    "line_height": (30, 25, 20, 15, "line-height", px),
    "align": ("center", "left", "center", "right", "text-align", same),
    "valign": ("top", "bottom", "top", "middle", "vertical-align", same),
    "padding_top": (1, 2, 3, None, "padding-top", px),
    "padding_bottom": (4, 5, 6, None, "padding-bottom", px),
    "padding_left": (1, 2, 3, 4, "padding-left", px),
    "padding_right": (5, 6, 7, 8, "padding-right", px),
    "border": (B1, B2, B3, B4, "border-top", written),
    "border_bottom": (B1, B2, B3, B4, "border-bottom", written),
    "border_left": (B1, B2, "none", B4, "border-left", lambda v: v if v == "none" else written(v)),
}
HEADER_KEEPS = ("fill", "color", "bold")  # on a header cell, the header row's (TS-2)
STRIPES = "#555555"


def _wanted(v, writes, tag="td", prop=""):
    """What a value is written as: for a default look (normal, none) also left out, but font-weight: normal on a header
    cell (a <th> left without it is bold)."""
    shown = writes(v)
    return {shown, None} if shown in ("normal", "none") and (tag, prop) != ("th", "font-weight") else shown


@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("key", list(CHAIN))
def test_where_scopes_meet_the_narrower_wins_the_header_row_keeps_its_fill_colour_and_bold(env, smtp, key):
    """Row 11 (each setting at each scope with a narrower one overriding it) and row 12 (a column's fill on a striped
    table; a column's fill, bold and alignment on its header cell), TS-2 (the weakest first: the whole table, the
    header row or the body, the stripes, a column; on a header cell the header row keeps its fill, text colour and
    bold, and the column gives alignment): the same setting at every scope; the header's cells show the header row's
    value, the body's the body's (the stripes' on the 2nd and 4th rows, for fill), the column's body cells the
    column's; on the column's header cell, its alignment."""
    table, header, body, column, prop, writes = CHAIN[key]
    settings = {"table": {key: table}, "header": {key: header}, "body": {key: body}}
    if column is not None:
        settings["columns"] = {"Stores": {key: column}}
    if key == "fill":
        settings["stripes"] = {"fill": STRIPES}

    s = styled(env, smtp, BASIC, settings)

    def expect(tag, col, row):
        if tag == "th":
            if col == "Stores" and column is not None and key not in HEADER_KEEPS:
                return _wanted(column, writes, tag, prop) if key == "align" else ANY
            return _wanted(header, writes, tag, prop)
        if col == "Stores" and column is not None:
            return _wanted(column, writes)
        return STRIPES if key == "fill" and row % 2 == 0 else _wanted(body, writes)

    assert_cells(s, prop, expect)
    if key == "border":
        for side in ("right", "bottom", "left"):
            assert_cells(s, f"border-{side}", expect)


@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("key", [k for k in CHAIN if k not in ("fill", "color")])
def test_the_whole_tables_setting_reaches_the_header_and_the_body_overrides_it(env, smtp, key):
    """Row 11 (the whole table, with the body overriding it): set for the whole table and for the body, a setting
    shows the whole table's value on the header's cells and the body's on the body's."""
    table, _, body, _, prop, writes = CHAIN[key]

    s = styled(env, smtp, BASIC, {"table": {key: table}, "body": {key: body}})

    assert_cells(s, prop, lambda tag, col, row: _wanted(table if tag == "th" else body, writes, tag, prop))


@pytest.mark.invariant("TS-2")
def test_the_case_of_the_text_follows_the_narrowest_scope_and_changes_the_text_itself(env, smtp):
    """Row 11 for case (done by changing the text, never with text-transform, which is not on the list): the whole
    table in UPPERCASE, the header row in lowercase, the body in Capitalize Each Word, the column Stores as typed."""
    s = styled(env, smtp, BASIC, {"table": {"case": "upper"}, "header": {"case": "lower"},
                                  "body": {"case": "capitalize"}, "columns": {"Stores": {"case": "as_typed"}}})

    assert s.names[0] == "region"
    assert [row[0] for row in s.texts()] == ["North East", "South", "West", "Eu"]
    s = styled(env, smtp, BASIC, {"table": {"case": "upper"}, "body": {"case": "lower"}})

    assert s.names == ["REGION", "STORES"]
    assert [c.text for c in s.column("REGION")] == ["north east", "south", "west", "eu"]


@pytest.mark.invariant("TS-2")
def test_a_rule_on_a_cell_wins_over_the_columns_look_for_what_it_changes_and_keeps_the_rest(env, smtp):
    """Row 11 (on a cell a rule also styles) and row 12 (a rule on a striped row of a coloured column): the column
    Stores filled, coloured, bold, italic, underlined and 9px on striped rows; a rule on its cells above 10 changes
    fill, text colour, bold, italic and line: those cells (rows 1 and 3) show the rule's, keep the column's size; the
    others the column's; a rule on the 2nd row (striped) fills that cell only, the stripe stays on its other cell."""
    look = {"fill": "#444444", "color": "#222222", "bold": True, "italic": False, "line": "underline", "size": 9}
    rule = {"columns": ["Stores"], "kind": "above", "a": 10,
            "fill": "#c6efce", "color": "#006100", "bold": False, "italic": True, "line": "strikethrough"}
    s = styled(env, smtp, BASIC, {"stripes": {"fill": STRIPES}, "columns": {"Stores": look}, "rules": [rule]})

    above = {1, 3}  # 1234 and 30
    stores = s.column("Stores")
    for r, cell in enumerate(stores, 1):
        want = ({"background-color": "#c6efce", "color": "#006100", "font-weight": {"normal", None},
                 "font-style": "italic", "text-decoration": "line-through"} if r in above else
                {"background-color": "#444444", "color": "#222222", "font-weight": "bold",
                 "font-style": {"normal", None}, "text-decoration": "underline"})
        for prop, v in {**want, "font-size": "9px"}.items():
            assert cell.style.get(prop) in (v if isinstance(v, set) else {v}), (r, prop, cell.style)
    assert [c.style.get("background-color") for c in s.column("Region")][1::2] == [STRIPES, STRIPES]

    s = styled(env, smtp, BASIC, {"stripes": {"fill": STRIPES}, "columns": {"Stores": {"fill": "#ffff00"}},
                                  "rules": [{"columns": ["Stores"], "kind": "equal_to", "a": 2, "fill": "#ff0000"}]})

    assert [c.style.get("background-color") for c in s.column("Stores")] == ["#ffff00", "#ff0000", "#ffff00",
                                                                             "#ffff00"]
    assert [c.style.get("background-color") for c in s.column("Region")][1::2] == [STRIPES, STRIPES]


@pytest.mark.invariant("TS-2")
def test_a_columns_fill_bold_and_alignment_on_its_header_cell(env, smtp):
    """Row 12 (a column's fill, bold and alignment on its header cell): the header cell keeps the header row's fill
    and bold, and takes the column's alignment; the column's body cells take all three, over the stripes."""
    s = styled(env, smtp, BASIC, {"columns": {"Stores": {"fill": "#ffff00", "bold": False, "align": "center"}}})

    head = s.head("Stores")
    assert (head.style.get("background-color"), head.style.get("font-weight"), head.style.get("text-align")) == (
        HEADER_BG, "bold", "center")
    for cell in s.column("Stores"):
        assert cell.style.get("background-color") == "#ffff00" and cell.style.get("text-align") == "center"
        assert cell.style.get("font-weight") in ("normal", None)


# --- TS-2: borders, by pattern and style -----------------------------------------------------------------------------

def _sides(s):
    """[[{side: drawn?}]] of every row of cells, the header's first."""
    return [[{side: drawn(c.style.get(f"border-{side}")) for side in SIDES} for c in row]
            for row in [s.header, *s.rows]]


@pytest.mark.invariant("TS-2")
def test_lines_between_rows_draw_every_line_between_two_rows_and_no_side(env, smtp):
    """TS-2 (Borders: a pattern, lines between rows): no cell has a left or right side; between each row and the next,
    the header's included, each column's line is drawn."""
    s = styled(env, smtp, BASIC, {"table": {"borders": "rows"}})

    grid = _sides(s)
    assert not any(cell["left"] or cell["right"] for row in grid for cell in row), grid
    for above, below in zip(grid, grid[1:]):
        assert all(a["bottom"] or b["top"] for a, b in zip(above, below)), (above, below)


@pytest.mark.invariant("TS-2")
def test_outside_only_draws_the_tables_edge_and_nothing_inside(env, smtp):
    """TS-2 (Borders: outside only): the header's top, the last row's bottom, the first column's left and the last
    column's right are drawn, with the border set; no line between two cells."""
    s = styled(env, smtp, BASIC, {"table": {"borders": "outside", "border": border(2, "solid", "#000000")}})

    rows = [s.header, *s.rows]
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            edge = {"top": r == 0, "bottom": r == len(rows) - 1, "left": c == 0, "right": c == len(row) - 1}
            for side, outer in edge.items():
                found = cell.style.get(f"border-{side}")
                assert (found == "2px solid #000000") if outer else not drawn(found), (r, c, side, found)


@pytest.mark.invariant("TS-2")
def test_no_borders_draws_no_side_of_any_cell(env, smtp):
    """TS-2 (Borders: none)."""
    s = styled(env, smtp, BASIC, {"table": {"borders": "none"}})

    assert not any(any(cell.values()) for row in _sides(s) for cell in row), _sides(s)


@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-5")
@pytest.mark.parametrize("line", ["solid", "dashed", "dotted", "double"])
def test_each_border_style_is_kept_on_every_side_of_every_cell(env, smtp, line):
    """TS-2 (width 0 to 8 px, colour and style for each side) and TS-5 (dashed, dotted and double borders are kept):
    a grid of 8px lines in each style, in the Html and the email alike."""
    s = styled(env, smtp, BASIC, {"table": {"border": border(8, line, "#0a0b0c")}})

    for side in SIDES:
        assert_cells(s, f"border-{side}", lambda tag, col, row: f"8px {line} #0a0b0c")


# --- TS-2, row 15: wrap ----------------------------------------------------------------------------------------------

WRAPPED = 'table = pl.DataFrame({"note": ["line one\\nline two", "x-y z  w"], "n": [1, 2]})'


@pytest.mark.invariant("TS-2")
def test_wrap_text_starts_a_new_line_at_a_line_break_also_with_a_column_width(env, smtp):
    """TS-2 (Wrap text, the default: a line break in a value starts a new line) and row 15 (Wrap text with a column
    width set): the line break is a <br>, the spaces stay spaces, the column has its width."""
    s = styled(env, smtp, WRAPPED, {"columns": {"note": {"width": 120}}})

    assert [c.text for c in s.column("note")] == ["line one\nline two", "x-y z  w"]
    assert [c.attrs.get("width") for c in [s.head("note"), *s.column("note")]] == ["120"] * 3


@pytest.mark.invariant("TS-2")
def test_keep_on_one_line_joins_the_words_with_non_breaking_spaces_and_leaves_hyphens(env, smtp):
    """TS-2 (Keep on one line) and row 15 (with spaces and hyphens), the contract's decision 6d: each space and line
    break becomes U+00A0, a hyphen stays as typed; the other column wraps as before."""
    s = styled(env, smtp, WRAPPED, {"columns": {"note": {"wrap": "one_line"}}})

    assert [c.text for c in s.column("note")] == ["line\xa0one\xa0line\xa0two", "x-y\xa0z\xa0\xa0w"]


# --- TS-5, row 17: every setting at once, on the fixed list ----------------------------------------------------------

EVERYTHING = {
    "table": {"font": "Trebuchet MS", "size": 14, "letter_spacing": 0.5, "color": "#1A2B3C", "fill": "#FDFDFD",
              "bold": False, "italic": False, "line": "none", "case": "as_typed", "line_height": 20,
              "align": "left", "valign": "middle", "padding_top": 0, "padding_bottom": 50, "padding_left": 3,
              "padding_right": 4, "borders": "grid", "border": border(0, "solid", "#000000"),
              "border_top": border(8, "double", "#ABCDEF"), "width": "full", "position": "center"},
    "header": {"font": "Segoe UI", "size": 72, "color": "#FFFFFF", "fill": "#2C5D8F", "bold": True, "case": "upper",
               "letter_spacing": 20, "line_height": 100, "align": "center", "valign": "bottom", "padding_top": 50,
               "padding_bottom": 1, "padding_left": 0, "padding_right": 50, "border_bottom": "none"},
    "body": {"font": "Georgia", "size": 6, "italic": True, "line": "underline", "case": "lower", "line_height": 8,
             "valign": "top", "border": border(1, "dotted", "#00FF00")},
    "stripes": {"fill": "#F3F6F9"},
    "columns": {
        "Region": {"header": "Area", "width": 2000, "wrap": "one_line", "case": "capitalize", "fill": "#E0E0E0",
                   "border_left": border(2, "dashed", "#FF0000"), "padding_left": 50, "line": "strikethrough"},
        "Stores": {"width": 1, "align": "right", "bold": True, "color": "#000000",
                   "number": {"format": "currency", "negatives_red": True}},
    },
    "order": ["Stores"],
    "rules": [{"columns": ["Stores"], "kind": "above", "a": 10, "fill": "#C6EFCE", "color": "#006100", "bold": False,
               "italic": False, "line": "underline"},
              {"columns": ["Region"], "row": True, "kind": "is_one_of", "values": ["South"], "fill": "#FFC7CE"}],
    "first_rows": 3,
}


@pytest.mark.invariant("TS-5")
def test_every_setting_at_once_writes_only_what_the_fixed_list_allows_and_colours_in_lowercase(env, smtp):
    """TS-5 and row 17 (every output checked against the fixed list of styles and attributes; #fff never written,
    only #ffffff): every look setting at every scope, at the ends of their ranges, colours typed in capitals, a
    currency column with negatives in red, two rules and only the first 3 rows; the Html and the email are on the list
    (styled checks both) and show the same; each colour is written in lower case."""
    code = BASIC.replace("1234, 2, 30, 4", "1234, -2, 30, 4")

    s = styled(env, smtp, code, EVERYTHING)

    assert [n.upper() for n in s.names] == ["STORES", "AREA"] and s.note == "Showing 3 of 4 rows."
    assert len(s.rows) == 3
    written_colours = {v for _, cell in cells(s, ("Stores", "Region")) for k, v in cell.style.items()
                       if k.endswith("color") or k.startswith("border-")}
    assert any("#abcdef" in v for v in written_colours) and "#ffffff" in written_colours, written_colours


# --- TS-1, TS-5, row 8: in an HTML Template, in Send Email, saved to a file ----------------------------------------

def template(text: str) -> dict:
    return {"type": "reports.html_template", "config": {"template": text, "names": {"stylize.html": "styled"}}}


def through_a_template(env, smtp, text: str, code: str = BASIC, settings: dict | None = None) -> tuple[str, str]:
    """(the Html the Stylizer gave, the email's HTML) of the table into the Stylizer into an HTML Template holding
    `text` (where {{styled}} shows it) into Send Email."""
    path = write_flow(env.root / "template.yaml", {
        "data": python_table(code), STYLIZE: stylizer(settings), "body": template(text), "mail": MAIL},
        ["data.table -> stylize.table", "stylize.html -> body.data", "body.html -> mail.body"])
    result, failed = run_here(env, path)
    assert result.status == "success" and failed == {}, failed
    return result.outputs[STYLIZE, "html"].html, html_of(smtp.messages[-1])


@pytest.mark.invariant("TS-1")
@pytest.mark.invariant("TS-5")
def test_in_an_html_template_the_stylizers_html_shows_as_its_table_between_the_words_around_it(env, smtp):
    """TS-1 (HTML Template shows it as a table, not as text) and row 8: the email holds the Stylizer's table, its
    header text as set, between the template's words, nothing of it escaped into text; on the fixed list, and the same
    as the Html the block gave."""
    html, mail = through_a_template(env, smtp, "Hi team,<br>{{styled}}<br>thank you",
                                    settings={"columns": {"Region": {"header": "Area"}}})

    assert_on_the_fixed_list(html)
    assert_on_the_fixed_list(mail)
    assert read(mail) == read(html) and read(mail).names == ["Area", "Stores"]
    assert "&lt;table" not in mail and "&lt;td" not in mail
    assert mail.index("Hi team,") < mail.index(">Area<") < mail.index("thank you")


@pytest.mark.invariant("TS-1")
@pytest.mark.invariant("TS-5")
def test_straight_into_send_email_and_its_saved_copy_the_email_shows_the_stylizers_table(env, smtp):
    """TS-1 (Send Email shows it as a table) and row 8 (inside Send Email directly; saved to a file): the email sent
    and the copy Send Email saves show the Stylizer's table as the Html the block gave, on the fixed list."""
    saved = env.root / "out" / "report.eml"
    mail = {**MAIL, "config": {**MAIL["config"], "save_copy": str(saved)}}
    path = write_flow(env.root / "flow.yaml", {"data": python_table(BASIC),
                                               STYLIZE: stylizer({"header": {"fill": "#123456"}}), "mail": mail},
                      ["data.table -> stylize.table", "stylize.html -> mail.body"])

    result, failed = run_here(env, path)

    assert result.status == "success" and failed == {}, failed
    html = result.outputs[STYLIZE, "html"].html
    copy = html_of(email.message_from_bytes(saved.read_bytes(), policy=policy.default))
    for shown in (html, html_of(smtp.messages[-1]), copy):
        assert_on_the_fixed_list(shown)
        assert read(shown) == read(html)
    assert {c.style.get("background-color") for c in read(copy).header} == {"#123456"}


TEMPLATE_RULES = ("td {color: #ff0000; font-size: 30px; font-family: Georgia; font-weight: bold; font-style: italic; "
                  "text-decoration: underline; padding: 0; border: 3px solid #ff0000; text-align: center; "
                  "vertical-align: bottom} th {background-color: #ff0000; color: #000000; font-size: 30px}")
# What the template's rules set, as test_template_styles.effective reads a style: each a property the Stylizer writes
# on every cell.
FOUGHT = ["color", "font-size", "font-family", "font-weight", "font-style", "text-decoration", "text-align",
          "vertical-align", "background-color"] + [f"padding-{s}" for s in SIDES] + [
    f"border-{s}-{p}" for s in SIDES for p in ("width", "style", "color")]


@pytest.mark.invariant("TS-1")
@pytest.mark.invariant("TS-5")
def test_a_templates_own_style_does_not_change_the_stylizers_cells_but_an_important_rule_wins(env, smtp):
    """Row 8 (inside an HTML Template with its own <style>: the Stylizer wins; an !important rule wins over it), TS-5
    (the email shows what the Html says): with td and th rules for every property the Stylizer writes, each cell of
    the email shows, for each of them, what the Html the block gave says; with td {color: #ff0000 !important}, every
    body cell's text is red."""
    from tests.test_template_styles import effective

    html, mail = through_a_template(env, smtp, f"<style>{TEMPLATE_RULES}</style>{{{{styled}}}}")

    assert_on_the_fixed_list(html)
    given, shown = read(html), read(mail)
    assert len(shown.rows) == len(given.rows) == 4
    for g, s in zip([given.header, *given.rows], [shown.header, *shown.rows]):
        for want, found in zip(g, s):
            mine, theirs = effective(want.raw), effective(found.raw)
            assert {p: theirs.get(p) for p in FOUGHT if p in mine} == {p: mine[p] for p in FOUGHT if p in mine}, (
                want.text, found.style)
            assert all(p in mine for p in FOUGHT if p != "background-color"), (
                f"the Stylizer leaves the template's {[p for p in FOUGHT if p not in mine]} on {want.text!r}")

    _, mail = through_a_template(env, smtp, "<style>td {color: #ff0000 !important}</style>{{styled}}")

    assert all(re.fullmatch(r"#ff0000\s*!important", c.style.get("color", "")) for row in read(mail).rows
               for c in row), [c.style.get("color") for row in read(mail).rows for c in row]


# --- TS-7, rows 6, 7, 8: rows ----------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-7")
def test_empty_cells_show_empty_whatever_their_columns_type(env, smtp):
    """TS-7 (empty cells show empty): a missing text, int, float, date and true/false value each show as an empty
    cell, never None, null or nan."""
    s = styled(env, smtp, '''
import datetime as dt
table = pl.DataFrame({"t": ["a", None], "i": [1, None], "f": [None, 2.5], "d": [None, dt.date(2026, 12, 8)],
                      "b": [True, None]})''')

    assert s.texts()[0][2:4] == ["", ""] and s.texts()[1][:2] == ["", ""] and s.texts()[1][4] == ""
    assert s.texts()[0][0] == "a"


NO_ROWS = 'table = pl.DataFrame(schema={"Region": pl.Utf8, "Stores": pl.Int64, "flag": pl.Utf8})'


@pytest.mark.invariant("TS-7")
def test_a_table_with_no_rows_shows_its_header_and_one_line_no_rows_across_the_shown_columns(env, smtp):
    """TS-7 (a table with no rows shows its header and one line, "no rows") and row 6 (no rows): one body row of one
    cell spanning the shown columns (a hidden one left out), saying no rows; no note."""
    s = styled(env, smtp, NO_ROWS, {"columns": {"flag": {"show": False}}})

    assert s.names == ["Region", "Stores"]
    assert s.texts() == [["no rows"]] and s.rows[0][0].attrs.get("colspan") == "2"
    assert s.note is None


@pytest.mark.invariant("TS-7")
def test_the_empty_table_text_is_the_one_set_and_shows_as_text(env, smtp):
    """TS-7 (its text is changed in "If the table is empty, show:") and TS-6 (the empty-table text shows as text)."""
    s = styled(env, smtp, NO_ROWS, {"empty_text": "Nothing <b>today</b> & tomorrow"})

    assert s.texts() == [["Nothing <b>today</b> & tomorrow"]] and s.rows[0][0].attrs.get("colspan") == "3"


def numbers(n: int) -> str:
    return f'table = pl.DataFrame({{"n": [f"row {{i}}" for i in range(1, {n} + 1)]}})'


@pytest.mark.invariant("TS-7")
@pytest.mark.parametrize("rows, first, shown, note", [
    (600, None, 600, None),
    (30, 50, 30, None),
    (30, 10, 10, "Showing 10 of 30 rows."),
    (1, None, 1, None),
], ids=["off: every row", "on, fewer rows than N: no note", "on, more rows: the first N and the note", "one row"])
def test_every_row_is_written_unless_only_the_first_n_rows_is_on_then_a_note_says_how_many(env, smtp, rows, first,
                                                                                            shown, note):
    """TS-7 (all rows are written unless "only the first N rows" is on, off by default; then a note says "Showing N of
    M rows") and rows 6 and 7 (one row; off; on with fewer rows than N; on with more): the rows in order, the first
    ones, and the note only when rows were left out."""
    s = styled(env, smtp, numbers(rows), {"first_rows": first} if first else {})

    assert s.texts() == [[f"row {i}"] for i in range(1, shown + 1)]
    assert s.note == note


@pytest.mark.invariant("TS-7")
def test_a_templates_own_500_row_cut_does_not_apply_to_the_stylizers_table(env, smtp):
    """TS-7 (a template's own 500-row cut does not apply to the Stylizer's table) and row 8: 600 rows through an HTML
    Template whose Max table rows is 500 (its default) show whole in the email, with no note."""
    html, mail = through_a_template(env, smtp, "Rows:<br>{{styled}}", numbers(600))

    s = read(mail)
    assert s.texts() == [[f"row {i}"] for i in range(1, 601)] and s.note is None
    assert "of 600 rows" not in mail


@pytest.mark.invariant("TS-7")
def test_ten_thousand_rows_are_all_written_in_bounded_time_and_size(env, smtp, record_property):
    """Row 6 (10,000 rows: time and size measured): every row is in the Html and the email; the Stylizer's own run
    takes under 10 s (a few tenths of a second expected; Windows CI pauses runs up to 0.6 s) and its Html is under
    1,000 bytes a cell (each cell's style holds at most the fixed list's properties, about 600 bytes at their
    longest). The measures are kept in the test's report."""
    code = ('table = pl.DataFrame({"n": range(10_000), "region": [f"r{i % 7}" for i in range(10_000)], '
            '"total": [i * 1.5 for i in range(10_000)]})')
    sent = len(smtp.messages)

    result, failed = run_here(env, stylizer_flow(env, code))

    assert result.status == "success" and failed == {}, failed
    [(started, finished)] = env.query("SELECT started, finished FROM blocks WHERE run_id=? AND block=?",
                                      result.run_id, STYLIZE)
    from datetime import datetime
    seconds = (datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds()
    html = result.outputs[STYLIZE, "html"].html
    size = len(html.encode("utf-8"))
    record_property("stylizer_seconds", seconds)
    record_property("html_bytes", size)
    assert_on_the_fixed_list(html)
    s = read(html)
    assert len(s.rows) == 10_000 and s.note is None and s.rows[-1][0].text == "9,999"
    assert seconds < 10, f"the Stylizer took {seconds:.1f} s for 10,000 rows"
    assert size < 1_000 * 3 * 10_001, f"{size:,} bytes for 30,003 cells"
    mail = html_of(smtp.messages[sent])
    assert len(read(mail).rows) == 10_000


@pytest.mark.invariant("TS-7")
def test_fifty_columns_are_all_shown_in_the_tables_order(env, smtp):
    """Row 6 (50 columns)."""
    s = styled(env, smtp, 'table = pl.DataFrame({f"c{i:02d}": [i, i + 100] for i in range(1, 51)})')

    assert s.names == [f"c{i:02d}" for i in range(1, 51)]
    assert s.texts() == [[str(i) for i in range(1, 51)], [str(i + 100) for i in range(1, 51)]]


# --- TS-10, row 6: columns matched by name ---------------------------------------------------------------------------

@pytest.mark.invariant("TS-10")
def test_column_settings_follow_the_columns_name_not_its_place(env, smtp):
    """TS-10 (columns are matched by name): the same settings on two tables holding the same columns in other orders
    style the column of that name in both."""
    settings = {"columns": {"Stores": {"fill": "#ffff00", "header": "Shops"}}}
    path = write_flow(env.root / "flow.yaml", {
        "one": python_table(BASIC), "two": python_table('table = pl.DataFrame({"Stores": [7], "Region": ["EU"]})'),
        "first": stylizer(settings), "second": stylizer(settings)},
        ["one.table -> first.table", "two.table -> second.table"])

    result, failed = run_here(env, path)

    assert result.status == "success" and failed == {}, failed
    for block, names in (("first", ["Region", "Shops"]), ("second", ["Shops", "Region"])):
        html = result.outputs[block, "html"].html
        assert_on_the_fixed_list(html)
        s = read(html)
        assert s.names == names
        assert {c.style.get("background-color") for c in s.column("Shops")} == {"#ffff00"}
        assert "#ffff00" not in {c.style.get("background-color") for c in s.column("Region")}


@pytest.mark.invariant("TS-10")
@pytest.mark.invariant("TS-6")
def test_column_names_with_spaces_signs_and_other_letters_are_shown_as_typed_and_matched(env, smtp):
    """Row 6 (column names with spaces, <, & and non-English letters): each header shows the name as typed (as text),
    and a setting naming such a column styles it."""
    s = styled(env, smtp, 'table = pl.DataFrame({"Zürich <x> & y": ["a", "b"], "東京 sales": [1, 2]})',
               {"columns": {"Zürich <x> & y": {"fill": "#ffff00"}}})

    assert s.names == ["Zürich <x> & y", "東京 sales"]
    assert [c.style.get("background-color") for c in s.column("Zürich <x> & y")] == ["#ffff00", "#ffff00"]


@pytest.mark.invariant("TS-10")
def test_two_columns_with_the_same_name_both_show_under_the_names_the_table_holds(env, smtp):
    """Row 6 (two columns with the same name): a query giving two columns named x; the table that reaches the
    Stylizer names them as it does, and both show, each under its name, a setting naming the second styling only it."""
    blocks = {"data": {"type": "data.duckdb_sql", "config": {"inputs": [], "sql": "select 'a' as x, 'b' as x"}},
              STYLIZE: stylizer()}
    result, failed = run_here(env, write_flow(env.root / "flow.yaml", blocks, ["data.result -> stylize.table"]))
    assert result.status == "success" and failed == {}, failed
    names = list(result.outputs["data", "result"].schema)
    assert len(names) == 2
    blocks[STYLIZE] = stylizer({"columns": {names[1]: {"fill": "#ffff00"}}})

    result, failed = run_here(env, write_flow(env.root / "flow.yaml", blocks, ["data.result -> stylize.table"]))

    assert result.status == "success" and failed == {}, failed
    html = result.outputs[STYLIZE, "html"].html
    assert_on_the_fixed_list(html)
    s = read(html)
    assert s.names == names and s.texts() == [["a", "b"]]
    assert [c.style.get("background-color") for c in s.rows[0]][1] == "#ffff00"
    assert s.rows[0][0].style.get("background-color") != "#ffff00"


MISSING = {
    "a column setting": ({"columns": {"Cost": {"fill": "#ffff00"}}}, "Columns: "),
    "the order": ({"order": ["Cost", "Region"]}, "Order: "),
    "a rule": ({"rules": [{"columns": ["Cost"], "kind": "above", "a": 1, "fill": "#ffff00"}]}, "Rules: rule 1 (above)"),
}


@pytest.mark.invariant("TS-10")
@pytest.mark.parametrize("settings, named", list(MISSING.values()), ids=list(MISSING))
def test_a_setting_or_rule_naming_a_column_the_table_lacks_fails_the_run_naming_both(env, smtp, settings, named):
    """TS-10 (a setting or rule naming a column the table does not have fails the run, naming the setting or rule and
    the column): the Stylizer fails, its error starting with the setting (or the rule, by number and kind) and saying
    Cost is not in this table; nothing is sent."""
    result, failed = run_here(env, stylizer_flow(env, BASIC, settings))

    assert result.status == "failed" and list(failed) == [STYLIZE], failed
    error = failed[STYLIZE]
    assert error.startswith(named) and "Cost" in error and "not in this table" in error, error
    assert smtp.messages == []


# --- TS-14, row 16: columns ------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-14")
def test_a_columns_header_text_shows_and_its_data_name_still_names_it(env, smtp):
    """TS-14 (a header text; the data's name stays the same) and row 16 (header text; moved): the header shows the
    text set, as text; the order and a rule still name the column by its data name."""
    s = styled(env, smtp, BASIC, {"columns": {"Stores": {"header": "Shops <n> & co"}}, "order": ["Stores"],
                                  "rules": [{"columns": ["Stores"], "kind": "above", "a": 10, "fill": "#c6efce"}]})

    assert s.names == ["Shops <n> & co", "Region"]
    assert [c.style.get("background-color") == "#c6efce" for c in s.column("Shops <n> & co")] == [
        True, False, True, False]


@pytest.mark.invariant("TS-14")
def test_the_order_moves_the_columns_it_names_first_and_the_rest_follow_in_the_tables_order(env, smtp):
    """TS-14 (an order) and row 16 (moved)."""
    s = styled(env, smtp, 'table = pl.DataFrame({"a": [1], "b": [2], "c": [3], "d": [4]})', {"order": ["c", "a"]})

    assert s.names == ["c", "a", "b", "d"] and s.texts() == [["3", "1", "2", "4"]]


@pytest.mark.invariant("TS-14")
def test_a_hidden_column_is_left_out_and_can_still_drive_a_whole_row_rule(env, smtp):
    """TS-14 (a Show tick; a hidden column can still drive a whole-row rule) and row 16 (hidden; a hidden column
    driving a whole-row rule): flag hidden, a whole-row rule on flag being late fills every shown cell of those rows,
    and only those."""
    code = ('table = pl.DataFrame({"Region": ["EU", "US", "APAC"], "Stores": [1, 2, 3], '
            '"flag": ["late", "ok", "late"]})')
    s = styled(env, smtp, code, {"columns": {"flag": {"show": False}}, "rules": [
        {"columns": ["flag"], "row": True, "kind": "equal_to", "a": "late", "fill": "#ffc7ce"}]})

    assert s.names == ["Region", "Stores"] and s.texts() == [["EU", "1"], ["US", "2"], ["APAC", "3"]]
    assert [[c.style.get("background-color") == "#ffc7ce" for c in row] for row in s.rows] == [
        [True, True], [False, False], [True, True]]


@pytest.mark.invariant("TS-14")
def test_hiding_every_column_fails_the_run_saying_so(env, smtp):
    """TS-14 (at least one column stays shown) and row 16 (hiding the last shown column, refused): the run fails,
    the Stylizer's error saying every column is hidden; nothing is sent."""
    result, failed = run_here(env, stylizer_flow(env, BASIC, {"columns": {"Region": {"show": False},
                                                                          "Stores": {"show": False}}}))

    assert result.status == "failed" and list(failed) == [STYLIZE], failed
    assert failed[STYLIZE].startswith("Columns: ") and "every column is hidden" in failed[STYLIZE], failed
    assert smtp.messages == []


# --- TS-8, row 10: the editor's theme --------------------------------------------------------------------------------

@pytest.mark.invariant("TS-8")
def test_the_email_is_the_same_whether_the_editor_shows_the_dark_or_the_light_theme(env, smtp, win, qtbot):
    """TS-8 (the output does not depend on the editor's light or dark theme) and row 10 (output bytes equal): the flow
    run from the editor in the Dark theme, then in the Light one, sends emails whose HTML is the same, byte for byte,
    and shows the look set (the header's fill)."""
    from PySide6.QtWidgets import QApplication, QToolTip

    from taskloom.editor import theme
    from tests.test_lines import wait_runs
    from tests.test_paths_editor_editing import clean, settle

    path = write_flow(env.root / "themes.yaml", {
        "manual": {"type": "trigger.manual"}, "data": python_table(BASIC),
        STYLIZE: stylizer({"header": {"fill": "#123456"}, "body": {"color": "#202020"}}), "mail": MAIL},
        ["manual.start -> data.after", "data.table -> stylize.table", "stylize.html -> mail.body"])
    app = QApplication.instance()
    style, palette, tips = app.style().name(), QApplication.palette(), QToolTip.palette()
    try:
        tab = win.open_flow(path)
        settle()
        for n, name in enumerate(("Dark", "Light"), 1):
            theme.apply(name)
            win.run_flow(tab)
            wait_runs(qtbot, tab, n)
            assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
        clean(win)
    finally:
        if app.style().name() != style:
            QApplication.setStyle(style)
        QApplication.setPalette(palette)
        QToolTip.setPalette(tips)
        QApplication.processEvents()

    dark, light = (html_of(m).encode("utf-8") for m in smtp.messages)
    assert dark == light
    assert_on_the_fixed_list(dark.decode("utf-8"))
    assert {c.style.get("background-color") for c in read(dark.decode("utf-8")).header} == {"#123456"}
