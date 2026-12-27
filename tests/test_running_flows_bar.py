"""The list of flows at the bottom left of the editor (docs/promises/running-flows.yaml, RF-1 to RF-5): the flows
running now, each with an icon that says how it was started, then, in grey, those that wait for their time or their
turn; and the text of its button, which counts both.

The editor is the real window (offscreen), the runs from elsewhere are real processes (`taskloom run`, the scheduler
service) on the test's own Taskloom folder. The list is opened with a click and read from what it shows
(tests/flow_list.py)."""

import contextlib
import ctypes
import datetime as dt
import html
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtWidgets import QAbstractScrollArea, QApplication  # noqa: E402

from taskloom.scheduler import acquire_lock, set_paused  # noqa: E402
from tests.flow_list import Row, click_flow, listed, open_list, rows, the_row  # noqa: E402
from tests.test_editor import REAL_START_SCHEDULER  # noqa: E402
from tests.test_history_list_scheduled import scheduler_service  # noqa: E402
from tests.test_lines import shown, wait_runs  # noqa: E402
from tests.test_new_blocks import rename  # noqa: E402
from tests.test_outcomes_hand import Unreadable  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, YEARLY, eventually, gated, open_the_editor,  # noqa: E402
                                             printing, right_click, running_run, runs_of, start_elsewhere,
                                             stop_elsewhere, write_blocks)
from tests.test_theme import as_found, choose, in_place, is_dark, most_common, strongest  # noqa: E402

assert as_found  # (a fixture these tests use: each leaves the look as it found it)

NONE = "No flows running or scheduled"
OFF = "scheduler service off"
HOURLY = {"type": "trigger.schedule", "config": {"every": "60 minutes"}}  # its first run: once the service sees it
SOON = 3_900  # ms: the promise's 3 seconds, and what a busy Windows runner pauses
STARTED = 60_000  # ms: a program (a run, the scheduler service) loads on a busy machine
A_DATE = r"\d{4}-\d\d-\d\d"
GONE = r"(?i)\b(gone|missing|deleted|moved|not there|no longer|not found)\b"  # what a row says of a flow without a file
OFFSCREEN = 800  # px: the width and height of Qt's offscreen screen. The long lists' tests are sized for it (31 flows'
# list is higher, a row in text five times its size wider): a pytest run that starts with the proofs keeps their larger
# screen (tests/proofs/conftest.py) for all its tests.


def says(win, qtbot, text: str, timeout=STARTED):
    """The button says `text` before long."""
    assert eventually(qtbot, lambda: win.running_flows.text() == text, timeout), win.running_flows.text()


def names(found: list[Row], under: str) -> list[str]:
    return sorted(row.name for row in found if row.under == under)


# --- the flows -------------------------------------------------------------------------------------------------------

def scheduled(win, path: Path, schedule=YEARLY, work=None) -> Path:
    """A flow scheduled on this computer (manual -> work and timer -> work)."""
    flow = write_blocks(path, {"manual": MANUAL, "timer": schedule, "work": work or printing("hi")},
                        ["manual.start -> work.after", "timer.start -> work.after"])
    win.home.set_scheduled(flow.resolve(), True)  # (as saving it in the editor does)
    return flow


def once(*times: dt.datetime) -> dict:
    """Schedule blocks, each for one time."""
    return {f"at{n}": {"type": "trigger.schedule", "config": {"at": f"{when:%Y-%m-%d %H:%M:%S}"}}
            for n, when in enumerate(times)}


def next_yearly() -> str:
    """The next time of the YEARLY schedule, as a row writes it."""
    now = dt.datetime.now()
    first = dt.datetime(now.year, 1, 1, 2)
    return f"{first if first > now else first.replace(year=now.year + 1):%Y-%m-%d %H:%M:%S}"


@contextlib.contextmanager
def service_on(win):
    """The scheduler service on, as the editor sees it (this process holds the folder's lock, as it does), but it
    starts no run."""
    lock = acquire_lock(win.home)
    try:
        yield
    finally:
        lock.close()


@contextlib.contextmanager
def from_a_terminal(win, *flows: Path):
    """`taskloom run` of each of `flows`, typed in a terminal."""
    going = [start_elsewhere(win, flow) for flow in flows]
    try:
        yield going
    finally:
        for process in going:
            stop_elsewhere(process)


def held(path: Path) -> Path:
    """A flow whose run goes on until the file <flow>.go is there."""
    return write_blocks(path, {"manual": MANUAL, "work": gated(f"{path.stem}.go")}, ["manual.start -> work.after"])


def let_go(flow: Path):
    flow.with_suffix(".go").write_text("")


def recorded(win, column: str, run_id: int):
    """What the run history says of the run: its status, started or pid."""
    with contextlib.closing(sqlite3.connect(win.home.history_db, timeout=30)) as db:
        return db.execute(f"SELECT {column} FROM runs WHERE id=?", (run_id,)).fetchone()[0]


def just_now(clock: str) -> bool:
    """`clock` (HH:MM:SS) was at most two minutes ago."""
    return (dt.datetime.now() - dt.datetime.combine(dt.date.today(), dt.time.fromisoformat(clock))).seconds <= 120


# --- the flows running now, and how each was started (RF-1) ----------------------------------------------------------

@pytest.mark.invariant("RF-1")
def test_every_running_flow_is_listed_with_the_icon_of_how_it_was_started(win, qtbot, tmp_path):
    """You press Run now on one flow, start another in a terminal, and the scheduler service starts a third: the list
    shows the three, each with since when it runs and, left of its name, the play sign, >_ or the clock."""
    by_hand, typed = held(tmp_path / "by_hand.yaml"), held(tmp_path / "typed.yaml")
    timed = scheduled(win, tmp_path / "timed.yaml", HOURLY, work=gated("timed.go"))
    tab = win.open_flow(by_hand)
    win.run_action.trigger()
    try:
        with from_a_terminal(win, typed), scheduler_service(win, qtbot):
            says(win, qtbot, "3 running")  # (the scheduled one runs: it does not wait)
            found = listed(win, qtbot)
            assert {row.name: (row.under, row.kind) for row in found} == {
                "by_hand": ("Running now", "editor"), "typed": ("Running now", "terminal"),
                "timed": ("Running now", "schedule")}
            for flow in (by_hand, typed, timed):
                run_id, text = running_run(win, flow), the_row(found, flow.stem).says
                since = recorded(win, "started", run_id)[11:19]
                assert text.startswith(f"running since {since} (run #{run_id})"), text
            for flow in (by_hand, typed, timed):
                let_go(flow)
            qtbot.waitUntil(lambda: not running_run(win, typed) and not running_run(win, timed), timeout=STARTED)
    finally:
        let_go(by_hand)
        qtbot.waitUntil(lambda: not tab.running, timeout=STARTED)


@pytest.mark.invariant("RF-1")
def test_a_block_run_again_in_the_editor_shows_the_play_sign_also_in_the_editor_opened_again(win, qtbot, tmp_path):
    """A flow you have open runs in a terminal; then you run its block again: that run was started from the editor.
    The editor opened again while it goes says the same: it is recorded with the run, not known by the window."""
    flow = held(tmp_path / "again.yaml")
    let_go(flow)
    tab = win.open_flow(flow)
    with from_a_terminal(win, flow) as (process,):
        assert process.wait(60) == 0
    assert eventually(qtbot, lambda: shown(tab, ["work"]) == {"work": ("success", 1)}, STARTED), shown(tab)
    flow.with_suffix(".go").unlink()
    right_click(qtbot, win, tab, "work", "title", "Run only this block, with the same inputs")
    try:
        says(win, qtbot, "1 running")
        assert the_row(listed(win, qtbot), "again").kind == "editor"

        second = open_the_editor(qtbot, win.home)
        says(second, qtbot, "1 running")
        assert the_row(listed(second, qtbot), "again").kind == "editor"
        second.close()
    finally:
        let_go(flow)
        wait_runs(qtbot, tab, 1)


@pytest.mark.invariant("RF-1")
def test_a_flow_running_twice_has_two_rows(win, qtbot, tmp_path):
    """The same flow started in two terminals at once: a row for each run, with its own number."""
    flow = held(tmp_path / "twice.yaml")
    with from_a_terminal(win, flow, flow):
        says(win, qtbot, "2 running")
        found = listed(win, qtbot)
    assert [(row.under, row.name, row.kind) for row in found] == [("Running now", "twice", "terminal")] * 2
    assert sorted(re.findall(r"run #(\d+)", " ".join(row.says for row in found))) == ["1", "2"]


OLD_HISTORY = """
CREATE TABLE runs (id INTEGER PRIMARY KEY AUTOINCREMENT, flow TEXT NOT NULL, flow_path TEXT NOT NULL,
    params TEXT NOT NULL, status TEXT NOT NULL, started TEXT NOT NULL, finished TEXT, pid INTEGER,
    started_by TEXT NOT NULL DEFAULT '', counts_for TEXT NOT NULL DEFAULT '', version TEXT, began REAL, schedule TEXT);
CREATE TABLE blocks (run_id INTEGER NOT NULL, block TEXT NOT NULL, status TEXT NOT NULL, started TEXT, finished TEXT,
    attempts INTEGER NOT NULL DEFAULT 0, error TEXT, summary TEXT, tables TEXT, previews TEXT, query TEXT, items TEXT,
    PRIMARY KEY (run_id, block));
CREATE TABLE logs (run_id INTEGER NOT NULL, block TEXT, ts TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL,
    show TEXT);
CREATE INDEX logs_run ON logs (run_id, block);
CREATE TABLE keeps (flow_path TEXT NOT NULL, block TEXT NOT NULL, keep TEXT, keep_failed INTEGER NOT NULL,
    PRIMARY KEY (flow_path, block));
CREATE TABLE carried_on (run_id INTEGER PRIMARY KEY, carried_on_from INTEGER NOT NULL);
CREATE INDEX carried_on_later ON carried_on (carried_on_from);
"""  # the run history as version 0.47.1 makes it: it records nowhere where a run was started


@pytest.mark.invariant("RF-1")
def test_a_run_of_an_older_taskloom_has_no_icon_and_no_guess(win, qtbot, tmp_path):
    """Taskloom was updated while a run of the version before goes on: its row has no icon and does not guess how it
    was started. The runs before are still in Run history, and a new run has its icon."""
    old, new = held(tmp_path / "old.yaml"), held(tmp_path / "new.yaml")
    going = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        time.sleep(0.5)  # (its program has begun: the run in it begins after that)
        now, path = dt.datetime.now().isoformat(timespec="seconds"), str(old.resolve())
        win.home.root.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(win.home.history_db)) as db:
            db.executescript(OLD_HISTORY)
            db.executemany("INSERT INTO runs (flow, flow_path, params, status, started, finished, pid, started_by, "
                           "began) VALUES ('old', ?, '{}', ?, ?, ?, ?, 'manual', ?)",
                           [(path, "success", now, now, 1, 1.0), (path, "running", now, None, going.pid, time.time())])
            db.commit()
        win.open_flow(old)

        with from_a_terminal(win, new):
            says(win, qtbot, "2 running")
            found = listed(win, qtbot)
        row = the_row(found, "old")
        assert (row.under, row.kind) == ("Running now", None)
        assert "running since" in row.says and "run #2" in row.says, row.says
        assert not re.search(r"(?i)editor|terminal|schedule", row.says + row.tips), row
        assert the_row(found, "new").kind == "terminal"
        table = win.history_panel.table
        assert sorted(table.item(r, 0).text() for r in range(table.rowCount())) == ["1", "2"]
    finally:
        going.stdin.close()
        going.wait(30)


# --- the flows that wait (RF-2) --------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("theme", ["Light", "Dark"])
def test_a_scheduled_flow_waits_in_grey_with_the_clock_and_its_next_time(win, qtbot, tmp_path, theme):
    """One flow runs and is scheduled too, another only waits for its time: this one is under Waiting, in grey, with
    the clock and when it runs next; the one that runs is above it, once, with its next time as well."""
    choose(win, theme)
    busy = scheduled(win, tmp_path / "busy.yaml", work=gated("busy.go"))
    scheduled(win, tmp_path / "quiet.yaml")
    with service_on(win), from_a_terminal(win, busy):
        says(win, qtbot, "1 running · 1 scheduled")
        popup = open_list(win, qtbot)
        found = rows(popup)
        runs, waits = the_row(found, "busy"), the_row(found, "quiet")
        assert (runs.under, runs.kind) == ("Running now", "terminal")
        assert f"next run {next_yearly()}" in runs.says, runs.says
        assert (waits.under, waits.kind) == ("Waiting", "schedule")
        assert waits.says == f"next run {next_yearly()}"
        assert is_dark(most_common(in_place(popup))) == (theme == "Dark")
        shade = {row.name: strongest(in_place(row.labels[0])) for row in found}
        assert 3 <= shade["quiet"] < shade["busy"] * 0.8, shade  # grey: fainter than the one that runs, still legible
        colour = most_common(waits.icon.toImage())
        assert max(colour.getRgb()[:3]) - min(colour.getRgb()[:3]) < 40, colour.name()  # its icon too
        popup.close()


@pytest.mark.invariant("RF-2")
@pytest.mark.invariant("NB-3")
def test_a_flow_whose_schedule_block_you_rename_keeps_its_next_time(win, qtbot, tmp_path):
    """The scheduler service has run a flow of every hour, and its row says when it runs next. You rename its Schedule
    block and save: the row goes on saying the same time, also when the service has read the file again, and the flow
    does not run once more."""
    flow = scheduled(win, tmp_path / "hourly.yaml", HOURLY)
    tab = win.open_flow(flow)

    def its_row() -> str:
        return the_row(listed(win, qtbot), "hourly").says

    def ended() -> list[str]:
        return [run["status"] for run in runs_of(win, flow)] if win.home.history_db.exists() else []

    with scheduler_service(win, qtbot):
        assert eventually(qtbot, lambda: ended() == ["success"], STARTED), ended()
        assert eventually(qtbot, lambda: "next run" in its_row(), SOON), its_row()
        before = its_row()
        rename(win, tab, "timer", "each_hour")
        assert win.save(tab)
        assert its_row() == before
        qtbot.wait(3_000)  # (the service looks at its flows every second)
        assert its_row() == before and ended() == ["success"]


@pytest.mark.invariant("RF-2")
def test_with_the_scheduler_off_the_rows_say_so_instead_of_a_time(win, qtbot, tmp_path):
    """No service runs; then one that you turned off, still there until the runs you let finish are done: a flow that
    waits for its time, on the clock or every hour, has no next time: its row says the scheduler service is off."""
    scheduled(win, tmp_path / "on_the_clock.yaml")
    scheduled(win, tmp_path / "every_hour.yaml", HOURLY)
    says(win, qtbot, "2 scheduled")

    def all_off() -> bool:
        found = listed(win, qtbot)
        return (names(found, "Waiting") == ["every_hour", "on_the_clock"]
                and all(OFF in row.says and not re.search(r"\d", row.says) for row in found))

    assert all_off(), [row.says for row in listed(win, qtbot)]
    with service_on(win):
        assert eventually(qtbot, lambda: next_yearly() in the_row(listed(win, qtbot), "on_the_clock").says)
        set_paused(win.home, True)
        assert eventually(qtbot, all_off), [row.says for row in listed(win, qtbot)]


STARTS_LATER = """
import os, sys, time
while not os.path.exists({gate!r}):
    time.sleep(0.05)
from taskloom.cli import main
sys.exit(main([*sys.argv[1:], "--headless"]))
"""


@pytest.mark.invariant("RF-2")
def test_while_the_scheduler_service_starts_the_rows_say_so_and_then_the_next_time(win, qtbot, tmp_path, monkeypatch):
    """You turn the scheduler service on and its program takes a while to load: until it is up the rows say it is
    starting, with no time that nothing would keep yet; then the next time."""
    started, gate = [], tmp_path / "service.go"

    class Recorded(subprocess.Popen):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            started.append(self)

    scheduled(win, tmp_path / "quiet.yaml")
    says(win, qtbot, "1 scheduled")
    monkeypatch.setattr(subprocess, "Popen", Recorded)
    monkeypatch.setattr("taskloom.editor.window.runner_command",
                        lambda: [sys.executable, "-c", STARTS_LATER.format(gate=str(gate))])
    monkeypatch.setattr(win, "start_scheduler", lambda by_you=False: REAL_START_SCHEDULER(win, by_you))  # the real one
    try:
        win.scheduler_action.trigger()  # Scheduler service off: turn it on
        assert len(started) == 1
        assert eventually(qtbot, lambda: "starting" in the_row(listed(win, qtbot), "quiet").says, SOON), \
            the_row(listed(win, qtbot), "quiet").says
        assert not re.search(A_DATE, the_row(listed(win, qtbot), "quiet").says)
        gate.write_text("")
        assert eventually(qtbot, lambda: the_row(listed(win, qtbot), "quiet").says == f"next run {next_yearly()}",
                          STARTED), the_row(listed(win, qtbot), "quiet").says
    finally:
        for process in started:
            process.kill()
            process.wait()


@pytest.mark.invariant("RF-2")
def test_a_scheduled_run_that_waits_for_its_turn_is_a_grey_row_then_a_running_one_never_both(win, qtbot, tmp_path):
    """You run a flow in a terminal; its scheduled time comes meanwhile and its Overlap is queue: under Waiting it says
    since when that run waits for its turn. Your run ends: the waiting one is a running row with the clock. No look at
    the list in between shows it twice."""
    flow = tmp_path / "in_turn.yaml"
    flow.write_text("overlap: queue\n" + write_blocks(tmp_path / "plain.yaml", {
        "manual": MANUAL, "yours": gated("yours.go"), "timer": HOURLY, "timed": gated("timed.go")},
        ["manual.start -> yours.after", "timer.start -> timed.after"]).read_text())
    seen = []

    def look() -> list:
        """The (heading, icon, whether it waits for its turn) of each row now."""
        seen.append([(row.under, row.kind, "waiting for its turn" in row.says) for row in listed(win, qtbot)])
        return seen[-1]

    yours, waiting, timed = ("Running now", "terminal", False), ("Waiting", "schedule", True), \
        ("Running now", "schedule", False)
    with from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        win.home.set_scheduled(flow.resolve(), True)
        with scheduler_service(win, qtbot):
            assert eventually(qtbot, lambda: look() == [yours, waiting], STARTED), seen[-1]
            assert win.running_flows.text() == "1 running · 1 scheduled"
            row = next(r for r in listed(win, qtbot) if r.under == "Waiting")
            since = re.fullmatch(r"waiting for its turn since (\d\d:\d\d:\d\d)", row.says)
            assert since and just_now(since[1]), row.says
            seen.clear()
            (tmp_path / "yours.go").write_text("")
            assert eventually(qtbot, lambda: look() == [timed], STARTED), seen[-1]
            assert win.running_flows.text() == "1 running"
            assert not [each for each in seen if waiting in each and timed in each], seen
            (tmp_path / "timed.go").write_text("")
            qtbot.waitUntil(lambda: running_run(win, flow) is None, timeout=STARTED)


@pytest.mark.invariant("RF-2")
@pytest.mark.invariant("RF-3")
def test_several_runs_of_a_flow_that_wait_for_their_turn_share_a_row_that_says_how_many(win, qtbot, tmp_path):
    """You run a flow in a terminal; the times of its three schedules come meanwhile and its Overlap is queue: its one
    row under Waiting says that three runs wait for their turn, and since when the first does. The button counts the
    flow, not its runs. The scheduler service ends: the row says that in place of the time."""
    timers = ("one", "two", "three")
    flow = tmp_path / "in_turn.yaml"
    flow.write_text("overlap: queue\n" + write_blocks(tmp_path / "plain.yaml", {
        "manual": MANUAL, "yours": gated("yours.go"), "timed": printing("hi"), **dict.fromkeys(timers, HOURLY)},
        ["manual.start -> yours.after", *(f"{timer}.start -> timed.after" for timer in timers)]).read_text())

    def waiting() -> list[str]:
        return [row.says for row in listed(win, qtbot) if row.under == "Waiting"]

    with from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        win.home.set_scheduled(flow.resolve(), True)
        with scheduler_service(win, qtbot):
            assert eventually(qtbot, lambda: "3 runs" in " ".join(waiting()), STARTED), waiting()
            (says_now,) = waiting()
            since = re.fullmatch(r"3 runs wait for their turn, the first since (\d\d:\d\d:\d\d)", says_now)
            assert since and just_now(since[1]), says_now
            assert win.running_flows.text() == "1 running · 1 scheduled"
        assert eventually(qtbot, lambda: waiting() == [f"3 runs wait for their turn  ·  {OFF}"], SOON), waiting()


@pytest.mark.invariant("RF-2")
def test_a_scheduled_run_that_waits_for_a_free_place_says_it_waits_for_its_turn(win, qtbot, tmp_path):
    """Only one scheduled run may go at a time (max_concurrent_runs) and two flows are due: one runs, the other's row
    says that it waits for its turn."""
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "settings.yaml").write_text("max_concurrent_runs: 1\n")
    flows = [scheduled(win, tmp_path / f"{name}.yaml", HOURLY, work=gated("both.go")) for name in ("first", "second")]
    with scheduler_service(win, qtbot):
        says(win, qtbot, "1 running · 1 scheduled")
        assert eventually(qtbot, lambda: [(row.under, row.name, row.kind) for row in listed(win, qtbot)] == [
            ("Running now", "first", "schedule"), ("Waiting", "second", "schedule")])
        row = the_row(listed(win, qtbot), "second")
        assert re.fullmatch(r"waiting for its turn since \d\d:\d\d:\d\d", row.says), row.says
        (tmp_path / "both.go").write_text("")
        # Both done (the second begins a moment after the first ends), each waits for its time an hour after its first.
        qtbot.waitUntil(lambda: all([run["status"] for run in runs_of(win, flow)] == ["success"] for flow in flows),
                        timeout=STARTED)
        says(win, qtbot, "2 scheduled")
        for row in listed(win, qtbot):
            assert re.fullmatch(rf"next run {A_DATE} \d\d:\d\d:\d\d", row.says), row.says
            left = dt.datetime.fromisoformat(row.says.removeprefix("next run ")) - dt.datetime.now()
            assert dt.timedelta(minutes=55) < left <= dt.timedelta(minutes=60), row.says


@pytest.mark.invariant("RF-2")
@pytest.mark.invariant("RF-3")
def test_only_the_flows_that_wait_for_a_time_on_this_computer_are_listed(win, qtbot, tmp_path):
    """Not the flow whose Schedule block is not active, nor the one whose only time has passed (it never comes again),
    nor those scheduled on a server: the button's tooltip says that it is about this computer."""
    waits = scheduled(win, tmp_path / "waits.yaml")
    scheduled(win, tmp_path / "unticked.yaml", {**YEARLY, "config": {**YEARLY["config"], "active": False}})
    scheduled(win, tmp_path / "never_again.yaml", once(dt.datetime.now() - dt.timedelta(days=1))["at0"])
    (win.home.root / "settings.yaml").write_text(
        "keeper:\n- {connection: appserver, command: ~/taskloom/taskloom, home: ~/.taskloom}\n")
    with service_on(win):
        says(win, qtbot, "1 scheduled")
        assert [(row.under, row.name) for row in listed(win, qtbot)] == [("Waiting", waits.stem)]
    tip = re.sub(r"<[^>]+>", "", win.running_flows.toolTip())
    assert "this computer" in tip and "server" in tip, tip


# --- a flow whose file is gone, a choice in the list, many flows, a long name ----------------------------------------

@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
def test_a_flow_whose_file_is_gone_says_so_and_the_list_still_opens(win, qtbot, tmp_path):
    """You delete (or move) the file of a flow that runs and of one that is scheduled: each row says that its file is
    gone, and the other flows are listed as ever."""
    going, waiting = held(tmp_path / "going.yaml"), scheduled(win, tmp_path / "waiting.yaml")
    scheduled(win, tmp_path / "there.yaml")
    with service_on(win), from_a_terminal(win, going):
        qtbot.waitUntil(lambda: running_run(win, going) is not None, timeout=STARTED)
        going.unlink()
        waiting.unlink()
        says(win, qtbot, "1 running · 2 scheduled")
        found = listed(win, qtbot)
    assert names(found, "Running now") == ["going"] and names(found, "Waiting") == ["there", "waiting"]
    assert re.search(GONE, the_row(found, "going").says) and "running since" in the_row(found, "going").says
    assert re.search(GONE, the_row(found, "waiting").says) and not re.search(A_DATE, the_row(found, "waiting").says)
    assert the_row(found, "there").says == f"next run {next_yearly()}"


@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("wrong", ["blocks: [oops", "cron: every day at two"], ids=["not a flow", "a wrong time"])
def test_a_scheduled_flow_whose_file_has_a_mistake_says_so_and_the_others_stay_listed(win, qtbot, tmp_path, wrong):
    """A scheduled flow's file is broken by hand (it is no flow any more, or its Schedule's time is not one), so the
    scheduler service cannot run it: its row says that and, when you point at it, what is wrong, and gives no time. The
    other flows are listed as ever. Once the file is right again, the row says the next time."""
    broken = scheduled(win, tmp_path / "broken.yaml")
    scheduled(win, tmp_path / "there.yaml")
    right = broken.read_text(encoding="utf-8")
    (as_it_was,) = [line.strip() for line in right.splitlines() if line.strip().startswith("cron:")]
    broken.write_text(right.replace(as_it_was, wrong) if wrong.startswith("cron:") else wrong, encoding="utf-8")
    with service_on(win):
        says(win, qtbot, "2 scheduled")
        found = listed(win, qtbot)
        assert names(found, "Waiting") == ["broken", "there"]
        row = the_row(found, "broken")
        assert "mistake in its file" in row.says and not re.search(A_DATE, row.says), row.says
        assert ("every day at two" if wrong.startswith("cron:") else "line 1") in row.tips, row.tips
        assert the_row(found, "there").says == f"next run {next_yearly()}"

        broken.write_text(right, encoding="utf-8")
        assert eventually(qtbot, lambda: the_row(listed(win, qtbot), "broken").says == f"next run {next_yearly()}",
                          SOON), the_row(listed(win, qtbot), "broken").says


@contextlib.contextmanager
def its_drive_away(flow: Path):
    """The drive the flow is on is not connected: the folder that is on it is not there."""
    away = flow.parent.rename(flow.parent.with_name("away"))
    try:
        yield
    finally:
        away.rename(flow.parent)


@contextlib.contextmanager
def closed_to_reading(flow: Path):
    """You may not read the flow's file (on Windows: another program that has just written it holds it)."""
    if os.name == "nt":
        flow.touch()
    locked = Unreadable(flow)
    try:
        yield
    finally:
        locked.release()


@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("taken_away, why", [(its_drive_away, "there is no folder {folder}"), (closed_to_reading, "")],
                         ids=["its drive is not connected", "no permission"])
def test_a_scheduled_flow_whose_file_cannot_be_read_now_says_so_and_what_to_do(win, qtbot, tmp_path, taken_away, why):
    """The drive of a scheduled flow is no longer connected, or you may no longer read its file: its row says that the
    file cannot be read now and what to check, not that it is gone nor that it has a mistake; when you point at it, it
    says which file, why, and what to do. The other flows are listed as ever. The editor opened again meanwhile says the
    same. Once the file can be read again, the row says the next time."""
    (tmp_path / "share").mkdir()
    flow = scheduled(win, tmp_path / "share" / "far.yaml")
    scheduled(win, tmp_path / "there.yaml")
    comes = f"next run {next_yearly()}"

    def far() -> Row:
        return the_row(listed(win, qtbot), "far")

    with service_on(win):
        says(win, qtbot, "2 scheduled")
        assert eventually(qtbot, lambda: far().says == comes, SOON), far().says
        with taken_away(flow):
            assert eventually(qtbot, lambda: far().says != comes, SOON), "it still says its next time"
            found = listed(win, qtbot)
            row = the_row(found, "far")
            assert row.under == "Waiting"
            assert row.says == "its file cannot be read now: check its drive and permissions"
            tip = html.unescape(re.sub(r"<[^>]+>", "", row.labels[-1].toolTip()))
            assert str(flow) in tip and why.format(folder=flow.parent) in tip, tip
            assert all(word in tip for word in ("connect", "permissions", "scheduled.yaml")), tip
            assert the_row(found, "there").says == comes
            assert win.running_flows.text() == "2 scheduled"

            second = open_the_editor(qtbot, win.home)  # (it has never read the file)
            says(second, qtbot, "2 scheduled")
            assert the_row(listed(second, qtbot), "far").says == row.says
            second.close()
        assert eventually(qtbot, lambda: far().says == comes, SOON), far().says


@pytest.mark.invariant("RF-2")
def test_a_scheduled_flow_whose_path_holds_a_nul_says_why_and_the_flows_after_it_stay_listed(win, qtbot, tmp_path):
    """scheduled.yaml lists, between two scheduled flows, one whose path holds a character no path may hold (a NUL, as
    a hand edit can leave it: \\0 in its quotes). Its row says that the scheduler service cannot run it, with no time,
    and not that its file is gone; when you point at it, it says which file and that its path holds a null character.
    The flows listed before and after it show their next time, and the button counts all three."""
    scheduled(win, tmp_path / "first.yaml")
    win.home.set_scheduled(tmp_path / "dri\0ve" / "bad.yaml", True)
    scheduled(win, tmp_path / "last.yaml")
    comes = f"next run {next_yearly()}"
    with service_on(win):
        says(win, qtbot, "3 scheduled")
        found = listed(win, qtbot)
    assert names(found, "Waiting") == ["bad", "first", "last"], [(row.under, row.name, row.says) for row in found]
    assert the_row(found, "first").says == comes and the_row(found, "last").says == comes
    row = the_row(found, "bad")
    assert not re.search(A_DATE, row.says) and not re.search(GONE, row.says), row.says
    tip = html.unescape(re.sub(r"<[^>]+>", "", row.labels[-1].toolTip()))
    assert "bad.yaml" in tip and "null" in tip.lower(), tip


@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("name", ["going", "waiting"])
def test_a_click_on_a_row_opens_its_flow(win, qtbot, tmp_path, name):
    """Choose a flow in the list, one that runs or one that waits: it opens in the editor, and the list closes."""
    going, waiting = held(tmp_path / "going.yaml"), scheduled(win, tmp_path / "waiting.yaml")
    with service_on(win), from_a_terminal(win, going):
        says(win, qtbot, "1 running · 1 scheduled")
        popup = open_list(win, qtbot)
        click_flow(popup, name)
        assert eventually(qtbot, lambda: win.current is not None and win.current.doc.path == {
            "going": going, "waiting": waiting}[name].resolve())
        assert QApplication.activePopupWidget() is None


def open_on_the_screen(win, qtbot, down_to: int | None = None):
    """Open the list of a window that is on the screen down to its bottom (a test's can be larger than the screen), or
    down to `down_to` pixels below the screen's top: all of the list is on the screen too."""
    screen = win.screen().availableGeometry()
    bottom = screen.bottom() + 1 if down_to is None else screen.top() + down_to
    win.move(0, bottom - win.frameGeometry().height())
    popup = open_list(win, qtbot)
    assert screen.contains(popup.frameGeometry()), popup.frameGeometry()
    return popup


@pytest.mark.invariant("RF-2")
def test_a_long_list_scrolls_and_keeps_its_place_while_a_next_time_passes(win, qtbot, tmp_path):
    """31 flows are scheduled, the editor down to 800 pixels below the screen's top: the list stays on the screen and
    scrolls to its last row. You have scrolled halfway when the time of one of them comes: its row says its next time
    instead; the list stays open, where it was, and every row is there at every moment."""
    for n in range(30):
        scheduled(win, tmp_path / f"flow{n:02}.yaml")
    first = (dt.datetime.now() + dt.timedelta(seconds=12)).replace(microsecond=0)
    then = dt.datetime(first.year + 1, 6, 1, 7)
    write_blocks(tmp_path / "moving.yaml", {**once(first, then), "work": printing("hi")}, ["at0.start -> work.after"])
    win.home.set_scheduled((tmp_path / "moving.yaml").resolve(), True)
    with service_on(win):
        says(win, qtbot, "31 scheduled")
        popup = open_on_the_screen(win, qtbot, OFFSCREEN)
        area = next((a for a in [popup, *popup.findChildren(QAbstractScrollArea)]
                     if isinstance(a, QAbstractScrollArea) and a.verticalScrollBar().maximum() > 0), None)
        assert area is not None, "the list of 31 flows does not scroll"
        bar, view = area.verticalScrollBar(), area.viewport()
        bar.setValue(bar.maximum())
        last = rows(popup)[-1].labels[0]
        assert view.rect().contains(QRect(last.mapTo(view, QPoint(0, 0)), last.size())), "its last row is out of reach"

        middle = bar.maximum() // 2
        bar.setValue(middle)
        assert the_row(rows(popup), "moving").says == f"next run {first:%Y-%m-%d %H:%M:%S}"
        seen = set()

        def moved_on() -> bool:
            found = rows(popup) if popup.isVisible() else []
            seen.add((len(found), bar.value()))
            return bool(found) and the_row(found, "moving").says == f"next run {then:%Y-%m-%d %H:%M:%S}"

        assert eventually(qtbot, moved_on, 12_000 + SOON), the_row(rows(popup), "moving").says
        qtbot.wait(2_500)  # (the editor looks again)
        assert moved_on() and seen == {(31, middle)}, seen
        popup.close()


@pytest.mark.invariant("RF-2")
def test_a_very_long_name_leaves_room_for_what_the_row_says(win, qtbot, tmp_path):
    """A flow with a name of 100 letters waits for its time: the list is no wider than the screen, its next time is on
    screen whole, and the whole name can be read, in the row or its tooltip."""
    name = "monthly_" * 12 + "load"
    scheduled(win, tmp_path / f"{name}.yaml")
    with service_on(win):
        says(win, qtbot, "1 scheduled")
        (row,) = rows(popup := open_on_the_screen(win, qtbot))
        text = row.labels[-1]
        assert text.text() == f"next run {next_yearly()}"
        assert text.visibleRegion().boundingRect().size() == text.size()  # none of it under the list's edge
        assert text.width() >= text.sizeHint().width() or text.wordWrap(), (text.width(), text.sizeHint().width())
        assert name in f"{row.name}\n{row.tips}", row
        popup.close()


# --- the button's text (RF-3) ----------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-3")
def test_the_button_counts_the_running_and_the_scheduled_flows(win, qtbot, tmp_path):
    """Nothing runs or is scheduled; then five flows are scheduled; then two more run; then only those two."""
    says(win, qtbot, NONE, 5_000)
    flows = [scheduled(win, tmp_path / f"timed{n}.yaml") for n in range(5)]
    says(win, qtbot, "5 scheduled")
    with from_a_terminal(win, held(tmp_path / "one.yaml"), held(tmp_path / "two.yaml")):
        says(win, qtbot, "2 running · 5 scheduled")
        found = listed(win, qtbot)
        assert names(found, "Running now") == ["one", "two"]
        assert names(found, "Waiting") == [flow.stem for flow in flows]
        assert [row.under for row in found] == ["Running now"] * 2 + ["Waiting"] * 5  # those that run first
        for flow in flows:
            win.home.set_scheduled(flow.resolve(), False)
        says(win, qtbot, "2 running")


# --- it shows by itself (RF-4) ---------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-4")
def test_runs_and_schedules_come_and_go_within_3_seconds_without_a_click(win, qtbot, tmp_path):
    """You keep the list open. A run starts in a terminal, a flow is scheduled, the run ends, the flow is taken off:
    each time the list and the button say so within 3 seconds."""
    scheduled(win, tmp_path / "always.yaml")
    going, later = held(tmp_path / "going.yaml"), tmp_path / "later.yaml"
    with service_on(win):
        says(win, qtbot, "1 scheduled")
        popup = open_list(win, qtbot)

        def shows(text: str, running: list[str], waiting: list[str]):
            def now():
                found = rows(popup)
                return win.running_flows.text(), names(found, "Running now"), names(found, "Waiting")
            assert eventually(qtbot, lambda: now() == (text, running, waiting), SOON), now()
            assert popup.isVisible()

        shows("1 scheduled", [], ["always"])
        with from_a_terminal(win, going):
            qtbot.waitUntil(lambda: running_run(win, going) is not None, timeout=STARTED)
            run_id = running_run(win, going)
            shows("1 running · 1 scheduled", ["going"], ["always"])
            scheduled(win, later)
            shows("1 running · 2 scheduled", ["going"], ["always", "later"])
            let_go(going)
            qtbot.waitUntil(lambda: recorded(win, "status", run_id) != "running", timeout=STARTED)
            shows("2 scheduled", [], ["always", "later"])
        win.home.set_scheduled(later.resolve(), False)
        shows("1 scheduled", [], ["always"])
        popup.close()


# --- a run you may not look into (RF-5) ------------------------------------------------------------------------------

@contextlib.contextmanager
def closed_to_you(pid: int):
    """The process `pid` as another user's on Windows: its list of who may do what with it is empty, so no program may
    look into it. An administrator's right to do so all the same (SeDebugPrivilege) is put aside meanwhile."""
    from ctypes import byref, sizeof, wintypes

    class Privilege(ctypes.Structure):  # TOKEN_PRIVILEGES with one privilege
        _fields_ = [("count", wintypes.DWORD), ("low", wintypes.DWORD), ("high", wintypes.LONG),
                    ("attributes", wintypes.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    advapi32.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD,
                                               ctypes.c_void_p, ctypes.c_void_p]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi32.SetKernelObjectSecurity.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]

    def done(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return ok

    process = done(kernel32.OpenProcess(0x40000, False, pid))  # WRITE_DAC
    nobody = ctypes.c_void_p()
    done(advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:P", 1, byref(nobody), None))
    done(advapi32.SetKernelObjectSecurity(process, 4, nobody))  # DACL_SECURITY_INFORMATION
    kernel32.LocalFree(nobody)
    kernel32.CloseHandle(process)
    token, aside, before, size = wintypes.HANDLE(), Privilege(count=1), Privilege(), wintypes.DWORD()
    done(advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x28, byref(token)))  # adjust and query privileges
    done(advapi32.LookupPrivilegeValueW(None, "SeDebugPrivilege", byref(aside, Privilege.low.offset)))
    done(advapi32.AdjustTokenPrivileges(token, False, byref(aside), sizeof(before), byref(before), byref(size)))
    try:
        assert not kernel32.OpenProcess(0x1000, False, pid), "Windows still lets this program look into the process"
        yield
    finally:
        if before.count:  # (it was on)
            advapi32.AdjustTokenPrivileges(token, False, byref(before), 0, None, None)
        kernel32.CloseHandle(token)


@pytest.mark.invariant("RF-5")
@pytest.mark.skipif(sys.platform != "win32", reason="on Windows a process can refuse to be looked into")
def test_a_run_you_may_not_look_into_is_running_not_crashed(win, qtbot, tmp_path):
    """A run goes on in a process of another user, which Windows does not let the editor look into: it is listed as
    running, and its run history does not say that it crashed."""
    flow = held(tmp_path / "theirs.yaml")
    with from_a_terminal(win, flow):
        qtbot.waitUntil(lambda: running_run(win, flow) is not None, timeout=STARTED)
        run_id = running_run(win, flow)
        with closed_to_you(recorded(win, "pid", run_id)):
            qtbot.wait(5_000)  # (the editor looks every 2 s)
            assert recorded(win, "status", run_id) == "running"
            assert win.running_flows.text() == "1 running"
            assert names(listed(win, qtbot), "Running now") == ["theirs"]
        let_go(flow)
        qtbot.waitUntil(lambda: recorded(win, "status", run_id) != "running", timeout=STARTED)
        assert recorded(win, "status", run_id) == "success"
