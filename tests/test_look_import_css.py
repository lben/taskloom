"""TS-12, the import's reading of a reference's look (stage 8b, release 0.47.0): what a made-up reference's CSS, style
attributes and old HTML attributes set, what the import then takes, and what it lists as not taken, with the why the
user reads under "Not taken:" (docs/guide.md, "Import a look from a file"; table-stylizer.design.yaml, the import).

Driven through look_import.read and look_import.look, the two calls the Stylizer's "Import look from file…" and the
Table look window's "Import from a file…" make (tests/test_table_stylizer_import.py drives those through the editor).
Each test is a table of made-up references: a reference's CSS or HTML, the settings taken (each scope's, as the
contract writes them) and what is listed, {what: why}. A .css reference is put on a table made up for it (a header row
of th, body rows of td); its listed things end with "on <selector>", a style attribute's with "on a <tag.classes>"."""

import os

import pytest

from taskloom import look_import

pytestmark = pytest.mark.invariant("TS-12")

# Why a thing is not taken, in the words the user reads.
SEE_THROUGH = "Outlook shows no transparency"
NOT_A_LOOK = "not one of the looks a table here can have"
HOVER = "Outlook shows no hover, focus or text added before or after"
FETCHED = "never fetched: only files beside the reference are read"
COLUMN = "a column's {} is not guessed: set it on the column"
ONE_CELL = "one row's or cell's {} is not guessed"
NO_COLUMNS = "it applies to some columns only, and this page has no columns"
PICTURE = "a picture is not a look a table here can have"
# A value no browser reads (TS-22): it draws as if it were not there, and Not taken says how to write it.
IGNORED_COLOUR = "a browser ignores it: write a colour, as color: #1f4e79"
IGNORED_FILL = "a browser ignores it: write a colour, as background-color: #f2f2f2"
PAD = {f"padding_{side}": 2 for side in ("top", "right", "bottom", "left")}  # what "padding: 2px" sets
# Before a page's own HTML: its cells share their borders. A table that says nothing of the space between its cells has
# the 2 px a browser draws, taken too (TS-22, tests/test_table_stylizer_import_spacing.py).
SHARED = "<style>table { border-collapse: collapse }</style>"


def imported(tmp_path, text: str, name: str = "look.css", **how) -> tuple[dict, dict]:
    """What importing the made-up reference `text` (saved as refs/<name>) takes: (settings, not taken). A page starts
    with SHARED."""
    if name.endswith(".html"):
        text = SHARED + text
    folder = tmp_path / "refs"
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    found = look_import.look(look_import.read(folder / name), **how)
    return found.settings, found.not_taken


def body_of(settings: dict) -> dict:
    """The body's settings but the padding every .css reference here sets (so that something is always taken)."""
    assert set(settings) == {"body"}, settings
    return {k: v for k, v in settings["body"].items() if not k.startswith("padding_")}


def table(rows: list[str], head: str = "<tr><th>Team</th><th>Runs</th></tr>", attrs: str = "") -> str:
    """An HTML reference: a table with a header row and `rows` (each a row's cells)."""
    body = "".join(f"<tr>{r}</tr>" for r in rows)
    return f"<html><body><p>This week:</p><table{attrs}>{head}{body}</table></body></html>"


# --- colours ----------------------------------------------------------------------------------------------------------

# A text colour as written -> the colour taken (#rrggbb), or why it is not taken. The hsl() ones are worked out by
# Python's colorsys (hls_to_rgb), each channel x 255 rounded half up.
TEXT_COLOURS = [
    ("NAVY", "#000080"),
    ("#AbC", "#aabbcc"),
    ("#a1b2c3ff", "#a1b2c3"),
    ("#a1b2c3f0", SEE_THROUGH),  # 94 % seen
    ("#abcd", SEE_THROUGH),
    ("#a1b2c300", SEE_THROUGH),
    ("#abcde", IGNORED_COLOUR),
    ("rgb(100%, 0%, 50%)", "#ff0080"),
    ("rgb(10 20 30 / 1)", "#0a141e"),
    ("rgb(300, -5, 127.5)", "#ff0080"),  # each channel kept from 0 to 255
    ("rgba(10, 20, 30, 50%)", SEE_THROUGH),
    ("rgba(10, 20, 30, 0.5)", SEE_THROUGH),
    ("rgb(10, 20, 30, 40, 50)", IGNORED_COLOUR),
    ("rgb(10, 20)", IGNORED_COLOUR),
    ("hsl(120, 100%, 25%)", "#008000"),
    ("hsl(200deg 50% 40%)", "#337799"),
    ("hsla(30, 80%, 60%, 1)", "#eb9947"),
    ("hsl(330, 60%, 70%)", "#e085b3"),
    ("hsl(75, 40%, 55%)", "#a3ba5e"),
    ("hsl(160, 70%, 35%)", "#1b986e"),
    ("hsl(260, 45%, 80%)", "#c4b5e3"),
    ("hsl(15, 90%, 45%)", "#da3f0b"),
    ("hsl(350, 80%, 30%)", "#8a0f24"),
    ("hsl(100, 60%, 75%)", "#b3e699"),  # red 0.7 x 255 = 178.5, rounded up
    ("hsla(300, 30%, 20%, 0.5)", SEE_THROUGH),
    ("transparent", SEE_THROUGH),
    ("bogus", IGNORED_COLOUR),
]


@pytest.mark.parametrize("value, expected", TEXT_COLOURS)
def test_a_text_colour_is_taken_as_outlook_shows_it(tmp_path, value, expected):
    """A named, #rgb, #rgba, #rrggbb, #rrggbbaa, rgb(), rgba(), hsl() or hsla() colour is taken as #rrggbb; one only
    partly seen or not seen at all is listed (Outlook shows no transparency); what is not a colour is listed too."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; color: {value} }}")
    if expected.startswith("#"):
        assert (body_of(settings), not_taken) == ({"color": expected}, {})
    else:
        assert (body_of(settings), not_taken) == ({}, {f"color {value} on td": expected})


# A cell's fill as written -> "table" (no fill of its own: the table's shows), IGNORED_FILL (the table's shows too, and
# it is listed: none is no colour, only background takes it), why it is listed, or the fill taken.
FILLS = [("initial", "table"), ("unset", "table"), ("revert", "table"), ("none", IGNORED_FILL),
         ("transparent", "table"), ("rgba(1, 2, 3, 0)", "table"), ("#33669900", "table"),
         ("rgba(51, 102, 153, 0.5)", SEE_THROUGH), ("#33669980", SEE_THROUGH), ("bogus", IGNORED_FILL),
         ("#336699", "#336699")]


@pytest.mark.parametrize("value, expected", FILLS)
def test_a_cell_s_fill_that_is_not_seen_shows_the_table_s(tmp_path, value, expected):
    """A cell's background no one sees (transparent, a CSS-wide keyword, alpha 0) is no fill: the table's fill shows
    through and nothing is listed; one a browser ignores (none, what is not a colour) is no fill either, and is listed
    as ignored; one partly seen is listed."""
    settings, not_taken = imported(
        tmp_path, f"table {{ background-color: #fafafa }} td {{ padding: 2px; background-color: {value} }}")
    if expected in ("table", IGNORED_FILL):
        listed = {f"background-color {value} on td": expected} if expected == IGNORED_FILL else {}
        assert (settings, not_taken) == ({"table": {"fill": "#fafafa"}, "body": PAD, "stripes": {"fill": "none"}},
                                         listed)
    elif expected.startswith("#"):
        assert (settings, not_taken) == ({"header": {"fill": "#fafafa"}, "body": {**PAD, "fill": expected},
                                          "stripes": {"fill": "none"}}, {})
    else:
        assert (settings, not_taken) == ({"header": {"fill": "#fafafa"}, "body": PAD},
                                         {f"background-color {value} on td": expected})


NO_FILL, FILLED, PLAIN = '<td style="background: none">x</td>', '<td style="background: #eeeeee">x</td>', "<td>x</td>"
# A body's rows, as their cells are written -> the fills taken, and what is listed.
STATED_NONE = [
    ([NO_FILL] * 3, {"body": {"fill": "none"}, "stripes": {"fill": "none"}}, {}),
    ([NO_FILL, FILLED, NO_FILL], {"body": {"fill": "none"}, "stripes": {"fill": "#eeeeee"}}, {}),
    ([PLAIN, NO_FILL, PLAIN], {"stripes": {"fill": "none"}}, {}),
    ([NO_FILL, PLAIN, NO_FILL], {"body": {"fill": "none"}}, {}),
    ([FILLED, NO_FILL, FILLED], {}, {"background #eeeeee of the first, third, fifth… rows":
                                     "stripes here fill the second, fourth… rows"}),
    ([PLAIN + NO_FILL, PLAIN * 2, PLAIN * 2, PLAIN * 2, PLAIN * 2], {}, {}),
    ([PLAIN, PLAIN, "</tr></tbody><tfoot><tr>" + NO_FILL], {}, {}),
    (['<td style="background: url(paper.png)">x</td>'] * 3, {}, {"background url(paper.png) on a td": PICTURE}),
]


@pytest.mark.parametrize("rows, taken, listed", STATED_NONE)
def test_a_fill_the_reference_says_is_none_is_taken_as_none(tmp_path, rows, taken, listed):
    """background: none (or transparent) on the cells of most rows is no fill, of the body or of the stripes, taken
    over what lies under the look; on the 2nd, 4th… rows between filled ones it is as if they said nothing. A cell or a
    footer that says it where the body says nothing shows the same as the body: nothing is listed. A picture alone says
    nothing of the fill."""
    html = table(rows, "<tr><th>Team</th></tr>", ' cellpadding="2"')
    assert imported(tmp_path, html, "reference.html") == ({"table": PAD, **taken}, listed)


# --- text settings ----------------------------------------------------------------------------------------------------

# A cell's declarations -> the body's settings taken (but padding) and what is listed.
TEXT = [
    ("font-weight: 600", {"bold": True}, {}),
    ("font-weight: 500", {"bold": False}, {}),
    ("font-weight: 700", {"bold": True}, {}),
    ("font-style: oblique", {"italic": True}, {}),
    ("font-size: 12px; line-height: 1.5", {"size": 12, "line_height": 18}, {}),
    ("font-size: 15px; line-height: 150%", {"size": 15, "line_height": 23}, {}),  # 22.5 rounded half up
    ("line-height: 18.6px", {"line_height": 19}, {}),
    ("font-size: 20px; line-height: 1.2em", {"size": 20, "line_height": 24}, {}),
    ("line-height: normal", {}, {}),
    ("letter-spacing: normal", {"letter_spacing": 0}, {}),
    ("letter-spacing: 0.1em", {"letter_spacing": 1.6}, {}),
    ("letter-spacing: 1.25px", {"letter_spacing": 1.3}, {}),
    ("letter-spacing: 1pt", {"letter_spacing": 1.3}, {}),
    ("letter-spacing: 0.5rem", {"letter_spacing": 8}, {}),
    ("letter-spacing: wide", {}, {"letter-spacing wide on td": "a browser ignores it: write a length or normal, as "
                                                                "letter-spacing: 1px"}),
    ("line-height: 3vw", {}, {"line-height 3vw on td": "Taskloom cannot read it: write a length of 0 or more, as "
                                                       "line-height: 20px"}),  # (a browser draws it)
    ("text-align: inherit", {}, {}),
    ("text-align: initial", {}, {}),
    ("text-align: unset", {}, {}),
    ("text-align: revert", {}, {}),
    ("color: inherit", {}, {}),
    ("text-align: justify", {}, {"text-align justify on td": NOT_A_LOOK}),
    ("text-align: 2", {}, {"text-align 2 on td": "a browser ignores it: write left, center or right, as "
                                                "text-align: right"}),
    ("text-align: end", {"align": "right"}, {}),
    ("text-decoration: underline dotted", {"line": "underline"},
     {"text-decoration underline dotted on td": NOT_A_LOOK}),  # (a line here has no style)
    ("text-decoration: underline double", {"line": "underline"},
     {"text-decoration underline double on td": NOT_A_LOOK}),
    ("text-decoration: underline dashed", {"line": "underline"},
     {"text-decoration underline dashed on td": NOT_A_LOOK}),
    ("text-decoration: underline wavy", {"line": "underline"},
     {"text-decoration underline wavy on td": NOT_A_LOOK}),
    ("text-decoration: underline solid", {"line": "underline"}, {}),  # (solid: how an underline is drawn)
    ("text-decoration: line-through", {"line": "strikethrough"}, {}),
    ("text-transform: uppercase", {"case": "upper"}, {}),
    ("vertical-align: middle", {"valign": "middle"}, {}),
    ("font-size: small", {"size": 13}, {}),
    ("font-size: x-small", {"size": 10}, {}),
    ("font-size: larger", {"size": 19}, {}),
    ("font-size: 150%", {"size": 24}, {}),
    ("font-size: 1.5em", {"size": 24}, {}),
    ("font-size: 0.75rem", {"size": 12}, {}),
]


@pytest.mark.parametrize("declarations, taken, listed", TEXT)
def test_text_settings_are_taken_in_px_or_listed(tmp_path, declarations, taken, listed):
    """Weights (600 and above bold), styles, sizes (keywords, em, rem, %), line heights (a number or % of the size,
    rounded half up), letter spacing (to 0.1 px), alignment, lines, case: each as the setting a table here has. A CSS
    keyword that resets a value (inherit, initial, unset, revert, line-height normal) sets nothing and is not listed;
    a value no setting takes is listed."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; {declarations} }}")
    assert (body_of(settings), not_taken) == (taken, listed)


# --- fonts ------------------------------------------------------------------------------------------------------------

GENERIC = ("serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui")
FAMILIES = [
    ("Calibri, 'Trebuchet MS', Arial", "Trebuchet MS",
     {"font-family Calibri": "not on every PC; Trebuchet MS taken"}),
    ("'Segoe UI', Candara", None, {"font-family Segoe UI": "not on every PC; Arial kept",
                                   "font-family Candara": "not on every PC; Arial kept"}),
    ("Xenon Sans, Georgia", "Georgia", {"font-family Xenon Sans": "not on every PC; Georgia taken"}),
    ('"Courier New"', "Courier New", {}),
    ("inherit", None, {}),
    *[(f"{generic}, Verdana", "Verdana", {}) for generic in GENERIC],
    *[(f"{keyword}, Verdana", None, {f"font-family {keyword}, Verdana on td": "a browser ignores it: write font "
                                     "names, as font-family: Arial, sans-serif"})
      for keyword in ("inherit", "initial", "unset")],
]


@pytest.mark.parametrize("families, font, listed", FAMILIES)
def test_the_first_font_on_every_pc_is_taken(tmp_path, families, font, listed):
    """From a font-family list, the first of Taskloom's fonts (on every Windows and Mac) is taken; the fonts named
    before it are listed (Arial kept when none is one of them); generic families (serif, system-ui…) are not. A list
    holding inherit, initial or unset is one a browser ignores: nothing is taken, and it is listed."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; font-family: {families} }}")
    assert (body_of(settings), not_taken) == ({"font": font} if font else {}, listed)


SHORTHANDS = [
    ("italic bold 12px/1.5 Georgia, serif",
     {"size": 12, "font": "Georgia", "bold": True, "italic": True, "line_height": 18}),
    ("oblique bolder 14px Verdana", {"size": 14, "font": "Verdana", "bold": True, "italic": True}),
    ("700 13px Tahoma", {"size": 13, "font": "Tahoma", "bold": True, "italic": False}),
    ("bold 16px/20px Arial", {"size": 16, "font": "Arial", "bold": True, "italic": False, "line_height": 20}),
    ("x-small Georgia", {"size": 10, "font": "Georgia", "bold": False, "italic": False}),
]


@pytest.mark.parametrize("font, taken", SHORTHANDS)
def test_the_font_shorthand_gives_each_of_its_parts(tmp_path, font, taken):
    """font: [style] [weight] size[/line-height] family: each part as its setting (what it leaves out at its first
    value: not italic, not bold), and the shorthand itself is not listed as not taken."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; font: {font} }}")
    assert body_of(settings) == taken
    assert not [what for what in not_taken if what.startswith("font ")]


# The font shorthand -> the font taken from its family part, and what is listed: as for a font-family declaration.
SHORTHAND_FAMILIES = [
    ("12px Georgia", "Georgia", {}),
    ("bold 12px Calibri, Verdana", "Verdana", {"font-family Calibri": "not on every PC; Verdana taken"}),
    ("12px/1.5 'Segoe UI', sans-serif", None, {"font-family Segoe UI": "not on every PC; Arial kept"}),
]


@pytest.mark.parametrize("font, family, listed", SHORTHAND_FAMILIES)
def test_the_font_shorthand_s_family_is_read_as_a_font_family_is(tmp_path, font, family, listed):
    """The shorthand's family part (after its size) is read exactly as a font-family declaration: the first of
    Taskloom's fonts taken, the names before it listed; nothing is listed of the shorthand's whole value."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; font: {font} }}")
    assert (body_of(settings).get("font"), not_taken) == (family, listed)


# --- borders ----------------------------------------------------------------------------------------------------------

NONE = {f"border_{side}": "none" for side in ("top", "right", "bottom", "left")}
BORDERS = [
    ("border: 1px solid", {"border": {"width": 1, "style": "solid", "color": "#000000"}}, {}),
    ("border: 1px solid; color: #336699",
     {"color": "#336699", "border": {"width": 1, "style": "solid", "color": "#336699"}}, {}),
    ("border: thin solid; color: transparent", {"border": {"width": 1, "style": "solid", "color": "#000000"}},
     {"color transparent on td": SEE_THROUGH}),
    ("border: solid red", {"border": {"width": 3, "style": "solid", "color": "#ff0000"}}, {}),
    ("border: solid 1px red", {"border": {"width": 1, "style": "solid", "color": "#ff0000"}}, {}),
    ("border: thin solid red", {"border": {"width": 1, "style": "solid", "color": "#ff0000"}}, {}),
    ("border: thick double navy", {"border": {"width": 5, "style": "double", "color": "#000080"}}, {}),
    ("border: 0.1em dashed #00ff00; font-size: 20px",
     {"size": 20, "border": {"width": 2, "style": "dashed", "color": "#00ff00"}}, {}),
    ("border-style: solid", {"border": {"width": 3, "style": "solid", "color": "#000000"}}, {}),
    ("border-left: medium solid; color: #336699",
     {"color": "#336699", "border_left": {"width": 3, "style": "solid", "color": "#336699"}}, {}),
    ("border-top: 2px dotted red", {"border_top": {"width": 2, "style": "dotted", "color": "#ff0000"}}, {}),
    ("border-width: 1px 2px; border-style: solid; border-color: red blue green",
     {"border_top": {"width": 1, "style": "solid", "color": "#ff0000"},
      "border_bottom": {"width": 1, "style": "solid", "color": "#008000"},
      "border": {"width": 2, "style": "solid", "color": "#0000ff"}}, {}),
    ("border: 1px red", NONE, {}),
    ("border-width: 2px", NONE, {}),
    ("border-color: red", NONE, {}),
    ("border: hidden", NONE, {}),
    ("border: none", NONE, {}),
    ("border: 1px solid bogus", {}, {"border 1px solid bogus on td": "a browser ignores it: write a width, a style "
                                                                     "and a colour, as border: 1px solid #000000"}),
    ("border: 2vw solid red", {}, {"border 2vw solid red on td": "Taskloom cannot read it: write a width, a style "
                                                     "and a colour, as border: 1px solid #000000"}),
    ("border: 1px solid transparent", {}, {"border 1px solid transparent on td": NOT_A_LOOK}),
    ("border: 1px solid rgba(0, 0, 0, 0.5)", {}, {"border 1px solid rgba(0, 0, 0, 0.5) on td": SEE_THROUGH}),
    ("border: 12px solid red", {}, {"border 12px solid red on td": "width: 12 is not a whole number from 0 to 8"}),
]


@pytest.mark.parametrize("declarations, taken, listed", BORDERS)
def test_a_cell_s_border_is_taken_from_its_parts(tmp_path, declarations, taken, listed):
    """A border's width (thin 1, medium 3, thick 5, em of the size), style and colour, in any order, each side's; what
    is left out is CSS's first value (medium, none, the text's colour, black when the text has none). No style, none
    or hidden is no border; a width or a colour a border here cannot have is listed."""
    settings, not_taken = imported(tmp_path, f"td {{ padding: 2px; {declarations} }}")
    assert (body_of(settings), not_taken) == (taken, listed)


# --- the old HTML attributes and tags ---------------------------------------------------------------------------------

TWO = '<td{a}>{o}x{c}</td><td{a}>{o}1{c}</td>'  # a body row of two cells, each with attributes a, text in o...c
PRESENTATIONAL = [
    (table([TWO.format(a=' align="right" valign="top" bgcolor="#336699"', o="", c="")] * 2,
           attrs=' align="center" cellpadding="6"'),
     {"table": {"position": "center", "padding_top": 6, "padding_right": 6, "padding_bottom": 6, "padding_left": 6},
      "body": {"align": "right", "valign": "top", "fill": "#336699"}, "stripes": {"fill": "none"}}, {}),
    ('<table cellpadding="5"><thead><tr><th>Team</th><th>Runs</th></tr></thead><tbody>'
     + "".join(f"<tr>{TWO.format(a='', o='<b>', c='</b>')}</tr>" for _ in range(2)) + "</tbody></table>",
     {"table": {"padding_top": 5, "padding_right": 5, "padding_bottom": 5, "padding_left": 5},
      "body": {"bold": True}}, {}),
    (table([TWO.format(a="", o='<font color="#ff0000" face="Georgia" size=" 4 ">', c="</font>")] * 2),
     {"body": {"size": 18, "color": "#ff0000", "font": "Georgia"}}, {}),
    (table([TWO.format(a="", o='<font size="2">', c="</font>")] * 2), {"body": {"size": 13}}, {}),
    (table([TWO.format(a=' align="justify" bgcolor="#eeeeee"', o="", c="")] * 2),
     {"body": {"fill": "#eeeeee"}, "stripes": {"fill": "none"}}, {"align justify on td": NOT_A_LOOK}),
    (table([TWO.format(a=' bgcolor="" valign="" align=""', o="", c="")] * 2, attrs=' cellpadding="2"'), {"table": PAD},
     {}),
    (table([TWO.format(a=' bgcolor="#eeeeee"', o="", c="")] * 2, attrs=' cellpadding="99"'),
     {"body": {"fill": "#eeeeee"}, "stripes": {"fill": "none"}},
     {"cellpadding 99 on table": "99 is not a whole number from 0 to 50"}),
    *[(table([TWO.format(a="", o=f"<{tag}>", c=f"</{tag}>")] * 2), {"body": taken}, {}) for tag, taken in (
        ("b", {"bold": True}), ("strong", {"bold": True}), ("i", {"italic": True}), ("em", {"italic": True}),
        ("u", {"line": "underline"}), ("s", {"line": "strikethrough"}), ("strike", {"line": "strikethrough"}),
        ("center", {"align": "center"}))],
]


@pytest.mark.parametrize("html, taken, listed", PRESENTATIONAL)
def test_old_html_attributes_and_tags_give_their_look(tmp_path, html, taken, listed):
    """bgcolor, align (a table's: centred), valign, cellpadding (thead's and tbody's cells too), <b>, <strong>, <i>,
    <em>, <u>, <s>, <strike>, <center> and <font color face size> give the look CSS would; an empty attribute says
    nothing; an align or a cellpadding no setting takes is listed as written."""
    assert imported(tmp_path, html, "reference.html") == (taken, listed)


# <font size> -> the body's size (px) and what is listed. As browsers show it: 1 to 7 are 10, 13, 16, 18, 24, 32 and
# 48 px; +n and -n count from 3; a size past 1 to 7, written or counted, is kept within them.
FONT_SIZES = [
    *[(str(n), {"size": px}, {}) for n, px in zip(range(1, 8), (10, 13, 16, 18, 24, 32, 48))],
    ("+1", {"size": 18}, {}), ("-1", {"size": 13}, {}), ("+4", {"size": 48}, {}), ("-2", {"size": 10}, {}),
    ("+5", {"size": 48}, {}), ("-3", {"size": 10}, {}), ("9", {"size": 48}, {}), ("0", {"size": 10}, {}),
    ("big", {}, {"size big on font": NOT_A_LOOK}),
]


@pytest.mark.parametrize("size, body, listed", FONT_SIZES)
def test_a_font_tag_s_size_is_taken_as_browsers_show_it(tmp_path, size, body, listed):
    """<font size> gives the size browsers show; a size that is not a number is listed as written."""
    html = table([TWO.format(a="", o=f'<font size="{size}">', c="</font>")] * 2, attrs=' cellpadding="2"')
    assert imported(tmp_path, html, "reference.html") == ({"table": PAD, **({"body": body} if body else {})}, listed)


TABLE_ALIGN = [("left", {"position": "left"}, {}), ("center", {"position": "center"}, {}),
               ("right", {}, {"align right on table": "a table here is on the left or in the centre"})]


@pytest.mark.parametrize("align, position, listed", TABLE_ALIGN)
def test_a_table_s_align_is_its_position_on_the_left_or_in_the_centre(tmp_path, align, position, listed):
    """A table here is on the left or in the centre (TS-2): <table align> left or center is taken as its position,
    right is listed."""
    html = table([TWO.format(a="", o="", c="")] * 2, attrs=f' align="{align}" cellpadding="2"')
    assert imported(tmp_path, html, "reference.html") == ({"table": {**PAD, **position}}, listed)


@pytest.mark.parametrize("align", ["center", "justify"])
def test_a_font_tag_s_align_is_ignored_as_browsers_ignore_it(tmp_path, align):
    """HTML gives <font> no align: browsers show its text as without it, so it is neither taken nor listed."""
    html = table([TWO.format(a="", o=f'<font align="{align}">', c="</font>")] * 2, attrs=' cellpadding="2"')
    assert imported(tmp_path, html, "reference.html") == ({"table": PAD}, {})


# --- the stylesheet's rules -------------------------------------------------------------------------------------------

LONG_MEDIA = ("@media screen and (min-width: 100px) and (max-width: 200px) and (orientation: landscape) and "
              "(prefers-color-scheme: dark) and (min-resolution: 2dppx) and (hover: hover)")
SHEETS = [
    # at-rules: never followed, nor their rules used; @charset and @namespace say nothing of a look
    ('@charset "utf-8"; @namespace svg url(http://www.w3.org/2000/svg); @import url("theme.css"); '
     "@IMPORT 'HTTPS://cdn.example.test/look.css'; @import \"//cdn.example.test/b.css\" screen; "
     "@import url(https://cdn.example.test/c.css); "
     "@font-face { font-family: Brand; src: url(brand.woff) } "
     "@media screen and (max-width: 600px) { td { padding: 1px } th { color: blue } } @page { margin: 1cm } "
     "td { padding: 2px }",
     {"body": PAD},
     {"@import theme.css": "an @import is never followed",
      "@import HTTPS://cdn.example.test/look.css": FETCHED, "@import //cdn.example.test/b.css": FETCHED,
      "@import https://cdn.example.test/c.css": FETCHED,
      "@font-face": "a font's file is never fetched",
      "@media screen and (max-width: 600px)": "a look for some screens only is not taken",
      "@page": NOT_A_LOOK}),
    # comments, a stray ; after a rule
    ("/* cells */ td { /* inner */ padding: 2px }; th { color: #00ff00 }",
     {"header": {"color": "#00ff00"}, "body": PAD}, {}),
    # a <style>'s <!-- --> around its rules
    ("<!-- td { padding: 2px } -->\n<!-- th:hover { color: red } -->", {"body": PAD},
     {"color red on th:hover": HOVER}),
    # margin: its sides as CSS gives them (left and right auto: the table centred)
    ("table { margin: 0 auto } td { padding: 2px }", {"table": {"position": "center"}, "body": PAD}, {}),
    # background: its colour taken, a picture listed
    ("td { padding: 2px; background: url(pattern.png) }", {"body": PAD},
     {"background url(pattern.png) on td": PICTURE}),
    ('td { padding: 2px; background: #336699 url("pattern.png") no-repeat }',
     {"body": {**PAD, "fill": "#336699"}, "stripes": {"fill": "none"}},
     {'background #336699 url("pattern.png") no-repeat on td': PICTURE}),
    # a stray } before the rules
    ("} td { padding: 2px }", {"body": PAD}, {}),
    # a selector with no ) to close it: the rule is passed over, the next one is not
    ("td:not(.a { color: red } td { padding: 2px }", {"body": PAD}, {}),
    # a nested rule is listed as written
    ("td { padding: 2px; &:hover { color: blue } }", {"body": PAD}, {"& hover { color: blue } on td": NOT_A_LOOK}),
    # what only a hover, a focus or text added before or after shows, on the table or inside it
    ('td { padding: 2px } td:hover { color: red } table:hover { opacity: 0.8 } ::selection { color: blue } '
     'td::before { content: "x" }',
     {"body": PAD},
     {"color red on td:hover": HOVER, "opacity 0.8 on table:hover": HOVER, "color blue on ::selection": HOVER,
      'content "x" on td::before': HOVER}),
    # !important (in any case) wins over a more specific rule; declarations with no name or no value say nothing
    ("td { padding: 2px; color: blue !important } td.x { color: red }", {"body": {**PAD, "color": "#0000ff"}}, {}),
    ("td { padding: 2px; color: blue !IMPORTANT }", {"body": {**PAD, "color": "#0000ff"}}, {}),
    ("td { padding: 2px; : red; color: ; font-weight }", {"body": PAD}, {}),
    # each thing listed on one line of at most 160 letters, with no " – " nor "•" (the editor writes "• what – why")
    ("td { padding: 2px; font-family: \"Brand – Sans\", \"Bullet•Face\" }", {"body": PAD},
     {"font-family Brand - Sans": "not on every PC; Arial kept",
      "font-family Bullet*Face": "not on every PC; Arial kept"}),
    (f"td {{ padding: 2px }} {LONG_MEDIA}\n{{ td {{ color: red }} }}", {"body": PAD},
     {LONG_MEDIA[:160]: "a look for some screens only is not taken"}),
]


@pytest.mark.parametrize("css, taken, listed", SHEETS)
def test_a_stylesheet_s_rules_are_read_as_a_browser_reads_them(tmp_path, css, taken, listed):
    """Comments, <!-- -->, at-rules (listed: never followed or used), stray braces and semicolons, broken selectors,
    !important and hover rules: the rules a browser would use give the look, the others are listed with why."""
    assert imported(tmp_path, css) == (taken, listed)


ODD = [  # what a browser drops: the import goes on and takes the rest
    ("look.css", "td { padding: 1px 2px 3px 4px 5px; color: red }", "color", "#ff0000"),
    ("look.html", table(['<td align=" " bgcolor="#eeeeee">x</td><td bgcolor="#eeeeee">1</td>'] * 2), "fill", "#eeeeee"),
]


@pytest.mark.parametrize("name, text, key, value", ODD)
def test_an_odd_value_does_not_stop_the_import(tmp_path, name, text, key, value):
    settings, _ = imported(tmp_path, text, name)
    assert settings["body"][key] == value


# --- the cascade: style attributes and rules --------------------------------------------------------------------------

CASCADE = [
    # a style attribute wins over a rule; a rule's !important over a style attribute; its own !important over both
    ("<style>td { color: blue }</style>" + table(['<td style="color: red">x</td>'] * 2, "<tr><th>Team</th></tr>"),
     {"body": {"color": "#ff0000"}}, {}),
    ("<style>td { color: blue !important } td.k { color: green }</style>"
     + table(['<td style="color: red">x</td>', '<td style="color: red !important">y</td>',
              '<td style="color: red !important">z</td>'], "<tr><th>Team</th></tr>"),
     {"body": {"color": "#ff0000"}}, {"color blue on td": ONE_CELL.format("color")}),
    # a style attribute's thing not taken is listed on its element: tag and classes
    (table(['<td class="note wide" style="color: transparent">x</td><td style="color: rgba(0,0,0,0.5)">1</td>',
            '<td>y</td><td>2</td>'], attrs=' bgcolor="#eeeeee"'),
     {"table": {"fill": "#eeeeee"}, "stripes": {"fill": "none"}},
     {"color transparent on a td.note.wide": SEE_THROUGH, "color rgba(0,0,0,0.5) on a td": SEE_THROUGH}),
]


@pytest.mark.parametrize("html, taken, listed", CASCADE)
def test_style_attributes_and_rules_meet_as_in_a_browser(tmp_path, html, taken, listed):
    assert imported(tmp_path, html, "reference.html") == (taken, listed)


# --- linked stylesheets -----------------------------------------------------------------------------------------------

def test_a_linked_stylesheet_is_read_only_from_the_reference_s_folder(tmp_path):
    """A <link>ed stylesheet on the web is never fetched (an address in capitals too); one not in the folder is said;
    one beside the reference is read with its ?query and #part taken off the file's name."""
    folder = tmp_path / "refs"
    folder.mkdir()
    (folder / "look.css").write_text("td { padding: 3px }", encoding="utf-8")
    links = "".join(f'<link rel="stylesheet" href="{href}">' for href in (
        "https://cdn.example.test/a.css", "HTTP://cdn.example.test/b.css", "missing.css", "look.css?v=2#top"))
    html = f"<html><head>{links}</head><body>{table(['<td>x</td>'] * 2, '<tr><th>Team</th></tr>')}</body></html>"
    settings, not_taken = imported(tmp_path, html, "reference.html")
    assert settings == {"body": {f"padding_{side}": 3 for side in ("top", "right", "bottom", "left")}}
    assert not_taken == {"https://cdn.example.test/a.css": FETCHED, "HTTP://cdn.example.test/b.css": FETCHED,
                         "missing.css": "not found beside the reference"}


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="a file its owner cannot read: POSIX, not as root")
def test_a_linked_stylesheet_that_cannot_be_read_is_said_with_why(tmp_path):
    folder = tmp_path / "refs"
    folder.mkdir()
    locked = folder / "locked.css"
    locked.write_text("td { color: red }", encoding="utf-8")
    locked.chmod(0)
    try:
        html = '<html><head><link rel="stylesheet" href="locked.css"></head><body>' + table(
            ['<td bgcolor="#eeeeee">x</td>'] * 2, "<tr><th>Team</th></tr>") + "</body></html>"
        _, not_taken = imported(tmp_path, html, "reference.html")
    finally:
        locked.chmod(0o600)
    assert not_taken == {"locked.css": "it cannot be read (Permission denied)"}


# --- the table's cells as HTML writes them ----------------------------------------------------------------------------

HEAD = "<tr><th>A</th></tr>"
STRIPED = ["<td>x</td>", '<td bgcolor="#eeeeee">y</td>', "<td>z</td>", '<td bgcolor="#eeeeee">w</td>']
CELLS = [
    # the look of a cell's text is its first text's: inside <span><b>, past an empty <i>; a cell with no text gives
    # nothing (here: the header's one bold cell is a column's look)
    ("<table><tr><th>Total amount of the team runs in the last quarter of the year</th><th><b>Runs</b></th></tr>"
     "<tr><td><span><b>x</b></span></td><td><i></i><b>1</b></td></tr><tr><td><b>y</b></td><td><span></span></td></tr>"
     "<tr><td><b>z</b></td><td><b>3</b></td></tr></table>",
     ["Table 1: Total amount of the team runs in the las · Runs"],
     {"body": {"bold": True}}, {"font-weight bold on b": COLUMN.format("font-weight")}),
    # end tags left out (HTML's implied ones)
    ("<table><tr><th>A<th>B<tr><td><b>x</b><td><b>1</b><tr><td><b>y</b><td><b>2</b></table>",
     ["Table 1: A · B"], {"body": {"bold": True}}, {}),
    # a <b> not closed in a cell ends with its cell: the next table is not inside the first
    ("<table><tr><th>A</th><th>B</th></tr><tr><td><b>x</td><td><b>1</b></td></tr><tr><td><b>y</b></td>"
     "<td><b>2</b></td></tr></table><table><tr><th>C <i>D</i></th></tr><tr><td>z</td></tr></table>",
     ["Table 1: A · B", "Table 2: C D"], {"body": {"bold": True}}, {}),
    # an end tag with nothing open to end in its table is passed over
    (f"<div><table>{HEAD}<tr><td>x</div></span></td></tr>{''.join(f'<tr>{c}</tr>' for c in STRIPED[1:])}</table>"
     "</div>", ["Table 1: A"], {"stripes": {"fill": "#eeeeee"}}, {}),
    # stripes: the second, fourth… rows' fill; the first, third… rows' is listed
    (f"<table>{HEAD}{''.join(f'<tr>{c}</tr>' for c in STRIPED)}</table>", ["Table 1: A"],
     {"stripes": {"fill": "#eeeeee"}}, {}),
    (f"<table cellpadding='2'>{HEAD}{''.join(f'<tr>{c}</tr>' for c in STRIPED + ['<td>v</td>'])}</table>",
     ["Table 1: A"], {"table": PAD, "stripes": {"fill": "#eeeeee"}}, {}),
    # a cell with no fill among filled ones: the fill most cells have
    ("<table><tr><th>A</th><th>B</th></tr>" + "".join(
        f"<tr><td bgcolor='#eeeeee'>x</td><td{'' if row == 2 else ' bgcolor=#eeeeee'}>1</td></tr>" for row in range(3))
     + "</table>", ["Table 1: A · B"], {"body": {"fill": "#eeeeee"}, "stripes": {"fill": "none"}}, {}),
    (f"<table cellpadding='2'>{HEAD}<tr><td bgcolor='#eeeeee'>x</td></tr>"
     f"{''.join(f'<tr>{c}</tr>' for c in STRIPED[:3])}</table>", ["Table 1: A"], {"table": PAD},
     {"background #eeeeee of the first, third, fifth… rows": "stripes here fill the second, fourth… rows"}),
]


@pytest.mark.parametrize("html, tables, taken, listed", CELLS)
def test_a_table_s_cells_are_read_as_a_browser_reads_them(tmp_path, html, tables, taken, listed):
    folder = tmp_path / "refs"
    folder.mkdir()
    (folder / "reference.html").write_text(SHARED + html, encoding="utf-8")
    reference = look_import.read(folder / "reference.html")
    assert reference.tables == tables
    found = look_import.look(reference)
    assert (found.settings, found.not_taken) == (taken, listed)


@pytest.mark.parametrize("no_columns, why", [(False, COLUMN.format("background-color")), (True, NO_COLUMNS)])
def test_one_column_s_fill_is_listed(tmp_path, no_columns, why):
    """What only some columns have is listed as a column's (the Table look window: for a page with no columns)."""
    settings, not_taken = imported(tmp_path, "td { padding: 2px } td.amount { background-color: #eeeeee }",
                                   no_columns=no_columns)
    assert (settings, not_taken) == ({"body": PAD}, {"background-color #eeeeee on td.amount": why})


ONE = [('<td style="color: red">x</td>', {"color red on a td": ONE_CELL.format("color")}),
       ('<td><font color="#ff0000">x</font></td>', {"color #ff0000 on font": ONE_CELL.format("color")}),
       ('<td style="border-width: 2px">x</td>', {"border-width 2px on a td": ONE_CELL.format("border-width")}),
       ('<td style="border-color: red">x</td>', {"border-color red on a td": ONE_CELL.format("border-color")})]


@pytest.mark.parametrize("cell, listed", ONE)
def test_one_cell_s_odd_look_is_listed_as_one_cell_s(tmp_path, cell, listed):
    """What one cell has and the others not is listed, on the element that says it (its own tag, or a style
    attribute's: "a <tag>")."""
    html = table([f"{cell}<td>1</td>", "<td>y</td><td>2</td>", "<td>z</td><td>3</td>"], attrs=' cellpadding="2"')
    assert imported(tmp_path, html, "reference.html") == ({"table": PAD}, listed)


def test_a_whole_body_fill_has_no_stripes(tmp_path):
    settings, _ = imported(tmp_path, "td { padding: 2px; background-color: #eeeeee }")
    assert settings["stripes"] == {"fill": "none"}
