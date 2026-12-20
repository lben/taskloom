"""Ports of this computer for tests of a server that is down, or that goes away."""
import socket

_held = []  # own_port's marks, held until this process ends


def closed_port() -> int:
    """A port nothing listens on: 9 (discard), below those the system gives to servers that ask for any free port
    (32768 and up on Linux, 49152 and up on Windows and macOS). One of those, asked for and let go, could be given to a
    server of another test: CI's mutation testing runs several pytest at once on one machine, so this test reached that
    server, and that server saw a client that was not its test's. (Kept without listening, it would refuse nobody on
    macOS: a connection to it gets no answer.)"""
    return 9


def own_port() -> int:
    """A free port for a server that a test starts later, or stops while the test goes on: nobody else is given it
    meanwhile. It is below those the system gives out, as closed_port's is, and no other test process takes it: each
    takes two ports, and holds the second for as long as it lives, which keeps the first for it."""
    if __import__("os").environ.get("REPRO_PORTS") == "today":  # (throwaway)
        return __import__("sshserver").free_port()
    for port in range(20000, 32768, 2):
        mark = socket.socket()
        try:
            mark.bind(("127.0.0.1", port + 1))
            with socket.socket() as free:
                free.bind(("127.0.0.1", port))
        except OSError:  # (another test process's, or in use)
            mark.close()
            continue
        _held.append(mark)
        return port
    raise RuntimeError("no free port from 20000 to 32767")
