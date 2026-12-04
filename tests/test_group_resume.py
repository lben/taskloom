"""Stage 7a: a failed item tried again resumes where it failed (rows C1 to C6 and L1 of the stage's combinations
table; docs/promises/reliable-io.yaml RL-4), and each item's record is kept as it ends (J7, RL-17). Through the
engine's run only, on the fake clock; the items' work is done by the test block of tests/test_group_modes.py, which
notes each of its runs in a journal (its key is "<block>/<what it got>")."""

import pickle

import pytest
from test_group_modes import (LOOP, WATCHDOG, each_line_flow, go, home_of, in_background, journal, loop_flow,
                              plan, python, run, starts, step, wait_for, write_flow, MANUAL, rounds)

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

