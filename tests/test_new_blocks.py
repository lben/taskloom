"""A block just put on the canvas is new, whatever its name, and a block you rename or bring back is still itself
(docs/promises/panels-in-context.yaml, NB-1 to NB-4).

Driven through the real editor (the `win` fixture), real runs, `taskloom run`, and the scheduler service with stand-in
runs. How the flow file holds a block's id is not said here: `ids` gives whatever a block's part of the file has beyond
what a flow of 0.47 can have, and what matters is what the user sees."""

import os
import re
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator  # noqa: E402

from taskloom.editor.canvas import OFF  # noqa: E402
from tests.test_check_table import check_table, compared_with_last_run  # noqa: E402
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_lines import menu_action, start_from, wait_runs  # noqa: E402
from tests.test_log_in_context import messages, run_now, runs_shown  # noqa: E402
from tests.test_log_runs_from_elsewhere import TWO_LOOKS, comes, going, open_gate, speaks_twice  # noqa: E402
from tests.test_panels_in_context import (canvas_texts, places, preview_data, runs_listed, select_several,  # noqa: E402
                                          texts)
from tests.test_paths_editor_editing import clean, field, menu, save_as, type_in  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, eventually, open_the_editor, run_elsewhere,  # noqa: E402
                                             running_run, write_blocks)
from tests.test_rerun_carries_on import RUN_ONLY  # noqa: E402
from tests.test_scheduler_held_times import check, clock  # noqa: E402
from tests.test_scheduler_mutants_times import began, fake_runs, told  # noqa: E402
from tests.test_scheduler_new_promises import flow_yaml, schedule  # noqa: E402

assert fake_runs  # (a fixture these tests use)

FILE_OF_TODAY = {"type", "version", "config", "retry", "timeout", "ui", "inside", "inputs", "safe_to_repeat"}
NO_ENVIRONMENT = {"use_environment": None}  # (a new Python Code block runs in your own environment: none in the tests)
RUN_FROM = "Run from this block on, with the same inputs"


class Shown(NamedTuple):
    """What the window shows of a block when it is the one selected."""
    status: str | None  # its mark on the canvas
    log: list[str]
    preview: str
    runs: list[int]  # in Run history


NOTHING = Shown(None, [], "", [])


def shows(win, tab, block: str) -> Shown:
    """(`off` on the canvas is no result: no start block leads to the block.)"""
    select_several(tab, block)
    status = tab.scene.nodes[block].status
    return Shown(None if status == OFF[0] else status, messages(win), preview_data(win), runs_listed(win))


def speaks(text: str) -> dict:
    """A block that prints "<text> speaks" and gives "<text> gave"."""
    return {"type": "logic.python", "config": {"inputs": [], "code": f"print('{text} speaks')\noutput = '{text} gave'"}}


def ran(run: int, *earlier: int, text: str) -> Shown:
    """What a block of `speaks` shows after `run` (its earlier runs are in Run history too)."""
    return Shown("success", [f"{text} speaks"], f"{text} gave", [run, *earlier])


def flow_of(path: Path, *names: str, **more) -> Path:
    """manual -> each of `names`, a block that speaks its own name."""
    blocks = {"manual": MANUAL, **{name: speaks(name) for name in names}, **more}
    for n, (name, spec) in enumerate(blocks.items()):
        blocks[name] = {**spec, "ui": {"x": 300 * (n % 8), "y": 250 * (n // 8)}}
    return write_blocks(path, blocks, [f"manual.start -> {name}.after" for name in names])


def add(win, tab, type_id: str) -> str:
    """Double-click a type in the Blocks list: the new block's name."""
    before, items = set(tab.doc.blocks), QTreeWidgetItemIterator(win.palette_panel.tree)
    while items.value() is not None and items.value().data(0, Qt.UserRole) != type_id:
        items += 1
    assert items.value() is not None, f"{type_id} is not in the Blocks list"
    win.palette_panel.tree.itemDoubleClicked.emit(items.value(), 0)
    QApplication.processEvents()
    (new,) = set(tab.doc.blocks) - before
    return new


def delete(tab, *blocks: str):
    """Select `blocks` and press Delete."""
    select_several(tab, *blocks)
    tab.view.setFocus()
    QTest.keyClick(tab.view, Qt.Key_Delete)
    QApplication.processEvents()
    assert not set(blocks) & set(tab.doc.blocks)


def rename(win, tab, block: str, name: str):
    """Type `name` in the block's Name in Properties."""
    select_several(tab, block)
    type_in(field(win, "Name"), name)
    QApplication.processEvents()
    assert name in tab.doc.blocks and block not in tab.doc.blocks


def copy_and_paste(win, tab, block: str, into=None) -> str:
    """Copy `block` and paste it (`into`: another flow's tab): the copy's name."""
    into = into or tab
    select_several(tab, block)
    menu(win, "Copy").trigger()
    win.tabs.setCurrentWidget(into)
    before = set(into.doc.blocks)
    menu(win, "Paste").trigger()
    QApplication.processEvents()
    (new,) = set(into.doc.blocks) - before
    return new


def opened_again(win, tab, flow: Path, run: int | None = None):
    """The flow saved, closed and opened again, and its last run `run` opened from Run history (a flow opens without
    an earlier run's marks)."""
    assert win.save(tab)
    win.close_tab(tab)
    return with_run(win, win.open_flow(flow), run)


def after_a_restart(win, qtbot, tab, flow: Path, run: int | None = None):
    """The flow saved and the editor started again: (the new window, the flow's tab, with `run` opened)."""
    assert win.save(tab)
    later = open_the_editor(qtbot, win.home)
    return later, with_run(later, later.open_flow(flow), run)


def with_run(win, tab, run: int | None):
    if run is not None:
        tab.scene.clearSelection()
        double_click(win, run)
    return tab


def ids(flow: Path) -> dict:
    """{block: what its part of the file holds beyond what a flow of 0.47 can have}, for each block with any."""
    blocks = yaml.safe_load(flow.read_text(encoding="utf-8"))["blocks"]
    more = {block: [value for key, value in spec.items() if key not in FILE_OF_TODAY] for block, spec in blocks.items()}
    return {block: values for block, values in more.items() if values}


# --- the flow file: an id only for a block that is added or renamed ---------------------------------------------------

@pytest.mark.invariant("NB-3")
def test_a_flow_of_today_opens_runs_and_saves_unchanged(win, qtbot, tmp_path):
    """A flow file as Taskloom saves it today. You open it, run it, look at its blocks, change a setting and take it
    back, and save: the file is the same, letter for letter. You move a block and save: only its place differs. Its
    blocks keep their results from before, in Run history too."""
    flow = flow_of(tmp_path / "today.yaml", "load", "clean")
    tab = win.open_flow(flow)
    tab.doc.set_block_value("load", "code", "print('load speaks')\noutput = 'load gave'\n")
    assert win.save(tab)  # (now as Taskloom writes it)
    win.close_tab(tab)
    today = flow.read_bytes()

    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    before = {block: shows(win, tab, block) for block in ("load", "clean")}
    tab.doc.set_block_value("load", "code", "output = 1")
    menu(win, "Undo").trigger()
    assert win.save(tab)
    assert flow.read_bytes() == today

    tab = opened_again(win, tab, flow, run)
    assert flow.read_bytes() == today
    assert {block: shows(win, tab, block) for block in ("load", "clean")} == before
    tab.doc.move_blocks({"load": (40, 500)})
    assert win.save(tab)
    was, now = today.decode().splitlines(), flow.read_text(encoding="utf-8").splitlines()
    assert len(was) == len(now) and {b.strip() for a, b in zip(was, now) if a != b} == {"x: 40", "y: 500"}


@pytest.mark.invariant("NB-3")
def test_only_a_block_that_is_added_or_renamed_gets_a_line_in_the_file(win, qtbot, tmp_path):
    """You add a block and rename another, and save: the file has an id for these two and is as it was for the rest.
    The renamed one's says its old name; the new one's is no name a block of this flow has or had."""
    flow = flow_of(tmp_path / "lines.yaml", "load", "clean", "report")
    before = yaml.safe_load(flow.read_text(encoding="utf-8"))["blocks"]
    tab = win.open_flow(flow)
    new = add(win, tab, "logic.python")
    rename(win, tab, "clean", "tidy")
    assert win.save(tab)

    found = ids(flow)
    assert set(found) == {new, "tidy"}, found
    assert found["tidy"] == ["clean"] and len(found[new]) == 1, found
    assert found[new][0] not in {new, *before, "tidy"}
    after = yaml.safe_load(flow.read_text(encoding="utf-8"))["blocks"]
    assert {block: after[block] for block in ("manual", "load", "report")} == {
        block: before[block] for block in ("manual", "load", "report")}


@pytest.mark.invariant("NB-3")
def test_save_as_takes_the_ids_along_and_leaves_the_runs_with_the_file_they_ran_from(win, qtbot, tmp_path, monkeypatch):
    """You rename a block, paste another, run the flow and choose File → Save as…: the copy has the ids of the
    original. Opened again, the copy's blocks show nothing until it runs, and then that run only. The original file is
    as it was, and its blocks have their results."""
    flow, copy = flow_of(tmp_path / "original.yaml", "load", "clean"), tmp_path / "copy.yaml"
    tab = win.open_flow(flow)
    rename(win, tab, "clean", "tidy")
    pasted = copy_and_paste(win, tab, "load")
    run = run_now(win, qtbot, tab)
    assert shows(win, tab, "tidy") == ran(run, text="clean")
    original = flow.read_bytes()
    save_as(monkeypatch, copy)
    menu(win, "Save as…").trigger()

    assert ids(copy) == ids(flow) and set(ids(copy)) == {"tidy", pasted}
    assert flow.read_bytes() == original
    tab = opened_again(win, win.current, copy)
    assert {block: shows(win, tab, block) for block in ("load", "tidy")} == {"load": NOTHING, "tidy": NOTHING}
    again = run_now(win, qtbot, tab)
    assert shows(win, tab, "tidy") == ran(again, text="clean")
    win.close_tab(tab)
    tab = with_run(win, win.open_flow(flow), run)
    assert shows(win, tab, "tidy") == ran(run, text="clean")


@pytest.mark.invariant("NB-3")
def test_no_message_panel_or_name_shows_a_blocks_id(env, win, qtbot, tmp_path):
    """A new block fails in the editor and in a terminal; then it gets a mistake in a setting, and Validate and
    `taskloom validate` check its flow: its id is in the file and in nothing you read, neither in the window with the
    block selected, nor in Validate's message box, nor in what the commands print, nor in the run history's messages."""
    flow = flow_of(tmp_path / "hidden.yaml", "load")
    tab = win.open_flow(flow)
    new = add(win, tab, "logic.python")
    tab.doc.set_block_values(new, {"code": "print('it speaks')\nraise ValueError('it broke')", **NO_ENVIRONMENT})
    tab.doc.connect("manual", "start", new, "after")
    assert win.save(tab)
    assert set(ids(flow)) == {new}, "the added block has no id in the file"
    (its_id,) = ids(flow)[new]
    id_word = re.compile(rf"(?<!\w){re.escape(str(its_id))}(?!\w)")
    start_from(win, tab, "manual")
    wait_runs(qtbot, tab, 1)

    read = {}
    for command in ("run", "validate"):
        if command == "validate":
            tab.doc.set_block_value(new, "colour", 3)  # (a flow with such a mistake does not start)
            menu(win, "Validate").trigger()
            read["Validate"] = str(win.message_boxes)
            win.message_boxes.clear()
        done = env.taskloom(command, flow)
        read[f"taskloom {command}"] = done.stdout + done.stderr
    for selected in ((new,), ()):
        select_several(tab, *selected)
        read.update({f"{place} with {selected} selected": texts(widget) for place, widget in places(win).items()
                     if widget is not None})
        read[f"the canvas with {selected} selected"] = canvas_texts(tab)
    assert "it broke" in read["taskloom run"], read["taskloom run"]
    assert all(f"{new}: unknown setting" in read[place] for place in ("Validate", "taskloom validate")), read
    for sql in ("SELECT message FROM logs", "SELECT error FROM blocks", "SELECT summary FROM blocks",
                "SELECT started_by FROM runs"):
        read[sql] = "\n".join(str(value) for (value,) in env.query(sql))
    assert {where for where, text in read.items() if id_word.search(text)} == set()


# --- NB-1: a block just put on the canvas -----------------------------------------------------------------------------

NEVER_RUNS = {  # (new on the canvas like the others, checked too; only a run of it cannot be waited for)
    "servers.api_session": "a Session is a box around blocks: it does not run",
}


@pytest.mark.invariant("NB-1")
@pytest.mark.parametrize("gone", ["deleted_here", "in_an_earlier_version_of_the_file"])
def test_a_new_block_of_every_type_shows_nothing_of_an_earlier_block_of_its_name(win, qtbot, tmp_path, gone):
    """The flow had a block under every name Taskloom gives a new block, and ran. You delete them here, or the file no
    longer had them when you opened it, and you add one block of every type from the Blocks list: each gets the name of
    one that ran, and shows no mark, no Log line, no output and no run. The same once you have saved, closed and opened
    the flow, and after a restart, with that run opened from Run history."""
    names = {type_id: type_id.split(".")[-1] for type_id in win.registry.blocks}
    assert set(NEVER_RUNS) <= set(names) and len(set(names.values())) == len(names)
    flow = write_blocks(tmp_path / "every.yaml", {"begin": MANUAL, **{name: speaks(name) for name in names.values()}},
                        [f"begin.start -> {name}.after" for name in names.values()])
    if gone == "deleted_here":
        tab = win.open_flow(flow)
        start_from(win, tab, "begin")
        run = wait_runs(qtbot, tab, 1)
        assert shows(win, tab, "inspect")[:3] == ran(run, text="inspect")[:3]
        delete(tab, *names.values())
    else:
        run = run_elsewhere(win, flow)
        write_blocks(flow, {"begin": MANUAL}, [])
        tab = win.open_flow(flow)

    for n, (type_id, name) in enumerate(names.items()):
        assert add(win, tab, type_id) == name
        tab.doc.move_blocks({name: (600 * (n % 9), 400 * (n // 9) + 400)}, {name: None})

    def not_new(window, its_tab) -> dict:
        found = {name: shows(window, its_tab, name) for name in names.values()}
        return {name: what for name, what in found.items() if what != NOTHING}

    wrong = {"added": not_new(win, tab)}
    assert win.save(tab)
    wrong["saved"] = not_new(win, tab)
    tab = opened_again(win, tab, flow, run)
    wrong["opened again"] = not_new(win, tab)
    later, tab = after_a_restart(win, qtbot, tab, flow, run)
    wrong["after a restart"] = not_new(later, tab)
    assert not any(wrong.values()), {when: (len(found), list(found.items())[:2]) for when, found in wrong.items()}


@pytest.mark.invariant("NB-1")
@pytest.mark.parametrize("box", ["logic.loop", "servers.api_session"])
def test_a_new_block_inside_a_loop_or_a_session_shows_nothing_of_an_earlier_one(win, qtbot, tmp_path, box):
    """A block inside a Loop, or inside a Session, has run. You delete it, add another and put it inside in its place:
    it has the same name and shows nothing, also with that run opened after the flow was closed."""
    inside = {"logic.loop": ("logic.python", {"code": "print('it speaks')\noutput = input"}),
              "servers.api_session": ("servers.api_request", {"url": "http://127.0.0.1:9/", "method": "GET"})}[box]
    name = inside[0].split(".")[-1]
    blocks = {"manual": MANUAL, "names": {"type": "logic.python", "config": {"inputs": [], "code": "output = [1, 2]"}},
              "box": {"type": box, "ui": {"x": 600, "y": 0}},
              name: {"type": inside[0], "config": inside[1], "inside": "box", "ui": {"x": 660, "y": 120}}}
    edges = ["manual.start -> names.after"] + (["names.output -> box.items", f"box.item -> {name}.input"]
                                               if box == "logic.loop" else [f"names.done -> {name}.after"])
    flow = write_blocks(tmp_path / "box.yaml", blocks, edges)
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    before = shows(win, tab, name)
    assert before.status in ("success", "failed") and before.log

    delete(tab, name)
    assert add(win, tab, inside[0]) == name
    tab.doc.move_blocks({name: (660, 120)}, {name: "box"})
    new = shows(win, tab, name)
    tab = opened_again(win, tab, flow, run)

    assert (new, shows(win, tab, name)) == (NOTHING, NOTHING)


@pytest.mark.invariant("NB-1")
def test_the_manual_start_taskloom_adds_for_you_is_new(win, qtbot, tmp_path):
    """The flow's Manual Start ran and you deleted it. Run now offers to add one, and adds it under the same name: Run
    history lists only the runs of the new one."""
    tab = win.open_flow(write_blocks(tmp_path / "start.yaml", {"start": MANUAL, "job": speaks("job")},
                                     ["start.start -> job.after"]))
    first = run_now(win, qtbot, tab)
    delete(tab, "start")
    second = run_now(win, qtbot, tab)

    assert set(tab.doc.blocks) == {"start", "job"}
    assert shows(win, tab, "start").runs == [second]
    assert shows(win, tab, "job").runs == [second, first]


@pytest.mark.invariant("NB-1")
@pytest.mark.invariant("NB-3")
def test_check_table_compares_with_its_own_earlier_run_only(win, qtbot, tmp_path):
    """Check Table fails when the rows differ by over 10 % from its last run: 100 rows, then 50. A renamed check still
    compares with its run of before, and fails; a new one with a deleted check's name has none to compare with."""
    (tmp_path / "rows.txt").write_text("100")
    rows = {"type": "logic.python", "config": {
        "inputs": [], "code": "import polars as pl\noutput = pl.DataFrame({'n': range(int(open('rows.txt').read()))})"}}
    compares = check_table(compared_with_last_run(percent=10))
    flow = write_blocks(tmp_path / "check.yaml",
                        {"manual": MANUAL, "rows": rows, "keeps": compares, "goes": compares},
                        ["manual.start -> rows.after", "rows.output -> keeps.table", "rows.output -> goes.table"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    assert [shows(win, tab, block).status for block in ("keeps", "goes")] == ["success", "success"]

    rename(win, tab, "keeps", "sales_check")
    delete(tab, "goes")
    new = tab.doc.add_block("checks.check_table", 600, 300, compares["config"])
    tab.doc.connect("rows", "output", new, "table")
    rename(win, tab, new, "goes")
    (tmp_path / "rows.txt").write_text("50")
    run_now(win, qtbot, tab)

    assert (shows(win, tab, "sales_check").status, shows(win, tab, "goes").status) == ("failed", "success")


# --- NB-2: paste ------------------------------------------------------------------------------------------------------
# (Taskloom has no Duplicate command of its own: Copy and Paste in the same flow is it)

@pytest.mark.invariant("NB-2")
def test_a_copy_pasted_in_the_same_flow_is_new_and_the_original_keeps_its_results(win, qtbot, tmp_path):
    """job and job_2 ran and you deleted job_2. A copy of job gets the name job_2 and shows nothing; job shows its own.
    The copy runs, and a copy of it (a block with an id in the file) is new too. All of it also once the flow was
    saved, closed and opened, with its last run opened."""
    flow = flow_of(tmp_path / "copy.yaml", "job", "job_2")
    tab = win.open_flow(flow)
    first = run_now(win, qtbot, tab)
    delete(tab, "job_2")
    assert copy_and_paste(win, tab, "job") == "job_2"
    pasted = (shows(win, tab, "job_2"), shows(win, tab, "job"))

    tab.doc.connect("manual", "start", "job_2", "after")
    second = run_now(win, qtbot, tab)
    copy = copy_and_paste(win, tab, "job_2")
    expected = {"job": ran(second, first, text="job"), "job_2": ran(second, text="job"), copy: NOTHING}
    here = {block: shows(win, tab, block) for block in expected}
    tab = opened_again(win, tab, flow, second)
    assert pasted == (NOTHING, ran(first, text="job"))
    assert here == expected
    assert {block: shows(win, tab, block) for block in expected} == expected


@pytest.mark.invariant("NB-2")
@pytest.mark.parametrize("there", ["the_flow_has_one", "it_was_deleted"])
def test_a_block_pasted_into_another_flow_shows_nothing_of_either_flow(win, qtbot, tmp_path, there):
    """Two flows have run, each with a block `job`. You copy the one's and paste it into the other, which still has its
    job, or had it: the copy shows nothing, and the other's own job its own results."""
    (tmp_path / "from").mkdir(), (tmp_path / "to").mkdir()
    source = win.open_flow(flow_of(tmp_path / "from" / "from.yaml", "job"))
    run_now(win, qtbot, source)
    target = win.open_flow(flow_of(tmp_path / "to" / "to.yaml", "job"))
    run = run_now(win, qtbot, target)
    if there == "it_was_deleted":
        delete(target, "job")
    win.tabs.setCurrentWidget(source)
    copy = copy_and_paste(win, source, "job", into=target)
    assert copy == ("job_2" if there == "the_flow_has_one" else "job")
    found = [shows(win, target, copy), shows(win, target, "job")]
    clean(win)

    assert found == [NOTHING, ran(run, text="job") if there == "the_flow_has_one" else NOTHING]


# --- NB-3: a block brought back, or renamed ---------------------------------------------------------------------------

@pytest.mark.invariant("NB-3")
def test_undo_brings_a_deleted_block_back_with_its_results(win, qtbot, tmp_path):
    """You add a block, run it, delete it, and press Undo, Redo and Undo: it is back with its output, its mark, its
    lines and its runs each time, and the other block has its own throughout."""
    tab = win.open_flow(flow_of(tmp_path / "undo.yaml", "job"))
    new = add(win, tab, "logic.python")
    tab.doc.set_block_values(new, {**speaks("new")["config"], **NO_ENVIRONMENT})
    tab.doc.connect("manual", "start", new, "after")
    run = run_now(win, qtbot, tab)
    assert shows(win, tab, new) == ran(run, text="new")

    delete(tab, new)
    found = []
    for step in ("Undo", "Redo", "Undo"):
        menu(win, step).trigger()
        QApplication.processEvents()
        found.append((shows(win, tab, new) if new in tab.doc.blocks else None, shows(win, tab, "job")))
    clean(win)
    its, jobs = ran(run, text="new"), ran(run, text="job")
    assert found == [(its, jobs), (None, jobs), (its, jobs)]


@pytest.mark.invariant("NB-1")
@pytest.mark.invariant("NB-3")
def test_a_new_block_in_a_deleted_ones_place_is_empty_and_undone_the_old_one_is_back(win, qtbot, tmp_path):
    """`python` ran; you delete it and add a new Python Code block, which gets its name: it shows nothing. Undo twice
    (the new block, then the delete): the old one is back with its results. Redo twice: the new one, empty."""
    tab = win.open_flow(flow_of(tmp_path / "place.yaml", "python"))
    run = run_now(win, qtbot, tab)
    delete(tab, "python")
    assert add(win, tab, "logic.python") == "python"
    found = [shows(win, tab, "python")]
    for step in ("Undo", "Redo"):
        for _ in range(2):
            menu(win, step).trigger()
        QApplication.processEvents()
        found.append(shows(win, tab, "python"))
    clean(win)
    assert found == [NOTHING, ran(run, text="python"), NOTHING]


@pytest.mark.invariant("NB-3")
def test_a_renamed_block_keeps_its_results_and_never_gets_those_of_the_name_it_takes(win, qtbot, tmp_path):
    """job and old ran. You delete old, rename job to old, and add a block you name job: `old` shows what job gave,
    said and ran, and the new job nothing. The same after a save, once the flow was closed and opened, and after a
    restart, with that run opened. The flow runs again in a terminal: Run history lists both runs under `old`."""
    flow = flow_of(tmp_path / "rename.yaml", "job", "old")
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    delete(tab, "old")
    rename(win, tab, "job", "old")
    new = add(win, tab, "logic.python")
    rename(win, tab, new, "job")
    tab.doc.move_blocks({"job": (0, 500)})

    found = {"renamed": (shows(win, tab, "old"), shows(win, tab, "job"))}
    assert win.save(tab)
    found["saved"] = (shows(win, tab, "old"), shows(win, tab, "job"))
    tab = opened_again(win, tab, flow, run)
    found["opened again"] = (shows(win, tab, "old"), shows(win, tab, "job"))
    later, tab = after_a_restart(win, qtbot, tab, flow, run)
    found["after a restart"] = (shows(later, tab, "old"), shows(later, tab, "job"))
    assert {when: what for when, what in found.items() if what != (ran(run, text="job"), NOTHING)} == {}

    again = run_elsewhere(later, flow)
    later._refresh_statuses()  # (the look at the history it takes every 2 seconds)
    tab.scene.clearSelection()
    double_click(later, again)
    assert shows(later, tab, "old") == ran(again, run, text="job")


@pytest.mark.invariant("NB-3")
@pytest.mark.parametrize("by_hand", ["a_copy_of_its_part_of_the_file", "a_block_with_the_renamed_ones_old_name"])
def test_of_two_blocks_with_one_id_in_the_file_the_first_keeps_it_and_the_second_is_new(win, qtbot, tmp_path, by_hand):
    """job ran, was renamed to first and saved. In a text editor you copy its part of the file under another name, id
    and all, or write a block named job after it: first keeps job's results and the other is new. Both run, in a
    terminal too, and each has its own results; the next save gives the second an id of its own."""
    flow = flow_of(tmp_path / "twice.yaml", "job")
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    rename(win, tab, "job", "first")
    assert win.save(tab)
    win.close_tab(tab)
    data = yaml.safe_load(flow.read_text(encoding="utf-8"))
    second = "second" if by_hand == "a_copy_of_its_part_of_the_file" else "job"
    copied = data["blocks"]["first"] if second == "second" else {}
    data["blocks"][second] = {**copied, **speaks("other"), "ui": {"x": 0, "y": 500}}
    data["edges"].append(f"manual.start -> {second}.after")
    flow.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    tab = with_run(win, win.open_flow(flow), run)
    assert (shows(win, tab, "first"), shows(win, tab, second)) == (ran(run, text="job"), NOTHING)
    win.close_tab(tab)
    again = run_elsewhere(win, flow)
    tab = with_run(win, win.open_flow(flow), again)
    both = (ran(again, run, text="job"), ran(again, text="other"))
    assert (shows(win, tab, "first"), shows(win, tab, second)) == both

    tab.doc.move_blocks({second: (0, 600)})
    assert win.save(tab)
    found = ids(flow)
    assert set(found) == {"first", second} and found["first"] == ["job"] and found[second] != ["job"], found
    tab = opened_again(win, tab, flow, again)
    assert (shows(win, tab, "first"), shows(win, tab, second)) == both


@pytest.mark.invariant("NB-3")
def test_a_renamed_schedule_block_keeps_its_count_and_its_waiting_run_starts_once(env, win, fake_runs):
    """A flow runs every 10 minutes from 07:00, one run at a time. Its 07:00 run is still going at 07:10, so that one
    waits its turn. You rename the Schedule block at 07:14: the waiting run starts once when the first ends, and the
    next comes at 07:20, not anew from the rename."""
    paths = schedule(env.home, env.root, {"often": flow_yaml({"every": "10 minutes"}, overlap="queue")})
    said = []
    fake_runs.holding.add("often")  # (its run goes on until let go)
    service = fake_runs.service(env.home, told(said))
    for moment in ("07:00:00", "07:10:00", "07:12:00"):
        check(service, fake_runs, clock(moment))
    assert [run[:-3] for run in began(fake_runs.of("often"))] == ["s1 07:00"], said
    assert len(env.query("SELECT due FROM waiting_runs")) == 1, said

    tab = win.open_flow(paths["often"])
    rename(win, tab, "s1", "every_ten")
    assert win.save(tab)
    check(service, fake_runs, clock("07:14:00"))
    fake_runs.holding.discard("often")
    for moment in ("07:15:00", "07:16:00", "07:20:00", "07:24:30", "07:25:00"):
        check(service, fake_runs, clock(moment))

    its = began(fake_runs.of("often"))
    assert [run[:-3] for run in its] == ["s1 07:00", "every_ten 07:10", "every_ten 07:20"], said


# --- NB-3 and LG-6: a run started elsewhere, as its lines and states come in ------------------------------------------

def two_steps(path: Path) -> Path:
    """manual -> one -> work, each of the two speaking twice, with an output; each waits for its file in between."""
    blocks = {name: speaks_twice(name, f"output = '{name} gave'") for name in ("one", "work")}
    for block in blocks.values():
        del block["config"]["outputs"]
    return write_blocks(path, {"manual": MANUAL, **blocks}, ["manual.start -> one.after", "one.done -> work.after"])


def renamed_and_replaced(win, tab):
    """`work` renamed to `job`, and a block that is put on the canvas named `work`."""
    rename(win, tab, "work", "job")
    rename(win, tab, add(win, tab, "logic.python"), "work")
    tab.doc.move_blocks({"work": (0, 500)})


@pytest.mark.invariant("NB-3")
@pytest.mark.invariant("LG-6")
@pytest.mark.parametrize("when", ["before_it", "before_it_and_saved", "while_it_goes"])
def test_a_run_of_elsewhere_shows_under_a_renamed_block_and_not_under_a_new_one_of_its_old_name(win, qtbot, tmp_path,
                                                                                               when):
    """The flow has run. You rename `work` to `job` and name a new block `work`: before a terminal runs the flow again,
    saved or not, or while that run is in `work`. The run begins: `job` shows nothing of the run before. The run comes
    to it: `job` runs, with what it says and then gives, as if it had kept its name. The new `work` shows nothing, from
    the first moment to the last."""
    flow = two_steps(tmp_path / "terminal.yaml")
    tab = win.open_flow(flow)
    for gate in ("one", "work"):
        open_gate(flow, gate)
    first = run_now(win, qtbot, tab)
    for gate in ("one", "work"):
        (tmp_path / f"{gate}.txt").unlink()
    if when != "while_it_goes":
        renamed_and_replaced(win, tab)
        assert shows(win, tab, "job") == Shown("success", ["work begins", "work ends"], "work gave", [first])
        tab.scene.clearSelection()
    if when == "before_it_and_saved":
        assert win.save(tab)

    with going(win, flow, gates=("one", "work")) as proc:
        assert eventually(qtbot, lambda: running_run(win, flow) is not None, timeout=30_000)
        run = running_run(win, flow)
        assert eventually(qtbot, lambda: runs_shown(win) == [run] and "one begins" in messages(win)), messages(win)
        if when != "while_it_goes":
            assert shows(win, tab, "job")[:3] == NOTHING[:3], "of the run before, while `one` runs"
            assert shows(win, tab, "work") == NOTHING
            tab.scene.clearSelection()
        open_gate(flow, "one")
        comes(win, qtbot, "work begins")
        assert eventually(qtbot, lambda: tab.scene.nodes["one"].status == "success", timeout=4_000)
        if when == "while_it_goes":
            renamed_and_replaced(win, tab)
        assert shows(win, tab, "work") == NOTHING
        assert shows(win, tab, "job") == Shown("running", ["work begins"], "", [run, first])
        open_gate(flow, "work")
        comes(win, qtbot, "work ends")
        assert proc.wait(60) == 0
    qtbot.wait(TWO_LOOKS)

    ended = (Shown("success", ["work begins", "work ends"], "work gave", [run, first]), NOTHING)
    assert (shows(win, tab, "job"), shows(win, tab, "work")) == ended
    tab = opened_again(win, tab, flow, run)
    assert (shows(win, tab, "job"), shows(win, tab, "work")) == ended


@pytest.mark.invariant("NB-3")
@pytest.mark.invariant("LG-6")
def test_a_renamed_block_shows_the_newer_of_two_runs_of_elsewhere(win, qtbot, tmp_path):
    """You renamed `work` to `job`. A terminal runs the flow and the run is in `job`; a second terminal runs it too, and
    that run has not come to `job` yet: `job` shows nothing of the older run, as a block that kept its name does."""
    flow = two_steps(tmp_path / "twice.yaml")
    tab = win.open_flow(flow)
    renamed_and_replaced(win, tab)
    assert win.save(tab)
    open_gate(flow, "one")
    with going(win, flow, gates=("one", "work")):
        assert eventually(qtbot, lambda: tab.scene.nodes["job"].status == "running", timeout=30_000)
        (tmp_path / "one.txt").unlink()
        with going(win, flow, gates=("one", "work")):
            assert eventually(qtbot, lambda: tab.scene.nodes["one"].status == "running", timeout=30_000)
            qtbot.wait(TWO_LOOKS)
            assert {name: tab.scene.nodes[name].status for name in ("one", "job")} == {"one": "running", "job": None}


# --- NB-4: a re-run after an earlier block was renamed ----------------------------------------------------------------

@pytest.mark.invariant("NB-4")
@pytest.mark.parametrize("saved", ["right_away", "after_it_was_closed_and_opened"])
@pytest.mark.parametrize("how", [RUN_ONLY, RUN_FROM], ids=["only_it", "from_it_on"])
def test_after_an_earlier_block_is_renamed_a_later_one_runs_again_with_its_inputs(win, qtbot, tmp_path, how, saved):
    """load -> clean -> report ran. You rename load, then run clean again, alone or with what follows it, with the same
    inputs: it runs, with what load gave."""
    takes = {"type": "logic.python", "config": {"code": "output = f'{input}, cleaned'"}}
    flow = write_blocks(tmp_path / "later.yaml", {"manual": MANUAL, "load": speaks("load"), "clean": takes,
                                                  "report": takes},
                        ["manual.start -> load.after", "load.output -> clean.input", "clean.output -> report.input"])
    tab = win.open_flow(flow)
    first = run_now(win, qtbot, tab)
    rename(win, tab, "load", "load_sales")
    count = 2
    if saved == "after_it_was_closed_and_opened":
        tab, count = opened_again(win, tab, flow, first), 1

    action = menu_action(win, tab, "clean", how)
    assert action.isEnabled(), action.text()
    action.trigger()
    again = wait_runs(qtbot, tab, count)

    assert again is not None and tab.runs[-1].status == "success", messages(win)
    its = shows(win, tab, "clean")
    assert its == Shown("success", its.log, "load gave, cleaned", [again, first])
    assert len(its.log) == 1 and f"with the inputs it got in run #{first} " in its.log[0], its.log
    assert shows(win, tab, "load_sales") == ran(first, text="load")._replace(log=shows(win, tab, "load_sales").log)
