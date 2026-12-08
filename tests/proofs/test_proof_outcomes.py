"""Proof: how far a failed try got (stage 7b of the 2026-11-11 feedback: outcomes, RL-13 to RL-16). An email that may
already have been sent needs you, in purple, with what and when, and is sent again only when you say so; the Safe to
repeat box; Copy Files does only the rest after part of its work; API Request waits what the server asks after a 429,
and a POST answered 500 needs you. How proofs are written: README.md here."""

import contextlib
import datetime as dt
import os
import re
import time
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QGroupBox, QLabel, QMessageBox

from proofs.conftest import choose, menu_item, right_click
from proofs.test_proof_api_request import pick
from proofs.test_proof_line_failures import box_text, click_block, open_flow, press, settled
from proofs.test_proof_loop_failures import log_area, make_room, right_click_loop, scroll_log, tooltip
from proofs.test_proof_loop_failures import under as footer
from proofs.test_proof_run_output import setting
from tests.test_api_request import PROXY_VARIABLES, json_answer, serving, text_body
from tests.test_api_request import request as api_request
from tests.test_lines import wait_runs
from tests.test_outcomes_editor import ENOUGH, RETRY_BOX, SAFE_TIP, hovering_says, minutes, purple, safe_box
from tests.test_outcomes_hand import SOURCES, MailServer, Unreadable, copied, let_the_rest_be_copied
from tests.test_paths_editor_editing import flow_file

ASKED = ("On the outcomes design (2026-11-11): “yes, outcomes becoming a design concept on itself”. On 2026-12-03: "
         "“1. I am ok with A ... 4. Ok with your defaults” (one of those defaults: API Request waits 60 s for an answer "
         "when no Timeout is set). On 2026-12-06, about what a server answers: “A for both”, which means: when the "
         "server says how long to wait, Retry waits that long, never past the give-up time nor over 1 hour; and to a "
         "POST, only 429 and 503 mean that nothing was done.")
RUN_ON = "Run from this block on, with the same inputs"
RUN_ONLY = "Run only this block, with the same inputs"
LOOP = "each_region"
TO = "sales@example.com"
SUBJECTS = ["Sales north", "Sales south", "Sales east"]  # items 1 to 3
NEEDS_YOU = "needs you"


def sent(subject: str) -> str:
    """What the editor says may have happened to the email `subject`."""
    return f'the email "{subject}" to {TO} may already have been sent'


SOUTH = sent("Sales south")
RETRY = {"policy": "fixed", "delay": "1s", "max_attempts": 2}  # place_order's and book_delivery's own Retry
WAIT = 3  # the seconds the server asks place_order to wait (Retry-After), longer than Retry's 1 s


# --- the flows -------------------------------------------------------------------------------------------------------

def start(x: int, y: int) -> dict:
    return {"type": "trigger.manual", "ui": {"x": x, "y": y}}


def mail_flow(folder: Path) -> Path:
    """regions gives three subjects; the Loop each_region (one at a time) runs send, a Send Email to TO with that
    subject, through the connection mailer."""
    return flow_file(folder / "sales_emails.yaml", {
        "start_by_hand": start(0, 60),
        "regions": {"type": "logic.python", "config": {"inputs": [], "code": f"output = {SUBJECTS!r}"},
                    "ui": {"x": 230, "y": 60}},
        LOOP: {"type": "logic.loop", "config": {"at_the_same_time": 1}, "ui": {"x": 460, "y": 0}},
        "send": {"type": "email.send", "config": {"connection": "mailer", "to": [TO],
                                                  "message": "Here are this month's sales."},
                 "ui": {"x": 540, "y": 60}, "inside": LOOP},
    }, ["start_by_hand.start -> regions.after", "regions.output -> each_region.items",
        "each_region.item -> send.subject", "send.sent -> each_region.result"])


def orders_flow(folder: Path, base: str) -> Path:
    """look_up_stock (GET /stock) -> place_order (POST /orders) -> book_delivery (POST /deliveries); the two POSTs
    with a Retry of 2 attempts, 1 s apart."""
    return flow_file(folder / "orders.yaml", {
        "start_by_hand": start(0, 0),
        "look_up_stock": api_request(f"{base}/stock", x=240, y=0),
        "place_order": api_request(f"{base}/orders", text_body("paper, 10 boxes"), method="POST", x=480, y=0,
                                   retry=RETRY),
        "book_delivery": api_request(f"{base}/deliveries", text_body("order 1001"), method="POST", x=720, y=0,
                                     retry=RETRY),
    }, ["start_by_hand.start -> look_up_stock.after", "look_up_stock.status -> place_order.after",
        "place_order.status -> book_delivery.after"])


def files_flow(folder: Path) -> Path:
    """copy copies in/*.csv into out/."""
    return flow_file(folder / "copy_files.yaml", {
        "start_by_hand": start(0, 0),
        "copy": {"type": "files.copy", "config": {"source": "in/*.csv", "destination": "out/"},
                 "ui": {"x": 260, "y": 0}},
    }, ["start_by_hand.start -> copy.after"])


# --- doing it as you would -------------------------------------------------------------------------------------------

@contextlib.contextmanager
def answered_in_turn(*answers):
    """Meanwhile, each window that waits for your answer (a question), in turn, is given to the next of `answers`,
    which looks at it and answers it as you would. Yields the windows seen."""
    seen, errors = [], []

    def look():
        window = QApplication.activeModalWidget()
        if window is None or any(window is w for w in seen):
            return
        seen.append(window)
        try:
            assert len(seen) <= len(answers), f"a question not expected: {getattr(window, 'text', str)()}"
            answers[len(seen) - 1](window)
        except BaseException as e:  # raised again below
            errors.append(e)
        if window.isVisible():  # (or it would wait for an answer forever)
            window.close()

    timer = QTimer(interval=50)
    timer.timeout.connect(look)
    timer.start()
    try:
        yield seen
    finally:
        timer.stop()
    if errors:
        raise errors[0]


def button(box: QMessageBox, text: str):
    return next(b for b in box.buttons() if b.text().replace("&", "") == text)


def informative(box: QMessageBox) -> QLabel:
    """The second text of a message box, under its first."""
    return next(w for w in box.findChildren(QLabel) if w.text() == box.informativeText())


def rest_on_footer(qtbot, tab, block: str):
    """Rest the mouse on the line at the bottom of a block: its tooltip, once it shows."""
    viewport = tab.view.viewport()
    at = tab.view.mapFromScene(tab.scene.nodes[block].footer.sceneBoundingRect().center())
    QApplication.sendEvent(viewport, QHelpEvent(QEvent.ToolTip, at, viewport.mapToGlobal(at)))
    qtbot.waitUntil(lambda: tooltip() is not None, timeout=5_000)
    QTest.qWait(100)
    return tooltip()


def show_all(win):
    """Click Show all above the Log (shown while the Log shows one block's lines only)."""
    if win.log.clear_filter.isVisible():
        QTest.mouseClick(win.log.clear_filter, Qt.LeftButton)
        QTest.qWait(100)


def click_tab(win, tab):
    """Click a flow's tab, above the canvas."""
    bar = win.tabs.tabBar()
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(win.tabs.indexOf(tab)).center())
    QTest.qWait(100)
    assert win.current is tab, "the tab clicked is not the one shown"


def retry_group(win) -> QGroupBox:
    """Properties' box Retry and timeout, scrolled into view."""
    group = next(g for g in win.properties.widget().findChildren(QGroupBox)
                 if g.title() == RETRY_BOX and g.isVisible())
    win.properties.ensureWidgetVisible(group)
    QTest.qWait(100)
    return group


def combo_of(widget) -> QComboBox:
    return widget if isinstance(widget, QComboBox) else widget.findChild(QComboBox)


def run_lines(win, run_id: int) -> list[str]:
    """The Log's lines of run #run_id, from its first to its last."""
    lines = win.log.text.toPlainText().splitlines()
    first = next(i for i, line in enumerate(lines) if f"run #{run_id} · " in line)
    last = next(i for i, line in enumerate(lines)
                if i > first and re.search(rf"run #{run_id} (success|failed|cancelled)$", line))
    return lines[first:last + 1]


def said_at(lines: list[str], pattern: str) -> list[str]:
    """The hh:mm of each of `lines` matching `pattern`, whose group 1 is a time hh:mm:ss."""
    return [m.group(1)[:5] for line in lines if (m := re.search(pattern, line))]


def end(win, qtbot, closing: list):
    """After the proof (also one that failed half way): no run left going; the stand-ins closed."""
    for tab in win.tabs_list():
        if tab.running:
            win.stop(tab)
    try:
        qtbot.waitUntil(lambda: not any(tab.running for tab in win.tabs_list()), timeout=30_000)
    finally:
        for close in reversed(closing):
            close()


# --- the proof -------------------------------------------------------------------------------------------------------

def test_what_may_already_have_happened_needs_you_and_is_done_again_only_when_you_say(proof, win, qtbot, tmp_path,
                                                                                      monkeypatch, request):
    p = proof("What may already have happened needs you, and is done again only when you say so", ASKED)
    p.idea("A block that changes something outside now says how far a failed try got: nothing done, part done (and "
           "which part), or may have happened. Those blocks are Send Email, the Files blocks (Copy, Move, Delete), API "
           "Request with POST, PUT, PATCH or DELETE, Run Query when it writes, and the SSH ones. Nothing done is tried "
           "again freely; part done goes on with the rest only; may have happened is never done again by itself.")
    p.idea("Such a block, when nothing handles its error, ends needs you: purple on the canvas, with what may have "
           "happened and when; the Log says it once, and the run fails. When you run it again by hand (Run only this "
           "block, Run from this block on, or Carry on on a Loop), one question comes first, naming each with what "
           "and when: Yes does it again, No leaves it needing you and runs the rest, Cancel runs nothing.")
    p.idea("Safe to repeat, in a block's Retry and timeout box, is for work that does no harm done twice: a try that "
           "may have happened is then tried again like one that did nothing. API Request: a 429 or a 503 means "
           "nothing was done, and Retry waits what the server asks (at most 1 hour); a POST answered with another "
           "status from 500 to 599 may have been carried out, so it needs you. With no Timeout set, API Request "
           "gives up on a server that sends nothing for 60 s.")
    p.why_simplest("Three outcomes are all a retry needs to know, and each block tells its own from what it saw: an "
                   "email whose message went out but whose answer never came, the files it copied one by one, the "
                   "status a server answered. Retry, the Loop's rounds and running by hand all read the same three, "
                   "so each decides the same way.")
    p.why_simplest("Needs you is a status like failed, with its own colour: nothing else changes in how a run ends. "
                   "The question comes only when you run by hand something that may already have happened; the rest "
                   "runs as before, without a question.")
    p.alternative("Try every failed try again, as before",
                  "An email whose answer was lost would go out twice, an order would be placed twice: what you asked "
                  "to stop.")
    p.alternative("Never try again a block that changes something outside",
                  "A mail server that refused before it took anything, or a server saying 429 (too many requests), "
                  "would end the run though nothing happened and trying again is safe.")
    p.alternative("Ask during the run, in a window, whether to send it again",
                  "A scheduled run has nobody to ask, and a run would wait on a window. The run ends with needs you, "
                  "and the question waits until you run it again by hand.")
    p.alternative("Copy every file again after a failure",
                  "The files already copied would be copied again, and with Overwrite off the block would fail on "
                  "its own copies. It keeps track of each file, so it does only the rest.")
    p.fits("The question comes in the editor where you already choose how to run again: after Carry on on a Loop, "
           "or from Run only this block and Run from this block on. Cancel is its default, so Enter runs nothing.")
    p.fits("Safe to repeat sits beside Retry and Timeout, in the same box, and the flow file has it only when it is "
           "ticked. Run history, Load run state and taskloom run in a terminal say the same: a terminal run refuses "
           "to do such a try again until you add --repeat or --no-repeat.")

    folder = tmp_path / "flows"
    folder.mkdir()
    closing = []
    request.addfinalizer(lambda: end(win, qtbot, closing))
    mail = MailServer()
    closing.append(mail.close)
    (win.home.root / "connections.yaml").write_text(
        f"mailer:\n  kind: smtp\n  host: 127.0.0.1\n  port: {mail.port}\n  sender: taskloom@example.com\n",
        encoding="utf-8")
    log = win.log.text

    # --- 1: an email that may have been sent --------------------------------------------------------------------
    p.step("Open the flow sales_emails.yaml (File > Open…). regions gives three subjects; for each, one at a time, "
           "the Loop each_region runs send, a Send Email to sales@example.com with that subject.")
    p.note("For this proof, the Blocks list and the panels on the right are made narrower and the Log taller (their "
           "edges dragged), so that the canvas and the Log show more.")
    make_room(win)
    tab = open_flow(win, monkeypatch, mail_flow(folder))
    p.check("The flow opens", tab is not None and tab.doc.path.name == "sales_emails.yaml")

    p.step("Press ▶ Run now. The mail server takes the second email, Sales south, in full, then the connection drops "
           "before it says whether it got it.")
    p.note("The mail server is the proof's own, on this computer (the connection mailer): it takes Sales north, takes "
           "Sales south in full and then drops the connection without an answer, and takes every email after that. "
           "So Taskloom cannot know whether Sales south went out.")
    mail.plan = ["ok", "drop"]
    before = time.time()
    press(win, win.run_action)
    first = wait_runs(qtbot, tab, 1)
    settled(win, qtbot)
    after = time.time()
    sent_minutes = minutes(dt.datetime.fromtimestamp(before), dt.datetime.fromtimestamp(after))
    loop_box = tab.scene.nodes[LOOP]
    p.shot(win, "① each_region needs you: it is purple, and its bottom line says what may already have happened. ② "
                "Under send, ! 1 ✓ 1: one item needs you (Sales south), one was sent (Sales north). Sales east did not "
                "start: after an item that needs you, no new item starts.",
           highlight=[footer(win, tab, LOOP), footer(win, tab, "send")], badges=True, zoom=[LOOP])
    p.check(f"Run #{first} failed", tab.runs[0].status == "failed")
    p.check("① each_region shows needs you, painted in its purple, and says “needs you: the email "
            "\"Sales south\" to sales@…”",
            loop_box.status == NEEDS_YOU and purple(tab, LOOP) >= ENOUGH
            and loop_box.status_text.startswith('needs you: the email "Sales south"'))
    p.check("② Under send: ! 1 ✓ 1", "! 1" in tab.scene.nodes["send"].status_text
            and "✓ 1" in tab.scene.nodes["send"].status_text)
    p.check("The mail server took Sales north and Sales south in full, answered only Sales north, and got nothing "
            "for Sales east", mail.taken == SUBJECTS[:2] and mail.accepted == SUBJECTS[:1])

    p.step("Rest the mouse on the bottom line of each_region.")
    tip = rest_on_footer(qtbot, tab, LOOP)
    tip_text = tip.text()
    p.shot(tip, "Its tooltip says it in full: what may already have happened, the email “Sales south” to "
                "sales@example.com, and when (hh:mm). Under it, the Loop's error.")
    p.check("The tooltip says “needs you: " + SOUTH + " at hh:mm”, at the time it was sent",
            any(f"needs you: {SOUTH} at {t}" in tip_text.replace("&quot;", '"') for t in sent_minutes))
    tip.hide()

    lines = run_lines(win, first)
    show_all(win)
    start_at = log.toPlainText().index(f"run #{first} · ")
    by_send, by_loop = "[send] ERROR [item 2/3] needs you: ", "; no new item starts"
    scroll_log(win, by_send)
    p.shot(win, "The Log, with the time to the second: ① send says item 2 needs you: the email “Sales south” to "
                "sales@example.com may already have been sent at hh:mm:ss. ② each_region says the same of its item 2, "
                "and that no new item starts.",
           highlight=[log_area(win, [by_send], start_at, inset=4), log_area(win, [by_loop], start_at, inset=4)],
           badges=True, zoom=[log_area(win, [by_send, by_loop], start_at)])
    at_send = said_at(lines, rf"\[send\] ERROR \[item 2/3\] needs you: {re.escape(SOUTH)} at (\d\d:\d\d:\d\d)$")
    p.check("① send's line: “[item 2/3] needs you: " + SOUTH + " at hh:mm:ss”, at the time it was sent",
            len(at_send) == 1 and at_send[0] in sent_minutes)
    at_item = said_at(lines, rf"\[each_region\] ERROR \[item 2/3\] needs you: {re.escape(SOUTH)} "
                             rf"at (\d\d:\d\d:\d\d); no new item starts$")
    p.check("② each_region's line: “[item 2/3] needs you: " + SOUTH + " at hh:mm:ss; no new item starts”, at the "
            "same time", len(at_item) == 1 and at_item == at_send)
    p.check("The Log has no line of item 3", not [line for line in lines if "[item 3/3]" in line])

    # --- 2: the question; Cancel -----------------------------------------------------------------------------------
    p.step("Right-click each_region, at its top, and choose “Run from this block on, with the same inputs”. Taskloom "
           "asks whether to carry on: click Carry on. Then it asks about Sales south: click Cancel.")
    asked = []

    def carry_on(box):
        asked.append(box.text())
        p.shot(box, "① The Loop did not finish all its items: 1 of 3 done, 1 needs you, 1 not run. ② Carry on, the "
                    "default, runs only the items that did not finish.",
               highlight=[box_text(box), box.defaultButton()], badges=True)
        QTest.mouseClick(button(box, "Carry on"), Qt.LeftButton)

    def cancel(box):
        asked.append(box.text() + "\n" + box.informativeText())
        default = box.defaultButton()
        p.shot(box, "Before anything is sent: ① it names item 2, send, what may already have happened, when (hh:mm) "
                    "and in which run. ② Send it again? Yes does it again; No leaves it as needs you and runs the "
                    "rest; Cancel runs nothing. ③ Cancel is the default.",
               highlight=[box_text(box), informative(box), default], badges=True)
        QTest.mouseClick(button(box, "Cancel"), Qt.LeftButton)

    def run_from_the_loop(menu):
        p.shot(menu, "The menu of each_region: ① the item to choose.", over=win,
               highlight=[menu_item(menu, RUN_ON)], badges=True, zoom=[menu])
        choose(menu, RUN_ON)

    with answered_in_turn(carry_on, cancel) as questions:
        p.while_open(lambda: right_click_loop(tab, LOOP), run_from_the_loop)
    qtbot.wait(1000)  # (a run started late would have begun by now)
    p.check("Two questions were asked, the carry-on one, then the one about Sales south",
            len(questions) == 2 and len(asked) == 2)
    p.check("① The first counts the items: “each_region did not finish all its items in run #"
            f"{first}: 1 of 3 done, … 1 needs you, … 1 not run.”",
            f"each_region did not finish all its items in run #{first}: 1 of 3 done" in asked[0]
            and "1 needs you" in asked[0] and "1 not run" in asked[0])
    p.check(f"① The second names “Item 2 (send): {SOUTH} at hh:mm (run #{first}).”, at the time it was sent",
            any(f"Item 2 (send): {SOUTH} at {t} (run #{first})." in asked[1] for t in sent_minutes))
    p.check("② It asks “Send it again?”, saying what Yes, No and Cancel do; ③ Cancel is the default",
            'Send it again? Yes does it again; No leaves it as "needs you" and runs the rest; Cancel runs nothing.'
            in asked[1])
    p.check("Cancel ran nothing: no new run, and the mail server got no new connection",
            len(tab.runs) == 1 and not tab.running and mail.connections == 2)

    # --- 3: No ---------------------------------------------------------------------------------------------------
    p.step("Do the same again, and this time click No.")
    with answered_in_turn(lambda box: QTest.mouseClick(button(box, "Carry on"), Qt.LeftButton),
                          lambda box: QTest.mouseClick(button(box, "No"), Qt.LeftButton)) as questions:
        p.while_open(lambda: right_click_loop(tab, LOOP), lambda menu: choose(menu, RUN_ON))
    second = wait_runs(qtbot, tab, 2)
    settled(win, qtbot)
    show_all(win)
    lines = run_lines(win, second)
    start_at = log.toPlainText().index(f"run #{second} · ")
    scroll_log(win, f"run #{second} · ")
    east = "[item 3/3] sent 'Sales east'"
    p.shot(win, f"Run #{second}: ① each_region still needs you, in purple: Sales south was not sent again. ② The Log "
                "says so: needs you: … at hh:mm:ss (not run again), with the time of the first try; and on the next "
                "line, Sales east, item 3, was sent.",
           highlight=[footer(win, tab, LOOP), log_area(win, ["(not run again)", east], start_at, inset=4)],
           badges=True, zoom=[log_area(win, ["(not run again)", east], start_at)])
    p.check("Both questions were asked, and No answered", len(questions) == 2)
    p.check(f"Run #{second} failed, and ① each_region still needs you, in purple",
            tab.runs[-1].status == "failed" and loop_box.status == NEEDS_YOU and purple(tab, LOOP) >= ENOUGH)
    at_not_again = said_at(lines, rf"needs you: {re.escape(SOUTH)} at (\d\d:\d\d:\d\d) \(not run again\)")
    p.check(f"② The Log of run #{second} says “needs you: {SOUTH} at hh:mm:ss (not run again)”, with the time of "
            "the first try", at_not_again and all(t in sent_minutes for t in at_not_again))
    p.check(f"② The Log of run #{second} says send sent Sales east",
            any(f"[send] INFO {east} to {TO}" in line for line in lines))
    p.check("The mail server got Sales east only: Sales south was not sent again",
            mail.taken == [*SUBJECTS[:2], "Sales east"] and mail.accepted == ["Sales north", "Sales east"])

    # --- 4: Yes --------------------------------------------------------------------------------------------------
    p.step("Do it once more, and this time click Yes.")
    asked = []

    def yes(box):
        asked.append(box.text())
        p.shot(box, f"The same question, from run #{second}: ① Sales south, with the time it was first sent. Yes "
                    "sends it again.", highlight=[box_text(box)], badges=True)
        QTest.mouseClick(button(box, "Yes"), Qt.LeftButton)

    with answered_in_turn(lambda box: QTest.mouseClick(button(box, "Carry on"), Qt.LeftButton), yes) as questions:
        p.while_open(lambda: right_click_loop(tab, LOOP), lambda menu: choose(menu, RUN_ON))
    third = wait_runs(qtbot, tab, 3)
    settled(win, qtbot)
    p.check(f"① It names “Item 2 (send): {SOUTH} at hh:mm (run #{second}).”, at the time it was first sent",
            len(asked) == 1 and any(f"Item 2 (send): {SOUTH} at {t} (run #{second})." in asked[0]
                                    for t in sent_minutes))
    scroll_log(win, None)
    p.shot(win, f"Run #{third} succeeded: ① each_region is green, every region's email sent; ② under send, ✓ 1: "
                "Sales south, sent again.",
           highlight=[footer(win, tab, LOOP), footer(win, tab, "send")], badges=True, zoom=[LOOP])
    p.check(f"Run #{third} succeeded, and each_region shows success",
            tab.runs[-1].status == "success" and loop_box.status == "success")
    p.check("The mail server got Sales south again, and took it: each email went out, Sales south twice as you chose",
            mail.taken == [*SUBJECTS[:2], "Sales east", "Sales south"]
            and mail.accepted == ["Sales north", "Sales east", "Sales south"])

    # --- 5: Safe to repeat in Properties ---------------------------------------------------------------------
    p.step("Click send, inside the Loop: Properties shows its box Retry and timeout.")
    click_block(tab, "send")
    group = retry_group(win)
    shown = safe_box(win)
    p.check("Send Email shows Safe to repeat, unticked", shown is not None and not shown[0].isChecked())
    box, box_label = shown
    p.shot(win, "① Safe to repeat, unticked: Send Email may have sent an email whose answer was lost, so such a try is "
                "not tried again unless you tick it.",
           highlight=[[box, box_label] if box_label else box], badges=True, zoom=[group])
    p.check("Resting the mouse on it says: “" + SAFE_TIP + "”", SAFE_TIP in hovering_says(win, qtbot, box, box_label))

    p.step("Open the flow orders.yaml (File > Open…). Click look_up_stock, an API Request with Method GET: no Safe "
           "to repeat. In its Method, choose POST.")
    for name in list(os.environ):  # (the runs go straight to the web API on this computer)
        if name.lower() in PROXY_VARIABLES:
            monkeypatch.delenv(name)
    stack = contextlib.ExitStack()
    closing.append(stack.close)
    api = stack.enter_context(serving())
    orders_tab = open_flow(win, monkeypatch, orders_flow(folder, api.base))
    p.check("The flow opens", orders_tab is not None and orders_tab.doc.path.name == "orders.yaml")
    click_block(orders_tab, "look_up_stock")
    p.check("With GET, look_up_stock shows no Safe to repeat", safe_box(win) is None)
    pick(combo_of(setting(win, "Method")[1]), "POST")
    method = list(setting(win, "Method"))
    win.properties.ensureWidgetVisible(method[1])
    QTest.qWait(100)
    p.shot(win, "look_up_stock's Properties: ① Method, POST chosen.", highlight=[method], badges=True, zoom=[method])
    group = retry_group(win)
    shown = safe_box(win)
    p.check("With POST chosen, Safe to repeat shows, unticked", shown is not None and not shown[0].isChecked())
    timeout = setting(win, "Timeout")[1]
    box, box_label = shown
    p.shot(win, "Further down, in Retry and timeout: ① Timeout, left empty, reads “60 s without an answer”: the "
                "request gives up on a server that sends nothing for 60 s. ② Safe to repeat shows, unticked.",
           highlight=[timeout, [box, box_label] if box_label else box], badges=True, zoom=[group])
    p.check("Method shows POST", combo_of(setting(win, "Method")[1]).currentText() == "POST")
    p.check("① Timeout reads “60 s without an answer, e.g. 5m”",
            timeout.placeholderText() == "60 s without an answer, e.g. 5m" and timeout.text() == "")
    pick(combo_of(setting(win, "Method")[1]), "GET")
    p.check("Back to GET, the box is gone again", safe_box(win) is None)
    p.note("Method is then put back to GET, as the flow had it.")

    p.step("Open the flow copy_files.yaml (File > Open…) and click copy, a Copy Files block.")
    (folder / "in").mkdir()
    for name, text in SOURCES.items():
        (folder / "in" / name).write_text(text, encoding="utf-8")
    files_tab = open_flow(win, monkeypatch, files_flow(folder))
    p.check("The flow opens", files_tab is not None and files_tab.doc.path.name == "copy_files.yaml")
    click_block(files_tab, "copy")
    group = retry_group(win)
    p.shot(win, "① Copy Files has Retry and timeout, but no Safe to repeat: it keeps track of each file it copies, so "
                "its tries never may have happened.", highlight=[group], badges=True, zoom=[group])
    p.check("Copy Files shows Retry and timeout without Safe to repeat", safe_box(win) is None)

    # --- 6: Copy Files: part done, then only the rest ------------------------------------------------------------
    p.step("Press ▶ Run now. copy copies in/1.csv to in/5.csv into out/, one by one; 3.csv cannot be read.")
    p.note("The proof keeps 3.csv from being read for now, as another program holding it open would.")
    locked = Unreadable(folder / "in" / "3.csv")
    closing.append(locked.release)
    press(win, win.run_action)
    copy_run = wait_runs(qtbot, files_tab, 1)
    settled(win, qtbot)
    show_all(win)
    scroll_log(win, f"run #{copy_run} · ")
    copy_at = log.toPlainText().index(f"run #{copy_run} · ")
    part, why = "part done: 1.csv and 2.csv copied", "[copy] ERROR copy (Copy Files) failed: "
    p.shot(win, "① copy failed. ② The Log says how far it got: part done: 1.csv and 2.csv copied; ③ then why it "
                "failed: 3.csv could not be read.",
           highlight=["copy", log_area(win, [part], copy_at, inset=4), log_area(win, [why], copy_at, inset=4)],
           badges=True, zoom=[log_area(win, [part, why], copy_at)])
    node = files_tab.scene.nodes["copy"]
    p.check(f"Run #{copy_run} failed; ① copy failed (it does not need you: its part done is known)",
            files_tab.runs[-1].status == "failed" and node.status == "failed")
    p.check("② The Log says “part done: 1.csv and 2.csv copied”",
            any("WARNING part done: 1.csv and 2.csv copied" in line for line in run_lines(win, copy_run)))
    p.check("③ The Log's next line says copy failed on 3.csv",
            any(why in line and "3.csv" in line for line in run_lines(win, copy_run)))
    p.check("out/ has 1.csv and 2.csv only", copied(folder) == {"1.csv": "one", "2.csv": "two"})

    p.step("Let 3.csv be read again. Right-click copy and choose “Run only this block, with the same inputs”.")
    p.note("To show which files this run copies, the proof also writes “changed” into in/1.csv and in/2.csv first: "
           "copied again, out/1.csv and out/2.csv would say “changed”.")
    let_the_rest_be_copied(folder, locked)
    with answered_in_turn() as questions:
        p.while_open(lambda: right_click(files_tab, "copy"), lambda menu: choose(menu, RUN_ONLY))
    again = wait_runs(qtbot, files_tab, 2)
    settled(win, qtbot)
    show_all(win)
    scroll_log(win, f"run #{again} · ")
    done_at = log.toPlainText().index(f"run #{again} · ")
    p.shot(win, f"No question: nothing in it may have happened. Run #{again}: ① copy succeeded; ② it says copied 5 "
                "file(s) to out/: all five are there now. Only 3.csv, 4.csv and 5.csv were copied this time: "
                "out/1.csv and out/2.csv are still the first copies.",
           highlight=["copy", log_area(win, ["copied 5 file(s)"], done_at, inset=4)], badges=True,
           zoom=[log_area(win, ["copied 5 file(s)"], done_at)])
    p.check("No question was asked", questions == [])
    p.check(f"Run #{again} succeeded; ① copy shows success",
            files_tab.runs[-1].status == "success" and node.status == "success")
    p.check("② out/1.csv and out/2.csv are the first copies (one, two), not copied again; 3.csv to 5.csv are copied",
            copied(folder) == SOURCES)

    # --- 7: API Request: 429 waits what the server asks; a 500 to a POST needs you ---------------------------------
    p.step("Click the tab orders.yaml and press ▶ Run now. The server answers place_order's POST 429 (too many "
           "requests) with Retry-After: 3, then 201; it answers book_delivery's POST 500.")
    p.note("The web API is the proof's own, on this computer. place_order and book_delivery each have a Retry of 2 "
           "attempts, 1 s apart: the server's 3 s is the longer wait.")
    got_at = {"/orders": [], "/deliveries": []}
    orders = [json_answer({"error": "too many orders, try again in 3 s"}, 429, {"Retry-After": str(WAIT)}),
              json_answer({"order": 1001}, 201)]

    def place(got):
        got_at["/orders"].append(time.monotonic())
        return orders.pop(0) if len(orders) > 1 else orders[0]

    def deliver(got):
        got_at["/deliveries"].append(time.monotonic())
        return json_answer({"error": "the delivery service failed"}, 500)

    api.answers.update({"/stock": lambda got: json_answer({"paper": 120}), "/orders": place, "/deliveries": deliver})
    click_tab(win, orders_tab)
    before = time.time()
    press(win, win.run_action)
    api_run = wait_runs(qtbot, orders_tab, 1)
    settled(win, qtbot)
    after = time.time()
    api_minutes = minutes(dt.datetime.fromtimestamp(before), dt.datetime.fromtimestamp(after))
    show_all(win)
    what = f"the POST to {api.base}/deliveries may already have been carried out"
    delivery = orders_tab.scene.nodes["book_delivery"]
    p.shot(win, "① place_order succeeded, at its second attempt. ② book_delivery needs you, in purple: the server "
                "answered 500, so the delivery may have been booked.",
           highlight=["place_order", "book_delivery"], badges=True, zoom=["place_order", "book_delivery"])
    p.check(f"Run #{api_run} failed; ① place_order shows success",
            orders_tab.runs[-1].status == "failed" and orders_tab.scene.nodes["place_order"].status == "success")
    p.check("② book_delivery shows needs you, in purple",
            delivery.status == NEEDS_YOU and purple(orders_tab, "book_delivery") >= ENOUGH)

    lines = run_lines(win, api_run)
    start_at = log.toPlainText().index(f"run #{api_run} · ")
    scroll_log(win, f"run #{api_run} · ")
    waited = log_area(win, ["answered 429 Too Many Requests", f"waiting {WAIT} s before attempt 2/2"], start_at,
                      inset=4)
    needs = log_area(win, ["not tried again: it may already have happened", f"needs you: {what}"], start_at, inset=4)
    p.shot(win, f"The Log: ① after the 429, Retry waits {WAIT} s, what the server asked, not its own 1 s. ② "
                "book_delivery's 500 is not tried again: it may already have happened; it needs you, with what and "
                "when.", highlight=[waited, needs], badges=True, zoom=[waited, needs])
    p.check(f"① The Log says “waiting {WAIT} s before attempt 2/2” for place_order",
            any(f"[place_order] RETRY waiting {WAIT} s before attempt 2/2" in line for line in lines))
    gap = got_at["/orders"][1] - got_at["/orders"][0] if len(got_at["/orders"]) == 2 else 0
    p.check(f"place_order's POST reached the server twice, the second at least {WAIT - 0.1:g} s after the first "
            f"(it was {gap:.1f} s)", len(got_at["/orders"]) == 2 and gap >= WAIT - 0.1)
    p.check("② book_delivery's POST reached the server once: “attempt 1/2 failed: …; not tried again: it may "
            "already have happened”",
            len(got_at["/deliveries"]) == 1
            and any("[book_delivery] ERROR attempt 1/2 failed: " in line
                    and line.endswith("; not tried again: it may already have happened") for line in lines))
    at_post = said_at(lines, rf"needs you: {re.escape(what)} at (\d\d:\d\d:\d\d)$")
    p.check(f"② The Log says “needs you: {what.replace(api.base, 'http://127.0.0.1:PORT')} at hh:mm:ss”",
            len(at_post) == 1 and at_post[0] in api_minutes)
