"""A text output that is HTML shows as a page in Data preview (docs/promises/run-values.yaml, HP-1 and HP-2): the page,
or its code with the switch on Source; a large one opens as Source; and showing a page fetches, reads and runs nothing.

Through real runs in the real editor (Run now, a click on the block on the canvas, Data preview as it is on screen).
What a page would fetch is counted by a server of this computer that the page names; what it would read, by files of
the test: a picture that is all red, a style sheet that makes the text green, and the time each was last read.

What counts as HTML here: what Taskloom's own HTML blocks give, and a text that starts with a tag of a page or of a
block of one (after blank lines and a comment). 1 KB is 1,024 bytes, as everywhere in Taskloom (docs/guide.md, Check
File)."""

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
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QTextEdit  # noqa: E402

from taskloom.config import Home  # noqa: E402
from tests.table_stylizer_output import python_table, stylizer  # noqa: E402
from tests.test_api_request import request, serving, success  # noqa: E402
from tests.test_docs_help import UrlCatcher  # noqa: E402
from tests.test_lines import click_row  # noqa: E402
from tests.test_log_in_context import run_now, under  # noqa: E402
from tests.test_long_output_rest import Heartbeat, arrives, open_from_history, press_show_all  # noqa: E402
from tests.test_panels_in_context import nothing_in_the_preview, runs_listed, texts  # noqa: E402
from tests.test_paths_editor_running import MANUAL, eventually, open_the_editor  # noqa: E402
from tests.test_table_stylizer_sample import picture  # noqa: E402
from tests.test_theme import as_found, choose  # noqa: E402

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
    """Press Page or Source."""
    assert name in buttons(win), f"Data preview has no button {name}, only {list(buttons(win))}"
    QTest.mouseClick(buttons(win)[name], Qt.LeftButton)
    QApplication.processEvents()


def copied(win) -> str:
    """The whole of Data preview's text box, as Ctrl+A and Ctrl+C copy it."""
    box = win.preview.text
    QApplication.clipboard().setText("")
    QTest.mouseClick(box.viewport(), Qt.LeftButton)
    QTest.keyClick(box, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(box, Qt.Key_C, Qt.ControlModifier)
    return QApplication.clipboard().text()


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
<!-- written by a program -->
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
    """You click a block that gave a whole page (a blank line and a comment before it), a piece of one, a table in
    capitals, a Table Stylizer's table, an HTML Template's email, or an Inspect that passed one on: Data preview shows
    it as a page. Source shows its code, which Ctrl+A, Ctrl+C copy to the last character (the Stylizer's is one line of
    over 2,000); Page shows the page again."""
    gives = {"whole": WHOLE, "piece": PIECE,
             "capitals": "<TABLE BORDER=1><TR><TD>North</TD><TD>312</TD></TR></TABLE>"}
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
@pytest.mark.parametrize("text", ["<b>Daily sales</b><br>Good morning, the figures are below.<br>{{data}}",
                                  "Good morning, please see the figures below<br>{{data}}<br>thank you"])
def test_an_html_templates_email_that_starts_with_words_opens_as_a_page(win, qtbot, tmp_path, text):
    """The two emails that HTML Template's own examples show start with a bold word and with plain words. What the block
    gives is HTML whatever it starts with: a page."""
    tab = ran(win, qtbot, flow_of(tmp_path / "email.yaml", {"data": python_table(ORDERS),
                                                            "mail": template(text, data="data.table")},
                                  ["data.table -> mail.data"]))
    look_at(win, qtbot, tab, "mail")
    assert shows(win) == PAGE
    assert all(word in reads(win) for word in (re.split("<br>|</?b>", text)[0], "Region", "312")), reads(win)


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
    """Comparisons, SQL, code, a CSV, JSON, XML, an address in < >, a sentence with one bold word, the path of an HTML
    file, a dictionary and a list that hold HTML: each is text, whole, with no Page and Source."""
    page = tmp_path / "report.html"
    page.write_text("<h1>The file's own words</h1>", encoding="utf-8")
    gives = {"compared": "a < b and b > c", "none": "<none>", "sql": "SELECT a FROM t WHERE a<b AND c>d",
             "code": "List<int> x = new List<int>();", "bold_word": "Late orders: <b>3</b> of 40",
             "address": "<orders@example.com> wrote: 3 < 4", "p_value": "<p-value> 0.03", "check": "<pre-check> failed",
             "table_name": "<table_name> was not found", "class_": "<class 'int'>",
             "xml": '<?xml version="1.0"?>\n<orders><order id="1"/></orders>',
             "xml_bare": '<orders>\n  <order id="1"><title>Pens</title></order>\n</orders>',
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

@pytest.mark.invariant("HP-1")
def test_the_switch_always_says_what_is_shown_on_another_output_another_block_and_after_a_new_run(win, qtbot, tmp_path):
    """With Source, then Page chosen, you go to the block's other outputs, to another block, and run again: each HTML
    output shows as its own page or its own code, whichever the switch says, never the one before; the output that is
    not HTML has no switch. As a new run starts, the page of the run before leaves Data preview, and the switch too."""
    makes = ("n = open('n.txt').read()\nfirst = f'<h1>first {n}</h1>'\nsecond = f'<h1>second {n}</h1>'\n"
             "note = f'note {n}'")
    waits = "import os, time\nwhile not os.path.exists('go.txt'):\n    time.sleep(0.05)\n"
    tab = win.open_flow(flow_of(tmp_path / "switch.yaml", {
        "two": python(waits + makes, gives=["first", "second", "note"]),
        "other": python(waits + "text = f\"<h1>other {open('n.txt').read()}</h1>\"", gives=["text"])}))

    def run(n: int):
        (tmp_path / "n.txt").write_text(str(n))
        (tmp_path / "go.txt").write_text("")
        run_now(win, qtbot, tab)

    def shown() -> str:
        """The words of the heading on screen, as a page or as the code."""
        found = re.fullmatch(r"(?:<h1>)?(\w+ \d)(?:</h1>)?", reads(win))
        assert found and shows(win) == (SOURCE if "<" in reads(win) else PAGE), (shows(win), reads(win))
        return found[1]

    run(1)
    look_at(win, qtbot, tab, "two")
    assert (shows(win), shown()) == (PAGE, "first 1")
    for chosen in (SOURCE, PAGE):
        press(win, chosen)
        assert (shows(win), shown()) == (chosen, "first 1")
        win.preview.ports.setCurrentText("second")
        assert shown() == "second 1"
        win.preview.ports.setCurrentText("note")
        assert (shows(win), reads(win)) == (TEXT, "note 1")
        win.preview.ports.setCurrentText("first")
        assert shown() == "first 1"
        press(win, chosen)
        look_at(win, qtbot, tab, "other")
        assert shown() == "other 1"
        look_at(win, qtbot, tab, "two")
        assert shown() == "first 1"
    look_at(win, qtbot, tab, "other")
    for n, chosen in ((2, SOURCE), (3, PAGE)):
        press(win, chosen)
        run(n)
        assert shown() == f"other {n}"

    (tmp_path / "go.txt").unlink()
    win.run_action.trigger()
    assert eventually(qtbot, lambda: nothing_in_the_preview(win) == ""), nothing_in_the_preview(win)
    left = (page_of(win), list(buttons(win)))
    (tmp_path / "go.txt").write_text("")
    qtbot.waitUntil(lambda: not tab.running and len(tab.runs) == 4, timeout=30_000)
    assert left == (None, [])
    assert eventually(qtbot, lambda: "other 3" in reads(win)) and shown() == "other 3"


@pytest.mark.invariant("HP-1")
def test_an_earlier_runs_page_from_run_history_also_after_the_editor_opens_again(win, qtbot, tmp_path):
    """The flow ran twice. A double-click on the first run in Run history: Data preview shows that run's page, and its
    code under Source. You close the editor, open it again and double-click the second run: its page."""
    flow = flow_of(tmp_path / "again.yaml", {"makes": python("text = f\"<h1>orders {open('n.txt').read()}</h1>\"",
                                                             gives=["text"])})
    tab, runs = win.open_flow(flow), []
    for n in (1, 2):
        (tmp_path / "n.txt").write_text(str(n))
        runs.append(run_now(win, qtbot, tab))
    look_at(win, qtbot, tab, "makes")
    assert (shows(win), reads(win)) == (PAGE, "orders 2")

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
def test_one_click_on_an_earlier_run_shows_that_runs_page(win, qtbot, tmp_path):
    """With the block selected, one click on the first run's row in Run history: Data preview has that run's page, and
    its code under Source."""
    tab, runs = win.open_flow(flow_of(tmp_path / "row.yaml", {
        "makes": python("text = f\"<h1>orders {open('n.txt').read()}</h1>\"", gives=["text"])})), []
    for n in (1, 2):
        (tmp_path / "n.txt").write_text(str(n))
        runs.append(run_now(win, qtbot, tab))
    win.bottom_tabs.setCurrentWidget(win.history_panel)
    under(win, qtbot, tab, "makes")
    assert eventually(qtbot, lambda: set(runs) <= set(runs_listed(win)))
    click_row(win.history_panel.table, runs_listed(win).index(runs[0]))
    assert (shows(win), reads(win)) == (PAGE, "orders 1")
    press(win, SOURCE)
    assert (shows(win), copied(win)) == (SOURCE, "<h1>orders 1</h1>")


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


@pytest.mark.invariant("HP-1")
def test_a_large_page_you_drew_opens_as_source_again_when_you_come_back(win, qtbot, tmp_path):
    """You press Page on a large page and it is drawn; you click another block, a small page, then the first again: it
    is on Source, with the reason, and the small page had none."""
    large = page_of_size(210 * KB)
    (tmp_path / "large.html").write_bytes(large.encode())
    tab = ran(win, qtbot, flow_of(tmp_path / "back.yaml", {"large": python(reading("large.html"), gives=["text"]),
                                                           **giving({"small": PIECE})}))
    look_at(win, qtbot, tab, "large")
    assert shows(win) == SOURCE
    press(win, PAGE)
    assert eventually(qtbot, lambda: shows(win) == PAGE, 60_000) and reads(win).endswith("The end")
    look_at(win, qtbot, tab, "small")
    assert shows(win) == PAGE and "is large" not in says(win), says(win)
    look_at(win, qtbot, tab, "large")
    assert shows(win) == SOURCE and says_large(says(win), len(large)), (shows(win), says(win))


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
    folder, and on a share (\\host\share), and one whose size the page does not give: each has a grey box, of the
    picture's size where the page gives it. The server gets no request, no picture is read, and none shows."""
    named = Named(tmp_path / "named")
    monkeypatch.chdir(named.folder)
    sized = f'width="{WIDE}" height="{HIGH}"'
    with serving() as api:
        named.serve(api)
        places = {"web": f"{api.base}/banner.png", "file": QUrl.fromLocalFile(str(named.picture)).toString(),
                  "plain": str(named.picture), "beside": "banner.png", "share": on_a_share(named.picture),
                  "slashes": on_a_share(named.picture).replace("\\", "/")}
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
    """A page with links to a web server, to a file by file://, by plain path and by its name, to an email address and
    to a script: a click on each, and Tab and Enter, open no browser and no page, ask the server for nothing and read no
    file; the page stays as it was."""
    named = Named(tmp_path / "named")
    monkeypatch.chdir(named.folder)
    with serving() as api, no_browser("http", "https", "file", "mailto", "javascript") as opened:
        named.serve(api)
        file = named.folder / "next.html"
        links = {"on the web": f"{api.base}/next.html", "by https": f"{api.base}/next.html".replace("http", "https"),
                 "by file": QUrl.fromLocalFile(str(file)).toString(), "by path": file.as_posix(),
                 "by name": "next.html", "by email": "mailto:orders@example.com",
                 "by script": "javascript:document.write('Written by the script')"}
        tab = ran(win, qtbot, flow_of(tmp_path / "links.yaml", giving(
            {"page": "".join(f'<p><a href="{at}">{words}</a></p>' for words, at in links.items())})))
        named.unread()
        look_at(win, qtbot, tab, "page")
        assert shows(win) == PAGE
        page, before = page_of(win), reads(win)
        assert before.split("\n") == list(links)
        for words in links:
            at = page.document().find(words)
            page.setTextCursor(at)
            page.ensureCursorVisible()
            at.setPosition(at.selectionStart() + 4)
            spot = page.cursorRect(at).center()
            assert page.viewport().rect().contains(spot)
            QTest.mouseMove(page.viewport(), spot)
            QTest.mouseClick(page.viewport(), Qt.LeftButton, Qt.NoModifier, spot)
            QTest.qWait(100)
            assert (shows(win), reads(win), opened) == (PAGE, before, []), words
        page.setFocus()
        for _ in links:
            QTest.keyClick(page, Qt.Key_Tab)
            QTest.keyClick(page_of(win), Qt.Key_Return)
        qtbot.wait(1000)  # time for a request, if one were made
        assert (shows(win), reads(win), opened, api.requests) == (PAGE, before, [], [])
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
