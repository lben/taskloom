"""The PC's side of credentials on a server, as it runs on a Windows PC (docs/promises/server-credentials.yaml SV-2,
SV-7): what the PC's keeper and the Send dialog put on the wire, and how they read the answer. Rows C5, C6 and G6 of
stage 6's combinations table, from the PC.

The tests in test_server_*.py run the real Taskloom on the tests' SSH server, in a POSIX shell, so they skip on
Windows, the PCs' system. Here the tests' SSH server (tests/sshserver.py) answers each command with a stand-in instead
(StandIn below), on every system: it records the command, the environment the PC set for it and the exact bytes it got
on its standard input, and answers with the JSON line the real command gives (taskloom/cli.py, cmd_secret_server; the
keeper's look at the scheduler, taskloom/scheduler.py _remote_state). The PC's credential store is the tests' own,
behaving as Windows' does (case-insensitive names, 1,280 UTF-16 units an entry). Made-up keys and values only.
"""

import asyncio
import json
import os
import time
import unicodedata
from types import SimpleNamespace

import asyncssh
import paramiko
import pytest

import test_paths_scheduler as P
import test_server_send_dialog as S
from sshserver import PASSWORD, SSHTestServer, _Auth
from taskloom import credentials
from taskloom.config import Home
from test_credentials_store import LONG

watch = S.watch  # (the Send dialog's windows, handed to each test's steps)
services_stop_at_the_end = P.services_stop_at_the_end

# The commands the PC runs on a server: each reads one JSON object on its standard input (UTF-8) to its end.
SERVER_COMMANDS = ("secret status", "secret receive", "secret change-key", "secret start-over", "scheduler unlock")
UNLOCKED_BY_PC = ("appserver: its scheduler was locked (runs that need a secret were waiting: locked); this PC gave "
                  "it the key")
KEY = unicodedata.normalize("NFC", "Clé-Ключ-鍵-Schlüssel 42")  # C5: as Windows types it; some not in its code page
LONG_KEY = ("Lang-Schlüssel-𝄞-" * 20)[:200]  # C6: 200 characters, some outside the basic plane


class StandIn:
    """Taskloom on the server, as the PC sees it over SSH. `scheduler`: what `secret status` and the keeper's look
    find there; `received`: the reply of `secret receive`, or (exit code, stdout, stderr) when it gives none;
    `unread`: the commands it answers without reading their standard input."""

    def __init__(self):
        self.ran = []
        self.scheduler = "none"
        self.received = None
        self.unread = ()

    def answer(self, command: str, environment: dict, given) -> tuple[int, str, str]:
        words = next((w for w in SERVER_COMMANDS if command.endswith(" " + w)), None)
        self.ran.append(SimpleNamespace(command=command, environment=environment,
                                        given=given() if words and words not in self.unread else None))
        if words == "secret status":
            return reply({"ok": True, "file": True, "scheduler": self.scheduler})
        if words == "scheduler unlock":
            return reply({"ok": True, "scheduler": "unlocked"})
        if words == "secret receive" and self.received:
            return reply(self.received) if isinstance(self.received, dict) else self.received
        if "scheduler.heartbeat" in command and "kill -0" in command:  # (the keeper's look: running, its heartbeat)
            now = int(time.time())
            return 0, f"up\n{now}{' locked' if self.scheduler == 'locked' else ''}\n{now}\n", ""
        return 127, "", f"sh: the tests' stand-in has no answer for: {command}\n"

    def inputs(self, words: str) -> list:
        """What each `words` command got on its standard input, read as the server reads it: UTF-8, one JSON object."""
        found = []
        for ran in self.ran:
            if ran.command.endswith(" " + words):
                assert ran.given is not None, f"the PC never ended the input of {ran.command!r}"
                found.append(json.loads(ran.given.decode("utf-8")))
        return found


def reply(answer: dict) -> tuple[int, str, str]:
    return 0, json.dumps(answer) + "\n", ""  # (the server's JSON is ASCII, as taskloom/cli.py writes it)


def only_on_standard_input(stand_in: StandIn, secrets: list[str]):
    """SV-2: none of `secrets`, as written or as JSON writes it, in a command the PC ran on the server, in the
    environment it set there, or in the PC's own environment."""
    forms = {form for s in secrets for form in (s, json.dumps(s)[1:-1], json.dumps(s, ensure_ascii=False)[1:-1])}
    for ran in stand_in.ran:
        seen = [ran.command, *(f"{k}={v}" for k, v in ran.environment.items())]
        assert not [f for f in forms if any(f in text for text in seen)], f"a key or value in {seen}"
    assert not [f for f in forms if any(f in v for v in os.environ.values())], "a key or value in the PC's environment"


class OneCommandPerConnection(SSHTestServer):
    """The tests' SSH server answering with the stand-in, but like some servers it refuses a second command on the
    same connection (the PC connects again for it)."""

    def start(self):
        answered = self._answered

        async def one_command(stdin, stdout, stderr):
            channel = stdout.channel
            await answered(SimpleNamespace(command=channel.get_command(), env=channel.get_environment(), stdin=stdin,
                                           stdout=stdout, stderr=stderr, exit=channel.exit))

        class OneSession(_Auth):
            sessions = 0

            def session_requested(self):
                self.sessions += 1
                return one_command if self.sessions == 1 else False

        self._thread.start()

        async def listen():
            return await asyncssh.listen("127.0.0.1", self.port, server_factory=OneSession,
                                         server_host_keys=[self.host_key], encoding=None)

        self._acceptor = asyncio.run_coroutine_threadsafe(listen(), self._loop).result(10)
        return self


def standing_in(env, monkeypatch, server_class):
    """The tests' SSH server, registered as the connection `appserver`, with StandIn answering its commands."""
    monkeypatch.setenv("TEST_CREDENTIAL_STORE_MODE", "case-insensitive,size-limit")  # (the store as Windows' is)
    there = StandIn()
    (env.root / "server").mkdir()
    server = server_class(env.root / "server", answer=there.answer).start()
    env.write("home/connections.yaml", server.connection())
    Home(env.home).set_secret("appserver.password", PASSWORD)
    yield there
    server.stop()


@pytest.fixture
def stand_in(env, monkeypatch):
    yield from standing_in(env, monkeypatch, SSHTestServer)


@pytest.fixture
def stand_in_one_command(env, monkeypatch):
    yield from standing_in(env, monkeypatch, OneCommandPerConnection)


@pytest.mark.invariant("SV-2")
@pytest.mark.parametrize("key", [KEY, LONG_KEY], ids=["non-English letters", "200 characters"])
def test_the_keeper_gives_a_locked_server_the_key_it_keeps_as_utf8_on_standard_input_only(env, stand_in, key):
    """A2 with C5 and C6: the keeper finds the server's scheduler locked and runs `scheduler unlock` there. The key
    this PC keeps arrives exactly, as the server reads it, and nowhere else; the PC reads the answer and says it gave
    the key."""
    credentials.set_server_key("appserver", key)
    P.keeper(env)
    stand_in.scheduler = "locked"
    scheduler, notes = P.service(env, {})

    P.check_servers(scheduler)

    assert [(t, m) for t, m in notes if "appserver" in m] == [("Server unlocked", UNLOCKED_BY_PC)], notes
    assert stand_in.inputs("scheduler unlock") == [{"key": key}]
    only_on_standard_input(stand_in, [key])


@pytest.mark.invariant("SV-2")
def test_the_keeper_gives_the_key_to_a_locked_server_that_allows_one_command_per_connection(env,
                                                                                           stand_in_one_command):
    """A2 on a server that refuses a second command on the same connection: after its look, the keeper connects
    again for `scheduler unlock`, and the key arrives on its standard input, which ends; it says it gave the key."""
    credentials.set_server_key("appserver", KEY)
    P.keeper(env)
    stand_in_one_command.scheduler = "locked"
    scheduler, notes = P.service(env, {})

    P.check_servers(scheduler)

    assert [(t, m) for t, m in notes if "appserver" in m] == [("Server unlocked", UNLOCKED_BY_PC)], notes
    assert stand_in_one_command.inputs("scheduler unlock") == [{"key": KEY}]


G6 = {"Kärtchen": {"uses": None, "rows": {"lang": None, "zeilen": None, "schlüssel": None}}}
G6_VALUES = {"Kärtchen.lang": LONG, "Kärtchen.zeilen": "eins\r\nzwei\ndrei\r",
             "Kärtchen.schlüssel": "Ключ 𝄞 日本語 Ölmühle \"quoted\" 'single' \\back\\slash\ttab"}


@pytest.mark.invariant("SV-7")
@pytest.mark.invariant("SV-2")
def test_send_gives_the_server_values_of_5000_characters_line_breaks_and_other_alphabets_exactly(env, stand_in, win):
    """G6 from the PC: the ticked card's values (5,000 characters, line breaks, letters of other alphabets) and the
    key this PC keeps arrive exactly, as the server reads them, and nowhere else; the dialog shows the server's answer,
    a card only the server has included."""
    credentials.set_server_key("appserver", KEY)
    S.pc_cards(win, G6, G6_VALUES)
    stand_in.received = {"ok": True, "added": ["Kärtchen"], "replaced": [], "left_alone": ["OPS"], "scheduler": "none"}
    result = []

    def steps(dialog):
        assert S.state(dialog) == S.NOT_RUNNING
        assert S.shown_field(dialog, "key") is None
        S.tick_only(dialog, ["Kärtchen"])
        result.append(S.send(win, dialog))

    S.in_send_dialog(win, steps)

    assert S.report(result[0], ["Kärtchen", "OPS", "appserver"]) == {
        "Added": {"Kärtchen"}, "Replaced": set(), "Left alone": {"OPS"}}, result[0]
    assert stand_in.inputs("secret receive") == [{"key": KEY, "cards": S.there(G6, G6_VALUES, ["Kärtchen"])}]
    only_on_standard_input(stand_in, [KEY, *G6_VALUES.values()])


@pytest.mark.invariant("SV-7")
@pytest.mark.parametrize("printed, why", [
    ("starting\nloading\nTaskloom: it cannot start\n", "Taskloom: it cannot start"), ("", "exit code 3")],
    ids=["its last line", "nothing"])
def test_send_to_a_server_whose_taskloom_gives_no_answer_says_sending_failed_why_and_to_send_again(env, stand_in, win,
                                                                                                printed, why):
    """Send, and Taskloom on the server ends (exit code 3) without its reply: the dialog says sending failed, with the
    last line it printed (or its exit code, when it printed nothing), and that its file is whole: send again."""
    credentials.set_server_key("appserver", KEY)
    S.pc_cards(win, G6, G6_VALUES)
    stand_in.received = (3, "", printed)
    told = []

    def steps(dialog):
        assert S.state(dialog) == S.NOT_RUNNING
        S.tick_only(dialog, ["Kärtchen"])
        S.W.press(dialog, "Send")
        told.extend(S.wait_told(win, dialog, "failed"))

    S.in_send_dialog(win, steps)

    assert (f"Sending to appserver failed: Taskloom on the server did not answer ({why}). Its file is as it was, or "
            "has all you sent: send again to be sure.") in told, told


@pytest.mark.invariant("SV-7")
def test_a_taskloom_that_ends_before_the_pc_sends_its_input_is_said_as_its_answer_not_as_a_lost_connection(
        env, stand_in, win, monkeypatch):
    """Send, and Taskloom on the server ends at once without reading its standard input (exit code 1 and an error
    line), and the PC gets to send that input only after the server closed the command, as a busy PC does: the dialog
    says what Taskloom printed, as when the input went first, not that the connection was lost."""
    credentials.set_server_key("appserver", KEY)
    S.pc_cards(win, G6, G6_VALUES)
    stand_in.unread = ("secret receive",)
    stand_in.received = (1, "", "taskloom: error: argument command: invalid choice: 'secret'\n")
    sendall = paramiko.Channel.sendall

    def late(channel, data):
        until = time.monotonic() + 30
        while not channel.closed and time.monotonic() < until:
            time.sleep(0.01)
        return sendall(channel, data)

    told = []

    def steps(dialog):
        S.tick_only(dialog, ["Kärtchen"])
        monkeypatch.setattr(paramiko.Channel, "sendall", late)
        S.W.press(dialog, "Send")
        told.extend(S.wait_told(win, dialog, "failed"))

    S.in_send_dialog(win, steps)

    assert ("Sending to appserver failed: Taskloom on the server did not answer (taskloom: error: argument command: "
            "invalid choice: 'secret'). Its file is as it was, or has all you sent: send again to be sure."
            ) in told, told
