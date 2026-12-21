"""packaging/catch_up_pdf.py makes one PDF of what was new in releases whose own proof PDF said "Nothing new since"
the tag before, whose run had failed:

    python packaging/catch_up_pdf.py <out.pdf> --release <version> <its released PDF> <base tag> [--release ...]
                                     [--repo FOLDER]

A change is new in <version> when its scenario (a test function of tests/proofs) is there at the tag v<version> and
not at <base tag>, read from Git in --repo (by default the repository the script is in); its title is the one its
proof() call has at v<version>. The PDF opens with a page that names each release, in the order given, and under it
each new change with "page N", where it is in this PDF; then come those changes' pages, copied from the released PDFs.
What cannot be told or shown stops it, with nothing written: no PDF with a gap.

The released PDFs are made here by packaging/proof_pdf.py from proof records, as the real ones were; the repository is
made with the real git program (Git config of the test's own). Everything is read back with QtPdf."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest
from pypdf import PdfReader

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QModelIndex, QSize  # noqa: E402
from PySide6.QtPdf import QPdfDocument, QPdfLinkModel, QPdfSearchModel  # noqa: E402

from taskloom import __version__  # noqa: E402
from tests.test_proof_pdf_links import NEAR, PROOF_PDF, Change, git, needs_git, own_git, squashed  # noqa: E402
from tests.test_proof_pdf_new import loose  # noqa: E402

CATCH_UP = PROOF_PDF.with_name("catch_up_pdf.py")
pytestmark = [pytest.mark.invariant("PF-2"), needs_git]


class Release(NamedTuple):
    version: str
    base: str  # the last released version before it
    failed: str  # the tag between them, whose run failed: its own PDF compared with this one
    new: list  # the titles of the changes that came with the failed tag


# The five releases, each with made-up changes, their titles written as real ones are.
RELEASES = [
    Release("0.29.1", "v0.28.0", "v0.29.0", ["Runs keep their logs"]),
    Release("0.40.1", "v0.39.1", "v0.40.0", ["The colours of your example, in the sample and the email (.eml and .msg)",
                                            "Changes are found and put in while you work"]),
    Release("0.42.1", "v0.41.0", "v0.42.0", ["Passwords as cards, named in a flow, shown only as ***"]),
    Release("0.46.1", "v0.45.0", "v0.46.0", ["Tables: totals under the table, in the sample and in the email, worked "
                                            "out from the numbers shown"]),
    Release("0.47.1", "v0.46.1", "v0.47.0", ["Tables: the look of every table",
                                            "Tables: the look sent to servers…, and each server's state"]),
]
OLD = "Runs keep their logs for a month"  # older than them all; it begins as the title of a new one
TITLES = [OLD, *(title for release in RELEASES for title in release.new)]


def scenario(title: str) -> str:
    """The proof of the change with this title: module.function."""
    number = TITLES.index(title)
    return f"test_proof_{'a' if number % 2 else 'b'}.test_change_{number}"


def proof_modules(titles: list) -> dict:
    """The proof modules with these changes, {path: text}; proof() is called on one line or on two, and a change shown
    on Linux is marked so over its function."""
    modules = {}
    for title in titles:
        module, function = scenario(title).split(".")
        between = "\n              " if len(title) > 60 else " "
        marked = '@pytest.mark.linux_proof("It needs a Linux server.")\n' if "server" in title else ""
        modules[module] = modules.get(module, '"""Proofs."""\n\nimport pytest\n\nASKED = "Can it do this?"\n') + (
            f'\n\n{marked}def {function}(proof, win, qtbot):\n    p = proof("{title}",{between}ASKED)\n'
            '    p.idea("It is shown in the editor.")\n')
    return {f"tests/proofs/{module}.py": text for module, text in modules.items()}


class Made(NamedTuple):
    """What a maintainer has: the repository with its tags and the released PDFs, {version: path}. And the titles of
    each one's changes in order, {version: titles}, and the environment for Git."""
    repo: Path
    pdfs: dict
    titles: dict
    env: dict


def released_pdf(folder: Path, env: dict, version: str, titles: list) -> Path:
    """The proof PDF of `version` with these changes, in this order (the second one has screenshots)."""
    proofs = folder / f"proofs-{version}"
    for number, title in enumerate(titles, 1):
        change = Change(number)
        change.title, change.scenario = title, scenario(title)
        change.write(proofs)
        record = proofs / change.scenario / "proof.json"
        record.write_text(record.read_text(encoding="utf-8").replace(__version__, version), encoding="utf-8")
    (proofs / "session.json").write_text('{"exitstatus": 0, "system": "Windows"}', encoding="utf-8")
    out = folder / f"Taskloom-proof-v{version}.pdf"
    done = subprocess.run([sys.executable, str(PROOF_PDF), str(proofs), str(out), "--repo", str(folder)], cwd=folder,
                          capture_output=True, encoding="utf-8", errors="replace", timeout=300, env=env)
    assert done.returncode == 0, f"proof_pdf.py failed:\n{done.stdout}\n{done.stderr}"
    return out


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> Made:
    """The repository (each base, the tag that failed with its new changes, the release that only repaired it) and
    each release's PDF: every change so far, the newest first, so each has other numbers and pages in each PDF."""
    folder = tmp_path_factory.mktemp("releases")
    env, repo, pdfs, titles, orders = own_git(folder), folder / "repo", {}, [OLD], {}
    (repo / "tests" / "proofs").mkdir(parents=True)
    git(repo, env, "init", "-q")

    def tag(name: str):
        for path, text in proof_modules(titles).items():
            (repo / path).write_text(text, encoding="utf-8", newline="")
        (repo / "version.txt").write_text(f"{name}\n", encoding="utf-8")
        git(repo, env, "add", "-A")
        git(repo, env, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-q", "-m", name)
        git(repo, env, "tag", name)

    for release in RELEASES:
        if release.base != "v0.46.1":  # (tagged already, as the release before)
            tag(release.base)
        titles += release.new
        tag(release.failed)
        tag(f"v{release.version}")
        orders[release.version] = titles[::-1]
        pdfs[release.version] = released_pdf(folder, env, release.version, titles[::-1])
    return Made(repo, pdfs, orders, env)


def run(made: Made, folder: Path, *args, script: Path = CATCH_UP, **env) -> subprocess.CompletedProcess:
    """The script, run as a maintainer runs it, from this folder; `env`: more of its environment."""
    return subprocess.run([sys.executable, str(script), *map(str, args)], cwd=folder, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=300, env={**made.env, **env})


def catch_up(made: Made, out: Path, *releases: tuple, **env) -> subprocess.CompletedProcess:
    """The script, run for these releases: (version, its PDF, base tag) each."""
    asked = [part for release in releases for part in ("--release", *release)]
    return run(made, out.parent, out, *asked, "--repo", made.repo, **env)


class Page(NamedTuple):
    text: str  # in lower case, its spaces and line breaks as one space
    picture: object  # as it is drawn


def read(path: Path) -> list:
    doc = QPdfDocument()
    assert doc.load(str(path)) == QPdfDocument.Error.None_, f"cannot read {path}"
    pages = [Page(" ".join(doc.getAllText(page).text().lower().split()), doc.render(page, QSize(877, 620)))
             for page in range(doc.pageCount())]
    doc.close()
    return pages


def pages_of(made: Made, version: str) -> dict:
    """{title: its pages} of each change in the released PDF of `version`: from the page its cover says it is on to
    the next change's."""
    pages, starts = read(made.pdfs[version]), r"\bpage (\d+)\b"
    cover = pages[:int(re.search(starts, pages[0].text)[1]) - 1]
    first = [int(page) - 1 for page in re.findall(starts, " ".join(page.text for page in cover))]
    assert len(first) == len(made.titles[version]), f"the cover of {version} says {first}"
    return {title: pages[start:end] for title, start, end in zip(made.titles[version], first, [*first[1:], None])}


@pytest.fixture(scope="module")
def caught_up(made, qapp, tmp_path_factory):
    """The catch-up PDF of the five releases: how the script ended, and where its PDF is."""
    out = tmp_path_factory.mktemp("catch-up") / "catch-up.pdf"
    return catch_up(made, out, *((r.version, made.pdfs[r.version], r.base) for r in RELEASES)), out


def opened(caught_up) -> list:
    done, out = caught_up
    assert done.returncode == 0, f"no catch-up PDF was made:\n{done.stdout}\n{done.stderr}"
    return read(out)


def rows(made: Made, pages: list) -> list:
    """Each new change, as (release, title, its pages in the released PDF, the page the first page says it is on)."""
    released = {r.version: pages_of(made, r.version) for r in RELEASES}
    copied = {title: released[r.version][title] for r in RELEASES for title in r.new}
    first = " ".join(page.text for page in pages[:len(pages) - sum(map(len, copied.values()))])
    found, end = [], 0
    for release in RELEASES:
        places = {title: re.search(rf"{loose(title)}.{{0,80}}?{loose('page')}\s*(\d+)\b", first[end:])
                  for title in release.new}
        assert all(places.values()), f"{release.version}: not each of {release.new} with its page: {first[end:]}"
        start = min(place.start() for place in places.values())
        assert re.search(loose(release.version), first[end:end + start]), \
            f"no {release.version} over {release.new}: {first}"
        end += max(place.end() for place in places.values())
        found += [(release, title, copied[title], int(place[1])) for title, place in places.items()]
    return found


def test_it_says_where_the_pdf_is_and_leaves_no_other_file(caught_up):
    """Once done, the script says where the PDF it made is, as proof_pdf.py does, and that PDF is the one new file in
    the folder it was run from."""
    done, out = caught_up
    assert done.returncode == 0 and done.stdout.strip() == str(out), f"{done.stdout}\n{done.stderr}"
    assert list(out.parent.iterdir()) == [out]


def first_words(made: Made, pages: list) -> str:
    """What the first pages say, squashed, up to the pages of the changes."""
    copied = sum(len(pages_of(made, r.version)[title]) for r in RELEASES for title in r.new)
    return squashed(" ".join(page.text for page in pages[:len(pages) - copied]))


def test_its_first_pages_say_what_each_release_was_compared_with_and_where_its_pages_are_from(made, caught_up):
    """Under the opening words, each release has "New in <version>", the version it was compared with, the name of the
    PDF its pages are from, and its new changes with their pages, in the order that PDF has them. Nothing else is
    there."""
    pages = opened(caught_up)
    page = {title: number for _, title, _, number in rows(made, pages)}
    listed = "".join(
        squashed(f"New in {r.version} Compared with {r.base}; the pages are from {made.pdfs[r.version].name}. " +
                 " ".join(f"{title} page {page[title]}" for title in made.titles[r.version] if title in r.new))
        for r in RELEASES)
    said = first_words(made, pages)
    assert said.endswith(listed), f"the first pages do not say:\n{listed}\nthey say:\n{said}"


def test_it_opens_as_the_proofs_do(made, caught_up):
    """In a PDF viewer it has a title of its own, for the window or the tab, and its first page is written in the same
    ink as the first page of a proof."""
    opened(caught_up)
    darkest = []
    for path in (caught_up[1], made.pdfs["0.47.1"]):
        doc = QPdfDocument()
        assert doc.load(str(path)) == QPdfDocument.Error.None_
        if path == caught_up[1]:
            assert doc.metaData(QPdfDocument.MetaDataField.Title) == "Taskloom: What was new"
        picture = doc.render(0, QSize(1754, 1240))
        darkest.append(min((picture.pixelColor(x, y).lightness(), picture.pixelColor(x, y).name())
                           for y in range(0, picture.height() // 3) for x in range(0, picture.width() // 2, 2)
                           if picture.pixelColor(x, y).alpha() == 255))
        doc.close()
    assert darkest[0] == darkest[1], f"the catch-up PDF's ink, then the proof's: {darkest}"


def find(doc: QPdfDocument, pages: range, words: str) -> tuple:
    """Where these words first are on these pages: the page, and the box of their first letter."""
    for page in pages:
        if found := re.search(rf"(?i){loose(words)}", doc.getAllText(page).text()):
            return page, doc.getSelectionAtIndex(page, found.start(), 1).boundingRectangle()
    raise AssertionError(f"{words!r} is not on the first pages")


def links_on(doc: QPdfDocument, page: int, at=None) -> set:
    """Where the links on the page go, those over the point `at` when it is given: (page index, y on it) each. A link's
    arrow and its words are two links to one place."""
    model = QPdfLinkModel()
    model.setDocument(doc)
    model.setPage(page)
    links = [model.data(model.index(row, 0), QPdfLinkModel.Role.Link.value)
             for row in range(model.rowCount(QModelIndex()))]
    return {(link.page(), link.location().y()) for link in links
            if at is None or any(rect.contains(at) for rect in link.rectangles())}


def test_each_title_is_a_link_to_its_pages_and_each_page_has_one_back_to_its_release(made, caught_up):
    """On the first pages, a click on a new change's title goes to the top of the page where that change starts. On
    each of the change's pages, "Back to the list" goes to its own release on the first pages, not to where that link
    went in the release's PDF. The first pages' links name the place as the PDF format does: with a name it does not
    have, QtPdf still goes there, but Preview on a Mac does not."""
    places = rows(made, opened(caught_up))
    doc = QPdfDocument()
    assert doc.load(str(caught_up[1])) == QPdfDocument.Error.None_
    first = range(min(page for *_, page in places) - 1)
    for release, title, source, start in places:
        on, box = find(doc, first, title)
        goes = links_on(doc, on, box.center())
        assert goes == {(start - 1, 0)}, f"{title!r} is a link to {goes} (page index, y), not to page {start}, its top"
        listed, name = find(doc, first, f"New in {release.version}")
        for page in range(start, start + len(source)):
            back = links_on(doc, page - 1)
            assert back and all(to == listed and name.top() - NEAR <= y <= name.bottom() for to, y in back), \
                f"page {page} ({title!r}) has links back to {back} (page index, y); New in {release.version} is on " \
                f"{listed}, at y {name.top():.0f}"
    doc.close()
    pages = PdfReader(caught_up[1], strict=True).pages[:len(first)]
    assert {link.get_object()["/Dest"][1] for page in pages for link in page["/Annots"]} == {"/XYZ"}


def test_its_first_page_names_what_was_new_in_each_release_and_the_page_it_is_on(made, caught_up):
    """The five releases whose proof said nothing was new, each with the last released version before it: the PDF
    opens with each release, in the order given, and under it each change that was new in it, with the page of this
    PDF where the change starts. A change that was there before is not in it, not on the first page and not after."""
    pages = opened(caught_up)
    for release, title, source, page in rows(made, pages):
        assert 1 <= page <= len(pages) and pages[page - 1].text == source[0].text, \
            f"page {page} is not where {title!r} ({release.version}) starts"
    assert not [page.text for page in pages if OLD.lower() in page.text], f"{OLD!r} was not new in any of them"


def test_each_page_of_a_new_change_is_copied_whole_and_found_by_searching(made, caught_up):
    """Each new change's pages in its release's PDF, all of them and in their order, are in the catch-up PDF as they
    were: the same text, the same picture when drawn (its screenshots too); and searching the PDF for a change's
    title finds it on each of its pages, as a reader's search box does. No other page is in it."""
    pages = opened(caught_up)
    searched = QPdfDocument()
    assert searched.load(str(caught_up[1])) == QPdfDocument.Error.None_
    search, taken = QPdfSearchModel(), []
    search.setDocument(searched)
    for release, title, source, page in rows(made, pages):
        copied = range(page - 1, page - 1 + len(source))
        taken += copied
        assert [pages[i].text for i in copied] == [page.text for page in source], f"{title!r} ({release.version})"
        other = [i + 1 for i, page in zip(copied, source) if pages[i].picture != page.picture]
        assert not other, f"pages {other} of {title!r} ({release.version}) do not look as in the released PDF"
        search.setSearchString(title)
        missed = [i + 1 for i in copied if not search.resultsOnPage(i)]
        assert not missed, f"searching for {title!r} does not find it on pages {missed}"
    searched.close()
    assert sorted(taken) == list(range(len(pages) - len(taken), len(pages))), "a page that belongs to no new change"


def stopped(done: subprocess.CompletedProcess, out: Path) -> str:
    """What it said when it stopped, in plain words, having written no PDF."""
    said = done.stdout + done.stderr
    assert done.returncode != 0, f"it did not stop: {said}"
    assert not out.exists(), f"it left a PDF with a gap: {said}"
    assert "Traceback" not in said, said
    return said


@pytest.mark.parametrize("what", ["is not there", "was downloaded only in part", "lost a part in its middle",
                                  "is another file"])
def test_a_released_pdf_that_cannot_be_read_stops_it_and_says_which(made, tmp_path, what):
    """The file given for one of the releases is not there, is the first half of its PDF, lacks a part in its middle
    (a viewer still opens it, with fewer pages), or is no PDF: the script makes nothing, and says which release and
    which file, and the command that downloads it again, whole."""
    file, out = tmp_path / "its-proof.pdf", tmp_path / "catch-up.pdf"
    whole = made.pdfs["0.42.1"].read_bytes()
    if what == "was downloaded only in part":
        file.write_bytes(whole[:len(whole) // 2])
    elif what == "lost a part in its middle":
        file.write_bytes(whole[:len(whole) // 3] + whole[len(whole) // 2:])
    elif what == "is another file":
        file.write_text("<!DOCTYPE html><title>Not found</title>", encoding="utf-8")
    said = stopped(catch_up(made, out, ("0.40.1", made.pdfs["0.40.1"], "v0.39.1"), ("0.42.1", file, "v0.41.0")), out)
    assert "0.42.1" in said and file.name in said, f"it does not say which one: {said}"
    assert "download" in said.lower(), f"it does not say what to do: {said}"
    command = "gh release download v0.42.1 --pattern Taskloom-proof-v0.42.1.pdf --clobber"
    assert " ".join(said.split()).endswith(f" {command}"), f"it does not end with {command!r}: {said}"


def test_a_new_change_whose_pages_are_not_in_the_pdf_stops_it_and_says_which(made, tmp_path):
    """The PDF given for 0.47.1 has only one of the three changes new since 0.45.0 (the others' proofs were not in
    that run, or the file is another build's): the script makes nothing, and names the release, each missing change by
    its title, also with a character that the terminal's own encoding lacks (as the … of one can be on Windows), and
    the file to look at. It does not make a PDF of the one it found."""
    there, missing = RELEASES[-1].new[0], [*RELEASES[-2].new, RELEASES[-1].new[1]]
    file = released_pdf(tmp_path, made.env, "0.47.1", [there, OLD]).rename(tmp_path / "its-proof.pdf")
    out = tmp_path / "catch-up.pdf"
    said = stopped(catch_up(made, out, ("0.47.1", file, "v0.45.0"), PYTHONIOENCODING="ascii"), out)
    assert "0.47.1" in said and file.name in said, f"it does not say which release and file: {said}"
    named = re.search(r"new in it: (.+?)[.] Is it", said)
    assert named and sorted(named[1].split("; ")) == sorted(missing), f"not {missing}, each once: {said}"


@pytest.mark.parametrize("version, base, unknown", [("0.47.1", "v0.45.9", "v0.45.9"), ("0.47.2", "v0.46.1", "v0.47.2")],
                         ids=["the base", "the release"])
def test_a_tag_the_repository_does_not_have_stops_it_and_says_which(made, tmp_path, version, base, unknown):
    """What was new cannot be told without both tags (a clone without its tags has none): the script makes nothing,
    and says which tag is not there and how to get it: git fetch --tags."""
    out = tmp_path / "catch-up.pdf"
    said = stopped(catch_up(made, out, (version, made.pdfs["0.47.1"], base)), out)
    assert unknown in said and "git fetch --tags" in said, said


def test_on_a_computer_whose_own_encoding_is_not_utf_8_a_title_is_read_as_it_was_written(made, tmp_path):
    """Windows reads what a program says in an encoding of its own, in which the … of a title from Git would be other
    characters, found on no page: the title is read as it was written, and its pages are found."""
    out = tmp_path / "catch-up.pdf"
    done = catch_up(made, out, ("0.47.1", made.pdfs["0.47.1"], "v0.46.1"), PYTHONUTF8="0", LC_ALL="C")
    assert done.returncode == 0 and out.exists(), done.stderr


def test_by_default_it_reads_the_repository_it_is_in(made, tmp_path):
    """Without --repo, what was new is read in the repository the script is in, wherever it is run from."""
    packaging, out = made.repo / "packaging", tmp_path / "catch-up.pdf"
    packaging.mkdir()
    for script in CATCH_UP.parent.glob("*.py"):
        shutil.copy(script, packaging)
    done = run(made, tmp_path, out, "--release", "0.47.1", made.pdfs["0.47.1"], "v0.46.1",
               script=packaging / CATCH_UP.name)
    assert done.returncode == 0 and out.exists(), done.stderr


def test_without_a_release_it_says_what_to_give(made, tmp_path):
    """Run with no release, it makes nothing and says that --release is needed, and with it the version, its PDF and
    the base tag."""
    out = tmp_path / "catch-up.pdf"
    said = " ".join(stopped(run(made, tmp_path, out), out).split())
    assert "--release VERSION PDF BASE_TAG" in said and said.endswith("required: --release"), said


def test_its_help_says_what_it_makes_and_what_to_give(made, tmp_path):
    """--help, which a maintainer reads before making the PDF, says what the script makes, what each of the three
    things after --release is, and which repository is read when none is given."""
    said = " ".join(run(made, tmp_path, "--help").stdout.split())
    assert " Make one PDF of what was new in releases whose proof PDF did not say so, " in said, said
    assert said.endswith(
        "--release VERSION PDF BASE_TAG a release, its proof PDF and the tag of the last version released before it; "
        "repeatable --repo REPO the Git checkout with those tags (default: the one this script is in)"), said
