import hashlib
import http.client
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.request
from pathlib import Path

import pytest

# Never the real credential store (macOS Keychain, Windows Credential Manager): not in the programs the tests start,
# and not in the test process either. Every test uses the tests' stand-in instead, a keyring backend over a JSON file
# in the test's own folder (credential_store/taskloom_test_store.py, found by the programs through PYTHONPATH; the
# fixture credential_store gives its file). A test that needs no store sets keyring.backends.fail.Keyring itself.
CREDENTIAL_STORE = Path(__file__).resolve().parent / "credential_store"
sys.path.insert(0, str(CREDENTIAL_STORE))
os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [str(CREDENTIAL_STORE), os.environ.get("PYTHONPATH")]))
os.environ["PYTHON_KEYRING_BACKEND"] = "taskloom_test_store.FileStore"
# (outside a test, e.g. while a module's fixture starts: a file of this session's; each test has its own)
os.environ["TEST_CREDENTIAL_STORE"] = os.path.join(tempfile.gettempdir(), f"taskloom-test-store-{os.getpid()}.json")
os.environ.pop("TEST_CREDENTIAL_STORE_MODE", None)
# On every system Taskloom acts as a PC (Linux CI included): in this process, and in the programs the tests start
# (credential_store/sitecustomize.py sets it from TEST_ON_A_PC). A server-side test sets TEST_ON_A_PC=0 for the
# programs it starts and credentials.ON_A_PC = False here; the fake SSH server (sshserver.py) runs every command so.
os.environ["TEST_ON_A_PC"] = "1"
from taskloom import credentials as _credentials  # noqa: E402

_credentials.ON_A_PC = True
if sys.platform == "win32":  # Qt's offscreen platform finds no fonts there unless pointed at them: no text is drawn
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

REPO = Path(__file__).resolve().parents[1]
H2_URL = "https://repo1.maven.org/maven2/com/h2database/h2/2.3.232/h2-2.3.232.jar"
H2_SHA1 = "4fcc05d966ccdb2812ae8b9a718f69226c0cf4e2"


class Env:
    """A temporary Taskloom home plus helpers to run the real CLI against it."""

    def __init__(self, root: Path):
        self.root = root
        self.home = root / "home"
        self.home.mkdir()
        self.env = {**os.environ, "TASKLOOM_HOME": str(self.home)}  # (with the test's own credential store)

    def write(self, relpath: str, text: str) -> Path:
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
        return path

    def set_secret(self, reference: str, value: str):
        """Store `value` as the credential CARD.key `reference` (in the tests' credential store), as `taskloom secret
        set` does."""
        from taskloom.config import Home

        Home(self.home).set_secret(reference, value)

    def taskloom(self, *args, **kw) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "taskloom.cli", *map(str, args)],
            env=self.env, cwd=self.root, capture_output=True, text=True, timeout=kw.pop("timeout", 120), **kw,
        )

    def popen(self, *args) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "taskloom.cli", *map(str, args)],
            env=self.env, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    def query(self, sql, *args):
        with sqlite3.connect(self.home / "history.db") as db:
            return db.execute(sql, args).fetchall()

    def last_run(self) -> tuple[int, str]:
        return self.query("SELECT id, status FROM runs ORDER BY id DESC LIMIT 1")[0]

    def block_status(self, run_id: int) -> dict:
        return {b: s for b, s in self.query("SELECT block, status FROM blocks WHERE run_id=?", run_id)}


def events(stdout: str) -> list[dict]:
    return [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]


@pytest.fixture(autouse=True)
def credential_store(tmp_path, monkeypatch) -> Path:
    """The file of the tests' stand-in credential store that this test and every program it starts use (made when a
    value is first stored), in the test's own folder; in this process too, whatever an earlier test chose."""
    import keyring.core
    from taskloom_test_store import FileStore

    store = tmp_path / "credential-store.json"
    monkeypatch.setenv("TEST_CREDENTIAL_STORE", str(store))
    monkeypatch.delenv("TEST_CREDENTIAL_STORE_MODE", raising=False)
    monkeypatch.setattr(keyring.core, "_keyring_backend", FileStore())
    return store


@pytest.fixture
def env(tmp_path, credential_store) -> Env:
    return Env(tmp_path)


@pytest.fixture
def server(env):
    """A local SSH server registered as the connection `appserver`; its home is env.root / "server"."""
    from sshserver import PASSWORD, SSHTestServer
    from taskloom.config import Home

    home = env.root / "server"
    home.mkdir()
    srv = SSHTestServer(home).start()
    env.write("home/connections.yaml", srv.connection())
    Home(env.home).set_secret("appserver.password", PASSWORD)
    srv.home_path = home
    yield srv
    srv.stop()


@pytest.fixture
def smtp(env):
    """A local SMTP server registered as the connection `mailer`; received messages land in smtp.messages."""
    import email
    from email import policy

    from aiosmtpd.controller import Controller
    from sshserver import free_port

    class Inbox:
        messages = []

        async def handle_DATA(self, server, session, envelope):
            self.messages.append(email.message_from_bytes(envelope.content, policy=policy.default))
            return "250 OK"

    inbox = Inbox()
    inbox.messages = []
    for attempt in range(5):  # (another process may take the free port before the server binds it: then another)
        port = free_port()
        controller = Controller(inbox, hostname="127.0.0.1", port=port)
        try:
            controller.start()
            break
        except OSError:
            if attempt == 4:
                raise
    connections = env.home / "connections.yaml"
    existing = connections.read_text() if connections.exists() else ""
    connections.write_text(existing + f"mailer:\n  kind: smtp\n  host: 127.0.0.1\n  port: {port}\n"
                                      f"  sender: taskloom@example.com\n")
    yield inbox
    controller.stop()


def _java_home() -> str | None:
    if os.environ.get("JAVA_HOME"):
        return os.environ["JAVA_HOME"]
    if sys.platform == "darwin" and Path("/usr/libexec/java_home").exists():
        found = subprocess.run(["/usr/libexec/java_home"], capture_output=True, text=True)
        return found.stdout.strip() or None
    java = shutil.which("java")
    return str(Path(java).resolve().parents[1]) if java else None


def _h2_jar() -> Path:
    jar = Path.home() / ".cache" / "taskloom-tests" / "h2-2.3.232.jar"
    if not jar.exists():
        jar.parent.mkdir(parents=True, exist_ok=True)
        # Tried again for 5 minutes, each wait longer, or as long as a Retry-After says: Maven Central answers 429 (Too
        # Many Requests) when many CI jobs start at once with no cached jar (each waits a little differently, so they
        # do not all ask again at once).
        deadline, wait, tries = time.monotonic() + 300, 5, 0
        while True:
            tries += 1
            try:
                data = urllib.request.urlopen(H2_URL, timeout=60).read()
                break
            except (OSError, http.client.HTTPException) as e:  # (HTTPException: the connection lost mid-download)
                after = str((getattr(e, "headers", None) or {}).get("Retry-After", ""))
                pause = int(after) if after.isdigit() else wait * random.uniform(1, 1.5)
                if time.monotonic() + pause > deadline:
                    why = f"cannot download the H2 JDBC driver ({tries} tries): {e}" + (
                        f" (Retry-After: {after} s)" if after else "")
                    if os.environ.get("CI"):  # (GitHub sets it) skipped there, every database test would pass unchecked
                        pytest.fail(why)
                    pytest.skip(why)
                time.sleep(pause)
                wait = min(2 * wait, 60)
        assert hashlib.sha1(data).hexdigest() == H2_SHA1
        jar.write_bytes(data)
    return jar


@pytest.fixture(scope="module")
def h2_server(tmp_path_factory):
    """A real H2 database server (needs Java; downloads the H2 jar once): {"jar", "port", "java_home"}."""
    java_home = _java_home()
    if not java_home:
        pytest.skip("Java is not installed")
    jar = _h2_jar()
    output = tmp_path_factory.mktemp("h2_server") / "output.txt"  # (not a pipe: the server never blocks writing to it)
    # -tcpPort 0: it takes a free port itself, then prints it. One picked here and let go for it could be given to a
    # server of another test while Java starts, and trying whether H2 answers there yet connected to that server.
    with output.open("wb") as out:
        server = subprocess.Popen(
            [str(Path(java_home) / "bin" / "java"), "-cp", str(jar), "org.h2.tools.Server",
             "-tcp", "-tcpPort", "0", "-ifNotExists"],
            stdout=out, stderr=out,
        )
    deadline = time.monotonic() + 30
    while True:
        printed = output.read_text(encoding="utf-8", errors="replace")
        if running := re.search(r"running at tcp://\S+:(\d+) ", printed):
            break
        if server.poll() is not None or time.monotonic() > deadline:
            server.kill()
            server.wait()
            pytest.fail(f"the H2 server did not start; it printed:\n{printed}")
        time.sleep(0.1)
    yield {"jar": jar, "port": int(running[1]), "java_home": java_home}
    server.terminate()
    server.wait()


@pytest.fixture
def jdbc_env(env, h2_server):
    """`env` with the H2 server as the JDBC connection `warehouse` (user sa, an empty password secret)."""
    env.env.pop("JAVA_HOME", None)  # found through the java_home setting instead
    env.write("home/settings.yaml", f"java_home: '{Path(h2_server['java_home']).as_posix()}'\n")
    env.env["JAVA_TOOL_OPTIONS"] = "-Xmx256m"  # keep JVM heap growth from hiding Python memory use
    env.write("home/connections.yaml", f"""
        warehouse:
          kind: jdbc
          driver: org.h2.Driver
          url: "jdbc:h2:tcp://localhost:{h2_server['port']}/mem:test"
          jars: ["{h2_server['jar'].as_posix()}"]
          properties: {{user: sa, password: "secret:warehouse.password"}}
    """)
    from taskloom.config import Home

    Home(env.home).set_secret("warehouse.password", "")
    return env


@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    """The real editor window, offscreen; message boxes are recorded (and fail the test), Run now's question
    is answered yes, and no real scheduler service is started."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QMessageBox

    from taskloom.config import Home
    from taskloom.editor import dialogs
    from taskloom.editor.window import MainWindow

    # A message box would wait forever for a click; record it instead and fail the test.
    shown = []
    for name in ("information", "warning", "question"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, _n=name, **k: shown.append((_n, a[1:3])) or QMessageBox.No))
    monkeypatch.setattr(dialogs, "confirm_run_now", lambda *a, **k: (True, False))  # Run now: yes, run it
    monkeypatch.setattr(dialogs, "offer_manual_start", lambda *a, **k: True)  # no start block: add one
    # A real scheduler service would outlive the test (and run its flows): the tests that need one say so.
    monkeypatch.setattr(MainWindow, "start_scheduler", lambda self, by_you=False: None)
    # A test may move the mouse pointer; Qt sends a right-click's menu to the widget under it, so it is put back.
    pointer = QCursor.pos()
    w = MainWindow(Home(tmp_path / "home"))
    w.message_boxes = shown
    qtbot.addWidget(w)
    w.show()
    yield w
    QCursor.setPos(pointer)
    assert shown == [], f"unexpected message boxes: {shown}"
    for tab in w.tabs_list():
        for run in tab.runs:
            if run.running:
                run.proc.kill()
                run.proc.waitForFinished(5000)
        tab.doc.dirty = False


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """The windows a test closed are gone before the next test. pytest-qt only marks them to be deleted, which Qt does
    in an event loop, not in processEvents, all that many tests use. Left over, each still sees every event, so tests
    get slower and slower, and the first one to wait deletes them all inside its wait, which may then give up before
    the editor has read anything of its run (92 windows took 22 s of it on a Mac)."""
    try:
        return (yield)
    finally:
        core = sys.modules.get("PySide6.QtCore")
        if core is not None and core.QCoreApplication.instance() is not None:
            core.QCoreApplication.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)


# --- the proof's ledger: with TASKLOOM_LEDGER=<file>, which agreed row (invariant) or charter rule each test checks,
# and how it ended, are written to that file (packaging/ledger.py builds the ledger from it) -------------------------

_LEDGER = {}
_OUTCOMES = {}  # every test's outcome, for the release-wide numbers


def pytest_collection_modifyitems(config, items):
    if os.environ.get("TASKLOOM_LEDGER"):
        for item in items:
            rows = [m.args[0] for m in item.iter_markers("invariant")]
            every = [m.kwargs["every"] for m in item.iter_markers("invariant") if m.kwargs.get("every")]
            rules = [m.args[0] for m in item.iter_markers("charter")]
            if rows or rules:
                _LEDGER[item.nodeid] = {"id": item.nodeid, "rows": rows, "charter": rules, "every": every,
                                        "outcome": "not run", "why": ""}


def pytest_runtest_logreport(report):
    if _OUTCOMES.get(report.nodeid) != "failed":
        if report.failed or report.skipped:
            _OUTCOMES[report.nodeid] = "failed" if report.failed else "skipped"
        elif report.when == "call":
            _OUTCOMES[report.nodeid] = "passed"
    entry = _LEDGER.get(report.nodeid)
    if entry is None or entry["outcome"] == "failed":
        return
    if report.failed:
        entry["outcome"], entry["why"] = "failed", (str(report.longrepr).strip().splitlines() or [""])[-1][:300]
    elif report.skipped:
        entry["outcome"], entry["why"] = "skipped", str(report.longrepr[-1] if isinstance(report.longrepr, tuple)
                                                         else report.longrepr)[:300]
    elif report.when == "call":
        entry["outcome"] = "passed"


def pytest_sessionfinish(session):
    out = os.environ.get("TASKLOOM_LEDGER")
    if out:  # (also with no marked test: a CI machine's share of the files may have none, and its numbers count)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                                timeout=30).stdout.strip()
        totals = {o: sum(v == o for v in _OUTCOMES.values()) for o in ("passed", "failed", "skipped")}
        Path(out).write_text(json.dumps({"commit": commit, "platform": sys.platform, "totals": totals,
                                         "tests": list(_LEDGER.values())}, indent=1), encoding="utf-8")


def pytest_unconfigure(config):
    """After every test and fixture, when this process started the JVM: a thread that comes back from Java while
    Python shuts down aborts the process on Linux ("FATAL: exception not rethrown", though every test passed). So waits
    up to 60 s for Taskloom's threads that call Java (a block's, its query's cancel, a login: daemons, which Python does
    not wait for), still on their way out once a test's stand-in database let them go; then stops JPype's reference
    queue, whose thread enters Python after each Java garbage collection (JPype stops it only when it destroys the JVM,
    which jdbc.start_jvm turns off)."""
    jpype = sys.modules.get("jpype")
    if jpype is None or not jpype.isJVMStarted():
        return
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and any(
            t.name.startswith(("block-", "cancel-", "login-")) for t in threading.enumerate()):
        time.sleep(0.1)
    jpype.JClass("org.jpype.ref.JPypeReferenceQueue").getInstance().stop()
