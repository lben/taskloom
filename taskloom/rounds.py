"""The rounds of a Loop's items, a Splitter's lines and a Merger's each-line runs (stage 7a): the run's clock, and the
names of the model of a group's items, not written yet."""

import datetime as dt
import threading
import time


class Clock:
    """The run's clock: now() (monotonic seconds), wall() (local time) and wait(event, seconds), which returns True if
    the event was set."""

    def now(self) -> float:
        return time.monotonic()

    def wall(self) -> dt.datetime:
        return dt.datetime.now()

    def wait(self, event: threading.Event, seconds: float) -> bool:
        return event.wait(max(0.0, seconds))


# --- the model of a group's items (stage 7a's design, "The model"); scaffolding until it is written -----------------

STOP, GO_ON, TRY_AGAIN = "stop", "go on with the others", "try it again after the others"
WAITING, RUNNING, PAUSED, READY = "waiting", "running", "paused", "ready"
DONE, FAILED, NEVER, STOPPED, GIVEN_UP, NOT_RUN = "done", "failed", "never", "stopped", "given up", "not run"


class Rounds:
    """The items of a group (a Loop's items, a Splitter's lines, a Merger's each-line runs): which try starts when.
    Every event takes `now`, the run clock's monotonic time in seconds."""

    def __init__(self, mode: str, at_once: int | None, tries: int = 3, wait: float = 60.0, give_up: float = 3600.0):
        raise NotImplementedError

    def add(self, now: float) -> int:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def start(self, now: float) -> list[int]:
        raise NotImplementedError

    def finish(self, k: int, now: float) -> None:
        raise NotImplementedError

    def fail(self, k: int, now: float, reason: str | None) -> None:
        raise NotImplementedError

    def pause(self, k: int) -> None:
        raise NotImplementedError

    def resume(self, k: int) -> None:
        raise NotImplementedError

    def stop(self, now: float) -> None:
        raise NotImplementedError

    def stopped(self, k: int, now: float) -> None:
        raise NotImplementedError

    def due(self) -> float | None:
        raise NotImplementedError

    def over(self) -> bool:
        raise NotImplementedError

    def state(self, k: int) -> str:
        raise NotImplementedError

    def tries(self, k: int) -> int:
        raise NotImplementedError

    def reason(self, k: int) -> str | None:
        raise NotImplementedError

    def next_try_at(self, k: int) -> float | None:
        raise NotImplementedError

    def round(self) -> int:
        raise NotImplementedError

    def running(self) -> list[int]:
        raise NotImplementedError


def in_words(seconds: float) -> str:
    raise NotImplementedError


def worst_case(tries: int, wait: float, give_up: float, unit: str) -> str:
    raise NotImplementedError
