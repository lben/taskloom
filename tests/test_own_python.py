"""Python Code in your own Python environment (taskloom/pyenv.py) keeps what it keeps in Taskloom's own Python: a stored
secret's value never shows, whatever its shape and however the code prints it; the last lines printed are in the Log;
and code that ends its Python process says so. Through the real `taskloom run`, with Run history read as the editor
reads it. Your environment is the Python that runs these tests: nothing is installed."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_everyday_mutants_python import PROGRAM, STARTS_A_PROGRAM
from tests.test_python_default_output import assert_succeeded, logs, python, received, report, run, use, write_flow

SHAPES = {
    "one_line": "Made-Up-Ab1",
    "ends_in_spaces": "Made-Up-Bc2  ",
    "ends_in_a_tab": "Made-Up-Cd3\t",
    "begins_with_spaces": "  Made-Up-De4",
    "begins_with_a_tab": "\tMade-Up-Ef5",
    "one_line_and_its_end": "Made-Up-Fg6\n",
    "several_lines": "Made-Up-Gh7\nMade-Up-Hj8",
    "begins_with_an_empty_line": "\nMade-Up-Jk9\nMade-Up-Km1",
    "begins_with_two_empty_lines": "\n\nMade-Up-Mn2\nMade-Up-Np3",
    "ends_with_a_line_end": "Made-Up-Pq4\nMade-Up-Qr5\n",
    "ends_with_an_empty_line": "Made-Up-Rs6\nMade-Up-St7\n\n",
    "blank_lines_inside": "Made-Up-Tu8\n\n  \nMade-Up-Uv9",
    "lines_with_spaces_at_both_ends": "  Made-Up-Vw1  \n\tMade-Up-Wx2\t\nMade-Up-Xy3 ",
    "windows_line_ends": "Made-Up-&Yz4\r\nMade-Up-Za5",
    "windows_line_ends_to_its_end": "Made-Up-&Ac6 \r\n\r\nMade-Up-Bd7\r\n",
}
WAYS = ["whole", "a line at a time", "a line at a time without the spaces at its end"]
PRINTS = f"""
import sys
shapes = {{{", ".join(f'"{name}": secret("SHAPES.{name}")' for name in SHAPES)}}}
for name, value in shapes.items():
    for out in (sys.stdout, sys.stderr):
        whole, by_line, stripped = {WAYS}
        print(name, whole, file=out)
        print(value, file=out)
        print(name, by_line, file=out)
        for line in value.splitlines():
            print(line, file=out)
        print(name, stripped, file=out)
        for line in value.splitlines():
            print(line.rstrip(), file=out)
print("only the first line:", shapes["several_lines"].splitlines()[0])
print("the end")
"""


@pytest.fixture
def mine(env):
    """The Taskloom folder's Python environment is this Python (Use an existing environment…)."""
    use(env, Path(sys.prefix))
    return env


BOTH = ["taskloom_s", "yours"]  # the block whose code runs in Taskloom's own Python, and that in your environment


def in_both(env, code: str) -> Path:
    """A flow that runs `code` in both."""
    return write_flow(env, {block: python(code, (), (), environment=block == "yours") for block in BOTH})


def said_by_both(env, run_id) -> dict[str, list[str]]:
    """The lines in the Log of each of the two, blank ones aside."""
    return {block: [line for line in "\n".join(logs(env, run_id, block)).splitlines() if line.strip()]
            for block in BOTH}


@pytest.mark.invariant("CR-5")
def test_a_secret_of_any_shape_shows_as_stars_however_it_is_printed_in_your_python_as_in_taskloom_s_own(mine):
    """Code prints secrets of every shape (one line or several; spaces, tabs or empty lines at either end or inside;
    Windows' line ends) whole, a line at a time, and so without the spaces at each line's end, to its output and to its
    errors. In Taskloom's own Python and in your environment the Log is the same: each secret is one line, ***, and
    every other line is there, in order (blank lines aside); a secret's first line printed alone shows, as it did."""
    for name, value in SHAPES.items():
        mine.set_secret(f"SHAPES.{name}", value)

    result, run_id, status = run(mine, in_both(mine, PRINTS))

    assert_succeeded(mine, result, run_id, status)
    expected = [line for name in SHAPES for _ in ("stdout", "stderr") for way in WAYS
                for line in (f"{name} {way}", "***")] + ["only the first line: Made-Up-Gh7", "the end"]
    said = said_by_both(mine, run_id)
    assert [(block, line) for block in BOTH for line in said[block] if line not in expected] == []
    assert said == dict.fromkeys(BOTH, expected)


@pytest.mark.invariant("CR-5")
def test_the_line_after_a_secret_that_was_stored_with_its_line_end_stays_a_line_of_its_own(mine):
    """A secret was stored with a line end after it, as a program's output or a file has it, and it is the only one the
    code uses. Printed between two lines, in Taskloom's own Python and in your environment, it is ***, a line alone."""
    mine.set_secret("ONE.key", SHAPES["one_line_and_its_end"])
    code = 'print("before")\nprint(secret("ONE.key"))\nprint("after")'

    result, run_id, status = run(mine, in_both(mine, code))

    assert_succeeded(mine, result, run_id, status)
    assert said_by_both(mine, run_id) == dict.fromkeys(BOTH, ["before", "***", "after"])


@pytest.mark.invariant("CR-5")
def test_the_last_lines_that_a_failure_tells_hide_a_secret_longer_than_they_are(mine):
    """Code prints a secret of 40 lines, the last of which ends in spaces, and its process ends at once with an error.
    The failure tells the last 30 lines printed: no line of the secret is in it, nor in what `taskloom run` prints."""
    lines = [f"Made-Up-Line-{i:02}" for i in range(40)]
    mine.set_secret("LONG.key", "\n".join(lines) + "  ")
    code = 'import os\nprint("before")\nprint(secret("LONG.key"))\nos._exit(7)'

    result, run_id, status = run(mine, write_flow(mine, {"crash": python(code, (), (), environment=True)}))

    assert (result.returncode, status) == (1, "failed"), report(mine, run_id)
    error, = mine.query("SELECT error FROM blocks WHERE run_id=? AND block='crash'", run_id)[0]
    assert error.endswith("the code failed in your Python environment:\nbefore\n***")
    assert not [line for line in lines if line in result.stdout + result.stderr + report(mine, run_id)]


@pytest.mark.invariant("FX-2")
def test_the_last_line_is_in_the_log_also_when_a_program_the_code_started_goes_on(mine):
    """Code that uses a secret which begins with an empty line (so any line's end may begin it) prints a line, starts a
    program that goes on by itself, and ends. The run ends well, and the line is in the Log."""
    mine.set_secret("BLANK.key", SHAPES["begins_with_an_empty_line"])
    done = mine.root / "done"
    code = 'key = secret("BLANK.key")' + STARTS_A_PROGRAM.format(program=PROGRAM.format(done=str(done)))
    try:
        result, run_id, status = run(mine, write_flow(mine, {"leaves": python(code, (), (), environment=True)}))
    finally:
        done.write_text("")

    assert_succeeded(mine, result, run_id, status)
    assert logs(mine, run_id, "leaves") == ["line 0"]


GOES_ON = """
import os, time
open({begun!r}, "w").close()
while not os.path.exists({done!r}):
    time.sleep(0.05)
"""
SLOW_MACHINE = """
import sys, threading
wait, join = threading.Event.wait, threading.Thread.join
threading.Event.wait = lambda self, seconds=None: wait(self, seconds and seconds * 4)
threading.Thread.join = lambda self, seconds=None: join(self, seconds and seconds * 4)
from taskloom.cli import main
sys.exit(main())
"""


@pytest.mark.invariant("FX-2")
def test_the_last_line_is_in_the_log_also_when_you_stop_a_run_whose_code_started_a_program_that_goes_on(mine):
    """Code that uses a secret which begins with an empty line (so any line's end may begin it) prints a line, starts a
    program that goes on by itself, and goes on too. You press Stop: the run ends stopped, and the line is in the Log.
    (Every wait of the run is four times as long, so that a machine that pauses for a second or two changes
    nothing.)"""
    mine.set_secret("BLANK.key", SHAPES["begins_with_an_empty_line"])
    begun, done = mine.root / "begun", mine.root / "done"
    code = 'key = secret("BLANK.key")' + STARTS_A_PROGRAM.format(
        program=PROGRAM.format(done=str(done))) + GOES_ON.format(begun=str(begun), done=str(done))
    flow = write_flow(mine, {"leaves": python(code, (), (), environment=True)})
    with subprocess.Popen([sys.executable, "-c", SLOW_MACHINE, "run", str(flow), "--interactive"], env=mine.env,
                          cwd=mine.root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as running:
        try:
            until = time.monotonic() + 90
            while not begun.exists() and running.poll() is None and time.monotonic() < until:
                time.sleep(0.05)
            running.stdin.write(b'{"cancel": true}\n')  # (what the editor's Stop sends)
            running.stdin.flush()
            running.wait(90)
        finally:
            done.write_text("")

    run_id, status = mine.last_run()
    assert begun.exists() and status == "cancelled", report(mine, run_id)
    assert logs(mine, run_id, "leaves") == ["line 0"]


@pytest.mark.invariant("FX-2")
def test_what_a_printed_line_ends_with_is_in_the_log_as_it_was_printed(mine):
    """Code prints a size that ends in XX, a line that ends in two spaces and one that ends in a tab. In Taskloom's own
    Python and in your environment the Log has the three as they were printed."""
    printed = ["size XX", "two spaces  ", "a tab\t"]

    result, run_id, status = run(mine, in_both(mine, "\n".join(f"print({line!r})" for line in printed)))

    assert_succeeded(mine, result, run_id, status)
    assert {block: logs(mine, run_id, block) for block in BOTH} == dict.fromkeys(BOTH, printed)


PRINTS_ELSEWHERE = """
import os

class Collected:
    said = ""
    def write(self, text):
        self.said += text

collected, name = Collected(), f"notes-{os.getpid()}.txt"
print("one", "two", sep=", ", file=collected)
with open(name, "w") as notes:
    print("noted", file=notes, flush=True)
    with open(name) as so_far:
        print([collected.said, so_far.read()])
"""


@pytest.mark.invariant("FX-2")
def test_print_into_a_file_or_an_object_of_yours_does_what_python_s_own_print_does(mine):
    """Code prints into an object of its own that can only take text, and into a file it opened, with flush=True: the
    text is in the file at once, before the file is closed. The same in Taskloom's own Python and in your environment;
    the Log has only what was printed to it."""
    result, run_id, status = run(mine, in_both(mine, PRINTS_ELSEWHERE))

    assert_succeeded(mine, result, run_id, status)
    assert said_by_both(mine, run_id) == dict.fromkeys(BOTH, ["['one, two\\n', 'noted\\n']"])


@pytest.mark.invariant("FX-2")
def test_code_that_ends_its_process_as_if_all_went_well_says_so_and_how_to_write_it(mine):
    """Code, or a library it uses, ends its Python process with exit code 0 before Taskloom has its outputs. The block
    fails, saying what happened and how to write it, with an example; and that example, as code, gives its output."""
    result, run_id, status = run(mine, write_flow(mine, {
        "ends": python('import os\noutput = 42\nprint("almost")\nos._exit(0)', (), environment=True)}))

    assert (result.returncode, status) == (1, "failed"), report(mine, run_id)
    error, = mine.query("SELECT error FROM blocks WHERE run_id=? AND block='ends'", run_id)[0]
    assert error == (
        "RuntimeError: the code ended its Python process (with exit code 0) before Taskloom had its outputs, as "
        "os._exit(0) does. To end your code early, write sys.exit(), which passes on what it set before, e.g. "
        "import sys; output = 42; sys.exit(). If a library ended it, run that part in a process of its own, e.g. "
        'subprocess.run([sys.executable, "part.py"])')
    assert logs(mine, run_id, "ends")[0] == "almost"

    example = error.partition("e.g. ")[2].partition(". If")[0]
    result, run_id, status = run(mine, write_flow(mine, {
        "ends": python(example, (), environment=True),
        "after": python('import json\nopen("got.json", "w").write(json.dumps(input))', outputs=())},
        ["ends.output -> after.input"]))

    assert_succeeded(mine, result, run_id, status)
    assert received(mine, run_id, "got.json") == 42
