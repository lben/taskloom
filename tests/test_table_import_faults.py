"""TS-22 (stage 8c): looks of a reference that "Import look from file…" read otherwise than a browser draws them, or
dropped with no line: a space between cells a browser ignores, alone or after one it keeps; a space of inherit or
initial; a cell's normal line height beside px in the rest of its row, or said in a font shorthand; a line thinner than
1 px; a later value for the same cells or table that a browser ignores, or that it draws and the import cannot read
(calc(), color-mix(), var(), 1vw), and one a browser ignores in a row past the 10th; for every property the import
reads, a value a browser draws that the import cannot read said alone (a system colour, var() with a fallback, calc(),
1vw) or as a system colour after one it reads, and a later one a browser ignores, also one that reads like a look
(letter-spacing: 10%, rgb(1, 2 3), font-weight: 1001), with a doctype or none; for every property a reference may set
on its table, rows or cells, one value said alone (ALONE): taken when the import reads it, else listed once with why,
as ignored only when a browser ignores it, and then never taken. What a browser draws was read in
Chromium 140 (Qt WebEngine): border-spacing inherit and initial give 0px, and of 4px then 4px 6px 8px (in one rule or
two) the 4px stays; border-spacing calc(2px + 2px) gives 4px and 1vw 10px in a window 1000 px wide, -4px the 2px of a
table that says nothing; of each of LATER's earlier values then a later one, in one rule or two, the earlier stays
when the later is ignored, and the later is drawn otherwise.

Driven through the real editor window as the user does (tests/test_table_stylizer_import.py's Importing: Properties'
import button clicked, the file picker patched to give a made-up reference). What the import says is read in
Properties; what it took is read in the table a run of the saved flow writes (run as `taskloom run` runs it)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_look import this_computer, write_look  # noqa: E402
from tests.test_table_stylizer_editor import said, wait_for  # noqa: E402
from tests.test_table_stylizer_import import (FIRST_ROWS, IMPORT_WAIT, Importing, all_have, cells,  # noqa: E402
                                              data_table, not_taken, open_flow, page, reference, run_look)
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
    "color": ("", {"#1f4e79": "color #1f4e79"}, ("highlight", "var(--x, #c00000)"), ("#12345", "rgb(1, 2 3)")),
    "font": ("", {"bold 12px Arial": r"size 12 px, font Arial, bold\b"}, ("1vw Arial", "caption"),
             ("12px", "12px Arial,")),
    "font-family": ("", {"Arial": "font Arial"}, ("var(--x, Verdana)",), ("Arial,", "serif Arial")),
    "font-size": ("", {"12px": "size 12 px", "12": "size 12 px"}, ("1vw", "calc(10px + 2px)"), ("-4px", "big")),
    "font-weight": ("", {"bold": BOLD}, ("var(--x, bold)",), ("heavy", "1001")),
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
        "margin": ("", {"0 auto": "position center"}, ("10px", "5%", "var(--x, 0 auto)", "10"),
                   ("0 wobbly", "0 center")),
        "margin-left": ("", {}, ("10px", "auto"), ("wobbly", "center", "left")),
        "width": ("", {"100%": "width full"}, ("600px", "calc(100%)", "600"), ("wide", "-10px")),
        "height": ("", {}, ("200px",), ("tall",)),
        "border-collapse": ("", {"collapse": r"^(?!.*space between cells [1-9])",
                                 "separate": "space between cells 2 px"}, ("var(--x, collapse)",), ("merge",)),
        "border-spacing": ("", {"4px": "space between cells 4 px", "6": "space between cells 6 px"},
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
DRAWN_ALONE = [(where, prop, value, shown) for where, props in ALONE.items()
               for prop, (_, read, drawn, _) in props.items()
               for value, shown in [*read.items(), *((value, None) for value in drawn)]]
IGNORED_ALONE = [(where, prop, value) for where, props in ALONE.items() for prop, (*_, ignored) in props.items()
                 for value in ignored]
EXAMPLE = re.compile(r"\bas [a-z-]+: \S")  # (how to write it: as <property>: <a value>)


def alone_id(where: str, prop: str, value: str, *_) -> str:
    return "-".join(({CELLS: "cells", "table": "table", "tr": "rows"}[where], prop, *re.findall(r"[\w%.,#-]+", value)))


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
