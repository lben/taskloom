"""A fake run clock for the engine's tests (run_flow(..., clock=FakeClock())): its time stands still but for its waits.
A wait returns at once (True if its event is set) and moves the clock to the wait's end if that is later, so waits
that overlap never add up (two items each waiting a minute from the same moment move it by one minute). What the
blocks do takes no time on it, so a test decides every time a run sees: a block that "takes" 10 minutes calls
ctx.wait(600). wall() is the real time plus the time skipped.

current() is the clock made last, for a test block that notes when it ran by the run's clock."""

import datetime as dt
import threading
import time

from taskloom.rounds import Clock

_current: "FakeClock | None" = None


def current() -> "FakeClock | None":
    return _current


def reset():
    """No fake clock is current (a run on the real clock follows)."""
    global _current
    _current = None


class FakeClock(Clock):
    def __init__(self):
        global _current
        self._lock = threading.Lock()
        self._start = time.monotonic()
        self.skipped = 0.0  # seconds the waits moved it on
        self.waits: list[float] = []  # each wait's seconds, as asked for
        _current = self

    def now(self) -> float:
        with self._lock:
            return self._start + self.skipped

    def wall(self) -> dt.datetime:
        with self._lock:
            return dt.datetime.now() + dt.timedelta(seconds=self.skipped)

    def wait(self, event: threading.Event, seconds: float) -> bool:
        with self._lock:
            begun = self.skipped
            self.waits.append(seconds)
        if event.wait(0.001):  # (a short real pause: a loop of waits never spins)
            return True
        with self._lock:
            self.skipped = max(self.skipped, begun + max(0.0, seconds))  # (to its end, if that is later)
        return event.is_set()

    def elapsed(self) -> float:
        """Seconds on this clock since it was made."""
        return self.now() - self._start
