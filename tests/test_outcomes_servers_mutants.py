"""Stage 7b: API Request, Stop Remote Process and the scheduler service, where the mutation run of reliable-io,
server-credentials and the scheduler found the outcomes of a failed try checked too lightly
(docs/promises/outcomes.yaml RL-13, RL-15 and RL-16).

API Request: a POST refused with 400 to 499 did nothing, at both ends of that range; an answer that is neither 429,
503 nor 500-599 to a GET (408, and 600 just past 599) is tried again after the block's own Retry's delay, not after the
server's Retry-After; a POST whose body the server never takes ends "no answer from <host:port> within <n> s" and may
have happened; a GET that connects after its Timeout ran out still goes (only a request that changes something is held
back once the engine gave up on its try), and its answer, come within the time a timed-out block gets to end, is kept.
Stop Remote Process: a stop signal sent on a new connection, because the server refused a second channel on the first,
then cut off, may have been sent. The scheduler service: a scheduled run whose block needs you is told failed with that
block's error.

Through the real entry points only: the engine's run in this process (tests/test_outcomes_blocks.py's run_here, and
tests/test_group_modes.py's run, on a fake clock for the waits between tries, on the real clock for the Timeout),
`taskloom run --json-events` for the SSH block, and the real Scheduler made as `taskloom scheduler` makes it, its run
processes stand-ins (tests/test_scheduler_held_times.py) that say what `taskloom run --json-events` says. The servers
are this computer's: tests/test_api_request.py's web API, tests/test_outcomes_blocks.py's web server and SSH server.

What the tests take as given (notes "stage-07b-design.md"): 400-499 to a POST, PUT, PATCH or DELETE is "nothing done";
the error "no answer from <host:port> within <n> s"; "the POST to <URL> may already have been carried out" and "the
stop of process <pid> on <connection> may already have been sent"; a block that finishes in the 2 s after its Timeout
without having seen the stop keeps its result; the scheduler tells "<flow> failed" with the last failed block's
"<block>: <error>" (Q2 of tests/test_outcomes_gaps.py)."""

import json
import socket
import subprocess
import time

import pytest
import test_outcomes_engine
from test_group_modes import MANUAL
from test_group_modes import run as run_by_the_engine
from test_group_modes import write_flow as flow_file
from test_outcomes_engine import answered_in_turn, call, call_alone, fixed, gaps

from tests import test_outcomes_blocks
from tests.test_api_request import serving
from tests.test_error_kinds import alone, run, shown, write_flow
from tests.test_outcomes_blocks import (NOTHING, SSH_WORK, Web, api, assert_may_have, caught, error_of, log_of,
                                        lower_the_60_seconds, now, on_appserver, on_disk, remote, run_here, standing,
                                        told)
from tests.test_scheduler_held_times import Runs, about, check, clock
from tests.test_scheduler_new_promises import HOURLY, flow_yaml, schedule

here = test_outcomes_blocks.here
no_proxies = test_outcomes_engine.no_proxies


# --- API Request -----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("status", [400, 499])
def test_a_post_refused_with_400_or_499_did_nothing(here, status):
    """RL-13 (and the design's choice for a 400-499 answer to a POST): the server answered that it did not do it, so
    the POST's outcome is "nothing done", at both ends of 400-499, and nothing is kept on disk."""
    with serving() as web:
        web.on("/orders", status)
        flow, kept = caught(here, alone(api("POST", f"{web.base}/orders")))
        result, events = run_here(here, flow)
        assert len(web.got("/orders")) == 1, log_of(events)
    assert told(kept) == NOTHING, log_of(events)
    assert on_disk(here, result.run_id) is None


@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("status", [408, 600])
def test_a_get_answered_408_or_600_waits_its_own_retrys_delay_not_the_servers_retry_after(tmp_path, no_proxies,
                                                                                           status):
    """RL-16: the server's wait (Retry-After) is waited after 429 and 503, and after 500-599 to a GET; after any other
    answer that does not count as success, 408 (timed out, tried again) or 600 (just past 599), the block's own Retry
    waits its own delay. A GET answered so with Retry-After 30, Retry every 2 s: the next try comes 2 s later and
    works."""
    with serving() as web:
        times = answered_in_turn(web, "/orders", (status, {"Retry-After": "30"}))
        ran = run_by_the_engine(tmp_path, call_alone(tmp_path, f"{web.base}/orders", retry=fixed("2s", 2)))
    assert gaps(times) == [2], times
    assert ran.status == "success"


@pytest.mark.invariant("RL-16")
def test_a_post_whose_body_the_server_never_takes_fails_no_answer_within_the_limit_and_may_have_happened(here,
                                                                                                         monkeypatch):
    """RL-16's limit without an answer (the 60 s, lowered here to 1 s; no Timeout set) while the request is still being
    sent: a server that takes the connection and never reads what is sent. The error says "no answer from
    127.0.0.1:<port> within 1 s", and, the connection having been made, the POST may have happened (RL-13)."""
    lower_the_60_seconds(monkeypatch, 1)
    body = here.root / "orders.bin"
    body.write_bytes(b"x" * (32 << 20))  # far more than the lines between the two hold
    with Web("deaf") as web:
        flow, kept = caught(here, alone(api("POST", web.url, body="file", body_file=body.as_posix())))
        since = now()
        _, events = run_here(here, flow, watchdog=20)
        until = now()
    assert f"no answer from 127.0.0.1:{web.port} within 1 s" in error_of(events), log_of(events)
    assert_may_have(told(kept), f"the POST to {web.url} may already have been carried out", since, until)


SLOW_NAME = "orders.slow-to-look-up.invalid"  # (a name no server has: the test's look-up gives this computer)


@pytest.mark.invariant("RL-13")
def test_a_get_whose_server_name_took_past_its_timeout_to_look_up_still_goes_and_keeps_its_answer(here, tmp_path,
                                                                                                  monkeypatch):
    """RL-13: only POST, PUT, PATCH and DELETE are held back once the engine gave up on their try (nothing of theirs
    goes out after it); a GET changes nothing. A GET with Timeout 1 s whose server's name takes until 2 s after the
    block started to look up connects after its Timeout ran out: it still goes, its answer comes within the 2 s a
    timed-out block gets to end, and the block keeps it and succeeds; the server got the GET once."""
    began, real = [], socket.getaddrinfo

    def look_up(host, port, *rest, **kw):
        if host != SLOW_NAME:
            return real(host, port, *rest, **kw)
        if began:
            time.sleep(max(0.0, began[0] + 2.0 - time.monotonic()))
        return real("127.0.0.1", port, *rest, **kw)

    def sink(event):
        if event["event"] == "block_started" and event.get("block") == "call":
            began.append(time.monotonic())

    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    folder = tmp_path / "slow name"
    folder.mkdir()
    with serving() as web:
        url = f"http://{SLOW_NAME}:{web.base.rsplit(':', 1)[1]}/orders"
        flow = flow_file(folder, {"manual": MANUAL, "call": {**call(url), "timeout": "1s"}},
                         ["manual.start -> call.after"])
        ran = run_by_the_engine(folder, flow, clock=None, sinks=(sink,))
        got = web.got("/orders")
    assert began, "the block never started"
    assert ran.status == "success", error_of(ran.events, "call")
    assert len(got) == 1, got


# --- Stop Remote Process ---------------------------------------------------------------------------------------------

class Once:
    """True the first time it is looked at, then False: as the SSH server's `refusing`, it refuses one channel."""

    def __init__(self):
        self.looked = False

    def __bool__(self):
        first, self.looked = not self.looked, True
        return first


@pytest.mark.invariant("RL-13")
def test_stop_remote_process_whose_stop_signal_went_on_a_new_connection_then_lost_its_line_may_have_sent_it(env):
    """RL-13: the server refuses a channel for the stop signal on the connection Stop Remote Process looked for the
    process on (as a server that allows one command per connection does): the block connects again and sends the stop
    signal on the new connection; then the line drops before its answer. The stop may have been sent: "may have
    happened", in the block's words, with when."""
    def answer(server, command):
        if command.startswith("_tl_tree"):  # it looks for the process's members; the stop signal comes next
            server.refusing = Once()
        elif command.startswith("kill -TERM"):
            server.door.close()  # the stop signal went; its answer never comes
        return standing(command)

    with remote(env, answer) as server:
        flow, kept = caught(env, alone(on_appserver(SSH_WORK["Stop Remote Process"][0])))
        since = now()
        r = run(env, write_flow(env, flow))
        until = now()
        stops = [c for c in server.commands if c.startswith("kill -TERM")]
        connected = server.door.seen
    assert len(stops) == 1 and connected == 2, (server.commands, connected, shown(r))
    assert_may_have(told(kept), SSH_WORK["Stop Remote Process"][2], since, until)


# --- the scheduler service -------------------------------------------------------------------------------------------

NEEDS = "POST https://api.example.com/orders answered 500 Internal Server Error, which does not count as success " \
        "(200-299)"


@pytest.fixture
def stand_ins(monkeypatch) -> Runs:
    """Each `taskloom run` process the service starts is a stand-in (Runs, tests/test_scheduler_held_times.py)."""
    runs = Runs()
    monkeypatch.setattr(subprocess, "Popen", runs.popen)
    yield runs
    runs.end()


@pytest.mark.invariant("RL-15")
def test_a_scheduled_run_whose_block_needs_you_is_told_failed_with_that_blocks_error(env, stand_ins):
    """RL-15 (a block that needs you ends a scheduled run failed, told as a failed one is): nightly's run (every 60
    minutes) begins, its block work1 ends needing you, with its error, and the run ends failed. You are told "nightly
    failed" with "work1: <its error>", as for a block that failed."""
    schedule(env.home, env.root, {"nightly": flow_yaml(HOURLY)})
    stand_ins.loading.add("nightly")  # (its program loads until the test says it has)
    told_you = []
    service = stand_ins.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(service, stand_ins, clock("07:00:00"))
    (nightly,) = stand_ins.of("nightly")
    nightly.beginning = [json.dumps(event) + "\n" for event in (
        {"event": "run_started", "run_id": 10 ** 6},
        {"event": "block_finished", "block": "work1", "status": "needs you", "error": NEEDS},
        {"event": "run_finished", "status": "failed"})]
    assert nightly.reach_its_time(), f"nightly's run did not begin: {nightly.not_begun}"
    nightly.end(1)
    check(service, stand_ins, clock("07:00:01"))

    assert about(told_you, "nightly") == [f"nightly failed: work1: {NEEDS}"], told_you
