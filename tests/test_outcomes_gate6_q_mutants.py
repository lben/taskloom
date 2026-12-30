"""Stage 7b, gate 6: carrying a group on by hand a second time, and a Loop's item holding a password where the run
cannot write it as *** (docs/promises/reliable-io.yaml RL-17 and RL-18), checked where outcomes' mutation run found the
tests silent. A Loop carried on keeps the results of the items that worked in the run it carries on from; carried on
again from that run, those items still keep them (they are not run a third time). Likewise a Merger set to each line
as it finishes, run again from it twice. And Run from this block on, on a Loop one of whose items failed holding a
stored password inside a pair (which the run cannot write as ***), still asks whether to carry on; and so when
the item that worked holds it.

Through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock) only, with the test
blocks of tests/test_group_modes.py (test.step, its plan per key "<block>/<what it got>": "fail" or "ok") and of
tests/test_outcomes_engine.py (test.outside: "nothing" did nothing and failed); each notes its runs in a journal. What
Run from this block on asks of a Loop, and what hovering it names as not kept in a loaded run, are read from a run's
folder as the editor reads them (engine.unfinished_items, engine.not_kept)."""

import pytest
import yaml
from test_group_modes import MANUAL, each_line_flow, home_of, plan, python, run, starts, step, write_flow
from test_outcomes_engine import ITEMS_IN, finished, loop, outside, run_outside
from test_outcomes_gaps import runs_flow
from test_outcomes_reliable_io_mutants import PASSWORD, asked, counted, named_not_kept


def logs(ran, block: str) -> list[tuple[str, str]]:
    """The block's Log lines in the run: (level, message)."""
    return [(e["level"], e["message"]) for e in ran.logs(block)]


# --- carrying on a second time ----------------------------------------------------------------------------------------

def hold(folder, inside=None, y=250) -> dict:
    """hold: a Python Code block that notes what it got in hold.txt, a line each run, and gives an open lock, which
    cannot be saved: its results are never kept, so carrying on runs it again (the guide: `hold runs again: its
    results were not kept`)."""
    code = f"import threading\nopen({str(folder / 'hold.txt')!r}, 'a', encoding='utf-8').write(f'{{input}}\\n')\n" \
           "output = threading.Lock()"
    return python(code, x=0, y=y, inside=inside)


def held(folder) -> list[str]:
    """What hold got, a run each, in order."""
    path = folder / "hold.txt"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.mark.invariant("RL-17")
def test_carrying_a_loop_on_twice_runs_nothing_of_the_items_that_finished_in_the_first_run(tmp_path):
    """RL-17 and the guide ("Carry on ... runs only the items that did not finish ...: its blocks that worked there
    keep their results, and so do the items that finished"), twice: a Loop over i1 to i3, going on with the others;
    inside it work, and hold, whose results are never kept. Item 3's work fails in run 1. Carrying it on runs only
    item 3 (hold again, as its results were not kept, and work), which fails again. Carrying it on from that run runs
    only item 3 again, which works: items 1 and 2, which finished in run 1, run nothing (not even hold), the Loop's
    first Log line says they keep their results from run 2, and the Loop passes on all three."""
    flow = write_flow(tmp_path, {
        "manual": MANUAL, "make": python("output = ['i1', 'i2', 'i3']", inputs=(), x=-600), "each": loop(mode="G"),
        "work": step("work", x=0, y=100, inside="each"), "hold": hold(tmp_path, inside="each"),
    }, [*ITEMS_IN, "each.item -> work.input", "each.item -> hold.input", "work.output -> each.result"])
    plan(tmp_path, {"work/i3": ["fail", "fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed" and starts(tmp_path) == ["work/i1", "work/i2", "work/i3"]
    assert sorted(held(tmp_path)) == ["i1", "i2", "i3"]
    second = run(tmp_path, flow, run_from="each", inputs_from=first.run_id)
    assert second.status == "failed" and starts(tmp_path)[3:] == ["work/i3"] and held(tmp_path)[3:] == ["i3"]

    third = run(tmp_path, flow, run_from="each", inputs_from=second.run_id)

    assert starts(tmp_path)[4:] == ["work/i3"] and held(tmp_path)[4:] == ["i3"], held(tmp_path)
    assert ("INFO", f"3 items, 1 at the same time; items 1 and 2 keep their results from run #{second.run_id}, where "
                    "they succeeded") in logs(third, "each"), logs(third, "each")
    assert third.status == "success" and third.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-18")
def test_running_again_from_a_merger_twice_runs_nothing_of_the_lines_runs_that_finished_in_the_first_run(tmp_path):
    """RL-18 (RL-17 for a Merger's runs), twice: a Merger set to each line as it finishes, going on with the others,
    runs work and hold (whose results are never kept) once per line of l1 to l3; the run for l3 fails in work in run
    1. Run again from the Merger, only the run for l3 runs (hold again, and work), and fails again. Run again from the
    Merger from that run, only the run for l3 runs again, and works: the runs for l1 and l2, which finished in run 1,
    run nothing (not even hold)."""
    flow = each_line_flow(tmp_path, 3, mode="G")
    written = yaml.safe_load(flow.read_text(encoding="utf-8"))
    written["blocks"]["hold"] = hold(tmp_path, y=300)
    written["edges"].append("merge.value -> hold.input")
    flow.write_text(yaml.safe_dump(written, sort_keys=False), encoding="utf-8")
    plan(tmp_path, {"work/i3": ["fail", "fail"]})
    first = run(tmp_path, flow)
    assert first.status == "failed" and sorted(held(tmp_path)) == ["i1", "i2", "i3"]
    before = len(starts(tmp_path))
    second = run(tmp_path, flow, run_from="merge", inputs_from=first.run_id)
    assert second.status == "failed" and starts(tmp_path)[before:] == ["work/i3"] and held(tmp_path)[3:] == ["i3"]
    before = len(starts(tmp_path))

    third = run(tmp_path, flow, run_from="merge", inputs_from=second.run_id)

    assert starts(tmp_path)[before:] == ["work/i3"] and held(tmp_path)[4:] == ["i3"], held(tmp_path)
    assert third.status == "success"


# --- a Loop's item holding a password where the run cannot write it as *** -------------------------------------------

def pair_logins_flow(folder, password_to: str):
    """manual -> make (a list of logins, to a and to b; the login to `password_to` is the pair ("app", the stored
    password app.pw), the other None) -> each (a Loop over them, going on with the others): who (the login's to) ->
    send (test.outside: send/a, send/b)."""
    home_of(folder).set_secret("app.pw", PASSWORD)
    login = {"a": "None", "b": "None", password_to: "('app', secret('app.pw'))"}
    return write_flow(folder, {
        "manual": MANUAL,
        "make": python(f"output = [{{'to': 'a', 'login': {login['a']}}}, {{'to': 'b', 'login': {login['b']}}}]",
                       inputs=(), x=-600),
        "each": loop(mode="G"),
        "who": python("output = input['to']", y=100, inside="each"),
        "send": outside("send", x=300, y=100, inside="each"),
    }, [*ITEMS_IN, "each.item -> who.input", "who.output -> send.input", "send.output -> each.result"])


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_failed_item_holds_a_password_in_a_pair_is_asked_about_as_any_other(tmp_path):
    """RL-17: a Loop over a list of logins, going on with the others; item b's login is a pair holding a stored
    password, and its send did nothing and failed; item a's worked. Run from this block on, on the Loop, asks whether
    to carry on (1 of 2 done, 1 failed), and hovering the Loop names no `__items__` as not kept: the password of the
    item that failed is no reason to lose what the Loop kept of its items."""
    flow = pair_logins_flow(tmp_path, password_to="b")
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_item_that_worked_holds_a_password_in_a_pair_is_asked_about_as_any_other(tmp_path):
    """RL-17: as above, but the pair holding the stored password is item a's login, and item a worked. Run from this
    block on, on the Loop, asks whether to carry on (1 of 2 done, 1 failed), and hovering the Loop names no
    `__items__` as not kept, as when the password is in a text of the item (tests/test_outcomes_reliable_io_mutants.py,
    test_a_loop_whose_item_holds_a_password_is_asked_about_as_any_other)."""
    flow = pair_logins_flow(tmp_path, password_to="a")
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


@pytest.mark.invariant("RL-15")
@pytest.mark.invariant("RL-17")
def test_a_loop_that_left_an_item_holding_a_password_in_a_pair_with_no_repeat_is_asked_about_as_any_other(tmp_path):
    """RL-17, RL-15: a Loop over a list of logins, going on with the others; item b's login is a pair holding a stored
    password, and its send began sending, then failed (needs you); item a's worked. Running from make (the block
    before the Loop) with --no-repeat leaves item b as it was and runs item a again. Run from this block on, on the
    Loop, then asks whether to carry on (1 of 2 done, 1 needs you), and hovering the Loop names no `__items__` as not
    kept, as when the password is in a text of the item (tests/test_outcomes_reliable_io_mutants.py,
    test_a_loop_that_left_an_item_holding_a_password_with_no_repeat_is_asked_about_as_any_other)."""
    flow = pair_logins_flow(tmp_path, password_to="b")
    plan(tmp_path, {"send/b": ["may"]})
    first = run_outside(tmp_path, flow)
    assert first.status == "failed"

    again = run(tmp_path, flow, run_from="make", inputs_from=first.run_id, repeat=False)

    assert again.status == "failed" and starts(tmp_path) == ["send/a", "send/b", "send/a"]
    assert asked(tmp_path, again) == counted(done=1, needs_you=1)
    assert "__items__" not in named_not_kept(tmp_path, again), named_not_kept(tmp_path, again)


@pytest.mark.invariant("RL-15")
def test_no_repeat_on_a_merger_whose_last_line_was_deleted_since_leaves_nothing_and_succeeds(tmp_path):
    """RL-15: a Merger set to each line as it finishes over l1 to l3; the run for l3 began sending and failed (needs
    you). l3 is deleted, and you run from the Merger with --no-repeat: there is no line that needs you now, the two
    others keep their results, nothing is sent, and the run works."""
    flow, _, last, merger = runs_flow(tmp_path, "G")
    plan(tmp_path, {last: ["may"]})
    first = run_outside(tmp_path, flow)
    before = starts(tmp_path)
    assert first.status == "failed" and {"send/i1", "send/i2", "send/i3"} <= set(before), before
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    del data["blocks"]["l3"]
    data["edges"] = [edge for edge in data["edges"] if "l3." not in edge]
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    again = run_outside(tmp_path, flow, run_from=merger, inputs_from=first.run_id, repeat=False)

    assert (again.status, finished(again, merger)) == ("success", ["success"]), logs(again, merger)
    assert starts(tmp_path) == before


@pytest.mark.invariant("RR-8")
def test_running_from_a_block_beside_a_merger_set_to_each_line_leaves_the_merger_and_its_runs_alone(tmp_path):
    """RR-8 (the guide: Run from this block on runs "that block and every block after it"): beside a Merger set to each
    line as it finishes, whose runs send i1 to i3, aside gives to note. Running from aside runs it and note, and sends
    nothing."""
    flow, *_ = runs_flow(tmp_path, "S")
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    data["blocks"] |= {"aside": step("aside", gives="a", x=0, y=400), "note": step("note", x=300, y=400)}
    data["edges"] += ["manual.start -> aside.input", "aside.output -> note.input"]
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    first = run_outside(tmp_path, flow)
    before = starts(tmp_path)
    assert first.status == "success" and {"send/i1", "send/i2", "send/i3", "note/a"} <= set(before), before

    again = run_outside(tmp_path, flow, run_from="aside", inputs_from=first.run_id)

    ran = starts(tmp_path)[len(before):]
    assert again.status == "success" and [key.partition("/")[0] for key in ran] == ["aside", "note"], ran
