"""The space between cells that the Table Stylizer's import takes from a reference (stage 8c, TS-22 of
docs/promises/table-stylizer.yaml): the table's cellspacing, its border-spacing, or, when its borders are not collapsed
and it says no size, the 2 px a browser draws; named under Taken; nothing the reference shows dropped in silence. At
its end, each property the import can take, whatever the Table look in Settings sets of it (STATED), and the text's
colour where a reference gives none (NO_COLOUR).

Driven as tests/test_table_stylizer_import.py drives the import: the real editor window, the file picker patched to give
a made-up reference; what was taken is read in the words Properties shows, in the flow, in the sample, and in the Html a
run of the saved flow gives.

What the implementer must give:
- The setting `table: {cell_space: 4}` (tests/test_table_stylizer_spacing.py), and under Taken, for the whole table,
  "space between cells 4 px".
- Under "Not taken:", as "• <what> – <why>": of two spacings, the one down; of a space over 20 px, that 20 px was taken
  for it (there or under Taken); of cells that touch without sharing their lines (cellspacing="0", not collapsed, each
  cell with its own lines), the doubled lines; and the lines, or the padding, of the table look where the reference has
  none ("borders" and "padding", at the end of this file)."""

import re

import pytest

from taskloom.blocks.stylizer import _LEVELS, LOOK_SCOPES
from tests.table_stylizer_msg import write_msg
from tests.table_stylizer_output import STYLIZE, run_here
from tests.test_paths_editor_editing import clean, menu, settle
from tests.test_table_look import (IMPORT, buttons_reading, finish, in_look_window, look_table, picks, read_look,
                                   showing, this_computer, write_look)
from tests.test_table_look import said as look_said
from tests.test_table_stylizer_editor import (QUICK, click, config_of, data_table as sample_table, look_as_found,
                                              wait_for)
from tests.test_table_stylizer_import import (DATA, Importing, all_have, cells, eml, listed, not_taken, open_flow,
                                              page, reference, run_look)
from tests.test_table_stylizer_spacing import Table, is_apart

assert look_as_found and this_computer  # (fixtures: `this_computer` runs by itself, the Taskloom folder a made-up one)

GRID = "th, td { border: 1px solid #000000; padding: 6px 8px; }"
ROWS = "".join(f"<tr><td>{team}</td><td>{runs}</td></tr>\n"
               for team, runs in (("Ingest", 12), ("Billing", 7), ("Ads", 3)))
# Under Not taken: what the table has of Taskloom's own look where the reference has none of it.
OWN_LINES = ("borders", "where the reference has none to take, this table has the lines of Taskloom's own look "
             "(change them in Borders, or each side in More…)")
OWN_PADDING = ("padding", "where the reference has none to take, this table has the padding of Taskloom's own look "
               "(change it in Padding, or each side in More…)")
SPACE_LINE = re.compile(r"(?i)spac|collaps|separate|doubl")  # a line that says something about the space between cells


def table(attrs: str = "") -> str:
    """A made-up table with these attributes on its <table>."""
    return f"<table{' ' if attrs else ''}{attrs}><tr><th>Team</th><th>Runs</th></tr>\n{ROWS}</table>"


def made_up(tmp_path, kind: str, css: str, body: str | None = None):
    """A made-up reference of `kind` (html, eml or msg) with the style sheet `css` and the table `body`."""
    html = page(css, table() if body is None else body)
    if kind == "eml":
        return eml(tmp_path, "weekly.eml", html)
    if kind == "msg":
        return write_msg(tmp_path / "refs" / "weekly.msg", html=html.encode("utf-8"))
    return reference(tmp_path, "weekly.html", html)


def imported(win, monkeypatch, path) -> str:
    """What Properties says of the import of the file at `path`, once it took its look: the lines it did not show
    before."""
    importing = Importing(win, monkeypatch, path)
    importing.taken()
    return importing.new()


def taken_line(text: str) -> str:
    """The whole table's part of the "Taken: whole table: … · header row: …" line."""
    found = re.search(r"Taken: (.*)", text)
    assert found, f"no Taken line in:\n{text}"
    whole = re.search(r"whole table: ([^·]*)", found[1])
    return whole[1] if whole else ""


def in_the_html(env, win, tab, px: int):
    """A run of the saved flow gives a table whose cells stand px apart as Outlook reads it (0: that share their
    lines)."""
    assert win.save(tab), "the flow was not saved"
    settle()
    result, failed = run_here(env, tab.doc.path)
    assert result.status == "success" and failed == {}, failed
    shown = Table(result.outputs[STYLIZE, "html"].html)
    if px:
        is_apart("the block's Html", shown, px)
    else:
        attrs = shown.inner.attrs
        assert attrs.get("cellspacing") == "0" and "collapse" in attrs["style"], attrs


def takes(env, win, tab, text: str, px: int):
    assert re.search(rf"(?i)\bspace between cells {px} px", taken_line(text)), (
        f"Taken does not say the {px} px between cells: {taken_line(text)!r}")
    assert (config_of(tab).get("table") or {}).get("cell_space") == px, config_of(tab)
    in_the_html(env, win, tab, px)


# --- taken ------------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, attrs, px", [
    (GRID, 'cellspacing="3"', 3),
    ("table { border-spacing: 4px; } " + GRID, "", 4),
    ("table { border-collapse: separate; border-spacing: 3pt; } " + GRID, "", 4),
    ("table { border-spacing: 6px; } " + GRID, 'cellspacing="3"', 6),
    ("table { border-collapse: separate; } " + GRID, 'cellspacing="5"', 5),
    ("table { border-spacing: 4px 4px; } " + GRID, "", 4),
], ids=["cellspacing", "border-spacing", "in-pt", "the-css-over-the-attribute", "cellspacing-and-separate",
        "the-same-across-and-down"])
def test_the_space_between_a_references_cells_is_taken_and_said(env, win, monkeypatch, tmp_path, css, attrs, px):
    """A table with cellspacing="3", with border-spacing: 4px (or 3pt, which is 4 px), or with both, where the style
    wins as in a browser: that space is a setting of the whole table, said under Taken, not listed as not taken, and in
    the Html a run gives."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    takes(env, win, tab, text, px)
    assert not [line for line in text.splitlines() if "•" in line and SPACE_LINE.search(line)], text


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("kind", ["html", "eml", "msg"])
def test_a_reference_that_says_nothing_of_the_space_has_the_2_px_a_browser_draws(env, win, monkeypatch, tmp_path, kind):
    """The table of a page, of a saved email or of an Outlook message with neither cellspacing, border-spacing nor
    collapsed borders is shown with its cells 2 px apart: 2 px are taken and said, and shown in the sample at once."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, kind, GRID))
    takes(env, win, tab, text, 2)


@pytest.mark.invariant("TS-22")
def test_the_2_px_a_browser_draws_make_no_look_of_a_table_that_has_none(env, win, monkeypatch, tmp_path):
    """A page whose table says nothing of its look is refused as before, the flow unchanged: the 2 px are what a browser
    draws unasked, not a look. A table that says cellspacing="4" and nothing else has that look, and it is taken."""
    tab = open_flow(win, tmp_path, {"table": {"size": 15}})
    refused = Importing(win, monkeypatch, made_up(tmp_path, "html", "p { color: #333333; }"))
    refused.refused("nothing in it is a look a table here can have")
    assert config_of(tab) == {"table": {"size": 15}} and not tab.doc.dirty, config_of(tab)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", "p { color: #333333; }", table('cellspacing="4"')))
    takes(env, win, tab, text, 4)


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, px", [
    (GRID, None), ("table { border-spacing: 4px; } " + GRID, 4), ("table { border-collapse: separate; } " + GRID, 2),
    ("table { border-collapse: collapse; } " + GRID, None)],
    ids=["says-nothing", "border-spacing", "separate", "collapsed"])
def test_a_css_alone_gives_a_space_only_when_it_says_so(env, win, monkeypatch, tmp_path, css, px):
    """A .css holds no table, so a rule missing from it shows nothing: only one that gives a space, or sets the borders
    apart, is taken; otherwise the table's cells share their lines, as before, and no line speaks of a space."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, reference(tmp_path, "look.css", css))
    if px:
        takes(env, win, tab, text, px)
    else:
        assert not SPACE_LINE.search(text), text
        assert not (config_of(tab).get("table") or {}).get("cell_space"), config_of(tab)
        in_the_html(env, win, tab, 0)


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("attrs, more", [("", ""), ('cellspacing="4"', ""), ('cellspacing="0"', ""),
                                         ("", "border-spacing: 9px;")],
                         ids=["alone", "with-cellspacing", "with-cellspacing-0", "with-border-spacing"])
def test_collapsed_borders_leave_no_space_and_no_line_says_otherwise(env, win, monkeypatch, tmp_path, attrs, more):
    """border-collapse: collapse: a browser shows no space whatever cellspacing or border-spacing say, so none is
    taken and neither is listed as not taken: the reference shows nothing of them."""
    tab = open_flow(win, tmp_path)
    css = f"table {{ border-collapse: collapse; {more} }} {GRID}"
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    assert not SPACE_LINE.search(text), f"a line about a space the reference does not show: {text}"
    assert not (config_of(tab).get("table") or {}).get("cell_space"), config_of(tab)
    in_the_html(env, win, tab, 0)


@pytest.mark.invariant("TS-22")
def test_the_space_is_the_data_tables_own_not_that_of_the_table_around_it(env, win, monkeypatch, tmp_path):
    """An email whose data table is inside a layout table with cellspacing="0" and collapsed borders: a browser draws
    the data table's cells 2 px apart, as neither is handed down to it, so 2 px are taken."""
    tab = open_flow(win, tmp_path)
    layout = ('<table role="presentation" cellspacing="0" style="border-collapse: collapse; width: 100%">'
              f"<tr><td>{table()}</td></tr></table>")
    text = imported(win, monkeypatch, made_up(tmp_path, "eml", GRID, layout))
    takes(env, win, tab, text, 2)


# --- taken otherwise, or not taken: said ------------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
def test_cells_that_touch_without_sharing_their_lines_are_taken_together_and_the_doubled_lines_listed(
        env, win, monkeypatch, tmp_path):
    """cellspacing="0" and borders not collapsed, each cell with its own 1 px lines: a browser draws two lines side by
    side between two cells. The email has none of that: 0 px, one line, and Not taken says the lines are doubled."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", GRID, table('cellspacing="0"')))
    assert "Not taken:" in text, f"nothing says the reference's doubled lines are not taken: {text}"
    lines = [f"{what} {why}" for what, why in listed(text)]
    assert [line for line in lines if re.search(r"(?i)doubl", line)], f"no line on the doubled lines: {lines}"
    in_the_html(env, win, tab, 0)


@pytest.mark.invariant("TS-22")
def test_cells_that_touch_and_have_no_lines_are_taken_with_no_word_of_doubled_ones(env, win, monkeypatch, tmp_path):
    """cellspacing="0", borders not collapsed, and no lines at all: nothing is doubled, so nothing says so; the
    lines, and the header row's padding, which the reference has not, are listed as Taskloom's own."""
    tab = open_flow(win, tmp_path)
    css = "th { background-color: #1f4e79; color: #ffffff; } td { padding: 6px; }"
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table('cellspacing="0"')))
    assert not_taken(text) == [OWN_LINES, OWN_PADDING], text
    in_the_html(env, win, tab, 0)


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, attrs", [(GRID, 'cellspacing="30"'), ("table { border-spacing: 30px; } " + GRID, "")],
                         ids=["cellspacing", "border-spacing"])
def test_a_space_over_20_px_is_taken_as_20_and_said(env, win, monkeypatch, tmp_path, css, attrs):
    """30 px between cells, more than the setting takes: 20 px are taken, and a line names the 30 of the reference."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    takes(env, win, tab, text, 20)
    assert [line for line in text.splitlines() if re.search(r"\b30\b|\b30px", line)], f"no line names the 30 px: {text}"


@pytest.mark.invariant("TS-22")
def test_of_two_spaces_the_one_across_is_taken_and_the_one_down_listed(env, win, monkeypatch, tmp_path):
    """border-spacing: 4px 10px (4 px across, 10 px down): 4 px are taken, and Not taken names the 10 with why."""
    tab = open_flow(win, tmp_path)
    css = "table { border-spacing: 4px 10px; } " + GRID
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css))
    takes(env, win, tab, text, 4)
    listed(text, re.compile(r"\b10 ?px"))


# --- the import again, Undo, the Table look ---------------------------------------------------------------------------

@pytest.mark.invariant("TS-22")
def test_the_next_import_replaces_the_space_the_first_one_took_and_undo_gives_it_back(env, win, monkeypatch, tmp_path):
    """A flow whose cells are 6 px apart: a reference with collapsed borders brings them together again; Undo, one
    step, and they are 6 px apart; the sample shows each at once."""
    tab = open_flow(win, tmp_path, {"table": {"cell_space": 6}})
    path = made_up(tmp_path, "html", "table { border-collapse: collapse; } " + GRID)
    imported(win, monkeypatch, path)
    assert not (config_of(tab).get("table") or {}).get("cell_space"), config_of(tab)
    menu(win, "Undo").trigger()
    settle()
    assert config_of(tab) == {"table": {"cell_space": 6}}, config_of(tab)
    in_the_html(env, win, tab, 6)


NO_SPACE = pytest.mark.parametrize("css, attrs", [
    ("table { border-collapse: collapse; } " + GRID, ""), (GRID, 'cellspacing="0"')],
    ids=["collapsed", "cellspacing-0"])


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@NO_SPACE
def test_a_reference_with_no_space_has_none_where_the_table_look_sets_one(env, win, monkeypatch, tmp_path, css, attrs):
    """The Table look in Settings sets 4 px between cells, which the flow's table has. A reference whose cells touch
    (collapsed borders, or cellspacing="0"): its look has no space, so the table has none, and Taken says so."""
    write_look(win.home.root, {"table": {"cell_space": 4}})
    tab = open_flow(win, tmp_path)
    in_the_html(env, win, tab, 4)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    takes(env, win, tab, text, 0)


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@NO_SPACE
def test_a_space_the_table_look_sets_later_is_not_the_references(env, win, monkeypatch, tmp_path, css, attrs):
    """The same references with no space set in Settings: Taken says nothing of a space, as nothing changes. 4 px set in
    the Table look after the import leave the table as the reference has it, as they do its padding."""
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    assert not SPACE_LINE.search(taken_line(text)), text
    write_look(win.home.root, {"table": {"cell_space": 4}})
    in_the_html(env, win, tab, 0)


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
def test_a_css_that_says_nothing_of_a_space_leaves_the_table_looks_own(env, win, monkeypatch, tmp_path):
    """A .css with no word on the space between cells shows none of its own: the 4 px of the Table look stay, as its
    padding does where a reference says none, and no line speaks of a space."""
    write_look(win.home.root, {"table": {"cell_space": 4}})
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, reference(tmp_path, "look.css", GRID))
    assert not SPACE_LINE.search(text), text
    in_the_html(env, win, tab, 4)


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
def test_the_table_look_window_does_not_drop_the_space_in_silence(win, tmp_path, monkeypatch, look_as_found):
    """The same import in the Table look window (Settings), of a table with cellspacing="4": its cells' space is kept
    in the table look and shows in the window's sample, or the window lists it under Not taken; never neither."""
    picks(monkeypatch, made_up(tmp_path, "html", GRID, table('cellspacing="4"')))
    got = {}

    def do(window):
        showing(window)
        click(buttons_reading(window, IMPORT)[0])
        wait_for(lambda: "Imported the look of" in look_said(window), 90, lambda: look_said(window))
        settle()
        got.update(said=look_said(window), apart=round(look_table(window).format().cellSpacing()))
        finish(window, "OK")

    in_look_window(win, do)
    kept = (read_look(win.home.root).get("table") or {}).get("cell_space")
    lines = [line for line in got["said"].splitlines() if "•" in line and SPACE_LINE.search(line)]
    assert (kept, got["apart"]) == (4, 4) or lines and "cell_space" not in str(read_look(win.home.root)), (
        f"kept {kept}, the sample's cells {got['apart']} px apart, and the window said: {got['said']}")
    assert not [line for line in lines if "not one of the looks" in line], f"the space between cells is a look: {lines}"


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-4")
def test_the_sample_shows_the_space_an_import_took(win, qtbot, monkeypatch, tmp_path):
    """After a run, a reference with cellspacing="5" imported: the sample's cells stand 5 px apart at once."""
    from tests.test_table_stylizer_clicks import ran

    ran(win, qtbot, tmp_path, "table = pl.DataFrame({'team': ['Ingest', 'Billing'], 'runs': [12, 7]})\n")
    imported(win, monkeypatch, made_up(tmp_path, "html", GRID, table('cellspacing="5"')))
    wait_for(lambda: round(sample_table(win).format().cellSpacing()) == 5, QUICK,
             lambda: f"the sample's cells are {sample_table(win).format().cellSpacing()} px apart, not 5")
    clean(win)


# --- the lines and the padding the reference has not ------------------------------------------------------------------

SIDES = ("top", "right", "bottom", "left")
RED = {"width": 3, "style": "solid", "color": "#c00000"}
HEAD = "th { background-color: #1f4e79; color: #ffffff; } "
PADDED = HEAD + "th, td { padding: 6px; } "
LINED_LOOK = {"table": {"borders": "grid", "border": RED}, "header": {"border_bottom": RED}}


def of_settings(line: tuple[str, str]) -> tuple[str, str]:
    """That line where the lines or the padding are the Table look's in Settings."""
    return line[0], line[1].replace("Taskloom's own look", "the Table look in Settings")


def listed_exactly(text: str, lines: list):
    """The lines under Not taken are these, or there is no such list when there are none."""
    assert (not_taken(text) if "Not taken:" in text else []) == lines, text


def lines_are(look, where: str, **sides: str):
    """The header's or the body's cells have these lines, and none on the sides not named."""
    for side in SIDES:
        all_have(look, where, f"border-{side}", sides.get(side, "none"))


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("kind, css, attrs", [
    ("html", "", 'border="0"'), ("eml", "", 'border="0" cellspacing="0" style="border: 1px solid #000000"'),
    ("html", "", 'style="border: none"'), ("html", "table { border-width: 0; }", ""),
    ("css", "table { border: 0; }", ""), ("css", "th, td { border: none; }", ""),
    ("eml", "th, td { border-style: none; }", ""), ("html", "th, td { border-width: 0; }", ""),
    ("css", "th, td { border: 0 solid #cccccc; }", ""),
], ids=["border-0", "border-0-and-a-frame", "the-tables-style", "the-tables-width-0", "css-of-the-table", "css-none",
        "style-none", "width-0", "0-solid"])
def test_a_reference_that_says_it_has_no_borders_gives_none_whatever_settings_sets(
        env, win, monkeypatch, tmp_path, kind, css, attrs):
    """border="0" on the table, or border none, 0, border-width: 0 or border-style: none in its style or a style sheet,
    of the table or its cells: Borders is None in the flow and under Taken, and no cell of the email has a line, though
    the Table look in Settings sets a red grid and a line of its own under the header row."""
    write_look(win.home.root, LINED_LOOK)
    tab = open_flow(win, tmp_path)
    path = (reference(tmp_path, "look.css", PADDED + css) if kind == "css" else
            made_up(tmp_path, kind, PADDED + css, table(attrs)))
    text = imported(win, monkeypatch, path)
    assert "borders none" in taken_line(text), text
    assert config_of(tab)["table"].get("borders") == "none", config_of(tab)
    assert not [line for line in text.splitlines() if line.startswith("• borders")], text
    look = run_look(env, win, tab)
    lines_are(look, "header")
    lines_are(look, "body")


@pytest.mark.invariant("TS-22")
def test_border_0_leaves_only_the_lines_the_cells_say(env, win, monkeypatch, tmp_path):
    """border="0" on the table and a line under each cell of the body: the email has that line, no other, and nothing
    is listed."""
    tab = open_flow(win, tmp_path)
    css = PADDED + "td { border-bottom: 1px solid #cccccc; }"
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table('border="0" cellspacing="0"')))
    assert "Not taken:" not in text, text
    look = run_look(env, win, tab)
    lines_are(look, "header")
    lines_are(look, "body", bottom="1px solid #cccccc")


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, attrs", [(HEAD, 'cellpadding="0"'), (HEAD + "th, td { padding: 0; }", "")],
                         ids=["cellpadding-0", "css"])
def test_a_padding_of_0_is_taken_whatever_settings_sets(env, win, monkeypatch, tmp_path, css, attrs):
    """cellpadding="0", or padding: 0 in a style sheet, over a padding of 9 px in the Table look in Settings: the
    email's cells have none, and no line speaks of the Table look's."""
    write_look(win.home.root, {"table": {f"padding_{side}": 9 for side in SIDES}})
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    assert not [line for line in text.splitlines() if line.startswith("• padding")], text
    look = run_look(env, win, tab)
    for where in ("header", "body"):
        for side in SIDES:
            all_have(look, where, f"padding-{side}", "0px")


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("kind", ["html", "css", "eml"])
def test_lines_and_padding_the_reference_has_not_are_listed_as_taskloom_s_own(env, win, monkeypatch, tmp_path, kind):
    """A reference that says nothing of borders nor of padding: the email's table keeps Taskloom's own, as before, and
    Not taken has one line for each, saying whose they are and what to press."""
    tab = open_flow(win, tmp_path)
    css = "table { border-collapse: collapse; } " + HEAD
    path = reference(tmp_path, "look.css", css) if kind == "css" else made_up(tmp_path, kind, css)
    text = imported(win, monkeypatch, path)
    listed_exactly(text, [OWN_LINES, OWN_PADDING])
    look = run_look(env, win, tab)
    grey = look.header[0].style["border-top"]
    assert grey.startswith("1px solid #"), grey
    for where in ("header", "body"):
        lines_are(look, where, **dict.fromkeys(SIDES, grey))
        all_have(look, where, "padding-left", "10px")


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("settings, lines", [
    ({"table": {"border": RED, "size": 15}}, [of_settings(OWN_LINES), OWN_PADDING]),
    ({"table": {"borders": "outside", "cell_space": 4}}, [of_settings(OWN_LINES), OWN_PADDING]),
    ({"table": {"borders": "none"}, "header": {"border_bottom": RED}}, [of_settings(OWN_LINES), OWN_PADDING]),
    ({"header": {"border_bottom": RED, "padding_top": 9}}, [of_settings(OWN_LINES), of_settings(OWN_PADDING)]),
    ({"table": {"borders": "none", "padding_left": 9}}, [of_settings(OWN_PADDING)]),
    ({"table": {"border": {**RED, "width": 0}, **{f"padding_{side}": 1 for side in SIDES}}}, []),
    ({"table": {"borders": "none", **{f"padding_{side}": 0 for side in SIDES}}}, []),
], ids=["a-border", "outside", "under-the-header-alone", "the-header-rows-too", "no-lines-and-a-padding",
        "0-px-lines-and-a-browsers-padding", "none-of-either"])
def test_the_lines_and_padding_kept_from_settings_are_said_to_be_its_own_and_none_when_it_has_none(
        win, monkeypatch, tmp_path, settings, lines):
    """The same reference over a Table look in Settings: a line for its borders and one for its padding, each only when
    the table has some the reference does not show (a browser gives a cell 1 px of padding unasked)."""
    write_look(win.home.root, settings)
    open_flow(win, tmp_path)
    css = "table { border-collapse: collapse; } " + HEAD
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css))
    listed_exactly(text, lines)
    clean(win)


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, attrs, lines", [
    ("th, td { padding: 6px; border-bottom: 1px solid #cccccc; }", "", [OWN_LINES]),
    ("td { border: 1px solid #cccccc; padding: 6px; }", "", [OWN_LINES, OWN_PADDING]),
    ("td { border: none; padding: 0; }", "", [OWN_LINES, OWN_PADDING]),
    ("th, td { padding: 6px; border: 1px solid #cccccc; }", "", []),
    ("th, td { padding: 6px; }", 'border="1"',
     [("border=1 on table", "not one of the looks a table here can have"), OWN_LINES]),
], ids=["a-line-under-each-row", "the-body-alone", "none-in-the-body-alone", "all-four", "a-kind-not-had-here"])
def test_a_reference_with_some_lines_says_whose_the_others_are(win, monkeypatch, tmp_path, css, attrs, lines):
    """A line under each cell only, or the body's lines and padding only: Not taken says that the others are Taskloom's
    own. Also where the reference's lines are not of a kind a table here can have (border="1"); not when all the cells
    have their four lines and their padding."""
    open_flow(win, tmp_path)
    css = "table { border-collapse: collapse; } " + HEAD + css
    text = imported(win, monkeypatch, made_up(tmp_path, "html", css, table(attrs)))
    listed_exactly(text, lines)
    clean(win)


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
def test_the_table_look_window_says_which_lines_and_padding_are_its_own(win, tmp_path, monkeypatch, look_as_found):
    """The same import in the Table look window, whose look had red lines: it takes the place of that look, so the lines
    and the padding the reference has not are Taskloom's own, and the window lists both."""
    write_look(win.home.root, LINED_LOOK)
    picks(monkeypatch, made_up(tmp_path, "html", "table { border-collapse: collapse; } " + HEAD))
    got = {}

    def do(window):
        showing(window)
        click(buttons_reading(window, IMPORT)[0])
        wait_for(lambda: "Imported the look of" in look_said(window), 90, lambda: look_said(window))
        got["said"] = look_said(window)
        finish(window, "OK")

    in_look_window(win, do)
    listed_exactly(got["said"], [OWN_LINES, OWN_PADDING])


# --- each property the import can take, whatever the Table look in Settings sets --------------------------------------

SAID = "1px dashed #123456"
LISTED = "a line under Not taken"  # (for what a table here cannot have)


def styled(*props: str):
    """These CSS properties of each of `found`, a table's cells."""
    return lambda look, found: {cell.style.get(prop) for cell in found for prop in props}


def attribute(name: str):
    """This attribute of the table."""
    return lambda look, found: {look.table.get(name)}


def written_in(look, found) -> set:
    """How the texts of `found` are written: as typed, in capitals, or neither."""
    typed = [*DATA, *DATA["team"]]
    texts = [cell.text for cell in found if cell.text.isalpha()]
    return {"as typed" if text in typed else "capitals" if text.isupper() else text for text in texts}


# {property: (where the block's Html has it, [(what the Table look in Settings sets, what a reference says instead: the
# style of its cells, of its table ("table …") or of its rows ("tr…"), or an attribute of its table ("<table …>"); what
# the table then has: that value, or none)])}. A property the table look can set is a setting of its cells or of the
# whole table, or the stripes' fill.
STATED = {
    "font": (styled("font-family"), [("Georgia", "font-family: Verdana", "Verdana, Geneva, sans-serif")]),
    "size": (styled("font-size"), [(22, "font-size: 15px", "15px")]),
    "letter_spacing": (styled("letter-spacing"), [
        (3, "letter-spacing: 1.5px", "1.5px"), (3, "letter-spacing: 0", "0px"), (3, "letter-spacing: normal", "0px")]),
    "color": (styled("color"), [("#c00000", "color: #123456", "#123456")]),
    "fill": (styled("background-color"), [
        ("#ffd0d0", "background-color: #123456", "#123456"), ("#ffd0d0", "background-color: transparent", None),
        ("#ffd0d0", "background: none", None)]),
    "bold": (styled("font-weight"), [(True, "font-weight: normal", "normal"), (False, "font-weight: bold", "bold")]),
    "italic": (styled("font-style"), [
        (True, "font-style: normal", "normal"), (False, "font-style: italic", "italic")]),
    "line": (styled("text-decoration"), [
        ("underline", "text-decoration: line-through", "line-through"),
        ("underline", "text-decoration: none", "none")]),
    "case": (written_in, [("lower", "text-transform: uppercase", "capitals"),
                          ("upper", "text-transform: none", "as typed")]),
    "line_height": (styled("line-height"), [
        (40, "line-height: 20px", "20px"), (40, "line-height: normal", LISTED)]),
    "align": (styled("text-align"), [("center", "text-align: right", "right"), ("right", "text-align: left", "left")]),
    "valign": (styled("vertical-align"), [
        ("bottom", "vertical-align: top", "top"), ("top", "vertical-align: middle", "middle")]),
    **{f"padding_{side}": (styled(f"padding-{side}"), [(9, "padding: 4px", "4px"), (9, "padding: 0", "0px")])
       for side in SIDES},
    "border": (styled(*(f"border-{side}" for side in SIDES)), [
        (RED, f"border: {SAID}", SAID), (RED, "border: none", "none"), (RED, "border: 0", "none")]),
    **{f"border_{side}": (styled(f"border-{side}"), [
        (RED, f"border: {SAID}", SAID), (RED, f"border-{side}: {SAID}", SAID), (RED, f"border-{side}: none", "none")])
       for side in SIDES},
    "borders": (styled(*(f"border-{side}" for side in SIDES)), [
        ("none", f"border: {SAID}", SAID), ("rows", f"border: {SAID}", SAID), ("outside", f"border: {SAID}", SAID),
        ("grid", "border: none", "none"), ("rows", "border: none", "none"), ("outside", "border: none", "none")]),
    "cell_space": (attribute("cellspacing"), [
        (4, "table { border-spacing: 2px; }", "2"), (4, '<table cellspacing="2">', "2"),
        (4, "table { border-collapse: collapse; }", "0"), (4, '<table cellspacing="0">', "0")]),
    "width": (attribute("width"), [
        ("fit", "table { width: 100%; }", "100%"), ("full", "table { width: auto; }", None)]),
    "position": (attribute("align"), [
        ("left", "table { margin: 0 auto; }", "center"), ("center", '<table align="left">', None)]),
    "stripes fill": (lambda look, found: {cell.style.get("background-color") for cell in look.rows[1]}, [
        ("#ffd0d0", "tr:nth-child(odd) td { background-color: #123456; }", "#123456"),
        ("#ffd0d0", "td { background-color: #123456; }", "#123456"),
        ("#ffd0d0", "tr:nth-child(odd) td { background: none; }", None),
        ("#ffd0d0", "td { background: none; }", None)]),
}
ALONE = ("fill", "borders")  # (what the header row or the body has of these depends on the whole table's setting)
PROPERTIES = [f"stripes {key}" if scope == "stripes" else key for scope in LOOK_SCOPES for key in _LEVELS[scope]
              if scope == "stripes" or scope == "table" or key not in _LEVELS["table"]]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("name", PROPERTIES)
def test_the_table_has_what_the_reference_says_whatever_settings_sets(env, win, monkeypatch, tmp_path, name):
    """Each property the import can take (every setting of the table look: a new one fails here until STATED says it):
    the Table look in Settings sets it for the whole table, the header row and the body, and a reference says another
    value, or none of it (a fill and borders also of its header row alone and of its body alone). After the import, the
    block's Html has what the reference says; where a table here cannot have it, Not taken names it."""
    assert name in STATED, f"no reference here says anything of {name!r}"
    read, said = STATED[name]
    key, wrong = name.removeprefix("stripes "), []
    scopes = ["stripes"] if key != name else [scope for scope in LOOK_SCOPES[:3] if key in _LEVELS[scope]]
    said = [(there, says, shown, where) for there, says, shown in said
            for where in ("th, td", "th", "td") if where == "th, td" or name in ALONE]
    for n, (there, says, shown, where) in enumerate(said):
        write_look(win.home.root, {scope: {key: there} for scope in scopes})
        attrs = says[len("<table "):-1] if says.startswith("<") else ""
        css = "" if attrs else says if "{" in says else f"{where} {{ {says}; }}"
        tab = open_flow(win, tmp_path, name=f"report-{n}.yaml")
        text = imported(win, monkeypatch, reference(tmp_path, f"look-{n}.html", page(PADDED + css, table(attrs))))
        look = run_look(env, win, tab)
        has = read(look, [cell for part, tag in (("header", "th"), ("body", "td")) if tag in where
                          for cell in cells(look, part)])
        if shown == LISTED and f"• {says.replace(':', '')} on " in text:
            has = {LISTED}
        if has != {shown}:
            wrong.append(f"{there!r} in Settings, {css or says} in the reference: the table has {has}, not {shown!r}")
    assert not wrong, f"{name}:\n" + "\n".join(wrong)


@pytest.mark.invariant("TS-22")
@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("where, parts", [("th, td", ("header", "body")), ("th", ("header",))],
                         ids=["all-the-cells", "the-header-row"])
def test_borders_settings_sets_later_leave_the_references_lines(env, win, monkeypatch, tmp_path, where, parts):
    """A reference with a line on every side of its cells, or of its header row's, imported with no Table look set.
    Borders: None set in Settings after the import, or on the computer the flow then runs on, leaves those lines."""
    tab = open_flow(win, tmp_path)
    imported(win, monkeypatch, made_up(tmp_path, "html", f"{PADDED} {where} {{ border: {SAID}; }}"))
    write_look(win.home.root, {"table": {"borders": "none"}})
    look = run_look(env, win, tab)
    for part in parts:
        lines_are(look, part, **dict.fromkeys(SIDES, SAID))


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("settings, css, part", [
    ({}, "table { background-color: transparent; }", "header"),
    ({"body": {"fill": "#123456", "color": "#ffffff"}}, "td { background: none; }", "body"),
], ids=["the-header-row", "the-body-over-settings"])
def test_text_whose_fill_the_reference_takes_away_can_still_be_read(
        env, win, monkeypatch, tmp_path, settings, css, part):
    """The white text of Taskloom's own header row, or of the body as Settings has it, is there for the fill under it.
    A reference that says its cells have no fill, and no colour of their text, has it black, as a browser draws it:
    so has the table, and Taken says so."""
    write_look(win.home.root, settings)
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", "th, td { padding: 6px; } " + css))
    assert re.search(r"Taken: .*color #000000", text), text
    look = run_look(env, win, tab)
    assert {(c.style.get("background-color"), c.style["color"]) for c in cells(look, part)} == {(None, "#000000")}


COLOURS = {"table": {"color": "#445566"}, "header": {"color": "#c6efce"}, "body": {"color": "#7f0000"}}  # (Settings')
TASKLOOMS = {"#c6efce": "#ffffff", "#7f0000": "#1c2530"}  # Taskloom's own, where Settings sets none
NO_COLOUR = [  # what the reference says of its fills and its text -> the text's colour in the header row, in the body
    ("th { background: #f2f2f2; }", "#000000", "#7f0000"),
    ("td { background: #fff2cc; }", "#c6efce", "#000000"),
    ("tr:nth-child(odd) td { background: #eeeeee; }", "#c6efce", "#000000"),
    ("table { background: #ffffff; }", "#000000", "#000000"),
    ("table { color: #1f4e79; } th { background: #f2f2f2; }", "#1f4e79", "#1f4e79"),
    ("body { color: #1f4e79; } th, td { background: #f2f2f2; }", "#1f4e79", "#1f4e79"),
    ("body { color: #1f4e79; } th { background: #f2f2f2; color: inherit; }", "#1f4e79", "#1f4e79"),
    ("th { background: #f2f2f2; color: inherit; }", "#000000", "#7f0000"),
    ("th { background: #1f4e79; color: rgba(255, 255, 255, 0.9); }", "#c6efce", "#7f0000"),
]


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css, header, body", NO_COLOUR, ids=[
    "the-header-row", "the-body", "the-stripes", "the-whole-table", "a-colour-from-the-table", "a-colour-from-the-page",
    "said-to-be-inherited", "nothing-to-inherit", "a-colour-not-taken"])
@pytest.mark.parametrize("settings", [{}, COLOURS], ids=["taskloom", "settings"])
def test_text_on_a_fill_the_reference_gives_no_colour_is_black(
        env, win, monkeypatch, tmp_path, settings, css, header, body):
    """A reference fills its header row, its body, every other row or the whole table, and says nothing of the text's
    colour there: a browser draws it black, and so has the table, not in the white of Taskloom's header row nor in the
    colour of the Table look in Settings. A colour the reference gives its table or its page wins; one it says that
    a table here cannot have is under Not taken, and the text stays as it was."""
    write_look(win.home.root, settings)
    tab = open_flow(win, tmp_path)
    text = imported(win, monkeypatch, made_up(tmp_path, "html", "th, td { padding: 6px; } " + css))
    if not settings:
        header, body = (TASKLOOMS.get(c, c) for c in (header, body))
    look = run_look(env, win, tab)
    assert [{c.style["color"] for c in cells(look, part)} for part in ("header", "body")] == [{header}, {body}], text
    assert ("• color rgba(255, 255, 255, 0.9) on th – " in text) == ("rgba" in css), text
