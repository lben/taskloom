"""Stage 7b: how far a failed try got, block by block (docs/promises/outcomes.yaml RL-13, with RL-14 and RL-16; rows
O1-O18, P15 and S8-S10 of the stage's combinations table), and API Request's 60 s without an answer.

Send Email, API Request with POST, PUT, PATCH or DELETE, Run Query that is not a read and the SSH blocks tell "nothing
done" when they failed before their work went out, and "may have happened" (with what, in the block's own words, and
when) once it may have; reads tell nothing. Move, Copy and Delete Files tell "part done" with the files they did, and
their next try goes on with the rest; they never tell "may have happened". An API Request gives up on a server that
sends nothing for 60 s (or its own Timeout), never on one that keeps sending.

Through the real entry points only: `taskloom run --json-events` (mail, SSH and database blocks, as a scheduled run
runs them) and the engine's run in this process (API Request, where a test lowers the 60 s, and the Files blocks, on
a fake clock whose waits let the test act between two tries); the editor window for curl's -m. The servers are this
test's own, on this computer: a mail server that answers each SMTP command as the test says, a web server that holds,
resets or trickles, an SSH server whose commands the test answers (and that can refuse a channel), and a way into the
H2 database that drops the line once a query went.

What the tests take as given (notes "stage-07b-design.md", shared with the implementers): a failed block's error
output carries "outcome": {"outcome": "nothing done" | "part done" | "may have happened", ...}; "may have happened"
adds "at" (the local date and time, to the second, the try began sending) and "what"; "part done" adds "done" (each
{"source", "target", "step"}) and "said"; the same dict is in runs/<run>/<block>/outcome.json for "part done" and "may
have happened", and no such file is left for "nothing done" or a try that worked; the WARNING Log line "part done:
<said>"; the words of what may have happened for each block; servers.NO_ANSWER_SECONDS and the error "no answer from
<host:port> within <n> s"; a file is copied to a hidden ".<name>.taskloom-part" beside its target, then put in place."""

import asyncio
import datetime as dt
import json
import os
import re
import socket
import sys
import threading
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path

import asyncssh
import fakeclock
import pytest
from fakeclock import FakeClock
from sshserver import PASSWORD, USER, free_port

from tests.test_api_request import closed_port, silent_port
from tests.test_error_kinds import (PROXY_VARIABLES, RETRY3, Gate, alone, connections, database, h2_database, locked,
                                    mail, run, says_not_again, shown, write_flow)
from tests.test_reliable_io_errors_mutants import finished, kept_error, read_json, with_handler
from tests.test_run_query_cancel import Cli

NOTHING = {"outcome": "nothing done"}
MAY, PART = "may have happened", "part done"
AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")  # local date and time, to the second
RETRY_1M = {"policy": "fixed", "delay": "1m", "max_attempts": 2}  # the block's own Retry: a second try a minute later
FIVE = ["1.csv", "2.csv", "3.csv", "4.csv", "5.csv"]
NOT_AS_ROOT = pytest.mark.skipif(sys.platform != "win32" and os.geteuid() == 0,
                                 reason="root reads and deletes any file, so none can fail to")


# --- what a failed block told ----------------------------------------------------------------------------------------

def caught(env, flow: tuple) -> tuple[tuple, Path]:
    """The flow with a Python Code block that keeps step's error output in error.json: (the flow, that file)."""
    kept = env.root / "error.json"
    if kept.exists():
        kept.unlink()
    return with_handler(flow, kept_error(kept)), kept


def told(kept: Path):
    """The outcome step's error output carried (None: none)."""
    return read_json(kept).get("outcome")


def on_disk(env, run_id=None, block="step"):
    """The block's outcome.json of the run (the last one if not given), None when there is none."""
    run_id = run_id if run_id is not None else env.last_run()[0]
    path = env.home / "runs" / str(run_id) / block / "outcome.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def now() -> dt.datetime:
    return dt.datetime.now()


def assert_may_have(found, what: str, since: dt.datetime, until: dt.datetime):
    """`found` says "may have happened", `what`, at a time within the run (to the second)."""
    assert isinstance(found, dict) and found.get("outcome") == MAY, f"expected {MAY!r}, got {found}"
    assert found.get("what") == what, found
    at = found.get("at") or ""
    assert AT.fullmatch(at), f"'at' is not a local date and time to the second: {at!r}"
    second = dt.timedelta(seconds=1)
    assert since.replace(microsecond=0) - second <= dt.datetime.fromisoformat(at) <= until + second, (at, since, until)


def part_done(found, said: str):
    assert isinstance(found, dict) and found.get("outcome") == PART, f"expected {PART!r}, got {found}"
    assert found.get("said") == said, found
    return [(Path(s["source"]).name, Path(s["target"]).name if s["target"] else None, s["step"])
            for s in found["done"]]


# --- runs in this process --------------------------------------------------------------------------------------------

def run_in(home, path: Path, clock=None, watchdog: float = 60):
    """The flow at `path` run by the engine's public run in this process: (its result, its events). Stopped if still
    going after `watchdog` real seconds, which fails the test."""
    from taskloom.engine import run_flow
    from taskloom.flow import load_flow
    from taskloom.registry import discover

    home.blocks_dir.mkdir(parents=True, exist_ok=True)
    events, cancel, stuck = [], threading.Event(), []
    timer = threading.Timer(watchdog, lambda: (stuck.append(True), cancel.set()))
    timer.daemon = True
    timer.start()
    try:
        result = run_flow(load_flow(path), discover(home.blocks_dir), home, sinks=(events.append,), cancel=cancel,
                          clock=clock)
    finally:
        timer.cancel()
        fakeclock.reset()
    assert not stuck, f"the run was still going after {watchdog:g} s: {log_of(events)}"
    return result, events


def run_here(env, flow: tuple, clock=None, watchdog: float = 60):
    from taskloom.config import Home

    return run_in(Home(env.home), write_flow(env, flow), clock, watchdog)


def log_of(events, block="step") -> list[str]:
    return [e["message"] for e in events if e.get("event") == "log" and e.get("block") == block]


def warned(events, message: str, block="step") -> bool:
    return any(e.get("event") == "log" and e.get("block") == block and e.get("level") == "WARNING"
               and e.get("message") == message for e in events)


def error_of(events, block="step") -> str:
    ends = [e for e in events if e.get("event") == "block_finished" and e.get("block") == block]
    assert ends, f"{block} never finished: {log_of(events, block)}"
    return ends[-1].get("error") or ""


@pytest.fixture
def here(env, monkeypatch):
    """The test's env, its runs in this process going straight to the test's servers (no proxy of this computer's)."""
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("no_proxy", "*")
    return env


# --- Send Email: a mail server answering as the test says ------------------------------------------------------------

class MailStub:
    """A mail server on this computer that answers each SMTP command as `replies` says, by its verb (MAIL, RCPT, DATA;
    END for the end of the message; QUIT), else "250 OK" (DATA: "354 go on", QUIT: "221 bye"); the reply "drop" closes
    the connection instead of answering. `messages`: the messages it got to their end."""

    def __init__(self, **replies):
        self.replies, self.messages, self.held = replies, 0, []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port, self.open = self.sock.getsockname()[1], True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.open:
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.held.append(conn)
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        conn.settimeout(30)
        lines = conn.makefile("rb")

        def say(verb: str, usual: str) -> bool:
            reply = self.replies.get(verb, usual)
            if reply == "drop":
                conn.shutdown(socket.SHUT_RDWR)
                return False
            conn.sendall(reply.encode() + b"\r\n")
            return True

        try:
            if not say("HELLO", "220 stub ready"):
                return
            while line := lines.readline():
                verb = line.split(b" ")[0].strip().upper().decode()
                if verb in ("EHLO", "HELO"):
                    conn.sendall(b"250-stub\r\n250 HELP\r\n")
                elif verb == "DATA":
                    if not say("DATA", "354 go on"):
                        return
                    if self.replies.get("DATA", "354").startswith("354"):
                        while lines.readline() not in (b".\r\n", b""):
                            pass
                        self.messages += 1
                        if not say("END", "250 OK"):
                            return
                elif verb == "QUIT":
                    say("QUIT", "221 bye")
                    return
                elif not say(verb, "250 OK"):
                    return
        except OSError:
            pass
        finally:
            lines.close()
            conn.close()

    def close(self):
        self.open = False
        self.sock.close()
        for conn in self.held:
            try:
                conn.close()
            except OSError:
                pass


@contextmanager
def mail_stub(env, to=("ana@example.com",), cc=(), **replies):
    """A MailStub as the connection `mail`: (it, a Send Email block sending "Sales" through it to `to` and `cc`)."""
    stub = MailStub(**replies)
    connections(env, mail={"kind": "smtp", "host": "127.0.0.1", "port": stub.port, "security": "none",
                           "sender": "taskloom@example.com"})
    try:
        yield stub, {"type": "email.send", "config": {"connection": "mail", "to": list(to), "cc": list(cc),
                                                      "subject": "Sales", "message": "Hi"}}
    finally:
        stub.close()


REFUSED = {  # how the mail server refuses the message, before it takes it
    "the sender": {"MAIL": "550 5.7.1 sender not allowed"},
    "every recipient": {"RCPT": "550 5.1.1 no such user"},
    "DATA": {"DATA": "554 5.5.1 no valid recipients"},
    "the end of the message, for now": {"END": "451 4.3.0 try again later"},
    "the end of the message, for good": {"END": "554 5.6.0 message refused"},
}


@pytest.mark.invariant("RL-13")
@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("refused", list(REFUSED))
def test_o1_send_email_the_mail_server_refused_before_taking_the_message_did_nothing(env, refused):
    # O1: sender refused, every recipient refused, DATA refused, the end of the message refused: "nothing done".
    with mail_stub(env, to=["ana@example.com", "ben@example.com"], **REFUSED[refused]) as (stub, block):
        flow, kept = caught(env, alone(block))
        r = run(env, write_flow(env, flow))
    assert finished(r)["status"] == "failed", shown(r)
    assert told(kept) == NOTHING, shown(r)
    assert on_disk(env) is None


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("why", ["no recipients", "an attachment is not found"])
def test_o1_send_email_that_failed_before_sending_started_did_nothing(env, why):
    # O1: errors before sending starts (no recipients, attachment not found): "nothing done".
    with mail_stub(env, to=[] if why == "no recipients" else ["ana@example.com"]) as (stub, block):
        blocks, edges = alone(block)
        if why == "an attachment is not found":
            missing = (env.root / "missing.csv").as_posix()
            blocks = {**blocks, "make": {"type": "logic.python", "config": {"inputs": [], "code": f"output = [{missing!r}]"}}}
            edges = [*edges, "go.start -> make.after", "make.output -> step.attachments"]
        flow, kept = caught(env, (blocks, edges))
        r = run(env, write_flow(env, flow))
        assert stub.messages == 0, shown(r)
    assert finished(r)["status"] == "failed", shown(r)
    assert told(kept) == NOTHING, shown(r)


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("why, reason", [("the login is refused", "a wrong password or a locked account"),
                                         ("the mail server's address is missing", "a setting is missing")])
def test_o1_send_email_that_can_never_work_is_tried_once_and_did_nothing(env, why, reason):
    # O1: login refused and a missing setting stay "can never work" (RL-5), and nothing was done.
    if why == "the login is refused":
        with mail(env, password="not-the-password") as box:
            flow, kept = caught(env, alone(box.block, retry=RETRY3))
            r = run(env, write_flow(env, flow))
    else:
        connections(env, mail={"kind": "smtp", "host": "", "port": 25, "security": "none",
                               "sender": "taskloom@example.com"})
        block = {"type": "email.send", "config": {"connection": "mail", "to": ["ana@example.com"], "subject": "Sales"}}
        flow, kept = caught(env, alone(block, retry=RETRY3))
        r = run(env, write_flow(env, flow))
    assert finished(r)["attempts"] == 1 and says_not_again(r, reason), shown(r)
    assert told(kept) == NOTHING, shown(r)


@pytest.mark.invariant("RL-13")
def test_o2_send_email_whose_line_dropped_after_the_message_before_the_answer_may_have_sent_it(env):
    # O2: the connection drops after the message, before the server's answer: "may have happened", kept on disk.
    with mail_stub(env, END="drop") as (stub, block):
        flow, kept = caught(env, alone(block))
        since = now()
        r = run(env, write_flow(env, flow))
        until = now()
        assert stub.messages == 1, shown(r)
    assert_may_have(told(kept), 'the email "Sales" to ana@example.com may already have been sent', since, until)
    assert on_disk(env) == told(kept)


@pytest.mark.invariant("RL-13")
def test_o2_what_may_have_been_sent_names_the_first_three_addresses_and_how_many_more(env):
    # O2: the words of what may have happened: to whom (at most 3 addresses, then "and 2 more") and its subject.
    to, cc = ["a1@example.com", "a2@example.com", "a3@example.com"], ["c1@example.com", "c2@example.com"]
    with mail_stub(env, to=to, cc=cc, END="drop") as (_, block):
        flow, kept = caught(env, alone(block))
        r = run(env, write_flow(env, flow))
    found = told(kept)
    assert isinstance(found, dict) and found.get("outcome") == MAY, (found, shown(r))
    what = found["what"]
    assert what.startswith('the email "Sales" to a1@example.com') and what.endswith(
        " and 2 more may already have been sent"), what
    places = [what.find(address) for address in to]
    assert -1 not in places and places == sorted(places), what
    assert not any(address in what for address in cc), what


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("quit_reply", ["500 5.0.0 not now", "drop"])
def test_o3_send_email_whose_message_was_accepted_works_though_closing_the_connection_then_fails(env, quit_reply):
    # O3: the server accepted the message (250); its answer to QUIT, or the closing, then fails: the block worked.
    with mail_stub(env, QUIT=quit_reply) as (stub, block):
        r = run(env, write_flow(env, alone(block)))
        assert stub.messages == 1, shown(r)
    assert (r.code, finished(r)["status"]) == (0, "success"), shown(r)


# --- API Request: a web server that holds, resets or trickles --------------------------------------------------------

class Web:
    """A web server on this computer doing to each request, in order, what `plan` says (then "ok"): "ok" answers 200;
    a number answers that status; "hold" takes the request and never answers; "deaf" takes the connection and never
    reads it; "reset" resets the connection once it has the request's head and 64 KiB of its body; "slow" answers
    200 after 3 s; "trickle" answers 200 with 20 parts of 1000 bytes, 0.2 s apart (4 s in all). `requests`: (method,
    path) of each request it read."""

    def __init__(self, *plan):
        self.plan, self.requests, self.held = list(plan), [], []
        self.done = threading.Event()
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/orders"
        from tests.portlog import note
        note("server", self.port)
        self.silent = []
        threading.Thread(target=self._accept, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.sock.close()
        for conn in self.held:
            try:
                conn.close()
            except OSError:
                pass

    def _accept(self):
        while not self.done.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.held.append(conn)
            what = self.plan.pop(0) if self.plan else "ok"
            threading.Thread(target=self._serve, args=(conn, what), daemon=True).start()

    def _serve(self, conn, what):
        try:
            conn.settimeout(30)
            if what == "deaf":
                self.done.wait()
                return
            data = b""
            while b"\r\n\r\n" not in data:
                if not (chunk := conn.recv(65536)):
                    self.silent.append(len(data))
                    return
                data += chunk
            head, _, body = data.partition(b"\r\n\r\n")
            method, path = head.split(b"\r\n")[0].decode().split(" ")[:2]
            self.requests.append((method, path))
            length = re.search(rb"(?i)\r\ncontent-length:\s*(\d+)", head)
            if what == "reset":
                while len(body) < 65536 and (chunk := conn.recv(65536)):
                    body += chunk
                conn.close()  # with what the client still sends unread: a reset
                return
            while length and len(body) < int(length[1]) and (chunk := conn.recv(1 << 20)):
                body += chunk
            if what == "hold":
                self.done.wait()
                return
            if what == "slow":
                self.done.wait(3)
            if what == "trickle":
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 20000\r\n"
                             b"Connection: close\r\n\r\n")
                for _ in range(20):
                    self.done.wait(0.2)
                    conn.sendall(b"x" * 1000)
                return
            status = what if isinstance(what, int) else 200
            payload = b"" if method == "HEAD" else b'{"ok": true}'
            conn.sendall(f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\nContent-Type: application/json\r\n"
                         f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode() + payload)
        except OSError:
            pass


def api(method: str, url: str, **config) -> dict:
    return {"type": "servers.api_request", "config": {"method": method, "url": url, **config}}


def no_answer_from(monkeypatch, port: int) -> list:
    """Every socket connected to `port` gets no answer: waiting for one ends at once, as its time limit ending would
    end it. Returns the list of the limits those sockets had (None: none)."""
    limits, real = [], socket.socket.recv_into

    def recv_into(self, *args, **kw):
        try:
            peer = self.getpeername()[1]
        except OSError:
            peer = None
        if peer == port:
            limits.append(self.gettimeout())
            raise TimeoutError("timed out")
        return real(self, *args, **kw)

    monkeypatch.setattr(socket.socket, "recv_into", recv_into)
    return limits


def lower_the_60_seconds(monkeypatch, seconds: float):
    from taskloom.blocks import servers

    monkeypatch.setattr(servers, "NO_ANSWER_SECONDS", seconds, raising=False)  # (not there before 7b)


@pytest.mark.invariant("RL-13")
def test_o4_a_post_whose_connection_was_refused_did_nothing_and_one_past_its_timeout_after_sending_may_have(here):
    # O4: POST, the connection refused: "nothing done"; it times out after sending: "may have happened".
    flow, kept = caught(here, alone(api("POST", f"http://127.0.0.1:{closed_port()}/orders")))
    run_here(here, flow)
    assert told(kept) == NOTHING
    with Web("hold") as web:
        flow, kept = caught(here, alone(api("POST", web.url), timeout="1s"))
        since = now()
        result, _ = run_here(here, flow)
        until = now()
        assert web.requests == [("POST", "/orders")]
    assert kept.exists(), f"no error: {web.port} got clients that sent nothing: {web.silent}; {log_of(_)}"
    assert_may_have(told(kept), f"the POST to {web.url} may already have been carried out", since, until)
    assert on_disk(here, result.run_id) == told(kept)


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("how", ["the connection drops", "its Timeout ends it"])
def test_o5_a_post_cut_off_while_its_body_was_still_being_sent_may_have_been_done(here, how):
    # O5: the connection drops, or the Timeout comes, while the body is still being sent: "may have happened" (7a:
    # counted as nothing sent).
    body = here.root / "orders.bin"
    body.write_bytes(b"x" * (32 << 20))  # far more than the server takes (64 KiB, or nothing) and the lines hold
    with Web("reset" if how == "the connection drops" else "deaf") as web:
        step = api("POST", web.url, body="file", body_file=body.as_posix())
        flow, kept = caught(here, alone(step, **({"timeout": "1s"} if how == "its Timeout ends it" else {})))
        since = now()
        run_here(here, flow)
        until = now()
    assert_may_have(told(kept), f"the POST to {web.url} may already have been carried out", since, until)


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_o6_a_read_records_no_outcome_and_is_tried_again_while_a_post_answered_500_may_have_been_done(here, method):
    # O6: GET, HEAD and OPTIONS record no outcome and are tried again as in 7a; a POST answered 500 (S7) tells.
    with Web(500) as web:
        flow, kept = caught(here, alone(api("POST", web.url)))
        since = now()
        run_here(here, flow)
        until = now()
    assert_may_have(told(kept), f"the POST to {web.url} may already have been carried out", since, until)
    with Web(503, 503, 503) as web:
        flow, kept = caught(here, alone(api(method, web.url), retry=RETRY3))
        result, events = run_here(here, flow)
        assert [m for m, _ in web.requests] == [method] * 3, log_of(events)
    assert "outcome" not in read_json(kept)
    assert on_disk(here, result.run_id) is None


@pytest.mark.invariant("RL-16")
def test_s8_a_server_that_takes_the_request_and_sends_nothing_fails_no_answer_within_the_limit(here, monkeypatch):
    # S8: no answer within the limit (lowered here from 60 s to 1 s): a GET is tried again; a POST may have happened.
    lower_the_60_seconds(monkeypatch, 1)
    with Web("hold", "ok") as web:
        once_more = {"policy": "fixed", "delay": 0, "max_attempts": 2}
        result, events = run_here(here, alone(api("GET", web.url), retry=once_more), watchdog=20)
        assert len(web.requests) == 2, log_of(events)
    assert result.status == "success", log_of(events)
    assert any(f"no answer from 127.0.0.1:{web.port} within 1 s" in line for line in log_of(events)), log_of(events)
    with Web("hold") as web:
        flow, kept = caught(here, alone(api("POST", web.url)))
        since = now()
        _, events = run_here(here, flow, watchdog=20)
        until = now()
    assert f"no answer from 127.0.0.1:{web.port} within 1 s" in error_of(events)
    assert_may_have(told(kept), f"the POST to {web.url} may already have been carried out", since, until)


@pytest.mark.invariant("RL-16")
def test_s8_with_no_timeout_set_an_api_request_waits_60_seconds_for_an_answer(here, monkeypatch):
    # S8: the limit is 60 s without an answer (the server's silence is played by the socket: no 60 s real wait).
    with silent_port() as port:
        limits = no_answer_from(monkeypatch, port)
        _, events = run_here(here, alone(api("GET", f"http://127.0.0.1:{port}/orders")))
    assert limits == [60]
    assert f"no answer from 127.0.0.1:{port} within 60 s" in error_of(events)


@pytest.mark.invariant("RL-16")
def test_s9_a_set_timeout_replaces_the_60_seconds_so_a_slow_server_can_be_given_more(here, monkeypatch):
    # S9: a set Timeout replaces the 60 s, for a shorter limit and for a longer one.
    with silent_port() as port:
        limits = no_answer_from(monkeypatch, port)
        _, events = run_here(here, alone(api("GET", f"http://127.0.0.1:{port}/orders"), timeout="7s"))
    assert limits == [7]
    assert f"no answer from 127.0.0.1:{port} within 7 s" in error_of(events)
    lower_the_60_seconds(monkeypatch, 1)
    with Web("slow") as web:  # answers after 3 s: past the (lowered) 1 s, within the Timeout's 6 s
        result, events = run_here(here, alone(api("GET", web.url), timeout="6s"))
    assert result.status == "success", log_of(events)


@pytest.mark.invariant("RL-16")
def test_s9_curls_max_time_fills_the_timeout_that_replaces_the_60_seconds(win, tmp_path, monkeypatch):
    # S9: curl's -m still fills the Timeout, which replaces the 60 s.
    from tests.test_curl_import import editing, fill_in, new_api

    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("no_proxy", "*")
    path = tmp_path / "from-curl.yaml"
    with silent_port() as port, editing(win):
        tab, block = new_api(win)
        fill_in(win, f"curl -m 7 http://127.0.0.1:{port}/orders")
        tab.doc.connect("start", "start", block, "after")
        tab.doc.save(path)
        limits = no_answer_from(monkeypatch, port)
        _, events = run_in(win.home, path)
    assert limits == [7]
    assert f"no answer from 127.0.0.1:{port} within 7 s" in error_of(events, block)


@pytest.mark.invariant("RL-16")
def test_s10_a_download_that_keeps_sending_is_never_cut_while_one_that_stops_sending_is(here, monkeypatch):
    # S10: the limit (lowered here to 2 s) is time without an answer, not the whole request.
    lower_the_60_seconds(monkeypatch, 2)
    with Web("hold") as web:
        _, events = run_here(here, alone(api("GET", web.url)), watchdog=20)
    assert f"no answer from 127.0.0.1:{web.port} within 2 s" in error_of(events)
    with Web("trickle") as web:  # 4 s in all, never 2 s without a byte
        result, events = run_here(here, alone(api("GET", web.url, response_as="text")))
    assert result.status == "success", log_of(events)
    assert result.outputs[("step", "response")] == "x" * 20000


# --- Run Query --------------------------------------------------------------------------------------------------------

SLOW_CALL = "call (select count(*) from system_range(1, 4000000000) where mod(x, 7) = 3)"  # minutes of work for H2


class CutOff:
    """A way into the H2 server on `port` that passes everything on until a client sends `marker` (in a query's SQL,
    which H2 sends as UTF-16): that is not passed on, and both ends of that connection are closed, as when the line
    drops just after the query went."""

    def __init__(self, port: int, marker: str):
        self.to, self.markers = port, (marker.encode("utf-16-be"), marker.encode("utf-8"))
        self.cut, self.done, self.held = threading.Event(), threading.Event(), []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.done.is_set():
            try:
                client, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            server = socket.create_connection(("127.0.0.1", self.to))
            self.held += [client, server]
            threading.Thread(target=self._pump, args=(server, client, False), daemon=True).start()
            threading.Thread(target=self._pump, args=(client, server, True), daemon=True).start()

    def _pump(self, source, sink, watch: bool):
        seen = b""
        try:
            while data := source.recv(65536):
                if watch:
                    seen += data
                    if any(m in seen for m in self.markers):
                        self.cut.set()
                        source.close()
                        sink.close()
                        return
                    seen = seen[-4096:]
                sink.sendall(data)
        except OSError:
            pass
        try:
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def close(self):
        self.done.set()
        self.sock.close()
        for s in self.held:
            try:
                s.close()
            except OSError:
                pass


@contextmanager
def cut_off(env, h2, sql: str, marker: str):
    """The H2 server behind a CutOff, the JDBC connection `warehouse`; the block runs `sql`."""
    where = h2_database(h2, f"cut{free_port()}")
    relay = CutOff(h2["port"], marker)
    connections(env, warehouse={"kind": "jdbc", "driver": "org.h2.Driver",
                                "url": f"jdbc:h2:tcp://127.0.0.1:{relay.port}/{where}",
                                "jars": [Path(h2["jar"]).as_posix()],
                                "properties": {"user": "sa", "password": "secret:warehouse.password"}})
    env.set_secret("warehouse.password", "")
    try:
        yield relay, {"type": "db.run_query", "config": {"connection": "warehouse", "sql": sql}}
    finally:
        relay.close()


@contextmanager
def query_after_it_went(env, h2, how: str):
    """A Run Query (an UPDATE when the line drops, else a CALL) that fails, runs past a Timeout of 1 s, or loses its
    line, once its query went: (the block, whether a run's query went as far as the test says)."""
    def sent(r) -> bool:  # the run history kept the query the block was sending
        return any(e.get("event") == "query" and e.get("block") == "step" for e in r.events)

    if how == "the line drops":
        with cut_off(env, h2, "update taskloom_cut set x = 1", "taskloom_cut") as (relay, block):
            yield block, lambda r: sent(r) and relay.cut.is_set()
    else:
        with database(env, h2, sql="call 1/0" if how == "the database fails it" else SLOW_CALL) as db:
            yield db.block, sent


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("why", ["the database cannot be reached", "a bind parameter has no value",
                                 "the database refuses the query as wrong"])
def test_o7_a_run_query_that_failed_before_its_query_could_do_anything_did_nothing(jdbc_env, h2_server, why):
    # O7: an error before the query is sent (could not connect, a missing bind parameter): "nothing done"; refused by
    # the database as wrong: "can never work" (RL-5), nothing done.
    sql = {"the database cannot be reached": "update orders set done = 1",
           "a bind parameter has no value": "update orders set done = 1 where day = :day",
           "the database refuses the query as wrong": "insert into no_such_table values (1)"}[why]
    with database(jdbc_env, h2_server, sql=sql, closed=why == "the database cannot be reached") as db:
        blocks, edges = alone(db.block, retry=RETRY3)
        if why == "a bind parameter has no value":  # (with its params input wired, a name is only missed as it runs)
            blocks = {**blocks, "make": {"type": "logic.python", "config": {"inputs": [], "code": "output = {}"}}}
            edges = [*edges, "go.start -> make.after", "make.output -> step.params"]
        flow, kept = caught(jdbc_env, (blocks, edges))
        r = run(jdbc_env, write_flow(jdbc_env, flow))
    assert told(kept) == NOTHING, shown(r)
    if why == "a bind parameter has no value":
        assert "no value for bind parameter(s): :day" in read_json(kept)["error"], shown(r)
    assert on_disk(jdbc_env) is None
    if why == "the database refuses the query as wrong":
        assert db.seen() == 1 and says_not_again(r, "the database refused the query as wrong"), shown(r)


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("how", ["the database fails it", "its Timeout ends it", "the line drops"])
def test_o7_a_run_query_that_is_not_a_select_and_failed_after_its_query_went_may_have_run(jdbc_env, h2_server, how):
    # O7: the query was sent; it fails, the Timeout ends it, or the connection drops: "may have happened". A SELECT
    # records no outcome.
    with query_after_it_went(jdbc_env, h2_server, how) as (block, went):
        flow, kept = caught(jdbc_env, alone(block, **({"timeout": "1s"} if how == "its Timeout ends it" else {})))
        since = now()
        r = run(jdbc_env, write_flow(jdbc_env, flow))
        until = now()
        assert went(r), shown(r)
    what = f"the {'UPDATE' if how == 'the line drops' else 'CALL'} on warehouse may already have run"
    assert_may_have(told(kept), what, since, until)
    assert on_disk(jdbc_env) == told(kept)
    if how == "the database fails it":
        with database(jdbc_env, h2_server, sql="select 1/0 as x") as db:
            flow, kept = caught(jdbc_env, alone(db.block))
            r = run(jdbc_env, write_flow(jdbc_env, flow))
        assert finished(r)["status"] == "failed" and "outcome" not in read_json(kept), shown(r)
        assert on_disk(jdbc_env) is None


@pytest.mark.invariant("RL-13")
def test_o7_a_run_query_stopped_after_its_query_went_may_have_run(jdbc_env, h2_server):
    # O7: Stop after the query was sent: "may have happened", kept on disk.
    with database(jdbc_env, h2_server, sql=SLOW_CALL) as db:
        path = write_flow(jdbc_env, alone(db.block))
        since = now()
        cli = Cli(jdbc_env, path)
        try:
            sent = cli.when(lambda e: e["event"] == "query" and e.get("block") == "step", 60)
            assert sent is not None, cli.said("step")
            cli.stop()
            cli.finish(30)
        finally:
            cli.kill()
        until = now()
    assert_may_have(on_disk(jdbc_env), "the CALL on warehouse may already have run", since, until)


# --- SSH Command, Start Remote Process, Stop Remote Process, Remote Extract -----------------------------------------

class Remote:
    """An SSH server on this computer (user USER, password PASSWORD), behind a Gate (`door`, made with `gate`'s plan
    and closed), that answers each command with answer(this server, command) -> (exit code, what it prints), in a
    thread of its own, so an answer may wait for the test (`released` is set when the server closes). With `refusing`
    set it refuses to open a channel for a command, as a server that allows one command per connection does.
    `commands`: the commands it was given, in order."""

    def __init__(self, answer, **gate):
        self.answer, self.refusing, self.commands = answer, False, []
        self.released = threading.Event()
        self.port = free_port()
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        remote = self

        class Server(asyncssh.SSHServer):
            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                return (username, password) == (USER, PASSWORD)

            def session_requested(self):
                return False if remote.refusing else remote.session

        async def listen():
            return await asyncssh.listen("127.0.0.1", self.port, server_factory=Server,
                                         server_host_keys=[asyncssh.generate_private_key("ssh-ed25519")])

        self.acceptor = asyncio.run_coroutine_threadsafe(listen(), self.loop).result(10)
        self.door = Gate(self.port, **gate)

    async def session(self, stdin, stdout, stderr):
        command = stdout.channel.get_command() or ""
        self.commands.append(command)
        try:
            code, out = await asyncio.get_running_loop().run_in_executor(None, self.answer, self, command)
        except Exception as e:  # (a stand-in that fails says so, rather than leaving the client waiting)
            code, out = 255, f"the stand-in failed: {e!r}\n"
        try:
            stdout.write(out)
            stdout.channel.exit(code)
        except Exception:  # the client went away before the answer
            pass

    def close(self):
        self.released.set()
        self.door.close()

        async def close():
            self.acceptor.close()

        asyncio.run_coroutine_threadsafe(close(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


@contextmanager
def remote(env, answer, password=PASSWORD, **gate):
    """A Remote as the SSH connection `appserver` (its password stored as a secret)."""
    server = Remote(answer, **gate)
    connections(env, appserver={"kind": "ssh", "host": "127.0.0.1", "port": server.door.port, "username": USER,
                                "password": "secret:appserver.password"})
    env.set_secret("appserver.password", password)
    try:
        yield server
    finally:
        server.close()


def standing(command: str) -> tuple[int, str]:
    """A server where process 4242 runs (started by Start Remote Process): what its commands answer."""
    if command.startswith("cat ") or command.startswith("_tl_tree"):  # its pid file; it and what it started
        return 0, "4242\n"
    if "nohup" in command:  # Start Remote Process's script: started, and still running
        return 0, "4242\nTASKLOOM_RUNNING\n"
    return 0, ""  # kill -0 (it runs), kill -TERM, which still run (none), a command


def on_appserver(block: dict) -> dict:
    return {**block, "config": {**block["config"], "connection": "appserver"}}


LOAD = "./load.sh --day 2026-12-07"
SSH_WORK = {  # the block, the command that does its work, what may have happened once it went
    "SSH Command": ({"type": "servers.ssh_command", "config": {"command": LOAD}}, lambda c: c == LOAD,
                    f'the command "{LOAD}" on appserver may already have run'),
    "Start Remote Process": ({"type": "servers.start_process", "config": {"command": "./report.sh --day 7"}},
                             lambda c: "nohup" in c,
                             'the process "./report.sh --day 7" on appserver may already have been started'),
    "Stop Remote Process": ({"type": "servers.stop_process", "config": {}}, lambda c: c.startswith("kill -TERM"),
                            "the stop of process 4242 on appserver may already have been sent"),
}


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("name", list(SSH_WORK))
@pytest.mark.parametrize("how", ["the server cannot be reached", "the login is refused"])
def test_o8_an_ssh_block_that_could_not_connect_or_log_in_did_nothing(env, name, how):
    # O8: could not connect or log in: "nothing done".
    reached = how != "the server cannot be reached"
    with remote(env, lambda server, c: standing(c), closed=not reached,
                password="not-the-password" if how == "the login is refused" else PASSWORD) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK[name][0])))
        r = run(env, write_flow(env, flow))
        assert server.commands == [], shown(r)
    assert told(kept) == NOTHING, shown(r)
    assert on_disk(env) is None


@pytest.mark.invariant("RL-13")
def test_o8_stop_remote_process_whose_line_dropped_before_the_stop_signal_went_did_nothing(env):
    # O8 (and the contract: the reads before kill -TERM are nothing done): the line drops while it looks for the
    # process's members.
    def answer(server, command):
        if command.startswith("_tl_tree"):
            server.door.close()
        return standing(command)

    with remote(env, answer) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["Stop Remote Process"][0])))
        r = run(env, write_flow(env, flow))
        assert not any(c.startswith("kill -TERM") for c in server.commands), shown(r)
    assert told(kept) == NOTHING, shown(r)


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("name", list(SSH_WORK))
def test_o8_an_ssh_block_whose_line_dropped_after_its_command_went_may_have_done_it(env, name):
    # O8: dropped after the command went: "may have happened", in the block's words, kept on disk.
    block, works, what = SSH_WORK[name]

    def answer(server, command):
        if works(command):
            server.door.close()  # the command went; its answer never comes
        return standing(command)

    with remote(env, answer) as server:
        flow, kept = caught(env, alone(on_appserver(block)))
        since = now()
        r = run(env, write_flow(env, flow))
        until = now()
        assert any(works(c) for c in server.commands), shown(r)
    assert_may_have(told(kept), what, since, until)
    assert on_disk(env) == told(kept)


@pytest.mark.invariant("RL-13")
def test_o8_what_may_have_run_shows_the_first_60_characters_of_a_long_command(env):
    # O8: the command in the words of what may have happened: its first 60 characters.
    command = "./load.sh " + " ".join(f"--region-{n}" for n in range(12))
    assert len(command) > 80

    def answer(server, c):
        server.door.close()
        return 0, ""

    with remote(env, answer):
        flow, kept = caught(env, alone(on_appserver({"type": "servers.ssh_command", "config": {"command": command}})))
        r = run(env, write_flow(env, flow))
    found = told(kept)
    assert isinstance(found, dict) and found.get("outcome") == MAY, (found, shown(r))
    what = found["what"]
    assert what.startswith(f'the command "{command[:60]}') and command[:61] not in what, what
    assert what.endswith('" on appserver may already have run'), what


@pytest.mark.invariant("RL-13")
def test_o9_stop_remote_process_whose_reconnect_failed_after_the_stop_signal_went_may_have_sent_it(env):
    # O9: the stop signal went; the server then refuses a channel for the next command, and connecting again is
    # refused: "may have happened" (7a: counted as nothing sent).
    def answer(server, command):
        if command.startswith("kill -TERM"):
            server.refusing = True  # the next command needs a new connection...
            server.door.sock.close()  # ...which is refused (the connection it has stays)
        return standing(command)

    with remote(env, answer) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["Stop Remote Process"][0])))
        since = now()
        r = run(env, write_flow(env, flow))
        until = now()
        assert any(c.startswith("kill -TERM") for c in server.commands), shown(r)
    assert_may_have(told(kept), "the stop of process 4242 on appserver may already have been sent", since, until)


@pytest.mark.invariant("RL-13")
def test_o10_remote_extract_records_no_outcome_and_is_tried_again_while_a_failed_ssh_command_may_have_run(env):
    # O10: Remote Extract is not one of RL-13's SSH commands: unpacking again gives the same files, so it is tried
    # again as in 7a and tells no outcome. An SSH Command that failed on the server may have run.
    with remote(env, lambda server, c: (3, "")) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["SSH Command"][0]), retry=RETRY3))
        since = now()
        r = run(env, write_flow(env, flow))
        until = now()
        assert server.commands == [LOAD], shown(r)
    assert_may_have(told(kept), SSH_WORK["SSH Command"][2], since, until)
    extract = {"type": "servers.remote_extract", "config": {"archive": "~/incoming/app.tar.gz", "destination": "~/app"}}
    with remote(env, lambda server, c: (2, "")) as server:
        flow, kept = caught(env, alone(on_appserver(extract), retry=RETRY3))
        r = run(env, write_flow(env, flow))
        assert len(server.commands) == 3, shown(r)
    assert "outcome" not in read_json(kept), shown(r)
    assert on_disk(env) is None


@pytest.mark.invariant("RL-13")
def test_p15_an_ssh_command_past_its_timeout_did_nothing_before_its_command_went_and_may_have_run_after(env):
    # P15: Timeout on an RL-13 block: before anything was sent, "nothing done"; after, "may have happened".
    with remote(env, lambda server, c: standing(c), plan=["silent"]) as server:  # takes the connection, says nothing
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["SSH Command"][0]), timeout="1s"))
        r = run(env, write_flow(env, flow), timeout=60)
        assert server.commands == [], shown(r)
    assert told(kept) == NOTHING, shown(r)

    def answer(server, command):
        server.released.wait(60)  # still running at the Timeout
        return 0, ""

    with remote(env, answer) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["SSH Command"][0]), timeout="1s"))
        since = now()
        r = run(env, write_flow(env, flow), timeout=60)
        until = now()
        assert server.commands == [LOAD], shown(r)
    assert_may_have(told(kept), SSH_WORK["SSH Command"][2], since, until)


# --- Move, Copy and Delete Files -------------------------------------------------------------------------------------

@contextmanager
def unreadable(path: Path, start: int = 0):
    """`path` cannot be read (from byte `start` on) until the unlock this yields is called (on Windows: a program
    locks it; elsewhere: it may not be read)."""
    if sys.platform == "win32":
        import msvcrt

        handle = open(path, "r+b")
        size = path.stat().st_size - start
        handle.seek(start)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, size)

        def unlock():
            if not handle.closed:
                handle.seek(start)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, size)
                handle.close()
    else:
        os.chmod(path, 0)

        def unlock():
            if path.exists():  # (a try that worked may have moved it away)
                os.chmod(path, 0o644)
    try:
        yield unlock
    finally:
        unlock()


@contextmanager
def held(path: Path):
    """As test_error_kinds.locked: `path` cannot be deleted until the unlock this yields is called; its folder may be
    gone by then (a try that worked removed it)."""
    if sys.platform == "win32":
        with locked(path) as unlock:
            yield unlock
        return
    os.chmod(path.parent, 0o500)

    def unlock():
        if path.parent.exists():
            os.chmod(path.parent, 0o700)
    try:
        yield unlock
    finally:
        unlock()


class Between(FakeClock):
    """The fake clock, doing then() first when a block's own Retry waits its minute between two tries."""

    def __init__(self, then):
        super().__init__()
        self.then, self.acted = then, False

    def wait(self, event, seconds):
        if seconds == 60 and not self.acted:
            self.acted = True
            self.then()
        return super().wait(event, seconds)


def five(root: Path) -> tuple[Path, Path]:
    """src with 1.csv to 5.csv in it, and an empty dst."""
    src, dst = root / "src", root / "dst"
    src.mkdir()
    dst.mkdir()
    for name in FIVE:
        (src / name).write_text(f"file {name}\n", encoding="utf-8")
    return src, dst


def a_folder(path: Path):
    """`path` becomes a folder (its name kept) holding x.txt."""
    path.unlink()
    path.mkdir()
    (path / "x.txt").write_text("in a folder\n", encoding="utf-8")


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def files_block(kind: str, src: Path, dst: Path | None = None, **config) -> dict:
    if kind == "delete":
        return {"type": "files.delete", "config": {"path": f"{src.as_posix()}/*.csv", **config}}
    return {"type": f"files.{kind}", "config": {"source": f"{src.as_posix()}/*.csv",
                                                "destination": f"{dst.as_posix()}/", **config}}


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("kind, did", [("move", "moved"), ("copy", "copied")])
def test_o11_o12_move_or_copy_files_whose_third_file_fails_is_part_done_with_the_first_two(env, kind, did):
    # O11, O12: 5 files, the third fails: "part done: 1.csv and 2.csv moved" (copied). Move moves each file in turn:
    # the sources of 1 and 2 are gone, 3 to 5 are where they were.
    src, dst = five(env.root)
    with unreadable(src / "3.csv"):
        flow, kept = caught(env, alone(files_block(kind, src, dst)))
        result, events = run_here(env, flow)
    said = f"1.csv and 2.csv {did}"
    assert part_done(told(kept), said) == [("1.csv", "1.csv", did), ("2.csv", "2.csv", did)]
    assert warned(events, f"part done: {said}"), log_of(events)
    assert on_disk(env, result.run_id) == told(kept)
    assert names(dst) == ["1.csv", "2.csv"]
    assert names(src) == (FIVE[2:] if kind == "move" else FIVE)


@NOT_AS_ROOT
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("kind, did", [("move", "moved"), ("copy", "copied")])
def test_o11_o12_the_next_try_of_a_part_done_move_or_copy_does_only_the_rest(env, kind, did):
    # O11, O12: the retry moves (copies) 3, 4 and 5 only; its outputs and its Log count all five.
    src, dst = five(env.root)
    with unreadable(src / "3.csv") as unlock:
        def between():
            unlock()
            (dst / "1.csv").write_text("edited after the first try\n", encoding="utf-8")

        result, events = run_here(env, alone(files_block(kind, src, dst), retry=RETRY_1M), clock=Between(between))
    assert result.status == "success", log_of(events)
    assert (dst / "1.csv").read_text(encoding="utf-8") == "edited after the first try\n"
    assert names(dst) == FIVE
    assert names(src) == ([] if kind == "move" else FIVE)
    assert [Path(p).name for p in result.outputs[("step", "files")]] == FIVE
    assert any(line.startswith(f"{did} 5 file(s)") for line in log_of(events)), log_of(events)
    assert on_disk(env, result.run_id) is None


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
def test_o13_a_file_that_failed_part_way_leaves_nothing_at_its_target(env):
    # O13: a file is put in place only once it is complete: the third file fails part way (after its first MiB),
    # and neither it nor a hidden part of it is left at the target.
    src, dst = five(env.root)
    (src / "3.csv").write_bytes(b"x" * (8 << 20))
    flow, kept = caught(env, alone(files_block("copy", src, dst)))
    path = write_flow(env, flow)
    if sys.platform == "win32":
        with unreadable(src / "3.csv", start=3 << 19):  # from 1.5 MiB on
            result = env.taskloom("run", path, "--json-events")
    else:
        def files_stop_at_2_mib():  # in the run's process: writing a file past 2 MiB fails
            import resource
            import signal

            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (2 << 20, 2 << 20))

        result = env.taskloom("run", path, "--json-events", preexec_fn=files_stop_at_2_mib)
    assert names(dst) == ["1.csv", "2.csv"], result.stdout[-3000:] + result.stderr[-3000:]
    assert part_done(told(kept), "1.csv and 2.csv copied") == [("1.csv", "1.csv", "copied"),
                                                                ("2.csv", "2.csv", "copied")]


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.invariant("RL-14")
def test_o14_a_move_whose_copy_worked_but_whose_source_stayed_only_removes_that_source_next_time(env):
    # O14: file 3's copy worked but removing its source failed: part done says so; the retry only removes that
    # source, it does not copy it again.
    src, dst = five(env.root)
    a_folder(src / "3.csv")
    with held(src / "3.csv" / "x.txt") as unlock:
        def between():
            unlock()
            (dst / "3.csv" / "x.txt").write_text("edited after the first try\n", encoding="utf-8")

        result, events = run_here(env, alone(files_block("move", src, dst), retry=RETRY_1M), clock=Between(between))
    said = [e["message"] for e in events if e.get("event") == "log" and e.get("block") == "step"
            and e.get("level") == "WARNING" and e["message"].startswith("part done: ")]
    assert len(said) == 1 and "1.csv and 2.csv moved" in said[0] and "copied, its source not removed" in said[0], \
        log_of(events)
    assert result.status == "success", log_of(events)
    assert (dst / "3.csv" / "x.txt").read_text(encoding="utf-8") == "edited after the first try\n"
    assert names(src) == [] and names(dst) == FIVE


@pytest.mark.invariant("RL-13")
def test_o15_overwrite_off_with_a_file_already_at_the_target_copies_nothing_and_did_nothing(env):
    # O15: a file already at the target before the first try: Overwrite off fails before anything is copied,
    # "nothing done"; Overwrite on replaces it (as in 7a).
    src, dst = five(env.root)
    (dst / "4.csv").write_text("there before\n", encoding="utf-8")
    flow, kept = caught(env, alone(files_block("copy", src, dst, overwrite=False)))
    result, events = run_here(env, flow)
    assert told(kept) == NOTHING, log_of(events)
    assert names(dst) == ["4.csv"] and (dst / "4.csv").read_text(encoding="utf-8") == "there before\n"
    assert on_disk(env, result.run_id) is None
    result, events = run_here(env, alone(files_block("copy", src, dst)))
    assert result.status == "success", log_of(events)
    assert names(dst) == FIVE and (dst / "4.csv").read_text(encoding="utf-8") == "file 4.csv\n"


@NOT_AS_ROOT
@pytest.mark.invariant("RL-14")
def test_o16_overwrite_off_the_next_try_never_fails_on_the_files_its_own_earlier_try_put_there(env):
    # O16: Overwrite off, a part-done try: the retry never fails on the files its own earlier try put there.
    src, dst = five(env.root)
    with unreadable(src / "3.csv") as unlock:
        result, events = run_here(env, alone(files_block("copy", src, dst, overwrite=False), retry=RETRY_1M),
                                  clock=Between(unlock))
    assert result.status == "success", "\n".join(log_of(events))
    assert names(dst) == FIVE


def third_held(root: Path):
    """src with 1.csv to 5.csv in it, 3.csv a folder whose x.txt cannot be deleted: (src, the lock)."""
    src, _ = five(root)
    a_folder(src / "3.csv")
    return src, held(src / "3.csv" / "x.txt")


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
def test_o17_delete_files_whose_third_match_fails_is_part_done_with_the_first_two_deleted(env):
    # O17: Delete Files, the third of 5 fails: "part done: 1.csv and 2.csv deleted".
    src, lock = third_held(env.root)
    with lock:
        flow, kept = caught(env, alone(files_block("delete", src)))
        result, events = run_here(env, flow)
    assert part_done(told(kept), "1.csv and 2.csv deleted") == [("1.csv", None, "deleted"), ("2.csv", None, "deleted")]
    assert warned(events, "part done: 1.csv and 2.csv deleted"), log_of(events)
    assert on_disk(env, result.run_id) == told(kept)
    assert names(src) == FIVE[2:]


@NOT_AS_ROOT
@pytest.mark.invariant("RL-14")
def test_o17_the_next_try_of_a_part_done_delete_deletes_only_the_rest(env):
    # O17: the retry deletes 3 to 5 only: a new 1.csv made between the tries stays.
    src, lock = third_held(env.root)
    with lock as unlock:
        def between():
            unlock()
            (src / "1.csv").write_text("a new 1.csv, made after the first try\n", encoding="utf-8")

        result, events = run_here(env, alone(files_block("delete", src), retry=RETRY_1M), clock=Between(between))
    assert result.status == "success", log_of(events)
    assert names(src) == ["1.csv"]


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("kind", ["move", "copy", "delete"])
def test_o18_a_files_block_whose_first_file_fails_did_nothing_and_never_may_have(env, kind):
    # O18: Files blocks never report "may have happened": each file is done or not done.
    src, dst = five(env.root)
    if kind == "delete":
        a_folder(src / "1.csv")
        hold = held(src / "1.csv" / "x.txt")
    else:
        hold = unreadable(src / "1.csv")
    with hold:
        flow, kept = caught(env, alone(files_block(kind, src, dst)))
        result, events = run_here(env, flow)
    assert told(kept) == NOTHING, log_of(events)
    assert not any("may have happened" in line or "may already have" in line for line in log_of(events))
    assert on_disk(env, result.run_id) is None
    assert names(src) == FIVE
