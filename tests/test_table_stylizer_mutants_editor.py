"""The Table Stylizer's colour list, its Space between cells and Padding rows, and the outline of cells set apart, as a
user sees them (stage 8c, gate 6, mutation survivors of taskloom/editor/stylizer.py): TS-18 (the colour list of
mockup 5: its groups, its patches, the colour set ringed, and lists let go when Properties is built again), TS-21
(the words "Space between cells" before their box; the outline round cells that stand apart), TS-23 (the Padding
row's words) and TS-11 (the outline of what is selected).

Driven through the real editor window as tests/test_table_stylizer_fixes.py drives it, with its helpers. The colour
list is the approved mockup's picture 5 (notes/stages/stage-08c-mockup): "Colours", "Soft fills, and the dark text
colour that goes with each" and "Taskloom's own" in grey over their colours, three to a row, each name beside its
patch, a bold "Aa" in the dark text colour on each soft fill, the colour set ringed in blue. The Padding row's words
are the guide's: one number for every side, else "mixed" with each side's value beside it."""

import gc
import os
import re

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QLabel, QSpinBox,  # noqa: E402
                               QToolButton)

from tests.test_paths_editor_editing import clean, settle  # noqa: E402
from tests.test_table_look import this_computer  # noqa: E402
from tests.test_table_stylizer_clicks import (click_sample, more, on_text, ran, selects, set_scope,  # noqa: E402
                                              text_span)
from tests.test_table_stylizer_editor import (QUICK, config_of, data_table, enter, group, offered_colours,  # noqa: E402
                                              one, plain, row, sample, table_code, table_settings, visible,
                                              wait_for)
from tests.test_table_stylizer_fixes import DATA, sides  # noqa: E402
from tests.test_table_stylizer_import import open_flow  # noqa: E402
from tests.test_table_stylizer_mut_e import blue_box, outlined, shown  # noqa: E402
from tests.test_table_stylizer_sample import dark, runs  # noqa: E402

assert this_computer  # (a fixture these tests use: it runs by itself, the Taskloom folder a made-up one)

GROUPS = {"Colours": ["Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Black", "Grey", "White"],
          "Soft fills, and the dark text colour that goes with each": [
              "Light red", "Light amber", "Light green", "Dark red", "Dark amber", "Dark green"],
          "Taskloom's own": ["Ink", "Header blue", "Grey line", "Stripe grey"]}  # mockup 5, top to bottom
SOFT = {"Light red": ("#ffc7ce", "#9c0006"), "Light amber": ("#ffeb9c", "#9c5700"),
        "Light green": ("#c6efce", "#006100")}  # each soft fill and the dark text colour that goes with it
FRAME = "#808080"  # the grey round each patch
OUTLINE = "#2f6fde"  # the blue ring of the colour set, as the selection's outline
NEAR = 3  # px: the outline's 2 px line drawn on a cell's 1 px edge


# --- pictures as numbers ----------------------------------------------------------------------------------------------

def rgba(image: QImage) -> np.ndarray:
    """The picture as height x width x (red, green, blue, alpha)."""
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes()).reshape(h, image.bytesPerLine())
    return rows[:, :w * 4].reshape(h, w, 4).astype(np.int16)


def code(colour) -> np.ndarray:
    return np.array([int(colour[k:k + 2], 16) for k in (1, 3, 5)], np.int16) if isinstance(colour, str) else colour


def apart_from(part: np.ndarray, colour) -> np.ndarray:
    """How far each pixel's colour is from `colour` (0 to 255, the channel furthest off)."""
    return np.abs(part[..., :3] - code(colour)).max(axis=2)


# --- the colour list, open --------------------------------------------------------------------------------------------

def rect_in(listed, widget) -> QRect:
    return QRect(widget.mapTo(listed, QPoint(0, 0)), widget.size())


def open_list(fill: QAbstractButton) -> dict:
    """Click the colour button, as a user does; while its list is open, what it shows: its picture, its group names
    (text, place, the list's own grey of hints), and each colour (name, place, its button's patch on a screen of 2
    pixels per px). The list is closed after."""
    seen = {}

    def look():
        listed = QApplication.activePopupWidget()
        if listed is not None:
            seen["picture"] = rgba(listed.grab().toImage())
            names = [w for w in listed.findChildren(QLabel) if visible(w) and plain(w)]
            seen["names"] = sorted(((plain(w), rect_in(listed, w), listed.palette().color(QPalette.PlaceholderText))
                                    for w in names), key=lambda name: name[1].top())
            seen["colours"] = {name: (rect_in(listed, item), item.icon().pixmap(QSize(36, 26), 2.0).toImage(),
                                      item.hasFocus() or item.underMouse())
                               for name, _, item in offered_colours(fill) if isinstance(item, QToolButton)}
        while (still := QApplication.activePopupWidget()) is not None:
            still.close()

    QTimer.singleShot(200, look)
    QTest.mouseClick(fill, Qt.LeftButton)
    QTest.qWait(400)  # (a list that opens without waiting inside the click)
    settle()
    assert seen, "clicking the button opened no list"
    return seen


def grey_names(seen) -> list[str]:
    """Each group name not drawn in the placeholder grey of the list's hints (as the mockup's, lighter than text). The
    ink is each of red, green and blue where it is furthest from the background: where fontconfig asks for subpixel
    antialiasing (Linux CI), a pixel's red, green and blue each cover a letter's edge apart, so no one pixel need show
    the pen's colour in full."""
    found = []
    for text, rect, grey in seen["names"]:
        part = seen["picture"][rect.top():rect.bottom() + 1, rect.left():rect.right() + 1, :3].reshape(-1, 3)
        colours, counts = np.unique(part, axis=0, return_counts=True)
        background = colours[counts.argmax()]
        ink = part[np.abs(part - background).argmax(axis=0), [0, 1, 2]]
        alpha = grey.alphaF()
        wanted = np.array([grey.red(), grey.green(), grey.blue()]) * alpha + background * (1 - alpha)
        if np.abs(ink - wanted).max() > 24:
            found.append(f"{text!r} is drawn in {ink.tolist()}, not the hints' grey {wanted.round().tolist()}")
    return found


def placed(seen) -> list[str]:
    """What is out of place: each group name at the list's left edge over its own colours, the colours three to a
    row in the agreed order, their columns lined up."""
    found, names, colours = [], seen["names"], seen["colours"]
    if [text for text, _, _ in names] != list(GROUPS):
        return [f"the list's group names read {[text for text, _, _ in names]}, not {list(GROUPS)}"]
    above = 0
    for (text, label, _), (_, wanted) in zip(names, GROUPS.items()):
        at = [colours[name][0] for name in wanted]
        if label.top() < above or label.bottom() >= at[0].top() or label.left() != at[0].left():
            found.append(f"{text!r} is at {label.getRect()}, not at the left edge between the colours above "
                         f"(down to {above}) and its first colour at {at[0].getRect()}")
        for i, (name, rect) in enumerate(zip(wanted, at)):
            first, before = at[i - i % 3], at[i - 1] if i % 3 else None
            down = rect.top() == first.top() and (i < 3 or rect.top() > at[i - 3].bottom())
            across = rect.left() == at[i % 3].left() and (before is None or rect.left() > before.right())
            if not (down and across):
                found.append(f"{name} is at {rect.getRect()}: not place {i % 3 + 1} of row {i // 3 + 1} of {text!r}")
        above = max(rect.bottom() for rect in at)
    return found


def drawn(seen) -> list[str]:
    """Each colour whose name is not drawn beside its patch, or that is drawn in a button's frame while the mouse is
    not on it."""
    found, picture = [], seen["picture"]
    colours, counts = np.unique(picture[..., :3].reshape(-1, 3), axis=0, return_counts=True)
    background = colours[counts.argmax()]
    for name, (rect, _, pointed) in seen["colours"].items():
        part = picture[rect.top():rect.bottom() + 1, rect.left():rect.right() + 1]
        if not (apart_from(part[:, 36 + 8:], background) > 100).any():
            found.append(f"{name}: nothing written beside its patch")
        ring = np.concatenate([part[0], part[-1], part[:, 0], part[:, -1]])
        if not pointed and (apart_from(ring[None], background)[0] > 6).mean() > 0.05:
            found.append(f"{name}: a frame is drawn round it")
    return found


# --- a patch ----------------------------------------------------------------------------------------------------------

def patch_box(patch: np.ndarray) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of the patch's box: what is drawn, less the blue ring."""
    ys, xs = np.nonzero((patch[..., 3] > 200) & (apart_from(patch, OUTLINE) > 24))
    assert len(xs), "the patch is empty"
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def ink_of(patch: np.ndarray, box, fill: str) -> np.ndarray:
    """The pixels inside the box, well within its frame, that are not the fill: what is written on it."""
    x0, y0, x1, y1 = box
    return apart_from(patch[y0 + 5:y1 - 4, x0 + 5:x1 - 4], fill) > 40


def aa_written(box, fill: str, text: str, size: tuple[int, int]) -> np.ndarray:
    """What "Aa" in the window's own font, bold, in `text`'s colour, in the middle of the box, makes of it."""
    picture = QPixmap(*size)
    picture.setDevicePixelRatio(2)
    picture.fill(Qt.transparent)
    x0, y0, x1, y1 = box
    rect = QRectF(x0 / 2, y0 / 2, (x1 + 1 - x0) / 2, (y1 + 1 - y0) / 2)
    painter = QPainter(picture)
    painter.fillRect(rect, QColor(fill))
    font = QFont(QApplication.font())
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor(text))
    painter.drawText(rect, Qt.AlignCenter, "Aa")
    painter.end()
    return ink_of(rgba(picture.toImage()), box, fill)


def overlap(a: np.ndarray, b: np.ndarray, reach: int = 2) -> float:
    """How much the two pictures' ink is the same (1: all of it), moved by up to `reach` pixels either way."""
    best = 0.0
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            moved = np.roll(np.roll(b, dy, 0), dx, 1)
            best = max(best, float((a & moved).sum() / max((a | moved).sum(), 1)))
    return best


def patch_faults(name: str, colour: str, image: QImage, chosen: bool) -> list[str]:
    """What is wrong with the colour's patch: a box of the colour in a grey frame, nothing round it but the blue ring
    if it is the colour set, and on a soft fill a bold "Aa" in the middle in its dark text colour."""
    patch, found = rgba(image), []
    box = patch_box(patch)
    x0, y0, x1, y1 = box
    edges = {"left": patch[y0 + 2:y1 - 1, x0], "right": patch[y0 + 2:y1 - 1, x1], "top": patch[y0, x0 + 2:x1 - 1],
             "bottom": patch[y1, x0 + 2:x1 - 1]}
    found += [f"{name}: its {side} edge is not the grey frame" for side, edge in edges.items()
              if (apart_from(edge[None], FRAME)[0] <= 8).mean() < 0.9]
    ring = (patch[..., 3] > 200) & (apart_from(patch, OUTLINE) <= 24)
    beyond = {"left": ring[:, :x0].sum(), "right": ring[:, x1 + 1:].sum(), "top": ring[:y0].sum(),
              "bottom": ring[y1 + 1:].sum()}
    if chosen != (min(beyond.values()) >= 20) or (not chosen and ring.any()):
        found.append(f"{name}: the colour set is {'not ' if chosen else ''}this, and its blue ring has {beyond}")
    ink = ink_of(patch, box, colour)
    if name not in SOFT:
        return found + ([f"{name}: {ink.sum()} pixels of its box are not {colour}"] if ink.any() else [])
    text = SOFT[name][1]
    inside = patch[y0 + 5:y1 - 4, x0 + 5:x1 - 4]
    far = apart_from(inside, colour)
    darkest = inside[np.unravel_index(far.argmax(), far.shape)][:3]
    if not ink.any() or np.abs(darkest - code(text)).max() > 24:
        return found + [f"{name}: what is written on it is {darkest.tolist()}, not its dark text {text}"]
    same = overlap(aa_written(box, colour, text, (patch.shape[1], patch.shape[0])), ink)
    return found + ([f"{name}: what is written is not a bold Aa in the middle ({same:.2f} the same)"]
                    if same < 0.8 else [])


@pytest.mark.invariant("TS-18")
def test_the_colour_list_shows_its_groups_and_patches_as_agreed_with_the_colour_set_ringed(win, tmp_path):
    """The header row filled red, its Fill clicked: the list that opens shows "Colours", the soft fills' line and
    "Taskloom's own" in the grey of hints, at the list's left edge, each over its own colours; the colours three to a
    row in the agreed order, their columns lined up, each name written beside its patch, no button frame round one
    the mouse is not on. Each patch is its colour in a grey frame; only Red's has the blue ring of the colour set;
    each soft fill shows a bold "Aa" in the middle, in the dark text colour that goes with it."""
    open_flow(win, tmp_path, {"header": {"fill": "#ff0000"}})
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    codes = {name: colour for name, colour, _ in offered_colours(fill)}
    seen = open_list(fill)
    assert set(seen["colours"]) >= {name for names in GROUPS.values() for name in names}, sorted(seen["colours"])
    found = grey_names(seen) + placed(seen) + drawn(seen)
    for name, (_, image, _) in seen["colours"].items():
        found += patch_faults(name, codes[name], image, name == "Red")
    assert not found, f"{len(found)} things differ from the agreed list:\n" + "\n".join(found)


def lists_kept(win) -> int:
    """How many colour lists the editor holds outside its window (a closed list is a window of its own): once what
    was deleted is gone."""
    for _ in range(3):
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        gc.collect()
    return sum(1 for w in QApplication.topLevelWidgets() if w is not win and any(
        re.fullmatch(r"#[0-9a-f]{6}", b.toolTip()) for b in w.findChildren(QToolButton)))


@pytest.mark.invariant("TS-18")
def test_the_colour_lists_of_the_form_before_a_change_are_let_go(win, tmp_path):
    """Each change builds Properties again. The colour lists of the form it replaces are let go with it: after four
    changes the editor holds no more colour lists than before them, so a long while spent on a table does not take
    more and more memory."""
    tab = open_flow(win, tmp_path)
    try:
        before = lists_kept(win)
        buttons = [b for b in group(win, "Table settings").findChildren(QToolButton) if visible(b) and b.menu()]
        assert before >= len(buttons) >= 4, f"the test's form: {before} colour lists, {len(buttons)} colour buttons"
        for size in (15, 16, 17, 18):
            enter(one(table_settings(win, "Font:"), QSpinBox), size)
        assert config_of(tab)["table"] == {"size": 18}, config_of(tab)
        assert lists_kept(win) == before, f"{lists_kept(win)} colour lists after four changes, {before} before"
    finally:
        clean(win)


# --- TS-21: the words "Space between cells" ---------------------------------------------------------------------------

def space_line(root, field_of: str) -> list[str]:
    """What is wrong with the line of "Space between cells" in `root`: its words stand right before its box, at the
    left of the fields column (where the field of the row `field_of` starts), with no word in the labels' column."""
    box = one([b for b in root.findChildren(QSpinBox) if b.accessibleName() == "Space between cells"], QSpinBox)
    at = rect_in(root, box)
    words = sorted((w for w in root.findChildren(QLabel) if visible(w) and plain(w)
                    and rect_in(root, w).right() < at.left() and rect_in(root, w).top() <= at.center().y()
                    <= rect_in(root, w).bottom()), key=lambda w: rect_in(root, w).left())
    column = min(rect_in(root, w).left() for w in row(root, field_of) if visible(w))
    if [plain(w) for w in words] != ["Space between cells"]:
        return [f"the box's line reads {[plain(w) for w in words]}, not 'Space between cells' alone"]
    left, right = rect_in(root, words[0]).left(), rect_in(root, words[0]).right()
    return ([] if left == column and at.left() - right <= 12 else
            [f"the words span {left} to {right} px; the fields start at {column}, the box at {at.left()}"])


@pytest.mark.invariant("TS-21")
def test_space_between_cells_is_written_right_before_its_box_lined_up_with_the_fields(win, qtbot, tmp_path):
    """Table settings, and More… of the whole table: the words "Space between cells" stand right before its number
    box, starting where the fields above start (the border's in Table settings, the padding's in More…), with no
    word in the labels' column beside them."""
    ran(win, qtbot, tmp_path, DATA)
    try:
        found = space_line(group(win, "Table settings"), "Borders:")
        click_sample(win, on_text("runs", 1))
        selects(win, ["runs"], "a click on the column runs")
        set_scope(win, "The whole table")
        found += [f"in More…, {fault}" for fault in space_line(more(win), "Padding:")]
        assert not found, "\n".join(found)
    finally:
        clean(win)


# --- TS-23: the Padding row's words -----------------------------------------------------------------------------------

def padding_row(win) -> tuple[str, str]:
    """What the Padding row's number box shows, and the words beside it as they are drawn."""
    shown_now = [w for w in dict.fromkeys(table_settings(win, "Padding:")) if visible(w)]
    return one(shown_now, QAbstractSpinBox).text(), " ".join(plain(w) for w in shown_now if isinstance(w, QLabel))


@pytest.mark.invariant("TS-23")
@pytest.mark.parametrize("table, wanted", [
    (sides(7, 7, 7, 7), ("7 px", "every side")),
    (sides(7, 7.0, 7, 7), ("7 px", "every side")),
    (sides(1, 2, 3, 4), ("mixed", "The sides differ: top 1 px, right 2 px, bottom 3 px, left 4 px. A number typed "
                                  "here sets all four.")),
    (sides("<b>9</b>", 2, 3, 4), ("mixed", "The sides differ: top <b>9</b> px, right 2 px, bottom 3 px, left 4 px. "
                                           "A number typed here sets all four."))],
    ids=["equal", "equal-one-written-7.0", "all-four-different", "typed-by-hand-as-a-tag"])
def test_the_padding_row_says_every_side_or_mixed_with_each_sides_value(win, tmp_path, table, wanted):
    """Four sides of 7 px: the box reads 7 px, then "every side", also when the right side is written 7.0 in the flow.
    Sides of 1, 2, 3 and 4: the box reads "mixed", then the sentence that names each side's value and says what a
    number typed there does. A value typed by hand into the flow as "<b>9</b>" shows as it was written, not as bold
    9."""
    open_flow(win, tmp_path, {"table": table})
    assert padding_row(win) == wanted, f"the row reads {padding_row(win)}"


@pytest.mark.invariant("TS-23")
def test_the_padding_sentence_takes_the_room_beside_the_box(win, tmp_path):
    """Sides of 1, 2, 3 and 4 px, Properties made 1000 px wide: the sentence about them reads on one line beside the
    box, not wrapped in a narrow column with the rest of the row empty."""
    open_flow(win, tmp_path, {"table": sides(1, 2, 3, 4)})
    win.resize(1900, 1000)
    win.resizeDocks([win.inspector], [1000], Qt.Horizontal)
    settle()
    said = one([w for w in table_settings(win, "Padding:") if visible(w) and isinstance(w, QLabel)], QLabel)
    needs, room = said.fontMetrics().horizontalAdvance(said.text()), said.parentWidget().width() - said.x()
    assert room > needs + 20, f"the test's Properties: {room} px beside the box, the sentence {needs} px long"
    assert said.width() >= needs, f"the sentence is wrapped in {said.width()} px; one line takes {needs} px"


# --- TS-21 and TS-11: the outline round cells that stand apart --------------------------------------------------------

def dark_runs(line: np.ndarray) -> list[int]:
    """Where each run of dark pixels along the line starts."""
    return [start for start, _ in runs(dark(line[None])[0])]


@pytest.mark.invariant("TS-21")
@pytest.mark.invariant("TS-11")
def test_with_cells_8_px_apart_the_outline_goes_round_the_selected_cells_only(win, qtbot, tmp_path):
    """A black grid whose cells stand 8 px apart, a header and one row: the middle column's outline ends at its own
    cells' right side, not in the space after them nor in the next column; the last column's reaches its cells'
    right side; the header row's ends at the header cells' bottom, not in the space under them nor in the row."""
    line = {"width": 1, "style": "solid", "color": "#000000"}
    code_one = table_code({"team": ["Ingest"], "region": ["north"], "status": ["OK"]})
    ran(win, qtbot, tmp_path, code_one, {"table": {"borders": "grid", "cell_space": 8, "border": line},
                                         "header": {"fill": "#ffffff", "color": "#000000"}})
    try:
        view, table = sample(win), data_table(win)
        image, ratio = shown(win)
        y = round((text_span(view, table, 0, 0)[0].bottom() + 2) * ratio)  # (under the header's text, in its padding)
        x = round((text_span(view, table, 0, 0)[0].left() - 4) * ratio)  # (beside the text, in the cell's padding)
        across, down = [k / ratio for k in dark_runs(image[y])], [k / ratio for k in dark_runs(image[:, x])]
        assert len(across) == 6 and len(down) == 4, f"the test's grid: lines across {across}, down {down}"
        click_sample(win, on_text("region", 1))
        selects(win, ["region"], "a click on region")
        middle = outlined(win, "region selected")[2]
        click_sample(win, on_text("status", 1))
        selects(win, ["status"], "a click on status")
        wait_for(lambda: blue_box(win) is not None and blue_box(win)[0] > across[3], QUICK, "status is not outlined")
        last = blue_box(win)[2]
        set_scope(win, "The header row")
        wait_for(lambda: blue_box(win) is not None and blue_box(win)[0] < across[1], QUICK,
                 "the header row is not outlined")
        header = blue_box(win)[3]
    finally:
        clean(win)
    assert abs(middle - across[3]) <= NEAR, f"region's outline ends at {middle}, its cells at {across[3]}"
    assert abs(last - across[5]) <= NEAR, f"status's outline ends at {last}, its cells at {across[5]}"
    assert abs(header - down[1]) <= NEAR, f"the header row's outline ends at {header}, its cells at {down[1]}"
