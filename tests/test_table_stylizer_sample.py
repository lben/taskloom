"""The Table Stylizer's sample in Properties shows what the email holds (stage 8a): TS-5's "the editor's sample shows
every item on the list", and rows 11 and 12 of the combinations (every look setting at once; the scopes crossing) on
the sample's side.

TS-5, item by item (the contract's fixed list, stage-08-schema.md section 4). Each test opens one flow in the editor
window: a Python Code block makes a small made-up table and several Table Stylizers take it, each set one way. Run now
gives the samples their rows; each Stylizer is then selected in turn and its sample (the QTextBrowser named "Sample")
is grabbed as pixels, scrolled through when the page is larger than it. A setting on and the same setting off must
look different in the way the email's reader sees it: a fill colours the cell, bold thickens the letters, a dashed
border breaks its line, and so on. Which cell is where is read from the sample's own layout; what shows there, from
the pixels only. Letters are measured in a 20 px font so a few pixels of anti-aliasing do not decide a result.

What the sample cannot show, so not checked here: mso-line-height-rule:exactly (it only tells Outlook to read
line-height as written; line-height itself is checked), the <tr>, <th> and <td> tags themselves, and the table's
cellpadding="0" (each cell's own padding is checked; cellspacing="0" and border="0" show as cells that touch with no
frame around them).

Rows 11 and 12: the flow is run from the editor into Send Email; each Stylizer's sample then holds the very document
the email holds (the email's HTML as Send Email sent it, read by Qt as the sample reads its page; compared as Qt
writes each back with toHtml()).
"""

import copy
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QFont, QImage, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QComboBox, QGroupBox, QLabel  # noqa: E402

from tests.table_stylizer_output import MAIL, html_of, python_table, read, stylizer, write_flow  # noqa: E402
from tests.test_paths_editor_editing import clean, select_only, settle  # noqa: E402
from tests.test_table_stylizer_editor import (FIRST, QUICK, SHOWING, body, choose, config_of,  # noqa: E402
                                             data_table, fills, grid, group, one, opened, plain, row, run_now, said,
                                             sample, spoil_all_but_the_first_row_group, text_of, visible, wait_for,
                                             wait_for_grid)
from tests.test_table_stylizer_look import BASIC, EVERYTHING  # noqa: E402

READY = 10  # seconds for a selected Stylizer's sample to show its table (how fast is TS-4's, in the editor tests)

# The made-up table, its texts chosen to measure: t (eight narrow letters, spaced letters, capitals, one letter), n
# (a value of four lines beside the one letter) and r (text that would be markup were it not escaped). It is narrow,
# so the page has room beside it.
DATA = {"t": ["iiiiiiii", "a a a a", "IIIIIII", "x"],
        "n": ["1", "2", "3", "1\n2\n3\n4"],
        "r": ["<i>", "&", "-", "-"]}
BODY_ROWS = len(DATA["t"])
CODE = f"table = pl.DataFrame({DATA!r})"
EMPTY_CODE = 'table = pl.DataFrame(schema={"t": pl.Utf8, "n": pl.Utf8, "r": pl.Utf8})'
# Cells as (row, column), the header row being row 0.
HEAD, I8, A4, CAPS, X, ONE, TALL, RAW = (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (1, 1), (4, 1), (1, 2)

RED, GREEN, BLUE = "#ff0000", "#66cc66", "#6666cc"
LINE = "#d5dce4"  # Taskloom's grid lines
NOTE = "#5f6d7c"  # the note's grey
BASE = {"table": {"size": 20}}
# The note under the sample when a rule written by hand reads other rows than its own (a subquery or a window): TS-5's
# one exception, in these tests' words (the user's meaning: worked out on the rows shown; the email may mark others).
OTHER_ROWS = "A rule that reads other rows is worked out on the rows shown here: the email may mark other rows."


def with_(**scopes) -> dict:
    """BASE with these settings added (a look scope's keys are added to BASE's own for that scope)."""
    config = copy.deepcopy(BASE)
    for scope, values in scopes.items():
        if isinstance(values, dict) and isinstance(config.get(scope), dict):
            config[scope].update(values)
        else:
            config[scope] = values
    return config


def red_border(style: str = "solid", width: int = 6) -> dict:
    return {"width": width, "style": style, "color": RED}


# --- the editor: a flow of Stylizers, run, each one's sample grabbed ------------------------------------------------

def flow(path: Path, stylizers: dict, empty: tuple = ()) -> Path:
    """Manual Start -> data (DATA) -> each Stylizer; those named in `empty` take an empty table of the same columns."""
    blocks = {"start": {"type": "trigger.manual"}, "data": python_table(CODE)}
    edges = ["start.start -> data.after"]
    if empty:
        blocks["nothing"] = python_table(EMPTY_CODE)
        edges.append("start.start -> nothing.after")
    for name, config in stylizers.items():
        blocks[name] = stylizer(copy.deepcopy(config))
        edges.append(f"{'nothing' if name in empty else 'data'}.table -> {name}.table")
    return write_flow(path, blocks, edges)


@dataclass
class Shown:
    """A Stylizer's sample: its page as Qt writes it back, its pixels, and where each cell's text is on it."""
    name: str
    html: str
    font: QFont
    image: np.ndarray  # the whole page, height x width x RGB
    cells: dict  # (row, column) -> (left, top, right, bottom) of the cell's text, in the page's pixels
    texts: dict  # (row, column) -> the text the cell shows


def picture(view) -> np.ndarray:
    """The sample's whole page as pixels: its viewport grabbed at each scroll position, put together."""
    port, across, down = view.viewport(), view.horizontalScrollBar(), view.verticalScrollBar()
    w, h = port.width(), port.height()
    kept = across.value(), down.value()
    page = np.full((h + down.maximum(), w + across.maximum(), 3), 255, np.uint8)
    for y in sorted({*range(0, down.maximum(), h), down.maximum()}):
        for x in sorted({*range(0, across.maximum(), w), across.maximum()}):
            across.setValue(x)
            down.setValue(y)
            settle()
            image = port.grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
            if image.width() != w or image.height() != h:
                image = image.scaled(w, h)
            rows = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
            rows = rows.reshape(h, image.bytesPerLine())[:, :w * 3].reshape(h, w, 3)
            page[down.value():down.value() + h, across.value():across.value() + w] = rows
    across.setValue(kept[0])
    down.setValue(kept[1])
    settle()
    return page


def capture(view, table, name: str) -> Shown:
    layout = view.document().documentLayout()
    cells, texts = {}, {}
    for r in range(table.rows()):
        for c in range(table.columns()):
            cell = table.cellAt(r, c)
            if (cell.row(), cell.column()) != (r, c):
                continue  # (a place another cell spans)
            rect = layout.blockBoundingRect(cell.firstCursorPosition().block())
            cells[(r, c)] = (math.floor(rect.left()), math.floor(rect.top()),
                             math.ceil(rect.right()) - 1, math.ceil(rect.bottom()) - 1)
            texts[(r, c)] = text_of(table, r, c)
    return Shown(name, view.toHtml(), view.document().defaultFont(), picture(view), cells, texts)


def show(win, tab, name: str, rows: int, before: str | None = None) -> Shown:
    """Select the Stylizer `name` and wait until its sample shows a table of `rows` rows (the header row too), no
    longer the page of the block selected before, and has stopped changing."""
    select_only(tab, name)
    deadline, last, problem = time.monotonic() + READY, None, ""
    while True:
        try:
            view, table = sample(win), data_table(win)
            html, count = view.toHtml(), (table.rows() if table is not None else 0)
            if count == rows and html != before and html == last:
                return capture(view, table, name)
            problem = (f"its sample shows a table of {count} rows, not {rows}" if count != rows else
                       "its sample still shows the block selected before" if html == before else
                       "its sample keeps changing")
            last = html
        except AssertionError as e:  # (no sample, or two while Properties is rebuilt)
            problem = str(e)
        if time.monotonic() > deadline:
            raise AssertionError(f"Stylizer {name!r} selected: {problem}")
        settle()
        time.sleep(0.05)


def samples(win, qtbot, path: Path, stylizers: dict, empty: tuple = ()) -> dict[str, Shown]:
    tab = opened(win, flow(path, stylizers, empty), select=None)
    run_now(win, qtbot, tab)
    shown, before = {}, None
    for name, config in stylizers.items():
        rows = 2 if name in empty else 1 + min(config.get("first_rows", BODY_ROWS), BODY_ROWS)
        shown[name] = show(win, tab, name, rows, before)
        before = shown[name].html
    clean(win)
    return shown


# --- reading the pixels -----------------------------------------------------------------------------------------------

def rgb(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], np.int16)


def near(part: np.ndarray, colour, tolerance: int = 8) -> np.ndarray:
    colour = rgb(colour) if isinstance(colour, str) else np.asarray(colour, np.int16)
    return np.abs(part.astype(np.int16) - colour).max(axis=2) <= tolerance


def dark(part: np.ndarray) -> np.ndarray:
    """Text ink: Taskloom's ink and the note's grey, not the grid's light lines nor a fill."""
    return part.max(axis=2) < 140


def red(part: np.ndarray) -> np.ndarray:
    """A red border's own pixels (not the pink of its anti-aliased edges)."""
    p = part.astype(np.int16)
    return (p[..., 0] > 180) & (p[..., 1] < 80) & (p[..., 2] < 80)


def reddish(part: np.ndarray) -> int:
    """Pixels of red text, its anti-aliased ones too."""
    p = part.astype(np.int16)
    return int((p[..., 0] - np.maximum(p[..., 1], p[..., 2]) > 120).sum())


def hex_of(colour) -> str:
    return "#" + "".join(f"{int(v):02x}" for v in colour)


def close(a: str, b: str, tolerance: int = 8) -> bool:
    return bool(np.abs(rgb(a) - rgb(b)).max() <= tolerance)


def paper(s: Shown) -> str:
    """The page's own colour (its top left corner, outside the email's table)."""
    return hex_of(s.image[1, 1])


def most(part: np.ndarray) -> str:
    colours, counts = np.unique(part.reshape(-1, 3), axis=0, return_counts=True)
    return hex_of(colours[counts.argmax()])


def runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """(start, length) of each run of True."""
    edges = np.diff(np.concatenate(([0], flags.astype(np.int8), [0])))
    return [(int(a), int(b - a)) for a, b in zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0])]


@dataclass
class Box:
    left: int = 0
    top: int = 0
    right: int = -1
    bottom: int = -1
    count: int = 0
    mask: np.ndarray | None = None  # the pixels found, cut to the box

    @property
    def width(self) -> int:
        return self.right - self.left + 1

    @property
    def height(self) -> int:
        return self.bottom - self.top + 1


def bounds(mask: np.ndarray, x0: int = 0, y0: int = 0) -> Box:
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return Box(mask=np.zeros((0, 0), bool))
    return Box(x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()), y0 + int(ys.max()), len(xs),
               mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1])


def region(s: Shown, cell, rows_of=None, grow: int = 2) -> tuple[np.ndarray, int, int]:
    """The pixels of a cell's text (x from `cell`, y from `rows_of` when given), a little larger; and where it is."""
    left, _, right, _ = s.cells[cell]
    _, top, _, bottom = s.cells[rows_of or cell]
    x0, y0 = max(left - grow, 0), max(top - grow, 0)
    return s.image[y0:bottom + grow + 1, x0:right + grow + 1], x0, y0


def ink(s: Shown, cell, rows_of=None) -> Box:
    part, x0, y0 = region(s, cell, rows_of)
    return bounds(dark(part), x0, y0)


def drawn(s: Shown) -> Box:
    """Where anything is drawn on the page: the table, and the note under it."""
    return bounds(np.abs(s.image.astype(np.int16) - rgb(paper(s))).max(axis=2) > 24)


def slant(s: Shown, cell) -> float:
    """How far right the top third of the text's ink is from its bottom third, in px (italic leans right)."""
    m = ink(s, cell).mask
    if m.size == 0:
        return float("nan")
    third = max(m.shape[0] // 3, 1)
    xs = np.arange(m.shape[1])

    def middle(rows):
        weights = rows.sum(axis=0)
        return float((weights * xs).sum() / max(weights.sum(), 1))

    return middle(m[:third]) - middle(m[-third:])


def line_kind(s: Shown, cell) -> str:
    """A line across the text, by the rows of ink that run the text's whole width: none, underline (below the
    letters), line-through (across their middle)."""
    m = ink(s, cell).mask
    if m.size == 0:
        return "no text"
    cover = m.mean(axis=1)
    full = np.nonzero(cover >= 0.9)[0]
    if not len(full):
        return "none"
    letters = [y for y in np.nonzero(cover > 0)[0] if np.abs(full - y).min() > 1]
    if not letters:
        return "a line and no letters"
    if full.min() > max(letters):
        return "underline"
    if min(letters) < full.min() and full.max() < max(letters):
        return "line-through"
    return "a line over the letters"


def lines_across(s: Shown, y: int, colour: str = LINE) -> list[int]:
    """Where lines of `colour` cross the page's row y (each one's left x)."""
    return [x for x, _ in runs(near(s.image[y:y + 1], colour)[0])]


def grid_rows(s: Shown) -> list[int]:
    """The rows of the page that a horizontal grid line runs along."""
    return [int(y) for y in np.nonzero(near(s.image, LINE).sum(axis=1) >= 30)[0]]


def pitch(s: Shown, y: int) -> int | None:
    found = lines_across(s, y)
    return found[1] - found[0] if len(found) > 1 else None


# --- TS-5: the sample shows every item on the list ------------------------------------------------------------------

TEXT = {
    "plain": BASE,
    "fill": with_(body={"fill": GREEN}),
    "colour": with_(body={"color": RED}),
    "courier": with_(table={"font": "Courier New"}),
    "big": with_(body={"size": 40}),
    "bold": with_(body={"bold": True}),
    "upright30": with_(table={"size": 30}),
    "italic30": with_(table={"size": 30}, body={"italic": True}),
    "underline": with_(body={"line": "underline"}),
    "strike": with_(body={"line": "strikethrough"}),
    "line_none": with_(body={"line": "underline"}, columns={"t": {"line": "none"}}),
    "spaced": with_(body={"letter_spacing": 2.5}),
    "high": with_(body={"line_height": 60}),
}


def text_problems(s: dict[str, Shown]) -> list[str]:
    p, plain = [], s["plain"]
    on, off = most(region(s["fill"], I8)[0]), most(region(plain, I8)[0])
    if not (close(on, GREEN) and close(off, paper(plain))):
        p.append(f"background-color: a body cell filled {GREEN} shows {on} behind its text (unfilled: {off})")
    on, off = reddish(region(s["colour"], I8)[0]), reddish(region(plain, I8)[0])
    if not (on >= 5 and off == 0):
        p.append(f"color: body text coloured {RED} shows {on} red pixels (in Taskloom's ink: {off})")
    on, off = ink(s["courier"], I8).width, ink(plain, I8).width
    if not off or on < 1.6 * off:
        p.append(f"font-family: 'iiiiiiii' is {on} px wide in Courier New, {off} px in Arial (a fixed-width font: "
                 f"at least 1.6 times as wide)")
    on, off = ink(s["big"], CAPS).height, ink(plain, CAPS).height
    if not off or on < 1.6 * off:
        p.append(f"font-size: 'IIIIIII' is {on} px high at 40 px, {off} px at 20 px")
    on, off = ink(s["bold"], CAPS).count, ink(plain, CAPS).count
    if not off or on < 1.2 * off:
        p.append(f"font-weight: bold 'IIIIIII' has {on} dark pixels, normal {off} (bold: at least 1.2 times)")
    on, off = slant(s["italic30"], CAPS), slant(s["upright30"], CAPS)
    if not (on >= 1.5 and abs(off) <= 0.75):
        p.append(f"font-style: 'IIIIIII' leans {on:.1f} px right from its bottom third to its top third in italic, "
                 f"{off:.1f} px upright")
    kinds = {name: line_kind(s[name], A4) for name in ("plain", "underline", "strike", "line_none")}
    want = {"plain": "none", "underline": "underline", "strike": "line-through", "line_none": "none"}
    if kinds != want:
        p.append(f"text-decoration: 'a a a a' shows {kinds}, not {want} (line_none: its column's line none over the "
                 f"body's underline)")
    gained = ink(s["spaced"], I8).width - ink(plain, I8).width
    if not 12 <= gained <= 24:
        p.append(f"letter-spacing: 2.5 px after each letter of 'iiiiiiii' makes it {gained} px wider, not about "
                 f"7 x 2.5")
    gained = drawn(s["high"]).height - drawn(plain).height
    if gained < 100:
        p.append(f"line-height: 60 px lines in the body (whose last row has four) make the table {gained} px taller, "
                 f"not 100 or more")
    return p


@pytest.mark.invariant("TS-5")
def test_the_sample_shows_each_text_style_the_email_can_hold(win, qtbot, tmp_path):
    """background-color, color, font-family, font-size, font-weight, font-style, text-decoration (underline,
    line-through, and none over a wider scope's underline), letter-spacing (with a decimal) and line-height: each set
    on the body (or the table) shows in the sample, against the same table without it."""
    problems = text_problems(samples(win, qtbot, tmp_path / "text.yaml", TEXT))

    assert not problems, "\n".join(problems)


PLACES = {
    "plain": BASE,
    "right": with_(columns={"t": {"align": "right"}}),
    "centre": with_(columns={"t": {"align": "center"}}),
    "top": with_(body={"valign": "top"}),
    "bottom": with_(body={"valign": "bottom"}),
    "pad_top": with_(body={"padding_top": 30}),
    "pad_bottom": with_(body={"padding_bottom": 30}),
    "pad_left": with_(body={"padding_left": 30}),
    "pad_right": with_(body={"padding_right": 30}),
}


def place_problems(s: dict[str, Shown]) -> list[str]:
    p = []
    left = {n: ink(s[n], X).left for n in ("plain", "right", "centre")}
    right, centre = left["right"] - left["plain"], left["centre"] - left["plain"]
    if right < 20 or abs(centre - right / 2) > 2:
        p.append(f"text-align: 'x' in the column of wider texts moves {right} px right when aligned right and "
                 f"{centre} px when centred (right: 20 px or more; centred: half as far)")
    tops = {n: ink(s[n], X, rows_of=TALL).top for n in ("top", "plain", "bottom")}
    if not tops["top"] < tops["plain"] - 15 < tops["bottom"] - 30:
        p.append(f"vertical-align: 'x' beside a cell of four lines starts at y {tops} (top, middle, bottom: each "
                 f"lower than the one before by more than 15 px)")
    first = {n: ink(s[n], I8).top - drawn(s[n]).top for n in ("plain", "pad_top", "pad_bottom")}
    second = {n: ink(s[n], A4).top - drawn(s[n]).top for n in ("plain", "pad_bottom")}
    if not 18 <= first["pad_top"] - first["plain"] <= 32:
        p.append(f"padding-top: 30 px instead of 5 moves the first body row's text {first['pad_top'] - first['plain']}"
                 f" px down, not about 25")
    if not (18 <= second["pad_bottom"] - second["plain"] <= 32 and abs(first["pad_bottom"] - first["plain"]) <= 1):
        p.append(f"padding-bottom: 30 px instead of 5 moves the second body row's text "
                 f"{second['pad_bottom'] - second['plain']} px down (about 25) and the first's "
                 f"{first['pad_bottom'] - first['plain']} px (none)")
    inset = {n: ink(s[n], I8).left - drawn(s[n]).left for n in ("plain", "pad_left", "pad_right")}
    after = {n: ink(s[n], ONE).left - drawn(s[n]).left for n in ("plain", "pad_right")}
    if not 14 <= inset["pad_left"] - inset["plain"] <= 26:
        p.append(f"padding-left: 30 px instead of 10 moves the first column's text {inset['pad_left'] - inset['plain']}"
                 f" px right, not about 20")
    if not (14 <= after["pad_right"] - after["plain"] <= 26 and abs(inset["pad_right"] - inset["plain"]) <= 1):
        p.append(f"padding-right: 30 px instead of 10 moves the second column's text "
                 f"{after['pad_right'] - after['plain']} px right (about 20) and the first's "
                 f"{inset['pad_right'] - inset['plain']} px (none)")
    return p


@pytest.mark.invariant("TS-5")
def test_the_sample_shows_each_alignment_and_padding_the_email_can_hold(win, qtbot, tmp_path):
    """text-align (right, center, against left), vertical-align (top, bottom, against Taskloom's middle) and
    padding-top, -bottom, -left and -right: each moves the text in the sample as it moves it in the email."""
    problems = place_problems(samples(win, qtbot, tmp_path / "places.yaml", PLACES))

    assert not problems, "\n".join(problems)


NO_GRID = {"borders": "none"}
BORDERS = {
    "plain": BASE,
    "grid4": with_(table={"border": red_border(width=4)}),
    "unlined": with_(table=NO_GRID),
    "top": with_(table=NO_GRID, header={"border_top": red_border()}),
    "bottom": with_(table=NO_GRID, header={"border_bottom": red_border()}),
    "left": with_(table=NO_GRID, columns={"t": {"border_left": red_border()}}),
    "right": with_(table=NO_GRID, columns={"r": {"border_right": red_border()}}),
    "dashed": with_(table=NO_GRID, header={"border_bottom": red_border("dashed")}),
    "dotted": with_(table=NO_GRID, header={"border_bottom": red_border("dotted")}),
    "double": with_(table=NO_GRID, header={"border_bottom": red_border("double")}),
}


def border_problems(s: dict[str, Shown]) -> list[str]:
    p, plain = [], s["plain"]
    y = (s["grid4"].cells[I8][1] + s["grid4"].cells[I8][3]) // 2
    between = red(s["grid4"].image[y:y + 1, s["grid4"].cells[I8][2]:s["grid4"].cells[ONE][0]])[0]
    found = [n for _, n in runs(between)]
    if red(plain.image).any() or len(found) != 1 or not 3 <= found[0] <= 5:
        p.append(f"border-collapse and a border's width and colour: a 4 px red grid shows red lines {found} px wide "
                 f"between two cells of a row (one line, 4 px: the cells' borders collapse into one)")
    if len(grid_rows(plain)) < 3 or grid_rows(s["unlined"]):
        p.append(f"border none: Taskloom's grid shows {len(grid_rows(plain))} horizontal lines, none set shows "
                 f"{len(grid_rows(s['unlined']))} (none: 0)")
    sides = {n: bounds(red(s[n].image)) for n in ("top", "bottom", "left", "right")}
    head, first, last = s["top"].cells[HEAD], s["bottom"].cells[I8], s["right"].cells[RAW]
    flat = {n: 5 <= b.height <= 7 and b.width >= 10 * b.height for n, b in sides.items()}
    upright = {n: 5 <= b.width <= 7 and b.height >= 5 * b.width for n, b in sides.items()}
    where = {"top": flat["top"] and sides["top"].bottom < head[1],
             "bottom": flat["bottom"] and s["bottom"].cells[HEAD][3] < sides["bottom"].top
             and sides["bottom"].bottom < first[1],
             "left": upright["left"] and sides["left"].right < s["left"].cells[I8][0],
             "right": upright["right"] and sides["right"].left > last[2]}
    if not all(where.values()):
        p.append(f"border-top, -bottom, -left, -right: a 6 px red border on one side shows as "
                 f"{ {n: (b.left, b.top, b.width, b.height) for n, b in sides.items()} } (left, top, width, height), "
                 f"each where it should be (a flat line above or under the header, an upright one left or right of the "
                 f"columns): {where}")
    profile = {}
    for n in ("bottom", "dashed", "dotted", "double"):
        band = bounds(red(s[n].image)).mask
        along = band.any(axis=0) if band.size else np.zeros(0, bool)
        across = band.mean(axis=1) >= 0.5 if band.size else np.zeros(0, bool)
        profile[n] = {"cover": round(float(along.mean()), 2) if along.size else 0.0,
                      "dashes": [k for _, k in runs(along)], "lines": len(runs(across))}
    dash = float(np.median(profile["dashed"]["dashes"] or [0]))
    dot = float(np.median(profile["dotted"]["dashes"] or [0]))
    looks = {"solid": profile["bottom"]["cover"] >= 0.97 and profile["bottom"]["lines"] == 1,
             "dashed": len(profile["dashed"]["dashes"]) >= 3 and profile["dashed"]["cover"] <= 0.9,
             "dotted": len(profile["dotted"]["dashes"]) >= 3 and profile["dotted"]["cover"] <= 0.9
             and dot <= 0.6 * dash,
             "double": profile["double"]["cover"] >= 0.97 and profile["double"]["lines"] == 2}
    if not all(looks.values()):
        p.append(f"border styles: a 6 px red line under the header shows {profile} (cover: the share of its length "
                 f"drawn; dashes: each piece's length; lines: lines across its width), right for {looks}")
    return p


@pytest.mark.invariant("TS-5")
def test_the_sample_shows_each_border_the_email_can_hold(win, qtbot, tmp_path):
    """border-top, -right, -bottom and -left (each on its own side, in its width and colour), the four styles (solid,
    dashed with longer pieces than dotted, double as two lines), none, and border-collapse (one line between two
    cells, not two)."""
    problems = border_problems(samples(win, qtbot, tmp_path / "borders.yaml", BORDERS))

    assert not problems, "\n".join(problems)


SIZES = {
    "plain": BASE,
    "full": with_(table={"width": "full"}),
    "centred": with_(table={"position": "center"}),
    "wide": with_(columns={"t": {"width": 300}}),
    "touching": with_(table=NO_GRID, columns={"t": {"fill": GREEN}, "n": {"fill": BLUE}}),
}


def size_problems(s: dict[str, Shown]) -> list[str]:
    p, plain = [], s["plain"]
    page = plain.image.shape[1]
    fit, full, centred = drawn(plain), drawn(s["full"]), drawn(s["centred"])
    if not (abs(full.left - fit.left) <= 2 and abs((page - 1 - full.right) - full.left) <= 4
            and full.width >= fit.width + 50):
        p.append(f"table width=\"100%\": on a page {page} px wide the table runs from x {full.left} to {full.right} "
                 f"(fitting its text: {fit.left} to {fit.right}); it should span the page between equal margins")
    if not (abs((page - 1 - centred.right) - centred.left) <= 4 and centred.left >= fit.left + 20):
        p.append(f"table align=\"center\": on a page {page} px wide the table runs from x {centred.left} to "
                 f"{centred.right} (on the left: from {fit.left}); it should have equal margins")
    wide, natural = pitch(s["wide"], s["wide"].cells[I8][1] - 2), pitch(plain, plain.cells[I8][1] - 2)
    if wide is None or abs(wide - 300) > 2 or natural is None or natural >= 200:
        p.append(f"td width: the first column set 300 px wide is {wide} px from line to line (unset: {natural})")
    t = s["touching"]
    y, (x0, x1) = t.cells[I8][1] - 2, (t.cells[I8][0], t.cells[ONE][2])
    strip = t.image[y:y + 1, x0:x1 + 1]
    gaps = int((~(near(strip, GREEN) | near(strip, BLUE))).sum())
    row = near(t.image[y:y + 1], GREEN)[0]
    edge = runs(row)[0][0] if row.any() else 0
    outside = t.image[y:y + 1, max(edge - 4, 0):edge]
    framed = edge < 4 or not near(outside, paper(t)).all()
    if gaps or framed:
        p.append(f"table cellspacing=\"0\" border=\"0\": two filled cells side by side show {gaps} pixels of neither "
                 f"fill between them (0: they touch), and {'a frame' if framed else 'no frame'} at the table's left "
                 f"edge (none)")
    return p


@pytest.mark.invariant("TS-5")
def test_the_sample_shows_the_tables_and_columns_widths_and_placing_the_email_can_hold(win, qtbot, tmp_path):
    """The table's width="100%" (the page's width) and align="center" (equal margins), a cell's width (the column
    that wide), and cellspacing="0" with border="0" (cells that touch, no frame)."""
    problems = size_problems(samples(win, qtbot, tmp_path / "sizes.yaml", SIZES))

    assert not problems, "\n".join(problems)


CONTENT = {
    "plain": BASE,
    "narrow": with_(columns={"t": {"width": 60}}),
    "one_line": with_(columns={"t": {"width": 60, "wrap": "one_line"}}),
    "note": with_(first_rows=2),
    "empty": with_(empty_text="Nothing here"),
}


def content_problems(s: dict[str, Shown]) -> list[str]:
    p, plain = [], s["plain"]
    part, _, _ = region(plain, TALL)
    lines = len(runs(dark(part).any(axis=1)))
    if lines != 4:
        p.append(f"<br>: '1', '2', '3', '4' on lines of their own show as {lines} lines of text")
    heights = {n: ink(s[n], A4).height for n in ("plain", "narrow", "one_line")}
    if not (heights["narrow"] >= heights["plain"] + 12 and heights["one_line"] <= heights["plain"] + 2):
        p.append(f"&nbsp;: 'a a a a' in a column 60 px wide is {heights} px high (narrow: on two lines or more; "
                 f"one_line, its spaces kept on one line: as high as one line)")
    texts = (plain.texts.get(RAW), plain.texts.get((2, 2)))
    if texts != ("<i>", "&"):
        p.append(f"escaped text: '<i>' and '&' show as {texts}")
    note, bottom = s["note"], max(grid_rows(s["note"]) or [0])
    below = note.image[bottom + 2:]
    darkest = hex_of(below.reshape(-1, 3)[below.reshape(-1, 3).astype(int).sum(axis=1).argmin()]) if below.size \
        else "nothing"
    plain_below = plain.image[max(grid_rows(plain) or [0]) + 2:]
    if not (below.size and close(darkest, NOTE, 24) and not drawn_any(plain, plain_below)):
        p.append(f"the note under the table: only its first 2 rows shown, the darkest pixel under the table is "
                 f"{darkest} (the note's grey {NOTE}); every row shown, something is under the table: "
                 f"{drawn_any(plain, plain_below)}")
    empty = s["empty"]
    head_lines = lines_across(empty, empty.cells[HEAD][1] - 2)
    row_lines = lines_across(empty, empty.cells[I8][1] - 2) if I8 in empty.cells else []
    edges = [head_lines[0], head_lines[-1]] if head_lines else []
    if not (len(head_lines) == 4 and len(row_lines) == 2 and all(abs(a - b) <= 1 for a, b in zip(row_lines, edges))
            and empty.texts.get(I8) == "Nothing here" and ink(empty, I8).count):
        p.append(f"colspan: the empty table's row shows {empty.texts.get(I8)!r} with grid lines at x {row_lines} "
                 f"(the header row's at {head_lines}): one cell across the three columns, its lines at the table's "
                 f"two edges only")
    return p


def drawn_any(s: Shown, part: np.ndarray) -> bool:
    return bool(part.size) and bool((np.abs(part.astype(np.int16) - rgb(paper(s))).max(axis=2) > 24).any())


@pytest.mark.invariant("TS-5")
def test_the_sample_shows_each_kind_of_content_the_email_can_hold(win, qtbot, tmp_path):
    """<br> (a line break in a value), &nbsp; ("Keep on one line": the text stays on one line in a narrow column
    where it otherwise wraps), escaped text (shown as typed), colspan (an empty table's one cell across the columns)
    and the note under a table cut to its first rows, in its grey."""
    problems = content_problems(samples(win, qtbot, tmp_path / "content.yaml", CONTENT, empty=("empty",)))

    assert not problems, "\n".join(problems)


# --- rows 11 and 12: the sample holds the email's page --------------------------------------------------------------

NEGATIVE = BASIC.replace("1234, 2, 30, 4", "1234, -2, 30, 4")  # (EVERYTHING's currency column shows -2 in red)
STRIPED = "#dddddd"
CROSSINGS = {
    "column_on_stripes": {"stripes": {"fill": STRIPED}, "columns": {"Region": {"fill": "#ffeeaa"}}},
    "column_on_header": {"columns": {"Stores": {"fill": "#ffff00", "bold": False, "align": "center"}}},
    "rule_on_stripe": {"stripes": {"fill": STRIPED}, "columns": {"Stores": {"fill": "#ffff00"}},
                       "rules": [{"columns": ["Stores"], "kind": "equal_to", "a": -2, "fill": "#ff0000"}]},
    "nothing_set": {},
}


def mailing_flow(path: Path, stylizers: dict) -> Path:
    """Manual Start -> data (BASIC, with -2) -> each Stylizer -> its own Send Email, whose subject is its name."""
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table(NEGATIVE)}
    edges = ["manual.start -> data.after"]
    for name, config in stylizers.items():
        blocks[name] = stylizer(copy.deepcopy(config))
        blocks[f"mail_{name}"] = {**MAIL, "config": {**MAIL["config"], "subject": name}}
        edges += [f"data.table -> {name}.table", f"{name}.html -> mail_{name}.body"]
    return write_flow(path, blocks, edges)


def difference(name: str, shown: str, sent: str) -> str:
    at = next((i for i, (a, b) in enumerate(zip(shown, sent)) if a != b), min(len(shown), len(sent)))
    return (f"{name}: the sample's page and the email's differ from character {at}:\n"
            f"  sample: ...{shown[max(at - 200, 0):at + 200]!r}...\n"
            f"  email:  ...{sent[max(at - 200, 0):at + 200]!r}...")


def sample_and_email(win, qtbot, smtp, path: Path, stylizers: dict) -> list[str]:
    """Run the flow from the editor; then, Stylizer by Stylizer, whether its sample holds the email it sent."""
    tab = opened(win, mailing_flow(path, stylizers), select=None)
    run_now(win, qtbot, tab)
    assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
    sent = {m["subject"]: html_of(m) for m in smtp.messages}
    assert set(sent) == set(stylizers), f"emails sent: {sorted(sent)}"
    problems, before = [], None
    for name, config in stylizers.items():
        rows = 1 + min(config.get("first_rows", 4), 4)
        shown = show(win, tab, name, rows, before)
        before = shown.html
        email = QTextDocument()
        email.setDefaultFont(shown.font)
        email.setHtml(sent[name])
        if shown.html != email.toHtml():
            problems.append(difference(name, shown.html, email.toHtml()))
    clean(win)
    return problems


@pytest.mark.invariant("TS-5")
def test_with_every_look_setting_at_once_the_sample_holds_the_emails_page(env, smtp, win, qtbot):
    """Row 11 on the sample's side: every look setting of TS-2 at every scope at once (the look tests' EVERYTHING:
    typed and listed fonts, sizes and spacing at the ends of their ranges, every border style, a currency column with
    a negative in red, two rules, the first 3 rows and the note), run from the editor into Send Email: the Stylizer's
    sample holds the same page as the email."""
    problems = sample_and_email(win, qtbot, smtp, env.root / "everything.yaml", {"stylize": EVERYTHING})

    assert not problems, "\n".join(problems)


@pytest.mark.invariant("TS-5")
def test_where_scopes_cross_the_sample_holds_the_emails_page(env, smtp, win, qtbot):
    """Row 12 on the sample's side: a column's fill on a striped table; a column's fill, bold and alignment on its
    header cell; a rule on a striped row of a coloured column; nothing set anywhere (Taskloom's look). Run from the
    editor, each into its own Send Email: each Stylizer's sample holds the same page as its email."""
    problems = sample_and_email(win, qtbot, smtp, env.root / "crossings.yaml", CROSSINGS)

    assert not problems, "\n".join(problems)


# --- a rule that reads other rows: worked out on the rows the sample shows, and a note under it says so --------------

MARKED = "#abcdef"  # a fill no look of Taskloom's has
SIXTY = "table = pl.DataFrame({'n': range(1, 61)})"  # n 1 to 60: the sample shows n 1 to 50
HIGHEST = '"n" = (SELECT max("n") FROM shown)'  # the largest n, by a subquery (the rules' table is `shown`)
WINDOW = '"n" = max("n") OVER ()'  # the largest n, by a window


def sixty_rows(path: Path, rule: dict, mail: bool = False) -> Path:
    """Manual Start -> data (SIXTY) -> stylize, rule 1 being `rule` on n, filling MARKED (mail: -> Send Email)."""
    blocks = {"manual": {"type": "trigger.manual"}, "data": python_table(SIXTY),
              "stylize": stylizer({"rules": [{"columns": ["n"], **rule, "fill": MARKED}]})}
    edges = ["manual.start -> data.after", "data.table -> stylize.table"]
    if mail:
        blocks["mail"] = MAIL
        edges.append("stylize.html -> mail.body")
    return write_flow(path, blocks, edges)


def under_the_sample(win) -> str:
    """What Properties shows between the sample and the first group of the form under it (where "Showing the first 50
    rows" is), as one line."""
    view, panel = sample(win), body(win)
    top = view.mapTo(panel, QPoint(0, view.height())).y()
    end = min((y for y in (g.mapTo(panel, QPoint(0, 0)).y() for g in panel.findChildren(QGroupBox) if visible(g))
               if y >= top), default=math.inf)
    return " ".join(plain(t) for t in panel.findChildren(QLabel)
                    if visible(t) and plain(t) and top <= t.mapTo(panel, QPoint(0, 0)).y() < end)


def n_shown(win) -> list[str] | None:
    """The sample's n column, its header first (None: Properties shows no sample)."""
    try:
        return [r[0] for r in grid(win)]
    except AssertionError:
        return None


def marked(win) -> list[int] | None:
    """The n of each row of the sample whose n cell has rule 1's fill (None: Properties shows no sample)."""
    try:
        return [int(r[0]) for r, f in zip(grid(win)[1:], fills(win, "n")) if f == MARKED]
    except AssertionError:
        return None


def sample_of_sixty(win, tab):
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: [r[0] for r in g] == ["n", *map(str, range(1, FIRST + 1))],
                  f"the sample does not show n 1 to {FIRST}")


@pytest.mark.invariant("TS-5")
def test_a_subquery_written_by_hand_is_worked_out_on_the_rows_the_sample_shows_and_a_note_says_so(
        env, smtp, win, qtbot, monkeypatch):
    """TS-5's one exception: n holds 1 to 60; rule 1, written by hand, fills the cell of the largest n of the table
    (HIGHEST, a subquery). Run from the editor into Send Email: the email fills row 60 only. The Stylizer selected,
    its sample shows its first 50 rows, n 1 to 50, and fills row 50, the largest n of the rows it shows; under it, the
    note says the rule is worked out on the rows shown and the email may mark other rows."""
    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))  # (the `win` fixture's Taskloom folder)
    tab = opened(win, sixty_rows(env.root / "flow.yaml", {"kind": "sql", "sql": HIGHEST}, mail=True), select=None)
    run_now(win, qtbot, tab)
    assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
    assert len(smtp.messages) == 1, f"{len(smtp.messages)} emails sent"
    email = read(html_of(smtp.messages[0]))
    assert [c.text for c in email.column("n")] == [str(i) for i in range(1, 61)], email.texts()[:3]
    in_email = [i for i, c in enumerate(email.column("n"), 1) if c.style.get("background-color") == MARKED]
    assert in_email == [60], f"the email fills rows {in_email}"

    sample_of_sixty(win, tab)
    in_sample, under = marked(win), under_the_sample(win)
    clean(win)

    assert (in_sample, OTHER_ROWS in under) == ([FIRST], True), (
        f"of n 1 to {FIRST}, the sample fills {in_sample}, not [{FIRST}]; under it: {under!r}, not the note "
        f"{OTHER_ROWS!r}")


@pytest.mark.invariant("TS-5")
def test_a_window_written_by_hand_is_worked_out_on_the_rows_the_sample_shows_and_a_note_says_so(
        win, qtbot, tmp_path, monkeypatch):
    """As with a subquery, with a window: n holds 1 to 60; rule 1 is WINDOW (the largest n). After a run, the Stylizer
    selected, its sample shows n 1 to 50 and fills row 50, and the note shows under it."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    tab = opened(win, sixty_rows(tmp_path / "flow.yaml", {"kind": "sql", "sql": WINDOW}), select=None)
    run_now(win, qtbot, tab)

    sample_of_sixty(win, tab)
    in_sample, under = marked(win), under_the_sample(win)
    clean(win)

    assert (in_sample, OTHER_ROWS in under) == ([FIRST], True), (
        f"of n 1 to {FIRST}, the sample fills {in_sample}, not [{FIRST}]; under it: {under!r}, not the note "
        f"{OTHER_ROWS!r}")


@pytest.mark.invariant("TS-5")
@pytest.mark.parametrize("rule, filled", [({"kind": "sql", "sql": '"n" > 55'}, []),
                                          ({"kind": "above", "a": 45}, list(range(46, FIRST + 1)))],
                         ids=["written_by_hand", "picked"])
def test_a_rule_that_reads_only_its_own_row_shows_no_note(win, qtbot, tmp_path, monkeypatch, rule, filled):
    """n holds 1 to 60. A condition written by hand that reads only its own row ("n" > 55: none of n 1 to 50), or a
    picked one (n above 45: 46 to 50), gives the sample the email's answer on the rows it shows: the sample fills
    those, and under it shows only "Showing the first 50 rows", no note."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    tab = opened(win, sixty_rows(tmp_path / "flow.yaml", rule), select=None)
    run_now(win, qtbot, tab)

    sample_of_sixty(win, tab)
    in_sample, under = marked(win), under_the_sample(win)
    clean(win)

    assert (in_sample, under) == (filled, SHOWING), (
        f"of n 1 to {FIRST}, the sample fills {in_sample}, not {filled}; under it: {under!r}, not only {SHOWING!r}")


@pytest.mark.invariant("TS-4")
def test_with_a_rule_the_sample_still_reads_only_its_first_rows(win, qtbot, tmp_path, monkeypatch):
    """TS-4 with rules: the block before gives 1,000,000 rows, n 0 to 999,999; the Stylizer has rule 1, n above 44,
    and writes only the first 50 rows, so the run stays short. After the run, every row group of the table but the
    first is spoilt, so reading the whole table fails. The Stylizer selected, "All rows" is picked under Rows (the
    email would now hold every row, and its rules see them all): the sample still shows n 0 to 49 at once, rule 1
    filling 45 to 49, with "Showing the first 50 rows" under it and no error."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))  # (the `win` fixture's Taskloom folder)
    rule = {"columns": ["n"], "kind": "above", "a": 44, "fill": MARKED}
    blocks = {"manual": {"type": "trigger.manual"},
              "data": python_table("table = pl.DataFrame({'n': range(1_000_000)})"),
              "stylize": stylizer({"first_rows": FIRST, "rules": [rule]})}
    edges = ["manual.start -> data.after", "data.table -> stylize.table"]
    tab = opened(win, write_flow(tmp_path / "flow.yaml", blocks, edges), select=None)
    run_now(win, qtbot, tab)
    spoil_all_but_the_first_row_group(Path(tab.block_info["data"]["tables"]["table"]))
    first = ["n", *map(str, range(FIRST))]
    select_only(tab, "stylize")
    wait_for_grid(win, lambda g: [r[0] for r in g] == first, f"the sample does not show n 0 to {FIRST - 1}")

    choose(one(row(group(win, "Rows"), "Rows:"), QComboBox), "All rows")
    try:  # (the flow is changed: left unsaved, closing the window would ask)
        assert "first_rows" not in config_of(tab), config_of(tab)
        wait_for(lambda: n_shown(win) == first and marked(win) == list(range(45, FIRST)), QUICK,
                 lambda: f"the sample shows n {(n_shown(win) or [])[:4]}…, filling {marked(win)}; Properties says "
                         f"{said(win)[-500:]!r}")
        under = under_the_sample(win)
    finally:
        clean(win)

    assert under == SHOWING, f"under the sample: {under!r}"


# --- a number rule on a text column: the sample of an empty table says what the sample of one with rows says ----------

@pytest.mark.invariant("TS-3")
def test_a_number_rule_on_a_text_column_shows_its_error_with_an_empty_table_as_with_rows(win, qtbot, tmp_path):
    """TS-3 (a number rule on a column whose values are text fails, naming the rule and the column; a rule is checked
    on an empty table as on any other) in the editor's sample: two Stylizers with the same rules, rule 1 "t is not
    empty" and rule 2 "n is above 95", n holding text ("1", "2", ...); one takes DATA's 4 rows, the other an empty
    table of the same text columns. After Run now, the first selected: its sample shows its rows and Properties a line
    naming rule 2 and n. The second selected: its sample shows the header and "no rows", and Properties shows the same
    line naming rule 2."""
    rules = [{"columns": ["t"], "kind": "is_not_empty", "bold": True},
             {"columns": ["n"], "kind": "above", "a": 95, "fill": RED}]
    stylizers = {"rows": {"rules": rules}, "empty": {"rules": rules}}
    tab = opened(win, flow(tmp_path / "flow.yaml", stylizers, empty=("empty",)), select=None)
    run_now(win, qtbot, tab)
    texts, signs, before = {}, {}, None
    for name, rows in (("rows", 1 + BODY_ROWS), ("empty", 2)):
        before = show(win, tab, name, rows, before).html
        texts[name] = said(win)
        signs[name] = [line for line in texts[name].splitlines() if "rule 2" in line]
    clean(win)

    assert any('"n"' in line for line in signs["rows"]), (
        f"with 4 rows, Properties shows no line naming rule 2 on n: {texts['rows']!r}")
    assert signs["empty"] == signs["rows"], (
        f"with no rows, Properties shows {signs['empty']} of rule 2; with 4 rows, {signs['rows']}")
