"""TS-12, TS-21 and TS-22 (stage 8c): what importing a look reads of a reference's space between cells, lines, fills
and line heights, and the <table> tag a table is written with; the cases CI's mutation testing found no test for.

The import is driven through look_import.read, look_import.look and Imported.over, the calls the Stylizer's "Import
look from file…" makes over the Table look in Settings (editor/stylizer.py): the settings `over` gives are what it
writes to the flow, its Taken and Not taken what it shows. Each reference is a made-up page, refs/look.html. The tables
written are those of flows run as `taskloom run` runs a flow file (tests/table_stylizer_output.py)."""

import pytest

from taskloom import look_import
from tests.table_stylizer_output import declarations, python_table, run_here, styled, write_flow

# Why a thing is not taken, in the words the user reads.
IGNORED = "a browser ignores it: write one or two lengths of 0 or more, as border-spacing: 4px 6px"
COLUMN = "a column's {} is not guessed: set it on the column"
ONE_CELL = "one row's or cell's {} is not guessed"
DOUBLED = "a browser draws the lines of cells that touch doubled; cells here share one line"
NORMAL = ("a line height here is in px: this table has that of the Table look in Settings (change it in Line height, "
          "in More…)")
LINES_OF_SETTINGS = ("where the reference has none to take, this table has the lines of the Table look in Settings "
                     "(change them in Borders, or each side in More…)")
SIDES = ("top", "right", "bottom", "left")
BLACK = {"width": 1, "style": "solid", "color": "#000000"}
RED = {"width": 3, "style": "solid", "color": "#c00000"}
OUTSIDE = {"table": {"borders": "outside"}}  # a Table look in Settings with a line around the table only
HEAD = "<tr><th>Team</th><th>Runs</th></tr>"
BODY = "<tr><td>Ingest</td><td>12</td></tr><tr><td>Billing</td><td>7</td></tr><tr><td>Search</td><td>30</td></tr>"
FOOT = "<tfoot><tr><td>Total</td><td>49</td></tr></tfoot>"
DATA = "table = pl.DataFrame({'team': ['Ingest', 'Billing', 'Search'], 'runs': [12, 7, 30]})\n"


def page(css: str, attrs: str = "", head: str = HEAD, body: str = BODY, foot: str = "") -> str:
    """A reference page: one table, with the <table> attributes `attrs`, the header row `head`, the body rows `body` and
    the footer `foot`, under the stylesheet `css`."""
    return (f"<html><head><style>{css}</style></head><body><table{attrs}><thead>{head}</thead><tbody>{body}</tbody>"
            f"{foot}</table></body></html>")


def imported(tmp_path, text: str, look: dict | None = None) -> look_import.Imported:
    """"Import look from file…" of the reference page `text` over the Table look in Settings `look`."""
    folder = tmp_path / "refs"
    folder.mkdir(exist_ok=True)
    (folder / "look.html").write_text(text, encoding="utf-8")
    return look_import.look(look_import.read(folder / "look.html")).over(look or {})


# --- TS-22: the space between the cells ------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, px", [
    ("table { border-spacing: 0.5em }", 8),
    ("table { font-size: 20px; border-spacing: 0.5em }", 10),
    ("table { font-size: 1.25em; border-spacing: 0.5em }", 10),
], ids=["16_px_font", "font_in_px", "font_in_em"])
def test_reference_spacing_in_em_is_of_the_tables_font_size(tmp_path, css, px):
    """A space in em is that many times the table's font size: the 16 px a browser starts with, the table's own in px,
    or its own in em of the page's. Taken names it."""
    found = imported(tmp_path, page(css + " th, td { padding: 4px }"))

    assert found.settings["table"]["cell_space"] == px, found.settings
    assert f"space between cells {px} px" in found.taken, found.taken


@pytest.mark.invariant("TS-22")
def test_reference_spacing_of_0_has_cells_that_touch(tmp_path):
    """border-spacing: 0 puts the cells together: none apart, and the declaration is read, not listed."""
    found = imported(tmp_path, page("table { border-spacing: 0 } th, td { padding: 4px; background: #eeeeee }"))

    assert found.settings["table"]["cell_space"] == 0, found.settings
    assert "border-spacing 0 on table" not in found.not_taken, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_spacing_a_browser_passes_over_leaves_the_2_px_it_draws(tmp_path):
    """A negative space is no space: a browser passes over it and draws its 2 px, which are taken; the declaration is
    listed as one a browser ignores."""
    found = imported(tmp_path, page("table { border-spacing: -4px } th, td { padding: 4px }"))

    assert found.settings["table"]["cell_space"] == 2, found.settings
    assert found.not_taken.get("border-spacing -4px on table") == IGNORED, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_spacing_beside_collapsed_borders_is_read_as_cells_that_touch(tmp_path):
    """Collapsed borders put the cells together whatever space is said beside them: none apart, nothing listed."""
    found = imported(tmp_path, page("table { border-collapse: collapse; border-spacing: -4px } "
                                    "th, td { padding: 4px }"))

    assert found.settings["table"]["cell_space"] == 0, found.settings
    assert "border-spacing -4px on table" not in found.not_taken, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_cellspacing_of_20_is_taken_whole(tmp_path):
    """20 px, the most a table here has between its cells, is taken as it is, with nothing said of a most."""
    found = imported(tmp_path, page("th, td { padding: 4px; border: 1px solid #000000 }", ' cellspacing="20"'))

    assert found.settings["table"]["cell_space"] == 20, found.settings
    assert "cellspacing=20 on table" not in found.not_taken, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_spacing_down_other_than_across_and_past_20_px_says_both(tmp_path):
    """30 px across and 10 px down: the 20 px most of the space across are taken; Not taken says both whys, in turn."""
    found = imported(tmp_path, page("table { border-spacing: 30px 10px } th, td { padding: 4px }"))

    assert found.settings["table"]["cell_space"] == 20, found.settings
    assert found.not_taken.get("border-spacing 30px 10px on table") == (
        "one space between cells here: the 30 px across, not the 10 px down; "
        "at most 20 px between cells here: 20 px taken"), found.not_taken


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("sides", [("left", "right"), ("top", "bottom")], ids=["side_by_side", "one_under_another"])
def test_reference_cells_that_touch_with_lines_where_they_meet_say_the_lines_are_shared(tmp_path, sides):
    """cellspacing="0" and every cell with a line on its left and right (or its top and bottom): a browser draws two
    lines where two cells meet, a table here one; Not taken says so."""
    lines = " ".join(f"border-{side}: 1px solid #000000;" for side in sides)
    found = imported(tmp_path, page(f"th, td {{ padding: 4px; {lines} }}", ' cellspacing="0"'))

    assert found.settings["table"]["cell_space"] == 0, found.settings
    assert found.not_taken.get("cellspacing=0 on table") == DOUBLED, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_cells_that_touch_share_a_line_only_where_the_look_taken_has_one(tmp_path):
    """Lines of 0.4 px between cells that touch: Not taken says the cells share one line when, and only when, the look
    taken draws a line there, one of 1 px or more (one of 0 px draws none)."""
    found = imported(tmp_path, page("th, td { padding: 4px; border: 0.4px solid #000000 }", ' cellspacing="0"'))

    line = found.settings["table"]["border"]
    assert (found.not_taken.get("cellspacing=0 on table") == DOUBLED) == (line["width"] >= 1), (line, found.not_taken)


# --- TS-22 and TS-12: lines -----------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("missing", SIDES)
def test_reference_lines_on_three_sides_leave_the_fourth_to_the_look_in_settings(tmp_path, missing):
    """Cells that touch, with lines on three sides, under a Table look in Settings with a line around the table: on the
    fourth side the cells at the table's edge have the look's line, which Not taken says."""
    lines = " ".join(f"border-{side}: 1px solid #000000;" for side in SIDES if side != missing)
    found = imported(tmp_path, page(f"table {{ border-collapse: collapse }} th, td {{ padding: 4px; {lines} }}"),
                     OUTSIDE)

    assert found.not_taken.get("borders") == LINES_OF_SETTINGS, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_cells_apart_with_no_lines_have_the_line_around_of_the_look_in_settings(tmp_path):
    """Cells 4 px apart with no lines, under a Table look in Settings with a line around the table: the table has
    that line around it, which Not taken says."""
    found = imported(tmp_path, page("th, td { padding: 4px; background: #eeeeee }", ' cellspacing="4"'), OUTSIDE)

    assert found.settings["table"]["cell_space"] == 4, found.settings
    assert found.not_taken.get("borders") == LINES_OF_SETTINGS, found.not_taken


@pytest.mark.invariant("TS-12")
def test_reference_border_0_on_the_table_is_named_for_a_footer_with_no_lines(tmp_path):
    """border="0" on the table, lines on the header's and the body's cells, none on the footer's: the footer's look
    is not taken, and Not taken names the border="0" that gives it no lines."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th, tbody td { border: 1px solid #000000 } "
                                    "td, th { padding: 4px }", ' border="0"', foot=FOOT))

    assert found.not_taken.get("border 0 on table") == ONE_CELL.format("border"), found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_line_around_the_table_alone_leaves_the_cells_lines_to_the_look(tmp_path):
    """A line around the table and none said for its cells: the cells' lines are not taken as none (a browser draws
    the table's line, not theirs); they are the look's, which Not taken says, with the line around the table."""
    found = imported(tmp_path, page("table { border-collapse: collapse; border: 1px solid #000000 } "
                                    "th, td { padding: 4px }"))

    assert "borders" not in found.settings["table"], found.settings
    assert found.not_taken.get("border 1px solid #000000 on table") == (
        "a border around the table alone is not taken: its cells' borders are"), found.not_taken
    assert "borders" in found.not_taken, found.not_taken


@pytest.mark.invariant("TS-22")
def test_reference_border_of_0em_on_the_table_is_no_lines(tmp_path):
    """A border 0em wide around the table, none said for its cells: no lines anywhere, taken as Borders: none."""
    found = imported(tmp_path, page("table { border-collapse: collapse; border: 0em solid #000000 } "
                                    "th, td { padding: 4px }"))

    assert found.settings["table"].get("borders") == "none", found.settings
    assert "borders none" in found.taken, found.taken


@pytest.mark.invariant("TS-22")
def test_reference_grid_of_two_lines_keeps_the_header_and_the_body_their_border(tmp_path):
    """Header cells with a blue line all round, body cells with a grey one: written to the flow as a grid, the header's
    and the body's Border (which the Borders pattern draws, as on every side here), not four sides of their own."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th { border: 2px solid #1f4e79; padding: 4px }"
                                    " td { border: 1px solid #cccccc; padding: 4px }"))

    assert found.settings["table"]["borders"] == "grid", found.settings
    assert found.settings["header"] == {"border": {"width": 2, "style": "solid", "color": "#1f4e79"}}, found.settings
    assert found.settings["body"] == {"border": {"width": 1, "style": "solid", "color": "#cccccc"}}, found.settings


@pytest.mark.invariant("TS-22")
def test_reference_with_no_lines_turns_off_the_line_the_look_in_settings_draws(tmp_path):
    """border="0" under a Table look in Settings that draws a red line under the header: Borders none, and that line
    turned off too; no other side is written."""
    found = imported(tmp_path, page("th, td { padding: 4px }", ' border="0" cellspacing="0"'),
                     {"header": {"border_bottom": RED}})

    lines = {key: value for key, value in found.settings["table"].items() if key.startswith("border")}
    assert lines == {"borders": "none", "border_bottom": "none"}, found.settings


# --- TS-12: fills and colours ---------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
def test_reference_header_text_colour_most_cells_say_stays_with_its_fill(tmp_path):
    """A blue header row, two of its three cells with white text: the header takes the fill and the white text."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th { background: #1f4e79; padding: 4px } "
                                    "th.w { color: #ffffff }",
                                    head='<tr><th class="w">Team</th><th class="w">Runs</th><th>Day</th></tr>',
                                    body="<tr><td>Ingest</td><td>12</td><td>Mon</td></tr>"))

    assert found.settings["header"]["fill"] == "#1f4e79", found.settings
    assert found.settings["header"]["color"] == "#ffffff", found.settings


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, head, body, foot, listed", [
    ("th { background: #1f4e79 } th.t { background: transparent }",
     '<tr><th>Team</th><th>Runs</th><th class="t">Day</th></tr>', "<tr><td>Ingest</td><td>12</td><td>Mon</td></tr>",
     "", {"background transparent on th.t": COLUMN.format("background")}),
    ("th.t { background: transparent } th.r { background: #ff0000 }",
     '<tr><th class="t">Team</th><th class="r">Runs</th><th>Day</th><th>Week</th></tr>',
     "<tr><td>Ingest</td><td>12</td><td>Mon</td><td>1</td></tr>",
     "", {"background #ff0000 on th.r": COLUMN.format("background")}),
    ("td { background: #eeeeee } tfoot td { background: transparent }", HEAD, BODY, FOOT,
     {"background transparent on tfoot td": ONE_CELL.format("background")}),
], ids=["no_fill_among_filled", "fill_after_no_fill", "footer_with_no_fill"])
def test_reference_a_fill_that_is_not_the_rows_is_listed(tmp_path, css, head, body, foot, listed):
    """A header cell with no fill among filled ones; a red one after a cell with no fill, the others saying nothing;
    a footer with no fill under a filled body: each is listed, as a column's or one row's."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th, td { padding: 4px } " + css,
                                    head=head, body=body, foot=foot))

    assert {what: why for what, why in found.not_taken.items() if what in listed} == listed, found.not_taken


# --- TS-12: line heights --------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, foot, look, said", [
    ("td { line-height: normal }", "", {"table": {"line_height": 20}}, True),
    ("td { line-height: normal }", "", {"body": {"line_height": 20}}, True),
    ("td { line-height: normal }", "", {"table": {"size": 14}}, False),
    ("td { line-height: normal }", "", {}, False),
    ("tfoot td { line-height: normal }", FOOT, {"table": {"line_height": 20}}, False),
    ("td { font-weight: normal }", "", {"table": {"line_height": 20}}, False),
], ids=["settings_table", "settings_body", "settings_none", "no_settings", "footer", "font_weight"])
def test_reference_a_normal_line_height_is_said_where_the_look_in_settings_gives_one(tmp_path, css, foot, look, said):
    """Body cells with a normal line height take the px one of the Table look in Settings where it has one (for the
    whole table or the body), which Not taken says; with none, nothing is said. A footer, which is not written, and a
    font weight said normal are no line height of the body's."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th, td { padding: 4px } " + css, foot=foot),
                     look)

    assert (NORMAL in found.not_taken.values()) is said, found.not_taken


@pytest.mark.invariant("TS-12")
def test_reference_a_normal_line_height_is_never_said_to_be_the_settings_one_where_its_row_has_its_own(tmp_path):
    """Two header cells of 20 px line height and one of a normal one, under a Table look in Settings of 30 px: the
    header takes 20 px from the reference, so no why says it has that of the Table look in Settings."""
    found = imported(tmp_path, page("table { border-collapse: collapse } th { line-height: 20px; padding: 4px } "
                                    "th.n { line-height: normal }",
                                    head='<tr><th>Team</th><th>Runs</th><th class="n">Day</th></tr>',
                                    body="<tr><td>Ingest</td><td>12</td><td>Mon</td></tr>"),
                     {"table": {"line_height": 30}})

    assert found.settings["header"]["line_height"] == 20, found.settings
    assert NORMAL not in found.not_taken.values(), found.not_taken


# --- TS-21: the <table> tag written ---------------------------------------------------------------------------------

@pytest.mark.invariant("TS-21")
def test_written_html_template_table_with_cells_that_touch_is_as_before(env):
    """A table in an HTML Template, in the look Taskloom starts with (no space between its cells): its <table> tag, in
    the Html the block gives the next one (and an Inspect shows), is written as before Space between cells came."""
    path = write_flow(env.root / "template.yaml", {
        "data": python_table(DATA), "body": {"type": "reports.html_template", "config": {"template": "{{data}}"}}},
        ["data.table -> body.data"])

    result, failed = run_here(env, path)

    assert result.status == "success" and failed == {}, failed
    html = result.outputs["body", "html"].html
    assert html.startswith('<table cellpadding="0" cellspacing="0" border="0" data-taskloom-table><tr>'), html[:200]


@pytest.mark.invariant("TS-21")
def test_written_cells_apart_with_a_line_around_keep_their_space(env, smtp):
    """Space between cells 4 px with the pattern outside: the table keeps its cells 4 px apart for every reader (its
    border-spacing beside the cellspacing Outlook reads) and has the line around it."""
    table = styled(env, smtp, DATA, {"table": {"borders": "outside", "cell_space": 4}}).table

    assert table["cellspacing"] == "4", table
    assert declarations(table["style"]) == [("border-collapse", "separate"), ("border-spacing", "4px"),
                                            ("border", "1px solid #d5dce4")], table
