"""Stage 7b: how a block's or an item's try ended, and what the run tells of it (docs/promises/outcomes.yaml RL-13 to
RL-16; docs/promises/reliable-io.yaml RL-2 and RL-8), checked where the first mutation run of outcomes found the tests
silent. Through the engine's run (engine.run_flow, as tests/test_outcomes_engine.py calls it) and `taskloom run` only.

Besides tests/test_outcomes_engine.py's test.outside and test.then and tests/test_group_modes.py's test.step, four test
blocks of these tests' own (written into the Taskloom home's blocks folder, noting in the same journal.jsonl):
test.slow_send begins sending, takes 600 s of the run's clock, then fails; test.quiet changes nothing outside, tells
the time the run is for and asks its question; test.counter counts its steps (ctx.did) but changes nothing outside,
and its plan per key is "did" (records a step, then fails) or "ok"; test.copies changes something outside when its
Copies setting is more than 1, and its own code cannot tell from a setting holding a placeholder."""

import datetime as dt
import pickle
import re
import textwrap
import threading

import pytest
import test_outcomes_engine
import test_outcomes_hand
import yaml
from test_check_table import check_table, compared_with_last_run, read_file, write_csv
from test_group_modes import (MANUAL, block_statuses, failed_entries, home_of, in_background, journal, plan,
                              python, run, runs_of, starts, step, wait_for, write_flow)
from test_group_resume import ITEM_RESULTS
from test_outcomes_blocks import no_answer_from
from test_outcomes_engine import (AT, ITEMS_IN, RETRY3, call, finished, items_of, loop, matching, messages, outside,
                                  run_outside, sent_between, what, with_outside)
from test_outcomes_hand import (CHANGED, EACH, EXIT_FAILED, EXIT_INVALID, SOURCES, cli, copied, crashed_while_holding,
                                events, let_the_rest_be_copied, mail_loop_flow, make_then_copy_flow, sent, times)
from test_reliable_io_driver_mutants import Yes

from tests.test_api_request import serving, silent_port

no_proxies = test_outcomes_engine.no_proxies  # (fixtures, by name)
mailer = test_outcomes_hand.mailer
files = test_outcomes_hand.files

MINE = '''
import datetime as dt
import json
from pathlib import Path

from taskloom import Block, fields, ports
from taskloom.engine import Failed

FOLDER = Path(__FOLDER__)


def wall():
    """The run's time of day (the fake clock's, when the test runs on one)."""
    try:
        import fakeclock
    except ImportError:
        fake = None
    else:
        fake = fakeclock.current()
    return dt.datetime.now() if fake is None else fake.wall()


def note(entry):
    with open(FOLDER / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\\n")


def runs_before(key):
    path = FOLDER / "journal.jsonl"
    seen = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return sum(1 for e in seen if e["key"] == key and e["at"] == "start")


class SlowSend(Block):
    type_id = "test.slow_send"
    title = "Slow send"
    description = "Begins sending, takes 600 s of the run's clock, then fails."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {}

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx, input=None):
        key = f"slow/{input}"
        run = runs_before(key) + 1
        note({"at": "start", "key": key, "run": run})
        before = wall()
        ctx.began_sending(f"slow for {input} may already have been sent")
        note({"at": "sending", "key": key, "run": run, "from": before.isoformat(), "to": wall().isoformat()})
        ctx.wait(600)
        raise Failed(f"{key} failed 600 s after it began sending")


class Quiet(Block):
    type_id = "test.quiet"
    title = "Quiet"
    description = "Changes nothing outside; tells the time the run is for, and asks."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {}

    def run(self, ctx, input=None):
        ctx.began_sending("nothing goes out")
        return {"output": [str(ctx.as_of), ctx.ask(f"go on with {input}?") if ctx.can_ask else "nobody can answer"]}


class Counter(Block):
    type_id = "test.counter"
    title = "Counter"
    description = "Counts its steps, changing nothing outside."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {}
    counts_steps = True

    def run(self, ctx, input=None):
        key = f"counter/{input}"
        run = runs_before(key) + 1
        plans = FOLDER / "plan.json"
        steps = json.loads(plans.read_text(encoding="utf-8")).get(key, []) if plans.exists() else []
        what = steps[run - 1] if run <= len(steps) else "ok"
        note({"at": "start", "key": key, "run": run, "done": [s["source"] for s in ctx.done]})
        note({"at": "end", "key": key, "run": run})
        if what == "did":
            ctx.did({"source": f"{key}#{run}", "target": f"{key}#{run}.done", "step": "copied"})
            raise Failed(f"{key} failed after a step on run {run}")
        return {"output": input}


class Copies(Block):
    type_id = "test.copies"
    title = "Copies"
    description = "Changes something outside when asked for more than one copy (its own code cannot read a placeholder)."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {"copies": fields.Int(default=1)}

    @classmethod
    def changes_outside(cls, config) -> bool:
        return config["copies"] > 1

    def run(self, ctx, input=None):
        key = f"copies/{input}"
        note({"at": "start", "key": key, "run": runs_before(key) + 1})
        return {"output": input}
'''


def with_mine(folder):
    """The test's home with test.outside, test.then and these tests' own blocks in its blocks folder."""
    home = with_outside(folder)
    path = home.blocks_dir / "mutant_checks.py"
    if not path.exists():
        path.write_text(textwrap.dedent(MINE).replace("__FOLDER__", repr(str(folder))), encoding="utf-8")
    return home


def run_mine(folder, flow, **kw):
    with_mine(folder)
    return run(folder, flow, **kw)


def kept_records(runs_dir, run_id: int, block: str = "each") -> list:
    """The item records the run `run_id` kept for the group `block` (beside its outputs)."""
    path = runs_dir / str(run_id) / block / "outputs.pickle"
    return pickle.loads(path.read_bytes()).get(ITEM_RESULTS) or [] if path.exists() else []


def progress(ran, block: str) -> list[tuple[int, int]]:
    return [(e["done"], e["of"]) for e in ran.events if e["event"] == "progress" and e.get("block") == block]


def told_over_items(ran, block: str) -> dict:
    """The block_finished event that told how `block` (inside a Loop) ended over its items."""
    found = [e for e in ran.events if e["event"] == "block_finished" and e.get("block") == block and "items" in e]
    assert len(found) == 1, [e for e in ran.events if e.get("block") == block]
    return found[0]


# --- --no-repeat: carrying a group on leaves what may have happened needing you (RL-15) ------------------------------

@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_with_no_repeat_leaves_item_2_needing_you_with_its_tries_and_runs_the_others(tmp_path):
    """RL-15: a Loop tries a failed item again after the others (2 tries); item 2's second try may have happened, item
    3 and item 4 fail both tries. Carried on with --no-repeat: item 2 is not run again; the Loop's Log says once that
    it needs you, what for and when; its record (which keeps no item, as a failed item's) and its entry in the failed
    list say "needs you" with its 2 tries and "not run again"; the Loop's error says why each item failed; items 3
    and 4 run again (3 works); the progress counts all 4 items done."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2", "i3", "i4"]), "each": loop(**{"mode": "T", "tries": 2,
                                                                                         "wait": "0"}),
                                 "send": outside("send", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i2": ["nothing", "may"], "send/i3": ["nothing", "nothing", "ok"],
                    "send/i4": ["nothing"] * 4})
    first = run_outside(tmp_path, flow)
    assert runs_of(tmp_path, "send/i2") == 2 and first.status == "failed", starts(tmp_path)

    ran = run_outside(tmp_path, flow, run_from="each", inputs_from=first.run_id, repeat=False)

    assert runs_of(tmp_path, "send/i2") == 2 and runs_of(tmp_path, "send/i3") == 3, starts(tmp_path)
    said = matching(rf"\[item 2/4\] needs you: {re.escape(what('send/i2'))} at {AT} \(not run again\)",
                    messages(ran, "each", "ERROR"))
    assert len(said) == 1, messages(ran, "each")
    at = re.search(AT + r" \(not run again\)$", said[0]).group(1)
    needs = f"{what('send/i2')} at {at}"
    records = kept_records(home_of(tmp_path).runs_dir, ran.run_id)
    assert records[1] == (None, "needs you", None, 2), records
    entries = failed_entries(ran.output("each", "error"), "item")
    assert {k: entries[2][k] for k in ("error", "tries", "needs_you")} == {
        "error": "not run again", "tries": 2, "needs_you": needs}, entries
    error = ran.output("each", "error")["error"]
    assert error == (f"2 of 4 items failed: item 2 (not run again; needs you: {needs}), item 4 (send failed: "
                     "send/i4 failed on run 4 (nothing))"), error
    assert progress(ran, "each")[-1] == (4, 4), progress(ran, "each")
    assert ran.status == "failed"


@pytest.mark.invariant("RL-15")
def test_running_again_from_before_two_loops_with_no_repeat_leaves_only_the_item_of_the_loop_where_it_may_have_happened(
        tmp_path):
    """RL-15: two Loops one after the other over i1 and i2: first (its step works) and each, whose send for i2 may have
    happened. Run again from make with --no-repeat: each's item 2 is left needing you; first's item 2, which changed
    nothing, runs again like its item 1."""
    flow = write_flow(tmp_path, {
        **items_of(["i1", "i2"]), "first": {**loop(), "ui": {"x": -300, "y": -300}},
        "f": step("f", inside="first", y=-200),
        "each": loop(), "send": outside("send", inside="each", y=100),
    }, ["manual.start -> make.after", "make.output -> first.items", "first.item -> f.input",
        "f.output -> first.result", "first.results -> each.items", "each.item -> send.input",
        "send.output -> each.result"])
    plan(tmp_path, {"send/i2": ["may"]})
    first = run_outside(tmp_path, flow)
    assert finished(first, "each") == ["needs you"], finished(first, "each")

    ran = run_outside(tmp_path, flow, run_from="make", inputs_from=first.run_id, repeat=False)

    assert runs_of(tmp_path, "f/i1") == 2 and runs_of(tmp_path, "f/i2") == 2, starts(tmp_path)
    assert runs_of(tmp_path, "send/i2") == 1, starts(tmp_path)
    assert finished(ran, "first") == ["success"] and ran.output("first", "results") == ["i1", "i2"]
    assert finished(ran, "each") == ["needs you"], finished(ran, "each")


@pytest.mark.invariant("RL-15")
def test_an_item_whose_two_blocks_need_you_says_the_first_and_how_many_more_and_no_repeat_leaves_every_such_item(
        tmp_path):
    """RL-15: a Loop going on with the others over i1 to i3, each item running a and b. Item 2's a and b both may have
    happened: its line names the first and says "(and 1 more)". Item 3's a may have happened too. Carried on with
    --no-repeat, neither item 2 nor item 3 runs again."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2", "i3"]), "each": loop(mode="G"),
                                 "a": outside("a", inside="each", y=100),
                                 "b": outside("b", inside="each", y=300)},
                      [*ITEMS_IN, "each.item -> a.input", "each.item -> b.input", "a.output -> each.result"])
    plan(tmp_path, {"a/i2": ["may"], "b/i2": ["may"], "a/i3": ["may"]})
    first = run_outside(tmp_path, flow)

    said = matching(rf"\[item 2/3\] needs you: (a|b) for i2 may already have been sent at {AT} \(and 1 more\); the "
                    r"others go on", messages(first, "each", "ERROR"))
    assert len(said) == 1, messages(first, "each")

    ran = run_outside(tmp_path, flow, run_from="each", inputs_from=first.run_id, repeat=False)

    assert [runs_of(tmp_path, k) for k in ("a/i2", "b/i2", "a/i3", "b/i3")] == [1, 1, 1, 1], starts(tmp_path)
    left = [m for m in messages(ran, "each", "ERROR") if m.endswith("(not run again)")]
    assert [m.split()[:2] for m in left] == [["[item", "2/3]"], ["[item", "3/3]"]], left


@pytest.mark.invariant("RL-15")
def test_after_a_crash_while_item_1_sent_its_email_no_repeat_leaves_it_needing_you_with_1_try_and_sends_item_2(
        env, mailer):
    """RL-15: the run process is killed while the mail server holds its answer to item 1's email (of 2); no item ended,
    so none has a record yet. `taskloom run --from each --no-repeat` leaves item 1 needing you, its record saying 1
    try (and keeping no item, as a failed item's), the Log saying what for and when; item 2's email is sent."""
    flow = mail_loop_flow(env.root, ["Report a", "Report b"])
    mailer.plan = ["hold"]
    crashed, begun, killed = crashed_while_holding(env, mailer, flow)

    result = cli(env, flow, "--from", EACH, "--inputs-from", crashed, "--no-repeat", "--json-events",
                 code=EXIT_FAILED)

    assert mailer.taken == ["Report a", "Report b"], result.stdout[-3000:] + result.stderr[-3000:]
    run_id = env.last_run()[0]
    assert env.block_status(run_id).get(EACH) == "needs you", env.block_status(run_id)
    said = [e["message"] for e in events(result.stdout) if e.get("event") == "log" and e.get("block") == EACH
            and e.get("level") == "ERROR"]
    line = re.compile(re.escape(f"[item 1/2] needs you: {sent('Report a')} at ") + AT + r" \(not run again\)")
    found = [m for m in map(line.fullmatch, said) if m]
    assert len(found) == 1 and found[0][1] in times(begun, killed, "%H:%M:%S"), said
    records = kept_records(env.home / "runs", run_id, EACH)
    assert records[0] == (None, "needs you", None, 1), records


# --- what the Log says of a try that may have happened (RL-14, RL-15) --------------------------------------------------

@pytest.mark.invariant("RL-14")
def test_a_handled_send_that_may_have_happened_says_so_with_when_and_nothing_about_trying_it_again(tmp_path):
    """RL-14: send's error output goes to h. Its try began sending, then failed: the Log says "may have happened: <what>
    at <time>" (it is handled, so nothing needs you), and nothing about it being tried again."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send"), "h": python("output = 'h'", x=300)},
                      ["manual.start -> make.after", "make.output -> send.input", "send.error -> h.input"])
    plan(tmp_path, {"send/r": ["may"]})

    ran = run_outside(tmp_path, flow)

    said = messages(ran, "send", "WARNING")
    assert len(matching(rf"may have happened: {re.escape(what('send/r'))} at {AT}", said)) == 1, said
    assert re.search(AT + "$", said[0]).group(1) in sent_between(tmp_path, "send/r")
    assert starts(tmp_path) == ["send/r"]


@pytest.mark.invariant("RL-14")
def test_a_send_marked_safe_to_repeat_whose_try_can_never_work_says_it_may_have_happened_and_not_that_it_is_tried_again(
        tmp_path):
    """RL-14: send is marked safe to repeat, its own Retry 3 attempts; its try began sending, then failed in a way that
    can never work: the Log says it may have happened, without "it may be tried again", and it is not."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send", safe=True, retry=RETRY3)},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["never", "ok", "ok"]})

    ran = run_outside(tmp_path, flow)

    said = messages(ran, "send", "WARNING")
    assert len(matching(rf"may have happened: {re.escape(what('send/r'))} at {AT}", said)) == 1, said
    assert starts(tmp_path) == ["send/r"] and ran.status == "failed"


@pytest.mark.invariant("RL-15")
def test_a_post_inside_a_session_stopped_as_its_answer_came_says_it_may_have_happened(tmp_path, no_proxies):
    """RL-15: an API Request (POST) inside a Session got a 500; the run is stopped right then (as the Log lists the
    Session's cookies after the request): the block shows cancelled, and the Log says the POST may have happened and
    when."""
    cancel = threading.Event()

    def stop_at_the_cookies(event):
        if event.get("event") == "log" and event.get("block") == "call" and \
                str(event.get("message", "")).startswith("session sess's cookies"):
            cancel.set()

    with serving() as api:
        api.on("/orders", 500, b"oops")
        flow = write_flow(tmp_path, {"manual": MANUAL,
                                     "sess": {"type": "servers.api_session", "config": {}, "ui": {"x": 0, "y": -60}},
                                     "call": call(f"{api.base}/orders", "POST", inside="sess")},
                          ["manual.start -> call.after"])

        ran = run(tmp_path, flow, cancel=cancel, sinks=(stop_at_the_cookies,))

    assert len(api.got("/orders")) == 1
    said = messages(ran, "call", "WARNING")
    assert len(matching(rf"may have happened: .*POST.*/orders.* at {AT}", said)) == 1, said
    assert finished(ran, "call") == ["cancelled"], finished(ran, "call")


# --- a block's own Retry after a try that did part of its work, or nothing (RL-14, RL-16) -----------------------------

@pytest.mark.invariant("RL-14")
def test_the_blocks_own_retry_hands_the_steps_a_part_done_try_did_to_its_later_attempts_and_logs_each_failure(
        tmp_path):
    """RL-14: send (its own Retry: 3 attempts) did one step, then failed; then failed marked "nothing done" (a server's
    ask to wait 0 s); then worked. The Log says each failed attempt, in the block's words; the third attempt is still
    told the step the first one did."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send", retry=RETRY3)},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["part", "wait:0", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert messages(ran, "send", "ERROR") == ["attempt 1/3 failed: send/r failed on run 1 (part)",
                                              "attempt 2/3 failed: send/r was asked to wait 0 s on run 2"], messages(ran)
    told = [e["done"] for e in journal(tmp_path) if e["at"] == "start" and e["key"] == "send/r"]
    step_1 = {"source": "send/r#1", "target": "send/r#1.done", "step": "copied"}
    assert told == [[], [step_1], [step_1]], told
    assert ran.status == "success"


@pytest.mark.invariant("RL-16")
def test_the_blocks_own_retry_says_its_wait_in_seconds_to_the_thousandth(tmp_path):
    """RL-16: a block's own Retry waits 1.23456 s after a failed attempt: the Log says "waiting 1.235 s before attempt
    2/2"."""
    flow = write_flow(tmp_path, {**items_of("r"), "s": step("s", retry={"policy": "fixed", "delay": "1.23456s",
                                                                         "max_attempts": 2})},
                      ["manual.start -> make.after", "make.output -> s.input"])
    plan(tmp_path, {"s/r": ["fail", "ok"]})

    ran = run_outside(tmp_path, flow)

    assert messages(ran, "s", "RETRY") == ["waiting 1.235 s before attempt 2/2"], messages(ran, "s")
    assert ran.status == "success"


# --- carrying a Loop on: what worked and changed something outside is not done again (RL-14) --------------------------

@pytest.mark.invariant("RL-14")
def test_carrying_a_loop_on_does_not_post_again_what_worked_but_runs_again_what_changed_nothing(tmp_path, no_proxies):
    """RL-14: in a Loop's item, A fails, its error going to H; post (an API Request POST) works on what H gave, and so
    does Q; C, after post, fails. Carried on from the Loop: the item runs again from A; post, which worked and changed
    something outside, is not sent again; Q, which changed nothing, runs again; C runs again and works."""
    with serving() as api:
        flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(),
                                     "A": step("A", inside="each", y=100),
                                     "H": python("output = 'h'", x=300, y=100, inside="each"),
                                     "post": {**call(f"{api.base}/orders", "POST", inside="each", x=600, y=100)},
                                     "Q": step("Q", x=600, y=300, inside="each"),
                                     "C": step("C", x=900, y=100, inside="each")},
                          [*ITEMS_IN, "each.item -> A.input", "A.error -> H.input", "H.output -> post.after",
                           "H.output -> Q.input", "post.status -> C.input", "C.output -> each.result"])
        plan(tmp_path, {"A/a": ["fail", "fail"], "C/200": ["fail", "ok"]})
        first = run_outside(tmp_path, flow)
        assert first.status == "failed" and len(api.got("/orders")) == 1, starts(tmp_path)

        ran = run_outside(tmp_path, flow, run_from="each", inputs_from=first.run_id)

        assert len(api.got("/orders")) == 1, starts(tmp_path)
    assert [runs_of(tmp_path, k) for k in ("A/a", "Q/h", "C/200")] == [2, 2, 2], starts(tmp_path)
    assert ran.status == "success" and ran.output("each", "results") == [200]


def carry_copies_on(folder, n: int):
    """As above, with copies (test.copies, from the blocks folder) in place of post, its Copies setting {{n}} (a flow
    parameter of `n`): the first run fails at C; the second carries the Loop on. Returns the second run."""
    flow = write_flow(folder, {**items_of(["a"]), "each": loop(),
                               "A": step("A", inside="each", y=100),
                               "H": python("output = 'h'", x=300, y=100, inside="each"),
                               "copies": {"type": "test.copies", "config": {"copies": "{{n}}"}, "inside": "each",
                                          "ui": {"x": 600, "y": 100}},
                               "C": step("C", x=900, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> A.input", "A.error -> H.input", "H.output -> copies.input",
                       "copies.output -> C.input", "C.output -> each.result"])
    flow.write_text(yaml.safe_dump({**yaml.safe_load(flow.read_text(encoding="utf-8")),
                                    "params": {"n": {"type": "int", "value": n}}}, sort_keys=False), encoding="utf-8")
    plan(folder, {"A/a": ["fail", "fail"], "C/h": ["fail", "ok"]})
    first = run_mine(folder, flow)
    assert first.status == "failed" and runs_of(folder, "copies/h") == 1, messages(first)
    return run_mine(folder, flow, run_from="each", inputs_from=first.run_id)


@pytest.mark.invariant("RL-14")
def test_carrying_a_loop_on_runs_again_a_block_whose_own_code_cannot_tell_from_its_settings_if_it_changes_anything(
        tmp_path):
    """RL-14: copies' Copies setting is {{n}}, a flow parameter of 1, so it changes nothing outside; asked about the
    setting as written, with the placeholder, its own code fails. Carried on from the Loop, copies runs again, as a
    block that changes nothing does ("no, when they cannot be read"), and C, after it, works."""
    ran = carry_copies_on(tmp_path, 1)

    assert [runs_of(tmp_path, k) for k in ("A/a", "copies/h", "C/h")] == [2, 2, 2], starts(tmp_path)
    assert ran.status == "success" and ran.output("each", "results") == ["h"], messages(ran)


@pytest.mark.invariant("RL-14")
def test_carrying_a_loop_on_does_not_run_again_a_block_that_changed_something_outside_as_its_filled_settings_say(
        tmp_path):
    """RL-14 (the guide: a block that may change something outside is never run again in that item once it worked):
    copies' Copies setting is {{n}}, a flow parameter of 2, so it changes something outside, and it worked in the first
    run. Carried on from the Loop, it is not run again, though its own code cannot tell so from the setting as
    written, with the placeholder; C, after it, works on what it gave."""
    ran = carry_copies_on(tmp_path, 2)

    assert [runs_of(tmp_path, k) for k in ("A/a", "copies/h", "C/h")] == [2, 1, 2], starts(tmp_path)
    assert ran.status == "success" and ran.output("each", "results") == ["h"], messages(ran)


@pytest.mark.invariant("RL-15")
def test_running_again_by_hand_is_refused_naming_what_a_first_block_may_have_sent_in_its_own_words_on_any_encoding(
        env):
    """RL-15: send, the flow's first block, is named "café"; its try began sending, then failed, the computer's own
    encoding not UTF-8 (plain ASCII here). `taskloom run --from send` is refused, naming what may have been sent in
    its words, "café" as it is."""
    env.env = {**env.env, "LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0",
               "PYTHONIOENCODING": "utf-8"}
    with_outside(env.root)
    flow = write_flow(env.root, {"send": outside("café")}, [])
    plan(env.root, {"café/None": ["may"]})
    first = cli(env, flow, code=EXIT_FAILED, encoding="utf-8")
    failed_run = env.last_run()[0]
    assert env.block_status(failed_run).get("send") == "needs you", first.stdout[-3000:] + first.stderr[-3000:]

    result = cli(env, flow, "--from", "send", "--inputs-from", failed_run, code=EXIT_INVALID, encoding="utf-8")

    told = result.stdout + result.stderr
    assert re.search(r"^  send: " + re.escape(what("café/None")) + r" at \d\d:\d\d$", told, re.M), told
    assert runs_of(env.root, "café/None") == 1


# --- what a block is told of its run (RL-2, RL-8, RL-16) --------------------------------------------------------------

@pytest.mark.invariant("RL-2")
def test_a_block_that_changes_nothing_outside_is_told_the_runs_time_may_ask_and_may_say_it_began_sending(tmp_path):
    """RL-2: a block that changes nothing outside is told the time the run is for, may ask its question when the run
    can be answered, and may say it began sending (nothing comes of it)."""
    flow = write_flow(tmp_path, {**items_of("r"), "quiet": {"type": "test.quiet", "ui": {"x": 0, "y": 0}}},
                      ["manual.start -> make.after", "make.output -> quiet.input"])

    ran = run_mine(tmp_path, flow, as_of=dt.datetime(2026, 3, 4, 5, 6, 7), answers=Yes())

    assert ran.status == "success" and ran.output("quiet", "output") == ["2026-03-04 05:06:07", "yes"], messages(ran)


@pytest.mark.invariant("RL-2")
def test_check_table_compares_the_row_count_with_this_flows_last_run(tmp_path):
    """RL-2: Check Table, its row count compared with the last run (at most 10% apart): 10 rows, then 20: the second
    run's check fails."""
    data = tmp_path / "rows.csv"
    flow = write_flow(tmp_path, {"manual": MANUAL, "load": read_file(data), "check": check_table(
        compared_with_last_run(percent=10))}, ["manual.start -> load.after", "load.table -> check.table"])
    write_csv(data, "id", [(i,) for i in range(1, 11)])
    first = run(tmp_path, flow)
    write_csv(data, "id", [(i,) for i in range(1, 21)])

    ran = run(tmp_path, flow)

    assert first.status == "success", messages(first)
    assert block_statuses(tmp_path, ran.run_id)["check"] == "failed", messages(ran)


@pytest.mark.invariant("RL-16")
def test_api_requests_inside_a_session_share_its_cookies(tmp_path, no_proxies):
    """RL-16: inside a Session, login's answer sets a cookie and the request after it sends it."""
    with serving() as api:
        api.on("/login", 200, b"in", {"Set-Cookie": "sid=abc123; Path=/"})
        flow = write_flow(tmp_path, {"manual": MANUAL,
                                     "sess": {"type": "servers.api_session", "config": {}, "ui": {"x": 0, "y": -60}},
                                     "login": call(f"{api.base}/login", inside="sess"),
                                     "data": call(f"{api.base}/data", inside="sess", x=300)},
                          ["manual.start -> login.after", "login.status -> data.after"])

        ran = run(tmp_path, flow)

        got = api.got("/data")
    assert ran.status == "success", messages(ran)
    assert [g["headers"].get("cookie") for g in got] == ["sid=abc123"], got


@pytest.mark.invariant("RL-16")
def test_an_api_requests_timeout_is_how_long_it_waits_for_an_answer(tmp_path, monkeypatch, no_proxies):
    """RL-16: an API Request whose Timeout is 5 s waits 5 s, not 60, for the server to answer."""
    with silent_port() as port:
        limits = no_answer_from(monkeypatch, port)
        flow = write_flow(tmp_path, {"manual": MANUAL, "call": {**call(f"http://127.0.0.1:{port}/orders"),
                                                                "timeout": "5s"}},
                          ["manual.start -> call.after"])

        ran = run(tmp_path, flow)

    assert limits == [5], limits
    assert ran.status == "failed"


@pytest.mark.invariant("RL-8")
def test_a_block_ending_within_the_grace_after_its_timeout_gives_its_result(tmp_path):
    """RL-8: a block whose Timeout is 1 s ends after 2 s (real time), within the 2 s it is given to stop: it works,
    once."""
    flow = write_flow(tmp_path, {**items_of("r"), "s": step("s", timeout="1s")},
                      ["manual.start -> make.after", "make.output -> s.input"])
    plan(tmp_path, {"s/r": ["sleep:2"]})

    ran = run(tmp_path, flow)

    assert ran.status == "success" and ran.output("s", "output") == "r", messages(ran)
    assert runs_of(tmp_path, "s/r") == 1


@pytest.mark.invariant("RL-14")
def test_running_again_from_the_block_before_a_part_done_copy_copies_all_again_over_its_own_copies(tmp_path, files):
    """RL-14 (P16): Copy Files (Overwrite off) copied 1.csv and 2.csv, then failed at 3.csv; their sources are made
    again with new content. Run again from make, the block before copy: it copies all five again, replacing out/1.csv
    and out/2.csv, which its own earlier try put there."""
    flow = make_then_copy_flow(tmp_path, overwrite=False)
    first = run(tmp_path, flow)
    assert first.status == "failed" and copied(tmp_path) == {"1.csv": "one", "2.csv": "two"}, messages(first)
    let_the_rest_be_copied(tmp_path, files)

    ran = run(tmp_path, flow, run_from="make", inputs_from=first.run_id)

    assert copied(tmp_path) == {**SOURCES, "1.csv": CHANGED, "2.csv": CHANGED}, messages(ran)
    assert ran.status == "success"


@pytest.mark.invariant("RL-15")
def test_the_time_a_try_needs_you_for_is_when_it_began_sending_not_when_it_failed(tmp_path):
    """RL-15: slow began sending, then took 10 minutes before it failed: "needs you" gives the time it began
    sending."""
    flow = write_flow(tmp_path, {**items_of("r"), "slow": {"type": "test.slow_send", "ui": {"x": 0, "y": 0}}},
                      ["manual.start -> make.after", "make.output -> slow.input"])

    ran = run_mine(tmp_path, flow)

    said = matching(rf"needs you: slow for r may already have been sent at {AT}", messages(ran, "slow", "ERROR"))
    assert len(said) == 1, messages(ran, "slow")
    assert re.search(AT + "$", said[0]).group(1) in sent_between(tmp_path, "slow/r")


@pytest.mark.invariant("RL-14")
def test_a_block_that_worked_after_a_part_done_attempt_starts_afresh_when_its_item_is_tried_again(tmp_path):
    """RL-14: in a Loop's item (tried again after the others, 2 tries), F fails, its error going through H to counter
    (its own Retry: 2 attempts), which did a step then failed, then worked; C fails. In the item's second try, counter runs
    again (it changes nothing outside) and is told no step done: its earlier tries in the item ended in one that
    worked."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
                                 "F": step("F", inside="each", y=100),
                                 "H": python("output = 'h'", x=300, y=100, inside="each"),
                                 "counter": {"type": "test.counter", "inside": "each", "ui": {"x": 600, "y": 100},
                                             "retry": {"policy": "fixed", "delay": 0, "max_attempts": 2}},
                                 "C": step("C", x=900, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> F.input", "F.error -> H.input", "H.output -> counter.input",
                       "counter.output -> C.input", "C.output -> each.result"])
    plan(tmp_path, {"F/a": ["fail", "fail"], "counter/h": ["did", "ok", "ok"], "C/h": ["fail", "ok"]})

    run_mine(tmp_path, flow)

    told = [e["done"] for e in journal(tmp_path) if e["at"] == "start" and e["key"].startswith("counter/")]
    assert len(told) == 3 and told[2] == [], (told, starts(tmp_path))


# --- how a block inside a Loop ended over its items (RL-15) ------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_a_block_inside_a_loop_tells_its_ends_over_the_items_with_what_its_last_end_gave(tmp_path):
    """RL-15: a Loop over i1 and i2; inside it load (Read File) runs for each; mark runs for i2 only, and never for
    none. Each ends told over the items: load with what its last run gave (attempts, summary, tables, previews),
    mark "✓ 1 skipped 1", never skipped ("skipped 2")."""
    data = write_csv(tmp_path / "rows.csv", "id", [(1,), (2,)])
    flow = write_flow(tmp_path, {
        **items_of(["i1", "i2"]), "each": loop(),
        "load": {**read_file(data, x=0, y=100), "inside": "each"},
        "route": {"type": "logic.if", "config": {"condition": "value == 'i2'"}, "inside": "each",
                  "ui": {"x": 0, "y": 300}},
        "mark": step("mark", inside="each", x=300, y=300),
        "route2": {"type": "logic.if", "config": {"condition": "value == 'never'"}, "inside": "each",
                   "ui": {"x": 0, "y": 500}},
        "never": step("never", inside="each", x=300, y=500),
    }, [*ITEMS_IN, "each.item -> load.after", "each.item -> route.value", "route.true -> mark.input",
        "each.item -> route2.value", "route2.true -> never.input", "load.table -> each.result"])

    ran = run(tmp_path, flow)

    assert ran.status == "success", messages(ran)
    last = [e for e in ran.events if e["event"] == "block_finished" and e.get("block") == "load" and "items" not in e
            and e["status"] == "success"][-1]
    told = told_over_items(ran, "load")
    for key in ("attempts", "summary", "tables", "previews"):
        assert last.get(key) and told.get(key) == last[key], (key, told, last)
    assert (told_over_items(ran, "mark")["status"], told_over_items(ran, "mark")["items"]["ended"]) == (
        "success", "✓ 1 skipped 1")
    assert (told_over_items(ran, "never")["status"], told_over_items(ran, "never")["items"]["ended"]) == (
        "skipped", "skipped 2")


@pytest.mark.invariant("RL-15")
def test_a_block_inside_a_loop_stopped_on_its_second_item_tells_it_cancelled_over_the_items(tmp_path):
    """RL-15: a Loop over i1 and i2, one at a time; w works for i1; the run is stopped while w runs for i2: w ends
    told "cancelled", "✓ 1 cancelled 1"."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2"]), "each": loop(), "w": step("w", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> w.input", "w.output -> each.result"])
    plan(tmp_path, {"w/i2": ["hold"]})
    cancel = threading.Event()
    thread, out = in_background(tmp_path, flow, cancel=cancel)
    wait_for(lambda: "w/i2" in starts(tmp_path), "w's run for i2", ran=out)
    cancel.set()
    thread.join(30)
    assert out and not isinstance(out[0], BaseException), out
    ran = out[0]

    told = told_over_items(ran, "w")
    assert (told["status"], told["items"]["ended"]) == ("cancelled", "✓ 1 cancelled 1"), told
