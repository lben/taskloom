"""Stage 8c, gate 6: what mutation testing found unchecked about a re-run that carries on from an earlier run after a
block was renamed, or deleted and replaced by a new block of its name (docs/promises/reliable-io.yaml RL-17,
docs/promises/outcomes.yaml RL-14, docs/promises/reruns.yaml RR-2, docs/promises/panels-in-context.yaml NB-4): what
the new run takes over from the earlier one goes to each block by the name it has now, and only that.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock), with its test
block test.step and tests/test_outcomes_engine.py's test.outside, which note each of their runs in a journal (the
key "<name>/<what it got>", the name being the block's own setting, which a rename leaves as it is). A rename and a
replaced block are written into the flow file as the editor saves them: the renamed block with an id line naming
its old name, the new block with an id of its own."""

from pathlib import Path

import pytest
import yaml
from test_group_modes import MANUAL, journal, loop_flow, plan, python, run, starts, write_flow
from test_outcomes_engine import outside, run_outside

NEW_ID = "b-0123456789ab"  # (the id the editor gives a block put on the canvas: never a name a block had)


def renamed(flow: Path, old: str, new: str) -> Path:
    """The flow file as the editor saves it once block `old` is renamed `new`: in its place, with an id line naming
    its old name (a block renamed before keeps the id line it has), and its connections."""
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    blocks = {(new if block == old else block): ({**spec, "id": spec.get("id", old)} if block == old else spec)
              for block, spec in data["blocks"].items()}
    edges = [" -> ".join(new + end[len(old):] if end.startswith(f"{old}.") else end for end in edge.split(" -> "))
             for edge in data["edges"]]
    return write_flow(flow.parent, blocks, edges)


def replaced(flow: Path, block: str, spec: dict) -> Path:
    """The flow file once `block` is deleted and a new block put on the canvas gets its name: `spec`, with an id of
    its own; its connections stay."""
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    data["blocks"][block] = {**spec, "id": NEW_ID}
    return write_flow(flow.parent, data["blocks"], data["edges"])


def code(flow: Path, block: str, text: str) -> Path:
    """The flow file once the code of the Python Code block `block` is changed to `text`."""
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    data["blocks"][block]["config"]["code"] = text
    return write_flow(flow.parent, data["blocks"], data["edges"])


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("old, new", [("pre", "fetch"), ("make", "items")],
                         ids=["a_block_inside_the_loop_renamed", "the_block_giving_the_items_renamed_items"])
def test_carrying_a_loop_on_after_a_block_was_renamed_runs_only_the_item_that_failed_from_where_it_failed(tmp_path,
                                                                                                           old, new):
    """Items i1 to i3 go through pre, then work, inside the Loop (go on with the others); work failed on i2. You rename
    pre (to fetch), or the block giving the items (to items, the word of a Loop's own folder for them), then run from
    the Loop on, carrying on: only work runs again, for i2; pre is not run again for any item, and every item has its
    result."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"], inner=("pre", "work"), mode="G")
    plan(tmp_path, {"work/i2": ["fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed"
    before = len(starts(tmp_path))
    renamed(flow, old, new)

    again = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)

    assert starts(tmp_path)[before:] == ["work/i2"]
    assert again.status == "success" and again.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-14")
def test_a_part_done_block_carries_on_from_where_it_stopped_after_another_block_was_replaced(tmp_path):
    """archive and send each did a part of their work and failed. You delete archive and put a new block named archive
    in its place, then run from send on with the inputs of that run: send carries on with the part it did (it does
    not do it again) and works, with what make gave there."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "archive": outside("archive", y=300),
                                 "make": python("output = 'x'", inputs=(), x=-300), "send": outside("send")},
                      ["manual.start -> archive.after", "manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"archive/None": ["part"], "send/x": ["part", "ok"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed" and sorted(starts(tmp_path)) == ["archive/None", "send/x"]
    replaced(flow, "archive", python("output = 'new'", inputs=()))

    again = run(tmp_path, flow, run_from="send", inputs_from=first.run_id)

    assert again.status == "success" and again.output("send", "output") == "x"
    done = [e["done"] for e in journal(tmp_path) if e["at"] == "start" and e["key"] == "send/x"]
    assert done == [[], [{"source": "send/x#1", "target": "send/x#1.done", "step": "copied"}]]


@pytest.mark.invariant("RR-2")
def test_a_block_run_alone_after_a_run_from_an_earlier_block_gets_what_that_block_gives_now(tmp_path):
    """load gave one and clean ran; you ran clean alone. You change load's code to give two and run from load on, with
    the inputs of clean's run alone: clean gets two. Run clean alone again, with the inputs of that run: it gets two
    again, not the one it got when it ran alone before."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "load": python("output = 'one'", inputs=(), x=-300),
                                 "clean": python("output = input + ', cleaned'")},
                      ["manual.start -> load.after", "load.output -> clean.input"])
    first = run(tmp_path, flow)
    alone = run(tmp_path, flow, only="clean", inputs_from=first.run_id)
    assert alone.output("clean", "output") == "one, cleaned"
    code(flow, "load", "output = 'two'")
    again = run(tmp_path, flow, run_from="load", inputs_from=alone.run_id)
    assert again.output("clean", "output") == "two, cleaned"

    last = run(tmp_path, flow, only="clean", inputs_from=again.run_id)

    assert last.status == "success" and last.output("clean", "output") == "two, cleaned"


@pytest.mark.invariant("NB-4")
def test_a_block_run_alone_again_after_a_block_before_it_was_renamed_gets_its_input_by_the_name_now(tmp_path):
    """orders and prices both feed report, whose Python Code gets them as one input by the block they came from; you
    ran report alone. You rename orders to sales and run report alone again, with the inputs of that run: what orders
    gave comes under sales, as report's code now reads it."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "orders": python("output = 'ordered'", inputs=(), x=-300),
                                 "prices": python("output = 'priced'", inputs=(), x=-300, y=200),
                                 "report": python("output = input")},
                      ["manual.start -> orders.after", "manual.start -> prices.after", "orders.output -> report.input",
                       "prices.output -> report.input"])
    first = run(tmp_path, flow)
    alone = run(tmp_path, flow, only="report", inputs_from=first.run_id)
    assert alone.output("report", "output") == {"orders": "ordered", "prices": "priced"}
    renamed(flow, "orders", "sales")

    again = run(tmp_path, flow, only="report", inputs_from=alone.run_id)

    assert again.status == "success" and again.output("report", "output") == {"sales": "ordered", "prices": "priced"}


@pytest.mark.invariant("NB-4")
def test_a_block_run_alone_after_an_earlier_block_was_renamed_back_to_its_first_name_gets_its_input(tmp_path):
    """fetch feeds clean. You rename fetch to load and run the flow, then rename load back to fetch and run clean
    alone, with the inputs of that run: it runs, with what load gave there."""
    flow = write_flow(tmp_path, {"manual": MANUAL, "fetch": python("output = 'fetched'", inputs=(), x=-300),
                                 "clean": python("output = input + ', cleaned'")},
                      ["manual.start -> fetch.after", "fetch.output -> clean.input"])
    renamed(flow, "fetch", "load")
    first = run(tmp_path, flow)
    assert first.status == "success" and first.output("load", "output") == "fetched"
    renamed(flow, "load", "fetch")

    again = run(tmp_path, flow, only="clean", inputs_from=first.run_id)

    assert again.status == "success" and again.output("clean", "output") == "fetched, cleaned"
