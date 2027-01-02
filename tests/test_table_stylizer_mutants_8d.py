"""The Table Stylizer's form where the everyday fixes and Undo in the text fields changed it, as a user sees it (gate 6,
planted bugs of taskloom/editor/stylizer.py that no other test sees): what the file holds in place of the number of
rows (FX-5), that number kept (TS-7), a rule or a colour scale Validate refuses and a rule's values kept (TS-3, TS-16),
and whose the steps of a box are that is shown for one thing after another: More… for each column and for the header
row, and the style bar for each totals cell (UN-1)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QLabel, QLineEdit,  # noqa: E402
                               QSpinBox, QTableView)

from tests.test_field_undo import leave_for_another, redo, replace, shown, steps, undo  # noqa: E402
from tests.test_field_undo_rest import into_it, set_at  # noqa: E402
from tests.test_load_state import TODAY, load_state  # noqa: E402
from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import bar, click_sample, in_more, more, on_text, ran, set_scope  # noqa: E402
from tests.test_table_stylizer_editor import (body, choose, click, config_of, enter, flow, group,  # noqa: E402
                                              lines_shown, more_for, one, open_rule, opened, plain, row, rule_box,
                                              rule_items, run_now, table_code, table_settings, values_row, visible)
from tests.test_table_stylizer_editor_8b import not_sideways  # noqa: E402
from tests.test_table_stylizer_totals import bar_list, in_form  # noqa: E402

TEAMS = table_code({"team": ["a", "b", "c"], "n": [5, 50, 500]})


@pytest.fixture(autouse=True)
def taskloom_home(tmp_path, monkeypatch):
    """The test's own Taskloom folder (the `win` fixture's), for this process and the runs it starts."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))


# --- what the file holds in place of a number of rows -----------------------------------------------------------------

def beside_the_rows(win) -> QLabel:
    return one([w for w in row(group(win, "Rows"), "Rows:") if visible(w) and isinstance(w, QLabel)], QLabel)


@pytest.mark.invariant("FX-5")
def test_what_the_file_has_for_the_first_rows_is_shown_as_written_in_the_room_beside_the_box(win, tmp_path):
    """Typed by hand in the flow file for the first rows: "<b>3</b>" is named beside the box as it is written, not as
    a bold 3. A longer text wraps, so that Properties does not scroll sideways; with Properties made 1100 px wide it
    reads on one line."""
    opened(win, flow(tmp_path / "tag.yaml", TEAMS, {"first_rows": "<b>3</b>"}))
    assert plain(beside_the_rows(win)) == "rows (the file has <b>3</b>: not a number)"
    clean(win)

    opened(win, flow(tmp_path / "long.yaml", TEAMS, {"first_rows": "the first two hundred rows"}))
    said = beside_the_rows(win)
    needs = said.fontMetrics().horizontalAdvance(said.text())
    assert said.width() < needs, f"the test's Properties: the text has {said.width()} px and takes {needs}"
    not_sideways(win.properties, "Properties")
    win.resize(2000, 1000)
    win.resizeDocks([win.inspector], [1100], Qt.Horizontal)
    settle()
    said = beside_the_rows(win)
    room = said.parentWidget().width() - said.x()
    assert room > needs + 20, f"the test's Properties: {room} px beside the box, the text is {needs} px long"
    assert said.width() >= needs, f"the text is wrapped in {said.width()} px; one line takes {needs} px"


@pytest.mark.invariant("TS-7")
def test_only_the_first_picked_again_keeps_the_number_of_first_rows(win, tmp_path):
    """The first 20 rows are shown. You open the list Rows: and pick Only the first, which it says already: still 20, in
    the box and in the flow."""
    tab = opened(win, flow(tmp_path / "flow.yaml", TEAMS, {"first_rows": 20}))
    choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "Only the first")
    assert (config_of(tab), one(row(group(win, "Rows"), "Rows:"), QSpinBox).value()) == ({"first_rows": 20}, 20)
    clean(win)


# --- what the file holds in place of a text ---------------------------------------------------------------------------

def texts_shown(win) -> list[str]:
    """Every text of the form a user reads: its labels, its text boxes and lists, its tables' cells."""
    form = body(win)
    models = [view.model() for view in form.findChildren(QTableView) if visible(view)]
    return [*(plain(w) for w in form.findChildren(QLabel) if visible(w)),
            *(w.displayText() for w in form.findChildren(QLineEdit) if visible(w)),
            *(str(model.index(r, c).data() or "") for model in models for r in range(model.rowCount())
              for c in range(model.columnCount()))]


@pytest.mark.invariant("FX-5")
def test_a_true_written_by_hand_where_the_form_shows_a_text_reads_true_as_in_the_file(
        win, qtbot, monkeypatch, tmp_path):
    """true written by hand in the flow file for the table's font, a column's font, its place, its currency's symbol
    and its own format, a rule's fill, text colour and line, and a totals cell's text: each part of the form shows it
    as the file has it, true, as Validate's red lines do; never as True, which is not in the file. The flow had run
    before, and that run is loaded, so the form knows the table's columns."""
    file, code = tmp_path / "flow.yaml", table_code({"n": [5], "own": [50], "day": [500]})
    tab = opened(win, flow(file, code, {}), select=None)
    run_now(win, qtbot, tab)
    run = tab.runs[-1].run_id
    assert win.close_tab(tab)
    flow(file, code, {
        "table": {"font": True},
        "columns": {"n": {"font": True, "align": True, "number": {"format": "currency", "symbol": True}},
                    "own": {"number": {"format": "custom", "custom": True}},
                    "day": {"number": {"format": "date", "date": "custom", "date_custom": True}}},
        "rules": [{"columns": ["n"], "kind": "above", "a": 1, "fill": True, "color": True, "line": True},
                  {"columns": ["own"], "kind": "above", "a": 1, "bold": True}],
        "totals_rows": [{"n": {"text": True}}]})
    opened(win, file, select=None)
    load_state(win, qtbot, run, TODAY, monkeypatch)
    opened(win, file)
    wrong = "Table: font: true is not a font from the list"
    assert any(wrong in text for text in texts_shown(win)), f"no line has {wrong!r}: {texts_shown(win)}"
    assert one(table_settings(win, "Font:"), QComboBox).currentText() == "true"
    assert rule_items(win)[0].endswith("→ fill true, text true, true")
    assert in_form(win, 1, "n").currentText() == "true"
    assert texts_shown(win).count("true") == 3, texts_shown(win)  # (with the column's place, in the Columns list)
    open_rule(win, 0)
    assert any("(Currency true, 2 decimals, rounded)" in text for text in texts_shown(win)), texts_shown(win)
    seen = texts_shown(win)
    open_rule(win, 1)
    assert any("(Custom true, rounded)" in text for text in texts_shown(win)), texts_shown(win)
    for name in ("n", "own", "day"):
        more_for(win, name, name)
        seen += texts_shown(win)
    as_python = [text for text in seen if "True" in text]
    assert not as_python, f"shown as Python has it: {as_python}"


# --- a rule written by hand -------------------------------------------------------------------------------------------

def lines_to_edit(win, tmp_path, *rules: dict) -> list[tuple[bool, list[str]]]:
    """For each rule on n, in a flow file of its own: whether its editor has Edit SQL to press, and its Check Table
    line."""
    lines = []
    for i, rule in enumerate(rules):
        opened(win, flow(tmp_path / f"rule{i}.yaml", TEAMS, {
            "columns": {"n": {}}, "rules": [{"columns": ["n"], **rule, "fill": "#ffc7ce"}]}))
        open_rule(win, 0)
        edit = one(rule_box(win).findChildren(QAbstractButton), QAbstractButton, "Edit SQL")
        lines.append((edit.isEnabled(), [line for line in lines_shown(rule_box(win)) if line.startswith('"n"')]))
        clean(win)
    return lines


@pytest.mark.invariant("TS-3")
def test_a_rule_above_true_has_no_check_table_line_to_edit(win, tmp_path):
    """A rule typed by hand in the flow file as above true, which Validate refuses: its editor shows no Check Table line
    and no Edit SQL to press; the same rule above 3 has both."""
    lines = lines_to_edit(win, tmp_path, {"kind": "above", "a": True}, {"kind": "above", "a": 3})
    assert lines == [(False, []), (True, ['"n" > 3'])]


@pytest.mark.invariant("TS-3")
def test_a_rule_between_1_and_a_text_has_no_check_table_line_and_an_unknown_setting_is_left_out_of_it(win, tmp_path):
    """Typed by hand in the flow file: a rule between 1 and ten, which Validate refuses, has no Check Table line and no
    Edit SQL to press; one above 3 with a setting no rule has (colour) opens, with its line."""
    lines = lines_to_edit(win, tmp_path, {"kind": "between", "a": 1, "b": "ten"},
                          {"kind": "above", "a": 3, "colour": "#ff0000"})
    assert lines == [(False, []), (True, ['"n" > 3'])]


@pytest.mark.invariant("TS-3")
def test_a_rules_values_not_typed_again_stay_the_texts_the_file_has(win, tmp_path):
    """A rule is one of the codes "007" and "012", texts in the flow file. You add n/a to its values: the flow has
    "007", "012" and n/a, not the numbers 7 and 12."""
    codes = table_code({"code": ["007", "012", "n/a"]})
    tab = opened(win, flow(tmp_path / "flow.yaml", codes, {
        "rules": [{"columns": ["code"], "kind": "is_one_of", "values": ["007", "012"], "bold": True}]}))
    box = one(values_row(open_rule(win, 0)), QLineEdit)
    assert box.text() == "007, 012"
    enter(box, "007, 012, n/a")
    assert config_of(tab)["rules"][0]["values"] == ["007", "012", "n/a"]
    clean(win)


@pytest.mark.invariant("TS-16")
def test_a_colour_scale_with_no_colours_opens_over_the_table_of_the_last_run(win, qtbot, monkeypatch, tmp_path):
    """The flow has run; then a colour scale with no colours is typed by hand in its file, which Validate refuses.
    With that run loaded, a click on the rule opens it with Excel's three colours, and the text of no number beside
    them, as before a run; nothing goes wrong."""
    file = flow(tmp_path / "flow.yaml", TEAMS, {})
    tab = opened(win, file, select=None)
    run_now(win, qtbot, tab)
    run = tab.runs[-1].run_id
    assert win.close_tab(tab)
    flow(file, TEAMS, {"rules": [{"columns": ["n"], "kind": "colour_scale"}]})
    tab = opened(win, file, select=None)
    load_state(win, qtbot, run, TODAY, monkeypatch)
    with qtbot.captureExceptions() as raised:
        opened(win, file)
        open_rule(win, 0)
    assert not raised, raised
    names = {b.accessibleName() for b in rule_box(win).findChildren(QAbstractButton) if visible(b)}
    assert names >= {"Lowest colour", "Middle colour", "Highest colour"}, names


# --- whose steps a box has --------------------------------------------------------------------------------------------

@pytest.mark.invariant("UN-1")
def test_the_tables_border_width_taken_back_leaves_its_style_as_chosen_since(win, tmp_path):
    """Table settings' border width typed over, from 1 to 5, then its style chosen dashed. Undo in the width: 1 again,
    and the border stays dashed; Redo: 5, dashed."""
    tab = opened(win, flow(tmp_path / "flow.yaml", TEAMS, {
        "table": {"border": {"width": 1, "color": "#112233", "style": "solid"}}}))

    def width():
        return one(table_settings(win, "Borders:"), QAbstractSpinBox)

    def line():
        leave_for_another(win.properties, but="")
        now = set_at(tab, ("table", "border"))
        return now["width"], now["style"], now["color"]

    into_it(width)
    replace("5")
    seen = [line()]
    choose(one([w for w in group(win, "Table settings").findChildren(QComboBox)
                if w.findText("dashed") >= 0 and visible(w)], QComboBox), "dashed")
    for press in (undo, redo):
        into_it(width)
        seen.append((steps(press, 1), line()))
    assert seen == [(5, "solid", "#112233"), (["1"], (1, "dashed", "#112233")), (["5"], (5, "dashed", "#112233"))]
    clean(win)


@pytest.mark.invariant("UN-1")
def test_more_keeps_the_steps_of_each_column_and_of_the_header_row_apart(win, qtbot, tmp_path):
    """More… open for the column team, its Size typed 15 and then 16; the same for the header row, 17 and 18. Then
    click the column n: Undo in its Size takes nothing back. Click team again, and then n and the header row in the
    Scope box: Undo in the Size of each goes back to what was typed there before."""
    tab = ran(win, qtbot, tmp_path, TEAMS)

    def size():
        return in_more(win, "Size:", QAbstractSpinBox)

    def type_two(*texts):
        for text in texts:
            into_it(size)
            replace(text)
            leave_for_another(win.properties, but="")

    def taken_back() -> str:
        into_it(size)
        found = steps(undo, 1)
        leave_for_another(win.properties, but="")
        return found[0]

    click_sample(win, on_text("team", 1))
    more(win)
    type_two("15", "16")
    set_scope(win, "The header row")
    type_two("17", "18")
    click_sample(win, on_text("n", 1))
    into_it(size)
    before = shown()
    seen = {"n": taken_back() == before}
    click_sample(win, on_text("team", 1))
    seen["team"] = taken_back()
    click_sample(win, on_text("n", 1))
    set_scope(win, "The header row")
    seen["the header row"] = taken_back()
    assert seen == {"n": True, "team": "15", "the header row": "17"}
    held = config_of(tab)
    assert (held["columns"], held["header"]) == ({"team": {"size": 15}}, {"size": 17}), held
    clean(win)


@pytest.mark.invariant("UN-1")
def test_a_totals_cell_in_the_bar_keeps_its_own_steps_beside_a_second_totals_row(win, qtbot, tmp_path):
    """Two totals rows, a cell of the first clicked in the sample: the number of its Percentile, and then its list,
    typed over twice in the style bar. Undo there sets that cell and leaves the second row's as it is; with the second
    row removed, the next Undo still goes on."""
    second = {"n": {"metric": "percentile", "p": 25}}
    tab = ran(win, qtbot, tmp_path, TEAMS, {"totals_rows": [{"n": {"metric": "percentile", "p": 50}}, second]})

    def number():
        return one(bar(win).findChildren(QAbstractSpinBox), QAbstractSpinBox, "Percentile")

    def the_list():
        return bar_list(win, 1, "n")

    seen = []
    for find, texts in ((number, ("60.00", "70.00")), (the_list, ("Fast", "Slow"))):
        click_sample(win, on_text("n", 4))
        for text in texts:
            into_it(find)
            replace(text)
            leave_for_another(win.properties, but="")
        for _ in range(2):
            into_it(find)
            seen.append(steps(undo, 1)[0])
            leave_for_another(win.properties, but="")
            seen.append(set_at(tab, ("totals_rows",)))
            if len(seen[-1]) == 2:
                click(one(body(win).findChildren(QAbstractButton), QAbstractButton, "Remove the last"))
        click(one(body(win).findChildren(QAbstractButton), QAbstractButton, "Add a totals row"))
    assert seen[:4] == ["60.00", [{"n": {"metric": "percentile", "p": 60}}, second],
                        "50.00", [{"n": {"metric": "percentile", "p": 50}}]]
    assert seen[4] == "Fast" and seen[5][0] == {"n": {"text": "Fast"}} and "n" not in seen[5][1]
    assert seen[6:] == ["Percentile 50", [{"n": {"metric": "percentile", "p": 50}}]]
    clean(win)
