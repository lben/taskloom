"""Stage 7a: a failed item tried again resumes where it failed (rows C1 to C6 and L1 of the stage's combinations
table; docs/promises/reliable-io.yaml RL-4), and each item's record is kept as it ends (J7, RL-17). Through the
engine's run only, on the fake clock; the items' work is done by the test block of tests/test_group_modes.py, which
notes each of its runs in a journal (its key is "<block>/<what it got>")."""

import pickle
import threading
from collections import Counter

import pytest
from test_group_modes import (EACH_LINE, LOOP, MERGER, SPLITTER, WATCHDOG, each_line_flow, go, home_of, in_background,
                              loop_flow, plan, python, run, starts, step, wait_for, write_flow, MANUAL, rounds)

ITEM_RESULTS, STATUS = "__items__", "__status__"  # (the keys of a block's kept outputs, engine.py)


def chain(folder, blocks: int, failing: int):
    """An item of `blocks` test blocks s1 to s<blocks>, one after another; the item i1's run of block s<failing>
    fails its first try. T, no wait."""
    flow = loop_flow(folder, ["i1"], inner=tuple(f"s{k}" for k in range(1, blocks + 1)), mode="T", wait="0")
    plan(folder, {f"s{failing}/i1": ["fail", "ok"]})
    return flow


@pytest.mark.invariant("RL-4")
@pytest.mark.parametrize("failing, again", [(3, ["s3/i1", "s4/i1"]), (1, ["s1/i1", "s2/i1", "s3/i1", "s4/i1"]),
                                            (4, ["s4/i1"])], ids=["C1 in its 3rd block", "C2 in its first",
                                                                  "C3 in its last"])
def test_c1_c2_c3_the_retry_starts_at_the_failed_block_and_reuses_what_the_blocks_before_it_gave(tmp_path, failing,
                                                                                                   again):
    """C1: an item of 4 blocks fails in its 3rd: its retry runs blocks 3 and 4 only. C2: in its first: the whole item.
    C3: in its last: that block only."""
    flow = chain(tmp_path, 4, failing)

    ran = run(tmp_path, flow)

    first_try = [f"s{k}/i1" for k in range(1, failing + 1)]
    assert starts(tmp_path) == first_try + again
    assert ran.status == "success" and ran.output("each", "results") == ["i1"]


@pytest.mark.invariant("RL-4")
def test_c4_a_block_that_changed_something_outside_is_not_run_again(tmp_path):
    """C4: a block before the failed one wrote a file; the retry does not run it again (the file has one line)."""
    written = tmp_path / "written.txt"
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", wait="0")}, "ui": {"x": -300, "y": 0}},
        "write": python(f"open({str(written)!r}, 'a', encoding='utf-8').write(input + '\\n')\noutput = input",
                        x=0, y=100, inside="each"),
        "s": step("s", x=300, y=100, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> write.input", "write.output -> s.input",
        "s.output -> each.result"])
    plan(tmp_path, {"s/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["s/i1", "s/i2", "s/i1"]
    assert written.read_text(encoding="utf-8") == "i1\ni2\n"
    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2"]


@pytest.mark.invariant("RL-4")
def test_c5_a_block_an_if_skipped_stays_skipped_on_the_retry(tmp_path):
    """C5: inside the item an If sends it down its true path (s2, then s3, which fails its first try); the block on
    its false path (sf) is skipped, and stays skipped when s3 is tried again; s2 is not run again."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", wait="0")}, "ui": {"x": -300, "y": 0}},
        "cond": {"type": "logic.if", "config": {"condition": "True"}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "s2": step("s2", x=300, y=0, inside="each"), "s3": step("s3", x=600, y=0, inside="each"),
        "sf": step("sf", x=300, y=300, inside="each"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> cond.value", "cond.true -> s2.input",
        "cond.false -> sf.input", "s2.output -> s3.input", "s3.output -> each.result"])
    plan(tmp_path, {"s3/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["s2/i1", "s3/i1", "s3/i1"]
    assert ran.status == "success" and ran.output("each", "results") == ["i1"]


@pytest.mark.invariant("RL-4")
def test_c6_a_block_that_worked_in_any_earlier_round_is_never_run_again(tmp_path):
    """C6: s2 fails in round 1 and works in round 2, where s3 fails; round 3 runs s3 only. s1 runs once in all."""
    flow = chain(tmp_path, 3, 2)
    plan(tmp_path, {"s2/i1": ["fail", "ok"], "s3/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["s1/i1", "s2/i1", "s2/i1", "s3/i1", "s3/i1"]
    assert ran.status == "success" and ran.output("each", "results") == ["i1"]


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-3")
def test_l1_a_loop_in_a_loop_retries_its_items_inside_the_outer_try_and_the_outer_retry_resumes_its_failed_ones(
        tmp_path):
    """L1: an outer Loop over x and y, each item making two inner items (x1, x2; y1, y2) for an inner Loop; both T
    with 2 tries and no wait. Inner item x2 fails its two tries inside outer item x's first try, so x fails; y works;
    x's retry runs only the inner Loop's failed item, x2, which works."""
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
    assert ran.output("each", "results") == [["x1", "x2"], ["y1", "y2"]]


@pytest.mark.invariant("RL-4")
def test_an_inner_item_of_a_loop_in_a_loop_resumes_at_its_failed_block_when_the_outer_item_is_tried_again(tmp_path):
    """L1 with two blocks in the inner item, s1 then s2: inner item x2's s2 fails its two tries inside outer item x's
    first try, so x fails. x's retry runs only x2's s2: x2's s1 had worked, and its result is reused."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['x', 'y']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")},
                 "ui": {"x": -300, "y": 0}},
        "parts": python("output = [input + '1', input + '2']", x=0, y=100, inside="each"),
        "inner": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")}, "inside": "each",
                  "ui": {"x": 300, "y": 100}},
        "s1": step("s1", x=600, y=200, inside="inner"),
        "s2": step("s2", x=900, y=200, inside="inner"),
        "after": python("output = input", x=1500),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> parts.input",
        "parts.output -> inner.items", "inner.item -> s1.input", "s1.output -> s2.input", "s2.output -> inner.result",
        "inner.results -> each.result", "each.results -> after.input"])
    plan(tmp_path, {"s2/x2": ["fail", "fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["s1/x1", "s2/x1", "s1/x2", "s2/x2", "s2/x2", "s1/y1", "s2/y1", "s1/y2", "s2/y2",
                                "s2/x2"]
    assert ran.status == "success"
    assert ran.output("each", "results") == [["x1", "x2"], ["y1", "y2"]]


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-18")
def test_an_item_tried_again_runs_again_only_the_runs_of_its_each_line_merger_that_failed(tmp_path):
    """RL-4, RL-18: a Loop (try it again after the others, 2 tries, no wait) over one item; inside it a Splitter's 2
    lines (giving a and b), a Merger set to each line as it finishes (go on with the others) running work once per
    line, and a Merger closing those runs into the item's result. Line b's run fails, so the item fails; its retry
    runs only that run again: line a's run had worked, and its result is reused."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")},
                 "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", gives="a", x=300, y=0, inside="each"),
        "l2": step("l2", gives="b", x=300, y=200, inside="each"),
        "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, **rounds("G")}, "inside": "each",
                  "ui": {"x": 600, "y": 100}},
        "work": step("work", x=900, y=100, inside="each"),
        "gather": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 1200, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines",
        "merge.value -> work.input", "work.output -> gather.lines", "gather.value -> each.result"])
    plan(tmp_path, {"work/b": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert Counter(starts(tmp_path)) == {"l1/i1": 1, "l2/i1": 1, "work/a": 1, "work/b": 2}
    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "a", "l2": "b"}]


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-18")
def test_a_run_of_an_each_line_merger_tried_again_with_its_item_resumes_at_its_failed_block(tmp_path):
    """RL-4, RL-18: as above, but each line's run has two blocks, w1 then w2. Line b's w2 fails, so the item fails;
    its retry starts line b's run again at w2: w1 had worked for line b and does not run again."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")},
                 "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", gives="a", x=300, y=0, inside="each"),
        "l2": step("l2", gives="b", x=300, y=200, inside="each"),
        "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, **rounds("G")}, "inside": "each",
                  "ui": {"x": 600, "y": 100}},
        "w1": step("w1", x=900, y=100, inside="each"),
        "w2": step("w2", x=1200, y=100, inside="each"),
        "gather": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 1500, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines",
        "merge.value -> w1.input", "w1.output -> w2.input", "w2.output -> gather.lines", "gather.value -> each.result"])
    plan(tmp_path, {"w2/b": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert Counter(starts(tmp_path)) == {"l1/i1": 1, "l2/i1": 1, "w1/a": 1, "w2/a": 1, "w1/b": 1, "w2/b": 2}
    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "a", "l2": "b"}]


def merger_in_an_item(folder, runs: dict, edges: list, **merge):
    """As above: a Loop (try it again after the others, 2 tries, no wait) over one item; inside it a Splitter's 2 lines
    (l1 giving a, l2 giving b), a Merger set to each line as it finishes, one run at a time (its If one fails:
    `merge`, as rounds() takes them), running the blocks `runs` once per line (their connections `edges`, from
    merge.value to gather.lines), and a Merger, gather, closing those runs into the item's result."""
    return write_flow(folder, {
        "manual": MANUAL, "make": python("output = ['i1']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("T", tries=2, wait="0")},
                 "ui": {"x": -300, "y": 0}},
        "split": {"type": SPLITTER, "config": {}, "inside": "each", "ui": {"x": 0, "y": 100}},
        "l1": step("l1", gives="a", x=300, y=0, inside="each"),
        "l2": step("l2", gives="b", x=300, y=200, inside="each"),
        "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, "at_the_same_time": 1, **rounds(**merge)},
                  "inside": "each", "ui": {"x": 600, "y": 100}},
        **runs,
        "gather": {"type": MERGER, "config": {}, "inside": "each", "ui": {"x": 1500, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> split.value",
        "split.lines -> l1.input", "split.lines -> l2.input", "l1.output -> merge.lines", "l2.output -> merge.lines",
        *edges, "gather.value -> each.result"])


def unsaved(noted=None) -> dict:
    """A block run once per line whose output cannot be saved (an open lock; it goes nowhere), so a try that goes on
    from what was saved runs it again; it notes each run's line in `noted`, if given."""
    note = f"open({str(noted)!r}, 'a', encoding='utf-8').write(input + '\\n')\n" if noted else ""
    return python(f"import threading\n{note}output = threading.Lock()", x=900, y=300, inside="each")


@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-18")
def test_the_log_of_an_each_line_merger_tried_again_with_its_item_says_it_keeps_the_runs_that_worked(tmp_path):
    """RL-6, RL-18: as in the item's retry above (line b's run fails, line a's worked), the Merger's first Log line in
    the retry says that the run for l1 is kept from the try before."""
    flow = merger_in_an_item(tmp_path, {"work": step("work", x=900, y=100, inside="each")},
                             ["merge.value -> work.input", "work.output -> gather.lines"], mode="G")
    plan(tmp_path, {"work/b": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    said = [e["message"] for e in ran.logs("merge")]
    assert ("[item 1/1] 2 lines, each passed on as it finishes: the blocks after it run once per line, 1 at the same "
            "time; kept from the try before, where they succeeded: the runs for l1") in said, said
    assert ran.status == "success"


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-18")
def test_a_run_the_merger_tries_again_in_an_item_tried_again_keeps_its_block_whose_result_could_not_be_saved(tmp_path):
    """RL-4, RL-18: as above, the Merger trying each run again after the others (2 tries, no wait); each run has work
    and hold (whose output cannot be saved). Line b's work fails both its tries in the item's first try, so the item
    fails; in its retry, line b's run goes on from what was saved, so hold runs again (it could not keep its result),
    work fails again, and the Merger's own try again of that run runs work only: hold worked in this try."""
    noted = tmp_path / "hold.txt"
    flow = merger_in_an_item(tmp_path, {"work": step("work", x=900, y=100, inside="each"), "hold": unsaved(noted)},
                             ["merge.value -> work.input", "merge.value -> hold.input", "work.output -> gather.lines"],
                             mode="T", tries=2, wait="0")
    plan(tmp_path, {"work/b": ["fail", "fail", "fail", "ok"]})

    ran = run(tmp_path, flow)

    assert Counter(starts(tmp_path)) == {"l1/i1": 1, "l2/i1": 1, "work/a": 1, "work/b": 4}
    assert Counter(noted.read_text(encoding="utf-8").split()) == {"a": 1, "b": 2}
    assert ran.status == "success"
    assert ran.output("each", "results") == [{"l1": "a", "l2": "b"}]


@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-18")
def test_an_each_line_merger_tried_again_with_its_item_says_a_block_runs_again_only_for_a_run_that_starts(tmp_path):
    """RL-6, RL-18: both lines' runs fail in the item's first try; each has hold, whose output cannot be saved. In the
    item's retry the run for l1 goes first (one at a time): its Log says hold runs again; Stop comes while it runs, so
    the run for l2 never starts, and nothing in the Log says that its hold runs again."""
    flow = merger_in_an_item(tmp_path, {"work": step("work", x=900, y=100, inside="each"), "hold": unsaved()},
                             ["merge.value -> work.input", "merge.value -> hold.input", "work.output -> gather.lines"],
                             mode="G")
    plan(tmp_path, {"work/a": ["fail", "hold"], "work/b": ["fail"]})
    cancel = threading.Event()

    thread, out = in_background(tmp_path, flow, cancel=cancel)
    try:
        wait_for(lambda: starts(tmp_path).count("work/a") == 2, "the run for l1 in the item's retry", ran=out)
    finally:
        cancel.set()
        thread.join(WATCHDOG)
    ran = out[0]

    assert not isinstance(ran, BaseException), ran
    again = [e["message"] for e in ran.logs("hold") if "runs again" in e["message"]]
    assert again == ["[item 1/1] [line l1] hold runs again: its results were not kept"], again
    assert ran.status == "cancelled" and starts(tmp_path).count("work/b") == 1


@pytest.mark.invariant("RL-4")
def test_a_line_tried_again_keeps_what_the_items_of_its_loop_that_worked_gave(tmp_path):
    """A Splitter (try it again after the others, 2 tries, no wait), its lines one after another: line 1 makes the
    items p and q for a Loop (stop) with the block s inside, line 2 is the block l2; both joined by a Merger. s fails
    for q, so the Loop fails, and so line 1; its retry runs s again for q only: p had worked, and its result is
    reused."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL,
        "split": {"type": SPLITTER, "config": {"lines_run": "one after another", **rounds("T", tries=2, wait="0")},
                  "ui": {"x": -300, "y": 0}},
        "make": python("output = ['p', 'q']", x=0, y=-150),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1, **rounds("S")}, "ui": {"x": 300, "y": -150}},
        "s": step("s", x=600, y=-150, inside="each"),
        "l2": step("l2", gives="i2", x=300, y=150),
        "join": {"type": MERGER, "config": {}, "ui": {"x": 900, "y": 0}},
        "after": python("output = input", x=1200),
    }, ["manual.start -> split.after", "split.lines -> make.input", "split.lines -> l2.input",
        "make.output -> each.items", "each.item -> s.input", "s.output -> each.result",
        "each.results -> join.lines", "l2.output -> join.lines", "join.value -> after.input"])
    plan(tmp_path, {"s/q": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert Counter(starts(tmp_path)) == {"s/p": 1, "s/q": 2, "l2/None": 1}
    assert ran.status == "success"
    assert ran.output("after", "output") == {"each": ["p", "q"], "l2": "i2"}


# --- J7: each item's record kept as it ends ---------------------------------------------------------------------------

def kept(folder, path: str) -> dict | None:
    """What the run's folder holds at runs/<the run>/<path> (a block's kept outputs), or None if not there (yet)."""
    found = list(home_of(folder).runs_dir.glob(f"*/{path}"))
    if not found:
        return None
    try:
        return pickle.loads(found[0].read_bytes())
    except Exception:  # (being written just now)
        return None


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("group", ["Loop", "Merger each line"])
def test_j7_each_items_record_is_kept_as_it_ends_and_the_groups_end_only_when_it_ends(tmp_path, group):
    """J7: while item 2 still runs (held), the group's kept outputs already hold item 1's record (item, "success",
    result, tries 1); items 2 and 3 have none yet; nothing says how the group ended. Item 1's block's outputs are
    kept in its own folder (items/1 of a Loop, lines/1 of a Merger). Once all ended, the group's end is kept too."""
    if group == "Loop":
        flow, block, folder = loop_flow(tmp_path, ["i1", "i2", "i3"]), "each", "items"
    else:
        flow, block, folder = each_line_flow(tmp_path, 3), "merge", "lines"
    plan(tmp_path, {"work/i2": ["hold"]})

    thread, out = in_background(tmp_path, flow)
    try:
        wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
        wait_for(lambda: (kept(tmp_path, f"{block}/outputs.pickle") or {}).get(ITEM_RESULTS), "item 1's record", 10,
                 ran=out)
        while_running = kept(tmp_path, f"{block}/outputs.pickle")
        item_1 = kept(tmp_path, f"{block}/{folder}/1/work/outputs.pickle")
    finally:
        go(tmp_path, "work", "i2")
        thread.join(WATCHDOG)
    ran = out[0]

    assert not isinstance(ran, BaseException), ran
    records = while_running[ITEM_RESULTS]
    assert len(records) == 3 and records[1] is None and records[2] is None, records
    assert records[0][1] == "success" and records[0][3] == 1, records
    if group == "Loop":
        assert records[0] == ("i1", "success", "i1", 1), records
    assert STATUS not in while_running, while_running
    assert item_1 is not None and item_1["output"] == "i1", item_1
    at_end = kept(tmp_path, f"{block}/outputs.pickle")
    assert at_end[STATUS] == "success" and [r[1] for r in at_end[ITEM_RESULTS]] == ["success"] * 3, at_end
    assert ran.status == "success"

