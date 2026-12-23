"""TS-12 (stage 8c): what importing a look takes from a reference where a property CSS inherits reaches the table or
its cells from what holds them: a table or cells that say inherit or unset (border-collapse, font-family, font-weight,
font-style, text-transform, letter-spacing, line-height, text-align; vertical-align, which cells inherit from their
row when they say so), with a doctype and with none; and a font-weight of normal around the header, which a browser's
own bold for a header cell is over.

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
from tests.test_table_import_faults_more import IN_A_DIV, PADDED, drawn, imported, page  # noqa: E402
from tests.test_table_look import this_computer  # noqa: E402
from tests.test_table_stylizer_import import open_flow, reference  # noqa: E402
from tests.test_table_stylizer_import_spacing import in_the_html  # noqa: E402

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
