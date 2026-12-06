"""Proof: Run now on a flow without a start block whose first blocks are inside a Session connects the Manual Start it
adds to those blocks, never to the Session's box, and the flow runs. How proofs are written: README.md here."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from proofs.test_proof_api_session import API, INSIDE, NAME, SESSION, SHOWN, Shop
from proofs.test_proof_canvas import open_flow
from proofs.test_proof_loop_runs import make_room, run_ended
from proofs.test_proof_python_reusable_block import pan
from proofs.test_proof_run_scope import press
from taskloom.editor import dialogs
from taskloom.editor.canvas import NODE_W
from tests.test_lines import shown
from tests.test_paths_editor_editing import flow_file, saved, settle

ASKED = ("Not asked by you: found on 2026-12-05 while writing a test for a call inside a Session that runs first. "
         "Run now on a flow without a start block, whose first block is inside a Session, added a Manual Start "
         "connected to the Session's box too, and the run was refused: “edge start.start -> sess.after: unknown "
         "block”.")
REAL_OFFER = dialogs.offer_manual_start  # (the win fixture answers this question itself: here you see it)
REAL_QUESTION = QMessageBox.question


def account_flow(folder, site):
    """No start block; the Session account holds login (POST /login), then me (GET /me)."""
    def api(url, x, method=None):
        return {"type": API, "config": {"url": url, **({"method": method} if method else {})}, "ui": {"x": x, "y": 0},
                "inside": NAME}

    return flow_file(folder / "account.yaml", {
        NAME: {"type": SESSION, "config": {}, "ui": {"x": -40, "y": -60}},
        "login": api(site.url("/login"), 0, "POST"),
        "me": api(site.url("/me"), NODE_W + 80),
    }, ["login.status -> me.after"])


def into(tab, block: str) -> list[str]:
    return [f"{s}.{o}" for s, o, to, _ in tab.doc.edges() if to == block]


def test_run_now_connects_the_manual_start_to_the_first_blocks_inside_a_session(proof, win, qtbot, tmp_path,
                                                                                  monkeypatch):
    p = proof("Run now on a flow whose first blocks are inside a Session", ASKED)
    p.idea("Run now on a flow without a start block offers to add a Manual Start connected to its first blocks, the "
           "blocks nothing is connected into. When those blocks are inside a Session, the Manual Start is now "
           "connected to them, and never to the Session's box: the flow runs, as it would if the box were not there.")
    p.idea("Before, the box counted as a first block too, since nothing is ever connected to a Session. The Manual "
           "Start was connected to it as well, and the run was refused at once: a Session does not run, and has "
           "nothing a connection can go into.")
    p.idea("taskloom check --fix, which adds the same Manual Start to such a flow from a terminal, now does the same. "
           "A Loop's box was never affected: a Loop is a block that runs, and a connection into it works.")
    p.why_simplest("One rule changed, in the one place that lists a flow's first blocks, which Run now and taskloom "
                   "check --fix both use: a Session is not one of them. The blocks inside it were already listed, "
                   "as nothing is connected into them either, so they keep their Manual Start connections, as they "
                   "would without the box.")
    p.alternative("Let a Session take the Manual Start's connection and pass it on to the blocks inside",
                  "A Session has no ports and does not run: nothing is connected to it anywhere else. A way in for "
                  "this one case would make it look like a block that runs, and would decide on its own which blocks "
                  "inside start first, which the connections between them already say.")
    p.alternative("Refuse to add the Manual Start, and say to add one by hand",
                  "The first blocks inside a Session are found the same way as anywhere: Taskloom can do it right, so "
                  "it does, as it does for every other flow without a start block.")
    p.fits("The Manual Start goes where Run now always puts it, left of the flow's blocks, and the flow is saved with "
           "it, as for any flow without a start block.")
    p.fits("It is the Session's rule: nothing is connected to the Session itself; the blocks inside are connected to "
           "each other and to blocks outside as anywhere. The calls inside share their cookies as with any start: "
           "login's cookie goes with me's call.")

    site = Shop()
    log = win.log.text
    try:
        p.step("Open the flow account.yaml (File > Open…). It has no start block. Inside the Session account: login "
               "(POST /login), then me (GET /me).")
        p.note("The web server they call runs on this computer, started by the proof (never the internet). POST /login "
               "gives a new session, the cookie sessionid; GET /me answers 200 with a session it gave, and 401 "
               "(Unauthorized) without one.")
        make_room(win)
        path = account_flow(tmp_path, site)
        tab = open_flow(win, monkeypatch, path)
        settle()
        p.check("The flow opens, with no start block: nothing is connected into login, nor into the Session account",
                tab is not None and set(tab.doc.blocks) == {NAME, *INSIDE} and into(tab, "login") == []
                and into(tab, NAME) == [])
        p.shot(win, "The Session account holds login and me; login's status goes into me. Nothing is connected into "
                    "login, and no block starts the flow.", highlight=[NAME], zoom=[NAME])

        p.step("Press ▶ Run now in the toolbar. Taskloom says account.yaml has no start block, and offers to add a "
               "Manual Start connected to its first blocks. Click Yes.")
        asked = []

        def say_yes(box):
            asked.append(box.text())
            yes = box.button(QMessageBox.Yes)
            p.shot(box, "It offers to add a Manual Start connected to the flow's first blocks, and to run it.",
                   highlight=[yes])
            QTest.mouseClick(yes, Qt.LeftButton)

        with monkeypatch.context() as real:
            real.setattr(dialogs, "offer_manual_start", REAL_OFFER)
            real.setattr(QMessageBox, "question", REAL_QUESTION)
            p.while_open(lambda: press(win, win.run_action), say_yes)
        p.note("Run now then asks “Run now?”, as before every run; this proof answers Run (that question is shown in "
               "the proof “Run now asks which Manual Start to run”).")
        p.note("Before this fix, the Manual Start was connected to the box account too, and the run was refused at "
               "once with “edge start.start -> account.after: unknown block”: login and me never ran.")
        p.check("It said account.yaml has no start block, and offered to add a Manual Start connected to its first "
                "blocks", len(asked) == 1 and "account.yaml has no start block" in asked[0]
                and "Add a Manual Start connected to its first blocks, and run it?" in asked[0])
        assert tab.runs, f"the run did not start: {win.message_boxes}"
        run = run_ended(qtbot, tab)
        starts = [b for b, spec in tab.doc.blocks.items() if spec["type"] == "trigger.manual"]

        p.step("Drag the canvas to the right with the middle mouse button, to see the left of the flow, where the "
               "Manual Start was added.")
        shown_area = tab.scene.nodes[NAME].drawn_rect()
        for start in starts:
            shown_area = shown_area.united(tab.scene.nodes[start].sceneBoundingRect())
        pan(tab, shown_area.center())
        p.shot(win, f"① The Manual Start added, {starts[0] if starts else '?'}, left of the flow, is connected to "
                    f"login, inside the box, and to nothing else. ② Both calls ran, in run #{run}: they are green.",
               highlight=[starts[:1], INSIDE], badges=True, zoom=[*starts[:1], NAME])
        p.check("① One Manual Start was added, start, connected to login only: nothing is connected to the Session "
                "account", starts == ["start"] and [e for e in tab.doc.data["edges"] if e.startswith("start.")]
                == ["start.start -> login.after"] and into(tab, NAME) == [])
        p.check(f"② login and me both ran, in run #{run}, which ended with success",
                tab.runs[-1].status == "success" and shown(tab, INSIDE) == {b: ("success", run) for b in INSIDE})
        p.check("The web server got login's POST /login without a cookie, then me's GET /me with the session login "
                "got, and answered 200 to both",
                [call[:4] for call in site.calls] == [["POST", "/login", None, 200], ["GET", "/me", 1, 200]])
        p.check("account.yaml was saved with its Manual Start, connected to login",
                [e for e in saved(path)["edges"] if e.startswith("start.")] == ["start.start -> login.after"])

        lines = [(log, SHOWN), (log, f"run #{run} success")]
        p.shot(win, "The outlined lines of the Log: after each call, the cookie the Session holds (its name, never its "
                    f"value); then run #{run} ended with success.", highlight=[lines], zoom=lines)
        p.check("The Log names the session's cookie after login and after me, and says the run ended with success",
                log.toPlainText().count(SHOWN) == 2 and f"run #{run} success" in log.toPlainText())
    finally:
        site.close()
