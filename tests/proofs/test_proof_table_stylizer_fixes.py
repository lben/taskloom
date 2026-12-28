"""Proof (0.48.0): the Table Stylizer's fixes asked after 0.47.1. Red in the lists of colours is red, a column's More…
opens right under the list of columns, and a header kept on one line says so to Outlook; then cells that stand apart,
each with its own borders, taken from a reference or set in Table settings. The mockup's pictures 5 to 8, approved on
2026-12-20 (approved/table-stylizer/8c-…), are shown beside the real panel. See README.md here."""

import copy
import re

import yaml
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QComboBox

from proofs.test_proof_failure_inputs import open_flow
from proofs.test_proof_html_template_formatting import click_block
from proofs.test_proof_table_stylizer import (WANTED, approved, down_to, email_picture, flow_of, on_the_list, run_now,
                                              save, shows_rows, side_by_side, whole_sample, without_above)
from tests.table_stylizer_output import html_of, read
from tests.test_table_stylizer_clicks import more_choose, panels, text_span
from tests.test_table_stylizer_editor import (QUICK, choose, config_of, data_table, enter, fill_of, grid, group,
                                              look_as_found, more_for, offered_colours, one, row, sample,
                                              settle, table_settings, wait_for)
from tests.test_table_stylizer_editor import said as props_said
from tests.test_table_stylizer_fixes import SIDES, apart, right_under_the_list, space_box
from tests.test_table_stylizer_import import Importing, eml, page
from tests.test_table_stylizer_spacing import Table, is_apart, lines, lines_of

assert look_as_found  # (a fixture the scenarios use)

ASKED_COLOUR = "if I select the color red the color shown (and probably the color code too) is not red"
ASKED_MORE = "it would make more sense to me if the more options show up below the list of columns"
ASKED_WRAP = ("The wrap=one line of the columns doesn't seem to apply for the headers, the header name is being "
              "wrapped.")
ASKED_APART = ("the idea of the code I have is to have table cells separated from each other including their borders "
               "but what the stylizer is doing is instead creating space inside the cells")
LONG = "Follow-up by the on-call team"  # a header wider than its column, with hyphens a line can break at
# A made-up weekly email whose table has its cells 4 px apart, each with its own border, as cellspacing says it.
REFERENCE_CSS = """table.report { font-family: Arial, Helvetica, sans-serif; font-size: 14px; }
table.report th { background: #1f4e79; color: #ffffff; padding: 6px 10px; border: 1px solid #000000; }
table.report td { padding: 6px 10px; border: 1px solid #000000; }"""
REFERENCE_TABLE = """<table class="report" cellspacing="4">
<tr><th>Team</th><th>Runs</th></tr>
<tr><td>Ingest</td><td>1,240</td></tr>
<tr><td>Billing</td><td>860</td></tr>
<tr><td>Search</td><td>2,315</td></tr>
</table>"""
BLACK_LINE = "1px solid #000000"


def opened(p, win, qtbot, monkeypatch, env, config: dict, said: str):
    """success.yaml with `config` in its stylize, run once, stylize clicked: its tab."""
    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))  # (the `win` fixture's Taskloom folder, for every run)
    p.step(f"Open success.yaml, {said}, press ▶ Run now and click stylize.")
    tab = open_flow(win, monkeypatch, env.root / "success.yaml", flow_of(config))
    run_now(win, qtbot, tab)
    p.check("The run succeeded", tab.runs[-1].status == "success")
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run")
    return tab


def under_the_list(win, header: str) -> bool:
    """More… is open for that column, right under the list of columns."""
    try:
        right_under_the_list(win, header)
    except AssertionError:
        return False
    return True


def on_one_line(win, r: int, c: int) -> bool:
    """The text of the sample's cell starts and ends on the same line."""
    first, last = text_span(sample(win), data_table(win), r, c)
    return abs(first.top() - last.top()) <= 2


def test_red_is_red_more_opens_under_the_list_and_one_line_is_one_line(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: red is red, More… opens under the list of columns, a header kept on one line",
              f"{ASKED_COLOUR} … {ASKED_MORE} … {ASKED_WRAP}")
    p.idea("Every list of colours now holds plain colours (Red, Orange, Yellow, …), each one what its name says. The "
           "pale red that was called Red is Light red: the soft fills, and the dark text colour that goes with each, "
           "are a group of their own.")
    p.idea("More… of a column opens right under the list of columns, where you pressed it. More… of the style bar "
           "still opens under the bar.")
    p.idea("A column kept on one line says so to Outlook in every one of its cells, the header's too, and the column "
           "is as wide as its text needs.")
    p.why_simplest("There is one list of named colours, used by every colour button; More… is the same panel in "
                   "another place; and one line is one word in the cell that Outlook's own HTML has for it.")
    p.alternative("Only change the colour of the old Red",
                  "Your rules use the pale red on purpose, with dark red text. It needs its own name, not to go.")
    p.alternative("Keep one line by unbreakable spaces alone",
                  "That is what Taskloom did: a line may still be broken at a hyphen when the column is narrow.")
    p.fits("A flow keeps the colour itself (#ffc7ce), never its name: the flows you saved look as they did, only the "
           "name shown is another.")
    p.fits("Excel's three colours of a colour scale are named by the same rule: Soft red, Soft yellow, Soft green.")

    config = copy.deepcopy(WANTED)
    config["columns"]["Notes"] = {"header": LONG, "width": 60}
    tab = opened(p, win, qtbot, monkeypatch, env, config,
                 "whose stylize holds the example (the Success % rules, the FAILED row, Cost in $) and a column 60 px "
                 f'wide headed "{LONG}"')

    p.step("In Table settings, Header row, click Fill. In the list that opens, click Red.")
    fill = one(row(group(win, "Table settings"), "Header row:"), QAbstractButton, "Fill")
    held = {}

    def pick_red(listed):
        held["offered"] = {name: colour for name, colour, _ in offered_colours(fill)}
        held["picture"] = listed.grab().toImage()
        red = next(item for name, _, item in offered_colours(fill) if name == "Red")
        QTest.mouseClick(red, Qt.LeftButton, Qt.NoModifier, red.rect().center())

    p.while_open(lambda: QTest.mouseClick(fill, Qt.LeftButton), pick_red)
    settle()  # (Properties is drawn anew with the colour picked)
    wait_for(lambda: fill_of(data_table(win), 0, 0) == "#ff0000", QUICK, lambda: "the sample's header is not red")
    p.shot(side_by_side(qtbot, ("Approved (mockup picture 5, the list of colours)",
                                approved(p, "8c-5-colour-grid.png")),
                        ("Taskloom now: Fill's list open", held["picture"])),
           "Fill's list, beside the approved one: the plain colours first, then the soft fills with their dark text "
           "colours, then Taskloom's own.")
    p.check("The list offers Red as #ff0000, and the old pale red (#ffc7ce) as Light red",
            held["offered"]["Red"] == "#ff0000" and held["offered"]["Light red"] == "#ffc7ce")
    p.shot(side_by_side(qtbot, ("Taskloom now: the sample", whole_sample(win))),
           "The sample, after the click on Red: the header row is red.")
    p.check("The header row is #ff0000 in the sample and in the flow",
            fill_of(data_table(win), 0, 0) == "#ff0000" and config_of(tab)["header"]["fill"] == "#ff0000")
    p.check("Your rules' colours are as they were", config_of(tab)["rules"] == WANTED["rules"])

    p.step("In the list of columns, click success_pct and press More….")
    more_for(win, "success_pct", "Success %")
    p.shot(side_by_side(qtbot, ("Approved (mockup picture 6, More… under the list)",
                                approved(p, "8c-6-more-under-the-columns-list.png")),
                        ("Taskloom now: Columns",
                         without_above(win, group(win, "Columns"), down_to(win, panels(win)[0])))),
           "More for Success % is right under the list and its buttons, beside the approved picture.")
    p.check("More for Success % opens right under the list of columns", under_the_list(win, "Success %"))

    c = grid(win)[0].index(LONG)
    p.check("Before: the header of the 60 px column takes several lines", not on_one_line(win, 0, c))
    before = whole_sample(win)
    p.step(f'Click Notes in the list and press More…: it is now for "{LONG}". In Wrap choose Keep on one line.')
    more_for(win, "Notes", LONG)
    p.check("More… is still right under the list", under_the_list(win, LONG))
    more_choose(win, "Wrap:", "Keep on one line")
    wait_for(lambda: on_one_line(win, 0, c), QUICK, lambda: "the sample's header still takes several lines")
    p.shot(side_by_side(qtbot, ("Before: Wrap text", before), ("After: Keep on one line", whole_sample(win))),
           "The sample before and after: the last column's header and notes are each on one line, and the column grew "
           "past its 60 px.")
    p.check("In the sample the header and every note are on one line",
            all(on_one_line(win, r, c) for r in range(len(grid(win)))))

    p.step("Save, press ▶ Run now, and look at the HTML of the email it sends.")
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    styled = read(html)
    at = html.index("Follow-up")  # (its spaces are unbreakable ones)
    p.text(f'The header cell "{LONG}" in the email\'s HTML',
           html[html.rindex("<th", 0, at):html.index("</th>", at) + 5])
    column = [styled.header[c], *(cells[c] for cells in styled.rows)]
    p.check("The header cell says nowrap, the word Outlook reads for one line", "nowrap" in column[0].attrs)
    p.check("So does every cell under it, and no cell of another column",
            all("nowrap" in cell.attrs for cell in column)
            and sum("nowrap" in cell.attrs for cells in (styled.header, *styled.rows) for cell in cells) == len(column))
    p.check("The email's header row is #ff0000",
            all(cell.style.get("background-color") == "#ff0000" for cell in styled.header))
    p.check("Everything in the email's table is on the fixed list Outlook reads", on_the_list(p, html))
    p.note("The email is shown here as text: the picture of an email in these proofs is drawn by Qt, which passes "
           "over nowrap. The sample gives Qt the same in words it reads. Classic Outlook itself is yours to look at, "
           "after the release.")
    for each in win.tabs_list():
        each.doc.dirty = False


def test_cells_that_stand_apart_taken_from_a_reference_and_set_by_hand(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: cells that stand apart, each with its own borders, as in your reference", ASKED_APART)
    p.idea("Table settings has Space between cells, 0 to 20 px. At 0 the cells share their borders, as before. With "
           "more, they stand that far apart and each has its own borders; Padding stays the space inside a cell.")
    p.idea("Import look from file… takes that space from your reference, however it says it, and names it under Taken. "
           "A table that says nothing about it has the 2 px every browser draws.")
    p.why_simplest("The table says the space twice in its first tag, once for classic Outlook and once for the other "
                   "email programs and browsers. No cell is wrapped in anything and no empty rows or columns are "
                   "added, so stripes, rules and widths work as they did.")
    p.alternative("Empty rows and columns between the cells",
                  "They would be read out and copied as cells, and a filled row would show gaps of another colour.")
    p.alternative("White borders around each cell",
                  "It looks right on white only, and leaves no border for the black line you want around each cell.")
    p.fits("A table with 0 px is sent exactly as before, to the letter: nothing changes in the flows you have.")
    p.fits("The Table look in Settings has the same number, beside its padding, for every table Taskloom writes.")

    tab = opened(p, win, qtbot, monkeypatch, env, WANTED,
                 "whose stylize holds the example (font 15, padding 15, 1 px black borders)")
    p.check("The sample's cells share their borders: 0 px between them",
            apart(win) == 0 and space_box(win).value() == 0)

    p.step("Press Import look from file… in Table settings and pick refs/weekly.eml, a made-up email whose table has "
           "its cells apart.")
    p.text("The table of weekly.eml, and its style", f"{REFERENCE_CSS}\n\n{REFERENCE_TABLE}")
    Importing(win, monkeypatch, eml(env.root, "weekly.eml", page(REFERENCE_CSS, REFERENCE_TABLE))).taken()
    wait_for(lambda: apart(win) == 4, QUICK, lambda: f"the sample's cells are {apart(win)} px apart")
    mockup = approved(p, "8c-7-space-between-cells.png")
    p.shot(side_by_side(qtbot, ("Approved (mockup picture 7, 4 px between the cells)",
                                mockup.copy(552, 0, mockup.width() - 552, mockup.height())),
                        ("Taskloom now: the sample, and Table settings with what the import says",
                         without_above(win, sample(win), down_to(win, space_box(win))))),
           "After the import: the cells stand apart, each with its own black border, and Space between cells reads "
           "4 px.")
    taken = re.search(r"Taken: .*", props_said(win))
    p.check("Under Taken it names: space between cells 4 px", taken and "space between cells 4 px" in taken[0])
    p.check("Space between cells reads 4 px, Padding says its sides differ and gives each",
            space_box(win).value() == 4
            and "top 6 px, right 10 px, bottom 6 px, left 10 px" in " ".join(props_said(win).split()))

    p.step("Save, press ▶ Run now, and look at the email it sends.")
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The email: the same cells, the same space between them, your rules' colours on their own cells.")
    reader.close()
    table = Table(html)
    p.text("The first tag of the table in the email's HTML",
           re.search(r"<table\b[^>]*border-spacing[^>]*>", html)[0])
    is_apart("the email", table, 4)
    p.check("The table says 4 px for classic Outlook (cellspacing) and for the others (border-spacing)",
            table.inner.attrs.get("cellspacing") == "4")
    p.check("Every cell has its own 1 px black border on its four sides",
            all(cell == dict.fromkeys(SIDES, BLACK_LINE) for cells in lines_of(table) for cell in cells))
    p.check("Everything in the email's table is on the fixed list Outlook reads", on_the_list(p, html))
    p.text("What the import set in stylize for the whole table",
           yaml.safe_dump(config_of(tab)["table"], sort_keys=False, allow_unicode=True))

    p.step("In Table settings, choose each of the Borders in turn.")
    pictures = []
    for pattern in ("Grid", "Lines between rows", "Outside only", "None"):
        choose([w for w in table_settings(win, "Borders:") if isinstance(w, QComboBox)][0], pattern)
        p.check(f"{pattern}: the cells stay 4 px apart", apart(win) == 4)
        pictures.append((pattern, whole_sample(win)))
    p.shot(side_by_side(qtbot, ("Approved (mockup picture 8, the borders with the cells apart)",
                                approved(p, "8c-8-borders-with-cells-apart.png"))),
           "The approved picture of the four patterns with the cells apart.")
    for two in (pictures[:2], pictures[2:]):
        p.shot(side_by_side(qtbot, *two), " and ".join(title for title, _ in two) + ", in the sample.")

    p.step("Choose Outside only, Save, press ▶ Run now: the line goes around the whole table in the email too.")
    choose([w for w in table_settings(win, "Borders:") if isinstance(w, QComboBox)][0], "Outside only")
    save(win)
    run_now(win, qtbot, tab)
    table = Table(html_of(smtp.messages[-1]))
    p.check("One unbroken line around the table, and no cell with a line of its own",
            [found for found in map(lines, table.around) if found] == [dict.fromkeys(SIDES, BLACK_LINE)]
            and not any(cell for cells in lines_of(table) for cell in cells))

    p.step("Choose Grid again and set Space between cells to 0.")
    choose([w for w in table_settings(win, "Borders:") if isinstance(w, QComboBox)][0], "Grid")
    enter(space_box(win), 0)
    wait_for(lambda: apart(win) == 0, QUICK, lambda: f"the sample's cells are {apart(win)} px apart, not 0")
    p.shot(side_by_side(qtbot, ("Grid, 0 px between the cells", whole_sample(win))),
           "The cells share their borders again.")
    for each in win.tabs_list():
        each.doc.dirty = False
