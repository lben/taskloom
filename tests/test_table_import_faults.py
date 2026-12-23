"""TS-22 (stage 8c): looks of a reference that "Import look from file…" read otherwise than a browser draws them, or
dropped with no line: a space between cells a browser ignores, alone or after one it keeps; a space of inherit or
initial; a cell's normal line height beside px in the rest of its row, or said in a font shorthand; a line thinner than
1 px; a later value for the same cells or table that a browser ignores, or that it draws and the import cannot read
(calc(), color-mix(), var(), 1vw), and one a browser ignores in a row past the 10th; for every property the import
reads, a value a browser draws that the import cannot read said alone (a system colour, var() with a fallback, calc(),
1vw) or as a system colour after one it reads, and a later one a browser ignores, also one that reads like a look
(letter-spacing: 10%, rgb(1, 2 3), font-weight: 1001), with a doctype or none; for every property a reference may set
on its table, rows or cells, one value said alone (ALONE), also written the other ways CSS reads it (+4px, 4e0px, 4PX,
rgb(+31, 78, 121), font-weight: 6e2, border-spacing: revert-layer): taken when the import reads it, else listed once
with why, as ignored only when a browser ignores it, and then never taken; the same for one value of each of those
properties on the table's caption, columns, header, body or footer, and for a look said on a div around the table or on
the page's body, with a doctype or none; a fill on a div, the body or a layout table's cell around the table, taken
where the table's cells show it, else listed with why; border-spacing: revert-layer after 4px; a rule for col or
colgroup (in a <style> block, a linked .css or a .css alone), taken or listed as the same look on each <col> is; a
padding, width, margin, height or border around the table, listed with why; a column's fill or width where cells span
columns or rows; border-spacing: inherit in a div, the body or a layout table's cell saying a space or none. What a
browser draws was read in Chromium 140 (Qt WebEngine): border-spacing inherit and initial give 0px in a page that says
no space around the table, and of 4px then 4px 6px 8px (in one rule or two) the 4px stays; border-spacing
calc(2px + 2px) gives 4px and 1vw 10px in a window 1000 px wide, -4px the 2px of a table that says nothing; of each of
LATER's earlier values then a later one, in one rule or two, the earlier stays when the later is ignored, and the later
is drawn otherwise.

Driven through the real editor window as the user does (tests/test_table_stylizer_import.py's Importing: Properties'
import button clicked, the file picker patched to give a made-up reference). What the import says is read in
Properties; what it took is read in the table a run of the saved flow writes (run as `taskloom run` runs it)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_look import this_computer, write_look  # noqa: E402
from tests.test_table_stylizer_editor import said, wait_for  # noqa: E402
from tests.test_table_stylizer_import import (FIRST_ROWS, IMPORT_WAIT, ROWS, Importing, all_have, cells,  # noqa: E402
                                              data_table, eml, not_taken, open_flow, page, reference, run_look)
from tests.test_table_stylizer_import_spacing import (attribute, imported, in_the_html, styled,  # noqa: E402
                                                      taken_line, written_in)
from tests.test_table_stylizer_import_spacing import table as table_with  # noqa: E402

assert this_computer  # (a fixture that runs by itself: the Taskloom folder is the test's own)

SIDES = ("top", "right", "bottom", "left")


@pytest.mark.invariant("TS-22")
def test_a_space_between_cells_a_browser_ignores_keeps_its_2_px_and_says_why(env, win, monkeypatch, tmp_path):
    """border-spacing takes one length or two: a browser ignores one of three and draws the 2 px a table that says
    nothing has. The table written has those 2 px, and Not taken names what was written and says a browser ignores
    it."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "spacing.html", page("table { border-spacing: 4px 6px 8px } th, td { padding: 4px }"))

    importing = Importing(win, monkeypatch, path)
    importing.taken()
    said = importing.new()
    look = run_look(env, win, tab)

    assert look.table.get("cellspacing") == "2", look.table
    spacing = [(what, why) for what, why in not_taken(said) if "border-spacing" in what]
    assert any("4px 6px 8px" in what and re.search(r"\bbrowsers?\b", why, re.I) for what, why in spacing), spacing


@pytest.mark.invariant("TS-22")
def test_a_cells_normal_line_height_beside_px_in_its_row_is_said(env, win, monkeypatch, tmp_path):
    """Header cells of 20 px line height but one of normal: the import says what it did with that normal, under Taken
    or under Not taken; it is never dropped without a line."""
    tab = open_flow(win, tmp_path)
    table = ('<table class="report"><thead><tr><th>Team</th><th>Runs</th><th class="day">Day</th></tr></thead>'
             "<tbody><tr><td>Ingest</td><td>12</td><td>Mon</td></tr><tr><td>Billing</td><td>7</td><td>Tue</td></tr>"
             "</tbody></table>")
    css = "th { line-height: 20px; padding: 4px } th.day { line-height: normal } td { padding: 4px }"
    path = reference(tmp_path, "heights.html", page(css, table))

    importing = Importing(win, monkeypatch, path)
    importing.taken()
    said = importing.new()
    assert win.save(tab), "the flow was not saved"

    assert [line for line in said.splitlines() if "normal" in line and "th.day" in line], said


@pytest.mark.invariant("TS-22")
def test_a_line_thinner_than_1_px_is_taken_as_the_1_px_a_browser_draws(env, win, monkeypatch, tmp_path):
    """Lines of 0.4 px around every cell: a browser draws each as a line of 1 px (a line above 0 never thinner than
    one pixel), so the table written has lines of 1 px on every side of every cell."""
    tab = open_flow(win, tmp_path)
    css = "table { border-collapse: collapse } th, td { padding: 4px; border: 0.4px solid #000000 }"
    path = reference(tmp_path, "thin.html", page(css))

    Importing(win, monkeypatch, path).taken()

    look = run_look(env, win, tab)
    for where in ("header", "body"):
        for side in SIDES:
            all_have(look, where, f"border-{side}", "1px solid #000000")


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("value", ["inherit", "initial"])
def test_a_space_between_cells_of_inherit_or_initial_is_the_0_px_a_browser_draws(env, win, monkeypatch, tmp_path,
                                                                                    value):
    """border-spacing: initial is the property's start value, 0; inherit is the page's, which says nothing and so is 0
    too. A browser draws the cells touching: over a Table look in Settings of 4 px between cells, the table written has
    none, and Taken says so."""
    write_look(win.home.root, {"table": {"cell_space": 4}})
    tab = open_flow(win, tmp_path)
    css = f"table {{ border-spacing: {value} }} th, td {{ padding: 4px }}"

    said = imported(win, monkeypatch, reference(tmp_path, "spacing.html", page(css)))
    in_the_html(env, win, tab, 0)

    assert re.search(r"(?i)\bspace between cells 0 px", taken_line(said)), said


@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("css", [
    "table { border-spacing: 4px; border-spacing: 4px 6px 8px }",
    "table { border-spacing: 4px } table { border-spacing: 4px 6px 8px }",
], ids=["one_rule", "two_rules"])
def test_a_space_a_browser_ignores_after_one_it_keeps_leaves_that_one(env, win, monkeypatch, tmp_path, css):
    """A border-spacing of 4px, then one of three lengths for the same table: a browser ignores the second and keeps
    the first. The table written has 4 px between cells, Taken says so, and Not taken names the second and says a
    browser ignores it."""
    tab = open_flow(win, tmp_path)

    said = imported(win, monkeypatch, reference(tmp_path, "spacing.html", page(css + " th, td { padding: 4px }")))
    in_the_html(env, win, tab, 4)

    assert re.search(r"(?i)\bspace between cells 4 px", taken_line(said)), said
    spacing = [(what, why) for what, why in not_taken(said) if "border-spacing" in what]
    assert any("4px 6px 8px" in what and re.search(r"\bbrowsers?\b", why, re.I) for what, why in spacing), spacing


@pytest.mark.invariant("TS-22")
def test_a_normal_line_height_said_in_a_font_shorthand_is_said(env, win, monkeypatch, tmp_path):
    """font: 12px/normal Arial sets the cells' line height to normal, where the Table look in Settings sets 30 px: the
    import says what it did with that line height, under Taken or under Not taken; it is never dropped without a
    line."""
    write_look(win.home.root, {"table": {"line_height": 30}})
    tab = open_flow(win, tmp_path)
    css = "th, td { font: 12px/normal Arial; padding: 4px }"

    said = imported(win, monkeypatch, reference(tmp_path, "heights.html", page(css)))
    assert win.save(tab), "the flow was not saved"

    assert [line for line in said.splitlines() if re.search(r"(?i)line[ -]height", line)], said


# --- what a browser draws but the import cannot read, and what it ignores ---------------------------------------------

IGNORED = re.compile(r"(?i)\bbrowsers? ignores? it\b")
CANNOT_READ = re.compile(r"(?i)\b(cannot|can't|can not|could not|couldn't)\b[^.;]*\bread\b")
IN_PX = re.compile(r"\b\d+(\.\d+)?px\b")  # (an example written in px)
KEPT = re.compile(r"(?i)\b(kept|keeps)\b")


def import_ended(win, monkeypatch, path) -> str:
    """What Properties says once the import of the file at `path` took its look: the lines it did not show before. It
    fails at once, saying why, when the import took nothing."""
    importing = Importing(win, monkeypatch, path)
    wait_for(lambda: re.search(r"Imported the look of|Nothing imported from", importing.new()), IMPORT_WAIT,
             importing.new)
    assert "Imported the look of" in importing.new(), importing.new()
    importing.taken()
    return importing.new()


def naming(said: str, value: str) -> list[tuple[str, str]]:
    """The lines of Not taken whose what holds `value` (not as the start of a longer value: #12345 is not #123456)."""
    return [(what, why) for what, why in not_taken(said) if re.search(re.escape(value) + r"(?![\w-])", what)]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("value", ["calc(2px + 2px)", "1vw"])
def test_a_space_between_cells_a_browser_draws_but_the_import_cannot_read_is_never_said_to_be_ignored(
        env, win, monkeypatch, tmp_path, value):
    """A table says border-spacing: calc(2px + 2px) or 1vw, lengths a browser draws (4 px; 10 px in a window 1000 px
    wide) that the import cannot read. Not taken names it, says Taskloom cannot read it and shows how to write it in
    px; it never says a browser ignores it."""
    tab = open_flow(win, tmp_path)
    css = f"table {{ border-spacing: {value} }} th, td {{ padding: 4px }}"

    said = import_ended(win, monkeypatch, reference(tmp_path, "spacing.html", page(css)))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said, value)
    assert lines and not [why for _, why in lines if IGNORED.search(why)], lines or said
    assert [why for _, why in lines if CANNOT_READ.search(why) and IN_PX.search(why)], lines


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("value", ["4px 6px 8px", "-4px"])
def test_a_space_between_cells_a_browser_ignores_is_said_to_be_ignored(env, win, monkeypatch, tmp_path, value):
    """A table says border-spacing: 4px 6px 8px (three lengths) or -4px (under 0): no length a browser draws, so it
    ignores it. Not taken names it and says a browser ignores it."""
    tab = open_flow(win, tmp_path)
    css = f"table {{ border-spacing: {value} }} th, td {{ padding: 4px }}"

    said = import_ended(win, monkeypatch, reference(tmp_path, "spacing.html", page(css)))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said, value)
    assert lines and all(IGNORED.search(why) for _, why in lines), lines or said


# {name: (where, property, its earlier value, a later value a browser ignores, a later value a browser draws that the
# import cannot read, custom properties of the table that value reads, how the table a run writes is read, what it shows
# of the earlier value)}: every property the import reads, of the cells or of the table. Each earlier value is none the
# table has from Taskloom's own look, nor from the import when the reference says nothing of it.
LATER = {
    "color": ("th, td", "color", "#123456", "#12345", "color-mix(in srgb, #ff0000 50%, #0000ff)", "",
              styled("color"), "#123456"),
    "background-color": ("th, td", "background-color", "#123456", "#12345", "color-mix(in srgb, #ff0000 50%, #0000ff)",
                         "", styled("background-color"), "#123456"),
    "font-family": ("th, td", "font-family", "Verdana", "12px", "var(--font)", "--font: Georgia",
                    styled("font-family"), "Verdana, Geneva, sans-serif"),
    "font-size": ("th, td", "font-size", "15px", "-4px", "calc(10px + 2px)", "", styled("font-size"), "15px"),
    "font-weight": ("th, td", "font-weight", "bold", "heavy", "var(--weight)", "--weight: normal",
                    styled("font-weight"), "bold"),
    "font-style": ("th, td", "font-style", "italic", "slanted", "var(--style)", "--style: normal",
                   styled("font-style"), "italic"),
    "text-transform": ("th, td", "text-transform", "uppercase", "shout", "var(--case)", "--case: lowercase",
                       written_in, "capitals"),
    "letter-spacing": ("th, td", "letter-spacing", "2px", "wide", "calc(1px + 2px)", "", styled("letter-spacing"),
                       "2px"),
    "line-height": ("th, td", "line-height", "20px", "-4px", "calc(10px + 20px)", "", styled("line-height"), "20px"),
    "text-align": ("th, td", "text-align", "right", "sideways", "var(--align)", "--align: center",
                   styled("text-align"), "right"),
    "vertical-align": ("th, td", "vertical-align", "top", "upward", "var(--valign)", "--valign: bottom",
                       styled("vertical-align"), "top"),
    "text-decoration": ("th, td", "text-decoration", "underline", "wavyish", "var(--line)", "--line: line-through",
                        styled("text-decoration"), "underline"),
    "padding": ("th, td", "padding", "4px", "-4px", "calc(1px + 7px)", "", styled("padding-top", "padding-left"),
                "4px"),
    "border": ("th, td", "border", "1px dashed #123456", "1px wobbly #123456", "calc(1px + 2px) solid #c00000", "",
               styled(*(f"border-{side}" for side in SIDES)), "1px dashed #123456"),
    "width": ("table", "width", "100%", "wide", "calc(50% + 10px)", "", attribute("width"), "100%"),
    "margin": ("table", "margin", "0 auto", "0 wobbly", "0 calc(1px + 1px)", "", attribute("align"), "center"),
    "border-collapse": ("table", "border-collapse", "collapse", "merge", "var(--borders)", "--borders: separate",
                        attribute("cellspacing"), "0"),
    "border-spacing": ("table", "border-spacing", "4px", "4px 6px 8px", "calc(3px + 3px)", "",
                       attribute("cellspacing"), "4"),
}
RULES = ["{where} {{ {prop}: {earlier}; {prop}: {later} }}",
         "{where} {{ {prop}: {earlier} }} {where} {{ {prop}: {later} }}"]
RULE_IDS = ["one_rule", "two_rules"]
# The reference's table: its cells have 6 px of padding by its cellpadding, below every rule, so that the import always
# has a look to take.
PADDED_TABLE = table_with('cellpadding="6"')


def said_twice(tmp_path, name: str, rules: str, later: str):
    """A reference whose cells or table say LATER[name]'s earlier value, then `later`, as `rules` write them."""
    where, prop, earlier, _, _, custom, _, _ = LATER[name]
    css = f"table {{ {custom} }} " if custom else ""
    css += rules.format(where=where, prop=prop, earlier=earlier, later=later)
    return reference(tmp_path, "later.html", page(css, PADDED_TABLE))


def has_the_earlier(env, win, tab, name: str):
    """The table a run of the saved flow writes has LATER[name]'s earlier value, in each cell of its header row and
    body (or on the table)."""
    *_, read, shown = LATER[name]
    look = run_look(env, win, tab)
    has = read(look, cells(look, "header") + cells(look, "body"))
    assert has == {shown}, f"{name}: the table has {has}, not {shown!r}"


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
@pytest.mark.parametrize("name", LATER)
def test_a_later_value_a_browser_ignores_leaves_the_earlier_one(env, win, monkeypatch, tmp_path, name, rules):
    """A reference says a look of its cells or of its table (color: #123456), then for the same cells or table, in the
    same rule or in a later one, a value a browser ignores (color: #12345, padding: -4px, a word that is no value): a
    browser keeps the first. The table a run writes has the first, and Not taken names the second, with why."""
    tab = open_flow(win, tmp_path)
    ignored = LATER[name][3]

    said = import_ended(win, monkeypatch, said_twice(tmp_path, name, rules, ignored))

    has_the_earlier(env, win, tab, name)
    assert [why for _, why in naming(said, ignored) if len(why.split()) >= 2], said


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
@pytest.mark.parametrize("name", LATER)
def test_a_later_value_the_import_cannot_read_keeps_the_earlier_one_and_says_so(env, win, monkeypatch, tmp_path, name,
                                                                                 rules):
    """A reference says a look of its cells or of its table (color: #123456), then for the same cells or table, in the
    same rule or in a later one, a value a browser draws that the import cannot read (calc(), color-mix(), var()). The
    table a run writes has the first, and Not taken names the second, says it could not be read and that the first was
    kept; never that a browser ignores it."""
    tab = open_flow(win, tmp_path)
    drawn = LATER[name][4]

    said = import_ended(win, monkeypatch, said_twice(tmp_path, name, rules, drawn))

    has_the_earlier(env, win, tab, name)
    lines = naming(said, drawn)
    assert lines and all(CANNOT_READ.search(why) and KEPT.search(why) and not IGNORED.search(why)
                         for _, why in lines), lines or said


@pytest.mark.invariant("TS-12")
def test_a_space_a_browser_ignores_in_a_row_past_the_10th_is_listed_and_the_look_taken(env, win, monkeypatch, tmp_path):
    """A table of 12 body rows: the import reads the look of the first 10 and, of the rows past them, only their
    elements' own look. A small table in a cell of the 12th row says border-spacing: 4px, then 4px 6px 8px, which a
    browser ignores. The import takes the look of the table, and Not taken names both: the second as one a browser
    ignores."""
    rows = "".join(f"<tr><td>Team {n}</td><td>{n}</td></tr>\n" for n in range(FIRST_ROWS + 1))
    rows += (f"<tr><td>Team {FIRST_ROWS + 1}</td><td><table style=\"border-spacing: 4px; border-spacing: 4px 6px 8px\">"
             "<tr><td>Badge</td></tr></table></td></tr>\n")
    tab = open_flow(win, tmp_path)

    said = import_ended(win, monkeypatch, reference(tmp_path, "long.html", page("th, td { padding: 4px }",
                                                                                data_table(rows=rows))))
    assert win.save(tab), "the flow was not saved"

    spacing = [(what, why) for what, why in not_taken(said) if what.startswith("border-spacing")]
    assert [what for what, why in spacing if what.startswith("border-spacing 4px 6px 8px") and IGNORED.search(why)], \
        spacing
    assert [what for what, _ in spacing if re.match(r"border-spacing 4px(?! 6px)", what)], spacing


# --- a value a browser draws that the import cannot read, alone or after a colour it reads; one a browser ignores -----

# Read in Chromium 140 (Qt WebEngine), in a window 1000 by 800 px, each value below for the cells (or the table) alone,
# and after an earlier value of the same property in one rule or two: canvastext is drawn rgb(0, 0, 0), buttonface
# rgb(239, 239, 239), highlight rgba(128, 188, 254, 0.6); var(--x, …), with --x set nowhere, draws what follows the
# comma; calc(600) a weight of 600; 1vw 10 px, 0.2vw 2 px, 2vh 16 px; a cell's padding of 2% 1.6 px; each over the
# earlier value. Each later value of EVERY a browser ignores, and keeps the earlier.
SYSTEM = ("canvastext", "buttonface", "highlight")  # (system colours: each reader's system says which colour)
CELLS = "th, td"
BORDER_DRAWN = "border-width: 1px; border-style: solid"
# {property: (where, what the same cells say before it so that it draws, values a browser draws as a look a table here
# can have that the import cannot read)}: every property the import reads, of the cells or of the table.
LONE = {
    **{prop: (CELLS, "", (*SYSTEM, "var(--x, #c00000)")) for prop in ("color", "background-color", "background")},
    "border-color": (CELLS, BORDER_DRAWN, (*SYSTEM, "var(--x, #c00000)")),
    "border": (CELLS, "", tuple(f"1px solid {colour}" for colour in (*SYSTEM, "var(--x, #c00000)"))),
    "padding": (CELLS, "", ("calc(2px + 2px)", "var(--x, 4px)", "1vw", "2%")),
    "font-size": (CELLS, "", ("calc(10px + 2px)", "var(--x, 12px)", "1vw")),
    "letter-spacing": (CELLS, "", ("calc(1px + 1px)", "var(--x, 2px)", "0.2vw")),
    "line-height": (CELLS, "", ("calc(10px + 10px)", "var(--x, 20px)", "2vh")),
    "border-width": (CELLS, "border-style: solid; border-color: #000000", ("calc(1px + 1px)", "var(--x, 2px)",
                                                                           "0.2vw")),
    "font": (CELLS, "", ("calc(10px + 2px) Arial", "var(--x, 12px Arial)", "1vw Arial")),
    "font-family": (CELLS, "", ("var(--x, Verdana)",)),
    "font-weight": (CELLS, "", ("var(--x, bold)", "calc(600)")),
    "font-style": (CELLS, "", ("var(--x, italic)",)),
    "text-transform": (CELLS, "", ("var(--x, uppercase)",)),
    "text-align": (CELLS, "", ("var(--x, center)",)),
    "vertical-align": (CELLS, "", ("var(--x, bottom)",)),
    "text-decoration": (CELLS, "", ("var(--x, underline)",)),
    "border-style": (CELLS, "border-width: 1px; border-color: #000000", ("var(--x, dashed)",)),
    "width": ("table", "", ("var(--x, 100%)", "calc(100%)")),
    "margin": ("table", "", ("var(--x, 0 auto)",)),
    "border-collapse": ("table", "", ("var(--x, collapse)",)),
    "border-spacing": ("table", "", ("var(--x, 4px)",)),  # (calc() and 1vw: the test of the space above)
}
LONE_CASES = [(prop, value) for prop, (_, _, values) in LONE.items() for value in values]
LONE_IDS = ["-".join((prop, *re.findall(r"[\w%.]+", value))) for prop, value in LONE_CASES]
BORDERS = styled(*(f"border-{side}" for side in SIDES))
# {name: (where, property, what the same cells say before it, its earlier value, a later value a browser ignores, how
# the table a run writes is read, what it shows of the earlier value)}: LATER's, and the properties the import reads
# that LATER leaves out.
EVERY = {
    **{name: (where, prop, "", earlier, ignored, read, shown)
       for name, (where, prop, earlier, ignored, _, _, read, shown) in LATER.items()},
    "background": (CELLS, "background", "", "#123456", "#12345", styled("background-color"), "#123456"),
    "border-width": (CELLS, "border-width", "border-style: dashed; border-color: #123456", "3px", "wide", BORDERS,
                     "3px dashed #123456"),
    "border-style": (CELLS, "border-style", "border-width: 1px; border-color: #123456", "dashed", "wobbly", BORDERS,
                     "1px dashed #123456"),
    "border-color": (CELLS, "border-color", "border-width: 1px; border-style: dashed", "#123456", "#12345", BORDERS,
                     "1px dashed #123456"),
    "font": (CELLS, "font", "", "15px Verdana", "12px", styled("font-size"), "15px"),
}
# {name in EVERY: a later value of a system colour}: every property the import reads that takes a colour.
SYSTEM_LATER = {"color": "{}", "background-color": "{}", "background": "{}", "border-color": "{}",
                "border": "1px dashed {}"}
# EVERY's, and an earlier weight and style of normal (as EVERY's: a later value a browser ignores, how the table a run
# writes is read, what it shows of the earlier value).
LOOKS = {**EVERY,
         "font-weight normal": (CELLS, "font-weight", "", "normal", "heavy", styled("font-weight"), "normal"),
         "font-style normal": (CELLS, "font-style", "", "normal", "slanted", styled("font-style"), "normal")}


def said_after(tmp_path, name: str, rules: str, later: str):
    """A reference whose cells or table say what LOOKS[name] says before, its earlier value, then `later`, as `rules`
    write them."""
    where, prop, before, earlier, *_ = LOOKS[name]
    css = f"{where} {{ {before} }} " if before else ""
    css += rules.format(where=where, prop=prop, earlier=earlier, later=later)
    return reference(tmp_path, "later.html", page(css, PADDED_TABLE))


def keeps_the_earlier(env, win, tab, name: str):
    """The table a run of the saved flow writes has LOOKS[name]'s earlier value, in each cell of its header row and
    body (or on the table)."""
    *_, read, shown = LOOKS[name]
    look = run_look(env, win, tab)
    has = read(look, cells(look, "header") + cells(look, "body"))
    assert has == {shown}, f"{name}: the table has {has}, not {shown!r}"


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("prop, value", LONE_CASES, ids=LONE_IDS)
def test_a_value_a_browser_draws_that_the_import_cannot_read_is_said_so_never_ignored(env, win, monkeypatch, tmp_path,
                                                                                      prop, value):
    """A reference's cells (or its table) say, of one property, only a value a browser draws as a look a table here can
    have but that the import cannot read: a system colour (canvastext, buttonface, highlight), var() with a fallback,
    calc(), 1vw, a padding of 2%. The import takes the rest of its look; Not taken names that value, says Taskloom
    cannot read it and shows how to write it (as border-color: #000000); never that a browser ignores it."""
    where, before, _ = LONE[prop]
    other = "font-style: italic" if prop == "text-align" else "text-align: right"  # (a look the import takes beside it)
    css = f"{CELLS} {{ {other} }} " + (f"{where} {{ {before} }} " if before else "") + f"{where} {{ {prop}: {value} }}"
    tab = open_flow(win, tmp_path)

    said = import_ended(win, monkeypatch, reference(tmp_path, "drawn.html", page(css, table_with())))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said, value)
    example = re.compile(rf"\b{re.escape(prop)}: \S")  # (how to write it: as {prop}: <a value>)
    assert lines and all(CANNOT_READ.search(why) and example.search(why) and not IGNORED.search(why)
                         for _, why in lines), lines or said


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
@pytest.mark.parametrize("name", EVERY)
def test_a_later_value_a_browser_ignores_is_said_to_be_ignored_never_unread(env, win, monkeypatch, tmp_path, name,
                                                                            rules):
    """A reference says a look of its cells or of its table (color: #123456, border-width: 3px, font: 15px Verdana),
    then for the same cells or table, in the same rule or in a later one, a value a browser ignores (#12345, wide, a
    font with no family): a browser keeps the first. The table a run writes has the first, and Not taken names the
    second and says a browser ignores it; never that Taskloom cannot read it."""
    tab = open_flow(win, tmp_path)
    ignored = EVERY[name][4]

    said = import_ended(win, monkeypatch, said_after(tmp_path, name, rules, ignored))

    keeps_the_earlier(env, win, tab, name)
    lines = naming(said, ignored)
    assert lines and all(IGNORED.search(why) and not CANNOT_READ.search(why) for _, why in lines), lines or said


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
@pytest.mark.parametrize("colour", SYSTEM)
@pytest.mark.parametrize("name", SYSTEM_LATER)
def test_a_system_colour_after_one_the_import_reads_keeps_that_one_and_says_why(env, win, monkeypatch, tmp_path, name,
                                                                                colour, rules):
    """A reference says a colour of its cells (color: #123456, border: 1px dashed #123456), then for the same cells, in
    the same rule or in a later one, a system colour (canvastext, buttonface, highlight), which a browser draws in the
    colour the reader's system gives it. The table a run writes has the first, and Not taken names the second, says
    Taskloom cannot read it and that the first was kept; never that a browser ignores it."""
    tab = open_flow(win, tmp_path)
    later = SYSTEM_LATER[name].format(colour)

    said = import_ended(win, monkeypatch, said_after(tmp_path, name, rules, later))

    keeps_the_earlier(env, win, tab, name)
    lines = naming(said, later)
    assert lines and all(CANNOT_READ.search(why) and KEPT.search(why) and not IGNORED.search(why)
                         for _, why in lines), lines or said


# --- a later value a browser ignores that the import would take ------------------------------------------------------

# Read in Chromium 140 (Qt WebEngine) as above, in a page with a doctype and in one with none (drawn as old browsers
# did, as email often is): each value of TAKEN after the earlier value of LOOKS, in one rule or two, leaves the earlier
# in both: a % where none is meant (letter-spacing, border-width, border-spacing); a border's width with no unit; rgb()
# or hsl() written as no browser reads it (% beside numbers, commas beside spaces, an alpha with no /, a comma at the
# end, hsl() with no %); a weight not from 1 to 1000; an oblique angle past 90deg, or an angle after italic; two cases,
# colours, widths, styles, sizes or lines; middle and -moz-center for text-align, center for vertical-align; a font list
# ending in a comma, or with inherit, default or serif in it. (A number with no unit where a length is meant, as
# padding: 8, a page with no doctype draws in px: not here.)
TAKEN = {
    "color": ("rgb(10%, 20, 30)", "rgb(1, 2 3)", "rgb(1, 2, 3 / 1)", "rgb(1 2 3 4)", "rgb(1,2,3,)", "hsl(120, 50, 50)"),
    "background-color": ("rgb(1, 2 3)", "hsl(120, 50, 50)"),
    "background": ("rgb(1, 2 3)", "hsl(120, 50, 50)", "#654321 #fedcba", "red blue"),
    "border-color": ("rgb(1, 2 3)", "hsl(120, 50, 50)"),
    "border": ("1px 2px solid", "solid dashed", "red blue", "2 solid #c00000", "1px solid rgb(1, 2 3)",
               "1px solid hsl(120, 50, 50)"),
    "border-width": ("10%",),
    "letter-spacing": ("10%",),
    "font-weight": ("0", "-100"),
    "font-weight normal": ("1001",),
    "font-style": ("normal italic", "10deg"),
    "font-style normal": ("oblique 100deg", "oblique -91deg", "italic 10deg", "italic italic"),
    "text-transform": ("lowercase uppercase", "none uppercase", "capitalize none"),
    "text-align": ("middle", "-moz-center"),
    "vertical-align": ("center",),
    "text-decoration": ("line-through line-through", "none underline", "solid dashed underline", "red blue underline",
                        "1px 2px underline", "line-through 2"),
    "font": ("bold bold bold bold 12px Arial", "12px Arial,", "12px 13px Arial"),
    "font-family": ("serif Arial", "Arial, inherit", "Arial, serif Verdana", "default"),
    "border-spacing": ("10%",),
}
TAKEN_CASES = [(name, value) for name, values in TAKEN.items() for value in values]
TAKEN_IDS = ["-".join((name.replace(" ", "_"), *re.findall(r"[\w%.,-]+", value))) for name, value in TAKEN_CASES]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
@pytest.mark.parametrize("name, ignored", TAKEN_CASES, ids=TAKEN_IDS)
def test_a_later_value_a_browser_ignores_that_reads_like_a_look_is_not_taken_over_the_earlier_one(
        env, win, monkeypatch, tmp_path, name, ignored, rules):
    """A reference says a look of its cells or of its table (color: #123456, letter-spacing: 2px, font-weight: normal),
    then for the same cells or table, in the same rule or in a later one, a value a browser ignores that reads like one
    a table here can have (letter-spacing: 10%, color: rgb(1, 2 3), font-weight: 1001, text-align: middle), with a
    doctype or none: a browser keeps the first. The table a run writes has the first, and Not taken names the
    second, says a browser ignores it and shows how to write it (as letter-spacing: 1px)."""
    prop = LOOKS[name][1]
    tab = open_flow(win, tmp_path)

    said = import_ended(win, monkeypatch, said_after(tmp_path, name, rules, ignored))

    keeps_the_earlier(env, win, tab, name)
    lines = naming(said, f"{prop} {ignored}")
    example = re.compile(rf"\b{re.escape(prop)}: \S")  # (how to write it: as {prop}: <a value>)
    assert lines and all(IGNORED.search(why) and example.search(why) for _, why in lines), lines or said


# --- one value said alone, for each property a reference may set on its table, rows or cells ------------------------

# {property: (what the same cells, rows or table say before it, so that it draws; {value the import reads: what Taken
# says of it}; values a browser draws that the import cannot read or a table here cannot have; values a browser ignores
# there)}. Read in Chromium 140 (Qt WebEngine) beside a right alignment of the cells, in a page with a doctype and in
# one with none (as email often is), a value counting as drawn when it changes what either draws: every value of the
# last list leaves both as they are, rgb() and hsl() written as no browser reads them, a font list ending in a comma, a
# weight past 1000, an oblique angle past 90deg, two cases or lines, a % where none is meant and a word that is no
# value as a browser reads none of them, margin, border-collapse and border-spacing on cells, vertical-align on a
# table, and a row's border, padding, margin, width, border-collapse and border-spacing as a browser draws none of
# them there; a number with no unit where a length is meant (font-size: 12, padding: 8, margin: 10) is drawn in px in a
# page with no doctype, so it is drawn.
S, W, K = "border-style: solid", "border-width: 1px", "border-color: #000000"
BOLD, ITALIC = r"(?<!not )\bbold\b", r"(?<!not )\bitalic\b"
TEXT_LOOKS = {
    "color": ("", {"#1f4e79": "color #1f4e79", "RGB(31, 78, 121)": "color #1f4e79",
                   "rgb(+31, 78, 121)": "color #1f4e79", "rgb(3.1e1, 78, 121)": "color #1f4e79"},
              ("highlight", "var(--x, #c00000)"), ("#12345", "rgb(1, 2 3)")),
    "font": ("", {"bold 12px Arial": r"size 12 px, font Arial, bold\b"}, ("1vw Arial", "caption"),
             ("12px", "12px Arial,")),
    "font-family": ("", {"Arial": "font Arial"}, ("var(--x, Verdana)",), ("Arial,", "serif Arial")),
    "font-size": ("", {"12px": "size 12 px", "12": "size 12 px"}, ("1vw", "calc(10px + 2px)"), ("-4px", "big")),
    "font-weight": ("", {"bold": BOLD, "+600": BOLD, "6e2": BOLD, "6E2": BOLD}, ("var(--x, bold)",), ("heavy", "1001")),
    "font-style": ("", {"italic": ITALIC}, ("var(--x, italic)",), ("slanted", "oblique 100deg")),
    "text-transform": ("", {"uppercase": "case upper"}, ("var(--x, uppercase)",), ("shout", "lowercase uppercase")),
    "letter-spacing": ("", {"2px": r"letter spacing 2(\.0)? px"}, ("0.2vw",), ("wide", "10%")),
    "line-height": ("", {"20px": "line height 20 px"}, ("2vh",), ("-4px", "tall")),
    "text-align": ("", {"right": "align right"}, ("justify",), ("sideways", "middle")),
    "white-space": ("", {}, ("nowrap",), ("sideways",)),
    "text-indent": ("", {}, ("10px",), ()),
}
FILL = {"#f2f2f2": "fill #f2f2f2"}
ALONE = {
    CELLS: {
        **TEXT_LOOKS,
        "letter-spacing": ("", {"2px": r"letter spacing 2(\.0)? px", "3": r"letter spacing 3(\.0)? px"}, ("0.2vw",),
                           ("wide", "10%")),
        "line-height": ("", {"20px": "line height 20 px"}, ("2vh", "20"), ("-4px", "tall")),
        "text-indent": ("", {}, ("10px",), ("wide",)),
        "font-variant": ("", {}, ("small-caps",), ()),
        "vertical-align": ("", {"top": "valign top"}, ("baseline", "5"), ("upward", "center")),
        "text-decoration": ("", {"underline": "line underline"}, ("overline",), ("wavyish", "none underline")),
        "background-color": ("", FILL, ("buttonface",), ("#12345", "hsl(120, 50, 50)")),
        "background": ("", FILL, ("buttonface", "url(x.png)"), ("#12345", "red blue")),
        "border": ("", {"1px solid #000000": "border 1 px solid #000000", "2px solid": "border 2 px solid #000000"},
                   ("1px solid canvastext",), ("1px wobbly #000000", "2 solid #c00000")),
        "border-top": ("", {"1px solid #000000": "border top 1 px solid #000000"}, ("calc(1px + 1px) solid #000000",),
                       ("1px wobbly #000000",)),
        "border-width": (f"{S}; {K}", {"2px": "border 2 px solid #000000", "2": "border 2 px solid #000000"},
                         ("calc(1px + 1px)",), ("wide", "10%")),
        "border-style": (f"{W}; {K}", {"dashed": "border 1 px dashed #000000"}, ("var(--x, dashed)",), ("wobbly",)),
        "border-color": (f"{W}; {S}", {"#123456": "border 1 px solid #123456"}, ("buttonface",), ("#12345",)),
        "padding": ("", {"4px": "padding top 4 px.*padding left 4 px", "8": "padding top 8 px.*padding left 8 px"},
                    ("2%", "calc(2px + 2px)"), ("-4px", "wide")),
        "padding-left": ("", {"4px": "padding left 4 px", "4": "padding left 4 px"}, ("1vw",), ("-4px",)),
        "margin": ("", {}, (), ("10px", "0 auto", "0 wobbly")),
        "margin-left": ("", {}, (), ("10px", "wobbly")),
        "width": ("", {}, ("120px", "calc(100px + 20px)", "120"), ("wide", "-10px")),
        "height": ("", {}, ("40px", "40"), ("tall",)),
        "border-collapse": ("", {}, (), ("collapse", "merge")),
        "border-spacing": ("", {}, (), ("4px", "4px 6px 8px")),
    },
    "table": {
        **TEXT_LOOKS,
        "vertical-align": ("", {}, (), ("top", "upward")),
        "background-color": ("", FILL, ("buttonface",), ("#12345",)),
        "background": ("", FILL, ("buttonface", "url(x.png)"), ("#12345",)),
        "border": ("", {}, ("1px solid #000000",), ("1px wobbly #000000",)),
        "border-width": (f"{S}; {K}", {}, ("2px",), ("wide",)),
        "border-style": (f"{W}; {K}", {}, ("dashed",), ("wobbly",)),
        "border-color": (f"{W}; {S}", {}, ("#123456",), ("#12345",)),
        "padding": ("", {}, ("4px",), ("-4px",)),
        "margin": ("", {"0 auto": "position center", "+0 auto": "position center", "0e0 auto": "position center",
                        "0PX auto": "position center"}, ("10px", "5%", "var(--x, 0 auto)", "10"),
                   ("0 wobbly", "0 center")),
        "margin-left": ("", {}, ("10px", "auto"), ("wobbly", "center", "left")),
        "width": ("", {"100%": "width full"}, ("600px", "calc(100%)", "600"), ("wide", "-10px")),
        "height": ("", {}, ("200px",), ("tall",)),
        "border-collapse": ("", {"collapse": r"^(?!.*space between cells [1-9])",
                                 "separate": "space between cells 2 px"}, ("var(--x, collapse)",), ("merge",)),
        "border-spacing": ("", {"4px": "space between cells 4 px", "6": "space between cells 6 px",
                                "revert-layer": "space between cells 2 px"},
                           ("calc(2px + 2px)",), ("-4px", "4px 6px 8px")),
    },
    "tr": {
        **TEXT_LOOKS,
        "vertical-align": ("", {"top": "valign top"}, ("baseline",), ("upward", "center")),
        "background-color": ("", FILL, ("buttonface",), ("#12345",)),
        "background": ("", FILL, ("buttonface",), ("#12345",)),
        "border": ("", {}, (), ("1px solid #000000", "1px wobbly #000000")),
        "padding": ("", {}, (), ("4px", "-4px")),
        "margin": ("", {}, (), ("10px", "0 wobbly")),
        "width": ("", {}, (), ("600px", "wide")),
        "height": ("", {}, ("40px",), ("tall",)),
        "border-collapse": ("", {}, (), ("collapse",)),
        "border-spacing": ("", {}, (), ("4px",)),
    },
}
# A property a browser draws nothing with on these cells, table or rows, whatever its value.
NOWHERE = {CELLS: {"margin", "margin-left", "border-collapse", "border-spacing"}, "table": {"vertical-align"},
           "tr": {"border", "padding", "margin", "width", "border-collapse", "border-spacing"}}
LENGTH = re.compile(r"(?<![\w.#-])(\d+)(px|%)")  # (a length in px or %)


def forms(value: str) -> list[str]:
    """`value` with its first length in px or % written in the other ways CSS reads the same length: with a leading +,
    with an exponent, with its unit in capitals (4px: +4px, 4e0px, 4PX). None for a value of a function (calc())."""
    found = None if "(" in value else LENGTH.search(value)
    if not found:
        return []
    number, unit = found.groups()
    ways = [f"+{number}{unit}", f"{number}e0{unit}", *([f"{number}PX"] if unit == "px" else [])]
    return [value[:found.start()] + way + value[found.end():] for way in ways]


DRAWN_ALONE = [(where, prop, value, shown) for where, props in ALONE.items()
               for prop, (_, read, drawn, _) in props.items()
               for value, shown in [*read.items(), *((value, None) for value in drawn)]]
# Each value of a length in px or % written the other ways too: each was read in Chromium 140 (Qt WebEngine) as drawn
# exactly as that value, with a doctype and with none (and so were rgb(+31, 78, 121), rgb(3.1e1, 78, 121) and
# RGB(31, 78, 121) as #1f4e79, a weight of +600, 6e2 or 6E2 as 600, a margin of +0 auto, 0e0 auto or 0PX auto as 0 auto;
# border-spacing: revert-layer gives the 2px of a table that says nothing), so it is taken or listed as that value is.
DRAWN_ALONE += [(where, prop, way, shown) for where, prop, value, shown in DRAWN_ALONE for way in forms(value)]
IGNORED_ALONE = [(where, prop, value) for where, props in ALONE.items() for prop, (*_, ignored) in props.items()
                 for value in ignored]
EXAMPLE = re.compile(r"\bas [a-z-]+: \S")  # (how to write it: as <property>: <a value>)


def alone_id(where: str, prop: str, value: str, *_) -> str:
    words = re.findall(r"[\w%.,#-]+", re.sub(r"\+(?=\d)", "plus", value))  # (+4px: plus4px, apart from 4px)
    return "-".join(({CELLS: "cells", "table": "table", "tr": "rows"}[where], prop, *words))


def alone(tmp_path, name: str, where: str, prop: str, value: str | None):
    """A reference whose cells are right-aligned (in italics when `prop` is text-align), whose `where` say what
    ALONE[where][prop] says before, then (unless `value` is None) `prop`: `value`."""
    other = "font-style: italic" if prop == "text-align" else "text-align: right"  # (a look the import takes beside it)
    before = ALONE[where][prop][0]
    css = f"{CELLS} {{ {other} }} " + (f"{where} {{ {before} }} " if before else "")
    css += f"{where} {{ {prop}: {value} }}" if value is not None else ""
    return reference(tmp_path, name, page(css, table_with()))


def taken_shown(win) -> str:
    """The Taken line Properties shows now (of the last import)."""
    found = re.findall(r"Taken: .*", said(win))
    assert len(found) == 1, found
    return found[0]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, prop, value, taken", DRAWN_ALONE, ids=[alone_id(*case) for case in DRAWN_ALONE])
def test_a_value_a_browser_draws_said_alone_is_taken_or_listed_with_why(env, win, monkeypatch, tmp_path, where, prop,
                                                                        value, taken):
    """A reference's cells, rows or table say, of one property, one value a browser draws, beside a look the import
    takes. A value the import reads (color: #1f4e79, padding: 8, margin: 0 auto) is under Taken, as Taken shows it, and
    no line of Not taken names it. Any other (a system colour, var(), calc(), 1vw, a margin of 10px, height: 40px,
    white-space: nowrap) has exactly one line of Not taken, saying why in words: that Taskloom cannot read it, with how
    to write it (as color: #1f4e79), or why a table here does not keep it; never that a browser ignores it."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, alone(tmp_path, "alone.html", where, prop, value))
    shown = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    if taken:
        assert not lines and re.search(taken, shown), lines or shown
    else:
        assert len(lines) == 1 and len(lines[0][1].split()) >= 2 and not IGNORED.search(lines[0][1]), lines or said_now
        assert not CANNOT_READ.search(lines[0][1]) or EXAMPLE.search(lines[0][1]), lines


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, prop, value", IGNORED_ALONE, ids=[alone_id(*case) for case in IGNORED_ALONE])
def test_a_value_a_browser_ignores_said_alone_is_listed_as_ignored_and_never_taken(env, win, monkeypatch, tmp_path,
                                                                                    where, prop, value):
    """A reference's cells, rows or table say, of one property, one value a browser ignores there, with a doctype or
    none (color: #12345, font-weight: 1001, padding: -4px, margin on a cell, a row's border), beside a look the import
    takes. Not taken has exactly one line naming it, saying a browser ignores it (never that Taskloom cannot read it),
    and how to write it (as color: #1f4e79) when it is a property a table here takes from there; Taken is word for
    word what it is when the reference says all the rest but not that value."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, alone(tmp_path, "ignored.html", where, prop, value))
    taken = taken_shown(win)
    import_ended(win, monkeypatch, alone(tmp_path, "without.html", where, prop, None))
    without = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    assert len(lines) == 1 and IGNORED.search(lines[0][1]) and not CANNOT_READ.search(lines[0][1]), lines or said_now
    if ALONE[where][prop][1] and prop not in NOWHERE[where]:  # (a property a table here takes from there)
        assert EXAMPLE.search(lines[0][1]), lines
    assert taken == without, f"with {prop}: {value}, then without it:\n{taken}\n{without}"


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("rules", RULES, ids=RULE_IDS)
def test_a_space_between_cells_of_revert_layer_after_4px_is_the_2_px_a_browser_draws(env, win, monkeypatch, tmp_path,
                                                                                        rules):
    """A table says border-spacing: 4px, then revert-layer, in the same rule or a later one: a browser draws the 2 px
    of a table that says nothing (read in Chromium 140, with a doctype or none), not the 4 px. The table a run writes
    has 2 px between cells, Taken says so, and no line says a browser ignores revert-layer."""
    tab = open_flow(win, tmp_path)
    css = rules.format(where="table", prop="border-spacing", earlier="4px", later="revert-layer")

    said = import_ended(win, monkeypatch, reference(tmp_path, "spacing.html", page(css + " th, td { padding: 4px }")))
    in_the_html(env, win, tab, 2)

    assert re.search(r"(?i)\bspace between cells 2 px", taken_line(said)), said
    assert not [why for _, why in naming(said, "revert-layer") if IGNORED.search(why)], said


# --- one value said alone on a part of the table: its caption, columns, header, body or footer ------------------------

# A table with every part: a caption, two columns in a colgroup, a header, a body and a footer.
PARTS_TABLE = ("<table><caption>This week's runs</caption><colgroup><col><col></colgroup>"
               "<thead><tr><th>Team</th><th>Runs</th></tr></thead>\n"
               f'<tbody>\n{ROWS}</tbody>\n<tfoot><tr><td>Total</td><td class="amount">4,512</td></tr></tfoot></table>')
PARTS = ("thead", "tbody", "tfoot", "col", "colgroup", "caption")
# One value of each property the sweep above says alone (said after what ALONE[CELLS] says before it, so that it draws).
PART_LOOKS = {"color": "#1f4e79", "font": "bold 12px Arial", "font-family": "Arial", "font-size": "12px",
              "font-weight": "bold", "font-style": "italic", "text-transform": "uppercase", "letter-spacing": "2px",
              "line-height": "20px", "text-align": "right", "white-space": "nowrap", "text-indent": "10px",
              "font-variant": "small-caps", "vertical-align": "top", "text-decoration": "underline",
              "background-color": "#f2f2f2", "background": "#f2f2f2", "border": "1px solid #000000",
              "border-top": "1px solid #000000", "border-width": "2px", "border-style": "dashed",
              "border-color": "#123456", "padding": "4px", "padding-left": "4px", "margin": "10px",
              "margin-left": "10px", "width": "120px", "height": "200px", "border-collapse": "collapse",
              "border-spacing": "4px"}
# What a browser draws of PART_LOOKS on each part, read in Chromium 140 (Qt WebEngine) beside cells aligned right (in
# italics for text-align), the same with a doctype and with none: a header, body or footer passes its text, fill and
# height to its cells (white-space and vertical-align change only what its cells are; a header's bold is the bold its
# cells have), and draws no border (with borders apart), padding, margin, width, border-collapse or border-spacing; a
# column draws its fill behind its cells and its width, nothing else; a caption draws all but vertical-align,
# border-collapse and border-spacing. With the table's borders collapsed, a border or a top border of any part is drawn.
ROW_GROUP = {"color", "font", "font-family", "font-size", "font-weight", "font-style", "text-transform",
             "letter-spacing", "line-height", "text-align", "white-space", "text-indent", "font-variant",
             "vertical-align", "text-decoration", "background-color", "background", "height"}
COLUMN_DRAWS = {"background-color", "background", "width"}
PART_DRAWS = {"thead": ROW_GROUP, "tbody": ROW_GROUP, "tfoot": ROW_GROUP, "col": COLUMN_DRAWS, "colgroup": COLUMN_DRAWS,
              "caption": set(PART_LOOKS) - {"vertical-align", "border-collapse", "border-spacing"}}
# The parts whose look a table here holds, as which of its parts: what a header or a body draws in its cells, as the
# same look of the header row or of the body; a fill behind every column, as a fill of every cell. A footer's look is
# one row's, a column's text or width is one column's, and a table here has no caption.
HELD_AS = {"thead": r"header row: [^·]*", "tbody": r"\bbody: [^·]*", "col": "", "colgroup": ""}
HELD = {"thead": ROW_GROUP - {"white-space", "text-indent", "font-variant", "height"},
        "tbody": ROW_GROUP - {"white-space", "text-indent", "font-variant", "height"},
        "col": {"background-color", "background"}, "colgroup": {"background-color", "background"}}


def held(where: str, prop: str, value: str) -> str | None:
    """What Taken says of `prop`: `value` on `where` when a table here holds what it draws, else None."""
    if prop not in HELD.get(where, ()):
        return None
    return HELD_AS[where] + f"(?:{ALONE[CELLS][prop][1][value]})"


PART_DRAWN = [(where, prop, PART_LOOKS[prop], held(where, prop, PART_LOOKS[prop]), False)
              for where in PARTS for prop in PART_LOOKS if prop in PART_DRAWS[where]]
# With the table's borders collapsed: a header's top border is its row's; any other part's border or top border is
# drawn round that part (a body's top border above its first row only), which a table here does not hold.
HEADER_TOP = r"header row: [^·]*border top 1 px solid #000000"
PART_DRAWN += [(where, prop, "1px solid #000000", HEADER_TOP if (where, prop) == ("thead", "border-top") else None,
                True) for where in PARTS for prop in ("border", "border-top")]
PART_IGNORED = [(where, prop, PART_LOOKS[prop]) for where in PARTS for prop in PART_LOOKS
                if prop not in PART_DRAWS[where]]


def part_id(where: str, prop: str, value: str, *more) -> str:
    collapsed = ["collapsed"] if more and more[-1] else []
    return "-".join((where, *collapsed, prop, *re.findall(r"[\w%.,#-]+", value)))


def in_a_part(tmp_path, name: str, where: str, prop: str, value: str | None, collapsed: bool = False):
    """A reference of PARTS_TABLE whose cells are right-aligned (in italics when `prop` is text-align), whose table's
    borders are collapsed if `collapsed`, and whose `where` says what ALONE[CELLS][prop] says before, then (unless
    `value` is None) `prop`: `value`."""
    other = "font-style: italic" if prop == "text-align" else "text-align: right"
    before = ALONE[CELLS][prop][0]
    css = f"{CELLS} {{ {other} }} " + ("table { border-collapse: collapse } " if collapsed else "")
    css += (f"{where} {{ {before} }} " if before else "") + (f"{where} {{ {prop}: {value} }}" if value else "")
    return reference(tmp_path, name, page(css, PARTS_TABLE))


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, prop, value, taken, collapsed", PART_DRAWN,
                         ids=[part_id(*case) for case in PART_DRAWN])
def test_a_value_a_part_of_the_table_draws_is_taken_or_listed_with_why(env, win, monkeypatch, tmp_path, where, prop,
                                                                       value, taken, collapsed):
    """A reference's caption, columns, header, body or footer says one value a browser draws there (a header's
    color: #1f4e79, a column's background: #f2f2f2, a caption's padding: 4px, a footer's font-size: 12px, with the
    borders collapsed a header's border-top). What a table here holds is under Taken, as the reference draws it (the
    header row's color, a fill of every cell), and no line of Not taken names it. Any other has exactly one line of Not
    taken saying why in words (one row's look, one column's, a caption a table here does not have); never that a
    browser ignores it."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, in_a_part(tmp_path, "part.html", where, prop, value, collapsed))
    shown = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    if taken:
        assert not lines and re.search(taken, shown), lines or shown
    else:
        assert len(lines) == 1 and len(lines[0][1].split()) >= 2 and not IGNORED.search(lines[0][1]), lines or said_now
        assert not CANNOT_READ.search(lines[0][1]) or EXAMPLE.search(lines[0][1]), lines


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, prop, value", PART_IGNORED, ids=[part_id(*case) for case in PART_IGNORED])
def test_a_value_a_part_of_the_table_ignores_is_listed_as_ignored_and_never_taken(env, win, monkeypatch, tmp_path,
                                                                                   where, prop, value):
    """A reference's caption, columns, header, body or footer says one value a browser draws nothing with there, with
    a doctype or none (a header's padding: 4px, a body's border with borders apart, a column's color: #1f4e79, a
    caption's vertical-align: top, a footer's border-collapse: collapse). Not taken has exactly one line naming it,
    saying a browser ignores it (never that Taskloom cannot read it); Taken is word for word what it is when the
    reference says all the rest but not that value."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, in_a_part(tmp_path, "ignored.html", where, prop, value))
    taken = taken_shown(win)
    import_ended(win, monkeypatch, in_a_part(tmp_path, "without.html", where, prop, None))
    without = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    assert len(lines) == 1 and IGNORED.search(lines[0][1]) and not CANNOT_READ.search(lines[0][1]), lines or said_now
    assert taken == without, f"with {prop}: {value}, then without it:\n{taken}\n{without}"


# --- a look said around the table: on a div it is in, or on the page's body -------------------------------------------

# Each property the import reads that a table takes from around it, with PART_LOOKS's value. Read in Chromium 140 (Qt
# WebEngine), with the table in a div: with a doctype, a div's or the body's text reaches the table's cells (its
# underline is drawn under them); border-collapse and border-spacing do not, as a browser's own look of a table sets
# both. With no doctype (as email often is), a browser's own look of a table also sets its size, weight, style, line
# height and alignment, and its colour to the body's: of a font shorthand only the font reaches the cells, and of a
# colour only the body's.
AROUND = ("color", "font", "font-family", "font-size", "font-weight", "font-style", "text-transform", "letter-spacing",
          "line-height", "text-align", "text-decoration", "border-collapse", "border-spacing")
QUIRKS_SET = {"font-size", "font-weight", "font-style", "line-height", "text-align"}  # (with no doctype)
FONT_ONLY = r"^(?!.*size 12 px)(?!.*(?<!not )\bbold\b).*\bfont Arial\b"  # (a font shorthand, with no doctype)


def drawn_around(where: str, doctype: bool, prop: str) -> str | None:
    """What Taken says of PART_LOOKS[prop] on `where` when the table draws it, else None."""
    if prop in ("border-collapse", "border-spacing") or not doctype and (
            prop in QUIRKS_SET or prop == "color" and where == "div"):
        return None
    return FONT_ONLY if prop == "font" and not doctype else ALONE[CELLS][prop][1][PART_LOOKS[prop]]


AROUND_CASES = [(where, doctype, prop, PART_LOOKS[prop], drawn_around(where, doctype, prop))
                for where in ("div", "body") for doctype in (True, False) for prop in AROUND]


def around(tmp_path, name: str, where: str, doctype: bool, prop: str, value: str | None):
    """A reference, with a doctype or none, whose table is in a div and has its cells right-aligned (in italics when
    `prop` is text-align), and whose `where` says (unless `value` is None) `prop`: `value`."""
    other = "font-style: italic" if prop == "text-align" else "text-align: right"
    html = page(f"{CELLS} {{ {other} }} " + (f"{where} {{ {prop}: {value} }}" if value else ""),
                f"<div>{table_with()}</div>")
    return reference(tmp_path, name, html if doctype else html.replace("<!DOCTYPE html>\n", "", 1))


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, doctype, prop, value, taken", AROUND_CASES,
                         ids=["-".join((where, "doctype" if doctype else "no_doctype", prop, *value.split()))
                              for where, doctype, prop, value, _ in AROUND_CASES])
def test_a_look_said_around_the_table_is_taken_as_the_table_draws_it_or_listed_as_ignored(
        env, win, monkeypatch, tmp_path, where, doctype, prop, value, taken):
    """A reference's table is in a div, and the div or the page's body says one look (color: #1f4e79,
    border-collapse: collapse), in a page with a doctype or none. What a browser draws on the table's cells is under
    Taken as it draws it, and no line names it (of a font shorthand with no doctype, only the font, and at most one line
    that does not say Taskloom cannot read it). What it does not draw on them has exactly one line naming it, saying a
    browser ignores it, and Taken is word for word what it is when the reference does not say it."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, around(tmp_path, "around.html", where, doctype, prop, value))
    shown = taken_shown(win)
    import_ended(win, monkeypatch, around(tmp_path, "without.html", where, doctype, prop, None))
    without = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    whys = [why for _, why in lines]
    if taken:
        partly = prop == "font" and not doctype and len(lines) == 1 and not CANNOT_READ.search(whys[0])
        assert re.search(taken, shown) and (not lines or partly), lines or shown
    else:
        assert len(lines) == 1 and IGNORED.search(whys[0]) and not CANNOT_READ.search(whys[0]), lines or said_now
        assert shown == without, f"with {prop}: {value}, then without it:\n{shown}\n{without}"


# As the HTML standard says (the "initial" insertion mode), a browser draws a page in quirks mode (as with no doctype)
# when text comes before its doctype, or the doctype is HTML 4.0 transitional's, or HTML 4.01 transitional's or
# frameset's with no system id; HTML 4.01 transitional's with its system id is not, nor <!DOCTYPE html> after a
# byte-order mark (an email's HTML part may begin with one: it is no text of the page). In quirks mode a div's
# font-size: 12px does not reach the table's cells (AROUND above).
DOCTYPES = [("text_before_it", "X\n<!DOCTYPE html>", True, False),
            ("html_4_0_transitional", '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.0 Transitional//EN">', True, False),
            ("html_4_01_transitional", '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN">', True, False),
            ("html_4_01_frameset", '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Frameset//EN">', True, False),
            ("html_4_01_transitional_with_its_system_id",
             '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">',
             False, False),
            ("html_after_a_byte_order_mark_in_an_email", "\ufeff<!DOCTYPE html>", False, True)]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("doctype, quirks, in_email", [case[1:] for case in DOCTYPES], ids=[c[0] for c in DOCTYPES])
def test_a_pages_doctype_says_whether_a_font_size_around_the_table_reaches_it(env, win, monkeypatch, tmp_path,
                                                                             doctype, quirks, in_email):
    """A reference (a page, or an email's HTML) has its table in a div saying font-size: 12px, and its doctype is one a
    browser draws in quirks mode (text before it, HTML 4.0 transitional, HTML 4.01 transitional or frameset with no
    system id), or not (HTML 4.01 transitional with its system id, <!DOCTYPE html> after a byte-order mark). In quirks
    mode Taken has no size 12 px, and exactly one line of Not taken names it, saying a browser ignores it; else Taken
    has the size 12 px, and no line names it."""
    tab = open_flow(win, tmp_path)
    html = page(f"{CELLS} {{ text-align: right }} div {{ font-size: 12px }}", f"<div>{table_with()}</div>")
    html = html.replace("<!DOCTYPE html>", doctype, 1)

    path = eml(tmp_path, "doctype.eml", html, text=None) if in_email else reference(tmp_path, "doctype.html", html)
    taken, shown = import_shown(win, monkeypatch, path)
    assert win.save(tab), "the flow was not saved"

    lines = naming(shown, "font-size 12px")
    if quirks:
        assert not re.search(r"\bsize 12 px\b", taken) and len(lines) == 1 and IGNORED.search(lines[0][1]), \
            lines or shown
    else:
        assert re.search(r"\bsize 12 px\b", taken) and not lines, lines or taken


# With no doctype, of font-size: 12px on a div the table is in a browser draws nothing on its cells, and of
# font: bold 12px Arial only the font (AROUND above).
IGNORED_AROUND = {"font-size": ("12px", IGNORED, "td { font-size: 12px }"),
                  "font": ("bold 12px Arial", re.compile(r"(?i)\bbrowsers? ignores? all but its font-family\b"),
                           "td { font: bold 12px Arial }")}


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("prop", IGNORED_AROUND)
def test_a_look_around_the_table_a_browser_ignores_says_how_to_write_it_on_the_cells(env, win, monkeypatch, tmp_path,
                                                                                     prop):
    """A reference with no doctype has its table in a div saying font-size: 12px, or font: bold 12px Arial, of which a
    browser draws nothing, or only the font, on the table's cells. Exactly one line of Not taken names it, saying what a
    browser ignores (it, or all but its font-family) and how to write it on the cells instead (as
    td { font-size: 12px })."""
    tab = open_flow(win, tmp_path)
    value, ignored, written = IGNORED_AROUND[prop]

    said_now = import_ended(win, monkeypatch, around(tmp_path, "around.html", "div", False, prop, value))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    assert len(lines) == 1 and ignored.search(lines[0][1]) and written in lines[0][1], lines or said_now


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_one_rule_of_a_font_for_the_div_around_the_table_and_its_caption_gives_the_font_and_one_line(
        env, win, monkeypatch, tmp_path):
    """A reference with no doctype has its table, which has a caption, in a div, and its one rule
    div, caption { font: bold 12px Arial } says the font of both. A browser draws only the font on the table's cells
    (around the table it ignores the size and the bold, and a table here has no caption): Taken has the font Arial,
    neither the size 12 px nor bold, and exactly one line of Not taken names the rule, saying why in words."""
    tab = open_flow(win, tmp_path)
    css = f"{CELLS} {{ text-align: right }} div, caption {{ font: bold 12px Arial }}"
    html = page(css, f"<div>{PARTS_TABLE}</div>").replace("<!DOCTYPE html>\n", "", 1)

    taken, shown = import_shown(win, monkeypatch, reference(tmp_path, "caption.html", html))
    assert win.save(tab), "the flow was not saved"

    lines = naming(shown, "font bold 12px Arial")
    assert re.search(FONT_ONLY, taken), taken
    assert len(lines) == 1 and len(lines[0][1].split()) >= 2, lines or shown


# --- a fill around the table: on a div it is in, on the page's body, or on the cell of a layout table it is in -------

# Read in Chromium 140 (Qt WebEngine), the same with a doctype and with none: background-color: #f2f2f2 (or background:
# #f2f2f2) on a div the table is in, on the page's body or on the cell of a layout table the table is in shows in each
# of the table's cells that has no fill of its own, in the 2 px between its cells (unless its borders collapse) and
# around the table; a cell's own fill hides it in that cell, and the table's own fill hides it in the whole table.
BEHIND = {"div": ("div", "<div>{}</div>"), "body": ("body", "<div>{}</div>"),
          "layout_td": ("td.frame", '<table><tr><td class="frame">{}</td></tr></table>')}
OWN_FILL = {"no_cell": "", "header": "th { background-color: #1f4e79 }",
            "every_cell": f"{CELLS} {{ background-color: #ffffff }}", "table": "table { background-color: #ffffff }"}
IN_CELLS = ("no_cell", "header")  # (the fill around shows in some cells)
BEHIND_CASES = [(where, doctype, prop, own, collapsed) for where in BEHIND for doctype in (True, False)
                for prop in ("background-color", "background") for own in OWN_FILL
                for collapsed in ((False,) if own == "table" else (False, True))]


def behind(tmp_path, name: str, where: str, doctype: bool, own: str, collapsed: bool, around: str = "",
           cells: str = ""):
    """A reference, with a doctype or none, whose table is in a div (or a layout table's cell), its cells right-aligned
    and saying `cells`, then filled as OWN_FILL[own] says, its borders collapsed or not, and whose `where` says
    `around` (a declaration; nothing when "")."""
    selector, holder = BEHIND[where]
    css = (f"{CELLS} {{ text-align: right; {cells} }} " + (f"{selector} {{ {around} }} " if around else "")
           + OWN_FILL[own] + (" table { border-collapse: collapse }" if collapsed else ""))
    html = page(css, holder.format(table_with()))
    return reference(tmp_path, name, html if doctype else html.replace("<!DOCTYPE html>\n", "", 1))


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, doctype, prop, own, collapsed", BEHIND_CASES,
                         ids=["-".join((where, "doctype" if doctype else "no_doctype", prop, f"own_fill_{own}",
                                        "collapsed" if collapsed else "separate"))
                              for where, doctype, prop, own, collapsed in BEHIND_CASES])
def test_a_fill_around_the_table_is_taken_where_its_cells_show_it_or_listed_with_why(
        env, win, monkeypatch, tmp_path, where, doctype, prop, own, collapsed):
    """A reference's table is in a div (or a layout table's cell), and the div, the page's body or that cell says
    background-color: #f2f2f2 (or background: #f2f2f2), in a page with a doctype or none; no cell of the table has a
    fill of its own, or the header's cells have one, or every cell, or the table has one; its borders collapse or not.
    Where cells show the fill, Taken is word for word that of the same reference whose cells say the fill they show
    (and at most one line names it), or Taken is that of the reference with no fill around and exactly one line names
    it, with why. Where it shows only between the cells, Taken is that with no fill around and exactly one line names
    it. Where it shows only around the table, it is never taken. No line naming it says a browser ignores it."""
    tab = open_flow(win, tmp_path)
    fill = f"{prop}: #f2f2f2"

    said_now = import_ended(win, monkeypatch, behind(tmp_path, "around.html", where, doctype, own, collapsed, fill))
    shown = taken_shown(win)
    import_ended(win, monkeypatch, behind(tmp_path, "without.html", where, doctype, own, collapsed))
    without = drawn = taken_shown(win)
    if own in IN_CELLS:
        import_ended(win, monkeypatch, behind(tmp_path, "cells.html", where, doctype, own, collapsed, cells=fill))
        drawn = taken_shown(win)
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} #f2f2f2")
    assert not any(IGNORED.search(why) for _, why in lines), lines
    if own in IN_CELLS and shown == drawn:
        assert len(lines) <= 1, lines
    else:
        assert shown == without, f"with {fill} around, then the cells saying it, then without it:\n{shown}\n{drawn}" \
                                 f"\n{without}"
        between = own == "every_cell" and not collapsed
        assert len(lines) == 1 if own in IN_CELLS or between else len(lines) <= 1, lines or said_now


def import_shown(win, monkeypatch, path) -> tuple[str, str]:
    """Once the import of the file at `path` took its look: the Taken line Properties shows, and all it says (a line it
    showed for an earlier import too)."""
    import_ended(win, monkeypatch, path)
    return taken_shown(win), said(win)


def taken_items(shown: str) -> set[tuple[str, str]]:
    """Each setting a Taken line says, with its part of the table: ("whole table", "fill #f2f2f2")."""
    parts = shown.removeprefix("Taken: ").rstrip(".").split(" · ")
    return {(scope, item) for scope, _, rest in (part.partition(": ") for part in parts) for item in rest.split(", ")}


# --- case 1: a look said on the columns by a rule, in a <style> block or a .css file, or on each <col> ---------------

# Read in Chromium 140 (Qt WebEngine), the same with a doctype and with none: a rule for col or colgroup saying one of
# PART_LOOKS draws the very table (each cell's box, fill and text) the same look said in a style attribute on each <col>
# (or on the <colgroup>) draws: a fill behind the column's cells, a width of each column, nothing of a colour.
COL_RULES = [(how, where, prop) for how in ("style", "link", "css") for where in ("col", "colgroup")
             for prop in PART_LOOKS if how != "link" or prop in COLUMN_DRAWS]  # (linked: the looks a column draws)


def column_look(prop: str) -> tuple[str, str]:
    """The rule of a look the import takes on the cells beside PART_LOOKS[prop], and the declarations that say
    PART_LOOKS[prop] (after what ALONE[CELLS][prop] says before it, so that it draws)."""
    other = "font-style: italic" if prop == "text-align" else "text-align: right"
    before = ALONE[CELLS][prop][0]
    return f"{CELLS} {{ {other} }}", (f"{before}; " if before else "") + f"{prop}: {PART_LOOKS[prop]}"


def said_by_rule(win, monkeypatch, tmp_path, how: str, css: str, name: str) -> tuple[str, str]:
    """What import_shown says of the stylesheet `css` styling PARTS_TABLE: in its page's <style> block (how: style),
    in name.css its page links beside it (link), or in name.css picked alone (css)."""
    if how == "css":
        return import_shown(win, monkeypatch, reference(tmp_path, f"{name}.css", css))
    if how == "link":
        reference(tmp_path, f"{name}.css", css)
    html = page(css, PARTS_TABLE) if how == "style" else page("", PARTS_TABLE, head=f'<link rel="stylesheet" '
                                                                                   f'href="{name}.css">')
    return import_shown(win, monkeypatch, reference(tmp_path, f"{name}.html", html))


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("how, where, prop", COL_RULES, ids=["-".join(case) for case in COL_RULES])
def test_a_rule_for_the_columns_is_taken_or_listed_as_the_same_look_said_on_each_col(env, win, monkeypatch, tmp_path,
                                                                                    how, where, prop):
    """Case 1: a rule for col or colgroup says one look (background: #f2f2f2, width: 120px, color: #1f4e79…) in a
    page's <style> block, in a .css file the page links beside it, or in a .css file picked alone. It is taken or listed
    exactly as the same look said in a style attribute on each <col> (or on the <colgroup>) of the same table is, never
    dropped: Taken is word for word the same (for a .css picked alone, whose table is made up, what Taken says over the
    same file not saying it is what it says over the page not saying it), and so are the whys of the lines of Not taken
    naming it."""
    tab = open_flow(win, tmp_path)
    cells_look, declarations = column_look(prop)
    tag = "<col>" if where == "col" else "<colgroup>"

    by_rule, said_rule = said_by_rule(win, monkeypatch, tmp_path, how, f"{cells_look} {where} {{ {declarations} }}",
                                      "look")
    inline_table = PARTS_TABLE.replace(tag, f'{tag[:-1]} style="{declarations}">')
    on_each, said_inline = import_shown(win, monkeypatch, reference(tmp_path, "inline.html", page(cells_look,
                                                                                                    inline_table)))
    if how == "css":
        plain = said_by_rule(win, monkeypatch, tmp_path, how, cells_look, "plain")[0]
        by_rule = taken_items(by_rule) - taken_items(plain)
        plain = import_shown(win, monkeypatch, reference(tmp_path, "plain.html", page(cells_look, PARTS_TABLE)))[0]
        on_each = taken_items(on_each) - taken_items(plain)
    assert win.save(tab), "the flow was not saved"

    whys = [sorted(why for _, why in naming(text, f"{prop} {PART_LOOKS[prop]}")) for text in (said_rule, said_inline)]
    assert by_rule == on_each, f"Taken by a rule, then on each {where}:\n{by_rule}\n{on_each}"
    assert whys[0] == whys[1], f"by a rule, then on each {where}:\n{whys[0]}\n{whys[1]}"


# --- case 2: a box said around the table: on a div it is in, on the page's body or on a layout table's cell ----------

# Read in Chromium 140 (Qt WebEngine), the same with a doctype and with none: padding: 10px, width: 600px,
# margin: 10px, height: 200px or border: 1px solid #000000 on a div the table is in, on the page's body or on the cell
# of a layout table it is in leaves the table's cells as they are (their size, fill and lines) and is drawn around the
# table (that div, body or cell is bigger or has a line, or the table is further in); a margin on a layout table's cell
# is drawn with nothing, as a browser ignores a cell's margin.
BOX = {"padding": "10px", "width": "600px", "margin": "10px", "height": "200px", "border": "1px solid #000000"}
BOX_CASES = [(where, doctype, prop) for where in BEHIND for doctype in (True, False) for prop in BOX]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, doctype, prop", BOX_CASES,
                         ids=["-".join((where, "doctype" if doctype else "no_doctype", prop))
                              for where, doctype, prop in BOX_CASES])
def test_a_box_said_around_the_table_is_listed_with_why_never_dropped(env, win, monkeypatch, tmp_path, where, doctype,
                                                                      prop):
    """Case 2: a div the table is in, the page's body or a layout table's cell it is in says padding: 10px,
    width: 600px, margin: 10px, height: 200px or border: 1px solid #000000, in a page with a doctype or none. A browser
    draws it around the table, never on its cells: exactly one line of Not taken names it, saying why in words, never
    that Taskloom cannot read it or that a browser ignores it. A layout table cell's margin, which a browser ignores,
    has exactly one line saying so. Taken is word for word that of the same reference not saying it."""
    tab = open_flow(win, tmp_path)
    look = f"{prop}: {BOX[prop]}"

    taken, shown = import_shown(win, monkeypatch, behind(tmp_path, "box.html", where, doctype, "no_cell", False, look))
    without = import_shown(win, monkeypatch, behind(tmp_path, "without.html", where, doctype, "no_cell", False))[0]
    assert win.save(tab), "the flow was not saved"

    lines = naming(shown, f"{prop} {BOX[prop]}")
    ignored = (where, prop) == ("layout_td", "margin")
    assert len(lines) == 1 and len(lines[0][1].split()) >= 2 and not CANNOT_READ.search(lines[0][1]), lines or shown
    assert bool(IGNORED.search(lines[0][1])) == ignored, lines
    assert taken == without, f"with {look}, then without it:\n{taken}\n{without}"


# As CSS draws them, on a div the table is in or on the table: a padding or margin of 0em (0 at any font size), a
# width of auto (a div's or a table's own), margin: auto (0 on a div as wide as what holds it; on a table 0 above and
# below, and centred), a border of style none or hidden, or a border width with no style (none) draws nothing around
# the table; padding: 1px and margin-top: 10px draw a space.
BOXES = [("div", "padding", "0em", False), ("div", "width", "auto", False), ("div", "border", "none", False),
         ("div", "border", "hidden", False), ("div", "border-width", "2px", False), ("div", "padding", "1px", True),
         ("div", "margin", "0em", False), ("div", "margin", "auto", False),
         ("table", "margin", "auto", False), ("table", "margin", "0em", False), ("table", "padding", "0em", False),
         ("table", "border-width", "2px", False), ("table", "margin-top", "10px", True),
         ("table", "padding", "1px", True)]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, prop, value, draws", BOXES, ids=["-".join(case[:3]) for case in BOXES])
def test_a_box_of_the_table_or_around_it_that_draws_nothing_has_no_line(env, win, monkeypatch, tmp_path, where, prop,
                                                                       value, draws):
    """A reference's table is in a div, and the div or the table says padding: 0em, width: auto, border: none,
    border: hidden, border-width: 2px with no style, margin: auto or margin: 0em (on either), which draw nothing around
    the table, or padding: 1px or margin-top: 10px, which do. What draws has exactly one line of Not taken naming it,
    saying why in words; what draws nothing has none."""
    tab = open_flow(win, tmp_path)

    said_now = import_ended(win, monkeypatch, around(tmp_path, "box.html", where, True, prop, value))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, f"{prop} {value}")
    if draws:
        assert len(lines) == 1 and len(lines[0][1].split()) >= 2, lines or said_now
    else:
        assert not lines, lines


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_a_tables_align_a_browser_ignores_is_listed_as_ignored_with_how_to_write_it(env, win, monkeypatch, tmp_path):
    """A reference's table says align="middle", which a browser ignores (a table is aligned left, center or right).
    Exactly one line of Not taken names it, saying a browser ignores it and how to write it, as align="center"."""
    tab = open_flow(win, tmp_path)
    html = page(f"{CELLS} {{ text-align: right }}", table_with('align="middle"'))

    said_now = import_ended(win, monkeypatch, reference(tmp_path, "align.html", html))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, "align middle")
    assert len(lines) == 1 and IGNORED.search(lines[0][1]) and 'align="center"' in lines[0][1], lines or said_now


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_one_rule_of_a_margin_for_a_layout_cell_and_the_table_in_it_gives_one_line(env, win, monkeypatch, tmp_path):
    """A reference's table is in a layout table's cell, and one rule says margin: 4px for both, a later one the
    table's left margin: a browser ignores a cell's margin and draws the table's around it. Exactly one line of Not
    taken names margin: 4px, saying a table here has no margin."""
    tab = open_flow(win, tmp_path)
    css = f"{CELLS} {{ text-align: right }} td.frame, table.data {{ margin: 4px }} table.data {{ margin-left: 0 }}"
    html = page(css, BEHIND["layout_td"][1].format(table_with('class="data"')))

    said_now = import_ended(win, monkeypatch, reference(tmp_path, "margin.html", html))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, "margin 4px")
    assert len(lines) == 1 and "has no margin" in lines[0][1], lines or said_now


# --- case 3: a column's fill or width where cells span columns or rows ------------------------------------------------

# Three columns (team, day, runs). Each design: its <colgroup>s, with {f} on each column said, a fill of its cells
# that hides the columns' fill in the header or in the body, its header's rows and its body's, with {f} on each cell
# the columns' fill shows in. Read in Chromium 140 (Qt WebEngine), the same with a doctype and with none: a cell that
# spans columns has the fill of the column it starts in, all across; a cell in a row beside one that spans rows is under
# the column it is drawn in, not the one its place in its row says; <col span="2"> and <colgroup span="2"> fill two
# columns. The fill on the columns and the same fill on those cells draw the same table. A width of 120 px on the same
# columns draws each of them 120 px wide (a cell spanning two the width of both). As the HTML standard's table model
# says, a cell spanning two columns and two rows covers both columns in both rows, and one spanning rows ends with its
# header, body or footer (rowspan="2" in a header of one row spans that row only); a cell's span="2" (an attribute of
# col and colgroup) spans nothing.
SPAN_HEAD = "<tr><th>Team</th><th>Day</th><th>Runs</th></tr>"
SPAN_BODY = "".join(f"<tr><td>{team}</td><td>{day}</td><td{{f}}>{runs}</td></tr>"
                    for team, day, runs in (("Ingest", "Mon", 12), ("Billing", "Tue", 7), ("Search", "Wed", 3)))
PLAIN_BODY = SPAN_BODY.replace("{f}", "")
HIDE_IN_BODY, HIDE_IN_HEADER = "td { background-color: #ffffff }", "th { background-color: #1f4e79 }"
SPANS = {
    "header_colspan": ("<colgroup><col{f}><col><col{f}></colgroup>", HIDE_IN_BODY,
                       '<tr><th colspan="2"{f}>Team and day</th><th{f}>Runs</th></tr>', PLAIN_BODY),
    "header_rowspan": ("<colgroup><col><col{f}><col{f}></colgroup>", HIDE_IN_BODY,
                       '<tr><th rowspan="2">Team</th><th colspan="2"{f}>This week</th></tr>'
                       "<tr><th{f}>Day</th><th{f}>Runs</th></tr>", PLAIN_BODY),
    "total_colspan": ("<colgroup><col><col><col{f}></colgroup>", HIDE_IN_HEADER, SPAN_HEAD,
                      SPAN_BODY + '<tr><td colspan="2">Total</td><td{f}>22</td></tr>'),
    "body_rowspan": ("<colgroup><col><col><col{f}></colgroup>", HIDE_IN_HEADER, SPAN_HEAD,
                     '<tr><td rowspan="2">Ingest</td><td>Mon</td><td{f}>12</td></tr>'
                     '<tr><td>Tue</td><td{f}>7</td></tr><tr><td rowspan="2">Billing</td><td>Wed</td><td{f}>3</td></tr>'
                     '<tr><td>Thu</td><td{f}>5</td></tr>'),
    "col_span": ('<colgroup><col span="2"{f}><col{f}></colgroup>', HIDE_IN_HEADER, SPAN_HEAD,
                 SPAN_BODY.replace("<td>", "<td{f}>") + '<tr><td colspan="2"{f}>Total</td><td{f}>22</td></tr>'),
    "colgroup_span": ('<colgroup span="2"{f}></colgroup><colgroup{f}></colgroup>', HIDE_IN_HEADER, SPAN_HEAD,
                      SPAN_BODY.replace("<td>", "<td{f}>") + '<tr><td colspan="2"{f}>Total</td><td{f}>22</td></tr>'),
    "header_colspan_rowspan": ("<colgroup><col><col><col{f}></colgroup>", HIDE_IN_BODY,
                               '<tr><th colspan="2" rowspan="2">Team and day</th><th{f}>Runs</th></tr>'
                               "<tr><th{f}>This week</th></tr>", PLAIN_BODY),
    "header_rowspan_past_the_header": ("<colgroup><col><col><col{f}></colgroup>", HIDE_IN_HEADER,
                                       '<tr><th rowspan="2">Team</th><th>Day</th><th>Runs</th></tr>', SPAN_BODY),
    "cell_says_span": ("<colgroup><col><col><col{f}></colgroup>", HIDE_IN_HEADER, SPAN_HEAD,
                       SPAN_BODY + '<tr><td span="2">Total</td><td>Week</td><td{f}>22</td></tr>'),
}
SPAN_CASES = [(design, doctype) for design in SPANS for doctype in (True, False)]
SPAN_IDS = ["-".join((design, "doctype" if doctype else "no_doctype")) for design, doctype in SPAN_CASES]


def spanned(tmp_path, name: str, design: str, doctype: bool, look: str, on_columns: bool):
    """A reference, with a doctype or none, of the table SPANS[design], with the style attribute `look` on each of its
    columns said (on_columns), else on each cell their fill shows in."""
    columns, hide, head, body = SPANS[design]
    on_them, on_cells = (look, "") if on_columns else ("", look)
    table = (f"<table>{columns.replace('{f}', on_them)}<thead>{head.replace('{f}', on_cells)}</thead>"
             f"<tbody>{body.replace('{f}', on_cells)}</tbody></table>")
    html = page(f"{CELLS} {{ text-align: right }} {hide}", table)
    return reference(tmp_path, name, html if doctype else html.replace("<!DOCTYPE html>\n", "", 1))


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("design, doctype", SPAN_CASES, ids=SPAN_IDS)
def test_a_columns_fill_goes_to_the_cells_a_browser_draws_it_in_where_cells_span(env, win, monkeypatch, tmp_path,
                                                                                 design, doctype):
    """Case 3: a reference's table of three columns has one or two of them filled (background-color: #f2f2f2 on their
    <col>, <col span="2"> or <colgroup span="2">), and cells that span columns (a header over two, a total over two),
    rows (a header over two, a team over two days, a header cell of rowspan="2" in a header of one row) or both, or a
    total cell saying span="2", which spans nothing, in a page with a doctype or none. Taken is word for word that of
    the same table whose cells say the fill a browser shows in each instead (a cell spanning columns: that of the column
    it starts in; a cell beside one spanning rows: that of the column it is drawn in), and the lines of Not taken naming
    the fill say the same whys."""
    tab = open_flow(win, tmp_path)
    fill = ' style="background-color: #f2f2f2"'

    by_columns, said_columns = import_shown(win, monkeypatch, spanned(tmp_path, "columns.html", design, doctype, fill,
                                                                      True))
    by_cells, said_cells = import_shown(win, monkeypatch, spanned(tmp_path, "cells.html", design, doctype, fill, False))
    assert win.save(tab), "the flow was not saved"

    whys = [sorted({why for _, why in naming(text, "background-color #f2f2f2")}) for text in (said_columns, said_cells)]
    assert by_columns == by_cells, f"the fill on the columns, then on the cells it shows in:\n{by_columns}\n{by_cells}"
    assert whys[0] == whys[1], f"the fill on the columns, then on the cells it shows in:\n{whys[0]}\n{whys[1]}"


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("design, doctype", SPAN_CASES, ids=SPAN_IDS)
def test_a_columns_width_where_cells_span_is_listed_once_as_the_columns(env, win, monkeypatch, tmp_path, design,
                                                                        doctype):
    """Case 3: the same tables with width: 120px on the columns filled above instead, which a browser draws 120 px wide
    whatever cells span them. Exactly one line of Not taken names it, saying it is a column's, never that a browser
    ignores it; Taken is word for word that of the same table with no width."""
    tab = open_flow(win, tmp_path)

    taken, shown = import_shown(win, monkeypatch, spanned(tmp_path, "wide.html", design, doctype,
                                                          ' style="width: 120px"', True))
    without = import_shown(win, monkeypatch, spanned(tmp_path, "without.html", design, doctype, "", True))[0]
    assert win.save(tab), "the flow was not saved"

    lines = naming(shown, "width 120px")
    assert len(lines) == 1 and re.search(r"(?i)\bcolumn", lines[0][1]) and not IGNORED.search(lines[0][1]), \
        lines or shown
    assert taken == without, f"with the width, then without it:\n{taken}\n{without}"


# As the HTML standard's table model says, a cell of rowspan="0" spans the rest of its header, body or footer: in a
# header of one row, that row only, so each body cell is drawn under its own column.
@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_a_header_cell_spanning_to_the_headers_end_leaves_each_body_cell_under_its_column(env, win, monkeypatch,
                                                                                         tmp_path):
    """Case 3: a reference's table of two columns, each filled by its <col> (background-color: #f2f2f2), has a header
    of one row whose first cell says rowspan="0", which spans that row only: a browser fills every body cell. Taken
    has the body's fill #f2f2f2, word for word as for the same table whose body cells say the fill instead, and no
    line of Not taken names it."""
    tab = open_flow(win, tmp_path)
    fill = ' style="background-color: #f2f2f2"'
    body = "".join(f"<tr><td{{f}}>{team}</td><td{{f}}>{runs}</td></tr>"
                   for team, runs in (("Ingest", 12), ("Billing", 7), ("Search", 3)))
    shown = []
    for on_columns, on_cells in ((fill, ""), ("", fill)):
        table = (f'<table><colgroup><col{on_columns}><col{on_columns}></colgroup><thead><tr><th rowspan="0">Team</th>'
                 f"<th>Runs</th></tr></thead><tbody>{body.replace('{f}', on_cells)}</tbody></table>")
        html = page(f"{CELLS} {{ text-align: right }} {HIDE_IN_HEADER}", table)
        shown.append(import_shown(win, monkeypatch, reference(tmp_path, f"filled{len(shown)}.html", html)))
    assert win.save(tab), "the flow was not saved"

    (by_columns, said_columns), (by_cells, _) = shown
    assert re.search(r"\bfill #f2f2f2\b", by_columns), by_columns
    assert by_columns == by_cells, f"the fill on the columns, then on the body cells:\n{by_columns}\n{by_cells}"
    assert not naming(said_columns, "background-color #f2f2f2"), naming(said_columns, "background-color #f2f2f2")


# --- case 4: border-spacing: inherit on the table, with a space said around it or none -------------------------------

# Read in Chromium 140 (Qt WebEngine), the same with a doctype and with none: a table saying border-spacing: inherit
# has the space between cells of what it is in: border-spacing: 6px on a div it is in, on the page's body or on a
# layout table's cell gives 6 px; with none said, 0 px in a div or the body, and in a layout table's cell the 2 px of
# that layout table (0 px when it says cellspacing="0").
HOLDS = {**BEHIND,
         "layout_td_no_space": ("td.frame", '<table cellspacing="0"><tr><td class="frame">{}</td></tr></table>')}
INHERITED = {"div": 0, "body": 0, "layout_td": 2, "layout_td_no_space": 0}  # (with nothing said around)
INHERIT_CASES = [(where, doctype, around) for where in HOLDS for doctype in (True, False) for around in ("6px", "")]


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
@pytest.mark.parametrize("where, doctype, around", INHERIT_CASES,
                         ids=["-".join((where, "doctype" if doctype else "no_doctype", f"around_{around or 'none'}"))
                              for where, doctype, around in INHERIT_CASES])
def test_a_space_between_cells_of_inherit_is_that_of_what_holds_the_table(env, win, monkeypatch, tmp_path, where,
                                                                          doctype, around):
    """Case 4: a reference's table says border-spacing: inherit and is in a div, in a layout table's cell (of 2 px
    between cells, or of cellspacing="0"), and the div, the page's body or that cell says border-spacing: 6px or
    nothing, in a page with a doctype or none. Over a Table look in Settings of 4 px between cells, the table written
    has the space a browser draws (6 px; else 0 px, or the layout table's 2 px), Taken says so, no line of Not taken
    names the 6px, and none naming a border-spacing says a browser ignores it."""
    write_look(win.home.root, {"table": {"cell_space": 4}})
    tab = open_flow(win, tmp_path)
    selector, holder = HOLDS[where]
    css = f"{CELLS} {{ text-align: right }} " + (f"{selector} {{ border-spacing: {around} }}" if around else "")
    html = page(css, holder.format(table_with('style="border-spacing: inherit"')))
    px = 6 if around else INHERITED[where]

    taken, shown = import_shown(win, monkeypatch, reference(tmp_path, "inherit.html", html if doctype else
                                                            html.replace("<!DOCTYPE html>\n", "", 1)))
    in_the_html(env, win, tab, px)

    assert re.search(rf"(?i)\bspace between cells {px} px", taken_line(taken)), taken
    assert not (around and naming(shown, f"border-spacing {around}")), naming(shown, "border-spacing")
    assert not [why for _, why in naming(shown, "border-spacing") if IGNORED.search(why)], shown


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_one_rule_of_inherit_for_a_layout_table_and_the_table_in_it_gives_the_0_px_a_browser_draws(
        env, win, monkeypatch, tmp_path):
    """A reference's one rule table { border-spacing: inherit } says it of a layout table and of the table in its cell
    alike: a browser draws the layout table's cells touching (the page says no space), and so the table's. Over a Table
    look in Settings of 4 px between cells, the import takes the look, the table written has its cells touching, Taken
    says a space between cells of 0 px, and no line of Not taken names the rule's border-spacing."""
    write_look(win.home.root, {"table": {"cell_space": 4}})
    tab = open_flow(win, tmp_path)
    css = f"table {{ border-spacing: inherit }} {CELLS} {{ text-align: right }}"
    html = page(css, HOLDS["layout_td"][1].format(table_with()))

    taken, shown = import_shown(win, monkeypatch, reference(tmp_path, "inherit.html", html))
    in_the_html(env, win, tab, 0)

    assert re.search(r"(?i)\bspace between cells 0 px", taken_line(taken)), taken
    assert not naming(shown, "border-spacing inherit"), naming(shown, "border-spacing")


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_a_background_image_after_a_backgrounds_picture_is_the_one_picture_listed(env, win, monkeypatch, tmp_path):
    """A reference's cells say background: url(a.png) #eeeeee, then background-image: url(b.png): a browser draws the
    fill and the later picture, which replaces the earlier one. The import takes the fill, and Not taken lists one
    picture, b.png, as a picture, and no line names the a.png it replaced."""
    tab = open_flow(win, tmp_path)
    css = f"{CELLS} {{ background: url(a.png) #eeeeee; background-image: url(b.png) }}"

    taken, shown = import_shown(win, monkeypatch, reference(tmp_path, "picture.html", page(css, table_with())))
    assert win.save(tab), "the flow was not saved"

    assert re.search(r"(?i)\bfill #eeeeee\b", taken), taken
    pictures = [(what, why) for what, why in not_taken(shown) if "url(" in what]
    assert len(pictures) == 1 and "url(b.png)" in pictures[0][0], pictures
    assert re.search(r"(?i)\bpicture\b", pictures[0][1]), pictures
    assert not naming(shown, "url(a.png)"), naming(shown, "url(a.png)")


@pytest.mark.invariant("TS-12")
def test_sizes_in_em_under_a_tables_font_size_of_inherit_are_of_the_pages_16_px(env, win, monkeypatch, tmp_path):
    """A reference's table says font-size: inherit, so its text is the page's 16 px, and its cells say
    font-size: 1.5em and padding: 0.5em: a browser draws their text 24 px and their padding 12 px. The body of the
    table a run of the saved flow writes has those in each cell, and no line of Not taken names them."""
    tab = open_flow(win, tmp_path)
    css = f"table {{ font-size: inherit }} {CELLS} {{ text-align: right; font-size: 1.5em; padding: 0.5em }}"

    said_now = import_ended(win, monkeypatch, reference(tmp_path, "em.html", page(css)))
    look = run_look(env, win, tab)

    all_have(look, "body", "font-size", "24px")
    for side in SIDES:
        all_have(look, "body", f"padding-{side}", "12px")
    assert not naming(said_now, "1.5em") and not naming(said_now, "0.5em"), said_now


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-22")
def test_a_padding_for_the_rows_and_the_cells_names_each_part_a_browser_draws_on_the_cells(env, win, monkeypatch,
                                                                                          tmp_path):
    """One rule says padding: 4px for the rows and the cells, a later one 8 px on the cells' left: a browser draws
    nothing with a row's padding, and of that rule only the cells' top, right and bottom. Exactly one line of Not taken
    names padding: 4px, saying a browser ignores all but its padding-top, padding-right and padding-bottom on a row,
    each named apart as CSS names it."""
    tab = open_flow(win, tmp_path)
    css = f"tr, {CELLS} {{ padding: 4px }} {CELLS} {{ padding-left: 8px }}"

    said_now = import_ended(win, monkeypatch, reference(tmp_path, "rows.html", page(css)))
    assert win.save(tab), "the flow was not saved"

    lines = naming(said_now, "padding 4px")
    assert len(lines) == 1, lines or said_now
    found = re.search(r"(?i)\bbrowsers? ignores? all but its (.+?) on a row\b", lines[0][1])
    assert found and set(found[1].split(", ")) == {"padding-top", "padding-right", "padding-bottom"}, lines
