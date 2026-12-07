"""Stage 7b: what happens after a failed try, by how far it got (docs/promises/outcomes.yaml RL-14 to RL-16; rows P3-P6,
P9-P14, Q1, Q3 and S1-S7 of the stage's combinations table). Through the engine's run (engine.run_flow) only, mostly on
the fake clock of tests/fakeclock.py, whose time moves only when something waits.

A try that may already have done its work and is not marked safe to repeat is never done again by itself: its item (or
its block, outside a group) "needs you", which the Log says in the block's words and with the time it began sending.
A block marked safe to repeat is tried again like one that did nothing. A worked block that changed something outside,
and a handled "may have happened", stay as they are when a later block of the item is tried again. API Request waits
what the server asks (Retry-After), never past the give-up time, its own Retry never more than an hour; 429 and 503
on POST, PUT, PATCH and DELETE did nothing, their other 500-599 answers may have happened.

The work that changes something outside is done by a test block of these tests (test.outside, written into the Taskloom
home's blocks folder beside tests/test_group_modes.py's test.step, and noting in the same journal.jsonl). Its plan, per
key "<name>/<what it got>" and run, is one of: "ok"; "nothing" (fails before it began sending); "part" (records one
done step, ctx.did, then fails); "may" (began sending, ctx.began_sending, then fails); "wait:<s>" (fails, marked
nothing done with the server's ask of s seconds); "never" (began sending, then fails as can never work); "take:<s>"
(takes s seconds of the run's clock, then works); "takemay:<s>" (takes s seconds, then as "may"). What it began
sending is "<name> for <what it got> may already have been sent". test.then is a plain block (it changes nothing
outside) whose input takes the first of several connections; its plan per key is "ok" or "fail".

What the tests take as given (notes "stage-07b-design.md", shared with the implementers): the flow key
safe_to_repeat; the Log lines "needs you: <what> at 09:02:13" (on a block outside a group, and on an item:
"[item 3/5] needs you: ...; no new item starts", "...; the others go on", "[item 3/5] try 1 of 3 needs you: ...; not
tried again"); "may have happened: <what> at 09:02:13; it is marked safe to repeat, so it may be tried again"; the
status "needs you" of a block, a group and an item's record; "needs_you" in an entry of a group's failed list; the
reasons "the server asked to wait 90 minutes, which falls after the give-up time" and "the server asked to wait 2
hours, more than the 1 hour a block's own Retry waits"; the words of what may have happened for Send Email and API
Request."""

import datetime as dt
import os
import re
import socket
import textwrap
import threading
import time
from contextlib import contextmanager
from email.utils import formatdate

import fakeclock
import pytest
from test_group_log import try_lines
from test_group_modes import (LOOP, MANUAL, WATCHDOG, block_statuses, failed_entries, home_of, in_background, journal,
                              plan, python, rounds, run, runs_of, starts, step, wait_for, write_flow)
from test_group_resume import ITEM_RESULTS, kept

from tests.test_api_request import json_answer, serving

PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy"}
AT = r"(\d\d:\d\d:\d\d)"
RETRY3 = {"policy": "fixed", "delay": 0, "max_attempts": 3}  # the block's own Retry: 3 attempts, at once
NEVER_WHY = "the test says it can never work"
NOT_BY_OWN_RETRY = "the server asked to wait 2 hours, more than the 1 hour a block's own Retry waits"
AFTER_GIVE_UP = "the server asked to wait 90 minutes, which falls after the give-up time"

OUTSIDE_BLOCKS = '''
import datetime as dt
import json
import threading
from pathlib import Path

from taskloom import Block, failkind, fields, ports
from taskloom.engine import Failed

FOLDER = Path(__FOLDER__)
LOCK = threading.Lock()


def clocks():
    """(the fake clock's time or None, the run's time of day)"""
    try:
        import fakeclock
    except ImportError:
        fake = None
    else:
        fake = fakeclock.current()
    return (None, dt.datetime.now()) if fake is None else (fake.now(), fake.wall())


def note(entry):
    with open(FOLDER / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\\n")


def begin(key):
    """This run's number and what its plan says it does."""
    with LOCK:
        journal = FOLDER / "journal.jsonl"
        seen = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()] \\
            if journal.exists() else []
        run = 1 + sum(1 for e in seen if e["key"] == key and e["at"] == "start")
        plans = FOLDER / "plan.json"
        steps = json.loads(plans.read_text(encoding="utf-8")).get(key, []) if plans.exists() else []
        return run, steps[run - 1] if run <= len(steps) else "ok"


class Outside(Block):
    type_id = "test.outside"
    title = "Outside"
    description = "A test block that changes something outside, as its plan says."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {"name": fields.Text(default="send")}

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx, input=None):
        key = f"{self.config.name}/{input}"
        run, what = begin(key)
        with LOCK:
            note({"at": "start", "key": key, "run": run, "plan": what, "attempt": ctx.attempt, "t": clocks()[0],
                  "done": getattr(ctx, "done", [])})
        kind, _, arg = what.partition(":")
        outcome = "fail"
        try:
            if kind in ("take", "takemay"):
                ctx.wait(float(arg))
            if kind in ("may", "takemay", "never"):
                before = clocks()[1]
                ctx.began_sending(f"{self.config.name} for {input} may already have been sent")
                note({"at": "sending", "key": key, "run": run, "from": before.isoformat(),
                      "to": clocks()[1].isoformat()})
            if kind == "part":
                ctx.did({"source": f"{key}#{run}", "target": f"{key}#{run}.done", "step": "copied"})
            if kind == "never":
                raise failkind.mark(Failed(f"{key} can never work (run {run})", got=input), failkind.NEVER,
                                    "the test says it can never work")
            if kind == "wait":
                raise failkind.mark(Failed(f"{key} was asked to wait {arg} s on run {run}", got=input),
                                    failkind.LATER, outcome=failkind.NOTHING_DONE, wait=float(arg))
            if kind in ("nothing", "part", "may", "takemay"):
                raise Failed(f"{key} failed on run {run} ({kind})", got=input)
            outcome = "ok"
        finally:
            with LOCK:
                note({"at": "end", "key": key, "run": run, "outcome": outcome, "t": clocks()[0]})
        return {"output": input}


class Then(Block):
    type_id = "test.then"
    title = "Then"
    description = "A test block that changes nothing outside; its input takes the first connection that delivers."
    inputs = {"input": ports.Any(required=False, any_of=True)}
    outputs = {"output": ports.Any()}
    config = {"name": fields.Text(default="then")}

    def run(self, ctx, input=None):
        if isinstance(input, list):  # (several connections: what the one that delivered gave)
            input = input[0]
        key = f"{self.config.name}/{input}"
        run, what = begin(key)
        with LOCK:
            note({"at": "start", "key": key, "run": run, "plan": what, "attempt": ctx.attempt, "t": clocks()[0]})
        outcome = "fail"
        try:
            if what == "fail":
                raise RuntimeError(f"{key} failed on run {run}")
            outcome = "ok"
        finally:
            with LOCK:
                note({"at": "end", "key": key, "run": run, "outcome": outcome, "t": clocks()[0]})
        return {"output": input}
'''


# --- the test blocks, flows and runs -------------------------------------------------------------------------------

def with_outside(folder):
    """The test's home (tests/test_group_modes.py's), with test.outside and test.then in its blocks folder too."""
    home = home_of(folder)
    path = home.blocks_dir / "outside.py"
    if not path.exists():
        path.write_text(textwrap.dedent(OUTSIDE_BLOCKS).replace("__FOLDER__", repr(str(folder))), encoding="utf-8")
    return home


def run_outside(folder, flow, **kw):
    with_outside(folder)
    return run(folder, flow, **kw)


def outside(name: str, x=0, y=0, inside=None, retry=None, safe=None, kind="test.outside") -> dict:
    spec = {"type": kind, "config": {"name": name}, "ui": {"x": x, "y": y}}
    if inside:
        spec["inside"] = inside
    if retry:
        spec["retry"] = retry
    if safe is not None:
        spec["safe_to_repeat"] = safe
    return spec


def loop(at_once=1, **settings) -> dict:
    return {"type": LOOP, "config": {"at_the_same_time": at_once, **rounds(**settings)}, "ui": {"x": -300, "y": 0}}


def items_of(names) -> dict:
    """The start, then make, giving the list `names` (a Loop's items) or, given a text, that text."""
    value = names if isinstance(names, str) else list(names)
    return {"manual": MANUAL, "make": python(f"output = {value!r}", inputs=(), x=-600)}


ITEMS_IN = ["manual.start -> make.after", "make.output -> each.items"]


def what(key: str) -> str:
    """The words test.outside began sending with, for its run of `key`."""
    name, _, value = key.partition("/")
    return f"{name} for {value} may already have been sent"


def messages(ran, block=None, level=None) -> list[str]:
    return [e["message"] for e in ran.events if e["event"] == "log" and (block is None or e.get("block") == block)
            and (level is None or e.get("level") == level)]


def finished(ran, block: str, item: str | None = None) -> list[str]:
    """The statuses block_finished told for `block` (in `item`, e.g. "[item 2/3]"), in order."""
    return [e["status"] for e in ran.events if e["event"] == "block_finished" and e.get("block") == block
            and (item is None or e.get("item") == item)]


def matching(pattern: str, lines) -> list:
    return [line for line in lines if re.fullmatch(pattern, line if isinstance(line, str) else line[1], re.S)]


def records(folder, block="each") -> list:
    return (kept(folder, f"{block}/outputs.pickle") or {}).get(ITEM_RESULTS) or []


def sent_between(folder, key: str, run_number=1) -> set[str]:
    """The times of day (HH:MM:SS) from just before to just after test.outside's run of `key` began sending."""
    entry = next(e for e in journal(folder) if e["at"] == "sending" and e["key"] == key and e["run"] == run_number)
    first, last = (dt.datetime.fromisoformat(entry[k]).replace(microsecond=0) for k in ("from", "to"))
    return {f"{first + dt.timedelta(seconds=s):%H:%M:%S}" for s in range(int((last - first).total_seconds()) + 1)}


# --- P3 to P14: may have happened, needs you, safe to repeat ---------------------------------------------------------

@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p3_a_try_that_may_have_happened_is_not_tried_again_by_its_retry_nor_in_rounds_and_its_item_needs_you(
        tmp_path):
    """P3: the block (its own Retry: 3 attempts) is inside a Loop that tries a failed item again after the others (3
    tries, no wait). Its first try began sending, then failed, its error output going nowhere: neither its own Retry nor
    the rounds try it again, and its item needs you: the Loop's line says what may have happened and when, its record
    and its entry in the failed list say "needs you"."""
    flow = write_flow(tmp_path, {**items_of(["i1"]), "each": loop(**{"mode": "T", "tries": 3, "wait": "0"}),
                                 "send": outside("send", inside="each", retry=RETRY3, y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i1": ["may", "ok", "ok"]})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    assert matching(rf"\[item 1/1\] try 1 of 3 needs you: {re.escape(what('send/i1'))} at {AT}; not tried again",
                    lines), lines
    assert starts(tmp_path) == ["send/i1"]
    assert [r[1] for r in records(tmp_path)] == ["needs you"], records(tmp_path)
    entry = failed_entries(ran.output("each", "error"), "item")[1]
    assert re.fullmatch(rf"{re.escape(what('send/i1'))} at {AT}", entry.get("needs_you", "")), entry
    assert finished(ran, "send", "[item 1/1]") == ["needs you"] and finished(ran, "each") == ["needs you"]
    assert ran.status == "failed"


@pytest.mark.invariant("RL-14")
def test_p4_a_handled_send_that_may_have_happened_is_not_sent_again_when_a_later_block_of_its_item_fails(tmp_path):
    """P4 (the reviewer's case): send's error output goes to h, and h to b. send's try may have happened; b fails, so
    the item is tried again after the others: from b, with what h gave; send is not sent again (7a: send/a, b/a,
    send/a, b/a)."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
                                 "send": outside("send", inside="each", y=100),
                                 "h": python("output = 'a'", x=300, y=100, inside="each"),
                                 "b": step("b", x=600, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> send.input", "send.error -> h.input", "h.output -> b.input",
                       "b.output -> each.result"])
    plan(tmp_path, {"send/a": ["may", "may"], "b/a": ["fail", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert starts(tmp_path) == ["send/a", "b/a", "b/a"]
    assert ran.status == "success" and ran.output("each", "results") == ["a"]
    assert "needs you" not in finished(ran, "send"), finished(ran, "send")  # (handled: it shows failed)


@pytest.mark.invariant("RL-14")
def test_p5_a_send_that_worked_after_a_handled_failure_is_not_run_again_when_a_later_block_fails(tmp_path):
    """P5: A fails, handled by H; send (changes something outside) works on what H gave; C fails, so the item is tried
    again after the others: A and H run again, C too; send, which worked, does not (its result is reused)."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
                                 "A": step("A", inside="each", y=100),
                                 "H": python("output = 'h'", x=300, y=100, inside="each"),
                                 "send": outside("send", x=600, y=100, inside="each"),
                                 "C": step("C", x=900, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> A.input", "A.error -> H.input", "H.output -> send.input",
                       "send.output -> C.input", "C.output -> each.result"])
    plan(tmp_path, {"A/a": ["fail", "fail"], "C/h": ["fail", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert runs_of(tmp_path, "send/h") == 1, starts(tmp_path)
    assert starts(tmp_path) == ["A/a", "send/h", "C/h", "A/a", "C/h"]
    assert ran.status == "success" and ran.output("each", "results") == ["h"]


@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("by", ["its own Retry", "the rounds"])
def test_p6_a_block_marked_safe_to_repeat_is_tried_again_after_a_try_that_may_have_happened_and_the_log_says_why(
        tmp_path, by):
    """P6: send is marked safe to repeat; its first try began sending, then failed. It is tried again (by its own Retry,
    2 attempts, outside any group; or by a Loop trying the item again after the others), works, and the Log said the
    first try may have happened and why it is tried again all the same. (Today the flow key safe_to_repeat is
    refused as the flow loads.)"""
    if by == "its own Retry":
        flow = write_flow(tmp_path, {**items_of("r"), "send": outside(
            "send", safe=True, retry={"policy": "fixed", "delay": 0, "max_attempts": 2})},
            ["manual.start -> make.after", "make.output -> send.input"])
        plan(tmp_path, {"send/r": ["may", "ok"]})
    else:
        flow = write_flow(tmp_path, {**items_of(["r"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
                                     "send": outside("send", inside="each", safe=True, y=100)},
                          [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
        plan(tmp_path, {"send/r": ["may", "ok"]})

    ran = run_outside(tmp_path, flow)

    said = [m for m in messages(ran) if re.search(
        rf"may have happened: {re.escape(what('send/r'))} at {AT}; it is marked safe to repeat, so it may be tried "
        r"again$", m)]
    assert said, messages(ran)
    assert starts(tmp_path) == ["send/r", "send/r"]
    assert ran.status == "success"


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-5")
def test_p9_a_try_that_can_never_work_is_never_tried_again_even_on_a_block_marked_safe_to_repeat(tmp_path):
    """P9: send is marked safe to repeat, with its own Retry (3 attempts) inside a Loop trying again after the others
    (3 tries); its try began sending, then failed in a way that can never work: no other attempt, no other round; the
    Log says why, and nothing needs you. (Today the flow key safe_to_repeat is refused as the flow loads.)"""
    flow = write_flow(tmp_path, {**items_of(["i1"]), "each": loop(**{"mode": "T", "tries": 3, "wait": "0"}),
                                 "send": outside("send", inside="each", retry=RETRY3, safe=True, y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i1": ["never", "ok", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert starts(tmp_path) == ["send/i1"]
    lines = try_lines(ran.events)
    assert matching(rf"\[item 1/1\] try 1 of 3 failed: .*; not tried again: {NEVER_WHY}", lines), lines
    assert not [m for m in messages(ran) if "needs you" in m], messages(ran)
    assert ran.status == "failed"


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p10_in_stop_an_item_that_needs_you_stops_the_loop_and_the_items_not_started_are_not_run(tmp_path):
    """P10: a Loop set to stop, items i1 to i3 one at a time; item 2's send may have happened. No new item starts; the
    Loop's line says item 2 needs you, and its error says so and that 1 item was not run."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2", "i3"]), "each": loop(mode="S"),
                                 "send": outside("send", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i2": ["may"]})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    assert matching(rf"\[item 2/3\] needs you: {re.escape(what('send/i2'))} at {AT}; no new item starts", lines), lines
    assert starts(tmp_path) == ["send/i1", "send/i2"]
    error = (ran.output("each", "error") or {}).get("error", "")
    assert re.fullmatch(rf"1 of 3 items failed: item 2 \(.*; needs you: {re.escape(what('send/i2'))} at {AT}\); "
                        r"1 not run", error, re.S), error
    assert ran.status == "failed"


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p11_in_go_on_the_item_that_needs_you_goes_to_the_error_output_with_what_and_when_and_the_others_go_on(
        tmp_path):
    """P11: a Loop set to go on with the others (its error output handled), items i1 to i3 one at a time; item 2's send
    may have happened. Items 1 and 3 go on and are passed on; item 2's entry in the failed list says what may have
    happened and when, as its line in the Log does; its record says "needs you"."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2", "i3"]), "each": loop(mode="G"),
                                 "send": outside("send", inside="each", y=100),
                                 "handler": python("output = input", x=600, y=300)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result",
                       "each.error -> handler.input"])
    plan(tmp_path, {"send/i2": ["may"]})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    said = matching(rf"\[item 2/3\] needs you: {re.escape(what('send/i2'))} at {AT}; the others go on", lines)
    assert said, lines
    entry = failed_entries(ran.output("each", "error"), "item")[2]
    at = re.search(AT + "; the others go on$", said[0][1]).group(1)
    assert entry.get("needs_you") == f"{what('send/i2')} at {at}", entry
    assert starts(tmp_path) == ["send/i1", "send/i2", "send/i3"]
    assert ran.output("each", "results") == ["i1", "i3"]
    assert [r[1] for r in records(tmp_path)] == ["success", "needs you", "success"], records(tmp_path)


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p12_in_try_again_the_item_that_needs_you_gets_no_new_round_and_is_reported_needs_you_not_given_up(tmp_path):
    """P12: try again after the others (5 tries, a wait of 2 hours, give up after 1 hour), items i1 and i2, each work
    then send. Item 1's send may have happened; item 2's work fails, and its next try would come after the give-up
    time (as in tests/test_group_log.py's H1). Item 1 gets no new round and ends "needs you": its record and its entry
    in the failed list say so, and neither a line of its own nor the give-up line reports it given up."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2"]),
                                 "each": loop(**{"mode": "T", "tries": 5, "wait": "2h", "give_up": "1h"}),
                                 "work": step("work", inside="each", y=100),
                                 "send": outside("send", x=300, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> work.input", "work.output -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i1": ["may", "ok"], "work/i2": ["fail"] * 5})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    assert matching(rf"\[item 1/2\] try 1 of 5 needs you: {re.escape(what('send/i1'))} at {AT}; not tried again",
                    lines), lines
    assert runs_of(tmp_path, "send/i1") == 1 and runs_of(tmp_path, "work/i2") == 1, starts(tmp_path)
    named = [re.findall(r"\d+", re.search(r"items? (.*) still failing$", m).group(1))
             for m in messages(ran, "each") if m.startswith("gave up at ")]
    assert not [n for n in named if "1" in n], messages(ran, "each")
    assert not [m for _, m in lines if m.startswith("[item 1/2]") and "give-up" in m], lines
    assert [r[1] for r in records(tmp_path)][0] == "needs you", records(tmp_path)
    entries = failed_entries(ran.output("each", "error"), "item")
    assert re.fullmatch(rf"{re.escape(what('send/i1'))} at {AT}", entries[1].get("needs_you", "")), entries
    assert "needs_you" not in entries[2], entries
    assert ran.status == "failed"


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p13_a_block_outside_any_group_whose_try_may_have_happened_shows_needs_you_and_the_run_fails(tmp_path):
    """P13: send, on its own after the start, began sending and failed, its error output going nowhere: the block ends
    "needs you" (its event and its Run history row), the Log says so once, and the run fails."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["may"]})

    ran = run_outside(tmp_path, flow)

    assert finished(ran, "send") == ["needs you"], finished(ran, "send")
    assert block_statuses(tmp_path, ran.run_id)["send"] == "needs you"
    said = matching(rf"needs you: {re.escape(what('send/r'))} at {AT}", messages(ran, "send", "ERROR"))
    assert len(said) == 1, messages(ran, "send")
    assert ran.status == "failed"


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_p14_an_inner_item_that_needs_you_makes_the_outer_item_need_you_and_the_outer_loop_does_not_try_it_again(
        tmp_path):
    """P14: an outer Loop over x and y (try again after the others, 2 tries, no wait), each item making two items for an
    inner Loop (the same), whose send may have happened for x2. x2 is never sent again, by neither Loop; the outer
    item x needs you (its line and its record); y works."""
    flow = write_flow(tmp_path, {
        **items_of(["x", "y"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
        "parts": python("output = [input + '1', input + '2']", x=0, y=100, inside="each"),
        "inner": {**loop(**{"mode": "T", "tries": 2, "wait": "0"}), "inside": "each", "ui": {"x": 300, "y": 100}},
        "send": outside("send", x=600, y=200, inside="inner"),
    }, [*ITEMS_IN, "each.item -> parts.input", "parts.output -> inner.items", "inner.item -> send.input",
        "send.output -> inner.result", "inner.results -> each.result"])
    plan(tmp_path, {"send/x2": ["may", "ok", "ok", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert runs_of(tmp_path, "send/x2") == 1, starts(tmp_path)
    lines = try_lines(ran.events)
    assert matching(rf"\[item 1/2\] try 1 of 2 needs you: .*{re.escape(what('send/x2'))} at {AT}.*; not tried again",
                    lines), lines
    assert [r[1] for r in records(tmp_path)] == ["needs you", "success"], records(tmp_path)
    assert sorted(starts(tmp_path)) == ["send/x1", "send/x2", "send/y1", "send/y2"]
    assert ran.status == "failed"


# --- Q1, Q3: the Log line ----------------------------------------------------------------------------------------------

@contextmanager
def mail_server_dropping_after_the_message():
    """An SMTP server on this computer that takes the whole message, then drops the connection before its answer: the
    message may have gone out. Yields (its port, {"messages": how many it took})."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    seen = {"messages": 0}

    def talk(conn: socket.socket):
        lines = conn.makefile("rb")
        try:
            conn.sendall(b"220 stub ESMTP\r\n")
            while line := lines.readline():
                verb = line[:4].upper()
                if verb == b"EHLO":
                    conn.sendall(b"250-stub\r\n250 8BITMIME\r\n")
                elif verb == b"DATA":
                    conn.sendall(b"354 go on\r\n")
                    while lines.readline() not in (b".\r\n", b".\n", b""):
                        pass
                    seen["messages"] += 1
                    return  # (no answer to the message)
                elif verb == b"QUIT":
                    conn.sendall(b"221 bye\r\n")
                    return
                else:
                    conn.sendall(b"250 OK\r\n")
        except OSError:
            pass
        finally:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            lines.close()
            conn.close()

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=talk, args=(conn,), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield listener.getsockname()[1], seen
    finally:
        listener.close()


@pytest.mark.invariant("RL-15")
def test_q1_the_log_says_an_email_needs_you_in_its_own_words_to_whom_and_its_subject_with_the_time(tmp_path):
    """Q1: Send Email (to ana@example.com, subject Sales), its mail server dropping the connection after the message:
    one ERROR line, "needs you: the email "Sales" to ana@example.com may already have been sent at <time>", the time
    being when the run sent it; the message went once."""
    home = home_of(tmp_path)
    with mail_server_dropping_after_the_message() as (port, seen):
        (home.root / "connections.yaml").write_text(
            f"mail:\n  kind: smtp\n  host: 127.0.0.1\n  port: {port}\n  security: none\n"
            f"  sender: taskloom@example.com\n", encoding="utf-8")
        flow = write_flow(tmp_path, {"manual": MANUAL, "send": {
            "type": "email.send", "config": {"connection": "mail", "to": ["ana@example.com"], "subject": "Sales",
                                             "message": "Hi"}}}, ["manual.start -> send.after"])
        clock = fakeclock.FakeClock()
        first = clock.wall().replace(microsecond=0)
        ran = run(tmp_path, flow, clock=clock)
        last = clock.wall().replace(microsecond=0)

    said = matching(rf'needs you: the email "Sales" to ana@example\.com may already have been sent at {AT}',
                    messages(ran, "send", "ERROR"))
    assert len(said) == 1, messages(ran, "send")
    at = re.search(AT + "$", said[0]).group(1)
    assert at in {f"{first + dt.timedelta(seconds=s):%H:%M:%S}" for s in range(int((last - first).total_seconds()) + 1)}
    assert seen["messages"] == 1
    assert ran.status == "failed"


@pytest.mark.invariant("RL-15")
def test_q3_the_time_of_needs_you_is_when_the_try_began_sending_not_when_it_started(tmp_path):
    """Q3: send takes 10 minutes of the run's clock before it begins sending, then fails: the time in its needs-you line
    is when it began sending, 10 minutes after the block started."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["takemay:600"]})

    ran = run_outside(tmp_path, flow)

    said = matching(rf"needs you: {re.escape(what('send/r'))} at {AT}", messages(ran, "send", "ERROR"))
    assert len(said) == 1, messages(ran, "send")
    assert re.search(AT + "$", said[0]).group(1) in sent_between(tmp_path, "send/r")


# --- S1 to S7: API Request and the server's wait ------------------------------------------------------------------------

@pytest.fixture
def no_proxies(monkeypatch):
    """No proxy of this computer's: the run's requests go straight to the test's server."""
    for name in list(os.environ):
        if name.lower() in PROXY_VARIABLES:
            monkeypatch.delenv(name)


def answered_in_turn(api, path: str, *answers) -> list[float]:
    """The test's web API answers the requests to `path` with `answers` in turn ((status, {header: value or a function
    giving it as the request comes})), then 200. The list returned gets the time (the run's fake clock's, when it has
    one) of each request as it comes."""
    times, told, lock = [], list(answers), threading.Lock()

    def answer(got):
        with lock:
            clock = fakeclock.current()
            times.append(clock.now() if clock is not None else time.monotonic())
            status, headers = told.pop(0) if told else (200, {})
        return json_answer({"status": status}, status, {k: v() if callable(v) else v for k, v in headers.items()})

    api.answers[path] = answer
    return times


def gaps(times: list[float]) -> list[float]:
    return [round(b - a, 3) for a, b in zip(times, times[1:])]


def call(url: str, method="GET", retry=None, inside=None, safe=None, x=0, y=0) -> dict:
    spec = {"type": "servers.api_request", "config": {"method": method, "url": url}, "ui": {"x": x, "y": y}}
    if inside:
        spec["inside"] = inside
    if retry:
        spec["retry"] = retry
    if safe is not None:
        spec["safe_to_repeat"] = safe
    return spec


def fixed(delay: str, attempts: int) -> dict:
    return {"policy": "fixed", "delay": delay, "max_attempts": attempts}


def call_alone(folder, url: str, method="GET", retry=None, safe=None):
    """The start, then the API Request `call`."""
    folder.mkdir(parents=True, exist_ok=True)
    return write_flow(folder, {"manual": MANUAL, "call": call(url, method, retry, safe=safe)},
                      ["manual.start -> call.after"])


def call_in_loop(folder, url: str, items=("i1",), at_once=1, retry=None, slow=False, **settings):
    """A Loop over `items` whose item is the API Request `call` (after the test block `slow` if `slow`); each item's
    result is the status it got."""
    folder.mkdir(parents=True, exist_ok=True)
    blocks = {**items_of(items), "each": loop(at_once, **settings),
              "call": call(url, retry=retry, inside="each", x=300, y=100)}
    edges = [*ITEMS_IN, "call.status -> each.result"]
    if slow:
        blocks["slow"] = step("slow", inside="each", y=100)
        edges += ["each.item -> slow.input", "slow.output -> call.after"]
    else:
        edges.append("each.item -> call.after")
    return write_flow(folder, blocks, edges)


@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("by", ["its own Retry", "the rounds"])
def test_s1_a_retry_after_of_5_seconds_is_waited_or_the_set_wait_when_that_is_longer(tmp_path, no_proxies, by):
    """S1: a GET answered 429 with Retry-After 5, then 200. With a set wait of 1 s (the own Retry's delay, or the
    rounds' Wait) the next try comes 5 s after; with 10 s, 10 s after. With Retry off and no rounds the 429 fails at
    once: nothing tries it again."""
    with serving() as api:
        for wait, waited in ((1, 5), (10, 10)):
            times = answered_in_turn(api, f"/w{wait}", (429, {"Retry-After": "5"}))
            folder, url = tmp_path / f"wait {wait}", f"{api.base}/w{wait}"
            flow = (call_alone(folder, url, retry=fixed(f"{wait}s", 2)) if by == "its own Retry"
                    else call_in_loop(folder, url, mode="T", tries=2, wait=f"{wait}s"))

            ran = run(folder, flow)

            assert gaps(times) == [waited], (wait, times)
            assert ran.status == "success"
        if by == "its own Retry":
            times = answered_in_turn(api, "/off", (429, {"Retry-After": "5"}))
            ran = run(tmp_path / "off", call_alone(tmp_path / "off", f"{api.base}/off"))
            assert len(times) == 1 and ran.status == "failed", times


def past() -> str:
    return formatdate(time.time() - 3600, usegmt=True)


@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("by", ["its own Retry", "the rounds"])
def test_s2_s5_a_retry_after_of_0_missing_in_the_past_or_unreadable_gives_the_set_wait(tmp_path, no_proxies, by):
    """S2, S5: 429 answers with Retry-After 0, none, a date an hour ago, and "soon" each get the set wait of 2 s; then
    one with Retry-After 5 gets 5 s (so the header is read at all); then 200."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "0"}), (429, {}), (429, {"Retry-After": past}),
                                 (429, {"Retry-After": "soon"}), (429, {"Retry-After": "5"}))
        url = f"{api.base}/orders"
        flow = (call_alone(tmp_path, url, retry=fixed("2s", 6)) if by == "its own Retry"
                else call_in_loop(tmp_path, url, mode="T", tries=6, wait="2s"))

        ran = run(tmp_path, flow)

    assert gaps(times) == [2, 2, 2, 2, 5], times
    assert ran.status == "success"


@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("by", ["its own Retry", "the rounds"])
def test_s3_a_retry_after_date_two_minutes_ahead_is_waited_until(tmp_path, no_proxies, by):
    """S3: a 429 whose Retry-After is the date 2 minutes after it came (HTTP dates are to the second), set wait 1 s:
    the next try comes about 2 minutes later."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": lambda: formatdate(time.time() + 120,
                                                                                             usegmt=True)}))
        url = f"{api.base}/orders"
        flow = (call_alone(tmp_path, url, retry=fixed("1s", 2)) if by == "its own Retry"
                else call_in_loop(tmp_path, url, mode="T", tries=2, wait="1s"))

        ran = run(tmp_path, flow)

    assert len(times) == 2 and 117 <= times[1] - times[0] <= 121, times
    assert ran.status == "success"


@pytest.mark.invariant("RL-16")
@pytest.mark.invariant("RL-3")
def test_s4_a_server_wait_that_ends_before_the_give_up_time_is_waited_for_and_the_item_is_tried_again(tmp_path,
                                                                                                      no_proxies):
    """S4, the ask fits: try again after the others (3 tries, a wait of 1 minute, give up after 1 hour), items i1 and
    i2 one at a time. Item 1's call is answered 429 with Retry-After 5400 (90 minutes); item 2 takes 45 minutes, so
    round 1 ends then and the give-up time is 105 minutes after item 1's failure. Item 1 is tried again 90 minutes after
    its failure, not before, and works."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "5400"}))
        flow = call_in_loop(tmp_path, f"{api.base}/orders", items=("i1", "i2"), slow=True, mode="T", tries=3,
                            wait="1m", give_up="1h")
        plan(tmp_path, {"slow/i2": ["take:2700"]})

        ran = run(tmp_path, flow)

    assert len(times) == 3 and gaps(times) == [2700, 2700], times
    assert ran.status == "success" and ran.output("each", "results") == [200, 200]


@pytest.mark.invariant("RL-16")
@pytest.mark.invariant("RL-3")
def test_s4_a_server_wait_past_the_give_up_time_is_not_waited_for_and_the_log_says_why(tmp_path, no_proxies):
    """S4, the ask does not fit: the same Loop with item i1 only. Its call is answered 429 with Retry-After 5400; round 1
    ends at once, so the give-up time is an hour after the failure and the server's 90 minutes fall after it: at round
    1's end the item is given up, and the Log says what the server asked and why it is not waited for."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "5400"}))
        flow = call_in_loop(tmp_path, f"{api.base}/orders", mode="T", tries=3, wait="1m", give_up="1h")

        ran = run(tmp_path, flow)

    lines = try_lines(ran.events)
    assert matching(rf"\[item 1/1\] not tried again: {AFTER_GIVE_UP}", [m for level, m in lines if level == "ERROR"]), \
        lines
    assert len(times) == 1, times
    assert not [m for m in messages(ran, "each") if m.startswith("gave up at ") and "item 1" in m], messages(ran)
    assert ran.status == "failed"


@pytest.mark.invariant("RL-16")
def test_s4_a_server_wait_over_an_hour_is_not_waited_for_by_the_blocks_own_retry_and_the_log_says_why(tmp_path,
                                                                                                    no_proxies):
    """S4, the block's own Retry (3 attempts, at once), outside any group: a 429 with Retry-After 7200 (2 hours) gets no
    other attempt, and the Log says what the server asked and that the own Retry waits at most an hour."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "7200"}))
        flow = call_alone(tmp_path, f"{api.base}/orders", retry=RETRY3)

        ran = run(tmp_path, flow)

    said = matching(rf"attempt 1/3 failed: .*; not tried again: {NOT_BY_OWN_RETRY}", messages(ran, "call", "ERROR"))
    assert said, messages(ran, "call")
    assert len(times) == 1, times
    assert 7200 not in ran.clock.waits, ran.clock.waits
    assert ran.status == "failed"


@pytest.mark.invariant("RL-16")
@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-9")
def test_s6_a_server_wait_takes_no_place_and_stop_ends_it_within_2_seconds(tmp_path, no_proxies):
    """S6: a Loop over i1 and i2, one at a time, on the real clock; the call's own Retry has 2 attempts, at once. Item
    1's call is answered 429 with Retry-After 600: while it waits, item 2 takes the place and is answered. Stop then
    ends the run within 2 s, as stopped, with no other request."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "600"}))
        flow = call_in_loop(tmp_path, f"{api.base}/orders", items=("i1", "i2"), retry=fixed("0s", 2), mode="G")
        cancel, events = threading.Event(), []
        thread, out = in_background(tmp_path, flow, clock=None, cancel=cancel, sinks=(events.append,))
        try:
            wait_for(lambda: "success" in [e["status"] for e in list(events) if e["event"] == "block_finished"
                                           and e.get("block") == "call"], "an item's call to work", ran=out)
            ended = [(e.get("item"), e["status"]) for e in list(events)
                     if e["event"] == "block_finished" and e.get("block") == "call"]
            asked = len(times)
        finally:
            stopped = time.monotonic()
            cancel.set()
            thread.join(WATCHDOG)
        took = time.monotonic() - stopped

    assert ended == [("[item 2/2]", "success")] and asked == 2, (ended, asked)
    ran = out[0]
    assert not isinstance(ran, BaseException), ran
    assert took <= 2.0, f"the run ended {took:.2f} s after Stop"
    assert ran.status == "cancelled" and len(times) == 2, (ran.status, times)


CHANGES = ["POST", "PUT", "PATCH", "DELETE"]


@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("method, status", [(m, s) for m in ("GET", "HEAD", "OPTIONS") for s in (429, 500, 503)]
                         + [("GET", 502), ("HEAD", 504), ("OPTIONS", 599)]
                         + [(m, s) for m in CHANGES for s in (429, 503)])
def test_s7_a_429_or_a_5xx_that_did_nothing_is_tried_again_after_the_servers_wait(tmp_path, no_proxies, method, status):
    """S7: GET, HEAD and OPTIONS answered 429 or any 500-599, and POST, PUT, PATCH and DELETE answered 429 or 503 (the
    server did nothing), each with Retry-After 5: the block's own Retry (2 attempts, at once) tries again 5 s later."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (status, {"Retry-After": "5"}))
        flow = call_alone(tmp_path, f"{api.base}/orders", method, retry=fixed("0s", 2))

        ran = run(tmp_path, flow)

    assert gaps(times) == [5], times
    assert ran.status == "success"


@pytest.mark.invariant("RL-16")
@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("method, status", [("POST", 500), ("PUT", 502), ("PATCH", 504), ("DELETE", 599),
                                            ("POST", 504), ("DELETE", 500)])
def test_s7_a_5xx_other_than_503_to_a_post_put_patch_or_delete_may_have_happened_and_needs_you(tmp_path, no_proxies,
                                                                                              method, status):
    """S7: POST, PUT, PATCH or DELETE answered 500, 502, 504 or another 5xx (not 503): it may have been carried out; the
    own Retry (2 attempts) does not send it again, and the block needs you, saying what and when."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (status, {}))
        url = f"{api.base}/orders"
        flow = call_alone(tmp_path, url, method, retry=fixed("0s", 2))

        ran = run(tmp_path, flow)

    said = matching(rf"needs you: the {method} to {re.escape(url)} may already have been carried out at {AT}",
                    messages(ran, "call", "ERROR"))
    assert said, messages(ran, "call")
    assert finished(ran, "call") == ["needs you"] and len(times) == 1, (finished(ran, "call"), times)
    assert ran.status == "failed"


@pytest.mark.invariant("RL-16")
@pytest.mark.invariant("RL-14")
def test_s7_a_500_to_a_post_marked_safe_to_repeat_is_sent_again(tmp_path, no_proxies):
    """S7: a POST marked safe to repeat, answered 500 then 200: its own Retry (2 attempts) sends it again. (Today the
    flow key safe_to_repeat is refused as the flow loads.)"""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (500, {}))
        flow = call_alone(tmp_path, f"{api.base}/orders", "POST", retry=fixed("0s", 2), safe=True)

        ran = run(tmp_path, flow)

    assert len(times) == 2 and ran.status == "success", (times, ran.status)
