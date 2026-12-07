"""Stage 7b: trying again by hand, the cases its first mutation run showed untested (docs/promises/outcomes.yaml RL-14
and RL-15): what a run by hand refuses, names and lists, what it leaves needing you with --no-repeat, and what a run
keeps on disk for it.

Through the engine's run (engine.run_flow, on the fake clock of tests/fakeclock.py) with the test blocks of
tests/test_outcomes_engine.py (test.outside: its plan per key "<name>/<what it got>"; "may" begins sending, then fails),
and through the real `taskloom run` where what is tested is the command's own (its terminal, the computer's encoding).

A refused run by hand raises, before a run is recorded, "run #N has what may already have happened, and this run would
do it again:", a line for each block ("  send: <what> at 09:02"; "  item 3, send: ..." in a Loop, the outermost one;
"  line north, send: ..." on a Splitter's line, named by its first block; "  line l1, send: ..." for a Merger's run of
a line, named as the Merger names its lines, or by its number when the flow has fewer lines now), then the flags.
"""

import datetime as dt
import errno
import os
import re
import sys
import time

import pytest
import test_outcomes_hand
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_group_modes import EACH_LINE, LOOP, MANUAL, MERGER, SPLITTER, each_line_flow, failed_entries, home_of, plan, \
    python, rounds, run, runs_of, starts, write_flow
from test_outcomes_engine import ITEMS_IN, finished, items_of, loop, outside, run_outside, sent_between, what, \
    with_outside
from test_outcomes_hand import CHANGED, CHECK, EXIT_FAILED, EXIT_INVALID, EXIT_OK, SOURCES, Unreadable, a_pipe_at_3, \
    cli, copied, copy_block, copy_flow, crashed_while_copying_3, dropped_run, listed, refusal, send_block, sent, start

from taskloom.config import Home
from taskloom.history import History
from tests.test_carry_on import CANCEL, CARRY_ON, right_click_loop
from tests.test_delete_user_block import editor_with
from tests.test_outcomes_editor import answering_in_turn
from tests.test_paths_editor_editing import taskloom as editor_taskloom

mailer = test_outcomes_hand.mailer  # (a fixture of these tests: the mail server, the connection `mailer`)

KEEPER_BLOCK = '''
import json

from taskloom import Block, ports


class Keeper(Block):
    type_id = "test.keeper"
    title = "Keeper"
    description = "A block of the user's own that saves what it got in its working folder, in files named outcome.json."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}

    def run(self, ctx, input=None):
        ctx.new_path("outcome.json").write_text(json.dumps({"saved": input}), encoding="utf-8")
        deeper = ctx.new_path("saved") / "copy" / "outcome.json"
        deeper.parent.mkdir(parents=True)
        deeper.write_text(json.dumps({"saved": input}), encoding="utf-8")
        return {"output": input}
'''


# --- helpers ----------------------------------------------------------------------------------------------------------

def refused(folder, flow, failed: int, **kw) -> list[str]:
    """The lines a run by hand from run `failed` (run_flow's arguments `kw`) is refused with, one for each block that
    may already have done its work; it must be refused so."""
    with pytest.raises(ValueError) as refusal_:
        run_outside(folder, flow, inputs_from=failed, **kw)
    lines = str(refusal_.value).split("\n")
    head = f"run #{failed} has what may already have happened, and this run would do it again:"
    assert lines[0] == head and lines[-1] == CHECK, str(refusal_.value)
    return lines[1:-1]


def names(folder, line: str, where: str, key: str):
    """`line` lists test.outside's run of `key` (at `where`: "send", "item 2, send", ...), at the time it began
    sending (hh:mm)."""
    found = re.fullmatch(re.escape(f"  {where}: {what(key)}") + r" at (\d\d:\d\d)", line)
    assert found, f"{line!r} is not '  {where}: {what(key)} at hh:mm'"
    assert found[1] in {t[:5] for t in sent_between(folder, key)}, (found[1], sent_between(folder, key))


def loop_of(names_: list[str], **settings) -> dict:
    """The start, make (the items `names_`) and each, a Loop over them, its settings `settings`; inside it send."""
    return {**items_of(names_), "each": loop(**settings), "send": outside("send", inside="each", y=100)}


IN_LOOP = [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"]


# --- refused: a block inside a Loop, a block a Merger runs once per line ---------------------------------------------

@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("depth", ["in a Loop", "in a Loop inside a Loop"])
def test_running_a_block_inside_a_loop_on_its_own_is_refused_saying_to_run_from_the_outermost_loop(tmp_path, depth):
    """RL-15, trying again by hand: only send, which is inside the Loop each (or inside a Loop inside each), is refused
    before anything runs, saying to run from each instead; nothing is sent."""
    if depth == "in a Loop":
        flow, sent_ = write_flow(tmp_path, loop_of(["a"]), IN_LOOP), "send/a"
    else:
        flow, sent_ = nested_flow(tmp_path, handled=False), "send/x1"
    first = run_outside(tmp_path, flow)
    assert first.status == "success"

    with pytest.raises(ValueError) as refusal_:
        run_outside(tmp_path, flow, only="send", inputs_from=first.run_id)

    assert str(refusal_.value) == ("send is inside the loop each: running a block inside a loop on its own is not "
                                   "offered yet; run from each instead (it runs again the items that failed or did not "
                                   "run)")
    assert starts(tmp_path) == [sent_]


@pytest.mark.invariant("RL-15")
def test_running_a_block_a_merger_runs_once_per_line_on_its_own_is_refused_saying_to_run_from_the_merger(tmp_path):
    """RL-15, trying again by hand: only work, which the Merger merge (each line as it finishes) runs once per line, is
    refused before anything runs, saying to run from merge instead."""
    flow = each_line_flow(tmp_path, 2)
    first = run(tmp_path, flow)
    assert first.status == "success"

    with pytest.raises(ValueError) as refusal_:
        run(tmp_path, flow, only="work", inputs_from=first.run_id)

    assert str(refusal_.value) == ("work runs once per line of the Merger merge (each line as it finishes): running it "
                                   "on its own is not offered yet; run from merge instead (it runs again the lines' "
                                   "runs that failed or did not run)")
    assert runs_of(tmp_path, "work/i1") == runs_of(tmp_path, "work/i2") == 1


# --- not refused ------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_a_whole_run_from_the_start_block_given_an_earlier_run_is_not_refused_and_sends_again(tmp_path):
    """RL-15: a whole run of the flow never asks, also given the number of a run whose send may have happened (as
    `taskloom run --from manual --inputs-from N` starts one): it runs, and send with it."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["may", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    again = run_outside(tmp_path, flow, trigger="manual", inputs_from=first.run_id)

    assert again.status == "success" and runs_of(tmp_path, "send/r") == 2


@pytest.mark.invariant("RL-15")
def test_running_from_a_block_after_a_handled_send_that_may_have_happened_does_not_ask_about_the_send(tmp_path):
    """RL-15: send may have happened, its error output going to fix; check, after fix, failed. Running from check (it
    and the blocks after it) does not do send again, so it does not ask: check runs, and works."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send"), "fix": python("output = 'h'", x=300),
                                 "check": outside("check", x=600, kind="test.then")},
                      ["manual.start -> make.after", "make.output -> send.input", "send.error -> fix.input",
                       "fix.output -> check.input"])
    plan(tmp_path, {"send/r": ["may"], "check/h": ["fail", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    again = run_outside(tmp_path, flow, run_from="check", inputs_from=first.run_id)

    assert again.status == "success" and starts(tmp_path) == ["send/r", "check/h", "check/h"]


# --- what carrying a Loop on asks about -----------------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_asks_about_the_send_it_would_do_again_and_all_items_about_the_handled_one_too(tmp_path):
    """RL-15: in item 1, send1 may have happened, its error output going to fix; send2, after fix, may have happened
    too, and the item needs you. Carrying the Loop on goes on from send2, so it asks about send2 alone; running all
    its items again does send1 and send2 again, so it asks about both."""
    flow = write_flow(tmp_path, {**items_of(["a"]), "each": loop(),
                                 "send1": outside("send1", inside="each", y=100),
                                 "fix": python("output = 'x'", x=300, y=100, inside="each"),
                                 "send2": outside("send2", x=600, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> send1.input", "send1.error -> fix.input", "fix.output -> send2.input",
                       "send2.output -> each.result"])
    plan(tmp_path, {"send1/a": ["may"], "send2/x": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    carry_on = refused(tmp_path, flow, first.run_id, run_from="each")
    all_items = refused(tmp_path, flow, first.run_id, run_from="each", all_items=True)

    assert len(carry_on) == 1, carry_on
    names(tmp_path, carry_on[0], "item 1, send2", "send2/x")
    assert len(all_items) == 2, all_items
    names(tmp_path, all_items[0], "item 1, send1", "send1/a")
    names(tmp_path, all_items[1], "item 1, send2", "send2/x")
    assert starts(tmp_path) == ["send1/a", "send2/x"]


def nested_flow(folder, handled: bool):
    """make (x) -> each (a Loop); inside it parts (x1) -> inner (a Loop); inside that send. `handled`: inner's error
    output goes to h, whose output is each's item's result, and after (test.then) gets each's results; else inner's
    results are each's item's result."""
    blocks = {**items_of(["x"]), "each": loop(),
              "parts": python("output = [input + '1']", x=0, y=100, inside="each"),
              "inner": {**loop(), "inside": "each", "ui": {"x": 300, "y": 100}},
              "send": outside("send", x=600, y=200, inside="inner")}
    edges = [*ITEMS_IN, "each.item -> parts.input", "parts.output -> inner.items", "inner.item -> send.input",
             "send.output -> inner.result"]
    if handled:
        blocks["h"] = python("output = 'handled'", x=900, y=100, inside="each")
        blocks["after"] = outside("after", x=300, kind="test.then")
        edges += ["inner.error -> h.input", "h.output -> each.result", "each.results -> after.input"]
    else:
        edges.append("inner.results -> each.result")
    return write_flow(folder, blocks, edges)


@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_does_not_ask_about_an_inner_send_of_an_item_that_worked(tmp_path):
    """RL-15: in the outer Loop's only item, the inner Loop's send may have happened; the inner Loop's error output
    took care of it, so the item worked; the block after the Loop failed. Carrying the Loop on keeps that item's
    result and does not send again, so it does not ask: the block after it runs, and works."""
    flow = nested_flow(tmp_path, handled=True)
    plan(tmp_path, {"send/x1": ["may"], "after/handled": ["fail", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and finished(first, "each") == ["success"], finished(first, "each")

    again = run_outside(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert again.status == "success"
    assert starts(tmp_path) == ["send/x1", "after/handled", "after/handled"]


@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_whose_item_needs_you_for_an_inner_send_asks_naming_the_outer_item(tmp_path):
    """RL-15: in the outer Loop's item 1, the inner Loop's send may have happened, and nothing took care of it: carrying
    the outer Loop on is refused, naming item 1 of it and the send."""
    flow = nested_flow(tmp_path, handled=False)
    plan(tmp_path, {"send/x1": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    lines = refused(tmp_path, flow, first.run_id, run_from="each")

    assert len(lines) == 1, lines
    names(tmp_path, lines[0], "item 1, send", "send/x1")
    assert starts(tmp_path) == ["send/x1"]


@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_lists_item_2_before_item_10(tmp_path):
    """RL-15: a Loop over 10 items going on past failures; the sends of items 2 and 10 may have happened. Carrying it on
    is refused, listing item 2, then item 10 (by their numbers, not as text)."""
    flow = write_flow(tmp_path, loop_of([f"a{k}" for k in range(1, 11)], mode="G"), IN_LOOP)
    plan(tmp_path, {"send/a2": ["may"], "send/a10": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    lines = refused(tmp_path, flow, first.run_id, run_from="each")

    assert len(lines) == 2, lines
    names(tmp_path, lines[0], "item 2, send", "send/a2")
    names(tmp_path, lines[1], "item 10, send", "send/a10")


@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_whose_kept_results_were_cut_off_by_a_crash_still_asks(tmp_path):
    """RL-15: item 1's send may have happened; then what the Loop kept of its items was cut off (as when the run process
    dies while writing it). Carrying the Loop on still asks: it is refused, naming item 1."""
    flow = write_flow(tmp_path, loop_of(["a"]), IN_LOOP)
    plan(tmp_path, {"send/a": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"
    kept = home_of(tmp_path).runs_dir / str(first.run_id) / "each" / "outputs.pickle"
    kept.write_bytes(kept.read_bytes()[:len(kept.read_bytes()) // 2])

    lines = refused(tmp_path, flow, first.run_id, run_from="each")

    assert len(lines) == 1, lines
    names(tmp_path, lines[0], "item 1, send", "send/a")


# --- what a line is called --------------------------------------------------------------------------------------------

def splitter_flow(folder):
    """split (a Splitter going on past a failed line) -> north (gives n) -> send, and -> south (gives s); both lines
    joined by join (a Merger, all lines together)."""
    return write_flow(folder, {
        "manual": MANUAL, "split": {"type": SPLITTER, "config": {"lines_run": "one after another", **rounds(mode="G")},
                                    "ui": {"x": -300, "y": 0}},
        "north": python("output = 'n'", x=0, y=-150), "send": outside("send", x=300, y=-150),
        "south": python("output = 's'", x=0, y=150), "join": {"type": MERGER, "config": {}, "ui": {"x": 600, "y": 0}},
    }, ["manual.start -> split.after", "split.lines -> north.input", "north.output -> send.input",
        "send.output -> join.lines", "split.lines -> south.input", "south.output -> join.lines"])


@pytest.mark.invariant("RL-15")
def test_a_splitters_line_whose_send_needs_you_is_listed_by_the_merger_and_running_it_again_names_the_line(tmp_path):
    """RL-15: on the Splitter's line north, send may have happened; the line needs you, south goes on, and the Merger
    passes south's output on and lists the line north as needing you, with what and when. Running from send by hand
    is refused, naming the line by its first block: "line north, send"."""
    flow = splitter_flow(tmp_path)
    plan(tmp_path, {"send/n": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"
    assert first.output("join", "value") == {"south": "s"}, first.output("join", "value")
    entries = failed_entries(first.output("join", "error"), "line")
    assert [e.get("needs_you", "")[:len(what("send/n"))] for e in entries.values()] == [what("send/n")], entries

    lines = refused(tmp_path, flow, first.run_id, run_from="send")

    assert len(lines) == 1, lines
    names(tmp_path, lines[0], "line north, send", "send/n")


def each_line_send_flow(folder, lines: int):
    """Two Splitters one after the other: split1's lines n1, n2 joined by join1 (all lines together), whose value goes
    to split2, whose lines l1 to l<lines> (giving i1, i2, ...) are joined by merge (each line as it finishes, going on
    past a failed one), which runs send once per line."""
    blocks = {"manual": MANUAL,
              "split1": {"type": SPLITTER, "config": {"lines_run": "one after another"}, "ui": {"x": -900, "y": 0}},
              "n1": python("output = 'n1'", x=-600, y=-150), "n2": python("output = 'n2'", x=-600, y=150),
              "join1": {"type": MERGER, "config": {}, "ui": {"x": -300, "y": 0}},
              "split2": {"type": SPLITTER, "config": {"lines_run": "one after another"}, "ui": {"x": 0, "y": 0}},
              **{f"l{k}": python(f"output = 'i{k}'", x=300, y=-300 + 150 * k) for k in range(1, lines + 1)},
              "merge": {"type": MERGER, "config": {"passes_on": EACH_LINE, "at_the_same_time": 1, **rounds(mode="G")},
                        "ui": {"x": 600, "y": 0}},
              "send": outside("send", x=900)}
    edges = ["manual.start -> split1.after", "split1.lines -> n1.input", "split1.lines -> n2.input",
             "n1.output -> join1.lines", "n2.output -> join1.lines", "join1.value -> split2.value",
             *(f"split2.lines -> l{k}.input" for k in range(1, lines + 1)),
             *(f"l{k}.output -> merge.lines" for k in range(1, lines + 1)), "merge.value -> send.input"]
    return write_flow(folder, blocks, edges)


@pytest.mark.invariant("RL-15")
def test_carrying_a_merger_on_names_each_lines_run_that_may_have_happened_by_its_line(tmp_path):
    """RL-15: a Merger set to each line as it finishes runs send once for each of its lines l1 to l3; the runs for l1
    and l3 may have happened. Carrying the Merger on by hand is refused, naming them "line l1, send" and "line l3,
    send" (as the Merger names its lines, not those of the Merger before it)."""
    flow = each_line_send_flow(tmp_path, 3)
    plan(tmp_path, {"send/i1": ["may"], "send/i3": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and runs_of(tmp_path, "send/i2") == 1

    lines = refused(tmp_path, flow, first.run_id, run_from="merge")

    assert len(lines) == 2, lines
    names(tmp_path, lines[0], "line l1, send", "send/i1")
    names(tmp_path, lines[1], "line l3, send", "send/i3")


@pytest.mark.invariant("RL-15")
def test_carrying_a_merger_on_after_its_third_line_was_taken_out_names_that_lines_run_by_its_number(tmp_path):
    """RL-15: as above, then the line l3 is taken out of the flow. Carrying the Merger on by hand is refused, naming the
    run for l1 by its line and the one for the line taken out by its number: "line 3, send"."""
    flow = each_line_send_flow(tmp_path, 3)
    plan(tmp_path, {"send/i1": ["may"], "send/i3": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"
    flow = each_line_send_flow(tmp_path, 2)

    lines = refused(tmp_path, flow, first.run_id, run_from="merge")

    assert len(lines) == 2, lines
    names(tmp_path, lines[0], "line l1, send", "send/i1")
    names(tmp_path, lines[1], "line 3, send", "send/i3")


# --- what a run keeps for it ------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_files_named_outcome_json_that_a_users_block_saves_in_its_working_folder_are_not_taken_for_its_outcome(
        tmp_path):
    """RL-15: keep, a block of the user's own, saves files named outcome.json in its working folder (ctx.new_path),
    one deeper down; send after it may have happened. Running from send by hand is refused naming send alone."""
    home = with_outside(tmp_path)
    (home.blocks_dir / "keeper.py").write_text(KEEPER_BLOCK, encoding="utf-8")
    flow = write_flow(tmp_path, {**items_of("r"), "keep": {"type": "test.keeper", "ui": {"x": -300, "y": 0}},
                                 "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> keep.input", "keep.output -> send.input"])
    plan(tmp_path, {"send/r": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    lines = refused(tmp_path, flow, first.run_id, run_from="send")

    assert len(lines) == 1, lines
    names(tmp_path, lines[0], "send", "send/r")


# --- --no-repeat ------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_with_no_repeat_the_send_left_needs_you_in_the_log_its_event_and_the_run_history_and_the_rest_runs(tmp_path):
    """RL-15: send may have happened. Running from make by hand with --no-repeat runs make; send is not run again: it
    needs you, the Log says so at level ERROR ("needs you: <what> at hh:mm:ss (not run again)"), its event and its
    Run history row say no attempt was made and that error; the block after it does not run."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send"),
                                 "after": outside("after", x=300, kind="test.then")},
                      ["manual.start -> make.after", "make.output -> send.input", "send.output -> after.input"])
    plan(tmp_path, {"send/r": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    again = run_outside(tmp_path, flow, run_from="make", inputs_from=first.run_id, repeat=False)

    assert again.status == "failed"
    assert finished(again, "make") == ["success"] and finished(again, "send") == ["needs you"]
    said = [(e["level"], e["message"]) for e in again.events if e["event"] == "log" and e.get("block") == "send"]
    assert len(said) == 1 and said[0][0] == "ERROR", said
    message = said[0][1]
    assert re.fullmatch(re.escape(f"needs you: {what('send/r')} at ") + r"\d\d:\d\d:\d\d \(not run again\)", message)
    ended = [e for e in again.events if e["event"] == "block_finished" and e.get("block") == "send"]
    assert ended[0].get("attempts") == 0 and ended[0].get("error") == message, ended
    history = History(home_of(tmp_path).history_db)
    try:
        row = history.blocks(again.run_id)["send"]
    finally:
        history.close()
    assert (row["status"], row["attempts"], row["error"]) == ("needs you", 0, message), row
    assert starts(tmp_path) == ["send/r"]


# --- taskloom run: the computer's encoding, its terminal -------------------------------------------------------------

@pytest.mark.invariant("RL-15")
def test_on_a_computer_whose_encoding_is_not_utf_8_running_again_by_hand_still_asks_about_the_email(env, mailer):
    """RL-15: the computer's own encoding is not UTF-8 (plain ASCII here). The mail server took the email "Café" and
    closed without an answer; `taskloom run --from send` is refused, naming "Café" as it is; nothing is sent. (Its
    output is set to UTF-8, and read as UTF-8 here: the test's own Python may not be in UTF-8 mode.)"""
    env.env = {**env.env, "LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0",
               "PYTHONIOENCODING": "utf-8"}
    flow = write_flow(env.root, {"manual": MANUAL, "send": send_block(subject="Café")}, ["manual.start -> send.after"])
    mailer.plan = ["drop"]
    begun = dt.datetime.now()
    cli(env, flow, code=EXIT_FAILED, encoding="utf-8")
    failed_run, ended = env.last_run()[0], dt.datetime.now()
    connections = mailer.connections

    result = cli(env, flow, "--from", "send", "--inputs-from", failed_run, encoding="utf-8")

    lines = refusal(result, failed_run)
    assert len(lines) == 1, lines
    listed(lines[0], "send", sent("Café"), begun, ended)
    assert mailer.connections == connections


def mail_loop(folder, name: str):
    """manual -> make (["Report"]) -> the Loop `name`; inside it send, the email with the item as its subject (as
    tests/test_outcomes_hand.py's mail_loop_flow, the Loop named `name`)."""
    return write_flow(folder, {
        "manual": MANUAL, "make": python("output = ['Report']", inputs=(), x=-600),
        name: {"type": LOOP, "config": {"at_the_same_time": 1, **rounds()}, "ui": {"x": -300, "y": 0}},
        "send": send_block(subject=None, inside=name),
    }, ["manual.start -> make.after", f"make.output -> {name}.items", f"{name}.item -> send.subject",
        f"send.sent -> {name}.result"])


@pytest.mark.invariant("RL-15")
def test_taskloom_run_from_a_loop_renamed_since_the_run_is_refused_saying_there_is_no_block_of_that_name(env, mailer):
    """RL-15: in a run, the email "Report" of the Loop each's item may have been sent; then each is renamed each2.
    `taskloom run --from each --inputs-from <that run>` names no block of the flow now: it is refused as any name of no
    block is, "there is no block named 'each'" (exit code 2), not with a Python error; nothing is sent."""
    flow = mail_loop(env.root, "each")
    failed_run, _, _ = dropped_run(env, mailer, flow, ["drop"])
    connections = mailer.connections
    flow = mail_loop(env.root, "each2")

    result = cli(env, flow, "--from", "each", "--inputs-from", failed_run)

    assert result.returncode == EXIT_INVALID, result.stderr[-3000:]
    assert "error: there is no block named 'each'" in result.stderr.splitlines(), result.stderr[-3000:]
    assert mailer.connections == connections


def two_files(folder):
    (folder / "in").mkdir()
    for name in ("1.csv", "2.csv"):
        (folder / "in" / name).write_text(name, encoding="utf-8")


@pytest.mark.invariant("RL-14")
def test_taskloom_run_of_copy_files_keeping_its_steps_shows_no_python_warning(env):
    """RL-14: Copy Files keeps each file it copied as it goes (for a next try to do only the rest); `taskloom run`
    shows only its own lines for that, no Python warning."""
    two_files(env.root)
    flow = copy_flow(env.root, overwrite=False)

    result = cli(env, flow, code=EXIT_OK)

    assert sorted(p.name for p in (env.root / "out").iterdir()) == ["1.csv", "2.csv"]
    assert not re.search(r"\w*Warning: ", result.stderr), result.stderr[-3000:]


@pytest.mark.invariant("RL-14")
def test_copy_files_copies_a_file_whose_name_is_not_utf_8_and_keeps_it_as_a_step(env):
    """RL-14: in/ holds a file whose name is not UTF-8 (the Latin-1 bytes of "café.csv" on Linux; on Windows a name
    with half a UTF-16 pair), which Copy Files copies as any other, keeping it as a step as it goes: the run works
    and out/ holds it. Skipped where the file system takes UTF-8 names only (macOS)."""
    two_files(env.root)
    name = "caf\udce9.csv"  # (as Python names the bytes caf\xe9.csv on Linux, and the half pair on Windows)
    try:
        (env.root / "in" / name).write_text("three", encoding="utf-8")
    except (OSError, UnicodeEncodeError):
        pytest.skip("this file system takes UTF-8 file names only")
    flow = copy_flow(env.root, overwrite=False)

    result = cli(env, flow)

    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]
    assert sorted(os.listdir(env.root / "out")) == sorted(["1.csv", "2.csv", name])


# --- kept steps: a line a crash cut short, a file another program has open -------------------------------------------

def crashed_while_reading(env, flow, pipe, *args) -> int:
    """`taskloom run <flow> <args>`, its process killed while its copy reads `pipe` (a named pipe the test holds open
    with nothing written, as tests/test_outcomes_hand.py's crashed_while_copying_3): that run."""
    proc, log = start(env, flow, *args)
    end, give_up = None, time.monotonic() + 90
    try:
        while end is None and proc.poll() is None and time.monotonic() < give_up:
            try:  # opens only once copy has the pipe open to read it
                end = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
            except OSError as e:
                if e.errno != errno.ENXIO:  # (ENXIO: no reader yet)
                    raise
                time.sleep(0.02)
    finally:
        proc.kill()
        proc.wait(30)
        if end is not None:
            os.close(end)
    assert end is not None, f"copy never read {pipe.name}:\n" + log.read_text(encoding="utf-8")[-3000:]
    return env.last_run()[0]


@pytest.mark.invariant("RL-14")
@pytest.mark.skipif(sys.platform == "win32", reason="holds the copy with a named pipe (POSIX only)")
def test_carrying_on_twice_after_a_crash_cut_the_last_kept_step_short_copies_only_the_rest(env):
    """P17 (RL-14), twice: Copy Files (Overwrite on) copies in/1.csv to in/5.csv; the computer goes off as it keeps
    the step of 2.csv, so that line is cut short (here: the run process is killed while copy reads 3.csv, and its
    kept steps lose their last 10 bytes). Carrying on by hand copies 2.csv again (its step was lost) and 3.csv, and is
    killed while it reads 4.csv; the sources of 1.csv to 3.csv change since. Carrying on from that run copies 4 and 5
    only: out/1.csv to out/3.csv keep what was copied first."""
    pipe = a_pipe_at_3(env.root)
    flow = copy_flow(env.root, overwrite=True)
    first = crashed_while_copying_3(env, flow, pipe)
    steps = Home(env.home).runs_dir / str(first) / "copy" / "steps.jsonl"
    kept = steps.read_bytes()
    assert kept.count(b"\n") == 2 and kept.endswith(b"\n"), kept  # (1.csv's line, 2.csv's line)
    steps.write_bytes(kept[:-10])
    pipe.unlink()
    (env.root / "in" / "3.csv").write_text("three", encoding="utf-8")
    (env.root / "in" / "4.csv").unlink()
    os.mkfifo(env.root / "in" / "4.csv")
    second = crashed_while_reading(env, flow, env.root / "in" / "4.csv", "--from", "copy", "--inputs-from", first)
    assert copied(env.root) == {"1.csv": "one", "2.csv": "two", "3.csv": "three"}
    (env.root / "in" / "4.csv").unlink()
    (env.root / "in" / "4.csv").write_text("four", encoding="utf-8")
    for name in ("1.csv", "2.csv", "3.csv"):
        (env.root / "in" / name).write_text(CHANGED, encoding="utf-8")

    result = cli(env, flow, "--from", "copy", "--inputs-from", second)

    assert copied(env.root) == SOURCES, result.stdout[-3000:] + result.stderr[-3000:]
    assert result.returncode == EXIT_OK, result.stdout[-3000:] + result.stderr[-3000:]


def waiting_copy_flow(folder):
    """manual -> wait (a Python Code block that waits, at most 60 s, for the file `go` in `folder`) -> copy (Copy
    Files, Overwrite on, in/*.csv to out/)."""
    go = (folder / "go").as_posix()
    wait = python(f"import pathlib, time\ngo = pathlib.Path({go!r})\nend = time.monotonic() + 60\n"
                  "while not go.exists() and time.monotonic() < end:\n    time.sleep(0.05)\noutput = go.exists()",
                  inputs=(), x=-300)
    return write_flow(folder, {"manual": MANUAL, "wait": wait, "copy": copy_block(folder, overwrite=True)},
                      ["manual.start -> wait.after", "wait.output -> copy.after"])


@pytest.mark.invariant("RL-14")
@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps a file another program has open from removal")
def test_on_windows_a_run_whose_earlier_steps_another_program_has_open_works_and_leaves_that_file_empty(env):
    """P16 (RL-14), on Windows: Copy Files failed part way (in/3.csv could not be read; 1.csv and 2.csv copied).
    `taskloom run --from wait` runs copy anew, keeping what it did then as earlier steps in its folder in the new run;
    another program has that file open as copy works, so Windows cannot remove it: the run works, out/ holds the five
    files, and the file is left empty (no step in it for anything to read)."""
    (env.root / "in").mkdir()
    for name, text in SOURCES.items():
        (env.root / "in" / name).write_text(text, encoding="utf-8")
    (env.root / "go").write_text("", encoding="utf-8")
    flow = waiting_copy_flow(env.root)
    locked = Unreadable(env.root / "in" / "3.csv")
    try:
        cli(env, flow, code=EXIT_FAILED)
    finally:
        locked.release()
    first = env.last_run()[0]
    (env.root / "go").unlink()
    runs = Home(env.home).runs_dir
    proc, log = start(env, flow, "--from", "wait", "--inputs-from", first)
    try:
        give_up, earlier = time.monotonic() + 60, None
        while earlier is None and proc.poll() is None and time.monotonic() < give_up:
            earlier = next((p for p in runs.glob("*/copy/earlier.jsonl") if p.parts[-3] != str(first)), None)
            time.sleep(0.02)
        assert earlier is not None, "no earlier steps were kept:\n" + log.read_text(encoding="utf-8")[-3000:]
        with earlier.open("rb") as held:
            (env.root / "go").write_text("", encoding="utf-8")
            code = proc.wait(90)
            left = held.read()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(30)

    assert code == EXIT_OK, log.read_text(encoding="utf-8")[-3000:]
    assert copied(env.root) == SOURCES
    assert left == b"", left


# --- the editor's question before trying again (RL-15) ---------------------------------------------------------------

POSTER_BLOCK = '''
from taskloom import Block, ports
from taskloom.engine import Failed


class Poster(Block):
    type_id = "test.poster"
    title = "Poster"
    description = "A block of the user's own that posts what it gets somewhere; here no answer comes."
    inputs = {"input": ports.Any(required=False)}
    outputs = {"output": ports.Any()}

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx, input=None):
        ctx.began_sending(f"the order {input} may already have been posted")
        raise Failed("no answer came")
'''


POST_LINES = ["each.item -> post.input", "post.output -> each.result"]


@pytest.mark.invariant("RL-15")
def test_carrying_a_loop_on_asks_nothing_about_a_block_inside_it_whose_lines_were_deleted_since(win, qtbot, tmp_path):
    """RL-15, in the editor: the flow manual -> make (["a"]) -> each (a Loop), inside it post (the user's own block
    Poster: it may post its item, and no answer comes) is open in the editor; a run started outside it (`taskloom
    run`, as the scheduler's) leaves item 1 needing you: its post may already have happened. Since, post's lines were
    deleted (Delete): left in the Loop connected to nothing, it is off, and carrying the Loop on does not run it.
    Right-click the Loop > Run from this block on > Carry on asks only that: nothing about doing post again, which
    this run would not do; the run goes on, post not in it."""
    mine = editor_with(qtbot, win, {"poster.py": POSTER_BLOCK})
    tab = mine.open_flow(write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['a']", inputs=(), x=-600),
        "each": {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "post": {"type": "test.poster", "inside": "each", "ui": {"x": -240, "y": 100}},
    }, ["manual.start -> make.after", "make.output -> each.items", *POST_LINES]))
    first = editor_taskloom(mine, "run", tab.doc.path)
    assert first.returncode == EXIT_FAILED, first.stdout[-3000:] + first.stderr[-3000:]
    qtbot.waitUntil(lambda: tab.result_run("each") is not None, timeout=10_000)
    tab.scene.clearSelection()
    for line in tab.scene.edge_items:
        line.setSelected(line.text in POST_LINES)
    tab.view.setFocus()
    QTest.keyClick(tab.view, Qt.Key_Delete)
    assert "post" in tab.doc.blocks and not set(POST_LINES) & set(tab.doc.data["edges"]), tab.doc.data["edges"]

    with answering_in_turn(CARRY_ON, CANCEL) as asked:
        step = right_click_loop(mine, qtbot, tab)

    assert len(asked) == 1 and asked[0]["text"].startswith("each did not finish all its items in run #1"), asked
    assert step.status not in ("refused", None), step
    assert not [line for line in step.log if "[post]" in line], step.log
