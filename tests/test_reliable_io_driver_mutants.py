"""Stage 7a, gate 6: what mutation run 2 left uncaught in the one driver of a group's rounds (engine._Group and the
runner's parts that start, wait for and end the tries of a Loop's items, a Splitter's lines and a Merger's each-line
runs) and in rounds.py. Each test protects a promise of docs/promises/reliable-io.yaml (RL-1 to RL-4, RL-6 to RL-10)
or a Log line docs/guide.md names. Through the engine's run only (engine.run_flow, as tests/test_group_modes.py runs
it), the items' work done by the test block of that module (each run of it noted in a journal under the key
"<block>/<what it got>")."""

import datetime as dt
import re
import threading
import time

import pytest
from fakeclock import FakeClock
from test_group_log import stopped_within, try_lines
from test_group_modes import (LOOP, MANUAL, MERGER, SPLITTER, WATCHDOG, block_statuses, each_line_flow,
                              failed_entries, go, home_of, in_background, journal, lines_flow, loop_flow, plan,
                              python, rounds, run, starts, step, wait_for, write_flow)
from test_group_resume import ITEM_RESULTS, kept


def said(ran, block: str, start: str = "") -> list[tuple[str, str]]:
    """(level, message) of the block's Log lines (those starting with `start`), in order."""
    return [(e["level"], e["message"]) for e in ran.logs(block) if e["message"].startswith(start)]


def progress(ran, block: str) -> list[tuple[int, int, int]]:
    """(done, of, running) of each progress event of the block (what its node on the canvas shows), in order."""
    return [(e["done"], e["of"], e["running"]) for e in ran.events
            if e["event"] == "progress" and e.get("block") == block]


def ended(folder, key: str) -> bool:
    return ends(folder, key) > 0


def ends(folder, key: str) -> int:
    """How many runs of the key ended, by the journal."""
    return sum(e["at"] == "end" and e["key"] == key for e in journal(folder))


def real_span(folder) -> float:
    """Real seconds from the first run's end to the last run's start, by the journal."""
    entries = journal(folder)
    return [e["real"] for e in entries if e["at"] == "start"][-1] - next(e["real"] for e in entries if e["at"] == "end")


# --- Stop: what the Log says of the items it stopped and those it left not run (RL-8) ------------------------------

@pytest.mark.invariant("RL-8")
def test_stop_with_one_item_running_says_that_item_stopped_and_the_three_others_not_run(tmp_path):
    """RL-8: go on with the others, one at a time, 4 items; Stop while item 1 runs: one Log line, at INFO, says item 1
    (one item: "item") stopped and 2, 3 and 4 not run; no line says item 1 failed."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3", "i4"], mode="G")
    plan(tmp_path, {"work/i1": ["hold"]})

    ran = stopped_within(tmp_path, flow, lambda events: starts(tmp_path) == ["work/i1"])

    assert said(ran, "each", "stopped") == [("INFO", "stopped: item 1 stopped; 2, 3 and 4 not run")]
    assert try_lines(ran.events) == []


@pytest.mark.invariant("RL-8")
def test_stop_while_a_merger_waits_for_its_next_line_ends_the_run_at_once_and_says_nothing_was_stopped(tmp_path):
    """RL-8: a Merger set to each line as it finishes; line l1's run worked, line l2 still runs (held) when Stop comes:
    the Merger, waiting for that line with no run of its own going, ends at once; it stopped no run, so its Log has
    no "stopped" line."""
    flow = each_line_flow(tmp_path, 2)
    plan(tmp_path, {"l2/None": ["hold"]})

    ran = stopped_within(tmp_path, flow, lambda events: "l2/None" in starts(tmp_path) and ended(tmp_path, "work/i1"))

    assert said(ran, "merge", "stopped") == []
    assert sorted(starts(tmp_path)) == ["l1/None", "l2/None", "work/i1"]


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-8")
def test_stop_after_a_merger_run_failed_says_the_line_that_got_no_run_was_not_run(tmp_path):
    """RL-1, RL-8: a Merger set to each line as it finishes, If one fails "stop" (as it is added); 3 lines one after
    another: line l1's run fails at once; l2 takes a second, so it arrives after that and gets no run; Stop while l3
    runs. The Merger's Log says l1 arrived and its run started, l2 arrived and gets no run as a run failed; then one
    INFO line: run l2 not run."""
    flow = each_line_flow(tmp_path, 3)
    plan(tmp_path, {"work/i1": ["fail"], "l2/None": ["sleep:1"], "l3/None": ["hold"]})

    ran = stopped_within(tmp_path, flow, lambda events: "l3/None" in starts(tmp_path))

    lines = said(ran, "merge")
    assert ("INFO", "l1 arrived: its run starts") in lines, lines
    assert ("INFO", "l2 arrived: it gets no run, as a run failed") in lines, lines
    assert said(ran, "merge", "stopped") == [("INFO", "stopped: run l2 not run")]
    assert "work/i2" not in starts(tmp_path)


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-8")
def test_a_line_that_fails_as_stop_comes_is_not_tried_again_as_the_run_was_stopped(tmp_path):
    """RL-3, RL-8: lines one after another, try again after the others (a wait of an hour); line f1 is f1, then a1
    (fails) and x1 (takes a second, ending after Stop); Stop while x1 runs: line f1's try failed, and its line (ERROR)
    says it is not tried again as the run was stopped; then one line: line f1 stopped, l2 not run. l2 never ran."""
    split = {"lines_run": "one after another", **rounds("T", wait="1h")}
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": split, "ui": {"x": -300, "y": 0}},
        "f1": step("f1", gives="g1", y=-100), "a1": step("a1", x=300, y=-200), "x1": step("x1", x=300, y=0),
        "l2": step("l2", y=300),
    }, ["manual.start -> split.after", "split.lines -> f1.input", "split.lines -> l2.input", "f1.output -> a1.input",
        "f1.output -> x1.input"])
    plan(tmp_path, {"a1/g1": ["fail"], "x1/g1": ["sleep:1"]})

    ran = stopped_within(tmp_path, flow, lambda events: "x1/g1" in starts(tmp_path) and ended(tmp_path, "a1/g1"))

    tries = said(ran, "split", "[line ")
    assert len(tries) == 1 and tries[0][0] == "ERROR", tries
    assert re.fullmatch(r"\[line f1\] try 1 of 3 failed: a1 failed: .*a1/g1 failed on run 1; not tried again: "
                        r"the run was stopped", tries[0][1]), tries
    assert said(ran, "split", "stopped") == [("INFO", "stopped: line f1 stopped; l2 not run")]
    assert "l2/None" not in starts(tmp_path)


@pytest.mark.invariant("RL-8")
def test_stop_on_lines_one_after_another_says_the_running_line_stopped_and_ends_the_others_as_stopped(tmp_path):
    """RL-8: a Splitter's 3 lines one after another; Stop while l1 runs: one INFO line says line l1 stopped, l2 and l3
    not run; none says a line failed; l2 and l3 end as stopped (cancelled), not as skipped after a failure."""
    flow = lines_flow(tmp_path, 3, lines_run="one after another")
    plan(tmp_path, {"l1/None": ["hold"]})

    ran = stopped_within(tmp_path, flow, lambda events: starts(tmp_path) == ["l1/None"])

    assert said(ran, "split", "stopped") == [("INFO", "stopped: line l1 stopped; l2 and l3 not run")]
    assert said(ran, "split", "[line ") == []
    statuses = block_statuses(tmp_path, ran.run_id)
    assert (statuses.get("l2"), statuses.get("l3")) == ("cancelled", "cancelled"), statuses
    assert starts(tmp_path) == ["l1/None"]


# --- the Log lines of tries and the give-up time (RL-6, RL-7) -------------------------------------------------------

@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-7")
def test_a_try_ending_after_the_give_up_time_says_so_and_the_give_up_line_comes_once_as_an_error(tmp_path):
    """RL-7: give up after 10 minutes, a wait of 0; item 1's second try takes 15 minutes and fails: its line (ERROR)
    says it is not tried again as the give-up time has come; then one line, at ERROR, says the Loop gave up, item 1
    (one item: "item") still failing; never a second such line."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="0", give_up="10m")
    plan(tmp_path, {"work/i1": ["fail", "takefail:900"]})

    ran = run(tmp_path, flow)

    last = try_lines(ran.events)[-1]
    assert last[0] == "ERROR" and re.fullmatch(r"\[item 1/1\] try 2 of 3 failed: .*work/i1 failed on run 2; not tried "
                                               r"again: the give-up time has come", last[1]), last
    gave_up = said(ran, "each", "gave up")
    assert len(gave_up) == 1 and gave_up[0][0] == "ERROR", gave_up
    assert re.fullmatch(r"gave up at \d\d:\d\d:\d\d \(Give up after 10 minutes\): no new try starts; item 1 still "
                        r"failing", gave_up[0][1]), gave_up
    assert starts(tmp_path) == ["work/i1", "work/i1"]


@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-6")
def test_go_on_writes_one_error_line_for_the_failed_item_only_with_its_blocks_failure(tmp_path):
    """RL-2, RL-6: go on with the others, item 2 of 3 fails: the Loop writes one line, at ERROR, for item 2 only (none
    for the items that worked): "[item 2/3] failed: work failed: <its error>; the others go on". The error output
    gives the same why."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="G", handler=True)
    plan(tmp_path, {"work/i2": ["fail"]})

    ran = run(tmp_path, flow)

    lines = try_lines(ran.events)
    assert len(lines) == 1 and lines[0][0] == "ERROR", lines
    found = re.fullmatch(r"\[item 2/3\] failed: (work failed: (\w+: )?work/i2 failed on run 1); the others go on",
                         lines[0][1])
    assert found, lines
    assert failed_entries(ran.output("each", "error"), "item")[2]["error"] == found.group(1)


@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-6")
def test_a_failed_each_line_run_names_its_line_in_why_it_failed(tmp_path):
    """RL-2, RL-6: a Merger set to each line as it finishes, go on with the others; the run for line l1 fails: the
    Merger's line (ERROR) says "[line l1] failed: work failed for line l1: <its error>; the others go on", and its
    error output lists line l1 with that why."""
    flow = each_line_flow(tmp_path, 2, mode="G")
    plan(tmp_path, {"work/i1": ["fail"]})

    ran = run(tmp_path, flow)

    lines = said(ran, "merge", "[line ")
    assert len(lines) == 1 and lines[0][0] == "ERROR", lines
    found = re.fullmatch(r"\[line l1\] failed: (work failed for line l1: (\w+: )?work/i1 failed on run 1); the "
                         r"others go on", lines[0][1])
    assert found, lines
    assert failed_entries(ran.output("merge", "error"), "line")[1]["error"] == found.group(1)
    assert sorted(starts(tmp_path)) == ["l1/None", "l2/None", "work/i1", "work/i2"]


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-6")
def test_a_failed_line_in_stop_skips_the_lines_not_started_and_running_a_block_after_one_says_why_not(tmp_path):
    """RL-1, RL-6: a Splitter's 3 lines one after another, If one fails "stop"; line l2 is l2, then m2; l1 fails: one
    line (ERROR) says "[line l1] failed: l1 failed: <its error>; no new line starts"; the blocks of l2 and l3 are
    skipped, "not run: another line failed". Run only m2 from that run: refused, as something before it failed (not
    as if l2 had never been reached)."""
    split = {"lines_run": "one after another"}
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": split, "ui": {"x": -300, "y": 0}},
        "l1": step("l1", y=-200), "l2": step("l2", y=0), "m2": step("m2", x=300, y=0), "l3": step("l3", y=200),
    }, ["manual.start -> split.after", "split.lines -> l1.input", "split.lines -> l2.input", "split.lines -> l3.input",
        "l2.output -> m2.input"])
    plan(tmp_path, {"l1/None": ["fail"]})

    ran = run(tmp_path, flow)

    lines = said(ran, "split", "[line ")
    assert len(lines) == 1 and lines[0][0] == "ERROR", lines
    assert re.fullmatch(r"\[line l1\] failed: l1 failed: (\w+: )?l1/None failed on run 1; no new line starts",
                        lines[0][1]), lines
    skipped = {e["block"]: e.get("summary") for e in ran.events
               if e["event"] == "block_finished" and e.get("status") == "skipped"}
    assert skipped == dict.fromkeys(["l2", "m2", "l3"], "not run: another line failed"), skipped
    assert starts(tmp_path) == ["l1/None"]

    with pytest.raises(ValueError, match="^m2 would not run: something before it failed"):
        run(tmp_path, flow, only="m2", inputs_from=ran.run_id)


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-6")
def test_lines_in_try_again_say_each_try_that_worked(tmp_path):
    """RL-3, RL-6: a Splitter's 2 lines, try it again after the others; both work: the Splitter's Log has one INFO
    line for each, "[line l1] try 1 of 3 worked" and "[line l2] try 1 of 3 worked"."""
    flow = lines_flow(tmp_path, 2, mode="T")

    ran = run(tmp_path, flow)

    assert sorted(said(ran, "split", "[line ")) == [("INFO", "[line l1] try 1 of 3 worked"),
                                                   ("INFO", "[line l2] try 1 of 3 worked")]
    assert ran.status == "success" and ran.output("join", "value") == {"l1": "i1", "l2": "i2"}


# --- the Splitter's Log line (docs/guide.md: "3 lines at the same time, at most 2 at once: a, b, c") ----------------

@pytest.mark.invariant("RL-1")
@pytest.mark.parametrize("n, words", [(2, "2 lines at the same time: l1, l2"), (1, "1 line at the same time: l1")],
                         ids=["2 lines", "1 line"])
def test_the_splitter_says_how_many_lines_run_and_how_at_info(tmp_path, n, words):
    """The Splitter's one Log line (INFO), as the guide words it: its lines' count ("line" for one), how they run (no
    "at most" when not set) and their names."""
    flow = lines_flow(tmp_path, n)

    ran = run(tmp_path, flow)

    assert said(ran, "split") == [("INFO", words)]


@pytest.mark.invariant("RL-1")
def test_run_only_the_splitter_says_no_line_runs_only_it_runs(tmp_path):
    """The guide: run only the Splitter (from an earlier run): its Log line says "no line runs: only split runs"."""
    flow = lines_flow(tmp_path, 2)
    first = run(tmp_path, flow)

    ran = run(tmp_path, flow, only="split", inputs_from=first.run_id)

    assert [line for line in said(ran, "split") if not line[1].startswith("running only split")] == [
        ("INFO", "no line runs: only split runs")]
    assert sorted(starts(tmp_path)) == ["l1/None", "l2/None"]  # (the first run's only, at once: in either order)


@pytest.mark.invariant("RL-1")
def test_a_splitter_with_no_line_connected_says_no_line_runs(tmp_path):
    """A Splitter whose lines output is connected to nothing: its Log line says "no line runs", nothing more."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "split": {"type": SPLITTER, "config": {}, "ui": {"x": 0, "y": 0}}},
                      ["manual.start -> split.after"])

    ran = run(tmp_path, flow)

    assert said(ran, "split") == [("INFO", "no line runs")]


# --- progress (the group's node on the canvas: done/of, how many running) -----------------------------------------

@pytest.mark.invariant("RL-9")
def test_progress_counts_the_items_done_and_running_as_each_starts_and_ends(tmp_path):
    """RL-9: a Loop, one at a time, 3 items, item 2 held: while item 2 runs, the last progress says 1 of 3 done, 1
    running. Then, in try again after the others, all 3 working: the last progress says 3 of 3 done, none running."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"])
    plan(tmp_path, {"work/i2": ["hold"]})
    events = []
    thread, out = in_background(tmp_path, flow, sinks=(events.append,))

    def shown():
        return [(e["done"], e["of"], e["running"]) for e in list(events) if e["event"] == "progress"]

    try:
        wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
        wait_for(lambda: shown()[-1:] == [(1, 3, 1)], "the progress to say 1 of 3 done, 1 running", seconds=5,
                 ran=out)
    finally:
        go(tmp_path, "work", "i2")
        thread.join(WATCHDOG)
    assert out[0].status == "success"

    again = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="T")
    assert progress(run(tmp_path, again), "each")[-1] == (3, 3, 0)


def test_a_loop_given_no_items_shows_none_of_none_done(tmp_path):
    """The guide (the Loop's box shows done/N, and keeps it after the run): a Loop given no items, which starts no
    try, still tells its progress once: 0 of 0 done."""
    ran = run(tmp_path, loop_flow(tmp_path, []))

    assert ran.status == "success"
    assert progress(ran, "each") == [(0, 0, 0)]


def test_a_merger_waiting_for_its_first_line_shows_none_of_its_runs_done_yet(tmp_path):
    """The guide ("While it runs, the Merger shows done/N · k running under it"): a Merger set to each line as it
    finishes, 2 lines one after another, l1 held: while it waits for its first line, its progress (what its node on the
    canvas counts) is there already: 0 of 2 runs done, none running."""
    flow = each_line_flow(tmp_path, 2)
    plan(tmp_path, {"l1/None": ["hold"]})
    events = []
    thread, out = in_background(tmp_path, flow, sinks=(events.append,))

    def shown():
        return [(e["done"], e["of"], e["running"]) for e in list(events)
                if e["event"] == "progress" and e.get("block") == "merge"]

    try:
        wait_for(lambda: "l1/None" in starts(tmp_path), "line l1 to start", ran=out)
        wait_for(shown, "the merger's progress while it waits for line l1", seconds=5, ran=out)
        before_l1 = shown()
    finally:
        go(tmp_path, "l1", None)
        thread.join(WATCHDOG)
    assert before_l1 == [(0, 2, 0)], before_l1
    assert out[0].status == "success"


# --- each item's record (what Carry on counts: done, failed, stopped; RL-17 with RL-2) -------------------------------

@pytest.mark.invariant("RL-2")
def test_a_failed_items_record_says_failed(tmp_path):
    """RL-2: go on with the others, item 2 of 3 fails: the Loop's kept record of each item says success, failed,
    success (what the editor's Carry on question counts)."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="G")
    plan(tmp_path, {"work/i2": ["fail"]})

    run(tmp_path, flow)

    records = kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]
    assert [r[1] for r in records] == ["success", "failed", "success"], records


# --- waiting: for tries to end, between tries, for a block's own Retry (RL-3, RL-9, RL-10) ---------------------------

@pytest.mark.invariant("RL-3")
def test_waiting_for_a_try_to_end_while_an_item_waits_for_its_next_round_uses_no_processor_time(tmp_path):
    """RL-3, on the real clock: try again after the others, 2 at once, a wait of 0; in round 2 item 1 fails at once
    while item 2's try takes 4 s: item 1's third try may not start before item 2's ends, and the Loop waits for that
    without using the processor: over 2 s of it, the whole process uses under 0.9 s of processor time (a driver
    looking again and again would use about 2). Then item 1's third try works."""
    flow = loop_flow(tmp_path, ["i1", "i2"], at_once=2, mode="T", wait="0")
    plan(tmp_path, {"work/i1": ["fail", "fail", "ok"], "work/i2": ["fail", "sleep:4"]})

    thread, out = in_background(tmp_path, flow, clock=None)
    try:
        wait_for(lambda: starts(tmp_path).count("work/i2") == 2 and ends(tmp_path, "work/i1") == 2, "round 2",
                 ran=out)
        begun = time.process_time()
        time.sleep(2.0)
        used = time.process_time() - begun
        measured_while_waiting = ends(tmp_path, "work/i2") == 1
    finally:
        thread.join(WATCHDOG)
    assert measured_while_waiting, "item 2's second try ended before the 2 s were over: nothing was measured"
    assert used < 0.9, f"the process used {used:.2f} s of processor time over 2 s of waiting"
    assert out[0].status == "success" and starts(tmp_path)[-1] == "work/i1"


@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-10")
def test_an_item_waiting_for_its_blocks_own_retry_after_another_item_ended_gives_its_place_at_once(tmp_path):
    """RL-9, RL-10, on the real clock: one at a time, go on with the others; item 1 works; then item 2's block fails
    and its own Retry waits 2 s: meanwhile item 3 runs, in the place item 2 gave (not after item 2's wait); then
    item 2's second attempt works."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="G",
                     retry={"policy": "fixed", "delay": "2s", "max_attempts": 2})
    plan(tmp_path, {"work/i2": ["fail", "ok"]})

    ran = run(tmp_path, flow, clock=None)

    assert starts(tmp_path) == ["work/i1", "work/i2", "work/i3", "work/i2"]
    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-10")
def test_a_line_waiting_for_its_blocks_own_retry_gives_its_place_to_the_next_line(tmp_path):
    """RL-9, RL-10, on the real clock: a Splitter's 2 lines one after another; l1's block fails and its own Retry
    waits 2 s: meanwhile line l2 runs; then l1's second attempt works and the Merger gets both lines."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": {"lines_run": "one after another"},
                                    "ui": {"x": -300, "y": 0}},
        "l1": step("l1", gives="i1", x=300, y=-150, retry={"policy": "fixed", "delay": "2s", "max_attempts": 2}),
        "l2": step("l2", gives="i2", x=300, y=150), "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 0}},
    }, ["manual.start -> split.after", "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> join.lines",
        "l2.output -> join.lines"])
    plan(tmp_path, {"l1/None": ["fail", "ok"]})

    ran = run(tmp_path, flow, clock=None)

    assert starts(tmp_path) == ["l1/None", "l2/None", "l1/None"]
    assert ran.status == "success" and ran.output("join", "value") == {"l1": "i1", "l2": "i2"}


@pytest.mark.invariant("RL-10")
def test_a_blocks_own_retry_with_no_delay_tries_again_at_once_on_the_real_clock(tmp_path):
    """RL-10 (the block's own Retry, here outside any group), on the real clock: a fixed delay of 0 s, 4 attempts;
    the block fails 3 times, then works: the run succeeds, and from the end of its first attempt to the start of its
    fourth under 1.5 s pass (three waits of a second would take 3)."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "work": step("work", retry={"policy": "fixed", "delay": "0s", "max_attempts": 4}),
    }, ["manual.start -> work.after"])
    plan(tmp_path, {"work/None": ["fail", "fail", "fail", "ok"]})

    ran = run(tmp_path, flow, clock=None)

    assert ran.status == "success"
    assert [e["attempt"] for e in journal(tmp_path) if e["at"] == "start"] == [1, 2, 3, 4]
    assert real_span(tmp_path) < 1.5, f"{real_span(tmp_path):.2f} s from the first attempt's end to the fourth's start"


# --- what a block inside an item is told and tells (its item's tag, the run's time, questions) ----------------------

@pytest.mark.invariant("RL-2")
def test_a_blocks_events_and_log_lines_in_a_loop_carry_its_item_and_its_end_over_the_items_is_told_once(tmp_path):
    """RL-2: go on with the others, 2 items, item 2's block fails: the block's start in each item carries that item
    ([item 1/2], [item 2/2]: what the Log and the editor show it by); its failure's Log line starts with "[item 2/2]";
    and once the items ended, one end of the block over them is told: ✓ 1 ✕ 1, the last item 2, failed."""
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="G")
    plan(tmp_path, {"work/i2": ["fail"]})

    ran = run(tmp_path, flow)

    assert [e.get("item") for e in ran.events if e["event"] == "block_started" and e["block"] == "work"] == [
        "[item 1/2]", "[item 2/2]"]
    errors = [message for level, message in said(ran, "work") if level == "ERROR"]
    assert len(errors) == 1 and errors[0].startswith("[item 2/2] work (Step) failed: "), errors
    over = [e for e in ran.events if e["event"] == "block_finished" and e["block"] == "work" and "items" in e]
    assert [(e["status"], e["items"]) for e in over] == [
        ("failed", {"ended": "✓ 1 ✕ 1", "last": "[item 2/2]", "status": "failed"})], over


@pytest.mark.invariant("RL-2")
def test_a_loop_in_a_loop_tags_each_inner_items_events_with_both_items_and_counts_each_end_once(tmp_path):
    """RL-2: a Loop inside a Loop, 2 items each: the inner block's starts carry the outer item, then the inner one
    ([item 1/2] [item 2/2]...); its end over all the items, inner and outer, is told once: ✓ 4."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['x', 'y']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "parts": python("output = [input + '1', input + '2']", x=0, y=100, inside="each"),
        "inner": {"type": LOOP, "config": {"at_the_same_time": 1}, "inside": "each", "ui": {"x": 300, "y": 100}},
        "s": step("s", x=600, y=200, inside="inner"),
        "after": python("output = input", x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> parts.input",
        "parts.output -> inner.items", "inner.item -> s.input", "s.output -> inner.result",
        "inner.results -> each.result", "each.results -> after.input"])

    ran = run(tmp_path, flow)

    assert ran.status == "success" and ran.output("each", "results") == [["x1", "x2"], ["y1", "y2"]]
    assert [e.get("item") for e in ran.events if e["event"] == "block_started" and e["block"] == "s"] == [
        "[item 1/2] [item 1/2]", "[item 1/2] [item 2/2]", "[item 2/2] [item 1/2]", "[item 2/2] [item 2/2]"]
    assert [e["items"]["ended"] for e in ran.events if e["event"] == "block_finished" and e["block"] == "s"
            and "items" in e] == ["✓ 4"]


WHEN_BLOCK = '''
from taskloom import Block, ports


class When(Block):
    type_id = "test.when"
    title = "When"
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}
    config = {}

    def run(self, ctx, input=None):
        return {"output": [str(ctx.as_of), ctx.ask(f"go on with {input}?") if ctx.can_ask else "nobody can answer"]}
'''


class Yes:
    """Answers every question "yes" (as the person running a flow from the editor would)."""

    def wait(self, ask_id, ctx):
        return "yes"


def test_a_block_inside_a_loop_gets_the_runs_time_and_may_ask_as_the_run_may(tmp_path):
    """RL-2 (an item's blocks run as the flow's would): a block inside a Loop's item is told the time the run is for
    (as_of, e.g. a missed scheduled run's), and may ask its question when the run can be answered, as outside one."""
    (home_of(tmp_path).blocks_dir / "when.py").write_text(WHEN_BLOCK, encoding="utf-8")
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "when": {"type": "test.when", "inside": "each", "ui": {"x": 0, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> when.input",
        "when.output -> each.result"])

    ran = run(tmp_path, flow, as_of=dt.datetime(2026, 3, 4, 5, 6, 7), answers=Yes())

    assert ran.status == "success" and ran.output("each", "results") == [["2026-03-04 05:06:07", "yes"]]


# --- which failures are tried again, and what a failure says (RL-2, RL-3, RL-5, RL-6) --------------------------------

RAISES = "raise ValueError('bad ' + str(input))"
OWN_CODE_WHY = "an error in its own Python code (turn on the block's Retry to have it tried again)"


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("group", ["item", "line"])
def test_an_error_in_its_own_python_code_is_not_tried_again_after_the_others(tmp_path, group):
    """RL-3, RL-5: try again after the others (no wait); a Python Code block (its own Retry off) raises in the Loop's
    item / in the Splitter's line: that try's line (ERROR) says it is not tried again, as an error in its own Python
    code; the block ran once."""
    if group == "item":
        flow = write_flow(tmp_path, {
            "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
            "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", wait="0")},
                     "ui": {"x": -300, "y": 0}},
            "code": python(RAISES, x=0, y=100, inside="each"),
        }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> code.input",
            "code.output -> each.result"])
        block, tag = "each", "[item 1/1]"
    else:
        flow = write_flow(tmp_path, {
            "manual": MANUAL, "split": {"type": SPLITTER, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
            "code": python(RAISES, x=300, y=-150), "l2": step("l2", gives="i2", x=300, y=150),
            "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 0}},
        }, ["manual.start -> split.after", "split.lines -> code.input", "split.lines -> l2.input",
            "code.output -> join.lines", "l2.output -> join.lines"])
        block, tag = "split", "[line code]"

    ran = run(tmp_path, flow)

    lines = said(ran, block, tag)
    assert len(lines) == 1 and lines[0][0] == "ERROR", lines
    assert re.fullmatch(re.escape(tag) + r" try 1 of 3 failed: code failed: .*bad .*; not tried again: "
                        + re.escape(OWN_CODE_WHY), lines[0][1], re.DOTALL), lines
    assert [e["block"] for e in ran.events if e["event"] == "block_started" and e["block"] == "code"] == ["code"]
    assert ran.status == "failed"


@pytest.mark.invariant("RL-6")
def test_a_try_in_which_two_blocks_failed_says_both(tmp_path):
    """RL-6: go on with the others; in item 1, two blocks side by side fail: its line (ERROR) gives both failures, in
    the flow's order, joined by "; "."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("G")}, "ui": {"x": -300, "y": 0}},
        "a": step("a", x=0, y=100, inside="each"), "b": step("b", x=0, y=300, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> a.input", "each.item -> b.input",
        "a.output -> each.result"])
    plan(tmp_path, {"a/i1": ["fail"], "b/i1": ["fail"]})

    ran = run(tmp_path, flow)

    lines = try_lines(ran.events)
    assert len(lines) == 1 and lines[0][0] == "ERROR", lines
    assert re.fullmatch(r"\[item 1/1\] failed: a failed: (\w+: )?a/i1 failed on run 1; b failed: (\w+: )?b/i1 failed "
                        r"on run 1; the others go on", lines[0][1]), lines


@pytest.mark.invariant("RL-2")
def test_a_merger_joining_lines_that_failed_starts_once_and_fails_once_listing_each(tmp_path):
    """RL-2: a Splitter's 3 lines, go on with the others; l1 and l3 fail: the Merger joining them starts once
    (attempt 1) and fails once (1 attempt); its error is both lines' failures joined by "; "; it passes on l2's
    output, and its error output (handled) lists both lines."""
    flow = lines_flow(tmp_path, 3, handler=True, mode="G")
    plan(tmp_path, {"l1/None": ["fail"], "l3/None": ["fail"]})

    ran = run(tmp_path, flow)

    assert [e["attempt"] for e in ran.events if e["event"] == "block_started" and e["block"] == "join"] == [1]
    [end] = [e for e in ran.events if e["event"] == "block_finished" and e["block"] == "join"]
    assert (end["status"], end["attempts"]) == ("failed", 1), end
    assert re.fullmatch(r"l1 failed: (\w+: )?l1/None failed on run 1; l3 failed: (\w+: )?l3/None failed on run 1",
                        end["error"]), end
    assert ran.output("join", "value") == {"l2": "i2"}
    assert sorted(failed_entries(ran.output("join", "error"), "line")) == [1, 3]


# --- which blocks run again: a line's try again, carrying on, running from a line (RL-3, RL-4) ----------------------

@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-4")
def test_a_line_tried_again_runs_again_only_its_blocks_that_did_not_work(tmp_path):
    """RL-3, RL-4: a Splitter's 2 lines, try it again after the others (no wait). Line a1 is a1, then b1: in try 1, a1
    fails (b1 is skipped); in try 2, a1 works and b1 fails; in try 3 only b1 runs again, and works. Line x2's block
    fails, its error handled by h2: that line worked, and stays so while line a1 is tried again. The run succeeds."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
        "a1": step("a1", y=-150), "b1": step("b1", gives="b", x=300, y=-150),
        "x2": step("x2", y=150), "h2": python("output = 'handled'", x=300, y=150),
        "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 0}},
    }, ["manual.start -> split.after", "split.lines -> a1.input", "split.lines -> x2.input", "a1.output -> b1.input",
        "x2.error -> h2.input", "b1.output -> join.lines", "h2.output -> join.lines"])
    plan(tmp_path, {"a1/None": ["fail", "ok"], "b1/None": ["fail", "ok"], "x2/None": ["fail"]})

    ran = run(tmp_path, flow)

    assert sorted(starts(tmp_path)) == ["a1/None", "a1/None", "b1/None", "b1/None", "x2/None"]
    assert ran.status == "success"


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-17")
def test_carrying_on_from_a_loop_runs_again_only_the_failed_block_of_the_failed_item(tmp_path):
    """RL-4, RL-17: a Loop of 2 items, blocks a then b inside, go on with the others; item 1's b fails. Carrying on
    from the Loop, only item 1's b runs again (its a worked, item 2 was done); the run succeeds with both results."""
    flow = loop_flow(tmp_path, ["i1", "i2"], inner=("a", "b"), mode="G")
    plan(tmp_path, {"b/i1": ["fail", "ok"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    ran = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path)[before:] == ["b/i1"]
    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2"]


@pytest.mark.invariant("RL-3")
def test_running_from_one_of_two_lines_tries_it_again_as_the_splitter_says_and_the_splitter_says_nothing(tmp_path):
    """RL-3: a Splitter's 2 lines, try it again after the others (no wait). Running from line l1 (from a run that
    worked), l1 alone runs, still tried again as its Splitter says: its first try fails, its second works; the
    Splitter, which does not run, says nothing of its lines but those two tries."""
    flow = lines_flow(tmp_path, 2, mode="T", wait="0")
    plan(tmp_path, {"l1/None": ["ok", "fail", "ok"]})
    first = run(tmp_path, flow)

    ran = run(tmp_path, flow, run_from="l1", inputs_from=first.run_id)

    assert starts(tmp_path)[2:] == ["l1/None", "l1/None"]
    assert ran.status == "success"
    assert [level for level, _ in said(ran, "split", "[line l1] try ")] == ["RETRY", "INFO"]
    assert [line for line in said(ran, "split") if not line[1].startswith("[line l1] try ")] == []


def test_a_cycle_among_blocks_that_take_no_part_does_not_stop_the_run(tmp_path):
    """The guide: a run is refused for a loop through a block that takes part in it, not for one among blocks
    connected to no start block (they do not run)."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "a": step("a"), "x": python("output = input", x=0, y=300),
        "y": python("output = input", x=300, y=300),
    }, ["manual.start -> a.after", "x.output -> y.input", "y.output -> x.input"])

    ran = run(tmp_path, flow)

    assert ran.status == "success" and starts(tmp_path) == ["a/None"]


@pytest.mark.invariant("RL-1")
def test_a_merger_inside_a_loops_item_joins_its_splitters_lines_once_they_ended(tmp_path):
    """RL-1: inside a Loop's item, a Splitter's 2 lines (each a block taking a moment) and a Merger joining them: in
    each item the Merger waits for both lines; the Loop's results are each item's joined lines."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", x=300, y=0, inside="each"), "l2": step("l2", x=300, y=200, inside="each"),
        "join": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 600, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> join.lines", "l2.output -> join.lines",
        "join.value -> each.result"])
    plan(tmp_path, {key: ["sleep:0.3"] for key in ("l1/i1", "l2/i1", "l1/i2", "l2/i2")})

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "i1", "l2": "i1"}, {"l1": "i2", "l2": "i2"}]


@pytest.mark.invariant("RL-1")
def test_a_merger_after_each_line_runs_waits_for_all_of_them(tmp_path):
    """RL-1: a Merger set to each line as it finishes runs work once per line; a Merger set to all lines together
    after work closes those runs: it runs once they all ended, and the block after it gets what it passes on."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": {"lines_run": "one after another"},
                                    "ui": {"x": -300, "y": 0}},
        "l1": step("l1", gives="i1", x=300, y=-150), "l2": step("l2", gives="i2", x=300, y=150),
        "merge": {"type": MERGER, "config": {"passes_on": "each line as it finishes"}, "ui": {"x": 800, "y": 0}},
        "work": step("work", x=1200), "gather": {"type": MERGER, "config": {}, "ui": {"x": 1600, "y": 0}},
        "after": python("output = input", x=2000),
    }, ["manual.start -> split.after", "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> merge.lines",
        "l2.output -> merge.lines", "merge.value -> work.input", "work.output -> gather.lines",
        "gather.value -> after.input"])

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert sorted(starts(tmp_path)) == ["l1/None", "l2/None", "work/i1", "work/i2"]
    assert ran.output("after", "output") == ran.output("gather", "value") is not None


def works(folder) -> list[str]:
    """The runs of block work that started, in order."""
    return [key for key in starts(folder) if key.startswith("work/")]


@pytest.mark.invariant("RL-18")
def test_a_merger_set_to_each_line_waits_for_the_block_its_after_connection_comes_from(tmp_path):
    """RL-18 and the guide (a block whose after input is connected runs after that block): a Splitter's 3 lines at
    the same time; l1 and l2 reach a Merger set to each line as it finishes, l3 (held) only its after input. While l3
    runs, the Merger waits: work has not run a second after l1 and l2 ended; once l3 ends, work runs once per line."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": {}, "ui": {"x": -300, "y": 0}},
        "l1": step("l1", gives="i1", x=300, y=-150), "l2": step("l2", gives="i2", x=300, y=0),
        "l3": step("l3", x=300, y=150),
        "merge": {"type": MERGER, "config": {"passes_on": "each line as it finishes"}, "ui": {"x": 800, "y": 0}},
        "work": step("work", x=1200),
    }, ["manual.start -> split.after", "split.lines -> l1.input", "split.lines -> l2.input", "split.lines -> l3.input",
        "l1.output -> merge.lines", "l2.output -> merge.lines", "l3.output -> merge.after", "merge.value -> work.input"])
    plan(tmp_path, {"l3/None": ["hold"]})

    thread, out = in_background(tmp_path, flow)
    try:
        wait_for(lambda: ended(tmp_path, "l1/None") and ended(tmp_path, "l2/None"), "lines l1 and l2 to end", ran=out)
        time.sleep(1.0)
        early = works(tmp_path)
    finally:
        go(tmp_path, "l3", None)
        thread.join(WATCHDOG)

    assert early == []
    assert out[0].status == "success"
    assert sorted(works(tmp_path)) == ["work/i1", "work/i2"]


@pytest.mark.invariant("RL-18")
def test_a_merger_takes_lines_that_ended_before_it_started_in_the_order_they_ended_after_a_line_was_tried_again(
        tmp_path):
    """RL-18 and the guide (the runs start in the order the lines finished): a Splitter's 2 lines at the same time,
    try it again after the others (no wait); a Merger set to each line as it finishes (1 at the same time) also waits
    for block slow (held). Line l2 fails once and is tried again; then slow ends. The Merger takes both lines, which
    ended before it started, in the order they ended: work runs for l1, then for l2, and the run succeeds."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
        "slow": step("slow", x=-300, y=300),
        "l1": step("l1", gives="i1", x=300, y=-150), "l2": step("l2", gives="i2", x=300, y=150),
        "merge": {"type": MERGER, "config": {"passes_on": "each line as it finishes", "at_the_same_time": 1},
                  "ui": {"x": 800, "y": 0}},
        "work": step("work", x=1200),
    }, ["manual.start -> split.after", "manual.start -> slow.after", "split.lines -> l1.input",
        "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines", "slow.output -> merge.after",
        "merge.value -> work.input"])
    plan(tmp_path, {"slow/None": ["hold"], "l2/None": ["fail", "ok"]})

    thread, out = in_background(tmp_path, flow)
    try:
        wait_for(lambda: ended(tmp_path, "l1/None") and ends(tmp_path, "l2/None") == 2, "line l2's second try to end",
                 ran=out)
    finally:
        go(tmp_path, "slow", None)
        thread.join(WATCHDOG)

    assert not isinstance(out[0], BaseException), repr(out[0])
    assert out[0].status == "success"
    assert works(tmp_path) == ["work/i1", "work/i2"]


@pytest.mark.invariant("RL-6")
def test_an_items_try_again_does_not_repeat_the_log_line_of_its_splitter_that_does_not_run_again(tmp_path):
    """RL-6, RL-4: inside a Loop's item (try it again after the others, no wait), a Splitter's 2 lines and a Merger
    joining them; line l1 fails in the item's first try. In its second try only l1 and the Merger run again: the
    Splitter, which does not run again, said how its lines run once, in the first try."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", wait="0")}, "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", x=300, y=0, inside="each"), "l2": step("l2", x=300, y=200, inside="each"),
        "join": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 600, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> join.lines", "l2.output -> join.lines",
        "join.value -> each.result"])
    plan(tmp_path, {"l1/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "i1", "l2": "i1"}]
    assert sorted(starts(tmp_path)) == ["l1/i1", "l1/i1", "l2/i1"]
    told = [message for _, message in said(ran, "split") if " at the same time" in message]
    assert told == ["[item 1/1] 2 lines at the same time: l1, l2"], told


def runs_of_handler(folder) -> int:
    return sum(key.startswith("h/") for key in starts(folder))


@pytest.mark.invariant("RL-4")
def test_a_line_tried_again_does_not_run_an_error_handler_again_once_its_block_worked(tmp_path):
    """RL-4: a Splitter's 2 lines, try it again after the others (no wait). Line a: a, then x and y; x's error goes to
    handler h. In try 1, x fails (h handles it) and y fails; in try 2 both work, so h has no error to handle and does
    not run again (it never gets try 1's error). The run succeeds."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
        "a": step("a", y=-150), "x": step("x", x=300, y=-250), "y": step("y", x=300, y=-50),
        "h": step("h", x=600, y=-250), "z": step("z", y=150),
    }, ["manual.start -> split.after", "split.lines -> a.input", "split.lines -> z.input", "a.output -> x.input",
        "a.output -> y.input", "x.error -> h.input"])
    plan(tmp_path, {"x/None": ["fail", "ok"], "y/None": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert runs_of_handler(tmp_path) == 1
    assert sorted(starts(tmp_path)).count("x/None") == 2


@pytest.mark.invariant("RL-4")
def test_an_item_tried_again_does_not_run_an_error_handler_again_once_its_block_worked(tmp_path):
    """RL-4: a Loop, try it again after the others (no wait), one item: inside, a, then x and y (y gives the result);
    x's error goes to handler h. In try 1, x fails (h handles it) and y fails; in try 2 both work, so h has no error
    to handle and does not run again (it never gets try 1's error). The run succeeds with the item's result."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
        "a": step("a", inside="each", y=100), "x": step("x", x=300, y=0, inside="each"),
        "y": step("y", x=300, y=200, inside="each"), "h": step("h", x=600, y=0, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> a.input", "a.output -> x.input",
        "a.output -> y.input", "x.error -> h.input", "y.output -> each.result"])
    plan(tmp_path, {"x/i1": ["fail", "ok"], "y/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert ran.status == "success" and ran.output("each", "results") == ["i1"]
    assert runs_of_handler(tmp_path) == 1
    assert starts(tmp_path).count("a/i1") == 1


@pytest.mark.invariant("RL-4")
def test_an_item_whose_merger_run_failed_is_tried_again_from_that_merger(tmp_path):
    """RL-4: a Loop, try it again after the others (no wait), one item: inside, a Splitter's 2 lines (giving a and
    b), a Merger set to each line as it finishes running work once per line, and a Merger closing those runs. Work
    fails for line l1 in the item's first try, so the item fails; its second try runs the Merger's runs again (the
    lines are not run again) and works: the Loop's result is each line's run."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": rounds("T", wait="0"), "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", gives="a", x=300, y=0, inside="each"), "l2": step("l2", gives="b", x=300, y=200, inside="each"),
        "merge": {"type": MERGER, "config": {"passes_on": "each line as it finishes"}, "inside": "each",
                  "ui": {"x": 600, "y": 100}},
        "work": step("work", x=900, y=100, inside="each"),
        "gather": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 1200, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines",
        "merge.value -> work.input", "work.output -> gather.lines", "gather.value -> each.result"])
    plan(tmp_path, {"work/a": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "a", "l2": "b"}]
    assert starts(tmp_path).count("work/a") == 2
    assert sorted(key for key in starts(tmp_path) if key[:2] in ("l1", "l2")) == ["l1/i1", "l2/i1"]


@pytest.mark.invariant("RL-8")
def test_stop_while_an_item_waits_for_a_place_after_its_own_retry_wait_starts_no_new_attempt(tmp_path):
    """RL-8, on the real clock: a Loop, one at a time, 2 items; item 1's block fails and its own Retry waits 1 s,
    giving its place to item 2 (held). That wait is over a second before Stop, but item 2 still has the place: Stop
    then stops item 1 without its second attempt (its block ran once), and the run ends as stopped."""
    flow = loop_flow(tmp_path, ["i1", "i2"], retry={"policy": "fixed", "delay": "1s", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail", "ok"], "work/i2": ["hold"]})
    cancel = threading.Event()
    thread, out = in_background(tmp_path, flow, clock=None, cancel=cancel)
    try:
        wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
        time.sleep(2.0)
    finally:
        cancel.set()
        thread.join(WATCHDOG)

    assert starts(tmp_path) == ["work/i1", "work/i2"]
    assert out[0].status == "cancelled"


class HeldWaitClock(FakeClock):
    """The fake clock, whose waits end only once the test let them (let_go), or at Stop; each then tells that it
    ended (ended) and what it returned (returned; True: Stop ended it)."""

    def __init__(self):
        super().__init__()
        self.let_go, self.ended, self.returned = threading.Event(), threading.Event(), []

    def wait(self, event: threading.Event, seconds: float) -> bool:
        while not (self.let_go.wait(0.01) or event.is_set()):
            pass
        stopped = super().wait(event, seconds)
        self.returned.append(stopped)
        self.ended.set()
        return stopped


@pytest.mark.invariant("RL-8")
def test_stop_once_an_items_own_retry_wait_is_over_while_it_waits_for_a_place_starts_no_new_attempt(tmp_path):
    """RL-8, in an order the test holds: a Loop, one at a time, 2 items; item 1's block fails and its own Retry waits
    a minute, giving its place to item 2 (held). Once item 2 runs, the test lets that wait end (its minute is over;
    Stop has not come), and once it has ended presses Stop, while item 2 still has the place: item 1 is stopped
    without its second attempt (its block ran once), and both items' records say stopped."""
    flow = loop_flow(tmp_path, ["i1", "i2"], retry={"policy": "fixed", "delay": "1m", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail", "ok"], "work/i2": ["hold"]})
    clock, cancel = HeldWaitClock(), threading.Event()
    thread, out = in_background(tmp_path, flow, clock=clock, cancel=cancel)
    try:
        wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
        clock.let_go.set()
        assert clock.ended.wait(WATCHDOG), "item 1's Retry wait did not end"
    finally:
        cancel.set()
        thread.join(WATCHDOG)
    # (item 1's try, out of a place when Stop came, ends in its own thread, maybe once the run has ended: its record
    # is kept as it ends)
    wait_for(lambda: (kept(tmp_path, "each/outputs.pickle") or {}).get(ITEM_RESULTS, [None])[0] is not None,
             "item 1's record")

    assert clock.returned == [False]
    assert starts(tmp_path) == ["work/i1", "work/i2"]
    assert out[0].status == "cancelled"
    assert [r[1] for r in kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]] == ["stopped", "stopped"]


@pytest.mark.invariant("RL-2")
def test_two_mergers_joining_the_same_lines_each_pass_on_the_lines_that_worked_by_their_block_names(tmp_path):
    """RL-2: a Splitter's 2 lines in "go on with the others", l2 failing every try, each line joined by two Mergers
    (all lines together). Each Merger passes on the line that worked under its block's name, l1, as a Merger joining
    them alone does: the other Merger's connections from the same blocks are not its own."""
    split = {"lines_run": "at the same time", **rounds(mode="G")}
    blocks = {"manual": MANUAL, "split": {"type": SPLITTER, "config": split, "ui": {"x": -300, "y": 0}},
              "l1": step("l1", gives="i1", x=300, y=-150), "l2": step("l2", gives="i2", x=300, y=150),
              "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": -150}},
              "join2": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 150}}}
    flow = write_flow(tmp_path, blocks, [
        "manual.start -> split.after", "split.lines -> l1.input", "split.lines -> l2.input",
        "l1.output -> join.lines", "l2.output -> join.lines", "l1.output -> join2.lines", "l2.output -> join2.lines"])
    plan(tmp_path, {"l2/None": ["fail"]})

    ran = run(tmp_path, flow)

    assert ran.status == "failed"
    assert ran.output("join", "value") == ran.output("join2", "value") == {"l1": "i1"}
    for merger in ("join", "join2"):
        found = failed_entries(ran.output(merger, "error"), "line")
        assert {k: e["line"] for k, e in found.items()} == {2: "l2"}
