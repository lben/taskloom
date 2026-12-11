"""The Table Stylizer's Properties as the approved mockup draws them (notes/stages/stage-08-mockup/stylizer_mockup.py,
approved on 2026-12-09; its pictures 1, 2, 7 and 9, the first ones also in tests/proofs/approved/table-stylizer): the
four places where the proof on screen (tests/proofs/test_proof_table_stylizer.py) found the real panel unlike them.

(a) TS-4: the line above the sample (the mockup's sample_note): after a run, "Sample: the table from <the block
    before> (<its rows> rows), as its last run gave it (<day> <Mon> <year>, <hh:mm>), laid out 900 px wide as in a
    reading pane: scroll sideways for the rest. Click a cell or a header to style its column (Ctrl or Shift for
    more); right-click for rules."; before the first run, "Sample: <the block before> names its columns before it
    runs, so they are shown; its rows come with the first run. Click a header to style its column.", or "Sample" when
    it does not know them (picture 9a).
(b) TS-3: the open rule's "Column:" row: its columns, then a button "+ column" (tooltip "A rule can look at more than
    one column"). The mockup draws it and does not wire it; TS-3 says a rule styles "the cells of one or more
    columns", so a click on it offers the table's columns in a menu and the one picked joins the rule. And the two
    help lines of the rule editor (picture 7): under "Reads:", for a number column, "In <header>'s number format
    (<format>), and it tests the number as shown, so the colour matches it; on a Percent column of 0 to 1, 0.95 reads
    95 %."; under the Check Table line, "An empty <header> matches only “is empty”: this rule leaves it as it is."
    After Edit SQL (kind Write the condition yourself, picture 7c), under the Condition box: "A line of SQL, as Check
    Table's: the rule styles the cells (or rows) where it is true. Pick another kind to go back to picking."
(c) TS-3: the Rules list's ⋮⋮ handles: each rule's item starts with ⋮⋮ and the line above the list says "Where two
    rules match a cell, the lower one wins: drag ⋮⋮ to change the order." (the mockup's words, less its "(question
    1)"). The offscreen platform the tests run on has no drag and drop (Qt's QDrag returns at once), so the test does
    what a user's drag does up to the drop: it presses on the handle and moves past Qt's drag distance inside the
    item; the list it pressed must still be there (a press that builds Properties again leaves nothing to drag), and
    Qt's own drop on an InternalMove list (the row moved in the list's model) ends it. A drag started on a rule that
    is not open (by its handle or anywhere on its item) is checked so too: the mockup opens a rule on its click, and a
    press that opens it, building Properties again, ends the drag before it starts.
(d) TS-11: the selection's blue outline ends at the table's own edges (pictures 2 and 4), not below it or right of
    it: measured on the pixels as tests/test_table_stylizer_mut_e.py measures it (lines of the outline's own blue at
    least 16 px long, as Linux draws text with coloured edges), against the table's 1 px black grid seen before
    anything is selected.

Driven through the real editor window with the helpers of tests/test_table_stylizer_editor.py, _clicks.py and
_mut_e.py."""

import datetime as dt
import os
from pathlib import Path

import numpy as np
import pytest
import shiboken6
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QModelIndex, QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QDrag, QImage, QPalette  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QComboBox,  # noqa: E402
                               QGroupBox, QLabel, QLineEdit, QMenu)

from tests.test_paths_editor_editing import clean, select_only, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (THREE, as_shown, click_sample, on_text, ran, selects,  # noqa: E402
                                              set_scope)
from tests.test_table_stylizer_editor import (AMBER, BLACK, GREEN, NO_RUN, NUMBER_2, QUICK, SQL_KIND,  # noqa: E402
                                              SUCCESS, body, button, click, config_of, fills, flow, one, open_rule,
                                              opened, plain, row, rule_box, rule_fills, rule_items, rules_list,
                                              sample, table_code, visible, wait_for)
from tests.test_table_stylizer_mut_e import blue_box, outlined, shown  # noqa: E402
from tests.test_table_stylizer_sample import dark, near  # noqa: E402

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
HANDLE = "⋮⋮"
PLUS_COLUMN = "+ column"


# --- (a) the line above the sample ------------------------------------------------------------------------------------

def stats_flow(path: Path, code: str, config: dict | None = None) -> Path:
    """Manual Start -> load_stats (a Python Code block whose output `table` `code` makes) -> stylize."""
    blocks = {"start": {"type": "trigger.manual"},
              "load_stats": {"type": "logic.python", "config": {"inputs": [], "outputs": ["table"], "code": code}},
              "stylize": {"type": "reports.table_stylizer", "config": config or {}}}
    edges = ["start.start -> load_stats.after", "load_stats.table -> stylize.table"]
    path.write_text(yaml.safe_dump({"blocks": blocks, "edges": edges}, sort_keys=False), encoding="utf-8")
    return path


def run_stats(win, qtbot, tab):
    """Run now, as from the toolbar; waits for the run to end and the editor to show load_stats's table."""
    count = len(tab.runs)
    win.run_flow(tab)
    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    qtbot.wait(300)  # (the editor's own follow-up: the history, the canvas)
    made = (tab.block_info.get("load_stats") or {}).get("tables") or {}
    assert "table" in made, f"load_stats made no table: {win.log.text.toPlainText()[-3000:]}"


def lines_above_sample(win, starting: str, under: QLabel | None = None) -> list[str]:
    """The lines Properties shows above the sample (or above `under`) that start with `starting`."""
    below = under if under is not None else sample(win)
    top = below.mapTo(body(win), QPoint(0, 0)).y()
    return [plain(label) for label in body(win).findChildren(QLabel) if visible(label) and plain(label).startswith(
        starting) and label is not below and label.mapTo(body(win), QPoint(0, label.height())).y() <= top]


def minutes(start: dt.datetime, end: dt.datetime) -> list[str]:
    """Each minute from start to end as the mockup writes a run's time: 8 Dec 2026, 07:00."""
    at, said = start.replace(second=0, microsecond=0), []
    while at <= end:
        said.append(f"{at.day} {MONTHS[at.month - 1]} {at.year}, {at:%H:%M}")
        at += dt.timedelta(minutes=1)
    return said


@pytest.mark.invariant("TS-4")
def test_after_a_run_the_line_above_the_sample_names_the_block_before_its_rows_its_run_time_and_how_to_click(
        win, qtbot, tmp_path):
    """load_stats gives 60 rows (the sample shows the first 50): above the sample, picture 1's line names the block the
    table comes from, the table's rows, when its last run gave it, the width it is laid out at, and how to click."""
    code = "table = pl.DataFrame({'team': [f'team {i}' for i in range(60)], 'runs': list(range(60))})\n"
    tab = opened(win, stats_flow(tmp_path / "flow.yaml", code), select=None)
    before = dt.datetime.now()
    run_stats(win, qtbot, tab)
    after = dt.datetime.now()
    select_only(tab, "stylize")

    expected = [f"Sample: the table from load_stats (60 rows), as its last run gave it ({when}), laid out 900 px wide "
                f"as in a reading pane: scroll sideways for the rest. Click a cell or a header to style its column "
                f"(Ctrl or Shift for more); right-click for rules." for when in minutes(before, after)]
    wait_for(lambda: any(line in expected for line in lines_above_sample(win, "Sample")), QUICK,
             lambda: f"above the sample: {lines_above_sample(win, '')}; picture 1's line: {expected[-1]!r}")
    clean(win)


@pytest.mark.invariant("TS-4")
def test_before_the_first_run_the_line_above_the_sample_says_what_it_shows_and_how_to_click(win, tmp_path):
    """The block before knows its columns (a Check Table, checks): above its header row, "Sample: checks names its
    columns before it runs, …"; it does not (a Python Code block): "Sample" above "Run the flow once to see your data
    here" (picture 9a)."""
    opened(win, flow(tmp_path / "checks.yaml", table_code({"n": [1, 2, 3]}), after_checks=True))
    line = ("Sample: checks names its columns before it runs, so they are shown; its rows come with the first run. "
            "Click a header to style its column.")
    assert lines_above_sample(win, "Sample") == [line], \
        f"above the sample: {lines_above_sample(win, '')}; picture 9b's line: {line!r}"

    opened(win, flow(tmp_path / "python.yaml", table_code({"n": [1, 2, 3]})))
    waiting = [label for label in body(win).findChildren(QLabel) if visible(label) and NO_RUN in plain(label)]
    assert waiting, f"Properties does not say {NO_RUN!r}"
    above = lines_above_sample(win, "Sample", under=waiting[0])
    assert above == ["Sample"], f"above {NO_RUN!r}: {lines_above_sample(win, '', under=waiting[0])}, not 'Sample'"
    clean(win)


# --- (b) the rule editor: + column and its two help lines -------------------------------------------------------------

UPTIME = {**SUCCESS, "uptime_pct": [96.5, 99.0, 90.0, None, 97.0, 80.0, 50.0]}
HEADERS = {**NUMBER_2, "uptime_pct": {"header": "Uptime %"}}


def plus_column(win, qtbot, wanted: str) -> list[str]:
    """Click "+ column" in the open rule's Column row, then the menu's item showing `wanted`. What the menu listed."""
    plus = one(row(rule_box(win), "Column:"), QAbstractButton, PLUS_COLUMN)
    assert plus.toolTip() == "A rule can look at more than one column", plus.toolTip()
    listed, done, waited = [], [], []

    def look():  # (a menu can wait for its click inside the click that opens it)
        if done:
            return
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if len(waited) < 250:
                waited.append(1)
                QTimer.singleShot(20, look)
                return
        else:
            actions = [a for a in popup.actions() if a.text()]
            listed.extend(as_shown(a.text()) for a in actions)
            chosen = next((a for a in actions if wanted in as_shown(a.text()) and a.isEnabled()), None)
            if chosen is not None:
                QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(chosen).center())
        done.append(True)
        for widget in QApplication.topLevelWidgets():  # (never leave a menu waiting for a click)
            if isinstance(widget, QMenu) and widget.isVisible():
                widget.close()

    QTimer.singleShot(0, look)
    QTest.mouseClick(plus, Qt.LeftButton)
    qtbot.waitUntil(lambda: bool(done), timeout=20_000)
    settle()
    assert listed, f"a click on {PLUS_COLUMN!r} offered no columns"
    assert any(wanted in text for text in listed), f"{PLUS_COLUMN!r} does not offer {wanted!r}: {listed}"
    return listed


@pytest.mark.invariant("TS-3")
def test_plus_column_adds_a_column_to_the_open_rule_and_the_sample_styles_its_cells_too(win, qtbot, tmp_path):
    """Success % above 95 fills green (99.2 only). In its editor the Column row shows Success % and "+ column"; a
    click on it offers the table's columns, Uptime % among them; picked, the rule looks at both: the flow's rule
    names success_pct and uptime_pct, the Column row shows both, and the sample fills Uptime % above 95 (96.5, 99.0,
    97.0) green too, Success % as before."""
    try:
        rule = {"columns": ["success_pct"], "kind": "above", "a": 95, "fill": GREEN}
        tab = ran(win, qtbot, tmp_path, table_code(UPTIME), {"columns": HEADERS, "rules": [rule]})
        wait_for(lambda: rule_fills(win, "Success %") == [GREEN] + [None] * 6, QUICK,
                 lambda: f"before: Success % {fills(win, 'Success %')}")
        open_rule(win, 0)

        plus_column(win, qtbot, "Uptime %")

        written = config_of(tab)["rules"]
        assert written == [{**rule, "columns": ["success_pct", "uptime_pct"]}], written
        shows = " ".join(plain(w) if isinstance(w, QLabel) else w.text() for w in row(rule_box(win), "Column:")
                         if isinstance(w, (QLabel, QAbstractButton)) and visible(w))  # (its columns, as text or chips)
        assert "Success %" in shows and "Uptime %" in shows, f"the Column row shows {shows!r}"
        wait_for(lambda: rule_fills(win, "Uptime %") == [GREEN, GREEN, None, None, GREEN, None, None]
                 and rule_fills(win, "Success %") == [GREEN] + [None] * 6, QUICK,
                 lambda: f"after: Uptime % {fills(win, 'Uptime %')}, Success % {fills(win, 'Success %')}")
    finally:
        clean(win)


def y_of(box, text: str, starts: bool = False) -> int:
    """Where the rule editor's line showing `text` (or starting with it) begins, down the editor."""
    found = [w for w in box.findChildren(QLabel) if visible(w) and (plain(w).startswith(text) if starts
                                                                    else plain(w) == text)]
    assert len(found) == 1, (f"the rule editor shows {len(found)} lines {text!r}: "
                             f"{[plain(w) for w in box.findChildren(QLabel) if visible(w)]}")
    return found[0].mapTo(box, QPoint(0, 0)).y()


@pytest.mark.invariant("TS-3")
def test_the_rule_editor_says_under_its_sentence_and_its_check_table_line_how_the_rule_reads_numbers_and_empty_cells(
        win, qtbot, tmp_path):
    """Picture 7's rule 3, Success % (Number, 2 decimals) from 80 up to and including 95: under "Reads:" its sentence
    and then the number-format line; under the Check Table line the empty-cell line, before "Then:". A rule on team
    (text): no number-format line, its own empty-cell line."""
    amber = {"columns": ["success_pct"], "kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True, "fill": AMBER}
    billing = {"columns": ["team"], "kind": "equal_to", "a": "Billing", "fill": GREEN}
    ran(win, qtbot, tmp_path, table_code(SUCCESS), {"columns": NUMBER_2, "rules": [amber, billing]})
    number = ("In Success %'s number format (Number, 2 decimals, rounded), and it tests the number as shown, so the "
              "colour matches it; on a Percent column of 0 to 1, 0.95 reads 95 %.")
    empty = "An empty Success % matches only “is empty”: this rule leaves it as it is."

    box = open_rule(win, 0)
    said = [plain(w) for w in box.findChildren(QLabel) if visible(w)]
    assert number in said and empty in said, f"the rule editor's lines: {said}"
    order = [y_of(box, "Success % from 80.00 up to and including 95.00"), y_of(box, number),
             y_of(box, "Check Table line:"), y_of(box, '"success_pct" >= 80', starts=True), y_of(box, empty),
             y_of(box, "Then:")]
    assert order == sorted(order) and len(set(order)) == len(order), \
        f"sentence, number line, Check Table line:, the line, empty line, Then: are at {order}, not one under another"

    box = open_rule(win, 1)
    said = [plain(w) for w in box.findChildren(QLabel) if visible(w)]
    assert "An empty team matches only “is empty”: this rule leaves it as it is." in said, said
    assert not any("number format" in line for line in said), f"a text column's rule speaks of a number format: {said}"
    clean(win)


SQL_NOTE = ("A line of SQL, as Check Table's: the rule styles the cells (or rows) where it is true. Pick another kind "
            "to go back to picking.")


@pytest.mark.invariant("TS-3")
def test_after_edit_sql_a_note_under_the_condition_says_what_the_line_does_and_how_to_go_back_to_picking(
        win, qtbot, tmp_path):
    """Picture 7c: a picked rule (from 80 up to and including 95) shows no such note; after Edit SQL its kind is Write
    the condition yourself and, under the Condition box, before "Then:", the note reads as the mockup's."""
    rule = {"columns": ["success_pct"], "kind": "between", "a": 80, "a_in": True, "b": 95, "b_in": True, "fill": AMBER}
    try:
        ran(win, qtbot, tmp_path, table_code(SUCCESS), {"columns": NUMBER_2, "rules": [rule]})
        box = open_rule(win, 0)
        said = [plain(w) for w in box.findChildren(QLabel) if visible(w)]
        assert SQL_NOTE not in said, f"a picked rule shows the SQL note: {said}"

        click(button(box, "Edit SQL"))

        box = rule_box(win)
        assert one(row(box, "When it is:"), QComboBox).currentText() == SQL_KIND
        said = [plain(w) for w in box.findChildren(QLabel) if visible(w)]
        assert SQL_NOTE in said, f"after Edit SQL the rule editor's lines are {said}; picture 7c's note: {SQL_NOTE!r}"
        condition = one(row(box, "Condition:"), QLineEdit).mapTo(box, QPoint(0, 0)).y()
        order = [condition, y_of(box, SQL_NOTE), y_of(box, "Then:")]
        assert order == sorted(order) and len(set(order)) == 3, \
            f"the Condition box, the note and Then: are at {order}, not one under another"
    finally:
        clean(win)


# --- (c) the Rules list's ⋮⋮ handles ----------------------------------------------------------------------------------

def handle_at(view, r: int) -> QPoint:
    """The middle of rule r's ⋮⋮ on screen: its item's text starts with it, so it is the first ink (pixels near the
    list's text colour, not the light swatch of the rule's fill) from the left in the item."""
    index = view.model().index(r, 0)
    text = str(index.data(Qt.DisplayRole) or "")
    assert text.startswith(HANDLE), f"rule {r + 1}'s item has no {HANDLE} to drag it by: {text!r}"
    image = view.viewport().grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
    w, h, ratio = image.width(), image.height(), image.devicePixelRatio() or 1
    pixels = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes()).reshape(h, image.bytesPerLine())
    pixels = pixels[:, :w * 3].reshape(h, w, 3)
    rect = view.visualRect(index)
    top, left = round(rect.top() * ratio), round(rect.left() * ratio)
    selected = view.selectionModel().isSelected(index)
    ink = view.palette().color(QPalette.HighlightedText if selected else QPalette.Text)
    part = pixels[top:round((rect.bottom() + 1) * ratio), left:round((rect.right() + 1) * ratio)]
    ys, xs = np.nonzero(near(part, (ink.red(), ink.green(), ink.blue()), 90))
    assert len(xs), f"rule {r + 1}'s item shows no text"
    first = xs.min()
    at = ys[xs <= first + 2 * ratio]  # (the first ⋮'s dots)
    return QPoint(round((left + first) / ratio) + 1, round((top + at.mean()) / ratio))


def same(a, b) -> bool:
    return shiboken6.isValid(a) and shiboken6.isValid(b) and \
        shiboken6.getCppPointer(a)[0] == shiboken6.getCppPointer(b)[0]


def drag_from(win, at: int, to: int, start: QPoint):
    """Press at `start` on rule `at`'s item and move along past Qt's drag distance, inside the item, as a drag starts
    (offscreen, Qt's drag returns at once; a cancel after 5 s ends one that waits, elsewhere). The list pressed must
    still be the one shown, unchanged: a drag goes on in it. Then Qt's drop on an InternalMove list, made on that list:
    the row moved to place `to` in its model; and the button let go, as the drop is (on the list shown by then)."""
    view = rules_list(win)
    assert view.dragDropMode() == QAbstractItemView.InternalMove, "the rules cannot be dragged into order"
    items = rule_items(win)
    end = start + QPoint(QApplication.startDragDistance() + 3, 0)
    assert view.indexAt(end).row() == at, "the test's drag start leaves the item"
    guard = QTimer(singleShot=True, interval=5000)
    guard.timeout.connect(QDrag.cancel)
    guard.start()
    try:
        QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, start)
        for point in (start + QPoint(3, 0), end):  # (the first makes it a drag, the second starts it)
            if shiboken6.isValid(view):
                QTest.mouseMove(view.viewport(), point)
        settle()
        pressed = same(view, rules_list(win)) and rule_items(win) == items
        if pressed:
            assert view.model().moveRow(QModelIndex(), at, QModelIndex(), to if to < at else to + 1)
            settle()
    finally:
        guard.stop()
        QTest.mouseRelease(rules_list(win).viewport(), Qt.LeftButton, Qt.NoModifier, end)
        settle()
    assert pressed, f"a press on rule {at + 1} and the drag's start built Properties again or changed the rules " \
                    f"({rule_items(win)}): the list pressed is gone, so the rule cannot be dragged"


def press_handle_and_drag(win, at: int, to: int):
    """Drag rule `at` by its ⋮⋮ to place `to`, as drag_from()."""
    drag_from(win, at, to, handle_at(rules_list(win), at))


@pytest.mark.invariant("TS-3")
def test_a_rule_dragged_by_its_handle_moves_and_the_lower_rule_then_wins_in_the_sample(win, qtbot, tmp_path):
    """Above 90 green, then above 50 amber: the lower wins, so every value from 50 is amber. Each item starts with
    ⋮⋮ and the line above the list says to drag it. The amber rule, not open, dragged by its ⋮⋮ to the top: the
    flow's rules are amber then green, and green, now the lower, wins on 99.2 and the two 95.00s."""
    try:
        green = {"columns": ["success_pct"], "kind": "above", "a": 90, "fill": GREEN}
        amber = {"columns": ["success_pct"], "kind": "above", "a": 50, "fill": AMBER}
        tab = ran(win, qtbot, tmp_path, table_code(SUCCESS), {"columns": NUMBER_2, "rules": [green, amber]})
        wait_for(lambda: rule_fills(win, "Success %") == [AMBER] * 6 + [None], QUICK,
                 lambda: f"before the drag: {fills(win, 'Success %')}")
        note = "Where two rules match a cell, the lower one wins: drag ⋮⋮ to change the order."
        lines = [plain(label) for label in rules_list(win).parentWidget().findChildren(QLabel) if visible(label)]
        assert note in lines, f"the Rules list's line is not picture 7's {note!r}: {lines}"
        items = rule_items(win)
        assert [item.startswith(HANDLE) for item in items] == [True, True], f"the rules' items: {items}"

        press_handle_and_drag(win, 1, 0)

        assert config_of(tab)["rules"] == [amber, green], config_of(tab)["rules"]
        assert "above 50" in rule_items(win)[0] and "above 90" in rule_items(win)[1], rule_items(win)
        wait_for(lambda: rule_fills(win, "Success %") == [GREEN] * 3 + [AMBER] * 3 + [None], QUICK,
                 lambda: f"after the drag: {fills(win, 'Success %')}")
    finally:
        clean(win)


@pytest.mark.invariant("TS-3")
def test_a_drag_started_on_a_rule_that_is_not_open_goes_on_and_moves_it(win, qtbot, tmp_path):
    """A user drags a rule they have not opened: the press on it must not build Properties again (its Rules list, the
    one the drag goes on in, would be gone). Above 90 green, above 50 amber, no rule open; the amber rule pressed and
    dragged to the top: the flow's rules are amber then green, and green, now the lower, wins on 99.2 and the 95.00s."""
    try:
        green = {"columns": ["success_pct"], "kind": "above", "a": 90, "fill": GREEN}
        amber = {"columns": ["success_pct"], "kind": "above", "a": 50, "fill": AMBER}
        tab = ran(win, qtbot, tmp_path, table_code(SUCCESS), {"columns": NUMBER_2, "rules": [green, amber]})
        wait_for(lambda: rule_fills(win, "Success %") == [AMBER] * 6 + [None], QUICK,
                 lambda: f"before the drag: {fills(win, 'Success %')}")
        shown_now = [g.title() for g in body(win).findChildren(QGroupBox) if visible(g)]
        assert not any(t.startswith("Rule ") for t in shown_now), f"a rule is open before the drag: {shown_now}"
        view = rules_list(win)
        item = view.visualRect(view.model().index(1, 0))

        drag_from(win, 1, 0, QPoint(item.center().x(), item.top() + 8))

        assert config_of(tab)["rules"] == [amber, green], config_of(tab)["rules"]
        wait_for(lambda: rule_fills(win, "Success %") == [GREEN] * 3 + [AMBER] * 3 + [None], QUICK,
                 lambda: f"after the drag: {fills(win, 'Success %')}")
    finally:
        clean(win)


# --- (d) the outline at the table's own edges -------------------------------------------------------------------------

GRID = {"table": {"padding_top": 15, "padding_bottom": 15, "padding_left": 15, "padding_right": 15, "borders": "grid",
                  "border": {"width": 1, "style": "solid", "color": BLACK}}}
NEAR = 3  # px: the outline's 2 px line drawn on the table's 1 px edge


def grid_box(win) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) of the table's black grid in the sample's view: its dark lines, longer than any
    letter's stroke (40 px)."""
    image, ratio = shown(win)
    mask = dark(image)
    lines = np.zeros_like(mask)
    for flags, out in ((mask, lines), (mask.T, lines.T)):
        for i, along in enumerate(flags):
            edges = np.diff(np.concatenate(([0], along.astype(np.int8), [0])))
            for a, b in zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]):
                if b - a >= 40:
                    out[i, a:b] = True
    ys, xs = np.nonzero(lines)
    assert len(xs), "the sample shows no grid lines"
    return float(xs.min()) / ratio, float(ys.min()) / ratio, float(xs.max()) / ratio, float(ys.max()) / ratio


@pytest.mark.invariant("TS-11")
def test_the_outline_ends_at_the_tables_own_edges_not_below_or_right_of_it(win, qtbot, tmp_path):
    """Padding 15 and a 1 px black grid (the user's example): region selected, its outline runs from the table's top
    to its bottom edge; The whole table outlined, the outline is the table's own box (pictures 2 and 4), each side
    within 3 px of the grid's."""
    ran(win, qtbot, tmp_path, table_code(THREE), GRID)
    view = sample(win)
    assert view.verticalScrollBar().maximum() == 0 and view.horizontalScrollBar().value() == 0, "the test's data"
    table = grid_box(win)
    top, bottom = table[1], table[3]
    assert blue_box(win) is None, "the sample shows blue before anything is selected"

    click_sample(win, on_text("region", 1))
    selects(win, ["region"], "a click on region")
    _, high, _, low = outlined(win, "region selected")
    assert abs(high - top) <= NEAR and abs(low - bottom) <= NEAR, \
        f"region's outline runs from {high} to {low}; the table from {top} to {bottom}"

    set_scope(win, "The whole table")
    wait_for(lambda: blue_box(win) is not None and blue_box(win)[1] <= top + NEAR, QUICK,
             lambda: f"the whole table's outline is {blue_box(win)}")
    box = blue_box(win)
    assert all(abs(a - b) <= NEAR for a, b in zip(box, table)), \
        f"the whole table's outline (left, top, right, bottom) is {box}; the table is {table}"
    clean(win)
