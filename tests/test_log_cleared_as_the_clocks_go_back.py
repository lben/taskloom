"""Clear log as the clocks go back (docs/promises/panels-in-context.yaml, LG-5): what a run writes after you chose
Clear log still comes into the Log, also when the clock then reads earlier than it did as you chose it, as in the hour
that comes twice when summer time ends.

The editor (the test's process) and the run it starts are given a time zone whose summer time ends two seconds after
the test sets it; the computer's clock is not changed. Windows has no time.tzset, so there the test is skipped. The run
is a real `taskloom run`, as the scheduler service starts it (tests/test_log_runs_from_elsewhere.py)."""

import contextlib
import datetime as dt
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_log_in_context import messages  # noqa: E402
from tests.test_log_runs_from_elsewhere import going, run_ends  # noqa: E402
from tests.test_paths_editor_running import NIGHTLY, eventually, printing, runs_of, write_blocks  # noqa: E402


@contextlib.contextmanager
def summer_time_ending(seconds: float):
    """This process, and those it starts, are in a time zone whose summer time ends `seconds` from now: the clocks then
    go back an hour. Its standard time is about noon now, so that the change falls on the day it is in."""
    if not hasattr(time, "tzset"):
        pytest.skip("this system has no time.tzset (Windows): a process cannot be given a time zone of its own")
    now = dt.datetime.now(dt.timezone.utc)
    east = 12 - now.hour  # hours ahead of UTC, in standard time
    ends = now + dt.timedelta(hours=east + 1, seconds=seconds)  # by the clock, in summer time
    was = os.environ.get("TZ")
    # (POSIX: standard time STD, summer time DST an hour ahead, from the year's first day to day n, from 0, at `ends`)
    os.environ["TZ"] = f"STD{-east}DST,0/0,{ends.timetuple().tm_yday - 1}/{ends:%H:%M:%S}"
    time.tzset()
    try:
        yield
    finally:
        if was is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = was
        time.tzset()


@pytest.mark.invariant("LG-5")
def test_lines_written_after_clear_log_come_though_the_clocks_have_gone_back_since(win, qtbot, tmp_path):
    """The flow is open. You choose Clear log in the last seconds of summer time, and the clocks go back an hour. Then
    the scheduler runs the flow: what its block says and how the run ended come into the Log, though by the clock they
    were written before the moment you chose Clear log."""
    flow = write_blocks(tmp_path / "autumn.yaml", {"nightly": NIGHTLY, "one": printing("one speaks")},
                        ["nightly.start -> one.after"])
    win.open_flow(flow)
    with summer_time_ending(2):
        cleared = dt.datetime.now()
        win.log.text.clear_log.trigger()  # (the Log's right-click entry)
        assert eventually(qtbot, lambda: dt.datetime.now() < cleared, timeout=5_000), "the clocks did not go back"
        with going(win, flow, "--trigger", "nightly", gates=()) as proc:
            assert eventually(qtbot, lambda: "one speaks" in messages(win), timeout=20_000), messages(win)
            assert proc.wait(60) == 0
        (run_id,) = [run["id"] for run in runs_of(win, flow)]
        assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")]), messages(win)
