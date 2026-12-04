"""Stage 7a: what a group's tries write in the Log and Run history (rows H1 to H3 of the stage's combinations table;
docs/promises/reliable-io.yaml RL-6), and Stop during the rounds (E1, E2; RL-8). Through the engine's run only; the
items' work is done by the test block of tests/test_group_modes.py (a run of it is noted in a journal under the key
"<block>/<what it got>"). The Log lines are the design's (notes "stage-07-design.md", "Log and Run history")."""

import datetime as dt
import re
import threading
import time
import uuid

import pytest
import yaml
from fakeclock import FakeClock
from test_group_modes import (WATCHDOG, home_of, in_background, journal, loop_flow, plan, run,
                              starts, wait_for)
from test_group_resume import ITEM_RESULTS, kept

from taskloom.history import History

TRIED_AGAIN = r"; tried again after the others, not before (\d\d:\d\d:\d\d)"


def try_lines(events: list, block: str = "each") -> list[tuple[str, str]]:
    """(level, message) of the group's Log lines about its items' tries ("[item k/n] ...")."""
    return [(e["level"], e["message"]) for e in events
            if e["event"] == "log" and e.get("block") == block and e["message"].startswith("[item ")]


def history_lines(folder, run_id: int, block: str = "each") -> list[tuple[str, str]]:
    history = History(home_of(folder).history_db)
    try:
        return [(e["level"], e["message"]) for e in history.logs(run_id)
                if e["block"] == block and e["message"].startswith("[item ")]
    finally:
        history.close()


def seconds_apart(said: str, expected: dt.datetime) -> float:
    """How far the time of day `said` (HH:MM:SS) is from `expected`'s, in seconds (across midnight too)."""
    h, m, s = map(int, said.split(":"))
    apart = (h * 3600 + m * 60 + s) - (expected.hour * 3600 + expected.minute * 60 + expected.second)
    return abs((apart + 43200) % 86400 - 43200)


@pytest.mark.invariant("RL-6")
def test_h1_each_try_is_one_log_line_and_one_run_history_entry_saying_what_next_and_when(tmp_path):
    """H1: try again after the others (3 tries, a wait of 1 minute), items 1 to 3 one at a time; item 2 fails once,
    item 3 every time. One line per try, on the Loop, the same in the Log and Run history: the item, try n of 3, why it
    failed, and what next: tried again, not before (the failure's time plus the minute), or not tried again, why."""
    clock = FakeClock()
    walls = []  # (the Loop's Log line, the run's clock's local time when it was told)
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="T")
    plan(tmp_path, {"work/i2": ["fail", "ok"], "work/i3": ["fail"] * 3})

    ran = run(tmp_path, flow, clock=clock, sinks=(lambda e: walls.append((e, clock.wall())) if (
        e["event"] == "log" and e.get("block") == "each") else None,))

    expected = [("INFO", r"\[item 1/3\] try 1 of 3 worked"),
                ("RETRY", r"\[item 2/3\] try 1 of 3 failed: .*work/i2 failed on run 1" + TRIED_AGAIN),
                ("RETRY", r"\[item 3/3\] try 1 of 3 failed: .*work/i3 failed on run 1" + TRIED_AGAIN),
                ("INFO", r"\[item 2/3\] try 2 of 3 worked"),
                ("RETRY", r"\[item 3/3\] try 2 of 3 failed: .*work/i3 failed on run 2" + TRIED_AGAIN),
                ("ERROR", r"\[item 3/3\] try 3 of 3 failed: .*work/i3 failed on run 3; not tried again: "
                          r"it had its 3 tries")]
    lines = try_lines(ran.events)
    assert [level for level, _ in lines] == [level for level, _ in expected], lines
    for (_, message), (_, pattern) in zip(lines, expected):
        assert re.fullmatch(pattern, message), (message, pattern)
    told = {e["message"]: wall for e, wall in walls}
    for _, message in lines:
        if "not before" in message:
            said = re.search(TRIED_AGAIN + "$", message).group(1)
            assert seconds_apart(said, told[message] + dt.timedelta(minutes=1)) <= 2, (message, told[message])
    assert history_lines(tmp_path, ran.run_id) == lines


@pytest.mark.invariant("RL-6")
@pytest.mark.parametrize("mode, next_", [("G", "the others go on"), (None, "no new item starts")],
                         ids=["go on with the others", "stop (the default)"])
def test_h1_go_on_and_stop_say_what_happens_to_the_others(tmp_path, mode, next_):
    """H1 in G and S: item 2 of 3 fails; one line says so, and what the others do."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode=mode)
    plan(tmp_path, {"work/i2": ["fail"]})

    ran = run(tmp_path, flow)

    said = [m for _, m in try_lines(ran.events) if m.startswith("[item 2/3]")]
    assert len(said) == 1 and re.fullmatch(r"\[item 2/3\] failed: .*work/i2 failed on run 1; " + next_, said[0]), said
    assert [m for _, m in history_lines(tmp_path, ran.run_id) if m.startswith("[item 2/3]")] == said


@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-7")
def test_h1_the_give_up_time_is_said_once_with_the_items_still_failing(tmp_path):
    """H1, the give-up time: items 1 and 2 fail; a wait of 2 hours, give up after 1 hour: at the give-up time (an hour
    after round 1 ended) one line says so, with the items still failing."""
    clock = FakeClock()
    began = clock.wall()
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="T", wait="2h", give_up="1h")
    plan(tmp_path, {"work/i1": ["fail"] * 3, "work/i2": ["fail"] * 3})

    ran = run(tmp_path, flow, clock=clock)

    gave_up = [e for e in ran.events if e["event"] == "log" and e.get("block") == "each"
               and e["message"].startswith("gave up")]
    assert len(gave_up) == 1, [e["message"] for e in ran.events if e["event"] == "log"]
    found = re.fullmatch(r"gave up at (\d\d:\d\d:\d\d) \(Give up after 1 hour\): no new try starts; "
                         r"items 1 and 2 still failing", gave_up[0]["message"])
    assert found, gave_up[0]["message"]
    assert seconds_apart(found.group(1), began + dt.timedelta(hours=1)) <= 5, (found.group(1), began)
    assert starts(tmp_path) == ["work/i1", "work/i2"]


@pytest.mark.invariant("RL-6")
def test_h2_a_wait_writes_nothing(tmp_path):
    """H2, on the real clock: a wait of 3 seconds between item 1's failure and its next try writes no Log line; the
    Loop writes one line for each try only."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="3s")
    plan(tmp_path, {"work/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow, clock=None)

    lines = try_lines(ran.events)
    assert [level for level, _ in lines] == ["RETRY", "INFO"], lines
    logs = [e for e in ran.events if e["event"] == "log"]
    between = logs[logs.index(next(e for e in logs if e["message"] == lines[0][1])) + 1:
                   logs.index(next(e for e in logs if e["message"] == lines[1][1]))]
    assert between == [], [e["message"] for e in between]
    entries = journal(tmp_path)
    assert entries[2]["real"] - entries[1]["real"] >= 3 - 0.05  # (it did wait)


@pytest.mark.invariant("RL-6")
def test_h3_a_secrets_value_in_a_failures_text_shows_as_stars_in_the_log_and_run_history(tmp_path):
    """H3 (CR-5): the failing block's setting holds a credential (from the tests' credential store, not the real
    one), so its error text holds its value: the Loop's try lines show *** instead, in the Log and in Run history, and
    the value is nowhere in what the run told."""
    secret = f"pw-{uuid.uuid4().hex}"
    home_of(tmp_path).set_secret("test.password", secret)
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="0")
    spec = yaml.safe_load(flow.read_text(encoding="utf-8"))
    spec["blocks"]["work"]["config"]["note"] = "{{secret:test.password}}"
    flow.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    plan(tmp_path, {"work/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    lines = try_lines(ran.events)
    assert len(lines) == 2 and "failed on run 1 for ***" in lines[0][1], lines
    history = History(home_of(tmp_path).history_db)
    try:
        logs = history.logs(ran.run_id)
    finally:
        history.close()
    assert secret not in repr(ran.events) and secret not in repr(logs)
    assert [m for _, m in history_lines(tmp_path, ran.run_id)] == [m for _, m in lines]


# --- E: Stop ------------------------------------------------------------------------------------------------------------

def stopped_within(tmp_path, flow, when, seconds: float = 2.0, **kw):
    """Run `flow` on the real clock; Stop it once `when(events)` is true; it must end within `seconds` of the Stop,
    as stopped. The run."""
    cancel, events = threading.Event(), []
    thread, out = in_background(tmp_path, flow, clock=None, cancel=cancel, sinks=(events.append,), **kw)
    try:
        wait_for(lambda: when(list(events)), "the moment to stop it", ran=out)
        time.sleep(0.3)
    finally:
        stopped = time.monotonic()
        cancel.set()
        thread.join(WATCHDOG)
    took = time.monotonic() - stopped
    ran = out[0]
    assert not isinstance(ran, BaseException), ran
    assert took <= seconds, f"the run ended {took:.2f} s after Stop"
    assert ran.status == "cancelled", ran.status
    return ran


@pytest.mark.invariant("RL-8")
def test_e1_stop_during_the_wait_between_rounds_ends_the_run_at_once(tmp_path):
    """E1: Stop while the Loop waits an hour before its next round."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="1h")
    plan(tmp_path, {"work/i1": ["fail"]})

    stopped_within(tmp_path, flow, lambda events: any(e["event"] == "log" and e.get("block") == "each"
                                                      and e.get("level") == "RETRY" for e in events))

    assert starts(tmp_path) == ["work/i1"]


@pytest.mark.invariant("RL-8")
def test_e1_stop_during_a_retry_round_ends_the_run_at_once(tmp_path):
    """E1: Stop while item 1's second try runs."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="0")
    plan(tmp_path, {"work/i1": ["fail", "hold"]})

    stopped_within(tmp_path, flow, lambda events: starts(tmp_path) == ["work/i1", "work/i1"])

    assert [e["outcome"] for e in journal(tmp_path) if e["at"] == "end"] == ["fail", "cancelled"]


@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-10")
def test_e1_stop_during_a_blocks_own_retry_wait_inside_an_item_ends_the_run_at_once(tmp_path):
    """E1: Stop while the block inside the item waits an hour for its own Retry's next attempt."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", retry={"policy": "fixed", "delay": "1h", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail"]})

    stopped_within(tmp_path, flow, lambda events: any(e["event"] == "log" and e.get("block") == "work"
                                                      and e.get("level") == "RETRY" for e in events))

    assert starts(tmp_path) == ["work/i1"]


@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-17")
def test_e2_stopped_items_are_shown_as_stopped_and_the_ones_not_started_as_not_run(tmp_path):
    """E2: 2 items at once, 4 items, each held; Stop while items 1 and 2 run: one line says items 1 and 2 stopped and
    3 and 4 not run; the Loop's kept record of each item says "stopped" for 1 and 2, nothing for 3 and 4."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3", "i4"], at_once=2)
    plan(tmp_path, {f"work/i{k}": ["hold"] for k in range(1, 5)})

    ran = stopped_within(tmp_path, flow, lambda events: sorted(starts(tmp_path)) == ["work/i1", "work/i2"])

    said = [e["message"] for e in ran.events if e["event"] == "log" and e.get("block") == "each"
            and e["message"].startswith("stopped")]
    assert said == ["stopped: items 1 and 2 stopped; 3 and 4 not run"], said
    records = kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]
    assert [None if r is None else r[1] for r in records] == ["stopped", "stopped", None, None], records

