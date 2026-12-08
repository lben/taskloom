"""Stage 7b, gate 6: what the mutation testing of reliable-io found unchecked about the outcomes of a failed try
(docs/promises/outcomes.yaml RL-13 to RL-15, docs/promises/reliable-io.yaml RL-3, RL-6, RL-14, RL-17 and RL-18): the
level of a group's Log line for a try that needs you or is given up at round 1's end, an item that needs you after round
1 has ended, the wait before the next try of an item whose failure no server asked to wait for, the error output of a
block that changes nothing outside, and carrying on by hand: what may have happened stays so through a run that did not
run its block, a part-done block's go on after a run from a block before it, a Loop's item carried on after a handled
send that may have happened or a send that worked, and --no-repeat on a Loop's item and on a Merger's each-line run. And
a Merger joining lines of which one needs you, and the order a Merger's each-line runs that failed are listed in. And
what Run from this block on asks of a Loop one of whose items holds a stored password (RL-17), and Copy Files carried
on by hand after its Source changed, with Overwrite off.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock) only, with the test
blocks of tests/test_outcomes_engine.py (test.outside, whose try "may" began sending and then failed, "part" did one
step and failed, "nothing" did nothing and failed, "wait:<s>" was asked by its server to wait s seconds) and of
tests/test_group_modes.py (test.step, "fail" or "ok"); each notes its runs in a journal ("<block>/<what it got>"). What
Run from this block on asks of a Loop, and what a loaded run names as not kept on hovering a block, are read from a
run's folder as the editor reads them (engine.unfinished_items, engine.not_kept)."""

import re

import pytest
from test_group_log import try_lines
from test_group_modes import (MANUAL, each_line_flow, failed_list, home_of, journal, plan, python, run, starts, step,
                              write_flow)
from test_outcomes_engine import AT, ITEMS_IN, finished, gaps, items_of, loop, outside, run_outside, what
from test_outcomes_gaps import line_lines, lines_flow, runs_flow
from test_outcomes_hand import SOURCES, Unreadable, copied, copy_block

from taskloom.engine import not_kept, unfinished_items


def in_item(ran, event: str, block: str, item: str = "[item 1/1]") -> list[dict]:
    """The events `event` ("block_started", "block_finished") of `block` in `item`, in order."""
    return [e for e in ran.events if e["event"] == event and e.get("block") == block and e.get("item") == item]


def send_after_make(folder):
    """manual -> make (gives "x") -> send (test.outside: its key send/x)."""
    return write_flow(folder, {"manual": MANUAL, "make": python("output = 'x'", inputs=(), x=-300),
                               "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])


# --- a group's Log lines: their level ---------------------------------------------------------------------------------

@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-15")
def test_an_item_that_needs_you_on_its_second_try_ends_needing_you_and_the_log_says_so_as_an_error(tmp_path):
    """RL-15, RL-6: try again after the others (3 tries, no wait), item i1. Its first try did nothing and failed, so
    round 1 ends and it is tried again; its second try began sending, then failed. It is not tried a third time: it
    needs you, and the Loop's line for that try says so, with what may have happened and when, as an error."""
    flow = write_flow(tmp_path, {**items_of(["i1"]), "each": loop(**{"mode": "T", "tries": 3, "wait": "0"}),
                                 "send": outside("send", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i1": ["nothing", "may", "ok"]})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    said = [(level, m) for level, m in lines if re.fullmatch(
        rf"\[item 1/1\] try 2 of 3 needs you: {re.escape(what('send/i1'))} at {AT}; not tried again", m)]
    assert [level for level, _ in said] == ["ERROR"], lines
    assert starts(tmp_path) == ["send/i1", "send/i1"]
    assert finished(ran, "each") == ["needs you"] and ran.status == "failed"


@pytest.mark.invariant("RL-6")
@pytest.mark.invariant("RL-16")
def test_a_try_whose_server_wait_falls_after_the_give_up_time_is_said_to_have_failed_as_an_error(tmp_path):
    """RL-6, RL-16: try again after the others (3 tries, a wait of 1 minute, give up after 1 hour), item i1. Its send
    did nothing and its server asked to wait 90 minutes, which falls after the give-up time: round 1 ends at once and
    the item is given up. The Loop's line for that try says it failed, and why, as an error."""
    flow = write_flow(tmp_path, {**items_of(["i1"]),
                                 "each": loop(**{"mode": "T", "tries": 3, "wait": "1m", "give_up": "1h"}),
                                 "send": outside("send", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i1": ["wait:5400"]})

    ran = run_outside(tmp_path, flow)

    lines = try_lines(ran.events)
    said = [(level, m) for level, m in lines if m.startswith("[item 1/1] try 1 of 3 failed: send failed: ")]
    assert [level for level, _ in said] == ["ERROR"], lines
    assert "send/i1 was asked to wait 5400 s on run 1" in said[0][1], said
    assert starts(tmp_path) == ["send/i1"] and ran.status == "failed"


# --- the wait before a try again --------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-3")
def test_an_item_whose_inner_loop_failed_is_tried_again_at_once_with_no_wait_set(tmp_path):
    """RL-3: an outer Loop tries a failed item again after the others (2 tries, no wait); inside its item, an inner
    Loop over the item, whose send did nothing and failed the first time. The inner Loop's failure is the item's, and
    no server asked to wait for it: the item's second try comes at once, not a second later."""
    flow = write_flow(tmp_path, {
        **items_of(["x"]), "each": loop(**{"mode": "T", "tries": 2, "wait": "0"}),
        "parts": python("output = [input]", x=0, y=100, inside="each"),
        "inner": {**loop(mode="S"), "inside": "each", "ui": {"x": 300, "y": 100}},
        "send": outside("send", x=600, y=200, inside="inner"),
    }, [*ITEMS_IN, "each.item -> parts.input", "parts.output -> inner.items", "inner.item -> send.input",
        "send.output -> inner.result", "inner.results -> each.result"])
    plan(tmp_path, {"send/x": ["nothing", "ok"]})

    ran = run_outside(tmp_path, flow)

    times = [e["t"] for e in journal(tmp_path) if e["at"] == "start" and e["key"] == "send/x"]
    assert gaps(times) == [0], times
    assert ran.status == "success" and ran.output("each", "results") == [["x"]]


# --- the error output of a block that changes nothing outside ---------------------------------------------------------

@pytest.mark.invariant("RL-13")
def test_a_block_that_changes_nothing_outside_says_no_outcome_on_its_error_output(tmp_path):
    """RL-13 (the guide: only a block that changes something outside tells how far a failed try got, in its error
    output's outcome): a test block that changes nothing outside fails, its error output handled. Its error output
    has no outcome."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "work": step("work"),
                                 "handler": python("output = input", x=300, y=100)},
                      ["manual.start -> work.after", "work.error -> handler.input"])
    plan(tmp_path, {"work/None": ["fail"]})

    ran = run(tmp_path, flow)

    error = ran.output("work", "error")
    assert isinstance(error, dict) and error.get("error"), error
    assert "outcome" not in error, error
    assert ran.status == "success"


# --- carrying on by hand ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_a_send_that_may_have_happened_is_asked_about_again_after_a_run_of_only_the_block_before_it(tmp_path):
    """RL-15: send began sending, then failed (needs you) in run 1. Run 2 runs only make, the block before it, with the
    inputs of run 1 (send does not run). Running from make with the inputs of run 2 still asks first, naming send and
    what may have happened: it is not sent again without --repeat."""
    flow = send_after_make(tmp_path)
    plan(tmp_path, {"send/x": ["may", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and finished(first, "send") == ["needs you"]
    second = run(tmp_path, flow, only="make", inputs_from=first.run_id)
    assert second.status == "success"

    with pytest.raises(ValueError) as refused:
        run(tmp_path, flow, run_from="make", inputs_from=second.run_id)

    said = str(refused.value)
    assert said.startswith(f"run #{second.run_id} has what may already have happened"), said
    assert re.search(rf"^  send: {re.escape(what('send/x'))} at \d\d:\d\d$", said, re.M), said
    assert starts(tmp_path) == ["send/x"]


@pytest.mark.invariant("RL-14")
def test_a_part_done_block_run_again_from_the_block_before_it_and_part_done_again_carries_on_when_run_from(tmp_path):
    """RL-14: send did part of its work and failed in run 1; run 2 runs from make, the block before it, and send does
    part of its work again (it keeps the steps of run 1 as earlier ones, and its own of run 2). Running from send with
    the inputs of run 2 carries it on: it works."""
    flow = send_after_make(tmp_path)
    plan(tmp_path, {"send/x": ["part", "part", "ok"]})
    first = run_outside(tmp_path, flow)
    second = run(tmp_path, flow, run_from="make", inputs_from=first.run_id)
    assert first.status == second.status == "failed"

    third = run(tmp_path, flow, run_from="send", inputs_from=second.run_id)

    assert third.status == "success", finished(third, "send")
    assert starts(tmp_path) == ["send/x"] * 3


@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-17")
def test_carrying_a_loop_on_after_a_handled_send_that_may_have_happened_runs_only_the_block_that_failed(tmp_path):
    """RL-14, RL-17 (P4 carried on by hand): a Loop going on with the others, item a: send's error output goes to h,
    and h to b; send's normal output goes to c. send began sending and failed; b failed, c was skipped. Carrying the
    Loop on runs b again, not send (it may have happened, and its error output took care of it); c is skipped again
    because something before it failed."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(mode="G"),
                                 "send": outside("send", inside="each", y=100),
                                 "h": python("output = 'a'", x=300, y=100, inside="each"),
                                 "b": step("b", x=600, y=100, inside="each"),
                                 "c": step("c", x=300, y=300, inside="each")},
                      [*ITEMS_IN, "each.item -> send.input", "send.error -> h.input", "h.output -> b.input",
                       "b.output -> each.result", "send.output -> c.input"])
    plan(tmp_path, {"send/a": ["may", "may"], "b/a": ["fail", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and starts(tmp_path) == ["send/a", "b/a"]

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path) == ["send/a", "b/a", "b/a"]
    assert [e.get("summary") for e in in_item(again, "block_finished", "c")] == ["something before it failed"]
    assert again.status == "success" and again.output("each", "results") == ["a"]


@pytest.mark.invariant("RL-4")
@pytest.mark.invariant("RL-14")
@pytest.mark.invariant("RL-17")
def test_carrying_a_loop_on_reruns_the_failed_block_and_its_handler_but_not_a_send_that_worked(tmp_path):
    """RL-4, RL-14, RL-17 (P5 carried on by hand): a Loop going on with the others, item a: A fails, handled by H;
    send works on what H gave; C fails. Carrying the Loop on runs A, H and C again; send, which worked and changed
    something outside, does not run again."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(mode="G"),
                                 "A": step("A", inside="each", y=100),
                                 "H": python("output = 'h'", x=300, y=100, inside="each"),
                                 "send": outside("send", x=600, y=100, inside="each"),
                                 "C": step("C", x=900, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> A.input", "A.error -> H.input", "H.output -> send.input",
                       "send.output -> C.input", "C.output -> each.result"])
    plan(tmp_path, {"A/a": ["fail", "fail"], "C/h": ["fail", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and starts(tmp_path) == ["A/a", "send/h", "C/h"]

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path) == ["A/a", "send/h", "C/h", "A/a", "C/h"]
    ran = [b for b in ("A", "H", "send", "C") if in_item(again, "block_started", b)]
    assert ran == ["A", "H", "C"], ran
    assert again.status == "success" and again.output("each", "results") == ["h"]


@pytest.mark.invariant("RL-15")
@pytest.mark.invariant("RL-17")
def test_no_repeat_on_a_loop_leaves_the_item_that_may_have_happened_and_lists_it_before_the_next_that_failed(
        tmp_path):
    """RL-15, RL-17: a Loop going on with the others, items i1 to i3: item 2's send began sending and failed (needs
    you), item 3's did nothing and failed. Carrying the Loop on with --no-repeat leaves item 2 as it was: its line in
    the Log says it needs you, what and when, and that it is not run again; item 3 runs again and fails. The Loop needs
    you, and its error lists item 2 (needing you) then item 3, in item order."""
    flow = write_flow(tmp_path, {**items_of(["i1", "i2", "i3"]), "each": loop(mode="G"),
                                 "send": outside("send", inside="each", y=100)},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/i2": ["may", "ok"], "send/i3": ["nothing", "nothing"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id, repeat=False)

    lines = try_lines(again.events)
    said = [(level, m) for level, m in lines if re.fullmatch(
        rf"\[item 2/3\] needs you: {re.escape(what('send/i2'))} at {AT} \(not run again\)", m)]
    assert [level for level, _ in said] == ["ERROR"], lines
    assert starts(tmp_path) == ["send/i1", "send/i2", "send/i3", "send/i3"]
    error = again.output("each", "error")
    assert [(e["index"], "needs_you" in e) for e in failed_list(error)] == [(2, True), (3, False)], error
    assert re.fullmatch(rf"2 of 3 items failed: item 2 \(not run again; needs you: {re.escape(what('send/i2'))} at "
                        rf"{AT}\), item 3 \(send failed: .*\)", error["error"], re.S), error["error"]
    assert finished(again, "each") == ["needs you"] and again.status == "failed"


@pytest.mark.invariant("RL-15")
@pytest.mark.invariant("RL-18")
def test_no_repeat_on_a_merger_leaves_the_run_for_a_line_that_may_have_happened_and_the_log_says_so(tmp_path):
    """RL-15, RL-18: a Merger set to each line as it finishes, going on with the others: the run for line l2 began
    sending and failed (needs you). Running from the Merger with --no-repeat leaves that run as it was: the Merger's
    line in the Log says line l2 needs you, what and when, and that it is not run again; it is not sent again."""
    flow, key, _, merger = runs_flow(tmp_path, "G")
    plan(tmp_path, {key: ["may", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))

    again = run(tmp_path, flow, run_from=merger, inputs_from=first.run_id, repeat=False)

    lines = line_lines(again, merger)
    said = [(level, m) for level, m in lines if re.fullmatch(
        rf"\[line l2\] needs you: {re.escape(what(key))} at {AT} \(not run again\)", m)]
    assert [level for level, _ in said] == ["ERROR"], lines
    assert key not in starts(tmp_path)[before:], starts(tmp_path)
    assert finished(again, merger) == ["needs you"] and again.status == "failed"


# --- a Merger joining lines of which one needs you --------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_a_merger_joining_lines_of_which_one_needs_you_needs_you_too(tmp_path):
    """RL-15: a Splitter going on with the others; line l2 began sending and failed, its error output going nowhere
    (it needs you). The Merger joining the lines fails listing it, and so needs you too."""
    flow, key, _, join = lines_flow(tmp_path, "G")
    plan(tmp_path, {key: ["may"]})

    ran = run_outside(tmp_path, flow)

    assert finished(ran, join) == ["needs you"], finished(ran, join)
    assert ran.status == "failed"


# --- the order a Merger's each-line runs that failed are listed in ----------------------------------------------------

@pytest.mark.invariant("RL-2")
@pytest.mark.invariant("RL-18")
def test_a_mergers_runs_that_failed_are_listed_in_line_order_when_the_lines_finished_the_other_way(tmp_path):
    """RL-2, RL-18: a Splitter's two lines at the same time, l2 finishing first (l1 takes 0.9 s); the Merger, each line
    as it finishes, going on with the others: the runs for both lines fail. Its error output lists the failed runs in
    item order, line l1 then line l2 (as a group's failed list is made, and as it is when --no-repeat leaves a run),
    not in the order the lines finished, and its error says them in that order."""
    flow = each_line_flow(tmp_path, 2, lines_run="at the same time", mode="G")
    plan(tmp_path, {"l1/None": ["sleep:0.9"], "work/i1": ["fail"], "work/i2": ["fail"]})

    ran = run(tmp_path, flow)

    assert [key for key in starts(tmp_path) if key.startswith("work/")] == ["work/i2", "work/i1"]  # l2 came first
    error = ran.output("merge", "error")
    assert [(e["line"], e["index"]) for e in failed_list(error)] == [("l1", 1), ("l2", 2)], error
    assert re.fullmatch(r"work failed for line l1: .*; work failed for line l2: .*", error["error"], re.S), error
    assert ran.status == "failed"


# --- a Loop whose items hold a password: what Run from this block on asks (RL-17) -------------------------------------

PASSWORD = "pw-of-app-4711"


def logins_flow(folder, password_to: str):
    """manual -> make (a list of logins, to a and to b; the login to `password_to` holds the stored password app.pw)
    -> each (a Loop over them, going on with the others): who (the login's to) -> send (test.outside: send/a, send/b).
    (A table would not do: a password is written into a table's file as ***, so a row never holds it.)"""
    home_of(folder).set_secret("app.pw", PASSWORD)
    login = {"a": "None", "b": "None", password_to: "secret('app.pw')"}
    return write_flow(folder, {
        "manual": MANUAL,
        "make": python(f"output = [{{'to': 'a', 'login': {login['a']}}}, {{'to': 'b', 'login': {login['b']}}}]",
                       inputs=(), x=-600),
        "each": loop(mode="G"),
        "who": python("output = input['to']", y=100, inside="each"),
        "send": outside("send", x=300, y=100, inside="each"),
    }, [*ITEMS_IN, "each.item -> who.input", "who.output -> send.input", "send.output -> each.result"])


def asked(folder, ran) -> dict | None:
    """What Run from this block on, on each, asks about run `ran` (RL-17): its items that did not finish, counted (None:
    it asks nothing and runs every item again)."""
    return unfinished_items(home_of(folder).runs_dir / str(ran.run_id), "each")


def named_not_kept(folder, ran) -> dict:
    """What hovering each names as not kept in run `ran`, loaded: {name: why}."""
    return not_kept(home_of(folder).runs_dir / str(ran.run_id), "each")


def counted(done=0, failed=0, needs_you=0) -> dict:
    return {"done": done, "failed": failed, "needs_you": needs_you, "stopped": 0, "not_run": 0, "total": 2}


@pytest.mark.invariant("RL-15")
@pytest.mark.invariant("RL-17")
def test_a_loop_that_left_an_item_holding_a_password_with_no_repeat_is_asked_about_as_any_other(tmp_path):
    """RL-17, RL-15: a Loop over a list of logins, going on with the others; item b's login holds a stored password,
    and its send began sending, then failed (needs you); item a's worked. Running from make (the block before the
    Loop) with --no-repeat leaves item b as it was and runs item a again. Run from this block on, on the Loop, then
    asks whether to carry on (1 of 2 done, 1 needs you), and hovering the Loop names no `__items__` as not kept: the
    password of the item left is no reason to lose what the Loop kept of its items."""
    flow = logins_flow(tmp_path, password_to="b")
    plan(tmp_path, {"send/b": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and finished(first, "each") == ["needs you"]

    again = run(tmp_path, flow, run_from="make", inputs_from=first.run_id, repeat=False)

    assert finished(again, "each") == ["needs you"] and starts(tmp_path) == ["send/a", "send/b", "send/a"]
    assert asked(tmp_path, again) == counted(done=1, needs_you=1)
    assert "__items__" not in named_not_kept(tmp_path, again), named_not_kept(tmp_path, again)


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("password_to", ["b", "a"], ids=["the item that failed", "the item that worked"])
def test_a_loop_whose_item_holds_a_password_is_asked_about_as_any_other(tmp_path, password_to):
    """RL-17: a Loop over a list of logins, going on with the others; the login of item a or of item b holds a stored
    password. Item b's send did nothing and failed; item a's worked. Run from this block on, on the Loop, asks whether
    to carry on (1 of 2 done, 1 failed), and hovering the Loop names no `__items__` as not kept."""
    flow = logins_flow(tmp_path, password_to=password_to)
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


# --- Copy Files carried on by hand after its Source changed, Overwrite off --------------------------------------------

def copy_from(folder, source: str):
    """manual -> copy (Copy Files, Overwrite off: <folder>/<source>/*.csv into out/)."""
    spec = copy_block(folder, overwrite=False)
    spec["config"]["source"] = (folder / source).as_posix() + "/*.csv"
    return write_flow(folder, {"manual": MANUAL, "copy": spec}, ["manual.start -> copy.after"])


@pytest.mark.invariant("RL-14")
def test_copy_files_carried_on_after_its_source_changed_replaces_a_file_its_own_try_put_there_with_overwrite_off(
        tmp_path):
    """RL-14, as the guide says of Overwrite off ("nothing is copied if any file is already there (one its own earlier
    try put there does not count)"): Copy Files (Overwrite off) copied in/1.csv and in/2.csv to out/, then failed at
    in/3.csv, which could not be read (part done). Its Source is changed to new/*.csv, where new/1.csv is. Running from
    copy carries it on: new/1.csv replaces out/1.csv, which its own try put there, and it succeeds."""
    inbox = tmp_path / "in"
    inbox.mkdir()
    for name, text in SOURCES.items():
        (inbox / name).write_text(text, encoding="utf-8")
    locked = Unreadable(inbox / "3.csv")
    try:
        first = run(tmp_path, copy_from(tmp_path, "in"))
    finally:
        locked.release()
    assert first.status == "failed" and copied(tmp_path) == {"1.csv": "one", "2.csv": "two"}
    (tmp_path / "new").mkdir()
    (tmp_path / "new" / "1.csv").write_text("new one", encoding="utf-8")

    again = run(tmp_path, copy_from(tmp_path, "new"), run_from="copy", inputs_from=first.run_id)

    assert copied(tmp_path) == {"1.csv": "new one", "2.csv": "two"}, [e for e in again.events
                                                                      if e.get("block") == "copy"]
    assert again.status == "success"
