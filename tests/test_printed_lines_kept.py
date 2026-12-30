"""What a run prints is in Run history: all of it, in order, each line within a second, and also when the run is stopped
or killed (docs/promises/everyday-fixes.yaml, FX-1 and FX-2).

Each run is a real one, started as a user starts it: the engine's own run, `taskloom run` in a terminal, the scheduler
service, Run now in the editor. The code of its block notes in files next to the flow, outside the run history, when it
printed each line (FX-1) or each line it has printed (FX-2); the tests compare those with what Run history has, read
while the run goes as the editor reads it (History.look). Each timing test reads it in a process of its own, so that it
measures when the lines are there, not how long the editor's window takes to draw them (a thread of the test would wait
for the window too: they take turns); and prints the seconds it measured, also when it passes: a CI log shows them."""

import contextlib
import multiprocessing
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer  # noqa: E402

from taskloom.config import Home  # noqa: E402
from taskloom.engine import run_flow  # noqa: E402
from taskloom.flow import load_flow  # noqa: E402
from taskloom.history import History  # noqa: E402
from taskloom.registry import discover  # noqa: E402
from tests import test_credentials_refs  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually  # noqa: E402
from tests.test_paths_scheduler import start_service, stop_service  # noqa: E402

python_environment = test_credentials_refs.python_environment
assert python_environment  # (a fixture these tests use)

ALL_WITHIN, EACH_WITHIN = 10, 1  # s: the promise's, for 9,000 lines and for each line
PAUSE = 0.9  # s more: what a busy Windows runner pauses a process
STALLED = 15  # s without a new line in Run history: the rest is not coming while the run goes
KILL = getattr(signal, "SIGKILL", signal.SIGTERM)  # (os.kill ends a process at once on Windows with any signal)

ENGINE, TERMINAL, SERVICE, EDITOR = "the engine", "a terminal", "the scheduler service", "the editor"
OWN = "in my Python environment"
IN_A_TERMINAL = [pytest.param(TERMINAL, False, id=TERMINAL), pytest.param(TERMINAL, True, id=f"{TERMINAL}, {OWN}")]
STARTED_OUTSIDE = [pytest.param(EDITOR, False, id=EDITOR), pytest.param(SERVICE, False, id=SERVICE), *IN_A_TERMINAL]


# --- the flows: what their block prints, and what it notes of it ------------------------------------------------------

# Prints each of `texts`; then writes when it printed each into times.txt, and goes on until the file `done` is there.
TIMED = """
import os, time
times = []
for text in {texts}:
    times.append(time.time())
    print(text)
    time.sleep({every}) if {every} else None
with open({folder!r} + '/times.part', 'w') as file:
    file.write('\\n'.join(map(repr, times)))
os.rename({folder!r} + '/times.part', {folder!r} + '/times.txt')
while not os.path.exists({folder!r} + '/done') and time.time() < times[0] + 900:
    time.sleep(0.05)
"""

# Prints line after line until the file `done` is there (2 minutes at most); each one it has printed it writes into
# printed.txt (straight to the file: what is written stays when the process is killed).
ENDLESS = """
import itertools, os, time
until = time.monotonic() + 120
with open({folder!r} + '/printed.txt', 'ab', buffering=0) as printed:
    for i in itertools.count():
        if os.path.exists({folder!r} + '/done') or time.monotonic() > until:
            break
        print(f'line {{i}}')
        printed.write(f'line {{i}}\\n'.encode())
"""

# Prints 20 lines at a time, 20 times; each time it goes on once the others have printed theirs: they print in turns.
IN_TURNS = """
import os, time
me = {me}
for turn in range(20):
    for i in range(20 * turn, 20 * turn + 20):
        print(f'{{me}} {{i}}')
    open(f'{folder}/{{me}}-{{turn}}', 'w').close()
    waited = time.monotonic()
    while not all(os.path.exists(f'{folder}/{{other}}-{{turn}}') for other in {all!r}):
        assert time.monotonic() - waited < 60, 'the others print no more'
        time.sleep(0.001)
"""
TURNS_PRINTED = range(20 * 20)


def job(folder: Path, code: str, inputs=(), environment=False, **words) -> dict:
    """A Python Code block that runs `code`, in Taskloom's own Python or in your Python environment."""
    return {"type": "logic.python", "config": {
        "inputs": list(inputs), "outputs": [], "use_environment": environment,
        "code": code.format(folder=folder.as_posix(), **words)}}


def write(folder: Path, blocks: dict, edges: list, **top) -> Path:
    path = folder / "prints.yaml"
    path.write_text(yaml.safe_dump({**top, "blocks": blocks, "edges": edges}, sort_keys=False), encoding="utf-8")
    return path


def one_job(folder: Path, way: str, code: str, environment: bool, request, **words) -> Path:
    """start -> job, whose code prints; its start block is a Schedule one when the scheduler service is to start it (its
    first run is at once, the next an hour later)."""
    (folder / "home").mkdir(exist_ok=True)
    if environment:
        python = request.getfixturevalue(test_credentials_refs.python_environment.__name__)
        (folder / "home" / "settings.yaml").write_text(f"python_env: '{python.as_posix()}'\n", encoding="utf-8")
    start = {"type": "trigger.schedule", "config": {"every": "1 hour"}} if way == SERVICE else MANUAL
    return write(folder, {"start": start, "job": job(folder, code, environment=environment, **words)},
                 ["start.start -> job.after"])


def printed_so_far(folder: Path) -> list[str]:
    """The lines the block of an ENDLESS flow had printed, as it noted them outside the run history."""
    path = folder / "printed.txt"
    return path.read_bytes().decode().split("\n")[:-1] if path.exists() else []


# --- the runs ---------------------------------------------------------------------------------------------------------

class Going:
    """A run started one of the ways a user has. `wait(check, seconds)`: until check() holds or the time is up (what it
    says then); `ended()`: it goes no more; `stop()`: what you do to stop it; `window`: the editor's, if it has one."""

    def __init__(self, home: Home, wait, ended, stop=None, window=None):
        self.history, self.wait, self.stop, self.window = History(home.history_db), wait, stop, window
        self.ended = ended or (lambda: self.history.run(self.id)["status"] != "running")
        self.id = 0

    def began(self):
        """Wait until Run history has the run (the only one of its Taskloom folder)."""
        assert self.wait(lambda: self.history.runs(), 90), "the run did not begin"
        (run,) = self.history.runs()
        self.id = run["id"]

    def lines(self) -> list[str]:
        """The lines its block printed that Run history has, as it lists them."""
        return [entry["message"] for entry in self.history.logs(self.id) if entry["message"].startswith("line ")]


class Window:
    """The editor's window from now on: `longest`: the most seconds it did not turn (it draws nothing and answers no
    click meanwhile)."""

    def __init__(self, win):
        self.log, self.longest, self.turned = win.log.text.document(), 0.0, time.perf_counter()
        self.timer = QTimer(win, interval=10, timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.turn)
        self.timer.start()

    def turn(self):
        now = time.perf_counter()
        self.longest, self.turned = max(self.longest, now - self.turned), now

    def shows(self, line: str) -> bool:
        """Whether that is the last line of its Log."""
        self.turn()  # (the turn that drew it counts too)
        return self.log.lastBlock().text().endswith(f" {line}")


def wait_for(check, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def lines_as_they_come(history_db: Path, count: int) -> tuple[list[str], list[float]]:
    """The lines the block of the only run printed, read from when it begins until `count` are in Run history or no more
    come; and when each was seen there (seconds since 1970)."""
    lines, seen = [], []
    with contextlib.closing(History(history_db)) as history:
        if not wait_for(history.runs, 120):
            return lines, seen
        (run,) = history.runs()
        after, news = 0, time.monotonic()

        def look() -> bool:
            nonlocal after, news
            _, _, entries, places = history.look(run["id"], after)
            now = time.time()
            if entries:
                after, news = places[-1], time.monotonic()
                came = [entry["message"] for entry in entries if entry["message"].startswith("line ")]
                lines.extend(came)
                seen.extend([now] * len(came))
            return len(lines) >= count or time.monotonic() - news > STALLED

        wait_for(look, 600)
    return lines, seen


def in_a_terminal(home: Home, flow: Path, *args) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "taskloom.cli", "run", str(flow), *args],
                            env={**os.environ, "TASKLOOM_HOME": str(home.root)}, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@contextlib.contextmanager
def started(way: str, flow: Path, request):
    """The flow, run as `way` says, going on until its code ends or the file `done` is there: made as this ends."""
    home, over = Home(flow.parent / "home"), []  # (over: what to do at the end)
    if way == ENGINE:
        thread = threading.Thread(target=run_flow, args=(load_flow(flow), discover(home.blocks_dir), home), daemon=True)
        thread.start()
        going = Going(home, wait_for, lambda: not thread.is_alive())
    elif way == TERMINAL:
        proc = in_a_terminal(home, flow)
        over.append(lambda: end(proc))
        going = Going(home, wait_for, lambda: proc.poll() is not None, lambda: proc.send_signal(signal.SIGINT))
    elif way == SERVICE:
        home.set_scheduled(flow, True)
        service = start_service(home.root)
        over.append(lambda: stop_service(home.root, service))
        going = Going(home, wait_for, None)
    else:
        win, qtbot = request.getfixturevalue("win"), request.getfixturevalue("qtbot")
        tab = win.open_flow(flow)
        win.run_action.trigger()  # Run now
        going = Going(home, lambda check, seconds: eventually(qtbot, lambda: bool(check()), int(1000 * seconds)),
                      lambda: not tab.running and tab.runs[-1].status is not None, win.stop_action.trigger, Window(win))
    try:
        going.began()
        yield going
    finally:
        (flow.parent / "done").write_text("")
        ended = not going.id or going.wait(going.ended, 60)
        for act in over:
            act()
        going.history.close()
    assert ended, "the run did not end"


def end(proc: subprocess.Popen):
    if proc.poll() is None:
        proc.kill()
    proc.wait(30)


def difference(lines: list[str], printed: list[str]) -> str | None:
    """Where `lines` differ from what was printed, in few words (thousands of lines, or one of 1 MB, are too many to
    show); None: all are there, each once and in order."""
    if lines == printed:
        return None
    at = next((i for i, (one, other) in enumerate(zip(lines, printed)) if one != other), min(len(lines), len(printed)))
    return (f"{len(lines):,} lines in Run history, {len(printed):,} printed; the first that differs is number "
            f"{at + 1}: {''.join(lines[at:at + 1])[:60]!r}, printed {''.join(printed[at:at + 1])[:60]!r}")


# --- FX-1: all of them, in order, each within a second ----------------------------------------------------------------

def measured(way: str, environment: bool, texts: str, folder: Path, request, capsys, every=0) -> tuple[float, float]:
    """Run a flow that prints `texts` (a Python expression), `every` seconds apart, and goes on after the last; check
    that Run history has them all, in order, while it goes. The seconds from the first line's print to the last one's
    being there, and the most a line took from its print to being there; both are printed for the CI log."""
    printed = list(eval(texts))
    flow = one_job(folder, way, TIMED, environment, request, texts=texts, every=every)
    history_db = Home(folder / "home").history_db
    with ProcessPoolExecutor(1, multiprocessing.get_context("spawn")) as beside:
        reading = beside.submit(lines_as_they_come, history_db, len(printed))
        assert wait_for(lambda: history_db.exists() or reading.done(), 60), "the process that reads did not start"
        with started(way, flow, request) as run:
            run.wait(reading.done, 600)
            lines, seen = reading.result()
            assert run.wait((folder / "times.txt").exists, 60), "the code did not print them all"
            times = [float(when) for when in (folder / "times.txt").read_text().split("\n")]
            drawn = run.window is not None and run.wait(lambda: run.window.shows(printed[-1]), 60)
    every_one = seen[-1] - times[0] if seen else float("inf")
    slowest = max((there - when for there, when in zip(seen, times)), default=float("inf"))
    with capsys.disabled():
        print(f"\n[FX-1] {request.node.name}: {len(lines):,} of {len(printed):,} lines in Run history "
              f"{every_one:.2f} s after the first was printed; each within {slowest:.2f} s of being printed")
        if run.window is not None:
            print(f"[FX-1 window] from Run now until its Log showed them all, the window did not turn for "
                  f"{run.window.longest:.2f} s at the longest{'' if drawn else ' (the last line is not there)'}")
    assert difference(lines, printed) is None, f"while the run goes ({STALLED} s without a new line)"
    return every_one, slowest


@pytest.mark.invariant("FX-1")
@pytest.mark.parametrize("way, environment", [pytest.param(ENGINE, False, id=ENGINE), *STARTED_OUTSIDE])
def test_9000_lines_printed_at_once_are_all_in_run_history_within_10_seconds(tmp_path, request, capsys, way,
                                                                             environment):
    """A run, however you start it, prints 9,000 lines at once and goes on: all 9,000 are in Run history within 10
    seconds of the first, in order, each within 1 second of being printed."""
    every_one, slowest = measured(way, environment, "[f'line {i}' for i in range(9000)]", tmp_path, request, capsys)
    assert every_one < ALL_WITHIN + PAUSE, f"all of them there after {every_one:.1f} s"
    assert slowest < EACH_WITHIN + PAUSE, f"a line there {slowest:.1f} s after it was printed"


@pytest.mark.invariant("FX-1")
def test_30000_lines_printed_at_once_are_in_run_history_each_within_a_second(tmp_path, request, capsys):
    """A run prints 30,000 lines at once and goes on: all are in Run history, in order, each within 1 second of being
    printed."""
    _, slowest = measured(TERMINAL, False, "[f'line {i}' for i in range(30000)]", tmp_path, request, capsys)
    assert slowest < EACH_WITHIN + PAUSE, f"a line there {slowest:.1f} s after it was printed"


@pytest.mark.invariant("FX-1")
@pytest.mark.parametrize("texts, every", [("['line 0']", 0), ("[f'line {i}' for i in range(4)]", 2),
                                          ("['line ' + '0123456789' * 100_000 + ' ends']", 0)],
                         ids=["one line", "a line every 2 s", "a line of 1 MB"])
@pytest.mark.parametrize("way, environment", IN_A_TERMINAL)
def test_a_line_is_in_run_history_within_a_second_of_being_printed_whatever_comes_after(
        tmp_path, request, capsys, way, environment, texts, every):
    """A run prints one line and goes on in silence; or a line every 2 seconds; or one line of 1 MB: each is in Run
    history, whole, within 1 second of being printed, without waiting for another line or for the run's end."""
    _, slowest = measured(way, environment, texts, tmp_path, request, capsys, every)
    assert slowest < EACH_WITHIN + PAUSE, f"a line there {slowest:.1f} s after it was printed"


@pytest.mark.invariant("FX-1")
def test_two_runs_of_a_flow_printing_at_the_same_time_each_have_their_own_lines_in_order(tmp_path):
    """You start the same flow twice at once from two terminals, and the runs print in turns, 20 lines at a time: Run
    history has each run's 400 lines in the order it printed them, and none of the other's."""
    flow = write(tmp_path, {"start": MANUAL, "job": job(tmp_path, IN_TURNS, me="params['me']", all=["a", "b"])},
                 ["start.start -> job.after"], params={"me": {"type": "text", "value": "a"}})
    home = Home(tmp_path / "home")
    procs = [in_a_terminal(home, flow, "--param", f"me={me}") for me in ("a", "b")]
    try:
        assert [proc.wait(120) for proc in procs] == [0, 0]
    finally:
        for proc in procs:
            end(proc)
    history = History(home.history_db)
    try:
        lines = [[entry["message"] for entry in history.logs(run["id"]) if entry["block"] == "job"]
                 for run in history.runs()]
    finally:
        history.close()
    assert len(lines) == 2
    for me, its in zip(("a", "b"), sorted(lines)):
        assert difference(its, [f"{me} {i}" for i in TURNS_PRINTED]) is None


@pytest.mark.invariant("FX-1")
def test_items_of_a_loop_printing_side_by_side_each_have_their_lines_in_order(tmp_path):
    """A Loop runs its 3 items at the same time, and they print in turns, 20 lines at a time: Run history has each
    item's 400 lines in the order it printed them, each once, and in turns as they were printed."""
    items = ["a", "b", "c"]
    flow = write(tmp_path, {
        "start": MANUAL,
        "make": {"type": "logic.python", "config": {"inputs": [], "outputs": ["output"], "code": f"output = {items}"}},
        "each": {"type": "logic.loop", "config": {"at_the_same_time": 3}},
        "job": {**job(tmp_path, IN_TURNS, inputs=["input"], me="input", all=items), "inside": "each"},
    }, ["start.start -> make.after", "make.output -> each.items", "each.item -> job.input"])
    home = Home(tmp_path / "home")
    proc = in_a_terminal(home, flow)
    try:
        assert proc.wait(120) == 0
    finally:
        end(proc)
    history = History(home.history_db)
    try:
        (run,) = history.runs()
        lines = [entry["message"].split("] ", 1)[-1] for entry in history.logs(run["id"]) if entry["block"] == "job"]
    finally:
        history.close()
    for item in items:
        assert difference([line for line in lines if line.startswith(item)], [f"{item} {i}" for i in TURNS_PRINTED]
                          ) is None
    # (their turns: the 60 lines of the first come before any of the second, and so on)
    turns = [{int(line.split()[1]) // 20 for line in lines[at:at + 60]} for at in range(0, len(lines), 60)]
    assert turns == [{turn} for turn in range(20)]


# --- FX-2: kept however the run ends ----------------------------------------------------------------------------------

@contextlib.contextmanager
def printing(way: str, environment: bool, folder: Path, request):
    """A run that prints without end, once it has printed 300 lines."""
    with started(way, one_job(folder, way, ENDLESS, environment, request), request) as run:
        assert run.wait(lambda: len(printed_so_far(folder)) >= 300, 60), "it did not print"
        yield run


@pytest.mark.invariant("FX-2")
@pytest.mark.parametrize("way, environment", STARTED_OUTSIDE)
def test_a_run_killed_while_it_prints_keeps_every_line_it_had_printed(tmp_path, request, way, environment):
    """A run prints line after line, and its process is killed meanwhile (e.g. the computer ran out of memory): every
    line it had printed is in Run history, in order."""
    with printing(way, environment, tmp_path, request) as run:
        (itself,) = run.history.running()
        printed = printed_so_far(tmp_path)
        os.kill(itself["pid"], KILL)
        assert run.wait(run.ended, 60), "it was not killed"
        if not environment:  # (the process killed is the one that printed: all it noted, it had printed before)
            printed = printed_so_far(tmp_path)
        lines = run.lines()
    assert difference(lines[:len(printed)], printed) is None
    assert difference(lines, [f"line {i}" for i in range(len(lines))]) is None


@pytest.mark.invariant("FX-2")
@pytest.mark.parametrize("way, environment", [
    pytest.param(EDITOR, False, id=EDITOR), pytest.param(EDITOR, True, id=f"{EDITOR}, {OWN}"),
    pytest.param(TERMINAL, False, id=TERMINAL,
                 marks=pytest.mark.skipif(sys.platform == "win32", reason="sends SIGINT"))])
def test_a_run_stopped_while_it_prints_keeps_every_line_it_had_printed(tmp_path, request, way, environment):
    """A run prints line after line and you stop it (Stop in the editor, Ctrl+C in a terminal): it ends as cancelled,
    and every line it had printed when you did is in Run history, in order."""
    with printing(way, environment, tmp_path, request) as run:
        printed = printed_so_far(tmp_path)
        run.stop()
        assert run.wait(run.ended, 60), "it did not stop"
        lines, status = run.lines(), run.history.run(run.id)["status"]
    assert status == "cancelled"
    assert difference(lines[:len(printed)], printed) is None
    assert difference(lines, [f"line {i}" for i in range(len(lines))]) is None


@pytest.mark.invariant("FX-2")
@pytest.mark.parametrize("then, environment, status", [
    pytest.param("pass", False, "success", id="it succeeds"),
    pytest.param("raise ValueError('no price')", False, "failed", id="it fails"),
    pytest.param("import os; os._exit(3)", False, "running", id="its process ends at once"),  # (nobody noted it yet)
    pytest.param("pass", True, "success", id=f"it succeeds, {OWN}"),
    pytest.param("raise ValueError('no price')", True, "failed", id=f"it fails, {OWN}")])
def test_a_run_that_ends_right_after_it_printed_has_every_line(tmp_path, request, then, environment, status):
    """A run prints 2,000 lines at once and ends right after the last: as its code is done, as it fails, or as its
    process ends in the middle (a library crashes it). All 2,000 are in Run history, in order."""
    code = "for i in range(2000):\n    print(f'line {{i}}')\n" + then
    with started(TERMINAL, one_job(tmp_path, TERMINAL, code, environment, request), request) as run:
        assert run.wait(run.ended, 120), "it did not end"
        lines, ended = run.lines(), run.history.run(run.id)["status"]
    assert ended == status
    assert difference(lines, [f"line {i}" for i in range(2000)]) is None


# --- FX-2 in your Python environment, whatever else the code does -----------------------------------------------------
# There a print returns once Taskloom has answered that its line is stored. Nothing the code does beside printing may
# take that answer, or leave a print (and so the run) waiting for one that never comes.

PROGRAMS = """
import subprocess, sys
for i in range(0, 10, 2):
    print(f'line {{i}}')
    subprocess.run([sys.executable, '-c', f'import sys; sys.stdin.read(); print("line {{i + 1}}")'], check=True)
"""

FORKED = """
import multiprocessing, sys, threading
over = threading.Event()
def go_on():
    while not over.is_set():
        sys.stdout.write('on\\n')
def say(me):
    for i in range(me, 500, 5):
        sys.stdout.write(f'line {{i}}\\n')
thread = threading.Thread(target=go_on)
thread.start()
processes = [multiprocessing.get_context('fork').Process(target=say, args=(me,)) for me in range(5)]
for process in processes:
    process.start()
for process in processes:
    process.join()
over.set()
thread.join()
"""

ELSEWHERE = """
import os
print('line 0')
kept = os.dup(1)
file = os.open({folder!r} + '/elsewhere.txt', os.O_CREAT | os.O_WRONLY)
os.dup2(file, 1)
print('not for the Log')
os.dup2(kept, 1)
print('line 1')
"""

GOES_ON = """
import sys, threading, time
def go_on():
    while True:
        sys.stdout.write('on\\n')
for _ in range(8):
    threading.Thread(target=go_on, daemon=True).start()
time.sleep(0.2)
sys.stdout.write('line 0\\n')
"""


@pytest.mark.invariant("FX-2")
@pytest.mark.parametrize("code, count, in_order", [
    pytest.param(PROGRAMS, 10, True, id="programs it starts print too, and read what they are given"),
    pytest.param(FORKED, 500, False, id="processes forked from it print, and a thread of it",
                 marks=pytest.mark.skipif(sys.platform == "win32", reason="Windows has no fork")),
    pytest.param(ELSEWHERE, 2, True, id="it sends its output into a file for a while"),
    pytest.param(GOES_ON, 1, True, id="threads of it print on as it ends")])
def test_every_line_is_kept_and_the_run_ends_whatever_prints_beside_it(tmp_path, request, code, count, in_order):
    """Code in your Python environment prints, and so do the programs, processes or threads it starts; or it sends its
    output elsewhere for a while. The run succeeds, and every line is in Run history once."""
    with started(TERMINAL, one_job(tmp_path, TERMINAL, code, True, request), request) as run:
        assert run.wait(run.ended, 60), "it did not end"
        lines, status = run.lines(), run.history.run(run.id)["status"]
    assert status == "success"
    if not in_order:
        lines.sort(key=lambda line: int(line.split()[1]))
    assert difference(lines, [f"line {i}" for i in range(count)]) is None


@pytest.mark.invariant("FX-2")
def test_a_run_whose_line_cannot_be_stored_fails_and_says_why(tmp_path, request):
    """Code in your Python environment prints line after line, and one cannot be stored (e.g. the disk is full): the
    run fails with that error; its code does not wait for good for a line that is not coming."""
    def full(event):
        if event["event"] == "log" and event["message"] == "line 20":
            raise OSError("the disk is full")

    flow, home = one_job(tmp_path, ENGINE, ENDLESS, True, request), Home(tmp_path / "home")
    thread = threading.Thread(target=run_flow, args=(load_flow(flow), discover(home.blocks_dir), home),
                              kwargs={"sinks": [full]}, daemon=True)
    thread.start()
    thread.join(30)
    ended = not thread.is_alive()
    (tmp_path / "done").write_text("")
    thread.join(60)
    assert ended, "it did not end"
    history = History(home.history_db)
    try:
        (run,) = history.runs()
        assert run["status"] == "failed"
        assert "the disk is full" in history.blocks(run["id"])["job"]["error"]
    finally:
        history.close()
