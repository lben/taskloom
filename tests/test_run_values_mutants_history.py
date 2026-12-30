"""What Run history says of a block's inputs and outputs, word for word (docs/promises/run-values.yaml, RH-1): which run
of a block that ran several times its row is of, a Loop's and a Merger's own row, a Merger one of whose lines failed, a
hole that got nothing, a hole that no line leads to, a text of many words, and what a run of an earlier Taskloom gave.

Through real runs in the real editor: Run now, a click on the block on the canvas, the rows as Run history shows them,
what the canvas says under the block, and Data preview."""

import pytest

pytest.importorskip("PySide6")

from taskloom.flow import EACH_LINE, IF_ONE_FAILS, PASSES_ON  # noqa: E402
from taskloom.rounds import GO_ON  # noqa: E402
from tests.test_lines import under as under_it  # noqa: E402
from tests.test_log_in_context import run_now, under  # noqa: E402
from tests.test_loop_container import inside  # noqa: E402
from tests.test_paths_editor_running import MANUAL, open_the_editor, write_blocks  # noqa: E402
from tests.test_run_history_values import (NONE, NOT_KEPT, as_0_48_wrote_it, came, flow_of, look_at,  # noqa: E402
                                           preview_data, python, row_of, went)

COPY = python("out = text", ["text"], ["out"])


def at(spec: dict, x: int, y: int) -> dict:
    return {**spec, "ui": {"x": x, "y": y}}


@pytest.mark.invariant("RH-1")
def test_a_block_run_for_each_line_in_a_loop_says_which_line_ended_last_and_a_loop_of_one_item_says_item(
        win, qtbot, tmp_path):
    """A Loop of two items splits each into the lines north and south, one after the other, and a Merger set to each
    line as it finishes runs `work` once for each: the row of `work` is of the line south of the last item, and says
    "(last to end: line south)". A second Loop has one item: the block inside says "(last of 1 item)"."""
    lines = {"lines_run": "one after another"}
    flow = write_blocks(tmp_path / "nested.yaml", {
        "manual": at(MANUAL, 0, 0), "makes": at(python("two, one = [1, 2], [7]", gives=["two", "one"]), 300, 0),
        "loop": at({"type": "logic.loop"}, 700, 0),
        "split": inside("loop", at({"type": "logic.splitter", "config": lines}, 760, 110)),
        "north": inside("loop", at(python("out = f'north {item}'", ["item"], ["out"]), 1100, 110)),
        "south": inside("loop", at(python("out = f'south {item}'", ["item"], ["out"]), 1100, 330)),
        "merge": inside("loop", at({"type": "logic.merger", "config": {PASSES_ON: EACH_LINE}}, 1500, 110)),
        "work": inside("loop", at(COPY, 1900, 110)),
        "single": at({"type": "logic.loop"}, 700, 900),
        "alone": inside("single", at(python("out = item", ["item"], ["out"]), 760, 1010))},
        ["manual.start -> makes.after", "makes.two -> loop.items", "loop.item -> split.value",
         "split.lines -> north.item", "split.lines -> south.item", "north.out -> merge.lines",
         "south.out -> merge.lines", "merge.value -> work.text", "makes.one -> single.items",
         "single.item -> alone.item", "alone.out -> single.result"])
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    found = {}
    for block in ("work", "alone"):
        look_at(win, qtbot, tab, block, run)
        found[block] = row_of(win, run)["Status"], came(win, run), went(win, run)
    assert found == {"work": ("success", ["text: south 2", "(last to end: line south)"], ["out: south 2"]),
                     "alone": ("success", ["item: 7", "(last of 1 item)"], ["out: 7"])}


@pytest.mark.invariant("RH-1")
def test_a_loop_and_a_merger_show_one_try_and_what_they_passed_on_under_them_and_in_data_preview(
        win, qtbot, tmp_path):
    """A Loop whose items each give a text, one whose items each give a table, and a Merger set to each line as it
    finishes. Each has 1 under Tries, what it passed on under it on the canvas and in Data preview, where the Loop's
    tables are grids, offered as results[0] and results[1] before the whole."""
    table = "import polars as pl\nout = pl.DataFrame({'Region': ['North', 'South'], 'n': [item, item * 10]})"
    flow = flow_of(tmp_path / "ends.yaml", {
        "makes": python("items = [1, 2]\nword = 'cold'", gives=["items", "word"]),
        "texts": {"type": "logic.loop"}, "says": inside("texts", python("out = f'day {item}'", ["item"], ["out"])),
        "tables": {"type": "logic.loop"}, "gives": inside("tables", python(table, ["item"], ["out"])),
        "line": COPY, "merge": {"type": "logic.merger", "config": {PASSES_ON: EACH_LINE}},
        "work": COPY},
        ["manual.start -> makes.after", "makes.items -> texts.items", "texts.item -> says.item",
         "says.out -> texts.result", "makes.items -> tables.items", "tables.item -> gives.item",
         "gives.out -> tables.result", "makes.word -> line.text", "line.out -> merge.lines",
         "merge.value -> work.text"])
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)

    tries, passed_on, shown = {}, {}, {}
    for block in ("texts", "tables", "merge"):
        look_at(win, qtbot, tab, block, run)
        tries[block] = row_of(win, run)["Tries"]
        win.bottom_tabs.setCurrentWidget(win.preview)
        ports = win.preview.ports
        shown[block] = preview_data(win).split(), [ports.itemText(n) for n in range(ports.count())]
        passed_on[block] = under_it(tab, block)
    assert tries == {"texts": "1", "tables": "1", "merge": "1"}
    assert passed_on["texts"] == "✓ results: ['day 1', 'day 2']"
    assert passed_on["merge"] == "✓ value: {'line': 'cold'}"
    assert shown["texts"] == (["[", '"day', '1",', '"day', '2"', "]"], ["results"])
    assert shown["merge"] == (["{", '"line":', '"cold"', "}"], ["value"])
    assert shown["tables"] == (["North", "1", "South", "10", "Region", "String", "n", "Int64"],  # (with its headers)
                               ["results[0]", "results[1]", "results"])


@pytest.mark.invariant("RH-1")
def test_a_merger_one_of_whose_lines_failed_shows_what_the_others_brought_and_what_it_passed_on(win, qtbot, tmp_path):
    """A Splitter that goes on with the others when a line fails, its lines north and south, and a Merger that joins
    them. The flow runs well, then with south failing for good. The Merger's row of the first run has both lines' texts
    in Inputs and Outputs; that of the second is failed, names south in its error, and has only north's in both."""
    south = "if open('day.txt').read() == 'bad':\n    raise ValueError('no such day')\nout = 'south ' + text"
    tab = win.open_flow(flow_of(tmp_path / "gone.yaml", {
        "makes": python("word = 'cold'", gives=["word"]),
        "split": {"type": "logic.splitter", "config": {IF_ONE_FAILS: GO_ON}},
        "north": python("out = 'north ' + text", ["text"], ["out"]), "south": python(south, ["text"], ["out"]),
        "merge": {"type": "logic.merger"}},
        ["manual.start -> makes.after", "makes.word -> split.value", "split.lines -> north.text",
         "split.lines -> south.text", "north.out -> merge.lines", "south.out -> merge.lines"]))
    (tmp_path / "day.txt").write_text("good")
    well = run_now(win, qtbot, tab)
    (tmp_path / "day.txt").write_text("bad")
    failed = run_now(win, qtbot, tab)

    look_at(win, qtbot, tab, "merge", failed)
    assert {run: (row_of(win, run)["Status"], came(win, run), went(win, run)) for run in (well, failed)} == {
        well: ("success", ['lines: { "north.out": "north cold", "south.out": "south cold" }'],
               ['value: { "north": "north cold", "south": "south cold" }']),
        failed: ("failed", ['lines: { "north.out": "north cold" }'], ['value: { "north": "north cold" }'])}
    assert "south" in row_of(win, failed)["Error"] and "no such day" in row_of(win, failed)["Error"]


@pytest.mark.invariant("RH-1")
def test_a_hole_that_got_none_says_nothing_and_one_without_a_line_is_not_there(win, qtbot, tmp_path):
    """A block gives None, which comes into the next: both rows say "empty: nothing". Of two Wait blocks, a line brings
    a text to one's value; to the other comes only when to start: it has a dash, for a hole no line leads to is not
    listed, though the same hole of the other block is connected."""
    wait = {"type": "logic.wait", "config": {"seconds": 0}}
    tab = win.open_flow(flow_of(tmp_path / "none.yaml", {
        "makes": python("empty, word = None, 'cold'", gives=["empty", "word"]), "takes": python("pass", ["empty"]),
        "told": wait, "started": wait},
        ["manual.start -> makes.after", "makes.empty -> takes.empty", "makes.word -> told.value",
         "manual.start -> started.after"]))
    run = run_now(win, qtbot, tab)
    found = {}
    for block, column in (("makes", went), ("takes", came), ("told", came), ("started", came)):
        look_at(win, qtbot, tab, block, run)
        found[block] = column(win, run)
    assert found == {"makes": ["empty: nothing", "word: cold"], "takes": ["empty: nothing"],
                     "told": ["value: cold"], "started": NONE}


@pytest.mark.invariant("RH-1")
def test_a_text_of_many_words_is_one_line_of_its_first_60_characters(win, qtbot, tmp_path):
    """A text of 200 words, with a line break and several spaces after the first of them: its row has one line, each
    gap one space, up to 60 characters and "…"."""
    code = "note = 'First line\\n\\n  Second   line ' + ' '.join(['more'] * 200)"
    tab = win.open_flow(flow_of(tmp_path / "words.yaml", {"makes": python(code, gives=["note"])},
                                ["manual.start -> makes.after"]))
    run = run_now(win, qtbot, tab)
    look_at(win, qtbot, tab, "makes", run)
    assert row_of(win, run)["Outputs"] == f"note: {('First line Second line ' + 'more ' * 20)[:60]}…"


@pytest.mark.invariant("RH-1")
def test_what_blocks_gave_in_a_run_of_an_older_taskloom_is_a_line_for_each_output(win, qtbot, tmp_path):
    """You update Taskloom and open a flow that ran before, whose Loop goes on with the others when an item fails. The
    rows of that run: a table says its rows and columns, as today; a text with ": " in it is whole, and of a long one
    there are the first 60 characters, wherever its ": " is; a block that gave nothing, and one that was skipped, have a
    dash; and the block inside the Loop, one of whose items failed, says what the last item to end gave."""
    late = "Late orders of the north and of the south, by day and by week, with their prices: 3 of March"
    code = ("import polars as pl\nrows = pl.DataFrame({'a': range(1200), 'b': range(1200)})\n"
            f"note = 'Prices: 3 of March'\nlate = {late!r}")
    fails_first = "if item == 1:\n    raise ValueError('no such day')\nout = item * 10"
    flow = flow_of(tmp_path / "older.yaml", {
        "makes": python(code, gives=["rows", "note", "late"]), "quiet": python("pass", ["note"]),
        "if": {"type": "logic.if", "config": {"condition": "False"}}, "skipped": COPY,
        "items": python("items = [1, 2]", gives=["items"]),
        "loop": {"type": "logic.loop", "config": {IF_ONE_FAILS: GO_ON}},
        "work": inside("loop", python(fails_first, ["item"], ["out"]))},
        ["manual.start -> makes.after", "makes.note -> quiet.note", "makes.note -> if.value",
         "if.true -> skipped.text", "manual.start -> items.after", "items.items -> loop.items",
         "loop.item -> work.item", "work.out -> loop.result"])
    tab = win.open_flow(flow)
    run = run_now(win, qtbot, tab)
    win.close()
    as_0_48_wrote_it(win.home.history_db)

    window = open_the_editor(qtbot, win.home)
    tab = window.open_flow(flow)
    under(window, qtbot, tab, "makes")
    found = {}
    for block in ("makes", "quiet", "skipped", "work"):
        look_at(window, qtbot, tab, block, run)
        found[block] = row_of(window, run)["Status"], came(window, run)[:1], went(window, run)
    assert found == {
        "makes": ("success", NOT_KEPT, ["rows: table, 1,200 rows × 2 columns", "note: 'Prices: 3 of March'",
                                        f"late: {repr(late)[:60]}…"]),
        "quiet": ("success", NOT_KEPT, NONE), "skipped": ("skipped", NOT_KEPT, NONE),
        "work": ("failed", NOT_KEPT, ["out: 20"])}
