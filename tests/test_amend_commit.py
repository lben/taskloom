"""File → Save & Commit… with Amend ticked: the branch's last commit is replaced
(docs/promises/save-as-and-amend.yaml, AM-1 to AM-3).

Driven through the real editor (the `win` fixture) and its Save & Commit window. The repositories, their remotes (bare
repositories beside them) and the last commits are made with the real git program, and what Taskloom left is read back
with it, never with Taskloom's own Git library. The Git config is the test's own (see test_save_and_commit.py)."""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import Qt, QTextCursor, QTextDocument  # noqa: E402 (QtGui's Qt has mightBeRichText)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QLabel  # noqa: E402

import tests.test_commit_history as commit_history  # noqa: E402
import tests.test_save_and_commit as save_and_commit_tests  # noqa: E402
from tests.test_paths_editor_editing import clean, menu  # noqa: E402
from tests.test_reusable_block import text_box  # noqa: E402
from tests.test_save_and_commit import (ANA, GIT, OK, SAVE_AND_COMMIT, SETUP, click, commit, count,  # noqa: E402
                                        edit, fill, git, git_bytes, head, lines, needs_git, new_repo, one_box, refusal,
                                        save_and_commit, save_as_copy, saved_x, shown, snapshot, status, status_bar,
                                        subjects, versions, windows_opened, write_flow)

pytestmark = needs_git
git_config = save_and_commit_tests.git_config  # autouse fixtures of those files, bound here (not imported: pyflakes)
windows_closed = commit_history.windows_closed

ROSA = "Rosa Díaz <rosa@example.com>"  # who made the last commit, weeks ago and in another time zone
WHEN = "2026-02-06T10:40:00-03:00"
FIRST, LAST = "Load the orders", "Price the orders\n\nWith the list of the day before."
OTHERS = ["notes.txt", "prices.csv"]  # the other files of the last commit
PUSHED = r"\bpushed\b"  # in the reason why a commit on a remote branch is not amended


# --- what the user does and sees ---------------------------------------------------------------------------------

def amend_box(window) -> QCheckBox:
    """The window's Amend box. (To provide: one check box with the word Amend in its text.)"""
    boxes = [box for box in window.findChildren(QCheckBox) if box.isVisible()]
    found = [box for box in boxes if re.search(r"\bamend\b", shown(box.text()), re.IGNORECASE)]
    assert len(found) == 1, f"the window has {len(found)} Amend boxes; its check boxes: {[b.text() for b in boxes]}"
    return found[0]


def tick(window):
    """Tick the Amend box, as a click does."""
    box = amend_box(window)
    assert box.isEnabled() and not box.isChecked(), f"Amend cannot be ticked. The window says:\n{says(window)}"
    box.click()
    assert box.isChecked()


def untick(window):
    box = amend_box(window)
    assert box.isEnabled() and box.isChecked()
    box.click()
    assert not box.isChecked()


def says(window) -> str:
    """The texts the window shows, one a line, as you read them (text that only looks like markup stays as it is)."""
    def read(label) -> str:
        text = label.text()
        if label.textFormat() == Qt.PlainText or label.textFormat() == Qt.AutoText and not Qt.mightBeRichText(text):
            return text
        document = QTextDocument()
        document.setHtml(text)
        return document.toPlainText()

    texts = [read(label) for label in window.findChildren(QLabel) if label.isVisible()]
    texts += [shown(box.text()) for box in window.findChildren(QCheckBox) if box.isVisible()]
    return "\n".join(" ".join(text.split()) for text in texts if text.strip())


def message(window) -> str:
    """What the Message box holds."""
    return text_box(window, "Message").toPlainText()


def add_to_message(window, text: str):
    """Write `text` at the end of the Message box."""
    box = text_box(window, "Message")
    box.moveCursor(QTextCursor.End)
    QTest.keyClicks(box, text)


def in_the_window(win, do):
    """File → Save & Commit…, and do(window) in its window."""
    try:
        opened = windows_opened(win, lambda: menu(win, SAVE_AND_COMMIT).trigger(), do)
        assert len(opened) == 1, f"{len(opened)} windows opened; messages: {win.message_boxes}"
    except BaseException:
        clean(win)  # (the test fails for this alone, not also for unsaved changes as the editor closes)
        raise


def amend(win, text: str | None = None, check=None):
    """Save & Commit with Amend ticked: `text` typed over the last commit's message (None: left as it came), after
    check(window) if given."""
    def do(window):
        tick(window)
        if check:
            check(window)
        fill(window, **ANA, message=text)
        click(window, OK)
    in_the_window(win, do)


def refused(win, flow: Path, x: int) -> str:
    """The button's refusal, once the flow is saved (its block at `x`), in one message that says both: it is saved, and
    it was not committed. The message."""
    assert len(win.message_boxes) == 1, f"not refused with one message: {win.message_boxes}; {status_bar(win)}"
    _, title, text = one_box(win)
    said = f"{title}\n{text}"
    assert re.search(r"(?<!not )\bsaved\b", said, re.IGNORECASE), said
    assert re.search(r"\bnot (committed|amended)\b", said, re.IGNORECASE), said
    assert saved_x(flow) == x and not win.current.doc.dirty
    return text


# --- repositories ------------------------------------------------------------------------------------------------

def a_repository(folder: Path, name: str = "report.yaml") -> tuple[Path, Path, list[str]]:
    """A repository of two commits. The last one, made by ROSA, changed the flow (its block at x = 100) and OTHERS. Its
    folder, the flow and the two ids."""
    folder = new_repo(folder)
    flow = write_flow(folder / name)
    (folder / "notes.txt").write_bytes(b"one\n")
    (folder / "old.txt").write_bytes(b"old\n")
    first = commit(folder, FIRST, name, "notes.txt", "old.txt")
    write_flow(flow, x=100)
    (folder / "notes.txt").write_bytes(b"two\n")
    (folder / "prices.csv").write_bytes(b"item,price\nbolt,2\n")
    return folder, flow, [first, commit(folder, LAST, name, *OTHERS, author=ROSA, date=WHEN)]


def branch(folder) -> str:
    return git(folder, "symbolic-ref", "--short", "HEAD").strip()


def parents(folder, commit_id="HEAD") -> list[str]:
    return git(folder, "log", "-1", "--format=%P", commit_id).split()


def author(folder, commit_id="HEAD") -> str:
    """The commit's author: name, email and date (as stored: seconds and time zone)."""
    return git(folder, "log", "-1", "--date=raw", "--format=%an <%ae> %ad", commit_id).strip()


def message_of(folder, commit_id="HEAD") -> str:
    """The commit's message, without the line ends after it."""
    return git(folder, "log", "-1", "--format=%B", commit_id).rstrip("\n")


def changed(folder, old, new="HEAD") -> list[str]:
    """The files that differ between two commits."""
    return lines(folder, "diff-tree", "-r", "--name-only", "--no-commit-id", old, new)


def holds_the_flow(folder, flow: Path) -> bool:
    """The last commit has the flow's file as it is saved."""
    path = flow.relative_to(folder).as_posix()
    return git_bytes(folder, "cat-file", "blob", f"HEAD:{path}") == flow.read_bytes()


def rewrite_last(folder, change) -> str:
    """The last commit written again as another program would: change(its bytes, as Git stores them). The new id."""
    raw = folder.parent / "commit.raw"
    raw.write_bytes(change(git_bytes(folder, "cat-file", "commit", "HEAD")))
    new = git(folder, "hash-object", "-t", "commit", "-w", "--no-filters", raw).strip()
    git(folder, "update-ref", "HEAD", new)
    return new


def logged(folder, ref: str) -> list[tuple[str, str, str]] | None:
    """Git's log of `ref` (HEAD, or a branch), newest first: the commit before, the commit after, and what was done.
    None: there is no such log."""
    log = folder / git(folder, "rev-parse", "--git-path", f"logs/{ref}").strip()
    if not log.exists():
        return None
    entries = [line.partition("\t") for line in log.read_text(encoding="utf-8").splitlines()]
    return [(*who.split()[:2], done) for who, _, done in reversed(entries)]


def fails(folder, *args):
    """git with these arguments, which must refuse."""
    done = subprocess.run([GIT, *SETUP, "-C", str(folder), *args], capture_output=True, timeout=60)
    assert done.returncode != 0, f"git {' '.join(args)} went through"


def bare(folder: Path) -> Path:
    folder.mkdir()
    git(folder, "init", "-q", "--bare")
    return folder


def commit_from_elsewhere(remote: Path, tmp_path) -> None:
    """Somebody else clones the remote, commits a file and pushes it."""
    theirs = tmp_path / "theirs"
    git(tmp_path, "clone", "-q", remote, theirs)
    (theirs / "theirs.txt").write_bytes(b"theirs\n")
    commit(theirs, "Theirs", "theirs.txt")
    git(theirs, "push", "-q", "origin", "HEAD")


# --- AM-1: the box and the message -------------------------------------------------------------------------------

@pytest.mark.invariant("AM-1")
def test_ticked_the_last_commits_message_comes_and_the_window_names_the_commit_and_what_changes(win, tmp_path):
    """The window opens with Amend unticked and Message empty. Ticked: Message holds the last commit's whole
    message, and the window shows that commit's short id and first line, and that of its files only this flow's
    changes: the 2 others stay. Cancel: nothing is saved, and nothing in the repository changed."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    tab = win.open_flow(flow)
    edit(tab, 300)
    before = snapshot(folder)
    seen = {}

    def do(window):
        seen.update(ticked=amend_box(window).isChecked(), empty=message(window))
        tick(window)
        seen.update(message=message(window), says=says(window))
        click(window, "Cancel")

    in_the_window(win, do)

    assert (seen["ticked"], seen["empty"]) == (False, "")
    assert seen["message"].rstrip("\n") == LAST
    assert ids[1][:7] in seen["says"] and "Price the orders" in seen["says"], seen["says"]
    about = [line for line in seen["says"].splitlines() if re.search(r"\b2 other files\b", line)]
    assert about and "report.yaml" in about[0], seen["says"]
    assert not re.search(r"\badds?\b", seen["says"], re.IGNORECASE), seen["says"]  # (the commit holds this flow)
    assert snapshot(folder) == before and tab.doc.dirty
    clean(win)


@pytest.mark.invariant("AM-1")
@pytest.mark.parametrize("left", ["unticked", "ticked"])
def test_unticked_what_you_had_typed_comes_back_also_the_second_time(win, tmp_path, left):
    """Type a message, tick Amend, change the message that came, untick: what you typed is back. Type on, tick
    again: the last commit's message is back as you changed it, so nothing you typed is lost. Left ticked, the button
    amends with it; unticked once more, what you typed is back, and the button makes a new commit with it."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    edit(win.open_flow(flow), 300)
    seen = []

    def do(window):
        fill(window, **ANA, message="Move the block")
        tick(window)
        seen.append(message(window).rstrip("\n") == LAST)
        add_to_message(window, " Corrected.")
        untick(window)
        seen.append(message(window))
        add_to_message(window, " to the right")
        tick(window)
        seen.append(message(window))
        if left == "unticked":
            untick(window)
        seen.append(message(window))
        click(window, OK)

    in_the_window(win, do)

    assert seen[:3] == [True, "Move the block", LAST + " Corrected."]
    assert seen[3] == ("Move the block to the right" if left == "unticked" else LAST + " Corrected.")
    assert win.message_boxes == [] and message_of(folder) == seen[3] and holds_the_flow(folder, flow)
    if left == "unticked":
        assert parents(folder) == [ids[1]] and count(folder) == 3
    else:
        assert parents(folder) == [ids[0]] and count(folder) == 2


@pytest.mark.invariant("AM-1")
def test_amend_with_the_message_emptied_says_what_is_missing_and_changes_nothing(win, tmp_path):
    """Amend ticked and Message emptied: the button says that a message is missing, as for a new commit; the window
    stays, and nothing is saved or committed."""
    folder, flow, _ = a_repository(tmp_path / "flows")
    edit(win.open_flow(flow), 300)
    before = snapshot(folder)
    seen = []

    def do(window):
        tick(window)
        fill(window, **ANA, message="")
        click(window, OK)
        seen.append((window.isVisible(), "Write what changed." in says(window), snapshot(folder) == before))

    in_the_window(win, do)

    assert seen == [(True, True, True)]
    clean(win)


@pytest.mark.invariant("AM-1")
@pytest.mark.invariant("AM-2")
@pytest.mark.parametrize("encoding", ["utf-8", "iso-8859-1"])
def test_a_message_of_several_lines_comes_and_goes_back_as_it_was_written(win, tmp_path, encoding):
    """The last commit's message has accents, <b> and & in its first line, a blank line, a line that begins with #
    and one with spaces before it; it and its author's name are written in UTF-8, or in Latin-1 as Git's setting
    i18n.commitEncoding does. The window shows the first line and the message as written. A line added with a
    character that Latin-1 has not: git reads the new message whole, and the same author."""
    text = "Précios <b>más</b> & coût\n\n# not a comment: a line of the message\n    - às 9 h"
    folder, flow, ids = a_repository(tmp_path / "flows")

    def written(raw: bytes) -> bytes:
        headers = raw.decode("utf-8").split("\n\n", 1)[0]
        if encoding != "utf-8":
            headers += f"\nencoding {encoding.upper()}"
        return f"{headers}\n\n{text}\n".encode(encoding)

    last = rewrite_last(folder, written)
    assert (message_of(folder), "Rosa Díaz <" in author(folder)) == (text, True)  # (git reads it)
    who = author(folder)
    edit(win.open_flow(flow), 300)
    seen = {}

    def do(window):
        tick(window)
        seen.update(message=message(window), says=says(window))
        fill(window, **ANA)
        text_box(window, "Message").moveCursor(QTextCursor.End)
        text_box(window, "Message").insertPlainText("\n10 → 12 €")  # (pasted)
        click(window, OK)

    in_the_window(win, do)

    assert seen["message"].rstrip("\n") == text
    assert "Précios <b>más</b> & coût" in seen["says"], seen["says"]
    assert win.message_boxes == []
    assert head(folder) != last and parents(folder) == [ids[0]]
    assert message_of(folder) == text + "\n10 → 12 €"
    assert author(folder) == who


@pytest.mark.invariant("AM-1")
@pytest.mark.parametrize("flow_is", ["never committed", "in an earlier commit"])
def test_when_the_last_commit_does_not_hold_this_flow_the_window_says_that_amend_adds_it(win, tmp_path, flow_is):
    """The last commit is about other files; this flow was never committed, or changed since an earlier commit. Ticked,
    the window says that Amend adds this flow to that commit. Amended, the commit has its own files as they were and
    this flow as saved."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    if flow_is == "never committed":
        flow = write_flow(folder / "sales.yaml")
    else:
        (folder / "notes.txt").write_bytes(b"three\n")
        ids = [ids[1], commit(folder, "Only the notes", "notes.txt")]
    edit(win.open_flow(flow), 300)
    seen = []

    amend(win, "With the flow", check=lambda window: seen.append(says(window)))

    adds = [line for line in seen[0].splitlines() if re.search(r"\badd(s|ed)?\b", line, re.IGNORECASE)]
    assert adds and flow.name in " ".join(adds), seen[0]
    assert win.message_boxes == [] and parents(folder) == [ids[0]] and message_of(folder) == "With the flow"
    assert changed(folder, ids[1]) == [flow.name]  # (the old last commit and the new one differ only in the flow)
    assert holds_the_flow(folder, flow) and saved_x(flow) == 300 and status(folder) == []


@pytest.mark.invariant("AM-1")
def test_when_the_last_commit_is_signed_the_window_says_that_the_new_one_will_not_be(win, tmp_path):
    """Ticked over a signed commit, the window says that the new one will not be signed, and it is not (the old
    signature is not put on it, where it would be a wrong one). Over one that is not signed, it says nothing of
    signing."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    signature = b"\ngpgsig -----BEGIN SSH SIGNATURE-----\n U1NIU0lHAAAAAQ==\n -----END SSH SIGNATURE-----\n\n"
    signed = rewrite_last(folder, lambda raw: raw.replace(b"\n\n", signature, 1))
    assert "gpgsig" in git(folder, "cat-file", "commit", "HEAD") and message_of(folder) == LAST
    edit(win.open_flow(flow), 300)
    seen = []

    amend(win, "Priced again", check=lambda window: seen.append(says(window)))

    about = [line for line in seen[0].splitlines() if re.search(r"\bsign(ed|ature)\b", line, re.IGNORECASE)]
    assert about and re.search(r"\bnot?\b|n't\b", " ".join(about)), seen[0]
    assert win.message_boxes == [] and head(folder) != signed and parents(folder) == [ids[0]]
    assert "gpgsig" not in git(folder, "cat-file", "commit", "HEAD")

    amend(win, "And again", check=lambda window: seen.append(says(window)))

    assert not re.search(r"\bsign(ed|ature)\b", seen[1], re.IGNORECASE), seen[1]
    assert message_of(folder) == "And again" and parents(folder) == [ids[0]]


# --- AM-2: the commit that replaces it ---------------------------------------------------------------------------

@pytest.mark.invariant("AM-2")
def test_a_mistake_in_the_commit_you_just_made_is_put_right_with_no_git_program(win, tmp_path, monkeypatch):
    """The everyday case, with no git program to be found: Save & Commit twice (the first makes the repository),
    then the block moved again and Amend: the last commit has the new place of the block and the corrected message,
    on top of the first one. The window opened once more: Amend unticked, Message empty; ticked, it is the amended
    commit's message and id; amended again, there are still two commits."""
    flow = write_flow(tmp_path / "nightly" / "report.yaml")
    folder = flow.parent
    tab = win.open_flow(flow)
    no_programs = tmp_path / "no programs"
    no_programs.mkdir()
    path = os.environ["PATH"]
    monkeypatch.setenv("PATH", str(no_programs))
    seen = {}

    edit(tab, 100)
    save_and_commit(win, **ANA, message="Load the orders")
    edit(tab, 200)
    save_and_commit(win, **ANA, message="Prise the orders")
    edit(tab, 300)
    amend(win, "Price the orders", check=lambda window: seen.update(first=message(window)))
    amended_bar = status_bar(win)
    monkeypatch.setenv("PATH", path)

    assert win.message_boxes == [] and not tab.doc.dirty and saved_x(flow) == 300
    assert seen["first"].rstrip("\n") == "Prise the orders"
    assert subjects(folder, "report.yaml") == ["Price the orders", "Load the orders"] and count(folder) == 2
    assert holds_the_flow(folder, flow) and status(folder) == []
    amended, first = head(folder), parents(folder)
    assert amended[:7] in amended_bar  # as after a new commit

    def again(window):
        seen.update(ticked=amend_box(window).isChecked(), empty=message(window))
        tick(window)
        seen.update(second=message(window), says=says(window))
        add_to_message(window, " of the day")
        click(window, OK)

    in_the_window(win, again)

    assert (seen["ticked"], seen["empty"]) == (False, "")
    assert seen["second"].rstrip("\n") == "Price the orders" and amended[:7] in seen["says"], seen
    assert win.message_boxes == [] and parents(folder) == first
    assert subjects(folder, "report.yaml") == ["Price the orders of the day", "Load the orders"]


@pytest.mark.invariant("AM-2")
def test_an_amended_commit_keeps_its_place_its_author_and_its_other_files_and_what_you_staged_stays_staged(
        win, tmp_path):
    """The last commit is somebody else's, with two files besides the flow, and you staged a new file, a change of
    one of those two and a deletion. Amended: the same commit before it, on the same branch; the same author and
    author date, you as its committer, now; the new message; of its files only the flow's differs, as saved. What
    you staged is still staged, and in no commit. Another branch and a tag at the old commit stay there, and Git's
    log of the branch still has it."""
    folder, flow, ids = a_repository(tmp_path / "flows", "flows é/sales report.yaml")
    on = branch(folder)
    git(folder, "branch", "kept")
    git(folder, "tag", "v1")
    (folder / "notes.txt").write_bytes(b"staged by you\n")
    (folder / "new.txt").write_bytes(b"staged by you\n")
    git(folder, "add", "notes.txt", "new.txt")
    git(folder, "rm", "-q", "old.txt")
    staged = ["A  new.txt", "D  old.txt", "M  notes.txt"]
    assert sorted(status(folder)) == staged
    tab = win.open_flow(flow)
    edit(tab, 300)
    who, started = author(folder), time.time()

    amend(win, "Price the orders again\n\nWith today's list.")
    finished = time.time()

    assert win.message_boxes == [] and not tab.doc.dirty and saved_x(flow) == 300
    assert branch(folder) == on and parents(folder) == [ids[0]] and count(folder) == 2
    assert author(folder) == who and who.startswith(ROSA)
    committer, when = git(folder, "log", "-1", "--format=%cn <%ce>|%ct").strip().split("|")
    assert committer == "Ana Lima <ana@example.com>" and started - 2 <= int(when) <= finished + 2
    assert message_of(folder) == "Price the orders again\n\nWith today's list."
    assert changed(folder, ids[1]) == ["flows é/sales report.yaml"] and holds_the_flow(folder, flow)
    assert sorted(status(folder)) == staged
    assert git(folder, "rev-parse", "kept", "v1", f"{on}@{{1}}").split() == [ids[1]] * 3
    git(folder, "fsck", "--strict")


@pytest.mark.invariant("AM-2")
def test_amending_the_first_commit_leaves_it_the_first(win, tmp_path):
    """The repository has one commit: amended, there is still one, with no commit before it, with the new message, the
    flow as saved and its other file."""
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    (folder / "notes.txt").write_bytes(b"one\n")
    first = commit(folder, FIRST, "report.yaml", "notes.txt", author=ROSA, date=WHEN)
    who = author(folder)
    edit(win.open_flow(flow), 300)

    amend(win, "Load every order")

    assert win.message_boxes == [] and head(folder) != first
    assert parents(folder) == [] and count(folder) == 1
    assert (message_of(folder), author(folder)) == ("Load every order", who)
    assert changed(folder, first) == ["report.yaml"] and holds_the_flow(folder, flow) and status(folder) == []


@pytest.mark.invariant("AM-2")
def test_amending_a_merge_keeps_both_commits_before_it(win, tmp_path):
    """The last commit is a merge of another branch: amended, it still has both commits before it, in the same
    order, and what the merge brought."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    on = branch(folder)
    git(folder, "checkout", "-q", "-b", "side", ids[0])
    (folder / "side.txt").write_bytes(b"side\n")
    side = commit(folder, "Side", "side.txt")
    git(folder, "checkout", "-q", on)
    git(folder, *SETUP, "merge", "-q", "--no-ff", "-m", "Merge the side", "side")
    merge = head(folder)
    assert parents(folder) == [ids[1], side]
    edit(win.open_flow(flow), 300)

    amend(win, "Merge the side, and move the block")

    assert win.message_boxes == [] and head(folder) != merge
    assert parents(folder) == [ids[1], side] and message_of(folder) == "Merge the side, and move the block"
    assert changed(folder, merge) == ["report.yaml"] and holds_the_flow(folder, flow) and status(folder) == []


@pytest.mark.invariant("AM-2")
def test_with_the_flow_unchanged_only_the_message_is_amended(win, tmp_path):
    """The flow is as in the last commit, and only the message is corrected: the commit is amended (a Save & Commit
    without Amend would say that there is nothing new); its files are the same."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    tab = win.open_flow(flow)
    edit(tab, 200)
    assert win.save(tab)
    ids = [ids[1], commit(folder, "Prise every order", "report.yaml")]

    amend(win, "Price every order")

    assert win.message_boxes == [] and "Nothing new" not in status_bar(win)
    assert message_of(folder) == "Price every order" and parents(folder) == [ids[0]]
    assert changed(folder, ids[1]) == [] and status(folder) == []


@pytest.mark.invariant("AM-2")
def test_an_amend_that_would_leave_the_commit_with_no_change_is_refused_and_says_to_untick_amend(win, tmp_path):
    """The last commit changed only this flow, and the flow is again as it was before it: the amend is refused, saying
    so and to untick Amend; the flow is saved, and the commits and what is staged stay as they are. Done as it says,
    the flow is committed as a change of its own, on top."""
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    tab, ids = versions(win, flow, [FIRST, "Move the block"])  # (at x = 100, then at 200)
    edit(tab, 100)

    amend(win, "Do not move it")

    text = refused(win, flow, 100)
    assert re.search(r"\bbefore\b", text) and re.search(r"\buntick\b.*\bAmend\b", text, re.IGNORECASE | re.DOTALL), text
    assert head(folder) == ids[1] and status(folder) == [" M report.yaml"]

    save_and_commit(win, **ANA, message="Back to its place")

    assert win.message_boxes == [] and parents(folder) == [ids[1]] and message_of(folder) == "Back to its place"
    assert holds_the_flow(folder, flow) and status(folder) == []


@pytest.mark.invariant("AM-2")
@pytest.mark.parametrize("last", ["has other changes", "was empty"])
def test_a_commit_with_other_changes_or_that_was_empty_before_is_amended(win, tmp_path, last):
    """The flow is again as it was before the last commit, which changed another file too: amended, that change is what
    the commit has left. Or the last commit was made with no change at all, and only its message is corrected: it is
    amended too."""
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    tab, ids = versions(win, flow, [FIRST])
    if last == "has other changes":
        (folder / "notes.txt").write_bytes(b"one\n")
        edit(tab, 200)
        assert win.save(tab)
        commit(folder, "Move the block", "report.yaml", "notes.txt")
        edit(tab, 100)
    else:
        git(folder, *SETUP, "commit", "-q", "--allow-empty", "-m", "Relese 1")
    old = head(folder)

    amend(win, "Release 1")

    assert win.message_boxes == [] and head(folder) != old
    assert parents(folder) == ids and message_of(folder) == "Release 1"
    assert changed(folder, ids[0]) == (["notes.txt"] if last == "has other changes" else [])
    assert saved_x(flow) == 100 and holds_the_flow(folder, flow) and status(folder) == []


@pytest.mark.invariant("AM-2")
def test_commit_history_shows_the_amended_commit_in_place_of_the_old_one(win, qtbot, tmp_path):
    """Commit History is open while you amend: its first card is the amended commit, with the new message; the old
    one is no longer listed, and the version before it still is."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    tab = win.open_flow(flow)
    window = commit_history.open_history(win, qtbot, "report.yaml")
    assert window.ids(ids) == ids[::-1]
    win.tabs.setCurrentWidget(tab)
    edit(tab, 300)

    amend(win, "Price every order")

    new = head(folder)
    assert new not in ids and win.message_boxes == []

    def replaced():
        assert window.ids([new, *ids]) == [new, ids[0]]
        assert "Price every order" in window.cards()[0]
    qtbot.waitUntil(replaced, timeout=5_000)


@pytest.mark.invariant("AM-2")
def test_the_open_commit_history_of_another_flow_shows_the_amended_commit_too(win, qtbot, tmp_path):
    """The last commit changed two flows. The Commit History of one is open while you amend from the other: it shows
    the amended commit, with the new message, in place of the old one, which is no commit of the branch any more."""
    folder = new_repo(tmp_path / "flows")
    names = ["report.yaml", "costs.yaml"]
    report, costs = [write_flow(folder / name) for name in names]
    first = commit(folder, FIRST, *names)
    for flow in (report, costs):
        write_flow(flow, x=100)
    old = commit(folder, LAST, *names)
    win.open_flow(costs)
    window = commit_history.open_history(win, qtbot, "costs.yaml")
    assert window.ids([old, first]) == [old, first]
    edit(win.open_flow(report), 300)

    amend(win, "Price every order")

    new = head(folder)
    assert new not in (old, first) and win.message_boxes == []

    def replaced():
        assert window.ids([new, old, first]) == [new, first]
        assert "Price every order" in window.cards()[0]
    qtbot.waitUntil(replaced, timeout=5_000)


@pytest.mark.invariant("AM-2")
def test_when_another_program_commits_while_the_window_is_open_nothing_is_amended(win, tmp_path):
    """Amend is ticked for the commit the window names; before you press the button, another program commits. It is
    refused, saying that the last commit is another one now: that commit, the one the window named and what is
    staged stay as they are. The flow is saved, as whenever a commit fails, and the message says both."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    edit(win.open_flow(flow), 300)
    theirs = {}

    def another_commits(_window):
        (folder / "notes.txt").write_bytes(b"theirs\n")
        theirs["id"] = commit(folder, "From another program", "notes.txt")
        (folder / "new.txt").write_bytes(b"staged there\n")
        git(folder, "add", "new.txt")

    amend(win, "Priced again", check=another_commits)

    text = refused(win, flow, 300)
    assert re.search(r"\blast commit\b", text) and re.search(r"\b(another|changed|different|no longer)\b", text), text
    assert head(folder) == theirs["id"] and parents(folder) == [ids[1]] and count(folder) == 3
    assert lines(folder, "diff", "--cached", "--name-status") == ["A\tnew.txt"]


@pytest.mark.invariant("AM-2")
def test_an_amend_while_another_program_uses_the_repository_changes_nothing_in_it_and_works_after(win, tmp_path):
    """Another program holds the repository (its index.lock is there): the amend is refused with that reason, and
    the last commit and what is staged stay as they are. Once the lock is gone, the same amend goes through."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    edit(win.open_flow(flow), 300)
    lock, index = folder / ".git" / "index.lock", (folder / ".git" / "index").read_bytes()
    lock.write_bytes(b"")

    amend(win, "Priced again")

    assert "index.lock" in refused(win, flow, 300)
    assert head(folder) == ids[1] and (folder / ".git" / "index").read_bytes() == index and lock.exists()

    lock.unlink()
    amend(win, "Priced again")

    assert win.message_boxes == [] and message_of(folder) == "Priced again" and parents(folder) == [ids[0]]
    assert holds_the_flow(folder, flow) and status(folder) == []


@pytest.mark.invariant("AM-2")
@pytest.mark.parametrize("where", ["git has committed there before", "HEAD's log is missing", "a new repository",
                                   "a linked worktree"])
def test_git_reflog_lists_what_you_commit_and_amend_and_finds_the_commit_that_was_replaced(
        win, tmp_path, monkeypatch, where):
    """`git reflog` is where people look for a commit that was replaced. It lists your commit, its amend and the commit
    of a Save as, in Git's own words, after what it listed before; the replaced commit is there, whole. The log of the
    branch says the same. A linked worktree has a `git reflog` of its own: the other folder's stays as it was."""
    main = folder = tmp_path / "flows"
    if where == "a new repository":
        flow, before = write_flow(folder / "report.yaml"), []
    else:
        folder, flow, _ = a_repository(folder)
        main = folder
        if where == "a linked worktree":
            folder = tmp_path.resolve() / "mine"
            git(main, "worktree", "add", "-q", "-b", "mine", folder)
            flow = folder / "report.yaml"
        before = lines(folder, "reflog", "--format=%gs")
        if where == "HEAD's log is missing":
            (folder / ".git" / "logs" / "HEAD").unlink()
            before = []  # (without it, git reflog lists the branch's; Git starts it with its next commit)
    elsewhere = logged(main, "HEAD") if main != folder else None
    last = head(folder) if where != "a new repository" else "0" * 40

    edit(win.open_flow(flow), 300)
    save_and_commit(win, **ANA, message="Move the blok")
    replaced = head(folder)
    edit(win.current, 400)
    amend(win, "Move the block")
    amended = head(folder)
    save_as_copy(win, monkeypatch, folder / "copy.yaml")

    assert win.message_boxes == []
    commit_as = "commit" if last.strip("0") else "commit (initial)"
    ours = [(amended, head(folder), "commit: Copy report.yaml to copy.yaml (Save as)"),
            (replaced, amended, "commit (amend): Move the block"), (last, replaced, f"{commit_as}: Move the blok")]
    assert lines(folder, "reflog", "--format=%gs") == [done for *_, done in ours] + before
    assert logged(folder, "HEAD")[:3] == logged(folder, f"refs/heads/{branch(folder)}")[:3] == ours
    assert git(folder, "rev-parse", "HEAD@{2}").strip() == replaced
    assert "x: 300" in git(folder, "show", "HEAD@{2}:report.yaml")
    if main != folder:
        assert logged(main, "HEAD") == elsewhere


@pytest.mark.invariant("AM-2")
@pytest.mark.parametrize("off, there", [("false", "both"), ("Off", "the branch's"), ("no", "HEAD's"), ("0", "none"),
                                        ("", "none"), ("true", "none"), ("always", "none"), (None, "none")])
def test_with_the_reflog_turned_on_or_off_each_log_is_written_where_git_writes_it(
        win, tmp_path, git_config, off, there):
    """core.logAllRefUpdates of your Git config says whether Git starts a log that is not there yet; one that is there
    it goes on writing. The same commit and the same amend, made by Taskloom and by git in a copy of the folder, leave
    the same logs."""
    folder, flow, _ = a_repository(tmp_path / "flows")
    ref = f"refs/heads/{branch(folder)}"
    if off is not None:
        git_config.write_text(f"[core]\n\tlogAllRefUpdates = {off}\n", encoding="utf-8")
    git(folder, "config", "--unset", "core.logAllRefUpdates")
    for name, log in (("HEAD's", "HEAD"), ("the branch's", ref)):
        if there not in ("both", name):
            (folder / ".git" / "logs" / log).unlink()
    gits = shutil.copytree(folder, tmp_path / "gits")

    edit(win.open_flow(flow), 300)
    save_and_commit(win, **ANA, message="Move the blok")
    amend(win, "Move the block")
    (gits / "report.yaml").write_bytes(flow.read_bytes())
    commit(gits, "Move the blok", "report.yaml")
    git(gits, *SETUP, "commit", "-q", "--amend", "-m", "Move the block")

    assert win.message_boxes == [] and message_of(folder) == message_of(gits) == "Move the block"
    for log in ("HEAD", ref):
        ours, theirs = logged(folder, log), logged(gits, log)
        assert (ours and [done for *_, done in ours]) == (theirs and [done for *_, done in theirs]), log


@pytest.mark.invariant("AM-2")
def test_a_hook_that_refuses_does_not_run_for_an_amend_as_for_any_commit_of_taskloom(win, tmp_path):
    """The repository has hooks that refuse every commit. Taskloom's commits run no hooks (as the guide says), and an
    amend neither: the commit is amended, and no hook ran."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    ran = tmp_path / "ran.txt"
    for name in ("pre-commit", "commit-msg"):
        hook = folder / ".git" / "hooks" / name
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(f'#!/bin/sh\necho {name} >> "{ran.as_posix()}"\nexit 1\n'.encode())
        hook.chmod(0o755)
    fails(folder, "commit", "--amend", "-m", "by git")
    assert ran.read_text().split() == ["pre-commit"]  # (they do refuse)
    edit(win.open_flow(flow), 300)

    amend(win, "Priced again")

    assert win.message_boxes == [] and message_of(folder) == "Priced again" and parents(folder) == [ids[0]]
    assert ran.read_text().split() == ["pre-commit"]


@pytest.mark.invariant("AM-2")
@pytest.mark.parametrize("state", ["detached HEAD", "merge", "rebase"])
def test_with_no_branch_or_a_merge_or_rebase_going_on_it_refuses_before_the_window_as_without_amend(
        win, tmp_path, monkeypatch, state):
    """No branch checked out, or a merge or a rebase stopped half way: "Cannot Save & Commit", with no window and so
    nothing to amend; no file changed, in the repository or of the flow. (Passes before Amend is there: a guard.)"""
    if state == "rebase":
        folder, flow, ids = a_repository(tmp_path / "flows")
        git(folder, "checkout", "-q", "-b", "side", ids[0])
        (folder / "notes.txt").write_bytes(b"side\n")
        commit(folder, "Side", "notes.txt")
        fails(folder, "rebase", ids[1])
        assert (folder / ".git" / "rebase-merge").exists()
    else:
        folder, flow, _ = refusal(state, tmp_path, monkeypatch)
    edit(win.open_flow(flow), 300)
    before = snapshot(folder)

    opened = windows_opened(win, lambda: menu(win, SAVE_AND_COMMIT).trigger())

    _, title, text = one_box(win)
    assert title == "Cannot Save & Commit" and re.search("detached HEAD|in the middle of a", text), text
    assert opened == [] and snapshot(folder) == before
    clean(win)


# --- AM-3: when Amend is grey ------------------------------------------------------------------------------------

def grey(win, reason: str) -> str:
    """Save & Commit's window: Amend is grey and unticked, a click on it does nothing, and the window says `reason` (a
    pattern). The button then makes a new commit, "A new one". What the window said."""
    seen = {}

    def do(window):
        box = amend_box(window)
        seen.update(grey=not box.isEnabled(), says=says(window))
        box.click()
        seen.update(after=(box.isChecked(), message(window)))
        fill(window, **ANA, message="A new one")
        click(window, OK)

    in_the_window(win, do)
    assert seen["grey"], f"Amend can be ticked. The window says:\n{seen['says']}"
    assert seen["after"] == (False, "")
    assert re.search(reason, seen["says"], re.IGNORECASE), seen["says"]
    assert win.message_boxes == []
    return seen["says"]


@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("how", ["pushed", "the remote is ahead", "to a branch no longer followed", "just cloned"])
def test_amend_is_grey_when_the_last_commit_is_on_a_remote_branch(win, tmp_path, how):
    """The last commit was pushed; or pushed, and somebody else pushed one on top of it since; or pushed under
    another name to a remote not called origin, which the branch no longer follows; or it came with the clone.
    Amend is grey, and the window names the commit and says that it is pushed. Save & Commit makes a new commit on
    top of it."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    remote = bare(tmp_path / "remote.git")
    name = "backup" if how == "to a branch no longer followed" else "origin"
    git(folder, "remote", "add", name, remote)
    if how == "to a branch no longer followed":
        git(folder, "push", "-q", "-u", name, "HEAD:refs/heads/shared")
        git(folder, "branch", "--unset-upstream")
    else:
        git(folder, "push", "-q", "-u", name, "HEAD")
    if how == "the remote is ahead":
        commit_from_elsewhere(remote, tmp_path)
        git(folder, "fetch", "-q")
        assert git(folder, "rev-list", "--count", "HEAD..@{upstream}").strip() == "1"
    if how == "just cloned":
        git(tmp_path, "clone", "-q", remote, tmp_path / "clone")
        folder = (tmp_path / "clone").resolve()
        flow = folder / "report.yaml"
    edit(win.open_flow(flow), 300)

    told = grey(win, PUSHED)

    assert ids[1][:7] in told and "Price the orders" in told, told
    assert parents(folder) == [ids[1]] and message_of(folder) == "A new one" and holds_the_flow(folder, flow)


@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("how", ["pushed", "fetched"])
def test_a_last_commit_pushed_while_the_window_is_open_is_not_amended(win, tmp_path, how):
    """Amend is ticked; before you press the button, another program pushes the last commit, or fetches a remote branch
    that has it by now (somebody took it from here). It is refused with the reason of the grey box: the flow is
    saved, nothing is committed or staged. The window opened again: Amend is grey."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    remote = bare(tmp_path / "remote.git")
    git(folder, "remote", "add", "origin", remote)
    if how == "fetched":
        git(remote, "fetch", "-q", folder, "HEAD:refs/heads/shared")
    assert lines(folder, "for-each-ref", "refs/remotes") == []  # (nothing of it is known here yet)
    edit(win.open_flow(flow), 300)

    def on_a_remote_branch(_window):
        git(folder, *(["push", "-q", "origin", "HEAD"] if how == "pushed" else ["fetch", "-q", "origin"]))
        assert ids[1] in git(folder, "for-each-ref", "refs/remotes")

    amend(win, "Priced again", check=on_a_remote_branch)

    text = refused(win, flow, 300)
    assert re.search(PUSHED, text, re.IGNORECASE), text
    assert head(folder) == ids[1] and status(folder) == [" M report.yaml"]
    grey(win, PUSHED)


@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("where", ["no repository yet", "a repository just made", "a new branch with no commit"])
def test_amend_is_grey_when_there_is_no_commit_yet(win, tmp_path, where):
    """The flow's folder has no repository, or one with no commit, or the branch is a new one with no commit (others
    have some): Amend is grey, and the window says that there is no commit yet. Save & Commit makes the first one."""
    flow = write_flow(tmp_path / "flows" / "report.yaml")
    folder = flow.parent
    if where != "no repository yet":
        new_repo(folder)
    if where == "a new branch with no commit":
        commit(folder, FIRST, "report.yaml")
        git(folder, "checkout", "-q", "--orphan", "fresh")
    edit(win.open_flow(flow), 300)

    grey(win, r"\bno commits?\b|\bnot\b.*\bcommits?\b.*\byet\b|\bnothing\b.*\bamend\b")

    assert parents(folder) == [] and count(folder) == 1 and message_of(folder) == "A new one"
    assert holds_the_flow(folder, flow)


@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("where", ["no remote", "a remote never pushed to", "on top of a pushed commit",
                                   "the remote went another way", "the remote branch is gone", "a shallow clone"])
def test_a_last_commit_on_no_remote_branch_this_computer_knows_of_can_be_amended(win, tmp_path, where):
    """There is no remote; or nothing was pushed to it; or only the commit before was; or the remote branch has another
    commit after that one; or the branch it was pushed to was deleted there and is no longer known here (its default
    branch, so that origin/HEAD points at nothing); or it was made in a clone with only the newest commit. Amend can be
    ticked and amends, on top of the same commit; what is known of the remote stays the same."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    remote = bare(tmp_path / "remote.git")
    if where != "no remote":
        git(folder, "remote", "add", "origin", remote)
    if where in ("on top of a pushed commit", "the remote went another way"):
        git(folder, "push", "-q", "origin", f"{ids[0]}:refs/heads/{branch(folder)}")
    if where == "the remote went another way":
        commit_from_elsewhere(remote, tmp_path)
        git(folder, "fetch", "-q", "origin")
    if where == "the remote branch is gone":
        git(folder, "push", "-q", "-u", "origin", "HEAD:refs/heads/topic")
        git(folder, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/topic")
        git(remote, "update-ref", "-d", "refs/heads/topic")
        git(folder, "fetch", "-q", "--prune", "origin")
        assert lines(folder, "for-each-ref", "refs/remotes") == []
    if where == "a shallow clone":
        git(folder, "push", "-q", "origin", "HEAD")
        folder = (tmp_path / "clone").resolve()
        git(tmp_path, "clone", "-q", "--depth", "1", remote.as_uri(), folder)
        flow = write_flow(folder / "report.yaml", x=200)
        ids = [ids[1], commit(folder, LAST, "report.yaml")]
        assert count(folder) == 2
    known = git(folder, "for-each-ref", "refs/remotes")
    edit(win.open_flow(flow), 300)

    amend(win, "Price every order")

    assert win.message_boxes == [] and head(folder) != ids[1]
    assert parents(folder) == [ids[0]] and message_of(folder) == "Price every order"
    assert holds_the_flow(folder, flow) and status(folder) == []
    assert git(folder, "for-each-ref", "refs/remotes") == known
