"""Stage 7b, gate 6: an SSH Command past its Timeout, a run by hand of a Send Email moved out of its Loop, and running
from a block outside a Loop that gives to a block inside it (docs/promises/outcomes.yaml RL-13 and RL-15,
docs/promises/reruns.yaml RR-8), checked where outcomes' mutation run found the tests silent.

An SSH Command still running at its Timeout is stopped there: it needs you (its command may have run), even when the
command would have ended soon after. A Send Email moved out of its Loop, run on its own with the inputs of a run in
which one of the Loop's items may have sent its email, sends its own email unasked: the Loop does not run, so that
item's email is not sent again. Running from a block outside a Loop that gives to a block inside it runs the Loop too
(the guide: "that block and every block after it run"; "Blocks outside may connect into blocks inside: the Loop
starts once they are done").

Through `taskloom run` only (with --json-events, --only, --from and --inputs-from), with the SSH server of
tests/test_outcomes_blocks.py (its commands answered by the test) and the mail server of tests/test_outcomes_hand.py
(each connection does what its plan says: "ok" takes the message, "drop" takes it and closes without an answer)."""

import pytest
import test_outcomes_hand
from test_group_modes import LOOP, MANUAL, python, write_flow
from test_outcomes_hand import EACH, EXIT_FAILED, EXIT_OK, cli, dropped_run, mail_loop_flow, send_block

from tests.test_error_kinds import alone, run, shown
from tests.test_error_kinds import write_flow as write_alone
from tests.test_outcomes_blocks import LOAD, SSH_WORK, on_appserver, remote
from tests.test_reliable_io_errors_mutants import finished

mailer = test_outcomes_hand.mailer


@pytest.mark.invariant("RL-13")
def test_an_ssh_command_still_running_at_its_timeout_is_stopped_there_and_needs_you_though_it_would_end_soon_after(
        env):
    """RL-13: SSH Command with a Timeout of 1 s runs a command the server answers 2 s after it went (exit code 0). At
    1 s the block stops waiting for it: it needs you (the command went, so it may have run) with the error "timed out
    after 1 s", and the run fails. It does not wait on for the answer and end as worked. (The answer comes at least
    0.95 s after the Timeout's stop; a block that does not stop at its Timeout is given 2 s more to end.)"""
    def answer(server, command):
        server.released.wait(2.0)  # still running at the Timeout; done 2 s after it went
        return 0, "loaded\n"

    with remote(env, answer) as server:
        r = run(env, write_alone(env, alone(on_appserver(SSH_WORK["SSH Command"][0]), timeout="1s")), timeout=60)
        assert server.commands == [LOAD], shown(r)
    assert r.code == EXIT_FAILED, shown(r)
    assert (finished(r)["status"], finished(r)["error"]) == ("needs you", "TimeoutError: timed out after 1 s"), shown(r)


@pytest.mark.invariant("RL-15")
def test_running_only_a_send_email_moved_out_of_its_loop_sends_unasked_after_an_item_of_the_loop_may_have_sent(
        env, mailer):
    """RL-15: in the Loop each, send emails "Report a", "Report b" and "Report c", one item at a time; the mail server
    takes "Report b" and closes without an answer, so item 2's email may have been sent. Then send is moved out of the
    Loop, to send "Summary" on its own after the start. `taskloom run --only send --inputs-from` that run asks nothing:
    the Loop takes no part, so nothing of item 2 is done again. "Summary" is sent, and the run works."""
    flow = mail_loop_flow(env.root, ["Report a", "Report b", "Report c"])
    failed_run, _, _ = dropped_run(env, mailer, flow, ["ok", "drop"])
    assert mailer.taken == ["Report a", "Report b"]
    write_flow(env.root, {
        "manual": MANUAL, "make": python("output = ['Report a', 'Report b', 'Report c']", inputs=(), x=-600),
        EACH: {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "work": python("output = item", inputs=("item",), inside=EACH, y=100),
        "send": send_block(subject="Summary"),
    }, ["manual.start -> make.after", "make.output -> each.items", "each.item -> work.item",
        "work.output -> each.result", "manual.start -> send.after"])

    cli(env, flow, "--only", "send", "--inputs-from", failed_run, code=EXIT_OK)

    assert mailer.taken == ["Report a", "Report b", "Summary"]
    assert env.block_status(env.last_run()[0]) == {"send": "success"}


@pytest.mark.invariant("RR-8")
def test_running_from_a_block_outside_a_loop_that_gives_to_a_block_inside_it_runs_the_loop_again(env):
    """RR-8 (and the guide: Run from this block on runs "that block and every block after it"; "Blocks outside may
    connect into blocks inside: the Loop starts once they are done"): tag reads tag.txt and gives it to work, inside
    the Loop each over a and b; work writes out_<item>.txt as "<item>-<tag>". After a run with tag.txt "one", tag.txt
    becomes "two", and `taskloom run --from tag --inputs-from` that run runs tag, then the Loop: both files say "two"."""
    flow = write_flow(env.root, {
        "manual": MANUAL, "make": python("output = ['a', 'b']", inputs=(), x=-600),
        "tag": python("output = open('tag.txt', encoding='utf-8').read()", inputs=(), x=-600, y=200),
        EACH: {"type": LOOP, "config": {"at_the_same_time": 1}, "ui": {"x": -300, "y": 0}},
        "work": python("open(f'out_{item}.txt', 'w', encoding='utf-8').write(f'{item}-{base}')\noutput = item",
                       inputs=("item", "base"), inside=EACH, y=100),
    }, ["manual.start -> make.after", "manual.start -> tag.after", "make.output -> each.items",
        "each.item -> work.item", "tag.output -> work.base", "work.output -> each.result"])
    (env.root / "tag.txt").write_text("one", encoding="utf-8")
    cli(env, flow, code=EXIT_OK)
    first = env.last_run()[0]
    assert [(env.root / f"out_{i}.txt").read_text(encoding="utf-8") for i in "ab"] == ["a-one", "b-one"]
    (env.root / "tag.txt").write_text("two", encoding="utf-8")

    cli(env, flow, "--from", "tag", "--inputs-from", first, code=EXIT_OK)

    assert [(env.root / f"out_{i}.txt").read_text(encoding="utf-8") for i in "ab"] == ["a-two", "b-two"]
    status = env.block_status(env.last_run()[0])
    assert (status.get("tag"), status.get(EACH)) == ("success", "success"), status
