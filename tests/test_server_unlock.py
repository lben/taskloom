"""Unlocking a server's scheduler (docs/promises/server-credentials.yaml SV-2, SV-6, SV-7, SV-8, SV-9, SV-11,
SV-14): the real `taskloom scheduler --headless` on a server, `taskloom scheduler unlock` and `taskloom secret status |
receive | change-key | start-over` there, the unlock door, and the PC's keeper (Scheduler.check_servers) against the
tests' SSH server. Rows A1-A3, A7, A8, A9 (keeper), B3, B4, B7, E8, G7 and H1, H3, H4 of stage 6's combinations
table.

What the tests take as given (the stage's design contract):
- `scheduler unlock` takes {"key"} on stdin and replies {"ok": true, "scheduler": "unlocked" | "none"}; a refusal is
  exit 1 with {"ok": false, "why", "message"}; `secret status` takes {} and replies {"ok": true, "file": bool,
  "scheduler": "none" | "locked" | "unlocked"}; receive and change-key add "scheduler" to their reply.
- The heartbeat ends with " locked" while the scheduler is locked.
- The keeper's messages are those of the design ("Server unlocked", "Cannot unlock server")."""

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import secrets as random
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
import yaml

if sys.platform == "win32":
    pytest.skip("a server is never Windows: the unlock door is an AF_UNIX socket, and the by-hand run needs a pty",
                allow_module_level=True)

from taskloom import cardfile, credentials  # noqa: E402
from test_credentials_refs import python  # noqa: E402
from test_credentials_store import NO_STORE  # noqa: E402
from test_keeper_lock import RESTARTED, TASKLOOM_THERE, end, told  # noqa: E402
from test_paths_scheduler import check_servers, keeper, service, sleeper, stop_service, wait_for  # noqa: E402
from test_server_credentials import CARDS, KEY, OPS, OTHER_KEY, Terminal  # noqa: E402
from tests.test_scheduler_new_promises import HOURLY, flow_yaml, schedule, seen_then  # noqa: E402

UNLOCKED_BY_PC = ("appserver: its scheduler was locked (runs that need a secret were waiting: locked); this PC gave "
                  "it the key")
WRONG_KEY_AT_PC = ("appserver: wrong key: this PC's key for it is not the server's: type it in Credentials → Send to "
                   "server…")
NO_KEY_AT_PC = ("appserver: its scheduler is locked and this PC has no key for it: open Credentials → Send to server… "
                "and type it")
DAMAGED = ("is damaged or was changed since Taskloom wrote it: it is not used (Start over, in Send to server… on the "
           "PC, replaces it)")
NO_CARDS = {"ok": False, "why": "no-cards", "message": "there are no cards on this server yet"}
WRONG_KEY = {"ok": False, "why": "wrong-key", "message": "wrong key"}
BAD_LINE = {"ok": False, "why": "bad-input", "message": 'the unlock door takes one line: {"key": ...}'}
UNLOCKED = {"ok": True, "scheduler": "unlocked"}
NEW_UAT = {"UAT": {"uses": None, "rows": {"token": None}, "values": {"token": "new-Token-64"}}}


# --- the server's side: its scheduler process and the commands -------------------------------------------------

def server_env(env, folder: Path) -> dict:
    return {**env.env, "TASKLOOM_HOME": str(folder), "TEST_ON_A_PC": "0", "PYTHON_KEYRING_BACKEND": NO_STORE}


class There:
    """`taskloom scheduler --headless` started on the server for the Taskloom folder `folder` (by hand: what it tells
    you goes to out.txt)."""

    def __init__(self, env, folder: Path | None = None):
        self.env, self.folder = env, folder or env.home
        self.out = env.root / f"out-{random.token_hex(3)}.txt"
        with open(self.out, "wb") as out:
            self.proc = subprocess.Popen([sys.executable, "-m", "taskloom.cli", "scheduler", "--headless"],
                                         env=server_env(env, self.folder), cwd=env.root, stdin=subprocess.DEVNULL,
                                         stdout=out, stderr=subprocess.STDOUT)

    def said(self) -> str:
        return self.out.read_text(encoding="utf-8", errors="replace")

    def beat(self) -> str:
        try:
            return (self.folder / "scheduler.heartbeat").read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def is_locked(self, timeout: float = 30) -> bool:
        return wait_for(lambda: self.beat().endswith(" locked"), timeout)

    def is_unlocked(self, timeout: float = 90) -> bool:
        return wait_for(lambda: re.fullmatch(r"\d+", self.beat()) is not None, timeout)

    def stop(self):
        stop_service(self.folder, self.proc)


@pytest.fixture
def on_server(env, monkeypatch):
    """`env` as a server (as tests/test_server_credentials.py has it): this process and the programs it starts."""
    monkeypatch.setattr(credentials, "ON_A_PC", False)
    env.env.update(TEST_ON_A_PC="0", PYTHON_KEYRING_BACKEND=NO_STORE)
    return env


@pytest.fixture
def there(env):
    started = []
    yield lambda folder=None: started.append(There(env, folder)) or started[-1]
    for each in started:
        each.stop()


def command(env, *words, payload=None, folder: Path | None = None):
    """`taskloom WORDS` on the server with `payload` (JSON) on its stdin: (exit code, its reply, all it printed)."""
    done = subprocess.run([sys.executable, "-m", "taskloom.cli", *words], env=server_env(env, folder or env.home),
                          cwd=env.root, input=None if payload is None else json.dumps(payload), capture_output=True,
                          text=True, timeout=120)
    lines = done.stdout.strip().splitlines()
    try:
        reply = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        reply = None
    return done.returncode, reply, done.stdout + done.stderr


def unlock(env, key: str, **kw):
    return command(env, "scheduler", "unlock", payload={"key": key}, **kw)


def status(env, **kw):
    return command(env, "secret", "status", payload={}, **kw)


@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-2")
def test_unlock_with_no_scheduler_running_checks_the_key_against_the_file_and_says_none(env, on_server):
    """B4 with no scheduler: the right key is answered "none" (nothing to unlock), a wrong one "wrong key"."""
    cardfile.write(env.home, CARDS, KEY)

    assert unlock(env, KEY)[:2] == (0, {"ok": True, "scheduler": "none"})
    code, reply, said = unlock(env, OTHER_KEY)
    assert (code, reply.get("ok"), reply.get("why"), reply.get("message")) == (1, False, "wrong-key", "wrong key"), said
    assert status(env)[:2] == (0, {"ok": True, "file": True, "scheduler": "none"})


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-7")
def test_a_locked_scheduler_is_unlocked_once_by_two_pcs_at_once_and_a_wrong_key_changes_nothing(env, on_server,
                                                                                                there):
    """A2, A3 (the server's side), B3, B4: started by hand it is locked (heartbeat, status); a wrong key leaves it
    locked; two unlocks at the same moment are both answered "unlocked"; it says `Scheduler unlocked` once; then a
    wrong key leaves it unlocked."""
    cardfile.write(env.home, CARDS, KEY)
    scheduler = there()
    assert scheduler.is_locked(), scheduler.said()
    assert status(env)[:2] == (0, {"ok": True, "file": True, "scheduler": "locked"})

    assert unlock(env, OTHER_KEY)[0] == 1
    assert scheduler.beat().endswith(" locked")
    replies = []
    pcs = [threading.Thread(target=lambda: replies.append(unlock(env, KEY)[:2])) for _ in range(2)]
    for pc in pcs:
        pc.start()
    for pc in pcs:
        pc.join(120)

    assert replies == [(0, {"ok": True, "scheduler": "unlocked"})] * 2, replies
    assert scheduler.is_unlocked(), scheduler.said()
    assert unlock(env, OTHER_KEY)[0] == 1
    assert status(env)[:2] == (0, {"ok": True, "file": True, "scheduler": "unlocked"})
    assert scheduler.said().count("Scheduler unlocked") == 1, scheduler.said()


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-9")
@pytest.mark.parametrize("before", ["no file", "locked"])
def test_cards_received_while_the_scheduler_runs_unlock_it(env, on_server, there, before):
    """A7 N and L: the PC sends the cards while the server's scheduler runs: receive gives it the key; its reply says
    "unlocked", and so does status. With no file yet, an unlock before is refused: there are no cards."""
    if before == "locked":
        cardfile.write(env.home, OPS, KEY)
    scheduler = there()
    assert wait_for(lambda: scheduler.beat() != "", 30), scheduler.said()
    if before == "no file":
        assert unlock(env, KEY)[:2] == (1, NO_CARDS)

    code, reply, said = command(env, "secret", "receive", payload={"key": KEY, "cards": CARDS})

    assert code == 0 and reply.get("ok") is True and reply.get("scheduler") == "unlocked", said
    # (the key applies from the scheduler's next check, and status reads what a check wrote: with no file before, a
    # check between the file's write and the key's arrival may write "locked" once)
    assert wait_for(lambda: status(env)[1] == {"ok": True, "file": True, "scheduler": "unlocked"}, 30), \
        (status(env), scheduler.said())


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-6")
def test_a_key_changed_while_unlocked_is_the_one_the_scheduler_takes_from_then_on(env, on_server, there):
    """A8: unlocked, the key is changed: its reply says "unlocked"; the old key is wrong from then on, the new one
    unlocks."""
    cardfile.write(env.home, CARDS, KEY)
    scheduler = there()
    assert scheduler.is_locked() and unlock(env, KEY)[0] == 0

    code, reply, said = command(env, "secret", "change-key", payload={"key": KEY, "new_key": OTHER_KEY})

    assert code == 0 and reply.get("scheduler") == "unlocked", said
    assert unlock(env, KEY)[1].get("message") == "wrong key"
    assert unlock(env, OTHER_KEY)[:2] == (0, {"ok": True, "scheduler": "unlocked"})


def reading(*names: str) -> str:
    """Python that writes to got.json, for each secret of `names` (built while it runs), the sha256 of its value, or
    null when the run gets none."""
    return ("import hashlib, json\ngot = {}\n"
            f"for name in {list(names)!r}:\n"
            "    try:\n"
            "        got[name] = hashlib.sha256(ctx.home.get_secret(name).encode()).hexdigest()\n"
            "    except KeyError:\n"
            "        got[name] = None\n"
            "with open('got.json', 'w') as f:\n"
            "    json.dump(got, f)\n")


def read_back(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-11")
@pytest.mark.parametrize("words, payload, wanted", [
    ("receive", {"key": KEY, "cards": NEW_UAT}, {"UAT.token": "new-Token-64", "PROD.password": "Prod-Pass-8"}),
    ("start-over", {"new_key": OTHER_KEY, "cards": OPS}, {"OPS.token": "ops-token-9", "UAT.token": None}),
], ids=["receive", "start over"])
def test_cards_written_while_the_scheduler_runs_unlocked_are_the_ones_its_next_run_gets(env, on_server, there, words,
                                                                                        payload, wanted):
    """G7, A7 U: unlocked with the cards, the scheduler is given the new key by the write (its reply says unlocked):
    after a receive the next run gets the values sent and the cards left alone; after a start over only the new
    cards, the old ones gone."""
    cardfile.write(env.home, CARDS, KEY)
    scheduler = there()
    assert scheduler.is_locked() and unlock(env, KEY)[:2] == (0, UNLOCKED), scheduler.said()
    assert scheduler.is_unlocked(), scheduler.said()

    code, reply, said = command(env, "secret", words, payload=payload)
    assert code == 0 and reply.get("ok") is True and reply.get("scheduler") == "unlocked", said
    schedule(env.home, env.root, {"reads": flow_yaml(HOURLY, work=python(reading(*wanted)))})

    got = env.root / "got.json"
    assert wait_for(lambda: read_back(got) is not None, 120), scheduler.said()
    assert read_back(got) == {name: value and hashlib.sha256(value.encode()).hexdigest()
                              for name, value in wanted.items()}


@contextlib.contextmanager
def answering_badly(path: Path, how: str):
    """A socket of the test's own put in the place of the scheduler's at its door's path (renamed over it, so the
    scheduler, seeing its door's file there, keeps it): it takes a knock's line, then answers nothing ("no answer in
    time"), a line that is not JSON ("a bad reply"), or closes ("closes without answering")."""
    stand_in = path.with_name("stand-in")
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(stand_in))
    listening.listen()
    os.rename(stand_in, path)
    done = threading.Event()

    def answers():
        try:
            connection, _ = listening.accept()
        except OSError:  # (closed: no knock came)
            return
        with connection:
            got = b""
            while b"\n" not in got:
                got += connection.recv(65536) or b"\n"
            if how == "no answer in time":
                done.wait(60)
            elif how == "a bad reply":
                connection.sendall(b"not a reply\n")

    threading.Thread(target=answers, daemon=True).start()
    try:
        yield
    finally:
        done.set()
        listening.close()


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-11")
@pytest.mark.parametrize("words, payload, how", [
    ("receive", {"key": KEY, "cards": OPS}, "no answer in time"),
    ("change-key", {"key": KEY, "new_key": OTHER_KEY}, "a bad reply"),
    ("start-over", {"new_key": OTHER_KEY, "cards": OPS}, "closes without answering"),
], ids=["receive, no answer in time", "change-key, a bad reply", "start over, closes without answering"])
def test_cards_written_when_the_unlocked_schedulers_door_answers_badly_say_it_is_locked_and_it_is(env, on_server,
                                                                                                  there, short_home,
                                                                                                  words, payload, how):
    """G7: the scheduler was unlocked; the cards are written (receive, change-key, start over) and the knock that
    would give it the key fails: the reply says the scheduler is locked, never unlocked (exit 0, its other fields as
    ever), and so it is: `taskloom secret status` says locked."""
    cardfile.write(short_home, CARDS, KEY)
    scheduler = there(short_home)
    assert scheduler.is_locked() and unlock(env, KEY, folder=short_home)[:2] == (0, UNLOCKED), scheduler.said()
    assert scheduler.is_unlocked(), scheduler.said()

    with answering_badly(short_home / "door" / "scheduler", how):
        code, reply, said = command(env, "secret", words, payload=payload, folder=short_home)

    wanted = {"ok": True, "scheduler": "locked"}
    if words == "receive":
        wanted.update(added=["OPS"], replaced=[], left_alone=sorted(CARDS))
    assert code == 0 and {k: sorted(v) if isinstance(v, list) else v for k, v in (reply or {}).items()} == wanted, \
        said
    assert wait_for(lambda: status(env, folder=short_home)[:2] == (0, {"ok": True, "file": True,
                                                                        "scheduler": "locked"}), 30), \
        (status(env, folder=short_home), scheduler.said())


@pytest.mark.invariant("SV-8")
def test_a_scheduler_stopped_while_cards_are_received_leaves_the_old_or_the_new_file_whole(env, on_server, there):
    """B7: the scheduler stops while receive writes and knocks: the file opens with the key and holds the old cards
    or the new; no part-written file is left; receive does not fail with a traceback."""
    cardfile.write(env.home, OPS, KEY)
    for _ in range(3):
        scheduler = there()
        assert scheduler.is_locked(), scheduler.said()
        receiving = subprocess.Popen([sys.executable, "-m", "taskloom.cli", "secret", "receive"],
                                     env=server_env(env, env.home), cwd=env.root, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stopping = threading.Thread(target=scheduler.stop)
        stopping.start()
        out, err = receiving.communicate(json.dumps({"key": KEY, "cards": CARDS}), timeout=120)
        stopping.join(60)

        assert "Traceback" not in out + err, out + err
        held = cardfile.read(env.home, KEY)
        assert held in (OPS, {**OPS, **CARDS}), held  # (receive merges: OPS kept, the sent cards added)
        assert not [p.name for p in env.home.rglob("*") if p.name.endswith(".tmp")]


@pytest.mark.invariant("SV-14")
@pytest.mark.parametrize("notify_on", [["skipped"], ["failure"]], ids=["asked", "not asked"])
def test_emails_still_waiting_for_the_unlock_when_the_scheduler_stops_are_counted_in_its_last_line(env, on_server,
                                                                                                  there, smtp,
                                                                                                  notify_on):
    """E8: locked, the scheduler tells of missed runs (Skip) at once and keeps their email; it stops before any unlock:
    its last line says how many were not sent, and none was. Missed runs are not among the events the settings ask
    an email for: none is kept, and its last line counts none."""
    (env.home / "settings.yaml").write_text(yaml.safe_dump(
        {"notify_email": "ops@example.com", "smtp_connection": "mailer", "notify_on": notify_on}), encoding="utf-8")
    # One time missed while the scheduler was off (5 minutes ago) and none due while it runs: a time due at the turn of
    # a minute during the test would be skipped too, its run still going, and that email kept as well.
    then = dt.datetime.now().replace(second=0, microsecond=0) - dt.timedelta(minutes=10)
    flow = yaml.safe_dump({"triggers": [{"schedule": {"cron": f"{(then + dt.timedelta(minutes=5)).minute} * * * *",
                                                      "misfire": "skip"}}],
                           "blocks": {"work": python("pass")}, "edges": []})
    schedule(env.home, env.root, {"plain": flow})
    seen_then(env.home, then)
    cardfile.write(env.home, CARDS, KEY)
    scheduler = there()
    assert wait_for(lambda: "Missed runs skipped" in scheduler.said(), 60), scheduler.said()

    scheduler.stop()

    stopped = [line for line in scheduler.said().splitlines() if "Scheduler stopped" in line]
    if notify_on == ["skipped"]:
        assert stopped and stopped[-1].endswith("; 1 email(s) waiting for the unlock were not sent"), scheduler.said()
    else:
        assert stopped and "email(s) waiting" not in stopped[-1], scheduler.said()
    time.sleep(1.5)
    assert smtp.messages == []


# --- H4: the unlock door ----------------------------------------------------------------------------------------

def fallback_folders(home: Path) -> list[Path]:
    """Where the door's socket goes when <home>/door/scheduler is longer than 100 bytes: /tmp/taskloom-<uid>-<first
    16 hex of sha256(Taskloom folder)> (the folder as given, or as resolved: the contract does not say)."""
    return [Path(f"/tmp/taskloom-{os.getuid()}-{hashlib.sha256(str(h).encode()).hexdigest()[:16]}")
            for h in dict.fromkeys([home, home.resolve()])]


@pytest.fixture
def short_home(env):
    """A Taskloom folder whose door path is short enough (macOS's tmp_path is not), removed at the end."""
    folder = Path(tempfile.mkdtemp(prefix="tl-", dir="/tmp"))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.invariant("SV-6")
def test_the_door_is_a_socket_in_a_folder_only_its_owner_opens_and_a_stale_one_is_replaced(env, on_server, there,
                                                                                            short_home):
    """H4: <home>/door is 0700; a socket file left there by a scheduler that died is replaced, and the door answers."""
    door = short_home / "door"
    door.mkdir(mode=0o700)
    stale = socket.socket(socket.AF_UNIX)
    stale.bind(str(door / "scheduler"))
    stale.close()  # (its file stays: nothing listens)
    cardfile.write(short_home, CARDS, KEY)

    scheduler = there(short_home)
    assert scheduler.is_locked(), scheduler.said()

    assert stat.S_IMODE(door.stat().st_mode) == 0o700 and stat.S_ISSOCK((door / "scheduler").stat().st_mode)
    assert knock_at(door / "scheduler", key_line(OTHER_KEY)) == WRONG_KEY  # (the scheduler listens there)
    assert unlock(env, KEY, folder=short_home)[:2] == (0, {"ok": True, "scheduler": "unlocked"})


def key_line(key: str) -> bytes:
    return json.dumps({"key": key}).encode() + b"\n"


def knock_at(path: Path, data: bytes):
    """What the door's socket at `path` answers to `data`, sent as it is (None: it closed without answering)."""
    with socket.socket(socket.AF_UNIX) as knocking:
        knocking.settimeout(30)
        knocking.connect(str(path))
        knocking.sendall(data)
        got = b""
        while not got.endswith(b"\n"):
            part = knocking.recv(65536)
            if not part:
                break
            got += part
    return json.loads(got) if got else None


@pytest.mark.invariant("SV-6")
def test_the_door_takes_one_line_of_64_kib_at_most(env, on_server, there, short_home):
    """H4 (the design: one JSON line in, 64 KiB at most): a key in a line of 64 KiB exactly is weighed (a wrong key);
    a line one byte longer, or a right key followed by more than 64 KiB of spaces, is not one the door takes; the
    scheduler stays locked."""
    cardfile.write(short_home, CARDS, KEY)
    scheduler = there(short_home)
    assert scheduler.is_locked(), scheduler.said()
    longest = 64 * 1024 - len(json.dumps({"key": ""}))  # (the key of a line of 64 KiB, its newline not counted)

    assert unlock(env, "k" * longest, folder=short_home)[:2] == (1, WRONG_KEY)
    assert unlock(env, "k" * (longest + 1), folder=short_home)[:2] == (1, BAD_LINE)
    padded = json.dumps({"key": KEY}).encode() + b" " * (64 * 1024) + b"\n"
    assert knock_at(short_home / "door" / "scheduler", padded) == BAD_LINE
    time.sleep(1.5)
    assert scheduler.beat().endswith(" locked") and scheduler.proc.poll() is None, scheduler.said()


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("answers, why", [("nothing", "timed out"),
                                          ("by closing", "Expecting value: line 1 column 1 (char 0)")])
def test_a_door_that_does_not_answer_is_told_so_after_10_seconds_at_most(env, on_server, short_home, answers, why):
    """H4 (the design: 10 seconds at most): what listens at the door takes the key's line and answers nothing, or
    closes: unlock says the scheduler did not answer at its door, and why."""
    folder = short_home / "door"
    folder.mkdir(mode=0o700)
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(folder / "scheduler"))
    listening.listen()
    done = threading.Event()

    def listens():
        connection, _ = listening.accept()
        with connection:
            got = b""
            while b"\n" not in got:
                got += connection.recv(65536) or b"\n"
            if answers == "nothing":
                done.wait(60)

    threading.Thread(target=listens, daemon=True).start()
    try:
        code, reply, said = unlock(env, KEY, folder=short_home)
    finally:
        done.set()
        listening.close()

    assert (code, reply) == (1, {"ok": False, "why": "door",
                                 "message": f"the scheduler did not answer at its unlock door ({why})"}), said


@pytest.mark.invariant("SV-6")
def test_a_knock_that_leaves_before_its_answer_or_says_nothing_does_not_keep_the_next_out(env, on_server, there,
                                                                                          short_home):
    """H4 (the design: one knock at a time, 10 seconds at most): a knock gone before its answer, then one that says
    nothing: the next knock is still answered."""
    cardfile.write(short_home, CARDS, KEY)
    scheduler = there(short_home)
    assert scheduler.is_locked(), scheduler.said()
    path = short_home / "door" / "scheduler"
    with socket.socket(socket.AF_UNIX) as leaving:
        leaving.connect(str(path))
        leaving.sendall(key_line(OTHER_KEY))

    assert unlock(env, OTHER_KEY, folder=short_home)[:2] == (1, WRONG_KEY)
    with socket.socket(socket.AF_UNIX) as silent:
        silent.connect(str(path))
        time.sleep(5)  # (the door lets it go 10 seconds after it came; the unlock below waits 10 seconds from its own)
        assert unlock(env, KEY, folder=short_home)[:2] == (0, UNLOCKED)


@pytest.mark.invariant("SV-6")
def test_a_door_that_cannot_open_is_told_once_and_opens_once_it_can_and_again_when_its_file_is_gone(env, on_server,
                                                                                                   there, short_home):
    """H4 (the design: the door is opened again at a check if its socket file is gone): a folder where its socket goes
    keeps it shut: the scheduler says once why the PC cannot unlock it and goes on, locked; once that is gone, the
    door opens at a later check; its socket file removed (a cleaned /tmp), it is made again."""
    path = short_home / "door" / "scheduler"
    path.parent.mkdir(mode=0o700)
    path.mkdir()
    cardfile.write(short_home, CARDS, KEY)
    scheduler = there(short_home)
    assert scheduler.is_locked(), scheduler.said()
    checked = lambda: int((scheduler.beat().split() or ["0"])[0])  # noqa: E731 (its latest check's time)
    first = checked()
    assert wait_for(lambda: checked() >= first + 3, 30), scheduler.said()

    told = [line for line in scheduler.said().splitlines() if "The PC cannot unlock this scheduler" in line]
    assert len(told) == 1, scheduler.said()
    assert " The PC cannot unlock this scheduler: cannot open the unlock door: [Errno " in told[0], told
    assert told[0].endswith(f"'{path.resolve()}'") and scheduler.beat().endswith(" locked"), told

    path.rmdir()
    assert wait_for(lambda: path.is_socket(), 30), scheduler.said()
    path.unlink()
    assert wait_for(lambda: path.is_socket(), 30), scheduler.said()
    assert unlock(env, KEY, folder=short_home)[:2] == (0, UNLOCKED)
    assert scheduler.proc.poll() is None and scheduler.said().count("The PC cannot unlock this scheduler") == 1, \
        scheduler.said()


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("folder_there", ["none", "others can open it", "a file of the user's own"])
def test_a_door_path_too_long_goes_to_tmp_in_a_folder_of_the_users_own_or_is_refused(env, on_server, there,
                                                                                     folder_there):
    """H4: a Taskloom folder whose door path is over 100 bytes gets its socket in /tmp/taskloom-<uid>-<hash>, 0700; a
    folder by that name that others can open, or a file there in its place (even one only its owner opens), is
    refused, with what to do."""
    home = env.root / ("long-" + "x" * 90) / "home"
    home.mkdir(parents=True)
    cardfile.write(home, CARDS, KEY)
    places = fallback_folders(home)
    try:
        for place in places:
            if folder_there == "others can open it":
                place.mkdir(mode=0o755)
                place.chmod(0o755)
            elif folder_there == "a file of the user's own":
                place.write_text("")
                place.chmod(0o600)
        scheduler = there(home)

        if folder_there == "none":
            assert scheduler.is_locked(), scheduler.said()
            made = [p for p in places if p.is_dir()]
            assert len(made) == 1 and stat.S_IMODE(made[0].stat().st_mode) == 0o700, places
            assert stat.S_ISSOCK((made[0] / "scheduler").stat().st_mode)
            assert unlock(env, KEY, folder=home)[:2] == (0, {"ok": True, "scheduler": "unlocked"})
        else:
            refused = [f"The PC cannot unlock this scheduler: cannot open the unlock door: {p} belongs to someone else "
                       "or others can open it; remove it" for p in places]
            assert wait_for(lambda: any(r in scheduler.said() for r in refused), 30), scheduler.said()
    finally:
        for place in places:
            if place.is_dir():
                shutil.rmtree(place, ignore_errors=True)
            else:
                place.unlink(missing_ok=True)


# --- H3: values hidden in what the scheduler and its runs write ---------------------------------------------------

@pytest.mark.invariant("SV-9")
def test_a_value_a_scheduled_run_prints_or_fails_with_is_hidden_in_the_log_the_history_and_the_email(env, on_server,
                                                                                                     there, smtp):
    """H3: unlocked, a scheduled run prints a value and fails with it in its error: `***` stands for it in what the
    scheduler prints, in the run's Log and in the failure email; the value is in none of them."""
    (env.home / "settings.yaml").write_text(yaml.safe_dump(
        {"notify_email": "ops@example.com", "smtp_connection": "mailer", "notify_on": ["failure"]}), encoding="utf-8")
    cardfile.write(env.home, CARDS, KEY)
    scheduler = there()
    assert scheduler.is_locked() and unlock(env, KEY)[0] == 0
    assert scheduler.is_unlocked(), scheduler.said()
    schedule(env.home, env.root, {"leaks": flow_yaml(HOURLY, work=python(
        'h = secret("UAT.host")\nprint("host is", h)\nraise ValueError("cannot reach " + h)'))})

    assert wait_for(lambda: len(smtp.messages) >= 1, 120), scheduler.said()
    logs = " ".join(m for (m,) in env.query("SELECT message FROM logs"))
    mail = " ".join(m.get_body(("html", "plain")).get_content() for m in smtp.messages)
    for text in (scheduler.said(), logs, mail):
        assert "uat-host-7" not in text, text
    assert "***" in logs and "***" in mail, (logs, mail)


# --- H1: no key, no value anywhere else after a whole cycle -------------------------------------------------------

class Sampler(threading.Thread):
    """Reads every visible process's command line and environment, again and again, until stopped."""

    def __init__(self):
        super().__init__(daemon=True)
        self.seen, self.done = [], threading.Event()

    def run(self):
        while not self.done.is_set():
            if Path("/proc").is_dir():
                for proc in Path("/proc").glob("[0-9]*"):
                    for part in ("cmdline", "environ"):
                        try:
                            self.seen.append((proc / part).read_bytes())
                        except OSError:
                            pass
            else:
                done = subprocess.run(["ps", "-axww", "-E", "-o", "command="], capture_output=True)
                self.seen.append(done.stdout)
            time.sleep(0.2)

    def stop(self) -> bytes:
        self.done.set()
        self.join(30)
        return b"\n".join(self.seen)


def files_holding(folders: list[Path], since: float, secrets: list[bytes]) -> list[str]:
    found = []
    for folder in folders:
        try:
            paths = list(folder.rglob("*"))
        except OSError:
            continue
        for path in paths:
            try:
                if not path.is_file() or path.is_symlink() or path.stat().st_mtime < since \
                        or path.stat().st_size > 50_000_000:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            found += [f"{path}: {s.decode()}" for s in secrets if s in data]
    return found


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-3")
@pytest.mark.invariant("SV-9")
def test_after_a_whole_cycle_no_key_and_no_value_is_in_a_file_or_a_process_list(env, on_server, there):
    """H1: cards received, the scheduler started (locked) and unlocked, a scheduled run that uses a value, a run by
    hand (the key typed), the key changed and the scheduler unlocked with the new one: no key and no value is in any
    file of the test's folders or of the temp folders written since, nor on any process's command line or in its
    environment."""
    old_key, new_key = f"h1-key-{random.token_hex(8)}", f"h1-new-{random.token_hex(8)}"
    token, host = f"h1-token-{random.token_hex(8)}", f"h1-host-{random.token_hex(8)}"
    cards = {"UAT": {"uses": None, "rows": {"token": None, "host": None}, "values": {"token": token, "host": host}}}
    wanted = hashlib.sha256(token.encode()).hexdigest()
    code = ('import hashlib\nopen("got-scheduled.txt", "w").write('
            'hashlib.sha256((secret("UAT.token") + secret("UAT.host")[:0]).encode()).hexdigest())')
    began = time.time() - 1
    sampler = Sampler()
    sampler.start()
    try:
        assert command(env, "secret", "receive", payload={"key": old_key, "cards": cards})[0] == 0
        scheduler = there()
        assert scheduler.is_locked(), scheduler.said()
        assert unlock(env, old_key)[:2] == (0, {"ok": True, "scheduler": "unlocked"})
        assert scheduler.is_unlocked(), scheduler.said()
        schedule(env.home, env.root, {"uses": flow_yaml(HOURLY, work=python(code))})
        assert wait_for(lambda: list(env.root.glob("got-*.txt")), 120), scheduler.said()
        assert [p.read_text() for p in env.root.glob("got-*.txt")] == [wanted]

        flow = env.root / "by-hand.yaml"
        flow.write_text(yaml.safe_dump({"blocks": {"work": python(
            'import hashlib\nopen("by-hand.txt", "w").write(hashlib.sha256(secret("UAT.token").encode()).hexdigest())'
        )}, "edges": []}), encoding="utf-8")
        assert Terminal(env, "run", flow).type_when_asked([old_key]) == 0
        assert (env.root / "by-hand.txt").read_text() == wanted

        assert command(env, "secret", "change-key", payload={"key": old_key, "new_key": new_key})[0] == 0
        assert unlock(env, new_key)[:2] == (0, {"ok": True, "scheduler": "unlocked"})
        scheduler.stop()
    finally:
        listed = sampler.stop()

    secrets = [s.encode() for s in (old_key, new_key, token, host)]
    assert not [s.decode() for s in secrets if s in listed], "a key or a value on a command line or in an environment"
    folders = [env.root, Path(tempfile.gettempdir()), Path("/tmp")]
    assert files_holding(folders, began, secrets) == []


# --- the PC's keeper ---------------------------------------------------------------------------------------------

def by_hand_there(env, remote: Path) -> subprocess.Popen:
    """A scheduler started by hand on the server for its Taskloom folder `remote` (not by the keeper)."""
    return subprocess.Popen([sys.executable, "-m", "taskloom.cli", "scheduler", "--headless"],
                            env=server_env(env, remote), cwd=env.root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def beat(remote: Path) -> str:
    try:
        return (remote / "scheduler.heartbeat").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def unlocked(remote: Path, timeout: float = 90) -> bool:
    return wait_for(lambda: re.fullmatch(r"\d+", beat(remote)) is not None, timeout)


@pytest.fixture
def remote(server):
    folder = server.home_path / ".taskloom"
    folder.mkdir()
    yield folder
    end(folder)


@pytest.mark.invariant("SV-2")
@pytest.mark.parametrize("cards_there", ["no file", "a file"])
def test_the_keeper_starting_a_scheduler_unlocks_it_at_once_and_says_only_that_it_restarted(env, remote, cards_there):
    """A1 N and L: no scheduler runs on the server; the keeper starts one and, as it is locked, gives it the key at
    once: you are told only `Server scheduler restarted`."""
    if cards_there == "a file":
        cardfile.write(remote, CARDS, KEY)
    credentials.set_server_key("appserver", KEY)
    keeper(env, command=TASKLOOM_THERE)
    scheduler, notes = service(env, {})

    check_servers(scheduler)

    assert told(notes) == [RESTARTED], notes
    assert unlocked(remote), beat(remote)


@pytest.mark.invariant("SV-2")
def test_the_keeper_unlocks_a_scheduler_started_by_hand_once_and_again_after_a_restart(env, remote):
    """A2, A3, A9: a scheduler started by hand is locked; the keeper gives it the key and says so; at its next check
    it does nothing more; the scheduler stops: the keeper starts one, unlocks it and says only that it restarted."""
    cardfile.write(remote, CARDS, KEY)
    credentials.set_server_key("appserver", KEY)
    keeper(env, command=TASKLOOM_THERE)
    scheduler, notes = service(env, {})
    by_hand = by_hand_there(env, remote)
    try:
        assert wait_for(lambda: beat(remote).endswith(" locked"), 30), beat(remote)

        check_servers(scheduler)

        assert [(t, m) for t, m in notes if "appserver" in m] == [("Server unlocked", UNLOCKED_BY_PC)], notes
        assert unlocked(remote), beat(remote)
        notes.clear()
        check_servers(scheduler)
        assert told(notes) == [], notes

        stop_service(remote, by_hand)
        check_servers(scheduler)
        assert told(notes) == [RESTARTED], notes
        assert unlocked(remote), beat(remote)
    finally:
        end(remote, by_hand)


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("pc_key, message", [(OTHER_KEY, WRONG_KEY_AT_PC), (None, NO_KEY_AT_PC), (KEY, DAMAGED)],
                         ids=["wrong key", "no key", "damaged file"])
def test_the_keeper_that_cannot_unlock_says_why_and_the_scheduler_stays_locked(env, remote, pc_key, message):
    """A2 refused: this PC's key is not the server's, or it keeps none: you are told what to do. The server's file
    was changed after Taskloom wrote it: you are told what the server says of it."""
    cardfile.write(remote, CARDS, KEY)
    if message == DAMAGED:
        sealed = remote / "cards.sealed"
        data = sealed.read_bytes()
        sealed.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))  # (its last byte changed)
        message = f"appserver: {sealed} {DAMAGED}"
    if pc_key:
        credentials.set_server_key("appserver", pc_key)
    keeper(env, command=TASKLOOM_THERE)
    scheduler, notes = service(env, {})
    by_hand = by_hand_there(env, remote)
    try:
        assert wait_for(lambda: beat(remote).endswith(" locked"), 30), beat(remote)

        check_servers(scheduler)

        assert [(t, m) for t, m in notes if "appserver" in m] == [("Cannot unlock server", message)], notes
        time.sleep(1.5)
        assert beat(remote).endswith(" locked")
    finally:
        end(remote, by_hand)


@pytest.mark.invariant("SV-2")
def test_the_keeper_answered_by_no_taskloom_on_the_server_says_the_last_line_it_printed(env, remote, server):
    """A2 refused: the keeper's command on the server is not a Taskloom that answers (it prints why on stderr and
    ends): you are told the server's Taskloom did not answer, with the last line it printed."""
    command = server.home_path / "not-taskloom"
    command.write_text("#!/bin/sh\necho one >&2\necho two >&2\necho 'three: it cannot start' >&2\nexit 1\n",
                       encoding="utf-8")
    command.chmod(0o755)
    credentials.set_server_key("appserver", KEY)
    keeper(env, command=str(command))
    running = sleeper()  # (a scheduler that runs there, locked: its process and its heartbeat)
    (remote / "scheduler.pid").write_text(str(running.pid), encoding="utf-8")
    (remote / "scheduler.heartbeat").write_text(f"{int(time.time())} locked", encoding="utf-8")
    scheduler, notes = service(env, {})
    try:
        check_servers(scheduler)
    finally:
        end(remote, running)

    assert [(t, m) for t, m in notes if "appserver" in m] == [
        ("Cannot unlock server", "appserver: Taskloom on the server did not answer (three: it cannot start)")], notes
