"""Credentials on a server (docs/promises/server-credentials.yaml, SV-*) through the real `taskloom` program on the
server: the commands the PC runs there over SSH (`taskloom secret receive | change-key | start-over`, the key and the
cards on standard input only), sent through the tests' SSH server (tests/sshserver.py, which runs every command as a
server with no credential store); a flow started by hand on the server, on a terminal of its own (a pty) or by another
program; `taskloom secret set | list | delete` there; and the old plain files a server may still have. Rows A6, B5,
C1-C3, C5, C6, F1-F4, G2, G6, G7 and I1 of the stage's combinations table (the file itself: test_server_cardfile.py).

What the tests take as given (the stage's design contract):
- Each command reads one JSON object on stdin and writes one JSON line on stdout. Exit 0: done, {"ok": true, ...}
  (receive adds "added", "replaced" and "left_alone": card names, in no particular order; a name replaced may be in
  either spelling). Exit 1: refused, {"ok": false, "why": ..., "message": ...} and `error: <message>` on stderr.
  Exit 2: bad input (not JSON, a field missing, a bad card name, an empty new key), or run on a PC.
- The cards sent are {CARD: {"uses": "X" | null, "rows": {key: null | "CARD.key"}, "values": {key: "value"}}}, as
  the file holds them; the tests open the server's file with taskloom.cardfile.read to see what it holds.
- `ssh.Session.run(command, input=bytes)` writes the bytes to the command's stdin, then ends its input.
- A flow started by hand asks `Key for this server's cards: ` (hidden) only when the file exists and the flow needs a
  secret; it is checked by what the terminal shows, the messages as written in the contract, with or without the
  `error: ` before them.
Servers are never Windows, so neither are these tests.
"""

import json
import os
import shlex
import signal
import subprocess
import sys
import time
import unicodedata
import warnings
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("a server is never Windows", allow_module_level=True)

import pty  # noqa: E402
import select  # noqa: E402

from taskloom import cardfile, credentials, ssh  # noqa: E402
from taskloom.config import Home  # noqa: E402
from taskloom.scheduler import acquire_lock  # noqa: E402
from test_credentials_refs import python, write_flow  # noqa: E402
from test_credentials_store import LONG, NO_STORE, entries, plant, taskloom, write_cards  # noqa: E402

THERE = f"{shlex.quote(sys.executable)} -m taskloom.cli"  # (this worktree's Taskloom, through PYTHONPATH)
TEST_STORE = "taskloom_test_store.FileStore"
KEY = "Server-Schlüssel 42"
OTHER_KEY = "another Key 43"
PROMPT = "Key for this server's cards: "
NO_KEYBOARD = ("this flow needs the server's key to read its secrets, and there is no keyboard to type it on (it was "
               "started by another program): start it from a terminal, or let the server's scheduler run it")
SERVER_ONLY = "on a server the cards come from the PC: open Credentials on the PC and use Send to server…"
A_PC = "this is a PC: its cards are in Credentials; these commands are for a server"
NO_CARDS_YET = "there are no cards on this server yet"
DOOR_NOT_OPEN = ("the scheduler runs but its unlock door is not open: it told why when it started (in scheduler.log "
                 "when the PC started it)")
EMPTY_KEY = "the key is empty: choose a key of at least one character"
NAMES = "use letters, digits, _ and -"
TOKEN ="Tök€n-Ω\nzweite Zeile 7"
CARDS = {"UAT": {"uses": None, "rows": {"token": None, "host": None}, "values": {"token": TOKEN, "host": "uat-host-7"}},
         "DEFAULT": {"uses": "UAT", "rows": {"archive": "PROD.password"}, "values": {}},
         "PROD": {"uses": None, "rows": {"password": None}, "values": {"password": "Prod-Pass-8"}}}
OPS = {"OPS": {"uses": None, "rows": {"token": None}, "values": {"token": "ops-token-9"}}}


def old_file(path) -> str:
    return (f"{path} is from an older Taskloom and is no longer read: this server's cards are in cards.sealed, sent "
            "from the PC (Credentials → Send to server…); delete it")


# --- the server, its commands ------------------------------------------------------------------------------------

@pytest.fixture
def remote(env, monkeypatch):
    """The tests' SSH server as a server with Taskloom: its Taskloom folder (made, with no cards yet) and an SSH
    session to it from the PC."""
    from sshserver import PASSWORD, USER, SSHTestServer

    monkeypatch.setattr(credentials, "ON_A_PC", False)
    home = env.root / "server"
    home.mkdir()
    folder = home / ".taskloom"
    folder.mkdir()
    srv = SSHTestServer(home).start()
    conn = {"host": "127.0.0.1", "port": srv.port, "username": USER, "password": PASSWORD}
    session = ssh.Session(conn, Home(env.home))
    yield SimpleNamespace(home=home, folder=folder, conn=conn, session=session, pc=Home(env.home))
    session.close()
    srv.stop()


def there(remote, words: str, role: str = "") -> str:
    """The command line of `taskloom secret WORDS` on the server, with its Taskloom folder (no key, no value on it)."""
    return f"env {role}TASKLOOM_HOME={shlex.quote(str(remote.folder))} {THERE} secret {words}"


def command(remote, words: str, payload, role: str = "") -> SimpleNamespace:
    """`taskloom secret WORDS` run on the server as the PC runs it: over SSH, `payload` (JSON, or bytes as they are)
    on its standard input. Its exit code, what it printed and its reply (the JSON line it printed, or None)."""
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    return answered(*remote.session.run(there(remote, words, role), input=data))


def on_the_server(env, *words, payload) -> SimpleNamespace:
    """`taskloom WORDS` run on the server itself (`env` as a server: on_server), `payload` (JSON) on its standard
    input; as command() gives it."""
    result = taskloom(env, *words, stdin=json.dumps(payload))
    return answered(result.returncode, result.stdout, result.stderr)


def answered(code: int, out: str, err: str) -> SimpleNamespace:
    lines = out.splitlines()
    try:
        reply = json.loads(lines[0]) if len(lines) == 1 else None
    except json.JSONDecodeError:
        reply = None
    return SimpleNamespace(code=code, out=out, err=err, reply=reply)


def done(answer, **names):
    """The command did it: exit 0 and {"ok": true}; for each of `names`, the reply's list holds those card names."""
    assert (answer.code, (answer.reply or {}).get("ok")) == (0, True), answer
    for field, wanted in names.items():
        assert sorted(n.casefold() for n in answer.reply[field]) == sorted(n.casefold() for n in wanted), answer.reply


def refused(answer, message: str, why: str | None = None):
    """The command refused: exit 1, {"ok": false, "why", "message"} on stdout and `error: <message>` on stderr."""
    assert answer.code == 1, answer
    assert answer.reply is not None and answer.reply.get("ok") is False and answer.reply.get("message") == message, answer
    if why is not None:
        assert answer.reply.get("why") == why, answer
    assert f"error: {message}" in answer.err.splitlines(), answer


def bad_input(answer, message: str | None = None):
    """Bad input: exit 2, no traceback; with `message`, answered as a refusal is, with why bad-input: {"ok": false,
    "why": "bad-input", "message"} on stdout and `error: <message>` on stderr."""
    assert answer.code == 2, answer
    assert "Traceback" not in answer.out + answer.err, answer
    if message is not None:
        assert answer.reply == {"ok": False, "why": "bad-input", "message": message}, answer
        assert f"error: {message}" in answer.err.splitlines(), answer


def sealed(remote):
    return remote.folder / "cards.sealed"


def leftovers(folder) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.endswith(".tmp"))


def wait_for(path, timeout: float = 60) -> str:
    deadline = time.monotonic() + timeout
    while not (path.exists() and path.read_text().strip()):
        assert time.monotonic() < deadline, f"{path} did not appear"
        time.sleep(0.1)
    return path.read_text().strip()


# --- C1, C2, C3: the key -----------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-1")
@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-10")
def test_cards_sent_to_a_server_with_none_make_its_file_and_only_that_key_opens_it_after(env, remote):
    """C1, C2: the first receive makes cards.sealed (0600) with the key sent, holding the cards sent; a later receive
    with another key is refused with "wrong key" and changes nothing; with the key it adds what is sent."""
    first = command(remote, "receive", {"key": KEY, "cards": CARDS})

    done(first, added=["UAT", "DEFAULT", "PROD"], replaced=[], left_alone=[])
    assert first.reply["scheduler"] == "none", first.reply  # (no scheduler runs there)
    assert cardfile.read(remote.folder, KEY) == CARDS
    assert sealed(remote).stat().st_mode & 0o777 == 0o600
    before = sealed(remote).read_bytes()

    wrong = command(remote, "receive", {"key": OTHER_KEY, "cards": OPS})

    refused(wrong, "wrong key", "wrong-key")
    assert sealed(remote).read_bytes() == before

    right = command(remote, "receive", {"key": KEY, "cards": OPS})

    done(right, added=["OPS"], replaced=[], left_alone=["UAT", "DEFAULT", "PROD"])
    assert cardfile.read(remote.folder, KEY) == {**CARDS, **OPS}
    assert leftovers(remote.folder) == []


@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-11")
def test_an_empty_key_is_refused_when_it_is_chosen_and_nothing_is_written(env, remote):
    """C3: an empty key for a server with no cards yet, an empty new key in change-key and in start-over: bad input
    (exit 2), saying the key is empty; no file is made, and a file there keeps its bytes and its key."""
    bad_input(command(remote, "receive", {"key": "", "cards": CARDS}), EMPTY_KEY)
    assert not sealed(remote).exists()

    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    before = sealed(remote).read_bytes()

    bad_input(command(remote, "change-key", {"key": KEY, "new_key": ""}), EMPTY_KEY)
    bad_input(command(remote, "start-over", {"new_key": "", "cards": OPS}), EMPTY_KEY)

    assert sealed(remote).read_bytes() == before
    assert cardfile.read(remote.folder, KEY) == CARDS


@pytest.mark.invariant("SV-7")
@pytest.mark.parametrize("words, payload, message", [
    ("receive", b"not JSON", "what came on standard input is not one JSON object"),
    ("receive", {"cards": OPS}, "what came on standard input has no key"),
    ("receive", {"key": KEY}, "what came on standard input has no cards"),
    ("receive", {"key": KEY, "cards": {"O PS": OPS["OPS"]}}, f"the card 'O PS' holds a space: {NAMES}"),
    ("receive", {"key": KEY, "cards": {"O.PS": OPS["OPS"]}},
     f"the card 'O.PS' holds a dot, which separates the card and the key: {NAMES}"),
    ("change-key", {"key": KEY}, "what came on standard input has no new_key"),
    ("start-over", {"new_key": OTHER_KEY}, "what came on standard input has no cards"),
], ids=["not JSON", "no key", "no cards", "a card name with a space", "a card name with a dot", "no new key",
        "start over without cards"])
def test_bad_input_is_refused_with_exit_code_2_and_the_file_is_left_as_it_was(env, remote, words, payload, message):
    """Bad input answers as a refusal does, with why bad-input, saying what is wrong (the PC shows it)."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    before = sealed(remote).read_bytes()

    bad_input(command(remote, words, payload), message)

    assert sealed(remote).read_bytes() == before
    assert leftovers(remote.folder) == []


@pytest.mark.invariant("SV-7")
def test_bad_input_in_the_cards_sent_says_what_is_wrong_and_the_file_is_left_as_it_was(env, remote):
    """The cards on standard input are checked whole, as the PC makes them (names as it allows, none twice in any
    case, uses, rows and values only, rows and values mappings, a pointer CARD.key, values text; the keys text): each
    receive of cards otherwise is bad input saying what is wrong, and the file keeps its bytes."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    before = sealed(remote).read_bytes()
    ops = OPS["OPS"]

    for payload, message in [
        ({}, "what came on standard input has no key and no cards"),
        ({"key": 5, "cards": OPS}, "a key is not text"),
        ({"key": KEY, "cards": [1]}, "the cards are not a mapping of card names to cards"),
        ({"key": KEY, "cards": {"OPS": ops, "ops": ops}}, "the card OPS is there twice (upper and lower case are one "
                                                          "name)"),
        ({"key": KEY, "cards": {"OPS": {**ops, "note": "x"}}}, "card OPS: give its uses, rows and values, and nothing "
                                                               "else"),
        ({"key": KEY, "cards": {"OPS": {**ops, "rows": []}}},
         "card OPS: its rows and values are mappings of key names"),
        ({"key": KEY, "cards": {"OPS": {**ops, "uses": "U AT"}}}, f"the card it uses 'U AT' holds a space: {NAMES}"),
        ({"key": KEY, "cards": {"OPS": {**ops, "rows": {"to ken": None}}}}, f"the key 'to ken' holds a space: {NAMES}"),
        ({"key": KEY, "cards": {"OPS": {**ops, "rows": {"token": None, "TOKEN": None}}}},
         "card OPS: the key token is there twice (upper and lower case are one name)"),
        ({"key": KEY, "cards": {"OPS": {**ops, "rows": {"token": 5}}}},
         "'5' is not a credential: a reference needs CARD.key, a card and one of its keys (e.g. UAT.password)"),
        ({"key": KEY, "cards": {"OPS": {**ops, "values": {"to ken": "x"}}}},
         f"the key 'to ken' holds a space: {NAMES}"),
        ({"key": KEY, "cards": {"OPS": {**ops, "values": {"token": 5}}}}, "card OPS: the value of token is not text"),
    ]:
        bad_input(command(remote, "receive", payload), message)

    assert sealed(remote).read_bytes() == before
    assert cardfile.read(remote.folder, KEY) == CARDS
    assert leftovers(remote.folder) == []


@pytest.mark.invariant("SV-7")
@pytest.mark.parametrize("words, payload", [("receive", {"key": KEY, "cards": CARDS}),
                                            ("change-key", {"key": KEY, "new_key": OTHER_KEY}),
                                            ("start-over", {"new_key": KEY, "cards": CARDS})])
def test_the_server_commands_run_on_a_pc_are_refused_saying_its_cards_are_in_credentials(env, remote, words, payload):
    """Run where Taskloom is a PC: exit 2, the message, and no cards file is made."""
    answer = command(remote, words, payload, role="TEST_ON_A_PC=1 ")

    bad_input(answer)
    assert A_PC in answer.err, answer
    assert sorted(p.name for p in remote.folder.iterdir()) == []


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-5")
def test_a_key_of_non_english_letters_composed_otherwise_opens_the_same_file(env, remote):
    """C5: the key chosen with composed letters (as typed on a Windows PC), then sent with decomposed ones."""
    composed, decomposed = unicodedata.normalize("NFC", KEY), unicodedata.normalize("NFD", KEY)
    assert composed != decomposed

    done(command(remote, "receive", {"key": composed, "cards": CARDS}))
    done(command(remote, "receive", {"key": decomposed, "cards": OPS}), added=["OPS"])

    assert cardfile.read(remote.folder, composed) == {**CARDS, **OPS}


@pytest.mark.invariant("SV-2")
def test_a_key_of_200_characters_works_and_one_character_less_is_wrong(env, remote):
    """C6."""
    key = ("Lang-Schlüssel-𝄞-" * 20)[:200]

    done(command(remote, "receive", {"key": key, "cards": CARDS}))
    done(command(remote, "receive", {"key": key, "cards": OPS}), added=["OPS"])
    refused(command(remote, "receive", {"key": key[:199], "cards": OPS}), "wrong key", "wrong-key")

    assert cardfile.read(remote.folder, key) == {**CARDS, **OPS}


# --- G2, G6: what is sent ----------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-7")
def test_a_sent_card_replaces_the_servers_card_whole_and_cards_not_sent_are_left_alone(env, remote):
    """G2: the server has UAT (two rows), DEFAULT and PROD; the PC sends uat (one row, in other case) and OPS. uat
    replaces UAT whole (no row or value of the old one is kept), in the spelling sent; OPS is added; DEFAULT and PROD
    are left alone, as they were; the reply says so."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    uat = {"uses": None, "rows": {"token": None}, "values": {"token": "new-Token-10"}}

    answer = command(remote, "receive", {"key": KEY, "cards": {"uat": uat, **OPS}})

    done(answer, added=["OPS"], replaced=["uat"], left_alone=["DEFAULT", "PROD"])
    assert cardfile.read(remote.folder, KEY) == {"uat": uat, "DEFAULT": CARDS["DEFAULT"], "PROD": CARDS["PROD"], **OPS}


@pytest.mark.invariant("SV-7")
def test_values_of_5000_characters_line_breaks_and_other_alphabets_arrive_exactly(env, remote):
    """G6: values (and card and key names) arrive in the server's file exactly as sent."""
    cards = {"Kärtchen": {"uses": None,
                          "rows": {"lang": None, "zeilen": None, "schlüssel": None, "leer": None},
                          "values": {"lang": LONG, "zeilen": "eins\r\nzwei\ndrei\r", "leer": "",
                                     "schlüssel": "Ключ 𝄞 日本語 \"quoted\" 'single' \\back\\slash\ttab {{x}}"}}}

    done(command(remote, "receive", {"key": KEY, "cards": cards}), added=["Kärtchen"])

    assert cardfile.read(remote.folder, KEY) == cards


# --- G7: a key changed, a key lost --------------------------------------------------------------------------------

@pytest.mark.invariant("SV-11")
@pytest.mark.invariant("SV-6")
def test_after_a_key_change_the_old_key_gets_wrong_key_and_the_new_one_opens_the_same_cards(env, remote):
    """G7: change-key with the current key seals the same cards with the new one; then the old key is "wrong key"
    for receive and for the file, the new one opens it. A change-key with a wrong current key is refused and changes
    nothing."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))

    refused(command(remote, "change-key", {"key": "not the key", "new_key": OTHER_KEY}), "wrong key", "wrong-key")
    assert cardfile.read(remote.folder, KEY) == CARDS

    done(command(remote, "change-key", {"key": KEY, "new_key": OTHER_KEY}))

    assert cardfile.read(remote.folder, OTHER_KEY) == CARDS
    with pytest.raises(cardfile.CardFileError) as old:
        cardfile.read(remote.folder, KEY)
    assert old.value.why == "wrong-key"
    refused(command(remote, "receive", {"key": KEY, "cards": OPS}), "wrong key", "wrong-key")
    assert cardfile.read(remote.folder, OTHER_KEY) == CARDS
    assert sealed(remote).stat().st_mode & 0o777 == 0o600 and leftovers(remote.folder) == []


@pytest.mark.invariant("SV-11")
def test_a_key_change_on_a_server_with_no_cards_is_refused_saying_so(env, remote):
    refused(command(remote, "change-key", {"key": KEY, "new_key": OTHER_KEY}), NO_CARDS_YET, "no-cards")

    assert not sealed(remote).exists()


@pytest.mark.invariant("SV-11")
@pytest.mark.parametrize("before", ["its key lost", "damaged"])
def test_start_over_replaces_the_file_without_its_key_and_the_servers_old_cards_are_gone(env, remote, before):
    """G7: the key is lost (or the file is damaged): start-over, with a new key and the cards, makes a new file;
    only the new key opens it, and it holds only the cards sent."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    if before == "damaged":
        data = bytearray(sealed(remote).read_bytes())
        data[80] ^= 0xFF
        sealed(remote).write_bytes(bytes(data))

    done(command(remote, "start-over", {"new_key": OTHER_KEY, "cards": OPS}))

    assert cardfile.read(remote.folder, OTHER_KEY) == OPS
    with pytest.raises(cardfile.CardFileError) as old:
        cardfile.read(remote.folder, KEY)
    assert old.value.why == "wrong-key"
    assert sealed(remote).stat().st_mode & 0o777 == 0o600 and leftovers(remote.folder) == []


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("words, payload", [("receive", {"key": KEY, "cards": OPS}),
                                            ("change-key", {"key": KEY, "new_key": OTHER_KEY})])
def test_cards_sent_to_a_damaged_file_and_a_key_change_of_it_are_refused_saying_so_and_it_is_left_as_it_was(
        env, remote, words, payload):
    """G7: the server's file was changed since Taskloom wrote it: receive and change-key, with its key, are refused,
    saying the file is damaged and naming it; its bytes are as they were."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    data = bytearray(sealed(remote).read_bytes())
    data[80] ^= 0xFF
    sealed(remote).write_bytes(bytes(data))

    answer = command(remote, words, payload)

    refused(answer, f"{sealed(remote)} is damaged or was changed since Taskloom wrote it: it is not used (Start over, "
                    "in Send to server… on the PC, replaces it)", "damaged")
    assert sealed(remote).read_bytes() == bytes(data) and leftovers(remote.folder) == []


# --- B5: the connection drops ------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-8")
def test_a_connection_dropped_while_sending_leaves_the_servers_file_old_or_new_never_half(env, remote):
    """B5: half of what is sent arrives, then the connection drops: the command gets no JSON (exit 2) and the file
    is as it was; all of it arrives and the connection drops before the answer: the file holds the old cards or all
    that was sent. Either way it opens with the key, and no temporary file is left."""
    done(command(remote, "receive", {"key": KEY, "cards": CARDS}))
    before = sealed(remote).read_bytes()
    data = json.dumps({"key": KEY, "cards": OPS}).encode("utf-8")

    def send_then_drop(sent: bytes, name: str, end_input: bool) -> str:
        ended = remote.home / f"{name}.exit"
        client = ssh.connect(remote.conn, remote.pc)
        channel = client.get_transport().open_session()
        channel.exec_command(f"{there(remote, 'receive')}; echo $? > {shlex.quote(str(ended))}")
        channel.sendall(sent)
        if end_input:
            channel.shutdown_write()
        client.close()  # the connection drops, before any answer is read
        return wait_for(ended)

    assert send_then_drop(data[:len(data) // 2], "half", end_input=False) == "2"
    assert sealed(remote).read_bytes() == before
    assert leftovers(remote.folder) == []

    send_then_drop(data, "all", end_input=True)
    assert cardfile.read(remote.folder, KEY) in (CARDS, {**CARDS, **OPS})
    assert leftovers(remote.folder) == []


# --- `taskloom scheduler unlock` and `taskloom secret status` on the server ----------------------------------------

@pytest.mark.invariant("SV-2")
def test_unlock_with_no_scheduler_running_and_no_cards_is_refused_saying_there_are_none_yet(on_server):
    """Nothing to unlock and no file to check the key against: refused (exit 1, no-cards), saying so; no file made."""
    env = on_server

    refused(on_the_server(env, "scheduler", "unlock", payload={"key": KEY}), NO_CARDS_YET, "no-cards")

    assert not (env.home / "cards.sealed").exists()


@pytest.mark.invariant("SV-2")
def test_unlock_while_a_scheduler_runs_with_no_door_open_is_refused_saying_where_it_told_why(on_server):
    """A scheduler runs (it holds the Taskloom folder's lock, as `taskloom scheduler` does) but no unlock door is
    open: refused (exit 1, why door), saying so and where the scheduler told why."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    lock = acquire_lock(Home(env.home))
    try:
        answer = on_the_server(env, "scheduler", "unlock", payload={"key": KEY})
    finally:
        lock.close()

    refused(answer, DOOR_NOT_OPEN, "door")


@pytest.mark.invariant("SV-7")
def test_status_as_a_scheduler_starts_says_it_runs(on_server):
    """`taskloom secret status` while a scheduler has taken the Taskloom folder's lock and written no heartbeat yet:
    exit 0, no file, and a scheduler that runs (locked or not, never "none")."""
    env = on_server
    lock = acquire_lock(Home(env.home))
    try:
        answer = on_the_server(env, "secret", "status", payload={})
    finally:
        lock.close()

    assert not (env.home / "scheduler.heartbeat").exists()
    assert answer.code == 0 and answer.reply in ({"ok": True, "file": False, "scheduler": "locked"},
                                                 {"ok": True, "file": False, "scheduler": "unlocked"}), answer


# --- a flow started by hand on the server (A6, F1-F4, I1) ---------------------------------------------------------

@pytest.fixture
def on_server(env, monkeypatch):
    """`env` as a server: the programs it starts act as a server with no credential store."""
    monkeypatch.setattr(credentials, "ON_A_PC", False)
    env.env.update(TEST_ON_A_PC="0", PYTHON_KEYRING_BACKEND=NO_STORE)
    return env


def needs_a_secret(env):
    """A flow whose Python Code writes the value of UAT.token to got.json."""
    return write_flow(env, {"use": python(
        'import json\njson.dump(str(secret("UAT.token")), open("got.json", "w", encoding="utf-8"))')}, name="needs")


def needs_nothing(env):
    return write_flow(env, {"work": python('open("ran.txt", "w").write("ran")')}, name="plain")


def got(env):
    path = env.root / "got.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def runs(env) -> int:
    return len(env.query("SELECT id FROM runs")) if (env.home / "history.db").exists() else 0


def by_another_program(env, *args, stdin: str | None = None):
    """`taskloom ARGS` started by another program: no terminal of its own (a new session), stdin a pipe."""
    return taskloom(env, *args, stdin=stdin, start_new_session=True)


class Terminal:
    """`taskloom ARGS` started on a terminal of its own (a pty), as you start it on the server and type into it."""

    def __init__(self, env, *args):
        with warnings.catch_warnings():  # (forking while the tests' threads run: the child only starts the program)
            warnings.simplefilter("ignore", DeprecationWarning)
            pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(env.root)
                os.execve(sys.executable, [sys.executable, "-m", "taskloom.cli", *map(str, args)], env.env)
            finally:
                os._exit(127)
        self.pid, self.fd, self.shown, self.asked = pid, fd, b"", []

    @property
    def screen(self) -> str:
        return self.shown.decode("utf-8", "replace")

    def prompts(self) -> int:
        return self.screen.count(PROMPT)

    def type_when_asked(self, typed: list[str], timeout: float = 120) -> int | None:
        """Types each of `typed` and Enter, each only once the program has asked for the key, and reads all it shows
        until it ends; each time it asks, what the screen shows then is kept in `asked`. Its exit code; None if it
        asked once more than there was to type or did not end in time (then it is stopped)."""
        deadline, answered, code = time.monotonic() + timeout, 0, None
        try:
            while time.monotonic() < deadline:
                if self.prompts() > answered:
                    self.asked.append(self.screen)
                    if answered == len(typed):
                        break
                    os.write(self.fd, typed[answered].encode("utf-8") + b"\n")
                    answered += 1
                if select.select([self.fd], [], [], 0.1)[0]:
                    try:
                        data = os.read(self.fd, 65536)
                    except OSError:  # (Linux: the program ended)
                        data = b""
                    if not data:
                        code = os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1])
                        break
                    self.shown += data
            return code
        finally:
            if code is None:
                os.kill(self.pid, signal.SIGKILL)
                os.waitpid(self.pid, 0)
            os.close(self.fd)


@pytest.mark.invariant("SV-5")
@pytest.mark.invariant("SV-2")
@pytest.mark.parametrize("form", ["NFC", "NFD"], ids=["typed as chosen", "typed with decomposed letters"])
def test_a_flow_started_by_hand_on_a_terminal_asks_for_the_key_hidden_and_runs_with_the_values(on_server, form):
    """F1 (and C5): the server has cards; a flow that needs UAT.token, started on a terminal, asks for the key once,
    without showing what is typed; with the key (its letters composed or not) it runs and gets the value exactly."""
    env = on_server
    cardfile.write(env.home, CARDS, unicodedata.normalize("NFC", KEY))
    typed = unicodedata.normalize(form, KEY)

    terminal = Terminal(env, "run", needs_a_secret(env))
    code = terminal.type_when_asked([typed])

    assert code == 0, terminal.screen
    assert terminal.prompts() == 1, terminal.screen
    assert got(env) == TOKEN
    assert typed not in terminal.screen and "Schl" not in terminal.screen, terminal.screen  # (never echoed)


@pytest.mark.invariant("SV-5")
def test_a_flow_started_by_another_program_stops_at_once_saying_why_and_asks_nothing(on_server):
    """F2: the server has cards; the flow needs a secret; it is started with its input from a pipe that even holds
    the key: exit 1 with the message, no prompt, the flow does not run."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)

    result = by_another_program(env, "run", needs_a_secret(env), stdin=KEY + "\n")

    assert result.returncode == 1, result
    assert NO_KEYBOARD in result.stderr, result.stderr
    assert PROMPT not in result.stdout + result.stderr
    assert got(env) is None and runs(env) == 0


@pytest.mark.invariant("SV-7")
def test_a_flow_started_by_hand_gets_a_key_its_card_takes_from_the_card_it_uses(on_server):
    """F1 through a card's uses (CR-3 on the server): DEFAULT has no row token and uses UAT; a flow started on a
    terminal that reads DEFAULT.token gets UAT's value, once the key is typed."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    path = write_flow(env, {"use": python(
        'import json\njson.dump(str(secret("DEFAULT.token")), open("got.json", "w", encoding="utf-8"))')}, name="uses")

    terminal = Terminal(env, "run", path)
    code = terminal.type_when_asked([KEY])

    assert code == 0, terminal.screen
    assert got(env) == TOKEN


@pytest.mark.invariant("SV-4")
@pytest.mark.invariant("SV-5")
def test_a_flow_started_by_another_program_that_builds_a_secrets_name_stops_saying_the_server_is_locked(on_server):
    """The server has cards; a flow whose Python builds the name of the secret it reads while it runs (so nothing sees
    before it starts that it needs the key, and nothing asks), started by another program: it stops with "the server
    is locked: the PC has not given the key yet", and gets no value."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    path = write_flow(env, {"use": python('import json\nvalue = ctx.home.get_secret("UAT." + "token")\n'
                                          'json.dump(str(value), open("got.json", "w", encoding="utf-8"))')},
                      name="built")

    result = by_another_program(env, "run", path)

    assert result.returncode == 1, result
    assert credentials.LOCKED in result.stdout + result.stderr, result
    assert PROMPT not in result.stdout + result.stderr and NO_KEYBOARD not in result.stderr, result
    assert got(env) is None


@pytest.mark.invariant("SV-5")
@pytest.mark.invariant("SV-6")
def test_a_flow_started_by_hand_with_a_damaged_cards_file_stops_once_the_key_is_typed_saying_so(on_server):
    """F1 with cards.sealed changed since Taskloom wrote it: the key is asked once (a damaged file is not a wrong
    key, so it is not asked again); the flow stops with exit 1, its last line saying the file is damaged, naming it;
    it does not run."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    path = env.home / "cards.sealed"
    data = bytearray(path.read_bytes())
    data[80] ^= 0xFF
    path.write_bytes(bytes(data))
    damaged = (f"{path} is damaged or was changed since Taskloom wrote it: it is not used (Start over, in Send to "
               "server… on the PC, replaces it)")

    terminal = Terminal(env, "run", needs_a_secret(env))
    code = terminal.type_when_asked([KEY])

    assert code == 1 and terminal.prompts() == 1, terminal.screen
    assert terminal.screen.splitlines()[-1] in (damaged, f"error: {damaged}"), terminal.screen
    assert got(env) is None and runs(env) == 0


@pytest.mark.invariant("SV-5")
def test_a_flow_started_by_hand_with_notify_asks_for_the_key_its_notice_email_needs_and_sends_it(on_server, smtp):
    """F1 for the notice email: a flow that uses no secret, started on a terminal with --notify, its notice sent
    through a connection whose sender is a secret: the key is asked once; with it the flow runs and the notice goes
    out from the sender the cards give."""
    env = on_server
    connections = env.home / "connections.yaml"
    connections.write_text(connections.read_text(encoding="utf-8").replace(
        "sender: taskloom@example.com", "sender: secret:MAIL.sender"), encoding="utf-8")
    (env.home / "settings.yaml").write_text(json.dumps(
        {"notify_email": "ops@example.com", "smtp_connection": "mailer", "notify_on": ["success"]}), encoding="utf-8")
    mail = {"MAIL": {"uses": None, "rows": {"sender": None}, "values": {"sender": "robot@example.com"}}}
    cardfile.write(env.home, {**CARDS, **mail}, KEY)

    terminal = Terminal(env, "run", needs_nothing(env), "--notify")
    code = terminal.type_when_asked([KEY])

    assert code == 0 and terminal.prompts() == 1, terminal.screen
    assert (env.root / "ran.txt").read_text() == "ran"
    assert [message["From"] for message in smtp.messages] == ["robot@example.com"], terminal.screen


@pytest.mark.invariant("SV-5")
@pytest.mark.invariant("SV-6")
def test_three_wrong_keys_stop_the_flow_with_wrong_key_and_an_empty_one_counts_as_a_wrong_try(on_server):
    """F3 (and C3 at the prompt): a wrong key, an empty one and the key in other case: each answered "wrong key";
    after the third it stops with exit 1 and "wrong key", asks no fourth time; the flow does not run and the file is
    as it was. Each time it asks, the screen shows, line by line, the prompt alone the first time, then "wrong key"
    and the prompt again; its last line is "wrong key"."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    before = (env.home / "cards.sealed").read_bytes()

    terminal = Terminal(env, "run", needs_a_secret(env))
    code = terminal.type_when_asked(["not the key", "", KEY.upper()])

    assert code == 1, terminal.screen
    assert terminal.prompts() == 3, terminal.screen
    assert terminal.screen.count("wrong key") >= 3, terminal.screen
    assert [screen.splitlines() for screen in terminal.asked] == [
        [PROMPT], [PROMPT, "wrong key", PROMPT], [PROMPT, "wrong key", PROMPT, "wrong key", PROMPT]], terminal.asked
    assert terminal.screen.splitlines()[-1] in ("wrong key", "error: wrong key"), terminal.screen
    assert got(env) is None and runs(env) == 0
    assert (env.home / "cards.sealed").read_bytes() == before


@pytest.mark.invariant("SV-5")
def test_after_each_wrong_key_the_terminal_shows_wrong_key_before_it_asks_again(on_server):
    """F3 in the order you see it: when the key is asked again, "wrong key" is already on the screen below the prompt
    before; after the third wrong try it stops with "wrong key" and asks no fourth time. What the program writes to
    the terminal itself and what it prints reach the screen in an order of their own unless it keeps them in order,
    so a wrong one shows only now and then (most often after a first try answered at once: an empty one): the flow is
    started 10 times, each with two chances to show it."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    path = needs_a_secret(env)

    for start in range(1, 11):
        terminal = Terminal(env, "run", path)
        code = terminal.type_when_asked(["", "not the key", ""])

        for tries, screen in enumerate(terminal.asked[1:], 1):  # (the screen as the key is asked again)
            assert "wrong key" in screen.split(PROMPT)[tries], \
                f"start {start}: no 'wrong key' after try {tries} when the key was asked again; the screen:\n{screen}"
        assert code == 1 and terminal.prompts() == 3, terminal.screen
        assert "wrong key" in terminal.screen.split(PROMPT)[3], terminal.screen


@pytest.mark.invariant("SV-5")
def test_a_flow_that_needs_no_secret_asks_nothing_on_a_terminal_or_from_another_program(on_server):
    """F4: the server has cards; a flow that uses none runs without asking, on a terminal and from a pipe."""
    env = on_server
    cardfile.write(env.home, CARDS, KEY)
    path = needs_nothing(env)

    piped = by_another_program(env, "run", path)
    assert piped.returncode == 0, piped
    assert PROMPT not in piped.stdout + piped.stderr and NO_KEYBOARD not in piped.stderr
    (env.root / "ran.txt").unlink()

    terminal = Terminal(env, "run", path)
    code = terminal.type_when_asked([])

    assert code == 0 and terminal.prompts() == 0, terminal.screen
    assert (env.root / "ran.txt").read_text() == "ran"


@pytest.mark.invariant("SV-5")
def test_with_no_cards_on_the_server_a_flow_started_by_hand_asks_nothing_and_stops_naming_the_secret(on_server):
    """A6 (no file yet): a flow that needs UAT.token, started on a terminal, asks nothing; as for any secret not
    there (CR-8), it stops before its first block naming it; the server is not locked."""
    env = on_server

    terminal = Terminal(env, "run", needs_a_secret(env))
    code = terminal.type_when_asked([])

    assert code == 2, terminal.screen
    assert terminal.prompts() == 0 and "UAT" in terminal.screen and "locked" not in terminal.screen, terminal.screen
    assert "Traceback" not in terminal.screen, terminal.screen
    assert got(env) is None and runs(env) == 0


@pytest.mark.invariant("SV-1")
@pytest.mark.invariant("SV-12")
def test_old_plain_files_on_a_server_are_not_read_and_a_flow_started_by_hand_says_to_delete_them(env, on_server,
                                                                                               credential_store):
    """I1: the server has a secrets.yaml, a credentials.yaml listing UAT.token, and a credential store holding it.
    Without cards.sealed a flow that needs UAT.token finds no value (none of theirs is used); with cards.sealed it
    gets the value from there. Each time it says, for each old file, that it is no longer read and should be deleted;
    the files are left as they were. On a PC (where credentials.yaml is the list of cards) nothing says so."""
    env.env["PYTHON_KEYRING_BACKEND"] = TEST_STORE
    write_cards(env, {"UAT": {"rows": {"token": None}}})
    plant(credential_store, {"UAT.token": "from-the-Store-61"})
    (env.home / "secrets.yaml").write_text("UAT.token: from-secrets-Yaml-61\n", encoding="utf-8")
    (env.home / "secrets.yaml").chmod(0o600)
    files = {p: p.read_bytes() for p in env.home.iterdir()}
    store = entries(credential_store)
    said = [old_file(env.home.resolve() / name) for name in ("secrets.yaml", "credentials.yaml")]
    path = needs_a_secret(env)

    without = by_another_program(env, "run", path)

    assert without.returncode == 2, without
    for line in said:
        assert line in without.stderr.splitlines(), without.stderr
    assert got(env) is None
    assert "from-the-Store-61" not in without.stdout + without.stderr
    assert "from-secrets-Yaml-61" not in without.stdout + without.stderr

    cardfile.write(env.home, CARDS, KEY)
    terminal = Terminal(env, "run", path)
    code = terminal.type_when_asked([KEY])

    assert code == 0, terminal.screen
    assert got(env) == TOKEN
    for line in said:
        assert line in terminal.screen.splitlines(), terminal.screen
    assert {p: p.read_bytes() for p in files} == files and entries(credential_store) == store

    env.env["TEST_ON_A_PC"] = "1"
    on_a_pc = taskloom(env, "secret", "list")
    assert "is from an older Taskloom" not in on_a_pc.stdout + on_a_pc.stderr, on_a_pc


@pytest.mark.invariant("SV-12")
def test_the_servers_scheduler_log_says_an_old_plain_file_is_there_and_should_be_deleted(env, on_server):
    """I1: `taskloom scheduler --headless` on the server, its output going to scheduler.log as when the PC starts it:
    the log says, for secrets.yaml and credentials.yaml, that each is no longer read and should be deleted."""
    write_cards(env, {"UAT": {"rows": {"token": None}}})
    (env.home / "secrets.yaml").write_text("UAT.token: from-secrets-Yaml-62\n", encoding="utf-8")
    (env.home / "secrets.yaml").chmod(0o600)
    said = [old_file(env.home.resolve() / name) for name in ("secrets.yaml", "credentials.yaml")]
    log = env.root / "scheduler.log"

    with open(log, "ab") as out:
        service = subprocess.Popen([sys.executable, "-m", "taskloom.cli", "scheduler", "--headless"], env=env.env,
                                   cwd=env.root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                   start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        while not all(line in log.read_text(encoding="utf-8").splitlines() for line in said):
            if service.poll() is not None or time.monotonic() > deadline:
                break
            time.sleep(0.2)
    finally:
        service.terminate()
        try:
            service.wait(30)
        except subprocess.TimeoutExpired:
            service.kill()
            service.wait()

    text = log.read_text(encoding="utf-8")
    for line in said:
        assert line in text.splitlines(), text
    assert "from-secrets-Yaml-62" not in text


@pytest.mark.invariant("SV-1")
@pytest.mark.parametrize("args, stdin", [(("set", "UAT.password", "--stdin"), "Srv-Pass-63\n"),
                                         (("set", "OPS.token", "--stdin"), "Srv-Pass-63\n"),
                                         (("list",), None),
                                         (("delete", "UAT.password"), None)],
                         ids=["set a listed key", "set a new card", "list", "delete"])
def test_on_a_server_secret_set_list_and_delete_are_refused_saying_the_cards_come_from_the_pc(env, on_server,
                                                                                            credential_store, args,
                                                                                            stdin):
    """On a server the cards come only from the PC: set, list and delete exit 1 with the message, print no name or
    value, and write nothing: no secrets.yaml, the list file and the credential store (there is one) as they were."""
    env.env["PYTHON_KEYRING_BACKEND"] = TEST_STORE
    write_cards(env, {"UAT": {"rows": {"password": None}}})
    plant(credential_store, {"UAT.password": "Uat-Pass-63"})
    files = {p: p.read_bytes() for p in env.home.iterdir() if p.is_file()}
    store = entries(credential_store)

    result = taskloom(env, "secret", *args, stdin=stdin)

    assert result.returncode == 1, result
    assert SERVER_ONLY in result.stderr, result.stderr
    assert result.stdout == "" and "Traceback" not in result.stderr
    assert {p: p.read_bytes() for p in env.home.iterdir() if p.is_file()} == files
    assert entries(credential_store) == store
