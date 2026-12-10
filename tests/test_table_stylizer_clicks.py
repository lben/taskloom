"""Clicking on the Table Stylizer's sample (stage 8a, work package 3b): TS-11, and TS-2, TS-3, TS-13 and TS-14 as the
clicks reach them. Every case of row 13 of "Combinations and edge values, 0.46.0": clicks on a cell's text and in its
empty space (inside the email page's layout table); on the "no rows" line, the "Showing N of M rows" note and beside
the table (nothing selected); two columns with different values ("mixed"); Ctrl and Shift across a hidden column (and
one the table lacks); each change one step of Undo and Redo; the same change in the form gives the same flow file; a
styled column missing after a re-run; columns renamed or reordered between runs; scrolled sideways then clicked; Ctrl +
over the sample; a click while a run is going; no mark of the selection in the output.

Driven through the real editor window (the `win` fixture: its own settings folder, made-up data from a Python Code
block, runs started with Run now). The sample is clicked as a user clicks it: QTest on its viewport, at points taken
from the table it shows (where Qt laid out each cell's text, and the cell's padding and borders from its format), the
sample scrolled first when the point is out of its view. Other controls are found by what they show or by an
accessible name, and set as the form's tests (tests/test_table_stylizer_editor.py) set them.

What the implementer must give, besides the names of tests/test_table_stylizer_editor.py (the visible texts are the
approved mockup's, notes/stages/stage-08-mockup, pictures 2 to 6, 12 and 14):
- The style bar: a widget whose accessible name is "Style bar", shown while something is selected and hidden while
  nothing is. A click on a header or a body cell selects its column; Ctrl (or Meta) adds or takes away a column; Shift
  selects the columns the sample shows from the last plain or Ctrl click to this one. A click on the "no rows" line,
  on the note under the table, or beside the table selects nothing (and ends a selection, as the mockup). The sample
  scrolls sideways in its own horizontal scroll bar (picture 1).
- In the bar: a QComboBox named "Scope", its current text "Column: <header text>" (one column), "<n> columns: <header
  text>, <header text>" (several, comma and space between), "The header row", "The body", "The stripes" or "The whole
  table"; buttons named "Fill" and "Text colour" (their menus list colours as the form's colour buttons do; the
  button's tooltip, text or accessible description says "mixed" when the selected cells differ), "Bold" (checkable,
  showing the look now: a header row is bold), "Line" (a menu "None", "Underline", "Strikethrough"), "Align left",
  "Align centre", "Align right", and the button "More…" (its text). For a number or date column: a QComboBox named
  "Number format" (General, Number, Currency, Percent, Date, Text, Custom) and the buttons "$", "%", "1,000",
  ".0→.00", ".00→.0" (their texts).
- More…: a widget named "More" (accessible name), its title a label "More for <header texts>", "More for the header
  row", "More for the body", "More for the stripes" or "More for the whole table". Form rows "Font:" (a list of the
  fonts by name: Arial, Verdana, Tahoma, Trebuchet MS, Georgia, Times New Roman, Courier New), "Size:", "Style:" (a
  toggle named "Italic"), "Case:" ("As typed", "UPPERCASE", "lowercase", "Capitalize Each Word"), "Letter spacing:",
  "Line height:", "Vertical:" (top, middle, bottom), "Wrap:" ("Wrap text", "Keep on one line"), "Pattern:" ("Grid",
  "Lines between rows", "Outside only", "None"), "Width:" (for a column a spin box; for the whole table a list "Fit
  the text", "Full width"; the one not for the scope disabled), "Position:" ("Left", "Centre"). Spin boxes named
  "Padding top", "Padding right", "Padding bottom", "Padding left" (a column's top and bottom absent or disabled);
  per side ("Top", "Right", "Bottom", "Left") a spin box "<Side> border width", a colour button "<Side> border colour"
  and a list "<Side> border style" (solid, dashed, dotted, double). For a number or date column the rows "Format:",
  "Decimals:" (a spin box and "thousands separator"), "Rounding:" (an item with "Cut"), "Marks:" ("1,234.56",
  "1.234,56", "1 234,56"), "Currency:" (an editable list of symbols with "€", and a list "before"/"after"),
  "Negatives:" (an item "(1,234.10)" and an "in red" tick), "Percent:" (an item with "already 0 to 100"), "Date:" (an
  item "8 Dec 2026" and a "with the time" tick) and "Custom:" (a text box, taken on Enter).
- The sample's right-click menu (picture 6): "Add a rule for this column…" (adds a rule on that column and opens it),
  "Style this column (<header text>)", "Hide this column" (on the last column shown: absent, not to be clicked, or
  changing nothing), "Select the header row", "Select the body", "Select the stripes", "Select the whole table",
  "Clear the look of <header text>" (keeps the column's header text and Show only). A right-click on a column not
  selected selects it first.

Unsettled, kept to few places: the percent text (PERCENT); the "%" button's decimals (Excel's 0, or the column's)."""

import copy
import os
import re
import time
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QTextCursor, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QApplication,  # noqa: E402
                               QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QMenu, QSpinBox, QWidget)

from tests.table_stylizer_output import read  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, BLACK, GREEN, MORE, NOT_HERE, PERCENT, QUICK, RED,  # noqa: E402
                                              body, button, cell_texts, choose, click, column_row, columns_view,
                                              config_of, counting_code, data_table, engine_html, enter, fill_of,
                                              first_char, fit, flow, grid, group, in_combo, in_spin_box, more_for,
                                              one, opened, pick_colour, plain, pointer_over, row, rule_box,
                                              rule_items, run_now, sample, select_column, table_code, table_settings,
                                              text_of, ticked, untick_show, visible, wait_for, wait_for_grid)

BAR = "Style bar"
SCOPE = "Scope"
MORE_PANEL = "More"
NUMBER_FORMAT = "Number format"
ADD_RULE = "Add a rule for this column…"
HIDE = "Hide this column"
NEGATIVE_RED = "#c00000"  # (the contract's colour of a negative number "in red")

TEAMS = ["Ingest", "Billing", "Search"]
THREE = {"team": TEAMS, "region": ["north", "south", "east"], "status": ["OK", "Late", "OK"]}


def runs_code(folder: Path, *tables: dict) -> str:
    """Run 1 makes the table tables[0], run 2 tables[1] (and so on; the last for every later run)."""
    return (f"import pathlib\n"
            f"mark = pathlib.Path({str(folder / 'runs.txt')!r})\n"
            f"n = int(mark.read_text()) + 1 if mark.exists() else 1\n"
            f"mark.write_text(str(n))\n"
            f"tables = {list(tables)!r}\n"
            f"table = pl.DataFrame(tables[min(n, len(tables)) - 1], strict=False)\n")


def ran(win, qtbot, tmp_path, code: str, config: dict | None = None, name: str = "flow.yaml"):
    """The flow opened and run once (Run now), with the Stylizer selected: its tab, once the sample shows a table."""
    tab = opened(win, flow(tmp_path / name, code, config), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: len(g) >= 1, "the sample shows no table")
    return tab


# --- where things are in the sample -----------------------------------------------------------------------------------

def rect_at(view, position: int) -> QRect:
    cursor = QTextCursor(view.document())
    cursor.setPosition(position)
    return view.cursorRect(cursor)  # (in the viewport: where it shows now, scrolled)


def column_of(table, header: str) -> int:
    headers = [text_of(table, 0, c) for c in range(table.columns())]
    assert header in headers, f"the sample has no column {header!r}: {headers}"
    return headers.index(header)


def text_span(view, table, r: int, c: int) -> tuple[QRect, QRect]:
    """Where the cell's text starts and where it ends."""
    cell = table.cellAt(r, c)
    return rect_at(view, cell.firstCursorPosition().position()), rect_at(view, cell.lastCursorPosition().position())


def edges(table, r: int, c: int) -> tuple[int, int]:
    """The cell's padding and border on its left and on its right (px)."""
    f = table.cellAt(r, c).format().toTableCellFormat()
    return round(f.leftPadding() + f.leftBorder()), round(f.rightPadding() + f.rightBorder())


def on_text(header: str, r: int):
    """The middle of the text of the cell in row r (0: the header row) of the column whose header shows `header`."""
    def where(view, table):
        first, last = text_span(view, table, r, column_of(table, header))
        if abs(first.center().y() - last.center().y()) > 2:  # (more lines: on the first)
            return QPoint(first.left() + 3, first.center().y())
        return QPoint((first.left() + last.right()) // 2, first.center().y())
    return where


def in_empty_space(header: str, r: int):
    """In the cell, right of its (left-aligned) text: halfway to the cell's right edge (the next cell's text start less
    that cell's padding and border)."""
    def where(view, table):
        c = column_of(table, header)
        first, last = text_span(view, table, r, c)
        start, _ = text_span(view, table, r, c + 1)
        edge = start.left() - edges(table, r, c + 1)[0]
        assert edge - last.right() >= 14, f"no empty space in {header!r}, row {r}: the test's data"
        return QPoint((last.right() + edge) // 2, first.center().y())
    return where


def in_top_padding(header: str, r: int):
    """In the cell's top padding, 3 px above its text."""
    def where(view, table):
        first, _ = text_span(view, table, r, column_of(table, header))
        return QPoint(first.left() + 2, first.top() - 3)
    return where


def on_line(text: str):
    """The middle of a line of the page that shows `text` (e.g. the note under the table)."""
    def where(view, table):
        found = view.document().find(text)
        assert not found.isNull(), f"the sample does not show {text!r}: {view.toPlainText()[-300:]!r}"
        start, end = rect_at(view, found.selectionStart()), rect_at(view, found.selectionEnd())
        return QPoint((start.left() + end.right()) // 2, start.center().y())
    return where


def under_line(text: str):
    """8 px under the line showing `text`: the page's own space under it (the email's layout table)."""
    def where(view, table):
        found = view.document().find(text)
        assert not found.isNull(), f"the sample does not show {text!r}"
        start = rect_at(view, found.selectionStart())
        return QPoint(start.left() + 4, start.bottom() + 8)
    return where


def left_of_table(view, table) -> QPoint:
    """6 px left of the table, in the page's own margin (the email's layout table)."""
    first, _ = text_span(view, table, 1, 0)
    edge = first.left() - edges(table, 1, 0)[0]
    assert edge >= 8, f"the table starts {edge} px from the sample's edge: no page margin left of it"
    return QPoint(edge - 6, first.center().y())


def right_of_table(view, table) -> QPoint:
    """30 px right of the table (its last column's widest text, padding and border), in the page beside it."""
    c = table.columns() - 1
    right = max(text_span(view, table, r, c)[1].right() + edges(table, r, c)[1] for r in range(table.rows()))
    first, _ = text_span(view, table, 1, c)
    return QPoint(right + 30, first.center().y())


def reach(win, where) -> QPoint:
    """The point, in the sample's viewport; the sample scrolled to it first when it is out of view."""
    view = sample(win)
    point = where(view, data_table(win))
    area = view.viewport().rect()
    if not area.contains(point):
        for bar, at, size in ((view.horizontalScrollBar(), point.x(), area.width()),
                              (view.verticalScrollBar(), point.y(), area.height())):
            if not 0 <= at < size:
                bar.setValue(bar.value() + at - size // 2)
        settle()
        view = sample(win)
        point = where(view, data_table(win))
    assert view.viewport().rect().contains(point), f"{point} cannot be brought into the sample's view"
    return point


def click_sample(win, where, modifiers=Qt.NoModifier):
    point = reach(win, where)
    QTest.mouseClick(sample(win).viewport(), Qt.LeftButton, modifiers, point)
    settle()


def as_shown(text: str) -> str:
    """A menu item's or a button's text as Qt shows it: an & marks the next character as its shortcut and is not
    shown, so && shows one &."""
    return re.sub(r"&(.)", r"\1", text, flags=re.S)


def right_click(win, qtbot, where, choose_item: str | None = None, offered: bool = True,
                shown: bool = False) -> dict[str, bool]:
    """Right-click the sample at `where`, as you would, then click the menu's item `choose_item` when it can be
    clicked (offered: the menu must list it); the menu is closed when nothing is to be chosen. What the menu listed:
    {item text: can be clicked}, each text with every & taken out (shown: as Qt shows it, as_shown)."""
    text_of_item = as_shown if shown else (lambda text: text.replace("&", ""))
    at = reach(win, where)
    viewport = sample(win).viewport()
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.RightButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(viewport, QMouseEvent(kind, QPointF(at), QPointF(viewport.mapToGlobal(at)),
                                                     Qt.RightButton, buttons, Qt.NoModifier))
    settle()
    at = reach(win, where)  # (the press may have selected the column: the sample may be shown again)
    viewport = sample(win).viewport()
    listed, done, deadline = {}, [], [time.monotonic() + 5]

    def close_menus():  # (never leave a menu waiting for a click)
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QMenu) and widget.isVisible():
                widget.close()

    def look():  # (a menu can wait for its click inside the right-click)
        if done:
            return
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if time.monotonic() < deadline[0]:
                QTimer.singleShot(20, look)
                return
        else:
            actions = [a for a in popup.actions() if a.text()]
            listed.update({text_of_item(a.text()): a.isEnabled() for a in actions})
            chosen = next((a for a in actions if text_of_item(a.text()) == choose_item and a.isEnabled()), None)
            if chosen is not None:
                QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(chosen).center())
        done.append(True)
        close_menus()

    QTimer.singleShot(0, look)
    QApplication.sendEvent(viewport, QContextMenuEvent(QContextMenuEvent.Mouse, at, viewport.mapToGlobal(at)))
    qtbot.waitUntil(lambda: bool(done), timeout=20_000)
    settle()
    assert listed, "a right-click on the sample opened no menu"
    if choose_item is not None and offered and listed.get(choose_item) is None:
        raise AssertionError(f"the right-click menu has no {choose_item!r}: {list(listed)}")
    return listed


# --- the style bar and More… ------------------------------------------------------------------------------------------

def bars(win) -> list[QWidget]:
    return [w for w in body(win).findChildren(QWidget) if w.accessibleName() == BAR and visible(w)]


def bar(win) -> QWidget:
    found = bars(win)
    assert len(found) == 1, f"Properties shows {len(found)} style bars (a widget named {BAR!r})"
    return found[0]


def scope_box(win) -> QComboBox:
    return one(bar(win).findChildren(QComboBox), QComboBox, SCOPE)


def selection_of(win):
    """What is selected: None (no style bar), the selected columns' header texts (a list, as the Scope box says
    them), or the Scope box's text (a wider scope)."""
    if not bars(win):
        return None
    text = scope_box(win).currentText()
    if text.startswith("Column: "):
        return [text[len("Column: "):]]
    several = re.fullmatch(r"(\d+) columns: (.+)", text)
    if several and int(several.group(1)) == len(several.group(2).split(", ")):
        return several.group(2).split(", ")
    return text


def selects(win, expected, what: str):
    """Wait until `expected` is selected (a list of header texts: in any order)."""
    def now():
        got = selection_of(win)
        return sorted(got) if isinstance(got, list) and isinstance(expected, list) else got
    want = sorted(expected) if isinstance(expected, list) else expected
    wait_for(lambda: now() == want, QUICK, lambda: f"{what}: selected {selection_of(win)!r}, not {expected!r}")


def in_bar(win, kind, name: str):
    return one(bar(win).findChildren(kind), kind, name)


def bar_colour(win, name: str, colour: str):
    pick_colour(in_bar(win, QAbstractButton, name), colour)


def bar_press(win, name: str):
    click(in_bar(win, QAbstractButton, name))


def bar_line(win, text: str):
    listed = in_bar(win, QAbstractButton, "Line").menu()
    assert listed is not None, "the bar's Line button has no menu"
    found = [a for a in listed.actions() if a.text().replace("&", "") == text]
    assert found, f"{text!r} is not in Line's menu: {[a.text() for a in listed.actions()]}"
    found[0].trigger()
    settle()


def set_scope(win, text: str):
    choose(scope_box(win), text)
    selects(win, text, f"the Scope box set to {text!r}")


def choose_like(combo: QComboBox, wanted: str):
    """Pick the item that reads `wanted` (or, if none, the one item holding it, any case)."""
    texts = [combo.itemText(i) for i in range(combo.count())]
    found = ([t for t in texts if t == wanted] or [t for t in texts if t.lower() == wanted.lower()]
             or [t for t in texts if wanted.lower() in t.lower()])
    assert len(found) == 1, f"{wanted!r} is not offered once: {texts}"
    choose(combo, found[0])


def mixed(widget: QWidget) -> bool:
    return "mixed" in " ".join((widget.toolTip(), getattr(widget, "text", lambda: "")(),
                                widget.accessibleDescription())).lower()


def panels(win) -> list[QWidget]:
    return [w for w in body(win).findChildren(QWidget) if w.accessibleName() == MORE_PANEL and visible(w)]


def more(win) -> QWidget:
    """More… for what is selected: opened from the bar if it is not open."""
    if not panels(win):
        bar_press(win, MORE)
    found = panels(win)
    assert len(found) == 1, f"Properties shows {len(found)} More panels (a widget named {MORE_PANEL!r})"
    return found[0]


def more_title(win) -> str:
    titles = [plain(t) for t in more(win).findChildren(QLabel) if visible(t) and plain(t).startswith("More for ")]
    assert len(titles) == 1, f"More shows {len(titles)} titles 'More for …'"
    return titles[0]


def widgets_in(item) -> list[QWidget]:
    if item is None:
        return []
    if item.widget() is not None:
        return [item.widget(), *item.widget().findChildren(QWidget)]
    if item.layout() is not None:
        return [w for i in range(item.layout().count()) for w in widgets_in(item.layout().itemAt(i))]
    return []


def fields(root: QWidget, label: str) -> list[QWidget]:
    """The widgets of every form row labelled `label` in `root` (More… has two rows "Width:")."""
    found = []
    for form in root.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            name, field = form.itemAt(r, QFormLayout.LabelRole), form.itemAt(r, QFormLayout.FieldRole)
            if name and isinstance(name.widget(), QLabel) and plain(name.widget()) == label and visible(name.widget()):
                found += widgets_in(field)
    return found or row(root, label)


def in_more(win, label: str, kind, text: str | None = None) -> QWidget:
    """The enabled control of `kind` in More…'s row `label`."""
    found = [w for w in fields(more(win), label) if isinstance(w, kind) and w.isEnabled()
             and not (kind is not QComboBox and in_combo(w)) and not (kind is QLineEdit and in_spin_box(w))]
    return one(found, kind, text)


def named(win, kind, name: str) -> QWidget:
    return one([w for w in more(win).findChildren(kind) if w.accessibleName() == name], kind, name)


def more_choose(win, label: str, wanted: str):
    choose_like(in_more(win, label, QComboBox), wanted)


def more_enter(win, label: str, value):
    enter(in_more(win, label, QAbstractSpinBox), value)


def more_tick(win, label: str, text: str):
    """Tick the row's box `text` (left as it is if it is ticked)."""
    box = in_more(win, label, QCheckBox, text)
    if not box.isChecked():
        click(box)


def column_texts(win, header: str) -> list[str]:
    shown = grid(win)
    c = shown[0].index(header)
    return [r[c] for r in shown[1:]]


# --- row 13: clicks on a cell's text and in its empty space -----------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_a_click_on_a_cells_text_or_its_empty_space_selects_its_column(win, qtbot, tmp_path):
    """Inside the email page's layout table: a click on a header's text, in a header's empty space, on a body cell's
    text, in a body cell's empty space and in a cell's top padding each selects that cell's column (the Scope box says
    "Column: <header text>"); the bar then styles that column (Bold: columns.<name>.bold)."""
    notes = ["ok", "Retried twice before the load finished", "fine"]
    tab = ran(win, qtbot, tmp_path, table_code({"team": TEAMS, "notes": notes, "status": ["OK", "Late", "OK"]}))
    assert not bars(win), f"a style bar shows before any click: {selection_of(win)!r}"

    for where, column, what in ((on_text("team", 0), "team", "the header's text"),
                                (in_empty_space("notes", 0), "notes", "a header's empty space"),
                                (on_text("status", 2), "status", "a body cell's text"),
                                (in_empty_space("notes", 1), "notes", "a body cell's empty space"),
                                (in_top_padding("team", 3), "team", "a cell's top padding")):
        click_sample(win, where)
        selects(win, [column], f"a click on {what} of {column!r}")
    assert config_of(tab) == {}, f"a click changed the settings: {config_of(tab)}"

    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"team": {"bold": True}}}, config_of(tab)
    clean(win)


# --- row 13: the "no rows" line, the note and beside the table --------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_a_click_on_the_no_rows_line_selects_nothing_and_a_header_still_selects_its_column(win, qtbot, tmp_path):
    """An empty table shows its header row and "no rows" across it: a click on "no rows" selects nothing; a click on
    a header selects its column."""
    code = "table = pl.DataFrame({'team': ['x'], 'notes': ['y']}).head(0)\n"
    ran(win, qtbot, tmp_path, code)
    wait_for_grid(win, lambda g: g and g[0] == ["team", "notes"], "the empty table's header row does not show")

    click_sample(win, on_line("no rows"))
    assert not bars(win), f"a click on 'no rows' selected {selection_of(win)!r}"
    click_sample(win, on_text("notes", 0))
    selects(win, ["notes"], "a click on a header of the empty table")


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-5")
def test_a_click_on_the_note_or_beside_the_table_selects_nothing(win, qtbot, tmp_path):
    """Only the first 3 of 7 rows: the sample shows the email's note "Showing 3 of 7 rows." under the table. A click on
    the note, in the page's margin left of the table, right of the table, or under the note (each in the email's
    layout table, not the Stylizer's) selects nothing; a click on a cell then selects its column, and a click beside
    the table ends that selection."""
    columns = {"team": TEAMS + ["Reports", "Payroll", "Mobile", "Archive"], "n": [1, 2, 3, 4, 5, 6, 7]}
    ran(win, qtbot, tmp_path, table_code(columns), {"first_rows": 3})
    wait_for_grid(win, lambda g: len(g) == 4, "the sample does not show the first 3 rows")

    for where, what in ((on_line("Showing 3 of 7 rows"), "the note"), (left_of_table, "the margin left of the table"),
                        (right_of_table, "the page right of the table"),
                        (under_line("Showing 3 of 7 rows"), "the page under the note")):
        click_sample(win, where)
        assert not bars(win), f"a click on {what} selected {selection_of(win)!r}"

    click_sample(win, on_text("team", 2))
    selects(win, ["team"], "a click on a cell")
    click_sample(win, right_of_table)
    wait_for(lambda: not bars(win), QUICK, lambda: f"a click beside the table left {selection_of(win)!r} selected")


# --- row 13: Ctrl and Shift across a hidden column --------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-14")
def test_ctrl_and_shift_select_across_a_hidden_column_and_one_the_table_lacks(win, qtbot, tmp_path):
    """owner is hidden and cost (in the order, between them) is not in this table: the sample shows team, region,
    status. Shift from team to status selects those three, not owner nor cost; a plain click then Ctrl selects status
    and team, over the hidden owner; Bold then makes those two bold and leaves owner's and cost's settings as they
    were."""
    columns = {"team": TEAMS, "owner": ["ann", "bo", "cy"], "region": ["north", "south", "east"],
               "status": ["OK", "Late", "OK"]}
    config = {"columns": {"owner": {"show": False}, "cost": {"bold": False}},
              "order": ["team", "owner", "cost", "region", "status"]}
    tab = ran(win, qtbot, tmp_path, table_code(columns), config)
    wait_for_grid(win, lambda g: g and g[0] == ["team", "region", "status"], "the hidden column shows")

    click_sample(win, on_text("team", 0))
    click_sample(win, on_text("status", 0), Qt.ShiftModifier)
    selects(win, ["team", "region", "status"], "Shift from team to status")
    click_sample(win, on_text("status", 1))
    click_sample(win, on_text("team", 1), Qt.ControlModifier)
    selects(win, ["team", "status"], "Ctrl on team after status")
    click_sample(win, on_text("region", 2), Qt.ControlModifier)
    click_sample(win, on_text("region", 0), Qt.ControlModifier)
    selects(win, ["team", "status"], "Ctrl on region twice")

    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"owner": {"show": False}, "cost": {"bold": False}, "team": {"bold": True},
                                          "status": {"bold": True}},
                              "order": ["team", "owner", "cost", "region", "status"]}, config_of(tab)
    clean(win)


# --- row 13: two columns with different values ------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_two_columns_with_different_values_show_mixed_and_one_control_changes_only_its_setting(win, qtbot, tmp_path):
    """team is filled green and centred, region amber: with both selected the Fill button says "mixed"; Bold makes
    both bold and keeps their fills; Fill red then fills both and keeps team's centring."""
    config = {"columns": {"team": {"fill": GREEN, "align": "center"}, "region": {"fill": AMBER}}}
    tab = ran(win, qtbot, tmp_path, table_code(THREE), config)

    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on team")
    assert not mixed(in_bar(win, QAbstractButton, "Fill")), "one column's fill shows as mixed"
    click_sample(win, on_text("region", 1), Qt.ControlModifier)
    selects(win, ["team", "region"], "Ctrl on region")
    assert mixed(in_bar(win, QAbstractButton, "Fill")), "the Fill button does not say mixed for green and amber"

    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"team": {"fill": GREEN, "align": "center", "bold": True},
                                          "region": {"fill": AMBER, "bold": True}}}, config_of(tab)
    bar_colour(win, "Fill", RED)
    assert config_of(tab) == {"columns": {"team": {"fill": RED, "align": "center", "bold": True},
                                          "region": {"fill": RED, "bold": True}}}, config_of(tab)
    wait_for(lambda: [fill_of(data_table(win), 1, c) for c in range(2)] == [RED, RED], QUICK,
             lambda: f"the sample's fills: {[fill_of(data_table(win), 1, c) for c in range(3)]}")
    clean(win)


# --- TS-11: the scope widens; every look setting from the bar or More… ------------------------------------------------

SIDES = {"top": (2, RED, "dashed"), "right": (1, GREEN, "dotted"), "bottom": (3, BLACK, "double"),
         "left": (4, AMBER, "solid")}
EVERY = {  # scope: (the Scope box's text, More's title, the bar's and More's values, the settings they give)
    "column": ("Column: team", "More for team",
               {"fill": GREEN, "line": "Underline", "align": "Align centre", "font": "Georgia", "size": 15,
                "case": "UPPERCASE", "letter_spacing": 2, "line_height": 20, "valign": "top",
                "padding": {"left": 4, "right": 6}, "wrap": "Keep on one line", "width": 120},
               {"fill": GREEN, "color": BLACK, "bold": True, "line": "underline", "align": "center",
                "font": "Georgia", "size": 15, "italic": True, "case": "upper", "letter_spacing": 2, "line_height": 20,
                "valign": "top", "padding_left": 4, "padding_right": 6, "wrap": "one_line", "width": 120}),
    "header": ("The header row", "More for the header row",
               {"fill": AMBER, "line": "Underline", "align": "Align centre", "font": "Verdana", "size": 16,
                "case": "lowercase", "letter_spacing": 1, "line_height": 22, "valign": "bottom",
                "padding": {"top": 8, "right": 9, "bottom": 7, "left": 11}},
               {"fill": AMBER, "color": BLACK, "bold": False, "line": "underline", "align": "center",
                "font": "Verdana", "size": 16, "italic": True, "case": "lower", "letter_spacing": 1, "line_height": 22,
                "valign": "bottom", "padding_top": 8, "padding_right": 9, "padding_bottom": 7, "padding_left": 11}),
    "body": ("The body", "More for the body",
             {"fill": GREEN, "line": "Strikethrough", "align": "Align right", "font": "Tahoma", "size": 12,
              "case": "Capitalize Each Word", "letter_spacing": 3, "line_height": 18, "valign": "top",
              "padding": {"top": 3, "right": 4, "bottom": 7, "left": 6}},
             {"fill": GREEN, "color": BLACK, "bold": True, "line": "strikethrough", "align": "right", "font": "Tahoma",
              "size": 12, "italic": True, "case": "capitalize", "letter_spacing": 3, "line_height": 18,
              "valign": "top", "padding_top": 3, "padding_right": 4, "padding_bottom": 7, "padding_left": 6}),
    "table": ("The whole table", "More for the whole table",
              {"fill": RED, "line": "Underline", "align": "Align centre", "font": "Courier New", "size": 14,
               "case": "UPPERCASE", "letter_spacing": 1, "line_height": 19, "valign": "bottom",
               "padding": {"top": 2, "right": 3, "bottom": 4, "left": 5}, "pattern": "Lines between rows",
               "table_width": "Full width", "position": "Centre"},
              {"fill": RED, "color": BLACK, "bold": True, "line": "underline", "align": "center",
               "font": "Courier New", "size": 14, "italic": True, "case": "upper", "letter_spacing": 1,
               "line_height": 19, "valign": "bottom", "padding_top": 2, "padding_right": 3, "padding_bottom": 4,
               "padding_left": 5, "borders": "rows", "width": "full", "position": "center"}),
}
WHERE = {"column": lambda c: c["columns"]["team"], "header": lambda c: c["header"], "body": lambda c: c["body"],
         "table": lambda c: c["table"]}
SHOWS = {"column": (1, 0, GREEN), "header": (0, 0, AMBER), "body": (1, 0, GREEN), "table": (1, 0, RED)}


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-2")
@pytest.mark.parametrize("scope", list(EVERY))
def test_every_look_setting_is_set_from_the_bar_or_more_for_each_scope(win, qtbot, tmp_path, scope):
    """A click on team's header, then the Scope box (the header row, the body, the whole table): from the bar, Fill,
    Text colour, Bold (the header row is bold already: Bold takes it off), Line and an alignment; from More…, font,
    size, italic, case, letter spacing, line height, vertical alignment, padding (a column: left and right only), each
    side's border width, colour and style, and for a column its wrap and width, for the whole table its pattern, width
    and position. Each is written where the scope keeps it, and only those keys; the sample shows the fill."""
    text, title, values, expected = EVERY[scope]
    tab = ran(win, qtbot, tmp_path, table_code({"team": TEAMS, "region": ["north", "south", "east"],
                                                "runs": [1240, 860, 2315]}))
    click_sample(win, on_text("team", 0))
    selects(win, ["team"], "a click on team's header")
    if scope != "column":
        set_scope(win, text)
    assert scope_box(win).currentText() == text

    bar_colour(win, "Fill", values["fill"])
    bar_colour(win, "Text colour", BLACK)
    bar_press(win, "Bold")
    bar_line(win, values["line"])
    bar_press(win, values["align"])
    assert more_title(win) == title, more_title(win)
    more_choose(win, "Font:", values["font"])
    more_enter(win, "Size:", values["size"])
    click(one(more(win).findChildren(QAbstractButton), QAbstractButton, "Italic"))
    more_choose(win, "Case:", values["case"])
    more_enter(win, "Letter spacing:", values["letter_spacing"])
    more_enter(win, "Line height:", values["line_height"])
    more_choose(win, "Vertical:", values["valign"])
    for side, value in values["padding"].items():
        enter(named(win, QAbstractSpinBox, f"Padding {side}"), value)
    for side, (width, colour, style) in SIDES.items():
        enter(named(win, QAbstractSpinBox, f"{side.capitalize()} border width"), width)
        pick_colour(named(win, QAbstractButton, f"{side.capitalize()} border colour"), colour)
        choose_like(named(win, QComboBox, f"{side.capitalize()} border style"), style)
    if scope == "column":
        assert not [w for w in more(win).findChildren(QAbstractSpinBox) if w.accessibleName() in (
            "Padding top", "Padding bottom") and visible(w) and w.isEnabled()], "a column's top padding can be set"
        more_choose(win, "Wrap:", values["wrap"])
        more_enter(win, "Width:", values["width"])
    if scope == "table":
        more_choose(win, "Pattern:", values["pattern"])
        more_choose(win, "Width:", values["table_width"])
        more_choose(win, "Position:", values["position"])

    sides = {f"border_{side}": {"width": w, "style": s, "color": c} for side, (w, c, s) in SIDES.items()}
    written = config_of(tab)
    assert WHERE[scope](written) == {**expected, **sides}, WHERE[scope](written)
    assert len(written) == 1 and (scope != "column" or list(written["columns"]) == ["team"]), written
    r, c, fill = SHOWS[scope]
    wait_for(lambda: fill_of(data_table(win), r, c) == fill, QUICK,
             lambda: f"the sample's cell ({r}, {c}) is filled {fill_of(data_table(win), r, c)}, not {fill}")
    clean(win)


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-2")
def test_more_sets_a_letter_spacing_with_one_decimal_and_the_email_shows_it(win, qtbot, tmp_path, monkeypatch):
    """TS-2 (letter spacing 0 to 20 px, one decimal allowed) from TS-11's More…: a click on a team cell, then More…'s
    Letter spacing 0.5. The flow holds team's letter_spacing 0.5, More… shows 0.5 again, and, saved, the run's Html
    gives team's body cells letter-spacing 0.5px and region's none of it."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on team")

    more_enter(win, "Letter spacing:", 0.5)
    assert config_of(tab) == {"columns": {"team": {"letter_spacing": 0.5}}}, (
        f"More…'s Letter spacing 0.5 is not written as letter_spacing 0.5: {config_of(tab)}")
    shown = in_more(win, "Letter spacing:", QAbstractSpinBox).value()
    assert shown == 0.5, f"More…'s Letter spacing shows {shown}, not 0.5"

    menu(win, "Save").trigger()
    settle()
    table = read(engine_html(win, tmp_path / "flow.yaml"))
    assert [c.style.get("letter-spacing") for c in table.column("team")] == ["0.5px"] * 3, table.column("team")
    assert all(c.style.get("letter-spacing") in (None, "0px") for c in table.column("region")), table.column("region")
    clean(win)


@pytest.mark.invariant("TS-11")
def test_the_scope_widened_to_the_stripes_fills_every_second_row(win, qtbot, tmp_path):
    """A click on a cell, then the Scope box's "The stripes": More… is "More for the stripes"; Fill green is the
    stripes' fill, on the 2nd body row and not the 1st."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("region", 2))
    set_scope(win, "The stripes")
    assert more_title(win) == "More for the stripes", more_title(win)

    bar_colour(win, "Fill", GREEN)
    assert config_of(tab) == {"stripes": {"fill": GREEN}}, config_of(tab)
    wait_for(lambda: fill_of(data_table(win), 2, 0) == GREEN and fill_of(data_table(win), 1, 0) != GREEN, QUICK,
             lambda: f"the rows' fills: {[fill_of(data_table(win), r, 0) for r in (1, 2, 3)]}")
    clean(win)


# --- TS-13 through the bar and More… ----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-13")
def test_the_bars_number_format_and_quick_buttons_change_the_clicked_columns_format(win, qtbot, tmp_path):
    """amount (1234.5, 99.125) clicked: the bar's Number format "Number" shows 1,234.50 and 99.13 (rounded as Excel);
    "1,000" takes the thousands separator off; ".0→.00" adds a decimal; ".00→.0" twice leaves one; "$" makes it
    Currency. share (0.955, 0.5) clicked: "%" makes it Percent."""
    columns = {"item": ["Paper", "Toner"], "amount": [1234.5, 99.125], "share": [0.955, 0.5]}
    tab = ran(win, qtbot, tmp_path, table_code(columns))
    click_sample(win, on_text("amount", 1))
    selects(win, ["amount"], "a click on amount")

    def shows(texts, what):
        wait_for(lambda: column_texts(win, "amount") == texts, QUICK,
                 lambda: f"{what}: amount shows {column_texts(win, 'amount')}, not {texts}")

    choose(in_bar(win, QComboBox, NUMBER_FORMAT), "Number")
    shows(["1,234.50", "99.13"], "Number")
    bar_press(win, "1,000")
    shows(["1234.50", "99.13"], "1,000")
    bar_press(win, ".0→.00")
    shows(["1234.500", "99.125"], "a decimal added")
    bar_press(win, ".00→.0")
    bar_press(win, ".00→.0")
    shows(["1234.5", "99.1"], "two decimals taken away")
    assert config_of(tab) == {"columns": {"amount": {"number": {"format": "number", "thousands": False,
                                                                "decimals": 1}}}}, config_of(tab)
    bar_press(win, "$")
    assert config_of(tab)["columns"]["amount"]["number"]["format"] == "currency", config_of(tab)
    wait_for(lambda: all(t.startswith("$") for t in column_texts(win, "amount")), QUICK,
             lambda: f"$: amount shows {column_texts(win, 'amount')}")

    click_sample(win, on_text("share", 1))
    selects(win, ["share"], "a click on share")
    bar_press(win, "%")
    assert config_of(tab)["columns"]["share"]["number"]["format"] == "percent", config_of(tab)
    percent = [re.escape(PERCENT).replace(r"\{\}", "{}").format(n) for n in (r"9[56](\.\d+)?", r"50(\.0+)?")]
    wait_for(lambda: all(re.fullmatch(p, t) for p, t in zip(percent, column_texts(win, "share"))), QUICK,
             lambda: f"%: share shows {column_texts(win, 'share')}")
    clean(win)


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-13")
def test_more_sets_every_number_format_setting_of_a_clicked_column(win, qtbot, tmp_path):
    """From More… of a clicked column: cost as Currency, cut, marks 1.234,56, € after, negatives in brackets and in
    red; share as Percent of values already 0 to 100 with 1 decimal; weight as Custom "{:,.2f} kg"; when as Date
    "8 Dec 2026" with the time. Each is written to the column's number settings and shows in the sample."""
    code = ("import datetime as dt\n"
            "table = pl.DataFrame({'item': ['Paper', 'Toner'], 'cost': [1234.5, -150.456], 'share': [95.5, 50.0], "
            "'weight': [1234.5, 2.0], 'when': [dt.datetime(2026, 12, 8, 7, 0), dt.datetime(2026, 12, 9, 18, 30)]})\n")
    tab = ran(win, qtbot, tmp_path, code)

    click_sample(win, on_text("cost", 1))
    assert more_title(win) == "More for cost", more_title(win)
    more_choose(win, "Format:", "Currency")
    more_choose(win, "Rounding:", "Cut")
    more_choose(win, "Marks:", "1.234,56")
    lists = [w for w in fields(more(win), "Currency:") if isinstance(w, QComboBox) and w.isEnabled()]
    symbols = [w for w in lists if "€" in [w.itemText(i) for i in range(w.count())]]
    places = [w for w in lists if "after" in [w.itemText(i) for i in range(w.count())]]
    assert len(symbols) == 1 and len(places) == 1, "Currency: has no list of symbols with € and before/after"
    choose(symbols[0], "€")
    choose(places[0], "after")
    more_choose(win, "Negatives:", "(1,234.10)")
    more_tick(win, "Negatives:", "in red")
    assert config_of(tab)["columns"]["cost"] == {"number": {
        "format": "currency", "rounding": "cut", "marks": "1.234,56", "symbol": "€", "symbol_at": "after",
        "negatives": "brackets", "negatives_red": True}}, config_of(tab)
    wait_for(lambda: column_texts(win, "cost")[0] == "1.234,50 €", QUICK,
             lambda: f"cost shows {column_texts(win, 'cost')}")
    negative = column_texts(win, "cost")[1]
    assert negative.startswith("(") and "150,45" in negative, negative
    c = grid(win)[0].index("cost")
    assert first_char(data_table(win), 2, c).foreground().color().name() == NEGATIVE_RED

    click_sample(win, on_text("share", 1))
    assert more_title(win) == "More for share", more_title(win)
    more_choose(win, "Format:", "Percent")
    more_choose(win, "Percent:", "already 0 to 100")
    more_enter(win, "Decimals:", 1)
    wait_for(lambda: column_texts(win, "share") == [PERCENT.format("95.5"), PERCENT.format("50.0")], QUICK,
             lambda: f"share shows {column_texts(win, 'share')}")

    click_sample(win, on_text("weight", 1))
    more_choose(win, "Format:", "Custom")
    line = in_more(win, "Custom:", QLineEdit)
    line.selectAll()
    QTest.keyClicks(line, "{:,.2f} kg")
    QTest.keyClick(line, Qt.Key_Return)
    settle()
    wait_for(lambda: column_texts(win, "weight") == ["1,234.50 kg", "2.00 kg"], QUICK,
             lambda: f"weight shows {column_texts(win, 'weight')}")

    click_sample(win, on_text("when", 1))
    more_choose(win, "Format:", "Date")
    more_choose(win, "Date:", "8 Dec 2026")
    more_tick(win, "Date:", "with the time")
    wait_for(lambda: column_texts(win, "when") == ["8 Dec 2026 07:00", "9 Dec 2026 18:30"], QUICK,
             lambda: f"when shows {column_texts(win, 'when')}")

    written = config_of(tab)["columns"]
    assert written["share"] == {"number": {"format": "percent", "percent": "hundred", "decimals": 1}}, written
    assert written["weight"] == {"number": {"format": "custom", "custom": "{:,.2f} kg"}}, written
    assert written["when"] == {"number": {"format": "date", "date": "8 Dec 2026", "time": True}}, written
    clean(win)


# --- TS-11: the right-click menu --------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-3")
def test_the_right_click_menu_selects_the_column_and_adds_a_rule_for_it(win, qtbot, tmp_path):
    """A right-click on region's body cell, nothing selected: it selects region and its menu lists picture 6's items;
    "Add a rule for this column…" adds a rule on region and opens it."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    listed = right_click(win, qtbot, on_text("region", 2), ADD_RULE)

    assert {ADD_RULE, "Style this column (region)", HIDE, "Select the header row", "Select the body",
            "Select the stripes", "Select the whole table", "Clear the look of region"} <= set(listed), list(listed)
    selects(win, ["region"], "a right-click on region")
    assert [rule["columns"] for rule in config_of(tab).get("rules", [])] == [["region"]], config_of(tab)
    assert len(rule_items(win)) == 1, rule_items(win)
    assert rule_box(win).title() == "Rule 1 of 1"
    clean(win)


@pytest.mark.invariant("TS-11")
def test_the_right_click_menu_widens_and_narrows_the_scope(win, qtbot, tmp_path):
    """From the right-click menu on Team's header: "Select the header row", "Select the body", "Select the stripes",
    "Select the whole table" set the Scope box so; "Style this column (Team)" brings it back to the column."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE), {"columns": {"team": {"header": "Team"}}})

    for item, scope in (("Select the header row", "The header row"), ("Select the body", "The body"),
                        ("Select the stripes", "The stripes"), ("Select the whole table", "The whole table"),
                        ("Style this column (Team)", ["Team"])):
        right_click(win, qtbot, on_text("Team", 0), item)
        selects(win, scope, item)
    assert config_of(tab) == {"columns": {"team": {"header": "Team"}}}, config_of(tab)


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-14")
def test_hide_this_column_hides_it_and_the_last_column_shown_cannot_be_hidden(win, qtbot, tmp_path):
    """"Hide this column" on region: Show unticked (columns.region.show false), gone from the sample; then on status;
    team is then the only column shown, and its "Hide this column" changes nothing."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))

    right_click(win, qtbot, on_text("region", 1), HIDE)
    assert config_of(tab) == {"columns": {"region": {"show": False}}}, config_of(tab)
    assert not ticked(win, "region")
    wait_for_grid(win, lambda g: g and g[0] == ["team", "status"], "the hidden column still shows")
    right_click(win, qtbot, on_text("status", 0), HIDE)
    wait_for_grid(win, lambda g: g and g[0] == ["team"], "status still shows")

    before = copy.deepcopy(config_of(tab))
    right_click(win, qtbot, on_text("team", 1), HIDE, offered=False)
    win.message_boxes.clear()  # (refused, maybe saying so)
    assert config_of(tab) == before and ticked(win, "team"), config_of(tab)
    assert grid(win)[0] == ["team"], grid(win)[0]
    clean(win)


@pytest.mark.invariant("TS-11")
def test_clear_the_look_keeps_only_the_header_text_and_show(win, qtbot, tmp_path):
    """"Clear the look of Team" leaves team's header text only; region's settings and the rule on team stay."""
    rule = {"columns": ["team"], "kind": "is_empty", "fill": RED}
    config = {"columns": {"team": {"header": "Team", "fill": GREEN, "bold": True, "width": 120, "align": "center"},
                          "region": {"fill": AMBER}}, "rules": [rule]}
    tab = ran(win, qtbot, tmp_path, table_code(THREE), config)

    right_click(win, qtbot, on_text("Team", 0), "Clear the look of Team")
    assert config_of(tab) == {"columns": {"team": {"header": "Team"}, "region": {"fill": AMBER}},
                              "rules": [rule]}, config_of(tab)
    wait_for(lambda: fill_of(data_table(win), 1, 0) != GREEN, QUICK, "team is still filled green")
    clean(win)


@pytest.mark.invariant("TS-6")
@pytest.mark.invariant("TS-11")
def test_a_column_name_holding_an_ampersand_shows_as_written_in_the_menu_and_on_the_buttons(win, qtbot, tmp_path,
                                                                                           monkeypatch):
    """TS-6 (column names show as text, as typed): a column named R&D. Its right-click menu shows "Style this column
    (R&D)" and "Clear the look of R&D"; "Add a rule for this column…" opens the rule, whose "the cells of R&D" button
    shows the name as written; and no button Properties then shows (the style bar's, the rule's) shows the name
    without its & (Qt reads one & in a menu item's or a button's text as a shortcut mark, and does not show it)."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    ran(win, qtbot, tmp_path, table_code({"R&D": [1, 2, 3], "team": TEAMS}))

    listed = right_click(win, qtbot, on_text("R&D", 0), shown=True)
    right_click(win, qtbot, on_text("R&D", 1), ADD_RULE)
    buttons = sorted({as_shown(b.text()) for b in body(win).findChildren(QAbstractButton) if visible(b) and b.text()})

    problems = [f"the menu shows no {item!r}: {list(listed)}" for item in ("Style this column (R&D)",
                                                                           "Clear the look of R&D")
                if item not in listed]
    if "the cells of R&D" not in buttons:
        problems.append(f"the rule shows no button 'the cells of R&D': {buttons}")
    problems += [f"a button shows {text!r}" for text in buttons if "RD" in text]
    assert not problems, "\n".join(problems)
    clean(win)


# --- row 13: each change one step of Undo and Redo --------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_each_change_from_the_bar_more_and_the_menu_is_one_step_of_undo_and_redo(win, qtbot, tmp_path):
    """Clicks that only select (a click, Ctrl, Shift, the Scope box, opening More…) change nothing and leave no Undo
    step; each change (Bold, a size for two columns at once, the header row's fill, a rule added, a column hidden, a
    look cleared) is one step: Undo goes back through them one at a time and Redo forward again."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    undo, redo = menu(win, "Undo"), menu(win, "Redo")
    states = [copy.deepcopy(tab.doc.data)]

    def only_selects(what, action):
        action()
        assert tab.doc.data == states[-1], f"{what} changed the flow"

    def step(what, action):
        action()
        settle()
        assert tab.doc.data != states[-1], f"{what}: the flow did not change"
        states.append(copy.deepcopy(tab.doc.data))

    only_selects("a click", lambda: click_sample(win, on_text("team", 0)))
    step("Bold", lambda: bar_press(win, "Bold"))
    only_selects("Ctrl", lambda: click_sample(win, on_text("region", 1), Qt.ControlModifier))
    only_selects("More…", lambda: more(win))
    step("a size for two columns", lambda: more_enter(win, "Size:", 15))
    only_selects("Shift", lambda: click_sample(win, on_text("status", 1), Qt.ShiftModifier))
    only_selects("the Scope box", lambda: set_scope(win, "The header row"))
    step("the header row's fill", lambda: bar_colour(win, "Fill", AMBER))
    step("a rule from the menu", lambda: right_click(win, qtbot, on_text("region", 2), ADD_RULE))
    step("a column hidden from the menu", lambda: right_click(win, qtbot, on_text("status", 1), HIDE))
    step("a look cleared from the menu", lambda: right_click(win, qtbot, on_text("team", 1), "Clear the look of team"))
    assert states[2]["blocks"]["stylize"]["config"]["columns"] == {"team": {"bold": True, "size": 15},
                                                                    "region": {"size": 15}}

    for expected in reversed(states[:-1]):
        undo.trigger()
        settle()
        assert tab.doc.data == expected, "an Undo did not go back exactly one change"
    for expected in states[1:]:
        redo.trigger()
        settle()
        assert tab.doc.data == expected, "a Redo did not go forward exactly one change"
    clean(win)


# --- row 13: the same change in the form gives the same flow file -----------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-14")
def test_the_same_changes_by_clicks_and_in_the_form_give_the_same_flow_file(win, qtbot, tmp_path):
    """Two copies of a flow. In one, by clicks: the whole table's size 15 (More…), the header row's fill amber, the
    stripes' fill green, region hidden and a rule on team (the right-click menu), amount as Number without the
    thousands separator (the bar). In the other, the same in the form: Font 15, Header row Fill, Rows Fill, region's
    Show, Add rule…, More… of the Columns list. Saved, the two files are the same."""
    code = table_code({"team": TEAMS, "region": ["north", "south", "east"], "amount": [1234.5, 99.0, 12.25]})
    clicked = ran(win, qtbot, tmp_path, code, name="clicked.yaml")
    click_sample(win, on_text("team", 1))
    set_scope(win, "The whole table")
    more_enter(win, "Size:", 15)
    set_scope(win, "The header row")
    bar_colour(win, "Fill", AMBER)
    set_scope(win, "The stripes")
    bar_colour(win, "Fill", GREEN)
    right_click(win, qtbot, on_text("region", 1), HIDE)
    right_click(win, qtbot, on_text("team", 1), ADD_RULE)
    click_sample(win, on_text("amount", 1))
    choose(in_bar(win, QComboBox, NUMBER_FORMAT), "Number")
    bar_press(win, "1,000")
    menu(win, "Save").trigger()
    settle()

    ran(win, qtbot, tmp_path, code, name="form.yaml")
    enter(one(table_settings(win, "Font:"), QSpinBox), 15)
    pick_colour(one(table_settings(win, "Header row:"), QAbstractButton, "Fill"), AMBER)
    pick_colour(one(table_settings(win, "Rows:"), QAbstractButton, "Fill"), GREEN)
    assert untick_show(win, "region")
    select_column(win, "team")
    click(button(group(win, "Rules"), "Add rule…"))
    more_for(win, "amount", "amount")
    choose(one(row(body(win), "Format:"), QComboBox), "Number")
    thousands = one(row(body(win), "Decimals:"), QCheckBox, "thousands separator")
    if thousands.isChecked():
        click(thousands)
    menu(win, "Save").trigger()
    settle()

    by_clicks = (tmp_path / "clicked.yaml").read_text(encoding="utf-8")
    by_form = (tmp_path / "form.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(by_clicks)["blocks"]["stylize"]["config"] == config_of(clicked)
    assert by_clicks == by_form, f"by clicks:\n{by_clicks}\nin the form:\n{by_form}"


# --- row 13: a styled column missing after a re-run; columns renamed or reordered -------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-10")
def test_a_styled_column_missing_after_a_rerun_is_kept_and_clicks_style_the_new_tables_columns(win, qtbot, tmp_path):
    """Run 1's table has cost, styled bold by clicks; run 2's lacks it: the Columns list says cost is "not in this
    table", its setting is kept, and a click on team then styles team."""
    first = {"team": TEAMS, "cost": [1.5, 2.5, 3.5], "region": ["north", "south", "east"]}
    second = {"team": TEAMS, "region": ["north", "south", "east"]}
    tab = ran(win, qtbot, tmp_path, runs_code(tmp_path, first, second))
    click_sample(win, on_text("cost", 1))
    selects(win, ["cost"], "a click on cost")
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"cost": {"bold": True}}}, config_of(tab)

    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: g and g[0] == ["team", "region"], "run 2's table does not show")
    view = columns_view(win)
    assert any(NOT_HERE in text for text in cell_texts(view, column_row(view, "cost"))), cell_texts(
        view, column_row(view, "cost"))
    assert config_of(tab) == {"columns": {"cost": {"bold": True}}}, config_of(tab)

    click_sample(win, on_text("team", 2))
    selects(win, ["team"], "a click on team after the re-run")
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"cost": {"bold": True}, "team": {"bold": True}}}, config_of(tab)
    clean(win)


@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-10")
def test_columns_renamed_or_reordered_between_runs_are_found_by_name(win, qtbot, tmp_path):
    """Run 1: team, runs, pct; team filled green and runs bold by clicks. Run 2: pct, team, run_count (runs renamed,
    the order changed): team's cells are still green where team now is, runs is "not in this table", run_count is not
    bold; a click on each header selects that column by its name, and Bold on run_count sets run_count's."""
    first = {"team": TEAMS, "runs": [1240, 860, 2315], "pct": [99.2, 95.0, 80.0]}
    second = {"pct": [99.2, 95.0, 80.0], "team": TEAMS, "run_count": [1240, 860, 2315]}
    tab = ran(win, qtbot, tmp_path, runs_code(tmp_path, first, second))
    click_sample(win, on_text("team", 1))
    bar_colour(win, "Fill", GREEN)
    click_sample(win, on_text("runs", 1))
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"team": {"fill": GREEN}, "runs": {"bold": True}}}, config_of(tab)

    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: g and g[0] == ["pct", "team", "run_count"], "run 2's table does not show")
    table = data_table(win)
    assert [fill_of(table, r, 1) for r in (1, 2, 3)] == [GREEN] * 3, "team's fill did not follow it"
    assert not first_char(table, 1, 2).font().bold(), "run_count took runs' bold"
    view = columns_view(win)
    assert any(NOT_HERE in text for text in cell_texts(view, column_row(view, "runs")))

    for header in ("team", "pct", "run_count"):
        click_sample(win, on_text(header, 0))
        selects(win, [header], f"a click on {header!r}'s header after the re-run")
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"team": {"fill": GREEN}, "runs": {"bold": True},
                                          "run_count": {"bold": True}}}, config_of(tab)
    clean(win)


# --- row 13: scrolled sideways then clicked ---------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_a_click_after_scrolling_the_sample_sideways_selects_the_column_under_it(win, qtbot, tmp_path):
    """Seven columns: the email's page is wider than the sample, so the last columns are out of its view. Scrolled to
    its right end, a click on the last column's header and one on the column before it select those columns; Bold
    makes the last but one bold."""
    names = [f"week_{i:02d}_runs" for i in range(1, 8)]
    tab = ran(win, qtbot, tmp_path, table_code({name: [i, i + 1] for i, name in enumerate(names)}))
    view = sample(win)
    assert view.horizontalScrollBar().maximum() > 0, "the sample does not scroll sideways"
    assert not view.viewport().rect().contains(on_text(names[-1], 0)(view, data_table(win))), (
        "the last column shows without scrolling: the test's data")
    view.horizontalScrollBar().triggerAction(QAbstractSlider.SliderToMaximum)
    settle()
    assert sample(win).horizontalScrollBar().value() > 0

    click_sample(win, on_text(names[-1], 0))
    selects(win, [names[-1]], "a click on the last column, scrolled sideways")
    assert sample(win).horizontalScrollBar().value() == sample(win).horizontalScrollBar().maximum()
    click_sample(win, on_text(names[-2], 1))
    selects(win, [names[-2]], "a click on the last but one, scrolled sideways")
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {names[-2]: {"bold": True}}}, config_of(tab)
    clean(win)


# --- row 13: Ctrl + over the sample -----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-4")
def test_ctrl_plus_and_ctrl_wheel_over_the_sample_change_nothing_and_clicks_still_land(win, qtbot, tmp_path):
    """team selected, the pointer over the sample: Ctrl + (twice), Ctrl - and Ctrl with the wheel leave the sample's
    page and cells where they were, team selected and the settings as they were; a click on region then selects
    region."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    fit(win)
    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on team")
    view = sample(win)
    win.properties.ensureWidgetVisible(view)
    settle()

    def shown():
        table = data_table(win)
        return (sample(win).document().size(), sample(win).cursorRect(table.cellAt(1, 1).firstCursorPosition()),
                sample(win).cursorRect(table.cellAt(3, 0).firstCursorPosition()))

    before = shown()
    pointer_over(sample(win).viewport())
    tab.view.window().activateWindow()
    tab.view.setFocus()
    wait_for(tab.view.hasFocus, 5, "the keyboard focus is not on the canvas")
    for key in (Qt.Key_Plus, Qt.Key_Plus, Qt.Key_Minus):
        QTest.keyClick(QApplication.focusWidget(), key, Qt.ControlModifier)
        settle()
        assert shown() == before, f"Ctrl {'+' if key == Qt.Key_Plus else '-'} changed the sample"
    viewport = sample(win).viewport()
    at = viewport.rect().center()
    QApplication.sendEvent(viewport, QWheelEvent(QPointF(at), QPointF(viewport.mapToGlobal(at)), QPoint(0, 0),
                                                 QPoint(0, 120), Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase,
                                                 False))
    settle()
    assert shown() == before, "Ctrl with the wheel changed the sample"
    assert selection_of(win) == ["team"] and config_of(tab) == {}, (selection_of(win), config_of(tab))

    click_sample(win, on_text("region", 2))
    selects(win, ["region"], "a click on region after Ctrl +")


# --- row 13: a click while a run is going -----------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-4")
def test_a_click_while_a_run_is_going_selects_and_styles_the_column(win, qtbot, tmp_path):
    """Run 2 takes 8 s: while it runs, a click on team selects it and Bold makes team bold in the settings and the
    sample; when the run has ended, the sample shows run 2's table with team bold."""
    tab = ran(win, qtbot, tmp_path, counting_code(tmp_path, slow_run=2, seconds=8))
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "1", "1", "1"], "run 1's table does not show")

    count = len(tab.runs)
    win.run_flow(tab)
    qtbot.waitUntil(lambda: (tab.block_info.get("data") or {}).get("status") == "running", timeout=60_000)
    settle()
    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on team while the run is going")
    bar_press(win, "Bold")
    assert config_of(tab) == {"columns": {"team": {"bold": True}}}, config_of(tab)
    wait_for(lambda: first_char(data_table(win), 1, 1).font().bold(), QUICK, "team does not show bold")
    assert tab.running, "the run ended too soon"

    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "2", "2", "2"], "run 2's table does not show")
    assert config_of(tab) == {"columns": {"team": {"bold": True}}}, config_of(tab)
    assert first_char(data_table(win), 1, 1).font().bold(), "team is not bold in run 2's table"
    clean(win)


# --- row 13: no mark of the selection in the output -------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
@pytest.mark.invariant("TS-5")
def test_a_selection_leaves_no_mark_in_the_flow_file_or_the_email(win, qtbot, tmp_path):
    """Saved, then: two columns selected (Ctrl), More… opened, the scope widened to the whole table and to the body
    from the menu. The flow is as it was, saved again it has the same bytes, and the run's Html is the same as that of
    a flow file with the same settings typed in."""
    config = {"columns": {"team": {"fill": GREEN}}}
    path = tmp_path / "flow.yaml"
    tab = ran(win, qtbot, tmp_path, table_code(THREE), config)
    menu(win, "Save").trigger()
    settle()
    saved, data = path.read_bytes(), copy.deepcopy(tab.doc.data)

    click_sample(win, on_text("team", 1))
    click_sample(win, on_text("region", 1), Qt.ControlModifier)
    selects(win, ["team", "region"], "Ctrl on region")
    more(win)
    set_scope(win, "The whole table")
    right_click(win, qtbot, on_text("status", 2), "Select the body")
    selects(win, "The body", "Select the body")

    assert tab.doc.data == data, "a selection changed the flow"
    menu(win, "Save").trigger()
    settle()
    assert path.read_bytes() == saved, "the saved flow file changed"
    typed = flow(tmp_path / "typed.yaml", table_code(THREE), config)
    assert engine_html(win, path) == engine_html(win, typed)
