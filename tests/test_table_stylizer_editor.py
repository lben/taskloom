"""The Table Stylizer in Properties (stage 8a, work package 3a): its form, its Columns and Rules lists and its live
sample. TS-4 (the sample: the first rows of the table from the block before, with the settings applied, changing at
once; before the first run; a loaded run state; while a run is going; 1,000,000 rows of which it reads only the first;
Ctrl + does not zoom it), TS-9 (the user's example set up through the form only), TS-10 ("not in this table"), TS-2,
TS-13 and TS-14 through the form, TS-3's sentence, its Check Table line, Edit SQL and dragging rules, TS-8 (the
sample the same in the light and the dark theme), and each change in the form one step of Undo.

Driven through the real editor window (the `win` fixture: its own settings folder, made-up data from a Python Code
block, runs started with Run now as a user starts them). Controls are found by what they show (a group's title, a
form row's label, a button's text) or by an accessible name; values are set as a user's input sets them (a click, a
choice in a list, a number typed then Enter, a colour picked from a button's list).

What the implementer must give (the visible texts are the approved mockup's, notes/stages/stage-08-mockup):
- Groups (QGroupBox titles): "Table settings", "Columns", "Rules", "Rows"; the open rule's editor "Rule <n> of <m>".
- The sample: a QTextBrowser whose accessible name is "Sample", showing the email page; the Stylizer's table is the
  innermost table in it, its header row first. Lines Properties shows: "Run the flow once to see your data here"
  (before the first run), "Showing the first 50 rows" (under the sample of a longer table), "not in this table".
- Table settings, rows labelled "Font:" (one spin box: the size), "Padding:" (one spin box: every side), "Borders:"
  (a spin box: the width), "Header row:" (a "Fill" button), "Rows:" (a "Fill" button for the stripes); the borders'
  colour button has the accessible name "Border colour".
- A colour button ("Fill" and "Border colour") lists colours in its menu, each item's text holding its #rrggbb; at
  least #c6efce, #ffeb9c, #ffc7ce and #000000 (the mockup's Green, Amber, Red and Black).
- Columns: an item view whose header labels include "Show", "Column" and "Header text"; a row per column of the table
  (and per column a setting names that the table lacks); the Column cell starts with the data's name; Show is a tick;
  Header text is edited in place. Buttons "▲" and "▼" move the selected column; "More…" (a button; if Properties shows
  more than one, this one's accessible name is "More for the column") opens "More for <header text>" for the column
  selected in the Columns list, with rows "Format:" (a list: "Number", "Percent", ...) and "Decimals:" (a spin box and
  a "thousands separator" tick).
- Rules: a list whose item for each rule holds its sentence (and "not in this table" for a column the table lacks);
  rules are reordered by dragging in that list (the offscreen platform the tests run on has no drag and drop, so the
  test moves the row in the list's model, which is what Qt's own drop on an InternalMove list does); a click on a
  rule opens its editor. Buttons "Add rule…" (a rule on the column selected in the Columns list, opened) and "Remove".
  The editor's rows: "Column:", "When it is:" (a list: "Above", "Below", "Between", "Equal to", "Is empty", "Is not
  empty", "Is one of", "Write the condition yourself"), "Value:" or "Values:" (number boxes and "included" ticks, the
  from end's first), "Reads:" (the sentence), a "Check Table line:" label with an "Edit SQL" button and the line under
  them, "Condition:" (after Edit SQL), "Then:" (a "Fill" button).
- Rows: "Rows:" (a list "All rows" / "Only the first", and a spin box), "If the table is empty, show:" (a text box).

The percent text is one constant, PERCENT (TS-13 writes "95.5 %"; the user may choose "95.5%")."""

import copy
import os
import re
import time
from pathlib import Path

import polars as pl
import pyarrow.parquet as pq
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QModelIndex, QRect, Qt  # noqa: E402
from PySide6 import QtGui  # noqa: E402
from PySide6.QtGui import (QAction, QCursor, QGuiApplication, QTextCursor, QTextDocumentFragment,  # noqa: E402
                           QTextTable)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication,  # noqa: E402
                               QCheckBox, QComboBox, QFormLayout, QGroupBox, QHeaderView, QLabel, QLineEdit,
                               QListView, QRadioButton, QSpinBox, QTextEdit, QToolTip, QWidget,
                               QWidgetAction)
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_load_state import load_state  # noqa: E402
from tests.test_paths_editor_editing import (clean, labelled, menu, press, select_only, settle,  # noqa: E402
                                             when_dialog_shows)

STYLIZER = "reports.table_stylizer"
GREEN, AMBER, RED, BLACK = "#c6efce", "#ffeb9c", "#ffc7ce", "#000000"
PERCENT = "{} %"  # TS-13's percent text, e.g. PERCENT.format("95.5") (the user is choosing "95.5 %" or "95.5%")
SAMPLE = "Sample"
NO_RUN = "Run the flow once to see your data here"
FIRST = 50  # the sample's rows (the contract's decision k)
SHOWING = f"Showing the first {FIRST} rows"
NOT_HERE = "not in this table"
MORE = "More…"
SQL_KIND = "Write the condition yourself"
NO_COLOUR = "Back to Taskloom's own look (no colour set)"  # in every colour button's list
QUICK = 3  # seconds: "at once" (a change shows in the sample well within this, with a margin for slow machines)

# The maintainer's example as the contract writes it (section 2), and what its rules make of the made-up data.
EXAMPLE = {
    "table": {"size": 15, "padding_top": 15, "padding_bottom": 15, "padding_left": 15, "padding_right": 15,
              "borders": "grid", "border": {"width": 1, "style": "solid", "color": BLACK}},
    "columns": {"success_pct": {"header": "Success %",
                                "number": {"format": "number", "decimals": 2, "thousands": False}}},
    "rules": [
        {"columns": ["success_pct"], "kind": "above", "a": 95, "fill": GREEN},
        {"columns": ["success_pct"], "kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True, "fill": AMBER},
        {"columns": ["success_pct"], "kind": "below", "a": 80, "fill": RED},
    ],
}
TEAMS = ["Ingest", "Billing", "Search", "Reports", "Payroll", "Mobile", "Archive"]
SUCCESS = {"team": TEAMS, "success_pct": [99.2, 95.0, 94.9999, 80, 79.9999, 72.5, None]}
# 95.0 and 94.9999 show 95.00 (amber: 95 is not above 95), 79.9999 shows 80.00 (amber), the empty one no fill.
EXAMPLE_FILLS = [GREEN, AMBER, AMBER, AMBER, AMBER, RED, None]
RUNS = [1240, 860, 2315, 97, 512, 410, 12]


# --- the flows -------------------------------------------------------------------------------------------------------

def table_code(columns: dict) -> str:
    return f"table = pl.DataFrame({columns!r}, strict=False)\n"


def flow(path: Path, code: str, config: dict | None = None, after_checks: bool = False) -> Path:
    """Manual Start -> data (a Python Code block whose output `table` `code` makes) -> stylize (a Table Stylizer with
    `config`); after_checks: a Check Table between them, its results going to the Stylizer."""
    blocks = {"start": {"type": "trigger.manual"},
              "data": {"type": "logic.python", "config": {"inputs": [], "outputs": ["table"], "code": code}},
              "stylize": {"type": STYLIZER, "config": copy.deepcopy(config or {})}}
    edges = ["start.start -> data.after", "data.table -> stylize.table"]
    if after_checks:
        blocks["checks"] = {"type": "checks.check_table",
                            "config": {"conditions": True, "rules": ['"n" >= 0'], "conditions_fails": "warn"}}
        edges[1:] = ["data.table -> checks.table", "checks.results -> stylize.table"]
    path.write_text(yaml.safe_dump({"blocks": blocks, "edges": edges}, sort_keys=False), encoding="utf-8")
    return path


def counting_code(folder: Path, slow_run: int = 0, seconds: int = 0) -> str:
    """A table that says which run made it (run 1, 2, ...): its `run` column; run `slow_run` takes `seconds` first."""
    return (f"import pathlib, time\n"
            f"mark = pathlib.Path({str(folder / 'runs.txt')!r})\n"
            f"n = int(mark.read_text()) + 1 if mark.exists() else 1\n"
            f"mark.write_text(str(n))\n"
            f"if n == {slow_run}:\n"
            f"    time.sleep({seconds})\n"
            f"table = pl.DataFrame({{'run': [n] * 3, 'team': ['Ingest', 'Billing', 'Search']}})\n")


def opened(win, path: Path, select: str | None = "stylize"):
    tab = win.open_flow(path)
    settle()
    if select:
        select_only(tab, select)
    return tab


def run_now(win, qtbot, tab) -> int:
    """Run now, as from the toolbar; waits for the run to end and the editor to show it. The run's number (how the
    Stylizer's own block ends is not looked at: the run side is other tests')."""
    count = len(tab.runs)
    win.run_flow(tab)
    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    qtbot.wait(300)  # (the editor's own follow-up: the history, the canvas)
    made = (tab.block_info.get("data") or {}).get("tables") or {}
    assert "table" in made, f"the data block made no table: {win.log.text.toPlainText()[-3000:]}"
    return tab.runs[-1].run_id


def config_of(tab) -> dict:
    return tab.doc.data["blocks"]["stylize"].get("config") or {}


def wait_for(condition, seconds: float, what) -> None:
    """Let the editor work until condition() holds; else fail saying what() (what was there instead)."""
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(what() if callable(what) else what)
        settle()
        time.sleep(0.02)


# --- reading Properties -----------------------------------------------------------------------------------------------

def plain(label: QLabel) -> str:
    """What a label shows: its text, as rich text when Qt shows it so (as QLabel decides it)."""
    text, kind = label.text(), label.textFormat()
    rich = kind == Qt.RichText or (kind == Qt.AutoText and QtGui.Qt.mightBeRichText(text))
    shown = QTextDocumentFragment.fromHtml(text).toPlainText() if rich else text
    return " ".join(shown.split())


def body(win) -> QWidget:
    return win.properties.widget()


def visible(widget: QWidget) -> bool:
    return widget.isVisibleTo(widget.window())


def said(win) -> str:
    """Every text Properties shows: its labels and its text boxes (the sample's text too), one per line."""
    parts = [plain(label) for label in body(win).findChildren(QLabel) if visible(label)]
    parts += [box.toPlainText() for box in body(win).findChildren(QTextEdit) if visible(box)]
    return "\n".join(parts)


def group(win, title: str) -> QGroupBox:
    found = [g for g in body(win).findChildren(QGroupBox) if g.title().replace("&", "") == title and visible(g)]
    assert found, (f"Properties shows no group {title!r} (its groups: "
                   f"{[g.title() for g in body(win).findChildren(QGroupBox) if visible(g)]})")
    return found[0]


def rule_box(win) -> QGroupBox:
    found = [g for g in body(win).findChildren(QGroupBox) if re.fullmatch(r"Rule \d+ of \d+", g.title()) and visible(g)]
    assert len(found) == 1, f"Properties shows {len(found)} rule editors (a group 'Rule <n> of <m>')"
    return found[0]


def _widgets_of(item) -> list[QWidget]:
    if item is None:
        return []
    if item.widget() is not None:
        return [item.widget(), *item.widget().findChildren(QWidget)]
    if item.layout() is not None:
        return [w for i in range(item.layout().count()) for w in _widgets_of(item.layout().itemAt(i))]
    return []


def holding(layout, widget: QWidget):
    """The layout, `layout` or one inside it, that holds `widget` itself."""
    if layout is None:
        return None
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return layout
        found = holding(item.layout(), widget)
        if found is not None:
            return found
    return None


def row(root: QWidget, label: str) -> list[QWidget]:
    """The widgets of the form row labelled `label` ("Font:") in `root`: the row's field, or, for a label in a row of
    its own with its controls ("If the table is empty, show:"), the widgets after it."""
    for form in root.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            name, field = form.itemAt(r, QFormLayout.LabelRole), form.itemAt(r, QFormLayout.FieldRole)
            if name and isinstance(name.widget(), QLabel) and plain(name.widget()) == label and visible(name.widget()):
                return _widgets_of(field)
    for text in root.findChildren(QLabel):
        if plain(text) == label and visible(text) and text.parentWidget() is not None:
            layout = holding(text.parentWidget().layout(), text)
            if layout is not None:
                items = [layout.itemAt(i) for i in range(layout.count())]
                place = next(i for i, item in enumerate(items) if item.widget() is text)
                return [w for item in items[place + 1:] for w in _widgets_of(item)]
    shown = sorted({plain(t) for t in root.findChildren(QLabel) if visible(t) and plain(t).endswith(":")})
    raise AssertionError(f"no row {label!r} here (its rows: {shown})")


def one(widgets, kind, text: str | None = None) -> QWidget:
    """The one visible widget of `kind` among `widgets` (with `text`: the one showing it, or so named)."""
    found = [w for w in widgets if isinstance(w, kind) and visible(w) and (
        text is None or text in (getattr(w, "text", lambda: None)() or "").replace("&", "").split("\n")[:1]
        or w.accessibleName() == text)]
    found = list(dict.fromkeys(found))
    assert len(found) == 1, f"{len(found)} {kind.__name__}{f' {text!r}' if text else ''} here, not 1"
    return found[0]


def button(root: QWidget, text: str) -> QAbstractButton:
    return one(root.findChildren(QAbstractButton), QAbstractButton, text)


def in_combo(widget: QWidget) -> bool:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QComboBox):
            return True
        parent = parent.parentWidget()
    return False


# --- doing things in Properties --------------------------------------------------------------------------------------

def click(widget: QAbstractButton):
    assert widget.isEnabled(), f"{widget.text()!r} cannot be clicked"
    widget.click()
    settle()


def choose(combo: QComboBox, text: str):
    """Pick `text` in a list, as a user's click on it does."""
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert text in texts, f"{text!r} is not offered: {texts}"
    i = texts.index(text)
    combo.setCurrentIndex(i)
    combo.activated.emit(i)
    combo.textActivated.emit(text)
    settle()


def enter(box: QWidget, value):
    """Type `value` into a number or text box and press Enter."""
    if isinstance(box, QAbstractSpinBox):
        box.setValue(value)
        box.editingFinished.emit()
    else:
        assert isinstance(box, QLineEdit), f"{type(box).__name__} is not a box to type in"
        box.setText(str(value))
        box.editingFinished.emit()
        box.returnPressed.emit()
    settle()


def offered_colours(colour_button: QAbstractButton) -> list[tuple[str, str, object]]:
    """The colours the button's list offers by name, in order: (name, "#rrggbb", its item). An item is a button in the
    list reading (or named) as the colour, its tooltip holding the #rrggbb, or a menu item reading
    "<name>   #rrggbb"."""
    listed = colour_button.menu() if hasattr(colour_button, "menu") else None
    if listed is None:
        return []
    found = []
    for item in listed.actions():
        held = item.defaultWidget() if isinstance(item, QWidgetAction) else None
        for box in held.findChildren(QAbstractButton) if held is not None else []:
            code = re.search(r"#[0-9a-f]{6}", box.toolTip().lower())
            if code:
                found.append((box.text().replace("&", "") or box.accessibleName(), code[0], box))
        written = re.fullmatch(r"(\S.*?)\s+(#[0-9a-f]{6})", item.text(), re.I)
        if written:
            found.append((written[1], written[2].lower(), item))
    return found


def pick_colour(colour_button: QAbstractButton, colour: str):
    """Pick `colour` (#rrggbb, or NO_COLOUR) from the button's list of colours."""
    offered = offered_colours(colour_button)
    found = [item for _, code, item in offered if code == colour.lower()] or [
        a for a in colour_button.menu().actions() if a.text() == colour]
    assert found, f"{colour} is not in {colour_button.text()!r}'s list: {[(name, code) for name, code, _ in offered]}"
    found[0].trigger() if isinstance(found[0], QAction) else found[0].click()
    settle()


def table_settings(win, label: str) -> list[QWidget]:
    return row(group(win, "Table settings"), label)


# --- the Columns list -------------------------------------------------------------------------------------------------

def headers(view) -> list[str]:
    model = view.model()
    return [str(model.headerData(c, Qt.Horizontal, Qt.DisplayRole) or "") for c in range(model.columnCount())]


def columns_view(win) -> QAbstractItemView:
    found = [v for v in group(win, "Columns").findChildren(QAbstractItemView)
             if not isinstance(v, QHeaderView) and not in_combo(v) and v.model() is not None and visible(v)
             and {"Show", "Column", "Header text"} <= set(headers(v))]
    assert len(found) == 1, f"the Columns group shows {len(found)} lists with Show, Column and Header text"
    return found[0]


def cell_texts(view, r: int) -> list[str]:
    model = view.model()
    return [str(model.data(model.index(r, c), Qt.DisplayRole) or "") for c in range(model.columnCount())]


def column_row(view, name: str) -> int:
    at = headers(view).index("Column")
    rows = [cell_texts(view, r)[at] for r in range(view.model().rowCount())]
    found = [r for r, text in enumerate(rows) if text == name or text.startswith(name + " ")]
    assert len(found) == 1, f"the Columns list has {len(found)} rows for {name!r}: {rows}"
    return found[0]


def select_column(win, name: str):
    """Click the column's row in the Columns list."""
    view = columns_view(win)
    index = view.model().index(column_row(view, name), headers(view).index("Column"))
    view.scrollTo(index)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
    settle()
    view = columns_view(win)  # (Properties may have been built again)
    assert view.currentIndex().row() == column_row(view, name), f"a click on {name!r} did not select it"


def set_header_text(win, name: str, text: str):
    view = columns_view(win)
    index = view.model().index(column_row(view, name), headers(view).index("Header text"))
    assert view.model().flags(index) & Qt.ItemIsEditable, "Header text cannot be typed in"
    assert view.model().setData(index, text, Qt.EditRole)
    settle()


def ticked(win, name: str) -> bool:
    view = columns_view(win)
    index = view.model().index(column_row(view, name), headers(view).index("Show"))
    state = view.model().data(index, Qt.CheckStateRole)
    return state in (Qt.Checked, 2) or getattr(state, "value", None) == 2


def untick_show(win, name: str) -> bool:
    """Untick the column's Show, as a click does; False if it cannot be unticked (shown as not to be clicked)."""
    view = columns_view(win)
    index = view.model().index(column_row(view, name), headers(view).index("Show"))
    flags = view.model().flags(index)
    if not (flags & Qt.ItemIsEnabled and flags & Qt.ItemIsUserCheckable):
        return False
    view.model().setData(index, Qt.CheckState.Unchecked, Qt.CheckStateRole)
    settle()
    return True


def more_for(win, name: str, header: str):
    """Select the column in the Columns list, click More…: it shows "More for <header>"."""
    select_column(win, name)
    found = [b for b in body(win).findChildren(QAbstractButton) if b.text() == MORE and visible(b)]
    if len(found) > 1:
        found = [b for b in found if b.accessibleName() == "More for the column"]
    assert len(found) == 1, f"{len(found)} buttons {MORE!r} for the selected column"
    click(found[0])
    assert f"More for {header}" in said(win).splitlines(), f"no 'More for {header}' after {MORE}: {said(win)}"


# --- the Rules list ---------------------------------------------------------------------------------------------------

def rules_list(win) -> QListView:
    found = [v for v in group(win, "Rules").findChildren(QListView) if not in_combo(v) and visible(v)]
    assert len(found) == 1, f"the Rules group shows {len(found)} lists"
    return found[0]


def rule_items(win) -> list[str]:
    view = rules_list(win)
    return [str(view.model().data(view.model().index(r, 0), Qt.DisplayRole) or "")
            for r in range(view.model().rowCount())]


def open_rule(win, i: int) -> QGroupBox:
    """Click rule i (0: the top one) in the list: its editor opens."""
    view = rules_list(win)
    index, count = view.model().index(i, 0), view.model().rowCount()
    view.scrollTo(index)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
    settle()
    box = rule_box(win)
    assert box.title() == f"Rule {i + 1} of {count}", box.title()
    return box


def drag_rule(win, at: int, to: int):
    """Drag rule `at` to place `to` in the list: Qt's drop on an InternalMove list moves the row in its model."""
    view = rules_list(win)
    assert view.dragDropMode() == QAbstractItemView.InternalMove, "the rules cannot be dragged into order"
    assert view.model().moveRow(QModelIndex(), at, QModelIndex(), to if to < at else to + 1)
    settle()


def values_row(box: QGroupBox) -> list[QWidget]:
    try:
        return row(box, "Values:")
    except AssertionError:
        return row(box, "Value:")


def in_spin_box(widget: QWidget) -> bool:
    parent = widget.parentWidget()
    return parent is not None and (isinstance(parent, QAbstractSpinBox) or in_spin_box(parent))


def number_boxes(box: QGroupBox) -> list[QWidget]:
    """The boxes a value is typed in, the from end's first."""
    return list(dict.fromkeys(w for w in values_row(box) if isinstance(w, (QLineEdit, QAbstractSpinBox))
                              and visible(w) and not in_combo(w) and not in_spin_box(w)))


def included(box: QGroupBox) -> list[QCheckBox]:
    return list(dict.fromkeys(w for w in values_row(box) if isinstance(w, QCheckBox) and w.text() == "included"))


def add_rule(win, column: str, kind: str, a=None, b=None, a_in=False, b_in=False, fill: str | None = None):
    """Select the column in the Columns list, Add rule…, then pick its kind, values, ticks and fill in its editor."""
    select_column(win, column)
    click(button(group(win, "Rules"), "Add rule…"))
    box = rule_box(win)
    choose(one(row(box, "When it is:"), QComboBox), kind)
    for value, tick, place in ((a, a_in, 0), (b, b_in, 1)):
        if value is not None:
            enter(number_boxes(rule_box(win))[place], value)
        if tick and not included(rule_box(win))[place].isChecked():
            click(included(rule_box(win))[place])
    if fill:
        pick_colour(one(row(rule_box(win), "Then:"), QAbstractButton, "Fill"), fill)


def reads(box: QGroupBox) -> str:
    return plain(one(row(box, "Reads:"), QLabel))


def line_under(box: QGroupBox, line: str) -> bool:
    """The Check Table line is shown under the "Check Table line:" label (and its Edit SQL button)."""
    title = [t for t in box.findChildren(QLabel) if plain(t) == "Check Table line:" and visible(t)]
    shown = [t for t in box.findChildren(QLabel) if plain(t) == line and visible(t)]
    return bool(title and shown) and shown[0].mapTo(box, shown[0].rect().topLeft()).y() > title[0].mapTo(
        box, title[0].rect().topLeft()).y()


def lines_shown(box: QGroupBox) -> list[str]:
    return [plain(t) for t in box.findChildren(QLabel) if visible(t)]


# --- the sample -------------------------------------------------------------------------------------------------------

def sample(win) -> QTextEdit:
    found = [w for w in body(win).findChildren(QTextEdit) if w.accessibleName() == SAMPLE and visible(w)]
    assert len(found) == 1, f"Properties shows {len(found)} samples (a QTextBrowser named {SAMPLE!r})"
    return found[0]


def data_table(win) -> QTextTable | None:
    """The Stylizer's table in the sample: the innermost table of the email page (None: no table)."""
    tables = []

    def walk(frame):
        for child in frame.childFrames():
            if isinstance(child, QTextTable):
                tables.append(child)
            walk(child)

    walk(sample(win).document().rootFrame())
    inner = [t for t in tables if not any(o is not t and t.firstPosition() < o.firstPosition()
                                          and o.lastPosition() < t.lastPosition() for o in tables)]
    return max(inner, key=lambda t: t.rows() * t.columns()) if inner else None


def text_of(table: QTextTable, r: int, c: int) -> str:
    cell = table.cellAt(r, c)
    cursor = QTextCursor(cell.firstCursorPosition())
    cursor.setPosition(cell.lastCursorPosition().position(), QTextCursor.KeepAnchor)
    # (a space kept on one line, U+00A0, reads as a space)
    return cursor.selectedText().replace(" ", "\n").replace(" ", "\n").replace(" ", " ").strip()


def grid(win) -> list[list[str]]:
    """The sample's table, row by row (the header row first); [] when it shows none."""
    table = data_table(win)
    return [] if table is None else [[text_of(table, r, c) for c in range(table.columns())]
                                     for r in range(table.rows())]


def fill_of(table: QTextTable, r: int, c: int) -> str | None:
    brush = table.cellAt(r, c).format().background()
    return None if brush.style() == Qt.NoBrush else brush.color().name()


def fills(win, header: str) -> list[str | None]:
    """The fill of each body cell of the column whose header shows `header`."""
    table, rows = data_table(win), grid(win)
    c = rows[0].index(header)
    return [fill_of(table, r, c) for r in range(1, table.rows())]


def rule_fills(win, header: str) -> list[str | None]:
    """As fills(), keeping only the example's three colours (a body cell no rule styles shows its own)."""
    return [f if f in (GREEN, AMBER, RED) else None for f in fills(win, header)]


def first_char(table: QTextTable, r: int, c: int):
    cursor = QTextCursor(table.cellAt(r, c).firstCursorPosition())
    cursor.movePosition(QTextCursor.NextCharacter)
    return cursor.charFormat()


def look_of(win, r: int, c: int) -> dict:
    """What the sample shows of a cell's look: its padding, borders, font size and fill."""
    table = data_table(win)
    cell = table.cellAt(r, c).format().toTableCellFormat()
    return {"padding": [cell.topPadding(), cell.rightPadding(), cell.bottomPadding(), cell.leftPadding()],
            "border": [(cell.topBorder(), cell.topBorderBrush().color().name()),
                       (cell.rightBorder(), cell.rightBorderBrush().color().name()),
                       (cell.bottomBorder(), cell.bottomBorderBrush().color().name()),
                       (cell.leftBorder(), cell.leftBorderBrush().color().name())],
            "size": first_char(table, r, c).font().pixelSize(), "fill": fill_of(table, r, c)}


def wait_for_grid(win, condition, what: str, seconds: float = QUICK):
    wait_for(lambda: condition(grid(win)), seconds, lambda: f"{what}; the sample shows {grid(win)[:4]}…")


# --- TS-4: what the sample shows --------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-4")
def test_before_the_first_run_with_no_column_names_known_the_sample_says_run_the_flow_once(win, tmp_path):
    """Before any run, the block before (Python Code) does not know its columns: Properties says "Run the flow once to
    see your data here" and shows no table."""
    opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS)))

    assert NO_RUN in said(win), f"Properties does not say {NO_RUN!r}: {said(win)}"
    shows = [w for w in body(win).findChildren(QTextEdit) if w.accessibleName() == SAMPLE and visible(w)]
    assert not shows or grid(win) == [], f"a table shows before any run: {grid(win)}"


@pytest.mark.invariant("TS-4")
def test_before_the_first_run_a_block_that_knows_its_columns_gives_the_samples_header_row(win, tmp_path):
    """Before any run, the block before knows its columns (a Check Table's results: check, outcome, rows, details):
    the sample shows that header row and no rows, with "Run the flow once to see your data here" under it."""
    opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1, 2, 3]}), after_checks=True))

    assert grid(win) == [["check", "outcome", "rows", "details"]], grid(win)
    assert NO_RUN in said(win), f"Properties does not say {NO_RUN!r}: {said(win)}"


@pytest.mark.invariant("TS-4")
def test_before_the_first_run_every_column_hidden_shows_the_form_and_says_why_there_is_no_sample(
        win, qtbot, tmp_path, monkeypatch):
    """Every column hidden (Validate takes it; the run fails saying so), before any run, the block before knowing its
    columns (a Check Table's results): selecting the Stylizer raises nothing, Properties shows its form and no table,
    and says why there is no sample: every column is hidden."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    config = {"columns": {name: {"show": False} for name in ("check", "outcome", "rows", "details")}}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1, 2, 3]}), config, after_checks=True),
                 select=None)

    with qtbot.captureExceptions() as raised:
        select_only(tab, "stylize")
    assert not raised, f"Properties raised showing the Stylizer:\n{format_captured_exceptions(raised)}"
    for title in ("Table settings", "Columns", "Rules", "Rows"):
        group(win, title)
    shows = [w for w in body(win).findChildren(QTextEdit) if w.accessibleName() == SAMPLE and visible(w)]
    assert not shows or grid(win) == [], f"a table shows: {grid(win)}"
    assert "every column is hidden" in said(win), f"Properties does not say every column is hidden: {said(win)}"
    assert config_of(tab) == config and not tab.doc.dirty, f"showing the block changed it: {config_of(tab)}"


@pytest.mark.invariant("TS-4")
def test_after_a_run_the_sample_shows_the_first_50_rows_and_each_setting_at_once(win, qtbot, tmp_path):
    """After a run, the sample is the first 50 rows of the 120 the block before gave, in order, with "Showing the first
    50 rows" under it; a setting changed in the form (the header row's fill, a header text) shows in it at once, with
    no run."""
    code = "table = pl.DataFrame({'n': list(range(120)), 'team': [f'team {i}' for i in range(120)]})\n"
    tab = opened(win, flow(tmp_path / "flow.yaml", code), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    wait_for_grid(win, lambda g: len(g) == 1 + FIRST, f"the sample shows no header row and {FIRST} rows")
    shown = grid(win)
    assert shown[0] == ["n", "team"] and shown[1:] == [[str(i), f"team {i}"] for i in range(FIRST)], shown[:3]
    assert SHOWING in said(win), f"Properties does not say {SHOWING!r}"

    pick_colour(one(table_settings(win, "Header row:"), QAbstractButton, "Fill"), AMBER)
    wait_for(lambda: [fill_of(data_table(win), 0, c) for c in range(2)] == [AMBER, AMBER], QUICK,
             lambda: f"the header row's fill is {[fill_of(data_table(win), 0, c) for c in range(2)]}, not {AMBER}")
    set_header_text(win, "team", "Team name")
    wait_for_grid(win, lambda g: g and g[0] == ["n", "Team name"], "the header text does not show")
    assert config_of(tab) == {"header": {"fill": AMBER}, "columns": {"team": {"header": "Team name"}}}, config_of(tab)
    clean(win)


@pytest.mark.invariant("TS-4")
def test_a_loaded_run_state_shows_that_runs_table_in_the_sample(win, qtbot, tmp_path):
    """Two runs give tables of run 1 and run 2: the sample shows run 2's; Load run state on run 1 shows run 1's."""
    tab = opened(win, flow(tmp_path / "flow.yaml", counting_code(tmp_path)), select=None)
    first = run_now(win, qtbot, tab)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "2", "2", "2"], "the last run's table does not show")

    load_state(win, qtbot, first)
    select_only(tab, "stylize")

    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "1", "1", "1"], "the loaded run's table does not show")


@pytest.mark.invariant("TS-4")
def test_while_a_run_is_going_the_sample_keeps_the_last_table_then_shows_the_new_one(win, qtbot, tmp_path):
    """Run 2's block before takes 8 s: while it runs, the sample still shows run 1's table (and a setting still shows
    in it at once); when the run has ended, run 2's."""
    tab = opened(win, flow(tmp_path / "flow.yaml", counting_code(tmp_path, slow_run=2, seconds=8)), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "1", "1", "1"], "run 1's table does not show")

    count = len(tab.runs)
    win.run_flow(tab)
    qtbot.waitUntil(lambda: (tab.block_info.get("data") or {}).get("status") == "running", timeout=60_000)
    settle()
    assert [r[0] for r in grid(win)] == ["run", "1", "1", "1"], f"while the run is going: {grid(win)}"
    set_header_text(win, "team", "Team")
    wait_for_grid(win, lambda g: g and g[0] == ["run", "Team"], "a setting does not show while the run is going")
    assert tab.running and (tab.block_info.get("data") or {}).get("status") == "running", "the run ended too soon"

    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["run", "2", "2", "2"], "run 2's table does not show")
    clean(win)


def spoil_all_but_the_first_row_group(path: Path):
    """Overwrite the Parquet file's row groups after its first with zeros: its first rows still read, the whole of it
    no longer does."""
    meta = pq.ParquetFile(path).metadata
    assert meta.num_row_groups > 1, "the table is one row group: nothing to show which rows were read"

    def begin(group_at, c):
        column = meta.row_group(group_at).column(c)
        return column.dictionary_page_offset or column.data_page_offset

    last = meta.num_row_groups - 1
    start = min(begin(1, c) for c in range(meta.num_columns))
    end = max(begin(last, c) + meta.row_group(last).column(c).total_compressed_size for c in range(meta.num_columns))
    data = bytearray(path.read_bytes())
    data[start:end] = bytes(end - start)
    path.write_bytes(bytes(data))
    with pytest.raises(Exception):
        pl.read_parquet(path)
    assert pl.scan_parquet(path).head(FIRST).collect().height == FIRST


@pytest.mark.invariant("TS-4")
def test_a_table_of_a_million_rows_the_sample_reads_only_its_first_rows_and_shows_them_quickly(win, qtbot, tmp_path):
    """The block before gives 1,000,000 rows (the Stylizer set to write only the first 50, so the run stays short).
    After the run, every row group of the table but the first is spoilt, so reading the whole table fails: the sample
    still shows rows 0 to 49, within 3 s of the block being selected (time measured), with no error."""
    code = "table = pl.DataFrame({'n': range(1_000_000), 'pct': [i % 1000 / 10 for i in range(1_000_000)]})\n"
    tab = opened(win, flow(tmp_path / "flow.yaml", code, {"first_rows": FIRST}), select=None)
    run_now(win, qtbot, tab)
    spoil_all_but_the_first_row_group(Path(tab.block_info["data"]["tables"]["table"]))

    started = time.monotonic()
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: len(g) == 1 + FIRST, f"the sample shows no {FIRST} rows", seconds=30)
    took = time.monotonic() - started

    assert [r[0] for r in grid(win)[1:]] == [str(i) for i in range(FIRST)], grid(win)[:3]
    assert took < 3, f"the sample took {took:.1f} s"
    assert win.properties.error.isHidden(), win.properties.error.text()


def fit(win):
    """The window on the (offscreen, 800 x 800) screen: the pointer can only be where a screen is."""
    win.setGeometry(QApplication.primaryScreen().availableGeometry())
    settle()


def pointer_over(widget: QWidget):
    shown = widget.visibleRegion().boundingRect()
    rect = QRect(widget.mapToGlobal(shown.topLeft()), shown.size()).intersected(QApplication.primaryScreen().geometry())
    assert not rect.isEmpty(), "the sample does not show on the screen"
    QCursor.setPos(rect.center())
    settle()
    under = QApplication.widgetAt(rect.center())
    assert under is not None and (under is widget or widget.isAncestorOf(under)), "the pointer is not over the sample"


@pytest.mark.invariant("TS-4")
def test_ctrl_plus_over_the_sample_changes_nothing_it_shows(win, qtbot, tmp_path):
    """With the pointer over the sample and the keyboard focus on the canvas, Ctrl + (twice) and Ctrl - leave the
    sample as it was: the same page size and the same place for its cells (it shows the email's real size)."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS)), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    fit(win)
    wait_for_grid(win, lambda g: len(g) == 1 + len(TEAMS), "the sample shows no table")
    view = sample(win)
    win.properties.ensureWidgetVisible(view)
    settle()

    def shown():
        table = data_table(win)
        return (view.document().size(), view.cursorRect(table.cellAt(1, 1).firstCursorPosition()),
                view.cursorRect(table.cellAt(len(TEAMS), 0).firstCursorPosition()))

    before = shown()
    pointer_over(view.viewport())
    tab.view.window().activateWindow()
    tab.view.setFocus()
    wait_for(tab.view.hasFocus, 5, "the keyboard focus is not on the canvas")
    for key in (Qt.Key_Plus, Qt.Key_Plus, Qt.Key_Minus):
        QTest.keyClick(QApplication.focusWidget(), key, Qt.ControlModifier)
        settle()
        assert shown() == before, f"Ctrl {'+' if key == Qt.Key_Plus else '-'} changed the sample"


# --- TS-9: the user's example, through the form only ------------------------------------------------------------------

def without_defaults(config: dict) -> dict:
    """The settings, less those written at the value the form shows when nothing is set (grid borders 1 px solid, 2
    decimals) and the rule keys left at false: the user need not set what already shows."""
    config = copy.deepcopy(config)
    table = config.get("table", {})
    if table.get("borders") == "grid":
        del table["borders"]
    for key, value in (("width", 1), ("style", "solid")):
        if table.get("border", {}).get(key) == value:
            del table["border"][key]
    for column in config.get("columns", {}).values():
        if column.get("number", {}).get("decimals") == 2:
            del column["number"]["decimals"]
    for rule in config.get("rules", []):
        for key in ("a_in", "b_in", "row", "bold", "italic"):
            if rule.get(key) is False:
                del rule[key]
    return config


def engine_html(win, path: Path) -> str:
    """The Html the Stylizer gives in an engine run of the flow file at `path` (in this process)."""
    from taskloom.config import Home
    from taskloom.engine import run_flow
    from taskloom.flow import load_flow
    from taskloom.registry import discover

    home = Home(win.home.root)
    result = run_flow(load_flow(path), discover(home.blocks_dir), home)
    assert result.status == "success", result.status
    return str(result.outputs[("stylize", "html")])


@pytest.mark.invariant("TS-9")
def test_the_users_example_set_up_through_the_form_gives_the_examples_settings_and_email(win, qtbot, tmp_path):
    """Through the form only: font 15, padding 15, borders 1 px black; success_pct's header text "Success %" and
    Number with 2 decimals, no thousands separator; three rules: above 95 green, between 80 and 95 (both included)
    amber, below 80 red. Saved, the flow holds the example's settings (less what already showed); the sample shows
    each cell's colour, 15 px padding and text, 1 px black borders; and a run gives the same email as the example
    typed into the flow file."""
    path = flow(tmp_path / "flow.yaml", table_code(SUCCESS))
    tab = opened(win, path, select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    enter(one(table_settings(win, "Font:"), QSpinBox), 15)
    enter(one(table_settings(win, "Padding:"), QSpinBox), 15)
    enter(one(table_settings(win, "Borders:"), QSpinBox), 1)
    pick_colour(button(group(win, "Table settings"), "Border colour"), BLACK)
    set_header_text(win, "success_pct", "Success %")
    more_for(win, "success_pct", "Success %")
    choose(one(row(body(win), "Format:"), QComboBox), "Number")
    enter(one(row(body(win), "Decimals:"), QSpinBox), 2)
    thousands = one(row(body(win), "Decimals:"), QCheckBox, "thousands separator")
    if thousands.isChecked():
        click(thousands)
    add_rule(win, "success_pct", "Above", a=95, fill=GREEN)
    add_rule(win, "success_pct", "Between", a=80, b=95, a_in=True, b_in=True, fill=AMBER)
    add_rule(win, "success_pct", "Below", a=80, fill=RED)
    menu(win, "Save").trigger()
    settle()

    written = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"]["config"]
    assert without_defaults(written) == without_defaults(EXAMPLE), written
    wait_for(lambda: rule_fills(win, "Success %") == EXAMPLE_FILLS, QUICK,
             lambda: f"the sample's Success % fills: {fills(win, 'Success %')}")
    assert [r[1] for r in grid(win)[1:]] == ["99.20", "95.00", "95.00", "80.00", "80.00", "72.50", ""], grid(win)
    look = look_of(win, 1, 0)
    assert look["padding"] == [15, 15, 15, 15] and look["size"] == 15, look
    assert look["border"] == [(1, BLACK)] * 4, look

    typed = flow(tmp_path / "typed.yaml", table_code(SUCCESS), EXAMPLE)
    assert engine_html(win, path) == engine_html(win, typed)


# --- TS-3: a rule's sentence, its Check Table line, Edit SQL and dragging ---------------------------------------------

NUMBER_2 = {"success_pct": {"header": "Success %", "number": {"format": "number", "decimals": 2, "thousands": False}}}
KINDS = [  # (the rule, the sentence it reads as, its Check Table line)
    ({"kind": "above", "a": 95}, "Success % above 95.00", '"success_pct" > 95'),
    ({"kind": "above", "a": 95, "a_in": True}, "Success % from 95.00 up", '"success_pct" >= 95'),
    ({"kind": "below", "a": 80}, "Success % below 80.00", '"success_pct" < 80'),
    ({"kind": "below", "a": 80, "a_in": True}, "Success % up to and including 80.00", '"success_pct" <= 80'),
    ({"kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True},
     "Success % from 80.00 up to and including 95.00", '"success_pct" >= 80 AND "success_pct" <= 95'),
    ({"kind": "between", "a": 80, "b": 95}, "Success % above 80.00 and up to but not including 95.00",
     '"success_pct" > 80 AND "success_pct" < 95'),
    ({"kind": "is_empty"}, "Success % is empty",  # (only spaces are empty too, as Check Table's empty text)
     '"success_pct" IS NULL OR trim(CAST("success_pct" AS VARCHAR)) = \'\''),
    ({"kind": "is_not_empty"}, "Success % is not empty", None),
    ({"columns": ["team"], "kind": "equal_to", "a": "Billing"}, "team is Billing", '"team" = \'Billing\''),
    ({"columns": ["team"], "kind": "is_one_of", "values": ["Ingest", "Billing"]}, None,
     '"team" IN (\'Ingest\', \'Billing\')'),
]


@pytest.mark.invariant("TS-3")
def test_each_rule_reads_as_a_sentence_in_the_columns_format_with_its_check_table_line_under_it(win, qtbot, tmp_path):
    """A rule of each kind: its item in the Rules list holds its sentence; clicked, its editor reads that sentence (the
    values in the column's format, 2 decimals) and shows the line it writes for Check Table under "Check Table
    line:"."""
    rules = [{"columns": ["success_pct"], **rule, "fill": GREEN} for rule, _, _ in KINDS]
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), {"columns": NUMBER_2, "rules": rules}),
                 select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    items = rule_items(win)
    assert len(items) == len(KINDS), items
    for i, (rule, sentence, line) in enumerate(KINDS):
        if sentence:
            assert sentence in items[i], f"rule {i + 1}'s item: {items[i]!r}"
        box = open_rule(win, i)
        if sentence:
            assert reads(box) == sentence, f"rule {i + 1} reads {reads(box)!r}"
        else:
            assert reads(box).startswith("team is one of"), f"rule {i + 1} reads {reads(box)!r}"
        if line:
            assert line_under(box, line), f"rule {i + 1}: {line!r} is not under 'Check Table line:': {lines_shown(box)}"
        else:  # (is not empty: the opposite of is empty, its exact words not fixed)
            assert any('"success_pct"' in text and "NOT" in text for text in lines_shown(box)), lines_shown(box)


@pytest.mark.invariant("TS-3")
def test_edit_sql_switches_to_write_the_condition_yourself_with_the_line_ready_to_edit(win, qtbot, tmp_path):
    """Edit SQL on "from 80 up to and including 95": the kind reads "Write the condition yourself", the Condition box
    holds the line, and the flow's rule is that line; editing it (>= 90) changes which cells the sample fills."""
    rule = {"columns": ["success_pct"], "kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True, "fill": AMBER}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), {"columns": NUMBER_2, "rules": [rule]}),
                 select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    line = '"success_pct" >= 80 AND "success_pct" <= 95'

    click(button(open_rule(win, 0), "Edit SQL"))

    box = rule_box(win)
    assert one(row(box, "When it is:"), QComboBox).currentText() == SQL_KIND
    condition = one(row(box, "Condition:"), QLineEdit)
    assert condition.text() == line, condition.text()
    written = config_of(tab)["rules"][0]
    assert (written["kind"], written["sql"], written["columns"], written["fill"]) == (
        "sql", line, ["success_pct"], AMBER), written
    wait_for(lambda: rule_fills(win, "Success %") == [None, AMBER, AMBER, AMBER, AMBER, None, None], QUICK,
             lambda: f"the fills after Edit SQL: {fills(win, 'Success %')}")

    enter(condition, '"success_pct" >= 90 AND "success_pct" <= 95')

    assert config_of(tab)["rules"][0]["sql"] == '"success_pct" >= 90 AND "success_pct" <= 95'
    wait_for(lambda: rule_fills(win, "Success %") == [None, AMBER, AMBER, None, None, None, None], QUICK,
             lambda: f"the fills after the edit: {fills(win, 'Success %')}")
    clean(win)


@pytest.mark.invariant("TS-3")
def test_dragging_a_rule_changes_which_one_wins(win, qtbot, tmp_path):
    """Above 90 green, then above 50 amber: the lower wins, so 99.2 is amber. Dragging the amber rule to the top makes
    the green one lower: 99.2, 95.00 and 95.00 turn green, the rest stay amber; the flow's rules are in the new
    order."""
    green = {"columns": ["success_pct"], "kind": "above", "a": 90, "fill": GREEN}
    amber = {"columns": ["success_pct"], "kind": "above", "a": 50, "fill": AMBER}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), {"columns": NUMBER_2, "rules": [green, amber]}),
                 select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for(lambda: rule_fills(win, "Success %") == [AMBER] * 6 + [None], QUICK,
             lambda: f"before the drag: {fills(win, 'Success %')}")

    drag_rule(win, 1, 0)

    assert config_of(tab)["rules"] == [amber, green], config_of(tab)["rules"]
    assert "above 50" in rule_items(win)[0] and "above 90" in rule_items(win)[1], rule_items(win)
    wait_for(lambda: rule_fills(win, "Success %") == [GREEN] * 3 + [AMBER] * 3 + [None], QUICK,
             lambda: f"after the drag: {fills(win, 'Success %')}")
    clean(win)


def sql_text(path: Path) -> str:
    """A path as an SQL text: in single quotes, a quote in it doubled."""
    return "'" + str(path).replace("'", "''") + "'"


@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-4")
def test_the_sample_runs_no_rule_reading_a_file_as_the_block_is_selected_and_raises_nothing(
        win, qtbot, tmp_path, monkeypatch):
    """A rule sees only its table, in the sample as in the run (stage-08 decision "Rules see only their table"): rule
    1's condition, written by hand, is true for n = 3 only if it reads a file made for the test (it says 2). After a
    run, selecting the Stylizer raises nothing, the sample shows the table's three rows, and no cell takes the rule's
    fill."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    limit = tmp_path / "limit.txt"
    limit.write_text("2\n", encoding="utf-8")
    line = f'"n" > (SELECT CAST(trim(content) AS INTEGER) FROM read_text({sql_text(limit)}))'
    config = {"rules": [{"columns": ["n"], "kind": "sql", "sql": line, "fill": GREEN}]}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1, 2, 3]}), config), select=None)
    run_now(win, qtbot, tab)

    with qtbot.captureExceptions() as raised:
        select_only(tab, "stylize")
    assert not raised, f"Properties raised showing the Stylizer:\n{format_captured_exceptions(raised)}"
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["n", "1", "2", "3"], "the sample does not show n's 3 rows")
    assert GREEN not in fills(win, "n"), f"the sample's rule read the file: n's fills are {fills(win, 'n')}"
    clean(win)


@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-4")
def test_a_condition_of_more_than_one_statement_typed_in_the_form_writes_no_file_and_the_error_line_names_the_rule(
        win, qtbot, tmp_path, monkeypatch):
    """A rule sees only its table, in the sample as in the run: after a run, rule 1's condition ("n" > 1, which the
    sample shows) typed as one that closes the rule's query and adds a COPY writing a file. Nothing raises, as it is
    typed nor as the block is selected again; the file is not written; the flow's rule is the condition as typed and
    Properties' error line names rule 1 (Validate refuses a condition of more than one statement)."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    target = tmp_path / "written.csv"
    typed = f"true) IS TRUE; COPY (SELECT 42) TO {sql_text(target)}; SELECT 1 AS file_row_number WHERE (true"
    config = {"rules": [{"columns": ["n"], "kind": "sql", "sql": '"n" > 1', "fill": GREEN}]}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1, 2, 3]}), config), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for(lambda: fills(win, "n")[1:] == [GREEN, GREEN], QUICK, lambda: f"n's fills: {fills(win, 'n')}")

    with qtbot.captureExceptions() as raised:
        enter(one(row(open_rule(win, 0), "Condition:"), QLineEdit), typed)
        select_only(tab, "data")
        select_only(tab, "stylize")
    assert not raised, f"Properties raised:\n{format_captured_exceptions(raised)}"
    assert not target.exists(), f"the sample wrote {target.name}: {target.read_text(encoding='utf-8')!r}"
    assert config_of(tab)["rules"][0]["sql"] == typed, config_of(tab)["rules"]
    error = win.properties.error
    assert not error.isHidden() and re.search(r"\brule 1\b", error.text()), (
        f"Properties' error line does not name rule 1: {error.text()!r}")
    clean(win)


# --- TS-10: a column the table lacks ----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-10")
def test_a_column_or_rule_naming_a_column_the_table_lacks_is_kept_and_shown_as_not_in_this_table(win, qtbot, tmp_path):
    """The settings name "cost" (a header text, a rule) and the table has team and success_pct: after the run, the
    Columns list has a row for cost and the Rules list the rule, each saying "not in this table"; the settings are
    kept as they were; the sample shows the table's own columns."""
    config = {"columns": {"cost": {"header": "Cost"}},
              "rules": [{"columns": ["cost"], "kind": "above", "a": 100, "fill": RED}]}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), config), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    view = columns_view(win)
    assert any(NOT_HERE in text for text in cell_texts(view, column_row(view, "cost"))), cell_texts(
        view, column_row(view, "cost"))
    assert len(rule_items(win)) == 1 and NOT_HERE in rule_items(win)[0], rule_items(win)
    assert config_of(tab) == config, config_of(tab)
    wait_for_grid(win, lambda g: g and g[0] == ["team", "success_pct"], "the sample does not show the table")


@pytest.mark.invariant("TS-10")
def test_a_name_in_the_order_the_table_lacks_is_listed_as_not_in_this_table(win, qtbot, tmp_path):
    """The order names ghost, then team; the table has team and success_pct: after the run, the Columns list has a
    row for ghost saying "not in this table", as for a column's settings, and the settings are kept as they were."""
    config = {"order": ["ghost", "team"]}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), config), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    view = columns_view(win)
    assert any(NOT_HERE in text for text in cell_texts(view, column_row(view, "ghost"))), cell_texts(
        view, column_row(view, "ghost"))
    assert config_of(tab) == config, config_of(tab)
    clean(win)


@pytest.mark.invariant("TS-10")
@pytest.mark.invariant("TS-14")
def test_moving_a_column_keeps_in_the_order_a_name_the_table_lacks(win, qtbot, tmp_path):
    """The order names ghost, then team; the table has team and success_pct: after the run, success_pct moved up with
    ▲ comes before team in the sample, and the order still names ghost (a setting for a column the table lacks is
    kept)."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), {"order": ["ghost", "team"]}), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    select_column(win, "success_pct")
    click(button(group(win, "Columns"), "▲"))
    wait_for_grid(win, lambda g: g and g[0] == ["success_pct", "team"], "▲ did not move the column")
    order = config_of(tab).get("order", [])
    assert "ghost" in order, f"moving a column dropped ghost from the order: {order}"
    clean(win)


# --- TS-2, TS-13, TS-14 through the form ------------------------------------------------------------------------------

@pytest.mark.invariant("TS-2")
def test_table_settings_show_taskloom_look_and_each_change_is_in_the_settings_and_the_sample(win, qtbot, tmp_path):
    """Unset, the form shows Taskloom's own look (font 13 px, borders 1 px). Font 15, padding 15, border colour black,
    the header row's fill amber and the stripes' fill green: each is written to the flow's settings and shows in the
    sample (the header cells amber, the 2nd body row green, a body cell 15 px with 15 px padding and black borders)."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS)), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    assert one(table_settings(win, "Font:"), QSpinBox).value() == 13
    assert one(table_settings(win, "Borders:"), QSpinBox).value() == 1

    enter(one(table_settings(win, "Font:"), QSpinBox), 15)
    enter(one(table_settings(win, "Padding:"), QSpinBox), 15)
    pick_colour(button(group(win, "Table settings"), "Border colour"), BLACK)
    pick_colour(one(table_settings(win, "Header row:"), QAbstractButton, "Fill"), AMBER)
    pick_colour(one(table_settings(win, "Rows:"), QAbstractButton, "Fill"), GREEN)

    written = config_of(tab)
    assert written["table"]["size"] == 15 and written["table"]["border"]["color"] == BLACK, written
    assert all(written["table"][f"padding_{side}"] == 15 for side in ("top", "right", "bottom", "left")), written
    assert written["header"] == {"fill": AMBER} and written["stripes"] == {"fill": GREEN}, written
    wait_for(lambda: [fill_of(data_table(win), 0, c) for c in range(2)] == [AMBER] * 2, QUICK, "the header's fill")
    table = data_table(win)
    assert [fill_of(table, 2, c) for c in range(2)] == [GREEN] * 2, [fill_of(table, 2, c) for c in range(2)]
    assert [fill_of(table, 1, c) for c in range(2)] != [GREEN] * 2
    look = look_of(win, 1, 0)
    assert look["size"] == 15 and look["padding"] == [15, 15, 15, 15] and look["border"][0] == (1, BLACK), look
    clean(win)


@pytest.mark.invariant("TS-13")
def test_more_sets_a_columns_number_format_and_the_sample_shows_it(win, qtbot, tmp_path):
    """Select share in the Columns list, More…: Percent with 1 decimal shows 0.955 as "95.5 %"; amount: Number with no
    thousands separator shows 1234.5 as "1234.50". The flow holds only what was set."""
    columns = {"team": ["Ingest", "Billing"], "share": [0.955, 0.5], "amount": [1234.5, -150.4]}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(columns)), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    more_for(win, "share", "share")
    choose(one(row(body(win), "Format:"), QComboBox), "Percent")
    enter(one(row(body(win), "Decimals:"), QSpinBox), 1)
    more_for(win, "amount", "amount")
    choose(one(row(body(win), "Format:"), QComboBox), "Number")
    thousands = one(row(body(win), "Decimals:"), QCheckBox, "thousands separator")
    assert thousands.isChecked(), "Number starts with the thousands separator"
    click(thousands)

    assert config_of(tab) == {"columns": {"share": {"number": {"format": "percent", "decimals": 1}},
                                          "amount": {"number": {"format": "number", "thousands": False}}}}, \
        config_of(tab)
    wait_for_grid(win, lambda g: g[1:] == [["Ingest", PERCENT.format("95.5"), "1234.50"],
                                           ["Billing", PERCENT.format("50.0"), "-150.40"]], "the formats do not show")
    clean(win)


@pytest.mark.invariant("TS-14")
def test_the_columns_list_sets_header_texts_order_and_show_and_keeps_one_column_shown(win, qtbot, tmp_path):
    """Header text "Success %"; ▲ moves success_pct before runs, ▼ moves team after it; Show unticked on runs hides
    it while its whole-row rule (runs above 1000: green) still fills the rows of Ingest and Search; team hidden too,
    success_pct is the last column shown: unticking it is refused (it stays ticked and shown, the settings
    unchanged)."""
    rule = {"columns": ["runs"], "row": True, "kind": "above", "a": 1000, "fill": GREEN}
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"team": TEAMS, "runs": RUNS,
                                                              "success_pct": SUCCESS["success_pct"]}),
                           {"rules": [rule]}), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")

    set_header_text(win, "success_pct", "Success %")
    wait_for_grid(win, lambda g: g and g[0] == ["team", "runs", "Success %"], "the header text does not show")
    select_column(win, "success_pct")
    click(button(group(win, "Columns"), "▲"))
    wait_for_grid(win, lambda g: g and g[0] == ["team", "Success %", "runs"], "▲ did not move the column")
    select_column(win, "team")
    click(button(group(win, "Columns"), "▼"))
    wait_for_grid(win, lambda g: g and g[0] == ["Success %", "team", "runs"], "▼ did not move the column")
    assert untick_show(win, "runs"), "runs' Show cannot be unticked"
    wait_for_grid(win, lambda g: g and g[0] == ["Success %", "team"], "the hidden column still shows")
    assert [[fill_of(data_table(win), r, c) for c in range(2)] for r in (1, 3)] == [[GREEN] * 2] * 2, \
        "a hidden column's whole-row rule does not fill its rows"

    written = config_of(tab)
    assert written["columns"] == {"success_pct": {"header": "Success %"}, "runs": {"show": False}}, written
    order = written.get("order", [])
    assert order + [c for c in ["team", "runs", "success_pct"] if c not in order] == ["success_pct", "team", "runs"]

    assert untick_show(win, "team")
    wait_for_grid(win, lambda g: g and g[0] == ["Success %"], "team still shows")
    before = copy.deepcopy(config_of(tab))
    untick_show(win, "success_pct")
    win.message_boxes.clear()  # (refused, maybe saying so)
    assert ticked(win, "success_pct") and config_of(tab) == before, config_of(tab)
    assert grid(win)[0] == ["Success %"], grid(win)[0]
    clean(win)


# --- TS-8: the sample does not depend on the editor's theme -----------------------------------------------------------

@pytest.fixture
def look_as_found(qapp, monkeypatch, tmp_path):
    """The application's look (style, palette, style sheet, tooltip colours, colour scheme) put back after the test;
    Save in Settings writes Windows' Startup script into this test's folder, never the real one."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    style, sheet, palette, tips = qapp.style().name(), qapp.styleSheet(), QApplication.palette(), QToolTip.palette()
    yield
    QGuiApplication.styleHints().unsetColorScheme()
    if qapp.style().name() != style:
        QApplication.setStyle(style)
    if qapp.styleSheet() != sheet:
        qapp.setStyleSheet(sheet)
    QApplication.setPalette(palette)
    QToolTip.setPalette(tips)
    settle()


def theme(win, name: str):
    """Tools > Settings…, Theme: `name`, then Save."""
    done = []

    def act(dialog):
        try:
            choice = labelled(dialog, "Theme")
            if isinstance(choice, QComboBox):
                choice.setCurrentIndex(choice.findText(name))
            else:
                next(b for b in choice.findChildren(QRadioButton) if b.text().replace("&", "") == name).click()
            press(dialog, "Save")
            done.append(None)
        except Exception as e:  # (raised again below, in the test)
            done.append(e)

    when_dialog_shows(win, act)
    menu(win, "Settings…").trigger()
    settle()
    assert done, "Tools > Settings… showed no dialog"
    if done[0] is not None:
        raise done[0]


@pytest.mark.invariant("TS-8")
def test_the_sample_is_the_same_html_in_the_light_and_the_dark_theme(win, qtbot, tmp_path, look_as_found):
    """The sample of the example's settings, in the Light theme and then in the Dark one: the same HTML."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS), EXAMPLE), select=None)
    run_now(win, qtbot, tab)
    theme(win, "Light")
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: len(g) == 1 + len(TEAMS), "the sample shows no table")
    light = sample(win).toHtml()

    theme(win, "Dark")
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: len(g) == 1 + len(TEAMS), "the sample shows no table in the Dark theme")

    assert sample(win).toHtml() == light


# --- each change in the form is one step of Undo ----------------------------------------------------------------------

@pytest.mark.invariant("TS-2")
@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-13")
@pytest.mark.invariant("TS-14")
def test_each_change_in_the_form_is_one_step_of_undo_and_redo(win, qtbot, tmp_path):
    """Each change made in the form (table settings, the Columns list, More…, a rule added, its kind, value, tick,
    fill, Edit SQL, a rule dragged, the Rows group) changes the flow; Undo then steps back through them one at a time,
    each to the flow as it was before that change, and Redo forward again."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code(SUCCESS)), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    undo, redo = menu(win, "Undo"), menu(win, "Redo")
    states = [copy.deepcopy(tab.doc.data)]

    def step(what, action):
        action()
        settle()
        assert tab.doc.data != states[-1], f"{what}: the flow did not change"
        states.append(copy.deepcopy(tab.doc.data))

    def rule_editor_row(label):
        return row(rule_box(win), label)

    step("font size", lambda: enter(one(table_settings(win, "Font:"), QSpinBox), 15))
    step("padding", lambda: enter(one(table_settings(win, "Padding:"), QSpinBox), 15))
    step("header row fill",
         lambda: pick_colour(one(table_settings(win, "Header row:"), QAbstractButton, "Fill"), AMBER))
    step("header text", lambda: set_header_text(win, "success_pct", "Success %"))
    step("a column up", lambda: (select_column(win, "success_pct"), click(button(group(win, "Columns"), "▲"))))
    step("a format", lambda: (more_for(win, "success_pct", "Success %"),
                              choose(one(row(body(win), "Format:"), QComboBox), "Number")))
    step("decimals", lambda: enter(one(row(body(win), "Decimals:"), QSpinBox), 1))
    step("add a rule", lambda: (select_column(win, "success_pct"), click(button(group(win, "Rules"), "Add rule…"))))
    step("its kind", lambda: choose(one(rule_editor_row("When it is:"), QComboBox), "Between"))
    step("its from value", lambda: enter(number_boxes(rule_box(win))[0], 80))
    step("its to value", lambda: enter(number_boxes(rule_box(win))[1], 95))
    step("its from tick", lambda: click(included(rule_box(win))[0]))
    step("its fill", lambda: pick_colour(one(rule_editor_row("Then:"), QAbstractButton, "Fill"), RED))
    step("a second rule", lambda: (select_column(win, "team"), click(button(group(win, "Rules"), "Add rule…"))))
    step("drag it to the top", lambda: drag_rule(win, 1, 0))
    step("Edit SQL", lambda: (open_rule(win, 1), click(button(rule_box(win), "Edit SQL"))))
    step("only the first rows", lambda: choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "Only the first"))
    step("the empty table's line", lambda: enter(one(row(group(win, "Rows"), "If the table is empty, show:"),
                                                     QLineEdit), "nothing today"))

    for expected in reversed(states[:-1]):
        undo.trigger()
        settle()
        assert tab.doc.data == expected, "an Undo did not go back exactly one change"
    for expected in states[1:]:
        redo.trigger()
        settle()
        assert tab.doc.data == expected, "a Redo did not go forward exactly one change"
    clean(win)
