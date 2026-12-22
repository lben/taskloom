"""What Run history and a block's Results of this block… list of the runs a block took part in, word for word, and as
far back as the flow's own list goes. Through the real editor (the `win` fixture) and runs written to the run history
as a run writes them."""

import datetime as dt
import json

import polars as pl
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.history import History  # noqa: E402
from tests.test_history_selection import show_history  # noqa: E402
from tests.test_lines import in_block_results, results_table  # noqa: E402
from tests.test_log_in_context import messages, one_job, run_now, under  # noqa: E402
from tests.test_loop_container import at_the_same_time  # noqa: E402
from tests.test_new_blocks import delete, flow_of, ran, shows, with_run  # noqa: E402
from tests.test_panels_in_context import canvas_texts  # noqa: E402
from tests.test_panels_in_context_mutants_log import record  # noqa: E402
from tests.test_paths_editor_editing import clean, menu  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually, printing, write_blocks  # noqa: E402

RUNS = 201  # one more than Run history lists of a flow


def listed(table) -> list[list[str]]:
    return [[table.item(r, c).text() for c in range(table.columnCount())] for r in range(table.rowCount())]


@pytest.mark.invariant("CX-2")
def test_a_blocks_runs_and_results_reach_as_far_back_as_the_flows_runs_and_say_who_started_each(
        win, qtbot, tmp_path, monkeypatch):
    """201 runs of a flow, its block `job` in each, started by its Manual start. Run history lists as many of them
    with `job` selected as with no block selected, the same runs; so does Results of this block…, whose rows say each
    run's number, when it started, "manual" and how the block ended, with what it gave."""
    flow = one_job(tmp_path / "often.yaml")
    t = "2026-11-20T09:{:02d}:{:02d}.000".format
    for n in range(RUNS):
        record(win, flow, [(t(n // 60, n % 60), {"event": "block_started", "block": "job", "attempt": 1}),
                           (t(n // 60, n % 60), {"event": "block_finished", "block": "job", "status": "success",
                                                 "attempts": 1, "summary": f"gave {n}"}),
                           (t(n // 60, n % 60), {"event": "run_finished", "status": "success"})])
    tab = win.open_flow(flow)
    show_history(win)
    table = win.history_panel.table
    flows = [row[0] for row in listed(table)]
    assert len(flows) < RUNS

    under(win, qtbot, tab, "job")
    show_history(win)
    assert [row[0] for row in listed(table)] == flows

    rows = in_block_results(win, tab, "job", monkeypatch, lambda dialog: listed(results_table(dialog)))
    assert [row[0] for row in rows] == flows
    assert rows[0] == [flows[0], "2026-11-20 09:03:20", "manual", "success", f"gave {RUNS - 1}"]


@pytest.mark.invariant("CX-1")
def test_the_newest_run_opened_shows_on_each_block_and_in_data_preview_what_it_left(win, qtbot, tmp_path):
    """The last run of a flow is in the run history: `job` gave a table of 2 rows on its second try, at 09:00:05, and
    `check`, inside a Loop, ended 4 items well and 1 not. You open the flow and that run from Run history: under `job`
    it says it gave 2 rows, retried once, and hovering it says the results are from 2026-11-20 09:00:05; under
    `check`, "✓ 4 ✕ 1"; with `job` selected, Data preview shows its table."""
    flow = write_blocks(tmp_path / "shown.yaml", {
        "manual": {**MANUAL, "ui": {"x": 0, "y": 0}},
        "job": {"type": "logic.python", "config": {"inputs": [], "code": "output = [1, 2]"}, "ui": {"x": 300, "y": 0}},
        "box": {"type": "logic.loop", "ui": {"x": 600, "y": 0}},
        "check": {"type": "logic.python", "config": {"code": "output = input"}, "inside": "box",
                  "ui": {"x": 660, "y": 120}}},
        ["manual.start -> job.after", "job.output -> box.items", "box.item -> check.input"])
    table = tmp_path / "table.parquet"
    pl.DataFrame({"city": ["Lyon", "Porto"]}).write_parquet(table)
    t = "2026-11-20T09:00:0{}.000".format
    run = record(win, flow, [
        (t(1), {"event": "block_started", "block": "job", "attempt": 1}),
        (t(5), {"event": "block_finished", "block": "job", "status": "success", "attempts": 2, "summary": "gave 2 rows",
                "tables": {"output": str(table)}, "previews": {"output": "2 rows"}}),
        (t(6), {"event": "block_started", "block": "check", "attempt": 1}),
        (t(8), {"event": "block_finished", "block": "check", "status": "failed", "attempts": 1, "error": "no good",
                "items": {"ended": "✓ 4 ✕ 1", "last": "[item 5/5]", "status": "failed"}}),
        (t(9), {"event": "run_finished", "status": "failed"})])

    tab = with_run(win, win.open_flow(flow), run)
    under(win, qtbot, tab, "job")

    assert tab.scene.nodes["job"].status_text == "✓ gave 2 rows · retried 1×"
    assert "results from 2026-11-20 09:00:05" in canvas_texts(tab, "job")
    assert tab.scene.nodes["check"].status_text == "✓ 4 ✕ 1"
    assert win.preview.label.text() == "job.output: 2 rows × 1 columns"


@pytest.mark.invariant("CX-1")
def test_a_block_a_crash_ended_while_its_work_may_have_happened_shows_it_needs_you_in_the_newest_run(win, tmp_path):
    """The run's process died while `job` and `other` ran; `job` had kept that its POST may have happened, at 09:02.
    You open the flow and that run from Run history: under `job` it says it needs you, and hovering it says what may
    have happened and when; `other` shows the crash ended it."""
    flow = write_blocks(tmp_path / "died.yaml", {
        "manual": {**MANUAL, "ui": {"x": 0, "y": 0}}, "job": {**printing("job speaks"), "ui": {"x": 300, "y": 0}},
        "other": {**printing("other speaks"), "ui": {"x": 300, "y": 250}}},
        ["manual.start -> job.after", "manual.start -> other.after"])
    run = record(win, flow, [("2026-11-20T09:01:00.000", {"event": "block_started", "block": "job", "attempt": 1}),
                             ("2026-11-20T09:01:00.000", {"event": "block_started", "block": "other", "attempt": 1})])
    history = History(win.home.history_db)
    try:
        history.mark_crashed(run, "2026-11-20T09:03:00.000")
    finally:
        history.close()
    kept = win.home.runs_dir / str(run) / "job" / "outcome.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"outcome": "may have happened", "what": "POST /orders", "at": "2026-11-20T09:02:00"}),
                    encoding="utf-8")

    tab = with_run(win, win.open_flow(flow), run)

    assert tab.scene.nodes["job"].status_text.startswith("needs you: ")
    assert "POST /orders at 09:02" in canvas_texts(tab, "job")
    assert tab.scene.nodes["other"].status_text.startswith("✕ crashed")


@pytest.mark.invariant("NB-3")
def test_a_deleted_block_that_undo_brings_back_after_a_run_was_opened_has_that_runs_results(win, qtbot, tmp_path):
    """`job` and `other` ran. You delete `job`, open that run from Run history, and press Undo: `job` is back with
    what it did in that run, and `other` has its own."""
    tab = win.open_flow(flow_of(tmp_path / "undo.yaml", "job", "other"))
    run = run_now(win, qtbot, tab)
    delete(tab, "job")
    with_run(win, tab, run)

    menu(win, "Undo").trigger()
    QApplication.processEvents()
    found = shows(win, tab, "job"), shows(win, tab, "other")
    clean(win)

    assert found == (ran(run, text="job"), ran(run, text="other"))


@pytest.mark.invariant("LG-4")
@pytest.mark.invariant("LG-6")
def test_a_flow_opened_while_its_first_run_goes_elsewhere_shows_each_of_its_lines_once(win, qtbot, tmp_path):
    """The flow has never run; a run of it started elsewhere goes, and `job` has said a line. You open the flow: the
    Log shows that line once."""
    flow = one_job(tmp_path / "first.yaml")
    record(win, flow, [("2026-11-20T09:00:00.000", {"event": "block_started", "block": "job", "attempt": 1}),
                       ("2026-11-20T09:00:01.000", {"event": "log", "block": "job", "level": "INFO",
                                                    "message": "the job speaks"})])
    win.open_flow(flow)

    assert eventually(qtbot, lambda: "the job speaks" in messages(win))
    qtbot.wait(2500)  # (the editor looks at the history every 2 s)
    assert messages(win).count("the job speaks") == 1, messages(win)


@pytest.mark.invariant("LG-6")
def test_a_run_of_elsewhere_shows_a_block_inside_a_loop_running_while_an_item_runs_and_a_wait_only_while_it_waits(
        win, qtbot, tmp_path):
    """A run of elsewhere goes: `check`, inside a Loop of two items at the same time, has ended its first item while
    the second runs, and `pause` waits an hour. You open the flow: `check` shows it runs, and `pause` the time left.
    Then `pause` begins its second try: it shows that try, without a time left. Then `check` ends its second item,
    and `note` after it in the Loop runs that item: `check` shows it succeeded, as for a run started here."""
    flow = write_blocks(tmp_path / "going.yaml", {
        "manual": {**MANUAL, "ui": {"x": 0, "y": 0}},
        "names": {"type": "logic.python", "config": {"inputs": [], "code": "output = [1, 2]"},
                  "ui": {"x": 300, "y": 0}},
        "box": {"type": "logic.loop", "config": {at_the_same_time(): 2}, "ui": {"x": 600, "y": 0}},
        "check": {"type": "logic.python", "config": {"code": "output = input"}, "inside": "box",
                  "ui": {"x": 660, "y": 120}},
        "note": {"type": "logic.python", "config": {"code": "output = input"}, "inside": "box",
                 "ui": {"x": 960, "y": 120}},
        "pause": {"type": "logic.wait", "config": {"seconds": 3600}, "ui": {"x": 300, "y": 400}}},
        ["manual.start -> names.after", "names.output -> box.items", "box.item -> check.input",
         "check.output -> note.input", "manual.start -> pause.after"])
    now = dt.datetime.now()
    ts = now.isoformat(timespec="milliseconds")
    history = History(win.home.history_db)  # (one run writes all its events through one)
    try:
        run = history.start_run(flow.stem, str(flow.resolve()), {}, ts, "manual")
        for event in ({"event": "block_started", "block": "check", "attempt": 1, "item": "[item 1/2]"},
                      {"event": "block_started", "block": "check", "attempt": 1, "item": "[item 2/2]"},
                      {"event": "block_finished", "block": "check", "status": "success", "attempts": 1,
                       "item": "[item 1/2]"},
                      {"event": "block_started", "block": "pause", "attempt": 1},
                      {"event": "waiting", "block": "pause",
                       "until": (now + dt.timedelta(hours=1)).isoformat(timespec="milliseconds")}):
            history({"run_id": run, "ts": ts, **event})
        tab = win.open_flow(flow)
        pause = tab.scene.nodes["pause"]
        assert eventually(qtbot, lambda: pause.countdown.endswith(" left"), timeout=10_000), pause.countdown
        check = tab.scene.nodes["check"].status

        history({"run_id": run, "ts": ts, "event": "block_started", "block": "pause", "attempt": 2})
        assert eventually(qtbot, lambda: pause.status_text == "running · attempt 2", timeout=10_000)
        assert (check, pause.countdown) == ("running", "")

        for event in ({"event": "block_finished", "block": "check", "status": "success", "attempts": 1,
                       "item": "[item 2/2]"},
                      {"event": "block_started", "block": "note", "attempt": 1, "item": "[item 2/2]"}):
            history({"run_id": run, "ts": ts, **event})
        assert eventually(qtbot, lambda: tab.scene.nodes["note"].status == "running", timeout=10_000)
        assert tab.scene.nodes["check"].status == "success"
    finally:
        history.close()


@pytest.mark.invariant("LG-4")
def test_opening_a_flow_shows_the_markdown_its_last_run_wrote_drawn_under_its_line_as_when_it_ran(win, qtbot, tmp_path):
    """report's last run wrote a Markdown message (as Inspect writes one) and ended. Opening the flow, the Log shows
    that message drawn under its line, its bold word without the stars, as when the run wrote it."""
    flow = write_blocks(tmp_path / "report.yaml", {"manual": MANUAL, "report": printing("report")}, [])
    record(win, flow, [("2026-11-20T09:00:00.000", {"event": "block_started", "block": "report", "attempt": 1}),
                       ("2026-11-20T09:00:01.000", {"event": "log", "block": "report", "level": "INFO",
                                                    "message": "Totals: **north** 3", "show": "markdown"}),
                       ("2026-11-20T09:00:02.000", {"event": "run_finished", "status": "success"})])

    win.open_flow(flow)

    assert eventually(qtbot, lambda: "Totals: north 3" in win.log.text.document().toPlainText()), (
        win.log.text.document().toPlainText())
    assert "**north**" not in win.log.text.document().toPlainText()
