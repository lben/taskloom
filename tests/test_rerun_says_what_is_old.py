"""Carrying a Loop on, or a Merger that passes on each line as it finishes, keeps the items (the lines' runs) that
finished, also when a block outside it gave something else since. Taskloom says so: in the question before it, in the
Log and in the terminal, and on the canvas, each time with what to do to make them new; and doing that works.

The flows are those of tests/test_everyday_mutants_engine.py: the Loop per_region, and the Merger merge, run fetch, then
check, once for each item or line; fetch also takes rates, from outside; report writes what comes out of all of them.
Each block reads what it gives from <block>.json; check fails for the item N while a file no_N exists.
"""

import json
import os
import pickle
import shutil

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests import test_outcomes_editor  # noqa: E402
from tests.test_api_request import request  # noqa: E402
from tests.test_carry_on import CANCEL, CARRY_ON, GO_ON, RUN_ALL  # noqa: E402
from tests.test_everyday_mutants_engine import (both, by_line, connect, give, looped,  # noqa: E402
                                                looped_over_a_typed_list, looped_until_one_fails, nested, ran_since,
                                                what_came_out)
from tests.test_group_modes import plan, starts  # noqa: E402
from tests.test_group_modes import python as code, write_flow as flow_of_items  # noqa: E402
from tests.test_load_state import ENTER, load_state  # noqa: E402
from tests.test_loop_container import MANUAL, inside, make, render  # noqa: E402
from tests.test_loop_container import python as placed  # noqa: E402
from tests.test_outcomes_editor import NO, YES, answering_in_turn, asks_to_send_again, minutes, now  # noqa: E402
from tests.test_outcomes_engine import ITEMS_IN, items_of, loop, outside, run_outside  # noqa: E402
from tests.test_outcomes_hand_mutants import names, refused as asked_first  # noqa: E402
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_python_default_output import assert_succeeded, logs, python, report, run, write_flow  # noqa: E402
from tests.test_paths_editor_running import eventually, start_elsewhere, stop_elsewhere  # noqa: E402
from tests.test_rerun_carries_on import RUN_ON, RUN_ONLY, choose, open_from_history, run_now, under  # noqa: E402
from tests.test_rerun_carries_on import write_flow as editor_flow  # noqa: E402
from tests.test_rerun_old_and_kept import hover, preview_label  # noqa: E402
from taskloom.table import Table  # noqa: E402

shop = test_outcomes_editor.shop  # (a fixture of these tests: the web API posted to)

KEEP = "of them keep results made with what rates gave before it ran again in run #2"
ONE_KEEPS = "1 of them keeps results made with what rates gave before it ran again in run #2"
ALL_AGAIN = ": run all again (--all-items) to make them with the new"
FROM_RATES = ": run from rates to make them with the new"


# --- the terminal and the Log -----------------------------------------------------------------------------------------

def first_line(env, run_id: int, group: str) -> str:
    """What the Log says of the items as `group` starts in run `run_id`."""
    return next(line for line in logs(env, run_id, group) if " at the same time" in line)


def rates_again(env, flow_of, fails=(2,), rate=20, changes=()):
    """Run #1 of the flow, in which the items `fails` failed (the cause is gone since); then you make the `changes`,
    and rates, run on its own (#2), gives `rate` in place of 10. The flow."""
    give(env, regions=[1, 2, 3], others=[1, 5, 3], sales=1, costs=2, rates=10)
    for item in fails:
        (env.root / f"no_{item}").touch()
    blocks, edges = flow_of()
    run(env, write_flow(env, blocks, edges))
    for item in fails:
        (env.root / f"no_{item}").unlink()
    for change in changes:
        change(blocks, edges)
    give(env, rates=rate)
    flow = write_flow(env, blocks, edges)
    assert_succeeded(env, *run(env, flow, "--only", "rates", "--inputs-from", "1"))
    ran_since(env)
    return flow


CHANGED_LIST = connect("regions.output -> per_region.items", "others.output -> per_region.items")


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("flow_of, start, fails, changes, says, anew", [
    pytest.param(looped, "per_region", [2], (), f"2 {KEEP}{ALL_AGAIN}", "--from per_region --all-items", id="a Loop"),
    pytest.param(looped, "per_region", [], (), f"3 {KEEP}{ALL_AGAIN}", "--from per_region --all-items",
                 id="a Loop that finished"),
    pytest.param(looped_over_a_typed_list, "per_region", [2], (), f"2 {KEEP}{ALL_AGAIN}",
                 "--from per_region --all-items", id="a Loop over a typed list"),
    pytest.param(looped, "per_region", [], (CHANGED_LIST,), f"2 {KEEP}{ALL_AGAIN}", "--from per_region --all-items",
                 id="only the items still in the list"),
    pytest.param(nested, "outer", [], (), f"{ONE_KEEPS}{ALL_AGAIN}", "--from outer --all-items",
                 id="a Loop in a Loop"),
    pytest.param(by_line, "merge", [2], (), f"{ONE_KEEPS}{FROM_RATES}", "--from rates", id="a Merger"),
])
def test_carrying_on_says_in_the_log_what_it_keeps_that_is_old_and_how_to_make_it_new(
        env, flow_of, start, fails, changes, says, anew):
    """Item 2 fails, or none does. Then rates, which each item takes from outside, gives another number, and you carry
    on from the Loop or the Merger: what finished keeps its results, made with the old number, and the Log says how
    many do, whose number it was, and what to type to make them new. (Item 2 runs from the start, with the new one.)
    Typing that gives what the whole flow gives."""
    flow = rates_again(env, flow_of, fails, changes=changes)

    _, carried, status = run(env, flow, "--from", start, "--inputs-from", "2")

    assert status == "success" and first_line(env, carried, start).endswith(f"; {says}"), report(env, carried)
    what_came_out(env, carried, status)
    followed = what_came_out(env, *run(env, flow, *anew.split(), "--inputs-from", carried)[1:])
    assert followed == what_came_out(env, *run(env, flow)[1:])
    assert " of them keep" not in "".join(logs(env, carried + 1, start))


def also_tax(blocks: dict, edges: list):
    """check takes tax too, from outside."""
    blocks["tax"] = python("import json\noutput = json.load(open('tax.json'))", ())
    blocks["check"]["config"]["inputs"] = ["input", "tax"]
    blocks["check"]["config"]["code"] += " + [tax]"
    edges += ["manual.start -> tax.after", "tax.output -> check.tax"]


@pytest.mark.invariant("RR-2")
def test_when_two_blocks_ran_again_the_log_names_both_and_running_from_the_one_it_says_makes_all_new(env):
    """The runs of a Merger's lines take rates and tax from outside. Both ran again, each on its own, and gave another
    number: the Log names both, and running from the one it says to run from makes every line's run with both new
    numbers."""
    def with_tax():
        blocks, edges = by_line()
        also_tax(blocks, edges)
        return blocks, edges

    give(env, tax=1)
    flow = rates_again(env, with_tax)
    give(env, tax=2)
    assert_succeeded(env, *run(env, flow, "--only", "tax", "--inputs-from", "2"))

    _, carried, status = run(env, flow, "--only", "merge", "--inputs-from", "3")

    assert first_line(env, carried, "merge").endswith(
        f"; {ONE_KEEPS} or tax gave before it ran again in run #3{FROM_RATES}"), report(env, carried)
    what_came_out(env, carried, status)
    followed = what_came_out(env, *run(env, flow, "--from", "rates", "--inputs-from", carried)[1:])
    assert followed == what_came_out(env, *run(env, flow)[1:]) and followed[2]["sales"] == [1, 20, "old", 2]


def forget_what_it_was_made_of(env):
    """Run #2 as an older version of Taskloom kept it: without what each item's result was made of."""
    for path in (env.home / "runs" / "2").rglob("outputs.pickle"):
        kept = pickle.loads(path.read_bytes())
        path.write_bytes(pickle.dumps({name: value for name, value in kept.items() if name != "__made__"}))


def rates_only_before_it(blocks: dict, edges: list):
    """fetch runs after rates and takes a number you typed, not what rates gives."""
    blocks["fetch"]["inputs"]["rate"] = {"type": "int", "value": 10}
    edges[edges.index("rates.output -> fetch.rate")] = "rates.output -> fetch.after"


def rates_gives_a_table(blocks: dict, edges: list):
    """rates gives a table with its number, which fetch reads."""
    blocks["rates"] = python("import json\nimport polars as pl\n"
                             "output = pl.DataFrame({'rate': [json.load(open('rates.json'))]})", ())
    blocks["fetch"]["config"]["code"] = "rate = rate.scan().collect()['rate'][0]\n" + blocks["fetch"]["config"]["code"]


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("once_more", [False, True], ids=["cleaned up last", "rates ran once more since"])
def test_what_is_kept_is_said_to_be_old_also_once_the_run_it_was_made_in_was_cleaned_up(env, once_more):
    """Run #1's files are gone (cleaned up since). What rates gave there cannot be compared with what it gives now, so
    the Log says that the items kept are made with what it gave before."""
    flow = rates_again(env, looped)
    shutil.rmtree(env.home / "runs" / "1")
    if once_more:
        assert_succeeded(env, *run(env, flow, "--only", "rates", "--inputs-from", "2"))

    _, carried, status = run(env, flow, "--from", "per_region", "--inputs-from", "3" if once_more else "2")

    says = f"; 2 {KEEP.replace('#2', '#3') if once_more else KEEP}{ALL_AGAIN}"
    assert status == "success" and first_line(env, carried, "per_region").endswith(says), report(env, carried)


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("flow_of, start", [(looped, "per_region"), (by_line, "merge")])
@pytest.mark.parametrize("rate, before", [
    pytest.param(10, None, id="gave the same again"),
    pytest.param(10, rates_gives_a_table, id="gave the same table again"),
    pytest.param(20, forget_what_it_was_made_of, id="a run of an older version"),
    pytest.param(20, rates_only_before_it, id="nothing taken from it"),
])
def test_carrying_on_says_nothing_is_old_when_nothing_is_or_it_is_not_known(env, flow_of, start, rate, before):
    """rates ran again on its own, and gave the same number; or it gave another one, but the items only wait for it; or
    the run is one of a version of Taskloom that did not note what an item was made of. Carrying on tells which items
    keep their results, and says of none that it is old."""
    def flow():
        blocks, edges = flow_of()
        if before in (rates_only_before_it, rates_gives_a_table):
            before(blocks, edges)
        return blocks, edges

    path = rates_again(env, flow, rate=rate)
    if before is forget_what_it_was_made_of:
        before(env)

    _, carried, status = run(env, path, "--from", start, "--inputs-from", "2")

    assert status == "success" and first_line(env, carried, start).endswith("they succeeded" if start == "per_region"
                                                                            else "sales"), report(env, carried)


@pytest.mark.invariant("RR-2")
def test_when_a_block_gives_again_what_it_gave_two_runs_ago_nothing_kept_is_said_to_be_old(env):
    """rates gave 10, on its own 20, and on its own again 10: the items kept are made with what it gives now."""
    flow = rates_again(env, looped)
    give(env, rates=10)
    assert_succeeded(env, *run(env, flow, "--only", "rates", "--inputs-from", "2"))

    _, carried, status = run(env, flow, "--from", "per_region", "--inputs-from", "3")

    assert status == "success" and first_line(env, carried, "per_region").endswith("where they succeeded"), report(
        env, carried)


@pytest.mark.invariant("RR-2")
def test_when_only_the_list_changed_nothing_kept_is_said_to_be_old(env):
    """regions ran again and gave one item more. The three that were there keep their results, and are what the whole
    flow gives: only the new one runs, and nothing is said to be old."""
    flow = rates_again(env, looped, fails=(), rate=10)
    give(env, regions=[1, 2, 3, 4])
    assert_succeeded(env, *run(env, flow, "--only", "regions", "--inputs-from", "2"))
    ran_since(env)

    _, carried, status = run(env, flow, "--from", "per_region", "--inputs-from", "3")

    assert (status, ran_since(env)) == ("success", both(4)), report(env, carried)
    assert first_line(env, carried, "per_region").endswith("where they succeeded"), report(env, carried)


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("rate", [10, 20])
def test_running_only_a_loop_that_finished_runs_every_item_again(env, rate):
    """Every item of the Loop finished. rates runs again, and you run only the Loop: nothing is left to carry on, so
    every item runs again, unasked, with what rates gives now."""
    flow = rates_again(env, looped, fails=(), rate=rate)

    _, alone, status = run(env, flow, "--only", "per_region", "--inputs-from", "2")

    assert (status, ran_since(env)) == ("success", both(1, 2, 3)), report(env, alone)
    assert first_line(env, alone, "per_region") == "3 items, 1 at the same time"
    assert_succeeded(env, *run(env, flow, "--only", "report", "--inputs-from", alone))
    assert what_came_out(env, alone + 1, "")[2] == [[n, rate, "old"] for n in (1, 2, 3)]


@pytest.mark.invariant("RL-15")
def test_running_only_a_loop_that_finished_asks_before_it_sends_again_what_may_have_been_sent(tmp_path):
    """Every item finished; in item 1, send may have been sent, and its error output went on to fix. Running only the
    Loop runs every item again, so it is refused first, naming that send; with --no-repeat item 1 is left as it is,
    needing you, and only b is sent."""
    flow = flow_of_items(tmp_path, {**items_of(["a", "b"]), "each": loop(mode="G"),
                                    "send": outside("send", inside="each", y=100),
                                    "fix": code("output = 'x'", x=300, y=100, inside="each")},
                         [*ITEMS_IN, "each.item -> send.input", "send.error -> fix.input",
                          "fix.output -> each.result"])
    plan(tmp_path, {"send/a": ["may", "ok"], "send/b": ["ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "success" and starts(tmp_path) == ["send/a", "send/b"]

    lines = asked_first(tmp_path, flow, first.run_id, only="each")

    assert len(lines) == 1, lines
    names(tmp_path, lines[0], "item 1, send", "send/a")
    left = run_outside(tmp_path, flow, only="each", inputs_from=first.run_id, repeat=False)
    assert left.status == "failed" and starts(tmp_path) == ["send/a", "send/b", "send/b"]


# --- the editor -------------------------------------------------------------------------------------------------------

def gives(folder, **values):
    for block, value in values.items():
        (folder / f"{block}.json").write_text(json.dumps(value), encoding="utf-8")


def reported(folder):
    """What report wrote."""
    return json.loads((folder / "report.json").read_text(encoding="utf-8"))


def rates_alone(win, qtbot, folder, flow_of, fails=True, rate=20, params=None):
    """Run now (#1), in which item 2 failed (`fails`; the cause is gone since); then rates, run on its own (#2), gives
    `rate` in place of 10. The tab. `params`: the flow's parameters."""
    gives(folder, regions=[1, 2, 3], others=[], sales=1, costs=2, rates=10)
    if fails:
        (folder / "no_2").touch()
    path = editor_flow(folder, *flow_of())
    if params is not None:
        path.write_text(path.read_text(encoding="utf-8") + yaml.safe_dump({"params": params}), encoding="utf-8")
    tab = win.open_flow(path)
    first = run_now(win, qtbot, tab)
    assert (first.run, first.status) == (1, "failed" if fails else "success"), first
    (folder / "no_2").unlink(missing_ok=True)
    gives(folder, rates=rate)
    assert choose(win, qtbot, tab, "rates", RUN_ONLY).status == "success"
    return tab


def old_ones(win, tab) -> list[str]:
    """The blocks marked old on the canvas; Data preview says the same of each."""
    old = [block for block in tab.doc.blocks if under(tab, block).startswith("old · ")]
    assert [block for block in tab.doc.blocks if "(old)" in preview_label(win, tab, block)] == old
    return old


AT_ONCE, LOADED, TERMINAL = "at once", "its state loaded", "run from a terminal"
OLD = ("Old: made with what rates gave before it ran again (run #2). Right-click {} → Run from this block on (Run all "
       "again if it asks) to make it with the new.")


@pytest.mark.invariant("RR-2")
@pytest.mark.invariant("RL-17")
def test_the_question_before_carrying_on_says_how_many_items_are_made_with_what_a_block_gave_before(
        win, qtbot, tmp_path):
    """Item 2 fails; then rates gives another number, and you run from the Loop. The question says that the two that
    finished keep results made with the old number, and that Run all again makes them with the new. Enter still carries
    on, and the Log says what it kept."""
    tab = rates_alone(win, qtbot, tmp_path, looped)

    with answering_in_turn(ENTER) as asked:
        step = choose(win, qtbot, tab, "per_region", RUN_ON)

    assert len(asked) == 1 and asked[0]["default"] == CARRY_ON, asked
    assert (f"2 of 3 done, 1 failed, 0 stopped, 0 not run. 2 {KEEP}. Run all again makes them with the new. "
            "Carry on runs only") in asked[0]["text"], asked[0]["text"]
    assert step.status == "success" and f"2 {KEEP}{ALL_AGAIN}" in step.said, step
    assert reported(tmp_path) == [[1, 10, "old"], [2, 20, "old"], [3, 10, "old"]]


TODAY = {"day": {"type": "date", "expr": "today()"}}


def looped_from_today() -> tuple[dict, list]:
    """As looped, for the day the flow's parameter gives, 2 and 3, a typed list."""
    blocks, edges = looped_over_a_typed_list()
    blocks["per_region"]["inputs"]["items"]["value"] = ["{{day}}", 2, 3]
    return blocks, edges


@pytest.mark.invariant("RR-2")
@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("flow_of, regions, says", [
    pytest.param(looped_from_today, None, f" 2 {KEEP}. Run all again makes them with the new.",
                 id="a typed list with a parameter"),
    pytest.param(looped, "[1, 2, 5]", f" {ONE_KEEPS}. Run all again makes them with the new.", id="another list now"),
    pytest.param(looped, "", "", id="no list now"),
])
def test_the_question_before_carrying_on_counts_the_items_that_are_in_the_list_now(
        win, qtbot, tmp_path, flow_of, regions, says):
    """Item 2 fails; then rates gives another number, and you run from the Loop. The question counts the items made with
    the old number that the list still has: of a list you typed, with what a parameter gives in it, too; of another
    list that regions gave since, those that are there still. When regions failed since, there is no list, and it
    says nothing of them."""
    with answering_in_turn("Run", "Run", "Run"):  # (the window that asks for the day, before each run)
        tab = rates_alone(win, qtbot, tmp_path, flow_of, params=TODAY)
        if regions is not None:
            (tmp_path / "regions.json").write_text(regions, encoding="utf-8")
            assert choose(win, qtbot, tab, "regions", RUN_ONLY).status == ("success" if regions else "failed")

    with answering_in_turn(CANCEL) as asked:
        choose(win, qtbot, tab, "per_region", RUN_ON)

    assert len(asked) == 1, asked
    assert f"2 of 3 done, 1 failed, 0 stopped, 0 not run.{says} Carry on runs only" in " ".join(
        asked[0]["text"].split()), asked[0]["text"]


@pytest.mark.invariant("RR-2")
@pytest.mark.invariant("RR-7")
@pytest.mark.parametrize("answer", [CARRY_ON, RUN_ALL])
def test_when_a_block_gave_the_same_again_nothing_is_said_to_be_old(win, qtbot, tmp_path, answer):
    """rates ran again and gave the same number: the question before carrying on says nothing of it, and what the Loop
    and report hold after it, carried on or all run again, is not marked old."""
    tab = rates_alone(win, qtbot, tmp_path, looped, rate=10)

    with answering_in_turn(answer) as asked:
        step = choose(win, qtbot, tab, "per_region", RUN_ON)

    assert len(asked) == 1 and "0 not run. Carry on runs only" in asked[0]["text"], asked
    assert step.status == "success" and "of them keep" not in step.said, step
    assert old_ones(win, tab) == []


@pytest.mark.invariant("RR-7")
@pytest.mark.parametrize("rate, then_old", [(10, []), (20, ["per_region", "report"])])
def test_the_window_compares_no_tables_to_mark_what_is_old(win, qtbot, tmp_path, monkeypatch, rate, then_old):
    """rates gives a table, which may be a big one, and run on its own it gives the same one again, or another. Then you
    carry on from the Loop. What was made with another table is marked old, and nothing is when it is the same. The
    window, which stands still meanwhile, reads no two tables for that: the run in which rates ran again did, once."""
    def flow():
        blocks, edges = looped()
        rates_gives_a_table(blocks, edges)
        return blocks, edges

    compared, compare = [], Table.holds_same
    monkeypatch.setattr(Table, "holds_same", lambda a, b: compared.append((a.path, b.path)) or compare(a, b))
    tab = rates_alone(win, qtbot, tmp_path, flow, rate=rate)
    with answering_in_turn(CARRY_ON) as asked:
        assert choose(win, qtbot, tab, "per_region", RUN_ON).status == "success"

    assert len(asked) == 1 and ("of them keep" in asked[0]["text"]) == (rate == 20), asked
    assert old_ones(win, tab) == then_old
    assert compared == []


@pytest.mark.invariant("RR-2")
@pytest.mark.invariant("RR-7")
@pytest.mark.parametrize("flow_of, start, words, anew, then_old, seen", [
    pytest.param(*of, seen, id=f"{name}, {seen}") for name, of, ways in [
        ("a Loop", (looped, "per_region", RUN_ON, "per_region", ["per_region", "report"]), [AT_ONCE, LOADED, TERMINAL]),
        ("only the Loop", (looped, "per_region", RUN_ONLY, "per_region", ["per_region", "report"]), [AT_ONCE]),
        ("a Merger", (by_line, "merge", RUN_ON, "rates", ["merge", "gather", "report"]), [AT_ONCE, LOADED, TERMINAL]),
    ] for seen in ways])
def test_what_was_carried_on_with_old_results_stays_marked_old_until_you_do_what_hovering_it_says(
        win, qtbot, tmp_path, flow_of, start, words, anew, then_old, seen):
    """You carry on though rates gave another number since. The Loop (or the Merger), which kept results made with the
    old number, and what follows it stay marked old, in Data preview too, also after you load the run's state, or when
    you opened the flow again and carry on from a terminal, so that the canvas shows nothing of rates. Hovering one says
    that rates ran again, and to run from the Loop, or, for a Merger, from rates (once the state of the run is loaded,
    when the canvas shows nothing of rates). Doing so makes all of them new, and no mark is left."""
    tab = rates_alone(win, qtbot, tmp_path, flow_of)
    says = OLD
    if seen == TERMINAL:
        path = tab.doc.path
        assert win.close_tab(tab)
        tab = win.open_flow(path)
        terminal = start_elsewhere(win, path, "--from", start, "--inputs-from", 2)
        try:
            assert terminal.wait(60) == 0
        finally:
            stop_elsewhere(terminal)
        assert eventually(qtbot, lambda: under(tab, then_old[0]) != "", timeout=20_000)
        if anew == "rates":
            says = OLD.replace("Right-click", "Load the state of run #3 in Run history, then right-click")
    else:
        with answering_in_turn(CARRY_ON):
            assert choose(win, qtbot, tab, start, words).status == "success"
    if seen == LOADED:
        load_state(win, qtbot, 3)

    assert old_ones(win, tab) == then_old  # (not fetch and check, which ran for item 2 since)
    for block in then_old:
        assert hover(tab, block).startswith(says.format(anew)) or words == RUN_ONLY and block == "report", (
            block, hover(tab, block))
    if says != OLD:
        load_state(win, qtbot, 3)
    with answering_in_turn(RUN_ALL):
        assert choose(win, qtbot, tab, anew, RUN_ON).status == "success"
    assert old_ones(win, tab) == []
    assert "10" not in json.dumps(reported(tmp_path)) and "20" in json.dumps(reported(tmp_path))


@pytest.mark.invariant("RR-7")
def test_a_run_carried_on_with_old_results_shows_none_as_old_when_opened_from_run_history(win, qtbot, tmp_path):
    """You carried on though rates gave another number since (run #3), and ran regions again (#4). Opened from Run
    history, run #3 shows as it was, without a mark; back to the latest, the Loop is marked old."""
    tab = rates_alone(win, qtbot, tmp_path, looped)
    with answering_in_turn(CARRY_ON):
        assert choose(win, qtbot, tab, "per_region", RUN_ON).status == "success"
    assert choose(win, qtbot, tab, "regions", RUN_ONLY).status == "success"

    open_from_history(win, 3)

    assert under(tab, "per_region") and old_ones(win, tab) == []
    open_from_history(win, 4)
    assert "per_region" in old_ones(win, tab)


@pytest.mark.invariant("RR-7")
@pytest.mark.parametrize("flow_of", [looped, looped_until_one_fails])
def test_an_old_loop_that_did_not_finish_says_to_run_all_its_items_again(win, qtbot, tmp_path, flow_of):
    """Item 2 failed (and item 3 ran, or, as the Loop stops at the first failure, did not), and rates gave another
    number since. Hovering the Loop, marked old, says to run from it, all again if it asks: Run only this block would
    keep the items that finished as they are. Doing so makes all new."""
    tab = rates_alone(win, qtbot, tmp_path, flow_of)

    assert hover(tab, "per_region").startswith(OLD.format("per_region")), hover(tab, "per_region")
    with answering_in_turn(RUN_ALL) as asked:
        assert choose(win, qtbot, tab, "per_region", RUN_ON).status == "success"
    assert len(asked) == 1 and old_ones(win, tab) == []


def with_tax() -> tuple[dict, list]:
    blocks, edges = looped()
    also_tax(blocks, edges)
    return blocks, edges


@pytest.mark.invariant("RR-7")
def test_hovering_an_old_loop_names_the_first_of_two_blocks_that_ran_again_as_the_log_does(win, qtbot, tmp_path):
    """The Loop takes rates and tax from outside. Item 2 failed; rates ran again, then tax, and each gave another
    number. You carry on: hovering the Loop says that rates ran again, the first that the Log names."""
    gives(tmp_path, tax=1)
    tab = rates_alone(win, qtbot, tmp_path, with_tax)
    gives(tmp_path, tax=2)
    assert choose(win, qtbot, tab, "tax", RUN_ONLY).status == "success"

    with answering_in_turn(CARRY_ON):
        step = choose(win, qtbot, tab, "per_region", RUN_ON)

    assert step.status == "success" and f"2 {KEEP} or tax gave before it ran again in run #3" in step.said, step
    assert hover(tab, "per_region").startswith(OLD.format("per_region")), hover(tab, "per_region")


def two_loops() -> tuple[dict, list]:
    """As looped, check failing for none; and per_store runs stock for 1 and 2, typed: it takes rates, and fails for 2
    while a file no_2 exists."""
    blocks, edges = looped()
    blocks["check"]["config"]["code"] = "output = input"
    return {**blocks, "per_store": {**blocks["per_region"], "inputs": {"items": {"type": "list", "value": [1, 2]}}},
            "stock": {**python("import os\nif os.path.exists(f'no_{input}'):\n    raise ValueError('not yet')\n"
                               "output = [input, rate]", ("input", "rate")), "inside": "per_store"}}, [
        *edges, "manual.start -> per_store.after", "per_store.item -> stock.input", "rates.output -> stock.rate",
        "stock.output -> per_store.result"]


@pytest.mark.invariant("RR-7")
def test_a_loop_carried_on_with_old_results_is_marked_old_also_beside_another_old_loop(win, qtbot, tmp_path):
    """Two Loops take rates, which gave another number since. The first finished; the second did not, and you carry it
    on: both are marked old, with what follows them, and hovering each says how to make it new."""
    tab = rates_alone(win, qtbot, tmp_path, two_loops)

    with answering_in_turn(CARRY_ON):
        assert choose(win, qtbot, tab, "per_store", RUN_ON).status == "success"

    assert old_ones(win, tab) == ["per_region", "fetch", "check", "report", "per_store"]
    assert hover(tab, "per_region").startswith("Old: made before rates ran again (run #2). Right-click → Run only")
    assert hover(tab, "per_store").startswith(OLD.format("per_store")), hover(tab, "per_store")


def after_a_loop_of_its_own() -> tuple[dict, list]:
    """As looped; and before per_region in the flow file, per_store runs stock for 1 and 2, typed, which takes nothing
    from outside that Loop."""
    blocks, edges = looped()
    return {"per_store": {"type": "logic.loop", "inputs": {"items": {"type": "list", "value": [1, 2]}}},
            "stock": {**python("output = input"), "inside": "per_store"}, **blocks}, [
        *edges, "manual.start -> per_store.after", "per_store.item -> stock.input", "stock.output -> per_store.result"]


@pytest.mark.invariant("RR-7")
def test_a_loop_carried_on_with_old_results_is_marked_old_also_after_a_loop_with_none(win, qtbot, tmp_path):
    """Two Loops. The first takes nothing from outside; item 2 of the second failed, and rates, which it takes, gave
    another number since. You carry the second on: it is marked old, with report after it, and the first is not."""
    tab = rates_alone(win, qtbot, tmp_path, after_a_loop_of_its_own)

    with answering_in_turn(CARRY_ON):
        assert choose(win, qtbot, tab, "per_region", RUN_ON).status == "success"

    assert under(tab, "per_store") and old_ones(win, tab) == ["per_region", "report"]
    assert hover(tab, "per_region").startswith(OLD.format("per_region")), hover(tab, "per_region")


@pytest.mark.invariant("RR-7")
def test_a_block_that_was_not_in_the_run_you_open_is_drawn_as_before_the_flow_ever_ran(win, qtbot, tmp_path):
    """You run the flow, then rates on its own, twice, and open the first of these from Run history. report was not in
    it, so it shows no result, and is drawn as when you opened the flow, not in the grey of an old one."""
    def drawn():
        node = tab.scene.nodes["report"]
        return render(tab.scene, node.mapRectToScene(node.boundingRect()), 2.0)

    gives(tmp_path, regions=[1, 2, 3], others=[], rates=10)
    tab = win.open_flow(editor_flow(tmp_path, *looped()))
    before = drawn()
    assert run_now(win, qtbot, tab).status == "success" and drawn() != before
    for _ in range(2):
        assert choose(win, qtbot, tab, "rates", RUN_ONLY).status == "success"

    open_from_history(win, 2)

    assert under(tab, "rates").startswith("✓") and drawn() == before


@pytest.mark.invariant("RR-7")
def test_run_only_this_block_makes_an_old_loop_that_finished_new_as_hovering_it_says(win, qtbot, tmp_path):
    """Every item finished, then rates gave another number. Hovering the Loop, marked old, says to choose Run only this
    block: that runs every item again, unasked, with the new number, and the Loop is not old any more. Then report,
    run on its own, gets the new results."""
    tab = rates_alone(win, qtbot, tmp_path, looped, fails=False)
    assert hover(tab, "per_region").startswith(
        "Old: made before rates ran again (run #2). Right-click → Run only this block to bring it up to date.")

    with answering_in_turn() as asked:
        alone = choose(win, qtbot, tab, "per_region", RUN_ONLY)

    assert asked == [] and alone.status == "success", (asked, alone)
    assert "per_region" not in old_ones(win, tab) and "report" in old_ones(win, tab)
    assert choose(win, qtbot, tab, "report", RUN_ONLY).status == "success" and old_ones(win, tab) == []
    assert reported(tmp_path) == [[n, 20, "old"] for n in (1, 2, 3)]


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("answer", [YES, NO])
def test_run_only_this_block_on_a_loop_that_finished_asks_before_it_posts_again(win, qtbot, tmp_path, shop, answer):
    """Every item finished; the POST of b was not answered, and its error output went on to a block that handled it. You
    choose Run only this block on the Loop: every item would run again, so it asks about b first, as Run from this block
    on does. Yes posts all three again, No all but b."""
    shop.on("/orders", 500, 200, body="b")
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "manual": MANUAL, "make": make(["a", "b", "c"]),
        "each": {"type": "logic.loop", "config": {"if_one_fails": GO_ON}, "ui": {"x": 0, "y": 0}},
        "post": inside("each", request(f"{shop.api.base}/orders", method="POST", x=60, y=110)),
        "fix": inside("each", placed("output = 'handled'", x=330, y=110)),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> post.body", "post.error -> fix.input",
        "fix.output -> each.result"]))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "success" and shop.bodies() == ["a", "b", "c"], (first, shop.bodies())

    with answering_in_turn(answer, seen=shop.count) as asked:
        choose(win, qtbot, tab, "each", RUN_ONLY)

    assert len(asked) == 1 and asked[0]["seen"] == 3, asked
    asks_to_send_again(asked[0], first.run, shop.what(), minutes(before, after), items=(2,))
    assert shop.bodies()[3:] == (["a", "b", "c"] if answer == YES else ["a", "c"]), shop.bodies()
