"""The Log's lines word for word, where the tests of the promises read them only as their runs compare: a run's first
and last lines (its number, when it started, its parameters, how it ended, in bold), whether the editor started the
run, a terminal did, or Run history opens it; a block's line about the tables it made, in its place among the lines of
the same millisecond; and a run of elsewhere that wrote thousands of lines between two looks of the editor.
Through the real editor (the `win` fixture), real runs, and runs written to the run history as a run writes them."""

import pytest

pytest.importorskip("PySide6")

from taskloom.editor.dialogs import RunDialog  # noqa: E402
from taskloom.history import History  # noqa: E402
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_lines import run_elsewhere  # noqa: E402
from tests.test_log_in_context import Line, log_lines, messages, run_now  # noqa: E402
from tests.test_log_runs_from_elsewhere import going, open_gate, run_ends, speaks_twice  # noqa: E402
from tests.test_paths_editor_running import (MANUAL, NIGHTLY, eventually, in_bold, printing,  # noqa: E402
                                             running_run, wait_without_the_editor, write_blocks)

# The job fails when its region is "none"; it says which region it does.
JOB = "print('region', params['region'])\nif params['region'] == 'none':\n    raise ValueError('no region')"
TALKS = 4_500  # the lines `talk` prints: more than the editor reads at one look (2,000)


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


def record(win, flow, events: list[tuple[str, dict]]) -> int:
    """A run of `flow` as a run writes it to the run history: (time, event) one after another; its number."""
    history = History(win.home.history_db)
    try:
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
        wait_without_the_editor(lambda: proc.poll() is not None)

    assert eventually(qtbot, lambda: (run_id, "success") in run_ends(win), timeout=20_000), messages(win)
    lines = [line for line in log_lines(win) if line.block or line.run == run_id]
    blocks = [line.block for line in lines]
    assert blocks == [None, "one", "two", "two", "load", *["talk"] * TALKS, None], [
        (b, blocks.count(b)) for b in dict.fromkeys(blocks)]
    assert lines[0].message.endswith("started") and lines[-1].message == f"run #{run_id} success"
    assert lines[4].message.startswith("success") and lines[4].message.endswith(".parquet"), lines[4]
    assert [line.message for line in lines[5:-1]] == [f"talk {i:04d}" for i in range(TALKS)]
