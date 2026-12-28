"""Proof: the Log shows the lines of the block you selected and no other's, each with its date and time, of the latest
run or of earlier runs too, until you clear it. See README.md here."""

from pathlib import Path

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication

from proofs.conftest import choose, menu_item, right_click
from proofs.test_proof_failure_inputs import in_the_log, open_flow, press_run_now
from proofs.test_proof_html_template_formatting import click_block
from proofs.test_proof_preview_long_error import in_window
from proofs.test_proof_scheduler_start import click_empty
from taskloom.history import History
from tests.test_lines import shown, wait_runs
from tests.test_log_in_context import (EARLIER, ENTRY, LATEST, all_blocks, button, log_lines, messages, press,
                                       runs_shown)
from tests.test_paths_editor_editing import field, menu, type_in
from tests.test_rerun_carries_on import OLD_BETWEEN, RUN_ONLY, plain

ASKED = ("“When I select a block I would like to see the logs only from that block not leaked messages from other "
         "blocks, this requires a root fix in order to never happen again nor it happen in other existing or new "
         "blocks.” — “Logs show only the time but not the date.” — “Add a Clear log command when right clicking over "
         "the log.” — “It is a better idea for the toggle to show just the latest (or current if currently running) "
         "log as default.”")
FLOW = {
    "blocks": {
        "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
        "load_sales": {"type": "data.read_file", "config": {"path": "sales.csv"}, "ui": {"x": 260, "y": 0}},
        "check_rows": {"type": "checks.check_table", "config": {"row_count": True, "at_least": 3},
                       "ui": {"x": 520, "y": 0}},
        "total_sales": {"type": "data.duckdb_sql", "config": {"sql": "select sum(amount) as total from input"},
                        "ui": {"x": 780, "y": 0}},
        "old_rates": {"type": "servers.api_request",
                      "config": {"url": "https://api.example.com/v1/rates", "retries": 3}, "ui": {"x": 260, "y": 200}},
    },
    "edges": ["start.start -> load_sales.after", "load_sales.table -> check_rows.table",
              "check_rows.table -> total_sales.input"],
}
WARNING = "old_rates: unknown setting(s) ['retries']"
# Two runs of last week, as Run history keeps them: no real run passes midnight when a proof needs it.
NIGHTS = [
    [("2026-12-14T07:00:00.000", "load_sales", "read sales.csv"),
     ("2026-12-14T07:00:01.000", "check_rows", "Row count: passed: 5 rows (at least 3)")],
    [("2026-12-15T23:59:58.000", "load_sales", "read sales.csv"),
     ("2026-12-16T00:00:02.000", "check_rows", "Row count: passed: 4 rows (at least 3)")],
]


def last_weeks_runs(win, flow: Path) -> list[int]:
    history = History(win.home.history_db)
    try:
        ids = []
        for lines in NIGHTS:
            run_id = history.start_run(flow.stem, str(flow.resolve()), {}, lines[0][0], "schedule")
            for ts, block, message in lines:
                history({"event": "log", "run_id": run_id, "ts": ts, "block": block, "level": "INFO",
                         "message": message})
            history({"event": "run_finished", "run_id": run_id, "ts": lines[-1][0], "status": "success"})
            ids.append(run_id)
        return ids
    finally:
        history.close()


def kept(win, run_id: int) -> int:
    """How many messages of the run the run history has."""
    history = History(win.home.history_db)
    try:
        return len(history.logs(run_id))
    finally:
        history.close()


def left_of_log(win, lines: int, width: int = 740) -> QRect:
    """The start of the Log's first `lines` lines with the line above them (whose lines it shows), for a close-up."""
    text = win.log.text
    top = in_window(win, win.log.showing).topLeft()
    end = text.viewport().mapTo(win, QPoint(0, lines * text.fontMetrics().lineSpacing() + 8))
    return QRect(top, QPoint(top.x() + width, min(end.y(), in_window(win, text).bottom())))


def switch(win) -> list:
    return [button(win, LATEST), button(win, EARLIER)]


def showing(win) -> str:
    return plain(win.log.showing.text())


def right_click_the_log(win):
    """Right-click in the middle of the Log (its menu waits for a choice: see Proof.while_open)."""
    view = win.log.text.viewport()
    at = view.rect().center()
    QApplication.sendEvent(view, QContextMenuEvent(QContextMenuEvent.Mouse, at, view.mapToGlobal(at)))


def test_the_log_shows_only_the_selected_blocks_lines_with_their_date(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("The Log shows where you are: only the selected block's lines, with date and time", ASKED)
    p.idea("Select a block, and the Log holds that block's lines and no others, for every type of block. A warning "
           "about another block used to show under every block: it now shows under the block it is about. The lines "
           "about no block, such as a run's start and end, are under All blocks only.")
    p.idea("Every line starts with its date and its time.")
    p.idea("The Log opens on the latest run: the one that goes now, or else the one that ended last. Two buttons, "
           "Latest run and Earlier runs too, add the flow's earlier runs, as far back as Run history has them.")
    p.idea("A flow you open shows its latest run in the Log, and clean blocks on the canvas, without the ticks, "
           "crosses and times of that run, until you run it or open a run.")
    p.idea("Right-click the Log, Clear log empties it. Run history keeps every run.")
    p.why_simplest("Before, a warning carried a mark that said “show me under every block”, and each place that wrote "
                   "one had to choose. There is no such mark any more. One rule reads the line itself: the block that "
                   "wrote it, or else the blocks the problem names. A new type of block needs nothing for it, and a "
                   "test goes over every type of block, so that one that leaks is found.")
    p.why_simplest("Earlier runs too reads what Run history has kept all along. Nothing new is stored.")
    p.alternative("Keep all runs in the Log, with a line between them, as before",
                  "After some runs you look for the latest one between the others. You asked for the latest by "
                  "default.")
    p.alternative("Show a warning about another block greyed out, under every block",
                  "It would still be a line of another block, which is what you asked not to see.")
    p.alternative("Let Clear log delete the runs' messages from Run history too",
                  "One click to tidy up the screen would lose what a run said for good.")
    p.fits("Show all, the find bar, copying and the colours of the Log work as before, on the lines it shows.")
    p.fits("Run history is unchanged: double-click a run there, and the Log shows that run.")
    p.fits("When a block cannot be run again, the reason is a line of that block too. So the editor selects the block, "
           "and you see the reason whichever block you had selected.")

    (tmp_path / "sales.csv").write_text("shop,amount\nnorth,120\nsouth,45\neast,80\n", encoding="utf-8")
    path = tmp_path / "daily_sales.yaml"
    first, second = last_weeks_runs(win, path)

    # --- 1. your case: a warning on one block, another block selected (LG-1, LG-2, LG-7) ------------------------------
    p.step("Open a flow in which one block, old_rates, has a setting it does not know, and press Run now.")
    tab = open_flow(win, monkeypatch, path, FLOW)
    press_run_now(win)
    run = wait_runs(qtbot, tab, 1)
    qtbot.waitUntil(lambda: f"run #{run} success" in " ".join(messages(win)), timeout=10_000)
    log = win.log.text
    p.shot(win, "No block is selected: the Log shows the lines of all blocks. ① The warning about old_rates. "
                "② and ③ The run's start and end, which are about no block.",
           highlight=[(log, WARNING), in_the_log(win, None, [f"run #{run} · "]), (log, f"run #{run} success")],
           badges=True, zoom=left_of_log(win, 9))
    whole = log_lines(win)
    p.check("The warning about old_rates is in the Log of the run once (LG-7)",
            [WARNING in line.message for line in whole].count(True) == 1)

    p.step("Click load_sales, a block that is fine.")
    click_block(tab, "load_sales")
    lines = log_lines(win)
    p.shot(win, "Your case: ① load_sales is selected. ② The Log holds its lines only: the warning about old_rates is "
                "not there, nor the start and the end of the run.",
           highlight=["load_sales", in_the_log(win, None, [line.message.split(" · ")[0] for line in lines])],
           badges=True, zoom=left_of_log(win, 5))
    p.check("Under load_sales the Log holds the lines of load_sales, all of them and no other (LG-1, LG-2)",
            showing(win) == "Showing load_sales" and lines
            and lines == [line for line in whole if line.block == "load_sales"])

    p.step("Click old_rates.")
    click_block(tab, "old_rates")
    p.shot(win, "① old_rates is selected. ② The Log holds the warning, under the block it is about.",
           highlight=["old_rates", (log, WARNING)], badges=True, zoom=left_of_log(win, 3))
    lines = log_lines(win)
    p.check("Under old_rates the Log holds the warning about it, and nothing else (LG-1)",
            len(lines) == 1 and WARNING in lines[0].message)
    for block in ("check_rows", "total_sales", "start"):
        click_block(tab, block)
        p.check(f"Under {block} there is no line of another block (LG-1)",
                all(line.block == block for line in log_lines(win)))

    # --- 2. date and time, latest run, earlier runs too (LG-3, LG-4) --------------------------------------------------
    p.step("Click the empty canvas, so that no block is selected, then press Earlier runs too.")
    click_empty(tab)
    p.check(f"Until then, the Log held one run, the latest, run #{run} (LG-4)", runs_shown(win) == [run])
    press(win, EARLIER)
    qtbot.waitUntil(lambda: runs_shown(win) == [first, second, run], timeout=10_000)
    log.verticalScrollBar().setValue(0)
    p.shot(win, "① Earlier runs too is pressed. The two runs of last week are above the latest one. ② The second one "
                "passed midnight, and each of its lines says its own date.",
           highlight=[switch(win), in_the_log(win, second, ["read sales.csv", "Row count: passed: 4 rows"])],
           badges=True, zoom=left_of_log(win, 9))
    p.check("Every line in the Log starts with its date and time (LG-3)",
            all(line.date for line in log_lines(win))
            and all(ENTRY.fullmatch(text)[1] for text in log.toPlainText().splitlines() if ENTRY.fullmatch(text)))
    night = {line.message: line.date for line in log_lines(win) if line.date in ("2026-12-15", "2026-12-16")}
    p.check("The line before midnight says 2026-12-15, the one after it 2026-12-16 (LG-3)",
            night.get("read sales.csv") == "2026-12-15"
            and night.get("Row count: passed: 4 rows (at least 3)") == "2026-12-16")
    click_block(tab, "check_rows")
    lines = log_lines(win)
    p.shot(win, "With check_rows selected, Earlier runs too shows what this block said in each run.",
           highlight=["check_rows"], zoom=left_of_log(win, 5))
    p.check("Under check_rows, Earlier runs too shows its lines of the three runs, and no other block's (LG-1, LG-4)",
            sum("Row count" in line.message for line in lines) == 3
            and {line.block for line in lines} == {"check_rows"})
    press(win, LATEST)
    all_blocks(win)
    p.check(f"Press Latest run and Show all: the Log holds run #{run} only again (LG-4)", runs_shown(win) == [run])

    p.step("Close the flow and open it again.")
    menu(win, "Close flow").trigger()
    tab = open_flow(win, monkeypatch, path, FLOW)
    qtbot.waitUntil(lambda: runs_shown(win) == [run], timeout=10_000)
    p.shot(win, f"① The blocks are clean: no ticks and no times of an earlier run. ② The Log shows the latest run, "
                f"run #{run}.",
           highlight=[["start", "load_sales", "check_rows", "total_sales", "old_rates"],
                      in_the_log(win, None, [f"run #{run} · "])], badges=True,
           zoom=["start", "load_sales", "check_rows"])
    p.check(f"The Log of the flow just opened shows its latest run, run #{run}, and only that one (LG-4)",
            runs_shown(win) == [run] and f"run #{run} success" in " ".join(messages(win)))
    p.check("No block on the canvas shows a result (LG-4)",
            {status for status, _ in shown(tab).values()} <= {None, "off"})

    # --- 3. Clear log (LG-5) ------------------------------------------------------------------------------------------
    p.step("Right-click the Log and choose Clear log.")
    before, tips = kept(win, run), []

    def clear(it):
        entry = menu_item(it, "Clear log")
        tips.append(entry.toolTip())
        p.shot(it, "① Clear log, in the menu of a right-click on the Log.", over=win, highlight=[entry], badges=True,
               zoom=QRect(it.mapTo(win, QPoint(0, 0)) if it.parent() is win else
                          it.mapToGlobal(QPoint(0, 0)) - win.mapToGlobal(QPoint(0, 0)), it.size()))
        choose(it, "Clear log")

    p.while_open(lambda: right_click_the_log(win), clear)
    p.text("What the command's help says", tips[0])
    qtbot.wait(2_500)  # (the editor looks at Run history every 2 seconds: the lines stay away)
    p.shot(win, "① The Log is empty.", highlight=[log], badges=True)
    p.check("The Log is empty, and stays so (LG-5)", log.toPlainText() == "")
    p.check(f"Run history still has every message of run #{run} (LG-5)", before > 0 and kept(win, run) == before)
    p.check("The command's help says that Run history keeps the runs (LG-5)", "Run history" in tips[0])

    p.step("Press Run now.")
    press_run_now(win)
    again = wait_runs(qtbot, tab, 1)
    qtbot.waitUntil(lambda: f"run #{again} success" in " ".join(messages(win)), timeout=10_000)
    p.shot(win, f"① The lines of the new run, run #{again}, come into the cleared Log.",
           highlight=[in_the_log(win, None, [f"run #{again} · ", f"run #{again} success"])], badges=True,
           zoom=left_of_log(win, 9))
    p.check(f"After Clear log, the Log holds run #{again}, whole, and nothing from before it (LG-5)",
            runs_shown(win) == [again] and f"run #{again} success" in log_lines(win)[-1].message)

    # --- 4. a problem that stops a run, a block that is not run again (LG-1) ------------------------------------------
    p.step("Empty the Path of load_sales, click total_sales, and press Run now.")
    click_block(tab, "load_sales")
    type_in(field(win, "Path"), "")
    click_block(tab, "total_sales")
    its_own = messages(win)
    press_run_now(win)
    p.check("The run does not start, and a box says why", [kind for kind, _ in win.message_boxes] == ["warning"])
    win.message_boxes.clear()
    p.check("Nothing new shows under total_sales (LG-1)", messages(win) == its_own)
    click_block(tab, "load_sales")
    (error,) = [line for line in log_lines(win) if line.level == "ERROR"]
    p.shot(win, "① Click load_sales: the reason why nothing ran is under the block it is about.",
           highlight=[(log, error.message)], badges=True, zoom=in_the_log(win, None, [error.message]))
    p.check("The problem that stopped the run shows under load_sales (LG-1)", "load_sales" in error.message)
    menu(win, "Undo").trigger()

    p.step("Undo that. Change sales.csv and run load_sales again on its own, then select old_rates, right-click "
           "total_sales and choose “Run only this block, with the same inputs”.")
    (tmp_path / "sales.csv").write_text("shop,amount\nnorth,120\nsouth,45\neast,80\nwest,60\n", encoding="utf-8")
    runs = len(tab.runs)
    p.while_open(lambda: right_click(tab, "load_sales"), lambda it: choose(it, RUN_ONLY))
    wait_runs(qtbot, tab, runs + 1)
    click_block(tab, "old_rates")
    p.while_open(lambda: right_click(tab, "total_sales"), lambda it: choose(it, RUN_ONLY))
    why = OLD_BETWEEN.format("check_rows")
    qtbot.waitUntil(lambda: why in " ".join(messages(win)), timeout=60_000)
    p.shot(win, "total_sales is not run again: check_rows, before it, has not yet had the new sales. ① The editor has "
                "selected total_sales, and ② its Log says why.",
           highlight=["total_sales", (log, why)], badges=True, zoom=in_the_log(win, None, [why]))
    p.check("total_sales is the selected block now, and the reason is on screen once (LG-1, LG-7)",
            showing(win) == "Showing total_sales" and sum(why in m for m in messages(win)) == 1)
    tab.doc.dirty = False
