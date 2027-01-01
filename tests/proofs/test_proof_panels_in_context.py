"""Proof: Data preview and Run history show the block you selected in the flow you look at, and nothing of another; and
a block you just put on the canvas has nothing of an earlier block of its name. See README.md here."""

from pathlib import Path

import yaml
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from proofs.test_proof_failure_inputs import open_flow, press_run_now
from proofs.test_proof_html_template_formatting import click_block
from proofs.test_proof_preview_long_error import in_window
from proofs.test_proof_scheduler_start import click_empty, click_tab
from tests.test_lines import wait_runs
from tests.test_log_in_context import messages
from tests.test_panels_in_context import history_rows, nothing_in_the_preview, preview_data, runs_listed
from tests.test_paths_editor_editing import field, menu, type_in

ASKED = ("“On data preview I see leaks of previews of other flows.” — “Logs, data preview and run history should be "
         "contextual, show info related to where I am or what I have selected.” — “When creating a new block I see it "
         "already has an output on its bottom, probably from the latest run I did. New blocks are meant to be new. "
         "I am afraid other blocks may suffer from whatever is causing this, and this needs a root fix across the "
         "app.”")
COLUMNS = ["Run", "Started", "Started by", "Status", "Duration", "Tries", "Inputs", "Outputs", "Error"]


def shop_flow(name: str) -> dict:
    """The sales of one shop, read from its file, checked, and shown in an Inspect block."""
    return {
        "blocks": {
            "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
            "load_sales": {"type": "data.read_file", "config": {"path": f"{name}.csv"}, "ui": {"x": 260, "y": 0}},
            "check_rows": {"type": "checks.check_table", "config": {"row_count": True, "at_least": 3},
                           "ui": {"x": 520, "y": 0}},
            "inspect": {"type": "logic.inspect", "ui": {"x": 780, "y": 0}},
        },
        "edges": ["start.start -> load_sales.after", "load_sales.table -> check_rows.table",
                  "check_rows.table -> inspect.value"],
    }


def run_it(win, qtbot, tab, n: int) -> int:
    """Press Run now, and wait until the flow's n-th run has ended and Run history says so."""
    press_run_now(win)
    run = wait_runs(qtbot, tab, n)
    qtbot.waitUntil(lambda: run in runs_listed(win) and history_rows(win)[0]["Status"] != "running"
                    and win.running_flows.text() == "No flows running or scheduled", timeout=10_000)
    return run


def bottom(win, widget, lines: int = 8, width: int = 760) -> QRect:
    """The start of a panel under the canvas, for a close-up."""
    area = in_window(win, widget)
    return QRect(area.topLeft(), area.topLeft()).adjusted(0, 0, width, min(area.height(), lines * 32) - 1)


def add_inspect(win, tab) -> str:
    """Double-click Inspect in the Blocks list: the new block's name."""
    tree, before = win.palette_panel.tree, set(tab.doc.blocks)
    tree.itemDoubleClicked.emit(tree.findItems("Inspect", Qt.MatchExactly | Qt.MatchRecursive)[0], 0)
    QApplication.processEvents()
    (added,) = set(tab.doc.blocks) - before
    return added


def file_lines(path: Path, block: str) -> str:
    """The block's part of the flow file."""
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"][block]
    return yaml.safe_dump({block: spec}, sort_keys=False)


def test_the_panels_show_the_block_you_selected_and_a_new_block_is_new(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("Data preview and Run history show the block you selected, and a new block is new", ASKED)
    p.idea("Data preview shows only what the selected block of the flow you look at gave. With no block selected, or "
           "on the tab of another flow, it is empty. When a new run starts, what the run before gave leaves it.")
    p.idea("With a block selected, Run history lists that block's runs, with the block's own status, duration, tries, "
           "inputs, outputs and error. With no block selected, it lists the runs of the flow, as before.")
    p.idea("A block you just put on the canvas has no output, no status, no Log lines and no runs, whatever its name, "
           "for every type of block. A block you rename keeps all of them.")
    p.why_simplest("Data preview had no rule for “no block is selected”: it kept what it showed. Now each change of "
                   "the block or the tab you look at says to each panel which block to show, or none.")
    p.why_simplest("Results were kept by a block's name. The new Inspect block took the free name inspect, and with "
                   "it the results of the one you had deleted. Now a block you add, paste or rename has an id in the "
                   "flow file, one line, and its results go by that id. A block without one goes by its name, so the "
                   "flows you have open and save as they are.")
    p.alternative("Never give a new block a name that was used before",
                  "The names would count up (inspect_7) with nothing on the screen to say why, and a block that you "
                  "rename would still lose its results, or get those of another.")
    p.alternative("Delete a block's results when you delete the block",
                  "Undo would bring the block back without its results, and the runs in Run history would no longer "
                  "say what happened in them.")
    p.alternative("Give every block of a flow an id as soon as you open it",
                  "Every flow you have would change on its next save, for lines most blocks never need.")
    p.fits("The Log has the same rule: only the lines of the block you selected. Run history says “Showing” and has "
           "“Show all”, as the Log does.")
    p.fits("The older runs stay as they are in Run history, and a block of a flow you had before finds its own.")

    # --- 1. two flows with a block of the same name (CX-1, CX-3) ------------------------------------------------------
    for shop, rows in (("north", "ana,120\nben,45\neva,80\n"), ("south", "tom,300\nlia,210\nmax,95\nsue,60\n")):
        (tmp_path / f"{shop}.csv").write_text(f"{shop}_seller,amount\n{rows}", encoding="utf-8")
    p.step("Open two flows, north and south, that each have a block load_sales, and run both.")
    tabs = {}
    for shop in ("north", "south"):
        tabs[shop] = open_flow(win, monkeypatch, tmp_path / f"{shop}.yaml", shop_flow(shop))
        run_it(win, qtbot, tabs[shop], 1)
    north, south = tabs["north"], tabs["south"]
    click_tab(win.tabs, north)
    click_tab(win.bottom_tabs, win.preview)
    click_block(north, "load_sales")
    p.shot(win, "In north: ① load_sales is selected. ② Data preview shows its table, the sellers of north.",
           highlight=["load_sales", win.preview], badges=True, zoom=bottom(win, win.preview))
    p.check("In north, Data preview shows the table of north's load_sales (CX-1)",
            "north_seller" in preview_data(win) and "south_seller" not in preview_data(win))

    p.step("Click the tab of south, in which no block is selected.")
    click_tab(win.tabs, south)
    p.shot(win, "Your case: ① you look at south. ② Data preview has nothing of north any more.",
           highlight=[win.tabs.tabBar(), win.preview], badges=True, zoom=bottom(win, win.preview))
    p.check("In south with no block selected, Data preview is empty (CX-1, CX-3)", nothing_in_the_preview(win) == "")
    click_block(south, "load_sales")
    p.check("Click load_sales in south: Data preview shows the table of south's (CX-1)",
            "south_seller" in preview_data(win) and "north_seller" not in preview_data(win))
    click_empty(south)
    p.check("Click the empty canvas: Data preview is empty (CX-1)", nothing_in_the_preview(win) == "")
    click_tab(win.tabs, north)
    p.check("Back in north, load_sales is still selected and Data preview shows its table again (CX-1)",
            north.scene.selected_block_ids() == ["load_sales"] and "north_seller" in preview_data(win))

    # --- 2. Run history of a block (CX-2) -----------------------------------------------------------------------------
    p.step("In north, run the flow with only two sellers in the file, then without the file, then as at first.")
    first, sales = runs_listed(win)[-1], tmp_path / "north.csv"
    whole = sales.read_text(encoding="utf-8")
    click_empty(north)
    sales.write_text("north_seller,amount\nana,120\nben,45\n", encoding="utf-8")
    failed = run_it(win, qtbot, north, 2)
    sales.unlink()
    skipped = run_it(win, qtbot, north, 3)
    sales.write_text(whole, encoding="utf-8")
    last = run_it(win, qtbot, north, 4)
    click_tab(win.bottom_tabs, win.history_panel)
    table = win.history_panel.table
    p.shot(win, "No block is selected: Run history lists the four runs of the flow. Two of them failed.",
           highlight=[table], zoom=bottom(win, win.history_panel))
    p.check("With no block selected, Run history lists the flow's runs (CX-2)",
            runs_listed(win) == [last, skipped, failed, first] and "Parameters" in history_rows(win)[0])

    p.step("Click check_rows.")
    click_block(north, "check_rows")
    listed = history_rows(win)
    p.shot(win, "① check_rows is selected. ② Run history says so, and lists its runs. ③ The run in which the check "
                "failed, with its error. ④ The run in which it was skipped, as load_sales found no file: it did not "
                "run, so it has no duration and no tries.",
           highlight=["check_rows", [win.history_panel.showing, win.history_panel.clear_filter],
                      (table, 2), (table, 1)], badges=True,
           zoom=bottom(win, win.history_panel, width=1060))  # (as far as the end of the error)
    p.check("Run history has the block's own columns (CX-2)", list(listed[0]) == COLUMNS)
    p.check("Each run has the block's own status: success, skipped, failed, success (CX-2)",
            [(int(row["Run"]), row["Status"]) for row in listed]
            == [(last, "success"), (skipped, "skipped"), (failed, "failed"), (first, "success")])
    p.check("The failed one has its error, 2 rows of at least 3; the skipped one no duration, tries or error (CX-2)",
            "2 rows" in listed[2]["Error"] and listed[2]["Tries"] == "1"
            and (listed[1]["Duration"], listed[1]["Tries"]) == ("", ""))
    QTest.mouseClick(win.history_panel.clear_filter, Qt.LeftButton)
    p.check("Press Show all: the runs of the flow again, and no block is selected (CX-2)",
            "Parameters" in history_rows(win)[0] and north.scene.selected_block_ids() == [])

    # --- 3. a new block is new (NB-1, NB-3) ---------------------------------------------------------------------------
    p.step("Click inspect, which has run, and press Delete. Then double-click Inspect in the Blocks list.")
    click_block(north, "inspect")
    p.check("inspect shows its result, its line in the Log and its runs",
            north.scene.nodes["inspect"].status == "success" and messages(win) and len(runs_listed(win)) == 4)
    north.view.setFocus()
    QTest.keyClick(north.view, Qt.Key_Delete)
    QApplication.processEvents()
    added = add_inspect(win, north)
    north.doc.move_blocks({added: (780, 0)})
    click_block(north, added)
    p.shot(win, f"Your case: ① the new block, named {added} as the one you deleted, has no result: under it, only "
                "that it is not connected yet. ② Run history lists no run for it.",
           highlight=[added, table], badges=True, zoom=["check_rows", added])
    p.check("The new block got the name of the deleted one", added == "inspect")
    p.check("It has no status, no output, no Log lines and no runs (NB-1)",
            north.scene.nodes[added].status in (None, "off")
            and (nothing_in_the_preview(win), messages(win), runs_listed(win)) == ("", [], []))

    p.step("Click load_sales, and type read_sales as its Name in Properties. Then save the flow (Ctrl+S).")
    click_block(north, "load_sales")
    type_in(field(win, "Name"), "read_sales")
    QApplication.processEvents()
    click_block(north, "read_sales")
    menu(win, "Save").trigger()
    p.shot(win, "① load_sales is now read_sales, and still has its result. ② Run history lists the runs it had under "
                "its old name.", highlight=["read_sales", table], badges=True, zoom=bottom(win, win.history_panel))
    p.check("The renamed block keeps its result, its Log lines and its four runs (NB-3)",
            north.scene.nodes["read_sales"].status == "success" and messages(win)
            and runs_listed(win) == [last, skipped, failed, first] and "north_seller" in preview_data(win))
    path = tmp_path / "north.yaml"
    p.text("The two blocks in the flow file: each has a line id, the new one its own, the renamed one its old name",
           file_lines(path, added) + file_lines(path, "read_sales"))
    blocks = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]
    p.check("Only the new and the renamed block have an id in the file (NB-3)",
            {block for block, spec in blocks.items() if "id" in spec} == {added, "read_sales"})

    # --- 4. no flow left (CX-4) ---------------------------------------------------------------------------------------
    p.step("Close both flows.")
    for _ in range(2):
        menu(win, "Close flow").trigger()
        QApplication.processEvents()
    p.shot(win, "No flow is open: Run history, Data preview and the Log are empty.", highlight=[win.bottom_tabs])
    p.check("With no flow open, all three are empty (CX-4)", win.tabs.count() == 0
            and (nothing_in_the_preview(win), messages(win), runs_listed(win)) == ("", [], []))
