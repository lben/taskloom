"""Stage 7b: API Request following a redirect after a POST (docs/promises/outcomes.yaml RL-14 and RL-15; the review
of gate 7, finding F2).

A POST answered 301, 302 or 303 is followed by a GET to where the answer leads (urllib does so, as browsers do): the
server answered the POST, so it may well have been carried out. The answer the block ends with is the GET's, and it
says nothing of the POST: a 503 or a 4xx to that GET does not make the POST "nothing done". So neither the block's own
Retry nor a Loop's rounds send the POST again by themselves, the block (or its item) needs you, saying what may have
happened and when, and a run by hand from it asks first.

PUT, PATCH and DELETE: urllib follows none of their redirects (only GET's and HEAD's, and a POST's 301, 302 and 303);
the redirect is then the answer, which does not count as success, as tests/test_outcomes_engine.py's S7 covers. A
POST answered 307 or 308 is not followed either; the promise's words do not decide those, so no test here.

Through the engine's run only (tests/test_group_modes.py's run, on the fake clock, and run by hand from the block with
the earlier run's inputs), against tests/test_api_request.py's web API.

What the tests take as given (notes "stage-07b-design.md"): "the POST to <URL> may already have been carried out";
the Log line "needs you: <what> at 09:02:13"; the status "needs you" of a block and of an item's record; the line of a
refused run by hand, "  call: <what> at 09:02"."""

import datetime as dt
import re

import pytest
import test_outcomes_engine
from test_group_modes import run, write_flow
from test_outcomes_engine import (AT, ITEMS_IN, answered_in_turn, call, call_alone, finished, fixed, items_of, loop,
                                  matching, messages, records)

from tests.test_api_request import serving

no_proxies = test_outcomes_engine.no_proxies

FOLLOWED = [301, 302, 303]  # the redirects urllib follows after a POST, with a GET


def redirected(api, code: int, then: int) -> str:
    """The web API answers a request to /orders with `code`, leading to /orders/1, which it answers `then` (with no
    Retry-After), then 200: the URL of /orders."""
    api.answers["/orders"] = lambda got: (code, {"Location": "/orders/1"}, b"")
    answered_in_turn(api, "/orders/1", (then, {}))
    return f"{api.base}/orders"


def posts(api) -> int:
    return sum(1 for r in api.got("/orders") if r["method"] == "POST")


def carried_out(url: str) -> str:
    return f"the POST to {url} may already have been carried out"


def now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def times(begun: dt.datetime, ended: dt.datetime, form: str) -> set[str]:
    """Every time of day from `begun` to `ended` (the run's wall clock), written so."""
    return {(begun + dt.timedelta(seconds=s)).strftime(form) for s in range(int((ended - begun).total_seconds()) + 2)}


@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("code", FOLLOWED)
def test_a_post_redirected_to_a_get_answered_503_is_not_sent_again_by_its_own_retry(tmp_path, no_proxies, code):
    """POST /orders answered `code` to /orders/1, whose GET is answered 503: the POST was answered, so it may have
    happened, whatever its GET got. The block's own Retry (2 attempts, at once) does not send it again."""
    with serving() as api:
        flow = call_alone(tmp_path, redirected(api, code, 503), "POST", retry=fixed("0s", 2))

        ran = run(tmp_path, flow)
        sent = posts(api)

    assert sent == 1, f"the POST was sent {sent} times; the block ended {finished(ran, 'call')}"


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("code", FOLLOWED)
def test_a_post_redirected_to_a_get_answered_503_needs_you_saying_what_may_have_happened_and_when(tmp_path, no_proxies,
                                                                                                  code):
    """POST /orders answered `code` to /orders/1, whose GET is answered 503 (no Retry): the block ends "needs you", not
    as a try that did nothing, and its Log says once what may have happened and when (during the run)."""
    with serving() as api:
        url = redirected(api, code, 503)
        flow = call_alone(tmp_path, url, "POST")
        begun = now()

        ran = run(tmp_path, flow)

    assert finished(ran, "call") == ["needs you"], finished(ran, "call")
    said = matching(rf"needs you: {re.escape(carried_out(url))} at {AT}", messages(ran, "call", "ERROR"))
    assert len(said) == 1, messages(ran, "call")
    assert re.search(AT + "$", said[0]).group(1) in times(begun, ran.clock.wall(), "%H:%M:%S"), said


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
def test_a_post_in_a_loop_redirected_to_a_get_answered_503_is_not_sent_in_the_next_round_and_its_item_needs_you(
        tmp_path, no_proxies):
    """A Loop that tries a failed item again after the others (2 tries, no wait), its item a POST answered 303 to
    /orders/1, whose GET is answered 503: the next round does not send the POST again, and the item's record says
    "needs you"."""
    with serving() as api:
        flow = write_flow(tmp_path, {**items_of(["i1"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
                                     "call": call(redirected(api, 303, 503), "POST", inside="each", x=300, y=100)},
                          [*ITEMS_IN, "each.item -> call.after", "call.status -> each.result"])

        run(tmp_path, flow)
        sent = posts(api)

    assert (sent, [r[1] for r in records(tmp_path)]) == (1, ["needs you"]), "(POSTs sent, the item's record)"


@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("then", [408, 429])
def test_a_post_redirected_to_a_get_answered_408_or_429_is_not_sent_again_by_its_own_retry(tmp_path, no_proxies, then):
    """POST /orders answered 303 to /orders/1, whose GET is answered `then` (a 4xx another try may get past): the
    POST was answered, so this is no "nothing done"; the block's own Retry (2 attempts, at once) does not send it
    again."""
    with serving() as api:
        flow = call_alone(tmp_path, redirected(api, 303, then), "POST", retry=fixed("0s", 2))

        ran = run(tmp_path, flow)
        sent = posts(api)

    assert sent == 1, f"the POST was sent {sent} times; the block ended {finished(ran, 'call')}"


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("then", [404, 429])
def test_running_by_hand_from_a_post_redirected_to_a_get_answered_4xx_asks_first(tmp_path, no_proxies, then):
    """POST /orders answered 303 to /orders/1, whose GET is answered `then`: the run fails. Running again by hand from
    the block, with that run's inputs and without saying whether to repeat, asks first: it is refused before anything
    is sent, naming the POST and when it went (hh:mm)."""
    with serving() as api:
        url = redirected(api, 303, then)
        flow = call_alone(tmp_path, url, "POST")
        begun = now()
        failed = run(tmp_path, flow)
        ended = failed.clock.wall()

        with pytest.raises(ValueError) as refused:
            run(tmp_path, flow, run_from="call", inputs_from=failed.run_id)
        sent = posts(api)

    listed = [m for m in map(re.compile(rf"  call: {re.escape(carried_out(url))} at (\d\d:\d\d)").fullmatch,
                             str(refused.value).splitlines()) if m]
    assert len(listed) == 1 and listed[0][1] in times(begun, ended, "%H:%M"), str(refused.value)
    assert sent == 1, f"the POST was sent {sent} times"
