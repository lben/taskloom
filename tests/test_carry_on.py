"""Carrying on a Loop's run that ended before all its items were done: rows J1 to J6 of stage 7a's combinations table,
for the promise RL-17 of docs/promises/reliable-io.yaml (agreed 2026-12-03).

Through the real editor window (the `win` fixture: offscreen, a temporary Taskloom folder; each run a real runner
process) and the real `taskloom run` command. A crash is made as the facts file's crash experiment made it: the run
process is killed while an item runs. The run is then opened with Load run state in Run history, as RL-17 says, and
the Loop is right-clicked on the canvas (its top, where it is grabbed) > Run from this block on, with the same inputs.

One flow serves all: manual -> make (a list of letters) -> each (a Loop) -> report (writes the Loop's results to
report.json); inside each, per item: fetch (the item in capitals) -> save (adds "!"). Every block inside writes in
ran.txt which item it began ("fetch 3", "save 3"), and report writes "report": what a run ran is read there. save waits
while hold_<item>.txt exists (an item still running), and fails while fail_<item>.txt exists, or once when
fail_once_<item>.txt exists, or twice when fail_twice_<item>.txt exists. Items are numbered from 1, as the Loop's index
is. save is Python Code: an error in it is tried again after the others only with its own Retry on (RL-5), so the
tests that need that turn it on (SAVE_RETRY).

What the tests take as given (stage 7a's design contract): the question's words ("<loop> did not finish all its items
in run #N: d of T done, f failed, s stopped, n not run." then "Carry on runs only the items that did not finish, each
from the block where it stopped. Run all again runs every item from the start."), its buttons Carry on (the default),
Run all again and Cancel; an item running at a crash counts as stopped; the command line's --all-items, refused
elsewhere with "--all-items is for --from or --only on a Loop". On macOS a message box shows no title, so the title is
not checked. A count of 0 may be left out of the question, but never said to be more.
"""
import json
import os
import re
from collections import Counter
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QContextMenuEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.editor.canvas import HEADER_H, NodeItem  # noqa: E402
from tests.test_load_state import ENTER, answering, load_state, run_ids  # noqa: E402
from tests.test_loop_container import MANUAL, at_the_same_time, inside, make, python  # noqa: E402
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_paths_editor_editing import taskloom as taskloom_cli  # noqa: E402
from tests.test_rerun_carries_on import RUN_ON, Step, do, lines_of, run_now  # noqa: E402

LOOP = "each"
TRY_AGAIN, GO_ON, STOP = "try it again after the others", "go on with the others", "stop"
CARRY_ON, RUN_ALL, CANCEL = "Carry on", "Run all again", "Cancel"
EXPLAINED = ("Carry on runs only the items that did not finish, each from the block where it stopped. Run all again "
             "runs every item from the start.")
ALL_ITEMS_REFUSED = "--all-items is for --from or --only on a Loop"
LETTERS = "abcdefghij"

# Items running at once note their runs in ran.txt under one lock of the run process (the blocks' code runs in it, a
# thread for each item): on Windows, appending moves to the end and writes in two steps, so two items appending at
# once can write at the same place, one line over the other.
NOTED = ("import os, threading\nwith os.__dict__.setdefault('ran_lock', threading.Lock()), open('ran.txt', 'a') as f:\n"
         "    f.write(f'{} {{index}}\\n')\n")
FETCH = NOTED.format("fetch") + "output = item.upper()"
SAVE = (NOTED.format("save") + "import time\n"
        "for _ in range(1200):\n    if not os.path.exists(f'hold_{index}.txt'):\n        break\n    time.sleep(0.05)\n"
        "if os.path.exists(f'fail_{index}.txt'):\n    raise ValueError(f'no data for {item}')\n"
        "if os.path.exists(f'fail_twice_{index}.txt'):\n"
        "    os.replace(f'fail_twice_{index}.txt', f'fail_once_{index}.txt')\n"
        "    raise ValueError(f'no data for {item} yet')\n"
        "if os.path.exists(f'fail_once_{index}.txt'):\n    os.remove(f'fail_once_{index}.txt')\n"
        "    raise ValueError(f'no data for {item} yet')\noutput = text + '!'")
SAVE_RETRY = {"policy": "fixed", "delay": 0, "max_attempts": 2}  # save's own Retry: 2 attempts, at once
REPORT = ("import json\nwith open('ran.txt', 'a') as f:\n    f.write('report\\n')\n"
          "with open('report.json', 'w') as f:\n    json.dump(input, f)")


# --- the flow and its files -------------------------------------------------------------------------------------------

def items_flow(folder: Path, n: int, same_time: int = 1, save_retry: dict | None = None, **config) -> Path:
    """The flow over the first `n` letters, `same_time` items at once; `save_retry`: save's own Retry (None: off);
    `config`: more of the Loop's settings."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "make": make(list(LETTERS[:n])),
        LOOP: {"type": "logic.loop", "config": {at_the_same_time(): same_time, **config}, "ui": {"x": 0, "y": 0}},
        "fetch": inside(LOOP, python(FETCH, ("item", "index"), x=60, y=110)),
        "save": inside(LOOP, {**python(SAVE, ("text", "item", "index"), x=330, y=110),
                              **({"retry": save_retry} if save_retry else {})}),
        "report": python(REPORT, ("input",), (), x=1400, y=0),
    }, ["manual.start -> make.after", "make.output -> each.items",
        "each.item -> fetch.item", "each.index -> fetch.index",
        "fetch.output -> save.text", "each.item -> save.item", "each.index -> save.index",
        "save.output -> each.result", "each.results -> report.input"])


def flag(folder: Path, kind: str, *items: int):
    for k in items:
        (folder / f"{kind}_{k}.txt").write_text("", encoding="utf-8")


def unflag(folder: Path, kind: str, *items: int):
    for k in items:
        (folder / f"{kind}_{k}.txt").unlink(missing_ok=True)


def ran(folder: Path) -> list[str]:
    return lines_of(folder / "ran.txt")


def whole(*items: int) -> list[str]:
    """What running these items from their start writes, one after another."""
    return [f"{block} {k}" for k in items for block in ("fetch", "save")]


def results(n: int) -> list[str]:
    """report.json when every one of the first `n` items has worked, in item order."""
    return [c.upper() + "!" for c in LETTERS[:n]]


def reported(folder: Path):
    return json.loads((folder / "report.json").read_text(encoding="utf-8"))


# --- the editor ---------------------------------------------------------------------------------------------------------

def opened(win, folder: Path, n: int, same_time: int = 1, save_retry: dict | None = None, **config):
    tab = win.open_flow(items_flow(folder, n, same_time, save_retry, **config))
    QApplication.processEvents()
    return tab


def status_in_history(win, qtbot, run: int) -> str:
    """The run's Status, as Run history shows it once it has ended."""
    table = win.history_panel.table
    labels = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]

    def shown():
        for row in range(table.rowCount()):
            if table.item(row, labels.index("Run")).text() == str(run):
                return table.item(row, labels.index("Status")).text()
        return None

    qtbot.waitUntil(lambda: shown() not in (None, "running"), timeout=10_000)
    return shown()


def crash(win, qtbot, tab, ready) -> Step:
    """Run now; once ready() holds, and 1 s more (what has finished is written), the run process is killed, as a crash
    or a power cut ends it. The run shows as failed, also in Run history (RL-17)."""
    def kill_when_ready():
        count = len(tab.runs)
        win.run_flow(tab)
        assert len(tab.runs) > count, f"Run now started no run: {win.message_boxes}"
        qtbot.waitUntil(ready, timeout=60_000)
        qtbot.wait(1000)
        tab.runs[-1].proc.kill()

    died = do(win, qtbot, tab, kill_when_ready)
    assert died.status == "failed", died
    assert status_in_history(win, qtbot, died.run) == "failed"
    return died


def has(folder: Path, *lines: str):
    return lambda: set(lines) <= set(ran(folder))


def loop_header(tab):
    """The middle of the Loop's top, where it is grabbed (elsewhere in its box a click is the canvas's, or a block's
    inside it), in the canvas as it is scrolled."""
    node = tab.scene.nodes[LOOP]
    tab.view.ensureVisible(node)
    box = node.drawn_rect()
    point = QPointF(box.center().x(), box.top() + HEADER_H / 2)
    found = next((item if isinstance(item, NodeItem) else item.parentItem() for item in tab.scene.items(point)
                  if isinstance(item if isinstance(item, NodeItem) else item.parentItem(), NodeItem)), None)
    assert found is node, f"the Loop's top is under {found and found.block_id!r}"
    return tab.view.mapFromScene(point)


def right_click_loop(win, qtbot, tab, words: str = RUN_ON) -> Step:
    """Right-click the Loop's top on the canvas and click its menu's entry that starts with `words`; wait for the run
    it starts (Step(None, "refused", ...): it started none)."""
    viewport, at = tab.view.viewport(), loop_header(tab)
    entries = []

    def in_the_menu():
        menu = QApplication.activePopupWidget()
        if menu is None or entries:
            return
        timer.stop()
        entries.extend(a.text() for a in menu.actions())
        found = [a for a in menu.actions() if a.text().startswith(words) and a.isEnabled()]
        if len(found) == 1:
            QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(found[0]).center())
        if menu.isVisible():  # nothing chosen: the right-click would wait for a choice forever
            menu.close()

    def right_click():
        QTest.mousePress(viewport, Qt.RightButton, Qt.NoModifier, at)
        QTest.mouseRelease(viewport, Qt.RightButton, Qt.NoModifier, at)
        timer.start()
        try:  # the menu waits for a choice: made in_the_menu
            QApplication.sendEvent(viewport, QContextMenuEvent(QContextMenuEvent.Mouse, at, viewport.mapToGlobal(at)))
        finally:
            timer.stop()

    timer = QTimer(interval=20)
    timer.timeout.connect(in_the_menu)
    step = do(win, qtbot, tab, right_click)
    assert [text for text in entries if text.startswith(words)], f"no entry {words!r} in the Loop's menu: {entries}"
    return step


def run_from_the_loop(win, qtbot, tab, answer):
    """Right-click the Loop > Run from this block on, with the same inputs; a question it asks is answered `answer`
    (None: closed unanswered). (The run it started, the questions asked.)"""
    with answering(answer) as asked:
        step = right_click_loop(win, qtbot, tab)
    return step, asked


def the_question(asked: list, run: int, done: int, total: int, failed=0, stopped=0, not_run=0) -> str:
    """The one question asked, about the Loop in run `run`, with those counts (None: not checked) and its three
    answers; its text."""
    assert len(asked) == 1, f"expected the carry-on question, asked: {asked}"
    text = asked[0]["text"]
    assert f"{LOOP} did not finish all its items in run #{run}: {done} of {total} done" in text, text
    for count, what in ((failed, "failed"), (stopped, "stopped"), (not_run, "not run")):
        if count is None:
            continue
        said = [int(c) for c in re.findall(rf"\b(\d+) {what}\b", text)]
        assert said == [count] if count else all(c == 0 for c in said), (what, count, text)
    assert EXPLAINED in text, text
    buttons = {b["text"]: b["enabled"] for b in asked[0]["buttons"]}
    assert all(buttons.get(b) for b in (CARRY_ON, RUN_ALL, CANCEL)), buttons
    return text


# --- J1: a crash, one item at a time --------------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("answer", [CARRY_ON, RUN_ALL])
def test_j1_after_a_crash_at_item_3_of_10_the_run_shows_failed_and_run_from_the_loop_asks_carry_on_or_run_all(
        win, qtbot, tmp_path, answer):
    """J1: 10 items one at a time; the run process dies while item 3 runs its second block (save). The run shows as
    failed in Run history; opened with Load run state, Run from this block on on the Loop asks: 2 of 10 done, 1
    stopped (the item running at the crash), 7 not run. Carry on runs item 3 from save (its fetch had worked) and
    items 4 to 10, then what follows the Loop; Run all again runs all 10 items from their start."""
    flag(tmp_path, "hold", 3)
    tab = opened(win, tmp_path, 10)
    died = crash(win, qtbot, tab, has(tmp_path, "save 3"))
    assert ran(tmp_path) == whole(1, 2) + ["fetch 3", "save 3"]
    unflag(tmp_path, "hold", 3)
    load_state(win, qtbot, died.run)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, answer)

    the_question(asked, died.run, 2, 10, failed=0, stopped=1, not_run=7)
    assert step.run is not None and step.status == "success", step
    expected = ["save 3", *whole(*range(4, 11))] if answer == CARRY_ON else whole(*range(1, 11))
    assert ran(tmp_path)[before:] == expected + ["report"]
    assert reported(tmp_path) == results(10)


# --- J2: a crash with 3 items running at once, and during a wait between rounds -------------------------------------

@pytest.mark.invariant("RL-17")
def test_j2_after_a_crash_with_3_items_running_at_once_carry_on_the_default_runs_each_from_where_it_stopped(
        win, qtbot, tmp_path):
    """J2: 10 items, 3 at once. Items 1 and 2 finish; items 3, 4 and 5 are in their save when the run process dies.
    The question counts 2 of 10 done, 3 stopped, 5 not run; Enter answers it with its default, Carry on: items 3, 4
    and 5 run from save only, items 6 to 10 whole, then report gets all 10 results."""
    flag(tmp_path, "hold", 1, 2, 3, 4, 5)
    tab = opened(win, tmp_path, 10, same_time=3)

    def three_running():
        if has(tmp_path, "save 1", "save 2", "save 3")() and (tmp_path / "hold_1.txt").exists():
            unflag(tmp_path, "hold", 1, 2)
        return has(tmp_path, "save 4", "save 5")()

    died = crash(win, qtbot, tab, three_running)
    assert Counter(ran(tmp_path)) == Counter(whole(1, 2, 3, 4, 5))
    unflag(tmp_path, "hold", 3, 4, 5)
    load_state(win, qtbot, died.run)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, ENTER)

    the_question(asked, died.run, 2, 10, failed=0, stopped=3, not_run=5)
    assert step.run is not None and step.status == "success", step
    again = ran(tmp_path)[before:]
    assert Counter(again) == Counter(["save 3", "save 4", "save 5", *whole(*range(6, 11)), "report"]), again
    assert again[-1] == "report"
    assert reported(tmp_path) == results(10)


@pytest.mark.invariant("RL-17")
def test_j2_after_a_crash_during_the_wait_between_rounds_carry_on_runs_only_the_failed_item_from_its_failed_block(
        win, qtbot, tmp_path):
    """J2: try it again after the others (3 tries, a wait of 1 hour): item 2 of 3 failed in save (its own Retry on,
    so that it is tried again after the others: RL-5), items 1 and 3 worked, and the Loop waits for round 2 when the
    run process dies. The question counts 2 of 3 done and item 2 as not finished (failed, or stopped by the crash).
    Fixed, Carry on runs item 2's save only, then report."""
    flag(tmp_path, "fail", 2)
    tab = opened(win, tmp_path, 3, save_retry=SAVE_RETRY, if_one_fails=TRY_AGAIN, tries=3, wait="1h",
                 give_up_after="2h")
    died = crash(win, qtbot, tab, has(tmp_path, "save 3"))
    # (no try again during the wait) save 2 twice: its own Retry's second attempt, in round 1. Item 3 may take item
    # 2's place while that Retry waits, so the order is not checked.
    assert Counter(ran(tmp_path)) == Counter(whole(1, 2, 3) + ["save 2"]), ran(tmp_path)
    unflag(tmp_path, "fail", 2)
    load_state(win, qtbot, died.run)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, CARRY_ON)

    text = the_question(asked, died.run, 2, 3, failed=None, stopped=None, not_run=0)
    assert re.search(r"\b1 (failed|stopped)\b", text) and not re.search(r"\b[2-9] (failed|stopped)\b", text), text
    assert step.run is not None and step.status == "success", step
    assert ran(tmp_path)[before:] == ["save 2", "report"]
    assert reported(tmp_path) == results(3)


# --- J3: after an item failed (S, G, T) and after Stop -----------------------------------------------------------------

FAILURES = {  # mode: (the Loop's settings, the items that fail, (done, failed, not run), what Carry on runs)
    "stop": ({"if_one_fails": STOP}, (3,), (2, 1, 2), ["save 3", *whole(4, 5), "report"]),
    "go on": ({"if_one_fails": GO_ON}, (2, 4), (3, 2, 0), ["save 2", "save 4", "report"]),
    "try again": ({"if_one_fails": TRY_AGAIN, "tries": 2, "wait": "0s"}, (2,), (4, 1, 0), ["save 2", "report"]),
}


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("mode", list(FAILURES))
def test_j3_after_items_failed_run_from_the_loop_asks_and_carry_on_runs_only_those_items_from_their_failed_block(
        win, qtbot, tmp_path, mode):
    """J3: 5 items one at a time; in stop, item 3 fails (4 and 5 do not run); in go on with the others, items 2 and 4
    fail; in try it again after the others (2 tries, no wait), item 2 fails both tries. The run fails, and Run from
    this block on on the Loop asks with those counts. Fixed, Carry on runs each failed item from save (its fetch had
    worked), the items not run whole, then report gets all 5 results."""
    config, failing, (done, failed, not_run), carried = FAILURES[mode]
    flag(tmp_path, "fail", *failing)
    tab = opened(win, tmp_path, 5, **config)
    first = run_now(win, qtbot, tab)
    assert first.run is not None and first.status == "failed", (first, win.message_boxes)
    unflag(tmp_path, "fail", *failing)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, CARRY_ON)

    the_question(asked, first.run, done, 5, failed=failed, stopped=0, not_run=not_run)
    assert step.run is not None and step.status == "success", step
    assert ran(tmp_path)[before:] == carried
    assert reported(tmp_path) == results(5)


@pytest.mark.invariant("RL-17")
def test_j3_after_stop_while_item_3_runs_run_from_the_loop_asks_and_carry_on_runs_item_3_from_where_it_stopped(
        win, qtbot, tmp_path):
    """J3: 5 items one at a time; Stop is pressed while item 3 runs its save. The question counts 2 of 5 done, 1
    stopped, 2 not run; Carry on runs item 3's save, items 4 and 5 whole, then report."""
    flag(tmp_path, "hold", 3)
    tab = opened(win, tmp_path, 5)

    def stop_in_item_3():
        win.run_flow(tab)
        qtbot.waitUntil(has(tmp_path, "save 3"), timeout=60_000)
        qtbot.wait(1000)
        win.stop_action.trigger()  # Stop (Shift+F5)

    stopped = do(win, qtbot, tab, stop_in_item_3)
    assert stopped.run is not None and stopped.status != "success", stopped
    unflag(tmp_path, "hold", 3)
    assert ran(tmp_path) == whole(1, 2) + ["fetch 3", "save 3"]
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, CARRY_ON)

    the_question(asked, stopped.run, 2, 5, failed=0, stopped=1, not_run=2)
    assert step.run is not None and step.status == "success", step
    assert ran(tmp_path)[before:] == ["save 3", *whole(4, 5), "report"]
    assert reported(tmp_path) == results(5)


# --- J4: every item had finished ---------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("config, twice", [
    ({}, ()), ({"save_retry": SAVE_RETRY, "if_one_fails": TRY_AGAIN, "tries": 3, "wait": "0s"}, (2,))],
    ids=["all worked", "worked when tried again"])
def test_j4_when_every_item_had_finished_run_from_the_loop_asks_nothing_and_runs_every_item_again(
        win, qtbot, tmp_path, config, twice):
    """J4: every item finished (in try it again after the others, item 2 only on its second try: its save, whose own
    Retry is on so that it is tried again after the others (RL-5), fails both its attempts in the first): Run from
    this block on on the Loop asks nothing and runs all 5 items again, then report (today it keeps all 5 and runs only
    report)."""
    flag(tmp_path, "fail_twice", *twice)
    tab = opened(win, tmp_path, 5, **config)
    first = run_now(win, qtbot, tab)
    assert first.run is not None and first.status == "success", (first, win.message_boxes)
    # (save 2 three times: both attempts of the Loop's first try, then its second try)
    assert ran(tmp_path).count("save 2") == (3 if twice else 1), ran(tmp_path)
    before = len(ran(tmp_path))

    step, asked = run_from_the_loop(win, qtbot, tab, None)

    assert asked == [], f"every item had finished, yet it asked: {asked}"
    assert step.run is not None and step.status == "success", step
    assert ran(tmp_path)[before:] == whole(1, 2, 3, 4, 5) + ["report"]
    assert reported(tmp_path) == results(5)


# --- J5: Cancel ------------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-17")
def test_j5_cancel_in_the_question_runs_nothing(win, qtbot, tmp_path):
    """J5: item 3 of 5 failed; Run from this block on on the Loop asks, and Cancel closes the question: no run starts,
    none is recorded, no block runs."""
    flag(tmp_path, "fail", 3)
    tab = opened(win, tmp_path, 5)
    first = run_now(win, qtbot, tab)
    assert first.status == "failed", (first, win.message_boxes)
    unflag(tmp_path, "fail", 3)
    runs, lines = run_ids(win), ran(tmp_path)

    step, asked = run_from_the_loop(win, qtbot, tab, CANCEL)

    the_question(asked, first.run, 2, 5, failed=1, stopped=0, not_run=2)
    assert step.run is None, step
    qtbot.wait(1000)  # (a run started late would have begun by now)
    assert run_ids(win) == runs and ran(tmp_path) == lines and not tab.running


# --- J6: the command line ----------------------------------------------------------------------------------------------

def cli_run(env, flow: Path, *args, ok=True):
    result = env.taskloom("run", flow, *args)
    if ok is not None:
        assert (result.returncode == 0) == ok, result.stdout[-3000:] + result.stderr[-3000:]
    return result


@pytest.mark.invariant("RL-17")
def test_j6_taskloom_run_from_the_loop_carries_on_without_asking(env):
    """J6: `taskloom run --from each`, which cannot ask, carries on: after item 3 of 5 failed (fixed since), it runs
    item 3 from save and items 4 and 5 whole, then report."""
    folder = env.root
    flow = items_flow(folder, 5)
    flag(folder, "fail", 3)
    cli_run(env, flow, ok=False)
    failed_run = env.last_run()[0]
    unflag(folder, "fail", 3)
    before = len(ran(folder))

    cli_run(env, flow, "--from", LOOP, "--inputs-from", failed_run)

    assert ran(folder)[before:] == ["save 3", *whole(4, 5), "report"]
    assert reported(folder) == results(5)


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("how", ["--from", "--only"])
def test_j6_all_items_runs_every_item_of_the_loop_again(env, how):
    """J6: with --all-items, `taskloom run --from each` (or --only each) runs all 5 items from their start, item 3
    having failed before; --from goes on to report, --only does not."""
    folder = env.root
    flow = items_flow(folder, 5)
    flag(folder, "fail", 3)
    cli_run(env, flow, ok=False)
    failed_run = env.last_run()[0]
    unflag(folder, "fail", 3)
    before = len(ran(folder))

    cli_run(env, flow, how, LOOP, "--inputs-from", failed_run, "--all-items")

    assert ran(folder)[before:] == whole(1, 2, 3, 4, 5) + (["report"] if how == "--from" else [])


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("where", [(), ("--from", "report"), ("--only", "make")],
                         ids=["a whole run", "from a block that is not a Loop", "only a block that is not a Loop"])
def test_j6_all_items_anywhere_else_is_refused_saying_where_it_belongs_and_runs_nothing(env, where):
    """J6: --all-items is for --from or --only on a Loop: with a whole run, or with a block that is not a Loop, it is
    refused in those words; no run is recorded and no block runs."""
    folder = env.root
    flow = items_flow(folder, 3)
    cli_run(env, flow)
    earlier = env.last_run()[0]
    lines = ran(folder)

    refused = cli_run(env, flow, *where, *(("--inputs-from", earlier) if where else ()), "--all-items", ok=False)

    assert ALL_ITEMS_REFUSED in refused.stderr, refused.stderr[-3000:]
    assert env.last_run()[0] == earlier and ran(folder) == lines


@pytest.mark.invariant("RL-17")
def test_j6_after_a_crash_in_the_editor_taskloom_run_from_the_loop_carries_on_from_where_each_item_stopped(
        win, qtbot, tmp_path):
    """J6: 5 items one at a time; the run process dies while item 3 runs its save. `taskloom run --from each
    --inputs-from <that run>` carries on: item 3 from save, items 4 and 5 whole, then report."""
    flag(tmp_path, "hold", 3)
    tab = opened(win, tmp_path, 5)
    died = crash(win, qtbot, tab, has(tmp_path, "save 3"))
    unflag(tmp_path, "hold", 3)
    before = len(ran(tmp_path))

    result = taskloom_cli(win, "run", tmp_path / "flow.yaml", "--from", LOOP, "--inputs-from", died.run, cwd=tmp_path)

    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert ran(tmp_path)[before:] == ["save 3", *whole(4, 5), "report"]
    assert reported(tmp_path) == results(5)
