"""The Table Stylizer's editor in stage 8b (0.47.0): what Properties and the Table look window show and write, read as
a user reads them (TS-12, TS-15, TS-16, TS-17).

Through the real entry points: the editor window (the `win` fixture), Properties' "Import look from file…" and the
Table look window's "Import from a file…" (Tools > Settings…, Table look: Edit…), the file picker answered with a
made-up reference. Made-up data only; the Taskloom folder is the test's own."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QAbstractButton  # noqa: E402

from tests.test_paths_editor_editing import clean  # noqa: E402
from tests.test_table_look import IMPORT, buttons_reading, finish, in_look_window, picks, read_look  # noqa: E402
from tests.test_table_look import said as window_said  # noqa: E402
from tests.test_table_look import showing  # noqa: E402
from tests.test_table_stylizer_editor import click, config_of, look_as_found, one, said, wait_for  # noqa: E402
from tests.test_table_stylizer_import import (IMPORT_WAIT, Importing, data_table, not_taken, open_flow,  # noqa: E402
                                              page, reference)

assert look_as_found  # (a fixture these tests use)


@pytest.fixture(autouse=True)
def this_computer(tmp_path, monkeypatch):
    """The Taskloom folder is the test's own (the `win` fixture's); Save in Settings writes Windows' Startup script into
    the test's folder, never the real one."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))


# --- TS-12: a table with one body row, or none ------------------------------------------------------------------------

# A made-up reference: the whole table full width in Georgia, the header row white on dark blue, the body dark red on
# pale yellow.
SHORT_CSS = ("table.report { width: 100%; font-family: Georgia, serif; }\n"
             "table.report th { background-color: #1f4e79; color: #ffffff; }\n"
             "table.report td { background-color: #fff2cc; color: #7f0000; }")
HEADER = {"color": "#ffffff", "fill": "#1f4e79"}
BODY = {"color": "#7f0000", "fill": "#fff2cc"}
ONE_ROW = "the table has one body row: stripes fill the second, fourth… rows"
NO_ROWS = "the table has no body rows"
SHORT = {  # id: (the body's rows, the reference's name, its Not taken list)
    "one-body-row": ("<tr><td>Ingest</td><td>1,240</td></tr>\n", "one-row.html", [("stripes", ONE_ROW)]),
    "no-body-rows": ("", "no-rows.html", [("body", NO_ROWS), ("stripes", NO_ROWS)]),
}


def short_reference(tmp_path, case: str):
    rows, name, _ = SHORT[case]
    return reference(tmp_path, name, page(SHORT_CSS, data_table(rows=rows)))


def ended(text: str, name: str) -> bool:
    return f"Imported the look of {name}" in text or f"Nothing imported from {name}" in text


def lines_of(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines()]


def assert_took_what_it_has(case: str, text: str, look_left, reader: str):
    """What an import of SHORT[case] said (`text`) and the look it left (look_left(): {scope: settings}): the title
    naming the file and that `reader` never reads it again, no error, the Not taken list exactly; the table and the
    header row taken, the body when there is one, never the stripes."""
    _, name, listed = SHORT[case]
    title = f"Imported the look of {name} (its only table). Taken once: {reader} never reads the file again."
    assert title in lines_of(text), f"no line {title!r}; it said:\n{text}"
    assert "Error" not in text and "Nothing imported" not in text, text
    assert sorted(not_taken(text)) == sorted(listed), f"Not taken: {not_taken(text)}, not {listed}"
    look = look_left()
    assert {k: look["header"].get(k) for k in HEADER} == HEADER, look
    assert (look.get("table") or {}).get("width") == "full", look
    assert "Georgia" in ((look.get("table") or {}).get("font"), look["header"].get("font")), look
    assert look.get("body") == (BODY if case == "one-body-row" else None), look
    assert not look.get("stripes"), look


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("case", list(SHORT))
def test_import_in_properties_of_a_table_with_one_body_row_or_none_takes_what_it_has_and_lists_the_rest(
        win, monkeypatch, tmp_path, case):
    """TS-12: Import look from file… of a reference whose table has a header row and one body row, or none: the import
    takes the whole table's and the header row's look, and the body's when it has a row; Properties says it imported
    the look of the file (its only table), never an error, and lists as not taken the stripes (one body row: nothing
    on a second row to take them from), or the body and the stripes (no body rows)."""
    tab = open_flow(win, tmp_path)
    path = short_reference(tmp_path, case)

    try:
        importing = Importing(win, monkeypatch, path)
        wait_for(lambda: ended(said(win), path.name), IMPORT_WAIT,
                 lambda: f"the import of {path.name} did not end; Properties said:\n{said(win)}")
        importing._timer.stop()
        text, look = said(win), config_of(tab)
    finally:  # (a failure is the test's, not the closing window's question about unsaved changes)
        clean(win)

    assert importing.asked == [], f"the import asked: {importing.asked}"
    assert_took_what_it_has(case, text, lambda: look, "the flow")


@pytest.mark.invariant("TS-12")
@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("case", list(SHORT))
def test_import_in_the_table_look_window_of_a_table_with_one_body_row_or_none_takes_what_it_has_and_lists_the_rest(
        win, monkeypatch, tmp_path, look_as_found, case):
    """TS-12 in the Table look window (TS-17): Import from a file… of the same references, then OK and Save in
    Settings: the window says it imported the look (its only table), never an error, with the same Not taken list;
    the look saved holds the whole table's and the header row's look, the body's when it has a row, no stripes."""
    path = short_reference(tmp_path, case)
    picks(monkeypatch, path)
    seen = {}

    def do(window):
        showing(window)
        click(one(buttons_reading(window, IMPORT), QAbstractButton))
        wait_for(lambda: ended(window_said(window), path.name), IMPORT_WAIT,
                 lambda: f"the import of {path.name} did not end; the window said:\n{window_said(window)}")
        seen["said"] = window_said(window)
        finish(window, "OK")

    in_look_window(win, do)

    assert_took_what_it_has(case, seen["said"], lambda: read_look(win.home.root), "Taskloom")
