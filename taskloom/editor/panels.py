"""Side and bottom panels of the editor window."""

from __future__ import annotations

import datetime as dt
import html
import keyword
import math
import os
import re
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from functools import partial
from itertools import accumulate
from operator import itemgetter
from pathlib import Path

import polars as pl
import shiboken6
import yaml
from markdown_it import MarkdownIt
from PySide6.QtCore import (QAbstractTableModel, QEvent, QItemSelectionModel, QObject, QDate, QMimeData, QModelIndex,
                            QPoint, QPointF, QRectF, QSignalBlocker, QSize, QSizeF, Qt, QTime, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QDrag, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QIcon,
                           QIconEngine, QImage, QImageIOHandler, QImageReader, QKeySequence, QPainter, QPalette, QPen,
                           QPixmap, QShortcut, QStaticText, QSyntaxHighlighter, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument, QTextDocumentFragment, QTextFormat, QTextFrameFormat,
                           QTextImageFormat)
from PySide6.QtGui import Qt as GuiQt  # (Qt's functions for text, e.g. mightBeRichText)
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox,
                               QComboBox, QDateEdit, QDateTimeEdit, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QStyle, QStyledItemDelegate,
                               QStyleOptionComboBox, QTableView, QTableWidget, QTableWidgetItem, QTextBrowser,
                               QTextEdit, QTimeEdit, QToolButton, QToolTip, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from .. import credentials
from .. import params as P
from ..block import (IDENTIFIER, RESERVED_OUTPUTS, Block, applies, connection_type, fields, has_placeholders,
                     setting_label)
from ..blocks.logic import ReusableBlock
from ..blocks.servers import REQUEST, connection_note, from_curl, shown_url, url_and_params
from ..calendars import load_calendar
from ..config import SECRET_PREFIX, kept_runs
from ..expr import functions
from ..flow import (API_REQUEST, GIVE_UP_AFTER, LOOP, MERGER, SESSION, TRIES, WAIT, WHOLE, BlockSpec, Retry,
                    block_config, check_params, param_line, parse_duration, read_params, schedules_of)
from ..registry import LOCAL
from ..report import MAX_IMAGE_WIDTH
from ..rounds import worst_case
from ..scheduler import counted_from
from . import docs
from .canvas import (ARROW_ICON, ARROW_ITEM, BLOCK_ICONS, BLOCK_MIME, BOX_ICON, BOX_ITEM, CATEGORY_COLORS, NOTE_SIZES,
                     NOTE_STYLES, STATUS_COLORS, TEXT_ICON, TEXT_ITEM, USER_COLOR, USER_ICON, WRONG, WrongLabel,
                     block_ports, is_dark, paint_icon, set_typed_value, takes_no_value, typed_text)
from .document import NOTE_KEYS, THICKNESS, read_note
from .field_undo import _units
from .log_lines import LINES_AHEAD, LINES_AT_ONCE, about
from .page import PreviewPage, is_page, is_slow
from .stylizer import COLOURS, StylizerEditor, colour_button, window_over
from .zoom import mark

# A fixed-width font, so a table's columns line up. "monospace" names no font on Windows or macOS, and it is also what
# <pre> (e.g. a table's rows in a tooltip) asks for on Qt's offscreen platform (as in the proofs): name real ones.
QFont.insertSubstitutions("monospace", ["Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"])
MONO = QFont("monospace")  # not the system's fixed font: this module is loaded before the application has one


def _square_icon(color: str, size: int = 14) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 3, 3)
    p.end()
    return QIcon(pix)


class _BlockIcon(QIconEngine):
    """A block's icon in the blocks tree, the one its header shows on the canvas, drawn at the size and resolution
    it is shown at (sharp on a scaled screen)."""

    def __init__(self, icon: tuple[str, ...], color: str):
        super().__init__()
        self.icon, self.color = icon, color

    def paint(self, painter, rect, mode, state):
        paint_icon(painter, QRectF(rect), self.icon, QColor(self.color))

    _clones = []  # Qt owns a clone and deletes it, but Python would delete it first: kept here until Qt has

    def clone(self):
        _BlockIcon._clones[:] = [c for c in _BlockIcon._clones if shiboken6.isValid(c)]
        copy = _BlockIcon(self.icon, self.color)
        _BlockIcon._clones.append(copy)
        return copy


def _slate() -> QColor:
    """The grey of the scheduler's clocks (and of its button while it is off): lighter on a dark background."""
    return QColor("#9aa6b2" if is_dark() else "#5f6d7c")


def status_icon(status: str | None, frame: int = 0, size: int = 14, clock: bool = False) -> QIcon:
    """Spinner (running), green dot (success), red ✕ (failed), grey ✕ (cancelled), hollow dot (never run); plus a
    clock if scheduled."""
    pix = QPixmap(size * 2 + 2 if clock else size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    c = size / 2
    if status == "running":
        p.setPen(QPen(QColor("#f1dcb3"), 2))
        p.drawEllipse(QPointF(c, c), c - 2, c - 2)
        p.setPen(QPen(QColor(STATUS_COLORS["running"]), 2))
        p.drawArc(QRectF(2, 2, size - 4, size - 4), -frame * 45 * 16, 100 * 16)
    elif status == "success":
        p.setBrush(QColor(STATUS_COLORS["success"]))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(c, c), 4.5, 4.5)
    elif status in ("failed", "cancelled"):
        p.setPen(QPen(QColor(STATUS_COLORS["failed"] if status == "failed" else "#9aa6b2"), 2.2))
        p.drawLine(QPointF(3, 3), QPointF(size - 3, size - 3))
        p.drawLine(QPointF(size - 3, 3), QPointF(3, size - 3))
    else:
        p.setPen(QPen(QColor("#9aa6b2"), 1.5))
        p.drawEllipse(QPointF(c, c), 4, 4)
    if clock:
        x = size + 2 + c
        p.setPen(QPen(_slate(), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(x, c), c - 1.5, c - 1.5)
        p.drawLine(QPointF(x, c), QPointF(x, 3.5))
        p.drawLine(QPointF(x, c), QPointF(x + 2.5, c + 1.5))
    p.end()
    return QIcon(pix)


def scheduler_icon(running: bool, size: int = 20) -> QIcon:
    """A play (or stop) symbol with a small clock: the scheduler button."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    color = QColor(STATUS_COLORS["success"]) if running else _slate()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    if running:
        p.drawRoundedRect(QRectF(2, 2, 10, 10), 2, 2)  # stop
    else:
        p.drawPolygon([QPointF(3, 1.5), QPointF(13, 7), QPointF(3, 12.5)])  # play
    c = QPointF(size - 6, size - 6)
    p.setBrush(QApplication.palette().base())
    p.setPen(QPen(color, 1.6))
    p.drawEllipse(c, 5, 5)
    p.drawLine(c, c + QPointF(0, -3))
    p.drawLine(c, c + QPointF(2.2, 1.2))
    p.end()
    return QIcon(pix)


def block_tooltip(cls) -> str:
    """The hover text for a block: what it does in plain words (and what its inputs expect, if it says)."""
    text = cls.description or "No description yet: add description = \"...\" to this block's class."
    inputs = f"<br><br><b>Its inputs:</b> {html.escape(cls.inputs_help)}" if cls.inputs_help else ""
    return (f"<p style='white-space:normal'><b>{html.escape(cls.title or cls.type_id)}</b><br>{html.escape(text)}"
            f"{inputs}</p>")


# --- Blocks tree ------------------------------------------------------------------

class _BlockTree(QTreeWidget):
    def startDrag(self, actions):
        item = self.currentItem()
        type_id = item and item.data(0, Qt.UserRole)
        if not type_id:
            return
        mime = QMimeData()
        mime.setData(BLOCK_MIME, type_id.encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(item.icon(0).pixmap(16, 16))
        drag.exec(Qt.CopyAction)


NOTES_COLOR = "#9aa5b1"  # of the group Annotations


class Palette(QWidget):
    """Blocks as a tree of categories, like Godot's node list. Drag onto the canvas or double-click."""

    add_requested = Signal(str)

    def __init__(self, registry):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 0)
        title = QLabel("BLOCKS")
        title.setStyleSheet("font-weight: 600; color: palette(placeholder-text); letter-spacing: 1px;")
        self.search = QLineEdit(placeholderText="Search blocks…")
        self.search.setClearButtonEnabled(True)
        self.tree = _BlockTree()
        self.tree.setHeaderHidden(True)
        self.tree.setDragEnabled(True)
        self.tree.setIndentation(14)
        self.tree.setIconSize(QSize(18, 18))  # (room for a block's icon)
        self.tree.setRootIsDecorated(True)
        mark(self.tree, "blocks")
        layout.addWidget(title)
        layout.addWidget(self.search)
        layout.addWidget(self.tree)
        self.show_blocks(registry)
        self.search.textChanged.connect(self._filter)
        self.tree.itemDoubleClicked.connect(self._on_double_click)

    def show_blocks(self, registry):
        """Fill the tree with the registry's blocks (again, e.g. after a reusable block was saved: the search
        still applies)."""
        self.tree.clear()
        groups: dict[str, list] = {}
        for type_id, cls in registry.blocks.items():
            source = registry.sources.get(type_id)
            category = cls.category if source == "built-in" else "User Created"
            groups.setdefault(category, []).append(cls)
        order = list(CATEGORY_COLORS) + sorted(set(groups) - set(CATEGORY_COLORS))
        for category in [c for c in order if c in groups]:
            color = CATEGORY_COLORS.get(category, USER_COLOR)
            folder = QTreeWidgetItem([f"{category}  ({len(groups[category])})"])
            folder.setIcon(0, _square_icon(color, 12))
            folder.setFlags(Qt.ItemIsEnabled)
            font = folder.font(0)
            font.setBold(True)
            folder.setFont(0, font)
            self.tree.addTopLevelItem(folder)
            for cls in sorted(groups[category], key=lambda c: c.title or c.type_id):
                item = QTreeWidgetItem([cls.title or cls.type_id])
                icon = BLOCK_ICONS[cls.type_id] if registry.sources.get(cls.type_id) == "built-in" else USER_ICON
                item.setIcon(0, QIcon(_BlockIcon(icon, color)))
                item.setData(0, Qt.UserRole, cls.type_id)
                item.setToolTip(0, block_tooltip(cls))
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                folder.addChild(item)
            folder.setExpanded(True)
        # Not blocks: things you put on the canvas to explain the flow. They do not run.
        rows = (("Text", TEXT_ITEM, TEXT_ICON, "A title or remark on the canvas, to explain the flow. It does not run."
                 "<br>Double-click it on the canvas to write in it; Properties has its style and font."),
                ("Arrow", ARROW_ITEM, ARROW_ICON, "An arrow on the canvas, to point at something. It does not run."
                 "<br>Drag its ends on the canvas; Properties has its heads, colour and thickness."),
                ("Box", BOX_ITEM, BOX_ICON, "A frame on the canvas, to go around some blocks. It does not run."
                 "<br>Drag its corners on the canvas, or its frame to move it with what is wholly inside; Properties "
                 "has its colour and thickness."))
        folder = QTreeWidgetItem([f"Annotations  ({len(rows)})"])
        folder.setIcon(0, _square_icon(NOTES_COLOR, 12))
        folder.setFlags(Qt.ItemIsEnabled)
        font = folder.font(0)
        font.setBold(True)
        folder.setFont(0, font)
        self.tree.addTopLevelItem(folder)
        for title, type_id, icon, what in rows:
            item = QTreeWidgetItem([title])
            item.setIcon(0, QIcon(_BlockIcon(icon, NOTES_COLOR)))
            item.setData(0, Qt.UserRole, type_id)
            item.setToolTip(0, f"<b>{title}</b><br>{what}")
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
            folder.addChild(item)
        folder.setExpanded(True)
        self._filter(self.search.text())

    def _filter(self, text: str):
        text = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            folder = self.tree.topLevelItem(i)
            any_visible = False
            for j in range(folder.childCount()):
                child = folder.child(j)
                match = not text or text in child.text(0).lower() or text in child.data(0, Qt.UserRole).lower()
                child.setHidden(not match)
                any_visible |= match
            folder.setHidden(not any_visible)
            folder.setExpanded(any_visible)

    def _on_double_click(self, item, column):
        type_id = item.data(0, Qt.UserRole)
        if type_id:
            self.add_requested.emit(type_id)


# --- Flows list -------------------------------------------------------------------

class FlowTabsStatus(QObject):
    """Each open flow's last result (and, when scheduled, its next run) on its tab: an icon and a tooltip."""

    def __init__(self, tabs):
        super().__init__(tabs)
        self.tabs = tabs
        tabs.setIconSize(QSize(30, 14))
        self.scheduler_on = False  # the window says: scheduled flows run only while the scheduler service is on
        self._frame = 0
        self._timer = QTimer(self, interval=120)
        self._timer.timeout.connect(self._spin)
        self._timer.start()

    def update_tab(self, tab):
        index = self.tabs.indexOf(tab)
        if index < 0:
            return
        status, subtitle = tab.list_status()
        if tab.next_run:
            subtitle += (f" · next {tab.next_run:%Y-%m-%d %H:%M:%S}" if self.scheduler_on else
                         " · scheduler service off")
        if tab.scheduled and tab.doc.dirty:
            subtitle += "\nunsaved · the scheduler runs the saved version: save the flow to apply your changes"
        self.tabs.setTabToolTip(index, f"{tab.doc.path or 'not saved yet'}\n{subtitle}")
        self.tabs.setTabIcon(index, status_icon(status, self._frame, clock=tab.next_run is not None))
        self.tabs.tabBar().setTabTextColor(index, QColor(WRONG[is_dark()]) if status == "failed"
                                           else QColor())  # (none: the tabs' own, also after the theme changes)
        tab.shown_status = (status, tab.next_run is not None)

    def _spin(self):
        self._frame = (self._frame + 1) % 8
        for index in range(self.tabs.count()):
            status, clock = getattr(self.tabs.widget(index), "shown_status", (None, False))
            if status == "running":
                self.tabs.setTabIcon(index, status_icon("running", self._frame, clock=clock))


# --- Properties -------------------------------------------------------------------

class CodeEdit(QPlainTextEdit):
    editing_finished = Signal()

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setFont(MONO)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.setMinimumHeight(110)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:  # (zoomed)
            self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.editing_finished.emit()


def _write(box: QPlainTextEdit, before: str, inner: str, after: str):
    """Replace the box's selection by before + inner + after as one undo step, then select inner (empty: the cursor
    goes between)."""
    cursor = box.textCursor()
    cursor.beginEditBlock()
    cursor.insertText(before)
    start = cursor.position()
    cursor.insertText(inner)
    end = cursor.position()
    cursor.insertText(after)
    cursor.endEditBlock()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.KeepAnchor)
    box.setTextCursor(cursor)


def _selected(box: QPlainTextEdit) -> str:
    return box.textCursor().selectedText().replace("\u2029", "\n")  # (Qt separates the lines of a selection so)


def _wrap(box: QPlainTextEdit, tag: str):
    _write(box, f"<{tag}>", _selected(box), f"</{tag}>")


def _list(box: QPlainTextEdit, tag: str):
    """Each line the selection touches becomes an item of a <ul> or <ol>; nothing selected: one empty item."""
    cursor = box.textCursor()
    if not cursor.hasSelection():
        return _write(box, f"<{tag}>\n<li>", "", f"</li>\n</{tag}>")
    first, last = box.document().findBlock(cursor.selectionStart()), box.document().findBlock(cursor.selectionEnd())
    cursor.setPosition(first.position())
    cursor.setPosition(last.position() + last.length() - 1, QTextCursor.KeepAnchor)
    box.setTextCursor(cursor)
    _write(box, f"<{tag}>\n", "\n".join(f"<li>{line}</li>" for line in _selected(box).split("\n")), f"\n</{tag}>")


def _link(box: QPlainTextEdit):
    """Ask for the address; the selection (nothing selected: the address) becomes the link."""
    box.blockSignals(True)  # the question takes the focus: no saving yet, it would rebuild Properties and this box
    try:
        address, ok = QInputDialog.getText(box, "Link", "Link address:", text="https://")
    finally:
        box.blockSignals(False)
    if ok and address.strip():
        href = html.escape(address.strip())
        _write(box, f'<a href="{href}">', _selected(box) or href, "</a>")


def _new_line(box: QPlainTextEdit):
    cursor = box.textCursor()
    cursor.clearSelection()
    box.setTextCursor(cursor)
    _write(box, "<br>\n", "", "")


def _with_html_buttons(box: QPlainTextEdit) -> QWidget:
    """The box under text-labelled buttons that write Outlook-safe tags around its selection. ("Cursive" is italics:
    Outlook shows a font it does not have in Times New Roman.)"""
    widget = QWidget()
    # A click on a button keeps the focus in the box: leaving it would save, rebuilding Properties under the click.
    widget.setFocusPolicy(Qt.ClickFocus)
    widget.setFocusProxy(box)
    row = QHBoxLayout()
    for label, tip, act in (
            ("B", "Bold <b>", lambda: _wrap(box, "b")),
            ("I", "Italic (cursive) <i>", lambda: _wrap(box, "i")),
            ("U", "Underline <u>", lambda: _wrap(box, "u")),
            ("Heading", "Heading <h2>", lambda: _wrap(box, "h2")),
            ("• List", "Bulleted list <ul>: each selected line an item <li>", lambda: _list(box, "ul")),
            ("1. List", "Numbered list <ol>: each selected line an item <li>", lambda: _list(box, "ol")),
            ("Link…", "Link <a href>", lambda: _link(box)),
            ("New line", "New line <br> (Enter alone makes no new line in the email)", lambda: _new_line(box))):
        button = QToolButton(text=label)
        button.setToolTip(html.escape(tip))  # (shown as written, not read as HTML)
        font = button.font()
        font.setBold(label == "B")
        font.setItalic(label == "I")
        font.setUnderline(label == "U")
        button.setFont(font)
        button.clicked.connect(act)
        row.addWidget(button)
    row.addStretch()
    column = QVBoxLayout(widget)
    column.setContentsMargins(0, 0, 0, 0)
    column.addLayout(row)
    column.addWidget(box)
    return widget


def _tokens(comment: str, long: str, string: str, keywords, flags=0) -> re.Pattern:
    """What a line of code is made of, read from left to right; `long` starts a string or comment that may end on a
    later line. A word is read whole, so a name that starts like a keyword is not one."""
    return re.compile("|".join([f"(?P<comment>{comment})", f"(?P<long>{long})", f"(?P<string>{string})",
                                rf"(?P<keyword>\b(?:{'|'.join(keywords)})\b)",
                                r"(?P<number>\b\d[\d_]*(?:\.\d*)?(?:[eE][+-]?\d+)?)", r"(?P<word>\w+)"]), flags)


PYTHON_TOKENS = _tokens("#.*", "[rRbBfFuU]{0,2}(?:'''|\"\"\")",
                        r"""[rRbBfFuU]{0,2}(?:'(?:\\.|[^'\\])*'?|"(?:\\.|[^"\\])*"?)""", keyword.kwlist)
SQL_TOKENS = _tokens("--.*", r"/\*", "'(?:[^']|'')*'?", """select from where and or not in is null as on join left
    right inner outer full cross using group by order having limit offset distinct union all except intersect case when
    then else end between like ilike exists insert into values update set delete create replace table view drop alter
    with asc desc true false cast over partition qualify""".split(), re.IGNORECASE)
# A curl command (Import from cURL): its options (as keywords), quoted strings and URLs.
CURL_TOKENS = re.compile("|".join([r"""(?P<string>'[^']*'|\$'(?:\\.|[^\\'])*'|"(?:\\.|[^"\\])*")""",
                                   r"""(?P<long>\$?'|")""", r"(?P<keyword>(?<!\S)--?[A-Za-z0-9][\w.-]*)",
                                   r"""(?P<url>\b[A-Za-z][A-Za-z0-9+.-]*://[^\s'"^]+)""", r"(?P<word>\S)"]))
# A YAML file (a flow's source, in Commit History's source diffs): its comments, quoted strings, keys and numbers.
YAML_TOKENS = re.compile(r"""(?P<comment>(?<!\S)#.*)|(?P<string>"[^"]*"?|'[^']*'?)|(?P<key>[\w.]+(?=:(?:\s|$)))"""
                         r"|(?P<number>\b\d[\d_]*(?:\.\d*)?\b)|(?P<word>\w+)")
# Each language's tokens, and what its `long` starts (a string or a comment).
LANGUAGES = {"python": (PYTHON_TOKENS, "string"), "sql": (SQL_TOKENS, "comment"), "curl": (CURL_TOKENS, "string"),
             "yaml": (YAML_TOKENS, "string")}
# How a string or comment over several lines ends (its index + 1: the line's state).
LONG_ENDS = ["'''", '"""', "*/", "'", '"']
# Keyword, string, comment, number, URL and YAML key colours (as in JetBrains' light and dark themes), on a light and a
# dark background.
CODE_COLORS = {"keyword": ("#0033b3", "#cf8e6d"), "string": ("#067d17", "#6aab73"), "comment": ("#808080", "#7a7e85"),
               "number": ("#1750eb", "#2aacb8"), "url": ("#871094", "#c77dbb"), "key": ("#871094", "#cf8e6d")}


class CodeHighlighter(QSyntaxHighlighter):
    """Colours a Python or SQL code box's keywords, strings, comments and numbers, a curl command's options, strings
    and URLs, and a YAML file's keys, strings, numbers and comments: only on the screen."""

    def __init__(self, document, language: str):
        super().__init__(document)
        self.tokens, self.long = LANGUAGES[language]
        self.formats = {kind: QTextCharFormat() for kind in CODE_COLORS}
        self.recolour()

    def recolour(self):
        """In the colours of the theme now, light or dark: as the box is made, and again when the theme changes."""
        dark = is_dark()
        for kind, (light, on_dark) in CODE_COLORS.items():
            self.formats[kind].setForeground(QColor(on_dark if dark else light))
        self.rehighlight()

    def highlightBlock(self, text):
        self.setCurrentBlockState(0)
        position = 0
        if self.previousBlockState() > 0:  # in a string or comment that started on an earlier line
            position = self._long(text, 0, 0, LONG_ENDS[self.previousBlockState() - 1])
        while (token := self.tokens.search(text, position)) is not None:
            if token.lastgroup == "long":
                start = token.group().lstrip("rRbBfFuU$")
                position = self._long(text, token.start(), token.end(), "*/" if start == "/*" else start)
            else:
                if token.lastgroup != "word":
                    self._colour(text, token.start(), token.end(), token.lastgroup)
                position = token.end()

    def _long(self, text: str, start: int, after: int, end: str) -> int:
        """Colour from `start` to `end` (looked for from `after`), or to the end of the line if it ends on a later one;
        where to read on."""
        found = text.find(end, after)
        stop = len(text) if found < 0 else found + len(end)
        self._colour(text, start, stop, self.long)
        if found < 0:
            self.setCurrentBlockState(LONG_ENDS.index(end) + 1)
        return stop

    def _colour(self, text: str, start: int, stop: int, kind: str):
        self.setFormat(_units(text[:start]), _units(text[start:stop]), self.formats[kind])


class _LineNumbers(QWidget):
    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.editor = editor

    def paintEvent(self, event):
        self.editor.paint_line_numbers(self, event.rect())


class CodeEditor(CodeEdit):
    """A Python or SQL code box: coloured, with line numbers on the left, long lines not wrapped unless chosen, and
    Enter, Tab, Shift+Tab and Backspace that keep and change the indentation as code editors do."""

    def __init__(self, text: str, language: str, wrap: bool):
        super().__init__(text)
        self.language = language
        self.set_wrap(wrap)
        self.highlighter = CodeHighlighter(self.document(), language)
        self.numbers = _LineNumbers(self)
        self.blockCountChanged.connect(self._fit_numbers)
        self.updateRequest.connect(lambda *_: self.numbers.update())  # (scrolled or changed: all of it)
        self._fit_numbers()

    def set_wrap(self, wrap: bool):
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth if wrap else QPlainTextEdit.NoWrap)

    def _fit_numbers(self):
        width = 8 + self.fontMetrics().horizontalAdvance("9") * len(str(self.blockCount()))
        self.setViewportMargins(width, 0, 0, 0)
        rect = self.contentsRect()
        self.numbers.setGeometry(rect.left(), rect.top(), width, rect.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_numbers()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:  # (e.g. the theme changed)
            self.highlighter.recolour()
        elif event.type() == QEvent.FontChange and hasattr(self, "numbers"):  # zoomed (not the font it is made with)
            self._fit_numbers()

    def paint_line_numbers(self, widget: QWidget, rect):
        """Each shown line's number (from 1, as in error messages), on its row."""
        painter = QPainter(widget)
        painter.fillRect(rect, self.palette().base())
        painter.setPen(self.palette().placeholderText().color())
        block = self.firstVisibleBlock()
        while block.isValid():
            top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
            if top > rect.bottom():
                break
            painter.drawText(QRectF(0, top, widget.width() - 4, self.fontMetrics().height()), Qt.AlignRight,
                             str(block.blockNumber() + 1))
            block = block.next()

    def keyPressEvent(self, event):
        cursor = self.textCursor()
        plain = not event.modifiers() & ~Qt.KeypadModifier
        doc = self.document()
        first, last = doc.findBlock(cursor.selectionStart()), doc.findBlock(cursor.selectionEnd())
        line = QTextCursor(first)
        line.setPosition(cursor.selectionStart(), QTextCursor.KeepAnchor)
        before = line.selectedText()  # the line up to what is typed over
        if last != first and cursor.selectionEnd() == last.position():
            last = last.previous()  # (a selection of whole lines ends at the start of the next one)
        lines = [first]
        while lines[-1] != last:
            lines.append(lines[-1].next())
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and plain:
            indent = before[:len(before) - len(before.lstrip())]
            if self.language == "python" and _without_comment(before).rstrip().endswith(":"):
                indent += "    "
            cursor.insertText("\n" + indent)
        elif event.key() == Qt.Key_Tab and plain and len(lines) == 1:
            cursor.insertText(" " * (4 - len(before.expandtabs(4)) % 4))  # (a tab shows up to a multiple of 4)
        elif event.key() == Qt.Key_Tab and plain:
            self._indent(lines, 4)
        elif event.key() == Qt.Key_Backtab:
            self._indent(lines, -4)
        elif event.key() == Qt.Key_Backspace and plain and not cursor.hasSelection() and before and not before.strip(" "):
            cursor.setPosition(cursor.position() - (len(before) - 1) % 4 - 1, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()  # back to the previous multiple of 4
        else:
            return super().keyPressEvent(event)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _indent(self, lines, by: int):
        """Add `by` spaces at the start of each line, or (negative) remove up to that many."""
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()  # one step for Undo
        for line in lines:
            cursor.setPosition(line.position())
            if by > 0:
                cursor.insertText(" " * by)
            else:
                spaces = len(line.text()) - len(line.text().lstrip(" "))
                cursor.setPosition(line.position() + min(-by, spaces), QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
        cursor.endEditBlock()


def _without_comment(line: str) -> str:
    """A line of Python without its # comment (a '#' in a string starts none)."""
    for token in PYTHON_TOKENS.finditer(line):
        if token.lastgroup == "comment":
            return line[:token.start()]
    return line


def _as_written(tip: str) -> str:
    """A tooltip that shows `tip` as written: Qt shows a text that looks like HTML (e.g. one saying <br>) as HTML."""
    return html.escape(tip, quote=False) if GuiQt.mightBeRichText(tip) else tip


def _to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def _worst_case(cls, config: dict) -> str:
    """The sentence on the worst case of a Loop, a Splitter or a Merger set to each line in try it again after the
    others (rounds.worst_case), from its settings as written; "" for any other choice or block, and while one of them
    holds a value it cannot take (the red line says why)."""
    if TRIES not in cls.config or not applies(cls, TRIES, config):
        return ""

    def value(key):
        return cls.config[key].coerce(config[key] if config.get(key) is not None else cls.config[key].default)

    try:
        tries, _, give_up = map(value, (TRIES, WAIT, GIVE_UP_AFTER))  # (a wait it cannot take: no sentence)
    except ValueError:
        return ""
    return worst_case(tries, give_up, "item" if cls.type_id == LOOP else "line")


class HelpCard(QLabel):
    """What resting the mouse on a row of Properties shows, in place of a tooltip: the row's label in bold, what it is
    for, its examples (or its choices, or the connections it takes) and Learn more ›. One card for all the rows; it
    stays while the mouse is on the row or on the card, so the link can be clicked, and never takes the focus."""

    learn_more = Signal(str)  # the documentation page and anchor of the row

    def __init__(self, parent):
        super().__init__(parent, Qt.ToolTip)  # a window of its own that is never activated (as a tooltip)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setTextFormat(Qt.RichText)
        self.setWordWrap(True)
        self.setMargin(6)
        self.setFrameStyle(QFrame.Box | QFrame.Plain)
        self.setBackgroundRole(QPalette.ToolTipBase)
        self.setForegroundRole(QPalette.ToolTipText)
        self.setAutoFillBackground(True)
        self.linkActivated.connect(self._learn_more)
        self.row, self._on_card = None, False
        self._leaving = QTimer(self, singleShot=True, interval=300)  # time to move the mouse onto the card
        self._leaving.timeout.connect(self._left)
        QGuiApplication.instance().applicationStateChanged.connect(self._application_state)

    def show_for(self, row, widget: QWidget):
        """Show `row`'s card just below `widget` (above it if there is no room), on its screen."""
        if row is not self.row:
            self.row, text = row, row.text()
            self.setText(text)
            natural = QTextDocument()  # its lines unwrapped
            natural.setDefaultFont(self.font())
            natural.setHtml(text)
            edges = 2 * (self.margin() + self.frameWidth())
            width = min(360, math.ceil(natural.idealWidth()) + edges)
            natural.setTextWidth(width - edges)
            width = max(width, math.ceil(natural.idealWidth()) + edges)  # (wider for a word longer than that, a name)
            self.resize(width, self.heightForWidth(width))
        self._leaving.stop()
        self.setPalette(QToolTip.palette())  # a tooltip's colours, as they are now (light or dark mode)
        screen = widget.screen().availableGeometry()
        at = widget.mapToGlobal(QPoint(0, 0))
        y = at.y() + widget.height() + 2
        if y + self.height() > screen.bottom() + 1:
            y = at.y() - self.height() - 2
        self.move(max(screen.left(), min(at.x(), screen.right() + 1 - self.width())),
                  max(screen.top(), min(y, screen.bottom() + 1 - self.height())))
        self.show()
        self.raise_()
        QApplication.instance().installEventFilter(self)  # for Esc, wherever the focus is

    def entered(self, row):
        if row is self.row:
            self._leaving.stop()

    def left(self, row):
        if row is self.row and self.isVisible():
            self._leaving.start()

    def dismiss(self):
        QApplication.instance().removeEventFilter(self)
        self._leaving.stop()
        self.row, self._on_card = None, False
        self.hide()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.dismiss()
        return False

    def enterEvent(self, event):
        self._on_card = True
        self._leaving.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._on_card = False
        if self.isVisible():
            self._leaving.start()
        super().leaveEvent(event)

    def _left(self):
        if not self._on_card and not (self.row is not None and self.row.under_mouse()):
            self.dismiss()

    def _learn_more(self, href: str):
        self.dismiss()
        self.learn_more.emit(href)

    def _application_state(self, state):
        if state != Qt.ApplicationActive:  # e.g. Alt+Tab to another program
            self.dismiss()


class RowHelp(QObject):
    """A row of Properties: resting the mouse on its label or one of its inputs shows its card, not a tooltip; their
    tooltip is what the row is for. Pressing a key or a mouse button in them hides the card."""

    def __init__(self, card: HelpCard, widgets: list, label: str, what: str, values: str, href: str):
        super().__init__(widgets[0])  # it goes with the row
        self.card, self.widgets = card, widgets
        self.said = f"<b>{html.escape(label)}</b><br>{html.escape(what)}<br>{f'{values}<br>' if values else ''}"
        self.link = f'<a href="{html.escape(href)}">Learn more ›</a>'
        for widget in widgets:
            widget.setToolTip(_as_written(what))
            # The mouse is on a code box's text area, or on a spin box's text.
            inner = ([widget.viewport()] if isinstance(widget, QAbstractScrollArea) else
                     widget.findChildren(QLineEdit) if isinstance(widget, QAbstractSpinBox) else [])
            for part in (widget, *inner):
                part.installEventFilter(self)

    def text(self) -> str:
        """The card's text, with the line that its list of connections shows if that one is cut there."""
        cut = [widget.whole() for widget in self.widgets if isinstance(widget, ConnectionList)]
        lines = "".join(f'<span style="white-space: pre-wrap">In the list: {html.escape(line)}</span><br>'
                        for line in cut if line)
        return self.said + lines + self.link

    def under_mouse(self) -> bool:
        return any(widget.underMouse() for widget in self.widgets)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.ToolTip:
            self.card.show_for(self, watched if watched in self.widgets else watched.parentWidget())
            return True
        if kind == QEvent.Enter:
            self.card.entered(self)
        elif kind == QEvent.Leave:
            self.card.left(self)
        elif kind in (QEvent.KeyPress, QEvent.MouseButtonPress):
            self.card.dismiss()
        return False


def _inputs(widget: QWidget) -> list:
    """The inputs of a setting's widget: itself, or the boxes in it (not its buttons, nor a code box's Wrap lines)."""
    if isinstance(widget, (QLineEdit, QComboBox, QAbstractSpinBox, QCheckBox, QPlainTextEdit)):
        return [widget]
    return [w for w in widget.children() if isinstance(w, (QLineEdit, QComboBox, QPlainTextEdit))]


def connection_kinds(home) -> tuple[dict, str]:
    """The kind of each connection by its name, and what is wrong with connections.yaml ("": nothing): in short in
    its first line, and how to write an entry in its second."""
    try:
        return {name: conn["kind"] for name, conn in home.connections().items()}, ""
    except ValueError as e:
        said, _, why = str(e).replace(f"{home.root}{os.sep}", "").partition("\n")
        return {}, f"{said}\n{A_CONNECTION}\n{why}".strip()
    except OSError as e:
        return {}, f"connections.yaml cannot be opened: {e.strerror or e}"


class ConnectionList(QComboBox):
    """The connections of one type, after a line for none, `none` (for this computer, if `here`: that one is always
    there). It says so if none is of that type, or if connections.yaml cannot be read. The connection chosen, `value`,
    is in it whatever it is. No line makes it wider: one that it has no room for is whole when it is open, and in what
    resting the mouse on it shows."""

    def __init__(self, home, kind: str, value: str | None, none: str, here: bool = False):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        kinds, self.wrong = connection_kinds(home)
        names = [name for name, its in kinds.items() if its == kind]
        if here or names:
            self.addItem(none, "")
        said = [] if names else [f"(no {connection_type(kind)[0]} connection type configured yet)"]
        for text in self.wrong.split("\n")[:2] if self.wrong else said:
            self.addItem(text, "")
            line = self.model().item(self.count() - 1)
            line.setEnabled(not (self.wrong or here))  # (said, not a choice)
            line.setToolTip(_as_written(self.wrong))
        for name in names:
            self.addItem(name, name)
        if value and value not in names:  # (of another type; or in no list, if the list could be read)
            of = connection_type(kinds[value])[0] if value in kinds else "missing"
            self.addItem(value if self.wrong else f"{value} ({of})", value)
        self.setCurrentIndex(max(self.findData(value or ""), 0))

    def whole(self) -> str:
        """All that is wrong with connections.yaml, if the line shown says it; else that line if it is cut, or ""."""
        if self.currentData(Qt.ToolTipRole):
            return self.wrong
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        room = self.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self).width()
        text = self.currentText()
        return text if self.fontMetrics().horizontalAdvance(text) > room - 2 else ""  # (1 px is left at each end)

    def event(self, event):
        if event.type() == QEvent.ToolTip:  # (in Properties its row's card shows it: RowHelp)
            QToolTip.showText(event.globalPos(), _as_written(self.whole()), self)
            return True
        return super().event(event)

    def showPopup(self):
        view = self.view()  # (on Windows it would open no wider than the list is)
        view.setMinimumWidth(view.sizeHintForColumn(0) + view.verticalScrollBar().sizeHint().width()
                             + 2 * view.frameWidth())
        super().showPopup()


# Blocks whose settings come in groups, with a line above each group's first setting: an API Request's as Postman's
# tabs (after its connection, method and URL): Params, Auth, Headers, Body, then Response as and Settings (redirects,
# certificates); a Check File's checks (after its path), each with its own settings; a Check Table's checks.
GROUP_LINES = {API_REQUEST: ("params", "auth", "headers", "body", "response_as", "follow_redirects"),
               "checks.check_file": ("if_none", "not_empty", "modified", "size"),
               "checks.check_table": ("row_count", "compared", "missing", "unique", "types", "values", "freshness",
                                      "conditions")}


class _RowsTable(QTableWidget):
    """A name/value list's table (fields.KeyValues): a right-click on a row calls row_menu(its row, where). (A plain
    call, not a signal: a right-press that ends a cell's edit builds Properties again before the menu is asked for,
    which takes this table out of the window and blocks its signals; so the row is the one under the press.)"""
    row_menu = None
    _pressed = -1  # the row of the last right-press (-1: none)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self._pressed = self.indexAt(event.position().toPoint()).row()
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        row, self._pressed = self._pressed, -1
        if row >= 0 and self.row_menu is not None:
            self.row_menu(row, event.globalPos())


class _DateTimeBox(QDateTimeEdit):
    """A date and time box that takes one typed in full as it shows it ("2027-01-02 15:30"), over all of it selected
    too. Qt's own refuses digits typed over all of it (so the year was kept), and after a part is filled it moves on
    to the next part, and then again on the separator typed after it."""

    def keyPressEvent(self, event):
        edit, key = self.lineEdit(), event.text()
        start = edit.selectionStart()
        if key.isdigit() and edit.selectedText() == edit.text():
            self.setSelectedSection(self.sectionAt(0))  # typed from its first part
        elif key and not key.isalnum() and start > 0 and edit.text()[start - 1] == key:
            return  # the separator Qt has already moved past
        super().keyPressEvent(event)


LOCAL_NOTE = " · Local reusable block: kept in this flow's file, not in the blocks tree"  # under a copy's title
SHARED_STYLE = "background: palette(alternate-base); border-left: 3px solid #d4a017; padding: 6px;"  # "Shared by N"


def _unknown_type(type_id: str, problems: dict) -> str:
    """What Properties says of a block whose type the flow cannot use (`problems`: of its Local blocks' definitions,
    registry.for_flow)."""
    if type_id in problems:
        return f"The definition of its Local block {type_id[len(LOCAL):]} has a problem: {problems[type_id]}"
    if type_id.startswith(LOCAL):
        return f"The definition of its Local block {type_id[len(LOCAL):]} is missing from the flow file."
    return "This block type is not installed."


A_CONNECTION = "Write it like app1: {kind: ssh, host: server01}\nIts kind is jdbc, ssh, smtp or api."


def _refuses_empty(f, box: QLineEdit) -> bool:
    """Whether the setting `f` cannot be left empty in its box: it can when Undo brings back that it was not set."""
    return f.never_empty and not box.property("undone")


class PropertiesPanel(QScrollArea):
    """Properties of the selected block, generated from its config fields."""

    def __init__(self, home, settings, toggles: FindToggles):
        super().__init__()
        self.home = home
        self.settings = settings  # (the editor's preferences)
        self.toggles = toggles  # (of the code boxes' find bars)
        self.setWidgetResizable(True)
        self.doc = self.block_id = self.note_id = None
        self.worst = None  # the sentence on the worst case in try it again after the others (_worst_case_label)
        self.safe = None  # the Safe to repeat box (_retry_box)
        self._committing = False
        self._custom_when = None  # (flow, block) whose schedule you chose to write as a cron line
        self.block_info = {}  # the runs' results the canvas shows, by block (window.FlowTab.block_info)
        self.stylizer = None  # the Table Stylizer's editor shown (None: none)
        self.stylizer_state = {}  # what is open in it, kept as Properties is built again (StylizerEditor)
        self._results_later = QTimer(self, singleShot=True, interval=50)  # (see show_results)
        self._results_later.timeout.connect(lambda: self.show_results(self.block_info))
        self.card = HelpCard(self)
        self.refresh()

    def typing_of(self) -> tuple:  # (field_undo: whose text its fields hold)
        return self.doc, self.note_id, self.block_id and self.doc.kept_by(self.block_id)

    def _help(self, label, inputs: list, title: str, what: str, values: str, href: str):
        RowHelp(self.card, ([label] if label is not None else []) + inputs, title, what, values, href)

    def _row_help(self, row: str, label, *inputs):
        """The card of a row that is not a setting (docs.ROWS)."""
        self._help(label, list(inputs), *docs.row_card(row), docs.row_href(row))

    def _field_help(self, cls, key: str, label, *inputs):
        f = cls.config[key]
        what, line = docs.field_card(f)
        only = docs.only_if_line(cls, key)
        self._help(label, list(inputs), setting_label(key, f), what, line + (f"<br>{only}" if only else ""),
                   docs.field_href(cls, key))

    def _add_row(self, form: QFormLayout, row: str, widget: QWidget, *inputs):
        """Add the row `row` of docs.ROWS to `form`, with its label and card (on `inputs`, or `widget` itself)."""
        form.addRow(docs.ROWS[row][0], widget)
        self._row_help(row, form.labelForField(widget), *(inputs or [widget]))

    def _finish_editing(self):
        # A field being edited saves when it loses focus: let it, while this still shows what it belongs
        # to (the next flow can have a block with the same name).
        focused = QApplication.focusWidget()
        if focused is not None and self.isAncestorOf(focused):
            focused.clearFocus()

    @property
    def registry(self):
        """The block types of the flow shown (its own Local blocks too)."""
        return self.doc.registry

    def show_block(self, doc, block_id, block_info: dict | None = None):
        self.block_info = block_info if block_info is not None else {}
        shown = (self.doc, self.block_id)
        if self._committing and (doc, block_id) == shown and (
                any(bar.isVisible() for bar in self.findChildren(FindBar)) or getattr(self.stylizer, "in_place", 0)):
            # The canvas drawn again after an edit here, e.g. a code box saved as the focus went into its find bar:
            # this shows it already, and building it again would take the open bar away from under the focus (or
            # the Table Stylizer's boxes, as one of them is changed in place).
            return
        self._finish_editing()
        if (doc, block_id) == shown and self.block_id != block_id:
            block_id = self.block_id  # finishing renamed it: show it under its new name
        self.doc, self.block_id, self.note_id = doc, block_id, None
        self.refresh()

    def show_note(self, doc, note_id):
        """A text, an arrow or a Box on the canvas."""
        self._finish_editing()
        self.doc, self.block_id, self.note_id = doc, None, note_id
        self.refresh()

    def show_results(self, block_info: dict):
        """A block's result shows on the canvas: the Table Stylizer's sample shows the table it gets (once no window is
        open over it: see window_over)."""
        self.block_info = block_info
        if self.stylizer is not None and window_over(self):
            self._results_later.start()
        elif self.stylizer is not None and self.stylizer.show_sample(only_new=True):
            self.refresh()  # (the table's columns changed: its Columns and Rules lists too)

    def on_doc_changed(self):
        if not self._committing:
            if self.doc is not None and self.block_id not in self.doc.blocks:
                self.block_id = None
            if self.doc is not None and self.note_id not in self.doc.notes:
                self.note_id = None
            self.refresh()

    def _commit(self, fn):
        self._committing = True
        try:
            fn()
        except ValueError as e:
            self.refuse(str(e))
            return
        finally:
            self._committing = False
        self._show_problems()

    def refuse(self, why: str):
        """In red: why the value typed is not kept."""
        self.refused = why
        self.error.setText(why)
        self.error.show()

    def refresh(self):
        self.card.dismiss()  # its row is going
        self.worst = self.safe = self.stylizer = None  # (going with its block's fields)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setAlignment(Qt.AlignTop)
        old = self.widget()
        if old is not None:
            # Its fields may still report an edit (e.g. losing focus, which taking it out causes): it no
            # longer belongs to any block, and self.doc may already be another flow's.
            for child in old.findChildren(QWidget):
                child.blockSignals(True)
            self.takeWidget()
            old.deleteLater()  # not now: refresh may run inside a click on one of its buttons
        self.setWidget(body)
        if self.doc is not None and self.note_id is not None:
            self._note_form(layout)
            return
        if self.doc is None or self.block_id not in self.doc.blocks:  # (a name it no longer has: none)
            hint = QLabel("Select a block to see its properties.\n\nDrag blocks from the tree on the left, "
                          "or double-click them. Connect an output (right side) to an input (left side) by dragging.")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: palette(placeholder-text);")
            layout.addWidget(hint)
            return
        spec = self.doc.blocks[self.block_id]
        cls = self.registry.get(spec.get("type"))
        local = self.doc.local_name(self.block_id)  # the Local block it is a copy of (None: none)
        note = LOCAL_NOTE if local is not None and cls else ""
        # Only the note makes the line too long to fit; a wrapped label would also let other blocks' Properties
        # scroll down where today their fields shrink to fit.
        head = QLabel(f"<b>{html.escape(cls.title if cls else spec.get('type'))}</b>"
                      f"<br><span style='color: gray'>{html.escape(spec.get('type'))}{note}</span>",
                      wordWrap=bool(note))
        layout.addWidget(head)
        self.error = WrongLabel(textFormat=Qt.PlainText)  # (as written: a value like <b>x</b> is no markup)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        name = QLineEdit(self.block_id)
        name.editingFinished.connect(lambda: self._commit(lambda: self._rename(name.text().strip())))
        self._add_row(form, "name", name)
        layout.addLayout(form)
        if cls is None:
            layout.addWidget(QLabel(_unknown_type(str(spec.get("type")), self.registry.problems), wordWrap=True,
                                    textFormat=Qt.PlainText))
            return
        if issubclass(cls, ReusableBlock):  # it has no settings: what it does and what its inputs expect instead
            for heading, text in (("What it does", cls.description), ("What its inputs expect", cls.inputs_help)):
                if text:
                    layout.addWidget(QLabel(f"<b>{heading}</b>"))
                    layout.addWidget(QLabel(text, wordWrap=True, textFormat=Qt.PlainText))
        config = self.doc.settings(self.block_id)
        if local is not None:  # a Python Code block's settings, its Local block's, which all its copies share
            cls = self.registry.get("logic.python")
        if cls.type_id == API_REQUEST:
            layout.addWidget(self._curl_box())
        when = cls.type_id == "trigger.schedule"
        keeps = cls.type_id in ("trigger.manual", "trigger.schedule")
        if when:
            layout.addWidget(self._when_box(config))
        values = self._input_values_box(spec)  # (before the code, if any)
        if cls.type_id == StylizerEditor.type_id:
            self.stylizer = StylizerEditor(self)
            layout.addWidget(self.stylizer)
        for key, f in cls.config.items():
            if when and key in ("cron", "every", "at") or keeps and key in ("keep", "keep_failed") or f.own_panel:
                continue  # in the When box, the Keep runs box or the block's own form
            if not applies(cls, key, config):
                continue  # not for the value chosen in another setting (e.g. Ask User's Options, but for kind choice)
            if isinstance(f, fields.SourceNames):
                layout.addWidget(self._source_names_box(cls, key, f, config.get(key)))
                continue
            api = cls.type_id == API_REQUEST
            if key in GROUP_LINES.get(cls.type_id, ()):
                layout.addWidget(QFrame(frameShape=QFrame.HLine, frameShadow=QFrame.Sunken))
            widget = self._url_widget(config) if api and key == "url" else self._field_widget(key, f, config.get(key))
            label = QLabel(setting_label(key, f))
            widget.setToolTip(_as_written(docs.field_card(f)[0]))  # (also its buttons': …, Edit…, New…)
            self._field_help(cls, key, label, *_inputs(widget))
            if isinstance(f, fields.Code):
                if values is not None:
                    layout.addWidget(values)
                    values = None
                if local is not None:
                    widget.findChild(CodeEdit).setObjectName("local_code")
                    if (shared := len(self.doc.copies(local))) > 1:
                        layout.addWidget(QLabel(f"Shared by {shared} blocks: an edit changes all {shared}",
                                                objectName="shared_note", wordWrap=True, styleSheet=SHARED_STYLE))
                layout.addWidget(label)
                layout.addWidget(widget)
            else:
                row = QFormLayout()
                row.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
                if isinstance(f, fields.KeyValues):
                    row.setRowWrapPolicy(QFormLayout.WrapAllRows)  # (its table under its name, as wide as the panel)
                row.addRow(label, widget)
                layout.addLayout(row)
            note = self._api_note(key, config) if api else ""
            if note:
                note = QLabel(note, wordWrap=True, textFormat=Qt.PlainText)
                note.setMinimumWidth(1)  # (a long word in it, e.g. a name, is cut: it would widen the panel)
                note.setStyleSheet("color: palette(placeholder-text);")
                layout.addWidget(note)
        layout.addWidget(self._worst_case_label(cls, config))
        if values is not None:
            layout.addWidget(values)
        if keeps:
            layout.addWidget(self._keep_box(config, cls))
        # (the blocks inside a Loop or a Session have their own retry and timeout; a Merger does no work of its own)
        if cls.type_id not in (LOOP, SESSION, MERGER):
            layout.addWidget(self._retry_box(spec, cls))
        self._show_problems()

    # --- how a start block's runs are kept ---------------------------------------------------

    # Each choice, and what it writes in the flow file when you choose it (None: nothing, as in Settings).
    KEEP_CHOICES = {"As in Settings": None, "All of them": "all", "The last N": "last 100", "For a time": "90 days"}

    def _keep_box(self, config: dict, cls) -> QGroupBox:
        """Keep runs: as in Settings, all of them, the last N, or for a time (a number and days, months or
        years); and Always keep failed runs."""
        box = QGroupBox("Keep runs")
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        try:
            kind, number = kept_runs(config["keep"]) if config.get("keep") is not None else ("settings", 0)
        except ValueError:  # written in the file by hand: the message above says so
            kind, number = "", 0
        choice = QComboBox()
        choice.addItems(list(self.KEEP_CHOICES))
        choice.setCurrentIndex({"settings": 0, "all": 1, "last": 2, "": -1}.get(kind, 3))
        choice.currentTextChanged.connect(lambda text: (self._set("keep", self.KEEP_CHOICES.get(text)), self.refresh()))
        form.addRow(choice)
        self._field_help(cls, "keep", None, choice)
        if kind == "last":
            count = QSpinBox(minimum=1, maximum=1_000_000, value=number, keyboardTracking=False)
            count.valueChanged.connect(lambda n: self._set("keep", f"last {n}"))
            self._add_row(form, "keep.runs", count)
        elif kind in ("days", "months", "years"):
            count = QSpinBox(minimum=1, maximum=100_000, value=number, keyboardTracking=False)
            unit = QComboBox()
            unit.addItems(["days", "months", "years"])
            unit.setCurrentText(kind)

            def commit():
                n, u = count.value(), unit.currentText()
                self._set("keep", f"{n} {u.removesuffix('s') if n == 1 else u}")

            count.valueChanged.connect(lambda _: commit())
            unit.currentTextChanged.connect(lambda _: commit())
            row = QWidget()
            parts = QHBoxLayout(row)
            parts.setContentsMargins(0, 0, 0, 0)
            parts.addWidget(count)
            parts.addWidget(unit)
            parts.addStretch()
            self._add_row(form, "keep.for", row, count, unit)
        failed = QCheckBox(cls.config["keep_failed"].label)
        failed.setChecked(bool(config.get("keep_failed")))
        failed.toggled.connect(lambda checked: self._set("keep_failed", checked or None))
        form.addRow(failed)
        self._field_help(cls, "keep_failed", None, failed)
        return box

    # --- when a Schedule block runs ----------------------------------------------------------

    # Every few minutes or hours counts from when the scheduler service picks the schedule up (`every`); the
    # others are on the clock (cron lines).
    WHEN_KINDS = [("Every few minutes or hours", "every"), ("Every hour", "hourly"), ("Every day", "daily"),
                  ("Every weekday (Mon–Fri)", "weekdays"), ("Some days of the week", "weekly"),
                  ("Every month", "monthly"), ("Custom (a cron line)", "custom")]
    EVERY_CHOICES = ("1 minute", "2 minutes", "3 minutes", "4 minutes", "5 minutes", "6 minutes", "10 minutes",
                     "12 minutes", "15 minutes", "20 minutes", "30 minutes", "1 hour", "2 hours", "3 hours", "4 hours",
                     "6 hours", "8 hours", "12 hours")
    DEFAULT_PLANS = {"hourly": {"kind": "hourly", "minute": 0},
                     "daily": {"kind": "daily", "hour": 7, "minute": 0},
                     "weekdays": {"kind": "weekdays", "hour": 7, "minute": 0},
                     "weekly": {"kind": "weekly", "days": [1], "hour": 7, "minute": 0},
                     "monthly": {"kind": "monthly", "day": 1, "hour": 7, "minute": 0}}

    def _set_when(self, cron=None, every=None, at=None):
        """Repeating (cron or every) or one time (at): setting one clears the others, in one step."""
        if self.doc is None or self.block_id not in self.doc.blocks:
            return
        self._commit(lambda: self.doc.set_block_values(self.block_id, {"cron": cron, "every": every, "at": at}))

    def _when_box(self, config: dict) -> QGroupBox:
        """Repeating or one time; for repeating, how often (or a cron line); and the next runs."""
        box = QGroupBox("When")
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        cron, every, at = (str(config.get(k) or "") for k in ("cron", "every", "at"))
        mode = QComboBox()
        mode.addItem("Repeating", "cron")
        mode.addItem("One time", "at")
        mode.setCurrentIndex(1 if at and not (cron or every) else 0)
        self._add_row(form, "when.runs", mode)
        preview = WrongLabel()
        preview.setWordWrap(True)
        preview.setTextInteractionFlags(Qt.TextSelectableByMouse)

        def show_preview(timing: dict):
            from ..schedule import Trigger, describe_cron
            timing = {k: v for k, v in timing.items() if v}
            try:
                trigger = Trigger({"schedule": timing})
            except ValueError as e:
                preview.set_wrong(bool(timing))
                preview.setText("<span style='color: gray'>Not set yet: choose when it runs.</span>" if not timing
                                else f"<span>{html.escape(str(e))}</span>")
                return
            preview.set_wrong(False)
            if trigger.every:  # not on the clock: its times are known once the scheduler service has seen it
                n = trigger.timing.text
                preview.setText(f"<b>Every {html.escape(n.removeprefix('1 '))}</b><br>From when the scheduler "
                                f"service picks it up (when you save the flow): its first run is then, and the next "
                                f"ones every {html.escape(n)} after it.")
                return
            cron_text = timing.get("cron")
            upcoming, t = [], dt.datetime.now()
            while len(upcoming) < 3 and (t := trigger.next_after(t)) is not None:
                upcoming.append(t)
            words = describe_cron(cron_text) if cron_text else f"Once, on {trigger.timing.when:%A %d %B %Y at %H:%M}"
            preview.setText(f"<b>{html.escape(words)}</b><br>" + ("Next: " + ", ".join(
                f"{t:%a %d %b %H:%M}" for t in upcoming) if upcoming else "This time has passed."))

        def switch(_):
            if mode.currentData() == "at" and not at:
                soon = (dt.datetime.now() + dt.timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
                self._set_when(at=f"{soon:%Y-%m-%d %H:%M}")
            elif mode.currentData() == "cron" and not (cron or every):
                self._set_when()  # repeating, not chosen yet
            self.refresh()

        mode.activated.connect(switch)
        if mode.currentData() == "at":
            self._at_rows(form, at, show_preview)
        else:
            self._cron_rows(form, cron, every, show_preview)
        form.addRow(preview)
        show_preview({"at": at} if mode.currentData() == "at" else {"cron": cron, "every": every})
        return box

    def _at_rows(self, form, at: str, show_preview):
        from ..schedule import At

        edit = _DateTimeBox(calendarPopup=True)
        edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        try:
            when = At(at).when
        except ValueError:
            when = dt.datetime.now().replace(second=0, microsecond=0)
        edit.setDateTime(when)

        def commit():
            nonlocal when
            picked = edit.dateTime().toPython().replace(second=0, microsecond=0)
            if picked == when.replace(second=0, microsecond=0):  # not changed: kept as written (e.g. its seconds)
                return
            when = picked
            text = picked.strftime("%Y-%m-%d %H:%M")
            self._set_when(at=text)
            show_preview({"at": text})

        edit.editingFinished.connect(commit)
        edit.calendarWidget().clicked.connect(lambda _: commit())
        self._add_row(form, "when.at", edit)

    def _cron_rows(self, form, cron: str, every: str, show_preview):
        from ..schedule import DAY_WORDS, cron_plan, plan_cron

        plan = cron_plan(cron) if cron else None
        kind_box = QComboBox()
        if not (cron or every):
            kind_box.addItem("Choose…", "")
        for label, kind in self.WHEN_KINDS:
            kind_box.addItem(label, kind)
        custom = self._custom_when == (id(self.doc), self.block_id)
        current = "every" if every else "" if not cron else "custom" if custom or not plan else plan["kind"]
        kind_box.setCurrentIndex(kind_box.findData(current))
        self._add_row(form, "when.how_often", kind_box)

        def choose(_):
            kind = kind_box.currentData()
            self._custom_when = (id(self.doc), self.block_id) if kind == "custom" else None
            if kind == "custom":
                self._set_when(cron=cron or "0 7 * * MON-FRI")  # the line so far, to change as you like
            elif kind == "every":
                self._set_when(every="15 minutes")
            elif kind:
                self._set_when(cron=plan_cron(self.DEFAULT_PLANS[kind]))
            self.refresh()

        kind_box.activated.connect(choose)
        if not current:
            return
        if current == "every":
            box = QComboBox()
            box.addItems(self.EVERY_CHOICES)
            if box.findText(every) < 0:  # written in the file by hand
                box.addItem(every)
            box.setCurrentText(every)
            box.activated.connect(lambda _: (self._set_when(every=box.currentText()),
                                             show_preview({"every": box.currentText()})))
            self._add_row(form, "when.every", box)
            return
        if current == "custom":
            line = QLineEdit(cron)
            line.editingFinished.connect(lambda: (self._set_when(cron=line.text().strip() or None),
                                                  show_preview({"cron": line.text().strip()})))
            self._add_row(form, "when.cron", line)
            hint = QLabel("minute · hour · day · month · weekday")
            hint.setStyleSheet("color: gray;")
            form.addRow("", hint)
            return
        plan = dict(plan)

        def commit():
            text = plan_cron(plan)
            self._set_when(cron=text)
            show_preview({"cron": text})

        if current == "hourly":
            minute = QSpinBox(minimum=0, maximum=59, value=plan["minute"])
            minute.editingFinished.connect(lambda: (plan.update(minute=minute.value()), commit()))
            self._add_row(form, "when.minute", minute)
            return
        if current == "weekly":
            days = QWidget()
            row = QHBoxLayout(days)
            row.setContentsMargins(0, 0, 0, 0)
            for d in (1, 2, 3, 4, 5, 6, 0):
                box = QCheckBox(DAY_WORDS[d])
                box.setChecked(d in plan["days"])

                def toggled(checked, d=d, box=box):
                    chosen = (set(plan["days"]) | {d}) if checked else (set(plan["days"]) - {d})
                    if not chosen:  # at least one day
                        box.setChecked(True)
                        return
                    plan.update(days=sorted(chosen))
                    commit()

                box.toggled.connect(toggled)
                row.addWidget(box)
            self._add_row(form, "when.days", days, *days.findChildren(QCheckBox))
        if current == "monthly":
            day = QSpinBox(minimum=1, maximum=31, value=plan["day"])
            day.editingFinished.connect(lambda: (plan.update(day=day.value()), commit()))
            self._add_row(form, "when.day", day)
        time_edit = QTimeEdit(QTime(plan["hour"], plan["minute"]))
        time_edit.setDisplayFormat("HH:mm")
        time_edit.editingFinished.connect(lambda: (plan.update(hour=time_edit.time().hour(),
                                                               minute=time_edit.time().minute()), commit()))
        self._add_row(form, "when.time", time_edit)

    def _rename(self, new):
        old = self.block_id
        self.block_id = new
        try:
            self.doc.rename_block(old, new)
        except ValueError:
            self.block_id = old
            raise

    def _set_names(self, key, f, value):
        """A list of input or output names: renaming or removing one updates its connections too."""
        if self.doc is None or self.block_id not in self.doc.blocks:
            return
        old = self.doc.settings(self.block_id).get(key)
        old, new = (old if old is not None else f.default or []), (value if value is not None else f.default or [])
        if old == new:
            return self._set(key, value)
        f.coerce(new)  # a bad name is reported before anything changes
        outputs = f.reserved == RESERVED_OUTPUTS
        self._commit(lambda: self.doc.set_port_names(self.block_id, key, value, list(old), list(new), outputs))

    def _input_values_box(self, spec: dict) -> QGroupBox | None:
        """Input values: the typed value of each input hole that can take one (the same one the canvas shows in the
        block), to type or change; a hole a line comes into says where from. None: no hole can take one."""
        box = QGroupBox("Input values", objectName="inputValues")
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        sources, typed = self._sources(), spec.get("inputs") or {}
        for hole in block_ports(self.registry, spec)[0]:
            if takes_no_value(self.registry, spec, hole) is not None:
                continue
            if hole in sources:
                line = QLabel(("line from " if len(sources[hole]) == 1 else "lines from ") + ", ".join(sources[hole]))
                line.setStyleSheet("color: palette(placeholder-text);")
                form.addRow(hole, line)
                continue
            stored = typed.get(hole) if isinstance(typed.get(hole), dict) else {}
            field = QWidget()
            field.typing_of = self.doc.input_number(self.block_id, hole)
            row = QHBoxLayout(field)
            row.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(typed_text(stored.get("value")), placeholderText="no value: type one, or connect a line")
            kinds = QComboBox()
            kinds.addItems(P.TYPES)
            kinds.setCurrentText(stored.get("type", "text"))
            edit.editingFinished.connect(lambda h=hole, e=edit, k=kinds: self._set_typed(h, k.currentText(), e.text()))
            kinds.currentTextChanged.connect(lambda t, h=hole, e=edit: self._set_typed(h, t, e.text()))
            row.addWidget(edit, 1)
            row.addWidget(kinds)
            form.addRow(hole, field)
            self._help(form.labelForField(field), [edit, kinds], hole, *docs.row_card("inputs.value")[1:],
                       docs.row_href("inputs.value"))
        return box if form.rowCount() else None

    def _set_typed(self, hole: str, type_: str, text: str):
        """The value typed in the Input values row of `hole`, of the type shown there; an empty field: no value (but a
        value that is an empty text stays one)."""
        if self.doc is None or self.block_id not in self.doc.blocks:
            return
        stored = (self.doc.blocks[self.block_id].get("inputs") or {}).get(hole)
        empty_text = isinstance(stored, dict) and typed_text(stored.get("value")) == ""
        if text or empty_text:
            self._commit(lambda: set_typed_value(self.doc, self.block_id, hole, type_, text))
        else:
            self._commit(lambda: self.doc.set_block_value(self.block_id, hole, None, "inputs"))

    def _sources(self) -> dict[str, list[str]]:
        """{input: ["block.port", ...] connected into it, in edge order} of the block shown."""
        sources = {}
        for src, src_port, dst, dst_port in self.doc.edges():
            if dst == self.block_id:
                sources.setdefault(dst_port, []).append(f"{src}.{src_port}")
        return sources

    def _source_names_box(self, cls, key, f, value) -> QGroupBox:
        """A row for each output connected into the input f.port: where it comes from and its name, to change (left
        empty: its default again), each with the setting's card; while nothing is connected there, how to."""
        box = QGroupBox(setting_label(key, f))
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        sources = self._sources().get(f.port, [])
        names = f.in_effect(value if isinstance(value, dict) else {}, sources, self.doc.params)
        lines = self.doc.edges()
        numbers = dict(zip(lines, self.doc.numbers(None, "edges", len(lines))))
        for source in sources:
            edit = QLineEdit(str(names[source]))  # (a name written wrong by hand: Properties says so)
            edit.typing_of = numbers[*source.split("."), self.block_id, f.port]
            edit.editingFinished.connect(lambda source=source, edit=edit: self._set_source_name(key, f, source, edit))
            label = QLabel(f"from {source}")
            form.addRow(label, edit)
            self._field_help(cls, key, label, edit)
        note = QLabel("Write {{name}} in the Template where an input should go; flow parameters work the same way. An "
                      "empty Template shows every input in turn." if sources else
                      "Nothing is connected yet. Connect blocks (tables, charts, text…) to this block's data input; "
                      "each one is listed here with a name, at first its block's name.", wordWrap=True,
                      textFormat=Qt.PlainText)
        note.setStyleSheet("color: palette(placeholder-text);")
        form.addRow(note)
        return box

    def _set_source_name(self, key, f, source, edit):
        """The name typed in the Inputs row of `source`; left empty: its default again (as if it had none)."""
        if self.doc is None or self.block_id not in self.doc.blocks:
            return
        sources, params = self._sources().get(f.port, []), self.doc.params
        if source not in sources:
            return  # its line was removed while the row was being edited
        stored = (self.doc.blocks[self.block_id].get("config") or {}).get(key)
        # Every name shown is stored with it (a file written by hand may store none), so no other one changes.
        names = f.in_effect(stored if isinstance(stored, dict) else {}, sources, params)
        others = {s: n for s, n in names.items() if s != source}
        name = edit.text().strip() or f.in_effect(others, sources, params)[source]
        if name == names[source]:
            edit.setText(name)
            return  # (left as it was: nothing to save)
        names = {**names, source: name}
        try:
            f.coerce(names)  # a name it cannot take is told before anything changes
        except ValueError as e:
            self.refuse(f"{setting_label(key, f)}: {e}")
            return
        edit.setText(name)
        self._set(key, names)

    def _set(self, key, value, section="config"):
        if self.doc is None or self.block_id not in self.doc.blocks:
            return  # the block was deleted while its field was being edited
        self._commit(lambda: self.doc.set_block_value(self.block_id, key, value, section))
        cls = self.registry.get(self.doc.blocks[self.block_id].get("type"))
        if section == "config" and cls and any(key in f.only_if for f in cls.config.values()):
            self.refresh()  # the settings shown change with it
        elif cls:  # (at once, as the value changes)
            if self.worst is not None:
                self._say_worst_case(cls, self.doc.settings(self.block_id))
            if self.safe is not None:
                self._show_safe(cls)

    def _worst_case_label(self, cls, config: dict) -> QLabel:
        """The grey sentence under a Loop's, a Splitter's or a Merger's If one fails saying the worst case of try it
        again after the others (RL-7); hidden for any other choice and any other block."""
        self.worst = QLabel(wordWrap=True, textFormat=Qt.PlainText, styleSheet="color: palette(placeholder-text);")
        self._say_worst_case(cls, config)
        return self.worst

    def _say_worst_case(self, cls, config: dict):
        self.worst.setText(_worst_case(cls, config))
        self.worst.setVisible(bool(self.worst.text()))

    def _field_widget(self, key, f, value):
        default = f.default
        if isinstance(f, fields.Choice):
            w = QComboBox()
            w.addItems(f.options)
            w.setCurrentText(str(value if value is not None else default or f.options[0]))
            w.currentTextChanged.connect(lambda t: self._set(key, None if t == default else t))
            return w
        if isinstance(f, fields.Bool):
            w = QCheckBox()
            w.setChecked(bool(value if value is not None else default))
            w.toggled.connect(lambda checked: self._set(key, None if checked == default else checked))
            return w
        if isinstance(f, fields.Connection):
            return self._connection_widget(key, f, value)
        if isinstance(f, fields.KeyValues):
            return self._rows_widget(key, f, value)
        if isinstance(f, fields.List) and f.lines:  # one item per line (an item may hold commas)
            w = CodeEdit("\n".join(str(v) for v in value) if isinstance(value, list) else _to_text(value))
            w.setPlaceholderText("one per line")
            w.editing_finished.connect(lambda: self._set(key, [line.strip() for line in w.toPlainText().splitlines()
                                                               if line.strip()] or None))
            return w
        if isinstance(f, fields.Code):
            code = f.language in ("python", "sql")
            wrap = self.settings.value("wrap_code", False, type=bool)  # (as chosen in any code box)
            w = CodeEditor(_to_text(value), f.language, wrap) if code else CodeEdit(_to_text(value))
            mark(w, "code")
            w.setPlaceholderText(_to_text(default))
            w.setToolTip(_as_written(f.help))  # (the box's own: it may be under buttons)
            w.editing_finished.connect(lambda: self._set(key, w.toPlainText() or None))
            if f.language == "html":
                box = _with_html_buttons(w)
            else:
                box = QWidget()
                QVBoxLayout(box).setContentsMargins(0, 0, 0, 0)
                box.layout().addWidget(w)
            box.layout().addWidget(FindBar(w, self.toggles))  # Ctrl+F in the box: just under it
            if code:
                wrap_box = QCheckBox("Wrap lines", checked=wrap)
                self._row_help("wrap", None, wrap_box)
                wrap_box.toggled.connect(lambda on: (self.settings.setValue("wrap_code", on), w.set_wrap(on)))
                box.layout().addWidget(wrap_box)
            return box
        w = QLineEdit(_to_text(value))
        w.setPlaceholderText(_to_text(default))
        if isinstance(f, (fields.Names, fields.List)):
            w.setPlaceholderText(_to_text(default) or "comma, separated")
            convert = lambda t: None if not t.strip() else [x.strip() for x in t.split(",") if x.strip()]  # noqa: E731
        elif isinstance(f, fields.Int):  # (with placeholders: as typed, read as the block runs)
            convert = lambda t: t if has_placeholders(t) else int(t) if t.strip() else None  # noqa: E731
        elif isinstance(f, fields.Float):
            convert = lambda t: t if has_placeholders(t) else float(t) if t.strip() else None  # noqa: E731
        elif isinstance(f, fields.Text):
            convert = lambda t: t if t != "" else None  # noqa: E731
        elif isinstance(f, fields.Duration):  # (as written: 0, 30s, 10m, 2h)
            convert = lambda t: t.strip() or None  # noqa: E731
        else:  # a field type from a plugin: edit its value as YAML
            w.setText("" if value is None else yaml.safe_dump(value, default_flow_style=True).strip())
            convert = lambda t: yaml.safe_load(t) if t.strip() else None  # noqa: E731

        def commit():
            try:
                value = convert(w.text())
                # A value it cannot take (or an emptied box, if it refuses one) is told, naming this setting, before
                # anything changes.
                if value is not None or _refuses_empty(f, w):
                    f.coerce("" if value is None else value)
                if isinstance(f, fields.Names):
                    self._set_names(key, f, value)
                else:
                    self._set(key, value)
            except (ValueError, yaml.YAMLError) as e:  # (YAML: a plugin field type's value, not finished)
                self.refuse(f"{setting_label(key, f)}: {e}")

        w.editingFinished.connect(commit)
        if isinstance(f, fields.Path):
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            browse = QToolButton(text="…")
            browse.clicked.connect(lambda: self._browse(w, commit, f.files, setting_label(key, f)))
            row.addWidget(w)
            row.addWidget(browse)
            return box
        return w

    def _rows_widget(self, key, f, value):
        """A key/value table (fields.KeyValues): a row per key and value, ticked when it is sent (with f.files, ticked
        File when its value is a file's path), each cell changed where it is (double-click); a row goes when its key is
        emptied, when selected and Delete is pressed, or by right-click > Delete row: each change one undo step. Under
        it, a line to add a row: key=value (f.sep), then Enter; and a grey hint on changing and deleting rows."""
        rows = [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []  # (by hand: Properties says)
        table = _RowsTable(len(rows), 4 if f.files else 3)
        table.typing_rows = lambda: self.doc.numbers(self.block_id, key, table.rowCount())
        table.setHorizontalHeaderLabels(["", "Name", "Value"] + ["File"] * f.files)
        table.verticalHeader().hide()
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # (as tall as its rows, as wide as Properties)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)  # (the ticks)
        for column in (1, 2):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.Stretch)

        def tick(on: bool) -> QTableWidgetItem:
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)
            return item

        for r, row in enumerate(rows):
            table.setItem(r, 0, tick(row.get("on", True) is not False))
            table.setItem(r, 1, QTableWidgetItem(str(row.get("key", ""))))
            table.setItem(r, 2, QTableWidgetItem(str(row.get("value", ""))))
            if f.files:
                table.setItem(r, 3, tick(row.get("file") is True))
        table.setFixedHeight(table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
                             + sum(table.rowHeight(r) for r in range(len(rows))))

        def kept(gone=()) -> list:
            """The rows the table shows, but those numbered in `gone` and those whose name is emptied."""
            new = []
            for r in range(table.rowCount()):
                name = table.item(r, 1).text().strip()
                if name and r not in gone:
                    new.append({"key": name, "value": table.item(r, 2).text(),
                                **({} if table.item(r, 0).checkState() == Qt.Checked else {"on": False}),
                                **({"file": True} if f.files and table.item(r, 3).checkState() == Qt.Checked else {})})
            return new

        table.itemChanged.connect(lambda _: self._set_rows(key, kept()))
        delete = QAction("Delete row", table)  # the selected rows, with Delete (on a Mac's keyboard: Backspace)
        delete.setShortcuts([QKeySequence.Delete, QKeySequence(Qt.Key_Backspace)])
        delete.setShortcutContext(Qt.WidgetShortcut)  # (not in a cell being edited: there Delete deletes text)
        delete.triggered.connect(lambda: (gone := {i.row() for i in table.selectedIndexes()})
                                 and self._set_rows(key, kept(gone)))
        table.addAction(delete)

        def row_menu(row: int, where: QPoint):  # right-click a row > Delete row
            after = kept({row})  # (now: this table may be gone once the menu is chosen from)

            def show():  # (once the click is done: the menu is not shown from inside a table that may be built again)
                menu = QMenu()
                menu.addAction("Delete row")
                if menu.exec(where) is not None:
                    self._set_rows(key, after)

            QTimer.singleShot(0, self, show)

        table.row_menu = row_menu
        sep = f.sep.strip()
        add = QLineEdit(placeholderText=f"add a row: name{f.sep}value, then Enter")

        def added():
            name, _, text = add.text().partition(sep)
            if name.strip():
                self._set_rows(key, rows + [{"key": name.strip(), "value": text.strip()}])

        add.editingFinished.connect(added)
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(table)
        column.addWidget(add)
        hint = QLabel("Double-click a cell to change it. Delete removes the selected row.", wordWrap=True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        column.addWidget(hint)
        return box

    def _set_rows(self, key, rows: list):
        """A key/value table's rows changed: saved, and Properties shown again (e.g. an API Request's URL shows its
        Params)."""
        self._set(key, rows or None)
        self.refresh()

    def _url_widget(self, config: dict) -> QLineEdit:
        """An API Request's URL with its ticked Params as its query, kept in step: a query typed in it becomes its
        Params (each ticked; those not ticked stay), the URL being what is before its ?."""
        shown = shown_url(config.get("url"), config.get("params"))
        edit = QLineEdit(shown, placeholderText="relative to the connection's base URL, e.g. /orders/{{id}}, or whole"
                         if config.get("connection") else "e.g. https://api.example.com/v1/orders")

        def commit():
            if self.doc is None or self.block_id not in self.doc.blocks or edit.text().strip() == shown:
                return  # (left as it was: nothing to save)
            url, params = url_and_params(edit.text().strip(), (self.doc.blocks[self.block_id].get("config") or {})
                                         .get("params"))
            self._commit(lambda: self.doc.set_block_values(self.block_id, {"url": url or None,
                                                                           "params": params or None}))
            self.refresh()

        edit.editingFinished.connect(commit)
        return edit

    def _curl_box(self) -> QGroupBox:
        """Import from cURL, at the top of an API Request's Properties: a curl command pasted into its code box, then
        Fill in fills the block's request from it (_fill_from_curl)."""
        box = QGroupBox("Import from cURL")
        column = QVBoxLayout(box)
        hint = QLabel("Paste a curl command, as an API's documentation or a browser's Copy as cURL writes it (bash or "
                      "Windows cmd), then Fill in: it fills this block's request, keeping a -u password, a Bearer "
                      "token and each header named like a secret (e.g. X-API-Key) as stored secrets.", wordWrap=True,
                      textFormat=Qt.PlainText)
        hint.setStyleSheet("color: palette(placeholder-text);")
        command = CodeEditor("", "curl", True)
        mark(command, "code")
        command.setPlaceholderText("curl https://api.example.com/v1/orders -H 'Accept: application/json'")
        fill = QPushButton("Fill in")
        fill.clicked.connect(lambda: self._fill_from_curl(command.toPlainText()))
        column.addWidget(hint)
        column.addWidget(command)
        column.addWidget(fill, 0, Qt.AlignLeft)
        return box

    def _fill_from_curl(self, text: str):
        """Fill in: the block's request replaced by the one the curl command sends (once you approve, if it has one),
        its secrets stored as stored secrets under the names you give, in one step for Undo; then it says what it filled
        and what it could not use. Text that is not a curl command changes nothing, saying why."""
        window, block, title = self.window(), self.block_id, "Import from cURL"
        try:
            found = from_curl(text)
        except ValueError as e:
            QMessageBox.warning(window, title, str(e))
            return
        cls, config = self.registry.get(API_REQUEST), self.doc.blocks[block].get("config") or {}
        replaced = [setting_label(k, cls.config[k]) for k in REQUEST
                    if applies(cls, k, config) and config.get(k) not in (None, "", [], cls.config[k].default)]
        if replaced:
            ask = QMessageBox(QMessageBox.Question, title, f"The request of {block} is filled in already. Fill in "
                              f"replaces its {', '.join(replaced)} with what the curl command sends (what the command "
                              "does not give is left empty).", parent=window)
            approve = ask.addButton("Approve", QMessageBox.AcceptRole)
            ask.addButton(QMessageBox.Cancel)
            ask.exec()
            if ask.clickedButton() is not approve:
                return
        names = []
        for what, value, suggested, _ in found.secrets:
            name = self._secret_name(window, what, value, suggested, names)
            if name is None:
                return  # (nothing stored, nothing changed)
            names.append(name)
        try:
            if names:
                credentials.store(self.home.root, {name: value for (_, value, *_), name in zip(found.secrets, names)})
        except (credentials.CredentialError, OSError) as e:  # (the store, or the list of cards: put back as it was)
            QMessageBox.warning(window, title, f"{e}\n\nNothing is stored and the block is as it was.")
            return
        for (*_, row), name in zip(found.secrets, names):
            if row is None:
                found.config["secret"] = name
            else:
                found.config["headers"][row]["value"] = SECRET_PREFIX + name
        self.doc.set_block_values(block, found.config, {"timeout": found.timeout} if found.timeout else None)
        said = ["Filled in from the curl command:", *found.filled]
        if names:
            said.append("Stored as stored secrets, never written in the flow: "
                        + ", ".join(f"{what} as {name}" for (what, *_), name in zip(found.secrets, names)))
        if found.unused:
            said += ["", "Not used (Fill in does not read it, or the block has no setting for it):", *found.unused]
        QMessageBox.information(window, title, "\n".join(said))

    def _secret_name(self, window, what: str, value: str, suggested: str, taken: list) -> str | None:
        """The name to store a secret of a curl command under, asked with `suggested` (or, if a stored secret holds
        another value under it, suggested_2, ...) filled in; None: cancelled. A name typed twice is asked again."""
        name, n = suggested, 1
        while name in taken or self._stored(name) not in (None, value):
            n += 1
            name = f"{suggested}_{n}"
        while True:
            name, ok = QInputDialog.getText(
                window, "Import from cURL", f"{what[0].upper()}{what[1:]} goes into a stored secret, never into the "
                "flow. Store it as CARD.key (a card and its key, each of letters, digits, _ and -; a value stored "
                "there is replaced):", QLineEdit.Normal, name)
            if not ok:
                return None
            name = name.strip()
            if re.fullmatch(r"[\w-]+\.[\w-]+", name) and name not in taken:
                return name

    def _stored(self, name: str) -> str | None:
        """The stored secret `name`, None if there is none."""
        try:
            return self.home.get_secret(name)
        except (KeyError, OSError):
            return None

    def _api_note(self, key: str, config: dict) -> str:
        """Under an API Request's API Connection, what that connection gives it (shown here, changed there); under its
        Body, with its body input connected, that the body comes from that input."""
        if key == "connection" and config.get("connection"):
            return connection_note(self.home, config["connection"], config.get("headers"))
        if key == "body" and self._sources().get("body"):
            return (f"The body comes from the body input ({', '.join(self._sources()['body'])}): a dict or list is "
                    "sent as JSON, a table as JSON records, text as it is.")
        return ""

    def _connection_widget(self, key, f, value):
        """The list of the connections of the type the setting takes, with buttons to edit one or create one."""
        here = isinstance(f, fields.Server)
        none = "This computer" if here else "" if f.required else "none"
        combo = ConnectionList(self.home, f.kind, value, none, here)
        combo.activated.connect(lambda _: self._set(key, combo.currentData() or None))
        edit_button, new_button = QToolButton(text="Edit…"), QToolButton(text="New…")
        edit_button.setEnabled(bool(value))
        edit_button.clicked.connect(lambda: self._open_connections(key, select=combo.currentData()))
        new_button.clicked.connect(lambda: self._open_connections(key, new_kind=f.kind))
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(combo, 1)
        row.addWidget(edit_button)
        row.addWidget(new_button)
        return box

    def _open_connections(self, key, select=None, new_kind=None):
        from .dialogs import ConnectionsDialog, open_dialog

        dialog = open_dialog(self.window(), ConnectionsDialog, self.home, select=select, new_kind=new_kind)
        if dialog and new_kind and dialog.created in dialog.conns:
            self._set(key, dialog.created)  # use the connection just created
        self.refresh()

    def _browse(self, line_edit, commit, files, name):
        # The title says which field it is for: to you, and to Undo in Qt's own window (field_undo._place).
        path, chosen = QFileDialog.getSaveFileName(self, f"{name}: choose a file", line_edit.text(), ";;".join(files),
                                                   options=QFileDialog.DontConfirmOverwrite)
        if path:
            extension = re.search(r"\(\*(\.\w+)\)", chosen)
            if extension and not Path(path).suffix:  # a name typed without one gets the chosen kind's
                path += extension.group(1)
            line_edit.setText(path)
            commit()

    def _retry_box(self, spec, cls):
        retry = dict(spec.get("retry") or {})
        box = QGroupBox("Retry and timeout")
        form = QFormLayout(box)
        policy = QComboBox()
        policy.addItems(["none", "fixed", "exponential"])
        policy.setCurrentText(retry.get("policy", "none"))
        self._add_row(form, "retry.policy", policy)
        shown = {"fixed": ["max_attempts", "delay"],
                 "exponential": ["max_attempts", "initial", "factor", "max_delay", "jitter"]}.get(retry.get("policy", "none"), [])
        placeholders = {"max_attempts": "3", "delay": "e.g. 30s", "initial": "e.g. 30s", "factor": "2",
                        "max_delay": "e.g. 10m", "jitter": "0 to 1"}
        edits = {}
        for key in shown:
            edits[key] = QLineEdit(_to_text(retry.get(key)), placeholderText=placeholders[key])
            self._add_row(form, f"retry.{key}", edits[key])
        timeout = QLineEdit(_to_text(spec.get("timeout")), placeholderText=(  # (API Request's own limit: S9)
            "60 s without an answer, e.g. 5m" if cls.type_id == API_REQUEST else "none, e.g. 20m"))
        self._add_row(form, "timeout", timeout)
        # (only on a block that may change something outside with some settings; one whose steps are counted, as Copy,
        # Move and Delete Files, never may have happened)
        if cls.changes_outside.__func__ is not Block.changes_outside.__func__ and not cls.counts_steps:
            self.safe = QCheckBox(docs.ROWS["safe_to_repeat"][0], checked=bool(spec.get("safe_to_repeat")))
            self.safe.toggled.connect(lambda on: self._set("safe_to_repeat", on or None, section=None))
            form.addRow(self.safe)
            self._row_help("safe_to_repeat", None, self.safe)
            self._show_safe(cls)

        def commit_retry():
            data = {"policy": policy.currentText()}
            for key, edit in edits.items():
                text = edit.text().strip()
                if text:
                    data[key] = float(text) if key in ("factor", "jitter") else int(text) if key == "max_attempts" else text
            Retry.parse(data)  # raises ValueError with a readable message
            self._set("retry", None if data == {"policy": "none"} else data, section=None)

        def commit_policy():
            self._commit(lambda: self.doc.set_block_value(
                self.block_id, "retry", None if policy.currentText() == "none" else {"policy": policy.currentText()}, None))
            self.refresh()

        def commit_timeout():
            text = timeout.text().strip()
            if text:
                parse_duration(text)
            self._set("timeout", text or None, section=None)

        policy.currentTextChanged.connect(lambda _: commit_policy())
        for edit in edits.values():
            edit.editingFinished.connect(lambda: self._commit(commit_retry))
        timeout.editingFinished.connect(lambda: self._commit(commit_timeout))
        return box

    def _show_safe(self, cls):
        """Show the Safe to repeat box only while its block's try may already have happened (RL-14): while it may
        change something outside as it is set now (API Request: by its method; Run Query: by its SQL)."""
        config = {**{key: f.default for key, f in cls.config.items()}, **self.doc.settings(self.block_id)}
        self.safe.setVisible(cls.changes_outside(config))

    def _note_form(self, layout):
        """A text (its text, style, emphasis and font) or a shape (its heads, colour, thickness and dashes)."""
        note = self.doc.notes[self.note_id]
        look, _ = read_note(note)
        title, what = {"text": ("Text", "for titles and remarks"), "arrow": ("Arrow", "to point at something"),
                       "box": ("Box", "to go around some blocks")}[look["kind"]]
        layout.addWidget(QLabel(f"<b>{title}</b><br><span style='color: gray'>on the canvas, {what}; "
                                "it does not run</span>"))
        self.error = WrongLabel(wordWrap=True, textFormat=Qt.PlainText)
        self._show_wrong_note()
        layout.addWidget(self.error)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        if look["kind"] == "text":
            self._text_rows(form, note, look)
        else:
            self._shape_rows(form, look)
        layout.addLayout(form)

    def _shape_rows(self, form: QFormLayout, look: dict):
        """The look of an arrow or a Box (as read_note gives it). What is as it comes is not in the flow file."""
        usual = {key: spec.default for key, spec in NOTE_KEYS[look["kind"]].items()}
        if look["kind"] == "arrow":
            heads = QComboBox()
            for title, value in (("One end", "one"), ("Both ends", "both"), ("None (a line)", "none")):
                heads.addItem(title, value)
            heads.setCurrentIndex(heads.findData(look["heads"]))
            heads.activated.connect(lambda _: self._set_note(
                "heads", None if heads.currentData() == usual["heads"] else heads.currentData()))
            self._add_row(form, "shape.heads", heads)
        names = {colour: name for group in COLOURS.values() for name, colour in group.items()}
        colour = look["color"]
        self._add_row(form, "shape.color", colour_button(
            names.get(colour.lower(), colour) if colour else "As the texts", colour,
            lambda value: (self._set_note("color", value), self.refresh()), name="Colour", none="as the texts"))
        thickness = QSpinBox(minimum=THICKNESS[0], maximum=THICKNESS[1], suffix=" px", value=look["thickness"])
        # A change only (leaving the field is not one).
        thickness.editingFinished.connect(lambda: self._set_thickness(thickness.value(), usual["thickness"]))
        self._add_row(form, "shape.thickness", thickness)
        dashed = QCheckBox("Dashed", checked=bool(look["dashed"]))
        dashed.toggled.connect(lambda on: self._set_note("dashed", on))
        form.addRow("", dashed)
        self._row_help("shape.dashed", None, dashed)

    def _set_thickness(self, value: int, usual: int):
        if self.doc is not None and self.note_id in self.doc.notes and (
                value != read_note(self.doc.notes[self.note_id])[0]["thickness"]):
            self._set_note("thickness", None if value == usual else value)

    def _text_rows(self, form: QFormLayout, note: dict, look: dict):
        """A text's own: `note` as the flow file has it, `look` with its wrong place and sizes left out (read_note)."""
        text = CodeEdit(str(note.get("text", "")))
        text.setFont(QApplication.font())
        text.editing_finished.connect(lambda: text.toPlainText().strip() and self._set_note("text", text.toPlainText()))
        self._add_row(form, "text.text", text)
        style = QComboBox()
        for name in ("title", "heading", "normal", "small"):
            style.addItem(name.capitalize(), name)
        style.setCurrentIndex(style.findData(note.get("style") or "normal"))
        # A style sets its size: a size you chose (or dragged) gives way to it.
        style.activated.connect(lambda _: (self._set_note_values(
            {"style": None if style.currentData() == "normal" else style.currentData(), "size": None}),
            self.refresh()))
        self._add_row(form, "text.style", style)
        style_size = float(NOTE_STYLES.get(note.get("style") or "normal", 11))
        current = float(look["size"] or style_size)
        size = QDoubleSpinBox(minimum=NOTE_SIZES[0], maximum=NOTE_SIZES[1], decimals=1, suffix=" pt")
        size.setValue(current)
        # A change only (leaving the field is not one); the style's own size means no size of its own.
        size.editingFinished.connect(lambda: size.value() != current and self._set_note(
            "size", None if size.value() == style_size else size.value()))
        self._add_row(form, "text.size", size)
        for key in ("bold", "italic", "underline"):
            box = QCheckBox(key.capitalize())
            box.setChecked(bool(note.get(key)))
            box.toggled.connect(lambda checked, k=key: self._set_note(k, checked))
            form.addRow("", box)
            self._row_help(f"text.{key}", None, box)
        font = QComboBox()
        font.addItem("(the usual font)", "")
        for family in QFontDatabase.families():  # the fonts installed on this computer
            font.addItem(family, family)
        font.setCurrentIndex(max(font.findData(note.get("font") or ""), 0))
        font.activated.connect(lambda _: self._set_note("font", font.currentData() or None))
        self._add_row(form, "text.font", font)

    def _set_note(self, key, value):
        self._set_note_values({key: value})

    def _set_note_values(self, values: dict):
        if self.doc is None or self.note_id not in self.doc.notes:
            return
        self._commit(lambda: self.doc.set_note_values(self.note_id, values))
        self._show_wrong_note()

    def _show_wrong_note(self):
        """In red: what is written wrongly in the flow file for the text or the shape shown."""
        _, wrong = read_note(self.doc.notes[self.note_id])
        self.error.setText("\n".join(wrong))
        self.error.setVisible(bool(wrong))

    def _show_problems(self):
        spec = self.doc.blocks.get(self.block_id)
        cls = spec and self.registry.get(spec.get("type"))
        if not cls:
            return
        try:
            config = block_config(cls, BlockSpec(id=self.block_id, type=cls.type_id,
                                                 config=dict(spec.get("config") or {})))
        except ValueError as e:
            self.error.setText(str(e))
            self.error.show()
            return
        supplied = {**{hole: ["typed value"] for hole in spec.get("inputs") or {}}, **self._sources()}  # (as Validate)
        problems = cls.problems(config, supplied, set(self.doc.params))
        loops = [c for c in self.doc.containers(self.block_id) if self.doc.blocks[c].get("type") == LOOP]
        if loops:
            problems = [*problems, *cls.loop_problems(config, loops[0])]
        self.error.setText("\n".join(problems))
        self.error.setVisible(bool(problems))


# --- Parameters -------------------------------------------------------------------

def _param_row(name, spec) -> tuple[str, str, str, str]:
    """A parameter written right in the flow, as its row of the Parameters panel has it."""
    return (str(name), spec.get("type", "text"), "expression" if "expr" in spec else "value",
            _to_text(spec.get("expr", spec.get("value"))))


class ParametersPanel(QWidget):
    """The flow's parameters with a live preview of their values on a chosen day. What its file holds for one written
    wrongly is shown as it is and kept, with why it is wrong, on which line, and how to write it."""

    COLUMNS = ["Name", "Type", "Kind", "Value", "Preview"]

    def __init__(self, home):
        super().__init__()
        self.home, self.doc, self._committing = home, None, False
        self._written: list[tuple] = []  # each row's (name, spec) as the flow holds it
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Preview as of"))
        self.as_of = QDateEdit(QDate.currentDate(), calendarPopup=True)
        self.as_of.setDisplayFormat("ddd yyyy-MM-dd")
        top.addWidget(self.as_of)
        top.addStretch()
        self.add_button, self.remove_button = add, remove = QPushButton("Add"), QPushButton("Remove")
        top.addWidget(add)
        top.addWidget(remove)
        layout.addLayout(top)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.typing_rows = lambda: self.doc.numbers(None, "params", self.table.rowCount())
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        header = self.table.horizontalHeader()
        for col in (0, 1, 2, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table)
        self.error = WrongLabel(textFormat=Qt.PlainText)  # (to copy its example from)
        self.error.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: palette(placeholder-text);")
        layout.addWidget(self.note)
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        self.as_of.dateChanged.connect(lambda _: self._preview())
        self.table.itemChanged.connect(lambda _: self._commit())

    def show_doc(self, doc):
        self.doc = self.typing_of = doc
        self.refresh()

    def on_doc_changed(self):
        if not self._committing:
            self.refresh()

    def refresh(self):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self._written = list(self.doc.params.items()) if self.doc else []
        for name, spec in self._written:
            if P.wrong_spec(spec):
                self._insert_wrong(name, spec)
            else:
                self._insert(*_param_row(name, spec))
        self.table.blockSignals(False)
        whole = self.doc is not None and self.doc.params is not self.doc.data["params"]
        for button in (self.add_button, self.remove_button):
            button.setEnabled(not whole)
            button.setToolTip("Off, so that nothing the file holds under params: is lost: see below" if whole else "")
        self._preview()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:  # (e.g. the theme changed: the Preview's red)
            self.table.blockSignals(True)
            for cell in (self.table.item(r, 4) for r in range(self.table.rowCount())):
                if cell.foreground().color().name() in WRONG:
                    cell.setForeground(QColor(WRONG[is_dark()]))
            self.table.blockSignals(False)

    def _insert_wrong(self, name, spec):
        """The row of a parameter written wrongly in the flow's file: what is there, not to change here."""
        row = self.table.rowCount()
        self.table.insertRow(row)
        held = "" if spec is None else P.written(spec)
        for col, text in enumerate((str(name), "", "", held, "written wrongly: see below")):
            item = QTableWidgetItem(text)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            item.setToolTip(text)
            self.table.setItem(row, col, item)
        self.table.item(row, 3).setFont(MONO)
        self.table.item(row, 4).setForeground(QColor(WRONG[is_dark()]))

    def _insert(self, name, type_, kind, value):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        types = QComboBox()
        types.addItems(P.TYPES)
        types.setCurrentText(type_)
        kinds = QComboBox()
        kinds.addItems(["value", "expression"])
        kinds.setCurrentText(kind)
        self.table.setCellWidget(row, 1, types)
        self.table.setCellWidget(row, 2, kinds)
        item = QTableWidgetItem(value)
        item.setFont(MONO)
        item.setToolTip(value)
        self.table.setItem(row, 3, item)
        preview = QTableWidgetItem("")
        preview.setFlags(Qt.ItemIsEnabled)
        preview.setFont(MONO)
        self.table.setItem(row, 4, preview)
        types.currentTextChanged.connect(lambda _: self._commit())
        kinds.currentTextChanged.connect(lambda _: self._commit())

    def _add(self):
        names = {self.table.item(r, 0).text() for r in range(self.table.rowCount())}
        n = 1
        while f"param{n}" in names:
            n += 1
        self._written.append((f"param{n}", {"type": "text", "value": ""}))
        self.table.blockSignals(True)
        self._insert(*_param_row(*self._written[-1]))
        self.table.blockSignals(False)
        self._commit()

    def _remove(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            del self._written[row]
            self._commit()

    def _row(self, r: int) -> tuple[str, str, str, str]:
        """Row `r` as _param_row; one written wrongly: its name and what is there, with no type or kind."""
        boxes = [self.table.cellWidget(r, col) for col in (1, 2)]
        return (self.table.item(r, 0).text().strip(), *(box.currentText() if box else "" for box in boxes),
                self.table.item(r, 3).text())

    def _commit(self):
        if self.doc is None:
            return
        # A name that is not allowed is kept, flagged (as the runner flags it), for you to put right. The name of
        # another parameter is refused: the one renamed keeps its name (the rows are the flow's params, in order).
        # A row left as it was keeps what the flow holds for it as it is written there, right or wrong.
        params, problems = {}, []
        rows = [self._row(r) for r in range(self.table.rowCount())]
        names = [name for name, *_ in rows]
        for r, (name, type_, kind, value) in enumerate(rows):
            before, spec = self._written[r]
            if names.count(name) > 1 and name != str(before):
                problems.append(f"'{name}' is the name of another parameter")
                name = names[r] = str(before)
                self.table.blockSignals(True)
                self.table.item(r, 0).setText(name)
                self.table.blockSignals(False)
            if P.wrong_spec(spec) or (name, type_, kind, value) == _param_row(before, spec):
                params[before] = spec
            else:
                params[name] = {"type": type_, ("expr" if kind == "expression" else "value"): value}
        self._written = list(params.items())
        self._committing = True
        try:
            self.doc.set_params(params)
        finally:
            self._committing = False
        self.refused = "  ".join(problems)
        self._preview(problems)

    def _preview(self, problems=()):
        if self.doc is None:
            self.note.setText("")
            self._show_wrong([])
            return
        day = self.as_of.date().toPython()
        now = dt.datetime.combine(day, dt.datetime.now().time())
        cal_name = self.doc.data.get("calendar") or self._setting("calendar")
        values, notes = {}, [*problems, *(f"'{name}' is not a valid, unique name (letters, digits and _)"
                                          for name, _ in self._written if not IDENTIFIER.match(str(name)))]
        try:
            calendar = load_calendar(cal_name, self.home.calendars_dir)
            funcs = functions(now, calendar, lambda n: load_calendar(n, self.home.calendars_dir))
        except Exception as e:
            funcs, notes = None, notes + [f"calendar: {e}"]
        self._show_wrong(self._written_wrongly(funcs))
        self.table.blockSignals(True)
        for r, (name, spec) in enumerate(self._written):
            if P.wrong_spec(spec):
                continue  # (its row says so)
            cell = self.table.item(r, 4)
            try:
                raw = P.evaluate(spec["expr"], {**(funcs or {}), **values}) if "expr" in spec else spec["value"]
                values[name] = P.coerce(spec["type"], raw)
                text = _to_text(values[name])
                if isinstance(values[name], dt.date):
                    text += values[name].strftime(" (%a)")
                cell.setText(text)
                cell.setForeground(QColor(STATUS_COLORS["success"]))
            except Exception as e:
                cell.setText(str(e))
                cell.setForeground(QColor(WRONG[is_dark()]))
        self.table.blockSignals(False)
        notes.append(f"Calendar: {cal_name or 'weekends only'}. Business-day functions skip its weekends and holidays.")
        self.note.setText("\n".join(notes))

    def _written_wrongly(self, funcs: dict | None) -> list[str]:
        """What is written wrongly under the file's `params:`, as Validate says it. Of what is typed here, the note and
        the previews say what is wrong. `funcs`: what its expressions can use (None: the calendar cannot be read)."""
        written, text = self.doc.data["params"], self.doc.text
        right, wrong = read_params(written, text)
        if WHOLE in wrong:
            return [f"{wrong[WHOLE]}\n\nAdd and Remove are off, so that nothing the file holds there is lost: correct "
                    "the file, then close this flow and open it again."]
        found = [why for name, why in wrong.items() if P.wrong_spec(written[name]) or param_line(written, name, text)]
        try:
            if not wrong and funcs is not None:
                check_params(right, funcs, text)
        except P.ParamError as e:
            found += [str(e)] if param_line(written, e.name, text) else []
        return found

    def _show_wrong(self, problems: list[str]):
        self.error.setText("\n".join(problems))
        self.error.setVisible(bool(problems))

    def _setting(self, key):
        try:
            return self.home.settings()[key]
        except ValueError:
            return None


# --- Flow settings ----------------------------------------------------------------

class FlowSettingsPanel(QWidget):
    """Name, calendar and time zone of the flow, and what happens when scheduled runs overlap."""

    def __init__(self, home):
        super().__init__()
        self.home, self.doc = home, None
        layout = QVBoxLayout(self)
        self.form = QFormLayout()
        self.name = QLineEdit()
        self.description = QLineEdit()
        self.calendar = QComboBox(editable=True)
        self.calendar.lineEdit().setPlaceholderText("default from settings")
        self.timezone = QLineEdit(placeholderText="machine local, e.g. Europe/Madrid")
        self.overlap = QComboBox()
        for value, label in (("skip", "skip the new run"), ("queue", "run it after the current one"),
                             ("allow", "run both at the same time")):
            self.overlap.addItem(label, value)
        self.form.addRow("Name", self.name)
        self.form.addRow("Description", self.description)
        self.form.addRow("Calendar", self.calendar)
        self.form.addRow("Time zone", self.timezone)
        self.form.addRow("If a scheduled run starts while the last one is still going", self.overlap)
        layout.addLayout(self.form)
        self.schedule = WrongLabel()
        self.schedule.setWordWrap(True)
        layout.addWidget(self.schedule)
        layout.addStretch()
        self.name.editingFinished.connect(lambda: self._set("name", self.name.text().strip()))
        self.description.editingFinished.connect(lambda: self._set("description", self.description.text().strip()))
        self.calendar.lineEdit().editingFinished.connect(lambda: self._set("calendar", self.calendar.currentText().strip()))
        self.calendar.activated.connect(lambda _: self._set("calendar", self.calendar.currentText().strip()))
        self.timezone.editingFinished.connect(lambda: self._set("timezone", self.timezone.text().strip()))
        self.overlap.activated.connect(lambda _: self._set("overlap", None if self.overlap.currentData() == "skip"
                                                           else self.overlap.currentData()))

    def _set(self, key, value):
        if self.doc is not None:
            self.doc.set_flow_value(key, value)

    def show_doc(self, doc):
        self.doc = self.typing_of = doc
        self.refresh()

    def _show_schedule(self):
        if self.doc is None:
            self.schedule.setText("")
            return
        triggers, problems = schedules_of(self.doc.data)
        now = dt.datetime.now()
        upcoming = [t for t in (tr.next_after(now, start) for tr, start in
                                zip(triggers, counted_from(self.home, self.doc.path, triggers))) if t]
        self.schedule.set_wrong(bool(problems))
        if problems:
            text = f"<span>{html.escape('; '.join(problems))}</span>"
        elif upcoming:
            text = (f"Next scheduled run: <b>{min(upcoming):%a %Y-%m-%d %H:%M:%S}</b> (when the scheduler is on). "
                    "Change it in the Schedule block.")
        elif any(tr.every for tr in triggers):
            text = ("Its schedule starts when the scheduler service picks it up (when you save the flow): its first "
                    "run is then. Change it in the Schedule block.")
        else:
            text = ("This flow runs only when you press Run. To run it by itself at set times, add a "
                    "<b>Schedule</b> block (in Start) and connect it to the first block.")
        self.schedule.setText(text)

    def refresh(self):
        data = self.doc.data if self.doc is not None else {}
        self.name.setText(data.get("name") or "")
        self.description.setText(data.get("description") or "")
        self.calendar.clear()
        names = [""] + sorted(p.stem for p in self.home.calendars_dir.glob("*.yaml")) + ["US", "GB", "NYSE"]
        self.calendar.addItems(list(dict.fromkeys(names)))
        self.calendar.setCurrentText(data.get("calendar") or "")
        self.timezone.setText(data.get("timezone") or "")
        self.overlap.setCurrentIndex(max(self.overlap.findData(data.get("overlap") or "skip"), 0))
        self._show_schedule()


# --- Find (Ctrl+F) ------------------------------------------------------------------

# The highlight behind every match and behind the current one, on a light and on a dark background (as in JetBrains'
# light and dark themes): the text reads on each.
FOUND, CURRENT = ("#ffe58f", "#32593d"), ("#a6d2ff", "#214283")


class FindToggles(QObject):
    """The ".*" (regular expressions) and "Aa" (match case) toggles of a window's find bars: shared by all of them,
    regular expressions on and match case off as the editor starts, kept while it runs (never saved)."""

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self.regex = QAction(".*", self, checkable=True, toolTip="Regular expressions: on, what you type is a pattern "
                             "(e.g. error|failed, \\d+ s); off, it is found as typed")
        self.regex.setChecked(True)
        self.case = QAction("Aa", self, checkable=True, toolTip="Match case: on, only the case typed; off, any case")


def find_pattern(text: str, toggles: FindToggles) -> tuple[re.Pattern | None, str]:
    """What finding `text` looks for, as the toggles say (None: nothing typed, or not a valid pattern), and why it is
    not a valid pattern ("" if it is)."""
    if not text:
        return None, ""
    try:
        return re.compile(text if toggles.regex.isChecked() else re.escape(text),
                          re.MULTILINE | (0 if toggles.case.isChecked() else re.IGNORECASE)), ""
    except (re.error, OverflowError) as e:  # (a repeat count too large is an OverflowError)
        return None, f"Not a valid regular expression: {e}"


class FindBar(QWidget):
    """Ctrl+F (Cmd+F on macOS) in `view`: the Log, a code box, Data preview's table or text, or Run history. Left to
    right: the search field, the count ("3/12": the current match of all), previous and next (also Shift+Enter and
    Enter), the window's two toggles, and close (also Esc). Every match is highlighted, the current one more strongly;
    going to one shows it (in a table, selected). It never changes what it searches in. `headers`: a table's column
    headers are searched too."""

    def __init__(self, view: QWidget, toggles: FindToggles, headers: bool = False):
        super().__init__()
        self.view, self.toggles, self.headers = view, toggles, headers
        self.table = isinstance(view, QAbstractItemView)
        self.matches, self.at, self.origin, self.problem = [], -1, (-1, -1), ""
        self.marked = {}  # a table's matches: (row, column) -> whether it is the current one (a header's row: -1)
        # Its own tooltip, else its field's and count's would be the one around it (e.g. a code setting's help).
        self.setToolTip("Enter: next match, Shift+Enter: previous, Esc: close")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 2, 4, 2)
        self.field = QLineEdit(placeholderText="Find")
        self.count = QLabel()
        row.addWidget(self.field, 1)
        row.addWidget(self.count)
        for arrow, tip, by in ((Qt.UpArrow, "Previous match (Shift+Enter)", -1), (Qt.DownArrow, "Next match (Enter)", 1)):
            button = QToolButton(arrowType=arrow, toolTip=tip, autoRaise=True)
            button.clicked.connect(lambda _=False, by=by: self.step(by))
            row.addWidget(button)
        for action in (toggles.regex, toggles.case):
            button = QToolButton(autoRaise=True)
            button.setDefaultAction(action)  # (its text, tooltip and state: the same in every find bar)
            row.addWidget(button)
            action.toggled.connect(self._toggled)
        close = QToolButton(text="×", toolTip="Close (Esc)", autoRaise=True)
        close.clicked.connect(self.close_bar)
        row.addWidget(close)
        self.field.textChanged.connect(lambda: self._search())
        self._again = QTimer(self, singleShot=True, interval=0)  # (the lines a run printed at once: one search)
        self._again.timeout.connect(self._search_again)
        self.hide()
        QShortcut(QKeySequence.Find, view, self.open).setContext(Qt.WidgetShortcut)  # only with the focus in the view
        view.installEventFilter(self)
        if self.table:
            view.setItemDelegate(_FoundCells(self))
            if headers:
                view.setHorizontalHeader(_FoundHeader(self))
        else:
            view.document().contentsChanged.connect(self.refresh)
            for signal in (view.verticalScrollBar().valueChanged, view.verticalScrollBar().rangeChanged):
                signal.connect(self._scrolled)  # other lines in view: theirs highlighted

    def open(self):
        """Show the bar, the focus in its field, with the text selected in the view (on one line) put in it."""
        if self.table:
            index = self.view.currentIndex()
            self.origin = (index.row(), index.column()) if index.isValid() else (-1, -1)
        else:
            cursor = self.view.textCursor()
            self.origin = (cursor.selectionStart(), cursor.selectionStart())  # (as a match: start, end)
            selected = cursor.selectedText()
            if selected and selected.splitlines() == [selected]:
                if self.toggles.regex.isChecked():  # found as it is written: its special characters made plain
                    selected = re.sub(r"[\\.^$*+?{}()\[\]|]", r"\\\g<0>", selected)
                with QSignalBlocker(self.field):
                    self.field.setText(selected)
        self.show()
        self.field.setFocus()
        self.field.selectAll()
        self._search()

    def refresh(self, moved: dict[int, int] | None = None):
        """What the view shows changed (new lines in the Log, another table, an edit in a code box): find again once
        the change is done, keeping the current match's number, without moving the view. `moved`: a table refilled
        with its rows in new places (each row's place now; in Run history new runs come on top): found again now, the
        current match the same cell in its new place."""
        if self.isHidden():
            return
        if moved is None:
            self._again.start()
        else:
            row, column = self.matches[self.at] if self.at >= 0 else (-1, -1)
            self._search(go=False, keep=(moved.get(row), column))

    def moved_down(self, by: int):
        """The Log wrote `by` characters of earlier runs above its text: the current match is still the same one."""
        self.matches = [(start + by, end + by) for start, end in self.matches]

    def _search_again(self):
        if not self.isHidden():
            self._search(go=False, keep=self.matches[self.at] if self.at >= 0 and not self.table else None)

    def step(self, by: int):
        """The next (1) or previous (-1) match, round from the last to the first and back."""
        if self.matches:
            self.at = (self.at + by) % len(self.matches)
            self._show(go=True)

    def close_bar(self):
        """Close it and its highlights, the focus back in the view."""
        if self.view.isVisible():
            self.view.setFocus()  # (first: once the bar is hidden, its field would give the focus to the next widget)
        self.hide()
        self.matches, self.at = [], -1
        self._show(go=False)

    def keyPressEvent(self, event):  # (the keys its field leaves)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.step(-1 if event.modifiers() & Qt.ShiftModifier else 1)
        elif event.key() == Qt.Key_Escape:
            self.close_bar()
        else:
            super().keyPressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:  # (e.g. the theme changed: its colours)
            self.refresh()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Hide and watched.isHidden() and not self.isHidden():
            self.close_bar()  # its view was put away (Data preview shows a table, or text, instead)
        elif event.type() == QEvent.FontChange and not self.table:  # (zoomed) other lines in view, which a plain text
            # box's scroll bar (it counts lines) may not say: theirs highlighted once the view has laid out in it
            QTimer.singleShot(0, self, self._scrolled)
        return False

    def _toggled(self):
        if not self.isHidden():
            self._search()

    def _scrolled(self):
        if not self.isHidden():
            self._mark_text()

    def _search(self, go: bool = True, keep: tuple | None = None):
        """Find the field's text in the view. `go`: the current match is the first from where the search started, and
        is shown; else it is `keep` (a table's cell, a text's place) if that is a match, or keeps its number."""
        pattern, self.problem = find_pattern(self.field.text(), self.toggles)
        self.matches = self._find(pattern) if pattern else []
        if not self.matches:
            self.at = -1
        elif go:
            self.at = next((i for i, match in enumerate(self.matches) if match >= self.origin), 0)
        elif keep in self.matches:
            self.at = self.matches.index(keep)
        else:
            self.at = min(max(self.at, 0), len(self.matches) - 1)
        red = f"color: {WRONG[is_dark()]};" if self.problem else ""
        if self.field.styleSheet() != red:
            self.field.setStyleSheet(red)
            self.count.setStyleSheet(red)
        self.field.setToolTip(self.problem)
        self.count.setToolTip(self.problem)
        self._show(go)

    def _find(self, pattern: re.Pattern) -> list[tuple[int, int]]:
        """Where `pattern` matches, in order (an empty match is none): a table's cells as (row, column), its headers as
        (-1, column); in a text, (start, end) as Qt counts positions."""
        def found(value) -> bool:
            return any(m.end() > m.start() for m in pattern.finditer("" if value is None else str(value)))

        if self.table:
            model = self.view.model()
            if model is None:
                return []
            columns = range(model.columnCount())
            heads = [(-1, c) for c in columns if self.headers and found(model.headerData(c, Qt.Horizontal))]
            return heads + [(r, c) for r in range(model.rowCount()) for c in columns if found(model.index(r, c).data())]
        text = self.view.document().toPlainText()
        # A long line that Data preview shows folded is searched as the one line it is: without the line breaks shown
        # in it, each match then put where the box shows it (some folds may still be to come: it fills in slices).
        folds = [fold for fold in self.view.folds if fold < len(text)] if isinstance(self.view, _TextBox) else []
        lines = "".join(text[a:b] for a, b in zip([0, *(fold + 1 for fold in folds)], [*folds, len(text)]))
        starts = [fold - i for i, fold in enumerate(folds)]  # where the folds are in `lines`
        matches = [(m.start() + bisect_right(starts, m.start()), m.end() + bisect_left(starts, m.end()))
                   for m in pattern.finditer(lines) if m.end() > m.start()]
        if re.search("[\U00010000-\U0010ffff]", text):  # Qt counts such a character (e.g. an emoji) as two
            wide = list(accumulate((c > "\uffff" for c in text), initial=0))
            matches = [(start + wide[start], end + wide[end]) for start, end in matches]
        return matches

    def _show(self, go: bool):
        """The count and the highlights; `go`: the view at the current match."""
        self.count.setText("Invalid regex" if self.problem else "" if not self.field.text() else
                           f"{self.at + 1}/{len(self.matches)}" if self.matches else "0 results")
        view = self.view
        if self.table:
            self.marked = {match: i == self.at for i, match in enumerate(self.matches)}
            view.viewport().update()
            view.horizontalHeader().viewport().update()
            if not go or self.at < 0:
                return
            row, column = self.matches[self.at]
            model = view.model()
            if row < 0:  # a column's header: its column in view
                view.clearSelection()
                if model.rowCount():
                    view.scrollTo(model.index(max(view.rowAt(0), 0), column))
                return
            index = model.index(row, column)
            rows = QItemSelectionModel.Rows if view.selectionBehavior() == QAbstractItemView.SelectRows else \
                QItemSelectionModel.NoUpdate
            view.selectionModel().setCurrentIndex(index, QItemSelectionModel.ClearAndSelect | rows)  # (not Shift's)
            view.scrollTo(index)
            if isinstance(view, _RunsTable):
                pattern, _ = find_pattern(self.field.text(), self.toggles)
                start = next(m.start() for m in pattern.finditer(index.data()) if m.end() > m.start())
                view.show_line(index, index.data().count("\n", 0, start))
            return
        if go and self.at >= 0:
            cursor = QTextCursor(view.document())
            for position in reversed(self.matches[self.at]):  # its end, then its start, in view
                cursor.setPosition(position)
                view.setTextCursor(cursor)
                view.ensureCursorVisible()
        self._mark_text()

    def _mark_text(self):
        """Highlight the matches on the lines in view: only those (a long Log can have thousands, each new line would
        highlight them all again), painted over the text, not in it (nothing to undo)."""
        view, dark = self.view, is_dark()
        top = view.cursorForPosition(QPoint(0, 0)).block().position()
        bottom = view.cursorForPosition(QPoint(0, view.viewport().height())).block()
        bottom = bottom.position() + bottom.length()
        selections = []
        i = bisect_right(self.matches, top, key=itemgetter(1))  # the first that ends after the top line's start
        while i < len(self.matches) and self.matches[i][0] < bottom:
            fmt, cursor = QTextCharFormat(), QTextCursor(view.document())
            fmt.setBackground(QColor((CURRENT if i == self.at else FOUND)[dark]))
            cursor.setPosition(self.matches[i][0])
            cursor.setPosition(self.matches[i][1], QTextCursor.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.format, selection.cursor = fmt, cursor
            selections.append(selection)
            i += 1
        view.setExtraSelections(selections)


class _FoundCells(QStyledItemDelegate):
    """A table's cells as usual, those its find bar found on their highlight (under the selection, when selected)."""

    def __init__(self, bar: FindBar):
        super().__init__(bar.view)
        self.bar = bar

    def paint(self, painter, option, index):
        current = self.bar.marked.get((index.row(), index.column()))
        if current is not None:
            painter.fillRect(option.rect, QColor((CURRENT if current else FOUND)[is_dark()]))
        super().paint(painter, option, index)


class _FoundHeader(QHeaderView):
    """A table's column headers, those its find bar found tinted with their highlight (every style draws its own
    header, so the tint goes over it)."""

    def __init__(self, bar: FindBar):
        super().__init__(Qt.Horizontal, bar.view)
        self.bar = bar
        self.setSectionsClickable(True)  # as a table's own header: a click selects the column
        self.setHighlightSections(True)

    def paintSection(self, painter, rect, section):
        super().paintSection(painter, rect, section)
        current = self.bar.marked.get((-1, section))
        if current is not None:
            tint = QColor((CURRENT if current else FOUND)[is_dark()])
            tint.setAlpha(110)
            painter.fillRect(rect, tint)


# --- A line that names a block --------------------------------------------------------

class _NameLabel(QLabel):
    """A line with a block's name in it. Where there is no room for all of a long name it ends in "…" there, and the
    tooltip has it whole: the window cannot be narrower than a plain label's text. What is cut is the line's longest
    word; its first LEAST letters always show."""

    LEAST = 12

    def _name(self) -> tuple[str, QFontMetricsF]:
        """The line's longest word, and the font it is in."""
        font = QFont(self.font())
        font.setBold("<b>" in self.text())
        return max(re.findall(r"[\w-]+", self.text()), key=len, default=""), QFontMetricsF(font)

    def _over(self) -> int:
        """How many pixels wider than the label its text is."""
        return self.sizeHint().width() - self.width()

    def minimumSizeHint(self) -> QSize:
        name, font = self._name()
        size = self.sizeHint()
        if len(name) > self.LEAST:
            size -= QSize(int(font.horizontalAdvance(name) - font.horizontalAdvance(name[:self.LEAST] + "…")), 0)
        return size

    def paintEvent(self, event):
        if self._over() <= 0:
            super().paintEvent(event)
            return
        name, font = self._name()
        cut = font.elidedText(name, Qt.ElideRight, font.horizontalAdvance(name) - self._over())
        line = QStaticText(self.text().replace(name, cut, 1))
        line.setTextWidth(self.sizeHint().width())  # (else it is put on two lines)
        line.prepare(font=self.font())
        QPainter(self).drawStaticText(QPointF(0, (self.height() - line.size().height()) / 2), line)

    def event(self, event):
        if event.type() == QEvent.ToolTip:
            self.setToolTip(self._name()[0] if self._over() > 0 else "")
        return super().event(event)


# --- Log ----------------------------------------------------------------------------

LEVEL_COLORS = {"WARNING": STATUS_COLORS["running"], "RETRY": STATUS_COLORS["running"],
                "DONE": STATUS_COLORS["success"]}  # (ERROR: WRONG)
GREY = "gray"  # the time and the notes: readable on a light and on a dark background
MARKDOWN = QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML
FENCES = MarkdownIt("commonmark", {"html": False})  # finds the ```mermaid code blocks Qt's Markdown would show
DARK_DIAGRAM = '\n%%{init: {"theme": "dark"}}%%\n'  # at the end: Mermaid's front matter (---) must come first
PICTURE = "taskloom-picture:"  # the Log's names for its pictures: never a file's or a web address
MESSAGE = "taskloom-message:"  # the Log's names for its long messages: where each "show all" leads
LOG_LINES, LOG_CHARACTERS = 200, 20_000  # a message over either is long: the Log shows its start, Data preview all
_DIAGRAMS = OrderedDict()  # (source, background, pixel ratio) -> its picture, or why it could not be drawn


def mermaid_picture(source: str, background: QColor, ratio: float) -> QPixmap | str:
    """The Mermaid diagram `source` drawn by mmdr, offline, on `background` (in Mermaid's dark theme on a dark one), at
    its own size scaled down to fit report.MAX_IMAGE_WIDTH square (never up), sharp at `ratio` pixels per point; or
    the first line of why it could not be drawn. The last 32 are kept, so each is drawn once, not on each repaint."""
    key = (source, background.name(), ratio)
    if key not in _DIAGRAMS:
        try:
            import mmdr  # here, not at the top: only the editor draws diagrams (the runner has no mmdr)

            diagram = mmdr.render(source + DARK_DIAGRAM if background.lightness() < 128 else source)
            image = QImage.fromData(diagram.png(background=background.name()))  # at its own size
            scale = min(1, MAX_IMAGE_WIDTH / max(image.width(), image.height())) * ratio
            if scale != 1:
                image = QImage.fromData(diagram.png(image.width() * scale, image.height() * scale, background.name()))
            image.setDevicePixelRatio(ratio)
            _DIAGRAMS[key] = QPixmap.fromImage(image)
        except BaseException as e:  # mmdr's ValueError for a malformed diagram, anything else, even a panic of its
            # Rust code (a BaseException): the diagram shows as text, the editor goes on
            _DIAGRAMS[key] = (str(e).strip() or type(e).__name__).splitlines()[0]
        if len(_DIAGRAMS) > 32:
            _DIAGRAMS.popitem(last=False)
    _DIAGRAMS.move_to_end(key)
    return _DIAGRAMS[key]


def _mermaid_pieces(text: str) -> list[tuple[str, str | None]]:
    """Markdown `text` cut at its ```mermaid code blocks (those outside lists and quotes): (Markdown, None) and (the
    code block as written, its diagram's source), in order. Cut from the text: Qt's Markdown runs two code blocks
    one right after the other together."""
    text = re.sub(r"\r\n?", "\n", text)  # as markdown-it counts lines
    lines, pieces, start = text.split("\n"), [], 0
    for token in FENCES.parse(text):
        if token.type == "fence" and token.level == 0 and token.info.split()[:1] == ["mermaid"]:
            first, end = token.map
            pieces += [("\n".join(lines[start:first]), None), ("\n".join(lines[first:end]), token.content)]
            start = end
    return pieces + [("\n".join(lines[start:]), None)]


def _picture_size(path: str) -> QSizeF | str:
    """The size the Log shows the picture at `path` in (scaled down to fit report.MAX_IMAGE_WIDTH square, never up),
    from the file's header only, or the note it shows instead."""
    try:
        there = Path(path).is_file()
    except OSError:
        there = False
    if not there:
        return "(the picture is no longer there)"
    reader = QImageReader(path)
    size = reader.size()
    if size.isEmpty():
        return f"(cannot show this picture: {reader.errorString()})"
    limit = QImageReader.allocationLimit()  # MB; 0: none
    if limit and size.width() * size.height() * 4 > limit * 1024 * 1024:
        return f"(cannot show this picture: over Qt's {limit} MB picture limit)"
    if _turned(reader):
        size.transpose()
    return QSizeF(size) * min(1, MAX_IMAGE_WIDTH / max(size.width(), size.height()))


def _turned(reader: QImageReader) -> bool:
    """The picture is stored turned a quarter (e.g. a photo taken upright): it is drawn the other way round."""
    return bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)


class _LogDocument(QTextDocument):
    """The Log's text. Its pictures are read from their files each time they are painted, so they show each file as
    it is now and no file stays open (it can be deleted, also on Windows); the last 32 painted are kept, by file
    time and size; its Mermaid diagrams are drawn again only once mermaid_picture no longer keeps them. It loads
    nothing else: no other file, nothing from the network."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.pictures = {}  # name -> (path, shown size), or what draws a Mermaid diagram at a pixel ratio
        self.thumbnails = OrderedDict()  # (path, mtime_ns, size, pixel ratio) -> QPixmap

    def loadResource(self, kind, name):
        # Not the base class's, which would keep each picture in the document for good.
        picture = self.pictures.get(name.toString()) if kind == QTextDocument.ImageResource else None
        if picture is None:
            return None
        ratio = self.view.devicePixelRatioF()
        if callable(picture):  # a Mermaid diagram
            drawn = picture(ratio)
            return drawn if isinstance(drawn, QPixmap) else None
        path, shown = picture
        try:
            stat = os.stat(path)
        except OSError:
            return None  # gone since: Qt's broken-picture mark, until the next redraw says so
        key = (path, stat.st_mtime_ns, stat.st_size, ratio)
        if key not in self.thumbnails:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            scaled = (shown * ratio).toSize()
            reader.setScaledSize(scaled.transposed() if _turned(reader) else scaled)
            image = reader.read()
            if image.isNull():  # e.g. damaged after its header: Qt's broken-picture mark
                return None
            image.setDevicePixelRatio(ratio)  # sharp on a high-DPI screen
            self.thumbnails[key] = QPixmap.fromImage(image)
            if len(self.thumbnails) > 32:
                self.thumbnails.popitem(last=False)
        self.thumbnails.move_to_end(key)
        return self.thumbnails[key]


class _LogView(QTextBrowser):
    """The Log's text box: read only, in the fixed-width font, lines never wrapped, links shown but never opened."""

    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setLineWrapMode(QTextBrowser.NoWrap)
        self.setDocument(_LogDocument(self))
        self.document().setUndoRedoEnabled(False)
        self.setFont(MONO)
        mark(self, "log")
        self.clear_log = QAction("Clear log", self,
                                 toolTip="Empties the Log of this flow. Run history keeps every run.")

    def contextMenuEvent(self, event):
        at = event.pos() + QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        menu = self.createStandardContextMenu(at)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        menu.addAction(self.clear_log)
        menu.exec(event.globalPos())

    def createMimeDataFromSelection(self):
        # Plain text only; a picture adds nothing (its path is the line above it). The object must come from Qt: the
        # clipboard keeps it, and one made in Python is freed twice when the program quits (a crash on exit). Qt
        # fills it from the selection when it is first read, so read its text before replacing everything with it.
        mime = super().createMimeDataFromSelection()
        text = mime.text()
        mime.clear()
        mime.setText(re.sub("\ufffc\n?", "", text))
        return mime


def _first_lines(message: str) -> tuple[str, str]:
    """What the Log shows of a message, and what it says under that: the whole message and "" unless it is long (over
    LOG_LINES lines or over LOG_CHARACTERS characters); of a long one its first LOG_LINES lines, or its first
    LOG_CHARACTERS characters if that is less, and how much more there is (the words "show all" follow it)."""
    first = "\n".join(message.split("\n", LOG_LINES)[:LOG_LINES])[:LOG_CHARACTERS]
    if len(first) == len(message):
        return message, ""
    more = message.count("\n", len(first)) if message[len(first)] == "\n" else 0  # (cut inside a line: not counted)
    lines = f"{more:,} more line{'' if more == 1 else 's'} " if more else ""
    return first, f"… {lines}({len(message):,} characters in all) · "


class LogPanel(QWidget):
    filter_cleared = Signal()
    runs_chosen = Signal(bool)  # Latest run was pressed (False), or Earlier runs too (True)
    show_all = Signal(object)  # "show all" was pressed under a long message's first lines: its entry

    def __init__(self, toggles: FindToggles | None = None):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 0)
        self.showing = _NameLabel("All blocks")
        self.clear_filter = QToolButton(text="Show all")
        bar.addWidget(self.showing)
        bar.addWidget(self.clear_filter)
        bar.addStretch()
        self.latest = QToolButton(text="Latest run", checkable=True, checked=True, autoRaise=True,
                                  toolTip="The runs going now, or else the one that ended last")
        self.earlier = QToolButton(text="Earlier runs too", checkable=True, autoRaise=True,
                                   toolTip="Above it, this flow's earlier runs, as far back as Run history keeps them")
        switch = QHBoxLayout()  # (a switch of two places, side by side: only the pressed one is framed)
        switch.setSpacing(0)
        for button, earlier in ((self.latest, False), (self.earlier, True)):
            button.clicked.connect(lambda _=False, earlier=earlier: self.runs_chosen.emit(earlier))
            switch.addWidget(button)
        bar.addLayout(switch)
        layout.addLayout(bar)
        self.text = _LogView()
        self.text.setMinimumHeight(60)  # (four lines: the row above it does not keep the panel from being made low)
        layout.addWidget(self.text)
        self.find_bar = FindBar(self.text, toggles or FindToggles(self))  # (on its own, as in a proof: its own toggles)
        layout.addWidget(self.find_bar)
        self.entries, self.block = [], None
        self.kept_by = str  # the id a block's results are kept by (FlowDocument.kept_by), by which its lines are found
        # The earlier runs' lines: what reads the next older ones, how many of `entries` (the first ones) they are, and
        # how many of those, again the first, are still to be written.
        self._older, self._above, self._unwritten = iter(()), 0, 0
        self._more = QTimer(self, interval=0)
        self._more.timeout.connect(self._go_on)
        self._place = None  # where lines are written: above the text this cursor is at the start of; None: at the end
        self._long = {}  # a "show all" in the Log (its link's name) -> the entry whose message it shows whole
        self.text.anchorClicked.connect(self._pressed)
        # New lines keep the view at the bottom when it is there, and leave it where you scrolled up to.
        self._follow = True
        scroll = self.text.verticalScrollBar()
        scroll.valueChanged.connect(lambda value: setattr(self, "_follow", value >= scroll.maximum()))
        scroll.valueChanged.connect(lambda value: value == scroll.minimum() and self._more.start())
        scroll.rangeChanged.connect(lambda _, maximum: self._follow and scroll.setValue(maximum))
        self.clear_filter.clicked.connect(lambda: (self.set_filter(None), self.filter_cleared.emit()))
        self.clear_filter.hide()
        self.text.installEventFilter(self)

    def eventFilter(self, watched, event):
        # The Log's own palette change (e.g. the theme changed), not the panel's: Qt gives the panel its new palette
        # before the Log. It is drawn again in its new colours (its diagrams on its new background, its Markdown's links
        # in the new link colour, which Qt fixes as it reads the Markdown), the Log staying where it is scrolled to (or
        # following new lines, at the bottom).
        if event.type() == QEvent.PaletteChange:
            scroll, sideways, follow = self.text.verticalScrollBar(), self.text.horizontalScrollBar(), self._follow
            value, across, unwritten = scroll.value(), sideways.value(), self._unwritten
            self._render()
            sideways.setValue(across)
            if not follow:
                while self._unwritten > unwritten:  # (the same lines above it as before)
                    self._write_above(unwritten)
                scroll.setValue(value)
        elif event.type() == QEvent.FontChange:  # zoomed
            self._reindent()
        return False

    def _reindent(self):
        """What is under the [block] column (notes, pictures, Markdown) under it again, in the Log's new font."""
        indent, document = self._indent(), self.text.document()
        root, cursor = document.rootFrame(), QTextCursor(document)
        cursor.beginEditBlock()
        for frame in root.childFrames():  # Markdown
            fmt = frame.frameFormat()
            fmt.setLeftMargin(indent)
            frame.setFrameFormat(fmt)
        block = document.begin()
        while block.isValid():
            fmt = block.blockFormat()
            if fmt.leftMargin() and document.frameAt(block.position()) is root:
                fmt.setLeftMargin(indent)
                cursor.setPosition(block.position())
                cursor.setBlockFormat(fmt)
            block = block.next()
        cursor.endEditBlock()

    def _pressed(self, link):
        entry = self._long.get(link.toString())
        if entry is not None:  # (any other link is a message's own: shown, never opened)
            self.show_all.emit(entry)

    def set_entries(self, entries: list[dict], older=(), earlier: bool | None = False):
        """`older`: the lines of earlier runs, shown above the entries, a piece at a time (see earlier_lines).
        `earlier`: whether the switch is on Earlier runs too; None: on neither (a run opened from Run history)."""
        self.entries, self._older = entries, iter(older)
        self._above = 0
        self.latest.setChecked(earlier is False)
        self.earlier.setChecked(earlier is True)
        self._render()

    def append(self, *entries: dict):
        self.entries += entries
        self._write([entry for entry in entries if self._shown(entry)])

    def _shown(self, e: dict) -> bool:
        return self.block is None or self.kept_by(self.block) in about(e)

    def set_filter(self, block_id):
        self.block = block_id
        self.showing.setText(f"Showing <b>{html.escape(block_id)}</b>" if block_id else "All blocks")
        self.clear_filter.setVisible(block_id is not None)
        self._render()

    def _render(self):
        self.text.clear()
        self.text.document().pictures.clear()
        self._long.clear()
        self._follow = True  # drawn again: it shows the last lines
        self._write([e for e in self.entries[self._above:] if self._shown(e)])
        self._unwritten = self._above
        self._go_on()  # (the first piece at once)
        self._more.start()

    def _write(self, entries: list[dict]):
        cursor = QTextCursor(self.text.document())
        cursor.beginEditBlock()
        for e in entries:
            self._entry(cursor, e)
        cursor.endEditBlock()

    def _go_on(self):
        """The next lines of the earlier runs, read already or read now; none once LINES_AHEAD are there, until you
        scroll up to the first."""
        scroll = self.text.verticalScrollBar()
        ahead = self._above - self._unwritten >= LINES_AHEAD and scroll.value() > scroll.minimum()
        if not ahead and not self._unwritten and (lines := next(self._older, None)) is not None:
            self.entries[:0] = lines
            self._above, self._unwritten = self._above + len(lines), len(lines)
        if ahead or not self._unwritten:
            self._more.stop()
        else:
            self._write_above()

    def _write_above(self, until: int = 0):
        """Write the next LINES_AT_ONCE of the earlier runs' lines (all but the first `until`) above those shown; the
        text in view stays where it is."""
        first = max(self._unwritten - LINES_AT_ONCE, until)
        lines = [e for e in self.entries[first:self._unwritten] if self._shown(e)]
        self._unwritten = first
        document, scroll = self.text.document(), self.text.verticalScrollBar()
        below = scroll.maximum() - scroll.value()
        if document.isEmpty() or not lines:
            self._write(lines)
            return
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        cursor.insertBlock(cursor.blockFormat())  # an empty paragraph above them, for the first
        self._place = QTextCursor(cursor)
        for e in lines:
            self._entry(cursor, e)
        cursor.setPosition(self._place.position() - 1)
        if cursor.block().length() == 1:  # the empty one that Markdown leaves after it
            cursor.deleteChar()
        self.find_bar.moved_down(self._place.position())
        self._place = None
        cursor.endEditBlock()
        if not self._follow:
            scroll.setValue(scroll.maximum() - below)

    def _entry(self, cursor: QTextCursor, e: dict):
        """An entry's line, date and time [block] LEVEL message, at the end of the Log (or of the earlier runs' lines,
        see _place); for a picture (show "image") the picture under it, for Markdown (show "markdown") the message
        drawn under it instead. Of a long message its first lines, then a line that says how much more there is and
        "show all" (a link: all of it in Data preview); Qt lays a message out whole each time a line follows it, and
        copying takes the square of its lines."""
        show, message, level = e.get("show"), e.get("message", ""), e.get("level", "INFO")
        first, more = _first_lines(message)
        # One paragraph (its lines split by line separators), its spaces kept: reports such as Python tracebacks are
        # laid out in columns.
        said = "" if show == "markdown" or not first else " " + "\u2028".join(first.splitlines())
        self._paragraph(cursor, QTextBlockFormat())
        plain = QTextCharFormat()
        if e.get("header"):
            plain.setFontWeight(QFont.Bold)
        when = e.get("ts", "")[:19].replace("T", " ")
        for text, color in ((when, GREY), (f" [{e['block']}] " if e.get("block") else " ", None),
                            (level, WRONG[is_dark()] if level == "ERROR" else LEVEL_COLORS.get(level)), (said, None)):
            fmt = QTextCharFormat(plain)
            if color:
                fmt.setForeground(QColor(color))
            cursor.insertText(text, fmt)
        if show == "image":
            self._picture(cursor, message)
        elif show == "markdown":
            self._markdown(cursor, first)
        if more:
            self._note(cursor, more)
            link = QTextCharFormat()
            link.setAnchor(True)
            link.setAnchorHref(f"{MESSAGE}{len(self._long)}")
            link.setForeground(self.text.palette().link())
            link.setFontUnderline(True)
            self._long[link.anchorHref()] = e
            cursor.insertText("show all", link)

    def _paragraph(self, cursor: QTextCursor, fmt: QTextBlockFormat):
        """Start a paragraph at the end of the Log (or of the earlier runs' lines, see _place): in the empty one there
        (the first, or the one after Markdown)."""
        if self._place is None:
            cursor.movePosition(QTextCursor.End)
        else:
            cursor.setPosition(self._place.position() - 1)
        _start(cursor, fmt)

    def _indent(self) -> float:
        """Under the [block] column: the width of a line's date and time (in the Log's font, which its text takes)."""
        return QFontMetricsF(self.text.font()).horizontalAdvance("0000-00-00 00:00:00 ")

    def _under(self) -> QTextBlockFormat:
        fmt = QTextBlockFormat()
        fmt.setLeftMargin(self._indent())
        return fmt

    def _note(self, cursor: QTextCursor, text: str):
        self._paragraph(cursor, self._under())
        _grey(cursor, text)

    def _picture(self, cursor: QTextCursor, path: str):
        shown = _picture_size(path)
        if isinstance(shown, str):
            self._note(cursor, shown)
            return
        self._paragraph(cursor, self._under())
        self._image(cursor, (path, shown), shown)

    def _image(self, cursor: QTextCursor, picture, shown: QSizeF):
        """A picture at the cursor, at the size `shown`: a file's (path, shown), or what draws a diagram."""
        pictures = self.text.document().pictures
        fmt = QTextImageFormat()
        fmt.setName(f"{PICTURE}{len(pictures)}")
        fmt.setWidth(shown.width())
        fmt.setHeight(shown.height())
        pictures[fmt.name()] = picture
        cursor.insertImage(fmt)

    def _markdown(self, cursor: QTextCursor, text: str):
        """`text` drawn as Markdown, in a frame under the [block] column (the next entry's line is outside it), each
        ```mermaid code block drawn as its diagram where it is, or, if it cannot be, shown as written and followed by
        a grey line saying why."""
        frame_format = QTextFrameFormat()
        frame_format.setLeftMargin(self._indent())
        frame = cursor.insertFrame(frame_format)
        background, ratio = self.text.palette().color(QPalette.Base), self.text.devicePixelRatioF()
        for written, diagram in _mermaid_pieces(text):
            drawn = None if diagram is None else mermaid_picture(diagram, background, ratio)
            if isinstance(drawn, QPixmap):
                _start(cursor, QTextBlockFormat())
                self._image(cursor, partial(mermaid_picture, diagram, background), drawn.deviceIndependentSize())
                continue
            if written.strip():
                source = QTextDocument()
                source.setMarkdown(written, MARKDOWN)
                # The paragraph it goes into keeps its own format: give it the first paragraph's (e.g. a heading's).
                first = source.firstBlock().blockFormat()
                first.clearProperty(QTextFormat.ObjectIndex)
                _start(cursor, first)
                cursor.insertFragment(QTextDocumentFragment(source))
            if drawn:
                _start(cursor, QTextBlockFormat())
                _grey(cursor, f"(could not draw this diagram: {drawn})")
        # Its text in the application's font, its code in the Log's fixed-width one.
        parts, block = [], cursor.document().findBlock(frame.firstPosition())
        while block.isValid() and block.position() <= frame.lastPosition():
            code = block.blockFormat().hasProperty(QTextFormat.BlockCodeLanguage)
            it = block.begin()
            while not it.atEnd():
                part = it.fragment()
                parts.append((part.position(), part.length(), code or part.charFormat().fontFixedPitch()))
                it += 1
            block = block.next()
        for start, length, code in parts:
            fmt = QTextCharFormat()
            fmt.setFontFamilies((MONO if code else QApplication.font()).families())
            part = QTextCursor(cursor.document())
            part.setPosition(start)
            part.setPosition(start + length, QTextCursor.KeepAnchor)
            part.mergeCharFormat(fmt)


def _start(cursor: QTextCursor, fmt: QTextBlockFormat):
    """Start a paragraph at the cursor: in the empty one it is in, if it is."""
    if cursor.block().length() > 1:
        cursor.insertBlock(fmt, QTextCharFormat())
    else:
        cursor.setBlockFormat(fmt)


def _grey(cursor: QTextCursor, text: str):
    """A note's text: grey and italic."""
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(GREY))
    fmt.setFontItalic(True)
    cursor.insertText(text, fmt)


# --- Data preview -------------------------------------------------------------------

class FrameModel(QAbstractTableModel):
    def __init__(self, df: pl.DataFrame):
        super().__init__()
        self.df = df

    def rowCount(self, parent=QModelIndex()):
        return self.df.height

    def columnCount(self, parent=QModelIndex()):
        return self.df.width

    def data(self, index, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            value = self.df[index.row(), index.column()]
            if isinstance(value, pl.Series):  # a list cell
                value = value.to_list()
            return "" if value is None else str(value)
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return f"{self.df.columns[section]}\n{self.df.dtypes[section]}"
        if role == Qt.DisplayRole:
            return str(section + 1)
        return None


FOLD = 2000  # Data preview shows a longer line as lines of this many characters
SLICE = 200_000  # Data preview's box is filled this many characters at a time, the window answering in between
LONG_LINE = re.compile(f"^.{{{FOLD + 1},}}", re.MULTILINE)


class _TextBox(QPlainTextEdit):
    """Data preview's text box: a text whole, read only, in the fixed-width font, its lines never wrapped, to scroll,
    select, find in and copy. A line over FOLD characters of an output or a Log message is shown as lines of FOLD (Qt
    draws a line whole each time it paints, and cannot scroll to the end of a very long one); `folds` says where in
    the box the line breaks added for that are, so that Find searches such a line as one and Copy gives it back as
    one. A long text is filled in a slice at a time (all at once, 5 MB hold the window for most of a second)."""

    def __init__(self):
        super().__init__(readOnly=True)
        self.setFont(MONO)
        mark(self, "preview_text")
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.whole, self.folds, self._rest = "", [], []
        self._more = QTimer(self, interval=0)
        self._more.timeout.connect(self._fill)

    def show_text(self, text: str, fold: bool):
        """`text` in the box, in place of what it holds or was still being filled with; `fold`: its long lines
        folded."""
        # Qt shows \r\n as one line break: as \n here, so that a place in the box is a place in the text.
        self.whole = text.replace("\r\n", "\n")
        pieces, self.folds, at = [], [], 0
        for line in LONG_LINE.finditer(self.whole) if fold else ():
            for cut in range(line.start() + FOLD, line.end(), FOLD):
                pieces.append(self.whole[at:cut])
                self.folds.append(cut + len(self.folds))
                at = cut
        shown = "\n".join([*pieces, self.whole[at:]])
        self._rest = [shown[i:i + SLICE] for i in range(SLICE, len(shown), SLICE)][::-1]
        self.setPlainText(shown[:SLICE])  # at once: a short text is there as soon as it is asked for
        self._more.start()

    def _fill(self):
        if not self._rest:
            self._more.stop()
            return
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(self._rest.pop())

    def createMimeDataFromSelection(self):
        # The text as it was, not the box's as Qt writes it: that has a line break at each fold, and for a long text
        # Qt first builds its HTML, Markdown and ODF (seconds for 5 MB). Each end of the selection is so many
        # characters into the box (measured as text: Qt's positions count some characters, e.g. an emoji, as two),
        # less the folds before it. The object must come from Qt (the clipboard keeps it, and one made in Python is
        # freed twice when the program quits): an empty box's, which Qt has nothing to fill with.
        cursor = self.textCursor()
        before = QTextCursor(self.document())
        before.setPosition(cursor.selectionStart(), QTextCursor.KeepAnchor)
        start = len(before.selectedText())
        end = start + len(cursor.selectedText())
        mime = QPlainTextEdit.createMimeDataFromSelection(QPlainTextEdit())
        mime.setText(self.whole[start - bisect_left(self.folds, start):end - bisect_left(self.folds, end)])
        return mime


class PreviewPanel(QWidget):
    """What the selected block produced in the run on screen, or in an earlier run you clicked in Run history, which it
    then names: tables as a grid, HTML as a page or as its code (the switch at the right), anything else as text; or a
    message of the Log, whole. A failed block's error, and why a table cannot be shown, are text in the box too, never
    in the label: the window cannot be narrower than a label's text, so a long error there made it wider than the
    screen."""

    PREVIEW_ROWS = 200
    LARGE_PAGE = 200 * 1024  # bytes: a larger one is drawn only when you press Page (it can take seconds)
    HINT = "Select a block to see what it produced in the last run (run the flow first)."
    leave_run = Signal()  # Back to the latest was pressed

    def __init__(self, toggles: FindToggles):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 0)
        self.label = _NameLabel(self.HINT)
        self.ports = QComboBox()
        self.ports.hide()
        self.of_run = QLabel(objectName="of-run")  # the earlier run it is of
        self.of_run.setStyleSheet(
            "#of-run { border: 1px solid palette(accent); border-radius: 3px; padding: 1px 7px; }")
        self.back = QToolButton()
        self.back.clicked.connect(self.leave_run)
        for widget in (self.label, self.ports, self.of_run, self.back):
            bar.addWidget(widget)
        self._show_run(None)
        bar.addStretch()
        self.as_page = QToolButton(text="Page", checkable=True, autoRaise=True,
                                   toolTip="About as an email program or a browser shows it. Nothing is fetched from "
                                           "the internet, and no file is opened.")
        self.as_source = QToolButton(text="Source", checkable=True, autoRaise=True, toolTip="Its HTML code")
        switch = QHBoxLayout()  # (as the Log's: only the pressed one is framed)
        switch.setSpacing(0)
        for button in (self.as_page, self.as_source):
            button.clicked.connect(lambda _=False, button=button: self._pick(button))
            switch.addWidget(button)
        bar.addLayout(switch)
        layout.addLayout(bar)
        self.large = QLabel(wordWrap=True, margin=6)  # why a large or slow page opened as Source
        layout.addWidget(self.large)
        self.view = QTableView()
        self.view.setFont(MONO)
        mark(self.view, "preview_table")
        self.text = _TextBox()
        self.page = PreviewPage()
        for widget in (self.view, self.text, self.page):
            layout.addWidget(widget)
        self.find_bar = FindBar(self.view, toggles, headers=True)
        self.text_find_bar = FindBar(self.text, toggles)
        for bar in (self.find_bar, self.text_find_bar, FindBar(self.page, toggles)):
            layout.addWidget(bar)
        self._put(self.view)
        self.tables: dict[str, str] = {}
        self.previews: dict[str, str] = {}
        self.block_id, self.old_note = None, ""  # the block shown; " (old)" for the label (see show_outputs)
        self.run, self.html = None, False  # the run it is of; its output html is a page, whatever it begins with
        # The output shown: (block, the earlier run it is of, output); and what you picked there: the button, the
        # result it was picked on (its run and text). Another output opens as _show_html says.
        self.output, self.picked = (None, None, None), (None, None)
        self.ports.currentTextChanged.connect(self._load)

    def _show_run(self, earlier: str | None, back: str = ""):
        """Name the earlier run it is of (`earlier`), with the button `back`, which leaves it; None: neither."""
        self.of_run.setText(f"From <b>{earlier}</b>")
        self.back.setText(back)
        for widget in (self.of_run, self.back):
            widget.setVisible(earlier is not None)

    def _put(self, view, html: bool = False):
        """`view` (the grid, the box or the page) in place of the others, with Page and Source if it shows `html`."""
        for widget in (self.view, self.text, self.page):
            widget.setVisible(widget is view)
        if view is not self.page:
            self.page.show_page("")
        for button in (self.as_page, self.as_source):
            button.setVisible(html)
        self.large.setVisible(False)

    def show_outputs(self, block_id, info: dict | None, old: bool = False, earlier: str | None = None, back: str = "",
                     html: bool = False):
        """`old`: the result was made before a block before it ran again; the label says so after its name. `earlier`
        and `back`: see _show_run. `html`: the block is one whose output html is always a page."""
        info = info or {}
        self._show_run(earlier, back)
        self.block_id, self.old_note = block_id, " (old)" if old else ""
        self.run, self.html = info.get("run_id"), html
        if block_id is not None and (block_id, earlier) != self.output[:2]:  # (None as a run begins: then the same)
            self.leave_output((block_id, earlier, None))
        self.tables, self.previews = info.get("tables") or {}, info.get("previews") or {}
        names = list(self.tables) + [p for p in self.previews if p not in self.tables]
        self.ports.blockSignals(True)
        self.ports.clear()
        self.ports.addItems(names)
        self.ports.blockSignals(False)
        self.ports.setVisible(len(names) > 1)
        if not names:
            self.view.setModel(None)
            self.find_bar.refresh()
            status = info.get("status")
            self.label.setText(self.HINT if not block_id or not status
                               else f"{block_id}: {status}, no output{self.old_note}")
            if info.get("error"):
                self._show_text(info["error"], fold=False)
            else:
                self._put(self.view)
            return
        self._load(names[0])

    def leave_output(self, output: tuple = (None, None, None)):
        """Another `output` comes, or a block of another flow: what you picked on the one before is over."""
        self.output, self.picked = output, (None, None)

    def show_message(self, entry: dict):
        """A message of the Log whole in the box ("show all" under its first lines there), until a block's outputs
        are shown."""
        message, block = entry.get("message", ""), entry.get("block")
        lines = message.count("\n") + 1
        self.block_id = None  # no block's outputs are in it now (MainWindow._on_block_clicked brings them back)
        self._show_run(None)
        self.ports.hide()
        self._show_text(message, fold=True)
        self.label.setText(f"Log message{f' of {block}' if block else ''}, {entry.get('ts', '')[11:19]}: "
                           f"{lines:,} line{'' if lines == 1 else 's'}")

    def _load(self, port):
        if not port:
            return
        if port != self.output[2]:
            self.leave_output((*self.output[:2], port))
        if port not in self.tables:
            if self.html and port == "html" or is_page(self.previews[port]):
                self._show_html()
            else:
                self._show_text(self.previews[port], fold=True)
            self.label.setText(f"{self.block_id}.{port}{self.old_note}:")
            return
        try:
            lazy = pl.scan_parquet(self.tables[port])
            total = lazy.select(pl.len()).collect().item()
            df = lazy.head(self.PREVIEW_ROWS).collect()
        except Exception as e:
            self.label.setText("Cannot preview")
            self._show_text(f"{e}\n(runs are cleaned up as Keep runs or keep_runs_for says)", fold=False)
            return
        self._put(self.view)
        self.view.setModel(FrameModel(df))
        self.find_bar.refresh()
        self.label.setText(f"{self.block_id}.{port}{self.old_note}: {total:,} rows × {df.width} columns"
                           + (f" (showing first {self.PREVIEW_ROWS})" if total > self.PREVIEW_ROWS else ""))

    def _show_text(self, text: str, fold: bool):
        """`text` in the box under the label, in place of the grid: whole, to scroll, select and copy. `fold`: a line
        over FOLD characters as lines of FOLD (an output, a Log message); else as written (an error, a reason)."""
        self._put(self.text)
        self.text.show_text(text, fold)

    def _pick(self, button: QToolButton):
        """Page or Source was pressed."""
        self.picked = button, (self.run, self.previews[self.output[2]])
        self._show_html()

    def _show_html(self):
        """The HTML output as a page, or as its code: as you picked on it, Page on a large or slow one for that result
        only (the window never draws such a one unasked); else a large or slow one as its code."""
        text, (button, result) = self.previews[self.output[2]], self.picked
        size = len(text.encode("utf-8", "surrogatepass"))
        large = size > self.LARGE_PAGE
        waits = large or is_slow(text)
        source = button is self.as_source or waits and result != (self.run, text)
        self.as_page.setChecked(not source)
        self.as_source.setChecked(source)
        self._put(self.text if source else self.page, html=True)
        if not source:
            self.page.show_page(text)
            return
        self.text.show_text(text, fold=True)
        self.large.setVisible(waits)
        shown = f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} MB"
        why, takes = ((f"large ({shown})", "several seconds") if large else
                      ("slow to draw (many table cells, or tables inside tables)", "several seconds, even minutes,"))
        self.large.setText(f"This page is {why}, so it opened as Source. Page can take {takes} to draw it, and "
                           "Taskloom does not answer until then.")


# --- Run history --------------------------------------------------------------------

def _took(started: str | None, finished: str | None) -> str:
    """'1.5 s', '3 min 20 s'; "" when it has not both."""
    if not (started and finished):
        return ""
    seconds = (dt.datetime.fromisoformat(finished) - dt.datetime.fromisoformat(started)).total_seconds()
    return f"{seconds:.1f} s" if seconds < 120 else f"{math.floor(seconds / 60)} min {seconds % 60:.0f} s"


def _last_to_end(tag: str) -> str:
    """Which end of a block that ran once per item its row says, by the last item's tag ([item 5/12]): (last of 12
    items); by that of a line of a Merger, [line load_sales]: (last to end: line load_sales)."""
    items = re.search(r"\[item \d+/(\d+)\]$", tag)
    if items is None:
        return f"(last to end: {tag.rpartition('[')[2].removesuffix(']')})"
    return f"(last of {items[1]} item{'' if items[1] == '1' else 's'})"


class _RunsTable(QTableWidget):
    """Run history's table. A block's run has a line for each of its values, so its row can be higher than the table:
    it scrolls by pixels, and wheel, scroll bar and keys go through such a row without leaving out a line."""

    def __init__(self):
        super().__init__()
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

    def _line(self) -> int:
        """How high a line of a cell is."""
        return math.ceil(QFontMetricsF(self.font()).height())

    def updateGeometries(self):
        super().updateGeometries()
        bar, line = self.verticalScrollBar(), self._line()
        bar.setPageStep(max(self.viewport().height() - line, line))  # (the wheel turns no further than a page either)
        bar.setSingleStep(min(self.verticalHeader().defaultSectionSize(), bar.pageStep()))

    def scrollTo(self, index, hint=QAbstractItemView.EnsureVisible):
        """A row higher than the table comes into view by the shortest way, and stays as it is while it fills the table
        (Qt's own way is back to its first line, e.g. when Right goes to its next cell)."""
        bar, room, height = self.verticalScrollBar(), self.viewport().height(), self.rowHeight(index.row())
        top = self.rowViewportPosition(index.row())
        value = bar.value() + (top if top > 0 else min(top + height - room, 0))
        super().scrollTo(index, hint)
        if height > room and hint == QAbstractItemView.EnsureVisible:
            bar.setValue(value)

    def show_line(self, index, line: int):
        """Scroll to this line (from 0) of a cell, where it is out of view: its lines are in the middle of its row."""
        bar, height, lines = self.verticalScrollBar(), self._line(), index.data().count("\n") + 1
        top = (self.rowViewportPosition(index.row()) + (self.rowHeight(index.row()) - lines * height) // 2
               + line * height)
        bar.setValue(bar.value() + (min(top, 0) or max(top + height - self.viewport().height(), 0)))

    def keyPressEvent(self, event):
        """Down, Up, Page Down and Page Up show the rest of a row higher than the table, then go to the next run (Qt's
        own Down leaves it at once, its Page Down never does)."""
        bar, room, row = self.verticalScrollBar(), self.viewport().height(), self.currentRow()
        top, bottom = self.rowViewportPosition(row), self.rowViewportPosition(row) + self.rowHeight(row)
        by = {Qt.Key_Down: bar.singleStep(), Qt.Key_Up: -bar.singleStep(),
              Qt.Key_PageDown: bar.pageStep(), Qt.Key_PageUp: -bar.pageStep()}.get(event.key(), 0)
        rest = min(by, bottom - room) if by > 0 else max(by, top)  # (the other way: nothing more to see)
        if not by or bottom - top <= room or top >= room or bottom <= 0:
            super().keyPressEvent(event)
        elif by * rest > 0:
            bar.setValue(bar.value() + rest)
        elif 0 <= (other := row + (1 if by > 0 else -1)) < self.rowCount():
            self.setCurrentCell(other, self.currentColumn())


class HistoryPanel(QWidget):
    """The flow's runs; with one block selected, the runs that block took part in, with its own status, duration, tries,
    what came into it, what went out of it, and its error."""

    COLUMNS = ["Run", "Started", "Started by", "Status", "Duration", "Parameters"]
    BLOCKS_COLUMNS = [*COLUMNS[:5], "Tries", "Inputs", "Outputs", "Error"]
    HINT = "Double-click a run to show it on the canvas."
    BLOCKS_HINT = "Click a run to see what it gave in Data preview; double-click it to show it on the canvas."
    open_run = Signal(int)
    look_at_run = Signal(int)  # a click on a run of the selected block
    filter_cleared = Signal()  # Show all was pressed

    def __init__(self, toggles: FindToggles):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = _RunsTable()
        self._set_columns(self.COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)  # one run, kept selected as runs come in
        self.table.setWordWrap(False)  # (a line per hole, however narrow the column)
        mark(self.table, "history")
        self.runs: list[dict] = []  # as listed
        self.block: str | None = None  # the block whose runs they are; None: the flow's
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 2, 6, 0)
        self.showing = _NameLabel()
        self.clear_filter = QToolButton(text="Show all")
        self.clear_filter.clicked.connect(self.filter_cleared)
        self.hint = QLabel(self.HINT)
        self.hint.setStyleSheet("color: palette(placeholder-text); padding: 2px 6px;")
        for widget in (self.showing, self.clear_filter, self.hint):
            bar.addWidget(widget)
        bar.addStretch()
        layout.addLayout(bar)
        self.showing.hide()
        self.clear_filter.hide()
        layout.addWidget(self.table)
        self.find_bar = FindBar(self.table, toggles)
        layout.addWidget(self.find_bar)
        self.table.cellDoubleClicked.connect(lambda row, _: self.open_run.emit(self.runs[row]["id"]))
        self.table.cellClicked.connect(lambda row, _: self.block and self.look_at_run.emit(self.runs[row]["id"]))

    def _set_columns(self, names: list[str]):
        self.table.setColumnCount(len(names))
        self.table.setHorizontalHeaderLabels(names)
        for column in range(len(names)):
            self.table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.Stretch if column == len(names) - 1 else QHeaderView.Interactive)

    def _row(self, run: dict) -> list[str]:
        """A run's row (COLUMNS; a block's, BLOCKS_COLUMNS)."""
        row = [str(run["id"]), (run["started"] or "").replace("T", " ")[:19], run["started_by"] or "", run["status"],
               _took(run["started"] if self.block is None else run["began"], run["finished"])]
        if self.block is None:
            return [*row, " ".join(f"{k}={v}" for k, v in yaml.safe_load(run["params"] or "{}").items())]
        came = "not kept" if run["inputs"] is None else run["inputs"] or "–"  # (None: a run from before they were)
        if run.get("items"):
            came += "\n" + _last_to_end(run["items"]["last"])
        return [*row, str(run["attempts"] or ""), came, run["outputs"] or "–", " ".join((run["error"] or "").split())]

    def show_runs(self, runs: list[dict], block: str | None = None):
        """`runs`: the flow's (History.runs); with `block`, those it took part in (History.block_runs)."""
        if (runs, block) == (self.runs, self.block):  # nothing new: the row you selected and where you scrolled to stay
            return
        if block != self.block:
            self.block = block
            self.showing.setText(f"Showing <b>{html.escape(block)}</b>" if block is not None else "")
            self.showing.setVisible(block is not None)
            self.clear_filter.setVisible(block is not None)
            self.hint.setText(self.HINT if block is None else self.BLOCKS_HINT)
        # Refilled, the list keeps the run you selected (by its number) and the run at the top of the view, unless
        # it was at the top: then each new run shows at the top.
        table, bar = self.table, self.table.verticalScrollBar()
        current, column, top, scrolled = table.currentRow(), table.currentColumn(), table.rowAt(0), bar.value()
        before = [run["id"] for run in self.runs]
        selected = before[current] if current >= 0 and table.item(current, 0).isSelected() else None
        anchor = before[top] if top >= 0 and scrolled else None
        offset = table.rowViewportPosition(top)  # (scrolled by pixels: how far the top row is cut off)
        self.runs = runs
        self.table.setRowCount(0)
        self._set_columns(self.COLUMNS if block is None else self.BLOCKS_COLUMNS)
        for run in runs:
            row = self.table.rowCount()
            self.table.insertRow(row)
            for col, text in enumerate(self._row(run)):
                item = QTableWidgetItem(text)
                if col == 3:
                    item.setIcon(status_icon(run["status"]))
                if col == 6 and run["inputs"] is None:  # (a block's Inputs: not kept)
                    item.setForeground(QColor(GREY))
                self.table.setItem(row, col, item)
        for column in range(self.table.columnCount() - 1):  # (the last one takes the rest of the width)
            self.table.resizeColumnToContents(column)
        if block is not None:  # (as high as its lines)
            self.table.resizeRowsToContents()
        place = {run["id"]: row for row, run in enumerate(runs)}  # each run's row now
        if selected in place:  # (a run Keep runs removed leaves nothing selected)
            table.setAutoScroll(False)  # (else the list scrolls to it, now or when it shows next)
            table.setCurrentCell(place[selected], column)
            table.setAutoScroll(True)
        table.doItemsLayout()  # (the scroll bar's range for the new rows)
        if anchor in place:
            table.scrollTo(table.model().index(place[anchor], 0), QAbstractItemView.PositionAtTop)
            bar.setValue(bar.value() - offset)
        self.find_bar.refresh({row: place[run_id] for row, run_id in enumerate(before) if run_id in place})
