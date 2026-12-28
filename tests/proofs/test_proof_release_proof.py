"""Proof: a release's proof PDF says what is new since the last version that was released, also after a version whose
build failed; and one PDF has what the proofs of five releases missed. See README.md here."""

import re

from PySide6.QtPdf import QPdfSearchModel

from proofs.test_proof_proof_pdf_new import Reader, all_marked, clear_of_badge, listed, within
from tests import test_catch_up_pdf as catching_up
from tests import test_proof_pdf_new as pdf_new
from tests.test_proof_pdf_new import Pdf, build, loose
from tests.test_proof_released_base import COULD_NOT, github, on_the_remote, said

ASKED = ("I think the new changes are being included (or ar meant to be included) in the v.0 versions that are not "
         "released, .1 versions get released but the pdf proof say there is nothing new. I would like this to be fixed "
         "and ideally retroactively” — “just create a catchup pdf with only the features I missed and make sure that "
         "the pdf of the release contains the actual new changes")
own_git, made, caught_up = pdf_new.own_git, catching_up.made, catching_up.caught_up  # their fixtures
RELEASES = catching_up.RELEASES
LAST = RELEASES[-1]  # 0.47.1, after v0.47.0, whose build failed
PICKED = RELEASES[1]  # the one whose changes are looked at in the catch-up PDF: on its first page


def rows_of(reader, heading: str, titles: list) -> list:
    """Where the page shown has this heading and, under it, each of these changes: its title, with its page if that
    comes right after it."""
    return [reader.find(rf"(?i){loose(heading)}"),
            *(reader.find(rf"(?i){loose(title)}(?:\s*{loose('page')}\s*\d+)?") for title in titles)]


def test_a_releases_proof_says_what_is_new_since_the_last_released_version(proof, made, caught_up, qtbot, tmp_path,
                                                                           monkeypatch):
    p = proof("A release's proof says what is new since the last version that was released", ASKED)
    p.idea("A release's proof PDF now says what is new since the last version you could install. A version whose build "
           "failed was never released, so it is passed over.")
    p.idea(f"That is what went wrong: {LAST.failed[1:]} had the new changes, its build failed, and {LAST.version} "
           f"repaired it. The proof of {LAST.version} was compared with {LAST.failed[1:]}, and said that nothing was "
           "new.")
    p.idea("If GitHub does not answer when the PDF is made, its first page says which version it was compared with, "
           "and that it could not check whether that version was released.")
    p.idea("What you missed is in one catch-up PDF: for each of the five releases whose proof said that nothing was "
           "new, the changes that were new in it, with their pages from that release's own proof.")
    p.why_simplest("GitHub already knows which versions were released: they are on the project's Releases page. The "
                   "PDF asks it, and goes back through the version tags to the first one that is there. No list has "
                   "to be kept by hand.")
    p.why_simplest("The catch-up PDF copies pages that were already made. No proof runs again, so its pages show what "
                   "each release did when it came out.")
    p.alternative("Never compare with a version ending in .0",
                  "Most of them are released, and a .1 can fail too. The number does not say whether the build passed.")
    p.alternative("Delete the tag of a build that failed",
                  "It has to be remembered each time, and the project's history would no longer say what was tried.")
    p.alternative("Make the PDF fail when GitHub does not answer",
                  "A release would stop for a page of its proof. Saying so on the first page is enough to tell you.")
    p.alternative("Replace the five published proofs with corrected ones",
                  "What was published would change after you read it. The catch-up PDF is one more file; nothing "
                  "published is replaced.")
    p.fits("The first page keeps its list, its links and its NEW marks: only the version it compares with changed. The "
           "catch-up PDF looks like the proofs its pages come from, and its list has a link to each change, as theirs "
           "do.")
    readers = []

    def open_pdf(path) -> Reader:
        readers.append(Reader(path, Pdf(path), qtbot))
        return readers[-1]

    try:
        repo, records = on_the_remote(made.repo), made.repo.parent / f"proofs-{LAST.version}"
        # What GitHub has when the build of the last release makes its proof: that release is not there yet.
        there = [tag for release in RELEASES for tag in (release.base, f"v{release.version}")][:-1]
        github(tmp_path / "gh", monkeypatch, *dict.fromkeys(there))
        p.step(f"Make the proof PDF of {LAST.version}, which came after {LAST.failed[1:]}, whose build had failed. "
               "Open it.")
        p.text("The versions, the newest first", "\n".join([
            f"v{LAST.version}   the release this proof is of: it only repairs the build",
            f"{LAST.failed}   its build failed, so it was never released; the new changes came with it",
            f"{LAST.base}   the last version released before"]))
        p.note("The PDFs are made here by the programs that make the real ones. The version numbers are the real ones; "
               "the changes in them are made up, and a stand-in answers for GitHub. They are shown in a plain PDF "
               "viewer.")
        folder = tmp_path / "answered"
        folder.mkdir()
        pdf = build(folder, [records], "--repo", repo)
        heading, news = f"new in {LAST.version}", listed(pdf, f"new in {LAST.version}")
        p.check(f"The first page lists “New in {LAST.version}”", news is not None)
        p.check(f"It lists the {len(LAST.new)} changes that came with {LAST.failed[1:]}, and none that "
                f"{LAST.base[1:]} had", [title for title in catching_up.TITLES if title.lower() in news] == LAST.new)
        reader = open_pdf(folder / "proof.pdf")
        area = rows_of(reader, heading, made.titles[LAST.version][:len(LAST.new)])
        p.shot(reader.view, f"① “New in {LAST.version}” names the two changes that came with {LAST.failed[1:]}. The "
                            f"proof published with {LAST.version} said “Nothing new since {LAST.failed}” here.",
               highlight=[area], badges=True, zoom=area)
        numbers = {title: number for number, title in enumerate(made.titles[LAST.version], 1)}
        p.check(f"Each page of these changes says “New in {LAST.version}” too",
                all(all_marked(pdf, numbers[title], title, heading) for title in LAST.new))

        p.step("Make it again while GitHub does not answer.")
        github(tmp_path / "gh-off", monkeypatch, error="error connecting to api.github.com")
        folder = tmp_path / "no-answer"
        folder.mkdir()
        before, _ = said(build(folder, [records], "--repo", repo))
        p.check(f"The first page says that it was compared with {LAST.failed}",
                re.search(loose(f"compared with {LAST.failed}"), before))
        p.check("It says that it could not check on GitHub whether that version was released",
                re.search(loose(f"{COULD_NOT} on GitHub whether that version was released"), before))
        reader = open_pdf(folder / "proof.pdf")
        area = [reader.find(rf"(?i){loose(f'nothing new since {LAST.failed}')}"),
                clear_of_badge(reader.find(rf"(?i){loose('compared with')}(?:.|\n)*?{loose('was released.')}"))]
        p.shot(reader.view, f"① With no answer, the PDF is compared with the version just before, {LAST.failed}, and "
                            "says so: it could not check whether that version was released. So you know that “Nothing "
                            "new” may be wrong here.",
               highlight=[area], badges=True, zoom=area)

        p.step("Make the catch-up PDF from the proofs of the five releases that said that nothing was new. Open it.")
        pages = catching_up.opened(caught_up)
        p.text("What it is made from", "\n".join(
            f"{r.version}   its published proof, and the last version released before it: {r.base[1:]}"
            for r in RELEASES))
        found = catching_up.rows(made, pages)
        p.check("It names " + ", ".join(r.version for r in RELEASES) + ", and under each the changes that were new in "
                "it", [(release.version, title) for release, title, _, _ in found]
                == [(release.version, title) for release in RELEASES for title in release.new])
        reader = open_pdf(caught_up[1])
        area = rows_of(reader, f"new in {PICKED.version}", PICKED.new)
        p.shot(reader.view, "It opens with the releases, in order, and under each what was new in it, with the page it "
                            f"is on. ① In {PICKED.version}: two changes.",
               highlight=[area], badges=True, zoom=area)

        title = PICKED.new[-1]
        start, source = next((page - 1, source) for _, name, source, page in found if name == title)
        p.step(f"In the viewer, click “{title}”. Then search the PDF for those words.")
        reader.click(reader.find(rf"(?i){loose(title)}"))
        p.check(f"The viewer goes to page {start + 1}, where that change starts",
                within(qtbot, lambda: reader.page == start))
        search = QPdfSearchModel()
        search.setDocument(reader.doc)
        search.setSearchString(title)
        p.check(f"The search finds them on each of the change's {len(source)} pages",
                within(qtbot, lambda: all(search.resultsOnPage(start + i) for i in range(len(source)))))
        reader.view.setSearchModel(search)
        reader.wait_drawn(start)
        named = clear_of_badge(reader.find(rf"(?i){loose(title)}"))
        area = [reader.over_heading(made.titles[PICKED.version].index(title) + 1), clear_of_badge(named),
                reader.find(r"(?i)passed\s*on")]
        p.shot(reader.view, f"The change's first page, copied from the proof of {PICKED.version}. ① Its title, found "
                            "by the search.",
               highlight=[named], badges=True, zoom=area)
        p.check("Every page of the changes has the same text and looks the same as in its release's own proof",
                all(pages[page - 1:page - 1 + len(source)] == source for _, _, source, page in found))
    finally:
        for reader in readers:
            reader.close()
