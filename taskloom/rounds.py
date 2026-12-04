"""The rounds of a Loop's items, a Splitter's lines and a Merger's each-line runs (stage 7a). For now only the run's
clock, which the tests replace with a fake one."""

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
