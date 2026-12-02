"""Proof: credentials on a server, kept in one encrypted file there, sent from the PC's Credentials window (Send to
server…), and opened by the key the PC keeps: the server's scheduler starts locked, and the PC gives it the key. See
README.md here. Made-up cards, values and keys only, in the tests' stand-in credential store (never the real one); the
server is the tests' SSH server on this computer, running this Taskloom."""

import contextlib
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QLabel, QMessageBox

import test_credentials_window as W
import test_server_send_dialog as D
from proofs.test_proof_line_failures import box_text
from taskloom import cardfile, credentials

if sys.platform != "win32":  # (a server is never Windows: these modules skip there)
    from test_credentials_refs import python
    from test_keeper_lock import RESTARTED, end, told
    from test_paths_scheduler import check_servers, service, stop_service, stop_services
    from test_server_credentials import PROMPT, Terminal
    from test_server_unlock import beat, by_hand_there, server_env, unlocked
    from tests.test_scheduler_new_promises import flow_yaml, schedule

ASKED = ("Credentials on a server: the server's cards in an encrypted file; the PC hands over the key when it starts "
         "the server's scheduler (memory only); a flow started by hand there asks for it; \"send cards to the server\" "
         "from the window.")
NOT_ON_WINDOWS = ("A server is never Windows: the server's scheduler takes its key through a Unix socket, and the "
                  "tests' SSH server of this proof runs the server's commands in a POSIX shell on the computer the "
                  "proof runs on.")
REAL_INFORMATION = QMessageBox.information  # (the `win` fixture records boxes in its place: here they are shown)
PASSWORD, USERNAME = D.VALUES["WAREHOUSE.password"], D.VALUES["REPORTS.username"]
SIGNS_IN = "signing in to the warehouse with the password"
FINGERPRINT = "its fingerprint (the first digits of its SHA-256):"
READS_PASSWORD = (f'import hashlib\npassword = secret("WAREHOUSE.password")\nprint({SIGNS_IN!r}, password)\n'
                  f'print({FINGERPRINT!r}, hashlib.sha256(password.encode()).hexdigest()[:12])')
READS_USERNAME = 'print("the report is made as", secret("REPORTS.username"))'
EVERY_HOUR = {"every": "60 minutes", "misfire": "run_once"}  # (its first run: as soon as a scheduler sees it)


def in_send_dialog(p, win, card: str, then):
    """Tools > Credentials…, `card` chosen, Send to server… pressed; then(dialog) in the dialog it opens."""
    def in_dialog(dialog):
        dialog.resize(max(dialog.width(), 560), max(dialog.height(), 560))  # (every card and its note in sight)
        W.settle()
        then(dialog)

    def in_window(window):
        W.choose(window, card)
        p.while_open(lambda: W.press(window, D.SEND_TO_SERVER), in_dialog)

    p.while_open(lambda: W.menu_item(win, "Tools", "Credentials…").trigger(), in_window)


def said(dialog) -> QLabel:
    """The line in red under the cards, where the dialog says what it refused."""
    return next(label for label in dialog.findChildren(QLabel, "said") if label.window() is dialog)


def state_line(dialog) -> QLabel:
    return next(label for label in dialog.findChildren(QLabel, "state") if label.window() is dialog)


def sent(p, monkeypatch, dialog, caption: str) -> str:
    """Send pressed; the box with the result shot over the dialog, its text outlined, and closed: what it said."""
    seen = []

    def look(box):
        seen.append(box.text())
        p.shot(box, caption, over=dialog, highlight=[box_text(box)], badges=True)
        box.accept()

    with monkeypatch.context() as real:  # (the `win` fixture records boxes in its place: here it is shown)
        real.setattr(QMessageBox, "information", staticmethod(REAL_INFORMATION))
        p.while_open(lambda: W.press(dialog, "Send"), look)
    return seen[0]


def holding(folder, text: str) -> list[str]:
    """The files under `folder` that hold `text` (as UTF-8); a file gone while looked at holds nothing."""
    found = []
    for path in folder.rglob("*"):
        try:
            if path.is_file() and text.encode() in path.read_bytes():
                found.append(path.name)
        except OSError:
            pass
    return found


def as_bytes(data: bytes, count: int = 96) -> str:
    """The first `count` bytes as a hex viewer shows them: offset, the bytes, and those that are letters."""
    lines = []
    for at in range(0, min(count, len(data)), 16):
        part = data[at:at + 16]
        letters = "".join(chr(b) if 32 <= b < 127 else "." for b in part)
        lines.append(f"{at:08x}  {part.hex(' '):<47}  {letters}")
    return "\n".join(lines + [f"… {len(data)} bytes in all"])


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def runs_there(folder, flow: str) -> list[dict]:
    """The runs of `flow` in the server's history (history.db in its Taskloom folder), oldest first: its number, its
    as-of time, the schedule it was started for (None: started by hand), its status, when it began, and its Log."""
    with contextlib.closing(sqlite3.connect(folder / "history.db", timeout=30)) as db:
        rows = db.execute("SELECT id, params, schedule, status, started FROM runs WHERE flow=? ORDER BY id",
                          (flow,)).fetchall()
        return [{"id": i, "when": str(json.loads(params).get("when")).replace("T", " "), "schedule": schedule,
                 "status": status, "started": dt.datetime.fromisoformat(started),
                 "log": [m for (m,) in db.execute("SELECT message FROM logs WHERE run_id=? ORDER BY rowid", (i,))]}
                for i, params, schedule, status, started in rows]


def shown(run: dict) -> str:
    """A run as the history has it: who started it, how it ended, and its Log."""
    by = f"the server's scheduler, for its schedule ({run['schedule']})" if run["schedule"] else "hand"
    return "\n".join([f"run #{run['id']} · as of {run['when'][:19]} · began {run['started']:%Y-%m-%d %H:%M:%S} · "
                      f"started by {by} · {run['status']}", "Log:", *(f"  {line}" for line in run["log"])])


def as_there(text: str, server) -> str:
    """`text` with the server's home folder written as ~, as it is there."""
    for home in dict.fromkeys([str(server.home_path.resolve()), str(server.home_path)]):
        text = text.replace(home, "~")
    return text


@pytest.mark.linux_proof(NOT_ON_WINDOWS)
def test_cards_sent_to_a_server_are_sealed_there_and_its_scheduler_waits_for_the_pcs_key(proof, env, server, win,
                                                                                       monkeypatch):
    p = proof("Credentials on a server: sent from the PC, sealed there, unlocked by the PC", ASKED)
    p.idea("A server keeps its cards in one encrypted file in its Taskloom folder, which only you can read. Without "
           "its key nothing in it can be read: no value, no key name, no card name.")
    p.idea("You send the cards from your PC: Tools > Credentials…, Send to server…, choose the server and tick the "
           "cards. A card a ticked one takes its values from is sent too. A card the server has is replaced whole; "
           "its other cards are left alone, and a box says which were added, replaced and left alone.")
    p.idea("The first send chooses the server's key, typed twice. Your PC keeps it in its credential store, so later "
           "sends ask for it only when the PC has none or it is wrong. A wrong key changes nothing.")
    p.idea("The server's scheduler starts locked: runs that need a secret wait. Your PC's scheduler gives it the key "
           "when it starts it, or when it finds it locked at its check every 5 minutes; a send gives it too. The "
           "server keeps the key in memory only. A flow started by hand there asks for the key.")
    p.why_simplest("Nothing new on the server: the SSH connection your PC already uses to keep the server's scheduler "
                   "running carries the key and the cards, on the standard input of Taskloom there, never on a "
                   "command line or in a file. The key is one you chose, kept by the store that keeps your card "
                   "values already.")
    p.why_simplest("A card is sent whole, with the cards it takes values from, so the server never holds half a card "
                   "or a card pointing at one it does not have.")
    p.alternative("A random key that Taskloom makes, known only to the PC",
                  "Nobody could type it on the server, so a flow could never be started by hand there.")
    p.alternative("The values in a plain file on the server, as an older Taskloom kept them",
                  "Anyone who reads the server's disk, or a backup of it, would read every password. Such a file left "
                  "by an older Taskloom is not read any more: the server says to delete it.")
    p.fits("The cards are the Credentials window's: the same cards, keys and values, the same CARD.key in flows, and "
           "*** wherever a run is shown, on the server as on the PC.")
    p.fits("It goes through the servers your PC's scheduler keeps running (Tools > Settings): the same SSH connection, "
           "the same Taskloom command and folder on the server, and the same messages on the PC (Server scheduler "
           "restarted, Server unlocked).")
    if sys.platform == "win32":
        pytest.skip(f"Not shown on Windows. {NOT_ON_WINDOWS} CI shows this proof on Linux.")

    folder = server.home_path / ".taskloom"  # the server's Taskloom folder
    folder.mkdir()
    D.keeper(env, command=D.THERE)  # (this Taskloom, as the server's command)
    D.pc_cards(win, D.LISTED, D.VALUES)
    by_hand = None
    try:
        # --- 1. The first send: the server's key chosen, typed twice -----------------------------------------------
        p.step("Tools > Credentials…, REPORTS chosen, Send to server… pressed: appserver has no cards yet; REPORTS "
               "ticked, and the key typed differently in its two fields, then Send.")
        result = []

        def first_send(dialog):
            p.check("the server has no cards yet: the dialog asks for its key, typed twice",
                    D.state(dialog) == D.NO_CARDS_YET and D.shown_field(dialog, "again") is not None)
            D.tick_only(dialog, ["REPORTS"])
            warehouse = D.ticks(dialog)["WAREHOUSE"]
            p.check("ticking REPORTS ticks WAREHOUSE, which REPORTS takes its values from, greyed",
                    warehouse.isChecked() and not warehouse.isEnabled()
                    and "sent too: REPORTS takes its values from it" in D.note_of(dialog, warehouse))
            key, again = D.field(dialog, "key"), D.field(dialog, "again")
            W.type_into(key, D.KEY)
            W.type_into(again, D.OTHER_KEY)
            p.shot(dialog, "① appserver has no cards yet; ② REPORTS ticked, and WAREHOUSE with it, greyed: REPORTS "
                           "takes its values from it; ③ the key typed twice, as dots, differently.",
                   highlight=[state_line(dialog), [D.ticks(dialog)["REPORTS"], warehouse], [key, again]], badges=True)
            W.press(dialog, "Send")
            p.check("keys that differ are refused, and nothing is written on the server or kept on the PC",
                    "The two keys differ" in said(dialog).text() and not cardfile.exists(folder)
                    and credentials.server_key("appserver") is None)
            p.shot(dialog, "① Send refused: the two keys differ, and nothing was sent.", highlight=[said(dialog)],
                   badges=True)
            p.step("The key typed alike in both fields, then Send: the cards go, and a box says which.")
            W.type_into(again, D.KEY)
            result.append(sent(p, monkeypatch, dialog, "The key typed alike, then Send: ① appserver has REPORTS and "
                                                       "WAREHOUSE now, both added."))
            W.wait_for(lambda: state_line(dialog).text() == D.NOT_RUNNING, 30, "the state did not change after Send")
            p.check("after the send, the dialog asks the key no more: the PC keeps it",
                    D.shown_field(dialog, "key") is None and D.shown_field(dialog, "again") is None)
            p.shot(dialog, "After the send: ① no scheduler runs on appserver yet; the Key fields are gone: the PC "
                           "keeps the key now.", highlight=[state_line(dialog)], badges=True)

        in_send_dialog(p, win, "REPORTS", first_send)
        p.check("the box says REPORTS and WAREHOUSE were added",
                D.report(result[0], [*D.LISTED, "appserver"]) == {"Added": {"REPORTS", "WAREHOUSE"},
                                                                  "Replaced": set(), "Left alone": set()})
        p.check("the PC keeps the key it chose", credentials.server_key("appserver") == D.KEY)

        # --- 2. The server's file ------------------------------------------------------------------------------------
        p.step("The server's file, cards.sealed in its Taskloom folder, opened in a hex viewer: no card, key or value "
               "can be read in it.")
        path = folder / cardfile.NAME
        data = path.read_bytes()
        p.text(f"{cardfile.NAME} on appserver, its first bytes", as_bytes(data))
        words = [*D.LISTED, *(k for card in D.LISTED.values() for k in card["rows"]), *D.VALUES.values()]
        p.check("no card name, key name or value is in the file, and only its owner can read it",
                not [w for w in words if w.encode() in data] and path.stat().st_mode & 0o777 == 0o600)
        p.check("the key opens it, with exactly the cards sent; another key gets “wrong key”",
                D.opened_with(folder, D.KEY) == D.there(D.LISTED, D.VALUES, ["REPORTS", "WAREHOUSE"])
                and D.opened_with(folder, D.OTHER_KEY) == "wrong-key")

        # --- 3. A locked scheduler, a wrong key, and the send that unlocks it ----------------------------------------
        p.step("On the server, its scheduler is started by hand: it starts locked. On the PC, the key it keeps for "
               "appserver is made a wrong one, as when the key was changed from another PC.")
        by_hand = by_hand_there(env, folder)
        p.check("the server's scheduler is locked: its heartbeat says so",
                D.waited(lambda: beat(folder).endswith(" locked"), 30))
        p.text("scheduler.heartbeat on appserver (the time of its last check, then locked)", beat(folder))
        credentials.set_server_key("appserver", D.OTHER_KEY)
        sealed = path.read_bytes()
        result.clear()

        def locked_send(dialog):
            p.check("the dialog shows the server locked, and asks no key: the PC keeps one",
                    D.state(dialog) == D.LOCKED and D.shown_field(dialog, "key") is None)
            D.tick_only(dialog, ["MAIL"])
            W.press(dialog, "Send")
            W.wait_for(lambda: D.shown_field(dialog, "key") is not None, 30, "after `wrong key` no Key field shows")
            p.check("the PC's key is refused as “wrong key”, and nothing changed on the server",
                    said(dialog).text().startswith("wrong key") and path.read_bytes() == sealed
                    and credentials.server_key("appserver") == D.OTHER_KEY)
            key = D.field(dialog, "key")
            p.shot(dialog, "MAIL ticked, Send: ① appserver is locked; ② the PC's key is not the server's: wrong key, "
                           "nothing was changed; ③ the Key field shows, to type its key.",
                   highlight=[state_line(dialog), said(dialog), key], badges=True)
            W.type_into(key, D.KEY)
            result.append(sent(p, monkeypatch, dialog, "Its key typed, then Send: ① MAIL added; REPORTS and "
                                                       "WAREHOUSE, which it has and were not sent, left alone."))
            W.wait_for(lambda: state_line(dialog).text() == D.UNLOCKED, 30, "the server's scheduler is not unlocked")
            p.shot(dialog, "After the send: ① appserver's scheduler is unlocked: the send gave it the key.",
                   highlight=[state_line(dialog)], badges=True)

        p.step("Tools > Credentials…, MAIL chosen, Send to server…, Send: the PC's key is refused; the server's key "
               "typed in Key, then Send again.")
        in_send_dialog(p, win, "MAIL", locked_send)
        p.check("the box says MAIL was added and REPORTS and WAREHOUSE left alone",
                D.report(result[0], [*D.LISTED, "appserver"]) == {"Added": {"MAIL"}, "Replaced": set(),
                                                                  "Left alone": {"REPORTS", "WAREHOUSE"}})
        p.check("the server's file has the three cards, and the PC keeps the right key now",
                D.opened_with(folder, D.KEY) == D.there(D.LISTED, D.VALUES, ["REPORTS", "WAREHOUSE", "MAIL"])
                and credentials.server_key("appserver") == D.KEY)
        p.check("the server's scheduler runs unlocked: its heartbeat says locked no more", unlocked(folder))
        p.text("scheduler.heartbeat on appserver", beat(folder))

        # --- 4. A scheduled run on the server reads a card value: *** where it is shown ------------------------------
        p.step("On appserver, nightly_export is scheduled every 60 minutes: its Python reads WAREHOUSE.password and "
               "prints it, then prints the first digits of its SHA-256 (which tell the value it got without showing "
               "it). Its first run is as soon as the server's scheduler sees it.")
        flows = server.home_path / "flows"
        schedule(folder, flows, {"nightly_export": flow_yaml(EVERY_HOUR, work=python(READS_PASSWORD))})
        p.check("the server's scheduler starts its run, and the run succeeds",
                D.waited(lambda: [r["status"] for r in runs_there(folder, "nightly_export")] == ["success"], 120))
        nightly = runs_there(folder, "nightly_export")[0]
        p.text("nightly_export's run in appserver's history", shown(nightly))
        p.check("the run was started by the server's scheduler, for nightly_export's schedule",
                nightly["schedule"] == "every 60 minutes")
        p.check("its Log shows *** where the password was printed, and the password is nowhere in it",
                f"{SIGNS_IN} ***" in nightly["log"] and not [line for line in nightly["log"] if PASSWORD in line])
        p.check("it read the value sent from the PC: the fingerprint it printed is that of WAREHOUSE.password",
                f"{FINGERPRINT} {fingerprint(PASSWORD)}" in nightly["log"])

        # --- 5. The server's scheduler restarted: locked, a run waits, the PC unlocks it -----------------------------
        p.step("The server's scheduler is stopped, as when the server restarts. Meanwhile morning_report is scheduled "
               "there: every 60 minutes, Misfire Run once; its Python reads REPORTS.username, so it needs the key.")
        stop_service(folder, by_hand)
        schedule(folder, flows, {"morning_report": flow_yaml(EVERY_HOUR, work=python(READS_USERNAME))})
        p.step("The PC's scheduler, at its check of the servers it keeps running, starts a new one there, which starts "
               "locked, and gives it the key at once.")
        scheduler, notes = service(env, {})
        check_servers(scheduler)
        p.text("What the PC's scheduler told", "\n".join(f"{title}: {message}" for title, message in notes
                                                       if "appserver" in message))
        p.check("the PC says only that it restarted the server's scheduler", told(notes) == [RESTARTED])
        p.check("the new scheduler on the server is unlocked: its heartbeat says locked no more", unlocked(folder))
        p.text("scheduler.heartbeat on appserver", beat(folder))
        p.check("morning_report's run starts after the unlock, and succeeds",
                D.waited(lambda: [r["status"] for r in runs_there(folder, "morning_report")] == ["success"], 120))
        log = (folder / "scheduler.log").read_text(encoding="utf-8")
        p.text("scheduler.log on appserver: what its scheduler printed since the PC started it", as_there(log, server))
        waiting = re.search(r"^\S+ \S+ waiting: locked: morning_report: its run due at (\S+ \S+) waits until the PC "
                            r"unlocks the server$", log, re.M)
        given = re.search(r"^(\S+ \S+) Scheduler unlocked: the PC gave it the key", log, re.M)
        p.check("it started locked: scheduler.log tells morning_report's time as “waiting: locked”, then that the PC "
                "gave it the key", waiting and given and waiting.start() < given.start())
        report = runs_there(folder, "morning_report")[0]
        p.text("morning_report's run in appserver's history", shown(report))
        p.check("its one run is for the time that waited, as Run once says, and began after the key was given",
                len(runs_there(folder, "morning_report")) == 1 and report["when"][:16] == waiting[1]
                and report["schedule"] == "every 60 minutes"
                and report["started"] >= dt.datetime.fromisoformat(given[1]))
        p.check("its Log shows *** where the username was printed", report["log"] == ["the report is made as ***"])
        p.check("the key, the password and the username are in no file of the server's Taskloom folder",
                [holding(folder, text) for text in (D.KEY, PASSWORD, USERNAME)] == [[], [], []])

        # --- 6. A flow started by hand on the server asks for the key ------------------------------------------------
        p.step("On appserver, nightly_export is started by hand in a terminal: taskloom run "
               "flows/nightly_export.yaml. It asks for the key: another key is typed first, then the right one.")
        terminal = Terminal(SimpleNamespace(root=server.home_path, env=server_env(env, folder)), "run",
                            "flows/nightly_export.yaml")
        code = terminal.type_when_asked([D.OTHER_KEY, D.KEY])
        screen = as_there(terminal.screen.replace("\r\n", "\n"), server)
        p.text("The terminal on appserver (what is typed after each “Key for this server's cards:” is not shown)",
               f"$ taskloom run flows/nightly_export.yaml\n{screen}")
        p.check("it asks for the key; the wrong one is answered “wrong key” and the key asked again",
                screen.count(PROMPT) == 2 and screen.count("wrong key") == 1
                and screen.index(PROMPT) < screen.index("wrong key") < screen.rindex(PROMPT))
        p.check("neither key typed is shown on the terminal", D.KEY not in screen and D.OTHER_KEY not in screen)
        by_hand_run = runs_there(folder, "nightly_export")[-1]
        p.text("That run in appserver's history", shown(by_hand_run))
        p.check("with the right key the run succeeds: exit code 0, and the history has it, started by hand",
                code == 0 and len(runs_there(folder, "nightly_export")) == 2 and by_hand_run["schedule"] is None
                and by_hand_run["status"] == "success")
        p.check("it read the value: the fingerprint it printed is that of WAREHOUSE.password; the password shows as "
                "*** on the terminal and in its Log, and nowhere as itself",
                f"{FINGERPRINT} {fingerprint(PASSWORD)}" in by_hand_run["log"] and f"{SIGNS_IN} ***" in screen
                and f"{SIGNS_IN} ***" in by_hand_run["log"] and PASSWORD not in screen + "".join(by_hand_run["log"]))
    finally:
        stop_services()
        end(folder, *([by_hand] if by_hand else []))
