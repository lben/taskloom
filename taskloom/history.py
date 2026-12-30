"""Run history in SQLite: runs, block results and per-block logs."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    flow TEXT NOT NULL, flow_path TEXT NOT NULL, params TEXT NOT NULL,
    status TEXT NOT NULL, started TEXT NOT NULL, finished TEXT
);
CREATE TABLE IF NOT EXISTS blocks (
    run_id INTEGER NOT NULL, block TEXT NOT NULL, status TEXT NOT NULL,
    started TEXT, finished TEXT, attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT, summary TEXT, tables TEXT, previews TEXT, PRIMARY KEY (run_id, block)
);
CREATE TABLE IF NOT EXISTS logs (
    run_id INTEGER NOT NULL, block TEXT, ts TEXT NOT NULL,
    level TEXT NOT NULL, message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS logs_run ON logs (run_id, block);
CREATE TABLE IF NOT EXISTS block_ids (
    run_id INTEGER NOT NULL, block TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY (run_id, block)
);
CREATE TABLE IF NOT EXISTS keeps (
    flow_path TEXT NOT NULL, block TEXT NOT NULL, keep TEXT, keep_failed INTEGER NOT NULL,
    PRIMARY KEY (flow_path, block)
);
CREATE TABLE IF NOT EXISTS carried_on (run_id INTEGER PRIMARY KEY, carried_on_from INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS carried_on_later ON carried_on (carried_on_from);
"""


RUN_COLUMNS = ("id", "flow", "flow_path", "params", "status", "started", "finished", "started_by")
CRASHED = "crashed: the run process stopped unexpectedly"  # the error of the blocks a run's crash ended (mark_crashed)
HOLE_CHARS = 60  # how much of what came into a hole of a block, or went out of it, Run history shows


def run_label(run_id: int, started: str | None) -> str:
    """'run #12 · 2026-10-15 14:03:22': a run's number and when it started."""
    return f"run #{run_id}" + (f" · {started.replace('T', ' ')[:19]}" if started else "")


def hole_line(hole: str, text: str) -> str:
    """'note: First line Second line': what came into a hole of a block, or went out of it, as Run history shows it: on
    one line, and over HOLE_CHARS characters its first ones and "…"."""
    line = " ".join(text.split(maxsplit=HOLE_CHARS))  # (that many words are more than that many characters)
    return f"{hole}: {line if len(line) <= HOLE_CHARS else line[:HOLE_CHARS] + '…'}"


def _outputs_from(summary: str | None, status: str) -> str:
    """The lines (hole_line) of what a block gave in a run of before the history kept them: from the summary it has of
    them, "rows: 3 rows × 2 columns; note: 'Prices of March'" (of a skipped block, that says why)."""
    if not summary or status != "success":
        return ""
    lines = [hole_line(*part.partition(": ")[::2]) for part in re.split(r"; (?=\w+: )", summary)]
    return "\n".join(re.sub(r": (?=[\d,]+ rows × [\d,]+ columns$)", ": table, ", line) for line in lines)


def connect(path: Path) -> sqlite3.Connection:
    """Several runs, the scheduler and the editor share one history file: wait for your turn
    (up to 30 s) instead of failing with "database is locked"."""
    db = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
    if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
        try:
            db.execute("PRAGMA journal_mode=WAL")  # needs the file to itself, so only once
        except sqlite3.OperationalError as e:
            # Another connection is using the file, and the busy timeout does not wait for that: a later open
            # switches it (and this connection follows then).
            if e.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
    return db

# Each block's row with its run's, and the id its results are kept by there (its name, unless block_ids has another).
BLOCKS_OF_RUNS = ("blocks b JOIN runs r ON r.id = b.run_id "
                  "LEFT JOIN block_ids i ON i.run_id = b.run_id AND i.block = b.block")
KEPT_BY = "COALESCE(i.id, b.block)"


class History:
    """Thread-safe: blocks log from worker threads."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = connect(path)
        self._db.executescript(SCHEMA)
        columns = {table: {row[1] for row in self._db.execute(f"PRAGMA table_info({table})")}
                   for table in ("runs", "logs", "blocks")}
        # A history file from before runs recorded their process, what started them, the start blocks they count
        # for, the version of the flow file they ran, when they began, for which schedule the scheduler service started
        # them, where they were started from, before log lines said how the Log shows them, before blocks kept the query
        # they sent, or how a block inside a Loop ended over its items, or before a run said which blocks take part in
        # it and what each does while it runs, before a block noted where its tables' line goes among the run's log
        # lines, or before it kept what came into its holes and went out of them: it gets the column (a run from before
        # has no version, nor where it was started from, nor those: NULL).
        for table, name, kind in (("runs", "pid", "INTEGER"), ("runs", "started_by", "TEXT NOT NULL DEFAULT ''"),
                                  ("runs", "counts_for", "TEXT NOT NULL DEFAULT ''"), ("runs", "version", "TEXT"),
                                  ("runs", "began", "REAL"), ("runs", "schedule", "TEXT"),
                                  ("runs", "started_from", "TEXT"),
                                  ("logs", "show", "TEXT"), ("blocks", "query", "TEXT"), ("blocks", "items", "TEXT"),
                                  ("runs", "blocks", "TEXT NOT NULL DEFAULT ''"), ("blocks", "doing", "TEXT"),
                                  ("blocks", "said", "INTEGER NOT NULL DEFAULT 0"),
                                  ("blocks", "inputs", "TEXT"), ("blocks", "outputs", "TEXT")):
            if name not in columns[table]:
                try:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
                except sqlite3.OperationalError:
                    pass  # another process added it just now
        self._lock = threading.Lock()
        self._doing: dict = {}  # (run, block) -> what the block does now, for the run this process records (see blocks)
        self._said: dict[int, int] = {}  # run -> the place of its last log line, for the run this process records

    def _exec(self, sql, args=(), synced=True):
        """Run one statement: what it writes is in the file as this returns, also if this process is then killed.
        `synced`: also after a power cut. (A thousand log lines at once would wait for the disk a thousand times: they
        are not, and the next statement that is brings those before it onto the disk too.)"""
        # SQLite takes UTF-8 text only: a file name that is not (Linux's bytes, Windows' half pairs) is kept escaped,
        # as the terminal shows it (caf\udce9.csv).
        args = [a.encode("utf-8", "backslashreplace").decode("utf-8") if isinstance(a, str) else a for a in args]
        with self._lock:
            if synced:
                return self._db.execute(sql, args)
            self._db.execute("PRAGMA synchronous=NORMAL")
            try:
                return self._db.execute(sql, args)
            finally:
                self._db.execute("PRAGMA synchronous=FULL")

    def start_run(self, flow: str, flow_path: str, params: dict, ts: str, started_by: str = "",
                  counts_for=(), keeps: dict | None = None, version: str | None = None, schedule: str | None = None,
                  claim=None, carried_on_from: int | None = None, started_from: str | None = None, blocks=(),
                  ids: dict | None = None) -> int:
        """`started_by`: the start blocks that started it ("manual, manual_2"), or "only load" / "from load".
        `counts_for`: the start blocks it counts for. `keeps`: the flow's start blocks, with their Keep runs and
        Always keep failed runs ({block: (keep, keep_failed)}); from now on these decide for all their runs. `blocks`:
        those that take part in it. In these three a block is the id its results are kept by (flow.result_ids);
        everywhere else, what it was called in the run, and `ids` says the id of each whose name differs ({name: id}).
        `version`: the version of the flow file it runs (the Git blob id of the bytes it read). `schedule`: the
        scheduler service started it, for this schedule (e.g. "cron 0 7 * * *"). `carried_on_from`: the earlier run a
        re-run of a block took its inputs from (its folder began as a copy of that run's); kept apart from the runs,
        so that it outlives both (see carried_on). `started_from`: "editor", "terminal" or "schedule". The run records
        itself so, from its own process: with that process (pid) and the moment it began (seconds since 1970, which no
        clock or time zone change alters), by which that process had begun (see launch.run_alive). `claim(db)`, if
        given, is done first, in the same transaction: it may refuse the run by raising, and then nothing is recorded
        (a run the scheduler service started claims its time or its place in the line so: scheduler.claim_time)."""
        with self._lock, self._db:  # (one transaction: all recorded, or nothing)
            self._db.execute("BEGIN IMMEDIATE")
            if claim is not None:
                claim(self._db)
            for block, (kept, failed) in (keeps or {}).items():  # a run is never without its start blocks' keeps
                self._db.execute("INSERT INTO keeps (flow_path, block, keep, keep_failed) VALUES (?, ?, ?, ?) ON "
                                 "CONFLICT (flow_path, block) DO UPDATE SET keep=excluded.keep, "
                                 "keep_failed=excluded.keep_failed", (flow_path, block, kept, failed))
            cur = self._db.execute(
                "INSERT INTO runs (flow, flow_path, params, status, started, pid, started_by, counts_for, version, "
                "began, schedule, started_from, blocks) VALUES (?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (flow, flow_path, json.dumps(params, default=str, ensure_ascii=False), ts, os.getpid(), started_by,
                 ", ".join(counts_for), version, time.time(), schedule, started_from, ", ".join(blocks)),
            )
            if carried_on_from is not None:
                self._db.execute("INSERT INTO carried_on (run_id, carried_on_from) VALUES (?, ?)",
                                 (cur.lastrowid, carried_on_from))
            self._db.executemany("INSERT INTO block_ids (run_id, block, id) VALUES (?, ?, ?)",
                                 [(cur.lastrowid, block, kept_by) for block, kept_by in (ids or {}).items()])
        return cur.lastrowid

    def __call__(self, event: dict):
        """Event sink."""
        kind, run_id, ts = event["event"], event["run_id"], event["ts"]
        if kind == "block_started":
            self._exec(
                "INSERT INTO blocks (run_id, block, status, started, attempts, doing, inputs, outputs) "
                "VALUES (?, ?, 'running', ?, ?, ?, ?, '') "
                "ON CONFLICT (run_id, block) DO UPDATE SET status='running', attempts=excluded.attempts, "
                "doing=excluded.doing, inputs=excluded.inputs, outputs=excluded.outputs",
                (run_id, event["block"], ts, event["attempt"], self._now_doing(event), event.get("inputs", "")),
            )
        elif kind == "block_finished":  # (a block inside a Loop: once per item, then over its items, with items)
            doing = self._now_doing(event)
            status = "running" if self._doing[run_id, event["block"]].get("items") else event["status"]
            self._exec(
                "INSERT INTO blocks (run_id, block, status, finished, attempts, error, summary, tables, previews, "
                "items, doing, said, outputs, inputs) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, '')) "
                "ON CONFLICT (run_id, block) DO UPDATE SET status=excluded.status, finished=excluded.finished, "
                "attempts=excluded.attempts, error=excluded.error, summary=excluded.summary, tables=excluded.tables, "
                "previews=excluded.previews, items=excluded.items, doing=excluded.doing, said=excluded.said, "
                "outputs=excluded.outputs, inputs=COALESCE(?, inputs)",  # (None: as when it started)
                (run_id, event["block"], status, ts, event.get("attempts", 0), event.get("error"),
                 event.get("summary"), json.dumps(event.get("tables") or {}), json.dumps(event.get("previews") or {}),
                 json.dumps(event["items"], ensure_ascii=False) if event.get("items") else None, doing,
                 self._said.get(run_id, 0), event.get("outputs", ""), event.get("inputs"), event.get("inputs")),
            )
        elif kind in ("waiting", "progress"):
            self._exec("UPDATE blocks SET doing=? WHERE run_id=? AND block=?",
                       (self._now_doing(event), run_id, event["block"]))
        elif kind == "log":
            self._said[run_id] = self._exec(
                "INSERT INTO logs (run_id, block, ts, level, message, show) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, event.get("block"), ts, event["level"], event["message"], event.get("show")), synced=False,
            ).lastrowid
        elif kind == "query":
            query = {k: event[k] for k in ("title", "sql", "values")}
            self._exec("UPDATE blocks SET query=? WHERE run_id=? AND block=?",
                       (json.dumps(query, ensure_ascii=False), run_id, event["block"]))
        elif kind == "run_finished":
            self._exec("UPDATE runs SET status=?, finished=? WHERE id=?", (event["status"], ts, run_id))

    def _now_doing(self, event: dict) -> str | None:
        """What a block does after an event of it, as its row keeps it (JSON; None: nothing), for an editor that did
        not start the run: see blocks."""
        doing, item = self._doing.setdefault((event["run_id"], event["block"]), {}), event.get("item")
        if event["event"] == "progress":
            doing["progress"] = [event["done"], event["of"], event["running"]]
        elif event["event"] == "waiting":
            doing["until"] = event["until"]
        else:  # (an attempt starts or has ended, of one item of a Loop or of the block)
            others = [i for i in doing.pop("items", ()) if i != item]
            doing.pop("until", None)
            if item:
                doing["items"] = [*others, item] if event["event"] == "block_started" else others
        return json.dumps(doing, ensure_ascii=False) if doing else None

    def keeps(self) -> dict:
        """How each flow file's start blocks keep their runs, as the flow's newest run had it:
        {(flow_path, block): (keep, keep_failed)}."""
        rows = self._exec("SELECT flow_path, block, keep, keep_failed FROM keeps")
        return {(flow_path, block): (keep, bool(failed)) for flow_path, block, keep, failed in rows}

    def finished_runs(self, before: str, flow_paths: list[str]):
        """The finished runs, newest first, that started before `before` or are runs of one of `flow_paths`:
        (id, flow_path, status, started, the start blocks it counts for). One at a time: they can be millions."""
        rows = self._exec("SELECT id, flow_path, status, started, counts_for FROM runs WHERE status != 'running' "
                          f"AND (started < ? OR flow_path IN ({', '.join('?' * len(flow_paths))})) ORDER BY id DESC",
                          (before, *flow_paths))
        for run_id, flow_path, status, started, counts_for in rows:
            yield run_id, flow_path, status, started, counts_for.split(", ") if counts_for else []

    def forget(self, run_id: int):
        """Forget a run, with its block results, values and logs; not which run it carried on from (see carried_on)."""
        self._exec("DELETE FROM logs WHERE run_id=?", (run_id,))
        self._exec("DELETE FROM blocks WHERE run_id=?", (run_id,))
        self._exec("DELETE FROM block_ids WHERE run_id=?", (run_id,))
        self._exec("DELETE FROM runs WHERE id=?", (run_id,))

    # --- reading, for the editor ---------------------------------------------

    def runs(self, flow_path: str | None = None, limit: int = 200) -> list[dict]:
        sql, args = f"SELECT {', '.join(RUN_COLUMNS)} FROM runs", []
        if flow_path is not None:
            sql, args = sql + " WHERE flow_path=?", [flow_path]
        rows = self._exec(sql + " ORDER BY id DESC LIMIT ?", args + [limit])
        return [dict(zip(RUN_COLUMNS, r)) for r in rows]

    def last_run(self, flow_path: str, start: str, after: int = 0, also=()) -> dict | None:
        """The newest finished run of a flow file that counts for the start block with the id `start` (start_run): one
        it started, or a re-run of a block of its line. Only of the runs after run `after`, and the runs `also`."""
        row = self._exec(f"SELECT {', '.join(RUN_COLUMNS)} FROM runs WHERE flow_path=? AND status != 'running' "
                         f"AND instr(', ' || counts_for || ', ', ?) > 0 AND (id > ? OR id IN "
                         f"({', '.join('?' * len(also))})) ORDER BY id DESC LIMIT 1",
                         (flow_path, f", {start}, ", after, *also)).fetchone()
        return dict(zip(RUN_COLUMNS, row)) if row else None

    def block_ids(self, run_id: int) -> dict[str, str]:
        """The blocks of a run whose results are kept by an id other than their name then: {name then: id}."""
        return dict(self._exec("SELECT block, id FROM block_ids WHERE run_id=?", (run_id,)).fetchall())

    def carried_on(self, run_id: int) -> list[int]:
        """The runs that carried on from run `run_id` (see start_run), directly or through other re-runs, newest
        first; not those forgotten since or still going. Run `run_id` and the re-runs in between may be forgotten:
        a result still on the canvas from one of them leads to the runs that hold what it held."""
        rows = self._exec("WITH RECURSIVE later(id) AS (SELECT run_id FROM carried_on WHERE carried_on_from = ? "
                          "UNION SELECT c.run_id FROM carried_on c JOIN later ON c.carried_on_from = later.id) "
                          "SELECT r.id FROM later JOIN runs r ON r.id = later.id WHERE r.status != 'running' "
                          "ORDER BY r.id DESC", (run_id,))
        return [row[0] for row in rows]

    def version(self, run_id: int) -> str | None:
        """The version of the flow file run `run_id` ran (see start_run); None: not known (or no such run)."""
        row = self._exec("SELECT version FROM runs WHERE id=?", (run_id,)).fetchone()
        return row[0] if row else None

    def carried_on_from(self, run_id: int) -> int | None:
        """The run a re-run carried on from (see start_run); None: run `run_id` is not a re-run."""
        row = self._exec("SELECT carried_on_from FROM carried_on WHERE run_id=?", (run_id,)).fetchone()
        return row[0] if row else None

    def version_runs(self, flow_path: str) -> dict[str, dict]:
        """The latest finished run of each version of a flow file (see start_run) it was run with:
        {version: {id, started, finished}}. A run from before runs kept their version is none's."""
        rows = self._exec("SELECT version, id, started, finished FROM runs WHERE flow_path=? AND version IS NOT NULL "
                          "AND status != 'running' ORDER BY id", (flow_path,))
        return {version: {"id": run_id, "started": started, "finished": finished}
                for version, run_id, started, finished in rows}

    def label(self, run_id: int) -> str:
        """'run #12 · 2026-10-15 14:03:22' (when it started), or 'run #12' if it is not known."""
        run = self.run(run_id)
        return run_label(run_id, run["started"] if run else None)

    def ended_last(self, flow_path: str) -> int | None:
        """The run of the flow file that ended last (not always the one that began last): the newest that has ended, by
        the runs' numbers, which only grow; or an earlier one still going when that began, which ended after it. Their
        times say which, unless the clock went back between the two (as summer time ends, an hour comes twice): when the
        newest is stamped as beginning before the earlier one began. Then the newest."""
        row = self._exec(
            "SELECT r.id FROM runs r JOIN runs n ON n.id = (SELECT MAX(id) FROM runs WHERE flow_path=? AND "
            "status != 'running') WHERE r.flow_path=? AND r.status != 'running' AND (r.id = n.id OR r.started <= "
            "n.started AND r.finished > n.started AND r.finished > n.finished) ORDER BY r.id = n.id, r.finished DESC "
            "LIMIT 1", (flow_path, flow_path)).fetchone()
        return row[0] if row else None

    def run(self, run_id: int) -> dict | None:
        row = self._exec(f"SELECT {', '.join(RUN_COLUMNS)} FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(zip(RUN_COLUMNS, row)) if row else None

    def blocks(self, run_id: int) -> dict:
        """Each block's result in a run, by its name then: id (its results are kept by), status, attempts, error,
        summary, tables, previews, finished; a block inside a Loop also items: {ended: e.g. ✓ 4 ✕ 1, last: the tag of
        the last item to end, status: how it ended there}. And doing, what it does while the run goes: until (when a
        Wait block's wait ends), progress (of a Loop's items or a Merger's lines: how many are done, of how many, how
        many run now) and items (those of a Loop that run it now; there, also if empty: its result is that of one item,
        not yet over them all)."""
        rows = self._exec("SELECT block, status, attempts, error, summary, tables, previews, finished, items, doing "
                          "FROM blocks WHERE run_id=?", (run_id,)).fetchall()
        ids = self.block_ids(run_id)
        return {r[0]: {"id": ids.get(r[0], r[0]), "status": r[1], "attempts": r[2], "error": r[3], "summary": r[4],
                       "tables": json.loads(r[5] or "{}"), "previews": json.loads(r[6] or "{}"), "finished": r[7],
                       **({"items": json.loads(r[8])} if r[8] else {}),
                       **({"doing": json.loads(r[9])} if r[9] else {})}
                for r in rows}

    def latest_block_results(self, flow_path: str, after_run_id: int = 0) -> dict:
        """Each block's result in the latest run of the flow file (after run `after_run_id`) it took part in, by the id
        its results are kept by: {id: {run_id, started (the run's), started_by, status, attempts, error, summary,
        tables, previews, finished (when the block finished), block (its name then), id, and a block inside a Loop
        items (see blocks)}}. Runs still going count with the blocks they have finished."""
        return {result["id"]: result for result in self._block_results("r.flow_path=? AND r.id>? ORDER BY r.id",
                                                                       (flow_path, after_run_id))}

    def block_results(self, flow_path: str, kept_by: str, limit: int = 200) -> list[dict]:
        """The results of the block with the id `kept_by` in the runs of the flow file it took part in, newest first:
        as latest_block_results gives them."""
        return self._block_results(f"r.flow_path=? AND {KEPT_BY}=? ORDER BY r.id DESC LIMIT ?",
                                   (flow_path, kept_by, limit))

    def block_runs(self, flow_path: str, kept_by: str, limit: int = 200) -> list[dict]:
        """The runs of the flow file that the block with the id `kept_by` took part in, newest first: the run's id,
        started and started_by; the block's own status, began, finished (None: not yet, or it did not run), attempts
        and error; what came into its holes (inputs) and went out of them (outputs), a line for each (hole_line; "":
        nothing; inputs None: a run from before they were kept); and of a block inside a Loop items (see blocks)."""
        names = ("id", "started", "started_by", "status", "began", "finished", "attempts", "error", "inputs", "outputs")
        rows = self._exec("SELECT r.id, r.started, r.started_by, b.status, b.started, b.finished, b.attempts, b.error, "
                          f"b.inputs, b.outputs, b.items, b.summary FROM {BLOCKS_OF_RUNS} "
                          f"WHERE r.flow_path=? AND {KEPT_BY}=? ORDER BY r.id DESC LIMIT ?",
                          (flow_path, kept_by, limit))
        found = []
        for *row, items, summary in rows:
            run = dict(zip(names, row))
            if items:
                run["items"] = json.loads(items)
            if run["outputs"] is None:
                run["outputs"] = _outputs_from(summary, run["items"]["status"] if items else run["status"])
            found.append(run)
        return found

    def last_success(self, flow_path: str, kept_by: str, before: int) -> dict | None:
        """The result of the block with the id `kept_by` in the latest run of the flow file before run `before` in
        which it succeeded, whatever the run's own status: as block_results gives it (None: there is none)."""
        found = self._block_results(f"r.flow_path=? AND {KEPT_BY}=? AND b.status='success' AND r.id<? ORDER BY r.id "
                                    "DESC LIMIT 1", (flow_path, kept_by, before))
        return found[0] if found else None

    def _block_results(self, where: str, args) -> list[dict]:
        rows = self._exec("SELECT b.block, b.run_id, r.started, r.started_by, b.status, b.attempts, b.error, b.summary, "
                          f"b.tables, b.previews, b.finished, b.items, {KEPT_BY} FROM {BLOCKS_OF_RUNS} "
                          f"WHERE b.status != 'running' AND {where}", args)
        return [{"run_id": r[1], "started": r[2], "started_by": r[3], "status": r[4], "attempts": r[5],
                 "error": r[6], "summary": r[7], "tables": json.loads(r[8] or "{}"),
                 "previews": json.loads(r[9] or "{}"), "finished": r[10], "block": r[0], "id": r[12],
                 **({"items": json.loads(r[11])} if r[11] else {})} for r in rows]

    def queries(self, run_id: int) -> list[dict]:
        """The queries a run's blocks sent, in the order the blocks ran: {block, title (its type's), sql (as sent),
        values (the literal of each ?'s value, in order)}. Empty for a run from before blocks kept them, as for one in
        which no query ran."""
        rows = self._exec("SELECT block, query FROM blocks WHERE run_id=? AND query IS NOT NULL ORDER BY started, rowid",
                          (run_id,))
        return [{"block": block, **json.loads(query)} for block, query in rows]

    def logs(self, run_id: int) -> list[dict]:
        """Each log line of a run: block, ts, level, message and show (how the Log draws it: None, "image" or
        "markdown")."""
        return self._logs(run_id)[0]

    def _logs(self, run_id: int, after: int = 0, limit: int = -1) -> tuple[list[dict], list[int]]:
        """The run's log lines after its line `after` (a place in the file, which only grows as lines are written), at
        most `limit` (-1: all), and the place of each."""
        rows = self._exec("SELECT block, ts, level, message, show, rowid FROM logs WHERE run_id=? AND rowid>? "
                          "ORDER BY rowid LIMIT ?", (run_id, after, limit)).fetchall()
        return [dict(zip(("block", "ts", "level", "message", "show"), r)) for r in rows], [r[-1] for r in rows]

    def look(self, run_id: int, after: int = 0, limit: int = -1) -> tuple[dict | None, dict, list[dict], list[int]]:
        """A run at one moment, also while it goes: the run; its blocks (see blocks), each also with said: the place of
        the last log line the run had written as the block last finished (0: none); its log lines after its line
        `after`, at most `limit`, and the place of each (see _logs)."""
        self._exec("BEGIN")  # (one moment: none of the three knows more than another)
        try:
            said = dict(self._exec("SELECT block, said FROM blocks WHERE run_id=?", (run_id,)).fetchall())
            blocks = {block: {**result, "said": said[block]} for block, result in self.blocks(run_id).items()}
            return self.run(run_id), blocks, *self._logs(run_id, after, limit)
        finally:
            self._exec("COMMIT")

    def now(self) -> tuple[int, dict[int, tuple[int, dict[str, str | None]]]]:
        """Where the history is at one moment, by what only grows (not by a clock, which can go back): the newest run
        (0: none) and, of each run going, the place of its last log line (0: none yet, see _logs) and when each of its
        blocks finished, by its name then (None: not yet)."""
        self._exec("BEGIN")  # (one moment, as look)
        try:
            (newest,) = self._exec("SELECT COALESCE(MAX(id), 0) FROM runs").fetchone()
            going = [run_id for (run_id,) in self._exec("SELECT id FROM runs WHERE status='running'").fetchall()]
            return newest, {run_id: (
                self._exec("SELECT COALESCE(MAX(rowid), 0) FROM logs WHERE run_id=?", (run_id,)).fetchone()[0],
                {block: result["finished"] for block, result in self.blocks(run_id).items()}) for run_id in going}
        finally:
            self._exec("COMMIT")

    def running(self) -> list[dict]:
        """Runs in progress, of any flow, with the process running each (None: from before runs said), the moment it
        began, the start blocks that started it, those it counts for, the schedule it was for, where it was started from
        and the blocks taking part in it (by id, as those it counts for: see start_run), and whether the scheduler
        service started it (it has a schedule)."""
        names = ("id", "flow", "flow_path", "started", "pid", "began", "started_by", "counts_for", "schedule",
                 "started_from", "blocks")
        rows = self._exec(f"SELECT {', '.join(names)} FROM runs WHERE status='running' ORDER BY id")
        runs = [dict(zip(names, r)) for r in rows]
        return [{**run, "scheduled": run["schedule"] is not None,
                 "blocks": run["blocks"].split(", ") if run["blocks"] else []} for run in runs]

    def running_and_waiting(self) -> tuple[list[dict], list[dict], dict[str, str]]:
        """The runs in progress (running); the runs the scheduler service saved until they begin (flow, due and waits:
        see scheduler._Waiting), in their order; and each schedule's newest time handled ({scheduler.schedule_key:
        time}). All as they are at one moment: a run that waited and begins is in the one or in the other."""
        self._exec("BEGIN")
        try:
            made = {name for (name,) in self._exec("SELECT name FROM sqlite_master")}
            waiting = (self._exec("SELECT flow, due, waits FROM waiting_runs ORDER BY id")
                       if "waiting_runs" in made else ())  # (no service has run yet: it makes its tables)
            handled = self._exec("SELECT trigger, last FROM schedule_state") if "schedule_state" in made else ()
            return self.running(), [dict(zip(("flow", "due", "waits"), r)) for r in waiting], dict(handled)
        finally:
            self._exec("COMMIT")

    def mark_crashed(self, run_id: int, ts: str, cancelled: bool = False) -> bool:
        """Record a run whose process died without finishing (e.g. it was killed); `cancelled`: you stopped it, and
        it had to be forced to end. False: its end was recorded already."""
        status, error = ("cancelled", None) if cancelled else ("failed", CRASHED)
        marked = self._exec("UPDATE runs SET status=?, finished=? WHERE id=? AND status='running'",
                            (status, ts, run_id)).rowcount > 0
        self._exec("UPDATE blocks SET status=?, error=? WHERE run_id=? AND status='running'", (status, error, run_id))
        return marked

    def close(self):
        self._db.close()
