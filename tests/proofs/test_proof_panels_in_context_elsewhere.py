"""Proof: a run that the scheduler service starts comes into the Log of its open flow while it goes, and the tab you look
at stays in front. See README.md here."""

import datetime as dt

from PySide6.QtCore import QRect

from proofs.test_proof_api_request import click_bottom_tab
from proofs.test_proof_editor_runs import file_menu, scheduler_service
from proofs.test_proof_failure_inputs import in_the_log, open_flow
from proofs.test_proof_html_template_formatting import click_block
from proofs.test_proof_panels_in_context_log import left_of_log
from proofs.test_proof_preview_long_error import in_window
from proofs.test_proof_scheduler_start import click_empty
from tests.test_log_in_context import log_lines, messages, runs_shown
from tests.test_log_runs_from_elsewhere import SOON, written
from tests.test_paths_editor_running import running_run

ASKED = ("Of the Log of a flow that the scheduler service runs: “The log should update automatically just like the "
         "manual runs.”")
LOOKS, ARRIVED = "looking for orders.csv", "orders.csv is there: 3 orders"
LOAD = f"""import os, time
print({LOOKS!r})
while not os.path.exists('orders.csv'):
    time.sleep(0.1)
orders = pl.read_csv('orders.csv')
print(f'orders.csv is there: {{len(orders)}} orders')
"""


def flow_at(at: dt.datetime) -> dict:
    """nightly_orders, whose schedule is once a day at `at`."""
    return {
        "blocks": {
            "nightly": {"type": "trigger.schedule", "config": {"cron": f"{at.minute} {at.hour} * * *"},
                        "ui": {"x": 0, "y": 0}},
            "load_orders": {"type": "logic.python", "config": {"inputs": [], "outputs": ["orders"], "code": LOAD},
                            "ui": {"x": 260, "y": 0}},
            "total_orders": {"type": "data.duckdb_sql", "config": {"sql": "select sum(amount) as total from input"},
                             "ui": {"x": 520, "y": 0}},
        },
        "edges": ["nightly.start -> load_orders.after", "load_orders.orders -> total_orders.input"],
    }


def bottom_tab(win, panel) -> QRect:
    """The tab of one of the panels at the bottom, in the window's pixels."""
    bar = win.bottom_tabs.tabBar()
    return bar.tabRect(win.bottom_tabs.indexOf(panel)).translated(in_window(win, bar).topLeft())


def test_a_scheduled_run_is_in_the_log_while_it_goes(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("The Log shows a scheduled run while it goes, and never takes the place of the tab you look at", ASKED)
    p.idea("When the scheduler service, or a terminal, runs a flow that you have open, its lines come into the Log as "
           "they are written, at most 3 seconds later, and the canvas shows which block is running. Until now they came "
           "all at once, when the run had ended.")
    p.idea("The tab you look at stays in front. If you read Data preview, the run fills the Log behind it.")
    p.why_simplest("Every run already writes its lines and its blocks' states to Run history as it goes. The editor "
                   "looks there every 2 seconds and takes what is new since its last look. Nothing new runs in the "
                   "background, and it does not matter who started the run.")
    p.alternative("Let the scheduler service send its lines to the editor",
                  "It would work for its own runs only, not for those of a terminal, and what was sent while the "
                  "editor was closed would be missing.")
    p.alternative("Bring the Log to the front when a scheduled run starts",
                  "It would take away what you are reading, at a moment you did not choose.")
    p.fits("The lines are those of a run you start with Run now, and in the same place: under the block that wrote "
           "them, or under All blocks.")
    p.fits("If you start a run while a scheduled one goes, the Log shows the lines of both. Each run is on its own in "
           "Run history.")
    p.fits("Text that a library prints by itself is not kept by Taskloom, so a run you did not start here does not "
           "show it. The guide says so.")

    # --- 1. a scheduled run, seen while it goes (LG-6) ----------------------------------------------------------------
    at = (dt.datetime.now() + dt.timedelta(seconds=85)).replace(second=0, microsecond=0)
    p.step(f"Open nightly_orders.yaml, which the scheduler service runs every day at {at:%H:%M}, and save it. Its block "
           "load_orders waits until the file orders.csv is there. Then wait, and do nothing.")
    p.note("For this proof the real scheduler service is started (as from a terminal), and stopped at the end. The "
           "file orders.csv comes when the proof writes it, so that the run is still going while its pictures are "
           "taken.")
    flow = tmp_path / "nightly_orders.yaml"
    tab = open_flow(win, monkeypatch, flow, flow_at(at))
    file_menu(win, "Save").trigger()  # saved with an active Schedule block: on the scheduler service's list
    with scheduler_service(win.home):
        try:
            qtbot.waitUntil(lambda: LOOKS in messages(win), timeout=150_000)
            late = dt.datetime.now().timestamp() - written(win, LOOKS)[0]
            run = running_run(win, flow)
            nodes = tab.scene.nodes
            qtbot.waitUntil(lambda: nodes["load_orders"].status == "running", timeout=5_000)
            p.shot(win, f"The scheduler service has started run #{run}, and it is going. ① load_orders shows that it is "
                        "running. ② The Log has the run's start and what load_orders has said so far.",
                   highlight=["load_orders", in_the_log(win, None, [f"run #{run} · ", LOOKS])], badges=True,
                   zoom=left_of_log(win, 5))
            p.text("How long after it was written the line was in the Log", f"{late:.1f} seconds")
            p.check("The run's line was in the Log within 3 seconds, while the run was still going (LG-6)",
                    late < SOON and running_run(win, flow) == run)
            p.check(f"The Log holds run #{run}, its start and no end yet (LG-6)",
                    runs_shown(win) == [run] and f"run #{run} success" not in " ".join(messages(win)))
            p.check("On the canvas nightly is done, load_orders is running and total_orders shows nothing yet (LG-6)",
                    [nodes[b].status for b in ("nightly", "load_orders", "total_orders")] == ["success", "running", None])

            # --- 2. the tab you look at stays in front (LG-8) ---------------------------------------------------------
            p.step("Click load_orders and then the tab Data preview. Then orders.csv arrives, and the run goes on to its "
                   "end.")
            click_block(tab, "load_orders")
            click_bottom_tab(win, win.preview)
            fronts = []
            win.bottom_tabs.currentChanged.connect(fronts.append)
        finally:
            (tmp_path / "orders.csv").write_text("shop,amount\nnorth,120\nsouth,45\neast,80\n", encoding="utf-8")
        qtbot.waitUntil(lambda: nodes["total_orders"].status == "success", timeout=60_000)
        qtbot.wait(2_500)  # (the editor looks every 2 seconds: once more)
    p.shot(win, "The run has ended. ① Data preview is still in front, ② and now shows the orders that load_orders read. "
                "③ The blocks are done.",
           highlight=[bottom_tab(win, win.preview), win.preview, ["nightly", "load_orders", "total_orders"]],
           badges=True)
    p.check("Data preview was in front all the time: no other tab came before it, for no moment (LG-8)",
            win.bottom_tabs.currentWidget() is win.preview and fronts == [])
    p.check("Every block on the canvas shows how it ended in this run (LG-6)",
            all((node.status, tab.result_run(block)) == ("success", run) for block, node in nodes.items()))

    # --- 3. at its end, each line once (LG-6) -------------------------------------------------------------------------
    p.step("Click the tab Log, then the empty canvas, so that no block is selected.")
    click_bottom_tab(win, win.log)
    click_empty(tab)
    lines = [line.message for line in log_lines(win)]
    p.shot(win, f"The Log has the whole run #{run}, from ① its start to ② its end.",
           highlight=[in_the_log(win, None, [f"run #{run} · "]), in_the_log(win, None, [f"run #{run} success"])],
           badges=True, zoom=left_of_log(win, 9))
    p.check("Each line is there once, in the order in which the run wrote them (LG-6)",
            len(lines) == len(set(lines)) and lines[0].startswith(f"run #{run} · ")
            and lines[-1].startswith(f"run #{run} success") and lines.index(LOOKS) < lines.index(ARRIVED))
    tab.doc.dirty = False
