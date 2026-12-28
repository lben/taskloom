"""Proof: the bar at the bottom left lists the flows that run now, with how each was started, and the scheduled ones.
See README.md here."""

import datetime as dt
import re

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest

from proofs.test_proof_api_request import open_flow
from proofs.test_proof_current_tab import choose_theme
from proofs.test_proof_editor_runs import run_now_button, tab_rect
from tests.flow_list import open_list, rows, the_row
from tests.test_history_list_scheduled import scheduler_service
from tests.test_paths_editor_running import MANUAL, gated, running_run, start_elsewhere, stop_elsewhere, write_blocks
from tests.test_theme import as_found

assert as_found  # (a fixture this proof uses: it leaves the look as it found it)
STARTED = 60_000  # ms: a program (a run, the scheduler service) loads on a busy machine
SOON = 3_900  # ms: the promise's 3 seconds, and what a busy Windows runner pauses
WHEN = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"


def test_the_bar_lists_the_flows_that_run_and_the_scheduled_ones(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("The bar at the bottom left lists the flows that run and the flows that are scheduled",
              "I have flows scheduled that don't show up there (probably the same happens with the ones from a "
              "terminal?), it keeps saying \"No flows running\". This needs a root fix and probably a most robust UI "
              "component so that it can show the the type of flow run icons to the left of each flow name.")
    p.idea("The bar at the bottom left counts the flows of this computer: “3 running · 3 scheduled”. Its list has the "
           "flows that run now, then in grey the scheduled ones with their next run. Before, it knew only the flows "
           "running at that moment, so a flow that waited for its time was nowhere.")
    p.idea("The icon left of a running flow says how it was started: a play sign for the editor, a clock for its "
           "schedule, >_ for a terminal.")
    p.idea("A flow that cannot run says so in its row: the scheduler service is off, its file is gone, or its file has "
           "a mistake.")
    p.why_simplest("The two things it needs were already kept: every run records itself in the run history, whoever "
                   "starts it, and scheduled.yaml names the scheduled flows. The list reads both. The one new thing "
                   "kept is how a run was started, which each run writes with the rest.")
    p.alternative("Keep the menu, and add the scheduled flows to it",
                  "A menu cannot show a flow in grey that you can still choose, and it loses its place when it changes "
                  "while it is open. The new list does both, and scrolls when there are many flows.")
    p.alternative("Guess how a run was started from what it was asked to do",
                  "You can run a flow's schedule block by hand, from the editor or a terminal, so the guess would be "
                  "wrong just then. A run from before this version has no icon rather than a guessed one.")
    p.alternative("Have the scheduler service tell the editor which flows wait",
                  "With the service off there would be nothing to show, and that is when you most need to see that "
                  "your flows will not run.")
    p.fits("The next runs are worked out as in the flows' tabs and as the scheduler service does, so the three agree. "
           "Runs in the list are those of Run history, with the same numbers.")
    p.fits("The flow files are read apart from the window: a slow network drive does not hold it up.")
    p.note("A run whose process Windows does not let you look into, e.g. one an administrator started, is no longer "
           "taken for a crashed one. That needs a second user, so it is checked by tests on Windows and not shown "
           "here.")
    screen = win.screen().geometry()  # the window down to the screen's bottom, as a full-screen one: the list
    win.move(0, screen.bottom() + 1 - win.frameGeometry().height())  # opens upwards, over the window
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "settings.yaml").write_text("max_concurrent_runs: 1\n")

    def flow(name: str, schedule: dict | None = None):
        """A flow whose run goes on until the file <name>.go is there; scheduled on this computer, if it has when."""
        blocks, edges = {"start": MANUAL, "work": gated(f"{name}.go")}, ["start.start -> work.after"]
        if schedule:
            blocks["timer"] = {"type": "trigger.schedule", "config": schedule}
            edges.append("timer.start -> work.after")
        path = write_blocks(tmp_path / f"{name}.yaml", blocks, edges)
        if schedule:
            win.home.set_scheduled(path.resolve(), True)  # (as saving it in the editor does)
        return path

    def in_hours(hours: int) -> dt.datetime:
        """A whole hour later today or tomorrow: none of these times comes while the proof runs."""
        return (dt.datetime.now() + dt.timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)

    soon, later, last = in_hours(3), in_hours(6), in_hours(12)

    def let_go(path):
        path.with_suffix(".go").write_text("")

    def bar(text: str, timeout=STARTED):
        qtbot.waitUntil(lambda: win.running_flows.text() == text, timeout=timeout)

    def outline(row) -> QRect:
        """The row, from its icon to the end of its text, in the window's pixels: clear of the rows next to it."""
        rects = [label.contentsRect().translated(win.mapFromGlobal(label.mapToGlobal(QPoint(0, 0))))
                 for label in row.labels]
        words = rects[-1].left() + row.labels[-1].fontMetrics().horizontalAdvance(row.says)
        return QRect(QPoint(rects[0].left() - 26, rects[0].top() + 3), QPoint(words, rects[0].bottom() - 3))

    def shoot(caption: str, *marked: str, bar_too=False):
        """Open the list with a click, shoot it with each flow of `marked` outlined, and leave it open."""
        popup = open_list(win, qtbot)
        found = rows(popup)
        p.shot(popup, caption, over=win, badges=True, zoom=[popup, win.running_flows],
               highlight=[win.running_flows] * bar_too + [outline(the_row(found, name)) for name in marked])
        return popup, found

    # --- 1. nothing, then your case (RF-2, RF-3) ----------------------------------------------------------------------
    p.step("Open the editor with no flow running or scheduled, and look at the bottom left.")
    bar("No flows running or scheduled")
    p.shot(win, "① Nothing runs and nothing is scheduled: the bar says so.", highlight=[win.running_flows],
           badges=True, zoom=win.running_flows)
    p.check("① The bar says “No flows running or scheduled” (RF-3)",
            win.running_flows.text() == "No flows running or scheduled")

    p.step(f"Schedule two flows, price_list (each day at {soon:%H:%M}) and archive_files (each day at {later:%H:%M}). "
           "The scheduler service is off. Click the bar.")
    flow("price_list", {"cron": f"0 {soon.hour} * * *"})
    archive = flow("archive_files", {"cron": f"0 {later.hour} * * *"})
    bar("2 scheduled", SOON)
    popup, found = shoot("Your case: nothing runs, and ① the bar counts the two scheduled flows. The scheduler service "
                         "is off, so ② and ③ say that instead of a time that would not come.",
                         "archive_files", "price_list", bar_too=True)
    p.check("① The bar said “2 scheduled” within 3 seconds, without a click (RF-3, RF-4)",
            win.running_flows.text() == "2 scheduled")
    p.check("② ③ Both flows are listed under Waiting, and say that the scheduler service is off, with no time (RF-2)",
            [(row.under, row.name, row.says) for row in found] == [
                ("Waiting", name, "scheduler service off") for name in ("archive_files", "price_list")])
    popup.close()

    with scheduler_service(win, qtbot):
        # --- 2. the service on (RF-2) ---------------------------------------------------------------------------------
        p.step("Turn the scheduler service on, and click the bar again.")
        qtbot.waitUntil(win.scheduler_on, timeout=STARTED)
        qtbot.wait(SOON)
        popup, found = shoot("Each scheduled flow has the grey clock and its next run, ① and ②; the soonest is first.",
                             "price_list", "archive_files")
        p.check(f"① ② Each says its next run: price_list at {soon:%H:%M}, archive_files at {later:%H:%M}, the soonest "
                "first (RF-2)", [(row.name, row.says, row.kind) for row in found] == [
                    (name, f"next run {at:%Y-%m-%d %H:%M:%S}", "schedule")
                    for name, at in (("price_list", soon), ("archive_files", later))])
        popup.close()

        # --- 3. the three ways to start a flow, and one that waits for its turn (RF-1, RF-2) --------------------------
        p.step("Now start three flows, each in its own way: nightly by its schedule, stock_check from a terminal "
               "(taskloom run), and daily_sales with ▶ Run now. A fourth, monthly, is due too, but this computer runs "
               "one scheduled flow at a time (a setting). Click the bar.")
        nightly = flow("nightly", {"every": "60 minutes"})  # (its first run: once the service sees it)
        qtbot.waitUntil(lambda: running_run(win, nightly) is not None, timeout=STARTED)
        monthly = flow("monthly", {"every": "60 minutes"})
        stock = flow("stock_check")
        terminal = start_elsewhere(win, stock)
        try:
            qtbot.waitUntil(lambda: running_run(win, stock) is not None, timeout=STARTED)
            daily = flow("daily_sales", {"cron": f"0 {last.hour} * * *"})
            tab = open_flow(win, monkeypatch, daily)
            QTest.mouseClick(run_now_button(win), Qt.LeftButton)
            bar("3 running · 3 scheduled")
            qtbot.wait(SOON)
            popup, found = shoot("① counts both. Running now: ② daily_sales has the play sign (from the editor), ③ "
                                 "stock_check has >_ (from a terminal), ④ nightly has the clock (its schedule). "
                                 "Waiting, in grey: ⑤ monthly waits for its turn, since when.",
                                 "daily_sales", "stock_check", "nightly", "monthly", bar_too=True)
            running = [row for row in found if row.under == "Running now"]
            p.check("② ③ ④ Each running flow has the icon of how it was started: the editor, a terminal, its schedule "
                    "(RF-1)", [(row.name, row.kind) for row in running] == [
                        ("daily_sales", "editor"), ("stock_check", "terminal"), ("nightly", "schedule")])
            p.check("Each says since when it runs, and its run's number (RF-1)",
                    all(re.match(r"running since \d\d:\d\d:\d\d \(run #\d+\)", row.says) for row in running))
            p.check("② daily_sales runs and is scheduled too: it has one row, with its next run, and is counted as "
                    "running only (RF-2, RF-3)", [row.name for row in found].count("daily_sales") == 1
                    and re.search(rf"next run {WHEN}$", the_row(found, "daily_sales").says)
                    and win.running_flows.text() == "3 running · 3 scheduled")
            p.check("⑤ monthly is under Waiting, and says since when it waits for its turn (RF-2)",
                    the_row(found, "monthly").under == "Waiting" and re.fullmatch(
                        r"waiting for its turn since \d\d:\d\d:\d\d", the_row(found, "monthly").says))
            tip = win.running_flows.toolTip()
            p.text("What the bar says when the mouse is on it", tip)
            p.check("It says what the list holds: the flows of this computer, not those scheduled on a server (RF-3)",
                    "on this computer" in tip and "Not those scheduled on a server" in tip)

            # --- 4. it changes while it is open (RF-4) ----------------------------------------------------------------
            p.step("Leave the list open. The run of the terminal ends.")
            let_go(stock)
            qtbot.waitUntil(lambda: running_run(win, stock) is None, timeout=STARTED)
            qtbot.waitUntil(lambda: "stock_check" not in [row.name for row in rows(popup)], timeout=SOON)
            p.shot(popup, "The list is still open, and stock_check is gone from it. ① The bar counts one less.",
                   over=win, highlight=[win.running_flows], badges=True, zoom=[popup, win.running_flows])
            p.check("① Within 3 seconds, without a click, the open list and the bar no longer have stock_check (RF-4)",
                    popup.isVisible() and win.running_flows.text() == "2 running · 3 scheduled")
            popup.close()

            # --- 5. flows that cannot run (RF-2) ----------------------------------------------------------------------
            p.step("Delete the file archive_files.yaml, and write a schedule in price_list.yaml that does not exist. "
                   "Click the bar.")
            archive.unlink()
            flow("price_list", {"cron": "every day at ten"})
            qtbot.wait(SOON)
            popup, found = shoot("① The file of archive_files is gone, and ② price_list has a mistake in its file. "
                                 "Both are still listed, so you see that they will not run.",
                                 "archive_files", "price_list")
            p.check("① archive_files says that its file is gone (RF-2)",
                    the_row(found, "archive_files").says == "its file is gone")
            p.check("② price_list says that its file has a mistake (RF-2)",
                    the_row(found, "price_list").says == "mistake in its file: the scheduler service cannot run it")
            p.text("What the row of price_list says when the mouse is on it",
                   re.sub("<[^>]*>", "", the_row(found, "price_list").labels[-1].toolTip()))
            popup.close()

            # --- 6. dark (RF-1, RF-2) ---------------------------------------------------------------------------------
            p.step("Choose the dark theme (Tools > Settings… > Theme: Dark, Save), and click the bar.")
            choose_theme(p, win, "Dark")
            popup, found = shoot("The same list in the dark theme: ① and ② run, in full colour; ③ waits, in grey.",
                                 "daily_sales", "nightly", "monthly")
            p.check("The editor is dark, and the icons are the same: ① the play sign, ② the clock (RF-1)",
                    win.palette().color(QPalette.Window).lightness() < 128
                    and [the_row(found, name).kind for name in ("daily_sales", "nightly", "monthly")]
                    == ["editor", "schedule", "schedule"])

            # --- 7. choose a flow -------------------------------------------------------------------------------------
            p.step("Click nightly in the list.")
            label = the_row(found, "nightly").labels[0]
            QTest.mouseClick(popup.childAt(label.mapTo(popup, label.rect().center())), Qt.LeftButton)
            qtbot.waitUntil(lambda: win.current is not tab, timeout=10_000)
            p.shot(win, "① nightly is open, in its own tab.", highlight=[tab_rect(win, win.tabs.currentIndex())],
                   badges=True)
            p.check("① The list closed and nightly.yaml is the open flow",
                    not popup.isVisible() and win.current.doc.path == nightly.resolve())
        finally:
            for path in (nightly, monthly, stock, tmp_path / "daily_sales.yaml"):
                let_go(path)
            stop_elsewhere(terminal)
            qtbot.waitUntil(lambda: not any(t.running for t in win.tabs_list()), timeout=STARTED)
            qtbot.waitUntil(lambda: running_run(win, monthly) is None and running_run(win, nightly) is None,
                            timeout=STARTED)
