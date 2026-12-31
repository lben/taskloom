"""The last of what mutation testing of the panels in context (docs/promises/panels-in-context.mutants.yaml) found no
test for: a warning about a block that a library writes to the run's own error output, and a flow's tab as a run that
was started elsewhere is found going and ends.
Through the real editor (the `win` fixture), a real run, and one written to the run history as a run writes it."""

import pytest

pytest.importorskip("PySide6")

from taskloom.history import History  # noqa: E402
from tests.test_everyday_fixes import shows_running  # noqa: E402
from tests.test_lines import tab_icon_is  # noqa: E402
from tests.test_log_in_context import Line, all_blocks, log_lines, messages, one_job, run_now, under  # noqa: E402
from tests.test_log_runs_from_elsewhere import run_ends  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually, printing, write_blocks  # noqa: E402


@pytest.mark.invariant("LG-1")
def test_a_librarys_warning_about_a_block_on_the_runs_error_output_is_one_of_that_blocks_lines(win, qtbot, tmp_path):
    """A library that `load` uses writes "warning: load: disk nearly full" to the run's own error output. You press Run
    now: the Log shows it once under All blocks and once under load; under talk, the block after it, it is not."""
    code = "import os\nos.write(2, b'warning: load: disk nearly full\\n')"
    flow = write_blocks(tmp_path / "warns.yaml", {"manual": MANUAL, "talk": printing("talk"), "load": {
        "type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> load.after", "load.done -> talk.after"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)

    def warned(lines: list[Line]) -> int:
        return sum("load: disk nearly full" in line.message for line in lines)

    assert eventually(qtbot, lambda: warned(all_blocks(win)) == 1), messages(win)
    assert (warned(under(win, qtbot, tab, "load")), warned(under(win, qtbot, tab, "talk"))) == (1, 0)


@pytest.mark.invariant("FX-7")
def test_a_flows_tab_shows_a_run_of_elsewhere_as_you_open_it_and_its_end_as_soon_as_the_log_has_it(
        win, qtbot, tmp_path):
    """A run of the flow goes as you open it: at once, its tab has the turning circle. The run then writes 2,500 lines
    (more than the editor reads at one look) and ends well: as soon as the Log has its last line, the tab says so."""
    flow, t = one_job(tmp_path / "long.yaml"), "2026-11-20T09:00:00.000"
    history = History(win.home.history_db)
    try:
        run_id = history.start_run(flow.stem, str(flow.resolve()), {}, t, "manual", counts_for=["manual"])
        tab = win.open_flow(flow)
        assert shows_running(win, tab)

        for i in range(2_500):
            history({"event": "log", "run_id": run_id, "ts": t, "block": "job", "level": "INFO",
                     "message": f"line {i}"})
        history({"event": "run_finished", "run_id": run_id, "ts": t, "status": "success"})
    finally:
        history.close()
    assert shows_running(win, tab)
    assert eventually(qtbot, lambda: (run_id, "success") in run_ends(win), timeout=20_000), messages(win)[-3:]
    assert tab_icon_is(win, tab, "success")
    assert sum(line.block == "job" for line in log_lines(win)) == 2_500
