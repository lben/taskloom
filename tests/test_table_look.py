"""The Table look in Settings (stage 8b, 0.47.0): TS-17 but Send to server…, and row 5 of "Combinations and edge
values, 0.47.0" but its Send to server part. Tools > Settings…, "Table look: Edit…" opens a window with the Table
Stylizer's sample and style bar on a made-up table, for the whole table, the header row, the body and the stripes (no
columns, rules or number formats), with More…, Import from a file… (what applies only to columns listed as not taken),
Reset to Taskloom's look, and Cancel leaving it as it was. Kept in the Taskloom folder, it is the look of every table
Taskloom writes on this computer: a table in Send Email and in HTML Template, Taskloom's run notices, and whatever a
Table Stylizer leaves unset (what it sets is its own). It writes only styles from TS-5's list and values TS-6 accepts;
a refused value typed into its file makes Validate and a run that writes a table fail, naming the setting and the file,
while run notices still go out in Taskloom's built-in look. Its output does not depend on the editor's theme.

Driven through the real entry points: the editor window (the `win` fixture) and its Settings dialog with real clicks on
the sample; `taskloom validate` and `taskloom run` (with --notify for the notices) on a temporary Taskloom folder; flows
run as `taskloom run` runs them, in this process (run_here), for the many cases of each setting at each scope. Mail
goes to a local server (the `smtp` fixture); a file picker is patched to give a made-up file.

How a look is read, in an email as a mail program shows it and in the sample as Qt lays it out: a cell's fill, text
colour, font, size, letter spacing, bold, italic, line, line height, alignment and vertical alignment are its own or
those of its row and table (a <th> is bold unless it says otherwise); its padding and borders are its own; its case is
its text. A setting set only for the whole table is not checked there on the header row where Taskloom's own look sets
it (fill, text colour, bold, top and bottom padding): the look acts as a Stylizer's settings at the same scope, which
another test checks email against email, so 8a's Stylizer decides which wins; the stripes are Taskloom's
own (#f3f6f9) over the body's fill unless the look sets them; alignment and case are checked on the text column.

What the implementer must give (the words are the approved mockup's, notes/stages/stage-08-mockup, pictures 17,
17-dark, 17a and 17c, and stylizer_mockup.py):
- Settings: a form row labelled "Table look", directly under "Theme": a button "Edit…" and the label "for every table
  Taskloom writes on this computer".
- The window: its title "Table look"; the labels LOOK_NOTE and SAMPLE_NOTE; a QTextBrowser named (accessible name)
  "Sample" showing the made-up table MADE_UP as the email page; buttons "Import from a file…", "Reset to Taskloom's
  look", OK and Cancel. A click on the header row shows the "Style bar" (as the Stylizer's: a "Scope" box, buttons
  "Fill", "Text colour", "Bold", "Line", "Align left", "Align centre", "Align right", "More…") with the Scope "Header
  row"; on the body, "Body"; the Scope box offers exactly "Whole table", "Header row", "Body", "Stripes". More… is the
  Stylizer's widget named "More" ("More for the header row", ...), without the rows "Format:", "Decimals:" and
  "Wrap:"; no "Number format" box, no "$", "%", "1,000" or "Add rule…" button, no "Columns" or "Rules" group.
- Import from a file… takes the file QFileDialog.getOpenFileName gives; the window then says "Imported the look of
  <file name>", then "Not taken:" and a line per thing, "• <what> – <why>" (an en dash between them; the same list as
  the import in Properties, tests/test_table_stylizer_import.py), naming a width of 120px, td.amount's alignment and
  td.late's fill, the why of the first two saying there are no columns; and "Cancel keeps the table look as it was."
- The file: LOOK_FILE, "table-look.yaml" in the Taskloom folder (TASKLOOM_HOME): a YAML mapping with the keys table,
  header, body and stripes (each optional), each holding the Table Stylizer's look keys for that scope
  (stage-08-schema.md, section 2); none (or nothing set in it) is Taskloom's own look. OK (then Save in Settings)
  writes it; Reset to Taskloom's look then OK leaves none or nothing set in it.
- With a value TS-6 refuses in the file, `taskloom validate` and `taskloom run` of a flow that writes a table end with
  an error naming the file (table-look.yaml) and the setting's key."""

import copy
import os
import re

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QFont, QTextCharFormat, QTextCursor, QTextDocumentFragment, QTextLength, QTextTable  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox,  # noqa: E402
                               QDialogButtonBox, QFileDialog, QGroupBox, QLabel, QLineEdit, QPushButton, QTextEdit,
                               QToolTip, QWidget)

from tests.table_stylizer_output import (CELL_STYLE, MAIL, STYLIZE, assert_on_the_fixed_list,  # noqa: E402
                                         declarations, document, families, html_of, outputs, python_table, run_here,
                                         styled, stylizer, write_flow)
from tests.test_paths_editor_editing import menu, press, settle, when_dialog_shows  # noqa: E402
from tests.test_table_stylizer_clicks import choose_like, fields, rect_at  # noqa: E402
from tests.test_table_stylizer_editor import (AMBER, BLACK, GREEN, MORE, QUICK, RED, choose, click,  # noqa: E402
                                              enter, in_combo, in_spin_box, look_as_found, one, pick_colour, plain,
                                              row, text_of, theme, visible, wait_for)
from tests.test_table_stylizer_look import BASIC  # noqa: E402
from tests.test_table_stylizer_import import listed  # noqa: E402
from tests.test_template_styles import effective  # noqa: E402

assert look_as_found  # (a fixture these tests use)

LOOK_FILE = "table-look.yaml"
ROW, EDIT, ROW_NOTE = "Table look", "Edit…", "for every table Taskloom writes on this computer"
TITLE = "Table look"
LOOK_NOTE = ("Used by every table Taskloom writes on this computer: tables in Send Email and HTML Template, Taskloom's "
             "run notices, and whatever a Table Stylizer leaves unset.")
SAMPLE_NOTE = ("Sample: a made-up table (text, a number, a date, money). Click the header row or the body to style it; "
               "the bar's first box widens it to the whole table or narrows it to the stripes.")
IMPORT, RESET = "Import from a file…", "Reset to Taskloom's look"
SAMPLE, BAR, SCOPE, MORE_PANEL = "Sample", "Style bar", "Scope", "More"
SCOPES = {"table": "Whole table", "header": "Header row", "body": "Body", "stripes": "Stripes"}
MADE_UP = [["Item", "Count", "Due", "Amount"],
           ["Paper", "1,200", "8 Dec 2026", "$1,234.50"],
           ["Toner", "14", "9 Dec 2026", "$389.90"],
           ["Labels", "350", "11 Dec 2026", "$42.00"],
           ["Staples", "60", "15 Dec 2026", "$18.75"]]
SAMPLE_TEXTS = [r[0] for r in MADE_UP]  # the text column, the header row first
EMAIL_TEXTS = ["Region", "north east", "South", "west", "EU"]  # BASIC's text column, as typed
INK, HEADER_BG, STRIPE = "#1c2530", "#2c5d8f", "#f3f6f9"  # Taskloom's own look (report.TABLE_LOOK)
HEADER_OWN = {"fill", "color", "bold", "padding_top", "padding_bottom"}  # what Taskloom's own header row sets
SIDES = ("top", "right", "bottom", "left")
LOOK = {"table": {"font": "Georgia"}, "header": {"fill": "#123456"}, "body": {"color": "#7f0000"}}
SPOILED = "red;}</style><script>alert(1)</script>"


@pytest.fixture(autouse=True)
def this_computer(tmp_path, monkeypatch):
    """The Taskloom folder is the test's own (the same as the `env` and `win` fixtures'); Save in Settings writes
    Windows' Startup script into the test's folder, never the real one."""
    monkeypatch.setenv("TASKLOOM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))


# --- the look file ---------------------------------------------------------------------------------------------------

def write_look(home, look: dict):
    home.mkdir(parents=True, exist_ok=True)
    path = home / LOOK_FILE
    path.write_text(yaml.safe_dump(look, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def read_look(home) -> dict:
    path = home / LOOK_FILE
    assert path.exists(), f"no {LOOK_FILE} in the Taskloom folder: {sorted(p.name for p in home.iterdir())}"
    found = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    assert isinstance(found, dict), f"{LOOK_FILE} holds {found!r}, not a mapping"
    return found


def set_in(look: dict) -> dict:
    """The scopes the look sets something for."""
    return {scope: values for scope, values in look.items() if values}


def holds_nothing(home) -> bool:
    return not (home / LOOK_FILE).exists() or set_in(read_look(home)) == {}


# --- Settings and the Table look window ------------------------------------------------------------------------------

def in_settings(win, do):
    """Tools > Settings…: do(dialog), which closes it."""
    done = []

    def act(dialog):
        try:
            do(dialog)
            done.append(None)
        except BaseException as e:  # (raised again below, in the test)
            done.append(e)

    when_dialog_shows(win, act)
    menu(win, "Settings…").trigger()
    settle()
    assert done, "Tools > Settings… showed no dialog"
    if done[0] is not None:
        raise done[0]


def windows_titled(title: str) -> list[QWidget]:
    return [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle() == title]


def in_look_window(win, do, settings_button: str = "Save"):
    """Tools > Settings…, Table look: Edit…; do(window) in the Table look window (do closes it with OK or Cancel);
    then Settings' `settings_button`."""
    seen, failed, tries = [], [], [0]

    def look_for():
        found = windows_titled(TITLE)
        if not found:
            tries[0] += 1
            if tries[0] < 300:
                QTimer.singleShot(20, look_for)
            return
        window = found[0]
        seen.append(window)
        try:
            do(window)
        except BaseException as e:
            failed.append(e)
        finally:
            if window.isVisible():  # (something went wrong: do not leave it waiting for a click)
                window.close()

    def in_dialog(dialog):
        edit = one(row(dialog, ROW), QAbstractButton, EDIT)
        QTimer.singleShot(0, look_for)
        click(edit)  # (a window waiting for its OK or Cancel waits inside this click)
        wait_for(lambda: bool(failed) or bool(seen) and not windows_titled(TITLE), 10,
                 lambda: f"{ROW}: {EDIT} opened no window titled {TITLE!r}" if not seen
                 else f"the {TITLE} window is still open")
        if failed:
            raise failed[0]
        press(dialog, settings_button)

    in_settings(win, in_dialog)


def finish(window, which: str):
    """OK or Cancel at the window's foot."""
    standard = {"OK": QDialogButtonBox.Ok, "Cancel": QDialogButtonBox.Cancel}[which]
    found = [b.button(standard) for b in window.findChildren(QDialogButtonBox)
             if visible(b) and b.button(standard) is not None]
    found = found or [b for b in window.findChildren(QPushButton) if visible(b) and b.text().replace("&", "") == which]
    assert len(found) == 1, f"the {TITLE} window has {len(found)} {which} buttons"
    found[0].click()
    settle()


def said(window) -> str:
    """Every label the window shows, one per line (a label's own lines kept)."""
    texts = []
    for label in window.findChildren(QLabel):
        if visible(label):
            text, kind = label.text(), label.textFormat()
            rich = kind == Qt.RichText or (kind == Qt.AutoText and Qt.mightBeRichText(text))
            texts.append(QTextDocumentFragment.fromHtml(text).toPlainText() if rich else text)
    return "\n".join(texts)


def said_flat(window) -> str:
    return " ".join(plain(label) for label in window.findChildren(QLabel) if visible(label))


def named_in(root: QWidget, name: str, kind=QWidget) -> list[QWidget]:
    return [w for w in root.findChildren(kind) if w.accessibleName() == name and visible(w)]


def buttons_reading(root: QWidget, text: str) -> list[QAbstractButton]:
    return [b for b in root.findChildren(QAbstractButton)
            if visible(b) and (b.text().replace("&", "") == text or b.accessibleName() == text)]


# --- the sample ------------------------------------------------------------------------------------------------------

def look_sample(window) -> QTextEdit:
    found = named_in(window, SAMPLE, QTextEdit)
    assert len(found) == 1, f"the {TITLE} window shows {len(found)} samples (a QTextBrowser named {SAMPLE!r})"
    return found[0]


def look_table(window) -> QTextTable | None:
    """The made-up table in the sample: the innermost table of the email page."""
    tables = []

    def walk(frame):
        for child in frame.childFrames():
            if isinstance(child, QTextTable):
                tables.append(child)
            walk(child)

    walk(look_sample(window).document().rootFrame())
    inner = [t for t in tables if not any(o is not t and t.firstPosition() < o.firstPosition()
                                          and o.lastPosition() < t.lastPosition() for o in tables)]
    return max(inner, key=lambda t: t.rows() * t.columns()) if inner else None


def look_grid(window) -> list[list[str]]:
    table = look_table(window)
    return [] if table is None else [[text_of(table, r, c) for c in range(table.columns())]
                                     for r in range(table.rows())]


def showing(window):
    """Wait until the sample shows the made-up table (a header row and four rows)."""
    wait_for(lambda: len(look_grid(window)) == len(MADE_UP), QUICK,
             lambda: f"the sample does not show the made-up table: {look_grid(window)}")


def click_cell(window, r: int, c: int):
    """Click the middle of the text of the sample's cell (r, c), as a user clicks it (scrolled to it first)."""
    def point():
        view, table = look_sample(window), look_table(window)
        cell = table.cellAt(r, c)
        first = rect_at(view, cell.firstCursorPosition().position())
        last = rect_at(view, cell.lastCursorPosition().position())
        if abs(first.center().y() - last.center().y()) > 2:
            return view, QPoint(first.left() + 3, first.center().y())
        return view, QPoint((first.left() + last.right()) // 2, first.center().y())

    view, at = point()
    area = view.viewport().rect()
    if not area.contains(at):
        for bar, where, size in ((view.horizontalScrollBar(), at.x(), area.width()),
                                 (view.verticalScrollBar(), at.y(), area.height())):
            if not 0 <= where < size:
                bar.setValue(bar.value() + where - size // 2)
        settle()
        view, at = point()
    assert view.viewport().rect().contains(at), f"the sample's cell ({r}, {c}) cannot be brought into view"
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    settle()


def _flag(value) -> int:
    return value.value if hasattr(value, "value") else int(value)


BORDER_STYLES = {"BorderStyle_Dotted": "dotted", "BorderStyle_Dashed": "dashed", "BorderStyle_Solid": "solid",
                 "BorderStyle_Double": "double"}
VERTICAL = {QTextCharFormat.AlignTop: "top", QTextCharFormat.AlignMiddle: "middle",
            QTextCharFormat.AlignBottom: "bottom"}


def sample_seen(table: QTextTable, r: int, c: int) -> dict:
    """What the sample shows of the cell (r, c), as Qt laid it out."""
    cell = table.cellAt(r, c)
    f = cell.format().toTableCellFormat()
    cursor = QTextCursor(cell.firstCursorPosition())
    cursor.movePosition(QTextCursor.NextCharacter)
    char, block = cursor.charFormat(), cursor.blockFormat()
    fill = None if f.background().style() == Qt.NoBrush else f.background().color().name()
    sides = {}
    for side in SIDES:
        name = side.capitalize()
        width, kind = getattr(f, f"{side}Border")(), getattr(f, f"{side}BorderStyle")()
        style = BORDER_STYLES.get(getattr(kind, "name", ""), None)
        sides[side] = None if width <= 0 or style is None else (
            round(width), style, getattr(f, f"{side}BorderBrush")().color().name())
        assert name  # (each side read)
    horizontal = _flag(block.alignment()) & 0xF
    return {"text": text_of(table, r, c), "fill": None if fill == "#ffffff" else fill,
            "color": None if char.foreground().style() == Qt.NoBrush else char.foreground().color().name(),
            "font": ((char.fontFamilies() or [None])[0] or "").lower() or None,
            "size": char.font().pixelSize() if char.font().pixelSize() > 0 else None,
            "letter_spacing": (round(char.fontLetterSpacing(), 2)
                               if char.fontLetterSpacingType() == QFont.AbsoluteSpacing else 0.0),
            "bold": char.fontWeight() >= 600, "italic": char.fontItalic(),
            "line": "underline" if char.fontUnderline() else "strikethrough" if char.fontStrikeOut() else "none",
            "line_height": round(block.lineHeight()) if _flag(block.lineHeightType()) else None,
            "align": {1: "left", 2: "right", 4: "center"}.get(horizontal, "left"),
            "valign": VERTICAL.get(f.verticalAlignment()),
            **{f"padding_{side}": round(getattr(f, f"{side}Padding")()) for side in SIDES},
            **{f"border_{side}": sides[side] for side in SIDES}, "border": tuple(sides[s] for s in SIDES)}


def sample_whole(table: QTextTable) -> dict:
    width = table.format().width()
    return {"width": "full" if width.type() == QTextLength.PercentageLength and width.rawValue() == 100 else "fit",
            "position": "center" if _flag(table.format().alignment()) & _flag(Qt.AlignHCenter) else "left"}


def sample_cells(window) -> tuple[list[list[dict]], dict]:
    table = look_table(window)
    return ([[sample_seen(table, r, c) for c in range(table.columns())] for r in range(table.rows())],
            sample_whole(table))


def header_fill(window):
    return sample_seen(look_table(window), 0, 0)["fill"]


def header_fill_shown(window):
    """header_fill, or None while the window shows no sample: content built again (as when an import ends, on a
    timer) is shown by Qt at its next turn of events, so a wait can look in between."""
    return header_fill(window) if named_in(window, SAMPLE, QTextEdit) else None


# --- the style bar and More… in the window ---------------------------------------------------------------------------

def look_bar(window) -> QWidget:
    found = named_in(window, BAR)
    assert len(found) == 1, f"the {TITLE} window shows {len(found)} style bars (a widget named {BAR!r})"
    return found[0]


def look_scope(window) -> QComboBox:
    return one(look_bar(window).findChildren(QComboBox), QComboBox, SCOPE)


def scope_now(window) -> str | None:
    return look_scope(window).currentText() if named_in(window, BAR) else None


def selects(window, text: str, what: str):
    wait_for(lambda: scope_now(window) == text, QUICK, lambda: f"{what}: the Scope is {scope_now(window)!r}, not {text!r}")


def in_bar(window, kind, name: str):
    return one(look_bar(window).findChildren(kind), kind, name)


def bar_line(window, text: str):
    listed = in_bar(window, QAbstractButton, "Line").menu()
    assert listed is not None, "the bar's Line button has no menu"
    found = [a for a in listed.actions() if a.text().replace("&", "") == text]
    assert found, f"{text!r} is not in Line's menu: {[a.text() for a in listed.actions()]}"
    found[0].trigger()
    settle()


def look_more(window) -> QWidget:
    if not named_in(window, MORE_PANEL):
        click(in_bar(window, QAbstractButton, MORE))
    found = named_in(window, MORE_PANEL)
    assert len(found) == 1, f"the {TITLE} window shows {len(found)} More panels (a widget named {MORE_PANEL!r})"
    return found[0]


def more_title(window) -> str:
    titles = [plain(t) for t in look_more(window).findChildren(QLabel) if visible(t) and plain(t).startswith("More for ")]
    assert len(titles) == 1, f"More shows {len(titles)} titles 'More for …'"
    return titles[0]


def more_rows(window) -> set[str]:
    return {plain(t) for t in look_more(window).findChildren(QLabel) if visible(t) and plain(t).endswith(":")}


def in_more(window, label: str, kind, text: str | None = None):
    found = [w for w in fields(look_more(window), label) if isinstance(w, kind) and w.isEnabled()
             and not (kind is not QComboBox and in_combo(w)) and not (kind is QLineEdit and in_spin_box(w))]
    return one(found, kind, text)


def more_named(window, kind, name: str):
    return one([w for w in look_more(window).findChildren(kind) if w.accessibleName() == name], kind, name)


# --- the email's table, read as a mail program shows it --------------------------------------------------------------

def _px(value) -> float | None:
    found = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", value or "")
    return float(found.group(1)) if found else None


def _side(style: dict, side: str):
    width, kind, colour = (style.get(f"border-{side}-{k}") for k in ("width", "style", "color"))
    if kind in (None, "none", "hidden") or not _px(width):
        return None
    return round(_px(width)), kind, colour


def email_seen(cell, table) -> dict:
    """What a mail program shows of a cell: as sample_seen."""
    chain, at = [], cell
    while at is not None:
        chain.append(at)
        if at is table:
            break
        at = at.parent
    styles = [effective(e.attrs.get("style") or "") for e in chain]

    def first(prop: str, attr: str | None = None):
        for element, style in zip(chain, styles):
            if style.get(prop):
                return style[prop]
            if attr and element.attrs.get(attr):
                return element.attrs[attr].lower()
        return None

    own = styles[0]
    fill, family, weight = first("background-color", "bgcolor"), first("font-family"), first("font-weight")
    sides = {side: _side(own, side) for side in SIDES}
    size, height = _px(first("font-size")), _px(first("line-height"))
    return {"text": cell.text, "fill": None if fill in (None, "#ffffff", "transparent", "none") else fill,
            "color": first("color"), "font": families(family)[0].lower() if family else None,
            "size": round(size) if size else None, "letter_spacing": _px(first("letter-spacing")) or 0.0,
            "bold": weight in ("bold", "bolder", "600", "700", "800", "900") if weight else cell.tag == "th",
            "italic": first("font-style") == "italic",
            "line": {"underline": "underline", "line-through": "strikethrough"}.get(first("text-decoration"), "none"),
            "line_height": round(height) if height else None,
            "align": first("text-align", "align") or "left", "valign": first("vertical-align", "valign") or "middle",
            **{f"padding_{side}": round(_px(own.get(f"padding-{side}")) or 0) for side in SIDES},
            **{f"border_{side}": sides[side] for side in SIDES}, "border": tuple(sides[s] for s in SIDES)}


def email_element(html: str):
    """The email's one data table: the table, holding no other, with header cells."""
    found = [t for t in document(html).all("table") if not t.all("table") and t.all("th")]
    assert len(found) == 1, f"{len(found)} tables with header cells in the email: {html[:800]}"
    return found[0]


def email_cells(html: str) -> tuple[list[list[dict]], dict]:
    table = email_element(html)
    cells = [[email_seen(c, table) for c in tr.all("th", "td")] for tr in table.all("tr")]
    style = effective(table.attrs.get("style") or "")
    whole = {"width": "full" if table.attrs.get("width") == "100%" or style.get("width") == "100%" else "fit",
             "position": "center" if (table.attrs.get("align") or "").lower() == "center"
             or (style.get("margin-left") == "auto" and style.get("margin-right") == "auto") else "left"}
    return cells, whole


ATTRS = {"width": lambda v: v == "100%" or v.isdigit(), "align": lambda v: v in ("left", "center", "right"),
         "valign": lambda v: v in ("top", "middle", "bottom"),
         "bgcolor": lambda v: bool(re.fullmatch(r"#[0-9a-f]{6}", v))}


def off_the_list(before: str, after: str) -> list[str]:
    """What the look added to or changed in the email's own table (not the Stylizer's) that is not on TS-5's list."""
    old, new = email_element(before), email_element(after)
    pairs = list(zip([old] + old.all("tr", "th", "td"), [new] + new.all("tr", "th", "td")))
    assert len(old.all("tr", "th", "td")) == len(new.all("tr", "th", "td")), "the look changed the table's shape"
    problems = []
    for was, now in pairs:
        where = f"<{now.tag}> {now.text[:20]!r}" if now.tag in ("th", "td") else f"<{now.tag}>"
        kept = dict(declarations(was.attrs.get("style") or ""))
        written = declarations(now.attrs.get("style") or "")
        for name, value in written:
            if kept.get(name) != value and (name not in CELL_STYLE or not CELL_STYLE[name](value)):
                problems.append(f"{where}: {name}: {value} is not on TS-5's list")
        names = [n for n, _ in written]
        if ("line-height" in names) != ("mso-line-height-rule" in names):
            problems.append(f"{where}: line-height without mso-line-height-rule: exactly, or the other way round")
        for name, value in now.attr_list:
            if name != "style" and was.attrs.get(name) != value and not ATTRS.get(name, lambda v: False)(value or ""):
                problems.append(f"{where}: the attribute {name}={value!r} is not on the list")
    return problems


# --- what a look gives each cell -------------------------------------------------------------------------------------

def wanted(look: dict, key: str) -> dict:
    """{kind of cell: the value the look gives it for `key`} (header, body, stripe: the 2nd and 4th rows), as Taskloom's
    own look under it and each narrower scope over a wider one; a kind not listed is not checked."""
    found = {}
    for kind, scopes in (("header", ("table", "header")), ("body", ("table", "body")), ("stripe", ("table", "body"))):
        setting = [s for s in scopes if key in (look.get(s) or {})]
        value = look[setting[-1]][key] if setting else None
        if key == "fill" and kind == "stripe":
            stripes = (look.get("stripes") or {}).get("fill")
            value = STRIPE if stripes is None else value if stripes == "none" else stripes
        if value is None or (kind == "header" and key in HEADER_OWN and "header" not in setting):
            continue
        found[kind] = value
    return found


def as_seen(key: str, value):
    if key == "fill":
        return None if value in ("none", "#ffffff") else value.lower()
    if key in ("color", "font"):
        return value.lower()
    if key.startswith("border"):
        side = None if value == "none" or value["width"] == 0 else (value["width"], value["style"], value["color"])
        return (side,) * 4 if key == "border" else side
    if key == "letter_spacing":
        return float(value)
    return value


def mismatches(cells: list[list[dict]], look: dict, key: str, texts: list[str]) -> list[str]:
    want = wanted(look, key)
    assert want, f"the case {look} checks nothing"
    found = []
    for r, cells_of_row in enumerate(cells):
        kind = "header" if r == 0 else "body" if r % 2 else "stripe"
        for c, got in enumerate(cells_of_row):
            if kind not in want or (key in ("align", "case") and c):
                continue
            if key == "case":
                expected, actual = (str.upper if want[kind] == "upper" else str.lower)(texts[r]), got["text"]
            else:
                expected, actual = as_seen(key, want[kind]), got[key]
            if actual != expected:
                found.append(f"{kind} row {r}, column {c}: {key} {actual!r}, not {expected!r}")
    return found


def pattern_problems(cells: list[list[dict]], pattern: str) -> list[str]:
    def drawn(r, c, side):
        return cells[r][c][f"border_{side}"] is not None

    rows, columns = len(cells), len(cells[0])
    between_columns = [(r, c) for r in range(rows) for c in range(columns - 1)
                       if drawn(r, c, "right") or drawn(r, c + 1, "left")]
    between_rows = [(r, c) for r in range(rows - 1) for c in range(columns)
                    if drawn(r, c, "bottom") or drawn(r + 1, c, "top")]
    outside = (all(drawn(0, c, "top") and drawn(rows - 1, c, "bottom") for c in range(columns))
               and all(drawn(r, 0, "left") and drawn(r, columns - 1, "right") for r in range(rows)))
    anything = any(drawn(r, c, s) for r in range(rows) for c in range(columns) for s in SIDES)
    problems = []
    if pattern == "none" and anything:
        problems.append("a border is drawn")
    if between_columns:
        problems.append(f"lines between columns, e.g. right of the cells {between_columns[:3]}")
    if pattern == "rows" and len(between_rows) != (rows - 1) * columns:
        problems.append("not every line between rows is drawn")
    if pattern == "outside" and (between_rows or not outside):
        problems.append(f"lines between rows ({between_rows[:3]}) or the outside not drawn all round")
    return problems


def problems_of(cells, whole: dict, key: str, look: dict, texts: list[str]) -> list[str]:
    if key == "borders":
        return pattern_problems(cells, look["table"]["borders"])
    if key in ("width", "position"):
        return [] if whole[key] == look["table"][key] else [f"the table's {key} is {whole[key]!r}"]
    return mismatches(cells, look, key, texts)


# --- each setting at each scope (row 5) ------------------------------------------------------------------------------

B1, B2 = {"width": 2, "style": "dashed", "color": "#111111"}, {"width": 3, "style": "dotted", "color": "#222222"}
VALUES = {  # key: (a value, another): each differs from Taskloom's own look where it is checked
    "font": ("Georgia", "Verdana"), "size": (15, 18), "letter_spacing": (1.5, 2.5), "color": ("#111111", "#222222"),
    "fill": ("#444444", "#555555"), "bold": (True, False), "italic": (True, False),
    "line": ("underline", "strikethrough"), "case": ("upper", "lower"), "line_height": (30, 20),
    "align": ("center", "right"), "valign": ("top", "bottom"), "padding_top": (12, 20), "padding_right": (16, 23),
    "padding_bottom": (13, 21), "padding_left": (14, 22),
    **{key: (B1, B2) for key in ("border", "border_top", "border_right", "border_bottom", "border_left")},
}
HEADER_ALONE = {"italic": True}  # (a header row not italic is Taskloom's own)
BODY_OVER = {"bold": (False, True), "italic": (False, True)}  # (the body not bold, not italic is Taskloom's own)


def cases() -> dict:
    """{case id: (the key it checks, the look)}: each setting alone at each of its scopes, and the header row's and
    the body's over the whole table's; the stripes' fill alone, over the body's, and no stripes; the whole table's
    borders pattern, width and position."""
    found = {}
    for key, (a, b) in VALUES.items():
        wide, narrow = BODY_OVER.get(key, (a, b))
        found.update({f"{key}-table": (key, {"table": {key: a}}),
                      f"{key}-header": (key, {"header": {key: HEADER_ALONE.get(key, b)}}),
                      f"{key}-body": (key, {"body": {key: a}}),
                      f"{key}-header-over-table": (key, {"table": {key: a}, "header": {key: b}}),
                      f"{key}-body-over-table": (key, {"table": {key: wide}, "body": {key: narrow}})})
    found.update({"fill-stripes": ("fill", {"stripes": {"fill": "#777777"}}),
                  "fill-stripes-over-body": ("fill", {"body": {"fill": "#666666"}, "stripes": {"fill": "#777777"}}),
                  "fill-no-stripes": ("fill", {"body": {"fill": "#666666"}, "stripes": {"fill": "none"}}),
                  **{f"borders-{p}": ("borders", {"table": {"borders": p}}) for p in ("rows", "outside", "none")},
                  "width-full": ("width", {"table": {"width": "full"}}),
                  "position-center": ("position", {"table": {"position": "center"}})})
    return found


CASES = cases()


def mail(subject: str) -> dict:
    block = copy.deepcopy(MAIL)
    block["config"]["subject"] = subject
    return block


def both_tables(env, smtp) -> tuple[str, str]:
    """(Send Email's email of a table, the email of the same table through a Table Stylizer set to nothing) of one
    run, as `taskloom run` runs it."""
    path = write_flow(env.root / "both.yaml", {
        "data": python_table(BASIC), "plain": mail("Plain"), STYLIZE: stylizer({}), "styled": mail("Styled")},
        ["data.table -> plain.body", "data.table -> stylize.table", "stylize.html -> styled.body"])
    sent = len(smtp.messages)
    result, failed = run_here(env, path)
    assert result.status == "success" and failed == {}, failed
    got = {m["Subject"]: html_of(m) for m in smtp.messages[sent:]}
    assert sorted(got) == ["Plain", "Styled"], sorted(got)
    return got["Plain"], got["Styled"]


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("name", list(CASES))
def test_each_setting_at_each_scope_is_the_look_of_send_emails_table_and_of_a_stylizer_setting_nothing(
        env, smtp, name):
    """Row 5: the look file holding one setting at one scope, or a narrower scope's over the whole table's: the table
    Send Email sends, and the one a Table Stylizer set to nothing sends, show it in each cell it reaches; the
    Stylizer's stays on TS-5's list."""
    key, look = CASES[name]
    write_look(env.home, look)

    plain_html, styled_html = both_tables(env, smtp)

    assert_on_the_fixed_list(styled_html)
    problems = [f"Send Email's table: {p}" for p in problems_of(*email_cells(plain_html), key, look, EMAIL_TEXTS)]
    problems += [f"the Stylizer's table: {p}" for p in problems_of(*email_cells(styled_html), key, look, EMAIL_TEXTS)]
    assert not problems, f"{LOOK_FILE} {look}:\n" + "\n".join(problems[:30])


BY_KEY = {key: [name for name, (k, _) in CASES.items() if k == key] for key, _ in CASES.values()}


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("key", list(BY_KEY))
def test_each_setting_at_each_scope_shows_in_the_table_look_windows_sample(win, key):
    """Row 5: the look file holding one setting at one scope, or a narrower scope's over the whole table's (each case
    of the setting in turn, in one editor window): the Table look window opened from Settings shows it in each cell
    of the made-up table it reaches."""
    problems = []
    for name in BY_KEY[key]:
        look = CASES[name][1]
        write_look(win.home.root, look)
        got = {}

        def do(window):
            showing(window)
            got["cells"], got["whole"] = sample_cells(window)
            finish(window, "Cancel")

        in_look_window(win, do, "Cancel")
        problems += [f"{name} {look}: {p}" for p in problems_of(got["cells"], got["whole"], key, look, SAMPLE_TEXTS)]

    assert not problems, "\n".join(problems[:40])


# --- the window ------------------------------------------------------------------------------------------------------

def form_labels(dialog) -> list[str]:
    from PySide6.QtWidgets import QFormLayout

    found = []
    for form in dialog.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            item = form.itemAt(r, QFormLayout.LabelRole)
            if item is not None and isinstance(item.widget(), QLabel) and visible(item.widget()):
                found.append(plain(item.widget()))
    return found


@pytest.mark.invariant("TS-17")
def test_settings_has_a_table_look_row_under_theme_whose_edit_opens_the_table_look_window(win):
    """Tools > Settings…: the row "Table look", directly under "Theme", holds "Edit…" and says what it is for; Edit…
    opens the window "Table look": what it is used for, the sample's note, the made-up table, Import from a file…,
    Reset to Taskloom's look, OK and Cancel."""
    rows, got = [], {}

    def do(window):
        showing(window)
        got["said"], got["grid"] = said_flat(window), look_grid(window)
        got["buttons"] = {text: len(buttons_reading(window, text)) for text in (IMPORT, RESET)}
        finish(window, "Cancel")

    def look_at(dialog):
        rows.extend(form_labels(dialog))
        assert ROW in rows and "Theme" in rows, f"Settings' rows: {rows}"
        assert rows.index(ROW) == rows.index("Theme") + 1, f"{ROW!r} is not directly under 'Theme': {rows}"
        notes = [plain(w) for w in row(dialog, ROW) if isinstance(w, QLabel) and visible(w)]
        assert ROW_NOTE in notes, f"the {ROW} row says {notes}, not {ROW_NOTE!r}"

    in_settings(win, lambda dialog: (look_at(dialog), press(dialog, "Cancel")))
    in_look_window(win, do, "Cancel")

    assert LOOK_NOTE in got["said"], got["said"]
    assert SAMPLE_NOTE in got["said"], got["said"]
    assert got["grid"] == MADE_UP, got["grid"]
    assert got["buttons"] == {IMPORT: 1, RESET: 1}, got["buttons"]


@pytest.mark.invariant("TS-17")
def test_a_click_selects_the_header_row_or_the_body_and_there_are_no_columns_rules_or_number_formats(win):
    """A click on a header cell (of a number column) selects the header row, one on a body cell the body: the Scope
    box offers only the whole table, the header row, the body and the stripes, More… is for the scope chosen, and
    nothing is offered for columns, rules or number formats (no Number format box, no $, % or 1,000, no Add rule…, no
    Columns or Rules list, no Format:, Decimals: or Wrap: in More…)."""
    got = {}

    def do(window):
        showing(window)
        click_cell(window, 0, 1)
        selects(window, SCOPES["header"], "a click on the Count header")
        box = look_scope(window)
        got["scopes"] = [box.itemText(i) for i in range(box.count())]
        got["titles"] = [more_title(window)]
        got["rows"] = more_rows(window)
        click_cell(window, 2, 3)
        selects(window, SCOPES["body"], "a click on an Amount cell")
        got["titles"].append(more_title(window))
        for scope in ("stripes", "table"):
            choose(look_scope(window), SCOPES[scope])
            selects(window, SCOPES[scope], f"the Scope box set to {SCOPES[scope]!r}")
            got["titles"].append(more_title(window))
        got["offered"] = {text: len(buttons_reading(window, text)) for text in ("$", "%", "1,000", "Add rule…")}
        got["number boxes"] = len(named_in(window, "Number format"))
        got["groups"] = [g.title() for g in window.findChildren(QGroupBox) if visible(g)]
        finish(window, "Cancel")

    in_look_window(win, do, "Cancel")

    assert got["scopes"] == ["Whole table", "Header row", "Body", "Stripes"], got["scopes"]
    assert got["titles"] == ["More for the header row", "More for the body", "More for the stripes",
                             "More for the whole table"], got["titles"]
    assert not {"Format:", "Decimals:", "Wrap:"} & got["rows"], got["rows"]
    assert {"Font:", "Size:", "Pattern:", "Position:"} <= got["rows"], got["rows"]
    assert got["offered"] == {"$": 0, "%": 0, "1,000": 0, "Add rule…": 0}, got["offered"]
    assert got["number boxes"] == 0
    assert not {"Columns", "Rules"} & {g.replace("&", "") for g in got["groups"]}, got["groups"]


SIDE_VALUES = {"top": (2, RED, "dashed"), "right": (1, GREEN, "dotted"), "bottom": (3, BLACK, "double"),
               "left": (4, AMBER, "solid")}
EVERY = {  # scope: (the bar's and More's values, the settings they give, the sample's cell that shows the fill)
    "header": ({"fill": AMBER, "line": "Underline", "align": "Align centre", "font": "Verdana", "size": 16,
                "case": "lowercase", "letter_spacing": 1, "line_height": 22, "valign": "bottom",
                "padding": {"top": 8, "right": 9, "bottom": 7, "left": 11}},
               {"fill": AMBER, "color": BLACK, "bold": False, "line": "underline", "align": "center",
                "font": "Verdana", "size": 16, "italic": True, "case": "lower", "letter_spacing": 1, "line_height": 22,
                "valign": "bottom", "padding_top": 8, "padding_right": 9, "padding_bottom": 7, "padding_left": 11},
               (0, 0)),
    "body": ({"fill": GREEN, "line": "Strikethrough", "align": "Align right", "font": "Tahoma", "size": 12,
              "case": "Capitalize Each Word", "letter_spacing": 3, "line_height": 18, "valign": "top",
              "padding": {"top": 3, "right": 4, "bottom": 7, "left": 6}},
             {"fill": GREEN, "color": BLACK, "bold": True, "line": "strikethrough", "align": "right", "font": "Tahoma",
              "size": 12, "italic": True, "case": "capitalize", "letter_spacing": 3, "line_height": 18,
              "valign": "top", "padding_top": 3, "padding_right": 4, "padding_bottom": 7, "padding_left": 6},
             (1, 0)),
    "table": ({"fill": RED, "line": "Underline", "align": "Align centre", "font": "Courier New", "size": 14,
               "case": "UPPERCASE", "letter_spacing": 1, "line_height": 19, "valign": "bottom",
               "padding": {"top": 2, "right": 3, "bottom": 4, "left": 5}, "pattern": "Lines between rows",
               "table_width": "Full width", "position": "Centre"},
              {"fill": RED, "color": BLACK, "bold": True, "line": "underline", "align": "center",
               "font": "Courier New", "size": 14, "italic": True, "case": "upper", "letter_spacing": 1,
               "line_height": 19, "valign": "bottom", "padding_top": 2, "padding_right": 3, "padding_bottom": 4,
               "padding_left": 5, "borders": "rows", "width": "full", "position": "center"},
              (1, 0)),
    "stripes": ({"fill": GREEN}, {"fill": GREEN}, (2, 0)),
}


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("scope", list(EVERY))
def test_each_setting_of_each_scope_set_from_the_bar_and_more_is_kept_on_ok_and_writes_only_whats_on_the_list(
        env, smtp, win, look_as_found, scope):
    """In the window, a click on the header row, then the Scope box: from the bar Fill, Text colour, Bold, Line and an
    alignment, from More… the font, size, italic, case, letter spacing, line height, vertical alignment, padding and
    each side's border (for the whole table its pattern, width and position; for the stripes their fill). The sample
    shows the fill at once; OK, then Save, keeps exactly those settings in the look file; then the table Send Email
    sends shows the fill and gained only styles and values on TS-5's list, and a Stylizer's stays on the list."""
    values, expected, (r, c) = EVERY[scope]
    before, _ = both_tables(env, smtp)

    def do(window):
        showing(window)
        click_cell(window, 0, 0)
        selects(window, SCOPES["header"], "a click on the header row")
        if scope != "header":
            choose(look_scope(window), SCOPES[scope])
            selects(window, SCOPES[scope], f"the Scope box set to {SCOPES[scope]!r}")
        pick_colour(in_bar(window, QAbstractButton, "Fill"), values["fill"])
        if scope != "stripes":
            pick_colour(in_bar(window, QAbstractButton, "Text colour"), BLACK)
            click(in_bar(window, QAbstractButton, "Bold"))
            bar_line(window, values["line"])
            click(in_bar(window, QAbstractButton, values["align"]))
            choose_like(in_more(window, "Font:", QComboBox), values["font"])
            enter(in_more(window, "Size:", QAbstractSpinBox), values["size"])
            click(one(look_more(window).findChildren(QAbstractButton), QAbstractButton, "Italic"))
            choose_like(in_more(window, "Case:", QComboBox), values["case"])
            enter(in_more(window, "Letter spacing:", QAbstractSpinBox), values["letter_spacing"])
            enter(in_more(window, "Line height:", QAbstractSpinBox), values["line_height"])
            choose_like(in_more(window, "Vertical:", QComboBox), values["valign"])
            for side, value in values["padding"].items():
                enter(more_named(window, QAbstractSpinBox, f"Padding {side}"), value)
            for side, (width, colour, style) in SIDE_VALUES.items():
                enter(more_named(window, QAbstractSpinBox, f"{side.capitalize()} border width"), width)
                pick_colour(more_named(window, QAbstractButton, f"{side.capitalize()} border colour"), colour)
                choose_like(more_named(window, QComboBox, f"{side.capitalize()} border style"), style)
        if scope == "table":
            choose_like(in_more(window, "Pattern:", QComboBox), values["pattern"])
            choose_like(in_more(window, "Width:", QComboBox), values["table_width"])
            choose_like(in_more(window, "Position:", QComboBox), values["position"])
        wait_for(lambda: sample_seen(look_table(window), r, c)["fill"] == values["fill"], QUICK,
                 lambda: f"the sample's cell ({r}, {c}) is filled {sample_seen(look_table(window), r, c)['fill']}")
        finish(window, "OK")

    in_look_window(win, do)

    sides = {} if scope == "stripes" else {
        f"border_{side}": {"width": w, "style": s, "color": colour} for side, (w, colour, s) in SIDE_VALUES.items()}
    assert set_in(read_look(env.home)) == {scope: {**expected, **sides}}, read_look(env.home)
    plain_html, styled_html = both_tables(env, smtp)
    assert email_cells(plain_html)[0][r][c]["fill"] == values["fill"], email_cells(plain_html)[0][r][c]
    assert not off_the_list(before, plain_html), "\n".join(off_the_list(before, plain_html))
    assert_on_the_fixed_list(styled_html)


def made_up_css() -> str:
    return ("table { border-collapse: collapse; font-family: Arial, Helvetica, sans-serif; font-size: 14px; }\n"
            "th { background-color: #1f4e79; color: #ffffff; font-weight: bold; padding: 8px;"
            " border: 1px solid #000000; }\n"
            "td { padding: 8px; border: 1px solid #000000; }\n"
            "th.item, td.item { width: 120px; }\n"
            "td.amount { text-align: right; }\n"
            "td.late { background-color: #ffc7ce; }\n")


def made_up_html() -> str:
    return ("<!DOCTYPE html><html><head><style>\n" + made_up_css() + "</style></head><body>\n"
            "<table><colgroup><col style=\"width:120px\"><col style=\"width:100px\"></colgroup>\n"
            "<tr><th class=\"item\">Item</th><th class=\"amount\">Amount</th></tr>\n"
            "<tr><td class=\"item\">Paper</td><td class=\"amount\">1,234.50</td></tr>\n"
            "<tr><td class=\"item late\">Toner</td><td class=\"amount\">389.90</td></tr>\n"
            "</table></body></html>\n")


def made_up_file(folder, kind: str):
    """A made-up file to import: a .css, an .html page, or an Outlook .msg whose HTML body is that page."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"team-report.{kind}"
    if kind == "css":
        path.write_text(made_up_css(), encoding="utf-8")
    elif kind == "html":
        path.write_text(made_up_html(), encoding="utf-8")
    else:
        from tests.table_stylizer_msg import write_msg

        write_msg(path, html=made_up_html().encode("ascii"))
    return path


def picks(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(path), "")))


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("kind", ["css", "html", "msg"])
def test_import_from_a_file_takes_the_look_and_lists_what_applies_only_to_columns_as_not_taken(
        win, tmp_path, monkeypatch, look_as_found, kind):
    """Import from a file… of a made-up .css, .html or .msg (th filled #1f4e79 with white text, a column 120px
    wide, td.amount aligned right, td.late filled): the sample's header row shows the fill; the window lists as not
    taken the width, td.amount's alignment (this page has no columns) and td.late's fill, and says Cancel keeps the
    look; OK, then Save, keeps the header row's fill and text colour, and no columns or rules."""
    picked = made_up_file(tmp_path / "looks", kind)
    picks(monkeypatch, picked)
    got = {}

    def do(window):
        showing(window)
        click(one(buttons_reading(window, IMPORT), QAbstractButton))
        wait_for(lambda: "Not taken:" in said(window), QUICK, lambda: f"the window says: {said(window)}")
        wait_for(lambda: header_fill(window) == "#1f4e79", QUICK,
                 lambda: f"the sample's header row is filled {header_fill(window)}, not #1f4e79")
        got["said"] = said(window)
        finish(window, "OK")

    in_look_window(win, do)

    text = got["said"]
    assert f"Imported the look of {picked.name}" in " ".join(text.split()), text
    assert "Cancel keeps the table look as it was." in " ".join(text.split()), text
    items = listed(text, re.compile(r"\b120\s*px"), "td.amount", "td.late")
    for thing in ("120", "td.amount"):
        why = [why for what, why in items if thing in what]
        assert all(re.search(r"\bno columns\b", w) for w in why), f"{thing}: not taken because {why}, not 'no columns'"
    kept = read_look(win.home.root)
    assert set(kept) <= {"table", "header", "body", "stripes"}, kept
    assert (kept.get("header") or {}).get("fill") == "#1f4e79", kept
    assert (kept.get("header") or {}).get("color") == "#ffffff", kept


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("change, had_one", [("bar", True), ("import", True), ("reset", True), ("bar", False)],
                         ids=["a-change-from-the-bar", "an-import", "reset", "a-change-with-no-look-file"])
def test_cancel_leaves_the_table_look_as_it_was(win, tmp_path, monkeypatch, look_as_found, change, had_one):
    """The window opened on a look file (or none), the sample changed (Fill from the bar, Import from a file…, or
    Reset to Taskloom's look), then Cancel, then Save in Settings: the look file is as it was, byte for byte (or
    there is still none, or nothing set in it)."""
    home = win.home.root
    path = write_look(home, {"header": {"fill": "#123456"}, "body": {"color": "#7f0000"}}) if had_one else None
    before = path.read_bytes() if path else None
    picks(monkeypatch, made_up_file(tmp_path / "looks", "css"))
    now = {"bar": GREEN, "import": "#1f4e79", "reset": HEADER_BG}[change]

    def do(window):
        showing(window)
        wait_for(lambda: header_fill(window) == ("#123456" if had_one else HEADER_BG), QUICK,
                 lambda: f"the sample's header row is filled {header_fill(window)}: not the look file's")
        if change == "bar":
            click_cell(window, 0, 0)
            selects(window, SCOPES["header"], "a click on the header row")
            pick_colour(in_bar(window, QAbstractButton, "Fill"), GREEN)
        else:
            click(one(buttons_reading(window, IMPORT if change == "import" else RESET), QAbstractButton))
        wait_for(lambda: header_fill_shown(window) == now, QUICK,
                 lambda: f"the sample's header row is filled {header_fill(window)}, not {now}")
        finish(window, "Cancel")

    in_look_window(win, do)

    if had_one:
        assert path.read_bytes() == before, path.read_text(encoding="utf-8")
    else:
        assert holds_nothing(home), read_look(home)


@pytest.mark.invariant("TS-17")
def test_reset_to_taskloom_s_look_then_ok_puts_taskloom_s_own_look_back(env, smtp, win, look_as_found):
    """The window opened on a look file: Reset to Taskloom's look shows Taskloom's own header row in the sample; OK,
    then Save, leaves no look set, and a table in Send Email shows Taskloom's own look again."""
    write_look(env.home, LOOK)

    def do(window):
        showing(window)
        wait_for(lambda: header_fill(window) == "#123456", QUICK,
                 lambda: f"the sample's header row is filled {header_fill(window)}: not the look file's #123456")
        click(one(buttons_reading(window, RESET), QAbstractButton))
        wait_for(lambda: header_fill(window) == HEADER_BG, QUICK,
                 lambda: f"after Reset the sample's header row is filled {header_fill(window)}, not {HEADER_BG}")
        finish(window, "OK")

    in_look_window(win, do)

    assert holds_nothing(env.home), read_look(env.home)
    plain_html, _ = both_tables(env, smtp)
    cells, _ = email_cells(plain_html)
    assert {cell["fill"] for cell in cells[0]} == {HEADER_BG}, cells[0]
    assert "#7f0000" not in plain_html and "georgia" not in plain_html.lower()


@pytest.mark.invariant("TS-17")
def test_with_a_refused_value_in_the_look_file_the_window_opens_on_taskloom_s_look_saying_why(
        env, smtp, win, look_as_found):
    """A value TS-6 refuses typed into the look file by hand (the guide's `fill: blue`, beside a good body colour):
    Tools > Settings… still opens, and Table look: Edit… opens the window on Taskloom's own look (neither value of the
    file), a line naming the file and the setting. Cancel, then Save, leaves the file as it is, byte for byte; OK,
    then Save, replaces it with the look the window shows, Taskloom's own (no look set), and a flow sending a table
    then passes `taskloom validate`."""
    path = write_look(env.home, {"header": {"fill": "blue"}, "body": {"color": "#7f0000"}})
    before = path.read_bytes()
    told = []

    def ending_with(which: str):
        def do(window):
            showing(window)
            wait_for(lambda: header_fill(window) == HEADER_BG, QUICK,
                     lambda: f"the sample's header row is filled {header_fill(window)}, not Taskloom's own {HEADER_BG}")
            body = {cell["color"] for cells in sample_cells(window)[0][1:] for cell in cells}
            assert "#7f0000" not in body, f"the sample's body text is coloured {body}: the file's, not Taskloom's own"
            told.append(said(window))
            finish(window, which)
        return do

    in_look_window(win, ending_with("Cancel"))
    assert path.read_bytes() == before, path.read_text(encoding="utf-8")
    in_look_window(win, ending_with("OK"))

    assert len(told) == 2
    for shown in told:
        assert any(LOOK_FILE in line and "fill" in line for line in shown.splitlines()), shown
    assert holds_nothing(env.home), read_look(env.home)
    checked = env.taskloom("validate", flow_writing_a_table(env, "send-email"))
    assert checked.returncode == 0, (checked.stdout, checked.stderr)


# --- where the look is used ------------------------------------------------------------------------------------------

def shows_the_look(html: str, header_fill_: str = "#123456", font: str = "georgia") -> list[str]:
    """What in the email's table is not LOOK's: every cell in Georgia, the header row filled #123456, the body's text
    #7f0000."""
    cells, _ = email_cells(html)
    problems = []
    for r, cells_of_row in enumerate(cells):
        for c, cell in enumerate(cells_of_row):
            if cell["font"] != font:
                problems.append(f"row {r}, column {c}: font {cell['font']!r}, not {font!r}")
            if r == 0 and cell["fill"] != header_fill_:
                problems.append(f"header, column {c}: fill {cell['fill']!r}, not {header_fill_!r}")
            if r and cell["color"] != "#7f0000":
                problems.append(f"row {r}, column {c}: text colour {cell['color']!r}, not '#7f0000'")
    return problems


@pytest.mark.invariant("TS-17")
def test_the_look_is_the_look_of_a_table_in_send_email_and_in_an_html_template(env, smtp):
    """With a look file, `taskloom run` of a flow sending a table in Send Email's body and in an HTML Template: both
    emails show the look (the whole table's font, the header row's fill, the body's text colour)."""
    write_look(env.home, LOOK)
    path = write_flow(env.root / "uses.yaml", {
        "data": python_table(BASIC), "plain": mail("Plain"),
        "body": {"type": "reports.html_template", "config": {"template": "<p>Totals</p>{{data}}"}},
        "templated": mail("Template")},
        ["data.table -> plain.body", "data.table -> body.data", "body.html -> templated.body"])

    result = env.taskloom("run", path)

    assert result.returncode == 0, result.stderr
    got = {m["Subject"]: html_of(m) for m in smtp.messages}
    assert sorted(got) == ["Plain", "Template"], sorted(got)
    for subject, html in got.items():
        assert not shows_the_look(html), f"{subject}:\n" + "\n".join(shows_the_look(html))


@pytest.mark.invariant("TS-17")
def test_an_html_template_with_only_a_note_shows_its_table_in_the_look(env, smtp):
    """An HTML Template whose text is only a note, as a new one's is, shows every input in turn: with a look file,
    the email `taskloom run` sends through it shows its table in the look."""
    write_look(env.home, LOOK)

    html = template_table(env, smtp, "<!-- the email body goes here -->")

    assert not shows_the_look(html), "\n".join(shows_the_look(html))


def notices(env):
    env.write("home/settings.yaml", "notify_email: me@example.com\nsmtp_connection: mailer\n")
    return write_flow(env.root / "nightly.yaml",
                      {"fine": {"type": "logic.python", "config": {"inputs": [], "code": "output = 1"}}},
                      name="nightly", notify={"when": ["success"]})


@pytest.mark.invariant("TS-17")
def test_the_look_is_the_look_of_taskloom_s_run_notices(env, smtp):
    """With a look file, `taskloom run --notify` of a flow that succeeds: the run notice's table (its blocks) shows
    the look."""
    write_look(env.home, LOOK)
    path = notices(env)

    result = env.taskloom("run", path, "--notify")

    assert result.returncode == 0, result.stderr
    [notice] = smtp.messages
    assert notice["Subject"] == "[Taskloom] nightly succeeded"
    assert not shows_the_look(html_of(notice)), "\n".join(shows_the_look(html_of(notice)))


@pytest.mark.invariant("TS-17")
def test_a_stylizer_follows_the_look_where_it_sets_nothing_and_keeps_its_own_setting_where_it_sets_one(env, smtp):
    """Row 5: with a look file, a Table Stylizer set to nothing gives its table the look; one setting the header row's
    fill and the whole table's font keeps its own, and follows the look for the body's text colour. Both on TS-5's
    list."""
    write_look(env.home, LOOK)

    follows = styled(env, smtp, BASIC, {})
    keeps = styled(env, smtp, BASIC, {"header": {"fill": "#654321"}, "table": {"font": "Tahoma"}})

    for table, fill, font in ((follows, "#123456", "Georgia"), (keeps, "#654321", "Tahoma")):
        assert {c.style.get("background-color") for c in table.header} == {fill}, table.header
        assert {families(c.style["font-family"])[0] for c in table.header + sum(table.rows, [])} == {font}
        assert {c.style.get("color") for row_ in table.rows for c in row_} == {"#7f0000"}, table.rows


SAME_AS_A_STYLIZER = {  # scope: its fill, text colour, bold and padding (each unlike Taskloom's own look there)
    "table": {"fill": "#445566", "color": "#112233", "bold": False, "padding_top": 9, "padding_right": 12,
              "padding_bottom": 8, "padding_left": 14},
    "header": {"fill": "#654321", "color": "#fedcba", "bold": False, "padding_top": 11, "padding_right": 15,
               "padding_bottom": 10, "padding_left": 16},
    "body": {"fill": "#abcdef", "color": "#202020", "bold": True, "padding_top": 7, "padding_right": 13,
             "padding_bottom": 6, "padding_left": 17},
    "stripes": {"fill": "#e0e0e0"},
}


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("scope", list(SAME_AS_A_STYLIZER))
def test_the_look_at_a_scope_gives_the_same_email_as_a_stylizer_setting_the_same_at_that_scope(env, smtp, scope):
    """TS-17 (the look is whatever a Table Stylizer leaves unset): a fill, text colour, bold and padding in the look
    file at one scope (for the stripes their fill), with a Stylizer set to nothing, sends the same email, byte for
    byte, as Taskloom's own look with a Stylizer setting the same at the same scope; so the look's whole-table
    settings meet Taskloom's own header row as a Stylizer's do."""
    settings = {scope: SAME_AS_A_STYLIZER[scope]}
    write_look(env.home, settings)
    _, with_the_look = outputs(env, smtp, BASIC, {})
    (env.home / LOOK_FILE).unlink()
    _, with_a_stylizer = outputs(env, smtp, BASIC, settings)

    assert_on_the_fixed_list(with_the_look)
    assert with_the_look == with_a_stylizer, (
        f"{LOOK_FILE} {settings} and a Stylizer set to nothing give an email unlike a Stylizer set to {settings}:\n"
        + "\n".join(f"row {r}: {a!r}\n   not {b!r}" for r, (a, b) in enumerate(zip(email_cells(with_the_look)[0],
                                                                                  email_cells(with_a_stylizer)[0]))
                    if a != b)[:4000])


# --- a refused value typed into the look file ------------------------------------------------------------------------

REFUSED = {  # a value TS-6 refuses, typed into the file by hand: (scope, setting, value)
    "a-colour-that-is-not-rrggbb": ("header", "fill", SPOILED),
    "a-size-out-of-range": ("table", "size", 200),
    "a-font-not-allowed": ("body", "font", "system-ui"),
}


def flow_writing_a_table(env, kind: str):
    if kind == "send-email":
        return write_flow(env.root / "table.yaml", {"data": python_table(BASIC), "mail": mail("Report")},
                          ["data.table -> mail.body"])
    if kind == "html-template":
        return write_flow(env.root / "table.yaml", {
            "data": python_table(BASIC), "body": {"type": "reports.html_template",
                                                  "config": {"template": "<p>Stores</p>{{data}}"}},
            "mail": mail("Report")}, ["data.table -> body.data", "body.html -> mail.body"])
    return write_flow(env.root / "table.yaml", {"data": python_table(BASIC), STYLIZE: stylizer({}),
                                                "mail": mail("Report")},
                      ["data.table -> stylize.table", "stylize.html -> mail.body"])


def names_it(result, setting: str) -> bool:
    said_ = result.stdout + result.stderr
    return LOOK_FILE in said_ and setting in said_


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-6")
@pytest.mark.parametrize("kind", ["send-email", "html-template", "stylizer"])
@pytest.mark.parametrize("refused", list(REFUSED))
def test_a_refused_value_typed_into_the_look_file_fails_validate_and_the_run_naming_the_setting_and_the_file(
        env, smtp, refused, kind):
    """A value TS-6 refuses typed into the look file (beside a good one): `taskloom validate` and `taskloom run` of
    a flow writing a table (in Send Email, in an HTML Template, or through a Table Stylizer) fail, naming the setting
    and the file; no email is sent."""
    scope, setting, value = REFUSED[refused]
    write_look(env.home, {scope: {setting: value}, ("table" if scope == "body" else "body"): {"color": "#7f0000"}})
    path = flow_writing_a_table(env, kind)

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    assert checked.returncode != 0 and names_it(checked, setting), (checked.returncode, checked.stdout, checked.stderr)
    assert ran.returncode != 0 and names_it(ran, setting), (ran.returncode, ran.stdout, ran.stderr)
    assert smtp.messages == []


@pytest.mark.invariant("TS-17")
@pytest.mark.parametrize("refused", list(REFUSED))
def test_a_refused_value_in_the_look_file_leaves_send_email_and_html_template_without_a_table_working(
        env, smtp, refused):
    """A value TS-6 refuses in the look file fails only the runs that write a table: a Send Email whose message is
    only its text, and an HTML Template whose message holds a number but no table, pass `taskloom validate`, and
    `taskloom run` sends both emails, as without the file."""
    scope, setting, value = REFUSED[refused]
    write_look(env.home, {scope: {setting: value}})
    note = mail("Note")
    note["config"]["message"] = "The load finished."
    path = write_flow(env.root / "no-table.yaml", {
        "note": note,
        "count": {"type": "logic.python", "config": {"inputs": [], "outputs": ["stores"], "code": "stores = 42"}},
        "body": {"type": "reports.html_template", "config": {"template": "<p>Stores open today: {{count}}</p>"}},
        "templated": mail("Template")},
        ["count.stores -> body.data", "body.html -> templated.body"])

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert ran.returncode == 0, (ran.stdout, ran.stderr)
    got = {m["Subject"]: " ".join(document(html_of(m)).text.split()) for m in smtp.messages}
    assert sorted(got) == ["Note", "Template"], sorted(got)
    assert "The load finished." in got["Note"], got["Note"]
    assert "Stores open today: 42" in got["Template"], got["Template"]


def template_table(env, smtp, text: str) -> str:
    """The HTML of the email `taskloom run` sends with BASIC's table, named data, in an HTML Template holding `text`."""
    path = write_flow(env.root / "template.yaml", {
        "data": python_table(BASIC), "body": {"type": "reports.html_template", "config": {"template": text}},
        "mail": mail("Report")}, ["data.table -> body.data", "body.html -> mail.body"])
    sent = len(smtp.messages)
    result = env.taskloom("run", path)
    assert result.returncode == 0, result.stderr
    assert len(smtp.messages) == sent + 1
    return html_of(smtp.messages[-1])


def as_written(html: str, header_fill_: str | None = None) -> list:
    """Each element of the email's table (the table, its rows and cells): its tag, text, attributes and style, the
    header row's fill (its bgcolor and background-color) left out when `header_fill_` says it is that colour."""
    table = email_element(html)
    found = []
    for n, element in enumerate([table] + table.all("tr", "th", "td")):
        attrs = {k: v for k, v in element.attrs.items() if k != "style"}
        style = effective(element.attrs.get("style") or "")
        heading = element.tag == "th" or (element.tag == "tr" and bool(element.all("th")))
        if header_fill_ and heading:
            for fill in (attrs.pop("bgcolor", None), style.pop("background-color", None)):
                assert fill in (None, header_fill_), f"<{element.tag}> {element.text!r} is filled {fill}"
        found.append((element.tag, element.text, attrs, style))
    return found


@pytest.mark.invariant("TS-17")
def test_a_look_setting_only_the_header_fill_leaves_an_html_template_s_own_style_on_the_body_cells(env, smtp):
    """No surprises: the look changes only what it sets. An HTML Template whose own <style> sets the body cells'
    text colour, with a look that sets only the header row's fill: its email shows the look's header fill and the
    template's body colour, and every other style and attribute of the table as it was with no look file."""
    text = "<style>td {color: #7f0000}</style><p>Stores</p>{{data}}"
    before = template_table(env, smtp, text)
    assert [c["color"] for row_ in email_cells(before)[0][1:] for c in row_] == ["#7f0000"] * 8  # (as it was)
    write_look(env.home, {"header": {"fill": "#123456"}})

    after = template_table(env, smtp, text)

    cells, _ = email_cells(after)
    assert [c["color"] for row_ in cells[1:] for c in row_] == ["#7f0000"] * 8, [c for row_ in cells[1:] for c in row_]
    assert {c["fill"] for c in cells[0]} == {"#123456"}, cells[0]
    assert as_written(after, "#123456") == as_written(before, HEADER_BG)


@pytest.mark.invariant("TS-17")
def test_with_a_refused_value_in_the_look_file_run_notices_still_go_out_in_taskloom_s_own_look(env, smtp):
    """A refused value in the look file: Validate of a flow writing a table fails naming it, while the run notice of
    a flow that succeeds still goes out, its table in Taskloom's built-in look (none of the file's look, not even its
    good values)."""
    write_look(env.home, {"header": {"fill": SPOILED}, "body": {"color": "#7f0000"}})
    checked = env.taskloom("validate", flow_writing_a_table(env, "send-email"))
    assert checked.returncode != 0 and names_it(checked, "fill"), (checked.returncode, checked.stderr)
    path = notices(env)

    result = env.taskloom("run", path, "--notify")

    assert result.returncode == 0, result.stderr
    [notice] = smtp.messages
    assert notice["Subject"] == "[Taskloom] nightly succeeded"
    html = html_of(notice)
    cells, _ = email_cells(html)
    assert {(c["fill"], c["color"]) for c in cells[0]} == {(HEADER_BG, "#ffffff")}, cells[0]
    assert "#7f0000" not in html and "<script>" not in html


# --- the editor's theme ----------------------------------------------------------------------------------------------

@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-8")
def test_the_table_look_windows_sample_is_the_same_in_the_light_and_the_dark_theme(win, look_as_found):
    """With a look file, the window's sample in the Light theme and then in the Dark one: the same HTML."""
    write_look(win.home.root, LOOK)
    shown = []

    def do(window):
        showing(window)
        wait_for(lambda: header_fill(window) == "#123456", QUICK,
                 lambda: f"the sample's header row is filled {header_fill(window)}: not the look file's")
        shown.append(look_sample(window).toHtml())
        finish(window, "Cancel")

    for name in ("Light", "Dark"):
        theme(win, name)
        in_look_window(win, do, "Cancel")

    assert len(shown) == 2 and shown[0] == shown[1]


@pytest.mark.invariant("TS-17")
@pytest.mark.invariant("TS-8")
def test_the_email_with_the_look_is_the_same_whether_the_editor_shows_the_dark_or_the_light_theme(env, smtp, win, qtbot):
    """With a look file, the flow run from the editor in the Dark theme, then in the Light one: the emails' HTML is
    the same, byte for byte, and shows the look."""
    from taskloom.editor import theme as themes
    from tests.test_lines import wait_runs
    from tests.test_paths_editor_editing import clean

    write_look(env.home, LOOK)
    path = write_flow(env.root / "themes.yaml", {
        "manual": {"type": "trigger.manual"}, "data": python_table(BASIC), "mail": mail("Report")},
        ["manual.start -> data.after", "data.table -> mail.body"])
    app = QApplication.instance()
    style, palette, tips = app.style().name(), QApplication.palette(), QToolTip.palette()
    try:
        tab = win.open_flow(path)
        settle()
        for n, name in enumerate(("Dark", "Light"), 1):
            themes.apply(name)
            win.run_flow(tab)
            wait_runs(qtbot, tab, n)
            assert tab.runs[-1].status == "success", win.log.text.toPlainText()[-3000:]
        clean(win)
    finally:
        if app.style().name() != style:
            QApplication.setStyle(style)
        QApplication.setPalette(palette)
        QToolTip.setPalette(tips)
        settle()

    dark, light = (html_of(m).encode("utf-8") for m in smtp.messages)
    assert dark == light
    assert not shows_the_look(dark.decode("utf-8")), "\n".join(shows_the_look(dark.decode("utf-8")))
