"""The Table Stylizer's output as its tests read it (docs/promises/table-stylizer.yaml; stage 8a's contract,
stage-08-schema.md, section 4), shared by its test files.

- assert_on_the_fixed_list(html), TS-5 and row 17 of the combinations: every tag, attribute, style property and value
  the Stylizer wrote, in the Html the block gives or in an email holding it, is on the contract's fixed list, and a
  colour is only ever #rrggbb (lowercase), so #fff is never written. In an email, the Stylizer's part is every table
  that is not the email's own layout (which css_inline leaves marked data-css-inline="ignore") and the note under it;
  the <tbody> the email's HTML parser puts in a table is the email's, not the Stylizer's.
- read(html): the Stylizer's one table, as its header cells and its body rows' cells (each its tag, attributes, style
  as written and text as shown: <br> as a line break, &nbsp; as U+00A0), and the note under it.
- styled(env, smtp, code, config): a table made by a Python Code block, through a Table Stylizer (its id `stylize`) set
  as `config`, into Send Email; run as `taskloom run` runs a flow file, in this process. Both the Html the block gave
  and the email are checked against the fixed list and must show the same table; read(Html) is returned."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import yaml

STYLIZE = "stylize"
MAIL = {"type": "email.send", "config": {"connection": "mailer", "to": ["team@example.com"], "subject": "Report"}}

# --- the fixed list (contract, section 4) ---------------------------------------------------------------------------

HEX = r"#[0-9a-f]{6}"
GENERIC = {"serif", "sans-serif", "monospace"}
_FAMILY = re.compile(r"'[A-Za-z0-9][A-Za-z0-9 -]{0,39}'|[A-Za-z][A-Za-z0-9 -]*")
SIDES = ("top", "right", "bottom", "left")


def families(value: str) -> list[str]:
    """The font names of a font-family value, in order, without their quotes."""
    return [name.strip().strip("'") for name in value.split(",")]


def _font_stack(value: str) -> bool:
    names = [name.strip() for name in value.split(",")]
    return all(_FAMILY.fullmatch(n) for n in names) and not any(
        n.strip("'").lower() == "system-ui" or n.strip("'").lower().startswith("ui-") for n in names)


def _px(value: str, low: float, high: float, decimal: bool = False) -> bool:
    shape = r"\d+(?:\.\d)?px" if decimal else r"\d+px"
    return bool(re.fullmatch(shape, value)) and low <= float(value[:-2]) <= high


def _border(value: str) -> bool:
    found = re.fullmatch(rf"(\d)px (solid|dashed|dotted|double) {HEX}", value)
    return value == "none" or bool(found) and int(found.group(1)) <= 8


CELL_STYLE = {
    "background-color": lambda v: bool(re.fullmatch(HEX, v)),
    "color": lambda v: bool(re.fullmatch(HEX, v)),
    "font-family": _font_stack,
    "font-size": lambda v: _px(v, 6, 72),
    "font-weight": lambda v: v in ("bold", "normal"),
    "font-style": lambda v: v in ("italic", "normal"),
    "text-decoration": lambda v: v in ("none", "underline", "line-through"),
    "letter-spacing": lambda v: _px(v, 0, 20, decimal=True),
    "line-height": lambda v: _px(v, 8, 100),
    "mso-line-height-rule": lambda v: v == "exactly",
    "text-align": lambda v: v in ("left", "center", "right"),
    "vertical-align": lambda v: v in ("top", "middle", "bottom"),
    **{f"padding-{side}": (lambda v: _px(v, 0, 50)) for side in SIDES},
    **{f"border-{side}": _border for side in SIDES},
}
NOTE_STYLE = {"font-family": _font_stack, "font-size": lambda v: v == "12px", "color": lambda v: v == "#5f6d7c",
              "margin": lambda v: v == "6px 0 0"}
NOTE_TEXT = re.compile(r"Showing \d[\d,]* of \d[\d,]* rows(?:; totals cover all \d[\d,]*)?\.")  # (TS-15: totals rows)


def declarations(style: str) -> list[tuple[str, str]]:
    """(property, value) of each declaration of a style attribute, in order: names in lower case, values with their
    spaces as one."""
    found = []
    for part in style.split(";"):
        if part.strip():
            name, _, value = part.partition(":")
            found.append((name.strip().lower(), " ".join(value.split())))
    return found


# --- reading HTML ---------------------------------------------------------------------------------------------------

VOID = {"br", "col", "hr", "img", "input", "link", "meta"}


class Element:
    def __init__(self, tag: str, attrs: list, parent):
        self.tag, self.attr_list, self.parent, self.children = tag, attrs, parent, []
        self.attrs = dict(attrs)

    @property
    def text(self) -> str:
        """The text it shows: a <br> as a line break."""
        return "".join(c if isinstance(c, str) else "\n" if c.tag == "br" else c.text for c in self.children)

    def all(self, *tags) -> list:
        """The elements inside it with one of these tags, in the order they are written."""
        found = []
        for child in self.children:
            if isinstance(child, Element):
                found += ([child] if child.tag in tags else []) + child.all(*tags)
        return found


class _Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Element("", [], None)

    def handle_starttag(self, tag, attrs):
        element = Element(tag, attrs, self.at)
        self.at.children.append(element)
        if tag not in VOID:
            self.at = element

    def handle_startendtag(self, tag, attrs):
        self.at.children.append(Element(tag, attrs, self.at))

    def handle_endtag(self, tag):
        element = self.at
        while element.parent is not None and element.tag != tag:
            element = element.parent
        if element.parent is not None:
            self.at = element.parent

    def handle_data(self, data):
        self.at.children.append(data)


def document(html: str) -> Element:
    parser = _Document()
    parser.feed(html)
    parser.close()
    return parser.root


def _is_email(root: Element) -> bool:
    return bool(root.all("html"))


def _stylizer_parts(html: str) -> tuple[list[Element], list[Element], list[str]]:
    """(the Stylizer's tables, its notes, what is wrong with where they are) in the Html the block gave or an email."""
    root = document(html)
    if _is_email(root):
        tables = [t for t in root.all("table") if "data-css-inline" not in t.attrs]
        notes = [p for p in root.all("p") if p.text.startswith("Showing ")]
        return tables, notes, [] if tables else ["the email holds no table of the Stylizer's"]
    written = [c for c in root.children if isinstance(c, Element) or c.strip()]
    tags = [c.tag if isinstance(c, Element) else repr(c) for c in written]
    if tags not in (["table"], ["table", "p"]):
        return [], [], [f"the Html is not one <table>, then the note <p> only if rows were cut: it is {tags}"]
    return written[:1], written[1:], []


def _check_style(where: str, style: str, allowed: dict, problems: list, required: bool = False):
    found = declarations(style)
    names = [name for name, _ in found]
    for name in {n for n in names if names.count(n) > 1}:
        problems.append(f"{where}: {name} is written more than once: {style!r}")
    for name, value in found:
        if name not in allowed:
            problems.append(f"{where}: the property {name} is not on the list ({name}: {value})")
        elif not allowed[name](value):
            problems.append(f"{where}: {name}: {value!r} is not a value the list allows")
    if required and sorted(set(names)) != sorted(allowed):
        problems.append(f"{where}: its style is not {sorted(allowed)}: {style!r}")
    if ("line-height" in names) != ("mso-line-height-rule" in names):
        problems.append(f"{where}: line-height and mso-line-height-rule:exactly go together: {style!r}")


def _check_attrs(where: str, element: Element, allowed: dict, problems: list):
    names = [name for name, _ in element.attr_list]
    for name in {n for n in names if names.count(n) > 1}:
        problems.append(f"{where}: the attribute {name} is written more than once")
    for name, value in element.attr_list:
        if name not in allowed:
            problems.append(f"{where}: the attribute {name}={value!r} is not on the list")
        elif not allowed[name](value or ""):
            problems.append(f"{where}: {name}={value!r} is not a value the list allows")


def _whole(low: int, high: int):
    return lambda v: bool(re.fullmatch(r"[1-9]\d*", v)) and low <= int(v) <= high


TABLE_ATTRS = {"cellpadding": lambda v: v == "0", "cellspacing": lambda v: v == "0" or _whole(1, 20)(v),
               "border": lambda v: v == "0", "style": lambda v: True,  # (read with cellspacing: _table_style)
               "width": lambda v: v == "100%", "align": lambda v: v == "center"}
CELL_ATTRS = {"style": lambda v: True, "width": _whole(1, 2000), "colspan": _whole(1, 10_000),
              "nowrap": lambda v: v in ("", "nowrap")}  # (a cell set to one line: how classic Outlook reads it)


def _check_cell(where: str, cell: Element, problems: list):
    _check_attrs(where, cell, CELL_ATTRS, problems)
    _check_style(where, cell.attrs.get("style") or "", CELL_STYLE, problems)
    for child in cell.children:
        if isinstance(child, Element) and (child.tag != "br" or child.attr_list or child.children):
            problems.append(f"{where}: holds a <{child.tag}> element: only text, &nbsp; and <br> may be in a cell")


def _table_style(table: Element) -> bool:
    """The table's own style goes with its cellspacing: collapsed borders at 0; else (TS-21) borders apart by the same
    px, then, with the pattern outside, the line around the table."""
    found, px = declarations(table.attrs.get("style") or ""), table.attrs.get("cellspacing")
    if px == "0":
        return found == [("border-collapse", "collapse")]
    around = found[2:]
    return (found[:2] == [("border-collapse", "separate"), ("border-spacing", f"{px}px")]
            and (not around or len(around) == 1 and around[0][0] == "border" and _border(around[0][1])))


def _check_table(table: Element, email: bool, problems: list):
    _check_attrs("<table>", table, TABLE_ATTRS, problems)
    if not _table_style(table):
        problems.append(f"<table>: its style {table.attrs.get('style')!r} does not go with "
                        f"cellspacing={table.attrs.get('cellspacing')!r}")
    for name in ("cellpadding", "cellspacing", "border", "style"):
        if name not in table.attrs:
            problems.append(f"<table>: has no {name} attribute")
    rows = []
    for child in table.children:
        if isinstance(child, str):
            if child.strip():
                problems.append(f"<table>: holds the text {child.strip()!r} outside its cells")
        elif email and child.tag == "tbody" and not child.attr_list:  # (the email's parser puts it there)
            rows += [c for c in child.children if isinstance(c, Element) or c.strip()]
        else:
            rows.append(child)
    for r, row in enumerate(rows):
        if isinstance(row, str) or row.tag != "tr":
            problems.append(f"<table>: holds {row!r} where only <tr> may be" if isinstance(row, str)
                            else f"<table>: holds a <{row.tag}> where only <tr> may be")
            continue
        if row.attr_list:
            problems.append(f"row {r}: <tr> has attributes {row.attr_list}")
        for c, cell in enumerate(row.children):
            if isinstance(cell, str):
                if cell.strip():
                    problems.append(f"row {r}: holds the text {cell.strip()!r} outside its cells")
            elif cell.tag not in ("th", "td"):
                problems.append(f"row {r}: holds a <{cell.tag}> where only <th> and <td> may be")
            else:
                _check_cell(f"row {r}, cell {c} (<{cell.tag}> {cell.text[:30]!r})", cell, problems)


def assert_on_the_fixed_list(html: str):
    """TS-5, combinations row 17: what the Stylizer wrote, in the Html it gave or in an email holding it, is only what
    the contract's fixed list allows: <table cellpadding="0" cellspacing="0" border="0" style="border-collapse:
    collapse"> (cells n px apart: cellspacing="n" and style="border-collapse:separate;border-spacing:npx", with a border
    when only the outside has one) with width="100%" and align="center" only; <tr> with no attribute; <th> and <td>
    with style, width, colspan and nowrap only; in a cell's style only the listed properties, each once, with the values
    the list allows (colours #rrggbb in lower case, sizes in whole px within their ranges, letter-spacing with one
    decimal); in a cell only text, &nbsp; and <br>; after the table only the note "Showing N of M rows." in its fixed
    style."""
    tables, notes, problems = _stylizer_parts(html)
    email = _is_email(document(html))
    for table in tables:
        _check_table(table, email, problems)
    for note in notes:
        _check_attrs("the note <p>", note, {"style": lambda v: True}, problems)
        _check_style("the note <p>", note.attrs.get("style") or "", NOTE_STYLE, problems, required=True)
        if any(isinstance(c, Element) for c in note.children) or not NOTE_TEXT.fullmatch(note.text):
            problems.append(f"the note <p>: {note.text!r} is not 'Showing N of M rows.'")
    assert not problems, "not on the fixed list:\n" + "\n".join(problems[:40])


# --- the Stylizer's table, read --------------------------------------------------------------------------------------

@dataclass
class Cell:
    tag: str
    attrs: dict  # its attributes but style
    style: dict  # {property: value} as written
    text: str  # as shown: a <br> as "\n", &nbsp; as U+00A0
    raw: str = field(default="", compare=False)  # its style attribute as written


@dataclass
class Styled:
    table: dict  # the <table> element's attributes
    header: list  # [Cell] of the header row
    rows: list  # [[Cell]] of the body rows, in order
    note: str | None  # the note under the table, if there is one
    html: str = field(default="", compare=False, repr=False)  # what it was read from

    @property
    def names(self) -> list[str]:
        """The header's texts, in order."""
        return [cell.text for cell in self.header]

    def texts(self) -> list[list[str]]:
        return [[cell.text for cell in row] for row in self.rows]

    def column(self, name: str) -> list[Cell]:
        """The body cells of the column whose header text is `name`."""
        i = self.names.index(name)
        return [row[i] for row in self.rows]

    def head(self, name: str) -> Cell:
        return self.header[self.names.index(name)]


def _cell(element: Element) -> Cell:
    return Cell(element.tag, {k: v for k, v in element.attrs.items() if k != "style"},
                dict(declarations(element.attrs.get("style") or "")), element.text, element.attrs.get("style") or "")


def read(html: str) -> Styled:
    """The Stylizer's one table in the Html it gave or in an email holding it."""
    tables, notes, problems = _stylizer_parts(html)
    assert not problems and len(tables) == 1, problems or f"{len(tables)} tables of the Stylizer's in {html[:500]}"
    rows = [[_cell(c) for c in tr.all("th", "td")] for tr in tables[0].all("tr")]
    assert rows and rows[0] and all(c.tag == "th" for c in rows[0]), f"no header row of <th> cells: {html[:500]}"
    assert all(c.tag == "td" for row in rows[1:] for c in row), "a <th> in a body row"
    return Styled(tables[0].attrs, rows[0], rows[1:], notes[0].text if notes else None, html)


# --- flows ----------------------------------------------------------------------------------------------------------

def python_table(code: str) -> dict:
    """A Python Code block whose `table` output is the frame `code` makes."""
    return {"type": "logic.python", "config": {"inputs": [], "outputs": ["table"], "code": code}}


def stylizer(config: dict | None = None) -> dict:
    return {"type": "reports.table_stylizer", "config": dict(config or {})}


def write_flow(path: Path, blocks: dict, edges=(), **top) -> Path:
    text = yaml.safe_dump({**top, "blocks": blocks, "edges": list(edges)}, sort_keys=False, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return path


def run_here(env, path: Path, **kw):
    """The flow file run as `taskloom run` runs it, in this process: (its result, {block: error} of each block that
    failed)."""
    from taskloom import engine
    from taskloom.config import Home
    from taskloom.flow import load_flow
    from taskloom.registry import discover

    result = engine.run_flow(load_flow(path), discover(None), Home(env.home), **kw)
    return result, dict(env.query("SELECT block, error FROM blocks WHERE run_id=? AND status='failed'",
                                  result.run_id))


def html_of(msg) -> str:
    return msg.get_body(preferencelist=("html",)).get_content().replace("\r\n", "\n")


def stylizer_flow(env, code: str, config: dict | None = None, name: str = "flow.yaml") -> Path:
    """A flow file: the table `code` makes, into a Table Stylizer set as `config`, into Send Email's body."""
    return write_flow(env.root / name, {"data": python_table(code), STYLIZE: stylizer(config), "mail": MAIL},
                      ["data.table -> stylize.table", "stylize.html -> mail.body"])


def outputs(env, smtp, code: str, config: dict | None = None) -> tuple[str, str]:
    """(the Html the Stylizer gave, the email Send Email sent with it) of the flow stylizer_flow writes, run here."""
    sent = len(smtp.messages)
    result, failed = run_here(env, stylizer_flow(env, code, config))
    assert result.status == "success" and failed == {}, failed
    assert len(smtp.messages) == sent + 1
    return result.outputs[STYLIZE, "html"].html, html_of(smtp.messages[sent])


def styled(env, smtp, code: str, config: dict | None = None) -> Styled:
    """The Stylizer's table of the flow stylizer_flow writes, run here: both the Html the block gave and the email are
    on the fixed list and show the same table (cells, their attributes, styles and texts, and the note)."""
    html, email = outputs(env, smtp, code, config)
    assert_on_the_fixed_list(html)
    assert_on_the_fixed_list(email)
    given, shown = read(html), read(email)
    assert shown == given, "the email shows the Stylizer's table otherwise than the Html the block gave"
    return given
