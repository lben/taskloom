"""Proofs: Save as opens the copy in a tab of its own, beside the original's, which stays as it was; and Amend in Save &
Commit corrects the branch's last commit. What Taskloom wrote in Git is read with the real git program. See README.md
here."""

import re

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QFileDialog, QLabel, QMessageBox

from proofs.conftest import menu_item
from proofs.test_proof_editor_runs import tab_rect
from proofs.test_proof_failure_inputs import finished, open_flow, press_run_now
from proofs.test_proof_save_and_commit import (REAL_WARNING, base, button, click_tab, intro_label, set_path,
                                               status_message, transcript)
from tests.test_amend_commit import (OTHERS, amend_box, author, bare, branch, changed, message, message_of, parents,
                                     tick, untick)
from tests.test_paths_editor_editing import clean, menu, save_as
from tests.test_reusable_block import text_box
from tests.test_save_and_commit import (GIT, SAVE_AND_COMMIT, commit, fill, git, git_config, known_identity, new_repo,
                                        needs_git, slashes, status)

assert base, git_config  # (fixtures these proofs use)

COPY_ASKED = ("If I use \"save as\" over an existing block it should open the new saved as file alongside the original "
              "flow")
AMEND_ASKED = ("Save and commit should have a checkbox for amend just like how Pycharm does it, if I check it it means "
               "I want to amend the latest commit and brings its commit message back to edit it if needed")
FLOW = {
    "blocks": {
        "every_night": {"type": "trigger.schedule", "config": {"cron": "0 2 * * *"},
                        "ui": {"x": 0, "y": 0}},
        "orders": {"type": "logic.python", "ui": {"x": 280, "y": 0}, "config": {
            "inputs": [], "outputs": ["orders"],
            "code": "import polars as pl\norders = pl.DataFrame({'region': ['EU', 'US'], 'amount': [120, 80]})"}},
        "save": {"type": "data.write_file", "config": {"path": "out/orders.csv"}, "ui": {"x": 560, "y": 0}}},
    "edges": ["every_night.start -> orders.after", "orders.orders -> save.table"]}
ROSA = "Rosa Díaz <rosa@example.com>"  # who made the last commit
FIRST, LAST = "Load the orders", "Price teh orders\n\nWith the list of the day before."
RIGHT = "Price the orders\n\nWith the list of the day before."
YOURS = "Save the orders by region"


def active_box(win) -> QCheckBox:
    """The Active box of the Schedule block shown in Properties."""
    label = next(w for w in win.properties.findChildren(QLabel) if w.text() == "Active")
    return next(b for b in win.properties.findChildren(QCheckBox) if b.toolTip() == label.toolTip())


def tabs_named(win) -> list[str]:
    return [win.tabs.tabText(n) for n in range(win.tabs.count())]


def click_block(win, tab, block: str):
    """Click the block's middle."""
    at = tab.view.mapFromScene(tab.scene.nodes[block].sceneBoundingRect().center())
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    QTest.qWait(50)


def test_save_as_opens_the_copy_beside_the_original(proof, win, qtbot, base, monkeypatch):
    p = proof("Save as opens the copy in a tab beside the original, which stays as it was", COPY_ASKED)
    p.idea("Save as… writes the flow as you see it to the file you choose, opens that copy in a new tab and shows it. "
           "Before, the tab turned into the copy, and the original was no longer open.")
    p.idea("The original's tab stays as it was: its file, the changes you have not saved, the steps you can undo and "
           "the results of its last run.")
    p.idea("A copy never runs by itself until you say so: Active is unticked in its Schedule blocks, and the bar at "
           "the bottom says it. The original stays scheduled.")
    p.why_simplest("The copy is one more open flow, like any you open. The original is not touched at all, so there is "
                   "nothing to put back.")
    p.alternative("Ask each time whether to go on in the copy or in the original",
                  "One more window for every copy, when a click on a tab gives you either.")
    p.alternative("Leave the copy scheduled, as it was",
                  "The night after, both would run and do the same work twice, e.g. send the same email.")
    p.alternative("Let two tabs hold the same file",
                  "Each would save over what the other changed, without a word.")
    p.fits("The copy still gets the original's Git history, and the message of that is on the same line as before.")
    p.fits("A new flow has no original to keep: its first Save as gives it its file in its own tab, as Save does.")
    file_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&File")

    p.step("Open orders.yaml, a flow that runs every night at 02:00, save it, and press ▶ Run now. Then click the "
           "block save and type out/test.csv over its Path, and do not save that.")
    tab = open_flow(win, monkeypatch, base / "orders.yaml", FLOW)
    menu_item(file_menu, "Save").trigger()
    press_run_now(win)
    finished(qtbot, tab, 1)
    set_path(win, tab, "save", "out/test.csv")
    kept = tab.doc.path.read_bytes()
    p.check("The flow has run, and its tab shows a change that is not saved (*)",
            tab.last["status"] == "success" and tabs_named(win) == ["orders.yaml *"])

    p.step("Choose Save as… in the File menu, and orders-test.yaml as its file.")
    save_as(monkeypatch, base / "orders-test.yaml")
    menu_item(file_menu, "Save as…").trigger()
    QTest.qWait(200)
    copy = win.current
    said = win.statusBar().currentMessage()
    p.shot(win, "① The copy, orders-test.yaml, has a tab of its own, and it is the one shown. ② The original's tab is "
                "still beside it, with its unsaved change (*). ③ The bar at the bottom says of the copy: "
                "“orders-test.yaml does not run by itself: Active is unticked in its Schedule blocks.”",
           highlight=[tab_rect(win, 1), tab_rect(win, 0), status_message(win)], badges=True,
           zoom=[tab_rect(win, 0), tab_rect(win, 1)])
    p.check("① ② Two tabs: the original with its unsaved change, and the copy, which is shown",
            tabs_named(win) == ["orders.yaml *", "orders-test.yaml"] and copy is not tab
            and copy.doc.path == (base / "orders-test.yaml").resolve())
    p.check("③ The bar says that the copy does not run by itself, and why",
            "orders-test.yaml does not run by itself: Active is unticked in its Schedule blocks." in said)
    p.check("The copy holds your change; the original's file is as it was",
            "out/test.csv" in copy.doc.path.read_text(encoding="utf-8") and tab.doc.path.read_bytes() == kept)

    p.step("Click the block every_night in the copy.")
    click_block(win, copy, "every_night")
    QTest.qWait(1100)  # (the line on the Schedule block is written anew each second)
    p.shot(win, "① In the copy, Active is unticked: it does not run by itself until you tick Active and save. ② Its "
                "blocks have no results: it has not run.",
           highlight=[active_box(win), ["orders", "save"]], badges=True, zoom=[win.properties])
    p.check("① Active is unticked in the copy", not active_box(win).isChecked())
    p.check("② No block of the copy has a result", not any(copy.block_info.get(name) for name in copy.doc.blocks))
    p.check("Only the original is on the list of scheduled flows", win.home.scheduled_flows() == [tab.doc.path])

    p.step("Click the original's tab, orders.yaml, and the block every_night there.")
    click_tab(win, tab)
    click_block(win, tab, "every_night")
    p.shot(win, "① The original as you left it: still not saved (*). ② Its last run's results are on its blocks. ③ Its "
                "schedule is still Active.",
           highlight=[tab_rect(win, 0), ["orders", "save"], active_box(win)], badges=True, zoom=[win.properties])
    p.check("① ③ It is still not saved, and still Active", tab.doc.dirty and active_box(win).isChecked())
    p.check("② Its blocks show how they ended in its run",
            {tab.block_info[name]["status"] for name in ("orders", "save")} == {"success"})
    menu(win, "Undo").trigger()
    p.check("Edit > Undo there takes your change back: its steps are kept too",
            tab.doc.blocks["save"]["config"]["path"] == "out/orders.csv"
            and copy.doc.blocks["save"]["config"]["path"] == "out/test.csv")

    p.step("With the original in front, choose Save as… again, and the copy's file, orders-test.yaml.")
    written, titles, texts = copy.doc.path.read_bytes(), [], []

    def warning(parent, title, *args, **kwargs):  # the real box, and its title, which the screenshot cannot show
        titles.append(title)
        return REAL_WARNING(parent, title, *args, **kwargs)

    def look(box):
        text = next(label for label in box.findChildren(QLabel) if label.text() == box.text())
        texts.append(box.text())
        p.shot(box, "Two tabs never hold the same file: it is refused, naming the tab that has it, and nothing is "
                    "written.", highlight=[text])
        QTest.mouseClick(box.button(QMessageBox.Ok), Qt.LeftButton)

    with monkeypatch.context() as real:
        real.setattr(QMessageBox, "warning", warning)
        p.while_open(lambda: menu_item(file_menu, "Save as…").trigger(), look)
    p.check("A box titled “Cannot save flow” refused it and names the tab; both files and both tabs are as they were",
            titles == ["Cannot save flow"] and "orders-test.yaml" in texts[0] and copy.doc.path.read_bytes() == written
            and tab.doc.path.read_bytes() == kept and win.tabs.count() == 2)

    p.step("Choose New flow in the File menu, then Save as… and new-report.yaml.")
    menu_item(file_menu, "New flow").trigger()
    new = win.current
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(base / "new-report.yaml"), ""))
    menu_item(file_menu, "Save as…").trigger()
    p.shot(win, "A new flow had no file yet, so there is no original to keep: ① its own tab is now new-report.yaml, "
                "and no second one opened.", highlight=[tab_rect(win, 2)], badges=True, zoom=[tab_rect(win, 0),
                                                                                              tab_rect(win, 2)])
    p.check("① The new flow's own tab has the file", win.current is new and new.doc.path.name == "new-report.yaml"
            and win.tabs.count() == 3)
    clean(win)


@needs_git
def test_amend_corrects_the_last_commit(proof, win, tmp_path, base, monkeypatch):
    p = proof("Amend in Save & Commit corrects the last commit instead of adding one", AMEND_ASKED)
    p.idea("Save & Commit has a box, Amend the last commit, off as it opens. Ticked, that commit's message comes into "
           "Message to edit, and the window says which commit it is and what changes in it.")
    p.idea("The button then puts a corrected commit in the place of the last one: your message and this flow as saved. "
           "What else was in it, who made it and when stay, and so does what you staged in Git.")
    p.idea("Once the commit is on a remote branch the box is grey and says so: others may have it by then.")
    p.why_simplest("One box in the window you already have, where PyCharm has it. Your own message is put aside while "
                   "the box is ticked, so trying it loses nothing.")
    p.alternative("A menu item of its own, Amend…",
                  "It would open the same window with the same three fields; with a box you can go back and forth.")
    p.alternative("Let you amend a pushed commit after a warning",
                  "It then has to be pushed over what others may have built on. That is for a Git tool, on purpose.")
    p.alternative("Undo the last commit, and let you commit again",
                  "Between the two the branch has lost a commit, and its message, author and other files have to be "
                  "put back by hand.")
    p.fits("The commit that was replaced is not lost: git reflog lists it, as after an amend with Git itself.")
    p.fits("Taskloom still needs no Git program on the PC; this proof uses one to make the commits before, to push, "
           "and to look at the result.")
    assert GIT, "this proof reads what Taskloom wrote with the git program, which is not installed"
    file_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&File")
    known_identity(tmp_path / "gitconfig")  # (the empty one of git_config, which stands in for yours)

    # A repository of two commits. The last one, by Rosa, changed the flow and two other files.
    folder = new_repo(base / "reports")
    path = folder / "orders.yaml"
    tab = open_flow(win, monkeypatch, path, FLOW)
    (folder / "notes.txt").write_bytes(b"one\n")
    first = commit(folder, FIRST, "orders.yaml", "notes.txt")
    set_path(win, tab, "save", "out/priced.csv")
    menu_item(file_menu, "Save").trigger()
    (folder / "notes.txt").write_bytes(b"two\n")
    (folder / "prices.csv").write_bytes(b"item,price\nbolt,2\n")
    last = commit(folder, LAST, "orders.yaml", *OTHERS, author=ROSA, date="2026-02-06T10:40:00-03:00")
    (folder / "todo.txt").write_bytes(b"Ask about March.\n")
    git(folder, "add", "todo.txt")
    who = author(folder)

    p.step("In orders.yaml, whose last commit has a typing mistake in its message (Price teh orders), change the Path "
           "of the block save, choose Save & Commit… in the File menu and type a message of your own.")
    p.text("Before, as Git shows it: the two commits, the files of the last one, and todo.txt, which you staged",
           transcript(folder, "log --format=\"%h %an  %s\"", "show --format= --name-only", "status --short"))
    set_path(win, tab, "save", "out/by-region.csv")

    def in_the_window(window):
        fill(window, message=YOURS)
        p.shot(window, f"① Amend the last commit is off as the window opens, with the commit it is about under it. "
                       f"② Your message: “{YOURS}”.",
               highlight=[[amend_box(window), window.about], text_box(window, "Message")], badges=True)
        p.check("① Amend is not ticked, and the last commit is named under it",
                not amend_box(window).isChecked() and last[:7] in window.about.text())
        p.step("Tick Amend the last commit.")
        tick(window)
        p.shot(window, "① The window now says that the commit takes the place of the last one, ② which one that is, "
                       "and what changes in it: its message and this flow, while its 2 other files stay. ③ Its message "
                       "has come into Message.",
               highlight=[intro_label(window), [amend_box(window), window.about], text_box(window, "Message")],
               badges=True)
        p.check("① It is in place of the last commit", "in place of the last commit" in intro_label(window).text())
        p.check(f"② It names the commit, {last[:7]}, and says its 2 other files stay",
                last[:7] in window.about.text() and "its 2 other files stay as they are" in window.about.text())
        p.check("③ Message holds the last commit's message", message(window).rstrip("\n") == LAST)
        untick(window)
        p.check(f"Unticked, your own message is back: “{YOURS}”", message(window) == YOURS)
        tick(window)
        p.step("Correct the message (teh becomes the) and click Save & Commit.")
        fill(window, message=RIGHT)
        QTest.mouseClick(button(window, "Save & Commit"), Qt.LeftButton)

    p.while_open(lambda: menu_item(file_menu, SAVE_AND_COMMIT).trigger(), in_the_window)
    QTest.qWait(1100)  # (the line on the Schedule block is written anew each second)
    p.shot(win, "① The bar at the bottom says that the last commit was amended, and the new commit's id.",
           highlight=[status_message(win)], badges=True, zoom=[status_message(win)])
    p.text("After, as Git shows it: still two commits, the last one with the corrected message, by the same author and "
           "with the same other files; todo.txt is still staged",
           transcript(folder, "log --format=\"%h %an  %s\"", "show --format= --name-only", "status --short"))
    p.text("The commit that was replaced can still be found", transcript(folder, "reflog -2"))
    said = win.statusBar().currentMessage()
    p.check("① The bar says it amended the last commit, and names the new one",
            re.search(r"\bamended\b", said, re.IGNORECASE) and git(folder, "rev-parse", "HEAD")[:7] in said)
    p.check("It took the last commit's place: the same commit is before it", parents(folder) == [first])
    p.check("It has your corrected message, and the same author and date as before",
            message_of(folder) == RIGHT and author(folder) == who)
    p.check("Of its files only orders.yaml changed, and it is the flow as saved",
            changed(folder, last) == ["orders.yaml"]
            and git(folder, "show", "HEAD:orders.yaml") == path.read_text(encoding="utf-8"))
    p.check("What you staged in Git is still staged, and not in the commit", status(folder) == ["A  todo.txt"])

    p.step("Push the branch with a Git tool. Then change the Path once more and choose Save & Commit…")
    git(folder, "remote", "add", "origin", bare(base / "server.git"))
    git(folder, "push", "-q", "-u", "origin", branch(folder))
    set_path(win, tab, "save", "out/orders.csv")

    def pushed(window):
        about = window.about.text()
        p.shot(window, "① Amend is grey, and under it is why: the last commit is already pushed, so others may "
                       "have it.",
               highlight=[[amend_box(window), window.about]], badges=True)
        p.check("① Amend cannot be ticked, and the window says that the commit was pushed",
                not amend_box(window).isEnabled() and "pushed" in slashes(about))
        QTest.mouseClick(button(window, "Cancel"), Qt.LeftButton)

    p.while_open(lambda: menu_item(file_menu, SAVE_AND_COMMIT).trigger(), pushed)
    p.check("Cancel: nothing was saved and nothing was committed", tab.doc.dirty and message_of(folder) == RIGHT)
    clean(win)
