"""How a page is drawn in Data preview, to the point and word for word (docs/promises/run-values.yaml, HP-1 and HP-2):
the grey box in a picture's place (its words, size, line and colours), a page's own colours and those it has when it
gives none, its links in the dark theme, what comes after a <link>, half a character, and where you scrolled to.

Through real runs in the real editor, as tests/test_data_preview_html.py, whose helpers these tests use: a click on the
block on the canvas, and the page as it is on screen, as pixels or as its words."""

import numpy as np
import pytest

pytest.importorskip("PySide6")

from tests.test_data_preview_html import (PAGE, TEXT, coloured, drawn_words, flow_of, giving,  # noqa: E402
                                          look_at, page_of, press, ran, reads, shows)
from tests.test_table_stylizer_sample import picture  # noqa: E402
from tests.test_theme import as_found, choose  # noqa: E402

assert as_found and drawn_words  # (fixtures these tests use)

WIDE, HIGH = 360, 72


def ink_of(drawn: np.ndarray) -> np.ndarray:
    """The smallest part of the page (`drawn`) that holds all that is not white."""
    ys, xs = np.where((drawn != 255).any(axis=2))
    return drawn[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


@pytest.mark.invariant("HP-2")
def test_the_box_of_a_picture_says_word_for_word_what_stands_there(win, qtbot, tmp_path, drawn_words):
    """Pages with a picture of a file, of a web server by http and by https, and with a chart as an HTML Template puts
    it in an email. The box says that the picture is not opened; that it is not fetched, with the server's name; or that
    the email shows the chart there."""
    places = {"file": "banner.png", "http": "http://127.0.0.1/a.png", "https": "HTTPS://localhost/a.png",
              "chart": "cid:chart_1"}
    tab = ran(win, qtbot, flow_of(tmp_path / "boxes.yaml", giving(
        {name: f'<img src="{at}" width="{WIDE}" height="{HIGH}">' for name, at in places.items()})))
    said = {}
    for block in places:
        look_at(win, qtbot, tab, block)
        drawn_words.clear()
        assert shows(win) == PAGE and picture(page_of(win)).size
        said[block] = {words for words in drawn_words if not words.isdigit()}  # (those number the code's lines)
    assert said == {"file": {"Picture, not opened"},
                    "http": {"Picture from the internet, not fetched\n127.0.0.1"},
                    "https": {"Picture from the internet, not fetched\nlocalhost"},
                    "chart": {"Chart or picture\nThe email shows it here"}}


@pytest.mark.invariant("HP-2")
def test_the_box_is_as_big_as_the_picture_to_the_point_with_a_thin_grey_line_and_its_words_in_the_middle(
        win, qtbot, tmp_path):
    """A page that is only a picture of 360 by 72: the box is 360 by 72, not a point more or less. Its line, one point
    wide and of one grey, goes all around; inside it is a lighter grey; its words are in the middle, and not black. A
    picture of one point, as newsletters have to count who opens them, has no box: a point is all it takes."""
    tab = ran(win, qtbot, flow_of(tmp_path / "box.yaml", giving({
        "box": f'<img src="banner.png" width="{WIDE}" height="{HIGH}">',
        "point": '<p>Hi<img src="https://127.0.0.1/opened.gif" width="1" height="1"></p>'})))
    look_at(win, qtbot, tab, "box")
    assert shows(win) == PAGE
    box = ink_of(picture(page_of(win))).astype(int)
    assert box.shape[:2] == (HIGH, WIDE)
    around, inside = (np.unique(np.concatenate([part[0], part[-1], part[:, 0], part[:, -1]]), axis=0)
                      for part in (box, box[1:-1, 1:-1]))
    assert (len(around), len(inside)) == (1, 1), f"the line {around}, inside it {inside}"
    line, fill = around[0], inside[0]
    assert np.ptp(line) <= 16 and np.ptp(fill) <= 16 and 96 < line.mean() < fill.mean() < 245, f"{line}, {fill}"
    assert box.max(axis=2).min() > 64, f"the darkest point: {box.reshape(-1, 3)[box.max(axis=2).argmin()]}"
    ys, xs = np.where((box[1:-1, 1:-1] != fill).any(axis=2))  # (the words)
    middle = (xs.min() + xs.max()) / 2 + 1, (ys.min() + ys.max()) / 2 + 1
    assert np.abs(np.subtract(middle, ((WIDE - 1) / 2, (HIGH - 1) / 2))).max() <= 6, f"the words' middle: {middle}"

    look_at(win, qtbot, tab, "point")
    assert shows(win) == PAGE
    assert (picture(page_of(win)) == line).all(axis=2).sum() <= 4


@pytest.mark.invariant("HP-1")
def test_all_the_words_of_a_page_show_also_after_a_link_tag_and_half_a_character(win, qtbot, tmp_path):
    """A page with a <link> and a <LINK> between its words shows them all and nothing else; one with half an emoji, as a
    text cut in its middle has, shows its other words; <P> closed by </p> is a page. A <p> closed only in the comment
    before it is not: it shows as text."""
    given = {"links": '<p>Before</p><link rel="stylesheet" href="a.css"><p>After</p><LINK REL="icon" HREF="b.ico">'
                      "<p>Last</p>",
             "half": "<p>Late \ud83d orders</p>", "capital": "<P>Late: 3</p> orders",
             "comment": "<!-- was </p> --><p> is a tag"}
    tab = ran(win, qtbot, flow_of(tmp_path / "words.yaml", giving(given)))
    found = {}
    for block in given:
        look_at(win, qtbot, tab, block)
        found[block] = shows(win), reads(win).split()
    assert found.pop("half") in [(PAGE, ["Late", sign, "orders"]) for sign in ("?", "\ufffd")]
    assert found == {"links": (PAGE, ["Before", "After", "Last"]), "capital": (PAGE, ["Late:", "3", "orders"]),
                     "comment": (TEXT, given["comment"].split())}


@pytest.mark.invariant("HP-1")
def test_a_whole_page_keeps_its_own_colours_and_has_an_emails_where_it_gives_none(win, qtbot, tmp_path):
    """A whole page whose body is red shows red words; one that gives no colour shows them in the dark blue-grey that
    a piece of a page has, not in black. A link is the blue that reads well on white, also in the dark
    theme, once you clicked another block and came back."""
    tab = ran(win, qtbot, flow_of(tmp_path / "colours.yaml", giving({
        "red": '<html><body style="color: #a00000"><h1>Late orders</h1></body></html>',
        "whole": "<html><body><h1>Late orders</h1></body></html>", "piece": "<h1>Late orders</h1>",
        "link": '<h1><a href="https://127.0.0.1/orders">Late orders</a></h1>'})))

    def drawn(block: str) -> np.ndarray:
        look_at(win, qtbot, tab, block)
        assert shows(win) == PAGE
        return picture(page_of(win))

    def darkest(block: str) -> list[int]:
        points = drawn(block).reshape(-1, 3).astype(int)
        return points[points.sum(axis=1).argmin()].tolist()

    assert coloured(drawn("red"), "#a00000") > 40
    assert darkest("whole") == darkest("piece") != [0, 0, 0]
    blue = pytest.approx([0x0b, 0x57, 0xd0], abs=8)  # (the darkest points of its thick letters are of its own colour)
    assert darkest("link") == blue
    choose(win, "Dark")
    assert darkest("piece") == darkest("whole") and darkest("link") == blue


@pytest.mark.invariant("HP-1")
def test_a_page_stays_where_you_scrolled_to_when_you_press_page_or_click_its_block_again(win, qtbot, tmp_path):
    """You scroll down a long page, press Page, which is on already, then click the block again, which is selected
    already: the page stays where it was."""
    tab = ran(win, qtbot, flow_of(tmp_path / "long.yaml", giving(
        {"long": "".join(f"<p>Order {n}</p>" for n in range(300))})))
    look_at(win, qtbot, tab, "long")
    bar = page_of(win).verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    at = bar.value()
    press(win, PAGE)
    pressed = bar.value()
    look_at(win, qtbot, tab, "long")
    assert (pressed, bar.value()) == (at, at) and at > 500
