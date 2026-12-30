"""The Table Stylizer's editor in stage 8b (0.47.0): what Properties and the Table look window show and write, read as
a user reads them (TS-12, TS-15, TS-16, TS-17).

Through the real entry points: the editor window (the `win` fixture), Properties' "Import look from file…" and the
Table look window's "Import from a file…" (Tools > Settings…, Table look: Edit…), the file picker answered with a
made-up reference. Made-up data only; the Taskloom folder is the test's own."""

import copy
import os
import re
import threading

import numpy as np
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QDialog,  # noqa: E402
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QLabel, QListWidget,
                               QRadioButton, QScrollArea, QSpinBox, QTableWidget, QTextEdit, QWidget)

from taskloom import look_import  # noqa: E402
from tests.table_stylizer_output import read  # noqa: E402
from tests.test_load_state import TODAY, load_state  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_look import (HEADER_BG, IMPORT, LOOK_FILE, RESET, SAMPLE, SCOPES, TITLE,  # noqa: E402
                                   buttons_reading, click_cell, finish, header_fill, in_look_window, in_more,
                                   look_sample, look_scope, named_in, picks, read_look, selects, showing,
                                   windows_titled, write_look)
from tests.test_table_look import said as window_said  # noqa: E402
from tests.test_table_stylizer_clicks import (ADD_RULE, bar, click_sample, column_of, in_bar,  # noqa: E402
                                              on_text, ran, right_click, scope_box, set_scope, text_span)
from tests.test_table_stylizer_clicks import selects as bar_selects  # noqa: E402
from tests.test_table_stylizer_editor import (QUICK, button, choose, click, config_of, engine_html,  # noqa: E402
                                              enter, fill_of, fills, flow, grid, group, look_as_found, one,
                                              open_rule, opened, plain, row, rule_box, rule_items, rules_list, said,
                                              sample, table_code, visible, wait_for, wait_for_grid)
from tests.test_table_stylizer_editor import data_table as sample_table  # noqa: E402
from tests.test_table_stylizer_mut_e import OUTLINE, blue_box, in_lines  # noqa: E402
from tests.test_table_stylizer_sample import near  # noqa: E402
from tests.test_table_stylizer_scales import (MARK, NO_STRIPES, TEAMS, G, R, Y, fills_of, place,  # noqa: E402
                                              run_now, scale, written)
from tests.test_table_stylizer_scales import offered as kind_offered  # noqa: E402
from tests.test_table_stylizer_totals import (DAY, EDITOR_CODE, NOTHING, TOTALS, TOTALS_SCOPE, WHOLE,  # noqa: E402
                                              bar_list, formats, in_form, offered, totals_now, type_in)
from tests.test_table_stylizer_import import (IMPORT_WAIT, Importing, data_table, import_button,  # noqa: E402
                                              not_taken, open_flow, page, reference)
from tests.test_table_stylizer_import_spacing import OWN_LINES, OWN_PADDING  # noqa: E402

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
    "one-body-row": ("<tr><td>Ingest</td><td>1,240</td></tr>\n", "one-row.html",
                     [("stripes", ONE_ROW), OWN_LINES, OWN_PADDING]),
    "no-body-rows": ("", "no-rows.html",
                     [("body", NO_ROWS), ("stripes", NO_ROWS), OWN_LINES, OWN_PADDING]),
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


# --- TS-12 in Properties: what the import says while it works, its question, and what it says at the end --------------

TWO_CSS = ("table.sales th { background-color: #2e7d32; color: #ffffff; }\n"
           "table.team th { background-color: #6a1b9a; color: #ffffff; }")
SALES, TEAM = "#2e7d32", "#6a1b9a"  # the header fill of the first table (Region, Sales), of the second (Team, Runs)
ROUNDED_CSS = "table { border-radius: 8px; box-shadow: 0 1px 3px #999999; }"
ROUNDED_SAID = "Nothing imported from rounded.css: nothing in it is a look a table here can have."
ROUNDED_NOT_TAKEN = ["• border-radius 8px on table – classic Outlook does not show it",
                     "• box-shadow 0 1px 3px #999999 on table – classic Outlook does not show it"]
BROKEN = "max() iterable argument is empty"  # (what a bug in the import raised, as 0.47.0's test of one row found)
TIP = "Take the look of a table from a .css, .html, .eml or Outlook .msg file, once: {} never reads the file again"
IDLE = ".css, .html, .eml or .msg: read once, never again"
FLOW_UNDO, FLOW_AS_IT_WAS = "Undo (Ctrl+Z) puts the look back as it was.", "The flow is as it was."
WINDOW_UNDO, WINDOW_AS_IT_WAS = "Cancel keeps the table look as it was.", "The table look is as it was."


def two_tables(tmp_path):
    return reference(tmp_path, "two.html", page(TWO_CSS, data_table("sales", ("Region", "Sales"))
                                                + "\n<p>And by team:</p>\n" + data_table("team")))


def imported_line(name: str, which: str, reader: str) -> str:
    return f"Imported the look of {name} ({which}). Taken once: {reader} never reads the file again."


def the_question():
    """The import's question (a window "Which table?" listing the tables), while it shows; else None."""
    found = [w for w in QApplication.topLevelWidgets()
             if isinstance(w, QDialog) and w.isVisible() and w.windowTitle() == "Which table?"]
    assert len(found) <= 1, f"{len(found)} questions show"
    return found[0] if found else None


def asked(parent) -> QDialog:
    """Waits for the question: a window over `parent` (the editor, or the Table look window)."""
    wait_for(lambda: the_question() is not None, IMPORT_WAIT, "the import asked no question")
    question = the_question()
    assert question.parentWidget() is parent, f"the question is over {question.parentWidget()}, not {parent}"
    return question


def question_said(question) -> tuple[str, list[str], list[str], int]:
    """The question's title, its labels, its list's tables and the row picked."""
    choices = one(question.findChildren(QListWidget), QListWidget)
    return (question.windowTitle(), [plain(label) for label in question.findChildren(QLabel) if visible(label)],
            [choices.item(i).text() for i in range(choices.count())], choices.currentRow())


def answer(question, row: int | None):
    """A click on the list's row `row`, then OK; None: Cancel."""
    buttons = one(question.findChildren(QDialogButtonBox), QDialogButtonBox)
    if row is not None:
        choices = one(question.findChildren(QListWidget), QListWidget)
        QTest.mouseClick(choices.viewport(), Qt.LeftButton, Qt.NoModifier,
                         choices.visualItemRect(choices.item(row)).center())
    buttons.button(QDialogButtonBox.Ok if row is not None else QDialogButtonBox.Cancel).click()
    settle()


def asks_which_of_two(question):
    title, labels, tables, picked = question_said(question)
    assert (title, labels, len(tables), picked) == ("Which table?", ["two.html has 2 tables. Take the look of:"], 2, 0)
    assert "Region" in tables[0] and "Team" in tables[1], tables


def import_line(win) -> tuple[bool, str, list[str]]:
    """Properties' import button: whether it can be clicked, its tooltip, and the texts on its line."""
    button = import_button(win)
    return (button.isEnabled(), button.toolTip(),
            [plain(label) for label in button.parentWidget().findChildren(QLabel) if visible(label)])


def report(text: str) -> list[str]:
    """The lines of an import's report in what Properties or the window said: from its title to its undo line."""
    lines = lines_of(text)
    start = [i for i, line in enumerate(lines) if line.startswith(("Imported the look of", "Nothing imported from"))]
    assert len(start) == 1, f"{len(start)} import reports in:\n{text}"
    ends = [i for i, line in enumerate(lines)
            if i > start[0] and line in (FLOW_UNDO, FLOW_AS_IT_WAS, WINDOW_UNDO, WINDOW_AS_IT_WAS)]
    assert ends, f"no undo line after the report in:\n{text}"
    return lines[start[0]:ends[0] + 1]


def no_report(text: str) -> bool:
    return "Imported the look of" not in text and "Nothing imported" not in text


def picking(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(path), "")))


def not_sideways(scroll: QScrollArea, what: str):
    wait_for(lambda: scroll.horizontalScrollBar().maximum() == 0, QUICK,
             lambda: f"{what} scrolls sideways by {scroll.horizontalScrollBar().maximum()} px")


def header_of(tab, name: str = "stylize") -> str | None:
    return ((tab.doc.data["blocks"][name].get("config") or {}).get("header") or {}).get("fill")


@pytest.mark.invariant("TS-12")
def test_properties_import_says_which_file_it_imports_asks_which_table_and_says_what_it_took_or_why_not(
        win, monkeypatch, tmp_path):
    """TS-12, the mockup's picture 8, in Properties: Import look from file… says what it does and that it reads the
    file once; its report's OK takes the report away; while a file is read the button waits, its line names the file
    and the last report goes; a file of two tables asks which over the editor (the first picked), and the report names
    the table taken; Cancel takes nothing and says nothing; a file with nothing usable, or an error, says why, lists
    what was not taken, and leaves the flow as it was. Each report wraps in Properties, never widening it."""
    tab = open_flow(win, tmp_path)
    one_table = reference(tmp_path, "one.html", page(SHORT_CSS, data_table(rows=SHORT["one-body-row"][0])))
    two = two_tables(tmp_path)
    try:
        assert import_line(win) == (True, TIP.format("the flow"), [IDLE])

        picking(monkeypatch, one_table)
        click(import_button(win))
        wait_for(lambda: ended(said(win), one_table.name), IMPORT_WAIT, lambda: said(win))
        lines = report(said(win))
        assert (lines[0], lines[-1]) == (imported_line("one.html", "its only table", "the flow"), FLOW_UNDO), lines
        assert import_line(win) == (True, TIP.format("the flow"), [IDLE])
        click(one([b for b in win.properties.findChildren(QAbstractButton) if b.text() == "OK" and visible(b)],
                  QAbstractButton))
        wait_for(lambda: no_report(said(win)), QUICK, lambda: f"OK left the report:\n{said(win)}")

        picking(monkeypatch, two)
        click(import_button(win))
        question = asked(win)
        asks_which_of_two(question)
        assert import_line(win) == (False, TIP.format("the flow"), ["Importing the look of two.html…"])
        assert no_report(said(win)), said(win)
        answer(question, 0)
        wait_for(lambda: ended(said(win), two.name), IMPORT_WAIT, lambda: said(win))
        assert report(said(win))[0] == imported_line("two.html", "table 1 of 2", "the flow"), said(win)
        assert header_of(tab) == SALES, config_of(tab)

        click(import_button(win))
        answer(asked(win), 1)
        wait_for(lambda: ended(said(win), two.name), IMPORT_WAIT, lambda: said(win))
        assert report(said(win))[0] == imported_line("two.html", "table 2 of 2", "the flow"), said(win)
        assert header_of(tab) == TEAM, config_of(tab)

        click(import_button(win))
        answer(asked(win), None)
        wait_for(lambda: import_line(win)[0], IMPORT_WAIT, lambda: f"the import did not end: {import_line(win)}")
        assert import_line(win) == (True, TIP.format("the flow"), [IDLE])
        assert no_report(said(win)), said(win)
        assert header_of(tab) == TEAM, config_of(tab)

        before = copy.deepcopy(config_of(tab))
        picking(monkeypatch, reference(tmp_path, "rounded.css", ROUNDED_CSS))
        click(import_button(win))
        wait_for(lambda: ended(said(win), "rounded.css"), IMPORT_WAIT, lambda: said(win))
        assert report(said(win)) == [ROUNDED_SAID, "Not taken:", *ROUNDED_NOT_TAKEN, FLOW_AS_IT_WAS], said(win)
        assert config_of(tab) == before
        not_sideways(win.properties, "Properties")

        def broken(reference, which, **_):
            raise ValueError(BROKEN)
        monkeypatch.setattr(look_import, "look", broken)
        picking(monkeypatch, one_table)
        click(import_button(win))
        wait_for(lambda: ended(said(win), one_table.name), IMPORT_WAIT, lambda: said(win))
        assert report(said(win)) == [f"Nothing imported from one.html: ValueError: {BROKEN}", FLOW_AS_IT_WAS]
        assert config_of(tab) == before
        not_sideways(win.properties, "Properties")
    finally:
        clean(win)


def two_stylizers(path):
    """flow() with a second Table Stylizer, `other`, on the same table."""
    flow(path, table_code({"team": ["Ingest", "Billing"], "runs": [1240, 860]}))
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["blocks"]["other"] = {"type": data["blocks"]["stylize"]["type"], "config": {}}
    data["edges"].append("data.table -> other.table")
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


@pytest.mark.invariant("TS-12")
def test_an_import_still_reading_when_another_block_is_selected_sets_the_look_of_its_own_stylizer(
        win, monkeypatch, tmp_path):
    """TS-12: the editor works on while a file is read: a user who selects another Table Stylizer and comes back, or
    selects another block, before the import ends still gets the look on the Stylizer the import was started from,
    never on the other one, and no error."""
    tab = opened(win, two_stylizers(tmp_path / "two.yaml"))
    held, real = threading.Event(), look_import.read
    monkeypatch.setattr(look_import, "read", lambda path: held.wait(IMPORT_WAIT) and real(path))
    try:
        picking(monkeypatch, short_reference(tmp_path, "one-body-row"))
        click(import_button(win))
        select_only(tab, "other")
        select_only(tab, "stylize")
        held.set()
        wait_for(lambda: header_of(tab) == HEADER["fill"], IMPORT_WAIT, lambda: f"{config_of(tab)}\n{said(win)}")
        wait_for(lambda: ended(said(win), "one-row.html"), IMPORT_WAIT, lambda: said(win))
        assert header_of(tab, "other") is None, tab.doc.data["blocks"]["other"]

        held.clear()
        picking(monkeypatch, two_tables(tmp_path))
        click(import_button(win))
        select_only(tab, "data")
        held.set()
        answer(asked(win), 1)
        wait_for(lambda: header_of(tab) == TEAM, IMPORT_WAIT, lambda: f"{config_of(tab)}\n{said(win)}")
        assert header_of(tab, "other") is None, tab.doc.data["blocks"]["other"]
    finally:
        clean(win)


def in_view(scroll: QScrollArea, widget: QWidget) -> bool:
    """`widget` shows whole in the scroll area's viewport, as it is scrolled."""
    top = widget.mapTo(scroll.viewport(), QPoint(0, 0)).y()
    return 0 <= top and top + widget.height() <= scroll.viewport().height()


@pytest.mark.invariant("TS-12")
def test_an_import_from_properties_scrolled_down_leaves_it_scrolled_as_it_was(win, qtbot, monkeypatch, tmp_path):
    """TS-12: in a window 560 px tall, after a run the sample stands over Table settings, so Import look from file… is
    reached by scrolling Properties down. Once the import has taken the look, Properties is scrolled as it was, Import
    look from file… in view: it does not jump to its top."""
    win.resize(win.width(), 560)
    tab = open_flow(win, tmp_path)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    one_table = short_reference(tmp_path, "one-body-row")
    try:
        wait_for(lambda: grid(win), QUICK, "the sample shows no table after the run")
        scroll = win.properties
        scroll.ensureWidgetVisible(import_button(win))
        settle()
        at = scroll.verticalScrollBar().value()
        assert at > 0, "Properties shows Import look from file… without scrolling"
        picking(monkeypatch, one_table)
        click(import_button(win))
        wait_for(lambda: ended(said(win), one_table.name), IMPORT_WAIT, lambda: said(win))
        qtbot.wait(100)  # (Properties built again, then scrolled back a turn later)
        wait_for(lambda: scroll.verticalScrollBar().value() == at and in_view(scroll, import_button(win)), QUICK,
                 lambda: f"Properties scrolled to {scroll.verticalScrollBar().value()} px, from {at} px")
    finally:
        clean(win)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("size", [1, 1.5], ids=["text at 100%", "text at 150%"])
def test_the_note_beside_import_in_properties_wraps_only_where_the_line_has_no_room(win, tmp_path, size):
    """TS-12: the note beside Import look from file… takes all the room there is on its line. In Properties as it opens
    it wraps rather than make Properties scroll sideways (at the usual text size: larger, other lines are too wide);
    with Properties made 1100 px wide it reads on one line, at the usual text size and at one and a half times it."""
    app = QApplication.instance()
    usual = app.font()
    larger = QFont(usual)
    larger.setPointSizeF(usual.pointSizeF() * size)
    try:
        app.setFont(larger)
        open_flow(win, tmp_path)
        if size == 1:
            not_sideways(win.properties, "Properties")
        win.resize(2000, 1000)
        win.resizeDocks([win.inspector], [1100], Qt.Horizontal)
        settle()
        button = import_button(win)
        note = one([w for w in button.parentWidget().findChildren(QLabel) if visible(w)], QLabel)
        needs, room = note.fontMetrics().horizontalAdvance(note.text()), note.parentWidget().width() - note.x()
        assert note.text() == IDLE and room > needs + 20, f"the test's Properties: {room} px for {needs} px of text"
        assert note.width() >= needs, f"the note is wrapped in {note.width()} px; one line takes {needs} of {room} px"
        assert button.width() == button.sizeHint().width(), "the button is stretched over the line"
    finally:
        clean(win)
        app.setFont(usual)


@pytest.mark.invariant("TS-12")
def test_the_ok_under_what_an_import_took_in_properties_is_at_its_own_width_beside_the_undo_note(
        win, monkeypatch, tmp_path):
    """TS-12, the mockup's picture 8: once the import has taken the look, what Properties says ends with "Undo (Ctrl+Z)
    puts the look back as it was." and OK on its right, on the same line, at OK's own width: OK does not stretch over
    the line."""
    open_flow(win, tmp_path)
    one_table = short_reference(tmp_path, "one-body-row")
    try:
        picking(monkeypatch, one_table)
        click(import_button(win))
        wait_for(lambda: ended(said(win), one_table.name), IMPORT_WAIT, lambda: said(win))
        settle()
        ok = one([b for b in win.properties.findChildren(QAbstractButton) if b.text() == "OK" and visible(b)],
                 QAbstractButton)
        note = one([w for w in win.properties.findChildren(QLabel) if w.text() == FLOW_UNDO and visible(w)], QLabel)
        at = win.properties.widget()
        ok_left, note_left = ok.mapTo(at, QPoint(0, 0)), note.mapTo(at, QPoint(0, 0))
        assert ok_left.x() >= note_left.x() + note.width(), "OK is not on the right of the note"
        assert ok_left.y() < note_left.y() + note.height() and note_left.y() < ok_left.y() + ok.height(), \
            "OK is not on the note's line"
        assert ok.width() == ok.sizeHint().width(), \
            f"OK is {ok.width()} px wide, its own width {ok.sizeHint().width()} px, on a line " \
            f"{ok.parentWidget().width()} px wide"
    finally:
        clean(win)


@pytest.mark.invariant("TS-12")
def test_what_an_import_took_wraps_in_properties_each_line_starting_under_its_title(win, monkeypatch, tmp_path):
    """TS-12, the mockup's picture 8: what an import took and did not take, a Taken: line longer than Properties is
    wide too, wraps within Properties, which never scrolls sideways; and each line of it, the undo note beside OK too,
    starts where its title starts."""
    open_flow(win, tmp_path)
    one_table = short_reference(tmp_path, "one-body-row")
    try:
        picking(monkeypatch, one_table)
        click(import_button(win))
        wait_for(lambda: ended(said(win), one_table.name), IMPORT_WAIT, lambda: said(win))
        settle()
        not_sideways(win.properties, "Properties")
        at, labels = win.properties.widget(), [w for w in win.properties.findChildren(QLabel) if visible(w)]
        title = one([w for w in labels if plain(w).startswith(f"Imported the look of {one_table.name}")], QLabel)
        lines = [w for w in labels if plain(w).startswith(("Taken: ", "Not taken:", "• ")) or w.text() == FLOW_UNDO]
        assert len(lines) == 6, [plain(w) for w in lines]
        left = title.mapTo(at, QPoint(0, 0)).x()
        assert {plain(w): w.mapTo(at, QPoint(0, 0)).x() for w in lines} == {plain(w): left for w in lines}
    finally:
        clean(win)


# --- TS-17 with TS-12 in the Table look window: its buttons, its question, what it says, OK while it imports ---------

SEND = "Send to server…"
SEND_TIPS = ("Send the table look saved on this computer to Taskloom on your servers",
             "It sends the table look saved on this computer: press OK, then Save in Settings, first")
NOT_A_LOOK_FILE = "Nothing imported from notes.txt: only a .css, .html, .eml or .msg file can be imported."
NOT_RIGHT = "The sample shows once the settings above are right"
NOT_A_FONT = ("is not a font from the list (Arial, Verdana, Tahoma, Trebuchet MS, Georgia, Times New Roman, Courier "
              "New) nor a name of up to 40 letters, digits, spaces and hyphens (not system-ui nor ui-...)")


def shown_in(window) -> str:
    """Every label the window shows, one per line, as Qt shows it (a rich text's tags not shown)."""
    return "\n".join(plain(label) for label in window.findChildren(QLabel) if visible(label))


def window_buttons(window) -> dict:
    """The window's Import, Reset and Send buttons: whether each can be clicked and its tooltip; and the texts on
    their line."""
    found = {text: one(buttons_reading(window, text), QAbstractButton) for text in (IMPORT, RESET, SEND)}
    beside = [plain(label) for label in found[IMPORT].parentWidget().findChildren(QLabel) if visible(label)]
    return {**{text: (b.isEnabled(), b.toolTip()) for text, b in found.items()}, "beside": beside}


def idle(sends: bool) -> dict:
    """The buttons while nothing is imported; Send to server… only while the look shown is the one saved."""
    return {IMPORT: (True, TIP.format("Taskloom")), RESET: (True, ""), SEND: (sends, SEND_TIPS[not sends]),
            "beside": []}


def fits(window):
    """The window's content is as wide as the window shows it: nothing to scroll sideways to."""
    scroll = one([s for s in window.findChildren(QScrollArea) if s.parentWidget() is window], QScrollArea)
    not_sideways(scroll, "the Table look window")
    assert scroll.widget().width() == scroll.viewport().width(), (scroll.widget().width(), scroll.viewport().width())


def outlined_in(window) -> bool:
    """The window's sample shows the selection's blue outline."""
    image = look_sample(window).viewport().grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes()).reshape(h, image.bytesPerLine())
    return bool(in_lines(near(rows[:, :w * 3].reshape(h, w, 3), OUTLINE)).any())


def press_import(window):
    click(one(buttons_reading(window, IMPORT), QAbstractButton))


def window_ended(window, name: str):
    wait_for(lambda: ended(shown_in(window), name), IMPORT_WAIT,
             lambda: f"the import of {name} did not end; the window said:\n{shown_in(window)}")


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-12")
def test_the_table_look_window_says_what_import_does_asks_which_table_and_says_what_it_took_or_why_not(
        win, monkeypatch, tmp_path, look_as_found):
    """TS-17's window (picture 17) over the editor: Import from a file… says it reads the file once; Send to server…
    is offered only while the look shown is the one saved. While a file is read, Import and Reset wait, Send waits, and
    the line names the file; a file of two tables asks which over the window, and the report names the table taken;
    Cancel takes nothing and says nothing; a file with nothing usable says why and lists what was not taken; a file
    of another kind says which kinds are read. A click
    on the header row outlines it; fonts typed that the Stylizer refuses hide the sample and say why, every scope's,
    on lines that wrap; OK then keeps the window open. OK while a file with nothing usable is read waits, then keeps
    the window open, saying why."""
    two, rounded = two_tables(tmp_path), reference(tmp_path, "rounded.css", ROUNDED_CSS)
    notes = reference(tmp_path, "notes.txt", "header: blue")
    held, real = threading.Event(), look_import.read
    held.set()
    monkeypatch.setattr(look_import, "read", lambda path: held.wait(IMPORT_WAIT) and real(path))

    def do(window):
        showing(window)
        assert window.parentWidget() is win, window.parentWidget()
        assert window_buttons(window) == idle(True)
        assert not outlined_in(window)
        fits(window)

        picks(monkeypatch, two)
        press_import(window)
        question = asked(window)
        asks_which_of_two(question)
        assert window_buttons(window) == {IMPORT: (False, TIP.format("Taskloom")), RESET: (False, ""),
                                          SEND: (False, SEND_TIPS[1]), "beside": ["Importing the look of two.html…"]}
        answer(question, 1)
        window_ended(window, two.name)
        lines = report(shown_in(window))
        assert (lines[0], lines[-1]) == (imported_line("two.html", "table 2 of 2", "Taskloom"), WINDOW_UNDO), lines
        assert header_fill(window) == TEAM
        assert window_buttons(window) == idle(False)

        press_import(window)
        answer(asked(window), None)
        wait_for(lambda: window_buttons(window) == idle(False), IMPORT_WAIT, lambda: window_buttons(window))
        assert no_report(shown_in(window)) and header_fill(window) == TEAM, shown_in(window)

        picks(monkeypatch, rounded)
        press_import(window)
        window_ended(window, rounded.name)
        assert report(shown_in(window)) == [ROUNDED_SAID, "Not taken:", *ROUNDED_NOT_TAKEN, WINDOW_AS_IT_WAS]
        assert header_fill(window) == TEAM

        picks(monkeypatch, notes)
        press_import(window)
        window_ended(window, notes.name)
        assert report(shown_in(window)) == [NOT_A_LOOK_FILE, WINDOW_AS_IT_WAS], shown_in(window)

        click(one(buttons_reading(window, RESET), QAbstractButton))
        wait_for(lambda: header_fill(window) == HEADER_BG, QUICK, lambda: header_fill(window))
        assert window_buttons(window) == idle(True) and no_report(shown_in(window)), shown_in(window)

        click_cell(window, 0, 0)
        selects(window, SCOPES["header"], "a click on the header row")
        assert outlined_in(window), "the header row clicked shows no blue outline"
        type_in(in_more(window, "Font:", QComboBox), "<i>Arial</i>")
        choose(look_scope(window), SCOPES["body"])
        type_in(in_more(window, "Font:", QComboBox), "system-ui")
        refused = f"{NOT_RIGHT}: header: font: '<i>Arial</i>' {NOT_A_FONT}; body: font: 'system-ui' {NOT_A_FONT}"
        wait_for(lambda: refused in lines_of(shown_in(window)), QUICK, lambda: shown_in(window))
        assert not named_in(window, SAMPLE, QTextEdit), "the sample shows though the settings are refused"
        fits(window)
        finish(window, "OK")
        assert window.isVisible(), "OK closed the window on refused fonts"
        click(one(buttons_reading(window, RESET), QAbstractButton))
        showing(window)

        held.clear()
        picks(monkeypatch, rounded)
        press_import(window)
        QTimer.singleShot(300, held.set)
        finish(window, "OK")  # (it waits until the file is read)
        assert window.isVisible(), "OK closed the window though the import took nothing"
        assert report(shown_in(window)) == [ROUNDED_SAID, "Not taken:", *ROUNDED_NOT_TAKEN, WINDOW_AS_IT_WAS]
        finish(window, "Cancel")

    in_look_window(win, do, settings_button="Cancel")


@pytest.mark.invariant("TS-17")
def test_a_look_file_the_window_cannot_use_is_named_on_a_line_that_wraps_and_send_waits_for_a_saved_look(
        win, look_as_found):
    """A look file holding a value TS-6 refuses: the window says why on a line that wraps in the window, and Send to
    server… waits for OK and Save in Settings (there is no saved look to send)."""
    write_look(win.home.root, {"header": {"fill": "blue"}})

    def do(window):
        showing(window)
        assert [line for line in lines_of(shown_in(window)) if LOOK_FILE in line and "fill" in line], \
            shown_in(window)
        assert window_buttons(window)[SEND] == (False, SEND_TIPS[1])
        fits(window)
        finish(window, "Cancel")

    in_look_window(win, do, settings_button="Cancel")


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-12")
def test_cancel_while_the_table_look_window_imports_closes_it_and_the_read_ending_later_changes_nothing(
        win, qtbot, monkeypatch, tmp_path, look_as_found):
    """TS-12's import in the Table look window (TS-17): Cancel while the file's table is still being read closes the
    window; when the read ends, later, nothing more happens: no error, no window, no look saved."""
    started, held, real = threading.Event(), threading.Event(), look_import.look
    monkeypatch.setattr(look_import, "look",
                        lambda *a, **k: (started.set(), held.wait(IMPORT_WAIT))[1] and real(*a, **k))
    path = short_reference(tmp_path, "one-body-row")
    picks(monkeypatch, path)

    def do(window):
        showing(window)
        click(one(buttons_reading(window, IMPORT), QAbstractButton))
        wait_for(started.is_set, IMPORT_WAIT, lambda: f"the file's table is not being read:\n{shown_in(window)}")
        assert f"Importing the look of {path.name}…" in shown_in(window), shown_in(window)
        finish(window, "Cancel")

    in_look_window(win, do, settings_button="Cancel")
    qtbot.wait(300)  # (the window deleted, as after any answer)
    held.set()
    qtbot.wait(600)  # (the read ended: what waited for it has had its turn)
    assert not windows_titled(TITLE) and not win.message_boxes, (windows_titled(TITLE), win.message_boxes)
    assert not (win.home.root / LOOK_FILE).exists()


# --- TS-15: the totals rows in Properties' form and in the style bar -------------------------------------------------

TEAM_HEAD = "<i>team</i>"  # (a header text with a tag in it: a label not set to plain text shows it in italics)
TOTALS_NOTE = ("Each cell shows a metric of every row of the table (not only the rows shown), worked out from the "
               "values as the cells show them, or a text you type then Enter. Click a totals cell in the sample to "
               "style the totals rows.")
TWO_ROWS = [{"team": {"text": "Total"}, "runs": {"metric": "percentile", "p": 75}},
            {"runs": {"metric": "percentile", "p": 90}}]
TOTALS_CONFIG = {"columns": {**formats(runs=WHOLE, day=DAY), "team": {"header": TEAM_HEAD}},
                 "totals": {"line_above": False}, "totals_rows": TWO_ROWS}
EVERY_METRIC = [NOTHING, "Sum", "Average", "Median", "Minimum", "Maximum", "Range", "Count", "Count distinct",
                "Count empty", "Most common", "Standard deviation", "Variance", "Percentile", "Earliest", "Latest"]
NUMBER_FORMAT = "Number format"
SELECT_TOTALS = "Select the totals rows"


def first_runs(cell: dict | None) -> list:
    """TWO_ROWS with totals row 1's runs cell `cell` (None: none)."""
    return [{"team": {"text": "Total"}, **({"runs": cell} if cell is not None else {})}, TWO_ROWS[1]]


def held(tab, expected: list, what: str):
    """The flow's totals rows are `expected`, each number as written (a whole p is 76, not 76.0)."""
    wait_for(lambda: repr(totals_now(tab)) == repr(expected), QUICK,
             lambda: f"{what}: the flow holds {totals_now(tab)}")


def totals_tables(win) -> list[QTableWidget]:
    return [w for w in group(win, TOTALS).findChildren(QTableWidget) if visible(w)]


def percentile_box(win) -> QDoubleSpinBox:
    found = [w for w in bar(win).findChildren(QDoubleSpinBox) if w.accessibleName() == "Percentile" and visible(w)]
    assert len(found) == 1, f"the bar shows {len(found)} number boxes named 'Percentile', not 1"
    return found[0]


def shows_p(win, number: str):
    box = percentile_box(win)
    assert re.fullmatch(number.replace(".", "[.,]"), box.text()), f"Percentile's box shows {box.text()!r}, not {number}"


def bar_says(win) -> list[str]:
    return [plain(w) for w in bar(win).findChildren(QLabel) if visible(w)]


def press_up(win):
    QTest.keyClick(percentile_box(win), Qt.Key_Up)
    settle()


@pytest.mark.invariant("TS-15")
def test_the_totals_rows_form_and_bar_show_each_cell_its_percentile_and_the_line_as_the_flow_holds_them(
        win, qtbot, tmp_path):
    """TS-15, picture 15. Before a run (no columns known) the Totals rows group shows no table and Add a totals row
    adds an empty row. After a run: the columns head the form's lists as their headers read, with no scrolling; each
    list shows its cell; Line above them shows the flow's line_above: false, and ticked again it is unset; the note
    says what a cell shows. A click on a totals cell: the bar names the row and the column as its header reads;
    Percentile's box shows the number to two decimals, from 0 to 100; Up, or a number typed then Enter (not before),
    sets it, a whole number written whole; the list takes "percentile 12.5", "Percentile 100" and "Percentile 0";
    "Percentile 101" is a text; spaces clear the cell; Scope offers the cell's column. The Scope box names the column,
    or the columns, and gives them back after another scope, the totals rows offered while there are some; every
    totals row removed, the table goes and the right-click menu offers no totals rows. Before a run of a block that
    knows its columns (a Check Table's results), a
    cell's list offers every metric and shows its own (a percentile with no number written by hand: Percentile 90, as
    Percentile… in the list gives it)."""
    tab = opened(win, flow(tmp_path / "flow.yaml", EDITOR_CODE, TOTALS_CONFIG))
    try:
        assert not totals_tables(win), "the totals table shows before a run, with no columns known"
        click(button(group(win, TOTALS), "Add a totals row"))
        held(tab, [*TWO_ROWS, {}], "Add a totals row before a run")
        click(button(group(win, TOTALS), "Remove the last"))
        held(tab, TWO_ROWS, "Remove the last")

        run_now(win, qtbot, tab)
        select_only(tab, "stylize")
        wait_for_grid(win, lambda g: len(g) == 6, "the sample shows no table with two totals rows")
        view = one(totals_tables(win), QTableWidget)
        assert view.verticalScrollBar().maximum() == 0, "the totals table scrolls"
        assert [view.horizontalHeaderItem(c).text() for c in range(view.columnCount())] == [TEAM_HEAD, "runs", "day"]
        assert [[in_form(win, k, h).currentText() for h in (TEAM_HEAD, "runs", "day")] for k in (1, 2)] == [
            ["Total", "Percentile 75", NOTHING], [NOTHING, "Percentile 90", NOTHING]]
        assert TOTALS_NOTE in [plain(w) for w in group(win, TOTALS).findChildren(QLabel) if visible(w)]
        line = one(group(win, TOTALS).findChildren(QCheckBox), QCheckBox, "Line above them")
        assert not line.isChecked(), "Line above them is ticked on line_above: false"
        click(line)
        wait_for(lambda: "line_above" not in (config_of(tab).get("totals") or {}), QUICK,
                 lambda: f"Line above them ticked: the totals look is {config_of(tab).get('totals')}")

        click_sample(win, on_text("runs", 4))
        bar_selects(win, TOTALS_SCOPE, "a click on totals row 1's runs cell")
        assert "Totals row 1, runs:" in bar_says(win), bar_says(win)
        assert percentile_box(win).value() == 75
        shows_p(win, "75.00")
        press_up(win)
        held(tab, first_runs({"metric": "percentile", "p": 76}), "Up in Percentile's box")
        box = percentile_box(win)
        box.setFocus()
        box.selectAll()
        QTest.keyClicks(box, "60")
        settle()
        held(tab, first_runs({"metric": "percentile", "p": 76}), "60 typed in Percentile's box, before Enter")
        QTest.keyClick(box, Qt.Key_Return)
        settle()
        held(tab, first_runs({"metric": "percentile", "p": 60}), "60 typed in Percentile's box, then Enter")

        type_in(bar_list(win, 1, "runs"), "percentile 12.5")
        held(tab, first_runs({"metric": "percentile", "p": 12.5}), "percentile 12.5 typed in the list")
        shows_p(win, "12.50")
        press_up(win)
        held(tab, first_runs({"metric": "percentile", "p": 13.5}), "Up from 12.5")
        type_in(bar_list(win, 1, "runs"), "Percentile 100")
        held(tab, first_runs({"metric": "percentile", "p": 100}), "Percentile 100 typed in the list")
        shows_p(win, "100.00")
        press_up(win)
        held(tab, first_runs({"metric": "percentile", "p": 100}), "Up at 100")
        type_in(bar_list(win, 1, "runs"), "Percentile 0")
        held(tab, first_runs({"metric": "percentile", "p": 0}), "Percentile 0 typed in the list")
        shows_p(win, "0.00")
        type_in(bar_list(win, 1, "runs"), "Percentile 101")
        held(tab, first_runs({"text": "Percentile 101"}), "Percentile 101 typed in the list")
        type_in(bar_list(win, 1, "runs"), "   ")
        held(tab, first_runs(None), "spaces typed in the list")

        click_sample(win, on_text("runs", 5))
        assert "Totals row 2, runs:" in bar_says(win), bar_says(win)
        shows_p(win, "90.00")
        click_sample(win, on_text(TEAM_HEAD, 4))
        assert f"Totals row 1, {TEAM_HEAD}:" in bar_says(win), bar_says(win)
        choose(scope_box(win), f"Column: {TEAM_HEAD}")
        bar_selects(win, [TEAM_HEAD], "Scope's column chosen after a click on a totals cell")

        click_sample(win, on_text("runs", 1))
        assert scope_box(win).currentText() == "Column: runs"
        click_sample(win, on_text(TEAM_HEAD, 1), Qt.ControlModifier)
        both = f"2 columns: runs, {TEAM_HEAD}"
        assert scope_box(win).currentText() == both
        set_scope(win, "The header row")
        choose(scope_box(win), both)
        assert scope_box(win).currentText() == both
        scopes = scope_box(win)
        assert scopes.model().item(scopes.findText(TOTALS_SCOPE)).isEnabled(), "Scope's totals rows are greyed out"
        in_bar(win, QComboBox, NUMBER_FORMAT)

        click(button(group(win, TOTALS), "Remove the last"))
        click(button(group(win, TOTALS), "Remove the last"))
        held(tab, [], "every totals row removed")
        assert not totals_tables(win), "the totals table shows with no totals rows"
        assert SELECT_TOTALS not in right_click(win, qtbot, on_text("runs", 1)), "the menu offers no totals rows"

        checks = {"totals_rows": [{"check": {"metric": "percentile"}, "rows": {"metric": "sum"}}]}
        opened(win, flow(tmp_path / "checks.yaml", table_code({"n": [1, 2, 3]}), checks, after_checks=True))
        assert offered(in_form(win, 1, "rows")) == EVERY_METRIC
        assert [in_form(win, 1, h).currentText() for h in ("check", "rows")] == ["Percentile 90", "Sum"]
    finally:
        clean(win)


TEAM_RUNS = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315]})
TWO_TOTALS = {"totals_rows": [{"team": {"text": "Total"}, "runs": {"metric": "sum"}}, {"runs": {"metric": "maximum"}}]}


def rows_between(win, top_row: int, bottom_row: int, what: str):
    """Wait until the sample's blue outline runs from between row top_row - 1 and row top_row (0: the header row) to
    between row bottom_row and the next row, or the table's end: around those rows and no other."""
    view, table = sample(win), sample_table(win)

    def edges(r: int) -> tuple[int, int]:  # (row r's text: its top, its bottom)
        first, last = text_span(view, table, r, column_of(table, "runs"))
        return first.top(), last.bottom()

    def around() -> bool:
        box = blue_box(win)
        if box is None:
            return False
        above = edges(top_row - 1)[1] if top_row else -1
        below = edges(bottom_row + 1)[0] if bottom_row + 1 < table.rows() else view.viewport().height() + 1
        return above <= box[1] < edges(top_row)[0] and edges(bottom_row)[1] < box[3] <= below

    wait_for(around, QUICK, lambda: f"{what}: the outline is {blue_box(win)}; the rows' texts "
                                    f"{[edges(r) for r in range(table.rows())]}")


@pytest.mark.invariant("TS-15")
def test_the_totals_rows_outline_and_clicks_on_a_totals_cell_reach_the_totals_rows_only(win, qtbot, tmp_path):
    """TS-15, picture 15: "Click a totals cell in the sample to style the totals rows", and the sample outlines what
    is selected. Three body rows and two totals rows: a click on a totals cell outlines both totals rows and none of
    the body's; The body outlines the body and neither totals row; a right-click on a body cell offers Select the
    totals rows; one on a totals cell selects the totals rows and opens no column's menu. One body row and a totals
    row: a click on the totals cell selects the totals rows (the bar shows its list) and outlines that row."""
    try:
        ran(win, qtbot, tmp_path, TEAM_RUNS, TWO_TOTALS)
        assert sample_table(win).rows() == 6, "the test's data: a header row, three body rows, two totals rows"
        click_sample(win, on_text("runs", 4))
        bar_selects(win, TOTALS_SCOPE, "a click on a totals cell")
        rows_between(win, 4, 5, "the totals rows selected")
        set_scope(win, "The body")
        rows_between(win, 1, 3, "the body selected")
        assert SELECT_TOTALS in right_click(win, qtbot, on_text("runs", 2)), "the menu offers no totals rows"
        listed = right_click(win, qtbot, on_text("runs", 5))
        assert ADD_RULE not in listed, f"a right-click on a totals cell opened a column's menu: {listed}"
        bar_selects(win, TOTALS_SCOPE, "a right-click on a totals cell")
    finally:
        clean(win)
    try:
        ran(win, qtbot, tmp_path, table_code({"team": ["Ingest"], "runs": [1240]}),
            {"totals_rows": [{"runs": {"metric": "sum"}}]}, name="one.yaml")
        assert sample_table(win).rows() == 3, "the test's data: a header row, one body row, one totals row"
        click_sample(win, on_text("runs", 2))
        bar_selects(win, TOTALS_SCOPE, "a click on the totals cell under one body row")
        assert "Totals row 1, runs:" in bar_says(win), bar_says(win)
        rows_between(win, 2, 2, "the totals row under one body row selected")
    finally:
        clean(win)


@pytest.mark.invariant("TS-15")
def test_a_percentile_written_by_hand_without_its_number_shows_90_in_the_bar_after_undo(
        win, qtbot, monkeypatch, tmp_path):
    """TS-15 with a flow file changed by hand: run with runs' totals cell a sum, the file then changed to a percentile
    with no number (Validate refuses it, so the flow cannot run again), the flow opened and the run's state loaded on
    today's flow (Run history). The form's list reads Percentile 90, as Percentile… in the list gives it. Sum picked
    in the list, a click on the cell in the sample, then Undo: the flow holds the cell as typed again, and the bar
    shows Percentile's box at 90."""
    path = flow(tmp_path / "flow.yaml", TEAM_RUNS, {"totals_rows": [{"runs": {"metric": "sum"}}]})
    tab = opened(win, path, select=None)
    run_now(win, qtbot, tab)
    first = tab.runs[-1].run_id
    clean(win)
    assert win.close_tab(tab)
    by_hand = [{"runs": {"metric": "percentile"}}]
    flow(path, TEAM_RUNS, {"totals_rows": by_hand})
    tab = opened(win, path, select=None)
    load_state(win, qtbot, first, TODAY, monkeypatch)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: in_form(win, 1, "runs").currentText() == "Percentile 90", QUICK,
                 lambda: f"the form's list for runs reads {in_form(win, 1, 'runs').currentText()!r}")
        choose(in_form(win, 1, "runs"), "Sum")
        wait_for(lambda: config_of(tab).get("totals_rows") == [{"runs": {"metric": "sum"}}], QUICK,
                 lambda: f"Sum picked: {config_of(tab)}")
        wait_for(lambda: len(grid(win)) == 5, QUICK, lambda: f"the sample: {grid(win)}")
        click_sample(win, on_text("runs", 4))
        bar_selects(win, TOTALS_SCOPE, "a click on totals row 1's runs cell")
        menu(win, "Undo").trigger()
        wait_for(lambda: config_of(tab).get("totals_rows") == by_hand, QUICK, lambda: f"Undo: {config_of(tab)}")
        settle()  # (Properties built again a turn later)
        assert percentile_box(win).value() == 90, f"Percentile's box shows {percentile_box(win).value()}"
    finally:
        clean(win)


@pytest.mark.invariant("TS-15")
@pytest.mark.invariant("TS-11")
def test_the_totals_rows_picked_in_the_scope_box_are_styled_with_no_totals_cell_named(win, qtbot, tmp_path):
    """TS-11 and TS-15: a click on a body cell of runs selects the column; The totals rows picked in the Scope box,
    the bar styles the totals rows and names no totals cell (no cell's list, no Percentile box); a click on the
    totals cell then names it."""
    config = {"totals_rows": [{"runs": {"metric": "percentile", "p": 50}}]}
    tab = opened(win, flow(tmp_path / "flow.yaml", TEAM_RUNS, config), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: len(grid(win)) == 5, QUICK, lambda: f"the sample: {grid(win)}")
        click_sample(win, on_text("runs", 1))
        bar_selects(win, ["runs"], "a click on a body cell of runs")
        choose(scope_box(win), TOTALS_SCOPE)
        bar_selects(win, TOTALS_SCOPE, "The totals rows picked in the Scope box")
        assert not [line for line in bar_says(win) if line.startswith("Totals row")], bar_says(win)
        assert not [w for w in bar(win).findChildren(QDoubleSpinBox) if visible(w)], "a Percentile box shows"
        click_sample(win, on_text("runs", 4))
        bar_selects(win, TOTALS_SCOPE, "a click on totals row 1's runs cell")
        assert "Totals row 1, runs:" in bar_says(win), bar_says(win)
    finally:
        clean(win)


@pytest.mark.invariant("TS-15")
def test_totals_rows_typed_by_hand_as_something_else_or_a_metric_the_column_lacks_leave_the_editor_working(
        win, qtbot, tmp_path):
    """TS-15 with a flow file typed by hand. Totals rows written as something else (a row that is a text, a cell that
    is a text: Validate refuses them) open in the form as rows with nothing in those places: 2 rows, row 2's check
    "Total". A sum of a text column (team; Validate cannot know its kind before the run): after Run now the sample
    shows the table's rows, and the line under it says what the run says."""
    junk = {"totals_rows": ["Total", {"rows": "sum", "check": {"text": "Total"}}]}
    opened(win, flow(tmp_path / "junk.yaml", TEAM_RUNS, junk, after_checks=True))
    try:
        view = one([v for v in group(win, TOTALS).findChildren(QTableWidget) if visible(v)], QTableWidget)
        cells = [[view.cellWidget(r, c).currentText() for c in range(view.columnCount())]
                 for r in range(view.rowCount())]
        assert cells == [[NOTHING] * 4, ["Total", NOTHING, NOTHING, NOTHING]], cells
    finally:
        clean(win)

    tab = opened(win, flow(tmp_path / "text-sum.yaml", TEAM_RUNS, {"totals_rows": [{"team": {"metric": "sum"}}]}),
                 select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: grid(win)[1:] == [["Ingest", "1,240"], ["Billing", "860"], ["Search", "2,315"]], QUICK,
                 lambda: f"the sample: {grid(win)}")
        assert "Totals rows: row 1, team: sum is not a metric of a text column" in said(win), said(win)
    finally:
        clean(win)


# --- TS-16: a colour scale in the Rules list and the rule's editor ----------------------------------------------------

SCALE_KIND = "Colour scale"
OWN = "#123456"  # (a colour of the user's own: its button reads its #rrggbb)
RED_WRITTEN = "#F8696B"  # (Excel's red as a flow file may write it, in capitals)
GREY = "#808080"  # (the strip's frame)
SCALE_NOTE = ("Each cell of Runs gets a fill blended between the colours by its number as shown; below the lowest it "
              "takes the lowest colour, above the highest the highest; an empty cell gets none. Lowest, median and "
              "highest are of the rows the table shows. A rule lower in the list wins over its fill.")
SHARES = {"Team": TEAMS, "Runs": [1240, 860, 2315.5, 97, 512, 410, 12], "Hours": [3, 5, 8, 1, 2, 4, 6]}
SHARE_RULES = [scale("Runs", [RED_WRITTEN, Y, OWN], low=100),
               {"columns": ["Runs", "Hours"], "kind": "above", "a": 1000, "fill": MARK}]
SHARE_CONFIG = {**NO_STRIPES, "first_rows": 3, "columns": {"Runs": {"number": {"format": "number", "decimals": 1}}},
                "rules": SHARE_RULES}


def icon_of(win, i: int):
    """Rule i's swatch in the Rules list, as the list draws it (14 by 14)."""
    view = rules_list(win)
    return view.model().data(view.model().index(i, 0), Qt.DecorationRole).pixmap(14, 14).toImage()


def nearest(image, x: int, y: int, colours: list[str]) -> str:
    """Which of `colours` the pixel at x, y is nearest to."""
    got = image.pixelColor(x, y)
    rgb = (got.red(), got.green(), got.blue())
    return min(colours, key=lambda c: sum(abs(a - int(c[k:k + 2], 16)) for a, k in zip(rgb, (1, 3, 5))))


def radios(box) -> dict:
    return {r.text(): r.isChecked() for r in row(box, "Colours:") if isinstance(r, QRadioButton)}


def strip_of(box) -> QLabel:
    """The scale's colours as a strip, under its rows."""
    return one([w for w in box.findChildren(QLabel) if not w.pixmap().isNull() and visible(w)], QLabel)


def note_of(box) -> QLabel:
    return one([w for w in box.findChildren(QLabel) if plain(w).startswith("Each cell of") and visible(w)], QLabel)


def left_of(widget, box) -> int:
    return widget.mapTo(box, QPoint(0, 0)).x()


def unlabelled(box, widget) -> bool:
    """The widget's row in the rule's form has no label text."""
    label = box.layout().labelForField(widget) if isinstance(box.layout(), QFormLayout) else None
    return label is None or plain(label) == ""


def kinds_of(win) -> QComboBox:
    return one(row(rule_box(win), "When it is:"), QComboBox)


@pytest.mark.invariant("TS-16")
def test_a_scale_before_a_run_and_one_typed_without_colours_or_a_column_show_in_the_rules_list_and_form(
        win, qtbot, tmp_path):
    """TS-16 before a run. Rule 1, typed by hand, is a colour scale with neither colours nor a column (Validate
    refuses it); rule 2 a scale of red and green on Runs. The Rules list shows rule 1 changing nothing ("→ no change
    yet") with no colours in its swatch, and rule 2 "→ fill blended" (no numbers before a run) with a red to green
    strip as its swatch. Rule 1 opens with Excel's three colours to start from (3 picked; Soft red, Soft yellow, Soft
    green) and its note names no column. Rule 2 opens with "Colour scale" offered (the column's kind is not known before
    a run), 2 picked and not 3, its lowest from the data with an empty box; "a number" then starts at 0."""
    rules = [{"columns": [], "kind": "colour_scale"}, scale("Runs", [R, G])]
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"Team": TEAMS, "Runs": [3, 1, 2, 5, 4, 7, 6]}),
                           {**NO_STRIPES, "rules": rules}), select=None)
    select_only(tab, "stylize")
    try:
        items = rule_items(win)
        assert items[0].endswith("→ no change yet") and items[1].endswith("→ fill blended"), items
        assert icon_of(win, 0).pixelColor(7, 7).alpha() == 0, icon_of(win, 0).pixelColor(7, 7).name()
        strip = icon_of(win, 1)
        assert [nearest(strip, x, 7, [R, G]) for x in (1, 12)] == [R, G], [strip.pixelColor(x, 7).name()
                                                                           for x in range(14)]

        box = open_rule(win, 0)
        assert radios(box) == {"2": False, "3": True}, radios(box)
        assert [place(win, label)[0].text() for label in ("Lowest:", "Middle:", "Highest:")] == [
            "Soft red", "Soft yellow", "Soft green"]
        assert re.fullmatch(r"Each cell of\s+gets a fill blended .*", plain(note_of(box))), plain(note_of(box))

        box = open_rule(win, 1)
        assert kind_offered(kinds_of(win), SCALE_KIND), "Colour scale is not offered before a run"
        assert radios(box) == {"2": True, "3": False}, radios(box)
        _, at, number = place(win, "Lowest:")
        assert (at.currentText(), number.text(), number.isEnabled()) == ("the lowest value", "", False), (
            at.currentText(), number.text(), number.isEnabled())
        choose(at, "a number")
        assert config_of(tab)["rules"][1].get("low") == 0, config_of(tab)["rules"][1]
        assert place(win, "Lowest:")[2].text() == "0", place(win, "Lowest:")[2].text()
    finally:
        clean(win)


@pytest.mark.invariant("TS-16")
def test_a_scale_after_a_run_shows_its_colours_numbers_strip_and_note_and_keeps_them_as_the_kind_changes(
        win, qtbot, tmp_path):
    """TS-16 after a run, with "only the first 3 rows" (Runs 1240, 860, 2315.5 of 7) at 1 decimal. Rule 1 is a scale of
    Excel's red (written #F8696B), yellow and a colour of the user's own, its lowest typed 100; rule 2 "above 1000"
    on Runs and Hours, filling MARK. The sample fills Runs as an engine run's Html (860 blended between the 3 rows'
    ends, 1240 and 2315.5 MARK: the lower rule wins). The Rules list: rule 1 "fill blended: typed 100.0, median
    1,240.0, highest 2,315.5" (of the 3 rows, in the column's format) with its colours as a strip; rule 2 MARK. Rule
    1 open: 3 picked; the buttons Soft red (its tooltip 'Lowest colour: #F8696B', its swatch that red), Soft yellow,
    #123456; the lowest "a number" with 100 in its box, the middle and highest from the data, their boxes showing
    1,240.0 and 2,315.5 and greyed out; the sentence wraps; the strip red to yellow to #123456 in a grey frame of 1 px,
    under the buttons with no label; the note naming Runs. "a number" for the middle shows 1240 (a whole number), for
    the highest 2315.5: each reads typed. A font Validate refuses typed in Table settings leaves the item with no
    numbers; a font from the list, they are back. 2 colours drop the middle; "Colour scale" picked again keeps the
    colours; "is empty" drops them. Rule 2 made a scale keeps Runs only."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SHARES), SHARE_CONFIG), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: rule_items(win)[0].endswith("→ fill blended: typed 100.0, median 1,240.0, highest 2,315.5"),
                 QUICK, lambda: rule_items(win))
        email = fills_of(read(engine_html(win, tmp_path / "flow.yaml")).column("Runs"))
        assert fills(win, "Runs") == email and email[0] == email[2] == MARK, (fills(win, "Runs"), email)
        swatch = icon_of(win, 0)
        assert [nearest(swatch, x, 7, [R, Y, OWN]) for x in (1, 7, 12)] == [R, Y, OWN], [
            swatch.pixelColor(x, 7).name() for x in range(14)]
        assert icon_of(win, 1).pixelColor(7, 7).name() == MARK, icon_of(win, 1).pixelColor(7, 7).name()

        box = open_rule(win, 0)
        assert radios(box) == {"2": False, "3": True}, radios(box)
        low, middle, high = (place(win, label) for label in ("Lowest:", "Middle:", "Highest:"))
        assert [low[0].text(), middle[0].text(), high[0].text()] == ["Soft red", "Soft yellow", OWN], (
            low[0].text(), middle[0].text(), high[0].text())
        assert low[0].toolTip() == f"Lowest colour: {RED_WRITTEN}", low[0].toolTip()
        assert low[0].icon().pixmap(14, 14).toImage().pixelColor(7, 7).name() == R
        assert [(at.currentText(), number.text(), number.isEnabled()) for _, at, number in (low, middle, high)] == [
            ("a number", "100", True), ("the median", "1,240.0", False), ("the highest value", "2,315.5", False)]
        assert one(row(box, "Reads:"), QLabel).wordWrap(), "the sentence does not wrap"
        strip = strip_of(box).pixmap().toImage()
        width, height = strip.width(), strip.height()
        assert [nearest(strip, x, 7, [R, Y, OWN]) for x in (2, width // 2, width - 3)] == [R, Y, OWN], [
            strip.pixelColor(x, 7).name() for x in (2, width // 2, width - 3)]
        frame = ((0, 7), (width // 2, 0), (width - 1, 7), (width // 2, height - 1))
        inside = ((1, 7), (width // 2, 1), (width - 2, 7), (width // 2, height - 2))
        assert {strip.pixelColor(x, y).name() for x, y in frame} == {GREY}, "the strip's frame is not grey 1 px"
        assert GREY not in {strip.pixelColor(x, y).name() for x, y in inside}, "the strip's frame is not 1 px"
        assert left_of(strip_of(box), box) == left_of(low[0], box) == left_of(note_of(box), box), (
            "the strip and the note are not under the colour buttons")
        assert unlabelled(box, strip_of(box)) and unlabelled(box, note_of(box))
        assert plain(note_of(box)) == SCALE_NOTE, plain(note_of(box))

        choose(place(win, "Middle:")[1], "a number")
        choose(place(win, "Highest:")[1], "a number")
        assert [place(win, label)[2].text() for label in ("Middle:", "Highest:")] == ["1240", "2315.5"]
        assert (written(config_of(tab)["rules"][0])) == scale("Runs", [RED_WRITTEN, Y, OWN], low=100, mid=1240,
                                                              high=2315.5), config_of(tab)["rules"][0]

        typed = "→ fill blended: typed 100.0, typed 1,240.0, typed 2,315.5"
        wait_for(lambda: rule_items(win)[0].endswith(typed), QUICK, lambda: rule_items(win))
        type_in(one(row(group(win, "Table settings"), "Font:"), QComboBox), "system-ui")
        wait_for(lambda: rule_items(win)[0].endswith("→ fill blended"), QUICK, lambda: rule_items(win))
        type_in(one(row(group(win, "Table settings"), "Font:"), QComboBox), "Arial")
        wait_for(lambda: rule_items(win)[0].endswith(typed), QUICK, lambda: rule_items(win))

        click(one(row(rule_box(win), "Colours:"), QRadioButton, "2"))
        assert written(config_of(tab)["rules"][0]) == scale("Runs", [RED_WRITTEN, OWN], low=100, high=2315.5), (
            config_of(tab)["rules"][0])
        choose(kinds_of(win), SCALE_KIND)
        assert config_of(tab)["rules"][0]["colours"] == [RED_WRITTEN, OWN], config_of(tab)["rules"][0]
        choose(kinds_of(win), "Is empty")
        assert written(config_of(tab)["rules"][0]) == {"columns": ["Runs"], "kind": "is_empty"}, (
            config_of(tab)["rules"][0])

        open_rule(win, 1)
        choose(kinds_of(win), SCALE_KIND)
        assert config_of(tab)["rules"][1]["columns"] == ["Runs"], config_of(tab)["rules"][1]
    finally:
        clean(win)


# --- TS-17 in Properties: what a Table Stylizer leaves unset is the Table look in Settings ----------------------------

LOOK_HEADER, LOOK_INK, LOOK_LINE, LOOK_STRIPE = "#7030a0", "#2f2f2f", "#5b9bd5", "#e2efda"
SETTINGS_LOOK = {"table": {"color": LOOK_INK, "border": {"width": 1, "style": "solid", "color": LOOK_LINE}},
                 "header": {"fill": LOOK_HEADER}, "stripes": {"fill": LOOK_STRIPE}}


def tip_of(win, label: str, text: str) -> str:
    """The tooltip of the button `text` in Table settings' row `label` (a colour button's: its name and colour)."""
    return one(row(group(win, "Table settings"), label), QAbstractButton, text).toolTip()


@pytest.mark.invariant("TS-17")
def test_properties_shows_and_writes_what_the_stylizer_leaves_unset_as_the_table_look_in_settings(
        win, qtbot, tmp_path):
    """TS-17 (the Table look in Settings is the look of whatever a Table Stylizer leaves unset), in Properties: the
    look sets the whole table's text colour and border, the header row's fill and the stripes. Before a run (the block
    before names its columns), the sample's header row has the look's fill, and Table settings show the look's header
    fill, its text colour for the header's text (the header row sets none) and its stripes' fill. The border's width
    set to 2 writes the border whole, its colour the look's. After a run the sample's header row and second body row
    have the look's fills. With a look file Validate refuses, Properties shows Taskloom's own look."""
    home = win.home.root
    write_look(home, SETTINGS_LOOK)
    tab = opened(win, flow(tmp_path / "flow.yaml", TEAM_RUNS, after_checks=True))
    try:
        wait_for(lambda: grid(win) and fill_of(sample_table(win), 0, 0) == LOOK_HEADER, QUICK,
                 lambda: f"the header row before a run: {grid(win)}")
        assert [tip_of(win, "Header row:", "Fill"), tip_of(win, "Header row:", "Text"),
                tip_of(win, "Rows:", "Fill")] == [f"Fill: {LOOK_HEADER}", f"Text: {LOOK_INK}",
                                                  f"Stripes' fill: {LOOK_STRIPE}"]
        enter(one(row(group(win, "Table settings"), "Borders:"), QSpinBox), 2)
        assert config_of(tab)["table"]["border"] == {"width": 2, "style": "solid", "color": LOOK_LINE}, (
            config_of(tab))
    finally:
        clean(win)

    tab = opened(win, flow(tmp_path / "ran.yaml", TEAM_RUNS), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    try:
        wait_for(lambda: len(grid(win)) == 4, QUICK, lambda: f"the sample after the run: {grid(win)}")
        table = sample_table(win)
        assert [fill_of(table, 0, 0), fill_of(table, 2, 0)] == [LOOK_HEADER, LOOK_STRIPE], (
            [fill_of(table, r, 0) for r in range(4)])

        write_look(home, {"header": {"fill": "nonsense"}})
        select_only(tab, "data")
        select_only(tab, "stylize")
        assert tip_of(win, "Header row:", "Fill") == f"Fill: {HEADER_BG}", tip_of(win, "Header row:", "Fill")
    finally:
        clean(win)
