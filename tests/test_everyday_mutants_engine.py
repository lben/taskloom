"""Run only this block, refused: from which block the refusal says to run (taskloom/engine.py _run_first), and that
doing as it says works. Through `taskloom run --only`, whose refusal is the one the editor shows. And the older versions
of Taskloom a start after an update keeps (taskloom/update.py), with the packaged Taskloom of
tests/packaged_windows.py."""

import json
import pickle
import re

import pytest

from taskloom import __version__
from taskloom.config import Home
from tests import test_scheduled_files_out_of_reach as out_of_reach
from tests.test_merger_each_line import ALL, EACH, merger
from tests.test_python_default_output import assert_succeeded, python, received, report, run, write_flow
from tests.test_scheduled_files_out_of_reach import NOBODYS, a_start, add_nobodys, just_updated, versions

drive = out_of_reach.drive  # (its fixture)
MANUAL = {"type": "trigger.manual"}
WHOLE = "run the whole flow instead, or choose its inputs"
NOT_KEPT = "cannot be saved (e.g. an open connection), so it was not kept"


def run_from(block: str) -> str:
    """The refusal's advice when running from `block` gives the refused block all it needs."""
    return f'run from {block} ("Run from this block on" in its menu, or --from {block}); otherwise: {WHOLE}'


def not_run(block: str) -> str:
    return (f"{block} did not run in run #1 (it was not reached, e.g. the run was cancelled or ran another block on "
            "its own)")


def refused(env, flow, block: str, run_id: int = 1) -> str:
    """Run only `block`, with what it needs from the last run, `run_id`: refused, before anything runs. What it says."""
    result = env.taskloom("run", flow, "--only", block, "--inputs-from", run_id)
    assert result.returncode == 2 and env.last_run()[0] == run_id, f"{block} ran: {result.stdout}{result.stderr}"
    return result.stderr.strip().removeprefix("error: ")


def from_there(env, flow, block: str):
    """Do as the refusal says: run from `block` on, with what the blocks before it hold in run #1. It works."""
    assert_succeeded(env, *run(env, flow, "--from", block, "--inputs-from", "1"))


def first_run(env, blocks: dict, edges: list, ends: str = "success"):
    """Run #1, of the whole flow."""
    _, run_id, status = run(env, write_flow(env, blocks, edges))
    assert (run_id, status) == (1, ends), report(env, run_id)


SALES = {"manual": MANUAL, "sales": python("output = 10", ())}
AFTER_MANUAL = ["manual.start -> sales.after"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("added, named", [(("north", "south"), "north and south"),
                                          (("north", "south", "west"), "north, south and west")])
def test_a_block_that_several_new_blocks_lead_to_names_each_of_them(env, added, named):
    """After a run you add two or three blocks and a report that takes from each of them, and run only the report.
    Running from none of them would do, so the refusal names them all and says to run the whole flow."""
    first_run(env, SALES, AFTER_MANUAL)
    flow = write_flow(env, {**SALES, **{name: python("output = 1", ()) for name in added},
                            "report": python("print('ran')", added, ())},
                      [*AFTER_MANUAL, *(f"manual.start -> {name}.after" for name in added),
                       *(f"{name}.output -> report.{name}" for name in added)])

    assert refused(env, flow, "report") == (
        f"{not_run('north')}: what it needs from {named} is old or missing: {WHOLE}")


@pytest.mark.invariant("FX-9")
def test_a_block_that_only_a_start_block_leads_to_says_to_run_the_flow(env):
    """nightly takes what the Schedule gives. After a run by hand, in which the Schedule did not fire, you run only
    nightly: it is refused, and says to run the whole flow. It does not say to run from the Schedule: that is no less
    than running the flow."""
    first_run(env, {**SALES, "schedule": {"type": "trigger.schedule", "config": {"cron": "0 7 * * *"}},
                    "nightly": python("print(fired)", ("fired",), ())},
              [*AFTER_MANUAL, "schedule.start -> nightly.fired"])

    assert refused(env, env.root / "flow.yaml", "nightly") == f"nothing reached nightly.fired in run #1: {WHOLE}"


KEEPS_NOTHING = python("import threading\noutput = threading.Lock()", ())  # (as an open connection: cannot be saved)


@pytest.mark.invariant("FX-9")
def test_a_block_that_ran_with_an_open_file_you_gave_it_names_no_block_to_run_from(env):
    """You run only use with an input you type, an open file, which cannot be kept with the run; then only use again, as
    it ran then: refused. No result of a block before it is old or missing, so it names none; above all not archive,
    which comes after it."""
    blocks = {**SALES, "use": python("output = 1", ("value",)), "archive": python("print(input)", outputs=())}
    first_run(env, blocks, [*AFTER_MANUAL, "sales.output -> use.value", "use.output -> archive.input"])
    flow = env.root / "flow.yaml"
    typed = f"value=open({str(flow)!r})"
    assert_succeeded(env, *run(env, flow, "--only", "use", "--inputs-from", "1", "--input", typed))

    assert refused(env, flow, "use", 2) == f"use.value {NOT_KEPT}: {WHOLE}"


@pytest.mark.invariant("FX-9")
def test_when_the_block_before_it_cannot_run_again_alone_it_says_to_run_from_the_one_before_that(env):
    """connect gives clean a connection, which cannot be kept with the run; clean fails, so report does not run. You
    mend clean and run only report. Running from clean would be refused in its turn, for want of the connection: it says
    to run from connect. Doing so gives report its input."""
    blocks = {"manual": MANUAL, "connect": KEEPS_NOTHING, "clean": python("output = input.no_such_thing"),
              "report": python("import json\njson.dump(input, open('report.json', 'w'))", outputs=())}
    edges = ["manual.start -> connect.after", "connect.output -> clean.input", "clean.output -> report.input"]
    first_run(env, blocks, edges, ends="failed")
    flow = write_flow(env, {**blocks, "clean": python("output = 'mended'")}, edges)

    assert refused(env, flow, "report") == f"report would not run: clean, before it, failed: {run_from('connect')}"
    from_there(env, flow, "connect")
    assert received(env, 2, "report.json") == "mended"


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("clean, ends, why", [
    (python("output = input / 0"), "failed", "report would not run: clean, before it, failed"),
    (python("import threading\noutput = threading.Lock()"), "success", f"clean.output {NOT_KEPT}"),
], ids=["failed", "gave what cannot be kept"])
def test_a_block_that_ran_alone_with_an_input_you_gave_is_named_though_the_block_before_it_never_ran(
        env, clean, ends, why):
    """Before any run of the flow you try clean alone, with an input you type. It fails, or gives a connection, which
    cannot be kept. You mend it and run only report, after it. clean holds the input you gave, so running from clean
    gives report all it needs: it says that, and not to run from sales, further back. Doing so works."""
    blocks = {**SALES, "clean": clean,
              "report": python("import json\njson.dump(input, open('report.json', 'w'))", outputs=())}
    edges = [*AFTER_MANUAL, "sales.output -> clean.input", "clean.output -> report.input"]
    flow = write_flow(env, blocks, edges)
    _, run_id, status = run(env, flow, "--only", "clean", "--input", "input=5")
    assert (run_id, status) == (1, ends), report(env, run_id)
    write_flow(env, {**blocks, "clean": python("output = input + 1")}, edges)

    assert refused(env, flow, "report") == f"{why}: {run_from('clean')}"
    from_there(env, flow, "clean")
    assert received(env, 2, "report.json") == 6


@pytest.mark.invariant("FX-9")
def test_a_block_to_run_from_is_named_when_the_blocks_after_it_also_take_kept_results(env):
    """After a run you add clean, after sales, and report, which takes from clean and also from rates, a block that ran.
    Run only report says to run from clean: report then gets the kept result of rates too. Two other new blocks, not
    connected to the flow yet, lead to each other in a circle: they do not run, and change nothing."""
    ran = {**SALES, "rates": python("output = 3", ())}
    edges = [*AFTER_MANUAL, "manual.start -> rates.after"]
    first_run(env, ran, edges)
    flow = write_flow(env, {
        **ran, "clean": python("output = input + 1"), "one": python("output = input"),
        "other": python("output = input"),
        "report": python("import json\njson.dump([value, rate], open('report.json', 'w'))", ("value", "rate"), ()),
    }, [*edges, "sales.output -> clean.input", "clean.output -> report.value", "rates.output -> report.rate",
        "one.output -> other.input", "other.output -> one.input"])

    assert refused(env, flow, "report") == f"{not_run('clean')}: {run_from('clean')}"
    from_there(env, flow, "clean")
    assert received(env, 2, "report.json") == [11, 3]


@pytest.mark.invariant("FX-9")
def test_after_a_merger_that_runs_the_blocks_after_it_once_per_line_it_says_to_run_from_the_merger(env):
    """A Merger passes on each line as it finishes: clean, after it, runs once for each line, and cannot be run from. It
    gives a connection each time, which cannot be kept, to a second Merger, gather, that waits for all lines. You mend
    clean and run only gather: it says to run from the first Merger, not from clean. Doing so gives gather both
    lines."""
    blocks = {**SALES, "costs": python("output = 4", ()), "merge": merger(EACH),
              "clean": python("import threading\noutput = threading.Lock()"), "gather": merger(ALL)}
    edges = [*AFTER_MANUAL, "manual.start -> costs.after", "sales.output -> merge.lines", "costs.output -> merge.lines",
             "merge.value -> clean.input", "clean.output -> gather.lines"]
    first_run(env, blocks, edges)
    flow = write_flow(env, {
        **blocks, "clean": python("output = input + 1"),
        "report": python("import json\njson.dump(sorted(input.values()), open('report.json', 'w'))", outputs=()),
    }, [*edges, "gather.value -> report.input"])

    assert refused(env, flow, "gather") == f"clean.output {NOT_KEPT}: {run_from('merge')}"
    from_there(env, flow, "merge")
    assert received(env, 2, "report.json") == [5, 11]


RAN = "with open('ran.txt', 'a') as file:\n    file.write(f'{input} ')\n"  # (one more word in ran.txt)
UNTIL_FIXED = "import os\nif input == {} and not os.path.exists('fixed.txt'):\n    raise ValueError('not yet')\n"


def ran_since(env) -> list[str]:
    """What the blocks that note it (RAN) have run for since this was last asked, in any order."""
    noted = env.root / "ran.txt"
    noted.touch()
    ran = sorted(noted.read_text(encoding="utf-8").split())
    noted.unlink()
    return ran


ONCE_THE_THIRD_HAS_BEGUN = ("import os, time\nif input == 3:\n    open('third.txt', 'w').close()\n"
                            "while not os.path.exists('third.txt'):\n    time.sleep(0.02)\n")


@pytest.mark.invariant("FX-9")
def test_after_a_loop_whose_item_failed_it_says_to_run_from_the_loop_which_keeps_the_other_items(env):
    """A Loop, per_region, runs its three items at the same time; the second fails, so the Loop does. You run only
    report, after it: refused. What the first and the third gave is all that report needs of them, so it says to run
    from per_region, and not all its items again. Doing so, once the second can work, runs that one alone and gives
    report all three."""
    blocks = {
        "manual": MANUAL, "regions": python("output = [1, 2, 3]", ()),
        "per_region": {"type": "logic.loop", "config": {"at_the_same_time": 3}},
        "fetch": {**python(RAN + ONCE_THE_THIRD_HAS_BEGUN + UNTIL_FIXED.format(2) + "output = input * 10"),
                  "inside": "per_region"},
        "report": python("import json\njson.dump(input, open('report.json', 'w'))", outputs=()),
    }
    edges = ["manual.start -> regions.after", "regions.output -> per_region.items", "per_region.item -> fetch.input",
             "fetch.output -> per_region.result", "per_region.results -> report.input"]
    first_run(env, blocks, edges, ends="failed")
    assert ran_since(env) == ["1", "2", "3"]
    flow = env.root / "flow.yaml"

    assert refused(env, flow, "report") == (
        f"report would not run: per_region, before it, failed: {run_from('per_region')}")
    (env.root / "fixed.txt").touch()
    from_there(env, flow, "per_region")
    assert (ran_since(env), received(env, 2, "report.json")) == (["2"], [10, 20, 30])


@pytest.mark.invariant("FX-9")
def test_after_a_merger_whose_run_failed_it_says_to_run_from_the_merger_which_keeps_the_other_runs(env):
    """A Merger, merge, passes on each line as it finishes: check, then clean, run once for sales and once for costs,
    where clean fails. You run only gather, the Merger after them that waits for all lines: refused. What sales' run
    gave is all that gather needs of it, so it says to run from merge. Doing so, once clean can work, does not run
    sales' line again and gives gather both."""
    blocks = {
        **SALES, "costs": python("output = 4", ()), "merge": merger(EACH),
        "check": python("output = input"), "clean": python(RAN + UNTIL_FIXED.format(4) + "output = input + 1"),
        "gather": merger(ALL),
        "report": python("import json\njson.dump(sorted(input.values()), open('report.json', 'w'))", outputs=()),
    }
    edges = [*AFTER_MANUAL, "sales.output -> costs.after", "sales.output -> merge.lines", "costs.output -> merge.lines",
             "merge.value -> check.input", "check.output -> clean.input", "clean.output -> gather.lines",
             "gather.value -> report.input"]
    first_run(env, blocks, edges, ends="failed")
    assert ran_since(env) == ["10", "4"]
    flow = env.root / "flow.yaml"

    assert refused(env, flow, "gather").endswith(f": {run_from('merge')}")
    (env.root / "fixed.txt").touch()
    from_there(env, flow, "merge")
    assert (ran_since(env), received(env, 2, "report.json")) == (["4"], [5, 11])


@pytest.mark.invariant("FX-9")
def test_after_a_merger_whose_runs_did_not_give_what_a_new_block_takes_it_does_not_say_to_run_from_the_merger(env):
    """A Merger, merge, passes on each line as it finishes: check runs once for sales and once for costs, and nothing
    takes what it gives. After that run you add gather, a Merger that waits for all lines, and report after it, and run
    only gather: refused. Running from merge would keep both lines' runs, in which check gave nothing on, so it says to
    run from costs, before merge. Doing so gives gather both."""
    blocks = {**SALES, "costs": python("output = 4", ()), "merge": merger(EACH), "check": python("output = input + 1")}
    edges = [*AFTER_MANUAL, "sales.output -> costs.after", "sales.output -> merge.lines", "costs.output -> merge.lines",
             "merge.value -> check.input"]
    first_run(env, blocks, edges)
    flow = write_flow(env, {
        **blocks, "gather": merger(ALL),
        "report": python("import json\njson.dump(sorted(input.values()), open('report.json', 'w'))", outputs=()),
    }, [*edges, "check.output -> gather.lines", "gather.value -> report.input"])

    said = refused(env, flow, "gather")

    assert said.endswith(f": {run_from('costs')}"), said
    from_there(env, flow, "costs")
    assert received(env, 2, "report.json") == [5, 11]


@pytest.mark.invariant("FX-9")
def test_when_running_from_the_nearest_block_would_be_refused_it_looks_further_back(env):
    """clean and connect both come after sales. clean failed; connect gives a connection, which cannot be kept with the
    run. After them come report, which needs clean, and archive, which needs both. You mend clean and run only report.
    Running from clean, the nearest, runs archive too, and would be refused for want of the connection: it says to run
    from sales. Doing so gives report its input, and archive runs."""
    blocks = {
        **SALES, "clean": python("output = input.no_such_thing"),
        "connect": python("import threading\noutput = threading.Lock()"),
        "report": python("import json\njson.dump(input, open('report.json', 'w'))", outputs=()),
        "archive": python("print(type(connection))", ("input", "connection"), ()),
    }
    edges = [*AFTER_MANUAL, "sales.output -> clean.input", "sales.output -> connect.input",
             "clean.output -> report.input", "clean.output -> archive.input", "connect.output -> archive.connection"]
    first_run(env, blocks, edges, ends="failed")
    flow = write_flow(env, {**blocks, "clean": python("output = input + 1")}, edges)

    assert refused(env, flow, "report") == f"report would not run: clean, before it, failed: {run_from('sales')}"
    from_there(env, flow, "sales")
    assert received(env, 2, "report.json") == 11
    assert env.block_status(2)["archive"] == "success", report(env, 2)


# --- the advice, followed to the letter ------------------------------------------------------------------------------

READ = "import json\noutput = json.load(open('{}.json', encoding='utf-8'))"
NOTED = "with open('ran.txt', 'a') as file:\n    file.write(f'{}{{{}}} ')\n"  # (e.g. fetch2 in ran.txt)
FETCH = NOTED.format("fetch", "input") + "output = [input, rate, note]"
CHECK = ("import os\nif os.path.exists(f'no_{input[0]}'):\n    raise ValueError('not yet')\n"
         "open('checked.txt', 'w').close()\n" + NOTED.format("check", "input[0]") + "output = input")
ONCE_THE_OTHER_WORKED = ("import os, time\nwhile os.path.exists(f'no_{input[0]}') and "
                         "not os.path.exists('checked.txt'):\n    time.sleep(0.02)\n")
ADDED = ("output = (input + 100 if isinstance(input, int) else [*input, 'added'] if isinstance(input, list)\n"
         "          else {**input, 'added': 1})")


def looped() -> tuple[dict, list]:
    """The Loop per_region runs fetch, then check, for each of regions. fetch also takes rates, from outside the Loop,
    and note, which is typed. report writes what the Loop gives. An item that fails does not stop the others."""
    return {
        "manual": MANUAL, "regions": python(READ.format("regions"), ()), "others": python(READ.format("others"), ()),
        "rates": python(READ.format("rates"), ()),
        "per_region": {"type": "logic.loop", "config": {"if_one_fails": "go on with the others"}},
        "fetch": {**python(FETCH, ("input", "rate", "note")), "inside": "per_region",
                  "inputs": {"note": {"type": "text", "value": "old"}}},
        "check": {**python(CHECK), "inside": "per_region"},
        "report": python("import json\njson.dump(input, open('report.json', 'w'))", outputs=()),
    }, ["manual.start -> regions.after", "manual.start -> others.after", "manual.start -> rates.after",
        "regions.output -> per_region.items", "per_region.item -> fetch.input", "rates.output -> fetch.rate",
        "fetch.output -> check.input", "check.output -> per_region.result", "per_region.results -> report.input"]


def looped_until_one_fails() -> tuple[dict, list]:
    blocks, edges = looped()
    return {**blocks, "per_region": {"type": "logic.loop"}}, edges


def looped_over_a_typed_list() -> tuple[dict, list]:
    blocks, edges = looped()
    blocks["per_region"] |= {"inputs": {"items": {"type": "list", "value": [1, 2, 3]}}}
    return blocks, [edge.replace("per_region.items", "per_region.after") for edge in edges]


def by_line() -> tuple[dict, list]:
    """The Merger merge passes on each of its lines, sales and costs, as it finishes: fetch, then check, run once for
    each, as in looped. gather waits for both, and report writes what it gives."""
    blocks, _ = looped()
    return {
        "manual": MANUAL, "sales": python(READ.format("sales"), ()), "costs": python(READ.format("costs"), ()),
        "rates": blocks["rates"], "merge": merger(EACH, 2),
        "fetch": {**blocks["fetch"], "inside": None}, "check": python(ONCE_THE_OTHER_WORKED + CHECK),
        "gather": merger(ALL), "report": blocks["report"],
    }, [*AFTER_MANUAL, "manual.start -> costs.after", "manual.start -> rates.after", "sales.output -> merge.lines",
        "costs.output -> merge.lines", "merge.value -> fetch.input", "rates.output -> fetch.rate",
        "fetch.output -> check.input", "check.output -> gather.lines", "gather.value -> report.input"]


def add_after(source: str, inside: str | None = None):
    """You put a new block, added, between the output `source` and what it leads to (`inside` the Loop)."""
    def change(blocks: dict, edges: list):
        blocks["added"] = {**python(ADDED), "inside": inside}
        edges[:] = [edge.replace(f"{source} ->", "added.output ->") for edge in edges] + [f"{source} -> added.input"]
    return change


def connect(old: str, *new: str):
    """You put the connections `new` in place of `old`."""
    return lambda blocks, edges: edges.__setitem__(slice(edges.index(old), edges.index(old) + 1), new)


def type_another_note(blocks: dict, edges: list):
    blocks["fetch"]["inputs"]["note"]["value"] = "new"


def rename(blocks: dict, edges: list):
    """You rename rates and fetch in the editor: each keeps its id."""
    for name in ("rates", "fetch"):
        blocks[f"new_{name}"] = {**blocks.pop(name), "id": name}
        edges[:] = [edge.replace(f"{name}.", f"new_{name}.") for edge in edges]


def another_merger_after_the_runs(blocks: dict, edges: list):
    """You take gather away and put another Merger, together, in its place."""
    blocks["together"] = blocks.pop("gather")
    edges[:] = [edge.replace("gather.", "together.") for edge in edges]


def write_first(edge: str):
    """The flow's file has the connection `edge` before all others."""
    return lambda blocks, edges: edges.insert(0, edges.pop(edges.index(edge)))


def add_a_line(name: str):
    def change(blocks: dict, edges: list):
        blocks[name] = python("output = 3", ())
        edges += [f"manual.start -> {name}.after", f"{name}.output -> merge.lines"]
    return change


def both(*items) -> list[str]:
    """What fetch and check note as they run for `items`."""
    return sorted(f"{block}{item}" for block in ("fetch", "check") for item in items)


def since(says: str, then_runs: list[str], flow=looped, fails=(), changes=(), again=None, read=None) -> tuple:
    """A state of the test below: running only report is refused and `says` what to do (a run's options; "": to run the
    whole flow), which runs fetch and check for `then_runs`. In run #1 of `flow`, whose blocks `read` their values, the
    items `fails` failed. Since then you made the `changes` and ran some blocks on their own `again`, reading these."""
    values = {"regions": [1, 2, 3], "others": [1, 5, 6], "sales": 1, "costs": 2, "rates": 10}
    return flow, values | (read or {}), fails, changes, again or {}, says, then_runs


LOOP, ALL_ITEMS, MERGE = "--from per_region", "--from per_region --all-items", "--from merge"
LONGER = {"regions": [1, 2, 3, 4]}
STATES = {
    "an item failed": since(LOOP, ["check2"], fails=[2]),
    "an item failed, the others did not run": since(LOOP, ["check1", *both(2, 3)], looped_until_one_fails, fails=[1]),
    "the list is longer": since(LOOP, both(4), again=LONGER),
    "the list is shorter": since(LOOP, [], again={"regions": [1, 2]}),
    "the list is the same": since(LOOP, [], again={"regions": [1, 2, 3]}),
    "an item is another": since(LOOP, both(5), again={"regions": [1, 5, 3]}),
    "an item failed, the list is longer": since(LOOP, both(2, 4), fails=[2], again=LONGER),
    "what the items take changed": since(ALL_ITEMS, both(1, 2, 3), again={"rates": 20}),
    "what the items take changed, the list is longer": since(
        ALL_ITEMS, both(1, 2, 3, 4), again={"rates": 20, **LONGER}),
    "what the items take changed, each is another": since(LOOP, both(4, 5), again={"rates": 20, "regions": [4, 5]}),
    "another value is typed, an item failed": since(ALL_ITEMS, both(1, 2, 3), fails=[2], changes=[type_another_note]),
    "another value is typed, the only item failed after it": since(
        ALL_ITEMS, both(1), read={"regions": [1]}, fails=[1], changes=[type_another_note]),
    "a block added last inside, an item failed": since(
        ALL_ITEMS, both(1, 2, 3), fails=[2], changes=[add_after("check.output", "per_region")]),
    "a block added last inside, the list is longer": since(
        ALL_ITEMS, both(1, 2, 3, 4), changes=[add_after("check.output", "per_region")], again=LONGER),
    "a block added first inside, an item failed": since(
        ALL_ITEMS, both(101, 102, 103), fails=[2], changes=[add_after("per_region.item", "per_region")]),
    "a block added inside, after what the only item did": since(
        LOOP, ["check1"], read={"regions": [1]}, fails=[1], changes=[add_after("fetch.output", "per_region")]),
    "the loop gathers what another block inside gives, the list is longer": since(
        ALL_ITEMS, both(1, 2, 3, 4), changes=[
            connect("check.output -> per_region.result", "fetch.output -> per_region.result")], again=LONGER),
    "a block added behind": since("--from added", [], changes=[add_after("per_region.results")]),
    "a block added behind, an item failed": since(
        LOOP, ["check2"], fails=[2], changes=[add_after("per_region.results")]),
    "a block added before, an item failed": since(
        "--from added", both(1, 2, 3, "added"), fails=[2], changes=[add_after("regions.output")]),
    "blocks renamed, the list is longer": since(LOOP, both(4), changes=[rename], again=LONGER),
    "the items come from another block, an item failed": since(LOOP, both(5, 6), fails=[2], changes=[
        connect("regions.output -> per_region.items", "others.output -> per_region.items")]),
    "the items come from another block, without the one that failed": since(LOOP, [], fails=[3], changes=[
        connect("regions.output -> per_region.items", "others.output -> per_region.items")], read={"others": [1, 2]}),
    "the loop now waits for another block, an item failed": since(LOOP, ["check2"], fails=[2], changes=[
        lambda blocks, edges: edges.append("others.output -> per_region.after")]),
    "typed items, one failed": since(LOOP, ["check2"], looped_over_a_typed_list, fails=[2]),
    "typed items, what they take changed": since(
        ALL_ITEMS, both(1, 2, 3), looped_over_a_typed_list, again={"rates": 20}),
    "typed items, all failed, another value is typed after it": since(
        ALL_ITEMS, both(1, 2, 3), looped_over_a_typed_list, fails=[1, 2, 3], changes=[type_another_note]),
    "a line's run failed": since(MERGE, both(2), by_line, fails=[2]),
    "a line gives another value": since(MERGE, both(5), by_line, again={"sales": 5}),
    "a line gives the same": since(MERGE, [], by_line, again={"sales": 1}),
    "what the runs take changed": since("--from rates", both(1, 2), by_line, again={"rates": 20}),
    "what the runs take changed, the lines of the Merger after them come first in the file": since(
        "--from rates", both(1, 2), by_line, changes=[write_first("check.output -> gather.lines")],
        again={"rates": 20}),
    "what the runs take changed, each line gives another value": since(
        MERGE, both(5, 6), by_line, again={"rates": 20, "sales": 5, "costs": 6}),
    "another value is typed, a run failed": since(
        "--from rates", both(1, 2), by_line, fails=[2], changes=[type_another_note]),
    "a block added last in the runs, one failed": since(
        "--from rates", both(1, 2), by_line, fails=[2], changes=[add_after("check.output")]),
    "a block added first in the runs, a line gives another value": since(
        "--from rates", both(102, 105), by_line, changes=[add_after("merge.value")], again={"sales": 5}),
    "a block added behind the runs": since("--from added", [], by_line, changes=[add_after("gather.value")]),
    "another Merger after the runs": since("--from together", [], by_line, changes=[another_merger_after_the_runs]),
    "a line added, a run failed": since(
        "--from stock", both(1, 2, 3), by_line, fails=[2], changes=[add_a_line("stock")]),
    "two lines added, a run failed": since(
        "", both(1, 2, 3, 3), by_line, fails=[2], changes=[add_a_line("stock"), add_a_line("west")]),
    "the line whose run failed is taken away": since(
        MERGE, [], by_line, fails=[2], changes=[connect("costs.output -> merge.lines")]),
}


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("state", STATES)
def test_the_advice_followed_to_the_letter_gives_what_a_run_of_the_whole_flow_gives(env, state):
    """After a run something happens to a flow with a Loop, or with a Merger that passes on each line as it finishes,
    and you run only its last block, report: refused, with what to do instead. You do that, to the letter. It works,
    and report writes what it writes when the whole flow runs. No more ran than had to: an item, or a line's run, that
    would give again what it gave keeps it."""
    flow_of, read, fails, changes, again, says, then_runs = STATES[state]
    for block, value in read.items():
        (env.root / f"{block}.json").write_text(json.dumps(value), encoding="utf-8")
    for item in fails:
        (env.root / f"no_{item}").touch()
    blocks, edges = flow_of()
    first_run(env, blocks, edges, ends="failed" if fails else "success")
    for change in changes:
        change(blocks, edges)
    flow = write_flow(env, blocks, edges)
    for last, (block, value) in enumerate(again.items(), 1):
        (env.root / f"{block}.json").write_text(json.dumps(value), encoding="utf-8")
        assert_succeeded(env, *run(env, flow, "--only", block, "--inputs-from", last))
    last = 1 + len(again)

    said = refused(env, flow, "report", last)
    for item in fails:  # (you mend it)
        (env.root / f"no_{item}").unlink()
    ran_since(env)
    options = re.findall(r"or (--from [^)]*)\); otherwise: ", said)
    followed = run(env, flow, *options[0].split(), "--inputs-from", last) if options else run(env, flow)

    assert (options, ran_since(env)) == ([says] if says else [], then_runs), said
    assert_succeeded(env, *followed)
    wrote = received(env, followed[1], "report.json")
    assert_succeeded(env, *run(env, flow))
    assert wrote == received(env, followed[1] + 1, "report.json")


@pytest.mark.invariant("FX-9")
def test_a_loop_that_would_now_get_no_list_is_not_named(env):
    """regions, which gives a Loop its list, now gives a number, and you run it on its own; then only report, after the
    Loop. Running from the Loop would fail, as it has no list: it says to run from regions. You mend regions and do so:
    it works."""
    blocks, edges = looped()
    for block, value in {"regions": [1, 2], "others": [], "rates": 10}.items():
        (env.root / f"{block}.json").write_text(json.dumps(value), encoding="utf-8")
    first_run(env, blocks, edges)
    flow = env.root / "flow.yaml"
    (env.root / "regions.json").write_text("7", encoding="utf-8")
    assert_succeeded(env, *run(env, flow, "--only", "regions", "--inputs-from", "1"))

    assert refused(env, flow, "report", 2).endswith(run_from("regions"))
    (env.root / "regions.json").write_text("[1, 2]", encoding="utf-8")
    assert_succeeded(env, *run(env, flow, "--from", "regions", "--inputs-from", "2"))
    assert received(env, 3, "report.json") == [[1, 10, "old"], [2, 10, "old"]]

# --- running again gives what the whole flow gives --------------------------------------------------------------------

def to_the_end() -> tuple[dict, list]:
    """As by_line, with nothing after the runs: fetch and check are the last blocks."""
    blocks, edges = by_line()
    del blocks["gather"], blocks["report"]
    return blocks, [edge for edge in edges if "gather" not in edge]


def one_behind() -> tuple[dict, list]:
    blocks, edges = to_the_end()
    del blocks["check"]
    return blocks, [edge for edge in edges if "check" not in edge]


def by_line_of_a_splitter() -> tuple[dict, list]:
    blocks, edges = by_line()
    blocks["split"] = {"type": "logic.splitter", "config": {"if_one_fails": "go on with the others"}}
    blocks["merge"] = merger(EACH, 2, if_one_fails="go on with the others")
    return blocks, [edge.replace("manual.start -> sales", "split.lines -> sales").replace(
        "manual.start -> costs", "split.lines -> costs") for edge in edges] + ["manual.start -> split.value"]


def by_line_with_an_if() -> tuple[dict, list]:
    """As by_line; what sales gives reaches merge only above 1."""
    blocks, edges = by_line()
    blocks["enough"] = {"type": "logic.if", "config": {"condition": "value > 1"}}
    return blocks, [edge.replace("sales.output -> merge.lines", "sales.output -> enough.value") for edge in edges] + [
        "enough.true -> merge.lines"]


def by_line_with_a_loop() -> tuple[dict, list]:
    """As by_line, each line a list: a Loop after merge runs fetch and check for each of its items."""
    blocks, edges = by_line()
    blocks["per_region"] = looped()[0]["per_region"]
    for name in ("fetch", "check"):
        blocks[name]["inside"] = "per_region"
    return blocks, [edge.replace("merge.value -> fetch.input", "merge.value -> per_region.items").replace(
        "check.output -> gather.lines", "check.output -> per_region.result") for edge in edges] + [
        "per_region.item -> fetch.input", "per_region.results -> gather.lines"]


def in_a_loop() -> tuple[dict, list]:
    """The whole of by_line, but rates, runs inside a Loop, for each of regions."""
    blocks, edges = by_line()
    for name in ("sales", "costs", "merge", "fetch", "check", "gather"):
        blocks[name]["inside"] = "outer"
    return {**blocks, "regions": looped()[0]["regions"], "outer": {"type": "logic.loop", "config": {}}}, [
        *(edge.replace("manual.start -> sales", "outer.item -> sales").replace(
            "manual.start -> costs", "outer.item -> costs").replace("gather.value -> report", "outer.results -> report")
          for edge in edges), "gather.value -> outer.result", "manual.start -> regions.after",
        "regions.output -> outer.items"]


def give(env, **values):
    """What the blocks of these names read from now on; None: nothing, so that the block fails."""
    for block, value in values.items():
        (env.root / f"{block}.json").write_text("" if value is None else json.dumps(value), encoding="utf-8")


def what_came_out(env, run_id: int, status: str) -> tuple:
    """How the run ended, what fetch and check ran for, and what report wrote (None: it did not run)."""
    wrote = env.root / "report.json"
    told = json.loads(wrote.read_text(encoding="utf-8")) if wrote.exists() else None
    wrote.unlink(missing_ok=True)
    return status, ran_since(env), told


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("ends", ["failed", "died"])
def test_an_item_carried_on_after_a_typed_value_changed_is_still_made_with_the_old_one(env, ends):
    """The only item fails in check, or Taskloom dies there, after fetch worked. You type another value in fetch and
    run only the Loop: the item goes on from check, with what fetch gave before. Then the list gets a second item, and
    you run only report: the refusal says to run all the items again, as what the first one gave was made with the old
    value, and doing so gives what the whole flow gives. It says so too when you did not run the Loop in between."""
    blocks, edges = looped()
    blocks["check"]["config"]["code"] = DIES + blocks["check"]["config"]["code"]
    give(env, regions=[1], others=[], rates=10)
    (env.root / ("no_1" if ends == "failed" else "dies_1")).touch()
    run(env, write_flow(env, blocks, edges))
    (env.root / "no_1").unlink(missing_ok=True)
    type_another_note(blocks, edges)
    flow = write_flow(env, blocks, edges)
    assert f"or {ALL_ITEMS}); otherwise: " in refused(env, flow, "report")
    ran_since(env)

    assert_succeeded(env, *run(env, flow, "--only", "per_region", "--inputs-from", "1"))
    assert ran_since(env) == ["check1"]
    give(env, regions=[1, 2])
    assert_succeeded(env, *run(env, flow, "--only", "regions", "--inputs-from", "2"))
    assert f"or {ALL_ITEMS}); otherwise: " in refused(env, flow, "report", 3)
    assert_succeeded(env, *run(env, flow, *ALL_ITEMS.split(), "--inputs-from", "3"))
    assert received(env, 4, "report.json") == [[1, 10, "new"], [2, 10, "new"]]


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("flow_of, values", [
    pytest.param(by_line, {}, id="several blocks, up to a Merger of all lines"),
    pytest.param(to_the_end, {}, id="several blocks, to the end"), pytest.param(one_behind, {}, id="one block"),
    pytest.param(by_line, {"sales": None}, id="a line failed"),
    pytest.param(by_line_of_a_splitter, {"sales": None}, id="a line of a Splitter failed"),
    pytest.param(by_line_with_an_if, {}, id="a line gave nothing"),
    pytest.param(by_line_with_a_loop, {"sales": [1, 2], "costs": [3]}, id="a Loop in the runs"),
    pytest.param(in_a_loop, {"regions": [7, 8]}, id="all inside a Loop"),
])
def test_running_from_a_block_that_feeds_the_runs_of_a_merger_runs_them_once_per_line(env, flow_of, values):
    """merge passes on each line as it finishes, and fetch, which it runs for each, also takes rates. rates gives
    another number now, and you run from rates on: fetch and what follows run once for each line, with the new number,
    as when the whole flow runs, and not once for all the lines together."""
    give(env, **{"sales": 1, "costs": 2, "rates": 10, **values})
    flow = write_flow(env, *flow_of())
    what_came_out(env, *run(env, flow)[1:])
    give(env, rates=20)

    from_rates = what_came_out(env, *run(env, flow, "--from", "rates", "--inputs-from", "1")[1:])

    assert from_rates == what_came_out(env, *run(env, flow)[1:]), report(env, 2)
    assert any(ran.startswith("fetch") for ran in from_rates[1])


def nested() -> tuple[dict, list]:
    """looped inside another Loop, outer, which runs it once."""
    blocks, edges = looped()
    for name in ("per_region", "fetch", "check"):
        blocks[name]["inside"] = blocks[name].get("inside") or "outer"
    blocks["outer"] = {"type": "logic.loop", "config": {}, "inputs": {"items": {"type": "list", "value": [0]}}}
    return blocks, [edge.replace("per_region.results -> report", "outer.results -> report") for edge in edges] + [
        "manual.start -> outer.after", "per_region.results -> outer.result"]


FROM_OTHERS = connect("regions.output -> per_region.items", "others.output -> per_region.items")
DIES = "import os\nif os.path.exists(f'dies_{input[0]}'):\n    os.remove(f'dies_{input[0]}')\n    os._exit(3)\n"


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("flow_of, start, now, options, then_runs", [
    pytest.param(looped, "per_region", [1, 5, 3], (), both(5), id="the one that failed"),
    pytest.param(looped, "per_region", [1, 5, 6], (), both(5, 6), id="one that finished too"),
    pytest.param(looped, "per_region", [4, 2, 3], (), ["check2", *both(4)], id="only one that finished"),
    pytest.param(looped, "per_region", [True, 2.0, 3], (), both(True, 2.0), id="equal, of another type"),
    pytest.param(nested, "outer", [1, 5, 6], (), both(5, 6), id="in a Loop in a Loop"),
    pytest.param(looped, "per_region", [1, 5, 6], ("--input", "items=[1, 5, 6]"), both(5, 6), id="a list you choose"),
])
@pytest.mark.parametrize("ends", ["failed", "died"])
def test_carrying_a_loop_on_keeps_what_was_done_for_an_item_only_for_that_item(
        env, flow_of, start, now, options, then_runs, ends):
    """A Loop runs fetch, then check, for 1, 2 and 3. Item 2 fails in check, or Taskloom dies there. You connect another
    list to the Loop, or choose one, and carry the Loop on: an item that is another now runs from the start, also where
    one had finished; one that is the same keeps what was done for it. report gets what the whole flow gives."""
    give(env, regions=[1, 2, 3], others=now, rates=10)
    blocks, edges = flow_of()
    blocks["check"]["config"]["code"] = DIES + blocks["check"]["config"]["code"]
    (env.root / ("no_2" if ends == "failed" else "dies_2")).touch()
    run(env, write_flow(env, blocks, edges))
    (env.root / "no_2").unlink(missing_ok=True)
    ran = ran_since(env)
    if not options:
        FROM_OTHERS(blocks, edges)
    flow = write_flow(env, blocks, edges)

    carried_on = what_came_out(env, *run(env, flow, "--from", start, "--inputs-from", "1", *options)[1:])
    FROM_OTHERS(blocks, edges) if options else None
    whole = what_came_out(env, *run(env, write_flow(env, blocks, edges))[1:])

    assert (carried_on[0], carried_on[2]) == (whole[0], whole[2]) and whole[0] == "success"
    # (3 had not begun when Taskloom died: it runs now, if it is still there)
    assert carried_on[1] == sorted({*then_runs, *(both(3) if "check3" not in ran and 3 in now else ())})


MADE_AGAIN = """
    import polars as pl
    from decimal import Decimal
    nan = float('nan')
    output = {}
"""
NUMBER = ("n = (input[0] if isinstance(input, list) else input['n'] if isinstance(input, dict)\n"
          "     else input.scan().collect()['n'][0])\n")


def item_2_failed(env, regions: str, others: str) -> tuple[dict, list]:
    """Run #1 of looped, whose blocks regions and others make these lists: item 2 failed in check (the cause is gone
    since)."""
    blocks, edges = looped()
    blocks |= {"regions": python(MADE_AGAIN.format(regions), ()), "others": python(MADE_AGAIN.format(others), ())}
    blocks["fetch"]["config"]["code"] = NUMBER + NOTED.format("fetch", "n") + "output = [n, rate, note]"
    give(env, rates=10)
    (env.root / "no_2").touch()
    first_run(env, blocks, edges, ends="failed")
    (env.root / "no_2").unlink()
    ran_since(env)
    return blocks, edges


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("items", [
    pytest.param("[[n, {'x': nan, 'to': ('a', None)}] for n in (1, 2, 3)]", id="lists"),
    pytest.param("[pl.DataFrame({'n': [n], 'x': [nan]}) for n in (1, 2, 3)]", id="tables"),
    pytest.param("[pl.DataFrame({'n': [n] * 150_000}) for n in (1, 2, 3)]", id="large tables"),
    pytest.param("[{'n': n, 'rows': pl.DataFrame({'x': [n]})} for n in (1, 2, 3)]", id="tables in dicts"),
    pytest.param("pl.DataFrame({'n': [1, 2, 3], 'x': [nan, 1.5, None]})", id="rows of a table"),
])
def test_an_item_made_again_that_is_equal_is_the_same_item(env, items):
    """Item 2 of three fails in check. Another block, which makes the same list anew, now gives the Loop its items, and
    you carry the Loop on: only check runs, for item 2. Lists and tables that hold the same are the same."""
    blocks, edges = item_2_failed(env, items, items)
    FROM_OTHERS(blocks, edges)

    assert_succeeded(env, *run(env, write_flow(env, blocks, edges), "--from", "per_region", "--inputs-from", "1"))
    assert ran_since(env) == ["check2"]
    assert received(env, 2, "report.json") == [[n, 10, "old"] for n in (1, 2, 3)]


@pytest.mark.invariant("RR-2")
def test_a_loop_over_tables_carried_on_with_the_same_list_keeps_what_was_done(env):
    """Item 2 of three, each a table, fails in check. You carry the Loop on, with the list it had: only check runs, for
    item 2."""
    tables = "[pl.DataFrame({'n': [n]}) for n in (1, 2, 3)]"
    item_2_failed(env, tables, tables)

    assert_succeeded(env, *run(env, env.root / "flow.yaml", "--from", "per_region", "--inputs-from", "1"))
    assert ran_since(env) == ["check2"]
    assert received(env, 2, "report.json") == [[n, 10, "old"] for n in (1, 2, 3)]


@pytest.mark.invariant("RR-2")
@pytest.mark.parametrize("item", [
    pytest.param("{'n': n, 'to': to}", id="a dict"), pytest.param("[n, to]", id="a list"),
    pytest.param("{'n': n, 'to': {to}}", id="a set"),
    pytest.param("[n, Decimal('1.0' if to == 'a' else '1.00')]", id="a number with more decimals"),
    pytest.param("pl.DataFrame({'n': [n, 0], 'to': [to, 'a']})", id="a table"),
    pytest.param("pl.DataFrame({'n': [n] * (1 if to == 'a' else 2)})", id="a table with one row more"),
])
def test_an_item_that_holds_something_else_is_another_one(env, item):
    """Item 2 of three fails in check. Another block now gives the Loop its items, of which only the second holds
    something else, and you carry the Loop on: fetch and check run for it, from the start, and for no other."""
    now = f"[{item} for n, to in ((1, 'a'), (2, 'b'), (3, 'a'))]"
    blocks, edges = item_2_failed(env, now.replace("'b'", "'a'", 1), now)
    FROM_OTHERS(blocks, edges)

    assert_succeeded(env, *run(env, write_flow(env, blocks, edges), "--from", "per_region", "--inputs-from", "1"))
    assert ran_since(env) == both(2)


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("flow_of, says, then_runs", [
    (looped, "--from per_region --all-items", both(1, 2, 3)), (by_line, "--from rates", both(1, 2))])
def test_the_advice_after_a_run_of_an_older_version_does_not_keep_what_may_be_old(env, flow_of, says, then_runs):
    """The run was made by a version of Taskloom that did not note what each item's result was made of. rates, which the
    items take, gives another number now, and you run it on its own; then only report: the refusal says to run in a way
    that keeps none of the results made of the old number, and doing so gives what the whole flow gives."""
    give(env, regions=[1, 2, 3], others=[], sales=1, costs=2, rates=10)
    first_run(env, *flow_of())
    for path in (env.home / "runs" / "1").rglob("outputs.pickle"):
        kept = pickle.loads(path.read_bytes())
        path.write_bytes(pickle.dumps({name: value for name, value in kept.items() if name != "__made__"}))
    give(env, rates=20)
    flow = env.root / "flow.yaml"
    assert_succeeded(env, *run(env, flow, "--only", "rates", "--inputs-from", "1"))

    assert f"or {says}); otherwise: " in refused(env, flow, "report", 2)
    ran_since(env)
    followed = what_came_out(env, *run(env, flow, *says.split(), "--inputs-from", "2")[1:])
    assert followed[1] == then_runs and followed == what_came_out(env, *run(env, flow)[1:])


# --- which of the blocks connected into it a refused block still needs ----------------------------------------------

# Run #1: broken failed and its error went to note; connect gave a connection, which is not kept; check gave only its
# output "true", so few was left out; nightly took no part, as its Schedule did not fire.
MANY_ENDS = {
    **SALES, "broken": python("output = 1 / 0", ()), "note": python("print(input)", outputs=()),
    "connect": KEEPS_NOTHING, "check": {"type": "logic.if", "config": {"condition": "value > 5"}},
    "many": python("output = 'many'"), "few": python("output = 'few'"),
    "schedule": {"type": "trigger.schedule", "config": {"cron": "0 7 * * *"}}, "nightly": python("output = 1", ()),
}
MANY_EDGES = [
    *AFTER_MANUAL, "manual.start -> broken.after", "broken.error -> note.input", "manual.start -> connect.after",
    "sales.output -> check.value", "check.true -> many.input", "check.false -> few.input",
    "schedule.start -> nightly.after",
]


@pytest.mark.invariant("FX-9")
def test_a_refused_block_names_the_one_block_it_lacks_among_those_that_failed_were_left_out_or_took_no_part(env):
    """After a run you add clean, and blocks that take from it and also from blocks that ended in other ways, each as it
    may: one runs after a block of the Schedule, which took no part; one after the error output of a block that failed;
    one after a block whose result could not be kept; one takes that error as an input; and one takes, into a single
    input, sales' result or what blocks give that gave it nothing. Each lacks clean alone, and says to run from it; that
    gives all five what they need."""
    first_run(env, MANY_ENDS, MANY_EDGES)
    others = {
        "after_nightly": ["nightly.output -> after_nightly.after"],
        "after_the_error": ["broken.error -> after_the_error.after"],
        "after_connect": ["connect.output -> after_connect.after"],
        "reads_the_error": ["broken.error -> reads_the_error.other"],
        "takes_any": [f"{output} -> takes_any.other"
                      for output in ("sales.output", "check.false", "few.output", "nightly.error")],
    }
    flow = write_flow(env, {**MANY_ENDS, "clean": python("output = input"), **{
        name: python("print('ran')", ("value", "other") if any(".other" in e for e in edges) else ("value",), ())
        for name, edges in others.items()}},
        [*MANY_EDGES, "sales.output -> clean.input", *(f"clean.output -> {name}.value" for name in others),
         *(edge for edges in others.values() for edge in edges)])

    said = {name: refused(env, flow, name) for name in others}

    assert said == dict.fromkeys(others, f"{not_run('clean')}: {run_from('clean')}")
    from_there(env, flow, "clean")
    ran = dict(env.query("SELECT block, status FROM blocks WHERE run_id=2"))
    assert ran == dict.fromkeys(["clean", *others], "success"), report(env, 2)


@pytest.mark.invariant("FX-9")
def test_a_block_that_runs_after_a_failed_one_says_to_run_from_the_failed_one(env):
    """broken fails. You add report, which takes sales' result and is to run after broken, and run only report: it says
    that broken failed and to run from it."""
    first_run(env, MANY_ENDS, MANY_EDGES)
    flow = write_flow(env, {**MANY_ENDS, "report": python("print(input)", outputs=())},
                      [*MANY_EDGES, "sales.output -> report.input", "broken.output -> report.after"])

    assert refused(env, flow, "report") == (
        f"report would not run: broken, before it, failed: {run_from('broken')}")


# --- a start after an update ----------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-4")
def test_an_older_version_stays_when_a_scheduled_path_no_file_can_have_is_written_inside_it(
        env, drive, monkeypatch):
    """Taskloom was updated. The list of scheduled flows has one written inside 0.37.0's folder, at a path with a NUL
    character, which no file can have: a start goes by the path as it is written, keeps 0.37.0 and says which flow it
    holds. It removes the two older versions that hold none."""
    taskloom = just_updated(env, monkeypatch)
    add_nobodys(taskloom)
    flow = taskloom.folders.programs / NOBODYS / "dri\0ve" / "nightly.yaml"
    Home(env.home).set_scheduled(flow, True)

    _, lines = a_start(taskloom, drive)

    assert versions(taskloom) == sorted(["0.38.0", NOBODYS, __version__]), lines
    assert [line for line in lines if NOBODYS in line and "holds a scheduled flow" in line], lines
