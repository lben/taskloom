"""The Parameters panel as you read and use it (docs/promises/everyday-fixes.yaml, FX-8): each row whole, right or
written wrongly in the file; what a change does to it, to the others and to the file; and what is said under the table,
word for word. Of what you type, the grey text and the Preview say what is wrong; the red text is for the file."""
import datetime as dt

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QDate, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_everyday_mutants_params_said import FIRST, NO_TYPE, opened, said  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, param_rows, saved, settle  # noqa: E402

MONDAY = QDate(2026, 3, 9)
SKIPS = "Business-day functions skip its weekends and holidays."
THREE = "params:\n  rows: {type: int, value: 7}\n  region: {type: text, value: west}\n  size: {type: int, value: 9}\n"


def type_into(win, row: int, column: int, text: str):
    """You type `text` into a cell of the panel's table."""
    win.parameters.table.item(row, column).setText(text)
    settle()


@pytest.mark.invariant("FX-8")
def test_each_parameter_is_a_row_with_its_type_kind_value_and_preview_and_a_change_leaves_the_others_as_written(
        win, tmp_path):
    """A flow with a parameter of each type, two of them expressions, looked at as of a Monday. Each row has what the
    file has, and in green the value it gives. You change one value and save: the file has it, and the others as they
    were written: a number is still a number, a date a date."""
    tab = opened(win, tmp_path, "params:\n  folder: {type: text, value: inbox}\n  rows: {type: int, value: 7}\n"
                                "  rate: {type: float, value: 0.25}\n  late: {type: bool, value: false}\n"
                                "  since: {type: date, value: 2026-01-31}\n"
                                "  at: {type: datetime, value: 2026-01-31 08:30:00}\n"
                                "  regions: {type: list, value: [north, south]}\n"
                                "  day: {type: date, expr: today() - days(1)}\n  total: {type: int, expr: rows * 2}\n")
    win.parameters.as_of.setDate(MONDAY)

    assert param_rows(win) == [
        ("folder", "text", "value", "inbox", "inbox"), ("rows", "int", "value", "7", "7"),
        ("rate", "float", "value", "0.25", "0.25"), ("late", "bool", "value", "False", "False"),
        ("since", "date", "value", "2026-01-31", "2026-01-31 (Sat)"),
        ("at", "datetime", "value", "2026-01-31 08:30:00", "2026-01-31 08:30:00 (Sat)"),
        ("regions", "list", "value", "north, south", "north, south"),
        ("day", "date", "expression", "today() - days(1)", "2026-03-08 (Sun)"),
        ("total", "int", "expression", "rows * 2", "14")]
    for row in range(9):
        colour = win.parameters.table.item(row, 4).foreground().color()
        assert colour.green() > max(colour.red(), colour.blue()) + 50, (row, colour.name())
    assert said(win) == "" and win.parameters.note.text() == f"Calendar: weekends only. {SKIPS}"
    assert [b.toolTip() for b in (win.parameters.add_button, win.parameters.remove_button)] == ["", ""]

    type_into(win, 0, 3, "outbox")
    assert win.save(tab)

    assert saved(tab.doc.path)["params"] == {
        "folder": {"type": "text", "value": "outbox"}, "rows": {"type": "int", "value": 7},
        "rate": {"type": "float", "value": 0.25}, "late": {"type": "bool", "value": False},
        "since": {"type": "date", "value": dt.date(2026, 1, 31)},
        "at": {"type": "datetime", "value": dt.datetime(2026, 1, 31, 8, 30)},
        "regions": {"type": "list", "value": ["north", "south"]}, "day": {"type": "date", "expr": "today() - days(1)"},
        "total": {"type": "int", "expr": "rows * 2"}}


@pytest.mark.invariant("FX-8")
def test_a_parameter_written_wrongly_is_a_row_with_what_the_file_has_and_can_be_removed(win, tmp_path):
    """Beside a right one, five written wrongly. The row of each has its name and what the file has after it, on one
    line and as you wrote it (its order, its accents), in the letters of the other values; no type and no kind; and
    where to read what is wrong. Each cell says the same when you hover it, for one longer than its column. You click
    one and press Remove: it is gone, and the file has the others as they were."""
    regions = ", ".join(f"region_{n}" for n in range(12))  # over 80 characters
    tab = opened(win, tmp_path, "params:\n  folder: {type: text, value: inbox}\n  rows: 7\n  empty:\n"
                                f"  region: Málaga ✓\n  size: {{value: 7, kind: int}}\n  regions: [{regions}]\n")
    table = win.parameters.table
    see = "written wrongly: see below"

    cells = [[table.item(row, column) for column in range(5)] for row in range(1, 6)]
    rows = [[cell.text() for cell in row] for row in cells]
    assert rows == [["rows", "", "", "7", see], ["empty", "", "", "", see], ["region", "", "", "Málaga ✓", see],
                    ["size", "", "", "{value: 7, kind: int}", see], ["regions", "", "", f"[{regions}]", see]]
    assert [[cell.toolTip() for cell in row] for row in cells] == rows
    assert {row[3].font().family() for row in cells} == {table.item(0, 3).font().family()}
    colour = cells[0][4].foreground().color()
    assert colour.red() > max(colour.green(), colour.blue()) + 50, colour.name()
    before = saved(tab.doc.path)["params"]

    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, table.visualItemRect(cells[0][0]).center())
    win.parameters.remove_button.click()
    settle()
    assert win.save(tab)

    del before["rows"]
    assert saved(tab.doc.path)["params"] == before
    assert [table.item(row, 0).text() for row in range(table.rowCount())] == list(before)


@pytest.mark.invariant("FX-8")
def test_with_no_parameters_that_can_be_shown_add_and_remove_say_why_they_are_off(win, tmp_path):
    """The file has a list under `params:`. Add and Remove are off, and hovering one says why."""
    opened(win, tmp_path, "params: [rows, folder]\n")
    for button in (win.parameters.add_button, win.parameters.remove_button):
        assert not button.isEnabled()
        assert button.toolTip() == "Off, so that nothing the file holds under params: is lost: see below"
    assert win.parameters.table.rowCount() == 0


@pytest.mark.invariant("FX-8")
def test_a_parameter_renamed_as_another_keeps_its_name_and_the_panel_says_why(win, tmp_path):
    """Three parameters. You give the second the name of the first: it keeps its own name, the panel says once which
    name is taken, and the flow is as it was, with nothing to save. The third then takes a new name."""
    tab = opened(win, tmp_path, THREE)
    before = param_rows(win)

    type_into(win, 1, 0, "rows")

    assert win.parameters.note.text() == f"'rows' is the name of another parameter\nCalendar: weekends only. {SKIPS}"
    assert param_rows(win) == before and not tab.doc.dirty
    type_into(win, 2, 0, "pages")
    assert list(tab.doc.data["params"]) == ["rows", "region", "pages"]
    assert win.parameters.note.text() == f"Calendar: weekends only. {SKIPS}"
    clean(win)


@pytest.mark.invariant("FX-8")
def test_what_you_type_wrongly_is_said_by_the_grey_text_and_the_preview_not_as_what_the_file_has(win, tmp_path):
    """You type a value that is no number, and a name with a space. The Preview says what is wrong with the value and
    the grey text what is with the name; nothing is said in red under the table: the file has none of it. Undo gives
    back each: the panel shows the name and the value that were there."""
    tab = opened(win, tmp_path, THREE)
    before = param_rows(win)

    type_into(win, 0, 3, "lots")

    assert param_rows(win)[0][3:] == ("lots", "invalid literal for int() with base 10: 'lots'")
    assert said(win) == "" and win.parameters.note.text() == f"Calendar: weekends only. {SKIPS}"
    type_into(win, 1, 0, "my region")
    assert said(win) == "" and win.parameters.note.text() == (
        f"'my region' is not a valid, unique name (letters, digits and _)\nCalendar: weekends only. {SKIPS}")
    menu(win, "Undo").trigger()
    settle()
    assert [row[0] for row in param_rows(win)] == ["rows", "region", "size"]
    menu(win, "Undo").trigger()
    settle()
    assert param_rows(win) == before and tab.doc.data["params"]["rows"] == {"type": "int", "value": 7}
    clean(win)


@pytest.mark.invariant("FX-8")
def test_the_preview_uses_the_flows_calendar_and_one_of_yours_that_an_expression_names(win, tmp_path):
    """Your calendar shop works on Saturdays. The flow has the calendar US; one expression takes the next business day,
    another the next of shop. As of a Friday one is Monday, the other Saturday, and the panel says which calendar the
    flow has."""
    win.home.calendars_dir.mkdir(parents=True, exist_ok=True)
    (win.home.calendars_dir / "shop.yaml").write_text("weekend: [sun]\n", encoding="utf-8")
    opened(win, tmp_path, 'calendar: US\nparams:\n  next: {type: date, expr: next_business_day(today())}\n'
                          "  open: {type: date, expr: 'next_business_day(today(), \"shop\")'}\n")
    win.parameters.as_of.setDate(QDate(2026, 3, 13))
    assert [row[4] for row in param_rows(win)] == ["2026-03-16 (Mon)", "2026-03-14 (Sat)"]
    assert said(win) == "" and win.parameters.note.text() == f"Calendar: US. {SKIPS}"


@pytest.mark.invariant("FX-8")
def test_the_preview_of_the_time_now_is_the_day_chosen_at_this_time(win, tmp_path):
    """A parameter is now(): as of a Monday its Preview is that day at the time it is, and it is worked out once, not
    again and again because the time goes on."""
    opened(win, tmp_path, "params:\n  moment: {type: datetime, expr: now()}\n")
    before = dt.datetime.now().time()
    win.parameters.as_of.setDate(MONDAY)
    after = dt.datetime.now().time()
    (row,) = param_rows(win)
    shown = dt.datetime.strptime(row[4], "%Y-%m-%d %H:%M:%S.%f (Mon)")
    assert shown.date() == dt.date(2026, 3, 9)
    assert before <= shown.time() <= after or after < before  # (midnight passed)


@pytest.mark.invariant("FX-8")
def test_a_calendar_that_does_not_exist_is_said_in_the_grey_text_and_the_parameters_are_not_blamed(win, tmp_path):
    """The flow's calendar is nowhere to be found; its one parameter, an expression, is written right. The grey text
    says that the calendar is unknown; nothing in red says that the parameter is wrong."""
    opened(win, tmp_path, "calendar: nowhere\nparams:\n  day: {type: date, expr: today()}\n")
    assert win.parameters.note.text() == (
        "calendar: unknown holiday calendar 'nowhere' (expected e.g. US, US-NY, GB, NYSE)\n"
        f"Calendar: nowhere. {SKIPS}")
    assert said(win) == ""


@pytest.mark.invariant("FX-8")
def test_with_the_last_flow_closed_the_panel_says_nothing(win, tmp_path):
    """The flow open has a parameter written wrongly, said in red. You close it, and no other is open: the panel has no
    row, and says nothing, in red or in grey."""
    tab = opened(win, tmp_path, "params:\n  rows: 7\n")
    assert said(win) == (f"params.rows: {NO_TYPE}. It is on line {FIRST} of the file. "
                         "Write it like this: rows: {type: int, value: 7}")
    win.parameters.as_of.setDate(MONDAY)
    for each in win.tabs_list():
        assert win.close_tab(each)
    settle()
    assert tab not in win.tabs_list() and win.current is None
    assert (win.parameters.table.rowCount(), said(win), win.parameters.note.text()) == (0, "", "")
