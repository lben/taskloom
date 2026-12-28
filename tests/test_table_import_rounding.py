"""TS-12 (stage 8c): the width importing a look takes from a reference whose cells say a border's width between whole
pixels, in px, pt, em or rem (1.5px, 1.875pt, 0.1em, 0.1rem…), each side's or one for all four, with the borders apart
and collapsed.

Each page was drawn in Chromium 159 (headless Chrome, 800 x 400 px, at 100 %: a device pixel ratio of 1), each width
read from the computed style of the first header cell and the first body cell, and each screenshot compared with the
one of the same page saying the whole pixels. A border 1 px wide or more is drawn as wide as its whole pixels, its
fraction dropped (1.5px and 1.6px draw 1 px, 2.5px and 2.9px 2 px, 8.5px 8 px), never rounded up; one above 0 px and
below 1 px, 1 px. (At a device pixel ratio of 2 Chromium drops what is past a half pixel: 1.5px draws 1.5 px, which no
whole width is.) A padding or a border-spacing between whole pixels is drawn as said (1.5 px: the cells stand half a
pixel off from the page saying 1px, and from the one saying 2px), so no whole width is the one a browser draws, and
none of them is here. A border around the table alone is listed as not taken, its width never written.

The import is driven through look_import.read, look_import.look and Imported.over, the calls the Stylizer's "Import
look from file…" makes (editor/stylizer.py), as tests/test_table_import_faults_more.py drives it: the settings are what
it writes to the flow, its Not taken what it shows under "Not taken:". The width a table here has must be the one a
browser draws."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_table_import_faults_more import PADDED, imported, page  # noqa: E402

SIDES = ("top", "right", "bottom", "left")
APART = "th, td {{ border: {} solid #000000 }}"
COLLAPSED = "table {{ border-collapse: collapse }} th, td {{ border: {} solid #000000 }}"


def widths(found) -> dict:
    """The width of each side's border, top to left, the header's and the body's cells are written with: their own
    side's, else their own one for all four, else the whole table's side's, else its one for all four."""
    settings = found.settings
    table = settings.get("table", {})

    def side(scope: dict, name: str):
        line = next((s[k] for s in (scope, table) for k in (f"border_{name}", "border") if k in s), None)
        return line["width"] if isinstance(line, dict) else line

    return {scope: [side(settings.get(scope, {}), name) for name in SIDES] for scope in ("header", "body")}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, width, px", [
    *(pytest.param(APART, width, px, id=f"apart-{width}") for width, px in (
        ("1.5px", 1), ("1.6px", 1), ("2.5px", 2), ("2.9px", 2), ("3.5px", 3), ("1.125pt", 1), ("1.875pt", 2),
        ("2pt", 2), ("0.09375em", 1), ("0.1em", 1), ("0.15625em", 2), ("0.1rem", 1), ("0.15625rem", 2))),
    *(pytest.param(COLLAPSED, width, px, id=f"collapsed-{width}") for width, px in (
        ("1.5px", 1), ("2.9px", 2), ("1.875pt", 2), ("0.1em", 1), ("0.15625rem", 2))),
    pytest.param("th, td {{ font-size: 20px; border: {} solid #000000 }}", "0.09375em", 1,
                 id="apart-0.09375em-of-20px"),
])
def test_a_cells_border_width_between_whole_pixels_is_imported_as_the_whole_pixels_a_browser_draws(tmp_path, css,
                                                                                                    width, px):
    """The cells say border: <width> solid #000000, the table's borders apart or collapsed. Chromium draws each line
    as wide as the width's whole pixels (computed, and the same screenshot as the page saying them in px): 1.5px,
    1.6px, 1.125pt (1.5 px), 0.09375em and 0.1em of 16 px (1.5 and 1.6 px), 0.1rem (1.6 px) and 0.09375em of 20 px
    (1.875 px): 1 px; 2.5px, 2.9px, 1.875pt (2.5 px), 2pt (2.67 px), 0.15625em and 0.15625rem (2.5 px): 2 px; 3.5px:
    3 px. The header's and the body's four sides are written that wide, and no line of Not taken names the border."""
    found = imported(tmp_path, page(css.format(width) + PADDED))

    assert widths(found) == {"header": [px] * 4, "body": [px] * 4}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(("border ", "border-"))], found.not_taken


@pytest.mark.invariant("TS-12")
def test_each_sides_border_width_between_whole_pixels_is_imported_as_the_whole_pixels_a_browser_draws(tmp_path):
    """The cells say border-style: solid and border-width: 1.5px 2.5px 0.5px 3.6px. Chromium draws their lines 1 px
    at the top, 2 px at the right, 1 px at the bottom (more than 0 px and less than 1 px) and 3 px at the left
    (computed, and the same screenshot as the page saying border-width: 1px 2px 1px 3px). The header's and the body's
    sides are written that wide, and no line of Not taken names a border."""
    found = imported(tmp_path, page("th, td { border-style: solid; border-width: 1.5px 2.5px 0.5px 3.6px }" + PADDED))

    assert widths(found) == {"header": [1, 2, 1, 3], "body": [1, 2, 1, 3]}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(("border ", "border-"))], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("width", ["8.5px", "8.9px"])
def test_a_cells_border_width_past_8_px_a_browser_draws_8_px_wide_is_imported_as_8_px(tmp_path, width):
    """The cells say border: 8.5px (or 8.9px) solid #000000. Chromium draws their lines 8 px wide (computed, and the
    same screenshot as the page saying 8px), the widest a border here can be. The header's and the body's four sides
    are written 8 px wide, and no line of Not taken names the border (as width 9, not a whole number from 0 to 8)."""
    found = imported(tmp_path, page(APART.format(width) + PADDED))

    assert widths(found) == {"header": [8] * 4, "body": [8] * 4}, (found.settings, found.not_taken)
    assert not [what for what in found.not_taken if what.startswith(("border ", "border-"))], found.not_taken


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("css, width, px", [
    pytest.param("th, td {{ font-size: 100px; border: {} solid #000000 }}", "0.29em", 29, id="apart-0.29em"),
    pytest.param("th, td {{ font-size: 100px; border: {} solid #000000 }}", "0.57em", 57, id="apart-0.57em"),
    pytest.param("th, td {{ font-size: 100px; border: {} solid #000000 }}", "0.58em", 58, id="apart-0.58em"),
    pytest.param("table {{ border-collapse: collapse }} th, td {{ font-size: 100px; border: {} solid #000000 }}",
                 "0.29em", 29, id="collapsed-0.29em"),
    pytest.param("html {{ font-size: 100px }} th, td {{ border: {} solid #000000 }}", "0.29rem", 29,
                 id="apart-0.29rem"),
])
def test_a_border_width_of_a_whole_pixel_worked_out_from_a_font_size_is_that_pixel(tmp_path, css, width, px):
    """The cells say font-size: 100px (or the html does) and border: 0.29em, 0.57em or 0.58em (or 0.29rem) solid
    #000000, apart or collapsed: whole pixels a float works out a hair below (0.29 × 100 is 28.999…). Chromium draws
    the lines 29, 57 and 58 px wide (computed). The border is listed as that width, wider than a border here can be,
    not one pixel less."""
    found = imported(tmp_path, page(css.format(width) + PADDED))

    why = found.not_taken.get(f"border {width} solid #000000 on th, td", "")
    assert why.startswith(f"width: {px} "), found.not_taken
