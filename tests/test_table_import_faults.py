"""TS-22 (stage 8c): looks of a reference that "Import look from file…" read otherwise than a browser draws them, or
dropped with no line: a space between cells a browser ignores, alone or after one it keeps; a space of inherit or
initial; a cell's normal line height beside px in the rest of its row, or said in a font shorthand; a line thinner than
1 px. What a browser draws was read in Chromium 140 (Qt WebEngine): border-spacing inherit and initial give 0px, and
of 4px then 4px 6px 8px (in one rule or two) the 4px stays.

Driven through the real editor window as the user does (tests/test_table_stylizer_import.py's Importing: Properties'
import button clicked, the file picker patched to give a made-up reference). What the import says is read in
Properties; what it took is read in the table a run of the saved flow writes (run as `taskloom run` runs it)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_look import this_computer, write_look  # noqa: E402
from tests.test_table_stylizer_import import (Importing, all_have, not_taken, open_flow, page, reference,  # noqa: E402
                                              run_look)
from tests.test_table_stylizer_import_spacing import imported, in_the_html, taken_line  # noqa: E402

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
