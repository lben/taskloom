"""The Table Stylizer's form where mutation run 2 found the tests blind (stage 8a's survivors, group H): what the
Columns list, Table settings, the style bar, More…, the Rows group and a row's card show and do.

Expected values come from the promises (docs/promises/table-stylizer.yaml: TS-2 "A look left unset starts from
Taskloom's own table look, and its values show in the form", numbers go right unless changed; TS-7 the rows; TS-11
each change one step of Undo; TS-13 the formats' names), the guide's "Table Stylizer" section (letter spacing 0 to
20 px; a column's width 1 to 2000 px, the table's width fit or full) and the approved mockup
(notes/stages/stage-08-mockup: picture 1, the Header row's Bold ticked and the Columns list's Align left for text and
right for numbers; picture 5, an unset column width "auto"). A value Validate refuses, written by hand, shows in the
form as unset (as tests/test_table_stylizer_invalid.py has it for the rows).

Driven through the real editor window (the `win` fixture), as the other Table Stylizer editor tests are; made-up data
from a Python Code block, through a Check Table when the Stylizer should know its columns before any run (check,
outcome, rows, details)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QToolButton  # noqa: E402
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_docs_help import hover, visible_cards  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (bar_press, click_sample, fields, in_bar, in_more,  # noqa: E402
                                              more, on_text, ran, set_scope)
from tests.test_table_stylizer_editor import (QUICK, cell_texts, choose, column_row, columns_view,  # noqa: E402
                                              config_of, data_table, enter, first_char, flow, group, headers, look_of,
                                              more_for, one, opened, row, table_code, table_settings, wait_for)

DATA = table_code({"n": [1, 2, 3]})  # (through a Check Table: the Stylizer's columns check, outcome, rows, details)
FORMAT_NAMES = ["General", "Number", "Currency", "Percent", "Date", "Text", "Custom"]  # TS-13
OWN = "Taskloom's own"  # TS-2's name for a look left unset, as the form's lists say it


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The editor's Taskloom folder (the `win` fixture's) is the test's own, for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


def listed(win, name: str, heading: str) -> str:
    """What the Columns list shows for the column `name` under `heading`."""
    view = columns_view(win)
    return cell_texts(view, column_row(view, name))[headers(view).index(heading)]


def opened_without_raising(qtbot, action, what: str):
    with qtbot.captureExceptions() as raised:
        action()
    assert not raised, f"{what} raised:\n{format_captured_exceptions(raised)}"


# --- the Columns list (TS-2, TS-13, TS-14) ----------------------------------------------------------------------------

@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-13")
def test_the_columns_list_names_the_alignment_and_format_set_and_never_a_format_a_column_does_not_have(win, qtbot,
                                                                                                    tmp_path):
    """outcome aligned right, rows formatted as currency and details given a format written by hand that is no format
    ([1], which Validate refuses): selecting the Stylizer raises nothing; the Columns list's Align says right for
    outcome, its Format says Currency for rows, and for details nothing that names a format it does not have (empty,
    the value as written, or Taskloom's own as unset)."""
    config = {"columns": {"outcome": {"align": "right"}, "rows": {"number": {"format": "currency"}},
                          "details": {"number": {"format": [1]}}}}
    opened_without_raising(qtbot, lambda: opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True)),
                           "selecting the Stylizer")
    assert listed(win, "outcome", "Align") == "right", f"outcome's Align reads {listed(win, 'outcome', 'Align')!r}"
    assert listed(win, "rows", "Format") == "Currency", f"rows' Format reads {listed(win, 'rows', 'Format')!r}"
    shown = listed(win, "details", "Format")
    assert shown in ("", "[1]", OWN), f"details' format [1] (no format) reads {shown!r} in the Columns list"
    clean(win)


@pytest.mark.invariant("TS-2")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "bug: the Columns list's Align cell says 'auto' for a column with no alignment set "
    "(taskloom/editor/stylizer.py:620), where TS-2 shows Taskloom's own value in the form and picture 1 shows left for "
    "text and right for numbers, as the sample and the style bar do"))
def test_the_columns_list_shows_taskloom_s_own_alignment_for_a_column_with_none_set(win, qtbot, tmp_path):
    """After a run (the form knows which columns hold numbers): team, a text column, reads left in the Columns list's
    Align; cost, a number column, reads right (numbers go right unless changed)."""
    ran(win, qtbot, tmp_path, table_code({"team": ["Ingest", "Billing", "Search"], "cost": [1.5, 2.25, 3.0]}))
    try:
        assert [listed(win, "team", "Align"), listed(win, "cost", "Align")] == ["left", "right"], (
            f"Align reads {listed(win, 'team', 'Align')!r} for team, {listed(win, 'cost', 'Align')!r} for cost")
    finally:
        clean(win)


# --- Table settings, the style bar: Taskloom's own look shows in the form (TS-2) -----------------------------------

@pytest.mark.invariant("TS-2")
def test_table_settings_show_taskloom_s_own_padding_and_bold_header_row_as_the_sample_shows_them(win, tmp_path):
    """Nothing set, before any run (the sample shows the header row): Table settings' Padding shows the left padding
    the sample's cells have, and the Header row's Bold is ticked, as the sample's header is bold (picture 1)."""
    opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True))
    wait_for(lambda: data_table(win) is not None, QUICK, "the sample shows no header row before the run")
    padding = one(table_settings(win, "Padding:"), QSpinBox)
    in_sample = look_of(win, 0, 0)["padding"][3]
    assert padding.value() == in_sample, f"Padding shows {padding.text()!r}; the sample's cells have {in_sample} px"
    assert first_char(data_table(win), 0, 0).font().bold(), "the sample's header row is not bold"
    bold = one(table_settings(win, "Header row:"), QCheckBox, "Bold")
    assert bold.isChecked(), "the Header row's Bold is not ticked, though the header row shows bold"
    clean(win)


@pytest.mark.invariant("TS-2")
def test_the_bar_shows_align_left_for_a_text_column_with_none_set_and_align_right_for_a_number_column(win, qtbot,
                                                                                                    tmp_path):
    """After a run, nothing set: team (text) selected by a click in the sample shows Align left checked, not right;
    cost (numbers) shows Align right checked, not left."""
    ran(win, qtbot, tmp_path, table_code({"team": ["Ingest", "Billing", "Search"], "cost": [1.5, 2.25, 3.0]}))
    for name, on, off in (("team", "Align left", "Align right"), ("cost", "Align right", "Align left")):
        click_sample(win, on_text(name, 1))
        checked = {text: in_bar(win, QToolButton, text).isChecked() for text in (on, off)}
        assert checked == {on: True, off: False}, f"{name} with no alignment set: the bar shows {checked}"
    clean(win)


# --- More… and the style bar --------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-11")
def test_more_shows_the_columns_font_and_letter_spacing_and_a_spacing_typed_is_one_step_of_undo(win, tmp_path):
    """check set to Georgia with a letter spacing of 1.5: More… for it shows Font Georgia and Letter spacing "1.5 px".
    Typing 2.5 there with the keys, then Enter, writes 2.5, and one Undo gives back 1.5; 25 typed writes 20, the
    most (0 to 20 px)."""
    config = {"columns": {"check": {"font": "Georgia", "letter_spacing": 1.5}}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True))
    more_for(win, "check", "check")
    font = in_more(win, "Font:", QComboBox)
    assert font.currentText() == "Georgia", f"More…'s Font shows {font.currentText()!r} for Georgia"
    spacing = in_more(win, "Letter spacing:", QDoubleSpinBox)
    assert spacing.text() == "1.5 px", f"More…'s Letter spacing shows {spacing.text()!r} for 1.5"

    spacing.setFocus()
    spacing.selectAll()
    QTest.keyClicks(spacing, "2.5")
    QTest.keyClick(spacing, Qt.Key_Return)
    settle()
    written = lambda: config_of(tab)["columns"]["check"].get("letter_spacing")  # noqa: E731
    assert written() == 2.5, f"typing 2.5 and Enter wrote letter_spacing {written()!r}"
    assert in_more(win, "Letter spacing:", QDoubleSpinBox).text() == "2.5 px"
    menu(win, "Undo").trigger()
    settle()
    assert written() == 1.5, f"one Undo after typing 2.5 left letter_spacing {written()!r}"

    enter(in_more(win, "Letter spacing:", QDoubleSpinBox), 25)
    assert written() == 20, f"25 typed in Letter spacing (0 to 20 px) wrote {written()!r}"
    clean(win)


@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-13")
def test_more_and_the_bar_read_a_value_validate_refuses_as_unset(win, qtbot, tmp_path):
    """Written by hand, refused by Validate: the table's width 300 (fit or full only), details' letter spacing "x"
    and rows' decimals "x". More…, opened from the Columns list, raises nothing: details' Letter spacing shows what
    check's (unset) shows; check's column Width shows "auto" (the table's width is no column's), and so does the cell
    Width with the scope The whole table; rows' decimals read as unset (2), so the bar's .0→.00 writes 3."""
    config = {"table": {"width": 300}, "columns": {"details": {"letter_spacing": "x"},
                                                   "rows": {"number": {"format": "number", "decimals": "x"}}}}
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, config, after_checks=True))

    opened_without_raising(qtbot, lambda: more_for(win, "details", "details"), "More… for details")
    refused = in_more(win, "Letter spacing:", QDoubleSpinBox).text()
    more_for(win, "check", "check")
    unset = in_more(win, "Letter spacing:", QDoubleSpinBox).text()
    assert refused == unset, f"details' letter spacing 'x' shows {refused!r}; unset, check's shows {unset!r}"

    def cell_width():
        return one([w for w in fields(more(win), "Width:") if isinstance(w, QSpinBox)], QSpinBox)

    assert cell_width().text() == "auto", f"check's Width shows {cell_width().text()!r} with the table's width 300"
    set_scope(win, "The whole table")
    assert cell_width().text() == "auto", (
        f"with the scope The whole table, the cell Width shows {cell_width().text()!r} for the table's width 300")

    opened_without_raising(qtbot, lambda: more_for(win, "rows", "rows"), "More… for rows")
    opened_without_raising(qtbot, lambda: bar_press(win, ".0→.00"), "the bar's .0→.00")
    decimals = config_of(tab)["columns"]["rows"]["number"].get("decimals")
    assert decimals == 3, f"decimals 'x' (as unset: 2) and .0→.00 wrote decimals {decimals!r}"
    clean(win)


# --- the Rows group: where Properties is scrolled, and a row's card -------------------------------------------------

@pytest.mark.invariant("TS-7")
def test_changing_the_rows_leaves_properties_where_it_was_scrolled(win, tmp_path):
    """Properties scrolled down to the Rows group: choosing "Only the first", then typing the empty-table text and
    Enter, each writes the setting and leaves Properties scrolled where it was."""
    tab = opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True))
    scroll = win.properties.verticalScrollBar()
    assert scroll.maximum() > 40, f"Properties does not scroll (maximum {scroll.maximum()})"
    scroll.setValue(scroll.maximum())
    settle()
    at = scroll.value()

    choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "Only the first")
    assert isinstance(config_of(tab).get("first_rows"), int), f"Only the first wrote {config_of(tab)}"
    wait_for(lambda: scroll.value() == at, QUICK,
             lambda: f"after choosing Only the first, Properties is scrolled to {scroll.value()}, not {at}")

    enter(one(row(group(win, "Rows"), "If the table is empty, show:"), QLineEdit), "Nothing today")
    assert config_of(tab).get("empty_text") == "Nothing today", f"the empty-table text wrote {config_of(tab)}"
    wait_for(lambda: scroll.value() == at, QUICK,
             lambda: f"after the empty-table text, Properties is scrolled to {scroll.value()}, not {at}")
    clean(win)


def test_a_key_pressed_in_the_empty_table_text_box_hides_its_card_at_once(win, qtbot, tmp_path):
    """As every row of Properties: resting the mouse on the box of "If the table is empty, show:" shows the row's card;
    a key pressed in the box (End, which leaves its text as it is) hides it at once."""
    opened(win, flow(tmp_path / "flow.yaml", DATA, {}, after_checks=True))
    label = "If the table is empty, show:"
    box = one(row(group(win, "Rows"), label), QLineEdit)
    box.setFocus()
    hover(qtbot, win, box, (label, label.removesuffix(":")), f"the Rows group's {label!r} box")
    QTest.keyClick(box, Qt.Key_End)
    settle()
    assert not visible_cards(win), "the card stayed after a key was pressed in the box"
    clean(win)
