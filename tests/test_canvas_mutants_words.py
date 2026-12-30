"""What the editor says and shows about a text, an arrow and a Box, word for word, where the tests of the promises
(tests/test_shapes.py) only look for a part of it: the list of blocks and its cards, Properties, and what it says of a
flow file written wrongly by hand; and the ends of what is right there. Through the real editor window, with mouse and
key events."""

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QTextDocument  # noqa: E402
from PySide6.QtGui import Qt as QtOfText  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QLabel  # noqa: E402

from taskloom.config import Home  # noqa: E402
from taskloom.editor.window import MainWindow  # noqa: E402
from tests.test_canvas_hand_and_view import ADD_TEXT, AsItWas, at_spot, on_canvas  # noqa: E402
from tests.test_paths_editor_editing import GREET_BLOCK, field  # noqa: E402
from tests.test_shapes import (arrow, box, by_hand, click, grab, help_card, one_step, orders, put, row,  # noqa: E402
                               select, set_look, show, the_shape, whole, with_notes, yard)
from tests.test_typed_values_editor import context_menu, settle  # noqa: E402

TEXT = {"text": "Nightly orders", "x": 400, "y": 260}
FROM_ARROW = "-100,000 to 100,000"


def read(label: QLabel) -> str:
    """The words of `label` as you read them: text that only looks like markup stays as it is."""
    text = label.text()
    if label.textFormat() == Qt.PlainText or label.textFormat() == Qt.AutoText and not QtOfText.mightBeRichText(text):
        return text
    document = QTextDocument()
    document.setHtml(text)
    return document.toPlainText()


def in_properties(win) -> list[str]:
    """The texts that Properties shows, from top to bottom."""
    labels = [label for label in win.properties.widget().findChildren(QLabel) if label.isVisible()]
    return [read(label) for label in sorted(labels, key=lambda label: label.mapToGlobal(QPoint()).y())]


# --- the list of blocks -----------------------------------------------------------------------------------------------

CARDS = {"Text": ["A title or remark on the canvas, to explain the flow. It does not run.",
                  "Double-click it on the canvas to write in it; Properties has its style and font."],
         "Arrow": ["An arrow on the canvas, to point at something. It does not run.",
                   "Drag its ends on the canvas; Properties has its heads, colour and thickness."],
         "Box": ["A frame on the canvas, to go around some blocks. It does not run.",
                 "Drag its corners on the canvas, or its frame to move it with what is wholly inside; Properties has "
                 "its colour and thickness."]}


@pytest.mark.invariant("DR-1")
def test_the_cards_of_text_arrow_and_box_in_full(win):
    """Rest the mouse on Text, Arrow and Box in the list of blocks: the card says these words and no others."""
    for title, lines in CARDS.items():
        assert help_card(win, title) == [title, *lines]


def folders(win) -> list:
    tree = win.palette_panel.tree
    return [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]


def painted_square(win, folder) -> tuple[set[str], int]:
    """The colour that is most in the picture of the group's row, left of its name, and how many px wide it is."""
    tree = win.palette_panel.tree
    tree.scrollToItem(folder)
    settle()
    rect = tree.visualItemRect(folder)
    image = tree.viewport().grab(rect.adjusted(0, 0, 40 - rect.width(), 0)).toImage().convertToFormat(
        QImage.Format_RGB32)
    pixels = np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), image.bytesPerLine() // 4)
    middle = pixels[image.height() // 2]
    colours, counts = np.unique(middle[middle != middle[0]], return_counts=True)
    most = colours[counts.argmax()]
    return QColor(int(most)).name(), round(int(counts.max()) / image.devicePixelRatio())


@pytest.mark.invariant("DR-1")
def test_the_groups_of_the_list_are_bold_with_a_square_of_their_colour_and_their_blocks_in_order(win, qtbot):
    """The list of blocks, with a block of your own: each group's name is bold, with a square of the group's colour
    before it, all of one size: grey-blue for Annotations, brown for the blocks of your own. The blocks of each group
    are in the order of their names, and each can be selected, with a click and with the arrow keys."""
    blocks = win.home.root / "blocks"
    blocks.mkdir(parents=True, exist_ok=True)
    (blocks / "greet.py").write_text(GREET_BLOCK, encoding="utf-8")
    mine = MainWindow(Home(win.home.root))  # it finds your blocks when it starts
    qtbot.addWidget(mine)
    mine.show()
    settle()
    tree = mine.palette_panel.tree
    squares = {}
    for folder in folders(mine):
        name = folder.text(0).split("  (")[0]
        assert folder.font(0).bold(), f"the group {name} is not bold"
        assert folder.icon(0).actualSize(QSize(64, 64)) == QSize(12, 12), f"the group {name}"
        squares[name], width = painted_square(mine, folder)
        assert width == 10, f"the square of {name} is {width} px wide"  # (1 px of the 12 is free at each side)
        titles = [folder.child(i).text(0) for i in range(folder.childCount())]
        assert titles == sorted(titles) or name == "Annotations", f"the group {name}"
    assert squares["Annotations"] == "#9aa5b1" and squares["User Created"] == "#b0563a"
    assert len(set(squares.values())) == len(squares), squares

    for title in ("Greet", "Text", "Arrow", "Box"):
        item = row(mine, title)
        tree.scrollToItem(item)
        settle()
        QTest.mouseClick(tree.viewport(), Qt.LeftButton, Qt.NoModifier, tree.visualItemRect(item).center())
        assert tree.selectedItems() == [item], f"a click on {title}"
    for title in ("Arrow", "Text"):
        QTest.keyClick(tree, Qt.Key_Up)
        assert [item.text(0) for item in tree.selectedItems()] == [title], "the arrow key"


# --- put there --------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("title, note", [("Text", {"text": "Text", "x": 420, "y": 260}),
                                         ("Arrow", arrow(340, 260, 160, 0)), ("Box", box(300, 180, 240, 160))])
def test_what_you_drop_on_the_canvas_is_in_the_flow_file_where_you_dropped_it(win, tmp_path, title, note):
    """Drag Text, Arrow and Box from the list onto a spot of the canvas: a text that says Text starts there, an arrow
    and a Box of the usual size have their middle there."""
    tab = show(win, orders(tmp_path), percent=100)
    before = whole(win, tab)
    put(win, tab, title, QPointF(420, 260))
    after = one_step(win, tab, before, title)
    assert list(after["notes"].values()) == [note] and after["blocks"] == before["blocks"]


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("where", ["the canvas", "a Loop"])
def test_add_text_here_puts_the_text_where_you_right_clicked(win, qtbot, tmp_path, where):
    """Right-click the empty canvas near a corner of the view (a Loop, beside its block) and choose Add text here: the
    text starts where you right-clicked."""
    tab = show(win, yard(tmp_path, "nightly.yaml", {}))
    before = whole(win, tab)["notes"]
    spot = QPointF(130, 560) if where == "the canvas" else QPointF(230, 440)
    context_menu(qtbot, win, tab, on_canvas(tab, spot), ADD_TEXT)
    settle()
    (text,) = (note for name, note in whole(win, tab)["notes"].items() if name not in before)
    assert at_spot(tab, text, spot)


# --- Properties -------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("note, heading", [
    (TEXT, "Text\non the canvas, for titles and remarks; it does not run"),
    (arrow(300, 180, 160, 60), "Arrow\non the canvas, to point at something; it does not run"),
    (box(300, 180, 240, 160), "Box\non the canvas, to go around some blocks; it does not run")], ids=str)
def test_the_heading_of_properties_says_what_a_text_an_arrow_or_a_box_is(win, tmp_path, note, heading):
    """Click a text, an arrow or a Box: Properties begins with what it is, what it is for, and that it does not run."""
    tab = show(win, orders(tmp_path, {"note_1": note}))
    click(tab, QPointF(410, 272) if "text" in note else grab(note))
    assert in_properties(win)[0] == heading


def colour_said(win) -> tuple[str, str | None, str]:
    """What the button of the row Colour shows: the words on it, the colour of its square (None: it has none), and what
    a screen reader says of it."""
    button = field(win, "Colour")
    square = button.icon().pixmap(14, 14).toImage().pixelColor(7, 7)
    return button.text(), square.name() if square.alpha() else None, button.accessibleName()


@pytest.mark.invariant("DR-1")
def test_properties_shows_the_look_that_the_flow_file_has(win, tmp_path):
    """Click arrows with looks of their own: Properties shows each one's heads, its colour by its name (its code if it
    has none, As the texts if none is set) with a square of it, its thickness in px and whether it is dashed. The tick
    Dashed is under the other fields, with no name before it."""
    looks = {"note_1": arrow(300, 160, 200, 0, heads="both", color="#ff8c00", thickness=4, dashed=True),
             "note_2": arrow(300, 220, 200, 0, heads="none", color="#FF8C00", thickness=20),
             "note_3": arrow(300, 280, 200, 0, color="#12ab9F"),
             "note_4": arrow(300, 340, 200, 0)}
    shown = {"note_1": ("Both ends", "Orange", "#ff8c00", "4 px", True),
             "note_2": ("None (a line)", "Orange", "#ff8c00", "20 px", False),
             "note_3": ("One end", "#12ab9F", "#12ab9f", "2 px", False),
             "note_4": ("One end", "As the texts", None, "2 px", False)}
    tab = show(win, orders(tmp_path, looks))
    before = AsItWas(win, tab)
    for name, (heads, colour, square, thickness, dashed) in shown.items():
        select(win, tab, looks[name])
        assert field(win, "Heads").currentText() == heads, name
        assert colour_said(win) == (colour, square, "Colour"), name
        assert field(win, "Thickness").text() == thickness, name
        (tick,) = [b for b in win.properties.widget().findChildren(QCheckBox) if b.text() == "Dashed"]
        assert tick.isChecked() is dashed, name
        assert tick.mapToGlobal(QPoint()).x() == field(win, "Thickness").mapToGlobal(QPoint()).x(), name
        assert {text for text in in_properties(win)[1:] if text} == {"Heads", "Colour", "Thickness"}, name
    before.check("clicks on them")


@pytest.mark.invariant("DR-1")
def test_a_colour_picked_for_an_arrow_is_shown_and_back_to_taskloom_unsets_it(win, tmp_path):
    """An arrow that the flow file has in orange: pick blue for it, then Back to…: the button says so each time."""
    note = arrow(300, 180, 200, 0, color="#ff8c00")
    tab = show(win, orders(tmp_path, {"note_1": note}))
    select(win, tab, note)
    for value, said in (("#0070c0", ("Blue", "#0070c0", "Colour")), (None, ("As the texts", None, "Colour"))):
        set_look(win, "Colour", value)
        assert colour_said(win) == said
        assert the_shape(win, tab).get("color") == value


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("thickness", ["2", "1000", "3"])
def test_going_through_the_field_thickness_changes_nothing(win, tmp_path, thickness):
    """Click an arrow whose thickness the flow file has (the usual one, a wrong one, another), click into the field
    Thickness and press Enter, then leave it: the flow file is as it was, and there is nothing to undo."""
    tab = show(win, by_hand(tmp_path, "nightly.yaml", ["shape: arrow", "x: 420", "y: 260", f"thickness: {thickness}"]))
    before = AsItWas(win, tab)
    click(tab, QPointF(480, 260))
    number = field(win, "Thickness")
    number.setFocus()
    QTest.keyClick(number, Qt.Key_Return)
    number.clearFocus()
    settle()
    before.check("the field Thickness")


# --- what is written wrongly by hand ----------------------------------------------------------------------------------

UNTIL_LINE, UNTIL_BOX = "until then this line is not used", "until then a Box is drawn"
IN_FULL = [  # (the shape, its line as someone writes it, what the red line says)
    ("box", "x: left", f"In the flow file, x is 'left'. It must be a number of pixels from {FROM_ARROW}; {UNTIL_LINE}. "
                       "Write it like x: 120"),
    ("box", "width: -5", "In the flow file, width is -5. It must be a number of pixels from 0 to 100,000; "
                         f"{UNTIL_LINE}. Write it like width: 240"),
    ("arrow", "color:", "In the flow file, color has nothing after it. It must be a colour: # and six digits or "
                        f"letters a to f, in quotes (without them, # starts a comment); {UNTIL_LINE}. "
                        "Write it like color: '#ff8c00'"),
    ("box", "color: <b>red</b>", "In the flow file, color is '<b>red</b>'. It must be a colour: # and six digits or "
                                 f"letters a to f, in quotes (without them, # starts a comment); {UNTIL_LINE}. "
                                 "Write it like color: '#ff8c00'"),
    ("box", "shape: ellipse", f"In the flow file, shape is 'ellipse'. It must be arrow or box; {UNTIL_BOX}. "
                              "Write it like shape: box"),
    ("arrow", "thickness: 21\n    heads: two",
     f"In the flow file, heads is 'two'. It must be one, both or none; {UNTIL_LINE}. Write it like heads: both\n"
     f"In the flow file, thickness is 21. It must be a whole number of pixels from 1 to 20; {UNTIL_LINE}. "
     "Write it like thickness: 3")]


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("kind, line, said", IN_FULL, ids=[line.replace("\n    ", ", ") for _, line, _ in IN_FULL])
def test_the_red_line_says_what_is_wrong_in_the_flow_file_and_how_to_write_it(win, tmp_path, kind, line, said):
    """Click a shape with a line written wrongly by hand, or two: Properties says what the file has there, what it must
    be, what happens until then and how to write it, a line of text for each; all of it can be read, nothing sticks out
    of Properties."""
    size = {"width": 240, "height": 160} if kind == "box" else {"width": 160, "height": 0}
    keys = {"shape": kind, "x": 420, "y": 260, **size}
    keys.pop(line.split(":")[0], None)
    tab = show(win, by_hand(tmp_path, "nightly.yaml", [f"{key}: {value}" for key, value in keys.items()] + [line]))
    (shape,) = tab.scene.note_items.values()
    click(tab, shape.pos() + QPointF(30, 0))
    red = win.properties.error
    assert red.isVisible() and read(red) == said
    assert red.width() <= win.properties.viewport().width() and red.height() >= red.heightForWidth(red.width()) > 0


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("line", ["x: 100000", "y: -100000", "width: 100000", "height: 0", "thickness: 1",
                                  "thickness: 20"])
def test_the_largest_and_the_smallest_that_are_right_are_not_wrong(win, tmp_path, line):
    """Write the ends of what the red line says is right for a Box, and select it: it has no red line."""
    keys = {"shape": "box", "x": 420, "y": 260, "width": 240, "height": 160}
    keys.pop(line.split(":")[0], None)
    tab = show(win, by_hand(tmp_path, "nightly.yaml", [f"{key}: {value}" for key, value in keys.items()] + [line]))
    (shape,) = tab.scene.note_items.values()
    shape.setSelected(True)  # (it may be far out of view)
    settle()
    assert in_properties(win)[0].startswith("Box\n")
    assert not win.properties.error.isVisible(), read(win.properties.error)


SHAPE = "{shape: box, x: 120, y: 200, width: 240, height: 160}"
NO_NOTES = [
    ("notes: box\n", "In the flow file, notes is 'box'. No text or shape in it is drawn, and it stays in the file as "
                     f"it is. Give each one a name, like notes: {{note_1: {SHAPE}}}"),
    ("notes:\n  title: box\n", "In the flow file, title (under notes) is 'box'. That is no text or shape, so it is not "
                               f"drawn, and it stays in the file as it is. Write it like title: {SHAPE}")]


@pytest.mark.invariant("DR-1")
@pytest.mark.parametrize("notes, said", NO_NOTES, ids=["notes: box", "title: box"])
def test_the_log_says_what_notes_has_and_how_to_write_it(win, tmp_path, notes, said):
    """Open a flow whose `notes` have only a word, or a word for one of them: the Log says these words. Where nothing
    can be put under `notes`, the status bar says the same as you put an Arrow on the canvas."""
    tab = show(win, with_notes(tmp_path, notes))
    assert said in win.log.text.toPlainText()
    if notes == "notes: box\n":
        win.statusBar().clearMessage()
        put(win, tab, "Arrow", None)
        assert win.statusBar().currentMessage() == said
