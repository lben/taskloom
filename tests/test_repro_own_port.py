"""Throwaway: the four tests whose server starts later or goes away mid-test, 8 at a time on Linux with 400 ports to give
out, while another program keeps asking for ports and listening on each for a second: with the ports they had
("today": asked for and let go), then with their own."""
import itertools
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, deque
from pathlib import Path

import pytest

MINUTES, AT_ONCE, PORTS, SQUATTED = 7, 8, "40000 40399", 150
REPO = Path(__file__).resolve().parents[1]
LINES = ["tests/test_servers.py -k watchdog_flow_restarts",
         "tests/test_server_send_dialog.py -k what_the_server_refuses_or_fails",
         "tests/test_table_look_send.py -k could_not_connect_is_left_as_it_was",
         "tests/test_outcomes_blocks.py -k o9_stop_remote_process_whose_reconnect_failed"]


def test_the_ports_this_system_gives_out():
    if sys.platform == "win32":
        for what in ("dynamicport", "excludedportrange protocol="):
            print(subprocess.run(f"netsh int ipv4 show {what}{'' if what.endswith('=') else ' '}tcp", shell=True,
                                 capture_output=True, text=True).stdout)
    else:
        print("\nLinux gives out", Path("/proc/sys/net/ipv4/ip_local_port_range").read_text())
    given = []
    for _ in range(3000):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            given.append(s.getsockname()[1])
    print(f"3000 free ports asked for: {min(given)} to {max(given)}")
    assert min(given) >= 32768


@pytest.mark.parametrize("whose", ["today", "own"])
def test_reproduction(whose):
    if sys.platform != "linux":
        pytest.skip("the range of ports is narrowed on Linux")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "TASKLOOM_LEDGER", "PYTEST_CURRENT_TEST")}
    env["REPRO_PORTS"] = whose

    def one(line):
        started = time.time()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            done = subprocess.run([sys.executable, "-m", "pytest", "-q", *shlex.split(line)], cwd=REPO,
                                  env={**env, "TMPDIR": tmp}, capture_output=True, text=True)
        return line, done.returncode, time.time() - started, done.stdout + done.stderr

    for line in LINES:  # each passes alone
        _, code, took, out = one(line)
        assert code == 0 and "1 passed" in out, out[-4000:]
        print(f"\nalone, {took:.0f} s: {line}", end="")
    old = Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()
    subprocess.run(["sudo", "sysctl", "-w", f"net.ipv4.ip_local_port_range={PORTS}"], check=True)
    ends, results, lines, lock = time.monotonic() + 60 * MINUTES, [], itertools.cycle(LINES), threading.Lock()

    def squat():
        listening = deque()
        while time.monotonic() < ends:
            s = socket.socket()
            try:
                s.bind(("127.0.0.1", 0))
                s.listen(4)
                listening.append(s)
            except OSError:
                s.close()
            while len(listening) > SQUATTED:
                listening.popleft().close()
            time.sleep(1 / SQUATTED)
        for s in listening:
            s.close()

    def work():
        while time.monotonic() < ends:
            with lock:
                line = next(lines)
            result = one(line)
            with lock:
                results.append(result)

    workers = [threading.Thread(target=squat), *(threading.Thread(target=work) for _ in range(AT_ONCE))]
    [w.start() for w in workers]
    [w.join() for w in workers]
    subprocess.run(["sudo", "sysctl", "-w", f"net.ipv4.ip_local_port_range={' '.join(old)}"], check=True)

    failed = [r for r in results if r[1] != 0]
    print(f"\n\n##### {whose}: {len(results)} runs, {len(failed)} failed")
    for line, count in sorted(Counter(r[0] for r in results).items()):
        print(f"#####   {sum(1 for r in failed if r[0] == line)} of {count} failed: {line}")
    whys = Counter()
    for line, code, took, out in failed:
        told = [row for row in out.splitlines() if row.startswith(("E  ", "FAILED", "ERROR"))]
        whys[(line, (told or [out[-300:]])[0][:300])] += 1
    for (line, why), count in whys.most_common(25):
        print(f"  {count} x {line}\n      {why}")
