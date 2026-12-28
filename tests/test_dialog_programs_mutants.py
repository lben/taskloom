"""The program the Python environment window starts, while it runs and once its window is closed (docs/promises/
editor-fixes.yaml, ERR-4: the change that made a program that cannot be started say so also changed how this window
starts its programs, and when a window closed while its program runs is deleted).

The window is the real one (offscreen). The taskloom program it starts is a stand-in: it says a line on its output and
one on its error stream, then waits for a file of the test's before it ends. So the test sees what the window shows
while the program runs, and decides when it ends."""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QDialogButtonBox  # noqa: E402

from taskloom.editor import dialogs  # noqa: E402
from taskloom.launch import ARGS_VARIABLE  # noqa: E402
from tests.test_editor_exit import in_dialog, menu_item  # noqa: E402
from tests.test_paths_editor_running import eventually  # noqa: E402

STARTED = 30_000  # ms: a Python program started and saying its lines, on a busy computer
STAND_IN = """\
import json, os, pathlib, sys, time
args = json.loads(os.environ[{variable!r}])
print("working on " + " ".join(args))
print("a warning", file=sys.stderr)
folder, given_up = pathlib.Path({folder!r}), time.monotonic() + 120
while not (folder / ("go-" + args[1] + ".txt")).exists():
    if time.monotonic() > given_up:
        sys.exit(1)
    time.sleep(0.05)
with (folder / "done.txt").open("a", encoding="utf-8") as done:
    done.write(" ".join(args) + " in " + os.environ.get("TASKLOOM_HOME", "no Taskloom folder") + "\\n")
"""


def stand_in(monkeypatch, folder):
    """The taskloom program the window starts, made the stand-in; `env create` waits for go-create.txt in `folder`,
    `env pip list` for go-pip.txt. The test's own environment does not ask Python to write its output at once: only
    what the window gives its program does."""
    monkeypatch.delenv("PYTHONUNBUFFERED", raising=False)
    program = folder / "stand_in.py"
    program.write_text(STAND_IN.format(variable=ARGS_VARIABLE, folder=str(folder)), encoding="utf-8")
    monkeypatch.setattr(dialogs, "runner_command", lambda: [sys.executable, str(program)])


def let_end(folder):
    for step in ("create", "pip"):
        (folder / f"go-{step}.txt").write_text("", encoding="utf-8")


@pytest.mark.invariant("ERR-4")
def test_what_creating_the_environment_says_shows_while_it_still_runs(win, qtbot, tmp_path, monkeypatch):
    """Tools > Python environment, Create environment: the command, then what the program says on its output and on
    its error stream, show in the window while it still runs; then that it is done, and the list of packages."""
    stand_in(monkeypatch, tmp_path)
    seen = []

    def create(dialog):
        said = dialog.output.toPlainText
        try:
            dialog.python.setText(sys.executable)
            dialog.create_button.click()
            eventually(qtbot, lambda: "a warning" in said() and "working on" in said(), STARTED)
            seen.append(said().splitlines())
            let_end(tmp_path)
            qtbot.waitUntil(dialog.create_button.isEnabled, timeout=STARTED)
            seen.append(said().splitlines())
        finally:
            let_end(tmp_path)
            dialog.reject()

    in_dialog(qtbot, create)
    menu_item(win, "Tools", "Python environment").trigger()

    create_it = f"env create --python {sys.executable}"
    running, ended = seen
    assert running == [f"$ taskloom {create_it}", f"working on {create_it}", "a warning"], running
    assert ended == [*running, "done", "$ taskloom env pip list", "working on env pip list", "a warning", "done"], ended


@pytest.mark.invariant("ERR-4")
def test_a_window_closed_while_creating_is_deleted_once_creating_and_the_list_after_it_have_ended(
        win, qtbot, tmp_path, monkeypatch):
    """Create environment, then Close while it runs: creating it and the list of packages after it run to their end,
    in this editor's Taskloom folder, and only then is the closed window deleted."""
    stand_in(monkeypatch, tmp_path)
    windows, gone = [], []

    def create_then_close(dialog):
        try:
            dialog.destroyed.connect(lambda: gone.append(True))
            windows.append(dialog)
            dialog.python.setText(sys.executable)
            dialog.create_button.click()
            eventually(qtbot, lambda: "working on" in dialog.output.toPlainText(), STARTED)
        finally:
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Close).click()

    in_dialog(qtbot, create_then_close)
    menu_item(win, "Tools", "Python environment").trigger()

    (dialog,) = windows
    try:
        (tmp_path / "go-create.txt").write_text("", encoding="utf-8")
        assert eventually(qtbot, lambda: "working on env pip list" in dialog.output.toPlainText(), STARTED)
        assert not gone, "the window was deleted while its program ran"
    finally:
        let_end(tmp_path)
    assert eventually(qtbot, lambda: bool(gone), STARTED), "the closed window is never deleted"
    home = win.home.root
    assert (tmp_path / "done.txt").read_text(encoding="utf-8").splitlines() == [
        f"env create --python {sys.executable} in {home}", f"env pip list in {home}"]
