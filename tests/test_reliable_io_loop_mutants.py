"""Stage 7a, gate 6: what mutation testing found unchecked about a Loop's items (docs/promises/reliable-io.yaml RL-1 to
RL-4) and carrying on from a Loop (RL-17): the Loop's Log lines as it starts and ends (the guide's Loop section names
them), its error, its history and its outputs at its end, which items run again or keep their results, and what a
carried-on run takes from the run it carries on from (its tables too, also once that run's folder is gone).

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, mostly on its fake clock, with its
test block test.step, which notes each of its runs in a journal: its key is "<block>/<what it got>"), the `taskloom`
command, and the editor window (the `win` fixture, real clicks) for the carry-on question."""

import os
import shutil
import threading
from collections import Counter
from pathlib import Path

import pytest
import yaml
from test_group_modes import (LOOP, MANUAL, WATCHDOG, home_of, in_background, loop_flow, plan, python, rounds, run,
                              starts, step, wait_for, write_flow)

from taskloom.history import History

# --- helpers ----------------------------------------------------------------------------------------------------------


def history(folder: Path, run_id: int) -> dict:
    """Each block's row in the run history of run `run_id` (status, attempts, error, summary, ...)."""
    kept = History(home_of(folder).history_db)
    try:
        return kept.blocks(run_id)
    finally:
        kept.close()


def lines(ran, block: str) -> list[tuple[str, str]]:
    """The block's Log lines in the run: (level, message)."""
    return [(e["level"], e["message"]) for e in ran.logs(block)]


def stopped(folder: Path, flow: Path, held: list[str], **kw):
    """Run the flow in the background; once the test blocks' runs `held` (their keys, a key as often as it must have
    started by then, counting earlier runs; the last of each planned to hold) all started, press Stop; the run (Ran),
    once it ended."""
    cancel = threading.Event()
    thread, out = in_background(folder, flow, cancel=cancel, **kw)
    wait_for(lambda: not Counter(held) - Counter(starts(folder)), f"{held} to start", ran=out)
    cancel.set()
    thread.join(WATCHDOG)
    [ran] = out
    if isinstance(ran, BaseException):
        raise ran
    assert ran.status == "cancelled", ran.status
    return ran


# --- the Loop's Log lines as it starts and as it ends -----------------------------------------------------------------

@pytest.mark.invariant("RL-1")
@pytest.mark.parametrize("n, at_once, said, done", [(1, 1, "1 item, 1 at the same time", "1 item done"),
                                                    (2, 2, "2 items, 2 at the same time", "2 items done")],
                         ids=["one item", "two items"])
def test_a_loop_says_how_many_items_it_runs_as_it_starts_and_that_they_are_done_as_it_ends(tmp_path, n, at_once,
                                                                                           said, done):
    """The guide's Loop section: the Loop writes one Log line as it starts (`3 items, 2 at the same time`) and one as
    it ends, both INFO; one item is "1 item". It starts once (attempt 1, as the editor shows it running), and its done
    output fires (True) once every item has run."""
    flow = loop_flow(tmp_path, [f"i{k}" for k in range(1, n + 1)], at_once=at_once)

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert lines(ran, "each") == [("INFO", said), ("INFO", done)]
    assert [e["attempt"] for e in ran.events if e["event"] == "block_started" and e["block"] == "each"] == [1]
    assert ran.output("each", "done") is True


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("items, failing, said", [
    (["i1", "i2"], "i1", "2 items, 1 at the same time; item 2 keeps its result from run #{run}, where it succeeded"),
    (["i1", "i2", "i3"], "i2",
     "3 items, 1 at the same time; items 1 and 3 keep their results from run #{run}, where they succeeded"),
], ids=["one keeps its result", "two keep theirs"])
def test_carrying_on_from_a_loop_its_first_log_line_names_the_items_that_keep_their_results(tmp_path, items, failing,
                                                                                           said):
    """RL-17: run from the Loop on after an item failed (go on with the others), it carries on: the items that worked
    keep their results, and its first Log line says which, and from which run; the failed item runs from the block
    where it failed (its block before that, pre, is not run again)."""
    flow = loop_flow(tmp_path, items, inner=("pre", "work"), mode="G")
    plan(tmp_path, {f"work/{failing}": ["fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path)[before:] == [f"work/{failing}"]
    assert again.status == "success" and again.output("each", "results") == items
    assert ("INFO", said.format(run=first.run_id)) in lines(again, "each"), lines(again, "each")


@pytest.mark.invariant("RL-4")
def test_a_loop_inside_a_loop_tried_again_says_which_of_its_items_keep_their_results_from_the_try_before(tmp_path):
    """RL-4 (row L1 of tests/test_group_resume.py): outer item x's first try fails in its inner item x2; its try again
    runs only x2, and the inner Loop's first Log line in it says item 1 keeps its result from the try before."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['x', 'y']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")},
                 "ui": {"x": -300, "y": 0}},
        "parts": python("output = [input + '1', input + '2']", x=0, y=100, inside="each"),
        "inner": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")}, "inside": "each",
                  "ui": {"x": 300, "y": 100}},
        "s": step("s", x=600, y=200, inside="inner"),
        "after": python("output = input", x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> parts.input",
        "parts.output -> inner.items", "inner.item -> s.input", "s.output -> inner.result",
        "inner.results -> each.result", "each.results -> after.input"])
    plan(tmp_path, {"s/x2": ["fail", "fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["s/x1", "s/x2", "s/x2", "s/y1", "s/y2", "s/x2"]
    assert ran.status == "success"
    assert ("INFO", "[item 1/2] 2 items, 1 at the same time; item 1 keeps its result from the try before, where it "
                    "succeeded") in lines(ran, "inner"), lines(ran, "inner")


@pytest.mark.invariant("RL-1")
def test_stop_during_a_loop_names_the_items_it_stopped_and_those_not_run_and_its_history_counts_one_attempt(tmp_path):
    """RL-1: Stop while items 1 and 2 of 4 run (2 at the same time): the Loop's Log says "stopped: items 1 and 2
    stopped; 3 and 4 not run", and the run history records it stopped after 1 attempt. A block after it, run on its
    own with that run's inputs, is refused: the Loop was stopped there."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3", "i4"], at_once=2)
    plan(tmp_path, {"work/i1": ["hold"], "work/i2": ["hold"]})

    ran = stopped(tmp_path, flow, ["work/i1", "work/i2"])

    assert ("INFO", "stopped: items 1 and 2 stopped; 3 and 4 not run") in lines(ran, "each"), lines(ran, "each")
    each = history(tmp_path, ran.run_id)["each"]
    assert (each["status"], each["attempts"]) == ("cancelled", 1), each
    with pytest.raises(ValueError, match=f"each was cancelled in run #{ran.run_id}"):
        run(tmp_path, flow, only="after", inputs_from=ran.run_id)


@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("condition, said, results", [
    ("value != 'i2'", "nothing reached each.result for item 2 (from work.output): its result is None",
     ["i1", None, "i3"]),
    ("value == 'i2'", "nothing reached each.result for items 1, 3 (from work.output): their results are None",
     [None, "i2", None]),
], ids=["one item", "two items"])
def test_items_whose_result_nothing_reached_are_named_in_a_warning_as_the_loop_ends(tmp_path, condition, said,
                                                                                   results):
    """The guide's Loop section: what reaches result is what the item gives back. Inside the Loop an If sends some
    items away from result: the Loop still succeeds (their results are None), and warns once, as it ends, naming
    them and where result comes from."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2', 'i3']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "cond": {"type": "logic.if", "config": {"condition": condition}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "work": step("work", x=300, y=100, inside="each"),
        "after": python("output = input", x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> cond.value",
        "cond.true -> work.input", "work.output -> each.result", "each.results -> after.input"])

    ran = run(tmp_path, flow)

    assert ran.status == "success" and ran.output("each", "results") == results
    assert lines(ran, "each") == [("INFO", "3 items, 1 at the same time"), ("WARNING", said), ("INFO", "3 items done")]


# --- the Loop's error, history and outputs when items failed ---------------------------------------------------------

@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("mode, failing, error", [
    ("G", ["i1", "i3"], "2 of 3 items failed: item 1 (work failed: RuntimeError: work/i1 failed on run 1), item 3 "
                        "(work failed: RuntimeError: work/i3 failed on run 1)"),
    ("S", ["i3"], "1 of 3 items failed: item 3 (work failed: RuntimeError: work/i3 failed on run 1)"),
], ids=["go on with the others", "stop, the last item failing"])
def test_a_loop_whose_items_failed_says_which_and_why_in_its_error_and_counts_one_attempt(tmp_path, mode, failing,
                                                                                         error):
    """RL-1, RL-2 and the guide's example (`2 of 5 items failed: item 2 (load failed: …), item 4 (load failed: …); 1
    not run`): the Loop's error lists the failed items with their errors, says how many were not run only when some
    were not, and counts one attempt (its error output and the run history). Its error goes to the block handling it
    (so the run succeeds). Go on with the others: its results hold the items that worked, and its done fires."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], handler=True, mode=mode)
    plan(tmp_path, {f"work/{item}": ["fail"] for item in failing})

    ran = run(tmp_path, flow)

    got = ran.output("each", "error")
    assert (got["error"], got["attempts"]) == (error, 1), got
    each = history(tmp_path, ran.run_id)["each"]
    assert (each["status"], each["attempts"]) == ("failed", 1), each
    if mode == "G":
        assert ran.output("each", "results") == ["i2"] and ran.output("each", "done") is True


def typed_items_flow(folder: Path, typed: dict, mode: str) -> Path:
    """manual -> each (a Loop whose items are a value typed for it); inside each: work (a test block); handler gets
    each's error (so the run succeeds when the Loop fails)."""
    return write_flow(folder, {
        "manual": MANUAL,
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds(mode)}, "inputs": {"items": typed},
                 "ui": {"x": -300, "y": 0}},
        "work": step("work", x=0, y=100, inside="each"),
        "handler": python("output = input", x=1500, y=300),
    }, ["manual.start -> each.after", "each.item -> work.input", "work.output -> each.result",
        "each.error -> handler.input"])


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("mode", ["S", "G"], ids=["stop", "go on with the others"])
def test_a_loop_given_its_items_as_a_typed_value_fails_naming_them_in_its_log_when_an_item_fails(tmp_path, mode):
    """RL-1, RL-2 with the Loop's items typed on the canvas (a list): item 2 fails; the Loop fails as usual, its
    error output says so, and its Log's error names its items as typed."""
    flow = typed_items_flow(tmp_path, {"type": "list", "value": "i1, i2"}, mode)
    plan(tmp_path, {"work/i2": ["fail"]})

    ran = run(tmp_path, flow)

    assert history(tmp_path, ran.run_id)["each"]["status"] == "failed"
    assert ran.output("each", "error")["error"].startswith("1 of 2 items failed: item 2 (work failed: ")
    errors = [message for level, message in lines(ran, "each") if level == "ERROR"]
    assert any('\n  items ← typed list: [ "i1", "i2" ]' in message for message in errors), errors


@pytest.mark.invariant("RL-1")
def test_a_loop_whose_typed_items_are_no_list_fails_before_any_item_naming_them_and_counting_no_attempt(tmp_path):
    """The guide: items that are not a list (or a table) fail the Loop, saying it needs a list. Typed as a text, the
    Loop fails before it starts an item (0 attempts, in its error output and the run history), its Log naming the
    value typed."""
    flow = typed_items_flow(tmp_path, {"type": "text", "value": "i1"}, "S")

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == []
    got = ran.output("each", "error")
    assert got["attempts"] == 0 and "a Loop runs once per item of a list" in got["error"], got
    each = history(tmp_path, ran.run_id)["each"]
    assert (each["status"], each["attempts"]) == ("failed", 0), each
    errors = [message for level, message in lines(ran, "each") if level == "ERROR"]
    assert any("\n  items ← typed text: i1" in message for message in errors), errors


# --- At the same time written with a placeholder ----------------------------------------------------------------------

@pytest.mark.invariant("RL-1")
def test_at_the_same_time_may_be_a_flow_parameter(tmp_path):
    """At the same time is a setting like any other: `{{n}}` takes the flow parameter n."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], at_once="{{n}}")
    written = yaml.safe_load(flow.read_text(encoding="utf-8"))
    flow.write_text(yaml.safe_dump({"params": {"n": {"type": "int", "value": 2}}, **written}, sort_keys=False),
                    encoding="utf-8")

    ran = run(tmp_path, flow)

    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2", "i3"]
    assert lines(ran, "each")[0] == ("INFO", "3 items, 2 at the same time")


@pytest.mark.invariant("RL-1")
def test_at_the_same_time_naming_the_loops_items_fails_saying_only_a_single_value_can_be_written_there(tmp_path):
    """`{{items}}` in At the same time names the Loop's own data input, which holds a list: the Loop fails, saying
    so, before any item starts."""
    flow = loop_flow(tmp_path, ["i1", "i2"], at_once="{{items}}")

    ran = run(tmp_path, flow)

    assert ran.status == "failed" and starts(tmp_path) == []
    assert ran.output("each", "error")["error"] == (
        "At the same time: {{items}}: the input items got a list, but only a single value (text, a number, a date or "
        "time, yes/no) can be written into a setting")


@pytest.mark.invariant("RL-1")
def test_at_the_same_time_may_be_a_stored_secret(env):
    """A setting may take a stored credential, `{{secret:CARD.key}}`: At the same time too (taskloom run)."""
    from tests.test_loop_container import per_item, read_json, run as cli_run

    env.set_secret("LOOP.at_once", "2")
    flow = per_item(env.root, ["a", "b"], "output = item.upper()", same_time="{{secret:LOOP.at_once}}")

    result, run_id = cli_run(env, flow)

    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert read_json(env.root / "report.json") == ["A", "B"]


# --- which items run again --------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("how", [{"run_from": "make"}, {"run_from": "each", "all_items": True}],
                         ids=["from a block before the Loop", "from the Loop with all items"])
def test_running_from_before_the_loop_or_with_all_items_runs_every_item_again(tmp_path, how):
    """RL-17: carrying on is for running from (or only) the Loop. Run from a block before it, or from it with all
    items (Run all again, --all-items), every item runs again, though all of them worked in the run it starts from."""
    flow = loop_flow(tmp_path, ["i1", "i2"])
    first = run(tmp_path, flow)

    again = run(tmp_path, flow, inputs_from=first.run_id, **how)

    assert starts(tmp_path) == ["work/i1", "work/i2"] * 2
    assert again.status == "success" and again.output("each", "results") == ["i1", "i2"]
    assert ("INFO", "2 items, 1 at the same time") in lines(again, "each"), lines(again, "each")


@pytest.mark.invariant("RL-17")
def test_a_loop_run_on_its_own_with_items_you_chose_then_stopped_carries_on_with_those_items(tmp_path):
    """RL-17: the Loop run on its own with items you chose (x1, x2: not what make gives) is stopped while x1 runs.
    Run on its own again from that run, it takes the same items (the ones it got there) and runs both."""
    flow = loop_flow(tmp_path, ["i1", "i2"])
    whole = run(tmp_path, flow)
    plan(tmp_path, {"work/x1": ["hold"]})
    chosen = stopped(tmp_path, flow, ["work/x1"], only="each", inputs_from=whole.run_id,
                     given={"items": "['x1', 'x2']"})
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, only="each", inputs_from=chosen.run_id)

    assert starts(tmp_path)[before:] == ["work/x1", "work/x2"]
    assert again.status == "success" and again.output("each", "results") == ["x1", "x2"]


@pytest.mark.invariant("RL-17")
def test_after_a_run_from_the_loop_was_stopped_a_block_after_it_is_not_run_with_what_was_made_from_older_data(
        tmp_path):
    """RL-17 with a re-run's rule: a run from the Loop on (all items again) is stopped while its first item runs; the
    blocks after the Loop did not run in it. Running only the last block from that run is refused: the block before
    it holds what it made from the older data of the run that one started from."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "work": step("work", x=0, y=100, inside="each"),
        "after": python("output = input", x=1500), "final": python("output = input", x=1800),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> work.input",
        "work.output -> each.result", "each.results -> after.input", "after.output -> final.input"])
    whole = run(tmp_path, flow)
    plan(tmp_path, {"work/i1": ["ok", "hold"]})
    halted = stopped(tmp_path, flow, ["work/i1", "work/i1"], run_from="each", inputs_from=whole.run_id,
                     all_items=True)

    with pytest.raises(ValueError):
        run(tmp_path, flow, only="final", inputs_from=halted.run_id)


@pytest.mark.invariant("RL-17")
def test_after_running_all_items_again_was_stopped_carrying_on_runs_the_items_not_run_from_their_start(tmp_path):
    """RL-17: run 1 (go on with the others): items 1 and 2 worked, item 3 failed in its block b. Run 2 runs all items
    again from the Loop and is stopped while item 1 runs: items 2 and 3 did not run in it. Carrying on from run 2,
    every item runs, items 2 and 3 from their start: what they did in run 1 is not what run 2 left."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], inner=("a", "b"), mode="G")
    plan(tmp_path, {"b/i3": ["fail"], "a/i1": ["ok", "hold"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    halted = stopped(tmp_path, flow, ["a/i1", "a/i1"], run_from="each", inputs_from=first.run_id, all_items=True)
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="each", inputs_from=halted.run_id)

    assert starts(tmp_path)[before:] == ["a/i1", "b/i1", "a/i2", "b/i2", "a/i3", "b/i3"]
    assert again.status == "success" and again.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-17")
def test_an_item_that_worked_when_carried_on_is_said_to_be_old_once_a_block_it_took_from_gives_something_else(
        tmp_path):
    """RL-17 (and the guide: the Log says how many of the items kept were made with what a block outside gave before
    it ran again): each item is fetched, with the rate the block rates gives (10), then saved. Run 1 (go on with the
    others): items 2 and 3 fail in save. Run 2 carries the Loop on: item 2's save works, with what its fetch made in
    run 1; item 3's fails again. Then rates runs on its own and gives 20. Carrying the Loop on from there keeps items
    1 and 2, both made with the 10, and its Log says so of both."""
    rate = tmp_path / "rate.txt"
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2', 'i3']", inputs=(), x=-600),
        "rates": python(f"output = open({str(rate)!r}, encoding='utf-8').read()", inputs=(), x=-600, y=300),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("G")}, "ui": {"x": -300, "y": 0}},
        "fetch": python("output = input", inputs=("input", "rate"), x=0, y=100, inside="each"),
        "save": step("save", x=300, y=100, inside="each"),
    }, ["manual.start -> make.after", "manual.start -> rates.after", "make.output -> each.items",
        "each.item -> fetch.input", "rates.output -> fetch.rate", "fetch.output -> save.input",
        "save.output -> each.result"])
    rate.write_text("10", encoding="utf-8")
    plan(tmp_path, {"save/i2": ["fail"], "save/i3": ["fail", "fail"]})
    first = run(tmp_path, flow)
    second = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)
    assert starts(tmp_path) == ["save/i1", "save/i2", "save/i3", "save/i2", "save/i3"]
    rate.write_text("20", encoding="utf-8")
    rates_alone = run(tmp_path, flow, only="rates", inputs_from=second.run_id)
    assert rates_alone.status == "success"

    again = run(tmp_path, flow, run_from="each", inputs_from=rates_alone.run_id)

    assert again.status == "success" and starts(tmp_path)[5:] == ["save/i3"]
    ran_in = f"run #{rates_alone.run_id}"
    assert lines(again, "each")[1] == (
        "INFO", f"3 items, 1 at the same time; items 1 and 2 keep their results from {ran_in}, where they succeeded; 2 "
                f"of them keep results made with what rates gave before it ran again in {ran_in}: run all again "
                "(--all-items) to make them with the new"), lines(again, "each")


# --- what a carried-on item takes from the run it carries on from -----------------------------------------------------

@pytest.mark.invariant("RL-17")
def test_carrying_on_a_block_inside_whose_results_were_not_kept_runs_again_and_the_log_says_so(tmp_path):
    """RL-17 and the guide (`load runs again: its results were not kept`): item 1 failed in work; its blocks hold
    (whose output cannot be saved: an open lock) and side worked. Carrying on, work runs again, hold runs again and
    the Log says so, side keeps its result and does not run again."""
    noted = tmp_path / "hold.txt"
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "work": step("work", x=0, y=100, inside="each"),
        "hold": python(f"import threading\nopen({str(noted)!r}, 'a', encoding='utf-8').write('x')\n"
                       "output = threading.Lock()", x=0, y=250, inside="each"),
        "side": step("side", x=0, y=400, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> work.input",
        "each.item -> hold.input", "each.item -> side.input", "side.output -> each.result"])
    plan(tmp_path, {"work/i1": ["fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed" and Counter(starts(tmp_path)) == {"work/i1": 1, "side/i1": 1}
    assert noted.read_text(encoding="utf-8") == "x"

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert again.status == "success" and Counter(starts(tmp_path)) == {"work/i1": 2, "side/i1": 1}
    assert noted.read_text(encoding="utf-8") == "xx"
    assert ("INFO", "[item 1/1] hold runs again: its results were not kept") in lines(again, "hold"), \
        lines(again, "hold")


NOTE = "open({ran!r}, 'a', encoding='utf-8').write(f'{what} {{item}}\\n')\n"
LETTERS = ("def letter(t):\n    if isinstance(t, Table):\n        t = t.scan().collect()\n"
           "    return list(t['letter'])[0]\noutput = [letter(t) for t in input]")


def tables_flow(folder: Path) -> Path:
    """manual -> make (a, b, c) -> each (go on with the others) -> after (the letter in each of its results); inside
    each: tab (a table of the item) -> use (fails while fail_<item> is there; gives the table on). tab and use note
    each run in ran.txt ("tab a")."""
    ran = str(folder / "ran.txt")
    fail = str(folder / "fail_")
    return write_flow(folder, {
        "manual": MANUAL, "make": python("output = ['a', 'b', 'c']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("G")}, "ui": {"x": -300, "y": 0}},
        "tab": python(NOTE.format(ran=ran, what="tab") + "output = pl.DataFrame({'letter': [item]})",
                      inputs=("item",), x=0, y=100, inside="each"),
        "use": python(NOTE.format(ran=ran, what="use") + "import os\n"
                      f"if os.path.exists({fail!r} + item):\n    raise ValueError('no data for ' + item)\n"
                      "output = table", inputs=("table", "item"), x=300, y=100, inside="each"),
        "after": python(LETTERS, x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> tab.item", "tab.output -> use.table",
        "each.item -> use.item", "use.output -> each.result", "each.results -> after.input"])


def noted(folder: Path) -> list[str]:
    path = folder / "ran.txt"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def cannot_link(source, target, *args, **kw):
    raise OSError("hard links are not supported here")


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("links", [True, False], ids=["hard links", "a disk without hard links"])
def test_carrying_on_from_a_loop_whose_items_gave_tables_keeps_them_also_once_that_runs_folder_is_gone(
        tmp_path, monkeypatch, links):
    """RL-17 with tables: items a and b gave a table each, c failed in use after its tab gave one. Carrying on, only
    c's use runs (a and b keep their results, c's tab its table), and after gets the three tables. The carried run
    holds those tables itself (hard-linked, or copied where the disk has no hard links): once the folder of the run
    it carried on from is gone, a block after the Loop still runs from it."""
    if not links:
        monkeypatch.setattr(os, "link", cannot_link)
    flow = tables_flow(tmp_path)
    (tmp_path / "fail_c").write_text("", encoding="utf-8")
    first = run(tmp_path, flow, clock=None)
    assert first.status == "failed" and first.output("after", "output") == ["a", "b"]
    (tmp_path / "fail_c").unlink()
    before = len(noted(tmp_path))

    again = run(tmp_path, flow, clock=None, run_from="each", inputs_from=first.run_id)

    assert noted(tmp_path)[before:] == ["use c"]
    assert again.status == "success" and again.output("after", "output") == ["a", "b", "c"]
    shutil.rmtree(home_of(tmp_path).runs_dir / str(first.run_id))
    after = run(tmp_path, flow, clock=None, only="after", inputs_from=again.run_id)
    assert after.status == "success" and after.output("after", "output") == ["a", "b", "c"]


@pytest.mark.invariant("RL-17")
def test_carrying_on_an_item_whose_result_table_is_gone_runs_it_again(tmp_path):
    """RL-17: an item keeps its result only while its table is there. Item a's table (its tab gave it, its use passed
    it on as its result) was deleted from the run carried on from: carrying on, item a runs again, and c's use; after
    gets the three tables."""
    flow = tables_flow(tmp_path)
    (tmp_path / "fail_c").write_text("", encoding="utf-8")
    first = run(tmp_path, flow, clock=None)
    assert first.status == "failed"
    (tmp_path / "fail_c").unlink()
    gone = list((home_of(tmp_path).runs_dir / str(first.run_id) / "each" / "items" / "1").rglob("*.parquet"))
    assert len(gone) == 1, gone
    for path in gone:
        path.unlink()
    before = len(noted(tmp_path))

    again = run(tmp_path, flow, clock=None, run_from="each", inputs_from=first.run_id)

    assert noted(tmp_path)[before:] == ["tab a", "use a", "use c"]
    assert again.status == "success" and again.output("after", "output") == ["a", "b", "c"]


@pytest.mark.invariant("RL-17")
def test_carrying_on_from_a_loop_whose_items_are_tables_runs_only_the_item_that_did_not_finish(tmp_path):
    """RL-17 with items that are tables (make gives a list of two): item b failed; fixed, carrying on runs only item b
    (item a worked: it keeps its result), and after gets both."""
    ran = str(tmp_path / "ran.txt")
    fail = str(tmp_path / "fail_")
    flow = write_flow(tmp_path, {
        "manual": MANUAL,
        "make": python("output = [pl.DataFrame({'letter': ['a']}), pl.DataFrame({'letter': ['b']})]", inputs=(),
                       x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("G")}, "ui": {"x": -300, "y": 0}},
        "use": python("import os\nletter = list(item.scan().collect()['letter'])[0]\n"
                      f"open({ran!r}, 'a', encoding='utf-8').write(f'use {{letter}}\\n')\n"
                      f"if os.path.exists({fail!r} + letter):\n    raise ValueError('no data for ' + letter)\n"
                      "output = item", inputs=("item",), x=0, y=100, inside="each"),
        "after": python(LETTERS, x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> use.item",
        "use.output -> each.result", "each.results -> after.input"])
    (tmp_path / "fail_b").write_text("", encoding="utf-8")
    first = run(tmp_path, flow, clock=None)
    assert first.status == "failed" and noted(tmp_path) == ["use a", "use b"]
    (tmp_path / "fail_b").unlink()

    again = run(tmp_path, flow, clock=None, run_from="each", inputs_from=first.run_id)

    assert again.status == "success" and again.output("after", "output") == ["a", "b"]
    assert noted(tmp_path)[2:] == ["use b"]


# --- the carry-on question in the editor ------------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
def test_the_carry_on_question_belongs_to_the_editor_window_and_enter_answers_it_with_carry_on(win, qtbot, tmp_path):
    """RL-17 in the editor: item 2 of 2 failed; fixed, Run from this block on on the Loop asks whether to carry on.
    The question is the editor window's own (kept over it, not a window of its own a user could lose behind it), and
    Enter answers it with its default, Carry on: item 2 runs from its failed block (save), then report."""
    from tests.test_carry_on import flag, opened, ran, reported, results, run_from_the_loop, the_question, unflag
    from tests.test_load_state import ENTER
    from tests.test_rerun_carries_on import run_now

    flag(tmp_path, "fail", 2)
    tab = opened(win, tmp_path, 2)
    first = run_now(win, qtbot, tab)
    assert first.run is not None and first.status == "failed", (first, win.message_boxes)
    unflag(tmp_path, "fail", 2)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, ENTER)

    the_question(asked, first.run, 1, 2, failed=1, stopped=0, not_run=0)
    assert asked[0]["owner"] is win, asked[0]["owner"]
    assert step.run is not None and step.status == "success", step
    assert ran(tmp_path)[before:] == ["save 2", "report"]
    assert reported(tmp_path) == results(2)
