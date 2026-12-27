"""The Log's lines word for word, where the tests of the promises read them only as their runs compare: a run's first
and last lines (its number, when it started, its parameters, how it ended, in bold), whether the editor started the
run, a terminal did, or Run history opens it; a block's line about the tables it made, in its place among the lines of
the same millisecond or of an hour that comes twice; a run of elsewhere that wrote thousands of lines between two looks
of the editor; a Loop's tables; Clear log and Earlier runs too as far back as Run history; a run that cannot start and
a library's own line; the find bar, a link and the switch of the Log.
Through the real editor (the `win` fixture), real runs, and runs written to the run history as a run writes them."""

import datetime as dt

import pytest
import yaml

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.editor.dialogs import RunDialog  # noqa: E402
from taskloom.history import History  # noqa: E402
from tests.test_find_bar import open_find  # noqa: E402
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_lines import run_elsewhere, wait_runs  # noqa: E402
from tests.test_load_state import keep_last  # noqa: E402
from tests.test_log_in_context import (EARLIER, Line, all_blocks, button, choose_in_the_log, log_lines,  # noqa: E402
                                       messages, one_job, press, recorded, run_now, runs_shown, under)
from tests.test_log_runs_from_elsewhere import (going, nightly_flow, open_gate, run_ends, speaks_twice,  # noqa: E402
                                                written)
from tests.test_panels_in_context import runs_listed  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, NIGHTLY, eventually, gated, in_bold, printing,  # noqa: E402
                                             running_run, wait_without_the_editor, write_blocks)

# The job fails when its region is "none"; it says which region it does.
JOB = "print('region', params['region'])\nif params['region'] == 'none':\n    raise ValueError('no region')"
TALKS = 4_500  # the lines `talk` prints: more than the editor reads at one look (2,000)
WRITTEN_WITHIN = 300  # s: a run makes one synced commit per printed line (history.py:52), about 5 ms on Windows CI


def run_line(win, run_id: int, first: bool) -> Line:
    """The one first (or last) line of run `run_id` that the Log shows."""
    found = [line for line in log_lines(win) if line.run == run_id and (" started" in line.message) == first]
    assert len(found) == 1, f"run {run_id}: {len(found)} {'first' if first else 'last'} lines: {messages(win)}"
    return found[0]


def first_and_last(win, run_id: int, params: str) -> tuple[Line, Line]:
    """The run's first and last lines; the first says the run's number, the date and time it started (those the line
    shows) and its parameters, both are in bold."""
    first, last = run_line(win, run_id, True), run_line(win, run_id, False)
    assert first.message == f"run #{run_id} · {first.date} {first.time} started {params}", first
    for line in (first, last):
        assert in_bold(win, line.message), f"not in bold: {line.message!r}"
    return first, last


@pytest.mark.invariant("LG-2")
@pytest.mark.invariant("LG-3")
def test_a_runs_first_and_last_lines_say_its_number_start_parameters_and_end_in_bold_wherever_it_ran(
        win, qtbot, tmp_path, monkeypatch):
    """A flow with two parameters, month and region. You press Run now: the run's first line says "run #N · <the date
    and time it shows> started month=2026-11 region=north", at level INFO; its last says "run #N success", at level
    DONE; both in bold, about no block. A terminal runs it with region=none, and it fails: in the Log its first line
    has region=none, its last says "run #N failed" at level ERROR. Opened again from Run history, your run's two lines
    are as they were."""
    flow = write_blocks(tmp_path / "regions.yaml", {"manual": MANUAL, "job": {"type": "logic.python", "config": {
        "inputs": [], "outputs": [], "code": JOB}}}, ["manual.start -> job.after"])
    flow.write_text("params:\n  month: {type: text, value: '2026-11'}\n  region: {type: text, value: north}\n"
                    + flow.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(RunDialog, "exec", lambda dialog: True)  # (Run now asks the parameters: as they are)
    tab = win.open_flow(flow)

    yours = run_now(win, qtbot, tab)
    first, last = first_and_last(win, yours, "month=2026-11 region=north")
    assert (first.block, first.level, last.block, last.level, last.message) == (
        None, "INFO", None, "DONE", f"run #{yours} success")

    theirs = run_elsewhere(win, flow, "--param", "region=none")
    assert eventually(qtbot, lambda: (theirs, "failed") in run_ends(win), timeout=10_000), messages(win)
    first, last = first_and_last(win, theirs, "month=2026-11 region=none")
    assert (first.level, last.level, last.message) == ("INFO", "ERROR", f"run #{theirs} failed")

    double_click(win, yours)
    first, last = first_and_last(win, yours, "month=2026-11 region=north")
    assert (first.level, last.level, last.message) == ("INFO", "DONE", f"run #{yours} success")


def record(win, flow, events: list[tuple[str, dict]], run_id: int | None = None) -> int:
    """A run of `flow` as a run writes it to the run history: (time, event) one after another; its number. With
    `run_id`: what that run, started by this process, says next."""
    history = History(win.home.history_db)
    try:
        if run_id is None:
            run_id = history.start_run(flow.stem, str(flow.resolve()), {}, events[0][0], "manual")
        for ts, event in events:
            history({"run_id": run_id, "ts": ts, **event})
    finally:
        history.close()
    return run_id


@pytest.mark.invariant("LG-6")
def test_a_blocks_tables_line_follows_its_own_line_of_the_same_millisecond_before_the_next_blocks(win, tmp_path):
    """A run as the run history has it: `load` says "loading" and finishes, with a table, in the same millisecond, in
    which `talk` also says its first line. Opened from Run history, the Log shows "loading", then load's line with the
    table's file, then talk's two lines, each at level INFO."""
    flow = write_blocks(tmp_path / "same_ms.yaml",
                        {"manual": MANUAL, "load": printing("loading"), "talk": printing("talk")}, [])
    table = str(tmp_path / "rows.parquet")
    t = "2026-11-20T09:00:00.{:03d}".format
    run_id = record(win, flow, [
        (t(0), {"event": "block_started", "block": "load", "attempt": 1}),
        (t(5), {"event": "log", "block": "load", "level": "INFO", "message": "loading"}),
        (t(5), {"event": "block_finished", "block": "load", "status": "success", "attempts": 1,
                "tables": {"rows": table}}),
        (t(5), {"event": "log", "block": "talk", "level": "INFO", "message": "talk one"}),
        (t(9), {"event": "log", "block": "talk", "level": "INFO", "message": "talk two"}),
        (t(9), {"event": "run_finished", "status": "success"})])
    win.open_flow(flow)
    double_click(win, run_id)

    assert [(line.block, line.level, line.message) for line in log_lines(win) if line.block] == [
        ("load", "INFO", "loading"), ("load", "INFO", f"success · {table}"), ("talk", "INFO", "talk one"),
        ("talk", "INFO", "talk two")]


def tables_in_place(win, tmp_path, events: list[tuple]) -> list[tuple[str, str]]:
    """A run as the run history has it: `load`, then `keep`, start; then, one after another, a block says a line (time,
    block, message) or finishes with a table (time, block); the run ends. Opened from Run history: the blocks' lines in
    the Log (one with its table: "table")."""
    flow = write_blocks(tmp_path / "placed.yaml",
                        {"manual": MANUAL, "load": TABLE, "keep": TABLE, "talk": printing("talk")}, [])
    made = [block for _, block, *said in events if not said]
    run_id = record(win, flow, [
        *((events[0][0], {"event": "block_started", "block": block, "attempt": 1}) for block in ("load", "keep")
          if block in made),
        *((ts, {"event": "log", "block": block, "level": "INFO", "message": said[0]} if said else
           {"event": "block_finished", "block": block, "status": "success", "attempts": 1,
            "tables": {"rows": str(tmp_path / f"{block}.parquet")}}) for ts, block, *said in events),
        (events[-1][0], {"event": "run_finished", "status": "success"})])
    win.open_flow(flow)
    double_click(win, run_id)
    return [(line.block, "table" if line.message.endswith(".parquet") else line.message)
            for line in log_lines(win) if line.block]


@pytest.mark.invariant("LG-6")
def test_a_table_made_after_all_a_run_said_comes_last_also_after_two_lines_of_one_millisecond(win, tmp_path):
    """A run as the run history has it: `talk` says two lines in the same millisecond and a third later; then `load`
    finishes with a table. Opened from Run history, the Log shows talk's three lines, then load's line with its
    table."""
    t = "2026-11-20T09:00:00.{:03d}".format
    assert tables_in_place(win, tmp_path, [(t(1), "talk", "talk one"), (t(1), "talk", "talk two"),
                                           (t(5), "talk", "talk three"), (t(9), "load")]) == [
        ("talk", "talk one"), ("talk", "talk two"), ("talk", "talk three"), ("load", "table")]


@pytest.mark.invariant("LG-6")
def test_two_tables_made_between_two_lines_come_in_the_order_their_blocks_finished(win, tmp_path):
    """A run as the run history has it: `load` starts, then `keep`; `talk` says its first line, keep finishes with a
    table, then load does, then talk says its second line. Opened from Run history, the Log shows talk's first line,
    keep's line with its table, load's, then talk's second line."""
    t = "2026-11-20T09:00:00.{:03d}".format
    assert tables_in_place(win, tmp_path, [(t(1), "talk", "talk one"), (t(4), "keep"), (t(5), "load"),
                                           (t(9), "talk", "talk two")]) == [
        ("talk", "talk one"), ("keep", "table"), ("load", "table"), ("talk", "talk two")]


@pytest.mark.invariant("LG-6")
def test_a_table_made_in_the_millisecond_of_its_own_line_before_the_clocks_went_back_comes_between(win, tmp_path):
    """A run as the run history has it: `load` says "loading" and finishes with a table in the same millisecond, in the
    last second of summer time; the clocks go back an hour, and `talk` says its line. Opened from Run history, the Log
    shows "loading", load's line with its table, then talk's line."""
    assert tables_in_place(win, tmp_path, [("2026-10-25T02:59:59.995", "load", "loading"),
                                           ("2026-10-25T02:59:59.995", "load"),
                                           ("2026-10-25T02:00:00.010", "talk", "talk one")]) == [
        ("load", "loading"), ("load", "table"), ("talk", "talk one")]


@pytest.mark.invariant("LG-6")
def test_a_table_made_as_the_run_began_before_the_clocks_went_back_comes_before_what_it_said_after(win, tmp_path):
    """A run as the run history has it: it begins in the last second of summer time, and `load` finishes with a table
    in that same millisecond; the clocks go back an hour, and `talk` says its line. Opened from Run history, the Log
    shows load's line with its table, then talk's line."""
    assert tables_in_place(win, tmp_path, [("2026-10-25T02:59:59.995", "load"),
                                           ("2026-10-25T02:00:00.010", "talk", "talk one")]) == [
        ("load", "table"), ("talk", "talk one")]


@pytest.mark.invariant("LG-6")
def test_a_run_of_elsewhere_that_wrote_thousands_of_lines_between_two_looks_shows_them_in_order_with_its_table(
        win, qtbot, tmp_path):
    """A terminal runs the flow: the editor sees "two begins"; then, before it looks again, `load` makes a table, `talk`
    prints 4,500 lines and the run ends. The Log then shows, once each and in order: the run's first line, what `one`
    and `two` said, load's line with its table, talk's 4,500 lines, the run's last line."""
    talk = f"for i in range({TALKS}):\n    print(f'talk {{i:04d}}')"
    flow = write_blocks(tmp_path / "many.yaml", {
        "nightly": NIGHTLY, "one": printing("one speaks"),
        "two": speaks_twice("two"),
        "load": {"type": "logic.python", "config": {"inputs": [], "outputs": ["rows"],
                                                    "code": "import polars as pl\nrows = pl.DataFrame({'n': [1]})"}},
        "talk": {"type": "logic.python", "config": {"inputs": [], "outputs": [], "code": talk}},
    }, ["nightly.start -> one.after", "one.done -> two.after", "two.done -> load.after", "load.done -> talk.after"])
    win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        assert eventually(qtbot, lambda: "two begins" in messages(win), timeout=20_000), messages(win)
        run_id = running_run(win, flow)
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None, timeout=WRITTEN_WITHIN)

    assert eventually(qtbot, lambda: (run_id, "success") in run_ends(win), timeout=20_000), messages(win)
    lines = [line for line in log_lines(win) if line.block or line.run == run_id]
    blocks = [line.block for line in lines]
    assert blocks == [None, "one", "two", "two", "load", *["talk"] * TALKS, None], [
        (b, blocks.count(b)) for b in dict.fromkeys(blocks)]
    assert lines[0].message.endswith("started") and lines[-1].message == f"run #{run_id} success"
    assert lines[4].message.startswith("success") and lines[4].message.endswith(".parquet"), lines[4]
    assert [line.message for line in lines[5:-1]] == [f"talk {i:04d}" for i in range(TALKS)]


@pytest.mark.invariant("LG-6")
def test_a_table_made_after_more_lines_than_one_look_reads_comes_after_the_last_of_them(win, qtbot, tmp_path):
    """A terminal runs the flow: the editor sees "two begins"; then, before it looks again, `two` prints 4,500 lines
    (more than the editor reads at one look), `load` makes a table, `last` says "last speaks" and the run ends. The Log
    shows load's line with its table after all 4,500 lines and before "last speaks", as the run wrote them."""
    talk = f"for i in range({TALKS}):\n    print(f'talk {{i:04d}}')"
    flow = write_blocks(tmp_path / "after_many.yaml", {
        "nightly": NIGHTLY, "two": speaks_twice("two", talk),
        "load": {"type": "logic.python", "config": {"inputs": [], "outputs": ["rows"],
                                                    "code": "import polars as pl\nrows = pl.DataFrame({'n': [1]})"}},
        "last": printing("last speaks"),
    }, ["nightly.start -> two.after", "two.done -> load.after", "load.done -> last.after"])
    win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        assert eventually(qtbot, lambda: "two begins" in messages(win), timeout=20_000), messages(win)
        run_id = running_run(win, flow)
        open_gate(flow)
        wait_without_the_editor(lambda: proc.poll() is not None, timeout=WRITTEN_WITHIN)

    assert eventually(qtbot, lambda: (run_id, "success") in run_ends(win), timeout=20_000), messages(win)
    lines = [line for line in log_lines(win) if line.block or line.run == run_id]
    blocks = [line.block for line in lines]
    assert blocks == [None, "two", "two", *["two"] * TALKS, "load", "last", None], [
        (place, b) for place, b in enumerate(blocks) if b != "two"]
    assert [line.message for line in lines[3:-3]] == [f"talk {i:04d}" for i in range(TALKS)]
    assert lines[-3].message.startswith("success") and lines[-3].message.endswith(".parquet"), lines[-3]
    assert lines[-2].message == "last speaks"


# --- a run opened from Run history, a Loop's tables, Clear log -------------------------------------------------------

TABLE = {"type": "logic.python", "config": {"inputs": [], "outputs": ["rows"],
                                            "code": "import polars as pl\nrows = pl.DataFrame({'n': [1]})"}}


@pytest.mark.invariant("LG-4")
def test_a_run_opened_from_run_history_while_a_run_goes_here_gets_none_of_its_lines(win, qtbot, tmp_path):
    """You ran the flow, whose block `load` makes a table, and run it again; while that run waits, you double-click the
    first run in Run history. The second run makes its table and ends: the Log still shows the first run as it was,
    with its own table's line and end, and no line of the second."""
    flow = write_blocks(tmp_path / "opened.yaml", {"manual": MANUAL, "hold": gated("go.txt"), "load": TABLE},
                        ["manual.start -> hold.after", "hold.done -> load.after"])
    tab = win.open_flow(flow)
    (tmp_path / "go.txt").write_text("")
    first = run_now(win, qtbot, tab)
    (tmp_path / "go.txt").unlink()
    win.run_action.trigger()
    qtbot.waitUntil(lambda: len(tab.runs) == 2 and tab.runs[-1].run_id is not None, timeout=30_000)
    # (listed before the double-click: the editor lists a new run at its next look, every 2 s, and the rows move down)
    qtbot.waitUntil(lambda: tab.runs[-1].run_id in runs_listed(win), timeout=10_000)

    double_click(win, first)
    shown = log_lines(win)
    assert run_ends(win) == [(first, "success")] and [line.block for line in shown if line.block] == ["load"], shown
    (tmp_path / "go.txt").write_text("")
    wait_runs(qtbot, tab, 2)
    assert log_lines(win) == shown


LOOPED = {  # a Loop over a and b, one at a time: make makes a table, then hold waits for the item's file
    "manual": MANUAL,
    "names": {"type": "logic.python", "config": {"inputs": [], "code": "output = ['a', 'b']"}},
    "each": {"type": "logic.loop", "config": {"at_the_same_time": 1}},
    "make": {"type": "logic.python", "inside": "each",
             "config": {"inputs": ["item"], "code": "output = pl.DataFrame({'who': [item]})"}},
    "hold": {"type": "logic.python", "inside": "each", "config": {"inputs": ["item", "made"], "code": (
        "import os, time\nprint(item, 'holds')\nwhile not os.path.exists(f'{item}.txt'):\n    time.sleep(0.05)\n"
        "output = item")}}}
LOOP_EDGES = ["manual.start -> names.after", "names.output -> each.items", "each.item -> make.item",
              "each.item -> hold.item", "make.output -> hold.made", "hold.output -> each.result"]


def last_run(win) -> tuple[int | None, list[Line]]:
    """The last run whose start the Log shows, and the lines from there on."""
    lines = log_lines(win)
    start = max((n for n, line in enumerate(lines) if line.run and " started" in line.message), default=None)
    return (None, []) if start is None else (lines[start].run, lines[start:])


def made(win) -> list[str]:
    """The lines of `make` that the Log shows of the last run it shows."""
    return [line.message for line in last_run(win)[1] if line.block == "make"]


@pytest.mark.invariant("LG-6")
def test_a_block_inside_a_loop_says_its_tables_once_over_its_items_whether_it_ran_here_or_elsewhere(
        win, qtbot, tmp_path):
    """A Loop over a and b, one at a time: in each, `make` makes a table, then `hold` waits for the item's file. Run
    here, the Log has one line of make: how its items ended (✓ 2) and the last one's table. Run from a terminal: while
    hold waits for a's file, after make made a's table, the Log has no line of make; at the end, that same one line."""
    flow = write_blocks(tmp_path / "loop.yaml", LOOPED, LOOP_EDGES)
    tab = win.open_flow(flow)
    for item in "ab":
        open_gate(flow, item)
    first = run_now(win, qtbot, tab)
    (here,) = made(win)
    assert here.startswith("✓ 2 · the last, ") and here.endswith(".parquet"), here

    for item in "ab":
        (tmp_path / f"{item}.txt").unlink()
    with going(win, flow, gates=("a", "b")) as proc:
        assert eventually(qtbot, lambda: last_run(win)[0] not in (None, first) and any(
            line.message.endswith("a holds") for line in last_run(win)[1]), timeout=30_000), messages(win)
        assert made(win) == []
        open_gate(flow, "a")
        open_gate(flow, "b")
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: len(run_ends(win)) == 1), messages(win)
    (there,) = made(win)
    assert there.startswith("✓ 2 · the last, ") and there.endswith(".parquet"), there


@pytest.mark.invariant("LG-5")
def test_earlier_runs_too_leaves_out_what_a_run_said_before_clear_log(win, qtbot, tmp_path):
    """A run says "job begins" and waits; you choose Clear log, and it says "job ends" and ends. You run the flow again,
    then press Earlier runs too: of the first run the Log has "job ends" and its end, not its start nor "job begins";
    the second run is whole below them."""
    flow = write_blocks(tmp_path / "cleared.yaml", {"manual": MANUAL, "job": speaks_twice("job")},
                        ["manual.start -> job.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: "job begins" in messages(win), timeout=30_000), messages(win)
    choose_in_the_log(win, qtbot, "Clear log")
    open_gate(flow, "job")
    first = wait_runs(qtbot, tab, 1)
    second = run_now(win, qtbot, tab)

    press(win, EARLIER)
    assert runs_shown(win) == [second], messages(win)
    assert messages(win)[:2] == ["job ends", f"run #{first} success"]
    assert messages(win)[3:] == ["job begins", "job ends", f"run #{second} success"]


@pytest.mark.invariant("LG-5")
def test_earlier_runs_too_leaves_out_a_tables_line_said_before_clear_log(win, qtbot, tmp_path):
    """A run's block `load` makes a table, then `job` says "job begins" and waits; you choose Clear log, and job says
    "job ends" and the run ends. You run the flow again, then press Earlier runs too: of the first run the Log has "job
    ends" and its end, not load's line with its table."""
    flow = write_blocks(tmp_path / "cleared_table.yaml", {"manual": MANUAL, "load": TABLE, "job": speaks_twice("job")},
                        ["manual.start -> load.after", "load.done -> job.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: "job begins" in messages(win), timeout=30_000), messages(win)
    choose_in_the_log(win, qtbot, "Clear log")
    open_gate(flow, "job")
    first = wait_runs(qtbot, tab, 1)
    second = run_now(win, qtbot, tab)

    press(win, EARLIER)
    assert runs_shown(win) == [second], messages(win)
    assert messages(win)[:2] == ["job ends", f"run #{first} success"], messages(win)


# --- Earlier runs too: as far back as Run history, a run not yet followed, a Log full to its last character ---------

@pytest.mark.invariant("LG-4")
def test_earlier_runs_too_shows_every_run_of_a_flow_that_ran_more_than_200_times(win, tmp_path):
    """The flow ran 201 times, an hour apart, before you opened it. Earlier runs too shows all 201, the oldest first."""
    flow = one_job(tmp_path / "often.yaml")
    history = History(win.home.history_db)
    try:
        ids = []
        for n in range(201):
            ts = (dt.datetime(2026, 1, 1, 7) + dt.timedelta(hours=n)).isoformat(timespec="milliseconds")
            ids.append(history.start_run(flow.stem, str(flow.resolve()), {}, ts, "manual"))
            history({"event": "log", "run_id": ids[-1], "ts": ts, "block": "job", "level": "INFO", "message": f"{n}"})
            history({"event": "run_finished", "run_id": ids[-1], "ts": ts, "status": "success"})
    finally:
        history.close()
    win.open_flow(flow)

    press(win, EARLIER)
    assert runs_shown(win) == ids


@pytest.mark.invariant("LG-4")
def test_earlier_runs_too_pressed_before_the_editor_saw_a_run_begin_elsewhere_shows_what_it_said_so_far(
        win, qtbot, tmp_path):
    """The flow ran yesterday. A terminal starts it again and it says "two begins"; before the editor looks at Run
    history again, you press Earlier runs too: the Log shows at once what the new run has said so far. When the run
    has ended, every line of both runs is there once."""
    flow = nightly_flow(tmp_path / "early.yaml")
    recorded(win, flow, [("2026-11-01T07:00:00.000", "yesterday")], block="one")
    win.open_flow(flow)
    with going(win, flow, "--trigger", "nightly") as proc:
        wait_without_the_editor(lambda: written(win, "two begins"))
        QTest.mouseClick(button(win, EARLIER), Qt.LeftButton)
        assert "two begins" in messages(win)
        open_gate(flow)
        assert proc.wait(60) == 0
    assert eventually(qtbot, lambda: len(run_ends(win)) == 2), messages(win)
    assert [m for m in messages(win) if not m.startswith("run #")] == ["yesterday", "one speaks", "two begins",
                                                                       "two ends"]


PAGES = 10  # the big messages of the run before the latest


@pytest.mark.invariant("LG-4")
def test_runs_that_fill_the_log_to_its_last_character_are_whole_under_the_line_that_says_where_the_others_are(
        win, qtbot, tmp_path):
    """The flow's latest run and the one before it said, with their first and last lines, exactly 50,000,000
    characters: all the Log holds. The run before them started at 07:00 and spoke at 08:00. Earlier runs too shows the
    two runs whole and above them, at level INFO and the date and time the oldest run started, "The Log is full (50
    million characters); run #<the oldest> and the runs before it are in Run history: double-click one there to read
    it here.\""""
    flow = one_job(tmp_path / "full.yaml")
    history = History(win.home.history_db)

    def say(run_id: int, ts: str, message: str):
        history({"event": "log", "run_id": run_id, "ts": ts, "block": "job", "level": "INFO", "message": message})

    try:
        oldest, before, latest = (history.start_run(flow.stem, str(flow.resolve()), {}, f"2026-11-0{day}T07:00:00.000",
                                                    "manual") for day in (1, 2, 3))
        say(oldest, "2026-11-01T08:00:00.000", "the oldest speaks")
        say(latest, "2026-11-03T07:00:00.000", "day 3")
        heads = [(f"run #{run} · 2026-11-0{day} 07:00:00 started", f"run #{run} success")
                 for run, day in ((before, 2), (latest, 3))]
        left = 50_000_000 - sum(len(head) for pair in heads for head in pair) - len("day 3")
        for n in range(PAGES):
            page = f"page {n} ".ljust(left // PAGES if n < PAGES - 1 else left - left // PAGES * (PAGES - 1), "p")
            say(before, f"2026-11-02T07:00:{n:02d}.000", page)
        for run, day in ((oldest, 1), (before, 2), (latest, 3)):
            history({"event": "run_finished", "run_id": run, "ts": f"2026-11-0{day}T08:00:00.000", "status": "success"})
    finally:
        history.close()
    win.open_flow(flow)

    press(win, EARLIER)
    qtbot.waitUntil(lambda: any("Run history" in m for m in messages(win)), timeout=30_000)
    assert log_lines(win)[0] == Line("2026-11-01", "07:00:00", None, "INFO", (
        f"The Log is full (50 million characters); run #{oldest} and the runs before it are in Run history: "
        "double-click one there to read it here."))
    assert [line.message for line in log_lines(win) if line.run] == [head for pair in heads for head in pair]
    assert [m.split()[1] for m in messages(win) if m.startswith("page ")] == [str(n) for n in range(PAGES)]


# --- the find bar and the Log's text as earlier runs come above ----------------------------------------------------

@pytest.mark.invariant("LG-4")
def test_the_find_bar_stays_on_its_match_when_earlier_runs_that_also_match_come_above(win, qtbot, tmp_path):
    """You look for "match" in the Log of the latest run, which says it three times: the find bar is on the first of
    them, 1/3. You press Earlier runs too; the run before, which said it twice, comes above: the find bar is on the same
    line, now 3/5."""
    flow = one_job(tmp_path / "found.yaml")
    recorded(win, flow, [(f"2026-11-01T07:00:0{n}.000", f"match old {n}") for n in (1, 2)])
    recorded(win, flow, [(f"2026-11-02T07:00:0{n}.000", f"match new {n}") for n in (1, 2, 3)])
    win.open_flow(flow)
    bar = open_find(win, qtbot, win.log.text)
    bar.type("match")
    assert (bar.current(), bar.total()) == (0, 3)

    press(win, EARLIER)
    qtbot.waitUntil(lambda: bar.total() == 5)
    qtbot.wait(200)  # (the find bar counts again)
    assert (bar.current(), bar.total()) == (2, 5)



@pytest.mark.invariant("LG-4")
def test_earlier_runs_too_reads_on_while_fewer_than_twenty_thousand_lines_wait_above_the_view(win, qtbot, tmp_path):
    """The run before the latest said 19,997 lines: with its first and last, 19,999 lines of the Log. You press Earlier
    runs too and leave the Log at its end: as fewer than 20,000 lines wait above it, the Log also reads the run before
    that one, without your scrolling up."""
    flow = one_job(tmp_path / "ahead.yaml")
    start = dt.datetime(2026, 11, 2, 7)
    runs = [recorded(win, flow, [("2026-11-01T07:00:00.000", "the oldest line")]),
            recorded(win, flow, [((start + dt.timedelta(milliseconds=n)).isoformat(timespec="milliseconds"),
                                  f"line {n:05d}") for n in range(19_997)]),
            recorded(win, flow, [("2026-11-03T07:00:00.000", "day 3")])]
    win.open_flow(flow)
    press(win, EARLIER)

    qtbot.waitUntil(lambda: "line 00000" in win.log.text.toPlainText(), timeout=60_000)
    assert eventually(qtbot, lambda: runs_shown(win) == runs, timeout=10_000), runs_shown(win)
    assert win.log.text.verticalScrollBar().value() > 0

def markdown_runs(win, flow) -> list[int]:
    """A run in which `other` said a line and `job` last wrote Markdown; then one in which job said a line."""
    return [record(win, flow, [
        ("2026-11-01T07:00:00.000", {"event": "log", "block": "other", "level": "INFO", "message": "other speaks"}),
        ("2026-11-01T07:00:01.000", {"event": "log", "block": "job", "level": "INFO", "message": "**all** done",
                                     "show": "markdown"}),
        ("2026-11-01T07:00:02.000", {"event": "run_finished", "status": "success"})]),
        record(win, flow, [
            ("2026-11-02T07:00:00.000", {"event": "log", "block": "job", "level": "INFO", "message": "day 2"}),
            ("2026-11-02T07:00:01.000", {"event": "run_finished", "status": "success"})])]


@pytest.mark.invariant("LG-1")
@pytest.mark.invariant("LG-4")
def test_earlier_lines_written_above_leave_no_empty_line_under_a_block_after_markdown_or_alone(win, qtbot, tmp_path):
    """The run before the latest ended with Markdown of `job`; `other` spoke only in it. With Earlier runs too, under
    job the Markdown is right above the latest run's line, under other its one line is all the Log holds: no empty line
    anywhere."""
    flow = write_blocks(tmp_path / "drawn.yaml", {"manual": MANUAL, "job": printing("x"), "other": printing("y")},
                        ["manual.start -> job.after", "manual.start -> other.after"])
    markdown_runs(win, flow)
    tab = win.open_flow(flow)
    press(win, EARLIER)

    assert [line.message for line in under(win, qtbot, tab, "job")] == ["\nall done", "day 2"]
    assert "" not in win.log.text.toPlainText().split("\n")
    assert [line.message for line in under(win, qtbot, tab, "other")] == ["other speaks"]
    assert "" not in win.log.text.toPlainText().split("\n")


# --- lines about blocks: a run that cannot start, a library's own line ----------------------------------------------

@pytest.mark.invariant("LG-1")
def test_a_run_that_stops_for_a_value_not_stored_says_why_under_the_block_that_needs_it(win, qtbot, tmp_path):
    """The block `call` uses the password of the card BOX, which the credentials list has; no value of it is stored.
    You press Run now: the run stops before its first block, and the Log says why under call and under All blocks,
    not under `load`."""
    (win.home.root / "credentials.yaml").write_text(yaml.safe_dump({"cards": {"BOX": {"rows": {"password": None}}}}),
                                                    encoding="utf-8")
    flow = write_blocks(tmp_path / "needs.yaml", {"manual": MANUAL, "load": printing("load speaks"), "call": {
        "type": "logic.python", "config": {"inputs": [], "outputs": [], "code": 'print(len(secret("BOX.password")))'}}},
        ["manual.start -> load.after", "load.done -> call.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    qtbot.waitUntil(lambda: len(tab.runs) == 1 and not tab.running, timeout=60_000)

    errors = [line for line in all_blocks(win) if line.level == "ERROR"]
    assert errors and all(line.message.startswith("error: call: ") for line in errors), errors
    assert under(win, qtbot, tab, "call") == errors
    assert under(win, qtbot, tab, "load") == []


@pytest.mark.invariant("LG-2")
def test_a_line_a_library_prints_by_itself_is_under_all_blocks_only_whatever_its_words(win, qtbot, tmp_path):
    """The block `load` uses a library that prints "load: 3 rows read" by itself, past what the block says. You press
    Run now: the Log shows that line under All blocks, about no block; under load it is not."""
    flow = write_blocks(tmp_path / "library.yaml", {"manual": MANUAL, "load": {"type": "logic.python", "config": {
        "inputs": [], "outputs": [], "code": "import os\nos.write(1, b'load: 3 rows read\\n')"}}},
        ["manual.start -> load.after"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)

    (line,) = [line for line in all_blocks(win) if line.message == "load: 3 rows read"]
    assert line.block is None
    assert "load: 3 rows read" not in [line.message for line in under(win, qtbot, tab, "load")]


# --- runs of elsewhere: one forgotten, one that ends while another goes, a table between two looks' last lines ------

@pytest.mark.invariant("LG-4")
def test_a_run_of_elsewhere_forgotten_before_the_editor_saw_it_end_leaves_the_log_to_the_run_after_it(
        win, qtbot, tmp_path):
    """The flow keeps its last run only. A terminal runs it and the Log follows it. Before the editor looks again, that
    run ends and another one runs from start to end, which forgets the first. The Log then shows the second run."""
    flow = keep_last(write_blocks(tmp_path / "forgets.yaml", {"manual": MANUAL, "job": speaks_twice("job")},
                                  ["manual.start -> job.after"]), 1)
    win.open_flow(flow)
    with going(win, flow, gates=("job",)) as proc:
        assert eventually(qtbot, lambda: "job begins" in messages(win), timeout=30_000), messages(win)
        open_gate(flow, "job")
        wait_without_the_editor(lambda: proc.poll() is not None)
        second = run_elsewhere(win, flow)

    assert eventually(qtbot, lambda: run_ends(win) == [(second, "success")], timeout=20_000), messages(win)
    assert runs_shown(win) == [second] and messages(win)[1:3] == ["job begins", "job ends"]


@pytest.mark.invariant("LG-4")
def test_a_run_of_elsewhere_that_ends_while_another_goes_takes_its_tables_line_with_it(win, qtbot, tmp_path):
    """The flow may run alongside itself; its block waits for its person's file, then makes a table. Two terminals run
    it for ana and for ben at once. Ana's run makes its table and ends while ben's goes: the Log then shows ben's run
    only, without the line about ana's table."""
    code = ("import os, time\nwho = params['who']\nprint(who, 'begins')\n"
            "while not os.path.exists(f'{who}.txt'):\n    time.sleep(0.05)\nrows = pl.DataFrame({'who': [who]})\n")
    flow = write_blocks(tmp_path / "alongside.yaml", {"manual": MANUAL, "greet": {
        "type": "logic.python", "config": {"inputs": [], "outputs": ["rows"], "code": code}}},
        ["manual.start -> greet.after"])
    flow.write_text("overlap: allow\nparams:\n  who: {type: text, value: nobody}\n" + flow.read_text(encoding="utf-8"),
                    encoding="utf-8")
    win.open_flow(flow)

    def said() -> list[str]:
        return sorted(line.message for line in log_lines(win) if line.block)

    with going(win, flow, "--param", "who=ana", gates=("ana", "ben")) as ana:
        wait_without_the_editor(lambda: written(win, "ana begins"))
        with going(win, flow, "--param", "who=ben", gates=("ana", "ben")) as ben:
            assert eventually(qtbot, lambda: said() == ["ana begins", "ben begins"], timeout=20_000), messages(win)
            open_gate(flow, "ana")
            assert ana.wait(60) == 0
            assert eventually(qtbot, lambda: said() == ["ben begins"], timeout=20_000), messages(win)
            open_gate(flow, "ben")
            assert ben.wait(60) == 0


@pytest.mark.invariant("LG-6")
def test_a_table_made_between_the_last_two_lines_of_a_look_comes_between_them(win, qtbot, tmp_path):
    """A run of elsewhere (written here as a run writes the run history) said its first line, which the Log shows.
    Before the editor looks again, `talk` says 2,500 lines more, 2 ms apart, and `load` makes a table between the
    1,999th and the 2,000th of them: the last two lines the editor's next look reads. When the run has ended, the Log
    shows load's line between those two, and every line once."""
    flow = write_blocks(tmp_path / "between.yaml", {"manual": MANUAL, "talk": printing("talk"), "load": TABLE}, [])
    table = str(tmp_path / "rows.parquet")

    def at(ms: int) -> str:
        return (dt.datetime(2026, 11, 20, 9) + dt.timedelta(milliseconds=ms)).isoformat(timespec="milliseconds")

    def talk(n: int) -> tuple[str, dict]:
        return at(2 * n), {"event": "log", "block": "talk", "level": "INFO", "message": f"talk {n:04d}"}

    run_id = record(win, flow, [talk(0), (at(1), {"event": "block_started", "block": "load", "attempt": 1})])
    win.open_flow(flow)
    assert eventually(qtbot, lambda: "talk 0000" in messages(win), timeout=20_000), messages(win)
    record(win, flow, [*map(talk, range(1, 2000)), (at(2 * 1999 + 1), {
        "event": "block_finished", "block": "load", "status": "success", "attempts": 1, "tables": {"rows": table}}),
        *map(talk, range(2000, 2501)), (at(2 * 2501), {"event": "run_finished", "status": "success"})], run_id)

    assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")], timeout=20_000), messages(win)
    assert [line.message for line in log_lines(win) if line.block] == [
        *(f"talk {n:04d}" for n in range(2000)), f"success · {table}", *(f"talk {n:04d}" for n in range(2000, 2501))]


@pytest.mark.invariant("LG-6")
def test_a_table_made_before_the_clocks_went_back_in_a_run_of_an_hour_comes_before_what_it_said_after(
        win, qtbot, tmp_path):
    """A run of elsewhere (written here as a run writes the run history) began just after two in the night summer time
    ends and goes on: `talk` says "one" a second before three, which the Log shows. Then `load` makes a table, the
    clocks go back an hour, and talk says "two" at one second past two, later by the clock than the run began. When the
    run has ended, the Log shows "one", load's line with its table, then "two"."""
    flow = write_blocks(tmp_path / "hour.yaml", {"manual": MANUAL, "talk": printing("talk"), "load": TABLE}, [])
    table = str(tmp_path / "rows.parquet")
    t = "2026-10-25T{}".format
    run_id = record(win, flow, [
        (t("02:00:00.500"), {"event": "block_started", "block": "load", "attempt": 1}),
        (t("02:59:59.000"), {"event": "log", "block": "talk", "level": "INFO", "message": "one"})])
    win.open_flow(flow)
    assert eventually(qtbot, lambda: "one" in messages(win), timeout=20_000), messages(win)
    record(win, flow, [
        (t("02:59:59.500"), {"event": "block_finished", "block": "load", "status": "success", "attempts": 1,
                             "tables": {"rows": table}}),
        (t("02:00:01.000"), {"event": "log", "block": "talk", "level": "INFO", "message": "two"}),
        (t("02:00:02.000"), {"event": "run_finished", "status": "success"})], run_id)

    assert eventually(qtbot, lambda: run_ends(win) == [(run_id, "success")], timeout=20_000), messages(win)
    assert [line.message for line in log_lines(win) if line.block] == ["one", f"success · {table}", "two"]


@pytest.mark.invariant("LG-1")
def test_a_link_far_down_the_log_is_copied_by_right_clicking_it(win, qtbot, tmp_path):
    """A run said 300 lines, then Markdown with a link to its report. You open it from Run history, scroll the Log to
    its end and right-click the link: the menu offers Copy Link Location, which puts the link's address on the
    clipboard."""
    flow = write_blocks(tmp_path / "linked.yaml", {"manual": MANUAL, "job": printing("x")}, [])
    run_id = record(win, flow, [
        *((f"2026-11-20T09:00:00.{n:03d}", {"event": "log", "block": "job", "level": "INFO", "message": f"line {n}"})
          for n in range(300)),
        ("2026-11-20T09:00:01.000", {"event": "log", "block": "job", "level": "INFO",
                                     "message": "[the report](https://example.com/report)", "show": "markdown"}),
        ("2026-11-20T09:00:02.000", {"event": "run_finished", "status": "success"})])
    win.open_flow(flow)
    double_click(win, run_id)
    qtbot.waitExposed(win)
    view, chosen = win.log.text, []
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    assert view.verticalScrollBar().value() > 0
    link = QTextCursor(view.document())
    link.setPosition(view.document().find("the report").selectionStart() + 4)
    at = view.cursorRect(link).center()
    QApplication.clipboard().setText("")

    def choose():
        popup = QApplication.activePopupWidget()
        if popup is None or chosen:
            return
        chosen.extend(a for a in popup.actions() if a.text().replace("&", "") == "Copy Link Location")
        if chosen:
            QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(chosen[0]).center())
        if popup.isVisible():
            popup.close()
        chosen.append(None)

    timer = QTimer(interval=20)
    timer.timeout.connect(choose)
    timer.start()
    right_click = QContextMenuEvent(QContextMenuEvent.Mouse, at, view.viewport().mapToGlobal(at))
    QApplication.sendEvent(view.viewport(), right_click)
    qtbot.waitUntil(lambda: bool(chosen), timeout=10_000)
    timer.stop()
    assert QApplication.clipboard().text() == "https://example.com/report"


@pytest.mark.invariant("CX-4")
def test_when_the_last_flow_is_closed_the_logs_switch_is_as_in_a_new_window(win, qtbot, tmp_path):
    """You open a flow, switch the Log to Earlier runs too and close the flow: the Log's switch between Latest run and
    Earlier runs too is again as in the new window, before any flow was opened."""
    def switch() -> list[tuple]:
        return [(b.text(), b.isVisible(), b.isEnabled(), b.isChecked()) for b in (win.log.latest, win.log.earlier)]

    new = switch()
    assert all(shown for _, shown, *_ in new)
    tab = win.open_flow(write_blocks(tmp_path / "closed.yaml", {"manual": MANUAL, "job": printing("x")}, []))
    press(win, EARLIER)
    assert win.log.earlier.isChecked()
    win.close_tab(tab)
    QApplication.processEvents()
    assert switch() == new
