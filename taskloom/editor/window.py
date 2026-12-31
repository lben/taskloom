"""The editor's main window."""

from __future__ import annotations

import ctypes
import datetime as dt
import hashlib
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing
from copy import deepcopy
from heapq import merge
from pathlib import Path

import yaml
from PySide6.QtCore import (QEvent, QEventLoop, QMargins, QObject, QPoint, QRect, QRectF, QSettings, QSize, Qt, QTimer,
                            QUrl, Signal)
from PySide6.QtGui import (QAction, QColor, QFontMetricsF, QImageReader, QKeySequence, QPainter, QPalette,
                           QTextDocument)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxyFactory, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QDialog, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QStyle,
                               QStyleOptionToolButton, QStylePainter, QTabBar, QTabWidget, QTextBrowser, QToolButton,
                               QVBoxLayout, QWidget)

from .. import __version__, credentials, failkind, update, upgrade
from .. import params as P
from ..block import AFTER
from ..blocks.logic import reusable_name, write_reusable_block
from ..blocks.servers import api_connection, curl_command, hidden
from ..config import Home
from ..engine import (KEPT_OUTPUTS, Failed, _filled, _where, block_inputs, carries_on_older, input_ports, kept_older,
                      may_repeat, not_kept, outcomes, run_folder, run_part, runs_all_again, unfinished_items)
from ..flow import (API_REQUEST, LOOP, MERGER, RESULT, SESSION, BlockSpec, FlowError, block_config, blocks_about,
                   flow_file_data, flow_from_data, keep_source_names, load_flow, per_line_of, real_path,
                   renamed_credentials, run_clock, schedules_of, validate, version_id)
from ..schedule import Trigger
from ..history import CRASHED, History
from ..launch import frozen, run_alive, runner_command
from ..scheduler import (NO_ANSWER, FlowReader, counted_from, forget_schedules, paused, request_turn_off,
                         running_scheduler_version, runs_going, service_running, set_paused, tell_crashed,
                         version_tuple)
from ..registry import LOCAL, discover
from .canvas import FlowScene, FlowView, why_no_value
from . import dialogs, docs, git, theme
from .commits import CommitHistory
from .credentials_window import CredentialsDialog
from .dialogs import AskDialog, ConnectionsDialog, OverlapDialog, PythonEnvDialog, RunDialog, SettingsDialog
from .document import ByBlock, ById, FlowDocument
from .field_undo import FieldUndo, redo_keys
from .log_lines import (LINES_AT_ONCE, MAX_LOG_CHARACTERS, Cleared, RunSoFar, earlier_lines, event_line, run_lines,
                        with_ids)
from .panels import (FindToggles, FlowSettingsPanel, FlowTabsStatus, HistoryPanel, LogPanel, Palette, ParametersPanel,
                     PreviewPanel, PropertiesPanel, mermaid_picture, scheduler_icon)
from .running_flows import FlowFiles, FlowsButton, cannot_read, check_flow, flow_rows
from .runs import RunProcess
from .safety import CRASH_LOG, Safety
from .zoom import Zoom, keep_view, kept_view, mark

CLIPBOARD_KEY = "taskloom_blocks"
FLOW_FILTER = "Taskloom flows (*.yaml *.yml)"

DIED = "the run process stopped unexpectedly"  # the error of the blocks it was running (as History's CRASHED says it)
GIVE_HTML = ("reports.html_template", "reports.table_stylizer")  # Data preview shows their output as a page, always
NEEDS_YOU = "needs you"  # a block's status: a try that may already have happened is not run again by itself (RL-15)


def _latest(entries: list[dict]) -> list[dict]:
    """The latest messages that together have at most MAX_LOG_CHARACTERS characters. The oldest leave first; the
    newest stays, however long it is."""
    first, characters = len(entries), 0
    while first > 0:
        characters += len(entries[first - 1].get("message", ""))
        if characters > MAX_LOG_CHARACTERS and first < len(entries):
            break
        first -= 1
    return entries[first:]


def _said_since(tab: FlowTab, line: dict, run_id: int) -> bool:
    """Whether the editor said a line of no run after the run began: after you started it here, or else once Run history
    had it. Told by what the line noted as it was said (MainWindow._log): how many runs had been started here, and the
    newest run in Run history; these only grow, unlike the clock, which can go back (as summer time ends)."""
    here, newest = line["said"]
    own = [place for place, run in enumerate(tab.runs) if run.run_id == run_id]
    return here > own[0] if own else newest >= run_id


def schedule_countdown(config: dict, now: dt.datetime, scheduled: bool, scheduler_on: bool,
                       unsaved: bool, start: dt.datetime | None = None) -> tuple[str, str]:
    """(Text under a Schedule block, its tooltip): when it starts the flow next. `start`: where the scheduler
    service counts it from, if it repeats every N minutes or hours (see scheduler.counted_from)."""
    if scheduled and unsaved:
        return "unsaved · the scheduler runs the saved version", (
            "This flow has unsaved changes: the scheduler service runs the saved version of it. Save the flow to "
            "apply your changes.")
    if config.get("active", True) is False:
        return "not active", "This schedule is not active: it does not start the flow. Tick Active to use it."
    timing = {k: config[k] for k in ("cron", "every", "at") if config.get(k) not in (None, "")}
    try:
        trigger = Trigger({"schedule": timing})
    except ValueError:
        return "needs a time", "Set its cron (repeating times on the clock), every (e.g. 5 minutes) or at (one time)."
    upcoming, t = [], now
    while len(upcoming) < 5 and (t := trigger.next_after(t, start)) is not None:
        upcoming.append(t)
    if not upcoming and not trigger.every:
        return "no more runs", "Its time has passed."
    tip = ("Next runs:<br>" + "<br>".join(f"{t:%a %d %b %Y %H:%M:%S}" for t in upcoming) if upcoming else
           f"Every {trigger.timing.text}, from when the scheduler service picks it up: its first run is then, and "
           f"the next ones every {trigger.timing.text} after it.")
    if not scheduled:
        return (f"next {upcoming[0]:%a %H:%M}" if upcoming else f"every {trigger.timing.text}") + " · save to schedule", (
            tip + "<br><br>Save the flow to schedule this.")
    if not scheduler_on:  # no time: none comes while it is off
        return "scheduler service off", ("The scheduler service is off, so this schedule does not start the flow. "
                                         "The Scheduler service button (top right) turns it on.")
    if not upcoming:  # every N: the service has not seen it as it is now (it does within a second)
        return "starts when the service picks it up", tip
    return f"next run in {clock(int((upcoming[0] - now).total_seconds()))}", tip


def clock(seconds: int) -> str:
    """A time left as the countdowns under the blocks write it: 00:00:42, from a day 1d 01:01:05."""
    days, rest = divmod(seconds, 86400)
    return f"{f'{days}d ' if days else ''}{rest // 3600:02d}:{rest % 3600 // 60:02d}:{rest % 60:02d}"


def _flow_key(what: str, path) -> str:
    """Where editor.ini remembers `what` of a flow: "state", the run whose state it has loaded; "run_now", the Manual
    Start Run now started last ("": all of them)."""
    return f"{what}/" + hashlib.sha1(str(path).encode()).hexdigest()[:16]


class NewFlowButton(QToolButton):
    """The + right of the flows' tabs. Drawn, not the font's "+": twice the height of the text's capital letters,
    bold, in the palette's text colour when it paints (so also after the colours change), on whole device pixels
    (crisp at 150% and 200%)."""

    def sizeHint(self):
        side = round(2 * QFontMetricsF(self.font()).capHeight()) + 12
        return QSize(max(24, side), side)

    def paintEvent(self, event):
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = ""  # the + is drawn below
        painter.drawComplexControl(QStyle.CC_ToolButton, option)  # (its frame when hovered)
        ratio = self.devicePixelRatioF()
        side = round(2 * QFontMetricsF(self.font()).capHeight() * ratio)
        stroke = max(round(2 * ratio), round(side / 7))
        side += (side - stroke) % 2  # the strokes cross in its middle
        x, y = (round(self.width() * ratio) - side) // 2, (round(self.height() * ratio) - side) // 2
        painter.scale(1 / ratio, 1 / ratio)  # in device pixels
        painter.setRenderHint(QPainter.Antialiasing, False)
        colour = self.palette().color(QPalette.ButtonText)
        painter.fillRect(x, y + (side - stroke) // 2, side, stroke, colour)
        painter.fillRect(x + (side - stroke) // 2, y, stroke, side, colour)


class MarkedTabBar(QTabBar):
    """A tab bar whose current tab has a strip in the accent colour along its bottom edge. The strip is painted over
    the tabs as Qt draws them, so their sizes and colours stay Qt's (a style sheet would change both)."""

    STRIP = 3  # pixels high

    def paintEvent(self, event):
        super().paintEvent(event)
        strip = self.tabRect(self.currentIndex())  # (no tabs: an empty rect, nothing is painted)
        strip.setTop(strip.bottom() - self.STRIP + 1)
        QPainter(self).fillRect(strip, self.palette().color(QPalette.Accent))


class FlowTabBar(MarkedTabBar):
    """The open flows' tabs, in `tabs`, with a + button just right of the last one (a new flow), as tall as the tabs'
    row. Room is kept for the + right of the tabs' row: it sits there when the tabs do not all fit (they scroll), so
    never over a tab."""

    GAP = 4

    def __init__(self, tabs: QTabWidget):
        super().__init__()
        self.new_button = NewFlowButton(tabs, text="+", autoRaise=True, toolTip="New flow (File > New flow)")
        room = QWidget()
        QHBoxLayout(room, contentsMargins=QMargins()).addSpacing(self.GAP + self.new_button.sizeHint().width())
        tabs.setCornerWidget(room)  # the tabs' row ends before it
        tabs.setTabBar(self)
        self.new_button.raise_()  # above the tabs' row

    def sizeHint(self):  # tall enough for the +
        hint = super().sizeHint()
        return QSize(hint.width(), max(hint.height(), self.new_button.sizeHint().height()))

    def tabLayoutChange(self):  # tabs added, closed, moved or renamed
        super().tabLayoutChange()
        self._place_new_button()

    def resizeEvent(self, event):  # placed once the tabs are laid out and scrolled for the new width
        super().resizeEvent(event)
        self._place_new_button()

    def _place_new_button(self):
        last = self.tabRect(self.count() - 1)  # (no tabs: an empty rect at 0)
        scrolls = self.tabRect(0).left() < 0 or last.right() >= self.width()
        x = (self.width() if scrolls else last.right() + 1) + self.GAP
        self.new_button.setGeometry(QRect(self.mapToParent(QPoint(x, 0)),
                                          QSize(self.new_button.sizeHint().width(), self.height())))


class DocsBrowser(QTextBrowser):
    """The Documentation column's pages (docs.pages, made when first needed). Links between them open here, http(s)
    links in the system's browser."""

    def __init__(self, registry):
        super().__init__()
        self.registry, self._pages = registry, None
        self.setOpenExternalLinks(True)
        # The editor's monospace (MONO); a code line longer than the column wraps, so no page scrolls sideways.
        self.document().setDefaultStyleSheet("code, pre { font-family: monospace; } pre { white-space: pre-wrap; }")
        mark(self, "docs")

    def pages(self) -> dict:
        if self._pages is None:
            self._pages = docs.pages(self.registry)
        return self._pages

    def rebuild(self):
        """Made again from the registry (e.g. a block was added): the page shown too, also while the column is closed
        (it shows that page when it opens again)."""
        self._pages = None
        if not self.source().isEmpty():
            self.reload()

    def loadResource(self, kind, url):
        if kind == QTextDocument.HtmlResource:
            return self.pages().get(url.fileName(), "")
        return super().loadResource(kind, url)

    def changeEvent(self, event):
        super().changeEvent(event)
        # A page's links take the link colour as it is read: read again in the new one (e.g. the theme changed), where
        # it is scrolled to.
        if event.type() == QEvent.PaletteChange and not self.source().isEmpty():
            scroll = self.verticalScrollBar().value()
            self.reload()
            self.verticalScrollBar().setValue(scroll)


class DocsColumn(QDockWidget):
    """Help > Documentation: a column right of the Inspector, 360 px wide when it opens, with Back, Forward and
    Contents above the page. Hidden at launch; when it is closed, the window, Blocks and the Inspector get back the
    widths they had before it opened."""

    WIDTH = 360

    def __init__(self, window: MainWindow):
        super().__init__("Documentation", window)
        self.setObjectName("Documentation")
        self.browser = DocsBrowser(window.registry)
        column = QWidget()
        buttons = QHBoxLayout()
        for text, tip, go, enabled in (("‹ Back", "Back to the page before", self.browser.backward,
                                        self.browser.backwardAvailable),
                                       ("Forward ›", "Forward again", self.browser.forward,
                                        self.browser.forwardAvailable),
                                       ("Contents", "The list of every page", lambda: self.open_at("index.html"),
                                        None)):
            # The column's from the start. Added to a layout in no widget yet, it would keep a reference from Python,
            # and on Windows a process ending abruptly (as in a crash) would delete it after PySide is gone: an access
            # violation.
            button = QToolButton(column, text=text, toolTip=tip, autoRaise=True)
            button.clicked.connect(go)
            if enabled is not None:
                button.setEnabled(False)
                enabled.connect(button.setEnabled)
            buttons.addWidget(button)
        buttons.addStretch()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addWidget(self.browser)
        self.setWidget(column)
        self._before = None  # the widths of the window, Blocks and the Inspector before the column opened docked

    def open_at(self, href: str):
        """Show the page and entry `href` (e.g. blocks-files.html#files.copy.source), opening the column."""
        self.show()
        self.raise_()  # (floating: in front)
        self.browser.setSource(QUrl(href))
        anchor = QUrl(href).fragment()
        if anchor:
            QTimer.singleShot(0, self.browser, lambda: self._scroll_to(anchor))

    def _scroll_to(self, anchor: str):
        """The entry's heading at the top, once the column is laid out: before, the page's lines are where its old
        width put them."""
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        self.browser.scrollToAnchor(anchor)

    def setVisible(self, visible: bool):
        window = self.parentWidget()
        if visible and self.isHidden() and not self.isFloating():  # opened next to the Inspector
            # Measured now: showing it lays the window out with it, taking its room from the canvas, then Blocks,
            # then widening the window.
            self._before = window.width(), window.blocks_dock.width(), window.inspector.width()
            super().setVisible(True)
            window.resizeDocks([window.inspector, self], [self._before[2], self.WIDTH], Qt.Horizontal)
        elif not visible and not self.isHidden() and self._before is not None:  # closed
            (width, blocks, inspector), self._before = self._before, None
            widened = width < window.width() <= window.minimumWidth()  # (by Qt for the column: not by you since)
            super().setVisible(False)
            # The column out of the layout now (Qt gives its width to the Inspector), so the window can narrow.
            window.layout().activate()
            if widened:
                window.resize(width, window.height())
            window.resizeDocks([window.blocks_dock, window.inspector], [blocks, inspector], Qt.Horizontal)
        else:
            super().setVisible(visible)

    def showEvent(self, event):
        super().showEvent(event)
        if self.browser.source().isEmpty():
            self.browser.setSource(QUrl("index.html"))  # the first opening: Contents


class FlowTab(QWidget):
    """One open flow: its document, canvas, runs and what they reported."""

    def __init__(self, doc: FlowDocument, registry):
        super().__init__()
        self.doc = self.typing_of = doc  # (field_undo: whose text its fields hold)
        doc.block_types = registry  # (the flow's own Local blocks too: doc.registry)
        self.scene = FlowScene(doc)
        self.view = FlowView(self.scene)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # Above the canvas while a run's state is loaded (Run history → Load run state): which run, and Leave.
        self.bar = QFrame(objectName="loaded-state-bar", frameShape=QFrame.StyledPanel)
        self.bar_text, self.leave = QLabel(wordWrap=True), QPushButton("Leave")
        self.leave.setToolTip("Show the newest results again; re-runs take their inputs from them")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(8, 4, 8, 4)
        row.addWidget(self.bar_text, 1)
        row.addWidget(self.leave)
        self.bar.hide()
        layout.addWidget(self.bar)
        layout.addWidget(self.view)
        # The loaded run (None: none): what the canvas shows and re-runs take their inputs from; how it was named then
        # (run #12 · when it started), and what else the bar says of it (e.g. shown on today's flow).
        self.state_run: int | None = None
        self.state_label, self.state_note = "", ""
        self.state_undo = None  # the note is of the flow brought back by this step: once undone, today's flow is shown
        # The run whose flow, as it was then, the step (FlowDocument.restore's undo) brought into the tab, not saved
        # since (None: none): a re-run asks before saving it over the file while that step is in effect (Undo, Redo).
        self.brought_back: tuple[str, dict] | None = None
        self.runs: list[RunProcess] = []
        self.elsewhere: dict[int, RunSoFar] = {}  # its runs going now that were not started here (see _look_elsewhere)
        self.queued: list[dict] = []
        self.tab_id = uuid.uuid4().hex[:12]  # names this tab's autosaved copy
        self.autosave = QTimer(self, singleShot=True, interval=1500)
        # The Log's Latest run: the lines of the runs going now, or else of the one that ended last (latest_run, as last
        # looked up), and what the editor said since; and what the Log shows of them.
        self.entries: list[dict] = []
        self.latest_run: int | None = None
        self.opened: list[dict] | None = None  # instead, the lines of the run opened from Run history
        self.earlier = False  # Earlier runs too
        self.cleared = Cleared()  # what Run history held as you last cleared the Log: it does not come back into it
        self.block_info = ByBlock(doc)  # block -> status, tables, …, run_id: the result it shows
        self.looked_at: int | None = None  # the run you clicked in Run history: Data preview shows its results instead
        self.shown_run: RunProcess | None = None  # the run going whose events the canvas shows
        self.waits = ByBlock(doc)  # Wait block -> when its wait ends (a datetime), while it waits in that run
        self.run_blocks: list[ById] = []  # the blocks that run takes part in
        self.item_runs = ByBlock(doc)  # a block inside a Loop -> the items (a set) running it now, in that run
        # Show each block's latest result (incl. scheduled runs), unless an older run was opened: among the runs
        # after since_run (the newest you had seen when the flow was opened).
        self.following_latest = True
        self.since_run = 0
        self.seen_up_to: int | None = None  # the newest run of this flow you have seen (or skipped) here
        self.begun_up_to = 0  # the newest run of this flow whose start emptied Data preview
        # Its runs to show once they have finished, even if a newer one is seen first: those still going (in the
        # history) when it last looked, and those begun just before one of yours.
        self.going: set[int] = set()
        self.last: dict | None = None  # last finished run of this flow, from the history
        # Of a flow saved over another's file: the newest of that flow's runs that had ended by then, and those still
        # going. The tab's icon leaves out the runs that had ended: they are not this flow's (is_own).
        self.before_saved: tuple[int, frozenset[int]] = 0, frozenset()
        self.last_own: dict | None = None  # the last finished run that is not left out
        self.line_results: list[tuple[str, dict | None]] = []  # each start block, its line's last finished run
        self.scheduled = False  # listed for the scheduler
        self.next_run: dt.datetime | None = None  # when the scheduler runs it next

    @property
    def running(self) -> bool:
        return any(r.running for r in self.runs)

    @property
    def selected(self) -> str | None:
        """The block selected on its own."""
        blocks = self.scene.selected_block_ids()
        return blocks[0] if len(blocks) == 1 else None

    def result_run(self, block: str) -> int | None:
        """The run the result a block shows comes from (None: it shows none)."""
        return (self.block_info.get(block) or {}).get("run_id")

    def is_own(self, run: dict) -> bool:
        ended, going = self.before_saved
        return run["id"] > ended or run["id"] in going

    def list_status(self) -> tuple[str | None, str]:
        if self.running or self.elsewhere:  # (whoever started it: while one of its runs goes, the flow runs)
            blocks, results = self.run_blocks, self.block_info
            if not self.running:
                run = self.elsewhere[max(self.elsewhere)]
                blocks, results = run.part, {info["id"]: info for info in run.blocks.values()}
            done = sum(1 for b in blocks if (results.get(b) or {}).get("status") not in (None, "running"))
            return "running", f"running · {done} of {len(blocks)} blocks done" if blocks else "running"
        if self.line_results:  # one line per start block: how its line last ended (failed first, then stopped)
            ended = [run["status"] for _, run in self.line_results if run]
            return next((s for s in ("failed", "cancelled", "success") if s in ended), None), "\n".join(
                f"{start}: {_ended(run) if run else 'not run yet'}" for start, run in self.line_results)
        if self.last_own:
            return self.last_own["status"], _ended(self.last_own)
        return None, "not run yet" if self.doc.path else "unsaved"


def _ended(run: dict) -> str:
    """'ok 2026-10-20 10:28:20' (when it finished), 'failed …'."""
    when = (run.get("finished") or run["started"] or "").replace("T", " ")[:19]  # date and seconds
    return f"{'ok' if run['status'] == 'success' else run['status']} {when}"


class MainWindow(QMainWindow):
    def __init__(self, home: Home | None = None):
        home = home or Home.default()
        # Editor preferences live next to the rest of the user's Taskloom files.
        settings = QSettings(str(home.root / "editor.ini"), QSettings.IniFormat)
        theme.apply(theme.chosen(settings))  # before any of the window is made: never in other colours first
        super().__init__()
        self.home = home
        self.registry = discover(self.home.blocks_dir)
        self.settings = settings
        self.zoom = Zoom(self, settings)  # Ctrl + and - over a pane
        self.safety = Safety(self.home.root)
        self._quitting = False
        self.resize(1440, 900)

        self.tabs = QTabWidget()
        FlowTabBar(self.tabs)  # first: the tab widget's settings below go to it
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().new_button.clicked.connect(self.new_flow)
        self.setCentralWidget(self.tabs)

        self.palette_panel = Palette(self.registry)
        self.blocks_dock = self._dock("Blocks", self.palette_panel, Qt.LeftDockWidgetArea)
        self.flow_status = FlowTabsStatus(self.tabs)  # each flow's last result and next run, on its tab

        toggles = FindToggles(self)  # the find bars' (Ctrl+F), shared by them all
        self.properties = PropertiesPanel(self.home, self.settings, toggles)
        self.parameters = ParametersPanel(self.home)
        self.flow_settings = FlowSettingsPanel(self.home)
        self.right_tabs = QTabWidget()
        self.right_tabs.setTabBar(MarkedTabBar())
        self.right_tabs.addTab(self.properties, "Properties")
        self.right_tabs.addTab(self.parameters, "Parameters")
        self.right_tabs.addTab(self.flow_settings, "Flow")
        self.inspector = self._dock("Inspector", self.right_tabs, Qt.RightDockWidgetArea)
        self.docs = DocsColumn(self)
        self.addDockWidget(Qt.RightDockWidgetArea, self.docs)
        self.splitDockWidget(self.inspector, self.docs, Qt.Horizontal)  # at the far right
        self.docs.hide()
        self.properties.card.learn_more.connect(self.docs.open_at)

        self.log = LogPanel(toggles)
        self.preview = PreviewPanel(toggles)
        self.history_panel = HistoryPanel(toggles)
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setTabBar(MarkedTabBar())
        self.bottom_tabs.addTab(self.log, "Log")
        self.bottom_tabs.addTab(self.preview, "Data preview")
        self.bottom_tabs.addTab(self.history_panel, "Run history")
        self.output = self._dock("Output", self.bottom_tabs, Qt.BottomDockWidgetArea)
        self.histories: dict[FlowTab, CommitHistory] = {}  # each flow's Commit History window, while it is open

        self.field_undo = FieldUndo(self)  # Ctrl+Z in a text field
        self._make_actions()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabCloseRequested.connect(lambda i: self.close_tab(self.tabs.widget(i)))
        self.palette_panel.add_requested.connect(lambda t: self.current and self.current.view.add_at_center(t))
        blocks_list = self.palette_panel.tree  # a block of your own: right-click it (or press Delete) → Delete block…
        blocks_list.setContextMenuPolicy(Qt.CustomContextMenu)
        blocks_list.customContextMenuRequested.connect(self._blocks_list_menu)
        delete_block = QAction("Delete block…", blocks_list)
        delete_block.setShortcuts([QKeySequence.Delete, QKeySequence(Qt.Key_Backspace)])
        delete_block.setShortcutContext(Qt.WidgetShortcut)
        delete_block.triggered.connect(lambda: self.delete_user_block(blocks_list.currentItem()))
        blocks_list.addAction(delete_block)
        self._connect_history()
        for panel in (self.log, self.history_panel):
            panel.filter_cleared.connect(lambda: self.current and self.current.scene.clearSelection())
        self.log.runs_chosen.connect(self._choose_runs)
        self.log.text.clear_log.triggered.connect(self._clear_log)
        self.log.show_all.connect(self._show_message)
        # Each just after a second of the clock (see _show_countdowns), so they move on as the clock does.
        self._countdown = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer)
        self._countdown.timeout.connect(self._show_countdowns)
        self._countdown.start()
        # Bottom left: the flows running now (from here, on schedule or from a terminal) and the scheduled ones.
        self._scheduler_program: subprocess.Popen | None = None  # the scheduler service this editor started last
        self._flow_files = FlowFiles(self, self._show_running_flows)
        self.running_flows = FlowsButton()
        self.running_flows.opening.connect(lambda: self._show_running_flows(wait=0.3))
        self.running_flows.chosen.connect(self.open_flow)
        self.statusBar().addWidget(self.running_flows)
        self._told_later: queue.Queue = queue.Queue()  # (title, message) from the emails being sent: shown at the check
        self._poll = QTimer(self, interval=2000)
        self._poll.timeout.connect(self._refresh_statuses)
        self._poll.start()
        QApplication.styleHints().colorSchemeChanged.connect(self._system_colours_changed)
        if self.registry.warnings:
            self.statusBar().showMessage(f"{len(self.registry.warnings)} problem(s) with blocks: "
                                         + "; ".join(self.registry.warnings), 30000)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_sized", False):
            self._sized = True
            self.resizeDocks([self.output], [220], Qt.Vertical)
            self.resizeDocks([self.inspector], [470], Qt.Horizontal)
            QTimer.singleShot(0, self, self._check_after_update)
            QTimer.singleShot(0, self, self._start_scheduler_if_needed)

    def _check_after_update(self):
        """The first time a version starts: check your flows, and offer to fix what it can."""
        if self.settings.value("checked_version") == __version__:
            return
        self.settings.setValue("checked_version", __version__)
        self.check_flows(intro=f"Taskloom {__version__} checked your open and scheduled flows.", quiet=True)

    def check_flows(self, intro: str = "", quiet: bool = False):
        """Check the open and scheduled flows; offer to fix (after a backup) what this version can fix."""
        reports = self._flow_reports()
        if reports is None or quiet and all(r.ok for r in reports):
            return
        if not dialogs.answered(dialogs.CheckFlowsDialog(reports, self, intro)):
            return
        fixable, done, skipped = [r for r in reports if r.fixes], [], []
        self._wait_for(self._flow_files, [r.path for r in fixable])  # (a drive may have stopped answering since)
        silent = [r.path for r in fixable if self._flow_files.unanswered(r.path)]
        for report in (r for r in fixable if r.path not in silent):
            tab = next((t for t in self.tabs_list() if t.doc.path == report.path), None)
            if tab is not None and tab.doc.dirty:
                skipped.append(report.path.name)  # it checked the file, not your unsaved changes
                continue
            backup = upgrade.fix(report, self.home)
            done.append(f"{report.path.name} (backup: {backup})")
            if tab is not None:
                tab.doc.restore(report.fixed)
                tab.doc.dirty = False
                self._on_doc_changed(tab)
        QMessageBox.information(self, "Check flows",
                                ("Fixed:\n" + "\n".join(done) if done else "Nothing was fixed.")
                                + ("\n\nNot fixed, because they have unsaved changes (save them and check again): "
                                   + ", ".join(skipped) if skipped else "")
                                + ("\n\nNot fixed, because their drive does not answer (connect it and check again): "
                                   + ", ".join(path.name for path in silent) if silent else ""))

    def _flow_reports(self) -> list[upgrade.Report] | None:
        """What this version can fix in the open and scheduled flows, and what needs you. The scheduled ones are each
        read and checked in a thread of their own: one whose drive does not answer cannot be read now. None: you closed
        the window, or checked again, before they had answered."""
        opened = {t.doc.path for t in self.tabs_list()}
        try:
            scheduled = [path for path in self.home.scheduled_flows() if path not in opened]
        except ValueError:
            scheduled = []
        reader = self._checking = FlowReader(lambda path, _: check_flow(path, self.registry, self.home))
        self._wait_for(reader, scheduled)
        if reader is not self._checking or any(map(reader.unanswered, scheduled)) and not self.isVisible():
            return None
        reports = [upgrade.check(tab.doc.path, self.registry, self.home) for tab in self.tabs_list()
                   if tab.doc.path is not None and tab.doc.path.exists()]
        reports += [reader.known.get(path) or cannot_read(path, NO_ANSWER) for path in scheduled]
        by_path = {}
        for report in reports:
            by_path.setdefault(report.path, report)
        return list(by_path.values())

    def _wait_for(self, reader: FlowReader, paths: list[Path]):
        """Waits until the reader has read these files again, 3 s at most; the window answers you meanwhile."""
        began = time.monotonic()
        reader.read(paths, 0.3)
        while any(map(reader.unanswered, paths)) and time.monotonic() - began < 3 and self.isVisible():
            self.statusBar().showMessage("Checking your flows: waiting for a drive to answer", 3000)
            loop = QEventLoop()
            QTimer.singleShot(50, loop.quit)
            loop.exec()

    def _dock(self, title, widget, area) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(title)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        dock.setTitleBarWidget(QWidget())
        self.addDockWidget(area, dock)
        return dock

    def _make_actions(self):
        def act(menu, text, slot, shortcut=None):
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(slot)
            menu.addAction(action)
            return action

        bar = self.menuBar()
        m = bar.addMenu("&File")
        act(m, "New flow", self.new_flow, QKeySequence.New)
        act(m, "Open…", self.open_dialog, QKeySequence.Open)
        act(m, "Save", lambda: self.save(self.current), QKeySequence.Save)
        act(m, "Save as…", lambda: self.save(self.current, ask=True), QKeySequence.SaveAs)
        act(m, "Save && Commit…", lambda: self.save_and_commit(self.current))
        self.history_action = act(m, "Commit History…", lambda: self.commit_history(self.current))
        m.setToolTipsVisible(True)  # (why Commit History… is disabled)
        act(m, "Close flow", lambda: self.close_tab(self.current), QKeySequence.Close)
        m.addSeparator()
        act(m, "Quit", self.close, QKeySequence.Quit)
        m = bar.addMenu("&Edit")
        act(m, "Undo", lambda: self.current and self.current.doc.undo(), QKeySequence.Undo)
        act(m, "Redo", lambda: self.current and self.current.doc.redo()).setShortcuts(redo_keys())
        m.addSeparator()
        # Only on the canvas: elsewhere (the Log, text fields) Ctrl+C and Ctrl+V copy and paste text.
        for action in (act(m, "Copy", self.copy_blocks, QKeySequence.Copy),
                       act(m, "Paste", lambda: self.paste_blocks(), QKeySequence.Paste)):
            action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            self.tabs.addAction(action)
        act(m, "Add text", lambda: self.add_text(self.current))
        delete = act(m, "Delete", lambda: self.current and self.current.scene.delete_selected())
        delete.setShortcuts([QKeySequence.Delete, QKeySequence(Qt.Key_Backspace)])
        delete.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self.tabs.addAction(delete)
        m = bar.addMenu("&Run")
        self.run_action = act(m, "▶ Run now", lambda: self.run_flow(self.current), "F5")
        self.stop_action = act(m, "Stop", lambda: self.stop(self.current), "Shift+F5")
        self.validate_action = act(m, "Validate", lambda: self.validate(self.current), "F7")
        m = bar.addMenu("&Tools")
        act(m, "Connections…", self.edit_connections)
        act(m, "Credentials…", self.edit_credentials)
        act(m, "Settings…", self.edit_settings)
        act(m, "Python environment…", lambda: dialogs.open_dialog(self, PythonEnvDialog, self.home))
        act(m, "Check flows…", lambda: self.check_flows())
        m = bar.addMenu("&Help")
        documentation = self.docs.toggleViewAction()  # ticked while the column shows
        documentation.setText("Documentation")
        documentation.setShortcut(QKeySequence("F1"))
        m.addAction(documentation)
        if frozen() and sys.platform == "win32":  # (the packaged Windows Taskloom installs its newer versions: UP-1)
            act(m, "Check for updates…", self.check_for_updates)
        toolbar = self.addToolBar("Run")
        toolbar.setObjectName("run-toolbar")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toolbar.addAction(self.validate_action)
        toolbar.addAction(self.stop_action)
        toolbar.addAction(self.run_action)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        toolbar.addWidget(spacer)
        self.scheduler_action = QAction(self)
        self.scheduler_action.triggered.connect(self.toggle_scheduler)
        toolbar.addAction(self.scheduler_action)
        self._show_scheduler_state(False)
        self._update_history_action()

    # --- tabs -----------------------------------------------------------------------

    @property
    def current(self) -> FlowTab | None:
        return self.tabs.currentWidget()

    def tabs_list(self) -> list[FlowTab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def add_tab(self, doc: FlowDocument, copy_of: FlowTab | None = None) -> FlowTab:
        """A flow in a tab of its own, shown. `copy_of`: just saved by Save as from that tab: it shows as that one does,
        and nothing of the runs of a flow that its file held before."""
        tab = FlowTab(doc, self.registry)
        tab.view.opens_at = copy_of.view.left_at() if copy_of is not None else kept_view(self.settings, doc.path)
        tab.scene.block_selected.connect(lambda block_id, chosen, t=tab: self._on_block_selected(t, block_id, chosen))
        tab.scene.block_clicked.connect(lambda block_id, t=tab: self._on_block_clicked(t, block_id))
        tab.scene.block_menu.connect(lambda block_id, pos, hole, t=tab: self._block_menu(t, block_id, pos, hole))
        tab.scene.note_selected.connect(lambda note_id, chosen, t=tab: self._on_note_selected(t, note_id, chosen))
        tab.scene.not_added.connect(lambda why: self.statusBar().showMessage(why, 30000))
        tab.scene.canvas_menu.connect(lambda at, pos, t=tab: self._canvas_menu_for(t, at).exec(pos))
        doc.changed.connect(lambda t=tab: self._on_doc_changed(t))
        doc.changed.connect(tab.autosave.start)
        tab.autosave.timeout.connect(lambda t=tab: self._autosave(t))
        tab.leave.clicked.connect(lambda _=False, t=tab: self.leave_state(t))
        self.tabs.addTab(tab, doc.title)
        self._refresh_schedule(tab)
        if copy_of is None:
            self._load_last_run(tab)
            self._take_latest(tab)
        else:
            self._leave_out_runs(tab)
        if doc.path is not None and (loaded := self.settings.value(_flow_key("state", doc.path))) is not None:
            self._restore_state(tab, int(loaded))
        for wrong in doc.wrong_notes():
            self._log(tab, {"ts": dt.datetime.now().isoformat(), "level": "WARNING", "message": wrong, "about": set()})
        self.flow_status.update_tab(tab)
        self.tabs.setCurrentWidget(tab)
        self._look_elsewhere()  # (a run of it may be going: its latest run)
        self._save_session()
        return tab

    # --- keeping work safe ------------------------------------------------------------

    def _autosave(self, tab: FlowTab):
        """Copy unsaved changes to the recovery folder (the flow file is only written on Save)."""
        if tab.doc.dirty:
            self.safety.write_copy(tab.tab_id, tab.doc.path, tab.doc.data)
        else:
            self.safety.drop_copy(tab.tab_id)

    def _save_session(self):
        if not self._quitting:
            self.settings.setValue("session/flows", [str(t.doc.path) for t in self.tabs_list() if t.doc.path])

    def restore_session(self, paths=()):
        """Reopen the flows that were open last time, then bring back unsaved changes left by an
        editor that did not close normally (a crash, or the computer restarting)."""
        crashed = self.safety.start()
        previous = self.settings.value("session/flows") or []
        previous = [previous] if isinstance(previous, str) else list(previous)
        for path in dict.fromkeys([*previous, *map(str, paths)]):
            if Path(path).exists():
                self.open_flow(Path(path))
        recovered = []
        for copy in self.safety.orphaned_copies():
            path = Path(copy["path"]) if copy.get("path") else None
            tab = next((t for t in self.tabs_list() if path and t.doc.path == path), None)
            if tab is None:
                tab = self.add_tab(FlowDocument(copy["data"], path))
                tab.doc.dirty = True
            else:
                tab.doc.restore(copy["data"])
            self._on_doc_changed(tab)
            self._autosave(tab)
            copy["file"].unlink(missing_ok=True)
            recovered.append(tab.doc.title)
        if crashed or recovered:
            text = "Taskloom did not close normally last time." if crashed else ""
            if recovered:
                text += f" Unsaved changes were recovered in: {', '.join(recovered)} (not saved yet)."
            if crashed:
                text += f" Details, if any, are in {self.home.root / CRASH_LOG}."
            QMessageBox.information(self, "Work recovered", text.strip())

    def show_error(self, details: str):
        """An unexpected error: tell the user instead of disappearing (it is also in crash.log)."""
        QMessageBox.warning(self, "Something went wrong",
                            "Taskloom hit an unexpected error but is still running. Save your work.\n\n"
                            f"{details[-1500:]}\n\nThe details are in {self.home.root / CRASH_LOG}.")

    def new_flow(self) -> FlowTab:
        """A new flow, with a Manual Start: a flow starts from a start block (swap it for a Schedule to run
        it at set times)."""
        doc = FlowDocument()
        doc.data["blocks"]["start"] = {"type": "trigger.manual", "ui": {"x": -280, "y": 0}}  # on the left
        return self.add_tab(doc)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open flow", str(Path.cwd()), FLOW_FILTER)
        if path:
            self.open_flow(Path(path))

    def open_flow(self, path: Path) -> FlowTab | None:
        path = real_path(path)
        for tab in self.tabs_list():
            if tab.doc.path == path:
                self.tabs.setCurrentWidget(tab)
                return tab
        try:
            doc = FlowDocument.load(path)
        except Exception as e:
            QMessageBox.warning(self, "Cannot open flow", str(e))
            return None
        return self.add_tab(doc)

    def save(self, tab: FlowTab | None, ask: bool = False, path: Path | None = None) -> bool:
        """Save the flow (`ask`: Save as, the file you choose: a copy if the flow has a file, see _save_copy; `path`: as
        that file)."""
        if tab is None:
            return False
        self._finish_editing(tab)
        path = path or tab.doc.path
        if ask or path is None:
            path = self._ask_path(tab)
            if path is None:
                return False
        before = tab.doc.path
        if ask and before is not None and path != before:
            return self._save_copy(tab, path)
        try:
            tab.doc.save(real_path(path))
        except OSError as e:
            self._cannot_save(path, e)
            return False
        if tab.brought_back and tab.doc.in_effect(tab.brought_back[1]):
            tab.brought_back = None  # (saved; while undone, Redo still brings it back unsaved)
        self.safety.drop_copy(tab.tab_id)
        if tab.doc.path != before:
            self._close_history(tab)  # (its window showed the other file's history)
            self._leave_out_runs(tab)
        else:
            self._load_last_run(tab)
        self._sync_schedule(tab)
        self._save_session()
        return True

    def _save_copy(self, tab: FlowTab, path: Path) -> bool:
        """Save as: the flow as it is now, saved as the file `path` and shown in a tab of its own, with the original's
        Git history. The original's tab and file stay as they are. The copy is not scheduled, and the status bar says
        so."""
        try:
            doc, off = tab.doc.save_copy(path)
        except OSError as e:
            self._cannot_save(path, e)
            return False
        self._sync_schedule(self.add_tab(doc, copy_of=tab))  # (its file may be one that was scheduled until now)
        told = [f"{path.name} does not run by itself: {' and '.join(off)}."] if off else []
        told += self._carry_history(tab.doc.path, path)
        if told:
            self.statusBar().showMessage("  ".join(told), 30000)
        return True

    def _cannot_save(self, path: Path, e: OSError):
        """E.g. a read-only file, a folder you may not write to, a full disk."""
        QMessageBox.warning(self, "Cannot save flow", f"{e}\n\nThe flow is not saved. Check that the folder "
                            f"{path.parent} is there, has room and lets you write to it, and that {path.name} is not "
                            "read-only or open in another program; or save it in another place (File → Save as…).")

    def _ask_path(self, tab: FlowTab) -> Path | None:
        """The file to save the flow as, chosen in the "Save flow" dialog (None: cancelled, or refused: a file open in
        another tab, as two tabs never hold one file)."""
        suggested = str(tab.doc.path or Path.cwd() / f"{tab.doc.data.get('name') or 'flow'}.yaml")
        # Opened from the flow's tab, not from the window: Undo in Qt's own window then knows whose name is typed there.
        chosen, _ = QFileDialog.getSaveFileName(tab, "Save flow", suggested, FLOW_FILTER)
        if not chosen:
            return None
        path = real_path(chosen)
        if any(other is not tab and other.doc.path == path for other in self.tabs_list()):
            QMessageBox.warning(self, "Cannot save flow", f"{path.name} is open in another tab, so this flow is not "
                                f"saved over it:\n{path}\n\nChoose another file, or close the tab {path.name} first, "
                                "then save again.")
            return None
        return path

    def _remembered_identity(self) -> tuple[str, str]:
        """The name and email last typed in Save & Commit ("" each: none yet)."""
        return self.settings.value("git/name", ""), self.settings.value("git/email", "")

    def save_and_commit(self, tab: FlowTab | None):
        """File → Save & Commit…: a window asks for the commit message (and the name and email to commit with); its
        button saves the flow, then commits that file, and only it, to the Git repository of its folder (see
        git.py). Also for a flow with no unsaved changes: saved does not mean committed."""
        if tab is None:
            return
        self._finish_editing(tab)
        path = tab.doc.path or self._ask_path(tab)
        if path is None:
            return
        try:
            target = git.commit_target(path)
        except git.GitError as e:
            QMessageBox.warning(self, "Cannot Save & Commit",
                                f"{e}.\n\nNothing was saved. File → Save still saves it.")
            return
        name, email = git.identity(path.parent, *self._remembered_identity())
        last, no_amend = git.last_commit(target)
        dialog = dialogs.CommitDialog(path.name, target, path.parent, name, email, last, no_amend, self)
        dialog.typing_of = tab.doc
        if not dialogs.answered(dialog):
            return
        name, email = dialog.name.text().strip(), dialog.email.text().strip()
        self.settings.setValue("git/name", name)
        self.settings.setValue("git/email", email)
        if not self.save(tab, path=path):
            return
        amend = last if dialog.amend.isChecked() else None
        try:
            said = git.commit_flow(path, name, email, dialog.message.toPlainText(), amend)
        except Exception as e:  # e.g. another program holds index.lock, the branch moved, a disk error
            QMessageBox.warning(self, "Saved, not committed", f"{path.name} is saved, but it was not committed: {e}."
                                "\n\nFix that, then Save & Commit again.")
            return
        self.statusBar().showMessage(said, 15000)
        for flow, window in self.histories.items():  # the new commit into its list, and any that has the amended one
            if flow is tab or amend and any(version.id == amend.id for version in window.versions):
                window.load()

    def commit_history(self, tab: FlowTab | None):
        """File → Commit History…: the window of the saved flow's Git history (see commits.py), one per flow; brought
        to the front if it is open."""
        if tab is None or tab.doc.path is None:
            return
        window = self.histories.get(tab)
        if window is None:
            window = self.histories[tab] = CommitHistory(tab.doc.path, self.registry, self.home, self)
            window.restore.connect(lambda data, said, t=tab: self._restore_version(t, data, said))
            window.destroyed.connect(lambda _=None, t=tab: self.histories.pop(t, None))
        window.show()
        window.raise_()
        window.activateWindow()

    def _restore_version(self, tab: FlowTab, data: dict, said: str):
        """Commit History's Restore this version: the version into its flow's tab, as one change (Undo takes it back);
        nothing is written."""
        self._finish_editing(tab)
        tab.doc.restore(data)
        self.tabs.setCurrentWidget(tab)
        self.statusBar().showMessage(said, 15000)

    def _close_history(self, tab: FlowTab):
        window = self.histories.pop(tab, None)
        if window is not None:
            window.close()

    def _update_history_action(self):
        """File → Commit History… is for the flow on screen once it is saved (the history of its file)."""
        saved = self.current is not None and self.current.doc.path is not None
        self.history_action.setEnabled(saved)
        self.history_action.setToolTip("The Git history of this flow's file: search its commits, see each version "
                                       "with its outputs, restore one" if saved else
                                       "Save the flow first: Commit History shows the Git history of its file")

    def _carry_history(self, original: Path, copy: Path) -> list[str]:
        """After Save as: the copy gets the original's Git history (see git.carry_history), or you are told why not.
        What the status bar is to say of it."""
        try:
            said = git.carry_history(original, copy, *self._remembered_identity())
        except Exception as e:  # e.g. a merge going on there, or no name and email known yet
            QMessageBox.warning(self, "Saved, history not copied",
                                f"{copy.name} is saved, but without the Git history of {original.name}: {e}.")
            return []
        return [said] if said else []

    def edit_connections(self):
        dialogs.open_dialog(self, ConnectionsDialog, self.home)
        self.properties.refresh()  # new or renamed connections show up in the block's lists

    def edit_credentials(self):
        """Tools > Credentials: on Save, each open flow that uses a card or key renamed with "also rewrite the open
        flows" names it so, as one unsaved change Undo takes back (CR-16); flows not open are not touched."""
        tabs = self.tabs_list()
        flows = [(tab.doc.title, tab.doc.data, tab.doc.registry or self.registry) for tab in tabs]
        try:
            dialog = CredentialsDialog(self.home, self, flows=flows)
        except (credentials.CredentialError, OSError) as e:
            QMessageBox.warning(self, "Credentials", f"{e}\n\nIt is in {self.home.root}: put it right, then try again.")
            return
        if not dialogs.answered(dialog):
            return
        for tab, (_, data, registry) in zip(tabs, flows):
            new = renamed_credentials(data, registry, dialog.new_reference)
            if new != data:
                self._finish_editing(tab)
                tab.doc.restore(new)
        self.properties.refresh()

    def edit_settings(self):
        """Tools > Settings: its Theme is the editor's own preference (editor.ini), shown at once when saved."""
        dialog = dialogs.open_dialog(self, SettingsDialog, self.home, theme=theme.chosen(self.settings))
        if dialog is not None:
            self.settings.setValue("theme", dialog.theme.currentText())
            self.apply_theme()

    def apply_theme(self):
        """The theme chosen, on the whole editor at once; drawn again, what is drawn once in the colours of the time."""
        theme.apply(theme.chosen(self.settings))
        self.scheduler_action.setIcon(scheduler_icon(self.flow_status.scheduler_on))
        for tab in self.tabs_list():
            self.flow_status.update_tab(tab)  # (its clock)

    def _system_colours_changed(self):
        # After Qt has taken the system's new colours (e.g. for tooltips): the theme's are shown over them.
        QTimer.singleShot(0, self, self.apply_theme)

    def close_tab(self, tab: FlowTab | None) -> bool:
        if tab is None or not self._may_close(tab):
            return False
        self._remove_tab(tab)
        return True

    def _may_close(self, tab: FlowTab) -> bool:
        """Its unsaved changes saved or discarded, as you answer; False if you cancel (or saving fails)."""
        self._finish_editing(tab)  # what is being typed is an unsaved change too
        if tab.doc.dirty:
            answer = QMessageBox.question(self, "Unsaved changes", f"Save changes to {tab.doc.title}?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel or answer == QMessageBox.Save and not self.save(tab):
                return False
        return True

    def _remove_tab(self, tab: FlowTab):
        if not self._quitting:  # (quitting, a loaded state is kept for the next start: LS-9)
            self._set_state(tab, None)
        if tab.doc.path is not None and (view := tab.view.left_at()) is not None:
            keep_view(self.settings, tab.doc.path, view)
        self._close_history(tab)
        self.field_undo.closed(tab.doc)
        tab.autosave.stop()
        self.safety.drop_copy(tab.tab_id)
        self.tabs.removeTab(self.tabs.indexOf(tab))
        self._save_session()

    def _on_tab_changed(self, index):
        if self.statusBar().currentMessage().startswith("Showing run"):  # what the tab you left showed
            self.statusBar().clearMessage()
        self._update_history_action()
        for left in self.tabs_list():  # the flow the panels still show (none: its tab was closed)
            if left.doc is self.flow_settings.doc:
                self._finish_editing(left)
        tab = self.current
        if tab is None:  # (the last flow was closed: nothing of it stays)
            self.properties.show_block(None, None)
            self.parameters.show_doc(None)
            self.flow_settings.show_doc(None)
            self.log.set_filter(None)
            self.log.set_entries([])
            self.preview.show_outputs(None, None)
            self.history_panel.show_runs([])
            self._update_title()
            return
        self.parameters.show_doc(tab.doc)
        self.flow_settings.show_doc(tab.doc)
        self.preview.leave_output()
        self.log.kept_by = tab.doc.kept_by
        self._on_block_selected(tab, tab.selected)
        notes = tab.scene.selected_note_ids()
        if not tab.scene.selected_block_ids() and len(notes) == 1:
            self._on_note_selected(tab, notes[0])
        self._show_log(tab)
        self._refresh_history(tab)
        self._update_title()

    def _on_doc_changed(self, tab: FlowTab):
        self.tabs.setTabText(self.tabs.indexOf(tab), tab.doc.title + (" *" if tab.doc.dirty else ""))
        if tab.state_undo is not None:  # (Undo, Redo: the bar says which flow the tab holds)
            self._show_bar(tab)
        self._refresh_schedule(tab)
        self.flow_status.update_tab(tab)
        if tab is self.current:
            self._update_history_action()
            self.properties.on_doc_changed()
            self.parameters.on_doc_changed()
            self.flow_settings.refresh()
            self._update_title()

    def _update_title(self):
        tab = self.current
        self.setWindowTitle(f"Taskloom — {tab.doc.title}{' *' if tab.doc.dirty else ''}" if tab else "Taskloom")

    def _on_block_selected(self, tab: FlowTab, block_id, chosen=True):
        if tab is not self.current:
            return
        self.properties.show_block(tab.doc, block_id, tab.block_info)
        if block_id is not None and chosen:  # (an edit on Parameters or Flow stays on that tab)
            self.right_tabs.setCurrentWidget(self.properties)
        self.log.set_filter(block_id)
        if chosen or self.preview.block_id is not None:  # (an edit does not bring back what a new run emptied)
            self._preview_block(tab, block_id)
        if block_id != self.history_panel.block:
            self._refresh_history(tab)

    def _connect_history(self):
        """What a click, a double-click and a right-click on a run in Run history do, and Data preview's way back."""
        self.history_panel.look_at_run.connect(lambda run_id: self._look_at_run(self.current, run_id))
        self.preview.leave_run.connect(lambda: self._look_at_run(self.current, None))
        self.history_panel.open_run.connect(self.show_history_run)
        self.history_panel.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.history_panel.table.customContextMenuRequested.connect(self._run_menu)

    def _look_at_run(self, tab: FlowTab, run_id: int | None):
        """Data preview shows what the flow's blocks gave in run `run_id`, whatever the canvas shows, until a new run
        begins or you leave it (None)."""
        tab.looked_at = None if run_id == tab.result_run(tab.selected) else run_id
        self._preview_block(tab, tab.selected)

    def _preview_block(self, tab: FlowTab, block_id: str | None):
        """Data preview: the block's outputs as the canvas shows them, or in the run you look at (_look_at_run); None:
        nothing."""
        html = (tab.doc.blocks.get(block_id) or {}).get("type") in GIVE_HTML
        if block_id is None or tab.looked_at in (None, tab.result_run(block_id)):
            self.preview.show_outputs(block_id, tab.block_info.get(block_id), block_id in tab.scene.old, html=html)
            return
        with closing(self._history()) as history:
            if history.run(tab.looked_at) is None:  # (removed since, as Keep runs does: as Back to the latest)
                tab.looked_at = None
                self._preview_block(tab, block_id)
                return
            label, kept_by = history.label(tab.looked_at), tab.doc.kept_by(block_id)
            info = next(({**info, "run_id": tab.looked_at, "block": then}
                         for then, info in history.blocks(tab.looked_at).items() if info["id"] == kept_by), None)
        self.preview.show_outputs(block_id, self._needs_you(info) if info else {"status": "did not run"}, earlier=label,
                                  back=f"Back to the {'latest' if tab.following_latest else 'run on the canvas'}",
                                  html=html)

    def _on_block_clicked(self, tab: FlowTab, block_id: str):
        """A click on the block that is already the selected one (the selection does not change): its outputs in
        Data preview again when a Log message is there, or a new run emptied it; nothing else, and nothing when its
        outputs are there."""
        if tab is self.current and self.preview.block_id is None:
            self._preview_block(tab, block_id)

    def _show_message(self, entry: dict):
        """"show all" under a long message in the Log: the whole message in Data preview, brought to the front."""
        self.preview.show_message(entry)
        self.bottom_tabs.setCurrentWidget(self.preview)

    # --- copy and paste -------------------------------------------------------------

    def copy_blocks(self):
        """The selected blocks (with the connections between them) and texts, onto the clipboard."""
        tab = self.current
        ids = tab.scene.selected_block_ids() if tab else []
        ids += [b for i in list(ids) for b in tab.doc.within(i) if b not in ids]  # a Loop with the blocks inside it
        notes = tab.scene.selected_note_ids() if tab else []
        if not ids and not notes:
            return
        edges = [t for t in tab.doc.data["edges"] if any(t.startswith(f"{i}.") for i in ids)]
        flow = deepcopy(tab.doc.data)
        keep_source_names(flow, tab.doc.registry)  # each copy takes the names its inputs have, stored or not
        local = flow.get("local_blocks") if isinstance(flow.get("local_blocks"), dict) else {}
        defined = {n: d for n, d in local.items() if any(flow["blocks"][i].get("type") == f"{LOCAL}{n}" for i in ids)}
        data = {CLIPBOARD_KEY: {i: flow["blocks"][i] for i in ids}, "edges": edges,
                "notes": {n: tab.doc.notes[n] for n in notes},
                **({"local_blocks": defined} if defined else {})}  # (the Local blocks copied blocks are copies of)
        QApplication.clipboard().setText(yaml.safe_dump(data, sort_keys=False))

    def paste_blocks(self, at=None):
        """The copied blocks, texts, shapes, in their layout and selected, with their top-left corner at `at` (the spot
        right-clicked), else at the mouse pointer on the canvas, else in the middle of the visible canvas (moved right
        and down while one would be hidden: FlowView.paste_corner; then the canvas scrolls to show them). Copies of
        Local blocks come with their definitions; the status bar names one kept under another name."""
        tab = self.current
        if tab is None:
            return
        try:
            data = yaml.safe_load(QApplication.clipboard().text())
        except yaml.YAMLError:
            return
        if not (isinstance(data, dict) and isinstance(data.get(CLIPBOARD_KEY), dict)):
            return
        notes, told = data.get("notes") if isinstance(data.get("notes"), dict) else {}, []
        if notes and not tab.doc.takes_notes:
            notes, told = {}, tab.doc.wrong_notes()
        if data[CLIPBOARD_KEY] or notes:
            at, for_text = tab.view.paste_corner(data[CLIPBOARD_KEY], notes, at)
            local = data.get("local_blocks") if isinstance(data.get("local_blocks"), dict) else {}
            new_ids, new_notes, kept_as = tab.doc.paste_blocks(data[CLIPBOARD_KEY], data.get("edges") or [], notes,
                                                               at.x(), at.y(), local)
            if kept_as:
                told.insert(0, "; ".join(
                    f"The pasted Local block {old} is kept as {new}" for old, new in kept_as.items()) +
                    ": this flow or the blocks tree has another block of that name.")
            tab.scene.clearSelection()
            for block_id in new_ids:
                tab.scene.nodes[block_id].setSelected(True)
            for note_id in new_notes:
                tab.scene.note_items[note_id].setSelected(True)
            if for_text:  # (moved off a block or a text, it may have left the view: the canvas follows it)
                group = QRectF()
                for item in tab.scene.selectedItems():
                    group |= item.sceneBoundingRect()
                tab.view.ensureVisible(group, 10, 10)
        if told:
            self.statusBar().showMessage("  ".join(told), 30000)

    # --- running --------------------------------------------------------------------

    def _finish_editing(self, tab: FlowTab):
        """Before saving, running, closing or leaving a flow: what you are typing (a field of Properties, Parameters or
        Flow settings, a text on the canvas) goes into it first. Why a value is refused, which its panel says in red
        until it is drawn again or shows another flow, the status bar says too."""
        field = QApplication.focusWidget()
        panel = next((p for p in (self.properties, self.parameters, self.flow_settings)
                      if p.doc is tab.doc and p.isAncestorOf(field)), None)
        if panel is not None:
            panel.refused = ""
            field.clearFocus()  # (a field saves when it loses focus)
            if panel is not self.properties and field.isVisible():  # (Properties builds its fields again)
                field.setFocus()  # you go on typing in it
            if panel.refused:
                self._tell_refused(f"{tab.doc.title}: not changed: {panel.refused}")
        tab.scene.commit_editing()

    def _tell_refused(self, told: str):
        """In the status bar, once the save, the run or the other flow is there: beside what that says in it itself."""
        bar, before = self.statusBar(), self.statusBar().currentMessage()

        def tell():
            now = bar.currentMessage()
            bar.showMessage(told if now == before else f"{now}  {told}", 30000)

        QTimer.singleShot(0, self, tell)

    def _ready_to_run(self, tab: FlowTab, run: dict | None = None, check: bool = True):
        """Save and validate: for the run `run` says (engine.run_part's trigger, only or run_from), or the flow as a
        whole (None, as Validate does); not `check`: only save and load it. A flow brought back as it was at a run
        (Load run state) is saved over its file only once you say so. Returns the loaded flow or None."""
        self._finish_editing(tab)
        back = tab.brought_back
        if back and tab.doc.in_effect(back[1]) and tab.doc.dirty and QMessageBox.question(
                self, "Save the flow as it was?",
                f"This tab holds the flow as it was at {back[0]}, brought back from its Git history and not "
                f"saved. It is saved before it runs: over {tab.doc.path.name}, in place of the flow that file holds "
                "now. Save it?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return None
        if tab.doc.dirty or tab.doc.path is None:
            if not self.save(tab):
                return None
        try:
            flow = load_flow(tab.doc.path)
            part = None if run is None else run_part(flow, tab.doc.registry, **run)
            errors, warnings = validate(flow, self.registry, self.home, part) if check else ([], [])
        except (FlowError, ValueError) as e:
            errors, warnings, flow = getattr(e, "errors", [str(e)]), [], None
        now = dt.datetime.now().isoformat(timespec="milliseconds")
        # A run says its warnings itself, once: here Validate's, and those beside the errors that stop a run.
        for level, messages in (("WARNING", warnings if errors or run is None else []), ("ERROR", errors)):
            for message in messages:
                self._log(tab, {"ts": now, "level": level, "message": message})
        if errors:
            self.bottom_tabs.setCurrentWidget(self.log)
            self.statusBar().clearMessage()  # (an earlier Validate's "no problems found" would stay under the box)
            QMessageBox.warning(self, "The flow has problems", "\n".join(errors[:12]))
            return None
        return flow

    def validate(self, tab: FlowTab | None):
        if tab is not None and self._ready_to_run(tab):
            self.statusBar().showMessage(f"{tab.doc.title}: no problems found", 5000)

    def run_flow(self, tab: FlowTab | None, start: str | None = None):
        """Run the flow: from its Manual Start (with several, the one you choose or all of them; all of its start
        blocks if it has none), or from the start block `start` (e.g. right-click a Schedule block: as if its time
        had come)."""
        if tab is None:
            return
        if start is None and not upgrade.start_blocks(tab.doc.data, tab.doc.registry):
            # A flow starts from a start block: offer the one that runs it as before (every block).
            if not dialogs.offer_manual_start(self, tab.doc.title):
                return
            tab.doc.add_manual_start(tab.doc.registry)
        flow = self._ready_to_run(tab, check=False)
        if flow is None:
            return
        manual = [b for b, spec in flow.blocks.items() if spec.type == "trigger.manual"]
        # Checked for what it runs: with several Manual Starts, once the one it starts from is chosen.
        if not (start is None and len(manual) > 1) and self._ready_to_run(tab, {"trigger": start}) is None:
            return
        if start is None and (len(manual) > 1 or self.settings.value("ask_before_run_now", "yes") != "no"):
            # Several Manual Starts: which one to start, asked whatever "Don't ask me again" said, remembered per flow.
            chosen_key = _flow_key("run_now", tab.doc.path)
            which = {"starts": manual, "chosen": self.settings.value(chosen_key)} if len(manual) > 1 else {}
            go, never = dialogs.confirm_run_now(self, flow.name, self._run_now_says(flow, tab.doc.registry), **which)
            if never:
                self.settings.setValue("ask_before_run_now", "no")
            if not go:
                return
            if which:
                start = None if go is True else go  # (None: all of them)
                self.settings.setValue(chosen_key, start or "")
                if self._ready_to_run(tab, {"trigger": start}) is None:
                    return
        extra = ["--trigger", start] if start else []
        overrides = {}
        if flow.params:
            _, funcs = run_clock(flow, self.home)
            try:
                computed = P.resolve(flow.params, {}, funcs)
            except ValueError as e:
                QMessageBox.warning(self, "Parameters", str(e))
                return
            dialog = RunDialog(flow.name, flow.params, computed, self)
            dialog.typing_of = tab.doc
            for edit, number in zip(dialog.edits.values(), tab.doc.numbers(None, "params", len(dialog.edits))):
                edit.typing_of = number
            if not dialogs.answered(dialog):
                return
            overrides = dialog.overrides()
        if tab.running:
            key = f"overlap/{tab.doc.path}"
            choice = self.settings.value(key)
            if choice is None:
                current = next(r for r in reversed(tab.runs) if r.running)
                detail = f"Run #{current.run_id} has not finished yet." if current.run_id else "It has just started."
                dialog = OverlapDialog(flow.name, detail, self)
                if not dialogs.answered(dialog):
                    return
                choice = dialog.choice
                if dialog.remember.isChecked():
                    self.settings.setValue(key, choice)
            if choice == OverlapDialog.SKIP:
                return
            if choice == OverlapDialog.QUEUE:
                tab.queued.append((overrides, extra))
                self.statusBar().showMessage("Queued: it starts when the current run finishes", 5000)
                return
        self.start_run(tab, overrides, extra)

    def _run_now_says(self, flow, registry) -> str:
        """What Run now runs in this flow (`registry`: its block types)."""
        starts = [b for b, spec in flow.blocks.items()
                  if (cls := registry.get(spec.type)) is not None and cls.is_trigger]
        manual = [b for b in starts if flow.blocks[b].type == "trigger.manual"]
        if len(manual) > 1:
            return (f"It has several Manual Start blocks ({', '.join(manual)}): choose the one to run it from. The "
                    "blocks connected after it run; the others do not. All of them runs from each.")
        if manual:
            return (f"It runs from its Manual Start block {manual[0]}: the blocks connected after it run; blocks "
                    "connected to no start block do not. To run from one start block only, right-click it.")
        if len(starts) == 1:
            return (f"It has no Manual Start block, so it starts from its Schedule block {starts[0]}, as if its "
                    "time had come.")
        return (f"It has no Manual Start block, so it starts from each of its Schedule blocks "
                f"({', '.join(starts)}) at once, as if their times had come. To start from one of them only, "
                "right-click it.")

    def start_run(self, tab: FlowTab, overrides: dict, extra_args=(), rerun: bool = False) -> RunProcess:
        """Start a run of the flow. Only the blocks it takes part in are cleared (when it starts, it says
        which; one refused before it starts clears none); the others keep the results they show. `rerun`: it
        runs one block again (or a block and what follows it)."""
        run = RunProcess(str(tab.doc.path), overrides, self.home, self, extra_args)
        run.event.connect(lambda e, t=tab, r=run: self._on_event(t, r, e))
        run.output.connect(lambda level, line, t=tab, r=run: self._on_output(t, r, level, line))
        run.finished.connect(lambda status, t=tab, r=run: self._on_finished(t, r, status))
        tab.runs.append(run)
        if not rerun:  # a full run ends a loaded state (a re-run from it becomes it: see run_started)
            self._set_state(tab, None)
        if not tab.following_latest and tab.state_run is None:  # an older run was on the canvas: each block's latest
            self._show_results(tab)  # result again
        self._end_waits(tab)  # (the run on screen until now, if it is still going)
        tab.shown_run, tab.run_blocks = run, []
        if not rerun and tab is self.current:
            self.bottom_tabs.setCurrentWidget(self.log)
        run.start()
        self.flow_status.update_tab(tab)
        return run

    def _clear_blocks(self, tab: FlowTab, blocks):
        for block in blocks:
            tab.block_info.pop(block, None)
            tab.scene.set_status(block, None)
            tab.scene.set_values(block, {})
        if tab is self.current and self.preview.block_id in blocks:  # (Data preview shows what the canvas does)
            self._preview_block(tab, self.preview.block_id)

    def _run_label(self, run_id: int) -> str:
        history = self._history()
        try:
            return history.label(run_id)
        finally:
            history.close()

    def inputs_run(self, tab: FlowTab, block_id: str) -> int | None:
        """The run whose inputs "with the same inputs" gives a block, and "with inputs I choose…" is filled in with.
        None when neither the block nor a block connected directly into it shows a result: there is nothing to take
        its inputs from (a result further back does not change that). Otherwise it starts from the newest run among
        the results that the block and the blocks before it (at any distance along the connections) show: a full
        run that ended before reaching the block is seen so, where the block still shows the run before. From
        there, the newest run that carries on from that run, directly or through other re-runs (so what a block
        before it made when it ran again is seen), whose files still exist; none: that run itself. With none of
        those runs' files left, the same from the next newest of the runs shown. Not the flow's newest run: a run
        none of these blocks took part in holds nothing of theirs. While the canvas shows a run you opened from
        Run history, that run as it is; while a run's state is loaded, that run."""
        edges, before, todo = tab.doc.edges(), {block_id}, [block_id]
        if all(tab.result_run(b) is None for b in (block_id, *(src for src, _, dst, _ in edges if dst == block_id))):
            return None
        if tab.state_run is not None:  # a loaded run: its folder holds every block's result, carried over or not
            return tab.state_run
        while todo:
            block = todo.pop()
            for src in {src for src, _, dst, _ in edges if dst == block} - before:
                before.add(src)
                todo.append(src)
        runs = sorted({tab.result_run(block) for block in before} - {None}, reverse=True)
        if runs and tab.following_latest:
            history = self._history()
            try:
                for run_id in runs:
                    for newest in (*history.carried_on(run_id), run_id):
                        if (self.home.runs_dir / str(newest)).is_dir():
                            return newest
            finally:
                history.close()
        return runs[0] if runs else None  # (its files cleaned up: running with it says so)

    def _canvas_menu_for(self, tab: FlowTab, at) -> QMenu:
        menu = QMenu(self)
        self._canvas_items(menu, tab, at)
        return menu

    def _canvas_items(self, menu: QMenu, tab: FlowTab, at):
        menu.addAction("Add text here", lambda: self.add_text(tab, at))
        menu.addAction("Paste", lambda: self.paste_blocks(at))  # (the canvas right-clicked is the flow on screen)

    def add_text(self, tab: FlowTab | None, at=None):
        """Put a text (a title, a remark) on the canvas and select it, to write it in Properties."""
        if tab is None:
            return
        if at is None:
            at = tab.view.mapToScene(tab.view.viewport().rect().center())
        tab.scene.add_note_at(at)

    def _on_note_selected(self, tab: FlowTab, note_id: str, chosen=True):
        if tab is self.current:
            self.properties.show_note(tab.doc, note_id)
            if chosen:
                self.right_tabs.setCurrentWidget(self.properties)

    def _block_menu(self, tab: FlowTab, block_id: str, pos, hole: str = ""):
        menu = self._block_menu_for(tab, block_id, hole)
        if tab.doc.blocks[block_id].get("type") == LOOP:  # (its box is canvas too, for what is inside it)
            menu.addSeparator()
            self._canvas_items(menu, tab, tab.view.mapToScene(tab.view.viewport().mapFromGlobal(pos)))
        menu.exec(pos)

    def _block_menu_for(self, tab: FlowTab, block_id: str, hole: str = "") -> QMenu:
        """The block's menu; right-clicked on its input `hole`: first, that hole's typed value."""
        menu = QMenu(self)
        if hole:
            self._value_items(menu, tab, block_id, hole)
        cls = tab.doc.registry.get((tab.doc.blocks.get(block_id) or {}).get("type"))
        if cls is not None and cls.is_trigger:  # a start block: the flow starts from it (nothing to retry in it)
            label = ("Run the flow now, as if its time had come" if cls.type_id == "trigger.schedule"
                     else "Run the flow from here")
            menu.addAction(label, lambda: self.run_flow(tab, start=block_id))
            return menu
        if cls is not None and cls.type_id == SESSION:  # a box that does not run (its blocks run as anywhere)
            return menu
        sections = tab.doc.per_line(tab.doc.registry)
        around = [c for c in tab.doc.containers(block_id) if tab.doc.blocks[c].get("type") == LOOP]
        merger = per_line_of(sections, block_id)
        if around or merger:  # not offered yet: what to do instead, in each entry's tooltip
            menu.setToolTipsVisible(True)
            why = (f"{block_id} is inside the loop {around[-1]}: running a block inside a loop on its own is not "
                   f"offered yet. Right-click the loop {around[-1]} and choose Run from this block on: it runs again "
                   "the items that failed or did not run." if around else
                   f"{block_id} runs once per line of the Merger {merger} (each line as it finishes): running it on "
                   f"its own is not offered yet. Right-click the Merger {merger} and choose Run from this block on: it "
                   "runs again the lines' runs that failed or did not run.")
            for text in ("Run only this block, with the same inputs", "Run only this block, with inputs I choose…",
                         "Run from this block on, with the same inputs",
                         "Run from this block on, with inputs I choose…"):
                entry = menu.addAction(text)
                entry.setEnabled(False)
                entry.setToolTip(why)
        else:
            run_id = self.inputs_run(tab, block_id)
            shown = f" ({self._run_label(run_id)})" if run_id else ""
            rerun = menu.addAction(f"Run only this block, with the same inputs{shown}")
            rerun.setEnabled(run_id is not None and not tab.running)
            rerun.triggered.connect(lambda: self.rerun_block(tab, block_id))
            choose = menu.addAction("Run only this block, with inputs I choose…")
            choose.setEnabled(not tab.running)
            choose.triggered.connect(lambda: self.run_block_with_inputs(tab, block_id))
            onwards = menu.addAction(f"Run from this block on, with the same inputs{shown}")
            onwards.setToolTip("This block and every block after it; the blocks before it are not run again"
                               + ("; of its items, if some did not finish then, it asks whether to carry on with "
                                  "those or run all of them again" if cls is not None and cls.type_id == LOOP else
                                  "; of its lines' runs, only those that failed or did not run then"
                                  if block_id in sections else ""))
            onwards.setEnabled(run_id is not None and not tab.running)
            onwards.triggered.connect(lambda: self.rerun_block(tab, block_id, on=True))
            choose_on = menu.addAction("Run from this block on, with inputs I choose…")
            choose_on.setEnabled(not tab.running)
            choose_on.triggered.connect(lambda: self.run_block_with_inputs(tab, block_id, on=True))
        results = menu.addAction("Results of this block…")
        results.setToolTip("Its results in the earlier runs: when each run started, what started it, its values")
        results.setEnabled(tab.doc.path is not None)
        results.triggered.connect(lambda: self.show_block_results(tab, block_id))
        if cls is not None and cls.type_id == "logic.python":
            menu.addAction("Create reusable block…", lambda: self.create_reusable_block(tab, block_id))
        if cls is not None and tab.doc.local_name(block_id) is not None:
            menu.addAction("Promote to global reusable block…", lambda: self.promote_local_block(tab, block_id))
        if cls is not None and cls.type_id == API_REQUEST:
            menu.addAction("Copy as cURL", lambda: self.copy_as_curl(tab, block_id))
        return menu

    def _value_items(self, menu: QMenu, tab: FlowTab, block_id: str, hole: str):
        """Set value… (the box beside the hole; greyed out, its tooltip says why, where the hole offers none) and,
        while it has one, Clear value. Each acts once the menu and the right-click are over (it draws the canvas
        again)."""
        why = why_no_value(tab.doc, tab.doc.registry, block_id, hole)
        menu.setToolTipsVisible(True)
        set_value = menu.addAction("Set value…", lambda: QTimer.singleShot(
            0, lambda: tab.view.open_value_box(block_id, hole)))
        set_value.setEnabled(why is None)
        set_value.setToolTip(why or "A value of its own for this input, as if a line brought it")
        if hole in (tab.doc.blocks[block_id].get("inputs") or {}):
            menu.addAction("Clear value", lambda: QTimer.singleShot(
                0, lambda: block_id in tab.doc.blocks and tab.doc.set_block_value(block_id, hole, None, "inputs")))
        menu.addSeparator()

    def copy_as_curl(self, tab: FlowTab, block_id: str):
        """Copy an API Request's request as a curl command (bash), as it would send it now: its placeholders filled in
        with the flow's parameters, its connection's base URL, auth and headers, each stored secret shown as <hidden:
        secret NAME>."""
        self._finish_editing(tab)
        try:
            flow = flow_from_data(deepcopy(tab.doc.data), tab.doc.path or Path("flow.yaml"))
            spec, cls = flow.blocks[block_id], tab.doc.registry.get(API_REQUEST)
            _, funcs = run_clock(flow, self.home)
            connected = {e.dst_port for e in flow.edges if e.dst == block_id}
            config = _filled(cls, block_config(cls, spec), P.resolve(flow.params, {}, funcs), {}, set(), connected,
                             hidden)
            connected |= set(spec.inputs)  # (a typed body: it comes from the body input too)
            command = curl_command(config, api_connection(self.home, config["connection"]), "body" in connected)
        except (FlowError, Failed, ValueError) as e:
            QMessageBox.warning(self, "Copy as cURL", f"{block_id} cannot be copied as a curl command: {e}")
            return
        QApplication.clipboard().setText(command)
        self.statusBar().showMessage(f"Copied {block_id} as a curl command, its secrets hidden"
                                     + (" (without its body: it comes from the body input)" if "body" in connected
                                        else ""), 10000)

    def create_reusable_block(self, tab: FlowTab, block_id: str):
        """Save a Python Code block as a block of your own, as you choose: Global, a file in your blocks folder that runs
        its code, listed at once under User Created in the blocks tree, for every open flow (the block itself stays as
        it is); or Local, its definition kept in the flow file (not in the tree), the block itself its first copy."""
        self._finish_editing(tab)
        spec = tab.doc.blocks[block_id]
        cls = tab.doc.registry.get(spec["type"])
        config = dict(spec.get("config") or {})
        try:  # its inputs, outputs, code and Run in my Python environment, the defaults for those it leaves out
            python_code = block_config(cls, BlockSpec(id=block_id, type=cls.type_id, config=config))
        except ValueError as e:
            QMessageBox.warning(self, "Create reusable block", f"{block_id} cannot be saved as a block yet: {e}")
            return
        dialog = dialogs.ReusableBlockDialog(lambda title: self._reusable_name_problem(title, tab.doc.registry), self,
                                             block=block_id, flow=tab.doc.title)
        dialog.typing_of = tab.doc
        if not dialogs.answered(dialog):
            return
        title, what, expects = (dialog.name.text().strip(), dialog.what.toPlainText().strip(),
                                dialog.expects.toPlainText().strip())
        if dialog.local.isChecked():
            tab.doc.make_local(block_id, reusable_name(title),
                               {"title": title, "description": what, "inputs_help": expects, **python_code})
            self.statusBar().showMessage(f"{block_id} is the first copy of the Local block {title}, kept in this flow's "
                                         "file: Copy and Paste it to make more", 15000)
            return
        path = write_reusable_block(self.home.blocks_dir, title, what, expects, python_code)
        self._add_block_file(path)
        self.statusBar().showMessage(f"{title} saved in {path}: it is under User Created in the blocks tree", 15000)

    def _add_block_file(self, path: Path):
        """A block file just written in your blocks folder: its blocks in the registry the open flows use, the blocks
        tree, Contents and the User Created page."""
        self.registry.add_file(path)
        self.palette_panel.show_blocks(self.registry)
        self.docs.browser.rebuild()

    def promote_local_block(self, tab: FlowTab, block_id: str):
        """Promote to global reusable block…: once you say yes (undo cannot remove the file it writes), the Local block
        the block is a copy of is saved as a block of your own (a file in your blocks folder, in the blocks tree), named
        with its title or, when that is taken, the name you give; every copy in the flow then uses it, and the flow
        file no longer holds the definition, in one step."""
        self._finish_editing(tab)
        name = tab.doc.local_name(block_id)
        cls = tab.doc.registry.get(f"{LOCAL}{name}")
        copies = len(tab.doc.copies(name))
        if QMessageBox.question(
                self, "Promote to global reusable block",
                f"Save the Local block {cls.title} as a global reusable block: a file in your blocks folder "
                f"({self.home.blocks_dir}), under User Created in the blocks tree, for every flow. The "
                f"{copies} {'copy' if copies == 1 else 'copies'} in this flow then use it, and the flow file no longer "
                "holds its definition.\n\nUndo cannot remove the global block's file: Undo makes them Local again, "
                "the file stays, and the flow does not run (a Local and a Global block cannot have the same name) "
                "until you Redo, or delete the global block (Delete block… in the blocks tree).",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        title, what, expects = cls.title, cls.description, cls.inputs_help

        def problem(wanted: str) -> str:
            return self._reusable_name_problem(wanted, tab.doc.registry, own=cls.type_id)

        if problem(title):
            dialog = dialogs.ReusableBlockDialog(problem, self, taken=(title, what, expects))
            dialog.typing_of = tab.doc
            if not dialogs.answered(dialog):
                return
            title, what, expects = (dialog.name.text().strip(), dialog.what.toPlainText().strip(),
                                    dialog.expects.toPlainText().strip())
        path = write_reusable_block(self.home.blocks_dir, title, what, expects, cls.python_code)
        self._add_block_file(path)
        tab.doc.promote(name, f"user.{reusable_name(title)}")
        self.statusBar().showMessage(f"{title} saved in {path}: it is under User Created in the blocks tree, and the "
                                     "copies in this flow use it", 15000)

    def _reusable_name_problem(self, title: str, registry, own: str = "") -> str:
        """Why a new reusable block, Global or Local, cannot be called `title` ("": it can). Each block in the tree
        and each Local block of the flow (`registry`: its block types; but `own`, the Local block promoted) has its own
        title and type, and no file in your blocks folder is written over."""
        name = reusable_name(title)
        if not name:
            return "Give it a name, with letters or digits."
        for type_id, cls in registry.blocks.items():
            if type_id == own:
                continue
            if title in (cls.title, type_id):
                return f"There is already a block called {title}: choose another name."
            if type_id in (f"user.{name}", f"{LOCAL}{name}"):
                return f"Its name would be {name}, which {cls.title} ({type_id}) already has: choose another name."
        if f"{LOCAL}{name}" in registry.problems and f"{LOCAL}{name}" != own:
            return f"This flow already has a Local block {name}: choose another name."
        if (self.home.blocks_dir / f"{name}.py").exists():
            return f"{name}.py is already in your blocks folder ({self.home.blocks_dir}): choose another name."
        return ""

    def _user_block_file(self, item) -> Path | None:
        """The file of the User Created block on that row of the Blocks list (None: a built-in block, a group…)."""
        source = item and self.registry.sources.get(item.data(0, Qt.UserRole))
        return None if source in (None, "built-in", "plugin", "local") else Path(source)

    def _blocks_list_menu(self, pos):
        """The Blocks list's menu for the User Created block you right-clicked: Delete block…"""
        tree = self.palette_panel.tree
        item = tree.itemAt(pos)
        if self._user_block_file(item) is None:
            return
        menu = QMenu(self)
        menu.addAction("Delete block…", lambda: self.delete_user_block(item))
        menu.exec(tree.viewport().mapToGlobal(pos))

    def delete_user_block(self, item):
        """Delete the file of the User Created block on that row of the Blocks list, once you say yes. Its blocks
        (all those the file defines) are gone at once from the Blocks list, the documentation and the hover help;
        open flows show their blocks of those types as unknown blocks."""
        path = self._user_block_file(item)
        if path is None:
            return
        type_id = item.data(0, Qt.UserRole)
        titles = {t: self.registry.blocks[t].title or t for t, source in self.registry.sources.items()
                  if source == str(path)}
        title, others = titles[type_id], sorted(name for t, name in titles.items() if t != type_id)
        it, it_is = ("them", "they are") if others else ("it", "it is")
        text = f"Delete the block {title}? Its file will be deleted:\n{path}"
        if others:
            text += f"\n\nThat file also defines {', '.join(others)}, deleted with it."
        used = [f"{tab.doc.title}: {block}" for tab in self.tabs_list() for block, spec in tab.doc.blocks.items()
                if spec.get("type") in titles]
        if used:
            text += (f"\n\nThese blocks of open flows use {it}; they will show as unknown blocks until {it_is} made "
                     "again:\n" + "\n".join(used))
        else:
            text += f"\n\nNo open flow uses {it}."
        if QMessageBox.question(self, "Delete block", text, QMessageBox.Yes | QMessageBox.Cancel,
                                QMessageBox.Cancel) != QMessageBox.Yes:
            return
        try:
            path.unlink()
        except OSError as e:
            QMessageBox.warning(self, "Delete block", f"{path} could not be deleted: {e.strerror or e}. Nothing was "
                                                      "changed.")
            return
        self.registry.remove_file(path)  # (the registry the open flows use: their own follow, FlowDocument.registry)
        self.palette_panel.show_blocks(self.registry)
        self.docs.browser.rebuild()  # in Contents and on its page
        for tab in self.tabs_list():
            tab.scene.rebuild()
        self.statusBar().showMessage(f"{title} deleted, with its file {path}", 15000)

    def show_block_results(self, tab: FlowTab, block_id: str):
        """A block's results in the runs it took part in; one of those runs can be put on the canvas."""
        history = self._history()
        try:
            results = history.block_results(str(tab.doc.path), tab.doc.kept_by(block_id))
        finally:
            history.close()
        dialog = dialogs.BlockResultsDialog(block_id, results, self)
        if dialogs.answered(dialog) and dialog.run_id is not None:
            self.show_history_run(dialog.run_id, tab)

    def rerun_block(self, tab: FlowTab, block_id: str, on: bool = False):
        """Run one block again (`on`: and every block after it), with the inputs it got in the newest run among the
        results of the block and the blocks before it, or the newest re-run that carries on from that run (e.g. after
        fixing it, or a block before it; see inputs_run); the blocks before it do not run."""
        run_id = self.inputs_run(tab, block_id)
        if run_id is None:
            QMessageBox.information(self, "Run the flow first", "Neither this block nor the blocks connected into it "
                                    "show a result to take the inputs from.")
            return
        if tab.running:
            QMessageBox.information(self, "A run is going", "Wait for it to finish, or stop it, first.")
            return
        if tab.state_run is not None and not (self.home.runs_dir / str(tab.state_run)).is_dir():
            self._refuse(tab, block_id, f"{block_id} was not run: the files of the loaded run #{tab.state_run} were "
                         "cleaned up (Keep runs, keep_runs_for). Leave it and run the whole flow instead.")
            return
        flow = self._ready_to_run(tab, {"run_from" if on else "only": block_id})  # saves your fix and checks the flow
        if flow is None:
            return
        items = self._which_items(tab, flow, block_id, run_id) if on else []
        again = None if items is None else self._repeat_question(tab, flow, block_id, on, run_id, items)
        if again is None:
            return
        self.start_run(tab, {}, ["--from" if on else "--only", block_id, "--inputs-from", str(run_id), *items,
                                 *again], rerun=True)

    def _which_items(self, tab: FlowTab, flow, block_id: str, run_id: int) -> list[str] | None:
        """Running from a Loop on (RL-17): when some of its items did not finish in run `run_id`, it asks whether to
        carry on, running only those, each from the block where it stopped ([]), or to run all again (--all-items);
        None: Cancel. When every item finished, all of them run again, unasked. Any other block: []."""
        if flow.blocks[block_id].type != LOOP:
            return []
        left = unfinished_items(run_folder(self.home, run_id, tab.doc.result_ids()), block_id)
        if left is None:
            return ["--all-items"]
        n = left["needs_you"]
        needs = f", {n} {'needs' if n == 1 else 'need'} you" if n else ""
        older = carries_on_older(flow, tab.doc.registry, self.home, run_id, block_id)
        box = QMessageBox(QMessageBox.Question, f"Run from {block_id} on",
                          f"{block_id} did not finish all its items in run #{run_id}: {left['done']} of "
                          f"{left['total']} done, {left['failed']} failed{needs}, {left['stopped']} stopped, "
                          f"{left['not_run']} not run."
                          + (f" {older}. Run all again makes them with the new." if older else ""), parent=self)
        box.setInformativeText("Carry on runs only the items that did not finish, each from the block where it "
                               "stopped. Run all again runs every item from the start.")
        carry = box.addButton("Carry on", QMessageBox.AcceptRole)
        again = box.addButton("Run all again", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(carry)
        box.exec()
        return {carry: [], again: ["--all-items"]}.get(box.clickedButton())

    def _repeat_question(self, tab: FlowTab, flow, block_id: str, on: bool, run_id: int,
                         items: list[str]) -> list[str] | None:
        """Before a run by hand from run `run_id` (`on`: from `block_id` on, else only it; `items`: _which_items')
        that would do again what may already have happened there (RL-15): one question naming each, with what and
        when. Yes: --repeat, No: --no-repeat (they are left needing you, the rest runs), Cancel: None (nothing runs).
        Nothing to do again: [], unasked."""
        found = may_repeat(flow, tab.doc.registry, run_folder(self.home, run_id, tab.doc.result_ids()),
                           only=None if on else block_id, run_from=block_id if on else None,
                           all_items="--all-items" in items)
        if not found:
            return []
        lines = []
        for entry in found:
            place, _, block = _where(flow, entry).rpartition(", ")  # ("item 3", "send"), or ("", "send")
            lines.append(f"{place[:1].upper()}{place[1:]} ({block})" if place else block)
            lines[-1] += f": {entry['what']} at {dt.datetime.fromisoformat(entry['at']):%H:%M} (run #{run_id})."
        verbs = {entry["verb"] for entry in found}
        verb = verbs.pop() if len(verbs) == 1 else "Run"
        it = "it" if len(found) == 1 else "them"
        box = QMessageBox(QMessageBox.Question, "May already have happened", lines[0] if len(found) == 1 else
                          "\n".join([f"These may already have happened in run #{run_id}:", *lines]), parent=self)
        box.setInformativeText(f'{verb} {it} again? Yes does {it} again; No leaves {it} as "needs you" and runs the '
                               "rest; Cancel runs nothing.")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        return {box.button(QMessageBox.Yes): ["--repeat"],
                box.button(QMessageBox.No): ["--no-repeat"]}.get(box.clickedButton())

    def run_block_with_inputs(self, tab: FlowTab, block_id: str, on: bool = False):
        """Run one block (`on`: and the blocks after it) with input values you type for it (filled in with what
        reached it in the newest run among the results of the block and the blocks before it, or the newest re-run
        that carries on from that run: see inputs_run)."""
        if tab.running:
            QMessageBox.information(self, "A run is going", "Wait for it to finish, or stop it, first.")
            return
        flow = self._ready_to_run(tab, {"run_from" if on else "only": block_id})
        if flow is None:
            return
        names = [name for name in input_ports(flow, tab.doc.registry, block_id)  # (a Loop's result: from inside it)
                 if name != AFTER and not (name == RESULT and flow.blocks[block_id].type == LOOP)]
        run_id = self.inputs_run(tab, block_id)
        values, missing, typed = {}, {}, {}
        if run_id is not None:
            try:
                values, missing, typed = block_inputs(flow, tab.doc.registry, self.home, block_id, run_id)
            except Exception:  # e.g. that run's files were cleaned up: start from nothing
                run_id = None
        for hole, t in flow.blocks[block_id].inputs.items():  # its typed values, as they are now
            values[hole] = P.coerce(t["type"], t["value"])  # (Validate has checked them)
            missing.pop(hole, None)
            typed.pop(hole, None)
        dialog = dialogs.ChooseInputsDialog(block_id, names, values, missing,
                                            self._run_label(run_id) if run_id is not None else None, self, typed)
        dialog.typing_of = tab.doc, tab.doc.kept_by(block_id)
        for hole, field in dialog.fields.items():
            field.typing_of = tab.doc.input_number(block_id, hole)
        if not dialogs.answered(dialog):
            return
        args = ["--from" if on else "--only", block_id]
        # Start from that run (the rest of the flow's results carry over), unless that run has
        # nothing for a block without inputs: running it as it was then would be refused.
        if run_id is not None and (names or not missing):
            again = self._repeat_question(tab, flow, block_id, on, run_id, [])
            if again is None:
                return
            args += ["--inputs-from", str(run_id), *again]
        for name, text in dialog.given().items():
            args += ["--input", f"{name}={text}"]
        self.start_run(tab, {}, args, rerun=True)

    def stop(self, tab: FlowTab | None):
        if tab is None:
            return
        tab.queued.clear()
        for run in tab.runs:
            if run.running:
                run.stop()
        self.statusBar().showMessage("Stopping…", 3000)

    def _log(self, tab: FlowTab, entry: dict, run: RunProcess | None = None):
        """A line of `run`, or (None, or it did not start) of the editor on the flow as it is now: that line notes when
        it was said, as _said_since reads it."""
        if entry.get("run_id") is None:
            entry = {**entry, "said": (len(tab.runs), self._newest_run())}
        entry = with_ids(entry, run.ids if run is not None and run.run_id is not None else
                         {block: kept_by for block, kept_by in tab.doc.result_ids().items() if kept_by != block})
        tab.entries.append(entry)
        if tab.opened is not None:
            if entry.get("run_id") is not None:
                return
            tab.opened.append(entry)  # (of no run: the answer to what you just did, also under a run you opened)
        if tab is self.current:
            self.log.append(entry)

    def _refuse(self, tab: FlowTab, block_id: str, message: str):
        """Why a block is not run again: a line of that block (or of the one the message is about), which is then the
        selected one, so that the line is on screen whichever block's lines the Log showed."""
        named = sorted(self._blocks_named(message) & tab.doc.blocks.keys())
        self._log(tab, {"ts": dt.datetime.now().isoformat(), "level": "ERROR", "message": message,
                        **({"about": set(named)} if named else {"block": block_id})})
        block = tab.scene.nodes.get((named or [block_id])[0])
        if block is not None and not (block.isSelected() and len(tab.scene.selectedItems()) == 1):
            tab.scene.clearSelection()
            block.setSelected(True)
        if tab is self.current:
            self.bottom_tabs.setCurrentWidget(self.log)

    def _say_not_started(self, tab: FlowTab, why: str):
        """Why no run began: a line of no block, so no block stays selected (the Log would show its lines only)."""
        tab.scene.clearSelection()
        self._log(tab, {"ts": dt.datetime.now().isoformat(), "level": "ERROR", "message": why, "about": set()})
        if tab is self.current:
            self.bottom_tabs.setCurrentWidget(self.log)

    @staticmethod
    def _blocks_named(line: str) -> set[str]:
        """The blocks that a problem names, as `taskloom run` prints it (warning: …) or as it is."""
        return blocks_about(line.removeprefix("warning: "))

    def _on_output(self, tab, run, level, line):
        if not line.strip():
            return
        if level == "ERROR" and run.run_id is None and run.again and not line.startswith("warning: "):
            self._refuse(tab, run.again, line)
        else:
            self._log(tab, {"ts": dt.datetime.now().isoformat(), "run_id": run.run_id, "level": level, "message": line,
                            **({"about": self._blocks_named(line)} if level == "ERROR" else {})}, run)

    def _keep_latest(self, tab: FlowTab, show: bool = False):
        """As a run starts or ends, the tab's lines are again those of the runs going now, or else of the one that ended
        last (it said the last line), with what the editor said since they were started (_said_since). The Log is shown
        again if any left, or if `show`."""
        runs = {r.run_id: r for r in (*tab.runs, *tab.elsewhere.values()) if r.run_id is not None}
        last = max((e for e in tab.entries if e.get("run_id") in runs), key=lambda e: e["ts"], default=None)
        latest = [r for r in runs.values() if r.running] or ([runs[last["run_id"]]] if last else [])
        ids = {r.run_id for r in latest}
        kept = _latest([e for e in tab.entries if e.get("run_id") in ids
                        or e.get("run_id") is None and (not ids or any(_said_since(tab, e, i) for i in ids))])
        left, tab.entries = len(kept) < len(tab.entries), kept
        if tab is self.current and tab.opened is None and (
                show or left or len(_latest(self.log.entries)) < len(self.log.entries)):  # (with the earlier runs' too)
            self._show_log(tab)

    def _show_log(self, tab: FlowTab):
        """The Log, if the tab is the one in front: its latest run, below its earlier ones with Earlier runs too, or
        the run you opened from Run history."""
        if tab is not self.current:
            return
        if tab.opened is not None:
            self.log.set_entries(list(tab.opened), earlier=None)
            return
        older = ()
        if tab.earlier and tab.doc.path is not None and self.home.history_db.exists():
            above = {e.get("run_id") for e in tab.entries} | {  # (a run that has ended is among the earlier ones)
                run.run_id for run in (*tab.runs, *tab.elsewhere.values()) if run.running}
            room = MAX_LOG_CHARACTERS - sum(len(e["message"]) for e in tab.entries)
            older = earlier_lines(self._history, str(tab.doc.path), above, tab.cleared, room)
        self.log.set_entries(list(tab.entries), older, tab.earlier)

    def _choose_runs(self, earlier: bool):
        """The Log's switch: Latest run, or Earlier runs too."""
        tab = self.current
        if tab is not None:
            tab.opened, tab.earlier = None, earlier
            self._show_log(tab)

    def _clear_log(self):
        """Clear log: empty the Log of this flow, until you open the flow again; its runs stay in Run history."""
        tab = self.current
        if tab is not None:
            tab.entries, tab.opened, tab.cleared = [], None, Cleared()
            if self.home.history_db.exists():
                with closing(self._history()) as history:
                    tab.cleared = Cleared(*history.now())
            self._show_log(tab)

    def _on_event(self, tab: FlowTab, run: RunProcess, e: dict):
        kind = e.get("event")
        if kind == "ask":  # questions are answered whichever run is on screen
            self._ask(tab, run, e)
            return
        if kind == "ask_closed":  # the run no longer waits for the answer (its Log says why)
            self._close_question(run, e["ask_id"])
            return
        if kind == "run_started":  # the Log is on it, whichever run it showed
            tab.opened = None
            self._keep_latest(tab, show=True)
            self._run_begun(tab, e["run_id"])
        if (line := event_line(e)) is not None:
            self._log(tab, line, run)
        if kind == "log":  # (a line changes nothing on the canvas or the tab: many come at once)
            return
        block = tab.doc.block_kept_by(run.ids.get(e["block"], e["block"])) if e.get("block") else None
        if run is not tab.shown_run or block is not None and self._taken_since(tab, block, run.run_id):
            return
        if kind == "run_started":
            if tab.state_run is not None:  # a re-run from a loaded state becomes it (LS-2); the canvas stays on it
                self._set_state(tab, e["run_id"])
            else:
                tab.following_latest = True
            # The runs of the flow since the editor last looked (another line's, e.g. started by the scheduler as
            # you pressed Run now) are still to show, once they have finished.
            history = self._history()
            try:
                tab.going |= {r["id"] for r in history.runs(str(tab.doc.path), limit=20)
                              if (tab.seen_up_to or 0) < r["id"] < e["run_id"]}
            finally:
                history.close()
            self._mark_seen(tab, e["run_id"])
            tab.run_blocks, tab.item_runs = [ById(run.ids.get(b, b)) for b in e["blocks"]], ByBlock(tab.doc)
            # The blocks it takes part in; the others keep what they show.
            self._clear_blocks(tab, [tab.doc.block_kept_by(b.kept_by) for b in tab.run_blocks])
        elif kind == "block_started":
            if e.get("item"):  # (a block inside a Loop: it shows as running while any item runs it)
                tab.item_runs.setdefault(block, set()).add(e["item"])
            self._show_running(tab, block, e)
        elif kind == "waiting":
            if e["until"] is None:  # its wait ended (a retry may follow)
                self._end_waits(tab, [block])
            else:
                tab.waits[block] = dt.datetime.fromisoformat(e["until"])
                self._show_waits(tab)
        elif kind == "block_finished":
            running = tab.item_runs.get(block, set())
            running.discard(e.get("item"))
            if running:  # other items still run it
                self.flow_status.update_tab(tab)
                return
            self._end_waits(tab, [block])
            self._apply_block_result(tab, block, {**e, "finished": e["ts"]})
            self._mark_old(tab)
        elif kind == "progress":  # a Loop's items, a Merger's lines (set to each line as it finishes)
            tab.scene.set_progress(block, e["done"], e["of"], e["running"])
        self.flow_status.update_tab(tab)

    # --- the runs of an open flow that were started elsewhere (the scheduler service, a terminal) -------------------

    def _look_elsewhere(self, died=()):
        """What they did since the last look, from the run history: their lines come into the Log and their blocks'
        states onto the canvas, as for a run started here. After about LINES_AT_ONCE lines the window answers before the
        next are read. `died`: the runs just found to have died. Also one that began since the last look is followed to
        its end, as the blocks it did not reach show nothing of the runs before."""
        if not self.home.history_db.exists():
            return
        read, more = 0, False
        with closing(self._history()) as history:
            going = [*history.running(), *died]
            for tab in self.tabs_list():
                if more:
                    break
                self._join_runs(tab, going)
                for run in tab.elsewhere.values():
                    lines = run.look(history, tab.cleared, LINES_AT_ONCE)
                    tab.entries += lines
                    if lines and tab is self.current and tab.opened is None:
                        self.log.append(*lines)
                    if tab.following_latest:
                        self._show_blocks(tab, run)
                    read += len(lines)
                    more = more or run.more or read >= LINES_AT_ONCE
                self._leave_ended(tab)
        if more:
            QTimer.singleShot(0, self, self._look_elsewhere)

    def _join_runs(self, tab: FlowTab, going: list[dict]):
        """Follow the flow's runs among those `going` that were not started here: Latest run is on them."""
        starting = min((run.began for run in tab.runs if run.running and run.run_id is None), default=None)
        joined = [run for run in going if run["flow_path"] == str(tab.doc.path) and run["id"] not in tab.elsewhere
                  and all(run["id"] != own.run_id for own in tab.runs)
                  # (not one of yours that has not said its number yet)
                  and (starting is None or run["scheduled"] or run["started"] < starting)
                  and run["pid"] is not None]  # (from before runs recorded their process: it may never end)
        for run in joined:
            tab.elsewhere[run["id"]] = RunSoFar(run["id"], run["blocks"])
            if tab.following_latest:
                self._run_begun(tab, run["id"])
                self._show_blocks(tab, tab.elsewhere[run["id"]], afresh=True)
        if joined:
            show = tab.opened is not None and tab.following_latest
            tab.opened = None if show else tab.opened
            self._keep_latest(tab, show)
            self.flow_status.update_tab(tab)

    def _leave_ended(self, tab: FlowTab):
        """Of the runs followed, those that have ended: all they said and did is shown."""
        ended = [run_id for run_id, run in tab.elsewhere.items() if not run.running]
        if ended:
            self._keep_latest(tab)
        for run_id in ended:
            del tab.elsewhere[run_id]
            if tab.following_latest:
                tab.going.discard(run_id)
                self._mark_seen(tab, run_id)
        if ended:
            self.flow_status.update_tab(tab)

    def _show_blocks(self, tab: FlowTab, run: RunSoFar, afresh: bool = False):
        """The states of the blocks of a run started elsewhere, on the canvas; `afresh`: those it has not reached show
        nothing of the runs before."""
        if afresh:
            before = [block for block in map(tab.doc.block_kept_by, run.part)
                      if not self._taken_since(tab, block, run.run_id)]
            self._end_waits(tab, before)
            self._clear_blocks(tab, before)
        ended = False
        for then, info in run.blocks.items():
            block = tab.doc.block_kept_by(info["id"])
            if self._taken_since(tab, block, run.run_id):
                continue
            shown, result = tab.block_info.get(block) or {}, {**info, "run_id": run.run_id, "block": then}
            running, doing = info["status"] == "running", info.get("doing", {})
            if running:
                self._show_running(tab, block, {**result, "attempt": info["attempts"]})
            elif any(shown.get(k) != v for k, v in result.items() if k in ("run_id", "status", "finished")):
                self._apply_block_result(tab, block, result)
                ended = True
            if "progress" in doing:
                tab.scene.set_progress(block, *doing["progress"])
            if running and doing.get("until"):
                tab.waits[block] = dt.datetime.fromisoformat(doing["until"])
            else:
                self._end_waits(tab, [block])
        self._show_waits(tab)
        if ended:
            self._mark_old(tab)

    @staticmethod
    def _taken_since(tab: FlowTab, block: str | ById, run_id: int) -> bool:
        """Whether a newer run than `run_id` has taken the block: the canvas shows that run's state of it."""
        own, kept_by = tab.shown_run, tab.doc.kept_by(block)
        return ((tab.result_run(block) or 0) > run_id or own is not None and (own.run_id or 0) > run_id
                and ById(kept_by) in tab.run_blocks or any(other.run_id > run_id and kept_by in other.part
                                                           for other in tab.elsewhere.values()))

    def _show_running(self, tab: FlowTab, block: str | ById, info: dict):
        """A block runs now, as an event of its run says or its row in the history; info["block"]: what the run called
        it."""
        tab.block_info[block] = {"status": "running", "run_id": info["run_id"], "block": info["block"]}
        attempt = info["attempt"]
        tab.scene.set_status(block, "running", "running" if attempt == 1 else f"running · attempt {attempt}")

    def _apply_block_result(self, tab: FlowTab, block: str, info: dict):
        """Show a block's result in run info["run_id"] (an event of it, or its row in the history), made at
        info["finished"]; info["block"]: what the run called it."""
        info = self._needs_you(info)
        tab.block_info[block] = {"status": info.get("status"), "tables": info.get("tables") or {},
                                 "previews": info.get("previews") or {}, "error": info.get("error"),
                                 "run_id": info.get("run_id"), "finished": info.get("finished")}
        tab.scene.show_result(block, info)
        if tab is self.current and block == tab.selected:
            self._preview_block(tab, block)
        if tab is self.current:
            self.properties.show_results(tab.block_info)

    def _run_begun(self, tab: FlowTab, run_id: int):
        """Run `run_id` of the flow has started: if it is a new one, what the run before gave leaves Data preview."""
        if run_id > tab.begun_up_to:
            tab.begun_up_to, tab.looked_at = run_id, None
            if tab is self.current:
                self._preview_block(tab, None)

    def _needs_you(self, info: dict) -> dict:
        """A block's result `info` as it shows (RL-15): one that needs you, or one a crash ended while it (or an item
        of it) may already have done its work (kept on disk), "needs you", with what and when (needs_you: "<what> at
        09:02") as the first such outcome of it in its run says."""
        if info.get("status") != NEEDS_YOU and info.get("error") not in (CRASHED, DIED) or not info.get("run_id"):
            return info
        found = next((o for o in outcomes(self.home.runs_dir / str(info["run_id"]))
                      if o["outcome"] == failkind.MAY_HAVE and (o["group"] or o["block"]) == info["block"]), None)
        if found is None:
            return info
        return {**info, "status": NEEDS_YOU,
                "needs_you": f"{found['what']} at {dt.datetime.fromisoformat(found['at']):%H:%M}"}

    def _mark_old(self, tab: FlowTab):
        """Mark as old each result on the canvas made before a block before it ran again: a block before it, at any
        distance along the connections, shows a result of a newer run (of several, the first in the flow to show
        the newest run is named); or carried on from items made before that (_kept_older). Done whenever the results on
        the canvas change. None is old after a full run, nor while a run opened from Run history is shown: every result
        is that run's."""
        shown = {block: info["run_id"] for block, info in tab.block_info.items()
                 if info.get("run_id") and info.get("status") not in (None, "running")}
        after: dict[str, list[str]] = {}
        for src, _, dst, _ in tab.doc.edges():
            after.setdefault(src, []).append(dst)

        def reach(block: str, what, found: dict):  # `what`, for the blocks after it that nothing in `found` reached
            todo = [block]
            while todo:
                for dst in after.get(todo.pop(), ()):
                    if dst not in found:
                        found[dst] = what
                        todo.append(dst)

        # From each block that shows a result, the newest run first (of one run: in the flow's order), to the blocks
        # after it that none of those before reached: every connection is followed once.
        newest: dict[str, str] = {}  # block -> the block before it that shows the newest run
        for block in sorted((b for b in tab.doc.blocks if b in shown), key=lambda b: -shown[b]):
            reach(block, block, newest)
        old = {block: (by, shown[by]) for block, by in newest.items() if block in shown and shown[by] > shown[block]}
        kept, inside = self._kept_older(tab, shown, old)
        for group, what in list(kept.items()):
            reach(group, what, kept)
        old |= {block: what for block, what in kept.items() if block in shown and (block in old or block not in inside)}
        was = tab.scene.old
        tab.scene.set_old(old)
        if tab is self.current:
            block = tab.selected
            if (block in old) != (block in was):  # Data preview's label says it too
                self._preview_block(tab, block)

    def _kept_older(self, tab: FlowTab, shown: dict[str, int], old: dict) -> tuple[dict, set[str]]:
        """The Loops, and the Mergers set to each line as it finishes, whose result on the canvas keeps items made with
        what a block outside gave before it ran again (kept_older): {it: (that block, its run, the block to run from to
        make them new, the run whose state to load first when that one shows nothing to run it from)}, and the blocks
        such groups run for each item. Not a Loop marked old already that Run only this block, as its mark says, runs
        all again (runs_all_again)."""
        kept, inside = {}, set()
        if not tab.following_latest and tab.state_run is None:  # (a run opened from Run history, as it was)
            return kept, inside
        try:
            flow = flow_from_data(tab.doc.data, tab.doc.path)
        except FlowError:
            return kept, inside
        for group in [b for b, spec in flow.blocks.items() if b in shown and spec.type in (LOOP, MERGER)]:
            part = run_part(flow, tab.doc.registry, only=group) - {group}
            inside |= part
            if {shown.get(e.src) for e in flow.edges if e.dst in part and e.src not in part} <= {shown[group]}:
                continue  # (what they take is of its own run)
            run_id = self.inputs_run(tab, group)
            if group in old and runs_all_again(flow, run_folder(self.home, run_id, flow.result_ids()), group):
                continue
            by = kept_older(flow, tab.doc.registry, self.home, run_id, group)[1]
            for block, run in list(by.items())[:1]:
                start = group if flow.blocks[group].type == LOOP else block
                kept[group] = (block, run, start, run_id if self.inputs_run(tab, start) is None else None)
        return kept, inside

    def _ask(self, tab: FlowTab, run: RunProcess, e: dict):
        dialog = AskDialog(e.get("block", ""), e.get("prompt", ""), e.get("kind", "text"),
                           e.get("options") or [], e.get("default"), self)
        dialog.setObjectName("ask-dialog")
        dialog.typing_of = tab.doc, run.ids.get(dialog.block, dialog.block)
        dialog.finished.connect(lambda result: run.answer(e["ask_id"], dialog.value if result else None))
        run.asking[e["ask_id"]] = dialog
        dialog.show()  # not modal: Stop can be clicked while it waits (and closes it); it is above the editor
        dialog.activateWindow()  # (the keyboard in it)

    def _close_question(self, run: RunProcess, ask_id: str):
        """Close the box of a question the run no longer waits for: nothing typed into it is sent."""
        dialog = run.asking.pop(ask_id, None)
        if dialog is not None:
            dialog.finished.disconnect()
            dialog.reject()

    def _on_finished(self, tab: FlowTab, run: RunProcess, status: str):
        for ask_id, dialog in list(run.asking.items()):  # its process ended while a question waited
            self._log(tab, {"ts": dt.datetime.now().isoformat(), "run_id": run.run_id, "level": "WARNING",
                            "block": dialog.block,
                            "message": f"question closed without an answer: the run ended ({status})"}, run)
            self._close_question(run, ask_id)
        if run is tab.shown_run:
            self._end_waits(tab)
            for block, info in tab.block_info.items():
                if info.get("status") == "running" and info["run_id"] == run.run_id:  # the process died mid-block
                    self._apply_block_result(tab, block, {**info, "status": "failed", "error": DIED})
            self._mark_old(tab)
        self._look_elsewhere()  # (which run ended last)
        if run.run_id is not None:
            self._keep_latest(tab)
        self._load_last_run(tab)
        if tab is self.current:
            self._refresh_history(tab)
        if run.not_started:  # (after _load_last_run: it can read the tab's lines anew)
            self._say_not_started(tab, run.not_started)
        if tab.queued and not tab.running:
            self.start_run(tab, *tab.queued.pop(0))
        self.flow_status.update_tab(tab)

    # --- history --------------------------------------------------------------------

    def _history(self) -> History:
        return History(self.home.history_db)

    def _newest_run(self) -> int:
        """The newest run in Run history, of any flow (0: none yet)."""
        if not self.home.history_db.exists():
            return 0
        with closing(self._history()) as history:
            return history.now()[0]

    def _load_last_run(self, tab: FlowTab):
        if tab.doc.path is None:
            return
        lines = tab.doc.lines(tab.doc.registry)
        runs, going, ended, tab.line_results = [], set(), None, [(start, None) for start in lines]
        if self.home.history_db.exists():
            history = self._history()
            runs = history.runs(str(tab.doc.path), limit=20)
            going = {r["id"] for r in runs if r["status"] == "running"}
            runs = [r for r in runs if r["status"] != "running"]
            ended = history.ended_last(str(tab.doc.path))
            # How each start block's line last ended: in a run it started, or in a re-run of a block of its line.
            tab.line_results = [(start, history.last_run(str(tab.doc.path), tab.doc.kept_by(start),
                                                         *tab.before_saved)) for start in lines]
            history.close()
        tab.last = runs[0] if runs else None
        tab.last_own = next(filter(tab.is_own, runs), None)
        self.flow_status.update_tab(tab)
        if tab.seen_up_to is None:
            # Just opened: the canvas starts clean, whether you saw its runs or not; every run to come is new.
            tab.seen_up_to = tab.since_run = runs[0]["id"] if runs else 0
            tab.latest_run, tab.elsewhere = ended, {}
        elif ended != tab.latest_run:  # a run has ended, wherever it was started, also between two looks
            tab.latest_run = ended
            if all(e.get("run_id") != ended for e in tab.entries):  # (not among the Latest run's lines)
                if not tab.running and not tab.elsewhere:
                    self._take_latest(tab)
                elif tab.earlier and tab.opened is None:  # the runs going stay the Latest run: it is an earlier one
                    self._show_log(tab)
        if tab.following_latest and not tab.running:
            # Each run you have not seen yet (e.g. started by the scheduler): its results on its blocks, and it in Run
            # history. A run older than one seen (another line's) is new once it has finished.
            unseen = [r["id"] for r in runs if r["id"] > tab.seen_up_to or r["id"] in tab.going]
            tab.going = going
            if unseen:
                self._mark_seen(tab, unseen[0])
                self._show_results(tab)
                if tab is self.current:
                    self._refresh_history(tab)

    def _leave_out_runs(self, tab: FlowTab):
        """The flow was just saved as another file (a copy, or a new flow's first save): the runs of the flow which that
        file held until now are not its own, but for the end of one still going."""
        tab.seen_up_to = None  # its runs until now start nothing here
        self._load_last_run(tab)
        tab.before_saved = tab.since_run, frozenset(tab.going)
        self._load_last_run(tab)

    def _mark_seen(self, tab: FlowTab, run_id: int):
        tab.seen_up_to = max(tab.seen_up_to or 0, run_id)

    def _take_latest(self, tab: FlowTab):
        """The run of the flow that ended last, from the run history, is the Log's latest run, with what the editor said
        since it was started (as _keep_latest keeps it), each line in its time among the run's."""
        if tab.latest_run is None:
            return
        said = [e for e in tab.entries if e.get("run_id") is None and _said_since(tab, e, tab.latest_run)]
        with closing(self._history()) as history:
            tab.entries = _latest(list(merge(run_lines(history, tab.latest_run, tab.cleared), said,
                                             key=lambda e: e["ts"])))
        if tab.following_latest:
            tab.opened = None
        if tab.opened is None:
            self._show_log(tab)

    def _refresh_statuses(self):
        self._look_elsewhere(self._show_running_flows())
        for tab in self.tabs_list():
            self._refresh_schedule(tab)
            self._load_last_run(tab)
            if tab.state_run is not None:  # (its bar says when the loaded run's files have been cleaned up)
                self._show_bar(tab)
        if self.current is not None:  # each run as it comes, whoever started it, whatever the canvas shows
            self._refresh_history(self.current)
        self._show_scheduler_state(self.scheduler_on())

    def _show_running_flows(self, wait: float = 0) -> list[dict]:
        """The flows running now, wherever they were started, and the scheduled ones (`wait`: how long to wait for what
        their files say, in seconds; it shows once they are read). A run whose process is gone is recorded as crashed by
        whoever finds it first, the editor or the scheduler service; if the service started it (its run history says
        so), whoever recorded it tells you (tell_crashed), once. Gives the runs it recorded so."""
        while not self._told_later.empty():
            self._message(*self._told_later.get())
        running, crashed, waiting, handled = [], [], [], {}
        if self.home.history_db.exists():
            with closing(self._history()) as history:
                found, waiting, handled = history.running_and_waiting()
                for run in found:
                    if run["pid"] is None:
                        continue  # from before runs recorded their process: cannot tell
                    if run_alive(run["pid"], run["began"]):
                        running.append(run)
                    elif history.mark_crashed(run["id"], dt.datetime.now().isoformat(timespec="milliseconds")):
                        crashed.append(run)
        for run in crashed:
            if run["scheduled"]:
                tell_crashed(self.home, run["flow_path"], self._message, lambda *told: self._told_later.put(told))
        try:
            scheduled = self.home.scheduled_flows()
        except ValueError:
            scheduled = []
        self._flow_files.read([*scheduled, *(Path(run["flow_path"]) for run in running)], wait)
        self.running_flows.show_rows(flow_rows(running, waiting, handled, scheduled, self._flow_files.files,
                                               self._scheduler_says()))
        return crashed

    def _message(self, title: str, message: str):
        """A message window that holds nothing up (the editor's checks go on while it is open)."""
        box = QMessageBox(QMessageBox.Warning, title, title, QMessageBox.Ok, self)
        box.setInformativeText(message)  # (a Mac shows no title on a message window)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.show()

    # --- scheduling -----------------------------------------------------------------

    def _refresh_schedule(self, tab: FlowTab):
        try:
            tab.scheduled = tab.doc.path is not None and tab.doc.path in self.home.scheduled_flows()
        except ValueError:
            tab.scheduled = False
        now = dt.datetime.now()
        triggers = schedules_of(tab.doc.data)[0] if tab.scheduled else []
        times = [t.next_after(now, start) for t, start in zip(triggers, counted_from(self.home, tab.doc.path, triggers))]
        tab.next_run = min((t for t in times if t), default=None)
        self.flow_status.update_tab(tab)

    def _sync_schedule(self, tab: FlowTab):
        """A saved flow with a Schedule block is run by the scheduler; without one it is not. The scheduler service
        forgets the state of its schedules that are off now (also while it is off), so one turned on again starts
        afresh (forget_schedules)."""
        triggers = schedules_of(tab.doc.data)[0]
        scheduled = bool(triggers)
        try:
            if scheduled != (tab.doc.path in self.home.scheduled_flows()):
                self.home.set_scheduled(tab.doc.path, scheduled)
            forget_schedules(self.home, tab.doc.path, triggers)
        except ValueError as e:  # e.g. edited by hand: writing it again would lose the flows it lists
            if scheduled:
                QMessageBox.warning(self, "Flow not scheduled", f"This flow is saved, but not scheduled: {e}\n\n"
                                    "Put that file right, then save the flow again.")
            scheduled = False
        except OSError as e:  # e.g. the list of scheduled flows kept open by another program: it is as it was
            QMessageBox.warning(self, "Schedule not saved", f"This flow is saved, but the list of scheduled flows "
                                f"could not be changed: {e}\n\nSave the flow again to try again.")
        except sqlite3.Error as e:  # the run history cannot be opened or written: its schedules are not forgotten
            QMessageBox.warning(self, "Schedule change not applied", f"This flow is saved, but its schedule change was "
                                f"not applied: the run history could not be written ({e}). Until it is, a schedule "
                                "you turned off or changed does not start afresh while the scheduler service is off."
                                "\n\nSave the flow again to try again.")
        self._refresh_schedule(tab)
        if scheduled and self._scheduler_to_start():
            if paused(self.home):
                self.statusBar().showMessage("This flow is scheduled, but the scheduler service is off (you turned "
                                             "it off): turn it on (top right) to run it.", 10000)
            else:
                self.start_scheduler()

    def _start_scheduler_if_needed(self):
        """Flows are scheduled: the scheduler service runs them (unless you turned it off)."""
        try:
            scheduled = bool(self.home.scheduled_flows())
        except ValueError:
            scheduled = False
        if scheduled and not paused(self.home) and self._scheduler_to_start():
            self.start_scheduler()

    def scheduler_running(self) -> bool:
        """The scheduler holds its lock file while it runs."""
        return service_running(self.home)

    def _scheduler_to_start(self) -> bool:
        """No scheduler service runs, or an older Taskloom's does: this version's is to start (it takes that one over
        at a quiet moment, UP-8)."""
        return (not self.scheduler_running()
                or version_tuple(running_scheduler_version(self.home)) < version_tuple(__version__))

    def scheduler_on(self) -> bool:
        """The scheduler service runs, and you have not turned it off (turned off, it runs on until the runs you let
        finish are done)."""
        return self.scheduler_running() and not paused(self.home)

    def _scheduler_says(self) -> str:
        """The scheduler service is "on", "starting" (its program, started from here, loads) or "off"."""
        if self.scheduler_on():
            return "on"
        loads = self._scheduler_program is not None and self._scheduler_program.poll() is None
        return "starting" if loads and not paused(self.home) else "off"

    def _show_countdowns(self):
        """Under each Schedule block of the flow on screen: when it starts the flow next."""
        self._countdown.start(1020 - dt.datetime.now().microsecond // 1000)  # again just after the next second
        tab = self.current
        if tab is None:
            return
        now = dt.datetime.now().replace(microsecond=0)
        triggers = schedules_of(tab.doc.data)[0] if tab.scheduled else []
        starts = dict(zip((t.block for t in triggers), counted_from(self.home, tab.doc.path, triggers)))
        for block_id, spec in tab.doc.blocks.items():
            if spec.get("type") == "trigger.schedule":
                tab.scene.set_countdown(block_id, *schedule_countdown(spec.get("config") or {}, now, tab.scheduled,
                                                                      self.flow_status.scheduler_on, tab.doc.dirty,
                                                                      starts.get(block_id)))
        self._show_waits(tab)

    def _show_waits(self, tab: FlowTab):
        """Under each Wait block waiting in the run on screen: the time left, from when the run said it ends."""
        now = dt.datetime.now()
        for block, until in tab.waits.items():
            left = (until - now).total_seconds()
            tab.scene.set_countdown(block, f"{clock(int(left))} left" if left > 0 else "")

    def _end_waits(self, tab: FlowTab, blocks=None):
        """The Wait blocks (`blocks`; None: all) no longer waiting in the run on screen: their line says again how
        long they wait."""
        for block in list(tab.waits) if blocks is None else blocks:
            if tab.waits.pop(block, None) is not None:
                tab.scene.set_countdown(block, "")

    def _show_scheduler_state(self, running: bool):
        if running != self.flow_status.scheduler_on:  # the tabs say when their flows run next only while it is on
            self.flow_status.scheduler_on = running
            for tab in self.tabs_list():
                self.flow_status.update_tab(tab)
        self.scheduler_action.setIcon(scheduler_icon(running))
        self.scheduler_action.setText("Scheduler service on" if running else "Scheduler service off")
        version = running_scheduler_version(self.home) if running else None
        older = running and version_tuple(version) < version_tuple(__version__)
        self.scheduler_action.setToolTip(
            (f"The scheduler service is from an older Taskloom ({version or 'before 0.14.1'}); this is "
             f"{__version__}. Turn it off and on again here to run this version." if older else
             "The scheduler service runs in the background, also while the editor is closed (its icon is in the "
             "tray), and starts your scheduled flows at their times. It starts by itself when a flow is "
             "scheduled. Click to turn it off: no scheduled flow runs until you turn it on again.") if running else
            "The scheduler service is off: scheduled flows do not run. Click to turn it on.")

    def toggle_scheduler(self):
        if not self.scheduler_on():
            self.start_scheduler(by_you=True)
            return
        choices = dialogs.ask_turn_off(runs_going(self.home), self)
        if choices is not None:
            self.pause_scheduler(choices)

    def pause_scheduler(self, choices: dict[str, str]):
        """Turn the scheduler service off, and keep it off until you turn it on. `choices`: what happens to each flow's
        runs going (see dialogs.ask_turn_off)."""
        if self.scheduler_running():
            self.stop_scheduler(choices)
        else:  # Stop now applies all the same; a service starting now finds it off at its first check, and turns off
            request_turn_off(self.home, choices)
        self._show_scheduler_state(False)

    def stop_scheduler(self, choices: dict[str, str]):
        """The running service applies `choices` within a second and ends once the runs you let finish are done; the
        button shows it off then."""
        request_turn_off(self.home, choices)
        self.statusBar().showMessage(
            "Scheduler service turning off: it ends once the runs you let finish are done"
            if "finish" in choices.values() else "Scheduler service off", 8000)

    def start_scheduler(self, by_you: bool = False):
        if by_you:
            set_paused(self.home, False)  # you turned it on: it starts by itself again when needed
        if not self._scheduler_to_start():  # (one turning off is on again: its runs go on, and new times start)
            self.statusBar().showMessage("The scheduler service is on", 5000)
            self._show_scheduler_state(self.scheduler_on())
            return
        # (turned on by you, it is on by now; started by itself, it stays off if you turn it off before it is up; an
        # older Taskloom's running, this version's waits beside it and takes it over at a quiet moment)
        self._scheduler_program = subprocess.Popen(
            runner_command() + ["scheduler", "--unless-paused"],
            env={**os.environ, "TASKLOOM_HOME": str(self.home.root)},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.statusBar().showMessage("Scheduler service on: it runs your scheduled flows in the background", 8000)
        QTimer.singleShot(2000, self, lambda: self._show_scheduler_state(self.scheduler_on()))

    def _refresh_history(self, tab: FlowTab):
        if tab.doc.path is None or not self.home.history_db.exists():
            self.history_panel.show_runs([], tab.selected)
            return
        with closing(self._history()) as history:
            self.history_panel.show_runs(
                history.runs(str(tab.doc.path)) if tab.selected is None else
                history.block_runs(str(tab.doc.path), tab.doc.kept_by(tab.selected)), tab.selected)

    def show_history_run(self, run_id: int, tab: FlowTab | None = None):
        """Show a past run on purpose: only its results on the canvas (the newest run: each block's latest
        result again, following the runs to come), its messages in the Log."""
        tab = tab or self.current
        if tab is None:
            return
        self._set_state(tab, None)  # (it ends a loaded state)
        tab.shown_run = None
        self._end_waits(tab)  # (a past run's waits have ended)
        newest = tab.last is None or run_id >= tab.last["id"]
        if newest:  # it counts even if you had seen it before opening the flow
            tab.since_run = min(tab.since_run, run_id - 1)
        self._show_results(tab, None if newest else run_id)
        self._open_log(tab, run_id)

    def _run_menu(self, pos):
        """Run history's menu for the run you right-clicked: Load run state, Copy executed query."""
        table = self.history_panel.table
        row = table.rowAt(pos.y())
        if row < 0:
            return
        run_id = int(table.item(row, 0).text())
        history = self._history()
        try:
            queries, why_not = history.queries(run_id), self._not_loadable(history, run_id)
        finally:
            history.close()
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        load = menu.addAction("Load run state" + (f" ({why_not})" if why_not else ""),
                              lambda: self.load_state(self.current, run_id))
        load.setEnabled(not why_not)
        load.setToolTip("Every block shows its result from this run, and re-runs take their inputs from it, until you "
                        "leave it or run the whole flow")
        if len(queries) == 1:
            menu.addAction("Copy executed query", lambda: self._copy_query(run_id, queries[0]))
        elif queries:  # in the order they ran
            choose = menu.addMenu("Copy executed query")
            for query in queries:
                choose.addAction(f"{query['block']} ({query['title']})",
                                 lambda query=query: self._copy_query(run_id, query))
        else:  # (also a run from before blocks kept the queries they sent)
            menu.addAction("Copy executed query (no query ran in this run)").setEnabled(False)
        menu.exec(table.viewport().mapToGlobal(pos))

    def _copy_query(self, run_id: int, query: dict):
        """Copy the SQL a block sent in run `run_id`, with each value written in, to paste into a SQL tool."""
        QApplication.clipboard().setText(P.written_in(query["sql"], query["values"]))
        self.statusBar().showMessage(f"Copied the query of {query['block']}, run #{run_id}", 10000)

    # --- a loaded run state (Run history → Load run state): what the tab shows and re-runs from ------------------
    # Loading only reads a run (its history rows and its folder): nothing is written into it. Re-runs from it are new
    # runs, which carry its folder over.

    def _not_loadable(self, history: History, run_id: int) -> str:
        """Why run `run_id` cannot be loaded ("": it can): it is still going, or its files are gone (its folder, or
        the saved results of a block that ended in it)."""
        run = history.run(run_id)
        if run is not None and run["status"] == "running":
            return "still going"
        folder = self.home.runs_dir / str(run_id)

        def kept(block: str, info: dict) -> bool:
            """(A block inside a Loop keeps its results in the Loop's folder, by item: all of them told once the Loop
            ended, or found there; a block a crash ended never ended, and kept nothing.)"""
            return (info["status"] not in ("success", "failed", "skipped") or "items" in info
                    or info["error"] == CRASHED or (folder / block / KEPT_OUTPUTS).exists()
                    or any(folder.glob(f"**/items/*/{block}/{KEPT_OUTPUTS}")))

        if run is None or not folder.is_dir() or not all(kept(b, info) for b, info in history.blocks(run_id).items()):
            return "its files are gone: cleaned up or deleted"
        return ""

    def load_state(self, tab: FlowTab | None, run_id: int):
        """Load run `run_id`'s state into the tab: every block shows its result from that run (see _show_state); a bar
        names it; re-runs take their inputs from it and become it. A run of an earlier version of the flow file: asked
        first, to show it on today's flow or to bring back the flow as it was (from its Git history, as unsaved
        edits), or to cancel."""
        if tab is None or tab.doc.path is None:
            return
        history = self._history()
        try:
            label, version = history.label(run_id), history.version(run_id)
        finally:
            history.close()
        note, undo = "", None
        if self._changed_since(tab, version):
            then = self._flow_as_it_was(tab.doc.path, version)
            box = QMessageBox(QMessageBox.Question, "Load run state",
                              f"{label} was made with an earlier version of the flow: {tab.doc.path.name} has changed "
                              "since. Its results can be shown on today's flow (blocks deleted since are left out; "
                              "blocks added since show nothing), or the flow can be brought back as it was then, into "
                              "this tab as unsaved edits (Edit → Undo takes them back).", parent=self)
            today = box.addButton("Show on today's flow", QMessageBox.AcceptRole)
            back = box.addButton("Bring back the flow as it was", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            back.setEnabled(then is not None)
            back.setToolTip("" if then is not None else
                            "That version of the flow is not in its Git history: it cannot be brought back")
            box.exec()
            if box.clickedButton() is back:
                self._finish_editing(tab)
                undo = tab.doc.restore(then)
                tab.brought_back, note = (label, undo), "the flow as it was then (not saved)"
            elif box.clickedButton() is today:
                note = "shown on today's flow"
            else:
                return
        self._set_state(tab, run_id, note, undo)
        self._show_state(tab, run_id)
        self._open_log(tab, run_id)

    @staticmethod
    def _flow_as_it_was(path: Path, version: str) -> dict | None:
        """The flow in the file `path` as it was in the version `version` (a Git blob id), from the Git history of the
        file; None: that version is not in it. Blocks without a place on the canvas get one, as on opening it."""
        found = git._versions(path)
        raw = next((blob.data for _, _, blob in (found[0] if found else ()) if blob.id.decode() == version), None)
        return None if raw is None else FlowDocument(flow_file_data(raw)).data  # (the run read those very bytes)

    def _show_state(self, tab: FlowTab, run_id: int):
        """A loaded run on the canvas: each block's result in it; a block it carried over from an earlier run (a
        re-run's), its result there, and so on back. Each names the outputs whose values the run's folder does not
        hold, and why. A carried block whose run has been cleaned up says its result is gone. Blocks no longer in
        the flow are not shown. Other runs ending meanwhile do not change it (not following the latest)."""
        results, gone, run = {}, None, run_id
        history = self._history()
        try:
            while run is not None and gone is None:
                if history.run(run) is None:
                    gone = run
                else:
                    for then, info in history.blocks(run).items():
                        results.setdefault(info["id"], {**info, "run_id": run, "block": then})
                    run = history.carried_on_from(run)
        finally:
            history.close()
        folder = run_folder(self.home, run_id, tab.doc.result_ids())
        tab.shown_run = None
        self._end_waits(tab)
        tab.following_latest = False
        self._clear_results(tab)
        for block, info in ((tab.doc.block_kept_by(kept_by), info) for kept_by, info in results.items()):
            self._apply_block_result(tab, block, {
                **info, "not_kept": not_kept(folder, block) if block in tab.doc.blocks else {}})
        for block in tab.doc.blocks:  # carried over (it, or the Loop it is in, has its results in the folder)
            if gone is not None and tab.doc.kept_by(block) not in results and any(
                    (folder / b / KEPT_OUTPUTS).exists() for b in (block, *tab.doc.containers(block))):
                tab.scene.set_status(block, "gone", f"gone · run #{gone} was cleaned up",
                                     f"Its result was carried over from run #{gone}, which has been cleaned up since "
                                     "(Keep runs, keep_runs_for): it is gone.")
        self._mark_old(tab)

    def _set_state(self, tab: FlowTab, run_id: int | None, note: str = "", undo: dict | None = None):
        """The run whose state the tab has loaded (None: none), with what else its bar says (of the flow brought back by
        the step `undo` takes back, if given); remembered for when Taskloom starts again (LS-9)."""
        tab.state_run, tab.state_note, tab.state_undo = run_id, note, undo
        if run_id is not None:
            history = self._history()
            try:
                tab.state_label = history.label(run_id)
            finally:
                history.close()
        if tab.doc.path is not None:
            key = _flow_key("state", tab.doc.path)
            if run_id is None:
                self.settings.remove(key)
            else:
                self.settings.setValue(key, run_id)
        self._show_bar(tab)

    def _show_bar(self, tab: FlowTab, text: str | None = None):
        """The tab's loaded-state bar: what it says of the loaded run (`text`: that instead); none loaded: hidden."""
        if text is None and tab.state_run is not None:
            going = any(r.running and r.run_id == tab.state_run for r in tab.runs)  # (its folder may be still to come)
            if going or (self.home.runs_dir / str(tab.state_run)).is_dir():
                note = tab.state_note
                if tab.state_undo is not None and not tab.doc.in_effect(tab.state_undo):
                    note = "shown on today's flow"  # (Undo took the flow as it was back out of the tab)
                text = (f"Loaded state of {tab.state_label}: every block shows its result from it, and re-runs take "
                        "their inputs from it" + (f" · {note}" if note else ""))
            else:
                text = (f"Loaded state of {tab.state_label}: its files were cleaned up (Keep runs, keep_runs_for), so "
                        "nothing can be re-run from it; the blocks still show its results")
        if text != tab.bar_text.text():
            tab.bar_text.setText(text or "")
        tab.bar.setVisible(text is not None)

    def leave_state(self, tab: FlowTab):
        """The bar's Leave: the loaded state ends, and the tab shows the newest results again (LS-3)."""
        loaded, showing = tab.state_run is not None, f"Showing {tab.state_label}"
        self._set_state(tab, None)
        if loaded:
            self._show_results(tab)
            if self.statusBar().currentMessage() == showing:  # (as loading it said: no longer so)
                self.statusBar().clearMessage()

    def _restore_state(self, tab: FlowTab, run_id: int):
        """The state the tab had loaded when Taskloom closed, loaded again (LS-9); on today's flow if the flow has
        changed since (nothing is asked as Taskloom starts). Its run cleaned up since: the bar says so, and the tab
        shows the newest results."""
        tab.since_run = 0  # (the newest results, now or after Leave: of all its runs, not of those to come only)
        history = self._history()
        try:
            run, version = history.run(run_id), history.version(run_id)
        finally:
            history.close()
        if run is None or not (self.home.runs_dir / str(run_id)).is_dir():
            self._set_state(tab, None)
            self._show_bar(tab, f"Run #{run_id}, whose state this flow had loaded when Taskloom closed, has been "
                                "cleaned up since (Keep runs, keep_runs_for): the newest results are shown")
            self._show_results(tab)
            return
        self._set_state(tab, run_id, "shown on today's flow" if self._changed_since(tab, version) else "")
        self._show_state(tab, run_id)

    @staticmethod
    def _changed_since(tab: FlowTab, version: str | None) -> bool:
        """Whether the tab's flow file holds another version than `version`, a run's (None, a run from before runs kept
        their version: no)."""
        try:
            return version not in (None, version_id(tab.doc.path.read_bytes()))
        except OSError:  # (its file is gone: today's flow is the tab's)
            return True

    def _show_results(self, tab: FlowTab, run_id: int | None = None):
        """On the canvas: each block's result from the latest run (since the flow was opened) it took part in,
        following the runs to come; or only run `run_id`'s results."""
        history = self._history()
        try:
            if run_id is None:
                results = history.latest_block_results(str(tab.doc.path), tab.since_run)
            else:
                results = {info["id"]: {**info, "run_id": run_id, "block": then}
                           for then, info in history.blocks(run_id).items()}
        finally:
            history.close()
        tab.following_latest = run_id is None
        self._clear_results(tab)
        for kept_by, info in results.items():
            self._apply_block_result(tab, tab.doc.block_kept_by(kept_by), info)
        for run in tab.elsewhere.values() if run_id is None else ():  # (and what the runs going elsewhere do now)
            self._show_blocks(tab, run, afresh=True)
        self._mark_old(tab)

    def _clear_results(self, tab: FlowTab):
        """The canvas and Data preview show no block's result: others come."""
        tab.block_info, tab.looked_at = ByBlock(tab.doc), None
        tab.scene.clear_statuses()
        if tab is self.current:
            self._preview_block(tab, tab.selected)

    def _open_log(self, tab: FlowTab, run_id: int):
        """The Log shows a past run on its own, and all it said (also what you had cleared)."""
        with closing(self._history()) as history:
            tab.opened, label = _latest(run_lines(history, run_id)), history.label(run_id)
        self._mark_seen(tab, run_id)
        if tab is self.current:
            self._show_log(tab)
            self.bottom_tabs.setCurrentWidget(self.log)
            self.statusBar().showMessage(f"Showing {label}", 5000)

    # --- updates (the packaged Windows Taskloom) --------------------------------------------------------------

    def check_for_updates(self):
        """Help > Check for updates (UP-1): asks Taskloom's GitHub releases for the newest version; only on this click,
        never by itself."""
        reply = _ask(self._web(), update.RELEASE_URL, "application/vnd.github+json")
        reply.finished.connect(lambda: self._release_told(reply))

    def _web(self) -> QNetworkAccessManager:
        """The editor's way to GitHub, through Windows' proxy settings (as the browser's)."""
        if getattr(self, "_network", None) is None:
            QNetworkProxyFactory.setUseSystemConfiguration(True)
            self._network = QNetworkAccessManager(self)
        return self._network

    def _release_told(self, reply: QNetworkReply):
        reply.deleteLater()
        try:
            failure = _failure(reply, f"Could not reach Taskloom's releases: {reply.errorString()}")
            if failure:
                raise update.Failed(failure)
            release = update.newer_release(bytes(reply.readAll()))
        except update.Failed as e:
            QMessageBox.warning(self, "Check for updates", str(e))
            return
        if release is None:
            QMessageBox.information(self, "Check for updates", f"You have the newest version, Taskloom {__version__}.")
        elif QMessageBox.question(self, "Check for updates", f"Taskloom {release.version} is out; this is "
                                  f"{__version__}. Install?") == QMessageBox.Yes:
            self._install(release)

    def _install(self, release: update.Release):
        """Downloads and installs `release` (a window shows how far, with Cancel), unless that version is installed."""
        try:
            folder = update.installed(release.version)
            download = None if folder else UpdateDownload(self._web(), release, Path(sys.executable).parent, self)
        except (update.Failed, OSError) as e:
            QMessageBox.warning(self, "Taskloom was not updated", update.plainly(e))
            return
        if download is None:
            self._installed(folder, release.version)
            return
        download.installed.connect(lambda folder: self._installed(folder, release.version))
        download.failed.connect(lambda said: QMessageBox.warning(self, "Taskloom was not updated", said))

    def _installed(self, folder: Path, version: str):
        """The entries start the new version and its scheduler service takes over a running one (UP-2, UP-8); then the
        restart is offered (UP-6)."""
        told = [f"Taskloom {version} is installed in {folder}."]
        try:
            told += update.put_in_use(folder, self.home)
        except (OSError, RuntimeError, ValueError) as e:  # (its first start sees to the entries again)
            told.append(f"Could not put it in use yet: {update.plainly(e)}")
        self.statusBar().showMessage("  ".join(told), 30000)
        if QMessageBox.question(self, "Taskloom updated",
                                f"Restart Taskloom now with version {version}?") == QMessageBox.Yes:
            self._restart_in(folder, version)

    def _restart_in(self, folder: Path, version: str):
        """Once no flow started from this editor runs (meanwhile a window says which, with Cancel), closes it as usual
        (its tabs and loaded states kept; Cancel of a question there cancels the restart) and starts the editor of the
        Taskloom in `folder` on the same Taskloom folder (UP-6)."""
        waits = QDialog(self, objectName="restart-waits", windowTitle=f"Restart Taskloom with version {version}")
        said, cancel = QLabel(waits), QPushButton("Cancel", waits)
        layout = QVBoxLayout(waits)
        layout.addWidget(said)
        layout.addWidget(cancel, 0, Qt.AlignRight)
        check = QTimer(waits, interval=1000)
        cancel.clicked.connect(waits.reject)
        waits.rejected.connect(check.stop)
        waits.rejected.connect(waits.deleteLater)

        def restart():
            running = sorted({t.doc.path.stem if t.doc.path else t.doc.title
                              for t in self.tabs_list() if any(r.running for r in t.runs)})
            if running:
                said.setText(f"Taskloom restarts with version {version} when {', '.join(running)} ends.")
                waits.show()
                return
            check.stop()
            waits.deleteLater()
            if self.close():
                update.start(folder, self.home, "editor")

        check.timeout.connect(restart)
        check.start()
        restart()

    def closeEvent(self, event):
        running = [r for t in self.tabs_list() for r in t.runs if r.going]  # (not one with only lines still to come)
        if running:
            answer = QMessageBox.question(self, "Runs in progress",
                                          f"{len(running)} run(s) are still going. Stop them and quit?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            for run in running:
                run.stop()
            for run in running:
                if not run.proc.waitForFinished(8000):
                    run.proc.kill()
        self._save_session()
        self._quitting = True  # closing the tabs below must not empty the remembered session
        if not all(self._may_close(tab) for tab in self.tabs_list()):  # cancelled: every flow stays open
            self._quitting = False
            event.ignore()
            return
        for tab in self.tabs_list():
            self._remove_tab(tab)
        self.safety.stop()
        event.accept()


def _ask(web: QNetworkAccessManager, url: str, accept: str) -> QNetworkReply:
    """GET `url` of Taskloom's GitHub releases. A redirect is followed only where update.refused allows (UP-3), else
    the reply is aborted (its target never asked), why in its property "refused"."""
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"Accept", accept.encode())
    request.setRawHeader(b"User-Agent", f"taskloom/{__version__}".encode())
    request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.UserVerifiedRedirectPolicy)
    request.setTransferTimeout(round(update.TIMEOUT_SECONDS * 1000))  # (no byte for that long: TimeoutError)
    reply = web.get(request)

    def redirected(to: QUrl):
        why = update.refused(to.toString())
        if why is None:
            reply.redirectAllowed.emit()
        else:
            reply.setProperty("refused", why)
            reply.abort()

    reply.redirected.connect(redirected)
    return reply


def _failure(reply: QNetworkReply, broken: str) -> str | None:
    """What went wrong with a finished reply of _ask: a refused redirect, an HTTP error, a time-out, else `broken` if it
    did not arrive whole; None if nothing did."""
    if reply.property("refused"):
        return reply.property("refused")
    status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
    if status is not None and int(status) >= 400:
        return f"Taskloom's releases answered HTTP {status} for {reply.url().toString()}"
    if reply.error() == QNetworkReply.TimeoutError:
        return (f"Taskloom's releases timed out: nothing came from {reply.url().toString()} for "
                f"{reply.request().transferTimeout() / 1000:g} seconds")
    return broken if reply.error() != QNetworkReply.NoError else None


class UpdateDownload(QDialog):
    """Help > Check for updates' download (UP-1, UP-3): `release`'s zip into a new .partial-* folder beside the
    versions' folders, then checked and unpacked in a thread (update.unpack), with a progress bar and Cancel; it blocks
    nothing. Ends with `installed` (the version's folder) or `failed` (what went wrong), or nothing after Cancel; the
    .partial-* folder is gone in each case."""

    installed = Signal(object)
    failed = Signal(str)

    def __init__(self, web: QNetworkAccessManager, release: update.Release, source: Path, parent: QWidget):
        super().__init__(parent, objectName="update-progress", windowTitle=f"Taskloom {release.version}")
        self.release, self.source = release, source
        self.stop, self.unpacked, self.unwritten = threading.Event(), (0, 1), None  # unwritten: a write's OSError
        self.said = QLabel(f"Downloading Taskloom {release.version}…")
        self.bar = QProgressBar()
        self.bar.setRange(0, max(release.size, 1))
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.said)
        layout.addWidget(self.bar)
        layout.addWidget(cancel, 0, Qt.AlignRight)
        self.partial = update.partial()
        self.file = open(self.partial / "download.zip", "wb")
        self.reply = _ask(web, release.url, "application/octet-stream")
        self.reply.readyRead.connect(self._received)
        self.reply.finished.connect(self._downloaded)
        self.watch = QTimer(self, interval=100)
        self.watch.timeout.connect(self._unpacking)
        self.show()

    def _received(self):  # (the bar follows the bytes: Qt's downloadProgress says nothing while a download stalls)
        try:
            self.file.write(bytes(self.reply.readAll()))
        except OSError as e:  # e.g. the disk is full (UP-3): the download ends there (finished: _downloaded says so)
            self.unwritten = e
            self.reply.abort()
            return
        self.bar.setValue(self.file.tell())

    def reject(self):  # Cancel, Esc or the window's close button
        self.stop.set()
        super().reject()
        if self.reply.isRunning():
            self.reply.abort()

    def _downloaded(self):
        got = self.file.tell()
        try:
            self.file.close()  # (writes what it still holds)
        except OSError as e:
            self.unwritten = self.unwritten or e
        if self.stop.is_set():
            return self._end(None)
        failure = (f"Could not save the download in {self.partial.parent}: {self.unwritten}" if self.unwritten else
                   _failure(self.reply, f"The download is incomplete ({got} of {self.release.size} bytes): "
                                        f"{self.reply.errorString()}"))
        if failure:
            return self._end(failure)
        self.said.setText(f"Checking and unpacking Taskloom {self.release.version}…")
        self.result = f"Taskloom {self.release.version} could not be installed"  # (what update.unpack did not say)
        self.unpacking = threading.Thread(target=self._unpack, daemon=True)
        self.unpacking.start()
        self.watch.start()

    def _unpack(self):  # (in a thread of its own: the editor goes on meanwhile)
        try:
            self.result = update.unpack(self.partial / "download.zip", self.release, self.source, self.stop,
                                        lambda done, of: setattr(self, "unpacked", (done, of)))
        except update.Failed as e:
            self.result = str(e)

    def _unpacking(self):
        done, of = self.unpacked
        self.bar.setRange(0, max(of, 1))
        self.bar.setValue(done)
        if not self.unpacking.is_alive():
            self.watch.stop()
            self._end(self.result)

    def _end(self, result):
        """`result`: the version's folder, what went wrong, or None (cancelled)."""
        shutil.rmtree(self.partial, ignore_errors=True)
        self.hide()
        self.reply.deleteLater()
        self.deleteLater()
        if isinstance(result, Path):
            self.installed.emit(result)
        elif result:
            self.failed.emit(result)


class NoOpenAnimation(QObject):
    """On Windows, every window and dialog of the editor appears at once: just before it shows, the open and close
    animation Windows plays for a new window is turned off for it. Menus, tooltips and popups are left as they are."""

    def __init__(self, app: QApplication):
        super().__init__(app)
        self._set_attribute = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
        self._set_attribute.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        self._true = ctypes.c_int(1)  # a BOOL

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Show and isinstance(watched, QWidget)
                and watched.windowType() in (Qt.Window, Qt.Dialog, Qt.Tool)):  # (a floating dock is a Tool)
            # DWMWA_TRANSITIONS_FORCEDISABLED = 3. Its result is ignored: where Windows cannot do it, the window
            # still shows, with the animation.
            self._set_attribute(int(watched.winId()), 3, ctypes.byref(self._true), ctypes.sizeof(self._true))
        return False


def main(paths=(), told=()) -> int:
    """The editor; `told`: what Taskloom's start has to tell (taskloom.cli), shown in its status bar."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Taskloom")
    app.setOrganizationName("Taskloom")
    if app.platformName() == "windows":  # Qt's Windows platform (not the offscreen one the tests use)
        app.installEventFilter(NoOpenAnimation(app))
    window = MainWindow()
    window.safety.install_crash_log(on_error=window.show_error)
    window.show()
    window.restore_session(paths)
    if not window.tabs_list():
        window.new_flow()
    if told:
        window.statusBar().showMessage("  ".join(told), 30000)
    if os.environ.get("TASKLOOM_EDITOR_SMOKE") and paths:  # used by packaging/smoke.py
        _smoke_test(app, window, window.open_flow(Path(paths[0])), Path(os.environ["TASKLOOM_EDITOR_SMOKE"]))
    return app.exec()


def _smoke_test(app, window: MainWindow, tab: FlowTab, folder: Path):
    """Run the flow from the editor (through the runner program); once it succeeded, commit a copy of it into
    `folder` (new, outside any repository) with Taskloom's own Git. Quit with 0 if both worked and Help >
    Documentation shows its pages, 4 if the documentation does not show (_documentation_shown), 5 if Qt cannot read a
    kind of picture the Log shows, 6 if the Log cannot draw a Mermaid diagram (e.g. mmdr is not in the build)."""
    run = window.start_run(tab, {})

    def finished(status):
        if status != "success":
            app.exit(1)
            return
        formats = {f.data().decode() for f in QImageReader.supportedImageFormats()}  # Qt's image plugins it carries
        if not {"png", "jpg", "gif", "bmp", "svg", "webp"} <= formats:
            app.exit(5)
            return
        if isinstance(mermaid_picture("graph LR\n    run --> check\n", QColor("white"), 1), str):
            app.exit(6)
            return
        try:
            folder.mkdir(parents=True)
            shutil.copyfile(tab.doc.path, folder / tab.doc.path.name)
            git.commit_flow(folder.resolve() / tab.doc.path.name, "Taskloom", "smoke@example.com", "Smoke test")
        except Exception:
            app.exit(3)
            return
        app.exit(0 if _documentation_shown(window) else 4)

    run.finished.connect(finished)
    QTimer.singleShot(120_000, window, lambda: app.exit(2))


def _documentation_shown(window: MainWindow) -> bool:
    """Whether Help > Documentation works in this build: a setting's Learn more shows its entry (its heading, then what
    it is for), and the guide, from the guide.md the build carries, its Schedules page."""
    from ..blocks.files import CopyFiles

    window.docs.open_at(docs.field_href(CopyFiles, "source"))
    entry = window.docs.browser.toPlainText()
    window.docs.open_at("schedules.html")
    guide = window.docs.browser.toPlainText()
    return (f"Source\n{CopyFiles.config['source'].help}" in entry
            and "A schedule repeats in one of two ways:" in guide)
