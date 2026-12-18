"""Throwaway: reliable-io's tests that need a port nobody listens on, and those that count what reaches a server, run
8 at a time on Linux with only 200 ports to give out, for MINUTES; what failed, and who was given its port."""
import itertools
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

MINUTES, AT_ONCE, PORTS = 9, 8, "40000 40199"
REPO = Path(__file__).resolve().parents[1]
LINES = ["tests/test_paths_database.py -k unreachable-server",
         "tests/test_run_query_cancel.py -k logging_in_the_login_limit",
         "tests/test_reliable_io_errors_mutants.py -k 'redirected_to_a_server_that_is_down or that_is_down_is_told'",
         "tests/test_api_request.py -k nobody_listens",
         "tests/test_outcomes_blocks.py -k o4_a_post_whose_connection_was_refused",
         "tests/test_outcomes_blocks.py -k 'o4_a_post_whose_connection_was_refused or o6_'",
         "tests/test_paths_reports_email.py -k unreachable_mail_server"]


def test_reproduction(tmp_path):
    if sys.platform != "linux":
        pytest.skip("the range of ports is narrowed on Linux")
    log = tmp_path / "ports"
    log.touch()
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "TASKLOOM_LEDGER", "PYTEST_CURRENT_TEST")}
    env["PORT_LOG"] = str(log)

    number = itertools.count()

    def one(line):
        started, its = time.time(), str(next(number))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            done = subprocess.run([sys.executable, "-m", "pytest", "-q", *shlex.split(line)], cwd=REPO,
                                  env={**env, "TMPDIR": tmp, "RUN_ID": its}, capture_output=True, text=True)
        return line, done.returncode, started, time.time(), done.stdout + done.stderr

    for line in LINES:  # each passes alone (and H2's driver is downloaded once)
        _, code, *_, out = one(line)
        assert code == 0, out[-4000:]
    old = Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()
    subprocess.run(["sudo", "sysctl", "-w", f"net.ipv4.ip_local_port_range={PORTS}"], check=True)
    ends, results, lines, lock = time.monotonic() + 60 * MINUTES, [], itertools.cycle(LINES), threading.Lock()

    def work():
        while time.monotonic() < ends:
            with lock:
                line = next(lines)
            result = one(line)
            with lock:
                results.append(result)

    workers = [threading.Thread(target=work) for _ in range(AT_ONCE)]
    [w.start() for w in workers]
    [w.join() for w in workers]
    subprocess.run(["sudo", "sysctl", "-w", f"net.ipv4.ip_local_port_range={' '.join(old)}"], check=True)

    given = [line.split(" ", 4) for line in log.read_text().splitlines()]
    failed = [r for r in results if r[1] != 0]
    print(f"\n{len(results)} runs, {len(failed)} failed")
    for line, count in sorted(Counter(r[0] for r in results).items()):
        print(f"  {sum(1 for r in failed if r[0] == line)} of {count} failed: {line}")
    for line, code, started, ended, out in failed:
        print(f"\n=== {line} (exit {code}, {started:.3f} to {ended:.3f})")
        told = [row for row in out.splitlines() if row.startswith(("E ", "FAILED", "ERROR"))]
        print("\n".join(row[:1500] for row in told[:14]))
        for port in sorted(set(re.findall(r"\b40[01]\d\d\b", "\n".join(told)))):
            for when, kind, its, pid, test in given:
                if its == port and started - 40 < float(when) < ended:
                    print(f"    port {port} at {float(when):.3f} given as {kind} to run {pid}: {test}")
    assert not failed
