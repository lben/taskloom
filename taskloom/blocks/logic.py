"""Logic blocks: Python code, conditions, waiting, lines (Splitter, Merger) and the Loop."""

from __future__ import annotations

import ast
import builtins
import datetime as dt
import inspect
import io
import linecache
import math
import os
import pickle
import re
import sys
import threading
import types
import unicodedata
from pathlib import Path

import polars as pl
from rich.console import Console
from rich import traceback as rich_traceback
from rich.traceback import Traceback

from .. import params as P, relay
from ..block import Block, fields, has_placeholders, ports, setting_label
from ..expr import evaluate, functions
from ..engine import Failed, SecretStr, _masked, inline, line_names, preview, several_lines
from ..flow import (ALL_LINES, AS_FINISHED, AT_MOST, AT_ONCE, EACH_LINE, GIVE_UP_AFTER, IF_ONE_FAILS, INDEX, ITEM, ITEMS,
                    LINE_ORDER, LINES, LINES_RUN, LOOP, MERGER, ONE_AFTER_ANOTHER, PASSES_ON, RESULT, RESULTS,
                    RUNS_AGAIN, SAME_TIME, SPLITTER, TRIES, WAIT, BlockSpec, block_config)
from ..rounds import GO_ON, STOP, TRY_AGAIN
from ..registry import LOCAL
from ..table import Table


class _Utf8Text(io.StringIO):
    encoding = "utf-8"  # so rich draws the same boxes and arrows on Windows


class CodeError(Exception):
    """An error in a Python Code block's code, with a readable report: the code around the
    failing line (a rich traceback) and the values of the variables at that moment."""

    def __init__(self, error: BaseException, filename: str, namespace: dict, helpers: set):
        tb = error.__traceback__
        while tb is not None and tb.tb_frame.f_code.co_filename != filename:
            tb = tb.tb_next  # start at the block's own code, not Taskloom's
        frames = []
        walk = tb
        while walk is not None:
            frames.append(walk)
            walk = walk.tb_next
        line = next((f.tb_lineno for f in reversed(frames) if f.tb_frame.f_code.co_filename == filename), None)
        super().__init__(f"{type(error).__name__}: {error}" + (f" (line {line})" if line else ""))
        console = Console(file=_Utf8Text(), width=110, color_system=None, record=True, legacy_windows=False)
        console.print(Traceback.from_exception(type(error), error, tb or error.__traceback__,
                                               extra_lines=2, word_wrap=True, show_locals=False))
        details = [console.export_text().rstrip()]
        details += _variables("Variables", {k: v for k, v in namespace.items() if k not in helpers})
        inner = frames[-1].tb_frame if frames else None
        if inner is not None and inner.f_code.co_name != "<module>":
            details += _variables(f"Variables in {inner.f_code.co_name}()", inner.f_locals)
        self.details = "\n".join(details)


def _variables(title: str, values: dict) -> list[str]:
    shown = {k: v for k, v in values.items() if not k.startswith("__") and not isinstance(v, types.ModuleType)
             and not inspect.isfunction(v) and not inspect.isclass(v)}
    if not shown:
        return []
    return [f"{title}:"] + [f"  {k} = {inline(v)}" for k, v in shown.items()]


class PythonCode(Block):
    type_id = "logic.python"
    title = "Python Code"
    description = 'Runs a few lines of Python that you write. Use it when no other block does what you need.'
    category = "Logic"
    has_done = True  # it may set none of its outputs
    own_code = True
    config = {
        "inputs": fields.Names(default=["input"], help="Variables your code receives.",
                               examples=["input", "sales, regions", "load_sales, ask_region"]),
        "outputs": fields.Names(default=["output"], outputs=True,
                                help="Variables your code sets; unset ones are not produced, but output, unless "
                                     "your code sets it, is a dict of every variable your code creates.",
                                examples=["output", "north, south", "result"]),
        "code": fields.Code("python", help="The Python your block runs. Each input is a variable named as in "
                                           "Inputs, params holds the flow's parameters and print() writes to the "
                                           "Log. Unless it sets output, output is a dict of every variable it "
                                           "creates; set output (or the other Outputs) to pass on something else.",
                            examples=["output = len(input)",
                                      'north = input[input["region"] == "North"]\noutput = north',
                                      'print(params["day"])\noutput = input'], script=True),
        "use_environment": fields.Bool(default=False, label="Run in my Python environment",
                                       help="Run in your own Python environment, with the packages "
                                            "you installed (Tools → Python environment)"),
    }
    # Only comments: as it is, the code runs and its output is {}, in your environment and in Taskloom's Python.
    new_config = {"use_environment": True, "code": """\
# Inputs are available as variables (default: `input`).
#
# ┌──────────────┐
# │  Load Sales  │─────► Python
# └──────────────┘
#
#   input = sales table
#
# ┌──────────────┐
# │  Load Sales  │──┐
# └──────────────┘  │
#                   ├──► Python
# ┌──────────────┐  │
# │  Ask Region  │──┘
# └──────────────┘
#
#   input = {
#       "load_sales": <table>,
#       "ask_region": "North"
#   }
#
#   sales = input["load_sales"]
#   region = input["ask_region"]
#
# Tables are pandas DataFrames:
#   north = sales[sales["region"] == region]
#
# Parameters:
#   day = params["day"]
#
# Log output:
#   print("Found", len(north), "rows")
#
# What goes out:
#   By default, every variable you create, as a dict:
#     output = {"sales": ..., "region": ..., "north": ...}
#   To send something else, set output yourself:
#     output = north"""}

    @classmethod
    def ports(cls, config):
        # Inputs can take several edges (e.g. the errors of many blocks); then they receive a dict keyed
        # by the source blocks' names, so your code can tell the values apart.
        return ({n: ports.Any(required=False, any_of=True, by_source=True) for n in config["inputs"]},
                {n: ports.Any() for n in config["outputs"]})

    @classmethod
    def problems(cls, config, sources, params):
        return _secret_calls(config["code"])[1]

    @classmethod
    def references(cls, config):
        return [("Code", name) for name in _secret_calls(config["code"])[0]]

    @classmethod
    def may_give_table(cls, config, output):
        """Not when `output` is not an input's name and the code only sets variables to values written out in it
        (numbers, texts, True, False, None, and lists or dicts of them), as `stores = 42`."""
        if output in config["inputs"]:
            return True
        try:
            tree = ast.parse(config["code"] or "")
        except (SyntaxError, ValueError):
            return True
        for statement in tree.body:
            if not (isinstance(statement, ast.Expr) or isinstance(statement, ast.Assign)
                    and all(isinstance(target, ast.Name) for target in statement.targets)):
                return True
            try:
                ast.literal_eval(statement.value)
            except (ValueError, TypeError, RecursionError):
                return True
        return False

    def run(self, ctx, **inputs):
        values = {name: inputs.get(name) for name in self.config.inputs}
        try:  # each secret("CARD.key") its code names, before it runs
            credentials = {name: ctx.home.get_secret(name) for name in _secret_calls(self.config.code)[0]}
        except KeyError as e:
            raise Failed(e.args[0]) from None
        if self.config.use_environment:
            from ..pyenv import run_code

            produced, left_out = run_code(ctx, self.config.code, values, self.config.outputs, credentials,
                                          _printer(ctx))
        else:
            produced, left_out = self._run_here(ctx, values, credentials)
        if left_out:  # never dropped silently
            ctx.warn("left out of output, as they cannot be passed on to the next blocks or kept with the run: "
                     + ", ".join(f"{name} ({' '.join(why.split())})" for name, why in left_out.items()))
        return produced

    def _run_here(self, ctx, values: dict, credentials: dict) -> tuple[dict, dict]:
        """Run the code in Taskloom's own Python: (its outputs, {variable left out of output: why}). `credentials`:
        {CARD.key: its value} for secret()."""
        def secret(name):
            if name not in credentials:
                raise LookupError(f"secret({name!r}): write the name in the code as text, e.g. "
                                  'secret("UAT.password")')
            return credentials[name]

        printer, printed = _printer(ctx)
        helpers = {"ctx": ctx, "params": ctx.params, "pl": pl, "Table": Table, "secret": secret,
                   "print": printer, "log": lambda *values: printer(*values)}  # (one held text: in order)
        namespace = {**helpers, **values}
        given = set(namespace)
        # Registered with linecache under a short name, so error reports can show the code around the
        # failing line (rich looks the name up relative to the folder it was imported in).
        filename = f"{ctx.block_id}.py"
        lines = (len(self.config.code), None, self.config.code.splitlines(True), filename)
        for name in (filename, os.path.join(getattr(rich_traceback, "_IMPORT_CWD", os.getcwd()), filename)):
            linecache.cache[name] = lines
        try:
            exec(compile(self.config.code, filename, "exec"), namespace)
        except SystemExit as e:  # sys.exit() ends your code there, not the run
            if e.code not in (None, 0):
                raise CodeError(e, filename, namespace, set(helpers)) from None
        except Exception as e:
            raise CodeError(e, filename, namespace, set(helpers)) from None
        finally:
            printed()
        # Outputs your code does not assign are not produced, so blocks after them are skipped; but output, unless
        # it assigns it, is a dict of the variables it created.
        produced = {name: namespace[name] for name in self.config.outputs if name in namespace}
        left_out = {}
        if "output" in self.config.outputs and "output" not in namespace:
            produced["output"] = {}
            for name, value in namespace.items():
                if name in given or not _created(name, value):
                    continue
                try:  # as the run keeps it (_keep_outputs); its tables are kept as files of their own
                    _TablesAside(io.BytesIO()).dump(value)
                    produced["output"][name] = value
                except Exception as error:  # e.g. an open file or connection
                    left_out[name] = str(error) or type(error).__name__
        return produced, left_out

    @staticmethod
    def local_block(name: str, definition) -> type[ReusableBlock]:
        """The block of the flow's Local block `name`, from its definition in the flow file (local_blocks): its
        copies, blocks of type local.<name>, run the definition's code as a Python Code block with its settings
        (inputs, outputs, use_environment and code) does. Raises ValueError saying what is wrong with the definition.
        (registry.for_flow calls it on the Python Code block it found: the registry is below the blocks, charter C1.)"""
        about = ("title", "description", "inputs_help")
        if not isinstance(definition, dict):
            raise ValueError(f"expected a mapping: {', '.join([*about, *PythonCode.config])}")
        unknown = set(definition) - set(about) - set(PythonCode.config)
        if unknown:
            raise ValueError(f"unknown key(s) {sorted(unknown)}")
        settings = {key: value for key, value in definition.items() if key not in about}
        return type(f"Local_{name}", (ReusableBlock,), {
            "type_id": f"{LOCAL}{name}", "title": str(definition.get("title") or name),
            "description": str(definition.get("description") or ""),
            "inputs_help": str(definition.get("inputs_help") or ""),
            "python_code": block_config(PythonCode, BlockSpec(id=str(name), type=PythonCode.type_id, config=settings)),
        })


def _secret_calls(code: str) -> tuple[list[str], list[str]]:
    """The names `code` gives secret() written as text, secret("CARD.key"), each once; and a problem for each call of
    secret() with anything else (its name is needed before the code runs). Code that is not Python has none."""
    try:
        tree = ast.parse(code or "")
    except (SyntaxError, ValueError):  # (it fails as it runs, saying where)
        return [], []
    names, problems = [], []
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == P.SECRET]
    for call in sorted(calls, key=lambda n: (n.lineno, n.col_offset)):
        if len(call.args) == 1 and not call.keywords and isinstance(call.args[0], ast.Constant) \
                and isinstance(call.args[0].value, str):
            names.append(call.args[0].value)
        else:
            problems.append(f"Code: secret() on line {call.lineno} needs the name written in the code as text, e.g. "
                            'secret("UAT.password")')
    return list(dict.fromkeys(names)), problems


def _created(name: str, value) -> bool:
    """Whether a variable of your code's goes into its default output: not a module it imported, a function or class
    it defined, or a name starting with _."""
    return not (name.startswith("_") or isinstance(value, types.ModuleType) or inspect.isroutine(value)
                or inspect.isclass(value))


class _TablesAside(pickle.Pickler):
    """Pickles a value leaving its DataFrames aside (each is stored as a table file of its own)."""

    def persistent_id(self, value):
        return id(value) if Table.is_frame(value) else None


class ReusableBlock(PythonCode):
    """A Python Code block saved as a block of its own (in the editor: right-click it → Create reusable block…), as
    a file in your blocks folder (write_reusable_block). It runs the code it was saved with and has no settings."""

    type_id = ""  # (each saved one has its own)
    config = {}
    new_config = {}
    # The Python Code block's settings it runs with: inputs, outputs, code and use_environment.
    python_code: dict = {}

    @classmethod
    def ports(cls, config):
        return super().ports(cls.python_code)

    @classmethod
    def problems(cls, config, sources, params):
        return super().problems(cls.python_code, sources, params)

    @classmethod
    def references(cls, config):
        return super().references(cls.python_code)

    @classmethod
    def may_give_table(cls, config, output):
        return super().may_give_table(cls.python_code, output)

    def __init__(self, config):
        super().__init__(self.python_code)


def reusable_name(title: str) -> str:
    """The file name and block type (user.<name>) of a reusable block called `title`: its letters (é as e) and
    digits, the rest as _."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def write_reusable_block(folder: Path, title: str, description: str, inputs_help: str, python_code: dict) -> Path:
    """Save a ReusableBlock called `title` as a readable Python file in `folder` (made if missing): its code line
    by line."""
    name = reusable_name(title)
    code = "".join(f"            {line!r},\n" for line in python_code["code"].split("\n"))
    text = f'''\
# A block of your own, made from a Python Code block (in the editor: right-click it → Create reusable block…).
# It runs the code below: to change what it does, edit this file.
from taskloom.blocks.logic import ReusableBlock


class Reusable(ReusableBlock):
    type_id = {f"user.{name}"!r}
    title = {title!r}
    category = 'User Created'
    description = {description!r}
    inputs_help = {inputs_help!r}
    python_code = {{
        'inputs': {python_code["inputs"]!r},
        'outputs': {python_code["outputs"]!r},
        'use_environment': {python_code["use_environment"]!r},
        'code': '\\n'.join([
{code}        ]),
    }}
'''
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.py"
    path.write_text(text, encoding="utf-8")
    return path


def _printer(ctx):
    """print() for your code (and its log()): what it prints goes to the block's Log (and run history); and what logs
    the lines it holds once the code has run. Printed lines that may begin a secret of several lines wait for the next
    (relay.ready), then are logged with them, so that it shows as *** whole."""
    held, lock = "", threading.Lock()  # (code can print from threads of its own)

    def print_to_log(*values, sep=" ", end="\n", file=None, flush=False):
        nonlocal held
        if file is not None and file not in (sys.stdout, sys.stderr):
            print(*values, sep=sep, end=end, file=file, flush=flush)  # e.g. into a file you opened
            return
        with lock:
            held += sep.join(map(str, values)).rstrip("\n") + "\n"
            logged = relay.ready(held, several_lines())
            if logged:
                ctx.log(held[:logged - 1])
                held = held[logged:]

    def printed():
        nonlocal held
        with lock:
            if held:
                ctx.log(held[:-1])
                held = ""

    return print_to_log, printed


class If(Block):
    type_id = "logic.if"
    title = "If"
    description = "Checks a condition and sends the data down the 'true' path or the 'false' path, so different blocks run in each case."
    category = "Logic"
    inputs = {"value": ports.Any(required=False)}
    outputs = {"true": ports.Any(), "false": ports.Any()}
    has_done = True  # only one of its outputs arrives
    config = {"condition": fields.Code("expression", help="e.g. len(value) > 0 or is_business_day(today())",
                                       examples=["len(value) > 0", "is_business_day(today())",
                                                 "value['healthy']"])}
    # Lines starting with # are comments: a condition of only comments is as if left empty.
    new_config = {"condition": "# No need to delete this. Examples: value > 10, value is True, value == 'Option A'"}

    def run(self, ctx, value=None):
        result = evaluate(self.config.condition, {**ctx.functions, **ctx.params, "value": value})
        return {"true" if result else "false": value}


class Wait(Block):
    type_id = "logic.wait"
    title = "Wait"
    description = 'Pauses for a number of seconds, then passes its input on unchanged.'
    category = "Logic"
    inputs = {"value": ports.Any(required=False)}
    outputs = {"value": ports.Any()}
    config = {"seconds": fields.Float(help="How long to wait, in seconds: a number (0.5 for half a second), {{value}} "
                                           "for the number arriving at its value input, or {{name}} for a flow "
                                           "parameter", examples=["5", "0.5", "90"])}

    def run(self, ctx, value=None):
        seconds = self.config.seconds
        if seconds > 0:  # the Log says once how long and until when; the editor shows the time left on the block
            until = dt.datetime.now() + dt.timedelta(seconds=seconds)
            ctx.log(f"waiting {written_seconds(seconds)} s, until {until:%H:%M:%S}")
            ctx.waiting_until(until)
            try:
                ctx.wait(seconds)
            finally:  # time up, stopped, or the block's timeout ended it (a retry may follow): no more counting
                ctx.waiting_until(None)
        return {"value": value}


_AT_MOST = fields.Int(required=False, minimum=1, label="At most at once", only_if={LINES_RUN: [SAME_TIME]},
                      help="How many of its lines run at once, at most: a whole number, 1 or more (empty: all of "
                           "them). The next line starts as soon as one ends, in line order. A limit protects the "
                           "database and the computer from too many lines at once. No {{placeholders}}: Validate "
                           "checks the lines with it before the run.",
                      examples=["2", "4", "8"])
_AT_MOST.template = False  # (so a placeholder in it is refused: fields.Int.coerce)

NEVER_ENDS = "(without a limit it might never end)"


class _Tries(fields.Int):
    """Tries: a whole number, 1 or more; no placeholders; not empty."""

    template = False
    never_empty = True

    def coerce(self, value):
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise ValueError(f"expected an integer, got {P.written(value)}")
        tries = int(value) if str(value).strip() else 0
        if tries < 1:
            raise ValueError(f"write a whole number, 1 or more {NEVER_ENDS}")
        return tries


class _GiveUpAfter(fields.Duration):
    """Give up after: a time over 0; not empty."""

    never_empty = True

    def coerce(self, value):
        seconds = super().coerce(value) if str(value).strip() else 0
        if seconds <= 0:
            raise ValueError(f"write a time over 0, such as 30m or 2h {NEVER_ENDS}")
        return seconds


def _if_one_fails(unit: str, only_if: dict | None = None) -> dict:
    """The settings of a group (a Loop's items, a Splitter's lines, a Merger's each-line runs; `unit`: "item" or
    "line") saying what happens when one of them fails (engine._Group), each for `only_if` too."""
    again = {**(only_if or {}), IF_ONE_FAILS: [TRY_AGAIN]}
    return {
        IF_ONE_FAILS: fields.Choice(
            [STOP, GO_ON, TRY_AGAIN], default=STOP, only_if=only_if,
            help=f"stop: no new {unit} starts, those running end, then it fails; go on with the others: every {unit} "
                 f"runs once, then it passes on the {unit}s that worked and lists the failed ones on its error output; "
                 f"try it again after the others: as go on with the others, but each failed {unit} is tried again "
                 "once the others have had their try, up to Tries times"),
        TRIES: _Tries(default=3, only_if=again, examples=["2", "3", "5"],
                      help=f"How many tries each {unit} has at most, the first one included: a whole number, 1 or "
                           "more. A block's own Retry makes its attempts within each try."),
        WAIT: fields.Duration(default="1m", only_if=again, examples=["0", "1m", "10m"],
                              help=f"How long after its failure {'an' if unit == 'item' else 'a'} {unit} is tried "
                                   "again at the earliest (0: as soon as the others have had their try), e.g. 30s, 10m "
                                   "or 1h."),
        GIVE_UP_AFTER: _GiveUpAfter(default="1h", only_if=again, examples=["30m", "1h", "4h"],
                                    help=f"How long after every {unit} has had its first try a try again may still "
                                         "start, e.g. 30m or 2h; a try under way then runs to its end."),
    }


class Splitter(Block):
    type_id = SPLITTER
    title = "Splitter"
    description = ("Starts lines: each connection leaving its lines output starts one line, which gets its own copy of "
                   "the value that arrived. A line is the block that connection goes to and the blocks after it, up "
                   "to a Merger, which joins the lines. The lines run at the same time (no more than At most at once "
                   "of them, if you set it) or one after another, top to bottom as on the canvas, each to its end "
                   "before the next starts. A line may use what another line makes. If one fails says what a failed "
                   "line does: stop (as it is added): once a line fails, no new line starts and the lines already "
                   "running finish; go on with the others: the other lines all run; try it again after the others: "
                   "as go on, then the failed line is tried again.")
    inputs_help = "value: anything (optional): each line gets its own copy of it."
    category = "Logic"
    inputs = {"value": ports.Any(required=False)}
    outputs = {LINES: ports.Any()}
    config = {
        LINES_RUN: fields.Choice([SAME_TIME, ONE_AFTER_ANOTHER], default=SAME_TIME,
                                 help="at the same time: the lines run together, each line's own blocks one after "
                                      "another; one after another: line 1 runs to its end, then line 2, and so on, "
                                      "top to bottom as on the canvas (the canvas numbers the connections)"),
        AT_MOST: _AT_MOST,
        **_if_one_fails("line"),
    }

    def run(self, ctx, value=None):
        return {LINES: value}  # (the run gives each line its own copy, and writes in the Log how they run)


class Merger(Block):
    """Passes on all lines together here (run); each line as it finishes, the engine runs it
    (engine._Runner._run_per_line)."""

    type_id = MERGER
    title = "Merger"
    description = ("Joins the lines of a Splitter. Passes on all lines together (as it is added): it waits until every "
                   "line connected to it has delivered, then passes on one value, {line name: that line's output}, "
                   "named as Python Code names inputs from several blocks (the block's name; block.output when a "
                   "block connects several of its outputs). If a line failed, it fails, saying which; if a line "
                   "delivered nothing (e.g. an If sent it nowhere), it is skipped, saying which. Passes on each line "
                   "as it finishes: it does not wait for every line; as each line finishes, it passes on that line's "
                   "output (the value itself), and the blocks after it run once for that line, at the same time for "
                   "as many lines as At the same time says, up to the end of the flow or up to a Merger set to all "
                   "lines together, which waits for every one of those runs and passes on {line name: what that run "
                   "gave it}. A line that failed, or delivered nothing, has no run. If one fails says what a failed "
                   "run does: stop (as it is added): once a run fails, no new run starts and the runs already going "
                   "finish; go on with the others: the other runs all go; try it again after the others: as go on, "
                   "then the failed run is tried again. Once "
                   "every line has been dealt with, it fails if a line or a run failed, listing them. Right-click it > "
                   "Run from this block on runs again only the runs that failed or did not run. It works inside a "
                   "Loop's box, and in the runs of another Merger set to each line as it finishes.")
    inputs_help = "lines: the last block of each line (any number of connections)."
    category = "Logic"
    inputs = {LINES: ports.Any(many=True, by_source=True)}
    outputs = {"value": ports.Any()}
    config = {
        PASSES_ON: fields.Choice([ALL_LINES, EACH_LINE], default=ALL_LINES,
                                 help="all lines together: it waits for every line, then passes on {line name: that "
                                      "line's output} once; each line as it finishes: it passes on each line's output "
                                      "as soon as that line has finished, and the blocks after it run once for that "
                                      "line"),
        AT_ONCE: fields.Int(default=1, minimum=1, label="At the same time", only_if={PASSES_ON: [EACH_LINE]},
                            help="How many lines the blocks after it run for at once: a whole number, 1 or more (1: "
                                 "one after another). The next run starts as soon as one ends, in the order the lines "
                                 "finished.",
                            examples=["1", "2", "4"]),
        RUNS_AGAIN: fields.Choice([LINE_ORDER, AS_FINISHED], default=LINE_ORDER, label="Runs again in",
                                  only_if={PASSES_ON: [EACH_LINE]},
                                  help="Running again from it (Run from this block on, or Run only this block), the "
                                       "runs it does again go in line order (top to bottom, as on the canvas) or in "
                                       "the order the lines finished in the run it carries on from. A run from the "
                                       "start always goes in the order the lines finish."),
        **_if_one_fails("line", {PASSES_ON: [EACH_LINE]}),
    }

    def run(self, ctx, lines):
        return {"value": dict(zip(line_names(list(lines)), lines.values()))}  # (each key "block.output")


def written_seconds(seconds) -> str:
    """A Wait block's Seconds as written: 90 (not 90.0), 0.5, a placeholder such as {{value}}."""
    return str(int(seconds)) if isinstance(seconds, float) and seconds.is_integer() else str(seconds)


class AskUser(Block):
    type_id = "logic.ask_user"
    title = "Ask User"
    description = ('Asks you a question while you run the flow from the editor: text, a number, a password, yes/no or '
                   'a choice. Runs nobody can answer (e.g. scheduled ones) use its Default, or for a password the '
                   'stored secret it names.')
    category = "Logic"
    inputs = {"value": ports.Any(required=False)}
    outputs = {"answer": ports.Any()}
    config = {
        "prompt": fields.Text(help="The question you are asked when you run the flow from the editor",
                              examples=["Which region?", "Send the report now?", "Password for the warehouse"]),
        "kind": fields.Choice(["text", "number", "password", "yes_no", "choice"], default="text",
                              help="The answer it takes: text; number (12 or 2.5, so that an If after it can compare "
                                   "it, e.g. value > 10); password (the only answer that is hidden: *** in the Log and "
                                   "the run history); yes_no (true or false); or choice (one of Options)"),
        "options": fields.List(default=[], only_if={"kind": ["choice"]}, help="The answers to choose from",
                               examples=["North, South", "small, medium, large"]),
        "default": fields.Text(required=False, only_if={"kind": ["text", "number", "yes_no", "choice"]},
                               help="The answer used when nobody can be asked (scheduled runs): for kind number a "
                                    "number, for yes_no yes or no, for choice one of Options",
                               examples=["North", "yes", "12"]),
        "secret": fields.Text(required=False, label="Stored secret (name)", only_if={"kind": ["password"]},
                              help="The name of a password saved in Taskloom's secret store (taskloom secret set "
                                   "CARD.key): runs nobody can answer (unattended, e.g. scheduled ones) use it as the "
                                   "answer. A name never saved makes the run fail.",
                              examples=["WAREHOUSE.password", "REPORTS.token"]),
    }

    @classmethod
    def problems(cls, config, sources, params):
        if config["kind"] == "number" and config["default"] is not None and not has_placeholders(config["default"]):
            try:  # (with placeholders: read as the block runs)
                as_number(config["default"])
            except ValueError as e:
                return [f"{setting_label('default', cls.config['default'])}: {e}; kind number needs a number, "
                        "e.g. 12 or 2.5"]
        return []

    @classmethod
    def references(cls, config):  # (empty but for kind password: block.applies)
        return [(setting_label("secret", cls.config["secret"]), config["secret"])] if config["secret"] else []

    def run(self, ctx, value=None):
        c = self.config  # (a setting that is not for its kind is left empty: block.applies)
        if c.kind == "choice" and not c.options:
            raise Failed("kind 'choice' needs options")
        if ctx.can_ask:
            answer = ctx.ask(c.prompt, c.kind, c.options, c.default)
            if answer is None:
                raise Failed("no answer was given")
            if answer == "" and c.default is not None and c.kind in ("text", "number"):  # the box left empty
                ctx.log(f"nothing was typed: the default {c.default!r} is the answer")
                answer = c.default
        elif c.kind == "password":  # never the Default
            if not c.secret:
                raise Failed("nobody can answer in this run; a password needs a stored secret for unattended runs: "
                             "set Stored secret (name)")
            try:
                answer = ctx.home.get_secret(c.secret)
            except KeyError as e:  # (it says how to save it)
                raise Failed(e.args[0]) from None
        elif c.default is not None:
            answer = c.default
        else:
            raise Failed("nobody can answer in this run; set a default for unattended runs")
        if c.kind == "yes_no":
            answer = as_yes_no(answer)
        elif c.kind == "number":
            try:
                answer = as_number(answer)
            except ValueError as e:
                raise Failed(str(e)) from None
        elif c.kind == "choice" and answer not in c.options:
            raise Failed(f"answer {answer!r} is not one of {c.options}")
        elif c.kind == "password":
            answer = SecretStr(answer)
        return {"answer": answer}


def as_yes_no(value) -> bool:
    """A yes_no answer (or Default) as true or false: yes, y, true or 1 (any case) is true, anything else false."""
    return value if isinstance(value, bool) else str(value).strip().lower() in ("yes", "y", "true", "1")


def as_number(value) -> int | float:
    """A number, or a text such as 12 or 2.5, as a number: an int when it is whole (also 4.0), else a float.
    ValueError if it is not one."""
    if isinstance(value, str):
        try:
            return int(value)  # (exact, however many digits)
        except ValueError:
            pass
        try:
            value = float(value)
        except ValueError:
            raise ValueError(f"{value!r} is not a number") from None
    if isinstance(value, float) and math.isfinite(value):
        return int(value) if value.is_integer() else value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ValueError(f"{value!r} is not a number")


class Loop(Block):
    """Its items are run by the engine (engine._Runner._run_loop): this class says what it is, its ports and its
    setting."""

    type_id = LOOP
    title = "Loop"
    description = ("A box on the canvas around the blocks it runs: drag blocks into it. The blocks inside run once for "
                   "every item of the list arriving at its items (a table: once per row, as a dict of its columns), "
                   "as a small flow of their own. Inside the box, item gives each run its item and index its position "
                   "(1 to N); what reaches result is what that item gives back, and results is every item's result, "
                   "in the items' order (not the order they finished). At the same time sets how many items run at "
                   "once; blocks outside may connect into blocks inside (each item gets its own copy), but blocks "
                   "inside connect out of it only through result. If an item fails (a block inside fails and no error "
                   "output inside handles it), If one fails says what happens: stop (as it is added): no new item "
                   "starts, the items running finish, and the Loop fails, listing the failed items; go on with the "
                   "others: the other items all run; try it again after the others: as go on, then the failed item is "
                   "tried again. Right-click the Loop > Run from this block on, after a run that did not finish all "
                   "its items, asks first: carry on (only the items that did not finish, each from the block where it "
                   "stopped) or run all the items again.")
    inputs_help = ("items: a list, or a table (one item per row, as a dict of its columns). Inside the box, result: "
                   "what each item gives back.")
    category = "Logic"
    has_done = True  # (its done fires once every item has run)
    inputs = {ITEMS: ports.Any(), RESULT: ports.Any(required=False)}
    outputs = {RESULTS: ports.Any(), ITEM: ports.Any(), INDEX: ports.Any()}
    config = {AT_ONCE: fields.Int(default=1, minimum=1, label="At the same time",
                                  help="How many items run at once: a whole number, 1 or more (1: one after another). "
                                       "The next item starts as soon as one ends, in item order.",
                                  examples=["1", "4", "8"]),
              **_if_one_fails("item")}


PICTURE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".webp"}


def _picture(value) -> Path | None:
    """The absolute path of the picture file `value` names (a relative one is in the run's folder, the flow's), or
    None if it names none: a text on one line or a path, with a picture's suffix, of a file that is there."""
    if isinstance(value, SecretStr) or not isinstance(value, (str, os.PathLike)):
        return None
    text = os.fspath(value)
    if not isinstance(text, str) or len(text.splitlines()) != 1 or Path(text).suffix.lower() not in PICTURE_SUFFIXES:
        return None
    try:
        return Path(text).absolute() if Path(text).is_file() else None
    except OSError:  # e.g. a name too long for the system
        return None


def _message_source(message: str) -> str:
    """Inspect's message as the Python f-string that fills it in: its plain text as typed, each {{expression}} (or
    {{expression:format}}) as an f-string's {expression}, a reference {{secret:CARD.key}} as ***. Raises ValueError as
    params.split does."""
    text = "".join(plain.replace("{", "{{").replace("}", "}}")
                   + ("" if inside is None else "***" if P.reference(inside) is not None  # (a secret shows so)
                      else "{" + " " * inside.startswith("{") + inside + "}")  # ({ { is no {{)
                   for plain, inside in P.split(message))
    # As written between the quotes of rf"""...""" (rf'''...''' if the text has """ in it): both kinds of quote can
    # be in the text and in the {...} parts, backslashes stay as typed. {''} keeps a quote at the end from closing it
    # early.
    quotes = "'''" if '"""' in text else '"""'
    return "rf" + quotes + text + "{''}" + quotes


def _message_tree(message: str) -> ast.Expression:
    """_message_source parsed, with the spaces after the colon of each {{expression:format}} left out (the f-string's
    own colon, as Python finds it: not one in brackets, a slice or a dict), as in every other text that is filled.
    Raises ValueError as params.split does, SyntaxError for an expression that is not Python."""
    tree = ast.parse(_message_source(message), mode="eval")
    for part in tree.body.values:
        spec = getattr(part, "format_spec", None)
        if spec is not None and spec.values and isinstance(spec.values[0], ast.Constant):
            spec.values[0].value = spec.values[0].value.lstrip()
    return tree


class Inspect(Block):
    type_id = "logic.inspect"
    title = "Inspect"
    description = ("For checking your flow: put it between two blocks to see the data passing through "
                   "(in the Log and in Data preview). Tables line up as in the hover tooltip, a path to a picture "
                   "(.png, .jpg, .svg…) shows the picture, and the message can be shown as Markdown, with its "
                   "Mermaid diagrams drawn. It passes the data on unchanged.")
    category = "Debug"
    inputs = {"value": ports.Any(required=False, any_of=True)}
    outputs = {"value": ports.Any()}
    config = {
        "message": fields.Code("f-string", required=False,
                               help="Optional text to show, in which {{ }} holds a Python expression: of value (what "
                                    "arrives), params, a flow parameter by its name and the expression functions, "
                                    "e.g. Healthy: {{value['healthy']}} {{len(value['problems'])}}; "
                                    "{{expression:format}} formats it, e.g. {{day:%d %B %Y}}. Single braces are plain "
                                    "text, shown as typed; write {{{{ for a literal {{. Empty shows the whole value.",
                               examples=["Healthy: {{value['healthy']}}", "{{len(value)}} rows",
                                         "Day {{day}}: {{value}}"]),
        "markdown": fields.Bool(default=False, label="Show as Markdown",
                                help="Draw the message (or, with no message, a text value) as Markdown in the Log: "
                                     "# headings, **bold**, *italic*, lists, | tables |, `code` and ``` code blocks "
                                     "(spaces kept). Mermaid diagrams (```mermaid code blocks) are drawn as pictures. "
                                     "As in Markdown, lines next to each other join into one paragraph: leave a blank "
                                     "line between paragraphs. Off: the text is shown exactly as it is, every space "
                                     "and line kept."),
    }

    @classmethod
    def problems(cls, config, sources, params):
        if not config["message"]:
            return []
        try:
            tree = _message_tree(config["message"])
        except ValueError as e:  # e.g. a {{ with no }}
            return [f"Message: {e}"]
        except SyntaxError as e:
            return [f"Message: an expression in {{{{ }}}} is not Python: {e.msg}"]
        known = {"value", "params", *params, *functions(dt.datetime.now(), None, None), *dir(builtins)}
        known |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        known |= {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}  # (a lambda's)
        return [f"Message: {name} is not value, params, a flow parameter or an expression function"
                for name in sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - known)]

    @classmethod
    def references(cls, config):
        return [("Message", name) for name in P.references(config["message"] or "")]

    def run(self, ctx, value=None):
        markdown = "markdown" if self.config.markdown else None
        picture = _picture(value)
        if self.config.message:
            # Secrets show as *** here: this text goes to the log and the run history.
            params = _masked(ctx.params)
            namespace = {**ctx.functions, **params, "value": _masked(value), "params": params}
            try:
                text = eval(compile(_message_tree(self.config.message), f"<block {ctx.block_id}>", "eval"),
                            namespace)
            except Exception as e:
                raise ValueError(f"the message could not be filled in: {type(e).__name__}: {e}") from None
            ctx.log(text, show=markdown)
        elif picture is None:
            text = isinstance(value, str) and not isinstance(value, SecretStr)
            ctx.log(preview(value), show=markdown if text else None)
        if picture is not None:
            ctx.log(str(picture), show="image")  # the Log shows the picture under its path
        return {"value": value}
