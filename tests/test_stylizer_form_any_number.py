"""The Table Stylizer's form on whatever a flow file holds (stage 8d; FX-5, FX-6 and FX-10 of
docs/promises/everyday-fixes.yaml).

Through the real editor window (the `win` fixture): a flow file written as by hand is opened, the Stylizer selected,
its form read as a user reads it, something else in it changed, the flow saved, and the file read again. Controls are
found and set as in tests/test_table_stylizer_editor.py and tests/test_table_stylizer_clicks.py.

The number boxes are found by what they are, in every part of the form (`parts`): a number is typed into each box the
part shows, and the settings of the flow that then hold that number are the ones the box writes (`boxes_and_settings`).
So a new box of the form is in these tests from the day it is there.

What the implementer must give (FX-5, FX-10): a box whose setting holds a value it cannot show stays in its place in
the form and names that value where the user reads it: see `says` and `names`. The words are the implementer's."""

import copy
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QHelpEvent, QTextDocument  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QFormLayout, QLabel,  # noqa: E402
                               QLineEdit, QToolTip, QWidget)
from pytestqt.exceptions import format_captured_exceptions  # noqa: E402

from tests.test_load_state import TODAY, load_state  # noqa: E402
from tests.test_paths_editor_editing import clean, menu, select_only, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (bar, click_sample, more, on_text, scope_box, selects,  # noqa: E402
                                              set_scope)
from tests.test_table_stylizer_editor import (GREEN, NO_COLOUR, QUICK, body, choose, config_of, enter,  # noqa: E402
                                              flow, grid, in_combo, in_spin_box, more_for, one, open_rule, opened,
                                              pick_colour, plain, row, rule_box, rule_items, run_now, table_code,
                                              table_settings, visible, wait_for)
from tests.test_table_stylizer_invalid import left_as_written, saved_settings, shows_the_form  # noqa: E402
from tests.test_table_stylizer_totals import TOTALS_SCOPE, in_form  # noqa: E402

# What a flow file may hold where the form has a number box: whole numbers at and past what a box can count to
# (2^31 - 1), one past what a decimal number of a computer can be (10^400), and true, which is no number.
ODD = [2**31 - 1, 2**31, -2**31 - 1, pytest.param(10**30, id="1e30"), pytest.param(10**400, id="1e400"),
       pytest.param(True, id="true")]
OWN = {"Lowest": "#f8696b", "Middle": "#ffeb84", "Highest": "#63be7b"}  # a colour scale's own: Excel's (TS-16)
SCALE_BUTTONS = {f"{place} colour" for place in OWN}
SIDES = ("top", "right", "bottom", "left")

# Check Table's results come into the Stylizer (tests' `flow`, after_checks), so its columns are known before a run:
# check, outcome, rows, details. Every part of the form that has number boxes is there: a column with a number format,
# totals rows, and a rule of each kind that takes numbers.
CHECKED = table_code({"n": [1, 2, 3]})
BASE = {
    "first_rows": 20,
    "columns": {"rows": {"number": {"format": "number"}}},
    "totals_rows": [{"check": {"text": "Total"}, "rows": {"metric": "sum"}}],
    "rules": [{"columns": ["rows"], "kind": "above", "a": 3},
              {"columns": ["rows"], "kind": "between", "a": 1, "b": 3},
              {"columns": ["rows"], "kind": "equal_to", "a": 3},
              {"columns": ["rows"], "kind": "is_one_of", "values": [3]},
              {"columns": ["rows"], "kind": "colour_scale", "colours": list(OWN.values()), "low": 1, "mid": 2,
               "high": 3}],
}
# A table of its own for the tests that show the sample.
TEAMS = table_code({"team": ["a", "b", "c"], "n": [1, 50, 100]})


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The test's own Taskloom folder (the `win` fixture's), for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


# --- the parts of the form, and what they hold ------------------------------------------------------------------------

def parts(win):
    """Each part of the Stylizer's form, opened in turn as a user opens it: (its name, what gives its widgets now, as
    Properties is built again after each change). First the form as it opens; then, for the column rows and each scope
    the style bar's Scope box offers, the bar and More…; then each rule."""
    yield "the form as it opens", lambda: [body(win)]
    more_for(win, "rows", "rows")
    yield "More for the column", lambda: [bar(win), more(win)]
    scopes = scope_box(win)
    for scope in [scopes.itemText(i) for i in range(1, scopes.count()) if scopes.model().item(i).isEnabled()]:
        set_scope(win, scope)
        yield f"More for {scope.lower()}", lambda: [bar(win), more(win)]
    for i in range(len(rule_items(win))):
        open_rule(win, i)
        yield f"rule {i + 1}", lambda: [rule_box(win)]


def let_go():
    """Delete the forms Properties has built anew since, as the editor does between two clicks (a walk of the form
    builds hundreds: kept to its end, they take longer than the walk)."""
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def boxes(roots) -> list[QWidget]:
    """The boxes a value is typed in, in `roots` (a list's own text box is the list's)."""
    return [w for root in roots() for w in root.findChildren(QWidget)
            if isinstance(w, (QAbstractSpinBox, QLineEdit)) and visible(w) and not in_combo(w) and not in_spin_box(w)]


def leaves(value, path=()):
    """Each value of a setting that is no map or list, by where it is: ("table", "size")."""
    if isinstance(value, (dict, list)):
        for key, held in value.items() if isinstance(value, dict) else enumerate(value):
            yield from leaves(held, (*path, key))
    else:
        yield path, value


def numbers(config: dict) -> dict:
    return {path: v for path, v in leaves(config) if type(v) in (int, float)}


def another_number(box):
    """A number to type that the box takes and does not show now."""
    if isinstance(box, QAbstractSpinBox):
        return box.value() + 1 if box.value() < box.maximum() else box.value() - 1
    return 7 if box.text() != "7" else 8


def walked(win, tab) -> dict:
    """{(a part of the form, a box's place among its boxes): where the numbers it writes are in the settings}."""
    found = {}
    for part, roots in parts(win):
        for i in range(len(boxes(roots))):
            box = boxes(roots)[i]
            if not box.isEnabled():
                continue
            typed, before, counts = another_number(box), numbers(config_of(tab)), isinstance(box, QAbstractSpinBox)
            enter(box, typed)
            written = [p for p, v in numbers(config_of(tab)).items() if v == typed and before.get(p) != v]
            assert written or not counts, f"{part}: a number typed in number box {i + 1} is in no setting"
            if written:  # (else a box of texts, as the one of "If the table is empty, show")
                found[(part, i)] = written
            let_go()
    some = {("first_rows",), ("table", "size"), ("table", "border", "width"), ("table", "letter_spacing"),
            ("header", "line_height"), ("columns", "rows", "number", "decimals"), ("columns", "rows", "width"),
            ("totals", "border_top", "width"), ("rules", 0, "a"), ("rules", 1, "b"), ("rules", 4, "low")}
    missed = some - {p for written in found.values() for p in written}
    assert not missed, f"the walk of the form missed the boxes of {missed}"
    return found


_WALKED = {}  # (what the walk found: the same for every test, so walked once)


def boxes_and_settings(win, tmp_path) -> tuple[dict, dict]:
    """(the settings of a flow with every number the form's boxes write set, what `walked` found in it)."""
    if not _WALKED:
        tab = opened(win, flow(tmp_path / "walked.yaml", CHECKED, BASE, after_checks=True))
        try:
            found = walked(win, tab)
            _WALKED.update(config=copy.deepcopy(config_of(tab)), found=found)
        finally:
            clean(win)
        assert win.close_tab(tab)
    return copy.deepcopy(_WALKED["config"]), _WALKED["found"]


def held(config, path):
    """What the settings hold at `path` (None: nothing)."""
    for key in path:
        try:
            config = config[key]
        except (KeyError, IndexError, TypeError):
            return None
    return config


def put(config: dict, path: tuple, value):
    held(config, path[:-1])[path[-1]] = value


def lost(config: dict, paths, value) -> list[str]:
    """The settings of `paths` that hold `value` no more, as it was written (true is not 1, nor 3 the same as 3.0)."""
    now = {".".join(map(str, p)): held(config, p) for p in paths}
    return [f"{where} is {short(v)}" for where, v in now.items() if type(v) is not type(value) or v != value]


# --- what a box says --------------------------------------------------------------------------------------------------

def short(value) -> str:
    text = str(value)
    return text if len(text) <= 40 else f"{text[:10]}… ({len(text)} digits)"


def on_hover(win, box: QWidget) -> str:
    """What resting the mouse on the box shows: its row's card, else a tooltip."""
    win.properties.ensureWidgetVisible(box)
    win.properties.card.dismiss()
    QToolTip.hideText()
    settle()
    under = box.childAt(box.rect().center()) or box  # (a number box: its text)
    at = under.rect().center()
    QApplication.sendEvent(under, QHelpEvent(QEvent.ToolTip, at, under.mapToGlobal(at)))
    card = win.properties.card
    shown = QTextDocument()
    shown.setHtml(card.text() if card.isVisible() else QToolTip.text())
    card.dismiss()
    QToolTip.hideText()
    return shown.toPlainText()


def beside(win, box: QWidget) -> list[str]:
    """The lines of text in the box's row of the form, after the row's label."""
    for form in body(win).findChildren(QFormLayout):
        for r in range(form.rowCount()):
            field = form.itemAt(r, QFormLayout.FieldRole)
            widget = field.widget() if field else None
            if widget is not None and (widget is box or widget.isAncestorOf(box)):
                return [plain(w) for w in widget.findChildren(QLabel) if visible(w)]
    return []


def says(win, box: QWidget) -> str:
    """What the user reads of a box's value, in one text. The implementer must name the value the flow file holds
    (`names`) in one of these places, whichever: the box's own text; a text in the box's row of the form, beside or
    under the box; or what resting the mouse on the box shows (in Properties that is the row's card, not the box's
    toolTip(), which the card's own text replaces)."""
    return "\n".join([box.text(), *beside(win, box), on_hover(win, box)])


def names(said: str, value) -> bool:
    """`said` names the value the flow file holds: true as true (or True); a number by all its digits, as in the file,
    or, when it has more than 20 (10^30, 10^400), by at least its first 10 (a cut one: 1000000000…)."""
    if value is True:
        return re.search(r"\btrue\b", said, re.IGNORECASE) is not None
    digits = str(value)
    cut = r"(?!\d)" if len(digits) <= 20 else ""
    return re.search(rf"(?<![\d-]){re.escape(digits if cut else digits[:10])}{cut}", said) is not None


def unsaid(win, part: str, roots, i: int, value) -> list[str]:
    """What is wrong with box i of a part of the form, whose setting holds `value` ([]: it says so)."""
    shown = boxes(roots)
    if i >= len(shown):
        return [f"{part}: box {i + 1} is gone"]
    text = says(win, shown[i])
    return [] if names(text, value) else [f"{part}, box {i + 1}: the file holds {short(value)}, and it says {text!r}"]


def press_enter(win, box: QWidget):
    """Enter in a box, nothing typed."""
    win.properties.ensureWidgetVisible(box)
    QTest.keyClick(box, Qt.Key_Return)
    settle()


def nothing_raised(raised, what: str):
    assert not raised, f"Properties raised {what}:\n{format_captured_exceptions(raised)}"


# --- FX-5: every number box -------------------------------------------------------------------------------------------

@pytest.mark.invariant("FX-5")
@pytest.mark.parametrize("value", ODD)
def test_the_form_opens_with_any_number_in_every_number_box_each_box_says_it_and_a_save_keeps_it(
        win, qtbot, tmp_path, value):
    """The flow file holds `value` in every setting a number box of the Stylizer's form writes (sizes, paddings,
    borders, spaces, widths, decimals, the first rows, the rules' numbers, a colour scale's ends). Selecting the
    Stylizer opens the form, and so do More… for a column and for each scope, and each rule; nothing in the flow
    changes by it. Every box whose value the file holds says that value; Enter in the box, nothing typed, leaves it.
    Then a colour is picked in each part of the form, a text typed in Rows and a totals cell chosen, and the flow saved:
    the file holds those, and `value` as it was written in every one of the settings."""
    config, found = boxes_and_settings(win, tmp_path)
    paths = sorted({p for written in found.values() for p in written}, key=repr)
    for path in paths:
        put(config, path, value)
    file = flow(tmp_path / "flow.yaml", CHECKED, config, after_checks=True)
    written = file.read_bytes()
    tab = opened(win, file, select=None)

    try:
        shows_the_form(win, qtbot, tab)
        left_as_written(tab, file, written, config)

        faults = []
        with qtbot.captureExceptions() as raised:
            try:
                for part, roots in parts(win):
                    for i in (i for where, i in found if where == part):
                        faults += unsaid(win, part, roots, i, value)
                        press_enter(win, boxes(roots)[i])
                        gone = lost(config_of(tab), paths, value)
                        if gone:
                            faults.append(f"{part}, box {i + 1}: Enter, nothing typed: {gone}")
                            menu(win, "Undo").trigger()
                            settle()
                        let_go()
            finally:  # (what raised is the failure, rather than what the form then lacks)
                nothing_raised(raised, "as each part of the form was opened, or on Enter in a box")

        with qtbot.captureExceptions() as raised:
            try:
                picked = change_something_else(win)
                menu(win, "Save").trigger()
                settle()
            finally:
                nothing_raised(raised, "as something else was changed")
        saved = saved_settings(file)
        assert [v for _, v in leaves(saved)].count(GREEN) == picked and saved["empty_text"] == "nothing today" and (
            saved["totals_rows"][0]["check"] == {"metric": "count"}), f"the changes are not in the file: {saved}"
        faults += [f"after the save: {gone}" for gone in lost(saved, paths, value)]
        assert not faults, f"{len(faults)} faults:\n" + "\n".join(faults)
    finally:
        clean(win)


def change_something_else(win) -> int:
    """Change a setting beside the numbers in each map or list of the settings that holds one: a colour picked in each
    part of the form (a border's: its width is beside it), a totals cell, a text in Rows. How many colours."""
    enter(one(row(body(win), "If the table is empty, show:"), QLineEdit), "nothing today")
    choose(in_form(win, 1, "check"), "Count")
    picked = 0
    for part, roots in parts(win):
        colours = {b.accessibleName(): b for b in colour_buttons(roots) if b.isEnabled()}
        name = next((n for n in ("Border colour", "Top border colour", "Lowest colour", "Fill") if n in colours), None)
        assert name, f"{part}: no colour to pick ({list(colours)})"
        pick_colour(colours[name], GREEN)
        picked += 1
        let_go()
    return picked


RULES = {  # id: a rule of each kind that takes numbers, holding the value v
    "above": lambda v: {"kind": "above", "a": v},
    "between": lambda v: {"kind": "between", "a": v, "b": v},
    "is one of": lambda v: {"kind": "is_one_of", "values": [v]},
    "colour scale": lambda v: {"kind": "colour_scale", "colours": list(OWN.values()), "low": v, "mid": v, "high": v},
}


@pytest.mark.invariant("FX-5")
@pytest.mark.parametrize("value", ODD)
def test_the_form_opens_with_a_rule_on_any_number_over_the_table_of_the_last_run(
        win, qtbot, monkeypatch, tmp_path, value):
    """The flow has run, so the form shows the sample; then the flow file is changed by hand: a rule on n (shown with
    2 decimals) holds `value`, for each kind of rule that takes numbers, one flow at a time (Validate takes such a
    number, so the sample and the rule's sentence are worked out with it). The flow opened and that run's state
    loaded, selecting the Stylizer opens the form, a click on the rule opens it, and each of its boxes says the value;
    the file and the flow stay as written."""
    file = flow(tmp_path / "flow.yaml", TEAMS, {})
    tab = opened(win, file, select=None)
    run_now(win, qtbot, tab)
    ran = tab.runs[-1].run_id
    assert win.close_tab(tab)

    faults = []
    for kind, rule in RULES.items():
        config = {"columns": {"n": {"number": {"format": "number", "decimals": 2}}},
                  "rules": [{"columns": ["n"], **rule(value)}]}
        flow(file, TEAMS, config)
        written = file.read_bytes()
        tab = opened(win, file, select=None)
        load_state(win, qtbot, ran, TODAY, monkeypatch)
        with qtbot.captureExceptions() as raised:
            select_only(tab, "stylize")
            if not raised:
                open_rule(win, 0)
        if raised:
            faults.append(f"{kind}: {raised[0][0].__name__}: {raised[0][1]}")
        else:
            count = len(boxes(lambda: [rule_box(win)]))
            assert count == [v for _, v in leaves(rule(value))].count(value), f"{kind}: the rule shows {count} boxes"
            faults += [why for i in range(count) for why in unsaid(win, kind, lambda: [rule_box(win)], i, value)]
            left_as_written(tab, file, written, config)
        clean(win)
        assert win.close_tab(tab)
    assert not faults, f"{len(faults)} faults:\n" + "\n".join(faults)


@pytest.mark.invariant("FX-5")
@pytest.mark.parametrize("value", ODD)
def test_the_form_opens_with_any_number_as_a_totals_cells_percentile_and_its_box_says_it(
        win, qtbot, monkeypatch, tmp_path, value):
    """The flow has run with n's totals cell a sum; then the flow file is changed by hand to a percentile whose number
    is `value`. The flow opened and that run's state loaded, selecting the Stylizer opens the form. Percentile's own
    box shows only for a totals cell clicked in the sample, and there is a sample only once the settings are right: so
    Sum picked in the form's list, a click on the cell, then Undo: the flow holds the value again, and the box says it.
    Enter in the box, nothing typed, another totals cell changed and a save leave it in the file as written."""
    file = flow(tmp_path / "flow.yaml", TEAMS, {"totals_rows": [{"n": {"metric": "sum"}}]})
    tab = opened(win, file, select=None)
    run_now(win, qtbot, tab)
    ran = tab.runs[-1].run_id
    clean(win)
    assert win.close_tab(tab)
    config = {"totals_rows": [{"n": {"metric": "percentile", "p": value}}]}
    flow(file, TEAMS, config)
    written = file.read_bytes()
    tab = opened(win, file, select=None)
    load_state(win, qtbot, ran, TODAY, monkeypatch)

    try:
        shows_the_form(win, qtbot, tab)
        left_as_written(tab, file, written, config)

        choose(in_form(win, 1, "n"), "Sum")
        wait_for(lambda: len(grid(win)) == 5, QUICK, lambda: f"the sample: {grid(win)}")
        click_sample(win, on_text("n", 4))
        selects(win, TOTALS_SCOPE, "a click on n's totals cell")
        with qtbot.captureExceptions() as raised:
            menu(win, "Undo").trigger()
            settle()
        nothing_raised(raised, "showing the percentile in the style bar")
        assert config_of(tab) == config, f"after Undo: {config_of(tab)}"
        assert len(boxes(lambda: [bar(win)])) == 1, "the bar does not show Percentile's box alone"
        faults = unsaid(win, "the style bar", lambda: [bar(win)], 0, value)
        press_enter(win, boxes(lambda: [bar(win)])[0])
        choose(in_form(win, 1, "team"), "Count")
        menu(win, "Save").trigger()
        settle()
        saved = saved_settings(file)
        assert saved["totals_rows"][0]["team"] == {"metric": "count"}, f"the change is not in the file: {saved}"
        faults += lost(saved, [("totals_rows", 0, "n", "p")], value)
        assert not faults, "\n".join(faults)
    finally:
        clean(win)


# --- FX-10: a padding written true ------------------------------------------------------------------------------------

PADDED = {  # id: the table's paddings as the flow file holds them
    "all four sides": {f"padding_{side}": True for side in SIDES},
    "one side, the others 0": {f"padding_{side}": side == "left" or 0 for side in SIDES},
}


@pytest.mark.invariant("FX-10")
@pytest.mark.parametrize("case", list(PADDED))
def test_a_padding_written_true_never_shows_as_0_px_every_side(win, qtbot, tmp_path, case):
    """The flow file holds the table's padding as true, on all four sides or on the left one with 0 on the others.
    Table settings' Padding row does not read "0 px, every side": it says true. More… for the whole table: the box of
    each side written true says true. The table's text colour changed and the flow saved, each side is in the file as
    it was written."""
    config = {"table": dict(PADDED[case]), "columns": {"rows": {}}}
    file = flow(tmp_path / "flow.yaml", CHECKED, config, after_checks=True)
    tab = opened(win, file, select=None)
    try:
        shows_the_form(win, qtbot, tab)
        box = one(table_settings(win, "Padding:"), QAbstractSpinBox)
        reads = (box.text(), " ".join(beside(win, box)))
        faults = [f"the Padding row reads {reads}"] * (reads == ("0 px", "every side"))
        if not names(says(win, box), True):
            faults.append(f"the Padding row does not say true: {says(win, box)!r}")
        more_for(win, "rows", "rows")
        set_scope(win, "The whole table")
        for side in (s for s in SIDES if config["table"][f"padding_{s}"] is True):
            text = says(win, one(more(win).findChildren(QAbstractSpinBox), QAbstractSpinBox, f"Padding {side}"))
            if not names(text, True):
                faults.append(f"More… for the whole table, Padding {side}: {text!r}")

        pick_colour(one(table_settings(win, "Text:"), QAbstractButton, "Text colour"), GREEN)
        menu(win, "Save").trigger()
        settle()
        saved = saved_settings(file)["table"]
        as_written = {key: repr(v) for key, v in {**config["table"], "color": GREEN}.items()}  # (true is not 1)
        assert {key: repr(v) for key, v in saved.items()} == as_written, f"the file holds {saved}"
        assert not faults, "\n".join(faults)
    finally:
        clean(win)


# --- FX-6: back to Taskloom's own look --------------------------------------------------------------------------------

def colour_buttons(roots) -> list[QAbstractButton]:
    """The buttons in `roots` whose list ends with "Back to Taskloom's own look (no colour set)"."""
    return [b for root in roots() for b in root.findChildren(QAbstractButton) if visible(b)
            and getattr(b, "menu", lambda: None)() and NO_COLOUR in [a.text() for a in b.menu().actions()]]


def shows(button: QAbstractButton) -> tuple[str, str, str]:
    """What a colour button shows: its text, what the mouse resting on it shows, and the colour of its patch."""
    patch = button.icon().pixmap(14, 14).toImage()
    middle = patch.pixelColor(patch.width() // 2, patch.height() // 2)
    return button.text(), button.toolTip(), middle.name() if middle.alpha() else "none"


SCALES = {2: ["#111111", "#333333"], 3: ["#111111", "#222222", "#333333"]}  # no colour of Taskloom's


@pytest.mark.invariant("FX-6")
@pytest.mark.parametrize("count, place", [(2, "Lowest"), (2, "Highest"), (3, "Lowest"), (3, "Middle"), (3, "Highest")])
def test_back_to_taskloom_s_own_look_on_a_colour_scales_button_puts_taskloom_s_own_colour_back(
        win, tmp_path, count, place):
    """A colour scale of 2 or 3 colours of the user's own. On one of its colour buttons, "Back to Taskloom's own look
    (no colour set)": the button shows Taskloom's own colour of that place (the lowest red, the middle yellow, the
    highest green, as a new scale has them) and the others keep theirs; saved, the file holds the same."""
    colours = SCALES[count]
    file = flow(tmp_path / "flow.yaml", CHECKED, {"rules": [{"columns": ["rows"], "kind": "colour_scale",
                                                             "colours": colours}]}, after_checks=True)
    opened(win, file)
    try:
        open_rule(win, 0)
        places = [p for p in OWN if count == 3 or p != "Middle"]
        expected = [OWN[p] if p == place else colour for p, colour in zip(places, colours)]
        pick_colour(one(colour_buttons(lambda: [rule_box(win)]), QAbstractButton, f"{place} colour"), NO_COLOUR)

        patches = [shows(one(colour_buttons(lambda: [rule_box(win)]), QAbstractButton, f"{p} colour"))[2]
                   for p in places]
        menu(win, "Save").trigger()
        settle()
        saved = saved_settings(file)["rules"][0]["colours"]
        assert (patches, saved) == (expected, expected), (
            f"the buttons show {patches} and the file holds {saved}, not {expected}")
    finally:
        clean(win)


@pytest.mark.invariant("FX-6")
def test_back_to_taskloom_s_own_look_goes_on_working_on_every_other_colour_button_of_the_form(win, tmp_path):
    """No colour is set in the flow. On every colour button of the form but a colour scale's (the table's, the
    header's, the stripes', each border's, the style bar's for a column and for each scope, a rule's), found by their
    list's "Back to Taskloom's own look (no colour set)": a green picked shows on the button; then that entry, and the
    button shows what it showed before. Saved, the file holds the green nowhere."""
    file = flow(tmp_path / "flow.yaml", CHECKED, BASE, after_checks=True)
    opened(win, file)
    try:
        faults, tried = [], 0
        for part, roots in parts(win):
            for i, name in enumerate([b.accessibleName() for b in colour_buttons(roots)]):
                if name in SCALE_BUTTONS or not colour_buttons(roots)[i].isEnabled():
                    continue
                before = shows(colour_buttons(roots)[i])
                pick_colour(colour_buttons(roots)[i], GREEN)
                green = shows(colour_buttons(roots)[i])
                pick_colour(colour_buttons(roots)[i], NO_COLOUR)
                after = shows(colour_buttons(roots)[i])
                tried += 1
                let_go()
                if green[2] != GREEN or after != before:
                    faults.append(f"{part}, {name}: before {before}, {GREEN} picked {green}, then back {after}")
        assert tried > 20, f"the walk of the form found {tried} colour buttons"
        menu(win, "Save").trigger()
        settle()
        assert GREEN not in file.read_text(encoding="utf-8"), saved_settings(file)
        assert not faults, "\n".join(faults)
    finally:
        clean(win)
