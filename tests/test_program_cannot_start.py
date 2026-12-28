"""A program the editor starts that cannot be started: its file is gone, or it is there and may not be run, as when an
antivirus program blocks it (docs/promises/editor-fixes.yaml, ERR-4).

The editor is the real window (offscreen) and nothing of Qt is replaced: the editor is given the path of a program that
is not there (or that is no program), so starting it fails as it would on your computer. Then the path is right again,
as after you put the file back, and the same open editor starts it."""

import contextlib
import ctypes
import os
import re
import sys
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QDialogButtonBox  # noqa: E402

from taskloom.editor.dialogs import OverlapDialog, RunDialog  # noqa: E402
from tests.ports import closed_port  # noqa: E402
from tests.test_editor_exit import in_dialog, menu_item  # noqa: E402
from tests.test_log_in_context import Line, log_lines  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, eventually, gated, runs_of, tooltip_lines,  # noqa: E402
                                             write_blocks)
from tests.test_rerun_carries_on import (CHOOSE_ON, CHOOSE_ONLY, RUN_ON, RUN_ONLY, choose, entry,  # noqa: E402
                                         history_rows, inputs_window, plain, run_now)
from tests.test_rerun_refusal_seen import select  # noqa: E402
from tests.test_running_flows_bar import NONE, says  # noqa: E402

GONE, BLOCKED = "gone", "there, but it may not be run"
WHAT_TO_DO = "Check that the file is there and may be run; an antivirus program may have blocked it."
AT_ONCE = 5_000  # ms: nothing is waited for; what a busy computer takes
WITH_PARAMETERS = "Run now, with parameters"


@contextlib.contextmanager
def no_program(tmp_path, why: str = GONE):
    """Meanwhile the program that runs flows is not where the editor looks for it, or is no program; gives its path."""
    program = tmp_path / "Program Files" / "taskloom.exe"
    program.parent.mkdir(exist_ok=True)
    if why == BLOCKED:
        program.write_text("not a program", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(sys, "executable", str(program))
        yield program


def check_reason(said: str, program: Path, why: str = GONE):
    """`said` is, in one line, which program could not be started, what the system said, and what to do."""
    found = re.fullmatch(f"{re.escape(str(program))} could not be started. The system said: (.+[^.])\\. "
                         f"{re.escape(WHAT_TO_DO)}", said)
    assert found, said
    if sys.platform != "win32":
        assert found[1] == {GONE: "No such file or directory", BLOCKED: "Permission denied"}[why]
    elif why == GONE:
        assert found[1] == ctypes.FormatError(2).strip().rstrip(".")  # (in the language of this Windows)


def said_of(win, program: Path) -> list[Line]:
    return [line for line in log_lines(win) if str(program) in line.message]


def check_ended(win, qtbot, tab, program: Path, why: str = GONE):
    """The tab's last run ended as failed, and the Log on screen says why, once, as a line of no block."""
    assert eventually(qtbot, lambda: tab.runs[-1].status is not None, AT_ONCE), "the run never ends"
    assert tab.runs[-1].status == "failed" and not tab.running
    assert not tooltip_lines(win, tab)[1].startswith("running")
    assert "running" not in {node.status for node in tab.scene.nodes.values()}
    assert plain(win.log.showing.text()) == "All blocks" and win.bottom_tabs.currentWidget() is win.log
    (line,) = said_of(win, program)
    assert (line.block, line.level) == (None, "ERROR")
    check_reason(line.message, program, why)


def two_blocks(folder: Path, params: dict | None = None) -> Path:
    path = write_blocks(folder / "nightly.yaml", {
        "manual": MANUAL,
        "load": {"type": "logic.python", "config": {"inputs": [], "outputs": ["rows"], "code": "rows = 3"}},
        "save": {"type": "logic.python", "config": {"inputs": ["rows"], "outputs": [], "code": "print(rows)"}},
    }, ["manual.start -> load.after", "load.rows -> save.rows"])
    if params:
        path.write_text(yaml.safe_dump({"params": params, **yaml.safe_load(path.read_text(encoding="utf-8"))},
                                       sort_keys=False), encoding="utf-8")
    return path


# --- the runs of a flow ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("ERR-4")
@pytest.mark.parametrize("why", [GONE, BLOCKED])
def test_the_first_run_of_a_flow_ends_at_once_and_the_next_one_works(win, qtbot, tmp_path, why):
    """Run now, on a flow that never ran: the run ends as failed, the Log says why, nothing shows as running, and Run
    history lists no run. With the program back, Run now works."""
    tab = win.open_flow(two_blocks(tmp_path))
    with no_program(tmp_path, why) as program:
        win.run_flow(tab)
        check_ended(win, qtbot, tab, program, why)
        says(win, qtbot, NONE, AT_ONCE)
        qtbot.waitUntil(lambda: tooltip_lines(win, tab)[1].endswith("not run yet"), timeout=AT_ONCE)
        qtbot.wait(2_500)  # (the editor looks at the runs every 2 s: the line stays)
        check_ended(win, qtbot, tab, program, why)
        assert history_rows(win) == {} and runs_of(win, tab.doc.path) == []

    assert run_now(win, qtbot, tab).status == "success"
    assert list(history_rows(win)) == [1]


@pytest.mark.invariant("ERR-4")
@pytest.mark.parametrize("way", [WITH_PARAMETERS, RUN_ONLY, RUN_ON, CHOOSE_ONLY, CHOOSE_ON])
def test_every_other_way_to_run_ends_at_once_too_with_a_block_selected(win, qtbot, tmp_path, monkeypatch, way):
    """A flow that ran well, a block selected (so the Log shows its lines only), then each other way to start a run: the
    same. The reason is on screen, the blocks keep their results, and Run history has the earlier run only."""
    monkeypatch.setattr(RunDialog, "exec", lambda dialog: True)  # (Run, with the parameters as they are)
    inputs_window(monkeypatch)  # (Run, with the inputs it is filled in with)
    tab = win.open_flow(two_blocks(tmp_path, {"day": {"type": "date", "expr": "today()"}}))
    assert run_now(win, qtbot, tab).status == "success"

    def start():
        if way == WITH_PARAMETERS:
            win.run_flow(tab)
        else:
            entry(win, tab, "save", way).trigger()

    select(win, qtbot, tab, "save")
    with no_program(tmp_path) as program:
        start()
        assert len(tab.runs) == 2
        check_ended(win, qtbot, tab, program)
        says(win, qtbot, NONE, AT_ONCE)
        assert {tab.scene.nodes[block].status for block in ("load", "save")} == {"success"}
        assert list(history_rows(win)) == [1] and len(runs_of(win, tab.doc.path)) == 1

    again = run_now(win, qtbot, tab) if way == WITH_PARAMETERS else choose(win, qtbot, tab, "save", way)
    assert again.status == "success" and sorted(history_rows(win)) == [1, 2]


@pytest.mark.invariant("ERR-4")
def test_with_two_flows_open_only_the_one_that_could_not_start_ends(win, qtbot, tmp_path):
    """One flow runs; another, in its own tab, cannot start: that one ends and says why in its own Log, the first goes
    on and is the one flow counted as running."""
    slow = win.open_flow(write_blocks(tmp_path / "slow.yaml", {"manual": MANUAL, "work": gated("go.txt")},
                                      ["manual.start -> work.after"]))
    win.run_flow(slow)
    qtbot.waitUntil(lambda: slow.scene.nodes["work"].status == "running", timeout=60_000)
    try:
        tab = win.open_flow(two_blocks(tmp_path))
        with no_program(tmp_path) as program:
            win.run_flow(tab)
            check_ended(win, qtbot, tab, program)
        says(win, qtbot, "1 running", AT_ONCE)
        win.tabs.setCurrentWidget(slow)
        assert slow.running and slow.scene.nodes["work"].status == "running" and said_of(win, program) == []
    finally:
        (tmp_path / "go.txt").write_text("")
    qtbot.waitUntil(lambda: not slow.running, timeout=60_000)
    assert slow.runs[-1].status == "success"


@pytest.mark.invariant("ERR-4")
def test_a_queued_run_that_cannot_be_started_ends_too(win, qtbot, tmp_path, monkeypatch):
    """Run now while the flow runs, Queue: when its turn comes, the program is gone. It ends, and the Log says why."""
    monkeypatch.setattr(OverlapDialog, "exec", lambda dialog: setattr(dialog, "choice", OverlapDialog.QUEUE) or True)
    tab = win.open_flow(write_blocks(tmp_path / "slow.yaml", {"manual": MANUAL, "work": gated("go.txt")},
                                     ["manual.start -> work.after"]))
    win.run_flow(tab)
    qtbot.waitUntil(lambda: tab.scene.nodes["work"].status == "running", timeout=60_000)
    win.run_flow(tab)
    with no_program(tmp_path) as program:
        (tmp_path / "go.txt").write_text("")
        qtbot.waitUntil(lambda: len(tab.runs) == 2, timeout=60_000)
        check_ended(win, qtbot, tab, program)
    assert [run.status for run in tab.runs] == ["success", "failed"] and list(history_rows(win)) == [1]


# --- the other programs the editor starts and waits for --------------------------------------------------------------

@pytest.mark.invariant("ERR-4")
def test_a_connection_test_that_cannot_be_started_says_why_and_can_be_pressed_again(win, qtbot, tmp_path):
    """Tools > Connections, Save and test connection: why is said beside the button, which can be pressed again; then
    the test itself runs (here: nothing answers at that port)."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "connections.yaml").write_text(
        f"box: {{kind: ssh, host: 127.0.0.1, port: {closed_port()}, username: me}}\n", encoding="utf-8")
    seen = []

    def test_twice(dialog):
        try:
            with no_program(tmp_path) as program:
                dialog.test_button.click()
                assert eventually(qtbot, dialog.test_button.isEnabled, AT_ONCE), dialog.test_result.text()
                seen.append(program)
                seen.append(plain(dialog.test_result.text()))
            dialog.test_button.click()
            qtbot.waitUntil(dialog.test_button.isEnabled, timeout=60_000)
            seen.append(plain(dialog.test_result.text()))
        finally:
            dialog.reject()

    in_dialog(qtbot, test_twice)
    menu_item(win, "Tools", "Connections").trigger()

    program, first, second = seen
    assert first.startswith("✕ ")
    check_reason(first.removeprefix("✕ "), program)
    assert second.startswith("✕ ") and "could not be started" not in second


@pytest.mark.invariant("ERR-4")
def test_a_connections_window_closed_as_its_test_cannot_be_started_is_let_go(win, qtbot, tmp_path):
    """Save and test connection, then Save at once: the window waits for its test to end before it is deleted, and a
    test that never began is not waited for."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "connections.yaml").write_text("box: {kind: ssh, host: localhost, username: me}\n",
                                                    encoding="utf-8")
    gone = []

    def test_then_save(dialog):
        dialog.destroyed.connect(lambda: gone.append(True))
        dialog.test_button.click()
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()

    with no_program(tmp_path):
        in_dialog(qtbot, test_then_save)
        menu_item(win, "Tools", "Connections").trigger()
        assert eventually(qtbot, lambda: bool(gone), AT_ONCE), "the closed window is never deleted"


@pytest.mark.invariant("ERR-4")
def test_a_python_environment_that_cannot_be_created_says_why_and_can_be_tried_again(win, qtbot, tmp_path):
    """Tools > Python environment, Create environment: why is said where its output comes, and the button can be pressed
    again; then the program itself runs (and says that there is no such Python)."""
    seen = []

    def create_twice(dialog):
        said = dialog.output.toPlainText
        try:
            dialog.python.setText(str(tmp_path / "no-python"))
            with no_program(tmp_path) as program:
                dialog.create_button.click()
                assert eventually(qtbot, dialog.create_button.isEnabled, AT_ONCE), said()
                seen.extend([program, said().splitlines()])
            dialog.create_button.click()
            qtbot.waitUntil(dialog.create_button.isEnabled, timeout=60_000)
            seen.append(said().splitlines())
        finally:
            dialog.reject()

    in_dialog(qtbot, create_twice)
    menu_item(win, "Tools", "Python environment").trigger()

    program, first, both = seen
    command, reason = first
    assert command.startswith("$ taskloom env create")
    check_reason(reason, program)
    assert both[:3] == [command, reason, command] and both[-1].startswith("failed (exit code"), both


@pytest.mark.invariant("ERR-4")
def test_the_python_environment_window_opens_when_its_python_may_not_be_run(win, qtbot, tmp_path):
    """The environment's own Python is there, but may not be run: Tools > Python environment opens and says so, and
    another environment can be created."""
    python = win.home.root / "python-env" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    python.parent.mkdir(parents=True)
    python.write_text("not a program", encoding="utf-8")
    seen = []

    def look(dialog):
        try:
            seen.append(plain(dialog.status.text()))
            qtbot.waitUntil(dialog.create_button.isEnabled, timeout=60_000)  # (the list of its packages has ended)
        finally:
            dialog.reject()

    in_dialog(qtbot, look)
    menu_item(win, "Tools", "Python environment").trigger()

    (status,) = seen
    before = f"In use: {win.home.root / 'python-env'} ("
    assert status.startswith(before) and status.endswith(")"), status
    check_reason(status.removeprefix(before).removesuffix(")"), python, BLOCKED)
