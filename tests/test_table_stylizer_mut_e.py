"""The Table Stylizer's Columns list, Rows group, sample and clicks on it, as a user sees and uses them (stage 8a,
gate 6, mutation survivors group E): TS-14 and TS-10 (the Columns list: its columns, each column's Show, Wrap and
Width, its help line, ▲ and ▼ to either end and no further, a value set back to the data's own leaving the flow),
TS-7 (the Rows group: All rows / Only the first N rows, the empty table's text, each change written to the flow),
TS-4 (the sample before a run, with settings Validate refuses, with its table gone, after a run that made none, the
Columns list following a re-run), TS-11 (the blue outline of what is selected, also scrolled; clicks, Ctrl, Shift,
double-click and the right-click menu) and TS-3 (a dragged rule stays open).

Driven through the real editor window as tests/test_table_stylizer_editor.py and _clicks.py drive it, with their
helpers. The texts are the approved mockup's (notes/stages/stage-08-mockup: picture 14 for the Columns list and its
help line, picture 1 for the Rows group: "Rows:" All rows / Only the first, 500 rows when none is set, "If the table is
empty, show:" "shown under the header"; pictures 2 to 4 for the blue outline around the column, the header row and the
whole table), the promises' and the guide's."""

import os
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSlider, QCheckBox, QComboBox,  # noqa: E402
                               QLabel, QLineEdit, QSpinBox, QTextEdit)

from taskloom.blocks.stylizer import TableStylizer  # noqa: E402
from tests.test_paths_editor_editing import clean, select_only, settle  # noqa: E402
from tests.test_table_stylizer_clicks import (THREE, bar, click_sample, in_bar, on_text, ran, right_click,  # noqa: E402
                                              right_of_table, runs_code, scope_box, selects, selection_of, set_scope,
                                              text_span)
from tests.test_table_stylizer_sample import near, runs  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, GREEN, NO_RUN, QUICK, SAMPLE, button, cell_texts,  # noqa: E402
                                              body, choose, click, column_row, columns_view, config_of, data_table,
                                              drag_rule, enter, flow, group, headers, more_for, one, open_rule, opened,
                                              pick_colour, plain, row, rule_box, run_now, said, sample, select_column,
                                              set_header_text, table_code, table_settings, ticked, visible, wait_for)

COLUMNS = ["Show", "Column", "Header text", "Align", "Format", "Wrap", "Width"]  # picture 14
HELP = ("Columns are found by the data's name (Column); the table shows Header text (double-click to type it). Untick "
        "Show to leave a column out: its rules still see it.")  # picture 14
NOT_RIGHT = "The sample shows once the settings above are right"
CANNOT = "Cannot show the sample: "
OUTLINE = (0x2f, 0x6f, 0xde)  # the blue of the selection's outline (pictures 2 to 4)
LINE = 16  # px: the outline's sides are this long at least (a header row's height), a letter's strokes shorter


# --- what the sample shows --------------------------------------------------------------------------------------------

def samples(win) -> list[QTextEdit]:
    """The sample, shown or not."""
    return [w for w in win.properties.widget().findChildren(QTextEdit) if w.accessibleName() == SAMPLE]


def shows_sample(win) -> bool:
    return any(visible(w) for w in samples(win))


def under_sample(win) -> str:
    """The line Properties shows under the sample, the style bar and More… (empty: none shown)."""
    found = samples(win)
    assert len(found) == 1, f"Properties has {len(found)} samples"
    layout = found[0].parentWidget().layout()
    under = [layout.itemAt(i).widget() for i in range(layout.indexOf(found[0]) + 1, layout.count())]
    labels = [w for w in under if isinstance(w, QLabel)]
    assert labels, f"no line of text under the sample: {[type(w).__name__ for w in under]}"
    return plain(labels[0]) if visible(labels[0]) else ""


def shown(win) -> tuple[np.ndarray, float]:
    """The sample's view as it shows now (height x width x RGB), and its pixels per px."""
    image = sample(win).viewport().grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes()).reshape(h, image.bytesPerLine())
    return rows[:, :w * 3].reshape(h, w, 3).copy(), image.devicePixelRatio() or 1  # (the image's own pixels go with it)


def in_lines(mask: np.ndarray) -> np.ndarray:
    """The pixels of `mask` in a run of LINE or more across or down: lines, as the outline's sides are."""
    lines = np.zeros_like(mask)
    for flags, out in ((mask, lines), (mask.T, lines.T)):
        for i, along in enumerate(flags):
            for start, length in runs(along):
                if length >= LINE:
                    out[i, start:start + length] = True
    return lines


def blue_box(win) -> tuple[float, float, float, float] | None:
    """(left, top, right, bottom) of the outline's blue lines in the sample's view (None: none shown). Only lines of
    its blue: where a font is drawn with coloured edges (Linux), a letter's strokes have bluish pixels beside them,
    single or a few in a row, which no one sees as an outline."""
    image, ratio = shown(win)
    ys, xs = np.nonzero(in_lines(near(image, OUTLINE)))
    if not len(xs):
        return None
    return float(xs.min()) / ratio, float(ys.min()) / ratio, float(xs.max()) / ratio, float(ys.max()) / ratio


def evidence(win) -> str:
    """(for the Linux run only) what the earlier measure, any pixel within 40 of the outline's blue, found."""
    image, ratio = shown(win)
    loose = np.abs(image.astype(np.int16) - np.array(OUTLINE, np.int16)).max(axis=2) <= 40
    ys, xs = np.nonzero(loose)
    box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(xs) else None
    longest = [max((n for along in m for _, n in runs(along)), default=0) for m in (loose, loose.T)]
    colours = Counter(map(tuple, image[loose].tolist())).most_common(8)
    font = sample(win).document().defaultFont()
    return (f"[{QGuiApplication.platformName()}, {font.family()} {font.pointSizeF()} pt, ratio {ratio}] within 40 of "
            f"the outline's blue: {int(loose.sum())} px in {box}, longest run across {longest[0]}, down {longest[1]}, "
            f"colours {colours}; within 8: {int(near(image, OUTLINE).sum())} px; in lines: {blue_box(win)}")


def spans(win, c: int, rows) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the texts of column c (0: the first shown) in `rows` of the sample's table."""
    view, table = sample(win), data_table(win)
    found = [text_span(view, table, r, c) for r in rows]
    return (min(f.left() for f, _ in found), min(f.top() for f, _ in found), max(last.right() for _, last in found),
            max(last.bottom() for _, last in found))


def outlined(win, what: str):
    """Wait until the sample shows a blue outline; its box."""
    wait_for(lambda: blue_box(win) is not None, QUICK, f"{what}: the sample shows no blue outline")
    return blue_box(win)


# --- the Columns list -------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-14")
def test_the_columns_list_shows_each_columns_show_wrap_width_and_its_help_line_and_types_only_header_texts(
        win, qtbot, tmp_path):
    """team with the header text Team, region hidden on one line 120 px wide, status as Taskloom has it: the list's
    columns are Show, Column, Header text, Align, Format, Wrap, Width; each row names its column as the data does
    (none "not in this table"), team and status ticked and region not, Team / region / status as header texts, Wrap
    "wrap" / "one line" / "wrap", Width "auto" / "120 px" / "auto"; every row shows without scrolling; the help line
    under it says how Column, Header text and Show work; ▲, ▼ and More… sit together at the left. A double-click
    on a Column cell types nothing; on a Header text cell it does."""
    config = {"columns": {"team": {"header": "Team"}, "region": {"show": False, "wrap": "one_line", "width": 120}}}
    ran(win, qtbot, tmp_path, table_code(THREE), config)
    view = columns_view(win)

    assert headers(view) == COLUMNS, headers(view)
    rows = {name: cell_texts(view, column_row(view, name)) for name in ("team", "region", "status")}
    picked = {name: [texts[i] for i in (1, 2, 5, 6)] for name, texts in rows.items()}
    assert picked == {"team": ["team", "Team", "wrap", "auto"], "region": ["region", "region", "one line", "120 px"],
                      "status": ["status", "status", "wrap", "auto"]}, picked
    assert [ticked(win, n) for n in ("team", "region", "status")] == [True, False, True]
    assert view.verticalScrollBar().maximum() == 0, "the Columns list does not show every row: it scrolls"
    lines = [plain(w) for w in group(win, "Columns").findChildren(QLabel) if visible(w)]
    assert any(HELP in line for line in lines), f"the Columns list's help line is not picture 14's: {lines}"
    box, more = group(win, "Columns"), button(group(win, "Columns"), "More…")
    gap = box.width() - more.mapTo(box, more.rect().topRight()).x()
    assert gap > more.width(), f"▲, ▼ and More… are not together at the left (picture 14): {gap} px right of them"

    for column, types in (("Column", False), ("Header text", True)):
        view = columns_view(win)
        index = view.model().index(column_row(view, "status"), headers(view).index(column))
        QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
        QTest.mouseDClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
        settle()
        editing = view.state() == QAbstractItemView.EditingState
        assert editing == types, f"a double-click on status' {column} {'does not let' if types else 'lets'} you type"
        if editing:
            QTest.keyClick(view.focusWidget() or view, Qt.Key_Escape)
            settle()
    clean(win)


@pytest.mark.invariant("TS-14")
def test_the_columns_list_moves_a_column_to_either_end_and_no_further_and_unset_values_leave_the_flow(
        win, qtbot, tmp_path):
    """status selected: ▲ moves it before region and keeps it selected, ▲ again makes it first, ▲ once more changes
    nothing; region, last, ▼ changes nothing. region's Show ticked again: the flow keeps its width only. team's header
    text typed as the data's name, or emptied, leaves the flow (Taskloom shows the name). The Stripes tick ticked
    again leaves the flow's stripes fill."""
    config = {"columns": {"team": {"header": "Team"}, "region": {"show": False, "width": 120}},
              "stripes": {"fill": "none"}}
    tab = ran(win, qtbot, tmp_path, table_code(THREE), config)

    def order() -> list[str]:
        view = columns_view(win)
        at = headers(view).index("Column")
        return [cell_texts(view, r)[at] for r in range(view.model().rowCount())]

    select_column(win, "status")
    click(button(group(win, "Columns"), "▲"))
    assert order() == ["team", "status", "region"], order()
    view = columns_view(win)
    assert view.currentIndex().row() == column_row(view, "status"), "the moved column is no longer selected"
    click(button(group(win, "Columns"), "▲"))
    assert order() == ["status", "team", "region"] and config_of(tab)["order"][0] == "status", config_of(tab)
    before = config_of(tab)
    click(button(group(win, "Columns"), "▲"))
    assert order() == ["status", "team", "region"] and config_of(tab) == before, config_of(tab)
    select_column(win, "region")
    click(button(group(win, "Columns"), "▼"))
    assert order() == ["status", "team", "region"] and config_of(tab) == before, config_of(tab)

    view = columns_view(win)
    index = view.model().index(column_row(view, "region"), headers(view).index("Show"))
    assert view.model().setData(index, Qt.Checked, Qt.CheckStateRole)
    settle()
    assert ticked(win, "region") and config_of(tab)["columns"]["region"] == {"width": 120}, config_of(tab)
    set_header_text(win, "team", "team")
    assert "header" not in config_of(tab)["columns"].get("team", {}), config_of(tab)
    set_header_text(win, "team", "Team")
    set_header_text(win, "team", "")
    assert "header" not in config_of(tab)["columns"].get("team", {}), config_of(tab)
    assert cell_texts(columns_view(win), column_row(columns_view(win), "team"))[2] == "team"

    click(one(table_settings(win, "Rows:"), QCheckBox, "Stripes"))
    assert "fill" not in config_of(tab).get("stripes", {}), config_of(tab)
    clean(win)


# --- the Rows group ---------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-7")
def test_the_rows_group_shows_the_flows_rows_and_empty_text_and_writes_each_change(win, qtbot, tmp_path):
    """first_rows 3 and the empty table's text "nothing today": Rows: offers All rows and Only the first, showing Only
    the first, 3 rows (no unit but "rows" after it), from 1 as Validate takes; If the table is empty, show: "nothing
    today", "shown under the header"; resting on each row's label tells what its setting is for. All rows: the flow has
    no first_rows and the count, 500, cannot be changed; Only the first again writes 500. The empty text typed as
    Taskloom's own ("no rows") or emptied leaves the flow."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE), {"first_rows": 3, "empty_text": "nothing today"})
    rows = group(win, "Rows")

    def parts():
        found = row(group(win, "Rows"), "Rows:")
        return one(found, QComboBox), one(found, QSpinBox), [plain(w) for w in found if isinstance(w, QLabel)]

    choice, count, words = parts()
    assert [choice.itemText(i) for i in range(choice.count())] == ["All rows", "Only the first"]
    assert (choice.currentText(), count.text(), count.isEnabled(), words) == ("Only the first", "3", True, ["rows"]), \
        (choice.currentText(), count.text(), count.isEnabled(), words)
    assert count.minimum() == TableStylizer.config["first_rows"].minimum == 1, count.minimum()
    found = row(rows, "If the table is empty, show:")
    assert one(found, QLineEdit).text() == "nothing today"
    assert [plain(w) for w in found if isinstance(w, QLabel)] == ["shown under the header"], found
    cards = {plain(w): w.toolTip() for w in rows.findChildren(QLabel)
             if plain(w) in ("Rows:", "If the table is empty, show:")}
    assert cards == {"Rows:": TableStylizer.config["first_rows"].help,
                     "If the table is empty, show:": TableStylizer.config["empty_text"].help}, cards

    choose(parts()[0], "All rows")
    choice, count, _ = parts()
    assert "first_rows" not in config_of(tab) and (choice.currentText(), count.value(), count.isEnabled()) == (
        "All rows", 500, False), (config_of(tab), choice.currentText(), count.value(), count.isEnabled())
    choose(parts()[0], "Only the first")
    assert config_of(tab)["first_rows"] == 500 and parts()[1].isEnabled(), config_of(tab)

    for typed in ("no rows", ""):
        enter(one(row(group(win, "Rows"), "If the table is empty, show:"), QLineEdit), "nothing today")
        assert config_of(tab)["empty_text"] == "nothing today"
        enter(one(row(group(win, "Rows"), "If the table is empty, show:"), QLineEdit), typed)
        assert "empty_text" not in config_of(tab), f"typed {typed!r}: {config_of(tab)}"
    clean(win)


# --- the sample: before a run, refused, gone, failed, a re-run --------------------------------------------------------

@pytest.mark.invariant("TS-4")
def test_before_the_first_run_the_sample_shows_only_the_header_row_or_says_why_it_cannot(win, tmp_path):
    """Before any run: the block before not knowing its columns, no sample, only "Run the flow once to see your data
    here"; knowing them (a Check Table's results), the sample shows the header row and nothing more, and a click on a
    header outlines its column's header; the stripes' look (the body) outlines no header; with Only the first 0 rows,
    which Validate refuses, no sample, "The sample shows once the settings above are right"."""
    opened(win, flow(tmp_path / "unknown.yaml", table_code({"n": [1]})))
    assert not shows_sample(win) and under_sample(win) == NO_RUN, (shows_sample(win), under_sample(win))

    opened(win, flow(tmp_path / "known.yaml", table_code({"n": [1]}), after_checks=True))
    assert sample(win).toPlainText().split() == ["check", "outcome", "rows", "details"], sample(win).toPlainText()
    seen = ["header only, nothing selected: " + evidence(win)]
    click_sample(win, on_text("outcome", 0))
    selects(win, ["outcome"], "a click on outcome's header")
    left, top, right, bottom = outlined(win, "outcome selected before a run")
    text = spans(win, 1, [0])
    previous, following = spans(win, 0, [0]), spans(win, 2, [0])
    seen.append(f"outcome selected (its header {text}, between {previous[2]} and {following[0]}): " + evidence(win))
    assert previous[2] < left <= text[0] and text[2] <= right < following[0] and top <= text[1] and bottom >= text[3], \
        f"the outline {left, top, right, bottom} is not around outcome's header {text}; {seen}"
    set_scope(win, "The body")
    wait_for(lambda: (blue_box(win) or (0, 0, 0, 99))[3] - (blue_box(win) or (0, 0, 0, 0))[1] < text[3] - text[1],
             QUICK, lambda: f"the body of a table with no rows outlines {blue_box(win)}: the header row {text}")

    opened(win, flow(tmp_path / "refused.yaml", table_code({"n": [1]}), {"first_rows": 0}, after_checks=True))
    assert not shows_sample(win) and under_sample(win) == NOT_RIGHT, (shows_sample(win), under_sample(win))

    unknown = flow(tmp_path / "made_up.yaml", table_code({"n": [1]}))
    unknown.write_text(unknown.read_text(encoding="utf-8").replace("type: logic.python", "type: made_up.block"),
                       encoding="utf-8")
    opened(win, unknown)
    assert not shows_sample(win) and under_sample(win) == NO_RUN, (shows_sample(win), under_sample(win))
    win.message_boxes.clear()
    clean(win)
    pytest.fail(f"(evidence for the Linux run; the test itself passed) {seen}")


@pytest.mark.invariant("TS-4")
def test_a_runs_table_gone_the_sample_says_it_cannot_show_it(win, qtbot, tmp_path):
    """A run, then its table file deleted (as Keep runs cleans runs up): the Stylizer selected again shows no sample
    and a line starting "Cannot show the sample: "."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE), name="gone.yaml")
    Path(tab.block_info["data"]["tables"]["table"]).unlink()
    select_only(tab, "data")
    select_only(tab, "stylize")
    assert not shows_sample(win) and under_sample(win).startswith(CANNOT), (shows_sample(win), under_sample(win))
    clean(win)


@pytest.mark.invariant("TS-7")
def test_the_sample_notes_rows_left_out_once_and_says_why_a_run_shows_no_rows_or_no_marks(win, qtbot, tmp_path):
    """60 rows, Only the first 50: the sample's email says "Showing 50 of 60 rows" under its table, and Properties
    says nothing more under the sample; All rows: no note in the email, "Showing the first 50 rows" under the sample
    (the guide's words); a custom format Validate refuses: no sample, and the line asks for the settings to be
    right. Every column hidden: no sample, Properties says every column is hidden. A rule that cannot be checked
    on its column (above 5 on a text): the sample shows the table, Properties says why."""
    hidden = {"columns": {name: {"show": False} for name in THREE}}
    tab = opened(win, flow(tmp_path / "hidden.yaml", table_code(THREE), hidden), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for(lambda: "every column is hidden" in under_sample(win), QUICK, lambda: f"under: {under_sample(win)!r}")
    assert not shows_sample(win)

    rule = {"columns": ["team"], "kind": "above", "a": 5, "fill": GREEN}
    tab = opened(win, flow(tmp_path / "rule.yaml", table_code(THREE), {"rules": [rule]}), select=None)
    run_now(win, qtbot, tab)
    select_only(tab, "stylize")
    wait_for(lambda: under_sample(win) != "" and shows_sample(win), QUICK,
             lambda: f"under the sample: {under_sample(win)!r}; a sample shown: {shows_sample(win)}")

    numbers = {"n": list(range(60)), "team": [f"team {i}" for i in range(60)]}
    ran(win, qtbot, tmp_path, table_code(numbers), {"first_rows": 50})
    wait_for(lambda: "Showing 50 of 60 rows" in sample(win).toPlainText(), QUICK,
             lambda: f"the sample does not say 'Showing 50 of 60 rows': {sample(win).toPlainText()[-200:]!r}")
    assert under_sample(win) == "", f"under the sample: {under_sample(win)!r}"
    choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "All rows")
    wait_for(lambda: under_sample(win) == "Showing the first 50 rows", QUICK,
             lambda: f"All rows of 60: under the sample {under_sample(win)!r}")
    assert "Showing" not in sample(win).toPlainText(), f"All rows: the email notes {sample(win).toPlainText()[-80:]!r}"
    more_for(win, "n", "n")
    choose(one(row(body(win), "Format:"), QComboBox), "Custom")
    enter(one(row(body(win), "Custom:"), QLineEdit), "{:q}")
    wait_for(lambda: not shows_sample(win) and under_sample(win) == NOT_RIGHT, QUICK,
             lambda: f"a format Validate refuses: a sample shown {shows_sample(win)}, under it {under_sample(win)!r}")
    clean(win)


@pytest.mark.invariant("TS-4")
def test_the_sample_follows_the_runs_its_columns_renamed_and_a_run_that_made_no_table(win, qtbot, tmp_path):
    """The Stylizer stays selected. Run 2 renames region to area: the Columns list lists team and area at once.
    Run 3's block before fails: it made no table, so the sample shows none."""
    code = runs_code(tmp_path, {"team": ["Ingest", "Billing"], "region": ["north", "south"]},
                     {"team": ["Ingest", "Billing"], "area": ["north", "south"]})
    code = code.replace("table = pl", "if n == 3:\n    raise ValueError('no data today')\ntable = pl")
    tab = ran(win, qtbot, tmp_path, code)

    def listed() -> list[str]:
        view = columns_view(win)
        return [cell_texts(view, r)[1] for r in range(view.model().rowCount())]

    assert listed() == ["team", "region"], listed()
    run_now(win, qtbot, tab)
    wait_for(lambda: listed() == ["team", "area"], QUICK, lambda: f"after run 2 the Columns list lists {listed()}")

    count = len(tab.runs)
    win.run_flow(tab)
    qtbot.waitUntil(lambda: len(tab.runs) > count and not tab.running and tab.runs[-1].status is not None,
                    timeout=180_000)
    qtbot.wait(300)
    wait_for(lambda: not shows_sample(win), QUICK, "after a run whose block before failed the sample shows a table")
    win.message_boxes.clear()
    clean(win)


# --- the outline of what is selected ----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_the_selection_is_outlined_in_blue_around_its_column_the_header_row_the_body_or_the_whole_table(
        win, qtbot, tmp_path):
    """Nothing selected: no blue, and the short table shows whole. region selected: the outline goes round its
    cells, from above its header to below its last row, between team's texts and status'. The header row: round
    the header row only; the body: round the rows under it; the whole table: round all of it (pictures 2 to 4)."""
    ran(win, qtbot, tmp_path, table_code(THREE))
    seen = ["nothing selected: " + evidence(win)]
    assert blue_box(win) is None, f"the sample shows blue before anything is selected: {blue_box(win)}; {seen}"
    assert sample(win).verticalScrollBar().maximum() == 0, "the sample of three rows does not show whole: it scrolls"

    click_sample(win, on_text("region", 1))
    selects(win, ["region"], "a click on region")
    left, top, right, bottom = outlined(win, "region selected")
    text, before, after = spans(win, 1, range(4)), spans(win, 0, range(4)), spans(win, 2, range(4))
    seen.append(f"region selected (its texts {text}, between {before[2]} and {after[0]}): " + evidence(win))
    assert before[2] < left <= text[0] and text[2] <= right < after[0], \
        f"the outline {left, right} is not round region's texts {text[0], text[2]} between {before[2], after[0]}; {seen}"
    assert top <= text[1] and bottom >= text[3], f"the outline {top, bottom} does not cover {text[1], text[3]}"

    whole = spans(win, 0, range(4))[0], spans(win, 2, range(4))[2]
    header, first, last = spans(win, 1, [0]), spans(win, 1, [1]), spans(win, 1, [3])
    for scope, (high, low) in {"The header row": (header, header), "The body": (first, last),
                               "The whole table": (header, last)}.items():
        set_scope(win, scope)
        wait_for(lambda: blue_box(win) is not None and blue_box(win)[0] <= whole[0], QUICK,
                 lambda: f"{scope}: the outline {blue_box(win)} does not reach the table's left {whole[0]}")
        left, top, right, bottom = blue_box(win)
        assert right >= whole[1] and top <= high[1] and bottom >= low[3], \
            f"{scope}: the outline {left, top, right, bottom} does not cover {whole, high[1], low[3]}"
        if scope == "The header row":
            assert bottom < first[1], f"the header row's outline {top, bottom} takes in the first row ({first[1]})"
        if scope == "The body":
            assert top > header[3], f"the body's outline {top, bottom} takes in the header row ({header[3]})"
    clean(win)
    pytest.fail(f"(evidence for the Linux run; the test itself passed) {seen}")


@pytest.mark.invariant("TS-11")
def test_the_outline_stays_round_the_column_with_the_sample_scrolled_sideways_and_down(win, qtbot, tmp_path):
    """60 rows of eight wide columns: the sample scrolls both ways. Scrolled to its end, a click on the last row of the
    last column selects it: the outline goes round that column's texts in view, ending under its last row."""
    columns = {f"column_{i}": [f"a rather long text, row {r} of column {i}" for r in range(60)] for i in range(8)}
    ran(win, qtbot, tmp_path, table_code(columns))
    view = sample(win)
    assert view.horizontalScrollBar().maximum() > 0 and view.verticalScrollBar().maximum() > 0, "the test's data"

    for scroll in (view.horizontalScrollBar(), view.verticalScrollBar()):  # (as the scroll bars or the wheel do)
        scroll.triggerAction(QAbstractSlider.SliderToMaximum)
    settle()
    click_sample(win, on_text("column_7", 50))
    selects(win, ["column_7"], "a click on column_7's last row")
    view = sample(win)
    assert view.horizontalScrollBar().value() > 0 and view.verticalScrollBar().value() > 0, "the sample is not scrolled"
    left, top, right, bottom = outlined(win, "column_7 selected, scrolled")
    text, before = spans(win, 7, [49, 50]), spans(win, 6, [49, 50])
    seen = [f"column_7 selected, scrolled (its texts {text}, column_6's right {before[2]}): " + evidence(win)]
    assert before[2] < left <= text[0] and right >= text[2], f"the outline {left, right} is not round {text}; {seen}"
    assert text[3] <= bottom <= text[3] + 20, f"the outline ends at {bottom}, not under the last row {text[3]}"
    clean(win)
    pytest.fail(f"(evidence for the Linux run; the test itself passed) {seen}")


# --- clicks and the right-click menu ----------------------------------------------------------------------------------

@pytest.mark.invariant("TS-11")
def test_clicks_ctrl_shift_double_click_and_the_menu_pick_from_the_last_clicked_column(win, qtbot, tmp_path):
    """team, then Ctrl region: both. A right-click on region keeps both; its "Style this column (region)" selects region
    alone. Ctrl on the only selected column: nothing. Shift goes from the last plain, Ctrl or right click: status then
    Shift region gives region and status; a right-click on team then Shift region, team and region; Ctrl status then
    Shift region, region and status. With the header row selected, Ctrl on status selects status alone. A double-click
    selects as a click does. A right-click beside the table offers no column's menu; a middle click raises nothing.
    A click opens no More…, and More… open, a click beside the table then on region does not open it again. The
    header row selected from status' menu keeps status: the Scope still offers "Column: status"."""
    tab = ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("team", 1))
    selects(win, ["team"], "a click on team")
    assert not more_open(win), "a click on team opens More…"
    click_sample(win, on_text("region", 1), Qt.ControlModifier)
    selects(win, ["team", "region"], "team, then Ctrl region")
    right_click(win, qtbot, on_text("region", 1))
    selects(win, ["team", "region"], "a right-click on a selected column")
    right_click(win, qtbot, on_text("region", 1), "Style this column (region)")
    selects(win, ["region"], "Style this column (region)")
    click_sample(win, on_text("region", 1), Qt.ControlModifier)
    wait_for(lambda: selection_of(win) is None, QUICK, lambda: f"Ctrl on the only column leaves {selection_of(win)}")

    click_sample(win, on_text("team", 1))
    click_sample(win, on_text("status", 2))
    click_sample(win, on_text("region", 3), Qt.ShiftModifier)
    selects(win, ["region", "status"], "status, then Shift region")
    right_click(win, qtbot, on_text("team", 1))
    click_sample(win, on_text("region", 1), Qt.ShiftModifier)
    selects(win, ["team", "region"], "a right-click on team, then Shift region")
    click_sample(win, on_text("status", 1), Qt.ControlModifier)
    click_sample(win, on_text("region", 2), Qt.ShiftModifier)
    selects(win, ["region", "status"], "Ctrl status, then Shift region")

    click_sample(win, on_text("team", 1))
    set_scope(win, "The header row")
    click_sample(win, on_text("status", 1), Qt.ControlModifier)
    selects(win, ["status"], "the header row, then Ctrl status")
    right_click(win, qtbot, on_text("status", 1), "Select the header row")
    selects(win, "The header row", "the menu's Select the header row on status")
    scopes = [scope_box(win).itemText(i) for i in range(scope_box(win).count())]
    assert "Column: status" in scopes, f"the header row selected from status' menu: the Scope offers {scopes}"

    click(button(bar(win), "More…"))
    wait_for(lambda: more_open(win), QUICK, lambda: "More… on the bar opens nothing")
    click_sample(win, right_of_table)
    wait_for(lambda: selection_of(win) is None, QUICK, lambda: f"a click beside the table: {selection_of(win)}")
    click_sample(win, on_text("region", 1))
    selects(win, ["region"], "a click on region, nothing selected before")
    assert not more_open(win), "More… opens again with a click after nothing was selected"

    view = sample(win)
    point = on_text("region", 2)(view, data_table(win))
    QTest.mouseDClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, point)
    settle()
    selects(win, ["region"], "a double-click on region")
    view = sample(win)
    QTest.mouseClick(view.viewport(), Qt.MiddleButton, Qt.NoModifier, on_text("team", 2)(view, data_table(win)))
    settle()
    listed = right_click(win, qtbot, right_of_table)
    assert not any(text.startswith("Style this column") for text in listed), listed
    assert config_of(tab) == {}, config_of(tab)
    clean(win)


def more_open(win) -> bool:
    return any(line.startswith("More for") for line in said(win).splitlines())


def lines_drawn(button: QAbstractButton) -> list[tuple[int, int]]:
    """The lines a button's 16 px picture draws, top to bottom: (where each starts, where it ends), in px."""
    image = button.icon().pixmap(16, 16).toImage()
    ink = [[image.pixelColor(x, y).alpha() > 100 for x in range(image.width())] for y in range(image.height())]
    bands, now = [], []
    for y, row_ in enumerate(ink):
        if any(row_):
            now.append(y)
        elif now:
            bands.append(now)
            now = []
    bands += [now] if now else []
    assert all(len(b) <= 3 for b in bands), f"{button.accessibleName()}: its picture's lines are not level: {bands}"
    xs = [[x for y in b for x, on in enumerate(ink[y]) if on] for b in bands]
    return [(min(x), max(x)) for x in xs]


@pytest.mark.invariant("TS-11")
def test_the_bars_align_buttons_show_four_lines_kept_left_centred_and_kept_right(win, qtbot, tmp_path):
    """A column selected, the style bar's Align left, Align centre and Align right show four level lines each, long and
    short in turn: their left ends in line, their middles in line, their right ends in line."""
    ran(win, qtbot, tmp_path, table_code(THREE))
    click_sample(win, on_text("team", 1))
    for name, at in (("Align left", lambda a, b: a), ("Align centre", lambda a, b: (a + b) / 2),
                     ("Align right", lambda a, b: b)):
        lines = lines_drawn(in_bar(win, QAbstractButton, name))
        lengths = [b - a for a, b in lines]
        assert len(lines) == 4 and lengths[0] > lengths[1] < lengths[2] > lengths[3], f"{name}: {lines}"
        ends = [at(a, b) for a, b in lines]
        assert max(ends) - min(ends) <= 1, f"{name}: the lines {lines} are not in line"
    clean(win)


@pytest.mark.invariant("TS-11")
def test_clear_the_look_of_a_column_with_no_look_changes_nothing(win, qtbot, tmp_path):
    """status has no settings: its menu's "Clear the look of status" leaves the flow as it is, and so does the bar's
    Fill set to Taskloom's own on it."""
    config = {"columns": {"team": {"header": "Team", "fill": GREEN}}}
    tab = ran(win, qtbot, tmp_path, table_code(THREE), config)
    right_click(win, qtbot, on_text("status", 1), "Clear the look of status")
    assert config_of(tab) == config, config_of(tab)
    click_sample(win, on_text("status", 1))
    selects(win, ["status"], "a click on status")
    pick_colour(in_bar(win, QAbstractButton, "Fill"), "taskloom's own")
    assert config_of(tab) == config, config_of(tab)
    clean(win)


# --- the Rules list ---------------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-3")
def test_a_dragged_rule_stays_open_in_its_new_place(win, qtbot, tmp_path):
    """Two rules, the second (team is Search: amber) open as Rule 2 of 2; dragged to the top, it is Rule 1 of 2 and
    still open."""
    green = {"columns": ["team"], "kind": "equal_to", "a": "Ingest", "fill": GREEN}
    amber = {"columns": ["team"], "kind": "equal_to", "a": "Search", "fill": AMBER}
    tab = ran(win, qtbot, tmp_path, table_code(THREE), {"rules": [green, amber]})
    open_rule(win, 1)
    assert rule_box(win).title() == "Rule 2 of 2"
    drag_rule(win, 1, 0)
    assert config_of(tab)["rules"] == [amber, green], config_of(tab)["rules"]
    box = rule_box(win)
    shown = [w.text() for w in box.findChildren(QLineEdit) if visible(w)]
    assert box.title() == "Rule 1 of 2" and "Search" in shown, (box.title(), shown)
    clean(win)

