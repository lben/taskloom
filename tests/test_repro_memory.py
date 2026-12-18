"""Throwaway: the memory test of test_jdbc.py, 4 at once, with other Java options and with the defect it is there for."""
import itertools
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

FIXED = "-Xms{0}m -Xmx{0}m -XX:+AlwaysPreTouch"
VARIANTS = {"today": ("-Xmx256m", ""), "fixed 128": (FIXED.format(128), ""), "fixed 256": (FIXED.format(256), ""),
            "fixed 128, tables kept": (FIXED.format(128), "1"), "today, tables kept": ("-Xmx256m", "1")}
ORDER = ["today", "fixed 128", "today", "fixed 128", "fixed 256", "today", "fixed 128, tables kept", "fixed 128",
         "today", "today, tables kept"]
MINUTES = float(os.environ.get("REPRO_MINUTES", "18"))


def test_memory():
    if sys.platform == "win32":
        pytest.skip("measures memory with the resource module")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "TASKLOOM_LEDGER", "PYTEST_CURRENT_TEST")}
    end, turn, rows = time.monotonic() + MINUTES * 60, itertools.cycle(ORDER), []

    def worker():
        while time.monotonic() < end:
            name = next(turn)
            java, keep = VARIANTS[name]
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                done = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-s", "tests/test_jdbc.py", "-k", "growing"],
                                      env={**env, "TMPDIR": tmp, "REPRO_JAVA": java, "REPRO_KEEP": keep},
                                      capture_output=True, text=True)
            found = [line.split("MEASURED")[1].split() for line in done.stdout.splitlines() if "MEASURED" in line]
            rows.append((name, done.returncode, *([int(x) // 1024 for x in found[0]] if found else [0] * 4),
                         "" if found else done.stdout[-1500:]))

    with ThreadPoolExecutor(4) as pool:
        for job in [pool.submit(worker) for _ in range(4)]:
            job.result()
    print("\nvariant | runs | failed | (small MB, large MB, heap small, heap large) with the ratio, by ratio")
    for name in VARIANTS:
        mine = sorted((r for r in rows if r[0] == name), key=lambda r: r[3] / (r[2] or 1))
        print(f"{name} | {len(mine)} | {sum(1 for r in mine if r[1])} |",
              " ".join(f"({r[2]},{r[3]},{r[4]},{r[5]} {r[3] / (r[2] or 1):.2f})" for r in mine))
        for r in mine:
            if r[6]:
                print(r[6])
