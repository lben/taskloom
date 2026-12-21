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
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtPdf import QPdfDocument, QPdfSearchModel  # noqa: E402

from taskloom import __version__  # noqa: E402
from tests.test_proof_pdf_links import PROOF_PDF, Change, git, needs_git, own_git  # noqa: E402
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
    Release("0.47.1", "v0.46.1", "v0.47.0", ["Tables: the look sent to servers…, and each server's state",
                                            "Tables: the look of every table"]),
]
OLD = "Runs keep their logs for a month"  # older than them all; it begins as the title of a new one
TITLES = [OLD, *(title for release in RELEASES for title in release.new)]


def scenario(title: str) -> str:
    """The proof of the change with this title: module.function."""
    number = TITLES.index(title)
    return f"test_proof_{'a' if number % 2 else 'b'}.test_change_{number}"


def proof_modules(titles: list) -> dict:
    """The proof modules with these changes, {path: text}; proof() is called on one line or on two."""
    modules = {}
    for title in titles:
        module, function = scenario(title).split(".")
        between = "\n              " if len(title) > 60 else " "
        modules[module] = modules.get(module, '"""Proofs."""\n\nASKED = "Can it do this?"\n') + (
            f'\n\ndef {function}(proof, win, qtbot):\n    p = proof("{title}",{between}ASKED)\n'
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


def catch_up(made: Made, out: Path, *releases: tuple) -> subprocess.CompletedProcess:
    """The script, run as a maintainer runs it, for these releases: (version, its PDF, base tag) each."""
    asked = [str(part) for release in releases for part in ("--release", *release)]
    return subprocess.run([sys.executable, str(CATCH_UP), str(out), *asked, "--repo", str(made.repo)],
                          cwd=out.parent, capture_output=True, encoding="utf-8", errors="replace", timeout=300,
                          env=made.env)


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


@pytest.mark.parametrize("what", ["is not there", "was downloaded only in part", "is another file"])
def test_a_released_pdf_that_cannot_be_read_stops_it_and_says_which(made, tmp_path, what):
    """The file given for one of the releases is not there, is the first half of its PDF, or is no PDF: the script
    makes nothing, and says which release and which file, and to download it again."""
    file, out = tmp_path / "its-proof.pdf", tmp_path / "catch-up.pdf"
    if what == "was downloaded only in part":
        whole = made.pdfs["0.42.1"].read_bytes()
        file.write_bytes(whole[:len(whole) // 2])
    elif what == "is another file":
        file.write_text("<!DOCTYPE html><title>Not found</title>", encoding="utf-8")
    said = stopped(catch_up(made, out, ("0.40.1", made.pdfs["0.40.1"], "v0.39.1"), ("0.42.1", file, "v0.41.0")), out)
    assert "0.42.1" in said and file.name in said, f"it does not say which one: {said}"
    assert "download" in said.lower(), f"it does not say what to do: {said}"


def test_a_new_change_whose_pages_are_not_in_the_pdf_stops_it_and_says_which(made, tmp_path):
    """The PDF given for 0.47.1 has only one of its two new changes (the other's proof was not in that run, or the
    file is another build's): the script makes nothing, and names the release, the change by its title, and the file
    to look at. It does not make a PDF of the one it found."""
    there, missing = RELEASES[-1].new
    file = released_pdf(tmp_path, made.env, "0.47.1", [there, OLD]).rename(tmp_path / "its-proof.pdf")
    out = tmp_path / "catch-up.pdf"
    said = stopped(catch_up(made, out, ("0.47.1", file, "v0.46.1")), out)
    assert "0.47.1" in said and file.name in said and missing in said, f"it does not say which change: {said}"
    assert there not in said, f"{there!r} is in the PDF: {said}"


@pytest.mark.parametrize("version, base, unknown", [("0.47.1", "v0.45.9", "v0.45.9"), ("0.47.2", "v0.46.1", "v0.47.2")],
                         ids=["the base", "the release"])
def test_a_tag_the_repository_does_not_have_stops_it_and_says_which(made, tmp_path, version, base, unknown):
    """What was new cannot be told without both tags (a clone without its tags has none): the script makes nothing,
    and says which tag is not there and how to get it: git fetch --tags."""
    out = tmp_path / "catch-up.pdf"
    said = stopped(catch_up(made, out, (version, made.pdfs["0.47.1"], base)), out)
    assert unknown in said and "git fetch --tags" in said, said
