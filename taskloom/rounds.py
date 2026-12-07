"""The rounds of a Loop's items, a Splitter's lines and a Merger's each-line runs (stage 7a): the run's clock, and the
model of a group's items, which says which try starts when. The model is pure: no threads, no I/O, and time only as
the `now` it is given."""

import datetime as dt
import heapq
import math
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


# --- the model of a group's items (stage 7a's design, "The model") ----------------------------------------------------

STOP, GO_ON, TRY_AGAIN = "stop", "go on with the others", "try it again after the others"
WAITING, RUNNING, PAUSED, READY = "waiting", "running", "paused", "ready"
DONE, FAILED, NEVER, STOPPED, GIVEN_UP, NOT_RUN = "done", "failed", "never", "stopped", "given up", "not run"
NEEDS_YOU = "needs you"  # (stage 7b) final: a try that may have done its work, not to be repeated by itself


class Rounds:
    """The items of a group (a Loop's items, a Splitter's lines, a Merger's each-line runs): which try starts when.
    The events that depend on the time take `now`, the run clock's monotonic time in seconds.

    Round 1 gives every item its first try, in item order, at most `at_once` at once (None: no limit). In "try it
    again after the others", once the group is closed and round 1 is over, each next round gives the items that failed
    in the round before another try, in item order (no overtaking), none before its own wait after its own failure is
    over: the set wait, or the wait its server asked for when that is longer. The give-up time is counted from the end
    of round 1: from then on no try again starts, and the items still failing are given up; an item whose server's
    wait would end after the give-up time is given up at once (as round 1 ends, or as it fails after round 1). An item
    whose block's own Retry waits (PAUSED) gives up its place; once that wait is over (READY) it goes on with the same
    try in the next free place, before any new try begins. An item that needs you (NEEDS_YOU) is never tried again,
    given up or stopped."""

    def __init__(self, mode: str, at_once: int | None, tries: int, wait: float, give_up: float):
        self._mode, self._most, self._wait, self._give_up = mode, tries, wait, give_up
        self._cap = math.inf if at_once is None else at_once
        self._state: list[str] = []
        self._tries: list[int] = []
        self._reason: list[str | None] = []
        self._failed_at: list[float] = []
        self._ask: list[float] = []  # the wait each item's server asked for at its last failure (0: none)
        self._next = 0  # the items from here on wait for their first try
        self._live: set[int] = set()  # the items in a try: RUNNING, PAUSED or READY
        self._running: set[int] = set()
        self._again: list[tuple[int, int]] = []  # a heap of (tries, item): the FAILED items to be tried again
        self._closed = self._halted = self._stopping = False  # halted: no item begins its first try any more
        self._round_one_end: float | None = None

    def add(self) -> int:
        """A new item, waiting for its first try (not run, once no item may begin any more)."""
        self._state.append(NOT_RUN if self._halted else WAITING)
        self._tries.append(0)
        self._reason.append(None)
        self._failed_at.append(0.0)
        self._ask.append(0.0)
        if self._halted:
            self._next = len(self._state)
        return len(self._state) - 1

    def close(self) -> None:
        """No more items."""
        self._closed = True

    def start(self, now: float) -> list[int]:
        """The items to begin a new try now, set RUNNING with one try more. The items whose block's own Retry wait is
        over take the free places first, going on with their try."""
        self._settle(now)
        if self._stopping:
            return []
        for k in sorted(k for k in self._live if self._state[k] == READY):
            if len(self._running) >= self._cap:
                break
            self._state[k] = RUNNING
            self._running.add(k)
        got = []
        while len(self._running) < self._cap and (k := self._next_try(now)) is not None:
            if self._state[k] == WAITING:
                self._next += 1
            else:
                heapq.heappop(self._again)
            self._state[k] = RUNNING
            self._tries[k] += 1
            self._live.add(k)
            self._running.add(k)
            got.append(k)
        return got

    def _next_try(self, now: float) -> int | None:
        """The item whose new try may begin now: the next first try, in item order; else the head of the next round,
        once round 1 is over, its own wait is over and no item of the round before it is still in its try."""
        if self._next < len(self._state):
            return self._next
        if not self._again or self._round_one_end is None:
            return None
        tries, k = self._again[0]
        if now < self._due(k) or any(self._tries[j] != tries + 1 for j in self._live):
            return None
        return k

    def _due(self, k: int) -> float:
        """When failed item k may be tried again at the earliest: its failure plus the set wait, or plus the wait its
        server asked for when that is longer."""
        return self._failed_at[k] + max(self._wait, self._ask[k])

    def _late(self, k: int) -> bool:
        """Round 1 is over and failed item k's server asked for a wait, longer than the set one, that ends after the
        give-up time."""
        return (self._round_one_end is not None and self._ask[k] > self._wait
                and self._due(k) > self._round_one_end + self._give_up)

    def _give_up_late(self, k: int):
        self._state[k] = GIVEN_UP
        self._reason[k] = f"the server asked to wait {in_words(self._ask[k])}, which falls after the give-up time"

    def _settle(self, now: float):
        """Round 1 ends once the group is closed and every item's first try has ended: the items still failing whose
        server's wait ends after the give-up time (counted from then) are given up at once. Once the give-up time has
        come, the items still failing are given up."""
        if self._round_one_end is None and self._closed and self._next == len(self._state) and not self._live:
            self._round_one_end = now
            for _, k in self._again:
                if self._late(k):
                    self._give_up_late(k)
            self._again = [(t, k) for t, k in self._again if self._state[k] == FAILED]
            heapq.heapify(self._again)
        if self._round_one_end is not None and now >= self._round_one_end + self._give_up:
            for _, k in self._again:
                self._state[k] = GIVEN_UP
            self._again.clear()

    def _halt(self):
        """No item begins its first try any more: those still waiting for it are not run."""
        for k in range(self._next, len(self._state)):
            self._state[k] = NOT_RUN
        self._next = len(self._state)
        self._halted = True

    def _leave(self, k: int):
        self._live.discard(k)
        self._running.discard(k)

    def finish(self, k: int, now: float) -> None:
        self._leave(k)
        self._state[k] = DONE
        self._settle(now)

    def fail(self, k: int, now: float, reason: str | None = None, wait: float = 0.0) -> None:
        """Item k's try failed. With a reason (an error that can never work) it is not tried again, nor after its last
        try; in "stop" and "go on with the others" it is not tried again either, and in "stop" no item begins after
        it. After Stop it is stopped, as nothing waits for a later round then. `wait`: the seconds its server asked to
        wait (0: none); after round 1, an item whose wait so ends after the give-up time is given up at once."""
        self._leave(k)
        if reason is None and self._mode == TRY_AGAIN and self._tries[k] >= self._most:
            reason = f"it had its {self._most} {'try' if self._most == 1 else 'tries'}"
        if reason is not None:
            self._state[k], self._reason[k] = NEVER, reason
        elif self._mode != TRY_AGAIN:
            self._state[k] = FAILED
        elif self._stopping:
            self._state[k] = STOPPED
        else:
            self._state[k], self._failed_at[k], self._ask[k] = FAILED, now, wait
            if self._late(k):
                self._give_up_late(k)
            else:
                heapq.heappush(self._again, (self._tries[k], k))
        if self._mode == STOP:
            self._halt()
        self._settle(now)

    def needs(self, k: int, now: float) -> None:
        """Item k's try may have done its work and is not to be repeated by itself: it needs you, for good. It frees
        its place; in "stop" no item begins after it."""
        self._leave(k)
        self._state[k] = NEEDS_YOU
        if self._mode == STOP:
            self._halt()
        self._settle(now)

    def pause(self, k: int) -> None:
        """Item k's block's own Retry waits: it gives up its place (after Stop, it is stopped)."""
        self._running.discard(k)
        if self._stopping:
            self._live.discard(k)
            self._state[k] = STOPPED
        else:
            self._state[k] = PAUSED

    def resume(self, k: int) -> None:
        """That wait is over: item k takes the next free place (start). Stop may have stopped it meanwhile."""
        if self._state[k] == PAUSED:
            self._state[k] = READY

    def stop(self) -> None:
        """Stop: no try begins any more. The items still waiting for their first try are not run; those waiting for
        their own Retry, a place or a later round are stopped. Running items end through finish or stopped."""
        self._stopping = True
        self._halt()
        for k in self._live - self._running:
            self._state[k] = STOPPED
        for _, k in self._again:
            self._state[k] = STOPPED
        self._live &= self._running
        self._again.clear()

    def stopped(self, k: int) -> None:
        """Item k's try was ended by Stop: it is stopped, never failed (RL-8)."""
        self._leave(k)
        self._state[k] = STOPPED

    def due(self) -> float | None:
        """When no item is in a try: the time at which the next round's head may begin (its wait over), or the
        give-up time if that comes first. None when nothing waits for a time."""
        if not self._again or self._round_one_end is None:
            return None
        _, k = self._again[0]
        return min(self._due(k), self._round_one_end + self._give_up)

    def over(self) -> bool:
        """The group is closed and every item has ended."""
        return self._closed and self._next == len(self._state) and not self._live and not self._again

    def state(self, k: int) -> str:
        return self._state[k]

    def tries(self, k: int) -> int:
        return self._tries[k]

    def reason(self, k: int) -> str | None:
        """Why item k is not tried again (NEVER), as given to fail or "it had its 3 tries"; or why it was given up before
        the give-up time (its server's wait falls after it). None for an item given up at the give-up time."""
        return self._reason[k]

    def next_try_at(self, k: int) -> float | None:
        """When item k, failed, may be tried again at the earliest; None if it is not waiting for that."""
        if self._state[k] == FAILED and self._mode == TRY_AGAIN:
            return self._due(k)
        return None

    def running(self) -> list[int]:
        return sorted(self._running)


def in_words(seconds: float) -> str:
    """A time as Properties and the Log say it: whole hours, else whole minutes, else seconds."""
    if seconds % 3600 == 0:
        count, unit = seconds / 3600, "hour"
    elif seconds % 60 == 0:
        count, unit = seconds / 60, "minute"
    else:
        count, unit = seconds, "second"
    digits = f"{count:f}".rstrip("0").rstrip(".")  # plain digits, never an exponent: 1234567, not 1.23457e+06
    return f"{digits} {unit}{'' if count == 1 else 's'}"


def worst_case(tries: int, give_up: float, unit: str) -> str:
    """The one sentence Properties shows in "try it again after the others" (RL-7): the most tries per `unit` ("item"
    or "line") and how long after round 1 tries again may start. The wait is not part of it: it never makes a group
    longer than the give-up time."""
    if tries == 1:
        return f"1 try per {unit}."
    return f"Up to {tries} tries per {unit}; tries again for at most {in_words(give_up)} after the first round."
