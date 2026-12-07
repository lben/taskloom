"""Stage 7b: the blocks' side of the outcomes of a failed try, where outcomes' first mutation run found it checked
too lightly (docs/promises/outcomes.yaml RL-13, RL-14 and RL-16).

Move, Copy and Delete Files: the words of "part done" (at most three names, then how many more; each kind of step;
a folder written with a trailing /), where each target of a part done lies (the destination's rule), the next try
that never redoes a step (a file of the same name made since stays) and goes on when nothing is left, the Log line
that counts every try's files and says where they went, the refusals before anything is copied (nothing done, with
the first five files), a copy from this computer to the same path on a server, and a big file copied a piece at a
time. API Request: the server's Retry-After of 1 s, and its dates with no zone or another zone than GMT; a POST over
HTTPS whose certificate the block's own settings trust. SSH Command: the command in what may have run, in full up to
60 characters, and the end of what a failed command wrote. Run Query: a SELECT after comments is a read; an empty
query names no word it does not have.

Through the real entry points only: the engine's run in this process (tests/test_outcomes_blocks.py's run_here, and
tests/test_group_modes.py's run on a fake clock for the server's waits), and `taskloom run --json-events` for the
database. The servers are this computer's: the web API of tests/test_api_request.py, the SSH server of the `server`
fixture (it runs commands in /bin/sh and serves this computer's files) and the H2 database of `jdbc_env`.

What the tests take as given (notes "stage-07b-design.md"): the Files override of the "part done:" words, "1.csv and
2.csv moved", "3.csv copied, its source not removed", naming at most 3 files, then "and 7 more"; the one "moved/copied
N file(s)" Log line counts the earlier tries' files; Retry-After is whole seconds or an HTTP date taken against the
real UTC time now; the SSH Command's what "the command "<command, first 60 characters…>" on <connection> may already
have run"; Run Query's "the <FIRST WORD> on <connection> may already have run"."""

import datetime as dt
import os
import sys
import time
import tracemalloc
from email.utils import format_datetime, formatdate
from pathlib import Path

import pytest
import test_outcomes_engine
from test_group_modes import run as run_on_a_fake_clock
from test_outcomes_engine import answered_in_turn, call_alone, fixed, gaps

from tests import test_outcomes_blocks
from tests.test_api_request import certificates, serving
from tests.test_error_kinds import alone, connections, run, shown, write_flow
from tests.test_outcomes_blocks import (FIVE, NOT_AS_ROOT, NOTHING, RETRY_1M, Between, a_folder, api, caught, error_of,
                                        files_block, five, held, log_of, names, on_disk, part_done, run_here, told,
                                        unreadable, warned)
from tests.test_reliable_io_errors_mutants import read_json

here = test_outcomes_blocks.here  # (a fixture of these tests: no proxy of this computer's)
no_proxies = test_outcomes_engine.no_proxies  # (a fixture of these tests)

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the test SSH server runs commands in /bin/sh")
SIX = [f"{n}.csv" for n in range(1, 7)]


def tree(folder: Path) -> dict:
    """{path relative to folder: its bytes} of every file under folder, and every folder (None)."""
    found = {}
    for path in sorted(folder.rglob("*")):
        found[path.relative_to(folder).as_posix()] = path.read_bytes() if path.is_file() else None
    return found


def filled(folder: Path, files, text="file {}\n") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in files:
        (folder / name).write_text(text.format(name), encoding="utf-8")
    return folder


# --- the words of "part done" ----------------------------------------------------------------------------------------

@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("count, failing, said", [(5, "4.csv", "1.csv, 2.csv and 3.csv copied"),
                                                  (7, "6.csv", "1.csv, 2.csv, 3.csv and 2 more copied")])
def test_part_done_names_up_to_three_files_in_full_and_then_how_many_more(env, count, failing, said):
    """RL-13 (part done, and which part): a copy whose file `failing` cannot be read names the files done before it,
    three in full ("1.csv, 2.csv and 3.csv"), more than three as the first three and how many more."""
    src, dst = filled(env.root / "src", [f"{n}.csv" for n in range(1, count + 1)]), env.root / "dst"
    dst.mkdir()
    with unreadable(src / failing):
        flow, kept = caught(env, alone(files_block("copy", src, dst)))
        result, events = run_here(env, flow)
    done = part_done(told(kept), said)
    assert [source for source, _, _ in done] == [f"{n}.csv" for n in range(1, int(failing[0]))]
    assert warned(events, f"part done: {said}"), log_of(events)


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.invariant("RL-14")
def test_a_move_names_each_kind_of_step_and_its_next_try_never_moves_again_a_file_of_the_same_name_made_since(env):
    """RL-13: a move whose third match (a folder) was copied but whose source could not be removed says, word for
    word, "1.csv and 2.csv moved; x.txt copied, its source not removed". RL-14: its next try only removes that source
    and moves 4 and 5; a new 1.csv made in the source folder between the tries stays there, as the first try's 1.csv
    stays at the destination; the Log's one line counts all five files and says where they went."""
    src, dst = five(env.root)
    a_folder(src / "3.csv")
    with held(src / "3.csv" / "x.txt") as unlock:
        def between():
            unlock()
            (src / "1.csv").write_text("a new 1.csv, made after the first try\n", encoding="utf-8")

        result, events = run_here(env, alone(files_block("move", src, dst), retry=RETRY_1M), clock=Between(between))
    assert warned(events, "part done: 1.csv and 2.csv moved; x.txt copied, its source not removed"), log_of(events)
    assert result.status == "success", log_of(events)
    assert names(src) == ["1.csv"], log_of(events)
    assert (src / "1.csv").read_text(encoding="utf-8") == "a new 1.csv, made after the first try\n"
    assert (dst / "1.csv").read_text(encoding="utf-8") == "file 1.csv\n"
    assert names(dst) == FIVE and names(dst / "3.csv") == ["x.txt"]
    assert f"moved 5 file(s) to {dst.as_posix()}/" in log_of(events), log_of(events)


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.invariant("RL-14")
def test_a_delete_of_folders_written_with_a_trailing_slash_names_them_and_its_next_try_counts_all_it_deleted(env):
    """RL-13: Delete Files of "src/*/" (folders, each matched with a trailing /) whose third folder cannot be deleted
    names the two it deleted by their own names: "1-INBOX and 2-INBOX deleted". RL-14: the next try deletes the other
    three; its Log line and its output count all five."""
    src = env.root / "src"
    folders = [f"{n}-INBOX" for n in range(1, 6)]
    for name in folders:
        filled(src / name, ["x.txt"])
    with held(src / "3-INBOX" / "x.txt") as unlock:
        block = {"type": "files.delete", "config": {"path": f"{src.as_posix()}/*/"}}
        result, events = run_here(env, alone(block, retry=RETRY_1M), clock=Between(unlock))
    assert warned(events, "part done: 1-INBOX and 2-INBOX deleted"), log_of(events)
    assert result.status == "success", log_of(events)
    assert names(src) == []
    assert "deleted 5 item(s)" in log_of(events), log_of(events)
    assert sorted(Path(p).name for p in result.outputs[("step", "deleted")]) == folders


# --- where a part done's targets lie ---------------------------------------------------------------------------------

def a_folder_written_with_a_trailing_slash(root: Path):
    src = filled(root / "src" / "INBOX", ["1.csv"])
    return f"{src.as_posix()}/", f"{(root / 'archive').as_posix()}/", src / "1.csv", root / "archive" / "INBOX" / "1.csv"


def two_files_to_a_name_without_a_slash(root: Path):
    src = filled(root / "src", ["1.csv", "2.csv"])
    return f"{src.as_posix()}/*.csv", (root / "out").as_posix(), src / "1.csv", root / "out" / "1.csv"


def one_file_to_a_name_ending_with_a_backslash(root: Path):
    src = filled(root / "src", ["a.csv"])
    return (src / "a.csv").as_posix(), f"{(root / 'out').as_posix()}\\", src / "a.csv", root / "out\\" / "a.csv"


@NOT_AS_ROOT
@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("case", [a_folder_written_with_a_trailing_slash, two_files_to_a_name_without_a_slash,
                                  one_file_to_a_name_ending_with_a_backslash])
def test_a_part_done_move_tells_each_target_where_the_destinations_rule_puts_it(env, case):
    """RL-13 (part done, and which part): a move whose first file was copied but whose source could not be removed
    tells that file's target, as the Destination's help says: a folder (Source written with a trailing /) goes into the
    destination as a folder with its own name; what is copied goes into a destination ending with / or \\ (as Windows
    writes folders), and two files go into one not ending so; only one file takes the destination as its new name."""
    source, destination, first, target = case(env.root)
    with held(first):
        flow, kept = caught(env, alone({"type": "files.move", "config": {"source": source,
                                                                           "destination": destination}}))
        result, events = run_here(env, flow)
    assert part_done(told(kept), f"{first.name} copied, its source not removed") == [(first.name, target.name,
                                                                                       "copied")]
    assert Path(told(kept)["done"][0]["target"]) == target, told(kept)
    assert target.read_text(encoding="utf-8") == f"file {first.name}\n"


# --- refused before anything is copied -------------------------------------------------------------------------------

def onto_itself(root: Path):
    data = filled(root / "data", SIX)
    return ("files.copy", {"source": f"{data.as_posix()}/*.csv", "destination": f"{data.as_posix()}/"},
            "ValueError: cannot copy a file onto itself: " + ", ".join(f"{data.as_posix()}/{n}" for n in SIX[:5]))


def onto_another_name_of_itself(root: Path):
    src, dst = filled(root / "src", ["r.csv"]), root / "dst"
    dst.mkdir()
    os.link(src / "r.csv", dst / "r.csv")  # one file, two names
    return ("files.copy", {"source": (src / "r.csv").as_posix(), "destination": f"{dst.as_posix()}/"},
            f"ValueError: cannot copy a file onto itself: {dst.as_posix()}/r.csv")


def names_that_differ_only_in_case(root: Path):
    src, dst = root / "src", root / "dst"
    filled(src / "a", [f"r{n}.csv" for n in range(1, 7)])
    filled(src / "b", [f"R{n}.csv" for n in range(1, 7)])
    return ("files.copy", {"source": f"{src.as_posix()}/*/*.csv", "destination": f"{dst.as_posix()}/"},
            "ValueError: several files would be copied to the same place (names that differ only in case count as "
            "one): " + ", ".join(f"{dst.as_posix()}/R{n}.csv" for n in range(1, 6)))


def already_there_with_overwrite_off(root: Path):
    src, dst = filled(root / "src", SIX), filled(root / "dst", SIX, "there before {}\n")
    return ("files.copy", {"source": f"{src.as_posix()}/*.csv", "destination": f"{dst.as_posix()}/",
                           "overwrite": False},
            "FileExistsError: already exists (turn on Overwrite to replace it): "
            + ", ".join(f"{dst.as_posix()}/{n}" for n in SIX[:5]))


def a_folder_into_itself(root: Path):
    app = filled(root / "app", ["a.txt"])
    return ("files.move", {"source": app.as_posix(), "destination": f"{app.as_posix()}/old/"},
            f"ValueError: cannot move a folder into itself: {app.as_posix()}")


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("case", [onto_itself, onto_another_name_of_itself, names_that_differ_only_in_case,
                                  already_there_with_overwrite_off, a_folder_into_itself])
def test_a_copy_or_move_refused_before_anything_is_copied_did_nothing_and_names_the_first_five_files(env, case):
    """RL-13 ("nothing done"): a copy or move that would lose files is refused before anything is copied: a file
    onto itself (also by another name of it, a hard link), several files onto names that differ only in case, files
    already there with Overwrite off, a folder moved into itself. Its error says why, word for word, with the first
    five files; nothing changed."""
    kind, config, error = case(env.root / "files")
    before = tree(env.root / "files")
    flow, kept = caught(env, alone({"type": kind, "config": config}))
    result, events = run_here(env, flow)
    assert error_of(events) == error
    assert told(kept) == NOTHING, log_of(events)
    assert tree(env.root / "files") == before


@POSIX
@pytest.mark.invariant("RL-13")
def test_a_copy_from_this_computer_to_the_same_path_on_a_server_is_no_copy_onto_itself(env, server):
    """RL-13 (Copy Files records what it did): Source on this computer and Destination on a server are two places,
    even when their paths are the same (/data/ here and /data/ there), so the copy is never refused as one onto itself;
    the Log line says the server. (The test's server serves this computer's disk: the file is written onto itself
    through the hidden part file, and keeps its content.)"""
    data = filled(env.root / "data", ["r.csv"], "day,total\n1,10\n")
    result, events = run_here(env, alone({"type": "files.copy", "config": {
        "source": (data / "r.csv").as_posix(), "destination_server": "appserver", "destination": f"{data.as_posix()}/"}}))
    assert result.status == "success", log_of(events)
    assert (data / "r.csv").read_text(encoding="utf-8") == "day,total\n1,10\n"
    assert f"copied 1 file(s) to {data.as_posix()}/ on appserver" in log_of(events), log_of(events)


# --- the next try when the rest is gone; a big file ------------------------------------------------------------------

@NOT_AS_ROOT
@pytest.mark.invariant("RL-14")
def test_the_next_try_of_a_part_done_move_whose_rest_was_taken_away_meanwhile_works_with_what_it_moved(env):
    """RL-14 (part done carries on with the rest): a move of src/*.csv moved 1 and 2, then failed on 3; before its
    next try 3, 4 and 5 were taken away. Nothing is left at Source, which is no failure: the next try works, its output
    and its Log line telling the two files the first try moved."""
    src, dst = five(env.root)
    with unreadable(src / "3.csv") as unlock:
        def between():
            unlock()
            for name in FIVE[2:]:
                (src / name).unlink()

        result, events = run_here(env, alone(files_block("move", src, dst), retry=RETRY_1M), clock=Between(between))
    assert result.status == "success", log_of(events)
    assert [Path(p).name for p in result.outputs[("step", "files")]] == ["1.csv", "2.csv"]
    assert f"moved 2 file(s) to {dst.as_posix()}/" in log_of(events), log_of(events)
    assert names(src) == [] and names(dst) == ["1.csv", "2.csv"]


BIG = 64 << 20


@pytest.mark.invariant("RL-13")
def test_a_big_file_is_copied_a_piece_at_a_time_never_held_whole_in_memory(env):
    """RL-13 (a copied file is put in place only once complete, O13): the copy goes through the hidden part file a
    piece at a time, so a file bigger than this computer's memory can be copied: copying a 64 MiB file never holds a
    quarter of it in memory at once."""
    src, dst = env.root / "src", env.root / "dst"
    src.mkdir()
    with open(src / "big.bin", "wb") as f:
        f.truncate(BIG)  # (zeros, written at once)
    tracemalloc.start()
    try:
        result, events = run_here(env, alone({"type": "files.copy", "config": {
            "source": (src / "big.bin").as_posix(), "destination": f"{dst.as_posix()}/"}}))
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result.status == "success", log_of(events)
    assert (dst / "big.bin").stat().st_size == BIG
    assert peak < BIG // 4, f"{peak / (1 << 20):.1f} MiB held at once"


# --- API Request: the server's wait, HTTPS ---------------------------------------------------------------------------

def in_another_zone() -> str:
    """An HTTP date two minutes from now, written in the time of a zone an hour east of GMT (+0100)."""
    return format_datetime(dt.datetime.now(dt.timezone(dt.timedelta(hours=1))) + dt.timedelta(seconds=120))


@pytest.mark.invariant("RL-16")
def test_a_retry_after_of_1_second_and_dates_with_no_zone_or_another_zone_are_waited_for(tmp_path, no_proxies):
    """RL-16: the block's own Retry (a set wait of 0 s) waits what each 429's Retry-After asks: 1 s; a date two
    minutes ahead written with no zone (-0000, which is GMT); one two minutes ahead in the time of a zone an hour east
    of GMT (+0100): about 2 minutes each, not 0 or over an hour."""
    with serving() as web:
        times = answered_in_turn(web, "/orders", (429, {"Retry-After": "1"}),
                                 (429, {"Retry-After": lambda: formatdate(time.time() + 120)}),
                                 (429, {"Retry-After": in_another_zone}))
        ran = run_on_a_fake_clock(tmp_path, call_alone(tmp_path, f"{web.base}/orders", retry=fixed("0s", 4)))
    assert len(times) == 4, (times, ran.status)
    assert gaps(times)[0] == 1, times
    assert all(117 <= gap <= 121 for gap in gaps(times)[1:]), times
    assert ran.status == "success"


@pytest.mark.invariant("RL-13")
def test_a_post_over_https_trusted_by_the_blocks_ca_file_or_not_verified_goes_out(here, tmp_path):
    """RL-13 (API Request with POST: nothing done until its connection is made): a POST over HTTPS is watched for the
    moment it goes out without losing the block's certificate settings: to a server whose certificate a private CA
    signed, it works trusted by the block's CA certificate file, and with "Don't verify certificates"."""
    (tmp_path / "tls").mkdir()
    ca, cert, key = certificates(tmp_path / "tls")
    with serving(tls=(cert, key)) as web:
        for config in ({"ca_file": str(ca)}, {"dont_verify": True}):
            result, events = run_here(here, alone(api("POST", f"{web.base}/orders", **config)))
            assert result.status == "success", (config, log_of(events))
        assert len(web.got("/orders")) == 2


# --- SSH Command -----------------------------------------------------------------------------------------------------

@POSIX
@pytest.mark.invariant("RL-13")
def test_what_may_have_run_shows_a_command_of_60_characters_in_full_and_cuts_a_longer_one_and_tells_the_end_of_stderr(
        env, server):
    """RL-13 (may have happened, in the block's words): SSH Commands that fail on the server tell the command, in full
    up to 60 characters, a longer one as its first 60 and "…"; a failed command's error tells its exit code and the
    last 500 characters it wrote on stderr."""
    c60 = "exit 3 # " + "a" * 51
    c61 = c60 + "b"
    loud = "printf B >&2; printf '%0500d' 0 >&2; exit 3"  # 501 characters on stderr: B, then 500 zeros
    assert (len(c60), len(c61)) == (60, 61)
    blocks = {"go": {"type": "trigger.manual"}, **{
        name: {"type": "servers.ssh_command", "config": {"connection": "appserver", "command": command}}
        for name, command in (("s60", c60), ("s61", c61), ("loud", loud))}}
    result, events = run_here(env, (blocks, [f"go.start -> {name}.after" for name in ("s60", "s61", "loud")]))
    assert on_disk(env, result.run_id, "s60")["what"] == f'the command "{c60}" on appserver may already have run'
    assert on_disk(env, result.run_id, "s61")["what"] == f'the command "{c60}…" on appserver may already have run'
    assert error_of(events, "loud") == "RuntimeError: command exited with code 3: " + "0" * 500


# --- Run Query -------------------------------------------------------------------------------------------------------

COMMENTED = {  # a query after comments: what its failure tells (None: no outcome, a read)
    "a SELECT after a -- note": ("-- the day's sales\nselect * from sales where day = :day", None),
    "a SELECT after a /* note */ over two lines": ("/* the day's\n   sales */ select * from sales where day = :day",
                                                   None),
    "an UPDATE after a -- note naming SELECT": ("-- select first\nupdate sales set done = 1 where day = :day",
                                                NOTHING),
    "an UPDATE after a /* note */ over two lines naming SELECT": (
        "/* select\n   first */ update sales set done = 1 where day = :day", NOTHING),
}


@pytest.mark.invariant("RL-13")
@pytest.mark.parametrize("query", list(COMMENTED))
def test_a_run_query_is_known_by_its_first_word_after_its_comments(env, query):
    """RL-13 (Run Query with anything other than a SELECT records how far it got): the comments before a query (--
    to the line's end, /* to */ over several lines) are not its first word: a SELECT after them is a read, whose
    failure (here a :day with no value) tells no outcome; an UPDATE after a note naming SELECT tells "nothing done"."""
    sql, expected = COMMENTED[query]
    connections(env, warehouse={"kind": "jdbc", "driver": "org.h2.Driver", "url": "jdbc:h2:mem:sales", "jars": []})
    blocks, edges = alone({"type": "db.run_query", "config": {"connection": "warehouse", "sql": sql}})
    blocks = {**blocks, "make": {"type": "logic.python", "config": {"inputs": [], "code": "output = {}"}}}
    flow, kept = caught(env, (blocks, [*edges, "go.start -> make.after", "make.output -> step.params"]))
    result, events = run_here(env, flow)
    assert "no value for bind parameter(s): :day" in error_of(events), log_of(events)
    assert read_json(kept).get("outcome") == expected, read_json(kept)


@pytest.mark.invariant("RL-13")
def test_a_query_a_parameter_left_empty_tells_what_may_have_run_with_no_word_it_does_not_have(jdbc_env):
    """RL-13 (may have happened, in the block's words): a Run Query whose whole SQL is a flow parameter left empty sent
    an empty statement, which H2 runs but refuses as no query (not as wrong): it may have happened, "the <first word>
    on warehouse may already have run" naming no first word, as the query has none."""
    flow = alone({"type": "db.run_query", "config": {"connection": "warehouse", "sql": "{{query}}"}})
    r = run(jdbc_env, write_flow(jdbc_env, flow, params={"query": {"type": "text", "value": ""}}))
    found = on_disk(jdbc_env)
    assert found and found.get("outcome") == "may have happened", shown(r)
    assert found["what"].split() == ["the", "on", "warehouse", "may", "already", "have", "run"], found
