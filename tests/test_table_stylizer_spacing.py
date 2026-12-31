"""The Table Stylizer's cells kept on one line and its space between cells, as the HTML it gives and the email made
from it say them to classic Outlook (stage 8c, TS-20 and TS-21 of docs/promises/table-stylizer.yaml).

Classic Outlook draws an email with Word, which reads the attributes `nowrap` (of a cell) and `cellspacing` (of a
table) and passes over the CSS `white-space: nowrap` and `border-spacing`: so these tests read the attributes, in both
the block's Html and the email Send Email sent, by parsing them (a flow file run as `taskloom run` runs it).

What the implementer must give:
- The flow file: `table: {cell_space: 4}`, a whole number of px from 0 to 20, 0 when it is not there.
- At 0 px, the HTML it gave before, byte for byte.
- With more: the table that holds the cells has cellspacing="<px>" and does not collapse its borders. Grid: a line on
  all four sides of each cell. Rows: a line under each cell (above the header row's too, as at 0 px), so it breaks
  where the cells are apart. None: no line. Outside: no line on any cell, and one element around them all with the line
  on its four sides: the table itself, or a table of one cell around it (cellpadding="0" cellspacing="0"), which then
  is what is centred or at full width."""

import re

import pytest

from tests.table_stylizer_output import document, outputs, python_table, stylizer, stylizer_flow, write_flow
from tests.test_template_styles import effective

SIDES = ("top", "right", "bottom", "left")
LINE = "1px solid #d5dce4"  # Taskloom's own border
DATA = "table = pl.DataFrame({'team': ['Ingest', 'Billing', 'Search'], 'runs': [12, 7, 30]})\n"
PATTERNS = ["grid", "rows", "outside", "none"]


# --- at 0 px: today's HTML -------------------------------------------------------------------------------------------

FONT = "font-family:Arial, Helvetica, sans-serif;font-size:13px;"
REST = "font-style:normal;text-decoration:none;letter-spacing:0px;"


def todays_cell(tag: str, text: str, align: str, fill: str, lines: tuple) -> str:
    """A cell as the Stylizer wrote it in 0.47.1; lines: whether its top, right, bottom and left have one."""
    header = tag == "th"
    borders = ";".join(f"border-{side}:{LINE if on else 'none'}" for side, on in zip(SIDES, lines))
    pad = 6 if header else 5
    return (f'<{tag} style="{f"background-color:{fill};" if fill else ""}color:{"#ffffff" if header else "#1c2530"};'
            f'{FONT}font-weight:{"bold" if header else "normal"};{REST}text-align:{align};vertical-align:middle;'
            f'padding-top:{pad}px;padding-right:10px;padding-bottom:{pad}px;padding-left:10px;'
            f'{borders}">{text}</{tag}>')


def todays_table(borders: str) -> str:
    """The Html of DATA's first two rows in 0.47.1 with nothing set but the borders."""
    rows = [("th", ("team", "runs"), "#2c5d8f"), ("td", ("Ingest", "12"), ""), ("td", ("Billing", "7"), "#f3f6f9")]
    lines = {"grid": lambda r, c: (True,) * 4, "rows": lambda r, c: (True, False, True, False),
             "outside": lambda r, c: (r == 0, c == 1, r == 2, c == 0), "none": lambda r, c: (False,) * 4}[borders]
    return ('<table cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse">' + "".join(
        "<tr>" + "".join(todays_cell(tag, text, ("left", "right")[c], fill, lines(r, c))
                         for c, text in enumerate(texts)) + "</tr>"
        for r, (tag, texts, fill) in enumerate(rows)) + "</table>")


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("borders", PATTERNS)
def test_a_flow_that_sets_no_space_between_cells_gives_the_html_it_gave_before_to_the_byte(env, smtp, borders):
    """A flow written before the setting was there, with each border pattern: the Html is what 0.47.1 gave."""
    code = DATA + "table = table.head(2)\n"
    html, _ = outputs(env, smtp, code, {"table": {"borders": borders}})
    assert html == todays_table(borders)


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("borders", PATTERNS)
def test_a_space_of_0_px_gives_the_html_of_a_flow_that_sets_none(env, smtp, borders):
    """The setting at 0 px, with every other part of a table (stripes, a rule, totals, a note, centred, full width)."""
    config = with_everything(borders)
    before, sent = outputs(env, smtp, DATA, config)
    assert outputs(env, smtp, DATA, spaced(config, 0)) == (before, sent)


# --- reading a table whose cells may be apart -------------------------------------------------------------------------

def spaced(config: dict, px: int) -> dict:
    return {**config, "table": {**config.get("table", {}), "cell_space": px}}


def with_everything(borders: str = "grid", **table) -> dict:
    """Every other part of a table whose look the space must leave as it is."""
    return {"table": {"borders": borders, "width": "full", "position": "center", **table},
            "columns": {"runs": {"padding_left": 20, "width": 90, "border_right": {
                "width": 3, "style": "dashed", "color": "#c00000"}}},
            "rules": [{"columns": ["runs"], "kind": "above", "a": 20, "fill": "#ffc7ce", "bold": True}],
            "totals_rows": [{"team": {"text": "Total"}, "runs": {"metric": "sum"}},
                            {"team": {"text": "Average"}, "runs": {"metric": "average"}}],
            "first_rows": 2}


def lines(element) -> dict:
    """{side: its line, "1px solid #d5dce4"} of the element's own style, for the sides that have one."""
    style, found = effective(element.attrs.get("style") or ""), {}
    for side in SIDES:
        width, kind, colour = (style.get(f"border-{side}-{part}") for part in ("width", "style", "color"))
        if kind not in (None, "none", "hidden") and width not in (None, "0", "0px"):
            found[side] = f"{width} {kind} {colour}"
    return found


class Table:
    """The Stylizer's table in its Html or in an email: `cells` (its rows' cells), `inner` (the table that holds them)
    and `around` (from the outermost of the Stylizer's elements around the cells to `inner`, the rows left out)."""

    def __init__(self, html: str):
        root = document(html)
        own = [t for t in root.all("table") if "data-css-inline" not in t.attrs]  # (not the email's own layout)
        holding = [t for t in own if any(c.tag == "th" for tr in rows_of(t) for c in tr.all("th", "td"))]
        assert own and holding, f"no table with a header row: {html[:500]}"
        self.inner, self.around = holding[-1], []
        at = self.inner
        while at is not own[0].parent:
            self.around.insert(0, at)
            at = at.parent
        self.around = [e for e in self.around if e.tag in ("table", "td", "div")]
        self.cells = [[c for c in tr.children if not isinstance(c, str)] for tr in rows_of(self.inner)]


def rows_of(table) -> list:
    """The table's own rows (not those of a table in it)."""
    held = [c for c in table.children if not isinstance(c, str)]
    return [tr for c in held for tr in ([c] if c.tag == "tr" else [r for r in c.children if not isinstance(r, str)])
            if tr.tag == "tr"]


def both(env, smtp, code: str, config: dict) -> list[tuple[str, Table]]:
    html, email = outputs(env, smtp, code, config)
    return [("the block's Html", Table(html)), ("the email", Table(email))]


def is_apart(where: str, table: Table, px: int):
    """The cells stand px apart as Word reads it, and as a browser does."""
    assert table.inner.attrs.get("cellspacing") == str(px), (
        f"{where}: Outlook puts the cells {table.inner.attrs.get('cellspacing')} px apart (its cellspacing), not {px}")
    style = effective(table.inner.attrs.get("style") or "")
    assert style.get("border-collapse") != "collapse", f"{where}: collapsed borders take the space away: {style}"
    assert style.get("border-spacing", f"{px}px") in (f"{px}px", f"{px}px {px}px"), f"{where}: {style}"


def lines_of(table: Table) -> list[list[dict]]:
    return [[lines(cell) for cell in row] for row in table.cells]


# --- TS-21: cells apart ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("px", [1, 20])
@pytest.mark.parametrize("borders", ["grid", "rows", "none"])
def test_cells_apart_stand_that_far_apart_in_outlook_each_with_its_own_lines(env, smtp, borders, px):
    """Space between cells at 1 and at 20 px. Grid: each cell has its own border, on four sides. Rows: a line under
    each cell of each row (and above the header row), none at its sides, so the line breaks where the cells are apart,
    and none above a body cell, which would show as a second line. None: no line at all."""
    wanted = {"grid": lambda r: set(SIDES), "rows": lambda r: {"top", "bottom"} if r == 0 else {"bottom"},
              "none": lambda r: set()}[borders]
    for where, table in both(env, smtp, DATA, spaced({"table": {"borders": borders}}, px)):
        is_apart(where, table, px)
        shown = lines_of(table)
        assert len(shown) == 4 and all(len(row) == 2 for row in shown), shown
        for r, row in enumerate(shown):
            for cell in row:
                assert cell == {side: LINE for side in cell} and set(cell) == wanted(r), f"{where}, row {r}: {shown}"
        assert [lines(e) for e in table.around] == [{} for _ in table.around], f"{where}: a line around the table"


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("px", [1, 20])
def test_cells_apart_with_borders_outside_only_have_one_unbroken_line_around_the_table(env, smtp, px):
    """Outside: a cell's own line would break where the cells are apart, so no cell has one; one element around them
    all has the line on its four sides."""
    for where, table in both(env, smtp, DATA, spaced({"table": {"borders": "outside"}}, px)):
        is_apart(where, table, px)
        assert lines_of(table) == [[{}, {}]] * 4, f"{where}: a cell has a line of its own: {lines_of(table)}"
        around = [found for found in map(lines, table.around) if found]
        assert around == [dict.fromkeys(SIDES, LINE)], f"{where}: around the cells: {around}"
        for outer in [e for e in table.around if e.tag == "table" and e is not table.inner]:
            assert [outer.attrs.get(a) for a in ("cellpadding", "cellspacing")] == ["0", "0"], (
                f"{where}: the line stands away from the cells: {outer.attrs}")


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("borders", PATTERNS)
def test_the_line_above_the_totals_breaks_between_cells_apart_as_the_rows_lines_do(env, smtp, borders):
    """Two totals rows, cells 4 px apart: the line above them (twice as wide as the border) is each cell's own, on the
    first totals row only, whatever the borders; the other lines stay the pattern's."""
    config = {"table": {"borders": borders}, "totals_rows": [{"runs": {"metric": "sum"}},
                                                                  {"runs": {"metric": "count"}}]}
    own = {"grid": dict.fromkeys(SIDES, LINE), "rows": {"bottom": LINE}, "outside": {}, "none": {}}[borders]
    for where, table in both(env, smtp, DATA, spaced(config, 4)):
        is_apart(where, table, 4)
        shown = lines_of(table)
        assert len(shown) == 6, shown
        assert shown[4] == [{**own, "top": "2px solid #d5dce4"}] * 2, f"{where}: the first totals row: {shown[4]}"
        assert shown[1:4] + shown[5:] == [[own, own]] * 4, f"{where}: {shown}"


def looks(table: Table) -> list[list[tuple]]:
    """Each cell but its lines: its tag, text, attributes and style."""
    return [[(cell.tag, cell.text, {k: v for k, v in cell.attrs.items() if k != "style"},
              {k: v for k, v in effective(cell.attrs.get("style") or "").items() if not k.startswith("border-")})
             for cell in row] for row in table.cells]


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("borders", PATTERNS)
def test_stripes_rules_sizes_and_the_tables_place_keep_their_meaning_with_cells_apart(env, smtp, borders):
    """A table with stripes, a rule's fill, a column's width and padding, totals and a note, centred and at full width,
    its cells 4 px apart: every cell has the fill, text, font, padding and width it has at 0 px, a border set for one
    column stays that column's, and the outermost of its elements is what is centred and 100% wide."""
    config = with_everything(borders)
    together = [table for _, table in both(env, smtp, DATA, config)]
    for (where, apart), before in zip(both(env, smtp, DATA, spaced(config, 4)), together):
        is_apart(where, apart, 4)
        assert looks(apart) == looks(before), f"{where}: a cell's look changed with the space"
        assert "#ffc7ce" not in str(looks(apart)[1]) and len(apart.cells) == 5, looks(apart)
        for row in apart.cells[1:3]:
            assert lines(row[1]).get("right") == "3px dashed #c00000", f"{where}: {lines(row[1])}"
        outermost = apart.around[0]
        assert outermost.attrs.get("align") == "center", f"{where}: not centred: {outermost.attrs}"
        assert [t.attrs.get("width") for t in apart.around if t.tag == "table"] == ["100%"] * sum(
            t.tag == "table" for t in apart.around), f"{where}: not at full width"


@pytest.mark.invariant("TS-21")
def test_a_rules_fill_and_the_stripes_show_on_cells_apart(env, smtp):
    """All rows shown: the rule fills the 30 (above 20) and every second row is striped, at 0 px and at 4 px."""
    config = {"rules": [{"columns": ["runs"], "kind": "above", "a": 20, "fill": "#ffc7ce"}]}
    for where, table in both(env, smtp, DATA, spaced(config, 4)):
        is_apart(where, table, 4)
        fills = [[effective(c.attrs["style"]).get("background-color") for c in row] for row in table.cells[1:]]
        assert fills == [[None, None], ["#f3f6f9", "#f3f6f9"], [None, "#ffc7ce"]], f"{where}: {fills}"


@pytest.mark.invariant("TS-21")
def test_the_emails_plain_text_is_the_same_with_the_line_around_cells_apart(env, smtp):
    """What a reader without HTML gets: the same lines at 0 px and with cells apart and one line around them."""
    for px in (0, 4):
        outputs(env, smtp, DATA, spaced({"table": {"borders": "outside"}}, px) if px else {"table": {
            "borders": "outside"}})
    before, apart = (m.get_body(preferencelist=("plain",)).get_content() for m in smtp.messages)
    assert "Ingest" in before and apart == before


@pytest.mark.invariant("TS-21")
@pytest.mark.parametrize("value, valid", [(0, True), (20, True), (21, False), (-1, False), (1.5, False),
                                          ("wide", False), (True, False)])
def test_validate_takes_a_space_from_0_to_20_px_and_names_the_setting_of_any_other(env, value, valid):
    """The flow file typed by hand: a whole number of px from 0 to 20 is taken; anything else is refused in a line that
    names the setting, the value as the file has it (true, not Python's True) and what it may be."""
    path = write_flow(env.root / "flow.yaml", {"data": python_table(DATA), "stylize": stylizer(
        {"table": {"cell_space": value}})}, ["data.table -> stylize.table"])
    checked = env.taskloom("validate", path)
    said = checked.stdout + checked.stderr
    assert (checked.returncode == 0) == valid, said
    if not valid:
        in_file = "true" if value is True else str(value)
        assert "cell_space" in said and in_file in said and re.search(r"0 to 20|0 and 20", said), said


# --- TS-20: a cell kept on one line -----------------------------------------------------------------------------------

LONG = ("table = pl.DataFrame({'pct': ['first quarter of the year', 'two\\nlines', 'year-to-date total'],"
        " 'note': ['a text that may wrap'] * 3})\n")


@pytest.mark.invariant("TS-20")
@pytest.mark.parametrize("table, width", [({}, {"width": 40}), ({}, {}), ({"width": "full"}, {}),
                                          ({"width": "full"}, {"width": 40})],
                         ids=["a-width-less-than-its-text", "no-width", "a-full-width-table",
                              "a-full-width-table-and-a-narrow-width"])
def test_a_column_kept_on_one_line_says_so_to_outlook_in_its_header_and_every_cell(env, smtp, table, width):
    """A column set to one line, its header two words with a hyphen (Word may break a line at a hyphen as at a space):
    its header, body and totals cells each have the `nowrap` attribute, which Word reads, and their text has no line
    break left (a line break in a value shows as a space); the other column's cells may wrap and have none."""
    config = {"table": table, "columns": {"pct": {"header": "Success-rate %", "wrap": "one_line", **width}},
              "totals_rows": [{"pct": {"text": "All the\nteams"}}]}
    for where, shown in both(env, smtp, LONG, config):
        texts = [row[0].text.replace("\xa0", " ").strip() for row in shown.cells]
        assert texts == ["Success-rate %", "first quarter of the year", "two lines", "year-to-date total",
                         "All the teams"], f"{where}: {texts}"
        one_line = [["nowrap" in cell.attrs for cell in row] for row in shown.cells]
        assert one_line == [[True, False]] * 5, f"{where}: the cells with nowrap, row by row: {one_line}"


@pytest.mark.invariant("TS-20")
def test_a_column_that_may_wrap_says_nothing_of_one_line(env, smtp):
    """A column set to wrap, one never set and one with only a Width: no cell has nowrap."""
    config = {"columns": {"pct": {"wrap": "wrap", "width": 40}, "note": {"width": 60}}}
    for where, shown in both(env, smtp, LONG, config):
        assert not [c.attrs for row in shown.cells for c in row if "nowrap" in c.attrs], where


@pytest.mark.invariant("TS-20")
@pytest.mark.invariant("TS-21")
def test_the_flow_of_these_tests_is_the_one_a_user_runs(env, smtp):
    """`taskloom run` of the flow file with a one-line column and cells 4 px apart: it ends well and sends the email."""
    config = spaced({"columns": {"pct": {"wrap": "one_line"}}}, 4)
    ended = env.taskloom("run", stylizer_flow(env, LONG, config))
    assert ended.returncode == 0, ended.stdout + ended.stderr
    shown = Table(smtp.messages[0].get_body(preferencelist=("html",)).get_content())
    is_apart("the email", shown, 4)
    assert all("nowrap" in row[0].attrs for row in shown.cells)
