"""Undo in every text field of the window and its dialogs (docs/promises/field-undo.yaml), for as long as Taskloom runs.
Whatever field the keyboard goes into passes here (QApplication.focusChanged), so a field added later has it too, with
nothing to write for it. What is typed is kept as steps, in memory only; a password's never is.

A field is known by where it is: the boxes it is in, each by its title or the label before it, up to its window. That is
all of it where a box always shows the same thing. One that shows now this, now that (Properties: the chosen block) says
which in its attribute `typing_of`: a value, or a method that gives it (what is new or called anew there: `renamed`); a
flow in it is the same flow once its file is opened again. A table of a flow's list has `typing_rows`, which gives its
rows' numbers (document.numbers). A window's own rows are known by their names, those of a table by its cells' texts
(`added` and `removed` tell what its buttons do); a box that is one of several rows has a method `typing_row`: what
gives the rows' names, which of them it is, and which box of the row. A text that is no password box and still a secret
says so with `typing_secret = True`. A box whose text does not say all that is set (it shows a number where none is, or
"mixed") has `held()`, which gives what is set, and `hold(it)`, which sets that again: its steps keep it.

Of Qt's objects only the field you are in is held, with its row, until you leave it (PySide tells when one of them ends:
there), and never a window: whoever asked something in a window lets go of it once it is answered, and with the last who
holds it, it is deleted. Were that the undo here, it would be when the keyboard goes to the next window, in the middle
of Qt's going through its windows, and Qt would crash."""

from __future__ import annotations

import itertools
import sys
from weakref import WeakKeyDictionary, ref

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTextBoundaryFinder, QTimer
from PySide6.QtGui import QKeySequence, QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QDockWidget,
                               QDoubleSpinBox, QGraphicsItem, QGraphicsTextItem, QGraphicsView, QInputDialog, QLabel,
                               QLineEdit, QMenu, QPlainTextEdit, QSpinBox, QTableWidget, QTextEdit)
from shiboken6 import isValid

from .document import FlowDocument

STEPS = 1000  # kept for a field; the oldest go first
ROOM = 32 * 1024 * 1024  # bytes for all the fields' together; the field left longest ago goes first
LARGE = 100_000  # characters changed at once, after which the room is looked at before the field is left


def redo_keys() -> list[QKeySequence]:
    """The system's own, then Ctrl+Y and Ctrl+Shift+Z: each redoes on every system (Qt's Ctrl is Cmd on a Mac)."""
    keys = [*QKeySequence.keyBindings(QKeySequence.Redo), QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")]
    return list(dict.fromkeys(keys))


# --- the steps of a field --------------------------------------------------------------------------------------------

def _alike(most: int, same) -> int:
    """The largest n up to `most` with same(n), which holds for every smaller one."""
    least = 0
    while least < most:
        n = (least + most + 1) // 2
        least, most = (n, most) if same(n) else (least, n - 1)
    return least


def _difference(old: str, new: str, cursor: int | None = None) -> tuple[int, str, str]:
    """(where, what went, what came) between two texts, as Python counts. `cursor`, its place in the new one as Qt
    counts (an emoji is 2; None: at the end), tells which of two equal letters."""
    rest = "" if cursor is None else new.encode("utf-16-le", "surrogatepass")[2 * cursor:].decode(
        "utf-16-le", "surrogatepass")
    after = _alike(min(len(old), len(rest)), lambda n: old[len(old) - n:] == new[len(new) - n:])
    before = _alike(min(len(old), len(new)) - after, lambda n: old[:n] == new[:n])
    return before, old[before:len(old) - after], new[before:len(new) - after]


def _units(text: str) -> int:
    """Its length as Qt counts (an emoji is 2)."""
    return len(text) if text.isascii() else len(text.encode("utf-16-le", "surrogatepass")) // 2


def _one_letter(text: str) -> bool:
    """Is it one as you see it, also with its accent apart, or an emoji of several parts?"""
    return QTextBoundaryFinder(QTextBoundaryFinder.Grapheme, text).toNextBoundary() == _units(text)


class Steps:
    """What a field holds, and its changes: (where, what went, what came). Letters typed one after another are one
    change, and so are letters deleted so; a new line and a letter elsewhere begin another. What was not typed (a paste,
    what a button or a list wrote) is always one alone."""

    def __init__(self, text: str):
        self.text, self.changes = text, []
        self.at = 0  # how many of the changes are in the text: Redo has the rest
        self.held = [None]  # before the first change and after each: the box's held() (None: the text says it all)
        self.going_on = False  # the last change was typed, and what is typed next may go on with it
        self.over = False  # it began by typing over selected text

    def add(self, where: int, went: str, came: str, typed: bool = False, over: bool = False):
        """The next change, if it is one (`typed`: with a key; `over`: over selected text)."""
        if not went and not came:
            return
        del self.changes[self.at:], self.held[self.at + 1:]
        self.text = self.text[:where] + came + self.text[where + len(went):]
        goes_on = self.changes and self.going_on and typed and not over
        place, gone, new = self.changes[-1] if goes_on else (None, "", "")
        if place is None:
            letter = deleted = False
        else:
            letter = (not went and _one_letter(came) and came != "\n" and where == place + len(new)
                      and (new or self.over))
            deleted = not came and not new and not self.over and place in (where, where + len(went))
        if letter:
            where, went, came = place, gone, new + came
        elif deleted:  # (by Delete, or by Backspace)
            went = gone + went if place == where else went + gone
        else:
            self.over = over
        if letter or deleted:
            self.changes.pop()
            self.held.pop()
        self.changes.append((where, went, came))
        self.held.append(None)
        del self.changes[:-STEPS], self.held[:-STEPS - 1]
        self.at, self.going_on = len(self.changes), typed

    def ends(self, text: str):
        """The change being typed ends in `text`: Qt completed the word."""
        self.move(-1)
        del self.changes[self.at:]
        self.add(*_difference(self.text, text), typed=True, over=True)

    def move(self, by: int) -> tuple[int, str, str] | None:
        """A step back (-1) or forward (1): the change that makes it (None: no step is left)."""
        nth = self.at + min(by, 0)
        if not 0 <= nth < len(self.changes):
            return None
        where, went, came = self.changes[nth]
        if by < 0:
            went, came = came, went
        self.at += by
        self.text = self.text[:where] + came + self.text[where + len(went):]
        self.going_on = False
        return where, went, came

    def size(self) -> int:
        return (sys.getsizeof(self.text) + sum(sys.getsizeof(repr(held)) for held in self.held if held is not None)
                + sum(200 + sys.getsizeof(went) + sys.getsizeof(came) for _, went, came in self.changes))


def _typed(event) -> str:
    """What the key pressed types, or the input method (an accent, another script): "" for a key that types nothing, as
    an arrow, or that pastes (on a Mac, Cmd+V has the text v too). One that deletes counts as typed."""
    if event.type() == QEvent.InputMethod:
        return event.commitString()
    if event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
        return "\b"
    held = event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
    return "" if held in (Qt.ControlModifier, Qt.MetaModifier) else event.text()  # (Ctrl+Alt is AltGr)


# --- the field the keyboard is in ------------------------------------------------------------------------------------

class _Field:
    """`edit` has the text; `box` (the same, or what it is in) has the keyboard; keys and clicks go to the `watched`."""

    def there(self) -> bool:
        """Whether it still is. One that Qt is deleting is, until then, what it was built upon: a line of text is only
        a widget by the time Qt tells that it lost the keyboard."""
        return all(isValid(it) and it.inherits(type(it).__name__) for it in (self.edit, self.box))


class _Line(_Field):
    """A line of text, or the one in a box for a number, a date or a list that takes typing too."""

    def __init__(self, edit: QLineEdit, box):
        self.edit, self.box, self.watched = edit, box, {edit, box}
        # What Undo put and its program is not told yet: what the box holds then, and what held() gave (None: nothing).
        self.untold = self.back = None

    def listen(self, on: bool, told):
        (self.edit.textChanged.connect if on else self.edit.textChanged.disconnect)(told)

    def text(self) -> str:
        return self.edit.text()

    def by_hand(self) -> bool:
        """Whether its text now was typed (or put by Undo), not set by the program."""
        return self.edit.isModified()

    def selected(self) -> bool:
        return self.edit.hasSelectedText()

    def completes(self) -> bool:
        return self.edit.completer() is not None

    def held(self):
        return self.box.held() if hasattr(self.box, "held") else None

    def _now(self):
        """What the box holds: its number, else its text."""
        if not isinstance(self.box, QSpinBox | QDoubleSpinBox):
            return self.edit.text()
        self.box.interpretText()
        return self.box.value()

    def tell(self):
        """On Enter and on leaving, as Qt tells a number typed."""
        untold, self.untold = self.untold, None
        if untold is None or not self.there() or self._now() != untold:  # (typed since: Qt tells it)
            return
        if self.back is None:
            self.box.valueChanged.emit(untold)
            return
        box = self.box
        box.blockSignals(True)  # (Qt, whose turn it is next, would tell the text)
        if repr(box.held()) != repr(self.back):  # (5 is not 5.0 in the flow's file)
            box.hold(self.back)
        QTimer.singleShot(0, box, lambda: box.blockSignals(not box.isVisible()))  # (else built again: no more told)

    def difference(self, old: str) -> tuple[int, str, str]:
        return _difference(old, self.edit.text(), self.edit.cursorPosition())

    def put(self, text: str, where: int, went: str, came: str, held=None):
        """As if typed: the box takes it, and its program is told when it would be of a text typed. (`held`: what is
        set again then.)"""
        number, self.untold, self.back = isinstance(self.box, QSpinBox | QDoubleSpinBox), None, held
        if number and (held is not None or text and text == self.box.specialValueText()):
            self._show(text)
        else:
            self.edit.setProperty("undone", True)  # (panels._refuses_empty)
            self.edit.selectAll()
            self.edit.insert(text)
            self.edit.setCursorPosition(_units(text[:where + len(came)]))
            if held is None:
                return
        self.untold = self._now()

    def _show(self, text: str):
        """In a number's box, telling nothing: its number, or a word it says in place of one ("unlimited", "mixed"),
        which Qt, were it typed, would take for no number."""
        box = self.box
        box.blockSignals(True)
        box.setValue(box.valueFromText(text))
        if self.edit.text() != text:
            box.setMinimum(box.minimum() - (not box.specialValueText()))
            box.setSpecialValueText(text)
            box.setValue(box.minimum())
        box.blockSignals(False)


class _Page(_Field):
    """A text of many lines: a box, or a text written on the canvas."""

    def __init__(self, edit, box):
        self.edit, self.box, self.watched, self.document = edit, box, {box, box.viewport()}, edit.document()

    def listen(self, on: bool, told):
        (self.document.contentsChange.connect if on else self.document.contentsChange.disconnect)(told)

    def text(self) -> str:
        return self.edit.toPlainText()

    def selected(self) -> bool:
        return self.edit.textCursor().hasSelection()

    def tell(self):
        pass

    def held(self):
        return None

    def difference(self, old: str, where: int, went: int, came: int) -> tuple[int, str, str]:
        """Looks only at what Qt says changed: with a long text, reading all of it for each letter would be felt."""
        length = self.document.characterCount() - 1
        # (Not so for a letter that Qt counts as two, nor for a whole new text, of which it says one letter too many.)
        if len(old) - went + came == length and where + came <= length:
            cursor = QTextCursor(self.document)
            cursor.setPosition(where)
            cursor.setPosition(where + came, QTextCursor.KeepAnchor)
            new = cursor.selectedText()
            for mark, plain in (("\u2029", "\n"), ("\u2028", "\n"), ("\xa0", " ")):  # (as toPlainText has them)
                new = new.replace(mark, plain)
            if len(new) == came:
                inside, gone, new = _difference(old[where:where + went], new)
                return where + inside, gone, new
        return _difference(old, self.edit.toPlainText(), self.edit.textCursor().position())

    def put(self, text: str, where: int, went: str, came: str, _held=None):
        cursor, start = self.edit.textCursor(), _units(text[:where])
        cursor.setPosition(start)
        cursor.setPosition(start + _units(went), QTextCursor.KeepAnchor)
        cursor.insertText(came)
        self.edit.setTextCursor(cursor)


def _takes_typing(widget) -> _Line | _Page | None:
    """`widget`, which has the keyboard, as a field; None if it is none."""
    if isinstance(widget, QGraphicsView):
        item = widget.scene() and widget.scene().focusItem()
        writing = isinstance(item, QGraphicsTextItem) and item.textInteractionFlags() & Qt.TextEditable
        return _Page(item, widget) if writing else None
    inner = widget.lineEdit() if isinstance(widget, QAbstractSpinBox | QComboBox) else widget
    if not isinstance(inner, QLineEdit | QPlainTextEdit | QTextEdit) or inner.isReadOnly():
        return None
    return (_Line if isinstance(inner, QLineEdit) else _Page)(inner, widget)


# --- which field it is -----------------------------------------------------------------------------------------------

def _in_order(layout, widgets: list, at: tuple = ()) -> dict:
    """Those of `widgets` that are in a layout or in the layouts in it, each with its place there. (Never by
    layout.itemAt: PySide is not told when Qt deletes such an item, and crashes once a new object has its address.)"""
    places = {w: (*at, i) for w in widgets if (i := layout.indexOf(w)) >= 0}
    for inner in layout.children():
        places |= _in_order(inner, widgets, (*at, layout.indexOf(inner)))
    return places


def _called(widget, before) -> tuple[str, str]:
    """What tells a widget from those beside it, or in its place later (a totals row's list, once a column is hidden):
    its title, else the label before it, else the name a screen reader says."""
    for text in ("title", None, "accessibleName"):
        said = (before.text() if isinstance(before, QLabel) else "") if text is None else getattr(widget, text, str)()
        if said:
            return type(widget).__name__, said
    return type(widget).__name__, ""


def _name(widget) -> tuple:
    """`widget` among those of its box: how it is called, and which of those called the same it is."""
    box = widget.parentWidget()
    beside = [child for child in box.children() if child.isWidgetType()]
    places = _in_order(box.layout(), beside) if box.layout() is not None else {}
    if widget in places:
        beside = sorted(places, key=places.get)
    names = [_called(w, before) for before, w in zip([None, *beside], beside)]
    at = beside.index(widget)
    return *names[at], names[:at].count(names[at])


def renamed(box, old: str | None, new: str):
    """In `box`, a window with a list, the one called `old` is called `new` from now on (`old` None: a new one, maybe
    with a name that one deleted or renamed had: its fields have no steps), once the window is saved: `saved(box)`."""
    _undo_of(box).renamed(box, old, new)


def added(table):
    """The last row of the window's `table` is a new one: its fields have no steps."""
    names = _apart(_row_names(table))
    _undo_of(table).rows_are(table, [*names[:-1], None], names)


def removed(table):
    """The row you are in, of the window's `table`, is about to go: the others take their steps along."""
    names, row = _row_names(table), table.currentRow()
    _undo_of(table).rows_are(table, [name for i, name in enumerate(_apart(names)) if i != row],
                             _apart([name for i, name in enumerate(names) if i != row]))


def saved(box):
    """The names in `box`'s list, as `renamed` told them, and in its tables stay once it is closed."""
    _undo_of(box).saved(box)


def _undo_of(box) -> FieldUndo:
    """That of the editor window `box` belongs to."""
    while not hasattr(box, "field_undo"):
        box = box.parentWidget()
    return box.field_undo


class FieldUndo(QObject):
    """The editor window's: Undo and Redo in its text fields and its dialogs'."""

    def __init__(self, window):
        super().__init__(window)
        self.window, self.redo_keys = window, redo_keys()
        self.kept: dict[tuple, Steps] = {}  # by field; the one left last at the end
        self.field = self.key = self.steps = self._row = None  # where the keyboard is (steps None: a secret's)
        self.scene = lambda: None  # the canvas's, held by no one here (weakref)
        self.shown = ""  # the text the field showed when last looked at
        self._set = False  # the program changed it since (_changed)
        self._typed = False  # the key being pressed types (or deletes)
        self._over = False  # and goes over selected text
        self._moving = False  # Undo or Redo is putting its text in the field
        self._numbers = itertools.count()
        self._flows = WeakKeyDictionary()  # each flow's number
        self._files: dict = {}  # and by its file, once it was closed
        self._first: dict[str, dict] = {}  # by window: the first name of what was renamed there, a new one's number
        QApplication.instance().focusChanged.connect(self._moved)
        window.tabs.currentChanged.connect(self._look_whose, Qt.QueuedConnection)  # (the panels show another flow)

    def closed(self, doc: FlowDocument):
        """The flow's tab closes: its steps are those of its file, for when it is opened again."""
        if doc.path is not None and doc in self._flows:
            self._files[doc.path] = self._flows[doc]

    def renamed(self, box, old: str | None, new: str):
        names = self._names(box)
        box.typing_names = {**names, new: next(self._numbers) if old is None else names.get(old, old)}

    def rows_are(self, table, was: list, now: list):
        """The rows of a window's table that were called `was` (None: a new one) are called `now`."""
        self._follow(table.window(), tuple(self._place(self._boxes(table.viewport()))[0]), was, now)

    def _follow(self, window, place: tuple, was: list, now: list):
        """A name that a row had is another row's from now on."""
        names = self._names(window)
        window.typing_names = {**names, **{(place, *name): next(self._numbers) for name in was if name}, **{
            (place, *name): next(self._numbers) if old is None else names.get((place, *old), (place, *old))
            for old, name in zip(was, now)}}

    def saved(self, box):
        self._first[type(box).__name__] = self._names(box)

    def _names(self, box) -> dict:
        """What the names in the box's list stand for: its own until it is saved, as it may be cancelled."""
        return getattr(box, "typing_names", self._first.get(type(box).__name__, {}))

    # --- going from field to field ---------------------------------------------------------------

    def _moved(self):  # (without the field that lost it, which Qt may be deleting)
        self._leave()
        if (scene := self.scene()) is not None and isValid(scene):
            scene.focusItemChanged.disconnect(self._writes)
        self.scene, now = lambda: None, QApplication.focusWidget()
        if now is None:
            return
        self._enter(now)
        if isinstance(now, QGraphicsView) and now.scene() is not None:
            self.scene = ref(now.scene())
            now.scene().focusItemChanged.connect(self._writes)

    def _writes(self):
        """On the canvas, writing in a text began or ended."""
        self._leave()
        view = QApplication.focusWidget()
        if isinstance(view, QGraphicsView):
            self._enter(view)

    def _boxes(self, widget) -> list:
        """`widget` and the boxes it is in, up to the window (none if that is another editor's)."""
        boxes = [widget]
        while boxes[-1] is not self.window:
            if (box := boxes[-1].parentWidget()) is None:
                return []
            boxes.append(box)
        return boxes

    def _enter(self, widget):
        field = _takes_typing(widget)
        if field is None or not self._boxes(widget):
            return
        self.field = field
        for w in field.watched:
            w.installEventFilter(self)
        self.key, self.steps, self._set = None, None, False
        edit = field.edit
        if isinstance(edit, QLineEdit) and edit.echoMode() != QLineEdit.Normal or getattr(edit, "typing_secret", False):
            return
        self.key, self.shown = self._where(), field.text()
        self.steps = self.kept.pop(self.key, None) or Steps(self.shown)
        self.kept[self.key] = self.steps
        self.steps.going_on = False
        if self.steps.text != self.shown:  # changed elsewhere: one more step
            self.steps.add(*_difference(self.steps.text, self.shown))
        self.steps.held[self.steps.at] = field.held()
        field.listen(True, self._changed)

    def _leave(self):
        self._look(leaving=True)
        (field, self.field), (row, self._row) = (self.field, None), (self._row, None)
        if field is None:
            return
        for w in field.watched:
            if isValid(w):
                w.removeEventFilter(self)
        if not field.there():
            return
        if self.steps is None:  # a secret: Qt keeps what was typed in it, until its text is set
            field.edit.setText(field.edit.text())
            return
        field.listen(False, self._changed)
        if not self.steps.changes:
            del self.kept[self.key]
        if row is not None:
            self._row_left(*row)
        self._make_room()

    # --- typing ----------------------------------------------------------------------------------

    def _changed(self, *where):
        """The field's text changed (`where`: of a long text, the place, and how much went and came)."""
        if self._moving or self.field is None:
            return
        if isinstance(self.field, _Page) or self.field.by_hand():  # (no program sets a long text you are in)
            self._add(*where)
        elif not self._set:  # by the program, maybe emptied first and filled again: one change, looked at once done
            self._set = True
            QTimer.singleShot(0, self, self._look)

    def _add(self, *where):
        field = self.field
        change = field.difference(self.steps.text, *(where if isinstance(field, _Page) else ()))
        self.steps.add(*change, typed=self._typed, over=self._over)
        self._set = self._typed = self._over = False
        if len(change[1]) + len(change[2]) > LARGE:
            self._make_room()
        if isinstance(field, _Line):
            self.shown = field.text()
            field.edit.setProperty("undone", False)

    def _look(self, leaving: bool = False):
        """What the program changed. (A number's and a date's box does not even tell: its arrows, the wheel, a day
        picked.)"""
        if self.field is None or self.steps is None or not self.field.there():
            return
        if self._set or isinstance(self.field, _Line) and self.field.text() != self.shown:
            if self._look_whose() or self._offered() and not leaving:
                return
            typed, now = self.steps.text, self.field.text()
            if (self._set and self.steps.going_on and self.field.completes()
                    and now.lower().startswith(typed.lower())):  # (else another was picked with an arrow key)
                self.steps.ends(now)
                self._set, self.shown = False, self.field.text()
            else:
                self._add()

    def _offered(self) -> bool:
        """Qt completes the word you type (a font's): the rest of it is there, selected, for the next letter to replace.
        It is no text of yours yet."""
        edit = self.field.edit
        return self._set and self.field.completes() and edit.text() == self.steps.text + edit.selectedText()

    def _look_whose(self, *_) -> bool:
        """The box the field is in may show another thing now, while the keyboard stayed: then it is another field."""
        field = self.field
        if field is None or self.steps is None or not field.there() or self._where() == self.key:
            return False
        self.shown, self._set = field.text(), False  # (what it shows is the other's already)
        self._leave()
        self._enter(field.box)
        return True

    def _move(self, by: int):
        """Undo (-1) or Redo (1) in the field; a step whose text the field does not show (it writes it another way, or
        refuses it) is passed over. With none left, nothing happens."""
        self._look()
        self._look_whose()
        field, steps = self.field, self.steps
        if field is None:
            return
        if steps is None:  # (Qt's own; asked first, as its Undo in a password empties the box even with none left)
            if by < 0 and field.edit.isUndoAvailable():
                field.edit.undo()
            elif by > 0:
                field.edit.redo()
            return
        while (change := steps.move(by)) is not None:
            before = self.shown
            self._moving = True
            try:
                field.put(steps.text, *change, steps.held[steps.at])
            finally:
                self._moving = False
            if self.field is not field:  # (its box was built again: the keyboard may be in the new one)
                return
            self.shown = field.text()
            if isinstance(field, _Page) or self.shown != before or change[1] == change[2]:  # (the same typed again)
                return

    def eventFilter(self, watched, event):
        kind = event.type()
        if self.field is None or watched not in self.field.watched:
            return False
        if kind == QEvent.FocusOut and event.reason() == Qt.PopupFocusReason:
            # Its own menu, list or calendar opens (a menu with no parent: of a text on the canvas): that is not leaving
            # it, and the box is not told so. A code's, a number's or a date's would save what was typed; its form is
            # built again then, and what opened is gone with the box.
            opened = QApplication.activePopupWidget()
            return opened is not None and opened.parentWidget() in (None, *self.field.watched)
        if kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
            redo = QKeySequence(event.keyCombination()) in self.redo_keys
            by = -1 if event.matches(QKeySequence.Undo) else 1 if redo else 0
            if by:
                if kind == QEvent.KeyPress:
                    self._move(by)
                event.accept()
                return True
        keys = (QEvent.KeyPress, QEvent.KeyRelease, QEvent.InputMethod)
        if kind in (*keys, QEvent.Wheel, QEvent.MouseButtonPress):
            self._look()  # (released: a box may have written what was typed anew, with its px; that is typed still)
        if kind in keys:
            text = "" if kind == QEvent.KeyRelease else _typed(event)
            self._typed = bool(text)
            self._over = text.isprintable() and self._typed and self.field.selected() and not self._offered()
        if kind == QEvent.FocusOut or kind == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.field.tell()
        elif kind == QEvent.ContextMenu:
            QTimer.singleShot(0, self, self._menu)  # (once it is open)
        return False

    def _menu(self):
        """The field's right-click menu: its Undo and Redo are these too, not Qt's own."""
        menu = QApplication.activePopupWidget()
        if self.steps is None or self.field is None or not isinstance(menu, QMenu):
            return
        self._look()
        left = {"edit-undo": (-1, self.steps.at), "edit-redo": (1, len(self.steps.changes) - self.steps.at)}
        for action in menu.actions():
            if action.objectName() in left:
                by, steps = left[action.objectName()]
                action.triggered.disconnect()
                action.triggered.connect(lambda _=False, by=by: self._move(by))
                action.setEnabled(steps > 0)

    def _make_room(self):
        sizes = {key: steps.size() for key, steps in self.kept.items()}
        over = sum(sizes.values()) - ROOM
        for key, size in sizes.items():
            if over <= 0:
                return
            if self.kept[key] is not self.steps:
                del self.kept[key]
                over -= size
        steps = self.steps  # the field you are in, or left last: its last step always stays
        while over > 0 and steps is not None and steps.at > 1:
            _, went, came = steps.changes.pop(0)
            steps.held.pop(0)
            steps.at -= 1
            over -= sys.getsizeof(went) + sys.getsizeof(came)

    # --- which field it is -----------------------------------------------------------------------

    def _where(self) -> tuple:
        """The field's name: the boxes it is in, from the inside out, up to its window. As it was, once it is taken out
        of the window (its form is drawn again)."""
        if not (boxes := self._boxes(self.field.box)):
            return self.key
        names, row = self._place(boxes)
        self._row = None
        if row is not None:
            at, *row = row
            names[at] = self._in_row(*row, tuple(names[at + 1:]))
        if isinstance(self.field.edit, QGraphicsItem):
            names.insert(0, self._is(self.field.edit))
        return tuple(names)

    def _place(self, boxes: list) -> tuple[list, tuple | None]:
        """What each of the boxes is, up to its window; and, if one of them is one of several rows, which of the boxes,
        and what _in_row asks of it."""
        names, row = [], None
        for i, widget in enumerate(boxes):
            last = widget.isWindow() or isinstance(widget, QDockWidget)
            around = boxes[i + 2] if len(boxes) > i + 2 else None
            if hasattr(widget, "typing_of"):
                names.append(self._is(widget))
            elif isinstance(widget, QInputDialog):  # (the new name of one is not another's: by the name it began with)
                if widget.property("typing_of") is None:
                    widget.setProperty("typing_of", widget.textValue())
                names.append((widget.windowTitle(), widget.property("typing_of")))
            elif last:
                names.append((type(widget).__name__, "" if widget is self.window else widget.windowTitle()))
            elif isinstance(around, QAbstractItemView) and around.viewport() is boxes[i + 1]:
                row = i, *_cell(around, widget)
                names.append(())  # (known by the table's own place too: _in_row)
            elif hasattr(widget, "typing_row"):
                row = i, widget, *widget.typing_row()
                names.append(())
            else:
                names.append(_name(widget))
            if last:
                break
        return names, row

    def _is(self, box) -> tuple:
        """What the box says it shows; a flow by its number."""
        kind, of = type(box).__name__, box.typing_of() if callable(box.typing_of) else box.typing_of
        return kind, *(self._flow(part) if isinstance(part, FlowDocument) else self._names(box).get(part, part)
                       for part in (of if isinstance(of, tuple) else (of,)))

    def _flow(self, doc: FlowDocument) -> int:
        if doc not in self._flows:
            number = self._files.get(doc.path) if doc.path is not None else None
            self._flows[doc] = next(self._numbers) if number is None else number
        return self._flows[doc]

    def _in_row(self, box, rows, nth: int, cell, place: tuple) -> tuple:
        """The `nth` of the rows: by its number, or of a window's own rows, that `rows()` names now, the one with that
        name, also once another row was deleted or it was renamed."""
        numbers = box.typing_rows() if hasattr(box, "typing_rows") else None
        names = _apart(rows()) if numbers is None else numbers
        if not 0 <= nth < len(names):
            return nth, cell
        if numbers is not None:
            return numbers[nth], cell
        self._row, name = (box, rows, names, place, ref(box.window())), (place, *names[nth])
        return self._names(box.window()).get(name, name), cell

    def _row_left(self, box, rows, was: list, place: tuple, window):
        """The row's name may have been changed in the field just left, and a row added by it. (With fewer rows, it was
        removed: `removed`.)"""
        now = _apart(rows()) if isValid(box) and window() is not None else []
        if now != was and len(now) >= len(was):
            self._follow(window(), place, was + [None] * (len(now) - len(was)), now)


def _cell(table, widget) -> tuple:
    """A table's cell: the table, what names its rows, which row, and which of the row's cells."""
    index = table.currentIndex()
    if table.indexWidget(index) is not widget:  # (a box that is always there, not one a double-click opens)
        index = table.indexAt(QPoint(max(widget.x(), 0) + 2, max(widget.y(), 0) + 2))
    return table, lambda: _row_names(table), index.row(), (index.column(), *_called(widget, None))


def _row_names(table) -> list[str]:
    """Each row's name: the text of its first cell that has one."""
    if not isinstance(table, QTableWidget):
        return []
    model, columns = table.model(), range(table.columnCount())  # (not table.item: as with layout.itemAt above)
    rows = [[model.index(r, c).data() for c in columns] for r in range(table.rowCount())]
    return [next((str(text) for text in row if text not in (None, "")), "") for row in rows]


def _apart(names: list[str]) -> list[tuple[str, int]]:
    """Each name, and which of those that are the same it is."""
    return [(name, names[:i].count(name)) for i, name in enumerate(names)]
