"""Leave, after Load run state, shows the newest results (docs/promises/load-state.yaml, LS-3 and LS-9), and the
canvas follows the flow's runs again, also a run of elsewhere (docs/promises/panels-in-context.yaml, LG-6).

Through the real editor window (the `win` fixture), Run history's menu, the bar's Leave button and real `taskloom run`
processes, with the helpers of tests/test_load_state.py. Git is the test's own (git_config)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import tests.test_save_and_commit as save_and_commit  # noqa: E402
from tests.test_lines import run_elsewhere, shown  # noqa: E402
from tests.test_load_state import bar, canvas, leave, load_state, loaded_bar, start_again  # noqa: E402
from tests.test_log_runs_from_elsewhere import going, open_gate, speaks_twice, written  # noqa: E402
from tests.test_paths_editor_running import (NIGHTLY, eventually, printing, running_run,  # noqa: E402
                                             wait_without_the_editor, write_blocks)
from tests.test_rerun_carries_on import full_run, under  # noqa: E402

git_config = save_and_commit.git_config  # its autouse fixture, bound (not imported) so that pyflakes passes


@pytest.mark.invariant("LS-3")
@pytest.mark.invariant("LS-9")
def test_leave_after_taskloom_starts_again_shows_the_results_of_the_first_run_of_all(win, qtbot, tmp_path):
    """The first run of all in this Taskloom folder (run #1: 10 orders) is the flow's only run. You load its state and
    close Taskloom; started again, the flow has that state loaded. Leave: the bar goes, and the newest results show,
    those of run #1 (10 orders)."""
    tab, first = full_run(win, qtbot, tmp_path, rows=10)
    assert first.run == 1, first
    load_state(win, qtbot, first.run)
    says = loaded_bar(win, first.run)
    win.close()
    QApplication.processEvents()
    [tab] = start_again(win, qtbot).tabs_list()
    assert eventually(qtbot, lambda: bar(tab) == says, timeout=10_000), bar(tab)

    leave(tab)

    assert bar(tab) is None and "10 rows" in under(tab, "load_orders"), (bar(tab), canvas(tab))


@pytest.mark.invariant("LS-3")
@pytest.mark.invariant("LG-6")
def test_after_leave_the_canvas_follows_a_run_of_elsewhere_as_it_goes(win, qtbot, tmp_path):
    """The scheduler ran the flow (nightly, then one, then two) once. You load that run's state, then Leave. The
    scheduler runs it again, and two waits: the canvas shows that run as it goes, one done and two running, as for a
    run started here."""
    flow = write_blocks(tmp_path / "nightly.yaml", {
        "nightly": NIGHTLY, "one": printing("one speaks"), "two": speaks_twice("two")},
        ["nightly.start -> one.after", "one.done -> two.after"])
    tab = win.open_flow(flow)
    open_gate(flow)
    before = run_elsewhere(win, flow, "--trigger", "nightly")
    assert eventually(qtbot, lambda: shown(tab, ["one", "two"]) == {"one": ("success", before),
                                                                     "two": ("success", before)}), shown(tab)
    load_state(win, qtbot, before)
    assert bar(tab) == loaded_bar(win, before)
    leave(tab)
    assert bar(tab) is None
    (tmp_path / "two.txt").unlink()

    with going(win, flow, "--trigger", "nightly"):
        wait_without_the_editor(lambda: len(written(win, "two begins")) == 2)  # (run #1 said it too)
        again = running_run(win, flow)
        going_on = {"one": ("success", again), "two": ("running", again)}
        assert eventually(qtbot, lambda: shown(tab, ["one", "two"]) == going_on), (again, shown(tab))
