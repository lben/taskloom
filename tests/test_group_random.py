"""Stage 7a, row F1 of the stage's combinations table (docs/promises/reliable-io.yaml RL-9, RL-3, RL-4): Loops with
random items, places, modes and failures, run by the engine on the fake clock, some of them stopped part way. Whatever
happens: never more items at once than the Loop's places, never an item twice at once, a block that worked for an
item never runs for it again, no item tried more often than its mode allows; and, when not stopped, the Loop passes
on exactly the items whose last try worked, listing the others as failed. The items' work is the test block of
tests/test_group_modes.py (its journal, in the order things happened, is what is checked).

Stage 7b, row T2 (docs/promises/outcomes.yaml RL-14, with RL-4 and RL-9): the same with the outcomes of a failed try
(nothing done, part done, may have happened, a server's ask to wait), its error output handled or not; the work is
tests/test_outcomes_engine.py's test.outside, then its test.then."""

import re
import tempfile
import threading
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_group_modes import failed_entries, journal, loop_flow, most_at_once, plan, python, run, write_flow
from test_outcomes_engine import ITEMS_IN, items_of, outside, records, what, with_outside
from test_outcomes_engine import loop as loop_block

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


SENDING = ["ok", "nothing", "may", "wait:5", "wait:90"]  # (a send that begins sending, or is asked to wait)
STEPS = ["ok", "nothing", "part"]  # (a send that does its work in steps, as Move, Copy and Delete Files)


@st.composite
def outcome_loops(draw):
    n, tries = draw(st.integers(1, 4)), draw(st.integers(1, 3))

    def runs(choices):
        return draw(st.lists(st.sampled_from(choices), min_size=tries, max_size=tries))

    plans = {}
    for k in range(1, n + 1):
        plans[f"send/i{k}"] = runs(draw(st.sampled_from([SENDING, STEPS])))
        plans[f"second/i{k}"], plans[f"second/h-i{k}"] = runs(["ok", "fail"]), runs(["ok", "fail"])
    return {"n": n, "tries": tries, "at_once": draw(st.integers(1, 3)), "mode": draw(st.sampled_from(MODES)),
            "wait": draw(st.sampled_from([0, 30])), "handled": draw(st.booleans()), "plans": plans}


def outcome_flow(folder: Path, loop: dict) -> Path:
    """make (items i1 to i<n>) -> each (a Loop: send, which changes something outside, then second) -> its results.
    If handled, send's error output goes to h, which gives second "h-<the item>", and send's normal output goes
    nowhere (nothing after a failed block's normal output runs, so the two paths cannot meet): an item whose send
    worked is done, its result None."""
    with_outside(folder)
    blocks = {**items_of([f"i{k}" for k in range(1, loop["n"] + 1)]),
              "each": loop_block(loop["at_once"], mode=loop["mode"], tries=loop["tries"],
                                 wait=f"{loop['wait']}s" if loop["wait"] else "0", give_up="1h"),
              "send": outside("send", y=100, inside="each"),
              "second": outside("second", x=600, y=100, inside="each", kind="test.then")}
    edges = [*ITEMS_IN, "each.item -> send.input", "second.output -> each.result"]
    if loop["handled"]:
        blocks["h"] = python("output = 'h-' + item", inputs=("input", "item"), x=300, y=200, inside="each")
        edges += ["send.error -> h.input", "each.item -> h.item", "h.output -> second.input"]
    else:
        edges.append("send.output -> second.input")
    return write_flow(folder, blocks, edges)


# T2
@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-4")
@settings(max_examples=25, deadline=None, database=None,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture])
@given(loop=outcome_loops())
def test_t2_random_loops_with_outcomes_never_repeat_what_may_have_happened_nor_redo_a_done_part(loop):
    """Whatever happens: never more items at once than the Loop's places (a wait takes none); a block never runs twice
    at once for an item, nor again once it worked for it; a try that may have happened is never made again; a next try
    gets the steps the earlier ones did; in rounds a failed item waits its Wait, or the server's ask when longer, and
    has all its tries unless it worked or needs you. An item whose send may have happened, its error output going
    nowhere, needs you: its record and its entry in the failed list say so. The Loop passes on exactly the items whose
    last try worked."""
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        flow = outcome_flow(folder, loop)
        plan(folder, loop["plans"])

        ran = run(folder, flow)

        entries = [e for e in journal(folder) if e["at"] in ("start", "end")]
        allowed = loop["tries"] if loop["mode"] == "T" else 1
        going, worked, count, most, done, may_have = set(), set(), {}, 0, {}, set()
        for e in entries:
            key = e["key"]
            if e["at"] == "end":
                going.discard(key)
                if e["outcome"] == "ok":
                    worked.add(key)
                continue
            assert key not in going, f"{key} started while it ran: {entries}"
            assert key not in worked, f"{key} ran again after it worked: {entries}"
            assert key not in may_have, f"{key} ran again after a try that may have happened: {entries}"
            count[key] = count.get(key, 0) + 1
            assert count[key] <= allowed, f"{key} ran {count[key]} times: {entries}"
            going.add(key)
            most = max(most, len(going))
            if key.startswith("send/"):
                assert e["done"] == done.get(key, []), f"{key}'s run {e['run']} was given done {e['done']}: {entries}"
                if e["plan"] == "part":
                    step = {"source": f"{key}#{e['run']}", "target": f"{key}#{e['run']}.done", "step": "copied"}
                    done[key] = [*done.get(key, []), step]
                if e["plan"] == "may" and not e["done"]:  # (handled or not, it is never sent again)
                    may_have.add(key)
        assert not going, entries  # (every run it started ended)
        assert most <= loop["at_once"], entries

        passed, needs = {}, []
        for k in range(1, loop["n"] + 1):
            runs = [e for e in entries if e["key"] in (f"send/i{k}", f"second/i{k}", f"second/h-i{k}")]
            if not runs:
                continue  # (never started)
            if runs[-1]["outcome"] == "ok" and runs[-1]["key"].startswith("second/"):
                passed[k] = runs[-1]["key"].partition("/")[2]
            elif runs[-1]["outcome"] == "ok" and loop["handled"]:  # (its send worked: nothing comes after it)
                passed[k] = None
            last = [e for e in runs if e["at"] == "start"][-1]
            if not loop["handled"] and last["key"].startswith("send/") and last["plan"] == "may" and not last["done"]:
                needs.append(k)
            if loop["mode"] != "T":
                continue
            tries_had = 1
            for a, b in zip(runs, runs[1:]):  # a failure that ends the item's try, then its next try
                if a["at"] != "end" or a["outcome"] != "fail" or (a["key"].startswith("send/") and loop["handled"]):
                    continue
                tries_had += 1
                said = next(e["plan"] for e in runs if e["at"] == "start" and e["key"] == a["key"]
                            and e["run"] == a["run"])
                ask = float(said.partition(":")[2]) if said.startswith("wait:") else 0.0
                assert b["at"] == "start" and b["t"] >= a["t"] + max(loop["wait"], ask) - 0.001, (a, b, entries)
            if k not in passed and k not in needs:
                assert tries_had == loop["tries"], f"item {k} ended after {tries_had} tries: {entries}"

        kept = records(folder)
        for k in needs:
            assert kept[k - 1] is not None and kept[k - 1][1] == "needs you", (k, kept)
        told = [(e.get("block"), e.get("item"), e.get("status") or e.get("message")) for e in ran.events
                if e["event"] in ("log", "block_finished")]
        if loop["mode"] != "S":
            assert ran.output("each", "results") == [passed[k] for k in sorted(passed)], f"{entries}\n{told}"
            error = ran.output("each", "error")
            failed = failed_entries(error, "item") if error else {}
            assert sorted(failed) == [k for k in range(1, loop["n"] + 1) if k not in passed], (failed, entries)
            for k, entry in failed.items():
                if k in needs:
                    assert re.fullmatch(rf"{re.escape(what(f'send/i{k}'))} at \d\d:\d\d:\d\d",
                                        entry.get("needs_you", "")), entry
                else:
                    assert "needs_you" not in entry, entry
        assert ran.status == ("success" if len(passed) == loop["n"] else "failed"), entries
