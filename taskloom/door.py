"""The unlock door of a server's scheduler service (stage 6): how `taskloom scheduler unlock`, and the commands that
write the cards, give the running scheduler the key. A Unix socket in a folder only its owner can open:
<Taskloom folder>/door/scheduler or, when that path is too long for a socket, /tmp/taskloom-<uid>-<hash>/scheduler.
One JSON line in ({"key": ...}), the scheduler's reply out; one knock at a time. Servers only: never Windows."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import socket
import stat
import threading
from pathlib import Path

LONGEST = 100  # bytes in a socket's path at most (macOS allows 104, Linux 108)
MOST = 64 * 1024  # bytes in a line at most
TIMEOUT = 10  # seconds a knock may take


class DoorError(OSError):
    """Why the door cannot be opened, or knocked on."""


def place(home) -> Path:
    """Where the door's socket is for the Taskloom folder `home`."""
    door = Path(home.root) / "door" / "scheduler"
    if len(os.fsencode(door)) <= LONGEST:
        return door
    digest = hashlib.sha256(os.fsencode(Path(home.root).resolve())).hexdigest()[:16]
    return Path(f"/tmp/taskloom-{os.getuid()}-{digest}/scheduler")


def _own(folder: Path):
    """DoorError unless `folder` is a real folder of this user's that no one else can open (a key goes through it)."""
    found = os.lstat(folder)
    if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid() or found.st_mode & 0o077:
        raise DoorError(f"cannot open the unlock door: {folder} belongs to someone else or others can open it; "
                        "remove it")


def open_door(home, on_key) -> callable:
    """The door open for the scheduler service holding the folder's lock: each knock's key goes to on_key(key), whose
    reply (a dict) is the answer. A socket file there is a stale one (the lock is this service's): it is replaced.
    Returns the function that closes it. DoorError (an OSError) when it cannot be opened."""
    path = place(home)
    listening = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        with contextlib.suppress(FileExistsError):
            path.parent.mkdir(mode=0o700)
        _own(path.parent)
        path.unlink(missing_ok=True)
        listening.bind(str(path))
        listening.listen()
    except OSError as e:
        listening.close()
        raise e if isinstance(e, DoorError) else DoorError(f"cannot open the unlock door: {e}") from None
    listening.settimeout(1)  # (it looks whether it is closed every second)
    closed = threading.Event()

    def serve():
        while not closed.is_set():
            try:
                connection, _ = listening.accept()
            except OSError:  # (no knock this second, or closed)
                continue
            with connection:
                with contextlib.suppress(Exception):  # (the knock gets no answer; the door stays open)
                    connection.settimeout(TIMEOUT)
                    connection.sendall(json.dumps(_answer(_line(connection), on_key)).encode() + b"\n")

    threading.Thread(target=serve, daemon=True).start()

    def close():
        closed.set()
        listening.close()
        with contextlib.suppress(OSError):
            path.unlink()

    return close


def _answer(line: bytes, on_key) -> dict:
    try:
        key = json.loads(line).get("key")
    except (ValueError, AttributeError):
        key = None
    if not isinstance(key, str):
        return {"ok": False, "why": "bad-input", "message": 'the unlock door takes one line: {"key": ...}'}
    return on_key(key)


def _line(connection) -> bytes:
    """One line; empty if it is longer than MOST bytes."""
    data = b""
    while b"\n" not in data and len(data) <= MOST:
        part = connection.recv(MOST)
        if not part:
            break
        data += part
    line = data.partition(b"\n")[0]
    return line if len(line) <= MOST else b""


def knock(home, key: str) -> dict | None:
    """The reply of the scheduler service listening at the door of the Taskloom folder `home`, given `key`; None when
    none listens. DoorError when the door's folder is not this user's alone (the key is not sent), or no answer came."""
    path = place(home)
    try:
        _own(path.parent)
    except FileNotFoundError:
        return None
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as door:
        door.settimeout(TIMEOUT)
        try:
            door.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):  # (no scheduler, or one that died)
            return None
        try:
            door.sendall(json.dumps({"key": key}).encode() + b"\n")
            reply = json.loads(_line(door))
        except (OSError, ValueError) as e:
            raise DoorError(f"the scheduler did not answer at its unlock door ({e or type(e).__name__})") from None
    return reply if isinstance(reply, dict) else None
