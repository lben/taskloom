"""Report pieces that survive Outlook: inline-styled tables, a table-based email layout, PNG charts.

Desktop Outlook renders HTML with Word's engine: no flexbox/grid, no SVG, no data: images,
little CSS outside style="" attributes. So everything here is tables + inline styles, and
images travel as inline (cid:) attachments.
"""

from __future__ import annotations

import datetime as dt
import decimal
import html
import re
import string
from dataclasses import dataclass, field
from pathlib import Path

import css_inline
import polars as pl

FONT = "Arial, Helvetica, sans-serif"
INK, MUTED, LINE, HEADER_BG, STRIPE = "#1c2530", "#5f6d7c", "#d5dce4", "#2c5d8f", "#f3f6f9"
MAX_IMAGE_WIDTH = 640  # px; Outlook ignores CSS widths on images, so the width attribute is set

# Categorical colors in fixed order (a palette validated for color-vision deficiencies).
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
SURFACE, TEXT, TEXT_2, GRID = "#ffffff", "#0b0b0b", "#52514e", "#e6e4df"


@dataclass
class Html:
    """HTML for an email body, plus the images it shows: {content id: PNG path}."""

    html: str
    images: dict = field(default_factory=dict)

    def __str__(self):
        return self.html

    def __repr__(self):
        return f"Html({len(self.html):,} characters, {len(self.images)} image(s))"


def _cell(value) -> tuple[str, str]:
    """(text, alignment) for a table cell."""
    if value is None:
        return "", "left"
    if isinstance(value, bool):
        return ("yes" if value else "no"), "left"
    if isinstance(value, int):
        return f"{value:,}", "right"
    if isinstance(value, (float, decimal.Decimal)):
        return f"{value:,.2f}", "right"
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M"), "left"
    if isinstance(value, dt.date):
        return value.isoformat(), "left"
    return str(value), "left"


def html_table(df: pl.DataFrame, max_rows: int = 500, total_rows: int | None = None, look: dict | None = None) -> str:
    """An HTML table (header row, striped rows, numbers right-aligned). Its look is TABLE_CSS, which email_document
    moves into its style attributes after the body's own rules. A Table look in Settings (`look`: {scope: its
    settings}, blocks.stylizer.table_look) changes only what it sets: each cell gets inline what the look sets there,
    as a Table Stylizer writes it (no fill: the rows' white)."""
    total = df.height if total_rows is None else total_rows
    look, frame = look or {}, df.head(max_rows)
    whole = look.get("table", {})
    stripes = {**TABLE_LOOK["stripes"], **look.get("stripes", {})}
    table, last = {**TABLE_LOOK["table"], **whole}, (frame.height, len(df.columns) - 1)

    def cell(tag: str, text: str, align: str, part: str, r: int, c: int) -> str:
        striped = part == "body" and r % 2 == 0
        own = {**whole, **look.get(part, {})}
        keys = set(own) | ({"fill"} if striped and "fill" in look.get("stripes", {}) else set())
        css = {}
        if keys:
            layers = [TABLE_LOOK["table"], TABLE_LOOK[part], whole, look.get(part, {})]
            layers += [stripes] if striped and stripes["fill"] != "none" else []
            css = _css(layers, _drawn(table, r == 0, r == last[0], c == 0, c == last[1]))
            css.setdefault("background-color", "#ffffff")  # (no fill: the rows' white)
        wanted = {name for key in keys for name in _WRITES.get(key, ())}
        css = {k: v for k, v in css.items() if k in wanted}
        attrs = f' align="{css.get("text-align", align)}"'
        if tag == "th":
            attrs += f' bgcolor="{css.get("background-color", HEADER_BG)}"'
        if css:
            attrs += f' style="{";".join(f"{k}:{v}" for k, v in css.items())}"'
        return f'<{tag}{attrs}>{html.escape(_cased(text, own.get("case")))}</{tag}>'

    head = "".join(cell("th", name, "left", "header", 0, c) for c, name in enumerate(df.columns))
    rows = []
    for r, row in enumerate(frame.iter_rows(), 1):
        bg = stripes["fill"].lower() if r % 2 == 0 and stripes["fill"] != "none" else "#ffffff"
        cells = "".join(cell("td", *_cell(value), "body", r, c) for c, value in enumerate(row))
        rows.append(f'<tr bgcolor="{bg}">{cells}</tr>')
    note = ""
    if total > min(max_rows, df.height):
        note = (f'<p style="font-family:{FONT};font-size:12px;color:{MUTED};margin:6px 0 0;">'
                f"Showing {min(max_rows, df.height):,} of {total:,} rows.</p>")
    return f'{_table_tag(table, marked=True)}<tr>{head}</tr>{"".join(rows)}</table>{note}'


# The built-in look of the tables html_table writes; a cell's alignment and a row's stripe follow the attributes it
# gives them. email_document applies it last, when the body's own rules are in the style attributes already, so a
# rule of the body's own wins over it, property by property.
TABLE_CSS = (
    f"[data-taskloom-table]{{border-collapse:collapse;font-family:{FONT};font-size:13px;color:{INK}}}"
    f"[data-taskloom-table] th{{border:1px solid {LINE};padding:6px 10px;background:{HEADER_BG};color:#ffffff;"
    "font-weight:bold;text-align:left;white-space:nowrap}"
    f"[data-taskloom-table] td{{border:1px solid {LINE};padding:5px 10px;text-align:left}}"
    "[data-taskloom-table] td[align=right]{text-align:right}"
    f'[data-taskloom-table] tr[bgcolor="#ffffff"]{{background:#ffffff}}'
    f'[data-taskloom-table] tr[bgcolor="{STRIPE}"]{{background:{STRIPE}}}')

# The look of what a template writes, in Outlook too: table cells get the font as well, because Outlook resets fonts in
# nested tables. It comes first, so the body's own <style> rules and style attributes win.
BASE_CSS = (f"p{{margin:0 0 10px}}p,h2,li,td,th{{font-family:{FONT}}}"
            f"h2{{font-size:18px;font-weight:bold;color:{INK};margin:0 0 10px}}"
            "ul,ol{margin:0 0 10px 24px;padding:0}li{margin:0 0 4px}li:last-child{margin-bottom:10px}")
BASE_STYLE = f"font-family:{FONT};font-size:14px;line-height:1.45;color:{INK};"  # its words' own, around it


# --- the Table Stylizer's table: every cell styled inline, from a fixed list of properties --------------------------

# Taskloom's own table look, the bottom layer of a Table Stylizer's: every setting a flow file makes, at any scope, is
# over it (so a padding set for the whole table pads the header too). The stripes are their own layer, over the body.
TABLE_LOOK = {
    "table": {"font": "Arial", "size": 13, "letter_spacing": 0, "color": INK, "fill": "none", "bold": False,
              "italic": False, "line": "none", "case": "as_typed", "align": "left", "valign": "middle",
              "padding_top": 5, "padding_bottom": 5, "padding_left": 10, "padding_right": 10, "borders": "grid",
              "border": {"width": 1, "style": "solid", "color": LINE}, "cell_space": 0, "width": "fit",
              "position": "left"},
    "header": {"fill": HEADER_BG, "color": "#ffffff", "bold": True, "padding_top": 6, "padding_bottom": 6},
    "body": {},
    "stripes": {"fill": STRIPE},
    "totals": {"bold": True},  # (and a line above them: styled_table)
}
# Fonts that come with Windows and Mac, each written with fallbacks ending in a generic family; a typed name is
# written first, before Arial's.
FONTS = {"Arial": FONT, "Verdana": "Verdana, Geneva, sans-serif", "Tahoma": "Tahoma, Geneva, sans-serif",
         "Trebuchet MS": "'Trebuchet MS', Helvetica, sans-serif", "Georgia": "Georgia, 'Times New Roman', serif",
         "Times New Roman": "'Times New Roman', Times, serif", "Courier New": "'Courier New', Courier, monospace"}
SIDES = ("top", "right", "bottom", "left")
LINES = {"none": "none", "underline": "underline", "strikethrough": "line-through"}
# The CSS properties a look setting writes (case, cell_space, width and position: none; html_table does them).
_WRITES = {"fill": ("background-color",), "color": ("color",), "font": ("font-family",), "size": ("font-size",),
           "bold": ("font-weight",), "italic": ("font-style",), "line": ("text-decoration",),
           "letter_spacing": ("letter-spacing",), "line_height": ("line-height", "mso-line-height-rule"),
           "align": ("text-align",), "valign": ("vertical-align",),
           **{f"padding_{side}": (f"padding-{side}",) for side in SIDES},
           **{f"border_{side}": (f"border-{side}",) for side in SIDES},
           **dict.fromkeys(("border", "borders"), tuple(f"border-{side}" for side in SIDES))}
NBSP = "\xa0"
MARKS = {"1,234.56": str.maketrans({}), "1.234,56": str.maketrans(",.", ".,"),
         "1 234,56": str.maketrans(",.", NBSP + ",")}
RED_NEGATIVE = "#c00000"
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _hour(t) -> int:
    return getattr(t, "hour", 0)


# The codes of a custom date format: English names from these tables, not the system's (strftime's differ).
DATE_CODES = {
    "Y": lambda t: f"{t.year:04d}", "y": lambda t: f"{t.year % 100:02d}", "m": lambda t: f"{t.month:02d}",
    "d": lambda t: f"{t.day:02d}", "H": lambda t: f"{_hour(t):02d}", "I": lambda t: f"{(_hour(t) - 1) % 12 + 1:02d}",
    "M": lambda t: f"{getattr(t, 'minute', 0):02d}", "S": lambda t: f"{getattr(t, 'second', 0):02d}",
    "p": lambda t: "AM" if _hour(t) < 12 else "PM", "B": lambda t: _MONTHS[t.month - 1],
    "b": lambda t: _MONTHS[t.month - 1][:3], "A": lambda t: _DAYS[t.weekday()], "a": lambda t: _DAYS[t.weekday()][:3],
    "j": lambda t: f"{t.timetuple().tm_yday:03d}", "%": lambda t: "%"}


def _dated(codes: str, t) -> str:
    """A date or a time written by the codes of DATE_CODES (Validate allows no other)."""
    return re.sub("%(.)", lambda m: DATE_CODES[m.group(1)](t), codes)


# The date formats offered, named by how each writes 8 December 2026 (a day with no leading zero has no code).
DATE_FORMATS = {
    "2026-12-08": lambda t: _dated("%Y-%m-%d", t), "08/12/2026": lambda t: _dated("%d/%m/%Y", t),
    "12/08/2026": lambda t: _dated("%m/%d/%Y", t), "8 Dec 2026": lambda t: f"{t.day} {_dated('%b %Y', t)}",
    "Dec 8, 2026": lambda t: f"{_dated('%b', t)} {t.day}, {_dated('%Y', t)}"}
# A custom number format's field spec, as Python's format() reads it (Validate allows the types f F e E g G % d).
NUMBER_SPEC = re.compile(
    r"(?:.?[<>=^])?[-+ ]?z?(?P<alternate>#?)0?(?P<width>\d*)[,_]?(?:\.(?P<precision>\d+))?(?P<type>.?)")
PERCENT = NBSP + "%"  # after a percent's number (TS-13 writes 95.5 %)


def _field(text: str) -> str:
    """The spec of a custom format's one {:spec} field (Validate allows one, with no name)."""
    return next(spec for _, name, spec, _ in string.Formatter().parse(text) if name is not None)


def _one_field(text: str, written: str) -> str:
    """A custom format's text with its one field written."""
    return "".join(literal + (written if name is not None else "")
                   for literal, name, _, _ in string.Formatter().parse(text))


def _figure(d: decimal.Decimal, places: int) -> decimal.Decimal:
    """d at `places` decimals, rounded or cut as the context rounds."""
    return decimal.Decimal(format(d, f".{places}f"))


def _fixed(d: decimal.Decimal, number: dict, decimals: int) -> str:
    """A number with its decimals, thousands separators and marks, rounded as the context rounds."""
    text = format(d, f"{',' if number.get('thousands', True) else ''}.{decimals}f")
    return text.translate(MARKS[number.get("marks", "1,234.56")])


def _custom_number(d: decimal.Decimal, spec: str) -> tuple[str, decimal.Decimal]:
    """A custom field's text of a number, as Python writes it, and the number it shows (its figure alone: no width,
    sign or separators), rounded or cut as written to the digits the field shows. f, e, g or % with no precision has
    Python's 6 (Decimal's shows every digit the number has). f and % are written by Decimal, every digit as written;
    e, g and none by Python's float of the figure, which keeps its at most 11 digits (Decimal writes 1.00e+2, 100.0
    for g and 1E+20 for none); none with no precision rounds nothing, and writes a whole number as Python an int."""
    found = NUMBER_SPEC.fullmatch(spec)
    kind, precision = found["type"], found["precision"]
    if not precision and kind in (*"fFeEgG", "%"):
        spec, precision = spec[:found.start("type")] + ".6" + kind, "6"
    if kind == "d":  # (Decimal has no d: a whole number, rounded first)
        whole = _figure(d, 0)
        return format(int(whole), spec), whole
    if kind in ("f", "F", "%"):
        figure = decimal.Decimal(format(d, f".{precision}{kind}").rstrip("%"))
        return format(d, spec), figure / 100 if kind == "%" else figure
    if precision is None and d.as_tuple().exponent == 0:  # (an int's Decimal, no exponent: # adds an int nothing)
        return format(d, spec[:found.start("alternate")] + spec[found.end("alternate"):]), d
    if precision is None:  # (a float's Decimal, from its repr, has an exponent)
        return format(float(d), spec), d
    digits = max(int(precision) + (kind in ("e", "E")), 1)  # (significant ones: g and none take 0 as 1, as Python)
    figure = decimal.Decimal(format(d, f".{digits - 1}e"))
    return format(float(figure), spec), figure


def _currency(d: decimal.Decimal, number: dict) -> str:
    text = _fixed(abs(d), number, number.get("decimals", 2))
    symbol = number.get("symbol", "$")
    text = symbol + text if number.get("symbol_at", "before") == "before" else text + NBSP + symbol
    if d < 0:
        text = f"({text})" if number.get("negatives") == "brackets" else "-" + text
    return text


def _number(value, number: dict) -> tuple[str, decimal.Decimal]:
    """A number's text by its column's number format, and the number that text shows, in the data's units (95.5 %
    shows 0.955): rounded half away from zero on the number as written (as Excel), or cut."""
    d = value if isinstance(value, decimal.Decimal) else decimal.Decimal(repr(value))
    form = number.get("format")
    if form in ("general", "text") or not d.is_finite():
        return str(value), d
    rounding = decimal.ROUND_DOWN if number.get("rounding") == "cut" else decimal.ROUND_HALF_UP
    with decimal.localcontext(rounding=rounding):
        if form == "custom":
            custom = number.get("custom", "{:,.2f}")
            text, shown = _custom_number(d, _field(custom))
            return _one_field(custom, text), shown
        places = 0 if isinstance(value, int) and form is None else number.get("decimals", 2)
        if form == "percent":
            fraction = number.get("percent", "fraction") == "fraction"
            hundred = _figure(d * 100 if fraction else d, places)
            return _fixed(hundred, number, places) + PERCENT, hundred / 100 if fraction else hundred
        shown = _figure(d, places)
        return (_currency(shown, number) if form == "currency" else _fixed(shown, number, places)), shown


def cell_text(value, column: dict) -> str:
    """The text a Table Stylizer's cell shows of a value, by its column's number or date format (unset: whole numbers
    with thousands separators, other numbers with 2 decimals, dates 2026-12-08, times with HH:MM, yes and no)."""
    number = column.get("number", {})
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float, decimal.Decimal)):
        return _number(value, number)[0]
    if isinstance(value, dt.date):
        if number.get("format") != "date":
            return value.strftime("%Y-%m-%d %H:%M") if isinstance(value, dt.datetime) else value.isoformat()
        if number.get("date") == "custom":
            custom = number.get("date_custom", "{:%d %b %Y, %H:%M}")
            return _one_field(custom, _dated(_field(custom), value))
        timed = number.get("time") and isinstance(value, dt.datetime)
        return DATE_FORMATS[number.get("date", "2026-12-08")](value) + (_dated(" %H:%M", value) if timed else "")
    return str(value)


def shown_number(value, column: dict) -> decimal.Decimal:
    """The number a Table Stylizer's cell shows of a number (int, float or Decimal), as its column's format rounds or
    cuts it, in the data's units (95.5 % shows 0.955): the number the rules test (TS-3, TS-13)."""
    return _number(value, column.get("number", {}))[1]


def _negative(value, column: dict) -> bool:
    """Whether the cell shows a number below zero (-0.004 at 2 decimals shows 0.00: not below zero)."""
    return isinstance(value, (int, float, decimal.Decimal)) and not isinstance(value, bool) and value == value \
        and shown_number(value, column) < 0


def _cased(text: str, case: str | None) -> str:
    """text in a look's case: UPPERCASE, lowercase, Capitalize Each Word, or as typed."""
    if case in ("upper", "lower"):
        return getattr(text, case)()
    if case == "capitalize":
        return re.sub(r"\S+", lambda m: m.group().capitalize(), text)
    return text


def _content(text: str, look: dict) -> str:
    """A cell's text in its case, kept on one line or wrapped at its line breaks, escaped."""
    text = _cased(text, look.get("case"))
    if look.get("wrap") == "one_line":
        text = NBSP.join(text.splitlines()).replace(" ", NBSP)
    return html.escape(text).replace("\r\n", "\n").replace("\n", "<br>").replace(NBSP, "&nbsp;")


def _border_css(border) -> str:
    return "none" if border == "none" else f"{border['width']}px {border['style']} {border['color'].lower()}"


def _style(layers: list[dict], drawn: tuple) -> str:
    """A cell's style attribute: its _css."""
    return ";".join(f"{k}:{v}" for k, v in _css(layers, drawn).items())


def _css(layers: list[dict], drawn: tuple) -> dict:
    """A cell's CSS, {property: value}: its layers merged, the weakest first; `drawn`: the sides the borders pattern
    draws, which a layer's border sets (a layer's border_<side> sets that side, drawn or not)."""
    look, sides = {}, dict.fromkeys(SIDES, "none")
    for layer in layers:
        look.update(layer)
        if "border" in layer:
            sides.update(dict.fromkeys(drawn, _border_css(layer["border"])))
        sides.update({side: _border_css(layer[f"border_{side}"]) for side in SIDES if f"border_{side}" in layer})
    css = {"background-color": look["fill"].lower()} if look["fill"] != "none" else {}
    css.update({"color": look["color"].lower(), "font-family": FONTS.get(look["font"]) or f"'{look['font']}', {FONT}",
                "font-size": f"{look['size']}px", "font-weight": "bold" if look["bold"] else "normal",
                "font-style": "italic" if look["italic"] else "normal", "text-decoration": LINES[look["line"]],
                "letter-spacing": f"{abs(look['letter_spacing']):g}px"})  # (abs: -0.0 is written 0px)
    if "line_height" in look:
        css.update({"line-height": f"{look['line_height']}px", "mso-line-height-rule": "exactly"})
    css.update({"text-align": look["align"], "vertical-align": look["valign"]})
    css.update({f"padding-{side}": f"{look[f'padding_{side}']}px" for side in SIDES})
    css.update({f"border-{side}": sides[side] for side in SIDES})
    return css


def _drawn(table: dict, top: bool, bottom: bool, left: bool, right: bool) -> tuple:
    """The sides of a cell the whole `table`'s borders pattern draws, by the table's edges the cell is on. Cells apart
    share no line: one between rows is the cell's above it, and the one around the table is the table's (_table_tag)."""
    pattern, apart = table["borders"], table["cell_space"] > 0
    if pattern == "grid":
        return SIDES
    if pattern == "rows":
        return ("bottom",) if apart and not top else ("top", "bottom")
    if pattern == "outside" and not apart:
        return tuple(side for side, edge in zip(SIDES, (top, right, bottom, left)) if edge)
    return ()


def _table_tag(table: dict, marked: bool = False) -> str:
    """The <table> tag of the whole `table`'s look: its cells sharing their borders or cell_space px apart, which
    classic Outlook reads in cellspacing and other readers in the style; `marked`: with the mark TABLE_CSS styles."""
    px = table["cell_space"]
    style = f"border-collapse:separate;border-spacing:{px}px" if px else "" if marked else "border-collapse:collapse"
    if px and table["borders"] == "outside":
        style += f";border:{_border_css(table['border'])}"
    return (f'<table cellpadding="0" cellspacing="{px}" border="0"' + (" data-taskloom-table" if marked else "")
            + (f' style="{style}"' if style else "") + (' width="100%"' if table["width"] == "full" else "")
            + (' align="center"' if table["position"] == "center" else "") + ">")


def styled_table(frame: pl.DataFrame, settings: dict, marks: dict, total_rows: int, totals: list = (),
                 look: dict | None = None) -> str:
    """A Table Stylizer's table of every column of `frame`, in its order, as `settings` (the block's: table, header,
    body, stripes, totals, columns, empty_text) style it over the Table look in Settings (`look`: {scope: its
    settings}, blocks.stylizer.table_look) over Taskloom's own look, each cell's style written inline; `marks`
    ({(row, column): what a rule changes}) over the rest; under the body, the totals rows, `totals` their cells'
    texts. An empty table shows empty_text across its columns (None: only its header row). The note says how many rows
    there are when `total_rows` is more than the rows shown."""
    look = look or {}
    table = {**TABLE_LOOK["table"], **look.get("table", {}), **settings["table"]}
    stripes = {**TABLE_LOOK["stripes"], **look.get("stripes", {}), **settings["stripes"]}
    names, rows = frame.columns, frame.height or int(settings["empty_text"] is not None)
    columns = [settings["columns"].get(name, {}) for name in names]

    def under(part: str, c: int | None) -> list[dict]:
        """Taskloom's own look (numbers right), then the whole table's and the part's: the Table look's, then the
        settings'."""
        typed = [{"align": "right"}] if c is not None and frame.schema[names[c]].is_numeric() else []
        return [TABLE_LOOK["table"], *typed, TABLE_LOOK[part], look.get("table", {}), look.get(part, {}),
                settings["table"], settings[part]]

    def drawn(r: int, c: int, last: int) -> tuple:
        return _drawn(table, r == 0, r == rows + len(totals), c == 0, c == last)

    head = []
    for c, (name, column) in enumerate(zip(names, columns)):
        layers = [*under("header", c), _header_part(column)]
        head.append(_styled_cell("th", column.get("header", name), layers,
                                 _style(layers, drawn(0, c, len(names) - 1)), column))
    if frame.height:
        layers = {(c, striped): [*under("body", c), *([stripes] if striped and stripes["fill"] != "none" else []),
                                 columns[c]] for c in range(len(names)) for striped in (False, True)}
        body = _body_rows(frame, columns, layers, marks, lambda r, c: drawn(r, c, len(names) - 1))
    elif rows:  # one cell across the columns
        layers = under("body", None)
        empty = _styled_cell("td", settings["empty_text"], layers, _style(layers, drawn(1, 0, 0)), {})
        body = [f'<tr>{empty.replace("<td ", f'<td colspan="{len(names)}" ', 1)}</tr>']
    else:
        body = []
    body += _totals_rows(totals, [[*under("totals", c), _header_part(columns[c])] for c in range(len(names))],
                         columns, settings["totals"].get("line_above", True) and table["border"],
                         lambda k, c: drawn(rows + 1 + k, c, len(names) - 1))
    note = ""
    if total_rows > frame.height:
        covered = f"; totals cover all {total_rows:,}" if totals else ""
        note = (f'<p style="font-family:{FONT};font-size:12px;color:{MUTED};margin:6px 0 0;">'
                f"Showing {frame.height:,} of {total_rows:,} rows{covered}.</p>")
    return f'{_table_tag(table)}<tr>{"".join(head)}</tr>{"".join(body)}</table>{note}'


def _totals_rows(totals: list, layers: list, columns: list[dict], border, drawn) -> list[str]:
    """The totals rows, each cell styled by its column's `layers` (no stripes, red negatives nor rules); above the
    first, when `border` (the table's) is given, a line twice its width (at most 8 px), drawn whatever the borders."""
    above = [{"border_top": {**border, "width": min(8, 2 * max(1, border["width"]))}}] if border else []
    rows = []
    for k, texts in enumerate(totals):
        looks = [layers[c] + (above if k == 0 else []) for c in range(len(texts))]
        rows.append("<tr>" + "".join(_styled_cell("td", text, look, _style(look, drawn(k, c)), columns[c])
                                     for c, (text, look) in enumerate(zip(texts, looks))) + "</tr>")
    return rows


def _header_part(column: dict) -> dict:
    """What a column's settings give its header cell: all but fill, text colour and bold, the header row's."""
    return {k: v for k, v in column.items() if k not in ("fill", "color", "bold")}


def _body_rows(frame: pl.DataFrame, columns: list[dict], layers: dict, marks: dict, drawn) -> list[str]:
    """The body's rows; a cell's style is worked out once for the cells that share their layers and sides."""
    styles, rows = {}, []
    for r, row in enumerate(frame.iter_rows(), 1):
        cells = []
        for c, value in enumerate(row):
            column, sides, under = columns[c], drawn(r, c), layers[c, r % 2 == 0]
            red = column.get("number", {}).get("negatives_red") and _negative(value, column)
            extra = [{"color": RED_NEGATIVE}] if red else []
            if (r - 1, frame.columns[c]) in marks:
                extra.append(marks[r - 1, frame.columns[c]])
            key = (c, r % 2 == 0, sides)
            if not extra and key not in styles:
                styles[key] = _style(under, sides)
            style = _style(under + extra, sides) if extra else styles[key]
            cells.append(_styled_cell("td", cell_text(value, column), under + extra, style, column))
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return rows


def _styled_cell(tag: str, text: str, layers: list[dict], style: str, column: dict) -> str:
    """A cell: `style` its style attribute (_style of `layers`), the text as its merged layers show it. One kept on one
    line says so in nowrap, which classic Outlook reads (not white-space); its spaces alone would let a narrow column
    break it at a hyphen."""
    look = {}
    for layer in layers:
        look.update(layer)
    width = f' width="{column["width"]}"' if "width" in column else ""
    nowrap = ' nowrap="nowrap"' if look.get("wrap") == "one_line" else ""
    return f'<{tag} style="{style}"{width}{nowrap}>{_content(text, look)}</{tag}>'


def email_document(body: str) -> str:
    """Wrap body HTML in a table-based layout and move all CSS into style attributes: the body's own rules, then the
    built-in look of tables where those rules left it."""
    if "<html" not in body.lower():
        own = 'data-css-inline="ignore"'  # the layout is the email's own: css_inline gives such an element no rule
        body = (
            '<!DOCTYPE html><html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><style>{BASE_CSS}</style></head>'
            f'<body style="margin:0;padding:0;background:#ffffff;">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" '
            f'{own}><tbody {own}><tr {own}><td align="left" style="padding:16px;{BASE_STYLE}" {own}>{body}</td></tr>'
            '</tbody></table></body></html>')
    options = {"keep_style_tags": False, "load_remote_stylesheets": False}
    return css_inline.inline(css_inline.inline(body, **options), extra_css=TABLE_CSS, **options)


def image_tag(cid: str, path: Path, width: int | None = None) -> str:
    """<img> for an inline attachment, with an explicit width (Outlook honours only the attribute)."""
    from PIL import Image  # installed with matplotlib

    with Image.open(path) as im:
        natural_w, natural_h = im.size
    dpi_scale = 2  # charts are rendered at twice their display size for sharpness
    shown = min(width or natural_w // dpi_scale, MAX_IMAGE_WIDTH)
    height = round(natural_h * shown / natural_w)
    return (f'<img src="cid:{cid}" width="{shown}" height="{height}" alt="" '
            f'style="display:block;border:0;width:{shown}px;height:{height}px;">')


CHART_KINDS = ["bar", "barh", "line", "area", "scatter", "pie", "hist"]


def _values(column: pl.Series):
    """A value column for matplotlib: numbers (DECIMAL too) as floats, an empty value as NaN (nothing drawn)."""
    return column.cast(pl.Float64).to_numpy() if column.dtype.is_numeric() else column.to_list()


def render_chart(df: pl.DataFrame, path: Path, kind: str, x: str | None, y: list[str], title: str = "",
                 width: int = 640, height: int = 360, x_label: str = "", y_label: str = "") -> Path:
    """Draw a chart to a PNG at 2x pixel density. One y axis; colors follow series order. The axes are labelled
    x_label and y_label (empty: the column names); a pie chart has none."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if kind not in CHART_KINDS:
        raise ValueError(f"chart kind must be one of {', '.join(CHART_KINDS)}")
    missing = [c for c in ([x] if x else []) + y if c not in df.columns]
    if missing:
        raise ValueError(f"no column(s) {', '.join(missing)}; columns are {', '.join(df.columns)}")
    if not y:
        raise ValueError("choose at least one y column")
    if len(y) > len(SERIES):
        raise ValueError(f"at most {len(SERIES)} series; fold the rest into 'Other' first")

    dpi = 100
    fig, ax = plt.subplots(figsize=(width / dpi, height / dpi), dpi=dpi * 2)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    xs = df[x].to_list() if x else list(range(df.height))
    labels = [str(v) for v in xs]
    if kind == "pie":
        if len(y) != 1:
            raise ValueError("a pie chart shows one y column")
        # An empty value gets no slice; DECIMAL values become floats.
        slices = [(label, v) for label, v in zip(labels, df[y[0]].cast(pl.Float64).to_list()) if v is not None]
        if len(slices) > len(SERIES):
            raise ValueError(f"a pie chart can show at most {len(SERIES)} slices")
        ax.pie([v for _, v in slices], labels=[label for label, _ in slices], colors=SERIES[: len(slices)],
               startangle=90, counterclock=False, wedgeprops={"linewidth": 2, "edgecolor": SURFACE},
               textprops={"color": TEXT_2, "fontsize": 9})
        ax.axis("equal")
    elif kind == "hist":
        for i, col in enumerate(y):
            ax.hist(df[col].drop_nulls().to_list(), bins=20, color=SERIES[i], alpha=0.85 if len(y) > 1 else 1,
                    edgecolor=SURFACE, linewidth=1, label=col)
    elif kind in ("bar", "barh"):
        n = len(y)
        slot = 0.8 / n
        positions = range(len(labels))
        # Bars stay thin (at most 24 px at display size); the rest of each slot is air.
        axis_px = (width if kind == "bar" else height) * 0.8
        thickness = min(slot * 0.9, 24 / (axis_px / max(len(labels), 1)))
        gap = thickness * 0.08  # a thin surface gap between the bars of a group
        for i, col in enumerate(y):
            offset = [p + (i - (n - 1) / 2) * (thickness + gap) for p in positions]
            values = _values(df[col])
            if kind == "bar":
                ax.bar(offset, values, width=thickness, color=SERIES[i], label=col)
            else:
                ax.barh(offset, values, height=thickness, color=SERIES[i], label=col)
        if kind == "bar":
            ax.set_xticks(list(positions), labels, rotation=30 if len(labels) > 8 else 0, ha="right" if len(labels) > 8 else "center")
        else:
            ax.set_yticks(list(positions), labels)
            ax.invert_yaxis()
        if n == 1 and len(labels) <= 12:  # few bars: label them directly
            ax.bar_label(ax.containers[0], labels=[_cell(v)[0] for v in df[y[0]].to_list()],
                         padding=3, color=TEXT_2, fontsize=8)
    else:
        for i, col in enumerate(y):
            values = _values(df[col])
            if kind == "scatter":
                ax.scatter(xs, values, s=36, color=SERIES[i], edgecolors=SURFACE, linewidths=1.5, label=col, zorder=3)
            else:
                ax.plot(xs, values, color=SERIES[i], linewidth=1.5, solid_capstyle="round", label=col, zorder=3)
                if kind == "area":
                    ax.fill_between(xs, values, color=SERIES[i], alpha=0.18, linewidth=0)
    if kind != "pie":
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=TEXT_2, labelsize=8, length=0)
        ax.grid(axis="x" if kind == "barh" else "y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        x_label = x_label or (x if x and kind != "hist" else "")
        y_label = y_label or (y[0] if len(y) == 1 and kind != "hist" else "")
        if x_label:  # horizontal bars: the x column's categories go up the side
            (ax.set_ylabel if kind == "barh" else ax.set_xlabel)(x_label, color=TEXT_2, fontsize=9)
        if y_label:
            (ax.set_xlabel if kind == "barh" else ax.set_ylabel)(y_label, color=TEXT_2, fontsize=9)
        if len(y) > 1:
            ax.legend(frameon=False, fontsize=8, labelcolor=TEXT_2, loc="upper left", bbox_to_anchor=(0, 1.12), ncol=len(y))
    if title:
        fig.suptitle(title, x=0.02, ha="left", color=TEXT, fontsize=11, fontweight="bold")
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path
