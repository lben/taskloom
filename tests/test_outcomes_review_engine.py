"""Stage 7b, gate 7's review: two ways a try that may already have happened was done again without anyone asked, for the
promises RL-14 and RL-15 of docs/promises/outcomes.yaml (agreed 2026-12-03).

F1. A group (a Loop, a Splitter's lines joined by a Merger, or a Merger set to each line as it finishes) inside the item
of an outer Loop, its error output handled: one of its items (or lines, or runs) may have happened and needs you, and a
later block of the outer item fails, so the outer Loop tries its item again. The try again must not send that item
again (RL-14), and the item must still be reported as needs you, with what may have happened and when (RL-15), where a
handled needs-you is reported: the group's error output (its entry's "needs_you") and its records.

F3. A Loop's block, its error output handled, began sending and its run ended there: by Stop, or by a crash (the run
process killed). Carrying the Loop on by hand (`--from` the Loop, `--inputs-from` that run, through the engine's run or
`taskloom run`, or the editor's Run from this block on > Carry on) would run that block again: it asks first (RL-15).
The command line and the engine's run cannot ask: they refuse, naming what may have happened, when and the flags
--repeat / --no-repeat (tests/test_outcomes_hand.py's refusal); the editor asks its question before anything is sent
(tests/test_outcomes_editor.py's).

Through the engine's run (engine.run_flow), `taskloom run` and the real editor window only. The blocks that change
something outside are tests/test_outcomes_engine.py's test.outside (its plan per key: "may", "ok", ...) and this file's
test.sending, which begins sending (ctx.began_sending: "send for <what it got> may already have been sent") and, on its
first run of a key only, then holds until Stop or until its run process is killed. Both note their runs in the test's
journal.jsonl (tests/test_group_modes.py's starts and runs_of read it).
"""

import datetime as dt
import re
import textwrap
import threading
import time

import pytest
from test_group_modes import (EACH_LINE, MERGER, SPLITTER, failed_entries, home_of, journal, plan, python, rounds, run,
                              runs_of, starts, step, write_flow)
from test_group_resume import ITEM_RESULTS, kept
from test_outcomes_engine import AT, ITEMS_IN, items_of, loop, outside, run_outside, sent_between, what
from test_outcomes_hand import CHECK, EXIT_INVALID, cli, listed, refusal, start

from tests import test_outcomes_editor
from tests.test_carry_on import CANCEL, CARRY_ON, LOOP, crash
from tests.test_load_state import load_state
from tests.test_outcomes_editor import HOLD, asks_to_send_again, from_the_loop, minutes, now
from tests.test_outcomes_editor_mutants import handled_loop_flow
from tests.test_rerun_carries_on import do

shop = test_outcomes_editor.shop  # (a fixture of these tests: the web API the editor's flows post to)

# --- F1: a handled group inside an item tried again ---------------------------------------------------------------

GROUPS = ["Loop", "Splitter's lines joined by a Merger", "Merger each line as it finishes"]


def handled_group_in_an_item(folder, group: str):
    """An outer Loop `each` (try it again after the others, 2 tries, no wait) over the item x. In its item: `second`
    (test.then; it gives the item's result) and the group `group`, set to go on with the others, its error output going
    to h; in the group, send (test.outside), which may have happened for one of its items. Returns (the flow, the block
    whose error output and records report the group's items, how it names them ("item" or "line"), send's key)."""
    blocks = {**items_of(["x"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
              "h": python("output = input", x=1800, y=400, inside="each"),
              "second": outside("second", x=1800, y=100, inside="each", kind="test.then")}
    edges = [*ITEMS_IN, "each.item -> second.input", "second.output -> each.result"]
    if group == "Loop":
        blocks.update({"parts": python("output = [input]", x=0, y=100, inside="each"),
                       "inner": {**loop(mode="G"), "inside": "each", "ui": {"x": 300, "y": 100}},
                       "send": outside("send", x=600, y=200, inside="inner")})
        edges += ["each.item -> parts.input", "parts.output -> inner.items", "inner.item -> send.input",
                  "send.output -> inner.result", "inner.error -> h.input"]
        return write_flow(folder, blocks, edges), "inner", "item", "send/x"
    if group == "Splitter's lines joined by a Merger":
        blocks.update({"split": {"type": SPLITTER, "config": rounds("G"), "inside": "each", "ui": {"x": 0, "y": 100}},
                       "send": outside("send", x=300, y=0, inside="each"),
                       "other": outside("other", x=300, y=200, inside="each", kind="test.then"),
                       "join": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 600, "y": 100}}})
        edges += ["each.item -> split.value", "split.lines -> send.input", "split.lines -> other.input",
                  "send.output -> join.lines", "other.output -> join.lines", "join.error -> h.input"]
        return write_flow(folder, blocks, edges), "join", "line", "send/x"
    blocks.update({"split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
                   "l1": step("l1", gives="a", x=300, y=0, inside="each"),
                   "l2": step("l2", gives="b", x=300, y=200, inside="each"),
                   "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, "at_the_same_time": 1, **rounds("G")},
                             "inside": "each", "ui": {"x": 600, "y": 100}},
                   "send": outside("send", x=900, y=100, inside="each"),
                   "gather": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 1200, "y": 100}}})
    edges += ["each.item -> split.value", "split.lines -> l1.input", "split.lines -> l2.input",
              "l1.output -> merge.lines", "l2.output -> merge.lines", "merge.value -> send.input", "send.output -> gather.lines",
              "merge.error -> h.input"]
    return write_flow(folder, blocks, edges), "merge", "line", "send/a"


def ran_with_send_lost_and_second_failing(folder, group: str):
    """The flow run: send's first try began sending, then failed (it would work if tried again); second failed its
    first try (nothing done), so the outer item is tried again. (The run, the reporting block, its noun, send's key.)"""
    flow, reporter, noun, key = handled_group_in_an_item(folder, group)
    plan(folder, {key: ["may", "ok"], "second/x": ["fail", "ok"]})
    ran = run_outside(folder, flow)
    assert runs_of(folder, "second/x") == 2, starts(folder)  # (the outer item was tried again)
    return ran, reporter, noun, key


@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("group", GROUPS)
def test_f1_a_handled_group_item_that_may_have_happened_is_not_sent_again_when_its_outer_item_is_tried_again(
        tmp_path, group):
    """F1: in the outer item, the group's item (or line, or run) whose send may have happened, the group's error output
    handled; the outer item is tried again because second failed: send is not sent again for it."""
    ran, _, _, key = ran_with_send_lost_and_second_failing(tmp_path, group)

    assert runs_of(tmp_path, key) == 1, starts(tmp_path)


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("group", GROUPS)
def test_f1_a_handled_group_item_that_may_have_happened_still_needs_you_after_its_outer_item_is_tried_again(
        tmp_path, group):
    """F1: as above. After the run, the group (as the outer item kept it) still reports its item as needing you, with
    what may have happened and when (when send began sending): its error output's entry says so, and where the group
    keeps a record of each item (a Loop, a Merger set to each line as it finishes) that record says "needs you"."""
    ran, reporter, noun, key = ran_with_send_lost_and_second_failing(tmp_path, group)

    kept_by = kept(tmp_path, f"each/items/1/{reporter}/outputs.pickle") or {}
    entries = failed_entries(kept_by.get("error"), noun)
    said = entries.get(1, {}).get("needs_you", "")
    found = re.fullmatch(rf"{re.escape(what(key))} at {AT}", said)
    assert found, (said, entries)
    assert found[1] in sent_between(tmp_path, key), (found[1], sent_between(tmp_path, key))
    if reporter != "join":
        statuses = [r and r[1] for r in kept_by.get(ITEM_RESULTS) or []]
        assert statuses[0] == "needs you", statuses


# --- F3: carrying a Loop on by hand after its handled block began sending and the run ended there -------------------

SENDING_BLOCK = '''
import datetime as dt
import json
from pathlib import Path

from taskloom import Block, ports

FOLDER = Path(__FOLDER__)


def note(entry):
    with open(FOLDER / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\\n")


class Sending(Block):
    type_id = "test.sending"
    title = "Sending"
    description = "A test block that begins sending, then, on its first run of what it got, holds until Stop."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx, input=None):
        key = f"send/{input}"
        journal = FOLDER / "journal.jsonl"
        seen = journal.read_text(encoding="utf-8").splitlines() if journal.exists() else []
        first = not any(json.loads(line).get("key") == key and json.loads(line)["at"] == "start" for line in seen)
        note({"at": "start", "key": key})
        before = dt.datetime.now()
        ctx.began_sending(f"send for {input} may already have been sent")
        note({"at": "sending", "key": key, "from": before.isoformat(), "to": dt.datetime.now().isoformat()})
        ctx.log("began sending")
        if first:
            ctx.wait(600)  # (ends at Stop; a crash kills the run meanwhile)
        return {"output": input}
'''
SENT = "send for i1 may already have been sent"


def sending_loop(env):
    """manual -> make (the item i1) -> each (a Loop, go on with the others); inside it send (test.sending), its error
    output going to h."""
    path = home_of(env.root).blocks_dir / "sending.py"
    path.write_text(textwrap.dedent(SENDING_BLOCK).replace("__FOLDER__", repr(str(env.root))), encoding="utf-8")
    return write_flow(env.root, {
        **items_of(["i1"]), "each": loop(mode="G"),
        "send": {"type": "test.sending", "inside": "each", "ui": {"x": 300, "y": 100}},
        "h": python("output = 'handled'", x=600, y=300, inside="each"),
    }, [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result", "send.error -> h.input"])


def stopped_while_sending(env, flow) -> tuple[int, dt.datetime, dt.datetime]:
    """Run the flow through the engine and press Stop once send began sending: (that run, when it began, ended)."""
    cancel = threading.Event()

    def stop(event):
        if event["event"] == "log" and event.get("block") == "send" and "began sending" in event.get("message", ""):
            cancel.set()

    begun = dt.datetime.now()
    ran = run(env.root, flow, clock=None, cancel=cancel, sinks=(stop,))
    assert cancel.is_set() and ran.status == "cancelled", (ran.status, starts(env.root))
    return ran.run_id, begun, dt.datetime.now()


def crashed_while_sending(env, flow) -> tuple[int, dt.datetime, dt.datetime]:
    """`taskloom run` the flow and kill its process once send began sending: (that run, when it began, was killed)."""
    begun = dt.datetime.now()
    proc, log = start(env, flow)
    try:
        give_up = time.monotonic() + 90
        while proc.poll() is None and time.monotonic() < give_up and not [
                e for e in journal(env.root) if e["at"] == "sending"]:
            time.sleep(0.02)
    finally:
        proc.kill()
        proc.wait(30)
    assert [e for e in journal(env.root) if e["at"] == "sending"], (
        "send never began sending:\n" + log.read_text(encoding="utf-8")[-3000:])
    return env.last_run()[0], begun, dt.datetime.now()


ENDED = {"Stop": stopped_while_sending, "a crash": crashed_while_sending}


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("ended", list(ENDED))
def test_f3_carrying_a_loop_on_through_the_engine_after_its_handled_block_began_sending_is_refused_naming_it(
        env, ended):
    """F3: send (its error output going to h) began sending, and the run ended there (Stop, or a crash). The engine's
    run from the Loop, with the inputs of that run and neither repeat flag, refuses before anything runs, naming item
    1's send, what may have happened, when and the flags; send is not run again."""
    flow = sending_loop(env)
    earlier, begun, ended_at = ENDED[ended](env, flow)

    try:
        again = run(env.root, flow, clock=None, run_from="each", inputs_from=earlier)
    except ValueError as e:
        said = str(e).splitlines()
    else:
        said = None
    assert said is not None, (f"not refused: the run ended {again.status}, send started "
                              f"{runs_of(env.root, 'send/i1')} times")
    head = f"run #{earlier} has what may already have happened, and this run would do it again:"
    assert said[0] == head and said[-1] == CHECK, said
    assert len(said) == 3, said
    listed(said[1], "item 1, send", SENT, begun, ended_at)
    assert runs_of(env.root, "send/i1") == 1, starts(env.root)


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("ended", list(ENDED))
def test_f3_taskloom_run_from_the_loop_after_its_handled_block_began_sending_is_refused_naming_it_and_the_flags(
        env, ended):
    """F3: as above, `taskloom run --from each --inputs-from <that run>` without --repeat or --no-repeat is refused
    before a run is recorded (exit code 2), naming item 1's send, what may have happened, when and the flags; send is
    not run again."""
    flow = sending_loop(env)
    earlier, begun, ended_at = ENDED[ended](env, flow)

    result = cli(env, flow, "--from", "each", "--inputs-from", earlier)

    lines = refusal(result, earlier)
    assert len(lines) == 1, lines
    listed(lines[0], "item 1, send", SENT, begun, ended_at)
    assert runs_of(env.root, "send/i1") == 1, starts(env.root)
    assert env.last_run()[0] == earlier, "a run was recorded"
    assert result.returncode == EXIT_INVALID


# --- F3 through the editor: Run from this block on > Carry on, on the Loop --------------------------------------------

def stopped_in_the_editor(win, qtbot, tab, shop):
    """Run now; Stop is pressed while item 2's POST waits for its answer (as Q7 does). The run it was."""
    def stop_while_b_waits():
        win.run_flow(tab)
        qtbot.waitUntil(lambda: shop.bodies() == ["a", "b"], timeout=60_000)
        qtbot.wait(1000)
        win.stop_action.trigger()  # Stop (Shift+F5)

    stopped = do(win, qtbot, tab, stop_while_b_waits)
    assert stopped.run is not None and stopped.status != "success", stopped
    return stopped


def crashed_in_the_editor(win, qtbot, tab, shop):
    """Run now; the run process is killed while item 2's POST waits for its answer, and the run is loaded with Load run
    state (as Q5 does). The run it was."""
    died = crash(win, qtbot, tab, lambda: shop.bodies() == ["a", "b"])
    shop.released.set()
    load_state(win, qtbot, died.run)
    return died


EDITOR_ENDS = {"Stop": stopped_in_the_editor, "a crash": crashed_in_the_editor}


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("ended", list(EDITOR_ENDS))
def test_f3_carrying_a_loop_on_in_the_editor_after_its_handled_post_began_sending_asks_before_sending_it_again(
        win, qtbot, tmp_path, shop, ended):
    """F3 through the editor: a Loop over a, b, c, one at a time; post sends its item to /orders, its error output going
    to a block inside the item (tests/test_outcomes_editor_mutants.py's handled_loop_flow). The run ends (Stop, or a
    crash) while item 2's POST waits for its answer. Right-click the Loop > Run from this block on > Carry on: before
    anything is sent it asks about item 2's POST, what may have happened, when and in which run; Cancel: nothing is
    sent."""
    shop.on("/orders", HOLD, 200, body="b")
    tab = win.open_flow(handled_loop_flow(tmp_path, shop))
    before = now()
    first = EDITOR_ENDS[ended](win, qtbot, tab, shop)
    after = now()
    sent = shop.count()

    step, asked = from_the_loop(win, qtbot, tab, CARRY_ON, CANCEL, seen=shop.count)

    assert asked and f"{LOOP} did not finish all its items in run #{first.run}" in asked[0]["text"], asked
    assert len(asked) == 2, (f"not asked before sending again; sent again: {shop.bodies()[sent:]}", asked)
    asks_to_send_again(asked[1], first.run, shop.what(), minutes(before, after), items=(2,))
    assert asked[1]["seen"] == sent, "something was sent before the answer"
    assert step.run is None and shop.count() == sent, (step, shop.bodies())
