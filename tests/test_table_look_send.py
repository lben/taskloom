"""Table look > Send to server… (docs/promises/table-stylizer.yaml TS-17, its last sentences, and the Send to server
part of row 5 of the combinations for 0.47.0): the real editor window, offscreen, driven by clicks from Tools >
Settings… through the Table look window to its Send dialog; the tests' SSH servers (tests/sshserver.py, never a real
one) running the real Taskloom of this worktree; the same flow file run here and with a server's Taskloom folder, and
the emails they send. Made-up servers, looks and data only; a temporary Taskloom folder and the tests' credential store.

What the tests take as given (the approved mockup 17a, 17b and 17c and the stylizer_mockup.py that drew them; nothing
else of the inside). The implementer provides:

Getting there
- Tools > Settings… opens the window titled "Settings". Its form has a row labelled "Table look" whose field holds the
  button "Edit…" (17a). It opens the window titled "Table look" over Settings, holding the buttons
  "Import from a file…", "Reset to Taskloom's look", "Send to server…", "OK" and "Cancel" (17, 17c).
- "Import from a file…" asks for the file with QFileDialog.getOpenFileName (patched here to give a made-up .css whose
  only rule fills the header row) and takes its look into the window; "OK" keeps it. The tests then press "Save" in
  Settings, so the look is kept whichever of the two writes it to the Taskloom folder.
- "Reset to Taskloom's look" takes Taskloom's own look into the window without asking (Cancel would undo it); "OK"
  keeps it.
- "Send to server…" opens the window titled "Send to server" (17b) over the Table look window. It sends this computer's
  saved table look: while the Table look window holds a change not kept with OK (an import, a reset, a style), the
  button is disabled, its tooltip saying to press OK first (it holds the word "OK"), and a click on it opens nothing.

The Send to server window
- One QTableWidget, its column headers "Server connection" and "Its table look". One row per connection of kind ssh in
  Connections (no other kind): in column 0 an item holding the connection's name and its tick (a checkable item, as
  the mockup has it), in column 1 its state there (the item's text, or a QLabel set as the cell's widget).
- The states, in these words: "Same as this computer" (the server's emails would look as here: the same look, or
  Taskloom's own look on both, neither having a look of its own), "Different" (its look is not this computer's; also
  when this computer has Taskloom's own look and the server one sent earlier, and Send then makes it Taskloom's own
  look there), "Not sent yet" (this computer has a look of its own and the server none), "Could not connect: <why>"
  (the why not empty and never the password), and "Taskloom there is older than 0.47.0: update it first" (the
  coordinator settled the first three on 2026-12-12). Each is asked of the server whenever the window opens, not
  remembered on this computer; until a server has answered, its cell may show other words.
- Ticked at first: "Different" and "Not sent yet". A click on a tick ticks or unticks it, also for "Could not connect"
  (the mockup's row is enabled); a click on the tick of an older Taskloom changes nothing (its item is not enabled).
- The mockup's words above and below the table (INTRO, NOTE) and the buttons "Send" and "Cancel".
- "Send" copies the look to each ticked server, over its SSH connection as the cards' Send dialog does (the connection
  of Connections, its password from the credential store, the host key the PC knows), into its Taskloom folder, where
  the next run there uses it. Nothing reaches a server not ticked. Then the window either closes, or stays open and
  shows in each ticked row its new state, read from the server: "Same as this computer" once the look is there, or
  "Could not connect: <why>". A ticked server that cannot be reached is left as it was (nothing is sent there, then or
  later), and that is said: in its row if the window stays open, else in a message box naming it. Message boxes shown
  after Send are otherwise allowed and not read; one shown at any other moment fails the test.

On the server
- A server's Taskloom command and folder are those of its entry in Settings' keeper list, else "~/taskloom/taskloom" and
  "~/.taskloom" (as for the cards). Proposed commands, run as the cards' are (`env TASKLOOM_HOME=<folder> <command>
  <sub-command>`, one JSON object on standard input, one JSON line out): `taskloom look status` (the look kept in that
  folder, or none) and `taskloom look receive` (keep the look given). Other names would do: the tests see only the
  window and the emails.
- A Taskloom older than 0.47.0 is the stand-in OLD_TASKLOOM below, answering as 0.46.1 does: `--version` prints
  "taskloom 0.46.1"; `look ...` is refused by its argument parser (exit code 2, "invalid choice: 'look'"); its other
  commands are the real ones.

The emails: the flow file REPORT (a Python Code table into Send Email's body) run with `taskloom run` here, and with
the server's Taskloom folder as a server runs it (TEST_ON_A_PC=0, no credential store), sends the same HTML and plain
text parts when both have the same table look.
"""

import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFileDialog, QFormLayout, QLabel,  # noqa: E402
                               QMessageBox, QStyle, QStyleOptionViewItem, QTableWidget)
from shiboken6 import isValid  # noqa: E402

from sshserver import PASSWORD, USER, SSHTestServer  # noqa: E402
from table_stylizer_output import MAIL, html_of, python_table, write_flow  # noqa: E402
from taskloom.config import Home  # noqa: E402
from tests.ports import closed_port, own_port  # noqa: E402

if sys.platform != "win32":  # (a server is never Windows: this module skips there)
    from test_keeper_lock import end  # noqa: E402

SERVER = pytest.mark.skipif(sys.platform == "win32",
                            reason="the tests' SSH server runs its commands in a POSIX shell, as a server does")
PYTHON = shlex.quote(sys.executable)
THERE = f"{PYTHON} -m taskloom.cli"  # (this worktree's Taskloom, as the command on the server)
NO_STORE = "keyring.backends.fail.Keyring"

# Taskloom 0.46.1 on a server, as the real one answers: its version, and its argument parser's refusal of `look`
# (taken from the 0.46.1 command line on 2026-12-12); the commands it has are the real ones.
OLD_TASKLOOM = f"""#!/bin/sh
if [ "$1" = "--version" ]; then echo "taskloom 0.46.1"; exit 0; fi
case "$1" in
  run|validate|check|scheduler|editor|connection|env|secret) exec {PYTHON} -m taskloom.cli "$@";;
esac
echo "usage: taskloom [-h] [--version] [--home FOLDER]" >&2
echo "                {{run,validate,check,scheduler,editor,connection,env,secret}} ..." >&2
echo "taskloom: error: argument command: invalid choice: '$1' (choose from 'run', 'validate', 'check', 'scheduler', \
'editor', 'connection', 'env', 'secret')" >&2
exit 2
"""

SETTINGS_TITLE, LOOK_TITLE, SEND_TITLE = "Settings", "Table look", "Send to server"
HEADERS = ["Server connection", "Its table look"]
INTRO = ("Send this computer's table look to Taskloom on these servers, so the tables their runs write look the same. "
         "Ticked at first: the ones whose look differs or that have none yet.")
NOTE = ("Sent over each server connection into Taskloom's folder there; its next run uses it. A Table Stylizer's own "
        "settings still win over it.")
SAME, DIFFERENT, NOT_SENT = "Same as this computer", "Different", "Not sent yet"
OLDER = "Taskloom there is older than 0.47.0: update it first"
COULD_NOT = "Could not connect: "
COULD_NOT_SAID = re.compile(r"Could not connect: \S.*", re.S)
NAMES = ("batch-01", "batch-02", "reports-01", "edge-01", "archive-01")  # (the mockup's server connections)

FILLS = ("#1f4e79", "#7030a0")  # the header fill of each made-up look (Taskloom's own is #2c5d8f)
CODE = 'table = pl.DataFrame({"Item": ["Paper", "Toner", "Labels"], "Count": [1200, 14, 350]})'


def plain(text: str) -> str:
    return text.replace("&", "")


def settle():
    for _ in range(3):
        QTest.qWait(10)


def wait_for(condition, seconds: float, what: str):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, what
        QTest.qWait(10)


# --- the servers ------------------------------------------------------------------------------------------------------

@dataclass
class Server:
    name: str
    home: Path  # its home folder (~ there)
    port: int
    key: object  # its host key
    srv: SSHTestServer | None = None

    @property
    def folder(self) -> Path:
        """Taskloom's folder there (~/.taskloom)."""
        return self.home / ".taskloom"

    def stop(self):
        if self.srv is not None:
            self.srv.stop()
            self.srv = None

    def start(self):
        """Started again as it was: the same port and host key (the PC knows its key)."""
        self.srv = SSHTestServer(self.home, port=self.port, host_key=self.key).start()


@pytest.fixture
def servers(env, smtp):
    """servers(*names, older=(), closed=()): an SSH connection of that name each, its password in the tests' credential
    store, kept in the PC's Connections beside the SMTP connection `mailer`. A server is the tests' SSH server with a
    Taskloom folder holding `mailer` too, and the PC's keeper list names this worktree's Taskloom as the command there;
    one in `older` has no keeper entry and OLD_TASKLOOM as ~/taskloom/taskloom (the default command); one in `closed`
    is a port where nothing listens."""
    made: dict[str, Server] = {}

    def make(*names, older=(), closed=()):
        mailer = yaml.safe_load((env.home / "connections.yaml").read_text(encoding="utf-8"))["mailer"]
        entries, keeper = {}, []
        for name in names:
            home = env.root / name
            home.mkdir()
            if name in closed:
                server = Server(name, home, closed_port(), None)
            else:
                srv = SSHTestServer(home, port=own_port()).start()
                server = Server(name, home, srv.port, srv.host_key, srv)
                server.folder.mkdir()
                (server.folder / "connections.yaml").write_text(yaml.safe_dump({"mailer": mailer}), encoding="utf-8")
            made[name] = server
            if name in older:
                fake = home / "taskloom" / "taskloom"
                fake.parent.mkdir()
                fake.write_text(OLD_TASKLOOM, encoding="utf-8")
                fake.chmod(0o755)
            else:
                keeper.append({"connection": name, "command": THERE, "home": "~/.taskloom"})
            entries[name] = {"kind": "ssh", "host": "127.0.0.1", "port": server.port, "username": USER,
                             "password": f"secret:{name}.password"}
            Home(env.home).set_secret(f"{name}.password", PASSWORD)
        connections = env.home / "connections.yaml"
        connections.write_text(connections.read_text(encoding="utf-8") + yaml.safe_dump(entries, sort_keys=False),
                               encoding="utf-8")
        (env.home / "settings.yaml").write_text(yaml.safe_dump({"keeper": keeper}, sort_keys=False), encoding="utf-8")
        return [made[name] for name in names]

    yield make
    for server in made.values():
        server.stop()
        if server.folder.exists():
            end(server.folder)


@pytest.fixture
def looks(env) -> list[Path]:
    """Two made-up .css files, each filling the header row with one of FILLS."""
    found = []
    for n, fill in enumerate(FILLS, 1):
        path = env.root / "looks" / f"team-{n}.css"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"th {{ background-color: {fill}; color: #ffffff; font-weight: bold; }}\n", encoding="utf-8")
        found.append(path)
    return found


# --- the emails -------------------------------------------------------------------------------------------------------

def report(env) -> Path:
    """REPORT: a table made by Python Code, into Send Email's body."""
    path = env.root / "report.yaml"
    if not path.exists():
        write_flow(path, {"data": python_table(CODE), "mail": MAIL}, ["data.table -> mail.body"])
    return path


def mailed(smtp, done: subprocess.CompletedProcess) -> tuple[str, str | None]:
    assert done.returncode == 0, done.stdout + done.stderr
    message = smtp.messages[-1]
    text = message.get_body(preferencelist=("plain",))
    return html_of(message), text.get_content() if text else None


def email_here(env, smtp) -> tuple[str, str | None]:
    """(HTML, plain text) of the email REPORT sends, run here with `taskloom run`."""
    sent = len(smtp.messages)
    done = env.taskloom("run", report(env))
    assert len(smtp.messages) == sent + 1, done.stdout + done.stderr
    return mailed(smtp, done)


def email_there(env, smtp, server: Server) -> tuple[str, str | None]:
    """(HTML, plain text) of the email REPORT sends, run with the server's Taskloom folder as a server runs it."""
    sent = len(smtp.messages)
    done = subprocess.run([sys.executable, "-m", "taskloom.cli", "run", str(report(env))], cwd=env.root,
                          env={**env.env, "TASKLOOM_HOME": str(server.folder), "TEST_ON_A_PC": "0",
                               "PYTHON_KEYRING_BACKEND": NO_STORE},
                          capture_output=True, text=True, timeout=120)
    assert len(smtp.messages) == sent + 1, done.stdout + done.stderr
    return mailed(smtp, done)


# --- the windows, as a person sees and uses them ----------------------------------------------------------------------

EXPECTED: list = []  # [is it the window?, its steps, by when it must show, what it is, outcome]: in the order they open
BOXES: list = []  # the words of each message box that waited for a click (shown with exec()): it was closed


def _look():
    """Every 20 ms: a window waited for is handed to its steps; one that does not show in time is failed, and the
    window shown instead is closed (it would wait forever for a click); a message box is noted and closed."""
    if EXPECTED:
        for widget in QApplication.topLevelWidgets():
            if widget.isVisible() and not widget.property("seen_by_test") and EXPECTED[0][0](widget):
                widget.setProperty("seen_by_test", True)
                steps = EXPECTED.pop(0)[1]
                QTimer.singleShot(0, lambda s=steps, w=widget: s(w))  # (not in here: this timer waits while it runs)
                break
        else:
            if time.monotonic() > EXPECTED[0][2]:
                _, _, _, what, outcome = EXPECTED.pop(0)
                shown = [w.windowTitle() for w in QApplication.topLevelWidgets() if w.isVisible()]
                outcome.append(AssertionError(f"{what} (windows shown: {shown})"))
                stray = QApplication.activeModalWidget()
                if stray is not None and not stray.property("seen_by_test"):
                    stray.close()
    box = QApplication.activeModalWidget()
    if isinstance(box, QMessageBox) and box.isVisible() and not box.property("seen_by_test"):
        box.setProperty("seen_by_test", True)
        BOXES.append("\n".join(p for p in (box.windowTitle(), box.text(), box.informativeText()) if p))
        box.reject()


@pytest.fixture(autouse=True)
def watch(qtbot, monkeypatch):
    EXPECTED.clear()
    BOXES.clear()
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(
        lambda *a, **k: BOXES.append("\n".join(map(str, a[1:3]))) or QMessageBox.Ok))
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(_look)
    timer.start()
    yield
    timer.stop()
    EXPECTED.clear()
    left = list(BOXES)
    BOXES.clear()
    assert left == [], f"message boxes no step of the test expected: {left}"


def titled(title: str):
    return lambda widget: widget.windowTitle() == title


def opened(is_it, trigger, steps, what: str, seconds: float = 60):
    """trigger(), then steps(window) in the window it opens (it may wait for you inside trigger, as exec() does): the
    window shows within `seconds`. A window the steps leave open is closed (rejected)."""
    outcome = []

    def run(window):
        try:
            steps(window)
            outcome.append(None)
        except BaseException as e:  # (raised again below, outside Qt)
            outcome.append(e)
        finally:
            if isValid(window) and window.isVisible():
                window.done(0) if hasattr(window, "done") else window.close()

    entry = [is_it, run, time.monotonic() + seconds, what, outcome]
    EXPECTED.append(entry)
    try:
        trigger()
        wait_for(lambda: outcome, seconds + 300, what)
    finally:
        if entry in EXPECTED:
            EXPECTED.remove(entry)
    if outcome[0] is not None:
        raise outcome[0]


def action(win, text: str) -> QAction:
    found = [a for a in win.findChildren(QAction) if plain(a.text()) == text]
    assert found, f"the editor has no {text}"
    return found[0]


def press(window, text: str):
    found = [b for b in window.findChildren(QAbstractButton)
             if plain(b.text()) == text and b.isVisibleTo(window) and b.window() is window]
    assert len(found) == 1, f"the {window.windowTitle()!r} window shows {len(found)} buttons {text!r}"
    found[0].click()
    settle()


def offered(window, text: str) -> bool:
    return any(plain(b.text()) == text and b.isVisibleTo(window) and b.isEnabled()
               for b in window.findChildren(QAbstractButton) if b.window() is window)


def labels(window) -> list[str]:
    return [label.text() for label in window.findChildren(QLabel)
            if label.window() is window and label.isVisibleTo(window) and label.text()]


def _buttons_in(item) -> list[QAbstractButton]:
    if item.widget() is not None:
        widget = item.widget()
        return ([widget] if isinstance(widget, QAbstractButton) else []) + widget.findChildren(QAbstractButton)
    if item.layout() is not None:
        return [b for i in range(item.layout().count()) for b in _buttons_in(item.layout().itemAt(i))]
    return []


def edit_button(settings) -> QAbstractButton:
    """The button "Edit…" of Settings' row "Table look" (17a)."""
    for form in settings.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            label, field = form.itemAt(row, QFormLayout.LabelRole), form.itemAt(row, QFormLayout.FieldRole)
            if label and field and isinstance(label.widget(), QLabel) and plain(label.widget().text()) == "Table look":
                found = [b for b in _buttons_in(field) if plain(b.text()) == "Edit…"]
                assert len(found) == 1, f"Settings' row Table look holds {len(found)} buttons Edit…"
                return found[0]
    raise AssertionError("Settings has no row labelled 'Table look' with its button Edit… (17a)")


def in_settings(win, steps):
    opened(titled(SETTINGS_TITLE), lambda: action(win, "Settings…").trigger(), steps,
           "Tools > Settings… opened no Settings window")


def change_look(win, monkeypatch, css: Path):
    """Settings > Table look: Edit… > Import from a file… (`css`) > OK, then Save in Settings."""
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(css), "")))

    def in_look(window):
        press(window, "Import from a file…")
        press(window, "OK")

    def steps(settings):
        opened(titled(LOOK_TITLE), lambda: edit_button(settings).click(), in_look,
               "Edit… opened no 'Table look' window")
        press(settings, "Save")

    in_settings(win, steps)


def in_table_look(win, steps):
    """Settings > Table look: Edit…, steps(window) there; then Cancel in Settings."""
    def in_settings_(settings):
        opened(titled(LOOK_TITLE), lambda: edit_button(settings).click(), steps, "Edit… opened no 'Table look' window")
        press(settings, "Cancel")

    in_settings(win, in_settings_)


def reset_look(win):
    """Settings > Table look: Edit… > Reset to Taskloom's look > OK, then Save in Settings."""
    def in_look(window):
        press(window, "Reset to Taskloom's look")
        press(window, "OK")

    def steps(settings):
        opened(titled(LOOK_TITLE), lambda: edit_button(settings).click(), in_look,
               "Edit… opened no 'Table look' window")
        press(settings, "Save")

    in_settings(win, steps)


def button_of(window, text: str) -> QAbstractButton:
    found = [b for b in window.findChildren(QAbstractButton)
             if plain(b.text()) == text and b.isVisibleTo(window) and b.window() is window]
    assert len(found) == 1, f"the {window.windowTitle()!r} window shows {len(found)} buttons {text!r}"
    return found[0]


def opens_nothing(is_it, trigger, seconds: float = 1.5) -> list[str]:
    """trigger(), then `seconds` of waiting: the titles of the windows of `is_it` it opened (each closed at once)."""
    shown = []

    def run(window):
        shown.append(window.windowTitle())
        window.done(0) if hasattr(window, "done") else window.close()

    entry = [is_it, run, time.monotonic() + 3600, "", []]
    EXPECTED.append(entry)
    try:
        trigger()
        QTest.qWait(int(seconds * 1000))
    finally:
        if entry in EXPECTED:
            EXPECTED.remove(entry)
    return shown


class Session:
    """What one visit to the Send to server window left: after Send, the rows it showed (None: it closed), and the
    words of the message boxes shown from the press of Send to the end of the visit."""

    def __init__(self):
        self.rows = None
        self.said: list[str] = []
        self.mark = None


def in_send_window(win, steps) -> Session:
    """Tools > Settings… > Table look: Edit… > Send to server…, steps(window, session) there; then Cancel in the
    Table look window and in Settings."""
    session = Session()

    def in_look(window):
        opened(titled(SEND_TITLE), lambda: press(window, "Send to server…"), lambda dialog: steps(dialog, session),
               "Send to server… opened no 'Send to server' window")
        press(window, "Cancel")

    def in_settings_(settings):
        opened(titled(LOOK_TITLE), lambda: edit_button(settings).click(), in_look,
               "Edit… opened no 'Table look' window")
        press(settings, "Cancel")

    in_settings(win, in_settings_)
    if session.mark is not None:
        shown, closed = session.mark
        session.said = [" ".join(map(str, args)) for _, args in win.message_boxes[shown:]] + BOXES[closed:]
        del win.message_boxes[shown:]
        del BOXES[closed:]
    return session


# --- the Send to server window ----------------------------------------------------------------------------------------

@dataclass
class Row:
    state: str
    ticked: bool


def table_of(dialog) -> QTableWidget:
    found = [t for t in dialog.findChildren(QTableWidget) if t.window() is dialog and t.isVisibleTo(dialog)]
    assert len(found) == 1, f"the Send to server window shows {len(found)} tables"
    table = found[0]
    headers = [table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) else ""
               for c in range(table.columnCount())]
    assert headers == HEADERS, f"its columns are {headers}"
    return table


def _cell(table, r: int, c: int) -> str:
    widget = table.cellWidget(r, c)
    if isinstance(widget, QLabel):
        return widget.text()
    return table.item(r, c).text() if table.item(r, c) else ""


def rows(dialog) -> dict[str, Row]:
    """Each server connection shown, by name: its state and whether it is ticked."""
    table = table_of(dialog)
    found = {}
    for r in range(table.rowCount()):
        item = table.item(r, 0)
        assert item is not None, f"row {r} names no server connection"
        found[item.text()] = Row(_cell(table, r, 1), item.checkState() == Qt.Checked)
    return found


def final(state: str) -> bool:
    return state in (SAME, DIFFERENT, NOT_SENT, OLDER) or bool(COULD_NOT_SAID.fullmatch(state))


def states(dialog) -> dict[str, Row]:
    """The rows, once every server has answered."""
    wait_for(lambda: all(final(row.state) for row in rows(dialog).values()), 60,
             "a server's state shows none of the five")
    return rows(dialog)


def click_tick(dialog, name: str):
    """A click on the tick of `name`'s row."""
    table = table_of(dialog)
    (r,) = [r for r in range(table.rowCount()) if table.item(r, 0) and table.item(r, 0).text() == name]
    index = table.model().index(r, 0)
    table.scrollTo(index)
    option = QStyleOptionViewItem()
    option.initFrom(table)
    option.rect = table.visualRect(index)
    option.features |= QStyleOptionViewItem.HasCheckIndicator | QStyleOptionViewItem.HasDisplay
    option.text = index.data()
    point = table.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, option, table).center()
    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    settle()


def ticked(shown: dict[str, Row]) -> set[str]:
    return {name for name, row in shown.items() if row.ticked}


def tick_only(dialog, names):
    for name, row in rows(dialog).items():
        if row.ticked != (name in names):
            click_tick(dialog, name)
    assert ticked(rows(dialog)) == set(names), f"clicks left ticked {ticked(rows(dialog))}, not {set(names)}"


def send(win, dialog, session: Session):
    """Send, then wait until the window closes, or shows in each ticked row its new state."""
    before = rows(dialog)
    chosen = ticked(before)
    assert chosen, "nothing is ticked"
    session.mark = (len(win.message_boxes), len(BOXES))
    press(dialog, "Send")

    def over() -> bool:
        if not isValid(dialog) or not dialog.isVisible():
            return True
        now = rows(dialog)
        return all(final(now[n].state) and (now[n].state != before[n].state or before[n].state.startswith(COULD_NOT))
                   for n in chosen)

    wait_for(over, 90, "after Send the window neither closed nor showed each ticked server's new state")
    session.rows = rows(dialog) if isValid(dialog) and dialog.isVisible() else None


def said(shown: dict[str, Row]) -> dict[str, str]:
    return {name: row.state for name, row in shown.items()}


# --- the tests --------------------------------------------------------------------------------------------------------

@SERVER
@pytest.mark.invariant("TS-17")
def test_each_server_shows_the_state_of_its_table_look_and_one_with_an_older_taskloom_cannot_be_ticked(
        env, smtp, servers, looks, win, monkeypatch):
    """The mockup's five servers and states, made by sending as a person would: first a look to batch-01 and
    batch-02, then another look to batch-01 only; reports-01 never gets one, edge-01 has nothing listening, archive-01
    runs Taskloom 0.46.1."""
    servers(*NAMES, older=("archive-01",), closed=("edge-01",))
    change_look(win, monkeypatch, looks[0])

    def first(dialog, session):
        shown = states(dialog)
        assert set(shown) == set(NAMES), f"the rows are {sorted(shown)}: one per SSH connection (not the SMTP one)"
        assert {**said(shown), "edge-01": ""} == {"batch-01": NOT_SENT, "batch-02": NOT_SENT, "reports-01": NOT_SENT,
                                                  "edge-01": "", "archive-01": OLDER}
        assert COULD_NOT_SAID.fullmatch(shown["edge-01"].state), shown["edge-01"].state
        tick_only(dialog, {"batch-01", "batch-02"})
        send(win, dialog, session)

    in_send_window(win, first)
    change_look(win, monkeypatch, looks[1])

    def second(dialog, session):
        shown = states(dialog)
        assert {n: s for n, s in said(shown).items() if n != "edge-01"} == {
            "batch-01": DIFFERENT, "batch-02": DIFFERENT, "reports-01": NOT_SENT, "archive-01": OLDER}
        tick_only(dialog, {"batch-01"})
        send(win, dialog, session)

    in_send_window(win, second)

    def third(dialog, session):
        shown = states(dialog)
        why = shown["edge-01"].state
        assert said(shown) == {"batch-01": SAME, "batch-02": DIFFERENT, "reports-01": NOT_SENT, "edge-01": why,
                               "archive-01": OLDER}
        assert COULD_NOT_SAID.fullmatch(why) and PASSWORD not in why, why
        assert ticked(shown) == {"batch-02", "reports-01"}, "ticked at first: the ones that differ or have none yet"
        click_tick(dialog, "archive-01")
        assert not rows(dialog)["archive-01"].ticked, "the server with Taskloom 0.46.1 was ticked"
        shown_words = labels(dialog)
        assert INTRO in shown_words and NOTE in shown_words, shown_words
        assert offered(dialog, "Send") and offered(dialog, "Cancel")
        press(dialog, "Cancel")

    in_send_window(win, third)


@SERVER
@pytest.mark.invariant("TS-17")
def test_send_copies_the_look_to_the_ticked_servers_only_and_a_run_there_then_sends_the_same_email_as_here(
        env, smtp, servers, looks, win, monkeypatch):
    batch1, batch2, reports = servers("batch-01", "batch-02", "reports-01")
    change_look(win, monkeypatch, looks[0])
    here = email_here(env, smtp)
    assert FILLS[0] in here[0], "the look imported is not the look of the email here"
    before = {s.name: email_there(env, smtp, s) for s in (batch1, batch2, reports)}
    assert all(email != here for email in before.values()), "a server already sent the email as here"

    def two_of_three(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"batch-01": NOT_SENT, "batch-02": NOT_SENT, "reports-01": NOT_SENT}
        assert ticked(shown) == {"batch-01", "batch-02", "reports-01"}, "ticked at first: the ones with no look yet"
        click_tick(dialog, "reports-01")
        assert ticked(rows(dialog)) == {"batch-01", "batch-02"}
        send(win, dialog, session)

    session = in_send_window(win, two_of_three)
    if session.rows is not None:
        assert said(session.rows) == {"batch-01": SAME, "batch-02": SAME, "reports-01": NOT_SENT}
    assert email_there(env, smtp, batch1) == here
    assert email_there(env, smtp, batch2) == here
    assert email_there(env, smtp, reports) == before["reports-01"], "the server not ticked got the look"

    def again(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"batch-01": SAME, "batch-02": SAME, "reports-01": NOT_SENT}
        assert ticked(shown) == {"reports-01"}
        press(dialog, "Cancel")

    in_send_window(win, again)


@SERVER
@pytest.mark.invariant("TS-17")
def test_after_the_look_changes_here_a_server_shows_different_and_sending_again_makes_it_the_same(
        env, smtp, servers, looks, win, monkeypatch):
    (reports,) = servers("reports-01")
    change_look(win, monkeypatch, looks[0])

    def send_it(state):
        def steps(dialog, session):
            shown = states(dialog)
            assert said(shown) == {"reports-01": state}
            assert ticked(shown) == {"reports-01"}, f"{state!r} is not ticked at first"
            send(win, dialog, session)
        return steps

    session = in_send_window(win, send_it(NOT_SENT))
    if session.rows is not None:
        assert said(session.rows) == {"reports-01": SAME}
    first = email_here(env, smtp)
    assert email_there(env, smtp, reports) == first

    change_look(win, monkeypatch, looks[1])
    second = email_here(env, smtp)
    assert second != first and FILLS[1] in second[0], "the second look is not the look of the email here"
    assert email_there(env, smtp, reports) == first

    session = in_send_window(win, send_it(DIFFERENT))
    if session.rows is not None:
        assert said(session.rows) == {"reports-01": SAME}
    assert email_there(env, smtp, reports) == second, "sending again did not replace the look there"

    def same(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"reports-01": SAME}
        assert ticked(shown) == set(), "a server whose look is the same is ticked at first"
        press(dialog, "Cancel")

    in_send_window(win, same)


@SERVER
@pytest.mark.invariant("TS-17")
def test_a_server_that_could_not_connect_is_left_as_it_was_and_the_others_ticked_get_the_look(
        env, smtp, servers, looks, win, monkeypatch):
    away, other = servers("edge-01", "batch-01")
    change_look(win, monkeypatch, looks[0])

    def both(dialog, session):
        assert said(states(dialog)) == {"edge-01": NOT_SENT, "batch-01": NOT_SENT}
        send(win, dialog, session)

    in_send_window(win, both)
    old = email_there(env, smtp, away)
    assert old == email_here(env, smtp)
    change_look(win, monkeypatch, looks[1])
    here = email_here(env, smtp)
    assert here != old
    away.stop()

    def with_one_away(dialog, session):
        shown = states(dialog)
        why = shown["edge-01"].state
        assert COULD_NOT_SAID.fullmatch(why) and PASSWORD not in why, why
        assert shown["batch-01"].state == DIFFERENT
        assert ticked(shown) == {"batch-01"}
        click_tick(dialog, "edge-01")
        assert ticked(rows(dialog)) == {"edge-01", "batch-01"}, "a click did not tick the server that could not connect"
        send(win, dialog, session)

    session = in_send_window(win, with_one_away)
    if session.rows is not None:
        assert session.rows["batch-01"].state == SAME
        assert COULD_NOT_SAID.fullmatch(session.rows["edge-01"].state), (
            "the window does not say edge-01 could not connect")
    else:
        assert any("edge-01" in s and "connect" in s.lower() for s in session.said), (
            f"nothing said edge-01 could not connect: {session.said}")
    assert email_there(env, smtp, other) == here

    away.start()
    assert email_there(env, smtp, away) == old, "the server that could not connect does not send the email it did"

    def back(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"edge-01": DIFFERENT, "batch-01": SAME}, "something reached edge-01 once it was back"
        assert ticked(shown) == {"edge-01"}
        press(dialog, "Cancel")

    in_send_window(win, back)


@SERVER
@pytest.mark.invariant("TS-17")
def test_with_taskloom_s_own_look_here_a_server_with_none_is_the_same_and_one_with_a_look_is_made_the_same_by_send(
        env, smtp, servers, looks, win, monkeypatch):
    """Neither has a look of its own: Same. This computer has one, the server none: Not sent yet. This computer is
    back to Taskloom's own look, the server keeps the one sent earlier: Different, and Send gives it Taskloom's own."""
    reports, batch = servers("reports-01", "batch-01")
    own = email_here(env, smtp)

    def both_own(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"reports-01": SAME, "batch-01": SAME}, "Taskloom's own look here and there is not Same"
        assert ticked(shown) == set()
        press(dialog, "Cancel")

    in_send_window(win, both_own)
    change_look(win, monkeypatch, looks[0])

    def to_reports(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"reports-01": NOT_SENT, "batch-01": NOT_SENT}
        tick_only(dialog, {"reports-01"})
        send(win, dialog, session)

    in_send_window(win, to_reports)
    assert email_there(env, smtp, reports) == email_here(env, smtp) != own

    reset_look(win)
    assert email_here(env, smtp) == own, "Reset to Taskloom's look did not give Taskloom's own look here"

    def own_again(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"reports-01": DIFFERENT, "batch-01": SAME}
        assert ticked(shown) == {"reports-01"}, "ticked at first: the one that differs"
        send(win, dialog, session)

    session = in_send_window(win, own_again)
    if session.rows is not None:
        assert said(session.rows) == {"reports-01": SAME, "batch-01": SAME}
    assert email_there(env, smtp, reports) == own, "Send did not give the server Taskloom's own look"
    assert email_there(env, smtp, batch) == own


@SERVER
@pytest.mark.invariant("TS-17")
def test_send_to_server_sends_the_saved_look_and_is_disabled_while_the_window_holds_a_change_not_kept_with_ok(
        env, smtp, servers, looks, win, monkeypatch):
    (reports,) = servers("reports-01")
    change_look(win, monkeypatch, looks[0])

    def first(dialog, session):
        assert said(states(dialog)) == {"reports-01": NOT_SENT}
        send(win, dialog, session)

    in_send_window(win, first)
    kept = email_here(env, smtp)
    assert email_there(env, smtp, reports) == kept
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(looks[1]), "")))

    def with_a_change(window):
        assert button_of(window, "Send to server…").isEnabled(), "Send to server… is disabled with no change"
        press(window, "Import from a file…")
        button = button_of(window, "Send to server…")
        assert not button.isEnabled(), "Send to server… is offered while the window holds an import not kept with OK"
        assert "OK" in button.toolTip(), f"its tooltip does not say to press OK first: {button.toolTip()!r}"
        assert opens_nothing(titled(SEND_TITLE), lambda: QTest.mouseClick(button, Qt.LeftButton)) == []
        press(window, "Cancel")

    in_table_look(win, with_a_change)

    def still_kept(dialog, session):
        shown = states(dialog)
        assert said(shown) == {"reports-01": SAME}, "this computer's look is not the one kept"
        assert ticked(shown) == set()
        press(dialog, "Cancel")

    in_send_window(win, still_kept)
    assert email_here(env, smtp) == kept == email_there(env, smtp, reports)
