"""Save & Commit with its Amend box, word for word and as Git reads it back (docs/promises/save-as-and-amend.yaml, AM-1
to AM-3). Each test sees mistakes that the tests of test_amend_commit.py let through: a sentence that is cut off or
names another commit, a window with a line you cannot read, a file mode or a line of Git's log that is wrong.

Driven through the real editor (the `win` fixture) and its Save & Commit window, as test_amend_commit.py; what Taskloom
left is read back with the real git program."""

import datetime as dt
import os
import re
import stat

import dulwich.object_store
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

import tests.test_commit_history as commit_history  # noqa: E402
import tests.test_save_and_commit as save_and_commit_tests  # noqa: E402
from tests.test_amend_commit import (FIRST, LAST, OTHERS, ROSA, WHEN, a_repository, amend, amend_box,  # noqa: E402
                                     bare, branch, in_the_window, logged, message, message_of, parents, rewrite_last,
                                     says, tick)
from tests.test_reusable_block import text_box  # noqa: E402
from tests.test_save_and_commit import (ANA, SETUP, commit, edit, git, head, lines, needs_git, new_repo,  # noqa: E402
                                        one_box, save_and_commit, status, status_bar, write_flow)

pytestmark = needs_git
git_config = save_and_commit_tests.git_config  # autouse fixtures of those files, bound here (not imported: pyflakes)
windows_closed = commit_history.windows_closed

LOCAL = dt.datetime.fromisoformat(WHEN).astimezone().strftime("%Y-%m-%d %H:%M")  # WHEN, on this computer's clock
HUNDRED = "Price the orders with the list of the day before, and leave out the ones that were sent back late ok"
SIGNATURE = b"\ngpgsig -----BEGIN SSH SIGNATURE-----\n U1NIU0lHAAAAAQ==\n -----END SSH SIGNATURE-----\n\n"


def texts(window) -> list[str]:
    """The texts the window shows, one for each label or box, as you read them."""
    return sorted(says(window).splitlines())


def shows(folder, flow, about: str, in_place="", inside="") -> list[str]:
    """The texts a window for `flow` must show, with `about` under its Amend box."""
    saves = (f"Saves {flow.name} and commits it, and only it, to the Git repository in {folder}, on branch "
             f"{branch(folder)}{in_place}.{inside}")
    return sorted([saves, "Name", "Email", "Amend the last commit", about, "Message"])


def look(win, do):
    """File → Save & Commit…, do(window) in its window, and Cancel."""
    in_the_window(win, do)
    assert win.message_boxes == []


# --- AM-1: what the window says ----------------------------------------------------------------------------------

@pytest.mark.invariant("AM-1")
@pytest.mark.parametrize("others, text, first_line, stay", [
    (OTHERS, LAST, "Price the orders", "; its 2 other files stay as they are"),
    (["notes.txt"], HUNDRED, HUNDRED, "; its other file stays as it is"),
    ([], HUNDRED + "!", HUNDRED[:99] + "…", "")], ids=["two other files", "one other file", "no other file"])
def test_the_window_names_the_last_commit_and_says_what_amend_changes(win, tmp_path, others, text, first_line, stay):
    """The last commit holds the flow and two other files, one, or none. Under the Amend box: its first 7 signs, its
    message's first line (whole up to 100 characters, else 99 and an ellipsis) and when it was made, on this computer's
    clock. Ticked, also that only its message and the flow change, and what stays. The window is the editor's own."""
    assert len(HUNDRED) == 100
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    commit(folder, FIRST, "report.yaml")
    write_flow(flow, x=100)
    for name in others:
        (folder / name).write_bytes(b"two\n")
    last = commit(folder, text, "report.yaml", *others, author=ROSA, date=WHEN)
    win.open_flow(flow)
    about = f"{last[:7]} {first_line} · {LOCAL}"

    def do(window):
        assert window.parentWidget() is win
        assert texts(window) == shows(folder, flow, about)
        tick(window)
        assert texts(window) == shows(folder, flow, f"{about} Only its message and report.yaml change{stay}.",
                                      in_place=", in place of the last commit")

    look(win, do)


@pytest.mark.invariant("AM-1")
def test_the_window_says_that_amend_adds_the_flow_and_that_the_new_commit_is_not_signed(win, tmp_path):
    """The flow is in a folder of the repository and was never committed; the last commit has one file and is signed.
    The window says that the flow's folder is inside the repository; ticked, that the commit does not hold the flow and
    Amend adds it, that its other file stays, and that the new one will not be signed."""
    folder = new_repo(tmp_path / "flows")
    (folder / "notes.txt").write_bytes(b"one\n")
    commit(folder, "Notes", "notes.txt", author=ROSA, date=WHEN)
    last = rewrite_last(folder, lambda raw: raw.replace(b"\n\n", SIGNATURE, 1))
    flow = write_flow(folder / "daily" / "sales.yaml")
    win.open_flow(flow)
    about, inside = f"{last[:7]} Notes · {LOCAL}", " The flow's folder is inside that repository."

    def do(window):
        assert texts(window) == shows(folder, flow, about, inside=inside)
        tick(window)
        assert texts(window) == shows(
            folder, flow, f"{about} It does not hold sales.yaml: Amend adds it; its other file stays as it is. "
            "It is signed; the new one will not be.", in_place=", in place of the last commit", inside=inside)

    look(win, do)


@pytest.mark.invariant("AM-1")
def test_the_window_stays_narrow_and_every_line_of_it_can_be_read(win, tmp_path):
    """A last commit whose first line is 100 characters long. The window stays about 560 wide: its sentences go on in
    the next line. Every one is whole, also those that ticking Amend adds; Message has room for some lines, no more.
    The Amend box is in line with the boxes, and what is said of the commit is under it, moved in and fainter than the
    rest."""
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    (folder / "notes.txt").write_bytes(b"one\n")
    last = commit(folder, HUNDRED, "report.yaml", "notes.txt")
    win.open_flow(flow)

    def drawn(label) -> tuple[int, int]:
        """Where the text begins (pixels from the left), and how much its colour differs from the one behind it."""
        image = label.grab().toImage()
        behind = image.pixelColor(0, 0).lightness()
        columns = [max(abs(image.pixelColor(x, y).lightness() - behind) for y in range(image.height()))
                   for x in range(image.width())]
        return next(x for x, most in enumerate(columns) if most > 40) / image.devicePixelRatio(), max(columns)

    def left(widget, window) -> int:
        return widget.mapTo(window, QPoint(0, 0)).x()

    def do(window):
        for state in ("as it opens", "ticked"):
            if state == "ticked":
                tick(window)
            QApplication.processEvents()
            shown = [label for label in window.findChildren(QLabel) if label.isVisible() and label.text()]
            cut = [label.text() for label in shown if label.height() < label.heightForWidth(label.width())]
            assert cut == [] and window.width() <= 600, (state, window.width(), cut)
            assert 96 <= text_box(window, "Message").height() <= 200, state
        assert abs(left(amend_box(window), window) - left(text_box(window, "Name"), window)) <= 5
        (saves,) = [label for label in shown if "commits it" in label.text()]
        (about,) = [label for label in shown if last[:7] in label.text()]
        assert about.mapTo(window, QPoint(0, 0)).y() >= amend_box(window).mapTo(window, QPoint(0, 0)).y()
        (saves_at, strong), (about_at, faint) = drawn(saves), drawn(about)
        assert about_at >= saves_at + 15 and faint <= strong - 30, (saves_at, strong, about_at, faint)

    look(win, do)


@pytest.mark.invariant("AM-1")
def test_a_message_of_another_program_comes_as_it_was_written_signs_that_cannot_be_read_marked(win, tmp_path):
    """The last commit was made by a program that writes Latin-1 without saying so. Its message begins with spaces and
    ends in an X. The window shows it with a mark where a sign cannot be read; ticked, Message holds it, spaces and X
    too, and it can be amended."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    text = "  Preços of the table\n\nPriced in sheet X"
    last = rewrite_last(folder, lambda raw: raw.split(b"\n\n", 1)[0] + f"\n\n{text}\n".encode("iso-8859-1"))
    edit(win.open_flow(flow), 300)
    seen = []

    def check(window):
        seen.append(message(window))
        assert f"{last[:7]} Pre\ufffdos of the table · {LOCAL} " in says(window)

    amend(win, "Priced again", check)

    assert seen == [text.replace("ç", "\ufffd")]
    assert win.message_boxes == [] and message_of(folder) == "Priced again" and parents(folder) == [ids[0]]


# --- AM-2: the commit that replaces it, as Git reads it ----------------------------------------------------------

@pytest.mark.invariant("AM-2")
def test_git_finds_a_first_commit_one_more_and_an_amend_as_it_would_write_them(win, tmp_path):
    """In a repository just made: the flow committed, committed again, and that commit amended. The status bar names
    the new commit by its first 7 signs. Git's log of the branch has the three, each called as Git calls its own; the
    amend is dated in this computer's time zone; the flow is a plain file, and git's check finds nothing wrong."""
    folder = new_repo(tmp_path / "flows")
    flow = write_flow(folder / "report.yaml")
    tab = win.open_flow(flow)
    for x, text in ((100, "Load"), (200, "Load all")):
        edit(tab, x)
        save_and_commit(win, **ANA, message=text)

    amend(win, "Load all the orders")

    assert win.message_boxes == []
    assert status_bar(win) == (f"Saved report.yaml and amended the last commit in {folder} ({branch(folder)}, "
                               f"{head(folder)[:7]}).")
    assert lines(folder, "reflog", "show", "--format=%gs", branch(folder)) == [
        "commit (amend): Load all the orders", "commit: Load all", "commit (initial): Load"]
    seconds, zone = re.search(r"^committer .*> (\d+) (\S+)$", git(folder, "cat-file", "commit", "HEAD"), re.M).groups()
    assert zone == dt.datetime.fromtimestamp(int(seconds)).astimezone().strftime("%z")
    assert git(folder, "ls-files", "-s").split()[0] == "100644" and status(folder) == []
    git(folder, "-c", "fsck.badFilemode=error", "fsck", "--strict")  # (it would refuse)


@pytest.mark.invariant("AM-2")
def test_on_a_branch_that_is_another_name_of_a_branch_the_reflog_of_each_name_has_your_commits(win, tmp_path):
    """The branch checked out, "today", is only another name of the branch "work" (git symbolic-ref), which has no
    commit yet. You commit the flow and amend that commit: the logs of HEAD (`git reflog`), of "today" and of "work"
    all have both, as Git writes its own there."""
    folder = new_repo(tmp_path / "flows")
    git(folder, "symbolic-ref", "refs/heads/today", "refs/heads/work")
    git(folder, "symbolic-ref", "HEAD", "refs/heads/today")
    win.open_flow(write_flow(folder / "report.yaml"))

    save_and_commit(win, **ANA, message="Load")
    replaced = head(folder)
    edit(win.current, 100)
    amend(win, "Load all")

    assert win.message_boxes == [] and message_of(folder, "work") == "Load all"
    for name in ("HEAD", "refs/heads/today", "refs/heads/work"):
        assert logged(folder, name) == [(replaced, head(folder), "commit (amend): Load all"),
                                        ("0" * 40, replaced, "commit (initial): Load")], name


@pytest.mark.invariant("AM-2")
def test_with_the_reflog_turned_off_a_repository_without_logs_gets_none(win, tmp_path):
    """core.logAllRefUpdates is false, the usual way to turn Git's logs off, and there is none yet. A commit and its
    amend start none, as Git's own do not."""
    folder = new_repo(tmp_path / "flows")
    git(folder, "config", "core.logAllRefUpdates", "false")
    win.open_flow(write_flow(folder / "report.yaml"))

    save_and_commit(win, **ANA, message="Load")
    edit(win.current, 100)
    amend(win, "Load all")

    assert win.message_boxes == [] and message_of(folder) == "Load all"
    assert logged(folder, "HEAD") is None and logged(folder, f"refs/heads/{branch(folder)}") is None


@pytest.mark.invariant("AM-2")
def test_the_reflog_does_not_list_a_commit_made_on_a_branch_you_have_just_left(win, tmp_path, monkeypatch):
    """Another program checks out a new branch at the very moment the commit is made, after Taskloom read which branch
    you are on. The commit goes on the branch that the window named, and is in its log. `git reflog` tells where HEAD
    has been, and HEAD is on the new branch, which did not move: it does not list the commit."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    named, make_tree = branch(folder), dulwich.object_store.commit_tree_changes

    def left_meanwhile(*args):
        if branch(folder) == named:
            git(folder, "checkout", "-q", "-b", "other")
        return make_tree(*args)

    monkeypatch.setattr(dulwich.object_store, "commit_tree_changes", left_meanwhile)
    edit(win.open_flow(flow), 300)

    save_and_commit(win, **ANA, message="Move the block")

    assert win.message_boxes == [] and branch(folder) == "other" and head(folder) == ids[1]
    assert message_of(folder, named) == "Move the block"
    assert logged(folder, f"refs/heads/{named}")[0][2] == "commit: Move the block"
    assert logged(folder, "HEAD")[0] == (ids[1], ids[1], f"checkout: moving from {named} to other")


@pytest.mark.invariant("AM-2")
def test_a_flow_that_git_holds_as_executable_stays_so_and_nothing_else_is_staged(win, tmp_path):
    """Git holds the flow as an executable file, and does not look at the file's own mark for it (as on Windows). After
    a commit, after another with nothing new, and after an amend, Git still holds it so, with nothing left to
    commit."""
    folder = new_repo(tmp_path / "flows")
    git(folder, "config", "core.fileMode", "false")
    flow = write_flow(folder / "report.yaml")
    git(folder, "add", "report.yaml")
    git(folder, "update-index", "--chmod=+x", "report.yaml")
    git(folder, *SETUP, "commit", "-q", "-m", FIRST)
    held = []

    def holds():
        held.append((git(folder, "ls-tree", "HEAD", "report.yaml").split()[0], status(folder)))

    holds()
    edit(win.open_flow(flow), 300)
    save_and_commit(win, **ANA, message="Move the block")
    holds()
    save_and_commit(win, **ANA, message="Nothing")
    assert "Nothing new to commit" in status_bar(win)
    holds()
    edit(win.current, 400)
    amend(win, "Move the block further")
    holds()

    assert win.message_boxes == [] and message_of(folder) == "Move the block further"
    assert held == [("100755", [])] * 4


@pytest.mark.invariant("AM-2")
@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("meanwhile", ["another branch", "another commit", "undone", "pushed", "as before it"])
def test_a_refused_amend_says_exactly_what_changed_and_what_to_do(win, tmp_path, meanwhile):
    """Amend is ticked; before you press the button, another branch is checked out, or somebody commits, or takes the
    branch's commits back, or pushes the last one. Or the flow is again as it was before the last commit, which changed
    nothing else. The message says that the flow is saved and not committed, which branch or commit it is now and
    which it was, and what to do."""
    folder, flow, ids = a_repository(tmp_path / "flows")
    tab, main, fix = win.open_flow(flow), branch(folder), "Untick Amend to make a new commit"
    if meanwhile == "as before it":
        ids = []
        for x in (300, 400):
            edit(tab, x)
            assert win.save(tab)
            ids.append(commit(folder, f"Move it to {x}", "report.yaml"))
    edit(tab, 300)
    git(folder, "remote", "add", "origin", bare(tmp_path / "remote.git"))
    now = []

    def check(_window):
        if meanwhile == "another branch":
            git(folder, "checkout", "-q", "-b", "topic")
        elif meanwhile == "another commit":
            (folder / "notes.txt").write_bytes(b"theirs\n")
            now.append(commit(folder, "Theirs", "notes.txt"))
        elif meanwhile == "undone":
            git(folder, "update-ref", "-d", "HEAD")
        elif meanwhile == "pushed":
            git(folder, "push", "-q", "origin", "HEAD")

    amend(win, "Priced again", check)

    was = ids[1][:7]
    why = {"another branch": f"the branch checked out is topic now, not {main}",
           "another commit": f"the last commit of {main} is another one now ({(now or [''])[0][:7]}), not {was}",
           "undone": f"the last commit of {main} is another one now (none), not {was}",
           "pushed": f"the last commit, {was}, is pushed by now: others may have it, so it can no longer be changed. "
                     f"{fix}",
           "as before it": f"the last commit would have no change left, as report.yaml is again as it was before it. "
                           f"{fix}"}[meanwhile]
    assert one_box(win)[1:] == ("Saved, not committed", f"report.yaml is saved, but it was not committed: {why}.\n\n"
                                "Fix that, then Save & Commit again.")


# --- AM-3: why Amend is grey -------------------------------------------------------------------------------------

@pytest.mark.invariant("AM-3")
@pytest.mark.parametrize("where", ["no repository", "no commit", "pushed", "damaged"])
def test_the_window_says_in_a_whole_sentence_why_amend_is_grey(win, tmp_path, where):
    """There is no repository yet, or no commit; or the last commit is pushed; or Git's list of the files before it is
    gone from the repository (a damaged disk). Amend is grey, and under it is why and what Save & Commit does, with no
    code in it. For a damaged one, a new commit still goes through."""
    folder, about = (tmp_path / "flows").resolve(), "There is no commit yet to amend."
    if where in ("no repository", "no commit"):
        flow = write_flow(folder / "report.yaml")
        if where == "no commit":
            new_repo(folder)
    else:
        folder, flow, ids = a_repository(folder)
    if where == "pushed":
        git(folder, "remote", "add", "origin", bare(tmp_path / "remote.git"))
        git(folder, "push", "-q", "origin", "HEAD")
        about = (f"{ids[1][:7]} Price the orders · {LOCAL} It is already pushed: others may have it, so it can no "
                 "longer be changed. Save & Commit makes a new commit.")
    elif where == "damaged":
        tree = git(folder, "rev-parse", f"{ids[0]}^{{tree}}").strip()
        lost = folder / ".git" / "objects" / tree[:2] / tree[2:]
        lost.chmod(stat.S_IREAD | stat.S_IWRITE)
        lost.unlink()
    edit(win.open_flow(flow), 300)

    def check(window):
        assert not amend_box(window).isEnabled()
        said = says(window)
        if where == "damaged":
            assert re.search(r"^The last commit cannot be read \([^&]+\)\. Save & Commit makes a new commit\.$", said,
                             re.MULTILINE), said
        else:
            assert about in said.splitlines(), said

    save_and_commit(win, **ANA, message="A new one", check=check)

    assert win.message_boxes == [] and message_of(folder) == "A new one"


@pytest.mark.invariant("AM-3")
def test_an_old_commit_that_cannot_be_read_does_not_keep_a_new_one_from_being_amended(win, tmp_path, monkeypatch):
    """Three commits are pushed and one more is made. The oldest one is damaged on the disk. Whether the last commit is
    pushed can be told without it (as in a long history, where going through all of it would take time each time the
    window opens): Amend can be ticked, and amends."""
    folder = new_repo(tmp_path / "flows")
    flow, ids = folder / "report.yaml", []
    for day in (1, 2, 3, 4):
        if day == 4:
            git(folder, "remote", "add", "origin", bare(tmp_path / "remote.git"))
            git(folder, "push", "-q", "origin", "HEAD")
        monkeypatch.setenv("GIT_COMMITTER_DATE", f"2026-02-0{day}T10:00:00+00:00")
        write_flow(flow, x=day)
        ids.append(commit(folder, f"Day {day}", "report.yaml"))
    monkeypatch.delenv("GIT_COMMITTER_DATE")
    oldest = folder / ".git" / "objects" / ids[0][:2] / ids[0][2:]
    oldest.chmod(stat.S_IREAD | stat.S_IWRITE)
    oldest.write_bytes(oldest.read_bytes()[:20])
    edit(win.open_flow(flow), 300)

    amend(win, "The fourth day")

    assert win.message_boxes == [] and message_of(folder) == "The fourth day" and parents(folder) == [ids[2]]
