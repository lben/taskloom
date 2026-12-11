"""Proof: the Table Stylizer block, set up as you set it up in Properties: your example, a column styled by clicking on
the sample, and one table using every look setting, each with the email it sends. The approved mockup's pictures
(approved/table-stylizer, from the mockup approved on 2026-12-09) are shown beside the real panel in the same state.
See README.md here."""

import copy
import math
import re
from pathlib import Path

import yaml
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QContextMenuEvent, QImage, QMouseEvent, QPainter,
                           QPixmap, QTextTable)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit,
                               QRadioButton, QSpinBox, QTextBrowser, QTextEdit, QVBoxLayout, QWidget)

from proofs.test_proof_failure_inputs import open_flow, press_run_now
from proofs.test_proof_html_template_formatting import click_block
from taskloom.blocks import stylizer as block
from taskloom.editor.stylizer import EMAIL_WIDTH, OUTLINE
from tests.table_stylizer_output import assert_on_the_fixed_list, html_of, read
from tests.test_paths_editor_editing import menu, settle
from tests.test_table_stylizer_clicks import (NEGATIVE_RED, as_shown, bar, bar_colour, bar_line, bar_press,
                                              click_sample, column_of, more, more_choose, more_tick, more_title,
                                              named, on_text, reach, right_click, right_of_table, selection_of,
                                              selects, set_scope)
from tests.test_table_stylizer_editor import (AMBER, BLACK, EXAMPLE, GREEN, QUICK, RED, add_rule, body, button, choose,
                                              click, column_row, columns_view, config_of, data_table, enter,
                                              fill_of, first_char, grid, group, headers, lines_shown, look_of,
                                              more_for, number_boxes, one, open_rule, pick_colour, row, rule_box,
                                              rule_items, sample, table_settings, text_of, wait_for,
                                              without_defaults)

APPROVED = Path(__file__).parent / "approved" / "table-stylizer"
GUIDE = Path(__file__).parents[2] / "docs" / "guide.md"
ASKED = ('A new "Table Stylizer" block: styles set graphically over a sample of the input table, fixed styles and '
         "rule styles. The example: a percent column green above 95, amber 80 to 95, red below; cell padding 15px, "
         'font 15px, 1px black borders. "The outcome matters, not their code."')
ASKED_ALL = ("add the uppercase header setting too and all settings that outlook may support, ideally -all the "
             "settings- as part of the WYSIWYG editor")
DARK_GREEN, DARK_RED = "#006100", "#9c0006"  # two of the colour buttons' colours

# Made-up run statistics, as in the approved mockup: the edge values 95 and 80, and just under each, 94.9999 and
# 79.9999, which show 95.00 and 80.00 with 2 decimals.
LOAD = """import datetime
table = pl.DataFrame({
    "Team": ["Ingest", "Billing", "Search", "Reports", "Payroll", "Mobile", "Archive"],
    "Status": ["OK", "OK", "OK", "OK", "OK", "OK", "FAILED"],
    "Runs": [1240, 860, 2315, 97, 512, 410, 12],
    "success_pct": [99.2, 95.0, 94.9999, 80.0, 79.9999, 72.5, None],
    "Cost": [1234.5, 980.0, 2310.75, 75.25, -150.4, 412.0, 0.0],
    "Last run": [datetime.date(2026, 12, 8)] * 7,
    "Notes": ["", "", "slow on Mondays", "", "two retries", "", "source folder missing"],
})
"""
TEAMS = ["Ingest", "Billing", "Search", "Reports", "Payroll", "Mobile", "Archive"]
SHOWN = ["99.20", "95.00", "95.00", "80.00", "80.00", "72.50", ""]
# The fills the rules give Success %: Archive's is empty, so no Success % rule matches it and its row's red shows.
SUCCESS_FILLS = [GREEN, AMBER, AMBER, AMBER, AMBER, RED, RED]
COSTS = ["$1,234.50", "$980.00", "$2,310.75", "$75.25", "($150.40)", "$412.00", "$0.00"]
RULES = ["Status is FAILED", "Success % above 95.00", "Success % from 80.00 up to and including 95.00",
         "Success % below 80.00"]
# What the clicks of the first scenario write: the maintainer's example, Status FAILED on the whole row (first, so the
# lower Success % rules win on their own cells), and Cost in $ with negatives in red brackets.
WANTED = copy.deepcopy(EXAMPLE)
WANTED["rules"].insert(0, {"columns": ["Status"], "kind": "equal_to", "a": "FAILED", "row": True, "fill": RED})
WANTED["columns"]["Cost"] = {"number": {"format": "currency", "negatives": "brackets", "negatives_red": True}}
MENU = ["Add a rule for this column…", "Style this column (Success %)", "Hide this column", "Select the header row",
        "Select the body", "Select the stripes", "Select the whole table", "Clear the look of Success %"]
# Every look setting of the block: the whole table's (every other scope's are among them) and a column's.
LOOK_KEYS = set(block._LEVELS["table"]) | (set(block._COLUMN) - {"number"})


def flow_of(config: dict) -> dict:
    """Manual Start -> load (the made-up table) -> stylize -> body (an HTML Template) -> mail (to the test server)."""
    return {"blocks": {
        "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
        "load": {"type": "logic.python", "ui": {"x": 250, "y": 0},
                 "config": {"inputs": [], "outputs": ["table"], "code": LOAD}},
        "stylize": {"type": "reports.table_stylizer", "ui": {"x": 500, "y": 0}, "config": copy.deepcopy(config)},
        "body": {"type": "reports.html_template", "ui": {"x": 250, "y": 190},
                 "config": {"names": {"stylize.html": "success"}, "template": "<h2>Success rates</h2>{{success}}"}},
        "mail": {"type": "email.send", "ui": {"x": 500, "y": 190},
                 "config": {"connection": "mailer", "to": ["team@example.com"], "subject": "Success rates"}}},
        "edges": ["start.start -> load.after", "load.table -> stylize.table", "stylize.html -> body.data",
                  "body.html -> mail.body"]}


# --- running, reopening ----------------------------------------------------------------------------------------------

def run_now(win, qtbot, tab):
    """Press ▶ Run now and wait for the run to end and the editor to show it."""
    count = len(tab.runs)
    press_run_now(win)
    qtbot.waitUntil(lambda: len(tab.runs) == count + 1 and not tab.running and tab.runs[-1].status is not None,
                    timeout=120_000)
    QTest.qWait(300)


def shows_rows(win, n: int, what: str):
    wait_for(lambda: len(grid(win)) == n + 1, QUICK, lambda: f"{what}: the sample shows {grid(win)[:3]}…")


def save(win):
    menu(win, "Save").trigger()
    settle()


def reopen(win, tab, path: Path):
    """Close the flow's tab (its ✕) and open the file again (File > Open…, its dialog already answering `path`)."""
    win.tabs.tabCloseRequested.emit(win.tabs.indexOf(tab))
    QTest.qWait(100)
    file_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&File")
    next(a for a in file_menu.actions() if a.text() == "Open…").trigger()
    QTest.qWait(100)
    assert win.current is not tab and win.current.doc.path.name == path.name, "the flow did not open again"
    return win.current


# --- doing it as you do ----------------------------------------------------------------------------------------------

def type_header_text(win, name: str, text: str):
    """Double-click the column's Header text in the Columns list, type `text`, press Enter."""
    view = columns_view(win)
    index = view.model().index(column_row(view, name), headers(view).index("Header text"))
    view.scrollTo(index)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
    QTest.mouseDClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())
    settle()
    box = QApplication.focusWidget()
    assert isinstance(box, QLineEdit) and view.isAncestorOf(box), \
        f"a double-click on {name}'s Header text opened no box to type in: the focus is in {box}"
    QTest.keyClick(box, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(box, text)
    QTest.keyClick(box, Qt.Key_Return)
    settle()


def right_click_menu(p, win, where, item: str) -> tuple[QImage, list[str]]:
    """Right-click the sample at `where` as you do (the press, then the menu), and click the menu's `item`: the
    Inspector with the open menu drawn where it is, and the menu's items as shown."""
    at = reach(win, where)
    viewport = sample(win).viewport()
    for kind, buttons in ((QEvent.MouseButtonPress, Qt.RightButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(viewport, QMouseEvent(kind, QPointF(at), QPointF(viewport.mapToGlobal(at)),
                                                     Qt.RightButton, buttons, Qt.NoModifier))
    settle()
    at = reach(win, where)  # (the press selected the column: Properties was built again)
    viewport = sample(win).viewport()
    seen = {}

    def then(popup):
        seen["image"] = with_popup(win.inspector, popup)
        actions = [a for a in popup.actions() if a.text()]
        seen["items"] = [as_shown(a.text()) for a in actions]
        chosen = next(a for a in actions if as_shown(a.text()) == item)
        QTest.mouseClick(popup, Qt.LeftButton, Qt.NoModifier, popup.actionGeometry(chosen).center())

    p.while_open(lambda: QApplication.sendEvent(
        viewport, QContextMenuEvent(QContextMenuEvent.Mouse, at, viewport.mapToGlobal(at))), then)
    settle()
    return seen["image"], seen["items"]


# --- pictures --------------------------------------------------------------------------------------------------------

def with_popup(under: QWidget, popup: QWidget) -> QImage:
    """`under` as shown, with the open popup drawn over it where it is (the picture grows to hold all of it)."""
    origin = under.mapToGlobal(QPoint(0, 0))
    area = QRect(origin, under.size()) | QRect(popup.mapToGlobal(QPoint(0, 0)), popup.size())
    image = QImage(area.size(), QImage.Format_ARGB32)
    image.fill(under.palette().window().color())
    painter = QPainter(image)
    painter.drawImage(origin - area.topLeft(), under.grab().toImage())
    painter.drawImage(popup.mapToGlobal(QPoint(0, 0)) - area.topLeft(), popup.grab().toImage())
    painter.end()
    return image


def down_to(win, widget: QWidget, margin: int = 12) -> QImage:
    """Properties, all of it from its top (as if scrolled through), down to the bottom of `widget`."""
    whole = body(win).grab().toImage()
    bottom = widget.mapTo(body(win), QPoint(0, widget.height())).y() + margin
    return whole.copy(0, 0, whole.width(), min(bottom, whole.height()))


def whole_sample(win) -> QImage:
    """The sample's page drawn whole, as the sample draws it (in Properties it scrolls sideways and down)."""
    view = sample(win)
    document = view.document()
    image = QImage(math.ceil(document.size().width()), math.ceil(document.size().height()), QImage.Format_ARGB32)
    image.fill(view.palette().base().color())
    painter = QPainter(image)
    context = QAbstractTextDocumentLayout.PaintContext()
    context.palette = view.palette()
    document.documentLayout().draw(painter, context)
    painter.end()
    return image


def email_picture(qtbot, msg) -> tuple[QWidget, QTextBrowser]:
    """The email as received, drawn by Qt's own HTML view (a stand-in for a mail program), laid out 900 px wide as
    the sample lays it out, as tall as it is."""
    reader = QWidget()
    layout = QVBoxLayout(reader)
    layout.addWidget(QLabel(f"From: {msg['From']}\nTo: {msg['To']}\nSubject: {msg['Subject']}",
                            textFormat=Qt.PlainText))
    view = QTextBrowser()
    view.setLineWrapMode(QTextEdit.FixedPixelWidth)
    view.setLineWrapColumnOrWidth(EMAIL_WIDTH)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setHtml(html_of(msg))
    layout.addWidget(view)
    qtbot.addWidget(reader)
    reader.resize(EMAIL_WIDTH + 40, 600)
    reader.show()
    qtbot.waitExposed(reader)
    view.setFixedSize(math.ceil(view.document().size().width()) + 2 * view.frameWidth() + 4,
                      math.ceil(view.document().size().height()) + 2 * view.frameWidth() + 8)
    reader.resize(reader.sizeHint())
    settle()
    return reader, view


def side_by_side(qtbot, *parts: tuple[str, QImage]) -> QWidget:
    """The pictures next to each other, each under its title."""
    frame = QWidget()
    layout = QHBoxLayout(frame)
    for title, image in parts:
        column = QVBoxLayout()
        label = QLabel(title, wordWrap=True)
        label.setFixedWidth(max(image.width(), 200))
        column.addWidget(label)
        picture = QLabel()
        picture.setPixmap(QPixmap.fromImage(image))
        picture.setFixedSize(image.size())
        column.addWidget(picture)
        column.addStretch(1)
        layout.addLayout(column)
    layout.addStretch(1)
    qtbot.addWidget(frame)
    frame.show()
    frame.resize(frame.sizeHint())
    qtbot.waitExposed(frame)
    settle()
    return frame


def approved(p, name: str) -> QImage:
    image = QImage(str(APPROVED / name))
    p.check(f"The approved mockup's picture {name} is here (tests/proofs/approved/table-stylizer)", not image.isNull())
    return image


def outlined(win) -> bool:
    """The sample shows the selection's blue outline somewhere."""
    image = sample(win).viewport().grab().toImage()
    mark = QColor(OUTLINE).rgb()
    return any(image.pixel(x, y) == mark for y in range(image.height()) for x in range(image.width()))


# --- what is shown ---------------------------------------------------------------------------------------------------

def table_in(document) -> QTextTable:
    """The Stylizer's table on an email page: its innermost table (the page's own layout table is around it)."""
    tables = []

    def walk(frame):
        for child in frame.childFrames():
            if isinstance(child, QTextTable):
                tables.append(child)
            walk(child)

    walk(document.rootFrame())
    inner = [t for t in tables if not any(o is not t and t.firstPosition() < o.firstPosition()
                                          and o.lastPosition() < t.lastPosition() for o in tables)]
    assert inner, "the page shows no table"
    return max(inner, key=lambda t: t.rows() * t.columns())


def shown_cells(document) -> dict:
    """What a page shows of the Stylizer's table, cell by cell: text, fill, text colour, font, size, bold, italic,
    line, letter spacing, line height, alignment, padding and borders; and its columns' and its own width and place."""
    table = table_in(document)
    cells = {}
    for r in range(table.rows()):
        for c in range(table.columns()):
            cell = table.cellAt(r, c)
            f, ch = cell.format().toTableCellFormat(), first_char(table, r, c)
            paragraph = cell.firstCursorPosition().blockFormat()
            ink = ch.foreground()
            cells[(r, c)] = {
                "text": text_of(table, r, c), "fill": fill_of(table, r, c),
                "colour": None if ink.style() == Qt.NoBrush else ink.color().name(),
                "font": (ch.fontFamilies(), ch.font().pixelSize(), ch.font().bold(), ch.fontItalic(),
                         ch.fontUnderline(), ch.fontStrikeOut(), ch.fontLetterSpacing()),
                "line height": (paragraph.lineHeight(), paragraph.lineHeightType()),
                "align": (paragraph.alignment(), f.verticalAlignment()),
                "padding": (f.topPadding(), f.rightPadding(), f.bottomPadding(), f.leftPadding()),
                "borders": tuple((width, brush.color().name(), style) for width, brush, style in (
                    (f.topBorder(), f.topBorderBrush(), f.topBorderStyle()),
                    (f.rightBorder(), f.rightBorderBrush(), f.rightBorderStyle()),
                    (f.bottomBorder(), f.bottomBorderBrush(), f.bottomBorderStyle()),
                    (f.leftBorder(), f.leftBorderBrush(), f.leftBorderStyle())))}
    look = table.format()
    widths = [(w.type(), w.rawValue()) for w in look.columnWidthConstraints()]
    return {"cells": cells, "columns": widths, "table": (look.width().type(), look.width().rawValue(),
                                                         look.alignment())}


def differences(sample_shows: dict, email_shows: dict) -> list[str]:
    found = [f"{key}: {sample_shows[key]} / {email_shows[key]}" for key in ("columns", "table")
             if sample_shows[key] != email_shows[key]]
    if sample_shows["cells"].keys() != email_shows["cells"].keys():
        return found + [f"cells: {len(sample_shows['cells'])} / {len(email_shows['cells'])}"]
    for at, cell in sample_shows["cells"].items():
        found += [f"row {at[0]}, column {at[1]}, {k}: {v} / {email_shows['cells'][at][k]}" for k, v in cell.items()
                  if v != email_shows["cells"][at][k]]
    return found


def on_the_list(p, html: str) -> bool:
    try:
        assert_on_the_fixed_list(html)
    except AssertionError as e:
        p.note(f"Not on the fixed list: {e}")
        return False
    return True


def sample_column(win, header: str) -> list[str]:
    shown = grid(win)
    c = shown[0].index(header)
    return [r[c] for r in shown[1:]]


def sample_fills(win, header: str) -> list[str | None]:
    table = data_table(win)
    c = column_of(table, header)
    return [fill_of(table, r, c) for r in range(1, table.rows())]


def first_lines(win) -> list[str]:
    return [item.split("\n")[0] for item in rule_items(win)]


# --- the scenarios ---------------------------------------------------------------------------------------------------

def test_your_example_set_up_in_properties_and_the_email_it_sends(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: your example, set up in Properties, and the email it sends", ASKED)
    p.idea("A new block, Table Stylizer (in Files and Reports), takes a table and gives it as HTML with the look you "
           "set. Its Properties show a sample: the first rows of the table from the last run, styled as the email "
           "will show them, changing as soon as you change a setting.")
    p.idea("Your example is set up without code: font 15, padding 15 and 1 px black borders in Table settings; "
           "success_pct shown as Success %, a number with 2 decimals; and three rules: above 95 green, from 80 up "
           "to and including 95 amber, below 80 red.")
    p.idea("A rule tests the number as it is shown: 94.9999 shows 95.00 and is amber, as 95 itself is; 79.9999 "
           "shows 80.00 and is amber, as 80 itself is. An empty cell matches none of them.")
    p.why_simplest("The settings are the block's own settings in the flow file, and Properties writes them as you "
                   "click. The sample, the run and the email all read those same settings, through the one piece "
                   "of code that writes the table's HTML.")
    p.alternative("Style the table in an HTML Template with your own <style> rules",
                  "It needs HTML and CSS, and a style rule cannot say “above 95”: colours by value need code.")
    p.alternative("Show the sample in a web browser engine inside Taskloom",
                  "About 130 MB more in every download and update, and a separate process. Qt's own HTML view "
                  "shows every setting the block writes, the way Outlook reads it: on each cell.")
    p.fits("The sample and the email are made by the same code from the same settings. Every cell's style in the "
           "email is from a fixed list of styles that Outlook reads.")
    p.fits("A rule's condition is a Check Table line, run by Check Table's own code; the line shows under the rule.")
    p.fits("Each change is one step of Undo, and Save writes it to the flow file, as for any other block.")

    assert win.home.root == env.home, "the editor and the test mail server's connection use the same Taskloom folder"
    path = env.root / "success.yaml"
    p.step("Open success.yaml (File > Open…): load, a Python Code block, makes a table of made-up run statistics; "
           "stylize is a new Table Stylizer with nothing set; body puts its table under a heading; mail sends it to "
           "team@example.com, through a mail server that this proof runs on this computer. Press ▶ Run now once, "
           "so the sample has data, then click stylize.")
    tab = open_flow(win, monkeypatch, path, flow_of({}))
    run_now(win, qtbot, tab)
    p.check("The first run succeeded and sent one email", tab.runs[-1].status == "success" and len(smtp.messages) == 1)
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the first run")
    view = sample(win)
    top = QRect(view.mapTo(win, QPoint(0, 0)), view.size())
    p.shot(win, "① stylize, the Table Stylizer. ② Its sample in Properties: the 7 rows from the last run, in "
                "Taskloom's own table look, laid out 900 px wide as in a reading pane (it scrolls sideways). The "
                "line above it says which block the table comes from, its rows, when that run gave it, and how to "
                "click.",
           highlight=["stylize", view], badges=True, zoom=[top.adjusted(0, 0, 0, min(0, 380 - top.height()))])
    p.check("② The sample shows the table's header and its 7 rows",
            grid(win)[0][:4] == ["Team", "Status", "Runs", "success_pct"] and [r[0] for r in grid(win)[1:]] == TEAMS)

    p.step("In Table settings, set Font to 15 px, Padding to 15 px and Borders to 1 px, and pick Black in the "
           "borders' colour button.")
    enter(one(table_settings(win, "Font:"), QSpinBox), 15)
    enter(one(table_settings(win, "Padding:"), QSpinBox), 15)
    enter(one(table_settings(win, "Borders:"), QSpinBox), 1)
    pick_colour(button(group(win, "Table settings"), "Border colour"), BLACK)
    p.shot(group(win, "Table settings"), "Table settings: font 15 px, padding 15 px every side, a grid of 1 px "
                                         "#000000 (black) borders.")
    look = look_of(win, 1, 0)
    p.check("The sample at once: each cell has 15 px padding on every side and 15 px text",
            look["padding"] == [15, 15, 15, 15] and look["size"] == 15)
    p.check("The sample at once: 1 px black borders on every side of the cell", look["border"] == [(1, BLACK)] * 4)

    p.step("In Columns, double-click success_pct's Header text and type Success %. Then click More… under the list "
           "and set Format to Number, Decimals to 2, and untick the thousands separator.")
    type_header_text(win, "success_pct", "Success %")
    p.check("The sample's header now reads Success %; the data's name stays success_pct",
            "Success %" in grid(win)[0] and config_of(tab)["columns"]["success_pct"]["header"] == "Success %")
    more_for(win, "success_pct", "Success %")
    choose(one(row(body(win), "Format:"), QComboBox), "Number")
    enter(one(row(body(win), "Decimals:"), QSpinBox), 2)
    thousands = one(row(body(win), "Decimals:"), QCheckBox, "thousands separator")
    if thousands.isChecked():
        click(thousands)
    p.shot(more(win), "More for Success %: Format Number, Decimals 2, no thousands separator.")
    p.check("Success % shows 2 decimals: 99.20, 95.00, 95.00 (94.9999 rounded), 80.00, 80.00 (79.9999 rounded), "
            "72.50, and the empty one empty", sample_column(win, "Success %") == SHOWN)

    p.step("Right-click Archive's FAILED in the sample and choose Add a rule for this column…. In the rule: When it "
           "is Equal to, Value FAILED, Style the whole row, Fill Red. Then select success_pct in Columns and press "
           "Add rule… three times: Above 95 with Fill Green; Between 80 and 95, both ends included, Fill Amber; "
           "Below 80, Fill Red.")
    right_click(win, qtbot, on_text("Status", 7), "Add a rule for this column…")
    choose(one(row(rule_box(win), "When it is:"), QComboBox), "Equal to")
    enter(number_boxes(rule_box(win))[0], "FAILED")
    click(one(row(rule_box(win), "Style:"), QRadioButton, "the whole row"))
    pick_colour(one(row(rule_box(win), "Then:"), QAbstractButton, "Fill"), RED)
    add_rule(win, "success_pct", "Above", a=95, fill=GREEN)
    add_rule(win, "success_pct", "Between", a=80, b=95, a_in=True, b_in=True, fill=AMBER)
    add_rule(win, "success_pct", "Below", a=80, fill=RED)
    p.shot(group(win, "Rules"), "The Rules list: each rule starts with ⋮⋮, to drag it by, and reads as a sentence, "
                                "the values in the column's format; the lower rule wins where two match. Rule 4 of 4 "
                                "is open.")
    p.check("The rules read, each after ⋮⋮ (to drag it by): Status is FAILED; Success % above 95.00; Success % from "
            "80.00 up to and including 95.00; Success % below 80.00",
            first_lines(win) == [f"⋮⋮  {rule}" for rule in RULES])
    wait_for(lambda: sample_fills(win, "Success %") == SUCCESS_FILLS, QUICK,
             lambda: f"the sample's Success % fills: {sample_fills(win, 'Success %')}")
    fills = sample_fills(win, "Success %")
    p.check("Ingest's 99.20 is green (#c6efce): above 95", fills[0] == GREEN)
    p.check("Billing's 95 shows 95.00 and is amber (#ffeb9c): 95 is not above 95, and 95 is included in 80 to 95",
            fills[1] == AMBER)
    p.check("Search's 94.9999 shows 95.00 and is amber, as the number shown is tested", fills[2] == AMBER)
    p.check("Reports' 80 shows 80.00 and is amber: 80 is included", fills[3] == AMBER)
    p.check("Payroll's 79.9999 shows 80.00 and is amber, not red: the number shown is tested", fills[4] == AMBER)
    p.check("Mobile's 72.50 is red (#ffc7ce): below 80", fills[5] == RED)
    table = data_table(win)
    p.check("Archive's whole row is red (Status is FAILED), its empty Success % too: no Success % rule matches an "
            "empty cell", all(fill_of(table, 7, c) == RED for c in range(table.columns())))

    p.step("Click a Cost cell in the sample: the style bar shows under it for Cost. Press $ (Excel's currency "
           "button), then More… and set Negatives to (1,234.10) and tick in red.")
    click_sample(win, on_text("Cost", 1))
    selects(win, ["Cost"], "a click on Ingest's Cost")
    bar_press(win, "$")
    more_choose(win, "Negatives:", "(1,234.10)")
    more_tick(win, "Negatives:", "in red")
    p.shot(win.inspector, "A click on Ingest's Cost selected the Cost column (its blue outline, in the sample only); "
                          "① the style bar shows Column: Cost, with $ pressed; More for Cost is open under it.",
           highlight=[bar(win)], badges=True)
    table = data_table(win)
    c = column_of(table, "Cost")
    p.check("Cost shows dollars: $1,234.50 … ($150.40) … $0.00", sample_column(win, "Cost") == COSTS)
    p.check("Payroll's negative cost, ($150.40), is red (#c00000)",
            first_char(table, 5, c).foreground().color().name() == NEGATIVE_RED)

    p.step("Save (File > Save). Close the flow's tab and open success.yaml again, as you would the next day, press "
           "▶ Run now and click stylize: Properties at rest, beside the approved mockup's picture.")
    save(win)
    written = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"]["config"]
    p.text("stylize's settings in success.yaml, as the clicks wrote them",
           yaml.safe_dump(written, sort_keys=False, allow_unicode=True))
    p.check("The flow file holds your example (font 15, padding 15, 1 px black borders, Success % with 2 decimals, "
            "the three rules), the FAILED row rule and Cost's format: nothing else",
            without_defaults(written) == without_defaults(WANTED))
    tab = reopen(win, tab, path)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent the second email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run of the reopened flow")
    wait_for(lambda: sample_fills(win, "Success %") == SUCCESS_FILLS, QUICK,
             lambda: f"the sample's Success % fills: {sample_fills(win, 'Success %')}")
    at_rest = side_by_side(qtbot, ("Approved (mockup picture 1, at rest; its Totals rows and Start from are the "
                                   "second release's)", approved(p, "1-at-rest.png")),
                           ("Taskloom now: Properties of stylize, all of it from the top", body(win).grab().toImage()))
    p.shot(at_rest, "Properties at rest, beside the approved picture: the sample with the rules' colours, Table "
                    "settings, Columns, Rules and Rows.")
    p.check("The reopened flow's sample shows the same colours and numbers",
            sample_column(win, "Success %") == SHOWN and sample_column(win, "Cost") == COSTS)

    p.step("Click the third rule in the Rules list: its editor opens under the list.")
    box = open_rule(win, 2)
    rules = side_by_side(qtbot, ("Approved (mockup picture 7, the rules)", approved(p, "7-rules.png")),
                         ("Taskloom now: the Rules group", group(win, "Rules").grab().toImage()))
    p.shot(rules, "The rules beside the approved picture; Rule 3 of 4 open: its column, Success %, with + column to "
                  "add another; Between, from 80 (included) to 95 (included); its sentence, and under it a line "
                  "saying it reads in Success %'s number format and tests the number as shown; the Check Table line "
                  "it runs; and a line saying an empty Success % matches only “is empty”.")
    p.check("Rule 3 of 4 is open and its Check Table line is \"success_pct\" >= 80 AND \"success_pct\" <= 95",
            box.title() == "Rule 3 of 4" and '"success_pct" >= 80 AND "success_pct" <= 95' in lines_shown(box))
    p.note("The mockup's line reads round(\"success_pct\", 2) >= 80 …; the block writes the plain column and runs "
           "the line on the numbers as their cells show them (rounded to the column's 2 decimals), which gives the "
           "same answer (TS-3, TS-13).")

    p.step("Look at the email the run sent: the HTML that reached the mail server, drawn by Qt's own HTML view "
           "beside the sample.")
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, email_view = email_picture(qtbot, smtp.messages[-1])
    pair = side_by_side(qtbot, ("The sample in Properties (drawn whole: in Properties it scrolls)",
                                whole_sample(win)), ("The email as sent, drawn from its HTML", reader.grab().toImage()))
    p.shot(pair, "The sample and the email: the same table.")
    p.check("The email's Success % cells: green, amber, amber, amber, amber, red, and Archive's red with its row",
            [cell.style.get("background-color") for cell in styled.column("Success %")] == SUCCESS_FILLS)
    p.check("The email's Success % shows 99.20, 95.00, 95.00, 80.00, 80.00, 72.50 and an empty cell",
            [cell.text for cell in styled.column("Success %")] == SHOWN)
    every = [cell for cells in (styled.header, *styled.rows) for cell in cells]
    p.check("Every cell of the email: 15px padding on each side and 15px text",
            all(cell.style.get(f"padding-{side}") == "15px" for cell in every for side in
                ("top", "right", "bottom", "left")) and all(cell.style.get("font-size") == "15px" for cell in every))
    p.check("Every cell of the email: a 1px solid #000000 border on each side",
            all(cell.style.get(f"border-{side}") == "1px solid #000000" for cell in every
                for side in ("top", "right", "bottom", "left")))
    p.check("The email's Archive row is red in every cell", all(cell.style.get("background-color") == RED
                                                                for cell in styled.rows[6]))
    p.check("The email's Cost: $1,234.50 … ($150.40) in red (#c00000)",
            [cell.text for cell in styled.column("Cost")] == COSTS
            and styled.column("Cost")[4].style.get("color") == NEGATIVE_RED)
    p.check("Every style in the email is on the fixed list Outlook reads", on_the_list(p, html))
    found = differences(shown_cells(sample(win).document()), shown_cells(email_view.document()))
    for line in found[:10]:
        p.note(f"Sample / email: {line}")
    p.check("The sample and the email show the same table, cell by cell: text, fill, text colour, font, size, bold, "
            "italic, line, padding, borders and alignment", not found)
    reader.close()
    for each in win.tabs_list():
        each.doc.dirty = False


def test_a_column_styled_by_clicking_on_the_sample(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: style a column by clicking on the sample", ASKED)
    p.idea("Click a cell or a header in the sample: its column is selected, with a blue outline in the sample only, "
           "and the style bar shows under the sample: fill, text colour, bold, line, alignment and More…, and for "
           "a column its number format with Excel's quick buttons ($, %, 1,000, a decimal more or less).")
    p.idea("The bar's first box widens what is styled: the header row, the body, the stripes or the whole table. A "
           "right-click on a cell opens its column's menu: add a rule, style or hide the column, select a wider "
           "part, or clear the column's look. More… holds every other look setting for the same selection.")
    p.why_simplest("The bar and More… write the same settings as the form: a click only says what is selected, and "
                   "each button sets that selection's settings. Nothing new goes into the flow file or the email.")
    p.alternative("Edit in a web browser engine, with column widths and order dragged",
                  "About 130 MB more in every download and update, and a separate process. Qt's own HTML view "
                  "finds the clicked cell exactly, so clicking needs nothing more.")
    p.alternative("Keep only the form", "You asked to style by looking at the sample. The form stays, and both "
                                       "change the same settings.")
    p.fits("The blue outline is drawn on the sample only: the email has no mark of what was selected.")
    p.fits("Each change from the bar is one step of Undo, as a change in the form.")

    assert win.home.root == env.home, "the editor and the test mail server's connection use the same Taskloom folder"
    p.step("Open success.yaml, whose stylize already holds the example of the first proof (the Success % rules, the "
           "FAILED row, Cost in $), press ▶ Run now and click stylize. Then click Mobile's 72.50 in the sample.")
    tab = open_flow(win, monkeypatch, env.root / "success.yaml", flow_of(WANTED))
    run_now(win, qtbot, tab)
    p.check("The run succeeded", tab.runs[-1].status == "success")
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run")
    before = copy.deepcopy(config_of(tab))
    click_sample(win, on_text("Success %", 6))
    selects(win, ["Success %"], "a click on Mobile's 72.50")
    picture = side_by_side(qtbot, ("Approved (mockup picture 2, a column selected)",
                                   approved(p, "2-column-selected.png")),
                           ("Taskloom now: the Inspector", win.inspector.grab().toImage()))
    p.shot(picture, "A click on Mobile's 72.50 selects Success %: its outline, and the style bar for Column: "
                    "Success %, with its number format (Number) and the quick buttons.")
    p.check("The bar's box says Column: Success %", selection_of(win) == ["Success %"])
    p.check("The sample shows the selection's blue outline (#2f6fde)", outlined(win))
    p.check("A click only selects: the settings are as they were", config_of(tab) == before)

    p.step("In the bar's first box, choose The header row.")
    set_scope(win, "The header row")
    picture = side_by_side(qtbot, ("Approved (mockup picture 3, the scope widened to the header row)",
                                   approved(p, "3-scope-header-row.png")),
                           ("Taskloom now: the Inspector", win.inspector.grab().toImage()))
    p.shot(picture, "The scope is now The header row: the bar styles the header row (fill, text colour, bold, line, "
                    "alignment); number formats are per column, not in this bar.")
    p.check("The bar's box says The header row, and its number format list is gone",
            selection_of(win) == "The header row"
            and not [w for w in bar(win).findChildren(QComboBox) if w.accessibleName() == "Number format"])
    p.check("Widening the scope changed no setting", config_of(tab) == before)

    p.step("Right-click Mobile's 72.50: the menu for its column opens. Choose Style this column (Success %).")
    image, items = right_click_menu(p, win, on_text("Success %", 6), "Style this column (Success %)")
    picture = side_by_side(qtbot, ("Approved (mockup picture 6, the right-click menu)",
                                   approved(p, "6-right-click-menu.png")),
                           ("Taskloom now: the Inspector, the menu open", image))
    p.shot(picture, "The right-click menu on Mobile's 72.50, beside the approved one.")
    p.check("The menu lists, in order: Add a rule for this column…, Style this column (Success %), Hide this column, "
            "Select the header row, the body, the stripes, the whole table, Clear the look of Success %",
            items == MENU)
    selects(win, ["Success %"], "Style this column (Success %)")

    p.step("Press More… in the bar.")
    panel = more(win)
    picture = side_by_side(qtbot, ("Approved (mockup picture 5, More… open)", approved(p, "5-more.png")),
                           ("Taskloom now: Properties from the top, down to More…", down_to(win, panel)))
    p.shot(picture, "More for Success % opens under the bar: the number format, then text, in the cell, borders, "
                    "the column, and the whole table's settings.")
    p.check("More… is titled More for Success %", more_title(win) == "More for Success %")
    p.check("Opening More… changed no setting", config_of(tab) == before)

    p.step("Click Billing's Runs in the sample, and in the bar press Bold, then Align centre, pick Dark green in Text "
           "colour, and choose Underline in Line.")
    click_sample(win, on_text("Runs", 2))
    selects(win, ["Runs"], "a click on Billing's Runs")
    bar_press(win, "Bold")
    bar_press(win, "Align centre")
    bar_colour(win, "Text colour", DARK_GREEN)
    bar_line(win, "Underline")
    p.shot(win.inspector, "Runs styled from the bar: bold, centred, dark green (#006100), underlined. ① The bar "
                          "for Column: Runs.", highlight=[bar(win)], badges=True)
    p.check("The flow's settings for Runs are what the four clicks set: bold, centre, #006100, underline",
            config_of(tab)["columns"]["Runs"] == {"bold": True, "align": "center", "color": DARK_GREEN,
                                                  "line": "underline"})
    table = data_table(win)
    c = column_of(table, "Runs")
    looks = [first_char(table, r, c) for r in range(1, table.rows())]
    p.check("In the sample every Runs cell is bold, underlined and dark green",
            all(f.font().bold() and f.fontUnderline() and f.foreground().color().name() == DARK_GREEN
                for f in looks))
    p.check("In the sample every Runs cell, the header's too, is centred",
            all(table.cellAt(r, c).firstCursorPosition().blockFormat().alignment() & Qt.AlignHCenter
                for r in range(table.rows())))

    p.step("Click beside the table to select nothing, Save, and press ▶ Run now. Look at the email it sends.")
    click_sample(win, right_of_table)
    p.check("Nothing is selected: no style bar, no outline", selection_of(win) is None and not outlined(win))
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The email: Runs bold, centred, dark green and underlined, as in the sample.")
    runs = styled.column("Runs")
    p.check("The email's Runs cells: bold, centred, #006100, underlined",
            all(cell.style.get("font-weight") == "bold" and cell.style.get("text-align") == "center"
                and cell.style.get("color") == DARK_GREEN and cell.style.get("text-decoration") == "underline"
                for cell in runs))
    p.check("The Runs header is centred too (a column gives its header its alignment)",
            styled.head("Runs").style.get("text-align") == "center")
    p.check("The email carries no mark of the selection: the outline's colour #2f6fde is nowhere in its HTML",
            OUTLINE not in html.lower())
    p.check("Every style in the email is on the fixed list Outlook reads", on_the_list(p, html))
    reader.close()
    for each in win.tabs_list():
        each.doc.dirty = False


def guide_flow() -> tuple[str, dict]:
    """The guide's test flow ("The test flow", in docs/guide.md's Table Stylizer section): its text, and the flow."""
    text = GUIDE.read_text(encoding="utf-8")
    found = re.search(r"\*\*The test flow\*\*.*?```yaml\n(.*?)```", text, re.S)
    assert found, "docs/guide.md has no test flow for the Table Stylizer"
    return found.group(1), yaml.safe_load(found.group(1))


def look_set(config: dict) -> set[str]:
    """The look settings `config` sets anywhere: the whole table, the header row, the body, the stripes, a column."""
    found = set().union(*(set(config.get(scope) or {}) for scope in ("table", "header", "body", "stripes")))
    return found.union(*(set(column) - {"number"} for column in (config.get("columns") or {}).values()))


def test_one_table_using_every_look_setting_in_the_sample_and_the_email(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: one table using every look setting, in the sample and in the email", ASKED_ALL)
    p.idea("The guide's test flow (docs, Table Stylizer, The test flow) sends one made-up table using the look "
           "settings, so you can see what your own email programs show. With the one it lacks, a top border, "
           "added here by clicks, the table uses every look setting the block has.")
    p.idea("The sample in Properties and the email agree, cell by cell: the same text, fill, text colour, font, size, "
           "bold, italic, line, letter spacing, line height, alignment, padding and borders, and the same widths.")
    p.why_simplest("The sample is the email's own page, made by the same code from the same settings, and drawn by "
                   "Qt's own HTML view: there is no second way of drawing the table to keep in step.")
    p.alternative("Check each setting only in tests, with no picture",
                  "The tests check each setting's HTML; this shows them all together as a person sees the email, "
                  "and that the sample shows what is sent.")
    p.alternative("Show the sample in a web browser engine",
                  "About 130 MB more in every download and update; Qt's own view shows every setting on the list.")
    p.fits("Every cell's style is on the fixed list of styles Outlook reads. Dashed, dotted and double borders have no "
           "published entry for Outlook: they are kept, and this table shows them.")
    p.fits("Nobody opens real Outlook before the release: the published support tables are the evidence for Outlook, "
           "and what you find in real Outlook comes back as new asks.")

    assert win.home.root == env.home, "the editor and the test mail server's connection use the same Taskloom folder"
    text, flow = guide_flow()
    for name, x, y in (("data", 0, 0), ("stylize", 250, 0), ("mail", 500, 0)):
        flow["blocks"][name]["ui"] = {"x": x, "y": y}  # (where they are on the canvas: the guide leaves it out)
    config = flow["blocks"]["stylize"]["config"]
    missing = LOOK_KEYS - look_set(config)
    p.step("Copy the guide's test flow into everything.yaml and open it. Its stylize block sets the look of the "
           "whole table, the header row, the body, the stripes and five columns, a hidden column, an order, three "
           "rules, only the first 3 rows and the text for no rows.")
    p.text("The guide's test flow (docs/guide.md, Table Stylizer, The test flow)", text.strip())
    if missing:
        p.note(f"Of the block's look settings the guide's flow leaves out: {', '.join(sorted(missing))}. Added "
               f"below by clicks.")
    unused = set(block._NUMBER) - set().union(*((column.get("number") or {}).keys()
                                                for column in config["columns"].values()))
    p.note(f"Number format options it does not use (each has its own tests): {', '.join(sorted(unused))}.")
    tab = open_flow(win, monkeypatch, env.root / "everything.yaml", flow)
    run_now(win, qtbot, tab)
    p.check("The run of the guide's flow, as it is, succeeded and sent its email",
            tab.runs[-1].status == "success" and len(smtp.messages) == 1)
    click_block(tab, "stylize")
    shows_rows(win, 3, "after the run")

    p.step("Add the top border by clicks: right-click a header cell of the sample, choose Select the header row, "
           "press More…, and in Borders set Top to 3 px and pick Dark red.")
    head = grid(win)[0][0]
    right_click(win, qtbot, on_text(head, 0), "Select the header row")
    selects(win, "The header row", "Select the header row")
    enter(named(win, QSpinBox, "Top border width"), 3)
    pick_colour(named(win, QAbstractButton, "Top border colour"), DARK_RED)
    p.shot(more(win), "More for the header row: Top 3 px, dark red (#9c0006), solid.")
    p.check("The header row's settings now have a top border: 3 px, solid, #9c0006",
            config_of(tab)["header"].get("border_top") == {"width": 3, "style": "solid", "color": DARK_RED})
    now = config_of(tab)
    p.check("The flow now sets every look setting the block has, each at least once: "
            + ", ".join(sorted(LOOK_KEYS)), look_set(now) == LOOK_KEYS)

    p.step("Click beside the table, Save and press ▶ Run now. The sample and the email it sends, side by side.")
    click_sample(win, right_of_table)
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    shows_rows(win, 3, "after the second run")
    view = sample(win)
    top = QRect(view.mapTo(win, QPoint(0, 0)), view.size())
    p.shot(win, "① The sample in Properties, styled with every look setting (it scrolls sideways: the email is "
                "900 px wide).", highlight=[view], badges=True,
           zoom=[top.adjusted(0, 0, 0, min(0, 380 - top.height()))])
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, email_view = email_picture(qtbot, smtp.messages[-1])
    pair = side_by_side(qtbot, ("The sample in Properties (drawn whole: in Properties it scrolls)",
                                whole_sample(win)), ("The email as sent, drawn from its HTML", reader.grab().toImage()))
    p.shot(pair, "One table using every look setting: the sample (left) and the email (right).")
    found = differences(shown_cells(sample(win).document()), shown_cells(email_view.document()))
    for line in found[:10]:
        p.note(f"Sample / email: {line}")
    p.check("The sample and the email show the same table, cell by cell: text, fill, text colour, font, size, bold, "
            "italic, line, letter spacing, line height, alignment, padding, borders, and the widths", not found)
    p.check("The email shows team, day, success, cost and note, in that order (id is hidden), and the first 3 of 4 "
            "rows with the note Showing 3 of 4 rows",
            [name.lower() for name in styled.names] == ["team", "day", "success", "cost", "note"]
            and len(styled.rows) == 3 and (styled.note or "").startswith("Showing 3 of 4 rows"))
    p.check("The email's header cells have the 3px solid #9c0006 top border",
            all(cell.style.get("border-top") == f"3px solid {DARK_RED}" for cell in styled.header))
    p.check("Every style in the email is on the fixed list Outlook reads (the dashed, dotted and double borders "
            "included)", on_the_list(p, html))
    reader.close()
    for each in win.tabs_list():
        each.doc.dirty = False
