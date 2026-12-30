"""A currency's sign and a totals cell's text typed in the Table Stylizer, in a list that does not have them, are kept
however you leave the box, as a font's name is (test_typed_font.py): Tab, a click in another field, Enter, another
flow's tab, save, run.

All with the clicks and keys a user presses: More… of a column shown as a currency, and the lists of the totals rows, in
the form and, after a run, in the style bar."""

import copy
from typing import NamedTuple

import pytest
from PySide6.QtCore import Qt

import test_typed_and_gone as typed_and_gone
from test_canvas_paste_and_reuse import menu
from test_field_undo import flow_now, go_into, here, replace, shown, steps, undo
from test_field_undo_rest import into_it, set_at, show_tab
from test_save_and_commit import needs_git, new_repo
from test_stylizer_form_any_number import let_go
from test_table_stylizer_clicks import click_sample, more, on_text, ran
from test_table_stylizer_editor import choose, more_for, table_code
from test_table_stylizer_totals import bar_list, in_form
from test_typed_and_gone import Away, clean, flow_file, select_only
from test_typed_font import LEAVES

# (fixtures these tests use)
git_config, taskloom_home, win = typed_and_gone.git_config, typed_and_gone.taskloom_home, typed_and_gone.win

TS13, TS15 = pytest.mark.invariant("TS-13"), pytest.mark.invariant("TS-15")
LOOK = {"columns": {"rows": {"number": {"format": "currency", "symbol": "kr"}},
                    "details": {"number": {"format": "currency", "symbol": "€"}}},
        "totals_rows": [{"check": {"text": "Total"}, "rows": {"metric": "sum"},
                         "details": {"metric": "percentile", "p": 50}}]}


def into_the_sign(win):
    more_for(win, "rows", "rows")
    go_into(lambda: [more(win)], "Currency:")


def into_the_total(column: str):
    return lambda win: into_it(lambda: in_form(win, 1, column))


class Box(NamedTuple):
    into: object  # a click in it, opening what it is in first
    path: tuple  # where the Stylizer's settings have what it sets
    shows: str
    typed: dict  # what is typed, not in the list as it is written: what is set there then
    listed: tuple = ("$", "$")  # one of the list: typed, set


BOXES = {
    "a currency's sign": Box(into_the_sign, ("columns", "rows", "number", "symbol"), "kr", {"CHF": "CHF", " ": None}),
    "a total that is a text": Box(into_the_total("check"), ("totals_rows", 0, "check"), "Total", {
        "All checks": {"text": "All checks"}, "mEDIAN": {"metric": "median"}, " ": None},
        ("Average", {"metric": "average"})),
    "a total that is a metric": Box(into_the_total("rows"), ("totals_rows", 0, "rows"), "Sum", {
        "Percentile 75": {"metric": "percentile", "p": 75}, "none": {"text": "none"}},
        ("Average", {"metric": "average"})),
    "a total that is a percentile": Box(into_the_total("details"), ("totals_rows", 0, "details"), "Percentile 50", {
        "Percentile 75": {"metric": "percentile", "p": 75}}, ("Average", {"metric": "average"}))}
every_box = pytest.mark.parametrize("name", [pytest.param(name, marks=TS13 if "sign" in name else TS15)
                                             for name in BOXES])


def opened(win, folder) -> list:
    """Two flows alike, just opened, the first one's Table Stylizer selected; no other is open. The block before it, a
    Check Table, names its columns before a run."""
    clean(win)
    for tab in win.tabs_list():
        win.close_tab(tab)
    let_go()
    win.resize(1500, 1000)
    win.show()
    blocks = {"start": {"type": "trigger.manual", "ui": {"x": -300, "y": 0}},
              "check": {"type": "checks.check_table", "ui": {"x": 0, "y": 0}, "config": {"row_count": True}},
              "look": {"type": "reports.table_stylizer", "ui": {"x": 300, "y": 0}, "config": LOOK}}
    edges = ["start.start -> check.after", "check.results -> look.table"]
    tabs = [win.open_flow(flow_file(folder / f"{name}.yaml", copy.deepcopy(blocks), edges)) for name in ("one", "two")]
    show_tab(win, tabs[0])
    win.activateWindow()
    select_only(tabs[0], "look")
    return tabs


def in_the_box(win, folder, box: Box) -> tuple[list, dict]:
    """The flows just opened and the keyboard in the first one's box: their tabs, and what the flow holds."""
    tabs = opened(win, folder)
    box.into(win)
    assert shown() == box.shows
    return tabs, flow_now(tabs[0])


def with_set(flow: dict, box: Box, value) -> dict:
    """The flow with this value set where the box sets it (None: none)."""
    flow = copy.deepcopy(flow)
    there = flow["blocks"]["look"]["config"]
    *above, last = box.path
    for step in above:
        there = there[step]
    if value is None:
        del there[last]
    else:
        there[last] = value
    return flow


@needs_git
@every_box
def test_what_is_typed_in_a_list_that_does_not_have_it_is_kept_however_you_leave_the_box(win, tmp_path, monkeypatch,
                                                                                        name):
    """Type over what the box shows and leave: the flow, or its file, holds what Enter gives, and nothing else new; the
    other flow is as it was. So does a space, which sets nothing there, and one of the list; the box emptied changes
    nothing."""
    box, folder, wrong = BOXES[name], new_repo(tmp_path / "flows"), []
    for i, (text, value) in enumerate([*box.typed.items(), box.listed, ("", "as it was")]):
        for way in [*LEAVES, *(["another_flows_tab", "save", "run"] if i == 0 else [])]:
            tabs, before = in_the_box(win, folder, box)
            replace(text)
            if way in LEAVES:
                LEAVES[way](win)
                holds = flow_now(tabs[0])
            else:
                holds = getattr(Away(win, tabs, folder, monkeypatch), way)()
            if holds != (before if text == "" else with_set(before, box, value)):
                wrong.append(f"{way}: {text!r}: {holds['blocks']['look']['config']}")
            assert flow_now(tabs[1]) == before, way
    clean(win)
    assert not wrong, "\n".join(wrong)


@every_box
def test_going_through_a_list_that_can_be_typed_in_writes_nothing(win, tmp_path, name):
    """Click into the box and leave it, with Tab or a click: the flow has no change."""
    for way in ("Tab", "a click in another field"):
        tabs, before = in_the_box(win, tmp_path, BOXES[name])
        LEAVES[way](win)
        assert flow_now(tabs[0]) == before and not tabs[0].doc.dirty, way
    clean(win)


@TS13
@pytest.mark.parametrize("first, second, sign", [("rows", "details", "kr"), ("details", "rows", "€")])
def test_going_through_the_sign_of_two_columns_leaves_each_its_own(win, tmp_path, first, second, sign):
    """Two columns selected, one with kr and one with €: the box shows the first one's. Go through it, or type CHF and
    take it back with Undo, then go through it again: each column has its own."""
    for way in ("Tab", "a click in another field"):
        tabs = opened(win, tmp_path)
        before = flow_now(tabs[0])
        click_sample(win, on_text(first, 0))
        click_sample(win, on_text(second, 0), Qt.ControlModifier)

        def through(do=lambda: None):
            go_into(lambda: [more(win)], "Currency:")
            do()
            LEAVES[way](win)
            return flow_now(tabs[0])

        assert through(lambda: shown() == sign or pytest.fail(shown())) == before and not tabs[0].doc.dirty, way
        both = through(lambda: replace("CHF"))["blocks"]["look"]["config"]["columns"]
        assert [both[c]["number"]["symbol"] for c in (first, second)] == ["CHF", "CHF"], way
        assert through(lambda: steps(undo, 1)) == before, way
        assert through() == before, way
    clean(win)


@every_box
def test_undo_takes_what_was_typed_in_a_list_back_in_one_step(win, tmp_path, name):
    """Type over what the box shows and click in another field. Back in the box, Undo shows it again, and once you leave
    the flow holds what it held. And so does the Edit menu's Undo, once."""
    box, leave = BOXES[name], LEAVES["a click in another field"]
    text, value = next(iter(box.typed.items()))
    tabs, before = in_the_box(win, tmp_path, box)
    replace(text)
    leave(win)
    box.into(win)
    assert (shown(), steps(undo, 1)) == (text, [box.shows])
    leave(win)
    assert flow_now(tabs[0]) == before

    tabs, before = in_the_box(win, tmp_path, box)
    replace(text)
    LEAVES["Tab"](win)
    assert flow_now(tabs[0]) == with_set(before, box, value)
    tabs[0].view.setFocus()
    menu(win, "Undo").trigger()
    assert flow_now(tabs[0]) == before
    clean(win)


@TS13
@pytest.mark.parametrize("way", LEAVES)
def test_the_sign_the_box_showed_first_can_be_typed_again(win, tmp_path, way):
    """The box shows kr, which its list does not have. Type CHF and leave, or pick € in the list; then type kr again and
    leave: the column has kr."""
    box = BOXES["a currency's sign"]
    for other in ("CHF", "€"):
        tabs, before = in_the_box(win, tmp_path, box)
        if other == "CHF":
            replace(other)
            LEAVES[way](win)
        else:
            choose(here(), other)
        assert flow_now(tabs[0]) == with_set(before, box, other)
        go_into(lambda: [more(win)], "Currency:")
        replace("kr")
        LEAVES[way](win)
        assert flow_now(tabs[0]) == before, other
    clean(win)


@TS15
@pytest.mark.parametrize("way", LEAVES)
def test_what_is_typed_in_the_style_bars_list_of_a_totals_cell_is_kept_too(win, qtbot, tmp_path, way):
    """Run the flow, click the totals cell in the sample, type All in its list in the style bar and leave: the cell
    holds the text All."""
    tab = ran(win, qtbot, tmp_path, table_code({"team": ["a", "b"], "rows": [5, 50]}),
              {"totals_rows": [{"team": {"text": "Total"}}]})
    click_sample(win, on_text("team", 3))
    into_it(lambda: bar_list(win, 1, "team"))
    replace("All")
    LEAVES[way](win)
    assert set_at(tab, ("totals_rows", 0)) == {"team": {"text": "All"}}
    clean(win)
