"""What the scheduler service must always do and does not do yet (docs/promises/scheduler.yaml) with a run of a flow
(Overlap skip) going a few seconds before the flow's next time: no run's process is started for that time before it
(SCH-5); when the service stops before that time and is back after it, the time follows Misfire (SCH-9, SCH-11); and
when you click Proceed to turn the service off before that time, it does not begin, and it is a missed time when you
turn the service on again (SCH-4, SCH-9). Also: a run going from an earlier service counts as going whatever its
numbers (SCH-11, SCH-12); the editor tells you when it cannot forget a schedule you turned off (SCH-10); and a check of
the service that fails never stops it, headless or with its tray icon, and is told once (SCH-14, charter C10).

The times use the service's checks (Scheduler.tick) at chosen clock times, each service made as `taskloom scheduler`
makes it (the Taskloom folder's lock first, held while it lives: FakeRuns.service), with each run's process replaced at
the process boundary by a stand-in that claims its time at this PC's clock as the real run does (Runs). A service that
is killed is one that checks no more and has let go of the lock. Turning the service off is sent as the dialog's
Proceed sends it (request_turn_off). The editor is the real window; the failing check is in the real `taskloom
scheduler --headless`, and in the tray service (`taskloom scheduler` with its tray icon) in this process."""

import contextlib
import datetime as dt
import gc
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskloom import cli  # noqa: E402
from taskloom.cli import EXIT_CANCELLED  # noqa: E402
from taskloom.config import Home  # noqa: E402
from taskloom.flow import load_flow, real_path  # noqa: E402
from taskloom.history import History  # noqa: E402
from taskloom.history import connect as history_connect  # noqa: E402
from taskloom.scheduler import NOT_DUE, request_turn_off, set_paused  # noqa: E402
from tests.test_paths_editor_editing import field, select_only  # noqa: E402
from tests.test_paths_scheduler import heartbeat  # noqa: E402
from tests.test_scheduler_mistakes_and_counts import checks_on, headless, printed, python_words, told  # noqa: E402
from tests.test_scheduler_new_promises import (HOURLY, REAL_POPEN, FakeRun, FakeRuns, Said, begins,  # noqa: E402
                                               claim_its_time, clock_shows, drain, flow_yaml, hhmm, instant, pump, says, schedule,
                                               run_command_line, tray_service, utc, wait_until)
from tests.test_scheduler_start_at import stop_service  # noqa: E402

UTC = dt.timezone.utc
TODAY = dt.date(2026, 1, 5)
YEARLY = {"cron": "0 2 1 1 *"}  # (its time never comes in a test)


def clock(text: str) -> dt.datetime:
    """That time of day on TODAY (HH:MM or HH:MM:SS), on this PC's clock."""
    return dt.datetime.combine(TODAY, dt.time.fromisoformat(text))


def one_off(moment: dt.datetime, misfire: str = "run_once") -> dict:
    """A Schedule block's config for the one-off time `moment` (to the second, on this PC's clock)."""
    return {"at": f"{moment:%Y-%m-%d %H:%M:%S}", "misfire": misfire}


# --- stand-ins for run processes -------------------------------------------------------------------------------------

class Run(FakeRun):
    """FakeRun (see there), which claims at this PC's clock as the test has it (Runs.clock): a run whose time has
    passed by then claims it then, as `taskloom run --start-at` claims a time that has passed at once. One asked to
    stop (on its stdin) before it began ends without beginning and records nothing, as the real one does. One of a
    flow in Runs.speaking says what the real run says as it begins (said_it_began). The next one of a flow in
    Runs.loading is still loading until the test says it has loaded (reach_its_time): its process waits meanwhile."""

    def __init__(self, args: list[str], runs: "Runs", home: Path):
        super().__init__(args, runs, home)
        if self.flow in runs.speaking:
            self.stdout = Said()

    def reach_its_time(self) -> bool:
        self.reached = True
        if "cancel" in self.stdin.getvalue():
            self.not_begun = "stopped before it began"
            self.end(EXIT_CANCELLED)
            return False
        due = instant(self.start_at)[0]
        now = self._runs.clock.astimezone(UTC) if self._runs.clock else due
        self.not_begun = claim_its_time(self.args, self.home, max(due, now))
        if self.not_begun:
            self.stdout.say(f"not begun: {self.not_begun}\n")
            self.end(NOT_DUE)
            return False
        self.stdout.say(*self.beginning)
        return True

    def poll(self):
        if self.returncode is None and not self.reached and not self.waits:
            self.reach_its_time()  # (asked to stop before it: it ends without beginning)
        return super().poll()


class Runs(FakeRuns):
    def __init__(self):
        super().__init__()
        self.clock: dt.datetime | None = None  # this PC's clock now: the clock of the service's latest check
        self.speaking: set[str] = set()
        self.loading: set[str] = set()

    def popen(self, args, *rest, **kwargs):
        if not (isinstance(args, list) and "run" in map(str, args) and "--start-at" in map(str, args)):
            return REAL_POPEN(args, *rest, **kwargs)
        run = Run([str(a) for a in args], self, Path((kwargs.get("env") or os.environ)["TASKLOOM_HOME"]))
        if run.flow in self.loading:
            self.loading.discard(run.flow)
            self.holding.add(run.flow)  # (its process goes on until it has loaded)
            run.waits = True
        self.started.append(run)
        return run


@pytest.fixture
def fake_runs(monkeypatch) -> Runs:
    runs = Runs()
    monkeypatch.setattr(subprocess, "Popen", runs.popen)
    yield runs
    runs.end()


def check(service, runs: Runs, now: dt.datetime):
    """The service checks at `now` until nothing new starts for 3 checks in a row (see drain)."""
    runs.clock = now
    drain(service, now, runs)


def for_time(runs: list[FakeRun], moment: dt.datetime) -> list[FakeRun]:
    """The runs started for the time `moment` (their --start-at)."""
    return [r for r in runs if instant(r.start_at)[0] == moment.astimezone(UTC)]


def about(told_you: list[str], flow: str) -> list[str]:
    return [t for t in told_you if flow in t]


def a_run_going_at_t0_and_a_check_before_t(runs: Runs, home: Path, told_you: list, t0: dt.datetime, t: dt.datetime):
    """A service (made as `taskloom scheduler` makes one) has started nightly's run for its one-off time t0, which goes
    on (its flow is held), and has checked 5 s before nightly's next one-off time t: no run's process is started for t
    before t (SCH-5). The service."""
    runs.holding.add("nightly")
    service = runs.service(home, lambda title, message: told_you.append(f"{title}: {message}"))
    for moment in (t0 - dt.timedelta(seconds=10), t0 - dt.timedelta(seconds=4), t0):
        check(service, runs, moment)
    assert begins(runs.of("nightly")) == utc([t0]), f"nightly's run for {t0:%H:%M:%S} did not begin: {told_you}"
    check(service, runs, t - dt.timedelta(seconds=5))
    assert for_time(runs.of("nightly"), t) == [], (
        f"a run's process was started 5 s before its time {t:%H:%M:%S} while nightly's run for {t0:%H:%M:%S} went")
    return service


# --- SCH-9, SCH-11: a run of the flow going, and the service killed before the flow's next time ---------------------

@pytest.mark.invariant("SCH-5")
@pytest.mark.invariant("SCH-9")
@pytest.mark.invariant("SCH-11")
def test_a_time_with_a_run_of_its_flow_going_does_not_run_when_the_service_is_back_over_2_minutes_after_it(env,
                                                                                                         fake_runs):
    """nightly (Overlap skip) has the one-off times T0 07:00:00 and T 07:00:14 (Misfire Skip). Its run for T0 goes on
    past T (until 07:00:20); the service checks 5 s before T (no run's process is started for T then), and is killed 3
    s before T; a new one starts 130 s after T. No run begins for T: a run of nightly was going at T (Overlap skip), and
    T is more than 2 minutes late (Misfire Skip). You are told that T was skipped or missed."""
    t0, t = clock("07:00:00"), clock("07:00:14")
    schedule(env.home, env.root, {"nightly": flow_yaml(one_off(t0), one_off(t, misfire="skip"))})
    told_you = []
    a_run_going_at_t0_and_a_check_before_t(fake_runs, env.home, told_you, t0, t)
    # (killed 3 s before T: it checks no more; its run for T0 ends at 07:00:20, before the next service starts)
    fake_runs.holding.discard("nightly")
    back = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(back, fake_runs, t + dt.timedelta(seconds=130))

    assert begins(fake_runs.of("nightly")) == utc([t0]), (
        f"back 130 s after T ({t:%H:%M:%S}, Misfire Skip, a run of nightly going at T), runs began for "
        f"{begins(fake_runs.of('nightly'))}, not only T0's: T ran more than 2 minutes late; told: {told_you}")
    assert [m for m in about(told_you, "nightly") if re.search(r"skip|miss", m, re.IGNORECASE)], \
        f"not told that nightly's {t:%H:%M:%S} was skipped or missed: {told_you}"


@pytest.mark.invariant("SCH-9")
@pytest.mark.invariant("SCH-11")
def test_run_once_runs_only_the_latest_time_when_the_service_is_back_after_a_run_of_the_flow_went_before_it(env,
                                                                                                    fake_runs):
    """minutely runs every minute (Overlap skip, Misfire Run once: the defaults), each run lasting about 57 s. The
    service first sees it at 07:00:00 and runs it then; it checks 4 s before 07:01:00, while that run is still going.
    The service is killed 3 s before 07:01:00 (the run ends 2 s before it) and a new one
    starts at 07:03:10: 07:01:00, 07:02:00 and 07:03:00 came while no service was on. Run once runs one run, for the
    latest, 07:03:00, and you are not told that it was skipped as the previous run was still going."""
    schedule(env.home, env.root, {"minutely": flow_yaml({"every": "1 minute"})})
    told_you = []
    fake_runs.holding.add("minutely")
    before = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(before, fake_runs, clock("07:00:00"))
    check(before, fake_runs, clock("07:00:56"))
    assert begins(fake_runs.of("minutely")) == utc([clock("07:00:00")]) and fake_runs.started[-1].returncode is None, \
        f"not arranged: minutely's first run did not begin at 07:00:00 and go on: {told_you}"
    fake_runs.holding.discard("minutely")  # (killed at 07:00:57; the run ends at 07:00:58)
    back = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(back, fake_runs, clock("07:03:10"))

    ran = begins(fake_runs.of("minutely"))[1:]
    assert ran == utc([clock("07:03:00")]), (
        f"back at 07:03:10 (07:01:00, 07:02:00 and 07:03:00 came while no service was on; Run once), runs began for "
        f"{ran}, not one for the latest, 07:03:00; told: {told_you}")
    still_going = [m for m in told_you if "still going" in m]
    assert still_going == [], f"the latest time was skipped as the previous run still going: {still_going}"


# --- SCH-9: the PC asleep while a run's program loads ----------------------------------------------------------------

@pytest.mark.invariant("SCH-5")
@pytest.mark.invariant("SCH-9")
@pytest.mark.parametrize("misfire, runs", [("skip", []), ("run_once", ["07:00:00"])], ids=["Skip", "Run once"])
def test_a_run_whose_program_loads_as_the_pc_sleeps_follows_misfire_when_the_pc_wakes(env, fake_runs, misfire, runs):
    """nightly's one-off time 07:00:00 comes and the service starts its run. While its program loads, the PC sleeps
    until 08:00:00; then the run's program has loaded, and the service checks. 07:00:00 was missed while the PC was
    asleep (an hour late), so it follows Misfire (SCH-9): Skip runs none of it and tells you it was missed; Run once
    runs it, once."""
    schedule(env.home, env.root, {"nightly": flow_yaml(one_off(clock("07:00:00"), misfire=misfire))})
    told_you = []
    service = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(service, fake_runs, clock("06:59:30"))
    fake_runs.clock = clock("07:00:00")
    with clock_shows(clock("07:00:00")):  # (this PC's clock, as every process reads it)
        service.tick(clock("07:00:00"))  # its run's process starts: its program loads
    assert [r.reached for r in fake_runs.of("nightly")] == [False], f"not arranged: {told_you}"
    check(service, fake_runs, clock("08:00:00"))  # the PC wakes: the program has loaded, and the service checks
    check(service, fake_runs, clock("08:00:05"))

    assert begins(fake_runs.of("nightly")) == utc([clock(t) for t in runs]), (
        f"07:00:00 ({misfire}) was missed while the PC slept until 08:00:00, yet runs began for "
        f"{begins(fake_runs.of('nightly'))}, not {runs}; told: {told_you}")
    if misfire == "skip":
        assert [m for m in about(told_you, "nightly") if re.search(r"miss", m, re.IGNORECASE)], \
            f"not told that nightly's 07:00:00 was missed: {told_you}"


@pytest.mark.invariant("SCH-9")
@pytest.mark.invariant("SCH-11")
@pytest.mark.parametrize("misfire, overlap, ran", [
    ("skip", "skip", ["10:00"]), ("run_once", "skip", ["10:00"]),
    ("catch_up", "skip", ["07:00", "08:00", "09:00", "10:00"]), ("run_once", "queue", ["10:00"])],
    ids=["Skip", "Run once", "Catch up", "Run once, Overlap queue"])
def test_a_run_whose_program_still_loads_as_the_pc_wakes_is_stopped_then_its_times_follow_misfire(env, fake_runs,
                                                                                                 misfire, overlap, ran):
    """hourly runs at minute 0 (Overlap skip, or queue). At 07:00:00 the service starts its run's process; while its
    program loads, the PC sleeps, and on waking the service checks at 10:00:30, before that program has claimed its
    time. It can never begin (it is still loading more than 2 minutes after its process started), so the service asks
    it to stop (on its stdin) and decides none of hourly's times until it has ended, at 10:00:31. Then 07:00 to 10:00
    follow Misfire (SCH-9): Skip runs 10:00 (less than 2 minutes late) and tells you 3 were missed; Run once runs
    10:00; Catch up runs each, oldest first. No run began before 10:00, so none is skipped as the previous run still
    going (SCH-11)."""
    schedule(env.home, env.root, {"hourly": flow_yaml({"cron": "0 * * * *", "misfire": misfire}, overlap=overlap)})
    told_you = []
    service = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(service, fake_runs, clock("06:59:30"))
    fake_runs.loading.add("hourly")
    check(service, fake_runs, clock("07:00:00"))  # 07:00's run's process starts: its program loads
    (program,) = fake_runs.of("hourly")
    assert not program.reached and program.returncode is None, f"not arranged: {told_you}"
    check(service, fake_runs, clock("10:00:30"))  # the PC wakes, and the service checks: the program still loads
    asked_to_stop = "cancel" in program.stdin.getvalue()
    fake_runs.clock = clock("10:00:31")  # the program has loaded (asked to stop, it ends without beginning)
    if program.returncode is None:
        program.reach_its_time()
    fake_runs.holding.discard("hourly")
    for moment in ("10:00:45", "10:01:00"):
        check(service, fake_runs, clock(moment))

    assert program.not_begun is not None, f"07:00's run, its program loading 07:00:00 to 10:00:31, began: {told_you}"
    ran_for = begins(fake_runs.of("hourly"))
    assert ran_for == utc([clock(t) for t in ran]), (
        f"the PC slept from 07:00 to 10:00:30 while 07:00's program loaded ({misfire}, Overlap {overlap}): runs began "
        f"for {ran_for}, not {ran}; told: {told_you}")
    if misfire == "skip":
        missed = [m for m in about(told_you, "hourly") if re.search(r"miss", m, re.IGNORECASE)]
        assert [m for m in missed if says(m, 3)], f"not told that 3 runs of hourly were missed: {told_you}"
    still_going = [m for m in told_you if "still going" in m]
    assert still_going == [], f"a time was skipped as the previous run still going, yet none began: {still_going}"
    assert asked_to_stop, ("at 10:00:30, 07:00's program, still loading since 07:00:00, was not asked to stop (on its "
                           "stdin): one that never loads would hold hourly for ever")


@pytest.mark.invariant("SCH-9")
def test_a_run_that_began_just_before_the_pc_slept_is_not_stopped_when_it_wakes(env, fake_runs):
    """hourly runs at minute 0 (Overlap skip). At 07:00:00 the service starts its run's process; at 07:01:50 its program
    has loaded, claims its time and begins (its saved row is gone), and is about to say so when the PC sleeps. On
    waking, the service checks at 10:00:30, before it has heard that the run began. That run has claimed its time: it
    is not asked to stop and goes on, and 07:00 runs once."""
    schedule(env.home, env.root, {"hourly": flow_yaml({"cron": "0 * * * *"})})
    told_you = []
    service = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(service, fake_runs, clock("06:59:30"))
    fake_runs.loading.add("hourly")
    check(service, fake_runs, clock("07:00:00"))  # 07:00's run's process starts: its program loads
    (run,) = fake_runs.of("hourly")
    fake_runs.clock = clock("07:01:50")
    run.beginning = []  # (it has not said yet that it began)
    assert run.reach_its_time(), f"not arranged: 07:00's run did not begin at 07:01:50: {run.not_begun}"
    check(service, fake_runs, clock("10:00:30"))  # the PC wakes, and the service checks
    run.stdout.say(json.dumps({"event": "run_started", "run_id": 10 ** 6}) + "\n")  # it says it began
    for moment in ("10:00:45", "10:01:00"):
        check(service, fake_runs, clock(moment))

    assert "cancel" not in run.stdin.getvalue(), (
        f"07:00's run, begun at 07:01:50 (its row gone), was asked to stop when the PC woke at 10:00:30: "
        f"{run.stdin.getvalue()!r}; told: {told_you}")
    assert run.returncode is None, f"07:00's run, begun at 07:01:50, did not go on: it ended ({run.returncode})"
    ran = begins(for_time(fake_runs.of("hourly"), clock("07:00")))
    assert ran == utc([clock("07:00")]), f"07:00 did not run once: runs began for it {ran}; told: {told_you}"


@pytest.mark.invariant("SCH-9")
def test_a_run_whose_claim_is_being_written_as_the_pc_wakes_is_not_stopped(env, fake_runs):
    """hourly runs at minute 0 (Overlap skip). At 07:00:00 the service starts its run's process. At 07:01:50 its
    program has loaded and claims its time: it has read the clock and taken its saved row, and the PC sleeps before
    that is written (the claim's transaction is still open). On waking, the service checks at 10:00:30; the claim is
    written half a second after that check begins. That run has claimed its time: it is not asked to stop and goes on,
    and 07:00 runs once."""
    schedule(env.home, env.root, {"hourly": flow_yaml({"cron": "0 * * * *"})})
    told_you = []
    service = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(service, fake_runs, clock("06:59:30"))
    fake_runs.loading.add("hourly")
    check(service, fake_runs, clock("07:00:00"))  # 07:00's run's process starts: its program loads
    (run,) = fake_runs.of("hourly")
    arguments = run_command_line(run.args, env.home)  # (its claim, as `taskloom run` makes it: History.start_run)
    claim = cli._claim(Home(env.home), load_flow(real_path(Path(arguments.flow))), arguments,
                       dt.datetime.fromisoformat(arguments.start_at))
    db = history_connect(Home(env.home).history_db)
    with clock_shows(clock("07:01:50")), contextlib.redirect_stderr(io.StringIO()):
        db.execute("BEGIN IMMEDIATE")
        try:
            claim(db)  # it takes its row (not written yet)
        except SystemExit:
            db.rollback()
            db.close()
            pytest.fail("not arranged: 07:00's run could not claim its time at 07:01:50")
    run.reached = True
    checking, wrote = threading.Event(), []

    def written():  # half a second after the check begins, the claim is written, and the run says it began
        checking.wait(30)
        time.sleep(0.5)
        db.commit()
        db.close()
        run.stdout.say(json.dumps({"event": "run_started", "run_id": 10 ** 6}) + "\n")
        wrote.append(True)

    claiming = threading.Thread(target=written, daemon=True)
    claiming.start()
    checking.set()
    check(service, fake_runs, clock("10:00:30"))  # the PC wakes, and the service checks
    claiming.join(30)
    assert wrote, "not arranged: the claim was not written, or the run did not say it began"
    for moment in ("10:00:45", "10:01:00"):
        check(service, fake_runs, clock(moment))

    assert "cancel" not in run.stdin.getvalue(), (
        f"07:00's run, its claim being written as the service checked at 10:00:30, was asked to stop: "
        f"{run.stdin.getvalue()!r}; told: {told_you}")
    assert run.returncode is None, f"07:00's run, which claimed its time, did not go on: it ended ({run.returncode})"
    ran = begins(for_time(fake_runs.of("hourly"), clock("07:00")))
    assert ran == utc([clock("07:00")]), f"07:00 did not run once: runs began for it {ran}; told: {told_you}"


# --- SCH-4: turning the service off a few seconds before a time, with a run of its flow going --------------------------

@pytest.mark.invariant("SCH-4")
@pytest.mark.invariant("SCH-9")
@pytest.mark.parametrize("misfire, runs_when_on", [("skip", False), ("run_once", True)], ids=["Skip", "Run once"])
def test_a_time_after_proceed_does_not_begin_and_is_a_missed_time_when_on_again(env, fake_runs, misfire,
                                                                                runs_when_on):
    """nightly (Overlap skip) has the one-off times T0 07:00:00 and T 07:00:15. Its run for T0 goes on until 07:00:12;
    the service checks 5 s before T. At 07:00:10.5, 4.5 s before T, you turn the service off and choose Let it finish
    for nightly (the turn-off dialog lists it, its run going) and click Proceed. Once you click Proceed nothing new
    starts: no run begins for T (it is not a run waiting its turn), and the service turns off once T0's run is done.
    You turn the service on again at 07:02:45, 150 s after T: T came while the service was off, so it is a missed time,
    as its Misfire says: Skip runs none, and tells you 1 was missed; Run once runs it, once."""
    t0, t = clock("07:00:00"), clock("07:00:15")
    paths = schedule(env.home, env.root, {"nightly": flow_yaml(one_off(t0), one_off(t, misfire=misfire))})
    told_you = []
    service = a_run_going_at_t0_and_a_check_before_t(fake_runs, env.home, told_you, t0, t)
    request_turn_off(Home(env.home), {str(paths["nightly"]): "finish"})  # Proceed, at 07:00:10.5
    check(service, fake_runs, clock("07:00:11"))
    fake_runs.holding.discard("nightly")  # T0's run ends at 07:00:12
    for second in range(12, 31):
        check(service, fake_runs, clock(f"07:00:{second}"))
        if service.off:
            break
    after_proceed = begins(fake_runs.of("nightly"))

    assert after_proceed == utc([t0]), (
        f"after Proceed (Let it finish for nightly, 4.5 s before T {t:%H:%M:%S}), runs began for {after_proceed}: "
        f"something new started; told: {told_you}")
    assert service.off, "the service did not turn off once the run you let finish was done"

    set_paused(Home(env.home), False)  # you turn the service on again
    back = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    check(back, fake_runs, t + dt.timedelta(seconds=150))
    ran = begins(fake_runs.of("nightly"))[1:]
    if runs_when_on:
        assert ran == utc([t]), (f"turned on again 150 s after T, Run once did not run T once: runs began for {ran}; "
                                 f"told: {told_you}")
    else:
        assert ran == [], f"turned on again 150 s after T, Skip ran {ran}; told: {told_you}"
        missed = [m for m in about(told_you, "nightly") if re.search(r"missed", m, re.IGNORECASE)]
        assert [m for m in missed if says(m, 1)], f"not told that 1 run of nightly (T) was missed: {told_you}"


# --- SCH-11, SCH-12: a run going from an earlier service, whose numbers match this one's run's -----------------------

def said_it_began(home: Path, run: FakeRun, path: Path, run_id: int | None = None) -> int:
    """The stand-in's run begins as `taskloom run` begins one: it records itself in the run history (running, its
    process, the moment it began, its Schedule block, that the service started it) and says its run's id (`run_id`:
    the id chosen for it there). Its id; once this returns, the service has taken in what it said."""
    record = History(home / "history.db")
    try:
        own = record.start_run(run.flow, str(real_path(path)), {}, dt.datetime.now().isoformat(),
                               started_by=run.block or "", schedule=run.args[run.args.index("--scheduled") + 1])
    finally:
        record.close()
    run_id = run_id or own
    with contextlib.closing(sqlite3.connect(home / "history.db", timeout=30)) as db:
        db.execute("UPDATE runs SET id=?, pid=?, began=? WHERE id=?", (run_id, run.pid, time.time(), own))
        db.commit()
    run.stdout.say(json.dumps({"event": "run_started", "run_id": run_id}) + "\n")
    return run_id


def earlier_run_began(home: Path, path: Path, pid: int, run_id: int | None = None):
    """nightly's run that a service before this one started at its time, still loading as this one started, begins
    now: it records itself in the run history as a run does as it begins; its process is `pid` (`run_id`: the id
    chosen for it there)."""
    record = History(home / "history.db")
    try:
        own = record.start_run("nightly", str(real_path(path)), {}, dt.datetime.now().isoformat(), started_by="s1",
                               counts_for=["s1"], schedule=load_flow(real_path(path)).triggers[0].text)
    finally:
        record.close()
    with contextlib.closing(sqlite3.connect(home / "history.db", timeout=30)) as db:
        db.execute("UPDATE runs SET id=?, pid=?, began=? WHERE id=?", (run_id or own, pid, time.time(), own))
        db.commit()


@pytest.mark.invariant("SCH-11")
@pytest.mark.invariant("SCH-12")
@pytest.mark.parametrize("same", ["its run id is our run's process id", "its process id is our run's id"])
@pytest.mark.parametrize("counts", ["Overlap skip", "Max concurrent runs 2"])
def test_a_run_going_from_an_earlier_service_counts_as_going_whatever_its_numbers(env, fake_runs, same, counts):
    """other's run (every 60 minutes: it runs as the service first sees it, at 07:00:30) is going and has begun: it
    has its run id, and its process its process id. Then nightly's run, which a service before this one started (still
    loading as this one started), begins: its run id is the process id of other's run, or its process id is other's
    run id. It counts as going all the same: nightly's time 07:01 (every minute, Overlap skip) is skipped and you are
    told (SCH-11); or, with Max concurrent runs 2, third's time 07:01 does not start while these two go (SCH-12)."""
    overlap = counts == "Overlap skip"
    if not overlap:
        (env.home / "settings.yaml").write_text("max_concurrent_runs: 2\n", encoding="utf-8")
    paths = schedule(env.home, env.root, {
        "other": flow_yaml(HOURLY), "nightly": flow_yaml({"cron": "* * * * *"} if overlap else YEARLY),
        **({} if overlap else {"third": flow_yaml({"cron": "1 7 * * *"})})})
    fake_runs.holding.add("other")
    fake_runs.speaking.add("other")
    told_you = []
    service = fake_runs.service(env.home, lambda title, message: told_you.append(f"{title}: {message}"))
    process = REAL_POPEN([sys.executable, "-c", "import time; time.sleep(120)"])  # (the earlier service's run's)
    try:
        check(service, fake_runs, clock("07:00:30"))
        (other,) = fake_runs.of("other")
        if same == "its run id is our run's process id":
            said_it_began(env.home, other, paths["other"])
            earlier_run_began(env.home, paths["nightly"], process.pid, run_id=other.pid)
        else:
            said_it_began(env.home, other, paths["other"], run_id=process.pid)
            earlier_run_began(env.home, paths["nightly"], process.pid)
        for moment in ("07:00:50", "07:00:56", "07:01:00", "07:01:01"):
            check(service, fake_runs, clock(moment))
        started = [(r.flow, hhmm(r)) for r in fake_runs.started if r.flow != "other"]
    finally:
        process.kill()
        process.wait(timeout=15)

    assert started == [], (f"while nightly's run from the earlier service went ({same}), the service started "
                           f"{started} ({counts}); told: {told_you}")
    if overlap:
        assert [m for m in about(told_you, "nightly") if "skip" in m.lower()], \
            f"not told that nightly's 07:01 was skipped: {told_you}"


# --- SCH-10: a schedule turned off that the editor cannot forget -----------------------------------------------------

@pytest.mark.invariant("SCH-10")
def test_saving_a_flow_whose_schedule_is_turned_off_says_so_when_the_schedule_cannot_be_forgotten(win, tmp_path,
                                                                                                   fake_runs):
    """minutely (every 1 minute) was seen by the service, which then stopped. In the editor you untick its Schedule
    block's Active and save, while the run history cannot be written (it is read-only). The flow is saved, and you
    are told, in plain words, that its schedule change was not applied (as when the list of scheduled flows cannot be
    changed): else, ticked again, the schedule would not start afresh (SCH-10), and nothing would say why."""
    home = win.home
    path = schedule(home.root, tmp_path, {"minutely": flow_yaml({"every": "1 minute"})})["minutely"]
    check(fake_runs.service(home.root), fake_runs, clock("07:00:00"))  # the service sees it
    fake_runs.stop()  # (and stops)
    gc.collect()  # (its hold on the history file goes with it)
    tab = win.open_flow(path)
    select_only(tab, "s1")
    field(win, "Active").setChecked(False)
    database = home.history_db
    database.chmod(0o444)  # the run history cannot be written
    try:
        saved = win.save(tab)
    finally:
        database.chmod(0o644)
    said = [f"{title} {text}" for _, (title, text) in win.message_boxes]
    win.message_boxes.clear()

    assert saved and yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["s1"]["config"].get("active") is False
    told_so = [s for s in said if re.search(r"schedul", s, re.IGNORECASE)
               and re.search(r"\b(not|n't|cannot|could not)\b[^.]*\b(saved|applied|changed|updated|forgotten)\b", s,
                             re.IGNORECASE)]
    assert told_so, (f"saved with Active unticked while the run history could not be written, you were not told that "
                     f"the schedule change was not applied: {said}")
    assert python_words(told_so[0]) == [], f"not in plain words: {told_so[0]}"


# --- SCH-14, charter C10: a check of the headless service that fails ------------------------------------------------

def heartbeat_made_a_folder(home: Path) -> Path:
    """Where the service writes the time of each check (scheduler.heartbeat) is now a folder: it cannot be written."""
    beat = home / "scheduler.heartbeat"
    while True:
        with contextlib.suppress(FileNotFoundError):
            beat.unlink()
        try:
            beat.mkdir()
            return beat
        except FileExistsError:  # (the service has just written it again)
            continue


@pytest.mark.charter("C10")
@pytest.mark.invariant("SCH-14")
def test_the_headless_service_goes_on_checking_after_a_check_fails(env):
    """`taskloom scheduler --headless` is checking (it writes the time of each check to scheduler.heartbeat). For a
    while, that file cannot be written (it is a folder), so its checks fail. The service tells you, in plain words, what
    failed, and goes on: it is still running, and once the file can be written again it goes on checking."""
    log = env.root / "service.log"
    service = headless(env, log)
    try:
        assert wait_until(lambda: heartbeat(env.home) is not None or service.poll() is not None, 30) \
            and service.poll() is None, f"the service did not check:\n{printed(log)}"
        folder = heartbeat_made_a_folder(env.home)
        wait_until(lambda: [m for m in told(log) if "heartbeat" in m.lower()] or service.poll() is not None, 10)
        time.sleep(2)  # (a few more checks fail)
        through_it = service.poll() is None
        folder.rmdir()  # it can be written again
        going_on = through_it and checks_on(env)
        messages = told(log)
    finally:
        stop_service(env, service)

    assert through_it, f"the service stopped as a check failed (its heartbeat file was a folder):\n{printed(log)}"
    failed = [m for m in messages if "heartbeat" in m.lower()]
    assert failed, f"not told what failed (writing scheduler.heartbeat):\n{printed(log)}"
    assert python_words(failed[0]) == [] and "Traceback" not in printed(log), f"not in plain words:\n{printed(log)}"
    assert going_on, f"the service did not go on checking once the file could be written again:\n{printed(log)}"


@pytest.mark.charter("C10")
@pytest.mark.invariant("SCH-14")
def test_the_tray_service_tells_a_failed_check_once_and_goes_on_checking(qapp, qtbot, env, monkeypatch):
    """`taskloom scheduler` with its tray icon is checking (it writes the time of each check to scheduler.heartbeat).
    For a while, that file cannot be written (it is a folder), so its checks fail. As the headless service does, it
    tells you, on its tray icon, in plain words, what failed, once (not at each failing check), shows no traceback,
    and goes on: once the file can be written again, it goes on checking."""
    seen = {}

    def about_it(told_you: list[str]) -> list[str]:
        return [m for m in told_you if "heartbeat" in m.lower()]

    def drive(tray, result):
        if not pump(lambda: heartbeat(env.home) is not None, 15):
            seen["no check"] = True
            return
        folder = heartbeat_made_a_folder(env.home)
        pump(lambda: about_it(result["told"]), 10)
        pump(lambda: False, 3.5)  # (a few more checks fail)
        seen["told"] = list(result["told"])
        folder.rmdir()  # it can be written again
        beats = []
        seen["checks on"] = pump(lambda: (beat := heartbeat(env.home)) is not None and beats.append(beat) is None
                                 and len(set(beats)) >= 3, 10)
        seen["asked to end"] = result["quit"]

    with qtbot.capture_exceptions() as escaped:  # (what a check let escape: in the tray service, a traceback)
        tray_service(monkeypatch, env.home, drive)

    assert "no check" not in seen, "the tray service did not check"
    failed = about_it(seen["told"])
    assert len(failed) == 1, (f"over several failing checks, the tray icon did not tell once what failed (writing "
                              f"scheduler.heartbeat): {seen['told']}")
    assert python_words(failed[0]) == [], f"not in plain words: {failed[0]}"
    assert escaped == [], (f"a failing check let {len(escaped)} errors escape, each a traceback: "
                           f"{[f'{kind.__name__}: {error}' for kind, error, _ in escaped[:2]]}")
    assert seen["checks on"] and seen["asked to end"] is None, \
        f"the tray service did not go on checking once the file could be written again: {seen}"
