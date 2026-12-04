"""The model of a group's items (specs/formal/ItemRounds.tla, stage 7a's design "Tests and the model"): TLC finds no
behaviour of it that breaks RL-3, RL-4, RL-7, RL-8, RL-9 or RL-11 (at most N at once, no item twice at once, a retry
resumes at the failed block, up to the set tries, no try again once the give-up time has come, Stop ends every wait
and shows unfinished items as stopped, no new try while the old query may still run, and it always ends); each design
rule is what keeps its invariant (with the rule off, TLC finds the break); and a trace of the real taskloom/rounds.py
is a behaviour of the model (specs/formal/TraceItemRounds.tla), as tests/test_server_lock_model.py checks the
scheduler's. TLC runs here, so these tests need java and tla2tools.jar 1.7.4 (packaging/tla_trace.py finds it)."""

import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import tla_trace  # noqa: E402

from taskloom import rounds  # noqa: E402
from taskloom.rounds import TRY_AGAIN, Rounds  # noqa: E402

pytestmark = pytest.mark.skipif(
    shutil.which("java") is None or not tla_trace.jar().is_file(),
    reason=f"the model check runs TLC: it needs java on the PATH and tla2tools.jar 1.7.4 at {tla_trace.jar()} "
           "(or $TLA2TOOLS_JAR)")

SPEC = tla_trace.SPEC
RULES = ["ResumeAtFailedBlock", "TriesLimit", "GiveUpStopsTries", "StopEndsWaits", "PausedGivesPlace",
         "OneTryAtATime", "WaitForOldQuery"]
INVARIANTS = ["AtMostN", "NoItemTwice", "NoTryWhileDraining", "NoWorkedBlockAgain", "TriesBounded",
              "NoStartAfterGiveUp", "NothingWaitsAfterStop", "StoppedNotFailed"]


def tlc(folder: Path, spec: str, config: str) -> str:
    """TLC's output for the module `spec` of specs/formal with the configuration `config` (a file in specs/formal or
    in `folder`, found by its name, as packaging/tla_trace.py runs it)."""
    folder.mkdir(parents=True, exist_ok=True)
    command = ["java", "-XX:+UseParallelGC", "-Xmx1g", f"-DTLA-Library={folder}", "-cp", str(tla_trace.jar()),
               "tlc2.TLC", "-workers", "1", "-metadir", str(folder / "states"), "-config", config, str(SPEC / spec)]
    for _ in range(3):  # (TLC 1.7.4 now and then fails to parse a spec it parses the next time: not a verdict)
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, errors="replace", timeout=1800)
        shutil.rmtree(folder / "states", ignore_errors=True)
        if "Parsing or semantic analysis failed" not in done.stdout + done.stderr:
            break
    return done.stdout + done.stderr


def with_rules_off(folder: Path, rules: list[str], checks: str, items: str = "{1, 2, 3}") -> str:
    """ItemRounds.cfg with `rules` off, checking only `checks` (written as folder/Off.cfg)."""
    cfg = (SPEC / "ItemRounds.cfg").read_text(encoding="utf-8")
    cfg = cfg[:cfg.index("INVARIANTS")].replace("Items = {1, 2, 3}", f"Items = {items}")
    for rule in rules:
        assert f"{rule} = TRUE" in cfg, cfg
        cfg = cfg.replace(f"{rule} = TRUE", f"{rule} = FALSE")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Off.cfg").write_text(cfg + checks + "\n", encoding="utf-8")
    return "Off.cfg"


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-9")
@pytest.mark.invariant("RL-11")
def test_the_model_of_a_groups_items_keeps_its_invariants_and_always_ends(tmp_path):
    out = tlc(tmp_path, "ItemRounds.tla", "ItemRounds.cfg")

    assert "Model checking completed. No error has been found." in out, out[-4000:]
    cfg = (SPEC / "ItemRounds.cfg").read_text(encoding="utf-8")
    assert all(f"    {name}\n" in cfg for name in INVARIANTS), cfg
    assert "PROPERTIES\n    AlwaysEnds" in cfg, cfg
    assert all(f"{rule} = TRUE" in cfg for rule in RULES), cfg
    assert "Items = {1, 2, 3}" in cfg and "N = 2" in cfg and "Tries = 3" in cfg and "Blocks = 2" in cfg, cfg


@pytest.mark.parametrize("rule, invariant", [
    pytest.param("ResumeAtFailedBlock", "NoWorkedBlockAgain", marks=pytest.mark.invariant("RL-4")),
    pytest.param("TriesLimit", "TriesBounded", marks=pytest.mark.invariant("RL-7")),
    pytest.param("GiveUpStopsTries", "NoStartAfterGiveUp",
                 marks=[pytest.mark.invariant("RL-3"), pytest.mark.invariant("RL-7")]),
    pytest.param("StopEndsWaits", "NothingWaitsAfterStop", marks=pytest.mark.invariant("RL-8")),
    pytest.param("StopEndsWaits", "StoppedNotFailed", marks=pytest.mark.invariant("RL-8")),
    pytest.param("PausedGivesPlace", "AtMostN", marks=pytest.mark.invariant("RL-9")),
    pytest.param("OneTryAtATime", "NoItemTwice", marks=pytest.mark.invariant("RL-9")),
    pytest.param("WaitForOldQuery", "NoTryWhileDraining", marks=pytest.mark.invariant("RL-11")),
])
def test_each_design_rule_is_what_keeps_its_invariant(tmp_path, rule, invariant):
    """With one rule off, TLC finds the behaviour that breaks the invariant it keeps: what the model checks is the
    rule, not a slip in the model."""
    out = tlc(tmp_path, "ItemRounds.tla", with_rules_off(tmp_path, [rule], f"INVARIANT {invariant}"))

    assert f"Error: Invariant {invariant} is violated." in out, out[-4000:]


@pytest.mark.invariant("RL-7")
def test_without_the_tries_limit_and_the_give_up_time_a_group_can_go_on_for_ever(tmp_path):
    """The two rules together are what make every group end: with both off, TLC finds an item tried again for ever
    (two items are enough to show it)."""
    out = tlc(tmp_path, "ItemRounds.tla",
              with_rules_off(tmp_path, ["TriesLimit", "GiveUpStopsTries"], "PROPERTY AlwaysEnds", items="{1, 2}"))

    assert "Temporal properties were violated." in out, out[-4000:]


# --- a trace of the real taskloom/rounds.py --------------------------------------------------------------------------

NAMES = {rounds.WAITING: "waiting", rounds.RUNNING: "running", rounds.PAUSED: "paused", rounds.READY: "ready",
         rounds.DONE: "done", rounds.FAILED: "failed", rounds.NEVER: "never", rounds.STOPPED: "stopped",
         rounds.GIVEN_UP: "givenup", rounds.NOT_RUN: "notrun"}
MINUTE = 60.0


class Code:
    """Drives a Rounds of 3 items, 2 at once, 3 tries, a wait of 1 minute and a give-up time of 3 minutes (the trace
    cfg's bounds, a tick being a minute), as the engine does: it calls start after every change, and ends, pauses and
    resumes only items in the matching state (once Stop is pressed, a running item ends only as finished or as
    stopped by it). It records each call as the model's actions, with what the code showed after each."""

    def __init__(self):
        self.r = Rounds(TRY_AGAIN, 2, tries=3, wait=MINUTE, give_up=3 * MINUTE)
        for _ in range(3):
            self.r.add(0.0)
        self.r.close()
        self.now = 0.0
        self.events: list[dict] = []
        self.stopping = False
        self.retried: set[int] = set()  # items whose try has used its block's own Retry (once per try here)

    def shown(self) -> tuple[list[str], list[int]]:
        return [self.r.state(k) for k in range(3)], [self.r.tries(k) for k in range(3)]

    def record(self, kind: str, k: int | None, states: list[str], tries: list[int]):
        self.events.append({"kind": kind, "item": 0 if k is None else k + 1,
                            "state": tuple(NAMES.get(s, str(s)) for s in states), "tries": tuple(tries)})

    def call(self, kind: str, k: int | None, act):
        """One call that is one action of the model, then the give-ups it made (an item still failing once the
        give-up time has come is given up: the model's GiveUp)."""
        (s0, _) = self.shown()
        act()
        (s1, t1) = self.shown()
        given_up = [j for j in range(3) if s1[j] == rounds.GIVEN_UP and s0[j] != rounds.GIVEN_UP]
        shown = [rounds.FAILED if j in given_up else s for j, s in enumerate(s1)]
        self.record(kind, k, shown, t1)
        for j in given_up:
            shown[j] = rounds.GIVEN_UP
            self.record("GiveUp", j, shown, t1)

    def start(self):
        """start(now) is up to three kinds of the model's actions: items whose own Retry wait is over take places,
        items still failing at the give-up time are given up, and the returned items begin new tries."""
        (s0, t0) = self.shown()
        got = self.r.start(self.now)
        (s1, t1) = self.shown()
        states, tries = list(s0), list(t0)
        for j in range(3):
            if s0[j] == rounds.READY and s1[j] == rounds.RUNNING and j not in got:
                states[j] = rounds.RUNNING
                self.record("TakePlace", j, states, tries)
        for j in range(3):
            if s1[j] == rounds.GIVEN_UP and s0[j] != rounds.GIVEN_UP:
                states[j] = rounds.GIVEN_UP
                self.record("GiveUp", j, states, tries)
        for j in got:
            states[j], tries[j] = s1[j], t1[j]
            self.retried.discard(j)
            self.record("Start", j, states, tries)
        if (states, tries) != (s1, t1):
            self.record(f"start({self.now}) changed more than this", None, s1, t1)

    def items(self, state: str) -> list[int]:
        return [k for k in range(3) if self.r.state(k) == state]

    def tick(self):
        self.now += MINUTE
        self.record("Tick", None, *self.shown())

    def move(self, rng: random.Random, move: str):
        running, paused = self.items(rounds.RUNNING), self.items(rounds.PAUSED)
        if move == "tick":
            self.tick()
        elif move == "stop" and not self.stopping:
            self.stopping = True
            self.call("Stop", None, lambda: self.r.stop(self.now))
        elif move == "resume" and paused:
            k = rng.choice(paused)
            self.call("Resume", k, lambda: self.r.resume(k))
        elif running:
            k = rng.choice(running)
            if move == "finish":
                self.call("Finish", k, lambda: self.r.finish(k, self.now))
            elif self.stopping:
                self.call("Stopped", k, lambda: self.r.stopped(k, self.now))
            elif move == "fail":
                self.call("Fail", k, lambda: self.r.fail(k, self.now, None))
            elif move == "fail for good":
                self.call("FailForGood", k, lambda: self.r.fail(k, self.now, "the database refused the query"))
            elif move == "pause" and k not in self.retried:
                self.retried.add(k)
                self.call("Pause", k, lambda: self.r.pause(k))


def run(seed: int) -> Code:
    rng = random.Random(seed)
    code = Code()
    moves, weights = ["tick", "finish", "fail", "fail for good", "pause", "resume", "stop"], [3, 3, 4, 1, 2, 2, 0.3]
    for _ in range(40):
        code.start()
        code.move(rng, rng.choices(moves, weights)[0])
    for _ in range(80):  # then to the end: every item ends, given up or stopped
        if code.r.over():
            break
        code.start()
        move = "resume" if code.items(rounds.PAUSED) else rng.choice(["finish", "fail"])
        if not code.items(rounds.RUNNING) and move != "resume":
            move = "tick"
        code.move(rng, move)
    assert code.r.over(), f"seed {seed}: the group did not end: {code.shown()}"
    return code


def check(tmp_path: Path, events: list[dict]) -> str:
    (tmp_path / "ItemRoundsTrace.tla").write_text(
        "---- MODULE ItemRoundsTrace ----\n"
        "Trace == <<\n    " + ",\n    ".join(tla_trace.tla(e) for e in events) + "\n>>\n====\n", encoding="utf-8")
    return tlc(tmp_path, "TraceItemRounds.tla", "TraceItemRounds.cfg")


def unmatched(out: str, events: list[dict]) -> str:
    depth = re.search(r"depth of the complete state graph search is (\d+)", out)
    first = int(depth.group(1)) if depth else 0
    return (f"no behaviour of the model matches the code's trace from its event {first}: "
            f"{events[first - 1] if 0 < first <= len(events) else None}\n" + out[-3000:])


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-9")
@pytest.mark.parametrize("seed", range(8))
def test_a_trace_of_the_real_rounds_is_a_behaviour_of_the_model(tmp_path, seed):
    """Random finishes, failures, failures for good, pauses for a block's own Retry, minutes passing and Stop, on
    taskloom/rounds.py: every step's states and tries must be ones the model reaches by that step."""
    code = run(seed)

    out = check(tmp_path, code.events)

    assert "Invariant TraceIncomplete is violated" in out, unmatched(out, code.events)


def written(*steps: tuple) -> list[dict]:
    return [{"kind": kind, "item": item, "state": tuple(states.split()), "tries": tries}
            for kind, item, states, tries in steps]


# Three items, two at once: item 1 fails; the others finish; after its wait of one tick, item 1 is tried again.
GOOD = [("Start", 1, "running waiting waiting", (1, 0, 0)), ("Start", 2, "running running waiting", (1, 1, 0)),
        ("Fail", 1, "failed running waiting", (1, 1, 0)), ("Start", 3, "failed running running", (1, 1, 1)),
        ("Finish", 2, "failed done running", (1, 1, 1)), ("Finish", 3, "failed done done", (1, 1, 1)),
        ("Tick", 0, "failed done done", (1, 1, 1)), ("Start", 1, "running done done", (2, 1, 1)),
        ("Finish", 1, "done done done", (2, 1, 1))]


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-9")
@pytest.mark.parametrize("steps, matches", [
    pytest.param(GOOD, True, id="a good trace"),
    pytest.param(GOOD[:2] + [("Start", 3, "running running running", (1, 1, 1))], False, id="three at once"),
    pytest.param(GOOD[:6] + GOOD[7:], False, id="tried again before its wait"),
    pytest.param(GOOD[:7] + [GOOD[6]] * 2 + GOOD[7:], False, id="tried again at the give-up time"),
])
def test_the_trace_check_tells_a_behaviour_of_the_model_from_one_that_breaks_a_promise(tmp_path, steps, matches):
    """The link to the code is not empty: a trace that breaks RL-3 or RL-9 is not matched."""
    out = check(tmp_path, written(*steps))

    if matches:
        assert "Invariant TraceIncomplete is violated" in out, out[-3000:]
    else:
        assert "Model checking completed. No error has been found." in out, out[-3000:]
