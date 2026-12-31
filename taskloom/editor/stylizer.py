"""The Table Stylizer's Properties (TS-2 to TS-4, TS-10, TS-13 to TS-16): its live sample, its Table settings, its
Columns list, its totals rows, its Rules list, the open rule's editor (a colour scale's too) and its Rows. Every change
writes the block's settings through Properties (one step of Undo) and builds Properties again, so the sample and the
lists show the flow as it is."""

from __future__ import annotations

import copy
import datetime as dt
import decimal
import html
import math
import re
import tempfile
import threading
from pathlib import Path

import polars as pl
import yaml
from PySide6.QtCore import QEvent, QEventLoop, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QTextTable
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QColorDialog,
                               QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QPushButton, QRadioButton, QScrollArea, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTextEdit, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from .. import look_import
from ..blocks import stylizer as block
from ..blocks.check_table import _q
from ..engine import Failed
from ..flow import BlockSpec, block_config
from ..report import (DATE_FORMATS, FONTS, HEADER_BG, INK, LINE, SIDES, STRIPE, TABLE_LOOK, cell_text, email_document,
                      shown_number, styled_table)
from ..table import Table
from . import docs
from .page import Page

SAMPLE_ROWS = 50  # the first rows the sample shows (a run's table may have millions)
EMAIL_WIDTH = 900  # px: the sample lays the email out as wide as a reading pane, and scrolls sideways
NO_RUN = "Run the flow once to see your data here"
NOT_RIGHT = "The sample shows once the settings above are right"
OTHER_ROWS = "A rule that reads other rows is worked out on the rows shown here: the email may mark other rows."
NOT_HERE = "not in this table"
INPUTS = (QLineEdit, QComboBox, QAbstractSpinBox, QCheckBox, QRadioButton)  # what a row's card shows on, its label too
SOFT, SCALES = "Soft fills, and the dark text colour that goes with each", "A colour scale's"
COLOURS = {  # every colour named here, each name what the colour looks like (TS-18); a flow keeps its #rrggbb, no name
    "Colours": {"Red": "#ff0000", "Orange": "#ff8c00", "Yellow": "#ffff00", "Green": "#00b050", "Blue": "#0070c0",
                "Purple": "#7030a0", "Black": "#000000", "Grey": "#808080", "White": "#ffffff"},
    SOFT: {"Light red": "#ffc7ce", "Light amber": "#ffeb9c", "Light green": "#c6efce",
           "Dark red": "#9c0006", "Dark amber": "#9c5700", "Dark green": "#006100"},
    "Taskloom's own": {"Ink": INK, "Header blue": HEADER_BG, "Grey line": LINE, "Stripe grey": STRIPE},
    SCALES: dict(zip(("Soft red", "Soft yellow", "Soft green"), block.EXCEL_SCALE))}  # (its own, not in the lists)
KINDS = {"above": "Above", "below": "Below", "between": "Between", "equal_to": "Equal to", "is_empty": "Is empty",
         "is_not_empty": "Is not empty", "is_one_of": "Is one of", "sql": "Write the condition yourself",
         block.SCALE: "Colour scale"}
SCALE_NAMES = {colour: name for name, colour in COLOURS[SCALES].items()}  # (another colour reads its #rrggbb)
PLACES = {"low": ("Lowest:", "the lowest value", "lowest"), "mid": ("Middle:", "the median", "median"),
          "high": ("Highest:", "the highest value", "highest")}  # a colour scale's: (row, from the data, in its item)
TYPED = "a number"
FORMATS = {None: "Taskloom's own", "general": "General", "number": "Number", "currency": "Currency",
           "percent": "Percent", "date": "Date", "text": "Text", "custom": "Custom"}
BORDERS = {"grid": "Grid", "rows": "Lines between rows", "outside": "Outside only", "none": "None"}
CASES = {"as_typed": "As typed", "upper": "UPPERCASE", "lower": "lowercase", "capitalize": "Capitalize Each Word"}
LINE_NAMES = {"none": "None", "underline": "Underline", "strikethrough": "Strikethrough"}
SCOPES = {"header": "The header row", "body": "The body", "stripes": "The stripes", "totals": "The totals rows",
          "table": "The whole table"}
NOTHING = "–"  # a totals cell showing nothing
TOTAL_NAMES = {"sum": "Sum", "average": "Average", "median": "Median", "minimum": "Minimum", "maximum": "Maximum",
               "range": "Range", "count": "Count", "count_distinct": "Count distinct", "count_empty": "Count empty",
               "most_common": "Most common", "standard_deviation": "Standard deviation", "variance": "Variance",
               "percentile": "Percentile…", "earliest": "Earliest", "latest": "Latest"}
PERCENTILE = 90  # Percentile's number, chosen from the list
OUTLINE = "#2f6fde"  # the selection's outline, in the sample only


# --- small widgets ----------------------------------------------------------------------------------------------------

def _swatch(colour) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(colour) if isinstance(colour, str) and colour not in ("", "none") else Qt.transparent)
    return QIcon(pixmap)


def _patch(colour: str, text: str | None, chosen: bool) -> QIcon:
    """A colour as the lists of colours show it: a box of it, with "Aa" in the `text` colour that goes with it; the one
    chosen now outlined."""
    pixmap = QPixmap(72, 52)  # (36 x 26 px, sharp on a screen of two pixels a point)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    if chosen:
        painter.setPen(QPen(QColor(OUTLINE), 2))
        painter.drawRect(QRectF(1, 1, 34, 24))
    painter.setPen(QPen(QColor("#808080"), 1))
    painter.setBrush(QColor(colour))
    painter.drawRect(QRectF(3.5, 3.5, 29, 19))
    if text:
        font = QFont(QApplication.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(text))
        painter.drawText(QRectF(3, 3, 30, 20), Qt.AlignCenter, "Aa")
    painter.end()
    return QIcon(pixmap)


def _scale_strip(colours: list[str], width: int = 300, height: int = 14) -> QPixmap:
    """A colour scale as a strip, its colours evenly apart (the cells are blended by their numbers)."""
    pixmap = QPixmap(width, height)
    gradient = QLinearGradient(0, 0, width, 0)
    for k, colour in enumerate(colours):
        gradient.setColorAt(k / (len(colours) - 1), QColor(colour))
    painter = QPainter(pixmap)
    painter.fillRect(pixmap.rect(), gradient)
    painter.setPen(QPen(QColor("#808080"), 1))
    painter.drawRect(0, 0, width - 1, height - 1)
    painter.end()
    return pixmap


def _rule_icon(rule: dict) -> QIcon:
    """A rule's swatch in the list: its fill, or a colour scale's colours."""
    if rule.get("kind") == block.SCALE and rule.get("colours"):
        return QIcon(_scale_strip(rule["colours"], 14, 14))
    return _swatch(rule.get("fill"))


def _align_icon(where: str) -> QIcon:
    """Lines of text aligned left, centre or right."""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setPen(QPen(QColor("#666666"), 1.5))
    for i, length in enumerate((12, 8, 12, 8)):
        x = {"left": 2, "center": 2 + (12 - length) / 2, "right": 14 - length}[where]
        painter.drawLine(QPointF(x, 3 + i * 3.5), QPointF(x + length, 3 + i * 3.5))
    painter.end()
    return QIcon(pixmap)


def colour_button(text: str, colour: str | None, pick, name: str = "", none: str = "no fill") -> QToolButton:
    """A button showing `colour` (not a text: unset; pointing at it says `none`) that lists COLOURS to pick (mockup 5);
    pick(None): unset."""
    colour = colour if isinstance(colour, str) else None
    button = QToolButton(text=str(text), icon=_swatch(colour), toolButtonStyle=Qt.ToolButtonTextBesideIcon,
                         popupMode=QToolButton.InstantPopup, toolTip=f"{name or text}: {colour or none}")
    button.setAccessibleName(name or text)
    menu = QMenu(button)
    listed = QWidgetAction(menu)
    listed.setDefaultWidget(_colour_grid((colour or "").lower(), lambda value: (menu.close(), pick(value))))
    listed.triggered.connect(lambda: listed.defaultWidget().focusWidget().click())  # (Enter, on the colour it is at)
    menu.addAction(listed)
    menu.addSeparator()
    menu.addAction("Back to Taskloom's own look (no colour set)").triggered.connect(lambda: pick(None))

    def other():
        chosen = QColorDialog.getColor(QColor(colour or "#ffffff"), button)
        if chosen.isValid():
            pick(chosen.name())

    menu.addAction("Other colour…").triggered.connect(other)
    button.setMenu(menu)
    return button


def _colour_grid(now: str, picked) -> QWidget:
    """COLOURS as a list of colours shows them: three to a row under their group's name, `now` outlined, each one's
    #rrggbb where the mouse rests; picked(its #rrggbb) on a click, or with the arrow keys and the space bar."""
    grid = QWidget()
    layout = QGridLayout(grid)
    layout.setContentsMargins(12, 8, 12, 8)
    layout.setSpacing(2)
    keys = QButtonGroup(grid, exclusive=False)  # (Qt moves among a group's buttons by the arrow keys)
    for group, colours in COLOURS.items():
        if group == SCALES:
            continue
        row = layout.rowCount()
        layout.addWidget(QLabel(group, styleSheet="color: palette(placeholder-text);"), row, 0, 1, 3)
        texts = list(colours.values())[3:] if group == SOFT else []  # (a soft fill's dark text: right under it)
        for i, (name, colour) in enumerate(colours.items()):
            button = QToolButton(text=name, icon=_patch(colour, texts[i] if i < len(texts) else None, colour == now),
                                 iconSize=QSize(36, 26), toolButtonStyle=Qt.ToolButtonTextBesideIcon, autoRaise=True,
                                 toolTip=colour, clicked=lambda _=False, c=colour: picked(c))
            keys.addButton(button)
            layout.addWidget(button, row + 1 + i // 3, i % 3, Qt.AlignLeft)
    grid.setFocusPolicy(Qt.StrongFocus)
    grid.setFocusProxy(keys.buttons()[0])
    return grid


def _combo(choices: dict, current, chosen) -> QComboBox:
    """A list of choices' texts; chosen(key) when one is picked."""
    box = QComboBox()
    box.addItems(list(choices.values()))
    keys = list(choices)  # (current may be any value: a list is no dict key)
    box.setCurrentIndex(keys.index(current) if current in keys else 0)
    box.activated.connect(lambda i: chosen(list(choices)[i]))
    return box


def _written(value) -> str:
    """A setting's value as the flow file has it: true, a number's every digit, a text (quoted where it must)."""
    return yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=math.inf).removesuffix(
        "\n").removesuffix("\n...")


def _short(value) -> str:
    """_written, a long value cut to its start and its length: 1000000000… (401 digits)."""
    text = _written(value)
    of = "digits" if type(value) is int else "characters"
    return text if len(text) <= 24 else f"{text[:11]}… ({len(text.lstrip('-'))} {of})"


def _spin(value, low: int, high: int, chosen, suffix: str = " px", decimals: int = 0,
          unset: str = "") -> QSpinBox | QDoubleSpinBox:
    """The box of a setting's number, from `low` to `high`; chosen(the number typed). None shows as `unset`, one step
    under `low`; back there, chosen(None). Any other value the box cannot hold (2147483648, true, 7.5: written in the
    file by hand) it names as the file has it, until a number is typed (FX-5)."""
    within = type(value) in (int, float) and low <= value <= high
    held = within and round(value, decimals) == value  # (7.0, written by hand: 7)
    said = "" if held else unset if value is None and unset else _short(value) + (
        "" if within else f": not {low} to {high:,}")
    least = low - bool(said or unset)
    box = (QDoubleSpinBox if decimals else QSpinBox)(minimum=least, maximum=high, suffix=suffix, keyboardTracking=False,
                                                     specialValueText=said or unset)
    if decimals:
        box.setDecimals(decimals)
    box.setValue(least if not held else value if decimals else int(value))
    # (typed: on Enter or leaving the box; the arrows: each step)
    box.valueChanged.connect(lambda n: chosen(n if n >= low else None))
    return box


def _text_box(shown: str, typed, **settings) -> QLineEdit:
    """A box showing `shown`; typed(its text) on Enter or leaving it, only if another text was typed."""
    box, last = QLineEdit(shown, **settings), [shown]
    box.setCursorPosition(0)  # (a long number shows its start)

    def finished():
        if box.text() != last[0]:
            last[0] = box.text()
            typed(last[0])

    box.editingFinished.connect(finished)
    return box


def _typed_list(choices, shown: str, chosen) -> QComboBox:
    """A list you can also type in, showing `shown`; chosen(the text) when one is picked or another text typed. The one
    shown is the list's current one (none: it is not in the list): else Qt, when the box is left, takes it for one you
    picked."""
    box = QComboBox(editable=True)
    box.addItems(list(choices))
    box.setCurrentIndex(box.findText(shown))
    box.setEditText(shown)
    box.textActivated.connect(chosen)
    edit = box.lineEdit()

    def left():
        """Leaving the box keeps a text typed as Enter does: Qt itself does so only for one of the list. (One taken is
        added to the list, as its current one: `shown` typed again after it is another text.)"""
        if box.findText(edit.text()) < 0 and (edit.text() != shown or box.currentIndex() >= 0):
            edit.returnPressed.emit()

    edit.editingFinished.connect(left)
    return box


def _fonts(shown: str, chosen) -> QComboBox:
    """The fonts, or another one typed."""
    return _typed_list(FONTS, shown, lambda name: chosen(name.strip() or None))


def _tick(text: str, on: bool, chosen) -> QCheckBox:
    box = QCheckBox(text, checked=on is True)
    box.toggled.connect(chosen)
    return box


def _line(*widgets) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        row.addWidget(QLabel(w) if isinstance(w, str) else w)
    row.addStretch()
    return holder


def _muted(text: str) -> QLabel:
    return QLabel(text, wordWrap=True, textFormat=Qt.PlainText, styleSheet="color: palette(placeholder-text);")


def _pruned(value):
    """A setting less its empty maps, so the flow holds only what was set."""
    if isinstance(value, dict):
        return {k: v for k, v in ((k, _pruned(v)) for k, v in value.items()) if v != {}}
    return value


def _at(setting, path: tuple):
    """setting[path...] (None: not set)."""
    for step in path:
        setting = setting[step] if isinstance(setting, list) else (setting or {}).get(step)
    return setting


def _place(setting: dict | list, path: tuple, value):
    """Set setting[path...] to value (None: unset it)."""
    for step in path[:-1]:
        setting = setting[step] if isinstance(setting, list) else setting.setdefault(step, {})
    if value is None:
        setting.pop(path[-1], None)
    else:
        setting[path[-1]] = value


def _typed(text: str):
    """A value as typed in a rule: a whole number, a number, or a text."""
    text = text.strip()
    for kind in (int, float):
        try:
            value = kind(text)
        except ValueError:
            continue
        return value if block._is_number(value) else text
    return text


def _total_cell(text: str, names: dict) -> dict | None:
    """A totals cell as chosen or typed in its list (`names`: its metrics' names): None for nothing; Percentile, with
    its number ("Percentile 50"); a metric by its name; else the text."""
    text = text.strip()
    if text in ("", NOTHING):
        return None
    found = re.fullmatch(r"percentile…?\s*(\d+(?:\.\d+)?)?", text, re.IGNORECASE)
    p = float(found.group(1) or PERCENTILE) if found and "percentile" in names else None
    if p is not None and p <= 100:
        return {"metric": "percentile", "p": int(p) if p.is_integer() else p}
    metric = next((m for m, name in names.items() if name.casefold() == text.casefold()), None)
    return {"metric": metric} if metric else {"text": text}


# --- rules in words ---------------------------------------------------------------------------------------------------

def _in_box(value) -> str:
    """A value in the box it is typed in, or in a line of words: a text as it is, another value as the file has it."""
    return value if isinstance(value, str) else _written(value)


def _rule_values(rule: dict) -> list:
    """The values of an "is one of" rule (one written by hand with no list: it alone)."""
    values = rule.get("values")
    return values if isinstance(values, list) else [] if values is None else [values]


def value_text(value, column: dict) -> str:
    """A rule's value as its column shows it (95 on a Number column of 2 decimals reads 95.00), or as typed when the
    format would hide some of its digits (79.995 never reads 80.00) or Validate refuses the column's settings; a number
    of hundreds of digits by its first ones."""
    if value is None or isinstance(value, str):
        return "…" if value is None else value
    if not block._is_number(value) or len(_written(value)) > 24:
        return _short(value)
    shown = not block._map_problems(column, block._COLUMN) and shown_number(value, column) == decimal.Decimal(
        repr(value))
    return cell_text(value, column) if shown else repr(value)


def sentence(rule: dict, columns: dict) -> str:
    """The rule as words read it: above 95 leaves 95 out; from 80 up to and including 95 takes both."""
    names = rule.get("columns") or []
    col = " or ".join(header(n, columns) for n in names)
    first = columns.get(names[0], {}) if names else {}
    a, b = value_text(rule.get("a"), first), value_text(rule.get("b"), first)
    kind = rule.get("kind")
    if kind == "above":
        return f"{col} from {a} up" if rule.get("a_in") else f"{col} above {a}"
    if kind == "below":
        return f"{col} up to and including {a}" if rule.get("a_in") else f"{col} below {a}"
    if kind == "between":
        low = f"from {a}" if rule.get("a_in") else f"above {a} and"
        return f"{col} {low} {f'up to and including {b}' if rule.get('b_in') else f'up to but not including {b}'}"
    if kind == "equal_to":
        return f"{col} is {a}"
    if kind in ("is_empty", "is_not_empty"):
        return f"{col} {KINDS[kind].lower()}"
    if kind == "is_one_of":
        return f"{col} is one of {', '.join(value_text(v, first) for v in _rule_values(rule))}"
    if kind == block.SCALE:
        return f"{col}: colour scale, " + " → ".join(SCALE_NAMES.get(c.lower(), c) for c in rule.get("colours") or [])
    return f"{col}: {rule.get('sql', '')}"


def header(name: str, columns: dict) -> str:
    """The text the column's header shows (its header text, a text, else its name)."""
    text = columns.get(name, {}).get("header")
    return text if isinstance(text, str) else name


def effect(rule: dict) -> str:
    parts = [f"fill {_in_box(rule['fill'])}" if "fill" in rule else "",
             f"text {_in_box(rule['color'])}" if "color" in rule else "",
             "bold" if rule.get("bold") else "", "italic" if rule.get("italic") else "",
             _in_box(rule["line"]) if rule.get("line", "none") != "none" else ""]
    return ("whole row " if rule.get("row") else "") + (", ".join(p for p in parts if p) or "no change yet")


def format_summary(number: dict) -> str:
    """A column's number format in words, as the Format row names it: Number, 2 decimals, rounded."""
    form, ends = number.get("format"), "cut" if number.get("rounding") == "cut" else "rounded"
    decimals = number.get("decimals", 2)
    places = f"{_short(decimals)} decimal{'s' * (decimals != 1)}, {ends}"
    if form in ("number", "percent"):
        return f"{FORMATS[form]}, {places}"
    if form == "currency":
        return f"Currency {_in_box(number.get('symbol', '$'))}, {places}"
    if form == "custom":
        return f"Custom {_in_box(number.get('custom', '{:,.2f}'))}, {ends}"
    return FORMATS.get(form, _in_box(form))


def _of_kind(rule: dict, kind: str) -> dict:
    """The rule made a rule of `kind`: a colour scale on its first column only, never the whole row, of Excel's three
    colours unless it has its own, keeping nothing else (Validate refuses another kind's values or look on a scale);
    another kind without a scale's colours and numbers."""
    if kind == block.SCALE:
        kept = {"columns": (rule.get("columns") or [])[:1], "colours": rule.get("colours") or list(block.EXCEL_SCALE)}
        rule.clear()
        rule.update(kept)
    else:
        for key in ("colours", *block.SCALE_PLACES):
            rule.pop(key, None)
    rule["kind"] = kind
    return rule


def check_table_lines(rule: dict) -> list[str]:
    """The Check Table line the rule runs on each of its columns ([]: it lacks a value, or has one Validate refuses)."""
    rule = {k: v for k, v in rule.items() if k in block._RULE and block._RULE[k](v) is None}
    try:
        return [block._LINES[rule["kind"]][0](_q(c), rule) for c in rule["columns"]]
    except (KeyError, TypeError, AttributeError):  # (a value of another type)
        return []


# --- the sample -------------------------------------------------------------------------------------------------------

class Sample(Page):
    """The email's page of the first rows, at its real size (px everywhere: Ctrl + does not zoom it), laid out
    EMAIL_WIDTH wide. A press on a cell of the Stylizer's table calls picked(its column, the totals row it is in from 1
    or None, the event), elsewhere picked(None, None, the event); a right-click on a cell of the header or the body
    opens menu_for(its column). `at` is where it is scrolled to, kept as Properties is built again."""

    def __init__(self, at: list[int]):
        super().__init__()
        self.setAccessibleName("Sample")
        self.setLineWrapMode(QTextEdit.FixedPixelWidth)
        self.setLineWrapColumnOrWidth(EMAIL_WIDTH)
        self.at, self.rows, self.outline = at, 0, (None, [])  # the body rows shown; (scope, columns) outlined
        self.picked = self.menu_for = None
        for i, bar in enumerate((self.horizontalScrollBar(), self.verticalScrollBar())):  # (your scrolling only, not
            # Qt's as it lays the page out or shows the cursor: that goes back to `at`)
            bar.actionTriggered.connect(lambda _, i=i, bar=bar: self.at.__setitem__(i, bar.sliderPosition()))
            bar.rangeChanged.connect(self._go_back)

    def _go_back(self):
        self.horizontalScrollBar().setValue(self.at[0])
        self.verticalScrollBar().setValue(self.at[1])

    def showEvent(self, e):
        super().showEvent(e)  # (which scrolls to the cursor, at the start)
        self._go_back()

    def show_page(self, page: str):
        super().show_page(page)
        high = self.document().size().height() + 2 * self.frameWidth() + self.horizontalScrollBar().sizeHint().height()
        self.setFixedHeight(min(math.ceil(high), 460))
        self._go_back()

    def cell_at(self, point) -> tuple[int | None, int | None]:
        """(the column of the Stylizer's table under `point`, None on the email's layout around it or on "no rows"; the
        totals row it is in, from 1, None in the header and the body: the rows under the body are totals rows)."""
        cursor = self.cursorForPosition(point)
        table = cursor.currentTable()
        if table is None or not isinstance(table.parentFrame(), QTextTable):  # (the layout table, not the data's)
            return None, None
        cell, body = table.cellAt(cursor), max(self.rows, 1)  # (no rows: the one "no rows" line)
        if not cell.isValid():
            return None, None
        if cell.row() > body:
            return cell.column(), cell.row() - body
        return (cell.column() if cell.row() <= self.rows else None), None

    def mousePressEvent(self, e):
        if self.picked is None or e.button() not in (Qt.LeftButton, Qt.RightButton):
            return super().mousePressEvent(e)
        self.picked(*self.cell_at(e.position().toPoint()), e)

    def mouseDoubleClickEvent(self, e):
        self.mousePressEvent(e)  # (a second click selects, as the first; it never selects a word)

    def contextMenuEvent(self, e):
        at, total = self.cell_at(e.pos())
        if at is None or total is not None or self.menu_for is None:
            return super().contextMenuEvent(e)
        self.menu_for(at).exec(e.globalPos())

    def paintEvent(self, e):
        """The selection's outline: drawn over the sample only, never in the email."""
        super().paintEvent(e)
        painter = QPainter(self.viewport())
        painter.setPen(QPen(QColor(OUTLINE), 2))
        for rect in self._outlined():
            painter.drawRect(rect.translated(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value()))
        painter.end()

    def _outlined(self) -> list[QRectF]:
        """Around the outlined columns, or rows, of the Stylizer's table (in the document)."""
        scope, columns = self.outline
        tables = [t for f in self.document().rootFrame().childFrames() for t in f.childFrames()
                  if isinstance(t, QTextTable)]
        if scope is None or not tables:
            return []
        table, layout = tables[0], self.document().documentLayout()

        def corner(r: int, c: int) -> QPointF:
            f = table.cellAt(r, c).format().toTableCellFormat()
            text = layout.blockBoundingRect(table.cellAt(r, c).firstCursorPosition().block()).topLeft()
            return text - QPointF(f.leftPadding() + f.leftBorder(), f.topPadding() + f.topBorder())

        def end(r: int, c: int) -> QPointF:
            """Where cell (r, c)'s right and bottom borders end: the table's own edge, which its frame's box (drawn
            from the first cell's text) passes by the padding."""
            f = table.cellAt(r, c).format().toTableCellFormat()
            text = layout.blockBoundingRect(table.cellAt(r, c).lastCursorPosition().block()).bottomRight()
            return text + QPointF(f.rightPadding() + f.rightBorder(), f.bottomPadding() + f.bottomBorder())

        last_row, last_column, gap = table.rows() - 1, table.columns() - 1, table.format().cellSpacing()
        xs = [corner(0, c).x() for c in range(table.columns())] + [end(0, last_column).x()]
        ys = [corner(r, 0).y() for r in range(table.rows())] + [
            max(end(last_row, c).y() for c in range(table.columns()))]  # (its tallest cell)
        if scope == "columns":
            return [QRectF(QPointF(xs[c], ys[0]), QPointF(xs[c + 1] - gap * (c < last_column), ys[-1]))
                    for c in columns]
        body = min(1 + max(self.rows, 1), len(ys) - 1)  # (where the totals rows start)
        top, bottom = {"header": (0, 1), "table": (0, -1), "totals": (body, -1)}.get(scope, (min(1, len(ys) - 1),
                                                                                           body))
        return [QRectF(QPointF(xs[0], ys[top]), QPointF(xs[-1], ys[bottom] - gap * (0 < bottom <= last_row)))]


def _for_table(settings: dict, names: list[str]) -> dict:
    """The settings the sample applies: less what names a column the table lacks (kept in the flow, the lists saying
    "not in this table") and rules Validate refuses (one being set up)."""
    shown = {**settings, "columns": {k: v for k, v in settings["columns"].items() if k in names},
             "order": [n for n in settings["order"] if n in names],
             "totals_rows": [{n: c for n, c in row.items() if n in names} for row in settings["totals_rows"]]}
    refused = block.TableStylizer.problems
    shown["rules"] = [r for r in settings["rules"] if not refused({**shown, "rules": [r]}, {}, set())
                      and all(c in names for c in r["columns"])]
    return shown


def form_settings(config: dict) -> dict:
    """The block's settings as its form shows them: each as Validate reads it, or as written where Validate refuses
    it (Properties' error line names it); a map or a list written as something else shows as unset, within a setting
    too (the widgets show a value of another type as unset)."""
    cls, settings = block.TableStylizer, {}
    for key, f in cls.config.items():
        written = {key: config[key]} if key in config else {}
        try:
            value = block_config(cls, BlockSpec(id="", type=cls.type_id, config=written))[key]
        except ValueError:
            value = config[key]
        if isinstance(f.default, (dict, list)) and not isinstance(value, type(f.default)):
            value = f.default
        settings[key] = _maps_in(key, copy.deepcopy(value))
    return settings


def _texts(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


_RULE_LISTS = {"columns": _texts, "colours": lambda v: block._scale_colours(v) is None}  # a rule's: the shape of each


def _maps_in(key: str, value):
    """A setting less the maps and lists in it written as something else: a look's border, a column (named by a
    text), its number format, a rule, a rule's columns or colours (columns "x"), the order. A rule's other values stay,
    so that a change writes back what the file has."""
    if key in block._LEVELS:
        return {k: v for k, v in value.items() if k != "border" or isinstance(v, dict)}
    if key == "columns":
        return {name: {k: v for k, v in column.items() if k != "number" or isinstance(v, dict)}
                if isinstance(column, dict) else {} for name, column in value.items() if isinstance(name, str)}
    if key == "rules":
        return [{k: v for k, v in rule.items() if k not in _RULE_LISTS or _RULE_LISTS[k](v)}
                if isinstance(rule, dict) else {} for rule in value]
    if key == "totals_rows":
        return [{n: c for n, c in row.items() if isinstance(n, str) and isinstance(c, dict)}
                if isinstance(row, dict) else {} for row in value]
    return value if key != "order" or _texts(value) else []


def _refused(settings: dict) -> bool:
    """Whether Validate refuses the settings, their rules aside (the sample leaves out a rule it refuses)."""
    cls = block.TableStylizer
    try:
        config = block_config(cls, BlockSpec(id="", type=cls.type_id, config={**settings, "rules": []}))
    except ValueError:
        return True
    return bool(cls.problems(config, {}, set()))


def sample_page(path: str, settings: dict, look: dict | None = None) -> tuple[str, list[str], set[str], str, int]:
    """(the email's page of the table's first rows, as the block's settings style them over the Table look in
    Settings, `look`; the table's columns; those holding numbers, which the email puts right; a line to show under it;
    the rows it shows). Reads only those rows:
    a rule reading other rows (a subquery) is worked out on them, the line under the sample saying so (OTHER_ROWS);
    the totals rows, as the email's, are of every row."""
    table = Table(Path(path))
    names = list(table.schema)
    numbers = {name for name, kind in table.schema.items() if kind.is_numeric()}
    settings = _for_table(settings, names)
    if _refused(settings):
        return "", names, numbers, NOT_RIGHT, 0
    first = settings["first_rows"]
    cut = bool(first) and first <= SAMPLE_ROWS  # (then the email shows these rows and its note too)
    frame = table.scan().head(first if cut else SAMPLE_ROWS).collect()
    total, said = table.num_rows, ""
    written = min(first, total) if first else total  # (the rows the email shows, and its rules see)
    if frame.height < written:
        said = f"Showing the first {frame.height} rows"
    try:
        shown = block._shown(settings, names)
    except Failed as e:
        return "", names, numbers, str(e), 0
    marks = {}
    if settings["rules"]:  # (checked on no rows too, as the run checks them)
        with tempfile.TemporaryDirectory() as folder:
            try:
                marks = block._marks(frame, settings, Path(folder),  # (a colour scale's ends: of the email's rows)
                                     table.scan().head(first) if first else table.scan())
            except Failed as e:
                said = f"{said}\n{e}".strip()
    if frame.height < written and any(r["kind"] == "sql" and block._subquery(r["sql"]) for r in settings["rules"]):
        said = f"{said}\n{OTHER_ROWS}"
    try:
        totals = block.totals_texts(table, settings, shown)
    except Failed as e:  # (a metric the column's kind has not)
        totals, said = [], f"{said}\n{e}".strip()
    page = styled_table(frame.select(shown), settings, marks, total if cut else frame.height, totals, look)
    return email_document(page), names, numbers, said, frame.height


def header_page(names: list[str], settings: dict, look: dict | None = None) -> str:
    """The page of the header row alone (before the first run: the rows are not known)."""
    settings = _for_table(settings, names)
    frame = pl.DataFrame(schema={n: pl.String for n in names}).select(block._shown(settings, names))
    page = styled_table(frame, settings, {}, 0, look=look)
    return email_document(page[:page.index("</tr>") + len("</tr>")] + "</table>")


# --- importing a look from a file (TS-12) -----------------------------------------------------------------------------

def _outcome(work):
    try:
        return work()
    except Exception as e:  # (shown as why nothing was imported)
        return e


def window_over(widget: QWidget) -> bool:
    """Whether a window is open over the one `widget` is in: it may have been opened from one of the form's buttons
    (Other colour…, a file's), and would go with it if the form was built again before you answer it."""
    return QApplication.activeModalWidget() not in (None, widget.window())


def _in_background(parent: QWidget, work, then):
    """work() run off the GUI thread, the editor working on; then(its result, or what it raised) back on it, once no
    window is open over the form. The timer that waits is the panel's: Properties may be built again meanwhile."""
    done = []
    thread = threading.Thread(target=lambda: done.append(_outcome(work)), daemon=True)
    timer = QTimer(parent)

    def look():
        if done and not window_over(parent):
            timer.stop()
            timer.deleteLater()
            then(done[0])

    timer.timeout.connect(look)
    thread.start()
    timer.start(50)


def _which_table(parent: QWidget, name: str, tables: list[str], then):
    """Asks which of the file's tables to take the look of: then(its index), or then(None) when cancelled."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Which table?")
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    layout = QVBoxLayout(dialog)
    asked = QLabel(f"{name} has {len(tables)} tables. Take the look of:")
    asked.setTextFormat(Qt.PlainText)
    layout.addWidget(asked)
    choices = QListWidget()
    choices.addItems(tables)
    choices.setCurrentRow(0)
    choices.itemDoubleClicked.connect(dialog.accept)
    layout.addWidget(choices)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.accepted.connect(lambda: then(choices.currentRow()))
    dialog.rejected.connect(lambda: then(None))
    dialog.show()


def _import_said(found, name: str, which: str, reader: str, undo: str, unchanged: str) -> dict:
    """What an import of the file `name` says (`found`: the look taken, or why nothing was: an exception); `reader`
    never reads the file again; `undo` puts it back, else it is `unchanged`."""
    if isinstance(found, look_import.Imported):
        return {"title": f"Imported the look of {name}", "taken": found.taken, "not_taken": found.not_taken,
                "after_title": f"{which}. Taken once: {reader} never reads the file again.", "undo": undo}
    why = str(found) if isinstance(found, look_import.Refused) else \
        f"Nothing imported from {name}: {type(found).__name__}: {found}"
    return {"title": why, "after_title": "", "taken": "", "not_taken": getattr(found, "not_taken", {}),
            "undo": unchanged}


def _imported(info: dict, seen=None) -> QFrame:
    """What the last import took, or why it took nothing, and each thing it did not take with why; OK (`seen`), if
    given."""
    frame = QFrame()
    frame.setFrameShape(QFrame.StyledPanel)
    layout = QVBoxLayout(frame)
    title = QLabel(f"<b>{html.escape(info['title'])}</b>{html.escape(info['after_title'])}", textFormat=Qt.RichText)
    title.setWordWrap(True)
    layout.addWidget(title)
    lines = [info["taken"], *(["Not taken:"] if info["not_taken"] else []),
             *(f"• {what} – {why}" for what, why in info["not_taken"].items())]
    for line in filter(None, lines):
        label = QLabel(line)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
    if seen is None:
        layout.addWidget(_muted(info["undo"]))
    else:
        ok = QPushButton("OK")
        ok.clicked.connect(seen)
        layout.addWidget(_line(_muted(info["undo"]), ok))
    return frame


class _Import:
    """One import, from the file picked to what it gave: the look set as one step of Undo, or why nothing was. It holds
    the flow and the block it was started for (Properties may show another one meanwhile)."""

    def __init__(self, panel, path: str):
        self.panel, self.doc, self.block_id, self.path = panel, panel.doc, panel.block_id, Path(path)
        self.state, self.mine = panel.stylizer_state, (panel.doc, panel.block_id)
        self.table_look = panel.stylizer.look  # (the Table look in Settings, under the block's own)

    def start(self):
        self.state.pop("imported", None)
        self.state["importing"] = self.path.name
        self._show()
        _in_background(self.panel, lambda: look_import.read(self.path), self._read)

    def _read(self, reference):
        if isinstance(reference, Exception):
            self._end(reference)
        elif len(reference.tables) == 1:
            self._take(reference, 0)
        else:
            _which_table(self.panel.window(), self.path.name, reference.tables,
                         lambda which: self._end(None) if which is None else self._take(reference, which))

    def _take(self, reference, which: int):
        count = len(reference.tables)
        which_said = " (its only table)" if count == 1 else f" (table {which + 1} of {count})"
        _in_background(self.panel, lambda: look_import.look(reference, which).over(self.table_look),
                       lambda found: self._end(found, which_said))

    def _end(self, found, which: str = ""):
        """found: the look taken, why nothing was (an exception), or None (no table chosen)."""
        if self.state.get("for") == self.mine:
            self.state.pop("importing", None)
            if found is not None:
                self.state["imported"] = _import_said(found, self.path.name, which, "the flow",
                                                      "Undo (Ctrl+Z) puts the look back as it was.",
                                                      "The flow is as it was.")
        if isinstance(found, look_import.Imported) and self.block_id in self.doc.blocks:
            values = {scope: copy.deepcopy(found.settings.get(scope)) for scope in look_import.SCOPES}
            if self._shown():
                editor = self.panel.stylizer
                editor.in_place = True  # (Properties is built again below, once: not also as the canvas shows it)
                try:
                    self.panel._commit(lambda: self.doc.set_block_values(self.block_id, values))
                finally:
                    editor.in_place = False
            else:
                self.doc.set_block_values(self.block_id, values)
        self._show()

    def _shown(self) -> bool:
        return self.panel.stylizer is not None and (self.panel.doc, self.panel.block_id) == self.mine

    def _show(self):
        if self._shown():
            self.panel.stylizer.rebuild()


# --- the editor -------------------------------------------------------------------------------------------------------

class StylizerEditor(QWidget):
    """The Table Stylizer's settings in Properties. `panel` is Properties: its doc, block, block_info (the runs'
    results the canvas shows) and stylizer_state (which column, rule and More… are open, what the sample's clicks
    selected and where it is scrolled to: kept as it is built again; never in the flow)."""
    type_id = block.TableStylizer.type_id
    has_columns = True  # (the Table look in Settings has none: no column's wrap or width in More…)

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.settings = form_settings(panel.doc.settings(panel.block_id))
        try:
            self.look = block.table_look(panel.home)  # (under the settings, as in the email)
        except (ValueError, OSError):  # (Validate says what is wrong in it; the run fails)
            self.look = {}
        state = panel.stylizer_state
        if state.get("for") != (panel.doc, panel.block_id):
            state.clear()
            state["for"] = (panel.doc, panel.block_id)
        self.state = state
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.above, self.sample, self.said = _muted(""), Sample(state.setdefault("scroll", [0, 0])), _muted("")
        self.sample.picked, self.sample.menu_for = self._picked, self._menu
        layout.addWidget(self.above)
        layout.addWidget(self.sample)
        layout.addWidget(self.said)
        self.names = self.shown = None  # the table's columns (None: not known); the file shown
        self.show_sample()
        if self.state.get("scope"):  # (the style bar and its More… under the sample: what its clicks selected)
            layout.insertWidget(2, self._style_bar())
            if self.state.get("more") and not self._more_by_list():
                layout.insertWidget(3, self._more_box())
        layout.addWidget(self._table_box())
        layout.addWidget(self._columns_box())
        layout.addWidget(self._totals_box())
        layout.addWidget(self._rules_box())
        layout.addWidget(self._rows_box())

    # --- writing a change ---------------------------------------------------------------------------------------------

    def change(self, key: str, edit, rebuild: bool = True):
        """Write the setting `key` as edit(a copy of it) leaves it, as one step of Undo; then show the flow as it is
        (rebuild False: only the sample, the form's boxes kept as they are, still to be used)."""
        value = copy.deepcopy(self.settings[key])
        edit(value)
        at = self.panel.verticalScrollBar().value()
        self.in_place = not rebuild  # (Properties is not built again as the canvas shows the change)
        try:
            self.panel._set(key, _pruned(value) if value not in ({}, []) else None)
        finally:
            self.in_place = False
        if rebuild:
            self.rebuild(at)
        else:
            self.settings[key] = value
            self.show_sample()

    def rebuild(self, at: int | None = None):
        """Properties built again, scrolled where it is (`at`: where it was before a change, which the canvas, showing
        the change, built it again for). Its boxes show a turn later: then, laid out, it scrolls back."""
        bar = self.panel.verticalScrollBar()
        at = bar.value() if at is None else at
        self.panel.refresh()
        QTimer.singleShot(0, lambda: (QApplication.sendPostedEvents(None, QEvent.LayoutRequest), bar.setValue(at)))

    def put(self, key: str, path: tuple, value):
        """Set settings[key][path...] to value (None: unset it, so Taskloom's own look shows)."""
        self.change(key, lambda setting: _place(setting, path, value))

    def holding(self, box, key: str, paths: list[tuple], line: dict | None = None, part: str = "",
                rebuild: bool = True):
        """`box`, which writes settings[key] at `paths`, able to set again what was set there (field_undo): not set
        what was not, whatever number it showed then. For the `part` of a line (its width) that is written with all of
        the `line` the box shows: only the part goes back where the rest was changed since."""
        def held():
            before = [_at(self.settings[key], path) for path in paths]
            if not part or any(value != line for value in before):  # (else the part, typed, sets the same)
                return line, copy.deepcopy(before)

        def hold(what):
            line, before = what

            def edit(setting):
                for path, value in zip(paths, before):
                    now = _at(setting, path)
                    if part and {**line, **(now or {}), part: 0} != {**line, part: 0}:
                        value = {**now, part: {**line, **(value or {})}[part]}
                    _place(setting, path, copy.deepcopy(value))

            self.change(key, edit, rebuild)

        box.held, box.hold = held, hold
        return box

    def cards(self, form: QFormLayout, key: str, by_label: dict | None = None):
        """Each labelled row of `form` shows a card, as Properties' other rows do, when the mouse rests on its label or
        an input: the row's label, what the setting it changes is for (`by_label`: that setting by the row's label;
        else `key`), and Learn more."""
        cls = block.TableStylizer
        for r in range(form.rowCount()):
            field = form.itemAt(r, QFormLayout.FieldRole)
            widget = field and field.widget()
            label = widget and form.labelForField(widget)  # (as Properties' rows: its card stays with it)
            if not label or not label.text():
                continue  # (a heading across the form, or a row going on from the one above)
            setting = (by_label or {}).get(label.text(), key)
            inputs = [widget] if isinstance(widget, INPUTS) else [w for w in widget.children() if isinstance(w, INPUTS)]
            self.panel._help(label, inputs, label.text().removesuffix(":"), cls.config[setting].help, "",
                             docs.field_href(cls, setting))

    # --- the sample ---------------------------------------------------------------------------------------------------

    def _source(self) -> tuple[str | None, list[str] | None, str, str | None]:
        """(the Parquet file of the table coming in, as the canvas shows its block's result; its columns when its block
        knows them before a run; that block; when its run made the file). While that block runs again, the table the
        sample showed last."""
        sources = self.panel._sources().get("table") or []
        if not sources:
            return None, None, "", None
        source, port = sources[0].split(".", 1)
        info = self.panel.block_info.get(source) or {}
        path, finished = (info.get("tables") or {}).get(port), info.get("finished")
        last = self.state.get("table") or (None, None, None)
        if path is None and info.get("status") in (None, "running") and last[0] == sources[0]:
            path, finished = last[1:]  # (its block is running again: it has no result yet)
        self.state["table"] = (sources[0], path, finished)
        cls = self.panel.registry.get((self.panel.doc.blocks.get(source) or {}).get("type"))
        output = getattr(cls, "outputs", {}).get(port)
        return path, list(getattr(output, "columns", ())) or None, source, finished

    def show_sample(self, only_new: bool = False) -> bool:
        """Show the sample as the table and the settings are now (only_new: only if the table is another one); True
        when the table's columns changed."""
        path, known, source, finished = self._source()
        if only_new and path == self.shown:
            return False
        self.shown = path
        page, names, said, self.sample.rows, above = "", known, NO_RUN, 0, "Sample"
        self.numbers, self.kinds = set(), {}  # (the table's columns holding numbers, each one's kind: before a run,
        # not known)
        if path is not None:
            try:
                page, names, self.numbers, said, self.sample.rows = sample_page(path, self.settings, self.look)
                table = Table(Path(path))
                total, self.kinds = table.num_rows, {n: block.column_kind(k) for n, k in table.schema.items()}
            except Exception as e:  # (a run's files cleaned up as Keep runs says, or a table that cannot be read)
                page, names, said = "", None, f"Cannot show the sample: {e}"
            if page:
                at = dt.datetime.fromisoformat(finished) if finished else None
                when = f" ({DATE_FORMATS['8 Dec 2026'](at)}, {at:%H:%M})" if at else ""
                above = (f"Sample: the table from {source} ({total} row{'s' * (total != 1)}), as its last run gave "
                         f"it{when}, laid out {EMAIL_WIDTH} px wide as in a reading pane: scroll sideways for the rest. "
                         "Click a cell or a header to style its column (Ctrl or Shift for more); right-click for rules.")
        elif known and _refused(self.settings):
            said = NOT_RIGHT
        elif known:
            try:
                page = header_page(known, self.settings, self.look)
                above = (f"Sample: {source} names its columns before it runs, so they are shown; its rows come with "
                         "the first run. Click a header to style its column.")
            except Failed as e:  # (every column hidden: the run fails saying so)
                said = str(e)
        self.above.setText(above)
        self.sample.setVisible(bool(page))
        self.sample.show_page(page)
        self.said.setText(said)
        self.said.setVisible(bool(said))
        changed, self.names = names != self.names, names
        shown, scope = self._shown_names(), self.state.get("scope")
        self.sample.outline = (scope, [shown.index(n) for n in self.state.get("cols") or [] if n in shown])
        return changed

    # --- Table settings -----------------------------------------------------------------------------------------------

    def _look(self, scope: str, key: str, column: str | None = None):
        """What `scope` shows of `key`: as set there, else as set for the whole table, else as the Table look in
        Settings sets them, else Taskloom's own (in `column`, numbers right, as the email puts them)."""
        typed = [{"align": "right"}] if column in self.numbers else []
        levels = (self.settings[scope], self.settings["table"], self.look.get(scope, {}), self.look.get("table", {}),
                  TABLE_LOOK[scope], *typed, TABLE_LOOK["table"])
        return next((level[key] for level in levels if key in level), None)

    def _table_box(self) -> QGroupBox:
        box = QGroupBox("Table settings")
        layout = QVBoxLayout(box)
        layout.addWidget(self._import_line())
        if self.state.get("imported"):
            layout.addWidget(_imported(self.state["imported"], self._imported_seen))
        form = QFormLayout()
        layout.addLayout(form)
        font = _fonts(_in_box(self._look("table", "font")), lambda name: self.put("table", ("font",), name))
        size = _spin(self._look("table", "size"), 6, 72, lambda v: self.put("table", ("size",), v))
        form.addRow("Font:", _line(self.holding(font, "table", [("font",)]), self.holding(size, "table", [("size",)])))
        form.addRow("Text:", _line(colour_button("Colour", self._look("table", "color"),
                                                 lambda c: self.put("table", ("color",), c), "Text colour",
                                                 "as the email")))
        form.addRow("Padding:", self._padding())
        border = {**TABLE_LOOK["table"]["border"], **self._look("table", "border")}
        form.addRow("Borders:", _line(
            _combo(BORDERS, self._look("table", "borders"), lambda v: self.put("table", ("borders",), v)),
            self.holding(_spin(border["width"], 0, 8, lambda v: self._set_border("width", v)),
                         "table", [("border",)], border, "width")))
        form.addRow("", _line(
            colour_button(border["color"], border["color"], lambda c: self._set_border("color", c), "Border colour"),
            _combo({s: s for s in ("solid", "dashed", "dotted", "double")}, border["style"],
                   lambda v: self._set_border("style", v))))
        form.addRow("", _line("Space between cells", self._cell_space()))
        self._header_rows(form)
        stripes = {**self.look.get("stripes", {}), **self.settings["stripes"]}.get("fill", STRIPE)
        form.addRow("Rows:", _line(
            _tick("Stripes", stripes != "none", lambda on: self.put("stripes", ("fill",), None if on else "none")),
            colour_button("Fill", stripes, lambda c: self.put("stripes", ("fill",), c), "Stripes' fill")))
        form.addRow("Table:", _line(
            _combo({"fit": "Fit the text", "full": "Full width"}, self._look("table", "width"),
                   lambda v: self.put("table", ("width",), v)),
            _combo({"left": "Left", "center": "Centre"}, self._look("table", "position"),
                   lambda v: self.put("table", ("position",), v))))
        self.cards(form, "table", {"Header row:": "header", "Rows:": "stripes"})
        return box

    def _import_line(self) -> QWidget:
        """The button that takes the look of a table from a file (TS-12), and, while it does, which file."""
        button = QPushButton("Import look from file…")
        button.setToolTip("Take the look of a table from a .css, .html, .eml or Outlook .msg file, once: the flow "
                          "never reads the file again")
        importing = self.state.get("importing")
        button.setEnabled(not importing)
        button.clicked.connect(self._import)
        said = _muted(f"Importing the look of {importing}…" if importing else
                      ".css, .html, .eml or .msg: read once, never again")
        line = _line(button, said)
        line.layout().setStretchFactor(said, 1)
        return line

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import look from file", "",
                                              "Looks (*.css *.html *.htm *.eml *.msg);;All files (*)")
        if path:
            _Import(self.panel, path).start()

    def _imported_seen(self):
        self.state.pop("imported", None)
        self.rebuild()

    def _header_rows(self, form: QFormLayout):
        put = lambda key: lambda v: self.put("header", (key,), v)  # noqa: E731
        form.addRow("Header row:", _line(
            colour_button("Fill", self._look("header", "fill"), put("fill")),
            colour_button("Text", self._look("header", "color"), put("color"), none="as the table"),
            _tick("Bold", self._look("header", "bold"), put("bold"))))
        form.addRow("", _line(_combo(CASES, self._look("header", "case"), put("case"))))

    def _set_border(self, key: str, value):
        """A border is written whole: its width, style and colour (None: the Table look's, else Taskloom's own)."""
        own = {**TABLE_LOOK["table"]["border"], **self.look.get("table", {}).get("border", {})}
        self.change("table", lambda t: t.update(border={**own, **t.get("border", {}), key: own[key] if value is None
                                                        else value}))

    def _padding(self) -> QWidget:
        """One number for the four sides that have it; else each side's, and a box reading "mixed" until a number typed
        in it is set on all four (TS-23)."""
        px = [self._look("table", f"padding_{side}") for side in SIDES]
        marks = [(n, type(n) is bool) for n in px]  # (true and false are no numbers, though Python counts them 1 and 0)
        same = marks.count(marks[0]) == len(marks)
        box = _spin(px[0] if same else None, 0, 50, self._set_padding, unset="" if same else "mixed")
        self.holding(box, "table", [(f"padding_{side}",) for side in SIDES])
        said = QLabel("every side" if same else "The sides differ: " + ", ".join(
            f"{side} {_short(n)} px" for side, n in zip(SIDES, px)) + ". A number typed here sets all four.",
            wordWrap=True, textFormat=Qt.PlainText)
        line = _line(box, said)
        line.layout().setStretchFactor(said, 1)
        return line

    def _set_padding(self, px: int | None):
        if px is not None:  # (None: "mixed", nothing typed)
            self.change("table", lambda t: t.update({f"padding_{side}": px for side in SIDES}))

    def _cell_space(self) -> QSpinBox:
        """The space between the table's cells: in Table settings, and in More… beside its padding (the Table look's
        too)."""
        box = _spin(self._look("table", "cell_space"), 0, 20, lambda v: self.put("table", ("cell_space",), v))
        box.setAccessibleName("Space between cells")
        return self.holding(box, "table", [("cell_space",)])

    # --- Columns ------------------------------------------------------------------------------------------------------

    def _listed(self) -> list[str]:
        """The Columns list's names: in the order set (a name the table lacks too: it says "not in this table"), then
        the table's others, then those only a setting names."""
        ordered = list(self.settings["order"])
        listed = ordered + [n for n in self.names or [] if n not in ordered]
        return listed + [n for n in self.settings["columns"] if n not in listed]

    def _column_row(self, name: str) -> list[QTableWidgetItem]:
        column = self.settings["columns"].get(name, {})
        missing = self.names is not None and name not in self.names
        show = QTableWidgetItem()
        show.setCheckState(Qt.Checked if column.get("show", True) else Qt.Unchecked)
        items = [show, QTableWidgetItem(f"{name} ({NOT_HERE})" if missing else name),
                 QTableWidgetItem(header(name, self.settings["columns"])),
                 QTableWidgetItem(_in_box(column.get("align", self._look("body", "align", name)))),
                 QTableWidgetItem(next((t for k, t in FORMATS.items() if k == column.get("number", {}).get(
                     "format")), "")),
                 QTableWidgetItem("one line" if column.get("wrap") == "one_line" else "wrap"),
                 QTableWidgetItem(f"{_short(column['width'])} px" if "width" in column else "auto")]
        for i, item in enumerate(items):
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | (Qt.ItemIsEditable if i == 2 else Qt.NoItemFlags))
        return items

    def _columns_box(self) -> QGroupBox:
        box = QGroupBox("Columns")
        layout = QVBoxLayout(box)
        listed = self._listed()
        view = QTableWidget(len(listed), 7)
        view.setHorizontalHeaderLabels(["Show", "Column", "Header text", "Align", "Format", "Wrap", "Width"])
        view.verticalHeader().hide()
        view.setSelectionBehavior(QAbstractItemView.SelectRows)
        view.setSelectionMode(QAbstractItemView.SingleSelection)
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        shown = [n for n in listed if self.settings["columns"].get(n, {}).get("show", True)]
        for r, name in enumerate(listed):
            for c, item in enumerate(self._column_row(name)):
                view.setItem(r, c, item)
            if shown != [name]:  # (at least one column stays shown)
                view.item(r, 0).setFlags(view.item(r, 0).flags() | Qt.ItemIsUserCheckable)
        if self.state.get("column") in listed:
            view.setCurrentCell(listed.index(self.state["column"]), 1)
        view.setFixedHeight(view.horizontalHeader().sizeHint().height() + 2 * view.frameWidth()
                            + sum(view.rowHeight(r) for r in range(len(listed))) + 2)
        view.currentCellChanged.connect(lambda r, *_: self.state.update(column=listed[r]))
        view.itemChanged.connect(lambda item: self._column_changed(listed[item.row()], item))
        layout.addWidget(view)
        more = QPushButton("More…")
        more.setAccessibleName("More for the column")
        more.clicked.connect(self._open_more)
        layout.addWidget(_line(QPushButton("▲", clicked=lambda: self._move(-1)),
                               QPushButton("▼", clicked=lambda: self._move(1)), more))
        if self._more_by_list():
            layout.addWidget(self._more_box())
        layout.addWidget(_muted("Columns are found by the data's name (Column); the table shows Header text "
                                "(double-click to type it). Untick Show to leave a column out: its rules still "
                                "see it."))
        return box

    def _column_changed(self, name: str, item: QTableWidgetItem):
        if item.column() == 0:
            self.put("columns", (name, "show"), None if item.checkState() == Qt.Checked else False)
        elif item.column() == 2:
            text = item.text().strip()
            self.put("columns", (name, "header"), None if text in ("", name) else text)

    def _move(self, step: int):
        listed, name = self._listed(), self.state.get("column")
        if name not in listed or not 0 <= listed.index(name) + step < len(listed):
            return
        at = listed.index(name)
        listed[at], listed[at + step] = listed[at + step], listed[at]
        known = set(self.names or []) | set(self.settings["order"])
        self.change("order", lambda order: order.__setitem__(slice(None), [n for n in listed if n in known]))

    def _open_more(self):
        """More… for the column selected in the list, right under the list (TS-19); it is selected in the sample too."""
        column = self.state.get("column")
        if column in self._listed():
            self.state.update(anchor=column, more="list")
            self._pick([column])

    def _more_by_list(self) -> bool:
        """Whether More… is open under the Columns list, whose More… opened it, not under the style bar."""
        return self.state.get("more") == "list" and self.state.get("scope") == "columns"

    # --- More… for what is selected: every look setting, and a column's number format (TS-2, TS-11, TS-13) ----------

    def _more_box(self) -> QFrame:
        scope = self.state["scope"]
        title = ", ".join(map(self._header, self.state["cols"])) if scope == "columns" else SCOPES[scope].lower()
        frame = QFrame(frameShape=QFrame.StyledPanel, accessibleName="More")
        frame.typing_of = scope, *(self.state["cols"] if scope == "columns" else ())
        layout = QVBoxLayout(frame)
        close = QToolButton(text="×", autoRaise=True, clicked=lambda: (self.state.update(more=False), self.rebuild()))
        layout.addWidget(_line(QLabel(f"<b>More for {html.escape(title)}</b>"), close))
        rows = QWidget(enabled=scope != "stripes")  # (the stripes have a fill only: the bar's)
        form = QFormLayout(rows)
        form.setContentsMargins(0, 0, 0, 0)
        if scope == "columns":
            self._number_rows(form)
        self._text_rows(form)
        self._cell_rows(form, scope)
        self._border_rows(form, scope)
        self.cards(form, scope)
        layout.addWidget(rows)
        return frame

    def _text_rows(self, form: QFormLayout):
        style = lambda key: lambda v: self._style({key: v})  # noqa: E731
        form.addRow(QLabel("<b>Text</b>"))
        font = _fonts(_in_box(self._now("font")), style("font"))
        form.addRow("Font:", self._styling(font, "font"))
        form.addRow("Size:", self._styling(_spin(self._now("size"), 6, 72, style("size")), "size"))
        italic = QToolButton(text="I", checkable=True, checked=bool(self._now("italic")), accessibleName="Italic",
                             toolTip="Italic")
        italic.toggled.connect(style("italic"))
        form.addRow("Style:", _line(italic))
        form.addRow("Case:", _combo(CASES, self._now("case"), style("case")))
        form.addRow("Letter spacing:", self._styling(
            _spin(self._now("letter_spacing"), 0, 20, style("letter_spacing"), decimals=1), "letter_spacing"))
        form.addRow("Line height:", self._styling(
            _spin(self._now("line_height"), 8, 100, style("line_height"), unset="normal"), "line_height"))

    def _cell_rows(self, form: QFormLayout, scope: str):
        style = lambda key: lambda v: self._style({key: v})  # noqa: E731
        columns = scope == "columns"
        form.addRow(QLabel("<b>In the cell</b>"))
        form.addRow("Vertical:", _combo({v: v for v in ("top", "middle", "bottom")}, self._now("valign"),
                                        style("valign")))
        if self.has_columns:
            wrap = _combo({"wrap": "Wrap text", "one_line": "Keep on one line"}, self._now("wrap"), style("wrap"))
            wrap.setEnabled(columns)
            form.addRow("Wrap:", wrap)
        sides = []
        for side in SIDES:
            box = self._styling(_spin(self._now(f"padding_{side}"), 0, 50, style(f"padding_{side}")), f"padding_{side}")
            box.setAccessibleName(f"Padding {side}")
            box.setEnabled(not columns or side in ("left", "right"))  # (top and bottom: a row's, not a column's)
            sides += [side.capitalize(), box]
        form.addRow("Padding:", _line(*sides))
        if scope == "table":
            form.addRow("", _line("Space between cells", self._cell_space()))
        if self.has_columns:
            width = _spin(self._now("width") if columns else None, 1, 2000, style("width"), unset="auto")
            width.setEnabled(columns)
            form.addRow("Width:", self._styling(width, "width"))

    def _border_rows(self, form: QFormLayout, scope: str):
        table = scope == "table"
        form.addRow(QLabel("<b>Borders</b>"))
        pattern = _combo(BORDERS, self._look("table", "borders"), lambda v: self._style({"borders": v}))
        pattern.setEnabled(table)
        form.addRow("Pattern:", pattern)
        own = {**TABLE_LOOK["table"]["border"], **self._look("table", "border")}
        for side in SIDES:
            now = self._now(f"border_{side}")
            border = {**own, **(now if isinstance(now, dict) else {})}
            name = side.capitalize()

            def put(key: str, side=side, border=border):
                return lambda v: self._style({f"border_{side}": {**border, key: own[key] if v is None else v}})

            width = self._styling(_spin(border["width"], 0, 8, put("width")), f"border_{side}", border, "width")
            width.setAccessibleName(f"{name} border width")
            style = _combo({s: s for s in ("solid", "dashed", "dotted", "double")}, border["style"], put("style"))
            style.setAccessibleName(f"{name} border style")
            form.addRow(f"{name}:", _line(width, colour_button(border["color"], border["color"], put("color"),
                                                               f"{name} border colour"), style))
        form.addRow(QLabel("<b>Whole table</b> (with the scope The whole table)"))
        for label, choices, key in (("Width:", {"fit": "Fit the text", "full": "Full width"}, "width"),
                                    ("Position:", {"left": "Left", "center": "Centre"}, "position")):
            box = _combo(choices, self._look("table", key), lambda v, key=key: self._style({key: v}))
            box.setEnabled(table)
            form.addRow(label, box)

    def _number_rows(self, form: QFormLayout):
        number = self._number()
        put = lambda key: lambda v: self._style({("number", key): v})  # noqa: E731
        form.addRow(QLabel("<b>Number</b>"))
        form.addRow("Format:", _combo(FORMATS, number.get("format"), put("format")))
        decimals = _spin(number.get("decimals", 2), 0, 10, put("decimals"), "")
        rows = {"Decimals:": _line(self._styling(decimals, ("number", "decimals")),
                                   _tick("thousands separator", number.get("thousands", True), put("thousands"))),
                "Rounding:": _combo({"round": "Round (as Excel)", "cut": "Cut extra decimals"},
                                    number.get("rounding", "round"), put("rounding")),
                "Marks:": _combo({m: m for m in ("1,234.56", "1.234,56", "1 234,56")}, number.get("marks"),
                                 put("marks")),
                "Currency:": _line(self._symbol(number, lambda s: self._style({("number", "symbol"): s}, False)),
                                   _combo({"before": "before", "after": "after"}, number.get("symbol_at"),
                                          put("symbol_at"))),
                "Negatives:": _line(_combo({"minus": "-1,234.10", "brackets": "(1,234.10)"}, number.get("negatives"),
                                           put("negatives")),
                                    _tick("in red", number.get("negatives_red", False), put("negatives_red"))),
                "Percent:": _combo({"fraction": "0.955 shows 95.5 %",
                                    "hundred": "the values are already 0 to 100 (95.5 shows 95.5 %)"},
                                   number.get("percent"), put("percent")),
                "Date:": _line(_combo({d: d for d in block.DATES}, number.get("date"), put("date")),
                               _tick("with the time", number.get("time", False), put("time"))),
                "Custom:": self._custom(number, put)}
        used = {"number": {"Decimals:", "Rounding:", "Marks:"}, "currency": {"Decimals:", "Rounding:", "Marks:",
                "Currency:", "Negatives:"}, "percent": {"Decimals:", "Rounding:", "Marks:", "Percent:"},
                "date": {"Date:", "Custom:"}, "custom": {"Rounding:", "Custom:"}}.get(number.get("format"), set())
        for label, widget in rows.items():
            widget.setEnabled(label in used)
            form.addRow(label, widget)

    def _symbol(self, number: dict, chosen) -> QComboBox:
        box = _typed_list("$€£¥", _in_box(number.get("symbol", "$")), lambda s: chosen(s.strip() or None))
        return self._styling(box, ("number", "symbol"), rebuild=False)

    def _custom(self, number: dict, put) -> QLineEdit:
        key = "date_custom" if number.get("format") == "date" else "custom"
        box = QLineEdit(_in_box(number.get(key, "")), placeholderText="{:%d %b %Y, %H:%M}" if key == "date_custom"
                        else "{:,.2f} kg")
        box.editingFinished.connect(lambda: put(key)(box.text() or None))
        return self._styling(box, ("number", key))

    # --- clicks on the sample, the style bar and the right-click menu (TS-11) -----------------------------------------

    def _shown_names(self) -> list[str]:
        """The data names of the sample's columns, in the order it shows them."""
        try:
            return block._shown(_for_table(self.settings, self.names), self.names) if self.names else []
        except Failed:
            return []

    def _header(self, name: str) -> str:
        return header(name, self.settings["columns"])

    def _picked(self, at: int | None, total: int | None, event):
        """A press on the sample: on a cell, its column (Ctrl or Meta: one more or one less; Shift: the columns shown
        from the last plain or Ctrl click to it); on a totals cell, the totals rows, the bar showing that cell's list;
        elsewhere nothing. A right-click selects a column not selected."""
        shown = self._shown_names()
        name = shown[at] if at is not None and at < len(shown) else None
        if total is not None and name is not None:
            return self._pick([name], "totals", total=(total, name))
        cols = (self.state.get("cols") or []) if self.state.get("scope") == "columns" else []
        keys = event.modifiers()
        if event.button() == Qt.RightButton:
            if name is not None and name not in cols:
                self._pick([name], anchor=name)
        elif name is None:
            self._pick([], None)
        elif keys & (Qt.ControlModifier | Qt.MetaModifier):
            self._pick([c for c in cols if c != name] + ([] if name in cols else [name]), anchor=name)
        elif keys & Qt.ShiftModifier and self.state.get("anchor") in shown:
            a, b = sorted((shown.index(self.state["anchor"]), at))
            self._pick(shown[a:b + 1])
        else:
            self._pick([name], anchor=name)

    def _pick(self, cols: list[str], scope: str | None = "columns", anchor: str | None = None, total=None):
        """Select the columns `cols`, or a wider scope (None: nothing); the style bar shows what is selected (`total`:
        (k, a column's name), the totals cell clicked, whose list it shows)."""
        scope = scope if cols or scope not in ("columns", None) else None
        self.state.update(cols=cols, scope=scope, more=scope is not None and self.state.get("more"), total=total)
        if anchor is not None:
            self.state["anchor"] = anchor
        self.rebuild()

    def _menu(self, at: int) -> QMenu:
        """The sample's right-click menu on a column (picture 6)."""
        shown = self._shown_names()
        name = shown[at]
        head = self._header(name).replace("&", "&&")  # (Qt reads one & in an item's text as a shortcut mark)
        menu = QMenu(self.sample)
        menu.addAction("Add a rule for this column…").triggered.connect(lambda: self._add_rule_on(name))
        menu.addAction(f"Style this column ({head})").triggered.connect(lambda: self._pick([name]))
        hide = menu.addAction("Hide this column")
        hide.setEnabled(len(shown) > 1)  # (one column stays shown)
        hide.triggered.connect(lambda: self.put("columns", (name, "show"), False))
        menu.addSeparator()
        for scope, text in SCOPES.items():
            if scope == "totals" and not self.settings["totals_rows"]:
                continue
            menu.addAction(f"Select {text.lower()}").triggered.connect(lambda _=False, s=scope: self._pick([name], s))
        menu.addSeparator()
        menu.addAction(f"Clear the look of {head}").triggered.connect(lambda: self._clear(name))
        return menu

    def _clear(self, name: str):
        """The column's look and number format unset; its header text and Show kept."""
        self.change("columns", lambda columns: columns.__setitem__(name, {
            k: v for k, v in columns.get(name, {}).items() if k in ("header", "show")}))

    def _values(self, key: str) -> list:
        """What the selection shows of `key`: the scope's, or each selected column's (its own, else the body's)."""
        scope = self.state["scope"]
        if scope != "columns":
            return [self._look(scope, key)]
        return [self.settings["columns"].get(n, {}).get(key, None if key == "width" else self._look("body", key, n))
                for n in self.state["cols"]]  # (a column's width is not the table's)

    def _now(self, key: str):
        return self._values(key)[0]

    def _number(self) -> dict:
        return self.settings["columns"].get(self.state["cols"][0], {}).get("number", {})

    def _style(self, values: dict, rebuild: bool = True):
        """Set each of `values` (a key, or a path of keys) for what is selected: in each selected column, or in the
        scope's settings; one step of Undo."""
        paths = [(p, v) for k, v in values.items() for p in self._paths(k)]
        self.change(self.state["scope"], lambda setting: [_place(setting, p, v) for p, v in paths], rebuild)

    def _paths(self, key: str | tuple) -> list[tuple]:
        """Where `key` (or a path of keys) is for what is selected: in each selected column, or in the scope's
        settings."""
        path = key if isinstance(key, tuple) else (key,)
        return [(n, *path) for n in self.state["cols"]] if self.state["scope"] == "columns" else [path]

    def _styling(self, box, key: str | tuple, *line, **how):
        """holding(), for a box that styles what is selected."""
        return self.holding(box, self.state["scope"], self._paths(key), *line, **how)

    def _quick(self, number: dict):
        """Excel's quick buttons ($, %, 1,000, a decimal more or less), in each selected column: one of no such format
        becomes Number."""
        cols, columns = self.state["cols"], self.settings["columns"]
        plain = [n for n in cols if columns.get(n, {}).get("number", {}).get("format") not in (
            "number", "currency", "percent")]
        self.change("columns", lambda setting: [_place(setting, (n, "number", k), v) for n in cols for k, v in (
            {"format": "number", **number} if n in plain else number).items()])

    def _scopes(self) -> dict:
        """The bar's Scope box: the columns selected, then the wider scopes."""
        heads = [self._header(n) for n in self.state.get("cols") or []]
        return {"columns": f"Column: {heads[0]}" if len(heads) == 1 else f"{len(heads)} columns: {', '.join(heads)}",
                **SCOPES}

    def _style_bar(self) -> QFrame:
        """The bar under the sample for what its clicks selected (pictures 2 to 4)."""
        scope = self.state["scope"]
        bar = QFrame(frameShape=QFrame.StyledPanel, accessibleName="Style bar")
        layout = QVBoxLayout(bar)
        choices = self._scopes()
        scopes = _combo(choices, scope, lambda s: self._pick(self.state.get("cols") or [], s))
        scopes.setAccessibleName("Scope")
        if "totals" in choices:
            scopes.model().item(list(choices).index("totals")).setEnabled(bool(self.settings["totals_rows"]))
        bold = QToolButton(text="B", checkable=True, checked=all(self._values("bold")), accessibleName="Bold",
                           toolTip="Bold")
        bold.toggled.connect(lambda on: self._style({"bold": on}))
        line = QToolButton(text="U", popupMode=QToolButton.InstantPopup, accessibleName="Line", toolTip="Line")
        line.setMenu(QMenu(line))
        for key, text in LINE_NAMES.items():
            line.menu().addAction(text).triggered.connect(lambda _=False, k=key: self._style({"line": k}))
        aligns = []
        for key, text in (("left", "left"), ("center", "centre"), ("right", "right")):
            aligns.append(QToolButton(icon=_align_icon(key), checkable=True, checked=self._now("align") == key,
                                      accessibleName=f"Align {text}", toolTip=f"Align {text}"))
            aligns[-1].clicked.connect(lambda _=False, k=key: self._style({"align": k}))
        colour = self._colour("color", "Text colour", "as the table")
        for widget in (colour, bold, line, *aligns):
            widget.setEnabled(scope != "stripes")  # (the stripes have a fill only)
        more = QPushButton("More…", clicked=lambda: (self.state.update(more=True), self.rebuild()))
        layout.addWidget(_line(scopes, self._colour("fill", "Fill", "none"), colour, bold, line, *aligns, more))
        if scope == "columns":
            layout.addWidget(self._number_bar())
        bar.typing_of = scope, *(self.state["cols"] if scope == "columns" else ())  # (as More…'s: _more_box)
        k, name = self.state.get("total") or (0, None)
        if scope == "totals" and 0 < k <= len(self.settings["totals_rows"]) and name in self._shown_names():
            total = self._total_bar(k, name)
            total.typing_of = self.row_numbers("totals_rows")[k - 1], name
            layout.addWidget(total)
        return bar

    def _colour(self, key: str, name: str, none: str) -> QToolButton:
        """A colour button of the bar; it says "mixed" when the selected columns differ, `none` when they show no
        colour."""
        values = self._values(key)
        mixed = len({repr(v) for v in values}) > 1
        button = colour_button("", None if mixed else values[0], lambda c: self._style({key: c}), name, none)
        if mixed:
            button.setToolTip(f"{name}: mixed")
        return button

    def _number_bar(self) -> QWidget:
        """For columns: the number format and Excel's quick buttons."""
        number = self._number()
        box = _combo(FORMATS, number.get("format"), lambda f: self._style({("number", "format"): f}))
        box.setAccessibleName("Number format")
        decimals = number.get("decimals", 2) if type(number.get("decimals", 2)) is int else 2
        quick = {"$": {"format": "currency"}, "%": {"format": "percent"},
                 "1,000": {"thousands": not number.get("thousands", True)},
                 ".0→.00": {"decimals": min(10, decimals + 1)}, ".00→.0": {"decimals": max(0, decimals - 1)}}
        return _line(box, *[QToolButton(text=t, autoRaise=True, clicked=lambda _=False, n=n: self._quick(n))
                            for t, n in quick.items()])

    # --- Totals rows (TS-15) ------------------------------------------------------------------------------------------

    def _totals_box(self) -> QGroupBox:
        """Picture 15: a row of lists per totals row, one per column shown; adding and removing them; the line."""
        box = QGroupBox("Totals rows")
        layout = QVBoxLayout(box)
        rows, shown = self.settings["totals_rows"], self._shown_names()
        view = QTableWidget(len(rows), len(shown), selectionMode=QAbstractItemView.NoSelection)
        view.setHorizontalHeaderLabels([self._header(n) for n in shown])
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        for k in range(1, len(rows) + 1):
            for c, name in enumerate(shown):
                view.setCellWidget(k - 1, c, self._total_list(k, name))
        view.resizeRowsToContents()
        view.setFixedHeight(view.horizontalHeader().sizeHint().height() + 2 * view.frameWidth()
                            + sum(view.rowHeight(r) for r in range(len(rows))) + 2)
        view.setVisible(bool(rows and shown))
        layout.addWidget(view)
        add = QPushButton("Add a totals row", clicked=lambda: self.change("totals_rows", lambda rows: rows.append(
            {shown[0]: {"text": "Total"}} if shown else {})))
        remove = QPushButton("Remove the last", clicked=self._remove_total, enabled=bool(rows))
        line = _tick("Line above them", self.settings["totals"].get("line_above", True) is not False,
                     lambda on: self.put("totals", ("line_above",), None if on else False))
        layout.addWidget(_line(add, remove, line))
        layout.addWidget(_muted("Each cell shows a metric of every row of the table (not only the rows shown), worked "
                                "out from the values as the cells show them, or a text you type then Enter. Click a "
                                "totals cell in the sample to style the totals rows."))
        return box

    def row_numbers(self, key: str) -> list[int]:  # (field_undo: which rule or totals row it is)
        return self.panel.doc.numbers(self.panel.block_id, key, len(self.settings[key]))

    def _total_list(self, k: int, name: str) -> QComboBox:
        """Totals row k's list under the column `name`: nothing, its kind's metrics (Percentile… with its number), or a
        text typed."""
        names = {m: TOTAL_NAMES[m] for m in block.METRICS.get(self.kinds.get(name), block.ALL_METRICS)}
        if self.kinds.get(name) == "number":
            names["count"] = "Count of values"
        cell = self.settings["totals_rows"][k - 1].get(name, {})
        percentile = f"Percentile {_short(cell.get('p', PERCENTILE))}" if cell.get("metric") == "percentile" else None
        box = _typed_list([NOTHING, *names.values()],
                          percentile or names.get(cell.get("metric")) or _in_box(cell.get("text", NOTHING)),
                          lambda text: text == percentile or self._set_total(k, name, _total_cell(text, names)))
        box.setAccessibleName(f"Totals row {k}, {self._header(name)}")
        box.typing_of = self.row_numbers("totals_rows")[k - 1], name
        return self.holding(box, "totals_rows", [(k - 1, name)])

    def _total_bar(self, k: int, name: str) -> QWidget:
        """For a totals cell clicked: its list, and Percentile's number."""
        widgets = [QLabel(f"Totals row {k}, {self._header(name)}:", textFormat=Qt.PlainText), self._total_list(k, name)]
        cell = self.settings["totals_rows"][k - 1].get(name, {})
        if cell.get("metric") == "percentile":
            widgets.append(self.holding(_spin(cell.get("p", PERCENTILE), 0, 100, lambda p: self._set_total(
                k, name, {"metric": "percentile", "p": int(p) if p.is_integer() else p}), "", decimals=2),
                "totals_rows", [(k - 1, name)]))
            widgets[-1].setAccessibleName("Percentile")
        return _line(*widgets)

    def _set_total(self, k: int, name: str, cell: dict | None):
        self.change("totals_rows", lambda rows: _place(rows[k - 1], (name,), cell))

    def _remove_total(self):
        if len(self.settings["totals_rows"]) == 1 and self.state.get("scope") == "totals":
            self.state.update(scope=None, more=False)  # (the totals rows' scope goes with the last of them)
        self.change("totals_rows", lambda rows: rows.pop())

    # --- Rules (TS-3) -------------------------------------------------------------------------------------------------

    def _rules_box(self) -> QGroupBox:
        box = QGroupBox("Rules")
        layout = QVBoxLayout(box)
        layout.addWidget(_muted("Where two rules match a cell, the lower one wins: drag ⋮⋮ to change the order."))
        rules, columns = self.settings["rules"], self.settings["columns"]
        view = QListWidget(dragDropMode=QAbstractItemView.InternalMove)
        for i, rule in enumerate(rules):
            missing = [c for c in rule.get("columns") or [] if self.names is not None and c not in self.names]
            text = f"⋮⋮  {sentence(rule, columns)}\n    → {self._effect(rule)}"  # (⋮⋮: where to drag it by)
            item = QListWidgetItem(_rule_icon(rule), text + (f"\n    {', '.join(missing)}: {NOT_HERE}"
                                                             if missing else ""))
            item.setData(Qt.UserRole, i)
            view.addItem(item)
        opened = self.state.get("rule")
        if opened is not None and opened < len(rules):
            view.setCurrentRow(opened)
        # On the click's release: building Properties again on the press would end a drag it starts.
        view.itemClicked.connect(lambda item: self._open_rule(view.row(item)))
        view.model().rowsMoved.connect(lambda *_: self._reorder(view))
        layout.addWidget(view)
        layout.addWidget(_line(QPushButton("Add rule…", clicked=self._add_rule),
                               QPushButton("Remove", clicked=self._remove_rule, enabled=opened is not None)))
        if opened is not None and opened < len(rules):
            layout.addWidget(RuleEditor(self, opened))
        return box

    def _scale(self, rule: dict) -> list[tuple[decimal.Decimal, str]]:
        """A colour scale's lowest, (middle,) highest as the email's, of the rows the table shows, each with its text in
        the column's format; [] before a run, on a column of no numbers, or while Validate refuses the settings."""
        name = (rule.get("columns") or [None])[0]
        if (self.shown is None or self.kinds.get(name) != "number" or "colours" not in rule
                or block._map_problems(rule, block._RULE) or _refused(self.settings)):
            return []
        table, first = Table(Path(self.shown)), self.settings["first_rows"]
        points = block.scale_ends(table.scan().head(first) if first else table.scan(), rule, self.settings["columns"])
        column = block.worked_out_column(self.settings["columns"].get(name, {}), table.schema[name])
        return [(p, cell_text(p, column)) for p in points]

    def _effect(self, rule: dict) -> str:
        """What a rule changes, as its item in the list says: a colour scale's numbers as its column shows them."""
        if rule.get("kind") != block.SCALE or "colours" not in rule:
            return effect(rule)
        said = [f"{'typed' if rule.get(key) is not None else PLACES[key][2]} {text}"
                for key, (_, text) in zip(block.scale_places(rule), self._scale(rule))]
        return "fill blended" + (f": {', '.join(said)}" if said else "")

    def _open_rule(self, i: int):
        self.state["rule"] = i
        self.rebuild()

    def _reorder(self, view: QListWidget):
        moved = [view.item(r).data(Qt.UserRole) for r in range(view.count())]
        opened = self.state.get("rule")
        if opened in moved:
            self.state["rule"] = moved.index(opened)
        self.change("rules", lambda rules: rules.__setitem__(slice(None), [rules[i] for i in moved]))

    def _add_rule(self):
        listed = self._listed()
        column = self.state.get("column") if self.state.get("column") in listed else (listed or [None])[0]
        if column is not None:
            self._add_rule_on(column)

    def _add_rule_on(self, column: str):
        """A rule on `column`, added and opened."""
        self.state["rule"] = len(self.settings["rules"])
        self.change("rules", lambda rules: rules.append({"columns": [column], "kind": "above"}))

    def _remove_rule(self):
        opened = self.state.pop("rule", None)
        if opened is not None and opened < len(self.settings["rules"]):
            self.change("rules", lambda rules: rules.pop(opened))

    # --- Rows (TS-7) --------------------------------------------------------------------------------------------------

    def _rows_box(self) -> QGroupBox:
        box = QGroupBox("Rows")
        form = QFormLayout(box)
        written = self.settings["first_rows"]
        first = written if type(written) is int else None  # (a value of another type: as unset, and named beside)
        count = _spin(500 if first is None else first, 1, 10_000_000, lambda n: self._set_rows("first_rows", n), "")
        count.setEnabled(first is not None)
        choice = _combo({False: "All rows", True: "Only the first"}, first is not None,
                        lambda cut: self._set_rows("first_rows", (500 if first is None else first) if cut else None))
        said = QLabel("rows" if first is written else f"rows (the file has {_short(written)}: not a number)",
                      wordWrap=True, textFormat=Qt.PlainText)
        line = _line(choice, count, said)
        line.layout().setStretchFactor(said, 1)
        form.addRow("Rows:", line)
        empty = QLineEdit(self.settings["empty_text"])
        empty.editingFinished.connect(lambda: self._set_rows("empty_text", empty.text() or None))
        form.addRow("If the table is empty, show:", _line(empty, "shown under the header"))
        self.cards(form, "first_rows", {"If the table is empty, show:": "empty_text"})
        return box

    def _set_rows(self, key: str, value):
        at = self.panel.verticalScrollBar().value()
        self.panel._set(key, None if value == block.TableStylizer.config[key].default else value)
        self.rebuild(at)


class RuleEditor(QGroupBox):
    """The open rule's settings: its kind, values, what it changes, and the Check Table line it runs."""

    def __init__(self, editor: StylizerEditor, i: int):
        rules = editor.settings["rules"]
        super().__init__(f"Rule {i + 1} of {len(rules)}")
        self.editor, self.i, self.rule = editor, i, rules[i]
        self.typing_of = editor.row_numbers("rules")[i]
        columns = editor.settings["columns"]
        form = QFormLayout(self)
        names = self.rule.get("columns") or []
        first = names[0] if names else None
        form.addRow("Column:", _line(QLabel(" or ".join(header(n, columns) for n in names), textFormat=Qt.PlainText),
                                     self._plus_column(names)))
        kinds = _combo(KINDS, self.rule.get("kind"), self._kind)
        if editor.kinds.get(first, "number") != "number":  # (a colour scale: on a column of numbers only)
            kinds.model().item(list(KINDS).index(block.SCALE)).setEnabled(False)
        form.addRow("When it is:", kinds)
        if self.rule.get("kind") == block.SCALE:
            self._scale_rows(form, first)
            editor.cards(form, "rules")
            return
        self._values(form)
        form.addRow("Reads:", QLabel(f"<b>{html.escape(sentence(self.rule, columns))}</b>", wordWrap=True))
        lines = check_table_lines(self.rule)
        if self.rule.get("kind") == "sql":
            condition = _text_box(_in_box(self.rule.get("sql", "")), lambda text: self.put("sql", text.strip() or None))
            form.addRow("Condition:", self._holding(condition, "sql"))
            form.addRow("", _muted("A line of SQL, as Check Table's: the rule styles the cells (or rows) where it is "
                                   "true. Pick another kind to go back to picking."))
        else:
            if first in editor.numbers:
                number = format_summary(columns.get(first, {}).get("number", {}))
                form.addRow("", _muted(f"In {header(first, columns)}'s number format ({number}), and it tests the "
                                       "number as shown, so the colour matches it; on a Percent column of 0 to 1, "
                                       "0.95 reads 95 %."))
            edit = QPushButton("Edit SQL", clicked=self._edit_sql, enabled=bool(lines))
            form.addRow("Check Table line:", _line(edit))
            shown = QLabel("\n".join(lines), textFormat=Qt.PlainText, wordWrap=True)
            shown.setFont(QFont("Courier New"))
            form.addRow(shown)
            if first is not None and self.rule.get("kind") != "is_empty":  # (an is empty rule styles them)
                form.addRow("", _muted(f"An empty {header(first, columns)} matches only “is empty”: this rule leaves "
                                       "it as it is."))
        self._changes(form)
        editor.cards(form, "rules")

    def _plus_column(self, names: list) -> QToolButton:
        """"+ column": lists the table's other columns (before a run, those the settings name); one picked, the rule
        looks at it too."""
        editor, columns = self.editor, self.editor.settings["columns"]
        offered = [n for n in (editor.names if editor.names is not None else editor._listed()) if n not in names]
        button = QToolButton(text="+ column", autoRaise=True, toolTip="A rule can look at more than one column",
                             popupMode=QToolButton.InstantPopup,
                             enabled=bool(offered) and self.rule.get("kind") != block.SCALE)  # (a scale: one column)
        menu = QMenu(button)
        for n in offered:  # (Qt reads one & in an item's text as a shortcut mark)
            menu.addAction(header(n, columns).replace("&", "&&")).triggered.connect(
                lambda _=False, n=n: self.put("columns", [*names, n]))
        button.setMenu(menu)
        return button

    def put(self, key: str, value):
        self.editor.put("rules", (self.i, key), value)

    def _holding(self, box, key: str):
        return self.editor.holding(box, "rules", [(self.i, key)])

    def _kind(self, kind: str):
        if kind == "sql":
            return self._edit_sql()
        self.editor.change("rules", lambda rules: _of_kind(rules[self.i], kind))

    def _edit_sql(self):
        """"Write the condition yourself", with the line the rule runs ready to edit."""
        lines = check_table_lines(self.rule)
        self.editor.change("rules", lambda rules: _of_kind(rules[self.i], "sql").update(sql=lines[0] if lines else ""))

    def _scale_rows(self, form: QFormLayout, name: str | None):
        """A colour scale's rows (the mockup's picture 16): 2 or 3 colours, each at the column's lowest, median or
        highest number as shown, or at a number typed; the sentence; the colours as a strip; what it does."""
        rule, columns = self.rule, self.editor.settings["columns"]
        colours, own = rule.get("colours") or list(block.EXCEL_SCALE), dict(zip(block.SCALE_PLACES, block.EXCEL_SCALE))
        two, three = QRadioButton("2", checked=len(colours) == 2), QRadioButton("3", checked=len(colours) == 3)
        two.toggled.connect(lambda on: self._colours([colours[0], colours[-1]] if on else
                                                     [colours[0], block.EXCEL_SCALE[1], colours[-1]]))
        form.addRow("Colours:", _line(two, three))
        points = self.editor._scale(rule)
        for j, key in enumerate(block.scale_places({"colours": colours})):
            label, auto, _ = PLACES[key]
            typed, data, colour = rule.get(key), points[j] if points else None, colours[j]
            pick = colour_button(SCALE_NAMES.get(colour.lower(), colour), colour, lambda c, j=j, key=key: self._colours(
                [*colours[:j], c or own[key], *colours[j + 1:]]), name=f"{label.removesuffix(':')} colour", none=colour)
            start = (int(data[0]) if data[0] == data[0].to_integral_value() else float(data[0])) if data else 0
            at = _combo({False: auto, True: TYPED}, typed is not None,
                        lambda on, key=key, start=start: self.put(key, start if on else None))
            box = _text_box(_in_box(typed) if typed is not None else data[1] if data else "",
                            lambda text, key=key: self._typed_value(key, text), enabled=typed is not None)
            form.addRow(label, _line(pick, at, self._holding(box, key)))
        form.addRow("Reads:", QLabel(f"<b>{html.escape(sentence(rule, columns))}</b>", wordWrap=True))
        strip = QLabel()
        strip.setPixmap(_scale_strip(colours))
        form.addRow("", strip)
        form.addRow("", _muted(f"Each cell of {header(name or '', columns)} gets a fill blended between the colours by "
                               "its number as shown; below the lowest it takes the lowest colour, above the highest "
                               "the highest; an empty cell gets none. Lowest, median and highest are of the rows the "
                               "table shows. A rule lower in the list wins over its fill."))

    def _colours(self, colours: list[str]):
        """The scale's colours (2: no middle)."""
        def edit(rules):
            rules[self.i]["colours"] = colours
            if len(colours) == 2:
                rules[self.i].pop("mid", None)
        self.editor.change("rules", edit)

    def _values(self, form: QFormLayout):
        kind = self.rule.get("kind")
        if kind == "is_one_of":
            values = _rule_values(self.rule)
            held = {_in_box(v): v for v in values}  # (one not typed again stays as the file has it)
            box = _text_box(", ".join(map(_in_box, values)), lambda text: self.put(
                "values", [held.get(v.strip(), _typed(v)) for v in text.split(",")]), placeholderText="a, b, c")
            form.addRow("Values:", self._holding(box, "values"))
        elif kind in ("above", "below", "equal_to"):
            form.addRow("Value:", _line(*self._end("a", kind != "equal_to")))
        elif kind == "between":
            form.addRow("Values:", _line("from", *self._end("a", True), "to", *self._end("b", True)))

    def _end(self, key: str, ticked: bool) -> list[QWidget]:
        value = self.rule.get(key)
        box = self._holding(_text_box("" if value is None else _in_box(value),
                                      lambda text: self._typed_value(key, text)), key)
        return [box, _tick("included", bool(self.rule.get(f"{key}_in")), lambda on: self.put(f"{key}_in", on or None))
                ] if ticked else [box]

    def _typed_value(self, key: str, text: str):
        kind = self.rule.get("kind")
        value = _typed(text) if text.strip() or kind == "equal_to" else None  # (an equal to's blank: Validate says why)
        if isinstance(value, str) and kind != "equal_to":
            self.editor.panel.refuse(f"Rules: rule {self.i + 1}: {key}: {value!r} is not a number")
            return
        self.put(key, value)

    def _changes(self, form: QFormLayout):
        rule = self.rule
        bold = QToolButton(text="B", checkable=True, checked=bool(rule.get("bold")), toolTip="Bold")
        bold.toggled.connect(lambda on: self.put("bold", on or None))
        italic = QToolButton(text="I", checkable=True, checked=bool(rule.get("italic")), toolTip="Italic")
        italic.toggled.connect(lambda on: self.put("italic", on or None))
        form.addRow("Then:", _line(colour_button("Fill", rule.get("fill"), lambda c: self.put("fill", c)),
                                   colour_button("Text", rule.get("color"), lambda c: self.put("color", c),
                                                 none="as it is"),
                                   bold, italic))
        form.addRow("Line:", _combo(LINE_NAMES, rule.get("line", "none"),
                                    lambda v: self.put("line", None if v == "none" else v)))
        names = " or ".join(header(n, self.editor.settings["columns"]) for n in rule.get("columns") or [])
        cells = QRadioButton(f"the cells of {names.replace('&', '&&')}",  # (Qt reads one & as a shortcut mark)
                             checked=not rule.get("row"))
        whole = QRadioButton("the whole row", checked=bool(rule.get("row")))
        whole.toggled.connect(lambda on: self.put("row", on or None))
        form.addRow("Style:", _line(cells, whole))


# --- the Table look in Settings (TS-17) -------------------------------------------------------------------------------

LOOK_SCOPES = {"table": "Whole table", "header": "Header row", "body": "Body", "stripes": "Stripes"}
LOOK_NOTE = ("Used by every table Taskloom writes on this computer: tables in Send Email and HTML Template, Taskloom's "
             "run notices, and whatever a Table Stylizer leaves unset.")
SAMPLE_NOTE = ("Sample: a made-up table (text, a number, a date, money). Click the header row or the body to style it; "
               "the bar's first box widens it to the whole table or narrows it to the stripes.")
MADE_UP = {"Item": ["Paper", "Toner", "Labels", "Staples"], "Count": [1200, 14, 350, 60],
           "Due": [dt.date(2026, 12, day) for day in (8, 9, 11, 15)], "Amount": [1234.5, 389.9, 42.0, 18.75]}


def look_page(look: dict) -> str:
    """The Table look window's sample: the made-up table as an email shows it in `look` (its date and money formatted
    as a Stylizer does)."""
    columns = {"Due": {"number": {"format": "date", "date": "8 Dec 2026"}},
               "Amount": {"number": {"format": "currency"}}}
    frame = pl.DataFrame(MADE_UP)
    settings = {**{scope: {} for scope in block._LEVELS}, "columns": columns, "empty_text": None}
    return email_document(styled_table(frame, settings, {}, frame.height, look=look))


class LookEditor(StylizerEditor):
    """The Table look window's content (pictures 17 and 17c): what the look is for, Import from a file…, Reset to
    Taskloom's look and Send to server…, the Stylizer's sample on the made-up table, and its style bar and More… for
    the whole table, the header row, the body and the stripes; no columns, rules or number formats. `settings` is the
    look as set here, in the place of a Stylizer's settings; `state`, as the Stylizer's, what the sample's clicks
    selected; `saved`, the look saved in the Taskloom folder of `home` (None: one Taskloom refuses), which Send to
    server… sends."""
    has_columns = False

    def __init__(self, home, look: dict, problem: str = ""):
        QWidget.__init__(self)  # (not the Stylizer's: no flow, no Properties)
        self.home = home
        try:
            self.saved = block.table_look(home)
        except (ValueError, OSError):  # (nothing to send until OK and Save in Settings replace it)
            self.saved = None
        self.settings = {scope: copy.deepcopy(look.get(scope, {})) for scope in block.LOOK_SCOPES}
        self.look, self.numbers, self.state, self.problem = {}, set(), {"scroll": [0, 0]}, problem
        self.importing = self.imported = self.content = None
        self.ok_after = None  # (OK pressed while importing: told, once the import ends, whether a look was taken)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.rebuild()

    def rebuild(self, at: int | None = None):
        """Built again as the look and the selection are now."""
        if self.content is not None:
            self.content.hide()
            self.layout().removeWidget(self.content)  # (left by now; field_undo._name counts what is laid out)
            self.content.deleteLater()  # (it may be what called: deleted once that is done)
        self.content = QWidget()
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_muted(LOOK_NOTE))
        if self.problem:
            layout.addWidget(QLabel(self.problem, wordWrap=True, textFormat=Qt.PlainText))
        take = QPushButton("Import from a file…", enabled=not self.importing, clicked=self._import,
                           toolTip="Take the look of a table from a .css, .html, .eml or Outlook .msg file, once: "
                                   "Taskloom never reads the file again")
        reset = QPushButton("Reset to Taskloom's look", enabled=not self.importing, clicked=self._reset)
        self.send = QPushButton("Send to server…", clicked=self._send_to_server)
        layout.addWidget(_line(take, reset, self.send, *([_muted(f"Importing the look of {self.importing}…")]
                                                         if self.importing else [])))
        if self.imported:
            layout.addWidget(_imported(self.imported))
        layout.addWidget(_muted(SAMPLE_NOTE))
        self.sample, self.said = Sample(self.state["scroll"]), QLabel(wordWrap=True, textFormat=Qt.PlainText)
        self.sample.picked = self._picked
        layout.addWidget(self.sample)
        layout.addWidget(self.said)
        self.show_sample()
        if self.state.get("scope"):
            layout.addWidget(self._style_bar())
            if self.state.get("more"):
                layout.addWidget(self._more_box())
        layout.addStretch()
        self.layout().addWidget(self.content)

    def change(self, key: str, edit, rebuild: bool = True):
        """Set the look's scope `key` as edit(a copy of it) leaves it, then show it."""
        value = copy.deepcopy(self.settings[key])
        edit(value)
        self.settings[key] = _pruned(value)
        if rebuild:
            self.rebuild()
        else:
            self.show_sample()

    def cards(self, form: QFormLayout, key: str, by_label: dict | None = None):
        """(None here: they are Properties'.)"""

    def show_sample(self, only_new: bool = False) -> bool:
        """The made-up table in the look as set; what the Stylizer refuses in it (a font typed) said in its place. Send
        to server… is offered only while the look here is the one saved."""
        saved = not self.importing and {scope: v for scope, v in self.settings.items() if v} == self.saved
        self.send.setEnabled(saved)
        self.send.setToolTip("Send the table look saved on this computer to Taskloom on your servers" if saved else
                             "It sends the table look saved on this computer: press OK, then Save in Settings, first")
        problems = block.look_problems(self.settings)
        self.said.setText(f"{NOT_RIGHT}: {'; '.join(problems)}" if problems else "")
        self.said.setVisible(bool(problems))
        self.sample.setVisible(not problems)
        self.sample.rows = len(MADE_UP["Item"])
        self.sample.show_page("" if problems else look_page(self.settings))
        self.sample.outline = (self.state.get("scope"), [])
        return False

    def _scopes(self) -> dict:
        return LOOK_SCOPES

    def _picked(self, at: int | None, total: int | None, event):
        """A press on the made-up table: on the header row, the header row; on the body, the body; elsewhere
        nothing."""
        if at is None:
            return self._pick([], None)
        cursor = self.sample.cursorForPosition(event.position().toPoint())
        self._pick([], "header" if cursor.currentTable().cellAt(cursor).row() == 0 else "body")

    def _reset(self):
        self.settings, self.imported = {scope: {} for scope in block.LOOK_SCOPES}, None
        self.rebuild()

    def _send_to_server(self):
        from .send_dialog import send_look  # (it imports the Settings dialog's module, which imports this one)

        send_look(self.home, self.saved, self.window())

    def _import(self):
        """Import from a file…: the look of a table of the file picked, every scope's, as Properties' import takes it
        (what only some columns have is not taken: there are none here); the editor works on meanwhile."""
        path, _ = QFileDialog.getOpenFileName(self, "Import from a file", "",
                                              "Looks (*.css *.html *.htm *.eml *.msg);;All files (*)")
        if not path:
            return
        path = Path(path)
        self.importing, self.imported = path.name, None
        self.rebuild()
        _in_background(self, lambda: look_import.read(path), lambda found: self._read(path, found))

    def _read(self, path: Path, reference):
        if isinstance(reference, Exception):
            self._took(path, reference)
        elif len(reference.tables) == 1:
            self._take(path, reference, 0)
        else:
            _which_table(self.window(), path.name, reference.tables,
                         lambda which: self._took(path, None) if which is None else self._take(path, reference, which))

    def _take(self, path: Path, reference, which: int):
        count = len(reference.tables)
        which_said = " (its only table)" if count == 1 else f" (table {which + 1} of {count})"
        _in_background(self, lambda: look_import.look(reference, which, no_columns=True).over({}),
                       lambda found: self._took(path, found, which_said))

    def _took(self, path: Path, found, which: str = ""):
        """found: the look taken, why nothing was (an exception), or None (no table chosen)."""
        self.importing = None
        if isinstance(found, look_import.Imported):
            self.settings = {scope: copy.deepcopy(found.settings.get(scope, {})) for scope in block.LOOK_SCOPES}
        if found is not None:
            self.imported = _import_said(found, path.name, which, "Taskloom", "Cancel keeps the table look as it was.",
                                         "The table look is as it was.")
        self.rebuild()
        if self.ok_after:
            self.ok_after(isinstance(found, look_import.Imported))


class LookWindow(QDialog):
    """The Table look window (picture 17), from Settings, on `look` ({scope: its settings}); look() is what its OK
    leaves. `problem`: why the look file cannot be used (the window starts from Taskloom's own look, saying so).
    `home`: the Taskloom folder, whose saved look Send to server… sends."""

    def __init__(self, home, look: dict, problem: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Table look")
        self.editor = LookEditor(home, look, problem)
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(self.editor)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll)
        layout.addWidget(buttons)
        self.resize(780, 720)

    def _ok(self):
        self.setFocus()  # (a font being typed is kept as its box is left; on a Mac a button does not take the keyboard)
        if self.editor.importing:  # (OK keeps the look being imported: it waits until it is taken, the window working)
            if self.editor.ok_after:  # (pressed again: the first press waits)
                return
            taken = QEventLoop()
            self.editor.ok_after = lambda took: taken.exit(int(took))
            took = taken.exec()
            self.editor.ok_after = None
            if not took or not self.isVisible():  # (nothing taken, the window saying why; or Cancel meanwhile)
                return
        if not block.look_problems(self.editor.settings):  # (else the window says what is refused, and stays)
            self.accept()

    def look(self) -> dict:
        return {scope: values for scope, values in self.editor.settings.items() if values}
