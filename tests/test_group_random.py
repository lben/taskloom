"""Stage 7a, row F1 of the stage's combinations table (docs/promises/reliable-io.yaml RL-9, RL-3, RL-4): Loops with
random items, places, modes and failures, run by the engine on the fake clock, some of them stopped part way. Whatever
happens: never more items at once than the Loop's places, never an item twice at once, a block that worked for an
item never runs for it again, no item tried more often than its mode allows; and, when not stopped, the Loop passes
on exactly the items whose last try worked, listing the others as failed. The items' work is the test block of
tests/test_group_modes.py (its journal, in the order things happened, is what is checked)."""

import tempfile
import threading
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_group_modes import journal, loop_flow, most_at_once, plan, run

MODES = ["S", "G", "T"]
OUTCOMES = ["ok", "fail", "sleep:0.01", "sleepfail:0.01"]  # (sleeps make items overlap in real time)


@st.composite
def loops(draw):
    n = draw(st.integers(1, 6))
    tries = draw(st.integers(1, 3))
    return {"n": n, "at_once": draw(st.integers(1, 3)), "mode": draw(st.sampled_from(MODES)), "tries": tries,
            "plans": {f"work/i{k}": draw(st.lists(st.sampled_from(OUTCOMES), min_size=tries, max_size=tries))
                      for k in range(1, n + 1)},
            "stop_after": draw(st.one_of(st.none(), st.integers(1, n * tries)))}


@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-4")
@settings(max_examples=25, deadline=None, database=None,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
@given(loop=loops())
def test_f1_random_loops_keep_their_places_and_never_run_an_item_twice_at_once_or_again_once_it_worked(loop):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        items = [f"i{k}" for k in range(1, loop["n"] + 1)]
        flow = loop_flow(folder, items, at_once=loop["at_once"], mode=loop["mode"], tries=loop["tries"], wait="0")
        plan(folder, loop["plans"])
        cancel, started = threading.Event(), []

        def stop_at(event):  # Stop as the stop_after-th run of the block inside starts
            if event["event"] == "block_started" and event.get("block") == "work":
                started.append(event)
                if len(started) == loop["stop_after"]:
                    cancel.set()

        ran = run(folder, flow, cancel=cancel, sinks=(stop_at,))

        entries = journal(folder)
        assert most_at_once(folder, "work/") <= loop["at_once"], entries
        allowed = loop["tries"] if loop["mode"] == "T" else 1
        going, worked, count = set(), set(), {}
        for e in entries:
            key = e["key"]
            if e["at"] == "start":
                assert key not in going, f"{key} started while it ran: {entries}"
                assert key not in worked, f"{key} ran again after it worked: {entries}"
                count[key] = count.get(key, 0) + 1
                assert count[key] <= allowed, f"{key} ran {count[key]} times: {entries}"
                going.add(key)
            else:
                going.discard(key)
                if e["outcome"] == "ok":
                    worked.add(key)
        assert not going, entries  # (every run it started ended)
        if loop["stop_after"] is not None:
            assert len(started) <= loop["stop_after"] + loop["at_once"] - 1, entries
            return
        if loop["mode"] == "S":
            return
        ran_ok = [f"i{k}" for k in range(1, loop["n"] + 1) if f"work/i{k}" in worked]
        assert ran.output("each", "results") == ran_ok
        error = ran.output("each", "error")
        assert ([e["item"] for e in error["failed"]] if error else []) == [i for i in items if i not in ran_ok]
        assert ran.status == ("success" if len(ran_ok) == len(items) else "failed")
