"""Stage 7a: the progress a group shows on its box (done/N, from its "progress" events; the editor keeps the last one
after the block ended) never goes back, and once every item (or line) was dealt with it counts them all
(docs/promises/reliable-io.yaml RL-1, and RL-18 for a Merger set to each line as it finishes).

A bug CI found: the group's driver worked out a progress, then started its items' tries and only then told it; an item
that ended meanwhile told a newer count first, so the box went back (a Merger's ..., 4/4, 3/4 was left at 3/4 though
all 4 lines were dealt with). Many items started at once that end at once make that likely: the first ones end while
the others are still being started.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock), the items' work
done by that module's test block test.step, which ends at once."""

import pytest
from test_group_modes import each_line_flow, loop_flow, run

MANY = 200  # a Loop's items, all at the same time
LINES = 40  # a Merger's lines, all at the same time, and their runs too


def shown(ran, block: str) -> list[tuple[int, int]]:
    """(done, of) of each progress event of the block, in order: what its box shows as the run goes."""
    return [(e["done"], e["of"]) for e in ran.events if e["event"] == "progress" and e.get("block") == block]


def assert_never_back_and_all_counted(ran, block: str, n: int, what: str):
    """The box's done never goes down, and its last count (kept on the box after the run) is n of n."""
    counts = shown(ran, block)
    assert counts, f"{block}'s box showed no progress at all"
    for before, after in zip(counts, counts[1:]):
        assert after[0] >= before[0], (
            f"{block}'s box went back from {before[0]}/{before[1]} done to {after[0]}/{after[1]} while it ran, though "
            f"no {what} that was dealt with is ever undone; it showed {counts[:12]}... ({len(counts)} counts)")
    assert counts[-1] == (n, n), (
        f"after the run {block}'s box is left at {counts[-1][0]}/{counts[-1][1]} done, though all {n} {what}s were "
        f"dealt with")


@pytest.mark.invariant("RL-1")
def test_a_loops_box_never_counts_back_and_ends_with_every_item_done(tmp_path):
    """RL-1 (the box shows how the items went): a Loop of 200 items, all at the same time, each ending at once: its
    box's done/200 only goes up as they end, and is left at 200/200."""
    flow = loop_flow(tmp_path, [f"i{k}" for k in range(1, MANY + 1)], at_once=MANY)

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert_never_back_and_all_counted(ran, "each", MANY, "item")


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-18")
def test_a_mergers_box_never_counts_back_and_ends_with_every_line_done(tmp_path):
    """RL-1, RL-18 (as for a Loop's items): a Merger set to each line as it finishes, 40 lines at the same time and
    their runs 40 at the same time, each ending at once: its box's done/40 only goes up as the runs end, and is left at
    40/40."""
    flow = each_line_flow(tmp_path, LINES, at_once=LINES, lines_run="at the same time")

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert_never_back_and_all_counted(ran, "merge", LINES, "line")
