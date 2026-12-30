"""HTML shown as a page: in Data preview, and in the Table Stylizer's sample. Showing one never reaches the internet, a
file or a network share, and never runs a script (docs/promises/run-values.yaml, HP-2)."""

import re

from PySide6.QtCore import QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (QColor, QPalette, QPen, QPyTextObject, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextFormat, QTextOption)
from PySide6.QtWidgets import QTextBrowser, QTextEdit

from ..report import BASE_CSS, BASE_STYLE, INK, email_document
from .zoom import mark

# The tags a page, or a piece of one, begins with. Not those that XML files begin with too, e.g. <data>, <map>, <menu>.
TAGS = ("html head title style script body header footer main nav section article aside h1 h2 h3 h4 h5 h6 p div center "
        "blockquote pre ul ol li dl dt dd figure table caption colgroup thead tbody tfoot tr th td form fieldset label "
        "button address a abbr b big cite code del em font i ins kbd mark q s samp small span strike strong sub sup tt "
        "u var").split()
NEVER_CLOSED = "base br col embed hr img input link meta wbr".split()
BEGINS = re.compile(rf"\s*(?>(?:<!--.*?-->\s*)*)<(?:!doctype\s+html\b|(?:{'|'.join(NEVER_CLOSED)})(?=[\s/>])|"
                    rf"({'|'.join(TAGS)})(?=[\s/>]))", re.IGNORECASE | re.DOTALL)
# What a page is drawn from, to tell how long that takes: each comment or tag and the words after it. A cell takes as
# long as 15 letters, another tag (a line, a picture) as 8, the table around the cells nothing more: measured.
PART = re.compile(r"(?:<!--.*?(?:-->|\Z)|<(/?)(table|tbody|tr|td|th)?\b[^<>]*>)([^<]*)", re.IGNORECASE | re.DOTALL)
TAKES = {"table": 0, "tbody": 0, "tr": 0, "td": 15, "th": 15}
SLOW = 800_000  # letters: about a second
BOX = QSizeF(240, 72)  # a picture's grey box where the page does not say how wide or how high it is


def is_page(text: str) -> bool:
    """The text is HTML: it begins, after white space and comments, with a doctype, with an HTML tag that is also
    closed, or with one that HTML never closes. (So a < b, <none> and "<p> is a tag" are not.)"""
    begins = BEGINS.match(text)
    return begins is not None and (begins[1] is None or re.compile(rf"</{begins[1]}\s*>", re.IGNORECASE).search(
        text, begins.end()) is not None)


def is_slow(page: str) -> bool:
    """Drawing the page takes over about a second, in which the window does not answer. Qt lays out what is in a table
    twice, so what is in a table inside it four times, and so on: it is the tables around a cell that make it slow."""
    around = total = 0
    for closes, tag, words in PART.findall(page):
        tag = tag.lower()
        if tag == "table":
            around = max(around + (-1 if closes else 1), 0)
        total += (len(" ".join(words.split())) + (0 if closes else TAKES.get(tag, 8))) << around
        if total > SLOW:
            return True
    return False


def _as_qt_reads(page: str) -> str:
    """The page written so that Qt draws what browsers and email programs do: a cell kept on one line says so in its
    style (Qt passes over nowrap); and where the line around the table is the table's own (cells apart), a side of a
    cell with no line has one that does not show, else Qt draws the table's line around that cell too."""
    page = re.sub(r'(<t[dh] style=")([^>]*?) nowrap="nowrap"', r"\1white-space:nowrap;\2", page)
    if not re.search(r"<table [^>]*border-spacing:[^>]*;border:", page):
        return page
    return re.sub(r"<t[dh] style=[^>]*", lambda tag: re.sub(r"(border-\w+):\s*none", r"\1:1px solid transparent",
                                                           tag[0]), page)


class _Document(QTextDocument):
    """A page's text. It loads nothing. Never None here: for that Qt opens the file of that name itself, also on a
    network share."""

    def loadResource(self, kind, name):
        return ""


class _Pictures(QPyTextObject):
    """A grey box in the place of each picture, as big as the page says the picture is. (Qt's own drawing of pictures
    opens the file of that name itself where the document gives it none.)"""

    def intrinsicSize(self, document, position, form):
        picture = form.toImageFormat()  # (0: not said; below 0: a part of the page's width)
        return QSizeF(picture.width() if picture.width() > 0 else BOX.width(),
                      picture.height() if picture.height() > 0 else BOX.height())

    def drawObject(self, painter, rect, document, position, form):
        at, words = QUrl(form.toImageFormat().name()), "Picture, not opened"
        if at.scheme().lower() in ("http", "https"):
            words = f"Picture from the internet, not fetched\n{at.host()}"
        elif at.scheme().lower() == "cid":
            words = "Chart or picture\nThe email shows it here"
        painter.save()
        painter.setPen(QPen(QColor("#b4bac2"), 1))
        painter.setBrush(QColor("#e3e6ea"))
        painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.setPen(QColor("#5a616b"))
        flags = Qt.AlignCenter | Qt.TextWordWrap
        if rect.contains(painter.boundingRect(QRectF(rect), flags, words)):
            painter.drawText(rect, flags, words)
        painter.restore()


class Page(QTextBrowser):
    """HTML as Qt draws it: on white in either theme, words not cut, as in a browser. Its links are not opened."""

    def __init__(self):
        super().__init__()
        self.setDocument(_Document(self))
        self._pictures = _Pictures(self)
        self.document().documentLayout().registerHandler(QTextFormat.ImageObject, self._pictures)
        self.document().setDefaultStyleSheet("a:link { color: #0b57d0; }")  # (else the theme's, too light in the dark)
        self.document().setUndoRedoEnabled(False)  # (nothing here is edited; _zoom_sized would be kept as a step)
        self.setOpenLinks(False)
        self.setWordWrapMode(QTextOption.WordWrap)
        palette = self.palette()
        palette.setColor(QPalette.Base, QColor("#ffffff"))
        palette.setColor(QPalette.Text, QColor(INK))
        self.setPalette(palette)

    def show_page(self, page: str):
        self.setHtml(_as_qt_reads(page))


def _as_an_email(page: str) -> str:
    """The page with the look that an email of it has (email_document), its own rules over it. A piece of a page is not
    put in the email's table here: Qt would give an empty line before it, in what you copy too."""
    page = re.sub(r"<link\b[^>]*>", "", page, flags=re.IGNORECASE)  # (after one, Qt shows nothing more of a body)
    page = page.encode("utf-8", "replace").decode()  # (half a character, which css_inline refuses)
    if "<html" not in page.lower():
        page = f'<html><head><style>{BASE_CSS}</style></head><body style="{BASE_STYLE}">{page}</body></html>'
    return email_document(page)


class PreviewPage(Page):
    """Data preview's: as wide as the panel. Zoom makes all its words bigger, also those whose size the page gives."""

    def __init__(self):
        super().__init__()
        self.document().setDocumentMargin(20)  # (what the Table Stylizer's sample has around the table)
        mark(self, "preview_page")
        self.shown = ""
        self._normal = self.font().pointSizeF()
        self._sized: list[tuple[int, int, int]] = []  # the page's words of a size of its own: where, how many, px

    def show_page(self, page: str):
        """`page`, unless it is on screen already (drawing a large one takes seconds, and goes to its top); "": none."""
        if page == self.shown:
            return
        self.shown = page
        super().show_page(_as_an_email(page))
        self._sized = []
        block = self.document().begin()
        while block.isValid():
            pieces = block.begin()
            while not pieces.atEnd():
                piece = pieces.fragment()
                if size := piece.charFormat().property(QTextFormat.FontPixelSize):
                    self._sized.append((piece.position(), piece.length(), size))
                pieces += 1
            block = block.next()
        if self.font().pointSizeF() != self._normal:
            self._zoom_sized()

    def setFont(self, font):  # (Zoom's)
        super().setFont(font)
        self._zoom_sized()

    def _zoom_sized(self):
        cursor, times = QTextCursor(self.document()), self.font().pointSizeF() / self._normal
        cursor.beginEditBlock()
        for at, length, size in self._sized:
            cursor.setPosition(at)
            cursor.setPosition(at + length, QTextCursor.KeepAnchor)
            form = QTextCharFormat()
            form.setProperty(QTextFormat.FontPixelSize, round(size * times))
            cursor.mergeCharFormat(form)
        cursor.endEditBlock()

    def createMimeDataFromSelection(self):
        # Its words only. Not Qt's object of the selection: as soon as that is read, Qt also writes it as an ODF
        # document, for which it opens each picture's file. The object must come from Qt, as in _TextBox.
        mime = QTextEdit.createMimeDataFromSelection(QTextEdit())
        mime.setText(self.textCursor().selection().toPlainText().replace("\ufffc", ""))
        return mime
