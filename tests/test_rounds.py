"""taskloom/rounds.py, the model of a group's items (stage 7a's design, "The model"), through its public methods with
`now` passed in: tries, waits and the give-up time (rows B1-B8 of stage 7a's combinations), random sequences of
starts, finishes, failures, pauses for a block's own Retry, Stop and time passing (F1), and the worst case Properties
states (M1); docs/promises/reliable-io.yaml RL-3, RL-7, RL-8 and RL-9. The give-up time is counted from the end of
round 1 and limits only the tries again (the maintainer's choice of 2026-12-03). Stage 7b (T1 of its combinations,
docs/promises/outcomes.yaml RL-14 and RL-16): the random sequences also end tries as "needs you" (final), and fail
tries with the wait a server asked for: each item waits its own time, and one whose wait would end after the give-up
time is given up at once (as round 1 ends, or as it fails after round 1)."""

import math

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from taskloom import rounds
from taskloom.rounds import GO_ON, STOP, TRY_AGAIN, Rounds

LIVE = (rounds.RUNNING, rounds.PAUSED, rounds.READY)


def group(n: int, mode: str, at_once: int | None, tries: int = 3, wait: float = 60.0,
          give_up: float = 3600.0) -> Rounds:
    """A group of n items, all known at once (a Loop's)."""
    r = Rounds(mode, at_once, tries=tries, wait=wait, give_up=give_up)
    assert [r.add() for _ in range(n)] == list(range(n))
    r.close()
    return r


def states(r: Rounds, n: int) -> list[str]:
    return [r.state(k) for k in range(n)]


# --- B. Tries, waits and the give-up time (RL-3, RL-7) ---------------------------------------------------------------

@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("mode", [TRY_AGAIN, GO_ON])
def test_b1_with_1_try_a_failed_item_is_not_tried_again_as_with_go_on(mode):
    r = group(2, mode, 2, tries=1, wait=0.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 1.0, None)
    r.finish(1, 2.0)

    assert r.start(2.0) == []
    assert r.start(100_000.0) == []
    assert r.tries(0) == 1
    assert r.state(0) in (rounds.FAILED, rounds.NEVER) and r.state(1) == rounds.DONE
    assert r.over() and r.due() is None


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b2_with_2_tries_each_failed_item_gets_exactly_one_more_try():
    r = group(3, TRY_AGAIN, 3, tries=2, wait=0.0)
    assert r.start(0.0) == [0, 1, 2]
    r.fail(0, 1.0, None)
    r.finish(1, 1.0)
    r.fail(2, 2.0, None)
    assert r.start(2.0) == [0, 2]
    r.fail(0, 3.0, None)
    r.fail(2, 3.0, None)

    assert r.start(3.0) == []
    assert states(r, 3) == [rounds.NEVER, rounds.DONE, rounds.NEVER]
    assert r.reason(0) == r.reason(2) == "it had its 2 tries"
    assert [r.tries(k) for k in range(3)] == [2, 1, 2]
    assert r.over()


@pytest.mark.invariant("RL-3")
def test_b3_with_a_wait_of_0_the_next_round_starts_as_soon_as_the_last_round_ends():
    r = group(2, TRY_AGAIN, 2, wait=0.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 5.0, None)
    assert r.start(5.0) == [], "round 2 started while item 1 still had its first try"
    r.finish(1, 40.0)

    assert r.start(40.0) == [0]
    assert r.tries(0) == 2


@pytest.mark.invariant("RL-3")
def test_b4_a_retry_after_others_that_took_longer_than_the_wait_starts_at_once():
    r = group(2, TRY_AGAIN, 2, wait=60.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 100.0)

    assert r.start(100.0) == [0]


@pytest.mark.invariant("RL-3")
def test_b4_a_retry_after_others_that_were_quicker_waits_only_the_rest_of_its_wait():
    r = group(2, TRY_AGAIN, 2, wait=60.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 30.0)

    assert r.start(30.0) == []
    assert r.next_try_at(0) == 70.0
    assert r.due() == 70.0
    assert r.start(69.5) == []
    assert r.start(70.0) == [0]


@pytest.mark.invariant("RL-3")
def test_b4_the_next_round_keeps_the_items_order_and_a_later_item_does_not_overtake():
    """Item 2 fails first and its wait ends first, but item 0 comes before it: round 2 starts them in that order."""
    r = group(3, TRY_AGAIN, 3, wait=60.0)
    assert r.start(0.0) == [0, 1, 2]
    r.fail(2, 5.0, None)
    r.finish(1, 10.0)
    r.fail(0, 30.0, None)

    assert r.start(65.0) == []
    assert r.due() == 90.0
    assert r.start(90.0) == [0, 2]


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b5_round_3_holds_only_the_item_that_failed_again_and_tries_count_per_item():
    r = group(3, TRY_AGAIN, 3, tries=3, wait=0.0)
    assert r.start(0.0) == [0, 1, 2]
    r.fail(0, 1.0, None)
    r.fail(1, 2.0, None)
    r.finish(2, 3.0)
    assert r.start(3.0) == [0, 1]
    r.fail(0, 4.0, None)
    assert r.start(4.0) == [], "round 3 started while item 1 still had its try of round 2"
    r.finish(1, 5.0)

    assert r.start(5.0) == [0]
    assert [r.tries(k) for k in range(3)] == [3, 2, 1]
    r.finish(0, 6.0)
    assert states(r, 3) == [rounds.DONE] * 3
    assert r.over()


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b6_the_give_up_time_reached_during_a_wait_starts_no_try_and_the_item_is_reported():
    r = group(2, TRY_AGAIN, 2, tries=3, wait=60.0, give_up=30.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 20.0)  # round 1 is over at 20: give up at 50, before item 0's wait ends at 70

    assert r.start(20.0) == []
    assert r.due() == 50.0
    assert r.start(50.0) == []
    assert states(r, 2) == [rounds.GIVEN_UP, rounds.DONE]
    assert r.over() and r.due() is None
    assert r.start(70.0) == []
    assert r.tries(0) == 1


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b6_the_give_up_time_is_counted_from_the_end_of_round_1():
    r = group(2, TRY_AGAIN, 2, tries=3, wait=10.0, give_up=30.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 100.0)  # round 1 is over at 100: give up at 130

    assert r.start(100.0) == [0]
    r.fail(0, 110.0, None)
    assert r.start(120.0) == [0]
    assert r.tries(0) == 3


@pytest.mark.invariant("RL-3")
def test_every_item_gets_its_first_try_however_long_round_1_takes():
    r = group(3, TRY_AGAIN, 1, tries=3, wait=0.0, give_up=1.0)
    assert r.start(0.0) == [0]
    r.fail(0, 10.0, None)
    assert r.start(10.0) == [1]
    r.finish(1, 20.0)
    assert r.start(20.0) == [2]
    r.fail(2, 30.0, None)  # round 1 is over at 30: give up at 31

    assert r.start(30.0) == [0]
    assert r.start(30.5) == []
    assert [r.tries(k) for k in range(3)] == [2, 1, 1]


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("ends", ["fails", "works"])
def test_b7_the_give_up_time_reached_during_a_try_lets_that_try_run_to_its_end_and_none_after_it(ends):
    r = group(2, TRY_AGAIN, 2, tries=3, wait=0.0, give_up=30.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 10.0)  # round 1 is over at 10: give up at 40
    assert r.start(10.0) == [0]

    assert r.start(45.0) == []
    assert r.state(0) == rounds.RUNNING and not r.over()
    if ends == "fails":
        r.fail(0, 50.0, None)
        assert r.start(50.0) == []
        assert r.state(0) == rounds.GIVEN_UP
    else:
        r.finish(0, 50.0)
        assert r.state(0) == rounds.DONE
    assert r.tries(0) == 2
    assert r.over()


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-9")
def test_b7_a_try_paused_for_its_blocks_own_retry_goes_on_after_the_give_up_time_as_the_same_try():
    r = group(2, TRY_AGAIN, 1, tries=3, wait=0.0, give_up=30.0)
    assert r.start(0.0) == [0]
    r.fail(0, 5.0, None)
    assert r.start(5.0) == [1]
    r.finish(1, 10.0)  # round 1 is over at 10: give up at 40
    assert r.start(10.0) == [0]
    r.pause(0)
    assert r.state(0) == rounds.PAUSED
    r.resume(0)

    assert r.start(45.0) == [], "the paused try was started again as a new try"
    assert r.state(0) == rounds.RUNNING and r.tries(0) == 2
    r.finish(0, 50.0)
    assert r.state(0) == rounds.DONE and r.over()


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
def test_b8_the_give_up_time_reached_exactly_as_a_try_ends_starts_no_new_try():
    r = group(2, TRY_AGAIN, 2, tries=3, wait=0.0, give_up=30.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 10.0, None)
    r.finish(1, 10.0)  # round 1 is over at 10: give up at 40
    assert r.start(10.0) == [0]
    r.fail(0, 40.0, None)

    assert r.start(40.0) == []
    assert r.state(0) == rounds.GIVEN_UP and r.tries(0) == 2
    assert r.over()


@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-9")
def test_stop_ends_every_wait_unfinished_items_are_stopped_and_those_never_started_not_run():
    """Five items, 2 at once: item 0 failed and waits for round 2, item 1 waits for its block's own Retry (its place
    went to item 3), items 2 and 3 run, item 4 has not started. Stop."""
    r = group(5, TRY_AGAIN, 2, tries=3, wait=60.0)
    assert r.start(0.0) == [0, 1]
    r.fail(0, 1.0, None)
    assert r.start(1.0) == [2]
    r.pause(1)
    assert r.start(2.0) == [3]

    r.stop()
    assert states(r, 5) == [rounds.STOPPED, rounds.STOPPED, rounds.RUNNING, rounds.RUNNING, rounds.NOT_RUN]
    assert r.start(3.0) == [] and r.start(1000.0) == []
    r.stopped(2)
    r.finish(3, 3.5)
    assert states(r, 5) == [rounds.STOPPED, rounds.STOPPED, rounds.STOPPED, rounds.DONE, rounds.NOT_RUN]
    assert r.over() and r.due() is None


# --- F1. Random sequences: places, rounds, give-up, Stop (RL-3, RL-7, RL-8, RL-9) -----------------------------------

FINAL = (rounds.DONE, rounds.FAILED, rounds.NEVER, rounds.STOPPED, rounds.GIVEN_UP, rounds.NOT_RUN)
EVENTS = ("start", "start", "start", "finish", "fail", "fail for good", "needs you", "pause", "resume", "stop",
          "stopped", "time", "wait over", "give-up time", "add")


@st.composite
def scenarios(draw, modes=(STOP, GO_ON, TRY_AGAIN)):
    """`asks`: the waits servers ask for, in seconds, taken in turn by the tries that fail (0: none asked; none once
    they are used up)."""
    return {"mode": draw(st.sampled_from(modes)), "at_once": draw(st.sampled_from([1, 2, 3, None])),
            "tries": draw(st.integers(1, 4)), "wait": draw(st.sampled_from([0.0, 1.0, 5.0, 60.0])),
            "give_up": draw(st.sampled_from([0.5, 10.0, 60.0, 3600.0])), "first": draw(st.integers(0, 8)),
            "late": draw(st.integers(0, 3)),
            "asks": draw(st.lists(st.sampled_from([0.0, 1.0, 30.0, 90.0, 600.0, 7200.0]), max_size=12)),
            "steps": draw(st.lists(st.tuples(st.sampled_from(EVENTS), st.integers(0, 100),
                                             st.sampled_from([0.0, 0.5, 1.0, 5.0, 30.0, 60.0])), max_size=80))}


# Three at once, eight items, three tries a minute apart: several fail and are tried again in rounds; one waits for its
# block's own Retry while another takes its place; the give-up time comes; then Stop.
EIGHT_ITEMS = {"mode": TRY_AGAIN, "at_once": 3, "tries": 3, "wait": 60.0, "give_up": 600.0, "first": 8, "late": 0,
               "steps": [("start", 0, 0), ("fail", 0, 0), ("start", 0, 0), ("pause", 1, 0), ("start", 0, 0),
                         ("fail", 0, 0), ("finish", 0, 0), ("start", 0, 0), ("resume", 0, 0), ("start", 0, 0),
                         ("finish", 0, 0), ("start", 0, 0), ("fail", 1, 0), ("start", 0, 0), ("finish", 0, 0),
                         ("start", 0, 0), ("finish", 0, 0), ("finish", 0, 0), ("start", 0, 0), ("finish", 0, 0),
                         ("start", 0, 0), ("fail", 0, 0), ("finish", 0, 0), ("start", 0, 0), ("wait over", 0, 0),
                         ("start", 0, 0), ("fail", 0, 0), ("time", 0, 60.0), ("start", 0, 0), ("give-up time", 0, 0),
                         ("start", 0, 0), ("stop", 0, 0), ("stopped", 0, 0), ("start", 0, 0)]}
# Stage 7b. Two items, a wait of 5 s, a give-up time of 60 s: item 0 fails and its server asks for 90 s. Round 1 lasts
# 60 s more, so that wait ends before the give-up time (120 s): item 0 is tried again at 90 s, not before.
ASK_FITS = {"mode": TRY_AGAIN, "at_once": 2, "tries": 3, "wait": 5.0, "give_up": 60.0, "first": 2, "late": 0,
            "asks": [90.0], "steps": [("start", 0, 0), ("fail", 0, 0), ("time", 0, 60.0), ("finish", 0, 0),
                                      ("start", 0, 0), ("wait over", 0, 0), ("start", 0, 0), ("finish", 0, 0)]}
# The same, but round 1 ends at once: the wait would end after the give-up time (60 s), so item 0 is given up then.
ASK_FALLS_AFTER = {**ASK_FITS, "steps": [("start", 0, 0), ("fail", 0, 0), ("finish", 0, 0), ("start", 0, 0)]}
# And the same, but the server asks for 60 s: that wait would end just as the give-up time comes, not after it, so
# item 0 is not given up at once.
ASK_ENDS_AT_THE_GIVE_UP_TIME = {**ASK_FALLS_AFTER, "asks": [60.0]}
# Item 0's second try, after round 1, fails and its server asks for 10 minutes: given up at once.
ASK_AFTER_ROUND_1 = {**ASK_FITS, "asks": [0.0, 600.0],
                     "steps": [("start", 0, 0), ("fail", 0, 0), ("finish", 0, 0), ("wait over", 0, 0),
                               ("start", 0, 0), ("fail", 0, 0)]}
# The server asks for 1 s, the set wait is 60 s: the longer one counts.
SET_WAIT_LONGER = {**ASK_FITS, "wait": 60.0, "give_up": 3600.0, "asks": [1.0],
                   "steps": [("start", 0, 0), ("fail", 0, 0), ("finish", 0, 0), ("start", 0, 0), ("wait over", 0, 0),
                             ("start", 0, 0), ("finish", 0, 0)]}
# Items 0 and 1 fail; item 0's server asks for 10 minutes, item 1 waits the set 5 s: round 2 keeps the items' order,
# so item 1 does not overtake item 0 (stage 7b's design, reading 8).
OWN_WAITS_IN_ORDER = {"mode": TRY_AGAIN, "at_once": 3, "tries": 3, "wait": 5.0, "give_up": 3600.0, "first": 3,
                      "late": 0, "asks": [600.0, 0.0],
                      "steps": [("start", 0, 0), ("fail", 0, 0), ("fail", 0, 0), ("finish", 0, 0), ("start", 0, 0),
                                ("time", 0, 10.0), ("start", 0, 0), ("wait over", 0, 0), ("start", 0, 0)]}
# Item 0's try ends as "needs you": in stop, nothing begins after it; in go on, the others go on; in try it again
# after the others, it gets no new round, and the give-up time and Stop leave it as it is.
NEEDS_IN_STOP = {"mode": STOP, "at_once": 1, "tries": 3, "wait": 0.0, "give_up": 60.0, "first": 3, "late": 0,
                 "asks": [], "steps": [("start", 0, 0), ("needs you", 0, 0), ("start", 0, 0)]}
NEEDS_IN_GO_ON = {**NEEDS_IN_STOP, "mode": GO_ON,
                  "steps": [("start", 0, 0), ("needs you", 0, 0), ("start", 0, 0), ("finish", 0, 0), ("start", 0, 0)]}
NEEDS_IN_TRY_AGAIN = {"mode": TRY_AGAIN, "at_once": 2, "tries": 3, "wait": 0.0, "give_up": 10.0, "first": 3,
                      "late": 0, "asks": [],
                      "steps": [("start", 0, 0), ("needs you", 0, 0), ("start", 0, 0), ("fail", 0, 0),
                                ("finish", 0, 0), ("start", 0, 0), ("give-up time", 0, 0), ("start", 0, 0),
                                ("stop", 0, 0), ("stopped", 0, 0), ("start", 0, 0)]}
RANDOM = settings(max_examples=300, deadline=None, database=None, suppress_health_check=[HealthCheck.too_slow])


class Drive:
    """Drives a Rounds through a scenario as the engine does: it starts what start(now) returns, and ends, pauses and
    resumes only items in the matching state (after Stop, a running item ends only as finished or as stopped by it).
    After each call it checks, for the rows in `rows`, what the promises and stage 7a's design say. Expected results
    come from the scenario and the promises, not from what Rounds says it will do."""

    def __init__(self, scenario: dict, rows: set[str]):
        self.sc, self.rows = scenario, rows
        self.mode, self.limit = scenario["mode"], scenario["tries"]
        self.wait, self.give_up = scenario["wait"], scenario["give_up"]
        self.cap = scenario["at_once"] or math.inf
        self.r = Rounds(self.mode, scenario["at_once"], tries=self.limit, wait=self.wait, give_up=self.give_up)
        self.now, self.n, self.late = 0.0, 0, scenario["late"]
        self.closed = self.stopped = self.failed = False
        self.first_end: dict[int, float] = {}  # item: when its first try ended
        self.last_fail: dict[int, float] = {}  # item: when its last try failed
        self.ask: dict[int, float] = {}  # item: the wait its server asked for at its last failure (0: none)
        self.asks = list(scenario.get("asks", []))  # the asks still to come, in turn
        self.needs_you: dict[int, tuple[str, int]] = {}  # item: what it showed when it came to need you
        for _ in range(scenario["first"]):
            self.add()
        if not self.late:
            self.close()

    # what the checks need ---------------------------------------------------------------------------------------
    def check(self, row: str, ok: bool, why: str):
        if row in self.rows:
            assert ok, f"{row}: {why} (at {self.now} s: {self.shown()})"

    def snap(self) -> list[tuple[str, int]]:
        return [(self.r.state(k), self.r.tries(k)) for k in range(self.n)]

    def shown(self) -> str:
        return ", ".join(f"{k}: {s} after {t}" for k, (s, t) in enumerate(self.snap()))

    def r1_end(self) -> float | None:
        """When round 1 ended: every item known had its first try, and no item can come any more."""
        if self.closed and self.n and len(self.first_end) == self.n:
            return max(self.first_end.values())
        return None

    def give_up_reached(self) -> bool:
        end = self.r1_end()
        return end is not None and self.now >= end + self.give_up

    def own_due(self, k: int) -> float:
        """When item k, failed, may be tried again at the earliest: its failure plus the set wait, or plus the wait
        its server asked for when that is longer (stage 7b). Never, for an item that never failed."""
        return self.last_fail.get(k, math.inf) + max(self.wait, self.ask.get(k, 0.0))

    def ask_past_give_up(self, k: int) -> str | None:
        """RL-16, for item k failed in "try it again after the others": "ask" when the wait its server asked for is
        longer than the set wait and ends after the give-up time (it is given up as round 1 ends, or at once when it
        fails after round 1); "set wait" when a server asked for a wait but the set wait, longer, is what ends after
        the give-up time (the design does not say whether it is given up early then); else None."""
        end, ask = self.r1_end(), self.ask.get(k, 0.0)
        if self.mode != TRY_AGAIN or end is None or not ask or self.own_due(k) <= end + self.give_up:
            return None
        return "ask" if ask > self.wait else "set wait"

    def ask_reason(self, k: int) -> str:
        return f"the server asked to wait {rounds.in_words(self.ask[k])}, which falls after the give-up time"

    def check_wait(self, k: int, ok: bool, why: str):
        """A check of item k's wait: RL-3's, and RL-16's too when its server asked for a wait."""
        self.check("RL-3", ok, why)
        if self.ask.get(k):
            self.check("RL-16", ok, why)

    def side_changes(self, before, after, event: str, own: set[int]):
        """Items the event is not about change only as the design lets them."""
        for k in range(self.n):
            if k in own or before[k] == after[k]:
                continue
            (s0, t0), (s1, t1) = before[k], after[k]
            given_up = (s0, s1) == (rounds.FAILED, rounds.GIVEN_UP) and self.mode == TRY_AGAIN
            ok = t0 == t1 and (
                (event == "start" and (s0, s1) == (rounds.READY, rounds.RUNNING))
                or (given_up and (self.give_up_reached() or self.ask_past_give_up(k)))
                or ((s0, s1) == (rounds.WAITING, rounds.NOT_RUN) and t0 == 0
                    and (self.stopped or (self.mode == STOP and self.failed))))
            for row in ("RL-3", "RL-8", "RL-9"):
                self.check(row, ok, f"{event} changed item {k} from {s0} after {t0} tries to {s1} after {t1}")
            if given_up and self.ask_past_give_up(k) and not self.give_up_reached():
                self.check("RL-16", self.r.reason(k) == self.ask_reason(k),
                           f"item {k} was given up as round 1 ended, saying {self.r.reason(k)!r}")

    def always(self):
        after = self.snap()
        self.check("RL-9", sum(s == rounds.RUNNING for s, _ in after) <= self.cap, "more than N items run at once")
        self.check("RL-7", all(t <= self.limit for _, t in after), "an item had more tries than set")
        if any(s in LIVE for s, _ in after):
            self.check("RL-7", not self.r.over(), "over() while an item is still in its try")
        for k, (s, t) in enumerate(after):
            if s == rounds.FAILED and self.ask_past_give_up(k) == "ask":
                self.check("RL-16", False, f"item {k} still waits for a try again at {self.own_due(k)}, after the "
                                           f"give-up time ({self.r1_end()} + {self.give_up}), as its server asked")
            self.check("RL-14", k not in self.needs_you or (s, t) == self.needs_you[k],
                       f"item {k} needed you, then became {s} after {t} tries")

    # the events ------------------------------------------------------------------------------------------------
    def add(self):
        k = self.r.add()
        late_in_stop = self.mode == STOP and self.failed  # (RL-1: it never starts; it may show as not run at once)
        assert k == self.n and self.r.state(k) in ((rounds.WAITING, rounds.NOT_RUN) if late_in_stop else
                                                   (rounds.WAITING,)), self.r.state(k)
        self.n += 1

    def close(self):
        if self.n and len(self.first_end) == self.n and not self.stopped:
            self.add()  # (the last item comes as the group closes: round 1 ends at a moment with a time)
        self.r.close()
        self.closed = True

    def start(self):
        before = self.snap()
        got = self.r.start(self.now)
        after = self.snap()
        self.check("RL-9", isinstance(got, list) and len(got) == len(set(got)), f"start gave {got}")
        self.check("RL-8", not (self.stopped and got), f"start gave {got} after Stop")
        self.check("RL-3", not (self.mode == STOP and self.failed and got), f"start gave {got} after a failure in stop")
        for k in got:
            (s0, t0), (s1, t1) = before[k], after[k]
            self.check("RL-9", s0 not in LIVE, f"item {k} began a new try while it was {s0}: an item twice at once")
            self.check("RL-9", s1 == rounds.RUNNING and t1 == t0 + 1, f"item {k} began a try but is {s1} after {t1}")
            self.check("RL-7", t1 <= self.limit, f"item {k} began try {t1} of {self.limit}")
            if t0 == 0:
                self.check("RL-3", all(after[j][0] != rounds.WAITING for j in range(k)),
                           f"item {k} began its first try before an earlier item")
            else:
                self.check_try_again(k, t0, after)
        self.side_changes(before, after, "start", set(got))
        if got:
            self.check("RL-9", all(s != rounds.READY for s, _ in after),
                       "a new try took a place before an item whose own Retry wait was over")
        self.check_no_place_wasted(after)
        self.check_not_stuck(after)
        self.always()

    def check_try_again(self, k: int, t0: int, after):
        end = self.r1_end()
        self.check("RL-3", self.mode == TRY_AGAIN, f"item {k} was tried again in {self.mode}")
        self.check("RL-3", end is not None, f"item {k} was tried again before round 1 was over")
        self.check("RL-3", end is None or self.now < end + self.give_up,
                   f"item {k} was tried again at or after the give-up time ({end} + {self.give_up})")
        self.check_wait(k, self.now >= self.own_due(k),
                        f"item {k} was tried again before its wait after its failure at {self.last_fail.get(k)} "
                        f"(asked: {self.ask.get(k)} s) was over")
        for j in range(self.n):
            s, t = after[j]
            self.check("RL-3", s not in LIVE or t == t0 + 1,
                       f"item {k} began round {t0 + 1} while item {j} was {s} in round {t}")
            self.check("RL-3", not (s == rounds.FAILED and (t < t0 or (t == t0 and j < k))),
                       f"item {k} began round {t0 + 1} ahead of item {j}, still failed after {t} tries")

    def check_no_place_wasted(self, after):
        """RL-9: an item waiting for its own Retry or its next round takes no place: with a place free after start,
        nothing that could begin now is left waiting."""
        if self.stopped or (self.mode == STOP and self.failed):
            return
        running = sum(s == rounds.RUNNING for s, _ in after)
        if running >= self.cap:
            return
        self.check("RL-9", all(s not in (rounds.READY, rounds.WAITING) for s, _ in after),
                   "a place was free but an item waiting for one did not take it")
        failed = [(t, j) for j, (s, t) in enumerate(after) if s == rounds.FAILED]
        if self.mode != TRY_AGAIN or not failed or self.r1_end() is None or self.give_up_reached():
            return
        t, head = min(failed)
        if all(not (s in LIVE and u <= t) for s, u in after) and self.now >= self.own_due(head):
            self.check_wait(head, False, f"item {head}'s wait was over and its round's turn had come, yet with a "
                                         f"place free it did not start")

    def check_not_stuck(self, after):
        """RL-7: with nothing in a try and the group not over, it waits for a time: due() is a later time. RL-16: the
        time at which the next round's head may begin (its own wait, as its server asked), or the give-up time if
        that comes first."""
        if self.closed and not any(s in LIVE for s, _ in after) and not self.r.over():
            due = self.r.due()
            self.check("RL-7", due is not None and due > self.now,
                       f"nothing runs, the group is not over, and due() is {due}: it would never end")
            failed = [(t, j) for j, (s, t) in enumerate(after) if s == rounds.FAILED]
            if self.mode == TRY_AGAIN and failed and self.r1_end() is not None and self.ask.get(min(failed)[1]):
                head = min(failed)[1]
                want = min(self.own_due(head), self.r1_end() + self.give_up)
                self.check("RL-16", due == want, f"due() is {due}, not {want}: when item {head}, the next round's "
                                                 f"head, may begin after the wait its server asked for, or the "
                                                 f"give-up time if that comes first")

    def item_event(self, kind: str, k: int, *args, ends: bool = False, **kwargs):
        """`ends`: the event ends item k's try (its first one may end round 1, which the checks need to know)."""
        before = self.snap()
        getattr(self.r, kind)(k, *args, **kwargs)
        after = self.snap()
        if ends:
            self.ended(k, before[k][1])
        self.side_changes(before, after, kind, {k})
        self.always()
        return before[k], after[k]

    def finish(self, k: int):
        (_, t0), (s1, t1) = self.item_event("finish", k, self.now, ends=True)
        self.check("RL-3", (s1, t1) == (rounds.DONE, t0), f"item {k} finished but is {s1} after {t1}")

    def fail(self, k: int, reason: str | None):
        self.failed = True  # (in stop, the items not started may show as not run from this call on)
        ask = (self.asks.pop(0) if self.asks else 0.0) if reason is None else 0.0
        self.last_fail[k], self.ask[k] = self.now, ask
        asked = {"wait": ask} if ask else {}
        (_, t0), (s1, t1) = self.item_event("fail", k, self.now, reason, ends=True, **asked)
        self.check("RL-3", t1 == t0, f"item {k}'s failure changed its tries to {t1}")
        if reason is not None:
            self.check("RL-3", s1 == rounds.NEVER and self.r.reason(k) == reason,
                       f"item {k} failed for good but is {s1} ({self.r.reason(k)})")
        elif self.mode != TRY_AGAIN:
            self.check("RL-3", s1 in (rounds.FAILED, rounds.NEVER), f"item {k} failed in {self.mode} but is {s1}")
        elif t0 >= self.limit:
            self.check("RL-7", s1 == rounds.NEVER and self.r.reason(k) == f"it had its {self.limit} {'try' if self.limit == 1 else 'tries'}",
                       f"item {k} failed its last try but is {s1} ({self.r.reason(k)})")
        elif self.ask_past_give_up(k) == "ask" or (self.ask_past_give_up(k) and s1 == rounds.GIVEN_UP):
            reasons = (self.ask_reason(k), None) if self.give_up_reached() else (self.ask_reason(k),)
            self.check("RL-16", s1 == rounds.GIVEN_UP and self.r.reason(k) in reasons,
                       f"item {k} failed at {self.now} and its server asked to wait {ask} s, after the give-up time "
                       f"({self.r1_end()} + {self.give_up}), but it is {s1} ({self.r.reason(k)!r})")
        else:
            self.check_wait(k, s1 == rounds.FAILED or (s1 == rounds.GIVEN_UP and self.give_up_reached()),
                            f"item {k} failed try {t0} of {self.limit} but is {s1}")
            if s1 == rounds.FAILED:
                self.check_wait(k, self.r.next_try_at(k) == self.own_due(k),
                                f"item {k} failed at {self.now} (asked: {ask} s): its next try at "
                                f"{self.r.next_try_at(k)}, not {self.own_due(k)}")

    def ended(self, k: int, t0: int):
        if t0 == 1:
            self.first_end.setdefault(k, self.now)

    def needs(self, k: int):
        self.failed = True  # (in stop, like a failure: no item begins after it)
        (_, t0), (s1, t1) = self.item_event("needs", k, self.now, ends=True)
        self.check("RL-14", (s1, t1) == (rounds.NEEDS_YOU, t0), f"item {k} needs you but is {s1} after {t1}")
        self.needs_you[k] = (rounds.NEEDS_YOU, t0)

    def pause(self, k: int):
        (_, t0), (s1, t1) = self.item_event("pause", k)
        self.check("RL-9", (s1, t1) == (rounds.PAUSED, t0), f"item {k} paused but is {s1} after {t1}")

    def resume(self, k: int):
        (_, t0), (s1, t1) = self.item_event("resume", k)
        self.check("RL-9", (s1, t1) == (rounds.READY, t0), f"item {k}'s own Retry wait ended but it is {s1}")

    def stopped_item(self, k: int):
        (_, t0), (s1, _) = self.item_event("stopped", k, ends=True)
        self.check("RL-8", s1 == rounds.STOPPED, f"item {k}, ended by Stop, is {s1}")

    def stop(self):
        before = self.snap()
        self.r.stop()
        self.stopped = True
        after = self.snap()
        for k, ((s0, t0), (s1, t1)) in enumerate(zip(before, after)):
            if s0 == rounds.WAITING:
                want = rounds.NOT_RUN
            elif s0 in (rounds.PAUSED, rounds.READY) or (s0 == rounds.FAILED and self.mode == TRY_AGAIN):
                want = rounds.STOPPED
            else:
                want = s0
            self.check("RL-8", (s1, t1) == (want, t0), f"Stop made item {k} {s1} from {s0}, not {want}")
        self.always()

    # the scenario ----------------------------------------------------------------------------------------------
    def items_in(self, *wanted: str) -> list[int]:
        return [k for k in range(self.n) if self.r.state(k) in wanted]

    def step(self, kind: str, pick: int, seconds: float):
        running = self.items_in(rounds.RUNNING)
        if kind == "start":
            self.start()
        elif kind == "time":
            self.now += seconds
        elif kind == "wait over":
            due = self.r.due()
            if due is not None:
                self.now = max(self.now, due)
        elif kind == "give-up time":
            end = self.r1_end()
            if end is not None:
                self.now = max(self.now, end + self.give_up)
        elif kind == "add":
            if not self.closed and not self.stopped:
                self.add()
                self.late -= 1
                if not self.late:
                    self.close()
        elif kind == "stop":
            if not self.stopped:
                self.stop()
        elif kind == "resume":
            paused = self.items_in(rounds.PAUSED)
            if paused:
                self.resume(paused[pick % len(paused)])
        elif running:
            k = running[pick % len(running)]
            if kind == "finish":
                self.finish(k)
            elif self.stopped:
                self.stopped_item(k)
            elif kind == "fail":
                self.fail(k, None)
            elif kind == "fail for good":
                self.fail(k, "the database refused the query as wrong")
            elif kind == "needs you":
                self.needs(k)
            elif kind == "pause":
                self.pause(k)

    def to_the_end(self):
        """Every try from here fails (the worst case), until the group is over: it must end (RL-7)."""
        if not self.closed:
            self.close()
        for _ in range(8 * (self.n + 2) * (self.limit + 2)):
            self.start()
            if self.r.over():
                break
            paused, running = self.items_in(rounds.PAUSED), self.items_in(rounds.RUNNING)
            for k in paused:
                self.resume(k)
            for k in running:
                if self.stopped:
                    self.stopped_item(k)
                else:
                    self.fail(k, None)
            if not paused and not running and not self.items_in(rounds.READY):
                due = self.r.due()  # (nothing in a try, the group not over: it waits for a time)
                if due is None or due <= self.now:
                    break
                self.now = due
        self.check("RL-7", self.r.over(), "the group never ended though every try failed")
        final = self.snap()
        for k, (s, t) in enumerate(final):
            self.check("RL-7", s in FINAL or k in self.needs_you, f"item {k} is {s} at the end")  # (always: needs you)
            self.check("RL-3", t >= 1 or self.stopped or self.mode == STOP,
                       f"item {k} never had its first try")
            self.check("RL-8", s != rounds.STOPPED or self.stopped, f"item {k} is stopped, but Stop was not pressed")
            self.check("RL-3", s != rounds.NOT_RUN or t == 0, f"item {k} is not run after {t} tries")
            self.check("RL-3", s != rounds.GIVEN_UP or self.mode == TRY_AGAIN, f"item {k} was given up in {self.mode}")
            self.check("RL-3", s != rounds.FAILED or self.mode != TRY_AGAIN,
                       f"item {k} still waits for a try again at the end")


def drive(scenario: dict, *rows: str) -> Drive:
    d = Drive(scenario, set(rows))
    for kind, pick, seconds in scenario["steps"]:
        d.step(kind, pick, seconds)
    d.to_the_end()
    return d


@pytest.mark.invariant("RL-9")
@RANDOM
@given(scenario=scenarios())
@example(scenario=EIGHT_ITEMS)
def test_f1_never_more_than_n_at_once_never_one_item_twice_and_waiting_items_take_no_place(scenario):
    drive(scenario, "RL-9")


@pytest.mark.invariant("RL-3")
@pytest.mark.invariant("RL-7")
@RANDOM
@given(scenario=scenarios())
@example(scenario=EIGHT_ITEMS)
@example(scenario=OWN_WAITS_IN_ORDER)
@example(scenario=ASK_ENDS_AT_THE_GIVE_UP_TIME)
def test_f1_rounds_keep_their_order_waits_and_tries_and_the_group_always_ends(scenario):
    drive(scenario, "RL-3", "RL-7")


@pytest.mark.invariant("RL-8")
@RANDOM
@given(scenario=scenarios())
@example(scenario=EIGHT_ITEMS)
def test_f1_after_stop_nothing_starts_or_waits_and_unfinished_items_are_stopped_not_failed(scenario):
    drive(scenario, "RL-8")


# T1 (stage 7b)
@pytest.mark.invariant("RL-14")
@RANDOM
@given(scenario=scenarios())
@example(scenario=NEEDS_IN_STOP)
@example(scenario=NEEDS_IN_GO_ON)
@example(scenario=NEEDS_IN_TRY_AGAIN)
def test_f1_an_item_that_needs_you_is_never_tried_again_given_up_or_stopped_it_stays_needs_you(scenario):
    drive(scenario, "RL-14")


# T1 (stage 7b)
@pytest.mark.invariant("RL-16")
@RANDOM
@given(scenario=scenarios(modes=(TRY_AGAIN,)))
@example(scenario=ASK_FITS)
@example(scenario=ASK_FALLS_AFTER)
@example(scenario=ASK_AFTER_ROUND_1)
@example(scenario=SET_WAIT_LONGER)
@example(scenario=OWN_WAITS_IN_ORDER)
def test_f1_an_item_waits_what_its_server_asks_and_is_given_up_at_once_when_that_ends_after_the_give_up_time(
        scenario):
    drive(scenario, "RL-16")


# --- M1. The worst case in Properties (RL-7) -------------------------------------------------------------------------

def plain(sentence: str) -> str:
    """The sentence without its capital and its full stop."""
    return (sentence[:1].lower() + sentence[1:]).rstrip(".")


@pytest.mark.invariant("RL-7")
def test_m1_with_the_defaults_properties_says_up_to_3_tries_and_1_hour_after_the_first_round():
    assert plain(rounds.worst_case(3, 3600.0, "item")) == (
        "up to 3 tries per item; tries again for at most 1 hour after the first round")


@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("tries, wait, give_up, unit, parts", [
    (3, 0.0, 3600.0, "item", ["up to 3 tries per item", "tries again for at most 1 hour after the first round"]),
    (3, 60.0, 7200.0, "line", ["up to 3 tries per line", "tries again for at most 2 hours after the first round"]),
    (5, 60.0, 5400.0, "item", ["up to 5 tries per item", "tries again for at most 90 minutes after the first round"]),
    (2, 30.0, 45.0, "line", ["up to 2 tries per line", "tries again for at most 45 seconds after the first round"]),
])
def test_m1_the_sentence_follows_the_tries_the_give_up_time_and_the_group(tries, wait, give_up, unit, parts):
    sentence = rounds.worst_case(tries, give_up, unit)
    assert all(part in plain(sentence) for part in parts), sentence
    assert ". " not in sentence.strip(), f"more than one sentence: {sentence}"


@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("unit", ["item", "line"])
def test_m1_with_1_try_the_sentence_has_no_give_up_part(unit):
    sentence = rounds.worst_case(1, 3600.0, unit)
    assert f"1 try per {unit}" in plain(sentence), sentence
    assert "1 hour" not in sentence and "after the first round" not in sentence, sentence


@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("seconds, words", [(3600.0, "1 hour"), (7200.0, "2 hours"), (60.0, "1 minute"),
                                            (5400.0, "90 minutes"), (1.0, "1 second"), (90.0, "90 seconds"),
                                            (0.5, "0.5 seconds")])
def test_m1_times_are_said_in_whole_hours_else_minutes_else_seconds(seconds, words):
    assert rounds.in_words(seconds) == words
