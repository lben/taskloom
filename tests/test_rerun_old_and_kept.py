"""A re-run is seen by the blocks after it, the rows RR-7 and RR-5 of docs/promises/reruns.yaml (the other rows are in
tests/test_rerun_carries_on.py, whose flows and ways of driving the editor these tests use).

RR-7: a result made before an earlier block ran again is marked old. Read as a user sees it: the text under the block
on the canvas ("old · " before its result), what hovering that text says, how it is drawn (grey, with a grey border)
and Data preview's label with the block selected.

RR-5: what a re-run keeps from before also comes from the newest run: a Loop's items that already succeeded, the runs
of a Merger's lines (set to each line as it finishes), a Session's cookies (a web server on this computer, started by
the test; never the internet).
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.editor.canvas import FOOTER_H, NODE_W  # noqa: E402
from tests.test_api_session import (INSIDE, MANUAL, LoginSite, api, chain, logs, run, said, says_from_run,  # noqa: E402
                                    session, written_in_plain_text)
from tests.test_loop_container import per_item, ran, read_json, render, saver  # noqa: E402
from tests.test_merger_each_line import LINE_OF, WHOLE, after, each_line, front, merger, three  # noqa: E402
from tests.test_merger_each_line import python as placed  # noqa: E402
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_rerun_carries_on import (RUN_ON, RUN_ONLY, choose, full_run, load_orders_alone,  # noqa: E402
                                         open_from_history, plain, received, run_now, under)

EVERY = ("manual", "load_orders", "clean", "report", "send", "archive")  # the orders flow's blocks, in its order
AFTER_LOAD_ORDERS = EVERY[2:]


# --- what a user sees of a block's result -------------------------------------------------------------------------------

def hover(tab, block: str) -> str:
    """What hovering the text under a block says."""
    return plain(tab.scene.nodes[block].footer.toolTip())


def preview_label(win, tab, block: str) -> str:
    """Data preview's label with `block` selected."""
    tab.scene.clearSelection()
    tab.scene.nodes[block].setSelected(True)
    QApplication.processEvents()
    label = win.preview.label.text()
    tab.scene.clearSelection()
    QApplication.processEvents()
    return label


def strongest_colour(tab, block: str) -> dict:
    """How far from grey the block's border (along its bottom side) and the text under it are drawn: for each, the
    largest difference between a pixel's red, green and blue (0: black, white or a grey; green or red: over 100)."""
    node = tab.scene.nodes[block]
    tab.scene.clearSelection()
    QApplication.processEvents()
    parts = {"border": QRectF(NODE_W * 0.3, node.height - 2, NODE_W * 0.4, 4),
             "text": QRectF(10, node.height - FOOTER_H, NODE_W - 20, FOOTER_H - 4)}
    found = {}
    for part, rect in parts.items():
        image = render(tab.scene, node.mapRectToScene(rect), 2.0)
        pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
        found[part] = max(max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue()) for c in pixels)
    return found


def old_blocks(tab) -> list:
    """The blocks whose result is marked old: under them, or when hovering that."""
    return [block for block in EVERY if under(tab, block).startswith("old") or hover(tab, block).startswith("Old")]


def after_load_orders_ran_again(win, qtbot, folder):
    """The rows' runs #5 and #6: a full run (10 rows; send fails, so archive is skipped), then load_orders changed
    (12 rows) and re-run alone. Gives (the tab, what was under each block after the full run, the full run, the
    re-run)."""
    tab, full = full_run(win, qtbot, folder, rows=10, mail_down=True)
    assert full.status == "failed" and under(tab, "send").startswith("✕"), full.log
    assert under(tab, "archive").startswith("skipped"), under(tab, "archive")
    as_it_was = {block: under(tab, block) for block in EVERY}
    alone = load_orders_alone(win, qtbot, tab, folder, rows=12)
    assert alone.status == "success" and "12 rows" in under(tab, "load_orders"), alone.log
    return tab, as_it_was, full, alone


# --- RR-7: a result made before an earlier block ran again is marked old ---------------------------------------------------

@pytest.mark.invariant("RR-7")
def test_every_block_after_a_block_rerun_alone_shows_old_before_its_result_also_a_failed_and_a_skipped_one(
        win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    assert {block: under(tab, block) for block in AFTER_LOAD_ORDERS} == {
        block: "old · " + as_it_was[block] for block in AFTER_LOAD_ORDERS}
    assert under(tab, "send").startswith("old · ✕")  # a failed result keeps its ✕
    assert under(tab, "archive") == "old · skipped · something before it failed"
    assert not under(tab, "load_orders").startswith("old")  # the block that ran again
    assert under(tab, "manual") == as_it_was["manual"]  # a block before it


@pytest.mark.invariant("RR-7")
def test_hovering_an_old_result_says_which_block_ran_again_in_which_run_and_how_to_bring_it_up_to_date(
        win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)
    says = (f"Old: made before load_orders ran again (run #{alone.run}). Right-click → Run only this block to bring "
            "it up to date.")

    for block in AFTER_LOAD_ORDERS:
        assert hover(tab, block).startswith(says), (block, hover(tab, block))
    for block in ("manual", "load_orders"):
        assert not hover(tab, block).startswith("Old"), (block, hover(tab, block))


@pytest.mark.invariant("RR-7")
def test_data_previews_label_says_old_for_a_table_a_text_and_a_failed_result(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    assert preview_label(win, tab, "clean") == "clean.result (old): 10 rows × 3 columns"  # a table
    assert preview_label(win, tab, "report") == "report.text (old):"  # a text
    assert preview_label(win, tab, "send").startswith("send: failed, no output (old)"), preview_label(win, tab, "send")
    assert preview_label(win, tab, "load_orders") == "load_orders.result: 12 rows × 3 columns"  # the one that ran again


@pytest.mark.invariant("RR-7")
def test_an_old_result_is_drawn_in_grey_with_a_grey_border_also_a_failed_one(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    fresh = strongest_colour(tab, "load_orders")
    assert fresh["border"] > 80 and fresh["text"] > 80, fresh  # (green: this way of looking tells a colour from grey)
    for block in ("clean", "send"):  # one that succeeded, one that failed (a result not old: green, red)
        drawn = strongest_colour(tab, block)
        assert drawn["border"] < 50 and drawn["text"] < 50, (block, drawn)


@pytest.mark.invariant("RR-7")
def test_after_the_next_block_is_rerun_alone_it_is_no_longer_old_and_the_blocks_after_it_still_are(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    clean = choose(win, qtbot, tab, "clean", RUN_ONLY)

    assert clean.status == "success" and received(tmp_path, "clean") == ["10", "12"], clean.log
    assert under(tab, "clean").startswith("✓") and "12 rows" in under(tab, "clean"), under(tab, "clean")
    assert not hover(tab, "clean").startswith("Old"), hover(tab, "clean")
    assert preview_label(win, tab, "clean") == "clean.result: 12 rows × 3 columns"
    for block in ("report", "send", "archive"):
        assert under(tab, block) == "old · " + as_it_was[block], block
        assert hover(tab, block).startswith("Old: made before "), (block, hover(tab, block))
    assert preview_label(win, tab, "report") == "report.text (old):"


@pytest.mark.invariant("RR-7")
@pytest.mark.invariant("RR-8")
def test_after_run_from_this_block_on_nothing_it_ran_is_old(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)
    (tmp_path / "mail_down.txt").unlink()  # the mail server is back
    assert old_blocks(tab) == list(AFTER_LOAD_ORDERS)

    on = choose(win, qtbot, tab, "clean", RUN_ON)

    assert on.status == "success" and received(tmp_path, "send") == ["10 orders", "12 orders"], on.log
    assert old_blocks(tab) == []
    assert preview_label(win, tab, "report") == "report.text:"


@pytest.mark.invariant("RR-7")
@pytest.mark.invariant("RR-10")
def test_nothing_is_old_after_a_full_run(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    again = run_now(win, qtbot, tab)

    assert again.status == "failed" and received(tmp_path, "send") == ["10 orders", "12 orders"], again.log
    assert old_blocks(tab) == []
    assert preview_label(win, tab, "clean") == "clean.result: 12 rows × 3 columns"
    assert preview_label(win, tab, "report") == "report.text:"


@pytest.mark.invariant("RR-7")
@pytest.mark.invariant("RR-9")
def test_nothing_is_old_while_a_run_opened_from_run_history_is_shown(win, qtbot, tmp_path):
    tab, as_it_was, full, alone = after_load_orders_ran_again(win, qtbot, tmp_path)

    open_from_history(win, full.run)

    assert {block: under(tab, block) for block in EVERY} == as_it_was
    assert old_blocks(tab) == []
    assert preview_label(win, tab, "clean") == "clean.result: 10 rows × 3 columns"


# --- RR-5: what a re-run keeps from before also comes from the newest run --------------------------------------------------

@pytest.mark.invariant("RR-5")
def test_a_loop_rerun_alone_keeps_the_items_of_the_newest_run_and_the_block_after_it_gets_every_result(win, qtbot,
                                                                                                    tmp_path):
    """A Loop over 5 items (all at the same time); items 2 and 4 fail in the full run. Item 2 fixed, the Loop is
    re-run alone: it runs items 2 and 4 only, and item 4 fails again. Item 4 fixed, the Loop is re-run alone again: it
    runs item 4 only (item 2 is kept from the re-run before, the others from the full run). The block after the Loop,
    re-run alone, gets all five results."""
    work = ("import os, time\nopen(f'ran_{index}.txt', 'a', encoding='utf-8').write('x')\n"
            "if index in (2, 4) and not os.path.exists(f'fixed_{index}.txt'):\n"
            "    time.sleep(0.5)\n    raise ValueError(f'no data for {item}')\n"
            "output = item.upper()")
    tab = win.open_flow(per_item(tmp_path, ["a", "b", "c", "d", "e"], work, same_time=5))
    times_ran = lambda: [ran(tmp_path, str(k)) for k in range(1, 6)]  # noqa: E731
    full = run_now(win, qtbot, tab)
    assert full.status == "failed" and times_ran() == [1, 1, 1, 1, 1], full.log
    (tmp_path / "fixed_2.txt").write_text("")
    first = choose(win, qtbot, tab, "each", RUN_ONLY)
    assert first.status == "failed" and times_ran() == [1, 2, 1, 2, 1], first.log
    (tmp_path / "fixed_4.txt").write_text("")

    second = choose(win, qtbot, tab, "each", RUN_ONLY)
    report = choose(win, qtbot, tab, "report", RUN_ONLY)

    assert second.status == "success" and times_ran() == [1, 2, 1, 3, 1], second.log
    assert report.status == "success", report.log
    assert read_json(tmp_path / "report.json") == ["A", "B", "C", "D", "E"] and ran(tmp_path, "report") == 1


def lines_flow(folder):
    """load_sales, load_costs and load_stock (three lines) -> merge (each line as it finishes) -> report, once per
    line (for costs and for stock it fails until fixed_costs.txt, fixed_stock.txt exists) -> gather (all lines
    together) -> summary (it writes what it got to summary.json)."""
    blocks, edges = front(three())
    merge, gather = each_line(), merger(x=1500)
    report = ("import os\nopen(f'ran_report_{input}.txt', 'a', encoding='utf-8').write('x')\n"
              "if input in ('costs', 'stock') and not os.path.exists(f'fixed_{input}.txt'):\n"
              "    raise ValueError(f'the {input} report is late')\n"
              "output = input.upper()")
    blocks |= {"merge": merge, "report": placed(report, x=1200), "gather": gather,
               "summary": saver("summary.json", x=1800)}
    return flow_file(folder / "flow.yaml", blocks, [*edges, after("merge", merge, "report"),
                                                     "report.output -> gather.lines", after("gather", gather, "summary")])


@pytest.mark.invariant("RR-5")
def test_a_merger_of_each_line_rerun_alone_keeps_the_lines_runs_that_succeeded_in_the_newest_run(win, qtbot, tmp_path):
    """Three lines into a Merger set to each line as it finishes, If one fails left out: stop (RL-1, the maintainer's
    choice 2A of 2026-12-03); the report after it fails for costs and for stock until fixed. In the full run the first
    of those two runs fails and no new run starts after it, so the other gets none (and sales' none either if it came
    later: the lines end in no fixed order). Costs fixed, the Merger is re-run alone: report runs for each line whose
    run failed or was not run, in line order, and fails again for stock. Stock fixed, the Merger is re-run alone
    again: report runs for stock only (costs' and sales' runs are kept from the runs before). Run from this block on,
    on the Merger, then runs report for no line again, and the blocks after get all three lines' reports."""
    tab = win.open_flow(lines_flow(tmp_path))
    times_ran = lambda: [ran(tmp_path, f"report_{value}") for value in LINE_OF]  # noqa: E731 (sales, costs, stock)
    full = run_now(win, qtbot, tab)
    before = times_ran()
    assert full.status == "failed" and before[0] <= 1 and before[1] + before[2] == 1, full.log
    (tmp_path / "fixed_costs.txt").write_text("")
    first = choose(win, qtbot, tab, "merge", RUN_ONLY)
    assert first.status == "failed" and times_ran() == [1, before[1] + 1, before[2] + 1], first.log
    (tmp_path / "fixed_stock.txt").write_text("")

    second = choose(win, qtbot, tab, "merge", RUN_ONLY)
    on = choose(win, qtbot, tab, "merge", RUN_ON)

    assert second.status == "success" and on.status == "success", (second.log, on.log)
    assert times_ran() == [1, before[1] + 1, before[2] + 2]
    assert read_json(tmp_path / "summary.json") == WHOLE and ran(tmp_path, "summary") == 1
    assert [ran(tmp_path, line) for line in LINE_OF.values()] == [1, 1, 1]  # the lines themselves ran once


@pytest.mark.invariant("RR-5")
@pytest.mark.invariant("RR-1")
def test_after_a_merger_of_each_line_is_rerun_alone_the_blocks_after_its_runs_rerun_alone_get_every_lines_result(
        win, qtbot, tmp_path):
    """As the Loop's case, for a Merger set to each line as it finishes: the report after it fails for costs in the full
    run, so the blocks after the lines' runs are skipped. Costs fixed, the Merger is re-run alone (report runs for costs
    only). gather, then summary, each re-run alone, get all three lines' reports."""
    (tmp_path / "fixed_stock.txt").write_text("")  # only costs' report fails
    tab = win.open_flow(lines_flow(tmp_path))
    times_ran = lambda: [ran(tmp_path, f"report_{value}") for value in LINE_OF]  # noqa: E731 (sales, costs, stock)
    full = run_now(win, qtbot, tab)
    assert full.status == "failed" and under(tab, "summary").startswith("skipped"), full.log
    (tmp_path / "fixed_costs.txt").write_text("")
    merge = choose(win, qtbot, tab, "merge", RUN_ONLY)
    assert merge.status == "success" and times_ran() == [1, 2, 1], merge.log

    gather = choose(win, qtbot, tab, "gather", RUN_ONLY)
    summary = choose(win, qtbot, tab, "summary", RUN_ONLY)

    assert gather.status == "success", gather.log
    assert summary.status == "success", summary.log
    assert read_json(tmp_path / "summary.json") == WHOLE and ran(tmp_path, "summary") == 1
    assert times_ran() == [1, 2, 1]


@pytest.mark.invariant("RR-5")
def test_a_request_in_a_session_rerun_alone_sends_the_cookie_the_request_before_it_got_when_it_was_rerun_alone(
        win, qtbot, tmp_path):
    """login -> data -> more inside a Session; each login gives a new session cookie. After a full run, login is
    re-run alone (a new cookie). data, then more, each re-run alone, send that new cookie, not the full run's."""
    with LoginSite() as site:
        tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
            "manual": MANUAL, "sess": session(0, 0),
            **{name: api(site.url(f"/{name}"), k) for k, name in enumerate(("login", "data", "more"))},
        }, ["manual.start -> login.after", *chain("login", "data", "more")]))
        full = run_now(win, qtbot, tab)
        assert full.status == "success", full.log
        assert site.seen == [("/login", {}), ("/data", {"sessionid": site.issued[0]}),
                             ("/more", {"sessionid": site.issued[0]})]
        login = choose(win, qtbot, tab, "login", RUN_ONLY)
        assert login.status == "success" and len(site.issued) == 2, login.log

        data = choose(win, qtbot, tab, "data", RUN_ONLY)
        more = choose(win, qtbot, tab, "more", RUN_ONLY)

    assert data.status == "success" and more.status == "success", (data.log, more.log)
    assert site.seen[4:] == [("/data", {"sessionid": site.issued[1]}), ("/more", {"sessionid": site.issued[1]})]
    assert len(site.issued) == 2  # nothing logged in again


@pytest.mark.invariant("RR-5")
def test_a_request_in_a_session_run_first_in_a_flow_without_start_blocks_works_and_its_cookie_is_kept_for_a_rerun(env):
    """login -> data inside a Session, in a flow without start blocks (run by the command line: the editor adds a
    Manual Start to such a flow before it runs it): login is the first block the run runs, so its Session's cookies
    are the first thing the run keeps. The full run works, and data, run alone from it, sends the cookie login got."""
    with LoginSite() as site:
        flow = flow_file(env.root / "flow.yaml", {
            "sess": session(0, 0), **{name: api(site.url(f"/{name}"), k) for k, name in enumerate(("login", "data"))},
        }, chain("login", "data"))
        full = env.taskloom("run", flow)
        assert full.returncode == 0, full.stderr
        data = env.taskloom("run", flow, "--only", "data", "--inputs-from", "1")

    assert data.returncode == 0, data.stderr
    assert site.seen == [("/login", {}), ("/data", {"sessionid": site.issued[0]}),
                         ("/data", {"sessionid": site.issued[0]})], site.seen


# --- a Session around a Loop, a Splitter or a Merger set to each line, or inside a Loop -------------------------------

GO_ON = {"if_one_fails": "go on with the others"}


def fails_until_fixed(which: str = "True") -> dict:
    """A Python Code block that passes on what it gets; until the file fixed.txt is there, it fails for `which`."""
    return placed(f"import os\nif {which} and not os.path.exists('fixed.txt'):\n    raise ValueError('not yet')\n"
                  "output = input")


def loop(within: str | None = "sess", **config) -> dict:
    spec = {"type": "logic.loop", "config": config, "ui": {"x": 300, "y": 0}}
    return {**spec, INSIDE: within} if within else spec


def inside(within: str, spec: dict) -> dict:
    return {**spec, INSIDE: within}


def logged_in(env, blocks: dict, edges: list):
    """The flow: Manual Start, then `blocks`, with a Session `sess` around those that say so."""
    return flow_file(env.root / "flow.yaml", {"manual": MANUAL, "sess": session(0, 0), **blocks}, edges)


def two_requests(site, group: str) -> tuple[dict, list]:
    """A login, then the group (a Loop's two items, a Splitter's two lines, or the runs of a Merger for two lines),
    one after another, whose requests are in the login's Session: each gives a new session, and sets extra. The group
    waits for the login (a block in it does), which nothing else does: run again alone, it makes only the group old."""
    login, call, check = api(site.url("/login"), 0), lambda **k: api(site.url("/later"), 2, **k), fails_until_fixed()
    if group == "Loop":
        return ({"login": login, "make": placed("output = ['north', 'south']", ()), "group": loop(**GO_ON),
                 "call": call(within="group"), "check": inside("group", check)},
                ["manual.start -> login.after", "manual.start -> make.after", "make.output -> group.items",
                 "login.status -> check.after", "group.item -> call.after", "call.status -> check.input"])
    if group == "Splitter":
        lines = {"type": "logic.splitter", "config": {"lines_run": "one after another", **GO_ON},
                 "ui": {"x": 300, "y": 0}}
        return ({"login": login, "group": lines, "north": call(), "check_north": check, "south": call(),
                 "check_south": check},
                ["manual.start -> login.after", "login.status -> group.value",
                 *(edge for name in ("north", "south") for edge in (
                     f"group.lines -> {name}.after", f"{name}.status -> check_{name}.input"))])
    group = each_line(x=600, y=0, if_one_fails="go on with the others")
    return ({"login": login, "north": placed("output = 1", ()), "south": placed("output = 2", (), y=300),
             "group": group, "call": call(), "check": check},
            ["manual.start -> login.after", "manual.start -> north.after", "manual.start -> south.after",
             "north.output -> group.lines", "south.output -> group.lines", after("group", group, "call", "after"),
             "login.status -> check.after", "call.status -> check.input"])


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("group", ["Loop", "Splitter", "Merger"])
def test_a_group_run_again_starts_with_the_cookies_its_session_held_before_the_groups_first_request(env, group):
    """A login, then a group whose requests are in the login's Session and each set new cookies. Run from the group
    on: its first request sends the login's cookie, as in the full run, not those the group's own requests set, and
    the Log says from which run. After the login ran again alone, it sends the new login's. No Log line, and no file
    outside the runs' own folder, holds a cookie's value."""
    every = ("--all-items",) if group == "Loop" else ()
    with LoginSite() as site:
        flow = logged_in(env, *two_requests(site, group))
        full, first = run(env, flow)
        assert site.seen == [("/login", {}), ("/later", {"sessionid": site.issued[0]}),
                             ("/later", {"sessionid": site.issued[1], "extra": "1"})], said(full)
        on, second = run(env, flow, "--from", "group", "--inputs-from", first, *every)
        assert site.seen[3:] == [("/later", {"sessionid": site.issued[0]}),
                                 ("/later", {"sessionid": site.issued[3], "extra": "1"})], said(on)
        login, third = run(env, flow, "--only", "login", "--inputs-from", second)
        assert login.returncode == 0, said(login)
        (env.root / "fixed.txt").write_text("")
        last, fourth = run(env, flow, "--from", "group", "--inputs-from", third, *every)
        assert site.seen[6:] == [("/later", {"sessionid": site.issued[5]}),
                                 ("/later", {"sessionid": site.issued[6], "extra": "1"})], said(last)

    assert last.returncode == 0, said(last)
    assert not [m for _, m in logs(env, first) if "cookies come from" in m or "starts with no cookies" in m]
    for run_id, earlier in ((second, first), (fourth, third)):
        lines = [m for _, m in logs(env, run_id)]
        assert [m for m in lines if says_from_run(m, earlier)], lines
        assert not [m for m in lines if "starts with no cookies" in m], lines
    assert written_in_plain_text(env, site.issued, (first, second, third, fourth)) == []


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("shape", ["no group", "a Loop's items at the same time", "a Splitter's lines"])
def test_a_request_never_sent_as_a_block_before_it_failed_sends_the_logins_cookie_when_run_again(env, shape):
    """A login, then a Python Code block that fails, then a request in the login's Session, which so was never sent:
    alone, in each of a Loop's three items at the same time, or in each of a Splitter's three lines. The code mended,
    run from it (or from the group) on: every request sends the login's cookie; nothing logs in again."""
    three_times = ("a", "b", "c")
    with LoginSite() as site:
        login, call = api(site.url("/login"), 0), api(site.url("/data"), 2)
        if shape == "no group":
            start, calls = "check", 1
            blocks = {"check": fails_until_fixed(), "data": call}
            edges = ["login.status -> check.input", "check.output -> data.after"]
        elif shape == "a Splitter's lines":
            start, calls = "split", 3
            blocks = {"split": {"type": "logic.splitter", "config": GO_ON, "ui": {"x": 300, "y": 0}},
                      **{f"check_{k}": fails_until_fixed() for k in three_times}, **{k: call for k in three_times}}
            edges = ["login.status -> split.value", *(f"split.lines -> check_{k}.input" for k in three_times),
                     *(f"check_{k}.output -> {k}.after" for k in three_times)]
        else:
            start, calls = "each", 3
            blocks = {"make": placed("output = ['a', 'b', 'c']", ()), "each": loop(at_the_same_time=3, **GO_ON),
                      "check": inside("each", fails_until_fixed()), "data": inside("each", call)}
            edges = ["login.status -> make.after", "make.output -> each.items", "each.item -> check.input",
                     "check.output -> data.after"]
        flow = logged_in(env, {"login": login, **blocks}, ["manual.start -> login.after", *edges])
        full, first = run(env, flow)
        assert site.seen == [("/login", {})], said(full)
        (env.root / "fixed.txt").write_text("")
        on, second = run(env, flow, "--from", start, "--inputs-from", first)

    assert on.returncode == 0, said(on)
    assert site.seen[1:] == [("/data", {"sessionid": site.issued[0]})] * calls
    assert [m for _, m in logs(env, second) if says_from_run(m, first)], logs(env, second)


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("fails", ["before its first request", "between its two requests"])
def test_an_item_carried_on_sends_the_cookies_its_session_held_when_it_failed(env, fails):
    """A login, then a Loop inside its Session over three items, each asking for a session of its own (/later), then
    for data. The second item fails, the others do not. Run from the Loop on: only what the second item had not done
    is sent, with the cookies the Session held when it failed: its own session, not the first or the third item's.
    Every item run again then starts as in the full run: with the login's cookie."""
    with LoginSite() as site:
        check = inside("each", fails_until_fixed("input == 'b'"))
        first_step, second_step = (check, inside("each", placed("output = input")))[::1 if "first" in fails else -1]
        flow = logged_in(env, {
            "login": api(site.url("/login"), 0), "make": placed("output = ['a', 'b', 'c']", ()), "each": loop(**GO_ON),
            "gate": first_step, "enter": api(site.url("/later"), 1, within="each"), "check": second_step,
            "data": api(site.url("/data"), 2, within="each"),
        }, ["manual.start -> login.after", "login.status -> make.after", "make.output -> each.items",
            "each.item -> gate.input", "gate.output -> enter.after", "each.item -> check.input",
            "enter.status -> check.after", "check.output -> data.after"])
        full, first = run(env, flow)
        assert full.returncode == 1, said(full)
        done = len(site.seen)
        (env.root / "fixed.txt").write_text("")
        on, second = run(env, flow, "--from", "each", "--inputs-from", first)
        assert on.returncode == 0, said(on)
        carried_on, again = site.seen[done:], len(site.seen)
        every, _ = run(env, flow, "--from", "each", "--inputs-from", second, "--all-items")
        assert every.returncode == 0, said(every)

    one, two, three = site.issued[:3]  # (the login's; the first item's; then the third's, or the second's own)
    if "first" in fails:
        assert carried_on == [("/later", {"sessionid": two, "extra": "1"}),
                              ("/data", {"sessionid": site.issued[3], "extra": "1"})]
    else:
        assert carried_on == [("/data", {"sessionid": three, "extra": "1"})]
    assert [m for _, m in logs(env, second) if says_from_run(m, first) and "[item 2/3]" in m], logs(env, second)
    assert site.seen[again] == ("/later", {"sessionid": one})


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("group", ["Loop", "Merger"])
def test_a_group_all_of_which_was_kept_still_starts_later_with_the_cookies_from_before_it(env, group):
    """A login, then a Loop's two items or a Merger's runs for two lines, each a request in the login's Session; then
    a block that fails and, after it, one more request there, which sets new cookies. Run from the group on, all of it
    is kept and only that last request is sent. Then every item runs again (for the Merger: a line whose block gives
    something else since): the first request sends the login's cookie, as in the full run, not the last request's."""
    gather = merger(x=1500)
    with LoginSite() as site:
        blocks = {"login": api(site.url("/login"), 0), "check": fails_until_fixed(), "out": api(site.url("/later"), 4)}
        edges = ["manual.start -> login.after", "check.output -> out.after"]
        if group == "Loop":
            blocks |= {"make": placed("output = ['north', 'south']", ()), "group": loop(),
                       "call": api(site.url("/later"), 2, within="group")}
            edges += ["login.status -> make.after", "make.output -> group.items", "group.item -> call.after",
                      "group.results -> check.input"]
        else:
            merge = each_line(x=600)
            north = placed("import os\noutput = 3 if os.path.exists('fixed.txt') else 1", ())
            blocks |= {"north": north, "south": placed("output = 2", (), y=300), "group": merge,
                       "call": api(site.url("/later"), 2), "wait": placed("output = input"), "gather": gather}
            edges += ["manual.start -> north.after", "manual.start -> south.after", "north.output -> group.lines",
                      "south.output -> group.lines", after("group", merge, "call", "after"),
                      "login.status -> wait.after", "call.status -> wait.input", "wait.output -> gather.lines",
                      after("gather", gather, "check")]
        flow = logged_in(env, blocks, edges)
        full, first = run(env, flow)
        assert full.returncode == 1 and site.paths() == ["/login", "/later", "/later"], said(full)
        (env.root / "fixed.txt").write_text("")
        on, second = run(env, flow, "--from", "group", "--inputs-from", first)
        assert on.returncode == 0 and site.seen[3:] == [
            ("/later", {"sessionid": site.issued[2], "extra": "1"})], said(on)
        if group == "Loop":
            again, _ = run(env, flow, "--from", "group", "--inputs-from", second, "--all-items")
        else:
            north, third = run(env, flow, "--only", "north", "--inputs-from", second)
            assert north.returncode == 0, said(north)
            again, _ = run(env, flow, "--from", "group", "--inputs-from", third)

    assert again.returncode == 0, said(again)
    assert site.seen[4] == ("/later", {"sessionid": site.issued[0]})


@pytest.mark.invariant("RR-5")
def test_the_run_for_a_line_run_again_sends_the_cookies_it_sent_in_the_run_before(env):
    """A login, then a Merger set to each line as it finishes, over two lines; the request it runs for each sets new
    cookies. The first line's run works, the second's fails after its request. Run from the Merger on: only the second
    line's request is sent, with the cookies it sent in the full run, those the first line's had set."""
    merge = each_line(x=600, if_one_fails="go on with the others")
    with LoginSite() as site:
        flow = logged_in(env, {
            "login": api(site.url("/login"), 0), "north": placed("output = 1", ()),
            "south": placed("output = 2", (), y=300), "merge": merge, "call": api(site.url("/later"), 2),
            "check": fails_until_fixed("input == 2"),
        }, ["manual.start -> login.after", "manual.start -> north.after", "manual.start -> south.after",
            "north.output -> merge.lines", "south.output -> merge.lines", after("merge", merge, "call", "after"),
            after("merge", merge, "check"), "login.status -> check.after", "call.status -> check.after"])
        full, first = run(env, flow)
        assert full.returncode == 1 and site.paths() == ["/login", "/later", "/later"], said(full)
        (env.root / "fixed.txt").write_text("")
        on, _ = run(env, flow, "--from", "merge", "--inputs-from", first)

    assert on.returncode == 0, said(on)
    assert site.seen[2:] == [("/later", {"sessionid": site.issued[1], "extra": "1"})] * 2


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("fails", ["before the inner Loop", "in the inner Loop"])
def test_an_item_of_a_loop_in_a_loop_carried_on_sends_the_cookies_it_held(env, fails):
    """A login, then a Loop inside its Session over two offices, each asking for a session of its own, then a Loop over
    two files, each a request. The second office fails, before its files or in each of them. Run from the outer Loop
    on: its two files are asked for with the second office's own session, and nothing else is sent."""
    with LoginSite() as site:
        failing, passing = fails_until_fixed("input == 'south'"), placed("output = input")
        prepare, pick = (failing, passing)[::1 if "before" in fails else -1]
        flow = logged_in(env, {
            "login": api(site.url("/login"), 0), "make": placed("output = ['north', 'south']", ()),
            "offices": loop(**GO_ON), "enter": api(site.url("/later"), 1, within="offices"),
            "prepare": inside("offices", prepare), "list": inside("offices", placed("output = [1, 2]")),
            "files": loop("offices", **GO_ON), "pick": inside("files", pick),
            "data": api(site.url("/data"), 2, within="files"),
        }, ["manual.start -> login.after", "login.status -> make.after", "make.output -> offices.items",
            "offices.item -> enter.after", "offices.item -> prepare.input", "enter.status -> prepare.after",
            "prepare.output -> list.input", "list.output -> files.items", "files.item -> pick.after",
            "offices.item -> pick.input", "pick.output -> data.after"])
        full, first = run(env, flow)
        assert full.returncode == 1 and len(site.issued) == 3, said(full)
        done = len(site.seen)
        (env.root / "fixed.txt").write_text("")
        on, second = run(env, flow, "--from", "offices", "--inputs-from", first)

    assert on.returncode == 0, said(on)
    assert site.seen[done:] == [("/data", {"sessionid": site.issued[2], "extra": "1"})] * 2
    assert [m for _, m in logs(env, second) if says_from_run(m, first) and "[item 2/2]" in m], logs(env, second)


class BusyOnce(LoginSite):
    """A LoginSite whose second answer to /data is 503, "try again later"."""

    def _answer(self, path, cookies):
        if path == "/data" and self.paths().count("/data") == 2:
            return 503, [], "busy"
        return super()._answer(path, cookies)


def own_sessions(site, env, **config):
    """A Loop over three items, each with a Session of its own: a login, a Python Code block, then /data."""
    return flow_file(env.root / "flow.yaml", {
        "manual": MANUAL, "make": placed("output = ['a', 'b', 'c']", ()), "each": loop(None, **config),
        "sess": {**session(0, 0), INSIDE: "each"}, "login": api(site.url("/login"), 0),
        "check": inside("sess", fails_until_fixed("input == 'b'")), "data": api(site.url("/data"), 2),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> login.after",
        "each.item -> check.input", "login.status -> check.after", "check.output -> data.after"])


@pytest.mark.invariant("RR-5")
@pytest.mark.parametrize("fails", ["the request", "the block before it"])
def test_an_item_with_a_session_of_its_own_goes_on_with_its_own_cookies(env, fails):
    """A Session inside a Loop over three items, each logging in for itself. The second fails after its login: run
    from the Loop on, its request sends its own login's cookie and nothing else is sent (the finished items are not
    sent again, nobody logs in again). Every item run again logs in again, each with no cookies."""
    with (BusyOnce() if fails == "the request" else LoginSite()) as site:
        flow = own_sessions(site, env, **GO_ON)
        if fails == "the request":
            (env.root / "fixed.txt").write_text("")
        full, first = run(env, flow)
        assert full.returncode == 1 and len(site.issued) == 3, said(full)
        done = len(site.seen)
        (env.root / "fixed.txt").write_text("")
        on, second = run(env, flow, "--from", "each", "--inputs-from", first)
        assert on.returncode == 0, said(on)
        assert site.seen[done:] == [("/data", {"sessionid": site.issued[1]})]
        every, _ = run(env, flow, "--from", "each", "--inputs-from", second, "--all-items")
        assert every.returncode == 0, said(every)

    assert site.seen[done + 1:] == [step for sid in site.issued[3:] for step in (
        ("/login", {}), ("/data", {"sessionid": sid}))]
    assert [m for _, m in logs(env, second) if says_from_run(m, first) and "[item 2/3]" in m], logs(env, second)


@pytest.mark.invariant("RL-4")
def test_an_item_with_a_session_of_its_own_tried_again_in_the_same_run_goes_on_with_its_own_cookies(env):
    """The same Loop, whose failed items are tried again after the others: the second item's request, answered 503 the
    first time, is sent again with its own login's cookie, and the run succeeds with no login more. The Log tells of no
    earlier run: there was none."""
    (env.root / "fixed.txt").write_text("")
    with BusyOnce() as site:
        result, run_id = run(env, own_sessions(site, env, if_one_fails="try it again after the others", wait="0s"))

    assert result.returncode == 0, said(result)
    assert site.seen[-1] == ("/data", {"sessionid": site.issued[1]}) and len(site.issued) == 3, site.seen
    assert not [m for _, m in logs(env, run_id) if "cookies come from" in m or "starts with no cookies" in m]


@pytest.mark.invariant("RR-5")
def test_another_item_in_a_failed_ones_place_gets_none_of_its_cookies(env):
    """A Session inside a Loop: item "b" logs in, then fails. The Loop is run on with another item in its place, "z",
    which an If sends past the login, straight to /prefs: that request sends no cookie."""
    with LoginSite() as site:
        flow = flow_file(env.root / "flow.yaml", {
            "manual": MANUAL, "make": placed("output = ['a', 'b']", ()), "each": loop(None, **GO_ON),
            "sess": {**session(0, 0), INSIDE: "each"},
            "known": inside("sess", {"type": "logic.if", "config": {"condition": "value != 'z'"}}),
            "login": api(site.url("/login"), 1), "check": inside("sess", fails_until_fixed("input == 'b'")),
            "prefs": api(site.url("/prefs"), 2),
        }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> known.value",
            "known.true -> login.after", "each.item -> check.input", "login.status -> check.after",
            "known.false -> prefs.after"])
        full, first = run(env, flow)
        assert full.returncode == 1 and site.paths() == ["/login", "/login"], said(full)
        on, _ = run(env, flow, "--from", "each", "--inputs-from", first, "--input", 'items=["a", "z"]')

    assert on.returncode == 0, said(on)
    assert site.seen[2:] == [("/prefs", {})]


@pytest.mark.invariant("RR-5")
def test_an_item_that_takes_another_way_still_starts_with_the_cookies_from_before_the_group(env):
    """A login, then a Loop inside its Session, whose If sends the item "a" to /later, which sets new cookies, and any
    other to /prefs. Run again from the Loop on with "z" in a's place: its request, the first of the Loop now, sends
    the login's cookie, as in a full run, and not those that a's request had set."""
    with LoginSite() as site:
        flow = logged_in(env, {
            "login": api(site.url("/login"), 0), "make": placed("output = ['a']", ()), "each": loop(),
            "known": inside("each", {"type": "logic.if", "config": {"condition": "value == 'a'"}}),
            "enter": api(site.url("/later"), 1, within="each"), "prefs": api(site.url("/prefs"), 2, within="each"),
        }, ["manual.start -> login.after", "login.status -> make.after", "make.output -> each.items",
            "each.item -> known.value", "known.true -> enter.after", "known.false -> prefs.after"])
        full, first = run(env, flow)
        assert full.returncode == 0 and site.paths() == ["/login", "/later"], said(full)
        on, _ = run(env, flow, "--from", "each", "--inputs-from", first, "--input", 'items=["z"]')

    assert on.returncode == 0, said(on)
    assert site.seen[2:] == [("/prefs", {"sessionid": site.issued[0]})]


@pytest.mark.invariant("RR-5")
def test_a_request_added_since_the_run_it_goes_on_from_starts_with_no_cookies_and_the_log_says_so(env):
    """A login inside a Session is run; then a second request is added to the Session. Run alone from that run, it
    sends no cookie: the run kept none for it, and its Log says so, naming the Session, the run and the request."""
    with LoginSite() as site:
        blocks, edges = {"login": api(site.url("/login"), 0)}, ["manual.start -> login.after"]
        full, first = run(env, logged_in(env, blocks, edges))
        assert full.returncode == 0, said(full)
        flow = logged_in(env, {**blocks, "prefs": api(site.url("/prefs"), 1)}, [*edges, "login.status -> prefs.after"])
        alone = env.taskloom("run", flow, "--only", "prefs", "--inputs-from", str(first))

    assert alone.returncode == 0, said(alone)
    assert site.seen[1:] == [("/prefs", {})]
    assert f"[prefs] INFO: session sess starts with no cookies: run #{first} kept none for prefs" in alone.stderr


@pytest.mark.invariant("RR-5")
def test_the_requests_a_merger_runs_in_two_sessions_run_again_each_with_the_cookies_of_its_own(env):
    """A Merger set to each line as it finishes runs two requests: /data in the login's Session, then /prefs in another
    one. Run again from the login on, /data sends the new login's cookie and /prefs none, as in the full run."""
    merge = each_line(x=600)
    with LoginSite() as site:
        flow = logged_in(env, {
            "other": session(900, 0), "login": api(site.url("/login"), 0), "sales": placed("output = 1", ()),
            "merge": merge, "data": api(site.url("/data"), 2), "prefs": api(site.url("/prefs"), 3, within="other"),
        }, ["manual.start -> login.after", "manual.start -> sales.after", "sales.output -> merge.lines",
            after("merge", merge, "data", "after"), "login.status -> data.after", "data.status -> prefs.after"])
        full, first = run(env, flow)
        assert full.returncode == 0, said(full)
        on, _ = run(env, flow, "--from", "login", "--inputs-from", first)

    assert on.returncode == 0, said(on)
    assert site.seen == [step for sid in site.issued for step in (
        ("/login", {}), ("/data", {"sessionid": sid}), ("/prefs", {}))] and len(site.issued) == 2
