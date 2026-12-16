"""TS-12, the Table Stylizer's import (stage 8b, release 0.47.0): from Properties, the look of a table is taken once
from a .css, .html, .eml or Outlook .msg file, and everything not taken is listed with why; a file with nothing usable
changes nothing and says so; the import never uses the network and reads no file outside the picked file's folder.
Rows 1 and 2 of the combinations of 0.47.0 (notes/stages/stage-08-promises-draft.md).

Driven through the real editor window (the `win` fixture), the file picker patched to give a made-up reference
(QFileDialog.getOpenFileName). What the import took is read where the user sees it: the flow is saved and run as
`taskloom run` runs it, and the Stylizer's table is read cell by cell (tests/table_stylizer_output.py). The .msg files
are written by tests/table_stylizer_msg.py, their RTF with \\htmltag groups, \\htmlrtf, \\'xx and \\uN.

What the implementer must give (the words are the approved mockup's, stage-08-mockup/8-import.png):
- In the Stylizer's "Table settings" group, one button whose text starts with "Import" and names a file ("Import look
  from file…"); it asks for the file with QFileDialog.getOpenFileName.
- The import does not block the editor (its events keep running; no modal dialog but the question below) and is one
  step of Undo.
- When it took the look: Properties shows "Imported the look of <file name>" and, when something was not taken,
  "Not taken:" and a line per thing, "• <what> – <why>" (an en dash between them), each thing once.
- When it takes nothing (nothing usable, no table, no HTML, not an Outlook message): the flow is unchanged (not even
  marked changed), and a message naming the file says why, in Properties or in a message box; what was not taken is
  listed there too.
- A reference with several tables: a modal dialog asks which, showing each table by its header texts (in a list, a
  drop-down list or option buttons), with an OK button. A table that only holds another table (a layout table) is not
  one of them: one data table inside a layout table is taken without a question.
- The settings it writes are the contract's (stage-08-schema.md). It sets no column's settings (`columns`, `order`), no
  rules and neither `first_rows` nor `empty_text`; a second import replaces the look the first one set."""

import copy
import email.message
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QTimer  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QComboBox, QDialogButtonBox,  # noqa: E402
                               QFileDialog, QLabel, QPushButton, QRadioButton)

from tests.table_stylizer_msg import html_in_rtf, plain_rtf, write_msg  # noqa: E402
from tests.table_stylizer_output import STYLIZE, families, read, run_here  # noqa: E402
from tests.test_inspect_mermaid import FAKE_PYINSTALLER, REPO, archive_files, as_text, fake_package, on_path  # noqa: E402
from tests.test_paths_editor_editing import menu, settle  # noqa: E402
from tests.test_table_stylizer_editor import (button, choose, click, config_of, flow, group, opened,  # noqa: E402
                                              plain, said, table_code, visible, wait_for)

DATA = {"team": ["Ingest", "Billing", "Search", "Reports"], "runs": [1240, 860, 2315, 97]}
IMPORT_WAIT = 90  # seconds a test waits for an import to end
BIG = 20 * 1024 * 1024  # bytes: the big reference
IMPORT_SECONDS = 20  # a 20 MB reference is imported within this (from the click to "Imported the look of ...")
BLOCKED = 1.0  # seconds: while it imports, the editor's events run at least this often (Windows CI pauses 0.3-0.6 s)
DASH = " – "  # between a thing not taken and why (the mockup's)
FIRST_ROWS = 10  # rows of each part of a table the import reads (table-stylizer.design.yaml, the import)

# The settings the import never touches, as a flow had them before it (each a setting of the contract).
KEPT = {"columns": {"runs": {"header": "Runs this week", "align": "right",
                             "number": {"format": "number", "decimals": 0, "thousands": True}}},
        "order": ["runs", "team"],
        "rules": [{"columns": ["runs"], "kind": "below", "a": 100, "fill": "#ffc7ce"}],
        "empty_text": "No runs this week"}


# --- references -------------------------------------------------------------------------------------------------------

ROWS = "".join(f'<tr><td>{team}</td><td class="amount">{runs:,}</td></tr>\n' for team, runs in zip(*DATA.values()))


def data_table(cls: str = "report", headers=("Team", "Runs"), rows: str = ROWS) -> str:
    return (f'<table class="{cls}"><thead><tr>{"".join(f"<th>{h}</th>" for h in headers)}</tr></thead>\n'
            f"<tbody>\n{rows}</tbody></table>")


def page(style: str, body: str | None = None, head: str = "", charset: str | None = "utf-8") -> str:
    meta = f'<meta charset="{charset}">' if charset else ""
    return (f"<!DOCTYPE html>\n<html><head>{meta}<title>Team report</title>{head}\n<style>\n{style}\n</style></head>\n"
            f"<body>\n<p>Hello team, this week's numbers:</p>\n{data_table() if body is None else body}\n</body></html>\n")


# The mockup's reference: named, short and rgb() colours, pt, em, % and px, a border and one of its sides,
# !important, and what is not taken: border-radius, box-shadow, an rgba() colour, one column's alignment.
REPORT_CSS = """\
table.report { border-collapse: collapse; width: 100%; font-family: Verdana, Geneva, sans-serif; font-size: 12pt;
               border-radius: 8px; }
table.report th { background-color: navy; color: #fff; text-transform: uppercase; padding: 0.5em;
                  border: 1px solid #000; border-bottom: 2px dashed rgb(31, 78, 121); box-shadow: 0 1px 3px #999999; }
table.report td { padding: 6px 10px; border: 1px solid #000; color: rgba(0, 0, 0, 0.87); }
table.report tbody tr:nth-child(even) td { background-color: #f2f2f2 !important; }
table.report td.amount { text-align: right; }"""
REPORT = page(REPORT_CSS)
RGBA = re.compile(r"rgba\(\s*0,\s*0,\s*0,\s*0?\.87\s*\)")

# A short look for the other kinds of file: a header fill, its text, the body's padding.
SIMPLE_CSS = "th { background-color: #1f4e79; color: #ffffff; }\ntd { padding: 5px; }"
FONTS_CSS = ("th {{ background-color: #1f4e79; color: #ffffff; font-family: '{th}', Arial, sans-serif; }}\n"
             "td {{ padding: 5px; font-family: '{td}', Arial, sans-serif; }}")


def reference(tmp_path: Path, name: str, content: str | bytes, encoding: str = "utf-8") -> Path:
    """A made-up reference file in the folder refs/ (its own folder: a file beside the flow is outside it)."""
    path = tmp_path / "refs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode(encoding) if isinstance(content, str) else content)
    return path


def eml(tmp_path: Path, name: str, html: str | None, text: str | None = "Hello team, this week's numbers.",
        pictures=()) -> Path:
    """A made-up email: its plain text, its HTML (with `pictures`, [(cid, png bytes)], inline beside it), or both."""
    message = email.message.EmailMessage()
    message["From"], message["To"], message["Subject"] = "reports@example.com", "team@example.com", "Weekly numbers"
    if text is not None:
        message.set_content(text)
    if html is not None:
        if text is None:
            message.set_content(html, subtype="html")
        else:
            message.add_alternative(html, subtype="html")
        part = message.get_body(("html",))
        for cid, data in pictures:
            part.add_related(data, "image", "png", cid=f"<{cid}>")
    return reference(tmp_path, name, message.as_bytes())


# a 1 x 1 PNG
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360f8cf000000030101005d6b0a900000000049454e44ae426082")


# --- the editor -------------------------------------------------------------------------------------------------------

def open_flow(win, tmp_path: Path, config: dict | None = None, name: str = "report.yaml"):
    """A flow (made-up table -> Table Stylizer set as `config`) opened, the Stylizer selected."""
    return opened(win, flow(tmp_path / name, table_code(DATA), config))


def import_button(win) -> QAbstractButton:
    found = [b for b in group(win, "Table settings").findChildren(QAbstractButton)
             if visible(b) and re.match(r"Import\b.*\bfile", b.text().replace("&", ""))]
    assert len(found) == 1, (f"{len(found)} buttons 'Import ... file' in Table settings, not 1 (its buttons: "
                             f"{[b.text() for b in group(win, 'Table settings').findChildren(QAbstractButton)]})")
    return found[0]


def told(win) -> str:
    """What the editor shows: Properties' texts and every message box's, one per line."""
    return "\n".join([said(win), *(f"{title}\n{text}" for _, (title, text) in win.message_boxes)])


def texts_of(dialog) -> str:
    return " | ".join([dialog.windowTitle(), *(plain(label) for label in dialog.findChildren(QLabel))])


class Importing:
    """Properties' import button clicked and `path` picked in the file picker. Each modal dialog the import opens is
    noted (self.asked) and answered by answer(dialog), or closed: a test that expects none fails instead of waiting."""

    def __init__(self, win, monkeypatch, path: Path, answer=None):
        self.win, self.path, self.answer, self.asked, self._seen = win, path, answer, [], []
        self.before = set(told(win).splitlines())
        picked = []
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: picked.append(a) or (str(path), "")))
        self._timer = QTimer(win)
        self._timer.timeout.connect(self._look)
        self._timer.start(100)
        self.started = time.monotonic()
        click(import_button(win))
        assert picked, "the import button asked for no file"

    def _look(self):
        dialog = QApplication.activeModalWidget()
        if dialog is None or any(seen is dialog for seen in self._seen):
            return
        self._seen.append(dialog)
        self.asked.append(texts_of(dialog))
        if self.answer is not None:
            self.answer(dialog)
        if dialog.isVisible():
            dialog.reject()

    def new(self) -> str:
        return "\n".join(line for line in told(self.win).splitlines() if line not in self.before)

    def taken(self, seconds: float = IMPORT_WAIT) -> float:
        """Waits until Properties says the file's look was imported; the seconds from the click."""
        heading = f"Imported the look of {self.path.name}"
        wait_for(lambda: heading in said(self.win), seconds,
                 lambda: f"no {heading!r}; the editor said:\n{self.new()[-3000:]}\n(dialogs: {self.asked})")
        took = time.monotonic() - self.started
        self._timer.stop()
        return took

    def refused(self, why: str) -> str:
        """Waits until the editor says, naming the file, why (the pattern `why`) it took nothing; returns what it said
        (the message boxes it showed are taken off the fixture's list of unexpected ones)."""
        def said_so():
            text = self.new()
            return self.path.name in text and re.search(why, text)

        wait_for(said_so, IMPORT_WAIT, lambda: f"no message naming {self.path.name} and saying /{why}/; it said:\n"
                                               f"{self.new()[-3000:]}\n(dialogs: {self.asked})")
        settle()
        text = self.new()
        assert "Imported the look of" not in text, text
        self.win.message_boxes.clear()
        self._timer.stop()
        return text


def not_taken(text: str) -> list[tuple[str, str]]:
    """The "Not taken:" list in `text`: (what, why) of each of its lines ("• <what> – <why>")."""
    assert "Not taken:" in text, f"no 'Not taken:' list in:\n{text[-3000:]}"
    items = [item.strip() for item in re.findall(r"•([^•\n]+)", text)]
    return [(what.strip(), why.strip()) for what, _, why in (item.partition(DASH) for item in items)]


def listed(text: str, *things) -> list[tuple[str, str]]:
    """Each of `things` (a text, or a pattern) is in a line of the Not taken list, and that line says why (two words
    or more); nothing is listed twice."""
    items = not_taken(text)
    whats = [what for what, _ in items]
    assert len(set(whats)) == len(whats), f"listed more than once: {whats}"
    for thing in things:
        found = [(what, why) for what, why in items
                 if (thing.search(what) if isinstance(thing, re.Pattern) else thing in what)]
        assert found, f"{thing!r} is not in the Not taken list: {items}"
        assert all(len(why.split()) >= 2 for _, why in found), f"no why ('{DASH.strip()}' then why) for {found}"
    return items


def run_look(env, win, tab):
    """The Stylizer's table as a run of the saved flow gives it (the flow file run as `taskloom run` runs it)."""
    assert win.save(tab), "the flow was not saved"
    settle()  # the editor shows Properties again after a save
    result, failed = run_here(env, tab.doc.path)
    assert result.status == "success" and failed == {}, failed
    return read(result.outputs[STYLIZE, "html"].html)


def cells(look, where: str) -> list:
    return list(look.header) if where == "header" else [cell for row in look.rows for cell in row]


def all_have(look, where: str, prop: str, value: str):
    found = [cell.style.get(prop) for cell in cells(look, where)]
    assert found and all(v == value for v in found), f"the {where} cells' {prop}: {found}, not {value} in each"


def none_has(look, where: str, prop: str, value: str):
    found = [cell.style.get(prop) for cell in cells(look, where)]
    assert value not in found, f"the {where} cells' {prop}: {found} (none should be {value})"


def assert_report_look(look):
    """REPORT_CSS's look: what the import must take from it."""
    assert look.table.get("width") == "100%", look.table  # width: 100%
    assert look.names == ["TEAM", "RUNS"]  # text-transform: uppercase
    all_have(look, "header", "background-color", "#000080")  # navy
    all_have(look, "header", "color", "#ffffff")  # #fff
    for where in ("header", "body"):
        all_have(look, where, "font-size", "16px")  # 12pt
        assert {families(cell.style.get("font-family", ""))[0] for cell in cells(look, where)} == {"Verdana"}
    for side in ("top", "right", "bottom", "left"):
        all_have(look, "header", f"padding-{side}", "8px")  # 0.5em of 16px
        all_have(look, "body", f"border-{side}", "1px solid #000000")  # border: 1px solid #000
    for side in ("top", "right", "left"):
        all_have(look, "header", f"border-{side}", "1px solid #000000")
    all_have(look, "header", "border-bottom", "2px dashed #1f4e79")  # border-bottom: 2px dashed rgb(31, 78, 121)
    for side, px in (("top", "6px"), ("bottom", "6px"), ("left", "10px"), ("right", "10px")):  # padding: 6px 10px
        all_have(look, "body", f"padding-{side}", px)
    fills = [row[0].style.get("background-color") for row in look.rows]
    assert fills[1] == fills[3] == "#f2f2f2" and "#f2f2f2" not in (fills[0], fills[2]), fills  # stripes, !important
    none_has(look, "body", "color", "#000000")  # rgba(0, 0, 0, 0.87): not taken


# --- what is taken, and what is listed --------------------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
def test_an_html_reference_gives_its_look_and_lists_what_it_did_not_take(env, win, monkeypatch, tmp_path):
    """The mockup's case (8-import.png): an .html with a <style>. Colours as navy, #fff and rgb(...), sizes in pt, em,
    % and px, border: 1px solid #000 and its bottom side, !important stripes, an uppercase header are taken; then
    border-radius, box-shadow, an rgba(...) colour and one column's text-align are listed, each once, with why. No
    column's settings are guessed."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "team-report.html", REPORT)

    Importing(win, monkeypatch, path).taken()

    listed(said(win), "border-radius", "box-shadow", RGBA, "text-align")
    assert not config_of(tab).get("columns") and not config_of(tab).get("order"), config_of(tab)
    assert_report_look(run_look(env, win, tab))


@pytest.mark.invariant("TS-12")
def test_a_css_file_alone_gives_its_look(env, win, monkeypatch, tmp_path):
    """A .css alone: its rules, on a table of the classes they name, give the look: the background shorthand, a
    named colour, the body's padding, a dotted bottom border, a size in pt and the stripes of tbody's even rows."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "look.css", """\
.report th { background: #1f4e79; color: white; text-transform: uppercase; }
.report td { padding: 4px; border-bottom: 1px dotted #999999; font-size: 9pt; }
.report tbody tr:nth-child(even) td { background: #eeeeee; }
""")

    Importing(win, monkeypatch, path).taken()

    look = run_look(env, win, tab)
    assert look.names == ["TEAM", "RUNS"]
    all_have(look, "header", "background-color", "#1f4e79")
    all_have(look, "header", "color", "#ffffff")
    all_have(look, "body", "border-bottom", "1px dotted #999999")
    all_have(look, "body", "font-size", "12px")
    for side in ("top", "right", "bottom", "left"):
        all_have(look, "body", f"padding-{side}", "4px")
    fills = [row[0].style.get("background-color") for row in look.rows]
    assert fills[1] == fills[3] == "#eeeeee" and "#eeeeee" not in (fills[0], fills[2]), fills


@pytest.mark.invariant("TS-12")
def test_a_linked_css_beside_the_html_is_read_and_a_missing_one_is_listed(env, win, monkeypatch, tmp_path):
    """An .html whose <link> names a .css beside it: that file's rules are taken with the page's own <style>; a
    <link> to a file that is not there is listed, with why."""
    tab = open_flow(win, tmp_path)
    reference(tmp_path, "look.css", "th { background-color: #336699; color: #ffffff; }")
    path = reference(tmp_path, "linked.html", page(
        "td { padding: 5px; }", head='<link rel="stylesheet" href="look.css"><link rel="stylesheet" href="gone.css">'))

    Importing(win, monkeypatch, path).taken()

    listed(said(win), "gone.css")
    look = run_look(env, win, tab)
    all_have(look, "header", "background-color", "#336699")
    all_have(look, "body", "padding-left", "5px")


# --- never the network, no file outside the folder ---------------------------------------------------------------------

_OPENED: list | None = None  # while a list: each file this process opens with Python's open() (os.open too)
_HOOKED = False


def _note_open(event, args):
    if _OPENED is not None and event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        _OPENED.append(os.fsdecode(args[0]))


@pytest.mark.invariant("TS-12")
def test_the_import_never_uses_the_network_nor_reads_a_file_outside_the_folder(env, win, monkeypatch, tmp_path):
    """Stylesheets and a picture named by https://, // and http://, an @import of one, and a .css outside the
    reference's folder are not read: each is listed, with why, and the look is the page's own. While the import
    runs, every connection this process tries fails the test (refused and noted), the hosts the references name are a
    listener here (so a connection from outside Python, as css_inline's own, shows too) and so are the proxies; the
    file outside the folder is never opened, and what it says is not in the look."""
    global _OPENED, _HOOKED
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    listener.setblocking(False)
    host = f"127.0.0.1:{listener.getsockname()[1]}"
    tab = open_flow(win, tmp_path)
    outside = tmp_path / "outside.css"
    outside.write_text("th { background-color: #ff00ff; }", encoding="utf-8")
    links = "".join(f'<link rel="stylesheet" href="{href}">' for href in (
        f"https://{host}/theme.css", f"//{host}/print.css", f"http://{host}/plain.css", "../outside.css"))
    path = reference(tmp_path, "linked.html", page(
        f'@import url("https://{host}/fonts.css");\n'
        f"th {{ background-color: #336699; color: #ffffff; background-image: url(https://{host}/bg.png); }}",
        head=links))
    tried = []

    def refuse(where):
        tried.append(repr(where))
        raise OSError(f"no network in this test ({where!r})")

    if not _HOOKED:
        sys.addaudithook(_note_open)
        _HOOKED = True
    _OPENED = []
    try:
        with monkeypatch.context() as m:
            m.setattr(socket.socket, "connect", lambda self, address: refuse(address))
            m.setattr(socket.socket, "connect_ex", lambda self, address: refuse(address))
            m.setattr(socket, "create_connection", lambda address, *a, **k: refuse(address))
            m.setattr(socket, "getaddrinfo", lambda where, *a, **k: refuse(where))
            for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
                m.setenv(name, f"http://{host}")
            m.delenv("NO_PROXY", raising=False)
            m.delenv("no_proxy", raising=False)
            Importing(win, monkeypatch, path).taken()
            opened_files, _OPENED = _OPENED, None
    finally:
        _OPENED = None
    came = []
    try:
        while True:
            came.append(listener.accept()[1])
    except BlockingIOError:
        pass
    listener.close()

    assert tried == [] and came == [], f"the import tried the network: {tried} {came}"
    assert [f for f in opened_files if Path(f).resolve() == outside.resolve()] == [], "it opened ../outside.css"
    listed(said(win), f"https://{host}/theme.css", "print.css", f"http://{host}/plain.css", "outside.css",
           "fonts.css", "bg.png")
    look = run_look(env, win, tab)
    all_have(look, "header", "background-color", "#336699")


# --- which table ------------------------------------------------------------------------------------------------------

def pick(holding: str, offered: list):
    """An answer to "which table?": the choice whose text holds `holding`, picked as a click does, then OK; the
    texts of the choices go to `offered`."""
    def answer(dialog):
        for combo in dialog.findChildren(QComboBox):
            texts = [combo.itemText(i) for i in range(combo.count())]
            if any(holding in t for t in texts):
                offered.extend(texts)
                choose(combo, next(t for t in texts if holding in t))
                break
        else:
            for view in dialog.findChildren(QAbstractItemView):
                model = view.model()
                texts = [str(model.index(r, 0).data()) for r in range(model.rowCount())]
                if any(holding in t for t in texts):
                    offered.extend(texts)
                    index = model.index(next(r for r, t in enumerate(texts) if holding in t), 0)
                    view.setCurrentIndex(index)
                    view.clicked.emit(index)
                    break
            else:
                radios = [r for r in dialog.findChildren(QRadioButton) if visible(r)]
                offered.extend(r.text() for r in radios)
                found = [r for r in radios if holding in r.text()]
                assert found, f"no choice holding {holding!r} in {texts_of(dialog)}"
                found[0].click()
        settle()
        for box in dialog.findChildren(QDialogButtonBox):
            for b in box.buttons():
                if box.buttonRole(b) == QDialogButtonBox.AcceptRole and b.isEnabled():
                    b.click()
                    return
        ok = [b for b in dialog.findChildren(QPushButton) if b.text().replace("&", "") == "OK" and b.isEnabled()]
        assert ok, f"no OK button in {texts_of(dialog)}"
        ok[0].click()
    return answer


@pytest.mark.invariant("TS-12")
def test_a_reference_with_two_tables_asks_which_and_takes_that_ones_look(env, win, monkeypatch, tmp_path):
    """Two tables: the import asks which, showing each by its header texts, and takes the look of the one chosen."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "two.html", page(
        "table.sales th { background-color: #2e7d32; color: #ffffff; }\n"
        "table.team th { background-color: #6a1b9a; color: #ffffff; }",
        data_table("sales", ("Region", "Sales")) + "\n<p>And by team:</p>\n" + data_table("team")))
    offered = []

    importing = Importing(win, monkeypatch, path, answer=pick("Team", offered))
    importing.taken()

    assert len(importing.asked) == 1, importing.asked
    assert any("Region" in t for t in offered) and any("Team" in t for t in offered), offered
    all_have(run_look(env, win, tab), "header", "background-color", "#6a1b9a")


@pytest.mark.invariant("TS-12")
def test_a_table_inside_a_layout_table_is_taken_without_a_question(env, win, monkeypatch, tmp_path):
    """An email's usual layout: the data table inside a table that only lays out the page. That one table's look
    is taken, and nothing asks which table."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "layout.html", page(
        "table.report th { background-color: #6a1b9a; color: #ffffff; }",
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td>\n'
        + data_table() + "\n</td></tr></table>"))

    importing = Importing(win, monkeypatch, path)
    importing.taken()

    assert importing.asked == [], f"it asked: {importing.asked}"
    all_have(run_look(env, win, tab), "header", "background-color", "#6a1b9a")


@pytest.mark.invariant("TS-12")
def test_a_tables_rows_past_its_first_ten_are_passed_over_and_what_follows_the_table_is_read(
        env, win, monkeypatch, tmp_path):
    """A table whose body has more than FIRST_ROWS rows, a small table in a cell of the first row past them (in
    capitals, as older HTML writes it), then a second table: the import asks which of the two tables, each shown by
    its header texts (the long table's later rows are passed over unread: the small table in one is no choice), and
    takes the look of the second."""
    rows = [f'<tr><td>Team {n}</td><td class="amount">{n:,}</td></tr>\n' for n in range(FIRST_ROWS)]
    rows += [f"<tr><td>Team {FIRST_ROWS}</td><td><TABLE><TBODY><TR><TD>Badge</TD></TR></TBODY></TABLE></td></tr>\n",
             f'<tr><td>Team {FIRST_ROWS + 1}</td><td class="amount">{FIRST_ROWS + 1}</td></tr>\n']
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "long.html", page(
        "table.team th { background-color: #6a1b9a; color: #ffffff; }\n"
        "table.sales th { background-color: #2e7d32; color: #ffffff; }",
        data_table("team", rows="".join(rows)) + "\n<p>And by region:</p>\n"
        + data_table("sales", ("Region", "Sales"))))
    offered = []

    importing = Importing(win, monkeypatch, path, answer=pick("Region", offered))
    importing.taken()

    assert len(importing.asked) == 1, importing.asked
    assert len(offered) == 2 and "Team" in offered[0] and "Region" in offered[1], offered
    all_have(run_look(env, win, tab), "header", "background-color", "#2e7d32")


# --- nothing taken ----------------------------------------------------------------------------------------------------

NOTHING = r"(?i)\bnothing\b"
NO_TABLE = r"(?i)\b(no|not)\b[^\n]*\btables?\b|\bnothing\b"
NO_HTML = r"(?i)\bHTML\b"
NOT_A_MESSAGE = r"(?i)\bnot\b[^\n]*\b(Outlook|\.msg|message)\b"


def refused_cases(tmp_path: Path) -> dict:
    return {
        "nothing usable": (reference(tmp_path, "rounded.css",
                                     "table { border-radius: 8px; box-shadow: 0 1px 3px #999999; }"), NOTHING),
        "no table": (reference(tmp_path, "letter.html", page("p { color: navy; }", "<p>See you on Monday.</p>")),
                     NO_TABLE),
        "an email of text only": (eml(tmp_path, "text-only.eml", None), NO_HTML),
        "a .msg of plain RTF": (write_msg(tmp_path / "refs" / "plain.msg",
                                          rtf=plain_rtf("Weekly numbers\nIngest 1,240\nBilling 860")), NO_HTML),
        "a file that is not a .msg": (reference(tmp_path, "weekly.msg", b"Weekly numbers: Ingest 1,240\r\n"),
                                      NOT_A_MESSAGE),
    }


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("case", ["nothing usable", "no table", "an email of text only", "a .msg of plain RTF",
                                  "a file that is not a .msg"])
def test_a_file_whose_look_cannot_be_taken_changes_nothing_and_says_why(env, win, monkeypatch, tmp_path, case):
    """A .css with nothing usable (its border-radius and box-shadow listed, with why), an .html with no table, an
    .eml of text only, a .msg whose body is plain RTF, and a file named .msg that is not one: the flow is unchanged
    (not marked changed), and a message naming the file says why."""
    tab = open_flow(win, tmp_path, copy.deepcopy(KEPT))
    path, why = refused_cases(tmp_path)[case]
    before = copy.deepcopy(tab.doc.data)

    text = Importing(win, monkeypatch, path).refused(why)

    assert tab.doc.data == before
    assert not tab.doc.dirty, "the flow is marked changed"
    if case == "nothing usable":
        listed(text, "border-radius", "box-shadow")


# --- .eml and .msg ----------------------------------------------------------------------------------------------------

def assert_simple_look(look):
    all_have(look, "header", "background-color", "#1f4e79")
    all_have(look, "header", "color", "#ffffff")
    all_have(look, "body", "padding-left", "5px")


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("kind", ["HTML only", "text and HTML", "HTML with a cid: picture"])
def test_an_eml_gives_the_look_of_its_html(env, win, monkeypatch, tmp_path, kind):
    """An .eml: its HTML body's look is taken, whether it has a plain-text body beside it or not; a picture of the
    email (cid:) is not a look: as the header's background it is listed, with why."""
    tab = open_flow(win, tmp_path)
    style = SIMPLE_CSS + ("\nth { background-image: url(cid:stripe); }" if "cid" in kind else "")
    html = page(style, '<img src="cid:logo" alt="logo">\n' + data_table() if "cid" in kind else None)
    path = eml(tmp_path, "weekly.eml", html, text=None if kind == "HTML only" else "Hello team.",
               pictures=[("logo", PNG), ("stripe", PNG)] if "cid" in kind else ())

    Importing(win, monkeypatch, path).taken()

    if "cid" in kind:
        listed(said(win), "cid:stripe")
    assert_simple_look(run_look(env, win, tab))


@pytest.mark.invariant("TS-12")
def test_a_msg_with_an_html_body_gives_its_look(env, win, monkeypatch, tmp_path):
    """An Outlook .msg that kept its HTML body (the PR_HTML stream): that HTML's look is taken."""
    tab = open_flow(win, tmp_path)
    path = write_msg(tmp_path / "refs" / "weekly.msg", html=page(SIMPLE_CSS).encode("utf-8"))

    Importing(win, monkeypatch, path).taken()

    assert_simple_look(run_look(env, win, tab))


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("codepage, th_font, td_font", [(1252, "Café Sans", "Ж荤 Mono"), (1251, "Шрифт", "Ж荤 Mono")])
def test_a_msg_with_html_inside_its_rtf_gives_that_htmls_look(env, win, monkeypatch, tmp_path, codepage, th_font,
                                                               td_font):
    """An Outlook .msg whose body is compressed RTF holding the HTML (\\htmltag groups): the HTML's look is taken,
    and the RTF only an RTF reader shows (\\htmlrtf, a header fill and a text colour of #ff0000) is not part of it.
    Letters are read in the code page \\ansicpg names (\\'e9 in 1252 is é, \\'d8 in 1251 is Ш) and as \\uN (Ж, and
    荤 as \\u-31900): the fonts named with them are not ones a table can have (TS-6), so they are listed, as written."""
    tab = open_flow(win, tmp_path)
    html = page(FONTS_CSS.format(th=th_font, td=td_font))
    path = write_msg(tmp_path / "refs" / "weekly.msg", rtf=html_in_rtf(html, codepage))

    Importing(win, monkeypatch, path).taken()

    listed(said(win), th_font, td_font)
    look = run_look(env, win, tab)
    assert_simple_look(look)
    none_has(look, "body", "color", "#ff0000")


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp1252"])
def test_an_html_in_utf8_with_a_byte_order_mark_or_in_cp1252_is_read_in_its_encoding(env, win, monkeypatch, tmp_path,
                                                                                     encoding):
    """UTF-8 with a byte-order mark (and no <meta charset>) and cp1252 (with <meta charset="windows-1252">): the
    letters are read right, so a font named Café Sans is listed as written."""
    tab = open_flow(win, tmp_path)
    charset = None if encoding == "utf-8-sig" else "windows-1252"
    path = reference(tmp_path, "team-report.html", page(FONTS_CSS.format(th="Café Sans", td="Arial"), charset=charset),
                     encoding=encoding)

    Importing(win, monkeypatch, path).taken()

    listed(said(win), "Café Sans")
    assert_simple_look(run_look(env, win, tab))


@pytest.mark.invariant("TS-12")
def test_values_a_table_cannot_have_are_not_taken_and_are_listed(env, win, monkeypatch, tmp_path):
    """Values TS-6 refuses, in a reference: a border 12 px wide, a size of 100 px and padding of 80 px are not taken
    and are listed, with why; the rest of the look is taken."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "big-values.html", page(
        "th { background-color: #1f4e79; color: #ffffff; border: 12px solid #000000; font-size: 100px; }\n"
        "td { padding: 80px; }"))

    Importing(win, monkeypatch, path).taken()

    listed(said(win), "12px", "100px", "80px")
    look = run_look(env, win, tab)
    all_have(look, "header", "background-color", "#1f4e79")


# --- twice, Undo, copied once, a big file -----------------------------------------------------------------------------

@pytest.mark.invariant("TS-12")
def test_a_second_import_replaces_the_look_and_keeps_the_columns_and_rules(env, win, monkeypatch, tmp_path):
    """Importing twice: the look is the second file's alone (as if only it had been imported), and each column's
    settings, the columns' order, the rules and the line for no rows are as they were. The first file's body padding
    (13px) and text colour (#123456) are not Taskloom's own (TS-2), so they show only while its look is there."""
    first = reference(tmp_path, "team-report.html", page(
        "th { background-color: #000080; color: #ffffff; }\ntd { padding: 13px; color: #123456; }"))
    second = reference(tmp_path, "look.css", "th { background-color: #336699; color: #ffffff; }")
    other = open_flow(win, tmp_path, copy.deepcopy(KEPT), "other.yaml")
    Importing(win, monkeypatch, second).taken()
    alone = copy.deepcopy(config_of(other))
    assert win.save(other), "other.yaml was not saved"
    tab = open_flow(win, tmp_path, copy.deepcopy(KEPT))

    Importing(win, monkeypatch, first).taken()
    after_first = copy.deepcopy(config_of(tab))
    table = run_look(env, win, tab)
    all_have(table, "body", "padding-left", "13px")
    all_have(table, "body", "color", "#123456")
    Importing(win, monkeypatch, second).taken()

    config = config_of(tab)
    look = {key: value for key, value in config.items() if key not in KEPT}
    assert look == {key: value for key, value in alone.items() if key not in KEPT}
    assert look != {key: value for key, value in after_first.items() if key not in KEPT}
    assert {key: config.get(key) for key in KEPT} == KEPT
    table = run_look(env, win, tab)
    assert table.names == ["Runs this week", "team"]
    all_have(table, "header", "background-color", "#336699")
    for side in ("top", "right", "bottom", "left"):
        none_has(table, "body", f"padding-{side}", "13px")
    none_has(table, "body", "color", "#123456")


@pytest.mark.invariant("TS-12")
def test_one_undo_puts_the_look_back_as_it_was(env, win, monkeypatch, tmp_path):
    """Undo after an import gives back the flow as it was before it, in one step; Redo gives the import back."""
    tab = open_flow(win, tmp_path, {**copy.deepcopy(KEPT), "header": {"fill": "#c6efce"}, "table": {"size": 13}})
    before = copy.deepcopy(tab.doc.data)
    Importing(win, monkeypatch, reference(tmp_path, "team-report.html", REPORT)).taken()
    after = copy.deepcopy(tab.doc.data)
    assert after != before

    menu(win, "Undo").trigger()
    settle()
    assert tab.doc.data == before
    menu(win, "Redo").trigger()
    settle()
    assert tab.doc.data == after
    assert win.save(tab), "the flow was not saved"


@pytest.mark.invariant("TS-12")
def test_ok_under_what_the_import_took_puts_that_list_away_and_keeps_the_look(env, win, monkeypatch, tmp_path):
    """The OK under what an import took (the mockup's 8-import.png): pressed, Properties no longer shows "Imported the
    look of ..." nor its Not taken list, and the flow keeps the imported look."""
    tab = open_flow(win, tmp_path)
    Importing(win, monkeypatch, reference(tmp_path, "team-report.html", REPORT)).taken()
    listed(said(win), "border-radius")
    imported = copy.deepcopy(config_of(tab))

    click(button(group(win, "Table settings"), "OK"))

    shown, kept = said(win), copy.deepcopy(config_of(tab))
    assert win.save(tab), "the flow was not saved"
    assert "Imported the look of" not in shown and "Not taken:" not in shown, shown
    assert kept == imported


@pytest.mark.invariant("TS-12")
def test_the_flow_never_reads_the_file_again(env, win, monkeypatch, tmp_path):
    """Copied once: after the import, changing the reference or deleting it changes nothing the flow gives."""
    tab = open_flow(win, tmp_path)
    path = reference(tmp_path, "team-report.html", REPORT)
    Importing(win, monkeypatch, path).taken()
    first = run_look(env, win, tab)

    path.write_text(page(REPORT_CSS.replace("navy", "#ff0000").replace("6px 10px", "2px")), encoding="utf-8")
    changed = run_look(env, win, tab)
    path.unlink()
    gone = run_look(env, win, tab)

    assert changed.html == first.html and gone.html == first.html
    assert_report_look(first)


@pytest.mark.invariant("TS-12")
def test_a_20_mb_reference_is_imported_while_the_editor_keeps_working(env, win, monkeypatch, tmp_path):
    """A 20 MB .html (its table of some 250,000 rows): imported within IMPORT_SECONDS, and all the while the editor's
    events keep running (no wait of BLOCKED or more). The times are printed."""
    # Windows earlier tests closed live on until deleted, each Zoom's app-wide event filter slowing the GUI thread.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    rows, size = [], 0
    while size < BIG:
        rows.append(f'<tr><td>Team {len(rows)}</td><td class="amount">{len(rows):,}</td></tr>\n')
        size += len(rows[-1])
    path = reference(tmp_path, "big-report.html", page(REPORT_CSS, data_table(rows="".join(rows))))
    assert path.stat().st_size >= BIG
    tab = open_flow(win, tmp_path)
    ticks = []
    ticking = QTimer(win)
    ticking.timeout.connect(lambda: ticks.append(time.monotonic()))
    ticking.start(50)

    importing = Importing(win, monkeypatch, path)
    took = importing.taken()
    ticking.stop()

    moments = [importing.started, *(t for t in ticks if t > importing.started), importing.started + took]
    wait = max(b - a for a, b in zip(moments, moments[1:]))
    print(f"\nimported {path.stat().st_size / 2**20:.1f} MB in {took:.2f} s; the editor's longest wait {wait:.2f} s")
    assert wait < BLOCKED, f"the editor waited {wait:.2f} s while it imported (in {took:.2f} s)"
    assert took < IMPORT_SECONDS, f"the import took {took:.2f} s"
    assert_report_look(run_look(env, win, tab))


# --- the licence list -------------------------------------------------------------------------------------------------

def licence_files(distribution: str) -> list[bytes]:
    """An installed distribution's licence files: in its .dist-info, a licenses folder's or a LICENSE* file."""
    return [f.locate().read_bytes() for f in metadata.distribution(distribution).files
            if ".dist-info" in str(f) and (f.parent.name == "licenses" or f.name.upper().startswith("LICENSE"))]


@pytest.mark.invariant("TS-12")
def test_the_packaged_editor_carries_the_licences_of_olefile_and_compressed_rtf(tmp_path):
    """Row 2: the editor build's archive has, in its licenses folder, the licence texts of olefile (BSD) and
    compressed-rtf (MIT), which the import reads .msg files with. packaging/build.py runs as in CI, on a copy of the
    project, with PyInstaller's bundling left out."""
    repo = tmp_path / "repo"
    shutil.copytree(REPO, repo, ignore=shutil.ignore_patterns(".git", ".venv", "dist", "build", "tests", "__pycache__",
                                                             ".pytest_cache"))
    fake = fake_package(tmp_path / "fake", "PyInstaller", "")
    (fake / "PyInstaller" / "__main__.py").write_text(FAKE_PYINSTALLER, encoding="utf-8")

    done = subprocess.run([sys.executable, str(repo / "packaging" / "build.py")], cwd=repo, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=300,
                          env={**os.environ, "PYTHONPATH": on_path(fake)})

    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    [archive] = [p for p in (repo / "dist").iterdir() if p.name.endswith((".zip", ".tar.gz"))]
    files = {name: as_text(data) for name, data in archive_files(archive).items()
             if name.startswith("taskloom/licenses/")}
    for distribution in ("olefile", "compressed-rtf"):
        licences = licence_files(distribution)
        assert licences, f"{distribution} is installed with no licence file"
        for licence in licences:
            assert as_text(licence) in files.values(), f"{distribution}'s licence is not in {sorted(files)}"
