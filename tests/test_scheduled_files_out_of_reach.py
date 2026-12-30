"""Scheduled flows whose file Taskloom cannot get at (docs/promises/everyday-fixes.yaml): on a drive that does not
answer for a while, the editor goes on (FX-3); at a path no system can hold, the flow is listed as cannot be read, and
the other scheduled flows run (FX-4).

The editor is the real window (offscreen), used by clicks and its menus, or the real program (`taskloom editor`); the
scheduler service is the real one. The drive is a folder that every touch of waits for (tests/hung_drive.py): of the
window's own thread 4 seconds in all, so an editor that waits for the drive is measured as held up, and the test ends.
Whether the editor answers is measured by a clock in the window's event loop: a click or a key you press waits as long
as that loop does not turn."""

import contextlib
import datetime as dt
import html
import itertools
import math
import os
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QGroupBox, QMessageBox, QPlainTextEdit,  # noqa: E402
                               QRadioButton)

from taskloom import __version__  # noqa: E402
from taskloom.config import Home  # noqa: E402
from taskloom.scheduler import paused  # noqa: E402
from tests.flow_list import listed, the_row  # noqa: E402
from tests.hung_drive import Drive  # noqa: E402
from tests.packaged_windows import HELLO, PACKAGED, Packaged, unpacked, windows_folders  # noqa: E402
from tests.test_dialog_speed import run_to_files  # noqa: E402
from tests.test_editor import REAL_START_SCHEDULER  # noqa: E402
from tests.test_paths_editor_editing import menu, press, when_dialog_shows  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, YEARLY, eventually, gated, open_the_editor,  # noqa: E402
                                             running_run, start_elsewhere, stop_elsewhere, write_blocks)
from tests.test_running_flows_bar import (SOON, STARTED, let_go, next_yearly, recorded, says, scheduled,  # noqa: E402
                                          service_on)
from tests.test_running_flows_mutants_button import AT_NIGHT, messages  # noqa: E402
from tests.test_scheduler_at_its_time import began_within_5_seconds, clock  # noqa: E402
from tests.test_scheduler_mistakes_and_counts import headless, printed, told  # noqa: E402
from tests.test_scheduler_mutants_state import fake_runs  # noqa: E402
from tests.test_scheduler_new_promises import (HOURLY, begins, clock_shows, end_runs, ended,  # noqa: E402
                                               flow_yaml, history, hold_until, schedule, statuses, utc,
                                               wait_until, write)
from tests.test_scheduler_start_at import stop_service  # noqa: E402

assert fake_runs  # (a fixture a test here uses)

ANSWERS = 0.5 + 0.9  # s: the promise's half second, and what a busy Windows runner pauses
WINDOW_WAITS = 4  # s: how long the window's thread waits for the drive in all; well over ANSWERS
LOOKS = 5_000  # ms: the editor looks at the runs and the scheduled flows every 2 s, so at least two of its looks
CANNOT = "cannot be read now"
FAR = ("nightly", "weekly", "monthly", "closing")  # the scheduled flows on the drive. Several: the editor that waits
# half a second for each, one after another, keeps you waiting longer than the promise's half second


# --- the drive, and the clock ----------------------------------------------------------------------------------------

@pytest.fixture
def drive(tmp_path):
    """A drive that this test can have stop answering; it answers again when the test ends."""
    far = Drive(tmp_path / "far drive", WINDOW_WAITS)
    with far.connected():
        try:
            yield far
        finally:
            far.answer()


@contextlib.contextmanager
def every(milliseconds: int, do):
    """Meanwhile do() is called every so often, while the window's event loop turns, also in a dialog's."""
    timer = QTimer(interval=milliseconds)
    timer.timeout.connect(do)
    timer.start()
    try:
        yield
    finally:
        timer.stop()


@contextlib.contextmanager
def clocked():
    """Measures the time the window's event loop does not turn: the list given holds the longest, in s, at the end."""
    turns, longest = [time.monotonic()], []
    with every(20, lambda: turns.append(time.monotonic())):
        yield longest
    turns.append(time.monotonic())
    longest.append(max(after - before for before, after in itertools.pairwise(turns)))


@contextlib.contextmanager
def the_window_answers(doing: str, takes: float = 0):
    """Meanwhile a click or a key never waits longer than the promise's half second (`takes`: the seconds that what
    you do takes by itself, with a drive that answers)."""
    with clocked() as longest:
        yield
    assert longest[0] <= takes + ANSWERS, f"{doing}: the window did not answer for {longest[0]:.1f} s"


def on_the_drive(win, drive, *names) -> list[Path]:
    """Flows scheduled on this computer, each on the 1st of January, their files on the drive."""
    return [scheduled(win, drive.folder / f"{name}.yaml") for name in names]


def rows_say(win, qtbot, names, text: str, timeout: int) -> bool:
    """The row of each of these flows says `text` before long."""
    return eventually(qtbot, lambda: all(text in the_row(listed(win, qtbot), name).says for name in names), timeout)


def what_rows_say(win, qtbot) -> dict[str, str]:
    return {row.name: row.says for row in listed(win, qtbot)}


# --- a drive that does not answer for a while (FX-3) ------------------------------------------------------------------

@pytest.mark.invariant("FX-3")
def test_a_drive_that_stops_answering_for_30_seconds_with_two_scheduled_flows_on_it(win, qtbot, tmp_path, drive):
    """The editor is open, with three flows scheduled and the time of the next run of each in the list. The drive that
    two of them are on stops answering for 30 seconds, while you work on: the window answers all along, also when you
    open the list; the two rows say that the flow cannot be read now, with no next run, and the third says its time as
    before. The drive answers: the two say their next run again."""
    here, two = scheduled(win, tmp_path / "here.yaml"), ("nightly", "weekly")
    on_the_drive(win, drive, *two)
    with service_on(win):
        assert rows_say(win, qtbot, (here.stem, *two), f"next run {next_yearly()}", STARTED), what_rows_say(win, qtbot)

        drive.stop_answering()
        stopped = time.monotonic()
        with the_window_answers("the editor open, a drive not answering"):
            cannot = rows_say(win, qtbot, two, CANNOT, 10_000)
            meanwhile = what_rows_say(win, qtbot)
            while time.monotonic() - stopped < 30:
                qtbot.wait(1_000)
            at_the_end = what_rows_say(win, qtbot)
        assert drive.asked_by(os.getpid())
        assert cannot and meanwhile == at_the_end, (meanwhile, at_the_end)
        assert not any("next run" in at_the_end[name] for name in two), at_the_end
        assert at_the_end["here"] == f"next run {next_yearly()}"

        drive.answer()
        assert rows_say(win, qtbot, two, f"next run {next_yearly()}", SOON), what_rows_say(win, qtbot)


@pytest.mark.invariant("FX-3")
@pytest.mark.parametrize("start", ["as every day", "first after an update"])
def test_you_open_the_editor_while_a_drive_with_scheduled_flows_does_not_answer(win, qtbot, tmp_path, drive, start):
    """Four of your five scheduled flows are on a drive that does not answer as you open the editor (as every day, and
    the first time after an update of Taskloom, when it checks your flows by itself): the window opens as fast as with
    a drive that answers, and answers from then on. The four rows say that the flow cannot be read now, the fifth its
    next run; once the drive answers, all say their next run."""
    scheduled(win, tmp_path / "here.yaml")
    on_the_drive(win, drive, *FAR)
    win.close()
    before = "0.1" if start == "first after an update" else __version__  # the version that last checked your flows
    settings = QSettings(str(win.home.root / "editor.ini"), QSettings.IniFormat)

    def opened():
        settings.setValue("checked_version", before)
        settings.sync()
        return open_the_editor(qtbot, win.home)

    def close_what_an_update_tells():
        if (dialog := QApplication.activeModalWidget()) is not None:
            dialog.close()

    with service_on(win), every(50, close_what_an_update_tells):
        with clocked() as usual:
            opened().close()
        drive.stop_answering()
        with the_window_answers("opening the editor", takes=usual[0]):
            window = opened()
        with the_window_answers("the editor just opened"):
            qtbot.wait(LOOKS)
        assert drive.asked_by(os.getpid())
        assert rows_say(window, qtbot, FAR, CANNOT, SOON), what_rows_say(window, qtbot)
        assert what_rows_say(window, qtbot)["here"] == f"next run {next_yearly()}"

        drive.answer()
        assert rows_say(window, qtbot, FAR, f"next run {next_yearly()}", SOON), what_rows_say(window, qtbot)
        window.close()


def check_flows(win, qtbot, paths: list[Path]) -> dict[str, str]:
    """Tools > Check flows…: what its window says about each flow file (by the file's name), once it says something of
    all of them and that stays as it is for a second; then you close it."""
    told_last, since, seen = "", time.monotonic(), []

    def look():
        nonlocal told_last, since
        dialog = next((d for d in QApplication.topLevelWidgets()
                       if isinstance(d, QDialog) and d.isVisible() and d.windowTitle() == "Check flows"), None)
        details = dialog and dialog.findChild(QPlainTextEdit)
        text = details.toPlainText() if details else ""
        if text != told_last:
            told_last, since = text, time.monotonic()
        if dialog and not seen and time.monotonic() - since > (1 if all(p.name in text for p in paths) else 10):
            seen.append(text)
            press(dialog, "Close")

    with every(50, look):
        menu(win, "Check flows…").trigger()
        assert eventually(qtbot, lambda: bool(seen), 15_000), "Check flows… opened no window"
    about = re.split(r"\n(?=\S)", seen[0])  # (a flow's line, and the indented ones under it)
    return {path.name: "\n".join(part for part in about if path.name in part.partition("\n")[0]) for path in paths}


@pytest.mark.invariant("FX-3")
def test_you_check_your_flows_while_a_drive_with_scheduled_flows_does_not_answer(win, qtbot, tmp_path, drive):
    """You choose Tools > Check flows… while the drive of four of your five scheduled flows does not answer: the window
    answers, and the Check flows window opens; it says of the four that they cannot be read now, and that the fifth is
    OK. Checked again once the drive answers, all are OK."""
    here = scheduled(win, tmp_path / "here.yaml")
    flows = [here, *on_the_drive(win, drive, *FAR)]
    drive.stop_answering()
    with the_window_answers("Check flows…"):
        found = check_flows(win, qtbot, flows)
    assert drive.asked_by(os.getpid())
    assert found["here.yaml"].endswith(": OK"), found
    assert all(CANNOT in found[f"{name}.yaml"] for name in FAR), found

    drive.answer()
    found = check_flows(win, qtbot, flows)
    assert all(text.endswith(": OK") for text in found.values()), found


@pytest.mark.invariant("FX-3")
def test_you_turn_the_scheduler_service_off_and_on_while_a_drive_does_not_answer(win, qtbot, drive, monkeypatch):
    """Four scheduled flows are on a drive that does not answer. You click Scheduler service on and answer Yes, turn it
    off: the window answers, and the service is off; you click it again: the window answers, and it is on."""
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(win, "start_scheduler", types.MethodType(REAL_START_SCHEDULER, win))  # (it finds the one on)
    on_the_drive(win, drive, *FAR)
    with service_on(win):
        qtbot.waitUntil(lambda: win.scheduler_action.text() == "Scheduler service on", timeout=STARTED)
        drive.stop_answering()
        with the_window_answers("turning the scheduler service off"):
            win.scheduler_action.trigger()
            assert paused(win.home) and win.scheduler_action.text() == "Scheduler service off"
            qtbot.wait(LOOKS)
        with the_window_answers("turning the scheduler service on"):
            win.scheduler_action.trigger()
            assert not paused(win.home) and win.scheduler_action.text() == "Scheduler service on"
            qtbot.wait(LOOKS)
        assert drive.asked_by(os.getpid())


@pytest.mark.invariant("FX-3")
def test_turning_the_service_off_asks_about_a_run_of_a_flow_whose_drive_does_not_answer(win, qtbot, drive):
    """A scheduled run of nightly is going; then the drive of its flow file, and of three other scheduled flows, stops
    answering. You turn the scheduler service off: it asks what happens to nightly's run. You choose Stop now, and
    Proceed: the run stops, recorded as cancelled, and the window answers all along."""
    flow = scheduled(win, drive.folder / "nightly.yaml", work=gated("nightly.go"))
    on_the_drive(win, drive, *FAR[1:])
    process, asked = start_elsewhere(win, flow, "--scheduled", AT_NIGHT), []

    def stop_now(dialog):
        qtbot.wait(1_000)  # (you read it)
        for row in dialog.findChildren(QGroupBox):
            asked.append(row.title())
            next(b for b in row.findChildren(QRadioButton) if b.text() == "Stop now").click()
        press(dialog, "Proceed")

    try:
        says(win, qtbot, "1 running · 3 scheduled")
        run_id = running_run(win, flow)
        with service_on(win):
            qtbot.waitUntil(lambda: win.scheduler_action.text() == "Scheduler service on", timeout=STARTED)
            drive.stop_answering()
            with the_window_answers("turning the scheduler service off with a run going"):
                # (the window looks at the flows' files every 2 s; on Windows the run may have ended before that)
                assert eventually(qtbot, lambda: drive.asked_by(os.getpid()), LOOKS), "the window never asked the drive"
                when_dialog_shows(win, stop_now)
                win.scheduler_action.trigger()
                assert eventually(qtbot, lambda: process.poll() is not None, 30_000), f"nightly goes on; asked: {asked}"
        assert asked == ["nightly"] and recorded(win, "status", run_id) == "cancelled"
        assert paused(win.home) and win.scheduler_action.text() == "Scheduler service off"
    finally:
        drive.answer()
        let_go(flow)
        stop_elsewhere(process)


@pytest.mark.invariant("FX-3")
def test_a_scheduled_run_crashes_while_the_drive_of_its_flow_does_not_answer(win, qtbot, drive):
    """A scheduled run of nightly is going, and the drive of its flow file stops answering; then the run's process is
    killed. The window answers, and you are told once that nightly crashed, at the latest once the drive answers."""
    flow = scheduled(win, drive.folder / "nightly.yaml", work=gated("nightly.go"))
    process = start_elsewhere(win, flow, "--scheduled", AT_NIGHT)
    try:
        says(win, qtbot, "1 running")
        run_id = running_run(win, flow)
        drive.stop_answering()
        with the_window_answers("a run of a flow on the drive crashed"):
            process.kill()
            process.wait(30)
            assert eventually(qtbot, lambda: recorded(win, "status", run_id) == "failed", 10_000)
            qtbot.wait(LOOKS)
        drive.answer()
        eventually(qtbot, lambda: bool(messages()), 10_000)
        qtbot.wait(2_500)  # (the editor's next look at the runs: it is not told again)
        assert messages() == [("nightly crashed", "the run process stopped unexpectedly")]
    finally:
        drive.answer()
        let_go(flow)
        stop_elsewhere(process)
        for box in QApplication.topLevelWidgets():
            if isinstance(box, QMessageBox):
                box.close()


WITH_THE_DRIVE = """
import sys
from pathlib import Path
sys.path.append({root!r})
from taskloom.cli import main
from tests.hung_drive import Drive
with Drive(Path({folder!r})).connected():
    sys.exit(main([*sys.argv[1:], "--headless"]))
"""  # `taskloom ...` as a program that sees the drive, all of it waiting for as long as the drive hangs


def counts_in_64ths():
    """The time.monotonic() of a clock that counts in 1/64 s, as Windows' does. It never counts on between two looks
    less than a count apart, so a wait of so many counts is that many to the very count, also if it ends a little
    late."""
    looked, shows = time.monotonic(), 0.0

    def monotonic() -> float:
        nonlocal looked, shows
        now = time.monotonic()
        looked, shows = now, shows + math.floor((now - looked) * 64) / 64
        return shows
    return monotonic


@pytest.mark.invariant("FX-3")
def test_a_check_that_has_just_waited_for_a_drive_starts_no_run_also_by_a_clock_that_counts_in_64ths_of_a_second(
        env, request, monkeypatch, drive):
    """nightly runs every 60 minutes, and this PC's clock counts in 1/64 s, as Windows' does. Each hour from 11:00 to
    15:00 the drive has just stopped answering: the check waits for it as long as it may, to the very count, and no run
    starts. The drive answers again: the run for that hour starts, once. (Stand-ins for the runs' processes. The service
    gives a drive 5 seconds in a check; here 8/64 of one. Five hours: a busy PC may end a wait a whole count late.)"""
    monkeypatch.setattr("taskloom.scheduler.READ_SECONDS", 8 / 64)
    monkeypatch.setattr("taskloom.scheduler.time",
                        types.SimpleNamespace(**{**vars(time), "monotonic": counts_in_64ths()}))
    schedule(env.home, drive.folder, {"nightly": flow_yaml(HOURLY)})
    runs = request.getfixturevalue(fake_runs.__name__)
    service, hours = runs.service(env.home), [clock(f"{hour}:00:00") for hour in range(10, 16)]

    def check(hour) -> list[str]:
        with clock_shows(hour):
            service.tick(hour)
        return begins(runs.started)

    for n, hour in enumerate(hours):
        if n:
            drive.stop_answering()
            assert check(hour) == utc(hours[:n]), f"{hour:%H:%M}: a run started of a flow whose drive does not answer"
            drive.answer()
        assert wait_until(lambda: check(hour) == utc(hours[:n + 1]) and runs.started[-1].returncode == 0, 20)


@pytest.mark.invariant("FX-3")
def test_the_real_scheduler_service_turns_off_while_a_scheduled_file_hangs(win, qtbot, tmp_path, drive, monkeypatch):
    """A scheduled flow's drive does not answer. You turn the scheduler service on in the editor: its program starts,
    and looks at the flow's file. You turn it off, answering Yes: the window answers, and within 15 seconds the
    service's program has ended, though the drive still does not answer."""
    started = []

    class Recorded(subprocess.Popen):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            started.append(self)

    scheduled(win, tmp_path / "here.yaml")
    on_the_drive(win, drive, "nightly")
    program = WITH_THE_DRIVE.format(root=str(Path(__file__).parents[1]), folder=str(drive.folder))
    monkeypatch.setattr(subprocess, "Popen", Recorded)
    monkeypatch.setattr("taskloom.editor.window.runner_command", lambda: [sys.executable, "-c", program])
    monkeypatch.setattr(win, "start_scheduler", types.MethodType(REAL_START_SCHEDULER, win))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    drive.stop_answering()

    def looks_at_the_drive() -> bool:
        with contextlib.suppress(OSError, ValueError):
            return drive.asked_by(int((win.home.root / "scheduler.pid").read_text(encoding="utf-8")))
        return False

    try:
        with the_window_answers("turning the real scheduler service on"):
            win.scheduler_action.trigger()
            assert eventually(qtbot, looks_at_the_drive, STARTED), "the service did not look at the flow on the drive"
            qtbot.wait(1_000)
        assert len(started) == 1 and started[0].poll() is None
        with the_window_answers("turning the real scheduler service off"):
            win.scheduler_action.trigger()
            assert eventually(qtbot, lambda: started[0].poll() is not None, 15_000), "the service has not ended"
        assert paused(win.home) and win.scheduler_action.text() == "Scheduler service off"
    finally:
        drive.answer()
        for process in started:
            process.kill()
            process.wait()


CHECKS_AND_CLOSES = """
import itertools, sys, time
from pathlib import Path
sys.path.append({root!r})
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from taskloom import cli
from taskloom.editor.window import MainWindow
from tests.hung_drive import Drive

app = QApplication(sys.argv[:1])  # (the editor reuses it)
turns, until = [], [time.monotonic() + 60]
clock, looking = QTimer(interval=20), QTimer(interval=50)
clock.timeout.connect(lambda: turns.append(time.monotonic()))


def look():  # once the list shows both flows you check them, close the window that shows, and then the editor
    dialog, now = QApplication.activeModalWidget(), time.monotonic()
    window = next((w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)), None)
    if dialog is not None:
        dialog.close()
    elif window and not clock.isActive() and (window.running_flows.text() == "2 scheduled" or now > until[0]):
        print("listed" if now < until[0] else "not listed", flush=True)
        clock.start()
        turns.append(now)
        until[0] = now + 3
        check = next(a for a in window.findChildren(type(window.run_action)) if a.text() == "Check flows…")
        QTimer.singleShot(0, check.trigger)  # (its window waits for you: this one goes on looking)
    elif clock.isActive() and now > until[0]:
        looking.stop()
        window.close()
        turns.append(time.monotonic())


looking.timeout.connect(look)
looking.start()
with Drive(Path({folder!r}), {waits}).connected():
    code = cli.main(["editor"])
    print(max(b - a for a, b in itertools.pairwise(turns)), flush=True)
    sys.exit(code)  # as taskloom's own entry point ends
"""


@pytest.mark.invariant("FX-3")
def test_you_close_the_editor_after_checking_your_flows_while_a_drive_does_not_answer(tmp_path, drive):
    """`taskloom editor` is open while a scheduled flow's drive does not answer. You check your flows, close what that
    shows, and close the editor: the window answers until it is closed, and the program ends, though what it asked of
    the drive has not been answered."""
    home = Home(tmp_path / "home")
    for flow in (tmp_path / "here.yaml", drive.folder / "nightly.yaml"):
        write_blocks(flow, {"manual": MANUAL, "timer": YEARLY, "work": gated("work.go")},
                     ["manual.start -> work.after", "timer.start -> work.after"])
        home.set_scheduled(flow.resolve(), True)
    (home.root / "scheduler.paused").write_text("{}")  # (the scheduler service is off: the editor starts none)
    settings = QSettings(str(home.root / "editor.ini"), QSettings.IniFormat)
    settings.setValue("checked_version", __version__)  # (not this version's first start, which checks your flows)
    settings.sync()
    script = tmp_path / "checks_and_closes.py"
    script.write_text(CHECKS_AND_CLOSES.format(root=str(Path(__file__).parents[1]), folder=str(drive.folder),
                                               waits=WINDOW_WAITS), encoding="utf-8")
    drive.stop_answering()

    done = run_to_files([sys.executable, str(script)], tmp_path,
                        {**os.environ, "TASKLOOM_HOME": str(home.root), "QT_QPA_PLATFORM": "offscreen"},
                        STARTED / 1000)

    assert done.returncode == 0 and done.stdout.startswith("listed\n"), (done.stdout, done.stderr[-3000:])
    longest = float(done.stdout.split()[1])
    assert longest <= ANSWERS, f"checking the flows, then closing the editor: no answer for {longest:.1f} s"


# --- a path no system can hold (FX-4) ---------------------------------------------------------------------------------

WHY = {  # what is wrong with the path of the scheduled flow "bad": what Taskloom says of it
    "a NUL character": r"(?i)nul",
    "too long": (r"(?i)too long" if sys.platform != "win32"  # (Windows itself may say only that it finds none)
                 else r"(?i)too long|no folder|no such|not find|syntax|invalid argument"),
    "a folder": r"(?i)folder|directory",
}


def bad_path(top: Path, wrong: str) -> Path:
    """The path of a flow file bad.yaml that no file can have (or that is a folder's)."""
    if wrong == "a folder":
        (top / "bad.yaml").mkdir()
        return top / "bad.yaml"
    return top / {"a NUL character": "dri\0ve", "too long": "x" * 300}[wrong] / "bad.yaml"


def shown_text(tips: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", tips))


@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("wrong", WHY)
def test_the_list_says_that_a_flow_at_an_impossible_path_cannot_be_read_and_why(win, qtbot, tmp_path, wrong):
    """Between two good flows, scheduled.yaml lists one with a NUL character in its path, with a path too long, or that
    is a folder: its row says that it cannot be read, and pointing at it says why; the two others say their next run,
    and the button counts all three."""
    scheduled(win, tmp_path / "before.yaml")
    bad = bad_path(tmp_path, wrong)
    win.home.set_scheduled(bad, True)
    scheduled(win, tmp_path / "later.yaml")
    with service_on(win):
        says(win, qtbot, "3 scheduled")
        assert rows_say(win, qtbot, ("before", "later"), f"next run {next_yearly()}", SOON), what_rows_say(win, qtbot)
        row = the_row(listed(win, qtbot), "bad")
    assert "cannot be read" in row.says and "next run" not in row.says, row.says
    why = shown_text(row.tips).replace(str(bad), "").replace(str(tmp_path), "")
    assert re.search(WHY[wrong], why), row.tips


@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("wrong", WHY)
def test_check_flows_says_that_a_flow_at_an_impossible_path_cannot_be_read_and_why(win, qtbot, tmp_path, wrong):
    """Tools > Check flows… with such a flow scheduled between two good ones: its window says that it cannot be read
    and why, and that the two others are OK."""
    before, bad = scheduled(win, tmp_path / "before.yaml"), bad_path(tmp_path, wrong)
    win.home.set_scheduled(bad, True)
    later = scheduled(win, tmp_path / "later.yaml")

    found = check_flows(win, qtbot, [before, bad, later])

    assert found["before.yaml"].endswith(": OK") and found["later.yaml"].endswith(": OK"), found
    why = found["bad.yaml"].replace(str(bad), "").replace(str(tmp_path), "")
    assert re.search(r"cannot (be )?read", why) and re.search(WHY[wrong], why), found


@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("wrong", WHY)
def test_the_scheduler_service_starts_every_other_flow_with_an_impossible_path_in_its_list(env, wrong):
    """The real scheduler service (`taskloom scheduler --headless`) with such a flow in scheduled.yaml: the flow listed
    before it runs as the service first sees it, and one listed after it, scheduled for a moment to come, at that
    moment. The service tells you once that bad.yaml cannot be read, and why."""
    schedule(env.home, env.root, {"before": flow_yaml(HOURLY)})
    bad = bad_path(env.root, wrong)
    Home(env.home).set_scheduled(bad, True)
    log = env.root / "service.log"
    service = headless(env, log)
    try:
        beat = wait_until(lambda: (env.home / "scheduler.heartbeat").exists() or service.poll() is not None, 30)
        moment = dt.datetime.now().replace(microsecond=0) + dt.timedelta(seconds=6)
        later = write(env.root / "later.yaml", flow_yaml({"at": f"{moment:%Y-%m-%d %H:%M:%S}"})).resolve()
        Home(env.home).set_scheduled(later, True)
        wait_until(lambda: statuses(env.home, "before") == statuses(env.home, "later") == ["success"], 40)
        ran, runs = {name: statuses(env.home, name) for name in ("before", "later")}, history(env.home)
        going = service.poll() is None
    finally:
        stop_service(env, service)
        end_runs(env.home)
    assert beat and going, printed(log)
    assert ran == {"before": ["success"], "later": ["success"]}, f"{ran}:\n{printed(log)}"
    assert began_within_5_seconds(next(run for run in runs if run["flow"] == "later"), moment), runs
    of_bad = [message for message in told(log) if "bad.yaml" in message]
    assert len(of_bad) == 1 and re.search(r"cannot (be )?read", of_bad[0]), printed(log)
    assert re.search(WHY[wrong], of_bad[0].replace(str(bad), "").replace(str(env.root), "")), of_bad[0]


SLOW_TO_LOAD = """import os, sys, time
from pathlib import Path

here = Path({folder!r})
if "run" in sys.argv:
    (here / f"{{os.getpid()}}.loading").touch()
    while not (here / "loaded").exists():
        time.sleep(0.05)
"""


@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("comes", ["while_it_waits", "while_its_program_loads"])
def test_a_waiting_run_keeps_its_place_while_its_flows_file_cannot_be_read_and_runs_once_it_can(env, comes):
    """The real scheduler service runs nightly (Overlap: queue) for its first Schedule; the run for its second waits for
    that one to end. By hand you save nightly.yaml with a mistake: before the first run has ended, or just after, while
    the waiting run's program still loads (a file in your blocks folder takes long). The waiting run does not run now,
    and is not lost: once you have put the file right, it runs. You are told only that the file cannot be read."""
    flow = flow_yaml(HOURLY, HOURLY, work=hold_until("nightly"), overlap="queue")
    nightly = schedule(env.home, env.root, {"nightly": flow})["nightly"]
    write(env.home / "blocks" / "slow.py", SLOW_TO_LOAD.format(folder=str(env.root)))
    loaded, first_may_end, log = env.root / "loaded", env.root / "nightly.go", env.root / "service.log"
    loaded.touch()
    service = headless(env, log)
    try:
        assert wait_until(lambda: statuses(env.home, "nightly") == ["running"], 40), printed(log)
        if comes == "while_it_waits":
            write(nightly, "blocks: [unclosed\n")
            assert wait_until(lambda: any("nightly" in message for message in told(log)), 20), printed(log)
            first_may_end.touch()
        else:
            (first,) = env.root.glob("*.loading")
            loaded.unlink()
            first_may_end.touch()
            assert wait_until(lambda: len(list(env.root.glob("*.loading"))) == 2, 40), printed(log)
            (waiting,) = {*env.root.glob("*.loading")} - {first}
            write(nightly, "blocks: [unclosed\n")
            loaded.touch()
            assert wait_until(lambda: ended(int(waiting.stem)), 40), printed(log)
        assert wait_until(lambda: statuses(env.home, "nightly") == ["success"], 40), printed(log)
        time.sleep(4)  # (the service checks each second)
        meanwhile = statuses(env.home, "nightly")
        write(nightly, flow)
        wait_until(lambda: statuses(env.home, "nightly") == ["success", "success"], 40)
        ran = statuses(env.home, "nightly")
    finally:
        loaded.touch()
        first_may_end.touch()
        stop_service(env, service)
        end_runs(env.home)
    assert meanwhile == ["success"], f"it ran with a file that cannot be read:\n{printed(log)}"
    assert ran == ["success", "success"], f"the waiting run was lost:\n{printed(log)}"
    about = [message for message in told(log) if "nightly" in message]
    assert about and all(re.search(r"cannot (be )?read", message) for message in about), printed(log)


# --- a start that removes the older versions of Taskloom (FX-3, FX-4) -------------------------------------------------

NOBODYS, YOURS, BY_A_LINK = "0.37.0", "0.36.0", "0.35.0"  # older versions Taskloom installed (see just_updated)
DRIVE_THERE = """
import sys
from pathlib import Path

sys.path.insert(0, {root!r})
from tests.hung_drive import Drive

there = Drive(Path({folder!r}), {waits}).connected()
there.__enter__()
"""


def just_updated(env, monkeypatch) -> Packaged:
    """The packaged Windows Taskloom, updated from 0.38.0. Older versions it installed are still there, which a start
    removes unless they hold something of yours: YOURS and BY_A_LINK each hold a flow, nightly.yaml. (NOBODYS, which
    holds none, a test adds with add_nobodys.)"""
    folders = windows_folders(env.root, monkeypatch)
    this = unpacked(folders.programs / __version__, __version__, marker_from=folders.programs / "0.38.0")
    unpacked(folders.programs / "0.38.0", "0.38.0", marker_from=folders.programs / NOBODYS)
    for version in (YOURS, BY_A_LINK):
        unpacked(folders.programs / version, version, marker_from=folders.programs / "0.34.0",
                 extra={"examples/nightly.yaml": flow_yaml(HOURLY)})
    return Packaged(env, folders, this)


def add_nobodys(taskloom: Packaged):
    unpacked(taskloom.folders.programs / NOBODYS, NOBODYS, marker_from=taskloom.folders.programs / YOURS)


def versions(taskloom: Packaged) -> list[str]:
    return sorted(path.name for path in taskloom.folders.programs.iterdir())


def a_start(taskloom: Packaged, drive: Drive) -> tuple[float, list[str]]:
    """Any command of that Taskloom from a terminal, with the drive there: the seconds it took, and what it told
    besides. It ends well."""
    script = DRIVE_THERE.format(root=str(Path(__file__).parents[1]), folder=str(drive.folder), waits=WINDOW_WAITS)
    began = time.monotonic()
    command = [sys.executable, "-c", script + PACKAGED, "validate", taskloom.env.write("hello.yaml", HELLO)]
    done = subprocess.run(command, env=taskloom.environ("taskloom.exe"), cwd=taskloom.env.root, capture_output=True,
                          text=True, timeout=120)
    took, lines = time.monotonic() - began, done.stderr.splitlines()
    assert done.returncode == 0 and "OK" in done.stdout, done.stdout + done.stderr
    assert not [line for line in lines if "Could not" in line or "Traceback" in line], done.stderr
    return took, lines


@pytest.mark.invariant("FX-3")
def test_a_start_after_an_update_waits_for_no_drive_and_removes_no_version_that_may_hold_a_scheduled_flow(
        env, drive, monkeypatch):
    """Taskloom was updated, and each start removes the older versions that hold nothing of yours. You scheduled the
    flow in 0.36.0, and the one in 0.35.0 through a link on another drive; a flow at a path no file can have is listed
    too. That drive does not answer: a start takes as long as when it does, and 0.36.0 and 0.35.0 are kept; of 0.35.0
    it says which flow it may hold, that cannot be read now. The drive answers: the next start removes 0.37.0 alone."""
    taskloom = just_updated(env, monkeypatch)
    programs, link = taskloom.folders.programs, drive.folder / "flows"
    try:
        link.symlink_to(programs / BY_A_LINK / "examples", target_is_directory=True)
    except OSError as e:  # e.g. Windows without the right to create symbolic links
        pytest.skip(f"cannot create a symbolic link here: {e}")
    for flow in (link / "nightly.yaml", bad_path(env.root, "a NUL character"),
                 programs / YOURS / "examples" / "nightly.yaml"):
        Home(env.home).set_scheduled(flow, True)
    usual, _ = a_start(taskloom, drive)
    add_nobodys(taskloom)

    drive.stop_answering()
    took, lines = a_start(taskloom, drive)
    asked, kept = drive.asked_by(int(taskloom.pid_file.read_text(encoding="utf-8"))), versions(taskloom)
    drive.answer()
    a_start(taskloom, drive)

    assert asked and took <= usual + ANSWERS, f"it took {took:.1f} s, and {usual:.1f} s with a drive that answers"
    assert {YOURS, BY_A_LINK} <= set(kept), f"{kept}: {lines}"
    of_link = [line for line in lines if str(programs / BY_A_LINK) in line]
    assert len(of_link) == 1 and str(link / "nightly.yaml") in of_link[0] and CANNOT in of_link[0], lines
    assert versions(taskloom) == sorted(["0.38.0", YOURS, BY_A_LINK, __version__])


SLOW = 5  # times: how much slower than time itself the clock of the next test's start goes
SLOW_CLOCK = f"""
import time, types
import taskloom.scheduler

taskloom.scheduler.time = types.ModuleType("time")
vars(taskloom.scheduler.time).update(vars(time), monotonic=lambda: time.monotonic() / {SLOW})
"""


@pytest.mark.invariant("FX-3")
def test_a_start_after_an_update_waits_half_a_second_at_most_for_a_drive_that_does_not_answer(env, drive, monkeypatch):
    """Taskloom was updated, and a scheduled flow is on a drive that does not answer: a start waits for it for half a
    second at most, then goes on, and keeps the older versions. (Its clock goes five times slower than time, and so its
    half second is two and a half: a longer wait is seen on a machine that pauses for a second or two, too.)"""
    taskloom = just_updated(env, monkeypatch)
    Home(env.home).set_scheduled(drive.folder / "nightly.yaml", True)
    monkeypatch.setattr(sys.modules[__name__], "DRIVE_THERE", DRIVE_THERE + SLOW_CLOCK)
    drive.stop_answering()
    took, _ = a_start(taskloom, drive)
    asked, kept = drive.asked_by(int(taskloom.pid_file.read_text(encoding="utf-8"))), versions(taskloom)
    drive.answer()
    usual, _ = a_start(taskloom, drive)

    assert kept == sorted(["0.38.0", YOURS, BY_A_LINK, __version__])
    at_most = usual + SLOW * 0.5 + 2
    assert asked and took <= at_most, f"it took {took:.1f} s, and {usual:.1f} s with a drive that answers"


@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("wrong", ["a NUL character", "too long"])
def test_a_start_after_an_update_sees_to_the_older_versions_with_an_impossible_path_scheduled(
        env, drive, monkeypatch, wrong):
    """Taskloom was updated. The list of scheduled flows has one at a path no file can have, then the one in 0.36.0:
    a start removes 0.37.0 and 0.35.0, in which no flow is scheduled, and keeps 0.36.0, saying which flow it holds."""
    taskloom = just_updated(env, monkeypatch)
    add_nobodys(taskloom)
    flow = taskloom.folders.programs / YOURS / "examples" / "nightly.yaml"
    for path in (bad_path(env.root, wrong), flow):
        Home(env.home).set_scheduled(path, True)

    _, lines = a_start(taskloom, drive)

    assert versions(taskloom) == sorted(["0.38.0", YOURS, __version__]), lines
    assert [line for line in lines if YOURS in line and f"holds a scheduled flow, {flow}" in line], lines
