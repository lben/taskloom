"""Python Code in your Python environment (taskloom/pyenv.py): what it prints, how it ends, what it gives back and what
a refusal says, where a bug planted there (docs/promises/everyday-fixes.mutants.yaml) was seen by no other test. Through
the real `taskloom run`, with Run history read as the editor reads it. Your environment is the Python that runs these
tests (it has polars and pyarrow, no pandas): nothing is installed, so the tests are quick."""

import datetime as dt
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

from tests.test_credentials_sinks import stored_with
from tests.test_python_default_output import assert_succeeded, logs, python, report, run, use, write_flow

FAILED = "the code failed in your Python environment:\n"


@pytest.fixture
def mine(env):
    """The Taskloom folder's Python environment is this Python (Use an existing environment…)."""
    use(env, Path(sys.prefix))
    return env


def error_of(env, run_id, block: str) -> str:
    """The error Run history shows for `block`."""
    return env.query("SELECT error FROM blocks WHERE run_id=? AND block=?", run_id, block)[0][0] or ""


# --- what it prints -------------------------------------------------------------------------------------------------

EVERY_WAY = r"""
import os, sys
print('a line ', end='', flush=True)
print('in two parts')
print('a warning', file=sys.stderr)
os.write(1, 'café au lait\n'.encode('cp1252'))
print('no line break after this', end='')
"""


@pytest.mark.invariant("FX-2")
def test_a_line_in_parts_an_error_line_one_that_is_not_utf_8_and_one_without_its_end_are_each_in_the_log_once(mine):
    """Code prints a line in two parts, one to its errors, and a last one without a line break; and a program's line
    comes in as Windows writes it in Western Europe, not in UTF-8. The Log has the four, in order, each whole and once,
    with a mark for the letter that cannot be read."""
    result, run_id, status = run(mine, write_flow(mine, {"talk": python(EVERY_WAY, (), (), environment=True)}))

    assert_succeeded(mine, result, run_id, status)
    assert logs(mine, run_id, "talk") == ["a line in two parts", "a warning", "caf\ufffd au lait",
                                          "no line break after this"]


@pytest.mark.invariant("FX-2")
def test_a_printed_file_name_that_is_not_utf_8_is_in_the_log_escaped_and_the_run_goes_on(env):
    """Code prints the name of a file it found, in which one letter is not UTF-8 (as Python names such a file on
    Linux). The Log has it with that letter escaped, as a terminal shows it, and the next line; the run ends well."""
    code = r"print('read caf\udce9.csv')" + "\nprint('done')"

    result, run_id, status = run(env, write_flow(env, {"read": python(code, (), ())}))

    assert_succeeded(env, result, run_id, status)
    assert logs(env, run_id, "read") == [r"read caf\udce9.csv", "done"]


ACCOUNT = json.dumps({"client": "taskloom-tests", "private_key": "Made-Up-Key-8f2b"}, indent=2)
PAIR = "first-Half-Of-It-Kq3\nsecond-Half-Of-It-Wz8"
BLANK_FIRST = "\nMade-Up-Line-One-Tb5\nMade-Up-Line-Two-Hd9"

A_LINE_AT_A_TIME = """
account, pair, blank = secret("ACCOUNT.json"), secret("PAIR.key"), secret("BLANK.key")
print("start")
for line in account.splitlines():
    print(line)
print("between")
for line in pair.splitlines():
    print(line)
print("the end of")  # (ends as the pair begins)
print("the lines")
print(account.splitlines()[0])
"""


@pytest.mark.invariant("CR-5")
def test_secrets_of_several_lines_printed_a_line_at_a_time_are_hidden_whole_and_every_other_line_shows(mine):
    """Code prints two secrets a line at a time: an account's key as JSON, indented, whose first line is `{` alone, and
    one of two lines. Each is *** in the Log, as one line. The lines before, between and after them show as printed,
    each a line of its own: also one that ends with the letter a secret begins with, the last one, which is a secret's
    first line alone, and while the code also uses a secret that begins with an empty line."""
    for name, value in (("ACCOUNT.json", ACCOUNT), ("PAIR.key", PAIR), ("BLANK.key", BLANK_FIRST)):
        mine.set_secret(name, value)

    result, run_id, status = run(mine, write_flow(mine, {"show": python(A_LINE_AT_A_TIME, (), (), environment=True)}))

    assert_succeeded(mine, result, run_id, status)
    assert logs(mine, run_id, "show") == ["start", "***", "between", "***", "the end of", "the lines", "{"]


# --- how it ends ----------------------------------------------------------------------------------------------------

# Taskloom is still taking the 10,000 lines when the process ends: the print after them has had no answer yet.
ENDS_AT_ONCE = """
import os, threading
with os.fdopen(os.dup(1), "w") as out:
    out.write("".join(f"{i}\\n" for i in range(10_000)))
last = threading.Thread(target=print, args=("the last",), daemon=True)
last.start()
last.join(0.1)
os._exit(7)
"""


@pytest.mark.invariant("FX-2")
def test_code_whose_process_ends_at_once_fails_with_its_last_30_lines_and_the_log_has_them_all(mine):
    """A library ends the process in the middle of the code (as a crash does), while Taskloom still takes the 10,000
    lines printed before. The block fails, saying that the code failed in your Python environment, with the last 30
    lines. The Log has every line."""
    result, run_id, status = run(mine, write_flow(mine, {"crash": python(ENDS_AT_ONCE, (), (), environment=True)}))

    assert (result.returncode, status) == (1, "failed"), report(mine, run_id)
    printed = [str(i) for i in range(10_000)]
    said = logs(mine, run_id, "crash")
    if "the last" in said:  # (it had 0.1 s to print it)
        printed.append("the last")
    assert [line for line in said if line.isdigit() or line == "the last"] == printed
    assert error_of(mine, run_id, "crash").endswith(FAILED + "\n".join(printed[-30:]))


STARTS_A_PROGRAM = """
import subprocess, sys
print("line 0")
subprocess.Popen([sys.executable, "-c", {program!r}])
"""
PROGRAM = """
import os, time
until = time.monotonic() + 90
while not os.path.exists({done!r}) and time.monotonic() < until:
    time.sleep(0.05)
"""


@pytest.mark.invariant("FX-2")
def test_a_program_the_code_started_and_left_running_does_not_keep_the_run_going(mine):
    """Code starts a program that goes on by itself for a minute and a half, and ends. The run ends well, within
    seconds, with the line the code printed; the program still runs."""
    done = mine.root / "done"
    code = STARTS_A_PROGRAM.format(program=PROGRAM.format(done=str(done)))
    flow = write_flow(mine, {"leaves": python(code, (), (), environment=True)})
    try:
        started = time.monotonic()
        result, run_id, status = run(mine, flow)
        took = time.monotonic() - started
    finally:
        done.write_text("")

    assert_succeeded(mine, result, run_id, status)
    assert logs(mine, run_id, "leaves") == ["line 0"]
    assert took < 45, f"the run went on for {took:.0f} s"


def test_a_loop_whose_short_code_runs_for_each_item_goes_to_the_next_item_as_soon_as_the_code_has_ended(mine):
    """A Loop runs one line of code in your Python environment for each of 8 items, one after the other. The next item
    begins as soon as the code of the last has ended: from one line in the Log to the next it takes well under a
    second (the quickest of them: a machine may pause)."""
    flow = write_flow(mine, {
        "items": python("output = list(range(8))", ()), "each": {"type": "logic.loop"},
        "job": {**python("print('item', input)\noutput = input", environment=True), "inside": "each"},
    }, ["items.output -> each.items", "each.item -> job.input"])

    result, run_id, status = run(mine, flow)

    assert_succeeded(mine, result, run_id, status)
    said = mine.query("SELECT ts FROM logs WHERE run_id=? AND message LIKE '%] item _' ORDER BY rowid", run_id)
    at = [dt.datetime.fromisoformat(ts) for (ts,) in said]
    assert len(at) == 8, report(mine, run_id)
    took = [(after - before).total_seconds() for before, after in zip(at, at[1:])]
    assert min(took) < 1.0, f"seconds from one item to the next: {took}"


FAILS_TWICE = """
with open("tried.txt", "a+") as tried:
    tried.write(f"{input} ")
    tried.seek(0)
    if tried.read().count("1") < 3 and input == 1:
        raise ConnectionError("the server is away")
output = input * 10
"""


def test_an_item_whose_code_failed_is_tried_again_after_the_others_in_your_environment_too(mine):
    """A Loop tries a failed item again after the others. The code inside runs in your Python environment, with a Retry
    of two attempts; for the first item both fail, as a server is away. After the second item, which may run while the
    first waits for its second attempt, it is tried again, and works: the run ends well, with both results."""
    flow = write_flow(mine, {
        "items": python("output = [1, 2]", ()),
        "each": {"type": "logic.loop", "config": {"if_one_fails": "try it again after the others", "wait": "0"}},
        "job": {**python(FAILS_TWICE, environment=True), "inside": "each",
                "retry": {"policy": "fixed", "delay": 0, "max_attempts": 2}},
        "total": python("print(input)", outputs=()),
    }, ["items.output -> each.items", "each.item -> job.input", "job.output -> each.result",
        "each.results -> total.input"])

    result, run_id, status = run(mine, flow)

    assert_succeeded(mine, result, run_id, status)
    tried = (mine.root / "tried.txt").read_text(encoding="utf-8").split()
    assert (sorted(tried), tried[-1]) == (["1", "1", "1", "2"], "1"), tried
    assert logs(mine, run_id, "total") == ["[10, 20]"]


@pytest.mark.invariant("FX-2")
def test_code_runs_in_your_environment_on_a_computer_whose_own_letters_are_not_utf_8(mine):
    """A computer writes text files in an alphabet of its own unless told otherwise, as Windows does, and here as Linux
    does without a language: plain English letters only. Code in your Python environment runs there as anywhere."""
    mine.env |= {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}

    result, run_id, status = run(mine, write_flow(mine, {"talk": python("print('ran')", (), (), environment=True)}))

    assert_succeeded(mine, result, run_id, status)
    assert logs(mine, run_id, "talk") == ["ran"]


# --- what it gives back ---------------------------------------------------------------------------------------------

PIN = "ß7ñ"  # (shorter than 4 characters: nothing hides it inside a text)
DIGEST = "output = hashlib.sha256(json.dumps([same, inside]).encode()).hexdigest()"


@pytest.mark.invariant("CR-5")
def test_a_password_that_code_passes_on_stays_one_however_short_and_wherever_it_is(mine):
    """Ask User gives a password of 3 characters to code in your Python environment, which passes it on as it is and
    inside a dict and a list. The next block gets it as you typed it. Run history shows it as ***, and no file of the
    run holds it."""
    mine.set_secret("DOOR.pin", PIN)
    flow = write_flow(mine, {
        "ask": {"type": "logic.ask_user", "config": {"prompt": "The PIN?", "kind": "password", "secret": "DOOR.pin"}},
        "through": python("same = pin\ninside = {'who': 'ana', 'pins': [pin, 'none']}", ("pin",), ("same", "inside"),
                          environment=True),
        "after": python(f"import hashlib, json\n{DIGEST}", ("same", "inside")),
    }, ["ask.answer -> through.pin", "through.same -> after.same", "through.inside -> after.inside"])

    result, run_id, status = run(mine, flow)

    assert_succeeded(mine, result, run_id, status)
    got = [PIN, {"who": "ana", "pins": [PIN, "none"]}]
    assert hashlib.sha256(json.dumps(got).encode()).hexdigest() in report(mine, run_id)
    ((shown,),) = mine.query("SELECT previews FROM blocks WHERE run_id=? AND block='through'", run_id)
    assert shown.count("***") >= 2 and "ana" in shown and "none" in shown, shown
    assert stored_with(mine, PIN) == []


# --- what a refusal says --------------------------------------------------------------------------------------------

def test_before_there_is_an_environment_the_error_says_so_and_where_to_create_one(env):
    """A block is set to run in your Python environment, and there is none yet: it fails, saying that and where to
    create it."""
    result, run_id, status = run(env, write_flow(env, {"job": python("output = 1", (), environment=True)}))

    assert (result.returncode, status) == (1, "failed"), report(env, run_id)
    assert error_of(env, run_id, "job").endswith(
        ": this block runs in your Python environment, but there is none yet: "
        "create it under Tools → Python environment")


def test_a_table_for_an_environment_without_pandas_the_error_says_what_to_install_and_that_the_code_did_not_run(mine):
    """A block set to run in your Python environment gets a table, and pandas is not installed there: it fails before
    its code runs, saying what needs pandas, how to install it (in the window or with a command) and that the code did
    not run."""
    assert importlib.util.find_spec("pandas") is None, "this test needs a Python without pandas"
    flow = write_flow(mine, {
        "sales": {"type": "data.duckdb_sql", "config": {"inputs": [], "sql": "select 'EU' as region, 10 as total"}},
        "job": python("open('ran.txt', 'w').close()", ("table",), (), environment=True)}, ["sales.result -> job.table"])

    result, run_id, status = run(mine, flow)

    assert (result.returncode, status) == (1, "failed"), report(mine, run_id)
    assert error_of(mine, run_id, "job").endswith(
        ": a table among this block's inputs arrives as a pandas DataFrame, which needs pandas and pyarrow in your "
        "Python environment: install them under Tools → Python environment (or taskloom env pip install pandas "
        "pyarrow). Your code did not run.")
    assert not (mine.root / "ran.txt").exists()
