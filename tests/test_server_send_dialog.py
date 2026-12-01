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

import os
import re
import shlex
import sys
import time

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QLabel, QLineEdit,  # noqa: E402
                               QMessageBox)
from shiboken6 import isValid  # noqa: E402

import test_credentials_window as W  # noqa: E402
from conftest import REPO  # noqa: E402
from sshserver import PASSWORD, free_port  # noqa: E402
from taskloom import cardfile, credentials  # noqa: E402
from taskloom.config import Home  # noqa: E402
from test_credentials_gaps import GUIDE, headings, section  # noqa: E402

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
CANNOT_REACH = r"Cannot reach appserver: .+; nothing was sent"
CONFIRM = "The server's cards will be gone and cannot be recovered"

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


def _look():
    """Every 20 ms: a window waited for is handed to its steps; then the Credentials window's watch."""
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


def is_send(widget) -> bool:
    return any(found.window() is widget for found in widget.findChildren(QComboBox, "server"))


def is_new_key_box(widget) -> bool:
    return any(found.window() is widget for found in widget.findChildren(QLineEdit, "new_key"))


def opened(is_it, trigger, steps, what: str):
    """trigger(), then steps(window) in the window it opens (it may wait for you inside trigger, as exec() does). A
    window the steps leave open is closed (rejected)."""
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
        W.wait_for(lambda: outcome, 120, what)
    finally:
        if entry in EXPECTED:
            EXPECTED.remove(entry)
    if outcome[0] is not None:
        raise outcome[0]


def in_send_dialog(win, steps):
    """Tools > Credentials…, then Send to server… and steps(dialog) in the dialog."""
    def in_window(window):
        opened(is_send, lambda: W.press(window, SEND_TO_SERVER), steps, "Send to server… opened no Send dialog")

    W.open_credentials(win, in_window)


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


def report(text: str, names) -> dict:
    """The cards named on each line of a send's result."""
    found = {}
    for line in text.splitlines():
        head = next((h for h in ("Added", "Replaced", "Left alone") if line.strip().startswith(h + ":")), None)
        if head:
            found[head] = {n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", line)}
    return {h: found.get(h, set()) for h in ("Added", "Replaced", "Left alone")}


def new_key(win, dialog, button: str, first: str, again: str) -> list[str]:
    """`button` pressed in the Send dialog; in the box that asks for the new key, `first` and `again` typed and Enter
    pressed. When the two differ: what was told then."""
    told = []

    def steps(box):
        before = labels(box)
        W.type_into(field(box, "new_key"), first)
        W.type_into(field(box, "again"), again)
        QTest.keyClick(field(box, "again"), Qt.Key_Return)
        W.settle()
        if first != again:
            told.extend(wait_new(win, box, before))

    opened(is_new_key_box, lambda: W.press(dialog, button), steps, f"{button} opened no box asking the new key")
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


# --- the tests -------------------------------------------------------------------------------------------------

@SERVER
@pytest.mark.invariant("SV-7")
def test_a_first_send_chooses_the_servers_key_typed_twice_and_keys_that_differ_are_refused_writing_nothing(
        env, remote, win):
    """A7 N, A8 N, C4: a server with no cards: you choose its key, typed twice; typed differently it is refused and
    nothing is written; alike, the cards go and the PC keeps the key. No key change is offered before."""
    pc_cards(win, LISTED, VALUES)
    result = []

    def steps(dialog):
        assert state(dialog) == NO_CARDS_YET
        key, again = field(dialog, "key"), field(dialog, "again")
        assert key.echoMode() == again.echoMode() == QLineEdit.Password
        assert not offered(dialog, "Change key…")
        tick_only(dialog, ["REPORTS"])
        before = labels(dialog)
        W.type_into(key, KEY)
        W.type_into(again, OTHER_KEY)
        W.press(dialog, "Send")
        refused = wait_new(win, dialog, before)
        assert not [t for t in refused if SENT in t], refused
        assert not cardfile.exists(remote) and credentials.server_key("appserver") is None
        W.type_into(again, KEY)
        result.append(send(win, dialog))

    in_send_dialog(win, steps)

    assert report(result[0], [*LISTED, "appserver"]) == {"Added": {"REPORTS", "WAREHOUSE"}, "Replaced": set(),
                                                          "Left alone": set()}, result[0]
    assert opened_with(remote, KEY) == there(LISTED, VALUES, ["REPORTS", "WAREHOUSE"])
    assert credentials.server_key("appserver") == KEY


@SERVER
@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-9")
def test_send_uses_the_kept_key_asking_nothing_and_says_which_cards_were_added_replaced_and_left_alone(
        env, remote, win):
    """The mockup's send: only ssh connections are offered, with the host; ticking REPORTS ticks WAREHOUSE, which it
    takes its values from; the server's WAREHOUSE is replaced whole, MAIL and ARCHIVE left alone. No key or value
    shows anywhere."""
    with open(env.home / "connections.yaml", "a", encoding="utf-8") as f:
        f.write("warehouse-db:\n  kind: jdbc\n  driver: org.h2.Driver\n  url: 'jdbc:h2:mem:warehouse'\n  username: sa\n")
    cardfile.write(remote, BEFORE, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    secrets = [KEY, *VALUES.values(), *(v for card in BEFORE.values() for v in card["values"].values())]
    result, seen = [], []

    def steps(dialog):
        server = next(c for c in dialog.findChildren(QComboBox, "server") if c.window() is dialog)
        assert [server.itemText(i) for i in range(server.count())] == ["appserver"]
        assert any("127.0.0.1" in t for t in labels(dialog)), labels(dialog)
        assert state(dialog) == NOT_RUNNING
        assert shown_field(dialog, "key") is None and shown_field(dialog, "again") is None
        tick_only(dialog, ["REPORTS"])
        warehouse = ticks(dialog)["WAREHOUSE"]
        assert warehouse.isChecked() and not warehouse.isEnabled()
        assert note_of(dialog, warehouse) == "sent too: REPORTS takes its values from it"
        seen.extend(everything(dialog))
        result.append(send(win, dialog))
        seen.extend(everything(dialog))

    in_send_dialog(win, steps)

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
    "BATCH": {"uses": "BASE", "rows": {"password": None}},
    "BASE": {"uses": None, "rows": {"host": None}},
    "LONER": {"uses": None, "rows": {"pin": None}},
}
CHAIN_VALUES = {"DEFAULT.user": "svc_default", "UAT.host": "uat-db.example.test", "UAT.password": "made-up-pass-6",
                "PROD.password": "made-up-pass-7", "NIGHTLY.token": "made-up-token-8",
                "BATCH.password": "made-up-pass-9", "BASE.host": "base-db.example.test", "LONER.pin": "made-up-pin-10"}
OPS = {"OPS": {"uses": None, "rows": {"token": None}, "values": {"token": "ops-token-11"}}}


@SERVER
@pytest.mark.invariant("SV-7")
def test_a_ticked_card_sends_the_cards_it_takes_from_or_points_at_and_theirs_in_turn(env, remote, win):
    """G1: DEFAULT takes its values from UAT and a row of it points at PROD's; NIGHTLY's row points at BATCH's, which
    takes its values from BASE: all are sent, and shown ticked and fixed while a card that needs them is ticked."""
    cardfile.write(remote, OPS, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, CHAIN, CHAIN_VALUES)
    result = []

    def steps(dialog):
        state(dialog)
        tick_only(dialog, ["DEFAULT", "NIGHTLY"])
        for name in ("UAT", "PROD", "BATCH", "BASE"):
            box = ticks(dialog)[name]
            assert box.isChecked() and not box.isEnabled(), name
            assert note_of(dialog, box).startswith("sent too: "), (name, note_of(dialog, box))
        assert note_of(dialog, ticks(dialog)["UAT"]) == "sent too: DEFAULT takes its values from it"
        loner = ticks(dialog)["LONER"]
        assert loner.isEnabled() and not loner.isChecked() and note_of(dialog, loner) == ""

        ticks(dialog)["DEFAULT"].click()
        W.settle()
        for name in ("UAT", "PROD"):
            box = ticks(dialog)[name]
            assert box.isEnabled() and note_of(dialog, box) == "", name
        for name in ("BATCH", "BASE"):
            box = ticks(dialog)[name]
            assert box.isChecked() and not box.isEnabled(), name
        ticks(dialog)["DEFAULT"].click()
        W.settle()
        result.append(send(win, dialog))

    in_send_dialog(win, steps)

    sent = ["DEFAULT", "UAT", "PROD", "NIGHTLY", "BATCH", "BASE"]
    assert report(result[0], [*CHAIN, *OPS, "appserver"]) == {"Added": set(sent), "Replaced": set(),
                                                               "Left alone": {"OPS"}}, result[0]
    assert opened_with(remote, KEY) == {**OPS, **there(CHAIN, CHAIN_VALUES, sent)}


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
        assert state(dialog) == LOCKED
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
def test_change_key_needs_the_current_key_seals_the_file_again_and_the_pc_keeps_the_new_one(env, remote, win,
                                                                                             current):
    """A8 L/U: the current key is the one the PC keeps, or typed in the Key field when it keeps none; the new one is
    typed twice (differently: refused, nothing changes). After it the old key gets "wrong key"."""
    cardfile.write(remote, BEFORE, KEY)
    if current == "kept":
        credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    kept = KEY if current == "kept" else None

    def steps(dialog):
        assert state(dialog) == NOT_RUNNING
        if current == "typed":
            W.type_into(field(dialog, "key"), KEY)
        assert new_key(win, dialog, "Change key…", NEW_KEY, OTHER_NEW_KEY)
        assert opened_with(remote, KEY) == BEFORE and credentials.server_key("appserver") == kept
        new_key(win, dialog, "Change key…", NEW_KEY, NEW_KEY)
        W.wait_for(lambda: credentials.server_key("appserver") == NEW_KEY, 60, "the PC does not keep the new key")
        assert not [t for t in drained(win) if "wrong key" in t]

    in_send_dialog(win, steps)

    assert opened_with(remote, NEW_KEY) == BEFORE
    assert opened_with(remote, KEY) == "wrong-key"


@SERVER
@pytest.mark.invariant("SV-11")
def test_start_over_asks_first_then_replaces_the_servers_file_with_a_new_key_and_its_old_cards_are_gone(
        env, remote, win):
    """G7 from the PC: the server's key is lost (the PC keeps none, nobody knows it). Start over asks first;
    cancelled, nothing changes; confirmed, the ticked cards are the server's only cards, under a new key typed twice,
    which the PC keeps."""
    cardfile.write(remote, BEFORE, LOST_KEY)
    pc_cards(win, LISTED, VALUES)
    sealed = (remote / cardfile.NAME).read_bytes()

    def steps(dialog):
        assert state(dialog) == NOT_RUNNING
        tick_only(dialog, ["MAIL"])
        asked = W.answer_next_box("Cancel")
        W.press(dialog, "Start over…")
        W.wait_for(lambda: asked, 30, "Start over… asked nothing first")
        assert CONFIRM in flat(asked[0]), asked
        W.settle()
        assert (remote / cardfile.NAME).read_bytes() == sealed and credentials.server_key("appserver") is None

        asked = W.answer_next_box("Start over")
        new_key(win, dialog, "Start over…", NEW_KEY, NEW_KEY)
        assert CONFIRM in flat(asked[0]), asked
        W.wait_for(lambda: credentials.server_key("appserver") == NEW_KEY, 60, "the PC does not keep the new key")
        assert not [t for t in drained(win) if "wrong key" in t]

    in_send_dialog(win, steps)

    assert opened_with(remote, NEW_KEY) == there(LISTED, VALUES, ["MAIL"])
    assert opened_with(remote, LOST_KEY) == "wrong-key"


@SERVER
@pytest.mark.invariant("SV-7")
def test_with_changes_not_saved_send_asks_to_save_first_and_sends_what_is_saved_after(env, remote, win):
    """G3: a value changed and not saved: Send to server… says to save first and sends nothing; saved, the new value
    is what the server gets."""
    cardfile.write(remote, BEFORE, KEY)
    credentials.set_server_key("appserver", KEY)
    pc_cards(win, LISTED, VALUES)
    sealed = (remote / cardfile.NAME).read_bytes()
    changed = "made-up-pass-12"

    def change_then_send(window):
        W.choose(window, "MAIL")
        W.type_into(W.value_box(W.row(window, "password")), changed)
        told = told_instead(win, window)
        assert len(told) == 1 and UNSAVED in flat(told[0]), told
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
def test_with_no_ssh_connection_send_says_to_add_one_and_opens_nothing(env, win, credential_store):
    """G4: Connections has a database and no server."""
    (env.home / "connections.yaml").write_text(
        "warehouse-db:\n  kind: jdbc\n  driver: org.h2.Driver\n  url: 'jdbc:h2:mem:warehouse'\n  username: sa\n",
        encoding="utf-8")
    pc_cards(win, LISTED, VALUES)
    before = W.files(win, credential_store)

    def steps(window):
        told = told_instead(win, window)
        assert len(told) == 1 and NO_SERVER in flat(told[0]), told

    W.open_credentials(win, steps)

    assert W.files(win, credential_store) == before


@pytest.mark.invariant("SV-7")
def test_a_server_that_cannot_be_reached_is_named_with_why_and_nothing_changes(env, win, credential_store):
    """G4: the server's connection leads nowhere (nothing listens at its port)."""
    (env.home / "connections.yaml").write_text(
        f"appserver:\n  kind: ssh\n  host: 127.0.0.1\n  port: {free_port()}\n  username: tester\n"
        f"  password: 'secret:appserver.password'\n", encoding="utf-8")
    Home(env.home).set_secret("appserver.password", PASSWORD)
    pc_cards(win, LISTED, VALUES)
    before = W.files(win, credential_store)
    told = []

    def steps(dialog):
        told.extend(wait_told(win, dialog, CANNOT_REACH, 60))

    in_send_dialog(win, steps)

    assert not [t for t in told if SENT in t], told
    assert W.files(win, credential_store) == before
    assert credentials.server_key("appserver") is None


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
