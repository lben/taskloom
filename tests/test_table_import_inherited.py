"""TS-12 (stage 8c): what importing a look takes from a reference where a property CSS inherits reaches the table or
its cells from what holds them: a table or cells that say inherit or unset (border-collapse, font-family, font-weight,
font-style, text-transform, letter-spacing, line-height, text-align; vertical-align, which cells inherit from their
row when they say so), with a doctype and with none; a font-weight of normal around the header, which a browser's
own bold for a header cell is over; a padding or a border's width, style or colour of the table or its cells said
with initial, unset or revert, with and without the table's cellpadding and border attributes; text looks the table or
its cells say initial or revert for; a table's border attribute of a number written otherwise (00, -0, -1, abc); a
font name in quotes spelt as a generic one ('serif'), or empty; a font shorthand a browser ignores with a size
Taskloom cannot read (font: 1vw inherit, Arial); a border width a browser ignores with lengths Taskloom cannot read
(border-width: 1vw auto), on the cells or the table; a table's padding Taskloom cannot read after an earlier one
(padding: 4px; padding: 1vw); a value Taskloom cannot read after one it can, where nothing of that one is kept
(a table's border, margin or width, a cell's margin or width), drawn (a border with no style after one with a line; a
table's colour its cells say otherwise) or left (a third value after them); and a cell's border width Taskloom cannot
read on a side with no style (th, td { border: 1vw }), which draws no line; a cell's font-family of initial under a
font said around it; a letter-spacing below 0 in vw; a border-spacing in em under a table's font size in rem; a
column's colour Taskloom cannot read after one it can, in a .css alone; the Table look's import of a column's
colour beside a value kept; and a padding kept on the header's cells where the body's say another later.

Each page was drawn in Chromium 159 (headless Chrome, 800 x 400 px), each value read from the computed style of the
first header cell and the first body cell, the space between cells from where they stand, a row's line from a
screenshot. The import is driven through look_import.read, look_import.look and Imported.over, the calls the Stylizer's
"Import look from file…" makes (editor/stylizer.py), as tests/test_table_import_faults_more.py drives it; one case
also through the real editor window and a run of the saved flow.

What the browser draws there and Taskloom can have must be taken; nothing the reference says may be listed as
ignored by a browser, or as no look, where a browser draws it."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_import_faults import import_ended  # noqa: E402
from tests.test_table_import_faults_more import (  # noqa: E402
    BODY, COLOURED, HEAD, IN_A_DIV, PADDED, SIZED_BY_UNREAD, TWELVE, UNREAD_SIZE, drawn, imported, page)
from tests.test_table_look import this_computer  # noqa: E402
from tests.test_table_stylizer_import import open_flow, reference  # noqa: E402
from tests.test_table_stylizer_import_spacing import in_the_html  # noqa: E402
from taskloom import look_import  # noqa: E402

assert this_computer  # (a fixture these tests use: it runs by itself, the Taskloom folder a made-up one)

GRID = " th, td { padding: 4px; border: 1px solid #000000 }"
NOWHERE = ("", "")
ROW_LINE = "tr { border-bottom: 6px solid #ff0000 }"
ROW_LINE_NOT_TAKEN = ("a border on a row is not taken: write it on the cells, as td { border-bottom: 1px solid "
                      "#000000 }")

# --- borders a table collapses by inherit or unset --------------------------------------------------------------------
# Chromium: a browser's own look of a table sets border-collapse: separate, so a div's, the body's or the html's
# collapse alone leaves the cells 2 px apart; a table saying border-collapse: inherit or unset takes the collapse of
# what holds it: its computed border-collapse is collapse and its cells stand 0 px apart, across and down, with a
# doctype and with none; a row's 6 px line is then drawn under each row (with the div's collapse alone, none).

COLLAPSED_BY_INHERIT = [
    ("div { border-collapse: collapse } table { border-collapse: inherit }", IN_A_DIV, True),
    ("body { border-collapse: collapse } table { border-collapse: unset }", NOWHERE, True),
    ("html { border-collapse: collapse } table { border-collapse: inherit }", NOWHERE, True),
    ("div { border-collapse: collapse } table { border-collapse: inherit }", IN_A_DIV, False),
]
COLLAPSED_IDS = ["inherit-from-a-div", "unset-under-the-body", "inherit-from-the-html", "inherit-from-a-div-no-doctype"]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, around, doctype", COLLAPSED_BY_INHERIT, ids=COLLAPSED_IDS)
def test_borders_a_table_collapses_by_inherit_or_unset_leave_no_space_between_its_cells(tmp_path, css, around,
                                                                                         doctype):
    """A table says border-collapse: inherit or unset inside a div, a body or an html that says collapse, with a
    doctype or with none: Chromium draws its borders collapsed (computed collapse), the cells 0 px apart across and
    down. The import takes cells that touch (a space between cells of 0 px, not the 2 px of borders apart), and no line
    of Not taken says a browser ignores the collapse around the table or that inherit or unset is no look."""
    found = imported(tmp_path, page(css + GRID, around=around, doctype=doctype))

    assert found.settings["table"].get("cell_space") == 0, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("border-collapse")], found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_divs_collapse_alone_leaves_the_cells_2_px_apart(tmp_path):
    """A div around the table says border-collapse: collapse and the table says nothing of it: Chromium draws the
    borders apart (computed separate: a browser's own look of a table sets it), the cells 2 px apart. The import takes
    the 2 px and lists the div's collapse as ignored around a table. (Passes today: it keeps a fix of the cases above
    from reading the div's collapse without the table's inherit.)"""
    found = imported(tmp_path, page("div { border-collapse: collapse }" + GRID, around=IN_A_DIV))

    assert found.settings["table"].get("cell_space") == 2, (found.settings, found.not_taken)
    why = found.not_taken.get("border-collapse collapse on div", "")
    assert why.startswith("a browser ignores it around a table"), found.not_taken


IN_A_LAYOUT = ("<div><table><tr><td>", "</td></tr></table></div>")  # (a layout table, in a div)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("keyword", ["inherit", "unset"])
@pytest.mark.parametrize("css, attrs, around", [
    ("table {{ border-collapse: {k} }}", "", NOWHERE),
    ("div {{ border-collapse: collapse }} .data {{ border-collapse: {k} }}", ' class="data"', IN_A_LAYOUT),
], ids=["nothing-around", "in-a-layout-table"])
def test_a_table_saying_inherit_or_unset_for_its_collapse_with_none_held_keeps_its_cells_2_px_apart(
        tmp_path, css, attrs, around, keyword, doctype):
    """A table says border-collapse: inherit or unset and nothing around it says collapse, or it stands in a layout
    table inside a div that says collapse, with a doctype or with none: Chromium draws its borders apart (computed
    separate: the layout table's own look sets it), the cells 2 px apart across. The import takes the 2 px; no line of
    Not taken names the table's border-collapse, and the div's collapse is listed as ignored around a table."""
    found = imported(tmp_path, page(css.format(k=keyword) + GRID, attrs=attrs, around=around, doctype=doctype))

    assert found.settings["table"].get("cell_space") == 2, (found.settings, found.not_taken)
    listed = [what for what in found.not_taken if what.startswith("border-collapse")]
    assert listed == (["border-collapse collapse on div"] if around == IN_A_LAYOUT else []), found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_rows_line_under_borders_collapsed_by_inherit_is_listed_as_drawn(tmp_path):
    """A div says border-collapse: collapse, its table inherit, and its rows border-bottom: 6px solid #ff0000: Chromium
    draws the red line under each row (6 px high, 24 lines of red pixels for the four rows; none with the div's
    collapse alone). Not taken lists the row's border as a row's border with the borders collapsed (not taken: write it
    on the cells), never as one a browser ignores."""
    css = f"div {{ border-collapse: collapse }} table {{ border-collapse: inherit }} {ROW_LINE}"
    found = imported(tmp_path, page(css + PADDED, around=IN_A_DIV))

    assert found.not_taken.get("border-bottom 6px solid #ff0000 on tr") == ROW_LINE_NOT_TAKEN, found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_run_writes_no_space_between_cells_a_table_collapses_by_inherit(env, win, monkeypatch, tmp_path):
    """In the editor, Import look from file… of a page whose div says border-collapse: collapse and whose table says
    inherit (Chromium: collapsed, cells 0 px apart), then a run of the saved flow: its table's cells share their lines
    (cellspacing 0, border-collapse: collapse), and Properties lists nothing of border-collapse."""
    tab = open_flow(win, tmp_path)
    css = COLLAPSED_BY_INHERIT[0][0] + GRID

    said = import_ended(win, monkeypatch, reference(tmp_path, "collapsed.html", page(css, around=IN_A_DIV)))

    in_the_html(env, win, tab, 0)
    assert not re.search(r"•\s*border-collapse", said), said


# --- text looks the table or its cells say inherit or unset for -------------------------------------------------------
# Chromium, for each property: the value said around the table, inherited by a table saying inherit (in a div, with a
# doctype; under the body, with none: the table's inherit is over a browser's own look of a table there), or said on
# the table and inherited by cells saying inherit or unset, is the value of the header's and the body's text:
# font-family Georgia, font-weight 700, font-style italic, text-transform uppercase, letter-spacing 2px, line-height
# 30px, text-align right.

TEXT = [  # (property, value said, setting, as the import writes it)
    ("font-family", "Georgia", "font", "Georgia"),
    ("font-weight", "bold", "bold", True),
    ("font-style", "italic", "italic", True),
    ("text-transform", "uppercase", "case", "upper"),
    ("letter-spacing", "2px", "letter_spacing", 2),
    ("line-height", "30px", "line_height", 30),
    ("text-align", "right", "align", "right"),
]
INHERITING = {  # {id: (the style sheet, of the property and value, around the table, doctype)}
    "table-inherits-from-a-div": ("div {{ {p}: {v} }} table {{ {p}: inherit }}", IN_A_DIV, True),
    "cells-inherit-from-the-table": ("table {{ {p}: {v} }} th, td {{ {p}: inherit }}", NOWHERE, True),
    "cells-unset-under-the-table": ("table {{ {p}: {v} }} th, td {{ {p}: unset }}", NOWHERE, True),
    "no-doctype-table-inherits-from-the-body": ("body {{ {p}: {v} }} table {{ {p}: inherit }}", NOWHERE, False),
}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("shape", INHERITING)
@pytest.mark.parametrize("prop, value, key, setting", TEXT, ids=[prop for prop, *_ in TEXT])
def test_a_text_look_the_table_or_its_cells_inherit_is_taken(tmp_path, prop, value, key, setting, shape):
    """The table says inherit for font-family, font-weight, font-style, text-transform, letter-spacing, line-height or
    text-align, inside a div that says Georgia, bold, italic, uppercase, 2px, 30px or right (or with no doctype, under
    a body that says it), or the table says it and its cells inherit or unset: Chromium draws the header's and the
    body's text with it. The header and the body are written with it, and no line of Not taken names the property."""
    css, around, doctype = INHERITING[shape]
    found = imported(tmp_path, page(css.format(p=prop, v=value) + PADDED, around=around, doctype=doctype))

    assert drawn(found, key) == {"header": setting, "body": setting}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(prop)], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_a_vertical_alignment_the_cells_inherit_from_their_rows_is_taken(tmp_path, doctype):
    """The rows say vertical-align: top and their cells inherit, with a doctype or with none: Chromium draws the
    header's and the body's text at the top (computed top; middle when the rows say nothing). The header and the body
    are written with top, and no line of Not taken names vertical-align."""
    css = "tr { vertical-align: top } th, td { vertical-align: inherit }"
    found = imported(tmp_path, page(css + PADDED, doctype=doctype))

    assert drawn(found, "valign") == {"header": "top", "body": "top"}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("vertical-align")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_a_vertical_alignment_the_header_or_the_body_says_reaches_its_cells(tmp_path, doctype):
    """The thead says vertical-align: bottom and the tbody top, its rows and cells nothing of it, with a doctype or
    with none: Chromium draws the header's text at the bottom and the body's at the top (computed; a browser's own look
    of a row and a cell says inherit). The header is written with bottom and the body with top."""
    found = imported(tmp_path, page("thead { vertical-align: bottom } tbody { vertical-align: top }" + PADDED,
                                    doctype=doctype))

    assert drawn(found, "valign") == {"header": "bottom", "body": "top"}, (found.settings, found.not_taken)


# --- the header's bold --------------------------------------------------------------------------------------------
# Chromium: a header cell is bold by a browser's own look of it, over a weight it would inherit: under font-weight:
# normal (or 400, or a font shorthand, which says normal) on the table, a row, a div or the body, it stays 700 while the
# body's cells are 400. A header cell saying font-weight: inherit has its table's weight: 400 under a table saying
# normal, and with no doctype 400 under a body saying bold (a browser's own look of a table sets normal there).

@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, around, doctype", [
    ("table { font-weight: normal }", NOWHERE, True),
    ("tr { font-weight: normal }", NOWHERE, True),
    ("div { font-weight: normal }", IN_A_DIV, True),
    ("body { font: 14px Arial }", NOWHERE, True),
    ("table { font: 14px Arial }", NOWHERE, False),
], ids=["table-normal", "rows-normal", "div-normal", "body-font-shorthand", "table-font-shorthand-no-doctype"])
def test_a_weight_of_normal_around_the_header_leaves_it_bold(tmp_path, css, around, doctype):
    """The table, its rows, a div around it or the body say font-weight: normal, or a font shorthand that says it
    (font: 14px Arial), with a doctype or with none: Chromium draws the header's text bold (700) and the body's not
    (400). The body is written not bold, and the header is not written not bold."""
    found = imported(tmp_path, page(css + PADDED, around=around, doctype=doctype))

    bold = drawn(found, "bold")
    assert bold["header"] is not False and bold["body"] is False, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, doctype", [
    ("table { font-weight: normal } th { font-weight: inherit }", True),
    ("body { font-weight: bold } th { font-weight: inherit }", False),
], ids=["table-normal", "body-bold-no-doctype"])
def test_a_header_that_inherits_a_weight_of_normal_is_not_bold(tmp_path, css, doctype):
    """The header's cells say font-weight: inherit under a table saying normal, or with no doctype under a body saying
    bold: Chromium draws the header's text not bold (400). The header is written not bold, and no line of Not taken
    names the header's font-weight: inherit."""
    found = imported(tmp_path, page(css + PADDED, doctype=doctype))

    assert drawn(found, "bold")["header"] is False, (found.settings, found.not_taken)
    assert "font-weight inherit on th" not in found.not_taken, found.not_taken


# --- padding and borders of initial, unset or revert ------------------------------------------------------------------
# Chromium: padding and a border's width, style and colour are not inherited, so initial and unset give their first
# values, and revert a browser's own look, which says none of them for a table or its cells and drops what the table's
# attributes say (cellpadding="6", border="1") too: padding 0, a border of medium width (3 px), of the text's colour
# (currentcolor), of no style (none). Each page below is drawn as the page that says that value instead: the computed
# padding and border of the table, the first th and the first td alike, on every pair.

KEYWORDS = ["initial", "unset", "revert"]
DRAWN_AS = {"padding": "0", "padding-left": "0", "padding-top": "0", "border-width": "medium",
            "border-left-width": "medium", "border-style": "none", "border-bottom-style": "none",
            "border-color": "currentcolor", "border-right-color": "currentcolor"}
CELLS_LINED = "th, td { padding: 4px; border: 1px solid #000000 }"
TABLE_BOXED = "table { border: 2px solid #ff0000; padding: 5px } th, td { padding: 4px }"
ATTRIBUTES = ' cellpadding="6" border="1"'


def alike(tmp_path, css: str, plain: str, attrs: str = "") -> tuple:
    """The settings and Not taken of "Import look from file…" of a page under `css`, then of one under `plain`, which
    a browser draws as it, each with text of #1f4e79 and the table attributes `attrs`."""
    found = imported(tmp_path, page(css + COLOURED, attrs=attrs))
    plain_page = imported(tmp_path, page(plain + COLOURED, attrs=attrs), name="alike.html")
    return (found.settings, found.not_taken), (plain_page.settings, plain_page.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("keyword", KEYWORDS)
@pytest.mark.parametrize("prop", ["padding", "padding-left", "border-width", "border-left-width", "border-style",
                                  "border-bottom-style", "border-color", "border-right-color"])
def test_a_cells_padding_or_border_part_of_a_keyword_is_imported_as_a_browser_draws_it(tmp_path, prop, keyword):
    """Cells say padding: 4px and border: 1px solid #000000, then padding, padding-left, border-width,
    border-left-width, border-style, border-bottom-style, border-color or border-right-color of initial, unset or
    revert: Chromium draws them as the page that says 0, 0, medium (3 px), medium, none, none, currentcolor (#1f4e79,
    the text's) or currentcolor there. The import gives that page's settings and Not taken: no line says the keyword
    is not a look a table here can have or not a style, and no padding or line of Taskloom's own look stands where
    the reference draws its own."""
    said, plain = alike(tmp_path, f"{CELLS_LINED} th, td {{ {prop}: {keyword} }}",
                        f"{CELLS_LINED} th, td {{ {prop}: {DRAWN_AS[prop]} }}")

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("keyword", KEYWORDS)
@pytest.mark.parametrize("prop", ["padding", "padding-left", "border-style", "border-bottom-style"])
def test_a_keyword_over_the_tables_cellpadding_or_border_is_imported_as_a_browser_draws_it(tmp_path, prop, keyword):
    """A table says cellpadding="6" border="1" (cells of 6 px padding and 1 px inset lines), and its cells padding,
    padding-left, border-style or border-bottom-style of initial, unset or revert: Chromium draws no padding there, or
    no line there (revert drops what the attributes say too), as the page that says 0 or none. The import gives that
    page's settings and Not taken."""
    said, plain = alike(tmp_path, f"th, td {{ {prop}: {keyword} }}", f"th, td {{ {prop}: {DRAWN_AS[prop]} }}",
                        ATTRIBUTES)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("keyword", KEYWORDS)
@pytest.mark.parametrize("prop", ["border-width", "border-left-width", "border-color", "border-right-color"])
def test_lines_a_tables_border_attribute_gives_its_cells_are_not_written_as_none(tmp_path, prop, keyword):
    """A table says cellpadding="6" border="1" (cells of 1 px inset lines in the text's colour), and its cells
    border-width, border-left-width, border-color or border-right-color of initial, unset or revert: Chromium draws
    every line of every cell, 3 px inset where the width is said, 1 px inset #1f4e79 where the colour is. The import
    writes no line as none. (The pages that say medium or currentcolor there are drawn alike, and imported alike.)"""
    found = imported(tmp_path, page(f"th, td {{ {prop}: {keyword} }}" + COLOURED, attrs=ATTRIBUTES))

    unlined = [(scope, key) for scope, look in found.settings.items() for key, value in look.items()
               if key.startswith("border") and value == "none"]
    assert not unlined, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("keyword", KEYWORDS)
@pytest.mark.parametrize("prop", ["padding", "padding-top", "border-style"])
@pytest.mark.parametrize("css, attrs", [(TABLE_BOXED, ""), (PADDED, ATTRIBUTES)], ids=["style-sheet", "attributes"])
def test_a_tables_own_padding_or_border_style_of_a_keyword_draws_nothing_around_it(tmp_path, css, attrs, prop,
                                                                                    keyword):
    """A table says border: 2px solid #ff0000 and padding: 5px, or cellpadding="6" border="1" (a 1 px outset line
    around it), then padding, padding-top or border-style of initial, unset or revert: Chromium draws no padding there
    or no line around the table (computed 0 px, none), as the page that says 0 or none. The import gives that page's
    settings and Not taken: no line says a padding or a border is drawn around the table where none is."""
    said, plain = alike(tmp_path, f"{css} table {{ {prop}: {keyword} }}", f"{css} table {{ {prop}: {DRAWN_AS[prop]} }}",
                        attrs)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_a_tables_border_width_with_no_style_gives_its_cells_no_lines(tmp_path, doctype):
    """A table says border-width: 2px and no border-style, its cells nothing of their lines, with a doctype or with
    none: Chromium draws no line around the table or on its cells (computed 0 px, none). The table is written with
    no lines, not with Taskloom's own."""
    found = imported(tmp_path, page("table { border-width: 2px }" + PADDED, doctype=doctype))

    assert found.settings["table"].get("borders") == "none", (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
def test_cells_saying_only_their_lines_style_beside_border_1_are_written_with_1_px_lines(tmp_path):
    """A table says border="1" and its cells border-style: dashed: Chromium draws each cell's lines 1 px dashed, in
    the text's colour (computed). The cells are written with 1 px dashed #000000 lines."""
    found = imported(tmp_path, page("th, td { border-style: dashed }" + PADDED, attrs=' border="1"'))

    line = {"width": 1, "style": "dashed", "color": "#000000"}
    assert drawn(found, "border") == {"header": line, "body": line}, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
def test_cells_lines_a_border_attribute_draws_inset_say_how_to_write_their_style(tmp_path):
    """A table says border="1" and its cells border-width: 2px: Chromium draws each cell's lines 2 px inset (computed).
    The width is listed as a line the border attribute draws inset, with how to write its style instead."""
    found = imported(tmp_path, page("th, td { border-width: 2px }" + PADDED, attrs=' border="1"'))

    why = found.not_taken.get("border-width 2px on th, td", "")
    assert why.startswith("the table's border attribute draws this line inset"), found.not_taken
    assert why.endswith("write its style, as td { border-style: solid }"), found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_cells_border_in_rem_is_of_the_pages_font_size(tmp_path):
    """The html says font-size: 20px and the cells border: 0.1rem solid #000000: Chromium draws each cell's lines
    2 px solid (computed). The cells are written with 2 px lines."""
    found = imported(tmp_path, page("html { font-size: 20px } th, td { border: 0.1rem solid #000000 }" + PADDED))

    line = {"width": 2, "style": "solid", "color": "#000000"}
    assert drawn(found, "border") == {"header": line, "body": line}, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
def test_a_space_between_cells_in_rem_is_of_the_pages_font_size(tmp_path):
    """The html says font-size: 20px and the table border-spacing: 0.25rem: Chromium draws its cells 5 px apart
    (computed, and where they stand), not the 4 px of a page at 16 px. The table is written with 5 px between its
    cells, and Not taken has no line of the space."""
    found = imported(tmp_path, page("html { font-size: 20px } table { border-spacing: 0.25rem }" + PADDED))

    assert found.settings["table"].get("cell_space") == 5, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("border-spacing")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, key, px", [("letter-spacing: 0.1rem", "letter_spacing", 2),
                                          ("line-height: 1.5rem", "line_height", 30)],
                         ids=["letter-spacing", "line-height"])
def test_letters_or_lines_spaced_in_rem_are_of_the_pages_font_size(tmp_path, css, key, px):
    """The html says font-size: 20px and the cells letter-spacing: 0.1rem or line-height: 1.5rem: Chromium draws
    their letters 2 px apart, or their lines 30 px high (computed), not the 1.6 px or 24 px of a page at 16 px. The
    header and the body are written with them, and Not taken has no line of the rem."""
    found = imported(tmp_path, page(f"html {{ font-size: 20px }} th, td {{ {css} }}" + PADDED))

    assert drawn(found, key) == {"header": px, "body": px}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if "rem " in what], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, key", [("padding: 0em", "padding_top"), ("letter-spacing: 0em", "letter_spacing")],
                         ids=["padding", "letter-spacing"])
def test_0_em_under_a_font_size_taskloom_cannot_read_is_0_px(tmp_path, css, key):
    """The table says font-size: calc(12px), a size Taskloom cannot read, and its cells padding: 0em or
    letter-spacing: 0em: 0 of any font size, which Chromium draws 0 px (computed). The header and the body are written
    with 0 px, and Not taken has no line of the 0em: it is not a size a browser works out from that font size."""
    found = imported(tmp_path, page(f"{TWELVE} th, td {{ {css} }}" + COLOURED))

    assert drawn(found, key) == {"header": 0, "body": 0}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if "0em" in what], found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_space_between_cells_in_em_of_the_tables_unread_font_size_lists_that_font_size(tmp_path):
    """The table says font-size: 2vw and border-spacing: 0.5em, and its cells font-size: 12px: Chromium draws the
    cells 10 px apart in a window 1000 px wide (computed), half the table's font size, which Taskloom cannot know (the
    cells' own 12 px is not what the space is of). Not taken lists the space, saying a browser works it out from a
    font size Taskloom cannot read, and that font size with its own why, so it can be written in px."""
    found = imported(tmp_path, page("table { font-size: 2vw; border-spacing: 0.5em } th, td { font-size: 12px }"
                                    + COLOURED))

    assert found.not_taken.get("border-spacing 0.5em on table") == SIZED_BY_UNREAD, found.not_taken
    assert found.not_taken.get("font-size 2vw on table") == UNREAD_SIZE, found.not_taken


# --- text looks the table or its cells say initial or revert for ------------------------------------------------------
# Chromium: initial gives a text look its first value (font-weight 400, font-style normal, text-transform none,
# letter-spacing normal, text-align start, color black, vertical-align baseline), and revert a browser's own look,
# which says no text look for a table (with no doctype: font-weight, font-style, line-height and text-align of their
# first values) and none for a cell but a header's bold, a header's centring (where what holds it says start) and
# vertical-align: inherit; so with revert the cells' text keeps what is said around them. A line under text said around
# a cell is drawn under its text whatever the cell or the table say: each such page's screenshot is the one of the page
# that says no keyword.

KEYWORD_SHAPES = {  # {id: (the style sheet, of the property, value and keyword, around the table, doctype)}
    "cells": ("table {{ {p}: {v} }} th, td {{ {p}: {k} }}", NOWHERE, True),
    "cells-no-doctype": ("table {{ {p}: {v} }} th, td {{ {p}: {k} }}", NOWHERE, False),
    "table-in-a-div": ("div {{ {p}: {v} }} table {{ {p}: {k} }}", IN_A_DIV, True),
    "table-no-doctype": ("body {{ {p}: {v} }} table {{ {p}: {k} }}", NOWHERE, False),
}


def each_shape(prop: str, value: str, key: str, keyword: str, *drawn_in: tuple) -> list:
    """The cases of `prop`: `value` said around the cells or the table, which say `keyword`, the header's and the
    body's text drawn as `drawn_in` (header, body), one in each of KEYWORD_SHAPES' order (None: none there)."""
    return [pytest.param(prop, value, key, keyword, shape, *found, id=f"{prop}-{value}-{keyword}-{shape}")
            for shape, found in zip(KEYWORD_SHAPES, drawn_in) if found]


BOTH = {True: (True, True), False: (False, False)}
KEYWORD_TEXT = [
    *each_shape("font-family", "Georgia", "font", "revert", *[("Georgia", "Georgia")] * 4),
    *each_shape("font-weight", "bold", "bold", "initial", BOTH[False], BOTH[False], (True, False), (True, False)),
    *each_shape("font-weight", "bold", "bold", "revert", BOTH[True], BOTH[True], BOTH[True], (True, False)),
    *each_shape("font-weight", "normal", "bold", "revert", (True, False), (True, False)),
    *each_shape("font-style", "italic", "italic", "initial", *[BOTH[False]] * 4),
    *each_shape("font-style", "italic", "italic", "revert", BOTH[True], BOTH[True], BOTH[True], BOTH[False]),
    *each_shape("text-transform", "uppercase", "case", "initial", *[("as_typed", "as_typed")] * 4),
    *each_shape("text-transform", "uppercase", "case", "revert", *[("upper", "upper")] * 4),
    *each_shape("letter-spacing", "2px", "letter_spacing", "initial", *[(0, 0)] * 4),
    *each_shape("letter-spacing", "2px", "letter_spacing", "revert", *[(2, 2)] * 4),
    *each_shape("line-height", "30px", "line_height", "revert", *[(30, 30)] * 3),
    *each_shape("text-align", "right", "align", "initial", *[("left", "left")] * 2, *[("center", "left")] * 2),
    *each_shape("text-align", "right", "align", "revert", *[("right", "right")] * 3, ("center", "left")),
    *each_shape("color", "#800000", "color", "initial", *[("#000000", "#000000")] * 4),
    *each_shape("text-decoration-line", "underline", "line", "initial", *[("underline", "underline")] * 4),
    *each_shape("text-decoration-line", "underline", "line", "revert", *[("underline", "underline")] * 4),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("prop, value, key, keyword, shape, header, body", KEYWORD_TEXT)
def test_a_text_look_the_table_or_its_cells_say_initial_or_revert_for_is_imported_as_a_browser_draws_it(
        tmp_path, prop, value, key, keyword, shape, header, body):
    """The table says font-family Georgia, font-weight bold or normal, font-style italic, text-transform uppercase,
    letter-spacing 2px, line-height 30px, text-align right, color #800000 or text-decoration-line underline, and its
    cells initial or revert for it, with a doctype or with none; or a div around the table says it (with no doctype,
    the body) and the table initial or revert. Chromium draws the header's and the body's text as each case says
    (computed): Georgia with revert; 400 with initial on the cells, the header 700 and the body 400 with initial on
    the table or with revert under normal; normal and italic as said around for initial and revert; none and
    uppercase; normal (0) and 2px; 30px; start (left) on the cells for initial, the header centred and the body at
    start for initial on the table, right for revert; black for initial; and the underline said around, drawn under
    the cells' text whatever they say. With no doctype a table's revert gives a browser's own look's 400, normal and
    start there. The header and the body are written with that, and no line of Not taken names the keyword."""
    css, around, doctype = KEYWORD_SHAPES[shape]
    found = imported(tmp_path, page(css.format(p=prop, v=value, k=keyword) + PADDED, around=around, doctype=doctype))

    assert drawn(found, key) == {"header": header, "body": body}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(f"{prop} {keyword}")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_cells_saying_vertical_align_revert_are_at_the_top_their_rows_say(tmp_path, doctype):
    """The rows say vertical-align: top and their cells revert, with a doctype or with none: Chromium draws the
    header's and the body's text at the top (computed top: a browser's own look of a cell says inherit). The header
    and the body are written with top, and no line of Not taken names the cells' vertical-align."""
    found = imported(tmp_path, page("tr { vertical-align: top } th, td { vertical-align: revert }" + PADDED,
                                    doctype=doctype))

    assert drawn(found, "valign") == {"header": "top", "body": "top"}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("vertical-align")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_cells_saying_vertical_align_initial_are_listed_as_drawn_at_the_baseline(tmp_path, doctype):
    """The rows say vertical-align: top and their cells initial, with a doctype or with none: Chromium draws the
    header's and the body's text at the baseline (computed baseline), which no setting here is. As for cells saying
    vertical-align: baseline, a line of Not taken names the cells' vertical-align as not one of the looks a table here
    can have, and neither the header nor the body is written with top."""
    found = imported(tmp_path, page("tr { vertical-align: top } th, td { vertical-align: initial }" + PADDED,
                                    doctype=doctype))

    whys = [why for what, why in found.not_taken.items() if what.startswith("vertical-align")]
    assert whys == ["not one of the looks a table here can have"], found.not_taken
    assert "top" not in drawn(found, "valign").values(), found.settings


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_cells_saying_vertical_align_unset_are_listed_as_drawn_at_the_baseline(tmp_path, doctype):
    """The rows say vertical-align: top and their cells unset, with a doctype or with none: vertical-align is not
    inherited, so Chromium draws the header's and the body's text at the baseline (computed baseline), as for
    initial, which no setting here is. A line of Not taken names the cells' vertical-align as not one of the looks a
    table here can have, and neither the header nor the body is written with top."""
    found = imported(tmp_path, page("tr { vertical-align: top } th, td { vertical-align: unset }" + PADDED,
                                    doctype=doctype))

    whys = [why for what, why in found.not_taken.items() if what.startswith("vertical-align")]
    assert whys == ["not one of the looks a table here can have"], found.not_taken
    assert "top" not in drawn(found, "valign").values(), found.settings


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("css, key, header, listed", [
    ("th { font-weight: initial }", "bold", False, None),
    ("th { text-align: initial }", "align", "left", None),
    ("th, td { vertical-align: initial }", "valign", None, "vertical-align initial on th, td"),
    ("th, td { vertical-align: unset }", "valign", None, "vertical-align unset on th, td"),
], ids=["header-weight", "header-align", "vertical-align-initial", "vertical-align-unset"])
def test_a_cells_own_look_reset_by_initial_with_nothing_said_around_is_as_a_browser_draws_it(tmp_path, css, key, header,
                                                                                           listed, doctype):
    """The header's cells say font-weight or text-align: initial, or all cells vertical-align: initial or unset, and
    nothing around them says it, with a doctype or with none: Chromium draws the header 400 (not its own bold) or at
    the start (not its own centre), or the cells' text at the baseline (not their own middle; computed). The header is
    written not bold or on the left, and the body as the page says nothing; for vertical-align a line of Not taken
    names it as not one of the looks a table here can have, and nothing is written."""
    found = imported(tmp_path, page(css + PADDED, doctype=doctype))

    assert drawn(found, key) == {"header": header, "body": None}, (found.settings, found.not_taken)
    whys = {what: why for what, why in found.not_taken.items() if what.startswith(("font-weight", "text-align",
                                                                                     "vertical-align"))}
    assert whys == ({listed: "not one of the looks a table here can have"} if listed else {}), found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("where", ["td", "table"])
@pytest.mark.parametrize("prop", ["font-family", "font-weight", "font-style", "text-transform", "letter-spacing",
                                  "line-height", "text-align", "color"])
def test_a_text_look_of_initial_with_nothing_said_around_it_is_imported_as_not_said(tmp_path, prop, where, doctype):
    """The body's cells or the table say font-family, font-weight, font-style, text-transform, letter-spacing,
    line-height, text-align or color: initial, and nothing around them says it, with a doctype or with none: its
    first value is what a browser draws there anyway, so Chromium draws the header and the body as on the page that
    says none (computed alike: the header bold and centred, the body 400 at start, both in Times and black). The
    import takes the same settings and the same Not taken as from that page."""
    said = imported(tmp_path, page(f"{where} {{ {prop}: initial }}" + PADDED, doctype=doctype))
    plain = imported(tmp_path, page(PADDED, doctype=doctype), name="plain.html")

    assert (said.settings, said.not_taken) == (plain.settings, plain.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, around, doctype, header, body", [
    pytest.param("table { font-family: Georgia } th, td { font-family: initial }", NOWHERE, True, None, None,
                 id="cells"),
    pytest.param("table { font-family: Georgia } th, td { font-family: initial }", NOWHERE, False, None, None,
                 id="cells-no-doctype"),
    pytest.param("table { font-family: Georgia } td { font-family: initial }", NOWHERE, True, "Georgia", None,
                 id="body-cells"),
    pytest.param("table { font-family: Georgia } th { font-family: initial }", NOWHERE, True, None, "Georgia",
                 id="header-cells"),
    pytest.param("div { font-family: Georgia } table { font-family: initial }", IN_A_DIV, True, None, None,
                 id="table-in-a-div"),
    pytest.param("body { font-family: Georgia } table { font-family: initial }", NOWHERE, False, None, None,
                 id="table-no-doctype"),
])
def test_a_font_family_of_initial_under_a_font_said_around_is_listed_as_a_font_not_taken(tmp_path, css, around,
                                                                                         doctype, header, body):
    """A table says font-family Georgia and its cells (or its header's or its body's cells) initial, with a doctype or
    with none; or a div around the table says it (with no doctype, the body) and the table initial. Chromium draws
    those cells' text in its own default font, not Georgia (computed Times: the same screenshot as the page saying
    font-family: Times there, not the one saying inherit). As for that page, those cells are not written with
    Georgia (the others are) and a line of Not taken names their font-family initial and says Arial is kept."""
    found = imported(tmp_path, page(css + PADDED, around=around, doctype=doctype))

    assert drawn(found, "font") == {"header": header, "body": body}, (found.settings, found.not_taken)
    whys = [why for what, why in found.not_taken.items() if what.startswith("font-family initial")]
    assert len(whys) == 1 and whys[0].endswith("Arial kept"), found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("face", ["Georgia, inherit", "inherit, Arial", "Foo, Initial, Arial", "Georgia, unset",
                                  "Georgia, REVERT", "Georgia, revert-layer", "Georgia, default", "initial"])
def test_a_font_face_naming_a_keyword_every_property_takes_is_ignored_as_a_browser_ignores_it(tmp_path, face):
    """A table says font-family: Courier New and each of its cells holds its text in <font face="…">: a list of fonts
    naming inherit, initial, unset, revert, revert-layer or default (in capitals or not), or initial alone. Chromium
    reads a face as a font-family and ignores one no font-family can be, so the text is drawn in Courier New
    (computed; with face="Georgia, Arial" it is Georgia), as it ignores font-family: Georgia, inherit in a style
    sheet. The header and the body are written with Courier New, and a line of Not taken names the face and says a
    browser ignores it."""
    cells = f'<tr><th><font face="{face}">Name</font></th></tr><tr><td><font face="{face}">1</font></td></tr>'
    found = imported(tmp_path, page("table { font-family: Courier New }", inner=cells))

    assert drawn(found, "font") == {"header": "Courier New", "body": "Courier New"}, (found.settings, found.not_taken)
    assert found.not_taken.get(f"face {face} on font", "").startswith("a browser ignores it"), found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, face, name", [
    ("th, td { font-family: 'inherit', Arial }", None, "inherit"),
    ('th, td { font-family: "initial", Arial }', None, "initial"),
    ("th, td { font-family: 'UNSET', Arial }", None, "UNSET"),
    ("th, td { font: 12px 'inherit', Arial }", None, "inherit"),
    ("", "'unset', Arial", "unset"),
])
def test_a_quoted_font_name_spelt_as_a_keyword_is_listed_as_any_font_not_on_every_pc(tmp_path, css, face, name):
    """A table says font-family: Courier New and its cells name a font in quotes spelt as a keyword, then Arial: in a
    font-family ('inherit', Arial; "initial", Arial; 'UNSET', Arial), in a font shorthand, or in <font face="'unset',
    Arial">. A name in quotes is a font's name, never a keyword: Chromium computes font-family "inherit", Arial and
    draws the text in Arial (as wide as in Arial, narrower than in Courier New), as it does for 'Foo', Arial. So the
    header and the body are written with Arial, and a line of Not taken names the quoted font as not on every PC,
    as it names Foo."""
    cells = ('<tr><th><font face="{0}">Name</font></th></tr><tr><td><font face="{0}">1</font></td></tr>'.format(face)
             if face else "<tr><th>Name</th></tr><tr><td>1</td></tr>")
    found = imported(tmp_path, page(f"table {{ font-family: Courier New }} {css}", inner=cells))

    assert drawn(found, "font") == {"header": "Arial", "body": "Arial"}, (found.settings, found.not_taken)
    assert found.not_taken.get(f"font-family {name}") == "not on every PC; Arial taken", found.not_taken


TAKEN, KEPT = "not on every PC; Arial taken", "not on every PC; Arial kept"
FACES = '<tr><th><font face="{0}">Name</font></th></tr><tr><td><font face="{0}">1</font></td></tr>'
ONE_EACH = "<tr><th>Name</th></tr><tr><td>1</td></tr>"
COURIER = "table { font-family: Courier New } "


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, face, font, listed", [
    pytest.param(COURIER + "th, td { font-family: 'serif', Arial }", None, "Arial", {"serif": TAKEN},
                 id="cells-serif-then-arial"),
    pytest.param(COURIER + "th, td { font-family: 'monospace', Arial }", None, "Arial", {"monospace": TAKEN},
                 id="cells-monospace-then-arial"),
    pytest.param(COURIER + "th, td { font: 12px 'serif', Arial }", None, "Arial", {"serif": TAKEN},
                 id="cells-font-shorthand"),
    pytest.param("table { font-family: 'serif', Arial }", None, "Arial", {"serif": TAKEN}, id="table-serif-then-arial"),
    pytest.param(COURIER, "'serif', Arial", "Arial", {"serif": TAKEN}, id="face-serif-then-arial"),
    pytest.param(COURIER + "th, td { font-family: 'sans-serif' }", None, None, {"sans-serif": KEPT},
                 id="cells-sans-serif"),
    pytest.param(COURIER + 'th, td { font-family: "sans-serif", x }', None, None, {"sans-serif": KEPT, "x": KEPT},
                 id="cells-sans-serif-then-x"),
    pytest.param("table { font-family: 'sans-serif' }", None, None, {"sans-serif": KEPT}, id="table-sans-serif"),
    pytest.param(COURIER, "'sans-serif'", None, {"sans-serif": KEPT}, id="face-sans-serif"),
    pytest.param(COURIER, "&quot;sans-serif&quot;, x", None, {"sans-serif": KEPT, "x": KEPT},
                 id="face-sans-serif-then-x"),
])
def test_a_quoted_font_name_spelt_as_a_generic_one_is_listed_as_any_font_not_on_every_pc(tmp_path, css, face, font,
                                                                                          listed):
    """The cells or the table name a font in quotes spelt as a generic one (serif, sans-serif, monospace): in a
    font-family, in a font shorthand, or in a <font face> around each cell's text; then Arial, x, or nothing. A name
    in quotes is a font's name, never the generic: Chromium computes font-family "serif", Arial and draws the text
    in Arial (the same screenshot as the page saying Arial there, 12 px Arial for font: 12px); for 'sans-serif' alone
    or "sans-serif", x it draws its own font (computed "sans-serif"; the same screenshot as the page saying 'Foo' or
    Times there, not the one of sans-serif unquoted, which draws Helvetica). So Arial is taken where it follows, and
    kept where nothing follows, as for 'Foo'; and a line of Not taken names each quoted font as not on every PC, as it
    names Foo and x."""
    found = imported(tmp_path, page(css + PADDED, inner=FACES.format(face) if face else ONE_EACH))

    assert drawn(found, "font") == {"header": font, "body": font}, (found.settings, found.not_taken)
    named = {what.removeprefix("font-family "): why for what, why in found.not_taken.items()
             if what.startswith("font-family ")}
    assert named == listed, found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_font_family_of_an_empty_name_in_quotes_is_listed_as_a_font_not_taken(tmp_path):
    """A table says font-family: Courier New and its cells font-family: '' (a font's name, empty). Chromium takes it
    (computed "") and draws the text in its own font (the same screenshot as the page saying 'Foo' there), not in
    Courier New. As for 'Foo', the header and the body are not written with Courier New, and a line of Not taken names
    the cells' font-family and says Arial is kept."""
    found = imported(tmp_path, page(COURIER + "th, td { font-family: '' }" + PADDED, inner=ONE_EACH))

    assert drawn(found, "font") == {"header": None, "body": None}, (found.settings, found.not_taken)
    whys = [why for what, why in found.not_taken.items() if what.startswith("font-family")]
    assert len(whys) == 1 and whys[0].endswith("Arial kept"), found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, font, what", [
    pytest.param(COURIER + "th, td { font: 1vw inherit, Arial }" + PADDED, "Courier New",
                 "font 1vw inherit, Arial on th, td", id="cells-keyword-in-the-list"),
    pytest.param(COURIER + "th, td { font: 1vw Arial, inherit }" + PADDED, "Courier New",
                 "font 1vw Arial, inherit on th, td", id="cells-keyword-last"),
    pytest.param(COURIER + "th, td { font: calc(12px) inherit }" + PADDED, "Courier New",
                 "font calc(12px) inherit on th, td", id="cells-calc-and-a-keyword"),
    pytest.param(COURIER + "th, td { font: 1vw inherit, Arial }", "Courier New", "font 1vw inherit, Arial on th, td",
                 id="cells-nothing-else-said"),
    pytest.param("table { font: 1vw inherit, Arial }" + PADDED, None, "font 1vw inherit, Arial on table",
                 id="table"),
])
def test_a_font_shorthand_a_browser_ignores_with_a_size_taskloom_cannot_read_is_listed_as_ignored(tmp_path, css,
                                                                                                  font, what):
    """The cells (under a table of font-family: Courier New) or the table say a font shorthand with a size Taskloom
    cannot read (1vw, calc(12px)) and a font list no font can be: a keyword every property takes in it (1vw inherit,
    Arial; 1vw Arial, inherit; calc(12px) inherit). Chromium ignores the declaration: the cells' text is drawn in 16 px
    Courier New (computed; the same screenshot as the page saying font: 12px inherit, Arial, which the import lists as
    ignored and takes Courier New for), the table's in its own font, as if no font were said. Only that declaration
    is dropped: the import does not refuse the page, even with nothing else said in it; the header and the body are
    written with Courier New where Chromium draws it; and the line of Not taken says a browser ignores it, not that
    Taskloom cannot read it."""
    found = imported(tmp_path, page(css, inner=ONE_EACH))

    assert drawn(found, "font") == {"header": font, "body": font}, (found.settings, found.not_taken)
    assert found.not_taken.get(what, "").startswith("a browser ignores it"), found.not_taken


# --- a border width a browser ignores, written with lengths Taskloom cannot read --------------------------------------
# Chromium 159 ignores a border width no browser can take, whatever its lengths: with a keyword in it (1vw auto, 1vh
# inherit, 1vmin solid, calc(2px) none), below 0 (-1vw) or of five lengths (1vw 1vw 1vw 1vw 1vw); and a border or
# border-left with a word that is no style or colour (1vw auto, 1vh inherit, calc(2px) auto), two widths (1vmin 2px),
# two colours (1vw red blue) or a width below 0 (-1vw). Each page below is drawn as the page that says 2px auto there,
# which the import lists as ignored by a browser: the computed width and style of every side of the table, the first
# th and the first td alike, and the same screenshot (800 x 400 px: 1vw is 8 px, 1vh and 1vmin 4 px).

WIDTHS_IGNORED = ["1vw auto", "1vh inherit", "1vmin solid", "calc(2px) none", "-1vw", "1vw 1vw 1vw 1vw 1vw"]
BORDERS_IGNORED = ["1vw auto", "1vh inherit", "1vmin 2px", "calc(2px) auto", "-1vw", "1vw red blue"]
READ_IGNORED = "2px auto"


def as_ignored(tmp_path, css: str, value: str, extra: str = COLOURED) -> tuple:
    """The settings and Not taken of "Import look from file…" of a page under `css` with `value` for its @V, then of
    one with 2px auto there, each with `extra` after it and its value written … in Not taken."""
    return as_read(tmp_path, css, value, READ_IGNORED, extra)


def as_read(tmp_path, css: str, value: str, read: str, extra: str = COLOURED) -> tuple:
    """The settings and Not taken of "Import look from file…" of a page under `css` with `value` for its @V, then of
    one with `read` there, each with `extra` after it and its value written … in Not taken."""
    found = [(imported(tmp_path, page(css.replace("@V", said) + extra), name), said)
             for said, name in ((value, "said.html"), (read, "plain.html"))]
    return tuple((one.settings, {what.replace(said, "…"): why for what, why in one.not_taken.items()})
                 for one, said in found)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", WIDTHS_IGNORED)
@pytest.mark.parametrize("css, extra", [
    pytest.param("th, td { border-style: solid; border-width: @V }", COLOURED, id="width"),
    pytest.param("th, td { border-style: solid; border-width: @V }", "", id="width-nothing-else-said"),
    pytest.param("th, td { border-style: solid; border-top-width: @V }", COLOURED, id="top-width"),
    pytest.param("th, td { border-style: solid; border-color: #ff0000; border-left-width: @V }", "", id="left-width"),
    pytest.param("th, td { border-style: solid; border-width: @V; border-top-width: 2px }", "", id="then-top-width"),
])
def test_a_cells_border_width_a_browser_ignores_leaves_their_lines_3_px_wide(tmp_path, css, extra, value):
    """Cells say border-style: solid (with border-color: #ff0000, or border-top-width: 2px after), and a border-width,
    border-top-width or border-left-width a browser ignores, with lengths Taskloom cannot read (1vw auto, 1vh inherit,
    1vmin solid, calc(2px) none, -1vw, 1vw 1vw 1vw 1vw 1vw): Chromium draws every side of every cell solid, of a
    border's own medium width, 3 px (2 px on top after border-top-width: 2px), as for 2px auto there (computed; the
    same screenshots). The import gives that page's settings and Not taken: the cells' 3 px lines are written, none of
    their sides dropped; a page saying nothing else is not refused; and the width is listed as ignored by a browser,
    not as one Taskloom cannot read."""
    said, plain = as_ignored(tmp_path, css, value, extra)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("prop, value", [
    *((prop, value) for prop in ("border-width", "border-top-width") for value in WIDTHS_IGNORED),
    *((prop, value) for prop in ("border", "border-left") for value in BORDERS_IGNORED)])
def test_a_tables_border_a_browser_ignores_is_listed_as_ignored(tmp_path, prop, value):
    """The table says a border-width or border-top-width (1vw auto, 1vh inherit, 1vmin solid, calc(2px) none, -1vw,
    1vw 1vw 1vw 1vw 1vw), or a border or border-left (1vw auto, 1vh inherit, 1vmin 2px, calc(2px) auto, -1vw, 1vw red
    blue), a browser ignores, with lengths Taskloom cannot read: Chromium draws no line around the table or on its
    cells (computed 0 px none on every side of the table, the first th and the first td), as for 2px auto there (the
    same screenshots). The import gives that page's settings and Not taken: the declaration is listed as ignored by a
    browser, not dropped with no line in Not taken, and the table is not written with no lines (or no line on one side)
    as for a table whose border says a width and no style, but with Taskloom's own where the reference has none."""
    said, plain = as_ignored(tmp_path, f"table {{ {prop}: @V }}", value)

    assert said == plain


# --- a table's padding Taskloom cannot read, after an earlier one -----------------------------------------------------
# Chromium 159 draws a table's later padding around it, over the one before, as for any length: 1vw is 8 px (800 x
# 400 px), 1vh and 1vmin 4 px, calc(2px + 3px) 5 px, 10% 78.4 px (of the page's width), 1vw 2px 8 px above and below
# and 2 px beside; padding-left on the left side alone; the cells' 4 px unchanged (computed). A table here has no
# padding of its own, whatever the reference says: padding: 4px; padding: 5px is listed as padding around the table
# alone.

AROUND_PADDING = "padding around the table alone is not taken: write it on the cells, as td { padding: 4px }"
DRAWN_AROUND = ["1vw", "1vh", "1vmin", "calc(2px + 3px)", "10%"]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("before, prop, value", [
    *((before, "padding", value) for before in ("padding: 4px", "padding: 0", "padding-left: 4px")
      for value in (*DRAWN_AROUND, "1vw 2px")),
    *(("padding: 4px", "padding-left", value) for value in DRAWN_AROUND)])
def test_a_tables_padding_a_browser_draws_after_an_earlier_one_is_listed_as_around_the_table(tmp_path, before, prop,
                                                                                               value):
    """The table says a padding (4px, 0, or padding-left: 4px), then a padding or padding-left a browser draws but
    Taskloom cannot read (1vw, 1vh, 1vmin, calc(2px + 3px), 10%, 1vw 2px), its cells padding: 4px: Chromium draws the
    later one around the table, the cells' padding unchanged (computed). Not taken lists it as padding around the
    table alone, with how to write it on the cells, as for 5px there; not as one Taskloom cannot read, so the one
    before it is kept, with lengths to write: nothing of the table's padding is kept."""
    found = imported(tmp_path, page(f"table {{ {before}; {prop}: {value} }}" + PADDED))

    assert found.not_taken.get(f"{prop} {value} on table") == AROUND_PADDING, found.not_taken


# --- a value Taskloom cannot read after one it can, where nothing of that one is kept ---------------------------------
# Chromium 159 draws the later value, as for one Taskloom reads (800 x 400 px, :root saying --w: 5px and --c: #00ff00:
# 1vw is 8 px, 1vmin 4 px, calc(2px + 3px), var(--w) and env(x, 5px) 5 px; var(--c), env(x, #00ff00) and
# color-mix(in srgb, #00ff00, #00ff00) green, Canvas white; computed, and where the table and its cells stand). A table
# here has no border around it, no margin and no width in px or % of its own, and its cells no margin (a browser
# ignores it) and no width (a column's is not guessed): Not taken says of the later value what it says of it alone. A
# later border with no style draws no line on its sides, whatever its width; a table's colour, fill or font size its
# cells say otherwise is drawn in none of them, a border-spacing of collapsed borders nowhere, and a value a later one
# replaces nowhere: the import is then as for a value Taskloom reads there.

VARS = ":root { --w: 5px; --c: #00ff00 } "
LATER_LENGTHS = ["1vw", "1vmin", "calc(2px + 3px)", "var(--w)", "env(x, 5px)"]
LATER_COLOURS = ["var(--c)", "env(x, #00ff00)", "Canvas", "color-mix(in srgb, #00ff00, #00ff00)"]
READ_LENGTH, READ_COLOUR = "7px", "#008000"
AROUND_BORDER = "a border around the table alone is not taken: its cells' borders are"
UNREAD_MARGIN = "Taskloom cannot read it: write lengths or auto, as margin: 0 auto"
UNREAD_WIDTH = "Taskloom cannot read it: write a length of 0 or more, as width: 100%"
CELL_MARGIN = "a browser ignores it on a cell: the space between cells is the table's, as table { border-spacing: 4px }"
COLUMN_WIDTH = "a column's width is not guessed: set it on the column"
LINE_UNDONE = ["@E { border: 2px solid #ff0000; border: @V }", "@E { border: 2px solid #ff0000; border-top: @V }",
               "@E { border-style: solid; border-top: @V }", "@E { border-width: 2px; border-width: @V }",
               "@E { border-top-width: 2px; border-top-width: @V }"]
UNSEEN = {  # {id: (the style sheet, its later values, one Taskloom reads there, what else it says)}
    "table-colour": ("table { color: #ff0000; color: @V } th, td { color: #1f4e79 }", LATER_COLOURS, READ_COLOUR, ""),
    "table-fill": ("table { background-color: #ff0000; background-color: @V } th, td { background-color: #eeeeee }",
                   LATER_COLOURS, READ_COLOUR, ""),
    "table-size": ("table { font-size: 12px; font-size: @V } th, td { font-size: 13px }", LATER_LENGTHS, READ_LENGTH,
                   ""),
    "collapsed-spacing": ("table { border-collapse: collapse; border-spacing: 4px; border-spacing: @V }",
                          LATER_LENGTHS, READ_LENGTH, COLOURED)}
REPLACED = {  # (as UNSEEN)
    "padding": ("th, td { padding: 4px; padding: @V; padding: 6px }", LATER_LENGTHS, READ_LENGTH, ""),
    "border-width": ("th, td { border: 2px solid #ff0000; border-width: @V; border-width: 3px }", LATER_LENGTHS,
                     READ_LENGTH, ""),
    "font-size": ("th, td { font-size: 12px; font-size: @V; font-size: 14px }", LATER_LENGTHS, READ_LENGTH, ""),
    "colour": ("th, td { color: #ff0000; color: @V; color: #1f4e79 }", LATER_COLOURS, READ_COLOUR, ""),
    "fill": ("th, td { background-color: #ff0000; background-color: @V; background-color: #eeeeee }", LATER_COLOURS,
             READ_COLOUR, ""),
    "border-spacing": ("table { border-spacing: 4px; border-spacing: @V; border-spacing: 6px }", LATER_LENGTHS,
                       READ_LENGTH, COLOURED)}


def each_value(shapes: dict) -> list:
    """(the style sheet, a later value, one Taskloom reads there, what else it says) of each shape and value."""
    return [pytest.param(VARS + css, value, read, extra, id=f"{name}-{value}")
            for name, (css, values, read, extra) in shapes.items() for value in values]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("prop, value", [
    *((prop, f"{value} solid #ff0000") for prop in ("border", "border-left") for value in LATER_LENGTHS),
    *((prop, value) for prop in ("border-width", "border-top-width") for value in LATER_LENGTHS),
    *((prop, value) for prop in ("border-color", "border-left-color") for value in LATER_COLOURS)])
def test_a_tables_border_a_browser_draws_after_an_earlier_one_is_listed_as_around_the_table(tmp_path, prop, value):
    """The table says border: 2px solid #ff0000, then a border, border-left, border-width or border-top-width with a
    width a browser draws but Taskloom cannot read (1vw, 1vmin, calc(2px + 3px), var(--w), env(x, 5px)), or a
    border-color or border-left-color of a colour it cannot read (var(--c), env(x, #00ff00), Canvas, color-mix()):
    Chromium draws the later one around the table, solid (computed: 8, 4 or 5 px; green or white). Not taken lists it
    as a border around the table alone, as for 7px or #008000 there; not as one Taskloom cannot read, so the border
    before it is kept: nothing of a border around the table is kept."""
    found = imported(tmp_path, page(f"{VARS}table {{ border: 2px solid #ff0000; {prop}: {value} }}" + COLOURED))

    assert found.not_taken.get(f"{prop} {value} on table") == AROUND_BORDER, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", LATER_LENGTHS)
@pytest.mark.parametrize("where, before, prop, why", [
    pytest.param("table", "margin: 4px", "margin", UNREAD_MARGIN, id="table-margin"),
    pytest.param("table", "margin: 4px", "margin-left", UNREAD_MARGIN, id="table-margin-left"),
    pytest.param("table", "margin-left: 4px", "margin", UNREAD_MARGIN, id="table-margin-after-left"),
    pytest.param("table", "width: 300px", "width", UNREAD_WIDTH, id="table-width-px"),
    pytest.param("table", "width: 50%", "width", UNREAD_WIDTH, id="table-width-percent"),
    pytest.param("th, td", "margin: 4px", "margin", CELL_MARGIN, id="cells-margin"),
    pytest.param("th, td", "margin: 4px", "margin-left", CELL_MARGIN, id="cells-margin-left"),
    pytest.param("th, td", "width: 100px", "width", COLUMN_WIDTH, id="cells-width")])
def test_a_margin_or_width_taskloom_cannot_read_after_one_none_of_is_kept_is_listed_as_alone(tmp_path, where, before,
                                                                                             prop, why, value):
    """The table says margin: 4px, margin-left: 4px, width: 300px or width: 50%, or its cells margin: 4px or width:
    100px, then a margin, margin-left or width a browser draws but Taskloom cannot read (1vw, 1vmin, calc(2px + 3px),
    var(--w), env(x, 5px)): Chromium draws the table's later margin (computed 8, 4 or 5 px, the table that much in), the
    table and its cells as wide as their text (not 300 px, half the page or 100 px), and the cells where they stand
    with no margin. Nothing of the one before is kept: Not taken says of the later one what it says of it alone, that
    Taskloom cannot read the table's margin or width, that a browser ignores a cell's margin, that a column's width is
    not guessed; not that the one before it is kept."""
    found = imported(tmp_path, page(f"{VARS}{where} {{ {before}; {prop}: {value} }}" + COLOURED))

    assert found.not_taken.get(f"{prop} {value} on {where}") == why, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", LATER_LENGTHS)
@pytest.mark.parametrize("where", ["table", "th, td"])
@pytest.mark.parametrize("css", LINE_UNDONE)
def test_a_later_border_with_no_style_and_a_width_taskloom_cannot_read_draws_no_line(tmp_path, css, where, value):
    """The table or its cells say border: 2px solid #ff0000, border-style: solid, border-width: 2px or
    border-top-width: 2px, then a border, border-top, border-width or border-top-width with no style and a width a
    browser draws but Taskloom cannot read (1vw, 1vmin, calc(2px + 3px), var(--w), env(x, 5px)): Chromium draws no
    line on the sides it says (computed 0 px none), the others as before, as for 7px there. The import gives that
    page's settings and Not taken: no line there, not the one before, nor Taskloom's own; nothing says the one before
    is kept."""
    said, plain = as_read(tmp_path, VARS + css.replace("@E", where), value, READ_LENGTH)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, value, read, extra", each_value(UNSEEN))
def test_a_tables_value_taskloom_cannot_read_that_its_cells_do_not_draw_lists_nothing_kept(tmp_path, css, value, read,
                                                                                           extra):
    """The table says color: #ff0000, background-color: #ff0000 or font-size: 12px, its cells their own (color:
    #1f4e79, background-color: #eeeeee, font-size: 13px), or the table border-collapse: collapse and border-spacing:
    4px; then the table says a colour, fill, size or border-spacing a browser draws but Taskloom cannot read (var(--c),
    env(x, #00ff00), Canvas, color-mix(); 1vw, 1vmin, calc(2px + 3px), var(--w), env(x, 5px)): Chromium draws the cells
    in their own colour, fill and size, and the collapsed ones touching (computed; 0 px between them), as for #008000
    or 7px there. The import gives that page's settings and Not taken: nothing says the one before is kept, as nothing
    of it is drawn or written."""
    said, plain = as_read(tmp_path, css, value, read, extra)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, value, read, extra", each_value(REPLACED))
def test_a_value_taskloom_cannot_read_that_a_later_one_replaces_lists_nothing_kept(tmp_path, css, value, read, extra):
    """The cells say padding: 4px, border: 2px solid #ff0000, font-size: 12px, color: #ff0000 or background-color:
    #ff0000, or the table border-spacing: 4px; then a padding, border-width, font-size, colour, fill or border-spacing
    a browser draws but Taskloom cannot read (1vw, 1vmin, calc(2px + 3px), var(--w), env(x, 5px); var(--c), env(x,
    #00ff00), Canvas, color-mix()), then one it reads (6px, 3px, 14px, #1f4e79, #eeeeee, 6px): Chromium draws the last
    (computed; 6 px between cells), as for 7px or #008000 in the middle. The import gives that page's settings and Not
    taken: the last is written, and nothing says the first is kept."""
    said, plain = as_read(tmp_path, css, value, read, extra)

    assert said == plain


# --- a cell's border width Taskloom cannot read on a side with no style -----------------------------------------------
# Chromium 159 draws no line on a side whose style is none, whatever its width says (computed 0px none on each side
# of the table and its cells), as for 7px there: a border, a side's border, border-width or a side's width of 1vw,
# 1vmin, calc(2px + 3px), var(--w) or env(x, 5px), with no style said anywhere, or none or hidden, or a style said
# only for another side, for the table or for other cells. The import is then as for 7px there: no line on that
# side, never Taskloom's own, the page never refused for it. Where the cells' other side, or other cells, draw that
# width (a style said for them), Taskloom cannot read it there alone. The table's own such border is as for 7px
# already, so no test is added for it.

UNREAD_BORDER_WIDTH = "Taskloom cannot read it: write lengths of 0 or more, as border-width: 1px"
NO_STYLE = ["border: @V", "border: @V #ff0000", "border-top: @V", "border-right: @V #ff0000", "border-bottom: @V",
            "border-left: @V #ff0000", "border-width: @V", "border-width: 2px @V", "border-top-width: @V",
            "border-right-width: @V", "border-bottom-width: @V", "border-left-width: @V", "border: @V none",
            "border: @V hidden #ff0000"]
STYLE_ELSEWHERE = ["th, td { border-top-style: solid; border-bottom-width: @V }",
                   "th, td { border-top: solid; border-bottom: @V #ff0000 }",
                   "table { border-style: solid } th, td { border-width: @V }",
                   "table { border: 2px solid #ff0000 } th, td { border: @V }"]
ALONE_OR_NOT = [pytest.param(COLOURED, id="with-a-colour"), pytest.param("", id="alone")]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("extra", ALONE_OR_NOT)
@pytest.mark.parametrize("value", LATER_LENGTHS)
@pytest.mark.parametrize("css", [*(f"th, td {{ {said} }}" for said in NO_STYLE), *STYLE_ELSEWHERE])
def test_a_cells_border_width_taskloom_cannot_read_on_a_side_with_no_style_draws_no_line(tmp_path, css, value, extra):
    """The cells say a border, border-top, -right, -bottom or -left, border-width or a side's border width of 1vw,
    1vmin, calc(2px + 3px), var(--w) or env(x, 5px), with no style (or none, or hidden), or with a style said only for
    their other side or for the table; alone, or with a text colour: Chromium draws no line on that side of the cells
    (computed 0px none), as for 7px there. The import gives that page's settings and Not taken: no line there; not
    Taskloom's own lines with the width listed as one it cannot read, nor the page refused as having no look."""
    said, plain = as_read(tmp_path, VARS + css, value, READ_LENGTH, extra)

    assert said == plain


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", LATER_LENGTHS)
def test_a_cells_border_width_taskloom_cannot_read_drawn_on_one_side_alone_leaves_the_others_none(tmp_path, value):
    """The cells say border-top-style: solid, then border-width of 1vw, 1vmin, calc(2px + 3px), var(--w) or env(x,
    5px): Chromium draws that width on the cells' top (8, 4 or 5 px solid) and no line on their other sides (0px none).
    Not taken says Taskloom cannot read it, as on the top alone; the cells' right, bottom and left have no line, as
    for 7px there."""
    found = imported(tmp_path, page(f"{VARS}th, td {{ border-top-style: solid; border-width: {value} }}" + COLOURED))

    sides = ("border_right", "border_bottom", "border_left")
    assert found.not_taken.get(f"border-width {value} on th, td") == UNREAD_BORDER_WIDTH, found.not_taken
    assert {side: found.settings.get("table", {}).get(side) for side in sides} == dict.fromkeys(sides, "none")


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", LATER_LENGTHS)
def test_a_cells_border_width_taskloom_cannot_read_drawn_in_the_body_alone_leaves_the_header_none(tmp_path, value):
    """The body cells say border-style: solid, and all the cells border-width of 1vw, 1vmin, calc(2px + 3px),
    var(--w) or env(x, 5px): Chromium draws that width around the body cells (8, 4 or 5 px solid) and no line around
    the header cells (0px none). Not taken says Taskloom cannot read it, as in the body alone; the header has no line
    on any side, as for 7px there."""
    css = f"{VARS}td {{ border-style: solid }} th, td {{ border-width: {value} }}"
    found = imported(tmp_path, page(css + COLOURED))

    header = {key: v for key, v in found.settings.get("header", {}).items() if key.startswith("border")}
    assert found.not_taken.get(f"border-width {value} on th, td") == UNREAD_BORDER_WIDTH, found.not_taken
    assert header == {f"border_{side}": "none" for side in ("top", "right", "bottom", "left")}


# --- text looks the table or its cells say revert-layer for -----------------------------------------------------------
# Chromium: revert-layer takes a property back to what an earlier @layer says of it (a style sheet's rules outside any
# @layer come after all of them), else to what the element's attributes say (align, valign), else as revert does: with
# no @layer and no attributes, each page is drawn as the one saying revert (computed alike on every pair, and with the
# same screenshot where a line under text is said around the cells).

NO_LAYER = [pytest.param(*case.values[:3], "revert-layer", *case.values[4:],
                         id=case.id.replace("-revert-", "-revert-layer-")) for case in KEYWORD_TEXT
            if case.values[3] == "revert"]
LAYER_SHAPES = {  # {id: (the style sheet, of the property, value and keyword, doctype)}
    "cells-over-a-layer": ("@layer base {{ th, td {{ {p}: {v} }} }} th, td {{ {p}: {k} }}", True),
    "cells-over-a-layer-no-doctype": ("@layer base {{ th, td {{ {p}: {v} }} }} th, td {{ {p}: {k} }}", False),
    "table-over-a-layer": ("@layer base {{ table {{ {p}: {v} }} }} table {{ {p}: {k} }}", True),
    "table-over-a-layer-no-doctype": ("@layer base {{ table {{ {p}: {v} }} }} table {{ {p}: {k} }}", False),
    "cells-in-a-later-layer": ("@layer base {{ th, td {{ {p}: {v} }} }} @layer top {{ th, td {{ {p}: {k} }} }}", True),
}


def over_layers(prop: str, value: str, key: str, *drawn_in: tuple) -> list:
    """The cases of `prop`: `value` said in an earlier @layer, revert-layer after it, the header's and the body's text
    drawn as `drawn_in` (header, body), one in each of LAYER_SHAPES' order (None: none there)."""
    return [pytest.param(prop, value, key, shape, *found, id=f"{prop}-{value}-{shape}")
            for shape, found in zip(LAYER_SHAPES, drawn_in) if found]


OVER_A_LAYER = [
    *over_layers("font-family", "Georgia", "font", *[("Georgia", "Georgia")] * 5),
    *over_layers("font-weight", "bold", "bold", *[BOTH[True]] * 5),
    *over_layers("font-weight", "normal", "bold", BOTH[False], BOTH[False], (True, False), (True, False), BOTH[False]),
    *over_layers("font-style", "italic", "italic", *[BOTH[True]] * 5),
    *over_layers("text-transform", "uppercase", "case", *[("upper", "upper")] * 5),
    *over_layers("letter-spacing", "2px", "letter_spacing", *[(2, 2)] * 5),
    *over_layers("line-height", "30px", "line_height", *[(30, 30)] * 5),
    *over_layers("text-align", "right", "align", *[("right", "right")] * 5),
    *over_layers("color", "#800000", "color", *[("#800000", "#800000")] * 5),
    *over_layers("text-decoration-line", "underline", "line", *[("underline", "underline")] * 5),
    *over_layers("vertical-align", "top", "valign", ("top", "top"), ("top", "top"), None, None, ("top", "top")),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("prop, value, key, keyword, shape, header, body", NO_LAYER)
def test_a_text_look_the_table_or_its_cells_say_revert_layer_for_with_no_layer_is_imported_as_revert(
        tmp_path, prop, value, key, keyword, shape, header, body):
    """As for revert above, the table or its cells say revert-layer for font-family, font-weight, font-style,
    text-transform, letter-spacing, line-height, text-align or text-decoration-line, with no @layer, with a doctype or
    with none: Chromium draws the header's and the body's text as with revert (computed Georgia, 700 or the header 700
    and the body 400, italic, uppercase, 2px, 30px, right; with no doctype a table's revert-layer gives 400, normal and
    start there, the header centred; and the underline said around). The header and the body are written with that,
    and no line of Not taken names revert-layer."""
    css, around, doctype = KEYWORD_SHAPES[shape]
    found = imported(tmp_path, page(css.format(p=prop, v=value, k=keyword) + PADDED, around=around, doctype=doctype))

    assert drawn(found, key) == {"header": header, "body": body}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(f"{prop} {keyword}")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
def test_cells_saying_vertical_align_revert_layer_are_at_the_top_their_rows_say(tmp_path, doctype):
    """The rows say vertical-align: top and their cells revert-layer, with no @layer, with a doctype or with none:
    Chromium draws the header's and the body's text at the top (computed top), as with revert. The header and the
    body are written with top, and no line of Not taken names the cells' vertical-align."""
    found = imported(tmp_path, page("tr { vertical-align: top } th, td { vertical-align: revert-layer }" + PADDED,
                                    doctype=doctype))

    assert drawn(found, "valign") == {"header": "top", "body": "top"}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("vertical-align")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("prop, value, key, shape, header, body", OVER_A_LAYER)
def test_a_text_look_of_revert_layer_over_an_earlier_layer_is_the_layers(tmp_path, prop, value, key, shape, header,
                                                                        body):
    """An @layer says font-family Georgia, font-weight bold or normal, font-style italic, text-transform uppercase,
    letter-spacing 2px, line-height 30px, text-align right, color #800000, text-decoration-line underline or (on the
    cells) vertical-align top for the cells or the table, and a rule outside it (or in a later @layer) says
    revert-layer for it there, with a doctype or with none: Chromium draws the header's and the body's text with the
    layer's value (computed; a header under a table of normal 700 and its body 400; the table's underline drawn under
    the cells' text, as its screenshot shows), where revert would give a browser's own look (400, normal, start,
    black, no line, middle). The header and the body are written with it, and no line of Not taken names the @layer
    or revert-layer."""
    css, doctype = LAYER_SHAPES[shape]
    found = imported(tmp_path, page(css.format(p=prop, v=value, k="revert-layer") + PADDED, doctype=doctype))

    assert drawn(found, key) == {"header": header, "body": body}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(("@layer", f"{prop} revert-layer"))], \
        found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("prop, attr, key, setting", [("text-align", ' align="right"', "align", "right"),
                                                      ("vertical-align", ' valign="top"', "valign", "top")],
                         ids=["align", "valign"])
def test_cells_saying_revert_layer_over_their_align_or_valign_attribute_keep_what_it_says(tmp_path, prop, attr, key,
                                                                                         setting, doctype):
    """Every header and body cell says align="right" or valign="top", and the style sheet says text-align or
    vertical-align: revert-layer for them, with a doctype or with none: Chromium draws their text on the right
    (computed -webkit-right) or at the top (computed top), as the attribute says (revert would give the header centred
    and the body at start, or middle). The header and the body are written with right or top, and no line of Not
    taken names revert-layer."""
    inner = f"<thead>{HEAD.replace('<th>', f'<th{attr}>')}</thead><tbody>{BODY.replace('<td>', f'<td{attr}>')}</tbody>"
    found = imported(tmp_path, page(f"th, td {{ {prop}: revert-layer }}" + PADDED, doctype=doctype, inner=inner))

    assert drawn(found, key) == {"header": setting, "body": setting}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(f"{prop} revert-layer")], found.not_taken


# --- the order of the layers a style sheet names ----------------------------------------------------------------------
# Chromium orders layers as they are first named (by an @layer naming them, as @layer top, base;, or by their block),
# a layer named inside another (in its block, or as outer.inner) before that layer's own rules, each @layer of no name
# a layer of its own, and the !important rules the other way round (an earlier layer's over a later one's, over those
# of no layer). Each page says the header's and the body's colour in several layers; the colour each one draws is the
# computed colour of the first th and the first td (alike on each page).

LAYER_ORDERS = {  # {id: (the style sheet, the colour Chromium draws)}
    "named-first-by-a-statement": ("@layer top, base; @layer base { th, td { color: #800000 } } "
                                   "@layer top { th, td { color: #008000 } }", "#800000"),
    "a-statement-after-the-blocks": ("@layer base { th, td { color: #800000 } } "
                                     "@layer top { th, td { color: #008000 } } @layer top, base;", "#008000"),
    "named-inside-a-layer-by-a-statement": ("@layer outer.a, outer.b; @layer outer { @layer b { th, td { color: "
                                            "#800000 } } @layer a { th, td { color: #008000 } } }", "#800000"),
    "a-dotted-name-inside-its-layer": ("@layer outer { th, td { color: #008000 } } "
                                       "@layer outer.inner { th, td { color: #800000 } }", "#008000"),
    "inside-a-layer-under-its-own-rules": ("@layer outer { @layer a { th, td { color: #000080 } } @layer b { th, td { "
                                           "color: #800000 } } th, td { color: #008000 } }", "#008000"),
    "layers-of-no-name": ("@layer { th, td { color: #800000 } } @layer mid { th, td { color: #008000 } } "
                          "@layer { th, td { color: #000080 } }", "#000080"),
    "a-layer-named-again": ("@layer a { th, td { color: #800000 } } @layer b { th, td { color: #008000 } } "
                            "@layer a { th, td { color: #000080 } }", "#008000"),
    "important": ("@layer base { th, td { color: #800000 !important } } @layer top { th, td { color: #008000 "
                  "!important } } th, td { color: #000080 !important }", "#800000"),
    "revert-layer-after-a-rule-of-its-layer": ("@layer base { th, td { color: #800000 } } @layer top { th, td { color: "
                                               "#008000 } th, td { color: revert-layer } }", "#800000"),
}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("shape", LAYER_ORDERS)
def test_the_rules_of_layers_are_taken_in_the_order_a_browser_gives_the_layers(tmp_path, shape):
    """A style sheet says the header's and the body's colour in several layers: named first by an @layer naming them
    (top, base), or by a later one; named inside a layer, by a statement or by a dotted name; inside a layer that says
    the colour too; in layers of no name; in a layer named again after another; with !important; or with a
    revert-layer after a rule of its own layer. Chromium draws both in the colour of the rule its order of layers puts
    last (computed). The header and the body are written with that colour, and no line of Not taken names an @layer
    or the colour."""
    css, colour = LAYER_ORDERS[shape]
    found = imported(tmp_path, page(css + PADDED))

    assert drawn(found, "color") == {"header": colour, "body": colour}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(("@layer", "color"))], found.not_taken


# --- an @layer whose name a browser cannot read -----------------------------------------------------------------------
# Chromium reads a layer's name as words joined by dots with nothing between them (a.b.c, -a, _a-b, initial, default);
# an @layer of another name (.a, a b, a., a..b, a . b, ,a, a,, 1a, 'a', or one written right after @layer with no
# space: @layer.a, @layer,a, @layer'a', @layer.), or a block of an @layer naming two layers (a, b), it cannot read: it
# drops the block, so its rules draw nothing (the first th and the first td computed black, not the #ff0000 the block
# says), and a statement naming such a layer names none (a layer b saying #0000ff, then a layer a saying #ff0000:
# #ff0000 drawn, a coming after b).

UNREAD_LAYERS = [f"@layer {name}" for name in (".a", "a b", "a.", "a..b", "a . b", ",a", "a,", "1a", "'a'")] + [
    "@layer.a", "@layer,a", "@layer'a'", "@layer."]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("at_layer", UNREAD_LAYERS + ["@layer a, b"])
def test_the_rules_of_an_at_layer_a_browser_cannot_read_are_not_taken(tmp_path, at_layer):
    """A style sheet says the header's and the body's colour #ff0000 in the block of an @layer whose name Chromium
    cannot read, or which names two layers: Chromium drops the block and draws the text black (computed). The import
    takes no colour from it: the header and the body are written with the colour of the page with no such block."""
    found = imported(tmp_path, page(f"{at_layer} {{ th, td {{ color: #ff0000 }} }}" + PADDED))
    plain = imported(tmp_path, page(PADDED), "plain.html")

    assert drawn(found, "color") == drawn(plain, "color"), (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("at_layer", UNREAD_LAYERS)
def test_an_at_layer_statement_a_browser_cannot_read_names_no_layer(tmp_path, at_layer):
    """A style sheet says an @layer statement naming a layer Chromium cannot read, then the header's and the body's
    colour #0000ff in a layer b and #ff0000 in a layer a: Chromium drops the statement, so a comes after b, and draws
    the text #ff0000 (computed). The header and the body are written with #ff0000."""
    css = f"{at_layer}; @layer b {{ th, td {{ color: #0000ff }} }} @layer a {{ th, td {{ color: #ff0000 }} }}"
    found = imported(tmp_path, page(css + PADDED))

    assert drawn(found, "color") == {"header": "#ff0000", "body": "#ff0000"}, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, listed", [
    ("@layer .a { th, td { color: #ff0000 } }", "@layer .a"),
    ("@layer a, b { th, td { color: #ff0000 } }", "@layer a, b"),
    ("@layer.; @layer a { th, td { color: #ff0000 } }", "@layer."),
    ("@layer a { @layer .b { th, td { color: #ff0000 } } }", "@layer .b"),
    ("@layer x { @layer .b; } @layer a { th, td { color: #ff0000 } }", "@layer .b"),
], ids=["block", "two-layers", "statement", "block-in-a-layer", "statement-in-a-layer"])
def test_an_at_layer_a_browser_cannot_read_is_listed_with_how_to_name_a_layer(tmp_path, css, listed):
    """An @layer Chromium cannot read, a block or a statement, alone or in the block of a layer it reads: Chromium
    drops it (the text drawn as the page without it). A line of Not taken names it, says a browser ignores it, and
    shows how to name a layer."""
    found = imported(tmp_path, page(css + PADDED))

    why = found.not_taken.get(listed, "")
    assert why.startswith("a browser ignores it"), found.not_taken
    assert why.endswith("as @layer base.cells { td { color: #1f4e79 } }"), found.not_taken


@pytest.mark.invariant("TS-12")
def test_an_at_media_in_the_block_of_a_layer_is_listed_as_one_outside_it(tmp_path):
    """An @layer's block holds an @media print saying the header's and the body's colour #ff0000: Chromium draws the
    text black on a screen (computed). The @media is listed as a look for some screens only, as one outside a layer is,
    and no colour is taken from it."""
    found = imported(tmp_path, page("@layer a { @media print { th, td { color: #ff0000 } } }" + PADDED))
    plain = imported(tmp_path, page(PADDED), "plain.html")

    assert found.not_taken.get("@media print") == "a look for some screens only is not taken", found.not_taken
    assert drawn(found, "color") == drawn(plain, "color"), (found.settings, found.not_taken)


# --- a table's border attribute of a number written otherwise ---------------------------------------------------------
# Chromium reads a table's border attribute as the whole number it starts with (after spaces and a + sign; what follows
# the digits dropped), and as 1 where it starts with none (-1, abc, nothing): border="00", "0.0" and "-0" draw no line
# around the table or on its cells (0 px, none), as border="0" does; border="-1", "abc", "" and "+1" draw a 1 px outset
# line around the table and the cells' lines as border="1" does (1 px inset in the text's colour where the cells say
# none of their own; 2 px inset, 1 px inset #ff0000 or 1 px dashed where they say border-width: 2px, border-color:
# #ff0000 or border-style: dashed). Each pair is drawn alike, with a doctype and with none: the computed borders of
# the table, the first th and the first td. (border=" 1 ", "1px", "1.5", "01", "2.9" and "2px" are imported as the
# number they start with already.)

LINED = {"nothing-more": "", "border-width": " th, td { border-width: 2px }",
         "border-color": " th, td { border-color: #ff0000 }", "border-style": " th, td { border-style: dashed }"}


def numbered(tmp_path, value: str, cells: str, doctype: bool, name: str) -> tuple:
    """The settings and Not taken of "Import look from file…" of a page whose table says border="<value>" and whose
    cells say padding: 4px, text of #1f4e79 and `cells`, saved as refs/<name>; a line of Not taken that names the
    attribute is named "border=… on table", whatever its value is written as."""
    found = imported(tmp_path, page(PADDED + COLOURED + cells, attrs=f' border="{value}"', doctype=doctype), name)
    return found.settings, {re.sub(r"^border=.* on table$", "border=… on table", what): why
                            for what, why in found.not_taken.items()}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("value", ["00", "0.0", "-0"])
def test_a_border_attribute_a_browser_reads_as_0_is_imported_as_border_0(tmp_path, value, doctype):
    """A table says border="00", "0.0" or "-0", with a doctype or with none: Chromium draws no line around it or on its
    cells (computed 0 px none for the table, the first th and the first td), as for border="0". The import gives the
    settings and Not taken of border="0": no line says the attribute is not a look a table here can have, and the
    table is written with no lines, not with Taskloom's own."""
    assert numbered(tmp_path, value, "", doctype, "said.html") == numbered(tmp_path, "0", "", doctype, "plain.html")


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("doctype", [True, False], ids=["doctype", "no-doctype"])
@pytest.mark.parametrize("value, cells", [
    pytest.param(value, cells, id=f"{value or 'nothing'}-{cells}")
    for value in ["-1", "abc", "", "+1"] for cells in LINED if LINED[cells] or not value])
def test_a_border_attribute_a_browser_reads_as_1_is_imported_as_border_1(tmp_path, value, cells, doctype):
    """A table says border="-1", "abc", "" or "+1", its cells nothing more of their lines, or border-width: 2px,
    border-color: #ff0000 or border-style: dashed, with a doctype or with none: Chromium draws a 1 px outset line
    around the table and the cells' lines as for border="1" (computed 1 px inset #1f4e79, 2 px inset, 1 px inset
    #ff0000 or 1 px dashed on every side of the first th and the first td). The import gives the settings and Not taken
    of border="1": the attribute is listed with the cells' lines it draws, no cell is written with no lines or with
    3 px ones, and no line says the reference has none to take where it draws them."""
    said = numbered(tmp_path, value, LINED[cells], doctype, "said.html")

    assert said == numbered(tmp_path, "1", LINED[cells], doctype, "plain.html")


@pytest.mark.invariant("TS-12")
def test_a_font_family_of_initial_under_a_font_said_around_is_listed_as_a_browsers_own_font(tmp_path):
    """A table says font-family Georgia and its cells initial: Chromium draws the cells' text in its own default font
    (computed Times for the first th and the first td), which is not the same on every PC. Not taken lists the cells'
    font-family initial, on th, td, as a browser's own font to name, with Arial kept, and nothing else of a font."""
    found = imported(tmp_path, page("table { font-family: Georgia } th, td { font-family: initial }" + PADDED))

    fonts = {what: why for what, why in found.not_taken.items() if what.startswith("font")}
    assert fonts == {"font-family initial on th, td": "a browser's own font, not the same on every PC: name one, as "
                                                      "font-family: Times New Roman; Arial kept"}, found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_letter_spacing_below_0_in_vw_is_listed_as_drawn_not_as_ignored(tmp_path):
    """The cells say letter-spacing: -0.1vw: Chromium draws it (computed -0.8px for the first th and the first td at
    800 px wide), so Not taken says Taskloom cannot read it, not that a browser ignores it."""
    found = imported(tmp_path, page("th, td { letter-spacing: -0.1vw }" + PADDED))

    assert found.not_taken.get("letter-spacing -0.1vw on th, td", "").startswith("Taskloom cannot read it"), \
        found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_border_spacing_in_em_is_read_at_a_table_font_size_in_rem(tmp_path):
    """The page's html says font-size 20px and its body 10px; the table says font-size: 1rem and border-spacing:
    0.5em. Chromium draws the table's text at 20 px (1rem is the html's size) and its cells 10 px apart, across and
    down (computed border-spacing 10px). The import takes a space between cells of 10 px, not 5 px."""
    css = "html { font-size: 20px } body { font-size: 10px } table { font-size: 1rem; border-spacing: 0.5em }"
    found = imported(tmp_path, page(css + PADDED))

    assert found.settings["table"].get("cell_space") == 10, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
def test_a_columns_colour_taskloom_cannot_read_after_one_it_can_in_a_stylesheet_alone_is_not_the_bodys(tmp_path):
    """A .css alone says td:nth-child(odd) { color: #ff0000; color: var(--c) }. On a page of a table of two columns
    (header row and three body rows) Chromium draws no body cell red: var(--c) names no colour, so the first column's
    cells take black from around them (computed rgb(0, 0, 0)), and the second column's are black too. The body is not
    written in #ff0000, and Not taken lists the later colour as a column's, not guessed."""
    found = imported(tmp_path, "td:nth-child(odd) { color: #ff0000; color: var(--c) } th, td { padding: 4px }",
                     "look.css")

    assert drawn(found, "color")["body"] != "#ff0000", (found.settings, found.not_taken)
    assert found.not_taken.get("color var(--c) on td:nth-child(odd)") == ("a column's color is not guessed: set it on "
                                                                          "the column"), found.not_taken


@pytest.mark.invariant("TS-12")
def test_the_table_looks_import_lists_one_columns_colour_as_for_a_page_with_no_columns_beside_a_kept_value(
        tmp_path):
    """The cells say padding: 4px; padding: 1vw and the second column's color #ff0000: Chromium draws 8 px of padding
    in every cell and only the second column red (computed rgb(255, 0, 0) for the first body row's second td, black
    for its first). The Table look's import (no columns on that page) keeps the 4 px, saying it cannot read the 1vw,
    and lists the column's colour as applying to some columns only, on a page with no columns, as without the
    kept padding."""
    folder = tmp_path / "refs"
    folder.mkdir()
    css = "th, td { padding: 4px; padding: 1vw } td:nth-child(2) { color: #ff0000 }"
    (folder / "look.html").write_text(page(css), encoding="utf-8")
    found = look_import.look(look_import.read(folder / "look.html"), 0, no_columns=True).over({})

    assert found.not_taken.get("padding 1vw on th, td", "").startswith(
        "Taskloom cannot read it, so the padding 4px before it is kept"), found.not_taken
    assert found.not_taken.get("color #ff0000 on td:nth-child(2)") == ("it applies to some columns only, and this "
                                                                       "page has no columns"), found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_padding_kept_on_the_header_cells_is_said_so_where_the_body_cells_say_another_later(tmp_path):
    """th { padding: 4px } th, td { padding: 1vw } td { padding: 2px }: Chromium draws 8 px of padding in the header's
    cells (1vw at 800 px wide) and 2 px in the body's (computed for the first th and the first two td). The header
    keeps the 4 px, the body has 2 px, and Not taken says the 1vw cannot be read, the 4 px before it kept."""
    found = imported(tmp_path, page("th { padding: 4px } th, td { padding: 1vw } td { padding: 2px }" + COLOURED))

    assert (drawn(found, "padding_top"), drawn(found, "padding_left")) == ({"header": 4, "body": 2},) * 2, \
        (found.settings, found.not_taken)
    assert found.not_taken.get("padding 1vw on th, td", "").startswith(
        "Taskloom cannot read it, so the padding 4px before it is kept"), found.not_taken
