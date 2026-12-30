"""What Data preview says and shows of a block's outputs, word for word, and which run they are of
(docs/promises/run-values.yaml, RH-3 and HP-1): the label over them, the list of a block's outputs, the first 200 rows
of a table, a line of thousands of characters, the size of a large page; and with an earlier run clicked in Run history,
the blocks that took part in it, those that did not, and the way back.

Through real runs in the real editor: Run now, Run only this block, a click on a block on the canvas and on a run's row
in Run history. Only the run of a process that died is written to the history as such a run writes it."""

import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.history import History  # noqa: E402
from tests.test_data_preview_html import (KB, PAGE, SOURCE, TABLE, TEXT, buttons, copied, flow_of, giving,  # noqa: E402
                                          page_of_size, press, python, ran, reading, reads, says, shows, template)
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_log_in_context import run_now, under  # noqa: E402
from tests.test_panels_in_context import preview_data  # noqa: E402
from tests.test_panels_in_context_mutants_log import record  # noqa: E402
from tests.test_rerun_carries_on import RUN_ONLY, choose  # noqa: E402
from tests.test_run_history_values import BACK, click_run, previewed_run  # noqa: E402

BACK_TO_THE_CANVAS = "Back to the run on the canvas"
NUMBERED = "text = open('n.txt').read()"  # code that gives what n.txt holds


def look_at(win, qtbot, tab, block: str) -> str:
    """Click `block` on the canvas, with Data preview in front; what the label over its outputs says."""
    win.bottom_tabs.setCurrentWidget(win.preview)
    under(win, qtbot, tab, block)
    return win.preview.label.text()


def run_alone(win, qtbot, tab, block: str) -> int:
    """Right-click `block`, Run only this block, and wait for that run to end; its number."""
    alone = choose(win, qtbot, tab, block, RUN_ONLY)
    assert alone.status == "success", alone.log
    return alone.run


def ways_back(win) -> list[str]:
    """The buttons in Data preview that go back to what the canvas shows."""
    return [name for name in buttons(win) if name.startswith("Back")]


def chain(path, *names: str):
    """manual -> `names`, each after the one before it, giving what n.txt held as it ran after its name."""
    code = "text = '{} ' + open('n.txt').read()"
    (path.parent / "n.txt").write_text("1")
    return flow_of(path, {name: python(code.format(name), ["before"] if n else [], ["text"])
                          for n, name in enumerate(names)},
                   [f"{a}.text -> {b}.before" for a, b in zip(names, names[1:])])


# --- the outputs of a block -------------------------------------------------------------------------------------------

@pytest.mark.invariant("HP-1")
def test_the_label_the_list_of_outputs_and_the_rows_of_tables(win, qtbot, tmp_path):
    """Before the flow ran, a click on a block says to run it first. After: tables of 2, 200 and 300 rows say how many
    rows they have, and the last that the first 200 show, which are all the grid has; a list offers the outputs of a
    block with two, and none is there for a block with one; a block without outputs says so over an empty grid, and its
    label stays where it was."""
    rows = "import polars as pl\n{} = pl.DataFrame({{'a': range({})}})"
    tab = win.open_flow(flow_of(tmp_path / "outputs.yaml", {
        "few": python(rows.format("rows", 2), gives=["rows"]), "full": python(rows.format("rows", 200), gives=["rows"]),
        "more": python(rows.format("rows", 300), gives=["rows"]),
        "two": python("first, second = 'one', 'other'", gives=["first", "second"]), "none": python("pass")}))
    before = look_at(win, qtbot, tab, "few")
    assert before == "Select a block to see what it produced in the last run (run the flow first)."
    run_now(win, qtbot, tab)

    found, ports = {}, win.preview.ports
    for block in ("few", "full", "more"):
        label = look_at(win, qtbot, tab, block)
        found[block] = label, shows(win), win.preview.view.model().rowCount(), ports.isVisibleTo(win.preview)
    assert found == {"few": ("few.rows: 2 rows × 1 columns", TABLE, 2, False),
                     "full": ("full.rows: 200 rows × 1 columns", TABLE, 200, False),
                     "more": ("more.rows: 300 rows × 1 columns (showing first 200)", TABLE, 200, False)}
    top = win.preview.label.y()
    assert look_at(win, qtbot, tab, "two") == "two.first:" and reads(win) == "one"
    assert ports.isVisibleTo(win.preview) and [ports.itemText(n) for n in range(ports.count())] == ["first", "second"]
    QTest.keyClick(ports, Qt.Key_Down)
    assert (win.preview.label.text(), reads(win)) == ("two.second:", "other")
    assert look_at(win, qtbot, tab, "none") == "none: success, no output"
    QApplication.processEvents()
    assert (shows(win), preview_data(win), win.preview.label.y()) == (TABLE, "", top)


@pytest.mark.invariant("HP-1")
def test_a_line_of_thousands_of_characters_shows_in_pieces_and_is_copied_whole(win, qtbot, tmp_path):
    """A text of one line of 5,000 characters, and a page whose code is one such line, on Source: the box shows it as
    lines of 2,000, so that you can scroll to its end, and Ctrl+A, Ctrl+C give it back as one line. A Python block's
    output that is called html, and is no HTML, shows as text."""
    line = "0123456789" * 500
    given = {"text": line, "page": f"<p>{line}</p>"}
    tab = ran(win, qtbot, flow_of(tmp_path / "long.yaml", {
        **giving(given), "sum": python("html = 'a < b and b > c'", gives=["html"])}))
    found = {}
    for block in given:
        look_at(win, qtbot, tab, block)
        if block == "page":
            press(win, SOURCE)
        found[block] = shows(win), [len(part) for part in reads(win).split("\n")], copied(win) == given[block]
    assert found == {"text": (TEXT, [2000, 2000, 1000], True), "page": (SOURCE, [2000, 2000, 1007], True)}
    assert look_at(win, qtbot, tab, "sum") == "sum.html:"
    assert (shows(win), reads(win)) == (TEXT, "a < b and b > c")


@pytest.mark.invariant("HP-1")
def test_a_large_page_says_its_size_in_kb_and_from_1_mb_in_mb(win, qtbot, tmp_path):
    """Pages of 900 KB, of 1 MB to the byte, and of 1.05 MB and a little: each opens as Source, and says its size as
    900 KB, 1.0 MB and 1.1 MB."""
    sizes = {"kb": 900 * KB, "mb": KB * KB, "over": 1_101_100}
    for name, size in sizes.items():
        (tmp_path / f"{name}.html").write_text(page_of_size(size), encoding="utf-8", newline="")
    tab = ran(win, qtbot, flow_of(tmp_path / "sizes.yaml", {
        name: python(reading(f"{name}.html"), gives=["text"]) for name in sizes}))
    said = {}
    for block in sizes:
        look_at(win, qtbot, tab, block)
        assert shows(win) == SOURCE
        said[block] = says(win).partition("This page is large (")[2].partition(")")[0]
    assert said == {"kb": "900 KB", "mb": "1.0 MB", "over": "1.1 MB"}


# --- which run they are of --------------------------------------------------------------------------------------------

@pytest.mark.invariant("RH-3")
def test_a_result_made_before_a_block_before_it_ran_again_says_old_and_an_earlier_runs_does_not(
        win, qtbot, tmp_path):
    """The flow ran twice, then `first` alone. The result of `second` on the canvas is old: its label in Data preview
    says "second.text (old):". You click the first run's row: that is what the run gave, with no "(old)"; and back on
    the latest it says so again."""
    tab = win.open_flow(chain(tmp_path / "old.yaml", "first", "second"))
    older = run_now(win, qtbot, tab)
    (tmp_path / "n.txt").write_text("2")
    run_now(win, qtbot, tab)
    run_alone(win, qtbot, tab, "first")

    assert (look_at(win, qtbot, tab, "second"), reads(win)) == ("second.text (old):", "second 2")
    click_run(win, older)
    assert (previewed_run(win), win.preview.label.text(), reads(win)) == (older, "second.text:", "second 1")
    press(win, BACK)
    assert (previewed_run(win), win.preview.label.text(), reads(win)) == (None, "second.text (old):", "second 2")
    assert look_at(win, qtbot, tab, "first") == "first.text:"


@pytest.mark.invariant("RH-3")
def test_a_run_is_named_only_beside_what_the_canvas_does_not_show(win, qtbot, tmp_path):
    """The flow ran, then `first` alone: the canvas shows each block's latest result, `first` of the second run and
    `second` of the first. With `first` selected you click its latest run's row, then `second`: Data preview shows what
    the canvas does, with no run named. You click `first` and the first run's row: its text of then, named; and
    `second`, which the canvas shows of that same run, with no name."""
    tab = win.open_flow(chain(tmp_path / "each.yaml", "first", "second"))
    older = run_now(win, qtbot, tab)
    (tmp_path / "n.txt").write_text("2")
    latest = run_alone(win, qtbot, tab, "first")

    found = []
    look_at(win, qtbot, tab, "first")
    for run in (latest, older):
        click_run(win, run)
        found.append((previewed_run(win), reads(win), ways_back(win)))
        look_at(win, qtbot, tab, "second")
        found.append((previewed_run(win), reads(win), ways_back(win)))
        look_at(win, qtbot, tab, "first")
    assert found == [(None, "first 2", []), (None, "second 1", []),
                     (older, "first 1", [BACK]), (None, "second 1", [])]


@pytest.mark.invariant("RH-3")
def test_a_block_that_did_not_run_in_the_run_you_clicked_says_so_and_a_template_is_a_page_there_too(
        win, qtbot, tmp_path):
    """The flow ran, then `mail` alone, then the flow again. With `mail`, an HTML Template that begins with a plain
    word, you click the second run's row: its email of then is a page. You click `words`: "words: did not run, no
    output", with that run named, and nothing of another run."""
    (tmp_path / "n.txt").write_text("1")
    flow = flow_of(tmp_path / "part.yaml", {"words": python(NUMBERED, gives=["text"]),
                                            "mail": template("Good morning, {{n}} orders", n="words.text")},
                   ["words.text -> mail.data"])
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    alone = run_alone(win, qtbot, tab, "mail")
    (tmp_path / "n.txt").write_text("3")
    run_now(win, qtbot, tab)

    look_at(win, qtbot, tab, "mail")
    click_run(win, alone)
    assert (previewed_run(win), shows(win), reads(win)) == (alone, PAGE, "Good morning, 1 orders")
    assert look_at(win, qtbot, tab, "words") == "words: did not run, no output"
    assert (previewed_run(win), shows(win), preview_data(win), ways_back(win)) == (alone, TABLE, "", [BACK])


@pytest.mark.invariant("RH-3")
def test_from_an_older_run_on_the_canvas_the_way_back_goes_to_that_run(win, qtbot, tmp_path):
    """You double-click the first of three runs: the canvas shows it. You click the second one's row: Data preview
    names it, and the button says "Back to the run on the canvas"; pressed, it shows the first run's text again."""
    tab = win.open_flow(chain(tmp_path / "back.yaml", "first"))
    runs = []
    for n in (1, 2, 3):
        (tmp_path / "n.txt").write_text(str(n))
        runs.append(run_now(win, qtbot, tab))
    look_at(win, qtbot, tab, "first")
    double_click(win, runs[0])
    assert (previewed_run(win), reads(win)) == (None, "first 1")
    click_run(win, runs[1])
    assert (previewed_run(win), reads(win), ways_back(win)) == (runs[1], "first 2", [BACK_TO_THE_CANVAS])
    press(win, BACK_TO_THE_CANVAS)
    assert (previewed_run(win), reads(win), ways_back(win)) == (None, "first 1", [])


@pytest.mark.invariant("RH-3")
def test_an_earlier_run_in_which_a_block_died_after_it_may_have_done_its_work_says_it_needs_you(win, qtbot, tmp_path):
    """The process of a run died while `job` ran, and `job` had kept that its POST may have happened; then the flow ran
    well. You click that run's row: "job: needs you, no output", as the canvas said of it, not only that it failed."""
    flow = flow_of(tmp_path / "died.yaml", {"job": python("text = 'sent'", gives=["text"])})
    run = record(win, flow, [("2026-11-20T09:01:00.000", {"event": "block_started", "block": "job", "attempt": 1})])
    history = History(win.home.history_db)
    try:
        history.mark_crashed(run, "2026-11-20T09:03:00.000")
    finally:
        history.close()
    kept = win.home.runs_dir / str(run) / "job" / "outcome.json"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"outcome": "may have happened", "what": "POST /orders", "at": "2026-11-20T09:02:00"}),
                    encoding="utf-8")
    tab = ran(win, qtbot, flow)

    assert (look_at(win, qtbot, tab, "job"), reads(win)) == ("job.text:", "sent")
    click_run(win, run)
    assert (previewed_run(win), win.preview.label.text()) == (run, "job: needs you, no output")
