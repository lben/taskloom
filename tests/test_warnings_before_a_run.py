"""The warnings the editor's check before a run finds (a block's mistake that does not stop the run): Validate shows
them in the Log, and Run now leaves them to the run, which says each once (docs/promises/panels-in-context.yaml, LG-1
and LG-7; docs/promises/validate-docs-fixes.yaml, VAL-1).

Driven through the real editor (the `win` fixture): Validate's menu entry, Run now, blocks clicked on the canvas, and a
real run of the same flow started elsewhere (`taskloom run`, as the scheduler service starts it). What the Log shows
is read from its text on screen (tests/test_log_in_context.py's log_lines)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_lines import wait_runs  # noqa: E402
from tests.test_log_in_context import messages, under  # noqa: E402
from tests.test_log_runs_from_elsewhere import going, open_gate, speaks_twice  # noqa: E402
from tests.test_paths_editor_running import MANUAL, NIGHTLY, eventually, printing, write_blocks  # noqa: E402

# A block nothing leads to, with a setting its type does not have: a warning, not a problem that stops a run.
SPARE = {"type": "logic.python", "config": {"code": "output = 1", "colour": 3}}


def warnings(win) -> list[str]:
    """The Log's warnings about the spare block's setting, as it shows them."""
    return [message for message in messages(win) if "colour" in message]


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("VAL-1")
def test_validate_on_a_flow_whose_only_mistake_is_a_warning_shows_the_warning_in_the_log(win, qtbot, tmp_path):
    """A flow runs, but one block nothing leads to has a setting its type does not have. You press Validate: no box
    opens, the status bar says no problems were found, and the Log shows the warning, once, under that block."""
    flow = write_blocks(tmp_path / "warned.yaml", {"manual": MANUAL, "job": printing("the job speaks"),
                                                   "spare": SPARE}, ["manual.start -> job.after"])
    tab = win.open_flow(flow)

    win.validate_action.trigger()  # F7

    assert win.message_boxes == []
    assert "no problems found" in win.statusBar().currentMessage()
    assert len(warnings(win)) == 1, messages(win)
    lines = under(win, qtbot, tab, "spare")
    assert [line.level for line in lines if "colour" in line.message] == ["WARNING"], lines
    assert [line for line in under(win, qtbot, tab, "job") if "colour" in line.message] == []


@pytest.mark.invariant("LG-7")
def test_run_now_beside_a_run_of_elsewhere_shows_the_flows_warning_once_for_each_run(win, qtbot, tmp_path):
    """The scheduler's run of a flow goes, its lines in the Log, when you press Run now; one block nothing leads to has
    a setting its type does not have. While both runs go, the Log shows that warning twice: once said by each run,
    never a third time by the editor's check before your run."""
    flow = write_blocks(tmp_path / "beside.yaml", {
        "manual": MANUAL, "yours": speaks_twice("yours"), "nightly": NIGHTLY, "theirs": speaks_twice("theirs"),
        "spare": SPARE}, ["manual.start -> yours.after", "nightly.start -> theirs.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=("yours", "theirs")) as proc:
        assert eventually(qtbot, lambda: "theirs begins" in messages(win), timeout=30_000), messages(win)
        assert len(warnings(win)) == 1, messages(win)  # (theirs said it)
        win.run_action.trigger()  # Run now
        both = eventually(qtbot, lambda: {"theirs begins", "yours begins"} <= set(messages(win)), timeout=30_000)
        assert both, messages(win)

        assert len(warnings(win)) == 2, messages(win)

        open_gate(flow, "theirs")
        open_gate(flow, "yours")
        assert proc.wait(60) == 0
        wait_runs(qtbot, tab, 1)
