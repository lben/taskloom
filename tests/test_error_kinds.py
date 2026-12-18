"""Errors that can never work are not tried again (RL-5, rows D1-D9 of stage 7a), the block's own Retry still comes
first (RL-10), and until 7b a block that changes something outside is tried again only when nothing was sent (N1).
Through the real `taskloom run --json-events` (as the editor, the scheduler service or a terminal start it), against
servers on this computer started by each test (never the internet): a web API, a mail server, an SSH server and an H2
database. Tries are counted by what those servers saw (requests, messages, commands, logins); for Python Code and its
reusable blocks, by the lines the code writes each time it runs.

What the tests take as given (from docs/promises/reliable-io.yaml and the stage 7a design contract):
- A Loop's "If one fails" is the setting `if_one_fails`, "try it again after the others" with `tries`, `wait` (0: no
  wait, so no clock is needed) and `give_up_after`. A block's own Retry is its `retry` key, as today.
- The Log says "not tried again: <reason>", with the reasons the design gives each kind of error (a status 404:
  "the server answered 404, which another try cannot change"; a failure after something was sent: "it may already
  have happened"; Python Code with its Retry off: "an error in its own Python code (turn on the block's Retry to have
  it tried again)"; a setting that cannot be filled: "its settings are missing or wrong").
- A Gate stands between Taskloom and a server: a connection it drops never reaches the server (nothing was sent), as
  a server that is down or a network that cuts the line before the login; while it is closed, a connection is refused.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections import namedtuple
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml

from conftest import events
from sshserver import PASSWORD as SSH_PASSWORD
from sshserver import free_port
from taskloom.blocks.logic import write_reusable_block
from tests.test_api_request import json_answer, serving

T_MODE = "try it again after the others"
PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy"}
RETRY3 = {"policy": "fixed", "delay": 0, "max_attempts": 3}  # the block's own Retry: 3 attempts, at once
RETRY_LATER = {"policy": "fixed", "delay": "2s", "max_attempts": 2}  # time for the test to act between attempts
OWN_CODE = "an error in its own Python code (turn on the block's Retry to have it tried again)"
SENT = "it may already have happened"
SETTINGS = "its settings are missing or wrong"
MAIL_USER, MAIL_PASSWORD = "reporter", "mail-pass-7"


# --- the Gate in front of a server ------------------------------------------------------------------------------------

def _pump(a: socket.socket, b: socket.socket):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        try:
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class Gate:
    """A door on this computer in front of the server on port `to`: it counts the connections that reach it (`seen`)
    and does to each what `plan` says, in order, then passes the rest on to the server: "drop" closes it at once (the
    server never hears of it), "silent" keeps it open and never answers. `closed`: until open() nothing listens on its
    port, so a connection is refused, as by a server that is down."""

    def __init__(self, to: int, plan=(), closed=False):
        self.to, self.plan, self.seen = to, list(plan), 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        from tests.portlog import note
        note("server", self.port)
        self.held, self.lock, self.done = [], threading.Lock(), threading.Event()
        if not closed:
            self.open()

    def open(self):
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.done.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            conn.settimeout(None)
            with self.lock:
                self.seen += 1
                what = self.plan.pop(0) if self.plan else "pass"
                self.held.append(conn)
            if what == "drop":
                conn.close()
            elif what == "pass":
                server = socket.create_connection(("127.0.0.1", self.to))
                with self.lock:
                    self.held.append(server)
                for a, b in ((conn, server), (server, conn)):
                    threading.Thread(target=_pump, args=(a, b), daemon=True).start()

    def close(self):
        self.done.set()
        self.sock.close()
        with self.lock:
            for s in self.held:
                try:  # (on Linux, close alone leaves a line open while a _pump waits in recv on it)
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass


class Target:
    """The block calling a server, what the server saw (seen(): the tries that reached it) and its Gate (gate.seen:
    the connections that reached the server's door)."""

    def __init__(self, block: dict, seen, gate: Gate):
        self.block, self.seen, self.gate = block, seen, gate


# --- the servers, each behind a Gate ---------------------------------------------------------------------------------

def connections(env, **conns):
    path = env.home / "connections.yaml"
    known = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
    path.write_text(yaml.safe_dump({**known, **conns}, sort_keys=False), encoding="utf-8")


def answers(*statuses, first_after=0.0):
    """A web API's answer: the n-th request gets statuses[n] (the first after `first_after` seconds), the rest 200."""
    told, lock = list(statuses), threading.Lock()

    def answer(got):
        with lock:
            status, first = (told.pop(0) if told else 200), not answer.calls
            answer.calls += 1
        if first and first_after:
            time.sleep(first_after)
        return json_answer({"status": status}, status)

    answer.calls = 0
    return answer


@contextmanager
def web(env, plan=(), closed=False, method="GET", answer=None):
    """A web API; the block is an API Request sending `method` to its /orders. Seen: the requests that reached it
    (at any path)."""
    with serving() as api:
        if answer is not None:
            api.answers["/orders"] = answer
        gate = Gate(api.httpd.server_address[1], plan, closed)
        try:
            block = {"type": "servers.api_request",
                     "config": {"method": method, "url": f"http://127.0.0.1:{gate.port}/orders"}}
            from tests.portlog import note
            note("server", api.httpd.server_address[1])
            target = Target(block, lambda: sum(1 for q in api.requests if q["method"] != "CONNECT"), gate)
            target.requests = api.requests
            yield target
        finally:
            gate.close()


@contextmanager
def mail(env, plan=(), closed=False, password=None, refuse_data=None):
    """A mail server, the connection `mail`; with `password` it needs a login (its right password is MAIL_PASSWORD),
    with `refuse_data` it refuses every message with that reply once it has it. Seen: the messages it was given
    (refused or not)."""
    from aiosmtpd.controller import Controller
    from aiosmtpd.smtp import AuthResult

    seen = {"messages": 0}

    def authenticate(server, session, envelope, mechanism, data):
        return AuthResult(success=(data.login, data.password) == (MAIL_USER.encode(), MAIL_PASSWORD.encode()),
                          handled=False)

    class Inbox:
        async def handle_DATA(self, server, session, envelope):
            seen["messages"] += 1
            return refuse_data or "250 OK"

    login = dict(authenticator=authenticate, auth_required=True, auth_require_tls=False) if password else {}
    port = free_port()
    controller = Controller(Inbox(), hostname="127.0.0.1", port=port, **login)
    controller.start()
    gate = Gate(port, plan, closed)
    conn = {"kind": "smtp", "host": "127.0.0.1", "port": gate.port, "security": "none",
            "sender": "taskloom@example.com"}
    if password:
        conn.update(username=MAIL_USER, password="secret:mail.password")
        env.set_secret("mail.password", password)
    connections(env, mail=conn)
    try:
        block = {"type": "email.send",
                 "config": {"connection": "mail", "to": ["ana@example.com"], "subject": "Sales", "message": "Hi"}}
        yield Target(block, lambda: seen["messages"], gate)
    finally:
        gate.close()
        controller.stop()


@contextmanager
def ssh(env, server, plan=(), closed=False, command="echo ran >> tries.txt", password=SSH_PASSWORD):
    """The SSH server of the `server` fixture, the connection `appserver`; the block runs `command` there. Seen: the
    commands that ran (each writes a line to tries.txt in the server's home)."""
    gate = Gate(server.port, plan, closed)
    connections(env, appserver={"kind": "ssh", "host": "127.0.0.1", "port": gate.port, "username": "tester",
                                "password": "secret:appserver.password"})
    env.set_secret("appserver.password", password)
    tries = Path(server.home_path) / "tries.txt"
    try:
        block = {"type": "servers.ssh_command", "config": {"connection": "appserver", "command": command}}
        yield Target(block, lambda: len(tries.read_text().splitlines()) if tries.exists() else 0, gate)
    finally:
        gate.close()


def h2_database(h2, name: str) -> str:
    """Make the H2 database `name` (user sa, an empty password), kept while the server runs; its URL's end."""
    where = f"mem:{name};DB_CLOSE_DELAY=-1"
    subprocess.run([str(Path(h2["java_home"]) / "bin" / "java"), "-cp", str(h2["jar"]), "org.h2.tools.Shell",
                    "-url", f"jdbc:h2:tcp://127.0.0.1:{h2['port']}/{where}", "-user", "sa", "-password", "",
                    "-sql", "select 1"], check=True, capture_output=True, timeout=60)
    return where


@contextmanager
def database(env, h2, plan=(), closed=False, sql="select 1 as x", password="", login_timeout=None):
    """The H2 server, the JDBC connection `warehouse` (needs the jdbc_env fixture); the block runs `sql`. Seen: the
    connections (logins) that reached the database."""
    where = h2_database(h2, f"kinds{free_port()}")
    gate = Gate(h2["port"], plan, closed)
    conn = {"kind": "jdbc", "driver": "org.h2.Driver", "url": f"jdbc:h2:tcp://127.0.0.1:{gate.port}/{where}",
            "jars": [Path(h2["jar"]).as_posix()], "properties": {"user": "sa", "password": "secret:warehouse.password"}}
    if login_timeout is not None:
        conn["login_timeout"] = login_timeout
    connections(env, warehouse=conn)
    env.set_secret("warehouse.password", password)
    try:
        block = {"type": "db.run_query", "config": {"connection": "warehouse", "sql": sql}}
        yield Target(block, lambda: gate.seen, gate)
    finally:
        gate.close()


# --- the flows and their runs ----------------------------------------------------------------------------------------

def in_loop(block: dict, tries=3, port="after", **spec) -> tuple[dict, list]:
    """`block` (as step) inside a Loop of one item set to try it again after the others, `tries` tries, no wait."""
    blocks = {
        "go": {"type": "trigger.manual"},
        "make": {"type": "logic.python", "config": {"inputs": [], "code": "output = [1]"}},
        "loop": {"type": "logic.loop", "config": {"at_the_same_time": 1, "if_one_fails": T_MODE, "tries": tries,
                                                  "wait": 0, "give_up_after": "1h"}},
        "step": {**block, **spec, "inside": "loop"},
    }
    return blocks, ["go.start -> make.after", "make.output -> loop.items", f"loop.item -> step.{port}"]


def alone(block: dict, **spec) -> tuple[dict, list]:
    """`block` (as step) on its own after the start."""
    return {"go": {"type": "trigger.manual"}, "step": {**block, **spec}}, ["go.start -> step.after"]


def write_flow(env, flow: tuple[dict, list], params=None, local_blocks=None) -> Path:
    blocks, edges = flow
    data = {**({"params": params} if params else {}), **({"local_blocks": local_blocks} if local_blocks else {}),
            "blocks": blocks, "edges": edges}
    path = env.root / "flow.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


Run = namedtuple("Run", "code events log stderr")


def _no_proxies(env):
    """No proxy of this computer's: a request to the test's server goes straight to it."""
    env.env = {k: v for k, v in env.env.items() if k.lower() not in PROXY_VARIABLES}


def _ran(code: int, stdout: str, stderr: str) -> Run:
    evs = events(stdout)
    return Run(code, evs, [e["message"] for e in evs if e.get("event") == "log"], stderr)


def run(env, flow: Path, timeout=90) -> Run:
    """`taskloom run FLOW --json-events`: its exit code, its events, its Log's lines and what it wrote on stderr."""
    _no_proxies(env)
    result = env.taskloom("run", flow, "--json-events", timeout=timeout)
    return _ran(result.returncode, result.stdout, result.stderr)


def run_acting(env, flow: Path, then, timeout=90) -> Run:
    """As run, calling then() once, as soon as the Log shows step's first failure (its Retry then waits 2 s)."""
    _no_proxies(env)
    out, err = env.root / "stdout.txt", env.root / "stderr.txt"
    with open(out, "w", encoding="utf-8") as o, open(err, "w", encoding="utf-8") as e:
        proc = subprocess.Popen([sys.executable, "-m", "taskloom.cli", "run", str(flow), "--json-events"],
                                env=env.env, cwd=env.root, stdout=subprocess.PIPE, stderr=e, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8")
        acted = []

        def read():
            for line in proc.stdout:
                o.write(line)
                if line.startswith("{") and not acted and _failed(json.loads(line)):
                    acted.append(True)
                    then()

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        reader.join(10)
    return _ran(proc.returncode, out.read_text(encoding="utf-8"), err.read_text(encoding="utf-8"))


def _failed(event: dict) -> bool:
    return event.get("block") == "step" and (
        (event.get("event") == "block_finished" and event.get("status") == "failed")
        or (event.get("event") == "log" and event.get("level") in ("ERROR", "RETRY")))


def failed_tries(r: Run, block="step") -> int:
    """How many times `block` ended failed (each try once, whatever its own Retry did inside it)."""
    return sum(1 for e in r.events if e.get("event") == "block_finished" and e.get("block") == block
               and e.get("status") == "failed" and "items" not in e)


def says_not_again(r: Run, reason: str) -> bool:
    return any(f"not tried again: {reason}" in line for line in r.log)


def shown(r: Run) -> str:
    return "\n".join(["Log:", *r.log, "stderr:", r.stderr[-3000:]])


def assert_not_again(r: Run, seen: int, reason: str):
    """Tried once, never again (neither in place nor after the others), and the Log says why."""
    assert seen == 1, f"the server saw {seen} tries, expected 1\n{shown(r)}"
    assert says_not_again(r, reason), f"no Log line says 'not tried again: {reason}'\n{shown(r)}"


def assert_tried_again(r: Run, seen: int, expected: int):
    assert (r.code, seen) == (0, expected), \
        f"exit {r.code}, the server saw {seen} tries, expected {expected}\n{shown(r)}"
    assert not any("not tried again" in line for line in r.log), shown(r)


# --- D1 Run Query ----------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("why, sql, password, reason", [
    ("a query the database refuses as wrong", "selec 1", "", "the database refused the query as wrong"),
    ("a wrong password", "select 1 as x", "not-the-password", "a wrong password or a locked account"),
])
def test_d1_run_query_errors_that_can_never_work_are_tried_once(jdbc_env, h2_server, why, sql, password, reason):
    """D1, D6, D7: neither the block's own Retry (3 attempts) nor the Loop (3 tries) logs in again."""
    with database(jdbc_env, h2_server, sql=sql, password=password) as db:
        r = run(jdbc_env, write_flow(jdbc_env, in_loop(db.block, retry=RETRY3)))
        assert_not_again(r, db.seen(), reason)


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("why, plan, login_timeout", [
    ("the connection is lost before the login", ["drop"], None),
    ("the database does not answer within the login limit", ["silent"], 1),
])
def test_d1_run_query_is_tried_again_after_the_others_when_the_database_cannot_be_reached(jdbc_env, h2_server, why,
                                                                                         plan, login_timeout):
    with database(jdbc_env, h2_server, plan=plan, login_timeout=login_timeout) as db:
        r = run(jdbc_env, write_flow(jdbc_env, in_loop(db.block)), timeout=45)
        assert_tried_again(r, db.seen(), 2)


# --- D2 API Request --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_d2_an_api_answer_from_400_to_499_is_tried_once(env, status):
    """D2, D6, D7: a GET answered 400, 401, 403 or 404 is sent once, own Retry and the Loop's tries notwithstanding."""
    with web(env, answer=answers(*[status] * 9)) as api:
        r = run(env, write_flow(env, in_loop(api.block, retry=RETRY3)))
        assert_not_again(r, api.seen(), f"the server answered {status}, which another try cannot change")


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_d2_an_api_answer_408_429_or_5xx_is_tried_again_after_the_others(env, status):
    with web(env, answer=answers(status)) as api:
        r = run(env, write_flow(env, in_loop(api.block)))
        assert_tried_again(r, api.seen(), 2)


@pytest.mark.invariant("RL-5")
def test_d2_an_api_request_that_ran_past_its_timeout_is_tried_again_after_the_others(env):
    """D2's read timeout: the first request is answered only after 4 s, past the block's Timeout of 1 s."""
    with web(env, answer=answers(200, first_after=4)) as api:
        r = run(env, write_flow(env, in_loop(api.block, timeout="1s")))
        assert_tried_again(r, api.seen(), 2)


# --- D3 SSH command --------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-5")
def test_d3_ssh_authentication_refused_is_tried_once(env, server):
    """D3, D6, D7: a wrong password logs in once; the command never runs."""
    with ssh(env, server, password="not-the-password") as box:
        r = run(env, write_flow(env, in_loop(box.block, retry=RETRY3)))
        assert_not_again(r, box.gate.seen, "a wrong password or key")
        assert box.seen() == 0, shown(r)


@pytest.mark.invariant("RL-5")
def test_d3_ssh_dropped_before_the_command_was_sent_is_tried_again_after_the_others(env, server):
    """D3 and N1: the line is cut before the login; the next try runs the command, once."""
    with ssh(env, server, plan=["drop"]) as box:
        r = run(env, write_flow(env, in_loop(box.block)))
        assert_tried_again(r, box.seen(), 1)
        assert box.gate.seen == 2, shown(r)


# --- D4 and D5 settings, D4 files ------------------------------------------------------------------------------------

@pytest.mark.invariant("RL-5")
def test_d4_copy_files_with_its_source_setting_left_empty_is_tried_once(env):
    """D4: Source is filled from a parameter left empty: a missing setting, which another try cannot change."""
    (env.root / "out").mkdir()
    out = f"{(env.root / 'out').as_posix()}/"
    copy = {"type": "files.copy", "config": {"source": "{{source}}", "destination": out}}
    r = run(env, write_flow(env, in_loop(copy, retry=RETRY3), params={"source": {"type": "text", "value": ""}}))
    assert failed_tries(r) == 1, shown(r)
    assert says_not_again(r, SETTINGS) or says_not_again(r, "a setting is missing"), shown(r)


@contextmanager
def locked(path: Path):
    """`path` cannot be deleted until the unlock this yields is called (on Windows: a program holds it open; elsewhere:
    its folder is read-only)."""
    if sys.platform == "win32":
        handle = open(path, "rb")  # (opened without letting others delete it)
        yield handle.close
        handle.close()
    else:
        os.chmod(path.parent, 0o500)
        try:
            yield lambda: os.chmod(path.parent, 0o700)
        finally:
            os.chmod(path.parent, 0o700)


@pytest.mark.invariant("RL-5")
def test_d4_a_locked_file_is_tried_again(env):
    """D4: Delete Files fails while the file is locked; unlocked during its Retry's wait, its next attempt deletes
    it."""
    folder = env.root / "inbox"
    folder.mkdir()
    report = folder / "report.csv"
    report.write_text("a,b\n1,2\n", encoding="utf-8")
    delete = {"type": "files.delete", "config": {"path": report.as_posix()}}
    with locked(report) as unlock:
        r = run_acting(env, write_flow(env, alone(delete, retry=RETRY_LATER)), unlock)
    assert (r.code, report.exists()) == (0, False), shown(r)


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("kind", ["api", "mail", "ssh", "files"])
def test_d5_a_setting_that_cannot_be_filled_is_tried_once_in_every_block(env, request, kind):
    """D5: a placeholder whose value cannot be written as its format says ({{p:05d}} with a text) fails before the
    block sends anything; neither its own Retry nor the Loop tries it again."""
    filled = "{{p:05d}}"
    params = {"p": {"type": "text", "value": "abc"}}
    if kind == "files":
        block = {"type": "files.copy", "config": {"source": filled, "destination": f"{env.root.as_posix()}/out/"}}
        r = run(env, write_flow(env, in_loop(block, retry=RETRY3), params=params))
        seen = 0
    else:
        server = request.getfixturevalue("server") if kind == "ssh" else None
        with (web(env) if kind == "api" else mail(env) if kind == "mail" else ssh(env, server)) as target:
            block = dict(target.block, config=dict(target.block["config"]))
            key = {"api": "url", "mail": "subject", "ssh": "command"}[kind]
            block["config"][key] = (f"{block['config'][key]}/{filled}" if kind == "api"
                                    else f"echo {filled} >> tries.txt" if kind == "ssh" else filled)
            r = run(env, write_flow(env, in_loop(block, retry=RETRY3), params=params))
            seen = target.seen()
    assert (failed_tries(r), seen) == (1, 0), shown(r)
    assert says_not_again(r, SETTINGS), shown(r)


# --- D6 the block's own Retry alone, D8 a passing error then one that can never work --------------------------------

@pytest.mark.invariant("RL-5")
def test_d6_the_blocks_own_retry_does_not_send_again_an_answer_of_404(env):
    """D6: outside any group, the block's own Retry (3 attempts) sends it once and the Log says why."""
    with web(env, answer=answers(404, 404, 404)) as api:
        r = run(env, write_flow(env, alone(api.block, retry=RETRY3)))
        assert_not_again(r, api.seen(), "the server answered 404, which another try cannot change")


@pytest.mark.invariant("RL-5")
def test_d8_a_passing_error_then_one_that_can_never_work_gives_no_third_try(env):
    """D8: try 1 is answered 500 (tried again), try 2 404 (not tried again): two requests of the three tries."""
    with web(env, answer=answers(500, 404, 404)) as api:
        r = run(env, write_flow(env, in_loop(api.block)))
        assert api.seen() == 2, f"the server saw {api.seen()} requests, expected 2\n{shown(r)}"
        assert says_not_again(r, "the server answered 404, which another try cannot change"), shown(r)


# --- D9 Python Code and the reusable blocks; RL-10 the block's own Retry first --------------------------------------

def counting(path: Path, passes_on_run=None) -> str:
    """Python code that writes a line to `path` each time it runs, then fails (on run `passes_on_run` it works)."""
    code = f"with open({path.as_posix()!r}, 'a') as f:\n    f.write('ran\\n')\n"
    if passes_on_run is None:
        return code + "raise ValueError('the totals do not add up')\n"
    return code + (f"if open({path.as_posix()!r}).read().count('ran') < {passes_on_run}:\n"
                   "    raise ValueError('the totals do not add up yet')\n")


def own_code_block(env, kind: str, code: str) -> tuple[dict, dict | None]:
    """A Python Code block, a copy of a Local block or a Global reusable block running `code` on its input item;
    (the block, the flow's local_blocks)."""
    settings = {"inputs": ["item"], "outputs": [], "use_environment": False, "code": code}
    if kind == "python":
        return {"type": "logic.python", "config": settings}, None
    if kind == "local":
        return {"type": "local.tally"}, {"tally": {"title": "Tally", **settings}}
    write_reusable_block(env.home / "blocks", "Tally", "Adds up the totals.", "item: an item.", settings)
    return {"type": "user.tally"}, None


def lines(path: Path) -> int:
    return len(path.read_text().splitlines()) if path.exists() else 0


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-10")
@pytest.mark.parametrize("kind", ["python", "local", "global"])
@pytest.mark.parametrize("retry_on", [False, True], ids=["retry off", "retry on"])
def test_d9_an_error_in_own_python_code_is_tried_again_after_the_others_only_with_the_blocks_retry_on(env, kind,
                                                                                                    retry_on):
    """D9: Retry off, it runs once and the Log says why; Retry on (2 attempts), it is tried in place and after the
    others: 2 attempts in each of the 3 tries."""
    runs = env.root / "runs.txt"
    block, local_blocks = own_code_block(env, kind, counting(runs))
    retry = {"retry": {"policy": "fixed", "delay": 0, "max_attempts": 2}} if retry_on else {}
    r = run(env, write_flow(env, in_loop(block, port="item", **retry), local_blocks=local_blocks))
    if retry_on:
        assert lines(runs) == 6, f"it ran {lines(runs)} times, expected 6\n{shown(r)}"
        assert not says_not_again(r, OWN_CODE), shown(r)
    else:
        assert lines(runs) == 1, f"it ran {lines(runs)} times, expected 1\n{shown(r)}"
        assert says_not_again(r, OWN_CODE), shown(r)


@pytest.mark.invariant("RL-10")
def test_rl10_the_blocks_own_retry_comes_first_and_an_item_it_saves_never_goes_to_the_back(env):
    """RL-10: the code fails on its first attempt and works on the second, in place: the item worked in its first try,
    never tried again after the others."""
    runs = env.root / "runs.txt"
    block, _ = own_code_block(env, "python", counting(runs, passes_on_run=2))
    r = run(env, write_flow(env, in_loop(block, port="item", retry={"policy": "fixed", "delay": 0, "max_attempts": 2})))
    assert (r.code, lines(runs)) == (0, 2), shown(r)
    assert not any("tried again after the others" in line for line in r.log), shown(r)
    assert failed_tries(r) == 0, shown(r)


# --- N1 blocks that change something outside: tried again only when nothing was sent --------------------------------

@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_n1_an_api_request_that_changes_something_is_not_sent_again_after_a_500(env, method):
    with web(env, method=method, answer=answers(*[500] * 9)) as api:
        r = run(env, write_flow(env, in_loop(api.block, retry=RETRY3)))
        assert_not_again(r, api.seen(), SENT)


@pytest.mark.invariant("RL-5")
@pytest.mark.invariant("RL-13")
@pytest.mark.invariant("RL-16")
def test_n1_a_message_the_mail_server_refused_at_its_end_is_sent_again(env):
    # Row O1 of stage 7b (RL-16: "Send Email is tried again only while the mail server has not yet accepted the
    # message"): refused at the end of the message, it was not accepted, "nothing done", so it is sent again: by its
    # own Retry (3 attempts) in each of the Loop's 3 tries. (7a counted it as may have happened: sent once.)
    with mail(env, refuse_data="451 4.3.0 try again later") as box:
        r = run(env, write_flow(env, in_loop(box.block, retry=RETRY3)))
        assert box.seen() == 9, shown(r)
    assert not says_not_again(r, SENT), shown(r)


@pytest.mark.invariant("RL-5")
def test_n1_send_email_with_a_wrong_password_logs_in_once_and_sends_nothing(env):
    """Logged in on one connection (the mail client may offer the password in more than one way on it)."""
    with mail(env, password="not-the-password") as box:
        r = run(env, write_flow(env, in_loop(box.block, retry=RETRY3)))
        assert_not_again(r, box.gate.seen, "a wrong password or a locked account")
        assert box.seen() == 0, shown(r)


@pytest.mark.invariant("RL-5")
def test_n1_send_email_cut_off_before_the_login_is_tried_again_and_sent_once(env):
    with mail(env, plan=["drop"]) as box:
        r = run(env, write_flow(env, in_loop(box.block)))
        assert_tried_again(r, box.seen(), 1)
        assert box.gate.seen == 2, shown(r)


@pytest.mark.invariant("RL-5")
def test_n1_an_ssh_command_that_failed_on_the_server_is_not_run_again(env, server):
    with ssh(env, server, command="echo ran>> tries.txt && exit 3") as box:  # (&&: /bin/sh and cmd.exe alike)
        r = run(env, write_flow(env, in_loop(box.block, retry=RETRY3)))
        assert_not_again(r, box.seen(), SENT)


@pytest.mark.invariant("RL-5")
def test_n1_a_run_query_that_is_not_a_select_is_not_sent_again_once_the_database_had_it(jdbc_env, h2_server):
    with database(jdbc_env, h2_server, sql="call 1/0") as db:
        r = run(jdbc_env, write_flow(jdbc_env, in_loop(db.block, retry=RETRY3)))
        assert_not_again(r, db.seen(), SENT)


@pytest.mark.invariant("RL-5")
def test_n1_a_run_query_that_is_not_a_select_is_tried_again_when_the_line_was_cut_before_the_login(jdbc_env,
                                                                                                    h2_server):
    with database(jdbc_env, h2_server, plan=["drop"], sql="call 1") as db:
        r = run(jdbc_env, write_flow(jdbc_env, in_loop(db.block)))
        assert_tried_again(r, db.seen(), 2)


@pytest.mark.invariant("RL-5")
@pytest.mark.parametrize("kind", ["api GET", "api POST", "mail", "ssh", "database"])
def test_n1_a_server_that_refused_the_connection_is_tried_again_by_the_blocks_own_retry(env, request, kind):
    """D1, D2, D3 and N1: the connection is refused (nothing was sent); the server is up for the Retry's second
    attempt, which the server is the first to see."""
    if kind == "database":
        env = request.getfixturevalue("jdbc_env")
        target = database(env, request.getfixturevalue("h2_server"), closed=True)
    elif kind == "ssh":
        target = ssh(env, request.getfixturevalue("server"), closed=True)
    elif kind == "mail":
        target = mail(env, closed=True)
    else:
        target = web(env, closed=True, method=kind.split()[1])
    with target as t:
        r = run_acting(env, write_flow(env, alone(t.block, retry=RETRY_LATER)), t.gate.open)
        assert_tried_again(r, t.seen(), 1)
