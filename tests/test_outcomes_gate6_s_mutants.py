"""Stage 7b, gate 6: running from a block on, carrying a Loop on, and a Loop's failed item holding a password in a pair
(docs/promises/reruns.yaml RR-8, docs/promises/reliable-io.yaml RL-2 and RL-17), checked where outcomes' mutation run
found the tests silent (the blocks that come after a block, and a password hidden inside a pair).

Running from a block on runs it and every block after it (the guide: "that block and every block after it run"),
whatever the order of the connections in the flow file; on a flow with a connection to a block it no longer holds, it
is refused naming that connection (the guide: a run is refused "for a problem with the flow's connections"). Carrying
a Loop on runs each item that did not finish from the block where it stopped (RL-17). A Loop going on with the others
lists its failed items on its error output (RL-2): an item's pair (or set, frozenset) holding a password as it was,
the password as ***. How a block inside a Loop ended over its items is told with what came into it and what it gave for
the last item to end (docs/promises/run-values.yaml RH-1).

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock), with the test
blocks of tests/test_group_modes.py (test.step, its plan per key "<block>/<what it got>": "fail" or "ok") and of
tests/test_outcomes_engine.py (test.outside: "nothing" did nothing and failed), each noting its runs in a journal; and
through `taskloom run` on the command line."""

import pytest
import yaml
from test_group_modes import MANUAL, block_statuses, failed_list, loop_flow, plan, python, run, starts, write_flow
from test_outcomes_engine import run_outside
from test_outcomes_gate6_q_mutants import pair_logins_flow
from test_outcomes_hand import EXIT_INVALID, cli


@pytest.mark.invariant("RR-8")
def test_running_from_a_block_runs_the_blocks_after_it_also_when_their_connection_comes_first_in_the_flow_file(
        tmp_path):
    """RR-8 (and the guide: Run from this block on runs "that block and every block after it"): tag reads tag.txt ->
    mark (adds "!") -> write (writes what it got in out.txt). The flow file lists the connection from mark to write
    before the one from tag to mark, as when mark -> write was drawn first. After a run with tag.txt "one", tag.txt
    becomes "two", and running from tag with the inputs of that run runs tag, mark and write: out.txt says "two!"."""
    tag, out = tmp_path / "tag.txt", tmp_path / "out.txt"
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "tag": python(f"output = open({str(tag)!r}, encoding='utf-8').read()", inputs=(), x=-600),
        "mark": python("output = input + '!'", x=-300),
        "write": python(f"open({str(out)!r}, 'w', encoding='utf-8').write(input)\noutput = input"),
    }, ["mark.output -> write.input", "manual.start -> tag.after", "tag.output -> mark.input"])
    tag.write_text("one", encoding="utf-8")
    first = run(tmp_path, flow)
    assert first.status == "success" and out.read_text(encoding="utf-8") == "one!"
    tag.write_text("two", encoding="utf-8")

    again = run(tmp_path, flow, run_from="tag", inputs_from=first.run_id)

    assert out.read_text(encoding="utf-8") == "two!"
    statuses = block_statuses(tmp_path, again.run_id)
    assert [statuses.get(b) for b in ("tag", "mark", "write")] == ["success"] * 3, statuses


@pytest.mark.invariant("RR-8")
def test_running_from_a_block_connected_to_a_block_no_longer_in_the_flow_is_refused_naming_the_connection(env):
    """RR-8, and the guide (a run is refused "for a problem with the flow's connections"): tag gives to gone, a block
    since taken out of the flow file, whose connection is still there. `taskloom run --from tag` is refused before
    anything runs, naming the connection: "error: edge tag.output -> gone.input: unknown block" (exit code 2)."""
    flow = write_flow(env.root, {"manual": MANUAL, "tag": python("output = 'one'", inputs=(), x=-600)},
                      ["manual.start -> tag.after", "tag.output -> gone.input"])

    r = cli(env, flow, "--from", "tag", code=EXIT_INVALID)

    assert "error: edge tag.output -> gone.input: unknown block" in r.stderr, r.stderr


@pytest.mark.invariant("RL-17")
def test_carrying_a_loop_on_runs_a_failed_item_from_the_block_where_it_stopped_not_its_block_that_worked(tmp_path):
    """RL-17 ("carry on, running only the items that did not finish, each from the block where it stopped"): a Loop
    over i1 to i3, going on with the others; inside it fetch -> save. Item 2's save fails in run 1, after its fetch
    worked. Running from the Loop with the inputs of that run (carrying it on) runs only item 2's save, which works
    then: not item 2's fetch, which keeps its result, nor items 1 and 3; the Loop passes on all three results."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], inner=("fetch", "save"), mode="G")
    plan(tmp_path, {"save/i2": ["fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    assert starts(tmp_path) == ["fetch/i1", "save/i1", "fetch/i2", "save/i2", "fetch/i3", "save/i3"]

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path)[6:] == ["save/i2"]
    assert again.status == "success" and again.output("each", "results") == ["i1", "i2", "i3"]


PAIR = "('app', secret('app.pw'))"  # pair_logins_flow's login holding the stored password


def reported_failed_items(folder, login: str) -> list[dict]:
    """pair_logins_flow with item b's login written as `login` (holding the stored password app.pw), its send doing
    nothing and failing, and report connected to the Loop's error output: the failed items report got."""
    flow = pair_logins_flow(folder, password_to="b")
    written = yaml.safe_load(flow.read_text(encoding="utf-8"))
    written["blocks"]["make"]["config"]["code"] = written["blocks"]["make"]["config"]["code"].replace(PAIR, login)
    written["blocks"]["report"] = python("output = input", x=600, y=300)
    written["edges"].append("each.error -> report.input")
    flow.write_text(yaml.safe_dump(written, sort_keys=False), encoding="utf-8")
    plan(folder, {"send/b": ["nothing"]})
    return failed_list(run_outside(folder, flow).output("report", "output"))


@pytest.mark.invariant("RL-2")
def test_a_loop_lists_a_failed_item_holding_a_password_in_a_pair_on_its_error_output_with_only_the_password_hidden(
        tmp_path):
    """RL-2 ("a list of the failed items with their errors goes out on its error output, so a flow can use the good
    part and report the bad part"): a Loop over logins (to a and to b), going on with the others; item b's login is
    the pair ("app", the stored password app.pw), and its send did nothing and failed. report, connected to the Loop's
    error output, gets item b as it was, but its password as ***: {"to": "b", "login": ("app", "***")}."""
    listed = reported_failed_items(tmp_path, PAIR)

    assert [(e["index"], e["item"]) for e in listed] == [(2, {"to": "b", "login": ("app", "***")})], listed


@pytest.mark.invariant("RL-2")
@pytest.mark.parametrize("kind", [set, frozenset])
def test_a_loop_lists_a_failed_item_holding_a_password_in_a_set_on_its_error_output_with_only_the_password_hidden(
        tmp_path, kind):
    """RL-2, as above, with item b's login the set (or frozenset) of "app" and the stored password app.pw: report gets
    item b with its login still a set (or frozenset) holding "app", and the password as ***."""
    listed = reported_failed_items(tmp_path, f"{kind.__name__}(['app', secret('app.pw')])")

    assert [(e["index"], e["item"]) for e in listed] == [(2, {"to": "b", "login": kind({"app", "***"})})], listed
    assert type(listed[0]["item"]["login"]) is kind, listed


@pytest.mark.invariant("RH-1")
def test_how_a_block_in_a_loop_ended_over_its_items_is_told_with_what_came_in_and_went_out_for_the_last_item(tmp_path):
    """RH-1 ("In a Loop: the last item to end, and it says so"): a Loop over i1 and i2; inside it work gives on what it
    gets. Once both ended, whoever follows the run (its record, the editor) is told how work ended over the items, with
    what came into it and what it gave for i2, the last to end."""
    ran = run(tmp_path, loop_flow(tmp_path, ["i1", "i2"]))

    [told] = [e for e in ran.events if e["event"] == "block_finished" and e["block"] == "work" and "items" in e]
    assert told["items"]["last"] == "[item 2/2]", told
    assert (told.get("inputs"), told.get("outputs")) == ("input: i2", "output: i2"), told
