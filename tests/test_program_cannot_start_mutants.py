"""A program the editor starts that cannot be started (docs/promises/editor-fixes.yaml, ERR-4): two more cases, with
the flows and helpers of tests/test_program_cannot_start.py.

The editor is the real window (offscreen), given the path of a program that is not there. In the second test Qt's
words for why are those it says on Windows, where what the system says ends with a full stop, so that case is seen on
every computer; on Windows, tests/test_program_cannot_start.py reads what Windows itself says."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QProcess, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_paths_editor_running import eventually  # noqa: E402
from tests.test_program_cannot_start import (AT_ONCE, WHAT_TO_DO, check_ended, no_program, said_of,  # noqa: E402
                                             two_blocks)
from tests.test_rerun_carries_on import RUN_ONLY, entry, run_now  # noqa: E402

WINDOWS_SAYS = "The system cannot find the file specified."  # what Windows says of a program that is not there


@pytest.mark.invariant("ERR-4")
def test_a_rerun_that_cannot_be_started_brings_the_log_to_the_front_to_say_why(win, qtbot, tmp_path):
    """A flow that ran well, and Data preview in front (its tab clicked): Run only this block on save cannot be started.
    The Log comes to the front, with the line that says why."""
    tab = win.open_flow(two_blocks(tmp_path))
    assert run_now(win, qtbot, tab).status == "success"
    bar = win.bottom_tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(win.bottom_tabs.indexOf(win.preview)).center())
    assert win.bottom_tabs.currentWidget() is win.preview

    with no_program(tmp_path) as program:
        entry(win, tab, "save", RUN_ONLY).trigger()
        check_ended(win, qtbot, tab, program)


@pytest.mark.invariant("ERR-4")
def test_what_the_system_said_with_its_full_stop_is_said_with_one(win, qtbot, tmp_path, monkeypatch):
    """Run now, the program is not there, and Qt says why in Windows' words, a sentence with its full stop: the Log's
    line says it with one full stop, not two."""
    monkeypatch.setattr(QProcess, "errorString", lambda proc: f"Process failed to start: {WINDOWS_SAYS}")
    tab = win.open_flow(two_blocks(tmp_path))

    with no_program(tmp_path) as program:
        win.run_flow(tab)
        assert eventually(qtbot, lambda: tab.runs[-1].status is not None, AT_ONCE), "the run never ends"

    (line,) = said_of(win, program)
    assert line.message == f"{program} could not be started. The system said: {WINDOWS_SAYS} {WHAT_TO_DO}"
