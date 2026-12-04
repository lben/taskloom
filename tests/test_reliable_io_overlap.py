"""Stage 7, row L2 of the combinations table: a flow's scheduled time comes while a run of it is still going only
because a Loop item failed and waits to be tried again (docs/promises/reliable-io.yaml RL-3). That run is going, so the
flow's Overlap decides, as for any run going (docs/promises/scheduler.yaml SCH-11): Skip skips the time and tells you,
Queue holds it until the run, its try again included, has ended, then starts it, Allow starts it alongside.

The harness is tests/test_scheduler_manual_runs.py's: the run is a real `taskloom run` you started from a terminal;
the scheduled time comes in the service's checks on a chosen clock, each scheduled run's process stood in for
(FakeRuns). The Loop's item is an API Request GET to a port on this computer nobody listens on: the connection is
refused before anything is sent, so the item is tried again after the others, once its wait is over."""

import contextlib
import re
import sqlite3
import time
from pathlib import Path

import pytest
import yaml

from tests import test_scheduler_manual_runs
from tests.test_api_request import closed_port
from tests.test_error_kinds import PROXY_VARIABLES, T_MODE
from tests.test_scheduler_manual_runs import SECONDS, about, checks_around, one_off, runs_of, soon, started_by_hand
from tests.test_scheduler_new_promises import begins, drain, schedule, utc, wait_until

fake_runs, your_runs = test_scheduler_manual_runs.fake_runs, test_scheduler_manual_runs.your_runs  # (its fixtures)

WAIT = 30  # seconds the failed item waits before its next try: the service's checks around T all come within them
FIRST_FAILED = re.compile(r"\btry 1 of 2 failed\b.*\btried again after the others\b")
SECOND_TRY = re.compile(r"\btry 2 of 2\b")


def flow_text(schedule_config: dict, overlap: str, port: int) -> str:
    """A flow as the editor saves it, with no parameters: its Schedule block s1 (`schedule_config`) starts a Loop of
    one item, set to try it again after the others (2 tries, WAIT seconds apart), whose item is an API Request GET to
    127.0.0.1:`port`, where nobody listens; its Overlap is `overlap`."""
    return yaml.safe_dump({
        "overlap": overlap,
        "blocks": {"s1": {"type": "trigger.schedule", "config": schedule_config},
                   "make": {"type": "logic.python",
                            "config": {"inputs": [], "outputs": ["output"], "code": "output = ['orders']"}},
                   "each": {"type": "logic.loop", "config": {"at_the_same_time": 1, "if_one_fails": T_MODE, "tries": 2,
                                                             "wait": f"{WAIT}s", "give_up_after": "1h"}},
                   "call": {"type": "servers.api_request", "inside": "each",
                            "config": {"method": "GET", "url": f"http://127.0.0.1:{port}/orders"}}},
        "edges": ["s1.start -> make.after", "make.output -> each.items", "each.item -> call.after"]}, sort_keys=False)


def log_of(home: Path, flow: str) -> list[str]:
    """The Log of the first run of `flow` (the one you started), as Run history shows it, line by line."""
    with contextlib.closing(sqlite3.connect(home / "history.db", timeout=30)) as db:
        rows = db.execute("SELECT message FROM logs WHERE run_id=(SELECT MIN(id) FROM runs WHERE flow=?) "
                          "ORDER BY rowid", (flow,)).fetchall()
    return [message for (message,) in rows]


def says(log: list[str], pattern: re.Pattern) -> bool:
    return any(pattern.search(line) for line in log)


@pytest.mark.invariant("SCH-11")
@pytest.mark.invariant("RL-3")
@pytest.mark.parametrize("overlap", ["skip", "queue", "allow"])
def test_l2_a_scheduled_time_that_comes_while_your_run_waits_to_try_an_item_again_follows_its_overlap(
        env, fake_runs, your_runs, overlap):
    """L2: you started nightly from a terminal; its Loop's item failed (the server refused the connection), and the
    run waits WAIT seconds to try it again when nightly's scheduled one-off time T comes. Overlap Skip: no scheduled
    run starts, and you are told T was skipped as a run of nightly is going. Queue: T waits while your run waits and
    tries the item again, and starts once your run has ended. Allow: T starts alongside your run."""
    env.env = {k: v for k, v in env.env.items() if k.lower() not in PROXY_VARIABLES}  # (straight to 127.0.0.1)
    due = soon()
    path = schedule(env.home, env.root, {"nightly": flow_text(one_off(due), overlap, closed_port())})["nightly"]
    began = time.monotonic()
    mine = started_by_hand(env, path)
    wait_until(lambda: says(log_of(env.home, "nightly"), FIRST_FAILED) or mine.poll() is not None, 60)
    told = []
    service = fake_runs.service(env.home, lambda title, message: told.append(f"{title}: {message}"))
    checks_around(service, fake_runs, due)
    checked_by = time.monotonic() - began
    log_then = log_of(env.home, "nightly")
    while_yours_waited = begins(fake_runs.of("nightly"))
    yours_going = mine.poll() is None
    if overlap == "queue":
        mine.wait(timeout=WAIT + 60)
        log_at_end, ((ended_as, _, _),) = log_of(env.home, "nightly"), runs_of(env.home, "nightly")
        drain(service, due + 10 * SECONDS, fake_runs)

    assert says(log_then, FIRST_FAILED) and not says(log_then, SECOND_TRY), (
        f"not arranged: as T came, the Log of your run did not say that its item's first try failed and that it is "
        f"tried again after the others (and no more): {log_then}")
    assert yours_going and checked_by < WAIT - 1, (
        f"not arranged: your run was not waiting to try its item again while the service checked around T: its "
        f"process {'was going' if yours_going else 'had ended'}; the checks were over {checked_by:.1f} s after it "
        f"began, and its item's next try was due {WAIT} s after its first try failed")
    if overlap == "allow":
        assert while_yours_waited == utc([due]), (
            f"Overlap Allow: T ({due:%H:%M:%S}) did not start alongside your run, which was waiting to try its item "
            f"again: runs began for {while_yours_waited}; told: {told}")
        return
    assert while_yours_waited == [], (
        f"Overlap {overlap}: a scheduled run of nightly began for {while_yours_waited} while the run you started was "
        f"waiting to try its item again; told: {told}")
    if overlap == "skip":
        skipped = [t for t in about(told, "nightly") if re.search(r"skip", t, re.IGNORECASE)
                   and re.search(r"\bgoing\b|\brunning\b", t, re.IGNORECASE)]
        assert skipped, f"not told that T was skipped as a run of nightly is going: {told}"
    else:
        assert says(log_at_end, SECOND_TRY) and ended_as != "running", (
            f"not arranged: your run did not end after trying its item again (it is {ended_as}): {log_at_end}")
        assert begins(fake_runs.of("nightly")) == utc([due]), (
            f"Overlap Queue: once your run had tried its item again and ended, T ({due:%H:%M:%S}) did not start: runs "
            f"began for {begins(fake_runs.of('nightly'))}; told: {told}")
