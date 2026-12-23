"""The flows that run now and those that are scheduled on this computer: the button at the bottom left of the editor and
the list it opens (docs/promises/running-flows.yaml)."""

from __future__ import annotations

import datetime as dt
import html
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QLabel, QLayout, QScrollArea, QStyleOptionToolButton,
                               QToolButton, QVBoxLayout, QWidget)

from ..flow import FlowError, flow_from_data, read_flow_file, real_path
from ..history import run_label
from ..schedule import Trigger
from ..scheduler import counts_from
from .canvas import STATUS_COLORS, is_dark, paint_icon

NONE = "No flows running or scheduled"
BETWEEN = "  ·  "  # the parts of what a row says
ICONS = {  # how a run was started (History.start_run's started_from): its icon, and what the icon says on hover
    "editor": ("started-editor", "Started from the editor"),
    "terminal": ("started-terminal", "Started from a terminal (taskloom run)"),
    "schedule": ("started-schedule", "Started by its schedule"),
}


# --- what the flows' files say ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class FlowFile:
    path: Path  # as its runs are recorded
    stamp: object  # its times and size (others: it changed); None: it is gone, or cannot be read now
    triggers: tuple[Trigger, ...] = ()
    wrong: str = ""  # its mistakes: the scheduler service cannot run it
    unread: str = ""  # why it cannot be read now

    @property
    def away(self) -> str:
        """What the row of its flow says of a file that is not there to read; nothing if it is."""
        if self.unread:
            return "its file cannot be read now: check its drive and permissions"
        return "its file is gone" if self.stamp is None else ""


def _read(path: Path, known: FlowFile | None) -> FlowFile:
    """What the flow's file says now; `known`, what it said before, is that if it has not changed."""
    real = path
    stamp = None  # (a path no file can have, as one with a NUL in it, fails before its times are known)
    try:
        real = real_path(path)  # (Windows may refuse this too, with no network)
        now = real.stat()
        stamp = (now.st_mtime_ns, now.st_ctime_ns, now.st_size)  # (st_ctime: also when who may read it changes)
        if known is not None and (known.path, known.stamp) == (real, stamp):
            return known
        return FlowFile(real, stamp, tuple(flow_from_data(read_flow_file(path), path).triggers))
    except FlowError as e:
        return FlowFile(real, stamp, wrong="\n".join(e.errors))
    except ValueError as e:
        return FlowFile(real, stamp, wrong=f"cannot read {path}: {e}")
    except OSError as e:
        if not isinstance(e, (FileNotFoundError, NotADirectoryError)):
            return FlowFile(real, None, unread=e.strerror or str(e))
        # Its folder is not there either: as when the drive it is on is not connected.
        return FlowFile(real, None, unread="" if os.path.isdir(real.parent) else f"there is no folder {real.parent}")


class FlowFiles:
    """What the files of the flows say, each read in a thread of its own: a drive on the network may take long to
    answer, or never, and the window and the other files go on meanwhile. then() is called, in the window's thread, when
    one says something else. A file never read before that has not answered within LATE seconds cannot be read now (its
    drive does not answer) until it does; one read before keeps what it said meanwhile."""
    LATE = 0.5  # (its flow shows within 3 s of being scheduled: the editor looks at the runs every 2 s)

    def __init__(self, window: QWidget, then):
        self.known: dict[Path, FlowFile] = {}  # (by the path asked for; none yet: not read yet)
        self._changed, self._then = False, then
        self._reading: dict[Path, float] = {}  # the files being read, one read of each at a time: when it began
        self._lock = threading.Condition()  # (on what the threads and the window share; told as each read ends)
        self._timer = QTimer(window, interval=50)
        self._timer.timeout.connect(self._look)

    def read(self, paths: list[Path], wait: float = 0):
        """Reads those that changed, each not being read already; waits for them `wait` seconds at most."""
        with self._lock:
            for path in paths:
                if path not in self._reading:
                    self._reading[path] = time.monotonic()
                    threading.Thread(target=self._read, args=(path,), daemon=True).start()
                    self._timer.start()
            self._lock.wait_for(lambda: self._reading.keys().isdisjoint(paths), wait)

    def _read(self, path: Path):  # (in a thread of its own)
        file = _read(path, self.known.get(path))
        with self._lock:
            del self._reading[path]
            if file != self.known.get(path):
                self.known[path] = file
                self._changed = True
            self._lock.notify_all()

    def _look(self):
        with self._lock:
            now = time.monotonic()
            for path, began in self._reading.items():
                if path not in self.known and now - began > self.LATE:
                    self.known[path] = FlowFile(path, None, unread="its drive does not answer")
                    self._changed = True
            if all(now - began > self.LATE for began in self._reading.values()):
                self._timer.stop()  # (a file that answers late shows at the editor's next look at the runs)
            changed, self._changed = self._changed, False
        if changed:
            self._then()


# --- the rows ---------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Row:
    path: Path  # the flow it opens
    says: str
    started_from: str | None  # its icon (ICONS); None: a run from before runs recorded that
    runs: bool = False
    tip: str = ""


def _clock(moment: dt.datetime, now: dt.datetime) -> str:
    """09:14:02, and with its date if it is not today."""
    return f"{moment:%H:%M:%S}" if moment.date() == now.date() else f"{moment:%Y-%m-%d %H:%M:%S}"


def _upcoming(path: Path, file: FlowFile, handled: dict[str, str], service: str, now: dt.datetime
              ) -> tuple[dt.datetime | None, str, str]:
    """(When the soonest of a scheduled flow's schedules comes next, what its row says of it, that on hover). It says
    nothing if none ever comes again."""
    if file.unread:
        return None, file.away, (
            f"Taskloom cannot read the file {path} now ({file.unread}), so the scheduler service cannot run the flow. "
            "If its drive or network is not connected, connect it. If you may not read the file, change its "
            "permissions. If it was moved or deleted, put it back, or take its line out of scheduled.yaml in the "
            "Taskloom folder.")
    if file.wrong:
        return None, "mistake in its file: the scheduler service cannot run it", file.wrong
    if file.stamp is None:
        return None, file.away, (f"There is no file {path} any more, so the scheduler service cannot run it. "
                                 "Put it back, or take its line out of scheduled.yaml in the Taskloom folder.")
    comes = min((t for t in (trigger.next_after(now, start) for trigger, start in
                             zip(file.triggers, counts_from(path, file.triggers, handled))) if t), default=None)
    if comes is None and not any(trigger.every for trigger in file.triggers):
        return None, "", ""
    if service != "on":
        return None, f"scheduler service {service}", ""
    if comes is None:  # every N: the service has not seen it as it is now (it does within a second)
        return None, "starts when the scheduler service picks it up", ""
    return comes, f"next run {comes:%Y-%m-%d %H:%M:%S}", ""


def _waits(runs: list[dict], service: str, now: dt.datetime) -> str:
    """What the row of a flow says of its runs that the scheduler service saved until they begin (scheduler._Waiting);
    nothing if it has none."""
    turn = [run for run in runs if run["waits"] in ("slot", "flow")]
    if turn:
        says, since = (("waiting for its turn", " since ") if len(turn) == 1 else
                       (f"{len(turn)} runs wait for their turn", ", the first since "))
        if service == "on":
            says += since + _clock(dt.datetime.fromisoformat(turn[0]["due"]).astimezone().replace(tzinfo=None), now)
    elif any(run["waits"] in ("missed", "answer") for run in runs):
        says = "waiting for your answer about its missed runs"
    else:  # ("now": it begins as soon as its program has loaded, unless the service is off)
        return "starting now" if runs and service == "on" else ""
    return says + ("" if service == "on" else f"{BETWEEN}scheduler service {service}")


def flow_rows(running: list[dict], waiting: list[dict], handled: dict[str, str], scheduled: list[Path],
              files: dict[Path, FlowFile], service: str) -> list[Row]:
    """The rows of the list: the runs going (`running`), the newest first; then the flows that wait for their time, the
    soonest first, and those whose saved runs (`waiting`) wait for their turn. `scheduled`: the flows of scheduled.yaml;
    `service`: the scheduler service is "on", "starting" or "off". (running, waiting, handled: see
    History.running_and_waiting.)"""
    now = dt.datetime.now()
    scheduled = [path for path in dict.fromkeys(scheduled) if path in files]  # (the others are being read)
    listed = {files[path].path: path for path in scheduled}
    going, rows = set(), []
    for run in reversed(running):
        path = Path(run["flow_path"])
        going.add(path)
        says = f"running since {_clock(dt.datetime.fromisoformat(run['started']), now)} ({run_label(run['id'], None)})"
        after = tip = ""
        if path in listed:
            _, after, tip = _upcoming(listed[path], files[listed[path]], handled, service, now)
        elif path in files:
            after = files[path].away
        rows.append(Row(path, says + (after and BETWEEN + after), run["started_from"], True, tip))
    waits = []
    for path in scheduled:
        comes, says, tip = _upcoming(path, files[path], handled, service, now)
        turn = "" if tip else _waits([run for run in waiting if run["flow"] == str(path)], service, now)
        if turn:
            waits.append((now, 2, Row(path, turn, "schedule")))
        elif says and files[path].path not in going:
            waits.append((comes or now, 0 if comes else 1, Row(path, says, "schedule", tip=tip)))
    waits.sort(key=lambda each: (each[1], each[0], each[2].path.stem.lower()))
    return rows + [row for *_, row in waits]


# --- the list ---------------------------------------------------------------------------------------------------------

def _grey() -> QColor:
    return QColor("#9aa0a8" if is_dark() else "#6b7480")


def _tip(text: str) -> str:
    return text and f"<p style='white-space:pre-wrap'>{html.escape(text)}</p>"


def _label(text: str, colour: QColor | None, margins: tuple, tip: str = "") -> QLabel:
    label = QLabel(text, textFormat=Qt.PlainText, toolTip=_tip(tip))
    label.setContentsMargins(*margins)
    if colour is not None:
        palette = label.palette()
        palette.setColor(QPalette.Text, colour)  # (the colour of what is written on the Base of the list)
        label.setPalette(palette)
    return label


def _icon(row: Row, ratio: float) -> QLabel:
    label = _label("", None, (12, 5, 8, 5))
    label.setMinimumHeight(28)  # (also with no icon)
    if row.started_from in ICONS:
        name, tip = ICONS[row.started_from]
        pixmap = QPixmap(round(18 * ratio), round(18 * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        paint_icon(painter, QRectF(0, 0, 18, 18), (name,), QColor(
            STATUS_COLORS["running"] if row.runs else "#7b838c" if is_dark() else "#8a939d"))
        painter.end()
        label.setPixmap(pixmap)
        label.setToolTip(tip if row.runs else "Its schedule starts it")
    return label


class _Rows(QWidget):
    """The rows under their headings, no wider than `room`: a long name is cut (it is whole on hover)."""
    chosen = Signal(object)  # the path of the flow of a row you click

    def __init__(self, rows: list[Row], room: int, ratio: float):
        super().__init__()
        self.setAttribute(Qt.WA_Hover)
        self.rows, self.at = rows, None  # at: the row the mouse or the arrow keys are on
        self.grid = grid = QGridLayout(self, horizontalSpacing=0, verticalSpacing=0)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(2, 1)
        self.lines = []  # the grid's line of each row
        metrics, line = self.fontMetrics(), 0
        name_room = max(room - max(metrics.horizontalAdvance(row.says) for row in rows) - 80,
                        12 * metrics.averageCharWidth())  # (80: the icon, and the space around the three)
        for heading, runs in (("Running now", True), ("Waiting", False)):
            of_it = [row for row in rows if row.runs == runs]
            if not of_it:
                continue
            if line:
                between = QFrame(frameShape=QFrame.HLine, frameShadow=QFrame.Plain)
                between.setForegroundRole(QPalette.Mid)
                grid.addWidget(between, line, 0, 1, 3)
            title = _label(heading, _grey(), (10, 4, 12, 4))
            font = title.font()
            font.setPointSizeF(font.pointSizeF() * 0.9)
            title.setFont(font)
            grid.addWidget(title, line + 1, 0, 1, 3)
            line += 2
            for row in of_it:
                name = _label(metrics.elidedText(row.path.stem, Qt.ElideRight, name_room),
                              None if runs else _grey(), (0, 5, 18, 5), str(row.path))
                for column, label in enumerate((_icon(row, ratio), name,
                                                _label(row.says, _grey(), (0, 5, 14, 5), row.tip))):
                    grid.addWidget(label, line, column)
                self.lines.append(line)
                line += 1

    def place(self, n: int) -> QRect:
        """Where row `n` is."""
        cell = self.grid.cellRect(self.lines[n], 0)
        return QRect(0, cell.top(), self.width(), cell.height())

    def move_to(self, n: int | None):
        if n != self.at:
            self.at = n
            self.update()

    def _under(self, point: QPoint) -> int | None:
        return next((n for n in range(len(self.rows)) if self.place(n).contains(point)), None)

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverMove):
            self.move_to(self._under(event.position().toPoint()))
        elif event.type() == QEvent.HoverLeave:
            self.move_to(None)
        return super().event(event)

    def paintEvent(self, event):
        if self.at is not None:
            shade = self.palette().color(QPalette.Highlight)
            shade.setAlpha(50)
            QPainter(self).fillRect(self.place(self.at), shade)

    def mouseReleaseEvent(self, event):
        n = self._under(event.position().toPoint())
        if event.button() == Qt.LeftButton and n is not None:
            self.chosen.emit(self.rows[n].path)


class FlowList(QFrame):
    """The list the button opens, above it. It stays open while its rows change, where you scrolled it to."""
    chosen = Signal(object)

    def __init__(self, button: QToolButton):
        super().__init__(button, Qt.Popup)
        self.setBackgroundRole(QPalette.Base)
        self.setAutoFillBackground(True)
        self.button, self.content = button, None
        self.area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.area.setFocusPolicy(Qt.NoFocus)  # (the keys are the list's: keyPressEvent)
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SetNoConstraint)  # (show_rows says its size: a scroll area's least is 2 rows)
        layout.setContentsMargins(1, 6, 1, 6)
        layout.addWidget(self.area)

    def show_rows(self, rows: list[Row]):
        if self.isVisible() and rows == self.content.rows:
            return
        screen, bar = self.button.screen().availableGeometry(), self.area.verticalScrollBar()
        at, scrolled = (self.content.at, bar.value()) if self.isVisible() else (None, 0)
        beside = bar.sizeHint().width() + 2  # (and the border)
        self.content = _Rows(rows, screen.width() - beside, self.devicePixelRatioF())
        self.content.chosen.connect(self._choose)
        self.content.move_to(None if at is None else min(at, len(rows) - 1))
        self.area.setWidget(self.content)
        # Just above the button, all of it on the screen: what does not fit scrolls.
        corner = self.button.mapToGlobal(QPoint(2, -2))
        bottom = min(corner.y(), screen.bottom() + 1)
        size = self.content.sizeHint()
        room = bottom - screen.top() if bottom - screen.top() >= 200 else screen.height()
        height = min(size.height() + 12, room)
        width = min(size.width() + (beside if height < size.height() + 12 else 2), screen.width())
        top = max(bottom - height, screen.top())
        self.setGeometry(max(screen.left(), min(corner.x(), screen.right() + 1 - width)), top, width, height)
        self.layout().activate()
        bar.setValue(scrolled)

    def _choose(self, path: Path):
        self.close()
        self.chosen.emit(path)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QColor("#6b7078" if is_dark() else "#9a9a9a"))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event):
        # A click on the button only closes it: it does not reach the button too, which would open it again.
        on_button = self.button.rect().contains(self.button.mapFromGlobal(event.globalPosition().toPoint()))
        self.setAttribute(Qt.WA_NoMouseReplay, on_button)
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        """The arrow keys go from row to row and Enter opens the flow, as in a menu (Esc closes it)."""
        rows, at = self.content, self.content.at
        to = {Qt.Key_Down: (-1 if at is None else at) + 1, Qt.Key_Up: (at or 0) - 1}.get(event.key())
        if to is not None:
            rows.move_to(to % len(rows.rows))
            place = rows.place(rows.at)
            self.area.ensureVisible(0, place.center().y(), 0, place.height())
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and at is not None:
            self._choose(rows.rows[at].path)
        else:
            super().keyPressEvent(event)


class FlowsButton(QToolButton):
    """How many flows run and how many are scheduled on this computer; hover or click it for the list."""
    opening = Signal()  # the list opens now: the rows are to be as things are now
    chosen = Signal(object)  # the path of the flow you choose in the list
    ARROW = "    "  # the room, right of the text, of the small arrow of a button that opens something

    def __init__(self):
        super().__init__(text=NONE)
        self.setAutoRaise(True)
        self.setToolTip("The flows that run now on this computer, however they were started (from the editor, a "
                        "terminal or a schedule), and the flows scheduled on this computer. Not those scheduled on a "
                        "server. Click for the list, and choose a flow in it to open it.")
        self.rows: list[Row] = []
        self.list = FlowList(self)
        self.list.chosen.connect(self.chosen)
        self.clicked.connect(self._open)
        self._hover = QTimer(self, singleShot=True, interval=300)
        self._hover.timeout.connect(lambda: self.underMouse() and self._open())

    def show_rows(self, rows: list[Row]):
        self.rows = rows
        running = sum(row.runs for row in rows)
        counts = ((running, "running"), (len(rows) - running, "scheduled"))
        self.setText(" · ".join(f"{count} {what}" for count, what in counts if count) or NONE)
        if self.list.isVisible():
            self.list.show_rows(rows) if rows else self.list.close()

    def _open(self):
        self._hover.stop()
        self.opening.emit()
        if self.rows and not self.list.isVisible():
            self.list.show_rows(self.rows)
            self.list.show()

    def initStyleOption(self, option: QStyleOptionToolButton):
        super().initStyleOption(option)
        option.features |= QStyleOptionToolButton.HasMenu
        option.text += self.ARROW

    def sizeHint(self):
        return super().sizeHint() + QSize(self.fontMetrics().horizontalAdvance(self.ARROW), 0)

    def enterEvent(self, event):
        super().enterEvent(event)
        self._hover.start()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hover.stop()
