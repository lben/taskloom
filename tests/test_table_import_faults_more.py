"""TS-12 and TS-22 (stage 8c): what importing a look takes from a reference, and the why of each line under "Not
taken:", for the cases CI's mutation testing found no test for: where a browser draws nothing with a look (a cell's
margin, a column's colour or height, a row's border, a padding around the table), with where to write it; a later value
a browser ignores, or draws and Taskloom cannot read, after one it reads; a value a browser takes that is no look here
(a length too large to draw, xxx-large, currentcolor); angles and a side's second length, which a browser ignores; a
font-weight from 1 to 1000; font-family's keywords; a font shorthand Taskloom cannot read; a fill around the table, a
column's over the table's, a col's span, a cell's colspan and a cell spanning two rows; a .css naming col, the last
colgroup or the header as the table's first child; a font shorthand's normal line height; the colour of the page's html
with no doctype; the space between cells a table inherits; a table with two headers; a margin-right beside a table's
align; align="right" beside a margin-left or auto margins; align="center" beside a margin-left, or both margins. A
size a browser works out from a font size Taskloom cannot read (calc(), vw, vh, var(), max(), or the page's for rem):
a cell's font size in em, % or larger, its padding, border width, letter spacing or line height in em, a line height
of a number, the space between cells in em; and a size in rem of the page's font size in px. A font size of initial
(16 px, whatever is around it) on the cells, the rows or the table, and what is in em under it; inherit, unset, revert
or revert-layer on the cells (their parent's size); and with no doctype, a table's inherit or unset (the size around
it, not the 16 px a browser starts a table at there). A padding in em or rem of a page that says no font size, or whose
html says one in em or rem, or of cells of font-size: math; a padding, or a border's width, colour or style, of
revert-layer (as the page that says what a browser draws for it).

The import is driven through look_import.read, look_import.look and Imported.over, the calls the Stylizer's "Import
look from file…" makes over the Table look in Settings (editor/stylizer.py): the settings `over` gives are what it
writes to the flow, its Not taken what it shows under "Not taken:". Each reference is a made-up page, refs/look.html, or
a stylesheet alone, refs/look.css. One case is also driven through the real editor window and a run of the saved flow,
with the helpers of tests/test_table_stylizer_import.py and tests/test_table_import_faults.py.

TS-23: a padding written 50.0 in a flow file by hand, the most the Padding box takes, shows as 50 px; that one is driven
through the real editor window with the helpers of tests/test_table_stylizer_editor.py."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QAbstractSpinBox, QLabel  # noqa: E402

from taskloom import look_import  # noqa: E402
from tests.test_table_import_faults import import_ended, naming  # noqa: E402
from tests.test_table_look import this_computer  # noqa: E402
from tests.test_table_stylizer_editor import flow, one, opened, plain, table_code, table_settings, visible  # noqa: E402
from tests.test_table_stylizer_import import none_has, open_flow, reference, run_look  # noqa: E402
from tests.test_table_stylizer_import import page as report_page  # noqa: E402

assert this_computer  # (a fixture these tests use: it runs by itself, the Taskloom folder a made-up one)

# Why a thing is not taken, in the words the user reads.
NOT_A_LOOK = "not one of the looks a table here can have"
COLUMN = "a column's background-color is not guessed: set it on the column"
IGNORED_PADDING = "a browser ignores it: write lengths of 0 or more, as padding: 4px"
BEHIND = ("a fill around the table shows only between its cells or around it, which a table here does not fill: fill "
          "the cells, as td { background-color: %s }")
NORMAL = ("a line height here is in px: this table has that of the Table look in Settings (change it in Line height, "
          "in More…)")
MARGIN = "a table here has no margin: it is on the left, or centred as margin: 0 auto"
PLACED = "a table here is on the left or in the centre"
UNCENTRED = ("the table's margin-left undoes it: a browser draws the table on the left, its margin-left from the edge; "
             "centre it as margin: 0 auto")
UNREAD_SIZE = "Taskloom cannot read it: write a length of 0 or more, as font-size: 12px"
SIZED_BY_UNREAD = ("a browser works it out from a font size Taskloom cannot read: write that font-size in px or pt, as "
                   "font-size: 12px")
HEAD = "<tr><th>Team</th><th>Runs</th></tr>"
BODY = "<tr><td>Ingest</td><td>12</td></tr><tr><td>Billing</td><td>7</td></tr><tr><td>Search</td><td>30</td></tr>"
PADDED = " th, td { padding: 4px }"
TWO_COLS = "<colgroup><col><col></colgroup>"
IN_A_DIV = ("<div>", "</div>")


def page(css: str, attrs: str = "", cols: str = "", around: tuple = ("", ""), doctype: bool = True,
         inner: str | None = None) -> str:
    """A reference page with a doctype (or none): one table, with the <table> attributes `attrs`, the columns `cols`,
    a header row and three body rows (or `inner` in their place), inside `around`, under the stylesheet `css`."""
    inner = f"{cols}<thead>{HEAD}</thead><tbody>{BODY}</tbody>" if inner is None else inner
    return (("<!DOCTYPE html>" if doctype else "") + f"<html><head><style>{css}</style></head><body>{around[0]}"
            f"<table{attrs}>{inner}</table>{around[1]}</body></html>")


def imported(tmp_path, text: str, name: str = "look.html", look: dict | None = None) -> look_import.Imported:
    """"Import look from file…" of the made-up reference `text`, saved as refs/<name>, over the Table look in Settings
    `look`."""
    folder = tmp_path / "refs"
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    return look_import.look(look_import.read(folder / name)).over(look or {})


# --- what Not taken says, and where to write it -----------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("text, what, why", [
    (page("td { margin: 4px }" + PADDED), "margin 4px on td",
     "a browser ignores it on a cell: the space between cells is the table's, as table { border-spacing: 4px }"),
    (page("td { margin: foo }" + PADDED), "margin foo on td",
     "a browser ignores it on a cell: the space between cells is the table's, as table { border-spacing: 4px }"),
    (page("col { color: #ff0000 }" + PADDED, cols=TWO_COLS), "color #ff0000 on col",
     "a browser ignores it on a column: write it on the cells, as td { color: #1f4e79 }"),
    (page("col { height: 10px }" + PADDED, cols=TWO_COLS), "height 10px on col",
     "a browser ignores it on a column, and it is not one of the looks a table here can have"),
    (page("td { white-space: foo }" + PADDED), "white-space foo on td",
     "a browser ignores it, and it is not one of the looks a table here can have"),
    (page("td { color: #ff0000; color: var(--x, red) }" + PADDED), "color var(--x, red) on td",
     "Taskloom cannot read it, so the color #ff0000 before it is kept: write a colour, as color: #1f4e79"),
    (page("td { height: calc(1px + 2px) }" + PADDED), "height calc(1px + 2px) on td", NOT_A_LOOK),
    (page("div { padding: 4px }" + PADDED, around=IN_A_DIV), "padding 4px on div",
     "a browser draws it around the table, never in its cells: write it on the cells, as td { padding: 4px }"),
    (page("table { border-collapse: collapse } tr { border-bottom: 1px solid #000000 }" + PADDED),
     "border-bottom 1px solid #000000 on tr",
     "a border on a row is not taken: write it on the cells, as td { border-bottom: 1px solid #000000 }"),
], ids=["cell-margin", "cell-margin-not-a-length", "column-colour", "column-height", "white-space-not-a-word",
        "colour-var-after-a-colour", "height-calc", "padding-around-the-table", "row-border-collapsed"])
def test_not_taken_says_why_and_where_to_write_it(tmp_path, text, what, why):
    """A look a browser draws nothing with where it is said (a cell's margin, even one that is no length; a column's
    colour or height; a row's border with the borders collapsed; a padding around the table), a value a browser ignores
    of a property Taskloom does not read, a var() after a colour (the colour kept), a height in calc(): Not taken lists
    each with its why, and where a browser draws it, where to write it with an example."""
    found = imported(tmp_path, text)

    assert found.not_taken.get(what) == why, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("value", ["1px 2px", "1deg", "1grad", "1rad", "1turn"])
def test_a_padding_a_browser_ignores_is_listed_and_the_4_px_before_it_taken(tmp_path, value):
    """Cells of 4 px padding, then padding-top: 1px 2px (one side takes one length) or padding: 1deg (an angle, as
    1grad, 1rad and 1turn, is no length): a browser ignores the later one, so the table has the 4 px on every side,
    and Not taken lists the later one, as a browser ignores it, with how to write it."""
    prop = "padding-top" if " " in value else "padding"
    found = imported(tmp_path, page(f"th {{ padding: 4px }} td {{ padding: 4px; {prop}: {value} }}"))

    assert {side: found.settings["table"].get(f"padding_{side}") for side in ("top", "right", "bottom", "left")} == \
        dict.fromkeys(("top", "right", "bottom", "left"), 4), found.settings
    assert found.not_taken.get(f"{prop} {value} on td") == IGNORED_PADDING, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("weight, bold", [("1", False), ("1000", True)])
def test_a_font_weight_of_1_or_1000_is_taken(tmp_path, weight, bold):
    """font-weight takes a number from 1 to 1000: the body's cells at 1 are not bold, at 1000 bold, and Not taken has
    no line for it."""
    found = imported(tmp_path, page(f"td {{ font-weight: {weight} }}" + PADDED))

    assert found.settings["body"].get("bold") is bold, found.settings
    assert not [what for what in found.not_taken if "font-weight" in what], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, what", [
    ("td { font-size: xxx-large }", "font-size xxx-large on td"),
    ("td { font-size: 1e999px }", "font-size 1e999px on td"),
    ("td { padding: 1e999px }", "padding 1e999px on td"),
    ("table { border-collapse: collapse } td { border: 1e999px solid #000000 }", "border 1e999px solid #000000 on td"),
    ("td { background-color: currentcolor }", "background-color currentcolor on td"),
    ("td { color: currentcolor }", "color currentcolor on td"),
    ("td { letter-spacing: 1e999px }", "letter-spacing 1e999px on td"),
    ("td { line-height: 1e999px }", "line-height 1e999px on td"),
])
def test_a_value_a_browser_takes_that_is_no_look_here_is_listed_as_such(tmp_path, css, what):
    """A font size of xxx-large, a length too large to draw (1e999px) as a cell's font size, padding, border width,
    letter spacing or line height, currentcolor as a cell's fill or text colour: a browser takes each, a table here
    cannot have it, and Not taken says so."""
    found = imported(tmp_path, page(PADDED + css))  # (td's own padding after the 4 px)

    assert found.not_taken.get(what) == NOT_A_LOOK, found.not_taken


@pytest.mark.invariant("TS-12")
def test_family_keywords_name_no_font(tmp_path):
    """font-family: initial on the body's cells and unset on the header's: neither names a font, so Not taken has no
    line of a font not on every PC."""
    found = imported(tmp_path, page("td { font-family: initial } th { font-family: unset }" + PADDED))

    assert not [what for what in found.not_taken if what.startswith("font-family")], found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_font_shorthand_taskloom_cannot_read_keeps_the_tables_size_from_the_body(tmp_path):
    """A table of 20 px text whose body cells say font: caption (a system font, drawn in its own size): the header
    has 20 px, the body not (nor the whole table), and Not taken says Taskloom cannot read the shorthand."""
    found = imported(tmp_path, page("table { font-size: 20px } td { font: caption }" + PADDED))

    assert found.settings["header"].get("size") == 20, found.settings
    assert "size" not in found.settings.get("body", {}) and "size" not in found.settings["table"], found.settings
    assert found.not_taken.get("font caption on td", "").startswith("Taskloom cannot read it"), found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_font_shorthand_with_no_line_height_says_its_normal_one_is_not_taken(tmp_path):
    """Body cells saying font: 12px Arial (no line height: it sets the line height normal), imported over a Table look
    in Settings with a line height of 20 px: Not taken says a line height here is in px, so the table has 20 px."""
    found = imported(tmp_path, page("td { font: 12px Arial }" + PADDED), look={"table": {"line_height": 20}})

    assert found.not_taken.get("font 12px Arial on td") == NORMAL, found.not_taken


# --- fills, columns and spans -----------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("around, cells, fill, line", [
    ("#ff0000", "", "#ff0000", None),
    ("#ff0000", " th, td { background-color: #ffffff }", "#ffffff", BEHIND % "#ff0000"),
    ("currentcolor", " th, td { background-color: #ffffff }", "#ffffff", BEHIND % "#f2f2f2"),
], ids=["cells-show-it", "cells-fill-over-it", "not-a-colour-under-filled-cells"])
def test_a_fill_around_the_table_is_taken_where_its_cells_show_it_else_listed(tmp_path, around, cells, fill, line):
    """A div around the table filled red: its cells, with no fill of their own, show it, so the table has it, and Not
    taken has no line of it. Cells filled white hide it: Not taken says it shows only between or around them, with an
    example in its colour (#f2f2f2 for currentcolor, no colour of its own)."""
    found = imported(tmp_path, page(f"div {{ background-color: {around} }}{cells}" + PADDED, around=IN_A_DIV))

    assert found.settings["table"].get("fill") == fill, found.settings
    assert found.not_taken.get(f"background-color {around} on div") == line, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, cols, inner, fill, listed", [
    ("table { background-color: #ff0000 } col { background-color: #00ff00 }", TWO_COLS, None, "#00ff00", {}),
    ("col.a { background-color: #ff0000 }", '<col class="a"><col>', None, None,
     {"background-color #ff0000 on col.a": COLUMN}),
    ("", '<colgroup><col span="2" style="background-color: #ff0000"><col></colgroup>', None, "#ff0000", {}),
    ("", '<colgroup><col span="0" style="background-color: #ff0000"><col style="background-color: #0000ff">'
     "</colgroup>", None, "#ff0000", {"background-color #0000ff on a col": COLUMN}),
    ("", "", '<colgroup><col span="1000"><col style="background-color: #0000ff"><col style="background-color: '
     '#ff0000"></colgroup><thead><tr><th colspan="1001">Team</th><th>Runs</th></tr></thead><tbody>'
     + '<tr><td colspan="1001">Ingest</td><td>12</td></tr>' * 3 + "</tbody>", None,
     {"background-color #0000ff on a col": COLUMN}),
    ("", "", f'<colgroup><col span="2" style="background-color: #ff0000"></colgroup><thead>{HEAD}</thead><tbody>'
     '<tr><td>Ingest</td><td rowspan="2">12</td></tr><tr><td>Billing</td></tr><tr><td>Search</td><td>30</td></tr>'
     "</tbody>", "#ff0000", {}),
], ids=["columns-over-the-table", "cols-with-no-colgroup", "span-2", "span-0-is-1", "colspan-past-1000-is-1000",
        "a-cell-spanning-two-rows"])
def test_columns_fill_their_cells_as_a_browser_places_them(tmp_path, css, cols, inner, fill, listed):
    """A browser draws a column's fill over the table's, and places columns and cells as it reads span and colspan:
    green columns over a red table give green; a col.a red with no colgroup around it is the first column's (listed:
    a column's fill is not guessed); a col of span 2 fills both columns; span 0 is 1 (the second column's blue
    listed); a cell's colspan of 1001 spans 1000 columns, so the cell after it is under the 1001st col, blue (listed),
    not the red one after. Two red columns whose second column's first body cell spans two rows: the next row's one
    cell is in the first column, red like every cell, so the table is red and nothing is listed (in Chromium that cell
    is drawn under the first column's)."""
    found = imported(tmp_path, page(css + PADDED, cols=cols, inner=inner))

    assert found.settings["table"].get("fill") == fill, found.settings
    assert {what: why for what, why in found.not_taken.items() if what.startswith("background-color")} == listed, \
        found.not_taken


# --- a stylesheet alone -----------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, scope, setting", [
    ("col { background-color: #ff0000 } th, td { padding: 4px }", "table", ("fill", "#ff0000")),
    ("COL { background-color: #ff0000 } th, td { padding: 4px }", "table", ("fill", "#ff0000")),
    ("thead:first-child th { color: #ff0000 } th, td { padding: 4px }", "header", ("color", "#ff0000")),
    ("colgroup:last-of-type { background-color: #ff0000 } th, td { padding: 4px }", "table", ("fill", "#ff0000")),
], ids=["col-before-another-rule", "col-in-capitals", "header-as-first-child", "last-colgroup"])
def test_a_stylesheet_alone_is_taken_as_on_a_page(tmp_path, css, scope, setting):
    """A .css alone: a rule for col, before another rule or written COL, fills the columns' cells, so the table has the
    fill; a rule for the header as the table's first child (thead:first-child th, as on a page whose table has no
    colgroup) gives the header its colour; a rule for the last colgroup (colgroup:last-of-type) fills the table's one
    column group, holding every column, so the table has the fill (in Chromium that colgroup is red)."""
    found = imported(tmp_path, css, "look.css")

    assert found.settings.get(scope, {}).get(setting[0]) == setting[1], (found.settings, found.not_taken)


# --- a page with no doctype, the space between cells, two headers -----------------------------------------------------

@pytest.mark.invariant("TS-22")
def test_with_no_doctype_the_pages_html_colour_reaches_the_table(tmp_path):
    """A page with no doctype whose html says color: #c00000: a browser draws the table's text in it, so the table has
    that colour, and Not taken has no line of it."""
    found = imported(tmp_path, page("html { color: #c00000 }" + PADDED, doctype=False))

    assert found.settings["table"].get("color") == "#c00000", found.settings
    assert "color #c00000 on html" not in found.not_taken, found.not_taken


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, around, space", [
    ("div { border-spacing: 6px } table { border-spacing: unset }", IN_A_DIV, 6),
    ("html { border-spacing: 6px } table { border-spacing: inherit }", ("", ""), 6),
    ("html { border-spacing: unset } table { border-spacing: unset }", ("", ""), 0),
    ("div, body { border-spacing: inherit } table { border-spacing: inherit }", IN_A_DIV, 0),
], ids=["unset-under-a-div-of-6", "inherit-from-the-html", "unset-all-the-way-up", "inherit-by-one-rule-of-two"])
def test_a_space_between_cells_the_table_inherits_is_taken(tmp_path, css, around, space):
    """border-spacing unset or inherit on the table is that of what holds it: 6 px from a div around it or from the
    page's html, which then have no line of Not taken; unset all the way up, or inherit from a div and the body that
    one rule makes inherit it, is the 0 px of a page that says nothing (cells that touch). Not taken has no line of the
    table's."""
    found = imported(tmp_path, page(css + PADDED, around=around))

    assert found.settings["table"].get("cell_space") == space, found.settings
    assert not [what for what in found.not_taken if what.startswith("border-spacing")], found.not_taken


@pytest.mark.invariant("TS-12")
def test_two_headers_each_with_a_top_line_give_the_header_its_top_line(tmp_path):
    """A table of collapsed borders with two thead parts, each with a red top line of 3 px: each header row has it,
    so the header has that top line, and Not taken has no line of it."""
    head = f"<thead>{HEAD}</thead>"
    found = imported(tmp_path, page("table { border-collapse: collapse } thead { border-top: 3px solid #ff0000 }"
                                    + PADDED, inner=f"{head}{head}<tbody>{BODY}</tbody>"))

    assert found.settings["header"].get("border_top") == {"width": 3, "style": "solid", "color": "#ff0000"}, \
        found.settings
    assert "border-top 3px solid #ff0000 on thead" not in found.not_taken, found.not_taken


# --- where the table is -----------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("align, position, listed", [
    ("center", None, {"align center on table": PLACED, "margin-right 10px on a table": MARGIN}),
    ("left", "left", {"margin-right 10px on a table": MARGIN}),
], ids=["centre-undone-on-the-right", "left"])
def test_a_margin_right_beside_the_tables_align_is_listed_where_a_browser_draws_it(tmp_path, align, position, listed):
    """A reference's table with align="center" or align="left" and its own margin-right: 10px. align="center" only
    sets both margins to auto, so the margin-right undoes the centring and a browser draws the table on the right: the
    import takes no position, and Not taken lists the align, as a table here is on the left or in the centre, and the
    margin-right, as a table here has no margin. align="left" floats the table left whatever its margin says: the
    position left is taken, as Taken says, and Not taken lists the margin-right. Measured in Chromium, each table in a
    600 px div: align="center" with margin-right: 10px is at left 514 with a 10 px gap on its right, align="center"
    with no margin has gaps of 275 px on both sides, and align="left" with margin-right: 10px is at left 0."""
    found = imported(tmp_path, page(PADDED, attrs=f' align="{align}" style="margin-right: 10px"'))

    assert found.settings["table"].get("position") == position, found.settings
    assert ("position" in found.taken) == (position is not None), found.taken
    assert position is None or f"position {position}" in found.taken, found.taken
    assert {what: why for what, why in found.not_taken.items() if what.startswith(("align", "margin"))} == listed, \
        found.not_taken


@pytest.mark.invariant("TS-22")
def test_a_right_align_beside_the_tables_margin_left_is_listed(tmp_path):
    """A reference's table with align="right" and its own margin-left: 10px: a browser draws it on the right (its
    align floats it there, whatever its margin says), so the import takes no position, and Not taken lists the align,
    as a table here is on the left or in the centre, and the margin-left, as a table here has no margin. The margin
    does not hide the align."""
    found = imported(tmp_path, page(PADDED, attrs=' align="right" style="margin-left: 10px"'))

    assert "position" not in found.settings["table"], found.settings
    assert found.not_taken.get("align right on table") == PLACED, found.not_taken
    assert found.not_taken.get("margin-left 10px on a table") == MARGIN, found.not_taken


@pytest.mark.invariant("TS-22")
def test_a_right_align_beside_auto_margins_is_not_taken_as_a_centre(tmp_path):
    """A reference's table with align="right" and margin: 0 auto: its align floats it right, where auto margins are
    0, so a browser draws it on the right, not centred. The import takes no position, as Taken says, and Not taken
    lists the align, as a table here is on the left or in the centre; the auto margins draw nothing and are not
    listed. Measured in Chromium, the table in a 600 px div: float right, margin-left 0 px, 0 px from the div's right
    edge."""
    found = imported(tmp_path, page(PADDED, attrs=' align="right" style="margin: 0 auto"'))

    assert "position" not in found.settings["table"], found.settings
    assert "position" not in found.taken, found.taken
    assert {what: why for what, why in found.not_taken.items() if what.startswith(("align", "margin"))} == \
        {"align right on table": PLACED}, found.not_taken


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("margins, listed", [
    ("margin-left: 10px", {"margin-left 10px on a table": MARGIN}),
    ("margin-left: 10px; margin-right: 10px", {"margin-left 10px on a table": MARGIN,
                                               "margin-right 10px on a table": MARGIN}),
], ids=["margin-left", "both-margins"])
def test_a_centre_align_beside_the_tables_margin_left_is_listed_as_undone_by_it(tmp_path, margins, listed):
    """A reference's table with align="center" and its own margin-left: 10px, or margin-left and margin-right of 10px
    each. align="center" only sets both margins to auto, so the margin-left said undoes the centring and a browser
    draws the table on the left, its margin-left from the edge: the import takes no position, and Not taken lists the
    align, saying that the margin-left undoes it and how to centre the table (margin: 0 auto), and each margin, as a
    table here has no margin. Measured in Chromium, each table in a 600 px div: both are at left 10, while
    align="center" with no margin is centred."""
    found = imported(tmp_path, page(PADDED, attrs=f' align="center" style="{margins}"'))

    assert "position" not in found.settings["table"], found.settings
    assert "position" not in found.taken, found.taken
    assert {what: why for what, why in found.not_taken.items() if what.startswith(("align", "margin"))} == \
        {"align center on table": UNCENTRED, **listed}, found.not_taken


# --- sizes a browser works out from a font size Taskloom cannot read --------------------------------------------------

COLOURED = " th, td { color: #1f4e79 }"  # (a look the import reads, so a reference has one to take)
TWELVE = "table { font-size: calc(12px) }"  # (12 px, which Taskloom cannot read)
ON_TWELVE = "font-size calc(12px) on table"
SIZE = ("size",)
PADDINGS = tuple(f"padding_{side}" for side in ("top", "right", "bottom", "left"))
BORDERS = ("border", *(f"border_{side}" for side in ("top", "right", "bottom", "left")))  # (one for all four, or each)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, around, what, origin, keys", [
    (TWELVE + " th, td { font-size: 1.5em }", ("", ""), "font-size 1.5em on th, td", ON_TWELVE, SIZE),
    ("table { font-size: 2vw } th, td { font-size: 1.5em }", ("", ""), "font-size 1.5em on th, td",
     "font-size 2vw on table", SIZE),
    ("tr { font-size: 1vh } th, td { font-size: 1.5em }", ("", ""), "font-size 1.5em on th, td",
     "font-size 1vh on tr", SIZE),
    ("table { font-size: var(--size, 12px) } th, td { font-size: 1.5em }", ("", ""), "font-size 1.5em on th, td",
     "font-size var(--size, 12px) on table", SIZE),
    ("div { font-size: max(12px, 1vw) } th, td { font-size: 1.5em }", IN_A_DIV, "font-size 1.5em on th, td",
     "font-size max(12px, 1vw) on div", SIZE),
    (TWELVE + " th, td { font-size: 150% }", ("", ""), "font-size 150% on th, td", ON_TWELVE, SIZE),
    (TWELVE + " th, td { font-size: larger }", ("", ""), "font-size larger on th, td", ON_TWELVE, SIZE),
    (TWELVE + " th, td { padding: 0.5em }", ("", ""), "padding 0.5em on th, td", ON_TWELVE, PADDINGS),
    ("table { border-collapse: collapse; font-size: calc(12px) } th, td { border: 0.25em solid #000000 }", ("", ""),
     "border 0.25em solid #000000 on th, td", ON_TWELVE, BORDERS),
    (TWELVE + " th, td { letter-spacing: 0.1em }", ("", ""), "letter-spacing 0.1em on th, td", ON_TWELVE,
     ("letter_spacing",)),
    (TWELVE + " th, td { line-height: 1.5 }", ("", ""), "line-height 1.5 on th, td", ON_TWELVE, ("line_height",)),
    (TWELVE + " th, td { line-height: 1.5em }", ("", ""), "line-height 1.5em on th, td", ON_TWELVE,
     ("line_height",)),
    ("th, td { font-size: 2vw; padding: 0.5em }", ("", ""), "padding 0.5em on th, td", "font-size 2vw on th, td",
     PADDINGS),
    ("html { font-size: 2vw } table { font-size: 20px } th, td { font-size: 1rem }", ("", ""),
     "font-size 1rem on th, td", "font-size 2vw on html", SIZE),
], ids=["em-of-calc", "em-of-vw", "em-of-the-rows-vh", "em-of-var", "em-of-max-on-a-div-around", "percent", "larger",
        "padding-em", "border-width-em", "letter-spacing-em", "line-height-number", "line-height-em",
        "padding-em-of-the-cells-own-vw", "rem-of-the-pages-vw"])
def test_a_size_worked_out_from_a_font_size_taskloom_cannot_read_is_listed_not_written(tmp_path, css, around, what,
                                                                                       origin, keys):
    """A reference whose cells' font size, padding, border width, letter spacing or line height a browser works out
    from a font size Taskloom cannot read: 1.5em, 150% or larger of a table's calc(12px) (a browser draws 18 px, 18 px
    and 14.4 px), of its 2vw or var(), of its rows' 1vh, of a div's max() around it; padding: 0.5em, border: 0.25em,
    letter-spacing: 0.1em, line-height: 1.5 or 1.5em under the table's calc(12px) (6 px, 3 px, 1.2 px, 18 px), or
    padding: 0.5em of the cells' own 2vw; 1rem of the page's html at 2vw (a table's 20 px is not what rem is of). The
    import writes none of them (not 24 px for 1.5em of 16 px, nor 8 px for 0.5em: nothing a browser does not draw), and
    Not taken lists each, saying a browser works it out from a font size Taskloom cannot read and how to write that
    font size so it is taken, and lists that font size with its own why."""
    found = imported(tmp_path, page(css + COLOURED, around=around))

    written = {f"{scope} {key}": value for scope, values in found.settings.items() for key, value in values.items()
               if key in keys}
    assert not written, (written, found.not_taken)
    assert found.not_taken.get(what) == SIZED_BY_UNREAD, found.not_taken
    assert found.not_taken.get(origin) == UNREAD_SIZE, found.not_taken


@pytest.mark.invariant("TS-12")
def test_a_space_between_cells_in_em_of_a_font_size_taskloom_cannot_read_is_listed_not_written(tmp_path):
    """A table of font-size: 2vw and border-spacing: 0.5em: a browser draws half that font size between its cells
    (10 px in a window 1000 px wide), which Taskloom cannot know. The table does not have the 8 px of 0.5em of 16 px,
    and Not taken lists the space, saying a browser works it out from a font size Taskloom cannot read and how to write
    that font size, and the font size with its own why."""
    found = imported(tmp_path, page("table { font-size: 2vw; border-spacing: 0.5em }" + COLOURED))

    assert found.settings["table"].get("cell_space") != 8, (found.settings, found.not_taken)
    assert found.not_taken.get("border-spacing 0.5em on table") == SIZED_BY_UNREAD, found.not_taken
    assert found.not_taken.get("font-size 2vw on table") == UNREAD_SIZE, found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, key, px", [
    ("html { font-size: 20px } table { font-size: 10px } th, td { font-size: 1rem }", "size", 20),
    ("html { font-size: 20px } th, td { padding: 0.5rem }", "padding_top", 10),
], ids=["font-size", "padding"])
def test_a_size_in_rem_is_of_the_pages_font_size(tmp_path, css, key, px):
    """A page whose html says font-size: 20px, a size the import can know: its table's cells at font-size: 1rem have
    20 px text (the table's own 10 px is not what rem is of), and at padding: 0.5rem 10 px of padding, as a browser
    draws them, in the header and the body; Not taken has no line of the rem."""
    found = imported(tmp_path, page(css + COLOURED))

    has = {scope: found.settings.get(scope, {}).get(key, found.settings["table"].get(key))
           for scope in ("header", "body")}
    assert has == {"header": px, "body": px}, found.settings
    assert not [what for what in found.not_taken if "rem " in what], found.not_taken


@pytest.mark.invariant("TS-12")
def test_text_in_em_of_a_font_size_taskloom_cannot_read_is_not_written_by_a_run(env, win, monkeypatch, tmp_path):
    """In the editor, Import look from file… of a page whose table says font-size: calc(12px) and whose cells say
    font-size: 1.5em (a browser draws their text 18 px), then a run of the saved flow: no cell of the table it writes
    has the 24 px of 1.5em of 16 px, and Not taken lists font-size 1.5em on th, td, saying a browser works it out from
    a font size Taskloom cannot read and how to write that font size."""
    tab = open_flow(win, tmp_path)
    css = TWELVE + " th, td { font-size: 1.5em; color: #1f4e79 }"

    said_now = import_ended(win, monkeypatch, reference(tmp_path, "sizes.html", report_page(css)))
    look = run_look(env, win, tab)

    for where in ("header", "body"):
        none_has(look, where, "font-size", "24px")
    assert naming(said_now, "1.5em") == [("font-size 1.5em on th, td", SIZED_BY_UNREAD)], said_now


# --- a font size of initial, inherit, unset or revert -----------------------------------------------------------------
# As Chromium (Qt WebEngine) draws them: initial is medium, 16 px, whatever is around it; inherit, unset, revert and
# revert-layer on a cell are its parent's size. With no doctype a browser starts a table at 16 px whatever is around it,
# but a table saying font-size: inherit or unset (or font: inherit) has the size around it.

def drawn(found: look_import.Imported, key: str) -> dict:
    """The setting `key` the header's and the body's cells are written with: their own, else the whole table's."""
    return {scope: found.settings.get(scope, {}).get(key, found.settings["table"].get(key))
            for scope in ("header", "body")}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("keyword, px", [("initial", 16), ("inherit", 20), ("unset", 20), ("revert", 20),
                                         ("revert-layer", 20)])
def test_a_cells_font_size_of_initial_inherit_unset_or_revert_is_the_size_a_browser_draws(tmp_path, keyword, px):
    """A table says font-size: 20px and its cells font-size: <keyword> and padding: 1em: a browser draws their text
    16 px for initial, 20 px (the table's) for inherit, unset, revert and revert-layer, and their padding as large. The
    header and the body are written with that size and that padding, and no line of Not taken names the keyword."""
    css = f"table {{ font-size: 20px }} th, td {{ font-size: {keyword}; padding: 1em }}"
    found = imported(tmp_path, page(css + COLOURED))

    assert (drawn(found, "size"), drawn(found, "padding_top")) == ({"header": px, "body": px},) * 2, \
        (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if keyword in what], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, settings", [
    ("body { font-size: 20px } table { font-size: initial } th, td { padding: 1em }", {"size": 16, "padding_top": 16}),
    ("body { font-size: 20px } table { font-size: initial } th, td { font-size: 1.5em }", {"size": 24}),
    ("body { font-size: 20px } tr { font-size: initial } th, td { font-size: 1.5em }", {"size": 24}),
    ("body { font: 20px Arial } table { font: initial } th, td { font-size: 1.5em }", {"size": 24}),
    ("table { font-size: 20px } th, td { font-size: initial; line-height: 1.5; letter-spacing: 0.1em }",
     {"size": 16, "line_height": 24, "letter_spacing": 1.6}),
], ids=["table", "table-em", "rows-em", "font-shorthand-em", "cells-line-height-letter-spacing"])
def test_sizes_under_a_font_size_of_initial_are_of_16_px(tmp_path, css, settings):
    """The page's body says a font size of 20 px; its table or its rows say font-size: initial (or the table
    font: initial), or the table says 20 px and its cells initial: a browser draws that text 16 px, the cells'
    padding of 1em 16 px, their font-size of 1.5em 24 px, a line height of 1.5 24 px and a letter spacing of 0.1em
    1.6 px. The header and the body are written with those, not with sizes of the 20 px around them."""
    found = imported(tmp_path, page(css + COLOURED))

    assert {key: drawn(found, key) for key in settings} == \
        {key: {"header": px, "body": px} for key, px in settings.items()}, (found.settings, found.not_taken)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, around", [
    ("body { font-size: 20px } table { font-size: inherit }", ("", "")),
    ("body { font-size: 20px } table { font-size: unset }", ("", "")),
    ("body { font: 20px Arial } table { font: inherit }", ("", "")),
    ("div { font-size: 20px } table { font-size: inherit }", IN_A_DIV),
], ids=["inherit", "unset", "font-inherit", "inherit-in-a-div"])
def test_with_no_doctype_a_tables_font_size_of_inherit_or_unset_is_the_one_around_it(tmp_path, css, around):
    """A page with no doctype, as email often is, whose body or a div around the table says a font size of 20 px:
    a browser starts the table at 16 px, but the table says font-size: inherit or unset (or font: inherit), so it
    draws the table's text 20 px and the cells' padding of 1em 20 px. The header and the body are written with those,
    and no line of Not taken says a font or font size is not taken, nor that a browser ignores the 20 px."""
    found = imported(tmp_path, page(css + " th, td { padding: 1em }" + COLOURED, around=around, doctype=False))

    assert (drawn(found, "size"), drawn(found, "padding_top")) == ({"header": 20, "body": 20},) * 2, \
        (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("font")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, px", [
    ("th, td { padding: 1em }", 16),
    ("th, td { padding: 1rem }", 16),
    ("html { font-size: 1.25em } th, td { padding: 1rem }", 20),
    ("html { font-size: 1.25rem } th, td { padding: 1rem }", 20),
    ("html { font-size: 1.25rem } th, td { padding: 1em }", 20),
    ("table { font-size: 20px } th, td { font-size: math; padding: 0.5em }", 10),
], ids=["em-of-no-font-size", "rem-of-no-font-size", "rem-of-the-pages-em", "rem-of-the-pages-rem",
        "em-of-the-pages-rem", "em-of-math"])
def test_a_padding_in_em_or_rem_is_of_the_font_size_a_browser_draws_there(tmp_path, css, px):
    """A reference whose cells' padding is in em or rem: of the 16 px of a page that says no font size, 1em and 1rem
    are 16 px; of a page whose html says font-size: 1.25em or 1.25rem (20 px: of a browser's 16 px, not of itself),
    1rem and 1em are 20 px; cells of font-size: math in a table of 20 px have that 20 px, so 0.5em is 10 px. The header
    and the body are written with the padding a browser draws, and Not taken has no line of it."""
    found = imported(tmp_path, page(css + COLOURED))

    assert drawn(found, "padding_top") == {"header": px, "body": px}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith("padding")], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, alike", [
    ("th, td { padding: 8px } th, td { padding: revert-layer }", ""),
    ("th, td { border: 2px solid #000000 } th, td { border-width: revert-layer }",
     "th, td { border: 3px solid #000000 }"),
    ("th, td { border: 2px solid #0000ff } th, td { border-color: revert-layer }",
     "th, td { border: 2px solid currentcolor }"),
    ("th, td { border: 2px solid #0000ff } th, td { border-style: revert-layer }",
     "th, td { border: 2px none #0000ff }"),
], ids=["padding", "border-width", "border-color", "border-style"])
def test_a_padding_or_border_part_of_revert_layer_is_imported_as_a_browser_draws_it(tmp_path, css, alike):
    """A reference whose cells say a padding of 8px or a border, then padding: revert-layer, border-width: revert-layer,
    border-color: revert-layer or border-style: revert-layer: a browser draws the cells as if the page said no
    padding (1 px), a 3 px border (medium), a border in the text's colour (currentcolor), or no border (none). The
    import gives the settings and the Not taken of the page that says just that, with no line saying revert-layer is
    not a look a table here can have."""
    found = imported(tmp_path, page(css + COLOURED))
    plain_page = imported(tmp_path, page(alike + COLOURED), name="alike.html")

    assert (found.settings, found.not_taken) == (plain_page.settings, plain_page.not_taken)


# --- the Padding box --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-23")
def test_a_padding_written_50_0_the_most_the_box_takes_shows_as_50_px(win, tmp_path):
    """A flow file whose Stylizer's padding was edited by hand to 50.0 on every side (50 px, the most the Padding box
    takes), opened in the editor: Table settings' Padding box reads 50 px, then "every side" (not 0 px)."""
    data = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315]})
    path = flow(tmp_path / "report.yaml", data, {"table": {f"padding_{side}": 50.0
                                                           for side in ("top", "right", "bottom", "left")}})
    assert "padding_top: 50.0\n" in path.read_text(encoding="utf-8"), "the test's flow file holds no 50.0"
    opened(win, path)
    shown = [w for w in dict.fromkeys(table_settings(win, "Padding:")) if visible(w)]
    said = " ".join(plain(w) for w in shown if isinstance(w, QLabel))
    read = one(shown, QAbstractSpinBox).text()
    assert (read, said) == ("50 px", "every side"), f"the Padding row reads {read!r}, then {said!r}"
