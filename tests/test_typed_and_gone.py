"""What you typed in a field of a flow is in that flow, and only in it, also when you go away without leaving the field
first: click another flow's tab, make a new flow, close the tab, another tab or the window, save, Save as, Save &
Commit, start a run. A value that is refused is told then too.

All with the clicks and keys a user presses, in the text fields of Properties, Parameters and Flow settings. What the
flow must hold is what it holds when the field is left first, for another one beside it."""

import copy

import pytest
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

import test_field_undo as field_undo
from test_field_undo import adds_a_row, fields_in, flow_now, give, go_into, here, leave_for_another, shown, three_values
from test_field_undo_mutants import show_panel
from test_field_undo_rest import show_tab
from test_paths_editor_editing import clean, error_shown, flow_file, menu, save_as, saved, select_only, settle
from test_save_and_commit import SAVE_AND_COMMIT, needs_git, new_repo, windows_opened
from test_stylizer_form_any_number import let_go
from test_table_stylizer_editor import open_rule

# (fixtures these tests use)
git_config, taskloom_home, win = field_undo.git_config, field_undo.taskloom_home, field_undo.win

BLOCKS = {
    "code": {"type": "logic.python", "ui": {"x": 0, "y": 0}, "timeout": "5m",
             "inputs": {"n": {"type": "int", "value": 4}},
             "config": {"inputs": ["n"], "outputs": ["output"], "code": "output = n"},
             "retry": {"policy": "fixed", "delay": "10s", "max_attempts": 2}},
    "once": {"type": "trigger.schedule", "ui": {"x": 0, "y": 200}, "config": {"at": "2031-03-14 15:30"}},
    "monthly": {"type": "trigger.schedule", "ui": {"x": 0, "y": 400}, "config": {"cron": "0 7 3 * *"}},
    "web": {"type": "servers.api_request", "ui": {"x": 300, "y": 0}, "config": {
        "url": "http://localhost:1/x", "params": [{"key": "k", "value": "v"}]}},
    "page": {"type": "reports.html_template", "ui": {"x": 300, "y": 200}, "config": {"template": "<p>x</p>"}},
    "look": {"type": "reports.table_stylizer", "ui": {"x": 300, "y": 400}, "config": {
        "rules": [{"kind": "between", "a": 1, "b": 5, "bold": True}]}},
}
EDGES = ["code.output -> page.data"]
TOP = {"name": "flow", "description": "same", "calendar": "US", "timezone": "Europe/Madrid",
       "params": {"day": {"type": "text", "value": "today"}, "size": {"type": "int", "value": "3"}},
       "notes": {"note": {"text": "a note", "x": 0, "y": -200},
                 "frame": {"shape": "box", "x": 0, "y": 600, "width": 100, "height": 60}}}
PANELS = {"Parameters": "parameters", "Flow settings": "flow_settings"}


def opened(win, folder, look: dict | None = None) -> list:
    """Two flows alike (`look`: the settings of their Table Stylizer), just opened, the first one's tab in front; no
    other is open."""
    clean(win)
    for tab in win.tabs_list():
        win.close_tab(tab)
    let_go()
    win.show()
    blocks = {**BLOCKS, "look": {**BLOCKS["look"], "config": look or BLOCKS["look"]["config"]}}
    tabs = [win.open_flow(flow_file(folder / f"{name}.yaml", copy.deepcopy(blocks), EDGES, **copy.deepcopy(TOP)))
            for name in ("one", "two")]
    show_tab(win, tabs[0])
    win.activateWindow()
    return tabs


def show(win, tab, place: str):
    """The panel with the fields of `place`: a block, a text or a shape of the flow, or the panel itself."""
    if place in PANELS:
        show_panel(win, getattr(win, PANELS[place]))
        return getattr(win, PANELS[place])
    if place in BLOCKS:
        select_only(tab, place)
        if place == "look":
            open_rule(win, 0)
    else:
        tab.scene.clearSelection()
        tab.scene.note_items[place].setSelected(True)
        settle()
    return win.properties


def value_for(label: str, field) -> str:
    if adds_a_row(field.widget):
        return "new=1"
    return {"Timeout": "11m", "Delay": "12m", "Statuses that count as success": "201", "Font:": "Zapfino",
            "Values:": "2", "Values: (2)": "4"}.get(label, three_values(field, None)[0])


# --- the ways to go away: each gives what the flow, or the file it is saved as, holds then ---------------------------

class Away:
    def __init__(self, win, tabs, folder, monkeypatch):
        self.win, self.tabs, self.folder, self.patch = win, tabs, folder, monkeypatch

    def _press(self, keys):
        QTest.keySequence(here(), QKeySequence(keys))
        settle()

    def _file(self, name="one") -> dict:
        data = saved(self.folder / f"{name}.yaml")
        for spec in data["blocks"].values():
            spec.pop("id", None)
        return data

    def _asked(self, answer, close):
        """What `close` asks, answered."""
        asked = []
        self.patch.setattr(QMessageBox, "question", staticmethod(lambda _, title, *more: asked.append(title) or answer))
        close()
        settle()
        assert asked == ["Unsaved changes"], f"asked: {asked}"

    def another_flows_tab(self):
        show_tab(self.win, self.tabs[1])
        return flow_now(self.tabs[0])

    def a_new_flow(self):
        self._press(QKeySequence.New)
        assert self.win.current not in self.tabs
        return flow_now(self.tabs[0])

    def close_the_tab(self):
        self._asked(QMessageBox.Save, lambda: self._press(QKeySequence.Close))
        return self._file()

    def close_the_window(self):
        self._asked(QMessageBox.Cancel, self.win.close)
        return flow_now(self.tabs[0])

    def close_the_tab_before_it(self):
        self.win.tabs.tabBar().moveTab(1, 0)
        self.win.tabs.tabCloseRequested.emit(0)  # (its x)
        settle()
        assert self.win.tabs_list() == self.tabs[:1]
        return flow_now(self.tabs[0])

    def save(self):
        self._press(QKeySequence.Save)
        return self._file()

    def save_as(self):
        save_as(self.patch, self.folder / "three.yaml")
        menu(self.win, "Save as…").trigger()
        settle()
        copied = self._file("three")
        for spec in copied["blocks"].values():
            assert spec["config"].pop("active", None) is (False if spec["type"] == "trigger.schedule" else None)
        assert copied == flow_now(self.tabs[0]), "the copy is another flow"
        return copied

    def save_and_commit(self):
        assert len(windows_opened(self.win, menu(self.win, SAVE_AND_COMMIT).trigger, lambda _: None)) == 1
        return flow_now(self.tabs[0])

    def run(self):
        windows_opened(self.win, lambda: self._press("F5"))
        self.win.message_boxes.clear()  # (a flow of blocks to look at: it cannot run)
        return self._file()


WAYS = [name for name in vars(Away) if not name.startswith("_")]


@needs_git
@pytest.mark.parametrize("place", [*BLOCKS, *TOP["notes"], *PANELS])
def test_what_you_typed_is_in_its_flow_however_you_go_away(win, tmp_path, monkeypatch, place):
    """Two flows alike are open. In each text field of the place, type another value and, still in the field, go away:
    the flow, or its file, holds what it holds when you click another field first; the other flow is as it was."""
    folder, wrong, tried = new_repo(tmp_path / "flows"), [], 0
    win.resize(1500, 1000)

    def typed(label):
        tabs = opened(win, folder)
        panel = show(win, tabs[0], place)
        go_into(lambda: [panel], label)
        give(here(), shown(), value)
        return tabs, panel

    for label, field in list(fields_in(show(win, opened(win, folder)[0], place)).items()):
        if label == "QDateEdit" or label.startswith("Paste a curl command"):
            continue  # (Preview as of, and the command Fill in reads: nothing of the flow)
        if place in BLOCKS and place != "code" and label in ("Name", "Timeout"):
            continue  # (the same boxes in every block: tried in code)
        field = fields_in(show(win, opened(win, folder)[0], place))[label]
        value = value_for(label, field)
        before = flow_now(win.current)
        tabs, panel = typed(label)
        leave_for_another(panel, but=label)
        left = flow_now(tabs[0])
        if left == before:
            wrong.append(f"{label}: {value!r} changes nothing: this test tries nothing")
            continue
        tried += 1
        for way in WAYS:
            tabs, panel = typed(label)
            try:
                holds = getattr(Away(win, tabs, folder, monkeypatch), way)()
            except AssertionError as why:
                wrong.append(f"{label}, {way}: {str(why).splitlines()[0]}")
                continue
            if holds != left:
                wrong.append(f"{label}, {way}: {value!r} is lost")
            if flow_now(tabs[1]) != before:
                wrong.append(f"{label}, {way}: the other flow has changed")
    clean(win)
    assert tried and not wrong, "\n".join(wrong)


# --- a value that is refused -----------------------------------------------------------------------------------------

REFUSED = {  # what refuses it: (the place, the field, what is typed)
    "a duration": ("code", "Timeout", "abc"),
    "a setting": ("web", "Statuses that count as success", "abc"),
    "the name of an input": ("page", "from code.output", "1 x"),
    "the name of a block": ("page", "Name", "code"),
    "a number of a rule": ("look", "Values:", "abc"),
    "the name of a parameter": ("Parameters", "Preview as of, row 2 column 1", "day")}


@needs_git
@pytest.mark.parametrize("what", REFUSED)
def test_a_value_that_is_refused_is_told_however_you_go_away(win, tmp_path, monkeypatch, what):
    """Type a value that the field does not take and, still in the field, go away: the status bar says why, once, as the
    panel says it when you click another field first, and the flow is as it was."""
    place, label, value = REFUSED[what]
    folder = new_repo(tmp_path / "flows")
    win.resize(1500, 1000)

    def typed():
        tabs = opened(win, folder)
        win.statusBar().clearMessage()
        tabs[0].doc.set_flow_value("overlap", "queue")  # (an unsaved change: each way has something to save)
        before, panel = flow_now(tabs[0]), show(win, tabs[0], place)
        go_into(lambda: [panel], label)
        give(here(), shown(), value)
        return tabs, before, panel

    tabs, before, panel = typed()
    leave_for_another(panel, but=label)
    why = win.parameters.note.text().splitlines()[0] if place == "Parameters" else error_shown(win)
    assert value in why and flow_now(tabs[0]) == before
    for way in WAYS:
        tabs, before, _ = typed()
        holds, told = getattr(Away(win, tabs, folder, monkeypatch), way)(), win.statusBar().currentMessage()
        assert holds == before, way
        assert told.endswith(f"one.yaml: not changed: {why}") and told.count(why) == 1, f"{way}: {told!r}"
        assert way == "save_as" or told.startswith("one.yaml"), f"{way}: {told!r}"
    clean(win)
