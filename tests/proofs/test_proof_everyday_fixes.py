"""Proof: what was found wrong while the last release was built, mended: a run keeps every line it printed, a drive that
does not answer holds up nothing, the Table Stylizer opens whatever a file holds, a tab shows a run whoever started it,
and two refusals say what to do. See README.md here."""

import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QLabel, QMessageBox, QPlainTextEdit

from proofs.conftest import choose, right_click
from proofs.test_proof_editor_runs import tab_rect
from proofs.test_proof_failure_inputs import finished, press_run_now
from proofs.test_proof_field_undo import tmp_path
from proofs.test_proof_panels_in_context import bottom
from proofs.test_proof_preview_long_error import in_window
from taskloom.history import History
from tests import test_scheduled_files_out_of_reach
from tests.flow_list import rows, the_row
from tests.test_everyday_fixes import (HEAD, REST, SOON, chain, let_end, on_the_parameters_panel, received,
                                       running_run, sells, shows_running, soon_shows_ended, soon_shows_running,
                                       told_to_run_from, validated, waiting_flow)
from tests.test_find_bar import where
from tests.test_lines import tab_icon_is
from tests.test_log_in_context import all_blocks
from tests.test_log_runs_from_elsewhere import going
from tests.test_loop_container import python
from tests.test_paths_editor_editing import menu, taskloom
from tests.test_paths_editor_running import MANUAL, eventually, write_blocks
from tests.test_printed_lines_kept import in_a_terminal
from tests.test_running_flows_bar import next_yearly, scheduled, service_on
from tests.test_scheduled_files_out_of_reach import ANSWERS, CANNOT, bad_path, clocked, rows_say, shown_text
from tests.test_stylizer_form_any_number import (CHECKED, NO_COLOUR, OWN, colour_buttons, one, saved_settings, says,
                                                 shows)
from tests.test_table_stylizer_editor import flow, open_rule, opened, pick_colour, rule_box, table_settings

drive = test_scheduled_files_out_of_reach.drive
assert drive, tmp_path  # (fixtures these proofs use: a drive that can stop answering, and a folder that names nobody)

REAL_WARNING = QMessageBox.warning  # (the win fixture answers message boxes itself: here you see them)
ASKED = ("Add them to 8d [what was found wrong while the last release was built, beside its own work]. — A for all the "
         "rest [of the questions on it].")

# Prints `lines` lines at once (without end, when that is no number), and notes outside Taskloom when it began and what
# it printed; it goes on until the file `done` is there.
PRINTS = """import itertools, os, time
began = time.time()
with open('printed.txt', 'ab', buffering=0) as printed:
    for i in itertools.count(1):
        if i > {lines} or os.path.exists('done') or time.time() > began + 120:
            break
        print(f'order {{i}} loaded')
        printed.write(f'order {{i}} loaded\\n'.encode())
with open('began.txt', 'w') as file:
    file.write(repr(began))
while not os.path.exists('done') and time.time() < began + 120:
    time.sleep(0.05)
"""


def prints(folder: Path, name: str, lines) -> Path:
    """A flow in a folder of its own, whose block load_orders prints."""
    (folder / name).mkdir()
    code = PRINTS.format(lines=lines)
    return write_blocks(folder / name / f"{name}.yaml", {"start": MANUAL, "load_orders": python(code, (), (), x=250)},
                        ["start.start -> load_orders.after"])


def printed_by(flow_file: Path) -> list[str]:
    noted = flow_file.parent / "printed.txt"
    return noted.read_text().split("\n")[:-1] if noted.exists() else []


def kept(win, run: int) -> list[str]:
    """The lines load_orders printed that Run history has of a run."""
    with closing(History(win.home.history_db)) as history:
        return [entry["message"] for entry in history.logs(run) if entry["message"].endswith(" loaded")]


def running(win) -> int:
    """The run in progress."""
    with closing(History(win.home.history_db)) as history:
        (run,) = history.running()
    return run["id"]


def ended_as(win, run: int) -> str:
    with closing(History(win.home.history_db)) as history:
        return history.run(run)["status"]


def journal_mode(win) -> str:
    """How Run history's file takes what is written, read without changing it ("wal": no wait for the disk at each
    line)."""
    with closing(sqlite3.connect(f"{win.home.history_db.as_uri()}?mode=ro", uri=True)) as db:
        return db.execute("PRAGMA journal_mode").fetchone()[0]


def within(promised: str, took: float, fails: float) -> str:
    """How a time that was promised is said beside the one measured."""
    return (f"promised: {promised}; measured here: {took:.1f} s; the test fails above {fails:.1f} s only, because a "
            "test computer can pause")


def test_a_run_keeps_every_line_it_printed(proof, win, qtbot, tmp_path):
    p = proof("A run keeps every line it printed, also when it is stopped or killed", ASKED)
    p.idea("What a block prints is in Run history within a second of being printed, in order, however much it prints "
           "at once.")
    p.idea("A run that ends, is stopped or is killed keeps all it printed until then. Only a power cut may lose the "
           "last lines.")
    p.idea("Before, 9,000 lines printed at once took 40 to 60 seconds on Windows to be there; and with your own Python "
           "environment, the lines that still waited were lost when the run was stopped or killed.")
    p.why_simplest("Each line is in Run history before the code that printed it goes on, one after the other, as "
                   "before. It only does not wait any more until the disk itself has it; the end of the block does "
                   "that for all its lines at once.")
    p.alternative("Wait for the disk at each line, as before", "Not even a power cut would lose one, but 9,000 lines "
                  "took 40 to 60 seconds on Windows.")
    p.alternative("Write the lines that wait together, some times a second", "Quick too, but a run that is killed "
                  "would lose those that still wait.")
    p.alternative("Keep only the last lines of a long print", "Quick too, but the line you look for may be gone.")
    p.fits("The Log, Run history and the terminal show the same lines as before.")

    p.step("▶ Run now on a flow whose block prints 9,000 lines at once and then goes on.")
    many = prints(tmp_path, "many_orders", 9_000)
    tab = win.open_flow(many)
    press_run_now(win)
    began, wal = many.parent / "began.txt", win.home.history_db.with_name(win.home.history_db.name + "-wal")
    wal_seen = []  # when that file was first there: SQLite has it only while the history file is in WAL mode

    def printed():
        if not wal_seen and wal.exists():
            wal_seen.append(time.time())
        return began.exists() and began.read_text() != ""

    qtbot.waitUntil(printed, timeout=60_000)
    mode = journal_mode(win)  # (before running(win): opening Run history puts the file in WAL mode)
    run = running(win)
    there = eventually(qtbot, lambda: len(kept(win, run)) == 9_000, 30_000)
    start = float(began.read_text())
    took = time.time() - start
    p.text("How long it took", f"9,000 lines printed at once: all in Run history {took:.1f} s after the block began to "
                               "print, while the run went on")
    kept_all = there and took < 10 + 0.9 and kept(win, run) == [f"order {i} loaded" for i in range(1, 9_001)]
    why = (f". Printing ended {began.stat().st_mtime - start:.1f} s after it began; the history file's journal mode "
           f"was then {mode}, and its -wal file was "
           + (f"first seen {wal_seen[0] - start:+.1f} s from that beginning" if wal_seen else "never seen until then"))
    p.check(f"All 9,000 are there, in order. From the first on: {within('10 s', took, 10 + 0.9)} (FX-1)"
            + ("" if kept_all else why), kept_all)
    (many.parent / "done").write_text("")
    finished(qtbot, tab, 1)

    p.step("▶ Run now on a flow that prints line after line, and Stop while it does.")
    on_and_on = prints(tmp_path, "endless_orders", 10**9)
    tab = win.open_flow(on_and_on)
    press_run_now(win)
    qtbot.waitUntil(lambda: len(printed_by(on_and_on)) > 300, timeout=60_000)
    printed = printed_by(on_and_on)
    stop = next(w for w in win.stop_action.associatedObjects() if isinstance(w, QAbstractButton))
    QTest.mouseClick(stop, Qt.LeftButton)
    stopped = finished(qtbot, tab, 1)
    win.bottom_tabs.setCurrentWidget(win.log)
    QTest.qWait(500)
    p.shot(win, "① The Log of the stopped run ends with the last line that Run history has of it, and then says that "
                "the run was cancelled.", highlight=[win.log.text], badges=True, zoom=bottom(win, win.log, lines=14))
    lines = kept(win, stopped)
    ends = win.log.text.toPlainText().strip().split("\n")[-2:]
    p.check("① The Log's last two lines say so", ends[0].endswith(lines[-1]) and ends[1].endswith("cancelled"))
    p.check("Every line it had printed when you pressed Stop is in Run history, in order (FX-2)",
            lines[:len(printed)] == printed and ended_as(win, stopped) == "cancelled")

    p.step("Run the same flow in a terminal, and end its process at once, as when the computer runs out of memory.")
    (on_and_on.parent / "printed.txt").unlink()
    process = in_a_terminal(win.home, on_and_on)
    try:
        qtbot.waitUntil(lambda: len(printed_by(on_and_on)) > 300, timeout=60_000)
        killed = running(win)
    finally:
        process.kill()
        process.wait(30)
    QTest.qWait(500)
    printed, lines = printed_by(on_and_on), kept(win, killed)
    p.text("After it was killed. The block notes each line in a file of its own just after it prints it, so Run "
           "history may have one more",
           f"noted by the block: {len(printed):,} lines, the last “{printed[-1]}”\n"
           f"in Run history:     {len(lines):,} lines, the last “{lines[-1]}”")
    p.check("Every line it had printed is in Run history (FX-2)", lines[:len(printed)] == printed)


def list_open(p, win, then):
    """Click the bar at the bottom left, and then(the open list, its rows)."""
    p.while_open(lambda: QTest.mouseClick(win.running_flows, Qt.LeftButton), lambda popup: then(popup, rows(popup)))


def row_rect(win, row) -> QRect:
    """A row of the open list, from its name to the end of its text, in the window's pixels."""
    name, says = row.labels[0], row.labels[-1]
    at = name.mapToGlobal(QPoint(0, 6)) - win.mapToGlobal(QPoint(0, 0))
    width = says.mapToGlobal(QPoint(0, 0)).x() - name.mapToGlobal(QPoint(0, 0)).x()
    return QRect(at.x(), at.y(), width + says.fontMetrics().horizontalAdvance(row.says) + 8, name.height() - 12)


def test_a_scheduled_flow_out_of_reach_holds_up_nothing(proof, win, qtbot, tmp_path, drive):
    p = proof("A scheduled flow whose file cannot be read holds up neither the editor nor the other flows", ASKED)
    p.idea("While the drive with a scheduled flow does not answer, the editor goes on answering you, and the list of "
           "running and scheduled flows says of that flow: cannot be read now. Once the drive answers, its next run "
           "is there again.")
    p.idea("A flow scheduled at a path that no file can have is listed as cannot be read, with why. The other "
           "scheduled flows run as if it were not there.")
    p.idea("Before, the window froze for as long as the drive did not answer, and one flow with such a path kept every "
           "other scheduled flow from starting.")
    p.why_simplest("Each file is read beside the window, not by it. Where the window waits for what the files say, it "
                   "waits a short time, once for all of them.")
    p.alternative("Read one file after the other, and wait a short time for each", "With ten flows on that drive, ten "
                  "short times are a long one, every two seconds.")
    p.alternative("Leave such a flow out of the list", "You would think that it is not scheduled.")
    p.fits("The flow stays scheduled: nothing is taken off the list.")
    p.note("A flow of that drive that is open in a tab may still make the window wait.")
    p.note("The drive here is a folder that stands for a network drive: once it stops answering, Taskloom waits for "
           "whatever it asks of that folder.")
    p.step("Three flows are scheduled: daily_orders on this computer, stock_report on a drive, and bad, whose path in "
           "the list of scheduled flows holds a character that no path can have. The drive stops answering.")
    scheduled(win, tmp_path / "daily_orders.yaml")
    scheduled(win, drive.folder / "stock_report.yaml")
    bad = bad_path(tmp_path, "a NUL character")
    win.home.set_scheduled(bad, True)
    with service_on(win):
        assert rows_say(win, qtbot, ("daily_orders", "stock_report"), f"next run {next_yearly()}", 15_000)
        with clocked() as longest:
            drive.stop_answering()
            assert rows_say(win, qtbot, ("stock_report",), CANNOT, 15_000)

        def out_of_reach(popup, found):
            by = {name: the_row(found, name) for name in ("daily_orders", "bad", "stock_report")}
            p.shot(popup, "Click the bar at the bottom left. ① The flow on this computer has its next run. ② The flow "
                          "with the impossible path cannot be read: its path is to be corrected. ③ The flow on the "
                          "drive that does not answer cannot be read now.", over=win,
                   highlight=[row_rect(win, row) for row in by.values()], badges=True, zoom=[popup])
            p.check("It says so of the two, and the third has its next run (FX-3, FX-4)",
                    CANNOT in by["stock_report"].says and "cannot be read" in by["bad"].says
                    and "correct its path" in by["bad"].says and "next run" in by["daily_orders"].says)
            why = shown_text(by["bad"].tips)
            p.text("The mouse on the row of bad says why (the character that no path can have may show as a small box)",
                   why)
            p.check("It says what is wrong with that path (FX-4)", re.search("(?i)null", why))

        list_open(p, win, out_of_reach)
        p.check("The longest time that the window did not answer, from when the drive stopped answering until the list "
                f"said so: {within('0.5 s', longest[0], ANSWERS)} (FX-3)", longest[0] <= ANSWERS)

        p.step("Tools → Check flows…")
        p.while_open(menu(win, "Check flows…").trigger, lambda dialog: checked(p, win, qtbot, dialog))

        p.step("The drive answers again.")
        drive.answer()
        p.check("stock_report has its next run again (FX-3)",
                rows_say(win, qtbot, ("stock_report",), f"next run {next_yearly()}", 15_000))


def checked(p, win, qtbot, dialog):
    """The Check flows window, once it says something of all three."""
    text = dialog.findChild(QPlainTextEdit)
    assert eventually(qtbot, lambda: text and all(name in text.toPlainText() for name in (
        "daily_orders.yaml: OK", "stock_report.yaml", "bad.yaml")), 15_000), text and text.toPlainText()
    qtbot.wait(500)
    p.shot(dialog, "Check flows… says the same: ① daily_orders is OK, ② the drive of stock_report does not answer, and "
                   "③ what is wrong with the path of bad, and what to do.", over=win, badges=True, zoom=[dialog],
           highlight=[[(text, words) for words in lines] for lines in (
               ["daily_orders.yaml: OK"], ["stock_report.yaml", "does not answer"],
               ["bad.yaml", "null character", "Take its line out", "nightly.yaml"])])
    said = text.toPlainText()
    p.check("It says all this, and of the two that they cannot be read (FX-3, FX-4)",
            said.count("cannot be read") == 2 and all(words in said for words in (
                "daily_orders.yaml: OK", "does not answer", "null character", "Take its line out of scheduled.yaml")))


def test_the_stylizer_shows_what_the_file_holds_and_gives_its_own_colour_back(proof, win, tmp_path, monkeypatch):
    p = proof("The Table Stylizer opens with any number in the file, and says what a box cannot show", ASKED)
    p.idea("Whatever a flow file written by hand holds, the Table Stylizer's form opens. A value that a box cannot "
           "show stays in the file as you wrote it, and the box says so until you type another.")
    p.idea("“Back to Taskloom's own look” on a colour of a colour scale puts Taskloom's own colour back there.")
    p.idea("Before, the form did not open when a number in the file was larger than a box can hold, a padding written "
           "true showed as “0 px, every side”, and “Back to Taskloom's own look” did nothing on a colour scale.")
    p.why_simplest("The box keeps its place in the form and shows the value as the file has it. Nothing in the file "
                   "changes before you type a number.")
    p.alternative("Put the nearest number that the box can show", "The form would look right, and the next save would "
                  "write a number that you never typed.")
    p.alternative("Show the settings as text instead of the form", "One odd number would take all the other settings "
                  "of the form away from you.")
    p.fits("A value that the form can show looks as it did.")
    monkeypatch.setenv("TASKLOOM_HOME", str(win.home.root))
    p.step("Open a flow file in which someone wrote, by hand, a text size of 2147483648 and a padding of true for the "
           "table. Click its Table Stylizer.")
    sides = {f"padding_{side}": True for side in ("top", "right", "bottom", "left")}
    config = {"table": {"size": 2147483648, **sides}, "columns": {"rows": {}},
              "rules": [{"columns": ["rows"], "kind": "colour_scale", "colours": ["#305496", "#ffffff", "#c65911"]}]}
    path = flow(tmp_path / "report.yaml", CHECKED, config, after_checks=True)
    tab = opened(win, path)
    win.resizeDocks([win.inspector], [560], Qt.Horizontal)
    QTest.qWait(300)
    size = one(table_settings(win, "Font:"), QAbstractSpinBox)
    padding = one(table_settings(win, "Padding:"), QAbstractSpinBox)
    win.properties.ensureWidgetVisible(padding, 0, 200)  # (you scroll there)
    QTest.qWait(200)
    p.shot(win, "The form is there. ① The text size shows what the file holds, 2147483648, and ② the padding too, "
                "true.", highlight=[size.parentWidget(), padding.parentWidget()], badges=True,
           zoom=around(win, size, padding))
    p.check("The text size's box names 2147483648 (FX-5)", "2147483648" in says(win, size))
    p.check("The padding names true, and does not read “0 px, every side” (FX-10)",
            "true" in says(win, padding).lower())

    p.step("Click the rule in the list of rules: a colour scale of your own, blue to white to orange.")
    open_rule(win, 0)

    def buttons() -> list:
        return [one(colour_buttons(lambda: [rule_box(win)]), QAbstractButton, f"{place} colour") for place in OWN]

    win.properties.ensureWidgetVisible(rule_box(win))  # (you scroll there)
    QTest.qWait(200)
    p.shot(win, "Before: ① the lowest, the middle and the highest colour are the ones in the file.",
           highlight=[buttons()], badges=True, zoom=[rule_box(win)])
    p.check("① They are those of the file", [shows(b)[2] for b in buttons()] == config["rules"][0]["colours"])
    p.step("On each of the three colour buttons: Back to Taskloom's own look (no colour set). Then Save.")
    for i in range(3):
        pick_colour(buttons()[i], NO_COLOUR)
    win.properties.ensureWidgetVisible(rule_box(win))
    QTest.qWait(200)
    p.shot(win, "After: ① Taskloom's own red, yellow and green are in their places.", highlight=[buttons()],
           badges=True, zoom=[rule_box(win)])
    p.check("① They are Taskloom's own (FX-6)", [shows(b)[2] for b in buttons()] == list(OWN.values()))
    menu(win, "Save").trigger()
    saved = saved_settings(path)
    p.check("The saved file has Taskloom's own three colours (FX-6)",
            saved["rules"][0]["colours"] == list(OWN.values()))
    p.check("And the text size and the padding are in it as they were written (FX-5, FX-10)",
            json.dumps(saved["table"]) == json.dumps(config["table"]) and tab is win.current)


def around(win, first, last) -> QRect:
    """The rows of the form from one box to another, for a close-up."""
    top, bottom_ = in_window(win, first), in_window(win, last)
    form = in_window(win, win.properties)
    return QRect(form.left(), top.top() - 60, form.width(), bottom_.bottom() - top.top() + 130)


def test_a_tab_shows_a_run_started_in_a_terminal(proof, win, qtbot, tmp_path):
    p = proof("A tab shows a run of its flow, whoever started it", ASKED)
    p.idea("The icon of a flow's tab turns while a run of that flow goes: one of yours, of the scheduler service, of "
           "a terminal or of another editor window. Within 3 seconds of its end the icon says how it ended.")
    p.idea("Before, the icon turned only for a run that you started in that window.")
    p.why_simplest("The editor already looks at Run history every two seconds, for the bar at the bottom left, the "
                   "Log and the canvas. The tabs' icons now go by what it finds there too.")
    p.alternative("Let each run tell the editors that are open", "A run would have to find every editor window; one "
                  "that is killed could not say that it ended.")
    p.fits("The icons are the same as for a run of your own.")
    p.step("Open two flows, orders and stock, and look at stock. In a terminal: taskloom run orders.yaml")
    orders = waiting_flow(tmp_path / "orders.yaml")
    tab = win.open_flow(orders)
    win.open_flow(write_blocks(tmp_path / "stock.yaml", {"begin": MANUAL}, []))
    with going(win, orders, gates=("first",)):
        qtbot.waitUntil((tmp_path / "first.here").exists, timeout=60_000)
        soon_shows_running(win, qtbot, tab, "a run started in a terminal")
        took = time.time() - (tmp_path / "first.here").stat().st_mtime
        row = tab_rect(win, win.tabs.indexOf(tab))
        near = QRect(row.left(), row.top() - 8, 420, row.height() + 60)
        p.shot(win, "① The tab of orders has the turning circle: a run goes, though you started none here. The tab of "
                    "stock keeps the grey ring of a flow that has not run.", highlight=[row], badges=True, zoom=near)
        p.check("The icon shows the run, on that tab only. From the run's first block on: "
                f"{within('3 s', took, SOON)} (FX-7)",
                shows_running(win, tab) and not shows_running(win, win.current))
        p.step("The run ends.")
        let_end(orders)
        qtbot.waitUntil(lambda: running_run(win, orders) is None, timeout=60_000)
        ended = time.time()
        soon_shows_ended(win, qtbot, tab, orders, "success")
        took = time.time() - ended
        p.shot(win, "① Within 3 seconds the icon says that it went well.",
               highlight=[tab_rect(win, win.tabs.indexOf(tab))], badges=True, zoom=near)
        p.check(f"The icon says how it ended. From the run's end on: {within('3 s', took, SOON)} (FX-7)",
                tab_icon_is(win, tab, "success"))


def test_parameters_written_wrongly_say_the_line_and_how_to_write_it(proof, win, tmp_path, monkeypatch):
    p = proof("A parameter written wrongly by hand says on which line, and how to write it", ASKED)
    p.idea("A flow file whose params: is written wrongly opens. The Parameters panel and Validate say on which line "
           "it is wrong and show an example that you can paste. What the file holds there stays in it.")
    p.idea("Before, opening such a flow ended in “Something went wrong”, and Validate said neither on which line the "
           "parameter is nor how to write it.")
    p.why_simplest("One check gives the line, the reason and the example, and the panel, Validate and the terminal "
                   "all show it.")
    p.alternative("Guess what was meant and mend the file", "A wrong guess would change your file without a word.")
    p.alternative("Refuse to open the flow", "You could not mend it, or change anything else, in Taskloom.")
    p.fits("Parameters written rightly show as before.")
    path = tmp_path / "orders.yaml"
    wrong = HEAD + "params:\n  folder: {type: text, value: inbox}\n  rows: 5\n" + REST
    path.write_text(wrong, encoding="utf-8")
    p.text("The flow file: rows has a value, but not how it is meant", wrong)
    p.step("Open the flow file, and look at the Parameters panel. (The Log under it is made higher here, so that the "
           "table and the words below it fit in one picture.)")
    win.open_flow(path)
    win.resizeDocks([win.output], [430], Qt.Vertical)
    said = on_the_parameters_panel(win)
    message = next(label for label in win.parameters.findChildren(QLabel) if "line 6" in label.text())
    p.shot(win, "① The panel names the line and shows how to write it. ② The value 5 is kept, and folder, which is "
                "right, is as always.", highlight=[message, win.parameters.table], badges=True,
           zoom=[message, win.parameters.table])
    p.check("① The panel says line 6 and gives an example with rows (FX-8)",
            "line 6" in said and "rows: {type: int, value: 5}" in said)
    table = win.parameters.table
    p.check("② The table has folder with inbox, and rows with 5 (FX-8)",
            [(table.item(row, 0).text(), table.item(row, 3).text()) for row in range(table.rowCount())]
            == [("folder", "inbox"), ("rows", "5")])

    p.step("Press Validate.")
    with monkeypatch.context() as real:
        real.setattr(QMessageBox, "warning", REAL_WARNING)
        p.while_open(menu(win, "Validate").trigger, lambda box: (
            p.shot(box, "① Validate says the same.", over=win, highlight=[box], badges=True, zoom=[box]), box.accept()))
    said = validated(win)
    p.check("① Validate says line 6 too, with the same example (FX-8)",
            "line 6" in said and "rows: {type: int, value: 5}" in said)
    done = taskloom(win, "validate", path)
    p.text("taskloom validate orders.yaml, in a terminal", (done.stdout + done.stderr).strip())
    p.check("The terminal says it too (FX-8)", done.returncode != 0 and "line 6" in done.stdout + done.stderr
            and "rows: {type: int, value: 5}" in done.stdout + done.stderr)
    p.check("The file is as it was written (FX-8)", path.read_text(encoding="utf-8") == wrong)


def test_run_only_this_block_says_from_where_to_run(proof, win, qtbot, tmp_path):
    p = proof("Run only this block, refused, says from which block to run", ASKED)
    p.idea("Run only this block needs the results of the blocks before it. When one is old or missing, the refusal "
           "says so and names the block to run from. Where no one block can bring it all, it says to run the whole "
           "flow.")
    p.idea("Before, the refusal said only that nothing reached the input, and to run the whole flow or choose its "
           "inputs: not which block to run from.")
    p.why_simplest("Taskloom follows the connections back from the block to the nearest one from which running gives "
                   "it all it needs. So one more run is enough.")
    p.alternative("Run the blocks before it by itself", "They may send an email or change a table: you asked for one "
                  "block only.")
    p.fits("With an input at hand, Run only this block runs as before.")
    p.step("Run a flow: sales gives a number, clean and then report take it. Then change the number and run only "
           "sales. Now right-click report → Run only this block, with the same inputs.")
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "clean", "report")
    press_run_now(win)
    first = finished(qtbot, tab, 1)
    sells(tmp_path, 12)
    only = "Run only this block, with the same inputs"
    p.while_open(lambda: right_click(tab, "sales"), lambda box: choose(box, only))
    second = finished(qtbot, tab, 2)
    before = len(all_blocks(win))
    p.while_open(lambda: right_click(tab, "report"), lambda box: choose(box, only))
    qtbot.waitUntil(lambda: any(line.level == "ERROR" for line in all_blocks(win)[before:]), timeout=30_000)
    (said,) = [line.message for line in all_blocks(win)[before:] if line.level == "ERROR"]
    win.bottom_tabs.setCurrentWidget(win.log)
    QTest.qWait(300)
    log, lines, panel = win.log.text, win.log.text.toPlainText(), bottom(win, win.log, 4)
    how = ' ("Run from this block on" in its menu, or --from clean);'  # the line is longer than the window: two pictures

    def part(words: str) -> QRect:
        """Where the Log shows these words of the line, in the window's pixels."""
        place = where(log, lines.index(words), len(words))
        return place.translated(log.viewport().mapTo(win, QPoint(0, 0)))

    def close_up(words: str) -> QRect:
        """As wide as these words, from the Log's top."""
        return QRect(part(words).left(), panel.top(), part(words).width(), panel.height())

    p.shot(win, "The Log says why report cannot run by itself: clean still has what it made of the old number. It says "
                "what to do: run from clean.", highlight=[part("run from clean")],
           zoom=close_up(lines[lines.rindex("\n", 0, lines.index(said)) + 1:lines.index(how)]))
    log.horizontalScrollBar().setValue(log.horizontalScrollBar().maximum())
    p.shot(win, "The rest of that line, with the Log scrolled sideways to its end: how to run from clean, in its menu "
                "or in a terminal, and what else you can do.",
           highlight=[part(how.strip())], zoom=close_up(said[said.index(how) + 1:]))
    p.check("It names clean, the block to run from, and report did not run (FX-9)",
            told_to_run_from(tab, said) == "clean" and received(tmp_path, "report") == ["10"])

    p.step("The same in a terminal.")
    done = taskloom(win, "run", tab.doc.path, "--only", "report", "--inputs-from", second)
    p.text(f"taskloom run orders.yaml --only report --inputs-from {second}", (done.stdout + done.stderr).strip())
    p.check("It is refused there too, and says --from clean (FX-9)",
            done.returncode != 0 and "--from clean" in done.stdout + done.stderr)

    p.step("Do what it says: right-click clean → Run from this block on, with the same inputs.")
    p.while_open(lambda: right_click(tab, "clean"), lambda box: choose(box, "Run from this block on"))
    finished(qtbot, tab, 4)  # (the refused one is the third)
    p.check(f"report ran with the new number, 12, after run {first} had given it 10 (FX-9)",
            received(tmp_path, "report") == ["10", "12"])
