"""Stage 7a, gate 6: what mutation testing found unchecked about the errors that are not tried again and what a block
that failed is told (docs/promises/reliable-io.yaml RL-5 and RL-6), a block's own Timeout and Stop (RL-8), and the
errors of API Request, Run Query (RL-11, RL-12), Send Email and SSH: the Log's "not tried again: <reason>" lines
word for word, the error a block that failed gives, and how many times a server is tried.

Through the real `taskloom run --json-events` (as tests/test_error_kinds.py runs it, reusing its servers, its Gate and
its flows), against servers on this computer that each test starts."""

import datetime as dt
import json
import re
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml

from sshserver import USER, free_port
from tests.test_api_request import certificates, closed_port, json_answer, serving
from tests.test_error_kinds import (PROXY_VARIABLES, RETRY3, SENT, SETTINGS, alone, answers, connections,
                                    failed_tries, lines, mail, run, says_not_again, shown, ssh, web, write_flow)
from tests.test_error_kinds import database as kinds_database
from tests.test_paths_engine import Running
from tests.test_paths_servers import _KeyServer
from tests import test_run_query_cancel
from tests.test_run_query_cancel import Deaf, InProcess, deaf_flow

java, database = test_run_query_cancel.java, test_run_query_cancel.database  # (its fixtures, for the tests here)

MISSING = "a setting is missing"


def logged(r, block="step") -> list[dict]:
    """The block's Log events, as --json-events gives them, without their time and run."""
    return [{k: v for k, v in e.items() if k not in ("ts", "run_id")} for e in r.events
            if e.get("event") == "log" and e.get("block") == block]


def finished(r, block="step") -> dict:
    """The block's block_finished event (the last, if it has more than one)."""
    ends = [e for e in r.events if e.get("event") == "block_finished" and e.get("block") == block]
    assert ends, f"{block} never finished\n{shown(r)}"
    return ends[-1]


def error_line(message: str) -> dict:
    return {"event": "log", "block": "step", "level": "ERROR", "message": message}


def counted(path: Path, code: str) -> str:
    """Python code that writes a line to `path` each time it runs, then runs `code`."""
    return f"with open({path.as_posix()!r}, 'a') as f:\n    f.write('ran\\n')\n{code}"


def python(code: str) -> dict:
    return {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}


# --- a setting that cannot be filled in (RL-5) -----------------------------------------------------------------------

@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("attempts", [1, 2])
def test_errors_a_setting_that_cannot_be_filled_says_once_it_is_not_tried_again_only_with_retry_on(env, attempts):
    """RL-5: Source is {{p:05d}} with a text: the block fails before it runs. With its Retry on (2 attempts) the Log
    says, once, that it is not tried again and why; with its Retry off there is nothing to say."""
    copy = {"type": "files.copy", "config": {"source": "{{p:05d}}", "destination": f"{env.root.as_posix()}/out/"}}
    retry = {"retry": {"policy": "fixed", "delay": 0, "max_attempts": attempts}} if attempts > 1 else {}
    r = run(env, write_flow(env, alone(copy, **retry), params={"p": {"type": "text", "value": "abc"}}))
    said = logged(r).count(error_line(f"not tried again: {SETTINGS}"))
    assert (failed_tries(r), said) == (1, 1 if attempts > 1 else 0), shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_copy_files_with_an_empty_source_says_so_in_its_error(env):
    """RL-5: Source filled from a parameter left empty: the error says what is wrong, word for word."""
    copy = {"type": "files.copy", "config": {"source": "{{source}}", "destination": f"{env.root.as_posix()}/out/"}}
    r = run(env, write_flow(env, alone(copy, retry=RETRY3), params={"source": {"type": "text", "value": ""}}))
    assert finished(r)["error"] == "ValueError: Source is empty: there is nothing to copy or move", shown(r)
    assert finished(r)["attempts"] == 1, shown(r)


# --- a connection or secret that is not there, however the error reached the block (RL-5, RL-6) ---------------------

NO_CONNECTION = "ctx.connection('nope')\n"
AS_ITS_CAUSE = ("try:\n    ctx.connection('nope')\nexcept KeyError as e:\n    saved = e\n"
                "raise RuntimeError('the orders could not be read') from saved\n")
WHILE_HANDLING = ("try:\n    ctx.connection('nope')\nexcept KeyError:\n"
                  "    raise RuntimeError('the orders could not be read') from OSError('the disk is full')\n")
NO_SECRET = "ctx.connection('mailbox')\n"


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-6")
@pytest.mark.parametrize("code", [NO_CONNECTION, AS_ITS_CAUSE, WHILE_HANDLING, NO_SECRET],
                         ids=["raised", "as the cause of the error raised", "while another error was handled",
                              "a secret that is not set"])
def test_errors_a_missing_connection_or_secret_in_python_code_is_tried_once_and_the_log_says_why(env, code):
    """RL-5: Python Code asks for a connection that is not in connections.yaml, or one whose secret is not set, with
    its Retry on (3 attempts): it runs once, and the Log says why it is not tried again (RL-6: which try, why it
    failed)."""
    connections(env, mailbox={"kind": "smtp", "host": "127.0.0.1", "port": 2525, "sender": "a@example.com",
                              "password": "secret:mailbox.password"})
    runs = env.root / "runs.txt"
    r = run(env, write_flow(env, alone(python(counted(runs, code)), retry=RETRY3)))
    assert lines(runs) == 1, f"it ran {lines(runs)} times, expected 1\n{shown(r)}"
    error = finished(r)["error"]
    assert logged(r).count(error_line(f"attempt 1/3 failed: {error}; not tried again: {MISSING}")) == 1, shown(r)
    if code == NO_CONNECTION:
        assert error == "KeyError: \"no connection named 'nope' in connections.yaml\" (line 3)", shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_python_code_whose_error_is_its_own_cause_still_ends(env):
    """RL-5: an error whose cause is itself (a loop): the run still ends, the block failed, its Retry off."""
    code = "e = ValueError('the totals do not add up')\ne.__cause__ = e\nraise e\n"
    r = run(env, write_flow(env, alone(python(code))), timeout=40)
    assert (r.code, finished(r)["status"]) == (1, "failed"), shown(r)
    assert finished(r)["error"] == "ValueError: the totals do not add up (line 3)", shown(r)


# --- a block's own Timeout and Stop (RL-8) ---------------------------------------------------------------------------

@pytest.mark.invariant("RL-8")
def test_errors_a_timeout_is_seen_at_once_and_the_block_that_stopped_is_not_waited_for(env):
    """A Wait of 30 s with a Timeout of 300 ms, its Retry 8 attempts with no wait: each attempt ends soon after its
    300 ms (the block stops at once when told to), so all 8 take about 3 s; seen only every second, or the stopped
    block waited for the 2 s it may take, they would take 8 s or more."""
    wait = {"type": "logic.wait", "config": {"seconds": 30}}
    r = run(env, write_flow(env, alone(wait, timeout="300ms",
                                       retry={"policy": "fixed", "delay": 0, "max_attempts": 8})))
    starts = [e["ts"] for e in r.events if e.get("event") == "block_started" and e.get("block") == "step"]
    end = finished(r)
    took = (dt.datetime.fromisoformat(end["ts"]) - dt.datetime.fromisoformat(starts[0])).total_seconds()
    assert (end["status"], end["attempts"], len(starts)) == ("failed", 8, 8), shown(r)
    assert took < 6, f"8 attempts of 300 ms took {took:.1f} s\n{shown(r)}"


@pytest.mark.invariant("RL-8")
def test_errors_stop_ends_the_run_while_a_block_keeps_going_without_looking(env):
    """RL-8: Python Code sleeps 40 s without checking for Stop; Stop ends the run (exit 130) within its grace time,
    not when the code would end."""
    asleep = env.root / "asleep.txt"
    flow = write_flow(env, alone(python(f"import time\nopen({asleep.as_posix()!r}, 'w').close()\ntime.sleep(40)\n")))
    with Running(env, flow, "--json-events", "--interactive") as running:
        deadline = time.monotonic() + 60
        while not asleep.exists():  # (its code runs: Stop comes while it sleeps)
            assert time.monotonic() < deadline and running.proc.poll() is None, "".join(running.out)
            time.sleep(0.05)
        stopped = time.monotonic()
        running.send({"cancel": True})
        assert running.finish(timeout=15) == 130, "".join(running.out)
        assert time.monotonic() - stopped < 15


# --- API Request: what its Log and its error say, and which of its errors are tried again (RL-5, RL-6) ---------------

API = "servers.api_request"


def with_handler(blocks_edges, handler_code: str):
    """The flow with a Python Code block `save` that gets step's error output and runs `handler_code` on it."""
    blocks, edges = blocks_edges
    blocks = {**blocks, "save": {"type": "logic.python",
                                 "config": {"inputs": ["error"], "outputs": [], "code": handler_code}}}
    return blocks, [*edges, "step.error -> save.error"]


def kept_error(path: Path) -> str:
    """Python code that writes the error output it got, as JSON, to `path`."""
    return ("import json\n"
            f"open({path.as_posix()!r}, 'w', encoding='utf-8').write(json.dumps("
            "{k: (dict(v) if k == 'headers' else v) for k, v in error.items()}))\n")


def read_json(path: Path) -> dict:
    assert path.exists(), f"{path.name} was never written"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-6")
def test_errors_an_api_answer_404_says_which_try_failed_and_why_and_its_error_carries_the_body(env):
    """RL-6: the Log line of the try that failed for good, word for word (the request, its status, why it is not
    tried again); the error output carries the body, a byte that is not UTF-8 shown as a replacement character."""
    kept = env.root / "error.json"
    body = lambda got: (404, {"Content-Type": "text/plain"}, b"no order \xff here")  # noqa: E731
    with web(env, answer=body) as api:
        r = run(env, write_flow(env, with_handler(alone(api.block, retry=RETRY3), kept_error(kept))))
        url = f"http://127.0.0.1:{api.gate.port}/orders"
        assert api.seen() == 1, shown(r)
    said = (f"attempt 1/3 failed: GET {url} answered 404 Not Found, which does not count as success (200-299); "
            "not tried again: the server answered 404, which another try cannot change")
    assert logged(r).count(error_line(said)) == 1, shown(r)
    error = read_json(kept)
    assert (error["status"], error["body"]) == (404, "no order � here"), error


@pytest.mark.invariant("RL-5")
def test_errors_an_api_answer_499_is_not_tried_again(env):
    """RL-5: every answer from 400 to 499 but 408 and 429 can never work, 499 too."""
    with web(env, answer=answers(499, 499, 499)) as api:
        r = run(env, write_flow(env, alone(api.block, retry=RETRY3)))
        assert api.seen() == 1, f"the server saw {api.seen()} requests\n{shown(r)}"
    assert says_not_again(r, "the server answered 499, which another try cannot change"), shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_a_post_redirected_to_a_server_that_is_down_is_not_sent_again(env):
    """RL-5 (N1): the POST was answered 303, so it was sent; the place it leads to cannot be reached. Its Retry (3
    attempts) does not send it again: it may already have happened."""
    to = closed_port()
    leads = lambda got: (303, {"Location": f"http://127.0.0.1:{to}/done"}, b"")  # noqa: E731
    with web(env, method="POST", answer=leads) as api:
        r = run(env, write_flow(env, alone(api.block, retry=RETRY3)))
        assert api.seen() == 1, f"the server saw {api.seen()} requests: gate port {api.gate.port}, POST leads to {to}, " \
                                f"{api.requests}"
    assert says_not_again(r, SENT), shown(r)
    assert finished(r)["error"].startswith(f"could not reach 127.0.0.1:{api.gate.port}: "), shown(r)


@pytest.mark.invariant("RL-6")
def test_errors_a_post_answered_307_fails_with_the_answers_status_headers_and_body(env):
    """A redirect a POST does not follow (307) is the answer: the error says its status and reason, and the error
    output carries its headers and body."""
    kept = env.root / "error.json"
    moved = lambda got: (307, {"Location": "/elsewhere", "Content-Type": "text/plain"}, b"moved for now")  # noqa: E731
    with web(env, method="POST", answer=moved) as api:
        r = run(env, write_flow(env, with_handler(alone(api.block), kept_error(kept))))
        url = f"http://127.0.0.1:{api.gate.port}/orders"
    assert finished(r)["error"] == (f"POST {url} answered 307 Temporary Redirect, which does not count as success "
                                    "(200-299)"), shown(r)
    error = read_json(kept)
    assert (error["status"], error["body"], error["headers"].get("Location")) == (307, "moved for now",
                                                                                 "/elsewhere"), error


@pytest.mark.invariant("RL-6")
def test_errors_an_api_request_sends_the_content_type_its_headers_give(env):
    """A JSON body with Headers giving Content-Type: the server gets that one, not application/json."""
    with serving() as api:
        block = {"type": API, "config": {"method": "POST", "url": f"{api.base}/orders", "body": "JSON",
                                         "content": '{"region": "north"}',
                                         "headers": [{"key": "Content-Type", "value": "application/vnd.api+json"}]}}
        r = run(env, write_flow(env, alone(block)))
        got = api.got("/orders")
    assert r.code == 0 and len(got) == 1, shown(r)
    assert got[0]["headers"]["content-type"] == "application/vnd.api+json", got[0]["headers"]


@pytest.mark.invariant("RL-6")
def test_errors_requests_inside_a_session_send_the_cookie_its_login_was_given(env):
    """A Session: the login's answer sets a cookie, which the next request inside the Session sends."""
    with serving() as api:
        api.on("/login", 200, b"{}", {"Set-Cookie": "sessionid=s3ss10n; Path=/", "Content-Type": "application/json"})
        blocks = {"go": {"type": "trigger.manual"}, "sess": {"type": "servers.api_session", "config": {}},
                  "login": {"type": API, "config": {"url": f"{api.base}/login"}, "inside": "sess"},
                  "orders": {"type": API, "config": {"url": f"{api.base}/orders"}, "inside": "sess"}}
        r = run(env, write_flow(env, (blocks, ["go.start -> login.after", "login.status -> orders.after"])))
        got = api.got("/orders")
    assert r.code == 0 and len(got) == 1, shown(r)
    assert got[0]["headers"].get("cookie") == "sessionid=s3ss10n", got[0]["headers"]


@pytest.mark.invariant("RL-6")
def test_errors_the_log_says_how_long_an_answer_took_and_where_it_came_from(env):
    """The Log's line for each answer (the guide's "200 OK: 5120 bytes in 84 ms"): in ms under a second, in s from
    one second on, and ", from <url> (redirected)" only for an answer that came from where a redirect led."""
    def after(seconds):
        def answer(got):
            time.sleep(seconds)
            return json_answer({"ok": True})
        return answer

    with serving() as api:
        api.answers.update({"/fast": after(0.05), "/slow": after(1.2)})
        api.on("/old", 302, b"", {"Location": "/new"})
        blocks = {"go": {"type": "trigger.manual"},
                  **{name: {"type": API, "config": {"url": f"{api.base}/{name}"}} for name in ("fast", "slow", "old")}}
        r = run(env, write_flow(env, (blocks, ["go.start -> fast.after", "fast.status -> slow.after",
                                               "slow.status -> old.after"])))
    said = {name: [e["message"] for e in logged(r, name) if e["message"].startswith("200 OK")] for name in blocks}
    size = len(json_answer({"ok": True})[2])
    fast = re.fullmatch(rf"200 OK: {size} bytes in (\d+) ms", said["fast"][0]) if said["fast"] else None
    assert fast and int(fast.group(1)) >= 50, said
    slow = re.fullmatch(rf"200 OK: {size} bytes in (\d+\.\d) s", said["slow"][0]) if said["slow"] else None
    assert slow and float(slow.group(1)) >= 1.2, said
    assert said["old"] and re.fullmatch(rf"200 OK: {size} bytes in \S+ m?s, from {api.base}/new \(redirected\)",
                                        said["old"][0]), said


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-6")
def test_errors_a_certificate_not_trusted_says_what_to_do_and_is_tried_again_as_nothing_was_sent(env):
    """RL-5: a POST to a server whose certificate no authority this computer trusts signed: nothing was sent, so its
    Retry (3 attempts) tries it again; the error says what to set."""
    _, cert, key = certificates(env.root / "certs")
    with serving(tls=(cert, key)) as api:
        block = {"type": API, "config": {"method": "POST", "url": f"{api.base}/orders"}}
        r = run(env, write_flow(env, alone(block, retry=RETRY3)))
        port = api.httpd.server_address[1]
    error = finished(r)["error"]
    assert finished(r)["attempts"] == 3, shown(r)
    assert error.startswith(f"127.0.0.1:{port}: its certificate is not trusted ("), error
    assert error.endswith("): set CA certificate file to the certificate of the authority that signed it, or tick "
                          "Don't verify certificates"), error


@pytest.mark.invariant("RL-6")
def test_errors_dont_verify_certificates_warns_in_the_log(env):
    """Don't verify certificates ticked: the request goes, and the Log warns, word for word."""
    _, cert, key = certificates(env.root / "certs")
    with serving(tls=(cert, key)) as api:
        block = {"type": API, "config": {"url": f"{api.base}/orders", "dont_verify": True}}
        r = run(env, write_flow(env, alone(block)))
    assert r.code == 0, shown(r)
    assert any(e["message"] == ("the server's certificate is not verified (Don't verify certificates is ticked): "
                                "anyone between this computer and the server could read or change what is sent and "
                                "what comes back") for e in logged(r)), shown(r)


@pytest.mark.invariant("RL-6")
def test_errors_a_server_that_is_down_is_told_in_plain_words(env):
    """The error says the server could not be reached and why, in the system's words, without Python's error
    number."""
    port = closed_port()
    r = run(env, write_flow(env, alone({"type": API, "config": {"url": f"http://127.0.0.1:{port}/orders"}})))
    error = finished(r)["error"]
    assert error.startswith(f"could not reach 127.0.0.1:{port}: "), error
    assert "Errno" not in error and "WinError" not in error and len(error) > len(f"could not reach 127.0.0.1:{port}: ")


@pytest.mark.invariant("RL-6")
def test_errors_a_redirect_to_an_ftp_address_without_a_server_is_told(env):
    """A redirect may lead to ftp://, which urllib follows: an address that names no server is told in words."""
    with web(env, answer=lambda got: (302, {"Location": "ftp:///orders.csv"}, b"")) as api:
        r = run(env, write_flow(env, alone(api.block)))
    assert finished(r)["error"] == f"could not reach 127.0.0.1:{api.gate.port}: ftp error: no host given", shown(r)


@pytest.mark.invariant("RL-6")
def test_errors_a_server_that_does_not_speak_http_is_told(env):
    """A server that answers with something that is not HTTP: the error says so and what was wrong."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    port = listener.getsockname()[1]

    def answer():
        try:
            while True:
                conn, _ = listener.accept()
                conn.recv(65536)
                conn.sendall(b"garbage\r\n")
                conn.close()
        except OSError:
            pass

    threading.Thread(target=answer, daemon=True).start()
    try:
        r = run(env, write_flow(env, alone({"type": API, "config": {"url": f"http://127.0.0.1:{port}/orders"}})))
    finally:
        listener.close()
    assert finished(r)["error"].startswith(f"127.0.0.1:{port} did not answer as a web server does (BadStatusLine: "), \
        shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_an_api_connection_with_a_setting_it_cannot_have_is_tried_once(env):
    """RL-5: the API connection has a setting no API connection has: its settings are wrong, which another try cannot
    change."""
    connections(env, api1={"kind": "api", "base_url": "http://127.0.0.1:9", "timeout": 5})
    block = {"type": API, "config": {"connection": "api1", "url": "/orders"}}
    r = run(env, write_flow(env, alone(block, retry=RETRY3)))
    said = ("attempt 1/3 failed: connection 'api1': unknown setting(s) ['timeout']; an API connection has base_url, "
            f"auth, username, key_name, secret, headers, ca_file, dont_verify; not tried again: {SETTINGS}")
    assert finished(r)["attempts"] == 1, shown(r)
    assert logged(r).count(error_line(said)) == 1, shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_an_api_request_whose_secret_was_deleted_during_the_run_sends_nothing_and_says_which(env):
    """RL-5: the API connection's secret is deleted (taskloom secret delete) while the run waits before the request:
    the request is not sent, its Retry (3 attempts) does not try again, and the error names the secret."""
    env.env = {k: v for k, v in env.env.items() if k.lower() not in PROXY_VARIABLES}
    go = env.root / "go"
    with web(env) as api:
        connections(env, api1={"kind": "api", "base_url": f"http://127.0.0.1:{api.gate.port}", "auth": "Bearer token",
                               "secret": "secret:api1.token"})
        env.set_secret("api1.token", "t0k3n-for-the-test")
        hold = python(f"import pathlib, time\nwhile not pathlib.Path({go.as_posix()!r}).exists():\n"
                      "    time.sleep(0.05)\n")
        step = {"type": API, "config": {"connection": "api1", "url": "/orders"}, "retry": RETRY3}
        flow = write_flow(env, ({"go": {"type": "trigger.manual"}, "hold": hold, "step": step},
                                ["go.start -> hold.after", "hold.done -> step.after"]))
        with Running(env, flow, "--json-events") as running:
            deadline = time.monotonic() + 60
            while not any('"block_started"' in line and '"hold"' in line for line in list(running.out)):
                assert time.monotonic() < deadline and running.proc.poll() is None, "".join(running.out)
                time.sleep(0.05)
            deleted = env.taskloom("secret", "delete", "api1.token")
            assert deleted.returncode == 0, deleted.stdout + deleted.stderr
            go.touch()
            running.finish(timeout=60)
        evs = [json.loads(line) for line in running.out if line.startswith("{")]
        assert api.seen() == 0, f"the server saw {api.seen()} requests"
    end = [e for e in evs if e.get("event") == "block_finished" and e.get("block") == "step"][-1]
    assert end["attempts"] == 1 and "api1.token" in end["error"] and "Error" not in end["error"], end
    assert any(e.get("event") == "log" and e.get("block") == "step"
               and e["message"].endswith(f"; not tried again: {MISSING}") for e in evs), "".join(running.out)


# --- Run Query: which of its errors are tried again, what it sends and what its error says (RL-5, RL-6, RL-12) -------

@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("sql", [
    "select 1/0 as x",
    "-- the orders of today\nselect 1/0 as x",
    "/* the orders\n   of today */ select 1/0 as x",
    "select 'update' as what, 1/0 as x",
    "with t as (select 1 as x) select x/0 as y from t",
])
def test_errors_a_query_that_only_reads_is_tried_again_by_its_retry(jdbc_env, h2_server, sql):
    """RL-5: a query that only reads (select or with as its first word after its notes; a with that neither inserts,
    updates, deletes nor merges) changed nothing when it failed: its Retry (3 attempts) tries it again."""
    with kinds_database(jdbc_env, h2_server, sql=sql) as db:
        r = run(jdbc_env, write_flow(jdbc_env, alone(db.block, retry=RETRY3)))
    assert finished(r)["attempts"] == 3 and not says_not_again(r, ""), shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_a_with_query_that_deletes_is_not_sent_again(jdbc_env, h2_server):
    """RL-5 (N1): a with that names delete may have changed the database before it failed: not sent again."""
    sql = "with t as (select 1 as x) select x/0 as y from t where 'delete' <> ''"
    with kinds_database(jdbc_env, h2_server, sql=sql) as db:
        r = run(jdbc_env, write_flow(jdbc_env, alone(db.block, retry=RETRY3)))
    assert finished(r)["attempts"] == 1 and says_not_again(r, SENT), shown(r)


def given_params(block: dict, code: str):
    """`block` (as step) with its params input from a Python Code block `make` that sets p by `code`."""
    blocks = {"go": {"type": "trigger.manual"}, "step": block,
              "make": {"type": "logic.python", "config": {"inputs": [], "outputs": ["p"], "code": code}}}
    return blocks, ["go.start -> make.after", "make.p -> step.params"]


@pytest.mark.invariant("RL-6")
def test_errors_run_query_binds_the_values_of_its_params_input_and_keeps_what_it_sent(jdbc_env, h2_server):
    """Its params input names each :name's value (a list: one value per item); Run history keeps the SQL sent (its
    ; at the end left out) with the values bound, and the Log says how many rows came."""
    sql = "select x as X from system_range(1, 5) where x in (:vals) and x > :low order by X;"
    with kinds_database(jdbc_env, h2_server, sql=sql) as db:
        r = run(jdbc_env, write_flow(jdbc_env, given_params(db.block, 'p = {"vals": [2, 4], "low": 1}')))
    assert r.code == 0, shown(r)
    sent = [{k: v for k, v in e.items() if k not in ("ts", "run_id")} for e in r.events if e.get("event") == "query"]
    assert sent == [{"event": "query", "block": "step", "title": "Run Query", "values": ["2", "4", "1"],
                     "sql": "select x as X from system_range(1, 5) where x in (?, ?) and x > ? order by X"}], sent
    assert {"event": "log", "block": "step", "level": "INFO", "message": "query returned 2 rows"} in logged(r), shown(r)


@pytest.mark.invariant("RL-6")
@pytest.mark.parametrize("code, error", [
    ('p = {"x": 1}', "KeyError: 'no value for bind parameter(s): :a, :b'"),
    ("p = [1, 2]", "TypeError: input 'params' must be a dict of name -> value, got list"),
])
def test_errors_run_query_with_params_it_cannot_use_says_which(jdbc_env, h2_server, code, error):
    """A params input without a :name of the query, or that is no dict: the error says what is wrong."""
    with kinds_database(jdbc_env, h2_server, sql="select :a + :b as y") as db:
        r = run(jdbc_env, write_flow(jdbc_env, given_params(db.block, code)))
        assert db.seen() == 0, shown(r)
    assert finished(r)["error"] == error, shown(r)


def test_errors_run_query_finds_java_by_the_java_home_setting_before_the_java_home_variable(jdbc_env, h2_server):
    """The guide (Database connections): java_home in settings.yaml, or JAVA_HOME; the setting wins over a JAVA_HOME
    that names no Java."""
    fake = jdbc_env.root / "not-java"
    for name in ("lib/server/libjvm.so", "lib/libjli.dylib", "lib/server/libjvm.dylib", "bin/server/jvm.dll"):
        (fake / name).parent.mkdir(parents=True, exist_ok=True)
        (fake / name).write_bytes(b"")
    jdbc_env.env["JAVA_HOME"] = str(fake)
    with kinds_database(jdbc_env, h2_server) as db:
        r = run(jdbc_env, write_flow(jdbc_env, alone(db.block)))
    assert r.code == 0, shown(r)


@pytest.mark.invariant("RL-12")
def test_errors_a_login_past_its_limit_names_the_connection(jdbc_env, h2_server):
    """RL-12: the error says which connection could not log in, and within what limit."""
    with kinds_database(jdbc_env, h2_server, plan=["silent"], login_timeout=1) as db:
        r = run(jdbc_env, write_flow(jdbc_env, alone(db.block)), timeout=45)
    assert finished(r)["error"] == "TimeoutError: could not log in to warehouse within 1 s", shown(r)


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-6")
def test_errors_a_wrong_password_is_told_with_the_databases_own_error_as_its_cause(jdbc_env, h2_server):
    """RL-5: a wrong password is tried once; the error says the database's words, and its traceback shows the
    database's own error as the direct cause."""
    kept = jdbc_env.root / "error.json"
    with kinds_database(jdbc_env, h2_server, password="not-the-password") as db:
        r = run(jdbc_env, write_flow(jdbc_env, with_handler(alone(db.block, retry=RETRY3), kept_error(kept))))
        assert db.seen() == 1, shown(r)
    assert says_not_again(r, "a wrong password or a locked account"), shown(r)
    error = read_json(kept)
    assert error["error"].startswith("RuntimeError: ") and "Wrong user name or password" in error["error"], error
    assert "The above exception was the direct cause of the following exception" in error["traceback"], error


def h2_run(h2, url: str, sql: str):
    """Run `sql` in the H2 database at `url` (user sa, an empty password) with H2's own Shell."""
    subprocess.run([str(Path(h2["java_home"]) / "bin" / "java"), "-cp", str(h2["jar"]), "org.h2.tools.Shell",
                    "-url", url, "-user", "sa", "-password", "", "-sql", sql], check=True, capture_output=True,
                   timeout=60)


@pytest.mark.invariant("RL-5")
def test_errors_a_database_that_refuses_a_login_by_its_sqlstate_alone_is_not_tried_again(jdbc_env, h2_server):
    """RL-5: a database that tells a wrong password or a locked account by its SQLState class 28 alone (PostgreSQL's
    28P01, with no vendor code Taskloom knows): not tried again, for that reason."""
    with kinds_database(jdbc_env, h2_server, sql="call refuse_login()") as db:
        url = yaml.safe_load((jdbc_env.home / "connections.yaml").read_text(encoding="utf-8"))["warehouse"]["url"]
        h2_run(h2_server, url.replace(f":{db.gate.port}/", f":{h2_server['port']}/"),
               "create alias refuse_login as $$ void refuse() throws java.sql.SQLException { "
               'throw new java.sql.SQLException("password authentication failed", "28P01", 1); } $$')
        r = run(jdbc_env, write_flow(jdbc_env, alone(db.block, retry=RETRY3)))
    assert finished(r)["attempts"] == 1 and says_not_again(r, "a wrong password or a locked account"), shown(r)


@pytest.mark.invariant("RL-11")
def test_errors_a_query_that_may_still_be_running_says_so_as_why_it_is_not_tried_again(jdbc_env, h2_server,
                                                                                     database, java, monkeypatch):
    """RL-11: neither the cancel nor closing its connection ended the query: the Log says that is why it is not
    tried again."""
    db = database()
    deaf = Deaf(java, monkeypatch, hangs=True)
    flow = deaf_flow(jdbc_env, h2_server, db, "errors_still_running")
    try:
        run_ = InProcess(jdbc_env, flow)
        assert db.wait(lambda: db.running("errors_still_running"), 60) is not None, run_.said()
        run_.finish(90)
    finally:
        deaf.let_go(db)
    said = [e["message"] for _, e in run_.seen if e["event"] == "log" and e.get("block") == "q"
            and e.get("level") == "ERROR" and e["message"].startswith("attempt 1/2 failed: ")]
    assert len(said) == 1 and said[0].endswith("; not tried again: its query may still be running at the database"), \
        run_.said()


# --- Send Email: which of its errors are tried again (RL-5) -----------------------------------------------------------

SEND = {"type": "email.send", "config": {"connection": "mail", "to": ["ana@example.com"], "subject": "Sales",
                                         "message": "Hi"}}


@pytest.mark.invariant("RL-5")
def test_errors_send_email_whose_connection_has_no_sender_is_tried_once(env):
    """RL-5: a missing setting can never work: the mail connection names no sender (Send as), so its Retry (3
    attempts) does not try again, and the Log says why."""
    with mail(env) as box:
        connections(env, mail={"kind": "smtp", "host": "127.0.0.1", "port": box.gate.port, "security": "none"})
        r = run(env, write_flow(env, alone(box.block, retry=RETRY3)))
        assert box.gate.seen == 0, shown(r)
    assert finished(r)["attempts"] == 1 and says_not_again(r, MISSING), shown(r)


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("security", ["ssl", "starttls"])
def test_errors_send_email_to_a_server_whose_certificate_is_not_trusted_sends_nothing(env, security):
    """RL-5: Send Email checks the mail server's certificate: one that no authority this computer trusts signed is
    refused before the message goes, and as nothing was sent its Retry (3 attempts) tries again."""
    from aiosmtpd.controller import Controller

    _, cert, key = certificates(env.root / "certs")
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert, key)
    tls = {"tls_context": context, "require_starttls": True} if security == "starttls" else {"ssl_context": context}
    got = []

    class Inbox:
        async def handle_DATA(self, server, session, envelope):
            got.append(envelope.content)
            return "250 OK"

    port = free_port()
    controller = Controller(Inbox(), hostname="127.0.0.1", port=port, **tls)
    controller.start()
    try:
        connections(env, mail={"kind": "smtp", "host": "127.0.0.1", "port": port, "security": security,
                               "sender": "taskloom@example.com"})
        r = run(env, write_flow(env, alone(SEND, retry=RETRY3)))
    finally:
        controller.stop()
    assert got == [], shown(r)
    assert finished(r)["attempts"] == 3 and "CERTIFICATE_VERIFY_FAILED" in finished(r)["error"], shown(r)


NOWHERE = "port-check.invalid"


def ports_asked(monkeypatch) -> list[int]:
    """The ports a run in this process asks for at the host NOWHERE: the run's network sends each to a port of this
    computer where nothing listens, so it is refused."""
    asked, real, closed = [], socket.getaddrinfo, closed_port()

    def getaddrinfo(host, port, *args, **kw):
        if host == NOWHERE:
            asked.append(int(port))
            return real("127.0.0.1", closed, *args, **kw)
        return real(host, port, *args, **kw)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return asked


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("security, port", [("none", 25), ("ssl", 465), ("starttls", 587)])
def test_errors_send_email_without_a_port_goes_to_the_port_of_its_security(env, monkeypatch, security, port):
    """RL-5: a mail connection without a port goes to the mail port of its security (none 25, ssl 465, starttls
    587); refused there, nothing was sent, so its Retry (3 attempts) tries again, each time at that port."""
    asked = ports_asked(monkeypatch)
    connections(env, mail={"kind": "smtp", "host": NOWHERE, "security": security, "sender": "taskloom@example.com"})
    running = InProcess(env, write_flow(env, alone(SEND, retry=RETRY3)))
    running.finish(60)
    done = running.finished("step")
    assert done["attempts"] == 3 and done["error"].startswith("ConnectionRefusedError: "), done
    assert asked and set(asked) == {port}, asked


# --- SSH: which of its errors are tried again, and how it logs in (RL-5) ----------------------------------------------

@pytest.mark.invariant("RL-5")
def test_errors_ssh_whose_connection_has_no_username_is_tried_once(env, server):
    """RL-5: a missing setting can never work: the SSH connection names no user name, so its Retry (3 attempts) does
    not try again, and the Log says why."""
    with ssh(env, server) as box:
        connections(env, appserver={"kind": "ssh", "host": "127.0.0.1", "port": box.gate.port,
                                    "password": "secret:appserver.password"})
        r = run(env, write_flow(env, alone(box.block, retry=RETRY3)))
        assert box.gate.seen == 0, shown(r)
    assert finished(r)["attempts"] == 1 and says_not_again(r, MISSING), shown(r)


@pytest.mark.invariant("RL-6")
def test_errors_ssh_whose_connection_has_no_username_says_so(env, server):
    """The error says which setting the SSH connection is missing."""
    with ssh(env, server) as box:
        connections(env, appserver={"kind": "ssh", "host": "127.0.0.1", "port": box.gate.port,
                                    "password": "secret:appserver.password"})
        r = run(env, write_flow(env, alone(box.block)))
    assert finished(r)["error"] == "ValueError: SSH connection needs 'username'", shown(r)


@pytest.mark.invariant("RL-5")
def test_errors_ssh_without_a_port_goes_to_port_22(env, monkeypatch):
    """RL-5: an SSH connection without a port goes to port 22; refused there, nothing ran, so its Retry (3 attempts)
    tries again, each time at port 22."""
    asked = ports_asked(monkeypatch)
    connections(env, appserver={"kind": "ssh", "host": NOWHERE, "username": USER,
                                "password": "secret:appserver.password"})
    env.set_secret("appserver.password", "not-a-password-of-this-computer")
    block = {"type": "servers.ssh_command", "config": {"connection": "appserver", "command": "echo hi"}}
    running = InProcess(env, write_flow(env, alone(block, retry=RETRY3)))
    running.finish(60)
    assert running.finished("step")["attempts"] == 3, running.said("step")
    assert asked and set(asked) == {22}, asked


def test_errors_an_ssh_server_whose_key_is_not_the_one_remembered_is_refused_before_anything_runs(env, server):
    """Taskloom's known_hosts (the guide's Files table: SSH server keys trusted on first connection) remembers
    another key for the server: it is refused, and the command never runs."""
    import asyncssh

    other = asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode("ascii").strip()
    with ssh(env, server) as box:
        (env.home / "known_hosts").write_text(f"[127.0.0.1]:{box.gate.port} {other}\n", encoding="utf-8")
        r = run(env, write_flow(env, alone(box.block)))
        assert box.seen() == 0, shown(r)
    assert "does not match" in finished(r)["error"], shown(r)


ECHO = {"type": "servers.ssh_command", "config": {"connection": "keyed", "command": "echo logged in"}}
POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="the test server runs commands in /bin/sh")


@contextmanager
def key_only_server(env):
    """An SSH server that lets in only the holder of a key of the test's own (no passwords), the connection `keyed`
    to it set by keyed(); this computer's home is env.root / "pc" (no real key is ever tried), and no SSH agent.
    Yields (the server, the key, the home)."""
    import asyncssh

    key = asyncssh.generate_private_key("ssh-ed25519")
    pc = env.root / "pc"
    pc.mkdir(exist_ok=True)
    env.env.update(HOME=str(pc), USERPROFILE=str(pc))
    env.env.pop("SSH_AUTH_SOCK", None)
    (env.root / "srv").mkdir(exist_ok=True)
    srv = _KeyServer(env.root / "srv", key).start()
    try:
        yield srv, key, pc
    finally:
        srv.stop()


def keyed(env, srv, **conn):
    connections(env, keyed={"kind": "ssh", "host": "127.0.0.1", "port": srv.port, "username": USER, **conn})


def key_file(key, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(key.export_private_key("openssh"))
    path.chmod(0o600)
    return path


@POSIX_ONLY
def test_errors_ssh_logs_in_with_the_key_file_of_its_connection(env):
    """Tools → Connections (Key file): a connection with a key file and no password logs in with that key."""
    with key_only_server(env) as (srv, key, pc):
        key_file(key, pc / "keys" / "id_test")
        keyed(env, srv, key_file="~/keys/id_test")
        r = run(env, write_flow(env, alone(ECHO)))
    assert r.code == 0, shown(r)


@POSIX_ONLY
def test_errors_ssh_without_a_password_or_key_file_logs_in_with_the_users_own_key(env):
    """A connection with neither a password nor a key file logs in with this computer's user's own key
    (~/.ssh/id_ed25519), as ssh does."""
    with key_only_server(env) as (srv, key, pc):
        key_file(key, pc / ".ssh" / "id_ed25519")
        keyed(env, srv)
        r = run(env, write_flow(env, alone(ECHO)))
    assert r.code == 0, shown(r)


@pytest.mark.invariant("RL-5")
@POSIX_ONLY
def test_errors_ssh_with_a_password_never_logs_in_with_another_key(env):
    """RL-5: a connection with a password logs in with that password only, never with the user's own key: refused, it
    is a wrong password, not tried again by its Retry (3 attempts)."""
    with key_only_server(env) as (srv, key, pc):
        key_file(key, pc / ".ssh" / "id_ed25519")
        keyed(env, srv, password="secret:keyed.password")
        env.set_secret("keyed.password", "not-the-key")
        r = run(env, write_flow(env, alone(ECHO, retry=RETRY3)))
    assert finished(r)["attempts"] == 1 and says_not_again(r, "a wrong password or key"), shown(r)


@pytest.mark.invariant("RL-5")
@POSIX_ONLY
@pytest.mark.skipif(not (shutil.which("ssh-agent") and shutil.which("ssh-add")), reason="no ssh-agent here")
def test_errors_ssh_with_a_password_never_logs_in_with_a_key_of_the_ssh_agent(env):
    """RL-5: a connection with a password logs in with that password only, never with a key an SSH agent holds:
    refused, it is a wrong password, not tried again by its Retry (3 attempts)."""
    with key_only_server(env) as (srv, key, pc):
        held = key_file(key, env.root / "agent" / "id_test")
        short = Path(tempfile.mkdtemp())  # (a socket's path has at most 104 characters)
        sock = short / "a"
        agent = subprocess.Popen(["ssh-agent", "-D", "-a", str(sock)], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 30
            while not sock.exists():
                assert time.monotonic() < deadline and agent.poll() is None, "ssh-agent did not start"
                time.sleep(0.05)
            added = subprocess.run(["ssh-add", str(held)], env={**os.environ, "SSH_AUTH_SOCK": str(sock)},
                                   capture_output=True, text=True, timeout=30)
            assert added.returncode == 0, added.stderr
            env.env["SSH_AUTH_SOCK"] = str(sock)
            keyed(env, srv, password="secret:keyed.password")
            env.set_secret("keyed.password", "not-the-key")
            r = run(env, write_flow(env, alone(ECHO, retry=RETRY3)))
        finally:
            agent.kill()
            agent.wait()
            shutil.rmtree(short, ignore_errors=True)
    assert finished(r)["attempts"] == 1 and says_not_again(r, "a wrong password or key"), shown(r)


# --- Start and Stop Remote Process: they change something on the server (RL-5) ----------------------------------------

@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("block", [{"type": "servers.start_process", "config": {"command": "sleep 60"}},
                                   {"type": "servers.stop_process", "config": {}}])
def test_errors_start_or_stop_remote_process_past_its_timeout_before_it_logged_in_is_tried_again(env, server, block):
    """RL-5 with RL-13 (row P15 of stage 7b): past its Timeout before it even logged in (the server took the
    connection and said nothing), nothing was sent: "nothing done", so its Retry (3 attempts) tries it again. (7a
    counted any Timeout of these blocks as may have happened: tried once.)"""
    with ssh(env, server, plan=["silent"] * 3) as box:
        step = {**block, "config": {**block["config"], "connection": "appserver"}, "timeout": "1s"}
        r = run(env, write_flow(env, alone(step, retry=RETRY3)), timeout=60)
        assert box.gate.seen == 3, shown(r)
    assert finished(r)["attempts"] == 3 and not says_not_again(r, SENT), shown(r)


# --- A server that never answers: each library's own time limit ends the block (RL-7). Slow: in mutation testing
# they run in a test line of their own, the last of their group -------------------------------------------------------

@pytest.mark.invariant("RL-7")
def test_errors_send_email_to_a_server_that_never_answers_fails_after_its_60_seconds(env):
    """RL-7 (it always ends): a mail server takes the connection and never says a word, in plain text (security none)
    and before its TLS (security ssl): Send Email gives up once its 60 seconds are up, saying it timed out. The two
    runs go at the same time."""
    with mail(env, plan=["silent", "silent"]) as box:
        plain = yaml.safe_load((env.home / "connections.yaml").read_text(encoding="utf-8"))["mail"]
        connections(env, mail_ssl={**plain, "security": "ssl"})
        flows = []
        for name, connection in (("plain", "mail"), ("tls", "mail_ssl")):
            step = {**box.block, "config": {**box.block["config"], "connection": connection}}
            flows.append(write_flow(env, alone(step)).rename(env.root / f"{name}.yaml"))
        with ThreadPoolExecutor(2) as pool:
            runs = [r.result() for r in [pool.submit(run, env, flow, 100) for flow in flows]]
        assert box.gate.seen == 2, [shown(r) for r in runs]
    for r in runs:
        assert r.code != 0 and "timed out" in finished(r)["error"], shown(r)


DROPPED = "192.0.2.1"  # (an address set aside for examples: no computer has it)


@contextmanager
def dropping(monkeypatch):
    """The network of a run in this process drops every connection to DROPPED without an answer, as a firewall that
    drops does: the connection waits as long as its socket's time limit allows (with none, until the test ends), then
    fails as a socket that timed out does. (A port of this computer cannot do it: macOS gives up on it in 8 s.)"""
    real, released = socket.socket.connect, threading.Event()

    def connect(sock, address):
        if address[0] != DROPPED:
            return real(sock, address)
        released.wait(sock.gettimeout())
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket.socket, "connect", connect)
    try:
        yield
    finally:
        released.set()


@pytest.mark.invariant("RL-7")
def test_errors_ssh_to_a_server_that_never_takes_the_connection_fails_after_its_20_seconds(env, monkeypatch):
    """RL-7 (it always ends): the network drops the connection to the SSH server without an answer: SSH Command gives
    up once its 20 seconds are up, with the error of a connection that timed out."""
    connections(env, appserver={"kind": "ssh", "host": DROPPED, "username": USER,
                                "password": "secret:appserver.password"})
    env.set_secret("appserver.password", "not-a-password-of-this-computer")
    block = {"type": "servers.ssh_command", "config": {"connection": "appserver", "command": "echo hi"}}
    with dropping(monkeypatch):
        running = InProcess(env, write_flow(env, alone(block)))
        running.finish(60)
    assert running.finished("step")["error"] == "TimeoutError: timed out", running.said("step")


@pytest.mark.invariant("RL-7")
def test_errors_testing_an_api_connection_whose_server_never_answers_fails_after_its_30_seconds(env):
    """RL-7 (it always ends): Tools → Connections → test of an API connection whose server takes the request and never
    answers: the test gives up once its 30 seconds are up, saying it timed out."""
    env.env = {k: v for k, v in env.env.items() if k.lower() not in PROXY_VARIABLES}
    with web(env, plan=["silent"]) as api:
        connections(env, api1={"kind": "api", "base_url": f"http://127.0.0.1:{api.gate.port}"})
        tested = env.taskloom("connection", "test", "api1", timeout=70)
        assert api.gate.seen == 1, tested.stderr
    # Row S8 of stage 7b (RL-16): the test shares API Request's sending, so it says how long it waited for an answer.
    said = f"no answer from 127.0.0.1:{api.gate.port} within 30 s"
    assert tested.returncode != 0 and said in tested.stderr, tested.stderr
