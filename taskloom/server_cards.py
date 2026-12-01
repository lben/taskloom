"""The PC's calls to Taskloom on a server about its cards (stage 6): each runs `env TASKLOOM_HOME=<home> <command>
<sub-command>` there over SSH with one JSON object on its standard input (the key and the cards go only so, never in
an argument) and reads the one JSON line it answers. `command` and `home`: the connection's keeper entry, else the
Settings defaults."""

from __future__ import annotations

import json

from . import ssh


class Refused(RuntimeError):
    """The server refused (its message), or did not answer; `why`: its reason (e.g. wrong-key)."""

    def __init__(self, why: str, message: str):
        super().__init__(message)
        self.why = why


def status(session, command: str, home: str) -> dict:
    """{"ok": true, "file": whether the server has cards, "scheduler": "none" | "locked" | "unlocked"}."""
    return _call(session, command, home, "secret status", {})


def unlock(session, command: str, home: str, key: str) -> dict:
    """The server's scheduler given `key`: {"ok": true, "scheduler": "unlocked" | "none" (none runs: the key fits)}."""
    return _call(session, command, home, "scheduler unlock", {"key": key})


def send(session, command: str, home: str, key: str, cards: dict) -> dict:
    """`cards` ({CARD: {"uses", "rows", "values"}}) merged into the server's file opened with `key`, or a new file
    sealed with it when there is none: {"ok": true, "added": [..], "replaced": [..], "left_alone": [..], "scheduler"}."""
    return _call(session, command, home, "secret receive", {"key": key, "cards": cards})


def change_key(session, command: str, home: str, key: str, new_key: str) -> dict:
    """The server's file, opened with `key`, sealed again with `new_key` (SV-11): {"ok": true, "scheduler"}."""
    return _call(session, command, home, "secret change-key", {"key": key, "new_key": new_key})


def start_over(session, command: str, home: str, new_key: str, cards: dict) -> dict:
    """The server's file replaced, unopened, by `cards` sealed with `new_key`: {"ok": true, "scheduler"}."""
    return _call(session, command, home, "secret start-over", {"new_key": new_key, "cards": cards})


def _call(session, command: str, home: str, words: str, given: dict) -> dict:
    # (UTF-8 both ways, whatever the PC's locale: a key or value in any alphabet arrives as typed)
    code, out, err = session.run(f"env TASKLOOM_HOME={ssh.remote_path(home)} {command} {words}",
                                 input=json.dumps(given).encode("utf-8"))
    try:
        reply = json.loads(out.strip().splitlines()[-1])
    except (IndexError, ValueError):
        reply = None
    if not isinstance(reply, dict):
        said = err.strip().splitlines()
        raise Refused("no-answer", f"Taskloom on the server did not answer ({said[-1] if said else f'exit code {code}'})")
    if reply.get("ok") is not True:
        raise Refused(str(reply.get("why")), str(reply.get("message")))
    return reply
