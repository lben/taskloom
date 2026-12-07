"""What the editor shows and asks about a try that may already have happened: rows P7, P8, Q2, Q4, Q5, Q7 and R1 to R4,
R6 of stage 7b's combinations table, for the promises RL-14 and RL-15 of docs/promises/outcomes.yaml (agreed
2026-12-03); and API Request's Timeout hint (the design contract's WP5, for S9 of RL-16).

Through the real editor window (the `win` fixture: offscreen, a temporary Taskloom folder; each run a real runner
process), right-clicks on the canvas and in Run history, Properties' own boxes, and the real `taskloom run`. A web API
on this computer (tests/test_api_request.py's) takes the POSTs: each answer is chosen per path and body, and one can be
held until the test lets it go (a crash or Stop then comes while the POST waits for its answer). What a run did is
read there: the requests the API got, in order.

The flows: post (API Request, POST to /orders) after a Manual Start; or a Loop "each" over a, b, c (one at a time),
with post inside it, which sends its item as the body.

What the tests take as given (stage 7b's design contract):
- Properties: in the box "Retry and timeout", a check box "Safe to repeat" (its own text, or its row's label); hovering
  it says "Tick only if doing it twice does no harm: ...". The flow file's key is safe_to_repeat, left out when off.
- A block or a Loop that needs you: its status "needs you", painted in its own purple (#8e44ad); under the block
  "needs you: <what> at hh:mm", and hovering it <what> at hh:mm. An item that needs you is marked "!" in the text
  under the block inside the Loop (e.g. "! 1 ✓ 2"). The run stays "failed".
- What a POST may have done: 'the POST to <the URL as the Log shows it> may already have been carried out'.
- The carry-on question (RL-17) counts "1 needs you" / "2 need you" after "failed", only when there are some.
- The question before trying again (RL-15): one message box (an object of its own, not QMessageBox.question), buttons
  Yes, No and Cancel, Cancel its default. One entry: "Item 2 (post): <what> at hh:mm (run #N)." (outside a Loop the
  form is not fixed: <what> at hh:mm and "run #N" are checked), then "Send it again?" and 'Yes does it again; No leaves
  it as "needs you" and runs the rest; Cancel runs nothing.'. Several: "These may already have happened in run #N:",
  one line each in that form, "Send them again?" and the same words with "them". The title is not checked (macOS shows
  none). Times are local.
"""
import contextlib
import datetime as dt
import math
import os
import re
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QDialog, QFormLayout,  # noqa: E402
                               QGroupBox, QLabel, QMessageBox, QPushButton)

from tests.test_api_request import (METHODS, PROXY_VARIABLES, json_answer, request, secret, serving,  # noqa: E402
                                    text_body)
from tests.test_carry_on import (CANCEL, CARRY_ON, GO_ON, LETTERS, LOOP, RUN_ALL, STOP, crash,  # noqa: E402
                                 right_click_loop, status_in_history)
from tests.test_docs_help import add_block, card_lines, hide_native_tips, rest_mouse_on, visible_cards  # noqa: E402
from tests.test_history_list_scheduled import double_click  # noqa: E402
from tests.test_load_state import ENTER, load_state, run_ids  # noqa: E402
from tests.test_loop_container import MANUAL, at_the_same_time, inside, make, python  # noqa: E402
from tests.test_paths_editor_editing import clean, field, flow_file, saved, select_only, settle, taskloom  # noqa: E402
from tests.test_rerun_carries_on import (CHOOSE_ONLY, RUN_ON, RUN_ONLY, do, inputs_window, log_text,  # noqa: E402
                                         plain, run_now, under)
from tests.test_rerun_refusal_seen import right_click_and_choose  # noqa: E402

SAFE = "Safe to repeat"
SAFE_TIP = ("Tick only if doing it twice does no harm: a try that may already have happened is then tried again like "
            "one that did nothing.")
RETRY_BOX = "Retry and timeout"
YES, NO = "Yes", "No"
ONE_ANSWERS = 'Yes does it again; No leaves it as "needs you" and runs the rest; Cancel runs nothing.'
MANY_ANSWERS = 'Yes does them again; No leaves them as "needs you" and runs the rest; Cancel runs nothing.'
PURPLE = (0x8E, 0x44, 0xAD)  # "needs you" on the canvas
ENOUGH = 40  # purple pixels (drawn 3 times larger) that make a border or a line of text in it
HOLD = "hold"  # an answer held until the test lets it go (then 500)
NOWHERE = "http://127.0.0.1:9/orders"  # (a flow only looked at in Properties: never called)


# --- the web API the flows post to ------------------------------------------------------------------------------------

class Shop:
    """The web API (tests/test_api_request.py's Api): a request to `path` with the body `body` is answered with the next
    status planned for them (the last one stays; a body without a plan of its own: the path's, else 200); HOLD waits
    until `released` is set, then answers 500."""

    def __init__(self, api):
        self.api, self.plans, self.lock, self.released = api, {}, threading.Lock(), threading.Event()

    def on(self, path: str, *statuses, body: str | None = None):
        self.plans[(path, body)] = list(statuses)
        self.api.answers[path] = self.answer

    def answer(self, got):
        with self.lock:
            plan = self.plans.get((got["path"], got["body"].decode())) or self.plans.get((got["path"], None)) or [200]
            status = plan.pop(0) if len(plan) > 1 else plan[0]
        if status == HOLD:
            self.released.wait(90)
            status = 500
        return json_answer({"ok": status < 400}, status=status)

    def bodies(self, path: str = "/orders") -> list[str]:
        return [r["body"].decode() for r in self.api.got(path)]

    def count(self) -> int:
        with self.api.lock:
            return len(self.api.requests)

    def what(self, path: str = "/orders") -> str:
        """What a POST to `path` that was not answered may have done, in the editor's words."""
        return f"the POST to {self.api.base}{path} may already have been carried out"


@pytest.fixture
def shop(monkeypatch):
    for name in list(os.environ):  # (the run processes go straight to the API on this computer)
        if name.lower() in PROXY_VARIABLES:
            monkeypatch.delenv(name)
    with serving() as api:
        made = Shop(api)
        try:
            yield made
        finally:
            made.released.set()


# --- the flows --------------------------------------------------------------------------------------------------------

def single_flow(folder: Path, shop: Shop, url: str | None = None) -> Path:
    """manual -> post (POST "order 1" to /orders, or to `url`)."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL,
        "post": request(url or f"{shop.api.base}/orders", text_body("order 1"), method="POST", x=-350, y=0),
    }, ["manual.start -> post.after"])


def loop_flow(folder: Path, shop: Shop, if_one_fails: str, n: int = 3) -> Path:
    """manual -> make (a, b, c) -> each (a Loop, one item at a time); inside it post sends its item to /orders."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "make": make(list(LETTERS[:n])),
        LOOP: {"type": "logic.loop", "config": {at_the_same_time(): 1, "if_one_fails": if_one_fails},
               "ui": {"x": 0, "y": 0}},
        "post": inside(LOOP, request(f"{shop.api.base}/orders", method="POST", x=60, y=110)),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> post.body",
        "post.status -> each.result"])


def now() -> dt.datetime:
    return dt.datetime.now()


def minutes(before: dt.datetime, after: dt.datetime) -> list[str]:
    """Each local hh:mm from `before` to `after`."""
    t, found = before.replace(second=0, microsecond=0), []
    while t <= after:
        found.append(t.strftime("%H:%M"))
        t += dt.timedelta(minutes=1)
    return found


# --- what the editor shows --------------------------------------------------------------------------------------------

def shown_on(tab, block: str) -> str:
    """The text under `block` and what hovering it says."""
    return under(tab, block) + "\n" + plain(tab.scene.nodes[block].footer.toolTip())


def shows_needs_you(tab, block: str, what: str, times: list[str]):
    text, tip = under(tab, block), plain(tab.scene.nodes[block].footer.toolTip())
    assert text.startswith("needs you: "), f"under {block}: {text!r}"
    assert any(f"{what} at {t}" in tip for t in times), f"hovering {block} ({times}): {tip!r}"


def purple(tab, block: str) -> int:
    """How many pixels of `block` as the canvas paints it (drawn 3 times larger; not those of other blocks over it, such
    as the blocks inside a Loop) are in the purple of "needs you"."""
    tab.scene.clearSelection()
    settle()
    rect, scale = tab.scene.nodes[block].sceneBoundingRect(), 3
    image = QImage(math.ceil(rect.width() * scale), math.ceil(rect.height() * scale), QImage.Format_RGBA8888)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    tab.scene.render(painter, QRectF(0, 0, image.width(), image.height()), rect, Qt.IgnoreAspectRatio)
    painter.end()
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.bytesPerLine())
    rgb = rows[:, :image.width() * 4].reshape(image.height(), image.width(), 4)[..., :3].astype(int)
    near = np.abs(rgb - np.array(PURPLE)).max(axis=2) <= 12
    for other, node in tab.scene.nodes.items():
        if other != block and not node.sceneBoundingRect().contains(rect):  # (not the Loop a block is in)
            r = node.sceneBoundingRect().translated(-rect.left(), -rect.top())
            near[max(0, math.floor(r.top() * scale)):max(0, math.ceil(r.bottom() * scale)),
                 max(0, math.floor(r.left() * scale)):max(0, math.ceil(r.right() * scale))] = False
    return int(near.sum())


def safe_box(win) -> tuple[QCheckBox, QLabel | None] | None:
    """Properties' "Safe to repeat" box in "Retry and timeout", with its row's label (None: it shows none)."""
    QApplication.processEvents()
    found = []
    for group in win.properties.widget().findChildren(QGroupBox):
        if group.title() != RETRY_BOX or not group.isVisible():
            continue
        form = group.layout()
        for box in group.findChildren(QCheckBox):
            label = form.labelForField(box) if isinstance(form, QFormLayout) else None
            label = label if isinstance(label, QLabel) else None
            names = {box.text().replace("&", ""), label.text().replace("&", "") if label else ""}
            if SAFE in names and box.isVisible():
                found.append((box, label))
    assert len(found) <= 1, f"{len(found)} boxes {SAFE!r}"
    return found[0] if found else None


def hovering_says(win, qtbot, box: QCheckBox, label: QLabel | None) -> str:
    """What resting the mouse on the box shows: its tooltip (or its label's), or the card it opens."""
    rest_mouse_on(win, box)

    def said():
        tips = [plain(box.toolTip()), plain(label.toolTip()) if label else ""]
        return re.sub(r"\s+", " ", " ".join([*tips, *(" ".join(card_lines(c)) for c in visible_cards(win))]))

    try:
        qtbot.waitUntil(lambda: SAFE_TIP in said(), timeout=3_000)
    except qtbot.TimeoutError:
        pass
    text = said()
    hide_native_tips()
    return text


def click_box(box: QCheckBox):
    """Click the check box where its tick is."""
    QTest.mouseClick(box, Qt.LeftButton, Qt.NoModifier, QPoint(7, box.height() // 2))
    settle()


# --- questions --------------------------------------------------------------------------------------------------------

@contextlib.contextmanager
def answering_in_turn(*answers, seen=lambda: None):
    """Meanwhile, the n-th question the editor asks in a window that waits for its answer is answered answers[n]: the
    button whose text starts with it is clicked (ENTER: the Enter key is pressed; none left: the window is closed).
    Yields the questions asked, each {"text", "buttons": [{"text", "enabled"}], "default": the default button's text,
    "seen": what seen() gave when it was asked}."""
    asked, handled = [], []

    def look():
        window = QApplication.activeModalWidget()
        if window is None or any(window is w for w in handled):
            return
        handled.append(window)
        answer = answers[len(handled) - 1] if len(handled) <= len(answers) else None
        buttons = [b for b in window.findChildren(QAbstractButton) if b.isVisibleTo(window) and b.text()]
        words = [label.text() for label in window.findChildren(QLabel) if label.isVisibleTo(window)]
        default = window.defaultButton() if isinstance(window, QMessageBox) else None
        default = default or next((b for b in buttons if isinstance(b, QPushButton) and b.isDefault()), None)
        asked.append({"text": plain(" ".join(words)),
                      "buttons": [{"text": b.text().replace("&", ""), "enabled": b.isEnabled()} for b in buttons],
                      "default": default.text().replace("&", "") if default is not None else None, "seen": seen()})
        chosen = next((b for b in buttons if answer and answer != ENTER and b.isEnabled()
                       and b.text().replace("&", "").startswith(answer)), None)
        if answer == ENTER:
            QTest.keyClick(window, Qt.Key_Return)
        elif chosen is not None:
            QTest.mouseClick(chosen, Qt.LeftButton)
        elif isinstance(window, QDialog):
            window.reject()
        else:
            window.close()

    timer = QTimer(interval=20)
    timer.timeout.connect(look)
    timer.start()
    try:
        yield asked
    finally:
        timer.stop()


def from_the_loop(win, qtbot, tab, *answers, seen=lambda: None):
    """Right-click the Loop > Run from this block on, with the same inputs; its questions answered `answers` in turn.
    (The run it started, the questions asked.)"""
    with answering_in_turn(*answers, seen=seen) as asked:
        step = right_click_loop(win, qtbot, tab)
    return step, asked


def on_the_block(win, qtbot, tab, block: str, words: str, *answers, seen=lambda: None):
    """Right-click `block` on the canvas and choose the entry that starts with `words`; its questions answered
    `answers` in turn. (The run it started, the questions asked.)"""
    with answering_in_turn(*answers, seen=seen) as asked:
        step = right_click_and_choose(win, qtbot, tab, block, words)
    return step, asked


def carry_on_asked(question: dict, run: int, done: int, total: int, needs_you: int, stopped=0, not_run=0):
    """The carry-on question (RL-17) about the Loop in run `run`, with these counts."""
    text = question["text"]
    assert f"{LOOP} did not finish all its items in run #{run}: {done} of {total} done" in text, text
    said = [int(n) for n in re.findall(r"\b(\d+) needs? you\b", text)]
    assert said == ([needs_you] if needs_you else []), f"needs you: {needs_you}, said: {text}"
    if needs_you:
        assert f"{needs_you} {'needs' if needs_you == 1 else 'need'} you" in text, text
    for count, word in ((stopped, "stopped"), (not_run, "not run")):
        found = [int(c) for c in re.findall(rf"\b(\d+) {word}\b", text)]
        assert found == [count] if count else all(c == 0 for c in found), (word, count, text)


def asks_to_send_again(question: dict, run: int, what: str, times: list[str], items=(None,)):
    """The question before trying again (RL-15), about what may have happened in run `run` in each of `items` (None:
    the block outside a Loop), at one of `times`; its answers Yes, No and Cancel, Cancel the default."""
    text = question["text"]
    buttons = {b["text"] for b in question["buttons"] if b["enabled"]}
    assert {YES, NO, CANCEL} <= buttons, question
    assert question["default"] == CANCEL, question
    if len(items) == 1:
        assert "Send it again?" in text and ONE_ANSWERS in text, text
    else:
        assert f"These may already have happened in run #{run}:" in text, text
        assert "Send them again?" in text and MANY_ANSWERS in text, text
    for k in items:
        if k is None:
            assert any(f"{what} at {t}" in text for t in times) and f"run #{run}" in text, (times, text)
        else:
            assert any(f"Item {k} (post): {what} at {t} (run #{run})." in text for t in times), (k, times, text)


# --- P7, P8: the Safe to repeat box -----------------------------------------------------------------------------------

# P7
@pytest.mark.invariant("RL-14")
def test_safe_to_repeat_is_unticked_on_a_block_from_a_file_without_it_and_on_a_new_block_and_saved_only_when_ticked(
        win, qtbot, tmp_path):
    """P7: post (a POST) in a flow file without the key: its "Safe to repeat" box, in Retry and timeout, is unticked,
    and hovering it says what ticking it does. Ticked, the saved file has safe_to_repeat: true; unticked again, the key
    is gone. A Send Email added from the blocks tree: its box is unticked, and the file holds no key for it."""
    path = flow_file(tmp_path / "flow.yaml", {"post": request(NOWHERE, method="POST")})
    tab = win.open_flow(path)
    select_only(tab, "post")

    shown = safe_box(win)
    assert shown is not None, f"a POST shows no {SAFE!r} box in {RETRY_BOX}"
    box, label = shown
    assert not box.isChecked()
    assert SAFE_TIP in hovering_says(win, qtbot, box, label)

    click_box(box)
    assert win.save(tab)
    assert saved(path)["blocks"]["post"].get("safe_to_repeat") is True
    select_only(tab, "post")
    box, _ = safe_box(win)
    assert box.isChecked()
    click_box(box)
    assert win.save(tab)
    assert "safe_to_repeat" not in saved(path)["blocks"]["post"]

    block = add_block(win, tab, "Send Email")
    shown = safe_box(win)
    assert shown is not None and not shown[0].isChecked(), f"a new Send Email: {shown}"
    assert win.save(tab)
    assert "safe_to_repeat" not in saved(path)["blocks"][block]
    clean(win)


def placed(blocks: dict) -> dict:
    """The blocks in rows of 5, apart."""
    return {name: {**spec, "ui": {"x": (i % 5) * 320, "y": (i // 5) * 260}}
            for i, (name, spec) in enumerate(blocks.items())}


KINDS = {  # P8: every block that may change something outside, and some that do not
    "email": {"type": "email.send", "config": {"to": ["someone@example.com"]}},
    **{f"api_{m.lower()}": request(NOWHERE, method=m) for m in METHODS},
    "update": {"type": "db.run_query", "config": {"sql": "UPDATE orders SET sent = 1"}},
    "select": {"type": "db.run_query", "config": {"sql": "SELECT * FROM orders"}},
    "ssh": {"type": "servers.ssh_command", "config": {"command": "touch done.txt"}},
    "start": {"type": "servers.start_process", "config": {"command": "./serve"}},
    "stop": {"type": "servers.stop_process", "config": {"pid_file": "serve.pid"}},
    "extract": {"type": "servers.remote_extract", "config": {"archive": "a.zip", "destination": "out"}},
    "copy": {"type": "files.copy", "config": {"source": "in/a.csv", "destination": "out/"}},
    "move": {"type": "files.move", "config": {"source": "in/a.csv", "destination": "out/"}},
    "delete": {"type": "files.delete", "config": {"path": "out/a.csv"}},
    "code": python("output = 1", inputs=()),
}
WITH_THE_BOX = {"email", "api_post", "api_put", "api_patch", "api_delete", "update", "ssh", "start", "stop"}


# P8
@pytest.mark.invariant("RL-14")
def test_the_safe_to_repeat_box_shows_only_on_blocks_whose_try_may_have_happened(win, tmp_path):
    """P8: Send Email, API Request with POST, PUT, PATCH or DELETE, Run Query that is not a read, SSH Command, Start and
    Stop Remote Process show the box; API Request with GET, HEAD or OPTIONS, a SELECT, Remote Extract, Python Code and
    Move, Copy and Delete Files (whose tries are counted step by step: reading 2) show none."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", placed(KINDS)))

    shown = set()
    for block in KINDS:
        select_only(tab, block)
        if safe_box(win) is not None:
            shown.add(block)

    assert shown == WITH_THE_BOX, f"missing on {WITH_THE_BOX - shown}, shown on {shown - WITH_THE_BOX}"


# P8
@pytest.mark.invariant("RL-14")
def test_the_safe_to_repeat_box_follows_the_method_chosen_in_api_request(win, tmp_path):
    """P8: an API Request with GET shows no box; Method set to POST in Properties, it shows one; back to GET, none."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", {"call": request(NOWHERE, method="GET")}))
    select_only(tab, "call")
    assert safe_box(win) is None

    try:
        field(win, "Method").setCurrentText("POST")
        settle()
        assert safe_box(win) is not None, "Method POST: no box"

        field(win, "Method").setCurrentText("GET")
        settle()
        assert safe_box(win) is None, "Method GET again: the box is still there"
    finally:
        clean(win)  # (closing the window must not ask to save the change, also when this fails)


# WP5's part of S9
@pytest.mark.invariant("RL-16")
def test_api_requests_timeout_says_it_waits_60_s_for_an_answer_when_none_is_set(win, tmp_path):
    """The design contract's WP5 part of S9: API Request's Timeout, left empty, reads "60 s without an answer, e.g.
    5m"; another block's still reads "none, e.g. 20m"."""
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", placed({
        "call": request(NOWHERE, method="GET"), "code": python("output = 1", inputs=())})))

    select_only(tab, "call")
    assert field(win, "Timeout").placeholderText() == "60 s without an answer, e.g. 5m"
    select_only(tab, "code")
    assert field(win, "Timeout").placeholderText() == "none, e.g. 20m"


# --- Q2: needs you on the canvas and in Run history -------------------------------------------------------------------

# Q2
@pytest.mark.invariant("RL-15")
def test_a_post_left_unanswered_shows_needs_you_in_purple_on_the_canvas_and_from_run_history_and_the_run_stays_failed(
        win, qtbot, tmp_path, shop):
    """Q2: the API answers post 500 (it may have done it). Under post: "needs you: ..." in purple, hovering it what
    may have happened and when; the run is "failed" in Run history, and `taskloom run` of the flow exits 1 as before.
    After a run that works, double-clicking the first one in Run history shows post as needing you again."""
    shop.on("/orders", 500)
    path = single_flow(tmp_path, shop)
    tab = win.open_flow(path)

    before = now()
    first = run_now(win, qtbot, tab)
    after = now()

    assert first.status == "failed" and status_in_history(win, qtbot, first.run) == "failed", first
    shows_needs_you(tab, "post", shop.what(), minutes(before, after))
    assert purple(tab, "post") >= ENOUGH, "post is not painted in the purple of needs you"
    assert taskloom(win, "run", path, cwd=tmp_path).returncode == 1

    shop.on("/orders", 200)
    assert run_now(win, qtbot, tab).status == "success"
    double_click(win, first.run)
    settle()
    shows_needs_you(tab, "post", shop.what(), minutes(before, after))
    assert purple(tab, "post") >= ENOUGH


# Q2
@pytest.mark.invariant("RL-15")
def test_an_item_left_unanswered_shows_needs_you_on_its_loop_in_purple_and_on_the_block_inside_also_from_run_history(
        win, qtbot, tmp_path, shop):
    """Q2: go on with the others; item 2's POST is answered 500. The Loop needs you (purple); under post, the item that
    needs you is counted with "!" ("! 1", beside "✓ 2"); the run is "failed". After a run that works,
    double-clicking the first one in Run history shows it so again."""
    shop.on("/orders", 500, 200, body="b")
    tab = win.open_flow(loop_flow(tmp_path, shop, GO_ON))

    first = run_now(win, qtbot, tab)

    assert first.status == "failed" and status_in_history(win, qtbot, first.run) == "failed", first
    assert shop.bodies() == ["a", "b", "c"]

    def shows_it():
        assert tab.scene.nodes[LOOP].status == "needs you", (tab.scene.nodes[LOOP].status, under(tab, LOOP))
        assert "! 1" in under(tab, "post") and "✓ 2" in under(tab, "post"), under(tab, "post")
        assert purple(tab, LOOP) >= ENOUGH, "the Loop is not painted in the purple of needs you"

    shows_it()
    assert run_now(win, qtbot, tab).status == "success"
    double_click(win, first.run)
    settle()
    shows_it()


# --- Q4: a secret in what may have happened ---------------------------------------------------------------------------

# Q4
@pytest.mark.invariant("RL-15")
def test_a_secret_in_the_url_shows_as_stars_in_the_log_on_the_canvas_in_run_history_and_in_the_question(
        win, qtbot, tmp_path, shop):
    """Q4 (CR-5): post's URL ends with {{secret:HOOK.token}}; the API answers 500. What may have happened names the URL
    with *** for the token in the Log, under post, in Run history and in the question Run only asks (then Cancel);
    the token itself is in none of them, though the API got it."""
    token = secret("hook")
    win.home.set_secret("HOOK.token", token)
    shop.on(f"/hooks/{token}", 500)
    tab = win.open_flow(single_flow(tmp_path, shop, url=f"{shop.api.base}/hooks/{{{{secret:HOOK.token}}}}"))
    hidden = shop.what("/hooks/***")

    first = run_now(win, qtbot, tab)

    assert first.status == "failed" and len(shop.api.got(f"/hooks/{token}")) == 1
    log = log_text(win)
    assert f"needs you: {hidden}" in log and token not in log, log[-3000:]
    assert hidden in shown_on(tab, "post") and token not in shown_on(tab, "post"), shown_on(tab, "post")

    step, asked = on_the_block(win, qtbot, tab, "post", RUN_ONLY, CANCEL)

    assert len(asked) == 1, asked
    assert hidden in asked[0]["text"] and token not in asked[0]["text"], asked
    assert step.run is None, step
    double_click(win, first.run)
    settle()
    assert hidden in shown_on(tab, "post") and token not in shown_on(tab, "post"), shown_on(tab, "post")


# --- Q5: after a crash ------------------------------------------------------------------------------------------------

# Q5
@pytest.mark.invariant("RL-15")
def test_after_a_crash_while_post_waits_for_its_answer_load_run_state_shows_it_needs_you(win, qtbot, tmp_path, shop):
    """Q5: the run process dies while post waits for the API's answer. Loaded with Load run state, post shows "needs
    you", what may have happened and when (kept on disk)."""
    shop.on("/orders", HOLD)
    tab = win.open_flow(single_flow(tmp_path, shop))

    before = now()
    died = crash(win, qtbot, tab, lambda: len(shop.bodies()) == 1)
    after = now()
    shop.released.set()
    load_state(win, qtbot, died.run)

    shows_needs_you(tab, "post", shop.what(), minutes(before, after))


# Q5
@pytest.mark.invariant("RL-15")
def test_after_a_crash_in_a_loop_the_items_that_may_have_happened_are_counted_and_named_as_needing_you(
        win, qtbot, tmp_path, shop):
    """Q5: go on with the others; item 1's POST is answered 500, and the run process dies while item 2's waits for its
    answer. Loaded with Load run state, Run from this block on on the Loop counts 2 that need you (0 of 3 done, 1 not
    run); Carry on asks about items 1 and 2; Cancel: nothing is sent."""
    shop.on("/orders", 500, body="a")
    shop.on("/orders", HOLD, body="b")
    tab = win.open_flow(loop_flow(tmp_path, shop, GO_ON))

    before = now()
    died = crash(win, qtbot, tab, lambda: shop.bodies() == ["a", "b"])
    after = now()
    shop.released.set()
    load_state(win, qtbot, died.run)
    sent = shop.count()

    step, asked = from_the_loop(win, qtbot, tab, CARRY_ON, CANCEL, seen=shop.count)

    assert len(asked) == 2, asked
    carry_on_asked(asked[0], died.run, 0, 3, needs_you=2, not_run=1)
    asks_to_send_again(asked[1], died.run, shop.what(), minutes(before, after), items=(1, 2))
    assert step.run is None and shop.count() == sent, step


# --- Q7: Stop while sending -------------------------------------------------------------------------------------------

# Q7
@pytest.mark.invariant("RL-15")
def test_stop_while_an_item_posts_shows_it_stopped_and_carrying_on_asks_before_posting_it_again(
        win, qtbot, tmp_path, shop):
    """Q7: stop if one fails; Stop is pressed while item 2's POST waits for its answer. Run from this block on on the
    Loop counts item 2 as stopped (1 of 3 done, 1 stopped, 1 not run); Carry on asks first about item 2, before
    anything is sent; Yes sends b again, then c."""
    shop.on("/orders", HOLD, 200, body="b")
    tab = win.open_flow(loop_flow(tmp_path, shop, STOP))

    def stop_while_b_waits():
        win.run_flow(tab)
        qtbot.waitUntil(lambda: shop.bodies() == ["a", "b"], timeout=60_000)
        qtbot.wait(1000)
        win.stop_action.trigger()  # Stop (Shift+F5)

    before = now()
    stopped = do(win, qtbot, tab, stop_while_b_waits)
    after = now()
    assert stopped.run is not None and stopped.status != "success", stopped
    sent = shop.count()

    step, asked = from_the_loop(win, qtbot, tab, CARRY_ON, YES, seen=shop.count)

    assert len(asked) == 2, asked
    carry_on_asked(asked[0], stopped.run, 1, 3, needs_you=0, stopped=1, not_run=1)
    asks_to_send_again(asked[1], stopped.run, shop.what(), minutes(before, after), items=(2,))
    assert asked[1]["seen"] == sent, "something was sent before the answer"
    assert step.status == "success" and shop.bodies()[sent:] == ["b", "c"], (step, shop.bodies())


# --- R1 to R4: the question before trying again by hand ---------------------------------------------------------------

# R1
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("answer", [YES, NO])
def test_carrying_on_a_loop_asks_once_naming_the_item_that_needs_you_yes_sends_it_again_no_leaves_it(
        win, qtbot, tmp_path, shop, answer):
    """R1: stop if one fails; item 2's POST is answered 500 (needs you), item 3 does not run. Run from this block on on
    the Loop counts 1 that needs you; Carry on asks once, naming item 2, what may have happened, when and in which run,
    before anything is sent. Yes: b is sent again, then c. No: only c is sent, and item 2 still needs you."""
    shop.on("/orders", 500, 200, body="b")
    tab = win.open_flow(loop_flow(tmp_path, shop, STOP))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "failed" and shop.bodies() == ["a", "b"], (first, shop.bodies())

    step, asked = from_the_loop(win, qtbot, tab, CARRY_ON, answer, seen=shop.count)

    assert len(asked) == 2, asked
    carry_on_asked(asked[0], first.run, 1, 3, needs_you=1, not_run=1)
    asks_to_send_again(asked[1], first.run, shop.what(), minutes(before, after), items=(2,))
    assert asked[1]["seen"] == 2, "something was sent before the answer"
    if answer == YES:
        assert step.status == "success" and shop.bodies()[2:] == ["b", "c"], (step, shop.bodies())
    else:
        assert step.status != "success" and shop.bodies()[2:] == ["c"], (step, shop.bodies())
        assert tab.scene.nodes[LOOP].status == "needs you", (tab.scene.nodes[LOOP].status, under(tab, LOOP))


# R2
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("answer", [YES, NO])
def test_run_all_again_asks_before_anything_runs_naming_every_item_that_needs_you(win, qtbot, tmp_path, shop, answer):
    """R2: go on with the others; items 1 and 3 are answered 500 (they need you). Run all again asks one question
    naming both, before anything is sent. Yes: a, b and c are sent again. No: only b is."""
    shop.on("/orders", 500, 200, body="a")
    shop.on("/orders", 500, 200, body="c")
    tab = win.open_flow(loop_flow(tmp_path, shop, GO_ON))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "failed" and shop.bodies() == ["a", "b", "c"], (first, shop.bodies())

    step, asked = from_the_loop(win, qtbot, tab, RUN_ALL, answer, seen=shop.count)

    assert len(asked) == 2, asked
    carry_on_asked(asked[0], first.run, 1, 3, needs_you=2)
    asks_to_send_again(asked[1], first.run, shop.what(), minutes(before, after), items=(1, 3))
    assert asked[1]["seen"] == 3, "something was sent before the answer"
    assert step.run is not None, step
    assert shop.bodies()[3:] == (["a", "b", "c"] if answer == YES else ["b"]), shop.bodies()


# R3
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("words", [RUN_ONLY, RUN_ON, CHOOSE_ONLY])
def test_running_a_block_that_needs_you_again_by_hand_asks_first_and_yes_sends_it_again(
        win, qtbot, tmp_path, shop, monkeypatch, words):
    """R3: post (outside any Loop) was answered 500. Run only this block, or Run from this block on (with the same
    inputs, or inputs you choose), asks first, naming what may have happened, when and in which run; nothing is sent
    before the answer; Yes sends it again."""
    shop.on("/orders", 500, 200)
    tab = win.open_flow(single_flow(tmp_path, shop))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "failed" and shop.count() == 1, first
    if words == CHOOSE_ONLY:
        inputs_window(monkeypatch)  # (Run pressed in it)

    step, asked = on_the_block(win, qtbot, tab, "post", words, YES, seen=shop.count)

    assert len(asked) == 1, asked
    asks_to_send_again(asked[0], first.run, shop.what(), minutes(before, after))
    assert asked[0]["seen"] == 1, "something was sent before the answer"
    assert step.status == "success" and shop.count() == 2, step


# R4
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("how", [CANCEL, ENTER], ids=["cancel", "enter"])
def test_cancel_in_the_question_before_trying_again_runs_nothing(win, qtbot, tmp_path, shop, how):
    """R4: post was answered 500. Run only this block asks; Cancel (clicked, or Enter, Cancel being the default): no
    run starts, none is recorded, nothing is sent."""
    shop.on("/orders", 500)
    tab = win.open_flow(single_flow(tmp_path, shop))
    first = run_now(win, qtbot, tab)
    assert first.status == "failed", first
    runs, sent = run_ids(win), shop.count()

    step, asked = on_the_block(win, qtbot, tab, "post", RUN_ONLY, how)

    assert len(asked) == 1 and asked[0]["default"] == CANCEL, asked
    assert step.run is None, step
    qtbot.wait(1000)  # (a run started late would have begun by now)
    assert run_ids(win) == runs and shop.count() == sent and not tab.running


# --- R6: no question --------------------------------------------------------------------------------------------------

# R6
@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("case", ["nothing done", "part done", "safe to repeat"])
def test_a_block_whose_try_did_nothing_or_part_or_that_is_safe_to_repeat_runs_again_without_a_question(
        win, qtbot, tmp_path, shop, case):
    """R6: beside lost (a POST answered 500, which asks first when run again), the block `again`: a POST answered 503
    (nothing done); or Copy Files of 5 files whose third cannot be written (part done: 1.csv and 2.csv copied); or a
    POST answered 500 whose Safe to repeat box is then ticked. Run only this block on `again` asks nothing and runs."""
    shop.on("/lost", 500)
    blocks = {"manual": MANUAL, "lost": request(f"{shop.api.base}/lost", text_body("x"), method="POST", x=-350, y=260)}
    source, target = tmp_path / "in", tmp_path / "out"
    if case == "nothing done":
        shop.on("/declined", 503, 200)
        blocks["again"] = request(f"{shop.api.base}/declined", text_body("y"), method="POST", x=-350, y=0)
    elif case == "part done":
        source.mkdir()
        for k in range(1, 6):
            (source / f"{k}.csv").write_text(f"id\n{k}\n", encoding="utf-8")
        (target / "3.csv").mkdir(parents=True)  # (a folder where 3.csv goes: it cannot be written)
        (target / "3.csv" / "keep.txt").write_text("", encoding="utf-8")
        blocks["again"] = {"type": "files.copy", "config": {"source": f"{source.as_posix()}/*.csv",
                                                            "destination": f"{target.as_posix()}/"},
                           "ui": {"x": -350, "y": 0}}
    else:
        shop.on("/safe", 500, 200)
        blocks["again"] = request(f"{shop.api.base}/safe", text_body("z"), method="POST", x=-350, y=0)
    tab = win.open_flow(flow_file(tmp_path / "flow.yaml", blocks,
                                  ["manual.start -> lost.after", "manual.start -> again.after"]))
    first = run_now(win, qtbot, tab)
    assert first.status == "failed", first
    log = log_text(win)  # (of the whole run: no block is chosen yet)

    none, asked = on_the_block(win, qtbot, tab, "lost", RUN_ONLY, CANCEL)
    assert len(asked) == 1 and none.run is None, (asked, none)  # (lost asks: the question is there)
    if case == "part done":
        assert "part done: 1.csv and 2.csv copied" in log, log[-3000:]
        shutil.rmtree(target / "3.csv")
    elif case == "safe to repeat":
        select_only(tab, "again")
        shown = safe_box(win)
        assert shown is not None, f"no {SAFE!r} box"
        click_box(shown[0])

    step, asked = on_the_block(win, qtbot, tab, "again", RUN_ONLY, CANCEL)

    assert asked == [], f"{case}: it asked {asked}"
    assert step.status == "success", step
    if case == "part done":
        assert sorted(p.name for p in target.iterdir()) == [f"{k}.csv" for k in range(1, 6)]
    else:
        assert len(shop.api.got("/declined" if case == "nothing done" else "/safe")) == 2
