"""Run Query's Stop, Timeout and login time limit (RL-11, RL-12; rows G1-G7 of stage 7a), against a real H2 database
server and stand-in servers that take a connection and never answer its login.

Whether the database still works on a query is read on its own list of sessions (INFORMATION_SCHEMA.SESSIONS), from
a connection of the test's own: a statement that runs is listed there with its SQL. H2 works on a lazily streamed
result only while its rows are fetched, which that list does not show, so the check is that no session but the
test's own is left in the database: a closed session works on nothing.

Real waits: Stop and Timeout end real queries and a login limit is real time, so these tests take seconds each
(G5 half a minute, for the 30 s a connection has unless changed). Their bounds leave a second or more for the test's
own polling and for a slow computer.
"""

import itertools
import json
import os
import socket
import subprocess
import threading
import time

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
import yaml

from tests.test_parallel_lines import LOAD, MANUAL, SAME_TIME, fed, lines_into, splitter
from tests.test_paths_database import add_connection, block_error, write_flow

STOPPED = "Stop was pressed"  # what Run Query says when Stop ended its query (G6)
TIMED_OUT = "ran past its Timeout"  # and when its Timeout did

# About 2.5 minutes of work for H2 before its one row: a query that runs until it is cancelled.
COUNT = "select count(*) as {mark} from system_range(1, 4000000000) where mod(x, 7) = 3"
# 5000 rows at once, then minutes of work for the next few: a cancel comes while rows are fetched.
STREAM = "select x as {mark} from system_range(1, 4000000000) where x <= 5000 or mod(x, 1000000000) = 0"
# Rows that keep coming, a chunk every few milliseconds, for minutes: Stop comes between two chunks.
ROWS = "select x as {mark} from system_range(1, 100000000)"
LAZY = ";LAZY_QUERY_EXECUTION=TRUE"  # H2 streams the rows as they are fetched, as a database server does


# --- the test's own look at the database ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def java(h2_server):
    """This process's JVM (in-process runs use it too), with H2's driver; JPype."""
    from taskloom import jdbc

    before = os.environ.get("JAVA_HOME")
    jdbc.start_jvm([h2_server["jar"].as_posix()], h2_server["java_home"])
    if before is None:  # (start_jvm sets it for JPype; the programs the tests start find Java by the setting)
        os.environ.pop("JAVA_HOME", None)
    else:
        os.environ["JAVA_HOME"] = before
    import jpype

    jpype.JClass("org.h2.Driver")
    return jpype


class Database:
    """An H2 database of the test's own, and the test's own session in it."""

    def __init__(self, jpype, h2, name: str):
        self.name = name
        self.url = f"jdbc:h2:tcp://localhost:{h2['port']}/mem:{name}"
        self.conn = jpype.JClass("java.sql.DriverManager").getConnection(self.url + ";DB_CLOSE_DELAY=-1", "sa", "")

    def sessions(self) -> list[tuple[int, str | None, str]]:
        """The other sessions in the database: (id, the statement it runs or None, its state)."""
        rs = self.conn.createStatement().executeQuery(
            "select session_id, executing_statement, session_state from information_schema.sessions "
            "where session_id <> session_id()")
        found = []
        while rs.next():
            found.append((int(rs.getInt(1)), rs.getString(2), rs.getString(3)))
        rs.close()
        return found

    def running(self, mark: str) -> bool:
        return any(sql and mark in sql for _, sql, _ in self.sessions())

    def idle(self) -> bool:
        return not self.sessions()

    @staticmethod
    def wait(condition, seconds: float) -> float | None:
        """When condition() was first seen true (time.monotonic()), looking every 0.1 s for `seconds`; None: never."""
        end = time.monotonic() + seconds
        while True:
            now = time.monotonic()
            if condition():
                return now
            if now > end:
                return None
            time.sleep(0.1)

    def close(self):
        """End every other session (a query left running would slow the tests after this one), then its own."""
        for session_id, _, _ in self.sessions():
            for ending in ("abort_session", "cancel_session"):
                try:
                    self.conn.createStatement().execute(f"call {ending}({session_id})")
                    break
                except Exception:  # (a Java SQLException: the other way, or it ended meanwhile)
                    pass
        self.conn.close()


_numbers = itertools.count()


@pytest.fixture
def database(java, h2_server):
    made = []

    def make() -> Database:
        made.append(Database(java, h2_server, f"cancel{next(_numbers)}_{os.getpid()}"))
        return made[-1]

    yield make
    for db in made:
        db.close()


class StandIn:
    """A stand-in database server: it takes TCP connections and never answers, so a login to it never ends."""

    def __init__(self):
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.url = f"jdbc:h2:tcp://127.0.0.1:{self.sock.getsockname()[1]}/mem:never"
        from tests.portlog import note
        note("server", self.sock.getsockname()[1])
        self.logins = []  # when each connection came (time.monotonic())
        self._held = []
        self._open = True
        self._thread = threading.Thread(target=self._take, daemon=True)
        self._thread.start()

    def _take(self):
        while self._open:
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.logins.append(time.monotonic())
            self._held.append(conn)

    def close(self):
        self._open = False
        self._thread.join(2)
        self.sock.close()
        for conn in self._held:  # (a login still waiting then ends)
            conn.close()


@pytest.fixture
def stand_in():
    made = []

    def make() -> StandIn:
        made.append(StandIn())
        return made[-1]

    yield make
    for server in made:
        server.close()


class LateLogin:
    """A way into the real H2 server that holds each connection, so its login, until the test lets them through
    (`through`): a login that ends late. It keeps what the client sends the server, to tell whether a query reached
    the database, and sees when the client closes its first connection (`closed`)."""

    def __init__(self, port: int, database: str):
        self.port = port
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.url = f"jdbc:h2:tcp://127.0.0.1:{self.sock.getsockname()[1]}/mem:{database}"
        self.logins = []  # when each connection came (time.monotonic())
        self.through, self.closed = threading.Event(), threading.Event()
        self._sent, self._lock, self._sockets, self._open = bytearray(), threading.Lock(), [], True
        threading.Thread(target=self._take, daemon=True).start()

    def _take(self):
        while self._open:
            try:
                client, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.logins.append(time.monotonic())
            self._sockets.append(client)
            threading.Thread(target=self._relay, args=(client, len(self.logins) == 1), daemon=True).start()

    def _relay(self, client, first: bool):
        while not self.through.wait(0.1):
            if not self._open:
                return
        server = socket.create_connection(("localhost", self.port))
        self._sockets.append(server)
        threading.Thread(target=self._pump, args=(server, client, False), daemon=True).start()
        self._pump(client, server, True)
        if first:
            self.closed.set()

    def _pump(self, source, sink, keep: bool):
        try:
            while data := source.recv(65536):
                if keep:
                    with self._lock:
                        self._sent += data
                sink.sendall(data)
        except OSError:  # (closed at the other end, or by close())
            pass
        try:
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def sent(self, text: str) -> bool:
        """Whether a client sent `text` to the server (H2 sends a query's SQL as UTF-16)."""
        with self._lock:
            sent = bytes(self._sent)
        return text.encode("utf-16-be") in sent or text.encode("utf-8") in sent

    def close(self):
        self._open = False
        self.sock.close()
        for s in self._sockets:
            s.close()


@pytest.fixture
def late_login(h2_server):
    relay = LateLogin(h2_server["port"], f"late{os.getpid()}")
    yield relay
    relay.close()


# --- runs ----------------------------------------------------------------------------------------------------

class Events:
    """A run's events as they come, with when each came (time.monotonic())."""

    def __init__(self):
        self.seen: list[tuple[float, dict]] = []

    def when(self, match, seconds: float = 0) -> float | None:
        end = time.monotonic() + seconds
        while True:
            hit = next((t for t, e in list(self.seen) if match(e)), None)
            if hit is not None or time.monotonic() > end:
                return hit
            time.sleep(0.05)

    def said(self, block: str = "q") -> str:
        """What the run said about `block`: its Log lines and its error."""
        return "\n".join(str(e.get("message") or e.get("error") or "") for _, e in list(self.seen)
                         if e.get("block") == block)

    def finished(self, block: str) -> dict | None:
        return next((e for _, e in reversed(list(self.seen))
                     if e["event"] == "block_finished" and e.get("block") == block), None)


def started(block):
    return lambda e: e["event"] == "block_started" and e.get("block") == block


def finished(block):
    return lambda e: e["event"] == "block_finished" and e.get("block") == block


def logged(block):
    return lambda e: e["event"] == "log" and e.get("block") == block


class InProcess(Events):
    """A run by the engine's public run (run_flow), in this process, in a thread of its own; setting `cancel` is
    Stop."""

    def __init__(self, env, path, cancel: threading.Event | None = None):
        super().__init__()
        from taskloom.config import Home
        from taskloom.engine import run_flow
        from taskloom.flow import load_flow
        from taskloom.registry import discover

        home = Home(env.home)
        self.result = self.error = None

        def run():
            try:
                self.result = run_flow(load_flow(path), discover(home.blocks_dir), home,
                                       sinks=[lambda e: self.seen.append((time.monotonic(), e))], cancel=cancel)
            except BaseException as e:  # (raised again in the test)
                self.error = e

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def finish(self, seconds: float):
        self.thread.join(seconds)
        if self.thread.is_alive():
            pytest.fail(f"the run was still going after {seconds} s")
        if self.error is not None:
            raise self.error
        return self.result


class Cli(Events):
    """`taskloom run FLOW --json-events --interactive`, as the editor starts a run (and stops it)."""

    def __init__(self, env, path):
        super().__init__()
        self.proc = env.popen("run", path, "--json-events", "--interactive")
        self.errors = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=lambda: self.errors.append(self.proc.stderr.read()), daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            if line.startswith("{"):
                self.seen.append((time.monotonic(), json.loads(line)))

    def stop(self) -> float:
        self.proc.stdin.write('{"cancel": true}\n')  # what the editor's Stop sends
        self.proc.stdin.flush()
        return time.monotonic()

    def finish(self, seconds: float) -> int:
        try:
            return self.proc.wait(seconds)
        except subprocess.TimeoutExpired:
            pytest.fail(f"taskloom run was still going {seconds} s after Stop")

    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()


def results_left(env, run_id: int, block: str = "q") -> list:
    return sorted((env.home / "runs" / str(run_id) / block).rglob("*.parquet"))


def query_block(connection: str, sql: str, **settings) -> dict:
    return {"type": "db.run_query", **settings, "config": {"connection": connection, "sql": sql, "chunk_size": 50}}


# --- G1, G6: Stop and Timeout end the query at the database, and say which -------------------------------------

MOMENTS = ["before the first row", "while rows arrive"]


def wait_until_it_works(db: Database, run: Events, moment: str, mark: str):
    if moment == "before the first row":
        assert db.wait(lambda: db.running(mark), 60) is not None, f"the query never ran: {run.said()}"
    else:
        assert run.when(logged("q"), 60) is not None, f"no rows came: {run.said()}"
        time.sleep(1.0)  # (its first 5000 rows all came: H2 works on the next ones, minutes away)
        assert not db.idle(), "the query's session should be in the database"


@pytest.mark.invariant("RL-11")
@pytest.mark.parametrize("moment", MOMENTS)
def test_stop_cancels_the_query_at_the_database_within_10_seconds_and_says_stop(moment, jdbc_env, h2_server,
                                                                                database):
    db = database()
    add_connection(jdbc_env, h2_server, "g1", db.name, "", url=db.url + LAZY)
    sql = (COUNT if moment == "before the first row" else STREAM).format(mark="g1_stopped")
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g1", sql)}})
    run = Cli(jdbc_env, flow)
    try:
        wait_until_it_works(db, run, moment, "g1_stopped")

        stopped = run.stop()
        idle = db.wait(db.idle, 15)

        assert idle is not None and idle - stopped <= 11, \
            f"10 s after Stop the database still works on the query: {db.sessions()}"
        code = run.finish(30)
    finally:
        run.kill()
    assert code == 130
    run_id, status = jdbc_env.last_run()
    assert status == "cancelled"
    assert (run.finished("q") or {}).get("status") == "cancelled"
    assert run.said().count(STOPPED) == 1 and "Timeout" not in run.said(), run.said()  # said once
    assert results_left(jdbc_env, run_id) == []  # a query that did not finish leaves no result


@pytest.mark.invariant("RL-11")
@pytest.mark.invariant("RL-12")
@pytest.mark.parametrize("moment", MOMENTS)
def test_a_timeout_cancels_the_query_at_the_database_within_10_seconds_and_says_timeout(moment, jdbc_env, h2_server,
                                                                                      database):
    db = database()
    add_connection(jdbc_env, h2_server, "g1", db.name, "", url=db.url + LAZY)
    sql = (COUNT if moment == "before the first row" else STREAM).format(mark="g1_timed_out")
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g1", sql, timeout="2s")}})

    run = InProcess(jdbc_env, flow)
    began = run.when(started("q"), 60)
    wait_until_it_works(db, run, moment, "g1_timed_out")
    idle = db.wait(db.idle, 2 + 15)

    assert idle is not None and idle - began <= 2 + 11, \
        f"10 s after its Timeout of 2 s the database still works on the query: {db.sessions()}"
    result = run.finish(30)
    assert result.status == "failed"
    assert TIMED_OUT in run.said() and "was cancelled" in run.said() and STOPPED not in run.said(), run.said()
    assert ("q", "result") not in result.outputs
    assert results_left(jdbc_env, result.run_id) == []


# --- G2: a database that does not answer the cancel ----------------------------------------------------------

def proxy(jpype, real, interface: str, intercept):
    """`real` behind a proxy of the Java `interface`: intercept(method name, call) answers each call; call() passes
    it on to `real`."""
    def invoke(_proxy, method, args):
        def call():
            try:
                return method.invoke(real, args)
            except jpype.JClass("java.lang.reflect.InvocationTargetException") as e:
                raise e.getCause()
        return intercept(str(method.getName()), call)

    handler = jpype.JProxy("java.lang.reflect.InvocationHandler", dict={"invoke": invoke})
    return jpype.JClass("java.lang.reflect.Proxy").newProxyInstance(
        jpype.JClass("java.lang.ClassLoader").getSystemClassLoader(), [jpype.JClass(interface)], handler)


class Deaf:
    """Run Query's first connection, deaf to a cancel as a database that does not answer one: Statement.cancel and
    setQueryTimeout do nothing. Closing it ends its query (the real cancel, then the real close); with `hangs`, only
    once the test lets it (`release`), as H2's own close waits for the query. Later connections are as they are."""

    def __init__(self, jpype, monkeypatch, hangs: bool):
        from taskloom import jdbc

        self.jpype = jpype
        self.connects, self.cancels, self.closes, self.ended = [], [], [], []
        self.release = threading.Event()
        self._runners = []  # the threads that ran a query (each waits on the database inside Java)
        if not hangs:
            self.release.set()
        self._statements = []
        real_connect = jdbc.connect

        def connect(*args, **kwargs):
            self.connects.append(time.monotonic())
            conn = real_connect(*args, **kwargs)
            return self._deaf(conn) if len(self.connects) == 1 else conn

        monkeypatch.setattr(jdbc, "connect", connect)

    def _statement(self, name, call):
        if name == "cancel":
            self.cancels.append(time.monotonic())
            return None
        if name == "setQueryTimeout":
            return None
        if name.startswith("execute"):
            self._runners.append(threading.current_thread())
            try:
                return call()
            finally:
                self.ended.append(time.monotonic())  # the query is gone: it gave its rows, or its error
        return call()

    def _connection(self, name, call):
        interfaces = {"prepareStatement": "java.sql.PreparedStatement", "prepareCall": "java.sql.CallableStatement",
                      "createStatement": "java.sql.Statement"}
        if name in interfaces:
            statement = call()
            self._statements.append(statement)
            return proxy(self.jpype, statement, interfaces[name], self._statement)
        if name in ("close", "abort"):
            self.closes.append(time.monotonic())
            self.release.wait(300)
            for statement in self._statements:
                try:
                    statement.cancel()
                except Exception:  # (a Java SQLException: it was closed already)
                    pass
            return call()
        return call()

    def _deaf(self, conn):
        return proxy(self.jpype, conn, "java.sql.Connection", self._connection)

    def let_go(self, db: Database, seconds: float = 60):
        """Lets its query end (`release`), and waits at most `seconds` until it has (`ended`), the threads that ran it
        are done and the database is idle. A test with `hangs` returns only then: a thread still inside Java when the
        tests' process exits aborts it ("FATAL: exception not rethrown", exit 134), though every test passed."""
        self.release.set()
        db.wait(lambda: len(self.ended) == len(self._runners) and not any(t.is_alive() for t in self._runners)
                and db.idle(), seconds)


def deaf_flow(env, h2, db: Database, mark: str):
    add_connection(env, h2, "g2", db.name, "", url=db.url)
    return write_flow(env, {"blocks": {"q": query_block(
        "g2", COUNT.format(mark=mark), timeout="1s", retry={"policy": "fixed", "delay": 0, "max_attempts": 2})}})


@pytest.mark.invariant("RL-11")
def test_a_query_whose_cancel_is_not_answered_has_its_connection_closed_before_the_block_is_tried_again(
        jdbc_env, h2_server, database, java, monkeypatch):
    db = database()
    deaf = Deaf(java, monkeypatch, hangs=False)
    flow = deaf_flow(jdbc_env, h2_server, db, "g2_unanswered")

    run = InProcess(jdbc_env, flow)
    assert db.wait(lambda: db.running("g2_unanswered"), 60) is not None, f"the query never ran: {run.said()}"
    result = run.finish(90)

    assert len(deaf.connects) < 2 or (deaf.ended and deaf.connects[1] >= deaf.ended[0]), \
        "a new try started while the first query was still running"
    assert deaf.cancels, "the query was never cancelled"
    assert deaf.closes and deaf.closes[0] - deaf.cancels[0] <= 11, \
        "10 s after a cancel the database did not answer, its connection should be closed"
    assert len(deaf.connects) == 2  # tried again (Retry: 2 tries) once the first query was gone
    assert result.status == "failed" and TIMED_OUT in block_error(jdbc_env), block_error(jdbc_env)


@pytest.mark.invariant("RL-11")
def test_a_query_that_neither_a_cancel_nor_closing_ends_is_not_tried_again(jdbc_env, h2_server, database, java,
                                                                          monkeypatch):
    db = database()
    deaf = Deaf(java, monkeypatch, hangs=True)
    flow = deaf_flow(jdbc_env, h2_server, db, "g2_still_running")
    try:
        run = InProcess(jdbc_env, flow)
        assert db.wait(lambda: db.running("g2_still_running"), 60) is not None, f"the query never ran: {run.said()}"
        result = run.finish(90)

        assert len(deaf.connects) == 1, "a new try started while the old query may still be running"
        assert db.running("g2_still_running")  # (it does: the stand-in for such a database)
        assert deaf.cancels and deaf.closes  # it was cancelled, then its connection closed: neither ended it
        assert result.status == "failed"
        assert "may still be running" in block_error(jdbc_env), block_error(jdbc_env)
    finally:
        deaf.let_go(db)


# --- G6: Stop is said even when the database answers the cancel late ------------------------------------------

@pytest.mark.invariant("RL-11")
def test_the_log_says_stop_was_pressed_even_when_the_database_answers_the_cancel_only_after_the_run_ended(
        jdbc_env, h2_server, database, java, monkeypatch):
    """G6: Stop while the query runs. The database ends the query at once, but its answer to the cancel comes only
    after the run ended (as from a slow server or network). The block's Log, as the run ends, says Stop was pressed
    (nothing told after the end reaches it)."""
    from taskloom import jdbc

    db = database()
    add_connection(jdbc_env, h2_server, "g6", db.name, "", url=db.url + LAZY)
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g6", COUNT.format(mark="g6_late_answer"))}})
    run, cancels = None, []

    def statement(name, call):
        if name != "cancel":
            return call()
        cancels.append(time.monotonic())
        try:
            return call()  # the query ends
        finally:  # the answer comes once the run ended
            run.when(lambda e: e["event"] == "run_finished", 60)

    def connection(name, call):
        if name == "prepareStatement":
            return proxy(java, call(), "java.sql.PreparedStatement", statement)
        return call()

    real_connect = jdbc.connect
    monkeypatch.setattr(jdbc, "connect", lambda *args, **kwargs: proxy(
        java, real_connect(*args, **kwargs), "java.sql.Connection", connection))
    stop = threading.Event()
    run = InProcess(jdbc_env, flow, cancel=stop)
    assert db.wait(lambda: db.running("g6_late_answer"), 60) is not None, f"the query never ran: {run.said()}"

    stop.set()
    result = run.finish(60)

    assert cancels, "the query was never cancelled"
    assert result.status == "cancelled" and (run.finished("q") or {}).get("status") == "cancelled", run.said()
    assert STOPPED in run.said(), run.said()


@pytest.mark.invariant("RL-11")
def test_the_log_says_stop_was_pressed_before_the_block_ends_when_neither_a_cancel_nor_closing_ends_the_query(
        jdbc_env, h2_server, database, java, monkeypatch):
    """G6: Stop while a query runs that neither a cancel nor closing its connection ends: the query's own thread
    cannot end in time to say it, so the thread that cancels it says it, before the block ends."""
    db = database()
    deaf = Deaf(java, monkeypatch, hangs=True)
    add_connection(jdbc_env, h2_server, "g6", db.name, "", url=db.url)
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g6", COUNT.format(mark="g6_unanswered"))}})
    stop = threading.Event()
    try:
        run = InProcess(jdbc_env, flow, cancel=stop)
        assert db.wait(lambda: db.running("g6_unanswered"), 60) is not None, f"the query never ran: {run.said()}"
        stop.set()
        result = run.finish(60)
        said = run.said()  # as the run ends, before the query is let go

        assert db.running("g6_unanswered")  # (it does: the stand-in for such a database)
        assert result.status == "cancelled" and said.count(STOPPED) == 1, said
    finally:
        deaf.let_go(db)


# --- G6: Stop is said even when rows still stream in ------------------------------------------------------------

@pytest.mark.invariant("RL-11")
def test_the_log_says_stop_was_pressed_when_stop_comes_while_rows_still_stream_in(jdbc_env, h2_server, database):
    """G6: Stop while rows still stream in, 50 at a time, a chunk every few milliseconds: the query's own thread
    finds out between two chunks, sooner than the query is cancelled at the database. The query ends there as on any
    Stop, and the block's Log says Stop was pressed (not its Timeout)."""
    db = database()
    add_connection(jdbc_env, h2_server, "g6", db.name, "", url=db.url + LAZY)
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g6", ROWS.format(mark="g6_streaming"))}})
    run = Cli(jdbc_env, flow)
    try:
        assert run.when(lambda e: logged("q")(e) and e["message"] == "streamed 5,000 rows to parquet", 60) \
            is not None, f"no rows came: {run.said()}"  # (and minutes of rows to come)

        stopped = run.stop()
        idle = db.wait(db.idle, 15)

        assert idle is not None and idle - stopped <= 11, \
            f"10 s after Stop the database still works on the query: {db.sessions()}"
        code = run.finish(30)
    finally:
        run.kill()
    said = "\n".join(line for line in run.said().splitlines() if not line.startswith("streamed "))
    assert code == 130 and (run.finished("q") or {}).get("status") == "cancelled", said
    assert STOPPED in said and "Timeout" not in said, said


@pytest.mark.invariant("RL-11")
def test_the_log_says_stop_was_pressed_when_stop_comes_with_the_last_row_and_the_query_ends_at_once(
        jdbc_env, h2_server, database, java, monkeypatch):
    """G6: Stop pressed just as the database says the query's rows are all there (the test presses it from that
    answer, in the query's own thread): that thread finds Stop at its next check, the one after the last row, and the
    query ends there, long before the thread that cancels a query looks again (it looks every 0.1 s). The block's Log
    says Stop was pressed, once, the run is cancelled and it leaves no result. Five runs: in one where the cancelling
    thread looked in that instant after all, it is the one that says it."""
    from taskloom import jdbc

    db = database()
    add_connection(jdbc_env, h2_server, "g6", db.name, "", url=db.url)
    sql = "select x as g6_last_row from system_range(1, 100)"  # two chunks of 50
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("g6", sql)}})
    stops = []  # each run's Stop

    def results(name, call):
        answer = call()
        if name == "next" and not answer:  # all its rows are there
            stops[-1].set()
        return answer

    def statement(name, call):
        return proxy(java, call(), "java.sql.ResultSet", results) if name == "executeQuery" else call()

    def connection(name, call):
        return proxy(java, call(), "java.sql.PreparedStatement", statement) if name == "prepareStatement" else call()

    real_connect = jdbc.connect
    monkeypatch.setattr(jdbc, "connect", lambda *args, **kwargs: proxy(
        java, real_connect(*args, **kwargs), "java.sql.Connection", connection))
    for _ in range(5):
        stops.append(threading.Event())
        run = InProcess(jdbc_env, flow, cancel=stops[-1])
        result = run.finish(60)

        said = run.said()
        assert result.status == "cancelled" and (run.finished("q") or {}).get("status") == "cancelled", said
        assert said.count(STOPPED) == 1 and "Timeout" not in said, said
        assert results_left(jdbc_env, result.run_id) == []  # every row came, but Stop was pressed: none is kept


# --- G3, G5: the login time limit ----------------------------------------------------------------------------

@pytest.mark.invariant("RL-12")
def test_a_login_that_never_ends_fails_at_the_connections_login_limit_saying_so_and_may_be_tried_again(
        jdbc_env, h2_server, stand_in):
    server = stand_in()
    add_connection(jdbc_env, h2_server, "slow_db", "never", "", url=server.url, login_timeout=1)
    begun = time.monotonic()
    try:
        test = jdbc_env.taskloom("connection", "test", "slow_db", timeout=45)
    except subprocess.TimeoutExpired:
        pytest.fail("taskloom connection test was still logging in after 45 s; its login limit is 1 s")
    took = time.monotonic() - begun

    assert test.returncode != 0
    assert "could not log in to slow_db within 1 s" in test.stderr, test.stderr
    assert took < 1 + 20  # (and starting Python and Java)

    flow = write_flow(jdbc_env, {"blocks": {"q": query_block(
        "slow_db", "select 1 as one", retry={"policy": "fixed", "delay": 0, "max_attempts": 2})}})
    logins = len(server.logins)
    try:
        run = jdbc_env.taskloom("run", flow, timeout=60)
    except subprocess.TimeoutExpired:
        pytest.fail("taskloom run was still logging in after 60 s; its login limit is 1 s")

    assert run.returncode == 1
    assert "could not log in to slow_db within 1 s" in block_error(jdbc_env), block_error(jdbc_env)
    assert len(server.logins) - logins == 2  # nothing was sent: it may be tried again, and was


@pytest.mark.invariant("RL-12")
def test_the_timeout_cancels_nothing_while_logging_in_the_login_limit_ends_it_saying_so_and_it_is_tried_again(
        jdbc_env, h2_server, stand_in):
    """A login that never ends, its connection's login limit 3 s, and Run Query's Timeout 1 s with its own Retry (2
    attempts). The Timeout is the time limit for the query itself, and no query was sent: the login limit ends each
    attempt, the error says so (not the Timeout), and the block is tried again."""
    server = stand_in()
    add_connection(jdbc_env, h2_server, "slow_db", "never", "", url=server.url, login_timeout=3)
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block(
        "slow_db", "select 1 as one", timeout="1s", retry={"policy": "fixed", "delay": 0, "max_attempts": 2})}})
    try:
        run = jdbc_env.taskloom("run", flow, timeout=60)
    except subprocess.TimeoutExpired:
        pytest.fail("taskloom run was still logging in after 60 s; its login limit is 3 s")

    error = block_error(jdbc_env)
    assert run.returncode == 1
    assert "could not log in to slow_db within 3 s" in error and "its Timeout" not in error, error
    assert len(server.logins) == 2, f"{server.url} saw {server.logins}"


@pytest.mark.invariant("RL-11")
def test_stop_while_logging_in_leaves_neither_a_query_nor_a_session_at_the_database_when_the_login_ends_late(
        jdbc_env, h2_server, late_login):
    """Stop while Run Query logs in, a login the test holds until the run has ended as stopped: once that login ends,
    no query reaches the database, and the connection is closed."""
    add_connection(jdbc_env, h2_server, "late_db", "late", "", url=late_login.url, login_timeout=120)
    flow = write_flow(jdbc_env, {"blocks": {"q": query_block("late_db", "select 1 as late_login_query")}})
    stop = threading.Event()
    run = InProcess(jdbc_env, flow, cancel=stop)
    assert Database.wait(lambda: late_login.logins, 60) is not None, f"it never logged in: {run.said()}"

    stop.set()
    result = run.finish(60)
    assert result.status == "cancelled", run.said()
    late_login.through.set()  # the login ends now
    Database.wait(lambda: late_login.closed.is_set() or late_login.sent("late_login_query"), 60)

    assert not late_login.sent("late_login_query"), "the query reached the database after Stop"
    assert late_login.closed.is_set(), "60 s after its login ended, the connection is neither used nor closed"


@pytest.mark.invariant("RL-12")
def test_two_connections_logging_in_at_once_each_get_their_own_login_limit_30_seconds_unless_set(
        jdbc_env, h2_server, java, stand_in):
    quick, default = stand_in(), stand_in()
    add_connection(jdbc_env, h2_server, "quick_db", "never", "", url=quick.url, login_timeout=2)
    add_connection(jdbc_env, h2_server, "default_db", "never", "", url=default.url)  # no limit set: 30 s
    flow = write_flow(jdbc_env, {"blocks": {
        "manual": MANUAL, "load": LOAD, "split": splitter(SAME_TIME),
        "a": query_block("quick_db", "select 1 as one"), "b": query_block("default_db", "select 1 as one"),
    }, "edges": [*fed(), *lines_into("split", "a", "b", port="after")]})

    run = InProcess(jdbc_env, flow)
    result = run.finish(30 + 30)
    a_began, a_ended = run.when(started("a")), run.when(finished("a"))
    b_began, b_ended = run.when(started("b")), run.when(finished("b"))

    assert "could not log in to quick_db within 2 s" in run.said("a"), run.said("a")
    assert "could not log in to default_db within 30 s" in run.said("b"), run.said("b")
    assert 1 <= a_ended - a_began <= 2 + 8
    assert 30 - 1 <= b_ended - b_began <= 30 + 10  # its own limit, not the other's
    assert quick.logins and default.logins and max(quick.logins[0], default.logins[0]) < a_ended  # at once
    assert result.status == "failed"


# --- G4: the Timeout exactly as the query finishes -----------------------------------------------------------

@pytest.mark.invariant("RL-11")
@pytest.mark.invariant("RL-12")
def test_a_timeout_as_the_query_finishes_gives_all_its_rows_or_the_timeout_never_both_nor_part(
        jdbc_env, h2_server, database):
    db = database()
    add_connection(jdbc_env, h2_server, "g4", db.name, "", url=db.url + LAZY)

    def run(rows: int, timeout: float | None = None):
        settings = {"timeout": f"{round(timeout * 1000)}ms"} if timeout else {}
        block = query_block("g4", f"select x as id from system_range(1, {rows})", **settings)
        block["config"]["chunk_size"] = 10_000
        events = InProcess(jdbc_env, write_flow(jdbc_env, {"blocks": {"q": block}}, f"g4-{next(_numbers)}.yaml"))
        result = events.finish(120)
        return result, events, events.when(finished("q")) - events.when(started("q"))

    result, _, took = run(200_000)  # how fast rows come here, for a query of about 2.5 s
    assert result.status == "success"
    rows = max(20_000, min(30_000_000, round(200_000 * 2.5 / took)))
    result, _, took = run(rows)
    assert result.status == "success"

    seen = []
    for timeout in (0.3 * took, 0.9 * took, 0.97 * took, took, 1.03 * took, 1.1 * took, 3 * took):
        result, events, _ = run(rows, timeout)
        left = results_left(jdbc_env, result.run_id)
        if result.status == "success":
            assert TIMED_OUT not in events.said(), events.said()
            assert len(left) == 1
            ids = pq.read_table(left[0]).column(0)
            assert (len(ids), pc.sum(ids).as_py()) == (rows, rows * (rows + 1) // 2)  # every row, once
            seen.append("all rows")
        else:
            assert result.status == "failed", result.status
            assert left == [], f"a query that ran past its Timeout left a result: {left}"
            assert ("q", "result") not in result.outputs
            assert TIMED_OUT in events.said(), events.said()
            seen.append("Timeout")
    assert {"all rows", "Timeout"} <= set(seen), seen


# --- G7: the login limit in Connections… and Validate ----------------------------------------------------------

def login_limit_field(dialog):
    """The Connections… field labelled "Login time limit (seconds)", or None."""
    from PySide6.QtWidgets import QFormLayout, QLabel

    for label in dialog.findChildren(QLabel):
        if label.text().replace("&", "").startswith("Login time limit"):
            if label.buddy() is not None:
                return label.buddy()
            for form in dialog.findChildren(QFormLayout):
                for row in range(form.rowCount()):
                    item = form.itemAt(row, QFormLayout.LabelRole)
                    if item is not None and item.widget() is label:
                        return form.itemAt(row, QFormLayout.FieldRole).widget()
    return None


@pytest.mark.invariant("RL-12")
def test_the_login_limit_is_set_in_connections_kept_with_the_connection_and_used_by_its_test_and_validate(
        jdbc_env, h2_server, stand_in, win, qtbot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QDialogButtonBox, QPushButton

    from taskloom.editor.dialogs import ConnectionsDialog

    server = stand_in()
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", staticmethod(lambda *a, **k: ("slow_db", True)))
    seen = {}

    def type_into(field, text):
        field.selectAll()
        qtbot.keyClick(field, Qt.Key_Backspace)
        if text:
            qtbot.keyClicks(field, text)

    def save(dialog):
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()

    def choose(dialog, name):
        item = dialog.names.findItems(name, Qt.MatchExactly)[0]
        qtbot.mouseClick(dialog.names.viewport(), Qt.LeftButton, pos=dialog.names.visualItemRect(item).center())

    def new_connection(dialog):
        dialog.show()
        next(b for b in dialog.findChildren(QPushButton) if b.text() == "New…").click()
        dialog.edits["driver"].setText("org.h2.Driver")
        dialog.edits["url"].setText(server.url)
        dialog.edits["jars"].setText(h2_server["jar"].as_posix())
        dialog.edits["username"].setText("sa")
        field = login_limit_field(dialog)
        if field is None:
            return False
        seen["field"] = True
        type_into(field, "2")
        begun = time.monotonic()
        dialog.test_button.click()  # Save and test connection
        qtbot.waitUntil(lambda: dialog.test_button.isEnabled() and "Testing" not in dialog.test_result.text(),
                        timeout=60_000)
        seen["tested"], seen["took"] = dialog.test_result.text(), time.monotonic() - begun
        save(dialog)
        return True

    def reopened(dialog, text):
        dialog.show()
        choose(dialog, "slow_db")
        field = login_limit_field(dialog)
        seen.setdefault("shown", field.text())
        type_into(field, text)
        save(dialog)
        return True

    def connections(edit):
        monkeypatch.setattr(ConnectionsDialog, "exec", edit)
        next(a for a in win.findChildren(QAction) if a.text() == "Connections…").trigger()  # Tools -> Connections…
        return yaml.safe_load((jdbc_env.home / "connections.yaml").read_text())["slow_db"]

    monkeypatch.setattr(ConnectionsDialog, "exec", new_connection)
    next(a for a in win.findChildren(QAction) if a.text() == "Connections…").trigger()  # Tools -> Connections…
    assert seen.get("field"), "Connections… has no field labelled Login time limit (seconds)"
    assert yaml.safe_load((jdbc_env.home / "connections.yaml").read_text())["slow_db"].get("login_timeout") == 2
    assert "could not log in to slow_db within 2 s" in seen["tested"], seen["tested"]
    assert seen["took"] < 2 + 20  # its own limit, not 30 s (and starting Python and Java)

    assert connections(lambda dialog: reopened(dialog, "0")).get("login_timeout") != 0  # 0 is refused
    assert seen["shown"] == "2"  # kept with the connection
    win.message_boxes.clear()  # (the refusal may say why in a box)
    assert connections(lambda dialog: reopened(dialog, "")).get("login_timeout", 30) == 30  # empty: 30 s

    conns = yaml.safe_load((jdbc_env.home / "connections.yaml").read_text())
    conns["slow_db"]["login_timeout"] = 0  # written by hand
    (jdbc_env.home / "connections.yaml").write_text(yaml.safe_dump(conns, sort_keys=False), encoding="utf-8")
    flow = write_flow(jdbc_env, {"blocks": {"start": {"type": "trigger.manual"},
                                            "q": query_block("slow_db", "select 1 as one")},
                                 "edges": ["start.start -> q.after"]})
    win.open_flow(flow)
    win.validate_action.trigger()
    said = [text for _, (_, text) in win.message_boxes] + [win.log.text.toPlainText()]
    win.message_boxes.clear()
    assert any("slow_db" in text and "login" in text.lower() for text in said), said
