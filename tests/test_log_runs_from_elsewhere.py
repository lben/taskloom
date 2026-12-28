"""A run started outside the editor (the scheduler service, a terminal) in the Log of its open flow
(docs/promises/panels-in-context.yaml, LG-6 and LG-8): its lines come while it goes, each once and in order, within 3
seconds of being written, as for a run started here, and it never changes which tab is in front. What the editor says
after it has ended (Validate) stays, with Clear log too (LG-5).

Each such run is a real process, `taskloom run` as the scheduler service or a terminal starts it (once the service
itself), against the test's own Taskloom folder; the editor is the real window. What the Log shows is read from its
text on screen (tests/test_log_in_context.py); when each line was written is read from the run history."""

import contextlib
import datetime as dt
import os
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskloom.editor.dialogs import RunDialog  # noqa: E402
from taskloom.history import History  # noqa: E402
from tests.test_history_list_scheduled import double_click, scheduler_service  # noqa: E402
from tests.test_lines import run_elsewhere, shown, wait_runs  # noqa: E402
from tests.test_log_in_context import (EARLIER, LATEST, all_blocks, button, log_lines, messages, press,  # noqa: E402
                                       run_now, runs_shown, under)
from tests.test_paths_editor_running import (MANUAL, NIGHTLY, eventually, gated, open_the_editor,  # noqa: E402
                                             printing, running_run, start_elsewhere, stop_elsewhere,
                                             wait_without_the_editor, write_blocks)
from tests.test_wait_countdown import counting, line, seconds_left  # noqa: E402

SOON = 3 + 0.9  # the promise's 3 seconds, and what a busy Windows runner pauses
TWO_LOOKS = 4_500  # ms: the editor has looked at the run history twice more


# --- the runs --------------------------------------------------------------------------------------------------------

def speaks_twice(name: str, then="pass") -> dict:
    """A block that prints "<name> begins", waits for the file <name>.txt next to the flow, prints "<name> ends" and
    does `then`."""
    block = gated(f"{name}.txt", f"print('{name} ends')\n{then}")
    block["config"]["code"] = f"print('{name} begins')\n" + block["config"]["code"]
    return block


def nightly_flow(path: Path, then="pass") -> Path:
    """nightly (a Schedule block) -> one -> two, which waits for two.txt between its two lines."""
    return write_blocks(path, {"nightly": NIGHTLY, "one": printing("one speaks"), "two": speaks_twice("two", then)},
                        ["nightly.start -> one.after", "one.done -> two.after"])


SAID = ["one speaks", "two begins", "two ends"]  # what its blocks say


def query(win, sql: str, *args) -> list:
    if not win.home.history_db.exists():
        return []
    History(win.home.history_db).close()  # (the first run of all makes the file, then its tables one by one: all there)
    with contextlib.closing(sqlite3.connect(win.home.history_db, timeout=30)) as db:
        return db.execute(sql, args).fetchall()


def written(win, message: str) -> list[float]:
    """When a run wrote `message`, for each time it did (seconds since 1970)."""
    return [dt.datetime.fromisoformat(ts).timestamp()
            for (ts,) in query(win, "SELECT ts FROM logs WHERE message = ? ORDER BY ts", message)]


@contextlib.contextmanager
def going(win, flow: Path, *args, gates=("two",)):
    """A run of `flow` started elsewhere, going on until its gates open; its process."""
    proc = start_elsewhere(win, flow, *args)
    try:
        yield proc
    finally:
        for gate in gates:
            (flow.parent / f"{gate}.txt").write_text("")
        stop_elsewhere(proc)


def open_gate(flow: Path, name="two"):
    (flow.parent / f"{name}.txt").write_text("")


def said(win) -> list[str]:
    """What the blocks said, as the Log shows it."""
    return [entry.message for entry in log_lines(win) if entry.block]


def run_ends(win) -> list[tuple[int, str]]:
    """The last lines of runs the Log shows: (the run, how it ended)."""
    return [(entry.run, entry.message.split()[-1]) for entry in log_lines(win)
            if entry.run is not None and " started" not in entry.message]


def comes(win, qtbot, message: str) -> float:
    """Wait for `message` in the Log; the seconds since the run wrote it."""
    if not eventually(qtbot, lambda: message in messages(win), timeout=20_000):
        pytest.fail(f"{message!r}, written {time.time() - max(written(win, message), default=0):.0f} s ago, is not in "
                    f"the Log: {messages(win)}")
    return time.time() - written(win, message)[-1]


# --- LG-6: its lines, while it goes -----------------------------------------------------------------------------------

@pytest.mark.invariant("LG-6")
def test_a_run_of_elsewhere_that_starts_while_its_flow_is_open_comes_line_by_line(win, qtbot, tmp_path):
    """The flow is open when the scheduler's run starts. Each line is in the Log within 3 seconds of being written: the
    run's start, what the first block said, what the second said before it waits; the canvas shows the first done and
    the second running. When the run has ended the rest is there too, and later still each line is there once."""
    flow = nightly_flow(tmp_path / "nightly.yaml")
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        delays = {text: comes(win, qtbot, text) for text in SAID[:2]}
        run_id = running_run(win, flow)
        assert (runs_shown(win), said(win), run_ends(win)) == ([run_id], SAID[:2], [])
        assert eventually(qtbot, lambda: tab.scene.nodes["two"].status == "running", timeout=4_000)
        assert shown(tab) == {"nightly": ("success", run_id), "one": ("success", run_id), "two": ("running", run_id)}
        open_gate(flow)
        delays[SAID[2]] = comes(win, qtbot, SAID[2])
        assert proc.wait(60) == 0

    assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")]), messages(win)
    assert delays["one speaks"] < SOON and delays["two begins"] < SOON and delays["two ends"] < SOON, delays
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == ([run_id], SAID, [(run_id, "success")])
    assert shown(tab) == {block: ("success", run_id) for block in ("nightly", "one", "two")}


@pytest.mark.invariant("LG-6")
def test_a_flow_opened_while_it_runs_elsewhere_shows_all_the_runs_lines_from_the_first(win, qtbot, tmp_path):
    """The run has already said two lines when you open its flow: both are there within 3 seconds, with the run's start;
    the third comes when it is written; when the run has ended each is there once."""
    flow = nightly_flow(tmp_path / "going.yaml")
    with going(win, flow, "--trigger", "nightly") as proc:
        wait_without_the_editor(lambda: written(win, "two begins"))
        run_id = running_run(win, flow)
        opened = time.monotonic()
        tab = win.open_flow(flow)
        assert eventually(qtbot, lambda: said(win) == SAID[:2], timeout=SOON * 1000), messages(win)
        assert time.monotonic() - opened < SOON
        assert runs_shown(win) == [run_id] and tab.scene.nodes["two"].status == "running"
        open_gate(flow)
        assert proc.wait(60) == 0

    assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")]), messages(win)
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == ([run_id], SAID, [(run_id, "success")])


@pytest.mark.invariant("LG-6")
def test_a_run_the_scheduler_service_starts_comes_into_the_open_flows_log_while_it_goes(win, qtbot, tmp_path):
    """The scheduler service itself starts the flow you have open: what it says is in the Log within 3 seconds, before
    the run ends."""
    flow = nightly_flow(tmp_path / "service.yaml")
    flow.write_text(flow.read_text(encoding="utf-8").replace("cron: 0 2 * * *", "every: 1 minute"), encoding="utf-8")
    tab = win.open_flow(flow)
    assert win.save(tab)  # saved with its Schedule block: listed for the scheduler service
    with scheduler_service(win, qtbot):
        try:
            qtbot.waitUntil(lambda: bool(written(win, "two begins")), timeout=30_000)
            assert comes(win, qtbot, "two begins") < SOON
            assert said(win) == SAID[:2] and tab.scene.nodes["two"].status == "running"
        finally:
            open_gate(flow)
        assert eventually(qtbot, lambda: len(run_ends(win)) == 1, timeout=30_000), messages(win)
        assert said(win) == SAID


@pytest.mark.invariant("LG-6")
def test_with_a_block_selected_only_its_lines_of_a_run_of_elsewhere_go_on_coming(win, qtbot, tmp_path):
    """You select the second block while the run goes: the Log goes on with what that block says and nothing else, no
    start or end of the run. Show all: every line of the run, once."""
    flow = nightly_flow(tmp_path / "selected.yaml")
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        assert [entry.message for entry in under(win, qtbot, tab, "two")] == ["two begins"]
        open_gate(flow)
        comes(win, qtbot, "two ends")
        assert proc.wait(60) == 0
        qtbot.wait(TWO_LOOKS)

    assert messages(win) == ["two begins", "two ends"]
    all_blocks(win)
    assert said(win) == SAID and len(runs_shown(win)) == len(run_ends(win)) == 1, messages(win)


# --- LG-6: the same as a run started here -----------------------------------------------------------------------------

def without_its_own(message: str) -> str:
    """A line apart from what differs from one run to the next: the run's number, times and its folder."""
    message = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d|\d\d:\d\d:\d\d", "TIME", message)
    return re.sub(r"(run #|runs[\\/])\d+", r"\1N", message)


@pytest.mark.invariant("LG-6")
@pytest.mark.invariant("LG-7")
def test_the_lines_of_a_run_of_elsewhere_are_those_of_a_run_started_here(win, qtbot, tmp_path, monkeypatch):
    """A flow with a parameter, a table, a wait, a block that fails and a warning. You run it with Run now, then the
    same flow runs in a terminal: the Log shows the same lines, the first with the same parameters, the warning once,
    the table's file and why the block failed."""
    flow = write_blocks(tmp_path / "same.yaml", {
        "manual": MANUAL,
        "load": {"type": "logic.python", "config": {
            "inputs": [], "outputs": ["rows"],
            "code": "import polars as pl\nprint('loading', params['month'])\nrows = pl.DataFrame({'n': [1, 2]})"}},
        "pause": {"type": "logic.wait", "config": {"seconds": 0.1}},
        "check": {"type": "logic.python", "config": {"inputs": ["rows"], "outputs": [],
                                                     "code": "raise ValueError('no sales')"}},
        "spare": {"type": "logic.python", "config": {"code": "output = 1", "colour": 3}},
    }, ["manual.start -> load.after", "load.rows -> pause.value", "pause.value -> check.rows"])
    flow.write_text("params:\n  month: {type: text, value: '2026-11'}\n"
                    + flow.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(RunDialog, "exec", lambda dialog: True)  # (Run now asks the parameters: as they are)
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    here = [entry._replace(date=None, time="", message=without_its_own(entry.message)) for entry in log_lines(win)]
    assert "run #N · TIME started month=2026-11" in [entry.message for entry in here], here

    elsewhere_id = run_elsewhere(win, flow)
    assert eventually(qtbot, lambda: (elsewhere_id, "failed") in run_ends(win)), messages(win)
    qtbot.wait(TWO_LOOKS)
    there = [entry._replace(date=None, time="", message=without_its_own(entry.message)) for entry in log_lines(win)]

    assert Counter(there) == Counter(here)
    # (in the same order too; a warning found before the run comes before its start here, after it there)
    assert [e for e in there if e.level != "WARNING"] == [e for e in here if e.level != "WARNING"]
    assert len([e for e in there if "colour" in e.message]) == 1, there


@pytest.mark.invariant("LG-6")
def test_the_canvas_follows_a_run_of_elsewhere_as_one_started_here(win, qtbot, tmp_path):
    """The flow has run. It runs again, started here, and you look while its second block works: the first is done, the
    second running, the third shows nothing of the run before. The same flow started elsewhere shows the same."""
    flow = write_blocks(tmp_path / "canvas.yaml", {
        "manual": MANUAL, "one": printing("one speaks"), "two": speaks_twice("two"), "three": printing("three speaks")},
        ["manual.start -> one.after", "one.done -> two.after", "two.done -> three.after"])
    tab = win.open_flow(flow)
    open_gate(flow)
    run_now(win, qtbot, tab)

    def states() -> dict:
        return {block: node.status for block, node in tab.scene.nodes.items()}

    (tmp_path / "two.txt").unlink()
    win.run_action.trigger()
    qtbot.waitUntil(lambda: states()["two"] == "running", timeout=60_000)
    here = states()
    open_gate(flow)
    wait_runs(qtbot, tab, 2)
    assert here == {"manual": "success", "one": "success", "two": "running", "three": None}
    (tmp_path / "two.txt").unlink()

    with going(win, flow) as proc:
        assert eventually(qtbot, lambda: states()["two"] == "running", timeout=20_000), states()
        run_id = running_run(win, flow)
        assert states() == here
        assert tab.scene.nodes["two"].status_text == "running"
        open_gate(flow)
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: shown(tab) == {b: ("success", run_id) for b in states()}), shown(tab)


@pytest.mark.invariant("LG-6")
def test_a_wait_block_of_a_run_of_elsewhere_counts_down_on_the_canvas(win, qtbot, tmp_path):
    """The scheduler's run waits 60 seconds in a Wait block: under the block the time left counts down to the moment the
    run's own line names, as it does for a run started here."""
    flow = write_blocks(tmp_path / "wait.yaml", {
        "nightly": NIGHTLY, "pause": {"type": "logic.wait", "config": {"seconds": 60}}},
        ["nightly.start -> pause.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=()):
        assert eventually(qtbot, lambda: counting(line(tab, "pause")), timeout=20_000), line(tab, "pause")
        (said_until,) = query(win, "SELECT ts FROM logs WHERE message LIKE 'waiting 60 s%'")
        ends = dt.datetime.fromisoformat(said_until[0]).timestamp() + 60
        assert abs(time.time() + seconds_left(line(tab, "pause")) - ends) < 2.5


# --- LG-6: two runs at once -------------------------------------------------------------------------------------------

@pytest.mark.invariant("LG-6")
def test_your_run_and_a_scheduled_one_at_once_both_show_each_line_once_and_in_its_own_run(win, qtbot, tmp_path):
    """You press Run now while the scheduler's run of the same flow goes: the Log shows the lines of both. The scheduled
    one ends first, then yours: the Log shows yours, the one that ended last; with Earlier runs too every line of both
    is there once; opened from Run history, each run has its own lines only."""
    flow = write_blocks(tmp_path / "beside.yaml", {
        "manual": MANUAL, "yours": speaks_twice("yours"), "nightly": NIGHTLY, "theirs": speaks_twice("theirs")},
        ["manual.start -> yours.after", "nightly.start -> theirs.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly", gates=("yours", "theirs")) as proc:
        wait_without_the_editor(lambda: written(win, "theirs begins"))
        scheduled = running_run(win, flow)
        win.run_action.trigger()
        both = eventually(qtbot, lambda: sorted(said(win)) == ["theirs begins", "yours begins"], timeout=30_000)
        assert both, messages(win)
        assert tab.scene.nodes["yours"].status == tab.scene.nodes["theirs"].status == "running"
        open_gate(flow, "theirs")
        assert proc.wait(60) == 0
        qtbot.wait(TWO_LOOKS)
        open_gate(flow, "yours")
        yours = wait_runs(qtbot, tab, 1)
    qtbot.wait(TWO_LOOKS)

    assert (runs_shown(win), said(win)) == ([yours], ["yours begins", "yours ends"])
    press(win, EARLIER)
    assert Counter(said(win)) == Counter(["yours begins", "yours ends", "theirs begins", "theirs ends"])
    assert Counter(runs_shown(win)) == Counter([scheduled, yours])
    for run_id, name in ((scheduled, "theirs"), (yours, "yours")):
        double_click(win, run_id)
        assert (runs_shown(win), said(win)) == ([run_id], [f"{name} begins", f"{name} ends"])


@pytest.mark.invariant("LG-6")
def test_two_runs_of_elsewhere_of_the_same_block_at_once_keep_their_lines_apart(win, qtbot, tmp_path):
    """The flow may run alongside itself. Two terminals run it for ana and for ben at the same time: while both go the
    Log shows both first lines, and when both have ended each run has its own two lines, once."""
    code = ("import os, time\nwho = params['who']\nprint(who, 'begins')\n"
            "while not os.path.exists(f'{who}.txt'):\n    time.sleep(0.05)\nprint(who, 'ends')\n")
    flow = write_blocks(tmp_path / "alongside.yaml", {
        "manual": MANUAL, "greet": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": code}}},
        ["manual.start -> greet.after"])
    flow.write_text("overlap: allow\nparams:\n  who: {type: text, value: nobody}\n"
                    + flow.read_text(encoding="utf-8"), encoding="utf-8")
    win.open_flow(flow)
    with going(win, flow, "--param", "who=ana", gates=("ana", "ben")) as ana:
        wait_without_the_editor(lambda: written(win, "ana begins"))
        first = running_run(win, flow)
        with going(win, flow, "--param", "who=ben", gates=("ana", "ben")) as ben:
            assert comes(win, qtbot, "ben begins") < SOON
            assert sorted(said(win)) == ["ana begins", "ben begins"]
            open_gate(flow, "ana")
            assert ana.wait(60) == 0
            open_gate(flow, "ben")
            assert ben.wait(60) == 0

    assert eventually(qtbot, lambda: said(win) == ["ben begins", "ben ends"]), messages(win)  # (it ended last)
    qtbot.wait(TWO_LOOKS)
    press(win, EARLIER)
    assert Counter(said(win)) == Counter(["ana begins", "ana ends", "ben begins", "ben ends"])
    for run_id, who in ((first, "ana"), (first + 1, "ben")):
        double_click(win, run_id)
        assert (runs_shown(win), said(win)) == ([run_id], [f"{who} begins", f"{who} ends"])


@pytest.mark.invariant("LG-6")
def test_two_lines_that_run_elsewhere_at_once_each_keep_their_blocks_on_the_canvas(win, qtbot, tmp_path):
    """The night line goes, at its second block. The day line, of the same flow, starts and ends in a terminal before
    the editor looks again: its block shows its result, and the night line's blocks stay as they were: done, running,
    and nothing yet, not the result of the run before. The Log stays with the run that goes. A flow opened now, whose
    newest finished run is newer than the one going, shows the one going too."""
    flow = write_blocks(tmp_path / "lines.yaml", {
        "nightly": NIGHTLY, "one": printing("one speaks"), "two": speaks_twice("two"),
        "three": printing("three speaks"), "daily": NIGHTLY, "day": printing("day speaks")},
        ["nightly.start -> one.after", "one.done -> two.after", "two.done -> three.after", "daily.start -> day.after"])
    tab = win.open_flow(flow)
    open_gate(flow)
    before = run_elsewhere(win, flow, "--trigger", "nightly")
    night_line = ("one", "two", "three")
    assert eventually(qtbot, lambda: shown(tab, night_line) == {b: ("success", before) for b in night_line}), shown(tab)
    (tmp_path / "two.txt").unlink()
    with going(win, flow, "--trigger", "nightly") as proc:
        assert eventually(qtbot, lambda: (runs_shown(win), said(win)) == (
            [running_run(win, flow)], ["one speaks", "two begins"]), timeout=30_000), messages(win)
        night = running_run(win, flow)
        day = run_elsewhere(win, flow, "--trigger", "daily")
        assert eventually(qtbot, lambda: shown(tab, ["day"]) == {"day": ("success", day)}), shown(tab)
        assert shown(tab, night_line) == {"one": ("success", night), "two": ("running", night), "three": (None, None)}
        assert (runs_shown(win), said(win)) == ([night], ["one speaks", "two begins"])

        win.close_tab(tab)
        tab = win.open_flow(flow)
        assert eventually(qtbot, lambda: said(win) == ["one speaks", "two begins"], timeout=SOON * 1000), messages(win)
        assert shown(tab, night_line) == {"one": ("success", night), "two": ("running", night), "three": (None, None)}
        open_gate(flow)
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: shown(tab, night_line) == {b: ("success", night) for b in night_line}), shown(tab)
    assert (runs_shown(win), said(win)) == ([night], ["one speaks", "two begins", "two ends", "three speaks"])


def two_lines(path: Path) -> Path:
    """Two lines of one flow: nightly -> one -> two, which waits for two.txt between its two lines; daily -> day,
    which waits for day.txt between its two."""
    return write_blocks(path, {"nightly": NIGHTLY, "one": printing("one speaks"), "two": speaks_twice("two"),
                               "daily": NIGHTLY, "day": speaks_twice("day")},
                        ["nightly.start -> one.after", "one.done -> two.after", "daily.start -> day.after"])


DAY = ["day begins", "day ends"]  # what the day line's block says


@pytest.mark.invariant("LG-6")
def test_with_earlier_runs_too_a_run_of_elsewhere_that_goes_between_two_looks_beside_another_comes_above_it(
        win, qtbot, tmp_path):
    """The switch is on Earlier runs too. The night line of the flow goes, at its second block; the day line starts
    and ends in a terminal before the editor looks again. Within 3 seconds the day run's lines and its end are in the
    Log, once and in order, above the night run's, which goes on below as the run that goes. When the night run has
    ended too, each line of both runs is there once."""
    flow = two_lines(tmp_path / "between.yaml")
    win.open_flow(flow)
    press(win, EARLIER)
    open_gate(flow, "day")
    with going(win, flow, "--trigger", "nightly") as proc:
        assert eventually(qtbot, lambda: said(win) == SAID[:2], timeout=30_000), messages(win)
        night = running_run(win, flow)
        day = run_elsewhere(win, flow, "--trigger", "daily")  # (the editor gets no turn meanwhile)
        assert comes(win, qtbot, "day ends") < SOON
        qtbot.wait(TWO_LOOKS)
        assert (runs_shown(win), said(win), run_ends(win)) == ([day, night], DAY + SAID[:2], [(day, "success")])
        open_gate(flow)
        assert proc.wait(60) == 0

    assert eventually(qtbot, lambda: (night, "success") in run_ends(win)), messages(win)
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == (
        [day, night], DAY + SAID, [(day, "success"), (night, "success")])


@pytest.mark.invariant("LG-6")
@pytest.mark.parametrize("first", ["day", "night"], ids=["the_second_ends_first", "the_first_ends_first"])
def test_with_earlier_runs_too_of_two_runs_of_elsewhere_at_once_the_one_that_ends_first_stays_above_the_other(
        win, qtbot, tmp_path, first):
    """The switch is on Earlier runs too. The night line of the flow goes; the day line starts in a terminal and goes
    on over several looks of the editor: the first lines of both runs are in the Log. One of the two runs ends while
    the other goes: within 3 seconds its last line and its end are in the Log, and all its lines stay there, once and
    in order, above those of the run that goes. When that one has ended too, each line of both runs is there once."""
    flow = two_lines(tmp_path / "spans.yaml")
    win.open_flow(flow)
    press(win, EARLIER)
    with going(win, flow, "--trigger", "nightly", gates=("two", "day")) as night_proc:
        assert eventually(qtbot, lambda: said(win) == SAID[:2], timeout=30_000), messages(win)
        night = running_run(win, flow)
        with going(win, flow, "--trigger", "daily", gates=("two", "day")) as day_proc:
            assert comes(win, qtbot, "day begins") < SOON
            [(day,)] = query(win, "SELECT run_id FROM logs WHERE message = ?", "day begins")
            qtbot.wait(TWO_LOOKS)  # (it goes on over several looks)
            assert Counter(said(win)) == Counter(SAID[:2] + DAY[:1]), messages(win)
            # The run that ends first, then the other: (the run, its process, its gate, what its blocks say)
            lines = {"day": (day, day_proc, "day", DAY), "night": (night, night_proc, "two", SAID)}
            (one, one_proc, one_gate, one_says), (other, other_proc, other_gate, other_says) = (
                lines[first], lines["night" if first == "day" else "day"])
            open_gate(flow, one_gate)
            assert one_proc.wait(60) == 0
            assert comes(win, qtbot, one_says[-1]) < SOON
            qtbot.wait(TWO_LOOKS)
            assert (runs_shown(win), said(win), run_ends(win)) == (
                [one, other], one_says + other_says[:-1], [(one, "success")])
            open_gate(flow, other_gate)
            assert other_proc.wait(60) == 0

    assert eventually(qtbot, lambda: (other, "success") in run_ends(win)), messages(win)
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == (
        [one, other], one_says + other_says, [(one, "success"), (other, "success")])


def yours_and_theirs(path: Path) -> Path:
    """Two lines of one flow: manual -> yours, which you start with Run now, and nightly -> theirs, which a terminal or
    the scheduler starts; each block waits for its own file (yours.txt, theirs.txt) between its two lines."""
    return write_blocks(path, {"manual": MANUAL, "yours": speaks_twice("yours"),
                               "nightly": NIGHTLY, "theirs": speaks_twice("theirs")},
                        ["manual.start -> yours.after", "nightly.start -> theirs.after"])


YOURS, THEIRS = ["yours begins", "yours ends"], ["theirs begins", "theirs ends"]  # what their blocks say


@contextlib.contextmanager
def your_run(win, qtbot, tab, flow: Path):
    """Press Run now: your run goes until the file yours.txt is there. At the end the file is made and the run's end
    waited for, also when the test fails (no run of yours is left going)."""
    win.run_action.trigger()
    try:
        yield
    finally:
        open_gate(flow, "yours")
        wait_runs(qtbot, tab, len(tab.runs))


@pytest.mark.invariant("LG-4")
@pytest.mark.invariant("LG-6")
def test_with_earlier_runs_too_your_run_comes_below_the_earlier_one_while_it_goes_and_when_it_ends(
        win, qtbot, tmp_path):
    """The flow ran in a terminal before. The switch is on Earlier runs too and you press Run now: while your run goes
    its lines come into the Log within 3 seconds, once and in order, below the earlier run's; when it has ended, and
    two looks of the editor later, each line of both runs is there once."""
    flow = yours_and_theirs(tmp_path / "yours.yaml")
    tab = win.open_flow(flow)
    open_gate(flow, "theirs")
    before = run_elsewhere(win, flow, "--trigger", "nightly")
    assert eventually(qtbot, lambda: run_ends(win) == [(before, "success")]), messages(win)
    press(win, EARLIER)
    with your_run(win, qtbot, tab, flow):
        assert comes(win, qtbot, "yours begins") < SOON
        mine = tab.runs[-1].run_id
        qtbot.wait(TWO_LOOKS)
        assert (runs_shown(win), said(win), run_ends(win)) == (
            [before, mine], THEIRS + YOURS[:1], [(before, "success")])
        open_gate(flow, "yours")
        assert comes(win, qtbot, "yours ends") < SOON
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == (
        [before, mine], THEIRS + YOURS, [(before, "success"), (mine, "success")])


@pytest.mark.invariant("LG-6")
@pytest.mark.parametrize("first", ["theirs", "yours"], ids=["theirs_ends_first", "yours_ends_first"])
def test_with_earlier_runs_too_your_run_beside_one_of_elsewhere_each_come_once_and_the_one_that_ends_stays_above(
        win, qtbot, tmp_path, first):
    """The switch is on Earlier runs too. The scheduler's run of the flow goes, and you press Run now: the first line
    of each run comes into the Log within 3 seconds, once. One of the two ends while the other goes: within 3 seconds
    its last line is there, and two looks later all its lines and its end, once and in order, above the lines of the
    run that goes. When that one has ended too, each line of both runs is there once."""
    flow = yours_and_theirs(tmp_path / "beside.yaml")
    tab = win.open_flow(flow)
    press(win, EARLIER)
    with going(win, flow, "--trigger", "nightly", gates=("yours", "theirs")):
        assert comes(win, qtbot, "theirs begins") < SOON
        theirs = running_run(win, flow)
        with your_run(win, qtbot, tab, flow):
            assert comes(win, qtbot, "yours begins") < SOON
            mine = tab.runs[-1].run_id
            qtbot.wait(TWO_LOOKS)
            assert Counter(said(win)) == Counter(THEIRS[:1] + YOURS[:1]), messages(win)
            # The run that ends first, then the other: (the run, what its block says; its gate is the block's name)
            runs = {"theirs": (theirs, THEIRS), "yours": (mine, YOURS)}
            other_name = "yours" if first == "theirs" else "theirs"
            (one, one_says), (other, other_says) = runs[first], runs[other_name]
            open_gate(flow, first)
            assert comes(win, qtbot, one_says[-1]) < SOON
            qtbot.wait(TWO_LOOKS)
            assert (runs_shown(win), said(win), run_ends(win)) == (
                [one, other], one_says + other_says[:1], [(one, "success")])
            open_gate(flow, other_name)
            assert comes(win, qtbot, other_says[-1]) < SOON
        qtbot.wait(TWO_LOOKS)

    assert (runs_shown(win), said(win), run_ends(win)) == (
        [one, other], one_says + other_says, [(one, "success"), (other, "success")])


@pytest.mark.invariant("LG-6")
def test_with_earlier_runs_too_a_run_of_elsewhere_between_two_looks_while_your_run_goes_comes_above_it(
        win, qtbot, tmp_path):
    """The switch is on Earlier runs too and your run (Run now) goes. A run of the same flow starts and ends in a
    terminal before the editor looks again: within 3 seconds its lines and its end are in the Log, once and in order,
    above yours, whose lines go on coming below. When yours has ended, each line of both runs is there once."""
    flow = yours_and_theirs(tmp_path / "between.yaml")
    tab = win.open_flow(flow)
    press(win, EARLIER)
    with your_run(win, qtbot, tab, flow):
        assert comes(win, qtbot, "yours begins") < SOON
        mine = tab.runs[-1].run_id
        open_gate(flow, "theirs")
        theirs = run_elsewhere(win, flow, "--trigger", "nightly")  # (the editor gets no turn meanwhile)
        assert comes(win, qtbot, "theirs ends") < SOON
        qtbot.wait(TWO_LOOKS)
        assert (runs_shown(win), said(win), run_ends(win)) == (
            [theirs, mine], THEIRS + YOURS[:1], [(theirs, "success")])
        open_gate(flow, "yours")
        assert comes(win, qtbot, "yours ends") < SOON
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), said(win), run_ends(win)) == (
        [theirs, mine], THEIRS + YOURS, [(theirs, "success"), (mine, "success")])


@pytest.mark.invariant("LG-6")
def test_a_loop_of_a_run_of_elsewhere_counts_its_items_on_the_canvas_as_they_go(win, qtbot, tmp_path):
    """A Loop over a, b and c, two at a time, whose inner block waits for each item's file and makes a table. When a has
    ended the Loop says 1 of 3 with 2 running, and the block inside it is still running. At the end it says 3 of 3, and
    the line about the inner block's table is in the Log once, not once per item."""
    code = ("import os, time\nprint(item, 'begins')\nwhile not os.path.exists(f'{item}.txt'):\n    time.sleep(0.05)\n"
            "output = pl.DataFrame({'who': [item]})\n")
    flow = write_blocks(tmp_path / "loop.yaml", {
        "manual": MANUAL,
        "names": {"type": "logic.python", "config": {"inputs": [], "code": "output = ['a', 'b', 'c']"}},
        "each": {"type": "logic.loop", "config": {"at_the_same_time": 2}},
        "make": {"type": "logic.python", "inside": "each", "config": {"inputs": ["item"], "code": code}}},
        ["manual.start -> names.after", "names.output -> each.items", "each.item -> make.item",
         "make.output -> each.result"])
    tab = win.open_flow(flow)
    with going(win, flow, gates=("a", "b", "c")) as proc:
        assert eventually(qtbot, lambda: tab.scene.progress.get("each") == (0, 3, 2), timeout=30_000), messages(win)
        open_gate(flow, "a")
        assert eventually(qtbot, lambda: tab.scene.progress.get("each") == (1, 3, 2)), tab.scene.progress
        assert tab.scene.nodes["make"].status == tab.scene.nodes["each"].status == "running"
        open_gate(flow, "b")
        open_gate(flow, "c")
        assert proc.wait(60) == 0

    assert eventually(qtbot, lambda: len(run_ends(win)) == 1), messages(win)
    assert tab.scene.progress["each"] == (3, 3, 0)
    assert tab.scene.nodes["make"].status == tab.scene.nodes["each"].status == "success"
    assert len([entry for entry in log_lines(win) if entry.block == "make" and "begins" not in entry.message]) == 1


# --- LG-6: its end ----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("LG-6")
@pytest.mark.parametrize("ending", ["it_ends", "it_crashes"])
def test_a_run_that_ends_or_crashes_between_two_looks_of_the_editor_has_its_last_lines_and_its_end(
        win, qtbot, tmp_path, ending):
    """The editor has seen the run's first lines. Before it looks again the run ends, or its process is killed: its last
    lines and how it ended are in the Log, once."""
    flow = nightly_flow(tmp_path / "ending.yaml", then="pass" if ending == "it_ends" else "time.sleep(60)")
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        run_id = running_run(win, flow)
        open_gate(flow)
        wait_without_the_editor(lambda: written(win, "two ends"))
        if ending == "it_crashes":
            proc.kill()
        proc.wait(60)

    end = (run_id, "failed" if ending == "it_crashes" else "success")
    assert eventually(qtbot, lambda: run_ends(win) == [end], timeout=10_000), messages(win)
    qtbot.wait(TWO_LOOKS)
    assert (runs_shown(win), run_ends(win)) == ([run_id], [end])
    assert [text for text in said(win) if text in SAID] == SAID
    assert tab.scene.nodes["two"].status == end[1]


@pytest.mark.invariant("LG-6")
@pytest.mark.invariant("LG-4")
def test_the_log_changes_to_a_run_of_elsewhere_when_it_starts(win, qtbot, tmp_path):
    """You ran the flow and the Log shows that run, on Latest run. The scheduler's run starts: the Log changes to it
    while it goes, and still shows it alone when it has ended; Earlier runs too shows yours above it."""
    flow = write_blocks(tmp_path / "changes.yaml", {
        "manual": MANUAL, "mine": printing("mine speaks"), "nightly": NIGHTLY, "two": speaks_twice("two")},
        ["manual.start -> mine.after", "nightly.start -> two.after"])
    tab = win.open_flow(flow)
    mine = run_now(win, qtbot, tab)
    assert button(win, LATEST).isChecked()
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        scheduled = running_run(win, flow)
        assert (runs_shown(win), said(win)) == ([scheduled], ["two begins"])
        open_gate(flow)
        assert proc.wait(60) == 0

    assert eventually(qtbot, lambda: run_ends(win) == [(scheduled, "success")]), messages(win)
    assert said(win) == ["two begins", "two ends"]
    press(win, EARLIER)
    assert (runs_shown(win), said(win)) == ([mine, scheduled], ["mine speaks", "two begins", "two ends"])


@pytest.mark.invariant("LG-6")
def test_an_editor_opened_after_a_run_of_elsewhere_has_ended_shows_its_lines_once(win, qtbot, tmp_path):
    """The run started and ended while the editor was closed. You start the editor and open the flow: the run's lines
    are there, and after some seconds still once."""
    flow = nightly_flow(tmp_path / "after.yaml")
    open_gate(flow)
    run_id = run_elsewhere(win, flow, "--trigger", "nightly")

    later = open_the_editor(qtbot, win.home)
    later.open_flow(flow)
    first_look = (runs_shown(later), said(later), run_ends(later))
    qtbot.wait(TWO_LOOKS)

    assert first_look == ([run_id], SAID, [(run_id, "success")])
    assert (runs_shown(later), said(later), run_ends(later)) == first_look


# --- LG-5, LG-1, LG-4: what the editor says after it has ended --------------------------------------------------------

# A block nothing leads to, with a setting its type does not have: Validate warns about it, ending so; a run says the
# same warning ending "(not taking part in this run)".
SPARE = {"type": "logic.python", "config": {"code": "output = 1", "colour": 3}}
OFF = "(off: not connected to a start block)"


def validated(win) -> list[str]:
    """Validate's warnings in the Log."""
    return [message for message in messages(win) if message.endswith(OFF)]


@pytest.mark.invariant("LG-5")
def test_what_validate_says_after_clear_log_stays_when_a_run_of_elsewhere_ended_before_the_editor_looked(
        win, qtbot, tmp_path):
    """The scheduler's run of the flow ends, and before the editor looks again you choose Clear log, then press
    Validate, which warns about a block: the Log shows that warning alone, and still does two looks later."""
    flow = write_blocks(tmp_path / "cleared.yaml", {"nightly": NIGHTLY, "two": speaks_twice("two"), "spare": SPARE},
                        ["nightly.start -> two.after"])
    tab = win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        comes(win, qtbot, "two begins")
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None)
        win.log.text.clear_log.trigger()  # (the Log's right-click entry; its menu would let the editor look first)
        win.validate_action.trigger()  # F7
        warned = messages(win)
        qtbot.wait(TWO_LOOKS)

    assert len(warned) == 1 and warned[0].endswith(OFF), warned
    assert tab.scene.nodes["two"].status == "success"  # (the editor has seen the run's end)
    assert messages(win) == warned


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-4")
def test_what_validate_says_after_a_run_of_elsewhere_that_went_between_two_looks_stays_beside_its_lines(
        win, qtbot, tmp_path):
    """The scheduler's run of the flow starts and ends between two looks of the editor, and before the next you press
    Validate, which warns about a block: the Log changes to that run, its lines and its end, and the warning stays
    there with them, two looks later too."""
    flow = write_blocks(tmp_path / "unseen.yaml", {"nightly": NIGHTLY, "two": speaks_twice("two"), "spare": SPARE},
                        ["nightly.start -> two.after"])
    open_gate(flow)
    win.open_flow(flow)
    run_id = run_elsewhere(win, flow, "--trigger", "nightly")  # (the editor gets no turn meanwhile)
    win.validate_action.trigger()  # F7
    warned = validated(win)
    qtbot.wait(TWO_LOOKS)

    assert len(warned) == 1, messages(win)
    assert [text for text in said(win) if text in SAID] == ["two begins", "two ends"], messages(win)
    assert run_ends(win) == [(run_id, "success")]
    assert validated(win) == warned, messages(win)


# --- LG-8: the tab in front stays in front ----------------------------------------------------------------------------

@pytest.mark.invariant("LG-8")
@pytest.mark.parametrize("panel", ["preview", "history_panel"], ids=["data_preview", "run_history"])
def test_a_run_of_elsewhere_leaves_the_tab_you_look_at_in_front_from_start_to_end(win, qtbot, tmp_path, panel):
    """You look at Data preview, or at Run history, while the scheduler runs the flow: that tab is in front from the
    run's start to after its end, never the Log for a moment."""
    flow = nightly_flow(tmp_path / "front.yaml")
    win.open_flow(flow)
    looked_at = getattr(win, panel)
    win.bottom_tabs.setCurrentWidget(looked_at)
    changes = []
    win.bottom_tabs.currentChanged.connect(changes.append)
    with going(win, flow, "--trigger", "nightly") as proc:
        qtbot.waitUntil(lambda: bool(written(win, "two begins")), timeout=30_000)
        qtbot.wait(TWO_LOOKS)
        open_gate(flow)
        assert proc.wait(60) == 0
    qtbot.wait(TWO_LOOKS)

    assert win.bottom_tabs.currentWidget() is looked_at and changes == []


@pytest.mark.invariant("LG-8")
def test_opening_a_flow_that_ran_while_it_was_closed_leaves_the_tab_in_front(win, tmp_path):
    """The scheduler ran the flow while it was closed. You open it with Data preview in front: it stays there."""
    flow = nightly_flow(tmp_path / "closed.yaml")
    win.close_tab(win.open_flow(flow))
    open_gate(flow)
    run_elsewhere(win, flow, "--trigger", "nightly")
    win.bottom_tabs.setCurrentWidget(win.preview)

    win.open_flow(flow)

    assert win.bottom_tabs.currentWidget() is win.preview

