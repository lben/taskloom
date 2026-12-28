"""The Table Stylizer's import (TS-12): the look of one table, taken once from a .css, .html, .eml or Outlook .msg
file as the Stylizer's look settings (stage-08-schema.md), and everything it did not take, with why.

    reference = read(path)        # its tables (Refused: none, no HTML, not an Outlook message, cannot be read)
    found = look(reference, 0)    # the first table's settings, and what was not taken (Refused: nothing usable)

Only the picked file is read, and the stylesheets its <link>s name in its own folder; nothing is fetched: css_inline,
which works out the rules that reach each cell, is given no <link> and loads no stylesheet. A .msg is read with
olefile, and an HTML body Outlook kept in RTF with compressed_rtf, then rtf_to_html. A big page is read in one pass,
each part of a table kept to its first MAX_ROWS rows, which show its look. A look is the one most cells have: what
only some columns have (their alignment, their width) and one row's or cell's look are not guessed but listed, as is
every value a table here cannot have (TS-6)."""

from __future__ import annotations

import codecs
import email
import email.policy
import html
import io
import math
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from itertools import chain, count
from pathlib import Path
from urllib.parse import unquote

import compressed_rtf
import css_inline
import olefile

from .blocks.stylizer import _LEVELS
from .report import FONTS, SIDES, TABLE_LOOK, _css, _drawn

MAX_ROWS = 10  # rows kept of each part of a table: its look is in its first rows
SCOPES = ("table", "header", "body", "stripes")  # what an import sets: the Stylizer's look settings but columns'
KINDS = (".css", ".html", ".htm", ".eml", ".msg")

# Why a thing is not taken.
OUTLOOK = "classic Outlook does not show it"
NOT_A_LOOK = "not one of the looks a table here can have"
UNREAD = "Taskloom cannot read it"  # (where a browser draws a value: with how to write it, _cannot_read)
FETCHED = "never fetched: only files beside the reference are read"
OUTSIDE = "not in the reference's folder: only files in it are read"
SEE_THROUGH = "Outlook shows no transparency"
HOVER = "Outlook shows no hover, focus or text added before or after"
PICTURE = "a picture is not a look a table here can have"
COLUMN = "a column's {} is not guessed: set it on the column"
NO_COLUMNS = "it applies to some columns only, and this page has no columns"
ONE_CELL = "one row's or cell's {} is not guessed"
ONE_ROW = "the table has one body row: stripes fill the second, fourth… rows"
NO_ROWS = "the table has no body rows"
NO_FILE = "it names no file"
NO_SELECTOR = "its rule has no selector, so it styles nothing"
AN_ID = "what an id alone styles is not guessed: name the table, row or cell"
SIZED_BY_UNREAD = ("a browser works it out from a font size Taskloom cannot read: write that font-size in px or pt, as "
                   "font-size: 12px")

_NAMED = dict(pair.split(":") for pair in """\
aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff beige:f5f5dc bisque:ffe4c4
black:000000 blanchedalmond:ffebcd blue:0000ff blueviolet:8a2be2 brown:a52a2a burlywood:deb887 cadetblue:5f9ea0
chartreuse:7fff00 chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c cyan:00ffff
darkblue:00008b darkcyan:008b8b darkgoldenrod:b8860b darkgray:a9a9a9 darkgreen:006400 darkgrey:a9a9a9
darkkhaki:bdb76b darkmagenta:8b008b darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000
darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f darkslategrey:2f4f4f
darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493 deepskyblue:00bfff dimgray:696969 dimgrey:696969
dodgerblue:1e90ff firebrick:b22222 floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc
ghostwhite:f8f8ff gold:ffd700 goldenrod:daa520 gray:808080 green:008000 greenyellow:adff2f grey:808080
honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0 khaki:f0e68c lavender:e6e6fa
lavenderblush:fff0f5 lawngreen:7cfc00 lemonchiffon:fffacd lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff
lightgoldenrodyellow:fafad2 lightgray:d3d3d3 lightgreen:90ee90 lightgrey:d3d3d3 lightpink:ffb6c1
lightsalmon:ffa07a lightseagreen:20b2aa lightskyblue:87cefa lightslategray:778899 lightslategrey:778899
lightsteelblue:b0c4de lightyellow:ffffe0 lime:00ff00 limegreen:32cd32 linen:faf0e6 magenta:ff00ff maroon:800000
mediumaquamarine:66cdaa mediumblue:0000cd mediumorchid:ba55d3 mediumpurple:9370db mediumseagreen:3cb371
mediumslateblue:7b68ee mediumspringgreen:00fa9a mediumturquoise:48d1cc mediumvioletred:c71585 midnightblue:191970
mintcream:f5fffa mistyrose:ffe4e1 moccasin:ffe4b5 navajowhite:ffdead navy:000080 oldlace:fdf5e6 olive:808000
olivedrab:6b8e23 orange:ffa500 orangered:ff4500 orchid:da70d6 palegoldenrod:eee8aa palegreen:98fb98
paleturquoise:afeeee palevioletred:db7093 papayawhip:ffefd5 peachpuff:ffdab9 peru:cd853f pink:ffc0cb plum:dda0dd
powderblue:b0e0e6 purple:800080 rebeccapurple:663399 red:ff0000 rosybrown:bc8f8f royalblue:4169e1
saddlebrown:8b4513 salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57 seashell:fff5ee sienna:a0522d silver:c0c0c0
skyblue:87ceeb slateblue:6a5acd slategray:708090 slategrey:708090 snow:fffafa springgreen:00ff7f steelblue:4682b4
tan:d2b48c teal:008080 thistle:d8bfd8 tomato:ff6347 turquoise:40e0d0 violet:ee82ee wheat:f5deb3 white:ffffff
whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32 windowtext:000000""".split())


class Refused(Exception):
    """Nothing is taken: str(e) says why, naming the file; `not_taken` is what was not taken, {what: why}."""

    def __init__(self, why: str, not_taken: dict | None = None):
        super().__init__(why)
        self.not_taken = _cleaned(not_taken or {})


class Element:
    """An element of a page: its tag, attributes, parent and children (elements, and texts); a table's part's rows
    past the first MAX_ROWS, passed over unread: their elements, each as written once (past)."""

    __slots__ = ("tag", "attrs", "parent", "children", "past")

    def __init__(self, tag: str, attrs: dict, parent: Element | None):
        self.tag, self.attrs, self.parent, self.children, self.past = tag, attrs, parent, [], ()
        if parent is not None:
            parent.children.append(self)

    def elements(self) -> list[Element]:
        return [c for c in self.children if isinstance(c, Element)]


@dataclass
class Reference:
    """A file read for its look: its name, its tables (as the question "which table?" shows each one), the
    stylesheets that apply, in order, what reading it did not take ({what: why}), whether its table is made up
    (a .css's), and whether it is a page a browser draws in quirks mode (with no doctype, as email often is: there
    a table does not take the size, weight… of the text around it)."""
    name: str
    tables: list[str]
    elements: list = field(repr=False)
    sheets: list = field(repr=False)
    not_taken: dict = field(default_factory=dict)
    made_up: bool = False
    quirks: bool = False


@dataclass
class Imported:
    """What an import takes: each scope's settings (only those set), what it did not take ({what: why}), and the
    settings in words ("Taken: ..."). touching: the reference says that its cells have no space between them.
    normal: ("body", "line-height normal on td") for each part of the table and what says so of its lines.
    colours: ("header", "#ffffff") for each part and each colour of its cells' text, None where none is said."""
    settings: dict
    not_taken: dict
    taken: str
    touching: bool = False
    normal: list = field(default_factory=list)
    colours: set = field(default_factory=set)

    def over(self, look: dict) -> "Imported":
        """This look over the Table look in Settings `look` ({}: it is that look itself): what the reference says is
        what the table has whatever `look` sets, now or later. Cells that touch have their 0 px set, in words only if
        `look` sets a space. Which sides one line for the four is on, the borders pattern says, the whole table's: so
        it is the grid when the header row and the body have all their lines, and a line all round one of them alone is
        set side by side. Borders: None has each side `look` sets by itself set to none too. Not taken has the lines,
        the padding and the line height the table has from what lies under this look."""
        settings = {scope: dict(self.settings.get(scope, {})) for scope in SCOPES}
        table = settings["table"]
        _readable(settings, self.colours)
        if self.touching and look.get("table", {}).get("cell_space"):
            table["cell_space"] = 0
        taken = _in_words({scope: found for scope, found in settings.items() if found})
        if self.touching:
            table["cell_space"] = 0
        if all("border" in found or f"border_{side}" in found for side in SIDES
               for found in ({**table, **settings["header"]}, {**table, **settings["body"]})):
            table["borders"] = "grid"
        for scope in ("header", "body") if "borders" not in table else ():
            line = settings[scope].pop("border", None)
            settings[scope].update({f"border_{side}": line for side in SIDES
                                    if line and f"border_{side}" not in settings[scope]})
        if table.get("borders") == "none":
            table.update({f"border_{side}": "none" for side in SIDES
                          if any(f"border_{side}" in found for found in look.values())})
        height = {what: _NORMAL for scope, what in self.normal if scope != "footer" and "line_height" not in
                  {**table, **settings[scope]} and "line_height" in {**look.get("table", {}), **look.get(scope, {})}}
        return Imported({scope: found for scope, found in settings.items() if found},
                        {**self.not_taken, **_beneath(settings, look), **_cleaned(height)}, taken)


class _No(str):
    """Why a value is not taken (in place of the value); `also`: what it names that is not taken either, (what, why)
    each."""
    also = ()


class _ByColumn(tuple):
    """Where a value is said, when a .css's rule names its cells' column by place (td:nth-child(odd), td:first-child…):
    a column's look, never a scope's."""


class _ByRow(tuple):
    """Where a value is said, when a .css's rule names its cells' row by place (tr:nth-child(even) td…): a row's look,
    never the body's text; its fill may be the stripes'."""


class _Over(tuple):
    """Where a value a browser draws but Taskloom cannot read is said, after one it reads for the same element
    (_cascade), or a cell's side with no style, no line whatever its width says (_border); one by place stays a
    _ByColumn or _ByRow (_over)."""


def _over(source: tuple, read: tuple | None) -> tuple:
    """`source`, said after one Taskloom reads (_Over), with `read`: where the value in its place in the look is said
    for Taskloom to read (_read): itself, as a browser draws it; the one before it, kept (look); None where what
    Taskloom reads of it decides alone (_border)."""
    found = (_Over if type(source) is tuple else type(source))(source)
    found.read = read
    return found


def _read(source: tuple | None) -> tuple | None:
    """Where the value said at `source` is said for Taskloom to read it: there, or where _over says."""
    return getattr(source, "read", source)


# --- reading the file ---------------------------------------------------------------------------------------------

def read(path) -> Reference:
    """The tables of the file at `path` and the stylesheets that style them: a .css's rules on a table made up for
    them; an .html's own and those its <link>s name in its folder; the HTML body of an .eml or a .msg."""
    path = Path(path)
    kind, name = path.suffix.lower(), path.name
    if kind not in KINDS:
        raise Refused(f"Nothing imported from {name}: only a .css, .html, .eml or .msg file can be imported.")
    try:
        data = path.read_bytes()
    except OSError as e:
        raise Refused(f"Nothing imported from {name}: it cannot be read ({e.strerror or e}).") from None
    if kind == ".css":
        css = _decoded(data)
        made_up, not_taken = _made_up(_sheet(css))
        root, _ = _tree(made_up, math.inf)  # (every row of it: as many as its rules need)
        return Reference(name, ["Table 1"], _all(root, "table"), [css], not_taken, made_up=True)
    page = (_email_html(name, data) if kind == ".eml" else _msg_html(name, data) if kind == ".msg"
            else _decoded(data))
    root, sheets = _tree(page)
    not_taken = {}
    css = [_stylesheet(path.parent.resolve(), how, text, not_taken) for how, text in sheets]
    tables = _data_tables(root)
    if not tables:
        raise Refused(f"Nothing imported from {name}: it has no table.", not_taken)
    return Reference(name, [_described(n, t) for n, t in enumerate(tables, 1)], tables, [c for c in css if c],
                     not_taken, quirks=_quirks(page))


_DOCTYPE = re.compile(r"""(?:\s|<!--.*?-->|<\?[^>]*>)*<!doctype\s+([^\s>]+)"""  # (its name, then its public id
                      r"""(?:\s+public\s*(["'])(.*?)\2(?:\s*(["'])(.*?)\4)?)?""", re.I | re.S)  # and system id)
_QUIRKY = ("+//silmaril//", "-//as//", "-//advasoft ltd//", "-//ietf//", "-//metrius//", "-//microsoft//",
           "-//netscape comm. corp.//", "-//o'reilly and associates//", "-//softquad", "-//spyglass//", "-//sq//",
           "-//sun microsystems corp.//", "-//w3c//dtd html 3", "-//w3c//dtd html 4.0 frameset//",
           "-//w3c//dtd html 4.0 transitional//", "-//w3c//dtd html experimental", "-//w3c//dtd w3 html//",
           "-//w3o//dtd w3 html 3.0//", "-//webtechs//")  # (the public ids a browser draws in quirks mode begin so)
_QUIRKY_IDS = ("html", "-/w3c/dtd html 4.0 transitional/en", "-//w3o//dtd w3 html strict 3.0//en//")


def _quirks(page: str) -> bool:
    """Whether a browser draws the page in quirks mode, as the HTML standard says: with no doctype, another than
    <!DOCTYPE html>, or one of an old HTML (HTML 3, 4.0, 4.01 frameset or transitional with no system id…)."""
    found = _DOCTYPE.match(page.lstrip("\ufeff"))
    public = (found.group(3) or "").lower() if found else ""
    old = public.startswith(("-//w3c//dtd html 4.01 frameset//", "-//w3c//dtd html 4.01 transitional//"))
    return (not found or found.group(1).lower() != "html" or public.startswith(_QUIRKY) or public in _QUIRKY_IDS
            or old and found.group(5) is None)


_CHARSET = re.compile(rb"""<meta[^>]*?charset\s*=\s*["']?\s*([\w.:-]+)|@charset\s+["']([\w.:-]+)""", re.I)


def _decoded(data: bytes) -> str:
    """A page's or a stylesheet's text: by its byte-order mark, else as its <meta> or @charset says, else UTF-8, else
    Windows' cp1252."""
    for mark, codec in ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"),
                        (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(mark):
            return data.decode(codec, "replace")
    named = _CHARSET.search(data[:4096])
    for codec in ([(named.group(1) or named.group(2)).decode("ascii")] if named else []) + ["utf-8"]:
        try:
            return data.decode(codec)
        except (LookupError, UnicodeDecodeError):
            pass
    return data.decode("cp1252", "replace")


def _email_html(name: str, data: bytes) -> str:
    body = email.message_from_bytes(data, policy=email.policy.default).get_body(("html",))
    if body is None:
        raise Refused(f"Nothing imported from {name}: it has no HTML body, so no table to take a look from.")
    try:
        return body.get_content()
    except LookupError:  # (a charset Python does not know)
        return _decoded(body.get_payload(decode=True))


_HTML_STREAM, _HTML_TEXT, _RTF_STREAM = "__substg1.0_10130102", "__substg1.0_1013001F", "__substg1.0_10090102"


def _msg_html(name: str, data: bytes) -> str:
    """An Outlook message's HTML body: as Outlook kept it, or inside its compressed RTF (\\fromhtml1)."""
    if not olefile.isOleFile(data=data):
        raise Refused(f"Nothing imported from {name}: it is not an Outlook message (.msg).")
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            if ole.exists(_HTML_STREAM):
                return _decoded(ole.openstream(_HTML_STREAM).read())
            if ole.exists(_HTML_TEXT):
                return ole.openstream(_HTML_TEXT).read().decode("utf-16-le", "replace")
            rtf = compressed_rtf.decompress(ole.openstream(_RTF_STREAM).read()) if ole.exists(_RTF_STREAM) else b""
    except Exception as e:  # (olefile and compressed_rtf raise errors of their own on a damaged file)
        raise Refused(f"Nothing imported from {name}: it cannot be read as an Outlook message ({e}).") from None
    if b"\\fromhtml1" not in rtf:
        raise Refused(f"Nothing imported from {name}: its body is {'RTF' if rtf else 'text'} with no HTML in it.")
    return rtf_to_html(rtf)


def _stylesheet(folder: Path, how: str, text: str, not_taken: dict) -> str:
    """A <style>'s CSS, or the CSS of the file a <link> names in the reference's folder; a link not read is listed."""
    if how == "style":
        return text
    href = text.strip()
    if not href:
        not_taken['<link rel="stylesheet">'] = NO_FILE
        return ""
    if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//", href):
        not_taken[href] = FETCHED
        return ""
    file = (folder / unquote(re.split(r"[?#]", href)[0])).resolve()
    if not file.is_relative_to(folder):
        not_taken[href] = OUTSIDE
    elif not file.is_file():
        not_taken[href] = "not found beside the reference"
    else:
        try:
            return _decoded(file.read_bytes())
        except OSError as e:
            not_taken[href] = f"it cannot be read ({e.strerror or e})"
    return ""


_RTF = re.compile(r"\\\*\\([a-zA-Z]+)-?\d* ?|\\htmlrtf(\d*) ?|\\ansicpg(\d+) ?|\\uc(\d+) ?|\\u(-?\d+) ?"
                  r"|\\'([0-9a-fA-F]{2})|\\([a-zA-Z]+|[^a-zA-Z'])(?:(?<=[a-zA-Z])-?\d* ?)?|([{}])|[\r\n]+"
                  r"|([^\\{}\r\n]+)", re.S)
_RTF_SKIPPED = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "listtable", "listoverridetable",
                "header", "footer", "footnote", "themedata", "colorschememapping", "datastore", "latentstyles"}
_RTF_CHARS = {"par": "\n", "line": "\n", "tab": "\t", "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c",
              "rdblquote": "\u201d", "emdash": "\u2014", "endash": "\u2013", "bullet": "\u2022", "~": "\xa0",
              "_": "\u2011", "\n": "\n", "\r": "\n", "\\": "\\", "{": "{", "}": "}"}


def rtf_to_html(rtf: bytes) -> str:
    """The HTML an RTF body holds (MS-OXRTFEX): the text of its {\\*\\htmltag} groups and its text outside \\htmlrtf;
    letters as \\'xx in the code page \\ansicpg names and as \\uN, the \\ucN letters after it skipped."""
    out, raw, saved = [], bytearray(), []
    skip = hidden = tag = False
    codec, uc, drop = "cp1252", 1, 0
    for m in _RTF.finditer(rtf.decode("latin-1")):
        destination, hide, page, skips, unicode, byte, word, brace, text = m.groups()
        if raw and byte is None:  # the bytes of the \'xx before: letters of the code page
            out.append(raw.decode(codec, "replace"))
            raw.clear()
        shown = not skip and (tag or not hidden)
        if brace == "{":
            saved.append((skip, hidden, tag, uc))
        elif brace and saved:
            skip, hidden, tag, uc = saved.pop()
        elif destination == "htmltag":
            tag = True
        elif destination or word in _RTF_SKIPPED:
            skip = True
        elif hide is not None:
            hidden = hide != "0"
        elif page:
            try:
                codec = codecs.lookup(f"cp{page}").name
            except LookupError:
                codec = "cp1252"
        elif skips:
            uc = int(skips)
        elif unicode:
            out.append(chr(int(unicode) % 65536) if shown else "")
            drop = uc
        elif byte:
            if shown and not drop:
                raw.append(int(byte, 16))
            drop = max(drop - 1, 0)
        elif text:
            out.append(text[drop:] if shown else "")
            drop = max(drop - len(text), 0)
        elif shown:
            out.append(_RTF_CHARS.get(word, ""))
    out.append(raw.decode(codec, "replace"))
    return "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


# --- the page's elements ------------------------------------------------------------------------------------------

# A comment, ended where a browser ends it (the HTML standard's comment states): "<!-->" and "<!--->" at once, any
# other at its first "-->" or "--!>". One never ended runs on to the page's end: "<!--.*" after it reads that one.
_COMMENT = re.compile(r"<!--(?:-?>|.*?--!?>)", re.S)
_TAG = re.compile(r"""<(/?)([a-zA-Z][^\s/>]*)((?:[^>"']|"[^"]*"|'[^']*')*)>|""" + _COMMENT.pattern
                  + r"|<!--.*|<[!?][^>]*>?", re.S)
_ATTR = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>"']+))?""")
_RAW = ("style", "script", "title", "textarea", "xmp")
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_PARTS = ("table", "thead", "tbody", "tfoot")
_ROW = ("tr", "td", "th")  # (a row's tag, or a cell's: one written with no row is in the row a browser implies)
_ENDS = {"td": ("td", "th"), "th": ("td", "th"), "tr": ("td", "th", "tr"),
         **dict.fromkeys(_PARTS[1:], ("td", "th", "tr", *_PARTS[1:]))}
_PART_TAG = re.compile(r"<(/?)((?i:table|thead|tbody|tfoot))(?=[\s/>])")  # (its name ending as _TAG ends one)
_PART_TAG_OR_COMMENT = re.compile(_COMMENT.pattern + r"|<!--.*|" + _PART_TAG.pattern, re.S)


def _tree(page: str, most: float = MAX_ROWS) -> tuple[Element, list]:
    """The elements of an HTML page, and its stylesheets in order: ("style", its CSS) or ("link", the file it names).
    Each part of a table keeps its first `most` rows: the rest is passed over unread, but for its elements' own look."""
    root = at = Element("#page", {}, None)
    sheets, pos = [], 0
    while True:
        m = _TAG.search(page, pos)
        text = page[pos:m.start() if m else len(page)].strip()
        if text:  # (as a page shows it, its spaces one space: "" for one of &nbsp; alone, still a text)
            at.children.append(" ".join(html.unescape(text).split())[:200])
        if m is None:
            return root, sheets
        pos = m.end()
        if m.group(2) is None:  # a comment, a doctype
            continue
        tag = m.group(2).lower()
        if m.group(1):
            at = _closed(at, tag)
            continue
        attrs = _attributes(m.group(3))
        if tag in _RAW:
            end = re.compile(rf"</{tag}\s*>", re.I).search(page, pos)
            if tag == "style":
                sheets.append(("style", page[pos:end.start() if end else len(page)]))
            pos = end.end() if end else len(page)
            continue
        at = _opening(at, tag)
        if tag in _ROW and at.tag in _PARTS[1:]:  # (a row starts: as written, or the one a browser implies for a cell)
            if sum(c.tag == "tr" for c in at.elements()) >= most:
                pos = _past_rows(page, pos)
                at.past += _later(page, m.start(), pos)
                continue
            at = at if tag == "tr" else Element("tr", {}, at)
        if tag == "link" and "stylesheet" in attrs.get("rel", "").lower().split():
            sheets.append(("link", attrs.get("href", "")))
        element = Element(tag, attrs, at)
        if tag not in _VOID and not m.group(3).rstrip().endswith("/"):
            at = element


def _opening(at: Element, tag: str) -> Element:
    """Where a new `tag` goes: a cell, a row or a part of a table ends the open one before it (HTML's implied end
    tags), within its table; a row or a cell written in the table itself goes in the tbody a browser implies (HTML's
    "in table" insertion mode)."""
    ends, e = _ENDS.get(tag, ()), at
    while ends and e.parent is not None and e.tag != "table":
        if e.tag in ends:
            at = e.parent
        e = e.parent
    return Element("tbody", {}, at) if tag in _ROW and at.tag == "table" else at


def _closed(at: Element, tag: str) -> Element:
    """Where the page goes on after the end tag `tag`: out of the open element it ends; an end tag with none to end
    in its table is passed over."""
    e = at
    while e.parent is not None:
        if e.tag == tag:
            return e.parent
        if e.tag == "table":
            break
        e = e.parent
    return at


def _past_rows(page: str, pos: int) -> int:
    """Where the rows past MAX_ROWS of a table's part end: the next start or end of a part, or of their table, not one
    in a comment. Up to the first comment (found quickly, at a "!") only those tags are looked for; from it, comments
    too."""
    bang = page.find("!", pos + 1)
    while bang > 0 and not page.startswith("<!--", bang - 1):
        bang = page.find("!", bang + 1)
    first, depth = bang - 1 if bang > 0 else len(page), 0
    for m in chain(_PART_TAG.finditer(page, pos, first), _PART_TAG_OR_COMMENT.finditer(page, first)):
        if m.group(2) is None:  # (a comment)
            continue
        tag, end = m.group(2).lower(), m.group(1)
        if tag == "table" and not end:
            depth += 1
        elif tag == "table" and depth:
            depth -= 1
        elif not depth:
            return m.start()
    return len(page)


_START = re.compile(_COMMENT.pattern + r"|<!--.*|<[a-zA-Z][^>]*", re.S)  # (a comment, or a start tag: quickly)
_START_NAMED = re.compile(r"<([^\s/>]*)(.*)", re.S)  # (a start tag's name and attributes)
_CHUNK = 1 << 18  # characters of the rows passed over read at a time


def _later(page: str, start: int, end: int) -> tuple[Element, ...]:
    """The elements of the rows passed over between `start` and `end`, for their own look only: each start tag as
    written once, with no parent (a long table's thousands of rows are a few elements). Read a chunk at a time, each
    ending just past a ">" (no tag goes on past one), or past the comment it ends in; between chunks a millisecond's
    pause lets the editor's thread run (it needs the GIL for each of its events, and gets it while this one waits)."""
    tags, at = {}, start
    while at < end:
        if at > start:
            time.sleep(0.001)
        stop = page.find(">", at + _CHUNK, end) + 1 or end
        found = _START.findall(page, at, stop)
        if found and found[-1][1] == "!" and not _COMMENT.fullmatch(found[-1]):  # (a comment the chunk's end cuts)
            stop = _START.match(page, stop - len(found[-1]), end).end()
        tags.update(dict.fromkeys(found))
        at = stop
    return tuple(Element(tag.lower(), _attributes(attrs), None)
                 for tag, attrs in (_START_NAMED.match(t).groups() for t in tags if t[1] != "!"))


def _attributes(text: str) -> dict:
    """A start tag's attributes, {name in small letters: value}."""
    return {k.lower(): html.unescape(v[1:-1] if v[:1] in "\"'" else v) for k, v in _ATTR.findall(text)}


def _all(element: Element, *tags: str) -> list[Element]:
    """The elements with one of `tags` in `element` (itself too), in the order they are written."""
    found, todo = [], [element]
    while todo:
        e = todo.pop()
        if e.tag in tags:
            found.append(e)
        todo.extend(reversed(e.elements()))
    return found


def _rows(table: Element) -> list[tuple[Element, Element]]:
    """(its part, and the row) of each of the table's own rows, in order: each is in a thead, a tbody or a tfoot."""
    return [(part, r) for part in table.elements() if part.tag in _PARTS[1:] for r in part.elements() if r.tag == "tr"]


def _cells(row: Element) -> list[Element]:
    return [c for c in row.elements() if c.tag in ("td", "th")]


def _data_tables(root: Element) -> list[Element]:
    """The tables holding data: with cells and no table in them, and not marked as laying out the page only (role
    presentation or none) unless all are."""
    tables = [t for t in _all(root, "table") if any(_cells(r) for _, r in _rows(t))
              and not any(_all(c, "table") for _, r in _rows(t) for c in _cells(r))]
    data = [t for t in tables if t.attrs.get("role", "").lower() not in ("presentation", "none")]
    return data or tables


def _text(element: Element) -> str:
    parts = [c if isinstance(c, str) else _text(c) for c in element.children]
    return " ".join(" ".join(parts).split())[:40]


def _described(n: int, table: Element) -> str:
    """A table as the question "which table?" shows it: its number and its first row's texts."""
    rows = _rows(table)
    texts = [t for t in (_text(c) for c in _cells(rows[0][1])) if t] if rows else []
    return f"Table {n}: {' · '.join(texts) or 'no texts in its first row'}"


_COMBINATOR = re.compile(r"\s*[>+~]\s*(?![^(]*\))|\s+(?![^(]*\))")
_LIST = re.compile(r",(?![^(]*\))")


def _made_up(rules: list) -> tuple[str, dict]:
    """A page with one table for a stylesheet alone, so that its rules match as on a page: in its body (what body
    says, its cells show); the classes and ids its selectors name above a cell are on the table and on divs around
    it; a class they name for a cell gives a column of such cells, one for a row a row of them, never more than the
    plain ones (they do not outvote the plain th and td rules); at least 3 plain columns and 4 plain rows, and as many
    as the rules name by place (a first column does not outvote the others either); one plain cell empty, as on a
    page (td:empty); where they name col or colgroup, a colgroup with a col for each column. And what it does not
    guess, listed: a rule naming an id alone (a table's, a row's or a cell's?)."""
    holders, columns, rows, tags = [], [], [], set()
    for selector in (r[0] for r in rules if r[0] != "@"):
        for one in _LIST.split(selector):
            *above, last = _COMBINATOR.split(one.strip())
            tags |= {re.match(r"[a-zA-Z]*", compound).group().lower() for compound in (*above, last)}
            holders += [token for compound in above for token in re.findall(r"[.#][\w-]+", compound)]
            tag = re.match(r"[a-zA-Z]*", last).group().lower()
            names = " ".join(re.findall(r"\.([\w-]+)", last))
            if tag in _PARTS:
                holders += re.findall(r"[.#][\w-]+", last)
            elif tag == "tr" and names:
                rows.append(names)
            elif tag in ("td", "th", "") and names:
                columns.append(names)
    classes = " ".join(dict.fromkeys(h[1:] for h in holders if h[0] == "."))
    ids = list(dict.fromkeys(h[1:] for h in holders if h[0] == "#"))
    columns = [c for c in dict.fromkeys(columns) if not set(c.split()) <= set(classes.split())]
    rows = list(dict.fromkeys(rows))
    far_column, far_row = _places(rules)
    plain = [""] * max(3, len(columns), far_column)

    def row(tag: str, cls: str = "") -> str:
        cells = "".join(f'<{tag} class="{c}">{c or tag}</{tag}>' for c in plain + columns)
        return f'<tr class="{cls}">{cells}</tr>'

    body = "".join(row("td") for _ in range(max(4, len(rows), far_row))) + "".join(row("td", r) for r in rows)
    body = body.replace('<td class="">td<', '<td class=""><', 1)  # (the first plain cell: empty)
    cols = f"<colgroup>{'<col>' * len(plain + columns)}</colgroup>" if tags & {"col", "colgroup"} else ""
    table = (f'<table class="{classes}" id="{ids[0] if ids else ""}">{cols}<thead>{row("th")}</thead>'
             f"<tbody>{body}</tbody></table>")
    return ("<html><body>" + "".join(f'<div id="{i}">' for i in ids) + f'<div class="{classes}">{table}</div>'
            + "</div>" * len(ids) + "</body></html>", _ids_alone(rules, ids))


def _places(rules: list) -> tuple[int, int]:
    """The furthest column and row a stylesheet's rules name by place (td:nth-child(5), tr:nth-of-type(2n+7)…), the
    100th at most (a made-up table no bigger than a page's look needs; the rules past it are listed)."""
    furthest = [0, 0]
    for selector in (r[0] for r in rules if r[0] != "@"):
        for compound in (c for one in _LIST.split(selector) for c in _COMBINATOR.split(one.strip())):
            row = re.match(r"[a-zA-Z]*", compound).group().lower() == "tr"
            for n in re.findall(r"\d+", " ".join(re.findall(r":nth-[\w-]+\(([^)]*)\)", compound))):
                furthest[row] = max(furthest[row], min(int(n), 100))
    return furthest[0], furthest[1]


def _ids_alone(rules: list, ids: list) -> dict:
    """A stylesheet's rules naming an id alone, not one of `ids` (those it names above a cell), listed: what they
    style, a table, a row or a cell, is not guessed."""
    return {_what((prop, value, selector)): AN_ID for selector, found in rules if selector != "@" and all(
        re.fullmatch(r"#[\w-]+", one.strip()) and one.strip()[1:] not in ids for one in _LIST.split(selector))
        for prop, value, _ in found}


# --- stylesheets --------------------------------------------------------------------------------------------------

_CSS_TOKEN = re.compile(r"""/\*.*?(?:\*/|\Z)|<!--|-->|"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?|[{};]|[^"'{};/<-]+|.""",
                        re.S)
_PIECE = re.compile(r"""(?:"[^"]*"|'[^']*'|\([^)]*\)|[^;])+""")


def _sheet(css: str) -> list[tuple]:
    """A stylesheet's rules in order: (selector, [(property, value, !important)]) of each style rule, ("@", prelude)
    of each at-rule (whose rules, as those of @media, are not used), but @layer's (_layer)."""
    rules, head, body, depth = [], [], [], 0
    for token in (m.group() for m in _CSS_TOKEN.finditer(css)):
        if token.startswith("/*") or token in ("<!--", "-->"):
            continue
        if depth == 0 and token == ";":
            stated = " ".join("".join(head).split())
            rules += _layer(stated) if _LAYER.match(stated) else [("@", stated)] if stated.startswith("@") else []
            head = []
        elif token in ("{", "}"):
            depth += 1 if token == "{" else -1 if depth else 0
            if depth == 0 and token == "}" and head:
                prelude = " ".join("".join(head).split())
                rules += (_layer(prelude, "".join(body)) if _LAYER.match(prelude) else
                          [("@", prelude) if prelude.startswith("@") else (prelude, _declarations("".join(body)))])
                head, body = [], []
            elif depth > 1 or (depth == 1 and token == "}"):
                body.append(token)
        else:
            (body if depth else head).append(token)
    return rules


_LAYER = re.compile(r"@layer(?![\w-])", re.I)
_LAYER_NAME = re.compile(r"(?:--|-?[^\W\d])[\w-]*(?:\.(?:--|-?[^\W\d])[\w-]*)*")  # (words joined by dots)
UNREAD_LAYER = ("a browser ignores it and its rules: name a layer in words joined by dots, one to a block, as "
                "@layer base.cells { td { color: #1f4e79 } }")
_ANONYMOUS = count()  # (a layer of no name: each one of its own)
_UNLAYERED = (math.inf,)  # (the rank of a rule of no layer: after every layer's)


class _Layered(tuple):
    """A style rule of an @layer, (selector, declarations), or an @layer naming layers, ("@", "@layer"); `layers`:
    the layers it is in or names, each (its name, the name of each inside it…); `rank`: where its layer comes in the
    cascade (_ranked)."""

    def __new__(cls, rule: tuple, layers: list):
        made = super().__new__(cls, rule)
        made.layers, made.rank = layers, _UNLAYERED
        return made


def _layer(prelude: str, block: str | None = None) -> list:
    """An @layer as _Layered rules: a statement naming layers (`prelude`: "@layer" and their names, a.b for b inside
    a), or the rules of a block (`block`) in the layer `prelude` names (or in one of its own), after one naming the
    layer, so that it comes in its place in the cascade even with no rules. One a browser cannot read (a name not of
    words joined by dots, as .a, a b or 'a'; a block naming more than one layer, a statement none) it drops with its
    rules: ("@", prelude), listed (_at_rule)."""
    names = [name.strip() for name in prelude[6:].split(",")] if prelude[6:].strip() else []
    if not all(map(_LAYER_NAME.fullmatch, names)) or (len(names) > 1 if block is not None else not names):
        return [("@", prelude)]
    paths = [tuple(name.split(".")) for name in names or [f" {next(_ANONYMOUS)}"]]
    found = [_Layered(("@", "@layer"), paths)]
    for rule in _sheet(block) if block is not None else []:
        layered = isinstance(rule, _Layered) or rule[0] != "@"
        found.append(_Layered(rule, [paths[0] + path for path in getattr(rule, "layers", [()])]) if layered else rule)
    return found


def _ranked(rules: list) -> list:
    """Gives each _Layered rule its `rank`, as the cascade orders layers: in the order they are first named, each
    layer's own rules after those of the layers inside it; a rule of no layer (_UNLAYERED) after all of them. The
    rules but the @layers naming layers (which only give their order)."""
    rank, named = {}, Counter()
    for path in (path for rule in rules for path in getattr(rule, "layers", ())):
        for i in range(1, len(path) + 1):
            if path[:i] not in rank:
                named[path[:i - 1]] += 1
                rank[path[:i]] = named[path[:i - 1]]
    for rule in (rule for rule in rules if isinstance(rule, _Layered)):
        rule.rank = (*(rank[rule.layers[0][:i]] for i in range(1, len(rule.layers[0]) + 1)), math.inf)
    return [rule for rule in rules if not isinstance(rule, _Layered) or rule[0] != "@"]


def _declarations(text: str) -> list[tuple[str, str, bool]]:
    """(property, value, !important) of each declaration of a rule or a style attribute, in order."""
    found = []
    for part in _PIECE.findall(text):
        name, colon, value = part.partition(":")
        value = " ".join(value.split())
        important = re.search(r"\s*!\s*important$", value, re.I)
        value = value[:important.start()] if important else value
        if colon and name.strip() and value:
            found.append((name.strip().lower(), value, bool(important)))
    return found


def _at_rule(prelude: str, not_taken: dict):
    """An at-rule listed: an @import is never followed, the rules of @media and the like never used (but those of an
    @layer a browser reads: _layer)."""
    name = re.match(r"@([\w-]*)", prelude).group(1).lower()
    if name == "import":
        found = re.match(r"""@import\s*(?:url\(\s*)?["']?([^"')\s;]*)""", prelude, re.I)
        target = found.group(1) if found else prelude
        remote = re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//", target)
        not_taken[f"@import {target}"] = FETCHED if remote else "an @import is never followed"
    elif name == "media":
        not_taken[prelude] = "a look for some screens only is not taken"
    elif name == "font-face":
        not_taken["@font-face"] = "a font's file is never fetched"
    elif name == "layer":
        not_taken[prelude] = UNREAD_LAYER
    elif name not in ("charset", "namespace"):
        not_taken[f"@{name}"] = NOT_A_LOOK


# --- which rules reach which element ------------------------------------------------------------------------------

_NOT_SHOWN = re.compile(r"::?(?:hover|focus(?:-within|-visible)?|active|visited|before|after|selection|placeholder|"
                        r"first-line|first-letter)\b", re.I)
_MARKED = re.compile(r"""<[a-zA-Z](?:[^>"']|"[^"]*"|'[^']*')*?\sdata-tl="(\d+)"(?:[^>"']|"[^"]*"|'[^']*')*>""")
_NAME = re.compile(r"[a-zA-Z_:][-\w:.]*")
_LEFT_OUT = ("link", "base", "meta", "script", "style")  # (what css_inline could load: never in the page it is given)


def _probe(table: Element) -> tuple[str, list[Element]]:
    """The table and what holds it as a page for css_inline, and its elements in order: each marked data-tl="<its
    place>", with its attributes but not its own style (read apart), and an x for its text (:empty)."""
    chain, e = [], table.parent
    while e is not None and e.parent is not None:
        chain.insert(0, e)
        e = e.parent
    elements, out, todo = [], [], [(e, False) for e in chain] + [(table, False)]
    while todo:
        e, closing = todo.pop(0)
        if closing:
            out.append(f"</{e.tag}>")
            continue
        attrs = "".join(f' {k}="{html.escape(v)}"' for k, v in e.attrs.items()
                        if k not in ("style", "data-tl") and _NAME.fullmatch(k))
        text = "x" if any(isinstance(c, str) for c in e.children) else ""
        out.append(f'<{e.tag}{attrs} data-tl="{len(elements)}">{text}')
        elements.append(e)
        held = e in chain
        inside = [] if held else [(c, False) for c in e.elements() if c.tag not in _LEFT_OUT]
        todo[:0] = inside + ([] if e.tag in _VOID or held else [(e, True)])
    out += [f"</{e.tag}>" for e in reversed(chain) if e.tag not in _VOID]
    return "".join(out), elements


def _matched(page: str, rules: list, places: bool) -> dict[int, list[tuple[str, int, int]]]:
    """For each element of the probe page, the rules that reach it in the order of the cascade (by specificity, then
    as written), each with the selector k of its list that does: (kind, n, k), kind "rule", or "hover" for a rule only
    a hover, a focus or ::before shows; with `places` (a .css's made-up table), "column" or "row" for one naming its
    cells' column or row by place. Tag names are matched in small letters (css_inline misses TH past ~100 elements)."""
    markers = []
    for n, (selector, _) in enumerate(rules):
        for k, one in enumerate(_LIST.split(selector) if _balanced(selector) else []):
            plain = _TYPE.sub(lambda m: m.group(1) or m.group().lower(), _NOT_SHOWN.sub("", one).strip()) or "*"
            kind = "h" if _NOT_SHOWN.search(one) else _by_place(plain) if places else "r"
            markers.append(f"{plain}{{--t{kind}{n}-{k}:1}}")
    done = css_inline.CSSInliner(load_remote_stylesheets=False, extra_css="\n".join(markers)).inline(page)
    found, kinds = {}, {"h": "hover", "r": "rule", "c": "column", "w": "row"}
    for m in _MARKED.finditer(done):
        style = re.search(r'\sstyle="([^"]*)"', m.group())
        if style:
            found[int(m.group(1))] = [(kinds[kind], int(n), int(k))
                                      for kind, n, k in re.findall(r"--t([hrcw])(\d+)-(\d+)\s*:", style.group(1))]
    return found


_TYPE = re.compile(r"""("[^"]*"|'[^']*'|\[[^\]]*\])|(?<![\w.#:-])[a-zA-Z][\w-]*""")  # (a name, not a class's or id's)
_PLACE = re.compile(r":(?:nth-|(?:first|last|only)-(?:child|of-type))", re.I)


def _by_place(one: str) -> str:
    """A selector's kind: "c" when it names its cells' column by place (td:nth-child(odd), td:first-child…), "w" when
    it names their row by place (tr:nth-child(even) td…), else "r"."""
    placed = {re.match(r"[a-zA-Z]*", c).group().lower() for c in _COMBINATOR.split(one) if _PLACE.search(c)}
    return "c" if placed & {"td", "th", ""} else "w" if "tr" in placed else "r"


def _balanced(selector: str) -> bool:
    """Whether a selector's brackets close: one whose do not, browsers pass over (it styles nothing)."""
    return all(selector.count(a) == selector.count(b) for a, b in ("()", "[]"))


_ATTR_CSS = {"bgcolor": "background-color", "valign": "vertical-align", "width": "width"}
_TAG_CSS = {"b": ("font-weight", "bold"), "strong": ("font-weight", "bold"), "i": ("font-style", "italic"),
            "em": ("font-style", "italic"), "u": ("text-decoration", "underline"),
            "s": ("text-decoration", "line-through"), "strike": ("text-decoration", "line-through"),
            "center": ("text-align", "center")}
_FONT_ATTRS = {"color": "color", "face": "font-family"}
IGNORED_FACE = 'a browser ignores it: write font names, as face="Arial, sans-serif"'
_FONT_PX = (10, 13, 16, 18, 24, 32, 48)  # <font size> 1 to 7


def _presentational(e: Element) -> list[tuple[str, str, tuple]]:
    """What an element's attributes and tag say of its look, as CSS below every rule: (property, value, source). A
    table's align is kept as "table:align" (no CSS property, so a margin said too does not hide it: _table_settings)."""
    found = [(prop, e.attrs[attr], (attr, e.attrs[attr], e.tag)) for attr, prop in _ATTR_CSS.items() if attr in e.attrs]
    if "align" in e.attrs and e.tag != "font":
        found.append(("table:align" if e.tag == "table" else "text-align", e.attrs["align"],
                      ("align", e.attrs["align"], e.tag)))
    if e.tag in _TAG_CSS:
        found.append((*_TAG_CSS[e.tag], (*_TAG_CSS[e.tag], e.tag)))
    if e.tag == "font":
        found += [(prop, e.attrs[attr], (attr, e.attrs[attr], "font")) for attr, prop in _FONT_ATTRS.items()
                  if attr in e.attrs]
        if "size" in e.attrs:
            found.append((*_font_size(e.attrs["size"]), ("size", e.attrs["size"], "font")))
    table = e.parent.parent if e.tag in ("td", "th") and e.parent is not None else None
    table = table.parent if table is not None and table.tag in _PARTS[1:] else table
    if table is not None and "cellpadding" in table.attrs:
        found.append(("padding", table.attrs["cellpadding"], ("cellpadding", table.attrs["cellpadding"], "table")))
    return [f for f in found if f[1]]


def _font_size(size: str) -> tuple[str, str]:
    """<font size> as browsers show it: 1 to 7, +n and -n counted from 3, a size past them kept within them. What is
    not a number browsers ignore: kept as "font:size" (no CSS property, so a CSS size on the font too does not hide
    it), no look, so it is listed."""
    found = re.match(r"\s*([+-]?)(\d+)", size)
    if not found:
        return "font:size", size
    sign, digits = found.groups()
    n = int(sign + digits) + (3 if sign else 0)
    return "font-size", f"{_FONT_PX[min(max(n, 1), 7) - 1]}px"


_ROLLED_BACK = {*(f"padding-{s}" for s in SIDES),  # (what revert-layer takes back to its attributes' look, or to none)
                *(f"border-{s}-{p}" for s in SIDES for p in ("style", "width", "color"))}
_FIRST_VALUES = {"padding": "0", "border-width": "medium", "border-style": "none", "border-color": "currentcolor"}


def _cascade(elements: list, rules: list, matched: dict, first: int, not_taken: dict, over: dict | None = None,
             kept=()) -> list[dict]:
    """Each element's declared look, {property: (value, source)}, each shorthand as its parts; source: (property,
    value, where) as written. From the lowest: its attributes and tag, its rules in the cascade's order (_in_order),
    its style attribute, the rules' !important, its style's !important. A rule only a hover or a focus shows is
    listed; so is a value a browser ignores (said alone too: no look of the element, _passed_over). One it draws but
    Taskloom cannot read after one it can is as a browser draws it, said at an _Over (`over`: {what: what Not taken
    says where the one before is kept}, _kept); but where it is in `kept` (what: _look), the one before stays in its
    place. An attribute or a tag is as browsers read it: no CSS value to check, but a <font face> no font-family can
    be (Georgia, inherit), which a browser ignores: listed. A value of revert-layer, and a padding or a border's width,
    style or colour of a keyword, is as a browser draws it (_rolled_back; `before`: the look below the layer saying
    it)."""
    declared, over = [], {} if over is None else over
    for i, e in enumerate(elements):
        hinted = {}
        for prop, value, source in _presentational(e):
            if source[0] == "face" and not _fits(prop, value.lower()):
                not_taken[_what(source)] = IGNORED_FACE
            else:
                hinted.update((p, (v, source)) for p, v in _longhands(prop, value))
        look, before, layer = dict(hinted), hinted, None
        for at, prop, value, source in _in_order(i, e, rules, matched, first, not_taken):
            before, layer = (before, layer) if at == layer else (dict(look), at)
            parts = _longhands(prop, value)
            sets = _FONT_PARTS if prop == "font" else [p for p, _ in parts]  # (font 12px: no part read, all five set)
            earlier = next((look[p][1] for p in sets if p in look), None)
            why, kept_line = _passed_over(prop, value, earlier, e.tag), _kept(prop, value, earlier)
            if why:
                not_taken[_what(source)] = why
            elif kept_line and _what(source) in kept:
                look.update({p: (look[p][0], _over(source, look[p][1])) for p in sets if p in look})
            else:
                over.update({_what(source): kept_line} if kept_line else {})
                look.update({p: (v, _over(source, source) if kept_line else source) for p, v in parts})
                for p, _ in parts:
                    _rolled_back(look, p, value.strip().lower(), before)
        declared.append(look)
    return declared


def _in_order(i: int, e: Element, rules: list, matched: dict, first: int, not_taken: dict) -> list[tuple]:
    """What reaches the element e (elements[i]: _cascade) from the lowest, (where, property, value, source) each:
    `where` the layer's place in the cascade, rules of the same one in the cascade's order (by specificity, then as
    written: _matched). Its rules (those of an earlier @layer lower, _ranked), its style attribute (with the rules of
    no layer), then the !important ones: of the rules of no layer, of each layer from the last named, of its style
    attribute. A rule only a hover or a focus shows on the table or in it is listed."""
    found = []
    for kind, n, _ in matched.get(i, []):
        selector, said = rules[n]
        rank = getattr(rules[n], "rank", _UNLAYERED)
        for prop, value, strong in said:
            if kind == "hover" and i >= first:
                not_taken[_what((prop, value, selector))] = HOVER
            elif kind != "hover":
                source = {"rule": tuple, "column": _ByColumn, "row": _ByRow}[kind]((prop, value, selector))
                found.append(((1, tuple(-r for r in rank)) if strong else (0, rank), prop, value, source))
    label = e.tag + "".join(f".{c}" for c in e.attrs.get("class", "").split())
    found += [((2,) if strong else (0, _UNLAYERED), prop, value, (prop, value, f"a {label}"))
              for prop, value, strong in _declarations(e.attrs.get("style", ""))]
    return sorted(found, key=lambda one: one[0])


def _rolled_back(look: dict, prop: str, keyword: str, before: dict):
    """A property said with `keyword` in `look`, as a browser draws it: for revert-layer, what the layers below say
    (`before`: the look below the one saying it, at the lowest what the attributes say, as a table's cellpadding), or
    else as revert (_longhands), but a padding or a border's width, style or colour, as if not said; for initial,
    unset or revert of one of those, its first value (0, medium, none, currentcolor): none of them is inherited, and a
    browser's own look says none of them for a table or its cells (revert drops what the attributes say too)."""
    if keyword == "revert-layer" and prop in before:
        look[prop] = before[prop]
    elif keyword == "revert-layer" and prop in _ROLLED_BACK:
        del look[prop]
    elif keyword in ("initial", "unset", "revert") and prop in _ROLLED_BACK:
        look[prop] = (_FIRST_VALUES[_SIDE.sub("", prop)], look[prop][1])


_PARTS_OF = re.compile(r"(?:[^\s(]|\([^)]*\))+")
_FOUR = ((0, 0, 0, 0), (0, 1, 0, 1), (0, 1, 2, 1), (0, 1, 2, 3))  # which value each side takes, by how many are given
_WIDTHS = {"thin": "1px", "medium": "3px", "thick": "5px"}
_STYLES = {"none", "hidden", "dotted", "dashed", "solid", "double", "groove", "ridge", "inset", "outset"}
_NUM = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"  # (a number as CSS reads it: +4, .5, 4e0; 4em is 4 em)
_UNITLESS = re.compile(_NUM)
_QUANTITY = re.compile(rf"({_NUM})([a-zA-Z%]*)")
_FONT = re.compile(rf"(.*?)({_NUM}[a-z%]+|(?:xx?-)?(?:small|large)|medium)(?:\s*/\s*(\S+))?\s+(.+)$", re.I)
_FONT_PARTS = ("font-style", "font-weight", "font-size", "line-height", "font-family")


def _longhands(prop: str, value: str) -> list[tuple[str, str]]:
    """A declaration as the properties it sets: a shorthand as each of its parts (those it does not give at their
    first values); one a browser draws but Taskloom cannot read (var()…), or a font of a keyword every property takes
    (inherit…), as each part, each the whole value. revert-layer is revert here: _cascade puts back what an earlier
    @layer or the attributes say (_rolled_back)."""
    value = "revert" if value.strip().lower() == "revert-layer" else value
    if prop in ("padding", "margin", "border-width", "border-style", "border-color"):
        return _sides(prop, value)
    if prop == "border" or prop in (f"border-{side}" for side in SIDES):
        return _border_parts(prop, value)
    drawn = _unread(prop, value) == "drawn"
    if prop == "background":
        colours = [p for p in _PARTS_OF.findall(value) if _colour(p) is not None]
        return [("background-color", value if drawn else colours[-1] if colours else "transparent")] + [
            ("background-image", image) for image in re.findall(r"url\([^)]*\)", value)]
    if prop == "font" and (drawn or value.strip().lower() in _GLOBAL):
        return [(part, value) for part in _FONT_PARTS]
    found = _FONT.match(value) if prop == "font" else None
    if found:
        return _font_parts(found)
    return [("text-decoration-line" if prop == "text-decoration" else prop, value)]


def _sides(prop: str, value: str) -> list[tuple[str, str]]:
    """padding, margin, border-width, -style or -color: 1 to 4 values, as CSS gives them to the 4 sides."""
    kind, _, part = prop.partition("-")
    parts = _PARTS_OF.findall(value)[:4] or [value]
    return [(f"{kind}-{side}{'-' + part if part else ''}", parts[i]) for side, i in zip(SIDES, _FOUR[len(parts) - 1])]


def _border_parts(prop: str, value: str) -> list[tuple[str, str]]:
    """border or border-<side>: its style, width and colour, in any order, each side's."""
    parts = _PARTS_OF.findall(value)
    style = next((p.lower() for p in parts if p.lower() in _STYLES), "none")
    width = next((p for p in parts if p.lower() in _WIDTHS or _QUANTITY.fullmatch(p)), "medium")
    colour = next((p for p in parts if p.lower() not in _STYLES and p != width), "currentcolor")
    return [(f"border-{side}-{k}", v) for side in (SIDES if prop == "border" else (prop[7:],))
            for k, v in (("style", style), ("width", width), ("color", colour))]


def _font_parts(found: re.Match) -> list[tuple[str, str]]:
    """font: [style] [weight] size[/line-height] family."""
    before = found.group(1).split()
    return [("font-style", next((p for p in before if p in ("italic", "oblique")), "normal")),
            ("font-weight", next((p for p in before if p in ("bold", "bolder") or _UNITLESS.fullmatch(p)), "normal")),
            ("font-size", found.group(2)), ("line-height", found.group(3) or "normal"),
            ("font-family", found.group(4))]


# --- values -------------------------------------------------------------------------------------------------------

def _colour(value: str):
    """A CSS colour as #rrggbb; "none" for one that cannot be seen (transparent); a _No for one only partly seen;
    None for what is not a colour."""
    v = value.strip().lower()
    if v in ("transparent", "none", "initial", "unset", "revert"):
        return "none"
    if v in _NAMED:
        return f"#{_NAMED[v]}"
    if re.fullmatch(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", v):
        digits = v[1:] if len(v) > 5 else "".join(c * 2 for c in v[1:])
        return _seen(digits[:6], int(digits[6:] or "ff", 16) / 255)
    found = re.fullmatch(r"(rgba?|hsla?)\(\s*([^)]*?)\s*\)", v)
    numbers = _numbers(*found.groups()) if found else None
    if numbers is None:
        return None
    alpha = _fraction(numbers[3]) if len(numbers) == 4 else 1
    if found.group(1).startswith("hsl"):
        hue = float(numbers[0].removesuffix("deg"))
        saturation, lightness = (float(n.removesuffix("%")) / 100 for n in numbers[1:3])
        a = saturation * min(lightness, 1 - lightness)
        channels = [lightness - a * max(-1, min((k + hue / 30) % 12 - 3, 9 - (k + hue / 30) % 12, 1))
                    for k in (0, 8, 4)]
    else:
        channels = [_fraction(n) if n.endswith("%") else float(n) / 255 for n in numbers[:3]]
    return _seen("".join(f"{_half_up(min(max(c, 0), 1) * 255):02x}" for c in channels), alpha)


def _numbers(function: str, inside: str) -> list[str] | None:
    """An rgb()'s or hsl()'s numbers (`inside`: what is in its brackets) as a browser reads them: three and an alpha,
    with a comma between each, or a space and a / before the alpha; with commas, rgb()'s all numbers or all %, and
    hsl()'s last two in %. None for what a browser ignores."""
    hsl, commas = function.startswith("hsl"), "," in inside
    spaced = re.fullmatch(r"(\S+)\s+(\S+)\s+([^\s/]+)(?:\s*/\s*(\S+))?", inside)
    numbers = re.split(r"\s*,\s*", inside) if commas else [n for n in spaced.groups() if n] if spaced else []
    units = (("", "deg") if hsl else ("", "%"), *[("%",) if hsl and commas else ("", "%")] * 2, ("", "%"))  # (each's)
    quantities = [_quantity(n) for n in numbers]
    if len(numbers) not in (3, 4) or not all(found and found[1] in u for found, u in zip(quantities, units)):
        return None
    return None if commas and not hsl and len({n.endswith("%") for n in numbers[:3]}) > 1 else numbers


def _seen(digits: str, alpha: float):
    return f"#{digits}" if alpha >= 1 else "none" if alpha <= 0 else _No(SEE_THROUGH)


def _fraction(n: str) -> float:
    return float(n[:-1]) / 100 if n.endswith("%") else float(n)


def _half_up(x: float) -> int:
    return math.floor(x + 0.5)


_UNITS = {"px": 1, "pt": 4 / 3, "pc": 16, "in": 96, "cm": 96 / 2.54, "mm": 96 / 25.4, "": 1}
_KEYWORD_SIZES = {"xx-small": "9px", "x-small": "10px", "small": "13px", "medium": "16px", "large": "18px",
                  "x-large": "24px", "xx-large": "32px", "xxx-large": "48px", "smaller": f"{1 / 1.2}em",
                  "larger": "1.2em", "initial": "16px"}  # (as browsers draw them; initial: medium)
_NO_LOOK_SIZES = ("xxx-large",)  # (listed as no look here; what is said in em of one is of its px all the same)
_AS_PARENTS = ("inherit", "unset", "revert", "revert-layer")  # (a font size so said is its parent's)


def _quantity(value: str) -> tuple[float, str] | None:
    """A number and its unit (in small letters, "" for none) as CSS reads them: +4px, .5em, 4e0PX (4 px); None for
    what is not one, or one too large to draw."""
    found = _QUANTITY.fullmatch(value.strip())
    number = float(found.group(1)) if found else math.inf
    return (number, found.group(2).lower()) if math.isfinite(number) else None


def _px(value: str, size, percent_of=None, root=16.0):
    """A length in px (em: of `size`; rem: of `root`, the page's font size; %: of `percent_of`, where a % is one); None
    for what is not a length. Of a font size Taskloom cannot know, given as the source of the one it cannot read that a
    browser works it out from (_font_px), that source (but 0 px for 0)."""
    found = _quantity(value)
    if not found:
        return None
    per = {**_UNITS, "em": size, "rem": root, "%": percent_of or None}.get(found[1])
    if isinstance(per, tuple):
        return per if found[0] else 0.0
    return None if per is None else found[0] * (per / 100 if found[1] == "%" else per)


def _font_px(said: tuple, parent, root):
    """A font size, said (value, source), in px: of its parent's `parent` (em, %, smaller, larger), of the page's
    `root` (rem). Where Taskloom cannot read it, or what it is of is a size Taskloom cannot know, the source of the
    font size it cannot read that a browser works it out from. None for one as if not said (inherit…: the parent's)."""
    value, source = said
    if _cannot_read(_read(source)):
        return source
    return _px(_KEYWORD_SIZES.get(value.strip().lower(), value), parent, parent, root)


def _whole(px):
    """A size in px (_px) in whole px; or why it is not taken: for None, no length; for the source of a font size
    Taskloom cannot read that a browser works it out from (_font_px), that."""
    if px is None:
        return _No(NOT_A_LOOK)
    if not isinstance(px, tuple):
        return _half_up(px)
    found = _No(SIZED_BY_UNREAD)
    found.also = ((_what(px), _cannot_read(px)),)  # (that font size, with how to write it)
    return found


def _root_size(top: Element, look: dict):
    """The page's font size, that rem is of (_font_px): its html's, `top` (`look`: its declared look; there em, % and
    rem are of a browser's own 16 px), or that 16 px where it says none or the page has no html."""
    px = _font_px(look["font-size"], 16.0, 16.0) if top.tag == "html" and "font-size" in look else None
    return 16.0 if px is None else px


def _font_sizes(line, looks: list, root) -> tuple[list, tuple | None]:
    """The font size of each of `line` (the indexes in `looks` of the elements from the page down) in px, as _font_px
    (`root`: the page's, _root_size); and the deepest said, as the setting's (_whole) with its source, or None (one of
    _AS_PARENTS is as if not said)."""
    size, sizes, said = 16.0, [], None
    for i in line:
        value, source = looks[i].get("font-size", (_AS_PARENTS[0], None))
        if value.strip().lower() not in _AS_PARENTS:
            px = _font_px((value, source), size, root if i else 16.0)  # (the page's own rem: of 16 px)
            size = size if px is None else px
            said = (_No(NOT_A_LOOK) if value.strip().lower() in _NO_LOOK_SIZES else _whole(px), source)
        sizes.append(size)
    return sizes, said


BROWSER_FONT = (f"a browser's own font, not the same on every PC: name one, as font-family: Times New Roman; "
                f"{TABLE_LOOK['table']['font']} kept")


def _family(value: str) -> tuple[str | None, dict]:
    """The font a font-family list gives: the first of Taskloom's fonts (that come with Windows and Mac) in it; and
    the names before it, listed with why. A name in quotes is a font's name, even spelt as a keyword ('inherit') or
    a generic font ('serif'), or empty (''); a list naming a keyword unquoted a browser ignores (_FAMILIES), so it is
    not read here."""
    names = [n.strip("'\"").strip() or n for n in (n.strip() for n in value.split(",")) if n[:1] in ("'", '"') or n
             and n.lower() not in ("serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui")]
    fonts = {f.lower(): f for f in FONTS}
    at = next((i for i, n in enumerate(names) if n.lower() in fonts), len(names))
    font = fonts[names[at].lower()] if at < len(names) else None
    why = f"not on every PC; {font} taken" if font else f"not on every PC; {TABLE_LOOK['table']['font']} kept"
    return font, {f"font-family {n}": why for n in names[:at]}


_WORDS = {"font-weight": {"bold": True, "bolder": True, "normal": False, "lighter": False},
          "font-style": {"italic": True, "oblique": True, "normal": False},
          "text-transform": {"uppercase": "upper", "lowercase": "lower", "capitalize": "capitalize",
                             "none": "as_typed"},
          "text-align": {"left": "left", "center": "center", "right": "right", "start": "left", "end": "right",
                         "-webkit-center": "center"},
          "text-decoration-line": {"underline": "underline", "line-through": "strikethrough", "none": "none"},
          "vertical-align": {"top": "top", "middle": "middle", "bottom": "bottom"}}
_TEXT_KEYS = {"color": "color", "font-family": "font", "font-weight": "bold", "font-style": "italic",
              "text-transform": "case", "letter-spacing": "letter_spacing", "line-height": "line_height",
              "text-align": "align", "text-decoration-line": "line", "vertical-align": "valign"}

_INHERITS = ("inherit", "unset")  # (a text look so said is the one around it, as a browser draws its text)
_FIRST_TEXT = {"font-weight": "normal", "font-style": "normal", "text-transform": "none", "letter-spacing": "normal",
               "line-height": "normal", "text-align": "start", "color": "black", "vertical-align": "baseline"}
_QUIRKS_TABLE = ("font-weight", "font-style", "line-height", "text-align")  # (a table's own, with no doctype)


def _text_said(prop: str, said: tuple, resets: bool) -> tuple | None:
    """What a text property said, (value, source), draws with: None where it is the one around it (inherit, unset but
    for vertical-align, which is not inherited; revert, as a browser's own look of a cell or of what holds it says
    none of them, but a th's bold and centring: _text_looks; a line under text said around, drawn whatever is said
    here); its first value for initial, and unset of vertical-align (font-family's: not known, as if not set), where
    it `resets` what is drawn (a value said around it, a th's own bold or centring, a cell's middle), else None: as
    with nothing said, the first values a browser draws."""
    v = said[0].strip().lower()
    if prop == "text-decoration-line" and v in _GLOBAL or v in ("inherit", "revert") or (
            v == "unset" and prop != "vertical-align"):
        return None
    if v in ("initial", "unset"):
        return (_FIRST_TEXT.get(prop, said[0]), said[1]) if resets else None
    return said


def _quirks_reverted(declared: list, first: int, quirks: bool):
    """In a page with no doctype (`quirks`), a table (declared[first]: its declared look) saying initial or revert
    for font-weight, font-style, line-height or text-align that what holds it says (declared[:first]): its first
    value, as a browser's own look of a table there says, written as it resets what is said around (_text_said; a
    browser ignores what holds a table says of them there: _QUIRKS)."""
    for prop in _QUIRKS_TABLE if quirks else ():
        value, source = declared[first].get(prop, ("", None))
        if value.strip().lower() in ("initial", "revert") and any(prop in look for look in declared[:first]):
            declared[first][prop] = (_FIRST_TEXT[prop], source)


def _setting(prop: str, value: str, size, root):
    """A text property's value as its setting's (a _No: why it is not taken; None: as if not set); `size`: the font
    size it is said with, `root` the page's (_font_px). A font-family of initial (where it resets a font said around:
    _text_said) is a browser's own font."""
    v = value.strip().lower()
    if prop == "font-family" and v == "initial":
        return _No(BROWSER_FONT)
    if v in ("inherit", "initial", "unset", "revert") or (prop == "line-height" and v == "normal"):
        return None
    if prop == "font-family":
        return _family(value)[0]
    if prop == "color":
        found = _colour(v)
        return _No(SEE_THROUGH) if found == "none" else found if found is not None else _No(NOT_A_LOOK)
    number = _quantity(v)
    if prop == "font-weight" and number and not number[1]:
        return number[0] >= 600
    if prop == "line-height" and number and not number[1]:
        v = f"{number[0]}em"  # (a number alone: that many times the font size)
    if prop in ("letter-spacing", "line-height"):
        px = 0 if v == "normal" else _px(v, size, size, root)
        if px is None or isinstance(px, tuple):
            return _whole(px)
        return math.floor(px * 10 + 0.5) / 10 if prop == "letter-spacing" else _half_up(px)
    found = _WORDS[prop].get(v.split()[0] if v else v)
    return _No(NOT_A_LOOK) if found is None else found


# --- what a browser ignores, and what it draws that Taskloom cannot read ------------------------------------------

_GENERIC = r"(?:serif|sans-serif|monospace|cursive|fantasy|system-ui|math|emoji|fangsong|ui-[a-z-]+|-webkit-body)"
_ONE_FAMILY = (r"""\s*(?:"[^"]*"|'[^']*'|(?!(?:inherit|initial|unset|revert|revert-layer|default)\s*(?:,|$))"""
               rf"""(?!{_GENERIC}\s+[^\s,])-?[^\W\d][\w-]*(?:\s+-?[^\W\d][\w-]*)*)\s*""")  # (serif alone, as a name)
_FAMILIES = re.compile(rf"{_ONE_FAMILY}(?:,{_ONE_FAMILY})*")
_FONT_STYLE = re.compile(r"normal|italic|oblique(?:\s+[+-]?(?:[1-8]?\d(?:\.\d+)?|\.\d+|90(?:\.0+)?)deg)?")
_SIZE = {"length", "number", "%"}  # (0 or more: a number with no unit is in px in a page with no doctype)
_SIGNED = {*_SIZE, "-length", "-number", "-%"}
_COLOURS = ({"colour"}, 1)
_STRETCHES = {f"{how}{way}" for how in ("", "semi-", "extra-", "ultra-") for way in ("condensed", "expanded")}
_EXTENT = (({*_SIZE, "auto", "min-content", "max-content", "fit-content", "stretch", "-webkit-fill-available",
             "-moz-available"}, 1),)
_GRAMMAR = {  # {property: (its parts, each (what it may be, how many times at most), or a pattern; how to write it,
    # None for a property Taskloom does not read)}
    "color": ((_COLOURS,), "write a colour, as color: #1f4e79"),
    "background-color": ((_COLOURS,), "write a colour, as background-color: #f2f2f2"),
    "background": ((_COLOURS, ({*_SIGNED, "url", "/", ",", "none", "left", "right", "top", "bottom", "center", "auto",
                                "cover", "contain", "repeat", "repeat-x", "repeat-y", "no-repeat", "space", "round",
                                "scroll", "fixed", "local", "border-box", "padding-box", "content-box", "text"},
                               math.inf)), "write a colour, as background: #f2f2f2"),
    "border": ((({"length", *_WIDTHS}, 1), (_STYLES, 1), _COLOURS), "write a width, a style and a colour, as border: "
               "1px solid #000000"),
    "border-width": ((({"length", "number", *_WIDTHS}, 4),), "write lengths of 0 or more, as border-width: 1px"),
    "border-style": (((_STYLES, 4),), "write a style, as border-style: solid"),
    "border-color": ((({"colour"}, 4),), "write a colour, as border-color: #000000"),
    "padding": (((_SIZE, 4),), "write lengths of 0 or more, as padding: 4px"),
    "margin": ((({*_SIGNED, "auto"}, 4),), "write lengths or auto, as margin: 0 auto"),
    "width": (_EXTENT, "write a length of 0 or more, as width: 100%"),
    "height": (_EXTENT, None),
    "white-space": ((({"normal", "pre", "pre-wrap", "pre-line", "collapse", "preserve", "preserve-breaks",
                       "preserve-spaces", "break-spaces"}, 1), ({"wrap", "nowrap"}, 1)), None),
    "text-indent": ((({*_SIGNED}, 1), ({"hanging"}, 1), ({"each-line"}, 1)), None),
    "border-collapse": ((({"collapse", "separate"}, 1),), "write collapse or separate, as border-collapse: collapse"),
    "border-spacing": ((({"length", "number"}, 2),), "write one or two lengths of 0 or more, as border-spacing: 4px "
                       "6px"),
    "font": ((({"normal"}, 4), ({"italic", "oblique"}, 1), ({"small-caps"}, 1),  # (the parts before its size)
              ({"weight", "bold", "bolder", "lighter"}, 1), (_STRETCHES, 1)), "write a size and a font, as font: bold "
             "12px Arial"),
    "font-family": (_FAMILIES, "write font names, as font-family: Arial, sans-serif"),
    "font-size": ((({*_SIZE, *_KEYWORD_SIZES, "math"}, 1),), "write a length of 0 or more, as "
                  "font-size: 12px"),
    "font-weight": ((({"weight", "normal", "bold", "bolder", "lighter"}, 1),), "write a weight, as font-weight: bold"),
    "font-style": (_FONT_STYLE, "write normal, italic or oblique, as font-style: italic"),
    "text-transform": ((({"capitalize", "uppercase", "lowercase", "none", "math-auto"}, 1),
                        ({"full-width", "none", "math-auto"}, 1), ({"full-size-kana", "none", "math-auto"}, 1)),
                       "write a case, as text-transform: uppercase"),  # (none alone)
    "letter-spacing": ((({"length", "number", "-length", "-number", "normal"}, 1),), "write a length or normal, as "
                       "letter-spacing: 1px"),
    "line-height": ((({*_SIZE, "normal"}, 1),), "write a length of 0 or more, as line-height: 20px"),
    "text-align": ((({*_WORDS["text-align"], "justify", "justify-all", "match-parent", "-webkit-match-parent",
                      "-webkit-left", "-webkit-right", "-moz-left", "-moz-right"}, 1),), "write left, center or right, "
                   "as text-align: right"),
    "vertical-align": ((({*_SIGNED, *_WORDS["vertical-align"], "baseline", "sub", "super", "text-top", "text-bottom",
                          "-webkit-baseline-middle"}, 1),), "write top, middle or bottom, as vertical-align: top"),
    "text-decoration": ((*(({line, "none"}, 1) for line in ("underline", "overline", "line-through", "blink")),
                         ({"solid", "double", "dotted", "dashed", "wavy"}, 1), _COLOURS,
                         ({"length", "%", "auto", "from-font"}, 1)), "write a line, as text-decoration: underline"),
}  # (none, a word of each part, takes them all)
_GRAMMAR["text-decoration-line"] = (_GRAMMAR["text-decoration"][0][:4], _GRAMMAR["text-decoration"][1])
_GLOBAL = ("inherit", "initial", "unset", "revert", "revert-layer")  # (every property takes them)
_SIDE = re.compile(r"-(?:top|right|bottom|left)(?=-|$)")
_READ_FUNCTIONS = {"rgb", "rgba", "hsl", "hsla", "url"}
_FUNCTION = re.compile(r"([a-z-][\w-]*)\(")
_DRAWN_UNIT = re.compile(rf"(?<![\w#.]){_NUM}(?:[sld]?v(?:w|h|i|b|min|max)|cq(?:w|h|i|b|min|max)|"
                         r"r?(?:ex|ch|lh|cap|ic)|q)\b")  # (1vw, 2ch…: lengths browsers draw, Taskloom cannot read)
_NUMBER = re.compile(rf"{_NUM}(px|pt|pc|in|cm|mm|em|rem|%|deg|grad|rad|turn)?")
_TOKENS = re.compile(r"(?:[^\s(/,]|\([^)]*\))+|[/,]")
_SYSTEM_COLOURS = {  # (each reader's system says which colour; windowtext is read: Taskloom's black)
    "accentcolor", "accentcolortext", "activetext", "buttonborder", "buttonface", "buttontext", "canvas", "canvastext",
    "field", "fieldtext", "graytext", "highlight", "highlighttext", "linktext", "mark", "marktext", "selecteditem",
    "selecteditemtext", "visitedtext", "activeborder", "activecaption", "appworkspace", "background",
    "buttonhighlight", "buttonshadow", "captiontext", "inactiveborder", "inactivecaption", "inactivecaptiontext",
    "infobackground", "infotext", "menu", "menutext", "scrollbar", "threeddarkshadow", "threedface", "threedhighlight",
    "threedlightshadow", "threedshadow", "window", "windowframe"} - set(_NAMED)
_SYSTEM_FONTS = {"caption", "icon", "menu", "message-box", "small-caption", "status-bar"}
_COLOURED = ("color", "background-color", "background", "border", "border-color")  # (a colour Taskloom reads)


def _unread(prop: str, value: str) -> str | None:
    """How a browser and Taskloom take a value of a property _GRAMMAR knows: "ignored", a browser passes over it;
    "drawn", a browser draws it but Taskloom cannot read it (calc(), var(), color-mix(), 1vw, a system colour, a
    cell's padding in %…), of a property Taskloom reads; None: both read it, or it is a keyword every property takes,
    or the property is one _GRAMMAR does not know (or Taskloom does not read, but for a value a browser ignores). One
    with a part Taskloom cannot read a browser ignores as it would with that part read (_stood_in: font: 1vw inherit
    as font: 1px inherit)."""
    base, v = _SIDE.sub("", prop), value.strip().lower()
    if base not in _GRAMMAR or v in _GLOBAL:
        return None
    read = None if base == "font" and v in _SYSTEM_FONTS else _stood_in(v)
    if read is not None and not _fits(base, read, base != prop):
        return "ignored"
    if read != v:
        return "drawn" if _GRAMMAR[base][1] else None
    drawn = base == "padding" and "%" in v or base in _COLOURED and _SYSTEM_COLOURS & set(_TOKENS.findall(v))
    return "drawn" if drawn else None


_MATH = re.compile(r"(?<![\w-])(?:calc|min|max|clamp)\(([^()]*)\)")
_MATH_KINDS = (("px", r"[\d.](?:px|pt|pc|in|cm|mm|q|r?em)\b"), ("%", "%"), ("deg", r"[\d.](?:deg|grad|rad|turn)\b"),
               ("", ""))  # (what calc() and the like stand for: a length, a %, an angle, else a number)


def _stood_in(v: str) -> str | None:
    """A value (in lower case) with each part Taskloom cannot read as one of the same kind it reads: a length such as
    1vw as 1px (-1px below 0), calc(), min(), max() and clamp() as 1px, 1%, 1deg or 1 by the units in them; None where
    a part may be anything, or Taskloom does not know what (var(), env(), color-mix()…)."""
    v = _DRAWN_UNIT.sub(lambda found: "-1px" if found.group().startswith("-") else "1px", v)
    while _MATH.search(v):
        v = _MATH.sub(lambda found: next(f"1{unit}" for unit, units in _MATH_KINDS if re.search(units, found.group(1))),
                      v)
    return None if set(_FUNCTION.findall(v)) - _READ_FUNCTIONS else v


def _fits(prop: str, value: str, side: bool = False) -> bool:
    """Whether a browser takes a value (in lower case) of a property _GRAMMAR knows, as it says: each part fits
    one of its parts, each of those said at most as many times as it may be (`side`: once, as padding-top). A font's
    size, line height and font names fit theirs; the parts before its size, its own."""
    allowed = _GRAMMAR[prop][0]
    if isinstance(allowed, re.Pattern):
        return allowed.fullmatch(value) is not None
    found = _FONT.match(value) if prop == "font" else None
    if prop == "font" and not (found and _fits("font-size", found.group(2)) and _fits("font-family", found.group(4))
                               and _fits("line-height", found.group(3) or "normal")):
        return False
    kinds = [_kinds(part) for part in _TOKENS.findall(found.group(1) if found else value)]
    said = Counter(i for k in kinds for i, (may, _) in enumerate(allowed) if k & may)
    return bool(kinds or found) and all(any(k & may for may, _ in allowed) for k in kinds) and all(
        said[i] <= (1 if side else most) for i, (_, most) in enumerate(allowed))


def _kinds(part: str) -> set[str]:
    """What one part of a value can be: a "length" (with a unit, or 0), a "number" (with none; a "weight" too, from 1
    to 1000), a "%" or an "angle", each with "-" before it below 0; a "colour", a "url" (a picture), or the word it
    is."""
    found = _NUMBER.fullmatch(part)
    if found is None:
        colour = part in ("currentcolor", *_SYSTEM_COLOURS) or part not in ("none", *_GLOBAL) and _colour(part)
        return {part} | ({"colour"} if colour else set()) | ({"url"} if part.startswith("url(") else set())
    unit = found.group(1) or ""
    kind = "angle" if unit in ("deg", "grad", "rad", "turn") else "%" if unit == "%" else "length" if unit else "number"
    n = float(part[:len(part) - len(unit)])
    return {f"-{kind}" if n < 0 else kind} | ({"length"} if n == 0 else set()) | (
        {"weight"} if kind == "number" and 1 <= n <= 1000 else set())


def _cannot_read(source: tuple | None) -> str | None:
    """Why a value a browser draws but Taskloom cannot read is not taken, with how to write it; None for any other
    (`source`: (property, value, where), as said)."""
    if source is None or _unread(*source[:2]) != "drawn":
        return None
    return f"{UNREAD}: {_GRAMMAR[_SIDE.sub('', source[0])][1]}"


def _passed_over(prop: str, value: str, earlier: tuple | None, tag: str = "") -> str | None:
    """Why a declaration of a `tag` is not taken (`earlier`: the source of the one before it for the same element, if
    any): a browser ignores it, so the earlier stands, or none (where it draws nothing however written, said so:
    _not_there). None: it is taken, as a browser draws it, whether Taskloom can read it or not (_cascade; a table's
    only border-spacing a browser ignores: _cell_space lists it, or not when the borders collapse and it shows
    nothing)."""
    if _unread(prop, value) != "ignored" or earlier is None and (tag, prop) == ("table", "border-spacing"):
        return None
    hint = _GRAMMAR[_SIDE.sub("", prop)][1]
    return _ignored_on(tag, prop, prop) or (f"a browser ignores it: {hint}" if hint else
                                            f"a browser ignores it, and it is {NOT_A_LOOK}")


def _kept(prop: str, value: str, earlier: tuple | None) -> str | None:
    """What Not taken says of a value a browser draws but Taskloom cannot read, said after one it reads for the same
    element (`earlier`: where that one is said), where that one is written in its place (_look); None for any other."""
    if earlier is None or _unread(prop, value) != "drawn" or _unread(*earlier[:2]) is not None:
        return None
    return f"{UNREAD}, so the {earlier[0]} {earlier[1]} before it is kept: {_GRAMMAR[_SIDE.sub('', prop)][1]}"


# --- the look of the table ----------------------------------------------------------------------------------------

def look(reference: Reference, which: int = 0, scopes=SCOPES, no_columns: bool = False) -> Imported:
    """The look of the reference's table `which` as the settings of `scopes`, and everything not taken, with why.
    no_columns: what only some columns have is listed as for a page with no columns (the Table look's import). A
    value a browser draws but Taskloom cannot read, after one it reads, is as a browser draws it; where Taskloom would
    write it, the look is read again with the one before it in its place (_look)."""
    over = {}
    try:
        found = _look(reference, which, scopes, no_columns, over)
    except Refused:
        if not over:
            raise
    else:
        if not over:
            return found
    return _look(reference, which, scopes, no_columns, {}, over)


def _look(reference: Reference, which: int, scopes, no_columns: bool, over: dict, kept=()) -> Imported:
    """look, with `kept` ({what: what Not taken says of it}: _cascade) each written as the one before it, said so where
    that one is written. `over`: _cascade's, left with those Taskloom would write but cannot read."""
    table, not_taken, rules = reference.elements[which], dict(reference.not_taken), []
    for rule in _ranked([rule for css in reference.sheets for rule in _sheet(css)]):
        if rule[0] == "@":
            _at_rule(rule[1], not_taken)
        elif not rule[0]:
            not_taken.update({_what((prop, value, "")): NO_SELECTOR for prop, value, _ in rule[1]})
        else:
            rules.append(rule)
    page, elements = _probe(table)
    first, matched = elements.index(table), _matched(page, rules, reference.made_up)
    declared = _cascade(elements, rules, matched, first, not_taken, over, kept)
    root = _root_size(elements[0], declared[0])
    why = NO_COLUMNS if no_columns else None
    _held_collapse(declared[first], list(zip(elements[:first], declared[:first])))
    _quirks_reverted(declared, first, reference.quirks)
    collapsed = declared[first].get("border-collapse", ("",))[0].strip().lower() == "collapse"
    drawn = _looks_drawn(elements, declared, first, reference.quirks, collapsed, not_taken, why)
    _past(table, declared, not_taken)
    if reference.made_up:
        _unmatched(rules, matched, declared, not_taken, why)
    cells, normal, colours = _cell_looks(table, elements, drawn, not_taken, root)
    _behind(drawn[:first], cells, not_taken)
    header, body = cells["header"], cells["body"]
    fill, stripes = _fills(body, not_taken, why)
    settings = {"table": _table_settings(table, declared[first], not_taken),
                "header": _scope(header, _keys(header), not_taken, why),
                "body": {**_scope(body, [k for k in _keys(body) if k != "fill"], not_taken, why, (_ByColumn, _ByRow)),
                         "fill": fill},
                "stripes": stripes}
    space = _cell_space(reference.made_up, table, drawn[:first + 1], settings, not_taken,
                        list(zip(elements[:first], declared[:first])), root)
    for _, _, found in cells["footer"]:  # (the footer's own look: what its cells show that the body's do not)
        for key, (value, source) in found.items():
            if value != settings["body"].get(key) and not _unfilled(key, value, settings["body"].get(key)):
                not_taken.setdefault(_what(source), ONE_CELL.format(source[0]))
    settings = _joined(settings)
    for scope in [s for s in settings if s not in scopes]:
        not_taken.update({f"{_said(key, value)} of the {_SCOPE_NAMES[scope]}": f"the {_SCOPE_NAMES[scope]} is not "
                          "set here" for key, value in settings.pop(scope).items()})
    settings = {scope: found for scope, found in settings.items() if found}
    unread = {what: why for what, why in over.items() if str(not_taken.get(what, "")).startswith(UNREAD)}
    over.clear()
    over.update(unread)
    if not settings:
        raise Refused(f"Nothing imported from {reference.name}: nothing in it is a look a table here can have.",
                      not_taken)
    not_taken.update({**dict(kept), **not_taken})  # (each kept where nothing else is said of it)
    if space:  # (after the refusal: what a browser draws unasked is no look of its own)
        settings = {"table": {}, **settings}
        settings["table"]["cell_space"] = space
    return Imported(settings, _cleaned(not_taken), _in_words(settings), space == 0, normal, colours)


_BOX = {"background-color", *(f"padding-{s}" for s in SIDES),
        *(f"border-{s}-{p}" for s in SIDES for p in ("style", "width", "color"))}  # (a cell's, not taken inside it)
_HANDLED = {*_TEXT_KEYS, "font-size", "width", *(f"margin-{s}" for s in SIDES), "table:align", *_BOX}
_WRITTEN = {("border-collapse", "collapse"), ("mso-line-height-rule", "exactly")}  # (as Taskloom writes its look)
_OUTLOOK = ("-", "box-shadow", "text-shadow", "opacity", "transform", "transition", "animation", "filter", "outline",
            "cursor")  # ("-": another engine's, -webkit-…)
_ROW_BORDER = ("border", "border-width", "border-style", "border-color")
_ELSEWHERE = {  # {property: where a browser draws it, with an example}
    "margin": "the space between cells is the table's, as table { border-spacing: 4px }",
    "padding": "write it on the cells, as td { padding: 4px }",
    "width": "write it on the table, as table { width: 100% }",
    "border-collapse": "write it on the table, as table { border-collapse: collapse }",
    "border-spacing": "write it on the table, as table { border-spacing: 4px }",
    "vertical-align": "write it on the cells, as td { vertical-align: top }",
    **dict.fromkeys(_ROW_BORDER, "write it on the cells, as td { border-bottom: 1px solid #000000 }")}
_ROW_PART = ("padding", "margin", "width", "border-collapse", "border-spacing", *_ROW_BORDER)
_COLUMN_PART = ("padding", "margin", "height", "border-collapse", "border-spacing", *_ROW_BORDER, "color", "font",
                *_FONT_PARTS, "font-variant", "letter-spacing", "text-transform", "text-align", "text-indent",
                "white-space", "vertical-align", "text-decoration", "text-decoration-line")
_AROUND = ("border-collapse", "border-spacing")  # (a browser's own look of a table sets both)
_QUIRKS = (*_AROUND, "font-size", "font-weight", "font-style", "font-variant", "line-height", "text-align",
           "white-space")  # (and so does it these, in a page with no doctype)
_CELL_NOT_THERE = ("on a cell", ("margin", "border-collapse", "border-spacing"))
_NO_DOCTYPE = "around a table in a page with no doctype"
_NOT_THERE = {  # {where: (its name, the properties a browser draws nothing with there, whatever their values)}
    "td": _CELL_NOT_THERE, "th": _CELL_NOT_THERE, "table": ("on a table", ("vertical-align",)),
    "tr": ("on a row", _ROW_PART), "thead": ("on a header", _ROW_PART), "tbody": ("on a body", _ROW_PART),
    "tfoot": ("on a footer", _ROW_PART), "col": ("on a column", _COLUMN_PART),
    "colgroup": ("on a column", _COLUMN_PART), "caption": ("on a caption", ("vertical-align", *_AROUND)),
    "around": ("around a table", _AROUND), "quirks": (_NO_DOCTYPE, _QUIRKS),
    "quirks, in the body": (_NO_DOCTYPE, (*_QUIRKS, "color"))}  # (what holds the table: the body's colour reaches it)
NO_CAPTION = "a table here has no caption"
BEHIND = "a fill around the table shows only between its cells or around it, which a table here does not fill"
DRAWN_AROUND = "a browser draws it around the table, never in its cells: {}"
_DRAWN_AROUND = {**{base: _ELSEWHERE[base] for base in ("padding", "width", *_ROW_BORDER)},
                 **dict.fromkeys(("margin", "table:align"),  # (a layout table's align: it moves the table in it)
                                 "a table here has no margin; it is on the left, or centred as margin: 0 auto")}


def _looks_drawn(elements: list, declared: list, first: int, quirks: bool, collapsed: bool, not_taken: dict,
                 why: str | None) -> list[dict]:
    """Each element's declared look but what a browser draws nothing with where it is said, or a table here does not
    hold (_not_there; elements[first] is the table, those before it hold it; `quirks`: the page has no doctype;
    `collapsed`: the table's borders). What they say that is not a look a table here can have is listed (_not_looks);
    of a box around the table, what draws something (_draws_around)."""
    places, tags = [_place(e, i < first, quirks) for i, e in enumerate(elements)], [e.tag for e in elements]
    inherits = {p for p, said in declared[first].items() if said[0].strip().lower() in ("inherit", "unset")}
    there = _ignored_there(places, tags, declared, collapsed, inherits)
    held = [{p: said for p, said in found.items() if p not in _HANDLED or said[1] in there and _draws_around(
        p, said[0], found)} for found in declared[:first]]
    _not_looks(elements, held + declared[first:], not_taken, why, there)  # (what holds the table: what is inherited)
    return [{p: said for p, said in found.items() if not _not_there(_reached(place, p, inherits), p, collapsed,
                                                                    said[1][0], tag)}
            for place, tag, found in zip(places, tags, declared)]


def _draws_around(prop: str, value: str, look: dict) -> bool:
    """Whether a property of what holds the table draws anything there: a margin, padding or width does but 0 or
    auto, a border does but where its style is none or hidden (`look`: the element's); any other does."""
    base = _SIDE.sub("", prop)
    if base in ("border-style", "border-width", "border-color"):
        return look.get(f"{prop.rpartition('-')[0]}-style", ("none",))[0].strip().lower() not in ("none", "hidden")
    return base not in ("margin", "padding", "width") or value.strip().lower() != "auto" and _px(value, 16) != 0


def _place(e: Element, holds: bool, quirks: bool) -> str:
    """Where an element is, as _NOT_THERE names it: its tag; for what holds the table, "around", or in a page with no
    doctype "quirks" (the html and the body: their colour reaches the table) or "quirks, in the body"."""
    if not holds:
        return e.tag
    if not quirks:
        return "around"
    return "quirks" if e.tag in ("html", "body") else "quirks, in the body"


def _reached(place: str, prop: str, inherits) -> str:
    """Where an element's property is, as _not_there reads it (`place`: the element's, _place): in a page with no
    doctype, one the table says inherit or unset for (`inherits`) reaches it from what holds it as in a page with one
    (the table's own rule is over a browser's own look of a table there)."""
    return "around" if place.startswith("quirks") and prop in inherits else place


def _not_looks(elements: list, declared: list, not_taken: dict, why: str | None, there: dict):
    """What the table's elements say that is not a look a table here can have, and what holds it (`declared`: only
    what no setting reads, or `there` has), listed: a picture, what classic Outlook does not show, a cell's or a
    column's width (a column's), a fill, padding or border inside a cell, a text-decoration's line, style (but solid)
    or colour past the line taken, what a browser draws nothing with where it is said or a table here does not hold
    (`there`, {source: why}: _ignored_there), the rest (mso-…; the space between cells too, until _cell_space reads
    it)."""
    for e, found in zip(elements, declared):
        for prop, (value, source) in found.items():
            url = re.search(r"url\(\s*['\"]?([^'\")]*)", value)
            if source in there:  # (first: what holds the table is in no cell)
                not_taken[_what(source)] = there[source]
            elif prop == "width" and e.tag in ("td", "th", "col", "colgroup"):
                not_taken[_what(source)] = why or COLUMN.format(source[0])
            elif prop in _BOX and _in_cell(e) or prop == "text-decoration-line" and any(
                    w in (*_WORDS[prop], "double", "dotted", "dashed", "wavy") or _colour(w) is not None
                    for w in _PARTS_OF.findall(value.lower())[1:]):  # (a line here is solid: no other style)
                not_taken[_what(source)] = NOT_A_LOOK
            elif prop in _HANDLED or (prop, value.lower()) in _WRITTEN:
                continue
            elif url and re.match(r"[a-zA-Z][\w+.-]*://|//", url.group(1)):
                not_taken[_what(source)] = FETCHED
            elif url:
                cid = url.group(1).lower().startswith("cid:")
                not_taken[_what(source)] = "a picture inside the email is not a look" if cid else PICTURE
            elif prop.startswith(_OUTLOOK) or "radius" in prop or "gradient" in value:
                not_taken[_what(source)] = OUTLOOK
            else:
                not_taken[_what(source)] = _cannot_read(source) or NOT_A_LOOK


def _ignored_there(places: list, tags: list, declared: list, collapsed: bool, inherits) -> dict:
    """{source: why} of what styles only elements where a browser draws nothing with it, or a table here does not
    hold what it draws (_not_there; `places`: where each element is, _place; `tags`: their tags): what also styles an
    element where it draws and is held is not here, unless a part of it a browser draws nowhere (with no doctype, a
    font shorthand around a table, but its font; `inherits`: _reached)."""
    found, drawn = {}, {}
    for place, tag, look in zip(places, tags, declared):
        for prop, (_, source) in look.items():
            at = _reached(place, prop, inherits)
            if _not_there(at, prop, collapsed, source[0], tag):
                found.setdefault(source, {})[prop] = at, tag
            else:
                drawn.setdefault(source, set()).add(prop)
    there = {}
    for source, props in found.items():
        prop, (place, tag) = list(props.items())[-1]
        kept = drawn.get(source, set())
        if not kept:
            there[source] = _not_there(place, prop, collapsed, source[0], tag)
        elif set(props) - kept:
            there[source] = _ignored_on(place, prop, source[0], f"all but its {', '.join(sorted(kept))}") or (
                _not_there(place, prop, collapsed, source[0], tag))
    return there


def _not_there(place: str, prop: str, collapsed: bool, said: str, tag: str) -> str | None:
    """Why a property (`said`: the one written, of which it is a part) is not taken from where it is said (a cell, a
    row, a column, what holds the table…: _place; `tag`: the element's): a browser draws nothing with it there
    (_ignored_on), on what holds the table also where its tag is; or it is a margin, padding, width or border of what
    holds the table, drawn around it; or it is said on a caption, which a table here does not have; or it is a border
    of a row, a part of the table or a column, drawn when the table's borders collapse but not taken (but the header's
    top border: its row's). None for any other."""
    base = _SIDE.sub("", prop)
    if place != tag:  # (what holds the table)
        found = _ignored_on(place, prop, said) or _ignored_on(tag, prop, said)
        return found or (DRAWN_AROUND.format(_DRAWN_AROUND[base]) if base in _DRAWN_AROUND else None)
    if place == "caption" and base not in _NOT_THERE[place][1]:
        return NO_CAPTION
    if not collapsed or base not in _ROW_BORDER or base not in _NOT_THERE.get(place, ("", ()))[1]:
        return _ignored_on(place, prop, said)
    if place == "thead" and said.startswith("border-top"):
        return None  # (the header row's top border: _tops gives it to its cells)
    return f"a border {_NOT_THERE[place][0]} is not taken: {_ELSEWHERE[base]}"


def _ignored_on(place: str, prop: str, said: str, what: str = "it") -> str | None:
    """Why a property (`said`: the one written, of which it is a part) is not taken where a browser draws nothing with
    it whatever its value (a cell's margin, a row's padding, a column's colour, a table's vertical-align, the
    border-spacing of what holds a table; its font size too in a page with no doctype…: _NOT_THERE), with where to
    write it; None for any other. what: what of it a browser ignores."""
    name, props = _NOT_THERE.get(place, ("", ()))
    base = _SIDE.sub("", prop)
    if base not in props:
        return None
    hint = _GRAMMAR.get(_SIDE.sub("", said), (None, None))[1]
    where = _ELSEWHERE.get(base) or hint and f"write it on the cells, as td {{ {hint.partition(', as ')[2]} }}"
    return f"a browser ignores {what} {name}: {where}" if where else (
        f"a browser ignores {what} {name}, and it is {NOT_A_LOOK}")


def _unmatched(rules: list, matched: dict, declared: list, not_taken: dict, why: str | None):
    """A stylesheet's rules (those browsers read) for cells or rows its made-up table does not show: for cells it has
    none of (a column or a row past the 100th, a row's class above its cells, :nth-child(101)…; each selector of a
    list on its own), or by place where another rule overrides them (td:nth-child(3) beside td:last-child: on a real
    table they may be different columns); listed, unless they are already, as what some cells have: a row's (one
    naming a tr), else a column's."""
    seen = {(n, k): kind for found in matched.values() for kind, n, k in found}
    shown = {source for look in declared for _, source in look.values()}
    for n, (selector, found) in enumerate(rules):
        tags = [[re.match(r"[a-zA-Z]*", c).group().lower() for c in _COMBINATOR.split(one.strip())]
                for one in _LIST.split(selector)]
        for_cells = [t for k, t in enumerate(tags) if t[-1] in ("td", "th", "tr", "") and (n, k) not in seen]
        placed = [t for k, t in enumerate(tags) if seen.get((n, k)) in ("column", "row")]
        if not for_cells + placed or not _balanced(selector):
            continue
        row = any("tr" in t for t in for_cells + placed)
        for prop, value, _ in found:
            if (prop, value.lower()) not in _WRITTEN and (for_cells or (prop, value, selector) not in shown):
                not_taken.setdefault(_what((prop, value, selector)), ONE_CELL.format(prop) if row else
                                     why or COLUMN.format(prop))


def _past(table: Element, declared: list, not_taken: dict):
    """The own look (style, attributes, tag) of the table's rows past each part's first MAX_ROWS, which its look is
    not read from: listed as one row's or cell's, unless the elements read say the same."""
    shown = {source for found in declared for _, source in found.values()}
    later = [e for part in table.elements() for e in part.past]
    for found in _cascade(later, [], {}, 0, not_taken):
        for _, source in found.values():
            if source not in shown:
                not_taken.setdefault(_what(source), ONE_CELL.format(source[0]))


def _in_cell(e: Element) -> bool:
    """Whether an element of a table (or the table) is inside one of its cells."""
    while e.tag != "table":
        e = e.parent
        if e.tag in ("td", "th"):
            return True
    return False


def _cell_looks(table: Element, elements: list, declared: list, not_taken: dict, root) -> tuple[dict, list, set]:
    """The header's, the body's and the footer's cells: (their row, column, look) each, look {setting: (value,
    source)}. A value a table here cannot have is listed, not kept, with what its why names (_No.also); so are the
    fonts named before the one taken; a line height said normal is kept as None. And what says that a line height is
    normal: (header, body or footer; it in words) each; and the colours of the text, (header, body or footer; the
    colour, None where none is said) each. root: the page's font size (_root_size)."""
    at = {id(e): i for i, e in enumerate(elements)}
    rows = [(part, row) for part, row in _rows(table) if part.tag != "tfoot"]
    heads = [row for part, row in rows if part.tag == "thead"]
    if not heads and rows and _cells(rows[0][1]) and all(c.tag == "th" for c in _cells(rows[0][1])):
        heads = [rows[0][1]]
    cells, count, normal, colours = {"header": [], "body": [], "footer": []}, Counter(), [], set()
    no_lines, columns, tops = _no_lines(table, declared[at[id(table)]]), _columns(table, at), _tops(table, declared, at)
    placed, framed = _placed(_rows(table)), bool(_framed(table))
    for part, row in _rows(table):
        scope = ("footer" if part.tag == "tfoot" else
                 "header" if any(row is h for h in heads) else "body")
        for cell in _cells(row):
            column = placed[id(cell)]
            found = _cell_look(_line(cell, at), at[id(table)], at[id(cell)], declared, columns.get(column, ()),
                               tops.get(id(row), {}), root, framed, cell.tag == "th")
            found = {**found, **{side: none for side, none in no_lines.items() if side not in found}}
            colours.add((scope, found.get("color", (None,))[0]))
            not_taken.update(_named_before(found.get("font")))
            for key, (value, source) in list(found.items()):
                if isinstance(value, _No):
                    not_taken[_what(source)] = str(value)
                    not_taken.update(value.also)
                if key == "line_height" and _normal(source):  # (kept: listed beside a px)
                    normal.append((scope, _what(source)))
                elif value is None or isinstance(value, _No):
                    del found[key]
            cells[scope].append((count[scope], column, found))
        count[scope] += 1
    return cells, normal, colours


def _columns(table: Element, at: dict) -> dict[int, tuple[int, ...]]:
    """{column, from 0: the colgroup and the col it is in, their places in `at`}: their fill a browser draws behind
    the column's cells. A col or a colgroup with no col is `span` columns."""
    columns = []
    for group in (e for e in table.elements() if e.tag in ("colgroup", "col")):
        for col in [c for c in group.elements() if c.tag == "col"] or [group]:
            columns += [tuple(at[id(e)] for e in dict.fromkeys((group, col)))] * _span(col)
    return dict(enumerate(columns))


def _span(col: Element, attr: str = "span") -> int:
    """How many columns a col (or a colgroup with no col) is, or a cell (attr: colspan) spans: 1 to 1000 as a browser
    reads it."""
    found = re.match(r"\s*(\d+)", col.attrs.get(attr, ""))
    return min(max(int(found[1]), 1), 1000) if found else 1


def _placed(rows: list) -> dict[int, int]:
    """{id of a cell: its column, from 0}, where a browser draws it (`rows`: (part, row) each, _rows): past the columns
    the cells before it in its row span, and those cells above it in its part (header, body or footer) span down to
    its row (rowspan, 1 to 65534; 0: to the part's end)."""
    placed, below, part, y = {}, {}, None, 0
    for group, row in rows:
        if group is not part:
            below, part, y = {}, group, 0
        x = 0
        for cell in _cells(row):
            while below.get(x, -1) >= y:
                x += 1
            placed[id(cell)] = x
            down = re.match(r"\s*(\d+)", cell.attrs.get("rowspan", ""))
            last = y + (min(int(down[1]), 65534) or math.inf) - 1 if down else y
            for column in range(x, x + _span(cell, "colspan")):
                below[column] = max(below.get(column, -1), last)
            x += _span(cell, "colspan")
        y += 1
    return placed


def _tops(table: Element, declared: list, at: dict) -> dict:
    """{id of a header's first row: the header's top border}, the top border of that row's cells (but where a cell
    says its own). `declared` holds a header's top border only where a browser draws it: with the table's borders
    collapsed (_not_there)."""
    tops = {}
    for part, row in _rows(table):
        top = {prop: said for prop, said in declared[at[id(part)]].items() if prop.startswith("border-top")}
        if part.tag == "thead" and top:
            tops.setdefault(id(part), (id(row), top))
    return dict(tops.values())


def _behind(holders: list, cells: dict, not_taken: dict):
    """Lists the fill of what holds the table (`holders`: their declared looks) that none of its cells show, as their
    own fill, or the table's, hides it there: it shows only between them or around the table."""
    shown = {found["fill"][1] for scope in cells.values() for _, _, found in scope if "fill" in found}
    for found in holders:
        value, source = found.get("background-color", ("transparent", None))
        fill = _colour(value)
        if source not in shown and fill != "none":
            example = fill if isinstance(fill, str) else "#f2f2f2"
            not_taken.setdefault(_what(source), f"{BEHIND}: fill the cells, as td {{ background-color: {example} }}")


def _named_before(font: tuple | None) -> dict:
    """The fonts a cell's font-family names before the one taken (`font`: its (setting, source)), listed with why;
    none when it is not taken, or a font shorthand of a keyword every property takes (inherit…) names none."""
    if font is None or isinstance(font[0], _No):
        return {}
    prop, value, _ = _read(font[1])
    if prop == "font" and value.strip().lower() in _GLOBAL:
        return {}
    return _family(_FONT.match(value).group(4) if prop == "font" else value)[1]


def _normal(source: tuple) -> bool:
    """Whether what gives a line height says it is normal: line-height: normal, or a font shorthand with no line
    height or /normal (it sets the line height too; not one Taskloom cannot read)."""
    prop, value, _ = _read(source)
    found = _FONT.match(value) if prop == "font" and _unread(prop, value) != "drawn" else None
    said = (found.group(3) or "normal") if found else value
    return said.strip().lower() == "normal"


def _framed(table: Element) -> int | None:
    """The px a table's border attribute draws around it, as a browser reads it: the whole number it starts with
    (after spaces and a +; -0 too), else 1 (-1, abc, nothing); None where it has none."""
    if "border" not in table.attrs:
        return None
    found = re.match(r"\s*\+?(-?)(\d+)", table.attrs["border"])
    return 1 if found is None or found[1] and int(found[2]) else int(found[2])


def _no_lines(table: Element, own: dict) -> dict:
    """The sides, {setting: ("none", where it is said)}, a cell that says nothing of its borders has none on as its
    table says it has none: with border="0", or in its CSS, `own` (not beside border="1", which draws the cells')."""
    width = _framed(table)
    if width is not None:
        return {f"border_{side}": ("none", ("border", table.attrs["border"], "table")) for side in SIDES if not width}
    found = {f"border_{side}": _border(own, side, None, 16.0) for side in SIDES
             if {f"border-{side}-style", f"border-{side}-width"} & set(own)}
    return {side: border for side, border in found.items() if border[0] == "none"}


def _line(cell: Element, at: dict) -> list[int]:
    """The elements whose look a cell's text shows: what holds the table, the table, its part, the row, the cell,
    then inside the cell down to its first text."""
    line, e = [], cell
    while e is not None and id(e) in at:
        line.insert(0, at[id(e)])
        e = e.parent
    e = cell
    while not any(isinstance(c, str) for c in e.children):
        inside = [c for c in e.elements() if id(c) in at]
        if not inside:
            break
        e = next((c for c in inside if _text(c)), inside[0])
        line.append(at[id(e)])
    return line


def _cell_look(line: list[int], table: int, cell: int, declared: list, columns: tuple, top: dict, root,
               framed: bool = False, th: bool = False) -> dict:
    """A cell's look as settings, {setting: (value, source)}: its text's (_text_looks), its fill (the deepest of what
    holds the table, the table, its `columns` (colgroup, col), then down to the cell; "none" when all that say one
    say none), its padding and borders (the cell's own; its top border over `top`, its header's; `framed`: its
    table's border attribute draws its lines, _border); a value a table here cannot have as a _No, why; a value as if
    not set as None. `th`: the cell is a th. root: the page's font size (_root_size)."""
    t, k = line.index(table), line.index(cell)
    sizes, said = _font_sizes(line, declared, root)
    found = {"size": said} if said else {}
    found.update(_text_looks(line, t, k, declared, sizes, root, th))
    for i in reversed(line[:t + 1] + list(columns) + line[t + 1:k + 1]):
        value, source = declared[i].get("background-color", ("transparent", None))
        fill = _colour(value)
        if fill != "none":
            found["fill"] = (_No(NOT_A_LOOK) if fill is None else fill, source)
            break
        if source and any(_colour(part) == "none" for part in _PARTS_OF.findall(_read(source)[1])):  # (not a picture's)
            found.setdefault("fill", ("none", source))
    own = {**top, **declared[cell]}
    for side in SIDES:
        if f"padding-{side}" in own:
            value, source = own[f"padding-{side}"]
            found[f"padding_{side}"] = (_whole(_px(value, sizes[k], root=root)), source)
        if any(f"border-{side}-{p}" in own for p in ("style", "width", "color")):
            found[f"border_{side}"] = _border(own, side, found.get("color", (None,))[0], sizes[k], root, framed)
    return {key: (_checked(key, value, source), source) for key, (value, source) in found.items()}


def _text_looks(line: list[int], t: int, k: int, declared: list, sizes: list, root, th: bool) -> dict:
    """A cell's text looks, {setting: (value, source)}: each as the deepest element of its `line` saying it draws it
    (line[t]: the table, line[k]: the cell; _text_said: inherit and the like say the one above); its vertical
    alignment, below the table: a browser ignores the table's. A th (`th`) is bold as _th_bold says, and centred
    where what holds it says start (a browser's own look of a th). `sizes`: the font size of each (_font_sizes)."""
    found = {}
    for prop, key in _TEXT_KEYS.items():
        saying = []
        along = range(t + 1, k + 1) if key == "valign" else range(len(line))
        for j in (j for j in along if prop in declared[line[j]]):
            resets = bool(saying) or key == "valign" or th and j == k and key in ("bold", "align")
            said = _text_said(prop, declared[line[j]][prop], resets)
            saying += [(j, said)] if said else []
        if th and key == "bold":
            found.update(_th_bold(declared[line[k]].get(prop), [s for j, s in saying if j < k],
                                  [s for j, s in saying if j >= k]))
        elif saying:
            j, (value, source) = saying[-1]
            centred = th and key == "align" and j < k and value.strip().lower() == "start"
            found[key] = (_setting(prop, "center" if centred else value, sizes[j], root), source)
    return found


_TH_BOLD = ("font-weight", "bold", "th")  # (a browser's own look of a th)


def _th_bold(own: tuple | None, above: list, inside: list) -> dict:
    """A th's bold, {"bold": (value, source)}: a browser's own look of a th makes it bold, over the weight it would
    inherit. As the deepest of the cell and what is in it says (`inside`: (value, source) each, but inherit or
    unset); where the cell says inherit or unset (`own`: its (value, source), None where it says none), as the deepest
    of what holds it says (`above`), else not bold (a weight's first value, normal); else bold where what holds it
    says a weight, and not set where nothing does (a browser's own look is no look of the reference's)."""
    inherits = own is not None and own[0].strip().lower() in _INHERITS
    said = inside or (above if inherits else [])
    if said:
        value, source = said[-1]
        return {"bold": (_setting("font-weight", value, None, None), source)}
    if inherits:
        return {"bold": (False, own[1])}
    return {"bold": (True, _TH_BOLD)} if above else {}


FRAMED = ("the table's border attribute draws this line inset, not one of the looks a table here can have: write its "
          "style, as td { border-style: solid }")


def _border(own: dict, side: str, colour, size, root=16.0, framed: bool = False) -> tuple:
    """A cell's border on `side`, (width, style, colour) or "none", and where it is said; `size`: the cell's font size,
    `root` the page's (_font_px); `framed`: its table's border attribute draws its lines, 1 px inset in its text's
    colour, under what the cell says of them (an inset line is listed)."""
    style, width, color = (own.get(f"border-{side}-{p}", (d, None)) for p, d in (
        ("style", "inset" if framed else "none"), ("width", "1px" if framed else "medium"), ("color", "currentcolor")))
    source = style[1] or width[1] or color[1]  # (where a part not read is said, if it is not taken)
    if style[0].lower() in ("none", "hidden"):  # (no line, whatever its width or colour says: read, _over)
        return "none", source and _over(source, None)
    px = _px(_WIDTHS.get(width[0].lower(), width[0]), size, root=root)
    if px == 0:
        return "none", source
    if style[1] is None:  # (the border attribute's line)
        return _No(FRAMED), source
    current = colour if isinstance(colour, str) and not isinstance(colour, _No) else "#000000"
    shade = current if color[0].lower() == "currentcolor" else _colour(color[0])
    if isinstance(shade, _No) or shade in (None, "none"):
        return shade if isinstance(shade, _No) else _No(NOT_A_LOOK), color[1] or source
    if px is None or isinstance(px, tuple):
        return _whole(px), width[1] or source
    # (a browser draws a line above 0 px 1 px wide at least, else as wide as its whole px, the rest dropped: 2.9px is
    # 2 px; but not a float's error below a whole px, as 0.29em of 100 px is 28.999…)
    return (math.floor(max(px, 1) + 1e-6), style[0].lower(), shade), source


def _checked(key: str, value, source: tuple | None):
    """The value, or why a table here cannot have it (TS-6), or why Taskloom cannot read what `source` says."""
    unread = _cannot_read(_read(source))
    if unread:
        return _No(unread)
    if value is None or isinstance(value, _No):
        return value
    why = _LEVELS["body"][key](_as_setting(value))
    return _No(why) if why else value


def _as_setting(value):
    return dict(zip(("width", "style", "color"), value)) if isinstance(value, tuple) else value


def _keys(cells: list) -> list[str]:
    return list(dict.fromkeys(key for *_, found in cells for key in found))


def _unfilled(key: str, value, taken) -> bool:
    """Whether `value` of `key` is no fill, said by some cells where the scope's say nothing of one: the same to see."""
    return key == "fill" and value == "none" and taken is None


def _scope(cells: list, keys: list, not_taken: dict, why: str | None, unvoted: tuple = (_ByColumn,)) -> dict:
    """A scope's settings of `keys`: each the value most of its cells have (none when as many have none), a value said
    `unvoted` (by place, for some columns or rows) not counted; the others said (None too: a line height normal) are
    listed, as a column's when they are all of some columns' cells (`why`: what to say of those, if given)."""
    taken, columns = {}, {column for _, column, _ in cells}
    for key in keys:
        values = [(column, *found.get(key, (None, None))) for _, column, found in cells]
        counts = Counter(value for _, value, source in values if not isinstance(source, unvoted))
        best = max(counts, key=lambda v: (counts[v], v is None), default=None)
        if best is not None:
            taken[key] = best
        for value in dict.fromkeys(v for _, v, source in values if source is not None and v != best):
            if _unfilled(key, value, best):
                continue
            holders = [(column, source) for column, v, source in values if v == value and source is not None]
            some = {column for column, _ in holders}
            by_place = all(isinstance(source, _ByColumn) for _, source in holders)  # (a column's, however many)
            whole = (len(some) < len(columns) or by_place) and all(v == value for c, v, _ in values if c in some)
            name = holders[0][1][0]
            listed = (why or COLUMN.format(name)) if whole else ONE_CELL.format(name)
            not_taken.update({_what(source): listed for _, source in holders})
    return taken


def _fills(body: list, not_taken: dict, why: str | None) -> tuple:
    """The body's fill and the stripes' (on every other row, from the second), as most cells of those rows have. With
    one body row there are no stripes to take; with none, no body either."""
    first, second = (_scope([c for c in body if c[0] % 2 == p], ["fill"], not_taken, why).get("fill") for p in (0, 1))
    rows = {row for row, _, _ in body}
    if len(rows) < 2:
        not_taken.update({"stripes": ONE_ROW} if rows else {"body": NO_ROWS, "stripes": NO_ROWS})
        return first, {}
    if first == second:
        return first, {"fill": "none"} if first else {}
    if first not in (None, "none") and second in (None, "none"):
        not_taken[f"background {first} of the first, third, fifth… rows"] = "stripes here fill the second, fourth… rows"
        return None, {}
    return first, {"fill": second}


def _joined(settings: dict) -> dict:
    """The settings with a border most sides of a scope have written once for it, what the header and the body both
    have set once for the whole table, and no borders when every side has none."""
    table, header, body = settings["table"], settings["header"], settings["body"]
    for scope in (header, body):
        sides = [scope.get(f"border_{side}") for side in SIDES]
        common = Counter(sides).most_common(1)[0][0]
        if None not in sides and common != "none":
            scope["border"] = common
            scope.update({f"border_{side}": None for side, v in zip(SIDES, sides) if v == common})
    for key in [k for k, v in header.items() if v is not None and body.get(k) == v]:
        table[key] = header.pop(key)
        body.pop(key)
    if all(table.get(f"border_{side}") == "none" for side in SIDES):
        table.update(borders="none", **{f"border_{side}": None for side in SIDES})
    return {scope: {k: _as_setting(v) for k, v in found.items() if v is not None} for scope, found in settings.items()}


PLACED = "a table here is on the left or in the centre"
MARGIN = "a table here has no margin: it is on the left, or centred as margin: 0 auto"
ALIGN = 'a browser ignores it: write left or center, as align="center"'
UNCENTRED = ("the table's margin-left undoes it: a browser draws the table on the left, its margin-left from the edge; "
             "centre it as margin: 0 auto")
AROUND = "a border around the table alone is not taken: its cells' borders are"
PADDED = "padding around the table alone is not taken: write it on the cells, as td { padding: 4px }"


def _table_settings(table: Element, own: dict, not_taken: dict) -> dict:
    """The table's own settings: its width (the email's, or as wide as its text) and where it is: on the left by its
    align (a browser floats a table left or right whatever its margins say), or centred by auto margins on both sides
    (margin: 0 auto; align="center" gives both sides auto, which a margin said on either side undoes). Its align not
    taken is listed, and what else is around it (_around)."""
    found = {}
    if "width" in own:
        value, source = own["width"]
        width = "fit" if value.strip().lower() == "auto" else "full" if _quantity(value) == (100, "%") else None
        if width:
            found["width"] = width
        else:
            not_taken[_what(source)] = _cannot_read(source) or "a table here is as wide as its text or as the email"
    align, source = own.get("table:align", ("", None))
    align = align.strip().lower()
    margins = [own.get(f"margin-{side}", ("",))[0].strip().lower() for side in ("left", "right")]
    if align == "center":
        margins = [margin or "auto" for margin in margins]
    centred = margins == ["auto", "auto"]
    if align == "left":
        found["position"] = "left"
    elif align != "right" and centred:
        found["position"] = "center"
    if source and found.get("position") != align:  # (a centre undone by the margin-right is on the right)
        not_taken[_what(source)] = UNCENTRED if align == "center" and margins[0] != "auto" else (
            PLACED if align in ("center", "right") else ALIGN)
    for side in SIDES:
        _around(own, side, centred and side in ("left", "right"), not_taken)
    if _framed(table):
        not_taken[f"border={table.attrs['border']} on table"] = NOT_A_LOOK
    return found


def _around(own: dict, side: str, placed: bool, not_taken: dict):
    """Lists what the table's own look says on `side` that is not taken: its margin (but 0, auto past the left, or
    one that `placed` it), its padding (but 0) and its border (where one is drawn: a table here has its cells'
    borders)."""
    value, source = own.get(f"margin-{side}", ("0", None))
    margin = value.strip().lower()
    if source and not placed and _px(margin, 16) != 0 and (margin != "auto" or side == "left"):
        not_taken[_what(source)] = _cannot_read(source) or MARGIN
    value, source = own.get(f"padding-{side}", ("0", None))
    if source and _px(value, 16) != 0:
        not_taken[_what(source)] = PADDED
    if own.get(f"border-{side}-style", ("none",))[0].lower() not in ("none", "hidden"):
        not_taken.update({_what(own[f"border-{side}-{part}"][1]): AROUND for part in ("style", "width", "color")
                          if f"border-{side}-{part}" in own})


BROWSERS_SPACE = 2  # px between a table's cells when its page says nothing of them
MOST_SPACE = 20  # px (TS-21)
IGNORED_SPACE = "a browser ignores it: write one or two lengths of 0 or more, as border-spacing: 4px 6px"
UNREAD_SPACE = "Taskloom cannot read it: write it in px, as border-spacing: 4px"
_KEYWORD_SPACES = {"initial": 0.0, "revert": float(BROWSERS_SPACE)}  # (inherit and unset: _held_space)


def _spaces(value: str, size, root):
    """A border-spacing's px (`size`: the table's font size, `root` the page's, _font_px): one length, across and down,
    or two, across then down, each 0 or more; initial is the 0 px of a page that says nothing, revert a table's own
    2 px. None for any other value: one browsers pass over, or one they draw that Taskloom cannot read (calc(), 1vw…);
    a _No (_whole) for one a browser works out from a font size Taskloom cannot read."""
    keyword = _KEYWORD_SPACES.get(value.strip().lower())
    if keyword is not None:
        return [keyword]
    spaces = [_px(space, size, root=root) for space in value.split()]
    if len(spaces) not in (1, 2) or None in spaces or any(not isinstance(px, tuple) and px < 0 for px in spaces):
        return None
    unknown = [px for px in spaces if isinstance(px, tuple)]
    return _whole(unknown[0]) if unknown else spaces


def _held_collapse(own: dict, holders: list):
    """A table saying border-collapse: inherit or unset in `own`, its declared look, as a browser draws it: it takes
    (border-collapse is inherited) the collapse of what holds it (`holders`: (element, declared look) each, from the
    page down), of the nearest saying one, with where that is said; else, where none says one or a layout table holds
    it (a browser's own look of a table says separate), as if not said: separate."""
    said = own.get("border-collapse", ("",))
    if said[0].strip().lower() not in _INHERITS:
        return
    for e, look in reversed(holders):
        said = look.get("border-collapse", ("separate", None) if e.tag == "table" else said)
        if said[0].strip().lower() not in _INHERITS:
            break
    if said[1] is None or said[0].strip().lower() in _INHERITS:
        del own["border-collapse"]
    else:
        own["border-collapse"] = said


def _held_space(value: str, holders: list, not_taken: dict) -> str:
    """The border-spacing a browser gives a table saying `value`: that value, but for inherit or unset (border-spacing
    is inherited) that of what holds it (`holders`: (element, declared look) each, from the page down): of the nearest
    saying one, whose line of Not taken it then needs no more, or of a layout table, its cellspacing or BROWSERS_SPACE
    px (its cells pass it on); else initial (0 px)."""
    for e, look in reversed(holders):
        if value.strip().lower() not in ("inherit", "unset"):
            return value
        value, source = look.get("border-spacing", ("inherit", None))
        if source:
            not_taken.pop(_what(source), None)
        elif e.tag == "table":
            spacing = re.match(r"\s*(\d+)", e.attrs.get("cellspacing", ""))
            value = f"{spacing[1] if spacing else BROWSERS_SPACE}px"
    return "initial" if value.strip().lower() in ("inherit", "unset") else value


def _cell_space(made_up: bool, table: Element, line: list, settings: dict, not_taken: dict, holders: list,
                root) -> int | None:
    """Puts in `settings` the px between the table's cells that the reference says: in its border-spacing, over its
    cellspacing, or by setting its borders apart. Returns what is not put there: the px a browser draws unasked, 0 for
    cells that touch (collapsed borders, or 0 said); None: nothing, or a .css says nothing. `line`: the drawn looks
    from the page down to the table; `holders`: what holds it, with its declared look (_held_space). Listed: a
    border-spacing browsers pass over or Taskloom cannot read, a space down other than the one across, one past
    MOST_SPACE, and the lines of cells that touch and do not share them. root: the page's font size (_root_size)."""
    own, size = line[-1], _font_sizes(range(len(line)), line, root)[0][-1]
    borders, borders_source = own.get("border-collapse", ("", None))
    spacing, spacing_source = own.get("border-spacing", ("", None))
    spacing = _held_space(spacing, holders, not_taken)
    borders, spaces = borders.lower(), _spaces(spacing, size, root)
    in_css = isinstance(spaces, list)
    if spacing_source and not in_css:  # (taken off below if the borders collapse: then none counts)
        drawn = _unread("border-spacing", spacing) == "drawn"
        not_taken[_what(spacing_source)] = str(spaces or (UNREAD_SPACE if drawn else IGNORED_SPACE))
        not_taken.update(getattr(spaces, "also", ()))
    for source, read in ((borders_source, borders == "separate"), (spacing_source, in_css or borders == "collapse")):
        if source and read:
            not_taken.pop(_what(source), None)
    attribute = re.match(r"\s*(\d+)", table.attrs.get("cellspacing", ""))
    said = in_css or attribute is not None or borders == "separate"
    if borders == "collapse":
        return 0
    if made_up and not said:
        return None
    if in_css:
        across, down, what = _half_up(spaces[0]), _half_up(spaces[-1]), _what(spacing_source)
    else:
        across = down = int(attribute[1]) if attribute else BROWSERS_SPACE
        what = f"cellspacing={table.attrs.get('cellspacing')} on table"
    why = [f"one space between cells here: the {across} px across, not the {down} px down"] if across != down else []
    why += [f"at most {MOST_SPACE} px between cells here: {MOST_SPACE} px taken"] if across > MOST_SPACE else []
    if _doubled(settings, across, down):
        why.append("a browser draws the lines of cells that touch doubled; cells here share one line")
    if why:
        not_taken[what] = "; ".join(why)
    px = min(across, MOST_SPACE)
    if said and px:
        settings["table"]["cell_space"] = px
        return None
    return px


def _doubled(settings: dict, across: int, down: int) -> bool:
    """Whether two cells of the header or the body that touch, side by side or one under the other, both have a line
    there."""
    def line(scope: str, side: str) -> bool:
        found = settings[scope].get(f"border_{side}") or "none"
        return found != "none" and found[0] > 0

    sides = [(scope, "right", scope, "left") for scope in ("header", "body")] if across == 0 else []
    sides += [(scope, "bottom", "body", "top") for scope in ("header", "body")] if down == 0 else []
    return any(line(one, side) and line(other, facing) for one, side, other, facing in sides)


def _what(source: tuple) -> str:
    prop, value, where = source
    return f"{prop} {value}" + (f" on {where}" if where else "")


def _cleaned(not_taken: dict) -> dict:
    """{what: why}, each on one line, with no " – " nor "•" (the editor writes "• what – why")."""
    def clean(text: str) -> str:
        return " ".join(text.replace(" – ", " - ").replace("•", "*").split())[:160]
    return {clean(what): clean(why) for what, why in not_taken.items()}


_SCOPE_NAMES = {"table": "whole table", "header": "header row", "body": "body", "stripes": "stripes"}
BROWSERS_PADDING = 1  # px in a table's cells when its page says nothing of it
_BENEATH = "where the reference has none to take, this table has the {} of {} (change {} in {}, or each side in More…)"
_NORMAL = ("a line height here is in px: this table has that of the Table look in Settings (change it in Line height, "
           "in More…)")


def _readable(settings: dict, colours: set):
    """Black text, as a browser draws it, for the header row or the body in `settings` when the reference says what
    fill it has, or its stripes have, none too, and gives its text no colour (`colours`): that of the Table look in
    Settings or of Taskloom's own look is for the fill there."""
    for scope, over in (("header", {}), ("body", settings["stripes"])):
        said = {**settings["table"], **settings[scope]}
        if (scope, None) in colours and "color" not in said and "fill" in {**said, **over}:
            settings[scope]["color"] = "#000000"


def _beneath(settings: dict, look: dict) -> dict:
    """{what: why} for Not taken: the lines, and a padding over a browser's, that a table with the imported `settings`
    has on a side they do not set, so from the Table look in Settings `look` or from Taskloom's own look."""
    lines = padded = False
    for scope in ("header", "body"):
        layers = [found.get(part, {}) for found in (TABLE_LOOK, look, settings) for part in ("table", scope)]
        whole = {key: value for layer in layers for key, value in layer.items()}
        css = _css(layers, _drawn({**whole, "cell_space": 0}, True, True, True, True))
        taken = {**layers[-2], **layers[-1]}
        lines |= any(not css[f"border-{side}"].startswith(("none", "0px")) for side in SIDES
                     if "border" not in taken and f"border_{side}" not in taken)
        padded |= any(whole[f"padding_{side}"] > BROWSERS_PADDING for side in SIDES if f"padding_{side}" not in taken)

    def whose(prop: str) -> str:
        there = any(key.startswith(prop) for found in look.values() for key in found)
        return "the Table look in Settings" if there else "Taskloom's own look"

    said = {"borders": _BENEATH.format("lines", whose("border"), "them", "Borders")} if lines else {}
    return said | ({"padding": _BENEATH.format("padding", whose("padding"), "it", "Padding")} if padded else {})


def _said(key: str, value) -> str:
    """A setting in words: "bold", "padding top 8 px", "border 1 px solid #000000", "space between cells 4 px"."""
    name = "space between cells" if key == "cell_space" else key.replace("_", " ")  # (as Table settings says it)
    if isinstance(value, bool):
        return name if value else f"not {name}"
    if isinstance(value, dict):
        return f"{name} {value['width']} px {value['style']} {value['color']}"
    return f"{name} {value} px" if isinstance(value, (int, float)) else f"{name} {value}"


def _in_words(settings: dict) -> str:
    return "Taken: " + " · ".join(f"{_SCOPE_NAMES[scope]}: " + ", ".join(_said(k, v) for k, v in found.items())
                                  for scope, found in settings.items()) + "."
