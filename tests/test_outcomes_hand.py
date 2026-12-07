"""Trying again after a failed try, by the block's own Retry, in rounds and by hand on the command line: rows P1, P2,
P16, P17, Q6 and R5 of stage 7b's combinations table, for the promises RL-14 and RL-15 of docs/promises/outcomes.yaml
(agreed 2026-12-03).

Through the engine's run (engine.run_flow, on the fake clock of tests/fakeclock.py) where a test must act between two
tries, and through the real `taskloom run` everywhere else. A crash is made by killing the run process while its Send
Email block sends, or while its Copy Files block reads a named pipe (P17).

Send Email sends through a mail server of this file's own (MailServer, the connection `mailer`): each connection does
what the next entry of its plan says, "ok" once the plan is used up:
- "ok": takes the message and answers 250;
- "refuse": answers the recipient 450 (try again later): the message never goes, "nothing done";
- "drop": takes the whole message, then closes the connection without an answer: it "may have happened";
- "hold": takes the whole message and holds its answer until the test ends (the run is killed meanwhile);
- "mute": takes the connection and says nothing until the test ends (the run is killed before anything was sent).

Copy Files copies 1.csv to 5.csv (one, two, three, four, five) into out/; 3.csv cannot be read until the test lets it
(Unreadable), so a try copies 1 and 2, then fails: "part done". Before the next try the test lets 3 be read and changes
sources 1 and 2: a try that copies them again leaves "changed" in out/1.csv and out/2.csv, or, Overwrite off, fails
as they are already there.

What the tests take as given (stage 7b's design contract, notes "stage-07b-design.md"): the refusal of a hand run
("run #12 has what may already have happened, and this run would do it again:", a line for each block, "  send: <what>
at 09:02", or "  item 3, send: <what> at 09:02" in a Loop, then "check whether it happened first, then add --repeat to
do it again, or --no-repeat to leave it and run the rest"), printed as `error: ...` with exit code 2 and no run
recorded; Send Email's what (`the email "<subject>" to <addresses> may already have been sent`); "<block> may already
have done its work" for a block that had not begun sending at a crash; the Log line `needs you: <what> at 09:02:13
(not run again)` and the status "needs you" of a block that --no-repeat leaves; the time is local, of the try's start
of sending (or of the try's start, at a crash).
"""

import asyncio
import datetime as dt
import email
import errno
import json
import os
import re
import socketserver
import subprocess
import sys
import threading
import time
from email import policy
from pathlib import Path

import asyncssh
import pytest
from sshserver import PASSWORD, SSHTestServer
from test_group_modes import LOOP, MANUAL, python, rounds, run, write_flow

EXIT_OK, EXIT_FAILED, EXIT_INVALID = 0, 1, 2
EACH = "each"  # the Loop
TO = "a@example.com"
CHECK = ("check whether it happened first, then add --repeat to do it again, or --no-repeat to leave it and run the "
         "rest")
SOURCES = {"1.csv": "one", "2.csv": "two", "3.csv": "three", "4.csv": "four", "5.csv": "five"}
CHANGED = "changed"


# --- the mail server --------------------------------------------------------------------------------------------------

class MailServer:
    """A local SMTP server; `plan` says what each next connection does (see the module's text)."""

    def __init__(self):
        self.plan: list[str] = []
        self.connections = 0
        self.taken: list[str] = []  # subjects of the messages it took in full, whatever it answered
        self.accepted: list[str] = []  # subjects of the messages it answered 250 to
        self.holding = threading.Event()  # a "hold" or "mute" connection is holding
        self.release = threading.Event()
        self.lock = threading.Lock()
        mail = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    mail.talk(self.rfile, self.wfile)
                except OSError:  # (the run process was killed)
                    pass

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def talk(self, rfile, wfile):
        with self.lock:
            self.connections += 1
            what = self.plan.pop(0) if self.plan else "ok"
        if what == "mute":
            self.holding.set()
            self.release.wait(120)
            return

        def say(line: str):
            wfile.write(line.encode("ascii") + b"\r\n")
            wfile.flush()

        say("220 localhost test mail server")
        while line := rfile.readline():
            verb = line[:4].upper()
            if verb in (b"EHLO", b"HELO"):
                say("250 localhost")
            elif verb == b"RCPT":
                say("450 4.2.1 mailbox busy, try again later" if what == "refuse" else "250 OK")
            elif verb == b"DATA":
                say("354 end with <CRLF>.<CRLF>")
                lines = []
                while (got := rfile.readline()) not in (b".\r\n", b""):
                    lines.append(got[1:] if got.startswith(b"..") else got)
                if not got:
                    return
                subject = str(email.message_from_bytes(b"".join(lines), policy=policy.default)["subject"])
                with self.lock:
                    self.taken.append(subject)
                if what == "drop":
                    return
                if what == "hold":
                    self.holding.set()
                    self.release.wait(120)
                say("250 OK queued")
                with self.lock:
                    self.accepted.append(subject)
            elif verb == b"QUIT":
                say("221 bye")
                return
            else:  # MAIL, RSET, NOOP
                say("250 OK")

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def mailer(env):
    """The mail server, as the connection `mailer` of the test's Taskloom home."""
    server = MailServer()
    (env.home / "connections.yaml").write_text(
        f"mailer:\n  kind: smtp\n  host: 127.0.0.1\n  port: {server.port}\n  sender: taskloom@example.com\n",
        encoding="utf-8")
    yield server
    server.close()


# --- flows ------------------------------------------------------------------------------------------------------------

def send_block(subject: str | None = "Report", retry: dict | None = None, inside: str | None = None) -> dict:
    config = {"connection": "mailer", "to": [TO], "message": "Hi", **({"subject": subject} if subject else {})}
    spec = {"type": "email.send", "config": config, "ui": {"x": 0, "y": 100 if inside else 0}}
    if retry:
        spec["retry"] = retry
    if inside:
        spec["inside"] = inside
    return spec


def mail_flow(folder: Path, retry: dict | None = None) -> Path:
    """manual -> send (the email "Report" to a@example.com) -> after (writes after.txt)."""
    return write_flow(folder, {
        "manual": MANUAL, "send": send_block(retry=retry),
        "after": python("open('after.txt', 'w').close()", inputs=("input",), outputs=(), x=400),
    }, ["manual.start -> send.after", "send.sent -> after.input"])


def mail_loop_flow(folder: Path, subjects: list[str], **settings) -> Path:
    """manual -> make (the subjects) -> each (a Loop, one item at a time; inside it send, the email with the item as
    its subject)."""
    return write_flow(folder, {
        "manual": MANUAL, "make": python(f"output = {subjects!r}", inputs=(), x=-600),
        EACH: {"type": LOOP, "config": {"at_the_same_time": 1, **rounds(**settings)}, "ui": {"x": -300, "y": 0}},
        "send": send_block(subject=None, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> send.subject",
        "send.sent -> each.result"])


def copy_block(folder: Path, overwrite: bool, retry: dict | None = None, inside: str | None = None) -> dict:
    spec = {"type": "files.copy", "config": {"source": (folder / "in").as_posix() + "/*.csv",
                                             "destination": (folder / "out").as_posix() + "/",
                                             "overwrite": overwrite},
            "ui": {"x": 0, "y": 100 if inside else 0}}
    if retry:
        spec["retry"] = retry
    if inside:
        spec["inside"] = inside
    return spec


def copy_flow(folder: Path, overwrite: bool, retry: dict | None = None) -> Path:
    return write_flow(folder, {"manual": MANUAL, "copy": copy_block(folder, overwrite, retry)},
                      ["manual.start -> copy.after"])


def copy_loop_flow(folder: Path, overwrite: bool, **settings) -> Path:
    """manual -> make (one item) -> each (a Loop; inside it copy)."""
    return write_flow(folder, {
        "manual": MANUAL, "make": python("output = ['x']", inputs=(), x=-600),
        EACH: {"type": LOOP, "config": {"at_the_same_time": 1, **rounds(**settings)}, "ui": {"x": -300, "y": 0}},
        "copy": copy_block(folder, overwrite, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> copy.after",
        "copy.files -> each.result"])


# --- the files to copy ------------------------------------------------------------------------------------------------

class Unreadable:
    """A file that cannot be opened until release(): no read permission (POSIX), or held open by the test with no
    sharing (Windows)."""

    def __init__(self, path: Path):
        self.path, self.released = path, False
        if os.name == "nt":
            import ctypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateFileW.restype = ctypes.c_void_p
            k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
            k32.CloseHandle.argtypes = [ctypes.c_void_p]
            handle = k32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)  # GENERIC_READ, no sharing
            assert handle not in (None, ctypes.c_void_p(-1).value), f"could not hold {path} open"
            self._release = lambda: k32.CloseHandle(handle)
        else:
            mode = path.stat().st_mode
            path.chmod(0)
            self._release = lambda: path.chmod(mode)
        try:
            path.open("rb").close()
        except PermissionError:
            return
        self.release()
        raise AssertionError(f"{path} can still be read (the tests run as an administrator?)")

    def release(self):
        if not self.released:
            self.released = True
            self._release()


@pytest.fixture
def files(tmp_path):
    """in/1.csv to in/5.csv, in/3.csv unreadable until released."""
    folder = tmp_path / "in"
    folder.mkdir()
    for name, text in SOURCES.items():
        (folder / name).write_text(text, encoding="utf-8")
    locked = Unreadable(folder / "3.csv")
    yield locked
    locked.release()


def let_the_rest_be_copied(folder: Path, locked: Unreadable):
    """3.csv can be read now; sources 1 and 2 are changed, so copying them again shows."""
    locked.release()
    for name in ("1.csv", "2.csv"):
        (folder / "in" / name).write_text(CHANGED, encoding="utf-8")


def copied(folder: Path) -> dict:
    """out/'s files and what they hold (not hidden ones: a copy under way)."""
    out = folder / "out"
    if not out.is_dir():
        return {}
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(out.iterdir()) if not p.name.startswith(".")}


# --- the command line -------------------------------------------------------------------------------------------------

def cli(env, flow: Path, *args, code: int | None = None, **kw) -> subprocess.CompletedProcess:
    result = env.taskloom("run", flow, *args, **kw)
    if code is not None:
        assert result.returncode == code, (f"exit code {result.returncode}, not {code}\n"
                                           + result.stdout[-3000:] + result.stderr[-3000:])
    return result


def start(env, flow: Path, *args) -> tuple[subprocess.Popen, Path]:
    """`taskloom run` in the background; its output goes to a file (nothing has to read it while it runs)."""
    log = env.root / f"run-{len(list(env.root.glob('run-*.txt')))}.txt"
    with log.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen([sys.executable, "-m", "taskloom.cli", "run", str(flow), *map(str, args)],
                                env=env.env, cwd=env.root, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT)
    return proc, log


def crashed_while_holding(env, server: "MailServer | HeldServer", flow: Path) -> tuple[int, dt.datetime, dt.datetime]:
    """Run the flow and kill the run process once the server (the mail server, or the HeldServer) holds what it was
    sent: (that run, when it started, when it was killed)."""
    begun = dt.datetime.now()
    proc, log = start(env, flow)
    try:
        held = server.holding.wait(90)
    finally:
        proc.kill()
        proc.wait(30)
    killed = dt.datetime.now()
    assert held, "the server was never reached:\n" + log.read_text(encoding="utf-8")[-3000:]
    return env.last_run()[0], begun, killed


def times(begun: dt.datetime, ended: dt.datetime, form: str) -> set[str]:
    """Every local time from `begun` to `ended`, written so (to the second)."""
    return {dt.datetime.fromtimestamp(s).strftime(form)
            for s in range(int(begun.timestamp()), int(ended.timestamp()) + 2)}


def refusal(result: subprocess.CompletedProcess, run_id: int) -> list[str]:
    """The lines a refused hand run lists, one for each block that may already have done its work."""
    assert result.returncode == EXIT_INVALID, (f"not refused (exit code {result.returncode})\n"
                                               + result.stdout[-3000:] + result.stderr[-3000:])
    lines = result.stderr.splitlines()
    head = f"error: run #{run_id} has what may already have happened, and this run would do it again:"
    assert head in lines and CHECK in lines[lines.index(head):], result.stderr[-3000:]
    first = lines.index(head) + 1
    return lines[first:lines.index(CHECK, first)]


def listed(line: str, where: str, what: str, begun: dt.datetime, ended: dt.datetime):
    """`line` lists `what` (at `where`: "send" or "item 2, send") at a time from `begun` to `ended` (hh:mm)."""
    found = re.fullmatch(re.escape(f"  {where}: {what}") + r" at (\d\d:\d\d)", line)
    assert found, f"{line!r} is not '  {where}: {what} at hh:mm'"
    assert found[1] in times(begun, ended, "%H:%M"), f"{found[1]} is not when it was sent ({begun} to {ended})"


def sent(subject: str) -> str:
    return f'the email "{subject}" to {TO} may already have been sent'


def events(stdout: str) -> list[dict]:
    return [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]


# --- P1: "nothing done" is tried again freely (RL-14) -----------------------------------------------------------------

# row P1
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("way", ["its own Retry", "the rounds"])
def test_p1_a_mail_server_saying_try_later_to_the_recipient_is_tried_again_and_by_hand_with_no_question(
        env, mailer, way):
    """P1: the mail server answers the recipient "450 try again later" twice: the message never went, so the second
    try comes (by the block's own Retry, or by the Loop's rounds); then `taskloom run --from` sends it with no
    question and no flag."""
    if way == "its own Retry":
        flow = mail_flow(env.root, retry={"policy": "fixed", "delay": 0, "max_attempts": 2})
        again, subjects = "send", ["Report"]
    else:
        flow = mail_loop_flow(env.root, ["Report a"], mode="T", tries=2, wait="0")
        again, subjects = EACH, ["Report a"]
    mailer.plan = ["refuse", "refuse"]

    cli(env, flow, code=EXIT_FAILED)
    failed_run = env.last_run()[0]

    assert mailer.connections == 2, f"tried {mailer.connections} time(s), not 2: nothing was done, so it is tried again"
    assert mailer.taken == []
    cli(env, flow, "--from", again, "--inputs-from", failed_run, code=EXIT_OK)
    assert mailer.accepted == subjects


# --- P2: "part done" goes on with the rest and never redoes the done part (RL-14) -------------------------------------

def releasing_after_the_first_failure(folder: Path, locked: Unreadable):
    """A sink of the run's events: once copy's first try failed (its Log says so, or it finished failed in a round),
    the rest can be copied."""

    def sink(event: dict):
        if locked.released or event.get("block") != "copy":
            return
        if (event["event"] == "log" and event.get("level") in ("ERROR", "WARNING", "RETRY")
                or event["event"] == "block_finished" and event.get("status") != "success"):
            let_the_rest_be_copied(folder, locked)

    return sink


def what_copy_said(events_: list[dict]) -> list:
    return [(e["event"], e.get("status") or e.get("message")) for e in events_ if e.get("block") == "copy"]


# row P2
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("overwrite", [True, False], ids=["Overwrite on", "Overwrite off"])
@pytest.mark.parametrize("way", ["its own Retry", "the rounds"])
def test_p2_copy_files_tried_again_after_file_3_failed_copies_only_3_to_5_and_never_1_and_2_again(
        tmp_path, files, way, overwrite):
    """P2: Copy Files copied 1.csv and 2.csv, then 3.csv could not be read; the next try (the block's own Retry, or
    the Loop's next round) copies 3 to 5 only: out/1.csv and out/2.csv keep what was copied first, though their
    sources changed since, and with Overwrite off the try does not fail on them."""
    if way == "its own Retry":
        flow = copy_flow(tmp_path, overwrite, retry={"policy": "fixed", "delay": 0, "max_attempts": 2})
    else:
        flow = copy_loop_flow(tmp_path, overwrite, mode="T", tries=2, wait="1m")

    ran = run(tmp_path, flow, sinks=(releasing_after_the_first_failure(tmp_path, files),))

    assert files.released, f"copy never failed: {what_copy_said(ran.events)}"
    assert copied(tmp_path) == SOURCES, what_copy_said(ran.events)
    assert ran.status == "success", what_copy_said(ran.events)


# row P2
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("overwrite", [True, False], ids=["Overwrite on", "Overwrite off"])
def test_p2_carrying_on_the_loop_by_hand_after_copy_failed_at_file_3_copies_only_3_to_5(env, files, overwrite):
    """P2: in a Loop, Copy Files copied 1.csv and 2.csv, then failed at 3.csv; `taskloom run --from each` carries the
    item on from copy, which copies 3 to 5 only."""
    flow = copy_loop_flow(env.root, overwrite)
    cli(env, flow, code=EXIT_FAILED)
    failed_run = env.last_run()[0]
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two"}
    let_the_rest_be_copied(env.root, files)

    result = cli(env, flow, "--from", EACH, "--inputs-from", failed_run)

    assert copied(env.root) == SOURCES, result.stdout[-3000:] + result.stderr[-3000:]
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


# row P2
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("overwrite", [True, False], ids=["Overwrite on", "Overwrite off"])
def test_p2_running_from_copy_by_hand_after_it_failed_at_file_3_copies_only_3_to_5(env, files, overwrite):
    """P2, outside a group: Copy Files copied 1.csv and 2.csv, then failed at 3.csv; `taskloom run --from copy` tries
    it again by hand, which copies 3 to 5 only."""
    flow = copy_flow(env.root, overwrite)
    cli(env, flow, code=EXIT_FAILED)
    failed_run = env.last_run()[0]
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two"}
    let_the_rest_be_copied(env.root, files)

    result = cli(env, flow, "--from", "copy", "--inputs-from", failed_run)

    assert copied(env.root) == SOURCES, result.stdout[-3000:] + result.stderr[-3000:]
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


# --- P16: run by hand from a block before a part-done Copy Files, it does all its files again (RL-14) -----------------

def make_then_copy_flow(folder: Path, overwrite: bool) -> Path:
    """manual -> make (the block before copy, which may make copy's sources again) -> copy."""
    return write_flow(folder, {"manual": MANUAL, "make": python("output = 'made'", inputs=(), x=-300),
                               "copy": copy_block(folder, overwrite)},
                      ["manual.start -> make.after", "make.output -> copy.after"])


# row P16
@pytest.mark.invariant("RL-14")
def test_p16_running_by_hand_from_the_block_before_a_part_done_copy_copies_all_five_again_over_its_own_copies(
        env, files):
    """P16: Copy Files (Overwrite off) copied 1.csv and 2.csv, then failed at 3.csv; their sources are made again with
    new content. `taskloom run --from make`, the block before copy, runs copy anew: it copies all five again, none
    skipped, and replaces out/1.csv and out/2.csv, which its own earlier try put there, instead of failing on them."""
    flow = make_then_copy_flow(env.root, overwrite=False)
    cli(env, flow, code=EXIT_FAILED)
    failed_run = env.last_run()[0]
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two"}
    let_the_rest_be_copied(env.root, files)

    result = cli(env, flow, "--from", "make", "--inputs-from", failed_run)

    assert copied(env.root) == {**SOURCES, "1.csv": CHANGED, "2.csv": CHANGED}, (result.stdout[-3000:]
                                                                                  + result.stderr[-3000:])
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


# row P16
@pytest.mark.invariant("RL-14")
def test_p16_running_by_hand_from_the_block_before_a_part_done_copy_still_fails_on_a_file_there_before_it(env, files):
    """P16, the guard: out/6.csv was at the target before the first try (with no 6.csv to copy then); copy (Overwrite
    off) copied 1.csv and 2.csv, then failed at 3.csv. With in/6.csv made since, `taskloom run --from make` fails on
    out/6.csv, which is not copy's own, and leaves it as it was."""
    (env.root / "out").mkdir()
    (env.root / "out" / "6.csv").write_text("there before", encoding="utf-8")
    flow = make_then_copy_flow(env.root, overwrite=False)
    cli(env, flow, code=EXIT_FAILED)
    failed_run = env.last_run()[0]
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two", "6.csv": "there before"}
    files.release()
    (env.root / "in" / "6.csv").write_text("six", encoding="utf-8")

    result = cli(env, flow, "--from", "make", "--inputs-from", failed_run, "--json-events", code=EXIT_FAILED)

    assert (env.root / "out" / "6.csv").read_text(encoding="utf-8") == "there before"
    why = [e.get("error", "") for e in events(result.stdout) if e.get("event") == "block_finished"
           and e.get("block") == "copy" and e.get("status") != "success"]
    assert len(why) == 1 and "already exists" in why[0] and "out/6.csv" in why[0], what_copy_said(events(result.stdout))


# --- P17: after a crash part way through Copy Files, carrying on copies only the rest (RL-14) -------------------------

def a_pipe_at_3(folder: Path) -> Path:
    """in/1.csv to in/5.csv, but in/3.csv a named pipe: a copy that opens it waits for the test to open its other end,
    then for what the test writes to it (nothing). Returns the pipe."""
    (folder / "in").mkdir()
    for name, text in SOURCES.items():
        if name != "3.csv":
            (folder / "in" / name).write_text(text, encoding="utf-8")
    os.mkfifo(folder / "in" / "3.csv")
    return folder / "in" / "3.csv"


def crashed_while_copying_3(env, flow: Path, pipe: Path) -> int:
    """Run the flow and kill the run process while its copy reads 3.csv (the pipe, held open by the test with nothing
    written), so after 1.csv and 2.csv were copied: that run."""
    proc, log = start(env, flow)
    end, give_up = None, time.monotonic() + 90
    try:
        while end is None and proc.poll() is None and time.monotonic() < give_up:
            try:  # opens only once copy has the pipe open to read it
                end = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as e:
                if e.errno != errno.ENXIO:  # (ENXIO: no reader yet)
                    raise
                time.sleep(0.02)
    finally:
        proc.kill()
        proc.wait(30)
        if end is not None:
            os.close(end)
    assert end is not None, "copy never read 3.csv:\n" + log.read_text(encoding="utf-8")[-3000:]
    return env.last_run()[0]


# row P17
@pytest.mark.invariant("RL-14")
@pytest.mark.skipif(sys.platform == "win32", reason="holds the copy at 3.csv with a named pipe (POSIX only)")
@pytest.mark.parametrize("overwrite", [True, False], ids=["Overwrite on", "Overwrite off"])
@pytest.mark.parametrize("where", ["outside a group", "in a Loop"])
def test_p17_after_a_crash_while_copy_files_was_part_way_carrying_on_by_hand_copies_only_the_rest(
        env, where, overwrite):
    """P17: the run process is killed while Copy Files reads 3.csv, 1.csv and 2.csv copied; their sources change
    since. Carrying on by hand (`taskloom run --from copy`, or `--from each` in a Loop) copies 3 to 5 only: out/1.csv
    and out/2.csv keep what was copied first, and with Overwrite off it does not fail on them."""
    pipe = a_pipe_at_3(env.root)
    flow, again = ((copy_flow(env.root, overwrite), "copy") if where == "outside a group"
                   else (copy_loop_flow(env.root, overwrite), EACH))
    crashed = crashed_while_copying_3(env, flow, pipe)
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two"}
    pipe.unlink()
    for name, text in (("1.csv", CHANGED), ("2.csv", CHANGED), ("3.csv", "three")):
        (env.root / "in" / name).write_text(text, encoding="utf-8")

    result = cli(env, flow, "--from", again, "--inputs-from", crashed)

    assert copied(env.root) == SOURCES, result.stdout[-3000:] + result.stderr[-3000:]
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


class HeldServer(SSHTestServer):
    """The tests' SSH server (tests/sshserver.py, its home env.root / "server"), whose SFTP holds the first file it is
    sent whose name holds 3.csv, before writing it, until the test ends (`holding` is set then; `release` ends it)."""

    def __init__(self, home: Path):
        super().__init__(home)
        self.holding, self.release, self.held = threading.Event(), threading.Event(), False

    def _sftp(self, chan):
        home, server = self.home.encode(), self

        class Held(asyncssh.SFTPServer):
            def map_path(self, path):
                return path if path.startswith(b"/") else os.path.join(home, path)

            async def open(self, path, pflags, attrs):
                if pflags & asyncssh.FXF_WRITE and b"3.csv" in path.rsplit(b"/", 1)[-1] and not server.held:
                    server.held = True
                    server.holding.set()
                    await asyncio.get_running_loop().run_in_executor(None, server.release.wait, 120)
                    raise asyncssh.SFTPFailure("the test ended")
                return super().open(path, pflags, attrs)

        return Held(chan)


@pytest.fixture
def held_server(env):
    """The HeldServer, as the connection `appserver` of the test's Taskloom home."""
    (env.root / "server").mkdir()
    server = HeldServer(env.root / "server").start()
    env.write("home/connections.yaml", server.connection())
    env.set_secret("appserver.password", PASSWORD)
    yield server
    server.release.set()
    server.stop()


# row P17
@pytest.mark.invariant("RL-14")
def test_p17_after_a_crash_while_copy_files_sent_file_3_to_a_server_carrying_on_by_hand_sends_only_the_rest(
        env, held_server):
    """P17, on every system (Windows too): Copy Files (Overwrite off) sends in/1.csv to in/5.csv to the server's out/;
    the run process is killed while the server holds file 3, 1.csv and 2.csv sent; their sources change since.
    `taskloom run --from copy` sends 3 to 5 only: the server's out/1.csv and out/2.csv keep what was sent first, and it
    does not fail on them."""
    (env.root / "in").mkdir()
    for name, text in SOURCES.items():
        (env.root / "in" / name).write_text(text, encoding="utf-8")
    flow = write_flow(env.root, {"manual": MANUAL, "copy": {"type": "files.copy", "config": {
        "source": (env.root / "in").as_posix() + "/*.csv", "destination_server": "appserver", "destination": "out/",
        "overwrite": False}, "ui": {"x": 0, "y": 0}}}, ["manual.start -> copy.after"])
    crashed, _, _ = crashed_while_holding(env, held_server, flow)
    assert copied(env.root / "server") == {"1.csv": "one", "2.csv": "two"}
    for name in ("1.csv", "2.csv"):
        (env.root / "in" / name).write_text(CHANGED, encoding="utf-8")

    result = cli(env, flow, "--from", "copy", "--inputs-from", crashed)

    assert copied(env.root / "server") == SOURCES, result.stdout[-3000:] + result.stderr[-3000:]
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


# --- R5: the command line cannot ask, so it refuses and names the flags (RL-15) ---------------------------------------

def dropped_run(env, mailer: MailServer, flow: Path, plan: list[str]) -> tuple[int, dt.datetime, dt.datetime]:
    """A run in which the mail server took a message and closed the connection without an answer: (that run, when it
    started, when it ended)."""
    mailer.plan = plan
    begun = dt.datetime.now()
    cli(env, flow, code=EXIT_FAILED)
    return env.last_run()[0], begun, dt.datetime.now()


# row R5
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("how", ["--from", "--only"])
def test_r5_taskloom_run_by_hand_on_an_email_that_may_have_been_sent_is_refused_naming_it_and_the_flags(
        env, mailer, how):
    """R5: the mail server took "Report" and closed without an answer, so it may have been sent. `taskloom run --from
    send` (or --only send) cannot ask: it is refused before a run is recorded, naming the email, when it went (hh:mm)
    and --repeat / --no-repeat; nothing is sent. A whole run, as the scheduler starts one, is not refused."""
    flow = mail_flow(env.root)
    failed_run, begun, ended = dropped_run(env, mailer, flow, ["drop"])
    connections = mailer.connections

    result = cli(env, flow, how, "send", "--inputs-from", failed_run)

    lines = refusal(result, failed_run)
    assert len(lines) == 1, lines
    listed(lines[0], "send", sent("Report"), begun, ended)
    assert env.last_run()[0] == failed_run, "a run was recorded"
    assert mailer.connections == connections and not (env.root / "after.txt").exists()
    cli(env, flow, "--scheduled", "cron 0 7 * * *", code=EXIT_OK, stdin=subprocess.DEVNULL)
    assert mailer.accepted == ["Report"]


# row R5
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("args", [("--from", EACH), ("--from", EACH, "--all-items"), ("--only", EACH)],
                         ids=["carry on", "all items", "only the Loop"])
def test_r5_taskloom_run_by_hand_on_a_loop_whose_item_2_may_have_been_sent_is_refused_naming_item_2(
        env, mailer, args):
    """R5: in a Loop over 3 emails, item 1 was sent, then the mail server took item 2's and closed without an answer.
    Carrying the Loop on, running all its items or only it, by hand, is refused before a run is recorded, naming item
    2's email and when it went; nothing is sent."""
    flow = mail_loop_flow(env.root, ["Report a", "Report b", "Report c"])
    failed_run, begun, ended = dropped_run(env, mailer, flow, ["ok", "drop"])
    connections = mailer.connections

    result = cli(env, flow, *args, "--inputs-from", failed_run)

    lines = refusal(result, failed_run)
    assert len(lines) == 1, lines
    listed(lines[0], "item 2, send", sent("Report b"), begun, ended)
    assert env.last_run()[0] == failed_run, "a run was recorded"
    assert mailer.connections == connections


# row R5
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("where", ["outside a group", "in a Loop"])
def test_r5_with_repeat_the_email_that_may_have_been_sent_is_sent_again(env, mailer, where):
    """R5: --repeat, the flag the refusal names: the email that may have been sent is sent again, and the run goes
    on (after it; in the Loop, item 3 too)."""
    if where == "outside a group":
        flow, plan, again, after = mail_flow(env.root), ["drop"], "send", ["Report"]
    else:
        flow, plan, again, after = (mail_loop_flow(env.root, ["Report a", "Report b", "Report c"]), ["ok", "drop"],
                                    EACH, ["Report a", "Report b", "Report c"])
    failed_run, _, _ = dropped_run(env, mailer, flow, plan)

    cli(env, flow, "--from", again, "--inputs-from", failed_run, "--repeat", code=EXIT_OK)

    assert mailer.accepted == after
    if where == "outside a group":
        assert (env.root / "after.txt").exists()


# row R5
@pytest.mark.invariant("RL-15")
def test_r5_with_no_repeat_the_email_is_not_sent_again_and_shows_needs_you_with_when_it_went(env, mailer):
    """R5: --no-repeat, outside a group: send is not run again; it shows "needs you", its Log saying what may have
    happened and when (hh:mm:ss), and the block after it does not run; the run fails."""
    flow = mail_flow(env.root)
    failed_run, begun, ended = dropped_run(env, mailer, flow, ["drop"])
    connections = mailer.connections

    result = cli(env, flow, "--from", "send", "--inputs-from", failed_run, "--no-repeat", "--json-events",
                 code=EXIT_FAILED)

    assert mailer.connections == connections, "send ran again"
    run_id = env.last_run()[0]
    assert run_id != failed_run and env.block_status(run_id).get("send") == "needs you", env.block_status(run_id)
    said = [e["message"] for e in events(result.stdout) if e.get("event") == "log" and e.get("block") == "send"]
    line = re.compile(re.escape(f"needs you: {sent('Report')} at ") + r"(\d\d:\d\d:\d\d) \(not run again\)")
    found = [m for m in map(line.fullmatch, said) if m]
    assert len(found) == 1, said
    assert found[0][1] in times(begun, ended, "%H:%M:%S")
    assert not (env.root / "after.txt").exists()


# row R5
@pytest.mark.invariant("RL-15")
def test_r5_with_no_repeat_a_loop_leaves_item_2_needing_you_and_runs_the_rest(env, mailer):
    """R5: --no-repeat, carrying a Loop on: item 2, whose email may have been sent, is not run again and needs you;
    item 3, which never ran, is sent; the Loop shows "needs you" and the run fails."""
    flow = mail_loop_flow(env.root, ["Report a", "Report b", "Report c"])
    failed_run, _, _ = dropped_run(env, mailer, flow, ["ok", "drop"])
    taken = list(mailer.taken)

    cli(env, flow, "--from", EACH, "--inputs-from", failed_run, "--no-repeat", code=EXIT_FAILED)

    assert mailer.taken == [*taken, "Report c"]
    run_id = env.last_run()[0]
    assert run_id != failed_run and env.block_status(run_id).get(EACH) == "needs you", env.block_status(run_id)


# --- Q6: a block running at a crash may have happened, from when it started (RL-15) -----------------------------------

# row Q6
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("plan, what", [("hold", sent("Report")), ("mute", "send may already have done its work")],
                         ids=["while the server held its answer", "before anything was sent"])
def test_q6_after_a_crash_while_sending_an_email_running_it_again_by_hand_is_refused(env, mailer, plan, what):
    """Q6: the run process is killed while send runs (the mail server holding its answer to the message, or saying
    nothing yet): send may have happened, from the time its try began (sending): `taskloom run --from send` is refused,
    naming it."""
    flow = mail_flow(env.root)
    mailer.plan = [plan]
    crashed, begun, killed = crashed_while_holding(env, mailer, flow)
    connections = mailer.connections

    result = cli(env, flow, "--from", "send", "--inputs-from", crashed)

    lines = refusal(result, crashed)
    assert len(lines) == 1, lines
    listed(lines[0], "send", what, begun, killed)
    assert mailer.connections == connections


# row Q6
@pytest.mark.invariant("RL-15")
def test_q6_after_a_crash_while_item_2_sent_its_email_carrying_the_loop_on_by_hand_is_refused_naming_item_2(
        env, mailer):
    """Q6: in a Loop over 3 emails, item 1 was sent; the run process is killed while the mail server holds its answer
    to item 2's: carrying the Loop on by hand is refused, naming item 2's email."""
    flow = mail_loop_flow(env.root, ["Report a", "Report b", "Report c"])
    mailer.plan = ["ok", "hold"]
    crashed, begun, killed = crashed_while_holding(env, mailer, flow)
    connections = mailer.connections

    result = cli(env, flow, "--from", EACH, "--inputs-from", crashed)

    lines = refusal(result, crashed)
    assert len(lines) == 1, lines
    listed(lines[0], "item 2, send", sent("Report b"), begun, killed)
    assert mailer.connections == connections
