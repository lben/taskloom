"""Stage 7b: where the outcomes of a failed try were checked more lightly (docs/promises/outcomes.found.yaml's `lighter`
list): a Splitter's line and a Merger's each-line run that needs you (rows P10, P11 and P12, whose "group" covers
them as well as a Loop's items), a scheduled run whose block needs you (Q2), the refusal of a flow file whose
safe_to_repeat is neither true nor false, and the block's own Retry saying a wait of over 999 s in plain digits (S1,
S4: the server's ask, up to an hour).

Through the real entry points only: the engine's run (engine.run_flow) on the fake clock of tests/fakeclock.py, with
tests/test_outcomes_engine.py's test blocks (test.outside, whose try "may" began sending and then failed); the scheduler
service's loop with its runs (`taskloom run` processes) and the web API on this computer (tests/test_api_request.py's);
`taskloom validate` and `taskloom run`.

What the tests take as given (notes "stage-07b-design.md"): a group's Log line for an item that needs you, "[line l2]"
being a line's tag: "<tag> needs you: <what> at 09:02:13; no new line starts" (a Merger's runs: "no new run starts"),
"...; the others go on", "<tag> try 1 of 3 needs you: ...; not tried again"; "needs_you" in the entry of the group's
failed list; the scheduler telling a failed run "<flow> failed" with "<block>: <its error>"; the refusal
"blocks.<id>: safe_to_repeat must be true or false"; the own Retry's line "waiting <s> s before attempt 2/2"."""

import datetime as dt
import re

import pytest
import yaml
import test_outcomes_engine
from test_group_modes import (EACH_LINE, MANUAL, MERGER, MODES, SPLITTER, failed_entries, plan, run, starts, step,
                              write_flow)
from test_outcomes_engine import (AT, answered_in_turn, call_alone, fixed, gaps, matching, messages, outside,
                                  run_outside, what)

from tests.test_api_request import serving
from tests.test_paths_scheduler import T0, emails, runs, service, stop_services, write

no_proxies = test_outcomes_engine.no_proxies  # (a fixture of these tests)

SPLIT_ONE_BY_ONE = {"lines_run": "one after another"}  # (lines l1, l2, l3 run in that order: what comes after is known)


# --- P10, P11, P12 on a Splitter's lines and a Merger's each-line runs ------------------------------------------------

def rounds_of(mode: str) -> dict:
    """The "If one fails" settings of the mode: S and G as they are, T with 3 tries and no wait."""
    return {"if_one_fails": MODES[mode], **({"tries": 3, "wait": "0"} if mode == "T" else {})}


def lines_flow(folder, mode: str):
    """manual -> split (a Splitter, `mode`, its lines one after another) -> l1, l2, l3 -> join (a Merger, all lines
    together). l1 and l3 are test steps giving i1 and i3; l2 is test.outside (its key "l2/None"). Returns (the flow,
    the key that may have happened, the key of the line after it, the block whose error output lists the lines)."""
    blocks = {"manual": MANUAL, "split": {"type": SPLITTER, "config": {**SPLIT_ONE_BY_ONE, **rounds_of(mode)},
                                          "ui": {"x": -300, "y": 0}},
              "l1": step("l1", gives="i1", x=300, y=-150), "l2": outside("l2", x=300, y=0),
              "l3": step("l3", gives="i3", x=300, y=150), "join": {"type": MERGER, "config": {}, "ui": {"x": 800, "y": 0}}}
    edges = ["manual.start -> split.after", *(f"split.lines -> l{k}.input" for k in (1, 2, 3)),
             *(f"l{k}.output -> join.lines" for k in (1, 2, 3))]
    return write_flow(folder, blocks, edges), "l2/None", "l3/None", "join"


def runs_flow(folder, mode: str):
    """manual -> split (its lines one after another) -> l1, l2, l3 (test steps giving i1, i2, i3) -> merge (a Merger,
    each line as it finishes, one run at a time, `mode`) -> send (test.outside, run once per line: its keys send/i1 to
    send/i3). Returns as lines_flow does."""
    blocks = {"manual": MANUAL, "split": {"type": SPLITTER, "config": SPLIT_ONE_BY_ONE, "ui": {"x": -300, "y": 0}},
              **{f"l{k}": step(f"l{k}", gives=f"i{k}", x=300, y=-300 + 150 * k) for k in (1, 2, 3)},
              "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, "at_the_same_time": 1, **rounds_of(mode)},
                        "ui": {"x": 800, "y": 0}},
              "send": outside("send", x=1200)}
    edges = ["manual.start -> split.after", *(f"split.lines -> l{k}.input" for k in (1, 2, 3)),
             *(f"l{k}.output -> merge.lines" for k in (1, 2, 3)), "merge.value -> send.input"]
    return write_flow(folder, blocks, edges), "send/i2", "send/i3", "merge"


def line_lines(ran, block: str) -> list[tuple[str, str]]:
    """(level, message) of the group `block`'s Log lines about its lines' tries or runs ("[line l2] ...")."""
    return [(e["level"], e["message"]) for e in ran.events
            if e["event"] == "log" and e.get("block") == block and e["message"].startswith("[line ")]


GROUPS = {"a Splitter's lines": (lines_flow, "split", "line"), "a Merger's each-line runs": (runs_flow, "merge", "run")}
SAID = {  # each mode: what the group's Log line says after "<tag> " and before what may have happened
    "S": ("needs you: ", "; no new {noun} starts"),
    "G": ("needs you: ", "; the others go on"),
    "T": ("try 1 of 3 needs you: ", "; not tried again"),
}


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("mode", ["S", "G", "T"])
@pytest.mark.parametrize("group", list(GROUPS))
def test_p10_p11_p12_a_line_or_a_mergers_run_that_needs_you_stops_the_others_lets_them_go_on_or_gets_no_new_round(
        tmp_path, group, mode):
    """P10, P11 and P12 on a Splitter's lines (line l2 is test.outside) and on a Merger's each-line runs (the run for
    line l2): its try began sending, then failed, its error output going nowhere. It is never tried again, and the
    group's line in the Log says it needs you, what may have happened and when. Stop (P10): the line or run after it is
    not run. Go on (P11): the one after it runs, and the group's error output lists line l2 with what may have
    happened and when, as the Log line says it. Try again after the others, 3 tries (P12): it gets no new round (a
    second try would work), and is listed as needing you. The run fails."""
    make, said_by, noun = GROUPS[group]
    flow, key, after, lister = make(tmp_path, mode)
    plan(tmp_path, {key: ["may", "ok", "ok"]})

    ran = run_outside(tmp_path, flow)

    head, tail = SAID[mode][0], SAID[mode][1].format(noun=noun)
    lines = line_lines(ran, said_by)
    said = matching(rf"\[line l2\] {head}{re.escape(what(key))} at {AT}{re.escape(tail)}", lines)
    assert said, lines
    assert starts(tmp_path).count(key) == 1, starts(tmp_path)
    assert ran.status == "failed"
    if mode == "S":  # P10
        assert after not in starts(tmp_path), starts(tmp_path)
        return
    assert starts(tmp_path).count(after) == 1, starts(tmp_path)  # (the others go on: P11; in T they worked: P12)
    entry = failed_entries(ran.output(lister, "error"), "line")[2]
    at = re.search(AT + re.escape(tail), said[0][1]).group(1)
    assert entry["line"] == "l2" and entry.get("needs_you") == f"{what(key)} at {at}", entry  # (P12: needs you)


# --- Q2: the scheduler counts a run whose block needs you as failed -----------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_q2_a_scheduled_run_whose_block_needs_you_is_told_and_emailed_as_failed_and_stays_failed(env, smtp, no_proxies):
    """Q2: a scheduled flow (every minute) whose one block, an API Request, POSTs to the web API, which answers 500: its
    try may have happened, so the block needs you. The run stays "failed"; the scheduler shows it as it shows a failed
    run, "flow failed" with the block's error, and the run emails that it failed, once."""
    write(env.home / "settings.yaml", "notify_email: me@example.com\nsmtp_connection: mailer\n")
    with serving() as api:
        api.on("/orders", 500)
        text = yaml.safe_dump({
            "triggers": [{"schedule": {"cron": "* * * * *", "misfire": "run_once"}}],
            "blocks": {"call": {"type": "servers.api_request", "config": {"method": "POST",
                                                                           "url": f"{api.base}/orders"}}},
            "edges": []}, sort_keys=False)
        scheduler, notes = service(env, {"flow.yaml": text})
        try:
            scheduler.tick(T0)
            scheduler.tick(T0 + dt.timedelta(minutes=1))
            scheduler.wait_for_runs()
            scheduler.tick(T0 + dt.timedelta(minutes=1, seconds=30))
        finally:
            stop_services()
        posts = len(api.got("/orders"))

    (done,) = runs(env)
    assert done["status"] == "failed"
    [(status, error)] = env.query("SELECT status, error FROM blocks WHERE run_id=? AND block='call'", done["id"])
    assert status == "needs you" and posts == 1, (status, posts)
    assert notes == [("flow failed", f"call: {error}")], notes
    (subject, to), = emails(smtp)
    assert to == "me@example.com" and "flow" in subject and "failed" in subject, subject


# --- a flow file's safe_to_repeat that is neither true nor false --------------------------------------------------------

@pytest.mark.invariant("RL-14")
@pytest.mark.parametrize("value", ["'true'", "1", "sometimes"], ids=["the text true", "1", "a word"])
def test_a_flow_whose_safe_to_repeat_is_not_true_or_false_is_refused_saying_so(env, value):
    """safe_to_repeat (off by default, RL-14) is true or false: any other value (the text "true", the number 1, a word)
    makes `taskloom validate` and `taskloom run` refuse the flow, saying so for the block, and nothing runs."""
    flow = env.write("flow.yaml", f"""\
        blocks:
          send: {{type: logic.wait, config: {{seconds: 0}}, safe_to_repeat: {value}}}
        """)

    for command in ("validate", "run"):
        result = env.taskloom(command, flow)
        assert result.returncode == 2, (command, result.stderr)
        assert "error: blocks.send: safe_to_repeat must be true or false" in result.stderr.splitlines(), result.stderr
        assert "Traceback" not in result.stderr
    assert not (env.home / "history.db").exists() or env.query("SELECT COUNT(*) FROM runs") == [(0,)]  # no run started


# --- the block's own Retry says a long wait in plain digits ---------------------------------------------------------------

@pytest.mark.invariant("RL-16")
def test_the_blocks_own_retry_says_a_server_wait_of_an_hour_in_plain_digits(tmp_path, no_proxies):
    """S1, S4: a GET answered 429 with Retry-After 3600 (an hour, the most the block's own Retry waits), then 200; its
    own Retry (2 attempts, no delay of its own) waits the hour, and the Log says "waiting 3600 s before attempt 2/2",
    in plain digits (7a's wording wrote 3.6e+03)."""
    with serving() as api:
        times = answered_in_turn(api, "/orders", (429, {"Retry-After": "3600"}))
        ran = run(tmp_path, call_alone(tmp_path, f"{api.base}/orders", retry=fixed("0s", 2)))

    assert "waiting 3600 s before attempt 2/2" in messages(ran, "call", "RETRY"), messages(ran, "call")
    assert gaps(times) == [3600], times  # (rounded: the fake clock's times are floats)
    assert ran.status == "success"
