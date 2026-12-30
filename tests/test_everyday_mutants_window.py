"""The editor and flows whose file cannot be read now, or whose drive does not answer (FX-3, FX-4), and what the tab of
a flow says of its runs (FX-7): word for word what the list of flows, Tools > Check flows… and a tab's tooltip say, when
they say it, and how often the editor asks the drive of a scheduled flow.

Through the real editor window, used by its menus and read from what it shows. A drive that does not answer is a folder
that every touch of waits for (tests/hung_drive.py). These are the tests for bugs that mutation testing planted in the
editor and no test noticed."""

import contextlib
import datetime as dt
import itertools
import os
import sqlite3
import time
import types
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QLabel, QMessageBox  # noqa: E402

from taskloom.editor import window  # noqa: E402
from taskloom.flow import load_flow  # noqa: E402
from taskloom.scheduler import STATE_TABLES, schedule_key  # noqa: E402
from tests.flow_list import listed, the_row  # noqa: E402
from tests.hung_drive import Drive  # noqa: E402
from tests.test_everyday_mutants_scheduler import RIGHT_PATH, answering_by_itself  # noqa: E402
from tests.test_lines import run_elsewhere, tab_icon_is, tooltip_lines, wait_runs  # noqa: E402
from tests.test_paths_editor_editing import (LEFTOVER, LEFTOVER_EDGES, clean, flow_file, menu, press,  # noqa: E402
                                             saved, when_dialog_shows)
from tests.test_paths_editor_running import MANUAL, YEARLY, eventually, gated, printing, write_blocks  # noqa: E402
from tests.test_running_flows_bar import HOURLY, SOON, next_yearly, recorded, scheduled, service_on  # noqa: E402
from tests.test_scheduled_files_out_of_reach import (WINDOW_WAITS, drive, on_the_drive, rows_say,  # noqa: E402
                                                     what_rows_say)
from tests.test_scheduler_mutants_state import record_run  # noqa: E402

assert drive  # (a fixture these tests use)

WAITING = "Checking your flows: waiting for a drive to answer"
UNSAVED = "\n\nNot fixed, because they have unsaved changes (save them and check again): "
SILENT = "\n\nNot fixed, because their drive does not answer (connect it and check again): "


@pytest.fixture
def far(request) -> Drive:
    """A drive that this test can have stop answering (it answers again when the test ends)."""
    return request.getfixturevalue(drive.__name__)


def fixable(path: Path) -> Path:
    """A flow file with a mistake that Check flows can fix."""
    return flow_file(path, LEFTOVER, LEFTOVER_EDGES)


def check_flows(win, do) -> str:
    """Tools > Check flows…: do(dialog) in the window it opens, which must then close. What that window said."""
    said = []
    when_dialog_shows(win, lambda dialog: (said.append(dialog.details.toPlainText()), do(dialog)))
    menu(win, "Check flows…").trigger()
    assert said, "Check flows… opened no window"
    return said[0]


def backup_of(win, flow: Path, original: bytes) -> Path:
    """The one copy of the flow in the backups folder: the file as it was."""
    (backup,) = (win.home.root / "backups").glob(f"{flow.stem}-*.yaml")
    assert backup.read_bytes() == original
    return backup


# --- the list of flows ------------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-4")
def test_the_rows_say_which_path_to_correct_and_when_a_flow_of_every_hour_runs_next(win, qtbot, tmp_path):
    """scheduled.yaml lists a flow of every hour, which the scheduler service last ran 5 minutes ago; one with a null
    character in its path; and one that runs now, and in whose file's place there is now a folder. The first one's row
    says its next run, an hour after the last; the other two say, word for word, that the path is to be corrected in
    scheduled.yaml, the one that runs in its only row, after since when it runs."""
    hourly, archive = scheduled(win, tmp_path / "hourly.yaml", HOURLY), scheduled(win, tmp_path / "archive.yaml")
    last = dt.datetime.now().astimezone() - dt.timedelta(minutes=5)
    run_id = record_run(win.home.root, "archive", archive, None)
    with contextlib.closing(sqlite3.connect(win.home.history_db, timeout=30)) as db, db:
        for table in STATE_TABLES:
            db.execute(table)
        db.execute("INSERT INTO schedule_state VALUES (?, ?)",
                   (schedule_key(hourly.resolve(), 0, load_flow(hourly).triggers[0]), last.isoformat()))
    archive.unlink()
    archive.mkdir()
    win.home.set_scheduled(tmp_path / "dri\0ve" / "nightly.yaml", True)

    correct = "its file cannot be read now: correct its path in scheduled.yaml"
    since = recorded(win, "started", run_id)[11:19]
    expected = [("Running now", "archive", f"running since {since} (run #{run_id})  ·  {correct}"),
                ("Waiting", "hourly", f"next run {last + dt.timedelta(hours=1):%Y-%m-%d %H:%M:%S}"),
                ("Waiting", "nightly", correct)]

    def rows():
        return [(row.under, row.name, row.says) for row in listed(win, qtbot)]

    with service_on(win):
        assert eventually(qtbot, lambda: rows() == expected, SOON), rows()


@pytest.mark.invariant("FX-3")
def test_the_rows_stay_as_they_were_while_a_drive_is_slow_and_it_is_asked_only_now_and_then(
        win, qtbot, far, monkeypatch):
    """A flow on a drive is scheduled, and its row says its next run. The editor asks the drive about it only every 2
    seconds: soon a second goes by in which it does not. Then the drive does not answer for a second and a half: the
    row says the next run all along."""
    (flow,) = on_the_drive(win, far, "nightly")
    says, file, asked, stat = f"next run {next_yearly()}", str(flow.resolve()), [], os.stat

    def counted(path, *args, **kwargs):
        if str(path) == file:
            asked.append(time.monotonic())
        return stat(path, *args, **kwargs)

    with service_on(win):
        assert rows_say(win, qtbot, ("nightly",), says, SOON), what_rows_say(win, qtbot)
        with monkeypatch.context() as patch:
            patch.setattr(os, "stat", counted)
            qtbot.waitUntil(lambda: bool(asked), timeout=SOON)
            assert eventually(qtbot, lambda: time.monotonic() - asked[-1] >= 1, SOON), \
                f"the drive was asked {len(asked)} times, never a second apart"

        far.stop_answering()
        stopped, seen = time.monotonic(), set()
        while time.monotonic() - stopped < 1.5:
            seen.add(the_row(listed(win, qtbot), "nightly").says)
        assert far.asked_by(os.getpid()) and seen == {says}, seen


# --- Check flows ------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-4")
def test_check_flows_says_word_for_word_which_files_it_cannot_read(win, tmp_path):
    """Open are a good flow, one whose file was deleted since, and a new one never saved; scheduled are one whose file
    is gone, and one in whose file's place there is a folder. Check flows… says OK of the good one, nothing of the
    other two open, and of the two scheduled why each cannot be read, and what to do. Then scheduled.yaml has a mistake,
    written by hand: Check flows… still checks the open flow, and there is nothing to fix."""
    good, deleted, gone, folder = (write_blocks(tmp_path / f"{name}.yaml", {"manual": MANUAL, "work": printing("hi")},
                                                ["manual.start -> work.after"]).resolve()
                                   for name in ("good", "deleted", "gone", "folder"))
    win.open_flow(good)
    win.open_flow(deleted)
    win.new_flow()
    for flow in (gone, folder):
        win.home.set_scheduled(flow, True)
    for flow in (deleted, gone, folder):
        flow.unlink()
    folder.mkdir()
    windows = []

    def read_and_close(dialog):
        windows.append((dialog.parentWidget(), dialog.findChild(QLabel).text()))
        press(dialog, "Close")

    assert check_flows(win, read_and_close) == (
        f"{good}: OK\n"
        f"{gone}: \n    needs you: cannot be read now: there is no such file\n"
        f"{folder}: \n    needs you: cannot be read now: it is a folder, not a flow file.{RIGHT_PATH}")

    (win.home.root / "scheduled.yaml").write_text(yaml.safe_dump({"flows": str(gone)}), encoding="utf-8")
    assert check_flows(win, read_and_close) == f"{good}: OK"
    assert windows == [
        (win, "Nothing it can fix by itself: the lines marked 'needs you' are for you to change."),
        (win, "Nothing to fix.")]
    clean(win)


@pytest.mark.invariant("FX-3")
def test_check_flows_says_what_it_waits_for_and_which_drive_never_answers(win, qtbot, tmp_path, far):
    """Two scheduled flows are each on a drive that does not answer as you choose Check flows…. The first drive answers
    about a second after it is asked, the second never does. The status bar says that it waits for a drive, and says so
    before the first one answers. The window that opens says that the first flow is OK, and of the second that its drive
    does not answer. What the status bar said goes by itself."""
    (nightly,) = on_the_drive(win, far, "nightly")
    bar, told = win.statusBar(), []
    with Drive(tmp_path / "old drive", WINDOW_WAITS).connected() as old:
        (weekly,) = on_the_drive(win, old, "weekly")
        old.stop_answering()
        try:
            with answering_by_itself(far) as answered:
                bar.messageChanged.connect(lambda text: told.append((text, answered.is_set())))
                said = check_flows(win, lambda dialog: press(dialog, "Close"))
        finally:
            old.answer()
    assert told[:1] == [(WAITING, False)], "(what the status bar said first, whether the first drive had answered)"
    assert said == (f"{nightly.resolve()}: OK\n"
                    f"{weekly.resolve()}: \n    needs you: cannot be read now: its drive does not answer")
    assert eventually(qtbot, lambda: not bar.currentMessage(), SOON), bar.currentMessage()


@pytest.mark.invariant("FX-3")
def test_check_flows_waits_3_seconds_for_a_drive_that_does_not_answer(win, far, monkeypatch):
    """A scheduled flow is on a drive that does not answer. You choose Check flows…: its window opens 3 seconds later,
    and says so of that flow. (The seconds are those of a clock that goes on a quarter of a second each time the editor
    looks at it, so a machine that pauses changes nothing.)"""
    (nightly,) = on_the_drive(win, far, "nightly")
    looks, clock = [], itertools.count(0, 0.25)
    monkeypatch.setattr(window, "time", types.SimpleNamespace(
        **{**vars(time), "monotonic": lambda: looks.append(next(clock)) or looks[-1]}))
    far.stop_answering()
    said = check_flows(win, lambda dialog: press(dialog, "Close"))
    far.answer()
    assert said == f"{nightly.resolve()}: \n    needs you: cannot be read now: its drive does not answer"
    assert looks[-1] - looks[0] == 3


@pytest.mark.invariant("FX-3")
def test_check_flows_fixes_the_others_when_a_drive_stops_answering_while_you_read(win, tmp_path, far):
    """Check flows… can fix three scheduled flows, two of them on a drive that stops answering while you read its
    window. You press Back up and fix: the third is fixed, and the message says so, with its backup, and names the two
    that are not fixed, and why. Those are as they were."""
    here, *there = flows = [fixable(tmp_path / "here.yaml"), fixable(far.folder / "a.yaml"),
                            fixable(far.folder / "b.yaml")]
    original = here.read_bytes()
    for flow in flows:
        win.home.set_scheduled(flow.resolve(), True)

    said = check_flows(win, lambda dialog: (far.stop_answering(), press(dialog, "Back up and fix")))
    far.answer()
    assert said.count("can fix: ") == 3, said
    assert win.message_boxes == [("information", ("Check flows", (
        f"Fixed:\nhere.yaml (backup: {backup_of(win, here, original)}){SILENT}a.yaml, b.yaml")))]
    assert saved(here)["edges"] == LEFTOVER_EDGES[:1] and [flow.read_bytes() for flow in there] == [original] * 2
    win.message_boxes.clear()


@pytest.mark.invariant("FX-3")
def test_check_flows_leaves_the_flows_with_unsaved_changes_and_names_them(win, tmp_path, monkeypatch):
    """Four open flows can be fixed, the first and the third with changes you have not saved. Back up and fix fixes the
    other two; the message, over the editor's window, names each with its backup on a line of its own, then the two it
    left, and why. Checked again, only those two are left to fix: it says that nothing was fixed, and why."""
    boxes = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *said: boxes.append(said)))
    flows = [fixable(tmp_path / f"{name}.yaml") for name in ("draft", "a", "sketch", "b")]
    original = flows[0].read_bytes()
    for flow in flows:
        tab = win.open_flow(flow)
        if flow.stem in ("draft", "sketch"):
            win.add_text(tab)  # (Add text here, in the canvas' menu)

    for _ in range(2):
        check_flows(win, lambda dialog: press(dialog, "Back up and fix"))
    draft, a, sketch, b = flows
    assert boxes == [
        (win, "Check flows", f"Fixed:\na.yaml (backup: {backup_of(win, a, original)})\n"
                             f"b.yaml (backup: {backup_of(win, b, original)}){UNSAVED}draft.yaml, sketch.yaml"),
        (win, "Check flows", f"Nothing was fixed.{UNSAVED}draft.yaml, sketch.yaml")]
    assert [flow.read_bytes() for flow in (draft, sketch)] == [original] * 2
    clean(win)


# --- a flow's tab -----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-7")
def test_a_flows_tab_says_word_for_word_how_its_runs_go_and_ended(win, qtbot, tmp_path):
    """You point at the tabs. A new flow: not saved yet. One with no start block: not run yet; another such, which ran
    in a terminal: ok, and when, with the icon of success. One with a Manual Start and a Schedule: neither has run yet.
    You press Run now: running, while its program loads. You stop it: the Manual Start was cancelled, and when, the
    Schedule has not run yet, and the icon is that of a stopped run."""
    def tab_of(name, blocks, edges=()):
        return write_blocks(tmp_path / f"{name}.yaml", blocks, list(edges)).resolve()

    def ended(run_id) -> str:
        return recorded(win, "finished", run_id)[:19].replace("T", " ")

    fresh, ran = tab_of("fresh", {"work": printing("hi")}), tab_of("ran", {"work": printing("hi")})
    run_id = run_elsewhere(win, ran)
    win.new_flow()
    assert tooltip_lines(win, win.current) == ["not saved yet", "unsaved"]
    assert tooltip_lines(win, win.open_flow(fresh)) == [str(fresh), "not run yet"]
    tab = win.open_flow(ran)
    assert tooltip_lines(win, tab) == [str(ran), f"ok {ended(run_id)}"] and tab_icon_is(win, tab, "success")

    flow = tab_of("both", {"manual": MANUAL, "nightly": YEARLY, "work": gated("never.txt")},
                  ["manual.start -> work.after", "nightly.start -> work.after"])
    tab = win.open_flow(flow)
    assert tooltip_lines(win, tab) == [str(flow), "manual: not run yet", "nightly: not run yet"]
    win.run_action.trigger()
    assert tooltip_lines(win, tab) == [str(flow), "running"]
    qtbot.waitUntil(lambda: tab.scene.nodes["work"].status == "running", timeout=60_000)
    win.stop_action.trigger()
    run_id = wait_runs(qtbot, tab, 1)
    stopped = [str(flow), f"manual: cancelled {ended(run_id)}", "nightly: not run yet"]
    assert eventually(qtbot, lambda: tooltip_lines(win, tab) == stopped, SOON), tooltip_lines(win, tab)
    assert tab_icon_is(win, tab, "cancelled")
