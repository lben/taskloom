"""TS-22 (stage 8c): three looks of a reference that "Import look from file…" read otherwise than a browser draws them,
or dropped with no line: a space between cells a browser ignores, a cell's normal line height beside px in the rest of
its row, a line thinner than 1 px.

Driven through the real editor window as the user does (tests/test_table_stylizer_import.py's Importing: Properties'
import button clicked, the file picker patched to give a made-up reference). What the import says is read in
Properties; what it took is read in the table a run of the saved flow writes (run as `taskloom run` runs it)."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_stylizer_import import (Importing, all_have, not_taken, open_flow, page, reference,  # noqa: E402
                                              run_look)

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
