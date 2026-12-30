"""File → Save as…: the copy opens in a tab of its own and the original stays as it was
(docs/promises/save-as-and-amend.yaml, SA-1 to SA-4).

Driven through the real editor (the `win` fixture): the File menu, its file window answered with a path, real runs, and
an editor in another process where one has to end without closing."""

import copy
import os
import re
import stat
import sys
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QMessageBox  # noqa: E402

from tests.mouse import double_click_at  # noqa: E402
import tests.test_commit_history as commit_history  # noqa: E402
import tests.test_paths_editor_editing as editing  # noqa: E402
import tests.test_save_and_commit as save_and_commit  # noqa: E402
from taskloom.flow import real_path  # noqa: E402
from tests.test_history_list_scheduled import double_click, spelled  # noqa: E402
from tests.test_lines import run_elsewhere, shown, tooltip_lines, wait_runs  # noqa: E402
from tests.test_load_state import bar, load_state  # noqa: E402
from tests.test_log_in_context import messages, one_job, run_now  # noqa: E402
from tests.test_log_runs_from_elsewhere import TWO_LOOKS, going, open_gate, speaks_twice, written  # noqa: E402
from tests.test_new_blocks import NOTHING, add, delete, shows, speaks  # noqa: E402
from tests.test_panels_in_context import texts  # noqa: E402
from tests.test_paths_editor_editing import (PYTHON, answer, clean, codes_in, flow_file, menu, saved,  # noqa: E402
                                             select_only, settle, start_the_editor_again, type_in)
from tests.test_paths_editor_running import (MANUAL, YEARLY, eventually, running_run, runs_of,  # noqa: E402
                                             tab_icon_shows, write_blocks)
from tests.test_save_and_commit import (SAVE_AND_COMMIT, commit, known_identity, needs_git, new_repo,  # noqa: E402
                                        one_box, save_as_copy, snapshot, status_bar, windows_opened)

git_config = save_and_commit.git_config  # autouse fixtures of those files, bound here (not imported: pyflakes)
windows_closed = commit_history.windows_closed

SPELLINGS = ["its own name", "a link to it", "symlinked folder", "other case", "short name"]


# --- what the user does and sees ---------------------------------------------------------------------------------

def save_a_copy(win, monkeypatch, path: Path):
    """File → Save as…, choosing `path`: the copy's tab. (To provide: a new tab, shown, that holds that file.)"""
    before = win.tabs_list()
    save_as_copy(win, monkeypatch, path)
    settle()  # (what a click elsewhere puts off for a moment is done: the next step is another click)
    assert win.tabs_list() == [*before, win.current], f"no tab opened for the copy: {tab_titles(win)}"
    assert win.current.doc.path == real_path(path)
    return win.current


def told_of_active(win) -> list[str]:
    """What the editor now says of the copy's schedules. (To provide: once the copy is saved, a line that names the
    setting Active and the schedule, wherever the user sees it at once: the status bar, the window or a message box,
    which counts as read here.)"""
    def about(text):
        return [line for line in text.splitlines()
                if re.search(r"\bActive\b", line) and re.search("schedule", line, re.IGNORECASE)]

    boxes = [box for box in win.message_boxes if about("\n".join(box[1]))]
    for box in boxes:
        win.message_boxes.remove(box)
    return about("\n".join([status_bar(win), texts(win), *("\n".join(box[1]) for box in boxes)]))


def refused(win, name: str):
    """One message says that the file is open in another tab, by that tab's name."""
    assert len(win.message_boxes) == 1, f"not refused with one message: {win.message_boxes}, {tab_titles(win)}"
    _, title, text = one_box(win)
    assert name in text and re.search(r"\bopen\b", text) and re.search(r"\btab\b", text), (title, text)


def tab_titles(win) -> list[str]:
    return [win.tabs.tabText(n) for n in range(win.tabs.count())]


def tabs_hold(win) -> list[tuple]:
    """Each tab: its name, its file and its flow as it holds it now."""
    return [(title, tab.doc.path, copy.deepcopy(tab.doc.data)) for title, tab in zip(tab_titles(win), win.tabs_list())]


def held(data: dict) -> tuple:
    """What a flow holds, but for its name and its blocks' ids."""
    blocks = {name: {k: v for k, v in block.items() if k != "id"} for name, block in data["blocks"].items()}
    return blocks, data.get("edges") or [], data.get("notes") or {}


def look(win, tab, block: str):
    """What the canvas and the panels show of `block` once you go to the tab and select it."""
    win.tabs.setCurrentWidget(tab)
    settle()
    return shows(win, tab, block)


def rename(win, tab, block: str, name: str):
    select_only(tab, block)
    type_in(next(e for e in win.properties.findChildren(QLineEdit) if e.text() == block), name)
    assert name in tab.doc.blocks


def active_box(win, tab, block: str) -> QCheckBox:
    """The Active box of a Schedule block, in Properties."""
    win.tabs.setCurrentWidget(tab)
    select_only(tab, block)
    label = next(w for w in win.properties.findChildren(QLabel) if w.text() == "Active")
    return next(b for b in win.properties.findChildren(QCheckBox) if b.toolTip() == label.toolTip())


def spelled_as(spelling: str, flow: Path, monkeypatch) -> Path:
    """`flow` (<tmp>/Monthly Reports/nightly.yaml), or another path of the same file."""
    if spelling == "its own name":
        return flow
    if spelling != "a link to it":
        return spelled(spelling, flow, monkeypatch)
    link = flow.with_name("link.yaml")
    try:
        link.symlink_to(flow)
    except OSError as e:  # e.g. Windows without the right to create symbolic links
        pytest.skip(f"cannot create a symbolic link here: {e}")
    return link


def nightly_file(tmp_path: Path, blocks: dict, edges=()) -> Path:
    (tmp_path / "Monthly Reports").mkdir()
    return flow_file(tmp_path / "Monthly Reports" / "nightly.yaml", blocks, edges)


def fails_the_second_time(path: Path, start: str | None) -> Path:
    """A flow whose first run waits for work.txt, and whose runs begun once second.txt is there fail."""
    work = speaks_twice("work")
    work["config"]["code"] = ("import os\nif os.path.exists('second.txt'):\n    raise ValueError('no such customer')\n"
                              + work["config"]["code"])
    begin, edges = ({start: MANUAL}, [f"{start}.start -> work.after"]) if start else ({}, [])
    return write_blocks(path, {**begin, "work": work}, edges)


def scheduled_flow(path: Path, *schedules: str) -> Path:
    """Each of `schedules`, a Schedule block, starts the block work."""
    return write_blocks(path, {**{name: copy.deepcopy(YEARLY) for name in schedules}, "work": PYTHON},
                        [f"{name}.start -> work.after" for name in schedules])


# --- SA-1: the copy in its own tab, the original as it was -------------------------------------------------------

@pytest.mark.invariant("SA-1")
def test_the_copy_holds_the_unsaved_changes_and_the_original_keeps_them_unsaved_with_its_undo_and_redo_steps(
        win, tmp_path, monkeypatch):
    """You rename a block, add one, add another and undo that, then Save as: a second tab, shown, holds the copy with
    those changes, saved. The original's file is as it was; its tab still shows the changes as unsaved, and Undo and
    Redo there go through every step as before. From then on a change to either is not one to the other."""
    original = flow_file(tmp_path / "original.yaml", {"first": PYTHON, "second": PYTHON}, name="untitled")
    before = original.read_bytes()
    tab = win.open_flow(original)
    steps = [copy.deepcopy(tab.doc.data)]
    for change in (lambda: rename(win, tab, "first", "load"), lambda: add(win, tab, "logic.python"),
                   lambda: add(win, tab, "logic.python")):
        change()
        steps.append(copy.deepcopy(tab.doc.data))
    menu(win, "Undo").trigger()

    copied = save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    assert tab_titles(win) == ["original.yaml *", "copy.yaml"] and "copy.yaml" in win.windowTitle()
    assert original.read_bytes() == before
    assert held(saved(tmp_path / "copy.yaml")) == held(copied.doc.data) == held(steps[2])
    assert tab.doc.path == original.resolve() and tab.doc.data == steps[2]
    win.tabs.setCurrentWidget(tab)
    assert "original.yaml *" in win.windowTitle() and set(tab.scene.nodes) == set(steps[2]["blocks"])
    for item, step in (("Redo", 3), ("Undo", 2), ("Undo", 1), ("Undo", 0), ("Redo", 1)):
        menu(win, item).trigger()
        assert tab.doc.data == steps[step], (item, step)
    assert held(copied.doc.data) == held(steps[2]), "a step in the original's tab changed the copy"
    win.tabs.setCurrentWidget(copied)
    rename(win, copied, "load", "extract")
    assert tab.doc.data == steps[1], "a change to the copy changed the original's tab"
    menu(win, "Save").trigger()
    win.tabs.setCurrentWidget(tab)
    menu(win, "Save").trigger()
    assert tab_titles(win) == ["original.yaml", "copy.yaml"]
    assert held(saved(original)) == held(steps[1]) and "extract" in saved(tmp_path / "copy.yaml")["blocks"]


@pytest.mark.invariant("SA-1")
def test_the_original_goes_on_showing_an_earlier_run_and_the_copy_shows_no_results(win, qtbot, tmp_path, monkeypatch):
    """The flow ran twice and you look at its first run again, then Save as: the original's canvas, Log, Data preview
    and Run history show what they showed, also after the editor has looked at the run history again; the copy, which
    never ran, shows nothing."""
    job = {"type": "logic.python", "config": {"inputs": [], "code": "said = open('say.txt').read()\nprint(said)\n"
                                                                    "output = said"}}
    flow = write_blocks(tmp_path / "original.yaml", {"manual": MANUAL, "job": job}, ["manual.start -> job.after"])
    tab = win.open_flow(flow)
    runs = []
    for said in ("the first run", "the second run"):
        (tmp_path / "say.txt").write_text(said)
        runs.append(run_now(win, qtbot, tab))
    double_click(win, runs[0])
    qtbot.waitUntil(lambda: shown(tab)["job"] == ("success", runs[0]), timeout=10_000)
    before = look(win, tab, "job")
    assert before.runs == runs[::-1] and before.preview == "the first run", before

    copied = save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    for _ in range(2):
        assert look(win, copied, "job") == NOTHING
        assert look(win, tab, "job") == before and shown(tab)["job"] == ("success", runs[0])
        qtbot.wait(TWO_LOOKS)


@pytest.mark.invariant("SA-1")
def test_a_copy_over_the_file_of_a_flow_that_has_run_shows_no_results_of_that_flow(win, qtbot, tmp_path, monkeypatch):
    """The file you choose held another flow, which has run and has a block of the same name. The copy, which never ran,
    shows no results: no mark on the canvas, nothing in the Log or Data preview, also after the editor has looked at
    the run history again. You run it: it shows its own."""
    old, original = (write_blocks(tmp_path / f"{name}.yaml", {"manual": MANUAL, "job": speaks(name)},
                                  ["manual.start -> job.after"]) for name in ("old", "original"))
    run_now(win, qtbot, win.open_flow(old))
    win.close_tab(win.current)
    win.open_flow(original)

    copied = save_a_copy(win, monkeypatch, old)

    for _ in range(2):
        assert look(win, copied, "job")[:3] == NOTHING[:3]
        qtbot.wait(TWO_LOOKS)
    run_now(win, qtbot, copied)
    assert look(win, copied, "job")[:3] == ("success", ["original speaks"], "original gave")


@pytest.mark.invariant("SA-1")
@pytest.mark.parametrize("start, by", [("manual", "the editor"), (None, "a terminal")])
def test_the_tab_of_a_copy_over_the_file_of_a_flow_that_has_run_names_no_result_until_the_copy_runs(
        win, qtbot, tmp_path, monkeypatch, start, by):
    """The file you choose held another flow, whose last run failed. The copy's tab shows no red ✕, and says "not run
    yet" when you hover it, also after the editor has looked at the run history again; Run history still lists that
    run. The copy runs, from the editor or a terminal: its tab shows and names how that run ended. Also of flows
    without a start block."""
    fails = {"type": "logic.python", "config": {"inputs": [], "code": "raise ValueError('no such customer')"}}
    begin, edges = ({start: MANUAL}, [f"{start}.start -> job.after"]) if start else ({}, [])
    old, original = (write_blocks(tmp_path / f"{name}.yaml", {**begin, "job": job}, edges)
                     for name, job in (("old", fails), ("original", speaks("original"))))
    replaced = win.open_flow(old)
    failed = run_now(win, qtbot, replaced)
    assert tab_icon_shows(win, replaced, "failed", clock=False)
    win.close_tab(replaced)
    win.open_flow(original)

    copied = save_a_copy(win, monkeypatch, old)

    line = f"{start}: " if start else ""
    for _ in range(2):
        assert tab_icon_shows(win, copied, None, clock=False)
        assert tooltip_lines(win, copied)[1:] == [f"{line}not run yet"]
        assert look(win, copied, "job").runs == [failed]
        qtbot.wait(TWO_LOOKS)
    if by == "the editor":
        run_now(win, qtbot, copied)
    else:
        run_elsewhere(win, old)
    assert eventually(qtbot, lambda: tab_icon_shows(win, copied, "success", clock=False))
    (said,) = tooltip_lines(win, copied)[1:]
    assert said.startswith(f"{line}ok 20"), said


@pytest.mark.invariant("SA-1")
@pytest.mark.parametrize("start", ["manual", None])
def test_a_run_of_the_file_going_as_a_copy_is_saved_over_it_shows_as_going_and_its_end_as_its_result(
        win, qtbot, tmp_path, monkeypatch, start):
    """The file you choose held another flow that runs twice in terminals: the first run still goes, the second has
    failed. The copy's tab shows that the first goes, and once it has ended, how: never the failed one."""
    old = fails_the_second_time(tmp_path / "old.yaml", start)
    begin, edges = ({start: MANUAL}, [f"{start}.start -> work.after"]) if start else ({}, [])
    win.open_flow(write_blocks(tmp_path / "original.yaml", {**begin, "work": speaks("original")}, edges))
    with going(win, old, gates=("work",)) as first:
        assert eventually(qtbot, lambda: bool(written(win, "work begins")), 30_000)
        (tmp_path / "second.txt").write_text("")
        run_elsewhere(win, old)
        assert [run["status"] for run in runs_of(win, old)] == ["failed", "running"]

        copied = save_a_copy(win, monkeypatch, old)

        for _ in range(2):
            assert tooltip_lines(win, copied)[1].startswith("running"), tooltip_lines(win, copied)
            qtbot.wait(TWO_LOOKS)
        open_gate(old, "work")
        assert first.wait(60) == 0
    assert eventually(qtbot, lambda: tab_icon_shows(win, copied, "success", clock=False)), tooltip_lines(win, copied)
    (said,) = tooltip_lines(win, copied)[1:]
    assert said.startswith(f"{start}: ok 20" if start else "ok 20"), said


@pytest.mark.invariant("SA-1")
@pytest.mark.parametrize("ending", ["by itself", "stopped"])
def test_a_run_going_on_during_save_as_stays_the_originals_and_ends_there(win, qtbot, tmp_path, monkeypatch, ending):
    """Save as while the flow runs: the run goes on, in the original's tab only. Stop in the copy's tab does nothing
    to it. It ends (by itself, or by Stop in the original's tab) in the original's tab and Run history; the copy has
    no run."""
    flow = write_blocks(tmp_path / "original.yaml", {"manual": MANUAL, "work": speaks_twice("work")},
                        ["manual.start -> work.after"])
    tab = win.open_flow(flow)
    win.run_action.trigger()
    assert eventually(qtbot, lambda: "work begins" in messages(win), 30_000), messages(win)

    copied = save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    assert tab.running and running_run(win, flow) is not None
    assert not copied.running and tab_icon_shows(win, copied, None, clock=False)
    assert look(win, copied, "work") == NOTHING
    win.stop_action.trigger()  # (the copy's tab is the one shown)
    qtbot.wait(1_000)
    assert tab.running, "Stop in the copy's tab stopped the original's run"
    win.tabs.setCurrentWidget(tab)
    if ending == "by itself":
        open_gate(flow, "work")
    else:
        win.stop_action.trigger()
    run = wait_runs(qtbot, tab, 1)

    assert [(r["id"], r["status"]) for r in runs_of(win, flow)] == [(run, tab.runs[-1].status)]
    assert runs_of(win, tmp_path / "copy.yaml") == [] and copied.runs == []
    seen = look(win, tab, "work")
    assert seen.runs == [run] and seen.status is not None and "work begins" in seen.log, seen
    if ending == "by itself":
        assert seen.status == "success" and seen.log == ["work begins", "work ends"]
    assert look(win, copied, "work") == NOTHING


@pytest.mark.invariant("SA-1")
@pytest.mark.parametrize("place", ["a field in Properties", "a text on the canvas"])
def test_what_you_are_typing_when_you_save_as_is_kept_in_both(win, qtbot, tmp_path, monkeypatch, place):
    """Save as before leaving the field, or the canvas text, you type in: the copy holds what you typed, and so does
    the original's tab, as an unsaved change that Undo takes back."""
    original = flow_file(tmp_path / "original.yaml", {"python": PYTHON}, notes={"note_1": {"text": "Text", "x": 0,
                                                                                           "y": 200}})
    before = original.read_bytes()
    qtbot.waitExposed(win)
    win.activateWindow()
    tab = win.open_flow(original)
    settle()
    if place == "a field in Properties":
        select_only(tab, "python")
        name = next(e for e in win.properties.findChildren(QLineEdit) if e.text() == "python")
        name.setFocus()
        qtbot.waitUntil(name.hasFocus)
        name.setText("typed_here")
    else:
        item = tab.scene.note_items["note_1"]
        double_click_at(tab.view.viewport(), tab.view.mapFromScene(item.mapToScene(item.boundingRect().center())))
        assert item.editing
        QTest.keyClick(tab.view, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(tab.view, "typed_here")

    copied = save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    def typed(data) -> bool:
        return "typed_here" in [*data["blocks"], *(note["text"] for note in data["notes"].values())]
    assert typed(saved(tmp_path / "copy.yaml")) and typed(copied.doc.data)
    assert typed(tab.doc.data) and tab_titles(win) == ["original.yaml *", "copy.yaml"]
    assert original.read_bytes() == before
    win.tabs.setCurrentWidget(tab)
    menu(win, "Undo").trigger()
    assert not typed(tab.doc.data) and typed(copied.doc.data)
    clean(win)


SAVE_AS_FIRST = """
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFileDialog
w.current.doc.add_block("logic.python", 300, 0, {"inputs": [], "code": "output = 'before the copy'"})
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(Path(sys.argv[2]).with_name("copy.yaml")), ""))
next(a for a in w.findChildren(QAction) if a.text() == "Save as…").trigger()
changes = []
"""


@pytest.mark.invariant("SA-1")
def test_after_an_abrupt_end_the_unsaved_changes_of_the_original_and_of_the_copy_come_back_each_in_its_tab(
        win, qtbot, tmp_path, monkeypatch):
    """You change a flow, Save as, change both, and the editor ends without closing: the next one brings back the
    original's changes in the original's tab and the copy's in the copy's. Neither file was written meanwhile."""
    flow = flow_file(tmp_path / "original.yaml", {"python": PYTHON})
    before = flow.read_bytes()
    assert editing.ENDED_EDITOR.count("\nchanges = []\n") == 1
    monkeypatch.setattr(editing, "ENDED_EDITOR", editing.ENDED_EDITOR.replace("\nchanges = []\n", SAVE_AS_FIRST))
    editing.end_an_editor_abruptly(win.home.root, tmp_path, flow)

    again, said = start_the_editor_again(win, qtbot)

    found = {t.doc.path: (t.doc.dirty, codes_in(t)) for t in again.tabs_list() if t.doc.path}
    clean(again)
    both = ["output = 1", "output = 'before the copy'"]
    assert found == {flow.resolve(): (True, [*both, "output = 'unsaved change to original'"]),
                     (tmp_path / "copy.yaml").resolve(): (True, [*both, "output = 'unsaved change to copy'"])}
    [(_, (title, text))] = said
    assert title == "Work recovered" and "original.yaml" in text and "copy.yaml" in text
    assert flow.read_bytes() == before
    assert [b["config"]["code"] for b in saved(tmp_path / "copy.yaml")["blocks"].values()] == both


@pytest.mark.invariant("SA-1")
def test_the_next_editor_opens_both_and_only_the_original_has_its_loaded_run(win, qtbot, tmp_path, monkeypatch):
    """With a run's state loaded (Load run state), Save as, then the editor closed and opened: the original and its
    copy open again, each on its own file; the original still shows that loaded run, the copy never does."""
    flow = one_job(tmp_path / "original.yaml")
    tab = win.open_flow(flow)
    load_state(win, qtbot, run_now(win, qtbot, tab))
    loaded = bar(tab)
    assert loaded

    copied = save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    assert (bar(tab), bar(copied)) == (loaded, None)
    win.close()
    settle()
    again, said = start_the_editor_again(win, qtbot)
    assert said == [] and tab_titles(again) == ["original.yaml", "copy.yaml"]
    assert [t.doc.path for t in again.tabs_list()] == [flow.resolve(), (tmp_path / "copy.yaml").resolve()]
    assert [bar(t) for t in again.tabs_list()] == [loaded, None]


@needs_git
@pytest.mark.invariant("SA-1")
def test_an_open_commit_history_stays_the_originals_and_the_copy_has_its_own(win, qtbot, tmp_path, monkeypatch,
                                                                             git_config):
    """Save as with the original's Commit History open: its window stays, with the original's versions, and Restore
    this version there puts one in the original's tab, not in the copy. Commit History… in the copy's tab opens the
    copy's own window."""
    known_identity(git_config)
    versions = [commit_history.flow_bytes({"manual": commit_history.MANUAL,
                                           "load": commit_history.python(f"output = {n}", 0)},
                                          ["manual.start -> load.after"]) for n in (1, 2)]
    folder, when = tmp_path / "flows", commit_history.dates(2)
    ids = commit_history.make_history(folder, [("Load the numbers", {"report.yaml": versions[0]}, when[0]),
                                               ("Load them all", {"report.yaml": versions[1]}, when[1])])
    tab = win.open_flow(folder / "report.yaml")
    newest = held(copy.deepcopy(tab.doc.data))
    history = commit_history.open_history(win, qtbot, "report.yaml")

    copied = save_a_copy(win, monkeypatch, folder / "copy.yaml")

    assert not commit_history.is_closed(history.window), "Save as closed the original's Commit History"
    assert history.ids(ids) == ids[::-1]
    own = commit_history.open_history(win, qtbot, "copy.yaml")
    assert own.window is not history.window
    history.click_card(1)
    qtbot.waitUntil(lambda: history.selected_id(ids) == ids[0], timeout=3_000)
    QTest.mouseClick(history.restore, Qt.LeftButton)
    settle()
    assert tab.doc.data == yaml.safe_load(versions[0]) and tab.doc.dirty
    assert held(copied.doc.data) == newest and not copied.doc.dirty
    win.tabs.setCurrentWidget(tab)
    assert commit_history.open_history(win, qtbot, "report.yaml").window is history.window
    clean(win)


@pytest.mark.invariant("SA-1")
def test_save_as_cancelled_in_the_file_window_changes_nothing(win, tmp_path, monkeypatch):
    """Save as, then Cancel in the file window: no copy, no new tab, the flow as it was."""
    tab = win.open_flow(flow_file(tmp_path / "original.yaml", {"python": PYTHON}))
    add(win, tab, "logic.python")
    before, files = tabs_hold(win), snapshot(tmp_path)

    save_as_copy(win, monkeypatch, "")

    assert tabs_hold(win) == before and snapshot(tmp_path) == files
    clean(win)


@pytest.mark.invariant("SA-1")
@pytest.mark.skipif(sys.platform != "win32" and os.geteuid() == 0, reason="root can write to any folder")
@pytest.mark.parametrize("which", ["a flow with a file", "a new flow"])
def test_a_place_you_may_not_write_to_is_an_error_that_says_what_to_check_and_nothing_changes(
        win, tmp_path, monkeypatch, which):
    """Save as into a folder you may not write to (on Windows: over a read-only file): a message names the file and
    says what to check; no tab opens and the flow is as it was, its changes unsaved and Undo still taking them
    back."""
    if which == "a new flow":
        menu(win, "New flow").trigger()
        tab = win.current
    else:
        tab = win.open_flow(flow_file(tmp_path / "original.yaml", {"python": PYTHON}, name="untitled"))
    opened = copy.deepcopy(tab.doc.data)
    add(win, tab, "logic.python")
    before = tabs_hold(win)
    folder = tmp_path / "read only"
    folder.mkdir()
    target = folder / "copy.yaml"
    if sys.platform == "win32":
        target.write_text("kept")
        target.chmod(stat.S_IREAD)
    else:
        folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    files = snapshot(folder)

    try:
        save_as_copy(win, monkeypatch, target)
        assert snapshot(folder) == files
    finally:
        target.chmod(stat.S_IREAD | stat.S_IWRITE) if sys.platform == "win32" else folder.chmod(stat.S_IRWXU)

    _, title, text = one_box(win)
    assert "copy.yaml" in text and re.search(r"\b(check|choose|make sure)\b", text, re.IGNORECASE), (title, text)
    assert tabs_hold(win) == before and win.current is tab and tab.doc.dirty
    menu(win, "Undo").trigger()
    assert tab.doc.data == opened
    clean(win)


# --- SA-2: a new flow's first file -------------------------------------------------------------------------------

@pytest.mark.invariant("SA-2")
def test_save_as_of_a_new_flow_gives_it_its_first_file_in_the_same_tab(win, tmp_path, monkeypatch):
    """File → New flow, a Schedule block added, Save as: the same tab, now with that file and nothing unsaved, and
    Undo still goes back. It is no copy: its schedule stays Active and it is scheduled."""
    menu(win, "New flow").trigger()
    tab = win.current
    before = copy.deepcopy(tab.doc.data)
    block = tab.doc.add_block("trigger.schedule", 0, 150, dict(YEARLY["config"]))
    first = tmp_path / "first.yaml"

    save_as_copy(win, monkeypatch, first)

    assert win.tabs_list() == [tab] and tab_titles(win) == ["first.yaml"] and tab.doc.path == first.resolve()
    assert block in saved(first)["blocks"] and saved(first)["blocks"][block]["config"].get("active", True)
    assert active_box(win, tab, block).isChecked() and win.home.scheduled_flows() == [first.resolve()]
    assert told_of_active(win) == []
    menu(win, "Undo").trigger()
    assert held(tab.doc.data) == held(before)
    clean(win)


@pytest.mark.invariant("SA-2")
@pytest.mark.parametrize("start, by", [("start", "the editor"), (None, "a terminal")])
def test_a_new_flow_over_the_file_of_a_flow_that_has_run_names_no_result_until_it_runs(
        win, qtbot, tmp_path, monkeypatch, start, by):
    """The first file you choose for a new flow held another flow, whose last run failed. As for a copy, the new flow's
    tab shows no red ✕, and says "not run yet" when you hover it, also after the editor has looked at the run history
    again, until it runs, from the editor or a terminal. Also of a new flow without its Manual Start."""
    fails = {"type": "logic.python", "config": {"inputs": [], "code": "raise ValueError('no such customer')"}}
    old = write_blocks(tmp_path / "old.yaml", {"start": MANUAL, "job": fails}, ["start.start -> job.after"])
    run_now(win, qtbot, win.open_flow(old))
    assert tab_icon_shows(win, win.current, "failed", clock=False)
    win.close_tab(win.current)
    menu(win, "New flow").trigger()
    tab = win.current
    job = tab.doc.add_block("logic.python", 0, 150, speaks("new")["config"])
    if start is None:
        delete(tab, "start")

    save_as_copy(win, monkeypatch, old)

    assert tab.doc.path == old.resolve()
    line = f"{start}: " if start else ""
    for _ in range(2):
        assert tab_icon_shows(win, tab, None, clock=False)
        assert tooltip_lines(win, tab)[1:] == [f"{line}not run yet"]
        assert look(win, tab, job) == NOTHING
        qtbot.wait(TWO_LOOKS)
    if by == "the editor":
        run_now(win, qtbot, tab)
    else:
        run_elsewhere(win, old)
    assert eventually(qtbot, lambda: tab_icon_shows(win, tab, "success", clock=False)), tooltip_lines(win, tab)
    (said,) = tooltip_lines(win, tab)[1:]
    assert said.startswith(f"{line}ok 20"), said


@pytest.mark.invariant("SA-2")
def test_a_run_of_the_file_going_as_a_new_flow_is_saved_over_it_shows_as_going_and_its_end_as_its_result(
        win, qtbot, tmp_path, monkeypatch):
    """As for a copy: the first file you choose for a new flow held another flow that runs twice in terminals. The
    first run still goes, the second has failed: the tab shows that the first goes, and once it has ended, how."""
    old = fails_the_second_time(tmp_path / "old.yaml", "start")
    menu(win, "New flow").trigger()
    tab = win.current
    with going(win, old, gates=("work",)) as first:
        assert eventually(qtbot, lambda: bool(written(win, "work begins")), 30_000)
        (tmp_path / "second.txt").write_text("")
        run_elsewhere(win, old)

        save_as_copy(win, monkeypatch, old)

        assert not tab_icon_shows(win, tab, "failed", clock=False), tooltip_lines(win, tab)
        assert eventually(qtbot, lambda: tooltip_lines(win, tab)[1].startswith("running")), tooltip_lines(win, tab)
        open_gate(old, "work")
        assert first.wait(60) == 0
    assert eventually(qtbot, lambda: tab_icon_shows(win, tab, "success", clock=False)), tooltip_lines(win, tab)
    (said,) = tooltip_lines(win, tab)[1:]
    assert said.startswith("start: ok 20"), said


# --- SA-3: one file, one tab -------------------------------------------------------------------------------------

@pytest.mark.invariant("SA-3")
@pytest.mark.parametrize("spelling", SPELLINGS)
def test_save_as_onto_the_flows_own_file_is_a_plain_save(win, tmp_path, monkeypatch, spelling):
    """Save as choosing the flow's own file, by its name or by another path of it: it is saved, in its one tab. It is
    no copy: its schedule stays Active and scheduled."""
    flow = nightly_file(tmp_path, {"yearly": YEARLY, "work": PYTHON}, ["yearly.start -> work.after"])
    tab = win.open_flow(flow)
    menu(win, "Save").trigger()
    chosen = spelled_as(spelling, flow, monkeypatch)
    rename(win, tab, "work", "load")

    save_as_copy(win, monkeypatch, chosen)

    assert win.tabs_list() == [tab] and tab_titles(win) == ["nightly.yaml"] and tab.doc.path == real_path(flow)
    assert set(saved(flow)["blocks"]) == {"yearly", "load"}
    assert saved(flow)["blocks"]["yearly"]["config"].get("active", True)
    assert win.home.scheduled_flows() == [real_path(flow)] and told_of_active(win) == []


@pytest.mark.invariant("SA-3")
@pytest.mark.parametrize("spelling", SPELLINGS)
def test_save_as_onto_a_flow_open_in_another_tab_is_refused_naming_that_tab(win, tmp_path, monkeypatch, spelling):
    """Save as choosing a file another tab holds, there with unsaved changes, by its name or by another path of it:
    refused, naming that tab. Nothing is written and both tabs are as they were."""
    flow = nightly_file(tmp_path, {"python": PYTHON})
    chosen = spelled_as(spelling, flow, monkeypatch)
    add(win, win.open_flow(flow), "logic.python")
    tab = win.open_flow(flow_file(flow.with_name("mine.yaml"), {"other": PYTHON}, name="untitled"))
    add(win, tab, "logic.python")
    before, files = tabs_hold(win), snapshot(flow.parent)

    save_as_copy(win, monkeypatch, chosen)

    refused(win, "nightly.yaml")
    assert tabs_hold(win) == before and before[0][0] == "nightly.yaml *" and before[1][0] == "mine.yaml *"
    assert snapshot(flow.parent) == files
    clean(win)


def close_and_save(win, monkeypatch):
    asked = answer(monkeypatch, QMessageBox.Save)
    menu(win, "Close flow").trigger()
    assert [title for title, _ in asked] == ["Unsaved changes"]


FIRST_SAVES = {"Save": lambda win, _: menu(win, "Save").trigger(),
               "Save as": lambda win, _: menu(win, "Save as…").trigger(),
               "Run now": lambda win, _: win.run_action.trigger(),
               "Validate": lambda win, _: menu(win, "Validate").trigger(),
               "Save & Commit": lambda win, _: menu(win, SAVE_AND_COMMIT).trigger(),
               "Close, saving": close_and_save}


@pytest.mark.invariant("SA-3")
@pytest.mark.parametrize("way", [pytest.param(way, marks=needs_git) if way == "Save & Commit" else way
                                 for way in FIRST_SAVES])
def test_a_new_flows_first_save_onto_a_flow_open_in_another_tab_is_refused(win, tmp_path, monkeypatch, way):
    """A new flow asks for its file the first time you save, run, validate, commit or close it: choosing the file of
    another tab is refused, naming that tab. Nothing is written, nothing runs, no commit is asked for, and the new
    flow stays open, still without a file."""
    folder = tmp_path / "flows"
    folder.mkdir()
    add(win, win.open_flow(flow_file(folder / "taken.yaml", {"python": PYTHON})), "logic.python")
    menu(win, "New flow").trigger()
    tab = win.current
    add(win, tab, "logic.python")
    before, files = tabs_hold(win), snapshot(folder)
    editing.save_as(monkeypatch, folder / "taken.yaml")

    windows = windows_opened(win, lambda: FIRST_SAVES[way](win, monkeypatch))

    assert snapshot(folder) == files, "the other tab's file was written over"
    refused(win, "taken.yaml")
    assert windows == [] and tab.runs == [] and "no problems" not in status_bar(win)
    assert tabs_hold(win) == before and tab.doc.path is None and tab.doc.dirty
    clean(win)


# --- SA-4: a copy does not run by itself -------------------------------------------------------------------------

@pytest.mark.invariant("SA-4")
@pytest.mark.parametrize("schedules", [["nightly"], ["nightly", "weekly"]], ids=["one", "two"])
def test_the_copy_of_a_scheduled_flow_is_not_scheduled_until_you_tick_active(win, tmp_path, monkeypatch, schedules):
    """Save as of a scheduled flow with one or two Schedule blocks: Active is unticked in each of the copy's, a line
    says so, and only the original is scheduled, its file untouched; also after you change and save the copy. Tick
    Active in the copy and save: it is scheduled too."""
    original, path = scheduled_flow(tmp_path / "original.yaml", *schedules), tmp_path / "copy.yaml"
    tab = win.open_flow(original)
    menu(win, "Save").trigger()
    before, data = original.read_bytes(), copy.deepcopy(tab.doc.data)
    assert win.home.scheduled_flows() == [original.resolve()] and told_of_active(win) == []

    copied = save_a_copy(win, monkeypatch, path)

    assert told_of_active(win), f"nothing says that Active is unticked: {status_bar(win)!r}"
    assert tab_titles(win) == ["original.yaml", "copy.yaml"]
    assert [saved(path)["blocks"][name]["config"]["active"] for name in schedules] == [False] * len(schedules)
    assert not any(active_box(win, copied, name).isChecked() for name in schedules)
    assert win.home.scheduled_flows() == [original.resolve()]
    assert original.read_bytes() == before and tab.doc.data == data
    assert all(active_box(win, tab, name).isChecked() for name in schedules)

    win.tabs.setCurrentWidget(copied)
    add(win, copied, "logic.python")
    menu(win, "Save").trigger()
    assert win.home.scheduled_flows() == [original.resolve()]

    active_box(win, copied, schedules[-1]).click()
    menu(win, "Save").trigger()
    assert set(win.home.scheduled_flows()) == {original.resolve(), path.resolve()}


@pytest.mark.invariant("SA-4")
def test_a_copy_over_the_file_of_a_scheduled_flow_takes_that_file_off_the_schedule(win, tmp_path, monkeypatch):
    """Save as over the file of another scheduled flow, not open now: that file is the copy now, which starts nothing
    by itself, so only the original is scheduled."""
    old, original = (scheduled_flow(tmp_path / name, "nightly") for name in ("old.yaml", "original.yaml"))
    for flow in (old, original):
        win.open_flow(flow)
        menu(win, "Save").trigger()
    win.close_tab(win.tabs_list()[0])
    assert set(win.home.scheduled_flows()) == {old.resolve(), original.resolve()}

    save_a_copy(win, monkeypatch, old)

    assert told_of_active(win) and win.home.scheduled_flows() == [original.resolve()]
    assert saved(old)["blocks"]["nightly"]["config"]["active"] is False


@pytest.mark.invariant("SA-4")
@pytest.mark.parametrize("schedules", [[], ["nightly"]], ids=["alone", "beside a Schedule block"])
def test_the_copy_of_a_flow_with_a_triggers_list_written_by_hand_is_without_it_and_a_line_says_so(
        win, tmp_path, monkeypatch, schedules):
    """A flow scheduled by a `triggers:` list written by hand in its file (it has no Active box), alone or beside a
    Schedule block: Save as writes the copy without the list, a line says so, and only the original is scheduled, its
    file and its list untouched; also after you change and save the copy."""
    path, triggers = tmp_path / "copy.yaml", [{"schedule": {"cron": "0 7 * * MON-FRI"}}]
    original = flow_file(tmp_path / "original.yaml", {**{name: copy.deepcopy(YEARLY) for name in schedules},
                                                      "work": PYTHON},
                         [f"{name}.start -> work.after" for name in schedules], triggers=triggers)
    tab = win.open_flow(original)
    menu(win, "Save").trigger()
    before = original.read_bytes()
    assert win.home.scheduled_flows() == [original.resolve()] and "triggers:" not in status_bar(win)

    copied = save_a_copy(win, monkeypatch, path)

    assert "triggers:" in status_bar(win), f"nothing says that the list is left out: {status_bar(win)!r}"
    assert bool(told_of_active(win)) == bool(schedules), status_bar(win)
    assert "triggers" not in saved(path) and win.home.scheduled_flows() == [original.resolve()]
    assert original.read_bytes() == before and tab.doc.data["triggers"] == triggers
    add(win, copied, "logic.python")
    menu(win, "Save").trigger()
    assert win.home.scheduled_flows() == [original.resolve()]


@needs_git
@pytest.mark.invariant("SA-4")
def test_the_line_on_active_is_also_seen_when_the_copy_gets_the_originals_git_history(win, tmp_path, monkeypatch,
                                                                                      git_config):
    """Save as of a scheduled flow that is in Git: the editor also says that the copy has the original's history, and
    the line that its Active is unticked is still to be seen."""
    known_identity(git_config)
    repo = new_repo(tmp_path / "flows")
    original = scheduled_flow(repo / "original.yaml", "nightly")
    commit(repo, "The nightly flow", "original.yaml")
    win.open_flow(original)

    save_a_copy(win, monkeypatch, repo / "copy.yaml")

    assert told_of_active(win), f"nothing says that Active is unticked: {status_bar(win)!r}"
    assert save_and_commit.subjects(repo, "copy.yaml"), "the copy did not get the original's history"


@pytest.mark.invariant("SA-4")
def test_a_copy_of_a_flow_without_a_schedule_says_nothing_of_active(win, tmp_path, monkeypatch):
    """Save as of a flow with only a Manual Start: no line about Active or a schedule, and nothing is scheduled."""
    win.open_flow(one_job(tmp_path / "original.yaml"))

    save_a_copy(win, monkeypatch, tmp_path / "copy.yaml")

    assert told_of_active(win) == [] and win.home.scheduled_flows() == []
