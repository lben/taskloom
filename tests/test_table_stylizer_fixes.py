"""The Table Stylizer's editor, stage 8c: TS-18 (every colour offered by name is that colour), TS-19 (a column's More…
opens right under the list of columns), TS-23 (a padding whose sides differ), and TS-20's one line and TS-21's space
between cells as Table settings and the sample show them (docs/promises/table-stylizer.yaml).

Driven as tests/test_table_stylizer_editor.py drives Properties: the real editor window, its lists, boxes and buttons
as the user sees them, the sample, the flow as it is saved, and the email of an engine run.

What the implementer must give (besides that file's contract):
- A colour button's list (mockup 5): each colour a button in the list, reading (or named) as the colour, its tooltip
  holding its #rrggbb; "Back to Taskloom's own look (no colour set)" and "Other colour…" stay items of the menu.
  Picking one closes the list. The names, decided: NAMES here.
- The three colours of a scale read "Soft red", "Soft yellow", "Soft green", on their buttons and in the sentence
  "Runs: colour scale, Soft red → Soft yellow → Soft green".
- Table settings: a number box named (or in a row labelled) "Space between cells", 0 to 20 px, writing
  `table: {cell_space: 4}`; the "Padding:" row, which with four equal sides reads as one number and "every side", and
  otherwise says that they differ, with each side's number beside its name ("top 6 px, right 10 px…")."""

import colorsys
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QLabel, QSpinBox,  # noqa: E402
                               QToolButton)

from tests.test_paths_editor_editing import clean, menu, settle  # noqa: E402
from tests.test_table_look import (click_cell, finish, in_look_window, look_more, look_scope,  # noqa: E402
                                   look_table, read_look, set_in, showing, this_computer, write_look)
from tests.test_table_stylizer_clicks import (MORE_PANEL, click_sample, more, on_text, panels, ran,  # noqa: E402
                                              selects, text_span)
from tests.test_table_stylizer_editor import (QUICK, body, choose, click, columns_view, config_of,  # noqa: E402
                                              data_table, engine_html, enter, group, holding, look_as_found, more_for,
                                              offered_colours, one, open_rule, plain, reads, row, rule_items, sample,
                                              table_code, table_settings, theme, visible, wait_for)
from tests.test_table_stylizer_import import Importing, open_flow, page, reference  # noqa: E402
from tests.test_table_stylizer_scales import place  # noqa: E402

assert look_as_found and this_computer  # (fixtures: `this_computer` runs by itself, the Taskloom folder a made-up one)

NAMES = {"Red": "#ff0000", "Orange": "#ff8c00", "Yellow": "#ffff00", "Green": "#00b050", "Blue": "#0070c0",
         "Purple": "#7030a0", "Black": "#000000", "Grey": "#808080", "White": "#ffffff", "Light red": "#ffc7ce",
         "Light amber": "#ffeb9c", "Light green": "#c6efce", "Dark red": "#9c0006", "Dark amber": "#9c5700",
         "Dark green": "#006100"}  # (as decided; Taskloom's own four are named beside them, unchanged)
OWN = {"#1c2530", "#2c5d8f", "#d5dce4", "#f3f6f9"}  # its ink, header blue, grey line and stripe grey
SOFT = {"Soft red": "#f8696b", "Soft yellow": "#ffeb84", "Soft green": "#63be7b"}  # a colour scale's
SCALE = {"columns": ["runs"], "kind": "colour_scale", "colours": list(SOFT.values())}
FILL_RULE = {"columns": ["runs"], "kind": "above", "a": 1000, "fill": "#ffc7ce"}
DATA = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315], "hours": [3, 5, 8]})
EVERY = "every side"
SIDES = ("top", "right", "bottom", "left")


# --- TS-18: a colour's name is what it looks like ---------------------------------------------------------------------

HUES = {"red": (345, 15), "orange": (20, 45), "amber": (30, 52), "yellow": (49, 70), "green": (90, 160),
        "blue": (195, 240), "purple": (265, 300)}  # degrees round the colour circle, from and to


def seen_as(colour: str) -> tuple[float, float, float]:
    """The colour's hue (0 to 360 degrees), its lightness (0 black to 1 white), and how far it is from grey (0 to
    1)."""
    r, g, b = (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))
    hue, light, _ = colorsys.rgb_to_hls(r, g, b)
    return hue * 360, light, max(r, g, b) - min(r, g, b)


def wrong_name(name: str, colour: str) -> str | None:
    """Why `name` is not what `colour` looks like (None: it is). A plain name (Red) is the full colour; Light and Soft
    are a pale and a paler-than-full one, Dark a dark one; a word this does not know is wrong until it is added here
    with what it looks like."""
    hue, light, chroma = seen_as(colour)
    words = name.lower().split()
    if words == ["ink"]:
        return None if light < 0.2 and chroma < 0.1 else "ink is nearly black"
    if words in (["black"], ["white"]):
        return None if light == (words == ["white"]) else f"not {words[0]}"
    if "grey" in words and set(words) <= {"grey", "line", "stripe", "light", "dark"}:
        if chroma > 0.08:
            return "not a grey"
        return None if len(words) > 1 or 0.35 <= light <= 0.65 else "grey alone is midway from black to white"
    if words == ["header", "blue"]:
        words = ["blue"]
    if words[-1] not in HUES or words[:-1] not in ([], ["light"], ["soft"], ["dark"]):
        return "a name this test does not know: say in wrong_name what it looks like"
    first, last = HUES[words[-1]]
    if chroma < 0.1 or not (first <= hue <= last if first < last else hue >= first or hue <= last):
        return f"its hue is {hue:.0f} degrees, and {words[-1]} is from {first} to {last}"
    wanted = {"light": (0.78, 0.97), "soft": (0.55, 0.78), "dark": (0.1, 0.33)}.get(words[0], (0.3, 0.55))
    return None if wanted[0] <= light <= wanted[1] else (
        f"its lightness is {light:.2f}, and {name.lower()} is from {wanted[0]} to {wanted[1]}")


def colour_buttons(root) -> list[QToolButton]:
    """Every button in `root` that lists colours by name."""
    return [b for b in root.findChildren(QToolButton) if visible(b) and offered_colours(b)]


def problems(buttons, where: str) -> list[str]:
    """Each colour a button offers, or shows itself, under a name that is not that colour's."""
    found = []
    for b in buttons:
        named = [(name, code) for name, code, _ in offered_colours(b)]
        shown = re.fullmatch(r".*: (#[0-9a-f]{6})", b.toolTip().lower())
        if shown and b.text().split(" ")[-1].lower() in (*HUES, "grey", "black", "white", "ink"):
            named.append((b.text(), shown[1]))  # (a scale's button reads its colour's name)
        found += [f"{where}, {b.accessibleName() or b.text()}: {name!r} is {code}: {why}"
                  for name, code in named if (why := wrong_name(name, code))]
    return found


@pytest.mark.invariant("TS-18")
@pytest.mark.parametrize("shade", ["Light", "Dark"])
def test_every_colour_offered_by_name_is_that_colour_wherever_colours_are_offered(win, qtbot, tmp_path, look_as_found,
                                                                                  shade):
    """In the light and the dark theme, every button that lists colours: Table settings, a rule's fill and text, a
    colour scale's three, the style bar and More… of a column with borders of its own, and the Table look window in
    Settings. Each name says the hue and how pale or dark it is: "Red" is red, and Excel's soft fill is "Light red"."""
    theme(win, shade)
    line = {"width": 1, "style": "solid", "color": "#000000"}
    ran(win, qtbot, tmp_path, DATA, {"rules": [FILL_RULE, SCALE],
                                     "columns": {"runs": {f"border_{side}": line for side in SIDES}}})
    found, names = problems(colour_buttons(group(win, "Table settings")), "Table settings"), set()
    names |= {b.accessibleName() for b in colour_buttons(group(win, "Table settings"))}
    for i, where in enumerate(("a rule", "a colour scale")):
        buttons = colour_buttons(open_rule(win, i))
        assert len(buttons) == (2, 3)[i], f"{where} shows {len(buttons)} colour buttons"
        found += problems(buttons, where)
    click_sample(win, on_text("runs", 1))
    selects(win, ["runs"], "a click on the column runs")
    more(win)
    in_all = colour_buttons(body(win))
    names |= {b.accessibleName() for b in in_all}
    found += problems(in_all, "with More… open")
    assert len(in_all) >= 5 + 2 + 4, f"only {len(in_all)} colour buttons: {sorted(names)}"  # (settings, bar, borders)

    def in_window(window):
        showing(window)
        click_cell(window, 0, 0)
        choose(look_scope(window), "Whole table")
        look_more(window)
        buttons = colour_buttons(window)
        assert len(buttons) >= 2, "the Table look window shows no colour buttons"
        found.extend(problems(buttons, "the Table look window"))
        finish(window, "Cancel")

    in_look_window(win, in_window)
    found = list(dict.fromkeys(found))
    assert not found, f"{len(found)} names are not their colour, as:\n" + "\n".join(found[:20])


@pytest.mark.invariant("TS-18")
def test_the_colours_offered_are_the_ones_agreed_each_by_its_name_and_its_code(win, tmp_path):
    """The list of the header row's fill: the nine plain colours, the soft fills and the dark texts by their names,
    each with its code, no name twice and no colour twice, and Taskloom's own four colours still there."""
    open_flow(win, tmp_path)
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    offered = [(name, code) for name, code, _ in offered_colours(fill)]
    got = dict(offered)
    assert {name: got.get(name) for name in NAMES} == NAMES, offered
    assert OWN <= set(got.values()), f"Taskloom's own colours are not all offered: {offered}"
    assert len(got) == len(offered) == len({code for _, code in offered}), f"a name or a colour is twice: {offered}"


@pytest.mark.invariant("TS-18")
def test_a_flow_saved_with_the_old_red_keeps_its_colour_and_the_list_names_it_light_red(win, tmp_path):
    """A flow whose header and rule were filled with what the list called Red (#ffc7ce): opened, it is unchanged and
    not marked as changed; its email has the same #ffc7ce; the list names that colour Light red, and no longer Red."""
    config = {"header": {"fill": "#ffc7ce"}, "rules": [FILL_RULE]}
    tab = open_flow(win, tmp_path, config)
    path = tmp_path / "report.yaml"
    before = path.read_text(encoding="utf-8")
    assert not tab.doc.dirty, "opening the flow marked it as changed"
    assert config_of(tab) == config, config_of(tab)
    page_html = engine_html(win, path)
    assert page_html.count("#ffc7ce") >= 2, "the email lost the flow's own colour"
    assert path.read_text(encoding="utf-8") == before
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    assert [name for name, code, _ in offered_colours(fill) if code == "#ffc7ce"] == ["Light red"], (
        [(name, code) for name, code, _ in offered_colours(fill)])


@pytest.mark.invariant("TS-18")
def test_a_colour_scales_colours_read_soft_red_soft_yellow_and_soft_green(win, qtbot, tmp_path):
    """Excel's three colours, on the scale's buttons, in its sentence and in the Rules list: Soft red, Soft yellow and
    Soft green; the flow keeps their codes."""
    tab = ran(win, qtbot, tmp_path, DATA, {"rules": [SCALE]})
    box = open_rule(win, 0)
    assert [place(win, label)[0].text() for label in ("Lowest:", "Middle:", "Highest:")] == list(SOFT)
    sentence = "runs: colour scale, " + " → ".join(SOFT)
    assert reads(box) == sentence, reads(box)
    assert rule_items(win)[0].startswith(sentence) or sentence in rule_items(win)[0], rule_items(win)
    assert config_of(tab)["rules"][0]["colours"] == list(SOFT.values())


@pytest.mark.invariant("TS-18")
def test_red_picked_with_the_mouse_from_the_open_list_fills_the_header_red_and_closes_the_list(win, qtbot, tmp_path):
    """The user's own steps: click Fill in "Header row:", click Red in the list that opens. The list closes, the header
    is filled #ff0000 in the flow and in the sample, and one Undo takes it back."""
    tab = ran(win, qtbot, tmp_path, DATA)
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    seen = []

    def pick():
        listed = QApplication.activePopupWidget()
        red = [item for name, _, item in offered_colours(fill) if name == "Red"]
        seen.append(listed is not None and bool(red))
        if seen[0]:
            on = red[0] if isinstance(red[0], QAbstractButton) else listed
            at = on.rect().center() if on is not listed else listed.actionGeometry(red[0]).center()
            QTest.mouseClick(on, Qt.LeftButton, Qt.NoModifier, at)
        while (still := QApplication.activePopupWidget()) is not None and len(seen) < 5:
            seen.append("still open")
            still.close()

    QTimer.singleShot(200, pick)
    QTest.mouseClick(fill, Qt.LeftButton)
    QTest.qWait(400)  # (a list that opens without waiting inside the click)
    settle()
    try:
        assert seen == [True], f"the list opened with Red in it, then closed at the click: {seen}"
        assert (config_of(tab).get("header") or {}).get("fill") == "#ff0000", config_of(tab)
        wait_for(lambda: header_fill(win) == "#ff0000", QUICK, lambda: f"the sample's header is {header_fill(win)}")
        menu(win, "Undo").trigger()
        settle()
        assert "header" not in config_of(tab), config_of(tab)
    finally:
        clean(win)


@pytest.mark.invariant("TS-18")
@pytest.mark.parametrize("key", [Qt.Key_Return, Qt.Key_Space], ids=["enter", "space"])
def test_a_colour_is_picked_with_the_keyboard_alone(win, qtbot, tmp_path, key):
    """The open list and the keys only: down to the first colour, right to the next one, Enter (or the space bar) picks
    it and closes the list; the header is filled orange."""
    tab = ran(win, qtbot, tmp_path, DATA)
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    left_open = []

    def press():
        for pressed in (Qt.Key_Down, Qt.Key_Right, key):
            listed = QApplication.activePopupWidget()
            if listed is not None:  # (as Qt sends a key: to what has the focus in the open list)
                QTest.keyClick(listed.focusWidget() or listed, pressed)
        while (still := QApplication.activePopupWidget()) is not None:
            left_open.append(still)
            still.close()

    QTimer.singleShot(200, press)
    QTest.mouseClick(fill, Qt.LeftButton)
    QTest.qWait(400)
    settle()
    try:
        assert not left_open, "the list stays open once a colour is picked"
        assert config_of(tab).get("header") == {"fill": NAMES["Orange"]}, config_of(tab)
    finally:
        clean(win)


def header_fill(win) -> str:
    return data_table(win).cellAt(0, 0).format().background().color().name()


# --- TS-19: More… of a column, right under the list -------------------------------------------------------------------

def span(win, widget) -> tuple[int, int]:
    """Where the widget is in Properties: its top and its bottom, in px down the form."""
    top = widget.mapTo(body(win), QPoint(0, 0)).y()
    return top, top + widget.height()


def right_under_the_list(win, header: str):
    """More… is open for the column `header`, in the Columns group, under the list, with nothing between them but the
    list's own buttons."""
    settle()
    open_ones = panels(win)
    assert len(open_ones) == 1, f"Properties shows {len(open_ones)} More panels (a widget named {MORE_PANEL!r})"
    title = [plain(t) for t in open_ones[0].findChildren(QLabel) if plain(t).startswith("More for ")]
    assert title == [f"More for {header}"], title
    columns, listed = group(win, "Columns"), columns_view(win)
    top, bottom = span(win, open_ones[0])
    under = span(win, listed)[1]
    assert top >= under, (f"More for {header} opens at {top} px down Properties, above the end of the list of columns "
                          f"at {under} px")
    assert columns.isAncestorOf(open_ones[0]), f"More for {header} is not in the Columns group, by the list"
    between = [w for w in columns.findChildren(QLabel) if visible(w) and plain(w)
               and not open_ones[0].isAncestorOf(w) and not listed.isAncestorOf(w) and under <= span(win, w)[0] < top]
    assert not between, f"between the list and More: {[plain(w) for w in between]}"
    button = [b for b in columns.findChildren(QAbstractButton) if b.accessibleName() == "More for the column"]
    lowest = max([under, *(span(win, b)[1] for b in button if span(win, b)[1] <= top)])
    assert top - lowest <= 24, f"{top - lowest} px of nothing between the list of columns and More for {header}"


@pytest.mark.invariant("TS-19")
@pytest.mark.parametrize("before_a_run", [False, True], ids=["after-a-run", "before-a-run"])
def test_a_columns_more_opens_right_under_the_list_of_columns_for_the_first_the_last_and_the_next_one(
        win, qtbot, tmp_path, before_a_run):
    """More… pressed for the first column, then, with it open, for the last one: its options are each time right under
    the list of columns, not above Table settings, and stay there when one is set; × closes them, and pressed again
    they open there again. The same before the first run, for the columns the flow already names."""
    config = {"columns": {"team": {"header": "Team"}, "hours": {"header": "Hours"}}}
    if before_a_run:
        open_flow(win, tmp_path, config)
    else:
        ran(win, qtbot, tmp_path, DATA, config)
    try:
        more_for(win, "team", "Team")
        right_under_the_list(win, "Team")
        more_for(win, "hours", "Hours")
        right_under_the_list(win, "Hours")
        width = [w for w in panels(win)[0].findChildren(QSpinBox) if visible(w)][0]
        enter(width, width.value() + 5)
        right_under_the_list(win, "Hours")
        click(one(panels(win)[0].findChildren(QAbstractButton), QAbstractButton, "×"))
        assert not panels(win), "× leaves the column's options open"
        more_for(win, "hours", "Hours")
        right_under_the_list(win, "Hours")
    finally:
        clean(win)


# --- TS-21: Space between cells in Table settings and in the sample ---------------------------------------------------

def space_box(win) -> QSpinBox:
    """Table settings' number box "Space between cells"."""
    root = group(win, "Table settings")
    boxes = [b for b in root.findChildren(QSpinBox) if visible(b)]
    found = [b for b in boxes if "space between cells" in b.accessibleName().lower()]
    for label in root.findChildren(QLabel):
        if not found and visible(label) and plain(label).lower().startswith("space between cells"):
            layout = holding(label.parentWidget().layout(), label)
            beside = [layout.itemAt(i).widget() for i in range(layout.count())] if layout is not None else []
            found = [b for b in boxes if b in beside or any(w is not None and w.isAncestorOf(b) for w in beside)]
    assert len(found) == 1, f"Table settings has {len(found)} number boxes 'Space between cells'"
    return found[0]


def apart(win) -> int:
    """How far apart the sample's cells stand (px)."""
    return round(data_table(win).format().cellSpacing())


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("pattern", ["grid", "rows", "outside", "none"])
def test_space_between_cells_is_set_in_table_settings_and_the_sample_shows_it_at_once(win, qtbot, tmp_path, pattern):
    """The box is 0 px to start with, takes 0 to 20 and no more; 8 typed is in the flow, and the sample's cells stand
    8 px apart at once, its second column further to the right; a click on a cell still selects its column; one Undo
    brings the cells together again, and 0 typed leaves no space either."""
    tab = ran(win, qtbot, tmp_path, DATA, {"table": {"borders": pattern}})
    try:
        box = space_box(win)
        assert (box.value(), box.minimum(), box.maximum(), box.suffix().strip()) == (0, 0, 20, "px"), (
            box.value(), box.minimum(), box.maximum(), box.suffix())
        left = text_span(sample(win), data_table(win), 1, 1)[0].left()
        enter(box, 8)
        assert config_of(tab)["table"] == {"borders": pattern, "cell_space": 8}, config_of(tab)
        wait_for(lambda: apart(win) == 8, QUICK, lambda: f"the sample's cells are {apart(win)} px apart, not 8")
        now = text_span(sample(win), data_table(win), 1, 1)[0].left()
        assert now >= left + 14, f"the second column's text was {left} px from the left, and is {now}"
        click_sample(win, on_text("runs", 1))
        selects(win, ["runs"], "a click on a cell of a table whose cells are apart")
        menu(win, "Undo").trigger()
        settle()
        assert config_of(tab)["table"] == {"borders": pattern}, config_of(tab)
        wait_for(lambda: apart(win) == 0, QUICK, lambda: f"after Undo the sample's cells are {apart(win)} px apart")
        enter(space_box(win), 20)
        wait_for(lambda: apart(win) == 20, QUICK, lambda: f"the sample's cells are {apart(win)} px apart, not 20")
        enter(space_box(win), 0)
        wait_for(lambda: apart(win) == 0, QUICK, lambda: f"at 0 the sample's cells are {apart(win)} px apart")
        assert not config_of(tab)["table"].get("cell_space"), config_of(tab)
    finally:
        clean(win)


def lines_met(image, colour: str, along) -> int:
    """How many lines of `colour` the pixels `along` ((x, y), one after the other) cross in the picture."""
    on = [image.pixelColor(x, y).name() == colour for x, y in along]
    return sum(now and not before for before, now in zip([False, *on], on))


@pytest.mark.invariant("TS-21")
@pytest.mark.invariant("TS-5")
@pytest.mark.parametrize("pattern, met", [("grid", (6, 8)), ("rows", (0, 5)), ("outside", (2, 2)), ("none", (0, 0))])
def test_the_sample_draws_the_lines_of_cells_apart_as_the_email_has_them(win, qtbot, tmp_path, pattern, met):
    """Three columns, a header and three rows, 8 px apart, with 2 px magenta lines: going across a row the sample shows
    each cell's own sides with Grid, only the table's with Outside only, none with the other two; going down a column
    each cell's top and bottom, a line under each row (and the header's own above it), the table's two, or none."""
    line = {"width": 2, "style": "solid", "color": "#ff00ff"}
    ran(win, qtbot, tmp_path, DATA, {"table": {"borders": pattern, "cell_space": 8, "border": line}})
    try:
        wait_for(lambda: apart(win) == 8, QUICK, lambda: f"the sample's cells are {apart(win)} px apart, not 8")
        view, table = sample(win), data_table(win)
        image = view.viewport().grab().toImage()
        y = text_span(view, table, 1, 0)[0].bottom() + 2  # (under the text, in the cell's padding)
        x = text_span(view, table, 1, 0)[0].left() - 4  # (beside the text, in the cell's padding)
        across = lines_met(image, line["color"], [(k, y) for k in range(image.width())])
        down = lines_met(image, line["color"], [(x, k) for k in range(image.height())])
        assert (across, down) == met, f"across a row {across} lines, down a column {down}, not {met}"
    finally:
        clean(win)


@pytest.mark.invariant("TS-21")
@pytest.mark.invariant("TS-17")
def test_the_table_look_window_has_the_space_between_cells_beside_the_padding(win):
    """Settings > Table look, a look with 5 px between cells: More… of the whole table shows 5 in "Space between
    cells" beside the padding, and the made-up table stands 5 px apart; 12 set shows at once; a padding set too, then
    OK and Save, keeps both. The header row's More… has no such box: the space is the whole table's."""
    write_look(win.home.root, {"table": {"cell_space": 5}})
    got = {}

    def boxes(window) -> list[QSpinBox]:
        return [b for b in look_more(window).findChildren(QSpinBox) if b.accessibleName() == "Space between cells"]

    def box(window) -> QSpinBox:
        return one(boxes(window), QSpinBox)

    def do(window):
        showing(window)
        click_cell(window, 0, 0)
        choose(look_scope(window), "Whole table")
        got["opened"] = box(window).value(), round(look_table(window).format().cellSpacing())
        enter(box(window), 12)
        got["set"] = box(window).value(), round(look_table(window).format().cellSpacing())
        enter(one([b for b in look_more(window).findChildren(QSpinBox) if b.accessibleName() == "Padding top"],
                  QSpinBox), 9)
        choose(look_scope(window), "Header row")
        got["header"] = boxes(window)
        finish(window, "OK")

    in_look_window(win, do)
    assert got == {"opened": (5, 5), "set": (12, 12), "header": []}, got
    assert set_in(read_look(win.home.root)) == {"table": {"cell_space": 12, "padding_top": 9}}


@pytest.mark.invariant("TS-21")
def test_the_space_of_a_saved_flow_shows_in_its_box_and_in_the_sample(win, qtbot, tmp_path):
    """A flow with `cell_space: 5` opened: the box reads 5; run, the sample's cells stand 5 px apart."""
    config = {"table": {"cell_space": 5}}
    open_flow(win, tmp_path, config)
    assert space_box(win).value() == 5
    ran(win, qtbot, tmp_path, DATA, config)
    assert apart(win) == 5, f"the sample's cells are {apart(win)} px apart, not 5"


# --- TS-20: one line, in the sample -----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-20")
@pytest.mark.invariant("TS-5")
def test_a_one_line_header_wider_than_its_width_is_on_one_line_in_the_sample_too(win, qtbot, tmp_path):
    """A column 40 px wide, kept on one line, headed "Follow-up by the on-call team": the sample shows the header and
    the hyphened text under it each on one line, as the email does, the column as wide as they need; the column that
    may wrap beside it still wraps."""
    code = table_code({"who": ["on-call-week-51", "stand-by"], "note": ["one two three four five", "six"]})
    ran(win, qtbot, tmp_path, code, {"columns": {
        "who": {"header": "Follow-up by the on-call team", "width": 40, "wrap": "one_line"}, "note": {"width": 40}}})
    view, table = sample(win), data_table(win)
    for r in (0, 1):
        first, last = text_span(view, table, r, 0)
        assert abs(first.top() - last.top()) <= 2, f"row {r} of the one-line column takes more than one line"
    first, last = text_span(view, table, 1, 1)
    assert last.top() > first.top() + 5, "the column that may wrap no longer wraps"


# --- TS-23: a padding whose sides differ ------------------------------------------------------------------------------

def padding_reads(win) -> str:
    """The Padding row as it reads: its labels and its number boxes as they show, in order."""
    texts = []
    for w in dict.fromkeys(table_settings(win, "Padding:")):
        if visible(w) and isinstance(w, QLabel):
            texts.append(plain(w))
        elif visible(w) and isinstance(w, QAbstractSpinBox):
            texts.append(w.text())
    return " ".join(texts)


def padding_said(win) -> dict:
    """The number the row gives each side; {"every side": n} when it gives one for all."""
    text = padding_reads(win).lower()
    if EVERY in text:
        return {EVERY: int(re.search(r"\d+", text)[0])}
    found, sides, number = {}, [], None
    words = re.findall(r"top|right|bottom|left|\d+", text)
    for word in words:  # ("top and bottom 5 px" or "5 px top": as the row's first word is, so are the others)
        if words[0].isdigit():
            number = int(word) if word.isdigit() else number
            found.update({} if word.isdigit() else {word: number})
        elif word.isdigit():
            found.update(dict.fromkeys(sides, int(word)))
            sides = []
        else:
            sides.append(word)
    return found


def shows_padding(win, top: int, right: int, bottom: int, left: int):
    text, said_now = padding_reads(win), padding_said(win)
    if top == right == bottom == left:
        assert said_now == {EVERY: top}, f"the four sides are {top} px, and the row reads: {text!r}"
    else:
        assert said_now == dict(zip(SIDES, (top, right, bottom, left))), (
            f"the sides are {top}, {right}, {bottom} and {left} px, and the row reads: {text!r}")
        assert re.search(r"(?i)differ", text), f"the row does not say that the sides differ: {text!r}"


def sides(*px) -> dict:
    return {f"padding_{side}": n for side, n in zip(SIDES, px)}


@pytest.mark.invariant("TS-23")
@pytest.mark.parametrize("table, shown", [
    ({}, (5, 10, 5, 10)), (sides(7, 7, 7, 7), (7, 7, 7, 7)), (sides(6, 10, 6, 10), (6, 10, 6, 10)),
    (sides(1, 2, 3, 4), (1, 2, 3, 4)), ({"padding_left": 20}, (5, 10, 5, 20)), (sides(0, 0, 0, 9), (0, 0, 0, 9))],
    ids=["taskloom's-own", "equal", "left-and-right-the-same", "all-four-different", "one-set", "three-at-0"])
def test_table_settings_shows_one_padding_only_when_the_four_sides_have_it(win, tmp_path, table, shown):
    """Four sides of 7 px: "7 px every side". Otherwise (Taskloom's own padding too, 5 px over and under the text and
    10 beside it) the row says that they differ, with each side's px; it never gives one side's as that of all."""
    open_flow(win, tmp_path, {"table": table} if table else None)
    shows_padding(win, *shown)


@pytest.mark.invariant("TS-23")
@pytest.mark.parametrize("typed", [13, 4, 0], ids=["a-new-number", "the-number-one-side-has", "none"])
def test_a_padding_whose_sides_differ_is_set_again_by_hand_to_one_for_every_side(win, qtbot, tmp_path, typed):
    """Sides of 1, 2, 3 and 4 px; 13 typed in the row (or 4, which the left side has, or 0): the four sides are
    that, in the flow and in what the row reads; one Undo at a time brings 1, 2, 3 and 4 back."""
    config = {"table": sides(1, 2, 3, 4)}
    tab = ran(win, qtbot, tmp_path, DATA, config)
    try:
        for i in range(4):  # (one box for every side, or one for each)
            boxes = [w for w in dict.fromkeys(table_settings(win, "Padding:"))
                     if visible(w) and isinstance(w, QAbstractSpinBox)]
            if i < len(boxes) and config_of(tab)["table"] != sides(*[typed] * 4):
                enter(boxes[i], typed)
        assert config_of(tab)["table"] == sides(*[typed] * 4), config_of(tab)
        shows_padding(win, *[typed] * 4)
        for _ in range(4):
            if config_of(tab) != config:
                menu(win, "Undo").trigger()
                settle()
        assert config_of(tab) == config, config_of(tab)
        shows_padding(win, 1, 2, 3, 4)
    finally:
        clean(win)


@pytest.mark.invariant("TS-23")
@pytest.mark.invariant("TS-22")
def test_a_padding_imported_with_sides_that_differ_shows_each_side(win, monkeypatch, tmp_path):
    """A reference whose cells have `padding: 6px 12px`: after the import the row reads 6 over and under, 12 beside."""
    tab = open_flow(win, tmp_path)
    css = "table { border-collapse: collapse; } th, td { padding: 6px 12px; border: 1px solid #000000; }"
    body_html = "<table><tr><th>Team</th></tr><tr><td>Ingest</td></tr><tr><td>Billing</td></tr></table>"
    Importing(win, monkeypatch, reference(tmp_path, "weekly.html", page(css, body_html))).taken()
    try:
        assert {k: v for k, v in config_of(tab)["table"].items() if k.startswith("padding")} == sides(6, 12, 6, 12)
        shows_padding(win, 6, 12, 6, 12)
    finally:
        clean(win)


@pytest.mark.invariant("TS-23")
@pytest.mark.invariant("TS-17")
def test_a_padding_the_table_look_gives_shows_each_side_too(win, tmp_path):
    """The flow sets no padding and the Table look in Settings sets 9 px on the left only: the row says that the sides
    differ, 9 on the left and Taskloom's own on the others."""
    write_look(win.home.root, {"table": {"padding_left": 9}})
    open_flow(win, tmp_path)
    shows_padding(win, 5, 10, 5, 9)
