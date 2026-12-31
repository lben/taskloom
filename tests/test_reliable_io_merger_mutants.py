"""Stage 7a, gate 6: what mutation testing found unchecked about a Merger set to each line as it finishes
(docs/promises/reliable-io.yaml RL-1 to RL-4 and RL-18): its Log lines as it starts, as each line arrives (its run
starts, waits for its turn, or gets none; or the line has no run, and why) and as it ends; its error output, its history
and what leaves its runs; which lines' runs happen, and in which order, also when running again from it or only it; what
it does when something before it failed; and Stop.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, mostly on its fake clock, with its
test block test.step, which notes each of its runs in a journal: its key is "<block>/<what it got>")."""

import threading
from pathlib import Path

import pytest
import yaml
from test_group_modes import (EACH_LINE, MANUAL, MERGER, SPLITTER, WATCHDOG, each_line_flow, go, home_of, in_background,
                              plan, python, rounds, run, starts, step, wait_for, write_flow)

from taskloom.history import History

# --- helpers ----------------------------------------------------------------------------------------------------------


def history(folder: Path, run_id: int) -> dict:
    """Each block's row in the run history of run `run_id` (status, attempts, error, summary, ...)."""
    kept = History(home_of(folder).history_db)
    try:
        return kept.blocks(run_id)
    finally:
        kept.close()


def came_into(folder: Path, flow: Path, block: str) -> str | None:
    """What Run history shows as having come into the block in the flow's latest run, a line for each input."""
    kept = History(home_of(folder).history_db)
    try:
        return kept.block_runs(str(flow), block)[0]["inputs"]
    finally:
        kept.close()


def told(events: list, block: str) -> list[tuple[str, str]]:
    """The block's Log lines among the events: (level, message)."""
    return [(e.get("level"), e.get("message")) for e in events if e.get("event") == "log" and e.get("block") == block]


def lines(ran, block: str) -> list[tuple[str, str]]:
    return told(ran.events, block)


def finished(ran, block: str) -> list[tuple]:
    """How the block ended, each time it did: (status, summary, attempts) of its block_finished events."""
    return [(e.get("status"), e.get("summary"), e.get("attempts")) for e in ran.events
            if e.get("event") == "block_finished" and e.get("block") == block]


def edit(flow: Path, blocks: dict | None = None, edges: list | None = None, **top) -> Path:
    """The flow file with more blocks (or blocks changed), more edges, and top-level keys (params)."""
    written = yaml.safe_load(flow.read_text(encoding="utf-8"))
    written["blocks"].update(blocks or {})
    written["edges"] += edges or []
    flow.write_text(yaml.safe_dump({**top, **written}, sort_keys=False), encoding="utf-8")
    return flow


def worked(folder: Path, since: int = 0) -> list[str]:
    """The keys of the runs of the block `work` (once per line), in the order they started."""
    return [key for key in starts(folder)[since:] if key.startswith("work/")]


def splitter(lines_run="at the same time") -> dict:
    return {"type": SPLITTER, "config": {"lines_run": lines_run}, "ui": {"x": -300, "y": 0}}


def merger(x=800, **config) -> dict:
    return {"type": MERGER, "config": config, "ui": {"x": x, "y": 0}}


# --- the Merger's Log as it starts and ends ---------------------------------------------------------------------------

@pytest.mark.invariant("RL-1")
@pytest.mark.parametrize("n", [1, 2], ids=["one line", "two lines"])
def test_the_merger_says_how_many_lines_it_runs_for_as_it_starts_and_that_they_are_done_as_it_ends(tmp_path, n):
    """RL-1: a Merger set to each line as it finishes writes one INFO Log line as it starts (how many lines, and how
    many runs at the same time; one line is "1 line") and one as it ends; it starts once (attempt 1), and its output is
    {line name: that line's output}."""
    flow = each_line_flow(tmp_path, n)

    ran = run(tmp_path, flow)

    s = "s" if n > 1 else ""
    said = lines(ran, "merge")
    assert ran.status == "success"
    assert said[0] == ("INFO", f"{n} line{s}, each passed on as it finishes: the blocks after it run once per line, "
                               "1 at the same time"), said
    assert said[-1] == ("INFO", f"{n} line{s} done"), said
    assert [e["attempt"] for e in ran.events if e.get("event") == "block_started" and e.get("block") == "merge"] == [1]
    assert ran.output("merge", "value") == {f"l{k}": f"i{k}" for k in range(1, n + 1)}


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-18")
def test_the_mergers_log_says_of_each_line_that_arrives_whether_its_run_starts_waits_or_gets_none(tmp_path):
    """RL-1, RL-18: one run at a time, If one fails: stop. l1 arrives and its run starts (and is held); l2 arrives
    while it runs: its run waits for its turn; the run for l1 fails, so l2's never starts; l3 arrives after that: it
    gets no run. Each said in an INFO Log line of the Merger, as the line arrives."""
    flow = each_line_flow(tmp_path, 3)
    plan(tmp_path, {"l3/None": ["hold"], "work/i1": ["holdfail"]})
    seen: list = []
    thread, out = in_background(tmp_path, flow, sinks=(seen.append,))
    try:
        wait_for(lambda: any("l2 arrived" in m for _, m in told(seen, "merge")), "l2 to arrive", ran=out)
        go(tmp_path, "work", "i1")
        wait_for(lambda: any(level == "ERROR" for level, _ in told(seen, "merge")), "the run for l1 to fail", ran=out)
    finally:
        for name, value in [("work", "i1"), ("l3", None)]:
            go(tmp_path, name, value)
        thread.join(WATCHDOG)
    [ran] = out

    assert not isinstance(ran, BaseException), ran
    assert [(level, m) for level, m in lines(ran, "merge") if " arrived" in m] == [
        ("INFO", "l1 arrived: its run starts"), ("INFO", "l2 arrived: its run waits for its turn"),
        ("INFO", "l3 arrived: it gets no run, as a run failed")], lines(ran, "merge")
    assert worked(tmp_path) == ["work/i1"]
    assert ran.status == "failed"


# --- lines that have no run, the Merger's error output, and what leaves its runs --------------------------------------

def no_run_flow(folder: Path) -> Path:
    """manual -> split (lines at the same time) -> four lines into merge (each line, go on with the others): l1 (gives
    i1); x (p -> a and b, which both fail -> x); route (an If that sends it nowhere); h (fails; its error output goes to
    handler). merge -> work (once per line) -> gather (all lines together)."""
    blocks = {"manual": MANUAL, "split": splitter(),
              "l1": step("l1", gives="i1", x=300, y=-300), "p": step("p", gives="p", x=300, y=-150),
              "a": step("a", x=450, y=-200), "b": step("b", x=450, y=-100),
              "x": python("output = u", inputs=("u", "v"), x=600, y=-150),
              "route": {"type": "logic.if", "config": {"condition": "value == 'never'"}, "ui": {"x": 300, "y": 0}},
              "h": step("h", x=300, y=150), "handler": python("output = input", x=450, y=300),
              "merge": merger(passes_on=EACH_LINE, **rounds("G")), "work": step("work", x=1200),
              "gather": merger(x=1500)}
    return write_flow(folder, blocks, [
        "manual.start -> split.after", "split.lines -> l1.input", "split.lines -> p.input", "p.output -> a.input",
        "p.output -> b.input", "a.output -> x.u", "b.output -> x.v", "split.lines -> route.value",
        "split.lines -> h.input", "h.error -> handler.input", "l1.output -> merge.lines", "x.output -> merge.lines",
        "route.true -> merge.lines", "h.output -> merge.lines", "merge.value -> work.input",
        "work.output -> gather.lines"])


@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-18")
def test_lines_that_have_no_run_are_named_in_the_mergers_log_and_error_and_the_runs_that_worked_are_passed_on(tmp_path):
    """RL-2, RL-18 (the guide: "route has no run: it delivered nothing"): of four lines only l1 delivers. x has no run
    because a and b failed (both named, in one INFO Log line); h has none because something before it failed (its
    failure is handled); route has none because it delivered nothing. The Merger fails with x's failures on its error
    output, x listed (line 2, no tries); in go on with the others it passes on the run that worked, to the Merger
    joining all lines too; and its progress counts all four lines as dealt with."""
    flow = no_run_flow(tmp_path)
    plan(tmp_path, {"a/p": ["fail"], "b/p": ["fail"], "h/None": ["fail"]})

    ran = run(tmp_path, flow)

    why = "a failed: RuntimeError: a/p failed on run 1; b failed: RuntimeError: b/p failed on run 1"
    said = lines(ran, "merge")
    for line in [f"x has no run: {why}", "h has no run: something before it failed",
                 "route has no run: it delivered nothing"]:
        assert ("INFO", line) in said, said
    error = ran.output("merge", "error")
    assert error["error"] == why, error
    assert error["failed"] == [{"line": "x", "index": 2, "error": why, "tries": 0}], error
    assert ran.output("merge", "value") == {"l1": "i1"}
    assert ran.output("gather", "value") == {"l1": "i1"}
    assert worked(tmp_path) == ["work/i1"]
    progress = [(e["done"], e["of"]) for e in ran.events if e.get("event") == "progress" and e.get("block") == "merge"]
    assert progress[-1] == (4, 4), progress
    assert ran.status == "failed"


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("ending", ["all runs work", "the run for l3 fails"])
def test_the_merger_warns_when_its_runs_leave_nothing_on_an_output_that_goes_on_after_them(tmp_path, ending):
    """RL-1, RL-18: after the runs, an If sends each line's work on by true (l2's) or false (the others'), both into a
    Merger joining all lines. The runs that worked left nothing on one or the other: for each, a WARNING Log line of
    the Merger names the output and the lines whose runs left nothing on it ("run" for one, "runs" for more). In go
    on with the others, a failed run is not counted."""
    flow = edit(each_line_flow(tmp_path, 3, **({"mode": "G"} if "fails" in ending else {})), {
        "route": {"type": "logic.if", "config": {"condition": "value == 'i2'"}, "ui": {"x": 1400, "y": 0}},
        "gather": merger(x=1700)}, ["work.output -> route.value", "route.true -> gather.lines",
                                    "route.false -> gather.lines"])
    if "fails" in ending:
        plan(tmp_path, {"work/i3": ["fail"]})

    ran = run(tmp_path, flow)

    after = ": what comes after the runs gets nothing from it"
    expected = ["nothing left route.true in the runs for l1, l3" + after,
                "nothing left route.false in the run for l2" + after]
    if "fails" in ending:
        expected[0] = "nothing left route.true in the run for l1" + after
    assert [(level, m) for level, m in lines(ran, "merge") if level == "WARNING"] == [
        ("WARNING", m) for m in expected], lines(ran, "merge")


@pytest.mark.invariant("RL-18")
def test_running_only_the_merger_joining_the_runs_takes_what_the_runs_left_in_the_run_it_carries_on_from(tmp_path):
    """RL-18: what left the runs after a Merger (each line) is kept for the blocks after them: running only the
    Merger joining all lines from that run, it gets each line's, as it did in that run; no run is done again."""
    flow = edit(each_line_flow(tmp_path, 3), {"gather": merger(x=1500)}, ["work.output -> gather.lines"])
    first = run(tmp_path, flow)
    whole = {"l1": "i1", "l2": "i2", "l3": "i3"}
    assert first.status == "success" and first.output("gather", "value") == whole
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, only="gather", inputs_from=first.run_id)

    assert again.status == "success"
    assert again.output("gather", "value") == whole
    assert starts(tmp_path)[before:] == []


# --- when every line failed, or none delivered ------------------------------------------------------------------------

@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("case", ["every line failed", "no line delivered"])
def test_a_merger_whose_lines_all_failed_fails_naming_them_and_one_with_no_line_delivered_is_skipped(tmp_path, case):
    """RL-2, as when it joins: every line failed: the Merger fails (one attempt) naming each line's failure, and the
    blocks it runs once per line are skipped as something before them failed; Run history shows that nothing came into
    its lines. No line delivered (two Ifs sent theirs nowhere): it is skipped saying nothing arrived from them, and so
    are the blocks after it; nothing failed."""
    if case == "every line failed":
        flow = each_line_flow(tmp_path, 2, lines_run="at the same time")
        plan(tmp_path, {"l1/None": ["sleepfail:1"], "l2/None": ["fail"]})
    else:
        flow = write_flow(tmp_path, {
            "manual": MANUAL, "split": splitter(),
            **{f"r{k}": {"type": "logic.if", "config": {"condition": "value == 'never'"},
                         "ui": {"x": 300, "y": -300 + 150 * k}} for k in (1, 2)},
            "merge": merger(passes_on=EACH_LINE), "work": step("work", x=1200)},
            ["manual.start -> split.after", "split.lines -> r1.value", "split.lines -> r2.value",
             "r1.true -> merge.lines", "r2.true -> merge.lines", "merge.value -> work.input"])

    ran = run(tmp_path, flow)

    if case == "every line failed":
        assert ran.status == "failed"
        [(status, _, attempts)] = finished(ran, "merge")
        assert (status, attempts) == ("failed", 1)
        assert history(tmp_path, ran.run_id)["merge"]["error"] == \
            "l1 failed: RuntimeError: l1/None failed on run 1; l2 failed: RuntimeError: l2/None failed on run 1"
        assert came_into(tmp_path, flow, "merge") == "lines: nothing"
        assert finished(ran, "work") == [("skipped", "something before it failed", None)]
    else:
        assert ran.status == "success"
        assert finished(ran, "merge") == [("skipped", "nothing arrived from r1, r2", None)]
        assert finished(ran, "work") == [("skipped", "nothing arrived from merge", None)]
    assert worked(tmp_path) == []


# --- something before it failed ---------------------------------------------------------------------------------------

def failed_before_flow(folder: Path, into: str) -> Path:
    """manual -> bad (fails) -> `into`: mail.to (a block run once per line, from outside the runs) or merge.after;
    manual -> split (lines one after another) -> l1, l2 -> merge (each line) -> mail; merge's error -> handler."""
    return write_flow(folder, {
        "manual": MANUAL, "bad": step("bad", x=300, y=400), "split": splitter("one after another"),
        "l1": step("l1", x=300, y=-150), "l2": step("l2", x=300, y=0), "merge": merger(passes_on=EACH_LINE),
        "mail": python("output = input", inputs=("input", "to"), x=1200),
        "handler": python("output = input", x=1200, y=300)},
        ["manual.start -> bad.after", "manual.start -> split.after", "split.lines -> l1.input",
         "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines", "merge.value -> mail.input",
         "merge.error -> handler.input", f"bad.output -> {into}"])


@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("into", ["mail.to", "merge.after"], ids=["into a block run per line", "into the merger"])
def test_a_merger_whose_other_inputs_failed_is_skipped_with_its_runs_also_when_run_again(tmp_path, into):
    """RL-2, RL-18: what the Merger (but its lines) or a block it runs once per line takes from outside the runs
    failed: as a Loop, it is skipped as something before it failed, with no run and no Log line, and so is the block
    it runs once per line; its error output's handler cannot be run on its own from that run. Run again from the
    Splitter, the failure is still there: the Merger is skipped again, and the run failed."""
    flow = failed_before_flow(tmp_path, into)
    plan(tmp_path, {"bad/None": ["fail"]})

    ran = run(tmp_path, flow)

    assert ran.status == "failed"
    assert finished(ran, "merge") == [("skipped", "something before it failed", None)]
    assert finished(ran, "mail") == [("skipped", "something before it failed", None)]
    assert lines(ran, "merge") == []
    assert [key for key in starts(tmp_path) if key[0] == "l"] == ["l1/None", "l2/None"]
    with pytest.raises(ValueError, match="handler would not run: something before it failed"):
        run(tmp_path, flow, only="handler", inputs_from=ran.run_id)

    again = run(tmp_path, flow, run_from="split", inputs_from=ran.run_id)

    assert finished(again, "merge") == [("skipped", "something before it failed", None)]
    assert again.status == "failed"


@pytest.mark.invariant("RL-2")
def test_a_failure_elsewhere_in_the_flow_does_not_stop_the_mergers_runs(tmp_path):
    """RL-2: a block that failed before the Merger started, feeding a block that is neither the Merger nor one it runs
    per line (its error output only lets the Merger start after it), does not stop the Merger: every line's run is
    made and the Merger ends done."""
    flow = edit(each_line_flow(tmp_path, 2), {"bad": step("bad", x=300, y=400),
                                              "other": python("output = input", x=600, y=400)},
                ["manual.start -> bad.after", "bad.output -> other.input", "bad.error -> merge.after"])
    plan(tmp_path, {"bad/None": ["fail"]})

    ran = run(tmp_path, flow)

    assert worked(tmp_path) == ["work/i1", "work/i2"]
    assert finished(ran, "merge")[0][0] == "success"
    assert lines(ran, "merge")[-1] == ("INFO", "2 lines done")


# --- the order of the runs --------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_takes_a_line_without_a_place_on_the_canvas_as_at_its_top_left(tmp_path):
    """RL-18: run from the Merger, its lines' runs go in line order: where each line reaches it on the canvas, top to
    bottom, then left to right; a line block with no y (or no x) saved counts as at 0 there."""
    blocks = {"manual": MANUAL, "split": splitter(), "merge": merger(passes_on=EACH_LINE, **rounds("G")),
              "work": step("work", x=1200)}
    for name, ui in [("top", {"x": 300, "y": -200}), ("nox", {"y": 0}), ("one", {"x": 1, "y": 0}),
                     ("noy", {"x": 600})]:
        blocks[name] = {**step(name, gives=name), "ui": ui}
    names = ["noy", "one", "nox", "top"]  # (the order of their edges into the Merger)
    flow = write_flow(tmp_path, blocks, ["manual.start -> split.after",
                                         *(f"split.lines -> {name}.input" for name in names),
                                         *(f"{name}.output -> merge.lines" for name in names),
                                         "merge.value -> work.input"])
    plan(tmp_path, {f"work/{name}": ["fail"] for name in names})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id)

    assert worked(tmp_path, before) == ["work/top", "work/nox", "work/one", "work/noy"]
    assert again.status == "success"


@pytest.mark.invariant("RL-18")
def test_runs_in_the_order_the_lines_finished_put_lines_from_the_earlier_run_first_by_when_they_finished_there(
        tmp_path):
    """RL-18, Runs again in "the order the lines finished": run again from line l2 (the Merger starting once l2 ended),
    l1 and l3, which take no part, arrive with it: they go first, in the order they finished in the run it carries on
    from, then l2. Run again from the Merger after that, l1 and l3 have no end in that run (they did not run in it):
    they go first, then l2."""
    flow = edit(each_line_flow(tmp_path, 3, runs_again="the order the lines finished", mode="G"), {},
                ["l2.output -> merge.after"])
    plan(tmp_path, {f"work/i{k}": ["fail", "fail"] for k in (1, 2, 3)})
    first = run(tmp_path, flow)
    assert worked(tmp_path) == ["work/i1", "work/i2", "work/i3"]
    before = len(starts(tmp_path))

    second = run(tmp_path, flow, run_from="l2", inputs_from=first.run_id)

    assert starts(tmp_path)[before:] == ["l2/None", "work/i1", "work/i3", "work/i2"]
    assert second.status == "failed"
    before = len(starts(tmp_path))

    third = run(tmp_path, flow, run_from="merge", inputs_from=second.run_id)

    assert worked(tmp_path, before) == ["work/i1", "work/i3", "work/i2"]
    assert third.status == "success"


# --- running again from the Merger, or only it ------------------------------------------------------------------------

@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_says_which_runs_keep_what_they_gave_and_from_which_run(tmp_path):
    """RL-18: run from the Merger after the run for l2 failed (go on with the others): the runs for l1 and l3 keep
    what they gave and are not done again; its first Log line says so, naming them and the run."""
    flow = each_line_flow(tmp_path, 3, mode="G")
    plan(tmp_path, {"work/i2": ["fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id)

    assert starts(tmp_path)[before:] == ["work/i2"]
    assert ("INFO", "3 lines, each passed on as it finishes: the blocks after it run once per line, 1 at the same "
                    f"time; kept from run #{first.run_id}, where they succeeded: the runs for l1, l3") \
        in lines(again, "merge"), lines(again, "merge")
    assert again.status == "success"


@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_says_of_the_runs_it_keeps_only_how_many_are_old(tmp_path):
    """RL-18: the run for each line takes what l1 and l2 give, and the rate rates gives. Then l2 runs on its own and
    gives something else, and so does rates. Run from the Merger, l2's run is done again, as its line is another now;
    l1's is kept, and the Log says that one was made with the old rate: 1, not l2's too."""
    gives = {name: tmp_path / f"{name}.txt" for name in ("l1", "l2", "rates")}
    for name, file in gives.items():
        file.write_text(f"{name} old", encoding="utf-8")
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "split": splitter(),
        **{name: python(f"output = open({str(file)!r}, encoding='utf-8').read()", inputs=(), x=300, y=150 * k)
           for k, (name, file) in enumerate(gives.items())},
        "merge": merger(passes_on=EACH_LINE), "mail": python("output = input", inputs=("input", "rate"), x=1200),
        "work": step("work", x=1500)},
        ["manual.start -> split.after", "manual.start -> rates.after", "split.lines -> l1.after",
         "split.lines -> l2.after", "l1.output -> merge.lines", "l2.output -> merge.lines",
         "merge.value -> mail.input", "rates.output -> mail.rate", "mail.output -> work.input"])
    ran = run(tmp_path, flow)
    assert ran.status == "success" and sorted(worked(tmp_path)) == ["work/l1 old", "work/l2 old"]
    for name in ("l2", "rates"):
        gives[name].write_text(f"{name} new", encoding="utf-8")
        ran = run(tmp_path, flow, only=name, inputs_from=ran.run_id)
        assert ran.status == "success"

    again = run(tmp_path, flow, run_from="merge", inputs_from=ran.run_id)

    assert again.status == "success" and worked(tmp_path, since=2) == ["work/l2 new"]
    assert lines(again, "merge")[1][1].endswith(
        f"; kept from run #{ran.run_id}, where they succeeded: the runs for l1; 1 of them keeps results made with what "
        f"rates gave before it ran again in run #{ran.run_id}: run from rates to make them with the new"), \
        lines(again, "merge")


@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_with_lines_typed_leaving_one_out_runs_only_the_typed_one(tmp_path):
    """RL-18: run from the Merger with its lines typed, l2 left out: l2 has no run (it delivered nothing, said first,
    as the lines arrive together), even though its run worked in the run it carries on from with nothing either;
    l1's run starts with the typed value (not l1's output in that run, though l1 also feeds a block after the runs,
    mail), and the Merger ends done."""
    flow = edit(each_line_flow(tmp_path, 2, mode="G"), {
        "l2": step("l2", x=300, y=0), "gather": merger(x=1500),
        "mail": python("output = input", inputs=("input", "to"), x=1800)},
        ["work.output -> gather.lines", "gather.value -> mail.input", "l1.output -> mail.to"])
    plan(tmp_path, {"work/i1": ["fail"]})
    first = run(tmp_path, flow)
    assert worked(tmp_path) == ["work/i1", "work/None"]
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id, given={"lines": "{'l1': 'typed'}"})

    assert starts(tmp_path)[before:] == ["work/typed"]
    assert lines(again, "merge")[1:] == [
        ("INFO", "2 lines, each passed on as it finishes: the blocks after it run once per line, 1 at the same time"),
        ("INFO", "l2 has no run: it delivered nothing"), ("INFO", "l1 arrived: its run starts"),
        ("INFO", "2 lines done")], lines(again, "merge")
    assert again.status == "success"


@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_with_lines_typed_its_error_report_shows_them_when_a_run_fails(tmp_path):
    """RL-18 (the guide: the Inputs lines show what you typed): run from the Merger with l1's line typed, the run for
    it fails: the Merger fails, and its error report shows the typed lines by each of its connections."""
    flow = each_line_flow(tmp_path, 2)
    plan(tmp_path, {"work/oops": ["fail"]})
    first = run(tmp_path, flow)

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id, given={"lines": "{'l1': 'oops'}"})

    assert again.status == "failed"
    report = [m for level, m in lines(again, "merge") if level == "ERROR" and m.startswith("merge (Merger) failed")]
    assert report and report[-1].endswith(
        'Inputs:\n  lines ← l1.output: { "l1": "oops" }\n  lines ← l2.output: { "l1": "oops" }'), report


@pytest.mark.invariant("RL-18")
def test_running_only_the_merger_with_lines_typed_as_no_line_fails_saying_no_lines_output_arrived(tmp_path):
    """RL-18: only the Merger, its lines typed as a text (no line's output by its name): it fails, one attempt, saying
    no line's output arrived; its error report shows what was typed; no run is done."""
    flow = each_line_flow(tmp_path, 2)
    first = run(tmp_path, flow)
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, only="merge", inputs_from=first.run_id, given={"lines": "'l1'"})

    assert again.status == "failed"
    assert [(s, a) for s, _, a in finished(again, "merge")] == [("failed", 1)]
    assert history(tmp_path, again.run_id)["merge"]["error"] == "lines: no line's output arrived"
    report = [m for level, m in lines(again, "merge") if level == "ERROR"]
    assert report and report[-1].endswith("Inputs:\n  lines ← l1.output: l1\n  lines ← l2.output: l1"), report
    assert starts(tmp_path)[before:] == []


# --- its settings filled in -------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-1")
@pytest.mark.parametrize("written", ["{{n}}", "{{secret:MERGE.at_once}}"], ids=["a parameter", "a secret"])
def test_the_mergers_at_the_same_time_may_be_a_parameter_or_a_secret(tmp_path, written):
    """RL-1: At the same time may name a flow parameter or a secret (2 here): the Merger's first Log line says 2."""
    flow = edit(each_line_flow(tmp_path, 2, at_once=written), params={"n": {"type": "int", "value": 2}})
    home_of(tmp_path).set_secret("MERGE.at_once", "2")

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert lines(ran, "merge")[0] == ("INFO", "2 lines, each passed on as it finishes: the blocks after it run once "
                                              "per line, 2 at the same time"), lines(ran, "merge")


@pytest.mark.invariant("RL-1")
def test_a_merger_whose_at_the_same_time_is_not_allowed_fails_before_any_run_with_what_it_got(tmp_path):
    """RL-1: At the same time from a parameter given 0: the Merger fails before it starts (no attempt), and the block
    it runs once per line is skipped; run only the Merger with its lines typed, its error report shows them."""
    flow = edit(each_line_flow(tmp_path, 2, at_once="{{n}}"), params={"n": {"type": "int", "value": 2}})

    ran = run(tmp_path, flow, overrides={"n": 0})

    assert ran.status == "failed"
    [(status, _, attempts)] = finished(ran, "merge")
    assert (status, attempts) == ("failed", 0)
    assert history(tmp_path, ran.run_id)["merge"]["attempts"] == 0
    assert "At the same time" in history(tmp_path, ran.run_id)["merge"]["error"]
    assert finished(ran, "work") == [("skipped", "something before it failed", None)]
    assert worked(tmp_path) == []

    again = run(tmp_path, flow, overrides={"n": 0}, only="merge", inputs_from=ran.run_id,
                given={"lines": "{'l1': 'typed'}"})

    report = [m for level, m in lines(again, "merge") if level == "ERROR"]
    assert report and 'lines ← l1.output: { "l1": "typed" }' in report[-1], report
    assert worked(tmp_path) == []


# --- Stop -------------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-18")
def test_after_stop_a_line_that_ends_later_does_not_arrive_and_the_merger_ends_stopped_once(tmp_path):
    """RL-18 (and Stop, RL-8): Stop is pressed while the run for l1 goes on (3 s) and l2 is still running (1.5 s):
    l2 ends after Stop, but does not arrive (no Log line names it), and the Merger ends stopped, its one attempt."""
    flow = each_line_flow(tmp_path, 2, lines_run="at the same time")
    plan(tmp_path, {"l2/None": ["sleep:1.5"], "work/i1": ["sleep:3"]})
    cancel = threading.Event()
    thread, out = in_background(tmp_path, flow, cancel=cancel)
    wait_for(lambda: "work/i1" in starts(tmp_path), "the run for l1 to start", ran=out)
    cancel.set()
    thread.join(WATCHDOG)
    [ran] = out

    assert not isinstance(ran, BaseException), ran
    assert ran.status == "cancelled"
    assert not [m for _, m in lines(ran, "merge") if "l2" in m], lines(ran, "merge")
    assert [(s, a) for s, _, a in finished(ran, "merge")] == [("cancelled", 1)]
    assert history(tmp_path, ran.run_id)["merge"]["attempts"] == 1


@pytest.mark.invariant("RL-18")
def test_stop_before_any_line_arrived_skips_nothing_after_the_merger(tmp_path):
    """RL-18 (and Stop, RL-8): Stop pressed while both lines still run: the Merger ends stopped, and the block it runs
    once per line is not said skipped (nothing arrived: the run was stopped)."""
    flow = each_line_flow(tmp_path, 2, lines_run="at the same time")
    plan(tmp_path, {"l1/None": ["hold"], "l2/None": ["hold"]})
    cancel, seen = threading.Event(), []
    thread, out = in_background(tmp_path, flow, cancel=cancel, sinks=(seen.append,))
    wait_for(lambda: {"l1/None", "l2/None"} <= set(starts(tmp_path)) and any(
        e.get("event") == "block_started" and e.get("block") == "merge" for e in seen), "both lines to start", ran=out)
    cancel.set()
    thread.join(WATCHDOG)
    [ran] = out

    assert not isinstance(ran, BaseException), ran
    assert ran.status == "cancelled"
    assert [s for s, _, _ in finished(ran, "merge")] == ["cancelled"]
    assert "skipped" not in [s for s, _, _ in finished(ran, "work")]
    assert worked(tmp_path) == []
