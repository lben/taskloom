"""The Table Stylizer form's look rows, where mutation run 1 of stage 8a found them unguarded (docs/promises/
table-stylizer.yaml: TS-2, TS-3, TS-6, TS-11): Table settings' Header row and Border colour, the colour buttons (their
list of colours, Taskloom's own, Other colour…; a rule's Fill and Text), the style bar, More…'s Text, In the cell and
Borders rows, and the grey hints under the Columns and Rules lists.

Driven through the real editor window (the `win` fixture), with made-up data from a Python Code block, as
test_table_stylizer_clicks.py drives it. What the tests take as given, from the guide's "Table Stylizer" section and the
approved mockup (notes: stage-08-mockup, stylizer_mockup.py and its pictures): a colour button's tooltip reads
"<its name>: <its colour>" and a mixed one's "<its name>: mixed", its swatch then neither colour; the bar's buttons
are Fill and Text colour (swatches, no text), Bold "B", Line "U" with None, Underline and Strikethrough, Align left,
centre and right (each an icon); More…'s headings are Text, In the cell, Borders and "Whole table (with the scope The
whole table)"; Italic is "I" in the row Style:; an unset line height shows "normal" and an unset column width "auto";
the header row's case list sits under its buttons, on a row with no label; the last item of a colour list is
"Other colour…" (the mockup's "Other colour… (or type #rrggbb)"), which opens a colour dialog over the editor at the
button's colour. The item "Back to Taskloom's own look (no colour set)" leaves the look unset (TS-2). The ranges are the
guide's: size 6 to 72 px, line height 8 to 100 px, padding 0 to 50, border width 0 to 8, column width 1 to 2000 px."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction, QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QColorDialog, QComboBox,  # noqa: E402
                               QFormLayout, QLabel, QSpinBox, QToolButton)

from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (click_sample, fields, in_bar, in_more, more, named, on_text,  # noqa: E402
                                              ran, scope_box, selects, set_scope, widgets_in)
from tests.test_table_stylizer_editor import (AMBER, BLACK, GREEN, NO_COLOUR, RED, choose, click,  # noqa: E402
                                              config_of, data_table, enter, first_char, group, look_of,
                                              offered_colours, one, pick_colour, plain, open_rule, row, said,
                                              table_code, table_settings, visible)

DATA = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315]})
MARK = "#123456"  # a colour no list offers: picked in the colour dialog
COLOUR = re.compile(r"#[0-9a-f]{6}")


# --- reading the form -------------------------------------------------------------------------------------------------

def swatch(item) -> str | None:
    """The colour a button's or a list item's swatch shows: #rrggbb; None: a swatch of no colour; "no swatch": no
    icon at all."""
    icon = item.icon()
    if icon.isNull():
        return "no swatch"
    image = icon.pixmap(14, 14).toImage()
    colour = image.pixelColor(image.width() // 2, image.height() // 2)
    return colour.name() if colour.alpha() == 255 else None


def items(combo: QComboBox) -> list[str]:
    return [combo.itemText(i) for i in range(combo.count())]


def listed(button: QToolButton) -> list[str]:
    assert button.menu() is not None, f"the {button.accessibleName()!r} button lists nothing"
    return [a.text() for a in button.menu().actions() if not a.isSeparator()]


def pick_item(button: QToolButton, text: str):
    """Pick the item reading `text` in the button's list."""
    found = [a for a in button.menu().actions() if a.text() == text]
    assert found, f"{text!r} is not in {button.accessibleName()!r}'s list: {listed(button)}"
    found[0].trigger()
    settle()


def shows(item, colour: str) -> bool:
    """The list's item (a menu item, or a button in the list) shows its colour: in its swatch, or as a patch of it."""
    if isinstance(item, QAction):
        return swatch(item) == colour
    image = item.grab().toImage()
    return sum(image.pixelColor(x, y).name() == colour for x in range(image.width())
               for y in range(image.height())) >= 60


def opens_list(button: QToolButton) -> bool:
    """A click on the button shows its list at once (closed again here)."""
    shown = []

    def look():
        popup = QApplication.activePopupWidget()
        if popup is not None:
            shown.append(popup)
            popup.close()

    timer = QTimer(interval=30)
    timer.timeout.connect(look)
    timer.start()
    QTest.mouseClick(button, Qt.LeftButton)
    QTest.qWait(400)
    timer.stop()
    settle()
    return bool(shown) and shown[0] is button.menu()


def other_colour(win, button: QToolButton, colour: str) -> dict:
    """Pick "Other colour…" in the button's list and, in the colour dialog it opens, `colour` (OK). What the dialog
    showed: its colour as it opened, and whether it opened over the editor's window."""
    seen = {}

    def answer():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QColorDialog):
            timer.stop()
            parent = dialog.parentWidget()
            seen.update(start=dialog.currentColor().name(), over=parent is not None and parent.window() is win)
            dialog.setCurrentColor(QColor(colour))
            dialog.accept()

    timer = QTimer(interval=30)
    timer.timeout.connect(answer)
    timer.start()
    found = [a for a in button.menu().actions() if a.text().startswith("Other colour…")]
    assert len(found) == 1, f"{button.accessibleName()!r}'s list has no Other colour…: {listed(button)}"
    found[0].trigger()
    timer.stop()
    settle()
    assert seen, "Other colour… opened no colour dialog"
    return seen


def row_after(root, label: str) -> tuple[str | None, list]:
    """The form row after the row `label`: its label's text ("": none, its field under the fields above; None: its
    field across the form, under the labels too) and its widgets."""
    for form in root.findChildren(QFormLayout):
        for r in range(form.rowCount() - 1):
            name = form.itemAt(r, QFormLayout.LabelRole)
            if name and isinstance(name.widget(), QLabel) and plain(name.widget()) == label:
                across = form.itemAt(r + 1, QFormLayout.SpanningRole)
                if across is not None:
                    return None, widgets_in(across)
                after, field = form.itemAt(r + 1, QFormLayout.LabelRole), form.itemAt(r + 1, QFormLayout.FieldRole)
                text = plain(after.widget()) if after and isinstance(after.widget(), QLabel) else ""
                return text, widgets_in(field)
    raise AssertionError(f"no row {label!r}")


def header_row(win) -> dict:
    cells = table_settings(win, "Header row:")
    return {"fill": one(cells, QToolButton, "Fill"), "text": one(cells, QToolButton, "Text"),
            "bold": one(cells, QCheckBox, "Bold")}


def headings(win) -> list[str]:
    return [plain(label) for label in more(win).findChildren(QLabel) if visible(label)]


def darkest(label: QLabel) -> int:
    """How light the darkest pixel of the label is as drawn (0: black): its text's shade."""
    image = label.grab().toImage()
    return min(image.pixelColor(x, y).lightness() for x in range(image.width()) for y in range(image.height()))


def sample_text_colour(win, r: int, c: int) -> str:
    return first_char(data_table(win), r, c).foreground().color().name()


def select(win, header: str):
    """Click a cell of the column: the style bar shows for it."""
    click_sample(win, on_text(header, 1))
    selects(win, [header], f"a click on a {header} cell")


def spin(win, label: str) -> QAbstractSpinBox:
    return in_more(win, label, QAbstractSpinBox)


# --- Table settings: the header row and the colour buttons ------------------------------------------------------------

@pytest.mark.invariant("TS-2")
def test_the_header_rows_buttons_show_its_colours_and_their_lists_pick_unset_or_take_any_colour(win, qtbot, tmp_path):
    tab = ran(win, qtbot, tmp_path, DATA, {"header": {"fill": AMBER, "color": BLACK, "bold": False, "case": "lower"}})
    own_line = look_of(win, 1, 0)["border"][0][1]  # (the grid's line, no border set: Taskloom's own)

    shown = header_row(win)
    assert [shown["fill"].text(), shown["text"].text(), shown["bold"].text()] == ["Fill", "Text", "Bold"]
    assert [shown["fill"].toolTip(), shown["text"].toolTip()] == [f"Fill: {AMBER}", f"Text: {BLACK}"]
    assert [swatch(shown["fill"]), swatch(shown["text"])] == [AMBER, BLACK]
    assert not shown["bold"].isChecked(), "Bold shows ticked for a header row written bold: false"
    label, cells = row_after(group(win, "Table settings"), "Header row:")
    case = one(cells, QComboBox)
    assert label == "", f"the header row's case list is on a row labelled {label!r}, not under the header row's buttons"
    assert items(case) == ["As typed", "UPPERCASE", "lowercase", "Capitalize Each Word"]
    assert case.currentText() == "lowercase"

    menu = listed(shown["fill"])
    assert NO_COLOUR in menu and menu[-1].startswith("Other colour…"), f"the Fill list reads {menu}"
    offered = offered_colours(shown["fill"])
    assert {BLACK, GREEN, AMBER, RED} <= {code for _, code, _ in offered}
    assert not (unseen := [(name, code) for name, code, item in offered if not shows(item, code)]), \
        f"colours of the list that their items do not show: {unseen}"
    assert opens_list(header_row(win)["fill"]), "a click on Fill does not show its list at once"

    pick_colour(header_row(win)["fill"], GREEN)
    pick_colour(header_row(win)["text"], RED)
    click(header_row(win)["bold"])
    choose(one(row_after(group(win, "Table settings"), "Header row:")[1], QComboBox), "UPPERCASE")
    assert config_of(tab)["header"] == {"fill": GREEN, "color": RED, "bold": True, "case": "upper"}
    assert [header_row(win)["fill"].toolTip(), header_row(win)["text"].toolTip()] == [f"Fill: {GREEN}", f"Text: {RED}"]

    pick_item(header_row(win)["fill"], NO_COLOUR)
    pick_item(header_row(win)["text"], NO_COLOUR)
    assert config_of(tab)["header"] == {"bold": True, "case": "upper"}
    fill, text = look_of(win, 0, 0)["fill"], sample_text_colour(win, 0, 0)
    assert fill and fill not in (GREEN, AMBER), f"the sample's header shows the fill {fill} with Fill unset"
    assert [header_row(win)["fill"].toolTip(), header_row(win)["text"].toolTip()] == [f"Fill: {fill}", f"Text: {text}"]
    assert [swatch(header_row(win)["fill"]), swatch(header_row(win)["text"])] == [fill, text]

    seen = other_colour(win, header_row(win)["fill"], MARK)
    assert seen == {"start": fill, "over": True}, f"the colour dialog opened as {seen}, not at {fill} over the editor"
    assert config_of(tab)["header"]["fill"] == MARK
    assert header_row(win)["fill"].toolTip() == f"Fill: {MARK}" and swatch(header_row(win)["fill"]) == MARK

    border = lambda: one(row_after(group(win, "Table settings"), "Borders:")[1], QToolButton, "Border colour")  # noqa
    pick_colour(border(), BLACK)
    assert config_of(tab)["table"]["border"]["color"] == BLACK
    pick_item(border(), NO_COLOUR)
    assert config_of(tab)["table"]["border"]["color"] == own_line, "Taskloom's own border colour is not the grid's own"
    clean(win)


# --- the style bar ----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-3")
def test_a_rules_fill_and_text_buttons_are_named_so_and_show_its_colours(win, qtbot, tmp_path):
    ran(win, qtbot, tmp_path, DATA, {"rules": [{"columns": ["runs"], "kind": "above", "a": 1000, "fill": GREEN,
                                                "color": RED}]})
    then = row(open_rule(win, 0), "Then:")
    fill, text = one(then, QToolButton, "Fill"), one(then, QToolButton, "Text")
    assert [fill.accessibleName(), text.accessibleName()] == ["Fill", "Text"]
    assert [fill.toolTip(), text.toolTip()] == [f"Fill: {GREEN}", f"Text: {RED}"]
    assert [swatch(fill), swatch(text)] == [GREEN, RED]
    clean(win)


@pytest.mark.invariant("TS-11")
def test_the_style_bar_shows_the_columns_look_and_each_button_its_name_and_state(win, qtbot, tmp_path):
    tab = ran(win, qtbot, tmp_path, DATA, {"columns": {"team": {"fill": GREEN, "color": RED, "bold": True,
                                                               "align": "center"}, "runs": {"fill": AMBER}}})
    select(win, "team")

    fill, colour = in_bar(win, QToolButton, "Fill"), in_bar(win, QToolButton, "Text colour")
    assert [fill.text(), colour.text()] == ["", ""], "the bar's colour buttons show a text beside their swatch"
    assert [fill.toolTip(), colour.toolTip()] == [f"Fill: {GREEN}", f"Text colour: {RED}"]
    assert [swatch(fill), swatch(colour)] == [GREEN, RED]
    bold, line = in_bar(win, QToolButton, "Bold"), in_bar(win, QToolButton, "Line")
    assert [bold.text(), bold.toolTip(), bold.isCheckable(), bold.isChecked()] == ["B", "Bold", True, True]
    assert [line.text(), line.toolTip()] == ["U", "Line"]
    assert listed(line) == ["None", "Underline", "Strikethrough"]
    assert opens_list(in_bar(win, QToolButton, "Line")), "a click on Line does not show its list at once"
    aligns = {name: in_bar(win, QToolButton, name) for name in ("Align left", "Align centre", "Align right")}
    assert {name: (b.toolTip(), b.icon().isNull(), b.isCheckable(), b.isChecked()) for name, b in aligns.items()} == {
        "Align left": ("Align left", False, True, False), "Align centre": ("Align centre", False, True, True),
        "Align right": ("Align right", False, True, False)}
    click(in_bar(win, QToolButton, "Align left"))
    assert config_of(tab)["columns"]["team"]["align"] == "left"
    assert [in_bar(win, QToolButton, n).isChecked() for n in aligns] == [True, False, False]

    set_scope(win, "The header row")
    choose(scope_box(win), "Column: team")
    selects(win, ["team"], "the Scope box set back to the column")
    click(in_bar(win, QToolButton, "Bold"))
    assert config_of(tab)["columns"]["team"]["bold"] is False

    set_scope(win, "The stripes")
    assert {n: in_bar(win, QToolButton, n).isEnabled() for n in ("Fill", "Text colour", "Bold", "Line", *aligns)} == {
        "Fill": True, "Text colour": False, "Bold": False, "Line": False, "Align left": False, "Align centre": False,
        "Align right": False}, "with the scope The stripes, the bar offers more than their fill"

    click_sample(win, on_text("team", 1))
    click_sample(win, on_text("runs", 1), Qt.ControlModifier)
    selects(win, ["team", "runs"], "Ctrl+click on runs")
    fill = in_bar(win, QToolButton, "Fill")
    assert fill.toolTip() == "Fill: mixed" and swatch(fill) not in (GREEN, AMBER, "no swatch"), \
        f"two columns filled {GREEN} and {AMBER} show Fill as {fill.toolTip()!r} with the swatch {swatch(fill)}"
    clean(win)


@pytest.mark.invariant("TS-2")
def test_a_number_column_with_no_alignment_set_shows_align_right_in_the_bar(win, qtbot, tmp_path):
    ran(win, qtbot, tmp_path, DATA, {})
    select(win, "runs")
    checked = [n for n in ("Align left", "Align centre", "Align right") if in_bar(win, QToolButton, n).isChecked()]
    clean(win)
    assert checked == ["Align right"]


# --- More…: Text, In the cell, Borders -------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_mores_text_rows_show_the_columns_values_and_write_within_the_guides_ranges(win, qtbot, tmp_path):
    tab = ran(win, qtbot, tmp_path, DATA, {"columns": {"team": {"italic": True, "case": "lower", "line_height": 20}}})
    select(win, "team")
    shown = headings(win)
    assert [shown.count(h) for h in ("Text", "In the cell", "Borders",
                                     "Whole table (with the scope The whole table)")] == [1, 1, 1, 1], shown

    italic = one(fields(more(win), "Style:"), QToolButton, "Italic")
    assert [italic.text(), italic.toolTip(), italic.isChecked()] == ["I", "Italic", True]
    assert in_more(win, "Case:", QComboBox).currentText() == "lowercase"
    assert spin(win, "Line height:").text() == "20 px"
    click(one(fields(more(win), "Style:"), QToolButton, "Italic"))
    assert config_of(tab)["columns"]["team"]["italic"] is False

    font = in_more(win, "Font:", QComboBox)
    assert font.isEditable(), "More's Font takes no typed name"
    font.lineEdit().selectAll()
    QTest.keyClicks(font.lineEdit(), "Futura")
    QTest.keyClick(font.lineEdit(), Qt.Key_Return)
    settle()
    assert config_of(tab)["columns"]["team"]["font"] == "Futura"

    for value, written in ((5, 6), (73, 72)):
        enter(spin(win, "Size:"), value)
        assert config_of(tab)["columns"]["team"]["size"] == written, f"Size {value} writes {written}"
    for value, written, text in ((8, 8, "8 px"), (101, 100, "100 px"), (7, None, "normal")):
        enter(spin(win, "Line height:"), value)
        assert config_of(tab)["columns"]["team"].get("line_height") == written, f"Line height {value}: {written}"
        assert spin(win, "Line height:").text() == text
    clean(win)


@pytest.mark.invariant("TS-11")
def test_mores_in_the_cell_rows_show_the_columns_values_and_offer_what_its_scope_takes(win, qtbot, tmp_path):
    tab = ran(win, qtbot, tmp_path, DATA, {"columns": {"team": {"valign": "bottom", "wrap": "one_line", "width": 120,
                                                               "padding_left": 20}}})
    select(win, "team")
    vertical, wrap = in_more(win, "Vertical:", QComboBox), in_more(win, "Wrap:", QComboBox)
    assert [items(vertical), vertical.currentText()] == [["top", "middle", "bottom"], "bottom"]
    assert [items(wrap), wrap.currentText()] == [["Wrap text", "Keep on one line"], "Keep on one line"]
    padding = {side: named(win, QSpinBox, f"Padding {side}") for side in ("top", "right", "bottom", "left")}
    assert all(box in fields(more(win), "Padding:") for box in padding.values()), "the padding boxes are not on it"
    assert {s: b.isEnabled() for s, b in padding.items()} == {"top": False, "right": True, "bottom": False,
                                                               "left": True}
    assert [padding["left"].text(), spin(win, "Width:").text()] == ["20 px", "120 px"]

    choose(in_more(win, "Wrap:", QComboBox), "Wrap text")
    assert config_of(tab)["columns"]["team"]["wrap"] == "wrap"
    for side, value, written in (("left", 0, 0), ("right", 51, 50)):
        enter(named(win, QSpinBox, f"Padding {side}"), value)
        assert config_of(tab)["columns"]["team"][f"padding_{side}"] == written, f"Padding {side} {value}: {written}"
    for value, written, text in ((2001, 2000, "2000 px"), (1, 1, "1 px"), (0, None, "auto")):
        enter(spin(win, "Width:"), value)
        assert config_of(tab)["columns"]["team"].get("width") == written, f"Width {value} writes {written}"
        assert spin(win, "Width:").text() == text

    set_scope(win, "The header row")
    assert in_more(win, "Vertical:", QComboBox).currentText() == "middle"
    assert {s: named(win, QSpinBox, f"Padding {s}").isEnabled() for s in padding} == dict.fromkeys(padding, True)
    clean(win)


@pytest.mark.invariant("TS-11")
def test_mores_borders_rows_show_each_sides_border_and_the_whole_tables_width_and_position(win, qtbot, tmp_path):
    tab = ran(win, qtbot, tmp_path, DATA, {
        "table": {"borders": "outside", "width": "full", "position": "center"},
        "columns": {"team": {"border_top": {"width": 2, "style": "dashed", "color": RED}}}})
    select(win, "team")
    pattern = one(fields(more(win), "Pattern:"), QComboBox)
    assert pattern.currentText().lower() == "outside only"
    sides = {name: fields(more(win), f"{name}:") for name in ("Top", "Right", "Bottom", "Left")}
    top = sides["Top"]
    assert [one(top, QSpinBox).value(), one(top, QComboBox).currentText()] == [2, "dashed"]
    colour = one(top, QToolButton, "Top border colour")
    assert [colour.text(), swatch(colour)] == [RED, RED]
    unset = one(sides["Right"], QToolButton, "Right border colour")
    own = unset.text()
    assert COLOUR.fullmatch(own) and swatch(unset) == own, f"an unset side shows {own!r}, swatch {swatch(unset)}"

    width, position = fields(more(win), "Width:"), fields(more(win), "Position:")
    width = one(width, QComboBox)
    position = one(position, QComboBox)
    assert [items(width), width.currentText()] == [["Fit the text", "Full width"], "Full width"]
    assert [items(position), position.currentText()] == [["Left", "Centre"], "Centre"]

    for value, written in ((0, 0), (9, 8)):
        enter(named(win, QSpinBox, "Top border width"), value)
        assert config_of(tab)["columns"]["team"]["border_top"]["width"] == written, f"Top width {value}: {written}"
    pick_item(named(win, QToolButton, "Top border colour"), NO_COLOUR)
    assert config_of(tab)["columns"]["team"]["border_top"] == {"width": 8, "style": "dashed", "color": own}

    set_scope(win, "The whole table")
    choose(in_more(win, "Width:", QComboBox), "Fit the text")
    choose(in_more(win, "Position:", QComboBox), "Left")
    assert {k: config_of(tab)["table"][k] for k in ("width", "position")} == {"width": "fit", "position": "left"}
    clean(win)


# --- the grey hints and the line under the sample ---------------------------------------------------------------------

@pytest.mark.invariant("TS-6")
def test_the_rules_hint_is_grey_and_wraps_and_the_line_under_the_sample_shows_a_column_name_as_typed(win, qtbot,
                                                                                                    tmp_path):
    name = "<b>x</b>"
    ran(win, qtbot, tmp_path, table_code({name: ["a", "b"], "n": [1, 2]}),
        {"rules": [{"columns": [name], "kind": "above", "a": 95, "fill": GREEN}]})
    hint = [label for label in group(win, "Rules").findChildren(QLabel) if visible(label)
            and plain(label).startswith("Where two rules match a cell, the lower one wins")]
    assert len(hint) == 1, f"the Rules group does not say which rule wins: {said(win)}"
    assert hint[0].width() <= win.properties.viewport().width(), "the Rules hint runs past Properties' edge"
    label = next(t for t in group(win, "Table settings").findChildren(QLabel) if plain(t) == "Font:")
    assert darkest(hint[0]) > darkest(label) + 40, "the Rules hint is not grey (picture 7) beside a form label"
    assert f'"{name}"' in said(win), f"the line under the sample does not name {name!r} as typed: {said(win)}"
    clean(win)
