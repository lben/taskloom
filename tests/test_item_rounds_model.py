"""The model of a group's items (specs/formal/ItemRounds.tla, stage 7a's design "Tests and the model", with stage 7b's
outcomes): TLC finds no behaviour of it that breaks RL-3, RL-4, RL-7, RL-8, RL-9, RL-11 or RL-14 (at most N at once, no
item twice at once, a retry resumes at the failed block, up to the set tries, no try again once the give-up time has
come, Stop ends every wait and shows unfinished items as stopped, no new try while the old query may still run, a "may
have happened" never tried again by itself unless its block is marked safe to repeat, "needs you" final, and it always
ends); each design rule is what keeps its invariant (with the rule off, TLC finds the break); the model reaches what
stage 7b added (an item that needs you, and a server's wait longer than the give-up time, both kept and given up); and a
trace of the real taskloom/rounds.py is a behaviour of the model (specs/formal/TraceItemRounds.tla), as
tests/test_server_lock_model.py checks the scheduler's. TLC runs here, so these tests need java and tla2tools.jar 1.7.4
(packaging/tla_trace.py finds it)."""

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
         "OneTryAtATime", "WaitForOldQuery", "NoRepeatMayHave", "KeepHandled"]
INVARIANTS = ["AtMostN", "NoItemTwice", "NoTryWhileDraining", "NoWorkedBlockAgain", "TriesBounded",
              "NoStartAfterGiveUp", "NothingWaitsAfterStop", "StoppedNotFailed", "NoMayHaveAgain"]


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


def with_rules_off(folder: Path, rules: list[str], checks: str, items: str = "{1, 2, 3}", blocks: int = 0) -> str:
    """ItemRounds.cfg with `rules` off, checking only `checks` (written as folder/Off.cfg); `blocks`: so many blocks
    per item instead of the cfg's."""
    cfg = (SPEC / "ItemRounds.cfg").read_text(encoding="utf-8")
    cfg = cfg[:cfg.index("INVARIANTS")].replace("Items = {1, 2, 3}", f"Items = {items}")
    if blocks:
        cfg = re.sub(r"Blocks = \d+", f"Blocks = {blocks}", cfg)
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
@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-16")
def test_the_model_of_a_groups_items_keeps_its_invariants_and_always_ends(tmp_path):
    """T1 (stage 7b): the same run checks the outcomes: a "may have happened" never run again by itself unless safe to
    repeat (NoMayHaveAgain), a worked block never run again (NoWorkedBlockAgain), "needs you" final (NeedsYouFinal),
    at most N at once with a wait per item (AtMostN), with server's waits up to MaxAsk = 4 ticks, longer than the
    give-up time of 3."""
    out = tlc(tmp_path, "ItemRounds.tla", "ItemRounds.cfg")

    assert "Model checking completed. No error has been found." in out, out[-4000:]
    cfg = (SPEC / "ItemRounds.cfg").read_text(encoding="utf-8")
    assert all(f"    {name}\n" in cfg for name in INVARIANTS), cfg
    assert re.search(r"PROPERTIES\n(    \w+\n)*    AlwaysEnds\b", cfg), cfg
    assert re.search(r"PROPERTIES\n(    \w+\n)*    NeedsYouFinal\b", cfg), cfg  # T1
    assert all(f"{rule} = TRUE" in cfg for rule in RULES), cfg
    assert "Items = {1, 2, 3}" in cfg and "N = 2" in cfg and "Tries = 3" in cfg and "Blocks = 2" in cfg, cfg
    assert "MaxAsk = 4" in cfg and "GiveUp = 3" in cfg, cfg  # T1: a server's wait longer than the give-up time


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


# --- T1: the outcomes in the model (stage 7b) -------------------------------------------------------------------------

# T1
@pytest.mark.parametrize("rule, invariant, blocks", [
    pytest.param("NoRepeatMayHave", "NoMayHaveAgain", 0, marks=pytest.mark.invariant("RL-14")),
    pytest.param("KeepHandled", "NoMayHaveAgain", 0, marks=pytest.mark.invariant("RL-14")),
    # (a worked block run again after a handled one needs a third block: the handled one, the worked one, the failed
    # one; P5 of stage 7b's combinations)
    pytest.param("KeepHandled", "NoWorkedBlockAgain", 3,
                 marks=[pytest.mark.invariant("RL-4"), pytest.mark.invariant("RL-14")]),
])
def test_t1_without_its_rule_a_may_have_happened_or_a_worked_block_would_be_run_again(tmp_path, rule, invariant,
                                                                                     blocks):
    """With NoRepeatMayHave off, an item whose block may have done its work is tried again and that block runs again;
    with KeepHandled off, a try again after a later block's failure runs again the block whose "may have happened"
    went to its error output, and the worked blocks after it."""
    out = tlc(tmp_path, "ItemRounds.tla",
              with_rules_off(tmp_path, [rule], f"INVARIANT {invariant}", items="{1, 2}", blocks=blocks))

    assert f"Error: Invariant {invariant} is violated." in out, out[-4000:]


# What these checks ask of the model, in its own words: an item's state and tries, the ticks until the give-up time
# (giveUpLeft, -1 until round 1 is over) and until its next try (waitLeft, Max(Wait, ask) at its failure), and the
# blocks marked safe to repeat or whose error output is connected (safe, handled). `asked` remembers each failure that
# left an item waiting longer than the give-up time, with the item's tries then.
CHECKS = r"""---- MODULE ItemRoundsChecks ----
EXTENDS ItemRounds
VARIABLE asked
CheckInit == Init /\ asked = {}
CheckNext == /\ Next
             /\ asked' = asked \union {<<i, tries[i]>> : i \in {j \in Items : /\ state[j] # "failed"
                                                                            /\ state'[j] = "failed"
                                                                            /\ waitLeft'[j] > GiveUp}}
CheckSpec == CheckInit /\ [][CheckNext]_<<vars, asked>>
\* every block marked safe to repeat, or every block's error output connected
SafeOrHandledSpec == /\ CheckInit
                     /\ \/ safe = BlockSet /\ handled = {}
                        \/ safe = {} /\ handled = BlockSet
                     /\ [][CheckNext]_<<vars, asked>>

NeverNeedsYou == \A i \in Items : state[i] # "needsyou"
StaysNeedsYou == [][\A i \in Items : state[i] = "needsyou" => state'[i] = "needsyou"]_<<vars, asked>>
NeverGivenUpBeforeTheGiveUpTime == \A i \in Items : state[i] = "givenup" => giveUpLeft = 0
LongWaitNeverTriedAgain == \A p \in asked : tries[p[1]] = p[2]
====
"""


def model_check(folder: Path, spec: str, checks: str) -> str:
    """TLC's output for CHECKS's `spec` (two items, the other constants as in ItemRounds.cfg), checking `checks`."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(SPEC / "ItemRounds.tla", folder / "ItemRounds.tla")
    (folder / "ItemRoundsChecks.tla").write_text(CHECKS, encoding="utf-8")
    cfg = (SPEC / "ItemRounds.cfg").read_text(encoding="utf-8")
    cfg = cfg[:cfg.index("INVARIANTS")].replace("Items = {1, 2, 3}", "Items = {1, 2}")
    cfg = cfg.replace("SPECIFICATION Spec", f"SPECIFICATION {spec}")
    (folder / "Checks.cfg").write_text(cfg + checks + "\n", encoding="utf-8")
    return tlc(folder, str(folder / "ItemRoundsChecks.tla"), "Checks.cfg")


# T1
@pytest.mark.invariant("RL-14")
def test_t1_an_item_can_come_to_need_you_and_from_then_on_it_always_needs_you(tmp_path):
    reached = model_check(tmp_path / "reached", "CheckSpec", "INVARIANT NeverNeedsYou")
    kept = model_check(tmp_path / "kept", "CheckSpec", "PROPERTY StaysNeedsYou")

    assert "Error: Invariant NeverNeedsYou is violated." in reached, reached[-4000:]
    assert "Model checking completed. No error has been found." in kept, kept[-4000:]


# T1
@pytest.mark.invariant("RL-14")
def test_t1_a_block_marked_safe_to_repeat_or_whose_error_output_is_connected_never_makes_its_item_need_you(tmp_path):
    out = model_check(tmp_path, "SafeOrHandledSpec", "INVARIANT NeverNeedsYou")

    assert "Model checking completed. No error has been found." in out, out[-4000:]


# T1
@pytest.mark.invariant("RL-16")
@pytest.mark.parametrize("invariant, case", [
    ("NeverGivenUpBeforeTheGiveUpTime", "a server's wait that falls after the give-up time: given up at once"),
    ("LongWaitNeverTriedAgain", "a server's wait longer than the give-up time that still fits, as round 1 lasted"),
])
def test_t1_the_model_reaches_both_kinds_of_server_wait_longer_than_the_give_up_time(tmp_path, invariant, case):
    """MaxAsk (4 ticks) is longer than the give-up time (3): TLC finds an item given up before the give-up time has
    come, as its server's wait would end after it, and an item tried again after a wait longer than the give-up time,
    as round 1 went on long enough after its failure."""
    out = model_check(tmp_path, "CheckSpec", f"INVARIANT {invariant}")

    assert f"Error: Invariant {invariant} is violated." in out, f"{case}: not reached\n" + out[-4000:]


# --- a trace of the real taskloom/rounds.py --------------------------------------------------------------------------

NAMES = {rounds.WAITING: "waiting", rounds.RUNNING: "running", rounds.PAUSED: "paused", rounds.READY: "ready",
         rounds.DONE: "done", rounds.FAILED: "failed", rounds.NEVER: "never", rounds.STOPPED: "stopped",
         rounds.GIVEN_UP: "givenup", rounds.NOT_RUN: "notrun", "needs you": "needsyou"}  # T1: rounds.NEEDS_YOU
MINUTE = 60.0


class Code:
    """Drives a Rounds of 3 items, 2 at once, 3 tries, a wait of 1 minute and a give-up time of 3 minutes (the trace
    cfg's bounds, a tick being a minute), as the engine does: it calls start after every change, and ends, pauses and
    resumes only items in the matching state (once Stop is pressed, a running item ends only as finished or as
    stopped by it). A failure may carry a server's ask of up to 4 minutes (more than the give-up time), and a try may
    end as "needs you". It records each call as the model's actions, with what the code showed after each (a Fail
    with its ask, in minutes)."""

    def __init__(self):
        self.r = Rounds(TRY_AGAIN, 2, tries=3, wait=MINUTE, give_up=3 * MINUTE)
        for _ in range(3):
            self.r.add()
        self.r.close()
        self.now = 0.0
        self.events: list[dict] = []
        self.stopping = False
        self.retried: set[int] = set()  # items whose try has used its block's own Retry (once per try here)

    def shown(self) -> tuple[list[str], list[int]]:
        return [self.r.state(k) for k in range(3)], [self.r.tries(k) for k in range(3)]

    def record(self, kind: str, k: int | None, states: list[str], tries: list[int], ask: int = 0):
        self.events.append({"kind": kind, "item": 0 if k is None else k + 1,
                            "state": tuple(NAMES.get(s, str(s)) for s in states), "tries": tuple(tries), "ask": ask})

    def given_up_at_the_give_up_time(self, s0: list[str], s1: list[str], own: int | None = None) -> list[int]:
        """The items a call gave up as still failing once the give-up time had come (the model's GiveUp). Not the
        call's `own` item, nor those given up with a reason, as their server's wait falls after the give-up time: the
        model gives them up in the action's own step (Fails, once Max(Wait, ask) > giveUpLeft; the step that ends
        round 1)."""
        return [j for j in range(3) if j != own
                and s1[j] == rounds.GIVEN_UP and s0[j] != rounds.GIVEN_UP and self.r.reason(j) is None]

    def call(self, kind: str, k: int | None, act, ask: int = 0):
        """One call that is one action of the model, then the give-ups it made at the give-up time."""
        (s0, _) = self.shown()
        act()
        (s1, t1) = self.shown()
        given_up = self.given_up_at_the_give_up_time(s0, s1, k)
        shown = [rounds.FAILED if j in given_up else s for j, s in enumerate(s1)]
        self.record(kind, k, shown, t1, ask)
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
        for j in self.given_up_at_the_give_up_time(s0, s1):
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
            self.call("Stop", None, lambda: self.r.stop())
        elif move == "resume" and paused:
            k = rng.choice(paused)
            self.call("Resume", k, lambda: self.r.resume(k))
        elif running:
            k = rng.choice(running)
            if move == "finish":
                self.call("Finish", k, lambda: self.r.finish(k, self.now))
            elif self.stopping:
                self.call("Stopped", k, lambda: self.r.stopped(k))
            elif move == "fail":
                ask = rng.choice([0, 0, 0, 0, 1, 2, 3, 4])  # the server's ask, in minutes (mostly none)
                if ask:
                    self.call("Fail", k, lambda: self.r.fail(k, self.now, None, wait=ask * MINUTE), ask)
                else:
                    self.call("Fail", k, lambda: self.r.fail(k, self.now, None))
            elif move == "needs you":
                self.call("NeedsYou", k, lambda: self.r.needs(k, self.now))
            elif move == "fail for good":
                self.call("FailForGood", k, lambda: self.r.fail(k, self.now, "the database refused the query"))
            elif move == "pause" and k not in self.retried:
                self.retried.add(k)
                self.call("Pause", k, lambda: self.r.pause(k))


def run(seed: int) -> Code:
    rng = random.Random(seed)
    code = Code()
    moves = ["tick", "finish", "fail", "fail for good", "needs you", "pause", "resume", "stop"]
    weights = [3, 3, 4, 1, 1, 2, 2, 0.3]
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
@pytest.mark.invariant("RL-14")  # T1
@pytest.mark.invariant("RL-16")  # T1
@pytest.mark.parametrize("seed", range(8))
def test_a_trace_of_the_real_rounds_is_a_behaviour_of_the_model(tmp_path, seed):
    """Random finishes, failures (some with a server's ask), failures for good, tries that end as "needs you", pauses
    for a block's own Retry, minutes passing and Stop, on taskloom/rounds.py: every step's states and tries must be
    ones the model reaches by that step."""
    code = run(seed)

    out = check(tmp_path, code.events)

    assert "Invariant TraceIncomplete is violated" in out, unmatched(out, code.events)


def written(*steps: tuple) -> list[dict]:
    """The events of hand-written steps: (kind, item, states, tries), and for a Fail the server's ask, in minutes."""
    return [{"kind": kind, "item": item, "state": tuple(states.split()), "tries": tries, "ask": ask[0] if ask else 0}
            for kind, item, states, tries, *ask in steps]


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


# T1: item 1's try ends as "needs you"; the others finish, and item 1 stays as it is (ticks up to the give-up time).
NEEDS = GOOD[:2] + [("NeedsYou", 1, "needsyou running waiting", (1, 1, 0)),
                    ("Start", 3, "needsyou running running", (1, 1, 1)),
                    ("Finish", 2, "needsyou done running", (1, 1, 1)),
                    ("Finish", 3, "needsyou done done", (1, 1, 1))] + [("Tick", 0, "needsyou done done", (1, 1, 1))] * 3
# T1: item 1 fails and its server asks for 4 minutes (more than the give-up time of 3); two minutes pass before round 1
# ends, so its wait ends before the give-up time: it is tried again once those 4 minutes are over.
LONG_FITS = [GOOD[0], GOOD[1], ("Fail", 1, "failed running waiting", (1, 1, 0), 4), GOOD[3],
             ("Tick", 0, "failed running running", (1, 1, 1)), ("Tick", 0, "failed running running", (1, 1, 1)),
             GOOD[4], GOOD[5], GOOD[6], GOOD[6], GOOD[7], GOOD[8]]
# T1: the same ask, but round 1 ends at once: the wait would end after the give-up time, so item 1 is given up then.
LONG_GIVEN_UP = LONG_FITS[:4] + [GOOD[4], ("Finish", 3, "givenup done done", (1, 1, 1))]
# T1: after round 1 (the give-up time 2 minutes away), item 1's second try fails and its server asks for `ask` minutes.
AFTER_ROUND_1 = GOOD[:8]


def asked_after_round_1(ask: int, states: str) -> list[tuple]:
    return AFTER_ROUND_1 + [("Fail", 1, states, (2, 1, 1), ask)]


@pytest.mark.parametrize("steps, matches", [
    pytest.param(NEEDS, True, id="needs you, the others go on",
                 marks=pytest.mark.invariant("RL-14")),
    pytest.param(NEEDS[:7] + [GOOD[7]], False, id="needs you, then tried again",
                 marks=pytest.mark.invariant("RL-14")),
    pytest.param(NEEDS + [("GiveUp", 1, "givenup done done", (1, 1, 1))], False, id="needs you, then given up",
                 marks=pytest.mark.invariant("RL-14")),
    pytest.param(NEEDS[:3] + [("Stop", 0, "needsyou running notrun", (1, 1, 0)),
                              ("Stopped", 2, "needsyou stopped notrun", (1, 1, 0))], True,
                 id="Stop leaves needs you as it is", marks=pytest.mark.invariant("RL-14")),
    pytest.param(NEEDS[:3] + [("Stop", 0, "stopped running notrun", (1, 1, 0))], False,
                 id="needs you shown as stopped by Stop", marks=pytest.mark.invariant("RL-14")),
    pytest.param(LONG_FITS, True, id="a server's wait that fits",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(LONG_FITS[:9] + LONG_FITS[10:], False, id="tried again before the server's wait is over",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(LONG_FITS[:7] + [LONG_GIVEN_UP[-1]], False, id="given up though the server's wait fits",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(LONG_GIVEN_UP, True, id="a server's wait after the give-up time, at round 1's end",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(LONG_GIVEN_UP[:-1] + [GOOD[5]], False, id="still failing though its wait falls after the give-up time",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(asked_after_round_1(3, "givenup done done"), True, id="after round 1, a wait after the give-up time",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(asked_after_round_1(3, "failed done done"), False,
                 id="after round 1, still failing though its wait falls after the give-up time",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(asked_after_round_1(1, "givenup done done"), False, id="after round 1, a wait that fits given up",
                 marks=pytest.mark.invariant("RL-16")),
    pytest.param(asked_after_round_1(2, "failed done done") + [("Tick", 0, "failed done done", (2, 1, 1))] * 2
                 + [("GiveUp", 1, "givenup done done", (2, 1, 1))], True,
                 id="after round 1, a wait that ends at the give-up time: given up then, not before",
                 marks=pytest.mark.invariant("RL-16")),
])
def test_t1_the_trace_check_knows_an_item_that_needs_you_and_a_servers_wait(tmp_path, steps, matches):
    """T1: "needs you" is final (never tried again, never given up, left as it is by Stop), and a server's wait longer
    than the give-up time is kept when it ends before the give-up time and given up when it ends after it."""
    out = check(tmp_path, written(*steps))

    if matches:
        assert "Invariant TraceIncomplete is violated" in out, out[-3000:]
    else:
        assert "Model checking completed. No error has been found." in out, out[-3000:]
