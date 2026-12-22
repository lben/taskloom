"""Old results after the flow was changed on the canvas, and the run a block takes when another start block's line
made a block before it again: rows RR-4, RR-7 and RR-8 of docs/promises/reruns.yaml.

As in tests/test_rerun_old_and_kept.py and tests/test_rerun_carries_on.py, whose flows and ways of driving the editor
these tests use: the real editor window, the entries of a block's right-click menu, each run a real runner process. A
test reads only what a user can see: the text under a block and what hovering it says, the menu's words, the Log's
words and what a block received (<block>_got.txt, one line per time it ran)."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.test_editor_exit import menu_item  # noqa: E402
from tests.test_rerun_carries_on import (LOAD_ORDERS, RUN_ONLY, choose, entry, load_orders_alone, noting,  # noqa: E402
                                         python, received, under, write_flow)
from tests.test_rerun_old_and_kept import AFTER_LOAD_ORDERS, after_load_orders_ran_again, hover  # noqa: E402

FROM_HERE = "Run the flow from here"  # a Manual Start's right-click menu


def delete(tab, item) -> None:
    """Select `item` alone on the canvas (a block or a connection) and press Delete."""
    tab.scene.clearSelection()
    item.setSelected(True)
    tab.scene.delete_selected()
    QApplication.processEvents()


# --- RR-7: the old results after the flow was changed -----------------------------------------------------------------

@pytest.mark.invariant("RR-7")
def test_after_the_block_that_ran_again_is_deleted_hovering_an_old_result_says_a_block_before_it_ran_again(
        win, qtbot, tmp_path):
    """After load_orders ran again, load_orders is deleted from the canvas: clean, report, send and archive still show
    old, and hovering them says that a block before it ran again, as no block has that name now."""
    tab, _, _, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    delete(tab, tab.scene.nodes["load_orders"])

    assert "load_orders" not in tab.scene.nodes
    says = (f"Old: made before a block before it ran again (run #{alone.run}). Right-click → Run only this block to "
            "bring it up to date.")
    for block in AFTER_LOAD_ORDERS:
        assert under(tab, block).startswith("old · "), (block, under(tab, block))
        assert hover(tab, block).startswith(says), (block, hover(tab, block))
    menu_item(win, "File", "Save").trigger()  # (nothing left unsaved)


@pytest.mark.invariant("RR-7")
def test_disconnected_from_the_block_that_ran_again_a_result_is_no_longer_old_after_the_next_run(win, qtbot, tmp_path):
    """After load_orders ran again, the connection from load_orders to clean is deleted, then load_orders is re-run
    alone: no block before clean, report, send or archive ran again since they ran, so none of them shows old, nor
    says so when hovered."""
    tab, *_ = after_load_orders_ran_again(win, qtbot, tmp_path)
    (edge,) = [e for e in tab.scene.edge_items if e.text == "load_orders.result -> clean.orders"]
    delete(tab, edge)

    again = load_orders_alone(win, qtbot, tab, tmp_path, rows=14)

    assert again.status == "success" and "14 rows" in under(tab, "load_orders"), again.log
    for block in AFTER_LOAD_ORDERS:
        assert not under(tab, block).startswith("old"), (block, under(tab, block))
        assert not hover(tab, block).startswith("Old"), (block, hover(tab, block))


# --- RR-4, RR-8: a block before it made again by another line's run ---------------------------------------------------

def two_lines_flow(folder: Path) -> Path:
    """manual -> load_orders (as many rows as orders.txt says) -> clean -> report; and nightly -> summary, which also
    takes load_orders' table. A run from nightly runs load_orders (summary needs what it makes) and summary, and neither
    clean nor report. clean, report and summary note how many rows reached them."""
    return write_flow(folder, {
        "load_orders": python(LOAD_ORDERS, (), ("result",)),
        "clean": python(noting("clean", "len(orders)") + "result = orders", ("orders",), ("result",)),
        "report": python(noting("report", "len(rows)"), ("rows",), ()),
        "nightly": {"type": "trigger.manual"},
        "summary": python(noting("summary", "len(orders)"), ("orders",), ()),
    }, ["manual.start -> load_orders.after", "load_orders.result -> clean.orders", "clean.result -> report.rows",
        "nightly.start -> summary.after", "load_orders.result -> summary.orders"])


@pytest.mark.invariant("RR-4")
@pytest.mark.invariant("RR-8")
def test_after_another_lines_run_made_a_block_further_back_again_the_block_after_an_old_one_is_refused(
        win, qtbot, tmp_path):
    """The flow is run from manual (load_orders gives 10 rows), then, with 12 rows, from nightly: load_orders shows the
    12 rows, clean (old) and report what they made of the 10. report's menu names the run from nightly, the newest
    that report and the blocks before it show, though clean, just before it, shows the earlier one; report re-run
    alone is refused (clean took no part in that run) and gets nothing: never what clean made of the 10 rows."""
    (tmp_path / "orders.txt").write_text("10")
    tab = win.open_flow(two_lines_flow(tmp_path))
    first = choose(win, qtbot, tab, "manual", FROM_HERE)
    (tmp_path / "orders.txt").write_text("12")
    second = choose(win, qtbot, tab, "nightly", FROM_HERE)
    assert (first.status, second.status) == ("success", "success"), second.log
    assert received(tmp_path, "summary") == ["10", "12"] and received(tmp_path, "report") == ["10"]
    assert "12 rows" in under(tab, "load_orders") and under(tab, "clean").startswith("old · ✓"), under(tab, "clean")

    named = entry(win, tab, "report", RUN_ONLY).text()
    report = choose(win, qtbot, tab, "report", RUN_ONLY)

    assert named.startswith(f"{RUN_ONLY} (run #{second.run} · "), named
    assert report.status != "success" and received(tmp_path, "report") == ["10"], report.log
