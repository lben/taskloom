"""Throwaway: who was given which port, for tests/test_repro_ports.py."""
import os
import time


def note(kind, port):
    if os.environ.get("PORT_LOG"):
        with open(os.environ["PORT_LOG"], "a") as f:
            f.write(f"{time.time():.3f} {kind} {port} {os.environ['RUN_ID']} {os.environ.get('PYTEST_CURRENT_TEST', '')[:110]}\n")
    return port
