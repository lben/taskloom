"""Stage 7a, gate 6, second wave: what mutation run 4 left uncaught in the runner and the editor's carry-on question
(docs/promises/reliable-io.yaml RL-17 and RL-18): the order a Merger set to each line as it finishes runs its lines in,
run again from it, for a line block with no y saved on the canvas; and, in the editor, the carry-on question's title
and its count of the items not run.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock, with its test
block test.step, which notes each of its runs in a journal: its key is "<block>/<what it got>") and the editor window
(the `win` fixture, real clicks) for the carry-on question."""

import re
import sys

import pytest
from test_group_modes import EACH_LINE, MANUAL, plan, rounds, run, starts, step, write_flow
from test_reliable_io_merger_mutants import merger, splitter, worked

# --- the order of a Merger's runs, run again from it --------------------------------------------------------------------


@pytest.mark.invariant("RL-18")
def test_running_again_from_the_merger_takes_a_line_without_a_y_on_the_canvas_as_at_the_top_edge(tmp_path):
    """RL-18: run from the Merger, its lines' runs go in line order: where each line reaches it on the canvas, top to
    bottom, then left to right. A line block with no y saved counts as at 0 there: noy (no y, x 300) is left of flat
    (y 0, x 600), so its run goes first, though flat's edge into the Merger comes first in the flow file."""
    blocks = {"manual": MANUAL, "split": splitter(), "merge": merger(passes_on=EACH_LINE, **rounds("G")),
              "work": step("work", x=1200)}
    for name, ui in [("flat", {"x": 600, "y": 0}), ("noy", {"x": 300})]:
        blocks[name] = {**step(name, gives=name), "ui": ui}
    names = ["flat", "noy"]  # (the order of their edges into the Merger)
    flow = write_flow(tmp_path, blocks, ["manual.start -> split.after",
                                         *(f"split.lines -> {name}.input" for name in names),
                                         *(f"{name}.output -> merge.lines" for name in names),
                                         "merge.value -> work.input"])
    plan(tmp_path, {f"work/{name}": ["fail"] for name in names})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id)

    assert worked(tmp_path, before) == ["work/noy", "work/flat"]
    assert again.status == "success"


# --- the carry-on question in the editor ------------------------------------------------------------------------------

def asked_after_item_2_of_3_failed(win, qtbot, folder) -> tuple:
    """Item 2 of 3 failed (stop, as the Loop is added), so item 3 was not run; then Run from this block on on the Loop,
    its question answered Cancel. (The first run, the questions asked, what the answer started.)"""
    from tests.test_carry_on import CANCEL, flag, opened, run_from_the_loop, unflag
    from tests.test_rerun_carries_on import run_now

    flag(folder, "fail", 2)
    tab = opened(win, folder, 3)
    first = run_now(win, qtbot, tab)
    assert first.run is not None and first.status == "failed", (first, win.message_boxes)
    unflag(folder, "fail", 2)
    again, asked = run_from_the_loop(win, qtbot, tab, CANCEL)
    assert again.run is None, again
    return first, asked


@pytest.mark.invariant("RL-17")
def test_the_carry_on_question_counts_the_items_not_run_never_below_0(win, qtbot, tmp_path):
    """RL-17 in the editor: item 2 of 3 failed, item 3 was not run. Run from this block on on the Loop asks, counting
    1 of 3 done, 1 failed and 1 not run (not -1). Cancel runs nothing."""
    from tests.test_carry_on import the_question

    first, asked = asked_after_item_2_of_3_failed(win, qtbot, tmp_path)

    text = the_question(asked, first.run, 1, 3, failed=1, stopped=0, not_run=1)
    assert re.findall(r"(-?\d+) not run\b", text) == ["1"], text


@pytest.mark.invariant("RL-17")
@pytest.mark.skipif(sys.platform == "darwin", reason="on macOS a message box has no title: Qt leaves it out")
def test_the_carry_on_question_is_titled_run_from_the_loop_on(win, qtbot, tmp_path):
    """RL-17 in the editor, on Windows and Linux: the carry-on question's window is titled "Run from each on" (what Run
    from this block on runs from), as its title bar shows. (On macOS Qt shows no message box title.)"""
    _, asked = asked_after_item_2_of_3_failed(win, qtbot, tmp_path)

    assert len(asked) == 1 and asked[0]["text"].startswith("Run from each on "), asked
