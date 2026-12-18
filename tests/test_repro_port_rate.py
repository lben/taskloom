"""Throwaway: how often the system gives a port just let go to the next server that asks for any free port."""
import socket
import sys
from collections import Counter
from pathlib import Path


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def server(reuse):
    s = socket.socket()
    if reuse:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 0))
    s.listen()
    port = s.getsockname()[1]
    s.close()
    return port


def test_rate():
    if sys.platform == "linux":
        print("\nrange", Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split())
    for reuse in (True, False):
        tries, next_one, within_20, seen, recent = 400_000, 0, 0, Counter(), []
        for n in range(tries):
            port = server(reuse)
            next_one += recent[-1:] == [port]
            within_20 += port in recent
            seen[port] += 1
            recent = (recent + [free_port()])[-20:]
        print(f"reuse={reuse}: {tries} servers: {next_one} got the port let go just before, {within_20} one of the last 20; "
              f"{len(seen)} different ports {min(seen)}-{max(seen)}, {sum(p % 2 for p in seen)} odd, "
              f"most often {seen.most_common(3)}")
