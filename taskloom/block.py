"""The block plugin API: base class, port types and config field types."""

from __future__ import annotations

import itertools
import re
from types import SimpleNamespace

from .params import quoted

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Input of every block but a start block: it waits for what is connected there (any output of another block, or a
# start block's `start`) and does not use its value.
AFTER = "after"
# Output of a block that may succeed without delivering its other outputs (see Block.has_done): fires when it
# succeeded, to connect to another block's `after`.
DONE = "done"
RESERVED_INPUTS, RESERVED_OUTPUTS = {AFTER}, {DONE, "error"}
_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*$")
_UNITS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, None: 1}


def parse_duration(value) -> float:
    """A time as written (30, 500ms, 30s, 10m or 2h), in seconds."""
    match = _DURATION.match(str(value))
    if not match:
        raise ValueError(f"invalid duration {quoted(value)} (examples: 30, 500ms, 30s, 10m, 2h)")
    return float(match.group(1)) * _UNITS[match.group(2)]


class ports:
    """Port types. A block declares `inputs` and `outputs` as {name: port}."""

    class Port:
        kind = "any"

        def __init__(self, required: bool = True, many: bool = False, any_of: bool = False,
                     by_source: bool = False):
            self.required = required
            # many: takes several edges and always receives a list, in edge order.
            self.many = many
            # any_of: takes several edges and runs when any one of them delivers (two paths that meet,
            # or several blocks' errors going to one handler). With several edges it receives a list.
            self.any_of = any_of
            # by_source: with several edges it receives a dict instead, {source block: value} (see
            # engine._arriving). With many too, always a dict, keyed block.port, even with one edge.
            self.by_source = by_source

    class Any(Port):
        kind = "any"

    class Table(Port):
        kind = "table"

        def __init__(self, *args, columns: tuple[str, ...] = (), **kwargs):
            super().__init__(*args, **kwargs)
            self.columns = tuple(columns)  # an output's columns when the block knows them before it runs


class fields:
    """Config field types. The editor builds the properties panel from these."""

    class Field:
        # Templated fields get `{{name}}` / `{{name:format}}` placeholders filled in as the block runs (engine._filled):
        # with the flow parameter `name` or, but in SQL code, the value arriving at the block's own input `name`.
        # Code is templated in SQL and in text (e.g. a web request's body).
        template = False
        # Emptying its box in Properties is refused, coerce("") saying why, instead of setting it back to its default.
        never_empty = False
        # Set in its block's own form in Properties (e.g. the Table Stylizer's), not on a row of its own.
        own_panel = False

        def __init__(self, default=None, required: bool | None = None, help: str = "", label: str = "",
                     examples=(), only_if: dict | None = None, writes: bool = False):
            self.default = default
            self.required = default is None if required is None else required
            self.help = help  # what it is for, in plain words (the editor shows it when you hover over it)
            self.label = label  # the name the editor shows; empty: made from the config key
            # 1 to 3 valid values, each as you type it in Properties (a list comma-separated, code as code).
            self.examples = tuple(examples)
            # {another setting of the block: the values of it this one is for}, e.g. {"kind": ["choice"]}; empty: it
            # is for every value. See applies.
            self.only_if = dict(only_if or {})
            # A path the block writes or copies to: Validate warns when one inside a Loop has no {{placeholder}} (every
            # item would write to the same file).
            self.writes = writes

        def coerce(self, value):
            return value

    class Text(Field):
        template = True

        def coerce(self, value):
            return str(value)

    class Int(Field):
        template = True

        def __init__(self, default=None, minimum: int | None = None, maximum: int | None = None, **kw):
            super().__init__(default=default, **kw)
            self.minimum = minimum
            self.maximum = maximum

        def coerce(self, value):
            if has_placeholders(value):
                return _placeholders_in(self, value, "whole number")
            if isinstance(value, bool) or not isinstance(value, (int, str)):
                raise ValueError(f"expected an integer, got {quoted(value)}")
            value = int(value)
            if self.minimum is not None and value < self.minimum:
                raise ValueError(f"expected {self.minimum} or more, got {value}")
            if self.maximum is not None and value > self.maximum:
                raise ValueError(f"expected {self.maximum} or less, got {value}")
            return value

    class Float(Field):
        template = True

        def coerce(self, value):
            if has_placeholders(value):
                return _placeholders_in(self, value, "number")
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise ValueError(f"expected a number, got {quoted(value)}")
            return float(value)

    class Bool(Field):
        def coerce(self, value):
            if not isinstance(value, bool):
                raise ValueError(f"expected true or false, got {quoted(value)}")
            return value

    class Choice(Field):
        def __init__(self, options, default=None, **kw):
            super().__init__(default=default, **kw)
            self.options = list(options)

        def coerce(self, value):
            if value not in self.options:
                raise ValueError(f"expected one of {self.options}, got {quoted(value)}")
            return value

    class Duration(Field):
        """A time: 30 (seconds), 500ms, 30s, 10m or 2h (parse_duration); the block gets it in seconds, the flow file
        keeps it as written. No placeholders."""

        def coerce(self, value):
            return parse_duration(value)

    class Code(Field):
        def __init__(self, language: str, default=None, script: bool = False, **kw):
            super().__init__(default=default, **kw)
            self.language = language
            self.template = language in ("sql", "text")  # (text: e.g. a web request's body)
            # A script (Python Code's code) runs as it is, also when it is only comments; any other required code
            # that is only comments is as if left empty (flow.only_comments).
            self.script = script

        def coerce(self, value):
            return str(value)

    class Path(Text):
        def __init__(self, default=None, files=(), **kw):
            super().__init__(default=default, **kw)
            # The kinds of file its browse button offers, e.g. ["Excel workbook (*.xlsx)"]; none: any file.
            self.files = list(files)

    class Connection(Field):
        def __init__(self, kind: str, default=None, **kw):
            super().__init__(default=default, **kw)
            self.kind = kind

        def coerce(self, value):
            return str(value)

    class Server(Connection):
        """Where a path is: on this computer (left empty) or on the server of an SSH connection."""

        def __init__(self, **kw):
            super().__init__("ssh", required=False, **kw)

    class List(Field):
        """A list of text values. `lines`: Properties shows it one item per line, for items that may hold commas (e.g.
        SQL conditions); otherwise comma-separated."""

        template = True  # in each item

        def __init__(self, default=None, lines: bool = False, **kw):
            super().__init__(default=default, **kw)
            self.lines = lines

        def coerce(self, value):
            if not isinstance(value, list):
                raise ValueError(f"expected a list, got {quoted(value)}")
            return [str(v) for v in value]

    class KeyValues(Field):
        """A table of rows, each a key and a value (e.g. a web request's headers), ticked when used: in the flow file
        a list of {key: ..., value: ...}, with on: false for a row not ticked. `files`: a row can be a file instead,
        with file: true and the file's path as its value. `sep`: what is typed between a key and its value to add a
        row in Properties (key=value; a header, Name: value)."""

        template = True  # in each key and value

        def __init__(self, default=None, files: bool = False, sep: str = "=", **kw):
            super().__init__(default=default, **kw)
            self.files, self.sep = files, sep

        def coerce(self, value):
            allowed = {"key", "value", "on"} | ({"file"} if self.files else set())
            if not isinstance(value, list):
                raise ValueError(f"expected a list of rows, each {{key: ..., value: ...}}, got {quoted(value)}")
            rows = []
            for row in value:
                if not isinstance(row, dict) or "key" not in row or set(row) - allowed:
                    raise ValueError(f"each row is {{key: ..., value: ...}} (with on: false when it is not ticked"
                                     f"{', file: true for a file' if self.files else ''}), got {quoted(row)}")
                for flag in {"on", "file"} & set(row):
                    if not isinstance(row[flag], bool):
                        raise ValueError(f"{flag} is true or false, got {quoted(row[flag])} in {quoted(row)}")
                text = row.get("value")
                rows.append({**row, "key": str(row["key"]), "value": "" if text is None else str(text)})
            return rows

    class Names(Field):
        """A list of identifiers, e.g. the input names of a code block (the names of its ports)."""

        def __init__(self, default=None, outputs: bool = False, **kw):
            super().__init__(default=default, **kw)
            self.reserved = RESERVED_OUTPUTS if outputs else RESERVED_INPUTS

        def coerce(self, value):
            if not isinstance(value, list) or not all(isinstance(v, str) and IDENTIFIER.match(v) for v in value):
                raise ValueError(f"expected a list of names (letters, digits, _), got {quoted(value)}")
            if len(set(value)) != len(value):
                raise ValueError(f"duplicate names in {value!r}")
            taken = self.reserved & set(value)
            if taken:
                raise ValueError(f"{', '.join(sorted(taken))}: this block already has these; choose other names")
            return list(value)

    class SourceNames(Field):
        """A name for each output connected into the block's input `port`, {"block.port": name}, e.g. for a template
        to say where each one goes. An output with no name stored has the one in_effect gives it."""

        def __init__(self, port: str, **kw):
            super().__init__(default={}, **kw)
            self.port = port

        def coerce(self, value):
            if not isinstance(value, dict):
                raise ValueError(f"expected block.port: name for each output connected here, got {quoted(value)}")
            for source, name in value.items():
                if not (isinstance(source, str) and len(parts := source.split(".")) == 2
                        and all(IDENTIFIER.fullmatch(p) for p in parts)):
                    raise ValueError(f"'{source}' should be block.port, the output it names, e.g. totals.result")
                if not (isinstance(name, str) and IDENTIFIER.fullmatch(name)):
                    raise ValueError(f"{quoted(name)} is not a name (letters, digits and _, not starting with a digit)")
            return dict(value)

        @staticmethod
        def in_effect(names: dict, sources: list, params) -> dict:
            """The name of each source ("block.port", in edge order): its name in `names`, or else the first of its
            block's name, block_port, block_port_2, block_port_3, ... not taken by the names of the other sources in
            `names`, the names given to the sources before it, or a flow parameter (`params`: their names)."""
            taken = {str(names[s]) for s in sources if s in names} | set(params)  # (str: one written wrong by hand)
            result = {}
            for source in sources:
                if source in names:
                    result[source] = names[source]
                    continue
                block, port = source.split(".")
                candidates = itertools.chain([block, f"{block}_{port}"],
                                             (f"{block}_{port}_{n}" for n in itertools.count(2)))
                result[source] = next(c for c in candidates if c not in taken)
                taken.add(result[source])
            return result


def _placeholders_in(field: fields.Field, value, what: str):
    """A number setting written with placeholders: kept as written, read as a number once they are filled in as the
    block runs; refused for a setting that takes none (template False: nothing fills them in)."""
    if not field.template:
        raise ValueError(f"write a {what}, not a {{{{placeholder}}}}: this setting takes none, got {value!r}")
    return value


def has_placeholders(value) -> bool:
    """Whether a setting's value is a text with {{name}} placeholders in it."""
    return isinstance(value, str) and "{{" in value


# The types of connection Taskloom knows, by their kind in connections.yaml: the name of the type, what it speaks, and
# the name of a block's setting `connection` that takes one.
CONNECTION_TYPES = {"jdbc": ("Database", "JDBC", "Database Connection"), "ssh": ("Server", "SSH", "Server Connection"),
                    "smtp": ("Email server", "SMTP", "Email Connection"), "api": ("Web API", "HTTP", "API Connection")}


def connection_type(kind: str) -> tuple[str, str, str]:
    """The names of a type of connection (CONNECTION_TYPES); one only blocks of your own take is named as written."""
    return CONNECTION_TYPES.get(kind, (kind, "", "Connection"))


def setting_label(key: str, f: fields.Field) -> str:
    """The name the editor's Properties panel shows for the setting `key` (and messages about it use)."""
    if f.label:
        return f.label
    if key == "connection" and isinstance(f, fields.Connection):
        return connection_type(f.kind)[2]
    words = key.replace("_", " ").capitalize().split(" ")
    return " ".join(w.upper() if w.lower() in ("url", "sql", "pid", "id") else w for w in words)


def applies(cls, key: str, config: dict) -> bool:
    """Whether the setting `key` of the block class `cls` is for its `config` (as written in the flow file: a setting
    left out has its default): each setting its only_if names has one of the values given there. Properties does not
    show a setting that is not, and runs do not use its value (it gets its default)."""
    def value(other):
        return config[other] if config.get(other) is not None else cls.config[other].default

    return all(value(other) in values for other, values in cls.config[key].only_if.items())


class Block:
    """Base class for all blocks. Subclass it, set the class attributes, implement run().

    Every block but a start block has a `run after` input. A block whose run() may succeed without returning all its
    outputs (If, Python Code) sets has_done = True: it then also has a `done` output, which fires whenever it
    succeeds, for another block to run after it. A block without outputs has `done` anyway; the others do not need
    it, since an output that always arrives can go into another block's `run after`."""

    type_id: str = ""  # stable id stored in flow files, e.g. "db.run_query"
    version: int = 1
    title: str = ""
    # What the block does, in plain words; shown when hovering over it in the editor.
    description: str = ""
    inputs_help: str = ""  # what its inputs expect, in plain words; shown with the description
    category: str = "Other"
    inputs: dict = {}
    outputs: dict = {}
    config: dict = {}
    # The config a block added in the editor starts with (written into the flow file). A flow file's
    # block gets only what the file says, and the field defaults for the rest.
    new_config: dict = {}

    # Start blocks (Manual Start, Schedule) begin a run; see taskloom/blocks/triggers.py.
    is_trigger: bool = False
    has_done: bool = False  # a `done` output too (see above)
    # Runs the flow's own Python code (Python Code, reusable blocks): an error in it is tried again only when the
    # block's Retry is on.
    own_code: bool = False
    # Once its Timeout ran out: the seconds it gets to end, and why it is not tried again if it still has not (None:
    # it is, as its Retry says).
    stop_seconds: float = 2.0
    still_running: str | None = None
    # Its Timeout is the time limit for its query alone (Run Query, RL-12): it counts from when run() sends the query
    # (ctx.query_sent), not while it logs in, which only the connection's login limit ends.
    timeout_from_query: bool = False
    # It works step by step, telling each step done (ctx.did): Move, Copy and Delete Files, file by file. A failed
    # try of it is "part done" or "nothing done", never "may have happened", and its next try does only the rest.
    counts_steps: bool = False
    # The verb of the question before it is run again by hand while it may already have happened (Run it again?).
    again_verb: str = "Run"
    # Of a block writing tables in the Table look in Settings (Send Email, HTML Template, Table Stylizer): that look's
    # reader, table_look(home), and its inputs a table comes in by. A ValueError of the reader (a value refused there)
    # fails Validate of a run the block takes part in with a line into one of them that may bring a table
    # (may_give_table).
    table_look = None
    table_inputs: tuple = ()

    @classmethod
    def may_give_table(cls, config: dict, output: str) -> bool:
        """Whether its output `output`, with `config` (as block_config gives it), may be a table: True unless the block
        knows it never is."""
        return True

    def __init__(self, config: dict):
        self.config = SimpleNamespace(**config)

    def timed_out(self, seconds: float) -> str:
        """Its error once its Timeout of `seconds` ran out."""
        return f"timed out after {seconds:g} s"

    @classmethod
    def changes_outside(cls, config) -> bool:
        """Whether running it with `config` may change something outside (send a message, write to a database), so
        that a failed try of it tells how far it got (the engine's _outcome) and one that may already have happened
        is not tried again (see taskloom/failkind.py)."""
        return False

    @classmethod
    def part_done(cls, done: list[dict]) -> str:
        """The words after "part done: " in the Log for the steps `done` ({"source", "target", "step"}) of a failed
        try of a block that counts steps (counts_steps)."""
        return f"{len(done)} step(s) done"

    @classmethod
    def ports(cls, config: dict) -> tuple[dict, dict]:
        """Inputs and outputs for a given config. Override for config-dependent ports."""
        return cls.inputs, cls.outputs

    @classmethod
    def migrate(cls, config: dict, old_version: int) -> dict:
        """Upgrade a config saved by an older version of this block."""
        return config

    @classmethod
    def problems(cls, config: dict, sources: dict, params: set) -> list[str]:
        """What stops the block from running as it is set up and connected, beyond a setting it cannot take: shown in
        Properties, and Validate and runs refuse the flow. `config`: its config as block_config gives it; `sources`:
        {input port: ["block.port", ...] connected there, in edge order; a typed value there: ["typed value"]};
        `params`: the flow parameters' names."""
        return []

    @classmethod
    def references(cls, config: dict) -> list[tuple[str, str]]:
        """The credentials the block's settings name beyond the {{secret:CARD.key}} in its templated ones, as (the
        setting, CARD.key): Validate checks them and a run checks their values before its first block. Raises
        ValueError for a text that cannot be read (problems names it)."""
        return []

    @classmethod
    def loop_problems(cls, config: dict, loop: str) -> list[str]:
        """What stops the block from running inside the Loop `loop` (once per item) as it is set up, as problems does:
        shown in Properties, and Validate and runs refuse the flow."""
        return []

    def run(self, ctx, **inputs) -> dict:
        raise NotImplementedError


def listed(names: list[str], most: int = 3) -> str:
    """"a", "a and b", "a, b and c"; over `most` names, the first `most` and how many more: "a, b, c and 2 more"."""
    if len(names) > most:
        return f"{', '.join(names[:most])} and {len(names) - most} more"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def has_done_output(cls, outputs: dict) -> bool:
    """Whether a block with these outputs (its ports for its config) has the `done` output: not a start block, and it
    sets has_done or has no outputs."""
    return not cls.is_trigger and (cls.has_done or not outputs)


def all_ports(cls, config: dict) -> tuple[dict, dict]:
    """A block's ports plus the `after` input every block but a start block has, and the `done` output of a block that
    has it (has_done_output), first; these two only set the order."""
    inputs, outputs = cls.ports(config)
    if not cls.is_trigger and AFTER not in inputs:
        inputs = {**inputs, AFTER: ports.Any(required=False, any_of=True)}
    if has_done_output(cls, outputs):
        outputs = {DONE: ports.Any(), **outputs}
    return inputs, outputs
