"""A stored value shows as *** whatever it is made of and whatever other value it holds or begins with: found missing
by mutation testing of the credentials (docs/promises/credentials.mutants.yaml)."""

import polars as pl
import pytest

import test_credentials_refs
from test_credentials_refs import log_of, write_flow
from test_credentials_sinks import code, stored_with, table_cells
from test_credentials_store import plant, run, told, write_cards

in_environment = test_credentials_refs.in_environment
python_environment = test_credentials_refs.python_environment
assert in_environment and python_environment  # (fixtures these tests use)

SIGNS = "?!%~-+"  # no letter and no digit
ENDED = "Tern-5521\n"  # a value stored with its line break
WINDOWS = "Xerus-1\r\nXerus-2"  # of two lines, as Windows ends them
START, LONGER = "plover-31", "plover-31-Dune"  # one begins with the other
CROSSED = "X-4410-Lynx-X\n"  # begins and ends with an X, and is stored with its line break
INNER, OUTER = "stork-77", "a-stork-77-Reed"  # one holds the other


@pytest.fixture
def values(env, credential_store):
    rows = {"signs": SIGNS, "ended": ENDED, "windows": WINDOWS, "start": START, "longer": LONGER,
            "inner": INNER, "outer": OUTER, "crossed": CROSSED}
    write_cards(env, {"ODD": {"rows": dict.fromkeys(rows)}})
    plant(credential_store, {f"ODD.{key}": value for key, value in rows.items()})


@pytest.mark.invariant("CR-5")
def test_a_value_of_signs_only_and_one_that_ends_a_line_show_as_stars_and_the_line_after_stays_one(env, values):
    """Python Code prints, and writes straight to the output, a value of signs only, and a value stored with a line
    break at its end with a word after it: each shows as ***, and the word stays on the line after. It prints a value of
    two lines as Windows ends them, a line at a time: *** alone."""
    path = write_flow(env, {"show": code(
        'import os, sys\n'
        'signs, ended = secret("ODD.signs"), secret("ODD.ended")\n'
        'print(f"printed {signs} .")\n'
        'print(f"card {ended}after it")\n'
        'print("two lines")\n'
        'for line in secret("ODD.windows").splitlines():\n'
        '    print(line)\n'
        'sys.stdout.flush()\n'
        'os.write(1, f"written {signs} .\\nraw {ended}next to it\\n".encode())\n')})

    result = run(env, path)

    said = told(env, result)
    assert result.returncode == 0, said
    written = result.stdout.replace("\r\n", "\n").splitlines()
    printed = log_of(env, "show").splitlines()
    for lines, first, then in ((printed, "printed *** .", None), (printed, "card ***", "after it"),
                               (printed, "two lines", "***"), (written, "written *** .", None),
                               (written, "raw ***", "next to it")):
        assert first in lines, said
        assert then is None or lines[lines.index(first) + 1] == then, said
    assert stored_with(env, SIGNS, ENDED.strip()) == []


@pytest.mark.invariant("CR-5")
def test_a_value_stored_with_its_line_break_that_begins_and_ends_with_an_x_shows_as_stars_whole(env, values):
    """Python Code prints a value that begins and ends with an X, stored with a line break at its end: the Log shows
    ***, with no letter of it beside."""
    path = write_flow(env, {"show": code('print("card", secret("ODD.crossed"))')})

    result = run(env, path)

    said = told(env, result)
    assert result.returncode == 0, said
    assert "card ***" in log_of(env, "show").splitlines(), said


@pytest.mark.invariant("CR-5")
def test_a_cell_with_a_value_that_begins_with_another_is_kept_as_three_stars_whole(env, values):
    """Both values are read; a table's cell holds the longer: the run keeps it as ***, with nothing of its end."""
    path = write_flow(env, {"make": code(
        'import polars as pl\n'
        'start = secret("ODD.start")\n'
        'result = pl.DataFrame({"name": ["svc"], "token": [secret("ODD.longer")]})\n', outputs=["result"])})

    result = run(env, path)

    assert result.returncode == 0, told(env, result)
    kept = [table_cells(p) for p in env.root.rglob("*.parquet") if "token" in pl.read_parquet(p).columns]
    assert kept and all(cells == ["svc", "***"] for cells in kept), kept


@pytest.mark.invariant("CR-5")
def test_the_variables_of_code_that_fails_show_a_value_that_holds_another_as_three_stars_whole(env, values,
                                                                                               in_environment):
    """Code reads two values, one inside the other, and fails: its report of the variables shows *** for each."""
    path = write_flow(env, {"work": code(
        'inner, outer = secret("ODD.inner"), secret("ODD.outer")\n'
        'login = "Bearer " + outer\n'
        'raise RuntimeError("no answer")\n', in_environment=in_environment)})

    result = run(env, path)

    said = told(env, result)
    assert result.returncode != 0 and "Variables:" in said, said
    assert "login = Bearer ***" in " ".join(said.replace("'", "").split()), said
    assert "Reed" not in said and "a-***" not in said, said
