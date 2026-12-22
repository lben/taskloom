"""Stage 8c: what mutation testing found unchecked about a block run again after the blocks before it were renamed or
replaced, and about the id line of a block in the flow file (docs/promises/panels-in-context.yaml NB-3, NB-4).

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock) and `taskloom
validate` on the command line. A rename and a replaced block are written into the flow file as the editor saves them
(tests/test_carry_over_renamed.py)."""

import json

import pytest
from test_carry_over_renamed import renamed, replaced
from test_group_modes import MANUAL, home_of, python, run, write_flow

from tests.ports import closed_port


def inputs_said(ran, block: str) -> list[str]:
    """The lines of `block`'s failure report that say what each of its inputs got, by which connection."""
    return [line.strip() for event in ran.events if event["event"] == "log" and event.get("block") == block
            for line in event["message"].splitlines() if " ← " in line]


@pytest.mark.invariant("NB-4")
def test_a_block_that_fails_alone_after_the_block_before_it_was_renamed_says_its_input_came_from_it_by_its_new_name(
        tmp_path):
    """fetch feeds clean, which fails. You rename fetch to load and run clean alone, with the inputs of that run: it
    fails again, and its report says its input came by load.output with what fetch gave. Run alone once more, with the
    inputs of that run, it says the same."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "fetch": python("output = 'fetched'", inputs=(), x=-300),
                                 "clean": python("raise ValueError('no good')")},
                      ["manual.start -> fetch.after", "fetch.output -> clean.input"])
    first = run(tmp_path, flow)
    renamed(flow, "fetch", "load")

    alone = run(tmp_path, flow, only="clean", inputs_from=first.run_id)
    again = run(tmp_path, flow, only="clean", inputs_from=alone.run_id)

    assert [inputs_said(ran, "clean") for ran in (first, alone, again)] == [
        ["input ← fetch.output: fetched"], ["input ← load.output: fetched"], ["input ← load.output: fetched"]]


@pytest.mark.invariant("NB-4")
def test_a_block_with_a_list_of_inputs_that_fails_alone_after_one_was_renamed_says_where_each_came_from(tmp_path):
    """a and b both feed the body of a Send Email without a subject, which gets them as a list and fails. You run it
    alone, rename a to first and run it alone again, with the inputs of the run before: its report says what came by
    first.output and by b.output."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "a": python("output = 'A'", inputs=(), x=-300),
                                 "b": python("output = 'B'", inputs=(), x=-300, y=200),
                                 "mail": {"type": "email.send",
                                          "config": {"connection": "mailbox", "to": ["ana@example.com"]}}},
                      ["manual.start -> a.after", "manual.start -> b.after", "a.output -> mail.body",
                       "b.output -> mail.body"])
    home_of(tmp_path).root.joinpath("connections.yaml").write_text(  # (never reached: it fails before it sends)
        f"mailbox:\n  kind: smtp\n  host: 127.0.0.1\n  port: {closed_port()}\n", encoding="utf-8")
    first = run(tmp_path, flow)
    alone = run(tmp_path, flow, only="mail", inputs_from=first.run_id)
    renamed(flow, "a", "first")

    again = run(tmp_path, flow, only="mail", inputs_from=alone.run_id)

    assert [inputs_said(ran, "mail") for ran in (alone, again)] == [
        ["body ← a.output: A", "body ← b.output: B"], ["body ← first.output: A", "body ← b.output: B"]]


@pytest.mark.invariant("NB-4")
def test_a_block_run_alone_after_a_block_before_it_was_replaced_gets_what_it_got_then_under_the_same_names(tmp_path):
    """orders and prices both feed report, whose Python Code gets them as one input by the block they came from. You
    run report alone, then delete orders and put a new block in its place, which gets its name, and run report alone
    again, with the inputs of the run before: it gets what it got there, under the names it had there."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "orders": python("output = 'ordered'", inputs=(), x=-300),
                                 "prices": python("output = 'priced'", inputs=(), x=-300, y=200),
                                 "report": python("output = input")},
                      ["manual.start -> orders.after", "manual.start -> prices.after", "orders.output -> report.input",
                       "prices.output -> report.input"])
    first = run(tmp_path, flow)
    alone = run(tmp_path, flow, only="report", inputs_from=first.run_id)
    replaced(flow, "orders", python("output = 'new'", inputs=(), x=-300))

    again = run(tmp_path, flow, only="report", inputs_from=alone.run_id)

    assert again.status == "success" and again.output("report", "output") == {"orders": "ordered", "prices": "priced"}


@pytest.mark.invariant("NB-4")
def test_a_block_run_alone_after_every_block_was_renamed_gets_its_input(tmp_path):
    """manual starts fetch, which feeds clean. You rename all three and run the last alone, with the inputs of the run
    before: it runs, with what fetch gave there."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "fetch": python("output = 'fetched'", inputs=(), x=-300),
                                 "clean": python("output = input + ', cleaned'")},
                      ["manual.start -> fetch.after", "fetch.output -> clean.input"])
    first = run(tmp_path, flow)
    for old, new in (("manual", "start"), ("fetch", "load"), ("clean", "tidy")):
        renamed(flow, old, new)

    alone = run(tmp_path, flow, only="tidy", inputs_from=first.run_id)

    assert alone.status == "success" and alone.output("tidy", "output") == "fetched, cleaned"


@pytest.mark.invariant("NB-3")
def test_a_block_written_by_hand_in_place_of_a_renamed_one_gets_none_of_its_results(tmp_path):
    """fetch, renamed load, ran and fed clean. You delete load and write a new block named load by hand, without an
    id line, and run clean alone with the inputs of a run in which clean did not run: it gets nothing of what the old
    load gave there."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "fetch": python("output = 'fetched'", inputs=(), x=-300)},
                      ["manual.start -> fetch.after"])
    renamed(flow, "fetch", "load")
    first = run(tmp_path, flow)
    assert first.output("load", "output") == "fetched"
    write_flow(tmp_path, {"manual": MANUAL, "load": python("output = 'new'", inputs=(), x=-300),
                          "clean": python("output = input + ', cleaned'")},
               ["manual.start -> load.after", "load.output -> clean.input"])

    with pytest.raises(ValueError) as refused:
        run(tmp_path, flow, only="clean", inputs_from=first.run_id)

    assert "fetched" not in str(refused.value)


def may_have_happened(tmp_path, run_id: int, block: str):
    """What `block` kept in run `run_id` as the run leaves it when its POST went out and no answer came."""
    kept = home_of(tmp_path).runs_dir / str(run_id) / block / "outcome.json"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps({"outcome": "may have happened", "what": "POST /orders", "at": "2026-11-20T09:02:00"}),
                    encoding="utf-8")


@pytest.mark.invariant("NB-1")
def test_a_block_written_by_hand_in_place_of_a_renamed_one_is_not_asked_about_what_that_one_may_have_done(tmp_path):
    """fetch, renamed load, ran, and what it sent may have happened. You delete load, write a new block named load by
    hand, without an id line, and run it alone with the inputs of that run: it runs, without asking whether to do
    again what the old one may have done."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "fetch": python("output = 'fetched'", inputs=(), x=-300)},
                      ["manual.start -> fetch.after"])
    renamed(flow, "fetch", "load")
    first = run(tmp_path, flow)
    may_have_happened(tmp_path, first.run_id, "load")
    write_flow(tmp_path, {"manual": MANUAL, "load": python("output = 'new'", inputs=(), x=-300)},
               ["manual.start -> load.after"])

    alone = run(tmp_path, flow, only="load", inputs_from=first.run_id)

    assert alone.status == "success" and alone.output("load", "output") == "new"


@pytest.mark.invariant("NB-3")
def test_a_block_deleted_and_brought_back_is_asked_about_what_it_may_have_done_in_a_run_that_carried_on_meanwhile(
        tmp_path):
    """post, other and fetch ran; what post sent may have happened. You rename fetch load, delete post, and run other
    alone with the inputs of that run; then Undo brings post back, and you run it alone with the inputs of the run
    without it: Taskloom refuses until you say whether to do again what it may have done, naming it."""
    blocks = {"manual": MANUAL, "post": python("output = 'sent'", inputs=(), x=-300),
              "other": python("output = 'other'", inputs=(), x=-300, y=200),
              "fetch": python("output = 'fetched'", inputs=(), x=-300, y=400)}
    edges = ["manual.start -> post.after", "manual.start -> other.after", "manual.start -> fetch.after"]
    flow = write_flow(tmp_path, blocks, edges)
    first = run(tmp_path, flow)
    may_have_happened(tmp_path, first.run_id, "post")
    now = {**{b: spec for b, spec in blocks.items() if b != "fetch"}, "load": {**blocks["fetch"], "id": "fetch"}}
    write_flow(tmp_path, {b: spec for b, spec in now.items() if b != "post"}, [edges[1], "manual.start -> load.after"])
    without = run(tmp_path, flow, only="other", inputs_from=first.run_id)
    write_flow(tmp_path, now, [*edges[:2], "manual.start -> load.after"])

    with pytest.raises(ValueError) as refused:
        run(tmp_path, flow, only="post", inputs_from=without.run_id)

    assert "may already have happened" in str(refused.value) and "POST /orders at 09:02" in str(refused.value)


def validated(env, blocks: str):
    flow = env.root / "flow.yaml"
    flow.write_text(f"blocks:\n{blocks}", encoding="utf-8")
    return env.taskloom("validate", flow)


@pytest.mark.invariant("NB-3")
@pytest.mark.parametrize("line, problem", [
    ("  a: just text\n", "blocks.a: needs a 'type'"),
    ("  a: {type: logic.wait, config: {seconds: 0}, id: two words}\n", "blocks.a: id must be text of letters"),
    ("  a: {type: logic.wait, config: {seconds: 0}, id: 5}\n", "blocks.a: id must be text of letters")],
    ids=["a block that is only text", "an id with a space", "an id that is a number"])
def test_validate_says_what_is_wrong_with_a_blocks_part_or_its_id_line(env, line, problem):
    """A flow file whose block is only a line of text, or whose id line is not letters, digits, _ and -: `taskloom
    validate` refuses it, saying what is wrong, without a traceback."""
    result = validated(env, line)

    assert result.returncode == 2 and problem in result.stderr and "Traceback" not in result.stderr, result.stderr

