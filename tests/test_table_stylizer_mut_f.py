"""The Table Stylizer's Rules list, a rule's sentence and effect, and the form as it opens and changes (stage 8a's
mutation survivors, group F): what the user sees where mutation testing found the other tests blind.

Expected values come from the promises (docs/promises/table-stylizer.yaml: TS-3 the rules list and its sentence, TS-4
the sample with the settings and rules applied, TS-10 "not in this table", TS-13 values in the column's format), the
guide's "Table Stylizer" section (Taskloom's own number format: 1,234.50; Add rule… on the column selected in
Columns) and the approved mockup (notes/stages/stage-08-mockup: picture 7, a rule's sentence over "→ <its effect>"
with a swatch of its fill beside it; rule_effect's order "whole row", fill, text, bold, italic, line; value_text's
79.995 that never reads 80.00; add_rule's new rule "above"; the style bar under the sample, More… after it).

Driven through the real editor window (the `win` fixture), as the other Table Stylizer editor tests are."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QComboBox, QGroupBox, QLabel  # noqa: E402

from taskloom.blocks.stylizer import TableStylizer  # noqa: E402
from tests.test_docs_help import card_lines, hover  # noqa: E402
from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_stylizer_clicks import bar, click_sample, more, on_text, ran  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, GREEN, NOT_HERE, QUICK, RED, body, button, choose,  # noqa: E402
                                              click, config_of, fills, flow, grid, group, one, open_rule, opened, plain,
                                              row, rule_box, rule_items, rules_list, sample, select_column,
                                              table_code, visible, wait_for)
from tests.test_table_stylizer_mut_b import DARK_RED  # noqa: E402
from tests.test_table_stylizer_mut_e import NOT_RIGHT, shows_sample, under_sample  # noqa: E402

LEARN_MORE = "Learn more ›"


def rule_editors(win) -> list[QGroupBox]:
    return [g for g in body(win).findChildren(QGroupBox) if re.fullmatch(r"Rule \d+ of \d+", g.title()) and visible(g)]


def item_swatch(win, i: int) -> str | None:
    """The colour of the square beside rule i in the Rules list (None: none)."""
    model = rules_list(win).model()
    icon = model.data(model.index(i, 0), Qt.DecorationRole)
    if icon is None or icon.isNull():
        return None
    image = icon.pixmap(14, 14).toImage()
    colour = image.pixelColor(image.width() // 2, image.height() // 2)
    return colour.name() if colour.alpha() == 255 else None


def letters(text: str) -> str:
    return re.sub(r"[^A-Za-z]", "", text)


# --- TS-3, TS-10, TS-13: each rule as the Rules list shows it -----------------------------------------------------

@pytest.mark.invariant("TS-3")
@pytest.mark.invariant("TS-10")
@pytest.mark.invariant("TS-13")
def test_each_rule_reads_in_the_rules_list_as_its_sentence_its_effect_and_a_swatch_of_its_fill(win, tmp_path):
    """Before any run (the Check Table before it knows its columns: check, outcome, rows, details; rows shows 2
    decimals), each rule's item is its sentence, "→ " and its effect, and "not in this table" under it for the
    columns the table lacks; a square of its fill beside it. A rule on two columns names both ("or"); is one of lists
    its values; a number shows in its column's format, or Taskloom's own (1,234.50) where the column has none, and
    with all its decimals where the format shows fewer (79.995, not 80.00); a rule still being set up shows no made-up
    word for its missing column, value or condition; a rule that changes nothing says so in plain words."""
    rules = [
        {"columns": ["outcome", "details"], "kind": "is_one_of", "values": ["Ingest", "Billing"], "fill": RED},
        {"columns": ["rows"], "kind": "above", "a": 5, "fill": GREEN, "color": DARK_RED, "bold": True,
         "italic": True, "line": "underline", "row": True},
        {"columns": ["rows"], "kind": "below", "a": 79.995},
        {"columns": ["check"], "kind": "is_one_of", "values": [1234.5, 2.25], "fill": AMBER},
        {"columns": ["outcome"], "kind": "sql", "sql": "outcome <> 'passed'"},
        {"columns": ["details"], "kind": "sql"},
        {"columns": ["rows"], "kind": "above"},
        {"columns": ["lost", "gone"], "kind": "is_empty", "fill": AMBER},
        {"columns": [], "kind": "is_not_empty"},
    ]
    config = {"columns": {"rows": {"number": {"format": "number", "decimals": 2, "thousands": False}}},
              "rules": rules}
    opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1]}), config, after_checks=True))
    items = [[line.strip() for line in text.split("\n")] for text in rule_items(win)]
    assert len(items) == len(rules), f"the Rules list shows {len(items)} rules: {items}"
    problems = []

    def expect(i: int, what: str, ok: bool):
        if not ok:
            problems.append(f"rule {i + 1} ({what}): the list shows {items[i]}")

    expect(0, "two columns, is one of two texts",
           items[0][:2] == ["outcome or details is one of Ingest, Billing", f"→ fill {RED}"])
    expect(1, "every change, the whole row",
           items[1][:2] == ["rows above 5.00", f"→ whole row fill {GREEN}, text {DARK_RED}, bold, italic, underline"])
    expect(2, "more decimals than the column shows", items[2][0] == "rows below 79.995")
    no_change = items[2][1].removeprefix("→ ") if len(items[2]) > 1 else ""
    expect(2, "a rule that changes nothing: plain lower-case words",
           items[2][1].startswith("→ ") and re.fullmatch(r"[a-z]+( [a-z]+)*", no_change) is not None
           and "fill" not in no_change and "text" not in no_change)
    expect(3, "numbers in Taskloom's own format",
           items[3][:2] == ["check is one of 1,234.50, 2.25", f"→ fill {AMBER}"])
    expect(4, "the condition written by hand", items[4][0].startswith("outcome") and
           items[4][0].endswith("outcome <> 'passed'"))
    expect(5, "no condition yet: nothing after the column", letters(items[5][0]) == "details")
    expect(6, "no value yet: no word or number for it", letters(items[6][0]) == "rowsabove"
           and not re.search(r"\d", items[6][0]))
    expect(7, "two columns the table lacks", items[7][:2] == ["lost or gone is empty", f"→ fill {AMBER}"]
           and len(items[7]) == 3 and re.findall(r"\w+", items[7][2]) == ["lost", "gone", *NOT_HERE.split()])
    expect(8, "no column yet: no word for it", letters(items[8][0]) == "isnotempty")
    for i in (*range(7), 8):
        expect(i, f"its columns are in the table: no {NOT_HERE!r} line", len(items[i]) == 2)
    swatches = [item_swatch(win, i) for i in range(len(rules))]
    want = [r.get("fill") for r in rules]
    if swatches != want:
        problems.append(f"the squares beside the rules show {swatches}, their fills are {want}")
    assert not problems, "\n".join(problems)
    clean(win)


@pytest.mark.invariant("TS-3")
def test_add_rule_adds_an_above_rule_on_the_selected_column_opened_and_remove_works_only_on_an_open_rule(win,
                                                                                                         tmp_path):
    """No rule: Remove is not enabled. Add rule… with rows selected in Columns writes a rule on rows of kind above
    (the mockup's new rule), opens it ("Rule 1 of 1", When it is: Above) and lists it as "rows above …"; Remove is
    enabled and takes it away: the flow is as it was (no setting), no rule is open and Remove is not enabled again."""
    tab = opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1]}), {}, after_checks=True))
    remove = lambda: button(group(win, "Rules"), "Remove")  # noqa: E731 (built again with the form)
    assert not remove().isEnabled(), "with no rule, Remove is enabled"
    select_column(win, "rows")
    click(button(group(win, "Rules"), "Add rule…"))
    assert config_of(tab).get("rules") == [{"columns": ["rows"], "kind": "above"}], \
        f"Add rule… wrote {config_of(tab).get('rules')}"
    editors = rule_editors(win)
    assert [g.title() for g in editors] == ["Rule 1 of 1"], f"open rule editors: {[g.title() for g in editors]}"
    kind = one(row(rule_box(win), "When it is:"), QComboBox).currentText()
    assert kind == "Above", f"the new rule's When it is: shows {kind!r}"
    assert rule_items(win)[0].startswith("rows above"), f"the new rule is listed as {rule_items(win)[0]!r}"
    assert remove().isEnabled(), "with the new rule open, Remove is not enabled"
    click(remove())
    assert config_of(tab) == {}, f"after Add rule… and Remove the flow is not as it was (none set): {config_of(tab)}"
    assert rule_editors(win) == [] and rule_items(win) == [], \
        f"after Remove: rules listed {rule_items(win)}, editors open {[g.title() for g in rule_editors(win)]}"
    assert not remove().isEnabled(), "after Remove, with no rule open, Remove is enabled"
    clean(win)


@pytest.mark.invariant("TS-3")
def test_a_rule_opened_in_one_flows_stylizer_is_not_open_in_another_flows_stylizer(win, tmp_path):
    """Rule 2 of 2 opened in flow a's Stylizer; flow b, opened next, has its own two rules: its Stylizer opens with no
    rule open and Remove not enabled."""
    config = {"rules": [{"columns": ["n"], "kind": "above", "a": 1, "fill": GREEN},
                        {"columns": ["n"], "kind": "below", "a": 0, "fill": RED}]}
    opened(win, flow(tmp_path / "a.yaml", table_code({"n": [1]}), config))
    open_rule(win, 1)
    assert [g.title() for g in rule_editors(win)] == ["Rule 2 of 2"], "flow a: rule 2 did not open"
    opened(win, flow(tmp_path / "b.yaml", table_code({"n": [2]}), config))
    assert rule_editors(win) == [], f"flow b opens with {[g.title() for g in rule_editors(win)]} open"
    assert not button(group(win, "Rules"), "Remove").isEnabled(), "flow b: Remove is enabled with no rule open"
    clean(win)


@pytest.mark.invariant("TS-4")
def test_a_setting_of_another_type_written_by_hand_shows_no_sample_and_says_the_settings_must_be_right(win,
                                                                                                    tmp_path):
    """first_rows: ten (a text where a whole number goes) in the flow file: before a run, as for any setting Validate
    refuses, no sample shows and the line under it says it shows once the settings are right."""
    opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1]}), {"first_rows": "ten"}, after_checks=True))
    wait_for(lambda: not shows_sample(win) and under_sample(win) == NOT_RIGHT, QUICK,
             lambda: f"a sample shown: {shows_sample(win)}; under it: {under_sample(win)!r}")
    clean(win)


# --- TS-4, TS-11: the sample with a column selected, and a change made there -------------------------------------

def top(win, widget) -> int:
    return widget.mapTo(body(win), QPoint(0, 0)).y()


def scrolled_down(win):
    """Properties scrolled 40 px down; its scroll bar."""
    scroll = win.properties.verticalScrollBar()
    assert scroll.maximum() > 40, f"Properties does not scroll (maximum {scroll.maximum()})"
    scroll.setValue(40)
    settle()
    return scroll


@pytest.mark.invariant("TS-4")
@pytest.mark.invariant("TS-11")
def test_a_rule_being_set_up_leaves_the_others_in_the_sample_the_bar_and_more_sit_under_it_and_a_change_keeps_the_place(
        win, qtbot, tmp_path):
    """60 rows of n, 0 to 59, and a rule n above 5 green, run once: n = 10 shows green, and still does after Add
    rule… on n adds a rule with no value yet. n selected by a click in the sample: the style bar is right under the
    sample, More… right under the bar, and "Showing the first 50 rows" under them. Currency chosen in More…, then,
    with Properties scrolled down, typing CHF as its symbol (then Enter) shows CHF in the sample and leaves
    Properties where it was and the Currency box the one typed in, still there."""
    config = {"rules": [{"columns": ["n"], "kind": "above", "a": 5, "fill": GREEN}]}
    tab = ran(win, qtbot, tmp_path, table_code({"n": list(range(60))}), config)
    assert fills(win, "n")[10] == GREEN, f"n = 10 is not green: {fills(win, 'n')[:12]}"
    select_column(win, "n")
    click(button(group(win, "Rules"), "Add rule…"))
    assert len(config_of(tab)["rules"]) == 2, f"Add rule… left rules {config_of(tab)['rules']}"
    wait_for(lambda: fills(win, "n")[10] == GREEN, QUICK,
             lambda: f"with a rule being set up, n = 10 is no longer green: {fills(win, 'n')[:12]}")

    click_sample(win, on_text("n", 1))
    panel = more(win)
    lines = [w for w in body(win).findChildren(QLabel) if visible(w) and plain(w) == "Showing the first 50 rows"]
    assert len(lines) == 1, f"{len(lines)} lines 'Showing the first 50 rows'"
    tops = {"sample": top(win, sample(win)), "style bar": top(win, bar(win)), "More": top(win, panel),
            "Showing the first 50 rows": top(win, lines[0])}
    assert list(tops) == sorted(tops, key=tops.get), f"from the top down: {sorted(tops, key=tops.get)} ({tops})"

    choose(one(row(more(win), "Format:"), QComboBox), "Currency")
    assert config_of(tab)["columns"]["n"]["number"]["format"] == "currency", f"wrote {config_of(tab)['columns']}"
    scroll = scrolled_down(win)
    symbol = one([w for w in row(more(win), "Currency:") if isinstance(w, QComboBox) and w.isEditable()], QComboBox)
    symbol.lineEdit().setFocus()
    symbol.lineEdit().selectAll()
    QTest.keyClicks(symbol.lineEdit(), "CHF")
    QTest.keyClick(symbol.lineEdit(), Qt.Key_Return)
    settle()
    assert config_of(tab)["columns"]["n"]["number"].get("symbol") == "CHF", f"wrote {config_of(tab)['columns']}"
    assert shiboken6.isValid(symbol) and visible(symbol), "the Currency box typed in was replaced as Enter wrote CHF"
    wait_for(lambda: any("CHF" in cells[grid(win)[0].index("n")] for cells in grid(win)[1:]), QUICK,
             lambda: f"the sample's n does not show CHF: {grid(win)[:3]}")
    assert scroll.value() == 40, f"after typing CHF, Properties is scrolled to {scroll.value()}, not 40"
    clean(win)


@pytest.mark.xfail(strict=True, reason="Bug: a change in the form (a column's format, Add rule…) builds Properties "
                   "again during the change (panels.py show_block, from the canvas's block_selected) before "
                   "StylizerEditor.rebuild reads the scroll position it keeps (editor/stylizer.py rebuild): it reads "
                   "0 and Properties jumps to the top")
@pytest.mark.invariant("TS-11")
def test_choosing_a_format_in_more_or_add_rule_leaves_properties_where_it_was_scrolled(win, qtbot, tmp_path):
    """n selected by a click in the sample, More… open, Properties scrolled down: choosing Currency in More… writes
    it and leaves Properties where it was, as typing a symbol does; so does Add rule…"""
    tab = ran(win, qtbot, tmp_path, table_code({"n": list(range(60))}))
    click_sample(win, on_text("n", 1))
    more(win)
    scroll = scrolled_down(win)
    try:
        choose(one(row(more(win), "Format:"), QComboBox), "Currency")
        assert config_of(tab)["columns"]["n"]["number"]["format"] == "currency", f"wrote {config_of(tab)['columns']}"
        assert scroll.value() == 40, f"after choosing Currency, Properties is scrolled to {scroll.value()}, not 40"
        click(button(group(win, "Rules"), "Add rule…"))
        assert len(config_of(tab)["rules"]) == 1, f"Add rule… left rules {config_of(tab).get('rules')}"
        assert scroll.value() == 40, f"after Add rule…, Properties is scrolled to {scroll.value()}, not 40"
    finally:
        clean(win)  # (the expected failure leaves no unsaved changes to ask about)


# --- the Rows group's cards ---------------------------------------------------------------------------------------

def test_each_row_of_the_rows_group_shows_a_card_of_its_label_what_it_is_for_and_learn_more(qtbot, win, tmp_path):
    """Resting the mouse on "Rows:" or "If the table is empty, show:" shows the card Properties' other rows show:
    the label without its colon, what that setting is for, Learn more; nothing else."""
    opened(win, flow(tmp_path / "flow.yaml", table_code({"n": [1]}), {}))
    rows = group(win, "Rows")
    for label, key in (("Rows:", "first_rows"), ("If the table is empty, show:", "empty_text")):
        widget = one(rows.findChildren(QLabel), QLabel, label)
        card = hover(qtbot, win, widget, (label, label.removesuffix(":")), f"the Rows group's {label!r}")
        want = [label.removesuffix(":"), TableStylizer.config[key].help, LEARN_MORE]
        assert card_lines(card) == want, f"{label!r}: the card shows {card_lines(card)}, not {want}"
    clean(win)
