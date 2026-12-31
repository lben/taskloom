"""What a run keeps on disk (what each block got and gave, each item's record, a Session's cookies, how far a block that
changes something outside got) is always whole: whoever reads it finds the record as it was or as it is now, never half
of one; also after the computer was switched off or the disk filled up half-way through writing it, and beside a
program that keeps the file open (Windows does not let such a file be replaced). Running from such a run carries on
from what was kept, and asks before doing again what may already have happened (docs/promises/reliable-io.yaml RL-8 and
RL-17, docs/promises/outcomes.yaml RL-15).

Each test stops the write of one record half-way (halfway: half of its bytes are written, whatever name it is written
under first), by events, never by a pause: then something else reads, the process ends, or the disk is full. The flows
and their test blocks are those of tests/test_group_modes.py and tests/test_outcomes_engine.py."""

import errno
import json
import os
import pickle
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fakeclock import FakeClock
from test_group_modes import (WATCHDOG, go, home_of, in_background, loop_flow, plan, python, run, runs_of, starts,
                              wait_for, write_flow)
from test_group_resume import ITEM_RESULTS, STATUS
from test_outcomes_engine import ITEMS_IN, items_of, loop, outside, run_outside, with_outside

from taskloom import engine

RECORDS = ("outputs.pickle", "inputs.pickle", "cookies.pickle", "outcome.json")
HERE = Path(__file__).resolve().parent
KILLED = 9  # how the process of a run that ends half-way through a write exits


def record_of(path: Path) -> str:
    """Which record of a run a file being written is for, as its place in the run's folder ("each/outputs.pickle",
    "each/items/1/send/outcome.json"), whatever name it has while it is written; "" for any other file."""
    name = next((name for name in RECORDS if path.name.startswith(name)), None)
    if name is None or "runs" not in path.parts:
        return ""
    last = len(path.parts) - path.parts[::-1].index("runs")  # (after runs: the run's number)
    return "/".join((*path.parts[last + 1:-1], name))


def halfway(patch, then, begun: bool = True):
    """From now on, each time a record of a run (record_of) is written, then(its place, its number: the how-manieth
    writing of it) is called with half of it written (not `begun`: with nothing, before there is a file for it)."""
    counts, counting = {}, threading.Lock()

    def halved(whole):
        def write(self, data, *args, **kw):
            if record := record_of(self):
                with counting:
                    counts[record] = number = counts.get(record, 0) + 1
                if begun:
                    whole(self, data[:len(data) // 2], *args, **kw)
                then(record, number)
            return whole(self, data, *args, **kw)
        return write

    patch.setattr(Path, "write_bytes", halved(Path.write_bytes))
    patch.setattr(Path, "write_text", halved(Path.write_text))


def run_and_die(folder: str, record: str, number: str):
    """In a process of its own (dies_writing): run the flow of the test's folder; the process ends, as when the
    computer is switched off, half-way through writing `record` for the `number`th time."""
    halfway(pytest.MonkeyPatch(),
            lambda place, n: os._exit(KILLED) if (place, n) == (record, int(number)) else None)
    run_outside(Path(folder), Path(folder) / "flow.yaml")


def dies_writing(folder: Path, record: str, number: int):
    """Run #1 of the test's flow, whose process ends half-way through writing `record` for the `number`th time."""
    with_outside(folder)
    code = f"import sys; sys.path[:0] = {[str(HERE), str(HERE.parent)]!r}\n" \
           "import test_run_records_whole as t; t.run_and_die(*sys.argv[1:])"
    ended = subprocess.run([sys.executable, "-c", code, str(folder), record, str(number)], cwd=folder,
                           capture_output=True, text=True, timeout=120)
    assert ended.returncode == KILLED, f"it was to end while writing {record}: {ended.stdout}{ended.stderr}"


def disk_full(record: str, number: int):
    """For halfway: the disk is full half-way through writing `record` for the `number`th time."""
    def then(place, n):
        if (place, n) == (record, number):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
    return then


def kept(folder: Path, place: str, run_id: int = 1) -> dict:
    return pickle.loads((home_of(folder).runs_dir / str(run_id) / place).read_bytes())


def ends(out: list, thread: threading.Thread, cancel: threading.Event):
    """What the run in the background (in_background) ended with, soon; one that hangs is stopped."""
    thread.join(20)
    hangs = thread.is_alive()
    cancel.set()
    thread.join(WATCHDOG)
    assert not hangs, "the run hung until it was stopped"
    return out[0]


# --- Stop, while an item waits for its block's own Retry ------------------------------------------------------------

class LateClock(FakeClock):
    """The fake clock, whose waits end at Stop alone, and then only once the test lets them (let_go), or a second and a
    half later: as on a busy computer, where the thread of an item that waited goes on that late."""

    def __init__(self):
        super().__init__()
        self.let_go = threading.Event()

    def wait(self, event: threading.Event, seconds: float) -> bool:
        event.wait(WATCHDOG)
        self.let_go.wait(1.5)
        return True


def stopped_while_item_1_waits(folder: Path, clock: LateClock):
    """Run #1 of a Loop over 2 items, one at a time: item 1's block fails and its own Retry waits a minute,
    giving its place to item 2 (held); then Stop is pressed. (its thread, what it ends with: in_background)."""
    flow = loop_flow(folder, ["i1", "i2"], retry={"policy": "fixed", "delay": "1m", "max_attempts": 2})
    plan(folder, {"work/i1": ["fail"], "work/i2": ["hold"]})
    cancel = threading.Event()
    thread, out = in_background(folder, flow, clock=clock, cancel=cancel)
    try:
        wait_for(lambda: "work/i2" in starts(folder), "item 2 to start", ran=out)
    finally:
        cancel.set()
    return thread, out


@pytest.mark.invariant("RL-8")
def test_stop_while_an_items_record_is_being_written_ends_the_run_as_stopped(tmp_path, monkeypatch):
    """You press Stop while item 1 waits for its block's own Retry and item 2 runs. The run reads the Loop's record as
    it ends, just when item 1's thread has written half of it: the run ends as stopped, never with an error of its own
    (EOFError: Ran out of input), and both items' records say stopped."""
    clock, half, go_on = LateClock(), threading.Event(), threading.Event()
    reads = Path.read_bytes

    def then(place, n):
        if place == "each/outputs.pickle" and threading.current_thread().name == "each-item-1":
            half.set()
            go_on.wait(WATCHDOG)

    def read_bytes(path):
        reader = threading.current_thread()  # (the run itself: no thread of an item, nor the test)
        if record_of(path) == "each/outputs.pickle" and not (
                reader is threading.main_thread() or reader.name.startswith("each-item-")):
            clock.let_go.set()
            half.wait(WATCHDOG)
        return reads(path)

    halfway(monkeypatch, then)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    thread, out = stopped_while_item_1_waits(tmp_path, clock)
    try:
        assert half.wait(WATCHDOG), "item 1's record was not written"
        thread.join(1.5)
        assert not out or not isinstance(out[0], BaseException), out
    finally:
        go_on.set()
        thread.join(WATCHDOG)

    assert out[0].status == "cancelled", out
    assert [r[1] for r in kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]] == ["stopped", "stopped"]


@pytest.mark.invariant("RL-8")
@pytest.mark.invariant("RL-17")
def test_nothing_is_written_once_a_stopped_run_has_ended_so_its_record_says_how_it_ended(tmp_path):
    """You press Stop while item 1 waits for its block's own Retry, and its thread comes to that late. The run ends
    only once item 1's record is kept: as it ends, the Loop's record says both items were stopped and that the Loop
    was, and nothing changes it afterwards (a record without its end counts as a Loop that never got its items)."""
    thread, out = stopped_while_item_1_waits(tmp_path, LateClock())
    thread.join(WATCHDOG)
    as_it_ended = kept(tmp_path, "each/outputs.pickle")

    for item in [t for t in threading.enumerate() if t.name.startswith("each-item-")]:
        item.join(WATCHDOG)

    assert out[0].status == "cancelled", out
    assert [r and r[1] for r in as_it_ended[ITEM_RESULTS]] == ["stopped", "stopped"]
    assert as_it_ended[STATUS] == "cancelled"
    assert kept(tmp_path, "each/outputs.pickle") == as_it_ended


# --- Read at any moment ---------------------------------------------------------------------------------------------

def whole_at_every_moment(folder: Path, monkeypatch) -> tuple[set, list]:
    """From now on, half-way through the write of each record, every record of every run is read, as another program
    may: (the records' names written so far, those that could not be read)."""
    written, broken = set(), []

    def then(place, n):
        written.add(place.rpartition("/")[2])
        for path in [p for p in home_of(folder).runs_dir.rglob("*") if p.name in RECORDS]:
            try:
                data = path.read_bytes()
                pickle.loads(data) if path.suffix == ".pickle" else json.loads(data)
            except Exception as e:
                broken.append(f"{place}, as it was written for the {n}. time: {path.name} read as {e!r}")

    halfway(monkeypatch, then)
    return written, broken


@pytest.mark.invariant("RL-17")
@pytest.mark.invariant("RL-15")
def test_what_a_loops_items_gave_and_may_have_done_is_whole_at_any_moment_it_is_read(tmp_path, monkeypatch):
    """A Loop over 2 items, one of whose sends may have happened; then you run from the Loop on again, sending again.
    Whatever is read while a record is written, in either run, is whole."""
    flow = write_flow(tmp_path, {**items_of(["a", "b"]), "each": loop(mode="G"),
                                 "send": outside("send", x=300, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/b": ["may"]})
    written, broken = whole_at_every_moment(tmp_path, monkeypatch)

    first = run_outside(tmp_path, flow)
    again = run_outside(tmp_path, flow, run_from="each", inputs_from=1, repeat=True)

    assert (first.status, again.status) == ("failed", "success")
    assert written == {"outputs.pickle", "inputs.pickle", "outcome.json"}
    assert not broken, "\n".join(broken)


def test_a_sessions_cookies_are_whole_at_any_moment_they_are_read(env, monkeypatch):
    """Two requests in a Session, the first logging in; then you run the second alone. Whatever is read while the
    cookies are written is whole."""
    from tests.test_api_session import LoginSite, api, chain, session

    with LoginSite() as site:
        flow = write_flow(env.root, {"manual": {"type": "trigger.manual", "ui": {"x": -900, "y": 0}},
                                     "sess": session(), "login": api(site.url("/login"), 0),
                                     "data": api(site.url("/data"), 1)},
                          ["manual.start -> login.after", *chain("login", "data")])
        written, broken = whole_at_every_moment(env.root, monkeypatch)
        statuses = [run(env.root, flow, clock=None).status,
                    run(env.root, flow, clock=None, only="data", inputs_from=1).status]

    assert statuses == ["success", "success"], site.seen
    assert "cookies.pickle" in written
    assert not broken, "\n".join(broken)


# --- The computer is switched off, or the disk is full, half-way through a record -----------------------------------

@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("ends_by", ["switched off", "disk full", "disk full before it"])
def test_a_run_that_ended_while_an_items_record_was_written_is_carried_on_from_the_items_kept(
        tmp_path, monkeypatch, ends_by):
    """A Loop over 3 items ends half-way through writing item 2's record. The disk full (then, or before the first byte
    of it), the run fails saying which file could not be saved and why, in the system's words; it does not hang.
    Running from the Loop on carries on: what items 1 and 2 did is kept and not done again, only item 3 runs."""
    flow = loop_flow(tmp_path, ["i1", "i2", "i3"])
    if ends_by == "switched off":
        dies_writing(tmp_path, "each/outputs.pickle", 2)
    else:
        cancel = threading.Event()
        with monkeypatch.context() as patch:
            halfway(patch, disk_full("each/outputs.pickle", 2), begun=ends_by == "disk full")
            thread, out = in_background(tmp_path, flow, cancel=cancel)
            said = str(ends(out, thread, cancel))
        assert isinstance(out[0], OSError), out
        assert said.endswith(f"outputs.pickle could not be saved: {os.strerror(errno.ENOSPC)}"), said
    assert starts(tmp_path) == ["work/i1", "work/i2"]

    ran = run(tmp_path, flow, run_from="each", inputs_from=1)

    assert ran.status == "success"
    assert starts(tmp_path) == ["work/i1", "work/i2", "work/i3"]
    assert ran.output("each", "results") == ["i1", "i2", "i3"]


@pytest.mark.invariant("RL-15")
@pytest.mark.parametrize("sends", ["alone", "in a Loop"])
@pytest.mark.parametrize("done, record, number, said", [
    # (its 1st writing: the try begins, the 2nd: it begins sending, the 3rd: it failed, and may have sent)
    ("may", "outcome.json", 3, "send for r may already have been sent at "),
    ("ok", "outputs.pickle", 1, "send may already have done its work at "),  # (it worked, and what it gave is written)
])
@pytest.mark.parametrize("ends_by", ["switched off", "disk full"])
def test_a_run_that_ended_while_what_a_block_sent_was_written_down_asks_before_it_sends_again(
        tmp_path, monkeypatch, sends, done, record, number, said, ends_by):
    """send sent something, or may have, and the run ends half-way through writing that down. Running from it (or from
    the Loop it is in) is refused, saying what may already have been sent and how to do it again or leave it: it is
    never sent twice without a word."""
    if sends == "alone":
        start, place = "send", f"send/{record}"
        flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                          ["manual.start -> make.after", "make.output -> send.input"])
    else:
        start, place = "each", f"each/items/1/send/{record}"
        flow = write_flow(tmp_path, {**items_of(["r"]), "each": loop(),
                                     "send": outside("send", x=300, y=100, inside="each")},
                          [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/r": [done]})
    if ends_by == "switched off":
        dies_writing(tmp_path, place, number)
    else:
        with monkeypatch.context() as patch:
            halfway(patch, disk_full(place, number))
            with pytest.raises(OSError, match=f"{record} could not be saved"):
                run_outside(tmp_path, flow)

    with pytest.raises(ValueError, match=said):
        run_outside(tmp_path, flow, run_from=start, inputs_from=1)

    assert runs_of(tmp_path, "send/r") == 1
    assert run_outside(tmp_path, flow, run_from=start, inputs_from=1, repeat=True).status == "success"
    assert runs_of(tmp_path, "send/r") == 2


# --- Another program keeps the file open ----------------------------------------------------------------------------

class HeldOpen:
    """Another program keeps the record of the Loop "each" open (from opened() to closed()): on Windows it then cannot
    be replaced, and the test holds it open for real; elsewhere it could, so there the replacing is refused as Windows
    refuses it. refused: how many times a replacing was."""

    def __init__(self, folder: Path, monkeypatch):
        self.path, self.refused = home_of(folder).runs_dir / "1" / "each" / "outputs.pickle", 0
        self.file, whole = None, os.replace

        def replace(source, target, **kw):
            try:
                if self.file is not None and Path(target) == self.path and sys.platform != "win32":
                    raise PermissionError(errno.EACCES, "it is being used by another process", str(target))
                return whole(source, target, **kw)
            except PermissionError:
                self.refused += 1
                raise

        monkeypatch.setattr(os, "replace", replace)

    def opened(self):
        self.file = open(self.path, "rb")

    def closed(self):
        self.file.close()
        self.file = None


@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("tries", [1, 40], ids=["for an instant", "for two seconds"])
def test_a_record_another_program_has_open_for_a_moment_is_written_once_it_is_closed(tmp_path, monkeypatch, tries):
    """As item 2 of 2 ends, another program (a virus scanner, a backup) has the Loop's record open, until the run has
    tried to write it once, or 40 times (20 a second): the run waits until it is closed, then ends well with both
    items' records."""
    flow, held = loop_flow(tmp_path, ["i1", "i2"]), HeldOpen(tmp_path, monkeypatch)
    plan(tmp_path, {"work/i2": ["hold"]})
    thread, out = in_background(tmp_path, flow)
    wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
    held.opened()
    go(tmp_path, "work", "i2")
    try:
        wait_for(lambda: held.refused >= tries, "the record to be written while it was open", ran=out)
    finally:
        held.closed()
        thread.join(WATCHDOG)

    assert held.refused >= tries, "the run ended without trying to write the record while it was open"
    assert getattr(out[0], "status", None) == "success", out
    assert [r[1] for r in kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]] == ["success", "success"]


@pytest.mark.invariant("RL-17")
def test_a_record_another_program_keeps_open_fails_the_run_saying_so_and_stays_as_it_was(tmp_path, monkeypatch):
    """The other program never closes it: the run fails, naming the file and why, and the record is as it was, whole,
    with item 1's result; nothing is left beside it. Once it is closed, running from the Loop on carries on."""
    monkeypatch.setattr(engine, "RECORD_SECONDS", 0.2, raising=False)
    flow, held = loop_flow(tmp_path, ["i1", "i2"]), HeldOpen(tmp_path, monkeypatch)
    plan(tmp_path, {"work/i2": ["hold"]})
    cancel = threading.Event()
    thread, out = in_background(tmp_path, flow, cancel=cancel)
    wait_for(lambda: "work/i2" in starts(tmp_path), "item 2 to start", ran=out)
    held.opened()
    go(tmp_path, "work", "i2")
    said = str(ends(out, thread, cancel))
    held.closed()

    assert f"{held.path} could not be saved: another program kept it open" in said, out
    assert [r and r[1] for r in kept(tmp_path, "each/outputs.pickle")[ITEM_RESULTS]] == ["success", None]
    assert sorted(p.name for p in held.path.parent.iterdir()) == ["items", "outputs.pickle"]
    ran = run(tmp_path, flow, run_from="each", inputs_from=1)
    assert ran.output("each", "results") == ["i1", "i2"]
    assert starts(tmp_path) == ["work/i1", "work/i2"]


@pytest.mark.invariant("RL-15")
def test_what_may_have_been_sent_is_not_sent_again_while_the_record_of_it_cannot_be_read(tmp_path, monkeypatch):
    """send may have sent something, and another program lets nobody read the record that says so for over a second.
    Running from send ends naming that file, within a few seconds and with nothing sent again; once it can be read, it
    is refused, saying what may have been sent."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["may"]})
    assert run_outside(tmp_path, flow).status == "failed"
    read, tries = Path.read_bytes, []

    def refused(path):
        if path.name == "outcome.json" and len(tries) < 25:  # (a reader tries 20 times, over a second)
            tries.append(path)
            raise PermissionError(errno.EACCES, "it is being used by another process", str(path))
        return read(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", refused)
        began = time.monotonic()
        with pytest.raises(ValueError, match="outcome.json"):
            run_outside(tmp_path, flow, run_from="send", inputs_from=1)
        assert time.monotonic() - began < 10
    assert runs_of(tmp_path, "send/r") == 1
    with pytest.raises(ValueError, match="send for r may already have been sent at "):
        run_outside(tmp_path, flow, run_from="send", inputs_from=1)


@pytest.mark.invariant("RL-15")
@pytest.mark.invariant("RL-17")
@pytest.mark.parametrize("answers", [PermissionError, FileNotFoundError])
def test_a_loop_is_carried_on_though_no_record_of_it_can_be_read_the_first_time(tmp_path, monkeypatch, answers):
    """A Loop over a and b sent a, and may have sent b. Every record of that run is being replaced the first time it is
    read, so Windows refuses it or does not find it. Running from the Loop on is as ever: it is refused, saying that b
    may have been sent; when you say so b is sent again, and a, which was kept, is not."""
    flow = write_flow(tmp_path, {**items_of(["a", "b"]), "each": loop(mode="G"),
                                 "send": outside("send", x=300, y=100, inside="each")},
                      [*ITEMS_IN, "each.item -> send.input", "send.output -> each.result"])
    plan(tmp_path, {"send/b": ["may"]})
    assert run_outside(tmp_path, flow).status == "failed"
    read, refused = Path.read_bytes, set()

    def replaced(path):
        if record_of(path) and path not in refused:
            refused.add(path)
            raise answers(f"{path} is being replaced")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", replaced)
    with pytest.raises(ValueError, match="send for b may already have been sent at "):
        run_outside(tmp_path, flow, run_from="each", inputs_from=1)
    refused.clear()
    again = run_outside(tmp_path, flow, run_from="each", inputs_from=1, repeat=True)

    assert again.status == "success" and {path.name for path in refused} >= {"outputs.pickle", "outcome.json"}
    assert (runs_of(tmp_path, "send/a"), runs_of(tmp_path, "send/b")) == (1, 2)


@pytest.mark.invariant("RL-15")
def test_a_block_that_worked_on_its_second_try_has_nothing_to_ask_though_its_record_was_open_elsewhere(
        tmp_path, monkeypatch):
    """send did a part, failed, and worked on its Retry, while another program had the record of the first try open
    (Windows then removes no such file). Running only the block after it, or from it on, runs that one, with no question
    and with nothing of send done again."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send", retry={
        "policy": "fixed", "delay": 1, "max_attempts": 2}), "after": outside("after", kind="test.then")}, [
        "manual.start -> make.after", "make.output -> send.input", "send.output -> after.input"])
    plan(tmp_path, {"send/r": ["part"]})
    whole = Path.unlink

    def unlink(path, *args, **kw):
        if path.name == "outcome.json" and path.exists():
            raise PermissionError(errno.EACCES, "it is being used by another process", str(path))
        whole(path, *args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", unlink)
        assert run_outside(tmp_path, flow).status == "success"
    for how in ({"only": "after"}, {"run_from": "after"}):
        assert run_outside(tmp_path, flow, inputs_from=1, **how).status == "success"
    assert (runs_of(tmp_path, "send/r"), runs_of(tmp_path, "after/r")) == (2, 3)


@pytest.mark.invariant("RL-15")
def test_what_may_have_been_sent_is_not_sent_again_unasked_when_the_record_of_it_is_damaged(tmp_path):
    """send may have sent something, and only half of the record that says so is left. Running from send is refused,
    saying what may have happened and in which file it cannot be read; only when you say so is it sent again."""
    flow = write_flow(tmp_path, {**items_of("r"), "send": outside("send")},
                      ["manual.start -> make.after", "make.output -> send.input"])
    plan(tmp_path, {"send/r": ["may"]})
    assert run_outside(tmp_path, flow).status == "failed"
    record = home_of(tmp_path).runs_dir / "1" / "send" / "outcome.json"
    record.write_bytes(record.read_bytes()[:20])

    with pytest.raises(ValueError, match=r"send may already have done its work \(what it did cannot be read in .*"
                                         r"outcome\.json\) at \d\d:\d\d"):
        run_outside(tmp_path, flow, run_from="send", inputs_from=1)
    assert runs_of(tmp_path, "send/r") == 1
    assert run_outside(tmp_path, flow, run_from="send", inputs_from=1, repeat=True).status == "success"
    assert runs_of(tmp_path, "send/r") == 2


# --- a Loop of many items: what is written as each of them ends ------------------------------------------------------

@pytest.mark.invariant("RL-17")
def test_as_an_item_of_a_loop_ends_only_what_it_gave_is_added_to_the_loops_record(tmp_path, monkeypatch):
    """The block in the Loop holds a long text you typed, which every item's result is made with. The Loop's record,
    written again as each of 40 items ends, has that text once, and grows by a few bytes an item; also in a run that
    carries on from one in which half of the items failed."""
    typed, sizes, odd_fail = "x" * 5000, [], tmp_path / "odd_fail"
    work = python(f"import os\nassert item % 2 == 0 or not os.path.exists({str(odd_fail)!r})\noutput = item",
                  inputs=("item", "note"), inside="each")
    flow = write_flow(tmp_path, {**items_of(range(40)), "each": loop(mode="G"), "work": {
        **work, "inputs": {"note": {"type": "text", "value": typed}}}}, [
        *ITEMS_IN, "each.item -> work.item", "work.output -> each.result"])
    odd_fail.touch()
    whole = Path.write_bytes

    def write(path, data, *args):
        if record_of(path) == "each/outputs.pickle":
            sizes.append((len(data), data.count(typed.encode())))
        return whole(path, data, *args)

    monkeypatch.setattr(Path, "write_bytes", write)
    assert run(tmp_path, flow).status == "failed"
    first, sizes[:] = list(sizes), []
    odd_fail.unlink()
    assert run(tmp_path, flow, run_from="each", inputs_from=1).status == "success"

    # Each run's last is the Loop's own, with what it gives; the second's first is what the first kept, carried over.
    for written, items in ((first[:-1], 40), (sizes[1:-1], 20)):
        assert len(written) == items and {count for _, count in written} == {1}, written
        assert written[-1][0] - written[0][0] < 40 * items, written


@pytest.mark.invariant("CR-5")
def test_a_password_an_item_of_a_loop_gave_is_not_in_the_loops_record_as_the_later_items_end(tmp_path, monkeypatch):
    """Each of three items gives the password an Ask User in the Loop answers with, of three characters: too short to be
    found again inside a text. As each item ends, and as the Loop does, the Loop's record says that what its items gave
    was not kept, as it holds a password."""
    home_of(tmp_path).set_secret("app.pin", "q~Z")
    ask = {"type": "logic.ask_user", "config": {"prompt": "PIN?", "kind": "password", "secret": "app.pin"},
           "inside": "each", "ui": {"x": 60, "y": 100}}
    flow = write_flow(tmp_path, {**items_of(range(3)), "each": loop(), "ask": ask},
                      [*ITEMS_IN, "each.item -> ask.after", "ask.answer -> each.result"])
    whole, written = Path.write_bytes, []

    def write(path, data, *args):
        if record_of(path) == "each/outputs.pickle":
            written.append(data)
        return whole(path, data, *args)

    monkeypatch.setattr(Path, "write_bytes", write)
    assert run(tmp_path, flow).status == "success"

    assert len(written) == 4 and not any(b"q~Z" in data for data in written), written
    assert all(ITEM_RESULTS in pickle.loads(data)["__passwords__"] for data in written)
