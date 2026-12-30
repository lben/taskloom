"""Sending cards to a server from the PC (docs/promises/server-credentials.yaml SV-7, SV-9, SV-11, SV-13): the button
"Send to server…" in the real Credentials window (offscreen, driven as tests/test_credentials_window.py drives it), the
dialog it opens, and what lands in the server's file: the tests' SSH server (tests/sshserver.py) running the real
`taskloom secret status | receive | change-key | start-over` there. Rows C4, G1, G3, G4 and G5 of stage 6's
combinations table, A8 N (no key change offered with no cards), and the docs sentence of SV-13. Made-up cards, values
and keys only; the tests' credential store, never the real one.

What the tests take as given of the dialog (the stage's design contract and its mockup; nothing else of its inside):
- "Send to server…" in the Credentials window opens a window (a QDialog, shown with exec() or show()) holding the
  QComboBox named "server": the connections of kind ssh, by name; the chosen one's host shows in a label.
- Its state shows in the QLabel named "state": one of STATES below.
- The key: the QLineEdit named "key" (password echo), shown only when the server has no cards yet, when the PC keeps
  no key for it, or after a send was answered "wrong key"; with no cards yet also the QLineEdit "again" (the key
  typed twice). A field is changed by clicking it, Ctrl+A, typing and Tab.
- One QCheckBox per card, its text the card's name. A card sent with a ticked one is ticked and disabled, with a label
  to its right on its row starting "sent too: " ("sent too: X takes its values from it" for the card X takes from).
- The buttons "Send", "Change key…" (not offered, hidden or disabled, while the server has no cards) and "Start over…".
- "Change key…" and, once confirmed, "Start over…" open a box of their own holding the QLineEdits "new_key" and
  "again"; Enter confirms it (its default button). "Start over…" first asks in a message box holding CONFIRM, with a
  button holding "Start over" and one "Cancel".
- After a send: a message box (QMessageBox) with SENT, and a line each starting "Added:", "Replaced:" and "Left
  alone:" naming those cards (a line may be left out when it names none).
- What is refused or cannot be done is said in a message box or in a label of the window it happened in.
- With changes not saved, or with no ssh connection, "Send to server…" says so in a message box and opens nothing. A
  server that cannot be reached: the dialog opens, and it is said in a message box or in a label.
"""

import json
import os
import re
import shlex
import socket
import sys
import threading
import time

import paramiko
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPalette, QRegion  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QLabel, QLineEdit,  # noqa: E402
                               QMessageBox, QScrollArea, QToolButton)
from shiboken6 import isValid  # noqa: E402

import test_credentials_window as W  # noqa: E402
from conftest import REPO  # noqa: E402
from sshserver import PASSWORD, USER, SSHTestServer  # noqa: E402
from taskloom import cardfile, credentials  # noqa: E402
from taskloom.config import Home  # noqa: E402
from taskloom.editor.canvas import STATUS_COLORS, WRONG  # noqa: E402
from test_credentials_gaps import GUIDE, headings, section  # noqa: E402
from tests.ports import closed_port, own_port  # noqa: E402

if sys.platform != "win32":  # (a server is never Windows: these modules skip there)
    from test_keeper_lock import end  # noqa: E402
    from test_paths_scheduler import keeper  # noqa: E402
    from test_paths_scheduler import wait_for as waited  # noqa: E402
    from test_server_unlock import beat, by_hand_there, unlocked  # noqa: E402

SERVER = pytest.mark.skipif(sys.platform == "win32",
                            reason="the tests' SSH server runs its commands in a POSIX shell, as a server does")
THERE = f"{shlex.quote(sys.executable)} -m taskloom.cli"  # (this worktree's Taskloom, as the server's command)

SEND_TO_SERVER = "Send to server…"
NO_CARDS_YET, LOCKED, UNLOCKED, NOT_RUNNING = ("No cards yet: choose its key", "Locked: the key is needed", "Unlocked",
                                               "Scheduler not running")
STATES = (NO_CARDS_YET, LOCKED, UNLOCKED, NOT_RUNNING)
SENT = "appserver has the cards you sent."
UNSAVED = "You have changes not saved: save them first, then send."
NO_SERVER = "No server in Connections: add an SSH connection to the server first"
CONFIRM = "The server's cards will be gone and cannot be recovered"
# The dialog's words, as the stage's design and mockup have them
TITLE = "Send cards to the server"
INTRO = ("The cards you tick go over the server's SSH connection, encrypted, into its file of cards, where the flows it "
         "runs find them.")
NOTE = ("A card used by a ticked card is sent too: the card it takes its values from, and each card one of its rows "
        "points at.")
SHOW_KEY, HIDE_KEY = "Show the key (until you press it again or close the window)", "Hide the key"

KEY, OTHER_KEY = "Server-Schlüssel 42", "another Key 43"
NEW_KEY, OTHER_NEW_KEY, LOST_KEY = "neuer Schlüssel 44", "neuer Schlüssel 45", "a key nobody kept 46"

# The PC's cards (as the mockup's): REPORTS takes its values from WAREHOUSE.
LISTED = {
    "WAREHOUSE": {"uses": None, "rows": {"host": None, "username": None, "password": None}},
    "REPORTS": {"uses": "WAREHOUSE", "rows": {"username": None}},
    "MAIL": {"uses": None, "rows": {"username": None, "password": None}},
    "API": {"uses": None, "rows": {"token": None}},
}
VALUES = {"WAREHOUSE.host": "warehouse-db.example.test", "WAREHOUSE.username": "svc_warehouse",
          "WAREHOUSE.password": "made-up-pass-1", "REPORTS.username": "svc_reports", "MAIL.username": "mailer",
          "MAIL.password": "made-up-pass-2", "API.token": "made-up-token-3"}
# The server's cards before a send: an older WAREHOUSE, MAIL and ARCHIVE.
BEFORE = {
    "WAREHOUSE": {"uses": None, "rows": {"host": None}, "values": {"host": "old-warehouse.example.test"}},
    "MAIL": {"uses": None, "rows": {"username": None, "password": None},
             "values": {"username": "old-mailer", "password": "old-pass-4"}},
    "ARCHIVE": {"uses": None, "rows": {"token": None}, "values": {"token": "archive-token-5"}},
}


def there(listed: dict, values: dict, names) -> dict:
    """The cards `names` as the server's file holds them once sent from a PC with these cards."""
    return {name: {"uses": listed[name]["uses"], "rows": dict(listed[name]["rows"]),
                   "values": {k: values[f"{name}.{k}"] for k, p in listed[name]["rows"].items() if p is None}}
            for name in names}


def opened_with(folder, key: str):
    """The server's cards opened with `key`, or why they cannot be (wrong-key, ...)."""
    try:
        return cardfile.read(folder, key)
    except cardfile.CardFileError as e:
        return e.why


def flat(text: str) -> str:
    return " ".join(text.split())


# --- the windows, as a person sees and uses them -------------------------------------------------------------------

EXPECTED: list = []  # (is it the window?, its steps): windows waited for, in the order they open
BOXES: list = []  # (title, the window it shows over, its buttons' words) of each message box that waits for a click


def _look():
    """Every 20 ms: a window waited for is handed to its steps; a message box is noted in BOXES; then the
    Credentials window's watch."""
    box = QApplication.activeModalWidget()
    if isinstance(box, QMessageBox) and box.isVisible() and not box.property("noted_by_test"):
        box.setProperty("noted_by_test", True)
        # (the window, found now: the QWindow's Python wrapper goes invalid with the box, the window itself does not)
        under = next((w for w in QApplication.topLevelWidgets() if w.windowHandle() is owner(box)), None)
        BOXES.append((box.windowTitle(), under,
                      {W.plain(b.text()) for b in box.findChildren(QAbstractButton) if b.isVisible()}))
    if W.WATCH is not None and EXPECTED:
        for widget in QApplication.topLevelWidgets():
            if (widget.isVisible() and not widget.property("seen_by_test") and not W.is_credentials(widget)
                    and EXPECTED[0][0](widget)):
                widget.setProperty("seen_by_test", True)
                steps = EXPECTED.pop(0)[1]
                QTimer.singleShot(0, lambda s=steps, w=widget: s(w))  # (not in here: this timer waits while it runs)
                break
    W._look()


@pytest.fixture(autouse=True)
def watch(qtbot, monkeypatch):
    W.WATCH = W.Watch()
    EXPECTED.clear()
    BOXES.clear()
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(
        lambda *a, **k: W.WATCH.said.append("\n".join(map(str, a[1:3]))) or QMessageBox.Ok))
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(_look)
    timer.start()
    yield W.WATCH
    timer.stop()
    EXPECTED.clear()
    left, W.WATCH = W.WATCH.said, None
    assert left == [], f"message boxes no step of the test expected: {left}"


@pytest.fixture
def over(win, monkeypatch) -> list:
    """The window each message box the editor shows (information, warning) shows over, in turn."""
    found = []
    for name in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(
            lambda parent, *a, _shown=getattr(QMessageBox, name), **k: found.append(parent) or _shown(parent, *a, **k)))
    return found


def owner(window):
    """The window a window or box shows over (its transient parent), as the window system has it."""
    return window.windowHandle().transientParent()


def in_colour(label: QLabel, status: str) -> bool:
    """The label's words in the colour the editor gives `status` (canvas.STATUS_COLORS; failed: the red of WRONG)."""
    label.ensurePolished()
    colour = WRONG[0] if status == "failed" else STATUS_COLORS[status]
    return label.palette().color(QPalette.WindowText).rgb() == QColor(colour).rgb()


def label_of(window, text: str) -> QLabel:
    found = [label for label in window.findChildren(QLabel)
             if label.window() is window and label.isVisibleTo(window) and label.text() == text]
    assert len(found) == 1, f"{len(found)} labels show {text!r}"
    return found[0]


def lines(label: QLabel) -> int:
    """How many lines the label's words take, as shown."""
    return label.height() // label.fontMetrics().lineSpacing()


def cards_area(dialog) -> QScrollArea:
    return next(a for a in dialog.findChildren(QScrollArea) if a.window() is dialog)


def red(dialog, said) -> QLabel:
    """The label saying `said` (the words, or a pattern they match whole), shown in red under the cards."""
    found = [t for t in labels(dialog) if (said.fullmatch(t) if isinstance(said, re.Pattern) else t == said)]
    assert len(found) == 1, f"{said!r} is not said; the window shows {labels(dialog)}"
    label = label_of(dialog, found[0])
    area = cards_area(dialog)
    assert in_colour(label, "failed"), f"{found[0]!r} is not said in red"
    assert label.mapTo(dialog, QPoint(0, 0)).y() >= area.mapTo(dialog, QPoint(0, area.height())).y(), found[0]
    return label


def the_eye(dialog) -> QToolButton:
    found = [b for b in dialog.findChildren(QToolButton) if b.window() is dialog and b.isVisibleTo(dialog)]
    assert len(found) == 1, f"{len(found)} eyes show"
    return found[0]


def icon_of(button):
    return button.icon().pixmap(QSize(18, 18)).toImage()


def is_send(widget) -> bool:
    return any(found.window() is widget for found in widget.findChildren(QComboBox, "server"))


def is_new_key_box(widget) -> bool:
    return any(found.window() is widget for found in widget.findChildren(QLineEdit, "new_key"))


def opened(is_it, trigger, steps, what: str, seconds: float = 120):
    """trigger(), then steps(window) in the window it opens (it may wait for you inside trigger, as exec() does), all
    within `seconds`. A window the steps leave open is closed (rejected)."""
    outcome = []

    def run(window):
        try:
            W.activate(window)
            steps(window)
            outcome.append(None)
        except BaseException as e:  # (raised again below, outside Qt)
            outcome.append(e)
        finally:
            if isValid(window) and window.isVisible():
                window.done(0) if hasattr(window, "done") else window.close()

    entry = (is_it, run)
    EXPECTED.append(entry)
    try:
        trigger()
        W.wait_for(lambda: outcome, seconds, what)
    finally:
        if entry in EXPECTED:
            EXPECTED.remove(entry)
    if outcome[0] is not None:
        raise outcome[0]


def in_send_dialog(win, steps, card: str | None = None):
    """Tools > Credentials…, `card` chosen there (else the card chosen as it opens), then Send to server… and
    steps(dialog) in the dialog, which shows over the Credentials window."""
    def in_window(window):
        if card:
            W.choose(window, card)
        opened(is_send, lambda: W.press(window, SEND_TO_SERVER), lambda dialog: over_it(window, dialog, steps),
               "Send to server… opened no Send dialog")

    W.open_credentials(win, in_window)


def over_it(window, dialog, steps):
    assert owner(dialog) is window.windowHandle(), "the Send dialog does not show over the Credentials window"
    steps(dialog)


def shown_field(window, name: str) -> QLineEdit | None:
    found = [e for e in window.findChildren(QLineEdit, name) if e.window() is window and e.isVisibleTo(window)]
    assert len(found) <= 1, f"{len(found)} fields named {name!r} show"
    return found[0] if found else None


def field(window, name: str) -> QLineEdit:
    found = shown_field(window, name)
    assert found is not None, f"no field named {name!r} shows"
    return found


def labels(window) -> list[str]:
    if window is None or not isValid(window):
        return []
    return [label.text() for label in window.findChildren(QLabel)
            if label.window() is window and label.isVisibleTo(window) and label.text()]


def everything(window) -> list[str]:
    """All the window shows in words: labels, buttons and tick boxes, fields, the server list."""
    if not isValid(window):
        return []
    found = labels(window) + [b.text() for b in window.findChildren(QAbstractButton) if b.isVisibleTo(window)]
    found += [e.displayText() for e in window.findChildren(QLineEdit) if e.isVisibleTo(window)]
    found += [c.itemText(i) for c in window.findChildren(QComboBox) for i in range(c.count())]
    return found


def state(dialog) -> str:
    """The State line, once the server has answered."""
    def now():
        found = [label for label in dialog.findChildren(QLabel, "state") if label.window() is dialog]
        return found[0].text() if len(found) == 1 else ""

    W.wait_for(lambda: now() in STATES, 60, f"the State line shows none of {STATES}")
    return now()


def offered(dialog, text: str) -> bool:
    return any(W.plain(b.text()) == text and b.isVisibleTo(dialog) and b.isEnabled()
               for b in dialog.findChildren(QAbstractButton) if b.window() is dialog)


def ticks(dialog) -> dict:
    return {W.plain(b.text()): b for b in dialog.findChildren(QCheckBox)
            if b.window() is dialog and b.isVisibleTo(dialog)}


def tick_only(dialog, names):
    """The cards `names` ticked, every other card that can be unticked unticked (one at a time: unticking a card
    frees the cards it took with it)."""
    for _ in range(len(ticks(dialog)) + 1):
        box = next((b for n, b in ticks(dialog).items() if n not in names and b.isEnabled() and b.isChecked()), None)
        if box is None:
            break
        box.click()
        W.settle()
    for name in names:
        box = ticks(dialog)[name]
        if not box.isChecked():
            box.click()
            W.settle()


def note_of(dialog, box) -> str:
    """What shows to the right of a card's tick box, on its row."""
    top = box.mapTo(dialog, QPoint(0, 0))
    found = []
    for label in dialog.findChildren(QLabel):
        if label.window() is dialog and label.isVisibleTo(dialog) and label.text():
            middle = label.mapTo(dialog, QPoint(0, label.height() // 2))
            if top.y() <= middle.y() <= top.y() + box.height() and middle.x() > top.x():
                found.append(label.text())
    return " ".join(found)


def wait_told(win, window, pattern: str, seconds: float = 90) -> list[str]:
    """Message boxes shown, and the window's labels, until one of them holds `pattern`: all of them."""
    heard, deadline = [], time.monotonic() + seconds
    while True:
        heard.extend(W.messages(win))
        shown = heard + labels(window)
        if any(re.search(pattern, t) for t in shown):
            return shown
        assert time.monotonic() < deadline, f"never told {pattern!r}; told: {shown}"
        QTest.qWait(10)


def wait_new(win, window, before: list[str], seconds: float = 30) -> list[str]:
    """What is told from now on: message boxes, and labels of the window that were not among `before`."""
    heard, deadline = [], time.monotonic() + seconds
    while True:
        heard.extend(W.messages(win))
        new = heard + [t for t in labels(window) if t not in before]
        if new:
            return new
        assert time.monotonic() < deadline, f"nothing was told; the window shows {labels(window)}"
        QTest.qWait(10)


def send(win, dialog) -> str:
    """Send pressed: all that was told until its result."""
    W.press(dialog, "Send")
    return "\n".join(wait_told(win, dialog, re.escape(SENT)))


def tab_to(widget):
    """Tab pressed, as a person presses it, until `widget` has the focus."""
    for _ in range(40):
        if widget.hasFocus():
            return
        QTest.keyClick(QApplication.focusWidget() or widget.window(), Qt.Key_Tab)
        W.settle()
    raise AssertionError(f"Tab never gives {widget.objectName()} the focus")


def enter_in(win, dialog, widget) -> tuple[bool, str]:
    """Enter pressed, as a person presses it, in `widget`, which has the focus: whether the dialog is still open once
    a send's result is told or the dialog has closed, and all that was told (message boxes, the dialog's labels)."""
    assert widget.hasFocus(), f"{widget.objectName()} does not have the focus"
    QTest.keyClick(widget, Qt.Key_Return)
    told = []

    def done():
        told.extend(W.messages(win))
        return any(SENT in t for t in told) or not (isValid(dialog) and dialog.isVisible())

    W.wait_for(done, 90, f"Enter in {widget.objectName()}: the dialog is open and nothing was told")
    return isValid(dialog) and dialog.isVisible(), "\n".join(told + labels(dialog))


def report(text: str, names) -> dict:
    """The cards named on each line of a send's result."""
    found = {}
    for line in text.splitlines():
        head = next((h for h in ("Added", "Replaced", "Left alone") if line.strip().startswith(h + ":")), None)
        if head:
            found[head] = {n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", line)}
    return {h: found.get(h, set()) for h in ("Added", "Replaced", "Left alone")}


def new_key(win, dialog, button: str, first: str, again: str, seen: list | None = None) -> list[str]:
    """`button` pressed in the Send dialog; in the box that asks for the new key, `first` and `again` typed and Enter
    pressed. When the two differ: what was told then. Added to `seen`: the box's title, its words (each with the
    lines it takes), and whether it shows over the Send dialog."""
    told = []

    def steps(box):
        before = labels(box)
        if seen is not None:
            seen.append((box.windowTitle(), {t: lines(label_of(box, t)) for t in before},
                         owner(box) is dialog.windowHandle()))
        W.type_into(field(box, "new_key"), first)
        W.type_into(field(box, "again"), again)
        QTest.keyClick(field(box, "again"), Qt.Key_Return)
        W.settle()
        if first != again:
            told.extend(wait_new(win, box, before))

    opened(is_new_key_box, lambda: W.press(dialog, button), steps, f"{button} opened no box asking the new key", 30)
    return told


def drained(win) -> list[str]:
    """The message boxes shown by now, a second given to one still coming (a box saying it is done may show)."""
    QTest.qWait(1000)
    return W.messages(win)


def pc_cards(win, listed: dict, values: dict):
    """The PC's cards: these besides those it lists (the server's connection's own card)."""
    W.cards(win, {**credentials.cards(win.home.root), **listed}, values)


def told_instead(win, window) -> list[str]:
    """Send to server… pressed when it is to open nothing: the message boxes it showed (a dialog that opened modally
    would be among them, closed by the watch)."""
    W.press(window, SEND_TO_SERVER)
    told = []
    W.wait_for(lambda: told.extend(W.messages(win)) or told, 30, "Send to server… told nothing")
    W.settle()
    told += W.messages(win)
    assert not [w for w in QApplication.topLevelWidgets() if w.isVisible() and is_send(w)], "a Send dialog opened"
    return told


# --- the server ------------------------------------------------------------------------------------------------

@pytest.fixture
def remote(env, server):
    """The server's Taskloom folder (~/.taskloom there), with no cards yet; the PC's keeper setting names the real
    Taskloom as the command there."""
    folder = server.home_path / ".taskloom"
    folder.mkdir()
    keeper(env, command=THERE)
    yield folder
    end(folder)


@pytest.fixture
def drops():
    """A port where something answers as an SSH server begins to, then hangs up: its number."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(0.2)
    stop = threading.Event()

    def serve():
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(10)
                    conn.sendall(b"SSH-2.0-test\r\n")
                    conn.shutdown(socket.SHUT_WR)  # (then all the PC sends is read: it sees the end, not a reset)
                    while conn.recv(4096):
                        pass
            except OSError:
                continue

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield listener.getsockname()[1]
    stop.set()
    thread.join(5)
    listener.close()


NO_ANSWER = (127, "", "sh: 1: taskloom: not found\n")  # (no Taskloom at the command the PC runs there)


def answer(reply: dict) -> tuple[int, str, str]:
    return 0, json.dumps(reply) + "\n", ""


class Stand:
    """Taskloom on the server as the dialog sees it over SSH: what each of `secret status | receive | change-key |
    start-over` answers, as the test sets it."""

    def __init__(self):
        self.replies = {"status": NO_ANSWER}

    def answer(self, command: str, environment: dict, given) -> tuple[int, str, str]:
        given()
        return self.replies.get(command.rsplit(" ", 1)[-1], NO_ANSWER)


# --- the tests -------------------------------------------------------------------------------------------------

@SERVER
@pytest.mark.invariant("SV-7")
def test_a_first_send_chooses_the_servers_key_typed_twice_and_keys_that_differ_are_refused_writing_nothing(
        env, server, remote, win):
    """A7 N, A8 N, C4: a server with no cards: you choose its key, typed twice; typed differently it is refused and
    nothing is written; alike, the cards go, into the folder the keeper setting names for that server, and the PC
    keeps the key. No key change is offered before. The dialog as the design has it: its words, the State in colour,
    the key's eye, what is refused in red under the cards; the cards' area grows with the window."""
    elsewhere = server.home_path / "elsewhere"
    elsewhere.mkdir()
    (env.home / "settings.yaml").write_text(yaml.safe_dump({"keeper": [
        {"connection": "standby", "command": "no-such-taskloom"},
        {"connection": "appserver", "command": THERE, "home": "~/elsewhere"}]}), encoding="utf-8")
    pc_cards(win, LISTED, VALUES)
    result = []

    def steps(dialog):
        assert state(dialog) == NO_CARDS_YET and in_colour(label_of(dialog, NO_CARDS_YET), "running")
        assert dialog.windowTitle() == TITLE
        assert sorted(labels(dialog)) == sorted([INTRO, "Server:", "127.0.0.1", "State:", NO_CARDS_YET, "Key:",
                                                 "Again:", "Cards to send:", NOTE]), labels(dialog)
        assert lines(label_of(dialog, INTRO)) >= 2 and lines(label_of(dialog, NOTE)) >= 2  # (wrapped to the window)
        assert {W.plain(b.text()) for b in dialog.findChildren(QAbstractButton) if b.window() is dialog
                and b.isVisibleTo(dialog) and not isinstance(b, (QCheckBox, QToolButton))} == {
            "Close", "Change key…", "Start over…", "Send"}
        area = cards_area(dialog)
        assert area.frameWidth() == 0  # (the cards on the window's own colour)
        dialog.resize(dialog.width() + 300, dialog.height() + 200)
        W.settle()
        assert not area.verticalScrollBar().isVisible() and not area.horizontalScrollBar().isVisible()
        key, again = field(dialog, "key"), field(dialog, "again")
        assert key.echoMode() == again.echoMode() == QLineEdit.Password
        assert not offered(dialog, "Change key…")
        tick_only(dialog, ["REPORTS"])

        W.press(dialog, "Send")
        red(dialog, "Type a key: an empty key cannot be chosen. Nothing was sent.")
        W.type_into(key, KEY)
        W.type_into(again, OTHER_KEY)
        eye = the_eye(dialog)
        assert eye.autoRaise() and eye.toolTip() == SHOW_KEY and W.dots(key.displayText())
        shut = icon_of(eye)
        eye.click()
        W.settle()
        assert (key.displayText(), again.displayText(), eye.toolTip()) == (KEY, OTHER_KEY, HIDE_KEY)
        assert icon_of(eye) != shut
        eye.click()
        W.settle()
        assert W.dots(key.displayText()) and W.dots(again.displayText()) and eye.toolTip() == SHOW_KEY
        assert icon_of(eye) == shut
        W.press(dialog, "Send")
        red(dialog, "The two keys differ: type the same key in both. Nothing was sent.")
        assert not cardfile.exists(elsewhere) and credentials.server_key("appserver") is None
        W.type_into(again, KEY)
        result.append(send(win, dialog))
        assert credentials.server_key("appserver") == KEY
        assert shown_field(dialog, "key") is None and shown_field(dialog, "again") is None
        assert state(dialog) == NOT_RUNNING

        credentials.set_server_key("appserver", OTHER_KEY)  # (a key the server does not take: the PC asks for its own)
        W.press(dialog, "Send")
        red(dialog, "wrong key: it is not the key of appserver's cards; type its key in Key. Nothing was changed.")
        W.type_into(field(dialog, "key"), KEY)
        assert W.dots(field(dialog, "key").displayText()), field(dialog, "key").displayText()
        send(win, dialog)

    in_send_dialog(win, steps, card="MAIL")

    assert report(result[0], [*LISTED, "appserver"]) == {"Added": {"REPORTS", "WAREHOUSE"}, "Replaced": set(),
                                                          "Left alone": set()}, result[0]
    assert opened_with(elsewhere, KEY) == there(LISTED, VALUES, ["REPORTS", "WAREHOUSE"])
    assert not cardfile.exists(remote)
    assert credentials.server_key("appserver") == KEY


@SERVER
@pytest.mark.invariant("SV-7")
def test_undo_in_the_key_gives_nothing_back_once_you_left_the_field_also_while_its_eye_shows_it(env, remote, win):
    """A server with no cards, the eye open on its key: Undo takes back what you type in Key while you are in it; once
    you went to Again and came back, Undo leaves the key as you left it."""
    pc_cards(win, LISTED, VALUES)
    seen = []

    def steps(dialog):
        the_eye(dialog).click()
        key, again = field(dialog, "key"), field(dialog, "again")
        W.activate(dialog)
        QTest.mouseClick(key, Qt.LeftButton)
        QTest.keyClicks(key, "abc")
        QTest.keyClick(key, Qt.Key_Backspace)
        QTest.keyClick(key, Qt.Key_Z, Qt.ControlModifier)
        W.settle()
        seen.append(key.displayText())
        for clicked in (again, key):
            QTest.mouseClick(clicked, Qt.LeftButton)
            W.settle()
        QTest.keyClick(key, Qt.Key_Z, Qt.ControlModifier)
        W.settle()
        seen.append(key.displayText())
        key.clear()

    in_send_dialog(win, steps)

    assert seen == ["abc", "abc"]


@SERVER
@pytest.mark.invariant("SV-7")
def test_enter_presses_send_not_close_in_the_second_key_field_and_on_the_server_list(env, remote, win):
    """Enter does what Send does: a server with no cards, cards ticked and its key typed in Key and Again, Enter in
    Again sends them, and the dialog stays open, telling what was added; then, the PC keeping the key, Enter on the
    server list sends the card ticked next."""
    pc_cards(win, LISTED, VALUES)
    result = []

    def steps(dialog):
        assert state(dialog) == NO_CARDS_YET
        tick_only(dialog, ["REPORTS"])
        W.type_into(field(dialog, "key"), KEY)
        again = field(dialog, "again")
        W.type_into(again, KEY)
        QTest.mouseClick(again, Qt.LeftButton)
        still_open, told = enter_in(win, dialog, again)
        assert still_open and SENT in told, (
            f"Enter in Again: the dialog is {'open' if still_open else 'closed'}, the server's file "
            f"{'written' if cardfile.exists(remote) else 'not written'}; told: {told!r}")
        result.append(told)
        assert opened_with(remote, KEY) == there(LISTED, VALUES, ["REPORTS", "WAREHOUSE"])
        assert credentials.server_key("appserver") == KEY and shown_field(dialog, "key") is None

        tick_only(dialog, ["MAIL"])
        server = next(c for c in dialog.findChildren(QComboBox, "server") if c.window() is dialog)
        tab_to(server)
        still_open, told = enter_in(win, dialog, server)
        assert still_open and SENT in told, (
            f"Enter on the server list: the dialog is {'open' if still_open else 'closed'}; told: {told!r}")
        result.append(told)

    in_send_dialog(win, steps)

    names = [*LISTED, "appserver"]
    assert report(result[0], names) == {"Added": {"REPORTS", "WAREHOUSE"}, "Replaced": set(),
                                        "Left alone": set()}, result[0]
    assert report(result[1], names) == {"Added": {"MAIL"}, "Replaced": set(),
                                        "Left alone": {"REPORTS", "WAREHOUSE"}}, result[1]
    assert opened_with(remote, KEY) == there(LISTED, VALUES, ["REPORTS", "WAREHOUSE", "MAIL"])


@SERVER
@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-9")
def test_send_uses_the_kept_key_asking_nothing_and_says_which_cards_were_added_replaced_and_left_alone(
        env, remote, win, over):
    """The mockup's send: only ssh connections are offered, with the host; the card chosen in the Credentials window,
    REPORTS, is ticked, and so is WAREHOUSE, which it takes its values from; the server's WAREHOUSE is replaced whole,
    MAIL and ARCHIVE left alone, as the box over the dialog says. No key or value shows anywhere."""
    with open(env.home / "connections.yaml", "a", encoding="utf-8") as f:
        f.write("warehouse-db:\n  kind: jdbc\n  driver: org.h2.Driver\n  url: 'jdbc:h2:mem:warehouse'\n  username: sa\n")
    cardfile.write(remote, BEFORE, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    secrets = [KEY, *VALUES.values(), *(v for card in BEFORE.values() for v in card["values"].values())]
    result, seen, dialogs = [], [], []

    def steps(dialog):
        dialogs.append(dialog)
        server = next(c for c in dialog.findChildren(QComboBox, "server") if c.window() is dialog)
        assert [server.itemText(i) for i in range(server.count())] == ["appserver"]
        assert any("127.0.0.1" in t for t in labels(dialog)), labels(dialog)
        assert state(dialog) == NOT_RUNNING
        assert shown_field(dialog, "key") is None and shown_field(dialog, "again") is None
        assert {name for name, box in ticks(dialog).items() if box.isChecked()} == {"REPORTS", "WAREHOUSE"}
        warehouse = ticks(dialog)["WAREHOUSE"]
        assert warehouse.isChecked() and not warehouse.isEnabled()
        assert note_of(dialog, warehouse) == "sent too: REPORTS takes its values from it"
        seen.extend(everything(dialog))
        result.append(send(win, dialog))
        seen.extend(everything(dialog))

    in_send_dialog(win, steps, card="REPORTS")

    assert ("Sent to appserver\nappserver has the cards you sent.\n\nAdded: REPORTS, which it did not have.\n"
            "Replaced: WAREHOUSE, which it had; now as on this PC.\n"
            "Left alone: MAIL, ARCHIVE, which it has and you did not send.") in result[0], result[0]
    assert over == dialogs
    assert report(result[0], [*LISTED, *BEFORE, "appserver"]) == {
        "Added": {"REPORTS"}, "Replaced": {"WAREHOUSE"}, "Left alone": {"MAIL", "ARCHIVE"}}, result[0]
    assert opened_with(remote, KEY) == {**BEFORE, **there(LISTED, VALUES, ["REPORTS", "WAREHOUSE"])}
    shown = "\n".join(seen + [result[0]])
    assert [s for s in secrets if s in shown] == []


CHAIN = {
    "DEFAULT": {"uses": "UAT", "rows": {"user": None, "archive": "PROD.password"}},
    "UAT": {"uses": None, "rows": {"host": None, "password": None}},
    "PROD": {"uses": None, "rows": {"password": None}},
    "NIGHTLY": {"uses": None, "rows": {"token": None, "batch": "BATCH.password"}},
    "BATCH": {"uses": "XXXX", "rows": {"password": None}},
    "XXXX": {"uses": None, "rows": {"host": None}},
    "LONER": {"uses": None, "rows": {"pin": None}},
}
CHAIN_VALUES = {"DEFAULT.user": "svc_default", "UAT.host": "uat-db.example.test", "UAT.password": "made-up-pass-6",
                "PROD.password": "made-up-pass-7", "NIGHTLY.token": "made-up-token-8",
                "BATCH.password": "made-up-pass-9", "XXXX.host": "base-db.example.test", "LONER.pin": "made-up-pin-10"}
OPS = {"OPS": {"uses": None, "rows": {"token": None}, "values": {"token": "ops-token-11"}}}


@SERVER
@pytest.mark.invariant("SV-7")
def test_a_ticked_card_sends_the_cards_it_takes_from_or_points_at_and_theirs_in_turn(env, remote, win):
    """G1: DEFAULT takes its values from UAT and a row of it points at PROD's; NIGHTLY's row points at BATCH's, which
    takes its values from XXXX: all are sent, and shown ticked and fixed while a card that needs them is ticked. With
    DEFAULT alone ticked, NIGHTLY's cards are free and say nothing (a card that takes from none needs no other)."""
    cardfile.write(remote, OPS, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, CHAIN, CHAIN_VALUES)
    result = []

    def steps(dialog):
        state(dialog)
        tick_only(dialog, ["DEFAULT", "NIGHTLY"])
        for name in ("UAT", "PROD", "BATCH", "XXXX"):
            box = ticks(dialog)[name]
            assert box.isChecked() and not box.isEnabled(), name
        assert {name: note_of(dialog, ticks(dialog)[name]) for name in ("UAT", "PROD", "BATCH", "XXXX")} == {
            "UAT": "sent too: DEFAULT takes its values from it",
            "PROD": "sent too: DEFAULT.archive takes its value from it",
            "BATCH": "sent too: NIGHTLY.batch takes its value from it",
            "XXXX": "sent too: BATCH takes its values from it"}
        loner = ticks(dialog)["LONER"]
        assert loner.isEnabled() and not loner.isChecked() and note_of(dialog, loner) == ""

        ticks(dialog)["DEFAULT"].click()
        W.settle()
        for name in ("UAT", "PROD"):
            box = ticks(dialog)[name]
            assert box.isEnabled() and note_of(dialog, box) == "", name
        for name in ("BATCH", "XXXX"):
            box = ticks(dialog)[name]
            assert box.isChecked() and not box.isEnabled(), name
        tick_only(dialog, ["DEFAULT"])
        for name in ("NIGHTLY", "BATCH", "XXXX"):
            box = ticks(dialog)[name]
            assert box.isEnabled() and not box.isChecked() and note_of(dialog, box) == "", name
        tick_only(dialog, ["DEFAULT", "NIGHTLY"])
        result.append(send(win, dialog))

    in_send_dialog(win, steps)

    sent = ["DEFAULT", "UAT", "PROD", "NIGHTLY", "BATCH", "XXXX"]
    assert report(result[0], [*CHAIN, *OPS, "appserver"]) == {"Added": set(sent), "Replaced": set(),
                                                               "Left alone": {"OPS"}}, result[0]
    assert opened_with(remote, KEY) == {**OPS, **there(CHAIN, CHAIN_VALUES, sent)}


def stops(bar) -> list[int]:
    """Where a scroll bar can be put, a page apart, from its start to its end."""
    return [*range(bar.minimum(), bar.maximum(), max(bar.pageStep(), 1)), bar.maximum()]


def notes_seen(dialog) -> dict:
    """What can be seen of each note on a card's row, scrolling the cards' area where you will: all its words, or the
    first of them followed by "…"."""
    area = cards_area(dialog)
    bars = (area.horizontalScrollBar(), area.verticalScrollBar())
    notes = [label for label in area.findChildren(QLabel) if label.isVisibleTo(dialog) and label.text()]
    seen = {label: QRegion() for label in notes}
    for x in stops(bars[0]):
        for y in stops(bars[1]):
            bars[0].setValue(x)
            bars[1].setValue(y)
            for label in notes:
                seen[label] += label.visibleRegion()
    bars[0].setValue(0)
    bars[1].setValue(0)
    found = {}
    for label in notes:
        text, metrics, inside = label.text(), label.fontMetrics(), label.contentsRect()
        words = QRect(inside.x(), inside.center().y() - metrics.height() // 2, metrics.horizontalAdvance(text),
                      metrics.height())  # (where its words are drawn: on the left, in the middle)
        if QRegion(words).subtracted(seen[label]).isEmpty():
            found[text] = text
        else:
            width = seen[label].intersected(QRegion(words)).boundingRect().right() + 1 - words.x()
            found[text] = next(text[:n] for n in range(len(text), -1, -1)
                               if metrics.horizontalAdvance(text[:n]) <= width) + "…"
    return found


@SERVER
@pytest.mark.invariant("SV-7")
def test_every_note_on_a_cards_row_shows_whole_in_the_window_as_it_opens_and_made_narrow(env, remote, win):
    """Why a card is sent too, said on its row once the cards that need it are ticked, can be read whole, the cards'
    area scrolled to it if need be: in the window at the size it opens at, and made as narrow as it goes."""
    pc_cards(win, CHAIN, CHAIN_VALUES)
    notes = ["sent too: DEFAULT takes its values from it", "sent too: DEFAULT.archive takes its value from it",
             "sent too: NIGHTLY.batch takes its value from it", "sent too: BATCH takes its values from it"]
    seen = {}

    def steps(dialog):
        state(dialog)
        tick_only(dialog, ["DEFAULT", "NIGHTLY"])
        seen["as it opens"] = notes_seen(dialog)
        dialog.resize(0, dialog.height())
        W.settle()
        seen["narrow"] = notes_seen(dialog)

    in_send_dialog(win, steps)

    assert seen == {size: {note: note for note in notes} for size in ("as it opens", "narrow")}, seen


@SERVER
@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("pc_key", [None, OTHER_KEY], ids=["no key", "wrong key"])
def test_the_key_is_asked_when_the_pc_has_none_or_a_wrong_one_and_typing_it_also_unlocks_the_scheduler(
        env, remote, win, pc_key):
    """G5, A7 L: the server's scheduler, started by hand there, is locked. The PC keeps no key for the server (the
    Key field shows at once), or a wrong one (it shows once the send is answered "wrong key"). A wrong key changes
    nothing; the right one sends the cards, the PC keeps it, and the scheduler is unlocked."""
    cardfile.write(remote, BEFORE, KEY)
    if pc_key:
        credentials.set_server_key("appserver", pc_key)
    pc_cards(win, LISTED, VALUES)
    sealed = (remote / cardfile.NAME).read_bytes()
    by_hand = by_hand_there(env, remote)
    result = []

    def steps(dialog):
        assert state(dialog) == LOCKED and in_colour(label_of(dialog, LOCKED), "running")
        if pc_key is None:
            W.type_into(field(dialog, "key"), OTHER_KEY)
        else:
            assert shown_field(dialog, "key") is None
        tick_only(dialog, ["MAIL"])
        W.press(dialog, "Send")
        told = wait_told(win, dialog, "wrong key")
        assert not [t for t in told if SENT in t], told
        assert (remote / cardfile.NAME).read_bytes() == sealed and credentials.server_key("appserver") == pc_key
        W.wait_for(lambda: shown_field(dialog, "key") is not None, 30, "after `wrong key` no Key field shows")
        key = field(dialog, "key")
        W.type_into(key, KEY)
        assert key.echoMode() == QLineEdit.Password and W.dots(key.displayText()), key.displayText()
        result.append(send(win, dialog))
        assert state(dialog) == UNLOCKED and in_colour(label_of(dialog, UNLOCKED), "success")

    try:
        assert waited(lambda: beat(remote).endswith(" locked"), 30), beat(remote)
        in_send_dialog(win, steps)

        assert report(result[0], [*LISTED, *BEFORE, "appserver"])["Replaced"] == {"MAIL"}, result[0]
        assert opened_with(remote, KEY) == {**BEFORE, **there(LISTED, VALUES, ["MAIL"])}
        assert credentials.server_key("appserver") == KEY
        assert unlocked(remote), beat(remote)
    finally:
        end(remote, by_hand)


@SERVER
@pytest.mark.invariant("SV-11")
@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("current", ["kept", "typed"])
def test_change_key_needs_the_current_key_seals_the_file_again_and_the_pc_keeps_the_new_one(env, remote, win, over,
                                                                                             current):
    """A8 L/U: the current key is the one the PC keeps, or typed in the Key field when it keeps none; the new one is
    typed twice, in a box over the dialog saying what it does (differently: refused, nothing changes). After it the
    old key gets "wrong key"."""
    cardfile.write(remote, BEFORE, KEY)
    if current == "kept":
        credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    kept = KEY if current == "kept" else None
    dialogs, seen = [], []
    text = "The new key of appserver's cards, typed twice: its file is sealed again with it, and this PC keeps it."

    def steps(dialog):
        dialogs.append(dialog)
        assert state(dialog) == NOT_RUNNING
        if current == "typed":
            W.type_into(field(dialog, "key"), KEY)
        told = new_key(win, dialog, "Change key…", NEW_KEY, OTHER_NEW_KEY, seen)
        assert told == ["The two keys differ: type the same key in both."], told
        assert seen[0][0] == "Change the key of appserver" and seen[0][2], seen
        assert sorted(seen[0][1]) == sorted([text, "New key:", "Again:"]) and seen[0][1][text] >= 2, seen
        assert opened_with(remote, KEY) == BEFORE and credentials.server_key("appserver") == kept
        new_key(win, dialog, "Change key…", NEW_KEY, NEW_KEY)
        W.wait_for(lambda: credentials.server_key("appserver") == NEW_KEY, 60, "the PC does not keep the new key")
        assert drained(win) == ["Key changed\nappserver's cards have the new key, and this PC keeps it."]

    in_send_dialog(win, steps)

    assert over == dialogs
    assert opened_with(remote, NEW_KEY) == BEFORE
    assert opened_with(remote, KEY) == "wrong-key"


@SERVER
@pytest.mark.invariant("SV-11")
def test_start_over_asks_first_then_replaces_the_servers_file_with_a_new_key_and_its_old_cards_are_gone(
        env, remote, win, over):
    """G7 from the PC: the server's key is lost (the PC keeps none, nobody knows it). Start over asks first, in a box
    over the dialog; cancelled, nothing changes; confirmed, the ticked cards are the server's only cards, under a new
    key typed twice, which the PC keeps."""
    cardfile.write(remote, BEFORE, LOST_KEY)
    pc_cards(win, LISTED, VALUES)
    sealed = (remote / cardfile.NAME).read_bytes()
    titled = "" if sys.platform == "darwin" else "Start over"  # (macOS shows a box with no title: Qt leaves it out)
    question = "\n".join(filter(None, [titled, "Start over on appserver? The server's cards will be gone and cannot be "
                                       "recovered: it gets only the cards ticked here, under a new key."]))
    text = "The new key of appserver's cards, typed twice; this PC keeps it."
    dialogs, seen = [], []

    def steps(dialog):
        dialogs.append(dialog)
        assert state(dialog) == NOT_RUNNING
        tick_only(dialog, ["MAIL"])
        asked = W.answer_next_box("Cancel")
        W.press(dialog, "Start over…")
        W.wait_for(lambda: asked, 30, "Start over… asked nothing first")
        assert asked == [question] and CONFIRM in flat(asked[0]), asked
        W.settle()
        assert (remote / cardfile.NAME).read_bytes() == sealed and credentials.server_key("appserver") is None

        asked = W.answer_next_box("Start over")
        new_key(win, dialog, "Start over…", NEW_KEY, NEW_KEY, seen)
        assert asked == [question], asked
        assert BOXES == [(titled, dialog, {"Start over", "Cancel"})] * 2, BOXES
        assert [(title, sorted(words), over_dialog) for title, words, over_dialog in seen] == [
            ("Start over on appserver", sorted([text, "New key:", "Again:"]), True)], seen
        W.wait_for(lambda: credentials.server_key("appserver") == NEW_KEY, 60, "the PC does not keep the new key")
        assert drained(win) == [
            "Started over on appserver\nappserver has only the cards you sent, under the new key, which this PC keeps."]

    in_send_dialog(win, steps)

    assert over == dialogs
    assert opened_with(remote, NEW_KEY) == there(LISTED, VALUES, ["MAIL"])
    assert opened_with(remote, LOST_KEY) == "wrong-key"


@SERVER
@pytest.mark.invariant("SV-7")
def test_with_changes_not_saved_send_asks_to_save_first_and_sends_what_is_saved_after(env, remote, win, over):
    """G3: a value changed and not saved, still being typed (the box not left): Send to server… says to save first,
    in a box over the Credentials window, and sends nothing; saved, the new value is what the server gets."""
    cardfile.write(remote, BEFORE, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    sealed = (remote / cardfile.NAME).read_bytes()
    changed = "made-up-pass-12"

    def change_then_send(window):
        W.choose(window, "MAIL")
        box = W.value_box(W.row(window, "password"))
        QTest.mouseClick(box, Qt.LeftButton)
        QTest.keyClick(box, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(box, changed)
        told = told_instead(win, window)
        assert told == ["Send to server\n" + UNSAVED], told
        assert over == [window]
        assert (remote / cardfile.NAME).read_bytes() == sealed
        W.press(window, "Save")

    W.open_credentials(win, change_then_send)

    def steps(dialog):
        state(dialog)
        tick_only(dialog, ["MAIL"])
        send(win, dialog)

    in_send_dialog(win, steps)

    assert opened_with(remote, KEY)["MAIL"]["values"] == {"username": VALUES["MAIL.username"], "password": changed}


@pytest.mark.invariant("SV-7")
def test_with_no_ssh_connection_send_says_to_add_one_and_opens_nothing(env, win, credential_store, over):
    """G4: Connections has a database and no server. A card with a row holding no value yet is no change not saved."""
    (env.home / "connections.yaml").write_text(
        "warehouse-db:\n  kind: jdbc\n  driver: org.h2.Driver\n  url: 'jdbc:h2:mem:warehouse'\n  username: sa\n",
        encoding="utf-8")
    pc_cards(win, {**LISTED, "SPARE": {"uses": None, "rows": {"pin": None}}}, VALUES)
    before = W.files(win, credential_store)

    def steps(window):
        told = told_instead(win, window)
        assert told == ["Send to server\n" + NO_SERVER], told
        assert over == [window]

    W.open_credentials(win, steps)

    assert W.files(win, credential_store) == before


def store_says() -> str:
    """What the credential store says when it cannot be used (as the tests' store does in its unavailable mode)."""
    try:
        credentials.server_key("appserver")
    except credentials.CredentialError as e:
        return str(e)
    raise AssertionError("the credential store answered")


def choose_server(dialog, name: str):
    server = next(c for c in dialog.findChildren(QComboBox, "server") if c.window() is dialog)
    server.setCurrentIndex(server.findText(name))
    W.settle()


@pytest.mark.invariant("SV-7")
def test_a_server_that_cannot_be_reached_is_named_with_why_and_nothing_changes(env, win, credential_store, drops,
                                                                               monkeypatch, over):
    """G4: each server's connection leads nowhere: nothing listens at its port, what answers there hangs up at once,
    it names no host. Each, when chosen, is named in red with why; so is a credential store that cannot be used, and
    then nothing can be sent. A connections file with a mistake: Send to server… says so, and where, and opens
    nothing. Nothing is sent or kept."""
    port = closed_port()
    (env.home / "connections.yaml").write_text(
        f"appserver:\n  kind: ssh\n  host: 127.0.0.1\n  port: {port}\n  username: {USER}\n"
        f"  password: 'secret:appserver.password'\n"
        f"backup:\n  kind: ssh\n  host: 127.0.0.1\n  port: {drops}\n  username: {USER}\n  password: {PASSWORD}\n"
        f"nohost:\n  kind: ssh\n  username: {USER}\n  password: {PASSWORD}\n", encoding="utf-8")
    Home(env.home).set_secret("appserver.password", PASSWORD)
    pc_cards(win, LISTED, VALUES)
    before = W.files(win, credential_store)

    def in_window(window):
        monkeypatch.setenv("TEST_CREDENTIAL_STORE_MODE", "unavailable")
        cannot = store_says()

        def steps(dialog):
            said = red(dialog, cannot)
            assert sorted(t for t in labels(dialog) if not t.startswith("sent too: ")) == sorted(
                [INTRO, "Server:", "127.0.0.1", "State:", "Cards to send:", NOTE, cannot]), labels(dialog)
            assert [b for b in ("Send", "Change key…", "Start over…") if offered(dialog, b)] == []
            monkeypatch.delenv("TEST_CREDENTIAL_STORE_MODE")
            choose_server(dialog, "backup")
            red(dialog, "Cannot reach backup: EOFError; nothing was sent")
            choose_server(dialog, "nohost")
            red(dialog, "Cannot reach nohost: SSH connection needs 'host'; nothing was sent")
            assert sorted(t for t in labels(dialog) if not t.startswith("sent too: ")) == sorted(
                [INTRO, "Server:", "State:", "Cards to send:", NOTE, said.text()]), labels(dialog)
            choose_server(dialog, "appserver")
            red(dialog, re.compile(rf"Cannot reach appserver: \[Errno None\] Unable to connect to port {port} on "
                                   r"127\.0\.0\.1; nothing was sent"))

        opened(is_send, lambda: W.press(window, SEND_TO_SERVER), lambda dialog: over_it(window, dialog, steps),
               "Send to server… opened no Send dialog")
        with open(env.home / "connections.yaml", "a", encoding="utf-8") as f:
            f.write("broken:\n  host: 127.0.0.1\n")
        told = told_instead(win, window)
        assert told == [f"Send to server\nconnections.yaml: connection 'broken' needs a 'kind'\n\nIt is in "
                        f"{win.home.root}: put it right, then try again."], told
        assert over == [window]

    W.open_credentials(win, in_window)

    assert W.files(win, credential_store) == before
    assert credentials.server_key("appserver") is None


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-11")
def test_what_the_server_refuses_or_fails_to_answer_is_said_in_red_with_why_and_what_became_of_its_file(
        env, win, monkeypatch, over):
    """Taskloom on the server stands in (it answers as the test sets it): with no card on the PC, nothing to send;
    then a reply that never comes, to each of Send, Change key… and Start over…; a refusal; "wrong key" and no key
    typed; a credential store that cannot be used, before a send and after the server took a key; a connection lost on
    the way; a server gone. Each is said in red under the cards, word for word, with what became of its file."""
    stand = Stand()
    (env.root / "server").mkdir()
    srv = SSHTestServer(env.root / "server", port=own_port(), answer=stand.answer).start()
    stopped = []
    (env.home / "connections.yaml").write_text("".join(
        f"{name}:\n  kind: ssh\n  host: 127.0.0.1\n  port: {srv.port}\n  username: {USER}\n  password: {PASSWORD}\n"
        for name in ("appserver", "standby")), encoding="utf-8")
    no_answer = "Taskloom on the server did not answer (sh: 1: taskloom: not found)"
    newer = (f"/home/{USER}/.taskloom/{cardfile.NAME} was made by a newer Taskloom: this one (0.1.0) cannot read it; "
             "update Taskloom here")

    def no_cards(dialog):
        red(dialog, f"Cannot reach appserver: {no_answer}; nothing was sent")
        stand.replies["status"] = answer({"ok": True, "file": False, "scheduler": "none"})
        choose_server(dialog, "standby")
        choose_server(dialog, "appserver")
        assert state(dialog) == NO_CARDS_YET and ticks(dialog) == {}
        W.press(dialog, "Send")
        red(dialog, "Tick the cards to send.")

    def steps(dialog):
        assert state(dialog) == NOT_RUNNING and shown_field(dialog, "key") is None
        tick_only(dialog, ["MAIL"])
        width = dialog.width()
        W.press(dialog, "Send")
        said = red(dialog, f"Sending to appserver failed: {no_answer}. Its file is as it was, or has all you sent: "
                           "send again to be sure.")
        W.settle()
        assert dialog.width() == width and lines(said) >= 2  # (long words wrap: the window keeps its width)
        stand.replies["receive"] = answer({"ok": False, "why": "newer", "message": newer})
        W.press(dialog, "Send")
        red(dialog, f"appserver: {newer}")
        new_key(win, dialog, "Change key…", NEW_KEY, NEW_KEY)
        red(dialog, f"Changing the key on appserver failed: {no_answer}. Its file has the old key or the new one.")
        W.answer_next_box("Start over")
        new_key(win, dialog, "Start over…", NEW_KEY, NEW_KEY)
        red(dialog, f"Starting over on appserver failed: {no_answer}. Its file is as it was, or has only the cards "
                    "you sent: start over again to be sure.")
        assert credentials.server_key("appserver") == KEY

        monkeypatch.setenv("TEST_CREDENTIAL_STORE_MODE", "unavailable")
        cannot = store_says()
        W.press(dialog, "Send")
        red(dialog, cannot)
        monkeypatch.delenv("TEST_CREDENTIAL_STORE_MODE")
        stand.replies["receive"] = answer({"ok": False, "why": "wrong-key", "message": "wrong key"})
        W.press(dialog, "Send")
        red(dialog, "wrong key: it is not the key of appserver's cards; type its key in Key. Nothing was changed.")
        W.press(dialog, "Send")
        red(dialog, "Type the key of appserver's cards in Key.")
        W.type_into(field(dialog, "key"), KEY)
        monkeypatch.setenv("TEST_CREDENTIAL_STORE_MODE", "unavailable")
        W.press(dialog, "Send")
        red(dialog, f"{cannot}; nothing was sent")
        W.answer_next_box("Start over")
        new_key(win, dialog, "Start over…", NEW_KEY, NEW_KEY)
        red(dialog, f"{cannot}; nothing was sent")
        tick_only(dialog, ["EMPTY"])  # (a card with no values: sent with the store unusable)
        stand.replies["receive"] = answer({"ok": True, "added": ["EMPTY"], "replaced": [], "left_alone": [],
                                           "scheduler": "none"})
        send(win, dialog)
        red(dialog, f"appserver took the key, but this PC cannot keep it ({cannot}): type it here next time.")
        monkeypatch.delenv("TEST_CREDENTIAL_STORE_MODE")

        tick_only(dialog, ["MAIL"])
        sendall = paramiko.Channel.sendall
        monkeypatch.setattr(paramiko.Channel, "sendall", lambda *a: (_ for _ in ()).throw(OSError("Socket is closed")))
        W.press(dialog, "Send")
        monkeypatch.setattr(paramiko.Channel, "sendall", sendall)
        red(dialog, "Sending to appserver failed: Socket is closed. Its file is as it was, or has all you sent: send "
                    "again to be sure.")
        srv.stop()
        stopped.append(srv)
        W.press(dialog, "Send")
        red(dialog, re.compile(rf"Cannot reach appserver: \[Errno None\] Unable to connect to port {srv.port} on "
                               r"127\.0\.0\.1; nothing was sent"))

    try:
        in_send_dialog(win, no_cards)
        stand.replies["status"] = answer({"ok": True, "file": True, "scheduler": "none"})
        pc_cards(win, {**LISTED, "EMPTY": {"uses": None, "rows": {}}}, VALUES)
        credentials.set_server_key("appserver", KEY)
        dialogs = []
        in_send_dialog(win, lambda dialog: dialogs.append(dialog) or steps(dialog))
    finally:
        if not stopped:
            srv.stop()

    assert over == dialogs  # (the one send done: its box shows over the dialog)
    assert credentials.server_key("appserver") == KEY


PROMISES = REPO / "docs" / "promises" / "server-credentials.yaml"


@pytest.mark.invariant("SV-13")
def test_the_credentials_docs_state_the_limits_of_the_servers_file_in_the_agreed_sentence():
    """SV-13: the sentence agreed in the promise, word for word, in the guide's section on credentials."""
    row = yaml.safe_load(PROMISES.read_text(encoding="utf-8"))["rows"]["SV-13"]
    agreed = re.fullmatch(r'The docs state the limits in this sentence: "(.+)"', flat(row))
    assert agreed, row
    text = GUIDE.read_text(encoding="utf-8")
    lines = text.splitlines()
    on_credentials = [flat(section(text, i)) for i, _ in headings(lines) if "credentials" in lines[i].lower()]

    assert on_credentials, "the guide has no section on credentials"
    assert any(agreed.group(1) in s for s in on_credentials), agreed.group(1)

