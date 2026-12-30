"""The scheduler service and flow files it cannot read (FX-3, FX-4; docs/promises/scheduler.yaml, SCH-4, SCH-13 and
SCH-14): word for word what it tells you, a drive that stops answering and answers again, a run of a flow you took off
the schedule, turning off with a run still waiting its turn, and what asks the drives of the scheduled flows.

Each service is made as `taskloom scheduler` makes one, with stand-ins for its runs' processes, as in
tests/test_scheduler_mutants_state.py. These are the tests for bugs that mutation testing planted in the service and no
test noticed."""

import builtins
import contextlib
import io
import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

import taskloom.scheduler
from taskloom import __version__
from taskloom.config import Home
from taskloom.scheduler import request_turn_off, runs_going
from tests.hung_drive import Drive
from tests.test_scheduler_at_its_time import clock
from tests.test_scheduler_mutants_state import fake_runs, record_run
from tests.test_scheduler_new_promises import HOURLY, begins, clock_shows, flow_yaml, schedule, utc

assert fake_runs  # (a fixture these tests use)
stand_ins = pytest.mark.usefixtures(fake_runs.__name__)

CANNOT_READ = "Scheduled flow cannot be read"
NEWER = (f" (this scheduler is Taskloom {__version__}: if a newer Taskloom saved the flow, restart the scheduler from "
         "it)")
RIGHT_PATH = (" Take its line out of scheduled.yaml in the Taskloom folder, or write the path of its flow file there "
              "without double quotes, e.g. - "
              + (r"C:\flows\nightly.yaml" if os.name == "nt" else "/flows/nightly.yaml"))
TOO_LONG = "its path is too long: the name of a file or a folder can have 255 characters at most."
ON_POSIX = pytest.mark.skipif(sys.platform == "win32", reason="Windows says of such a path that it finds no file there")


@pytest.fixture
def stands(request):
    """The stand-ins for the runs' processes (FakeRuns)."""
    return request.getfixturevalue(fake_runs.__name__)


def tick(service, moment):
    """One check of the service at `moment`, which this PC's clock shows."""
    with clock_shows(moment):
        service.tick(moment)


def listed(home: Path, *paths):
    """These flow files are the scheduled ones, as written by hand into scheduled.yaml."""
    (home / "scheduled.yaml").write_text(yaml.safe_dump({"flows": [str(p) for p in paths]}), encoding="utf-8")


def never(home: Path) -> int:
    """The id of a process that has ended."""
    ended = subprocess.Popen([sys.executable, "-c", ""], cwd=home)
    ended.wait()
    return ended.pid


# --- what you are told of a file that cannot be read -----------------------------------------------------------------

@pytest.mark.invariant("FX-4")
@pytest.mark.parametrize("path, why", [
    pytest.param(lambda folder: folder / "a\0b.yaml",
                 "its path has a null character in it (what \"\\0\" between double quotes means), which no file's path "
                 "can have." + RIGHT_PATH, id="a null character"),
    pytest.param(lambda folder: folder / "flows", "it is a folder, not a flow file." + RIGHT_PATH, id="a folder"),
    pytest.param(lambda folder: folder / f"{'n' * 251}.yaml", TOO_LONG + RIGHT_PATH, id="a name of 256"),
    pytest.param(lambda folder: folder / f"{'n' * 250}.yaml", "there is no such file", id="gone, a name of 255"),
    pytest.param(lambda folder: folder / "gone.yaml", "there is no such file", id="gone"),
    pytest.param(lambda folder: folder / "away" / "nightly.yaml", "there is no folder {folder}", id="its folder gone"),
    pytest.param(lambda folder: folder.joinpath(*["f" * 200] * 30, "nightly.yaml"), TOO_LONG + RIGHT_PATH,
                 id="6,000 characters", marks=ON_POSIX)])
def test_a_flow_that_cannot_be_read_is_told_word_for_word_with_what_to_do(env, stands, path, why):
    """A scheduled flow's path in scheduled.yaml with no flow file there that can be read: the service tells you once,
    with the file's name, its path and why; of a path that can hold no flow file, what to write instead too."""
    folder = env.root.resolve()
    (folder / "flows").mkdir()
    path = path(folder)
    listed(env.home, path)
    told = []
    service = stands.service(env.home, lambda title, message: told.append((title, message)))
    tick(service, clock("10:00:00"))
    tick(service, clock("10:00:01"))
    assert told == [(CANNOT_READ, f"{path.name}: cannot read {path}: {why.format(folder=path.parent)}")]


@pytest.mark.invariant("SCH-14")
@pytest.mark.parametrize("changed, why", [
    (lambda flow: flow.replace("params:", "colour: red\nparams:"), "unknown top-level key 'colour'"),
    (lambda flow: flow.replace("  work1:\n", "  work1:\n    colour: red\n"), "blocks.work1: unknown key 'colour'")])
def test_a_key_this_taskloom_does_not_know_is_told_with_what_to_do_if_a_newer_one_saved_it(env, stands, changed, why):
    """A scheduled flow with a key that this Taskloom does not know, in the flow or in a block, as a newer one may
    write: the service says which key, and to restart the scheduler from the newer Taskloom if one saved the flow."""
    schedule(env.home, env.root, {"nightly": changed(flow_yaml(HOURLY))})
    told = []
    service = stands.service(env.home, lambda title, message: told.append((title, message)))
    tick(service, clock("10:00:00"))
    (title, message), = told
    assert title == CANNOT_READ and message == f"nightly.yaml: {why}{NEWER}"


# --- a drive that does not answer -------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-3")
def test_a_flow_whose_drive_stops_answering_starts_no_run_is_told_once_and_runs_once_it_answers(env, stands,
                                                                                                monkeypatch):
    """nightly runs every 60 minutes; its drive answers at 10:00, and it runs. At 11:00 the drive does not answer: no
    run starts at the check that waits for it. It goes on not answering: you are told, once, that the flow cannot be
    read, and why. It answers again: the run for 11:00 starts. (The service gives a drive 5 seconds in a check, and 30
    until it tells you; here, while it does not answer, a tenth of one and half of one.)"""
    drive = Drive(env.root / "network", main_waits=5)
    path = schedule(env.home, drive.folder, {"nightly": flow_yaml(HOURLY)})["nightly"]
    told = []
    with drive.connected():
        service = stands.service(env.home, lambda title, message: told.append((title, message)))
        until(lambda: tick(service, clock("10:00:00")), lambda: stands.started and stands.started[0].returncode == 0)
        drive.stop_answering()
        try:
            with monkeypatch.context() as patch:  # (only now: a pause of a busy machine is no drive that stopped)
                patch.setattr(taskloom.scheduler, "READ_SECONDS", 0.1)
                patch.setattr(taskloom.scheduler, "NO_ANSWER_TOLD_SECONDS", 0.5)
                tick(service, clock("11:00:00"))
                assert len(stands.started) == 1, "a run started of a flow that could not be read"
                until(lambda: tick(service, clock("11:00:00")), lambda: told)
                tick(service, clock("11:00:00"))
                assert len(stands.started) == 1, "a run started of a flow that could not be read"
        finally:
            drive.answer()
        until(lambda: tick(service, clock("11:00:00")), lambda: len(stands.started) > 1)
    assert told == [(CANNOT_READ, f"nightly.yaml: cannot read {path}: its drive does not answer")]
    assert begins(stands.started) == utc([clock("10:00:00"), clock("11:00:00")])


def until(do, condition, seconds: float = 20):
    """Do it again and again until the condition holds."""
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"not within {seconds} s"
        do()
        time.sleep(0.01)


@pytest.mark.invariant("FX-3")
def test_a_flow_file_another_program_holds_for_a_moment_still_runs_at_its_time(env, stands, monkeypatch):
    """nightly has been read, and has not changed since. As it is due, another program holds its file (a backup, a
    virus scan): Windows refuses to read it, though it says its times. The service has no need to read it again: the
    run starts, and you are told nothing."""
    path = schedule(env.home, env.root, {"nightly": flow_yaml(HOURLY)})["nightly"]
    told = []
    service = stands.service(env.home, lambda title, message: told.append((title, message)))
    until(lambda: tick(service, clock("10:00:00")), lambda: stands.started and stands.started[0].returncode == 0)

    def held(opens):
        def refuses(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)) and Path(file) == path:
                raise PermissionError(13, "Permission denied", str(file))
            return opens(file, *args, **kwargs)
        return refuses

    with monkeypatch.context() as patch:
        for module in (io, builtins):
            patch.setattr(module, "open", held(module.open))
        with pytest.raises(PermissionError):
            path.read_bytes()
        tick(service, clock("11:00:00"))
    tick(service, clock("11:00:01"))  # (the run, whose program has loaded, reads the flow itself and begins)
    assert (told, begins(stands.started)) == ([], utc([clock("10:00:00"), clock("11:00:00")]))


# --- runs of flows that are not scheduled any more -------------------------------------------------------------------

@pytest.mark.invariant("SCH-13")
def test_a_crashed_run_of_a_flow_taken_off_the_schedule_is_told_and_emailed_as_the_flow_asks(env, stands, smtp):
    """A run that a service before this one started crashed while no service was on, and its flow, which asks for an
    email when a run fails, has been taken off the schedule since. The next service tells you, and sends the email;
    also when the flow's drive takes a moment to answer."""
    (env.home / "settings.yaml").write_text("smtp_connection: mailer\n", encoding="utf-8")
    drive = Drive(env.root / "network", main_waits=5)
    path = schedule(env.home, drive.folder, {"nightly": flow_yaml(HOURLY, notify={
        "when": ["failure"], "to": ["team@example.com"]})})["nightly"]
    record_run(env.home, "nightly", path, "every 60 minutes", never(env.home))
    Home(env.home).set_scheduled(path, False)
    told = []
    with drive.connected():
        service = stands.service(env.home, lambda title, message: told.append((title, message)))
        drive.stop_answering()
        answers = threading.Timer(0.3, drive.answer)
        answers.start()
        try:
            until(lambda: tick(service, clock("10:00:00")), lambda: told)
        finally:
            answers.join()
    assert told == [("nightly crashed", "the run process stopped unexpectedly")]
    until(lambda: None, lambda: smtp.messages)
    assert [(mail["To"], mail["Subject"]) for mail in smtp.messages] == [
        ("team@example.com", "[Taskloom] nightly crashed")]


@pytest.mark.invariant("SCH-4")
def test_turned_off_the_service_does_not_wait_for_a_flow_you_did_not_let_finish(env, stands):
    """One run at a time (Scheduled runs at once is 1): first goes, second waits for its turn. You turn the service off
    and let first finish: once it has, the service ends, though second could run; its run stays saved, for when you
    turn the service on again."""
    (env.home / "settings.yaml").write_text("max_concurrent_runs: 1\n", encoding="utf-8")
    paths = schedule(env.home, env.root, {"first": flow_yaml(HOURLY), "second": flow_yaml(HOURLY)})
    stands.holding.add("first")
    service = stands.service(env.home)
    tick(service, clock("10:00:00"))
    tick(service, clock("10:00:00"))  # (its program has loaded, and it has begun)
    assert [run.flow for run in stands.started] == ["first"]
    request_turn_off(Home(env.home), {str(paths["first"]): "finish"})
    tick(service, clock("10:00:01"))
    assert not service.off, "it did not let first finish"
    stands.holding.clear()
    stands.started[0].end(0)
    for _ in range(3):
        tick(service, clock("10:00:02"))
    assert service.off and [run.flow for run in stands.started] == ["first"]
    with contextlib.closing(sqlite3.connect(env.home / "history.db")) as db:
        assert db.execute("SELECT flow FROM waiting_runs").fetchall() == [(str(paths["second"]),)]


# --- which flows have a run going ------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-3")
def test_asking_which_flows_have_a_run_going_waits_for_no_drive_if_each_is_listed_as_it_was_recorded(env):
    """nightly's run is going, and scheduled.yaml lists nightly as the run was recorded; another scheduled flow is on a
    drive that does not answer. Which flows have a run going (as the editor asks before it turns the service off): the
    answer comes without asking that drive."""
    drive = Drive(env.root / "network", main_waits=5)
    paths = schedule(env.home, env.root, {"nightly": flow_yaml(HOURLY)})
    schedule(env.home, drive.folder, {"away": flow_yaml(HOURLY)})
    record_run(env.home, "nightly", paths["nightly"], "every 60 minutes", os.getpid())
    with hanging(drive):
        assert runs_going(Home(env.home)) == [(str(paths["nightly"]), "nightly")]
        assert not drive.asked_by(os.getpid())


@pytest.mark.invariant("FX-3")
def test_a_drive_that_does_not_answer_holds_up_which_flows_have_a_run_going_for_half_a_second_at_most(env):
    """nightly's run is going, though it has been taken off the schedule; a scheduled flow, which may be the same one
    by another path, is on a drive that answers only about a second after it is asked. Which flows have a run going is
    said after half a second: before the drive answers."""
    drive = Drive(env.root / "network", main_waits=5)
    path = schedule(env.home, env.root, {"nightly": flow_yaml(HOURLY)})["nightly"]
    record_run(env.home, "nightly", path, "every 60 minutes", os.getpid())
    Home(env.home).set_scheduled(path, False)
    schedule(env.home, drive.folder, {"away": flow_yaml(HOURLY)})
    with drive.connected(), answering_by_itself(drive) as answered:
        assert runs_going(Home(env.home)) == [(str(path), "nightly")]
        assert drive.asked_by(os.getpid()) and not answered.is_set(), "it waited until the drive answered"


@contextlib.contextmanager
def hanging(drive: Drive):
    """The drive does not answer meanwhile."""
    with drive.connected():
        drive.stop_answering()
        try:
            yield
        finally:
            drive.answer()


@contextlib.contextmanager
def answering_by_itself(drive: Drive):
    """The drive does not answer until about a second (0.8 s) after this program asks it, then it answers by itself.
    Gives an event that is set just before it does, for what must come before that. The time is counted in short steps,
    not read off a clock: a pause of a busy machine holds up the drive too, for one step, and changes no order."""
    answered, over = threading.Event(), threading.Event()

    def answer_after_steps():
        steps = 0
        while steps < 40 and not over.is_set():
            time.sleep(0.02)
            steps += drive.asked_by(os.getpid())
        answered.set()
        drive.answer()

    drive.stop_answering()
    thread = threading.Thread(target=answer_after_steps)
    thread.start()
    try:
        yield answered
    finally:
        over.set()
        thread.join()
