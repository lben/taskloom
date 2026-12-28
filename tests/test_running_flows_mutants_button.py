"""The button of the list of flows at the bottom left of the editor, and what the editor does each time it looks at the
runs going (docs/promises/running-flows.yaml; the mutants of docs/promises/running-flows.mutants.yaml that these catch):
what the button says and shows, when its list opens and closes, a run whose process is gone, and the flows' files read
meanwhile. Each test is what you see in the real editor window (offscreen), with runs that are real processes
(`taskloom run`) on the test's own Taskloom folder."""

import contextlib
import datetime as dt
import html
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QGroupBox, QMessageBox, QPushButton  # noqa: E402

from tests.flow_list import listed, open_list, rows, the_row  # noqa: E402
from tests.test_editor import REAL_START_SCHEDULER  # noqa: E402
from tests.test_lines import shown  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, YEARLY, eventually, gated, printing, running_run,  # noqa: E402
                                             start_elsewhere, stop_elsewhere, write_blocks)
from tests.test_running_flows_bar import (HOURLY, NONE, OLD_HISTORY, SOON, STARTS_LATER, from_a_terminal,  # noqa: E402
                                          held, let_go, next_yearly, recorded, says, scheduled, service_on)
from tests.test_theme import as_found, in_place, most_common  # noqa: E402

assert as_found  # (a fixture these tests use: each leaves the look as it found it)

TOOLTIP = ("The flows that run now on this computer, however they were started (from the editor, a terminal or a "
           "schedule), and the flows scheduled on this computer. Not those scheduled on a server. Click for the list, "
           "and choose a flow in it to open it.")
AT_NIGHT = "cron 0 2 * * *"  # the schedule a scheduled run says it was started for


def the_list():
    """The list, if it is open."""
    return QApplication.activePopupWidget()


# --- what the button says and shows (RF-3) ---------------------------------------------------------------------------

@pytest.mark.invariant("RF-3")
def test_the_button_says_that_nothing_runs_from_the_moment_the_editor_opens(win):
    """You open the editor with nothing running or scheduled: the button says so at once, not blank until the editor's
    first look at the runs (2 s later)."""
    assert win.running_flows.text() == NONE


@pytest.mark.invariant("RF-3")
def test_the_tooltip_says_word_for_word_what_the_list_holds(win):
    """The button's tooltip says that the list holds the flows of this computer, running (however they were started)
    or scheduled, not those scheduled on a server, and how to open one; word for word."""
    assert win.running_flows.toolTip() == TOOLTIP


def inked(image) -> set[tuple[int, int]]:
    """The points of `image` drawn in a colour far from its background's."""
    behind = most_common(image).getRgb()[:3]
    return {(x, y) for y in range(image.height()) for x in range(image.width())
            if sum(abs(a - b) for a, b in zip(image.pixelColor(x, y).getRgb()[:3], behind)) > 120}


def runs_of_columns(columns: list[int], gap: int = 6) -> list[list[int]]:
    """The columns, in runs that blank stretches of at least `gap` columns part."""
    found: list[list[int]] = []
    for x in columns:
        if found and x - found[-1][-1] < gap:
            found[-1].append(x)
        else:
            found.append([x])
    return found


@pytest.mark.invariant("RF-3")
def test_the_button_shows_its_whole_text_then_a_small_arrow_and_no_frame(win, qtbot):
    """The button reads as the status bar's text: its whole text, nothing of it cut off, then, apart from it, a small
    arrow that says a list opens from it; and no frame around it (it is raised only under the mouse)."""
    says(win, qtbot, NONE)
    button = win.running_flows
    image = in_place(button)
    ink = inked(image)
    edges = [(x, y) for x, y in ink if x in (0, image.width() - 1) or y in (0, image.height() - 1)]
    assert not edges, f"a frame is drawn around the button: {edges[:5]}"
    *text, arrow = runs_of_columns(sorted({x for x, _ in ink})) or [[]]
    metrics = button.fontMetrics()
    assert text and 0 < len(arrow) <= metrics.height(), f"no arrow apart after the text: {text}, {arrow}"
    assert text[-1][-1] - text[0][0] + 1 >= metrics.horizontalAdvance(NONE) - 6, \
        f"the text is cut: drawn on {text[-1][-1] - text[0][0] + 1} px of its {metrics.horizontalAdvance(NONE)}"


# --- when the list opens and closes (RF-1, RF-4) ---------------------------------------------------------------------

@pytest.mark.invariant("RF-1")
def test_resting_the_mouse_on_the_button_opens_the_list_after_a_moment(win, qtbot, tmp_path):
    """A flow is scheduled; you rest the mouse on the button without clicking: the list opens after a moment, not as
    the pointer passes over the button, and lists the flow."""
    scheduled(win, tmp_path / "quiet.yaml")
    says(win, qtbot, "1 scheduled")
    QTest.mouseMove(win, win.rect().center())  # (the pointer comes from the window's middle)
    qtbot.wait(100)
    rested = time.monotonic()
    QTest.mouseMove(win.running_flows, win.running_flows.rect().center())
    try:
        assert eventually(qtbot, lambda: the_list() is not None, 5_000), "the list never opened"
        took = time.monotonic() - rested
        assert took >= 0.2, f"the list opened {took:.2f} s after the pointer came onto the button: at once"
        assert [row.name for row in rows(the_list())] == ["quiet"]
    finally:
        if the_list() is not None:
            the_list().close()
        QTest.mouseMove(win, QPoint(win.width() // 2, win.height() // 2))  # (and away again)


@pytest.mark.invariant("RF-1")
def test_a_click_with_nothing_running_or_scheduled_opens_no_empty_list(win, qtbot):
    """Nothing runs and nothing is scheduled, as the button says: a click on it opens no list with nothing in it."""
    says(win, qtbot, NONE)
    QTest.mouseClick(win.running_flows, Qt.LeftButton)
    qtbot.wait(300)
    opened = the_list()
    if opened is not None:
        opened.close()
    assert opened is None, "an empty list opened"


@pytest.mark.invariant("RF-4")
def test_the_open_list_closes_when_its_last_flow_is_taken_off_the_schedule(win, qtbot, tmp_path):
    """The list is open on the one scheduled flow; it is taken off the schedule: within 3 s, without a click, the list
    closes rather than staying open with nothing in it, and the button says nothing runs or is scheduled."""
    flow = scheduled(win, tmp_path / "quiet.yaml")
    says(win, qtbot, "1 scheduled")
    opened = open_list(win, qtbot)
    try:
        win.home.set_scheduled(flow.resolve(), False)
        assert eventually(qtbot, lambda: not opened.isVisible(), SOON), "the list stays open with nothing in it"
        assert win.running_flows.text() == NONE
    finally:
        opened.close()


@contextlib.contextmanager
def on_slow_drives():
    """Make flow files as on a slow drive: each read of one gets its text a tenth of a second after it began (named
    pipes, each with a thread that answers its reads)."""
    done, answering = threading.Event(), []

    def slow(flow: Path, text: str) -> Path:
        def answer():
            while not done.is_set():
                with contextlib.suppress(OSError), open(flow, "w") as pipe:  # (waits for a read)
                    time.sleep(0.1)
                    pipe.write(text)
        os.mkfifo(flow)
        answering.append((flow, threading.Thread(target=answer, daemon=True)))
        answering[-1][1].start()
        return flow
    try:
        yield slow
    finally:
        done.set()
        for flow, thread in answering:
            with contextlib.suppress(OSError):  # (the answer waiting for a read ends)
                os.close(os.open(flow, os.O_RDONLY | os.O_NONBLOCK))
            thread.join(5)
            answer_reads(flow, 0.3)


@pytest.mark.skipif(os.name == "nt", reason="a slow drive is made of named pipes, which Windows has not")
@pytest.mark.invariant("RF-4")
def test_a_flow_on_a_slow_drive_scheduled_a_moment_ago_is_in_the_list_that_a_click_opens(win, qtbot, tmp_path):
    """A flow on a slow drive (its file takes a tenth of a second to read) is scheduled, and you click the button at
    once, before the editor's next look at the runs: the list that opens already has it, as the click waits a moment
    (0.3 s) for the file. A click back sooner without it did not wait. On a busy machine the moment may pass before the
    file is read (the flow then shows a moment later): then another such flow is tried, twenty at most, a second apart
    as a busy machine's pauses come and go, each once the one before is off the schedule (a click waits for every
    scheduled flow's file, and a named pipe's times change as it answers: one left there is read again)."""
    text = write_blocks(tmp_path / "flow.txt", {"manual": MANUAL, "timer": YEARLY, "work": printing("hi")},
                        ["manual.start -> work.after", "timer.start -> work.after"]).read_text()
    with on_slow_drives() as slow:
        for n in range(20):
            flow = slow(tmp_path / f"new{n}.yaml", text)
            win.home.set_scheduled(flow.resolve(), True)  # (as saving it in the editor does)
            began = time.monotonic()
            QTest.mouseClick(win.running_flows, Qt.LeftButton)
            took = time.monotonic() - began
            opened = the_list()
            found = [] if opened is None else [row.name for row in rows(opened)]
            if opened is not None:
                opened.close()
            win.home.set_scheduled(flow.resolve(), False)
            if flow.stem in found:
                break
            assert took > 0.29, (f"the click was back in {took:.3f} s, before its moment of 0.3 s (less a rounding's "
                                 f"worth), without the flow scheduled just before it in its list: {found}")
            qtbot.wait(1_000)
    assert flow.stem in found, (f"twenty times, a click waited its moment and a flow scheduled just before it was not "
                                f"in its list: {found}")


@pytest.mark.invariant("RF-1")
def test_a_click_opens_the_list_at_once_when_the_flows_files_answer_at_once(win, qtbot, tmp_path):
    """A flow is scheduled, its file on a drive that answers at once; you click the button: the list opens at once with
    it, not after the moment (0.3 s) a click waits at most for a slow drive. A busy machine may hold a click up now and
    then: of five clicks, a second apart, one at least opens it in less than 0.25 s."""
    scheduled(win, tmp_path / "quiet.yaml")
    says(win, qtbot, "1 scheduled")
    took = []
    for _ in range(5):
        began = time.monotonic()
        QTest.mouseClick(win.running_flows, Qt.LeftButton)
        took.append(time.monotonic() - began)
        opened = the_list()
        found = [] if opened is None else [row.name for row in rows(opened)]
        if opened is not None:
            opened.close()
        assert found == ["quiet"], found
        if took[-1] < 0.25:
            break
        qtbot.wait(1_000)
    assert min(took) < 0.25, f"each click opened the list after the moment for a slow drive: {took}"


# --- the rows while the scheduler service starts (RF-2) --------------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_while_the_scheduler_service_starts_the_row_says_word_for_word_that_it_is_starting(win, qtbot, tmp_path,
                                                                                         monkeypatch):
    """You turn the scheduler service on and its program takes a while to load: until it is up, the scheduled flow's
    row says "scheduler service starting", word for word."""
    started = []

    class Recorded(subprocess.Popen):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            started.append(self)

    scheduled(win, tmp_path / "quiet.yaml")
    says(win, qtbot, "1 scheduled")
    monkeypatch.setattr(subprocess, "Popen", Recorded)
    monkeypatch.setattr("taskloom.editor.window.runner_command",  # (it waits for a file that never comes)
                        lambda: [sys.executable, "-c", STARTS_LATER.format(gate=str(tmp_path / "service.go"))])
    monkeypatch.setattr(win, "start_scheduler", lambda by_you=False: REAL_START_SCHEDULER(win, by_you))  # the real one
    try:
        win.scheduler_action.trigger()  # Scheduler service off: turn it on
        assert eventually(qtbot, lambda: the_row(listed(win, qtbot), "quiet").says == "scheduler service starting",
                          SOON), the_row(listed(win, qtbot), "quiet").says
    finally:
        for process in started:
            process.kill()
            process.wait()


# --- a run whose process is gone, and the runs the editor cannot tell of (RF-1, RF-4, SCH-13) ------------------------

NO_MAIL = "notify_email: me@example.com\nsmtp_connection: gone\n"  # failures emailed, through a connection not there


def messages() -> list[tuple[str, str]]:
    """The message windows open: their title, and what they say."""
    return sorted((box.text(), box.informativeText()) for box in QApplication.topLevelWidgets()
                  if isinstance(box, QMessageBox) and box.isVisible())


@pytest.mark.invariant("RF-4")
@pytest.mark.invariant("SCH-13")
def test_a_scheduled_run_whose_process_is_killed_is_recorded_and_told_once_with_the_email_that_fails(win, qtbot,
                                                                                                   tmp_path):
    """A scheduled run of nightly goes (as the scheduler service starts it) while the editor is open, the service off;
    its process is killed. Within 3 s the button no longer counts it; Run history says it failed, ending then; you are
    told that nightly crashed, and then that the email of it cannot be sent, as its mail connection is not there. You
    are told each once."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "settings.yaml").write_text(NO_MAIL)
    flow = held(tmp_path / "nightly.yaml")
    process = start_elsewhere(win, flow, "--scheduled", AT_NIGHT)
    try:
        says(win, qtbot, "1 running")
        run_id = running_run(win, flow)
        process.kill()
        process.wait(30)
        killed = dt.datetime.now()
        says(win, qtbot, NONE, SOON)
        assert recorded(win, "status", run_id) == "failed"
        ended = recorded(win, "finished", run_id)
        assert abs((dt.datetime.fromisoformat(ended) - killed).total_seconds()) < 10, (ended, killed)
        assert eventually(qtbot, lambda: len(messages()) == 2, 10_000), messages()
        qtbot.wait(2_500)  # (the editor's next look at the runs: nothing is told again)
        (cannot, why), crashed = messages()
        assert crashed == ("nightly crashed", "the run process stopped unexpectedly"), messages()
        assert cannot == "Cannot send email" and "gone" in why, messages()
    finally:
        let_go(flow)
        stop_elsewhere(process)
        for box in QApplication.topLevelWidgets():
            if isinstance(box, QMessageBox):
                box.close()


@pytest.mark.invariant("RF-1")
def test_a_run_from_before_runs_recorded_their_process_hides_none_of_the_runs_after_it(win, qtbot, tmp_path):
    """Run history says a run of long ago still goes, from before runs recorded their process (whether it goes, the
    editor cannot tell); a flow then run from a terminal is listed and counted all the same."""
    old, new = held(tmp_path / "old.yaml"), held(tmp_path / "new.yaml")
    win.home.root.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(win.home.history_db)) as db:
        db.executescript(OLD_HISTORY)
        db.execute("INSERT INTO runs (flow, flow_path, params, status, started) VALUES ('old', ?, '{}', 'running', ?)",
                   (str(old.resolve()), "2025-01-02T03:04:05"))
        db.commit()
    with from_a_terminal(win, new):
        says(win, qtbot, "1 running")
        assert [row.name for row in listed(win, qtbot)] == ["new"]
    let_go(new)


@pytest.mark.invariant("RF-3")
def test_with_a_mistake_in_the_list_of_scheduled_flows_a_flow_running_is_still_counted(win, qtbot, tmp_path):
    """scheduled.yaml was edited by hand and its flows are not a list: a flow run from a terminal is still counted."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "scheduled.yaml").write_text("flows: oops\n")
    flow = held(tmp_path / "busy.yaml")
    with from_a_terminal(win, flow):
        says(win, qtbot, "1 running")
    let_go(flow)


# --- the flows' files, read while you go on (RF-4) -------------------------------------------------------------------

def answer_reads(flow: Path, seconds: float = 2):
    """For `seconds`, each read of `flow` (a named pipe) that waits gets an end of file."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        with contextlib.suppress(OSError):  # (no read waits now)
            os.close(os.open(flow, os.O_WRONLY | os.O_NONBLOCK))
        time.sleep(0.05)


@pytest.mark.skipif(os.name == "nt", reason="a file that never answers is made as a named pipe, which Windows has not")
@pytest.mark.invariant("RF-4")
def test_a_scheduled_flow_whose_drive_does_not_answer_never_holds_the_editor_up(win, qtbot, tmp_path):
    """A scheduled flow's file is on a drive that does not answer: reading it waits, and waits. For 5 s, while the
    editor looks at the runs every 2 s, it goes on answering you, never held up 0.9 s."""
    flow = tmp_path / "far.yaml"
    os.mkfifo(flow)
    win.home.set_scheduled(flow.resolve(), True)
    answers: list[float] = []
    ticking = QTimer(win, interval=20)
    ticking.timeout.connect(lambda: answers.append(time.monotonic()))
    rescue = threading.Timer(8, lambda: (win.home.set_scheduled(flow.resolve(), False), answer_reads(flow)))
    rescue.start()  # (should the editor wait for the read: it goes on 8 s later)
    ticking.start()
    try:
        qtbot.wait(5_000)
    finally:
        ticking.stop()
        rescue.cancel()
        win.home.set_scheduled(flow.resolve(), False)
        answer_reads(flow)
    longest = max(later - before for before, later in zip(answers, answers[1:]))
    assert longest < 0.9, f"the editor did not answer for {longest:.1f} s"


@pytest.mark.skipif(os.name == "nt", reason="a file that never answers is made as a named pipe, which Windows has not")
@pytest.mark.invariant("RF-4")
def test_a_flow_scheduled_while_another_flows_drive_does_not_answer_shows_within_3_seconds(win, qtbot, tmp_path):
    """You keep the list open on a scheduled flow. Another flow is scheduled whose file is on a drive that does not
    answer: reading it waits, and waits. Then a third flow, on a drive that answers, is scheduled: within 3 seconds,
    without a click, the list has it."""
    scheduled(win, tmp_path / "always.yaml")
    says(win, qtbot, "1 scheduled")
    far = tmp_path / "far.yaml"
    os.mkfifo(far)
    popup = open_list(win, qtbot)
    rescue = threading.Timer(20, lambda: (win.home.set_scheduled(far.resolve(), False), answer_reads(far)))
    rescue.start()  # (should the editor wait for the read: it goes on 20 s later)
    try:
        win.home.set_scheduled(far.resolve(), True)
        qtbot.wait(2_500)  # (the editor looks every 2 s: it reads the file that does not answer)
        scheduled(win, tmp_path / "later.yaml")
        assert eventually(qtbot, lambda: "later" in [row.name for row in rows(popup)], SOON), \
            f"a flow scheduled 4 s ago is not in the list: {[row.name for row in rows(popup)]}"
        assert popup.isVisible()
    finally:
        rescue.cancel()
        popup.close()
        win.home.set_scheduled(far.resolve(), False)
        answer_reads(far)  # (the read that waits ends)


@contextlib.contextmanager
def asked(flow: Path, answer: str = "", after: float = 20):
    """Make `flow` a file on a drive that does not answer: a named pipe that is opened, but a read of it waits for what
    is never written. Yields the moment the drive is first asked for it (once it is), and ends that read 20 s after at
    most, or as the test ends. With an `answer`, that first read gets it `after` seconds after it began, as from a slow
    drive; each read after it waits, and waits."""
    moments, done = [], threading.Event()

    def drive():
        end = os.open(flow, os.O_WRONLY)  # (waits for a read to begin)
        moments.append(time.monotonic())
        done.wait(after)
        with contextlib.suppress(OSError):  # (the read that waited is gone)
            os.write(end, answer.encode())
        os.close(end)  # (the read that waits gets an end of file)

    os.mkfifo(flow)
    thread = threading.Thread(target=drive, daemon=True)
    thread.start()
    try:
        yield moments
    finally:
        done.set()
        with contextlib.suppress(OSError):  # (never asked: the drive's wait for a read ends)
            os.close(os.open(flow, os.O_RDONLY | os.O_NONBLOCK))
        thread.join(5)


@pytest.mark.skipif(os.name == "nt", reason="a file that never answers is made as a named pipe, which Windows has not")
@pytest.mark.invariant("RF-2")
@pytest.mark.invariant("RF-4")
def test_a_scheduled_flow_whose_drive_does_not_answer_is_listed_within_3_seconds_as_a_file_not_read_now(win, qtbot,
                                                                                                          tmp_path):
    """You keep the list open on a scheduled flow. Another flow is scheduled whose file is on a drive that does not
    answer: reading it waits, and waits. Within 3 seconds, without a click, the list has it under Waiting, and its row
    says what the row of any file that cannot be read now says: that, and what to check; when you point at it, which
    file, that its drive does not answer, and what to do. The editor asks the drive at its next look at the runs (every
    2 s), and the row comes half a second after it asks (a second more on a busy machine), not at the look after that,
    which would be too late for a flow scheduled just after a look."""
    scheduled(win, tmp_path / "always.yaml")
    says(win, qtbot, "1 scheduled")
    far = tmp_path / "far.yaml"
    with asked(far) as moments:
        popup = open_list(win, qtbot)
        rescue = threading.Timer(20, lambda: (win.home.set_scheduled(far.resolve(), False), answer_reads(far)))
        rescue.start()  # (should the editor wait for the read: it goes on 20 s later)
        try:
            win.home.set_scheduled(far.resolve(), True)
            assert eventually(qtbot, lambda: "far" in [row.name for row in rows(popup)], SOON), \
                f"a flow whose file has not answered for 4 s is not in the list: {[row.name for row in rows(popup)]}"
            shown = time.monotonic()
            assert moments and shown - moments[0] < 1.5, \
                f"the row came {shown - moments[0]:.2f} s after the editor asked the drive for the file, not 0.5 s"
            row = the_row(rows(popup), "far")
            assert (row.under, row.says) == ("Waiting", "its file cannot be read now: check its drive and permissions")
            tip = html.unescape(re.sub(r"<[^>]+>", "", row.labels[-1].toolTip()))
            assert tip.startswith(f"Taskloom cannot read the file {far} now (its drive does not answer), so "), tip
            assert all(word in tip for word in ("connect", "permissions", "scheduled.yaml")), tip
        finally:
            rescue.cancel()
            popup.close()
            win.home.set_scheduled(far.resolve(), False)
    answer_reads(far)  # (each read that waits ends)


@pytest.mark.skipif(os.name == "nt", reason="a file that never answers is made as a named pipe, which Windows has not")
@pytest.mark.invariant("RF-2")
def test_a_drive_that_does_not_answer_has_half_a_second_before_its_flow_is_said_to_be_unreadable(win, qtbot, tmp_path):
    """A flow whose file is on a drive that does not answer is scheduled, and you click the button at once. The list
    opens, and the flow's row says that its file cannot be read now only once its drive has had half a second to answer,
    not as soon as the click's own moment for a slow drive (0.3 s) has passed: a drive a little slow is not taken for
    one that does not answer. (The half second counts from when the editor asked the drive, which is after the flow was
    scheduled: a busy machine only makes the row later.) Three such flows, one after another: a busy machine that holds
    the editor up after a click could hide a row said too soon once, hardly three times."""
    scheduled(win, tmp_path / "always.yaml")
    says(win, qtbot, "1 scheduled")
    for far in (tmp_path / f"far{n}.yaml" for n in range(3)):
        with asked(far):
            rescue = threading.Timer(20, lambda far=far: (win.home.set_scheduled(far.resolve(), False),
                                                          answer_reads(far)))
            rescue.start()  # (should the editor wait for the read: it goes on 20 s later)
            began = time.monotonic()
            win.home.set_scheduled(far.resolve(), True)
            popup = open_list(win, qtbot)
            try:
                while far.stem not in [row.name for row in rows(popup)] and time.monotonic() - began < SOON / 1000:
                    qtbot.wait(10)
                seen = time.monotonic() - began
                assert the_row(rows(popup), far.stem).says == \
                    "its file cannot be read now: check its drive and permissions"
                assert seen >= 0.5, (f"the row of {far.stem} said that its file cannot be read now {seen:.2f} s after "
                                     "the flow was scheduled, before its drive had had half a second to answer")
            finally:
                rescue.cancel()
                popup.close()
                win.home.set_scheduled(far.resolve(), False)
        answer_reads(far, 0.3)  # (each read that waits ends)


@pytest.mark.skipif(os.name == "nt", reason="a file that never answers is made as a named pipe, which Windows has not")
@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-3")
def test_a_scheduled_flow_that_runs_while_its_drive_does_not_answer_is_listed_once_as_running(win, qtbot, tmp_path):
    """A flow is started in a terminal, and its drive stops answering once the run has read its file, before the editor
    ever read it; then the flow is scheduled too. Within 3 seconds the list has it once, under Running now, saying that
    its file cannot be read now, and pointing at it says which file, that its drive does not answer, and what to do; the
    button says 1 running, not that a flow is scheduled as well."""
    text = held(tmp_path / "far.txt").read_text()  # (its run goes on until far.go is there)
    far = tmp_path / "far.yaml"
    with asked(far, text, 0.1):  # (the run's read is answered, and no read after it)
        process = start_elsewhere(win, far)
        rescue = threading.Timer(20, lambda: (let_go(far), win.home.set_scheduled(far.resolve(), False),
                                              answer_reads(far)))
        rescue.start()  # (should the editor wait for the read: it goes on 20 s later)
        popup = None

        def now():
            found = [(row.under, row.name, row.says.partition("  ·  ")[2],
                      html.unescape(re.sub(r"<[^>]+>", "", row.labels[-1].toolTip())).partition(", so ")[0])
                     for row in rows(popup)]
            return win.running_flows.text(), found

        try:
            says(win, qtbot, "1 running")  # (the editor reads its file as it finds the run)
            win.home.set_scheduled(far.resolve(), True)
            popup = open_list(win, qtbot)
            assert eventually(qtbot, lambda: now() == ("1 running", [
                ("Running now", "far", "its file cannot be read now: check its drive and permissions",
                 f"Taskloom cannot read the file {far} now (its drive does not answer)")]), SOON), now()
        finally:
            rescue.cancel()
            let_go(far)
            stop_elsewhere(process)
            if popup is not None:
                popup.close()
            win.home.set_scheduled(far.resolve(), False)
    answer_reads(far)  # (each read that waits ends)


@pytest.mark.skipif(os.name == "nt", reason="a slow drive is made of named pipes, which Windows has not")
@pytest.mark.invariant("RF-2")
@pytest.mark.invariant("RF-4")
def test_a_flow_on_a_slow_drive_is_listed_with_its_next_time_as_soon_as_its_file_answers(win, qtbot, tmp_path):
    """You keep the list open on a scheduled flow. Another flow is scheduled whose file is on a slow drive: it answers
    a tenth of a second after it is asked. Without a click, the list has it with its next time within a second of the
    editor asking the drive (at its next look at the runs, every 2 s), not at the look after that, which would be too
    late for a flow scheduled just after a look."""
    text = write_blocks(tmp_path / "flow.txt", {"manual": MANUAL, "timer": YEARLY, "work": printing("hi")},
                        ["manual.start -> work.after", "timer.start -> work.after"]).read_text()
    scheduled(win, tmp_path / "always.yaml")
    says(win, qtbot, "1 scheduled")
    slow, comes = tmp_path / "slow.yaml", f"next run {next_yearly()}"
    with service_on(win), asked(slow, text, 0.1) as moments:
        popup = open_list(win, qtbot)
        rescue = threading.Timer(20, lambda: (win.home.set_scheduled(slow.resolve(), False), answer_reads(slow)))
        rescue.start()  # (should the editor wait for a read after the first: it goes on 20 s later)
        try:
            win.home.set_scheduled(slow.resolve(), True)
            assert eventually(qtbot, lambda: {row.name: row.says for row in rows(popup)}.get("slow") == comes, SOON), \
                [(row.name, row.says) for row in rows(popup)]
            shown = time.monotonic()
            assert moments and shown - moments[0] < 1.1, \
                f"the row came {shown - moments[0]:.2f} s after the editor asked the drive for the file, not 0.1 s"
        finally:
            rescue.cancel()
            popup.close()
            win.home.set_scheduled(slow.resolve(), False)
    answer_reads(slow)  # (each read that waits ends)


# --- an Every N schedule after Taskloom's folder was deleted (SCH-7) -------------------------------------------------

@pytest.mark.invariant("SCH-7")
def test_a_flow_with_an_every_n_schedule_opens_after_the_taskloom_folder_was_deleted(win, tmp_path):
    """You delete Taskloom's own folder (its run history and all) while the editor is open, to start afresh, and open
    a flow with an Every 60 minutes schedule: it opens, and its Flow settings say that its schedule starts when the
    scheduler service picks it up (no run history counts it from anywhere yet)."""
    flow = write_blocks(tmp_path / "hourly.yaml", {"timer": HOURLY, "work": printing("hi")},
                        ["timer.start -> work.after"])
    shutil.rmtree(win.home.root)
    win.open_flow(flow)
    assert win.current.doc.path.name == "hourly.yaml"
    assert "starts when the scheduler service picks it up" in win.flow_settings.schedule.text()


# --- a run from a terminal on the open flow's canvas (LG-6) ----------------------------------------------------------

@pytest.mark.invariant("LG-6")
def test_a_run_from_a_terminal_clears_an_earlier_runs_states_from_the_blocks_it_has_not_reached(win, qtbot, tmp_path):
    """The flow (start -> first, which waits for first.go -> second -> third) is open, and run #1 from a terminal has
    ended: the canvas shows each block's result of it. You run it again from a terminal and it waits in first: second
    and third show nothing of run #1 any more, as for a run started in the editor."""
    flow = write_blocks(tmp_path / "steps.yaml", {"start": MANUAL, "first": gated("first.go"), "second": printing("2"),
                                                  "third": printing("3")},
                        ["start.start -> first.after", "first.done -> second.after", "second.done -> third.after"])
    win.open_flow(flow)
    tab = win.current
    process = start_elsewhere(win, flow)
    try:
        assert eventually(qtbot, lambda: shown(tab, ["first"])["first"] == ("running", 1), 60_000), shown(tab)
        (tmp_path / "first.go").write_text("")
        assert eventually(qtbot, lambda: shown(tab, ["second", "third"]) == {"second": ("success", 1),
                                                                             "third": ("success", 1)}), shown(tab)
    finally:
        stop_elsewhere(process)
    (tmp_path / "first.go").unlink()
    process = start_elsewhere(win, flow)
    try:
        assert eventually(qtbot, lambda: shown(tab, ["first"])["first"] == ("running", 2), 60_000), shown(tab)
        assert {block: run for block, (_, run) in shown(tab, ["second", "third"]).items()} == \
            {"second": None, "third": None}, shown(tab)
    finally:
        (tmp_path / "first.go").write_text("")
        stop_elsewhere(process)


# --- turning the scheduler service off (SCH-4) -----------------------------------------------------------------------

def answer_turn_off(win, asked: list, tries: list):
    """When the question to turn the service off shows: note the flows it lists, and press Cancel."""
    dialog = QApplication.activeModalWidget()
    if dialog is None:
        if len(tries) < 150:
            tries.append(1)
            QTimer.singleShot(20, win, lambda: answer_turn_off(win, asked, tries))
        return
    asked.append([box.title() for box in dialog.findChildren(QGroupBox)])
    (cancel,) = [b for b in dialog.findChildren(QPushButton) if b.text().replace("&", "") == "Cancel"]
    QTest.mouseClick(cancel, Qt.LeftButton)


@pytest.mark.invariant("SCH-4")
def test_turning_the_service_off_lists_the_flow_whose_scheduled_run_goes(win, qtbot, tmp_path):
    """The scheduler service is on, and a scheduled run of nightly goes; you click to turn the service off: the dialog
    lists nightly, for you to choose what its run does. Cancel keeps the service on."""
    flow = held(tmp_path / "nightly.yaml")
    with service_on(win):
        process = start_elsewhere(win, flow, "--scheduled", AT_NIGHT)
        try:
            says(win, qtbot, "1 running")
            asked: list = []
            QTimer.singleShot(0, win, lambda: answer_turn_off(win, asked, []))
            win.scheduler_action.trigger()  # Scheduler service on: turn it off
            assert asked == [["nightly"]], asked
            assert win.scheduler_on()
        finally:
            let_go(flow)
            stop_elsewhere(process)
