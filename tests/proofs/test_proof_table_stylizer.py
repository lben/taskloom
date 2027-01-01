"""Proof: the Table Stylizer block, set up as you set it up in Properties: your example, a column styled by clicking on
the sample, and one table using every look setting, each with the email it sends; then (0.47.0) a look imported from a
reference email, totals rows, a colour scale, and the Table look in Settings with Send to server…. The approved
mockup's pictures (approved/table-stylizer, from the mockup approved on 2026-12-09) are shown beside the real panel in
the same state. See README.md here."""

import copy
import math
import re
import shutil
import statistics
import sys
import time
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import pytest
import yaml
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QContextMenuEvent, QImage, QMouseEvent, QPainter,
                           QPixmap, QTextTable)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit,
                               QRadioButton, QSpinBox, QTextBrowser, QTextEdit, QVBoxLayout, QWidget)
from shiboken6 import isValid

from proofs.test_proof_failure_inputs import open_flow, press_run_now
from proofs.test_proof_html_template_formatting import click_block
from taskloom.blocks import stylizer as block
from taskloom.editor.stylizer import EMAIL_WIDTH, OUTLINE
from tests.mouse import double_click_at
from tests.table_stylizer_msg import write_msg
from tests.table_stylizer_output import assert_on_the_fixed_list, html_of, python_table, read, write_flow
from tests.test_paths_editor_editing import menu, settle
from tests.test_table_look import (IMPORT, LOOK_FILE, ROW, ROW_NOTE, click_cell, email_cells, form_labels,
                                   header_fill, in_look_window, in_settings, look_sample, look_scope, mail, notices,
                                   picks, read_look, showing)
from tests.test_table_look import said as look_said
from tests.test_table_look import selects as look_selects
from tests.test_table_look_send import (COULD_NOT_SAID, DIFFERENT, FILLS, NAMES, NOT_SENT, OLDER, SAME, Session,
                                        button_of, click_tick, email_here, email_there, looks, send, servers, states,
                                        tick_only, ticked)
from tests.test_table_look_send import press as press_in
from tests.test_table_look_send import rows as send_rows
from tests.test_table_stylizer_clicks import (NEGATIVE_RED, as_shown, bar, bar_colour, bar_line, bar_press,
                                              click_sample, column_of, more, more_choose, more_tick, more_title,
                                              named, on_text, reach, rect_at, right_click, right_of_table, selection_of,
                                              selects, set_scope)
from tests.test_table_stylizer_editor import (AMBER, BLACK, EXAMPLE, GREEN, QUICK, RED, add_rule, body, button, choose,
                                              click, column_row, columns_view, config_of, data_table, enter,
                                              fill_of, first_char, grid, group, headers, lines_shown, look_as_found,
                                              look_of, more_for, number_boxes, one, open_rule, pick_colour, plain,
                                              reads, row, rule_box, rule_items, sample, select_column, table_settings,
                                              text_of, theme, visible, wait_for, without_defaults)
from tests.test_table_stylizer_editor import said as props_said
from tests.test_table_stylizer_import import Importing, eml, listed
from tests.test_table_stylizer_scales import EXCEL
from tests.test_table_stylizer_totals import (TOTALS, TOTALS_SCOPE, bar_list, in_form, top_border, type_in,
                                              wait_for_totals)
from tests.test_table_stylizer_totals import m as metric
from tests.test_table_stylizer_totals import text as typed

assert look_as_found and looks and servers  # (fixtures the scenarios of 0.47.0 use)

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
# Drawn in the approved pictures 1, 15 and 16 and not built: a Stylizer starts from the Table look (TS-2, TS-17).
START_FROM = ("Not built: the mockup's Start from row in Table settings (Taskloom's table look, or Nothing: only what "
              "is set here). A Table Stylizer always starts from the Table look: whatever it leaves unset is "
              "Taskloom's own table look (TS-2, TS-17).")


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
    double_click_at(view.viewport(), view.visualRect(index).center())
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
    try:
        painter.drawImage(origin - area.topLeft(), under.grab().toImage())
        painter.drawImage(popup.mapToGlobal(QPoint(0, 0)) - area.topLeft(), popup.grab().toImage())
    finally:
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
    try:
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette = view.palette()
        document.documentLayout().draw(painter, context)
    finally:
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
    line, letter spacing, line height, alignment, padding and borders; and its columns' and its own width, its place and
    the space between its cells."""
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
                                                         look.alignment(), look.cellSpacing())}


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
           "▶ Run now and click stylize: Properties at rest, beside the approved mockup's picture (the last step "
           "shows the settings the clicks wrote).")
    save(win)
    written = yaml.safe_load(path.read_text(encoding="utf-8"))["blocks"]["stylize"]["config"]
    tab = reopen(win, tab, path)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent the second email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run of the reopened flow")
    wait_for(lambda: sample_fills(win, "Success %") == SUCCESS_FILLS, QUICK,
             lambda: f"the sample's Success % fills: {sample_fills(win, 'Success %')}")
    mockup = approved(p, "1-at-rest.png")
    at_rest = side_by_side(qtbot, ("Approved (mockup picture 1, at rest; its Totals rows are built, its Start from "
                                   "is not)", mockup),
                           ("Taskloom now: Properties of stylize, all of it from the top", body(win).grab().toImage()))
    p.shot(at_rest, "Properties at rest, beside the approved picture: the sample with the rules' colours, Table "
                    "settings, Columns, Totals rows, Rules and Rows.")
    p.note(START_FROM)
    p.check("The reopened flow's sample shows the same colours and numbers",
            sample_column(win, "Success %") == SHOWN and sample_column(win, "Cost") == COSTS)
    settings_part = side_by_side(qtbot, ("Approved (mockup picture 1: Table settings)", crop(mockup, 820, 1182)),
                                 ("Taskloom now: Table settings", group(win, "Table settings").grab().toImage()))
    p.shot(settings_part, "Table settings at rest, larger, beside the approved picture: no Start from row, as the "
                          "note on the page before says.")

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

    p.step("Look at the flow file: stylize's settings in success.yaml as the clicks wrote them, at Save in step 6.")
    p.text("stylize's settings in success.yaml, as the clicks wrote them",
           yaml.safe_dump(written, sort_keys=False, allow_unicode=True))
    p.check("The flow file holds your example (font 15, padding 15, 1 px black borders, Success % with 2 decimals, "
            "the three rules), the FAILED row rule and Cost's format: nothing else",
            without_defaults(written) == without_defaults(WANTED))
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
           "bold, italic, line, letter spacing, line height, alignment, padding and borders, and the same widths and "
           "space between cells.")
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
            "italic, line, letter spacing, line height, alignment, padding, borders, the widths and the space between "
            "cells", not found)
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


# --- 0.47.0: the import, totals rows, colour scales and the Table look in Settings -----------------------------------

ASKED_IMPORT = ("import the styles from a reference email file or a reference html+css or just css file … then: "
                "include .msg, copy once, add those settings")
ASKED_TOTALS = ("Approved on 2026-12-09: totals rows, as Excel's Total Row, each cell picking its own metric, worked "
                "out from the values as shown so a reader can work them out again; with only the first rows shown, "
                "the totals cover every row and the note says so.")
ASKED_SCALES = "Approved on 2026-12-09: Excel's colour scales, as one more kind of rule."
ASKED_LOOK = ('Approved with the mockup on 2026-12-09 ("Yes, approved"): a Table look in Settings, the look of every '
              "table Taskloom writes on this computer, sent to servers as cards are.")
HEADERS = ["Team", "Status", "Runs", "Success %", "Cost", "Last run", "Notes"]  # the sample's headers, as shown
RUNS_ALL = [1240, 860, 2315, 97, 512, 410, 12]  # Runs in LOAD
NBSP = " "

# A made-up reference: a team's weekly email, its table styled by a <style> that Outlook partly ignores: a web font
# fetched by @import, rounded corners, a shadow, a hover colour, and one column aligned right.
REFERENCE_CSS = """@import url("https://fonts.example.test/inter.css");
table.report { border-collapse: collapse; font-family: Inter, Arial, Helvetica, sans-serif; font-size: 15px;
               border-radius: 8px; }
table.report th { background-color: #1f4e79; color: #ffffff; font-weight: bold; text-transform: uppercase;
                  padding: 15px; border: 1px solid #000000; box-shadow: 0 1px 3px #999999; }
table.report td { padding: 15px; border: 1px solid #000000; }
table.report tbody tr:nth-child(even) td { background-color: #f2f2f2; }
table.report tbody tr:hover td { background-color: rgba(0, 0, 0, 0.03); }
table.report td.amount { text-align: right; }"""
REFERENCE_ROWS = "".join(f'<tr><td>{team}</td><td class="amount">{runs:,}</td></tr>\n' for team, runs in
                         [("Ingest", 1240), ("Billing", 860), ("Search", 2315), ("Reports", 97)])
REFERENCE = ('<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>Weekly numbers</title>\n<style>\n'
             + REFERENCE_CSS + "\n</style></head>\n<body>\n<p>Hello team, this week's numbers:</p>\n"
             '<table class="report"><thead><tr><th>Team</th><th>Runs</th></tr></thead>\n<tbody>\n' + REFERENCE_ROWS
             + "</tbody></table>\n</body></html>\n")
# What the import does not take from it, each a part of one line of the Not taken list.
NOT_TAKEN = ["fonts.example.test", "rgba(0, 0, 0, 0.03)", "border-radius", "box-shadow", "Inter", "text-align"]

# A made-up page for the Table look: the same kind of look, 14 px with 8 px padding, and four column widths.
LOOK_CSS = """table.report { border-collapse: collapse; font-family: Arial, Helvetica, sans-serif; font-size: 14px;
               border-radius: 8px; }
table.report th { background-color: #1f4e79; color: #ffffff; font-weight: bold; text-transform: uppercase;
                  padding: 8px; border: 1px solid #000000; }
table.report td { padding: 8px; border: 1px solid #000000; }
table.report tbody tr:nth-child(even) td { background-color: #f2f2f2; }
table.report tbody tr:hover td { background-color: rgba(0, 0, 0, 0.03); }
table.report td.amount { text-align: right; }"""
LOOK_PAGE = ('<!DOCTYPE html><html><head><meta charset="utf-8"><style>\n' + LOOK_CSS + "\n</style></head><body>"
             '<table class="report"><colgroup>' + "".join(f'<col style="width:{w}px">' for w in (120, 80, 90, 100))
             + "</colgroup><thead><tr><th>Item</th><th>Count</th><th>Due</th><th>Amount</th></tr></thead><tbody>"
             + "".join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td><td class="amount">{d}</td></tr>' for a, b, c, d in
                       [("Paper", "1,200", "8 Dec 2026", "$1,234.50"), ("Toner", "14", "9 Dec 2026", "$389.90"),
                        ("Labels", "350", "11 Dec 2026", "$42.00"), ("Staples", "60", "15 Dec 2026", "$18.75")])
             + "</tbody></table></body></html>")
SUPPLIES = 'table = pl.DataFrame({"Item": ["Paper", "Toner", "Labels"], "Count": [1200, 14, 350]})'
LOOK_FILL = "#1f4e79"  # the header row's fill of both made-up looks (Taskloom's own is #2c5d8f)
NOT_ON_WINDOWS = ("A server is never Windows: the tests' SSH servers of this proof run the server's commands in a "
                  "POSIX shell on the computer the proof runs on.")


def import_report(win) -> QWidget:
    """What Properties says after an import: the frame holding its "Not taken:" line."""
    found = [label for label in body(win).findChildren(QLabel) if visible(label) and label.text() == "Not taken:"]
    assert len(found) == 1, f"Properties shows {len(found)} 'Not taken:' lines"
    return found[0].parentWidget()


def lists(text: str, *things) -> bool:
    """Each of `things` is in one line of the Not taken list in `text`, with why; nothing is listed twice."""
    try:
        listed(text, *things)
    except AssertionError:
        return False
    return True


def look_of_flow(tab) -> dict:
    """What the import sets: the stylize block's whole table, header row, body and stripes."""
    config = config_of(tab)
    return {scope: config[scope] for scope in ("table", "header", "body", "stripes") if config.get(scope)}


def down_to_open(win, widget: QWidget, popup: QWidget, margin: int = 12) -> QImage:
    """Properties from its top down to the bottom of `widget` (as down_to), with the open popup drawn where it is."""
    image = with_popup(body(win), popup)
    top = min(body(win).mapToGlobal(QPoint(0, 0)).y(), popup.mapToGlobal(QPoint(0, 0)).y())
    bottom = widget.mapToGlobal(QPoint(0, widget.height())).y() + margin - top
    return image.copy(0, 0, image.width(), min(bottom, image.height()))


def scroll_to_end(win):
    """Click the sample's scroll bar under its handle, as you would, until the sample shows the end of its page."""
    for _ in range(5):
        bar = sample(win).verticalScrollBar()
        if bar.value() == bar.maximum():
            return
        QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(bar.width() // 2, bar.height() - bar.width() - 2))
        settle()
    raise AssertionError(f"the sample's scroll bar stays at {bar.value()} of {bar.maximum()}")


def crop(image: QImage, top: int, bottom: int) -> QImage:
    """The rows `top` to `bottom` of `image`: the part of a mockup picture a shot compares, so it shows big enough."""
    return image.copy(0, top, image.width(), min(bottom, image.height()) - top)


def without_above(win, widget: QWidget, image: QImage, margin: int = 8) -> QImage:
    """`image`, Properties from its top (down_to, down_to_open), without what is above `widget`."""
    top = max(0, widget.mapTo(body(win), QPoint(0, 0)).y() - margin)
    return image.copy(0, top, image.width(), image.height() - top)


def in_window(title: str, open_it, then, seconds: float = 60):
    """open_it() opens the window titled `title` (it may wait inside open_it, as exec() does); then(window) in it. A
    window `then` leaves open is closed."""
    outcome, deadline, timer = [], time.monotonic() + seconds, QTimer()

    def run(window):
        try:
            then(window)
            outcome.append(None)
        except BaseException as e:  # (raised again below, outside Qt)
            outcome.append(e)
        finally:
            if isValid(window) and window.isVisible():
                if hasattr(window, "done"):
                    window.done(0)
                else:
                    window.close()

    def look():
        found = [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle() == title]
        if found:
            timer.stop()
            QTimer.singleShot(0, lambda: run(found[0]))
        elif time.monotonic() > deadline:
            timer.stop()
            outcome.append(AssertionError(f"no window titled {title!r} showed within {seconds} s"))

    timer.timeout.connect(look)
    timer.start(50)
    open_it()
    wait_for(lambda: bool(outcome), seconds + 300, lambda: f"the steps in the {title!r} window did not end")
    timer.stop()
    if outcome[0] is not None:
        raise outcome[0]


def money(text: str) -> Decimal:
    """A Cost as shown ($1,234.50, or ($150.40) for a negative one) as an exact decimal."""
    number = Decimal(text.strip("()$").replace(",", ""))
    return -number if text.startswith("(") else number


def blended(values: list[int], colours: list[str]) -> list[tuple]:
    """Excel's 3-colour scale worked out again in exact fractions: the lowest value, the median and the highest are
    the three points; a value between two points gets each channel of their colours at t of the way, rounded half up.
    Each value: (it, the two points it is between, t, its fill)."""
    points = [min(values), statistics.median(values), max(values)]
    rgb = [tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5)) for colour in colours]
    found = []
    for v in values:
        i = 0 if v <= points[1] else 1
        t = Fraction(v - points[i], points[i + 1] - points[i])
        channels = [math.floor(a + (b - a) * t + Fraction(1, 2)) for a, b in zip(rgb[i], rgb[i + 1])]
        found.append((v, (points[i], points[i + 1]), t, "#" + "".join(f"{x:02x}" for x in channels)))
    return found


def test_a_look_imported_from_a_reference_email_eml_and_msg(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: the look of a table imported from a reference email (.eml and Outlook .msg)",
              ASKED_IMPORT)
    p.idea("Import look from file… in Table settings takes the look of the table in a file you pick: a .css, an "
           ".html page, an email saved as .eml, or an Outlook message saved as .msg. It sets the same settings the "
           "form shows (font, size, padding, borders, the header row, the stripes), once: the flow never reads the "
           "file again.")
    p.idea("Everything in the file it does not take is listed, each with why: what Outlook does not show, what would "
           "be fetched from the internet, what applies to one column only. Nothing is dropped silently.")
    p.why_simplest("css_inline, the CSS inliner Taskloom's emails already use, works out the CSS that reaches each "
                   "cell of the reference's table; the look most cells of each part share becomes the block's own "
                   "settings, so there is no second way of styling a table.")
    p.alternative("Keep a link to the file and read it at each run",
                  "A server run would need the file, and a change to the file would change the emails with no "
                  "change to the flow. Copied once, the flow file holds the whole look.")
    p.alternative("Read the reference's CSS rules as text, property by property",
                  "The cascade decides which rule reaches a cell (th versus td, nth-child, a class); css_inline "
                  "works that out as a mail program does.")
    p.fits("The import is one step of Undo, and touches no column, rule or row setting.")
    p.fits("It never uses the network: the @import of a web font is listed as not taken, never fetched.")

    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))  # (the `win` fixture's Taskloom folder, for every run)
    p.step("Open success.yaml, whose stylize holds the example of the first proof (the Success % rules, the FAILED "
           "row, Cost in $), press ▶ Run now and click stylize.")
    tab = open_flow(win, monkeypatch, env.root / "success.yaml", flow_of(WANTED))
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 1)
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run")
    before = copy.deepcopy(config_of(tab))

    reference = eml(env.root, "team-report.eml", REFERENCE)
    p.step("Press Import look from file… in Table settings and pick refs/team-report.eml: a made-up weekly email "
           "whose table is styled by the <style> in its HTML part (the last step shows it).")
    Importing(win, monkeypatch, reference).taken()
    frame = import_report(win)
    mockup = approved(p, "8-import.png")
    whole = down_to(win, frame)
    picture = side_by_side(qtbot, ("Approved (mockup picture 8, a look imported: its sample)", crop(mockup, 232, 742)),
                           ("Taskloom now: the sample", crop(without_above(win, sample(win), whole), 0,
                                                             sample(win).height() + 16)))
    p.shot(picture, "After the import, beside the approved picture: the sample at once in the email's look, the "
                    "header row #1f4e79 in capitals, grey stripes; your rules' colours kept.")
    table = data_table(win)
    p.check("The sample's header row: TEAM, STATUS, … in capitals, filled #1f4e79",
            grid(win)[0] == [h.upper() for h in HEADERS] and fill_of(table, 0, 0) == LOOK_FILL)
    p.check("The sample's stripes: Billing, Reports and Mobile (every second row) #f2f2f2, the others not",
            [fill_of(table, r, 0) for r in (2, 4, 6)] == ["#f2f2f2"] * 3
            and "#f2f2f2" not in [fill_of(table, r, 0) for r in (1, 3, 5)])
    p.check("The import changed no column, rule or row setting",
            all(config_of(tab).get(key) == before.get(key) for key in ("columns", "order", "rules", "first_rows",
                                                                       "empty_text")))
    settings_group = group(win, "Table settings")
    picture = side_by_side(qtbot, ("Approved (mockup picture 8: Table settings)", crop(mockup, 744, 1196)),
                           ("Taskloom now: Table settings, down to what the import says",
                            without_above(win, settings_group, whole)))
    p.shot(picture, "Under Table settings, beside the approved picture: what the import took and what it did not, "
                    "each with why.")
    p.note("Not as in the mockup: it says (its only table) where the mockup says (its first table): this email "
           "holds one table.")
    said_now = props_said(win)
    p.check("Properties says: Imported the look of team-report.eml (its only table). Taken once: the flow never "
            "reads the file again.", "Imported the look of team-report.eml (its only table). Taken once: the flow "
                                     "never reads the file again." in " ".join(said_now.split()))
    p.check("Not taken, each once and with why: the @import of fonts.example.test, the hover's rgba() colour, "
            "border-radius, box-shadow, the font Inter (Arial taken), and td.amount's text-align",
            lists(said_now, *NOT_TAKEN) and len(listed(said_now)) == 6)
    p.check("The web font's @import says it was never fetched",
            any("fonts.example.test" in what and "never fetched" in why for what, why in listed(said_now)))
    from_eml = look_of_flow(tab)

    message = write_msg(env.root / "refs" / "team-report.msg", html=REFERENCE.encode("ascii"))
    p.step("Press Import look from file… again and pick refs/team-report.msg: the same email saved from Outlook.")
    Importing(win, monkeypatch, message).taken()
    said_now = props_said(win)
    p.shot(import_report(win), "What Properties says after the import of the .msg.")
    p.check("Properties says: Imported the look of team-report.msg (its only table)",
            "Imported the look of team-report.msg (its only table)" in " ".join(said_now.split()))
    p.check("The .msg gives the same look and the same six lines not taken",
            look_of_flow(tab) == from_eml and lists(said_now, *NOT_TAKEN) and len(listed(said_now)) == 6)

    p.step("Delete the refs folder (both files), Save, and press ▶ Run now: the look was copied into the flow once.")
    shutil.rmtree(env.root / "refs")
    save(win)
    run_now(win, qtbot, tab)
    p.check("With both files gone, the run succeeded and sent its email",
            tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The email the run sent: the reference's look, your rules' colours.")
    p.check("The email's header row: TEAM, STATUS, RUNS, SUCCESS %, COST, LAST RUN, NOTES, each filled #1f4e79 with "
            "white bold text", styled.names == [h.upper() for h in HEADERS]
            and all(c.style.get("background-color") == LOOK_FILL and c.style.get("color") == "#ffffff"
                    and c.style.get("font-weight") == "bold" for c in styled.header))
    p.check("The email's Team column: Billing, Reports and Mobile #f2f2f2 (the stripes)",
            [styled.rows[i][0].style.get("background-color") for i in (1, 3, 5)] == ["#f2f2f2"] * 3)
    every = [cell for cells in (styled.header, *styled.rows) for cell in cells]
    p.check("Every cell of the email: Arial first, 15px, 15px padding, a 1px solid #000000 border",
            all(c.style.get("font-family", "").startswith("Arial") and c.style.get("font-size") == "15px"
                and c.style.get("padding-top") == "15px"
                and "1px solid #000000" in [c.style.get(f"border-{s}") for s in ("top", "right", "bottom", "left")]
                for c in every))
    p.check("Your rules still colour Success %: green, amber ×4, red, and Archive's red row",
            [c.style.get("background-color") for c in styled.column("SUCCESS %")] == SUCCESS_FILLS)
    p.check("Every style in the email is on the fixed list Outlook reads", on_the_list(p, html))
    reader.close()

    p.step("Look at the two files: the <style> the import read, and the look it wrote into stylize in success.yaml.")
    p.text("The <style> of team-report.eml's HTML part", REFERENCE_CSS)
    p.text("What the import set in stylize (the whole table, the header row, the stripes)",
           yaml.safe_dump(from_eml, sort_keys=False, allow_unicode=True))
    p.check("success.yaml names neither team-report file: the look is in the flow, copied once",
            "team-report" not in (env.root / "success.yaml").read_text(encoding="utf-8"))
    for each in win.tabs_list():
        each.doc.dirty = False


def test_totals_rows_worked_out_from_the_values_shown(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: totals rows, as Excel's Total Row, in the sample and in the email", ASKED_TOTALS)
    p.idea("Totals rows go under the table, as Excel's Total Row: each cell of a totals row picks its own metric for "
           "its column (Sum, Average, Median, Minimum, Maximum, Range, counts, Most common, Standard deviation, "
           "Variance, Percentile), a text you type such as Total, or nothing.")
    p.idea("A metric is worked out from the values as the cells show them, in exact decimals, so a reader can work "
           "it out again from the table; empty cells are skipped. With only the first rows shown, the totals cover "
           "every row and the note under the table says so.")
    p.why_simplest("Each totals row is a list of cells in the block's settings, set in the Totals rows group or by "
                   "clicking a totals cell in the sample; the same code writes them in the sample and the email.")
    p.alternative("A Python Code block that adds the totals as rows of the data",
                  "Its rows would be styled and coloured by the rules as data rows, and a change of a column's "
                  "format would not change them.")
    p.fits("Totals rows are bold with a line above by default and have their own scope, The totals rows; the rules "
           "neither style nor count them.")

    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    p.step("Open success.yaml with the example of the first proof and Rows: only the first 6. Press ▶ Run now and "
           "click stylize.")
    tab = open_flow(win, monkeypatch, env.root / "success.yaml", flow_of({**WANTED, "first_rows": 6}))
    run_now(win, qtbot, tab)
    p.check("The run succeeded", tab.runs[-1].status == "success")
    click_block(tab, "stylize")
    shows_rows(win, 6, "only the first 6 rows")

    p.step("In Totals rows press Add a totals row (its Team cell says Total) and pick Sum for Runs, Average for "
           "Success % and Sum for Cost. Press Add a totals row again, type Median in its Team cell and press Enter, "
           "and pick Median for Runs and for Success %.")
    click(button(group(win, TOTALS), "Add a totals row"))
    wait_for_totals(tab, [{"Team": typed("Total")}], "Add a totals row")
    choose(in_form(win, 1, "Runs"), "Sum")
    choose(in_form(win, 1, "Success %"), "Average")
    choose(in_form(win, 1, "Cost"), "Sum")
    click(button(group(win, TOTALS), "Add a totals row"))
    type_in(in_form(win, 2, "Team"), "Median")
    choose(in_form(win, 2, "Runs"), "Median")
    choose(in_form(win, 2, "Success %"), "Median")
    totals = [{"Team": typed("Total"), "Runs": metric("sum"), "success_pct": metric("average"), "Cost": metric("sum")},
              {"Team": typed("Median"), "Runs": metric("median"), "success_pct": metric("median")}]
    wait_for_totals(tab, totals, "the two totals rows set in the form")
    p.check("The flow holds the two totals rows: Total (Runs sum, Success % average, Cost sum) and Median (Runs and "
            "Success % median)", config_of(tab)["totals_rows"] == totals)

    shown = [s for s in SHOWN if s]
    average = (sum(Decimal(s) for s in shown) / len(shown)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    median = statistics.median([Decimal(s) for s in shown])
    cost = sum(money(c) for c in COSTS)
    worked = [["Total", "", f"{sum(RUNS_ALL):,}", f"{average:.2f}", f"${cost:,.2f}", "", ""],
              ["Median", "", f"{statistics.median(RUNS_ALL):,}", f"{median:.2f}", "", "", ""]]
    p.text("Worked out again here from the cells as shown, all 7 rows (Archive's empty Success % skipped)",
           f"Runs: {' + '.join(f'{v:,}' for v in RUNS_ALL)} = {sum(RUNS_ALL):,}; the median of the 7: "
           f"{statistics.median(RUNS_ALL):,}\n"
           f"Success %: ({' + '.join(shown)}) / {len(shown)} = {average:.2f}; the median of the 6: halfway between "
           f"the middle two, 80.00 and 95.00: {median:.2f}\n"
           f"Cost: {' + '.join(COSTS)} = ${cost:,.2f}")
    wait_for(lambda: grid(win)[-2:] == worked, QUICK, lambda: f"the sample's last rows: {grid(win)[-2:]}")
    mockup = approved(p, "15-totals.png")
    picture = side_by_side(qtbot, ("Approved (mockup picture 15, totals rows: the Totals rows group)",
                                   crop(mockup, 1676, 1968)),
                           ("Taskloom now: the Totals rows group", group(win, TOTALS).grab().toImage()))
    p.shot(picture, "The Totals rows group beside the approved picture: each totals row's cells, one under each "
                    "column, and Add a totals row, Remove the last, Line above them.")
    p.note("Not as in the mockup: the grid shows one totals row; Median's row is under its scroll bar, and its wider "
           "columns scroll sideways.")

    p.step("Click Total's Success % in the sample: the bar's scope is The totals rows, and it shows that cell's "
           "list. Open the list.")
    p.check(f"The sample's totals rows: Total {worked[0][2]}, {worked[0][3]}, {worked[0][4]}; Median "
            f"{worked[1][2]}, {worked[1][3]}: as worked out again here", grid(win)[-2:] == worked)
    p.check("The sample shows the 6 rows, then the 2 totals rows", len(grid(win)) == 1 + 6 + 2)
    click_sample(win, on_text("Success %", 7))
    selects(win, TOTALS_SCOPE, "a click on Total's Success %")
    combo = bar_list(win, 1, "Success %")
    p.check("The bar shows Totals row 1, Success %: Average", combo.currentText() == "Average")
    scroll_to_end(win)
    view, table = sample(win), data_table(win)
    padded = table.cellAt(7, 0).format().toTableCellFormat()
    note = view.document().find("Showing 6 of 7 rows; totals cover all 7.")
    p.check("Scrolled to its end, the sample shows Total's and Median's rows and the note whole",
            not note.isNull() and rect_at(view, note.selectionEnd()).bottom() < view.viewport().height()
            and rect_at(view, table.cellAt(7, 0).firstCursorPosition().position()).top()
            >= padded.topPadding() + padded.topBorder())
    combo.showPopup()
    settle()
    popup = combo.view().window()
    image = without_above(win, sample(win), down_to_open(win, group(win, TOTALS), popup))
    bottom = popup.mapToGlobal(QPoint(0, popup.height())).y() - sample(win).mapToGlobal(QPoint(0, 0)).y() + 16
    combo.hidePopup()
    settle()
    picture = side_by_side(qtbot, ("Approved (mockup picture 15: the sample and the bar)", crop(mockup, 280, 1070)),
                           ("Taskloom now: the sample and the bar, its list open", crop(image, 0, bottom)))
    p.shot(picture, "Totals rows beside the approved picture: the sample scrolled to its end, Total and Median under "
                    "the 6 rows shown, bold with a line above, and the note; the bar for The totals rows with Total's "
                    "Success % list open.")
    p.note("Not as in the mockup: the sample is at most 460 px high and scrolls, so here it is scrolled to its end; "
           "the mockup draws it whole.")
    p.note(START_FROM)

    p.step("Save and press ▶ Run now. Look at the email it sends.")
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The email: the first 6 rows, then Total and Median of all 7, and the note.")
    texts = [[t.replace(NBSP, " ") for t in row_] for row_ in styled.texts()]
    p.check("The email's totals rows are the ones worked out again here", texts[-2:] == worked)
    p.check("The note under the email's table: Showing 6 of 7 rows; totals cover all 7.",
            styled.note == "Showing 6 of 7 rows; totals cover all 7.")
    first, second = styled.rows[6], styled.rows[7]
    p.check("The totals rows are bold; the body rows are not",
            all(c.style.get("font-weight") == "bold" for c in first + second)
            and not any(c.style.get("font-weight") in ("bold", "700") for row_ in styled.rows[:6] for c in row_))
    p.check("A line above the totals: Total's top border is wider than a body row's",
            all(top_border(c)[0] > top_border(styled.rows[5][0])[0] for c in first))
    p.check("The rules do not colour the totals: Total's 86.95 and Median's 87.50 have no rule's fill",
            all(row_[3].style.get("background-color") not in (GREEN, AMBER, RED) for row_ in (first, second)))
    p.check("Every style in the email is on the fixed list Outlook reads", on_the_list(p, html))
    reader.close()
    for each in win.tabs_list():
        each.doc.dirty = False


def test_a_colour_scale_in_the_rules_list(proof, smtp, env, win, qtbot, monkeypatch):
    p = proof("Table Stylizer: a colour scale, as Excel's, in the sample and in the email", ASKED_SCALES)
    p.idea("Colour scale is a kind of rule for a number column: 2 or 3 colours (Excel's red, yellow and green at "
           "first); the ends are the column's lowest and highest numbers as shown, or numbers you type, and the "
           "middle the median or a number you type. Each cell gets the colour blended for its number; an empty cell "
           "none.")
    p.why_simplest("It is one more kind in the rules list, set in the same rule editor and kept in the same rules "
                   "setting; the blend is worked out by the code that writes the cells' fills.")
    p.alternative("A rule per band (below 100 red, 100 to 500 amber …)",
                  "Many rules for one column, and a band's cells all one colour: the scale shows where a number lies "
                  "between the ends.")
    p.fits("It sits in the rules list like any rule: one lower in the list wins on the cells both colour.")

    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    p.step("Open success.yaml with the example of the first proof, press ▶ Run now and click stylize. Select Runs in "
           "Columns, press Add rule… under Rules and choose Colour scale in When it is.")
    tab = open_flow(win, monkeypatch, env.root / "success.yaml", flow_of(WANTED))
    run_now(win, qtbot, tab)
    p.check("The run succeeded", tab.runs[-1].status == "success")
    click_block(tab, "stylize")
    shows_rows(win, 7, "after the run")
    select_column(win, "Runs")
    click(button(group(win, "Rules"), "Add rule…"))
    choose(one(row(rule_box(win), "When it is:"), QComboBox), "Colour scale")
    worked = blended(RUNS_ALL, EXCEL)
    fills = [fill for *_, fill in worked]
    wait_for(lambda: sample_fills(win, "Runs") == fills, QUICK,
             lambda: f"the sample's Runs fills: {sample_fills(win, 'Runs')}, not {fills}")
    mockup = approved(p, "16-colour-scale.png")
    whole = down_to(win, rule_box(win))
    picture = side_by_side(qtbot, ("Approved (mockup picture 16, a colour scale: Rules)", crop(mockup, 1742, 2368)),
                           ("Taskloom now: Rules, the new rule open", without_above(win, group(win, "Rules"), whole)))
    p.shot(picture, "The colour scale beside the approved picture: Rule 5 of 5, on Runs, Soft red → Soft yellow → "
           "Soft green, each place from the data.")
    p.note("Not as in the mockup: Column shows Runs as text, not as a button.")
    rule = {k: v for k, v in config_of(tab)["rules"][-1].items() if v is not None and v is not False}
    p.check("The flow holds a fifth rule: Runs, colour scale, #f8696b → #ffeb84 → #63be7b",
            len(config_of(tab)["rules"]) == 5
            and rule == {"columns": ["Runs"], "kind": "colour_scale", "colours": EXCEL})
    p.check("The rule is Rule 5 of 5 and reads Runs: colour scale, Soft red → Soft yellow → Soft green",
            rule_box(win).title() == "Rule 5 of 5"
            and reads(rule_box(win)) == "Runs: colour scale, Soft red → Soft yellow → Soft green")
    p.check("Its item in the list says fill blended: lowest 12, median 512, highest 2,315",
            "fill blended: lowest 12, median 512, highest 2,315" in rule_items(win)[-1])

    p.step("Look at the sample's Runs: each cell's fill is worked out again here.")
    p.text("Each Runs cell's fill worked out again here (the points 12, 512 and 2,315; t of the way between two; "
           "each channel rounded half up)",
           "\n".join(f"{v:>5,}  between {a:,} and {b:,}  t = {float(t):.4f}  {fill}" for v, (a, b), t, fill in worked))
    picture = side_by_side(qtbot, ("Approved (mockup picture 16: the sample)", crop(mockup, 262, 774)),
                           ("Taskloom now: the sample", crop(without_above(win, sample(win), whole), 0,
                                                             sample(win).height() + 16)))
    p.shot(picture, "The sample beside the approved picture: Runs blended from red (12) through yellow (512) to "
                    "green (2,315).")
    p.check("The sample's Runs fills are the ones worked out again here: " + ", ".join(fills),
            sample_fills(win, "Runs") == fills)
    settings_group = group(win, "Table settings")
    picture = side_by_side(qtbot, ("Approved (mockup picture 16: Table settings)", crop(mockup, 774, 1134)),
                           ("Taskloom now: Table settings", settings_group.grab().toImage()))
    p.shot(picture, "Table settings under the sample, beside the approved picture.")
    p.note(START_FROM)

    p.step("Save and press ▶ Run now. Look at the email it sends.")
    save(win)
    run_now(win, qtbot, tab)
    p.check("The run succeeded and sent its email", tab.runs[-1].status == "success" and len(smtp.messages) == 2)
    html = html_of(smtp.messages[-1])
    styled = read(html)
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The email: Runs blended as in the sample; Archive's Runs red from the scale (lower in the list "
                   "than the FAILED row's rule).")
    p.check("The email's Runs fills are the ones worked out again here",
            [c.style.get("background-color") for c in styled.column("Runs")] == fills)
    p.check("Every style in the email is on the fixed list Outlook reads", on_the_list(p, html))
    reader.close()
    for each in win.tabs_list():
        each.doc.dirty = False


def test_the_table_look_in_settings_for_every_table_taskloom_writes(proof, smtp, env, win, qtbot, monkeypatch,
                                                                    look_as_found):
    p = proof("Table look in Settings: the look of every table Taskloom writes on this computer", ASKED_LOOK)
    p.idea("Tools > Settings… has a Table look row: Edit… opens a window with the Stylizer's sample and style bar on "
           "a made-up table, for the whole table, the header row, the body and the stripes, with More…, Import "
           "from a file… and Reset to Taskloom's look. OK and Save keep it in table-look.yaml in the Taskloom folder.")
    p.idea("It is the look of every table Taskloom writes on this computer: a table in Send Email or an HTML "
           "Template, Taskloom's run notices, and whatever a Table Stylizer leaves unset.")
    p.why_simplest("The window is the Stylizer's own sample and style bar, without columns and rules; the look is the "
                   "same four settings a Stylizer has, read by the one code that writes every table.")
    p.alternative("Set the look in each flow (a Table Stylizer before every Send Email)",
                  "Every flow would need one, and a change of the house look would mean changing every flow.")
    p.fits("The sample in the window does not change with the editor's theme: it is the email's own page.")
    p.fits("A Stylizer's own settings still win over it, so a flow styled on purpose stays as it is.")

    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    page = env.root / "looks" / "team-report.html"
    page.parent.mkdir()
    page.write_text(LOOK_PAGE, encoding="utf-8")
    picks(monkeypatch, page)

    p.step("Open Tools > Settings….")
    seen = {}

    def settings(dialog):
        seen["image"] = dialog.grab().toImage()
        seen["rows"] = form_labels(dialog)
        seen["note"] = [plain(w) for w in row(dialog, ROW) if isinstance(w, QLabel) and visible(w)]
        press_in(dialog, "Cancel")

    in_settings(win, settings)
    picture = side_by_side(qtbot, ("Approved (mockup picture 17a, Settings)", approved(p, "17a-settings.png")),
                           ("Taskloom now: Settings", seen["image"]))
    p.shot(picture, "Settings beside the approved picture: the Table look row under Theme, with Edit… and what it is "
                    "for.")
    labels = seen["rows"]
    p.check("Settings' row Table look is directly under Theme",
            ROW in labels and "Theme" in labels and labels.index(ROW) == labels.index("Theme") + 1)
    p.check(f"The row says: {ROW_NOTE}", ROW_NOTE in seen["note"])

    def scope_open(name: str) -> dict:
        got = {}

        def do(window):
            showing(window)
            got["html"] = look_sample(window).toHtml()
            click_cell(window, 0, 0)
            look_selects(window, "Header row", "a click on the sample's header row")
            scope = look_scope(window)
            got["items"] = [scope.itemText(i) for i in range(scope.count())]
            scope.showPopup()
            settle()
            got["image"] = with_popup(window, scope.view().window())
            scope.hidePopup()
            settle()
            press_in(window, "Cancel")

        theme(win, name)
        in_look_window(win, do, "Cancel")
        return got

    p.step("Choose the Light theme in Settings. Then Settings > Table look: Edit…, click the sample's header row and "
           "open the style bar's Scope list.")
    light = scope_open("Light")
    picture = side_by_side(qtbot, ("Approved (mockup picture 17, the Table look window)",
                                   approved(p, "17-table-look.png")),
                           ("Taskloom now: the Table look window", light["image"]))
    p.shot(picture, "The Table look window beside the approved picture: the made-up table, the header row selected, "
                    "the Scope list open on Whole table, Header row, Body and Stripes.")
    p.check("The Scope list: Whole table, Header row, Body, Stripes (no columns)",
            light["items"] == ["Whole table", "Header row", "Body", "Stripes"])

    p.step("The same in the Dark theme.")
    dark = scope_open("Dark")
    picture = side_by_side(qtbot, ("Approved (mockup picture 17, dark)", approved(p, "17-table-look-dark.png")),
                           ("Taskloom now: the Table look window, Dark theme", dark["image"]))
    p.shot(picture, "The window in the Dark theme beside the approved picture: the sample is the email's page, white, "
                    "as in the Light theme.")
    p.check("The sample's page is the same in the Light and the Dark theme", light["html"] == dark["html"])
    theme(win, "Light")

    p.step("Settings > Table look: Edit…, press Import from a file… and pick looks/team-report.html (the last step "
           "shows its <style>), then OK, and Save in Settings.")
    got = {}

    def import_page(window):
        showing(window)
        press_in(window, IMPORT)
        wait_for(lambda: "Not taken:" in look_said(window) and header_fill(window) == LOOK_FILL, 30,
                 lambda: f"after the import the window says: {look_said(window)}")
        got["image"] = window.grab().toImage()
        got["said"] = look_said(window)
        press_in(window, "OK")

    in_look_window(win, import_page, "Save")
    picture = side_by_side(qtbot, ("Approved (mockup picture 17c, after the import)",
                                   approved(p, "17c-import-result.png")), ("Taskloom now", got["image"]))
    p.shot(picture, "After the import, beside the approved picture: the sample in the page's look and the list of "
                    "what was not taken; Cancel would keep the table look as it was.")
    p.note("Not as in the mockup: (its only table) where it says (its first table), as this page holds one table; "
           "each column width not taken on its own line; Send to server… greyed until this look is saved (OK, then "
           "Save in Settings), as it sends the saved look.")
    words = " ".join(got["said"].split())
    p.check("The window says: Imported the look of team-report.html (its only table). Taken once: Taskloom never "
            "reads the file again.", "Imported the look of team-report.html (its only table). Taken once: Taskloom "
                                     "never reads the file again." in words)
    p.check("Not taken, with why: the four column widths and td.amount's text-align (this page has no columns), "
            "border-radius and the hover's rgba() colour",
            lists(got["said"], re.compile(r"\b120\s*px"), re.compile(r"\b100\s*px"), "td.amount", "border-radius",
                  "rgba") and len(listed(got["said"])) == 7)
    p.check("It says: Cancel keeps the table look as it was.", "Cancel keeps the table look as it was." in words)
    kept = read_look(env.home)

    p.step("Run supplies.yaml with taskloom run: a Python Code table (Item, Count) put in Send Email's body.")
    supplies = write_flow(env.root / "supplies.yaml", {"data": python_table(SUPPLIES), "mail": mail("Supplies")},
                          ["data.table -> mail.body"])
    done = env.taskloom("run", supplies)
    p.check("taskloom run supplies.yaml succeeded and sent one email", done.returncode == 0 and len(smtp.messages) == 1)
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "Send Email's table in the Table look: the header row #1f4e79 in capitals, 14 px, Toner's row "
                   "striped.")
    cells, _ = email_cells(html_of(smtp.messages[-1]))
    p.check("Send Email's table: ITEM and COUNT on #1f4e79 in white, 14 px, 8 px padding, Toner's row #f2f2f2",
            [c["text"] for c in cells[0]] == ["ITEM", "COUNT"]
            and all(c["fill"] == LOOK_FILL and c["color"] == "#ffffff" for c in cells[0])
            and all(c["size"] == 14 and c["padding_top"] == 8 for r in cells for c in r)
            and [c["fill"] for c in cells[2]] == ["#f2f2f2"] * 2)
    reader.close()

    p.step("Turn on run notices (Email notifications to me@example.com, sent with mailer) and run nightly.yaml with "
           "taskloom run --notify.")
    nightly = notices(env)
    done = env.taskloom("run", nightly, "--notify")
    p.check("The run succeeded and its notice was sent: [Taskloom] nightly succeeded",
            done.returncode == 0 and len(smtp.messages) == 2
            and smtp.messages[-1]["Subject"] == "[Taskloom] nightly succeeded")
    reader, _ = email_picture(qtbot, smtp.messages[-1])
    p.shot(reader, "The run notice: its table of blocks in the Table look.")
    cells, _ = email_cells(html_of(smtp.messages[-1]))
    p.check("The notice's table: its header row on #1f4e79 in capitals, 14 px",
            all(c["fill"] == LOOK_FILL and c["text"] == c["text"].upper() for c in cells[0])
            and all(c["size"] == 14 for r in cells for c in r))
    reader.close()

    p.step(f"Look at the two files: the <style> the import read, and {LOOK_FILE} in the Taskloom folder as OK and "
           "Save wrote it.")
    p.text("The <style> of team-report.html (its table also has four column widths)", LOOK_CSS)
    p.text(f"{LOOK_FILE} in the Taskloom folder", yaml.safe_dump(kept, sort_keys=False, allow_unicode=True))
    p.check(f"{LOOK_FILE} holds the header row filled #1f4e79, white, in capitals; 14 px, 8 px padding; stripes "
            "#f2f2f2", kept.get("header", {}).get("fill") == LOOK_FILL and kept["header"].get("color") == "#ffffff"
            and kept["header"].get("case") == "upper" and kept.get("table", {}).get("size") == 14
            and kept["table"].get("padding_top") == 8 and kept.get("stripes", {}).get("fill") == "#f2f2f2")


@pytest.mark.linux_proof(NOT_ON_WINDOWS)
def test_send_the_table_look_to_servers(proof, env, smtp, servers, looks, win, qtbot, monkeypatch, look_as_found):
    p = proof("Table look: Send to server…, each server's state, and the same email there as here", ASKED_LOOK)
    p.idea("Send to server… in the Table look window lists each SSH server connection with the state of its table "
           "look: Same as this computer, Different, Not sent yet, Could not connect (and why), or Taskloom there "
           "older than 0.47.0, which cannot be ticked. The ones that differ or have none are ticked at first.")
    p.idea("Send copies this computer's saved look into the Taskloom folder of each server ticked, and the rows show "
           "their new states; the next run there uses it, so the same flow sends the same email there as here.")
    p.why_simplest("It goes over each server connection as cards are sent, to two server commands, taskloom look "
                   "status and taskloom look receive; each state is asked of the server as the window opens.")
    p.alternative("Copy table-look.yaml to each server by hand",
                  "Easy to forget one, and nothing would show which servers have which look.")
    p.fits("The look sent is the one saved here: while the window holds a change not kept with OK and Save, Send to "
           "server… waits.")
    if sys.platform == "win32":
        pytest.skip(f"Not shown on Windows. {NOT_ON_WINDOWS} CI shows this proof on Linux.")

    monkeypatch.setenv("TASKLOOM_HOME", str(env.home))
    made = {server.name: server for server in servers(*NAMES, older=("archive-01",), closed=("edge-01",))}
    p.step("Five SSH server connections, the mockup's, each a test server on this computer: batch-01, batch-02 and "
           "reports-01 run this Taskloom; edge-01's port has nothing listening; archive-01 runs Taskloom 0.46.1.")

    def set_look(css: Path, fill: str):
        picks(monkeypatch, css)

        def do(window):
            press_in(window, IMPORT)
            wait_for(lambda: header_fill(window) == fill, 30, lambda: f"the header row is {header_fill(window)}")
            press_in(window, "OK")

        in_look_window(win, do, "Save")

    def visit(steps):
        def do(window):
            in_window("Send to server", lambda: button_of(window, "Send to server…").click(), steps)
            press_in(window, "Cancel")

        shown = len(win.message_boxes)
        in_look_window(win, do, "Cancel")
        for box in win.message_boxes[shown:]:
            p.note(f"A message box after Send: {box}")
        del win.message_boxes[shown:]

    def states_of(dialog) -> dict[str, str]:
        return {name: shown.state for name, shown in send_rows(dialog).items()}

    got = {}

    def first(dialog):
        got["first"] = {name: shown.state for name, shown in states(dialog).items()}
        got["first image"] = dialog.grab().toImage()
        tick_only(dialog, {"batch-01", "batch-02"})
        send(win, dialog, Session())
        got["first sent"] = states_of(dialog)

    p.step("Import looks/team-1.css (a header row #1f4e79) in the Table look window, OK, Save. Send to server…: each "
           "server's state at first. Tick batch-01 and batch-02 only, and Send.")
    set_look(looks[0], FILLS[0])
    visit(first)
    p.shot(side_by_side(qtbot, ("Taskloom now: Send to server, the first time", got["first image"])),
           "Send to server the first time: no server has a table look yet; edge-01 could not be reached and says why; "
           "archive-01's Taskloom is too old, its tick greyed.")
    p.check("Before Send: batch-01, batch-02 and reports-01 Not sent yet; edge-01 Could not connect (why); archive-01 "
            "older than 0.47.0", {**got["first"], "edge-01": ""} == {"batch-01": NOT_SENT, "batch-02": NOT_SENT,
                                                                     "reports-01": NOT_SENT, "edge-01": "",
                                                                     "archive-01": OLDER}
            and bool(COULD_NOT_SAID.fullmatch(got["first"]["edge-01"])))
    p.check("After Send: batch-01 and batch-02 Same as this computer",
            got["first sent"]["batch-01"] == SAME and got["first sent"]["batch-02"] == SAME)

    def second(dialog):
        got["second"] = {name: shown.state for name, shown in states(dialog).items()}
        tick_only(dialog, {"batch-01"})
        send(win, dialog, Session())

    p.step("Import looks/team-2.css (a header row #7030a0), OK, Save. Send to server…: tick batch-01 only, and Send.")
    set_look(looks[1], FILLS[1])
    visit(second)
    p.check("With the new look here, batch-01 and batch-02 were Different",
            got["second"]["batch-01"] == DIFFERENT and got["second"]["batch-02"] == DIFFERENT)

    def third(dialog):
        shown = states(dialog)
        got["third"] = {name: each.state for name, each in shown.items()}
        got["ticked"] = ticked(shown)
        got["image"] = dialog.grab().toImage()
        click_tick(dialog, "archive-01")
        got["archive ticked"] = send_rows(dialog)["archive-01"].ticked
        send(win, dialog, Session())
        got["after"] = states_of(dialog)
        got["after image"] = dialog.grab().toImage()

    p.step("Open Send to server… again: the mockup's five states. Click archive-01's tick, then Send.")
    visit(third)
    picture = side_by_side(qtbot, ("Approved (mockup picture 17b, Send to server)",
                                   approved(p, "17b-send-to-server.png")), ("Taskloom now", got["image"]))
    p.shot(picture, "Send to server beside the approved picture: each server connection with the state of its table "
                    "look; batch-02 and reports-01 ticked at first; archive-01 greyed.")
    p.note("Not as in the mockup: edge-01's why is the connection error of its test server here, which has nothing "
           "listening, where the mockup says timed out after 10 s.")
    why = got["third"]["edge-01"]
    p.check("batch-01 Same as this computer, batch-02 Different, reports-01 Not sent yet, edge-01 Could not connect "
            "with why, archive-01 Taskloom there is older than 0.47.0: update it first",
            {**got["third"], "edge-01": ""} == {"batch-01": SAME, "batch-02": DIFFERENT, "reports-01": NOT_SENT,
                                                "edge-01": "", "archive-01": OLDER}
            and bool(COULD_NOT_SAID.fullmatch(why)))
    p.check("Ticked at first: batch-02 and reports-01, the ones that differ or have none yet",
            got["ticked"] == {"batch-02", "reports-01"})
    after = side_by_side(qtbot, ("Taskloom now: after Send", got["after image"]))
    p.shot(after, "After Send: batch-02 and reports-01 Same as this computer; edge-01 and archive-01 as they were.")
    p.note(f"edge-01 says in full: {why}")
    p.check("A click on archive-01's tick leaves it unticked", got["archive ticked"] is False)
    p.check("After Send: batch-02 and reports-01 Same as this computer, edge-01 and archive-01 as they were",
            got["after"]["batch-02"] == SAME and got["after"]["reports-01"] == SAME
            and got["after"]["archive-01"] == OLDER and bool(COULD_NOT_SAID.fullmatch(got["after"]["edge-01"])))

    p.step("Run report.yaml (a Python Code table into Send Email's body) here, and with batch-02's Taskloom folder "
           "as a run there does.")
    here, there = email_here(env, smtp), email_there(env, smtp, made["batch-02"])
    shown = [email_picture(qtbot, msg)[0] for msg in smtp.messages[-2:]]
    left = [reader.grab().toImage().copy(0, 0, 360, reader.height()) for reader in shown]  # the table, not the margin
    p.shot(side_by_side(qtbot, ("Run here (the left of the email)", left[0]),
                        ("Run with batch-02's Taskloom folder", left[1])),
           "The two emails: the same table in the look sent, its header row #7030a0.")
    for reader in shown:
        reader.close()
    p.check("The email from batch-02's Taskloom folder is the same as the one from here, HTML and plain text",
            here == there)
    cells, _ = email_cells(here[0])
    p.check("Both have the header row #7030a0, the look sent", all(c["fill"] == FILLS[1] for c in cells[0]))
