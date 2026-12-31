"""What Save as says and shows, word for word: its file window, its messages, its line in the status bar
(docs/promises/save-as-and-amend.yaml, SA-1 to SA-4). Each test sees mistakes that the tests of test_save_as.py let
through: a text that is cut off or names another file, a window that opens in another folder, a line that stays.

Driven through the real editor (the `win` fixture), as test_save_as.py."""

import copy
import os
import stat
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QComboBox, QLineEdit, QMessageBox  # noqa: E402

import tests.test_commit_history as commit_history  # noqa: E402
import tests.test_save_and_commit as save_and_commit  # noqa: E402
from tests.test_lines import tooltip_lines  # noqa: E402
from tests.test_log_runs_from_elsewhere import TWO_LOOKS, going, open_gate, speaks_twice, written  # noqa: E402
from tests.test_new_blocks import speaks  # noqa: E402
from tests.test_paths_editor_editing import PYTHON, clean, flow_file, menu, type_in  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, YEARLY, eventually, runs_of, tab_icon_shows,  # noqa: E402
                                             write_blocks)
from tests.test_save_and_commit import (commit, known_identity, needs_git, new_repo, save_as_copy,  # noqa: E402
                                        status_bar, windows_opened)

git_config = save_and_commit.git_config  # autouse fixtures of those files, bound here (not imported: pyflakes)
windows_closed = commit_history.windows_closed

def message(win, monkeypatch, act) -> tuple[str, str]:
    """The one message that act() shows, in front of the editor's window: its title and its text."""
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda parent, title, text: shown.append((parent is win, title, text))))
    act()
    assert len(shown) == 1 and shown[0][0], f"not one message of the editor's window: {shown}"
    return shown[0][1:]


def file_window(win, act) -> dict:
    """What the file window that act() opens shows, before it is cancelled."""
    seen = {}

    def look(window):
        types = next(box for box in window.findChildren(QComboBox) if box.objectName() == "fileTypeCombo")
        seen.update(title=window.windowTitle(), own=window.parentWidget().window() is win,
                    name=next(e for e in window.findChildren(QLineEdit) if e.objectName() == "fileNameEdit").text(),
                    folder=Path(window.directory().absolutePath()).resolve(),
                    types=[types.itemText(n) for n in range(types.count())])

    assert len(windows_opened(win, act, look)) == 1
    return seen


@pytest.mark.invariant("SA-1")
@pytest.mark.invariant("SA-2")
@pytest.mark.skipif(sys.platform == "darwin", reason="on a Mac, Qt's own file window writes in the settings of the "
                                                         "person whose Mac it is (the folders visited last)")
@pytest.mark.parametrize("which", ["a flow with a file", "a new flow", "a new flow whose name was emptied"])
def test_the_file_window_begins_at_the_flows_own_file_or_at_a_new_flows_name(win, tmp_path, monkeypatch, which):
    """File → Save as… opens a file window titled Save flow, in front of the editor, that lists flow files. It is in
    the flow's folder, with the flow's file name in it; for a new flow, in the folder the editor was started in, with
    the name its tab shows, or flow.yaml when you emptied its Name (Flow tab). Cancelled, nothing is saved."""
    here = tmp_path / "started here"
    here.mkdir()
    monkeypatch.chdir(here)
    folder, name = here, "untitled.yaml"
    if which != "a flow with a file":
        menu(win, "New flow").trigger()
        assert win.tabs.tabText(win.tabs.currentIndex()).startswith("untitled")
        if which == "a new flow whose name was emptied":
            type_in(win.flow_settings.name, "")
            name = "flow.yaml"
    else:
        folder, name = tmp_path / "Monthly Reports", "nightly.yaml"
        folder.mkdir()
        flow = flow_file(folder / name, {"python": PYTHON}, name="Nightly orders")
        win.open_flow(flow)

    seen = file_window(win, lambda: menu(win, "Save as…").trigger())

    assert seen == {"title": "Save flow", "own": True, "name": name, "folder": folder.resolve(),
                    "types": ["Taskloom flows (*.yaml *.yml)"]}
    assert list(here.iterdir()) == []
    clean(win)


@pytest.mark.invariant("SA-3")
def test_the_refusal_of_a_file_open_in_another_tab_says_which_and_what_to_do(win, tmp_path, monkeypatch):
    """Save as onto a file that another tab holds: the message names the file, where it is, and the two ways on."""
    theirs = flow_file(tmp_path / "nightly.yaml", {"python": PYTHON}).resolve()
    win.open_flow(theirs)
    win.open_flow(flow_file(tmp_path / "mine.yaml", {"python": PYTHON}))

    said = message(win, monkeypatch, lambda: save_as_copy(win, monkeypatch, theirs))

    assert said == ("Cannot save flow", f"nightly.yaml is open in another tab, so this flow is not saved over it:\n"
                    f"{theirs}\n\nChoose another file, or close the tab nightly.yaml first, then save again.")


@pytest.mark.invariant("SA-1")
@pytest.mark.skipif(sys.platform != "win32" and os.geteuid() == 0, reason="root can write to any folder")
def test_the_message_when_a_file_cannot_be_written_says_why_and_what_to_check(win, tmp_path, monkeypatch):
    """Save as into a folder you may not write to (on Windows: over a read-only file): the message has the system's own
    reason, then what to check, with the folder and the file, and that another place can be chosen."""
    folder = (tmp_path / "read only").resolve()
    folder.mkdir()
    target = folder / "copy.yaml"
    if sys.platform == "win32":
        target.write_text("kept")
    win.open_flow(flow_file(tmp_path / "original.yaml", {"python": PYTHON}))
    locked = target if sys.platform == "win32" else folder
    locked.chmod(stat.S_IREAD if sys.platform == "win32" else stat.S_IRUSR | stat.S_IXUSR)
    try:
        title, text = message(win, monkeypatch, lambda: save_as_copy(win, monkeypatch, target))
    finally:
        locked.chmod(stat.S_IRWXU)

    why, _, check = text.partition("\n\n")
    assert title == "Cannot save flow" and "denied" in why, (title, text)
    assert check == (f"The flow is not saved. Check that the folder {folder} is there, has room and lets you write to "
                     "it, and that copy.yaml is not read-only or open in another program; or save it in another place "
                     "(File → Save as…).")


@needs_git
@pytest.mark.invariant("SA-1")
def test_the_message_when_the_history_cannot_be_copied_is_the_editors_own(win, tmp_path, monkeypatch):
    """Save as of a flow in Git, on a computer that knows no name and email to commit with yet: a message in front of
    the editor says that the copy is saved without the history of the original, and why."""
    repo = new_repo(tmp_path / "flows")
    flow = flow_file(repo / "original.yaml", {"python": PYTHON})
    commit(repo, "The flow", "original.yaml")
    win.open_flow(flow)

    title, text = message(win, monkeypatch, lambda: save_as_copy(win, monkeypatch, repo / "copy.yaml"))

    assert title == "Saved, history not copied"
    assert text.startswith("copy.yaml is saved, but without the Git history of original.yaml: "), text
    assert "None" not in text and (repo / "copy.yaml").exists()


@needs_git
@pytest.mark.invariant("SA-4")
def test_the_line_on_the_copys_schedules_and_history_is_whole_and_goes_after_half_a_minute(win, tmp_path, monkeypatch,
                                                                                           git_config):
    """A flow in Git with a Schedule block and a `triggers:` list written by hand. The status bar says all three of its
    copy, one after the other: what was taken off (both), and that it has the original's history. It has a time to go
    by itself, half a minute: long enough to be read, and not there for good."""
    known_identity(git_config)
    repo = new_repo(tmp_path / "flows")
    original = flow_file(repo / "original.yaml", {"nightly": copy.deepcopy(YEARLY), "work": PYTHON},
                         ["nightly.start -> work.after"], triggers=[{"schedule": {"cron": "0 7 * * MON-FRI"}}])
    commit(repo, "The nightly flow", "original.yaml")
    win.open_flow(original)

    save_as_copy(win, monkeypatch, repo / "copy.yaml")

    assert status_bar(win) == ("copy.yaml does not run by itself: Active is unticked in its Schedule blocks and the "
                               "triggers: list is left out.  Saved copy.yaml with the Git history of original.yaml "
                               "(1 commit). Changes since original.yaml's last commit are not committed yet.")
    timers = [t for t in win.statusBar().findChildren(QTimer, "", Qt.FindDirectChildrenOnly) if t.isActive()]
    assert len(timers) == 1 and 20_000 < timers[0].remainingTime() <= 30_500, "the line has no time to go"


@pytest.mark.invariant("SA-1")
def test_with_two_runs_of_the_file_going_as_a_copy_is_saved_over_it_the_tab_shows_them_and_how_they_end(
        win, qtbot, tmp_path, monkeypatch):
    """The file you choose held another flow, which runs twice at once in terminals. The copy's tab shows that it runs,
    and once both have ended, how: both count, as they ended after the copy was saved."""
    begin, edges = {"start": MANUAL}, ["start.start -> work.after"]
    old = write_blocks(tmp_path / "old.yaml", {**begin, "work": speaks_twice("work")}, edges)
    win.open_flow(write_blocks(tmp_path / "original.yaml", {**begin, "work": speaks("original")}, edges))
    with going(win, old, gates=("work",)) as first, going(win, old, gates=("work",)) as second:
        assert eventually(qtbot, lambda: len(written(win, "work begins")) == 2, 60_000)

        save_as_copy(win, monkeypatch, old)

        copied = win.current
        for _ in range(2):
            assert tooltip_lines(win, copied)[1].startswith("running"), tooltip_lines(win, copied)
            qtbot.wait(TWO_LOOKS)
        assert [run["status"] for run in runs_of(win, old)] == ["running", "running"]
        open_gate(old, "work")
        assert (first.wait(60), second.wait(60)) == (0, 0)
    assert eventually(qtbot, lambda: tab_icon_shows(win, copied, "success", clock=False)), tooltip_lines(win, copied)
    (said,) = tooltip_lines(win, copied)[1:]
    assert said.startswith("start: ok 20"), said
