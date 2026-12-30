"""Undo and Redo of what you type (docs/promises/field-undo.yaml, UN-1 and UN-2): in every text field of the window
and its windows, step by step, until Taskloom itself is closed, also after another field, block, tab or window, after
closing the flow or the window and opening it again; a password's typing is forgotten once its field is left.

All through the editor's window, with the keys a user presses, sent to where the keyboard is. A field is known by what
is read beside it, as Properties builds its boxes again after a change. Nothing new is asked for by name here: a test
looks at the field's text, at the flow the tab holds and at the file a save writes.

One step is what the box itself takes back with one Undo while you stay in it. Each change typed here is all of the text
replaced by another (Ctrl+A, then the new text): one step in every kind of box."""

import copy
import gc
import importlib
import inspect
import pkgutil
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml
from PySide6.QtCore import QDate, QDateTime, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QDateTimeEdit, QDialog,
                               QDialogButtonBox, QDockWidget, QDoubleSpinBox, QFormLayout, QGraphicsTextItem,
                               QInputDialog, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QSpinBox,
                               QTableWidget, QTabWidget, QTextEdit, QWidget)

import taskloom.editor
import test_save_and_commit as save_and_commit
import test_stylizer_form_any_number as any_number
from taskloom.block import fields, setting_label
from taskloom.registry import discover
from tests.mouse import double_click_at
from test_find_bar import open_find
from test_paths_editor_editing import (PYTHON, clean, codes_in, error_shown, flow_file, menu, press_new, saved,
                                       select_only, settle)
from test_save_and_commit import SAVE_AND_COMMIT, needs_git, new_repo, windows_opened
from test_stylizer_form_any_number import BASE, let_go, parts
from test_table_look import click_cell, look_bar, look_more, look_scope
from test_table_stylizer_editor import QUICK, choose, wait_for
from test_table_stylizer_editor import flow as stylizer_flow
from test_table_stylizer_editor import opened as stylizer_opened

git_config = save_and_commit.git_config  # autouse fixtures of those files, bound here (not imported: pyflakes)
taskloom_home = any_number.taskloom_home

UN1, UN2 = pytest.mark.invariant("UN-1"), pytest.mark.invariant("UN-2")
CTRL, SHIFT = Qt.ControlModifier, Qt.ShiftModifier  # (Qt's Ctrl is Cmd on a Mac)
REDO_KEYS = {"the system's own": None, "Ctrl+Y": (Qt.Key_Y, CTRL), "Ctrl+Shift+Z": (Qt.Key_Z, CTRL | SHIFT)}


@pytest.fixture
def win(win):
    """The editor window. What it asks as it is closed with unsaved changes, at the end of a test, is no surprise."""
    yield win
    win.message_boxes[:] = [box for box in win.message_boxes if box[1][0] != "Unsaved changes"]


# --- the keyboard ----------------------------------------------------------------------------------------------------

def here() -> QWidget:
    """Where the keyboard is."""
    w = QApplication.focusWidget()
    front = QApplication.activeWindow()  # (without the keyboard, QTest would end Python)
    assert w is not None, f"the keyboard is nowhere: no field took the click (in front: {front})"
    return w


def key(which, modifiers=Qt.NoModifier):
    QTest.keyClick(here(), which, modifiers)
    settle()


def undo():
    """The system's own Undo key (Ctrl+Z, Cmd+Z on a Mac)."""
    QTest.keySequence(here(), QKeySequence(QKeySequence.Undo))
    settle()


def redo(how="the system's own"):
    if REDO_KEYS[how]:
        return key(*REDO_KEYS[how])
    QTest.keySequence(here(), QKeySequence(QKeySequence.Redo))
    settle()


def shown() -> str:
    """The text of the field the keyboard is in."""
    w = here()
    if isinstance(w, QPlainTextEdit | QTextEdit):
        return w.toPlainText()
    if hasattr(w, "scene"):  # a text on the canvas being edited
        return w.scene().focusItem().toPlainText()
    if isinstance(w, QDoubleSpinBox | QSpinBox):
        return w.cleanText()  # (without its unit)
    return w.currentText() if isinstance(w, QComboBox) else w.text()


def replace(text: str):
    """All of the field's text replaced by `text`: one step."""
    key(Qt.Key_A, CTRL)
    if text:
        QTest.keyClicks(here(), text)
    else:
        key(Qt.Key_Delete)
    settle()


def steps(press, times: int) -> list[str]:
    """What the field shows after each of `times` presses."""
    seen = []
    for _ in range(times):
        press()
        seen.append(shown())
    return seen


class KeyboardStays(QObject):
    """On a computer a menu leaves the keyboard in the field it is of. Offscreen it would take it, as every window does
    there but a tooltip, which the system is told each menu is."""

    def eventFilter(self, shown_now, event):
        if event.type() == QEvent.Show and isinstance(shown_now, QMenu):
            shown_now.windowHandle().setFlags(Qt.ToolTip)
        return False


def by_the_menu(words: str, once_open=lambda: None) -> str:
    """Right-click in the field the keyboard is in and click `words` in its menu (`once_open` is called first): what the
    field shows then, or that it was grey there."""
    w, items, stays = here(), [], KeyboardStays()
    box = w.viewport() if hasattr(w, "viewport") else w.findChild(QLineEdit) or w
    writing = w.scene().focusItem() if hasattr(w, "scene") else None  # (a text on the canvas)
    at = w.mapFromScene(writing.sceneBoundingRect().center()) if writing else box.rect().center()

    def click_it():  # (a number's menu waits for you inside the right-click)
        opened = QApplication.activePopupWidget()
        if not isinstance(opened, QMenu):
            return
        timer.stop()
        once_open()
        (item,) = [a for a in opened.actions() if a.text().replace("&", "").startswith(words)]
        items.append(item.isEnabled())
        QTest.mouseClick(opened, Qt.LeftButton, Qt.NoModifier, opened.actionGeometry(item).center())
        opened.close()

    timer = QTimer(interval=20)
    timer.timeout.connect(click_it)
    timer.start()
    QApplication.instance().installEventFilter(stays)
    try:
        QTest.mouseClick(box, Qt.RightButton, Qt.NoModifier, at)
        QApplication.sendEvent(box, QContextMenuEvent(QContextMenuEvent.Mouse, at, box.mapToGlobal(at)))
        wait_for(lambda: items, QUICK, "the right-click opened no menu")
    finally:
        timer.stop()
        QApplication.instance().removeEventFilter(stays)
    settle()
    assert here() is w and (writing is None or w.scene().focusItem() is writing), "the field is left"
    return shown() if items == [True] else "grey"


# --- the fields, found by what they are ------------------------------------------------------------------------------

class Field(NamedTuple):
    widget: QWidget
    cell: object = None  # a table's cell: its item

    def click(self):
        """Click into it, as you do to type in it (a cell: a double-click)."""
        w = self.widget
        if self.cell is not None:
            w.scrollToItem(self.cell)
            double_click_at(w.viewport(), w.visualItemRect(self.cell).center())
        else:
            box = w.findChild(QLineEdit) if isinstance(w, QAbstractSpinBox | QComboBox) else w
            QTest.mouseClick(box.viewport() if isinstance(w, QPlainTextEdit | QTextEdit) else box, Qt.LeftButton)
        settle()

    @property
    def secret(self) -> bool:
        return isinstance(self.widget, QLineEdit) and self.widget.echoMode() != QLineEdit.Normal


def inside(widget, kinds) -> bool:
    parent = widget.parentWidget()
    return parent is not None and (isinstance(parent, kinds) or inside(parent, kinds))


def beside(widget) -> str:
    """What is read beside, above or in the box: its label, else the grey text in it, else its tooltip's first words."""
    w = widget
    while w.parentWidget() is not None:
        labels = [form.labelForField(w) for form in w.parentWidget().findChildren(QFormLayout)]
        at = w.geometry()  # (a code box's label stands over it)
        labels += [over for over in w.parentWidget().findChildren(QLabel, options=Qt.FindDirectChildrenOnly)
                   if over.isVisible() and not over.text().endswith(":")
                   and over.x() == at.x() and 0 <= at.y() - over.geometry().bottom() < 12]
        if label := next((label.text() for label in labels if isinstance(label, QLabel)), ""):
            return label
        if isinstance(w, QDialog):
            break
        w = w.parentWidget()
    grey = widget.placeholderText() if hasattr(widget, "placeholderText") else ""
    return grey or widget.objectName() or widget.toolTip()[:40] or type(widget).__name__


def takes_typing(w) -> bool:
    if not w.isVisible() or not w.isEnabled() or w.focusPolicy() == Qt.NoFocus:
        return False
    if isinstance(w, QComboBox):
        return w.isEditable()
    if isinstance(w, QLineEdit):
        return not w.isReadOnly() and not inside(w, QAbstractSpinBox | QComboBox | QAbstractItemView)
    return isinstance(w, QPlainTextEdit | QTextEdit | QAbstractSpinBox) and not w.isReadOnly()


def fields_in(*roots) -> dict[str, Field]:
    """Every line, text, code, number, date and table cell shown in `roots` that takes typing, by what is read beside
    it (numbered where the same is read twice)."""
    found = []
    for root in roots:
        for w in [root, *root.findChildren(QWidget)]:
            if takes_typing(w):
                found.append((beside(w), Field(w)))
            elif isinstance(w, QTableWidget) and w.isVisible() and w.editTriggers() & QAbstractItemView.DoubleClicked:
                items = [(r, c, w.item(r, c)) for r in range(w.rowCount()) for c in range(w.columnCount())]
                found += [(f"{beside(w)}, row {r + 1} column {c + 1}", Field(w, item)) for r, c, item in items
                          if item is not None and item.flags() & Qt.ItemIsEditable]
    names, seen = {}, {}
    for name, field in found:
        seen[name] = seen.get(name, 0) + 1
        names[name if seen[name] == 1 else f"{name} ({seen[name]})"] = field
    return names


def the_field(win, label: str) -> Field:
    """The field of Properties with this label."""
    return fields_in(win.properties)[label]


def go_into(roots, name: str) -> Field:
    """Click into the field called `name`; again where the first click only ended the edit of the field you were in
    (its panel is built anew then, and the box clicked is gone)."""
    for _ in range(3):
        if QApplication.activeWindow() is None:  # (offscreen, no window is in front once a small one closed)
            window = roots()[0].window()
            window.activateWindow()
            QTest.qWaitForWindowActive(window)
        field = fields_in(*roots())[name]
        field.click()
        if (now := QApplication.focusWidget()) is not None and takes_typing(now) or isinstance(now, QLineEdit):
            break
    return field


def leave_for_another(*roots, but: str):
    """Go to another field of the window (another box that takes the keyboard where there is no other field)."""
    others = [f for name, f in fields_in(*roots).items() if name != but and f.cell is None]
    if others:
        others[0].click()
    else:
        box = next(w for root in roots for w in root.window().findChildren(QWidget)
                   if w.isVisible() and w.isEnabled() and w.focusPolicy() & Qt.TabFocus and not takes_typing(w)
                   and w is not QApplication.focusWidget() and not inside(w, QAbstractSpinBox | QComboBox))
        box.setFocus(Qt.TabFocusReason)
    settle()


# --- the walk --------------------------------------------------------------------------------------------------------

TEXTS, NUMBERS, TIMES = ("a1", "a2", "a3"), ("11", "12", "13"), ("11m", "12m", "13m")


def is_date(field: Field) -> bool:
    return isinstance(field.widget, QDateTimeEdit) and "d" in field.widget.displayFormat()


def right(seen: list[str], want: list[str], date: bool) -> bool:
    """Whether the presses showed the texts wanted. A date typed is a step for its year, its month and its day (as the
    box itself steps): there, each text wanted comes, in order, the last one at the end."""
    if not date:
        return seen == want
    rest = iter(seen)
    return all(text in rest for text in want) and seen[-1] == want[-1]


def adds_a_row(widget) -> bool:
    """Properties' line under a table that adds a row to it."""
    grey = getattr(widget, "placeholderText", str)()
    return "a row" in grey or "row:" in grey


def with_weekday(widget) -> bool:
    """A date shown with its day of the week, which cannot be typed over: it is changed with the arrow keys."""
    return isinstance(widget, QDateTimeEdit) and "ddd" in widget.displayFormat()


def give(widget, now: str, value: str):
    """Type `value` over all of the field's text, `now`; or press an arrow key once on a date's day."""
    if with_weekday(widget):
        key(Qt.Key_End)
        key(Qt.Key_Up if value[-10:] > now[-10:] else Qt.Key_Down)
    else:
        replace(value)


def three_values(field: Field, takes) -> list[str]:
    """Three texts to type that the field does not show now, and takes (`takes`: the block's setting, if it is one)."""
    w = field.widget
    if isinstance(w, QDateTimeEdit):
        if with_weekday(w):  # (away from the month's end, where the arrow stops)
            days = [w.date().addDays(n if w.date().day() < 16 else -n) for n in (1, 2, 3)]
            return [w.locale().toString(day, w.displayFormat()) for day in days]
        if is_date(field):
            days = [QDateTime(QDate(2031, 3, day), w.time()) for day in (15, 16, 17)]
            return [w.locale().toString(day, w.displayFormat()) for day in days]
        return [f"{w.time().hour():02}:{minute}" for minute in ("11", "22", "33")]
    if isinstance(w, QAbstractSpinBox):
        low = max(int(w.minimum()) + (w.minimum() > int(w.minimum())), 0)
        return [str(n) for n in range(low, low + 5) if n != w.value()][:3]
    if takes is not None:
        for texts in (TEXTS, NUMBERS, ("1", "2", "3"), TIMES):
            try:
                for text in texts:
                    takes.coerce([text] if isinstance(takes, fields.List | fields.Names) else text)
                return list(texts)
            except (ValueError, TypeError):
                pass
    now = "" if field.cell else getattr(w, "text", str)() or getattr(w, "placeholderText", str)()
    if re.fullmatch(r"\d+(\.\d+)?%", now):
        return ["51%", "62%", "73%"]
    if adds_a_row(w):  # (nothing before the = adds none)
        return ["=a1", "=a2", "=a3"]
    return list(NUMBERS if re.fullmatch(r"\d+(\.\d+)?", now) else TEXTS)


def typed_and_taken_back(roots, name: str, values: list[str], holds) -> str | None:
    """Type `values` in the field called `name`, go to another field, come back; Undo and Redo as many times: each
    text comes again, in the box and in what `holds()` gives (the flow). What is wrong, if anything is."""
    def leave():
        leave_for_another(*roots(), but=name)
        return copy.deepcopy(holds())

    before, field = copy.deepcopy(holds()), go_into(roots, name)
    secret, date, start = field.secret, is_date(field), shown()
    typed = [start]
    # Written back in the flow otherwise than it was, though it means the same: a name given back, a font or an input's
    # name typed that was the default one. There, the flow must only hold no more what was typed. (A line that adds a
    # row: Undo there gives back its text; the row it added is taken back on the canvas.)
    otherwise = name == "Name" or name.startswith("from ") or isinstance(field.widget, QComboBox)
    adds, weekday = adds_a_row(field.widget), with_weekday(field.widget)
    for value in values:
        give(here(), typed[-1], value)
        typed.append(shown())
    if typed[1:] != values:
        return f"typed {values}, it shows {typed[1:]}"
    if weekday:  # (presses of an arrow key: one step or several)
        typed = [start, typed[-1]]
    after = leave()
    if name not in fields_in(*roots()):
        return "it is gone after going to another field"
    go_into(roots, name)
    now = shown()
    redo_keys = list(REDO_KEYS)
    if secret:  # (UN-2: forgotten; that it cannot be found either: the tests of UN-2 below)
        seen = steps(undo, 2) + [t for how in redo_keys for t in steps(lambda how=how: redo(how), 1)]
        return None if set(seen) == {now} else "a password's typing comes back after leaving it"
    want = typed[::-1] if now != typed[-1] else typed[-2::-1]  # (written anew as you left it: one more step)
    times = len(want) * (6 if date else 1)
    undone = steps(undo, times)
    if not right(undone, want, date):
        return f"typed {typed[1:]} over {start!r}; back in it, Undo shows {undone}, not {want}"
    redone = [t for i in range(times) for t in steps(lambda i=i: redo(redo_keys[i % 3]), 1)]
    if not right(redone, [*want[-2::-1], now], date):
        return f"after Undo to {start!r}, Redo shows {redone}, not {[*want[-2::-1], now]}"
    if leave() != after:
        return "after Undo and Redo the flow does not hold what was typed"
    go_into(roots, name)
    steps(undo, times)
    held = leave()
    if held != before and not adds and (held == after or not otherwise):
        return f"after Undo the flow does not hold what it held before: {held}, not {before}"
    return None


def taken_back_by_its_menu(roots, name: str, value: str, holds) -> str | None:
    """Type `value` in the field called `name`, right-click in it at once and click Undo in the menu: the field shows
    the text before. A menu that opens is not leaving the field: the flow (`holds()`) is not written then. What is
    wrong, if anything is."""
    field, held = go_into(roots, name), []
    start = now = shown()
    give(here(), start, value)
    before = copy.deepcopy(holds())
    try:
        for _ in range(6 if is_date(field) else 1):  # (a date typed is a step for its year, its month and its day)
            now = by_the_menu("Undo", lambda: held.append(copy.deepcopy(holds())))
            if now == start:
                break
    except AssertionError as e:
        return f"typed {value!r}, then a right-click: {e}"
    if now != start and not field.secret:
        return f"typed {value!r} over {start!r}, then a right-click: Undo in the menu shows {now!r}"
    return None if held[0] == before else f"typed {value!r}: the flow is written when the right-click menu opens"


def walk(roots, holds=lambda: None, put_back=lambda before: None, takes=lambda name: None, but=()) -> list[str]:
    """Every field in `roots()` now, one after another, with 1 and with 3 typed changes, and with Undo of its
    right-click menu as soon as it is typed in: what is wrong, by field. (Printed: how many fields it found.)"""
    names = [name for name in fields_in(*roots()) if name not in but]
    print(f"walked {len(names)} fields: {', '.join(names)}")
    wrong = []
    for name in names:
        for changes in (1, 3, None):  # (None: one, and its menu at once)
            before = copy.deepcopy(holds())
            field = fields_in(*roots()).get(name)
            if field is None:
                wrong.append(f"{name}: not shown any more")
                break
            values = three_values(field, takes(name))
            problem = (typed_and_taken_back(roots, name, values[:changes], holds) if changes
                       else taken_back_by_its_menu(roots, name, values[0], holds))
            put_back(before)
            if problem:
                wrong.append(f"{name}, {changes or 1} typed: {problem}")
                break
    assert names, "no text field was found"
    return wrong


def told(wrong: dict[str, list[str]]) -> str:
    return "\n".join(f"{where}: {w}" for where, all_of_it in wrong.items() for w in all_of_it)


def flow_now(tab) -> dict:
    """What the flow holds (but the mark a rename leaves on its block, by which its earlier results are found)."""
    now = copy.deepcopy(tab.doc.data)
    for spec in now["blocks"].values():
        spec.pop("id", None)
    return now


def flow_put_back(win, *blocks):
    """For a walk of a flow: what a field left changed in it is taken back on the canvas (a field's walk leaves it as it
    was, unless it goes wrong), and `blocks` are selected again, so that the next field is there."""
    def put_back(before):
        tab = win.current
        for _ in range(9):
            if flow_now(tab) == before:
                break
            tab.view.setFocus(Qt.OtherFocusReason)
            menu(win, "Undo").trigger()
            settle()
        if blocks and tab.scene.selected_block_ids() != list(blocks):
            select_only(tab, *blocks)
        let_go()
    return put_back


# --- the walk: Properties of every block type ------------------------------------------------------------------------

BLOCKS = discover(None).blocks
CHOSEN = (fields.Choice, fields.Bool, fields.Connection)  # settings with nothing to type
BY_A_CHOICE = {"Cron", "Every", "At", "Keep runs"}  # typed in the boxes a choice shows: the test after the next


def looks(cls) -> list[dict]:
    """Settings of the block type with which, one after another, Properties shows each of its settings: those of a
    setting shown only with others (only_if) have these set; each table of names and values has a row."""
    rows = {k: [{"key": "k", "value": "v"}] for k, f in cls.config.items() if isinstance(f, fields.KeyValues)}

    def needed(name) -> dict:
        others = {}
        for other, values in cls.config[name].only_if.items():
            default = cls.config[other].default
            others |= {**needed(other), **({} if default in values else {other: list(values)[0]})}
        return others

    found = [rows]
    for name in cls.config:
        if (config := {**rows, **needed(name)}) not in found:
            found.append(config)
    return found


def shown_in_properties(win, tmp_path, cls, config, **spec):
    """A new flow with one block of this type, its Properties open. Its inputs each have a connected block where the
    type names what comes from each."""
    blocks, edges = {"it": {"type": cls.type_id, "config": copy.deepcopy(config), "position": [300, 0], **spec}}, []
    for f in cls.config.values():
        if isinstance(f, fields.SourceNames):
            blocks["first"] = {"type": "data.text", "config": {"text": "x"}, "position": [0, 0]}
            edges = [f"first.text -> it.{f.port}"]
    path = flow_file(tmp_path / f"look{len(win.tabs_list())}.yaml", blocks, edges)
    tab = win.open_flow(path)
    select_only(tab, "it")
    win.activateWindow()  # (offscreen, the window is no more in front once some tabs are closed)
    assert QTest.qWaitForWindowActive(win), f"in front: {QApplication.activeWindow()}"
    return tab


@UN1
@pytest.mark.parametrize("type_id", sorted(t for t, cls in BLOCKS.items()
                                           if not any(getattr(f, "own_panel", False) for f in cls.config.values())))
def test_every_field_of_a_blocks_properties_takes_back_what_was_typed(win, tmp_path, type_id):
    """In each text field of the block's Properties (with each choice that shows other fields): type a change (then
    three), click another field, come back. Each Undo shows the text before, each Redo the text after, and the flow
    holds what the field shows. A setting to type that no walk reached fails the test."""
    cls, wrong, reached = BLOCKS[type_id], [], set()
    settings = {setting_label(k, f): f for k, f in cls.config.items()}
    for config in looks(cls):
        tab = shown_in_properties(win, tmp_path, cls, config)
        fresh = set(fields_in(win.properties)) - reached
        if fresh:
            wrong += [f"{config}: {w}" for w in walk(lambda: [win.properties], lambda tab=tab: flow_now(tab),
                                                     flow_put_back(win, "it"), settings.get, but=reached)]
        reached |= fresh
        clean(win)
        win.close_tab(tab)
    missed = [label for label, f in settings.items() if not isinstance(f, CHOSEN) and label not in BY_A_CHOICE
              and not any(name.startswith("from " if isinstance(f, fields.SourceNames) else label) for name in reached)]
    assert not missed, f"no text field was found for {missed}; found: {sorted(reached)}"
    assert not wrong, "\n".join(wrong)


@UN1
@pytest.mark.parametrize("spec", [
    {"retry": {"policy": "fixed", "delay": "10s", "max_attempts": 2}}, {"retry": {"policy": "exponential"}},
    {"config": {"cron": "0 7 * * *"}}, {"config": {"cron": "15 * * * *"}}, {"config": {"cron": "0 7 3 * *"}},
    {"config": {"every": "5 minutes"}}, {"config": {"cron": "0 7 1 1 *"}}, {"config": {"at": "2031-03-14 15:30"}},
    {"config": {"keep": "5"}}, {"config": {"keep": "5 days"}}], ids=str)
def test_every_field_that_a_choice_shows_takes_back_what_was_typed(win, tmp_path, spec):
    """The same in the fields shown with each Retry policy, each kind of Schedule and each way to keep runs."""
    cls = BLOCKS["trigger.schedule" if "config" in spec else "data.read_file"]
    config = spec.get("config", {})
    tab = shown_in_properties(win, tmp_path, cls, config, **{k: v for k, v in spec.items() if k != "config"})
    wrong = walk(lambda: [win.properties], lambda: flow_now(tab), flow_put_back(win, "it"))
    assert not wrong, "\n".join(wrong)


@UN1
def test_every_field_of_the_table_stylizers_form_takes_back_what_was_typed(win, tmp_path):
    """The same in the Table Stylizer's own form: as it opens, with More… open for each thing it styles, and in each
    rule."""
    path = stylizer_flow(tmp_path / "table.yaml", "output = [{'a': 1, 'b': 2}]", copy.deepcopy(BASE))
    tab = stylizer_opened(win, path)
    wrong, reached = [], set()
    for part, roots in parts(win):
        fresh = set(fields_in(*roots())) - (reached if part.startswith("More") else set())
        if fresh:
            wrong += [f"{part}: {w}" for w in walk(roots, lambda: flow_now(tab), flow_put_back(win, "stylize"),
                                                   but=set(fields_in(*roots())) - fresh)]
        reached |= fresh if part.startswith("More") else set()
        let_go()
    assert not wrong, "\n".join(wrong)


# --- the walk: the window's other panels -----------------------------------------------------------------------------

@UN1
def test_every_field_of_the_panels_takes_back_what_was_typed(win, qtbot, tmp_path):
    """The same in the search of the blocks tree, Flow settings, Parameters and its date, a text on the canvas (in
    Properties), a block's Input values, the zoom, and the find bars of the Log and of a code box."""
    path = flow_file(tmp_path / "panels.yaml", {
        "code": {"type": "logic.python", "position": [0, 0], "config": {"inputs": ["n"], "code": "output = n"},
                 "inputs": {"n": {"type": "int", "value": 4}}}},
        name="panels", params={"day": {"type": "text", "value": "today"}},
        notes={"note": {"text": "a note", "x": 0, "y": 200}})
    win.resize(1500, 1000)
    tab, wrong = win.open_flow(path), {}
    for dock in win.findChildren(QDockWidget):
        dock.show()
        dock.raise_()
        pages = [(tabs, i) for tabs in dock.findChildren(QTabWidget) for i in range(tabs.count())]
        for tabs, i in pages or [(None, 0)]:
            if tabs is not None:
                tabs.setCurrentIndex(i)
            settle()
            if fields_in(dock):
                name = tabs.tabText(i) if tabs is not None else dock.windowTitle()
                wrong[name] = walk(lambda dock=dock: [dock], lambda: flow_now(tab), flow_put_back(win))
    win.right_tabs.setCurrentWidget(win.properties)
    tab.scene.clearSelection()
    (note,) = [i for i in tab.scene.items() if isinstance(i, QGraphicsTextItem) and i.toPlainText() == "a note"]
    note.setSelected(True)
    settle()
    wrong["a text on the canvas, in Properties"] = walk(lambda: [win.properties], lambda: flow_now(tab),
                                                        flow_put_back(win))
    select_only(tab, "code")
    wrong["the canvas"] = walk(lambda: [tab], lambda: flow_now(tab), flow_put_back(win))
    win.bottom_tabs.setCurrentWidget(win.log)
    code_box = the_field(win, "Code").widget
    for name, text in {"the Log": win.log.text, "a code box": code_box}.items():
        bar = open_find(win, qtbot, text).field
        wrong[f"the find bar of {name}"] = walk(lambda bar=bar: [bar])
    assert not any(wrong.values()), told(wrong)


@UN1
def test_a_text_on_the_canvas_takes_back_what_was_typed_in_it(win, tmp_path):
    """Double-click a text on the canvas, type three changes, click another field, double-click the text again:
    Undo three times and Redo three times go through what was typed, and the flow holds what it shows. Type another and
    right-click at once: the menu stays, nothing is written yet, and its Undo shows the text before."""
    tab, held = win.open_flow(flow_file(tmp_path / "note.yaml", {"code": PYTHON}, notes={
        "note": {"text": "a note", "x": 0, "y": 300}})), []
    win.resize(1400, 900)
    settle()

    def item():
        return next(i for i in tab.scene.items() if isinstance(i, QGraphicsTextItem)
                    and i.toPlainText() in ("a note", "a1", "a2", "a3"))

    def enter():
        middle = item().mapToScene(item().boundingRect().center())
        tab.view.centerOn(middle)
        settle()
        double_click_at(tab.view.viewport(), tab.view.mapFromScene(middle))
        settle()

    enter()
    for text in ("a1", "a2", "a3"):
        replace(text)
    Field(win.palette_panel.search).click()
    assert tab.doc.data["notes"]["note"]["text"] == "a3"
    enter()
    undone, redone = steps(undo, 3), steps(redo, 3)
    replace("b1")
    by_its_menu = by_the_menu("Undo", lambda: held.append(tab.doc.data["notes"]["note"]["text"]))
    assert (undone, redone) == (["a2", "a1", "a note"], ["a1", "a2", "a3"])
    assert (by_its_menu, held) == ("a3", ["a3"])


# --- the walk: every window ------------------------------------------------------------------------------------------

CONNECTIONS = {"db": {"kind": "jdbc", "url": "jdbc:h2:mem:db", "user": "ana", "properties": {"mode": "x"}},
               "app": {"kind": "ssh", "host": "localhost", "user": "ana"},
               "mail": {"kind": "smtp", "host": "localhost", "from": "ana@example.com"},
               "web": {"kind": "api", "base_url": "http://localhost:1"}}
# Windows of Taskloom that the walk does not open, and why: all but the first have no field to type in.
NO_FIELD = {"SendDialog": "the server's key and its repeat, shown once a server answers: NewKeyBox's two boxes, walked",
            "OverlapDialog": "buttons only: what to do with a run still going",
            "TurnOffDialog": "buttons only: when to turn the scheduler service off",
            "CheckFlowsDialog": "ticks and a text to read",
            "BlockResultsDialog": "a run's values, to read",
            "LookSendDialog": "ticks and what each server answered",
            "UpdateDownload": "a download's progress"}


def in_window(open_it):
    """Opened as you open it, from a menu or a button (it waits for you inside the click)."""
    return lambda win, do: windows_opened(win, lambda: open_it(win), do)


def made(make):
    """Made as Taskloom makes it, where opening it takes a run, a server or a missed schedule."""
    def open_it(win, do):
        dialog = make(win)
        dialog.show()
        settle()
        try:
            do(dialog)
        finally:
            dialog.hide()
            dialog.deleteLater()
    return open_it


def dialog_named(module: str, name: str):
    return getattr(importlib.import_module(f"taskloom.editor.{module}"), name)


def credentials_with_a_card(win):
    win.home.set_secret("UAT.key", "a-value-of-uat")
    menu(win, "Credentials…").trigger()


WINDOWS = {
    "RunDialog": made(lambda win: dialog_named("dialogs", "RunDialog")(
        "sales", {"day": {"type": "text", "value": "today"}}, {"day": "today"}, win)),
    "SettingsDialog": in_window(lambda win: menu(win, "Settings…").trigger()),
    "ConnectionsDialog": in_window(lambda win: menu(win, "Connections…").trigger()),
    "CredentialsDialog": in_window(credentials_with_a_card),
    "PythonEnvDialog": in_window(lambda win: menu(win, "Python environment…").trigger()),
    "CommitDialog": in_window(lambda win: menu(win, SAVE_AND_COMMIT).trigger()),
    "ReusableBlockDialog": made(lambda win: dialog_named("dialogs", "ReusableBlockDialog")(
        lambda title: "", win, block="code", flow="sales")),
    "ChooseInputsDialog": made(lambda win: dialog_named("dialogs", "ChooseInputsDialog")(
        "code", ["n"], {"n": 4}, {}, None, win)),
    "AskDialog": made(lambda win: dialog_named("dialogs", "AskDialog")("ask", "How many?", "number", [], 4, win)),
    "CatchUpDialog": made(lambda win: dialog_named("dialogs", "CatchUpDialog")("sales", 90, lambda n: None, win)),
    "NewKeyBox": made(lambda win: dialog_named("send_dialog", "NewKeyBox")("New key", "The server's key", win)),
    "LookWindow": made(lambda win: dialog_named("stylizer", "LookWindow")(win.home, {}, "", win)),
}


def ready_for_windows(win, tmp_path):
    """A saved flow with a parameter in a Git repository, open; a connection of each kind."""
    repo = new_repo(tmp_path / "flows")
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "connections.yaml").write_text(yaml.safe_dump(CONNECTIONS), encoding="utf-8")
    return win.open_flow(flow_file(repo / "sales.yaml", {"code": PYTHON},
                                   params={"day": {"type": "text", "value": "today"}}))


@UN1
def test_every_window_of_taskloom_is_walked_or_has_no_field():
    """A window added to Taskloom is walked below, or listed above as having nothing to type in, with the reason; one
    listed so builds no box that takes typing."""
    for module in pkgutil.iter_modules(taskloom.editor.__path__):
        if not module.name.startswith("__"):
            importlib.import_module(f"taskloom.editor.{module.name}")

    def all_below(cls):
        return {c for sub in cls.__subclasses__() for c in (sub, *all_below(sub))}

    windows = {c.__name__: c for c in all_below(QDialog) if c.__module__.startswith("taskloom.editor")}
    assert set(windows) == set(WINDOWS) | set(NO_FIELD)
    builds = re.compile(r"Q(?:Line|PlainText|Text|Date|Time|DateTime)Edit\((?!readOnly=True)|SpinBox\(|CodeEdit"
                        r"|editable=True")
    assert {name: found for name in NO_FIELD if (found := builds.findall(inspect.getsource(windows[name])))} == {}


@UN1
@needs_git
@pytest.mark.parametrize("name", sorted(WINDOWS))
def test_every_field_of_a_window_takes_back_what_was_typed(win, tmp_path, name):
    """In each text field of the window: type a change (then three), go to another field, come back: each Undo shows the
    text before, each Redo the text after. In Connections, for a connection of each kind; in Table look, for each part
    of the table; in Catch up, with the number chosen."""
    ready_for_windows(win, tmp_path)
    wrong, opened = {}, []

    def walked(window):
        opened.append(type(window).__name__)
        if name == "ConnectionsDialog":
            for i, connection in enumerate(sorted(CONNECTIONS)):
                window.names.setCurrentRow(i)
                settle()
                wrong[connection] = walk(lambda: [window])
            return
        if name == "LookWindow":
            for scope in ("Header row", "Body", "Whole table"):
                click_cell(window, 0, 0)
                choose(look_scope(window), scope)
                wrong[scope] = walk(lambda: [look_bar(window), look_more(window)])
            return
        if name == "CatchUpDialog":
            window.latest.click()
        wrong[name] = walk(lambda: [window])

    WINDOWS[name](win, walked)
    win.message_boxes.clear()  # (Connections asks to keep what the walk changed: no)
    assert opened == [name]
    assert not any(wrong.values()), told(wrong)


@UN1
def test_the_name_asked_for_a_new_connection_takes_back_what_was_typed(win):
    """The small window that asks for one text (a new connection's name; a card's, a link's and an output's are the
    same): type three names, press Cancel; New… again: Undo brings back each name typed, then the empty box."""
    seen, timer = [], QTimer(win, interval=20)

    def ask():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QInputDialog):
            return
        timer.stop()
        try:
            Field(box.findChild(QLineEdit)).click()
            if not seen:
                for text in ("one", "two", "three"):
                    replace(text)
            now = shown()
            seen.append([now, *steps(undo, 3 if now == "three" else 4)])
            steps(redo, 4)
        finally:
            box.reject()

    def press_new_twice(window):
        for _ in range(2):
            timer.start()
            press_new(window, "ssh")

    timer.timeout.connect(ask)
    windows_opened(win, lambda: menu(win, "Connections…").trigger(), press_new_twice)
    assert seen[0] == ["three", "two", "one", ""]
    assert seen[1] == ["", "three", "two", "one", ""] or seen[1] == ["three", "two", "one", ""]


# --- one field: where you go before you come back --------------------------------------------------------------------

CODE_BLOCK = {"type": "logic.python", "position": [0, 0], "config": {"inputs": [], "code": "start"}}
OTHER = {**CODE_BLOCK, "position": [300, 0], "config": {"inputs": [], "code": "other"}}
CODE_FIELD, TYPED = "Code", ["a1", "a2", "a3"]


def code_flow(win, path, **blocks):
    """A flow of Python Code blocks (their code: start), saved, open, its block `it` shown in Properties."""
    tab = win.open_flow(flow_file(path, {"it": CODE_BLOCK, **blocks}))
    win.resize(1400, 900)
    select_only(tab, "it")
    return tab


def code_of(tab, block="it") -> str:
    return tab.doc.data["blocks"][block]["config"]["code"]


def enter_code(win, tab=None, block="it"):
    """Click into the Code box of the block's Properties."""
    if tab is not None:
        select_only(tab, block)
    the_field(win, CODE_FIELD).click()


def type_three(win, tab=None, block="it", texts=TYPED):
    enter_code(win, tab, block)
    for text in texts:
        replace(text)


def click_the_canvas(tab):
    """Click where nothing is: the keyboard goes to the canvas."""
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, pos=tab.view.viewport().rect().bottomLeft())
    settle()


@UN1
@pytest.mark.parametrize("where", ["another field", "the canvas", "another block", "another tab", "another window"])
def test_typing_is_taken_back_after_going_elsewhere(win, tmp_path, where):
    """Type three changes in a block's code, go to another field, the canvas, another block, another flow's tab or
    another window, and come back: Undo three times and Redo three times go through what was typed."""
    second = win.open_flow(flow_file(tmp_path / "second.yaml", {"b": OTHER}))
    tab = code_flow(win, tmp_path / "first.yaml", b=OTHER)
    type_three(win)
    if where == "another field":
        leave_for_another(win.properties, but=CODE_FIELD)
    elif where == "the canvas":
        click_the_canvas(tab)
    elif where == "another block":
        select_only(tab, "b")
    elif where == "another tab":
        win.tabs.setCurrentWidget(second)
        settle()
        win.tabs.setCurrentWidget(tab)
    else:
        assert windows_opened(win, lambda: menu(win, "Settings…").trigger(),
                              lambda window: list(fields_in(window).values())[-1].click())
        win.activateWindow()
    settle()
    enter_code(win, tab)
    undone, redone = steps(undo, 3), steps(redo, 3)
    assert (undone, redone) == (["a2", "a1", "start"], TYPED)


@UN1
@pytest.mark.parametrize("two_flows", [False, True], ids=["two blocks", "the same block name in two flows"])
def test_each_blocks_field_has_its_own_steps(win, tmp_path, two_flows):
    """Type in the code of a block, then in the code of another (of the same flow, or the block of the same name in
    another flow), and go from one to the other: each takes back and brings again only its own typing."""
    first = code_flow(win, tmp_path / "first.yaml", b=OTHER)
    second = code_flow(win, tmp_path / "second.yaml") if two_flows else first
    name = "it" if two_flows else "b"
    was = code_of(second, name)

    def go(tab, block):
        win.tabs.setCurrentWidget(tab)
        settle()
        enter_code(win, tab, block)

    win.tabs.setCurrentWidget(first)
    type_three(win, first)
    win.tabs.setCurrentWidget(second)
    type_three(win, second, name, ["b1", "b2", "b3"])
    go(first, "it")
    seen = [steps(undo, 2)]
    go(second, name)
    seen.append(steps(undo, 4))
    go(first, "it")
    seen.append(steps(redo, 2))
    go(second, name)
    seen.append(steps(redo, 1))
    assert seen == [["a2", "a1"], ["b2", "b1", was, was], ["a2", "a3"], ["b1"]]


@UN1
@pytest.mark.parametrize("kept", [True, False], ids=["saved", "not saved"])
def test_a_flow_closed_and_opened_again_gives_back_what_was_typed(win, tmp_path, monkeypatch, kept):
    """Type three changes, save the flow or not, close it (its question answered: Discard) and open it again: Undo in
    the field brings back what it held before. Not saved, the first Undo brings back the last text typed."""
    from PySide6.QtWidgets import QMessageBox

    tab = code_flow(win, tmp_path / "flow.yaml")
    type_three(win)
    click_the_canvas(tab)
    if kept:
        assert win.save(tab)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Discard))
    win.close_tab(tab)
    assert win.tabs_list() == []
    tab = win.open_flow(tmp_path / "flow.yaml")
    enter_code(win, tab)
    assert shown() == ("a3" if kept else "start")
    want = ["a2", "a1", "start"] if kept else ["a3", "a2", "a1", "start"]
    undone = steps(undo, len(want))
    redone = steps(redo, len(want))
    assert (undone, redone) == (want, [*want[-2::-1], "a3" if kept else "start"])


@UN1
@needs_git
@pytest.mark.parametrize("button", [QDialogButtonBox.Ok, QDialogButtonBox.Cancel], ids=["OK", "Cancel"])
@pytest.mark.parametrize("title, label", [("Settings…", "Email notifications to"), (SAVE_AND_COMMIT, "Message")])
def test_a_window_closed_and_opened_again_gives_back_what_was_typed(win, tmp_path, title, label, button):
    """Type three changes in a field of a window, close it with OK (Save, Commit) or Cancel, open it again: Undo in the
    field goes back through what was typed. (Where the window opens with another text than the last one typed, the first
    Undo brings that one back.)"""
    ready_for_windows(win, tmp_path)
    seen = []

    def in_it(window):
        name = next(n for n in fields_in(window) if n.startswith(label))
        fields_in(window)[name].click()
        if not seen:
            for text in TYPED:
                replace(text)
            seen.append(shown())
            box = window.findChild(QDialogButtonBox)
            agree = [b for b in box.buttons() if box.buttonRole(b) == QDialogButtonBox.AcceptRole]
            (agree[0] if button == QDialogButtonBox.Ok else box.button(QDialogButtonBox.Cancel)).click()
        else:
            now = shown()
            seen.append(steps(undo, 2 if now == "a3" else 3))

    for _ in range(2):
        windows_opened(win, lambda: menu(win, title).trigger(), in_it)
        win.message_boxes.clear()
    assert seen in (["a3", ["a2", "a1"]], ["a3", ["a3", "a2", "a1"]])


ANOTHER_TASKLOOM = """
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
app = QApplication([])
from taskloom.config import Home
from taskloom.editor.window import MainWindow
from test_field_undo import enter_code, redo, settle, shown, steps, type_three, undo
MainWindow.start_scheduler = lambda self, by_you=False: None
win = MainWindow(Home(Path(sys.argv[1])))
win.show()
settle()
tab = win.open_flow(Path(sys.argv[2]))
if sys.argv[3] == "type":
    type_three(win, tab)
    assert win.save(tab)
else:
    enter_code(win, tab)
    print([shown(), *steps(undo, 2), *steps(redo, 1)], tab.doc.dirty)
sys.stdout.flush()
import os
os._exit(0)
"""


@UN1
def test_a_field_begins_afresh_in_a_taskloom_opened_again(tmp_path, credential_store):
    """Type three changes, save, close Taskloom; open Taskloom and the flow again: Undo in the field does nothing."""
    path = flow_file(tmp_path / "flow.yaml", {"it": CODE_BLOCK})

    def another_taskloom(what: str) -> str:
        done = subprocess.run([sys.executable, "-c", ANOTHER_TASKLOOM, str(tmp_path / "home"), str(path), what],
                              capture_output=True, text=True, timeout=120, cwd=Path(__file__).parent)
        assert done.returncode == 0, done.stderr[-2000:]
        return done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""

    another_taskloom("type")
    assert saved(path)["blocks"]["it"]["config"]["code"] == "a3"
    assert another_taskloom("look") == "['a3', 'a3', 'a3', 'a3'] False"


# --- one field: the block goes, comes back, is copied, renamed or new ------------------------------------------------

@UN1
def test_a_block_brought_back_keeps_its_steps(win, tmp_path):
    """Type three changes in a block's code, delete the block, Undo on the canvas: the block is back, and Undo in its
    field goes back through what was typed."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    type_three(win)
    click_the_canvas(tab)
    select_only(tab, "it")
    menu(win, "Delete").trigger()
    settle()
    assert list(tab.doc.blocks) == ["b"]
    undo()
    assert set(tab.doc.blocks) == {"it", "b"}
    enter_code(win, tab)
    undone, redone = steps(undo, 3), steps(redo, 3)
    assert (undone, redone) == (["a2", "a1", "start"], TYPED)


@UN1
@pytest.mark.parametrize("how", ["pasted", "new", "new, with a deleted block's name"])
def test_a_pasted_or_new_block_has_no_steps(win, tmp_path, how):
    """Type three changes in a block's code; paste a copy of the block, or add a new one from the blocks tree (also
    after the first was deleted, so that the new one has its name): Undo in the new block's field does nothing, and the
    flow does not change."""
    from test_editor import add_from_palette

    tab = code_flow(win, tmp_path / "flow.yaml")
    if how != "pasted":  # (a block as the tree makes it: a new one can take its name)
        menu(win, "Delete").trigger()
        add_from_palette(win, "Python Code")
    (first,) = tab.doc.blocks
    type_three(win, tab, first)
    click_the_canvas(tab)
    select_only(tab, first)
    if how == "pasted":
        menu(win, "Copy").trigger()
        menu(win, "Paste").trigger()
    else:
        if "deleted" in how:
            menu(win, "Delete").trigger()
        add_from_palette(win, "Python Code")
    settle()
    new = list(tab.doc.blocks)[-1]
    assert (new == first) == ("deleted" in how)
    enter_code(win, tab, new)
    now, held = shown(), copy.deepcopy(tab.doc.data)
    seen = [*steps(undo, 3), *steps(redo, 1)]
    leave_for_another(win.properties, but=CODE_FIELD)
    after = copy.deepcopy(tab.doc.data)
    assert (set(seen), after) == ({now}, held)


@UN1
def test_a_renamed_block_keeps_its_steps(win, tmp_path):
    """Type three changes in a block's code, give the block another name in Properties: Undo in the code goes back
    through what was typed, in the block under its new name."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    type_three(win)
    go_into(lambda: [win.properties], next(iter(fields_in(win.properties))))  # (its name: Properties' first box)
    replace("renamed")
    key(Qt.Key_Return)
    assert list(tab.doc.blocks) == ["renamed", "b"] and code_of(tab, "renamed") == "a3"
    enter_code(win, tab, "renamed")
    undone = steps(undo, 2)
    leave_for_another(win.properties, but=CODE_FIELD)
    held = codes_in(tab)
    enter_code(win)
    undone += steps(undo, 1)
    assert (undone, held) == (["a2", "a1", "start"], ["a1", "other"])


# --- the same value changed elsewhere --------------------------------------------------------------------------------

@UN1
def test_a_change_made_by_an_undo_on_the_canvas_is_one_more_step(win, tmp_path):
    """Type three changes in a block's code, click the canvas and press Undo there (all of the typing goes back, as one
    step of the flow). Back in the field, the first Undo takes that change back, the next ones the typing. Another
    block's code, changed before, stays as it is."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    type_three(win, tab, "b", ["b1"])
    type_three(win, tab, "it")
    click_the_canvas(tab)
    undo()
    assert codes_in(tab) == ["start", "b1"]
    enter_code(win, tab)
    undone = steps(undo, 4)
    redone = steps(redo, 1)
    leave_for_another(win.properties, but=CODE_FIELD)
    held = codes_in(tab)
    assert (undone, redone, held) == (["a3", "a2", "a1", "start"], ["a1"], ["a1", "b1"])


@UN1
def test_a_value_typed_on_the_canvas_is_one_more_step(win, qtbot, tmp_path):
    """Type 1 then 2 for an input in Properties, then 9 in the box beside its hole on the canvas, then rename another
    block. Back in Properties, Undo brings 2, then 1; the flow holds it, and the other block keeps its new name."""
    from test_typed_values_editor import box_for, fill_in
    from test_typed_values_editor import key as key_in_box

    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "it": {"type": "logic.python", "position": [0, 0], "config": {"inputs": ["n"], "code": "output = n"}},
        "b": OTHER}))
    win.resize(1400, 940)
    select_only(tab, "it")
    the_field(win, "n").click()
    replace("1")
    replace("2")
    click_the_canvas(tab)
    box = box_for(qtbot, win, tab, "it", "n")
    fill_in(box, "text", "9")
    key_in_box(win, box, Qt.Key_Return)
    tab.doc.rename_block("b", "c")
    settle()
    assert tab.doc.data["blocks"]["it"]["inputs"]["n"]["value"] == "9"
    select_only(tab, "it")
    the_field(win, "n").click()
    undone = steps(undo, 2)
    leave_for_another(win.properties, but="n")
    held = tab.doc.data["blocks"]["it"]["inputs"]["n"]["value"]
    assert (undone, held, list(tab.doc.blocks)) == (["2", "1"], "1", ["it", "c"])


@UN1
def test_undo_on_the_canvas_takes_back_a_whole_visit_to_a_field(win, tmp_path):
    """As before this promise: type three changes in a block's code, then two in another block's, and click the canvas:
    each Undo there takes back all that was typed in one visit, last first, and each Redo brings it again."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    type_three(win, tab, "it")
    type_three(win, tab, "b", ["b1", "b2"])
    click_the_canvas(tab)
    seen = []
    for press in (undo, undo, redo, redo):
        press()
        seen.append(codes_in(tab))
    assert seen == [["a3", "other"], ["start", "other"], ["a3", "other"], ["a3", "b2"]]


# --- nothing left, a value refused, every key, small steps, the file -------------------------------------------------

@UN1
def test_undo_with_nothing_left_changes_nothing(win, tmp_path):
    """Delete a block, go into a field of another where nothing was typed, press Undo and Redo: nothing happens (the
    deleted block does not come back unseen). The same once all of the field's own typing is taken back."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    select_only(tab, "b")
    menu(win, "Delete").trigger()
    enter_code(win, tab)
    held = copy.deepcopy(tab.doc.data)
    seen = [*steps(undo, 3), *steps(redo, 2)]
    assert (set(seen), tab.doc.data) == ({"start"}, held)
    type_three(win)
    leave_for_another(win.properties, but=CODE_FIELD)
    enter_code(win)
    seen = steps(undo, 6)
    leave_for_another(win.properties, but=CODE_FIELD)
    after = copy.deepcopy(tab.doc.data)
    assert (seen, after) == (["a2", "a1", "start", "start", "start", "start"], held)


@UN1
def test_a_refused_value_is_taken_back(win, tmp_path):
    """Type 11 and go on, come back and type abc in a field for a number: Properties says it is not one. Back in the
    field, Undo brings back 11, then the empty box, and the flow holds what the field shows."""
    spec = {"type": "data.read_file", "position": [0, 0], "config": {"path": "x.csv"},
            "retry": {"policy": "fixed", "delay": "10s"}}
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"it": spec}))
    select_only(tab, "it")
    label = next(n for n in fields_in(win.properties) if "attempts" in n.lower())
    seen = []
    for text in ("11", "abc"):
        the_field(win, label).click()
        seen.append(shown())
        replace(text)
        leave_for_another(win.properties, but=label)
    refused = error_shown(win)
    the_field(win, label).click()
    seen += steps(undo, 1)
    leave_for_another(win.properties, but=label)
    held = tab.doc.data["blocks"]["it"]["retry"]["max_attempts"]
    the_field(win, label).click()
    seen += steps(undo, 1)
    assert refused and (seen, held) == (["", "11", "11", ""], 11)


@UN1
@pytest.mark.parametrize("how", REDO_KEYS)
def test_each_redo_key_redoes_in_fields_and_on_the_canvas(win, tmp_path, how):
    """The system's own Redo key, Ctrl+Y and Ctrl+Shift+Z each redo on every system: typing in a field (left and come
    back to), and a deleted block on the canvas."""
    tab = code_flow(win, tmp_path / "flow.yaml", b=OTHER)
    select_only(tab, "b")
    menu(win, "Delete").trigger()
    click_the_canvas(tab)
    undo()
    on_canvas = [set(tab.doc.blocks)]
    redo(how)
    on_canvas.append(set(tab.doc.blocks))
    assert on_canvas == [{"it", "b"}, {"it"}]
    type_three(win, tab)
    leave_for_another(win.properties, but=CODE_FIELD)
    enter_code(win)
    seen = [steps(undo, 3), steps(lambda: redo(how), 3)]
    assert seen == [["a2", "a1", "start"], TYPED]


@UN1
@pytest.mark.parametrize("label", [CODE_FIELD, "its name"])
def test_the_steps_after_coming_back_are_those_you_had(win, tmp_path, label):
    """Type letter by letter, moving the cursor in between (and, in the code, over two lines): the texts Undo goes back
    through after going to another field and coming back are the ones it goes back through if you stay."""
    def type_letters():
        for letter in "xyz":
            QTest.keyClicks(here(), letter)
            key(Qt.Key_Left)
        if label == CODE_FIELD:
            key(Qt.Key_Return)
            QTest.keyClicks(here(), "more")
            key(Qt.Key_Backspace)

    def back_to_the_start() -> list[str]:
        seen = [shown()]
        while len(seen) < 20:
            undo()
            if shown() == seen[-1]:
                break
            seen.append(shown())
        return seen

    seen = {}
    for stay in (True, False):
        tab = code_flow(win, tmp_path / f"flow{stay}.yaml")
        name = label if label == CODE_FIELD else next(iter(fields_in(win.properties)))
        the_field(win, name).click()
        key(Qt.Key_End)
        type_letters()
        if not stay:
            leave_for_another(win.properties, but=name)
            the_field(win, name).click()
        seen[stay] = back_to_the_start()
        clean(win)
        assert tab is win.current
    assert len(seen[True]) >= 4 and seen[False] == seen[True]


@UN1
def test_a_save_writes_what_undo_in_a_field_left(win, tmp_path):
    """Type three changes, go to another field, come back, Undo once and press Save with the keyboard still in the
    field: the file and the flow hold the text shown. The same after Redo."""
    tab = code_flow(win, tmp_path / "flow.yaml")
    type_three(win)
    leave_for_another(win.properties, but=CODE_FIELD)
    enter_code(win)
    seen = []
    for press in (undo, redo):
        press()
        seen.append(shown())
        key(Qt.Key_S, CTRL)
        seen += [saved(tab.doc.path)["blocks"]["it"]["config"]["code"], code_of(tab)]
        enter_code(win)
    assert seen == ["a2"] * 3 + ["a3"] * 3


# --- passwords -------------------------------------------------------------------------------------------------------

def kept_in_memory(secret: str) -> list[str]:
    """Where a text holding `secret` is in this Python's memory (this test's own text is not counted)."""
    gc.collect()
    return [type(o).__name__ for o in gc.get_objects() for held in gc.get_referents(o)
            if type(held) is str and held is not secret and secret in held]


def password_field(window) -> Field:
    return next(f for name, f in fields_in(window).items()
                if f.secret or f.widget.objectName() == "value" and f.widget.text())


WITH_A_PASSWORD = {**{name: WINDOWS[name] for name in ("ConnectionsDialog", "CredentialsDialog", "NewKeyBox")},
                   "AskDialog": made(lambda win: dialog_named("dialogs", "AskDialog")(
                       "ask", "Which password?", "password", [], None, win))}


def in_a_password(win, name: str, do):
    """Open the window `name` and click into a password's field in it, then do(window); it is closed after that."""
    def in_it(window):
        if name == "ConnectionsDialog":
            window.names.setCurrentRow(sorted(CONNECTIONS).index("db"))
            settle()
        password_field(window).click()
        do(window)

    WITH_A_PASSWORD[name](win, in_it)
    win.message_boxes.clear()
    let_go()


@UN2
@pytest.mark.parametrize("name", WITH_A_PASSWORD)
def test_a_passwords_typing_is_forgotten_once_its_field_is_left(win, tmp_path, name):
    """Type three passwords in a password's field, one over the other, go to another field and come back: Undo and Redo
    do nothing. The first two are nowhere in Taskloom's memory, and once the window is closed nor is the last."""
    ready_for_windows(win, tmp_path)
    secrets = ["-".join((which, "pass", "word")) for which in ("first", "second", "third")]
    found = {}

    def in_it(window):
        for text in secrets:
            replace(text)
        assert len(shown()) == len(secrets[-1])
        leave_for_another(window, but="")
        next(w for w in window.findChildren(QPushButton) if w.isVisible()).setFocus(Qt.TabFocusReason)
        settle()
        found["left"] = [kept_in_memory(secret) for secret in secrets[:2]]
        password_field(window).click()
        now = shown()
        found["came back"] = [t for t in [*steps(undo, 2), *steps(redo, 2)] if t != now]

    in_a_password(win, name, in_it)
    found["closed"] = [kept_in_memory(secret) for secret in secrets]
    assert found == {"left": [[], []], "came back": [], "closed": [[], [], []]}
