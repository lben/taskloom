"""The Table Stylizer's words for a colour button that shows no colour, where mutation run 3 of stage 8a left them
unguarded: the style bar's Fill and Text colour (docs/promises/table-stylizer.yaml: TS-11) and Table settings' Text
colour (TS-2).

Through the real editor window (the `win` fixture, its own Taskloom folder; made-up data from a Python Code block,
through a Check Table so the Stylizer knows its columns before any run: check, outcome, rows, details).

How a user reaches a button with no colour: every look Validate takes has a colour (a colour is #rrggbb, a fill
#rrggbb or none, and Taskloom's own look sets both), but a flow file holding a value Validate refuses still opens in the
form, which shows a value of another type as unset, with no colour (tests/test_table_stylizer_invalid.py, More… for a
column included). More… for a column selected in the Columns list shows the style bar for that column, with no run.

What the tests take as given: a colour button's tooltip reads "<its name>: <its words>" (tests/test_table_stylizer_
mut_d.py); only the words after ": " are checked here. The guide: pointing at the bar's Fill or Text colour names the
colour the selection shows: `none` for no fill, `as the table` for no text colour. The approved mockup (notes:
stage-08-mockup, stylizer_mockup.py, the form's Text: Colour) for Table settings' Text colour with no colour: "as the
email"."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QToolButton  # noqa: E402

from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_table_stylizer_editor import flow, more_for, one, opened, table_settings  # noqa: E402
from tests.test_table_stylizer_invalid import DATA, shows_the_form  # noqa: E402
from tests.test_table_stylizer_mut_k import bar_words, words  # noqa: E402


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


@pytest.mark.invariant("TS-11")
def test_a_column_of_no_fill_and_no_text_colour_the_style_bar_says_none_and_as_the_table(win, qtbot, tmp_path):
    """rows' fill and text colour each 5 in the flow file, a value of another type, which the form shows with no
    colour. rows selected in the Columns list and More… clicked: pointing at the style bar's Fill says none and at its
    Text colour as the table."""
    config = {"columns": {"rows": {"fill": 5, "color": 5}}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        more_for(win, "rows", "rows")
        said = bar_words(win)
    finally:
        clean(win)

    assert said == ["none", "as the table"], f"the bar's Fill and Text colour say {said}"


@pytest.mark.invariant("TS-2")
def test_the_tables_text_colour_with_no_colour_says_as_the_email(win, qtbot, tmp_path):
    """The whole table's text colour 5 in the flow file, a value of another type, which the form shows with no colour:
    pointing at Table settings' Text Colour says as the email."""
    config = {"table": {"color": 5}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True), select=None)
    try:
        shows_the_form(win, qtbot, tab)
        said = words([one(table_settings(win, "Text:"), QToolButton, "Colour")])
    finally:
        clean(win)

    assert said == ["as the email"], f"Table settings' Text colour says {said}"
