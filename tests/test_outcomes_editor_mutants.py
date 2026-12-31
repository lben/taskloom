"""What the editor shows and asks about a try that may already have happened, where stage 7b's first mutation run found
it checked too lightly (docs/promises/outcomes.yaml RL-15; rows Q2, R2 and R3 of stage 7b's combinations table, and the
design contract's reading 5: a block whose error output is handled shows "failed", yet a run by hand that would run it
again asks first).

Through the real editor window (the `win` fixture: offscreen, a temporary Taskloom folder; each run a real runner
process), right-clicks on the canvas, the question answered by a click; the web API on this computer that
tests/test_outcomes_editor.py's tests post to, and tests/test_outcomes_blocks.py's SSH server, whose line drops once a
command went. What a run did is read there: the requests the API got, the commands the SSH server got.

What the tests take as given (stage 7b's design contract, as tests/test_outcomes_editor.py says it, and its notes on
WP5):
- Under a block that needs you: "needs you: <what> at hh:mm", cut to 48 characters after "needs you: " with "…", as a
  failed block's error is after "✕ "; hovering it, the whole of it, then the block's own error. Without what and when
  (a block inside a Loop: the Loop tells them), "needs you: <its error>", said once.
- The question before trying again: titled "May already have happened" (but on macOS, whose message boxes show no
  title), the editor window's own. One entry: its line is
  the whole text; several: "These may already have happened in run #N:", then a line each, one under the other. A block
  outside any Loop is named as it is: "post: <what> at hh:mm (run #N).". Its question starts the informative text:
  "Send" when every entry is Send Email or API Request, otherwise "Run" ("Run them again?").
"""
import html
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from tests import test_outcomes_editor  # noqa: E402
from tests.test_api_request import request, text_body  # noqa: E402
from tests.test_carry_on import CANCEL, GO_ON, LOOP  # noqa: E402
from tests.test_loop_container import MANUAL, at_the_same_time, inside, make, python  # noqa: E402
from tests.test_outcomes_blocks import LOAD, SSH_WORK, on_appserver, remote, standing  # noqa: E402
from tests.test_outcomes_editor import (MANY_ANSWERS, ONE_ANSWERS, asks_to_send_again, from_the_loop,  # noqa: E402
                                        loop_flow, minutes, now, on_the_block, shows_needs_you, shown_on)
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_rerun_carries_on import RUN_ON, RUN_ONLY, plain, run_now, under  # noqa: E402

shop = test_outcomes_editor.shop  # (a fixture of these tests: the web API the flows post to)

TITLE = "May already have happened"
TITLED = sys.platform != "darwin"  # (macOS shows no title on a message box: Qt leaves it out there)


def the_question(win):
    """For answering_in_turn's `seen`: what the question on screen shows (its title, text and informative text) and
    whether it is the editor window's own."""
    def seen():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            return None
        return {"title": box.windowTitle(), "text": box.text(), "informative": box.informativeText(),
                "own": box.parentWidget() is win}
    return seen


def names(line: str, block: str, what: str, run: int, times: list[str]) -> bool:
    """`line` names `block`, outside any Loop, as the question does: "<block>: <what> at hh:mm (run #N).", at one of
    `times`."""
    return any(line == f"{block}: {what} at {t} (run #{run})." for t in times)


# --- Q2: what a Loop that needs you shows, and the block inside it ----------------------------------------------------

# Q2
@pytest.mark.invariant("RL-15")
def test_a_loop_whose_last_item_needs_you_shows_what_and_when_cut_as_an_error_and_hovering_adds_its_error_once(
        win, qtbot, tmp_path, shop):
    """Q2: go on with the others; item 3's POST, the last item to end, is answered 500 (it needs you). Under the Loop:
    "needs you: " and what may have happened and when, cut to 48 characters with "…" (the Loop is wide enough to show
    it all); hovering it, all of it and the Loop's error. Hovering post inside the Loop: "needs you: " and item 3's
    error itself (what and when are on the Loop), said once."""
    shop.on("/orders", 500, body="c")
    tab = win.open_flow(loop_flow(tmp_path, shop, GO_ON))

    before = now()
    first = run_now(win, qtbot, tab)
    after = now()

    assert first.status == "failed" and shop.bodies() == ["a", "b", "c"], (first, shop.bodies())
    whole = [f"{shop.what()} at {t}" for t in minutes(before, after)]
    assert all(len(w) > 48 for w in whole), whole
    assert under(tab, LOOP) in {f"needs you: {w[:47]}…" for w in whole}, under(tab, LOOP)
    tip = plain(tab.scene.nodes[LOOP].footer.toolTip())
    assert any(f"needs you: {w}" in tip for w in whole) and "answered 500" in tip, tip
    error = f"POST {shop.api.base}/orders answered 500"
    tip = tab.scene.nodes["post"].footer.toolTip()
    assert html.escape(f"needs you: {error}") in tip, tip
    assert plain(tip).count(error) == 1, tip


# --- reading 5 and R2: a handled try that may have happened ----------------------------------------------------------

def handled_loop_flow(folder: Path, shop) -> Path:
    """manual -> make (a, b, c) -> each (a Loop, one item at a time); inside it post sends its item to /orders, its
    error output goes to note (inside too), and echo gives the item as the Loop's result."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "make": make(["a", "b", "c"]),
        LOOP: {"type": "logic.loop", "config": {at_the_same_time(): 1}, "ui": {"x": 0, "y": 0}},
        "post": inside(LOOP, request(f"{shop.api.base}/orders", method="POST", x=60, y=110)),
        "note": inside(LOOP, python("print('handled')", outputs=(), x=330, y=110)),
        "echo": inside(LOOP, python("output = item", ("item",), x=60, y=330)),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> post.body", "post.error -> note.input",
        "each.item -> echo.item", "echo.output -> each.result"])


# reading 5, R2
@pytest.mark.invariant("RL-15")
def test_a_post_handled_inside_a_loop_leaves_the_loop_succeeded_and_running_every_item_again_asks_first_about_it(
        win, qtbot, tmp_path, shop):
    """Reading 5 and R2: item 2's POST is answered 500 (it may have been done) and its error output goes to a block in
    the item, so the item and the Loop succeed: the Loop shows success, not needs you. Every item finished, so Run from
    this block on on the Loop runs all of them again without asking whether to carry on; but first it asks about item
    2's POST, before anything is sent. Cancel: nothing runs."""
    shop.on("/orders", 500, body="b")
    tab = win.open_flow(handled_loop_flow(tmp_path, shop))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "success" and shop.bodies() == ["a", "b", "c"], (first, shop.bodies())

    assert tab.scene.nodes[LOOP].status == "success" and under(tab, LOOP).startswith("✓"), (
        tab.scene.nodes[LOOP].status, under(tab, LOOP))

    step, asked = from_the_loop(win, qtbot, tab, CANCEL, seen=shop.count)

    assert len(asked) == 1, asked
    asks_to_send_again(asked[0], first.run, shop.what(), minutes(before, after), items=(2,))
    assert asked[0]["seen"] == 3, "something was sent before the answer"
    assert step.run is None and shop.count() == 3, (step, shop.bodies())


# --- R3 with two blocks: each its own, one question naming both -------------------------------------------------------

def post_and_ssh_flow(folder: Path, shop) -> Path:
    """manual -> first (Python Code) -> post (POST "order 1" to /orders) and ssh (SSH Command LOAD on appserver)."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "first": python("output = 1", inputs=(), x=-450, y=0),
        "post": request(f"{shop.api.base}/orders", text_body("order 1"), method="POST", x=-100, y=-150),
        "ssh": {**on_appserver(SSH_WORK["SSH Command"][0]), "ui": {"x": -100, "y": 150}},
    }, ["manual.start -> first.after", "first.done -> post.after", "first.done -> ssh.after"])


# R3
@pytest.mark.invariant("RL-15")
def test_a_post_and_an_ssh_command_that_need_you_each_show_their_own_and_one_question_names_both_run_them_again(
        win, qtbot, tmp_path, shop):
    """R3 with two blocks: post's POST is answered 500, and the line to the SSH server drops once ssh's command went:
    both need you, and hovering each shows what it may have done and when, not the other's. Run from this block on, on
    first (before both), asks one question, "May already have happened", the editor window's own: "These may already
    have happened in run #N:", then post's and ssh's lines one under the other ("post: <what> at hh:mm (run #N).");
    not every one is an API Request or Send Email, so "Run them again?". Run only this block on post asks about it
    alone: its line is the whole text, then "Send it again?". Cancel both times: nothing is sent, no command runs."""
    shop.on("/orders", 500)

    def answer(server, command):
        if command == LOAD:
            server.door.close()  # the command went; its answer never comes
        return standing(command)

    with remote(SimpleNamespace(home=win.home.root, set_secret=win.home.set_secret), answer) as server:
        tab = win.open_flow(post_and_ssh_flow(tmp_path, shop))
        before = now()
        first = run_now(win, qtbot, tab)
        after = now()
        assert first.status == "failed" and shop.count() == 1 and server.commands.count(LOAD) == 1, (
            first, server.commands)
        times, post_what, ssh_what = minutes(before, after), shop.what(), SSH_WORK["SSH Command"][2]
        shows_needs_you(tab, "post", post_what, times)
        shows_needs_you(tab, "ssh", ssh_what, times)
        assert ssh_what not in shown_on(tab, "post") and post_what not in shown_on(tab, "ssh"), (
            shown_on(tab, "post"), shown_on(tab, "ssh"))

        step, asked = on_the_block(win, qtbot, tab, "first", RUN_ON, CANCEL, seen=the_question(win))

        assert len(asked) == 1 and asked[0]["seen"], asked
        shown = asked[0]["seen"]
        assert shown["own"] and (shown["title"] == TITLE or not TITLED), shown
        header, *lines = shown["text"].split("\n")
        assert header == f"These may already have happened in run #{first.run}:", shown["text"]
        named = {block for block, what in (("post", post_what), ("ssh", ssh_what))
                 for line in lines if names(line, block, what, first.run, times)}
        assert len(lines) == 2 and named == {"post", "ssh"}, shown["text"]
        assert shown["informative"] == f"Run them again? {MANY_ANSWERS}", shown["informative"]
        assert step.run is None, step

        step, asked = on_the_block(win, qtbot, tab, "post", RUN_ONLY, CANCEL, seen=the_question(win))

        assert len(asked) == 1 and asked[0]["seen"], asked
        shown = asked[0]["seen"]
        assert shown["own"] and (shown["title"] == TITLE or not TITLED), shown
        assert names(shown["text"], "post", post_what, first.run, times), shown["text"]
        assert shown["informative"] == f"Send it again? {ONE_ANSWERS}", shown["informative"]
        assert step.run is None and shop.count() == 1 and server.commands.count(LOAD) == 1, (step, server.commands)


# --- the record of what may have happened, emptied or damaged ---------------------------------------------------------

@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("left, asks", [(b"", False), (b'{"outcome": "may have ha', True)], ids=["emptied", "damaged"])
def test_run_only_this_block_runs_or_asks_when_the_record_of_what_the_block_did_is_emptied_or_damaged(
        win, qtbot, tmp_path, left, asks):
    """What a block did outside is kept in a file. Once that is over, Taskloom removes it, or empties it while another
    program has it open: Run only this block then runs the block, unasked. A damaged one may say that something may have
    happened: the question says so and names the file, and Cancel runs nothing."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {
        "manual": MANUAL, "copy": python("output = 1", inputs=(), x=-450, y=0)}, ["manual.start -> copy.after"]))
    first = run_now(win, qtbot, tab)
    record = win.home.runs_dir / str(first.run) / "copy" / "outcome.json"
    record.write_bytes(left)

    step, asked = on_the_block(win, qtbot, tab, "copy", RUN_ONLY, CANCEL)

    assert (first.status, step.status) == ("success", "refused" if asks else "success"), step
    assert [f"copy may already have done its work (what it did cannot be read in {record}) at" in question["text"]
            for question in asked] == [True] * asks, asked
