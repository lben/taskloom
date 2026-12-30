"""Typed flow parameters, text templates and SQL bind parameters."""

from __future__ import annotations

import datetime as dt
import decimal
import re

import yaml

from .expr import evaluate

TYPES = ("text", "int", "float", "bool", "date", "datetime", "list")
# A value of each type, for an example of how to write a parameter.
EXAMPLES = {"text": "some text", "int": 5, "float": 0.5, "bool": True, "date": dt.date(2026, 1, 31),
            "datetime": dt.datetime(2026, 1, 31, 8, 30), "list": ["north", "south"]}


class ParamError(ValueError):
    """The value of the parameter `name` cannot be worked out."""

    def __init__(self, name, why: str):
        super().__init__(why)
        self.name = name


def wrong_spec(spec) -> str:
    """What is wrong with what the flow file holds after a parameter's name ("": nothing)."""
    if not isinstance(spec, dict) or spec.get("type") not in TYPES:
        return f"needs a type, one of {', '.join(TYPES)}"
    if set(spec) - {"type", "value", "expr"} or ("value" in spec) == ("expr" in spec):
        return "needs exactly one of 'value' or 'expr' (and only type/value/expr)"
    return ""


class _ByHand(yaml.SafeDumper):
    """Values as a person writes them within { } or [ ]: a date with time plain (PyYAML: !!timestamp and in quotes), a
    text of several lines on one ("one\\ntwo")."""

    def analyze_scalar(self, scalar):
        how = super().analyze_scalar(scalar)
        if self.event.tag == "tag:yaml.org,2002:timestamp":
            how.allow_flow_plain = True
        if how.multiline:
            how.allow_single_quoted = False
        return how


# (What no flow file can hold, such as the time between two others an expression gives, is said as Python writes it.)
_ByHand.add_representer(None, lambda dumper, value: dumper.represent_str(repr(value)))


def written(value) -> str:
    """`value` as a flow file can hold it after a name, on one line."""
    return yaml.dump(value, Dumper=_ByHand, default_flow_style=True, sort_keys=False, allow_unicode=True,
                     width=float("inf")).removesuffix("...\n").strip()


def quoted(value) -> str:
    """`value` as a flow file has it (true, null, [rows, 1]), a text in quotes."""
    return repr(value) if isinstance(value, str) else written(value)


def example(name, spec, taken) -> str:
    """How to write a parameter in the flow file, on one line, made of what is written there (`spec` after `name`): its
    name (another one when it is no name, or in `taken`), and its type and value where they are right."""
    name = re.sub(r"[^A-Za-z0-9_]+|^(?=\d)", "_", str(name)) or "name"
    while name in taken:
        name += "_1"

    def line(**right) -> str:
        return f"{name}: {written(right)}"

    given = spec if isinstance(spec, dict) else {"value": spec}
    type_, value = given.get("type"), given.get("value")
    if type_ not in TYPES:  # by its value (True is an int too, and a date and time a date: those first)
        type_ = "date" if "expr" in given else next(
            (t for t in ("bool", "int", "float", "datetime", "date", "list") if isinstance(value, type(EXAMPLES[t]))),
            "text")
    if value is None:
        return line(type=type_, expr="today()") if "expr" in given and type_ in ("date", "datetime") else (
            line(type=type_, value=EXAMPLES[type_]))
    try:
        coerce(type_, value)
        with_value = line(type=type_, value=value)
    except Exception:
        with_value = ""
    short = with_value.count("{") == 1 and len(with_value) <= 100
    return with_value if short else line(type=type_, value=EXAMPLES[type_])


def example_of_all(held) -> str:
    """How to write `params:` in the flow file, made of the names in what it holds there (a list or a text)."""
    found = {}
    if isinstance(held, str):
        words = held.split()
        held = words if all(re.fullmatch(r"[A-Za-z_]\w*([:=]\S+)?", word) for word in words) else [held]
    for item in held if isinstance(held, list) else []:
        if isinstance(item, dict):  # - rows: 5, or - {name: rows, type: int, value: 5}
            found |= {item["name"]: {k: v for k, v in item.items() if k != "name"}} if isinstance(
                item.get("name"), str) else item
        elif m := re.match(r"\s*([A-Za-z_]\w*)\s*(?:[:=]\s*(.*))?", str(item)):  # - rows, rows:5, rows = 5
            try:
                found[m[1]] = yaml.safe_load(m[2] or "")
            except yaml.YAMLError:
                found[m[1]] = m[2]
    lines, taken = ["params:"], {SECRET}
    for name, spec in list((found or {"day": {"type": "date", "expr": "today()"}}).items())[:3]:
        lines.append(example(name, spec, taken))
        taken.add(lines[-1].partition(":")[0])
    return "\n  ".join(lines)


def coerce(type_: str, value):
    """Convert a value (or a command-line string) to a parameter type."""
    if value is None:  # left empty (`value:` in the flow file): as the editor shows and previews it
        value = ""
    if type_ == "text":
        return str(value)
    if type_ == "int":
        if isinstance(value, (bool, list, dict)) or isinstance(value, float) and not value.is_integer():
            raise ValueError(f"expected an integer, got {quoted(value)}")
        return int(value)
    if type_ == "float":
        if isinstance(value, (list, dict)):
            raise ValueError(f"expected a number, got {quoted(value)}")
        return float(value)
    if type_ == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("true", "yes", "1"):
            return True
        if text in ("false", "no", "0"):
            return False
        raise ValueError(f"expected true/false, got {quoted(value)}")
    if type_ == "date":
        if isinstance(value, dt.datetime):
            return value.date()
        if isinstance(value, dt.date):
            return value
        return dt.date.fromisoformat(str(value))
    if type_ == "datetime":
        if isinstance(value, dt.datetime):
            return value
        if isinstance(value, dt.date):
            return dt.datetime.combine(value, dt.time())
        return dt.datetime.fromisoformat(str(value))
    if type_ == "list":
        if isinstance(value, (list, tuple)):
            return list(value)
        return [item.strip() for item in str(value).split(",") if item.strip()]
    raise ValueError(f"unknown parameter type '{type_}' (expected one of {', '.join(TYPES)})")


def resolve(specs: dict, overrides: dict, funcs: dict) -> dict:
    """Compute parameter values in declaration order.

    An overridden parameter takes the given value; later expressions see it, so
    `day_key` follows an overridden `day`. Raises ParamError for the first whose value cannot be worked out.
    """
    unknown = set(overrides) - set(specs)
    if unknown:
        raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
    values: dict = {}
    for name, spec in specs.items():
        try:
            if name in overrides:
                raw = overrides[name]
            elif "expr" in spec:
                raw = evaluate(spec["expr"], {**funcs, **values})
            else:
                raw = spec.get("value")
            values[name] = coerce(spec["type"], raw)
        except Exception as e:
            raise ParamError(name, f"parameter '{name}': {e}") from None
    return values


# The one brace rule of every text that is filled: {{name}} or {{name:format}} (spaces inside, around the colon too,
# do not matter) is a placeholder, {{{{ a literal {{; a single brace, a lone }} and a backslash are plain text. A
# placeholder is on one line.
_BRACES = re.compile(r"\{\{\{\{|\{\{(?!\{)(?:(.*?)\}\})?")
LITERAL_BRACES = "write {{{{ for a literal {{"
# {{secret:CARD.key}} is always a reference to a credential (so no flow parameter or input is named secret).
SECRET = "secret"


def split(text: str) -> list[tuple[str, str | None]]:
    """`text` cut at its placeholders: [(plain text, what is inside the next {{ }}, stripped), ..., (plain text, None)].
    Raises ValueError for a {{ with no }} after it on its line, or an empty {{}}."""
    parts, plain, start = [], "", 0
    for m in _BRACES.finditer(text):
        plain += text[start:m.start()]
        start = m.end()
        if m.group() == "{{{{":
            plain += "{{"
        elif m.group(1) is None:
            raise ValueError(f"{{{{ with no }}}} after it ({LITERAL_BRACES})")
        elif not m.group(1).strip():
            raise ValueError(f"{m.group()} names nothing ({LITERAL_BRACES})")
        else:
            parts.append((plain, m.group(1).strip()))
            plain = ""
    return parts + [(plain + text[start:], None)]


def reference(inside: str | None) -> str | None:
    """The CARD.key of a placeholder that is a reference to a credential, {{secret:CARD.key}} (`inside`: what split
    found inside its braces); None for any other."""
    name, _, card_key = (inside or "").partition(":")
    return card_key.strip() if inside is not None and name.strip() == SECRET else None


def references(text: str) -> list[str]:
    """The CARD.key of each {{secret:CARD.key}} in `text`, in order. Raises ValueError as split does."""
    return [found for _, inside in split(text) if (found := reference(inside)) is not None]


def renamed(text: str, new) -> str:
    """`text` with each {{secret:CARD.key}} naming new(CARD.key) instead, unless that is None."""
    def one(m):
        found = reference(m.group(1))
        changed = found and new(found)
        return f"{{{{{SECRET}:{changed}}}}}" if changed else m.group()

    return _BRACES.sub(one, text)


def parse(text: str) -> list[tuple[str, str | None, str]]:
    """`text` cut at its placeholders {{name}} / {{name:format}}: [(plain text, name, format), ..., (plain text, None,
    "")]; a reference {{secret:CARD.key}} has the name SECRET and its CARD.key as the format. Raises ValueError as
    split does, or for a placeholder that is not a name."""
    parts = []
    for plain, inside in split(text):
        name, _, spec = (inside or "").partition(":")
        if inside is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name.strip()):
            raise ValueError(f"{{{{{inside}}}}} is not a name ({LITERAL_BRACES})")
        parts.append((plain, name.strip() if inside is not None else None, spec.strip()))
    return parts


def render(template: str, values: dict, secret) -> str:
    """`template` with each {{name}} / {{name:format}} filled in once from `values`, and each {{secret:CARD.key}} with
    secret(CARD.key): what is filled in is never filled again."""
    filled = []
    for plain, name, spec in parse(template):
        filled.append(plain)
        if name == SECRET:
            filled.append(secret(spec))
        elif name is not None:
            if name not in values:
                raise ValueError(f"unknown parameter {{{{{name}}}}}")
            filled.append(format(values[name], spec))
    return "".join(filled)


def template_names(template: str) -> set[str]:
    """The names of the placeholders of `template`, but references {{secret:CARD.key}}."""
    return {name for _, name, _ in parse(template) if name not in (None, SECRET)}


def single_braced(text: str) -> list[str]:
    """The names of the single-brace {name} and {name:format} of `text` outside its placeholders, each once: plain text,
    though probably meant as {{name}}."""
    found = re.findall(r"(?<!\$)\{([A-Za-z_]\w*)(?::[^{}\n]*)?\}", _BRACES.sub("\0", text))
    return list(dict.fromkeys(found))


_SQL_TOKENS = re.compile(
    r"""'(?:[^']|'')*'        # string literal
      | "(?:[^"]|"")*"        # quoted identifier
      | `[^`]*`               # backtick identifier
      | --[^\n]*              # line comment
      | /\*.*?\*/             # block comment
      | ::                    # cast operator
      | :([A-Za-z_][A-Za-z0-9_]*)  # bind parameter
      | (\?)                  # a value bound to it (in the SQL to_qmark gives)
    """,
    re.VERBOSE | re.DOTALL,
)


def without_comments(sql: str) -> str:
    """The SQL without its -- and /* */ comments (a -- or /* in quotes starts none)."""
    return _SQL_TOKENS.sub(lambda m: "" if m.group(0).startswith(("--", "/*")) else m.group(0), sql)


def to_qmark(sql: str, values: dict | None = None) -> tuple[str, list[str]]:
    """Rewrite `:name` bind parameters as `?`; return the SQL and the names in order.

    A list in `values` becomes one `?` per item, for `in (:names)`.
    """
    names: list[str] = []

    def replace(match):
        if match.group(1):
            name = match.group(1)
            names.append(name)
            value = (values or {}).get(name)
            if isinstance(value, list):
                if not value:
                    raise ValueError(f"bind parameter :{name} is an empty list")
                return ", ".join("?" * len(value))
            return "?"
        return match.group(0)

    return _SQL_TOKENS.sub(replace, sql), names


def sql_literal(value) -> str:
    """A value bound to a ?, written in SQL: text in single quotes (' doubled), a number as it is, TRUE/FALSE, NULL,
    DATE 'YYYY-MM-DD', TIMESTAMP 'YYYY-MM-DD HH:MM:SS[.ffffff]'; anything else as the text it is sent as."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float, decimal.Decimal)):
        return str(value)
    if isinstance(value, dt.datetime):  # (sent as its clock time, as jdbc does)
        return f"TIMESTAMP '{value.replace(tzinfo=None).isoformat(' ')}'"
    if isinstance(value, dt.date):
        return f"DATE '{value.isoformat()}'"
    return "'" + str(value).replace("'", "''") + "'"


def written_in(sql: str, literals: list[str]) -> str:
    """The SQL to_qmark gave, with each ? replaced by its value's literal, in order; a ? in quotes or a comment is
    none and stays."""
    values = iter(literals)
    return _SQL_TOKENS.sub(lambda m: next(values, "?") if m.group(2) else m.group(0), sql)
