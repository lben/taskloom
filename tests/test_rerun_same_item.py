"""Carrying a Loop on, or a Merger that passes on each line as it finishes, after what gives them their items is
another block: what is kept for an item is used only when the item is the same (docs/promises/reruns.yaml RR-2,
docs/promises/reliable-io.yaml RL-15 and RL-17). The steps a block did for the item that was there, a result it gave
for it, the item --no-repeat leaves as it was, the counts of the question before carrying on, and a Loop inside a Loop
whose list changes between two tries. Through the engine's run, with the test blocks of tests/test_group_modes.py and
tests/test_outcomes_engine.py, whose journal notes what each got, and the steps it was told an earlier try did."""

import threading

import pytest
from test_group_modes import (EACH_LINE, MANUAL, MERGER, home_of, journal, plan, python, rounds, run, starts, step,
                              write_flow)
from test_outcomes_engine import finished, loop, outside, run_outside, what

from taskloom.engine import unfinished_items


def over(folder, source: str, first: list, others: list, inside: dict, edges: list, mode="G"):
    """manual -> make (gives `first`) and other (gives `others`); the block `source` of them gives the Loop each its
    items; `inside` it, each block gets the item, and `edges`."""
    return write_flow(folder, {
        "manual": MANUAL, "make": python(f"output = {first!r}", inputs=(), x=-600),
        "other": python(f"output = {others!r}", inputs=(), x=-600, y=300), "each": loop(mode=mode),
        **{name: {**block, "inside": "each"} for name, block in inside.items()},
    }, ["manual.start -> make.after", "manual.start -> other.after", f"{source}.output -> each.items",
        *(f"each.item -> {name}.input" for name in inside), *edges])


def told_done(folder, key: str) -> list:
    """The steps each run of `key` was told its earlier tries did."""
    return [entry["done"] for entry in journal(folder) if entry["at"] == "start" and entry["key"] == key]


@pytest.mark.invariant("RR-2")
def test_the_steps_a_block_did_for_an_item_are_not_told_as_done_to_the_item_now_in_its_place(tmp_path):
    """send copied a file for item i2, then failed. Another block now gives the Loop its items, with i5 in the place of
    i2, and you carry the Loop on: send runs for i5 as a first try. For i2, still there, it is told what it did."""
    def flow(source: str, others: list):
        return over(tmp_path, source, ["i1", "i2"], others, {"send": outside("send")}, ["send.output -> each.result"])

    plan(tmp_path, {"send/i2": ["part", "part", "ok"]})
    first = run_outside(tmp_path, flow("make", ["i1", "i5"]))
    again = run_outside(tmp_path, flow("other", ["i1", "i5"]), run_from="each", inputs_from=first.run_id)
    run_outside(tmp_path, flow("make", ["i1", "i5"]), run_from="each", inputs_from=first.run_id)

    assert again.output("each", "results") == ["i1", "i5"] and starts(tmp_path).count("send/i1") == 1
    assert told_done(tmp_path, "send/i5") == [[]]
    assert [len(done) for done in told_done(tmp_path, "send/i2")] == [0, 1]


@pytest.mark.invariant("RR-2")
def test_the_steps_a_block_did_for_a_line_are_not_told_as_done_when_the_line_brings_another_value(tmp_path):
    """The same with a Merger set to each line as it finishes: send copied a file for line l2's i2, then failed. The
    line now comes from another block, which gave i5: run from the Merger, send runs for i5 as a first try."""
    def flow(second: str):
        return write_flow(tmp_path, {
            "manual": MANUAL, **{name: step(name, gives=gives, y=100 * n)
                                 for n, (name, gives) in enumerate({"l1": "i1", "l2": "i2", "l5": "i5"}.items())},
            "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, "at_the_same_time": 1, **rounds(mode="G")}},
            "send": outside("send"),
        }, [*(f"manual.start -> {name}.after" for name in ("l1", "l2", "l5")), "l1.output -> merge.lines",
            f"{second}.output -> merge.lines", "merge.value -> send.input"])

    plan(tmp_path, {"send/i2": ["part", "ok"]})
    first = run_outside(tmp_path, flow("l2"))
    again = run_outside(tmp_path, flow("l5"), run_from="merge", inputs_from=first.run_id)
    run_outside(tmp_path, flow("l2"), run_from="merge", inputs_from=first.run_id)

    assert again.status == "success" and starts(tmp_path).count("send/i1") == 1
    assert told_done(tmp_path, "send/i5") == [[]]
    assert [len(done) for done in told_done(tmp_path, "send/i2")] == [0, 1]


@pytest.mark.invariant("RR-2")
def test_a_result_made_for_an_item_is_not_taken_for_the_one_in_its_place_after_a_stop(tmp_path):
    """one failed for item i2, and two, beside it, worked. i5 takes the place of i2, you carry the Loop on and press
    Stop while one runs for i5: two has not run for it. Carried on once more, two runs for i5: what it gave for i2
    is not taken for it."""
    def flow(source: str):
        return over(tmp_path, source, ["i1", "i2"], ["i1", "i5"], {"one": step("one"), "two": step("two"), "both": {
            **python("output = [one, two]", inputs=("one", "two"))}},
            ["one.output -> both.one", "two.output -> both.two", "both.output -> each.result"])

    blocks = flow("make")
    blocks.write_text(blocks.read_text(encoding="utf-8").replace("each.item -> both.input", "each.index -> both.after"),
                      encoding="utf-8")
    plan(tmp_path, {"one/i2": ["fail"], "one/i5": ["hold"]})
    first = run(tmp_path, blocks)
    assert starts(tmp_path) == ["one/i1", "two/i1", "one/i2", "two/i2"]
    now = blocks.read_text(encoding="utf-8").replace("make.output -> each.items", "other.output -> each.items")
    blocks.write_text(now, encoding="utf-8")
    stop = threading.Event()

    def stop_in_one(event: dict):
        if event["event"] == "block_started" and event.get("block") == "one":
            stop.set()

    stopped = run(tmp_path, blocks, run_from="each", inputs_from=first.run_id, cancel=stop, sinks=(stop_in_one,))
    assert stopped.status == "cancelled" and "two/i5" not in starts(tmp_path)
    again = run(tmp_path, blocks, run_from="each", inputs_from=stopped.run_id)

    assert again.output("each", "results") == [["i1", "i1"], ["i5", "i5"]]


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("others, sent, left", [
    (["i0", "i1", "i2"], ["send/i0", "send/i1"], 3), (["i1", "i5"], ["send/i5"], None)])
def test_no_repeat_leaves_the_item_that_may_have_happened_wherever_it_is_now(tmp_path, others, sent, left):
    """A mail for i2, the second item, may have been sent. The list is another now: i2 is its third item, or not in it.
    You carry the Loop on with --no-repeat: i2 is left as it was, needing you, and nothing is sent for it; the item in
    its old place is another, and runs."""
    def flow(source: str):
        return over(tmp_path, source, ["i1", "i2"], others, {"send": outside("send")}, ["send.output -> each.result"])

    plan(tmp_path, {"send/i2": ["may"]})
    first = run_outside(tmp_path, flow("make"))
    before = len(starts(tmp_path))
    again = run_outside(tmp_path, flow("other"), run_from="each", inputs_from=first.run_id, repeat=False)

    assert starts(tmp_path)[before:] == sent
    assert finished(again, "each") == ["success" if left is None else "needs you"]
    needing = [e["message"] for e in again.logs("each") if "(not run again)" in e["message"]]
    assert len(needing) == (left is not None) and all(
        m.startswith(f"[item {left}/{len(others)}] needs you: {what('send/i2')}") for m in needing)


@pytest.mark.invariant("RL-15")
def test_no_repeat_leaves_only_the_one_that_may_have_happened_of_two_items_that_are_the_same(tmp_path):
    """The list has i2 twice. A mail for the first of them may have been sent; for the second, none was, as send failed
    before that. You carry the Loop on with --no-repeat: the first is left, needing you, and the second runs."""
    flow = over(tmp_path, "make", ["i1", "i2", "i2"], [], {"send": outside("send")}, ["send.output -> each.result"])
    plan(tmp_path, {"send/i2": ["may", "nothing", "ok"]})
    first = run_outside(tmp_path, flow)
    assert starts(tmp_path) == ["send/i1", "send/i2", "send/i2"]
    again = run_outside(tmp_path, flow, run_from="each", inputs_from=first.run_id, repeat=False)

    assert starts(tmp_path)[3:] == ["send/i2"]
    needing = [e["message"] for e in again.logs("each") if "(not run again)" in e["message"]]
    assert len(needing) == 1 and needing[0].startswith(f"[item 2/3] needs you: {what('send/i2')}"), needing


@pytest.mark.invariant("RL-17")
def test_the_question_before_carrying_on_counts_an_item_put_in_anothers_place_as_not_run_until_it_runs(tmp_path):
    """Items i2 and i3 failed. You connect another list, with i5 and i6 in their places, and carry the Loop on, which
    now stops at the first failure: i5 fails, and i6 is not run. The question before carrying on then says 1 of 3
    done, 1 failed, 1 not run: i6 did not begin, whatever i3 did there."""
    def flow(source: str, mode: str):
        return over(tmp_path, source, ["i1", "i2", "i3"], ["i1", "i5", "i6"], {"work": step("work")},
                    ["work.output -> each.result"], mode)

    plan(tmp_path, {key: ["fail"] for key in ("work/i2", "work/i3", "work/i5")})
    first = run(tmp_path, flow("make", "G"))
    again = run(tmp_path, flow("other", "S"), run_from="each", inputs_from=first.run_id)

    assert unfinished_items(home_of(tmp_path).runs_dir / str(again.run_id), "each") == {
        "done": 1, "failed": 1, "needs_you": 0, "stopped": 0, "not_run": 1, "total": 3}


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("then, runs", [("i5", ["one/i5", "two/i5"]), ("i2", ["two/i2"])])
def test_a_loop_in_an_item_tried_again_runs_the_items_that_are_other_ones_now_from_the_start(tmp_path, then, runs):
    """The Loop each runs inside an item of outer, which is tried again after a failure. first fails, and its error
    leads to list, which gives each the items it names: i1 and i2. i2 fails in its second block, two, so outer's item is
    tried again. This time first names i1 and `then`: i5, now in the place of i2, runs from the start; i2, still there,
    goes on from two."""
    first = (f"import pathlib\ntried = pathlib.Path({str(tmp_path / 'tried')!r})\nnow = tried.exists()\ntried.touch()\n"
             f"raise ValueError('i1 {then}' if now else 'i1 i2')")
    flow = write_flow(tmp_path, {
        "manual": MANUAL,
        "outer": {**loop(mode="T", tries=2, wait="0"), "inputs": {"items": {"type": "list", "value": [0]}}},
        "first": {**python(first), "inside": "outer"},
        "list": {**python("output = [name for name in ('i1', 'i2', 'i5') if name in input['error']]"),
                 "inside": "outer"},
        "each": {**loop(mode="G"), "inside": "outer"},
        "one": step("one", inside="each"), "two": step("two", inside="each"),
    }, ["manual.start -> outer.after", "outer.item -> first.input", "first.error -> list.input",
        "list.output -> each.items", "each.item -> one.input", "one.output -> two.input", "two.output -> each.result",
        "each.results -> outer.result"])
    plan(tmp_path, {"two/i2": ["fail"]})

    ran = run(tmp_path, flow)

    assert ran.output("outer", "results") == [["i1", then]]
    assert starts(tmp_path) == ["one/i1", "two/i1", "one/i2", "two/i2", *runs]


@pytest.mark.invariant("RR-2")
def test_an_item_that_cannot_be_compared_with_the_one_in_its_place_runs_from_the_start(tmp_path):
    """As above; the item of each is a function: len the first time, and the second time one that cannot be kept with
    the run, so nothing tells whether it is the same. two fails for the first; the second runs from the start, one
    too."""
    first = (f"import pathlib\ntried = pathlib.Path({str(tmp_path / 'tried')!r})\nnow = tried.exists()\n"
             "tried.touch()\nraise ValueError('again' if now else 'at first')")
    one = f"with open({str(tmp_path / 'one')!r}, 'a') as file:\n    file.write(input.func.__name__ + ' ')\noutput = 1"
    two = f"import pathlib\nonce = pathlib.Path({str(tmp_path / 'once')!r})\nif not once.exists():\n" \
          "    once.touch()\n    raise ValueError('not yet')\noutput = input"
    flow = write_flow(tmp_path, {
        "manual": MANUAL,
        "outer": {**loop(mode="T", tries=2, wait="0"), "inputs": {"items": {"type": "list", "value": [0]}}},
        "first": {**python(first), "inside": "outer"},
        "list": {**python("import functools\n"
                          "output = [functools.partial((lambda: 0) if 'again' in input['error'] else len)]"),
                 "inside": "outer"},
        "each": {**loop(mode="G"), "inside": "outer"},
        "one": {**python(one), "inside": "each"}, "two": {**python(two), "inside": "each"},
    }, ["manual.start -> outer.after", "outer.item -> first.input", "first.error -> list.input",
        "list.output -> each.items", "each.item -> one.input", "one.output -> two.input", "two.output -> each.result",
        "each.results -> outer.result"])

    ran = run(tmp_path, flow)

    assert ran.output("outer", "results") == [[1]]
    assert (tmp_path / "one").read_text(encoding="utf-8") == "len <lambda> "
