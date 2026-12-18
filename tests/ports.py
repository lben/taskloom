"""Ports of this computer for tests of a server that is down."""


def closed_port() -> int:
    """A port nothing listens on: 9 (discard), below those the system gives to servers that ask for any free port
    (32768 and up on Linux, 49152 and up on Windows and macOS). One of those, asked for and let go, could be given to a
    server of another test: CI's mutation testing runs several pytest at once on one machine, so this test reached that
    server, and that server saw a client that was not its test's. (Kept without listening, it would refuse nobody on
    macOS: a connection to it gets no answer.)"""
    from tests.portlog import note
    return note("closed", 9)
