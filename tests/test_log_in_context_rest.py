"""The Log shows where you are, the rest (docs/promises/panels-in-context.yaml, LG-1 and LG-4): each way a problem of a
flow names its blocks, a rename made again with Redo, and what you look at in the Log while the lines of a long history
are written above it. The main cases, and how the Log is read, are in tests/test_log_in_context.py."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402

from taskloom.history import History  # noqa: E402
from tests.test_find_bar import open_find  # noqa: E402
from tests.test_log_in_context import (EARLIER, PLACES, all_blocks, log_lines, one_job, press, run_now,  # noqa: E402
                                       under)
from tests.test_paths_editor_editing import field, menu, type_in  # noqa: E402
from tests.test_paths_editor_running import MANUAL, write_blocks  # noqa: E402
from tests.test_theme import system  # noqa: E402

assert system  # (a fixture these tests use)

MANY = 12_000  # the lines of the earlier run: they come 2,000 at a time


def code(*inputs) -> dict:
    return {"type": "logic.python", "config": {"inputs": list(inputs), "outputs": ["output"], "code": "output = 1"}}


SPLITTER, EACH = {"type": "logic.splitter"}, {"type": "logic.merger",
                                              "config": {"passes_on": "each line as it finishes"}}
# Two Splitters side by side: one starts the lines a1 and a2, the other b1 and b2.
SIDE_BY_SIDE = {"manual": MANUAL, "s1": SPLITTER, "s2": SPLITTER,
                **{b: code("input") for b in ("a1", "a2", "b1", "b2")}}
THEIR_LINES = ["manual.start -> s1.after", "manual.start -> s2.after", "s1.lines -> a1.input", "s1.lines -> a2.input",
               "s2.lines -> b1.input", "s2.lines -> b2.input"]
PROBLEMS = {  # a flow with one problem, words of the line about it, the blocks it is about
    "a connection from an output that is not there": (
        {"manual": MANUAL, "load": code(), "save": code()}, ["manual.start -> load.after", "load.rows -> save.after"],
        "'load' has no output 'rows'", {"load", "save"}),
    "a start block connected to nothing": (
        {"manual": MANUAL, "load": code(), "by_hand": MANUAL}, ["manual.start -> load.after"],
        "is not connected to anything", {"by_hand"}),
    "a block that takes from two Splitters": (
        {**SIDE_BY_SIDE, "mix": code("x", "y")}, [*THEIR_LINES, "a1.output -> mix.x", "b1.output -> mix.y"],
        "takes from the lines of Splitters side by side", {"mix"}),
    "two Splitters that wait for each other": (
        SIDE_BY_SIDE, [*THEIR_LINES, "a1.output -> b1.after", "b2.output -> a2.after"],
        "feed each other both ways", {"s1", "s2"}),
    "a block after two Mergers set to each line": (
        {"manual": MANUAL, "split": SPLITTER, **{b: code("input") for b in ("a", "b", "c", "d")},
         "m1": EACH, "m2": EACH, "mix": code("x", "y")},
        ["manual.start -> split.after", *(f"split.lines -> {b}.input" for b in ("a", "b", "c", "d")),
         "a.output -> m1.lines", "b.output -> m1.lines", "c.output -> m2.lines", "d.output -> m2.lines",
         "m1.value -> mix.x", "m2.value -> mix.y"],
        "would run once per line of", {"mix"}),
}


@pytest.mark.invariant("LG-1")
@pytest.mark.parametrize("problem", PROBLEMS)
def test_validate_says_each_problem_once_under_the_blocks_it_is_about(win, qtbot, tmp_path, problem):
    """You press Validate on a flow with one problem: the line about it is once under All blocks, the same one under
    each block it is about, and under no other block, also one it names only to say why."""
    blocks, edges, words, about = PROBLEMS[problem]
    placed = {block: {**spec, "ui": place} for place, (block, spec) in zip(PLACES, blocks.items())}
    tab = win.open_flow(write_blocks(tmp_path / "wrong.yaml", placed, edges))

    menu(win, "Validate").trigger()
    win.message_boxes.clear()  # (errors are said in a box too)

    (line,) = [line for line in all_blocks(win) if words in line.message]
    shown = {block: under(win, qtbot, tab, block) for block in blocks}
    assert {block for block, lines in shown.items() if line in lines} == about, shown


@pytest.mark.invariant("LG-1")
def test_a_block_renamed_again_with_redo_keeps_its_lines(win, qtbot, tmp_path):
    """The flow has run; you rename `job` to `load_sales`, Undo, Redo: its lines are under load_sales. A run of the
    renamed block, then Undo: the lines of both runs are under job."""
    tab = win.open_flow(one_job(tmp_path / "redo.yaml"))
    first = run_now(win, qtbot, tab)
    under(win, qtbot, tab, "job")
    type_in(field(win, "Name"), "load_sales")
    menu(win, "Undo").trigger()
    menu(win, "Redo").trigger()
    assert [line.message for line in under(win, qtbot, tab, "load_sales")].count("the job speaks") == 1

    assert run_now(win, qtbot, tab) != first
    press(win, EARLIER)
    menu(win, "Undo").trigger()
    lines = under(win, qtbot, tab, "job")
    tab.doc.dirty = False
    assert [line.message for line in lines].count("the job speaks") == 2, lines


def long_history(win, flow):
    """A run of `flow` that wrote MANY lines ("old 1", "old 2", …), then one that wrote 300 ("new 1", …)."""
    history = History(win.home.history_db)
    try:
        for day, word, count in (("2026-11-02", "old", MANY), ("2026-11-03", "new", 300)):
            run_id = history.start_run(flow.stem, str(flow.resolve()), {}, f"{day}T07:00:00.000", "manual")
            for n in range(1, count + 1):
                history({"event": "log", "run_id": run_id, "ts": f"{day}T07:{n // 600:02d}:{n % 600 // 10:02d}.000",
                         "block": "job", "level": "INFO", "message": f"{word} {n}"})
            history({"event": "run_finished", "run_id": run_id, "ts": f"{day}T08:00:00.000", "status": "success"})
    finally:
        history.close()


def top_line(win) -> str:
    """The line at the top of the Log's view."""
    return win.log.text.cursorForPosition(QPoint(5, 5)).block().text()


def said(win, word: str) -> int:
    return sum(line.message.startswith(f"{word} ") for line in log_lines(win))


@pytest.mark.invariant("LG-4")
@pytest.mark.parametrize("block", [None, "job"], ids=["all_blocks", "a_block"])
def test_while_a_long_history_comes_what_you_look_at_stays_where_it_is(win, qtbot, tmp_path, block):
    """You found "new 1" in the Log, its second of many matches, press Earlier runs too and scroll up a little. While
    the 12,000 lines of the earlier run come above, the line at the top of the Log stays there and the find bar stays
    on its match; in the end every line is there once, in order."""
    flow = one_job(tmp_path / "long.yaml")
    long_history(win, flow)
    tab = win.open_flow(flow)
    if block:
        under(win, qtbot, tab, block)
    bar = open_find(win, qtbot, win.log.text)
    bar.type("new 1")
    matches = bar.total()
    bar.click(bar.down)
    from_the_end = matches - bar.current()

    press(win, EARLIER)
    scroll = win.log.text.verticalScrollBar()
    scroll.setValue(scroll.maximum() - 100)
    top = top_line(win)
    assert "new " in top and said(win, "old") < MANY, "the lines came before the test could look"

    qtbot.waitUntil(lambda: said(win, "old") == MANY, timeout=30_000)
    qtbot.wait(200)  # (the find bar counts again)
    assert top_line(win) == top
    assert (bar.total(), bar.total() - bar.current()) == (matches, from_the_end)
    messages = [line.message for line in log_lines(win) if line.block == "job"]
    assert messages == [f"old {n}" for n in range(1, MANY + 1)] + [f"new {n}" for n in range(1, 301)]


@pytest.mark.invariant("LG-4")
def test_the_log_keeps_its_place_when_the_theme_changes_with_earlier_runs_above(win, qtbot, tmp_path, request):
    """You read an old line, far up among those of an earlier run, and the computer goes to its dark theme: the Log is
    drawn in the new colours with the same line at its top, and all its lines."""
    switch = request.getfixturevalue(system.__name__)
    flow = one_job(tmp_path / "long.yaml")
    long_history(win, flow)
    win.open_flow(flow)
    press(win, EARLIER)
    qtbot.waitUntil(lambda: said(win, "old") == MANY, timeout=30_000)
    scroll = win.log.text.verticalScrollBar()
    scroll.setValue(scroll.maximum() // 3)
    top, whole = top_line(win), win.log.text.toPlainText()
    assert "old " in top

    switch("dark")

    assert (top_line(win), win.log.text.toPlainText() == whole) == (top, True)
