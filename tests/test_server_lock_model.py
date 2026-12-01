"""The model of a server's locked scheduler (specs/formal/ServerLock.tla, stage 6's contract "Tests and the model"):
TLC finds no behaviour of it that breaks SV-2 or SV-4 (no run that needs a secret begins while locked; the key only in
a live scheduler's memory; each due time begun at most once and none lost across unlocks, takeovers and stops); each
design rule is what keeps its invariant (with the rule off, TLC finds the break); and a trace of the real scheduler on
a server (taskloom/scheduler.py, its unlock, stand-in run processes) is a behaviour of the model
(specs/formal/TraceServerLock.tla), as tests/test_tla_trace.py checks the scheduler service's model. TLC runs here, so
these tests need java and tla2tools.jar 1.7.4 (packaging/tla_trace.py finds it)."""

import datetime as dt
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import tla_trace  # noqa: E402

from taskloom import cardfile, credentials  # noqa: E402
from tests.test_scheduler_new_promises import FakeRuns, drain, instant, schedule, seen_then  # noqa: E402
from test_server_credentials import CARDS, KEY  # noqa: E402

pytestmark = pytest.mark.skipif(
    shutil.which("java") is None or not tla_trace.jar().is_file(),
    reason=f"the model check runs TLC: it needs java on the PATH and tla2tools.jar 1.7.4 at {tla_trace.jar()} "
           "(or $TLA2TOOLS_JAR)")

SPEC = tla_trace.SPEC
RULES = {"HoldWhileLocked": "NoSecretRunWhileLocked", "KeepHeldTimes": "NoneLost",
         "KeyLeavesWithProcess": "KeyOnlyInALiveLife", "UnlockAtCheck": "AtMostOnce"}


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


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-9")
def test_the_model_of_the_locked_server_keeps_its_invariants(tmp_path):
    out = tlc(tmp_path, "ServerLock.tla", "ServerLock.cfg")

    assert "Model checking completed. No error has been found." in out, out
    cfg = (SPEC / "ServerLock.cfg").read_text(encoding="utf-8")
    assert all(f"{name}\n" in cfg for name in RULES.values()), cfg
    assert all(f"{rule} = TRUE" in cfg for rule in RULES), cfg


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-4")
@pytest.mark.parametrize("rule", RULES)
def test_each_design_rule_is_what_keeps_its_invariant(tmp_path, rule):
    """With one rule off, TLC finds the behaviour that breaks the invariant it keeps: what the model checks is the
    rule, not a slip in the model."""
    cfg = (SPEC / "ServerLock.cfg").read_text(encoding="utf-8").replace(f"{rule} = TRUE", f"{rule} = FALSE")
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "Off.cfg").write_text(cfg, encoding="utf-8")

    out = tlc(tmp_path, "ServerLock.tla", "Off.cfg")

    assert f"Error: Invariant {RULES[rule]} is violated." in out, out


# --- a trace of the real scheduler -------------------------------------------------------------------------------

BASE = dt.datetime(2026, 1, 5, 6, 30)  # time 0 of the model; time n is BASE + n minutes, on this PC's clock
FLOWS = ("secret", "plain")


def every_minute(code: str) -> str:
    return yaml.safe_dump({"triggers": [{"schedule": {"cron": "* * * * *", "misfire": "catch_up"}}],
                           "blocks": {"work": {"type": "logic.python",
                                               "config": {"inputs": [], "outputs": [], "code": code}}},
                           "edges": []}, sort_keys=False)


def minute(moment: dt.datetime) -> int:
    return int((moment.astimezone() - BASE.astimezone()).total_seconds() // 60)


class Code:
    """The real scheduler on a server, driven step by step, and what it shows after each step, mapped onto the
    model's variables (TraceServerLock.tla, Shown)."""

    def __init__(self, env, runs: FakeRuns):
        self.env, self.runs, self.paths = env, runs, None
        self.scheduler, self.now, self.events = None, 0, []

    def shown(self) -> dict:
        with sqlite3.connect(self.env.home / "history.db") as db:
            rows = db.execute("SELECT trigger, last FROM schedule_state").fetchall()
        last = {f: 0 for f in FLOWS}
        for trigger, when in rows:
            flow = Path(trigger.split("#")[0]).stem
            last[flow] = minute(dt.datetime.fromisoformat(when))
        begun = {f: tuple(sum(1 for r in self.runs.of(f) if r.not_begun is None and r.reached
                              and minute(instant(r.start_at)[0]) == t) for t in (1, 2, 3)) for f in FLOWS}
        beat = (self.env.home / "scheduler.heartbeat").read_text(encoding="utf-8").strip()
        return {"now": self.now, "locked": beat.endswith(" locked"), "last": last, "begun": begun}

    def event(self, kind: str, **state):
        self.events.append({"kind": kind, "state": state})

    def start(self, kind: str = "Start"):
        self.scheduler = self.runs.service(self.env.home)  # (a takeover: the old one has stopped, the new one starts)
        self.event(kind, live=True)

    def stop(self):
        self.runs.stop()
        self.scheduler = None
        self.event("Stop", live=False)

    def tick(self):
        self.now += 1
        self.event("Tick", now=self.now)

    def check(self, seconds: int = 30):
        drain(self.scheduler, BASE + dt.timedelta(minutes=self.now, seconds=seconds), self.runs)
        self.event("Check", **self.shown())

    def unlock(self):
        reply = self.scheduler.unlock(KEY)
        assert reply.get("ok") is True, reply
        self.event("Unlock", now=self.now)


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-9")
def test_a_trace_of_the_real_scheduler_on_a_server_is_a_behaviour_of_the_model(env, monkeypatch, tmp_path):
    """A flow that needs a secret and one that does not, every minute, Catch up, were seen at time 0 by a scheduler
    with no cards yet; then the server gets its cards. A scheduler
    starts (locked), checks; the plain flow runs at 1, the secret one is held; a newer one takes over (locked) and
    checks at 2; it is unlocked: the held times 1 and 2 run, once each; it is stopped; one starts at 3 (locked again:
    the key left with the last one); unlocked, 3 runs. Every step's state must be one the model reaches by that step."""
    monkeypatch.setattr(credentials, "ON_A_PC", False)
    runs = FakeRuns()
    monkeypatch.setattr(subprocess, "Popen", runs.popen)
    schedule(env.home, env.root, {"secret": every_minute('v = secret("UAT.token")'), "plain": every_minute("pass")})
    seen_then(env.home, BASE + dt.timedelta(seconds=30))  # (a scheduler with no cards yet saw them at time 0: Init)
    cardfile.write(env.home, CARDS, KEY)
    code = Code(env, runs)
    try:
        code.start()
        code.check()
        code.tick()
        code.check()
        code.start("TakeOver")
        code.tick()
        code.check()
        code.unlock()
        code.check(40)
        code.stop()
        code.tick()
        code.start()
        code.check()
        code.unlock()
        code.check(40)
    finally:
        runs.end()

    trace = {"misfire": {f: "catch_up" for f in FLOWS}, "events": code.events}
    (tmp_path / "ServerLockTrace.tla").write_text(
        "---- MODULE ServerLockTrace ----\n"
        f"Setup == {tla_trace.tla({'misfire': trace['misfire']})}\n"
        "Trace == <<\n    " + ",\n    ".join(tla_trace.tla(e) for e in trace["events"]) + "\n>>\n====\n",
        encoding="utf-8")
    out = tlc(tmp_path, "TraceServerLock.tla", "TraceServerLock.cfg")

    depth = re.search(r"depth of the complete state graph search is (\d+)", out)
    assert "Invariant TraceIncomplete is violated" in out, (
        f"no behaviour of the model matches the code's trace from its event {depth and depth.group(1)}: "
        + json.dumps(code.events[int(depth.group(1)) - 1] if depth else None) + "\n" + out[-3000:])
