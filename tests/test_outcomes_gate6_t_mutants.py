"""Stage 7b, gate 6: the question before running again what may already have happened, when the blocks it names have
verbs of their own, and a Loop's item holding a password in a set, a frozenset, as a dict's key, or as bytes (which
the run cannot write as ***; docs/promises/outcomes.yaml RL-15, docs/promises/reliable-io.yaml RL-17), checked where
outcomes' mutation runs found the tests silent or silent on some hash seeds only.

The question: through the real editor window (the `win` fixture: offscreen, a temporary Taskloom folder; each run a real
runner process), started with two blocks of the blocks folder whose work may already have happened when they fail:
Post (the verb of its question "Post") and Charge ("Charge"). Right-clicks on the canvas, the question answered by a
click. The design contract (its reading 7): one entry asks with its block's verb; several ask "Send them again?" when
every one is a send, otherwise "Run them again?".

The Loop: through the engine's run (engine.run_flow, as tests/test_group_modes.py calls it, on its fake clock), with
tests/test_outcomes_engine.py's test.outside ("nothing" did nothing and failed). What Run from this block on asks of a
Loop, and what hovering it names as not kept in a loaded run, are read from a run's folder as the editor reads them
(engine.unfinished_items, engine.not_kept)."""

import os

import pytest
from test_group_modes import MANUAL, home_of, plan, python, starts, write_flow
from test_outcomes_engine import ITEMS_IN, loop, outside, run_outside
from test_outcomes_reliable_io_mutants import PASSWORD, asked, counted, named_not_kept

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskloom.config import Home  # noqa: E402
from tests.test_carry_on import CANCEL  # noqa: E402
from tests.test_loop_container import python as placed_python  # noqa: E402
from tests.test_outcomes_editor import MANY_ANSWERS, minutes, now, on_the_block  # noqa: E402
from tests.test_outcomes_editor_mutants import names, the_question  # noqa: E402
from tests.test_paths_editor_editing import flow_file  # noqa: E402
from tests.test_rerun_carries_on import RUN_ON, run_now  # noqa: E402

# --- the question's verb when the blocks it names have verbs of their own --------------------------------------------

POSTED = "the letter may already have been posted"
CHARGED = "the card may already have been charged"

VERB_BLOCKS = f'''
from taskloom import Block
from taskloom.engine import Failed


class Post(Block):
    type_id = "test.post"
    title = "Post"
    description = "Posts a letter; it may have been posted when it fails. Asked again: Post it again?"
    again_verb = "Post"

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx):
        ctx.began_sending({POSTED!r})
        raise Failed("the post office gave no receipt")


class Charge(Block):
    type_id = "test.charge"
    title = "Charge"
    description = "Charges a card; it may have been charged when it fails. Asked again: Charge it again?"
    again_verb = "Charge"

    @classmethod
    def changes_outside(cls, config) -> bool:
        return True

    def run(self, ctx):
        ctx.began_sending({CHARGED!r})
        raise Failed("the bank gave no answer")
'''


@pytest.fixture
def verbs_win(tmp_path, request):
    """The editor, started with Post and Charge in its blocks folder (it finds your blocks when it starts)."""
    folder = Home(tmp_path / "home").blocks_dir
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "verbs.py").write_text(VERB_BLOCKS, encoding="utf-8")
    return request.getfixturevalue("win")


def post_and_charge_flow(folder):
    """manual -> first (Python Code) -> post (Post) and charge (Charge)."""
    return flow_file(folder / "flow.yaml", {
        "manual": MANUAL, "first": placed_python("output = 1", inputs=(), x=-450, y=0),
        "post": {"type": "test.post", "ui": {"x": -100, "y": -150}},
        "charge": {"type": "test.charge", "ui": {"x": -100, "y": 150}},
    }, ["manual.start -> first.after", "first.done -> post.after", "first.done -> charge.after"])


@pytest.mark.invariant("RL-15")
def test_two_blocks_with_verbs_of_their_own_that_need_you_are_asked_about_with_run_them_again(
        verbs_win, qtbot, tmp_path):
    """RL-15 (the design contract's reading 7): post (a Post, its question's verb "Post") and charge (a Charge, its
    verb "Charge") each began its work and then failed: both need you. Run from this block on, on first (before
    both), asks one question naming both: "These may already have happened in run #N:", then a line each; and, as not
    every one is a send, "Run them again?", neither block's own verb, whichever of them comes first. Cancel: nothing
    runs."""
    win = verbs_win
    tab = win.open_flow(post_and_charge_flow(tmp_path))
    before = now()
    first = run_now(win, qtbot, tab)
    after = now()
    assert first.status == "failed", first

    step, questions = on_the_block(win, qtbot, tab, "first", RUN_ON, CANCEL, seen=the_question(win))

    assert len(questions) == 1 and questions[0]["seen"], questions
    shown, times = questions[0]["seen"], minutes(before, after)
    header, *lines = shown["text"].split("\n")
    assert header == f"These may already have happened in run #{first.run}:", shown["text"]
    named = {block for block, what in (("post", POSTED), ("charge", CHARGED))
             for line in lines if names(line, block, what, first.run, times)}
    assert len(lines) == 2 and named == {"post", "charge"}, shown["text"]
    assert shown["informative"] == f"Run them again? {MANY_ANSWERS}", shown["informative"]
    assert step.run is None, step


# --- a Loop's item holding a password in a set, a frozenset, as a dict's key, or as bytes ----------------------------

IN_A_SET = "{'app', secret('app.pw')}"
IN_A_FROZENSET = "frozenset({'app', secret('app.pw')})"
AS_A_KEY = "{secret('app.pw'): 'ana'}"
AS_BYTES = "secret('app.pw').encode()"  # (the run cannot write a password in bytes as ***)


def unwritable_logins_flow(folder, password_to: str, login: str = IN_A_SET):
    """As tests/test_outcomes_gate6_q_mutants.py's pair_logins_flow, but the login to `password_to` is `login` (Python
    code holding the stored password app.pw); the other None."""
    home_of(folder).set_secret("app.pw", PASSWORD)
    login = {"a": "None", "b": "None", password_to: login}
    return write_flow(folder, {
        "manual": MANUAL,
        "make": python(f"output = [{{'to': 'a', 'login': {login['a']}}}, {{'to': 'b', 'login': {login['b']}}}]",
                       inputs=(), x=-600),
        "each": loop(mode="G"),
        "who": python("output = input['to']", y=100, inside="each"),
        "send": outside("send", x=300, y=100, inside="each"),
    }, [*ITEMS_IN, "each.item -> who.input", "who.output -> send.input", "send.output -> each.result"])


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_failed_item_holds_a_password_as_bytes_is_asked_about_as_any_other(tmp_path):
    """RL-17: a Loop over a list of logins, going on with the others; item b's login is a stored password as bytes,
    which the run cannot write as ***, and its send did nothing and failed; item a's worked. Run from this block on,
    on the Loop, asks whether to carry on (1 of 2 done, 1 failed), and hovering the Loop names no `__items__` as not
    kept: the password of the item that failed is no reason to lose what the Loop kept of its items."""
    flow = unwritable_logins_flow(tmp_path, password_to="b", login=AS_BYTES)
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_item_that_worked_holds_a_password_in_a_set_is_asked_about_as_any_other(tmp_path):
    """RL-17: as above, but item a's login is a set holding the stored password, and item a worked. Run from this
    block on, on the Loop, asks whether to carry on (1 of 2 done, 1 failed), and hovering the Loop names no
    `__items__` as not kept, as when the password is inside a pair (tests/test_outcomes_gate6_q_mutants.py,
    test_a_loop_whose_item_that_worked_holds_a_password_in_a_pair_is_asked_about_as_any_other)."""
    flow = unwritable_logins_flow(tmp_path, password_to="a")
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_item_that_worked_holds_a_password_in_a_frozenset_is_asked_about_as_any_other(tmp_path):
    """RL-17: as above, but item a's login is a frozenset (not a set to Python) holding the stored password, and item
    a worked. Run from this block on, on the Loop, asks whether to carry on (1 of 2 done, 1 failed), and hovering the
    Loop names no `__items__` as not kept."""
    flow = unwritable_logins_flow(tmp_path, password_to="a", login=IN_A_FROZENSET)
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)


@pytest.mark.invariant("RL-17")
def test_a_loop_whose_item_that_worked_holds_a_password_as_a_key_is_asked_about_as_any_other(tmp_path):
    """RL-17: as above, but item a's login is a dict whose key is the stored password ({password: "ana"}), and item a
    worked. Run from this block on, on the Loop, asks whether to carry on (1 of 2 done, 1 failed), and hovering the
    Loop names no `__items__` as not kept."""
    flow = unwritable_logins_flow(tmp_path, password_to="a", login=AS_A_KEY)
    plan(tmp_path, {"send/b": ["nothing"]})

    first = run_outside(tmp_path, flow)

    assert first.status == "failed" and starts(tmp_path) == ["send/a", "send/b"]
    assert asked(tmp_path, first) == counted(done=1, failed=1)
    assert "__items__" not in named_not_kept(tmp_path, first), named_not_kept(tmp_path, first)
