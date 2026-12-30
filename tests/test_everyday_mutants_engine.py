"""Run only this block, refused: from which block the refusal says to run (taskloom/engine.py _run_first and
_Now.lacking), where a bug planted there (docs/promises/everyday-fixes.mutants.yaml) was seen by no other test. Through
`taskloom run --only`, whose refusal is the one the editor shows. And the older versions of Taskloom a start after an
update keeps (taskloom/update.py), with the packaged Taskloom of tests/packaged_windows.py."""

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
