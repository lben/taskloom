"""The list of flows at the bottom left of the editor (docs/promises/running-flows.yaml, RF-1 and RF-2), as the bugs
planted in it that tests/test_running_flows_bar.py let through would change it (running-flows.mutants.yaml): what its
rows say of the runs the scheduler service saved until they begin, of a flow whose file breaks while it runs, the order
of the flows that wait, and the editor closed while a drive does not answer.

The editor is the real window (offscreen), or the real program (`taskloom editor`); the runs from elsewhere are real
processes (`taskloom run`); the runs the scheduler service saved are written in the test's own Taskloom folder as the
service writes them (scheduler.STATE_TABLES). The list is opened with a click and read from what it shows
(tests/flow_list.py)."""

import contextlib
import datetime as dt
import html
import os
import re
import sqlite3
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402

from taskloom import __version__  # noqa: E402
from taskloom.config import Home  # noqa: E402
from taskloom.scheduler import STATE_TABLES, set_paused  # noqa: E402
from tests.flow_list import listed, the_row  # noqa: E402
from tests.test_dialog_speed import run_to_files  # noqa: E402
from tests.test_paths_editor_running import MANUAL, YEARLY, eventually, gated, running_run, write_blocks  # noqa: E402
from tests.test_running_flows_bar import (HOURLY, OFF, SOON, STARTED, closed_to_reading, from_a_terminal,  # noqa: E402
                                          held, once, scheduled, service_on)

MISTAKE = "mistake in its file: the scheduler service cannot run it"
RUNNING = r"running since \d\d:\d\d:\d\d \(run #\d+\)"


def tip(label) -> str:
    """What a label says when you point at it, as text."""
    return html.unescape(re.sub(r"<[^>]+>", "", label.toolTip()))


def saved_run(win, flow: Path, waits: str, due: dt.datetime | None = None):
    """A run of the flow that the scheduler service saved until it begins, as the service saves it (scheduler._Waiting):
    it waits for its turn ("flow"), for your answer about its schedule's missed runs ("missed"), or for nothing ("now":
    the service has just started it, and its program loads)."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    due = due or dt.datetime.now(dt.timezone.utc)
    with contextlib.closing(sqlite3.connect(win.home.history_db, timeout=30)) as db, db:
        for table in STATE_TABLES:
            db.execute(table)
        db.execute("INSERT INTO waiting_runs (flow, block, schedule, due, waits) VALUES (?, ?, ?, ?, ?)",
                   (str(flow.resolve()), "timer", "cron 0 2 1 1 *", due.isoformat(), waits))


def clock(moment: dt.datetime) -> str:
    """A moment as a row says it: 09:14:02, with its date if it is not today."""
    local = moment.astimezone().replace(tzinfo=None)
    return f"{local:%H:%M:%S}" if local.date() == dt.date.today() else f"{local:%Y-%m-%d %H:%M:%S}"


# --- the runs the scheduler service saved, and its state (RF-2) ------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_the_runs_the_scheduler_service_saved_say_what_they_wait_for_and_then_that_it_is_off(win, qtbot, tmp_path):
    """The scheduler service has saved runs until they begin: one waits for your answer about its schedule's missed
    runs; one it has just started, and its program loads; one waits for its turn, its flow's only time past; one waits
    for its turn, and its file has gone since. A flow of every hour is not yet seen by the service. Each row says what
    it waits for, the one whose file is gone says that instead, and the flow of every hour says that it starts when the
    service picks it up, with nothing more when you point at it. The service ends: each row says that it is off, after
    what it still waits for."""
    answering, starting = scheduled(win, tmp_path / "answering.yaml"), scheduled(win, tmp_path / "starting.yaml")
    in_turn = scheduled(win, tmp_path / "in_turn.yaml", once(dt.datetime.now() - dt.timedelta(days=1))["at0"])
    gone = scheduled(win, tmp_path / "gone.yaml")
    scheduled(win, tmp_path / "hourly.yaml", HOURLY)
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    saved_run(win, answering, "missed")
    saved_run(win, starting, "now")
    saved_run(win, in_turn, "flow", since)
    saved_run(win, gone, "flow", since)
    gone.unlink()

    def rows() -> dict[str, str]:
        return {row.name: row.says for row in listed(win, qtbot)}

    with service_on(win):
        on = {"answering": "waiting for your answer about its missed runs", "starting": "starting now",
              "in_turn": f"waiting for its turn since {clock(since)}", "gone": "its file is gone",
              "hourly": "starts when the scheduler service picks it up"}
        assert eventually(qtbot, lambda: rows() == on, SOON), rows()
        assert tip(the_row(listed(win, qtbot), "hourly").labels[-1]) == ""
    off = {"answering": f"waiting for your answer about its missed runs  ·  {OFF}", "starting": OFF,
           "in_turn": f"waiting for its turn  ·  {OFF}", "gone": "its file is gone", "hourly": OFF}
    assert eventually(qtbot, lambda: rows() == off, SOON), rows()


# --- the order of the flows that wait (RF-2) --------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_the_flows_that_wait_are_listed_soonest_first_then_with_no_time_then_waiting_their_turn(win, qtbot, tmp_path):
    """Six flows wait: one for a time a day on and one two days on, each named so that A to Z would put it the other
    way; two for the same time three days on, named night_copy and nightly; one with a mistake in its file, so with no
    time; and one whose run waits for its turn. They are listed the soonest first, those of the same time by name as a
    folder lists them (_ before the letters), then the one with no time, then the one that waits for its turn."""
    now = dt.datetime.now().replace(microsecond=0)
    scheduled(win, tmp_path / "b_sooner.yaml", once(now + dt.timedelta(days=1))["at0"])
    scheduled(win, tmp_path / "a_later.yaml", once(now + dt.timedelta(days=2))["at0"])
    for name in ("nightly", "night_copy"):
        scheduled(win, tmp_path / f"{name}.yaml", once(now + dt.timedelta(days=3))["at0"])
    scheduled(win, tmp_path / "c_wrong.yaml").write_text("blocks: [oops", encoding="utf-8")
    saved_run(win, scheduled(win, tmp_path / "a_turn.yaml", once(now + dt.timedelta(days=4))["at0"]), "flow")
    order = ["b_sooner", "a_later", "night_copy", "nightly", "c_wrong", "a_turn"]
    with service_on(win):
        assert eventually(qtbot, lambda: [row.name for row in listed(win, qtbot)] == order, SOON), \
            [(row.name, row.says) for row in listed(win, qtbot)]


# --- a flow that runs and is scheduled, whose file breaks meanwhile (RF-1, RF-2) --------------------------------------

def two_schedules(flow: Path, crons=("0 2 1 1 *", "0 2 1 1 *")) -> Path:
    """A flow you run in a terminal (it goes on until <flow>.go is there), which two Schedule blocks start too."""
    timers = {name: {**YEARLY, "config": {"cron": cron}} for name, cron in zip(("t1", "t2"), crons)}
    return write_blocks(flow, {"manual": MANUAL, "work": gated(f"{flow.stem}.go"), **timers},
                        ["manual.start -> work.after", "t1.start -> work.after", "t2.start -> work.after"])


@contextlib.contextmanager
def deleted(flow: Path):
    flow.unlink()
    yield


@contextlib.contextmanager
def two_wrong_times(flow: Path):
    two_schedules(flow, ("every day at two", "every lunchtime"))
    yield


@contextlib.contextmanager
def no_flow(flow: Path):
    flow.write_text("blocks: [oops", encoding="utf-8")
    yield


WHAT_TO_DO = ("If its drive or network is not connected, connect it. If you may not read the file, change its "
              "permissions. If it was moved or deleted, put it back, or take its line out of scheduled.yaml in the "
              "Taskloom folder.")
BREAKS = [  # (what happens to the file, what its row says after since when, what it says on hover: a pattern)
    (deleted, "its file is gone", lambda path: re.escape(
        f"There is no file {path} any more, so the scheduler service cannot run it. Put it back, or take its line out "
        "of scheduled.yaml in the Taskloom folder.")),
    (two_wrong_times, MISTAKE,
     lambda path: r"blocks\.t1: [^\n]*'every day at two'\nblocks\.t2: [^\n]*'every lunchtime'"),
    (no_flow, MISTAKE, lambda path: re.escape(f"cannot read {path}: ") + ".+"),
    (closed_to_reading, "its file cannot be read now: check its drive and permissions", lambda path: (
        re.escape(f"Taskloom cannot read the file {path} now (") + r"[^()/\\]+"  # (why, in words: not the file again)
        + re.escape(f"), so the scheduler service cannot run the flow. {WHAT_TO_DO}"))),
]


@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("breaks, after, told", BREAKS, ids=["deleted", "two wrong times", "no flow", "no permission"])
def test_a_flow_that_runs_and_is_scheduled_whose_file_breaks_has_one_row_saying_what_is_wrong(win, qtbot, tmp_path,
                                                                                              breaks, after, told):
    """You run a scheduled flow in a terminal, and while it runs its file is deleted, gets two wrong times, is no flow
    any more, or you may no longer read it: the flow has one row, under Running now, that says since when it runs and
    what is wrong with its file. When you point at that, it says which file and what to do, or each mistake on a line
    of its own."""
    flow = two_schedules(tmp_path / "busy.yaml")
    win.home.set_scheduled(flow.resolve(), True)
    found = []

    def broken() -> bool:
        found[:] = listed(win, qtbot)
        return [row.name for row in found] == ["busy"] and found[0].says.endswith(after)

    with service_on(win), from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        with breaks(flow):
            assert eventually(qtbot, broken, SOON), [(row.under, row.name, row.says) for row in found]
    (row,) = found
    assert row.under == "Running now" and re.fullmatch(RUNNING + re.escape(f"  ·  {after}"), row.says), row.says
    assert re.fullmatch(told(flow.resolve()), tip(row.labels[-1]), re.S), tip(row.labels[-1])


@pytest.mark.invariant("RF-1")
def test_a_flow_that_runs_and_is_not_scheduled_says_only_since_when(win, qtbot, tmp_path):
    """You run a flow that is not scheduled in a terminal: its row says since when it runs and which run it is, and
    nothing after that, nor anything when you point at what it says."""
    flow = held(tmp_path / "plain.yaml")
    with from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        assert eventually(qtbot, lambda: [row.name for row in listed(win, qtbot)] == ["plain"], SOON)
        (row,) = listed(win, qtbot)
    assert row.under == "Running now" and re.fullmatch(RUNNING, row.says), row.says
    assert tip(row.labels[-1]) == ""


@pytest.mark.invariant("RF-1")
@pytest.mark.parametrize("breaks", [two_wrong_times, no_flow], ids=["two wrong times", "no flow"])
def test_a_flow_that_runs_and_is_not_scheduled_whose_file_breaks_is_not_said_to_be_gone(win, qtbot, tmp_path, breaks):
    """You run a flow that is not scheduled in a terminal, and while it runs its file gets two wrong times, or is no
    flow any more: its file is still there, so its row says since when it runs and which run it is, and nothing after
    that; only the row of a flow whose file is not there says that its file is gone."""
    flow = held(tmp_path / "plain.yaml")
    with from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        assert eventually(qtbot, lambda: [row.name for row in listed(win, qtbot)] == ["plain"], SOON)
        with breaks(flow):
            qtbot.wait(SOON)  # (the editor reads the file again at its next look at the runs, every 2 s)
            (row,) = listed(win, qtbot)
    assert row.under == "Running now" and re.fullmatch(RUNNING, row.says), row.says


# --- a drive that does not answer (RF-2) ------------------------------------------------------------------------------

CLOSES = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from taskloom import cli
from taskloom.editor.window import MainWindow


def close_once_listed():  # you close the editor a second after its list shows the flow whose file it could read
    window = next((w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)), None)
    if window is None or window.running_flows.text() != "1 scheduled":
        QTimer.singleShot(100, close_once_listed)
        return
    print("listed", flush=True)
    QTimer.singleShot(1000, window.close)


original_exec = QApplication.exec


def hooked_exec(*_):
    QTimer.singleShot(0, close_once_listed)
    return original_exec()


QApplication.exec = hooked_exec
app = QApplication(sys.argv[:1])  # (the editor reuses it)
code = cli.main(["editor", sys.argv[1]])
print("closed", flush=True)
sys.exit(code)  # as taskloom's own entry point ends
"""


@pytest.mark.invariant("RF-2")
@pytest.mark.skipif(os.name == "nt", reason="a file whose reading waits (a named pipe) is made on Linux and macOS")
def test_you_close_the_editor_while_the_drive_of_a_scheduled_flow_does_not_answer(tmp_path):
    """A scheduled flow's file is on a network drive that does not answer, so whatever reads it waits. Meanwhile the
    editor lists the other scheduled flow; you close it, and its program ends as ever, not held up by that drive."""
    home = Home(tmp_path / "home")
    there = write_blocks(tmp_path / "there.yaml", {"manual": MANUAL, "timer": YEARLY, "work": gated("there.go")},
                         ["manual.start -> work.after", "timer.start -> work.after"])
    far = tmp_path / "far.yaml"
    os.mkfifo(far)
    never_answers = os.open(far, os.O_RDWR)  # (it opens, and a reader of it waits for what is written to it: nothing)
    try:
        for flow in (there, far):
            home.set_scheduled(flow.resolve(), True)
        set_paused(home, True)  # (you turned the scheduler service off: nothing else reads the flows)
        settings = QSettings(str(home.root / "editor.ini"), QSettings.IniFormat)
        settings.setValue("checked_version", __version__)  # (not this version's first start, which checks your flows)
        settings.sync()
        (tmp_path / "closes.py").write_text(CLOSES, encoding="utf-8")
        done = run_to_files([sys.executable, str(tmp_path / "closes.py"), str(there)], tmp_path,
                            {**os.environ, "TASKLOOM_HOME": str(home.root), "QT_QPA_PLATFORM": "offscreen"},
                            STARTED / 1000)
    finally:
        os.close(never_answers)
    assert done.stdout.split() == ["listed", "closed"] and done.returncode == 0, (done.stdout, done.stderr[-3000:])
