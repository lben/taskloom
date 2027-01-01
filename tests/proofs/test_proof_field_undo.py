"""Proof: Undo in a text field takes back what you typed there, step by step, also after you went elsewhere and after
the flow or the window was closed; a password's typing is forgotten as you leave its field. See README.md here."""

import tempfile
from pathlib import Path

import pytest
import yaml
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from proofs.conftest import menu_item
from proofs.test_proof_failure_inputs import open_flow
from proofs.test_proof_scheduler_start import click_empty, click_tab
from tests.test_field_undo import (CODE_FIELD, enter_code, fields_in, leave_for_another, password_field, redo, replace,
                                   shown, steps, the_field, undo)
from tests.test_paths_editor_editing import clean, menu, settle

ASKED = ("It works on any escenario, the only reason why it may forget the previous states is because taskloom was "
         "removed from memory")
CODES = ["output = 1200", "output = 1350", "output = 1500"]  # typed one after the other
SETTING = "Email notifications to"
MAILS = ["ana@example.com", "ana@example.com, ben@example.com"]


@pytest.fixture
def tmp_path():
    """A new folder for the flows and Taskloom's own files, whose path tells nobody's name: windows show it."""
    with tempfile.TemporaryDirectory(prefix="tl-", ignore_cleanup_errors=True) as folder:
        yield Path(folder).resolve()


def python(code: str, x: int) -> dict:
    return {"type": "logic.python", "ui": {"x": x, "y": 0},
            "config": {"inputs": [], "outputs": ["output"], "code": code}}


def flow(code: str) -> dict:
    return {"blocks": {"start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}}, "target": python(code, 260),
                       "reserve": python("output = 90", 520)},
            "edges": ["start.start -> target.after", "target.output -> reserve.after"]}


def code_box(win):
    return the_field(win, CODE_FIELD).widget


def in_code(win) -> QRect:
    """The first lines of the Code box, for a close-up."""
    box = code_box(win)
    return QRect(box.mapTo(win, box.rect().topLeft()), box.size()).adjusted(-10, -30, 0, 120 - box.height())


def test_undo_takes_back_typing_until_taskloom_closes(proof, win, tmp_path, monkeypatch):
    p = proof("Undo in a text field takes back what you typed, until Taskloom itself is closed", ASKED)
    p.idea("Ctrl+Z in a text field takes back your typing there, step by step, and Ctrl+Y or Ctrl+Shift+Z does it "
           "again. It works in every text field: a block's settings and code, a text on the canvas, and the fields of "
           "every window.")
    p.idea("Each field keeps its steps while Taskloom is open: when you go to another field, block, flow or window, "
           "and also when you close the flow or the window and open it again. Before, clicking another block was "
           "enough to lose them.")
    p.idea("A password, or another secret, is the one exception: what you typed is forgotten as soon as you leave its "
           "field.")
    p.why_simplest("The steps are kept by what a field is of (this flow, this block, this setting), not by the box on "
                   "the screen, which is made anew each time you select a block. So nothing has to be carried from one "
                   "box to the next.")
    p.alternative("One Undo for everything, in the order you did it",
                  "Ctrl+Z in a code box could then move a block you do not see. On the canvas, Undo still takes back "
                  "the flow's changes, and in a field it takes back that field's.")
    p.alternative("Keep the steps in a file, so that they are there after a restart",
                  "Old texts of every field would lie on the disk, with whatever was in them. You asked for as long as "
                  "Taskloom is in memory.")
    p.fits("A change made to the same value from elsewhere, e.g. an Undo on the canvas, is one more step in the field, "
           "so nothing is skipped.")
    p.fits("Up to 1,000 steps are kept for each field and 32 MB in all; the oldest go first.")
    p.note("On macOS the keys are Cmd+Z, and Cmd+Y or Cmd+Shift+Z.")
    win.home.root.mkdir(parents=True, exist_ok=True)
    (win.home.root / "connections.yaml").write_text(yaml.safe_dump(
        {"sales_db": {"kind": "jdbc", "url": "jdbc:h2:mem:db", "properties": {"user": "ana"}}}), encoding="utf-8")

    p.step("Open targets.yaml, click the block target and change its code three times: 1200, 1350, 1500. Then click "
           "the block reserve, and then the tab of another flow, budget.yaml.")
    other = open_flow(win, monkeypatch, tmp_path / "budget.yaml", flow("output = 5"))
    tab = open_flow(win, monkeypatch, tmp_path / "targets.yaml", flow("output = 1000"))
    enter_code(win, tab, "target")
    for code in CODES:
        replace(code)
    enter_code(win, tab, "reserve")
    p.check("In reserve's code there is nothing to take back: each field has its own steps",
            steps(undo, 1) == ["output = 90"])
    click_tab(win.tabs, other)
    settle()

    p.step("Come back to targets.yaml, click target and its code, and press Ctrl+Z twice.")
    click_tab(win.tabs, tab)
    settle()
    enter_code(win, tab, "target")
    p.check("The code is the last one you typed", shown() == CODES[2])
    back = steps(undo, 2)
    p.shot(win, "Two presses of Ctrl+Z after you came back: ① target's code is the first of the three again, "
                "output = 1200.", highlight=[code_box(win)], badges=True, zoom=[in_code(win)])
    p.check("Ctrl+Z went back a step at a time: 1350, then ① 1200", back == [CODES[1], CODES[0]])
    p.check("Ctrl+Y does it again: 1350, 1500", steps(lambda: redo("Ctrl+Y"), 2) == CODES[1:])

    p.step("Save targets.yaml, close it, and open it again. Click target and its code, and press Ctrl+Z three times.")
    click_empty(tab)
    menu(win, "Save").trigger()
    menu(win, "Close flow").trigger()
    settle()
    p.check("The flow is closed", [t.doc.path.name for t in win.tabs_list()] == ["budget.yaml"])
    tab = win.open_flow(tmp_path / "targets.yaml")
    settle()
    enter_code(win, tab, "target")
    saved = shown()
    back = steps(undo, 3)
    p.shot(win, "The flow was closed and opened again, and still Ctrl+Z takes back what you typed before: ① the code "
                "is the one from before your three changes, output = 1000.",
           highlight=[code_box(win)], badges=True, zoom=[in_code(win)])
    p.check("It opened with 1500, and Ctrl+Z went back through 1350 and 1200 to ① 1000",
            saved == CODES[2] and back == [CODES[1], CODES[0], "output = 1000"])

    p.step("Press Ctrl+Y once, for 1200. Click the empty canvas and choose Edit > Undo there. Then click into the code "
           "again.")
    redo()
    click_empty(tab)
    p.check("What you took back in the field is a change of the flow like any other: its tab says that it is to be "
            "saved (*)", win.tabs.tabText(win.tabs.indexOf(tab)) == "targets.yaml *")
    menu(win, "Undo").trigger()
    settle()
    enter_code(win, tab, "target")
    now = shown()
    p.check("Undo on the canvas changed the code, and in the field that is one more step: Ctrl+Z brings 1200 back",
            now != CODES[0] and steps(undo, 1) == [CODES[0]])

    p.step("Choose Tools > Settings…, type an address to send notifications to, then a second one, and press Cancel. "
           "Open Settings… again and press Ctrl+Z in that field.")
    tools = next(a.menu() for a in win.menuBar().actions() if a.text() == "&Tools")
    looks = []

    def in_settings(window):
        fields_in(window)[SETTING].click()
        if not looks:
            looks.append(shown())
            for text in MAILS:
                replace(text)
            press_button(window, "Cancel")
            return
        looks.append(shown())
        looks.extend(steps(undo, 2))
        p.shot(window, f"Settings, closed with Cancel and opened again: ① two presses of Ctrl+Z bring back {MAILS[0]}, "
                       "which was typed before the window closed.",
               highlight=[fields_in(window)[SETTING].widget], badges=True)
        press_button(window, "Cancel")

    for _ in range(2):
        p.while_open(lambda: menu_item(tools, "Settings…").trigger(), in_settings)
    p.check("It opened empty, as Cancel kept nothing. Ctrl+Z brought back both addresses, then ① the first",
            looks == ["", "", MAILS[1], MAILS[0]])

    p.step("Choose Tools > Connections…, and in sales_db type a password, then another over it. Click another field, "
           "click into the password again and press Ctrl+Z.")

    def in_connections(window):
        password_field(window).click()
        for text in ("Blue-Kettle", "Green-Kettle-42"):
            replace(text)
        long = len(shown())
        leave_for_another(window, but="")
        password_field(window).click()
        undone = steps(undo, 2)
        p.shot(window, "① Ctrl+Z does nothing in a password you had left: its field still holds the last one, as dots, "
                       "and the one before it is forgotten.",
               highlight=[password_field(window).widget], badges=True)
        p.check("① The password is as you left it: Ctrl+Z took nothing back",
                [len(text) for text in undone] == [long, long])
        press_button(window, "Cancel")

    p.while_open(lambda: menu_item(tools, "Connections…").trigger(), in_connections)
    clean(win)


def press_button(window, text: str):
    (button,) = [b for b in window.findChildren(QPushButton) if b.isVisible() and b.text().replace("&", "") == text]
    QTest.mouseClick(button, Qt.LeftButton)
