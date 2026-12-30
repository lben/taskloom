"""Stage 7a, gate 6, second wave: what mutation run 4 left uncaught in the one driver of a group's rounds (what a
Loop's box counts while an item's block tries again by its own Retry, and after a give-up during a wait; a Retry that
waits 0 seconds), a block's error as an item's try tells it, Run Query's Log line for Stop and Send Email's login with
no password (docs/promises/reliable-io.yaml RL-2, RL-3, RL-5, RL-6, RL-9 to RL-11, and the words docs/guide.md names).

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, with its test block test.step, which
notes each of its runs in a journal: its key is "<block>/<what it got>"), Run Query's in-process run against a real H2
database (tests/test_run_query_cancel.py) and the real `taskloom run --json-events` (tests/test_error_kinds.py)."""

import errno
import os
import threading
import time

import pytest
from fakeclock import FakeClock
from test_group_log import try_lines
from test_group_modes import (WATCHDOG, failed_list, go, in_background, journal, loop_flow, plan, run, starts,
                              wait_for)
from test_reliable_io_driver_mutants import ends, progress
from test_run_records_whole import halfway

from sshserver import free_port
from tests import test_run_query_cancel
from tests.test_error_kinds import alone, connections, shown
from tests.test_error_kinds import run as taskloom_run
from tests.test_error_kinds import write_flow as taskloom_flow
from tests.test_paths_database import add_connection
from tests.test_paths_database import write_flow as database_flow
from tests.test_reliable_io_errors_mutants import SEND
from tests.test_run_query_cancel import COUNT, LAZY, InProcess, query_block

java, database = test_run_query_cancel.java, test_run_query_cancel.database  # (its fixtures, for the test here)


def counted(events: list) -> list[tuple[int, int, int]]:
    """(done, of, running) of the Loop's progress events so far: what its box shows, the last one now."""
    return [(e["done"], e["of"], e["running"]) for e in list(events)
            if e["event"] == "progress" and e.get("block") == "each"]


class HeldClock(FakeClock):
    """The fake clock, whose waits end only once the test let them (let_go), or at Stop."""

    def __init__(self):
        super().__init__()
        self.let_go = threading.Event()

    def wait(self, event: threading.Event, seconds: float) -> bool:
        while not (self.let_go.wait(0.01) or event.is_set()):
            pass
        return super().wait(event, seconds)


# --- what a block that failed says, as an item's try tells it (RL-2, RL-6) ----------------------------------------

@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-6")
def test_an_items_failure_is_told_in_its_blocks_own_words_in_the_log_and_on_the_error_output(tmp_path):
    """RL-6 (why it failed), RL-2 (the failed items with their errors): go on with the others, one item, whose block
    fails with its own error: the Loop's Log line for that try says the block's own error, in the guide's form
    ("[item 2/5] failed: load failed: ...; the others go on"), and so does the item's entry on the error output."""
    flow = loop_flow(tmp_path, ["i1"], mode="G")
    plan(tmp_path, {"work/i1": ["fail"]})

    ran = run(tmp_path, flow)

    assert try_lines(ran.events) == [
        ("ERROR", "[item 1/1] failed: work failed: RuntimeError: work/i1 failed on run 1; the others go on")]
    [entry] = failed_list(ran.output("each", "error"))
    assert "RuntimeError: work/i1 failed on run 1" in entry["error"], entry


# --- the box's count while an item's block tries again by its own Retry, and after a give-up --------------------------

@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-10")
@pytest.mark.parametrize("items, shown_then", [(["i1"], (0, 1, 1)), (["i1", "i2"], (1, 2, 1))],
                         ids=["one item", "two items, the other done meanwhile"])
def test_while_an_items_block_tries_again_by_its_own_retry_the_box_counts_that_item_as_running(tmp_path, items,
                                                                                                 shown_then):
    """RL-10 (a block's own Retry still works: its attempts are part of the item's try), RL-9 (an item that runs takes
    one of the places) and the guide ("While it runs, the box shows a progress bar and done/N · k running"): go on with
    the others, one at a time; item 1's block fails and its own Retry (2 attempts) waits 2 s, which the test lets end
    only once item 2 (if any) ran and worked meanwhile (a wait over before item 2 took the place would let item 1 go
    on first, item 2 not yet run); while item 1's second attempt runs (held), the box counts item 1 as running: 0/1 ·
    1 running with one item, 1/2 · 1 running with two."""
    flow = loop_flow(tmp_path, items, mode="G", retry={"policy": "fixed", "delay": "2s", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail", "hold"]})
    events, clock = [], HeldClock()
    thread, out = in_background(tmp_path, flow, clock=clock, sinks=(events.append,))
    try:
        wait_for(lambda: all(ends(tmp_path, f"work/{i}") for i in items[1:]), "item 2 to end while item 1 waits",
                 ran=out)
        clock.let_go.set()
        wait_for(lambda: starts(tmp_path).count("work/i1") == 2, "item 1's second attempt to start", ran=out)
        time.sleep(1.0)  # (any count the box is told as that attempt starts has come)
        then = counted(events)[-1:]
    finally:
        clock.let_go.set()
        go(tmp_path, "work", "i1")
        thread.join(WATCHDOG)

    assert then == [shown_then], counted(events)
    assert out[0].status == "success" and out[0].output("each", "results") == items


def test_a_give_up_that_comes_while_an_item_waits_leaves_the_box_counting_every_item_done(tmp_path):
    """RL-3 (once the give-up time is reached no new try starts, and the items still failing are reported as in RL-2)
    and the guide (the Loop's box shows done/N, and keeps it after the run): try it again after the others, a wait of 1
    hour, give up after 10 minutes; item 1 works, item 2 fails: the give-up time comes while item 2 waits for its next
    try, so it is given up; both items are then dealt with, and the box is left at 2/2 done, none running."""
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="T", wait="1h", give_up="10m")
    plan(tmp_path, {"work/i2": ["fail"] * 3})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["work/i1", "work/i2"]
    assert [e["item"] for e in failed_list(ran.output("each", "error"))] == ["i2"]
    assert progress(ran, "each")[-1] == (2, 2, 0), progress(ran, "each")


# --- a block's own Retry that waits 0 seconds, inside a group (RL-10) ---------------------------------------------

@pytest.mark.invariant("RL-10")
def test_an_items_block_whose_own_retry_waits_0_seconds_tries_again_each_time_and_the_loop_ends(tmp_path):
    """RL-10 (a block's own Retry still works and comes first): a Loop of one item, on the real clock; its block's own
    Retry tries again at once (a wait of 0), 5 attempts, and the first 4 fail: each time the item gives its place and
    takes it back at once, its block runs again, the fifth attempt works and the run ends (a run still going after a
    minute fails the test)."""
    flow = loop_flow(tmp_path, ["i1"], mode="G", retry={"policy": "fixed", "delay": 0, "max_attempts": 5})
    plan(tmp_path, {"work/i1": ["fail"] * 4})

    ran = run(tmp_path, flow, clock=None)

    assert [e["attempt"] for e in journal(tmp_path) if e["at"] == "start"] == [1, 2, 3, 4, 5]
    assert ran.status == "success" and ran.output("each", "results") == ["i1"]


# --- Run Query: what the Log says when Stop cancels its query (RL-11) ----------------------------------------------

@pytest.mark.invariant("RL-11")
def test_stop_during_a_query_says_in_the_log_word_for_word_that_the_query_was_cancelled_as_stop_was_pressed(
        jdbc_env, h2_server, database):
    """RL-11, in the guide's words (Run Query: "Stop says `the query was cancelled: Stop was pressed` in the Log"):
    Stop while Run Query's query runs at the database: the run is cancelled, and the block's Log has that line, word
    for word."""
    db = database()
    add_connection(jdbc_env, h2_server, "w2", db.name, "", url=db.url + LAZY)
    flow = database_flow(jdbc_env, {"blocks": {"q": query_block("w2", COUNT.format(mark="w2_stopped"))}})
    stop = threading.Event()
    running = InProcess(jdbc_env, flow, cancel=stop)
    assert db.wait(lambda: db.running("w2_stopped"), 60) is not None, f"the query never ran: {running.said()}"

    stop.set()
    result = running.finish(60)

    assert result.status == "cancelled", running.said()
    lines = [e["message"] for _, e in list(running.seen) if e["event"] == "log" and e.get("block") == "q"]
    assert "the query was cancelled: Stop was pressed" in lines, lines


# --- the disk is full as items end (RL-17) ---------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
def test_a_loop_that_can_keep_the_record_of_none_of_its_items_fails_saying_so_and_does_not_hang(tmp_path, monkeypatch):
    """A Loop runs its two items at the same time and the disk is full: item 1 ends and its record cannot be written,
    then item 2 ends and neither can its own. The run fails, saying which file could not be saved, without a Stop."""
    flow = loop_flow(tmp_path, ["i1", "i2"], at_once=2)
    plan(tmp_path, {"work/i1": ["hold"], "work/i2": ["hold"]})
    full = []

    def then(place, number):
        if place == "each/outputs.pickle":
            full.append(threading.current_thread())
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    halfway(monkeypatch, then)
    cancel = threading.Event()
    thread, out = in_background(tmp_path, flow, cancel=cancel)
    try:
        wait_for(lambda: len(starts(tmp_path)) == 2, "both items to start", ran=out)
        go(tmp_path, "work", "i1")
        wait_for(lambda: full and not full[0].is_alive(), "item 1's record not to be written", ran=out)
        go(tmp_path, "work", "i2")
        thread.join(WATCHDOG)
        hangs = thread.is_alive()
    finally:
        cancel.set()
        thread.join(WATCHDOG)

    assert not hangs, "the run went on until it was stopped"
    assert isinstance(out[0], OSError) and "outputs.pickle could not be saved" in str(out[0]), out
    assert [item.name for item in full[:2]] == ["each-item-1", "each-item-2"], full


# --- Send Email: a connection with a username and no password (RL-5) ----------------------------------------------

@pytest.mark.invariant("RL-5")
def test_send_email_whose_connection_has_a_username_and_no_password_logs_in_with_an_empty_password_and_sends(env):
    """RL-5: a wrong password is never tried again, so a password Taskloom made up would fail Send Email for good. A
    mail connection with a username and no password (the password left empty in Connections...) logs in with that
    username and an empty password: a server that takes exactly that gets the message, once, and the run ends well."""
    from aiosmtpd.controller import Controller
    from aiosmtpd.smtp import AuthResult

    logins, got = [], []

    def authenticate(server, session, envelope, mechanism, data):
        logins.append((data.login.decode(), data.password.decode()))
        return AuthResult(success=(data.login, data.password) == (b"reporter", b""), handled=False)

    class Inbox:
        async def handle_DATA(self, server, session, envelope):
            got.append(envelope.content)
            return "250 OK"

    port = free_port()
    controller = Controller(Inbox(), hostname="127.0.0.1", port=port, authenticator=authenticate, auth_required=True,
                            auth_require_tls=False)
    controller.start()
    try:
        connections(env, mail={"kind": "smtp", "host": "127.0.0.1", "port": port, "security": "none",
                               "username": "reporter", "sender": "taskloom@example.com"})
        r = taskloom_run(env, taskloom_flow(env, alone(SEND)))
    finally:
        controller.stop()

    assert logins == [("reporter", "")], shown(r)
    assert r.code == 0 and len(got) == 1, shown(r)
