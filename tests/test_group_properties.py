"""The "If one fails" settings of a Loop, a Splitter and a Merger set to each line as it finishes, as Properties shows
them, and the Merger's missing Retry and Timeout: rows M1, M2 and K1 of stage 7a's combinations table, for the promises
RL-7 and RL-18 of docs/promises/reliable-io.yaml (agreed 2026-12-03).

Through the real editor window (the `win` fixture: offscreen, a temporary Taskloom folder): a block selected on the
canvas, its fields in Properties typed into with the keyboard and Enter, a choice picked in its list; Validate from the
menu, and the real `taskloom validate` and `taskloom run` commands. A test reads what a user sees: the fields
Properties shows, the grey sentence under them, the red line saying why a value is refused, the saved flow file, the
Log, the status bar and what the commands print.

What the tests take as given (stage 7a's design contract, decided after RL-7 and RL-18 were agreed): the settings are
labelled "If one fails" (stop | go on with the others | try it again after the others; stop when the block is added),
"Tries", "Wait" and "Give up after", the last three shown only for try it again after the others; written in the flow
file as if_one_fails, tries, wait and give_up_after. The sentence for 3 tries and a give-up time of 1 hour is RL-7's own,
"up to 3 tries per item; tries again for at most 1 hour after the first round" ("per line" on a Splitter or a Merger),
a time written as whole hours, else whole minutes; with 1 try there are no tries again and no give-up part. The words of
the refusals and of Validate's warning are the contract's.
"""
import os
import re

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit  # noqa: E402

from taskloom.flow import parse_duration  # noqa: E402

from tests.test_loop_container import MANUAL, inside, loop, make, python, saver  # noqa: E402
from tests.test_paths_editor_editing import (clean, error_shown, field, flow_file, menu, saved,  # noqa: E402
                                             select_only, settle)

IF_ONE_FAILS, TRIES, WAIT, GIVE_UP = "If one fails", "Tries", "Wait", "Give up after"
STOP, GO_ON, TRY_AGAIN = "stop", "go on with the others", "try it again after the others"
SPLITTER, MERGER = "logic.splitter", "logic.merger"
ALL_LINES, EACH_LINE = "all lines together", "each line as it finishes"
DEFAULT_SENTENCE = "up to 3 tries per item; tries again for at most 1 hour after the first round"  # RL-7's own words
TRIES_REFUSED = "Tries: write a whole number, 1 or more (without a limit it might never end)"
GIVE_UP_REFUSED = "Give up after: write a time over 0, such as 30m or 2h (without a limit it might never end)"
NO_RETRY_ON_A_MERGER = ("merge: a Merger has no retry or timeout of its own: it does no work of its own, so they could "
                        "never help (remove them)")


# --- the flows ------------------------------------------------------------------------------------------------------

def loop_flow(folder, config=None):
    """manual -> make (3 items) -> each (a Loop: work inside, over each item) -> report (writes report.json)."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "make": make(["a", "b", "c"]),
        "each": {**loop(), "config": dict(config or {})},
        "work": inside("each", python("output = item.upper()", ("item",), x=60, y=100)),
        "report": saver("report.json"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> work.item",
        "work.output -> each.result", "each.results -> report.input"])


def lines_flow(folder, split=None, merge=None, merge_block=None):
    """manual -> split (a Splitter, `split` its config) -> a and b (two lines, each giving its name) -> merge (a
    Merger, `merge` its config; `merge_block`: more of its block, e.g. retry or timeout) -> report (writes
    report.json)."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL,
        "split": {"type": SPLITTER, "config": dict(split or {}), "ui": {"x": -300, "y": 0}},
        "a": python("output = 'a'", y=-200), "b": python("output = 'b'", y=200),
        "merge": {"type": MERGER, "config": dict(merge or {}), "ui": {"x": 600, "y": 0}, **(merge_block or {})},
        "report": saver("report.json"),
    }, ["manual.start -> split.after", "split.lines -> a.input", "split.lines -> b.input",
        "a.output -> merge.lines", "b.output -> merge.lines", "merge.value -> report.input"])


# --- Properties, as you see it and use it ---------------------------------------------------------------------------

def body(win):
    return win.properties.widget()


def rows(win) -> list[str]:
    """The names of the rows Properties shows, top to bottom."""
    shown = []
    for form in body(win).findChildren(QFormLayout):
        for row in range(form.rowCount()):
            name = form.itemAt(row, QFormLayout.LabelRole)
            if name and isinstance(name.widget(), QLabel) and name.widget().isVisibleTo(body(win)):
                shown.append(name.widget().text())
    return shown


def boxes(win) -> list[str]:
    """The titles of the boxes (groups of rows) Properties shows."""
    return [box.title() for box in body(win).findChildren(QGroupBox) if box.isVisibleTo(body(win))]


def plain(text: str) -> str:
    return " ".join(re.sub(r"<[^>]*>", " ", text).split())


def sentences(win) -> list[str]:
    """The sentences Properties shows that say how many tries an item (or a line) gets."""
    return [plain(label.text()) for label in body(win).findChildren(QLabel)
            if label.isVisibleTo(body(win)) and re.search(r"\btr(y|ies) per (item|line)\b", plain(label.text()))]


def sentence(win) -> str:
    """The one sentence saying the worst case, as written, its first letter small and without a full stop at its end
    (it may begin a line)."""
    found = sentences(win)
    assert len(found) == 1, f"Properties shows {len(found)} sentences on the tries: {found} (its rows: {rows(win)})"
    text = found[0].rstrip(".")
    return text[:1].lower() + text[1:]


def choose(win, label: str, option: str):
    """Pick `option` in the list of the row `label` (as clicking it in the list does)."""
    box = field(win, label)
    assert isinstance(box, QComboBox), box
    offered = [box.itemText(i) for i in range(box.count())]
    assert option in offered, f"{label} offers {offered}"
    box.setCurrentIndex(offered.index(option))
    settle()


def type_into(win, label: str, text: str):
    """Click into the box of the row `label`, select what it holds, type `text` over it (nothing: delete it), then
    press Enter."""
    edit = field(win, label)
    assert isinstance(edit, QLineEdit), edit
    edit.setFocus()
    edit.selectAll()
    if text:
        QTest.keyClicks(edit, text)
    else:
        QTest.keyClick(edit, Qt.Key_Backspace)
    QTest.keyClick(edit, Qt.Key_Return)
    settle()


def saved_config(win, tab, path, block: str) -> dict:
    """The block's settings in the flow file, saved now."""
    assert win.save(tab)
    return saved(path)["blocks"][block].get("config") or {}


# --- M1: the sentence (RL-7) ----------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-7")
def test_m1_a_loop_says_its_worst_case_only_when_it_tries_again_and_the_sentence_follows_the_fields(win, tmp_path):
    """M1: a Loop as it is added stops at a failure: If one fails shows stop, and there is no Tries, Wait or Give up
    after and no sentence on tries (nor for go on with the others). Chosen try it again after the others, the three
    fields show and the sentence says RL-7's worst case for 3 tries and 1 hour. As each field changes (Tries 5, Give
    up after 2h, then 90m, Wait 0, then Tries 1) the sentence changes with it at once: 1 try has no tries again and no
    give-up part."""
    path = loop_flow(tmp_path)
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, "each")
        mode = field(win, IF_ONE_FAILS)
        assert isinstance(mode, QComboBox), mode
        assert [mode.itemText(i) for i in range(mode.count())] == [STOP, GO_ON, TRY_AGAIN]
        assert mode.currentText() == STOP
        assert not {TRIES, WAIT, GIVE_UP} & set(rows(win)) and sentences(win) == [], rows(win)

        choose(win, IF_ONE_FAILS, GO_ON)
        assert not {TRIES, WAIT, GIVE_UP} & set(rows(win)) and sentences(win) == [], rows(win)

        choose(win, IF_ONE_FAILS, TRY_AGAIN)
        assert {TRIES, WAIT, GIVE_UP} <= set(rows(win)), rows(win)
        assert sentence(win) == DEFAULT_SENTENCE

        type_into(win, TRIES, "5")
        assert sentence(win) == "up to 5 tries per item; tries again for at most 1 hour after the first round"
        type_into(win, GIVE_UP, "2h")
        assert sentence(win) == "up to 5 tries per item; tries again for at most 2 hours after the first round"
        type_into(win, GIVE_UP, "90m")
        assert sentence(win) == "up to 5 tries per item; tries again for at most 90 minutes after the first round"
        type_into(win, WAIT, "0")
        assert error_shown(win) == ""
        said = sentence(win)
        assert said.startswith("up to 5 tries per item") and said.endswith(
            "tries again for at most 90 minutes after the first round"), said
        type_into(win, TRIES, "1")
        said = sentence(win)
        assert re.search(r"\b1 try per item\b", said) and "up to" not in said, said
        assert not re.search(r"\b(minute|hour|first round)", said), f"1 try has no give-up part: {said!r}"
        assert error_shown(win) == ""

        config = saved_config(win, tab, path, "each")
        assert (config.get("if_one_fails"), config.get("tries"), str(config.get("give_up_after"))) == (
            TRY_AGAIN, 1, "90m"), config
    finally:
        clean(win)


@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-18")
def test_m1_a_splitter_and_a_merger_set_to_each_line_say_per_line_and_a_flow_files_values_show_at_once(
        win, tmp_path):
    """M1: a Splitter whose flow file says try it again after the others, 4 tries, give up after 30 minutes: selected,
    its sentence says so at once, per line. RL-18: a Merger passing on all lines together has no If one fails; set to
    each line as it finishes it has, stop as it is added; chosen try it again, its sentence is RL-7's, per line."""
    path = lines_flow(tmp_path, split={"if_one_fails": TRY_AGAIN, "tries": 4, "give_up_after": "30m"})
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, "split")
        assert field(win, IF_ONE_FAILS).currentText() == TRY_AGAIN
        assert sentence(win) == "up to 4 tries per line; tries again for at most 30 minutes after the first round"

        select_only(tab, "merge")
        assert IF_ONE_FAILS not in rows(win) and sentences(win) == [], rows(win)
        choose(win, "Passes on", EACH_LINE)
        mode = field(win, IF_ONE_FAILS)
        assert [mode.itemText(i) for i in range(mode.count())] == [STOP, GO_ON, TRY_AGAIN]
        assert mode.currentText() == STOP and sentences(win) == []
        choose(win, IF_ONE_FAILS, TRY_AGAIN)
        assert sentence(win) == DEFAULT_SENTENCE.replace("per item", "per line")
    finally:
        clean(win)


# --- M2: Tries and Give up after cannot be left empty or 0 (RL-7) ------------------------------------------------------

@pytest.mark.invariant("RL-7")
def test_m2_tries_and_give_up_after_refuse_0_an_emptied_box_and_a_word_saying_why_and_keep_their_value(win, tmp_path):
    """M2: in try it again after the others, Tries set to 5 and Give up after to 2h. Then 0, an emptied box and a
    word are each refused, the red line saying why ("without a limit it might never end" for 0 and empty), and the
    flow keeps 5 and 2h. Wait takes 0 (no wait between rounds) but not a word."""
    path = loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN})
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, "each")
        type_into(win, TRIES, "5")
        type_into(win, GIVE_UP, "2h")
        assert error_shown(win) == ""

        for text, why in (("0", TRIES_REFUSED), ("", TRIES_REFUSED), ("two", "Tries")):
            type_into(win, TRIES, text)
            assert why in error_shown(win), (text, error_shown(win))
            assert saved_config(win, tab, path, "each").get("tries") == 5, text
        for text, why in (("0", GIVE_UP_REFUSED), ("0s", GIVE_UP_REFUSED), ("", GIVE_UP_REFUSED),
                          ("soon", "invalid duration")):
            type_into(win, GIVE_UP, text)
            assert why in error_shown(win), (text, error_shown(win))
            assert str(saved_config(win, tab, path, "each").get("give_up_after")) == "2h", text

        type_into(win, WAIT, "soon")
        assert "Wait" in error_shown(win) and "invalid duration" in error_shown(win), error_shown(win)
        type_into(win, WAIT, "0")
        assert error_shown(win) == ""
        config = saved_config(win, tab, path, "each")
        assert (config.get("tries"), str(config.get("give_up_after"))) == (5, "2h"), config
        assert parse_duration(config.get("wait")) == 0, config
    finally:
        clean(win)


@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("setting, value, why", [
    ("tries", 0, TRIES_REFUSED),
    ("give_up_after", 0, GIVE_UP_REFUSED),
    ("give_up_after", "0s", GIVE_UP_REFUSED),
    ("wait", "soon", "invalid duration"),
])
def test_m2_a_flow_file_with_such_a_value_is_refused_by_validate_and_run_in_the_same_words(env, setting, value, why):
    """M2: the flow file refuses what Properties refuses, in the same words: `taskloom validate` says what is wrong
    with the Loop each, and `taskloom run` runs nothing."""
    path = loop_flow(env.root, {"if_one_fails": TRY_AGAIN, setting: value})

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    assert checked.returncode != 0, checked.stdout + checked.stderr
    errors = [line for line in checked.stderr.splitlines() if line.startswith("error:")]
    assert any("each" in line and why in line for line in errors), checked.stderr
    assert ran.returncode != 0 and why in ran.stderr, ran.stderr[-3000:]
    assert not (env.root / "report.json").exists()


# --- K1: a Merger has no Retry and no Timeout (RL-18) ------------------------------------------------------------------

@pytest.mark.invariant("RL-18")
def test_k1_a_merger_shows_no_retry_and_no_timeout_in_either_mode_while_a_splitter_still_does(win, tmp_path):
    """K1: a Merger, passing on all lines together and set to each line as it finishes, shows no Retry and timeout
    box: no Policy, no Timeout. The Splitter before it, which does work of its own, still has them."""
    tab = win.open_flow(lines_flow(tmp_path))
    try:
        settle()
        select_only(tab, "split")
        assert "Timeout" in rows(win) and "Policy" in rows(win), rows(win)  # (the rows the Merger must not have)

        select_only(tab, "merge")
        for mode in (ALL_LINES, EACH_LINE):
            choose(win, "Passes on", mode)
            assert not {"Policy", "Timeout"} & set(rows(win)), (mode, rows(win))
            assert not [title for title in boxes(win) if re.search("retry|timeout", title, re.I)], (mode, boxes(win))
    finally:
        clean(win)


@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("mode", [ALL_LINES, EACH_LINE])
@pytest.mark.parametrize("sets", ["retry", "timeout", "neither"])
def test_k1_validate_warns_when_a_flow_file_sets_retry_or_timeout_on_a_merger_and_the_flow_still_runs(
        env, mode, sets):
    """K1: a flow file whose Merger has a retry, or a timeout: `taskloom validate` finds no error (a scheduled flow keeps
    running) and warns, naming the Merger, that they could never help; `taskloom run` runs the flow to its end. A
    Merger with neither: no such warning."""
    given = {"retry": {"retry": {"policy": "fixed", "max_attempts": 3, "delay": "0s"}},
             "timeout": {"timeout": "5m"}, "neither": {}}[sets]
    path = lines_flow(env.root, merge={"passes_on": mode}, merge_block=given)

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    assert checked.returncode == 0, checked.stderr
    warned = [line for line in checked.stderr.splitlines() if "Merger has no retry" in line]
    assert warned == ([] if sets == "neither" else [f"warning: {NO_RETRY_ON_A_MERGER}"]), checked.stderr
    assert ran.returncode == 0, ran.stderr[-3000:]
    assert (env.root / "report.json").exists()


@pytest.mark.invariant("RL-18")
def test_k1_the_editors_validate_writes_the_warning_in_the_log_and_finds_no_problems(win, tmp_path):
    """K1: the same flow file (its Merger with a timeout of 5 minutes) opened in the editor: Validate in the menu
    writes the warning in the Log and the status bar says it found no problems; no box opens."""
    path = lines_flow(tmp_path, merge_block={"timeout": "5m"})
    win.open_flow(path)
    try:
        settle()
        menu(win, "Validate").trigger()
        settle()

        logged = [line for line in win.log.text.toPlainText().splitlines() if "Merger has no retry" in line]
        assert len(logged) == 1 and NO_RETRY_ON_A_MERGER in logged[0] and "WARNING" in logged[0], logged
        assert win.statusBar().currentMessage() == "flow.yaml: no problems found"
        assert win.message_boxes == []
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["merge"]["timeout"] == "5m"  # left as it is
    finally:
        clean(win)

