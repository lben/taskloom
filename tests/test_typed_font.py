"""A font's name typed in the Table Stylizer that is not in the box's list is kept however you leave the box, as the
guide says ("a font from the list ... or a name you type"): Tab, a click in another field, Enter, another flow's tab,
save, run; and in the Table look window, OK too.

All with the clicks and keys a user presses, in each font box there is: Table settings, and More… for a column, the
header row, the body and the whole table."""

import copy

import pytest
from PySide6.QtCore import Qt

import test_table_look
import test_typed_and_gone as typed_and_gone
from test_canvas_paste_and_reuse import menu
from test_field_undo import flow_now, go_into, key, leave_for_another, replace, shown, steps, undo
from test_save_and_commit import needs_git, new_repo
from test_table_look import click_cell, finish, in_look_window, look_more, read_look, set_in, write_look
from test_table_stylizer_clicks import EVERY, more, set_scope
from test_table_stylizer_editor import more_for
from test_typed_and_gone import Away, clean, opened, select_only

# (fixtures these tests use)
git_config, taskloom_home, win = typed_and_gone.git_config, typed_and_gone.taskloom_home, typed_and_gone.win
this_computer, look_as_found = test_table_look.this_computer, test_table_look.look_as_found

TS11, TS17 = pytest.mark.invariant("TS-11"), pytest.mark.invariant("TS-17")
FUTURA = {"table": {"font": "Futura"}, "columns": {"rows": {"width": 90}}}  # (every box shows Futura: not in the list)
FONT_BOXES = {"Table settings": ("table",), "column": ("columns", "rows"), "header": ("header",), "body": ("body",),
              "table": ("table",)}  # More… for the last four; where each one's font is set
LEAVES = {"Tab": lambda win: key(Qt.Key_Tab), "Enter": lambda win: key(Qt.Key_Return),
          "a click in another field": lambda win: leave_for_another(win.properties, but="Font:")}
every_box = pytest.mark.parametrize("box", FONT_BOXES)


def into_the_font(win, box: str):
    """Click into the font's box, opening More… first where it is there."""
    if box == "Table settings":
        return go_into(lambda: [win.properties], "Font:")
    select_only(win.current, "look")
    more_for(win, "rows", "rows")
    if box != "column":
        set_scope(win, EVERY[box][0])
    go_into(lambda: [more(win)], "Font:")


def in_a_font(win, folder, box: str) -> tuple[list, dict]:
    """Two flows just opened and the keyboard in the first one's font box, which shows Futura: their tabs, and what the
    flow holds."""
    tabs = opened(win, folder, FUTURA)
    select_only(tabs[0], "look")
    into_the_font(win, box)
    assert shown() == "Futura"
    return tabs, flow_now(tabs[0])


def with_font(flow: dict, box: str, font: str | None) -> dict:
    """The flow with this font set where `box` sets it (None: none)."""
    flow = copy.deepcopy(flow)
    there = flow["blocks"]["look"]["config"]
    *above, last = FONT_BOXES[box]
    for step in above:
        there = there[step]
    there[last] = {**{k: v for k, v in there.get(last, {}).items() if k != "font"}, **({"font": font} if font else {})}
    if not there[last]:
        del there[last]
    return flow


@TS11
@needs_git
@every_box
def test_a_font_that_is_not_in_the_list_is_kept_however_you_leave_its_box(win, tmp_path, monkeypatch, box):
    """Type Zapfino over the font shown and leave: the flow, or its file, holds Zapfino there and nothing else new; the
    other flow is as it was."""
    folder, wrong = new_repo(tmp_path / "flows"), []
    win.resize(1500, 1000)
    for way in [*LEAVES, "another_flows_tab", "save", "run"]:
        tabs, before = in_a_font(win, folder, box)
        replace("Zapfino")
        if way in LEAVES:
            LEAVES[way](win)
            holds = flow_now(tabs[0])
        else:
            holds = getattr(Away(win, tabs, folder, monkeypatch), way)()
        if holds != with_font(before, box, "Zapfino"):
            wrong.append(f"{way}: Zapfino is lost: {holds['blocks']['look']['config']}")
        assert flow_now(tabs[1]) == before, way
    clean(win)
    assert not wrong, "\n".join(wrong)


@TS11
@every_box
def test_a_font_box_left_without_a_new_name_does_what_it_did(win, tmp_path, box):
    """Go through the box without typing, with Tab or a click: nothing is written. A name of the list in other capitals
    is taken as the list writes it. The box emptied changes nothing; a space in it is no font: none is set there."""
    win.resize(1500, 1000)
    for way, leave in LEAVES.items():
        if way != "Enter":
            tabs, before = in_a_font(win, tmp_path, box)
            leave(win)
            assert flow_now(tabs[0]) == before and not tabs[0].doc.dirty, way
        for text, font in {"gEORGIA": "Georgia", "": "Futura", " ": None}.items():
            tabs, before = in_a_font(win, tmp_path, box)
            replace(text)
            leave(win)
            wanted = before if text == "" else with_font(before, box, font)
            assert flow_now(tabs[0]) == wanted, f"{way}: {text!r}: {flow_now(tabs[0])['blocks']['look']['config']}"
    clean(win)


@TS11
@every_box
def test_undo_takes_a_font_that_is_not_in_the_list_back_in_one_step(win, tmp_path, box):
    """Type Zapfino and click in another field. Back in the box, Undo shows Futura, and once you leave the flow holds
    what it held: no font of its own where it only showed the whole table's. And so does the Edit menu's Undo, once."""
    win.resize(1500, 1000)
    leave = LEAVES["a click in another field"]
    tabs, before = in_a_font(win, tmp_path, box)
    replace("Zapfino")
    leave(win)
    into_the_font(win, box)
    assert (shown(), steps(undo, 1)) == ("Zapfino", ["Futura"])
    leave(win)
    assert flow_now(tabs[0]) == before

    tabs, before = in_a_font(win, tmp_path, box)
    replace("Zapfino")
    LEAVES["Tab"](win)
    assert flow_now(tabs[0]) == with_font(before, box, "Zapfino")
    tabs[0].view.setFocus()
    menu(win, "Undo").trigger()
    assert flow_now(tabs[0]) == before
    clean(win)


@TS17
@pytest.mark.parametrize("way", [*LEAVES, "OK"])
def test_a_font_that_is_not_in_the_list_is_kept_in_the_table_look_window(win, look_as_found, way):
    """Settings, Table look: Edit…, a click on the sample's header row, More…: type Zapfino and leave the box, or press
    OK while still in it (on a Mac a button does not take the keyboard): the look saved holds Zapfino."""
    write_look(win.home.root, {"table": {"font": "Futura"}})

    def do(window):
        click_cell(window, 0, 0)
        go_into(lambda: [look_more(window)], "Font:")
        assert shown() == "Futura"
        replace("Zapfino")
        if way == "a click in another field":
            leave_for_another(look_more(window), but="Font:")
        elif way != "OK":
            LEAVES[way](win)
        if window.isVisible():  # (Enter presses OK too)
            finish(window, "OK")

    in_look_window(win, do)
    assert set_in(read_look(win.home.root)) == {"table": {"font": "Futura"}, "header": {"font": "Zapfino"}}
