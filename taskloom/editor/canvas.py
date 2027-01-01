"""The canvas: blocks as nodes with ports, Loops and Sessions as boxes around their blocks, edges as curves, live run
status."""

from __future__ import annotations

import html
import math
from functools import cache
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPainterPathStroker,
                           QPalette, QPen, QPixmap, QRegion, QTransform)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFrame, QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem,
                               QGraphicsScene, QGraphicsTextItem, QGraphicsView, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QSpinBox, QStyle, QStyleFactory, QToolButton, QVBoxLayout)

from .. import params as P
from ..block import AFTER, DONE, all_ports
from ..blocks.logic import written_seconds
from ..engine import _label
from ..flow import (API_REQUEST, ERROR_PORT, INDEX, ITEM, ITEMS, LINES, LOOP, RESULT, RESULTS, SESSION, BlockSpec,
                    block_config, no_value_reason)
from .document import NOTE_SIZES, ByBlock, FlowDocument, edge_text, read_note
from .zoom import mark

BLOCK_MIME = "application/x-taskloom-block"
# The Annotations of the blocks tree: a text, an arrow or a Box on the canvas, not blocks that run.
TEXT_ITEM, ARROW_ITEM, BOX_ITEM = "canvas.text", "canvas.arrow", "canvas.box"
HANDLE = 10  # the squares you drag to resize a text, an arrow or a Box
LEAST = 20  # px: an arrow is no shorter, a Box no narrower nor lower, so it can be seen and grabbed
NODE_W, HEADER_H, ROW_H, FOOTER_H, PORT_R = 184, 28, 22, 22, 5
COUNTDOWN_H = 18  # the line under a Schedule block saying when it starts the flow next
# A Loop's box: as it is added; the least it can be resized to; the room it keeps around its blocks (left and right:
# for its ports, top: for its name, bottom: for its result line); where its item, index and result ports are, in from
# its sides; its shadow's offset; the corner you drag to resize it.
LOOP_W, LOOP_H, LOOP_MIN_W, LOOP_MIN_H = 520, 280, 260, 170
LOOP_SIDE, LOOP_TOP, LOOP_BOTTOM, INNER_X, SHADOW, GRIP = 70, 44, 30, 50, 6, 14
CATEGORY_COLORS = {
    "Start": "#1f8a4c", "Database": "#2c5d8f", "Data": "#2f7f7a", "Checks": "#4a5ba8", "Reports": "#9a6a1f",
    "Email": "#a24d6b", "Servers": "#4d6a35", "Files": "#6d7682", "Logic": "#7a4f9e", "Debug": "#b7791f",
}
USER_COLOR = "#b0563a"
# Each block's icon: white line drawings (24x24) from icons/: Tabler Icons (MIT, icons/LICENSE-tabler-icons.txt) and
# our own (duck, polar-bear, move-files, manual-start, inspect, if, arrow, box; and started-*, of the list of flows that
# run). A second drawing is a badge at its bottom right. (hand-stop: the hand button's.)
ICONS = Path(__file__).with_name("icons")
BLOCK_ICONS = {
    "trigger.manual": ("manual-start",), "trigger.schedule": ("calendar-time",),
    "logic.python": ("brand-python",), "logic.if": ("if",), "logic.wait": ("stopwatch",),
    "logic.ask_user": ("user-question",), LOOP: ("list", "badge-repeat"), "logic.inspect": ("inspect",),
    "logic.splitter": ("arrows-split",), "logic.merger": ("arrows-join",),
    "data.duckdb_sql": ("duck",), "data.polars": ("polar-bear",), "data.read_file": ("file-export",),
    "data.write_file": ("file-pencil",), "data.statistics": ("report-analytics",),
    "data.detect_anomalies": ("activity",),
    "checks.check_file": ("file-check",), "checks.check_table": ("list-check",), "db.run_query": ("database",),
    "files.copy": ("copy",), "files.move": ("move-files",), "files.delete": ("trash-x",),
    "servers.ssh_command": ("terminal-2",), "servers.start_process": ("satellite", "badge-player-play"),
    "servers.stop_process": ("satellite", "badge-player-stop"), "servers.health_check": ("stethoscope",),
    "servers.remote_extract": ("satellite", "badge-download"), SESSION: ("cookie",), API_REQUEST: ("api",),
    "reports.chart": ("chart-pie",), "reports.html_template": ("file-code",), "reports.excel": ("file-spreadsheet",),
    "reports.table_stylizer": ("palette",),
    "email.send": ("mail-forward",),
}
USER_ICON = ("puzzle",)  # any block of the User Created group
TEXT_ICON, ARROW_ICON, BOX_ICON = ("text-size",), ("arrow",), ("box",)  # the Annotations, in the blocks tree
STATUS_COLORS = {"success": "#1f8a4c", "running": "#b7791f", "failed": "#c0392b",
                 "skipped": "#9aa6b2", "cancelled": "#9aa6b2", "retrying": "#b7791f",
                 "needs you": "#8e44ad"}  # (a try that may already have happened: a purple of its own, RL-15)
OFF = ("off", "off · not connected to a start block",  # (status, text under the block, its tooltip)
       "No start block leads to this block, so no run of the flow runs it. Connect it after a start block, or "
       "after a block that comes after one, to switch it on.")


def is_dark() -> bool:
    return QApplication.palette().window().color().lightness() < 128


WRONG = ("#b9372a", "#ff827a")  # the red of text that says what is wrong, on a light and a dark window (also on a Loop)
SELECTED = ("#2675bf", "#589df6")  # what marks the selected on a light and a dark canvas or Loop: frames, handles, lines


class WrongLabel(QLabel):
    """A label that says what is wrong, in the red that reads in the theme now, light or dark; one that also says other
    things says which it is (set_wrong)."""

    wrong = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setForegroundRole(QPalette.WindowText)  # (on the canvas a label is written in another: Text)
        self._redden()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:  # (e.g. the theme changed)
            self._redden()

    def set_wrong(self, wrong: bool):
        """Whether what it says is wrong; else it is written as any text."""
        self.wrong = wrong
        self._redden()

    def _redden(self):
        colours = QPalette()  # (not a style sheet: Qt keeps the red of one set before the label is in its window)
        if self.wrong:
            colours.setColor(QPalette.WindowText, QColor(WRONG[is_dark()]))
        self.setPalette(colours)


@cache
def _drawing(name: str) -> QSvgRenderer:
    renderer = QSvgRenderer(str(ICONS / f"{name}.svg"))
    if not renderer.isValid():
        raise FileNotFoundError(f"The icon {ICONS / name}.svg is missing or not a drawing.")
    return renderer


def paint_icon(painter: QPainter, rect: QRectF, icon: tuple[str, ...], color: QColor):
    """A block's icon filling the square `rect`: a rounded square of its group colour with the white drawing on it,
    drawn at the painter's resolution (sharp on a scaled screen). A badge is drawn at half size at its bottom right, on
    a circle of the group colour (its file has lines twice as wide, so they come out as wide as the drawing's)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawRoundedRect(rect, rect.width() / 5.5, rect.width() / 5.5)
    pad = rect.width() / 11
    box = rect.adjusted(pad, pad, -pad, -pad)  # the drawing's 24x24
    u = box.width() / 24
    for i, name in enumerate(icon):
        if i:  # the badge
            centre = box.topLeft() + QPointF(18 * u, 18 * u)
            painter.drawEllipse(centre, 6.5 * u, 6.5 * u)
            box = QRectF(centre.x() - 6 * u, centre.y() - 6 * u, 12 * u, 12 * u)
        _drawing(name).render(painter, box)
    painter.restore()


def block_ports(registry, spec: dict) -> tuple[dict, dict]:
    """Ports for a block as configured; falls back to defaults while its config is incomplete."""
    cls = registry.get(spec.get("type"))
    if cls is None:
        return {}, {}
    config = spec.get("config") or {}
    try:
        return all_ports(cls, block_config(cls, BlockSpec(id="x", type=cls.type_id, config=dict(config))))
    except Exception:
        pass
    try:
        return all_ports(cls, {**{k: f.default for k, f in cls.config.items()}, **config})
    except Exception:
        return cls.inputs, cls.outputs


class PortItem(QGraphicsItem):
    def __init__(self, node: "NodeItem", name: str, is_output: bool, y: float):
        super().__init__(node)
        self.node, self.name, self.is_output = node, name, is_output
        self.setPos(NODE_W if is_output else 0, y)
        self.setAcceptHoverEvents(True)
        self._hover = False

    def boundingRect(self):
        r = PORT_R + 3
        return QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, painter, option, widget=None):
        color = QColor("#c0392b") if self.name == ERROR_PORT else QColor("#8a9bb0")
        painter.setPen(QPen(color, 2))
        painter.setBrush(color if self._hover else QApplication.palette().base())
        r = PORT_R + (1 if self._hover else 0)
        if (self.name == AFTER and not self.is_output) or (self.name == DONE and self.is_output):
            # a diamond: it sets the order, it carries no data
            painter.drawPolygon([QPointF(0, -r - 1), QPointF(r + 1, 0), QPointF(0, r + 1), QPointF(-r - 1, 0)])
        else:
            painter.drawEllipse(QPointF(0, 0), r, r)

    def hoverEnterEvent(self, event):
        self._hover = True
        self.update()

    def hoverLeaveEvent(self, event):
        self._hover = False
        self.update()

    def anchor(self) -> QPointF:
        return self.scenePos()


# --- typed values: a value of its own for an input hole (flow.BLOCK_KEYS `inputs`) ----------------------------------

def takes_no_value(registry, spec: dict, hole: str) -> str | None:
    """Why the input `hole` of a block (`spec`: as in the flow file) can never hold a typed value (flow.no_value_reason,
    which Validate refuses one by); None: it can."""
    return no_value_reason(spec.get("type"), hole, block_ports(registry, spec)[0].get(hole))


def why_no_value(doc: FlowDocument, registry, block_id: str, hole: str) -> str | None:
    """Why the input `hole` of the block offers no typed value now (takes_no_value, or a line comes into it); None: it
    offers one."""
    why = takes_no_value(registry, doc.blocks.get(block_id) or {}, hole)
    if why is None and any(dst == block_id and dst_port == hole for _, _, dst, dst_port in doc.edges()):
        why = "A line comes into it: remove the line to type a value instead."
    return why


def typed_text(value) -> str:
    """A typed value's value as you type it (the editor stores that text; a list written by hand: its items)."""
    return ", ".join(map(str, value)) if isinstance(value, list) else "" if value is None else str(value)


def set_typed_value(doc: FlowDocument, block_id: str, hole: str, type_: str, text: str):
    """Keep `text` as the value of the type `type_` of the input `hole` (the canvas's box and Properties both keep it
    so). Raises ValueError, saying why, when it does not fit its type."""
    try:
        P.coerce(type_, text)
    except (ValueError, TypeError) as e:
        raise ValueError(f"{text!r} does not fit the type {type_}: {e}") from None
    doc.set_block_value(block_id, hole, {"type": type_, "value": text}, section="inputs")


def port_font() -> QFont:
    """The font a block writes its holes' names in (NodeItem.paint)."""
    font = QFont(QApplication.font())
    font.setPointSizeF(max(font.pointSizeF(), 9) * 0.95 * 0.92)
    return font


class ValueChip(QGraphicsItem):
    """A typed value in its block, on its hole's row (a child of the hole): right of the hole's name, at most as wide
    as the room up to that row's output name (`output`; a Loop's row has none: as wide as a block's), shortened with
    "…" to fit, on one line; resting the mouse on it shows it whole."""

    def __init__(self, port: PortItem, output: str | None, typed: dict):
        super().__init__(port)
        self.font = port_font()
        metrics = QFontMetricsF(self.font)
        text = typed_text(typed.get("value"))
        line = " ".join(text.splitlines())
        left = 10 + metrics.horizontalAdvance("run after" if port.name == AFTER else port.name) + 6
        right = NODE_W - 10 - (metrics.horizontalAdvance(output) + 12 if output else 0)
        room = max(right - left, 0)
        self.rect = QRectF(left, -8, min(max(metrics.horizontalAdvance(line) + 10, 16), room), 16)
        self.shown = metrics.elidedText(line, Qt.ElideRight, self.rect.width() - 10)
        self.setToolTip(f"<b>{html.escape(port.name)}</b>: {html.escape(str(typed.get('type')))}"
                        f"<p style='white-space:pre-wrap'>{value_html(text)}</p>")
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return self.rect.adjusted(-1, -1, 1, 1)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing)
        hole = QColor("#8a9bb0")  # (the holes' colour)
        fill = QColor(hole)
        fill.setAlpha(60 if is_dark() else 40)
        painter.setPen(QPen(hole, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(self.rect, 4, 4)
        painter.setFont(self.font)
        painter.setPen(QApplication.palette().text().color())
        painter.drawText(self.rect.adjusted(5, 0, -5, 0), Qt.AlignVCenter | Qt.AlignLeft, self.shown)


class NodeItem(QGraphicsItem):
    has_ports = True  # (a Session's box has none: nothing is connected to it)

    def __init__(self, block_id: str, spec: dict, registry):
        super().__init__()
        self.block_id = block_id
        cls = registry.get(spec.get("type"))
        self.known = cls is not None
        self.type_title = (cls.title or cls.type_id) if cls else f"unknown: {spec.get('type')}"
        if cls is not None:
            from .panels import block_tooltip
            self.setToolTip(block_tooltip(cls))
        source = registry.sources.get(spec.get("type"), "")
        self.color = QColor(CATEGORY_COLORS.get(cls.category, USER_COLOR) if cls and source == "built-in" else USER_COLOR)
        # (an unknown type shows its colour with no icon: nothing is known about it)
        self.icon = () if cls is None else BLOCK_ICONS[cls.type_id] if source == "built-in" else USER_ICON
        inputs, outputs = block_ports(registry, spec) if self.has_ports else ({}, {})
        self.input_ports = inputs
        # `after` is the first row, drawn differently (it only sets when the block runs);
        # start blocks have neither it nor an error output.
        self.inputs = ([AFTER] if AFTER in inputs else []) + [n for n in inputs if n != AFTER]
        self.outputs = ([DONE] if DONE in outputs else []) + [n for n in outputs if n != DONE] + \
            ([] if (cls is not None and cls.is_trigger) or not self.has_ports else [ERROR_PORT])
        rows = max(len(self.inputs), len(self.outputs), 1)
        # A Schedule block has a line of its own for when it starts the flow next, a Wait block for how long it waits
        # (while it waits: the time left), above its result.
        self.counts_down = spec.get("type") in ("trigger.schedule", "logic.wait")
        self.height = HEADER_H + 6 + rows * ROW_H + (COUNTDOWN_H if self.counts_down else 0) + FOOTER_H
        self.status, self.status_text, self.old = None, "", False  # (see set_status)
        # (done, of, running) in the run on screen: a Loop's items, a Merger's lines (set to each line as it finishes)
        self.progress: tuple[int, int, int] | None = None
        self.countdown = ""
        seconds = (spec.get("config") or {}).get("seconds")
        self.resting = ("…" if spec.get("type") != "logic.wait" else "needs seconds" if seconds is None
                        else f"waits {written_seconds(seconds)} s")  # the line without a countdown
        self.ports: dict[tuple[str, bool], PortItem] = {}
        for i, name in enumerate(self.inputs):
            self.ports[(name, False)] = PortItem(self, name, False, HEADER_H + 6 + i * ROW_H + ROW_H / 2)
        for i, name in enumerate(self.outputs):
            self.ports[(name, True)] = PortItem(self, name, True, HEADER_H + 6 + i * ROW_H + ROW_H / 2)
        self._show_values(spec.get("inputs"))
        # Over the message at the bottom: hovering it shows all of the message (it is cut to fit).
        self.footer = QGraphicsRectItem(0, self.height - FOOTER_H, NODE_W, FOOTER_H, self)
        self.footer.setPen(Qt.NoPen)
        self.footer.setAcceptedMouseButtons(Qt.NoButton)
        self.countdown_area = QGraphicsRectItem(0, self.height - FOOTER_H - COUNTDOWN_H, NODE_W, COUNTDOWN_H, self)
        self.countdown_area.setPen(Qt.NoPen)
        self.countdown_area.setAcceptedMouseButtons(Qt.NoButton)
        self.countdown_area.setVisible(self.counts_down)
        ui = spec.get("ui") or {}
        self.setPos(ui.get("x", 0), ui.get("y", 0))
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setZValue(1)

    def boundingRect(self):
        return QRectF(-4, -4, NODE_W + 8, self.height + 8)

    def drawn_rect(self) -> QRectF:
        """Where it is drawn on the canvas (without the room for its selection's outline)."""
        return QRectF(self.pos(), QSizeF(NODE_W, self.height))

    def _show_values(self, typed: dict | None):
        """Its typed values (as the flow file has them), each in its hole's row."""
        for hole, value in (typed or {}).items():
            if (hole, False) in self.ports and isinstance(value, dict):
                ValueChip(self.ports[(hole, False)], self.row_output(hole), value)

    def row_output(self, hole: str) -> str | None:
        """The output name written on the row of the input `hole` (None: none)."""
        row = self.inputs.index(hole)
        output = self.outputs[row] if row < len(self.outputs) else None
        return "done" if output == DONE else output

    def set_status(self, status: str | None, text: str = "", tip: str = "", old: bool = False):
        """The run's result under the block: `text` (short), and `tip` (HTML) when hovering it. `old`: it was made
        before a block before it ran again, so it is drawn in grey, its border too."""
        self.status, self.status_text, self.old = status, text, old
        self.footer.setToolTip(tip if status else "")
        self.update()

    def status_color(self) -> QColor:
        """What its status is written in, on its own background: grey when it was skipped or is old."""
        if self.old or self.status == "skipped" or self.status not in STATUS_COLORS:
            return QApplication.palette().placeholderText().color()
        return QColor(WRONG[is_dark()] if self.status == "failed" else STATUS_COLORS[self.status])

    def set_countdown(self, text: str, tip: str = ""):
        self.countdown = text
        self.countdown_area.setToolTip(tip)
        self.update()

    def set_progress(self, progress: tuple[int, int, int] | None):
        self.progress = progress
        self.update()

    def paint(self, painter: QPainter, option, widget=None):
        pal = QApplication.palette()
        rect = QRectF(0, 0, NODE_W, self.height)
        muted = pal.placeholderText().color()
        border = muted if self.old else QColor(STATUS_COLORS.get(self.status, pal.mid().color().name()))
        pen = QPen(border, 2 if self.status in ("running", "success", "failed", "needs you") else 1.2)
        if self.status in ("skipped", "cancelled"):
            pen.setStyle(Qt.DashLine)
        painter.setOpacity(0.6 if self.status in ("skipped", "cancelled") else 1.0)
        painter.setPen(pen)
        painter.setBrush(pal.base())
        painter.drawRoundedRect(rect, 7, 7)
        if self.isSelected():
            painter.setPen(QPen(QColor(SELECTED[is_dark()]), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 9, 9)
        # header
        painter.setPen(QPen(pal.mid().color(), 1))
        painter.drawLine(QPointF(1, HEADER_H), QPointF(NODE_W - 1, HEADER_H))
        paint_icon(painter, QRectF(4, 3, 22, 22), self.icon, self.color)
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(max(font.pointSizeF(), 9) * 0.95)
        painter.setFont(font)
        painter.setPen(pal.text().color())
        title = painter.fontMetrics().elidedText(self.block_id, Qt.ElideRight, NODE_W - 40)
        painter.drawText(QRectF(32, 0, NODE_W - 38, HEADER_H), Qt.AlignVCenter, title)
        # ports
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.92)
        painter.setFont(font)
        for (name, is_output), port in self.ports.items():
            y = port.pos().y()
            painter.setPen(QColor("#c0392b") if name == ERROR_PORT else muted)
            box = QRectF(10, y - ROW_H / 2, NODE_W - 20, ROW_H)
            label = name
            if (name == AFTER and not is_output) or (name == DONE and is_output):
                font.setItalic(True)
                painter.setFont(font)
                label = "run after" if name == AFTER else "done"
            painter.drawText(box, Qt.AlignVCenter | (Qt.AlignRight if is_output else Qt.AlignLeft), label)
            if font.italic():
                font.setItalic(False)
                painter.setFont(font)
        if self.counts_down:  # when it starts the flow next; how long it waits, or the time left
            painter.setPen(pal.text().color())
            line = QRectF(10, self.height - FOOTER_H - COUNTDOWN_H, NODE_W - 20, COUNTDOWN_H)
            painter.drawText(line, Qt.AlignVCenter, painter.fontMetrics().elidedText(
                "⏱ " + (self.countdown or self.resting), Qt.ElideRight, int(line.width())))
        # footer: the run status (running its lines: its counter), else the type
        text = self.status_text if self.status else self.type_title
        if self.status == "running" and self.progress is not None:
            text = counter_text(self.progress)
        painter.setPen(self.status_color())
        footer = QRectF(10, self.height - FOOTER_H, NODE_W - 20, FOOTER_H - 4)
        painter.drawText(footer, Qt.AlignVCenter, painter.fontMetrics().elidedText(text, Qt.ElideRight, int(footer.width())))
        painter.setOpacity(1.0)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged and self.scene():
            self.scene().update_edges(self.block_id)
        return super().itemChange(change, value)


def counter_text(progress: tuple[int, int, int]) -> str:
    """A Loop's or a Merger's counter while it runs: done/N · k running (none running: done/N done)."""
    done, of, running = progress
    return f"{done}/{of} · {running} running" if running else f"{done}/{of} done"


def loop_colors() -> tuple[QColor, QColor]:
    """A Loop box's grey and its shadow: a step lighter than the canvas in a dark theme, darker in a light one, so it
    stands out from it either way; the shadow darker than both."""
    canvas = canvas_color()
    return (canvas.lighter(150), QColor(0, 0, 0, 150)) if is_dark() else (canvas.darker(108), QColor(0, 0, 0, 70))


LOOP_PORT_HELP = {
    ITEMS: "The list whose items it runs the blocks inside it for (a table: one item per row, as a dict of its "
           "columns).",
    ITEM: "Inside the loop: the item of the run of its blocks. Connect it to the blocks inside.",
    INDEX: "Inside the loop: the item's position, 1 to N. Connect it to the blocks inside.",
    RESULT: "Inside the loop: what each item gives back. Connect the block inside that gives it here.",
    RESULTS: "Every item's result, in the items' order (not the order they finished), once every item has run.",
}


class LoopItem(NodeItem):
    """A Loop on the canvas: a grey box with a darker shadow around the blocks inside it (fit), its icon and name at
    its top, while it runs its counter (done/N · k running) and progress bar, after it its result at its bottom. Its
    own ports are on its sides: items and run after on the left, results, done and error on the right; item and index
    (outputs) and result (an input), for the blocks inside, are inside it. Grab it by its top to move it, with its
    blocks; drag its bottom-right corner to resize it, never smaller than its blocks."""

    def __init__(self, block_id: str, spec: dict, registry):
        super().__init__(block_id, spec, registry)
        ui = spec.get("ui") or {}
        self.stored = QRectF(0, 0, _size(ui.get("width"), LOOP_W), _size(ui.get("height"), LOOP_H))  # its own size
        self.needed: QRectF | None = None  # what its blocks need of it
        self._resizing = None
        self._was = self.pos()
        self.setAcceptHoverEvents(True)
        self.setZValue(-1)
        self.fit([])

    def fit(self, inside: list[QRectF]):
        """Its box: its own size, grown to hold the blocks inside it (`inside`: where they are drawn on the canvas)
        with room around them; its ports and result line on it."""
        self.prepareGeometryChange()
        self.needed = None
        for r in inside:
            room = r.translated(-self.pos()).adjusted(-LOOP_SIDE, -LOOP_TOP, LOOP_SIDE, LOOP_BOTTOM)
            self.needed = room if self.needed is None else self.needed.united(room)
        self.rect = self.stored if self.needed is None else self.stored.united(self.needed)
        self._place()

    def _place(self):
        r = self.rect

        def row(i: int) -> float:
            return r.top() + HEADER_H + 10 + i * ROW_H + ROW_H / 2

        left = [n for n in self.inputs if n != RESULT] + [n for n in self.outputs if n in (ITEM, INDEX)]
        right = [n for n in self.outputs if n not in (ITEM, INDEX)] + [n for n in self.inputs if n == RESULT]
        for i, name in enumerate(left):
            inner = name in (ITEM, INDEX)
            self.ports[(name, inner)].setPos(r.left() + (INNER_X if inner else 0), row(i))
        for i, name in enumerate(right):
            inner = name == RESULT
            self.ports[(name, not inner)].setPos(r.right() - (INNER_X if inner else 0), row(i))
        self.footer.setRect(r.left(), r.bottom() - FOOTER_H, r.width() - GRIP, FOOTER_H)
        self.countdown_area.setRect(QRectF())

    def drawn_rect(self) -> QRectF:
        return self.rect.translated(self.pos())

    def row_output(self, hole: str) -> str | None:
        return None  # (its outputs are on its right side)

    def boundingRect(self):
        return self.rect.adjusted(-4, -4, SHADOW + 4, SHADOW + 4)

    def _header(self) -> QRectF:
        return QRectF(self.rect.left(), self.rect.top(), self.rect.width(), HEADER_H + 8)

    def _grip(self) -> QRectF:
        return QRectF(self.rect.right() - GRIP, self.rect.bottom() - GRIP, GRIP, GRIP)

    def shape(self) -> QPainterPath:
        """Its top (to grab, move or right-click it) and its corner (to resize it): elsewhere in it, the canvas's
        (selecting blocks inside it by dragging round them)."""
        path = QPainterPath()
        path.addRect(self._header())
        path.addRect(self._grip())
        return path

    def paint(self, painter: QPainter, option, widget=None):
        pal = QApplication.palette()
        r, (fill, shade) = self.rect, loop_colors()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shade)
        painter.drawRoundedRect(r.translated(SHADOW, SHADOW), 9, 9)
        muted = pal.placeholderText().color()
        pen = QPen(muted if self.old else QColor(STATUS_COLORS.get(self.status, pal.mid().color().name())),
                   2 if self.status in ("running", "success", "failed", "needs you") else 1.2)
        if self.status in ("skipped", "cancelled"):
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(r, 9, 9)
        if self.isSelected():
            painter.setPen(QPen(QColor(SELECTED[is_dark()]), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 11, 11)
        paint_icon(painter, QRectF(r.left() + 6, r.top() + 3, 22, 22), self.icon, self.color)
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(max(font.pointSizeF(), 9) * 0.95)
        painter.setFont(font)
        painter.setPen(pal.text().color())
        counter = counter_text(self.progress) if self.progress is not None else ""
        counter_w = painter.fontMetrics().horizontalAdvance(counter) if counter else 0
        name = QRectF(r.left() + 34, r.top(), max(r.width() - 48 - counter_w, 20), HEADER_H)
        painter.drawText(name, Qt.AlignVCenter, painter.fontMetrics().elidedText(
            self.block_id, Qt.ElideRight, int(name.width())))
        if counter:
            painter.drawText(QRectF(r.right() - 10 - counter_w, r.top(), counter_w, HEADER_H),
                             Qt.AlignVCenter | Qt.AlignRight, counter)
            bar = QRectF(r.left() + 10, r.top() + HEADER_H + 1, r.width() - 20, 4)
            painter.setPen(Qt.NoPen)
            painter.setBrush(shade)  # (its empty part: darker than the box in either theme)
            painter.drawRoundedRect(bar, 2, 2)
            done, of, _ = self.progress
            if of:
                painter.setBrush(QColor(STATUS_COLORS.get(self.status if self.status != "skipped" else "running",
                                                          STATUS_COLORS["running"])))
                painter.drawRoundedRect(QRectF(bar.topLeft(), QSizeF(bar.width() * done / of, bar.height())), 2, 2)
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * 0.92)
        for (port_name, is_output), port in self.ports.items():
            inner = port_name in (ITEM, INDEX, RESULT)
            painter.setPen(QColor("#c0392b") if port_name == ERROR_PORT else muted)
            font.setItalic(port_name in (AFTER, DONE) and not inner)
            painter.setFont(font)
            label = {AFTER: "run after"}.get(port_name, port_name) if not is_output else port_name
            x, y = port.pos().x(), port.pos().y()
            if inner and is_output:  # item, index: their names left of them
                box, align = QRectF(r.left() + 6, y - ROW_H / 2, INNER_X - 14, ROW_H), Qt.AlignRight
            elif inner:  # result: right of it
                box, align = QRectF(x + 8, y - ROW_H / 2, INNER_X - 10, ROW_H), Qt.AlignLeft
            elif is_output:
                box, align = QRectF(x - NODE_W, y - ROW_H / 2, NODE_W - 10, ROW_H), Qt.AlignRight
            else:
                box, align = QRectF(x + 10, y - ROW_H / 2, NODE_W - 20, ROW_H), Qt.AlignLeft
            painter.drawText(box, Qt.AlignVCenter | align, label)
        font.setItalic(False)
        painter.setFont(font)
        if self.status not in (None, "running"):  # (while it runs, the counter says it)
            painter.setPen(self.status_color())
            footer = QRectF(r.left() + 10, r.bottom() - FOOTER_H, r.width() - 20 - GRIP, FOOTER_H - 4)
            painter.drawText(footer, Qt.AlignVCenter, painter.fontMetrics().elidedText(
                self.status_text, Qt.ElideRight, int(footer.width())))
        painter.setPen(QPen(muted, 1.2))  # the corner to resize it
        for k in (4, 8):
            painter.drawLine(QPointF(r.right() - 3 - k, r.bottom() - 3), QPointF(r.right() - 3, r.bottom() - 3 - k))

    def hoverMoveEvent(self, event):
        self.setCursor(Qt.SizeFDiagCursor if self._grip().contains(event.pos()) else Qt.ArrowCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._grip().contains(event.pos()):
            self._resizing = (event.scenePos(), QRectF(self.rect))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._resizing:
            self._resize_to(event.scenePos())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._resizing:
            self._resize_to(event.scenePos())
            self._resizing = None
            event.accept()
            # Its size from where the flow file has it (its top-left there stays put: the canvas sees no move).
            self.scene().doc.set_box(self.block_id, self.rect.right(), self.rect.bottom())
            return
        super().mouseReleaseEvent(event)

    def _resize_to(self, at: QPointF):
        """Its bottom-right corner where the corner dragged from `pressed` is now: never smaller than its blocks need,
        nor than the least a box can be."""
        pressed, start = self._resizing
        right = max(start.right() + at.x() - pressed.x(), start.left() + LOOP_MIN_W)
        bottom = max(start.bottom() + at.y() - pressed.y(), start.top() + LOOP_MIN_H)
        if self.needed is not None:
            right, bottom = max(right, self.needed.right()), max(bottom, self.needed.bottom())
        self.prepareGeometryChange()
        self.rect = QRectF(start.topLeft(), QPointF(right, bottom))
        self._place()
        self.update()

    def itemChange(self, change, value):
        """Moving it moves the blocks inside it (those not selected: those move by themselves)."""
        if change == QGraphicsItem.ItemPositionChange:
            self._was = self.pos()
        elif change == QGraphicsItem.ItemPositionHasChanged and self.scene() is not None:
            moved = self.pos() - self._was
            for node in self.scene().inside(self.block_id):
                if not node.isSelected():
                    node.setPos(node.pos() + moved)
        return super().itemChange(change, value)


class SessionItem(LoopItem):
    """A Session on the canvas: a box drawn as a Loop's, around the blocks inside it, its icon and name at its top; it
    has no ports, counter nor progress bar (it does not run: the API Request blocks inside it share its cookies)."""

    has_ports = False


def _size(value, default: float) -> float:
    """A Loop's or a Session's width or height as its flow file has it (not a number there: as it is added)."""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else default


def _curve(a: QPointF, b: QPointF) -> QPainterPath:
    path = QPainterPath(a)
    dx = max(abs(b.x() - a.x()) / 2, 40)
    path.cubicTo(QPointF(a.x() + dx, a.y()), QPointF(b.x() - dx, b.y()), b)
    return path


def canvas_color() -> QColor:
    """The colour of the canvas behind the blocks."""
    window = QApplication.palette().window().color()
    return window.lighter(103) if not is_dark() else window.darker(110)


class LineNumber(QGraphicsItem):
    """The number of a line, on its connection from a Splitter that runs its lines one after another: in the text
    colour, on a round patch of the canvas's colour (the connection does not run through it)."""

    R = 9

    def __init__(self, edge: "EdgeItem", number: int):
        super().__init__(edge)
        self.number = str(number)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return QRectF(-self.R - 1, -self.R - 1, 2 * self.R + 2, 2 * self.R + 2)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#8a9bb0"), 1.5))
        painter.setBrush(canvas_color())
        painter.drawEllipse(QPointF(0, 0), self.R, self.R)
        font = QFont(painter.font())
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QApplication.palette().text().color())
        painter.drawText(QRectF(-self.R, -self.R, 2 * self.R, 2 * self.R), Qt.AlignCenter, self.number)


class EdgeItem(QGraphicsPathItem):
    def __init__(self, src_port: PortItem, dst_port: PortItem, number: int | None = None):
        super().__init__()
        self.src_port, self.dst_port = src_port, dst_port
        self.text = edge_text(src_port.node.block_id, src_port.name, dst_port.node.block_id, dst_port.name)
        self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.setZValue(0)
        self.number = None if number is None else LineNumber(self, number)
        self.update_path()

    def update_path(self):
        self.setPath(_curve(self.src_port.anchor(), self.dst_port.anchor()))
        if self.number is not None:  # near the Splitter, where the connections have parted
            path = self.path()
            self.number.setPos(path.pointAtPercent(path.percentAtLength(min(160, 0.4 * path.length()))))

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(self.path())

    def paint(self, painter, option, widget=None):
        color = QColor(SELECTED[is_dark()] if self.isSelected() else "#8a9bb0")
        pen = QPen(color, 2.5 if self.isSelected() else 2)
        if self.src_port.name == ERROR_PORT:
            pen.setColor(QColor("#c0392b") if not self.isSelected() else color)
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self.path())


def value_html(text: str) -> str:
    """A value as shown when hovering: escaped, to go inside <pre>. A long one (e.g. a wide table's rows): its first
    4,000 characters, then how many it has."""
    return html.escape(_label(text, 4000, len(text)), quote=False)


def _needs_you_shown(info: dict) -> tuple[str, str]:
    """Under a block that needs you (RL-15), and hovering it: what may already have happened and when
    (info["needs_you"]: "<what> at 09:02"; not known: its error)."""
    needs = info.get("needs_you") or info.get("error") or ""
    tip = html.escape(f"needs you: {needs}")
    if info.get("error") and info["error"] != needs:
        tip += f"<pre>{value_html(info['error'])}</pre>"
    return "needs you: " + _short(needs, 48), tip


def _short(text: str, n: int = 60) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


NOTE_STYLES = {"title": 22, "heading": 16, "normal": 11, "small": 9}  # point sizes


def note_font(note: dict) -> QFont:
    """The font of a text on the canvas (as read_note gives it): its font (any installed one; else the usual), style and
    emphasis."""
    font = QFont(note["font"]) if note.get("font") else QFont(QApplication.font())
    font.setPointSizeF(float(note.get("size") or NOTE_STYLES.get(note.get("style") or "normal", NOTE_STYLES["normal"])))
    font.setBold(bool(note.get("bold")) or note.get("style") == "title")
    font.setItalic(bool(note.get("italic")))
    font.setUnderline(bool(note.get("underline")))
    return font


class NoteItem(QGraphicsTextItem):
    """Text on the canvas (a title, a remark). Double-click to write in it, drag to move it. When it is
    selected: drag its corner to make the text bigger or smaller, its right edge to change where its
    lines wrap. Properties has its style, size and font."""

    def __init__(self, note_id: str, note: dict):
        super().__init__(str(note.get("text", "")))
        self.note_id = self.typing_of = note_id
        note, _ = read_note(note)
        self.setFont(note_font(note))
        self.setDefaultTextColor(QApplication.palette().text().color())
        if note["width"]:
            self.setTextWidth(float(note["width"]))  # its lines wrap at this width
        self.setPos(note["x"], note["y"])
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        self.setZValue(0)
        self.setToolTip("Text: double-click to write in it. Selected: drag its corner to make it bigger or "
                        "smaller, its right edge to change where its lines wrap.")
        self._resizing = None  # "scale" (the corner) or "wrap" (the right edge) while dragging one

    @property
    def editing(self) -> bool:
        return bool(self.textInteractionFlags() & Qt.TextEditable)

    def _text_rect(self) -> QRectF:
        return super().boundingRect()

    def drawn_rect(self) -> QRectF:
        """Where its text is on the canvas (without the room for its grips)."""
        return self._text_rect().translated(self.pos())

    def boundingRect(self) -> QRectF:
        # Room for the grips, just outside the text (so they never overlap, however short the text).
        return self._text_rect().adjusted(0, 0, HANDLE, HANDLE)

    def _grips_shown(self) -> bool:
        return self.isSelected() and not self.editing

    def shape(self) -> QPainterPath:
        """The text, and its grips while they are shown (else the space next to it is the canvas's)."""
        path = QPainterPath()
        path.addRect(self._text_rect())
        if self._grips_shown():
            path.addRect(self._handle())
            path.addRect(self._edge())
        return path

    def contains(self, point) -> bool:
        return self.shape().contains(point)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedChange:
            self.prepareGeometryChange()  # its grips (and what they let you grab) come and go
        return super().itemChange(change, value)

    def _handle(self) -> QRectF:
        """Past the bottom-right corner: makes the text bigger or smaller."""
        r = self._text_rect()
        return QRectF(r.right(), r.bottom(), HANDLE, HANDLE)

    def _edge(self) -> QRectF:
        """Right of the text, halfway down: where its lines wrap."""
        r = self._text_rect()
        return QRectF(r.right(), r.center().y() - HANDLE / 2, HANDLE, HANDLE)

    def _grip_at(self, pos) -> str | None:
        if not self._grips_shown():
            return None
        return "scale" if self._handle().contains(pos) else "wrap" if self._edge().contains(pos) else None

    def paint(self, painter: QPainter, option, widget=None):
        selected = self.isSelected()
        option.state &= ~QStyle.State_Selected  # its own outline, below
        option.state &= ~QStyle.State_HasFocus
        if self.defaultTextColor() != QApplication.palette().text().color():  # the theme changed since
            self.setDefaultTextColor(QApplication.palette().text().color())
        super().paint(painter, option, widget)
        if selected or self.editing:
            color = QColor(SELECTED[is_dark()])
            painter.setPen(QPen(color, 1.5, Qt.SolidLine if self.editing else Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self._text_rect().adjusted(1, 1, -1, -1))
            if not self.editing:
                painter.setBrush(color)
                painter.drawRect(self._handle())
                painter.drawRect(self._edge())

    # --- writing in it on the canvas ---------------------------------------------------

    def mouseDoubleClickEvent(self, event):
        if not self.editing:
            self.start_editing()
        super().mouseDoubleClickEvent(event)

    def start_editing(self):
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus(Qt.MouseFocusReason)
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.clearFocus()  # done writing
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self.editing:
            # Later: saving rebuilds the canvas, which must not delete this item while Qt is still using it.
            self.stop_editing(now=False)

    def stop_editing(self, now: bool):
        """Done writing: what you wrote goes into the flow (now, or just after the event being handled)."""
        if not self.editing:
            return
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        self.update()
        scene = self.scene()
        if scene is not None:
            scene.write_note_text(self.note_id, self.toPlainText(), now)

    # --- resizing ------------------------------------------------------------------------

    def hoverMoveEvent(self, event):
        grip = self._grip_at(event.pos())
        self.setCursor({"scale": Qt.SizeFDiagCursor, "wrap": Qt.SizeHorCursor}.get(grip, Qt.ArrowCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        grip = self._grip_at(event.pos()) if event.button() == Qt.LeftButton else None
        if grip:
            self._resizing = grip
            rect = self._text_rect()
            self._start = (event.pos(), rect.width(), rect.height(), self.font().pointSizeF(), self.textWidth())
            event.accept()
            return
        super().mousePressEvent(event)

    def _resize_to(self, pos):
        # From where the drag began: a click without moving changes nothing.
        pressed, width, height, size, wrap = self._start
        dx, dy = pos.x() - pressed.x(), pos.y() - pressed.y()
        if self._resizing == "wrap":
            if dx:
                self.setTextWidth(max(40.0, width + dx))
            return
        # The corner scales the text (and where it wraps, so its lines stay the same), following the
        # direction you dragged most: right or down for bigger, left or up for smaller.
        scale = max((width + dx) / width if abs(dx) / width >= abs(dy) / height else (height + dy) / height, 0.01)
        scale = min(max(scale, NOTE_SIZES[0] / size), NOTE_SIZES[1] / size)
        font = self.font()
        font.setPointSizeF(size * scale)
        self.setFont(font)
        if wrap > 0:
            self.setTextWidth(wrap * scale)

    def mouseMoveEvent(self, event):
        if self._resizing:
            self._resize_to(event.pos())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._resizing:
            self._resize_to(event.pos())
            event.accept()
            values = {"width": round(self.textWidth())} if self.textWidth() > 0 else {}
            if self._resizing == "scale" and self.font().pointSizeF() != self._start[3]:
                font = self.font()
                font.setPointSizeF(round(font.pointSizeF(), 1))  # as it is saved
                self.setFont(font)
                values["size"] = font.pointSizeF()
            self._resizing = None
            self.scene().doc.set_note_values(self.note_id, values)
            return
        super().mouseReleaseEvent(event)


class ShapeItem(QGraphicsItem):
    """An arrow or a Box on the canvas, to point at something or to go around some blocks: it does not run. Drag an
    arrow by its line, a Box by its frame (a click inside a Box reaches what is there); when it is selected, drag one of
    its handles, at the ends of an arrow or the corners of a Box, to change its size (the canvas draws them and takes
    their drag, see FlowScene). Properties has its look."""

    editing = False  # (as a NoteItem's: nothing is written in it)

    def __init__(self, note_id: str, note: dict):
        super().__init__()
        self.note_id = note_id
        self.look, _ = read_note(note)
        self.is_box = self.look["kind"] == "box"
        self.size = self._large_enough(QPointF(self.look["width"], self.look["height"]))  # from its pos()
        self.setPos(self.look["x"], self.look["y"])
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable)
        self.setAcceptHoverEvents(True)
        # Under what is there: an arrow under the lines (they take the click where they cross), a Box behind everything
        # (in a Loop: over the Loop's grey, see FlowScene._place_boxes).
        self.setZValue(-2 if self.is_box else -0.01)
        self.setToolTip("Box: drag its frame to move it with what is wholly inside. Selected: drag a corner to change "
                        "its size." if self.is_box else
                        "Arrow: drag it to move it. Selected: drag one of its ends to where it should be.")

    def _large_enough(self, size: QPointF) -> QPointF:
        """That size, or the least one there is: its sides (a Box), its length (an arrow)."""
        if self.is_box:
            return QPointF(max(size.x(), LEAST), max(size.y(), LEAST))
        length = math.hypot(size.x(), size.y())
        return size if length >= LEAST else size * (LEAST / length) if length >= 1 else QPointF(LEAST, 0)

    def _rect(self) -> QRectF:
        return QRectF(QPointF(0, 0), self.size).normalized()

    def drawn_rect(self) -> QRectF:
        """Where its line or its frame is on the canvas."""
        half = self.look["thickness"] / 2
        return self._rect().translated(self.pos()).adjusted(-half, -half, half, half)

    def _head(self) -> float:
        """How long an arrow's head is (half as wide to each side of its line); 0 for a Box."""
        if self.is_box:
            return 0
        length = math.hypot(self.size.x(), self.size.y())
        return min(8 + 2.5 * self.look["thickness"], length / 2 if self.look["heads"] == "both" else length)

    def boundingRect(self) -> QRectF:
        room = max(HANDLE, self.look["thickness"], self._head()) + 1  # (for its handles and an arrow's heads)
        return self._rect().adjusted(-room, -room, room, room)

    def handles(self) -> dict[tuple[int, int], QRectF]:
        """Its handles: just outside each corner of a Box, just past each end of an arrow, by what they pull: (0 its
        left or 1 its right, 0 its top or 1 its bottom); an arrow's start (0, 0) or its end (1, 1)."""
        w, h = self.size.x(), self.size.y()
        square = QRectF(-HANDLE / 2, -HANDLE / 2, HANDLE, HANDLE)
        if self.is_box:
            return {(right, bottom): square.translated(w * right + HANDLE * (right - 0.5),
                                                       h * bottom + HANDLE * (bottom - 0.5))
                    for right in (0, 1) for bottom in (0, 1)}
        past = self.size * (HANDLE / 2 / math.hypot(w, h))
        return {(0, 0): square.translated(-past), (1, 1): square.translated(self.size + past)}

    def handle_at(self, at: QPointF) -> tuple[int, int] | None:
        """The handle at the canvas's spot `at`, while it is selected."""
        if not self.isSelected():
            return None
        return next((which for which, square in self.handles().items() if square.contains(at - self.pos())), None)

    def pull(self, which: tuple[int, int], first: tuple[QPointF, QPointF], by: QPointF):
        """Its handle `which` dragged `by` so far from where it was at `first` (its pos() and size then): the opposite
        corner or end stays where it is."""
        pos, size = first
        moved = QPointF(by.x() * (1 if which[0] else -1), by.y() * (1 if which[1] else -1))
        self.prepareGeometryChange()
        self.size = self._large_enough(size + moved)
        self.setPos(pos.x() + (0 if which[0] else size.x() - self.size.x()),
                    pos.y() + (0 if which[1] else size.y() - self.size.y()))
        self.update()

    def where(self) -> dict:
        """Its place and size as the flow file has them (whole numbers)."""
        end = self.pos() + self.size
        x, y = round(self.x()), round(self.y())
        return {"x": x, "y": y, "width": round(end.x()) - x, "height": round(end.y()) - y}

    def _frame(self) -> QPainterPath:
        """The line of a Box's frame: its corners are round."""
        path, rect = QPainterPath(), self._rect()
        radius = min(12 + self.look["thickness"] / 2, rect.width() / 2, rect.height() / 2)
        path.addRoundedRect(rect, radius, radius)
        return path

    def shape(self) -> QPainterPath:
        """What you grab it by: its line or its frame, and its handles while they are shown."""
        stroker = QPainterPathStroker()
        stroker.setWidth(max(self.look["thickness"] + 6, 10))
        line = QPainterPath()
        if self.is_box:
            line = self._frame()
        else:
            line.lineTo(self.size)
        path = stroker.createStroke(line)
        if self.isSelected():
            for square in self.handles().values():
                path.addRect(square)
        return path

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemSelectedChange:
            self.prepareGeometryChange()  # its handles (and what they let you grab) come and go
        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None):
        color = QColor(self.look["color"]) if self.look["color"] else QApplication.palette().text().color()
        thickness = self.look["thickness"]
        painter.setPen(QPen(color, thickness, Qt.DashLine if self.look["dashed"] else Qt.SolidLine, Qt.FlatCap))
        painter.setBrush(Qt.NoBrush)
        if self.is_box:
            painter.drawPath(self._frame())
            return
        start, end, head = QPointF(0, 0), self.size, self._head()
        along = self.size / math.hypot(self.size.x(), self.size.y())
        side = QPointF(-along.y(), along.x()) * head / 2
        tips = {"one": [(end, along)], "both": [(end, along), (start, -along)], "none": []}[self.look["heads"]]
        # The line stops inside the heads: thick, it does not show beside their points.
        painter.drawLine(start + along * head * 0.9 * (len(tips) == 2), end - along * head * 0.9 * (len(tips) > 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        for tip, towards in tips:
            painter.drawPolygon([tip, tip - towards * head + side, tip - towards * head - side])

    def hoverMoveEvent(self, event):
        which = self.handle_at(event.scenePos())
        self.setCursor(Qt.ArrowCursor if which is None else Qt.SizeAllCursor if not self.is_box else
                       Qt.SizeFDiagCursor if which[0] == which[1] else Qt.SizeBDiagCursor)
        super().hoverMoveEvent(event)


def note_item(note_id: str, note: dict) -> NoteItem | ShapeItem:
    """A text or a shape of the flow, drawn."""
    return (ShapeItem if "shape" in note else NoteItem)(note_id, note)


class FlowScene(QGraphicsScene):
    # Each with whether it was chosen: False when the canvas is only drawn again after a change to the flow.
    block_selected = Signal(object, bool)  # block id or None
    block_clicked = Signal(str)  # a left click on the block that alone is selected already (no block_selected then)
    note_selected = Signal(str, bool)  # a text or a shape on the canvas, when it alone is selected
    not_added = Signal(str)  # why a text or a shape is not put on the canvas
    block_menu = Signal(str, object, str)  # block id, screen position, the input hole right-clicked ("": none)
    canvas_menu = Signal(object, object)  # scene position, screen position (right-click on empty canvas)

    def __init__(self, doc: FlowDocument):
        super().__init__()
        self.doc = doc
        self.nodes: dict[str, NodeItem] = {}
        self.note_items: dict[str, NoteItem | ShapeItem] = {}
        self.countdowns = ByBlock(doc)  # Schedule or Wait block -> (text, tip)
        self.edge_items: list[EdgeItem] = []
        self.statuses = ByBlock(doc)  # block -> (status, text, tip)
        # block -> (the block before it that ran again, by its id; in which run): its result on the canvas was made
        # before that
        self.old = ByBlock(doc)
        # A Loop's items, a Merger's lines (set to each line as it finishes): (done, of, running), in the run on screen
        self.progress = ByBlock(doc)
        self.off: set[str] = set()  # blocks connected to no start block (in a flow with start blocks)
        self.values = ByBlock(doc)  # block -> port -> text, from the run on screen
        self._drag_from: PortItem | None = None
        self._drag_line: QGraphicsPathItem | None = None
        # A handle of a shape being dragged: the shape, the handle, where it was pressed, its place and size then.
        self._pulled: tuple[ShapeItem, tuple[int, int], QPointF, tuple[QPointF, QPointF]] | None = None
        # What a drag takes along with a Box or a Loop: (the item, the one it goes with, how far it is from that)
        self._along: list[tuple[QGraphicsItem, QGraphicsItem, QPointF]] = []
        self._rebuilding = False
        # Rebuilding deletes every item; never do that while Qt is still delivering a mouse event
        # to one of them (it would use a deleted item and crash). Such rebuilds wait until after.
        self._in_mouse_event = False
        self._in_selection = False  # telling others what is selected (they may change the flow meanwhile)
        self._rebuild_pending = False
        self.hand = False  # the mouse pointer over the canvas is a hand (FlowView._show_hand)
        self.setSceneRect(-5000, -5000, 10000, 10000)
        self.selectionChanged.connect(self._on_selection)
        doc.changed.connect(self.rebuild)
        self.rebuild()

    @property
    def registry(self):
        """The block types of the flow (its document's: those of the blocks folder and its own Local blocks)."""
        return self.doc.registry

    # --- building from the document ---------------------------------------------

    def rebuild(self):
        if self._in_mouse_event or self._in_selection:
            if not self._rebuild_pending:
                self._rebuild_pending = True
                QTimer.singleShot(0, self, self._deferred_rebuild)
            return
        renamed, self.doc.renamed = self.doc.renamed, {}
        selected = {renamed.get(b, b) for b in self.selected_block_ids()}
        selected_notes = set(self.selected_note_ids())
        # Text being written on the canvas when something else changes the flow: kept, written just after.
        writing = [(i.note_id, i.toPlainText()) for i in self.note_items.values() if i.editing]
        for note_id, text in writing:
            self.note_items[note_id].setTextInteractionFlags(Qt.NoTextInteraction)  # (no writing on its way out)
            self.write_note_text(note_id, text, now=False)
        self._rebuilding = True
        self.clear()
        self.nodes, self.edge_items, self.note_items = {}, [], {}
        self._pulled, self._along = None, []
        lines = self.doc.lines(self.registry)
        self.off = ({b for b, spec in self.doc.blocks.items() if spec.get("type") != SESSION}  # (a Session runs in none)
                    - set().union(*lines.values()) if lines else set())
        for note_id, note in self.doc.notes.items():
            item = note_item(note_id, note)
            self.addItem(item)
            self.note_items[note_id] = item
            item.setSelected(note_id in selected_notes)
        for block_id, spec in self.doc.blocks.items():
            node = {LOOP: LoopItem, SESSION: SessionItem}.get(spec.get("type"), NodeItem)(block_id, spec, self.registry)
            self.addItem(node)
            self.nodes[block_id] = node
            node.set_status(*self._shown_status(block_id))
            if block_id in self.countdowns:
                node.set_countdown(*self.countdowns[block_id])
            if block_id in self.progress:
                node.set_progress(self.progress[block_id])
            node.setSelected(block_id in selected)
        self._place_boxes()
        numbered = self.doc.numbered_lines(self.registry)
        for src, sp, dst, dp in self.doc.edges():
            a = self.nodes.get(src) and self.nodes[src].ports.get((sp, True))
            b = self.nodes.get(dst) and self.nodes[dst].ports.get((dp, False))
            if a and b:
                edge = EdgeItem(a, b, numbered.get(src, {}).get(dst) if sp == LINES else None)
                self.addItem(edge)
                self.edge_items.append(edge)
        self._rebuilding = False
        self.refresh_tooltips()
        self._on_selection(chosen=False)

    def _place_boxes(self):
        """Each Loop's box round its blocks, the innermost first (a Loop inside it is one of them), drawn over the boxes
        around it. A Box (the shape) wholly inside a Loop's box is drawn over that one's grey, under the Loops in it."""
        loops = [b for b, node in self.nodes.items() if isinstance(node, LoopItem)]
        for loop in sorted(loops, key=lambda b: len(self.doc.containers(b)), reverse=True):
            self.nodes[loop].fit([node.drawn_rect() for node in self.inside(loop)])
            self.nodes[loop].setZValue(-1 + 0.1 * min(len(self.doc.containers(loop)), 9))
        for item in self.shape_items():
            around = [self.nodes[b].zValue() for b in loops if self.nodes[b].drawn_rect().contains(item.drawn_rect())]
            if item.is_box and around:
                item.setZValue(max(around) + 0.05)

    def shape_items(self) -> list[ShapeItem]:
        return [item for item in self.note_items.values() if isinstance(item, ShapeItem)]

    # --- values from the run on screen, shown when hovering ----------------------------

    def set_values(self, block_id: str, values: dict):
        """What a block's outputs produced in the run on screen: {port: readable text}."""
        self.values[block_id] = dict(values)
        self.refresh_tooltips()

    def clear_values(self):
        self.values = ByBlock(self.doc)
        self.refresh_tooltips()

    def _value(self, block_id, port):
        text = self.values.get(block_id, {}).get(port)
        return None if text is None else value_html(text)

    def refresh_tooltips(self):
        for node in self.nodes.values():
            for (name, is_output), port in node.ports.items():
                port.setToolTip(self._port_tooltip(node, name, is_output))
        for edge in self.edge_items:
            value = self._value(edge.src_port.node.block_id, edge.src_port.name)
            edge.setToolTip(f"<b>{html.escape(edge.text)}</b>" + (f"<pre>{value}</pre>" if value is not None else ""))

    def _port_tooltip(self, node, name, is_output) -> str:
        head = f"<b>{html.escape(node.block_id)}.{html.escape(name)}</b>"
        if isinstance(node, LoopItem) and name in LOOP_PORT_HELP:
            head += f"<br>{html.escape(LOOP_PORT_HELP[name])}"
        if name == AFTER and not is_output:
            head += ("<br>Run after: connect an output of another block (or a start block's 'start') here to make "
                     "this block wait for it. Its value is not used.")
        elif name == DONE and is_output:
            head += ("<br>Done: fires when this block has finished successfully, even if it produced none of its other "
                     "outputs. Connect it to another block's 'run after'. No data goes out through here.")
        if is_output:
            value = self._value(node.block_id, name)
            return head + (f"<pre>{value}</pre>" if value is not None else "<br><i>No value in the run on screen.</i>")
        sources = [(s, sp) for s, sp, d, dp in self.doc.edges() if d == node.block_id and dp == name]
        if not sources:
            return head + "<br><i>Not connected.</i>"
        parts = []
        for src, sp in sources:
            value = self._value(src, sp)
            parts.append(f"from <b>{html.escape(src)}.{html.escape(sp)}</b>"
                         + (f"<pre>{value}</pre>" if value is not None else ": <i>nothing arrived in the run on screen</i>"))
        return head + "<br>" + "<br>".join(parts)

    def inside(self, loop: str) -> list[NodeItem]:
        """The blocks (and Loops, Sessions) directly inside a Loop or a Session."""
        return [self.nodes[b] for b, spec in self.doc.blocks.items() if spec.get("inside") == loop and b in self.nodes]

    def loop_at(self, at: QPointF, leaving=()) -> str | None:
        """The innermost Loop or Session whose box holds the point `at` (none of `leaving`)."""
        found = [(item.rect.width() * item.rect.height(), b) for b, item in self.nodes.items()
                 if isinstance(item, LoopItem) and b not in leaving and item.drawn_rect().contains(at)]
        return min(found)[1] if found else None

    def set_progress(self, block_id: str, done: int, of: int, running: int):
        """A Loop's items, or a Merger's lines (set to each line as it finishes), in the run on screen: how many are
        done, of how many, and how many run now."""
        self.progress[block_id] = (done, of, running)
        if block_id in self.nodes:
            self.nodes[block_id].set_progress(self.progress[block_id])

    def update_edges(self, block_id: str):
        for edge in self.edge_items:
            if block_id in (edge.src_port.node.block_id, edge.dst_port.node.block_id):
                edge.update_path()

    def set_status(self, block_id: str, status: str | None, text: str = "", tip: str = ""):
        """A block's result on the canvas: `text` under it (short), `tip` (HTML) when hovering that."""
        if status is None:
            self.statuses.pop(block_id, None)
            self.old.pop(block_id, None)
            if self.progress.pop(block_id, None) is not None and block_id in self.nodes:
                self.nodes[block_id].set_progress(None)
        else:
            self.statuses[block_id] = (status, text, tip or html.escape(text))
        if block_id in self.nodes:
            self.nodes[block_id].set_status(*self._shown_status(block_id))

    def set_old(self, old: dict[str, tuple]):
        """The results on the canvas made before a block before them ran again: {block: (that block, its run)}, or, for
        items carried on (MainWindow._kept_older), (that block, its run, the block to run from to make them new, the run
        whose state to load first or None).
        Each is marked old; the others no longer are."""
        was, self.old = self.old, ByBlock(self.doc, {
            b: (self.doc.kept_by(by), run, *map(self.doc.kept_by, start[:1]), *start[1:])
            for b, (by, run, *start) in old.items()})
        for block_id in [b for b in self.nodes if was.get(b) != self.old.get(b)]:
            self.nodes[block_id].set_status(*self._shown_status(block_id))

    def _shown_status(self, block_id: str) -> tuple[str | None, str, str, bool]:
        """Under a block: its result on the canvas, and whether it is old (then it says so, and hovering it why);
        without one, that it is off if no start block leads to it (not a result: it goes away once the block is
        connected to a line)."""
        if block_id not in self.statuses:
            return (*(OFF if block_id in self.off else (None, "", "")), False)
        status, text, tip = self.statuses[block_id]
        if block_id not in self.old:
            return status, text, tip, False
        by, run_id, *start = self.old[block_id]
        by, *names = (html.escape(name) if isinstance(name, str) else "a block before it"  # (deleted since: not named)
                      for name in map(self.doc.block_kept_by, (by, *start[:1])))  # (by their names now)
        why = f"made before {by} ran again (run #{run_id}). Right-click → Run only this block to bring it up to date."
        if start:
            first = f"Load the state of run #{start[1]} in Run history, then right" if start[1] else "Right"
            why = (f"made with what {by} gave before it ran again (run #{run_id}). {first}-click {names[0]} → Run from "
                   "this block on (Run all again if it asks) to make it with the new.")
        return status, "old · " + text, f"<p><b>Old:</b> {why}</p>" + tip, True

    def show_result(self, block_id: str, info: dict):
        """A block's result in a run (an event of the run, or its row in the history), made at info["finished"]: under
        it, and on its outputs when hovering them. A block inside a Loop, over its items (info["items"]; or after a
        Merger set to each line as it finishes, over its lines' runs): how they ended (✓ 4 ✕ 1) under it; hovering
        it, what the last item (or line) to end gave, saying which it was."""
        items = info.get("items")
        status = items["status"] if items else info.get("status")
        values = dict(info.get("previews") or {})
        if status == "success":
            values["done"] = "finished successfully"
        elif status in ("failed", "needs you") and info.get("error"):
            values["error"] = info["error"]
        self.set_values(block_id, values)
        attempts = info.get("attempts") or 0
        retried = f" · retried {attempts - 1}×" if attempts > 1 else ""
        if status == "success":
            # (the summary whole, on one line: where it shortens a value it says so, with its count of characters)
            text = "✓ " + " ".join((info.get("summary") or "done").split()) + retried
            # Hovering it shows each output as the connections do (e.g. JSON laid out).
            tip = "".join(f"<b>{html.escape(port)}</b><pre>{value_html(value)}</pre>"
                          for port, value in (info.get("previews") or {}).items())
            tip = (tip or html.escape(info.get("summary") or "done")) + html.escape(retried)
        elif status == "failed":
            text = "✕ " + _short(info.get("error") or "failed", 48)
            tip = f"<pre>{value_html(info.get('error') or 'failed')}</pre>"
        elif status == "needs you":
            text, tip = _needs_you_shown(info)
        elif status == "skipped" and info.get("summary"):
            text, tip = f"skipped · {info['summary']}", html.escape(f"skipped: {info['summary']}")
        else:
            text = tip = status
        if items:
            text = items["ended"]
            run_of = "line" if items["last"].startswith("[line ") else "item"  # (its tag: [line load], [item 2/5])
            tip = (f"<p><b>{html.escape(items['ended'])}</b> · the last {run_of} to end: "
                   f"{html.escape(items['last'])}, {html.escape(status)}</p>{tip}")
        for port, why in (info.get("not_kept") or {}).items():  # (a loaded run's: what a re-run cannot have)
            tip += f"<p><b>{html.escape(port)}</b>: value not kept: {html.escape(why)}</p>"
        if info.get("finished"):  # (not known if the run process died mid-block)
            tip += ('<p align="right" style="color:gray; font-size:small">results from '
                    f'{info["finished"].replace("T", " ")[:19]}</p>')
        self.set_status(block_id, info.get("status"), text, tip)

    def set_countdown(self, block_id: str, text: str, tip: str = ""):
        """Under a Schedule block: when it starts the flow next; under a Wait block: the time left while it waits ("":
        how long it waits)."""
        self.countdowns[block_id] = (text, tip)
        if block_id in self.nodes and (self.nodes[block_id].countdown, self.nodes[block_id].countdown_area.toolTip()) != (text, tip):
            self.nodes[block_id].set_countdown(text, tip)

    def clear_statuses(self):
        for block_id in list(self.statuses) + list(self.progress):
            self.set_status(block_id, None)
        self.clear_values()

    # --- selection ----------------------------------------------------------------

    def selected_block_ids(self) -> list[str]:
        return [i.block_id for i in self.selectedItems() if isinstance(i, NodeItem)]

    def write_note_text(self, note_id: str, text: str, now: bool):
        """Put text written on the canvas into the flow (nothing if it is empty or unchanged)."""
        def write():
            if note_id in self.doc.notes and text.strip() and text != self.doc.notes[note_id].get("text"):
                self.doc.set_note_value(note_id, "text", text)
        if now:
            write()
        else:
            QTimer.singleShot(0, self, write)

    def commit_editing(self):
        """Before saving, running or closing: what is being written on the canvas goes into the flow."""
        for item in list(self.note_items.values()):
            if item.editing:
                item.stop_editing(now=True)
                return  # (writing it rebuilt the canvas)

    def add_note_at(self, at: QPointF, shape: str | None = None) -> str | None:
        """Put a text on the canvas (`shape`: an arrow or a box, its middle there) and select it (to write it in
        Properties, or double-click it). None: not put there, `notes` in the flow file has something else."""
        if not self.doc.takes_notes:
            self.not_added.emit(" ".join(self.doc.wrong_notes()))
            return None
        note_id = self.doc.add_note(at.x(), at.y()) if shape is None else self.doc.add_shape(shape, at.x(), at.y())
        if note_id in self.note_items:  # (a rebuild during a mouse event happens just after)
            self.clearSelection()
            self.note_items[note_id].setSelected(True)
        else:
            QTimer.singleShot(0, self, lambda: note_id in self.note_items and (
                self.clearSelection(), self.note_items[note_id].setSelected(True)))
        return note_id

    def selected_note_ids(self) -> list[str]:
        return [i.note_id for i in self.selectedItems() if isinstance(i, (NoteItem, ShapeItem))]

    def _on_selection(self, chosen=True):
        if self._rebuilding:
            return
        ids, notes = self.selected_block_ids(), self.selected_note_ids()
        # Showing the selection saves the field being edited, which can change the flow: its rebuild
        # waits until Qt is done with this selection change (it would delete the items in it).
        self._in_selection = True
        try:
            self.block_selected.emit(ids[0] if len(ids) == 1 else None, chosen)
            if not ids and len(notes) == 1:
                self.note_selected.emit(notes[0], chosen)
        finally:
            self._in_selection = False

    def delete_selected(self):
        blocks, notes = self.selected_block_ids(), self.selected_note_ids()
        edges = [i.text for i in self.selectedItems() if isinstance(i, EdgeItem)]
        if blocks or edges or notes:
            self.doc.remove(blocks, edges, notes)

    # --- connecting ports and moving nodes ---------------------------------------

    def _port_at(self, pos: QPointF) -> PortItem | None:
        for item in self.items(pos):
            if isinstance(item, PortItem):
                return item
        return None

    def _deferred_rebuild(self):
        self._rebuild_pending = False
        self.rebuild()

    def _mouse(handler):  # noqa: N805 - a decorator used inside the class body
        def wrapped(self, event):
            self._in_mouse_event = True
            try:
                handler(self, event)
            finally:
                self._in_mouse_event = False
        return wrapped

    def _goes_along(self) -> list[tuple[QGraphicsItem, QGraphicsItem, QPointF]]:
        """What the drag that begins now takes along (see _along): with a Box all that is wholly inside it, with a Loop
        the arrows and Boxes wholly inside it (its blocks move with it anyway: LoopItem.itemChange)."""
        def with_blocks(item) -> list[QGraphicsItem]:
            blocks = self.doc.within(item.block_id) if isinstance(item, LoopItem) else ()
            return [item, *(self.nodes[b] for b in blocks)]

        # (a Loop before the blocks in it: they go with it)
        items = sorted(self.nodes.values(), key=lambda node: len(self.doc.containers(node.block_id)))
        items += self.note_items.values()
        grabbed, along = self.mouseGrabberItem(), []
        moving = [i for item in items if item.isSelected() or item is grabbed for i in with_blocks(item)]
        for lead in moving:  # (it grows: a Box inside a Box takes its own along)
            is_box = isinstance(lead, ShapeItem) and lead.is_box
            for item in items if is_box else self.shape_items() if isinstance(lead, LoopItem) else ():
                if item not in moving and lead.drawn_rect().contains(item.drawn_rect()):
                    along.append((item, lead, item.pos() - lead.pos()))
                    moving += with_blocks(item)
        return along

    def _pull_handle(self, event) -> bool:
        """The left button pressed on a handle of a selected shape: it is dragged from here. A handle is over all else
        there, as it is drawn (drawForeground)."""
        for item in self.shape_items() if event.button() == Qt.LeftButton else ():
            which = item.handle_at(event.scenePos())
            if which is not None:
                self._pulled = (item, which, event.scenePos(), (item.pos(), item.size))
                event.accept()
                return True
        return False

    @_mouse
    def mousePressEvent(self, event):
        if self._pull_handle(event):
            return
        port = self._port_at(event.scenePos()) if event.button() == Qt.LeftButton else None
        if port is not None:
            self._drag_from = port
            self._drag_line = QGraphicsPathItem()
            self._drag_line.setPen(QPen(QColor(SELECTED[is_dark()]), 2, Qt.DashLine))
            self._drag_line.setZValue(2)
            self.addItem(self._drag_line)
            event.accept()
            return
        selected = self.selected_block_ids()
        super().mousePressEvent(event)
        node = self.mouseGrabberItem()  # the item that took the press
        if (event.button() == Qt.LeftButton and isinstance(node, NodeItem)
                and selected == [node.block_id] == self.selected_block_ids()):
            self.block_clicked.emit(node.block_id)
        self._along = self._goes_along()

    @_mouse
    def mouseMoveEvent(self, event):
        if self.hand:  # (Qt sends this as the canvas scrolls or zooms under the mouse too)
            return  # no item hears of the mouse: a Loop's title or corner would show its own pointer
        if self._drag_from is not None:
            a, b = self._drag_from.anchor(), event.scenePos()
            self._drag_line.setPath(_curve(a, b) if self._drag_from.is_output else _curve(b, a))
            event.accept()
            return
        if self._pulled is not None:
            item, which, pressed, first = self._pulled
            item.pull(which, first, event.scenePos() - pressed)
            event.accept()
            return
        super().mouseMoveEvent(event)
        for item, lead, away in self._along:
            item.setPos(lead.pos() + away)

    @_mouse
    def mouseReleaseEvent(self, event):
        if self._pulled is not None:
            (item, _, _, first), self._pulled = self._pulled, None
            if (item.pos(), item.size) != first:
                self.doc.set_note_values(item.note_id, item.where())
            event.accept()
            return
        if self._drag_from is not None:
            start, target = self._drag_from, self._port_at(event.scenePos())
            self.removeItem(self._drag_line)
            self._drag_from = self._drag_line = None
            if target is not None and target.is_output != start.is_output and target.node is not start.node:
                out, inp = (start, target) if start.is_output else (target, start)
                port = inp.node.input_ports.get(inp.name)
                many = getattr(port, "many", False) or getattr(port, "any_of", False)
                self.doc.connect(out.node.block_id, out.name, inp.node.block_id, inp.name, many)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        self._keep_moved({item for item, _, _ in self._along})
        self._along = []

    def _keep_moved(self, along: set[QGraphicsItem]):
        """A drag has ended (`along`: what a Box or a Loop took along): what moved goes into the flow, in one step."""
        moved = {}
        for block_id, node in self.nodes.items():
            ui = self.doc.blocks.get(block_id, {}).get("ui") or {}
            if (round(node.pos().x()), round(node.pos().y())) != (ui.get("x", 0), ui.get("y", 0)):
                moved[block_id] = (node.pos().x(), node.pos().y())
        # A block dragged (not moved with its Loop) is inside the innermost Loop its middle is in, or in none.
        inside = {}
        for block_id in moved:
            node = self.nodes[block_id]
            if node.isSelected() or node in along:
                loop = self.loop_at(node.drawn_rect().center(), {block_id, *self.doc.within(block_id)})
                if loop != self.doc.blocks[block_id].get("inside"):
                    inside[block_id] = loop
        moved_notes = {}
        for note_id, note in self.doc.notes.items():
            item, (was, _) = self.note_items.get(note_id), read_note(note)
            if item is not None and (round(item.x()), round(item.y())) != (round(was["x"]), round(was["y"])):
                moved_notes[note_id] = (item.x(), item.y())
        if moved or moved_notes:
            self.doc.move_blocks(moved, inside, moved_notes)

    @_mouse
    def mouseDoubleClickEvent(self, event):
        port = self._port_at(event.scenePos()) if event.button() == Qt.LeftButton else None
        if port is not None and not port.is_output:  # an input hole: the box for its typed value
            block_id, hole = port.node.block_id, port.name
            # (once this event is over: Qt is still using the canvas's items, which drawing it again deletes)
            QTimer.singleShot(0, self, lambda: self.views() and self.views()[0].open_value_box(block_id, hole))
            event.accept()
            return
        if self._pull_handle(event):  # (pressed again soon after a click there)
            return
        super().mouseDoubleClickEvent(event)
        self._along = self._goes_along()  # (it can be dragged from here too)

    def contextMenuEvent(self, event):
        for item in self.items(event.scenePos()):
            node = item if isinstance(item, NodeItem) else item.parentItem()
            if isinstance(node, NodeItem):
                hole = item.name if isinstance(item, PortItem) and not item.is_output else ""
                self.block_menu.emit(node.block_id, event.screenPos(), hole)
                event.accept()
                return
        if not self.items(event.scenePos()):
            box = self.loop_at(event.scenePos())
            if box is not None and self.doc.blocks[box]["type"] == LOOP:  # (a Session has no menu of its own)
                self.block_menu.emit(box, event.screenPos(), "")
            else:
                self.canvas_menu.emit(event.scenePos(), event.screenPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def drawBackground(self, painter: QPainter, rect: QRectF):
        pal = QApplication.palette()
        painter.fillRect(rect, canvas_color())
        painter.setPen(QPen(pal.mid().color(), 1.4))
        step = 20
        left, top = int(rect.left()) - int(rect.left()) % step, int(rect.top()) - int(rect.top()) % step
        across, down = range(left, int(rect.right()), step), range(top, int(rect.bottom()), step)
        if len(across) * len(down) < 40000:
            painter.drawPoints([QPointF(x, y) for x in across for y in down])

    def drawForeground(self, painter: QPainter, rect: QRectF):
        """The handles of the selected arrows and Boxes, over everything: an arrow's is not hidden by the block it
        points at."""
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(SELECTED[is_dark()]))
        for item in self.shape_items():
            if item.isSelected():
                painter.drawRects([square.translated(item.pos()) for square in item.handles().values()])


class ZoomField(QLineEdit):
    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if not self.isModified():  # it shows the zoom (setText), nothing typed yet: what is typed replaces it,
            self.selectAll()       # also on a click after an earlier Enter (the field still has the focus)


class ZoomBar(QFrame):
    """Floats over the top-right corner of a canvas: the hand button (while it is on, the left button drags the canvas),
    a magnifier, the zoom (type one there), + and − by the step between them, and Fit, which shows the whole flow. In
    one row or, over a canvas too narrow for it, in two: +, the step and − under the others."""

    def __init__(self, view: "FlowView"):
        super().__init__(view)
        self.setFrameShape(QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        self.hand = QToolButton(checkable=True, autoRaise=True, iconSize=QSize(16, 16),
                                toolTip="Drag the canvas with the left button")
        self.hand.toggled.connect(view._show_hand)
        line = QFrame(frameShape=QFrame.VLine, frameShadow=QFrame.Plain)
        line.setForegroundRole(QPalette.Mid)
        self.magnifier = QLabel()
        self._draw_icons()
        self.percent = ZoomField(alignment=Qt.AlignCenter, toolTip="The zoom: click it, type one (20-300%), Enter")
        self.percent.setFixedWidth(self.percent.fontMetrics().horizontalAdvance("300%") + 16)  # + and − stay put
        self.percent.returnPressed.connect(lambda: self._typed(view))
        self.percent.editingFinished.connect(view._show_zoom)  # Enter, or left without it: the zoom it is at
        self.plus = QToolButton(text="+", autoRaise=True)
        self.minus = QToolButton(text="\N{MINUS SIGN}", autoRaise=True)
        for button in (self.plus, self.minus):  # easy to see
            font = button.font()
            font.setBold(True)
            font.setPointSizeF(font.pointSizeF() * 1.5)
            button.setFont(font)
        self.step = QSpinBox(minimum=1, maximum=100, value=5, suffix="%", toolTip="How much + and − zoom")
        # Its arrows one above the other on its right, as in a number field, whatever the application's style
        # (Windows 11's puts them side by side).
        fusion = QStyleFactory.create("Fusion")
        fusion.setParent(self)  # (it lasts as long as the bar)
        self.step.setStyle(fusion)
        self.fit = QToolButton(text="Fit", autoRaise=True, toolTip="Show the whole flow")
        self.fit.clicked.connect(view.center_on_flow)
        layout = QBoxLayout(QBoxLayout.LeftToRight, self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        self._first, self._second = QHBoxLayout(), QHBoxLayout()
        for part, widgets in ((self._first, (self.hand, line, self.magnifier, self.percent)),
                              (self._second, (self.plus, self.step, self.minus, self.fit))):
            part.setSpacing(2)
            for widget in widgets:
                part.addWidget(widget)
            layout.addLayout(part)
        self._first.insertSpacing(2, 3)
        self.place(QRect())
        self.smallest = self.size()  # (in two rows)
        self.plus.clicked.connect(lambda: view.zoom_to(view.zoom_percent() + self.step.value()))
        self.minus.clicked.connect(lambda: view.zoom_to(view.zoom_percent() - self.step.value()))

    def place(self, canvas: QRect):
        """In the top-right corner of the canvas, in two rows where one is too wide for it."""
        for direction, fit_in in ((QBoxLayout.LeftToRight, self._second), (QBoxLayout.TopToBottom, self._first)):
            self.layout().setDirection(direction)
            fit_in.addWidget(self.fit)  # (out of the other one)
            self.adjustSize()
            left = canvas.right() - 8 - self.width()
            if left >= canvas.left():
                break
        self.move(max(left, canvas.left()), canvas.top() + min(8, canvas.height() - self.height()))

    def lie_under(self, box: QRect):
        """The value box, at `box` of the view, lies over the bar: by a mask, as the box is the canvas's child, which
        Qt draws under the bar. (A point outside the bar stays in the mask: Qt takes an empty one for none.)"""
        self.setMask(QRegion(self.rect()).subtracted(QRegion(box.translated(-self.pos()))).united(QRect(-1, -1, 1, 1)))

    def _draw_icons(self):
        """In the palette's text colour: drawn again when the colours change (e.g. the theme)."""
        color = self.palette().windowText().color()
        magnifier = QPixmap(14, 14)
        magnifier.fill(Qt.transparent)
        p = QPainter(magnifier)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(color, 1.6))
        p.drawEllipse(QRectF(1.5, 1.5, 8, 8))
        p.drawLine(QPointF(8.5, 8.5), QPointF(12.5, 12.5))
        p.end()
        self.magnifier.setPixmap(magnifier)
        hand = QPixmap(32, 32)
        hand.fill(Qt.transparent)
        p = QPainter(hand)
        _drawing("hand-stop").render(p)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)  # (the drawing is white)
        p.fillRect(hand.rect(), color)
        p.end()
        hand.setDevicePixelRatio(2)
        self.hand.setIcon(QIcon(hand))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:
            self._draw_icons()

    def _typed(self, view: "FlowView"):
        """A zoom typed into the percentage (150 or 150%): zoom there (text that is not a number changes nothing)."""
        try:
            percent = float(self.percent.text().strip().removesuffix("%"))
        except ValueError:
            return
        if math.isfinite(percent):
            view.zoom_to(percent)


class TypedValueBox(QFrame):
    """The box a double-click on an input hole (or Set value… in its menu) opens over the canvas, beside the hole: the
    value's type (as flow parameters have them) and the value. Enter keeps it (one that does not fit its type: the box
    says why and stays); Esc, wherever the focus is in the window, and a click on the canvas close it, changing nothing.
    It holds the block's and the hole's names, never the canvas's items (drawn again on every change)."""

    def __init__(self, view: "FlowView", block_id: str, hole: str):
        super().__init__(view.viewport())
        self.setObjectName("typedValueBox")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFrameShape(QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        self.view, self.block_id, self.hole = view, block_id, hole
        doc = view.scene().doc
        self.typing_of = doc.kept_by(block_id), doc.input_number(block_id, hole)
        self._typing = False  # it had the focus when it was hidden
        stored = (view.scene().doc.blocks[block_id].get("inputs") or {}).get(hole)
        stored = stored if isinstance(stored, dict) else {}  # (none, or one written wrong by hand)
        self.field = QLineEdit(typed_text(stored.get("value")), objectName="typedValueField", minimumWidth=170)
        self.field.returnPressed.connect(self.keep)
        self.types = QListWidget(objectName="typedValueType")
        self.types.addItems(P.TYPES)
        self.types.setCurrentRow(P.TYPES.index(stored["type"]) if stored.get("type") in P.TYPES else 0)
        self.types.setFocusPolicy(Qt.NoFocus)  # (choosing a type leaves the typing in the value)
        self.setFocusPolicy(Qt.ClickFocus)  # (else a click on what takes no focus gives it to the canvas behind)
        self.setFocusProxy(self.field)
        for policy in (self.types.setHorizontalScrollBarPolicy, self.types.setVerticalScrollBarPolicy):
            policy(Qt.ScrollBarAlwaysOff)
        frame = 2 * self.types.frameWidth()
        self.types.setFixedSize(self.types.sizeHintForColumn(0) + frame + 16,
                                self.types.sizeHintForRow(0) * len(P.TYPES) + frame)  # every type shown
        hint = QLabel("Enter keeps it, Esc cancels")
        hint.setStyleSheet("color: palette(placeholder-text);")
        self.error = WrongLabel(objectName="typedValueError", wordWrap=True, textFormat=Qt.PlainText)
        self.error.setFixedWidth(self.field.minimumWidth())
        self.error.hide()
        column = QVBoxLayout()
        for widget in (QLabel(f"<b>{html.escape(block_id)}.{html.escape(hole)}</b>"), self.field, hint, self.error):
            column.addWidget(widget)
        column.addStretch()
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.addLayout(column)
        row.addWidget(self.types, 0, Qt.AlignTop)
        self.adjustSize()

    def place(self):
        """Beside its hole, wholly in the visible canvas: left of it (as the lines come in), else right of it, level
        with it; else below or above it. Hidden while the hole is out of view; closed when the hole is gone."""
        node = self.view.scene().nodes.get(self.block_id)
        port = node.ports.get((self.hole, False)) if node is not None else None
        if port is None:
            self.view.close_value_box()
            return
        at, canvas = self.view.mapFromScene(port.scenePos()), self.view.viewport().rect()
        gap = math.ceil(PORT_R * self.view.transform().m11()) + 6  # (clear of the hole as it is drawn)
        if not canvas.intersects(QRect(at.x() - gap, at.y() - gap, 2 * gap, 2 * gap)):
            if self.isVisible():
                self._typing = self.isAncestorOf(QApplication.focusWidget())
                if self._typing:
                    self.view.setFocus()  # (else Qt gives the focus to the next field, e.g. the zoom)
                self.hide()
                self.view.zoom_bar.clearMask()
            return
        w, h = self.width(), self.height()
        level = min(max(at.y() - h // 2, 0), canvas.height() - h)
        across = min(max(at.x() - w // 2, 0), canvas.width() - w)
        for x, y in ((at.x() - gap - w, level), (at.x() + gap, level), (across, at.y() + gap),
                     (across, at.y() - gap - h)):
            if canvas.contains(QRect(x, y, w, h)):
                break
        else:
            x, y = max(at.x() - gap - w, 0), level
        self.move(x, y)
        self.show()
        self.view.zoom_bar.lie_under(self.geometry().translated(self.view.viewport().pos()))
        if self._typing and self.view.hasFocus():  # (back in view: you go on typing)
            self.field.setFocus()
        self._typing = False

    def keep(self):
        """Enter: the value typed, of the type chosen, kept (unless the hole no longer offers one: the flow changed)."""
        scene = self.view.scene()
        if why_no_value(scene.doc, scene.registry, self.block_id, self.hole) is None:
            try:
                set_typed_value(scene.doc, self.block_id, self.hole, self.types.currentItem().text(), self.field.text())
            except ValueError as e:
                self.error.setText(str(e))
                self.error.show()
                self.adjustSize()
                self.place()
                return
        self.view.close_value_box()

    def eventFilter(self, watched, event):
        """The window's, while the box is open: Esc that nothing in the window used (e.g. the find bar) closes it."""
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.view.close_value_box()
            return True
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        event.accept()  # (not a click on the canvas under it)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.view.close_value_box()
        elif event.key() not in (Qt.Key_Return, Qt.Key_Enter):  # (Enter: the value field's, not the canvas's)
            super().keyPressEvent(event)


class FlowView(QGraphicsView):
    """A flow's canvas on screen: its zoom, its place, moving it, and the box for a typed value open over it."""

    def __init__(self, scene: FlowScene):
        super().__init__(scene)
        self.value_box: TypedValueBox | None = None  # the one open
        self.opens_at: list | None = None  # the zoom and place it was left at (see left_at); None: never opened
        self._opened = False
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setAcceptDrops(True)
        self._click = None  # where a mouse button went down, until the mouse is dragged from there
        self._pan_from = None  # the button that drags the canvas, where it went down and where the canvas was then
        mark(self, "canvas")
        self.zoom_bar = ZoomBar(self)  # a child of the view, not the scene: not saved, not scrolled with the flow
        self._show_zoom()
        self.center_on_flow()

    def minimumSizeHint(self) -> QSize:
        """Room for the zoom's bar between the scroll bars, however small the window and large what is beside it. Of
        the height twice that, less 30: the line over the canvas that names a loaded run wraps to more height than a
        small window has, and Qt then gives it (30 high at the least) and the canvas half each."""
        edges, bar = 2 * self.frameWidth(), self.zoom_bar.smallest
        width = bar.width() + self.verticalScrollBar().sizeHint().width() + edges
        height = bar.height() + self.horizontalScrollBar().sizeHint().height() + edges
        return super().minimumSizeHint().expandedTo(QSize(width, 2 * height - 30))

    def resizeEvent(self, event):  # also when only the visible canvas (the viewport) changes size
        super().resizeEvent(event)
        self.zoom_bar.place(self.viewport().geometry())
        self._place_value_box()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self._place_value_box()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._opened:
            self.open_here()  # (at once: no other place flashes up)
            QTimer.singleShot(0, self, self._open)

    def _open(self):
        """The first time it shows, once its window has given it its size (another flow may show by then)."""
        if self.isVisible() and not self._opened:
            self.open_here()
            self._opened = True

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous():  # (another flow is shown; not a window made small)
            self.close_value_box()

    def open_here(self):
        """At the zoom and place it was left at; the whole flow where nothing of it would be seen there."""
        self.center_on_flow()
        if self.opens_at is not None:
            percent, x, y = self.opens_at
            self._set_zoom(percent)
            self.centerOn(QPointF(x, y))
            shown = self._shown()
            if not (self.scene().items(shown) or any(isinstance(node, LoopItem) and node.drawn_rect().intersects(shown)
                                                     for node in self.scene().nodes.values())):
                self.center_on_flow()

    def left_at(self) -> list | None:
        """Its zoom in percent and the point of the flow in the middle of it: opened at them, it shows as now."""
        if not self._opened:
            return self.opens_at
        middle = self._shown().center()
        return [self.zoom_percent(), middle.x(), middle.y()]

    def _shown(self) -> QRectF:
        """The part of the flow in view."""
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def open_value_box(self, block_id: str, hole: str):
        """The box for the typed value of the input `hole` of the block, beside it, if the hole offers one (see
        why_no_value); one box at a time."""
        scene = self.scene()
        if block_id not in scene.nodes or why_no_value(scene.doc, scene.registry, block_id, hole) is not None:
            return
        self.close_value_box()
        self.value_box = box = TypedValueBox(self, block_id, hole)
        scene.changed.connect(box.place)  # (its block moves, is drawn again or goes)
        self.window().installEventFilter(box)
        box.place()
        box.field.setFocus()

    def close_value_box(self):
        """Close the box for a typed value, if one is open: what is typed in it and not kept is dropped."""
        box, self.value_box = self.value_box, None
        if box is not None:
            self.scene().changed.disconnect(box.place)
            self.window().removeEventFilter(box)
            box.close()
            self.zoom_bar.clearMask()

    def _place_value_box(self):
        if self.value_box is not None:
            self.value_box.place()

    def zoom_percent(self) -> float:
        return 100 * self.transform().m11()

    def zoom_to(self, percent: float):
        """Zoom to that percentage (kept to 20-300%, like the mouse wheel; a large flow shown whole can be below that)
        around the middle of the visible canvas."""
        self._set_zoom(min(max(percent, min(20, self.zoom_percent())), 300))

    def _set_zoom(self, percent: float):
        # Qt keeps the middle as an exact scene point, so clicks in a row do not drift by the whole-pixel scrolling.
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.setTransform(QTransform.fromScale(percent / 100, percent / 100))
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)  # the mouse wheel zooms around the mouse
        self._show_zoom()

    def _show_zoom(self):
        self.zoom_bar.percent.setText(f"{round(self.zoom_percent())}%")
        self._place_value_box()

    def center_on_flow(self):
        """Show the whole flow, every item there is: centred, at 100% or, where it does not fit, smaller."""
        rect = self.scene().itemsBoundingRect()
        if rect.isEmpty():
            self._set_zoom(100)
            self.centerOn(QPointF(400, 200))
            return
        rect = rect.adjusted(-30, -30, 30, 30)
        self.setSceneRect(self.sceneRect().united(rect))  # (a block can be further out than the canvas scrolls)
        view = self.viewport().rect()
        self._set_zoom(100 * min(1.0, view.width() / rect.width(), view.height() / rect.height()))
        self.centerOn(rect.center())

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        zoom = self.transform().m11() * factor
        if (zoom <= 3) if factor > 1 else (zoom >= 0.2):
            self.scale(factor, factor)
            self._show_zoom()

    def _start_pan(self, event) -> bool:
        """The canvas is dragged from here: with the middle button, or the left one while the hand button is on."""
        buttons = (Qt.MiddleButton, Qt.LeftButton) if self.zoom_bar.hand.isChecked() else (Qt.MiddleButton,)
        if event.button() not in buttons:
            return False
        self._pan_from = (event.button(), event.position(), self.horizontalScrollBar().value(),
                          self.verticalScrollBar().value())
        self._show_hand()
        return True

    def _show_hand(self):
        """The mouse pointer over the canvas: a closed hand while it is dragged, an open one while the hand button is
        on."""
        self.scene().hand = self._pan_from is not None or self.zoom_bar.hand.isChecked()
        self.setDragMode(QGraphicsView.ScrollHandDrag)  # (as it begins Qt forgets the pointer it would give back after
        self.setDragMode(QGraphicsView.RubberBandDrag)  # an item's own; as it ends the canvas has the usual one)
        if self.scene().hand:
            self.viewport().setCursor(Qt.OpenHandCursor if self._pan_from is None else Qt.ClosedHandCursor)

    def mousePressEvent(self, event):
        self._click = event.position() if event.button() != Qt.RightButton else None
        if event.button() == Qt.RightButton:
            self.close_value_box()  # (at once: the menu can open another box before the button is released)
        if not self._start_pan(event):
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self._click = None  # (its first click closed the box that was open; on a hole it opens one)
        if not self._start_pan(event):
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        if (self._click is not None
                and (event.position() - self._click).manhattanLength() >= QApplication.startDragDistance()):
            self._click = None
        if self._pan_from is not None:
            _, start, across, down = self._pan_from
            moved = (event.position() - start).toPoint()
            self.horizontalScrollBar().setValue(across - moved.x())
            self.verticalScrollBar().setValue(down - moved.y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._click is not None:
            self._click = None
            self.close_value_box()
        if self._pan_from is not None and event.button() == self._pan_from[0]:
            self._pan_from = None
            self._show_hand()
            return
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(BLOCK_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(BLOCK_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        type_id = bytes(event.mimeData().data(BLOCK_MIME)).decode()
        self.add_item(type_id, self.mapToScene(event.position().toPoint()), dropped=True)
        event.acceptProposedAction()

    def add_item(self, type_id: str, at: QPointF, dropped: bool = False):
        """What was dropped from the blocks tree (or double-clicked there): a block, or a text, an arrow or a Box on the
        canvas. A block dropped in a Loop's box is inside it."""
        if type_id in (TEXT_ITEM, ARROW_ITEM, BOX_ITEM):
            self.scene().add_note_at(at, {ARROW_ITEM: "arrow", BOX_ITEM: "box"}.get(type_id))
        else:
            cls = self.scene().registry.get(type_id)
            width = LOOP_W if type_id in (LOOP, SESSION) else NODE_W
            self.scene().doc.add_block(type_id, at.x() - width / 2, at.y() - HEADER_H / 2,
                                       cls.new_config if cls else None,
                                       inside=self.scene().loop_at(at) if dropped else None)

    def paste_corner(self, blocks: dict, notes: dict, at: QPointF | None = None) -> tuple[QPointF, bool]:
        """Where pasted blocks, texts and shapes (as copied) put their top-left corner: at `at` (the spot
        right-clicked), else at the mouse pointer when it is over the canvas, else where the group is in the middle of
        the visible canvas; then 40 px right and down while a copy would be exactly where a block, text or shape already
        is (pasted again at the same place), a pasted text under a block or a pasted block wholly over a text (texts are
        drawn behind blocks): none is hidden. Returns the corner, and whether it was moved for a text (it may then be
        anywhere)."""
        scene, canvas = self.scene(), self.viewport()
        nodes = [NodeItem(i, spec, scene.registry) for i, spec in blocks.items()]
        drawn = [note_item(i, note) for i, note in notes.items()]
        texts = [item for item in drawn if isinstance(item, NoteItem)]
        corner = QPointF(min(item.x() for item in nodes + drawn), min(item.y() for item in nodes + drawn))
        pointer = QCursor.pos()
        if at is None and QApplication.widgetAt(pointer) is canvas:  # (not on a menu, e.g. Edit > Paste, or a panel)
            at = self.mapToScene(canvas.mapFromGlobal(pointer))
        elif at is None:
            group = QRectF()
            for item in nodes + drawn:
                group = group.united(item.sceneBoundingRect())
            at = self.mapToScene(canvas.rect().center()) - (group.center() - corner)
        at = QPointF(round(at.x()), round(at.y()))  # (positions are stored as whole numbers)
        there_nodes, there_drawn = list(scene.nodes.values()), list(scene.note_items.values())
        there_texts = [item for item in there_drawn if isinstance(item, NoteItem)]
        taken = {(item.x(), item.y()) for item in there_nodes + there_drawn}

        def repeated(shift: QPointF) -> bool:
            return any((item.x() + shift.x(), item.y() + shift.y()) in taken for item in nodes + drawn)

        def covered(shift: QPointF) -> bool:
            return (any(b.sceneBoundingRect().intersects(t.sceneBoundingRect().translated(shift))
                        for t in texts for b in there_nodes) or
                    any(b.sceneBoundingRect().translated(shift).contains(t.sceneBoundingRect())
                        for b in nodes for t in there_texts))

        for_text = False
        while repeated(at - corner) or covered(at - corner):
            for_text = for_text or covered(at - corner)
            at += QPointF(40, 40)
        return at, for_text

    def add_at_center(self, type_id: str):
        center = self.mapToScene(self.viewport().rect().center())
        n = len(self.scene().doc.blocks) + len(self.scene().doc.notes)
        self.add_item(type_id, QPointF(center.x() + (n % 5) * 24, center.y() - 40 + HEADER_H / 2 + (n % 5) * 24))
