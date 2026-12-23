"""The Log's latest run as the clocks go back (docs/promises/panels-in-context.yaml, LG-1, LG-4, LG-6 and LG-7): the run
that ended last, with what the editor said since it began and nothing the editor said before, its lines in the order
the run said them, also when the clock reads earlier than it did a moment before, as in the hour that comes twice when
summer time ends.

As in tests/test_log_cleared_as_the_clocks_go_back.py, the editor (the test's process) and the runs it starts are given
a time zone whose summer time ends some seconds after the test sets it; the computer's clock is not changed, and Windows
skips. The runs are real: Run now, or `taskloom run` as the scheduler service starts it
(tests/test_log_runs_from_elsewhere.py)."""

import datetime as dt
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskloom.editor.log_lines import LINES_AT_ONCE  # noqa: E402
from tests.test_lines import run_elsewhere, wait_runs  # noqa: E402
from tests.test_log_cleared_as_the_clocks_go_back import summer_time_ending  # noqa: E402
from tests.test_log_in_context import log_lines, messages, runs_shown  # noqa: E402
from tests.test_log_runs_from_elsewhere import (SPARE, TWO_LOOKS, comes, going, open_gate, run_ends,  # noqa: E402
                                                speaks_twice, validated, written)
from tests.test_paths_editor_running import (MANUAL, NIGHTLY, eventually, gated, printing, running_run,  # noqa: E402
                                             wait_without_the_editor, write_blocks)

SUMMER_LEFT = 12  # seconds of summer time left as the test begins: room for a run's first lines, or a short run
WHO = ["here", "elsewhere", "unseen"]  # Run now; the scheduler's run, the editor following it; one between two looks


def wait_for_the_clocks_to_go_back(qtbot, editor=True):
    """Wait until the clock reads earlier than it does now; meanwhile the editor goes on, or (not `editor`) gets no
    turn: it does not look at the run history."""
    now, deadline = dt.datetime.now(), time.monotonic() + SUMMER_LEFT + 5
    while dt.datetime.now() >= now:
        assert time.monotonic() < deadline, f"the clocks went back before this, not after: more than {SUMMER_LEFT} s"
        if editor:
            qtbot.wait(50)
        else:
            time.sleep(0.05)


def gated_flow(path, who: str):
    """start (a Manual Start for Run now, else a Schedule block) -> two, which waits for two.txt between its two lines;
    and a block nothing leads to, with a setting its type does not have, which Validate and a run warn about."""
    start = MANUAL if who == "here" else NIGHTLY
    return write_blocks(path, {"start": start, "two": speaks_twice("two"), "spare": SPARE},
                        ["start.start -> two.after"])


def run_by(win, qtbot, tab, flow, who: str, meanwhile=lambda: None) -> int:
    """Run the flow as `who` does, and wait until the Log shows its end and the editor has looked twice more;
    `meanwhile` is done while its block two waits for two.txt, or (unseen) once the run has ended, before the editor
    looks again. Its number."""
    if who == "unseen":
        open_gate(flow)
        run_id = run_elsewhere(win, flow, "--trigger", "start")  # (the editor gets no turn meanwhile)
        meanwhile()
    elif who == "here":
        win.run_action.trigger()  # Run now
        comes(win, qtbot, "two begins")
        meanwhile()
        open_gate(flow)
        run_id = wait_runs(qtbot, tab, 1)
    else:
        with going(win, flow, "--trigger", "start") as proc:
            comes(win, qtbot, "two begins")
            run_id = running_run(win, flow)
            meanwhile()
            open_gate(flow)
            assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")], timeout=10_000), messages(win)
    qtbot.wait(TWO_LOOKS)
    return run_id


@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("opened", ["after_both_ran", "before_the_second_ran"])
def test_the_log_shows_the_run_that_ended_last_though_by_the_clock_it_ended_first(win, qtbot, tmp_path, opened):
    """The scheduler runs the flow in the last seconds of summer time, and again once the clocks have gone back an hour:
    by the clock the second run ended before the first. You open the flow after both ran, or it was open all along (the
    second ran between two looks): the Log shows the second run, the one that ended last."""
    flow = write_blocks(tmp_path / "twice.yaml", {"start": NIGHTLY, "job": printing("the job speaks")},
                        ["start.start -> job.after"])
    with summer_time_ending(SUMMER_LEFT):
        if opened == "before_the_second_ran":
            win.open_flow(flow)
        first = run_elsewhere(win, flow, "--trigger", "start")
        wait_for_the_clocks_to_go_back(qtbot)
        if opened == "before_the_second_ran":
            assert eventually(qtbot, lambda: runs_shown(win) == [first]), messages(win)
        second = run_elsewhere(win, flow, "--trigger", "start")
        if opened == "after_both_ran":
            win.open_flow(flow)

        assert eventually(qtbot, lambda: runs_shown(win) == [second], timeout=TWO_LOOKS), (first, second, messages(win))


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("who", WHO)
def test_what_validate_says_after_the_clocks_went_back_stays_beside_the_run_that_began_before(
        win, qtbot, tmp_path, who):
    """A run of the flow begins in the last seconds of summer time: you press Run now, or the scheduler runs it, the
    editor following it or not (it ends between two looks). The clocks go back an hour, and you press Validate, which
    warns about a block: once the run has ended, the Log shows that run and the warning with it."""
    flow = gated_flow(tmp_path / "validated.yaml", who)
    tab = win.open_flow(flow)
    warned = []

    def validate():
        wait_for_the_clocks_to_go_back(qtbot, editor=False)
        win.validate_action.trigger()  # F7
        warned.extend(validated(win))

    with summer_time_ending(SUMMER_LEFT):
        run_id = run_by(win, qtbot, tab, flow, who, validate)

        assert len(warned) == 1, warned
        assert runs_shown(win) == [run_id], messages(win)
        assert validated(win) == warned, messages(win)


@pytest.mark.invariant("LG-4")
@pytest.mark.invariant("LG-7")
@pytest.mark.parametrize("who", WHO)
def test_a_run_after_the_clocks_went_back_says_the_warning_validate_gave_before_once(win, qtbot, tmp_path, who):
    """You press Validate in the last seconds of summer time; it warns about a block. The clocks go back an hour, and
    the flow runs: you press Run now, or the scheduler runs it, the editor following it or not (it ends between two
    looks). Once it has ended, the Log shows that run, which says the warning itself: once, without Validate's line from
    before it began."""
    flow = gated_flow(tmp_path / "warned.yaml", who)
    tab = win.open_flow(flow)
    with summer_time_ending(3):
        win.validate_action.trigger()  # F7
        assert len(validated(win)) == 1, messages(win)
        wait_for_the_clocks_to_go_back(qtbot)
        run_id = run_by(win, qtbot, tab, flow, who)

        assert runs_shown(win) == [run_id], messages(win)
        assert validated(win) == [], messages(win)
        assert len([message for message in messages(win) if "colour" in message]) == 1, messages(win)


# A block that makes a table: its line in the Log names the table's file.
MAKE = {"type": "logic.python", "config": {"inputs": [], "outputs": ["rows"],
                                           "code": "import polars as pl\nrows = pl.DataFrame({'n': [1, 2]})"}}


@pytest.mark.invariant("LG-6")
@pytest.mark.parametrize("more", [0, LINES_AT_ONCE + 100], ids=["a_line_after", "more_lines_after_than_read_at_once"])
def test_a_table_made_before_the_clocks_went_back_comes_where_the_run_made_it(win, qtbot, tmp_path, more):
    """The scheduler's run goes in the last seconds of summer time: its first block makes a table, the second says it
    begins and waits. The clocks go back an hour, and the second says it ends, then `more` lines (more than the editor
    reads at one look, or none); the third waits. You open the flow while the run goes: the line of the first block's
    table comes first, then all that the second said, as the run said it."""
    flow = write_blocks(tmp_path / "tables.yaml", {
        "start": NIGHTLY, "make": MAKE, "two": speaks_twice("two", f"for n in range({more}):\n    print('line', n)"),
        "three": gated("three.txt")},
        ["start.start -> make.after", "make.done -> two.after", "two.done -> three.after"])
    last = f"line {more - 1}" if more else "two ends"
    with summer_time_ending(SUMMER_LEFT):
        with going(win, flow, "--trigger", "start", gates=("two", "three")) as proc:
            wait_without_the_editor(lambda: written(win, "two begins"))
            wait_for_the_clocks_to_go_back(qtbot, editor=False)
            open_gate(flow)
            wait_without_the_editor(lambda: written(win, last))
            win.open_flow(flow)
            assert eventually(qtbot, lambda: last in messages(win), timeout=10_000), messages(win)[-5:]
            shown = [(line.block, line.message if line.block == "two" else "") for line in log_lines(win) if line.block]
            open_gate(flow, "three")
            assert proc.wait(60) == 0

        said = [("two", "two begins"), ("two", "two ends"), *(("two", f"line {n}") for n in range(more))]
        assert shown == [("make", ""), *said], [place for place, (block, _) in enumerate(shown) if block == "make"]


@pytest.mark.invariant("LG-6")
def test_a_table_made_after_the_clocks_went_back_comes_after_what_the_run_said_before(win, qtbot, tmp_path):
    """The scheduler's run goes in the last seconds of summer time: its first block says "one speaks", then hold waits.
    The clocks go back an hour, and hold goes on: make makes a table, then two says "two speaks". You open the flow
    once the run has ended: "one speaks" comes first, then the line of make's table, then "two speaks", as the run said
    them."""
    flow = write_blocks(tmp_path / "after.yaml", {
        "start": NIGHTLY, "one": printing("one speaks"), "hold": gated("hold.txt"), "make": MAKE,
        "two": printing("two speaks")},
        ["start.start -> one.after", "one.done -> hold.after", "hold.done -> make.after", "make.done -> two.after"])
    with summer_time_ending(SUMMER_LEFT):
        with going(win, flow, "--trigger", "start", gates=("hold",)) as proc:
            wait_without_the_editor(lambda: written(win, "one speaks"))
            wait_for_the_clocks_to_go_back(qtbot, editor=False)
            open_gate(flow, "hold")
            assert proc.wait(60) == 0
        win.open_flow(flow)

        assert eventually(qtbot, lambda: "two speaks" in messages(win), timeout=10_000), messages(win)
        shown = [(line.block, "" if line.block == "make" else line.message) for line in log_lines(win) if line.block]
        assert shown == [("one", "one speaks"), ("make", ""), ("two", "two speaks")], shown
