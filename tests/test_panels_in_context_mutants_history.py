"""What Run history and a block's Results of this block… list of the runs a block took part in, word for word, and as
far back as the flow's own list goes. Through the real editor (the `win` fixture) and runs written to the run history
as a run writes them."""

import pytest

pytest.importorskip("PySide6")

from tests.test_history_selection import show_history  # noqa: E402
from tests.test_lines import in_block_results, results_table  # noqa: E402
from tests.test_log_in_context import one_job, under  # noqa: E402
from tests.test_panels_in_context_mutants_log import record  # noqa: E402

RUNS = 201  # one more than Run history lists of a flow


def listed(table) -> list[list[str]]:
    return [[table.item(r, c).text() for c in range(table.columnCount())] for r in range(table.rowCount())]


@pytest.mark.invariant("CX-2")
def test_a_blocks_runs_and_results_reach_as_far_back_as_the_flows_runs_and_say_who_started_each(
        win, qtbot, tmp_path, monkeypatch):
    """201 runs of a flow, its block `job` in each, started by its Manual start. Run history lists as many of them
    with `job` selected as with no block selected, the same runs; so does Results of this block…, whose rows say each
    run's number, when it started, "manual" and how the block ended, with what it gave."""
    flow = one_job(tmp_path / "often.yaml")
    t = "2026-11-20T09:{:02d}:{:02d}.000".format
    for n in range(RUNS):
        record(win, flow, [(t(n // 60, n % 60), {"event": "block_started", "block": "job", "attempt": 1}),
                           (t(n // 60, n % 60), {"event": "block_finished", "block": "job", "status": "success",
                                                 "attempts": 1, "summary": f"gave {n}"}),
                           (t(n // 60, n % 60), {"event": "run_finished", "status": "success"})])
    tab = win.open_flow(flow)
    show_history(win)
    table = win.history_panel.table
    flows = [row[0] for row in listed(table)]
    assert len(flows) < RUNS

    under(win, qtbot, tab, "job")
    show_history(win)
    assert [row[0] for row in listed(table)] == flows

    rows = in_block_results(win, tab, "job", monkeypatch, lambda dialog: listed(results_table(dialog)))
    assert [row[0] for row in rows] == flows
    assert rows[0] == [flows[0], "2026-11-20 09:03:20", "manual", "success", f"gave {RUNS - 1}"]
