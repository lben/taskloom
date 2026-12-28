"""The Table Stylizer's Table settings box, More… and the bar's quick buttons, as a user sees and uses them (stage 8a,
gate 6, mutation survivors group A): TS-2 (each table setting shows the flow's value, Taskloom's own look where it is
unset, its range and choices, and each change is written to the flow), TS-11 (More… for what is selected: its title,
its × and the stripes, which have a fill only; More… from the Columns list selects the column), TS-13 (Excel's quick
buttons on a column with no number format, a Currency and a Percent column).

Driven through the real editor window as tests/test_table_stylizer_editor.py and _clicks.py drive it, with their
helpers. The texts are the approved mockup's (notes/stages/stage-08-mockup, picture 1: "Font:", "Text:" with a
"Colour" button, "Padding:" with "every side" when the four are the same (TS-23), "Borders:" then the border's
colour button showing its #rrggbb and its style under the pattern, "Header row:", "Rows:" with a "Stripes" tick and a
"Fill" button, "Table:" with "Fit the text" / "Full width" and "Left" / "Centre"); the ranges and choices are the
guide's and TS-2's."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QCheckBox, QComboBox, QFormLayout,  # noqa: E402
                               QLabel, QLineEdit, QSpinBox, QWidget)

from taskloom.blocks.stylizer import TableStylizer  # noqa: E402
from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (bar_press, click_sample, column_texts, in_bar, in_more,  # noqa: E402
                                              more, more_title, on_text, panels, ran, selects, set_scope)
from tests.test_table_stylizer_fixes import shows_padding  # noqa: E402
from tests.test_table_stylizer_editor import (GREEN, PERCENT, QUICK, choose, click, config_of, data_table,  # noqa: E402
                                              enter, fill_of, first_char, flow, group, in_combo, look_of, more_for,
                                              one, opened, pick_colour, plain, table_code, table_settings, visible,
                                              wait_for)

DARK_RED, DARK_AMBER = "#9c0006", "#9c5700"  # (two of the colour buttons' list)
THREE = {"team": ["Ingest", "Billing", "Search"], "region": ["north", "south", "east"], "status": ["OK", "Late", "OK"]}
PATTERNS = ["Grid", "Lines between rows", "Outside only", "None"]  # TS-2: grid, lines between rows, outside only, none
STYLES = ["solid", "dashed", "dotted", "double"]  # TS-2
WIDTHS, POSITIONS = ["Fit the text", "Full width"], ["Left", "Centre"]  # picture 1


def items(combo: QComboBox) -> list[str]:
    return [combo.itemText(i) for i in range(combo.count())]


def swatch(button: QAbstractButton) -> str | None:
    """The colour a colour button shows beside its text (None: no colour)."""
    image = button.icon().pixmap(14, 14).toImage()
    colour = image.pixelColor(image.width() // 2, image.height() // 2)
    return colour.name() if colour.alpha() == 255 else None


def colour_named(name: str):
    """The colour button of Table settings named `name` (as a screen reader says it; its tooltip starts so)."""
    return lambda win: one(group(win, "Table settings").findChildren(QAbstractButton), QAbstractButton, name)


text_colour, border_colour, stripes_fill = (colour_named(n) for n in ("Text colour", "Border colour", "Stripes' fill"))


def labels(win) -> list[str]:
    """The labels Table settings' rows show, in order (a row going on from the one above shows none)."""
    form = group(win, "Table settings").findChildren(QFormLayout)[0]
    found = [form.itemAt(r, QFormLayout.LabelRole) for r in range(form.rowCount())]
    return [plain(item.widget()) for item in found if item is not None and plain(item.widget())]


def spin(win, label: str) -> QSpinBox:
    return one(table_settings(win, label), QSpinBox)


def combos(win, label: str) -> list[QComboBox]:
    return [w for w in table_settings(win, label) if isinstance(w, QComboBox) and visible(w)]


def border_row(win) -> list:
    """The widgets of the row under Borders: (the border's colour and style), found by its colour button."""
    colour = border_colour(win)
    return [colour, *[w for w in colour.parentWidget().findChildren(QComboBox) if visible(w)]]


def left_in(win, widget) -> int:
    return widget.mapTo(group(win, "Table settings"), QPoint(0, 0)).x()


def help_of(key: str) -> str:
    return TableStylizer.config[key].help


@pytest.mark.invariant("TS-2")
def test_table_settings_show_each_setting_of_the_flow_and_taskloom_look_where_unset(win, qtbot, tmp_path):
    """Unset (after a run): the rows Font, Text, Padding, Borders, Header row, Rows and Table; the font list editable,
    showing Arial, its size 6 to 72 px; Text's "Colour" button showing the colour the sample's text has; padding
    5 px over and under and 10 beside, whose sides differ; the pattern list Grid, Lines between rows, Outside only,
    None, showing Grid; a border width 0 to 8 px; under the pattern, the border's colour button reading and showing the
    sample's border colour, and its style list solid, dashed, dotted, double showing solid; the Stripes tick ticked and
    Fill showing the sample's 2nd row fill; Fit the text / Full width and Left / Centre showing Fit the text and Left.
    Resting on Header row tells what the header row setting is for, on Rows what the stripes setting is for, on the
    others the table's. Set in the flow, each shows its value, the padding of 8 px, 0 to 50, as that of every side;
    stripes set to none show unticked."""
    ran(win, qtbot, tmp_path, table_code(THREE))
    assert labels(win) == ["Font:", "Text:", "Padding:", "Borders:", "Header row:", "Rows:", "Table:"], labels(win)

    font = one(table_settings(win, "Font:"), QComboBox)
    assert font.isEditable() and font.currentText() == "Arial", (font.isEditable(), font.currentText())
    assert (spin(win, "Font:").minimum(), spin(win, "Font:").maximum()) == (6, 72)

    table = data_table(win)
    colour = one(table_settings(win, "Text:"), QAbstractButton)
    assert colour is text_colour(win) and colour.text() == "Colour", (colour.text(), colour.accessibleName())
    assert swatch(colour) == first_char(table, 1, 0).foreground().color().name(), swatch(colour)

    shows_padding(win, 5, 10, 5, 10)

    pattern = one(table_settings(win, "Borders:"), QComboBox)
    assert items(pattern) == PATTERNS and pattern.currentText() == "Grid", (items(pattern), pattern.currentText())
    assert (spin(win, "Borders:").minimum(), spin(win, "Borders:").maximum()) == (0, 8)
    line = look_of(win, 1, 0)["border"][0][1]
    colour, style = border_row(win)
    assert colour.text() == line and swatch(colour) == line, (colour.text(), swatch(colour), line)
    assert left_in(win, colour) == left_in(win, pattern), "the border's colour is not under the pattern"
    assert items(style) == STYLES and style.currentText() == "solid", (items(style), style.currentText())

    stripes = one(table_settings(win, "Rows:"), QCheckBox)
    assert stripes.text() == "Stripes" and stripes.isChecked(), (stripes.text(), stripes.isChecked())
    fill = one(table_settings(win, "Rows:"), QAbstractButton, "Fill")
    assert fill is stripes_fill(win) and swatch(fill) == fill_of(table, 2, 0), (swatch(fill), fill_of(table, 2, 0))

    width, position = combos(win, "Table:")
    assert (items(width), width.currentText()) == (WIDTHS, "Fit the text")
    assert (items(position), position.currentText()) == (POSITIONS, "Left")

    cards = {plain(w): w.toolTip() for w in group(win, "Table settings").findChildren(QLabel) if plain(w) in
             ("Font:", "Header row:", "Rows:", "Table:")}
    assert cards == {"Font:": help_of("table"), "Header row:": help_of("header"), "Rows:": help_of("stripes"),
                     "Table:": help_of("table")}, cards

    padding = {f"padding_{side}": 8 for side in ("top", "right", "bottom", "left")}
    set_in_flow = {"table": {**padding, "font": "Georgia", "color": DARK_RED, "borders": "rows", "width": "full",
                             "position": "center", "border": {"width": 3, "style": "dashed", "color": DARK_AMBER}},
                   "stripes": {"fill": GREEN}}
    opened(win, flow(tmp_path / "set.yaml", table_code(THREE), set_in_flow))
    assert one(table_settings(win, "Font:"), QComboBox).currentText() == "Georgia"
    assert swatch(text_colour(win)) == DARK_RED, swatch(text_colour(win))
    shows_padding(win, 8, 8, 8, 8)
    assert (spin(win, "Padding:").minimum(), spin(win, "Padding:").maximum()) == (0, 50)
    assert one(table_settings(win, "Borders:"), QComboBox).currentText() == "Lines between rows"
    assert spin(win, "Borders:").value() == 3
    colour, style = border_row(win)
    assert (colour.text(), swatch(colour), style.currentText()) == (DARK_AMBER, DARK_AMBER, "dashed")
    assert one(table_settings(win, "Rows:"), QCheckBox).isChecked() and swatch(stripes_fill(win)) == GREEN
    assert [c.currentText() for c in combos(win, "Table:")] == ["Full width", "Centre"]

    opened(win, flow(tmp_path / "none.yaml", table_code(THREE), {"stripes": {"fill": "none"}}))
    assert not one(table_settings(win, "Rows:"), QCheckBox).isChecked(), "stripes set to none show ticked"
    clean(win)


@pytest.mark.invariant("TS-2")
def test_table_settings_write_each_change_to_the_flow(win, tmp_path):
    """A font name typed (Calibri), Text's colour dark red, the pattern Outside only, the border width 4 (the border
    written whole: its style and colour as the form shows them), its style dotted, Stripes unticked (none) and ticked
    again (unset), Full width then Fit the text, Centre then Left: each is written to the flow as it is made."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(THREE)))

    font = one(table_settings(win, "Font:"), QComboBox)
    assert font.isEditable(), "a font name cannot be typed"
    font.lineEdit().selectAll()
    QTest.keyClicks(font.lineEdit(), "Calibri")
    QTest.keyClick(font.lineEdit(), Qt.Key_Return)
    settle()
    assert config_of(tab) == {"table": {"font": "Calibri"}}, config_of(tab)

    pick_colour(text_colour(win), DARK_RED)
    assert config_of(tab)["table"].get("color") == DARK_RED, config_of(tab)
    choose(one(table_settings(win, "Borders:"), QComboBox), "Outside only")
    assert config_of(tab)["table"].get("borders") == "outside", config_of(tab)

    colour, style = border_row(win)
    shown = {"style": style.currentText(), "color": colour.text()}
    enter(spin(win, "Borders:"), 4)
    assert config_of(tab)["table"].get("border") == {"width": 4, **shown}, config_of(tab)
    choose(border_row(win)[1], "dotted")
    assert config_of(tab)["table"].get("border") == {"width": 4, **shown, "style": "dotted"}, config_of(tab)

    click(one(table_settings(win, "Rows:"), QCheckBox))
    assert config_of(tab).get("stripes") == {"fill": "none"}, config_of(tab)
    click(one(table_settings(win, "Rows:"), QCheckBox))
    assert "stripes" not in config_of(tab), config_of(tab)

    for i, (text, key, value) in enumerate((("Full width", "width", "full"), ("Fit the text", "width", "fit"),
                                            ("Centre", "position", "center"), ("Left", "position", "left"))):
        choose(combos(win, "Table:")[i // 2], text)
        assert config_of(tab)["table"].get(key) == value, (text, config_of(tab))
    assert config_of(tab) == {"table": {"font": "Calibri", "color": DARK_RED, "borders": "outside", "width": "fit",
                                        "position": "left", "border": {"width": 4, **shown, "style": "dotted"}}}, \
        config_of(tab)
    clean(win)


def inputs_in(root) -> list:
    """The controls a user changes in `root`, but More…'s ×."""
    kinds, inner = (QComboBox, QAbstractSpinBox, QCheckBox, QLineEdit, QAbstractButton), (QAbstractSpinBox, QComboBox)
    return [w for w in root.findChildren(QWidget) if isinstance(w, kinds) and visible(w) and not in_combo(w)
            and not isinstance(w.parentWidget(), inner) and getattr(w, "text", lambda: "")() != "×"]


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-2")
def test_more_names_every_selected_column_closes_with_its_cross_and_changes_nothing_for_the_stripes(win, qtbot,
                                                                                                    tmp_path):
    """team then region (Ctrl) selected: More… reads "More for team, region"; its × closes it, the two columns still
    selected. The scope The stripes: More… changes nothing there (the stripes have a fill only: every control in it
    disabled); The body: its Font list can be used."""
    ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("team", 1))
    click_sample(win, on_text("region", 1), Qt.ControlModifier)
    selects(win, ["team", "region"], "a click on team, then Ctrl on region")
    assert more_title(win) == "More for team, region", more_title(win)

    cross = one(more(win).findChildren(QAbstractButton), QAbstractButton, "×")
    click(cross)
    assert not panels(win), "× did not close More…"
    selects(win, ["team", "region"], "More… closed with ×")

    set_scope(win, "The stripes")
    assert more_title(win) == "More for the stripes", more_title(win)
    found = inputs_in(more(win))
    usable = [w for w in found if w.isEnabled()]
    assert len(found) > 10 and not usable, f"More… for the stripes lets {[type(w).__name__ for w in usable]} change"
    set_scope(win, "The body")
    assert in_more(win, "Font:", QComboBox).isEnabled()
    clean(win)


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-14")
def test_more_from_the_columns_list_selects_the_column_so_shift_click_selects_from_it(win, qtbot, tmp_path):
    """status clicked in the sample; then team selected in the Columns list and its More…: team is selected (More for
    team); Shift+click on region selects from team to region."""
    ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("status", 1))
    selects(win, ["status"], "a click on status")
    more_for(win, "team", "team")
    selects(win, ["team"], "More… of the Columns list on team")
    click_sample(win, on_text("region", 1), Qt.ShiftModifier)
    selects(win, ["team", "region"], "Shift+click on region after More… on team")
    clean(win)


@pytest.mark.invariant("TS-13")
def test_quick_buttons_make_a_column_without_a_number_format_a_number_and_keep_currency_and_percent(win, qtbot,
                                                                                                   tmp_path):
    """amount has no format (Taskloom's own: 2 decimals): .0→.00 makes it Number with 3 decimals (1,234.500, 99.125).
    cost is Currency: 1,000 takes its thousands separator off and it stays Currency ($1234.50). share is Percent with
    1 decimal: .0→.00 gives 2 and it stays Percent (95.50 %)."""
    columns = {"amount": [1234.5, 99.125], "cost": [1234.5, 99.5], "share": [0.955, 0.5]}
    config = {"columns": {"cost": {"number": {"format": "currency"}},
                          "share": {"number": {"format": "percent", "decimals": 1}}}}
    tab = ran(win, qtbot, tmp_path, table_code(columns), config)

    def after(column: str, press: str, number: dict, texts: list[str]):
        click_sample(win, on_text(column, 1))
        selects(win, [column], f"a click on {column}")
        bar_press(win, press)
        assert config_of(tab)["columns"][column]["number"] == number, (press, config_of(tab))
        wait_for(lambda: column_texts(win, column) == texts, QUICK,
                 lambda: f"{press} on {column}: it shows {column_texts(win, column)}, not {texts}")

    after("amount", ".0→.00", {"format": "number", "decimals": 3}, ["1,234.500", "99.125"])
    assert in_bar(win, QComboBox, "Number format").currentText() == "Number"
    after("cost", "1,000", {"format": "currency", "thousands": False}, ["$1234.50", "$99.50"])
    after("share", ".0→.00", {"format": "percent", "decimals": 2}, [PERCENT.format("95.50"), PERCENT.format("50.00")])
    clean(win)


@pytest.mark.invariant("TS-13")
def test_quick_buttons_give_two_selected_columns_the_same_result_in_either_order(win, qtbot, tmp_path):
    """amount is Number (2 decimals), count has no format (whole numbers show none). amount clicked, then count with
    Ctrl, .0→.00: both show 3 decimals (1,234.500 and 1,234.000), as when count is clicked first: Excel gives the
    whole selection the format of the active cell with one decimal more."""
    columns = {"amount": [1234.5, 99.125], "count": [1234, 99]}
    ran(win, qtbot, tmp_path, table_code(columns), {"columns": {"amount": {"number": {"format": "number"}}}})
    try:
        click_sample(win, on_text("amount", 1))
        click_sample(win, on_text("count", 1), Qt.ControlModifier)
        selects(win, ["amount", "count"], "a click on amount, then Ctrl on count")
        bar_press(win, ".0→.00")
        wait_for(lambda: column_texts(win, "amount") == ["1,234.500", "99.125"], QUICK,
                 lambda: f"amount shows {column_texts(win, 'amount')}")
        wait_for(lambda: column_texts(win, "count") == ["1,234.000", "99.000"], QUICK,
                 lambda: f"count shows {column_texts(win, 'count')}")
    finally:
        clean(win)
