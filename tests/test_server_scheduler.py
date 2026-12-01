"""A server's scheduler service and its cards (docs/promises/server-credentials.yaml SV-3, SV-4, SV-6, SV-8, SV-14;
scheduler.yaml SCH-5, SCH-9, SCH-11): locked, held times, the unlock, takeovers and stops, the scheduler's own emails,
and the cards line a scheduled run reads. Rows A4, A5, A7 (unlocked), A9, B1-B4, B6, E1-E7 and E9 of stage 6's
combinations table, and H2.

The service is checked in this process (Scheduler.tick at chosen clock times, made as `taskloom scheduler` makes it:
FakeRuns.service), with each run's process a stand-in that records its command line, its environment and what the
service writes on its standard input. The run's own side (`taskloom run --scheduled` reading that line) is the real
program. What the tests take as given (the stage's design contract):
- On a server, with cards.sealed and no key given, the service is locked: its heartbeat ends with " locked".
  Scheduler.unlock(key) is what the unlock door calls; its reply is {"ok": true, ...}, or {"ok": false, "why",
  "message"} with nothing changed. The cards it opened apply from the next check.
- A scheduled run's first stdin line is {"cards": {...}} (as the file holds them; {} with no file) or
  {"locked": true}.
- What the service tells (its notify) is checked as "<title>: <message>", as `taskloom scheduler --headless` prints
  it.
"""

import datetime as dt
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
import yaml

if sys.platform == "win32":
    pytest.skip("a server is never Windows", allow_module_level=True)

from taskloom import cardfile, credentials  # noqa: E402
from test_credentials_refs import python  # noqa: E402
from test_credentials_store import NO_STORE  # noqa: E402
from test_server_credentials import CARDS, KEY, OPS, OTHER_KEY, TOKEN  # noqa: E402
from tests.test_scheduler_new_promises import FakeRun, FakeRuns, drain, hhmm, schedule, seen_then  # noqa: E402

DAY = dt.date(2026, 1, 5)
LOCKED = "the server is locked: the PC has not given the key yet"
NEEDS = python('v = secret("UAT.token")')
PLAIN = python("pass")
BUILT = python('v = ctx.home.get_secret("UAT." + "token")')  # (a name Taskloom cannot see before the run)
CARDS2 = {"UAT": {"uses": None, "rows": {"token": None, "host": None},
                  "values": {"token": "new-Token-2", "host": "uat-host-8"}}}
VALUES = [KEY, TOKEN, "uat-host-7", "Prod-Pass-8"]


def at(clock: str) -> dt.datetime:
    return dt.datetime.combine(DAY, dt.time.fromisoformat(clock))


def every_minute(blocks: dict, misfire: str = "catch_up", edges=(), **top) -> str:
    return yaml.safe_dump({**top, "triggers": [{"schedule": {"cron": "* * * * *", "misfire": misfire}}],
                           "blocks": blocks, "edges": list(edges)}, sort_keys=False, allow_unicode=True)


class Kept(io.StringIO):
    """A run's standard input as the stand-in keeps it: what was written stays readable after it is closed."""

    def close(self):
        self.closed_by_service = True


class ServerRuns(FakeRuns):
    """FakeRuns that also keep each run's environment."""

    def popen(self, args, *rest, **kwargs):
        run = super().popen(args, *rest, **kwargs)
        if isinstance(run, FakeRun):
            run.env, run.stdin = dict(kwargs.get("env") or os.environ), Kept()
        return run


@pytest.fixture
def box(env, monkeypatch):
    """A server: its Taskloom folder is env.home; the scheduler service runs in this process, its runs stand-ins.
    box.seen(): a scheduler before it, with no cards file yet, checked the flows at 06:30:30 and stopped (so their
    schedules count from then; when a schedule first seen while locked starts counting is not in the contract)."""
    monkeypatch.setattr(credentials, "ON_A_PC", False)
    runs = ServerRuns()
    monkeypatch.setattr(subprocess, "Popen", runs.popen)
    notes: list[str] = []
    service = lambda: runs.service(env.home, lambda title, message: notes.append(f"{title}: {message}"))  # noqa: E731
    seen = lambda: seen_then(env.home, at("06:30:30"))  # noqa: E731
    yield SimpleNamespace(env=env, home=env.home, runs=runs, notes=notes, service=service, seen=seen)
    runs.end()


def flows(box, **texts) -> dict:
    return schedule(box.home, box.env.root, texts)


def began(box, flow: str) -> list[str]:
    return [hhmm(r) for r in box.runs.of(flow) if r.reached and r.not_begun is None]


def first_line(run, timeout: float = 5):
    """The first line the service wrote on the run's standard input (it may write it from a thread of its own)."""
    deadline = time.monotonic() + timeout
    while "\n" not in run.stdin.getvalue() and time.monotonic() < deadline:
        time.sleep(0.05)
    text = run.stdin.getvalue()
    return json.loads(text.split("\n", 1)[0]) if "\n" in text else None


def locked(box) -> bool:
    return (box.home / "scheduler.heartbeat").read_text(encoding="utf-8").strip().endswith(" locked")


def waiting(flow: str, clock: str) -> str:
    return (f"waiting: locked: {flow}: its run due at {DAY:%Y-%m-%d} {clock} waits until the PC unlocks the server")


def held_note(flow: str, count: int) -> str:
    return (f"{flow}: {count} run(s) were due while the scheduler was off or the server was locked (missed: locked)")


def attempt(call):
    """What the call returned, or what it raised (a thread's exception is otherwise lost)."""
    try:
        return call()
    except Exception as e:
        return repr(e)


def unlock(scheduler, key: str = KEY) -> dict:
    reply = scheduler.unlock(key)
    assert reply.get("ok") is True, reply
    return reply


# --- A5, E1, E2, E3, H2: locked, unlocked, no file ---------------------------------------------------------------

@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SV-3")
def test_a_locked_server_holds_the_runs_that_need_a_secret_and_starts_the_others_on_time(box):
    """A5 L, E2, E3: with cards and no key, the flow that needs UAT.token does not start at 06:31 and the log says so
    once; the flow that needs none, and the one whose Python builds the name, start on time, told it is locked."""
    flows(box, needs=every_minute({"use": NEEDS}), plain=every_minute({"work": PLAIN}),
          built=every_minute({"use": BUILT}))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()

    for clock in ("06:31:00", "06:31:20", "06:31:40"):
        drain(scheduler, at(clock), box.runs)

    assert began(box, "needs") == []
    assert began(box, "plain") == began(box, "built") == ["06:31"]
    assert first_line(box.runs.of("plain")[0]) == first_line(box.runs.of("built")[0]) == {"locked": True}
    assert [n for n in box.notes if waiting("needs", "06:31") in n] == [waiting("needs", "06:31")], box.notes
    assert locked(box)


@pytest.mark.invariant("SV-3")
@pytest.mark.invariant("SV-4")
@pytest.mark.parametrize("state", ["no file yet", "unlocked"])
def test_a_run_gets_the_cards_on_its_input_pipe_never_on_its_command_line_or_in_its_environment(box, state):
    """A5 N and U, H2: the run's first stdin line holds the cards ({} with no file); no key or value is on its command
    line or in its environment."""
    flows(box, needs=every_minute({"use": NEEDS}))
    if state == "unlocked":
        cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    if state == "unlocked":
        unlock(scheduler)

    drain(scheduler, at("06:30:30"), box.runs)
    drain(scheduler, at("06:31:00"), box.runs)

    assert began(box, "needs") == ["06:31"]
    run = box.runs.of("needs")[0]
    assert first_line(run) == {"cards": CARDS if state == "unlocked" else {}}
    seen = " ".join(run.args) + " ".join(f"{k}={v}" for k, v in run.env.items())
    assert not [v for v in VALUES if v in seen]
    assert not locked(box)


@pytest.mark.invariant("SV-4")
@pytest.mark.parametrize("where", ["a setting's text", "a connection", "the notice email's connection",
                                   "secret() in Python"])
def test_each_secret_taskloom_sees_before_the_run_makes_it_wait_while_locked_and_run_after_the_unlock(box, where):
    """E1: the flow waits while locked (its time logged as waiting), and runs once for that time after the unlock."""
    blocks, edges = {"use": NEEDS}, []
    if where == "a setting's text":
        make = {"type": "logic.python", "config": {"inputs": [], "outputs": ["output"], "code": "output = 1"}}
        blocks = {"make": make,
                  "look": {"type": "logic.inspect", "config": {"message": "token {{secret:UAT.token}} {{value}}"}}}
        edges = ["make.output -> look.value"]
    elif where == "a connection":
        (box.home / "connections.yaml").write_text(
            "box:\n  kind: ssh\n  host: 127.0.0.1\n  username: u\n  password: secret:UAT.token\n", encoding="utf-8")
        blocks = {"cmd": {"type": "servers.ssh_command", "config": {"connection": "box", "command": "true"}}}
    elif where == "the notice email's connection":
        (box.home / "connections.yaml").write_text(
            "mail:\n  kind: smtp\n  host: 127.0.0.1\n  port: 1\n  sender: t@example.com\n  username: t\n"
            "  password: secret:UAT.token\n", encoding="utf-8")
        (box.home / "settings.yaml").write_text(yaml.safe_dump(
            {"notify_email": "ops@example.com", "smtp_connection": "mail", "notify_on": ["failure"]}), encoding="utf-8")
        blocks = {"work": PLAIN}
    flows(box, needs=every_minute(blocks, misfire="run_once", edges=edges))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    drain(scheduler, at("06:31:00"), box.runs)

    assert began(box, "needs") == [] and any(waiting("needs", "06:31") in n for n in box.notes), box.notes

    unlock(scheduler)
    drain(scheduler, at("06:31:30"), box.runs)

    assert began(box, "needs") == ["06:31"]
    assert first_line(box.runs.of("needs")[0]) == {"cards": CARDS}


# --- E4, E5, E6, A9: held times at the unlock --------------------------------------------------------------------

@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-9")
@pytest.mark.parametrize("misfire, runs", [("skip", ["06:35"]), ("run_once", ["06:35"]),
                                           ("catch_up", ["06:31", "06:32", "06:33", "06:34", "06:35"])])
def test_times_held_while_locked_follow_the_flows_misfire_at_the_unlock(box, misfire, runs):
    """E4: held from 06:31 to 06:35, unlocked at 06:35:10: Skip runs the one on time and says the 4 others were
    missed (missed: locked); Run once runs one, for the latest; Catch up runs each once, oldest first."""
    flows(box, needs=every_minute({"use": NEEDS}, misfire=misfire))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    for clock in ("06:31:00", "06:32:00", "06:33:00", "06:34:00", "06:35:00"):
        drain(scheduler, at(clock), box.runs)
    assert began(box, "needs") == []

    unlock(scheduler)
    drain(scheduler, at("06:35:10"), box.runs)

    assert began(box, "needs") == runs
    assert any(held_note("needs", 4) in n for n in box.notes) == (misfire == "skip"), box.notes


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-9")
def test_more_than_100_times_held_run_the_latest_100_with_no_one_to_ask_and_say_how_many_were_missed(box):
    """E4: held from 06:31 to 08:31 (121 times, 119 of them missed), Catch up, unlocked at 08:31:10 on a server (no
    one to ask): the latest 100 missed and the 2 on time run, each once; the 19 oldest are missed, and you are told
    with the locked wording."""
    flows(box, needs=every_minute({"use": NEEDS}))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    drain(scheduler, at("08:31:00"), box.runs)
    unlock(scheduler)

    drain(scheduler, at("08:31:10"), box.runs)

    ran = began(box, "needs")
    assert len(ran) == len(set(ran)) == 102, ran
    assert min(ran) == "06:50" and "08:31" in ran, ran
    told = [n for n in box.notes if "119 runs were due while the scheduler was off or the server was locked" in n]
    assert told and "(missed: locked)" in told[0] and "the other 19 are missed" in told[0], box.notes


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-11")
@pytest.mark.parametrize("overlap", ["skip", "queue"])
def test_a_held_run_and_the_next_time_after_the_unlock_follow_the_flows_overlap(box, overlap):
    """E5: 06:31 is held; unlocked, its run starts at 06:31:30 and is still going at 06:32: Overlap skip skips 06:32;
    queue starts it once the first has ended; never two at once."""
    flows(box, needs=every_minute({"use": NEEDS}, misfire="run_once", overlap=overlap))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    box.runs.holding.add("needs")
    scheduler = box.service()
    drain(scheduler, at("06:31:00"), box.runs)
    unlock(scheduler)
    drain(scheduler, at("06:31:30"), box.runs)
    drain(scheduler, at("06:32:00"), box.runs)

    assert began(box, "needs") == ["06:31"]
    box.runs.holding.discard("needs")
    drain(scheduler, at("06:32:10"), box.runs)

    assert began(box, "needs") == (["06:31"] if overlap == "skip" else ["06:31", "06:32"])
    assert all("needs" not in r.alongside for r in box.runs.of("needs"))
    assert any(n.startswith("Run skipped") for n in box.notes) == (overlap == "skip"), box.notes


@pytest.mark.invariant("SCH-5")
@pytest.mark.invariant("SV-4")
def test_once_unlocked_a_run_starts_at_its_time(box):
    """E6: unlocked, the service wakes in time for 06:32 and starts its run at its first check after it, with the
    cards."""
    cardfile.write(box.home, CARDS, KEY)
    flows(box, needs=every_minute({"use": NEEDS}, misfire="run_once"))
    scheduler = box.service()
    unlock(scheduler)
    drain(scheduler, at("06:31:30"), box.runs)

    assert scheduler.seconds_to_next_check(at("06:31:58")) <= 2
    drain(scheduler, at("06:32:01"), box.runs)

    assert began(box, "needs") == ["06:32"]
    assert first_line(box.runs.of("needs")[0]) == {"cards": CARDS}


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SCH-9")
def test_times_held_by_a_scheduler_that_stopped_count_as_missed_once_the_next_one_is_unlocked(box):
    """A9: the locked scheduler holds 06:31 and 06:32 and stops; the next one starts at 06:35 locked (the key left
    with the old one); unlocked, Skip runs 06:35 and says the 4 others were missed (missed: locked)."""
    flows(box, needs=every_minute({"use": NEEDS}, misfire="skip"))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    for clock in ("06:31:00", "06:32:00"):
        drain(scheduler, at(clock), box.runs)
    box.runs.stop()

    scheduler = box.service()
    drain(scheduler, at("06:35:00"), box.runs)
    assert locked(box) and began(box, "needs") == []
    unlock(scheduler)
    drain(scheduler, at("06:35:10"), box.runs)

    assert began(box, "needs") == ["06:35"]
    assert any(held_note("needs", 4) in n for n in box.notes), box.notes


# --- B2, B3, B4, B6, A4, A7: unlocks and takeovers ----------------------------------------------------------------

@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SCH-6")
def test_an_unlock_while_a_time_is_held_and_the_next_one_comes_handles_each_once(box):
    """B2."""
    flows(box, needs=every_minute({"use": NEEDS}))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()
    drain(scheduler, at("06:31:00"), box.runs)

    unlock(scheduler)
    for clock in ("06:32:00", "06:32:20", "06:32:40"):
        drain(scheduler, at(clock), box.runs)

    assert began(box, "needs") == ["06:31", "06:32"]


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SV-7")
def test_two_unlocks_at_once_are_both_fine_it_is_unlocked_once_and_an_unlock_later_takes_the_new_cards(box):
    """B3, A7 U: two PCs give the key at the same moment: both are answered ok, `Scheduler unlocked` is told once.
    The cards are then replaced (as a send does) and the key given again: the next run gets the new values."""
    cardfile.write(box.home, CARDS, KEY)
    flows(box, needs=every_minute({"use": NEEDS}))
    scheduler = box.service()
    replies = []
    pcs = [threading.Thread(target=lambda: replies.append(attempt(lambda: scheduler.unlock(KEY)))) for _ in range(2)]
    for pc in pcs:
        pc.start()
    for pc in pcs:
        pc.join(30)
    drain(scheduler, at("06:30:30"), box.runs)
    drain(scheduler, at("06:31:00"), box.runs)

    assert [isinstance(r, dict) and r.get("ok") for r in replies] == [True, True], replies
    assert first_line(box.runs.of("needs")[0]) == {"cards": CARDS}

    cardfile.write(box.home, CARDS2, KEY)
    unlock(scheduler)
    drain(scheduler, at("06:32:00"), box.runs)

    assert first_line(box.runs.of("needs")[1]) == {"cards": CARDS2}
    assert sum("Scheduler unlocked" in n for n in box.notes) == 1, box.notes


@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-4")
def test_a_wrong_key_is_answered_wrong_key_and_the_scheduler_stays_as_it_was(box):
    """B4: locked, a wrong key leaves it locked (the time stays held); unlocked, a wrong key (an old one) leaves it
    unlocked with its cards."""
    flows(box, needs=every_minute({"use": NEEDS}))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    scheduler = box.service()

    wrong = scheduler.unlock(OTHER_KEY)
    drain(scheduler, at("06:31:00"), box.runs)

    assert (wrong.get("ok"), wrong.get("why"), wrong.get("message")) == (False, "wrong-key", "wrong key"), wrong
    assert locked(box) and began(box, "needs") == []

    unlock(scheduler)
    drain(scheduler, at("06:31:20"), box.runs)
    again = scheduler.unlock(OTHER_KEY)
    drain(scheduler, at("06:32:00"), box.runs)

    assert again.get("message") == "wrong key", again
    assert not locked(box) and began(box, "needs") == ["06:31", "06:32"]
    assert [first_line(r) for r in box.runs.of("needs")] == [{"cards": CARDS}] * 2


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SCH-6")
def test_a_newer_scheduler_taking_over_is_locked_inherits_the_held_times_and_runs_each_once(box):
    """B6, A4: 06:31 is held; a newer one takes over (locked) and holds 06:32 too; unlocked, it runs each once. A
    newer one taking over from an unlocked one is locked again: the key left with the old process."""
    flows(box, needs=every_minute({"use": NEEDS}))
    box.seen()
    cardfile.write(box.home, CARDS, KEY)
    old = box.service()
    drain(old, at("06:31:00"), box.runs)

    new = box.service()
    drain(new, at("06:32:00"), box.runs)
    assert locked(box) and began(box, "needs") == []
    unlock(new)
    drain(new, at("06:32:10"), box.runs)

    assert began(box, "needs") == ["06:31", "06:32"]
    assert not locked(box)

    newest = box.service()
    drain(newest, at("06:32:20"), box.runs)
    assert locked(box)


@pytest.mark.invariant("SV-3")
@pytest.mark.invariant("SV-8")
def test_cards_replaced_while_runs_start_give_each_run_the_whole_old_or_the_whole_new_set(box):
    """B1: while the cards are replaced and the key given again over and over (as sends do), each run's cards line
    is one whole set, never a mix."""
    cardfile.write(box.home, CARDS, KEY)
    flows(box, needs=every_minute({"use": NEEDS}))
    scheduler = box.service()
    unlock(scheduler)
    done = threading.Event()

    def sends():
        n = 0
        while not done.is_set():
            cardfile.write(box.home, (CARDS, CARDS2)[n % 2], KEY)
            scheduler.unlock(KEY)
            n += 1

    sending = threading.Thread(target=sends)
    sending.start()
    try:
        drain(scheduler, at("06:30:30"), box.runs)
        for m in range(31, 41):
            drain(scheduler, at(f"06:{m}:00"), box.runs)
    finally:
        done.set()
        sending.join(30)

    lines = [first_line(r) for r in box.runs.of("needs")]
    assert len(lines) == 10 and all(line in ({"cards": CARDS}, {"cards": CARDS2}) for line in lines), lines


# --- E7: the scheduler's own emails -------------------------------------------------------------------------------

@pytest.mark.invariant("SV-14")
def test_the_schedulers_own_emails_wait_while_locked_and_are_sent_in_order_at_the_unlock(box, smtp):
    """E7: a flow that needs no secret misses times twice while locked (Skip): each notice is told at once, no email
    is sent; at the unlock both are sent, in order."""
    (box.home / "settings.yaml").write_text(yaml.safe_dump(
        {"notify_email": "ops@example.com", "smtp_connection": "mailer", "notify_on": ["skipped"]}), encoding="utf-8")
    cardfile.write(box.home, CARDS, KEY)
    flows(box, plain=every_minute({"work": PLAIN}, misfire="skip"))
    scheduler = box.service()
    drain(scheduler, at("06:30:30"), box.runs)
    drain(scheduler, at("06:35:00"), box.runs)
    drain(scheduler, at("06:42:00"), box.runs)

    told = [n for n in box.notes if n.startswith("Missed runs skipped")]
    assert len(told) == 2, box.notes
    time.sleep(1.5)
    assert smtp.messages == []

    unlock(scheduler)
    drain(scheduler, at("06:42:10"), box.runs)
    deadline = time.monotonic() + 30
    while len(smtp.messages) < 2 and time.monotonic() < deadline:
        time.sleep(0.1)

    bodies = [m.get_body(("html", "plain")).get_content() for m in smtp.messages]
    assert len(bodies) == 2 and "4 run(s)" in bodies[0] and "6 run(s)" in bodies[1], bodies


# --- the run's side: `taskloom run --scheduled` on a server reads its cards line ----------------------------------

def scheduled_run(env, flow, line: str | None, with_file: bool = True):
    env.env.update(TEST_ON_A_PC="0", PYTHON_KEYRING_BACKEND=NO_STORE)
    if with_file:
        cardfile.write(env.home, CARDS, KEY)
    return subprocess.run([sys.executable, "-m", "taskloom.cli", "run", str(flow), "--scheduled", "cron * * * * *"],
                          input="" if line is None else line + "\n", env=env.env, cwd=env.root, capture_output=True,
                          text=True, timeout=120)


def flow_file(env, code: str):
    path = env.root / "flow.yaml"
    path.write_text(yaml.safe_dump({"blocks": {"work": python(code)}, "edges": []}), encoding="utf-8")
    return path


WRITES_HASH = 'import hashlib\nopen("got.txt", "w").write(hashlib.sha256(secret("UAT.token").encode()).hexdigest())'


@pytest.mark.invariant("SV-3")
@pytest.mark.invariant("SV-4")
@pytest.mark.parametrize("case", ["unlocked", "a card it needs is not there", "locked, a name built while running",
                                  "input ends at once", "locked, no secret", "no file yet"])
def test_a_scheduled_run_on_a_server_takes_its_cards_from_its_first_input_line_only(env, monkeypatch, case):
    """A5, E2, E3, E9, H2 (the run's side): the values it gets are those of the line, never of the file; a card not
    in them follows the CR-8 rule (stopped before its first block, naming it); locked (or no line), a name built
    while running stops with the locked message; a flow that needs no secret runs; with no file, the stage-5
    "not set" rule."""
    monkeypatch.setattr(credentials, "ON_A_PC", False)
    got = env.root / "got.txt"
    if case == "unlocked":
        done = scheduled_run(env, flow_file(env, WRITES_HASH), json.dumps({"cards": CARDS2}))
        assert done.returncode == 0, done.stdout + done.stderr
        assert got.read_text() == hashlib.sha256(b"new-Token-2").hexdigest()  # (the line's value, not the file's)
    elif case == "a card it needs is not there":
        done = scheduled_run(env, flow_file(env, WRITES_HASH), json.dumps({"cards": OPS}))
        assert done.returncode != 0 and "UAT.token" in done.stdout + done.stderr, done.stdout + done.stderr
        assert not got.exists()
    elif case in ("locked, a name built while running", "input ends at once"):
        code = 'v = ctx.home.get_secret("UAT." + "token")\nopen("got.txt", "w").write(v)'
        done = scheduled_run(env, flow_file(env, code), json.dumps({"locked": True}) if case.startswith("locked")
                             else None)
        assert done.returncode != 0 and LOCKED in done.stdout + done.stderr, done.stdout + done.stderr
        assert not got.exists()
    elif case == "locked, no secret":
        done = scheduled_run(env, flow_file(env, 'open("got.txt", "w").write("ran")'), json.dumps({"locked": True}))
        assert done.returncode == 0 and got.read_text() == "ran", done.stdout + done.stderr
    else:
        done = scheduled_run(env, flow_file(env, WRITES_HASH), json.dumps({"cards": {}}), with_file=False)
        assert done.returncode != 0 and "secret 'UAT.token' is not set" in done.stdout + done.stderr, \
            done.stdout + done.stderr
