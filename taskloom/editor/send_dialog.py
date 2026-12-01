"""Send to server… in Tools > Credentials (SV-7, SV-11): the cards you tick, with the cards they use, go over a
server's SSH connection into its encrypted file of cards (taskloom/server_cards.py runs Taskloom there; the key and the
values go only on its standard input). The PC keeps each server's key (credentials.server_key) once the server has
taken it. Neither the key nor a value ever shows, unless you open the key's eye."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QScrollArea, QToolButton, QVBoxLayout,
                               QWidget)

from .. import credentials as C
from .. import server_cards, ssh
from .canvas import STATUS_COLORS
from .credentials_window import EYE, EYE_OFF, _icon, _muted
from .dialogs import answered

NO_CARDS_YET, LOCKED, UNLOCKED, NOT_RUNNING = ("No cards yet: choose its key", "Locked: the key is needed", "Unlocked",
                                               "Scheduler not running")
SCHEDULER = {"none": NOT_RUNNING, "locked": LOCKED, "unlocked": UNLOCKED}  # (as the server says it)
COMMAND, FOLDER = "~/taskloom/taskloom", "~/.taskloom"  # (a server not in the keeper setting: Settings' defaults)
CANNOT_REACH = "Cannot reach {name}: {why}; nothing was sent"


def _why(error: Exception) -> str:
    return " ".join(str(error).split()) or type(error).__name__


def _twice(first: str, again: str) -> str | None:
    """Why a key chosen by typing it twice is refused, or None."""
    if not first:
        return "Type a key: an empty key cannot be chosen."
    return None if first == again else "The two keys differ: type the same key in both."


def _said() -> QLabel:
    """A label for what was refused or failed, in the window it happened in."""
    label = QLabel(objectName="said")
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {STATUS_COLORS['failed']};")
    label.hide()
    return label


def _password(name: str) -> QLineEdit:
    edit = QLineEdit(objectName=name)
    edit.setEchoMode(QLineEdit.Password)
    return edit


class NewKeyBox(QDialog):
    """A new key for a server's cards, typed twice; OK (Enter) takes it."""

    def __init__(self, title: str, text: str, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        intro = QLabel(text)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.new_key, self.again = _password("new_key"), _password("again")
        form.addRow("New key:", self.new_key)
        form.addRow("Again:", self.again)
        layout.addLayout(form)
        self.said = _said()
        layout.addWidget(self.said)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setDefault(True)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _ok(self):
        problem = _twice(self.new_key.text(), self.again.text())
        self.said.setText(problem or "")
        self.said.setVisible(bool(problem))
        if problem is None:
            self.accept()


class SendDialog(QDialog):
    """`servers`: the SSH connections, {name: connection}; `chosen`: the card ticked at first. Reads the cards as
    saved (CredentialError, OSError if they cannot be read)."""

    def __init__(self, home, servers: dict, chosen: str | None, parent=None):
        super().__init__(parent)
        self.home, self.servers = home, servers
        self.listed = C.cards(home.root)
        self.ticked = {chosen} if chosen in self.listed else set()  # (ticked by you: not those sent with them)
        self.now = ""  # the State line ("": the server has not answered)
        self.wrong = self.keeps = False  # the server said "wrong key" to the PC's key; the PC keeps a key for it

        self.setWindowTitle("Send cards to the server")
        layout = QVBoxLayout(self)
        intro = _muted(QLabel("The cards you tick go over the server's SSH connection, encrypted, into its file of "
                              "cards, where the flows it runs find them."))
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.form = QFormLayout()
        server_row = QHBoxLayout()
        self.server = QComboBox(objectName="server")
        self.server.addItems(list(servers))
        self.host = _muted(QLabel())
        server_row.addWidget(self.server)
        server_row.addWidget(self.host)
        server_row.addStretch()
        self.form.addRow("Server:", server_row)
        self.state = QLabel(objectName="state")
        self.form.addRow("State:", self.state)
        self.key, self.again = _password("key"), _password("again")
        self.eye = QToolButton(checkable=True, autoRaise=True)
        self.eye.toggled.connect(self._eye)
        self.key_row = QHBoxLayout()
        self.key_row.addWidget(self.key, 1)
        self.key_row.addWidget(self.eye)
        self.form.addRow("Key:", self.key_row)
        self.form.addRow("Again:", self.again)
        layout.addLayout(self.form)

        layout.addWidget(QLabel("Cards to send:"))
        # (check boxes on the window's colour: in a list's, Fusion's unticked box is all but invisible in the dark theme)
        cards = QWidget()
        rows = QVBoxLayout(cards)
        rows.setContentsMargins(12, 0, 0, 0)
        rows.setSpacing(2)
        self.ticks = {}  # card: (its tick box, the note on its row)
        for name in self.listed:
            tick, note = QCheckBox(name), _muted(QLabel())
            tick.clicked.connect(lambda on, n=name: self._tick(n, on))
            row = QHBoxLayout()
            row.addWidget(tick)
            row.addWidget(note)
            row.addStretch()
            rows.addLayout(row)
            self.ticks[name] = (tick, note)
        rows.addStretch(1)
        area = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        area.setWidget(cards)
        layout.addWidget(area, 1)
        note = _muted(QLabel("A card used by a ticked card is sent too: the card it takes its values from, and each "
                             "card one of its rows points at."))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.said = _said()
        layout.addWidget(self.said)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.change = buttons.addButton("Change key…", QDialogButtonBox.ActionRole)
        self.start_over = buttons.addButton("Start over…", QDialogButtonBox.ActionRole)
        self.send = buttons.addButton("Send", QDialogButtonBox.ActionRole)
        self.change.clicked.connect(self._change_key)
        self.start_over.clicked.connect(self._start_over)
        self.send.clicked.connect(self._send)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        # Enter is Send's wherever the focus is. Set once Send is in the dialog: before, showing the dialog makes the
        # first button (Close) the default; and no other button takes it when Tab gives it the focus.
        self.send.setDefault(True)
        for button in (buttons.button(QDialogButtonBox.Close), self.change, self.start_over):
            button.setAutoDefault(False)

        self._eye(False)
        self._show_ticks()
        self._show_state("")
        self.server.currentTextChanged.connect(lambda _: self._server_chosen())
        QTimer.singleShot(0, self, self._server_chosen)  # (asked once the window is open)

    # --- the server and its state ------------------------------------------------------------------------------------

    def _server_chosen(self):
        name = self.server.currentText()
        self.host.setText(str(self.servers[name].get("host") or ""))
        self.wrong = False
        self.key.clear()
        self.again.clear()
        self._say(None)
        self._show_state("")
        try:
            self.keeps = C.server_key(name) is not None
        except C.CredentialError as e:
            self._say(str(e))
            return
        reply = self._call(server_cards.status, CANNOT_REACH)
        if reply is not None:
            self._show_state(SCHEDULER.get(reply.get("scheduler"), NOT_RUNNING) if reply.get("file") else NO_CARDS_YET)

    def _asks_key(self) -> bool:
        return self.now == NO_CARDS_YET or self.wrong or not self.keeps

    def _show_state(self, now: str):
        self.now = now
        self.state.setText(now)
        colour = {NO_CARDS_YET: "running", LOCKED: "running", UNLOCKED: "success"}.get(now)
        self.state.setStyleSheet(f"color: {STATUS_COLORS[colour]};" if colour else "")
        self.form.setRowVisible(self.key_row, bool(now) and self._asks_key())
        self.form.setRowVisible(self.again, now == NO_CARDS_YET)
        self.send.setEnabled(bool(now))
        for button in (self.change, self.start_over):  # (with no cards there, nothing to change or start over)
            button.setEnabled(bool(now) and now != NO_CARDS_YET)

    def _eye(self, shown: bool):
        for edit in (self.key, self.again):
            edit.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.eye.setIcon(_icon(EYE if shown else EYE_OFF))
        self.eye.setToolTip("Hide the key" if shown else "Show the key (until you press it again or close the window)")

    def _say(self, text: str | None):
        self.said.setText(text or "")
        self.said.setVisible(bool(text))

    # --- the cards ---------------------------------------------------------------------------------------------------

    def _tick(self, name: str, on: bool):
        (self.ticked.add if on else self.ticked.discard)(name)
        self._show_ticks()

    def _show_ticks(self):
        """Each card ticked when you ticked it or it is sent with one you ticked; those cannot be unticked, and say
        why they are sent."""
        sent = C.sent_with(self.listed, self.ticked)
        for name, (tick, note) in self.ticks.items():
            too = name in sent and name not in self.ticked
            tick.setChecked(name in sent)
            tick.setEnabled(not too)
            note.setText(f"sent too: {self._user(name, sent)}" if too else "")
            note.setVisible(too)

    def _user(self, card: str, sent: list[str]) -> str:
        """Why `card` is sent: the first card sent that takes its values from it, else the first row sent that points
        at it."""
        for other in sent:
            if other != card and (self.listed[other]["uses"] or "").casefold() == card.casefold():
                return f"{other} takes its values from it"
        for other in sent:
            for key, pointer in self.listed[other]["rows"].items():
                if other != card and pointer and C.split(pointer)[0].casefold() == card.casefold():
                    return f"{other}.{key} takes its value from it"
        return ""

    def _cards(self) -> dict:
        """The cards to send, with their values as stored now: {CARD: {"uses", "rows", "values"}}."""
        found = {}
        for name in C.sent_with(self.listed, self.ticked):
            rows = self.listed[name]["rows"]
            values = {key: value for key, pointer in rows.items()
                      if pointer is None and (value := C.stored(self.home.root, f"{name}.{key}")) is not None}
            found[name] = {"uses": self.listed[name]["uses"], "rows": dict(rows), "values": values}
        return found

    # --- what the buttons do -----------------------------------------------------------------------------------------

    def _key(self) -> str | None:
        """The key of the server's file: typed in Key when it shows, else the one the PC keeps. None: said why not."""
        name = self.server.currentText()
        if not self._asks_key():
            try:
                return C.server_key(name) or ""
            except C.CredentialError as e:
                self._say(str(e))
                return None
        if not self.key.text():
            self._say(f"Type the key of {name}'s cards in Key.")
            return None
        return self.key.text()

    def _send(self):
        name = self.server.currentText()
        self._say(None)
        if not self.ticked:
            self._say("Tick the cards to send.")
            return
        if self.now == NO_CARDS_YET:
            problem = _twice(self.key.text(), self.again.text())
            if problem:
                self._say(f"{problem} Nothing was sent.")
                return
        key = self._key()
        if key is None:
            return
        try:
            cards = self._cards()
        except C.CredentialError as e:
            self._say(f"{e}; nothing was sent")
            return
        typed = self._asks_key()
        reply = self._call(lambda *where: server_cards.send(*where, key, cards),
                           "Sending to {name} failed: {why}. Its file is as it was, or has all you sent: send again "
                           "to be sure.")
        if reply is None:
            return
        self._took(key, reply, typed)
        lines = [f"{head}: {', '.join(reply[field])}, {why}." for head, field, why in (
            ("Added", "added", "which it did not have"), ("Replaced", "replaced", "which it had; now as on this PC"),
            ("Left alone", "left_alone", "which it has and you did not send")) if reply.get(field)]
        QMessageBox.information(self, f"Sent to {name}", f"{name} has the cards you sent.\n\n" + "\n".join(lines))

    def _change_key(self):
        name = self.server.currentText()
        self._say(None)
        key = self._key()
        if key is None:
            return
        new = self._new_key(f"Change the key of {name}", f"The new key of {name}'s cards, typed twice: its file is "
                            "sealed again with it, and this PC keeps it.")
        if new is None:
            return
        reply = self._call(lambda *where: server_cards.change_key(*where, key, new),
                           "Changing the key on {name} failed: {why}. Its file has the old key or the new one.")
        if reply is not None:
            self._took(new, reply, True)
            QMessageBox.information(self, "Key changed", f"{name}'s cards have the new key, and this PC keeps it.")

    def _start_over(self):
        name = self.server.currentText()
        self._say(None)
        box = QMessageBox(QMessageBox.Warning, "Start over", f"Start over on {name}? The server's cards will be gone "
                          "and cannot be recovered: it gets only the cards ticked here, under a new key.", parent=self)
        start = box.addButton("Start over", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is not start:
            return
        new = self._new_key(f"Start over on {name}", f"The new key of {name}'s cards, typed twice; this PC keeps it.")
        if new is None:
            return
        try:
            cards = self._cards()
        except C.CredentialError as e:
            self._say(f"{e}; nothing was sent")
            return
        reply = self._call(lambda *where: server_cards.start_over(*where, new, cards),
                           "Starting over on {name} failed: {why}. Its file is as it was, or has only the cards you "
                           "sent: start over again to be sure.")
        if reply is not None:
            self._took(new, reply, True)
            QMessageBox.information(self, f"Started over on {name}",
                                    f"{name} has only the cards you sent, under the new key, which this PC keeps.")

    def _new_key(self, title: str, text: str) -> str | None:
        box = NewKeyBox(title, text, self)
        return box.new_key.text() if answered(box) else None

    def _took(self, key: str, reply: dict, keep: bool):
        """The server took `key`: the PC keeps it (when `keep`: it was typed), and Key shows no more."""
        name = self.server.currentText()
        if keep:
            try:
                C.set_server_key(name, key)
                self.keeps = True
            except C.CredentialError as e:
                self._say(f"{name} took the key, but this PC cannot keep it ({e}): type it here next time.")
        self.wrong = False
        self.key.clear()
        self.again.clear()
        self.eye.setChecked(False)
        self._show_state(SCHEDULER.get(reply.get("scheduler"), NOT_RUNNING))

    def _call(self, job, failed: str) -> dict | None:
        """job(session, command, folder) on the chosen server: its reply. None when it could not be done: said here
        (`failed`: the words for a failure after the server was reached, with {name} and {why})."""
        name = self.server.currentText()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        session = None
        try:
            entry = next((e for e in self.home.settings()["keeper"] or []
                          if isinstance(e, dict) and e.get("connection") == name), {})
            session = ssh.Session(self.home.resolve_secrets(self.servers[name]), self.home)
            return job(session, entry.get("command") or COMMAND, entry.get("home") or FOLDER)
        except server_cards.Refused as e:
            if e.why == "wrong-key":
                self.wrong = True
                self.key.clear()
                self._show_state(self.now)
                self._say(f"wrong key: it is not the key of {name}'s cards; type its key in Key. Nothing was changed.")
            else:
                self._say(failed.format(name=name, why=_why(e)) if e.why == "no-answer" else f"{name}: {e}")
        except Exception as e:  # (the connection, its password, the settings: their messages hold no value)
            self._say((failed if session else CANNOT_REACH).format(name=name, why=_why(e)))
        finally:
            if session is not None:
                session.close()
            QApplication.restoreOverrideCursor()
        return None
