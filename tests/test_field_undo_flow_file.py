"""Undo in the fields of the windows of a flow's commits (docs/promises/field-undo.yaml, UN-1): the search of Commit
History and the find bar of a source diff, whose titles say the name of the flow's file and whether it is saved.

In the editor's window and its windows, with keys and clicks, on a real repository."""

import pytest

import test_commit_history as commit_history
import test_field_undo as field_undo
import test_source_diff as source_diff
from test_field_undo import fields_in, go_into, replace, shown, steps, undo
from test_find_bar import open_find
from test_paths_editor_editing import settle
from test_save_and_commit import needs_git

git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win  # (fixtures)

UN1 = pytest.mark.invariant("UN-1")


def versions_of(folder, *numbers) -> list:
    return [(f"version {n}", source_diff.as_bytes(source_diff.flow_lines(source_diff.code(n)))) for n in numbers]


@UN1
@needs_git
def test_the_search_of_commit_history_is_not_that_of_a_flow_with_the_same_file_name(win, qtbot, tmp_path):
    """Two flows, each report.yaml of its own folder. Type in the search of the first one's Commit History, close it and
    open the second one's: there is nothing to undo in its search. In the first one's again, Undo takes back what was
    typed."""
    seen, tabs = [], []

    def search(history):
        history.activate(qtbot)
        go_into(lambda: [history.window], next(iter(fields_in(history.window))))

    for folder in ("one", "two"):
        _, _, history, tab = source_diff.flow_history(win, qtbot, tmp_path / folder, versions_of(folder, 3, 4))
        tabs.append(tab)
        search(history)
        seen.append([shown(), *steps(undo, 1)])
        if folder == "one":
            replace("version")
        history.window.close()
        settle()
    win.tabs.setCurrentWidget(tabs[0])
    history = commit_history.open_history(win, qtbot, "report.yaml")
    search(history)
    seen.append([shown(), *steps(undo, 2)])
    history.window.close()
    settle()
    assert seen == [["", ""], ["", ""], ["", "version", ""]]


@UN1
@needs_git
def test_the_find_bar_of_a_source_diff_keeps_its_steps_once_the_flow_is_saved(win, qtbot, tmp_path):
    """The source diff of a version against the flow as it is now, with a change not saved: Ctrl+F and type out, close
    it. Save the flow: in the find bar of the source diff of another version there is nothing to undo. Open the first
    one again: Undo in its find bar takes back what was typed."""
    _, _, history, tab = source_diff.flow_history(win, qtbot, tmp_path / "flows", versions_of("flows", 3, 4))
    tab.doc.rename_block(next(iter(tab.doc.blocks)), "renamed")
    seen = []

    def find_in(place):
        diff = source_diff.open_diff(history, qtbot, place, source_diff.CURRENT)
        source_diff.focus(diff, qtbot, diff.left)
        open_find(diff.window, qtbot, diff.left)
        return diff

    first = find_in(1)
    assert "not saved" in first.title
    replace("out")
    first.window.close()
    assert win.save(tab)
    for place in (0, 1):  # (the other version's first, while there are steps that could be taken for its own)
        diff = find_in(place)
        seen.append([shown(), *steps(undo, 2)])
        assert "not saved" not in diff.title
        diff.window.close()
    settle()
    assert seen == [["", "", ""], ["", "out", ""]]
