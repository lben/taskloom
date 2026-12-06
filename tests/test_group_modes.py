"""Stage 7a, "If one fails" on a group: a Loop's items, a Splitter's lines and a Merger's each-line runs (rows A, B, F,
I, K2 and K3 of the stage's combinations table; docs/promises/reliable-io.yaml RL-1 to RL-3, RL-7, RL-9, RL-10 and
RL-18). Through the engine's run (engine.run_flow) only, mostly on the fake clock of tests/fakeclock.py, whose time
moves only when something waits: a test decides every time the run sees.

The work of an item is done by a test block (test.step, written into the Taskloom home's blocks folder). It is a block
of its own, not Python Code, so its errors are ones that may pass later (RL-5 is the error kinds' tests'). Each time it
runs it notes in journal.jsonl, in the order things happen, its start and its end: its key ("<block>/<what it got>"),
the how-manieth run of that key it is, the attempt of the block's own Retry, how it ended and when (the fake clock's
time, when one is used). plan.json tells it, for each key, what each of its runs does: "ok", "fail", "take:<s>" (takes
s seconds of the run's clock, through ctx.wait), "takefail:<s>", "sleep:<s>" (s real seconds), "sleepfail:<s>",
"hold" (until the file go_<block>_<what it got> is there, ending if the run stops it), "holdfail" (holds so, then
fails). A run with no plan, or past its plan, is "ok". It passes on `gives` if set, else what it got.

What the tests take as given (the design of stage 7a, notes "stage-07-design.md", shared with the implementers): the
settings are written in the flow file as if_one_fails ("stop", "go on with the others", "try it again after the
others"), tries, wait and give_up_after; in G and T a group with failed items ends failed but passes on: its normal
output (a Loop's results: the items that worked, in item order) and its error output, which holds
failed: [{"item" (a Loop) or "line", "index" (from 1), "error", "tries"}]."""

import json
import textwrap
import threading
import time
from pathlib import Path

import fakeclock
import pytest
import yaml
from fakeclock import FakeClock

from taskloom.config import Home
from taskloom.engine import run_flow
from taskloom.flow import load_flow
from taskloom.history import History
from taskloom.registry import discover

STOP, GO_ON, TRY_AGAIN = "stop", "go on with the others", "try it again after the others"
MODES = {"S": STOP, "G": GO_ON, "T": TRY_AGAIN}
LOOP, SPLITTER, MERGER = "logic.loop", "logic.splitter", "logic.merger"
EACH_LINE = "each line as it finishes"
WATCHDOG = 60.0  # real seconds: a run still going then is stopped, and its test fails

STEP_BLOCK = '''
import json
import threading
import time
from pathlib import Path

from taskloom import Block, fields, ports

FOLDER = Path({folder!r})
LOCK = threading.Lock()


def clock_time():
    try:
        import fakeclock
    except ImportError:
        return None
    clock = fakeclock.current()
    return None if clock is None else clock.now()


def note(entry):
    with open(FOLDER / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\\n")


class Step(Block):
    type_id = "test.step"
    title = "Step"
    inputs = {{"input": ports.Any(required=False)}}
    outputs = {{"output": ports.Any()}}
    config = {{"name": fields.Text(default="step"), "gives": fields.Text(default=""),
              "note": fields.Text(default="")}}

    def run(self, ctx, input=None):
        name = self.config.name
        key = f"{{name}}/{{input}}"
        with LOCK:
            journal = FOLDER / "journal.jsonl"
            seen = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()] \\
                if journal.exists() else []
            run = 1 + sum(1 for e in seen if e["key"] == key and e["at"] == "start")
            plans = FOLDER / "plan.json"
            steps = json.loads(plans.read_text(encoding="utf-8")).get(key, []) if plans.exists() else []
            what = steps[run - 1] if run <= len(steps) else "ok"
            note({{"at": "start", "key": key, "run": run, "attempt": ctx.attempt, "t": clock_time(),
                  "real": time.monotonic()}})
        kind, _, arg = what.partition(":")
        outcome = "cancelled"
        try:
            if kind in ("take", "takefail"):
                ctx.wait(float(arg))
            elif kind in ("sleep", "sleepfail"):
                time.sleep(float(arg))
            elif kind in ("hold", "holdfail"):
                while not (FOLDER / f"go_{{name}}_{{input}}").exists():
                    ctx.check_cancelled()
                    time.sleep(0.01)
            if kind in ("fail", "takefail", "sleepfail", "holdfail"):
                outcome = "fail"
                raise RuntimeError(f"{{key}} failed on run {{run}}"
                                   + (f" for {{self.config.note}}" if self.config.note else ""))
            outcome = "ok"
        finally:
            with LOCK:
                note({{"at": "end", "key": key, "run": run, "outcome": outcome, "t": clock_time(),
                      "real": time.monotonic()}})
        return {{"output": self.config.gives or input}}
'''


# --- the test block, its plan and its journal --------------------------------------------------------------------

def home_of(folder: Path) -> Home:
    """The Taskloom home of a test (in its own folder, never ~/.taskloom), with the test block in its blocks folder."""
    home = Home(folder / "home")
    home.blocks_dir.mkdir(parents=True, exist_ok=True)
    block = home.blocks_dir / "step.py"
    if not block.exists():
        block.write_text(textwrap.dedent(STEP_BLOCK.format(folder=str(folder))), encoding="utf-8")
    return home


def plan(folder: Path, steps: dict[str, list[str]]):
    """What each run of each key does (see the module's text)."""
    (folder / "plan.json").write_text(json.dumps(steps), encoding="utf-8")


def journal(folder: Path) -> list[dict]:
    path = folder / "journal.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def starts(folder: Path) -> list[str]:
    """The keys, in the order their runs started."""
    return [e["key"] for e in journal(folder) if e["at"] == "start"]


def runs_of(folder: Path, key: str) -> int:
    return starts(folder).count(key)


def go(folder: Path, name: str, value):
    """Let the held run of block `name` that got `value` end."""
    (folder / f"go_{name}_{value}").write_text("", encoding="utf-8")


def wait_for(check, what: str, seconds: float = 20.0, ran: list | None = None):
    """Wait (real time) until check() is true, or the run in the background (in_background's list `ran`) ended: the
    error it raised is raised here."""
    deadline = time.monotonic() + seconds
    while not check():
        if ran:
            if isinstance(ran[0], BaseException):
                raise ran[0]
            return
        assert time.monotonic() < deadline, f"waited {seconds} s for {what}"
        time.sleep(0.01)


def failure_said(events: list, block: str) -> bool:
    """Whether the group `block` said in the Log (an ERROR line) that one of its items failed, among the run's events
    so far: it says so as it takes the failure in, so its If one fails holds from then on."""
    return any(e["event"] == "log" and e.get("block") == block and e.get("level") == "ERROR" for e in events)


def most_at_once(folder: Path, prefix: str) -> int:
    """The most runs of keys starting with `prefix` that were going at the same time, by the journal."""
    going, most = 0, 0
    for e in journal(folder):
        if e["key"].startswith(prefix):
            going += 1 if e["at"] == "start" else -1
            most = max(most, going)
    return most


# --- flows ---------------------------------------------------------------------------------------------------------

MANUAL = {"type": "trigger.manual", "ui": {"x": -900, "y": 0}}


def python(code: str, inputs=("input",), outputs=("output",), x=0, y=0, inside=None) -> dict:
    spec = {"type": "logic.python", "config": {"inputs": list(inputs), "outputs": list(outputs), "code": code},
            "ui": {"x": x, "y": y}}
    return {**spec, "inside": inside} if inside else spec


def step(name: str, gives="", note="", x=0, y=0, inside=None, retry=None, timeout=None) -> dict:
    spec = {"type": "test.step", "config": {"name": name, **({"gives": gives} if gives else {}),
                                            **({"note": note} if note else {})}, "ui": {"x": x, "y": y}}
    if inside:
        spec["inside"] = inside
    if retry:
        spec["retry"] = retry
    if timeout:
        spec["timeout"] = timeout
    return spec


def rounds(mode=None, tries=None, wait=None, give_up=None) -> dict:
    """The "If one fails" settings, as a flow file writes them; one left out (None) as it is when the block is
    added."""
    config = {"if_one_fails": MODES[mode]} if mode is not None else {}
    for key, value in (("tries", tries), ("wait", wait), ("give_up_after", give_up)):
        if value is not None:
            config[key] = value
    return config


def write_flow(folder: Path, blocks: dict, edges: list[str]) -> Path:
    path = folder / "flow.yaml"
    path.write_text(yaml.safe_dump({"blocks": blocks, "edges": edges}, sort_keys=False), encoding="utf-8")
    return path


def loop_flow(folder: Path, items: list, at_once=1, inner=("work",), handler=False, retry=None, timeout=None,
              **settings) -> Path:
    """manual -> make (the items) -> each (a Loop; inside it the test blocks `inner`, one after another, from each.item
    to each.result) -> after (gets each.results); handler gets each.error if `handler`."""
    blocks = {"manual": MANUAL, "make": python(f"output = {items!r}", inputs=(), x=-600),
              "each": {"type": LOOP, "config": {"at_the_same_time": at_once, **rounds(**settings)},
                       "ui": {"x": -300, "y": 0}},
              "after": python("output = input", x=1500)}
    edges = ["manual.start -> make.after", "make.output -> each.items", f"each.item -> {inner[0]}.input"]
    for i, name in enumerate(inner):
        blocks[name] = step(name, x=300 * i, y=100, inside="each", retry=retry, timeout=timeout)
        if i:
            edges.append(f"{inner[i - 1]}.output -> {name}.input")
    edges += [f"{inner[-1]}.output -> each.result", "each.results -> after.input"]
    if handler:
        blocks["handler"] = python("output = input", x=1500, y=300)
        edges.append("each.error -> handler.input")
    return write_flow(folder, blocks, edges)


def lines_flow(folder: Path, n: int, lines_run="at the same time", at_most=None, handler=False, **settings) -> Path:
    """manual -> split (a Splitter) -> its lines l1 (top) to ln, each one test block giving i1 to in -> join (a Merger,
    all lines together) -> after; handler gets join.error if `handler`."""
    split = {"lines_run": lines_run, **({"at_most": at_most} if at_most else {}), **rounds(**settings)}
    blocks = {"manual": MANUAL, "split": {"type": SPLITTER, "config": split, "ui": {"x": -300, "y": 0}},
              **{f"l{k}": step(f"l{k}", gives=f"i{k}", x=300, y=-300 + 150 * k) for k in range(1, n + 1)},
              "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 0}}, "after": python("output = input",
                                                                                                 x=1200)}
    edges = ["manual.start -> split.after", *(f"split.lines -> l{k}.input" for k in range(1, n + 1)),
             *(f"l{k}.output -> join.lines" for k in range(1, n + 1)), "join.value -> after.input"]
    if handler:
        blocks["handler"] = python("output = input", x=1200, y=300)
        edges.append("join.error -> handler.input")
    return write_flow(folder, blocks, edges)


def each_line_flow(folder: Path, n: int, at_once=1, lines_run="one after another", runs_again=None, **settings) -> Path:
    """manual -> split (its lines one after another, so they finish in line order) -> l1 (top) to ln, each giving i1
    to in -> merge (a Merger, each line as it finishes) -> work (a test block, once per line: its key work/i<k>)."""
    merge = {"passes_on": EACH_LINE, "at_the_same_time": at_once, **rounds(**settings)}
    if runs_again:
        merge["runs_again_in"] = runs_again
    blocks = {"manual": MANUAL, "split": {"type": SPLITTER, "config": {"lines_run": lines_run},
                                          "ui": {"x": -300, "y": 0}},
              **{f"l{k}": step(f"l{k}", gives=f"i{k}", x=300, y=-300 + 150 * k) for k in range(1, n + 1)},
              "merge": {"type": MERGER, "config": merge, "ui": {"x": 800, "y": 0}}, "work": step("work", x=1200)}
    edges = ["manual.start -> split.after", *(f"split.lines -> l{k}.input" for k in range(1, n + 1)),
             *(f"l{k}.output -> merge.lines" for k in range(1, n + 1)), "merge.value -> work.input"]
    return write_flow(folder, blocks, edges)


# --- running -------------------------------------------------------------------------------------------------------

class Ran:
    """A run: its result (run_id, status, outputs), the events it told, in order, and its clock."""

    def __init__(self, result, events, clock):
        self.result, self.events, self.clock = result, events, clock
        self.status, self.run_id, self.outputs = result.status, result.run_id, result.outputs

    def logs(self, block: str) -> list[dict]:
        return [e for e in self.events if e["event"] == "log" and e.get("block") == block]

    def output(self, block: str, port: str):
        return self.outputs.get((block, port))


def run(folder: Path, flow: Path, clock="fake", cancel: threading.Event | None = None, sinks=(), **kw) -> Ran:
    """The flow run by the engine (its run history in the test's home), on a fake clock (or `clock`; None: the real
    one), stopped if still going after WATCHDOG real seconds (the test fails then); `sinks` are told its events too."""
    home = home_of(folder)
    clock = FakeClock() if clock == "fake" else clock
    if not isinstance(clock, FakeClock):
        fakeclock.reset()
    events, cancel, stuck = [], cancel or threading.Event(), []
    watchdog = threading.Timer(WATCHDOG, lambda: (stuck.append(True), cancel.set()))
    watchdog.daemon = True
    watchdog.start()
    try:
        result = run_flow(load_flow(flow), discover(home.blocks_dir), home, sinks=(events.append, *sinks), cancel=cancel,
                          clock=clock, **kw)
    finally:
        watchdog.cancel()
    assert not stuck, f"the run was still going after {WATCHDOG:g} s (real time); it ran {starts(folder)}"
    return Ran(result, events, clock)


def in_background(folder: Path, flow: Path, **kw) -> tuple[threading.Thread, list]:
    """run() in a thread: (the thread, [its Ran or the error it raised] once it ended)."""
    out = []

    def target():
        try:
            out.append(run(folder, flow, **kw))
        except BaseException as e:  # (the test asserts on it)
            out.append(e)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread, out


def block_statuses(folder: Path, run_id: int) -> dict:
    history = History(home_of(folder).history_db)
    try:
        return {b: r["status"] for b, r in history.blocks(run_id).items()}
    finally:
        history.close()


def failed_list(error) -> list[dict]:
    """The `failed` list of a group's error output."""
    assert isinstance(error, dict) and "failed" in error, f"the error output has no list of failed items: {error!r}"
    return error["failed"]


def failed_entries(error, name: str) -> dict:
    """{index: entry} of a group's error output's failed list, each entry checked to have its keys (`name`: "item" or
    "line")."""
    found = {}
    for entry in failed_list(error):
        assert {name, "index", "error", "tries"} <= set(entry), f"an entry of the failed list lacks a key: {entry!r}"
        found[entry["index"]] = entry
    return found


# --- A: each mode with each group and count ---------------------------------------------------------------------------

GROUPS = {  # kind, its settings, how many at once (None: no limit)
    "Loop one at a time": ("loop", {"at_once": 1}, 1),
    "Loop 3 at once": ("loop", {"at_once": 3}, 3),
    "lines at the same time": ("lines", {"lines_run": "at the same time"}, None),
    "lines one after another": ("lines", {"lines_run": "one after another"}, 1),
    "lines at most 2 at once": ("lines", {"lines_run": "at the same time", "at_most": 2}, 2),
    "Merger each line, 1 at once": ("each line", {"at_once": 1}, 1),
    "Merger each line, 2 at once": ("each line", {"at_once": 2}, 2),
}
CASES = {  # how many items, the ones (from 1) that fail every try
    "1 item that fails": (1, {1}),
    "all succeed": (4, set()),
    "all fail": (4, {1, 2, 3, 4}),
    "the first fails": (4, {1}),
    "the last fails": (4, {4}),
}


def group_flow(folder: Path, kind: str, settings: dict, n: int, mode: str) -> tuple[Path, list[str], str]:
    """The group's flow: (its path, the key of each item's failing block, the block whose outputs it passes on)."""
    if kind == "loop":
        return loop_flow(folder, [f"i{k}" for k in range(1, n + 1)], mode=mode, **settings), \
            [f"work/i{k}" for k in range(1, n + 1)], "each"
    if kind == "lines":
        return lines_flow(folder, n, mode=mode, **settings), [f"l{k}/None" for k in range(1, n + 1)], "join"
    return each_line_flow(folder, n, mode=mode, **settings), [f"work/i{k}" for k in range(1, n + 1)], "merge"


def group_param(name):
    marks = [pytest.mark.invariant("RL-18")] if name.startswith("Merger") else []
    return pytest.param(name, marks=marks, id=name)


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-3")
@pytest.mark.parametrize("mode", ["S", "G", "T"])
@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("group", [group_param(g) for g in GROUPS])
def test_a_each_mode_with_each_group_and_count(tmp_path, group, case, mode):
    """A1, A2 (A3 to A5 too: see the asserts). The items that fail, fail every try. S: no failed item is tried again,
    the group fails; one at a time, no item after the failed one starts (and a Loop says how many did not run). G:
    every item runs once. T (3 tries, a wait of 1 minute: the defaults): a failed item has its 3 tries, each round
    only once the round before it is over, waiting the minute. G and T with failures: the group passes on the items
    that worked, and lists the failed ones on its error output; with none, the error output does not fire."""
    kind, settings, at_once = GROUPS[group]
    n, failing = CASES[case]
    flow, keys, block = group_flow(tmp_path, kind, settings, n, mode)
    plan(tmp_path, {keys[k - 1]: ["fail"] * 5 for k in failing})

    ran = run(tmp_path, flow)

    count = {k: runs_of(tmp_path, keys[k - 1]) for k in range(1, n + 1)}
    entries = journal(tmp_path)
    started = {k for k, c in count.items() if c}
    assert all(e["outcome"] != "cancelled" for e in entries if e["at"] == "end"), entries  # (all ran to their end)
    assert ran.status == ("failed" if failing else "success"), ran.status
    error = ran.output(block, "error")
    if not failing:  # A5
        assert count == {k: 1 for k in range(1, n + 1)}, count
        assert error is None, error
        if kind == "loop":
            assert ran.output("each", "results") == [f"i{k}" for k in range(1, n + 1)]
        return
    first = min(failing)
    if mode == "S":  # A3
        assert error is not None
        assert all(count[k] == 1 for k in started), count  # no item tried again
        assert first in started
        if at_once == 1:  # one at a time: none after the failed one starts
            assert started == set(range(1, first + 1)), count
        if kind == "loop":
            assert ran.output("each", "results") is None  # (it failed: nothing on its normal output)
            not_run = n - len(started)
            assert (f"{not_run} not run" in error["error"]) == (not_run > 0), error["error"]
        return
    tries = 1 if mode == "G" else 3
    assert count == {k: tries if k in failing else 1 for k in range(1, n + 1)}, count
    name = "item" if kind == "loop" else "line"
    found = failed_entries(error, name)
    assert sorted(found) == sorted(failing), found
    for k, entry in found.items():
        assert entry["tries"] == tries, entry
        assert f"{keys[k - 1]} failed on run {tries}" in entry["error"], entry
        assert entry[name] == (f"i{k}" if kind == "loop" else f"l{k}"), entry
    if kind == "loop":  # A4 (all fail: an empty list)
        assert ran.output("each", "results") == [f"i{k}" for k in range(1, n + 1) if k not in failing]
        assert ran.output("after", "output") == [f"i{k}" for k in range(1, n + 1) if k not in failing]
    elif kind == "lines":
        assert ran.output("join", "value") == {f"l{k}": f"i{k}" for k in range(1, n + 1) if k not in failing}
    if mode == "T":  # rounds: a try only once every try of the round before it ended
        for r in (2, 3):
            later = [i for i, e in enumerate(entries) if e["at"] == "start" and e["run"] == r]
            before = [i for i, e in enumerate(entries) if e["at"] == "end" and e["run"] == r - 1]
            assert max(before) < min(later), entries
        assert ran.clock.elapsed() >= 2 * 60 - 1e-6, ran.clock.elapsed()  # (waited the minute before rounds 2, 3)


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-3")
@pytest.mark.parametrize("mode", ["S", "G", "T"])
@pytest.mark.parametrize("at_once", [1, 3])
def test_a6_a_loop_with_no_items_ends_at_once_with_an_empty_list_and_no_error(tmp_path, mode, at_once):
    """A6: 0 items, in every mode: it ends at once (no wait), with an empty normal output and no error output."""
    flow = loop_flow(tmp_path, [], at_once=at_once, mode=mode)

    ran = run(tmp_path, flow)

    assert ran.status == "success"
    assert ran.output("each", "results") == []
    assert ran.output("each", "error") is None
    assert ran.output("after", "output") == []
    assert ran.clock.elapsed() == 0 and journal(tmp_path) == []


@pytest.mark.invariant("RL-1")
def test_a3_stop_is_the_default_and_after_a_failure_no_new_item_starts_while_running_ones_end(tmp_path):
    """A3, with "If one fails" left out (stop, the default on a Loop): 3 at once, 6 items; item 1 fails while items 2
    and 3 run; items 2 and 3 end (they worked), items 4 to 6 never start and are "not run"; the Loop fails."""
    flow = loop_flow(tmp_path, [f"i{k}" for k in range(1, 7)], at_once=3)
    plan(tmp_path, {"work/i1": ["fail"], "work/i2": ["hold"], "work/i3": ["hold"]})

    seen = []
    thread, out = in_background(tmp_path, flow, sinks=[seen.append])
    try:
        wait_for(lambda: failure_said(seen, "each"), "the Loop to take in that item 1 failed", ran=out)
        time.sleep(0.3)  # (were it to start another item now, it would show)
    finally:
        go(tmp_path, "work", "i2")
        go(tmp_path, "work", "i3")
        thread.join(WATCHDOG)
    ran = out[0]

    assert not isinstance(ran, BaseException), ran
    assert sorted(starts(tmp_path)) == ["work/i1", "work/i2", "work/i3"]
    assert [e["outcome"] for e in journal(tmp_path) if e["at"] == "end"].count("ok") == 2
    assert ran.status == "failed"
    error = ran.output("each", "error")["error"]
    assert "1 of 6 items failed" in error and "3 not run" in error, error


@pytest.mark.invariant("RL-1")
@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("group", ["lines at most 2 at once", "Merger each line, 2 at once"])
def test_a3_stop_is_the_default_on_lines_and_each_line_runs_too(tmp_path, group):
    """A3 and the default "stop" on a Splitter's lines and a Merger's each-line runs (the maintainer's choice 2A):
    after a failure no new line (run) starts; the one already running ends. Lines: l1 fails while l2 runs (2 at
    most), l3 and l4 never start. Each line: the run for line 1 fails while line 2's runs; lines 3 and 4 arrive only
    after that (held), and get no run. The first is held until the second has started, and only then fails; the others
    are let go once the group said that failure in its Log."""
    if group.startswith("lines"):
        flow = lines_flow(tmp_path, 4, at_most=2)
        keys = ["l1/None", "l2/None", "l3/None", "l4/None"]
        plan(tmp_path, {"l1/None": ["holdfail"], "l2/None": ["hold"]})
        first, release, block = ("l1", None), [("l2", None)], "split"
    else:
        flow = each_line_flow(tmp_path, 4, at_once=2, lines_run="at the same time")
        keys = ["work/i1", "work/i2", "work/i3", "work/i4"]
        plan(tmp_path, {"l3/None": ["hold"], "l4/None": ["hold"], "work/i1": ["holdfail"], "work/i2": ["hold"]})
        first, release, block = ("work", "i1"), [("work", "i2"), ("l3", None), ("l4", None)], "merge"

    seen = []
    thread, out = in_background(tmp_path, flow, sinks=[seen.append])
    try:
        wait_for(lambda: keys[1] in starts(tmp_path), "the second to start", ran=out)
        go(tmp_path, *first)
        wait_for(lambda: failure_said(seen, block), "the group to take in that the first failed", ran=out)
        time.sleep(0.3)
    finally:
        for name, value in [first, *release]:
            go(tmp_path, name, value)
        thread.join(WATCHDOG)
    ran = out[0]

    assert not isinstance(ran, BaseException), ran
    assert [k for k in keys if k in starts(tmp_path)] == keys[:2]
    assert ran.status == "failed"


# --- B: tries, waits and the give-up time -----------------------------------------------------------------------------

@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b1_one_try_in_try_again_is_the_same_as_go_on(tmp_path):
    """B1: tries 1 in T: no second try; the run ends as in G."""
    ended = {}
    for mode, settings in (("T", {"tries": 1}), ("G", {})):
        folder = tmp_path / mode
        folder.mkdir()
        flow = loop_flow(folder, ["i1", "i2", "i3"], mode=mode, **settings)
        plan(folder, {"work/i2": ["fail", "fail"]})
        ran = run(folder, flow)
        ended[mode] = (starts(folder), ran.status, ran.output("each", "results"),
                       [(e["item"], e["index"], e["tries"]) for e in failed_list(ran.output("each", "error"))])

    assert ended["T"] == ended["G"] == (["work/i1", "work/i2", "work/i3"], "failed", ["i1", "i3"], [("i2", 2, 1)])


@pytest.mark.invariant("RL-3")
def test_b2_two_tries_give_each_failed_item_exactly_one_more_try(tmp_path):
    """B2."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="T", tries=2)
    plan(tmp_path, {"work/i2": ["fail"] * 3, "work/i3": ["fail"] * 3})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["work/i1", "work/i2", "work/i3", "work/i2", "work/i3"]
    assert [(e["item"], e["tries"]) for e in failed_list(ran.output("each", "error"))] == [("i2", 2), ("i3", 2)]
    assert ran.output("each", "results") == ["i1"]


@pytest.mark.invariant("RL-3")
def test_b3_a_wait_of_0_starts_the_next_round_as_soon_as_the_last_one_ends(tmp_path):
    """B3: no time passes on the run's clock; item 1 is tried again right after item 3 ended."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], mode="T", wait="0")
    plan(tmp_path, {"work/i1": ["fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["work/i1", "work/i2", "work/i3", "work/i1"]
    assert ran.clock.elapsed() == 0
    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-3")
@pytest.mark.parametrize("others_take, waited", [(120, 120), (20, 60)])
def test_b4_the_wait_is_counted_from_the_items_own_failure(tmp_path, others_take, waited):
    """B4: a wait of 1 minute. Item 2 takes 2 minutes, longer than the wait: item 1's next try starts as soon as
    round 1 ends, 2 minutes after its failure. Item 2 takes 20 s: it waits only the rest, 60 s after its failure."""
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="T", wait="1m")
    plan(tmp_path, {"work/i1": ["fail", "ok"], "work/i2": [f"take:{others_take}"]})

    ran = run(tmp_path, flow)

    entries = journal(tmp_path)
    failed_at = next(e["t"] for e in entries if e["at"] == "end" and e["key"] == "work/i1")
    again_at = next(e["t"] for e in entries if e["at"] == "start" and e["key"] == "work/i1" and e["run"] == 2)
    assert again_at - failed_at == pytest.approx(waited, abs=0.01)
    assert ran.status == "success"


@pytest.mark.invariant("RL-3")
def test_b5_each_round_holds_only_the_items_that_failed_in_the_one_before_and_tries_count_per_item(tmp_path):
    """B5: items 2 and 3 fail in round 1, item 3 again in round 2: round 3 holds only item 3, its third try."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3", "i4"], mode="T")
    plan(tmp_path, {"work/i2": ["fail", "ok"], "work/i3": ["fail", "fail", "ok"]})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["work/i1", "work/i2", "work/i3", "work/i4", "work/i2", "work/i3", "work/i3"]
    assert ran.status == "success" and ran.output("each", "error") is None
    assert ran.output("each", "results") == ["i1", "i2", "i3", "i4"]


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b6_the_give_up_time_reached_during_a_wait_starts_no_try(tmp_path):
    """B6: a wait of 1 hour, give up after 30 minutes (counted from the end of round 1): item 1's next try would
    come after the give-up time, so none starts; it is reported as still failing, and the Loop never waits past the
    give-up time."""
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="T", wait="1h", give_up="30m")
    plan(tmp_path, {"work/i1": ["fail"] * 3})

    ran = run(tmp_path, flow)

    assert starts(tmp_path) == ["work/i1", "work/i2"]
    assert [(e["item"], e["tries"]) for e in failed_list(ran.output("each", "error"))] == [("i1", 1)]
    assert ran.output("each", "results") == ["i2"]
    assert ran.clock.elapsed() <= 30 * 60 + 0.01, ran.clock.elapsed()


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("second_try_takes", [900, 600], ids=["B7 past the give-up time", "B8 up to it exactly"])
def test_b7_b8_a_try_under_way_at_the_give_up_time_runs_to_its_end_and_no_try_follows(tmp_path, second_try_takes):
    """B7: give up after 10 minutes, a wait of 0; item 1's second try takes 15 minutes: it runs to its end (it is not
    cut short) and no third try starts. B8: it takes 10 minutes, ending exactly at the give-up time: no third try."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="0", give_up="10m")
    plan(tmp_path, {"work/i1": ["fail", f"takefail:{second_try_takes}", "ok"]})

    ran = run(tmp_path, flow)

    entries = journal(tmp_path)
    assert starts(tmp_path) == ["work/i1", "work/i1"]
    assert [e["outcome"] for e in entries if e["at"] == "end"] == ["fail", "fail"]
    assert entries[-1]["t"] - entries[0]["t"] == pytest.approx(second_try_takes, abs=0.01)
    assert [(e["item"], e["tries"]) for e in failed_list(ran.output("each", "error"))] == [("i1", 2)]


# --- F: places and the block's own Retry --------------------------------------------------------------------------

@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-10")
def test_f2_an_item_waiting_for_its_blocks_own_retry_gives_its_place_and_takes_the_next_free_one(tmp_path):
    """F2, on the real clock: one at a time; item 1's block fails, its own Retry waits 1 s: meanwhile item 2 runs (in
    the place item 1 gave). Item 2 is held well past that second: item 1 does not run again until item 2 ended, then
    takes the free place and works."""
    flow = loop_flow(tmp_path, ["i1", "i2"], mode="G", retry={"policy": "fixed", "delay": "1s", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail", "ok"], "work/i2": ["hold"]})

    thread, out = in_background(tmp_path, flow, clock=None)
    try:
        wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start while item 1 waits", 10, ran=out)
        assert starts(tmp_path) == ["work/i1", "work/i2"]
        time.sleep(2.0)  # (item 1's own wait is over)
        assert starts(tmp_path) == ["work/i1", "work/i2"]
    finally:
        go(tmp_path, "work", "i2")
        thread.join(WATCHDOG)
    ran = out[0]

    assert not isinstance(ran, BaseException), ran
    assert [(e["at"], e["key"]) for e in journal(tmp_path)] == [
        ("start", "work/i1"), ("end", "work/i1"), ("start", "work/i2"), ("end", "work/i2"), ("start", "work/i1"),
        ("end", "work/i1")]
    assert ran.status == "success" and ran.output("each", "results") == ["i1", "i2"]


@pytest.mark.invariant("RL-10")
@pytest.mark.invariant("RL-3")
def test_f3_the_blocks_own_retry_comes_first_within_each_try(tmp_path):
    """F3: the block's own Retry with 2 attempts and T with 3 tries: the block runs 6 times, 2 attempts per try."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", retry={"policy": "fixed", "delay": "10s", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["fail"] * 10})

    ran = run(tmp_path, flow)

    assert [e["attempt"] for e in journal(tmp_path) if e["at"] == "start"] == [1, 2, 1, 2, 1, 2]
    assert [(e["item"], e["tries"]) for e in failed_list(ran.output("each", "error"))] == [("i1", 3)]


@pytest.mark.invariant("RL-10")
@pytest.mark.invariant("RL-3")
def test_f4_with_a_timeout_too_each_attempt_is_cut_by_it_and_the_counts_are_as_without(tmp_path):
    """F4: Timeout (0.3 s, real time), the block's own Retry (2 attempts) and T (3 tries): the block never ends by
    itself; each of its 6 attempts is ended by the Timeout."""
    flow = loop_flow(tmp_path, ["i1"], mode="T", wait="0", timeout="300ms",
                     retry={"policy": "fixed", "delay": "1s", "max_attempts": 2})
    plan(tmp_path, {"work/i1": ["hold"] * 10})

    ran = run(tmp_path, flow)

    entries = journal(tmp_path)
    assert [e["attempt"] for e in entries if e["at"] == "start"] == [1, 2, 1, 2, 1, 2]
    assert all(e["outcome"] == "cancelled" for e in entries if e["at"] == "end")  # (each ended by the Timeout)
    [entry] = failed_list(ran.output("each", "error"))
    assert entry["tries"] == 3 and "timed out after 0.3 s" in entry["error"], entry


# --- I: what a group passes on at the end -----------------------------------------------------------------------------

@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("handled", [False, True], ids=["error output not connected", "error output connected"])
def test_i1_i2_go_on_passes_on_the_good_items_and_lists_the_failed_ones(tmp_path, handled):
    """I1: G, 2 of 5 fail: the normal output gives the 3 results (the block after it runs), the error output the 2
    failed items with their errors. I2: connected, the run succeeds; not connected, the block after the normal
    output still runs, and the run fails."""
    flow = loop_flow(tmp_path, [f"i{k}" for k in range(1, 6)], mode="G", handler=handled)
    plan(tmp_path, {"work/i2": ["fail"], "work/i4": ["fail"]})

    ran = run(tmp_path, flow)

    assert ran.output("each", "results") == ["i1", "i3", "i5"]
    assert ran.output("after", "output") == ["i1", "i3", "i5"]
    found = failed_entries(ran.output("each", "error"), "item")
    assert {k: (e["item"], e["tries"]) for k, e in found.items()} == {2: ("i2", 1), 4: ("i4", 1)}
    assert "work/i2 failed on run 1" in found[2]["error"] and "work/i4 failed on run 1" in found[4]["error"]
    assert block_statuses(tmp_path, ran.run_id)["each"] == "failed"
    if handled:
        assert failed_list(ran.output("handler", "output")) == failed_list(ran.output("each", "error"))
    assert ran.status == ("success" if handled else "failed")


@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("mode", ["S", "G", "T"])
def test_i3_the_merger_joining_the_lines_passes_on_the_lines_that_worked_and_lists_the_others(tmp_path, mode):
    """I3: a Splitter's 3 lines, l2 fails every try, joined by a Merger (all lines together). G and T: the lines that
    worked go out on its normal output, as {line: output} (the block after it runs), the failed one on its error
    output. S: it fails, as today."""
    flow = lines_flow(tmp_path, 3, mode=mode)
    plan(tmp_path, {"l2/None": ["fail"] * 5})

    ran = run(tmp_path, flow)

    assert ran.status == "failed"
    error = ran.output("join", "error")
    if mode == "S":
        assert ran.output("join", "value") is None and "l2/None failed on run 1" in error["error"], error
        return
    assert ran.output("join", "value") == ran.output("after", "output") == {"l1": "i1", "l3": "i3"}
    found = failed_entries(error, "line")
    assert {k: (e["line"], e["tries"]) for k, e in found.items()} == {2: ("l2", 1 if mode == "G" else 3)}


# --- K: the Merger's each-line runs -----------------------------------------------------------------------------------

@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("runs_again", ["the order the lines finished", "line order"])
def test_k2_runs_again_in_keeps_its_order_for_the_runs_a_carried_on_run_does_again(tmp_path, runs_again):
    """K2: lines at the same time finish bottom first (l3, then l2, then l1: they take 0, 0.9 and 1.8 s); the runs
    for l1 and l3 fail both their tries (T, 2 tries). Run from the Merger on: the runs it does again (their third
    run works) go in the order the lines finished (l3, l1), or in line order (l1, l3), as Runs again in says."""
    flow = each_line_flow(tmp_path, 3, lines_run="at the same time", runs_again=runs_again, mode="T", tries=2,
                          wait="0")
    plan(tmp_path, {"l1/None": ["sleep:1.8"], "l2/None": ["sleep:0.9"],
                    "work/i1": ["fail", "fail", "ok"], "work/i3": ["fail", "fail", "ok"]})
    first = run(tmp_path, flow)
    work = [key for key in starts(tmp_path) if key.startswith("work/")]
    assert first.status == "failed"
    assert work[:3] == ["work/i3", "work/i2", "work/i1"] and sorted(work[3:]) == ["work/i1", "work/i3"], work
    done = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id)

    expected = ["work/i3", "work/i1"] if runs_again.startswith("the order") else ["work/i1", "work/i3"]
    assert starts(tmp_path)[done:] == expected
    assert again.status == "success"


@pytest.mark.invariant("RL-18")
@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-3")
def test_k3_a_line_tried_again_later_gets_its_merger_run_later_and_each_keeps_its_own_n(tmp_path):
    """K3: a Splitter (at most 2 lines at once) and its Merger (each line as it finishes, 1 run at once), both in T.
    Line l2 fails its first try: it is tried again after the others, and its run after the Merger comes only once it
    worked, after the runs of l1 and l3. Never more than 2 lines, nor more than 1 run after the Merger, at once."""
    flow = each_line_flow(tmp_path, 3, lines_run="at the same time", mode="T", wait="0")
    split = yaml.safe_load(flow.read_text(encoding="utf-8"))
    split["blocks"]["split"]["config"].update({"at_most": 2, **rounds("T", wait="0")})
    flow.write_text(yaml.safe_dump(split, sort_keys=False), encoding="utf-8")
    plan(tmp_path, {"l1/None": ["sleep:0.05"], "l2/None": ["fail", "sleep:0.05"], "l3/None": ["sleep:0.05"],
                    "work/i1": ["sleep:0.05"], "work/i3": ["sleep:0.05"]})

    ran = run(tmp_path, flow)

    entries = journal(tmp_path)
    l2_worked = next(i for i, e in enumerate(entries) if e["at"] == "end" and e["key"] == "l2/None" and e["run"] == 2)
    work = [(i, e["key"]) for i, e in enumerate(entries) if e["at"] == "start" and e["key"].startswith("work/")]
    assert [key for _, key in work][-1] == "work/i2" and sorted(key for _, key in work) == [
        "work/i1", "work/i2", "work/i3"]
    assert dict((key, i) for i, key in work)["work/i2"] > l2_worked
    assert most_at_once(tmp_path, "l") <= 2 and most_at_once(tmp_path, "work/") == 1
    assert ran.status == "success"
