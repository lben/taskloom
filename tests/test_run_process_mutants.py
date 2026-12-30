"""What the editor reads from a run's process and how it says that the process died (taskloom/editor/runs.py), where a
bug planted there (docs/promises/everyday-fixes.mutants.yaml) was seen by no other test. Through the real editor and
the real run process."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from shiboken6 import isValid  # noqa: E402

from tests.test_lines import wait_runs  # noqa: E402
from tests.test_panels_in_context_window_mutants import quiet_block  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, eventually, history_rows, printing, visible_ask,  # noqa: E402
                                             write_blocks)

assert quiet_block  # (a fixture these tests use)


def messages(win) -> list[tuple[str, str]]:
    """(level, message) of each line of the Log."""
    return [(entry["level"], entry["message"]) for entry in win.log.entries]


@pytest.mark.invariant("FX-2")
def test_a_run_killed_while_it_asks_you_keeps_what_it_printed_and_the_log_and_run_history_say_how_it_ended(
        win, qtbot, tmp_path):
    """A run prints a line and asks you something, and its process is killed while the question waits. The question
    closes. The Log has the line, then that the process stopped, as an error, and that the question closed as the run
    failed. Run history has the run as failed, with how long it took."""
    tab = win.open_flow(write_blocks(tmp_path / "asks.yaml", {
        "manual": MANUAL, "says": printing("said before"),
        "region": {"type": "logic.ask_user", "config": {"prompt": "Which region?", "kind": "text"}}},
        ["manual.start -> says.after", "says.done -> region.after"]))
    win.run_action.trigger()
    dialog = visible_ask(qtbot, win)

    tab.runs[-1].proc.kill()

    run = wait_runs(qtbot, tab, 1)
    assert eventually(qtbot, lambda: not isValid(dialog) or not dialog.isVisible())
    said = messages(win)
    assert ("INFO", "said before") in said, said
    stopped, closed = said[-2:]
    assert stopped[0] == "ERROR" and re.fullmatch(r"the run process stopped unexpectedly \(exit code \d+\)",
                                                  stopped[1]), said
    assert closed == ("WARNING", "question closed without an answer: the run ended (failed)"), said
    (row,) = history_rows(win)
    assert (row[0], row[3]) == (str(run), "failed") and re.fullmatch(r"\d+\.\d s", row[4]), row


@pytest.mark.invariant("FX-2")
def test_an_error_line_of_a_program_that_is_not_utf_8_is_in_the_log_with_a_mark_where_it_cannot_be_read(
        win, qtbot, tmp_path):
    """A program that a block uses writes "café au lait" to its errors as Windows writes it in Western Europe: its é is
    one byte, which is not UTF-8. The Log has the line, with a mark for the é, and the line the block printed after."""
    tab = win.open_flow(write_blocks(tmp_path / "program.yaml", {
        "manual": MANUAL, "talk": {"type": "logic.python", "config": {
            "inputs": [], "outputs": [],
            "code": "import os\nos.write(2, 'café au lait\\n'.encode('cp1252'))\nprint('after')\n"}}},
        ["manual.start -> talk.after"]))
    win.run_action.trigger()

    wait_runs(qtbot, tab, 1)
    said = messages(win)
    assert ("OUTPUT", "caf\ufffd au lait") in said and ("INFO", "after") in said, said


@pytest.mark.invariant("FX-2")
@pytest.mark.usefixtures(quiet_block.__name__)
def test_what_taskloom_says_before_it_refuses_a_run_is_an_error_in_the_log_as_the_refusal_is(win, qtbot, tmp_path):
    """The flow manual -> quiet uses a Global block, a file in your blocks folder, which is broken after the editor has
    read it. You run the flow: the run refuses. Both what it says first, that the file did not load, and why it refuses
    are errors in the Log, not output of a block."""
    tab = win.open_flow(write_blocks(tmp_path / "quiet.yaml", {"manual": MANUAL, "quiet": {"type": "user.quiet"}},
                                     ["manual.start -> quiet.after"]))
    (file,) = win.home.blocks_dir.glob("*.py")
    file.write_text("this is not Python\n")
    win.run_action.trigger()

    wait_runs(qtbot, tab, 1)
    said = messages(win)
    assert [level for level, message in said if message.startswith("warning: could not load user block file")
            ] == ["ERROR"], said
    assert [level for level, message in said if message.startswith("error: quiet: ")] == ["ERROR"], said
