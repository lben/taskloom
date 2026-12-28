"""A release's proof PDF (packaging/proof_pdf.py) tells what is new against the last version that was released, never
against a tag whose run failed (0.47.0's failed, and the PDF of 0.47.1 said "Nothing new since v0.47.0"). Whether a tag
was released is asked of GitHub with its gh program, which GitHub's machines have: a tag is released when the
repository has a release of that name.

Each PDF is built by the real script from proof records, in a test repository made with the real git program, and read
back with QtPdf, as in tests/test_proof_pdf_new.py. gh is a stand-in, the only one on PATH: it knows the releases the
test gives it and answers as the real one does, `gh release list --json ...`, `gh release view <tag>` and `gh api
repos/<owner>/<name>/releases[/tags/<tag>]`, refusing an option of `gh release list` that the real one does not have;
it writes down what it was asked. On Windows it is a gh.cmd, which a program finds with shutil.which("gh"), not by the
bare name. Nothing here reaches GitHub."""

import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from taskloom import __version__
from tests import test_proof_pdf_new as pdf_new
from tests.test_proof_pdf_new import (ADDED, GIT, LATE, OLD, A, B, Pdf, as_ci_records, assert_marked, build, commit,
                                      git, loose, new_repo, proofs, releases)

REPO = Path(__file__).resolve().parents[1]
REPOSITORY = "example/taskloom"
CHANGES = [LATE, OLD, ADDED]  # as the PDF of as_ci_records() has them: changes 1, 2 and 3
COULD_NOT = "could not check"
own_git = pdf_new.own_git  # the fixture that gives each test Git of its own
pytestmark = [pytest.mark.invariant("PF-1"),
              pytest.mark.skipif(GIT is None, reason="what is new is found with the git program, not installed")]

STAND_IN_GH = '''"""gh, standing in: answers questions about one repository's releases from answers.json beside it."""
import json, os, re, subprocess, sys, time
from pathlib import Path

here, args = Path(__file__).parent, sys.argv[1:]
known = json.loads((here / "answers.json").read_text(encoding="utf-8"))
with open(here / "asked.txt", "a", encoding="utf-8") as asked:
    asked.write(" ".join(args) + "\\n")

def end(code, says="", error=""):
    print(says, end="", flush=True)
    print(error, file=sys.stderr, flush=True)
    sys.exit(code)

def option(*names):
    return next((args[i + 1] for i, arg in enumerate(args[:-1]) if arg in names), "")

time.sleep(known.get("after", 0))
if "error" in known:
    end(1, error=known["error"])
api = ""
if args[:1] == ["api"]:
    api = next((arg.lstrip("/") for arg in args if arg.lstrip("/").startswith("repos/")), "")
named = "/".join(api.split("/")[1:3]) if api else option("-R", "--repo")
if named in ("", "{owner}/{repo}"):  # as gh: GH_REPO, or the remote of the folder it runs in
    remote = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    named = os.environ.get("GH_REPO") or re.sub(r"^https://github.com/|[.]git$", "", remote)
if named != known["repository"]:
    end(1, error=f"no git remotes found, or not a repository of this test: {named!r}")
listed, tags = known["releases"], [release["tagName"] for release in known["releases"]]
path = api.partition("?")[0]
if args[:2] == ["release", "list"]:  # (its options, as `gh release list --help` has them)
    given = args[2:]
    while given:
        alone = given[0] in ("--exclude-drafts", "--exclude-pre-releases")
        if not alone and given[0] not in ("--json", "--jq", "-q", "--limit", "-L", "--order", "-O", "--repo", "-R"):
            end(1, error=f'unknown command or flag "{given[0]}" for "gh release list"')
        given = given[1 if alone else 2:]
if args[:2] == ["release", "list"] and option("--json"):
    answer = [{field: release[field] for field in option("--json").split(",")}
              for release in listed][:int(option("-L", "--limit") or 30)]
elif args[:2] == ["release", "view"] and len(args) > 2:
    if args[2] not in tags:
        end(1, error="release not found")
    answer = listed[tags.index(args[2])]
elif path.endswith("/releases"):
    answer = [{"tag_name": tag, "draft": False, "prerelease": False} for tag in tags]
elif "/releases/tags/" in path:
    tag = path.rpartition("/")[2]
    if tag not in tags:
        end(1, '{"message":"Not Found","status":"404"}', "gh: Not Found (HTTP 404)")
    answer = {"tag_name": tag, "draft": False, "prerelease": False}
else:
    end(1, error="the tests' stand-in for gh does not know this question: gh " + " ".join(args))
if picked := option("-q", "--jq"):
    field = re.fullmatch(r"(?:[.]\\[\\] ?[|]? ?)?[.](\\w+)", picked)
    if not field:
        end(1, error=f"the tests' stand-in for gh does not know this --jq: {picked}")
    end(0, "".join(f"{one[field[1]]}\\n" for one in (answer if isinstance(answer, list) else [answer])))
end(0, json.dumps(answer))
'''


def no_gh(folder: Path, monkeypatch):
    """This computer without its own gh: PATH without the folders that have one (git still found), and none of the
    developer's settings for it. The repository's name and a token are there, as on GitHub's machines."""
    folder.mkdir()
    kept = [d for d in os.environ["PATH"].split(os.pathsep) if d and not shutil.which("gh", path=d)]
    if not shutil.which("git", path=os.pathsep.join(kept)):  # (it was beside gh)
        (folder / Path(GIT).name).symlink_to(GIT)
    monkeypatch.setenv("PATH", os.pathsep.join([str(folder), *kept]))
    assert shutil.which("git") and not shutil.which("gh")
    for name in ("GH_REPO", "GH_HOST"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPOSITORY)
    monkeypatch.setenv("GH_TOKEN", "a-token-of-the-tests")


def github(folder: Path, monkeypatch, *released: str, **instead) -> Path:
    """The stand-in gh, the only one on PATH, for a repository with these releases, the newest first; or `instead`:
    the error it ends with, the seconds after which it answers. Gives the file it writes its questions to."""
    no_gh(folder, monkeypatch)
    (folder / "gh.py").write_text(STAND_IN_GH, encoding="utf-8")
    (folder / "answers.json").write_text(json.dumps({"repository": REPOSITORY, "releases": [
        {"tagName": tag, "name": tag, "isDraft": False, "isPrerelease": False, "isLatest": not i,
         "publishedAt": f"2026-10-{20 - i}T10:00:00Z", "createdAt": f"2026-10-{20 - i}T09:00:00Z"}
        for i, tag in enumerate(reversed(released))], **instead}), encoding="utf-8")
    if sys.platform == "win32":
        (folder / "gh.cmd").write_text(f'@"{sys.executable}" "{folder / "gh.py"}" %*\r\n', encoding="utf-8",
                                       newline="")
    else:
        (folder / "gh").write_text(f"#!/bin/sh\nexec '{sys.executable}' '{folder / 'gh.py'}' \"$@\"\n",
                                   encoding="utf-8")
        (folder / "gh").chmod(0o755)
    return folder / "asked.txt"


def on_the_remote(repo: Path) -> Path:
    git(repo, "remote", "add", "origin", f"https://github.com/{REPOSITORY}.git")
    return repo


def tagged(folder: Path, release: bool) -> Path:
    """v0.1.0 (test_old), v0.2.0 (test_added too), v0.2.1 (test_new too), then the commit built, which only repairs
    what made a tag's run fail: the tag v<version> when `release`."""
    repo = on_the_remote(new_repo(folder))
    commit(repo, {A: proofs("test_old")}, tag="v0.1.0")
    commit(repo, {A: proofs("test_old", "test_added")}, tag="v0.2.0")
    commit(repo, {B: proofs("test_new")}, tag="v0.2.1")
    commit(repo, {"repair.txt": "The test no longer waits for a clock.\n"}, tag=f"v{__version__}" if release else "")
    return repo


def said(pdf: Pdf) -> tuple[str, list]:
    """What the cover says before its list of every change, and the changes it names there: those that are new."""
    cover = pdf.cover_text()
    before = cover[:re.search(loose("in this proof"), cover).start()]
    return before, [title for title in CHANGES if title.lower() in before]


@pytest.mark.parametrize("release", [True, False], ids=["a release's build", "a build that is no release"])
@pytest.mark.parametrize("released, base, new", [
    (["v0.1.0", "v0.2.0", "v0.2.1"], "v0.2.1", []),
    (["v0.1.0", "v0.2.0"], "v0.2.0", [LATE]),
    (["v0.1.0"], "v0.1.0", [LATE, ADDED]),
], ids=["the tag before was released", "the tag before failed", "the two tags before failed"])
def test_what_is_new_is_told_against_the_last_released_version(tmp_path, qapp, monkeypatch, released, base, new,
                                                               release):
    """A tag's run fails, its fix is tagged and released (0.47.0, then 0.47.1). The release's proof lists what came
    with the failed tag, or with the two that failed in a row, each marked on its pages, and not what the last
    released version had. When the tag before was released, it is compared with that one, and nothing is new here. A
    build that is no release says "New since" the last released version."""
    asked = github(tmp_path / "gh", monkeypatch, *released)
    pdf = build(tmp_path, as_ci_records(tmp_path), "--repo", tagged(tmp_path / "repo", release))

    before, named = said(pdf)
    questions = asked.read_text(encoding="utf-8") if asked.is_file() else "nothing"
    assert named == new, f"new against {base}: {new}; the cover names {named}: {before}\ngh was asked: {questions}"
    heading = (f"new in {__version__}" if release else f"new since {base}") if new else f"nothing new since {base}"
    then = rf"\s*\d\s*{loose(new[0])}" if new else r"\s*$"
    assert re.search(loose(heading) + then, before), f"no {heading!r} with its changes at once under it: {before}"
    assert not re.search(loose(COULD_NOT), before), f"GitHub answered: {before}\ngh was asked: {questions}"
    assert_marked(pdf, CHANGES, heading, set(new))


@pytest.mark.parametrize("failed_before", [False, True], ids=["no tag before it", "a tag before it, which failed"])
def test_the_first_release_ever_says_that_it_is_the_first(tmp_path, qapp, monkeypatch, failed_before):
    """The first version that is released has nothing to be compared with, also when a tag before it failed: its cover
    says that it is the first release, not that something, or nothing, is new since a tag nobody could install; and no
    more than that."""
    github(tmp_path / "gh", monkeypatch)
    repo = on_the_remote(new_repo(tmp_path / "repo"))
    everything = {A: proofs("test_old", "test_added"), B: proofs("test_new")}
    commit(repo, everything, tag="v0.1.0" if failed_before else "")
    commit(repo, {"repair.txt": "The test no longer waits for a clock.\n"}, tag=f"v{__version__}")
    before, _ = said(build(tmp_path, as_ci_records(tmp_path), "--repo", repo))

    first = "their proof. The first release: there is none before it to compare with"
    assert re.search(loose(first) + r"\s*$", before), f"after the results it does not say only {first[13:]!r}: {before}"
    assert not re.search(loose("new since"), before), before
    assert not re.search(loose(COULD_NOT), before), f"GitHub answered: {before}"


@pytest.mark.parametrize("why", ["gh is not installed", "gh has no network", "gh never answers"])
def test_when_github_does_not_answer_the_cover_says_what_it_compared_with_and_that_it_could_not_check(
        tmp_path, qapp, monkeypatch, why):
    """GitHub cannot be asked, or does not answer in the time the script waits (well under a minute): the PDF is made
    all the same, against the nearest tag before (v0.1.0), as it always was. Its cover lists what is new since that
    tag, names the tag, and says that it could not check whether that version was released. gh's own error is not
    shown among what the script says, as if it had failed."""
    if why == "gh is not installed":
        no_gh(tmp_path / "bin", monkeypatch)
    elif why == "gh has no network":
        github(tmp_path / "gh", monkeypatch, error="error connecting to api.github.com\ncheck your internet connection")
    elif sys.platform == "win32":
        pytest.skip("here gh is a gh.cmd, whose Python would go on after it is stopped; the real one is one program")
    else:  # (it does answer at last: a script that waits for it does not say it could not check)
        github(tmp_path / "gh", monkeypatch, "v0.1.0", after=90)
    repo = on_the_remote(releases(tmp_path / "repo", release=True))
    pdf = build(tmp_path, as_ci_records(tmp_path), "--repo", repo)
    before, named = said(pdf)

    assert named == [LATE, ADDED], f"new since the tag before, v0.1.0: {before}"
    assert re.search(loose(f"new in {__version__}"), before), before
    note = ("Compared with v0.1.0, the version tag before this build: could not check on GitHub whether that version "
            "was released.")
    letters = r"\s*".join(re.escape(letter) for letter in "".join(note.split()))
    assert re.search(rf"{letters}\s*1", pdf.written[0]), \
        f"it does not say {note!r} over what is new: {pdf.written[0]}"
    assert "error connecting" not in pdf.printed, pdf.printed


def test_the_job_that_makes_the_pdf_on_github_can_ask_which_versions_were_released():
    """On GitHub, gh refuses to answer without GH_TOKEN, and a repository's releases are read with the permission
    contents: read. The step that makes the PDF has the token and its job the permission; without either, every
    release's cover would say that it could not check."""
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8"))
    makers = [(name, job, step) for name, job in workflow["jobs"].items() for step in job["steps"]
              if "packaging/proof_pdf.py" in step.get("run", "")]
    assert makers, "no job makes the proof PDF"
    for name, job, step in makers:
        env = {**workflow.get("env", {}), **job.get("env", {}), **step.get("env", {})}
        assert env.get("GH_TOKEN") in ("${{ github.token }}", "${{ secrets.GITHUB_TOKEN }}"), \
            f"job {name}: the step that makes the PDF has no GH_TOKEN: {env}"
        allowed = job.get("permissions", workflow.get("permissions")) or {}
        assert allowed.get("contents") in ("read", "write"), f"job {name}: permissions: {allowed}, not contents: read"
