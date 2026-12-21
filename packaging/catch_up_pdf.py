"""Make one PDF of what was new in releases whose proof PDF did not say so, from those PDFs themselves:

    python packaging/catch_up_pdf.py <out.pdf> --release <version> <its proof PDF> <base tag> [--release ...]
                                     [--repo FOLDER]

e.g. --release 0.47.1 Taskloom-proof-v0.47.1.pdf v0.46.1, the base tag being the last version released before it.

A change is new in a release as in its proof (proof_pdf.py): its scenario in tests/proofs is there at the tag
v<version> and was not at the base tag, both read with the git program in --repo (by default the repository this
script is in). The first pages name each release, in the order given, and under it each new change, a link to its
pages; then come those pages, copied from the release's PDF as they are there (pypdf), so their text can be searched.
A release's PDF is only read, and no test runs. When a PDF cannot be read, a tag is not there or a new change has no
page in its PDF, no PDF is made.
"""

import argparse
import ast
import functools
import itertools
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from proof_pdf import ACCENT, DPI, FONTS, IDEA_BAR, INK, MUTED, RULE, esc, label, new_pdf, scenarios, whole
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import ArrayObject, NameObject, NullObject, NumberObject, TextStringObject
from PySide6.QtCore import QSizeF
from PySide6.QtGui import QFont, QGuiApplication, QPageLayout, QTextDocument

TITLE = "What was new"
OPENING = (f"{label('Taskloom', ACCENT)}<p style=\"font-size: 34pt; font-weight: 600; margin-bottom: 8px\">{TITLE}</p>"
           f"<p style=\"font-size: 13pt; color: {MUTED}; line-height: 140%\">The proof of each of these releases said "
           "that nothing was new in it: it was compared with a version that was never released. Here is each change "
           "that was new, with its pages as they are in that release's proof, page numbers included.</p>")
RELEASE = ("<table width=\"100%\" cellspacing=\"0\" cellpadding=\"0\" style=\"margin-top: 30px\"><tr>"
           f"<td style=\"padding-bottom: 8px\">{{name}}<p style=\"color: {MUTED}\">Compared with {{base}}; the pages "
           "are from {pdf}.</p></td></tr>")
# The page right after the title: with an empty strip between them, a PDF viewer (Chrome's, QtPdf) can take a page of a
# few lines for one written downwards, and then finds no word on it.
CHANGE = (f"<tr><td style=\"padding: 12px 0; border-top: 1px solid {RULE}\"><a href=\"#{{link}}\" "
          f"style=\"font-size: 13pt; font-weight: 600; color: {IDEA_BAR}\">{{title}}</a>"
          f"<span style=\"color: {MUTED}\"> &nbsp;page {{page}}</span></td></tr>")


def new_titles(repo: Path, version: str, base: str) -> list:
    """The titles of the changes new in the version, each as its scenario gives it: proof("<title>", ...)."""
    there = {}
    for tag in (base, f"v{version}"):
        try:
            there[tag] = scenarios(repo, tag)
        except subprocess.CalledProcessError:
            sys.exit(f"Release {version}: {repo} has no tag {tag}. Get the tags with: git fetch --tags")
    titles = []
    for scenario, module in there[f"v{version}"].items():
        if scenario not in there[base]:
            function = next(f for f in ast.parse(module).body
                            if isinstance(f, ast.FunctionDef) and f.name == scenario.partition(".")[2])
            titles.append(next(call.args[0].value for call in ast.walk(function)
                               if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "proof"))
    return titles


def squashed(text: str) -> str:
    """Without its spaces, and with the letters a font joins in one character (the fl of flow) apart: a PDF's text
    differs in both."""
    return "".join(unicodedata.normalize("NFKC", text).split())


def new_pages(version: str, pdf: Path, titles: list) -> tuple[PdfReader, list]:
    """The release's PDF, and (title, the indexes of its pages) of each of these changes, in the PDF's order: from
    where the link of its number goes, the pages with its footer (proof_pdf.py's change_pages())."""
    again = (f"Download it again, e.g. with: gh release download v{version} --pattern Taskloom-proof-v{version}.pdf "
             "--clobber")
    try:
        reader = PdfReader(pdf, strict=True)
        starts = {name.removeprefix("change-"): reader.get_destination_page_number(place)
                  for name, place in reader.named_destinations.items() if name.startswith("change-")}
    except (OSError, PyPdfError) as e:
        sys.exit(f"Release {version}: {pdf} is not a whole PDF ({e}). {again}")
    text = functools.cache(lambda i: squashed(reader.pages[i].extract_text()))
    found = {}
    for number, start in starts.items():
        for title in titles:
            footer = squashed(f"Change {number}: {title} · on ")
            if pages := list(itertools.takewhile(lambda i: footer in text(i), range(start, len(reader.pages)))):
                found[title] = pages
    if missing := [title for title in titles if title not in found]:
        sys.exit(f"Release {version}: {pdf} has no page of a change that was new in it: {'; '.join(missing)}. Is "
                 f"it that version's proof? {again}")
    return reader, sorted(found.items(), key=lambda change: change[1])


def first_pages(out: Path, releases: list, before: int) -> int:
    """The pages that name what was new in each release, with the page of each change when `before` pages come before
    the first one; gives how many they are. A change's link goes to page-<number>; release-<n> is where the nth
    release is named."""
    text, page = OPENING, before + 1
    for n, (version, pdf, base, _, changes) in enumerate(releases):
        name = label(f"New in {version}", anchor=f"release-{n}")
        text += RELEASE.format(name=name, base=esc(base), pdf=esc(pdf.name))
        for title, pages in changes:
            text += CHANGE.format(link=f"page-{page}", title=esc(title), page=page)
            page += len(pages)
        text += "</table>"
    writer = new_pdf(out, TITLE)
    paper = writer.pageLayout().paintRect(QPageLayout.Inch)
    font = QFont()
    font.setFamilies(FONTS)
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDefaultStyleSheet(f"body {{ color: {INK} }} p {{ margin-top: 0; margin-bottom: 4px }}")
    doc.setPageSize(QSizeF(paper.width() * DPI, paper.height() * DPI))
    doc.setHtml(f"<html><body>{text}</body></html>")
    whole(doc)
    doc.print_(writer)
    return doc.pageCount()


def aim(page, to):
    """Each link on the page to a place in its PDF goes where `to` says, given the name of that place."""
    for link in page["/Annots"]:  # (Qt writes it on every page, also when it has no link)
        if "/Dest" in link.get_object():
            link.get_object()[NameObject("/Dest")] = to(link.get_object()["/Dest"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--release", nargs=3, action="append", required=True, metavar=("VERSION", "PDF", "BASE_TAG"),
                        help="a release, its proof PDF and the tag of the last version released before it; repeatable")
    parser.add_argument("--repo", type=Path, default=Path(__file__).parent,
                        help="the Git checkout with those tags (default: the one this script is in)")
    args = parser.parse_args()
    sys.stderr.reconfigure(encoding="utf-8")  # a title in an error can have any character
    releases = [(version, Path(pdf), base, *new_pages(version, Path(pdf), new_titles(args.repo, version, base)))
                for version, pdf, base in args.release]
    QGuiApplication.instance() or QGuiApplication([sys.argv[0]])
    with tempfile.TemporaryDirectory() as folder:
        first = Path(folder) / "first.pdf"
        count = first_pages(first, releases, first_pages(first, releases, 0))
        whole_pdf = PdfWriter(clone_from=first)
    for n, (_, _, _, reader, changes) in enumerate(releases):
        for _, pages in changes:
            for i in pages:  # its go-back link ("Back to the list") goes to its release's place in the first pages
                aim(whole_pdf.add_page(reader.pages[i]), lambda _: TextStringObject(f"release-{n}"))

    def start(name: str) -> ArrayObject:
        """The top of page-<number>."""
        page = whole_pdf.pages[int(name.removeprefix("page-")) - 1]
        return ArrayObject([page.indirect_reference, NameObject("/XYZ"), NullObject(),
                            NumberObject(int(page.mediabox.top)), NullObject()])

    for page in whole_pdf.pages[:count]:
        aim(page, start)
    whole_pdf.write(args.out)
    print(args.out)


if __name__ == "__main__":
    main()
