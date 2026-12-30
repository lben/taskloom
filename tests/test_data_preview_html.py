"""A text output that is HTML shows as a page in Data preview (docs/promises/run-values.yaml, HP-1 and HP-2): the page,
or its code with the switch on Source; a large one opens as Source; and showing a page fetches, reads and runs nothing.

Through real runs in the real editor (Run now, a click on the block on the canvas, Data preview as it is on screen).
What a page would fetch is counted by a server of this computer that the page names; what it would read, by files of
the test: a picture that is all red, a style sheet that makes the text green, and the time each was last read.

What is a page: what an HTML Template and a Table Stylizer give, always; any other text only when it begins, after white
space and comments, with a doctype, with an HTML tag that is also closed (<b>Late</b> orders is a page, <p> is a tag is
text), or with a tag that HTML never closes (<br>, <img>).
1 KB is 1,024 bytes, as everywhere in Taskloom (docs/guide.md, Check File)."""

import base64
import contextlib
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QContextMenuEvent, QDesktopServices, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QTextEdit  # noqa: E402

from taskloom.config import Home  # noqa: E402
from tests.mouse import double_click_at  # noqa: E402
from tests.table_stylizer_output import python_table, stylizer  # noqa: E402
from tests.test_api_request import request, serving, success  # noqa: E402
from tests.test_docs_help import UrlCatcher  # noqa: E402
from tests.test_find_bar import check_text, open_find, text_matches  # noqa: E402
from tests.test_log_in_context import run_now, under  # noqa: E402
from tests.test_long_output_rest import Heartbeat, arrives, open_from_history, press_show_all  # noqa: E402
from tests.test_panels_in_context import nothing_in_the_preview, runs_listed, texts  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually, open_the_editor  # noqa: E402
from tests.test_table_stylizer_sample import picture  # noqa: E402
from tests.test_run_history_values import BACK, click_run  # noqa: E402
from tests.test_theme import as_found, choose  # noqa: E402
from tests.test_zoom_panes import IN, NORMAL, OUT, bigger, fit, pointer_over, text_pane, wheel  # noqa: E402
from tests.test_zoom_panes import press as press_keys  # noqa: E402

assert as_found  # (a fixture these tests use: each leaves the application's theme as it was)

PAGE, SOURCE, TEXT, TABLE = "Page", "Source", "as text, no switch", "as a table, no switch"
KB = 1024
WIDE, HIGH = 360, 72  # the pictures' size on the page


# --- what Data preview shows ------------------------------------------------------------------------------------------

def page_of(win) -> QTextEdit | None:
    """The page on screen in Data preview; None: there is none. (For the build: Qt's own HTML view, a QTextBrowser or
    a QTextEdit, inside the tab, hidden while the code, a text or a table is shown.)"""
    pages = [view for view in win.preview.findChildren(QTextEdit) if view.isVisibleTo(win.preview)]
    assert len(pages) < 2, f"Data preview shows {len(pages)} pages"
    return pages[0] if pages else None


def buttons(win) -> dict[str, QAbstractButton]:
    """Every button on screen in Data preview, by its text. (For the build: the switch is two buttons, Page and Source,
    of which the one chosen is checked; nothing of it shows for what is not HTML.)"""
    return {button.text(): button for button in win.preview.findChildren(QAbstractButton)
            if button.isVisibleTo(win.preview) and not win.preview.view.isAncestorOf(button)}  # (its corner is one)


def shows(win) -> str:
    """How Data preview shows the output on screen: PAGE, SOURCE, TEXT or TABLE."""
    page, box, grid = (view is not None and view.isVisibleTo(win.preview)
                       for view in (page_of(win), win.preview.text, win.preview.view))
    assert [page, box, grid].count(True) == 1, f"on screen together: page {page}, text {box}, table {grid}"
    switch = {name: button.isChecked() for name, button in buttons(win).items() if name in (PAGE, SOURCE)}
    if not switch:
        assert not page, "a page with no switch"
        return TEXT if box else TABLE
    how = PAGE if page else SOURCE
    assert switch == {PAGE: page, SOURCE: box}, f"Data preview shows {how}, the switch says {switch}"
    return how


def reads(win) -> str:
    """The words on screen under Data preview's label: the page's, or the box's."""
    page = page_of(win)
    return (page or win.preview.text).toPlainText().replace("\u2028", "\n").replace("\xa0", " ")


def says(win) -> str:
    """The words on screen over the page or the code."""
    return " ".join(label.text() for label in win.preview.findChildren(QLabel) if label.isVisibleTo(win.preview))


def says_large(said: str, size: int) -> bool:
    """Does `said` give the reason a page of `size` bytes opened as Source, with its size? (For the build: these are
    the words of the picture agreed on.)"""
    found = re.search(r"This page is large \((\d[\d.,]*) (KB|MB)\), so it opened as Source\. Page can take several "
                      r"seconds to draw it, and Taskloom does not answer until then\.", said)
    return bool(found) and abs(float(found[1].replace(",", "")) * {"KB": KB, "MB": KB * KB}[found[2]] / size - 1) < 0.06


# --- what the user does -----------------------------------------------------------------------------------------------

def look_at(win, qtbot, tab, block: str):
    """Click `block` on the canvas, with Data preview in front."""
    win.bottom_tabs.setCurrentWidget(win.preview)
    under(win, qtbot, tab, block)


def press(win, name: str):
    """Press Page, Source or Back to the latest."""
    assert name in buttons(win), f"Data preview has no button {name}, only {list(buttons(win))}"
    QTest.mouseClick(buttons(win)[name], Qt.LeftButton)
    QApplication.processEvents()


def copied(win) -> str:
    """The whole of Data preview's text box, as Ctrl+A and Ctrl+C copy it (each line ends in \\n there)."""
    box = win.preview.text
    QApplication.clipboard().setText("")
    QTest.mouseClick(box.viewport(), Qt.LeftButton)
    QTest.keyClick(box, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(box, Qt.Key_C, Qt.ControlModifier)
    return QApplication.clipboard().text()


def copy_by_the_menu(page: QTextEdit, at):
    """Right-click the page at `at` and click Copy in the menu that opens."""
    where = page.viewport().mapToGlobal(at)
    QApplication.sendEvent(page.viewport(), QContextMenuEvent(QContextMenuEvent.Mouse, at, where))
    menu = QApplication.activePopupWidget()
    assert menu, "a right-click on the page opens no menu"
    (copy,) = [item for item in menu.actions() if item.text().replace("&", "").split("\t")[0] == "Copy"]
    assert copy.isEnabled()
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(copy).center())


def pasted() -> dict[str, str]:
    """{kind: what a program that pastes that kind gets}, of every kind on the clipboard: an email program takes the
    HTML, if there is any, a text editor the words."""
    data = QApplication.clipboard().mimeData()
    return {kind: bytes(data.data(kind)).decode("utf-8", "replace") for kind in data.formats()}


# --- the flows --------------------------------------------------------------------------------------------------------

def python(code: str, takes=(), gives=()) -> dict:
    return {"type": "logic.python", "config": {"inputs": list(takes), "outputs": list(gives), "code": code}}


def template(text: str, **names: str) -> dict:
    """An HTML Template block; `names`: the output each {{name}} shows, as block.port."""
    return {"type": "reports.html_template",
            "config": {"names": {output: name for name, output in names.items()}, "template": text}}


def flow_of(path: Path, blocks: dict, edges=()) -> Path:
    """manual and `blocks`, six to a row on the canvas; manual starts each block that nothing else leads to."""
    led_to = {edge.split(" -> ")[1].split(".")[0] for edge in edges}
    placed = {name: {**spec, "ui": {"x": 560 * (n % 6), "y": 420 * (n // 6)}}
              for n, (name, spec) in enumerate({"manual": MANUAL, **blocks}.items())}
    edges = [*edges, *(f"manual.start -> {name}.after" for name in blocks if name not in led_to)]
    path.write_text(yaml.safe_dump({"blocks": placed, "edges": edges}, sort_keys=False, allow_unicode=True),
                    encoding="utf-8")
    return path


def giving(outputs: dict[str, str]) -> dict:
    """A Python Code block for each text, that gives it."""
    return {name: python(f"text = {text!r}", gives=["text"]) for name, text in outputs.items()}


def ran(win, qtbot, flow: Path, ends="success"):
    """`flow` opened and run once, to its end; its tab."""
    tab = win.open_flow(flow)
    run_now(win, qtbot, tab)
    assert tab.runs[-1].status == ends, win.log.text.toPlainText()[-1500:]
    return tab


def reading(name: str) -> str:
    """Code that gives, as `text`, the file `name` beside the flow exactly as it is."""
    return f"text = open({name!r}, encoding='utf-8', newline='').read()"


# --- HP-1: what is a page, and what is not ----------------------------------------------------------------------------

ORDERS = 'table = pl.DataFrame({"Region": ["North", "South"], "Orders": [312, 204]})'
WHOLE = """
 \t
<!DOCTYPE html>
<html><head><title>Daily</title><style>h1 { color: #204060; }</style></head>
<body><h1>Orders of 28 December</h1><p>Paid &amp; sent: <b>312</b></p></body></html>
"""
PIECE = "<p>Good morning,<br>these are the orders: 3 &lt; 4.</p>\n<ul><li>North</li><li>Málaga 🙂</li></ul>\n"


def not_as_agreed(win, given: str, words: list[str]) -> str:
    """'' when Data preview, on a block that gave `given`, opens with the page, its `words` on it and no tag; Source
    gives the code exactly, and Page the page again; else what is wrong."""
    if (how := shows(win)) != PAGE:
        return f"opens {how}"
    page = reads(win)
    if missing := [word for word in words if word not in page]:
        return f"the page lacks {missing}: {page[:200]!r}"
    if re.search(r"</?\w+[^>]*>", page):
        return f"tags on the page: {page[:200]!r}"
    press(win, SOURCE)
    if (how := shows(win)) != SOURCE:
        return f"Source pressed: {how}"
    if (code := copied(win)) != given:
        return f"Source holds {code[:200]!r}, not {given[:200]!r}"
    press(win, PAGE)
    return "" if (shows(win), reads(win)) == (PAGE, page) else f"Page pressed again: {shows(win)}, {reads(win)[:200]!r}"


@pytest.mark.invariant("HP-1")
def test_html_opens_as_a_page_and_source_shows_its_code_exactly_as_the_block_gave_it(win, qtbot, tmp_path):
    """You click a block that gave a whole page (blank lines before it), a piece of one, words after a bold one, a
    table in capitals, a page or a piece with a comment before it, words after a line break or a picture (tags that HTML
    never closes), a Table Stylizer's table, an HTML Template's email, or an Inspect that passed one on: Data preview
    shows it as a page. Source shows its code, which Ctrl+A, Ctrl+C copy to the last character (the Stylizer's
    is one line of over 2,000); Page shows the page again."""
    gives = {"whole": WHOLE, "piece": PIECE, "bold": "<b>Late</b> orders", "class": '\n<p class="a">Late</p> orders',
             "capitals": "<TABLE BORDER=1><TR><TD>North</TD><TD>312</TD></TR></TABLE>",
             "comment": "<!-- The daily mail,\n     sent at 7 -->\n<!DOCTYPE html>\n<html><body>Orders</body></html>",
             "comment_tag": "<!-- late ones --><p>Late: 3</p>", "break": "<br>Good morning",
             "image": '<img src="logo.png" alt="Logo"> Orders of today'}
    keep = "\n".join(f"open('{name}.html', 'w', encoding='utf-8', newline='').write(str({name}))"
                     for name in ("styled", "mail"))
    flow = flow_of(tmp_path / "pages.yaml", {
        **giving(gives), "data": python_table(ORDERS), "styled": stylizer(),
        "mail": template("<h2>Orders by region</h2>{{data}}<p>Kind regards</p>", data="data.table"),
        "look": {"type": "logic.inspect"}, "keep": python(keep, ["styled", "mail"])},
        ["data.table -> styled.table", "data.table -> mail.data", "piece.text -> look.value",
         "styled.html -> keep.styled", "mail.html -> keep.mail"])
    tab = ran(win, qtbot, flow)
    for name in ("styled", "mail"):
        gives[name] = (tmp_path / f"{name}.html").read_bytes().decode()
    gives["look"] = PIECE
    assert max(map(len, gives["styled"].split("\n"))) > 2000
    words = {"whole": ["Orders of 28 December", "Paid & sent: 312"], "capitals": ["North", "312"],
             "bold": ["Late orders"], "class": ["Late", "orders"], "comment": ["Orders"], "comment_tag": ["Late: 3"],
             "break": ["Good morning"], "image": ["Orders of today"],
             "piece": ["Good morning,\nthese are the orders: 3 < 4.", "North", "Málaga 🙂"],
             "look": ["Good morning,", "Málaga 🙂"], "styled": ["Region", "South", "312"],
             "mail": ["Orders by region", "South", "312", "Kind regards"]}

    wrong = {}
    for block in words:
        look_at(win, qtbot, tab, block)
        if problem := not_as_agreed(win, gives[block], words[block]):
            wrong[block] = problem
    assert wrong == {}


@pytest.mark.invariant("HP-1")
def test_what_an_html_template_gives_is_a_page_whatever_it_begins_with(win, qtbot, tmp_path):
    """The two emails that HTML Template's own examples show start with a bold word and with plain words; one says
    only words, with no tag; one starts with a tag that is never closed. What the block gives is HTML: a page."""
    mails = {"bold": "<b>Daily sales</b><br>Good morning, the figures are below.<br>{{data}}",
             "words": "Good morning, please see the figures below<br>{{data}}<br>thank you",
             "only_words": "Nothing to report today", "not_closed": "<p> is a tag"}
    words = {"bold": ["Daily sales", "Region", "312"], "words": ["Good morning, please", "South", "thank you"],
             "only_words": ["Nothing to report today"], "not_closed": ["is a tag"]}
    tab = ran(win, qtbot, flow_of(tmp_path / "email.yaml", {
        "data": python_table(ORDERS),
        **{name: template(text, **({"data": "data.table"} if "{{data}}" in text else {}))
           for name, text in mails.items()}}, ["data.table -> bold.data", "data.table -> words.data"]))
    opened, lacks = {}, {}
    for block in mails:
        look_at(win, qtbot, tab, block)
        opened[block], lacks[block] = shows(win), [word for word in words[block] if word not in reads(win)]
    assert (opened, lacks) == (dict.fromkeys(mails, PAGE), dict.fromkeys(mails, []))


@pytest.mark.invariant("HP-1")
def test_the_error_page_a_web_server_answers_with_opens_as_a_page(win, qtbot, tmp_path, monkeypatch):
    """An API Request that takes a 404 gets the server's own error page, as nginx writes it (its lines end in \\r\\n):
    the output `response` is a page, with its code under Source."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    error = ("<html>\r\n<head><title>404 Not Found</title></head>\r\n<body>\r\n<center><h1>404 Not Found</h1></center>"
             "\r\n<hr><center>nginx</center>\r\n</body>\r\n</html>\r\n")
    with serving() as api:
        api.on("/gone", 404, error.encode(), {"Content-Type": "text/html"})
        tab = ran(win, qtbot, flow_of(tmp_path / "api.yaml", {"call": request(f"{api.base}/gone",
                                                                             success("200-299, 404"))}))
    look_at(win, qtbot, tab, "call")
    win.preview.ports.setCurrentText("response")
    assert (shows(win), reads(win).split()) == (PAGE, ["404", "Not", "Found", "nginx"])
    press(win, SOURCE)
    assert (shows(win), reads(win)) == (SOURCE, error.replace("\r\n", "\n"))


@pytest.mark.invariant("HP-1")
def test_text_that_only_looks_like_html_shows_as_text_as_before(win, qtbot, tmp_path):
    """Comparisons, SQL, code, a CSV, JSON, XML (also after a comment), an address in < >, a sentence with one
    bold word, one that begins with a tag that is not closed, the path of an HTML file, a dictionary and a list that
    hold HTML: each is text, whole, with no Page and Source."""
    page = tmp_path / "report.html"
    page.write_text("<h1>The file's own words</h1>", encoding="utf-8")
    gives = {"compared": "a < b and b > c", "none": "<none>", "sql": "SELECT a FROM t WHERE a<b AND c>d",
             "code": "List<int> x = new List<int>();", "bold_word": "Late orders: <b>3</b> of 40",
             "is_a_tag": "<p> is a tag", "not_found": "<table> not found", "only_closed": "</p> closes <p>",
             "address": "<orders@example.com> wrote: 3 < 4", "p_value": "<p-value> 0.03", "check": "<pre-check> failed",
             "table_name": "<table_name> was not found", "class_": "<class 'int'>",
             "xml": '<?xml version="1.0"?>\n<orders><order id="1"/></orders>',
             "xml_bare": '<orders>\n  <order id="1"><title>Pens</title></order>\n</orders>',
             "xml_comment": '<!-- made at 7 -->\n<orders><order id="1"/></orders>',
             "csv": 'region,note\nNorth,"<b>late</b>"\n', "csv_less": '<10,"<p>few</p>"\n>20,many\n',
             "json": '{"a": "<b>"}', "log": "07:00 <table> not found\n</html>", "path": str(page),
             "nothing": "", "blank": " \n"}
    kept = {"dictionary": '{\n  "page": "<h1>Orders</h1>"\n}', "several": '[\n  "<h1>Orders</h1>"\n]'}
    tab = ran(win, qtbot, flow_of(tmp_path / "texts.yaml", {
        **giving(gives), "dictionary": python("d = {'page': '<h1>Orders</h1>'}", gives=["d"]),
        "several": python("d = ['<h1>Orders</h1>']", gives=["d"])}))

    wrong = {}
    for block, text in {**gives, **kept}.items():
        look_at(win, qtbot, tab, block)
        if (shows(win), copied(win)) != (TEXT, text):
            wrong[block] = (shows(win), copied(win))
    assert wrong == {}


@pytest.mark.invariant("HP-1")
def test_after_a_page_a_table_a_file_an_error_and_a_log_message_show_as_before(win, qtbot, tmp_path):
    """You look at a page, then click a block that gave a table (the grid), one that wrote a file (its path), one that
    failed with an HTML answer in its error (its error as text), then press "show all" under a long HTML message in the
    Log (the message, whole, as text): none has Page and Source, and the page is gone. The page's block shows its page
    again after each."""
    lines = "<table>\n" + "\n".join(f"<tr><td>{n}</td></tr>" for n in range(300)) + "\n</table>"
    error = "<html><body><h1>500 Server Error</h1></body></html>"
    tab = ran(win, qtbot, flow_of(tmp_path / "mixed.yaml", {
        **giving({"page": PIECE}), "data": python_table(ORDERS),
        "file": {"type": "data.write_file", "config": {"path": "orders.csv"}},
        "fails": python(f"raise ValueError({error!r})"), "prints": python(f"print({lines!r})")},
        ["data.table -> file.table"]), ends="failed")

    seen = {}
    for block in ("data", "file", "fails"):
        look_at(win, qtbot, tab, "page")
        assert shows(win) == PAGE
        look_at(win, qtbot, tab, block)
        seen[block] = shows(win)
        assert "Good morning" not in texts(win.preview)
        assert {"data": "", "file": "orders.csv", "fails": error}[block] in reads(win)
    look_at(win, qtbot, tab, "page")
    assert shows(win) == PAGE
    under(win, qtbot, tab, "prints")
    press_show_all(win)
    seen["log message"] = shows(win)
    assert eventually(qtbot, lambda: reads(win) == lines), reads(win)[:200]
    assert seen == {"data": TABLE, "file": TEXT, "fails": TEXT, "log message": TEXT}


# --- HP-1: Page and Source from one output to the next ----------------------------------------------------------------

def numbered(gives: dict[str, str]) -> dict:
    """A Python Code block that waits for go.txt, then gives each text of `gives` with the number in n.txt for its #."""
    return python("import os, time\nwhile not os.path.exists('go.txt'):\n    time.sleep(0.05)\n"
                  "n = open('n.txt').read()\n"
                  + "\n".join(f"{name} = {text!r}.replace('#', n)" for name, text in gives.items()), gives=list(gives))


def run_numbered(win, qtbot, tab, n: int) -> int:
    """A run in which numbered's blocks give `n`; its number in Run history."""
    (tab.doc.path.parent / "n.txt").write_text(str(n))
    (tab.doc.path.parent / "go.txt").write_text("")
    return run_now(win, qtbot, tab)


@pytest.mark.invariant("HP-1")
def test_source_once_picked_stays_through_new_runs_and_another_output_or_block_opens_as_a_page(win, qtbot, tmp_path):
    """You pick Source on a page and run the flow twice: each time the new code is there, still on Source; with Page
    picked, the next run's page. With Source picked you go to the block's other output, to one that is not HTML (no
    switch), to another block, and back to each: each opens as a page. As a new run starts, the page of the run before
    leaves Data preview, and the switch too."""
    tab = win.open_flow(flow_of(tmp_path / "switch.yaml", {
        "two": numbered({"first": "<h1>first #</h1>", "second": "<h1>second #</h1>", "note": "note #"}),
        "other": numbered({"text": "<h1>other #</h1>"})}))
    run_numbered(win, qtbot, tab, 1)
    seen = []

    def go(step, *args):
        step(*args)
        seen.append((shows(win), reads(win)))

    to_block, to_output = (lambda name: look_at(win, qtbot, tab, name)), win.preview.ports.setCurrentText
    for step, to in ((to_block, "two"), (to_output, "second"), (to_output, "note"), (to_output, "first"),
                     (to_block, "other"), (to_block, "two")):
        go(step, to)
        if SOURCE in buttons(win):
            go(press, win, SOURCE)
    assert seen == [(PAGE, "first 1"), (SOURCE, "<h1>first 1</h1>"), (PAGE, "second 1"), (SOURCE, "<h1>second 1</h1>"),
                    (TEXT, "note 1"), (PAGE, "first 1"), (SOURCE, "<h1>first 1</h1>"),
                    (PAGE, "other 1"), (SOURCE, "<h1>other 1</h1>"), (PAGE, "first 1"), (SOURCE, "<h1>first 1</h1>")]

    look_at(win, qtbot, tab, "other")
    seen.clear()
    for n, picked in ((2, SOURCE), (3, None), (4, PAGE), (5, None)):
        if picked:
            press(win, picked)
        go(run_numbered, win, qtbot, tab, n)
    assert seen == [(SOURCE, "<h1>other 2</h1>"), (SOURCE, "<h1>other 3</h1>"), (PAGE, "other 4"), (PAGE, "other 5")]

    (tmp_path / "go.txt").unlink()
    win.run_action.trigger()
    assert eventually(qtbot, lambda: nothing_in_the_preview(win) == ""), nothing_in_the_preview(win)
    left = (page_of(win), list(buttons(win)))
    (tmp_path / "go.txt").write_text("")
    qtbot.waitUntil(lambda: not tab.running and len(tab.runs) == 6, timeout=30_000)
    assert left == (None, [])
    assert eventually(qtbot, lambda: reads(win) == "other 5") and shows(win) == PAGE


@pytest.mark.invariant("HP-1")
def test_an_earlier_runs_page_from_run_history_also_after_the_editor_opens_again(win, qtbot, tmp_path):
    """The flow ran twice, and you picked Source. A double-click on the first run in Run history: Data preview shows
    that run's page, and its code under Source. You close the editor, open it again and double-click the second run:
    its page."""
    flow = flow_of(tmp_path / "again.yaml", {"makes": python("text = f\"<h1>orders {open('n.txt').read()}</h1>\"",
                                                             gives=["text"])})
    tab, runs = win.open_flow(flow), []
    for n in (1, 2):
        (tmp_path / "n.txt").write_text(str(n))
        runs.append(run_now(win, qtbot, tab))
    look_at(win, qtbot, tab, "makes")
    assert (shows(win), reads(win)) == (PAGE, "orders 2")
    press(win, SOURCE)

    open_from_history(win, qtbot, runs[0])
    look_at(win, qtbot, tab, "makes")
    assert (shows(win), reads(win)) == (PAGE, "orders 1")
    press(win, SOURCE)
    assert (shows(win), copied(win)) == (SOURCE, "<h1>orders 1</h1>")

    win.close()
    again = open_the_editor(qtbot, win.home)
    tab = again.open_flow(flow)
    open_from_history(again, qtbot, runs[1])
    look_at(again, qtbot, tab, "makes")
    assert (shows(again), reads(again)) == (PAGE, "orders 2")


@pytest.mark.invariant("HP-1")
def test_one_click_on_an_earlier_run_and_back_to_the_latest_each_open_as_a_page(win, qtbot, tmp_path):
    """With the block selected and Source picked, one click on the first run's row in Run history: Data preview has
    that run's page, and its code under Source. Back to the latest, pressed there: the last run's page."""
    tab, runs = win.open_flow(flow_of(tmp_path / "row.yaml", {
        "makes": python("text = f\"<h1>orders {open('n.txt').read()}</h1>\"", gives=["text"])})), []
    for n in (1, 2):
        (tmp_path / "n.txt").write_text(str(n))
        runs.append(run_now(win, qtbot, tab))
    look_at(win, qtbot, tab, "makes")
    press(win, SOURCE)
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    assert eventually(qtbot, lambda: set(runs) <= set(runs_listed(win)))
    click_run(win, runs[0])
    win.bottom_tabs.setCurrentWidget(win.preview)
    assert (shows(win), reads(win)) == (PAGE, "orders 1")
    press(win, SOURCE)
    assert (shows(win), copied(win)) == (SOURCE, "<h1>orders 1</h1>")
    press(win, BACK)
    assert (shows(win), reads(win)) == (PAGE, "orders 2")


# --- HP-1: a large page -----------------------------------------------------------------------------------------------

def page_of_size(size: int, letter: str = "a") -> str:
    """A page of exactly `size` bytes in UTF-8, from The start to The end, its words of `letter`s."""
    start, end = "<h1>The start</h1>", "<p>The end</p>"
    line = f"<p>{(letter * 9 + ' ') * 9}</p>\n"
    room = size - len(start) - len(end)
    lines, rest = divmod(room, len(line.encode()))
    text = start + line * lines + "\n" * rest + end
    assert len(text.encode()) == size
    return text


@pytest.mark.invariant("HP-1")
def test_a_page_over_200_kb_opens_as_source_says_why_and_page_still_draws_it(win, qtbot, tmp_path):
    """Pages of one byte under 200 KB and of 200 KB open as a page, and nothing is said. One byte over, and one with
    fewer than 200,000 letters that are two bytes each, open as Source: over the code stands that the page is large,
    its size, and that Page can take several seconds, in which Taskloom does not answer. The only buttons are Page and
    Source, and Page draws it to its end."""
    pages = {"under": page_of_size(200 * KB - 1), "exactly": page_of_size(200 * KB), "over": page_of_size(200 * KB + 1),
             "accents": page_of_size(300 * KB, "é")}
    assert len(pages["accents"]) < 200_000
    for name, text in pages.items():
        (tmp_path / f"{name}.html").write_bytes(text.encode())
    tab = ran(win, qtbot, flow_of(tmp_path / "sizes.yaml", {name: python(reading(f"{name}.html"), gives=["text"])
                                                            for name in pages}))
    opened, wrong = {}, {}
    for block, text in pages.items():
        look_at(win, qtbot, tab, block)
        opened[block], said, only = shows(win), says(win), sorted(buttons(win))
        if only != [PAGE, SOURCE]:
            wrong[block] = f"buttons {only}"
        elif opened[block] == SOURCE:
            if not says_large(said, len(text.encode())):
                wrong[block] = f"says {said!r}"
            elif not arrives(qtbot, win, text, 20):
                wrong[block] = "Source is not the whole code"
            press(win, PAGE)
        elif "is large" in said:
            wrong[block] = f"says {said!r} over a page"
        if block not in wrong and not (eventually(qtbot, lambda: shows(win) == PAGE, 60_000)
                                       and reads(win).startswith("The start") and reads(win).endswith("The end")):
            wrong[block] = f"Page shows {shows(win)}, {reads(win)[:40]!r} to {reads(win)[-40:]!r}"
    assert (opened, wrong) == ({"under": PAGE, "exactly": PAGE, "over": SOURCE, "accents": SOURCE}, {})


def in_tables(page: str, levels: int) -> str:
    """`page` with `levels` tables around it, each in the only cell of the next, as emails are laid out."""
    return ('<table width="100%" cellspacing="0"><tr><td align="center" style="padding:8px">' * levels + page
            + "</td></tr></table>" * levels)


def rows(count: int, cells: int, words: str = "North", closed: bool = True) -> str:
    """A table of `count` rows of `cells` cells with `words` in each; not `closed`: no </td> and no </tr>, which HTML
    allows."""
    row = "<tr>" + f"<td>{words}{'</td>' if closed else ''}" * cells + ("</tr>" if closed else "")
    return f"<table>{row * count}</table>"


def newsletter(sections: int, levels: int) -> str:
    """An email laid out as newsletters are: in tables down to `levels` inside one another, in each section two columns
    of a picture, a heading, a text and a button, and around each section the table that only Outlook reads, in
    comments."""
    button = in_tables('<a href="https://example.com/news">Read more</a>', levels - 4)
    column = ('<table width="100%"><tr><td><img src="https://example.com/news.png" width="260" height="120"></td></tr>'
              f'<tr><td><h3>News of the week</h3></td></tr><tr><td>{"What is new this week, and why. " * 6}</td></tr>'
              f"<tr><td>{button}</td></tr></table>")
    section = ('<!--[if mso]><table width="600"><tr><td><![endif]--><table width="100%"><tr>'
               + f'<td width="50%" valign="top">{column}</td>' * 2
               + "</tr></table><!--[if mso]></td></tr></table><![endif]-->")
    return in_tables(f'<table width="600"><tr><td>{section * sections}</td></tr></table>', 1)


@pytest.mark.invariant("HP-1")
def test_a_page_slow_to_draw_opens_as_source_says_why_and_page_still_draws_it(win, qtbot, tmp_path):
    """Pages of under 200 KB that take well over a second to draw, as the time doubles with each table around a table:
    100 rows in 8 tables (5 KB; also after other tables), rows whose cells are never closed, long texts, and one table
    of 37,000 cells. Each opens as Source: over the code stands that the page is slow to draw, why, and that Page can
    take several seconds, even minutes, in which Taskloom does not answer. The only buttons are Page and Source, and
    Page draws the page to its end."""
    pages = {"tables": in_tables(rows(100, 3), 7), "after_others": in_tables(rows(1, 1) * 9 + rows(100, 3), 7),
             "not_closed": in_tables(rows(200, 4, closed=False), 6),
             "long_texts": in_tables(rows(100, 4, "Some words of a longer text in a cell. " * 5), 3),
             "one_table": "<table>" + ("<tr>" + "<td>a" * 10) * 3700 + "</table>"}
    for name, text in pages.items():
        assert len(text) < 200 * KB, name
        (tmp_path / f"{name}.html").write_text(text + "<p>The end</p>", encoding="utf-8", newline="")
    tab = ran(win, qtbot, flow_of(tmp_path / "slow.yaml", {name: python(reading(f"{name}.html"), gives=["text"])
                                                           for name in pages}))
    why = ("This page is slow to draw (many table cells, or tables inside tables), so it opened as Source. Page can "
           "take several seconds, even minutes, to draw it, and Taskloom does not answer until then.")
    seen = {}
    for block in pages:
        look_at(win, qtbot, tab, block)
        seen[block] = shows(win), why in says(win), sorted(buttons(win))
    assert seen == {block: (SOURCE, True, [PAGE, SOURCE]) for block in pages}

    look_at(win, qtbot, tab, "tables")
    press(win, PAGE)
    assert eventually(qtbot, lambda: shows(win) == PAGE, 60_000) and reads(win).endswith("The end"), shows(win)
    assert "slow to draw" not in says(win)


@pytest.mark.invariant("HP-1")
def test_ordinary_emails_and_long_tables_open_as_pages(win, qtbot, tmp_path):
    """A newsletter of 20 sections, its tables 8 inside one another (with those that only Outlook reads in comments), a
    report of 100 rows in an email's 3 tables, a table of 1,500 rows, short paragraphs after a </table> too many, and
    a page whose tables are all in a comment: each opens as a page, and nothing is said."""
    pages = {"newsletter": newsletter(20, 8), "report": in_tables(rows(100, 6, "North west"), 3),
             "long_table": rows(1500, 5), "paragraphs": "<p>Good morning</p></table>" + "<p>a" * 45_000,
             "in_a_comment": "<p>Good morning</p><!--" + in_tables(rows(100, 3), 11) + "-->"}
    for name, text in pages.items():
        assert len(text) < 200 * KB, name
        (tmp_path / f"{name}.html").write_text(text, encoding="utf-8", newline="")
    tab = ran(win, qtbot, flow_of(tmp_path / "ordinary.yaml", {name: python(reading(f"{name}.html"), gives=["text"])
                                                               for name in pages}))
    seen = {}
    for block in pages:
        look_at(win, qtbot, tab, block)
        seen[block] = shows(win), "opened as Source" in says(win)
    assert seen == {block: (PAGE, False) for block in pages}


@pytest.mark.invariant("HP-1")
def test_page_picked_on_a_large_page_is_for_that_result_only(win, qtbot, tmp_path):
    """You press Page on a large page and it is drawn; you click another block, a small page, then the first again: it
    is on Source, with the reason, and the small page had none. You press Page and run the flow again: the new large
    page opens as Source, with the reason. The next run gives a small page there: a page, and nothing is said."""
    large = page_of_size(210 * KB)
    (tmp_path / "large.html").write_bytes(large.encode())
    tab = ran(win, qtbot, flow_of(tmp_path / "back.yaml", {"large": python(reading("large.html"), gives=["text"]),
                                                           **giving({"small": PIECE})}))

    def on_source_with_the_reason() -> bool:
        return shows(win) == SOURCE and says_large(says(win), len(large))

    def draw():
        press(win, PAGE)
        assert eventually(qtbot, lambda: shows(win) == PAGE, 60_000) and reads(win).endswith("The end")

    look_at(win, qtbot, tab, "large")
    assert on_source_with_the_reason(), (shows(win), says(win))
    draw()
    look_at(win, qtbot, tab, "small")
    assert shows(win) == PAGE and "is large" not in says(win), says(win)
    look_at(win, qtbot, tab, "large")
    assert on_source_with_the_reason(), (shows(win), says(win))
    draw()
    run_now(win, qtbot, tab)
    assert on_source_with_the_reason(), (shows(win), says(win))
    (tmp_path / "large.html").write_text(PIECE, encoding="utf-8")
    run_now(win, qtbot, tab)
    assert shows(win) == PAGE and "is large" not in says(win), (shows(win), says(win))


@pytest.mark.invariant("HP-1")
def test_with_a_page_of_5_mb_the_editor_keeps_answering(win, qtbot, tmp_path):
    """A click on the block that gave a page of 5 MB: it opens as Source with the reason, all of the code arrives, and
    the window is never held for over 2 s (drawn as a page it is held for half a minute)."""
    text = page_of_size(5 * KB * KB)
    (tmp_path / "huge.html").write_bytes(text.encode())
    tab = ran(win, qtbot, flow_of(tmp_path / "huge.yaml", {"huge": python(reading("huge.html"), gives=["text"])}))
    with Heartbeat() as beat:
        look_at(win, qtbot, tab, "huge")
        arrived = arrives(qtbot, win, text, 20)
    print(f"a page of 5 MB: all of it there after {beat.took:.2f} s, the window held for {beat.longest:.3f} s at most")
    assert shows(win) == SOURCE and says_large(says(win), len(text)), (shows(win), says(win))
    assert arrived
    assert beat.longest <= 2


# --- HP-1: the dark theme ---------------------------------------------------------------------------------------------

@pytest.mark.invariant("HP-1")
def test_in_the_dark_theme_the_page_stays_white_with_dark_words(win, qtbot, tmp_path):
    """Tools > Settings > Theme: Dark, with a page on screen, then the block clicked again after another: the page is
    white with dark words, as an email is; back in Light it is the same."""
    tab = ran(win, qtbot, flow_of(tmp_path / "dark.yaml", giving({"page": PIECE, "other": "words"})))

    def colours() -> tuple[str, bool]:
        """(the colour most of the page is, whether its words are dark on it)."""
        assert shows(win) == PAGE
        points = picture(page_of(win)).reshape(-1, 3)
        found, counts = np.unique(points, axis=0, return_counts=True)
        return "#%02x%02x%02x" % tuple(found[counts.argmax()]), bool((points.max(axis=1) < 96).any())

    look_at(win, qtbot, tab, "page")
    seen = {"light": colours()}
    choose(win, "Dark")
    seen["dark, at once"] = colours()
    look_at(win, qtbot, tab, "other")
    look_at(win, qtbot, tab, "page")
    seen["dark, clicked again"] = colours()
    choose(win, "Light")
    seen["light again"] = colours()
    assert seen == dict.fromkeys(seen, ("#ffffff", True))


# --- HP-1: Find and zoom ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("HP-1")
def test_find_finds_in_the_words_of_the_page_and_in_the_code_under_source(win, qtbot, tmp_path):
    """Ctrl+F on the page: north, three times in its words, is counted, the first shown and marked, and the down arrow
    goes to the next, far down the page; words that a tag and an &amp; part in the code are found; class, which is
    only in the code, is not. On Source, Ctrl+F finds north in the tags too, and class. The page is as it was."""
    rows = "".join(f"<p>row {n}</p>\n" for n in range(80))
    code = (f'<h1 class="north">Orders</h1>\n<p>North</p>\n<p>Paid &amp; <b>sent</b>: 312</p>\n{rows}'
            '<p class="north">North and north</p>\n')
    tab = ran(win, qtbot, flow_of(tmp_path / "find.yaml", giving({"page": code})))
    look_at(win, qtbot, tab, "page")
    assert shows(win) == PAGE
    page, before = page_of(win), reads(win)
    bar = open_find(win, qtbot, page)
    bar.type("north")
    matches = text_matches(page, "north")
    assert (bar.count(), len(matches)) == ("1/3", 3)
    check_text(page, matches, 0)
    bar.click(bar.down)
    assert bar.count() == "2/3" and check_text(page, matches, 1) == 1
    counts = {}
    for words in ("Paid & sent: 312", "class"):
        bar.type(words)
        counts[words] = bar.count()
    assert counts == {"Paid & sent: 312": "1/1", "class": "0 results"}
    bar.key(Qt.Key_Escape)
    assert not bar.shown() and (shows(win), reads(win)) == (PAGE, before)

    press(win, SOURCE)
    bar = open_find(win, qtbot, win.preview.text)
    for words, count in (("north", "1/5"), ("class", "1/2"), ("Paid & sent: 312", "0 results")):
        bar.type(words)
        assert bar.count() == count, words


@pytest.mark.invariant("ZM-1")
@pytest.mark.invariant("ZM-3")
def test_the_page_zooms_with_the_keys_and_the_wheel_and_keeps_its_size(win, qtbot, tmp_path):
    """The pointer over the page: Ctrl + and Ctrl and the wheel make its words bigger, Ctrl - smaller, Ctrl 0 as they
    were. Made bigger, the page of another block and the next run's are as big, and so it is when the editor is opened
    again; its words are the same."""
    flow = flow_of(tmp_path / "zoom.yaml", giving({"page": PIECE, "other": PIECE.replace("Good morning", "Good day")}))
    fit(win)
    tab = ran(win, qtbot, flow)

    def size(window, flow_tab, block: str) -> tuple:
        look_at(window, qtbot, flow_tab, block)
        assert shows(window) == PAGE
        return text_pane("page", page_of(window)).size()

    normal, before = size(win, tab, "page"), reads(win)
    sizes = {}
    pointer_over(page_of(win), "page")
    for name, turn in (("Ctrl +", lambda: press_keys(IN, IN)), ("Ctrl -", lambda: press_keys(OUT)),
                       ("Ctrl 0", lambda: press_keys(NORMAL)), ("the wheel", lambda: wheel(3))):
        turn()
        sizes[name] = text_pane("page", page_of(win)).size()
    assert bigger(sizes["Ctrl +"], sizes["Ctrl -"]) and bigger(sizes["Ctrl -"], normal), (normal, sizes)
    assert sizes["Ctrl 0"] == normal and bigger(sizes["the wheel"], sizes["Ctrl +"]), (normal, sizes)
    assert reads(win) == before
    zoomed = sizes["the wheel"][0]  # (how high its line is: the words of the other page are others)
    assert size(win, tab, "other")[0] == zoomed
    runs = [run_now(win, qtbot, tab)]
    assert text_pane("page", page_of(win)).size()[0] == zoomed

    win.close()
    again = open_the_editor(qtbot, win.home)
    fit(again)
    tab = again.open_flow(flow)
    open_from_history(again, qtbot, runs[0])
    assert size(again, tab, "page")[0] == zoomed


# --- HP-1: a password in the HTML -------------------------------------------------------------------------------------

@pytest.mark.invariant("HP-1")
def test_a_password_in_the_html_shows_as_in_the_log(win, qtbot, tmp_path):
    """An HTML Template and a Python block each put a stored password in their HTML, in the text and in a link's
    address: the page, its code and the Log all have *** in its place."""
    token = "zq7-PlumTree-0931-river"
    Home(win.home.root).set_secret("ORDERS.token", token)
    makes = ("text = f'<p>token {secret(\"ORDERS.token\")}</p><a href=\"https://127.0.0.1/?t={secret(\"ORDERS.token\")}"
             "\">open</a>'\nprint(text)")
    tab = ran(win, qtbot, flow_of(tmp_path / "secret.yaml", {
        "mail": template('<p>token {{secret:ORDERS.token}}</p><a href="https://127.0.0.1/?t={{secret:ORDERS.token}}">'
                         "open</a>"),
        "own": python(makes, gives=["text"])}))
    code = '<p>token ***</p><a href="https://127.0.0.1/?t=***">open</a>'
    for block in ("mail", "own"):
        look_at(win, qtbot, tab, block)
        assert (shows(win), reads(win)) == (PAGE, "token ***\nopen")
        assert token not in page_of(win).toHtml()
        press(win, SOURCE)
        assert (shows(win), copied(win)) == (SOURCE, code)
        assert token not in texts(win)
    assert code in win.log.text.toPlainText()  # what `own` printed


# --- HP-2: nothing is fetched, read or run ----------------------------------------------------------------------------

RED, GREEN = "#ff0000", "#00ff00"
LONG_AGO = 1_500_000_000


class Named:
    """What a page names, in a folder of this computer: banner.png, all red; style.css, which makes the text green;
    script.js, which writes on the page; next.html."""

    def __init__(self, folder: Path):
        folder.mkdir()
        self.folder, self.picture = folder, folder / "banner.png"
        image = QImage(WIDE, HIGH, QImage.Format_RGB32)
        image.fill(QColor(RED))
        assert image.save(str(self.picture))
        (folder / "style.css").write_text("p, td { color: %s; }" % GREEN)
        (folder / "script.js").write_text("document.write('Written by the script');")
        (folder / "next.html").write_text("<p>The next page</p>")
        self.unread()
        (folder / "script.js").read_bytes()  # does this system tell that a file was read? (many a Windows does not)
        self.tells = sys.platform != "win32" and self.were_read() == ["script.js"]
        self.unread()

    def unread(self):
        for file in self.folder.iterdir():
            os.utime(file, (LONG_AGO, LONG_AGO + 1000))

    def were_read(self) -> list[str]:
        """The files read since unread()."""
        return sorted(file.name for file in self.folder.iterdir() if file.stat().st_atime != LONG_AGO)

    def serve(self, api):
        for name, kind in (("banner.png", "image/png"), ("style.css", "text/css"), ("next.html", "text/html"),
                           ("script.js", "text/javascript")):
            api.on(f"/{name}", 200, (self.folder / name).read_bytes(), {"Content-Type": kind})


def on_a_share(path: Path) -> str:
    r"""`path` as \\host\share names it: on Windows this computer's own share of the drive, which is the same file; else
    a share that is not there."""
    drive = path.drive.rstrip(":") or "C"
    return rf"\\localhost\{drive}$" + str(path)[len(path.drive):].replace("/", "\\")


def coloured(drawn: np.ndarray, colour: str) -> int:
    """How many points of the page are `colour`, or nearly."""
    wanted = [int(colour[n:n + 2], 16) for n in (1, 3, 5)]
    return int((np.abs(drawn.astype(int) - wanted).max(axis=2) < 60).sum())


def grey_box(drawn: np.ndarray) -> tuple[int, int] | None:
    """The width and height of the grey box on the page: of the colour most of it is besides its white, when that is a
    grey and fills its place; None: there is none."""
    points = drawn.astype(int)
    packed = points[..., 0] << 16 | points[..., 1] << 8 | points[..., 2]
    colours, counts = np.unique(packed[packed != 0xffffff], return_counts=True)
    if not len(colours):
        return None
    most = int(colours[counts.argmax()])
    parts = most >> 16, most >> 8 & 255, most & 255
    ys, xs = np.where(packed == most)
    wide, high = int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1
    grey = max(parts) - min(parts) <= 16 and 96 <= sum(parts) / 3 <= 245
    return (wide, high) if grey and counts.max() >= 0.6 * wide * high else None


@pytest.fixture
def drawn_words(monkeypatch) -> list[str]:
    """Every text drawn with QPainter.drawText from here on, the canvas's own apart: what a grey box says, when its
    words are drawn in it (words that are part of the page's own text, or of a tip over it, count too: says_on_page)."""
    words, draw = [], QPainter.drawText

    def spy(self, *args):
        if Path(sys._getframe(1).f_code.co_filename).name != "canvas.py":
            words.extend(part for part in args if isinstance(part, str))
        return draw(self, *args)

    monkeypatch.setattr(QPainter, "drawText", spy)
    return words


@pytest.mark.invariant("HP-2")
def test_a_grey_box_stands_where_a_picture_would_be_and_nothing_is_fetched_or_read(win, qtbot, tmp_path, monkeypatch):
    r"""Pages that name a picture on a web server, by file://, by its plain path, by its name beside the program's
    folder, and on a share (\\host\share), one that holds it written out (data:), and one whose size the page does not
    give: each has a grey box, of the picture's size where the page gives it. The server gets no request, no picture is
    read, and none shows."""
    named = Named(tmp_path / "named")
    monkeypatch.chdir(named.folder)
    sized = f'width="{WIDE}" height="{HIGH}"'
    with serving() as api:
        named.serve(api)
        places = {"web": f"{api.base}/banner.png", "file": QUrl.fromLocalFile(str(named.picture)).toString(),
                  "plain": str(named.picture), "beside": "banner.png", "share": on_a_share(named.picture),
                  "slashes": on_a_share(named.picture).replace("\\", "/"),
                  "data": f"data:image/png;base64,{base64.b64encode(named.picture.read_bytes()).decode()}"}
        pages = {name: f'<p>Good morning</p><img src="{at}" {sized} alt="">' for name, at in places.items()}
        pages["no_size"] = f'<p>Good morning</p><img src="{named.picture}">'
        tab = ran(win, qtbot, flow_of(tmp_path / "pictures.yaml", giving(pages)))
        named.unread()
        wrong = {}
        for block in pages:
            look_at(win, qtbot, tab, block)
            if shows(win) != PAGE:
                wrong[block] = f"opens {shows(win)}"
                continue
            drawn = picture(page_of(win))
            box = grey_box(drawn)
            if coloured(drawn, RED):
                wrong[block] = "the picture shows"
            elif box is None or min(box) < 8 or (block != "no_size"
                                                 and np.abs(np.subtract(box, (WIDE, HIGH))).max() > 4):
                wrong[block] = f"grey box: {box}"
            elif "Good morning" not in reads(win):
                wrong[block] = reads(win)
        qtbot.wait(1000)  # time for a request, if one were made
        assert (wrong, api.requests, named.were_read() if named.tells else []) == ({}, [], [])


EVERYTHING = """<!DOCTYPE html><html><head><title>All of it</title>
<link rel="stylesheet" type="text/css" href="@/style.css"><link rel="icon" href="@/banner.png">
<style>@import url("@/style.css"); body { background-image: url(@/banner.png); }
@font-face { font-family: Own; src: url(@/font.ttf); }</style>
<meta http-equiv="refresh" content="0; url=@/next.html">
<script src="@/script.js"></script>
<script>document.write("Written by the script"); fetch("@/fetched"); location = "@/next.html";</script>
</head><body background="@/banner.png" onload="fetch('@/loaded')">
<p style="font-family: Own">Good morning</p>
<table background="@/banner.png"><tr><td background="@/banner.png">North</td>
<td style="background-image: url('@/banner.png')">South</td></tr></table>
<iframe src="@/next.html"></iframe><object data="@/next.html"></object><embed src="@/banner.png">
<video src="@/film.mp4" poster="@/banner.png" autoplay></video><audio src="@/sound.mp3" autoplay></audio>
<picture><source srcset="@/banner.png 2x"><img src="@/banner.png" srcset="@/banner.png 2x" width="60" height="20">
</picture>
<form action="@/form" method="post"><input name="a" value="1"><input type="image" src="@/banner.png">
<button type="submit">Send</button></form><script>document.forms[0].submit();</script>
<p>Kind regards</p></body></html>"""


@pytest.mark.invariant("HP-2")
def test_a_page_that_names_all_a_page_can_load_loads_none_of_it_and_runs_no_script(win, qtbot, tmp_path):
    """A page with style sheets, backgrounds, a font, frames, a film, a refresh to another page, scripts of its own and
    from a file, and a form a script sends; on a web server, by file:// and by plain path. The page shows its own words
    and stays; the server gets no request, no file is read, nothing is coloured by them, no script writes."""
    named = Named(tmp_path / "named")
    with serving() as api:
        named.serve(api)
        places = {"web": api.base, "file": QUrl.fromLocalFile(str(named.folder)).toString(),
                  "plain": named.folder.as_posix()}
        tab = ran(win, qtbot, flow_of(tmp_path / "everything.yaml", giving(
            {name: EVERYTHING.replace("@", at) for name, at in places.items()})))
        named.unread()
        wrong = {}
        for block in places:
            look_at(win, qtbot, tab, block)
            if shows(win) != PAGE:
                wrong[block] = f"opens {shows(win)}"
                continue
            before = reads(win)
            qtbot.wait(1000)  # time for a request, a refresh or a script
            drawn = picture(page_of(win))
            if not all(word in before for word in ("Good morning", "North", "South", "Kind regards")):
                wrong[block] = f"words are missing: {before!r}"
            elif "Written by" in before or "document." in before or "next page" in before or reads(win) != before:
                wrong[block] = f"at first {before!r}, then {reads(win)!r}"
            elif coloured(drawn, RED) or coloured(drawn, GREEN):
                wrong[block] = f"{coloured(drawn, RED)} points of the picture, {coloured(drawn, GREEN)} of the style"
        assert (wrong, api.requests, named.were_read() if named.tells else []) == ({}, [], [])


@pytest.mark.invariant("HP-2")
def test_copying_from_a_page_gives_the_words_as_shown_no_html_and_no_password_and_reads_no_file(win, qtbot, tmp_path):
    """An email of an HTML Template with a heading, a bold word, &amp; and &lt;, a link, a picture's file, a table, and
    a stored password in its text and in the link. You select all of the page (Ctrl+A) and copy it, with Ctrl+C and with
    Copy in the right-click menu, and a double-clicked word the same two ways: whatever a program pastes from the
    clipboard is the words as the page shows them, *** for the password. The picture's file is not read for it."""
    Home(win.home.root).set_secret("ORDERS.token", "Plumtree7<Kv&\"Harbour3'")
    named = Named(tmp_path / "named")
    tab = ran(win, qtbot, flow_of(tmp_path / "copy.yaml", {"mail": template(
        "<h1>Orders of today</h1><p>Paid &amp; <b>sent</b>: 3 &lt; 4, token {{secret:ORDERS.token}}</p>"
        '<p><a href="https://127.0.0.1/?t={{secret:ORDERS.token}}">Open them</a> '
        f'<img src="{named.picture.as_posix()}" width="{WIDE}" height="{HIGH}" alt="Logo"></p>'
        "<table><tr><td>North</td><td>312</td></tr></table><p>Kind regards</p>")}))
    look_at(win, qtbot, tab, "mail")
    assert shows(win) == PAGE
    page = page_of(win)
    word = page.cursorRect(page.document().find("today")).center()  # (in the heading, at the word's end)
    word.setX(word.x() - 8)
    named.unread()

    got = {}
    everything = "all", lambda: QTest.keyClick(page, Qt.Key_A, Qt.ControlModifier)
    a_word = "a word", lambda: double_click_at(page.viewport(), word)
    for selected, select in (everything, a_word):
        for way, copy in (("Ctrl+C", lambda: QTest.keyClick(page, Qt.Key_C, Qt.ControlModifier)),
                          ("the menu", lambda: copy_by_the_menu(page, word))):
            QTest.mouseClick(page.viewport(), Qt.LeftButton)  # (nothing is selected any more)
            QApplication.clipboard().setText("")
            select()
            copy()
            got[selected, way] = pasted()
    assert not named.tells or named.were_read() == []
    for way in ("Ctrl+C", "the menu"):
        assert got["a word", way] and set(got["a word", way].values()) == {"today"}, got["a word", way]
        assert got["all", way]
        for kind, text in got["all", way].items():
            assert text.startswith("Orders of today\nPaid & sent: 3 < 4, token ***\nOpen them"), (way, kind, text)
            assert text.split()[-5:] == ["them", "North", "312", "Kind", "regards"], (way, kind, text)


@contextlib.contextmanager
def no_browser(*schemes: str):
    """What Taskloom asks the system to open while this lasts (it opens nothing), as a list of addresses."""
    catcher = UrlCatcher()
    for scheme in schemes:
        QDesktopServices.setUrlHandler(scheme, catcher, "open")
    try:
        yield catcher.opened
    finally:
        for scheme in schemes:
            QDesktopServices.unsetUrlHandler(scheme)


@pytest.mark.invariant("HP-2")
def test_a_click_on_a_link_opens_nothing_and_the_page_stays(win, qtbot, tmp_path, monkeypatch):
    """A page with links to a web server, to a file by file://, by plain path and by its name, to an email address, to
    a script and to a place further down the page (#end): a click on each, and Tab and Enter, open no browser and no
    page, ask the server for nothing and read no file; the page stays as it was, and where it was."""
    named = Named(tmp_path / "named")
    monkeypatch.chdir(named.folder)
    with serving() as api, no_browser("http", "https", "file", "mailto", "javascript") as opened:
        named.serve(api)
        file = named.folder / "next.html"
        links = {"on the web": f"{api.base}/next.html", "by https": f"{api.base}/next.html".replace("http", "https"),
                 "by file": QUrl.fromLocalFile(str(file)).toString(), "by path": file.as_posix(),
                 "by name": "next.html", "by email": "mailto:orders@example.com",
                 "by script": "javascript:document.write('Written by the script')", "further down": "#end"}
        rows = "".join(f"<p>row {n}</p>" for n in range(80)) + '<p id="end"><a name="end"></a>The end</p>'
        tab = ran(win, qtbot, flow_of(tmp_path / "links.yaml", giving(
            {"page": "".join(f'<p><a href="{at}">{words}</a></p>' for words, at in links.items()) + rows})))
        named.unread()
        look_at(win, qtbot, tab, "page")
        assert shows(win) == PAGE
        page, before = page_of(win), reads(win)
        assert before.split("\n")[:len(links)] == list(links)
        scrolled = page.verticalScrollBar()
        assert scrolled.maximum() > 1000  # (there is a way to go to The end)
        for words in links:
            at = page.document().find(words)
            page.setTextCursor(at)
            page.ensureCursorVisible()
            at.setPosition(at.selectionStart() + 4)
            spot = page.cursorRect(at).center()
            assert page.viewport().rect().contains(spot)
            QTest.mouseMove(page.viewport(), spot)
            at_first = scrolled.value()
            QTest.mouseClick(page.viewport(), Qt.LeftButton, Qt.NoModifier, spot)
            QTest.qWait(100)
            assert (shows(win), reads(win), opened, scrolled.value()) == (PAGE, before, [], at_first), words
        page.setFocus()
        for _ in links:
            QTest.keyClick(page, Qt.Key_Tab)
            QTest.keyClick(page_of(win), Qt.Key_Return)
        qtbot.wait(1000)  # time for a request, if one were made
        assert (shows(win), reads(win), opened, api.requests) == (PAGE, before, [], [])
        assert scrolled.value() < 500, "Enter on #end went there"
        assert not named.tells or named.were_read() == []


@pytest.mark.invariant("HP-2")
def test_where_a_chart_stands_in_the_email_a_grey_box_says_so(win, qtbot, tmp_path, drawn_words):
    """A Chart into an HTML Template: on the page a grey box of the chart's size says that a chart stands there in the
    email. A picture of a web page in the same email has a box that does not say so."""
    tab = ran(win, qtbot, flow_of(tmp_path / "chart.yaml", {
        "data": python_table(ORDERS),
        "chart": {"type": "reports.chart", "config": {"x": "Region", "y": ["Orders"], "width": WIDE, "height": 200}},
        "mail": template("<h2>Sales</h2>{{chart}}", chart="chart.image"),
        **giving({"web": f'<h2>Sales</h2><img src="https://127.0.0.1/a.png" width="{WIDE}" height="200">'})},
        ["data.table -> chart.table", "chart.image -> mail.data"]))

    def says_on_page(block: str) -> str:
        drawn_words.clear()
        look_at(win, qtbot, tab, block)
        assert shows(win) == PAGE
        box = grey_box(picture(page_of(win)))
        assert box and abs(box[0] - WIDE) <= 4 and abs(box[1] - 200) <= 4, f"{block}: grey box {box}"
        page = page_of(win)
        return " ".join([*drawn_words, reads(win), page.toolTip()]).lower()

    said = says_on_page("mail")
    assert "chart" in said and "email" in said, said[:500]
    assert "chart" not in says_on_page("web")
