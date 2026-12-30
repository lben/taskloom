"""Your own Python environment, for Python Code blocks that need packages Taskloom does not include.

It is an ordinary virtual environment in <Taskloom folder>/python-env, made from a Python
installed on this computer. Install packages into it with `taskloom env pip install NAME`
(your pip settings, such as a company package mirror, apply). A Python Code block with
"use_environment" runs there, in its own process.
"""

from __future__ import annotations

import contextlib
import hashlib
import itertools
import os
import pickle
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .launch import frozen, not_started

# The helper's exit code (its sys.exit(3)) when a table among the inputs cannot be read as a pandas DataFrame.
NO_PANDAS = 3

# Your code's stdout and stderr in the environment's Python: a pipe to Taskloom, each line in it as it is printed. A
# flush, as at the end of each line, returns once Taskloom has stored all before it, so a run that is stopped or killed
# keeps it: it writes `mark`, which Taskloom answers with a byte (_run_helper). Run by HELPER with names of its own:
# sys.stdout holds them until Python has ended, and yours must be let go before (then a file your code left open is
# written).
STORED = r'''
import atexit, io, os, sys, threading

class Stored(io.FileIO):
    def write(self, data):
        left = data = memoryview(data).tobytes()
        with one:
            while left:  # (None: the pipe is full, and a program your code ran made it one that does not wait)
                left = left[super().write(left) or 0:]
        return len(data)

    def flush(self):
        super().flush()
        if asks:
            with one:
                asks.write(mark)  # (short: in one piece, whatever else writes to the pipe)
                answers.read(1)  # (nothing: Taskloom has ended)

one = threading.RLock()  # one thread at a time writes, or asks and takes its answer
# (Pipe ends of their own: your code may point 1 elsewhere for a while. Its own stdin is at its end.)
asks, answers = Stored(os.dup(1), "wb"), io.FileIO(os.dup(0))
ended, closed = os.pipe()
os.close(closed)
os.dup2(ended, 0)
os.close(ended)
# In UTF-8, as Taskloom reads it (on Windows it would otherwise be the ANSI code page, e.g. cp1252): what you print
# reaches the log as written, so a password in it is masked.
sys.stdout = sys.__stdout__ = io.TextIOWrapper(Stored(1, "wb", closefd=False), encoding="utf-8", line_buffering=True)
sys.stderr = sys.__stderr__ = io.TextIOWrapper(Stored(2, "wb", closefd=False), encoding="utf-8",
                                               errors="backslashreplace", line_buffering=True)
# Python's end stops the daemon threads where they are, one of them maybe holding `one`: the main thread takes it first.
atexit.register(lambda: one.acquire())

def forked():  # in a process your code forked: it only writes (the answers are for the process it came from)
    global one, asks
    one, asks = threading.RLock(), None

if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=forked)
'''

# Runs inside the environment's Python, so it may only use the standard library (and pandas, to
# read the tables among the inputs; pandas/polars/pyarrow for the DataFrames your code sets).
HELPER = r'''
import hashlib, pickle, sys
result_file = sys.argv[1]
# Never written to disk: it can hold passwords. (Its length comes first: the pipe stays open.)
job = pickle.loads(sys.stdin.buffer.read(int.from_bytes(sys.stdin.buffer.read(8), "big")))

exec(job["stored"], {"mark": job["mark"]})  # sys.stdout and sys.stderr from here on (STORED)

def as_dataframes(value):
    """Every table, at any depth, as a pandas DataFrame read from its Parquet file."""
    if isinstance(value, dict):
        if "__table__" in value:
            import pandas
            return pandas.read_parquet(value["__table__"])
        return {k: as_dataframes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [as_dataframes(v) for v in value]
    return value

def secret(name):
    """The value of the credential `name` (CARD.key) the code names as text: Taskloom read it before it ran."""
    if name not in job["credentials"]:
        raise LookupError(f"secret({name!r}): write the name in the code as text, e.g. secret(\"UAT.password\")")
    return job["credentials"][name]

namespace = {"params": job["params"], "log": lambda *a: print(*a), "secret": secret}
try:
    namespace.update((name, as_dataframes(value)) for name, value in job["inputs"].items())
except ImportError as error:  # no pandas, or no pyarrow for it to read Parquet with: Taskloom says what to install
    print(error, flush=True)
    sys.exit(3)  # NO_PANDAS
import inspect, linecache, types
given = set(namespace)  # params, log, secret and the inputs: not among the variables your code created
filename = job["name"] + ".py"
linecache.cache[filename] = (len(job["code"]), None, job["code"].splitlines(True), filename)

def fail(error):
    """Report the error in your code with the values of your variables, then end with it (the last lines)."""
    shown = {k: v for k, v in namespace.items() if k not in ("params", "log") and not k.startswith("__")
             and not isinstance(v, (types.ModuleType, types.FunctionType, type))}
    if shown:
        print("Variables:")
        for name, value in shown.items():
            text = repr(value)
            for secret in job["secrets"]:  # scrub, then cut: a cut must not leave part of a password
                text = text.replace(secret, "***")
            line = ' '.join(text.split())
            if len(line) > 300:  # cut, it says how many characters the whole has: never silently
                line = f"{line[:300]}… ({len(text):,} characters)"
            print(f"  {name} = {line}")
    tb = error.__traceback__.tb_next  # from your code on, not this file's
    try:
        from rich.console import Console
        from rich.traceback import Traceback
        Console(width=110, color_system=None).print(
            Traceback.from_exception(type(error), error, tb, extra_lines=2, word_wrap=True))
    except ImportError:
        import traceback
        traceback.print_exception(type(error), error, tb, file=sys.stdout)
    sys.stdout.flush()
    sys.exit(1)

try:
    exec(compile(job["code"], filename, "exec"), namespace)
except SystemExit as error:  # sys.exit() ends your code there; 0 (or nothing) means it went well
    if error.code not in (None, 0):
        fail(error)
except Exception as error:
    fail(error)

def as_marks(value, name):
    """value with each DataFrame in it (also inside dicts, lists and tuples, at any depth) written to a Parquet file
    of its own (output.parquet; inside it by position, e.g. output.4.0.parquet), as {"__table__": its path}."""
    kind = (type(value).__module__.split(".")[0], type(value).__name__)
    if kind in (("pandas", "DataFrame"), ("polars", "DataFrame"), ("pyarrow", "Table")):
        path = f"{job['workspace']}/{name}.parquet"
        if kind[0] == "pandas":
            value.to_parquet(path, index=False)
        elif kind[0] == "polars":
            value.write_parquet(path)
        else:
            import pyarrow.parquet
            pyarrow.parquet.write_table(value, path)
        return {"__table__": path}
    if type(value) is dict:
        return {k: as_marks(v, f"{name}.{i}") for i, (k, v) in enumerate(value.items())}
    if type(value) in (list, tuple):
        return type(value)(as_marks(v, f"{name}.{i}") for i, v in enumerate(value))
    return value

def packed(value, name):
    """value pickled on its own (so Taskloom can tell apart one it cannot read), or why it cannot be passed on."""
    try:
        return pickle.dumps(as_marks(value, name), protocol=4)
    except Exception as error:  # e.g. an open file or connection
        return str(error) or type(error).__name__

# Outputs your code does not assign are not produced; but output, unless it assigns it, is a dict of the variables it
# created (not modules, functions, classes or names starting with _).
result = {"outputs": {name: packed(namespace[name], name) for name in job["outputs"] if name in namespace},
          "variables": None}
if "output" in job["outputs"] and "output" not in namespace:
    created = [(k, v) for k, v in namespace.items() if k not in given and not k.startswith("_")
               and not (isinstance(v, types.ModuleType) or inspect.isroutine(v) or inspect.isclass(v))]
    result["variables"] = {k: packed(v, f"output.{i}") for i, (k, v) in enumerate(created)}
with open(result_file, "wb") as f:  # (masked: see pyenv.masked)
    data = pickle.dumps(result, protocol=4)
    stream = hashlib.shake_256(job["key"]).digest(len(data))
    f.write((int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")).to_bytes(len(data), "big"))
'''


def masked(data: bytes, key: bytes) -> bytes:
    """The outputs' file as the helper writes it, and read back: `data` XOR a stream made from `key` (SHAKE-256).
    Outputs can hold passwords: masked so, with a key only the job carries (through the pipe), no file holds one."""
    stream = hashlib.shake_256(key).digest(len(data))
    return (int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")).to_bytes(len(data), "big")


def env_dir(home) -> Path:
    """The python_env setting (an environment you already had), else <Taskloom folder>/python-env."""
    configured = home.settings().get("python_env")
    return Path(configured).expanduser() if configured else home.root / "python-env"


def python_in(folder: Path) -> Path:
    return folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def env_python(home) -> Path:
    return python_in(env_dir(home))


def base_python(home) -> list[str]:
    """The Python used to create the environment: the python setting, else one found on this computer."""
    configured = home.settings().get("python")
    if configured:
        return [str(Path(configured).expanduser())]
    if not frozen():
        return [sys.executable]
    if sys.platform == "win32" and shutil.which("py"):
        return ["py", "-3"]
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found and "WindowsApps" not in found:  # the Microsoft Store placeholder is not a Python
            return [found]
    raise FileNotFoundError("no Python found on this computer: install Python 3.8 or newer, then set its "
                            "path under Tools → Settings → Python (or the python setting)")


CREATE_SECONDS = 600  # creating an environment (pip included): minutes on a slow disk
VERSION_SECONDS = 30


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def create(home, python: str | None = None) -> str:
    command = [python] if python else base_python(home)
    try:
        result = subprocess.run(command + ["-m", "venv", str(env_dir(home))], capture_output=True, text=True,
                                creationflags=_no_window(), timeout=CREATE_SECONDS)
    except OSError as e:  # named here: on Windows the error does not say which file
        raise OSError(f"could not start the Python {command[0]}: {e.strerror or e}") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"could not create the environment: Python had not finished after "
                           f"{CREATE_SECONDS // 60} minutes") from None
    if result.returncode != 0:
        raise RuntimeError(f"could not create the environment: {result.stderr.strip() or result.stdout.strip()}")
    return f"created {env_dir(home)} ({python_version(env_python(home))})"


def python_version(python) -> str:
    """What `python --version` says, e.g. "Python 3.12.4"; a Python that does not answer in time is said so."""
    try:
        return subprocess.run([str(python), "--version"], capture_output=True, text=True, creationflags=_no_window(),
                              timeout=VERSION_SECONDS).stdout.strip()
    except subprocess.TimeoutExpired:
        return f"it did not say its version within {VERSION_SECONDS} s"
    except OSError as e:
        return not_started(python, e.strerror)


def pip(home, args: list[str]) -> int:
    """Run pip in the environment, printing its output as it goes."""
    if not env_python(home).exists():
        raise FileNotFoundError("there is no Python environment yet: create it first (taskloom env create)")
    # Through a pipe: without a window on Windows, pip would otherwise print to a hidden console. In UTF-8 (on
    # Windows a pipe would get the ANSI code page), passed on as it is: the editor reads Taskloom's output as UTF-8.
    proc = subprocess.Popen([str(env_python(home)), "-m", "pip", *args], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=_no_window(),
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    for line in proc.stdout:
        sys.stdout.buffer.write(line)
        sys.stdout.flush()
    return proc.wait()


def _portable(value, table_type, secret_type):
    """Inputs as plain Python values the environment can unpickle without Taskloom installed."""
    if isinstance(value, table_type):
        return {"__table__": str(value.path)}
    if isinstance(value, secret_type):
        return str.__str__(value)
    if isinstance(value, dict):
        return {k: _portable(v, table_type, secret_type) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_portable(v, table_type, secret_type) for v in value]
    if value is None or isinstance(value, (str, int, float, bool, bytes)) or type(value).__module__ == "datetime":
        return value
    return str(value)


def _run_helper(ctx, command: list[str], job: dict, to_log) -> tuple[int, list[str]]:
    """Run the helper on `job`, logging each line it prints as it comes, with `to_log` (see run_code): (its exit code,
    the lines). It waits for each line to be logged (STORED), and is answered whatever became of the line."""
    from .engine import Cancelled

    printer, printed = to_log
    mark = b"\0" + os.urandom(16).hex().encode() + b"\0\n"  # (no output holds it)
    data = pickle.dumps({**job, "stored": STORED, "mark": mark}, protocol=4)
    lines: list[str] = []
    errors: list[Exception] = []

    def read():
        begun = b""  # (a line whose end is still to come)
        for raw in itertools.chain(proc.stdout, [b""]):
            begun += raw.removesuffix(mark)
            if raw.endswith(mark):
                with contextlib.suppress(OSError):  # (the helper has ended)
                    os.write(proc.stdin.fileno(), b".")
            elif begun:
                line, begun = begun.decode(errors="replace").rstrip("\r\n"), b""  # (\r\n: a line's end on Windows)
                lines.append(line)
                printer(line)

    def read_all():
        try:
            read()
        except Exception as error:  # a line could not be logged, e.g. the disk is full: the code ends with it, below
            errors.append(error)

    proc = subprocess.Popen(command, cwd=os.getcwd(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=_no_window())
    reader = threading.Thread(target=read_all, daemon=True)
    reader.start()
    try:
        proc.stdin.write(len(data).to_bytes(8, "big") + data)
        proc.stdin.flush()
    except OSError:
        pass  # it failed before reading its job; the error is in its output
    while proc.poll() is None and not errors:
        if ctx.cancelled:
            proc.kill()
            proc.wait()
            reader.join(1)  # what it had printed (not longer: a program the code started may hold the pipe open)
            printed()
            raise Cancelled()
        ctx._attempt_cancel.wait(0.1)
    if errors:
        proc.kill()
        proc.wait()
    reader.join(5)
    if errors:
        raise errors[0]
    printed()
    return proc.returncode, lines


def run_code(ctx, code: str, inputs: dict, outputs: list[str], credentials: dict, to_log) -> tuple[dict, dict]:
    """Run a Python Code block's code in the environment: (its outputs, {variable left out of output: why}).
    `credentials`: {CARD.key: its value} for the code's secret(). `to_log`: the block's print() and what logs the lines
    it holds (logic._printer), which hide a secret as in Taskloom's own Python."""
    from .engine import HIDDEN, Failed, HiddenStr, SecretStr, _map_marks, redact, secret_forms
    from .table import Table

    python = env_python(ctx.home)
    if not python.exists():
        raise FileNotFoundError("this block runs in your Python environment, but there is none yet: "
                                "create it under Tools → Python environment")
    work = ctx.new_path("env")
    work.mkdir(exist_ok=True)
    helper, result_file = work / "helper.py", work / "result.pickle"
    helper.write_text(HELPER, encoding="utf-8")
    # Inputs and credentials can hold passwords (Ask User, secrets): they go through a pipe, never to a file or the
    # environment.
    # "secrets": what to mask in the Variables report, as redact() does.
    job = {"code": code, "outputs": outputs, "workspace": str(work), "name": ctx.block_id,
           "params": _portable(ctx.params, Table, SecretStr),
           "inputs": {k: _portable(v, Table, SecretStr) for k, v in inputs.items()},
           "credentials": credentials, "secrets": secret_forms(), "key": os.urandom(32)}
    code_ended, lines = _run_helper(ctx, [str(python), "-I", str(helper), str(result_file)], job, to_log)
    if code_ended == NO_PANDAS:
        raise RuntimeError("a table among this block's inputs arrives as a pandas DataFrame, which needs pandas "
                           "and pyarrow in your Python environment: install them under Tools → Python environment "
                           "(or taskloom env pip install pandas pyarrow). Your code did not run.")
    if code_ended != 0:
        told = redact("\n".join(lines)).split("\n")  # (hidden, then cut: a cut must not leave part of a password)
        raise RuntimeError("the code failed in your Python environment:\n" + "\n".join(told[-30:]))
    if not result_file.exists():
        raise RuntimeError("the code ended its Python process (with exit code 0) before Taskloom had its outputs, as "
                           "os._exit(0) does. To end your code early, write sys.exit(), which passes on what it set "
                           "before, e.g. import sys; output = 42; sys.exit(). If a library ended it, run that part in "
                           'a process of its own, e.g. subprocess.run([sys.executable, "part.py"])')
    try:
        result = pickle.loads(masked(result_file.read_bytes(), job["key"]))
    finally:
        result_file.unlink(missing_ok=True)
    secrets = _secret_values(inputs) | _secret_values(ctx.params)

    def restore(value):  # a password that comes back out is still a password (a hidden cookie still hidden)
        if isinstance(value, str) and value in secrets:
            return HiddenStr(value) if value in HIDDEN else SecretStr(value)
        if isinstance(value, dict):
            return {k: restore(v) for k, v in value.items()}
        if isinstance(value, list):
            return [restore(v) for v in value]
        return value

    def unpacked(data) -> tuple:
        """(the value with its tables as Tables, None), or (None, why it cannot be passed on)."""
        if isinstance(data, str):
            return None, data
        try:
            return restore(_map_marks(pickle.loads(data), Table)), None
        except Exception as error:  # e.g. a pandas Series: Taskloom's own Python has no pandas
            return None, f"Taskloom's own Python cannot read it: {error}"

    produced, left_out = {}, {}
    for name, data in result["outputs"].items():
        value, why = unpacked(data)
        if why is not None:
            raise Failed(f"{name} cannot be passed on to the next blocks: {why}")
        produced[name] = value
    if result["variables"] is not None:
        produced["output"] = {}
        for name, data in result["variables"].items():
            value, why = unpacked(data)
            if why is None:
                produced["output"][name] = value
            else:
                left_out[name] = why
    return produced, left_out


def _secret_values(value) -> set[str]:
    from .engine import SecretStr

    if isinstance(value, SecretStr):
        return {str.__str__(value)}
    if isinstance(value, dict):
        return set().union(*(_secret_values(v) for v in value.values())) if value else set()
    if isinstance(value, (list, tuple)):
        return set().union(*(_secret_values(v) for v in value)) if value else set()
    return set()
