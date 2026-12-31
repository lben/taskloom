"""Runs a flow: blocks in topological order, with retries, timeouts, error ports and cancellation; a Splitter's lines
at the same time or one after another; the blocks inside a Loop once per item."""

from __future__ import annotations

import contextlib
import copy
import datetime as dt
import decimal
import functools
import html
import http.cookiejar
import itertools
import json
import os
import pickle
import shutil
import threading
import time
import traceback
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import polars as pl

from . import failkind, relay, rounds
from . import params as P
from .block import AFTER, DONE, all_ports, fields, has_done_output, parse_duration, setting_label
from .flow import (API_REQUEST, AS_FINISHED, AT_ONCE, ERROR_PORT, GIVE_UP_AFTER, IF_ONE_FAILS, INDEX, ITEM, ITEMS, LINES,
                   LOOP, MERGER, ONE_AFTER_ANOTHER, RESULT, RESULTS, RUNS_AGAIN, SPLITTER, TRIES, WAIT, Flow, FlowError,
                   _start_blocks, _taking_part, at_level, block_config, containers, from_inside, line_runs, lines_run,
                   order, per_line, per_line_of, run_clock, splitter_lines, validate)
from .config import REVEALED, Seen, _put_in_place, before_now, kept_runs, runs_kept_since
from .credentials import CredentialError
from .history import History, hole_line
from .registry import for_flow
from .table import Table

# How long a block gets to stop on its own after Stop before it is abandoned: the run ends within 2 s of Stop (RL-8).
STOP_GRACE_SECONDS = 1.5
# How long none of a run's threads may be at work, each waiting for something, before the run cannot go on (_watch):
# well over the 0.1 s within which a waiting thread looks again whether what it waits for has come.
STUCK_SECONDS = 0.5
# Held while a Session's cookie jar is made (and filled from the run a run carries on from): lines running at the same
# time get the same one (_Runner._session_cookies).
_SESSIONS = threading.Lock()


class Cancelled(Exception):
    pass


# Why a block's error is not tried again (_not_again), besides the why of one that can never work (failkind.NEVER).
MAY_HAVE_HAPPENED = "it may already have happened"
OWN_CODE = "an error in its own Python code (turn on the block's Retry to have it tried again)"
OWN_RETRY_MOST = 3600  # the longest a block's own Retry waits for what a server asked (seconds)


def _not_again(cls, retry, error: BaseException, outcome: dict | None, safe: bool) -> str | None:
    """Why `error`, which a block of class `cls` with Retry `retry` failed with, is not tried again
    (in place by its own Retry, or after the others in a group); None when it may be. One that can never work never
    is, even marked safe to repeat; a try that may have happened (its `outcome`, _outcome) is not, unless the block is
    marked safe to repeat (`safe`); one that did nothing or part of its work is. An error in the flow's own Python code
    is tried again after the others only with the block's Retry on: its own Retry, which asks only while attempts
    remain, always is."""
    kind, why = failkind.kind_of(error)
    if kind == failkind.NEVER:
        return why
    if outcome and outcome["outcome"] == failkind.MAY_HAVE and not safe:
        return MAY_HAVE_HAPPENED
    if cls.own_code and retry.max_attempts == 1:
        return OWN_CODE
    return None


def _first_of(said: list[str]) -> str | None:
    """The first of several things that need you, saying how many more there are; None for none."""
    if not said:
        return None
    return said[0] + (f" (and {len(said) - 1} more)" if len(said) > 1 else "")


def _needs_you(outcome: dict) -> str:
    """What a try that may have happened (its `outcome`, _outcome) needs you for: "<what> at 09:02:13"."""
    return f"{outcome['what']} at {dt.datetime.fromisoformat(outcome['at']):%H:%M:%S}"


def _outcome(cls, config: dict, ctx: Context, error: BaseException) -> dict | None:
    """How far the failed (or stopped) try `ctx` of a block of class `cls` run with `config` got (RL-13): None for a
    block that changes nothing outside; else the outcome the block marked on `error` (failkind.outcome_of), or "part
    done" with the steps done so far, or "may have happened" once it began sending, or "nothing done"."""
    if not cls.changes_outside(config):
        return None
    done, sent_at, what = ctx.so_far()
    outcome = failkind.outcome_of(error) or (failkind.PART_DONE if done else
                                             failkind.MAY_HAVE if sent_at else failkind.NOTHING_DONE)
    if outcome == failkind.PART_DONE:
        return redact({"outcome": outcome, "done": done, "said": cls.part_done(done)})
    if outcome == failkind.MAY_HAVE:
        at = (sent_at or ctx._clock.wall()).isoformat(timespec="seconds")
        return {"outcome": outcome, "at": at, "what": what or f"{ctx.block_id} may already have done its work"}
    return {"outcome": outcome}


class Failed(Exception):
    """A failure the block expects, which its message says all about (e.g. no answer was given): told by that
    message alone, without the Python traceback an unexpected error (a bug) keeps. Otherwise an ordinary failure:
    retried, and out the block's error output, which also carries `carried` (e.g. an API Request's status, headers
    and body)."""

    def __init__(self, message: str, **carried):
        super().__init__(message)
        self.carried = carried


def _told(error: BaseException) -> str:
    """A block's error as its failure is told: by its message alone when the block expects it (Failed) or attaches
    its own report (Python Code), otherwise with the kind of error first (e.g. KeyError: 'region')."""
    if isinstance(error, Failed) or getattr(error, "details", None):
        return str(error)
    return f"{type(error).__name__}: {error}"


class SecretStr(str):
    """A string that never shows its value in logs, summaries or run history."""

    def __new__(cls, value):
        REVEALED.add(str.__str__(value))
        return super().__new__(cls, value)

    def __repr__(self):
        return "'***'"


HIDDEN: set[str] = Seen()  # every HiddenStr's value this process has seen


class HiddenStr(SecretStr):
    """A SecretStr that is no password, such as a cookie a server set: shown as *** like a secret, but kept with the
    run's outputs (as a Session's cookies are), so a block after it can be run again."""

    def __new__(cls, value):
        HIDDEN.add(str.__str__(value))
        return str.__new__(cls, value)


_forms: tuple = ((0, 0), [], {}, [])  # the sizes of REVEALED and HIDDEN, and what _seen_forms made for them
URL_SAFE = "!#$%&'()*+,/:;=?@[]~"  # the characters a web address can hold as they are (or encoded)
# Each way HTML writes these characters of a text or an attribute (which can hold < and > as they are).
HTML_WAYS = {"&": ("&amp;",), "<": ("&lt;", "<"), ">": ("&gt;", ">"), '"': ('"', "&quot;", "&#34;"),
             "'": ("'", "&#x27;", "&#39;", "&apos;"), " ": (" ", "&nbsp;"), "\n": ("\n", "<br>", "\n<br>")}


def _in_html(s: str) -> set[str]:
    """`s` in each form that HTML gives it: each character of HTML_WAYS in one of its ways."""
    s = s.replace("\r\n", "\n")
    there = [c for c in HTML_WAYS if c in s]
    return {s.translate(str.maketrans(dict(zip(there, ways))))
            for ways in itertools.product(*map(HTML_WAYS.get, there))}


def _quoted(s: str) -> set[str]:
    """`s` as it is, and as repr() and JSON write it inside a quoted text."""
    return {s, repr(s)[1:-1], repr(s + "'\"")[1:-4], json.dumps(s)[1:-1], json.dumps(s, ensure_ascii=False)[1:-1]}


@functools.cache
def _forms_of_one(s: str) -> set[str]:
    """See forms_of. Kept: secret_forms makes its list again each time a secret is added."""
    from urllib.parse import quote, quote_plus

    ways = {*_quoted(s), quote(s, safe=URL_SAFE)}
    ways = ways.union(*map(_in_html, ways))
    for _ in range(2):  # (a page's text put into a page as words, also into a third one: &lt; is &amp;lt; there)
        again = {html.escape(way) for way in ways}
        ways |= again | {way.replace("\n", "<br>") for way in again}
    return {quote(s, safe=""), quote(s), quote_plus(s)}.union(*map(_quoted, ways))


def _as_printed(s: str) -> set[str]:
    """`s` as it is, and as code prints it: without the line ends at its beginning and end (the Log has none there), so
    a line at a time (\\r\\n is \\n), and so without the spaces at each line's end."""
    bare = s.strip("\r\n")
    lines = bare.splitlines()
    return {s, bare, "\n".join(lines), "\n".join(line.rstrip() for line in lines)}


def forms_of(values) -> list[str]:
    """Each of `values` of 4 characters or more (a shorter one cannot be hidden reliably inside text), also as code
    prints it (_as_printed), as HTML holds it (< as &lt;, or &amp;lt; where a page is shown as words), as repr() and
    JSON write it inside a quoted text (a \\ or quote escaped, ä as \\u00e4; also inside HTML and each other) and
    URL-encoded as a web address holds it (a space as %20 or +, a + or / as it is or encoded); longest first."""
    ways = {way for s in values for way in _as_printed(s) if len(way) >= 4}
    return sorted(set().union(*map(_forms_of_one, ways)), key=len, reverse=True)


def _seen_forms() -> tuple:
    """Of every secret and HiddenStr seen in this process: secret_forms, relay.by_run of them, and several_lines. Made
    again only when one was added (both sets only grow): a Loop whose calls each get a new cookie would otherwise make
    them for every text logged."""
    global _forms
    sizes = (len(REVEALED), len(HIDDEN))  # before reading them: one added meanwhile makes it again next time
    if _forms[0] != sizes:
        forms = forms_of(list(REVEALED | HIDDEN))
        _forms = (sizes, forms, relay.by_run(forms), [form for form in forms if "\n" in form])
    return _forms


def secret_forms() -> list[str]:
    """forms_of every secret and HiddenStr seen in this process."""
    return _seen_forms()[1]


def several_lines() -> list[str]:
    """Those of secret_forms that have several lines (see relay.ready)."""
    return _seen_forms()[3]


def redact(value):
    """Replace every secret seen in this process, wherever it appears (also inside text that code built
    from it, like f"user:{password}", and written escaped, as in a list's repr or in HTML; inside lists, tuples, sets,
    frozensets and a dict's keys and values), before anything is logged, stored or printed."""
    if isinstance(value, str):
        return relay.hide(value, _seen_forms()[2])
    if isinstance(value, dict):
        return {redact(k): redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, tuple):
        return tuple(redact(v) for v in value)
    if isinstance(value, set):
        return {redact(v) for v in value}
    if isinstance(value, frozenset):
        return frozenset(redact(v) for v in value)
    return value


class Context:
    """What a block's run() receives as `ctx`."""

    # When a block whose Timeout is for its query alone (Block.timeout_from_query) sent it (time.monotonic()), as the
    # block sets it: its Timeout counts from then (_Runner._attempt).
    query_sent: float | None = None

    def __init__(self, *, block_id, attempt, params, as_of, functions, workspace, home, emit, run_cancel,
                 attempt_cancel, answers=None, cookies=None, run_id=None, flow_path=None, clock=None,
                 timeout=None, done=(), earlier=(), kept_by=None):
        self.block_id = block_id
        self.kept_by = kept_by or block_id  # the id its results are kept by in the run history (flow.result_ids)
        self.timeout = timeout  # the block's Timeout in seconds, None when it has none (API Request waits so long)
        # The steps the earlier tries of this block (in this item) finished, as ctx.did recorded them: a block that
        # counts its steps (Block.counts_steps) skips them.
        self.done = list(done)
        # The steps its tries did in an earlier run, with what it got then: not skipped, but the targets they wrote are
        # its own (a block that counts its steps may replace them, Overwrite off).
        self.earlier = list(earlier)
        self.on_did = None  # (the engine's) on_did(step) keeps each step on disk as it is done
        # When this try's work began going out (the run's clock's wall time) and what may then have happened: see
        # began_sending. The engine reads them, with this try's steps, through so_far when the try ends (_outcome).
        self.sent_at = self.what = None
        self.on_sending = None  # (the engine's) on_sending(sent_at, what) keeps them on disk as they are set
        self._steps: dict = {}
        self._lock = threading.Lock()
        self._clock = clock or rounds.Clock()  # the run's clock (wait)
        # The run (its number in the run history) and the flow file it runs (as the run history keeps its path).
        self.run_id, self.flow_path = run_id, flow_path
        self.attempt = attempt
        self.params = dict(params)
        # The time this run is for (its now()), with the flow's time zone if it has one: the as_of of runs started
        # from this block.
        self.as_of = as_of
        self.functions = functions  # the expression functions (today(), bdays(), …) for this run
        self.workspace = workspace
        self.home = home
        self._emit = emit
        self._run_cancel = run_cancel
        self._attempt_cancel = attempt_cancel
        self._answers = answers
        # An API Request inside a Session: the Session's cookie jar (http.cookiejar.CookieJar, for urllib's
        # HTTPCookieProcessor), whose cookies its requests send and to which the responses add theirs; else None.
        self.cookies = cookies
        self._saw_stop = False  # it found out it was told to stop (so what it returns may be part of its work)

    def log(self, message: str, level: str = "INFO", show: str | None = None):
        """`show`: how the editor's Log draws the message, "image" (it is a picture's path) or "markdown"."""
        event = {"event": "log", "block": self.block_id, "level": level, "message": str(message)}
        if show is not None:
            event["show"] = show
        self._emit(event)

    def warn(self, message: str):
        self.log(message, "WARNING")

    def sending_query(self, title: str, sql: str, names: list[str], values: dict):
        """Keep in the run history the SQL the block is sending (its :names made ?s by params.to_qmark) and the value
        bound to each ?, in order, as an SQL literal: a secret only as <hidden: secret NAME> (NAME its bind
        parameter's), never its text. For Run history's Copy executed query."""
        bound = [f"<hidden: secret {name}>" if isinstance(value, SecretStr) else P.sql_literal(value)
                 for name in names for value in (values[name] if isinstance(values[name], list) else [values[name]])]
        self._emit({"event": "query", "block": self.block_id, "title": title, "sql": sql, "values": bound})

    def began_sending(self, what: str):
        """Called by a block that may change something outside (Block.changes_outside) at the moment its work starts
        going out: from then on a failed try may have happened, and `what` says what may have (in the block's words).
        Only the first call of a try counts; the engine keeps it on disk at once (on_sending), should the run end before
        the try does. Raises Cancelled after Stop or the block's Timeout, so nothing goes out once the engine has given
        up on the try (it has then already read so_far)."""
        with self._lock:
            self.check_cancelled()
            if self.sent_at is None:
                self.sent_at, self.what = self._clock.wall(), redact(what)
                if self.on_sending is not None:
                    self.on_sending(self.sent_at, self.what)

    def did(self, step: dict):
        """Record one finished step of a block that counts its steps (Block.counts_steps): {"source", "target", "step"},
        step "copied", "moved" or "deleted" (target None). A step with the same source replaces the earlier one. The
        engine keeps it on disk at once (on_did), should the run end before the try does."""
        with self._lock:
            self._steps[step["source"]] = dict(step)
            if self.on_did is not None:
                self.on_did(step)

    def so_far(self) -> tuple[list[dict], dt.datetime | None, str | None]:
        """(the steps done: ctx.done with this try's, when this try began sending, what may have happened)."""
        with self._lock:
            steps = {step["source"]: step for step in self.done}
            steps.update(self._steps)
            return list(steps.values()), self.sent_at, self.what

    def new_path(self, name: str) -> Path:
        """A path inside this attempt's private workspace folder."""
        self.workspace.mkdir(parents=True, exist_ok=True)
        return self.workspace / name

    def connection(self, name: str) -> dict:
        conns = self.home.connections()
        if name not in conns:
            raise failkind.mark(KeyError(f"no connection named '{name}' in connections.yaml"), failkind.NEVER,
                                failkind.MISSING)
        return self.home.resolve_secrets(conns[name])  # (a secret that is not set: a CredentialError, marked so too)

    @property
    def can_ask(self) -> bool:
        """True when someone can answer questions (a manual run from the editor)."""
        return self._answers is not None

    def ask(self, prompt: str, kind: str = "text", options=None, default=None):
        """Ask the person running the flow and wait for the answer (None if they decline). Stopped waiting (the run
        stopped, or the block's Timeout ran out): the Log says why, and the editor closes the question's box."""
        if self._answers is None:
            raise RuntimeError("this run cannot ask questions")
        ask_id = uuid.uuid4().hex
        self._emit({"event": "ask", "block": self.block_id, "ask_id": ask_id, "prompt": prompt,
                    "kind": kind, "options": list(options or []), "default": default})
        try:
            return self._answers.wait(ask_id, self)
        except Cancelled:
            why = "the run was stopped" if self._run_cancel.is_set() else "the block's Timeout ran out"
            self.warn(f"question closed without an answer: {why}")
            self._emit({"event": "ask_closed", "block": self.block_id, "ask_id": ask_id})
            raise

    @property
    def cancel_event(self) -> threading.Event:
        """Set when the whole run is cancelled; pass it to runs started from this block."""
        return self._run_cancel

    @property
    def cancelled(self) -> bool:
        if self._run_cancel.is_set() or self._attempt_cancel.is_set():
            self._saw_stop = True
            return True
        return False

    @property
    def stopped_by(self) -> str | None:
        """Why the block is told to stop: "stop" (Stop was pressed: the run's cancel), "timeout" (its Timeout ran
        out), None while it is not. For a block that ends its work elsewhere (Run Query cancels its query)."""
        if self._run_cancel.is_set():
            return "stop"
        return "timeout" if self._attempt_cancel.is_set() else None

    def check_cancelled(self):
        if self.cancelled:
            raise Cancelled()

    def waiting_until(self, until: dt.datetime | None):
        """Tell the editor this block waits until `until` (local time; None: it no longer waits): it shows the time
        left on the block. Not kept in the run history; `taskloom run` prints nothing for it."""
        self._emit({"event": "waiting", "block": self.block_id,
                    "until": until and until.isoformat(timespec="milliseconds")})

    def wait(self, seconds: float):
        """Sleep on the run's clock, but stop early (raising Cancelled) if the run is cancelled or times out (both set
        the attempt's cancel, see _Runner._attempt)."""
        self.check_cancelled()
        self._clock.wait(self._attempt_cancel, seconds)
        self.check_cancelled()


@dataclass
class RunResult:
    run_id: int
    status: str  # success | failed | cancelled
    outputs: dict  # (block_id, port) -> value


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="milliseconds")


def preview(value) -> str:
    """A readable look at any value: a table's rows (over 10: its first 5, a row of …, its last 5), a text whole, or
    a list/dict as JSON, whole."""
    import json

    import polars as pl

    if isinstance(value, Table):
        total, lazy = value.num_rows, value.scan()
        # Over 10 rows: the first 6 and the last 5, which Polars shows as the first 5, a row of …, the last 5.
        rows = lazy.head(10).collect() if total <= 10 else pl.concat([lazy.head(6).collect(),
                                                                      lazy.slice(total - 5).collect()])
        # Scrub the text cells, then cut them (a cut secret is no longer found).
        rows = rows.with_columns(pl.col(pl.String).map_elements(redact, return_dtype=pl.String))
        with pl.Config(tbl_rows=10, tbl_cols=20, fmt_str_lengths=60, tbl_width_chars=200,
                       tbl_hide_dataframe_shape=True):  # the summary says how many rows it has
            return f"{value.summary()}\n{rows}"
    if isinstance(value, SecretStr):
        return "***"
    if isinstance(value, (dict, list, tuple)):
        return redact(json.dumps(_masked(value), indent=2, default=str, ensure_ascii=False))
    return redact(str(value))


def _masked(value):
    """A copy with every secret, however deeply nested, replaced by ***."""
    if isinstance(value, SecretStr):
        return "***"
    if isinstance(value, dict):
        return {("***" if isinstance(k, SecretStr) else str(k)): _masked(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_masked(v) for v in value]
    return value


def _label(text: str, limit: int, whole: int) -> str:
    """A one-line label of a value: `text` when it fits in `limit` characters; else its start, then how many
    characters the value's whole text (`whole`) has: {'orders': [{'id': 1, … (4,830,112 characters)."""
    return text if len(text) <= limit else f"{text[:limit]}… ({whole:,} characters)"


def inline(value, limit: int = 300) -> str:
    """A value on one line, for error reports; shortened, it says how many characters its whole text has."""
    text = preview(value)
    return _label(" ".join(text.split()), limit, len(text))


def finished_text(event: dict) -> str:
    """A finished block's line (after its name): its status, its summary or error, and the full path of the file
    of each table it produced, to copy. A block inside a Loop, over its items: how they ended (✓ 4 ✕ 1), then that
    for the last item to end."""
    detail = event.get("summary") or event.get("error")
    items = event.get("items")
    status = f"{items['ended']} · the last, {items['last']}: {items['status']}" if items else event["status"]
    return " · ".join([status, *([detail] if detail else []), *(event.get("tables") or {}).values()])


def _summary(produced: dict, previews: dict) -> str:
    """A finished block's outputs on one line. `previews`: each output's whole text, already made for the event (a
    shortened value says how many characters that has)."""
    parts = []
    for port, value in produced.items():
        text = value.summary() if isinstance(value, Table) else redact(repr(value))  # scrub, then cut
        parts.append(f"{port}: {_label(text, 200, len(previews[port]))}")
    return "; ".join(parts)


def _hole_lines(values: dict, texts: dict | None = None) -> str:
    """What came into a block's input holes, or went out of its output holes ({hole: value}), as Run history shows it: a
    line for each (hole_line), but `after` and `done`, which only set the order. `texts`: each value's whole text
    (preview), if already made; its secrets are scrubbed before the line is cut (a cut secret is no longer found)."""
    def said(hole: str, value) -> str:
        if value is None:
            return "nothing"
        if isinstance(value, Table):
            return f"table, {value.summary()}"
        return texts[hole] if texts else preview(value)
    return "\n".join(hole_line(hole, said(hole, value)) for hole, value in values.items() if hole not in (AFTER, DONE))


def run_flow(flow: Flow, registry, home, overrides: dict | None = None, sinks=(), cancel: threading.Event | None = None,
             answers=None, as_of: dt.datetime | None = None, trigger: str | None = None,
             only: str | None = None, inputs_from: int | None = None, given: dict | None = None,
             run_from: str | None = None, before_start=None, scheduled: str | None = None, claim=None,
             clock=None, all_items: bool = False, repeat: bool | None = None,
             started_from: str | None = None) -> RunResult:
    """Run a flow. `answers` (with a wait(ask_id, ctx) method) lets blocks ask the user questions.

    `trigger` is the Schedule block that started a scheduled run; None means a manual run.
    `only` runs just that block: with the inputs it got in run `inputs_from`, and the ones in
    `given` ({input: Python expression}; empty means no value) instead.
    `run_from` runs that block (with the inputs it got in run `inputs_from`) and every block after it;
    the blocks before them are not run again: what they held in run `inputs_from` is used.
    `before_start` is called once the flow is loaded and checked, just before its run is recorded and begins
    (`taskloom run --start-at` waits there for its time). `scheduled`: the schedule the scheduler service started it for;
    `claim(db)`, done as its run is recorded, may refuse it (its run history says both: see History.start_run).
    `registry`: the blocks folder's (discover); the flow's own Local blocks come from the flow itself (for_flow).
    `clock`: the run's clock (rounds.Clock; None: the real one): the waits of a Loop's, a Splitter's or a Merger's
    rounds, of a block's own Retry and of ctx.wait are on it.
    `all_items`: running from a Loop (or only it), every item runs again; otherwise it carries on (RL-17): the items
    that succeeded in run `inputs_from` keep their results, the others run, each from the block where it stopped there
    (running only a Loop whose items all succeeded there, every item runs again: runs_all_again).
    `repeat`: what a run by hand does with what may already have happened in run `inputs_from` (_by_hand).
    `started_from`: "editor", "terminal" or "schedule", as its run history says it (None: not said).
    """
    registry = for_flow(registry, flow.local_blocks)
    fired = _fired_triggers(flow, registry, trigger)
    part = run_part(flow, registry, trigger, only, run_from)
    # A problem of a block taking no part in it does not stop it: its Log warns about it.
    errors, warnings = validate(flow, registry, home, part, values=True)  # (names every stored value missing too)
    if errors:
        raise FlowError(errors)
    now, funcs = run_clock(flow, home, as_of)
    values = P.resolve(flow.params, overrides or {}, funcs)
    texts = dict(given or {})  # as you typed them: shown again next time, and read again then
    start = only or run_from
    all_items = all_items or inputs_from is not None and runs_all_again(
        flow, run_folder(home, inputs_from, flow.result_ids()), only)
    left = _by_hand(flow, registry, home, only, run_from, inputs_from, all_items, repeat)
    # Running from a block, or only a Loop (it runs the blocks inside it), the blocks that run take what the blocks
    # before them, which do not run again, held in run inputs_from.
    takes_before = bool(run_from or (only and part - {only}))
    if start is not None:  # refuse before a run is recorded
        given = _evaluate_inputs(texts, values)
        _only_inputs(flow, registry, home, start, inputs_from, given, texts, values)
        if takes_before:
            _from_before(flow, registry, home, part, inputs_from, start)
    started_by = (f"only {only}" if only else f"from {run_from}" if run_from
                  else ", ".join(b for b in flow.blocks if b in fired))
    # The start blocks it counts for (a re-run: those whose lines hold its block), and how the flow's start blocks
    # keep their runs.
    ids = flow.result_ids()
    counts_for = ([ids[b] for b, line in lines(flow, registry).items() if start in line] if start is not None
                  else [ids[b] for b in flow.blocks if b in fired])
    keeps = {ids[b]: (flow.blocks[b].config.get("keep"), bool(flow.blocks[b].config.get("keep_failed")))
             for b in flow.blocks if b in _start_blocks(flow, registry)}
    taking_part = [ids[b] for b in sorted(part)]
    ids = {b: kept_by for b, kept_by in ids.items() if kept_by != b}
    cancel = cancel or threading.Event()
    if before_start is not None:
        before_start()

    history = History(home.history_db)
    recorded = json.loads(json.dumps(redact(values), default=str))  # (its Log starts with them, also read from there)
    run_id = history.start_run(flow.name, str(flow.path), recorded, _now(), started_by, counts_for, keeps,
                               flow.version, scheduled, claim, inputs_from, started_from=started_from,
                               blocks=taking_part, ids=ids)
    all_sinks = (history, *sinks)
    running: dict = {}  # block -> attempt, for the blocks started and not finished
    # Lines run at the same time tell their events one at a time, each whole and in the order they happen.
    telling, told_end = threading.Lock(), []

    def emit(event: dict):
        with telling:
            if told_end:  # (a line still going as the run ended, e.g. on a second Ctrl+C)
                return
            event = redact({"event": event.pop("event"), "run_id": run_id, "ts": _now(), **event})
            if event["event"] == "block_started":
                running[event["block"]] = event["attempt"]
            for sink in all_sinks:
                sink(event)
            if event["event"] == "block_finished":  # once every sink has it
                running.pop(event["block"], None)
            if event["event"] == "run_finished":
                told_end.append(True)

    try:
        emit({"event": "run_started", "flow": flow.name, "params": {k: str(v) for k, v in recorded.items()},
              "blocks": sorted(part), "started_by": started_by, "ids": ids})
        for message in registry.warnings + warnings:
            emit({"event": "log", "level": "WARNING", "message": message})
        runner = _Runner(flow, registry, home, values, now, funcs, emit, cancel, home.runs_dir / str(run_id), answers)
        runner.taking_part, runner.outside, runner.inputs_from = part, set(flow.blocks) - part, inputs_from
        runner.run_id, runner.clock = run_id, clock or rounds.Clock()
        if inputs_from is not None:
            ended = {r["id"]: r["finished"] or "" for r in history.blocks(inputs_from).values()}
            runner.earlier_ends = {b: ended[spec.kept_by] for b, spec in flow.blocks.items() if spec.kept_by in ended}
        try:
            if start is not None:
                chosen = f"; inputs you chose: {', '.join(given)}" if given else ""
                earlier = f", with the inputs it got in {history.label(inputs_from)}" if inputs_from is not None else ""
                what = f"running only {start}" if only else f"running from {start} on (it and the blocks after it)"
                emit({"event": "log", "block": start, "level": "INFO", "message": f"{what}{earlier}{chosen}"})
                if inputs_from is not None:
                    # This run holds everything the run it starts from held (so retrying another block
                    # from it works, and its tables survive that run being cleaned up), then takes its
                    # inputs from that.
                    _carry_over(run_folder(home, inputs_from, flow.result_ids()), runner.workspace, start,
                                _after(flow, registry, start), all_items)
                given = {k: Table.from_frame(v, runner.workspace / start / "inputs" / f"{k}.parquet")
                         if Table.is_frame(v) else v for k, v in given.items()}
                runner.only, runner.run_from, runner.all_items, runner.left = only, run_from, all_items, left
                source = run_id if inputs_from is not None else None
                runner.only_inputs, runner.only_typed, runner.only_came = _only_inputs(
                    flow, registry, home, start, source, given, texts, values)
                if takes_before:
                    runner.outputs, runner.blocked, runner.before_unhandled, runner.outside = _from_before(
                        flow, registry, home, part, source, start)
            status = runner.run()
        except BaseException:
            # Never leave the run, or a block of it, recorded as "running" (e.g. a forced second Ctrl+C).
            status = "cancelled" if cancel.is_set() else "failed"
            with telling:
                still = list(running.items())
            for block, attempt in still:
                emit({"event": "block_finished", "block": block, "status": status, "attempts": attempt})
            emit({"event": "run_finished", "status": status})
            raise
        emit({"event": "run_finished", "status": status})
        _apply_retention(home, history)
    finally:
        history.close()
    return RunResult(run_id, status, runner.outputs)


REPEAT_FLAGS = ("check whether it happened first, then add --repeat to do it again, or --no-repeat to leave it and run "
                "the rest")


def _by_hand(flow: Flow, registry, home, only: str | None, run_from: str | None, inputs_from: int | None,
             all_items: bool, repeat: bool | None) -> list[dict]:
    """What a run by hand (run_flow's arguments) refuses before it is recorded: running a block inside a Loop, or one a
    Merger runs once per line, on its own; doing again what may already have happened in run `inputs_from` (may_repeat,
    RL-15) without `repeat` saying whether to. Returns what it leaves as it was (`repeat` False), needing you."""
    start = only or run_from
    if start in flow.blocks and (around := containers(flow, start)):
        raise ValueError(f"{start} is inside the loop {around[-1]}: running a block inside a loop on its own is not "
                         f"offered yet; run from {around[-1]} instead (it runs again the items that failed or did not "
                         "run)")
    if start in flow.blocks and (merger := per_line_of(per_line(flow, registry), start)):
        raise ValueError(f"{start} runs once per line of the Merger {merger} (each line as it finishes): running it "
                         f"on its own is not offered yet; run from {merger} instead (it runs again the lines' runs "
                         "that failed or did not run)")
    if start is None or inputs_from is None or repeat:
        return []
    found = may_repeat(flow, registry, run_folder(home, inputs_from, flow.result_ids()), only=only,
                       run_from=run_from, all_items=all_items)
    if found and repeat is None:
        raise ValueError("\n".join([f"run #{inputs_from} has what may already have happened, and this run would do it "
                                    "again:", *(f"  {_where(flow, e)}: {e['what']} at "
                                                f"{dt.datetime.fromisoformat(e['at']):%H:%M}" for e in found),
                                    REPEAT_FLAGS]))
    return found


def _where(flow: Flow, entry: dict) -> str:
    """Where an outcome (outcomes) is, as a run by hand names it: "send", "item 3, send" in a Loop, "line north, send"
    in a Splitter's line or a Merger's run for a line."""
    group, block = entry["group"], entry["block"]
    if group is None:
        line = next((first for its in splitter_lines(flow).values() for first, blocks in reversed(its)
                     if block in blocks), None)
        return block if line is None else f"line {line}, {block}"
    if flow.blocks[group].type == LOOP:
        return f"item {entry['item']}, {block}"
    names = line_names([f"{e.src}.{e.src_port}" for e in flow.edges if e.dst == group and e.dst_port == LINES])
    return f"line {names[entry['item'] - 1] if entry['item'] <= len(names) else entry['item']}, {block}"


class _Watch:
    """Whether a run can still go on (see _Runner._watch): how many of its threads are at work, that is not waiting
    for a block before theirs, a line's turn, a Loop's items or the lines to end (the one running the flow's own blocks
    to start with), and how often one went back to work; its runners (the flow's own blocks, each item of a Loop
    running)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.busy, self.moves = 1, 0
        self.runners: list = []
        self.over = threading.Event()  # the run has ended
        self.stuck = False  # it could not go on: it fails

    @contextlib.contextmanager
    def idle(self):
        """While the thread waits."""
        with self.lock:
            self.busy -= 1
        try:
            yield
        finally:
            with self.lock:
                self.busy += 1
                self.moves += 1

    def at_work(self, target):
        """`target`, for a thread about to start: it is at work until it ends."""
        with self.lock:
            self.busy += 1

        def counted(*args):
            try:
                target(*args)
            finally:
                with self.lock:
                    self.busy -= 1
        return counted


# Why an item of a group in "try it again after the others" that failed is not tried again, besides a reason the error
# gives (failkind) and "it had its 3 tries".
GAVE_UP_WHY = "the give-up time has come"
STOPPED_WHY = "the run was stopped"
_IN_A_TRY = (rounds.WAITING, rounds.RUNNING, rounds.PAUSED, rounds.READY)


def _listed(words: list[str]) -> str:
    """"1", "1 and 2", "1, 2 and 3"."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


class _Group:
    """The items of a group (a Loop's items, a Splitter's lines, a Merger's each-line runs) as the runner `runner`
    drives them: which try starts when, by the model of their rounds (rounds.Rounds, its If one fails settings from
    `config`), on the run's clock; as each try ends, its Log line (on the group's block), the progress event and the
    item's record, kept with the block's outputs (`records`: {key: (item, status, result, tries)}). Item j (as the
    model numbers them) is the group's item keys[j] (a Loop's item index, a line's index), tagged tags[j] in the Log
    and named names[j] in its lines. A Loop's and a Merger's items run through _Runner._try (`given(key)`: what the
    item's runner gets; `take(key, runner)`: its (item, result) for the record, once a try ended)."""

    def __init__(self, runner, block: str, config: dict, at_once: int | None, noun: str, of: int | None = None,
                 records: list | None = None):
        self.runner, self.block, self.noun, self.of, self.records = runner, block, noun, of, records
        self.mode, self.most, self.give_up = config[IF_ONE_FAILS], config[TRIES], parse_duration(config[GIVE_UP_AFTER])
        self.rounds = rounds.Rounds(self.mode, at_once, self.most, parse_duration(config[WAIT]), self.give_up)
        self.clock, self.lock = runner.clock, runner.changed
        self.keys: list = []
        self.tags: list[str] = []
        self.names: list[str] = []
        self.whys: dict = {}  # each key: why its last try failed
        self.needs: dict = {}  # each key whose item needs you: what for ("<what> at 09:02:13")
        self.left: dict = {}  # each key of an item left as it was, not run (--no-repeat: _leave_items): its tries
        self.said_late: set[int] = set()  # the items given up as round 1 ended whose Log line is out (_given_up)
        self.trying: set[int] = set()  # the items in a try (started, not ended)
        self.version = 0  # how many times a try ended or paused
        self.stopping = self.gave_up = False
        # (set by a Loop and a Merger) the items done with no try here (kept from the run it carries on from, a line
        # with no run), and the blocks each try runs
        self.other: int
        self.part: set
        self.tried: dict = {}  # each item's runner of its last try: a new try resumes from it (_Runner._resume)
        self.began: dict = {}  # each key whose item goes on from an earlier run: what it was made of there (MADE)
        self.tally: dict = {}  # each block's ends over the items (_Runner._tell_items)
        self.given = self.take = self.on_end = None

    def add(self, key, tag: str, name: str) -> int:
        self.keys.append(key)
        self.tags.append(tag)
        self.names.append(name)
        return self.rounds.add()

    def drive(self, launch, arrive=None, arriving=None):
        """Run the group to its end: each try the model gives starts (launch(j)); between rounds the run's clock waits
        (at work: the run goes on), for tries to end the thread is idle. A Merger's lines arrive as it goes: arrive()
        adds the ones that arrived and gives tell(starting) (its Log lines), None if none did; arriving() says whether
        one has since. Stopped, once the tries under way ended (also one whose block's own Retry waited: it keeps its
        item's record, and nothing is written once the group has ended), one line says which items were stopped and which
        never ran."""
        runner, first = self.runner, True
        while True:
            with self.lock:
                told = arrive() if arrive else None
                if (runner.cancel.is_set() or runner.crashed) and not self.stopping:
                    self.stopping = True
                    self.rounds.close()
                    self.rounds.stop()
                starting = self.rounds.start(self.clock.now())
                self.trying.update(starting)
                given_up = self._given_up()  # (the give-up time came as items waited: they are done with now)
                said = (told(starting) if told else []) + given_up
                over, due = self.rounds.over() and not (runner.cancel.is_set() and self.trying), None
                if not (over or starting or told):
                    due = None if self.trying else self.rounds.due()
                    if due is None and not first:  # (not before its first progress is out)
                        self._idle(arriving)
                tell_progress = first or starting or told or given_up
            self._say(said)
            for j in starting:  # (in item order)
                launch(j)
            if tell_progress:  # (counted now, under the lock: a try that ended as they started told a newer count)
                with self.lock:
                    self._tell_progress()
            first = False
            if over:
                break
            if due is not None:
                self.clock.wait(runner.cancel, due - self.clock.now())
        if runner.cancel.is_set():
            self._say(self._stopped())

    def _idle(self, arriving):
        """Wait (holding the lock but while waiting) until a try ends or pauses, a line arrives, or Stop."""
        seen, runner = self.version, self.runner
        with runner.watch.idle():
            while self.version == seen and not (arriving and arriving()) and (
                    self.stopping or not (runner.cancel.is_set() or runner.crashed)):
                self.lock.wait(0.05)

    @functools.cached_property
    def marked(self) -> list:
        """Its records as they are kept, each looked through once, not again as each other item ends."""
        return [_marked(record) for record in self.records]

    @functools.cached_property
    def made(self) -> dict:
        """What the items' results are made of (MADE): those kept from an earlier run, and those of this one so far."""
        return _saved(self.runner.workspace, self.block).get(MADE) or {}

    @functools.cached_property
    def made_now(self) -> frozenset:
        return _made_of(self.runner.flow, self.runner.workspace, self.block, self.part)

    def ended(self, j: int, status: str, why: str | None = None, reason: str | None = None, record=None,
              needs: str | None = None, wait: float = 0.0):
        """Item j's try ended, as `status` says (its runner's run: success, failed or cancelled); a failure's `why`,
        `reason`, why it is never tried again (None: it may be), what it needs you for (`needs`: it is never tried
        again, rounds.needs) and the seconds its server asked to wait (`wait`). Its record: (item, result)."""
        with self.lock:
            now, key = self.clock.now(), self.keys[j]
            self.trying.discard(j)
            if status == "success":
                self.rounds.finish(j, now)
            elif status == "cancelled":
                self.rounds.stopped(j)
            else:
                if needs:
                    self.needs[key] = needs
                    self.rounds.needs(j, now)
                else:
                    self.rounds.fail(j, now, reason, wait)
                self.whys[key] = why or (f"the run for line {self.names[j]} failed" if self.noun == "run"
                                         else "it did not end")
            if self.records is not None and record is not None:
                self.records[key] = (redact(record[0]) if status == "success" else None,
                                     rounds.NEEDS_YOU if self.rounds.state(j) == rounds.NEEDS_YOU else
                                     {"success": "success", "cancelled": "stopped"}.get(status, "failed"),
                                     record[1], self.rounds.tries(j))
                self._keep(key)
            self._say(([] if status == "cancelled" else self._try_said(j, now)) + self._given_up())
            self._tell_progress()
            if self.final(j) and self.on_end is not None:
                self.on_end(j)
            self.version += 1
            self.lock.notify_all()

    def _keep(self, key: int):
        """Keep the records with item `key`'s, new or changed, and what its result was made of."""
        self.marked[key] = _marked(self.records[key])
        for keys in self.made.values():
            keys.discard(key)
        self.made.setdefault(self.began.get(key, self.made_now), set()).add(key)
        records = _Marked([kept.value for kept in self.marked], any(kept.secret for kept in self.marked))
        self.runner._keep_outputs(self.block, {ITEM_RESULTS: records, MADE: self.made})  # (no status: J7)

    def pause(self, j: int):
        """Item j's block's own Retry waits: it gives its place to the next item (one fewer running)."""
        with self.lock:
            self.rounds.pause(j)
            self._tell_progress()
            self.version += 1
            self.lock.notify_all()

    def resume(self, j: int) -> bool:
        """That wait is over: item j goes on in the next free place (True; one more running), or Stop stopped it
        meanwhile (False)."""
        with self.lock:
            self.rounds.resume(j)
            self.version += 1
            self.lock.notify_all()
            with self.runner.watch.idle():
                while self.rounds.state(j) == rounds.READY:
                    self.lock.wait(0.05)
            if self.rounds.state(j) != rounds.RUNNING:
                return False
            self._tell_progress()
            return True

    def final(self, j: int) -> bool:
        """Item j will have no other try."""
        state = self.rounds.state(j)
        return state not in _IN_A_TRY and not (state == rounds.FAILED and self.mode == rounds.TRY_AGAIN)

    def failed(self) -> list[tuple[int | None, object]]:
        """(j, key) of the items that did not work, in item order, by key (a Merger's runs: in line order, not the order
        the lines finished; not those stopped or never run); those left as they were (j None) among them."""
        found = [(j, key) for j, key in enumerate(self.keys)
                 if self.rounds.state(j) in (rounds.FAILED, rounds.NEVER, rounds.GIVEN_UP, rounds.NEEDS_YOU)]
        return sorted(found + [(None, key) for key in self.left], key=lambda f: f[1])

    def why(self, key) -> str:
        """Why the item `key` failed, as the group's error says it: also what it needs you for."""
        return self.whys[key] + (f"; needs you: {self.needs[key]}" if key in self.needs else "")

    def entry(self, j: int | None, key, **named) -> dict:
        """Item j's entry in the group's failed list: `named` ("item" or "line", and "index"), why it failed, its
        tries, and what it needs you for."""
        return {**named, "error": self.whys[key], "tries": self.left[key] if j is None else self.rounds.tries(j),
                **({"needs_you": self.needs[key]} if key in self.needs else {})}

    def needs_said(self) -> str | None:
        """What the group's items need you for, the first in item order (None: none does)."""
        return _first_of([self.needs[key] for _, key in self.failed() if key in self.needs])

    def _try_said(self, j: int, now: float) -> list[tuple[str, str]]:
        """The Log line of item j's try that just ended (not stopped): in "try it again after the others" each try
        says how it ended and what next; otherwise only a failure says what happens to the others. One that needs you
        says what for, in place of why it failed."""
        state, tag, why = self.rounds.state(j), self.tags[j], self.whys.get(self.keys[j])
        failed = f"needs you: {self.needs[self.keys[j]]}" if state == rounds.NEEDS_YOU else f"failed: {why}"
        if self.mode != rounds.TRY_AGAIN:
            others = "the others go on" if self.mode == rounds.GO_ON else f"no new {self.noun} starts"
            return [] if state == rounds.DONE else [("ERROR", f"{tag} {failed}; {others}")]
        tried = f"{tag} try {self.rounds.tries(j)} of {self.most}"
        if state == rounds.DONE:
            return [("INFO", f"{tried} worked")]
        if state == rounds.FAILED:
            at = self.clock.wall() + dt.timedelta(seconds=self.rounds.next_try_at(j) - now)
            return [("RETRY", f"{tried} failed: {why}; tried again after the others, not before {at:%H:%M:%S}")]
        if state == rounds.NEEDS_YOU:
            return [("ERROR", f"{tried} {failed}; not tried again")]
        if self._late(j):  # (its try ended round 1: _given_up says why it is not tried again)
            return [("ERROR", f"{tried} failed: {why}")]
        reason = self.rounds.reason(j) or (GAVE_UP_WHY if state == rounds.GIVEN_UP else STOPPED_WHY)
        return [("ERROR", f"{tried} failed: {why}; not tried again: {reason}")]

    def _late(self, j: int) -> bool:
        """Item j was given up as round 1 ended, its server's wait falling after the give-up time (rounds.Rounds)."""
        return self.rounds.state(j) == rounds.GIVEN_UP and self.rounds.reason(j) is not None \
            and self.rounds.tries(j) == 1

    def _given_up(self) -> list[tuple[str, str]]:
        """Once round 1 ended, once for each: the items given up then, as their server's wait falls after the give-up
        time, each with its line. Once the give-up time came (once): the Log line saying so, with the items still
        failing."""
        late = [j for j in range(len(self.keys)) if self._late(j) and j not in self.said_late]
        self.said_late.update(late)
        said = [("ERROR", f"{self.tags[j]} not tried again: {self.rounds.reason(j)}") for j in late]
        given = [self.names[j] for j in range(len(self.keys))
                 if self.rounds.state(j) == rounds.GIVEN_UP and self.rounds.reason(j) is None]
        if self.gave_up or not given:
            return said
        self.gave_up = True
        return said + [("ERROR", f"gave up at {self.clock.wall():%H:%M:%S} (Give up after "
                                 f"{rounds.in_words(self.give_up)}): no new try starts; {self._nouns(given)} "
                                 f"{_listed(given)} still failing")]

    def _stopped(self) -> list[tuple[str, str]]:
        """After Stop: the items it stopped, and those it left not run."""
        states = [self.rounds.state(j) for j in range(len(self.keys))]
        stopped = [self.names[j] for j, s in enumerate(states) if s == rounds.STOPPED]
        not_run = [self.names[j] for j, s in enumerate(states) if s == rounds.NOT_RUN]
        parts = [f"{self._nouns(stopped)} {_listed(stopped)} stopped"] if stopped else []
        if not_run:
            parts.append(("" if parts else f"{self._nouns(not_run)} ") + f"{_listed(not_run)} not run")
        return [("INFO", "stopped: " + "; ".join(parts))] if parts else []

    def _nouns(self, names: list) -> str:
        return self.noun + ("s" if len(names) > 1 else "")

    def _tell_progress(self):
        """Tell the progress event (a Splitter's lines have none): the items done with (those waiting for a try again
        are not), and how many hold a place now. Called holding the lock, so an older count never follows a newer
        one."""
        if self.of is None:
            return
        done = sum(self.final(j) and self.rounds.state(j) not in (rounds.STOPPED, rounds.NOT_RUN)
                   for j in range(len(self.keys)))
        self.runner.emit({"event": "progress", "block": self.block, "done": self.other + done, "of": self.of,
                          "running": len(self.rounds.running())})

    def _say(self, said: list[tuple[str, str]]):
        for level, message in said:
            self.runner.emit({"event": "log", "block": self.block, "level": level, "message": message})


class _Runner:
    def __init__(self, flow, registry, home, values, now, funcs, emit, cancel, workspace, answers):
        self.flow, self.registry, self.home, self.answers = flow, registry, home, answers
        self.values, self.now, self.funcs = values, now, funcs
        self.emit, self.cancel, self.workspace = emit, cancel, workspace
        self.outputs: dict = {}
        self.blocked: set[str] = set()  # failed, or skipped because something before them failed
        self.ran: set[str] = set()  # the blocks that ran (not skipped)
        # The failures this run answers for: its blocks that failed, and the failures before them that stopped
        # one of its blocks (see before_unhandled).
        self.failures: set[str] = set()
        self.errors: dict[str, str] = {}  # the blocks that failed in this run: what their failure says
        self.reasons: dict[str, str] = {}  # of those, the ones whose error is never tried again: why (_not_again)
        self.asks: dict[str, float] = {}  # of those, the seconds a server asked them to wait (0: none)
        self.needs: dict[str, str] = {}  # of those, the ones that need you: what for ("<what> at 09:02:13")
        self.steps: dict[str, list] = {}  # the steps each block's failed tries did (Context.done), for its next try
        # The blocks never run again in a try again of their item or line (_again): those that worked and change
        # something outside, those that need you, and those whose try may have happened (or a group one of whose items
        # needs you), their error output handled (_ending).
        self.kept_out: set[str] = set()
        self.jars: dict = {}  # the cookie jar of each Session at its level (see _session_cookies)
        self.sent: set[str] = set()  # the requests whose cookies its folder has, from before they (or their group) began
        self.cookies_now: set[Path] = set()  # the KEPT_COOKIES written in this run, whichever of its runners did

    only: str | None = None  # run just this block, with only_inputs
    only_inputs: dict = {}
    only_typed: dict = {}  # the ones you typed, as you typed them
    only_came: dict = {}  # the others: the connections they came by (see _came)
    brought: dict = {}  # what each of those connections brought: {input: {(block, output): value}}
    taking_part: set = set()  # the blocks this run takes part in: the only ones it runs and reports
    run_from: str | None = None  # run from this block on (with only_inputs): taking_part is it and the blocks after it
    all_items = False  # running from a Loop (or only it): every item runs again, instead of carrying on (run_flow)
    left: list = []  # (--no-repeat) what may already have happened in the run it carries on from, not run again (_by_hand)
    outside: set = set()  # blocks taking no part in it (nor in the run it carries on from): see _gather
    before_unhandled: dict = {}  # blocks before them: {block: the failures behind it no block that ran handled}
    inputs_from: int | None = None  # the run it carries on from
    earlier_ends: dict = {}  # when each block finished in that run (its run history), for a Merger's Runs again in
    # Running the blocks inside a Loop for one of its items, or the blocks after a Merger set to each line as it
    # finishes for one of its lines (see _item_runner): the Loop they are inside (None: in none), and the run's tag in
    # the Log, e.g. [item 2/5] or [line load_sales]. None and "": the flow's own blocks.
    loop: str | None = None
    item: str = ""
    run_id: int | None = None  # the run's number in the run history
    parent: "_Runner | None" = None  # the runner whose item or line this one runs (_item_runner)
    ordered: list | None = None  # the flow's blocks in order (order()), worked out once for the run
    sections: dict | None = None  # the blocks each Merger set to each line as it finishes runs (per_line), likewise
    clock = rounds.Clock()  # the run's clock (run_flow's `clock`)
    place: tuple | None = None  # running an item of a group: (its _Group, the item's number there)
    # The blocks run again in a try again of the item or the line they are in (_resume, _reopen): a Loop or a Merger set
    # to each line as it finishes among them goes on from the try before.
    resuming: frozenset | set = frozenset()

    def run(self) -> str:
        """The blocks outside a Splitter's lines run here one at a time, in the flow's order (each once the blocks
        before it are done with; see _run_blocks), as in a flow without one; each line runs its own blocks so, in a
        thread of its own, once its Splitter is done with, as the Splitter says (_start_lines). Only the blocks of its
        level: the flow's own, or (running an item of a Loop) those directly inside the Loop; a Loop runs the blocks
        inside it (_run_loop), a Merger set to each line as it finishes the blocks after it (_run_per_line). A run that
        can no longer go on fails (_watch)."""
        self._plan()
        # With lines, or for an item of a Loop or a line of a Merger (they may run at the same time), each block gets
        # its own copy of what it receives: no line, item (nor a block running meanwhile) can change another's data.
        self.copies = bool(self.item) or any(unit is not None for unit in self.units)
        self.settled: set[str] = set()  # the blocks done with: ran, skipped or cancelled
        self.ended: list[str] = []  # the same, in the order they were done with
        self.lines_open: set[str] = set()  # the blocks of the lines whose last try is yet to end (_start_lines)
        self.line_places: dict = {}  # each block of those lines: (its lines' _Group, its line's number there)
        self.gone: dict = {}  # a Merger joining lines of which some failed for good: those lines' edges (_gather)
        self.changed = threading.Condition()
        self.threads: list[threading.Thread] = []
        self.crashed: list[BaseException] = []  # a line's thread ended with an error of Taskloom's own
        self.turns: dict = {}  # each line handed to _start_lines, (Splitter, line index): whether it has started
        self.ending: dict[str, str] = {}  # the blocks that wait for what can never come: what for (_end_stuck)
        if not self.item:  # (the flow's own blocks)
            self.watch = _Watch()
            threading.Thread(target=self._watch, daemon=True, name="watch").start()
        with self.watch.lock:
            self.watch.runners.append(self)
        try:
            for splitter in self.lines:
                if splitter not in self.taking_part:  # (e.g. a run from a block of one of its lines)
                    self._start_lines(splitter)
            self._run_blocks(self.units.get(None, []))
            with self.watch.idle():
                while pending := [t for t in list(self.threads) if t.is_alive()]:
                    pending[0].join(0.1)  # (a Ctrl+C still gets through)
        finally:
            with self.watch.lock:
                self.watch.runners.remove(self)
            if not self.item:
                self.watch.over.set()
        if self.crashed:
            raise self.crashed[0]
        self.pass_cookies_on()
        if self.cancel.is_set():
            return "cancelled"
        # One that could not go on fails, even with the failures of the blocks that waited handled.
        stuck = self.watch.stuck if not self.item else self.ending
        return "failed" if self.unhandled() or stuck else "success"

    def _plan(self):
        """What run works out before its blocks run: the Splitters' lines at its level and the blocks of each (runs,
        units), the Mergers set to each line as it finishes whose runs it runs (each_line), and each block's blocks
        before it that run (before)."""
        self.lines = {s: its for s, its in splitter_lines(self.flow).items() if self.flow.blocks[s].inside == self.loop}
        self.runs = line_runs(self.flow, self.taking_part, self.lines) | self._lone_lines()
        self.ordered = self.ordered or order(self.flow, self.taking_part)
        self.sections = per_line(self.flow, self.registry) if self.sections is None else self.sections
        # The Mergers set to each line as it finishes at its level, with the blocks after them they run once per line:
        # not its own (one in the runs of another runs in those).
        mine = {m: blocks & self.taking_part for m, blocks in self.sections.items()
                if m in self.taking_part and self.flow.blocks[m].inside == self.loop}
        self.each_line = {m: blocks for m, blocks in mine.items() if not any(m in other for other in mine.values())}
        owner = {b: m for m, blocks in self.each_line.items() for b in blocks}
        self.units: dict = {}  # None (outside the lines) or (Splitter, line index): its blocks, in the flow's order
        for block_id in [b for b in self.ordered if b in self.taking_part and self.flow.blocks[b].inside == self.loop
                         and b not in owner]:
            self.units.setdefault(self.runs.get(block_id), []).append(block_id)
        self._plan_before(owner)

    def _plan_before(self, owner: dict):
        """Each block's blocks before it that run, at its level (a block inside a Loop counts as the Loop; one run once
        per line, as its Merger: `owner`)."""
        def level(block: str) -> str | None:
            at = at_level(self.flow, block, self.loop)
            return owner.get(at, at)

        pairs = [(level(e.src), level(e.dst)) for e in self.flow.edges]  # (Validate refuses an edge to no block)
        self.before = {b: {a for a, d in pairs if d == b and a not in (None, b) and a in self.taking_part}
                       for unit in self.units.values() for b in unit}
        for merger in self.each_line:  # (it starts before its lines end: they arrive as each finishes)
            self.before[merger] -= {e.src for e in self.flow.edges if e.dst == merger and e.dst_port == LINES}

    def unhandled(self) -> list[str]:
        """The failures it answers for that are not handled, in the flow's order. A failure is handled when its error
        reached a block that ran: an error handler that was skipped (e.g. it also needs the failed block's data)
        handles nothing."""
        handled = {e.src for e in self.flow.edges if e.src_port == ERROR_PORT and e.dst in self.ran}
        return [b for b in self.flow.blocks if b in self.failures - handled]

    def _run_blocks(self, blocks: list[str]):
        """Run these blocks one after another, in the flow's order, each once the blocks before it are done with; while
        one waits (for what a line makes), the first after it that need not wait runs meanwhile (a line may be waiting
        for that one). After a Splitter, its lines start. (A Loop also waits for what the blocks inside it take from
        outside it, a Merger set to each line as it finishes for what the blocks after it take from outside them; it
        runs in a thread of its own, its lines arriving as the blocks that need not wait for it run.) One that waits
        for what can never come fails so (_end_stuck)."""
        todo = list(blocks)
        while todo:
            with self.changed, self.watch.idle():
                while not (ready := [b for b in todo if b in self.ending or self.before[b] <= self.settled and (
                        b in self.runs or not self.before[b] & self.lines_open)]) \
                        and not self.cancel.is_set() and not self.crashed:
                    self.changed.wait(0.05)
            if self.crashed:
                return
            block_id = (ready or todo)[0]  # (Stop: each one left ends as cancelled, in order)
            todo.remove(block_id)
            if block_id in self.each_line:
                self._thread(self._settle, block_id)
            else:
                self._settle(block_id)
            if block_id in self.lines:
                self._start_lines(block_id)

    def _settle(self, block_id: str):
        """Run the block; then it is done with."""
        self._run_one(block_id)
        with self.changed:
            self.settled.add(block_id)
            self.ended.append(block_id)
            self.changed.notify_all()

    def _start_lines(self, splitter: str):
        """Run the Splitter's lines that take part in the run: at the same time (at most At most at once of them, the
        next one starting as soon as one ends, in line order) or one after another; once one fails, as its If one
        fails says (_Group). A Splitter that succeeded says so in the Log."""
        mode, at_most = lines_run(self.flow, self.registry, splitter)
        if splitter in self.ran and (splitter, LINES) in self.outputs:
            names = [first for first, blocks in self.lines[splitter] if blocks & self.taking_part]
            said = f"{len(names)} line{'s' if len(names) != 1 else ''} {mode}"
            if not names:  # (Run only this block on it, or no line connected to it)
                said = "no line runs" + (f": only {splitter} runs" if splitter == self.only else "")
            elif mode == ONE_AFTER_ANOTHER:
                said += ": " + ", ".join(f"{number} {name}" for number, name in enumerate(names, 1))
            else:
                said += (f", at most {at_most} at once" if at_most is not None else "") + ": " + ", ".join(names)
            self.emit({"event": "log", "block": splitter, "level": "INFO", "message": said})
        lines = [i for i in range(len(self.lines[splitter])) if (splitter, i) in self.units]
        if not lines:  # (one line in "stop": it runs with the blocks around it, see run)
            return
        group = _Group(self, splitter, self._group_config(splitter), 1 if mode == ONE_AFTER_ANOTHER else at_most,
                       "line")
        group.on_end = lambda j: self.lines_open.difference_update(self.units[(splitter, group.keys[j])])
        with self.changed:
            for i in lines:
                first = self.lines[splitter][i][0]
                j = group.add(i, f"[line {first}]", first)
                self.line_places.update({b: (group, j) for b in self.units[(splitter, i)]})
                self.lines_open.update(self.units[(splitter, i)])
                self.turns[(splitter, i)] = False
            group.rounds.close()
        self._thread(self._drive_lines, group)

    def _lone_lines(self) -> dict:
        """The blocks of a Splitter's one line taking part in the run, by (Splitter, line index), when its If one fails
        is not "stop": that line runs as the others would, as a group of one (line_runs leaves it with the blocks
        around it, as "stop" has it)."""
        runs = {}
        for splitter, its in self.lines.items():
            taking = [i for i, (_, blocks) in enumerate(its) if blocks & self.taking_part]
            if len(taking) == 1 and self._group_config(splitter)[IF_ONE_FAILS] != rounds.STOP:
                runs.update({b: (splitter, taking[0]) for b in its[taking[0]][1]})
        return runs

    def _group_config(self, block: str) -> dict:
        """The settings of a group's block (its If one fails...), as when it is added while they cannot be read
        (validate says what is wrong)."""
        cls = self.registry.get(self.flow.blocks[block].type)
        try:
            return block_config(cls, self.flow.blocks[block])
        except Exception:
            return {name: f.default for name, f in cls.config.items()}

    def _drive_lines(self, group: _Group):
        """Drive a Splitter's lines (_start_lines) to their end (_try_line). The blocks of a line that never ran are
        then skipped as after a failure (or, stopped, end as cancelled; or, the run cannot go on, fail saying what they
        waited for: _end_stuck), and the blocks after the lines may run."""
        splitter = group.block
        group.drive(lambda j: self._thread(self._try_line, group, j))
        for j, i in enumerate(group.keys):
            unit = self.units[(splitter, i)]
            if group.rounds.state(j) != rounds.NOT_RUN:
                continue
            if self.cancel.is_set() or self.ending.keys() & unit:
                self._run_blocks(unit)
                continue
            for b in unit:
                self._keep_outputs(b, {}, status=BLOCKED)
                self.emit({"event": "block_finished", "block": b, "status": "skipped",
                           "summary": "not run: another line failed"})
            with self.changed:
                self.blocked.update(unit)
                self.settled.update(unit)
                self.ended.extend(unit)
        with self.changed:
            for i in group.keys:
                self.lines_open.difference_update(self.units[(splitter, i)])
            self.changed.notify_all()

    def _try_line(self, group: _Group, j: int):
        """A try of line j of a Splitter's lines: its blocks run (in a try again, those that did not work: _reopen);
        then the group hears how it ended."""
        status, told, i = "failed", {}, group.keys[j]
        unit = self.units[(group.block, i)]
        try:
            with self.changed:
                self.turns[(group.block, i)] = True
                again = group.rounds.tries(j) > 1
            self._run_blocks(self._reopen(unit) if again else unit)
            failed = [b for b in self.unhandled() if b in unit]
            status = "failed" if failed else "cancelled" if self.cancel.is_set() else "success"
            told = self._failed_why(failed)
        finally:
            group.ended(j, status, **told)

    def _reopen(self, unit: list[str]) -> list[str]:
        """A try again of a line: its blocks that did not work (_again) are no longer done with, what they gave and how
        they failed forgotten, and they go on from the try before (resuming); returns them, in the flow's order."""
        with self.changed:
            again = self._again(unit)
            self.resuming = self.resuming | again
            self.settled -= again
            self.ended[:] = [b for b in self.ended if b not in again]
            self.blocked -= again
            self.failures -= again
            self.ran -= again
            for b in again:
                for kept in (self.errors, self.reasons, self.asks, self.needs, self.ending):
                    kept.pop(b, None)
            for key in [key for key in list(self.outputs) if key[0] in again]:
                del self.outputs[key]
        return [b for b in unit if b in again]

    def _thread(self, target, *args):
        def guarded():
            try:
                target(*args)
            except BaseException as e:  # a bug of Taskloom's: the run fails with it, nothing waits for it forever
                self.crashed.append(e)
                with self.changed:
                    self.changed.notify_all()

        thread = threading.Thread(target=self.watch.at_work(guarded), daemon=True, name="line")
        self.threads.append(thread)
        thread.start()

    def _watch(self):
        """While the run goes on: once none of its threads has been at work for STUCK_SECONDS, each waiting for
        something (a block before its own, a line's turn, a Loop's items, the lines to end) that none of them brought,
        nothing can bring it any more: the run cannot go on (_end_stuck). A block running, however long (also one
        waiting for an answer, or to try again), is at work."""
        quiet, seen = 0, None
        while not self.watch.over.wait(0.1):
            with self.watch.lock:
                now = (self.watch.busy, self.watch.moves)
            quiet, seen = (quiet + 1 if now == seen and now[0] == 0 else 0), now
            if quiet * 0.1 >= STUCK_SECONDS:
                self._end_stuck()
                quiet = 0

    def _end_stuck(self):
        """The run cannot go on: in each of its runners (the flow's own blocks, each item of a Loop running) the Log
        says which blocks of its lines wait for what, and they fail so, the blocks after them ending as after any
        failure; the run fails."""
        with self.watch.lock:
            runners = list(self.watch.runners)
        for runner in runners:
            if (waiting := runner._waiting()) and not self.cancel.is_set():
                self.watch.stuck = True
                runner.emit({"event": "log", "level": "ERROR", "message": "the run cannot go on: " + ", ".join(
                    f"{block} waits for {what}" for block, what in waiting.items())})
                with runner.changed:
                    runner.ending.update(waiting)
                    runner.changed.notify_all()

    def _waiting(self) -> dict[str, str]:
        """The blocks of its lines that wait, line by line, and what for: in a line under way, each that waits for
        blocks outside it (not for one before it in its line); in a line yet to start, its first blocks, for its
        turn. With none waiting in the lines, the blocks outside them that wait (e.g. for each other)."""
        found = {}
        with self.changed:
            for (splitter, i), started in self.turns.items():
                left = [b for b in self.units[(splitter, i)] if b not in self.settled]
                for b in left:
                    waits = self.before[b] - self.settled
                    if b in self.ending or waits & set(left):
                        continue
                    if not started:
                        mode, at_most = lines_run(self.flow, self.registry, splitter)
                        how = ("its lines one after another" if mode == ONE_AFTER_ANOTHER
                               else f"at most {at_most} of its lines at once")
                        found[b] = f"its turn (line {i + 1} of {splitter}, which runs {how})"
                    elif waits:
                        found[b] = " and ".join(
                            f"{a} (line {self.runs[a][1] + 1} of {self.runs[a][0]})" if a in self.runs else a
                            for a in self.ordered if a in waits)
            if not found:
                for b in self.units.get(None, []):
                    if b not in self.settled and b not in self.ending and (waits := self.before[b] - self.settled):
                        found[b] = " and ".join(a for a in self.ordered if a in waits)
        return found

    def _run_loop(self, spec, inputs) -> tuple[str, dict, list | None]:
        """Run a Loop: the blocks inside it once for every item arriving at its items (a table: each row, as a dict of
        its columns), as a flow of their own (_item_runner), At the same time items at once, the next starting as soon
        as one ends, in item order; once one fails, as its If one fails says (_Group, _loop_end). Running from the
        Loop (or only it), or in a try again of the item or the line it is in, the items that succeeded in the run this
        one carries on from (or in the try before) keep the results they gave there and are not run again, and the
        others go on from the block where they stopped there (_saved_tries); with all_items, every item runs again.
        Returns how it ended, its outputs, and each item's (item, status, result, tries), kept with its outputs for that
        (None: it could not start)."""
        loop, cls = spec.id, self.registry.get(spec.type)
        try:
            # (no connected inputs to name: items, the one its settings may name, has always arrived if a line brings it)
            config = _filled(cls, block_config(cls, spec), self.values, inputs, {ITEMS}, set(), self.home.get_secret)
            items = _items_of(inputs.get(ITEMS))
        except Exception as e:
            return (*self._fail(spec, 0, e, inputs), None)
        n, started = len(items), time.monotonic()
        carrying, resuming = loop in (self.only, self.run_from) and not self.all_items, loop in self.resuming
        kept = _earlier_items(self.workspace, loop, items) if carrying or resuming else {}
        records: list = [(redact(items[k]), "success", *kept[k]) if k in kept else None for k in range(n)]
        self.emit({"event": "block_started", "block": loop, "attempt": 1, "inputs": self._came_in(spec, inputs)})
        self.emit({"event": "log", "block": loop, "level": "INFO",
                   "message": self._loop_said(n, config[AT_ONCE], kept, resuming)
                   + (self._older(spec, items) if carrying else "")})
        source = next((e for e in self.flow.edges if e.dst == loop and e.dst_port == RESULT), None)
        group = _Group(self, loop, config, config[AT_ONCE], "item", n, records)
        group.other, group.part = len(kept), {b for b in self.taking_part if loop in containers(self.flow, b)}
        if kept:
            self._sent_before(group)
        group.given = lambda k: {(loop, ITEM): items[k], (loop, INDEX): k + 1}
        nothing: set = set()  # the items whose result nothing reached

        def take(k: int, runner) -> tuple:
            found = source is not None and (source.src, source.src_port) in runner.outputs
            (nothing.discard if found or source is None else nothing.add)(k)
            return items[k], runner.outputs.get((source.src, source.src_port)) if found else None

        group.take = take
        self._leave_items(group, lambda k: f"[item {k + 1}/{n}]")
        with self.changed:
            for k in [k for k in range(n) if k not in kept and k not in group.left]:
                group.add(k, f"[item {k + 1}/{n}]", str(k + 1))
            group.rounds.close()
        if resuming or carrying:
            self._saved_tries(group)
        group.drive(lambda j: self._launch(group, j))
        if not self.item:  # (inside an item of another Loop: that Loop tells it, for all its items)
            self._tell_items(group.tally)
        return self._loop_end(spec, group, items, nothing, started, inputs)

    def _loop_said(self, n: int, at_once: int, kept: dict, resuming: bool) -> str:
        """The Loop's first Log line: its items, how many at once, and those that keep their results (from the try
        before, `resuming`, or from the run this one carries on from)."""
        said = f"{n} item{'s' if n != 1 else ''}, {at_once} at the same time"
        if kept:
            numbers = [str(k + 1) for k in sorted(kept)]
            said += (f"; item {numbers[0]} keeps its result" if len(numbers) == 1 else
                     f"; items {_listed(numbers)} keep their results")
            said += (" from the try before" if resuming else f" from run #{self.inputs_from}") + \
                f", where {'it' if len(numbers) == 1 else 'they'} succeeded"
        return said

    def _older(self, spec, items: list) -> str:
        """The end of the first Log line of the group `spec`, carried on with its `items`: how much of what it keeps is
        old (kept_older; "": nothing), and what to run to make that new."""
        said, by = kept_older(self.flow, self.registry, self.home, self.run_id, spec.id, items)
        if not said:
            return ""
        anew = "run all again (--all-items)" if spec.type == LOOP else f"run from {min(by)}"
        return f"; {said}: {anew} to make them with the new"

    def _leave_items(self, group: _Group, tag_of):
        """--no-repeat (left): each item of `group` (a Loop's, a Merger's runs) whose try in the run this one carries
        on from may have happened, and which this run would run again, is not run: it needs you, as there, its record
        saying so (with its tries there; no item, as for one that failed: only one that worked is told from another by
        its item, _earlier_items), and the Log says what for. `tag_of(key)`: its tag in the Log."""
        mine = [(key, e) for e in self.left if e["group"] == group.block for key in self._left_now(group, e)
                if key < len(group.records) and group.records[key] is None]
        earlier = (_saved(self.workspace, group.block).get(ITEM_RESULTS) or []) if mine else []
        for key, entry in mine:
            if key in group.left:  # (another of its blocks)
                continue
            tries = earlier[key][3] if key < len(earlier) and earlier[key] is not None else 1
            group.records[key] = (None, rounds.NEEDS_YOU, None, tries)
            group.left[key], group.whys[key], group.needs[key] = tries, "not run again", redact(_needs_you(entry))
            group.other += 1
            self.emit({"event": "log", "block": group.block, "level": "ERROR",
                       "message": f"{tag_of(key)} needs you: {group.needs[key]} (not run again)"})

    def _left_now(self, group: _Group, entry: dict) -> list[int]:
        """Where the item of `entry` (one of those left as they were) is now, among the items of `group`: where it was;
        for a Loop's, whose list may be another now, wherever the same item is ([]: nowhere)."""
        was, folder = entry["item"] - 1, entry["there"]
        there = _saved(folder, folder.parent.parent.name)
        if ITEM not in there:  # (a Merger's line; or not known)
            return [was]
        source = (group.block, ITEM)
        same = [k for k in range(len(group.records)) if _began_with(there, {source: group.given(k)[source]})]
        return [was] if was in same else same

    def _loop_end(self, spec, group: _Group, items: list, nothing: set, started: float, inputs) -> tuple:
        """How the Loop ends once its items did: stopped; failed (_group_failed); or done, with every item's
        result."""
        loop, n, records = spec.id, len(items), group.records
        if self.cancel.is_set():
            self.emit({"event": "block_finished", "block": loop, "status": "cancelled", "attempts": 1})
            return "cancelled", {}, records
        worked = [k for k in range(n) if records[k] is not None and records[k][1] == "success"]
        produced = {RESULTS: [records[k][2] for k in worked]}
        if failed := group.failed():
            error = f"{len(failed)} of {n} items failed: " + ", ".join(f"item {k + 1} ({group.why(k)})"
                                                                        for _, k in failed)
            listed = [group.entry(j, k, item=items[k], index=k + 1) for j, k in failed]
            return (*self._group_failed(spec, group, error, listed, {**produced, DONE: True}, inputs), records)
        missing = [str(k + 1) for k in sorted(nothing)]
        if missing:
            source = next(e for e in self.flow.edges if e.dst == loop and e.dst_port == RESULT)
            self.emit({"event": "log", "block": loop, "level": "WARNING", "message": (
                f"nothing reached {loop}.result for item{'s' if len(missing) > 1 else ''} {', '.join(missing)} (from "
                f"{source.src}.{source.src_port}): {'their results are' if len(missing) > 1 else 'its result is'} "
                "None")})
        self.emit({"event": "log", "block": loop, "level": "INFO", "message": f"{n} item{'s' if n != 1 else ''} done"})
        self._succeeded(loop, produced, started)
        return "success", {**produced, DONE: True}, records

    def _group_failed(self, spec, group: _Group, error: str, listed: list, produced: dict, inputs) -> tuple[str, dict]:
        """A group whose items (or lines, runs) failed: the block fails with `error` (it needs you when one of them
        does: _ending). In "stop" it passes nothing on, and the error says how many were not run; otherwise its error
        output lists them (`listed`: each {"item" or "line", "index", "error", "tries"}, and "needs_you" for one that
        needs you) and its normal outputs pass on what worked (`produced`)."""
        needs = group.needs_said()
        if group.mode == rounds.STOP:
            not_run = sum(group.rounds.state(j) == rounds.NOT_RUN for j in range(len(group.keys)))
            return self._fail(spec, 1, Failed(error + (f"; {not_run} not run" if not_run else "")), inputs,
                              needs=needs)
        return self._fail(spec, 1, Failed(error, failed=listed), inputs, needs=needs, passed_on=produced)

    def _launch(self, group: _Group, j: int):
        """Start a try of item j of a Loop's or a Merger's group (_try), in a thread of its own."""
        threading.Thread(target=self.watch.at_work(self._try), args=(group, j), daemon=True,
                         name=f"{group.block}-{group.noun}-{group.keys[j] + 1}").start()

    def _try(self, group: _Group, j: int):
        """A try of item j: its blocks run as a flow of their own (_item_runner), going on from its try before; then
        the group hears how it ended, why it failed and whether it may be tried again."""
        status, record, told = "failed", None, {}
        try:
            k = group.keys[j]
            last = group.tried.get(j)
            runner = group.tried[j] = self._item_runner(group.block, group.tags[j], k + 1, group.given(k), group.part,
                                                        group.tally, (group, j), last)
            if last is None:  # (begun: what with, and what its result will be made of, kept with what it does)
                began = {port: redact(value) for (_, port), value in group.given(k).items()}
                runner._keep_outputs(group.block, {**began, MADE: group.made_now})
            status = runner.run()
            record = group.take(k, runner)
            told = runner._failed_why(runner.unhandled(), group.names[j] if group.noun == "run" else None)
        except BaseException as e:  # a bug of Taskloom's: the run fails with it
            self.crashed.append(e)
        try:
            group.ended(j, status, record=record, **told)
        except BaseException as e:  # (e.g. the disk is full: its record was not kept)
            with group.lock:
                self.crashed.append(e)
                group.version += 1
                group.lock.notify_all()

    def _failed_why(self, failed: list[str], line: str | None = None) -> dict:
        """How a try failed (`failed`: the failures it answers for that are not handled), as _Group.ended takes it:
        why, "load failed: ..." for each ("load failed for line X: ..." in a run for line `line`); the reason it is
        never tried again, the first one of them gives (None: none does); what it needs you for, the first of them
        that does (None: none); and the longest wait a server asked of them."""
        why = "; ".join(f"{b} failed" + (f" for line {line}" if line else "")
                        + (f": {self.errors[b]}" if b in self.errors else "") for b in failed)
        return {"why": why, "reason": next((self.reasons[b] for b in failed if self.reasons.get(b)), None),
                "needs": _first_of([self.needs[b] for b in failed if b in self.needs]),
                "wait": max([self.asks.get(b, 0.0) for b in failed], default=0.0)}

    def _retry_wait(self, block: str, delay: float) -> bool:
        """A block's own Retry waits `delay` seconds on the run's clock; True if Stop came meanwhile. In an item (or a
        line) of a group it gives its place to the next item meanwhile, and goes on in the next free place."""
        group, j = self.line_places.get(block) or self.place or (None, None)
        if group is None:
            return self.clock.wait(self.cancel, delay)
        group.pause(j)
        stopped = self.clock.wait(self.cancel, delay)
        return not group.resume(j) or stopped

    def _again(self, blocks: list[str]) -> set[str]:
        """Of `blocks` (in the flow's order), those a try again of the item (or the line) runs: the ones that failed,
        were skipped because of a failure, were stopped or never ran, and those after them (RL-4). Those that worked
        keep their results; one an If sent nothing to stays skipped. A block kept out (one that worked and changes
        something outside, one that needs you, one whose try may have happened or a group one of whose items needs
        you, its error output handled) never runs again, even after a block that does: it keeps what it gave (RL-14)."""
        again: set[str] = set()
        for b in blocks:
            if b not in self.kept_out and (b in self.errors or b in self.blocked or b not in self.settled
                                           or self.before[b] & again):
                again.add(b)
        return again

    def _resume(self, last: "_Runner"):
        """This try of an item goes on from its try before, `last`: the blocks that worked there keep their results
        and do not run again; the others run (_again), each given the steps its earlier tries did."""
        again = last._again([b for b in last.ordered if b in last.before])
        for merger in [m for m in again if m in last.each_line]:
            again |= last.each_line[merger]
        self.outputs.update({k: v for k, v in last.outputs.items() if k not in self.outputs and k[0] not in again})
        self.blocked = last.blocked - again
        self.taking_part = {b for b in self.taking_part if b in again or at_level(self.flow, b, self.loop) in again}
        self.resuming, self.steps = again, dict(last.steps)

    def _succeeded(self, block_id: str, produced: dict, started: float, **came):
        """A Loop's or a Merger's end, over its runs: success, with what it passes on (`came`:
        {"inputs": what came into it}, for one whose start could not say)."""
        previews = {p: preview(v) for p, v in produced.items()}
        self.emit({"event": "block_finished", "block": block_id, "status": "success", "attempts": 1,
                   "duration": round(time.monotonic() - started, 3), "summary": _summary(produced, previews),
                   "tables": {where: path for p, v in produced.items() for where, path in _table_files(v, p).items()},
                   "previews": previews, "outputs": _hole_lines(produced, previews), **came})

    def _item_runner(self, block: str, tag: str, number: int, given: dict, part: set, tally: dict,
                     place: tuple | None = None, last: "_Runner | None" = None) -> "_Runner":
        """A runner for the blocks `part`, once for its run number `number` (from 1): an item of the Loop `block` (those
        directly inside it, see run), or a line of the Merger `block` set to each line as it finishes (the blocks after
        it). They get `given` (the item and its index, or the line's output) and what the blocks before them hold (each
        block its own copy); the run's Log lines and events carry its tag (`tag`: [item 2/5], [line load_sales]); each
        block's end goes into `tally`, with what came into it here, for _tell_items. `place`: its group and its number
        there (_retry_wait); `last`: the runner of its try before, which this one goes on from (_resume)."""
        loop = self.flow.blocks[block].type == LOOP
        came: dict = {}  # what came into each block started here (one that failed before its try did not start)

        def emit(event: dict):
            event = dict(event)
            if event["event"] == "block_started":
                came[event["block"]] = event["inputs"]
            elif event["event"] == "block_finished":  # (its row may have another item's, running at the same time)
                event.setdefault("inputs", came.get(event["block"], ""))
            if event["event"] == "log":
                event["message"] = f"{tag} {event['message']}"
            elif event.get("block"):
                event["item"] = f"{tag} {event['item']}" if event.get("item") else tag
            if event["event"] == "block_finished" and "items" not in event:
                with self.changed:
                    tally.setdefault(event["block"], []).append(dict(event))
            self.emit(event)

        runner = _Runner(self.flow, self.registry, self.home, self.values, self.now, self.funcs, emit, self.cancel,
                         self.workspace / block / ("items" if loop else "lines") / str(number), self.answers)
        runner.loop = block if loop else self.loop
        runner.item, runner.ordered, runner.sections, runner.watch = tag, self.ordered, self.sections, self.watch
        runner.run_id, runner.clock, runner.place = self.run_id, self.clock, place
        runner.inputs_from, runner.cookies_now = self.inputs_from, self.cookies_now
        runner.taking_part, runner.outside, runner.blocked, runner.parent = part, self.outside, set(self.blocked), self
        runner.outputs = {**self.outputs, **given}
        if last is not None:
            runner._resume(last)
        return runner

    def _tell_items(self, tally: dict):
        """How each block inside a Loop ended over its items (e.g. ✓ 4 ✕ 1), or each block after a Merger set to
        each line as it finishes over its lines' runs, with what the last to end gave it: told as its result in the run
        (`tally`: each block's ends, in the order they came)."""
        marks = {rounds.NEEDS_YOU: "!", "success": "✓", "failed": "✕", "skipped": "skipped", "cancelled": "cancelled"}
        for block, ends in tally.items():
            statuses, last = [e["status"] for e in ends], ends[-1]
            self.emit({**{k: last[k] for k in ("attempts", "summary", "error", "tables", "previews", "inputs",
                                               "outputs") if k in last},
                       "event": "block_finished", "block": block,
                       "status": next(s for s in (rounds.NEEDS_YOU, "failed", "cancelled", "success", "skipped")
                                      if s in statuses),
                       "items": {"ended": " ".join(f"{mark} {statuses.count(s)}" for s, mark in marks.items()
                                                   if s in statuses),
                                 "last": last["item"], "status": last["status"]}})

    def _there(self, group: _Group, key) -> dict:
        """What is kept of item `key` of `group` as it began (_try), here or in the run this one carries on from."""
        return _saved(self._item_folder(group, key), group.block)

    def _item_folder(self, group: _Group, key) -> Path:
        kind = "items" if self.flow.blocks[group.block].type == LOOP else "lines"
        return self.workspace / group.block / kind / str(key + 1)

    def _saved_tries(self, group: _Group, items=None):
        """Running from a Loop (or only it), carrying on (RL-17), or in a try again of the item or the line it is in
        (RL-4; likewise a Merger set to each line as it finishes, for its runs `items`): each of its items to run that
        began in the run this one carries on from (or in the try before) goes on from there, as a try again does from
        its try before (_try, _resume); its blocks that worked there keep their results (their folders were carried
        over with the Loop's, _carry_over, or are this run's). Only the same item does: another one, now in its place,
        runs from the start, and nothing the one there did counts as done for it. (Carrying a Merger on, a run goes on
        from no block: it runs from the start.)"""
        resuming, loop = group.block in self.resuming, self.flow.blocks[group.block].type == LOOP
        made_again = any(e.src in self.resuming for e in self.flow.edges  # (what gives them, in this try)
                         if e.dst == group.block and e.dst_port in (ITEMS, LINES))
        for j in range(len(group.keys)) if items is None else items:
            folder = self._item_folder(group, k := group.keys[j])
            if j in group.tried or not folder.is_dir():
                continue
            there = self._there(group, k)
            if (made_again or there.get(RAN_IN) != self.run_id) and not _began_with(there, group.given(k)):
                _begin_anew(folder)
            else:
                self._sent_before(group)
                if resuming or loop:
                    group.tried[j], group.began[k] = self._saved_try(group, j, folder), there.get(MADE)

    def _sent_before(self, group: _Group):
        """Some of `group`'s items keep what they did in the run this one carries on from (or in the try before): the
        first of its requests were sent then, not now, so what their Session held just before them stays kept."""
        self.sent.update(b for b in group.part if (self.workspace / b / KEPT_COOKIES).exists())

    def _saved_try(self, group: _Group, j: int, folder: Path) -> "_Runner":
        """Item j's try in the run this one carries on from, as its saved results in `folder` tell it: a runner (not
        run) whose done-with blocks are those that worked there (or were skipped), holding their outputs; not one whose
        tables are gone, nor one whose results were not kept (it runs again, and its Log says so). As in a try again
        (_again), one that worked there and changes something outside (CHANGED_OUTSIDE: as its settings said once filled
        there), and one whose try may have happened there, its error output handled (holding its error output), never
        run again (kept_out; RL-14)."""
        k = group.keys[j]
        last = self._item_runner(group.block, group.tags[j], k + 1, group.given(k), group.part, {})
        last._plan()
        last.settled = set()
        for block in last.before:
            saved = _saved(folder, block)
            outputs = {(block, port): _map_marks(v, Table) for port, v in saved.items() if not port.startswith("__")}
            held = saved.get(STATUS) == "failed" and last._handled(block) and (
                _kept_outcome(folder / block) or {}).get("outcome") == failkind.MAY_HAVE
            if saved.get(STATUS) not in ("success", SKIPPED) and not held or any(
                    not Path(path).exists() for (_, port), v in outputs.items()
                    for path in _table_files(v, port).values()):
                continue
            if saved.get(WITHHELD):
                last.emit({"event": "log", "block": block, "level": "INFO",
                           "message": f"{block} runs again: its results were not kept"})
                continue
            last.settled.add(block)
            last.outputs.update(outputs)
            if held or saved.get(STATUS) == "success" and saved.get(CHANGED_OUTSIDE):
                last.kept_out.add(block)
            if held:
                last.blocked.add(block)
        return last

    def _run_per_line(self, spec, given: dict | None) -> tuple[str | None, dict, list | None]:
        """Run a Merger set to each line as it finishes: as each line connected to its lines delivers (for good: not a
        line to be tried again), the blocks after it (each_line) once for that line, as a flow of their own
        (_item_runner), getting the line's output itself; At the same time of those runs at once, the next starting as
        soon as one ends, in the order the lines finished; once a run fails, as its If one fails says (_Group). Its
        Log says as each line arrives, or that it has no run (it failed, or delivered nothing). Once every line has
        been dealt with, it fails if a line or a run failed, listing them (_per_line_end). What leaves the runs (into a
        Merger set to all lines together, which closes them) is {line name: what that run gave it} (PerLine), as its
        own output is. No line delivered: it ends as when it joins. Running from it (or only it), `given` holds its
        inputs: the lines' outputs in the run this one carries on from; the lines whose runs succeeded there keep
        what those gave and do not run again (likewise, in a try again of the item or the line it is in, those whose
        runs succeeded in the try before; the others go on from the block where they stopped there, _saved_tries).
        Returns how it ended (None: skipped), its outputs, and each line's
        (output, status, what its run gave, tries), kept with its outputs for that (None: it had no run)."""
        merger, cls = spec.id, self.registry.get(spec.type)
        edges = [e for e in self.flow.edges if e.dst == merger and e.dst_port == LINES]
        names, n, started = line_names([f"{e.src}.{e.src_port}" for e in edges]), len(edges), time.monotonic()
        part = self.each_line[merger]
        # As a Loop: what it (but its lines), or the blocks it runs, take from outside them failed: it is skipped.
        stopped = [e for e in self.flow.edges if e.src in self.blocked and e.src_port != ERROR_PORT and (
            e.dst == merger and e.dst_port != LINES or e.dst in part and e.src not in part | {merger})]
        if given is None and stopped:
            self.failures.update(f for e in stopped for f in self.before_unhandled.get(e.src, ()))
            self.blocked.add(merger)
            self._keep_outputs(merger, {}, status=BLOCKED)
            self.emit({"event": "block_finished", "block": merger, "status": "skipped",
                       "summary": "something before it failed"})
            return None, {}, None
        try:
            config = _filled(cls, block_config(cls, spec), self.values, {}, set(), set(), self.home.get_secret)
        except Exception as e:
            return (*self._fail(spec, 0, e, given or {}), None)
        leaving = list(dict.fromkeys((e.src, e.src_port) for e in self.flow.edges
                                     if e.src in part and e.dst not in part and e.dst in self.flow.blocks))
        values = {}  # each line's output, once it has arrived
        if given is not None:
            values = _line_values(edges, given.get(LINES))
        elif merger in self.resuming:  # (a try again of the item or the line it is in: the lines that came there)
            values = {k: self.outputs[(e.src, e.src_port)] for k, e in enumerate(edges)
                      if (e.src, e.src_port) in self.outputs}
        came = [values.get(k, NO_VALUE) for k in range(n)]
        kept = _earlier_items(self.workspace, merger, came) if given is not None or merger in self.resuming else {}
        records: list = [(redact(values[k]), "success", *kept[k]) if k in kept else None for k in range(n)]
        self.emit({"event": "block_started", "block": merger, "attempt": 1, "inputs": ""})  # (its lines come later)
        said = (f"{n} line{'s' if n != 1 else ''}, each passed on as it finishes: the blocks after it run once per "
                f"line, {config[AT_ONCE]} at the same time")
        if kept:
            before = f"run #{self.inputs_from}" if given is not None else "the try before"
            said += (f"; kept from {before}, where they succeeded: the runs for "
                     + ", ".join(names[k] for k in sorted(kept)))
            said += self._older(spec, came) if given is not None else ""
        self.emit({"event": "log", "block": merger, "level": "INFO", "message": said})
        group = _Group(self, merger, config, config[AT_ONCE], "run", n, records)
        group.other, group.part = len(kept), part
        if kept:
            self._sent_before(group)
        group.given = lambda k: {(merger, "value"): values[k]}
        group.take = lambda k, runner: (values[k], {source: runner.outputs[source] for source in leaving
                                                    if source in runner.outputs})
        waiting = [k for k in range(n) if k not in kept]  # the lines not dealt with yet
        arrive, arriving = self._lines_arriving(group, edges, names, values, waiting, given,
                                                config[RUNS_AGAIN] == AS_FINISHED)

        def launch(j: int):  # (what its run did in the try, or the run, before: _saved_tries)
            if given is not None or merger in self.resuming:
                self._saved_tries(group, [j])
            self._launch(group, j)
        group.drive(launch, arrive, arriving)
        if not self.item:  # (in the run of an item or a line: that one tells it, for all its runs)
            self._tell_items(group.tally)
        return self._per_line_end(spec, group, edges, names, values, leaving, given, started)

    def _lines_arriving(self, group: _Group, edges: list, names: list, values: dict, waiting: list,
                        given: dict | None, as_finished: bool) -> tuple:
        """How a Merger set to each line as it finishes takes its lines (_run_per_line), for its group's drive:
        arrive() deals with the lines that arrived since (in the order they finished: values gets their outputs, and
        each with one gets its run) and gives what its Log says of them (tell), None if none did; arriving() says
        whether one has. Stopped, no new line is dealt with. A run --no-repeat leaves as it was is none of them
        (_leave_items)."""
        self._leave_items(group, lambda k: f"[line {names[k]}]")
        waiting[:] = [k for k in waiting if k not in group.left]

        def line_place(k: int) -> tuple:  # (line order: where the line reaches it on the canvas, top to bottom)
            ui = self.flow.blocks[edges[k].src].ui
            return ui.get("y", 0), ui.get("x", 0)

        def ended_line(k: int) -> bool:  # (one taking no part in this run ended in the run it carries on from)
            src = edges[k].src
            return given is not None or src in self.settled and src not in self.lines_open or src not in self.taking_part

        def arriving() -> bool:
            return not (self.cancel.is_set() or self.crashed) and any(ended_line(k) for k in waiting)

        def arrive():
            arrived = [k for k in waiting if ended_line(k)] if arriving() else []
            arrived.sort(key=lambda k: (1, self.ended.index(edges[k].src), "") if edges[k].src in self.settled
                         else (0, self.earlier_ends.get(edges[k].src, "") if as_finished else "", line_place(k)))
            said, runs = [], {}
            for k in arrived:
                waiting.remove(k)
                source = (edges[k].src, edges[k].src_port)
                if given is None and source in self.outputs:
                    values[k] = self.outputs[source]
                if k in values:
                    runs[group.add(k, f"[line {names[k]}]", names[k])] = k
                    continue
                group.other += 1
                failed = self._failed_lines([edges[k]])
                self.failures.update(self.before_unhandled.get(edges[k].src, ()))
                said.append(f"{names[k]} has no run: " + ("; ".join(failed) if failed else "something before it "
                            "failed" if edges[k].src in self.blocked else "it delivered nothing"))
            if not waiting:
                group.rounds.close()

            def tell(starting: list) -> list:
                return [("INFO", m) for m in said] + [("INFO", f"{names[k]} arrived: " + (
                    "it gets no run, as a run failed" if group.rounds.state(j) == rounds.NOT_RUN else
                    "its run starts" if j in starting else "its run waits for its turn")) for j, k in runs.items()]
            return tell if arrived else None

        return arrive, arriving

    def _per_line_end(self, spec, group: _Group, edges: list, names: list, values: dict, leaving: list,
                      given: dict | None, started: float) -> tuple:
        """How a Merger set to each line as it finishes ends once its lines were dealt with: stopped; as when it joins
        (no line delivered); failed, listing the lines and runs that failed (_group_failed); or done."""
        merger, n, records = spec.id, len(edges), group.records
        inputs = given or ({LINES: {f"{edges[k].src}.{edges[k].src_port}": values[k] for k in sorted(values)}}
                           if values else {})
        if self.cancel.is_set():
            self.emit({"event": "block_finished", "block": merger, "status": "cancelled", "attempts": 1})
            return "cancelled", {}, records
        if not values:  # as when it joins: it fails naming the lines that failed, or is skipped saying why
            verdict = self._gather(merger) if given is None else Failed("lines: no line's output arrived")
            return (None, {}, None) if verdict is None else (*self._fail(spec, 1, verdict, inputs), records)
        ran = [k for k in range(n) if records[k] is not None and records[k][1] == "success"]
        produced = {"value": PerLine((names[k], values[k]) for k in sorted(values))}  # (the Merger's output)
        lines = [(k, why) for k in range(n) if k not in values and (why := self._failed_lines([edges[k]]))]
        failed = group.failed()
        if lines or failed:
            listed = [{"line": names[k], "index": k + 1, "error": "; ".join(why), "tries": 0} for k, why in lines] + [
                group.entry(j, k, line=names[k], index=k + 1) for j, k in failed]
            if group.mode != rounds.STOP:
                self._pass_on_runs(merger, group.part, ran, leaving, names, records)
            error = "; ".join(self._failed_lines(edges) + [group.why(k) for _, k in failed])
            return (*self._group_failed(spec, group, error, listed, produced, inputs), records)
        self._pass_on_runs(merger, group.part, ran, leaving, names, records)
        self.emit({"event": "log", "block": merger, "level": "INFO",
                   "message": f"{n} line{'s' if n != 1 else ''} done"})
        self._succeeded(merger, produced, started, inputs=self._came_in(spec, inputs))
        return "success", produced, records

    def _pass_on_runs(self, merger: str, part: set, ran: list, leaving: list, names: list, records: list):
        """What leaves the runs that worked (`ran`), by line, for the blocks after them; kept over the lines too."""
        gave: dict = {b: {} for b in self._at_level(part)}
        for source in leaving:  # what leaves the runs: by line
            missing = [names[k] for k in ran if source not in records[k][2]]
            if missing:
                self.emit({"event": "log", "block": merger, "level": "WARNING", "message": (
                    f"nothing left {source[0]}.{source[1]} in the run{'s' if len(missing) > 1 else ''} for "
                    f"{', '.join(missing)}: what comes after the runs gets nothing from it")})
            else:
                self.outputs[source] = gave.setdefault(source[0], {})[source[1]] = PerLine(
                    (names[k], records[k][2][source]) for k in ran)
        # Each run keeps its blocks' results in its own folder; kept here over the lines, they are there for a block
        # after the runs run on its own from this run (which may not have run it, e.g. a run of only the Merger).
        for block, by_line in gave.items():
            self._keep_outputs(block, by_line, status="success")

    def _run_one(self, block_id: str):
        if self.cancel.is_set():
            self.emit({"event": "block_finished", "block": block_id, "status": "cancelled"})
            return
        alone = block_id in (self.only, self.run_from)  # its inputs were worked out for this run
        each_line = block_id in self.each_line  # (its lines arrive as it runs)
        inputs = (Failed(f"the run cannot go on: it waits for {self.ending[block_id]}") if block_id in self.ending
                  else self.only_inputs if alone else {} if each_line else self._gather(block_id))
        if inputs is None:
            return
        self.ran.add(block_id)
        if alone:  # what it gets (maybe values you chose), saved before it can change them; not its typed values: a
            # re-run from this run gives them as the flow has them then (none, once cleared)
            typed_now = set(self.flow.blocks[block_id].inputs) - set(self.only_typed)
            self._keep_outputs(block_id, {k: v for k, v in inputs.items() if k not in typed_now}, KEPT_INPUTS,
                               typed=self.only_typed, came=self.only_came)
            self.brought = {name: _by_edge(inputs[name], came) for name, came in self.only_came.items()}
        spec = self.flow.blocks[block_id]
        # A Loop's: each item's (item, status, result, tries); a Merger's each line: each line's (output, status, what
        # its run gave, tries). For running from it again.
        records = None
        if isinstance(inputs, Failed):  # (a Merger: a line failed; or what it waits for can never come)
            status, produced = self._fail(spec, 0, inputs, {})
            if each_line:  # (no line ran the blocks it runs once per line)
                self._skip_per_line(block_id, blocked=True)
        elif spec.type == LOOP:
            status, produced, records = self._run_loop(spec, inputs)
        elif each_line:
            status, produced, records = self._run_per_line(spec, inputs if alone else None)
            if status != "cancelled" and not any(records or ()):  # (it failed or was skipped: no line ran them)
                self._skip_per_line(block_id, blocked=status == "failed" or block_id in self.blocked)
            if status is None:  # (skipped, as when it joins)
                self.ran.discard(block_id)
                self.blocked |= self._at_level(self.each_line[block_id]) if block_id in self.blocked else set()
                return
        else:
            status, produced = self._run_single(spec, inputs)
        self._keep_outputs(block_id, produced if records is None else
                           {**produced, ITEM_RESULTS: records, MADE: _saved(self.workspace, block_id).get(MADE)},
                           status=status)
        if status == "success":  # (kept now, and not before: should the run end first, it may have happened, RL-15)
            self._keep_outcome(block_id, None)
            _forget(self.workspace / block_id / KEPT_EARLIER)  # (all it wrote is from a try that worked)
        if status == "failed":
            self.failures.add(block_id)
            if set(produced) <= {ERROR_PORT}:  # (nothing passed on: the blocks after it do not run, nor those it
                self.blocked.add(block_id)  # runs once per line; a group that passes on what worked is not blocked)
                self.blocked |= self._at_level(self.each_line.get(block_id, set()))
        for port, value in produced.items():
            self.outputs[(block_id, port)] = value

    def _gather(self, block_id: str) -> dict | Failed | None:
        """The block's inputs from the blocks before it; None (and it is skipped) when it cannot run; for a Merger
        waiting for a line that failed, the failure it fails with."""
        # A run-after connection from a block taking no part in the run does not hold it back. (A Loop's result is
        # for each item, from the blocks inside it.)
        incoming = [e for e in self.flow.edges if e.dst == block_id and not from_inside(self.flow, e)
                    and not (e.dst_port == AFTER and e.src in self.outside)]
        merger = self.flow.blocks[block_id].type == MERGER
        incoming = self._without_gone(block_id, incoming)
        if merger and (failed := self._failed_lines(incoming)):
            return Failed("; ".join(failed))
        # What the blocks inside a Loop take from outside it holds the Loop back too.
        around = [e for e in self.flow.edges if self.flow.blocks[block_id].type == LOOP and e.src in self.flow.blocks
                  and block_id in containers(self.flow, e.dst)
                  and block_id not in [e.src, *containers(self.flow, e.src)]]
        # Nothing downstream of a failure runs: an edge from a normal output of a failed block (or of
        # a block skipped because of a failure) stops this block. Error outputs are the way out.
        if any(e.src in self.blocked and e.src_port != ERROR_PORT for e in incoming + around):
            self.failures.update(f for e in incoming + around if e.src_port != ERROR_PORT
                                 for f in self.before_unhandled.get(e.src, ()))
            self.blocked.add(block_id)
            self._keep_outputs(block_id, {}, status=BLOCKED)
            self.emit({"event": "block_finished", "block": block_id, "status": "skipped",
                       "summary": "something before it failed"})
            return None
        in_ports = self._input_ports(self.flow.blocks[block_id])
        inputs, ready, after_failure, empty = {}, True, False, {}
        for name in dict.fromkeys(e.dst_port for e in incoming):
            port = in_ports.get(name)
            edges = [e for e in incoming if e.dst_port == name]
            delivered = [(e, self.outputs[(e.src, e.src_port)]) for e in edges if (e.src, e.src_port) in self.outputs]
            missing = [e for e in edges if (e.src, e.src_port) not in self.outputs]
            # Usually every connected edge must deliver; an any_of input needs just one (paths that
            # meet after an If, or the error outputs of several blocks going to one handler).
            if not delivered or (missing and not getattr(port, "any_of", False)):
                ready = False
                after_failure |= any(e.src in self.blocked for e in missing)
                self.failures.update(f for e in missing for f in self.before_unhandled.get(e.src, ()))
                empty[name] = missing
                continue
            inputs[name] = _arriving(port, edges, delivered)
        by_line = merger and any(isinstance(v, PerLine) for v in inputs.get(LINES, {}).values())
        if by_line:  # (it closes the runs of a Merger set to each line as it finishes)
            inputs[LINES] = _by_line(inputs[LINES])
        if not ready:
            if after_failure:  # it did not get its input because something before it failed
                self.blocked.add(block_id)
            self._keep_outputs(block_id, {}, status=BLOCKED if after_failure else SKIPPED)
            first = next(iter(empty))
            lines = [e for e in incoming if e.dst_port == LINES]  # (a Merger's: named as it names them)
            why = "something before it failed" if after_failure else (
                "nothing reached its run-after" if first == AFTER else
                "nothing arrived from " + ", ".join(e.src if [x.src for x in lines].count(e.src) == 1 else
                                                    f"{e.src}.{e.src_port}" for e in empty[first])
                if merger and first == LINES else f"nothing reached its '{first}' input")
            self.emit({"event": "block_finished", "block": block_id, "status": "skipped", "summary": why})
            return None
        try:  # its typed values, as if a line brought each
            return {**inputs, **_typed(self.flow.blocks[block_id].inputs, self.values, inputs, set(in_ports) - {AFTER},
                                       {e.dst_port for e in incoming}, self.home.get_secret)}
        except Failed as e:
            return e

    def _without_gone(self, block_id: str, incoming: list) -> list:
        """The edges into a block but, into a Merger's lines, those of the lines that failed for good in a group of
        lines in "go on with the others" or "try it again after the others": kept in gone (it fails listing them,
        _run_gone)."""
        gone = [e for e in incoming if e.dst_port == LINES and (e.src, e.src_port) not in self.outputs
                and (place := self.line_places.get(e.src)) is not None and place[0].mode != rounds.STOP
                and place[0].rounds.state(place[1]) in (rounds.FAILED, rounds.NEVER, rounds.GIVEN_UP, rounds.NEEDS_YOU)]
        if not gone or self.flow.blocks[block_id].type != MERGER:
            return incoming
        self.gone[block_id] = gone
        return [e for e in incoming if e not in gone]

    def _run_single(self, spec, inputs) -> tuple[str, dict]:
        """Run a block that runs once here (no Loop, no Merger set to each line as it finishes): a Merger joining lines
        of which some failed for good (_run_gone); one --no-repeat leaves as it was (_leave); any other (_run_block)."""
        if spec.id in self.gone:
            return self._run_gone(spec, inputs)
        left = next((e for e in self.left if e["group"] is None and e["block"] == spec.id), None)
        return self._run_block(spec, inputs) if left is None else self._leave(spec, left)

    def _leave(self, spec, entry: dict) -> tuple[str, dict]:
        """--no-repeat: block `spec`, whose try in the run this one carries on from may have happened (`entry`,
        may_repeat), is not run again: it needs you, as there, and the Log says what for; nothing leaves it, not even
        its error output, so the blocks after it do not run."""
        needs = self.needs[spec.id] = redact(_needs_you(entry))
        message = self.errors[spec.id] = f"needs you: {needs} (not run again)"
        self.emit({"event": "log", "block": spec.id, "level": "ERROR", "message": message})
        self.emit({"event": "block_finished", "block": spec.id, "status": rounds.NEEDS_YOU, "attempts": 0,
                   "error": message})
        return "failed", {}

    def _run_gone(self, spec, inputs) -> tuple[str, dict]:
        """A Merger joining lines of which some failed for good (_without_gone): it fails, listing them on its error
        output, and passes on the outputs of the others ({line name: output}). Their failures are its own now: its
        error output handles them."""
        merger, gone = spec.id, self.gone[spec.id]
        self.emit({"event": "block_started", "block": merger, "attempt": 1, "inputs": self._came_in(spec, inputs)})
        edges = [f"{e.src}.{e.src_port}" for e in self.flow.edges if e.dst == merger and e.dst_port == LINES]
        names, got = line_names(edges), inputs.get(LINES) or {}
        value = {names[k]: got[edge] for k, edge in enumerate(edges) if edge in got}
        listed, whys = [], []
        for group, j in dict.fromkeys(self.line_places[e.src] for e in gone):
            key = group.keys[j]
            listed.append(group.entry(j, key, line=group.names[j], index=key + 1))
            whys.append(group.why(key))
            with self.changed:
                self.failures.difference_update(self.units[(group.block, key)])
        return self._fail(spec, 1, Failed("; ".join(whys), failed=listed), inputs, passed_on={"value": value},
                          needs=_first_of([entry["needs_you"] for entry in listed if "needs_you" in entry]))

    def _failed_lines(self, incoming: list) -> list[str]:
        """For a Merger: the failures, which no error output handles, of the lines it waits for that delivered nothing
        because of them ("load_costs failed: ..." for each). A failure before the lines it joins is none of theirs."""
        stopped = [e.src for e in incoming if e.dst_port == LINES and e.src in self.blocked
                   and (e.src, e.src_port) not in self.outputs]
        joined = [its for its in self.lines.values()  # the Splitters whose lines it joins
                  if any(e.src in blocks for e in incoming for _, blocks in its)]
        in_lines = {b for its in joined for _, blocks in its for b in blocks}
        failed = dict.fromkeys(f for src in stopped for f in self._failed_behind(src) if f in in_lines)
        return [f"{f} failed: {self.errors[f]}" if f in self.errors else f"{f} failed in the run this one carries on from"
                for f in failed if not any(e.src == f and e.src_port == ERROR_PORT and e.dst in self.taking_part
                                           for e in self.flow.edges)]

    def _skip_per_line(self, merger: str, blocked: bool):
        """The blocks a Merger set to each line as it finishes runs once per line, when no line ran them: skipped, as
        after a Merger that joins (because something before them failed, or nothing arrived)."""
        why = "something before it failed" if blocked else f"nothing arrived from {merger}"
        for b in [b for b in self.ordered if b in self._at_level(self.each_line[merger])]:
            self._keep_outputs(b, {}, status=BLOCKED if blocked else SKIPPED)
            self.emit({"event": "block_finished", "block": b, "status": "skipped", "summary": why})

    def _at_level(self, blocks: set[str]) -> set[str]:
        """Those of `blocks` this runner runs itself (not the blocks inside a Loop among them: the Loop runs those)."""
        return {b for b in blocks if self.flow.blocks[b].inside == self.loop}

    def _failed_behind(self, block: str) -> list[str]:
        """The failed blocks that stopped `block`: it, if it failed; else those before it (it was skipped because
        something before it failed)."""
        if block in self.errors:
            return [block]
        if block in self.before_unhandled:  # (before the blocks of a re-run: as the run it carries on from had it)
            return sorted(self.before_unhandled[block])
        return [f for e in self.flow.edges if e.dst == block and e.src in self.blocked and e.src_port != ERROR_PORT
                for f in self._failed_behind(e.src)]

    def _keep_outputs(self, block_id: str, produced: dict, file: str | None = None, status: str | None = None,
                      typed: dict | None = None, came: dict | None = None):
        """Save what the block produced and how it ended (or, with KEPT_INPUTS, what it got, which of
        those you typed and the connections the others came by), so it can later feed a re-run of a single
        block. Values holding a password, and texts you typed holding one, are never written to disk."""
        kept, withheld, passwords = {}, [], []
        stored = [(run.encode(), [form.encode() for form in forms])
                  for run, forms in relay.by_run(forms_of(list(REVEALED))).items()]

        def holds_one(data: bytes) -> bool:
            return any(run in data and any(form in data for form in forms) for run, forms in stored)

        for port, value in produced.items():
            value, secret = value if isinstance(value, _Marked) else _marked(value)
            try:
                data = pickle.dumps(value)
            except Exception:
                withheld.append(port)  # not something that can be saved (e.g. an open connection)
                continue
            # A password, or text built from one (e.g. "user:" + password, or a web address holding it), stays off
            # the disk.
            if secret or holds_one(data):
                withheld.append(port)
                passwords.append(port)
            else:
                kept[port] = value
        kept[WITHHELD], kept[PASSWORDS] = withheld, passwords
        if file is None:
            kept[RAN_IN] = self.run_id
        if status is not None:
            kept[STATUS] = status
            if same := self._gives_same(block_id, kept):
                kept[GAVE_SAME] = same
        if status == "success" and block_id in self.kept_out:
            kept[CHANGED_OUTSIDE] = True
        typed = {hole: text for hole, text in (typed or {}).items() if not holds_one(str(text).encode())}
        if typed:
            kept[TYPED] = typed
        if came:
            kept[CAME] = came
        _write_record(self.workspace / block_id / (file or KEPT_OUTPUTS), pickle.dumps(kept))

    def _gives_same(self, block_id: str, gives: dict) -> set[tuple[int, str]]:
        """In a run that leaves out a Loop, or a Merger set to each line as it finishes, that block `block_id` gives
        something to: by which of its outputs it `gives` the same now as in which earlier runs, {(run, output)}, of
        those the items kept there were made with (MADE). Found out here, once: two tables take long to compare, and
        the editor, which stands still meanwhile, looks often at what is old (kept_older)."""
        if not any(e.src == block_id and e.dst in self.outside for e in self.flow.edges):
            return set()
        ids = self.flow.result_ids()
        groups = [b for b in self.outside if self.flow.blocks[b].type in (LOOP, MERGER)]
        then = {(of[4], of[3]) for group in groups for made in _saved(self.workspace, group).get(MADE) or ()
                for of in made or () if len(of) == 5 and of[2] == ids[block_id] and of[4] is not None}
        return {(run, port) for run, port in then if port in gives and _gave(
            run_folder(self.home, run, ids) / block_id / KEPT_OUTPUTS, port, gives[port])}

    def _input_ports(self, spec) -> dict:
        cls = self.registry.get(spec.type)
        try:
            return all_ports(cls, block_config(cls, spec))[0]
        except Exception:
            return {}  # the block reports its config problem when it runs

    def _came_in(self, spec, inputs: dict) -> str:
        """What came into the block's input holes, in their order (_hole_lines): a connected one that got nothing says
        so (but a Loop's result, which the blocks inside it reach)."""
        connected = {e.dst_port for e in self.flow.edges if e.dst == spec.id and not from_inside(self.flow, e)}
        return _hole_lines({hole: inputs.get(hole) for hole in self._input_ports(spec)
                            if hole in inputs or hole in connected})

    def _run_block(self, spec, inputs) -> tuple[str, dict]:
        cls = self.registry.get(spec.type)
        try:
            if self.copies:  # its own copy of what it gets (see run)
                try:
                    inputs = copy.deepcopy(inputs)
                except Exception as e:
                    raise Failed(f"what it got cannot be copied ({type(e).__name__}: {e}); inside a Loop, and in a run "
                                 "with a Splitter's lines, each block gets its own copy of what it receives") from None
            config = block_config(cls, spec)
            in_ports, out_ports = cls.ports(config)
            connected = {e.dst_port for e in self.flow.edges if e.dst == spec.id}
            config = _filled(cls, config, self.values, inputs, set(in_ports) - {AFTER}, connected, self.home.get_secret)
            for name, port in in_ports.items():
                if port.kind == "table" and name in inputs and not isinstance(inputs[name], Table):
                    raise TypeError(f"input '{name}' expects a table, got {type(inputs[name]).__name__}")
            came = self._came_in(spec, inputs)  # (as it came: the block may change it)
        except Exception as e:
            self.reasons[spec.id] = failkind.SETTINGS
            return self._fail(spec, 0, self._not_run(spec, e), inputs)

        jar = self._session_cookies(spec) if spec.session and spec.type == API_REQUEST else None
        for attempt in range(1, spec.retry.max_attempts + 1):
            self.emit({"event": "block_started", "block": spec.id, "attempt": attempt, "inputs": came})
            attempt_cancel = threading.Event()
            ctx = self._context(spec, cls, config, attempt, attempt_cancel, jar)
            started = time.monotonic()
            try:
                own = inputs if AFTER in in_ports else {k: v for k, v in inputs.items() if k != AFTER}
                try:
                    result = self._attempt(cls(config), ctx, own, spec.timeout, attempt_cancel)
                finally:
                    if jar is not None:  # (after each request: the cookies' names and domains, never their values)
                        self.emit({"event": "log", "block": spec.id, "level": "INFO",
                                   "message": f"session {spec.session}'s cookies: {_cookie_names(_held(jar))}"})
                produced = self._check_outputs(result, out_ports, ctx)
                _scrub_tables(produced, self.workspace)
                previews = {p: preview(v) for p, v in produced.items()}
                # A Splitter given no value passes None on to its lines: not a value to show as if it were one.
                summary = ("its lines start with nothing: no value arrived" if spec.type == SPLITTER
                           and "value" not in own else _summary(produced, previews))
            except Exception as e:
                outcome = self._told_outcome(spec, cls, config, ctx, e)  # (also when stopped: how far it got)
                # Stopped: whatever the block raised as it stopped (e.g. a closed query or connection) is not a failure.
                if isinstance(e, Cancelled) or self.cancel.is_set():
                    self.emit({"event": "block_finished", "block": spec.id, "status": "cancelled", "attempts": attempt})
                    return "cancelled", {}
                delay = self._next_attempt(spec, cls, attempt, e, outcome)
                if delay is None:
                    return self._fail(spec, attempt, e, inputs, outcome)
                if self._retry_wait(spec.id, delay):
                    self.emit({"event": "block_finished", "block": spec.id, "status": "cancelled", "attempts": attempt})
                    return "cancelled", {}
                continue
            self._worked(spec, cls, config)
            self.emit({"event": "block_finished", "block": spec.id, "status": "success", "attempts": attempt,
                       "duration": round(time.monotonic() - started, 3), "summary": summary,
                       "tables": {where: path for p, v in produced.items()
                                  for where, path in _table_files(v, p).items()},
                       "previews": previews, "outputs": _hole_lines(produced, previews)})
            if has_done_output(cls, out_ports):
                produced[DONE] = True  # for blocks connected done -> after
            return "success", produced
        raise AssertionError("unreachable")

    def _context(self, spec, cls, config: dict, attempt: int, attempt_cancel: threading.Event, jar) -> Context:
        """The ctx of attempt `attempt` of block `spec` (of class `cls`, run with `config`), given the steps its earlier
        tries finished: in this run, or as kept on disk (a part-done try in the run this one carries on from, _kept_steps),
        and those of an earlier run it does again (KEPT_EARLIER). Should the run end before the try does (Stop, the run
        process dying), what it did stays on disk: each step of one that counts its steps as it is done (P17); for
        another whose try may happen outside, "may have happened" from the try's start, and from when it begins sending
        (RL-15)."""
        folder = self.workspace / spec.id
        done = self.steps[spec.id] if spec.id in self.steps else _kept_steps(folder)
        ctx = Context(
            block_id=spec.id, kept_by=spec.kept_by, attempt=attempt, params=self.values, as_of=self.now,
            functions=self.funcs, workspace=self.workspace / spec.id / f"attempt-{attempt}", home=self.home,
            emit=self.emit, run_cancel=self.cancel, attempt_cancel=attempt_cancel, answers=self.answers,
            cookies=jar, run_id=self.run_id, flow_path=str(self.flow.path),
            clock=self.clock, timeout=spec.timeout, done=done, earlier=_read_steps(folder / KEPT_EARLIER),
        )
        if cls.counts_steps:
            ctx.on_did = lambda step: _add_step(folder / KEPT_STEPS, step)
        elif cls.changes_outside(config):
            def keep(at: dt.datetime, what: str):
                self._keep_outcome(spec.id, {"outcome": failkind.MAY_HAVE, "at": at.isoformat(timespec="seconds"),
                                             "what": what})

            keep(ctx._clock.wall(), f"{spec.id} may already have done its work")
            ctx.on_sending = keep
        return ctx

    def _told_outcome(self, spec, cls, config: dict, ctx: Context, error: BaseException) -> dict | None:
        """The outcome of block `spec`'s try `ctx` that ended with `error` (_outcome), kept on disk (_keep_outcome),
        and the steps it did, for its next try (steps). The Log says what a part-done try did, and what may have
        happened (_may_have_said)."""
        outcome = _outcome(cls, config, ctx, error)
        self._keep_outcome(spec.id, outcome)
        self.steps[spec.id] = ctx.so_far()[0]
        said = None
        if outcome and outcome["outcome"] == failkind.PART_DONE:
            said = f"part done: {outcome['said']}"
        elif outcome and outcome["outcome"] == failkind.MAY_HAVE:
            said = self._may_have_said(spec, outcome, error)
        if said:
            self.emit({"event": "log", "block": spec.id, "level": "WARNING", "message": redact(said)})
        return outcome

    def _may_have_said(self, spec, outcome: dict, error: BaseException) -> str | None:
        """The Log's line on a try of block `spec` that may have happened (`outcome`) and ended with `error`: stopped,
        its error output handled, or the block marked safe to repeat, "may have happened: <what> at 09:02:13" (on one
        marked safe to repeat, that may be tried again, saying so); None for one that needs you (_ending says so)."""
        stopped, handled = isinstance(error, Cancelled) or self.cancel.is_set(), self._handled(spec.id)
        if not (stopped or handled or spec.safe_to_repeat):
            return None
        said = f"may have happened: {_needs_you(outcome)}"
        if stopped or handled or failkind.kind_of(error)[0] == failkind.NEVER:
            return said
        return said + "; it is marked safe to repeat, so it may be tried again"

    def _handled(self, block_id: str) -> bool:
        """Whether the block's error output goes to a block of this run."""
        return any(e.src == block_id and e.src_port == ERROR_PORT and e.dst in self.taking_part for e in self.flow.edges)

    def _worked(self, spec, cls, config: dict):
        """Block `spec` worked: its steps are over, and one that changes something outside is never run again in a try
        again of its item or line (kept_out). Its outcome is over once what it gave is kept (_run_one)."""
        self.steps.pop(spec.id, None)
        if cls.changes_outside(config):
            self.kept_out.add(spec.id)

    def _keep_outcome(self, block_id: str, outcome: dict | None):
        """Keep a "part done" or "may have happened" outcome in the block's KEPT_OUTCOME (beside its outputs), for
        Load run state and a next try by hand; any other (none, "nothing done": a try that worked) removes it. The try's
        steps kept as they were done (KEPT_STEPS) are in it now, or over."""
        import json

        path = self.workspace / block_id / KEPT_OUTCOME
        if outcome and outcome["outcome"] in (failkind.PART_DONE, failkind.MAY_HAVE):
            _write_record(path, json.dumps(outcome).encode("utf-8"))  # (escaped, as its steps: _add_step)
        else:
            _forget(path)
        _forget(path.parent / KEPT_STEPS)

    def _not_run(self, spec, error: BaseException) -> BaseException:
        """`error`, which stopped the block before it ran (its settings): it can never work, so with the block's Retry
        on, the Log says it is not tried again."""
        if spec.retry.max_attempts > 1:
            self.emit({"event": "log", "block": spec.id, "level": "ERROR",
                       "message": f"not tried again: {failkind.SETTINGS}"})
        return error

    def _next_attempt(self, spec, cls, attempt: int, error: BaseException, outcome: dict | None) -> float | None:
        """The seconds the block's own Retry waits after `error` ended attempt `attempt` (its `outcome`): its delay, or
        what the server asked when longer (RL-16). None when it makes no more attempts: that was the last one, the error
        is not tried again (_not_again), or the server asked for more than OWN_RETRY_MOST; the Log says why. Then why it
        is not tried again and what the server asked are kept for a group's try again (reasons, asks): the rounds weigh
        the server's ask themselves."""
        retry = spec.retry
        reason = _not_again(cls, retry, error, outcome, spec.safe_to_repeat)
        ask = failkind.wait_of(error) or 0.0
        own = reason or (f"the server asked to wait {rounds.in_words(ask)}, more than the "
                         f"{rounds.in_words(OWN_RETRY_MOST)} a block's own Retry waits" if ask > OWN_RETRY_MOST else None)
        failed = f"attempt {attempt}/{retry.max_attempts} failed: {_told(error)}"
        if attempt == retry.max_attempts or own is not None:
            if attempt < retry.max_attempts:
                self.emit({"event": "log", "block": spec.id, "level": "ERROR",
                           "message": f"{failed}; not tried again: {own}"})
            self.reasons[spec.id], self.asks[spec.id] = reason, ask
            return None
        delay = max(retry.delay_after(attempt), ask)
        self.emit({"event": "log", "block": spec.id, "level": "ERROR", "message": failed})
        self.emit({"event": "log", "block": spec.id, "level": "RETRY",
                   "message": f"waiting {round(delay, 3):g} s before attempt {attempt + 1}/{retry.max_attempts}"})
        return delay

    def _sharing(self, spec) -> list["_Runner"]:
        """This runner, then those around it, up to the one whose cookies the Session of the API Request `spec` holds:
        the run's own, or, the Session being inside a Loop, the one of the item of that Loop."""
        level, runners = self.flow.sessions.get(spec.session), [self]
        while (last := runners[-1]).parent is not None and (last.loop != level or last.parent.loop == last.loop):
            runners.append(last.parent)  # (a line's: the runner's whose line it is)
        return runners

    def _session_cookies(self, spec) -> http.cookiejar.CookieJar:
        """The cookie jar of the Session the API Request `spec` is inside: one for the run (for each item of a Loop the
        Session is inside), which the lines running at the same time share (it has a lock of its own). What it holds
        just before the block runs is kept with the block's outputs (KEPT_COOKIES), for running again from it. The run,
        and each item (or line) around the block's own, keep for all the group's requests what it held just before the
        first of them was sent there: for an item that has none of its own. A run that carries on from another (or an
        item's try after another) starts it with the cookies the Session held just before the first of its blocks to
        send a request did there, or as the newest run (or try) without that request left them (see pass_cookies_on),
        and the Log says so."""
        runners = self._sharing(spec)
        jars = runners[-1].jars
        with _SESSIONS:
            jar = jars.get(spec.session)
            if jar is None:
                jar = jars[spec.session] = http.cookiejar.CookieJar()
                files = [r.workspace / spec.id / KEPT_COOKIES for r in runners]
                kept = next((file for file in files if _kept_cookies(file) is not None), None)
                run, said = f"run #{self.inputs_from}", None
                for cookie in _kept_cookies(kept) if kept else ():
                    jar.set_cookie(cookie)
                if kept and kept not in self.cookies_now:  # (carried over)
                    said = (f"session {spec.session}'s cookies come from {run}, as they were after the newest run "
                            f"of the blocks before {spec.id}: {_cookie_names(_held(jar))}")
                elif not kept and self.inputs_from is not None and runners[-1].parent is None:
                    said = f"session {spec.session} starts with no cookies: {run} kept none for {spec.id}"
                if said:
                    self.emit({"event": "log", "block": spec.id, "level": "INFO", "message": said})
            held = _held(jar)
            keeping = [(self, spec.id), *(
                (around, b) for inner, around in zip(runners, runners[1:]) for b in inner.taking_part - around.sent
                if self.flow.blocks[b].type == API_REQUEST and self.flow.blocks[b].session == spec.session)]
            for runner, block in keeping:
                runner.sent.add(block)
        for runner, block in keeping:
            runner._keep_cookies(block, held)
        return jar

    def _keep_cookies(self, block: str, held: list):
        path = self.workspace / block / KEPT_COOKIES
        _write_record(path, pickle.dumps(held))
        self.cookies_now.add(path)

    def pass_cookies_on(self):
        """As the run (or an item's or a line's try) ends: the requests in a Session with cookies by now that it did
        not send (a block before one failed, say; or it ran only one block: those after that) keep the Session's cookies
        as they are now, in place of those from before. Run again from this run, each sends these (e.g. the new
        login's, not the one it sent last time)."""
        waiting = self.taking_part
        if self.only:  # (a Loop after it with the blocks inside it)
            after = _after(self.flow, self.registry, self.only)
            waiting = after | {b for b in self.flow.blocks if after.intersection(containers(self.flow, b))}
        for block in waiting - self.sent:
            spec = self.flow.blocks[block]
            if spec.type == API_REQUEST:  # (one in no Session: there is no jar)
                jar = self._sharing(spec)[-1].jars.get(spec.session)
                if jar is not None:
                    self._keep_cookies(block, _held(jar))

    def _fail(self, spec, attempts, error, inputs, outcome: dict | None = None,
              needs: str | None = None, passed_on: dict | None = None) -> tuple[str, dict]:
        """Block `spec` failed with `error` after `attempts` attempts (0: before it read its inputs): the Log and its
        error output, which also carries the last try's `outcome` (_outcome) when it has one. It ends "failed" or "needs
        you" (_ending; `needs`: what a group's item needs you for). `passed_on`: what its other outputs still give."""
        block_id = spec.id
        cls = self.registry.get(spec.type)
        # Scrubbed here too: the error goes on to error handlers, which may email it.
        # Blocks can attach a clearer report (Python Code: the code around the line, its variables); a failure the
        # block expects (Failed) has nothing to add to its message.
        message = redact(_told(error))
        tb = "" if isinstance(error, Failed) else redact(
            getattr(error, "details", None) or "".join(traceback.format_exception(error)))
        report = [f"{block_id} ({cls.title if cls else spec.type}) failed: {message}"]
        incoming = [e for e in self.flow.edges if e.dst == block_id and not from_inside(self.flow, e)]
        chosen = self.only_typed if block_id in (self.only, self.run_from) else {}  # (values you chose: by no line)
        typed = {hole: t for hole, t in spec.inputs.items() if hole not in chosen}
        if incoming or typed:
            report.append("Inputs:")
            for e in incoming:
                if block_id in (self.only, self.run_from):  # its inputs were worked out for this run (only_inputs)
                    value = (self.brought[e.dst_port].get((e.src, e.src_port), NO_VALUE) if e.dst_port in self.brought
                             else inputs.get(e.dst_port, NO_VALUE))  # typed (or left empty): by no connection
                else:
                    value = self.outputs.get((e.src, e.src_port), NO_VALUE)
                value = "(nothing arrived)" if value is NO_VALUE else inline(value)
                report.append(f"  {e.dst_port} ← {e.src}.{e.src_port}: {value}")
            for hole, t in typed.items():
                value = inputs.get(hole, NO_VALUE)
                report.append(f"  {hole} ← typed {t['type']}: "
                              + ("(nothing arrived)" if value is NO_VALUE else inline(value)))
        if tb:
            report.append(tb)
        self.errors[block_id] = message
        self.emit({"event": "log", "block": block_id, "level": "ERROR", "message": redact("\n".join(report))})
        passed_on = passed_on or {}
        failed = {ERROR_PORT: {"block": block_id, "error": message, "traceback": tb, "attempts": attempts,
                               **redact(getattr(error, "carried", {})), **({"outcome": outcome} if outcome else {})}}
        self.emit({"event": "block_finished", "block": block_id, "status": self._ending(spec, outcome, needs),
                   "attempts": attempts, "error": message,
                   "outputs": _hole_lines({**passed_on, **(failed if self._handled(block_id) else {})}),
                   **({"inputs": self._came_in(spec, inputs)} if attempts and block_id in self.each_line else {})})
        return "failed", {**failed, **passed_on}

    def _ending(self, spec, outcome: dict | None, needs: str | None) -> str:
        """How block `spec`, failed for good, ends (RL-15): "needs you" when its error output goes to no block and its
        last try may have happened (`outcome`), it not being marked safe to repeat, or one of its items needs you
        (`needs`); the Log then says what for, once. Else "failed" (STATUS stays "failed" either way). One that needs
        you, and one whose try may have happened or one of whose items needs you, its error output handled, is never
        run again in its item or line (kept_out; RL-14): a group keeps its items as they ended, needing you."""
        may_have = outcome is not None and outcome["outcome"] == failkind.MAY_HAVE
        if self._handled(spec.id):
            if may_have or needs is not None:
                self.kept_out.add(spec.id)
            return "failed"
        if may_have and not spec.safe_to_repeat:
            needs = _needs_you(outcome)
            self.emit({"event": "log", "block": spec.id, "level": "ERROR", "message": redact(f"needs you: {needs}")})
        if needs is None:
            return "failed"
        self.needs[spec.id] = redact(needs)
        self.kept_out.add(spec.id)
        return rounds.NEEDS_YOU

    def _attempt(self, block, ctx, inputs, timeout, attempt_cancel):
        """Run block.run in a worker thread so timeouts and cancellation stay responsive. Its Timeout counts from its
        start, or, for one whose Timeout is for its query alone, from when it sent it (Block.timeout_from_query)."""
        result: dict = {}
        done = threading.Event()

        def target():
            try:
                result["value"] = block.run(ctx, **inputs)
            except BaseException as e:  # handed back to the engine thread
                result["error"] = e
            finally:
                done.set()

        threading.Thread(target=target, name=f"block-{ctx.block_id}", daemon=True).start()
        started = time.monotonic()
        while not done.wait(0.05):
            if self.cancel.is_set():
                attempt_cancel.set()
                done.wait(STOP_GRACE_SECONDS)
                raise Cancelled()
            begun = ctx.query_sent if block.timeout_from_query else started
            if timeout and begun is not None and time.monotonic() > begun + timeout:
                attempt_cancel.set()
                # It gets its stop_seconds to end (Stop ends the wait at once). Finished then without having seen the
                # stop: its work is done, so keep it (a retry would redo it, e.g. send an email twice). One that saw
                # the stop may have returned part of its work.
                end = time.monotonic() + block.stop_seconds
                while not (done.wait(0.05) or self.cancel.is_set() or time.monotonic() > end):
                    pass
                if done.is_set() and "error" not in result and not ctx._saw_stop:
                    return result["value"]
                if not done.is_set() and block.still_running:  # (e.g. a query the database goes on with)
                    raise failkind.mark(TimeoutError(f"{block.timed_out(timeout)}; {block.still_running}"),
                                        failkind.NEVER, block.still_running)
                raise TimeoutError(block.timed_out(timeout))
        if "error" in result:
            raise result["error"]
        return result["value"]

    def _check_outputs(self, result, out_ports, ctx) -> dict:
        if result is None:
            return {}
        if not isinstance(result, dict):
            raise TypeError(f"run() must return a dict of outputs, got {type(result).__name__}")
        produced = {}
        for port, value in result.items():
            if port not in out_ports:
                raise ValueError(f"run() returned unknown output '{port}' (outputs: {', '.join(out_ports) or 'none'})")
            value = _as_tables(value, ctx, port)
            if out_ports[port].kind == "table" and not isinstance(value, Table):
                raise TypeError(f"output '{port}' must be a table, got {type(value).__name__}")
            produced[port] = value
        return produced


KEPT_OUTPUTS = "outputs.pickle"
KEPT_OUTCOME = "outcome.json"  # beside it: how far the block's last try got, when it was part done or may have happened
KEPT_STEPS = "steps.jsonl"  # beside it: each step its try now going did, a line each as it was done (_add_step)
KEPT_EARLIER = "earlier.jsonl"  # the steps its tries did in an earlier run, with what it got then (_carry_over)
ITEM_RESULTS = "__items__"  # with a Loop's outputs: each item's (item, status, result, tries), None for one not run
# (its item with each secret as *** (redact), to tell it from another when carrying on: None for one that did not work)
MADE = "__made__"  # beside them: what the items' results were made of (_made_of), {that: the items' indexes}, so that
# it is not written once more for each item; with what an item began with (_Runner._try): that alone
GAVE_SAME = "__gave_same__"  # {(run, output)}: the earlier runs in which the block gave the same by it (_gives_same)
RAN_IN = "__ran_in__"  # the run (its number) that gave a block's kept outputs, which later runs carry over
KEPT_INPUTS = "inputs.pickle"  # what a block run on its own got: its inputs then, not what came before it
KEPT_COOKIES = "cookies.pickle"  # an API Request inside a Session: the cookies it starts with when run from again
# (the Session's just before it was sent, in its item or line; for the run, and for each item or line around its own:
# just before the first request of its group was sent; one never sent: as its run, or item, left them.
# _session_cookies)
RECORD_SECONDS = 10.0  # how long the writing of one of these waits for a program that has it open (Windows)
STATUS = "__status__"  # how the block ended: success | failed | BLOCKED
BLOCKED = "blocked"  # skipped because something before it failed
SKIPPED = "skipped"  # skipped for another reason (e.g. a path not taken)
TYPED = "__typed__"  # inputs you typed, as you typed them
CAME = "__came__"  # the connections the other inputs came by (see _came)
STALE = "__stale__"  # not current: a block before it ran again on its own since, or a re-run of it ended before it did
WITHHELD = "__withheld__"  # outputs that were produced but not saved (passwords, things that cannot be saved)
PASSWORDS = "__passwords__"  # of those, the ones not saved because they held a password
# It worked and may have changed something outside, as its settings said once filled (_worked): carrying on, it is not
# run again in its item (_saved_try).
CHANGED_OUTSIDE = "__changed_outside__"


# What a placeholder can write into a setting: a single value (a bool is an int; a datetime is a date).
SINGLE_VALUES = (str, int, float, decimal.Decimal, dt.date, dt.time)


def _filled(cls, config: dict, params: dict, inputs: dict, data_inputs: set, connected: set, secret) -> dict:
    """The block's config with the placeholders of its templated settings filled in (validate checked their names): a
    flow parameter, or what arrived at the block's data input of that name (not in SQL code), and a reference
    {{secret:CARD.key}} with secret(CARD.key); a number setting written with placeholders is then read as its number.
    Raises Failed, naming the setting, for one it cannot fill."""
    def fill(label: str, text: str, own: set) -> str:
        return _fill(label, text, params, inputs, own, connected, secret)

    filled = dict(config)
    for key, f in cls.config.items():
        if not f.template:
            continue
        value, label = config[key], setting_label(key, f)
        sql = isinstance(f, fields.Code) and f.language == "sql"
        own = set() if sql else data_inputs  # SQL code: flow parameters only
        if isinstance(value, list):  # (a table's rows, fields.KeyValues: in each key and value)
            filled[key] = [{k: fill(label, v, own) if k in ("key", "value") else v for k, v in item.items()}
                           if isinstance(item, dict) else fill(label, item, own) for item in value]
        elif isinstance(value, str):
            filled[key] = fill(label, value, own)
            if isinstance(f, (fields.Int, fields.Float)):  # (one written without placeholders is a number already)
                filled[key] = _number(f, label, value, filled[key])
    return filled


def _fill(label: str, text: str, params: dict, inputs: dict, own: set, connected: set, secret) -> str:
    """`text` (of what `label` names) with its {{name}} filled in once: a flow parameter, or what arrived at the
    block's data input of that name (`own`: those it can name; `inputs`: what arrived; `connected`: those with a line);
    a reference {{secret:CARD.key}} with secret(CARD.key) (Home.get_secret). Raises Failed, naming `label`, for one it
    cannot fill."""
    values = dict(params)
    for name in sorted(P.template_names(text) & own):
        if name not in inputs:
            why = "nothing arrived at" if name in connected else "nothing is connected to"
            raise Failed(f"{label}: {{{{{name}}}}}: {why} the input {name}")
        value = values[name] = inputs[name]
        if not isinstance(value, SINGLE_VALUES):
            got = ("a table" if isinstance(value, Table) or Table.is_frame(value) else
                   "None" if value is None else f"a {type(value).__name__}")
            raise Failed(f"{label}: {{{{{name}}}}}: the input {name} got {got}, but only a single value (text, a "
                         "number, a date or time, yes/no) can be written into a setting")
    try:
        return P.render(text, values, secret)
    except (ValueError, CredentialError) as e:
        raise Failed(f"{label}: {e}") from None


def _typed(typed: dict, params: dict, inputs: dict, own: set, connected: set, secret) -> dict:
    """What a block's typed values (`typed`: {input: {type, value}}, see flow.BLOCK_KEYS) give it, as if a line brought
    each: its value converted to its type as a flow parameter's value is, then {{name}} in a text, or in each item of a
    list, filled once as in a setting (_fill: `inputs` are what the lines into the block brought). Raises Failed naming
    the input (Validate refuses most of these before a run)."""
    found = {}
    for hole, t in typed.items():
        label = f"the value typed for the input {hole}"
        try:
            value = P.coerce(t["type"], t["value"])
        except (ValueError, TypeError) as e:
            raise Failed(f"{label}, {t['value']!r} as {t['type']}: {e}") from None
        if isinstance(value, str):
            value = _fill(label, value, params, inputs, own, connected, secret)
        elif isinstance(value, list):
            value = [_fill(label, item, params, inputs, own, connected, secret) if isinstance(item, str) else item
                     for item in value]
        found[hole] = value
    return found


def _number(f, label: str, written: str, text: str):
    """The number a number setting written as `written` takes, filled in as `text`, within its own limits."""
    whole = isinstance(f, fields.Int)
    try:
        number = int(text) if whole else float(text)  # (spaces around it ignored)
    except ValueError:
        raise Failed(f"{label}: {written} gave {text!r}, which is not a {'whole ' if whole else ''}number") from None
    try:
        return f.coerce(number)
    except ValueError as e:  # e.g. an Int's minimum
        raise Failed(f"{label}: {written} gave {text!r}: {e}") from None


def _items_of(value) -> list:
    """A Loop's items: a list's elements, or a table's rows, each a dict of its columns. Anything else fails it (a text
    is not run letter by letter)."""
    if isinstance(value, Table):
        return value.scan().collect().to_dicts()
    if isinstance(value, (list, tuple)):
        return list(value)
    got = "None" if value is None else f"a {'text' if isinstance(value, str) else type(value).__name__}"
    raise Failed(f"items: a Loop runs once per item of a list (or per row of a table), but got {got}: "
                 f"{inline(value, 80)}")


def _same(a, b) -> bool:
    """Whether two items are the same, also made again: of the same type (1 is not 1.0, nor True) and holding the same,
    in lists, dicts and tables too (two that cannot be compared are not)."""
    try:
        if type(a) is not type(b):
            return False
        if isinstance(a, dict):
            return a.keys() == b.keys() and all(_same(value, b[key]) for key, value in a.items())
        if isinstance(a, (list, tuple)):
            return len(a) == len(b) and all(map(_same, a, b))
        if isinstance(a, Table):
            return a.holds_same(b)
        # (pickled: nan is nan, 1.0 not 1.00; a set's texts may come in another order)
        return pickle.dumps(a) == pickle.dumps(b) or isinstance(a, (set, frozenset)) and a == b
    except Exception:
        return False


def _began_with(there: dict, given: dict) -> bool:
    """Whether an item began with what it gets now, `given` ({(its group, port): value}); `there`: what is kept of it
    as it began (_Runner._try; {}: nothing)."""
    return all(port in there and _same(_map_marks(there[port], Table), redact(value))
               for (_, port), value in given.items())


def _holds_secret(value) -> bool:
    if isinstance(value, SecretStr):
        return not isinstance(value, HiddenStr)
    if isinstance(value, dict):
        return any(_holds_secret(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_holds_secret(v) for v in value)
    return False


class _Marked(NamedTuple):
    """A value as it is kept (_Runner._keep_outputs): its tables as marks, and whether it holds a password."""
    value: object
    secret: bool


def _marked(value) -> _Marked:
    return _Marked(_tables_to_marks(value), _holds_secret(value))


NO_VALUE = object()  # an input you left empty: the block gets no value for it


def _held(jar: http.cookiejar.CookieJar) -> list:
    """The cookies in a Session's jar, read while no request of a line running meanwhile changes them."""
    with jar._cookies_lock:  # (the lock http.cookiejar takes itself as requests send cookies and responses set them)
        return list(jar)


def _cookie_names(cookies: list) -> str:
    """Cookies as the Log tells them: their names and domains, never their values."""
    return ", ".join(f"{c.name} ({c.domain})" for c in cookies) or "none"


def input_ports(flow: Flow, registry, only: str) -> dict:
    if only not in flow.blocks:
        raise ValueError(f"there is no block named '{only}'")
    spec = flow.blocks[only]
    cls = registry.get(spec.type)
    return all_ports(cls, block_config(cls, spec))[0] if cls else {}


class RunFolder:
    """The folder of an earlier run in which blocks had other names than now (run_folder): `/` with the name a block
    has now gives what the run kept of it, `now` the name it has now of what the run called `block`."""

    def __init__(self, path: Path, then: dict[str, str], ids: dict[str, str]):
        was = {kept_by: block for block, kept_by in then.items()}  # (of the others there, the id is the name)
        self.path = path
        self.then = {b: was.get(kept_by, NO_BLOCK if kept_by in then else kept_by) for b, kept_by in ids.items()}
        self._now = {block: b for b, block in self.then.items()}

    def __truediv__(self, block: str) -> Path:
        return self.path / self.then.get(block, block)

    def is_dir(self) -> bool:
        return self.path.is_dir()

    def now(self, block: str) -> str | None:
        """None: it is not in the flow any more, and another block has its name."""
        return self._now.get(block, None if block in self.then else block)


NO_BLOCK = "-"  # no block's folder in a run's


def run_folder(home, run_id: int, ids: dict[str, str]) -> Path | RunFolder:
    """The folder of run `run_id`, to read by the names the blocks of the flow have now (`ids`: result_ids): it finds
    what the run kept of a block renamed since, and nothing for a new block that has another's name."""
    path = home.runs_dir / str(run_id)
    with contextlib.closing(History(home.history_db)) as history:
        then = history.block_ids(run_id)
    folder = RunFolder(path, then, ids)  # (the plain folder only when each block has the name it had there)
    return path if all(folder.then[b] == b for b in ids) else folder


def _then_and_now(run_dir: Path | RunFolder) -> tuple:
    """A run's folder itself, and the function giving the name now of what the run called a block (RunFolder.now)."""
    return (run_dir.path, run_dir.now) if isinstance(run_dir, RunFolder) else (run_dir, str)


def _write_record(path: Path, data: bytes):
    """Write a record a run keeps (KEPT_OUTPUTS, KEPT_INPUTS, KEPT_COOKIES, KEPT_OUTCOME), in its folder (made if need
    be). It is whole at any moment, as it was or as it is now, whoever reads it (_read_record), also when the run's
    process dies meanwhile: it is written beside it first, then takes its place in one step. OSError: it is as it was,
    e.g. the disk is full, or (on Windows) another program kept it open for RECORD_SECONDS."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{threading.get_native_id()}.part")  # (each thread its own)
    try:
        try:
            part.write_bytes(data)
        except OSError as e:
            raise OSError(f"{path} could not be saved: {e.strerror or e}") from e
        _put_in_place(part, path, RECORD_SECONDS)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink()
        raise


def _read_record(path: Path) -> bytes | None:
    """What a record a run keeps (_write_record) holds; None: it is not there. On Windows one taking its place this
    instant cannot be read, or is not found though it is there: it is read again for a second, then PermissionError (or
    FileNotFoundError)."""
    if not path.exists():
        return None
    for attempt in range(20):
        try:
            return path.read_bytes()
        except (PermissionError, FileNotFoundError):
            if attempt == 19:
                raise
            time.sleep(0.05)


def _saved(run_dir: Path | RunFolder, block: str) -> dict:
    data = _read_record(run_dir / block / KEPT_OUTPUTS)
    return {} if data is None else pickle.loads(data)


def _earlier_items(run_dir: Path | RunFolder, group: str, items: list) -> dict:
    """Running from a Loop (or only it), carrying on from the run (or the try) whose folder is `run_dir`; likewise a
    Merger set to each line as it finishes: which of its `items` now succeeded there, with the results they gave and
    their tries ({index: (result, tries)}); not one whose tables are gone."""
    found = {}
    for k, record in enumerate((_saved(run_dir, group).get(ITEM_RESULTS) or [])[:len(items)]):
        if record is not None and record[1] == "success" and _same(_map_marks(record[0], Table), redact(items[k])):
            result = _map_marks(record[2], Table)
            if all(Path(path).exists() for path in _table_files(result, RESULT).values()):
                found[k] = (result, record[3])
    return found


def _line_values(edges: list, got) -> dict:
    """What each of a Merger's lines (`edges`: the connections into its lines) brought, out of what its lines `got`: by
    block.output, as it arrives; or, typed, by the line's name. {the line's index: value}."""
    sources, found = [f"{e.src}.{e.src_port}" for e in edges], {}
    for k, names in enumerate(zip(sources, line_names(sources))):
        key = next((key for key in names if isinstance(got, dict) and key in got), None)
        if key is not None:
            found[k] = got[key]
    return found


def _made_of(flow: Flow, run_dir: Path | RunFolder, group: str, part: set[str]) -> frozenset:
    """What the results of a group's items (a Loop's, or the runs of a Merger set to each line as it finishes) are made
    of, but for the items: the blocks `part` it runs for each, by what their results are kept by, with their typed
    values; and what is connected into them and into the Loop, from a block outside it with the run that gave its
    outputs. Kept with an item's result, it tells one made otherwise than now (_mixes). As anywhere, other settings (a
    code you mended) do not count."""
    ids = flow.result_ids()
    return frozenset({(ids[b], repr(redact(flow.blocks[b].inputs))) for b in part} | {
        (ids[e.dst], e.dst_port, ids[e.src], e.src_port,
         None if e.src in part | {group} else _saved(run_dir, e.src).get(RAN_IN))
        for e in flow.edges if e.dst in part or e.dst == group and e.dst_port in (ITEMS, RESULT)})


def _made_with(saved: dict, k: int) -> frozenset:
    """What the result of item `k` was made of (MADE), of a group's outputs as `saved` keeps them (not known, in a run
    of an older version: nothing)."""
    return next((made for made, keys in (saved.get(MADE) or {}).items() if made and k in keys), frozenset())


def kept_older(flow: Flow, registry, home, run_id: int, group: str, items: list | None = None) -> tuple[str, dict]:
    """What carrying on from `group`, a Loop or a Merger set to each line as it finishes, keeps of run `run_id` though
    it was made with what a block outside it gave before that ran again and gave something else, its items being
    `items` now (None: as they were there): how many items do, as the question before it and the Log say it ("":
    none), and those blocks, by name, each with the run it ran again in. An item an older version kept, without what it
    was made of, is not among them: nothing is known of it. (Nor is one that did not succeed: as such a block runs
    again, what that item did is left behind, _carry_over, and it runs from the start.)"""
    ids, run_dir = flow.result_ids(), run_folder(home, run_id, flow.result_ids())
    named, saved = {kept_by: block for block, kept_by in ids.items()}, _saved(run_dir, group)
    kept = [k for k, record in enumerate(saved.get(ITEM_RESULTS) or []) if record and record[1] == "success"] \
        if items is None else _earlier_items(run_dir, group, items)
    gave_in = {of[:4]: of[4] for of in _made_of(flow, run_dir, group, run_part(flow, registry, only=group) - {group})
               if len(of) == 5 and of[0] != ids[group] and of[1] != AFTER}  # (what a block outside gives: in which run)

    @functools.cache
    def old(of: tuple) -> bool:
        if (ran := gave_in.get(of[:4])) is None or of[4] in (None, ran):
            return False
        return (of[4], of[3]) not in _saved(run_dir, named[of[2]]).get(GAVE_SAME, ())  # (found out by the run `ran`)

    olds = [found for k in kept if (found := {of for of in _made_with(saved, k) if old(of)})]
    by = dict(sorted((named[of[2]], gave_in[of[:4]]) for of in frozenset().union(*olds)))
    gave = " or ".join(f"{block} gave before it ran again in run #{run}" for block, run in by.items())
    return f"{len(olds)} of them keep{'s' if len(olds) == 1 else ''} results made with what {gave}" if by else "", by


def carries_on_older(flow: Flow, registry, home, run_id: int, loop: str) -> str:
    """What carrying the Loop `loop` on from run `run_id`, with the same inputs, would keep that is old, as kept_older
    says it ("": nothing, or it is refused: that says why)."""
    try:
        params = P.resolve(flow.params, {}, run_clock(flow, home)[1])
        items = _items_of(_only_inputs(flow, registry, home, loop, run_id, {}, {}, params)[0].get(ITEMS))
    except (ValueError, Failed):
        return ""
    return kept_older(flow, registry, home, run_id, loop, items)[0]


def _gave(then: Path, port: str, now) -> bool:
    """Whether a block gave `now`, as it is kept (_keep_outputs), by `port` in an earlier run too, as its file `then`
    keeps it; no, when that was not kept, or is gone."""
    try:  # (both as read back: an object may pickle otherwise before it was)
        return _same(*(_map_marks(pickle.loads(data)[port], Table) for data in (
            _read_record(then), pickle.dumps({port: now}))))
    except Exception:
        return False


def not_kept(run_dir: Path, block: str) -> dict[str, str]:
    """The outputs of `block` that a run's folder `run_dir` does not hold although the block produced them, each with
    why: {output: why}. None that can be read (e.g. its value's type is unknown here): {}."""
    try:
        saved = _saved(run_dir, block)
    except Exception:
        return {}
    return {port: f"it {_why_not_kept(saved, port)}" for port in saved.get(WITHHELD, ())}


def _kept_cookies(file: Path) -> list | None:
    """The cookies kept in `file` (KEPT_COOKIES); None: none were kept, or they were another item's (_begin_anew)."""
    data = _read_record(file)
    return None if data is None else pickle.loads(data)


def _kept_outcome(folder: Path) -> dict | None:
    """The outcome kept in a block's folder (KEPT_OUTCOME); None: none, also when it was emptied (_forget). One that
    cannot be read (damaged, or another program lets nobody read it) is "may have happened", saying so, as of the last
    change in the folder: going on without it would do again, unasked, what may already have happened."""
    import json

    path = folder / KEPT_OUTCOME
    try:
        data = _read_record(path)
        return json.loads(data) if data else None
    except (OSError, ValueError):
        at = dt.datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds")
        return {"outcome": failkind.MAY_HAVE, "at": at, "what": f"{folder.name} may already have done its work (what "
                                                                f"it did cannot be read in {path})"}


def _add_step(path: Path, step: dict):
    """Keep one step a block did (Context.did) at the end of its KEPT_STEPS, as one line written at once: a crash can
    cut off only that line, which _read_steps then leaves out. Written whole, or OSError (a raw write may take only part
    of it); in the file once this returns. Appending costs the same for the 1000th file as for the first; other programs
    may read the file meanwhile."""
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as f:
        f.write((json.dumps(redact(step)) + "\n").encode("utf-8"))  # (escaped, a name that is not UTF-8 comes back)


def _forget(path: Path):
    """Remove a kept outcome or kept steps (KEPT_OUTCOME, KEPT_STEPS, KEPT_EARLIER); while another program reads them
    (Windows does not let a file open elsewhere be removed), empty them instead: no outcome (_kept_outcome), and no
    line, no step (_read_steps)."""
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        path.write_bytes(b"")


def _read_steps(path: Path) -> list[dict]:
    """The steps kept a line each in `path` (KEPT_STEPS, KEPT_EARLIER): the whole lines only ([]: none)."""
    import json

    try:
        lines = path.read_bytes().split(b"\n")[:-1]  # (the last piece has no line end: cut off, or empty)
    except OSError:
        return []
    steps = []
    for line in lines:
        try:
            steps.append(json.loads(line))
        except ValueError:
            continue
    return steps


def _kept_steps(folder: Path) -> list[dict]:
    """The steps a block's tries did, as kept in its folder: its kept outcome's, then those of the try going on when
    the run ended (KEPT_STEPS); a step with the same source replaces the earlier one, as in Context.so_far."""
    steps = {step["source"]: step for step in (_kept_outcome(folder) or {}).get("done", [])}
    steps.update((step["source"], step) for step in _read_steps(folder / KEPT_STEPS))
    return list(steps.values())


def _as_earlier(folder: Path):
    """What the tries of a block did, as kept in its `folder`, when the block runs anew, maybe with other inputs: only
    earlier steps (P16), done again, over its own; its outcome stays only when it may have happened (RL-15)."""
    earlier = {(step["source"], step["target"]): step
               for step in _read_steps(folder / KEPT_EARLIER) + _kept_steps(folder)}
    if (_kept_outcome(folder) or {}).get("outcome") != failkind.MAY_HAVE:
        _forget(folder / KEPT_OUTCOME)
    for name in (KEPT_STEPS, KEPT_EARLIER):
        _forget(folder / name)
    for step in earlier.values():
        _add_step(folder / KEPT_EARLIER, step)


def _begin_anew(folder: Path):
    """An item that is another one than there was in its `folder` begins: no result kept there is its own, nor any
    cookie, nor what the blocks did there, but as earlier steps (_as_earlier)."""
    for name, nothing in ((KEPT_OUTPUTS, {}), (KEPT_COOKIES, None)):
        for path in list(folder.rglob(name)):
            _write_record(path, pickle.dumps(nothing))
    for parts in _outcome_folders(folder):
        _as_earlier(folder.joinpath(*parts))


def _outcome_folders(run_dir: Path) -> list[tuple]:
    """The folders in a run's folder `run_dir` holding a kept outcome or steps (KEPT_OUTCOME, KEPT_STEPS,
    KEPT_EARLIER), each as its parts: (block,), or (group, "items" or "lines", number, ...) inside a group; in order,
    items by their number."""
    found = {parts for name in (KEPT_OUTCOME, KEPT_STEPS, KEPT_EARLIER) for path in run_dir.glob(f"**/{name}")
             if len(parts := path.parent.relative_to(run_dir).parts) % 3 == 1
             and all(kind in ("items", "lines") for kind in parts[1::3]) and all(n.isdigit() for n in parts[2::3])}
    return sorted(found, key=lambda parts: [int(p) if i % 3 == 2 else p for i, p in enumerate(parts)])


def outcomes(run_dir: Path | RunFolder) -> list[dict]:
    """Every outcome a run kept in its folder `run_dir` ("part done", "may have happened": _keep_outcome, also of a
    block running as the run ended), in order: each with its "block" and its "folder"; inside a group, the outermost
    "group" and its "item" there (from 1), whose folder is "there", else None."""
    found, (path, now) = [], _then_and_now(run_dir)
    for parts in _outcome_folders(path):
        block, group, inside = now(parts[-1]), now(parts[0]), len(parts) > 1
        if None not in (block, group) and (outcome := _kept_outcome(folder := path.joinpath(*parts))) is not None:
            found.append({**outcome, "block": block, "folder": folder, "group": group if inside else None,
                          "item": int(parts[2]) if inside else None, "there": path.joinpath(*parts[:3])})
    return found


def may_repeat(flow: Flow, registry, run_dir: Path | RunFolder, *, only: str | None = None,
               run_from: str | None = None, all_items: bool) -> list[dict]:
    """The "may have happened" outcomes of a run (its folder `run_dir`: outcomes) that a run by hand from it would do
    again (RL-15), each with its block's verb (Block.again_verb): `only` runs that block, `run_from` it and the blocks
    after it (run_part), every item of the groups among them; but carrying a Loop (or a Merger set to each line as it
    finishes) on from it or only it, the items that succeeded there keep their results, and the others go on from
    where they stopped, never running again a block whose error output is handled and which failed there (not one
    Stop or a crash ended: _saved_try); `all_items`: every item runs. Not those of a block marked safe to repeat."""
    part, start = run_part(flow, registry, None, only, run_from), only or run_from
    all_items = all_items or runs_all_again(flow, run_dir, only)
    try:
        records = (_saved(run_dir, start).get(ITEM_RESULTS) or []) if start in flow.blocks and not all_items else []
    except Exception:
        records = []
    found = []
    for entry in outcomes(run_dir):
        block, group, item = entry["block"], entry["group"], entry["item"]
        if (entry["outcome"] != failkind.MAY_HAVE or block not in flow.blocks or flow.blocks[block].safe_to_repeat
                or (group or block) not in flow.blocks or (group or block) not in part or block not in part):
            continue
        if group == start and not all_items and (
                item <= len(records) and records[item - 1] is not None and records[item - 1][1] == "success"
                or any(e.src == block and e.src_port == ERROR_PORT and e.dst in part for e in flow.edges)
                and _saved(entry["folder"].parent, entry["folder"].name).get(STATUS) == "failed"):
            continue
        found.append({**entry, "verb": getattr(registry.get(flow.blocks[block].type), "again_verb", "Run")})
    return found


def unfinished_items(run_dir: Path | RunFolder, loop: str) -> dict | None:
    """A Loop that did not finish all its items in a run, by its run folder `run_dir` (RL-17): how many of them were
    {"done", "failed", "needs_you", "stopped", "not_run", "total"}; one running as the run ended (Stop, or the run
    process died) was stopped, or needs you when a block of it may have happened then. None: every item was done, or
    the Loop never began one (or what it kept cannot be read)."""
    try:
        records = _saved(run_dir, loop).get(ITEM_RESULTS)
    except Exception:
        return None
    if not records:
        return None
    counts = dict.fromkeys(("done", "failed", "needs_you", "stopped", "not_run"), 0)
    for k, record in enumerate(records):
        folder = run_dir / loop / "items" / str(k + 1)
        began = _saved(folder, (run_dir / loop).name)  # (its folder may hold only what another item did there)
        if record is not None:
            counts[{"success": "done", rounds.NEEDS_YOU: "needs_you"}.get(record[1], record[1])] += 1
        elif any(o["outcome"] == failkind.MAY_HAVE for o in outcomes(folder)):
            counts["needs_you"] += 1
        else:
            counts["stopped" if began else "not_run"] += 1
    return None if counts["done"] == len(records) else {**counts, "total": len(records)}


def runs_all_again(flow: Flow, run_dir: Path | RunFolder, only: str | None) -> bool:
    """Whether running only the block `only` from the run whose folder is `run_dir` runs every item again, unasked: a
    Loop that finished all of them there has nothing to carry on."""
    loop = only in flow.blocks and flow.blocks[only].type == LOOP
    records = loop and _saved(run_dir, only).get(ITEM_RESULTS)  # (none: Taskloom died in the first of them)
    return bool(records) and all(record is not None and record[1] == "success" for record in records)


def _why_not_kept(saved: dict, port: str) -> str:
    """Why the value of `port` is not kept, `saved` being what a block produced (or got) as kept, without it."""
    return ("held a password, which is never written to disk" if port in saved.get(PASSWORDS, ())
            else "cannot be saved (e.g. an open connection)")


def block_inputs(flow: Flow, registry, home, only: str, run_id: int) -> tuple[dict, dict, dict]:
    """What `only` gets when run on its own from run `run_id`: ({input: value}, {input: why it gets none},
    {input: the text you typed for it}). If it ran on its own then: exactly what it got. Otherwise what
    a full run would give it now, from what the blocks before it hold (e.g. after fixing one of them).
    Raises ValueError when that run's files are gone."""
    return _block_inputs(flow, registry, home, only, run_id)[:3]


def _block_inputs(flow: Flow, registry, home, only: str, run_id: int) -> tuple[dict, dict, dict, dict]:
    """block_inputs, and the connections the inputs not typed came by ({input: see _came})."""
    input_ports(flow, registry, only)  # a block that exists
    cleaned = f"the files of run #{run_id} were cleaned up (Keep runs, keep_runs_for)"
    run_dir = run_folder(home, run_id, flow.result_ids())
    if not run_dir.is_dir():
        raise ValueError(cleaned)
    connected = list(dict.fromkeys(e.dst_port for e in flow.edges if e.dst == only and not from_inside(flow, e)))

    def table(path: Path) -> Table:
        if not path.exists():
            raise ValueError(cleaned)
        return Table(path)

    ran = _saved(run_dir, only).get(STATUS) in ("success", "failed", "cancelled")  # it got its inputs
    if ran and (data := _read_record(run_dir / only / KEPT_INPUTS)) is not None:
        kept = _sources_now(pickle.loads(data), _then_and_now(run_dir)[1])
        missing = {port: f"{only}.{port} {_why_not_kept(kept, port)}, so it was not kept"
                   for port in kept.pop(WITHHELD, [])}
        typed, came, _ = kept.pop(TYPED, {}), kept.pop(CAME, {}), kept.pop(PASSWORDS, None)
        return {port: _map_marks(value, table) for port, value in kept.items()}, missing, typed, came
    verdict, ports = _Now(flow, registry, run_dir, run_id).inputs(only)
    if verdict in ("blocked", "unknown"):
        return {}, {port: ports for port in connected}, {}, {}
    values, missing, came = {}, {}, {}
    for port, got in ports.items():
        if isinstance(got, str):
            missing[port] = got
            continue
        delivered = []
        for edge, saved in got:
            withheld = edge.src_port in saved.get(WITHHELD, [])
            if withheld and port != AFTER:  # into run after it arrived all the same: its value is not used
                missing[port] = f"{edge.src}.{edge.src_port} {_why_not_kept(saved, edge.src_port)}, so it was not kept"
                break
            delivered.append((edge, None if withheld else _map_marks(saved[edge.src_port], table)))
        else:  # as the runner hands them over
            edges = [e for e in flow.edges if e.dst == only and e.dst_port == port]
            in_port = input_ports(flow, registry, only).get(port)
            values[port], came[port] = _arriving(in_port, edges, delivered), _came(in_port, edges, delivered)
    if flow.blocks[only].type == MERGER and any(isinstance(v, PerLine) for v in values.get(LINES, {}).values()):
        values[LINES] = _by_line(values[LINES])  # (as _gather: it closes the runs of a Merger set to each line)
        del came[LINES]  # one line per run now: no longer one part per connection
    return values, missing, {}, came


def _arriving(port, edges: list, delivered: list) -> object:
    """What an input gets from the edges into it (`delivered`: [(edge, value)] of those that delivered, in edge
    order): one edge gives the value; several (or into a `many` port) a list in edge order, or, into a by_source
    port (Python Code), {source block: value} in edge order. A block connecting several of its outputs there
    is keyed block.port (e.g. check.result, check.details), so none is lost; how the blocks are connected sets
    the keys, not which edges delivered. A port that is by_source and many (HTML Template's data) always gets
    {block.port: value}, even from one edge."""
    if getattr(port, "by_source", False) and getattr(port, "many", False):
        return {f"{e.src}.{e.src_port}": value for e, value in delivered}
    if getattr(port, "by_source", False) and len(edges) > 1:
        sources = [src for src, _ in {(e.src, e.src_port) for e in edges}]  # each output connected there, once
        return {(f"{e.src}.{e.src_port}" if sources.count(e.src) > 1 else e.src): value for e, value in delivered}
    values = [value for _, value in delivered]
    return values if getattr(port, "many", False) or len(edges) > 1 else values[0]


class PerLine(dict):
    """What leaves the runs of a Merger set to each line as it finishes, by an output (the Merger's own, or a block's
    run once per line): {line name: what that line's run gave}, for the Merger set to all lines together that closes
    the runs (_by_line)."""


def _by_line(lines: dict) -> dict:
    """A Merger's lines input ({block.output: value}) with what comes from the runs of a Merger set to each line as it
    finishes (PerLine) as one line per run, by its line's name: {line name: what that run gave}; from several of their
    outputs, {line name: {block.output: what that run gave there}}."""
    runs = {source: value for source, value in lines.items() if isinstance(value, PerLine)}
    joined = {source: value for source, value in lines.items() if source not in runs}
    if len(runs) == 1:
        return {**joined, **next(iter(runs.values()))}
    for source, per in runs.items():
        for line, value in per.items():
            joined.setdefault(line, {})[source] = value
    return joined


def line_names(sources: list[str]) -> list[str]:
    """The names a Merger gives the lines connected into its lines input (`sources`, each "block.output"), as Python
    Code names inputs from several blocks: the block's name, or block.output when a block connects several outputs."""
    blocks = [source.split(".")[0] for source in sources]
    return [source if blocks.count(block) > 1 else block for source, block in zip(sources, blocks)]


def _came(port, edges: list, delivered: list) -> object:
    """The connections an input's value came by (as _arriving takes them): that value, with each connection's
    part of it in place of its (block, output). Kept with the value, it tells which connection brought what
    (_by_edge), as the connections were then."""
    return _arriving(port, edges, [(e, (e.src, e.src_port)) for e, _ in delivered])


def _sources_now(kept: dict, name_now) -> dict:
    """What a block got, as kept (KEPT_INPUTS), by the names the blocks that brought it have now (RunFolder.now): in
    the connections it came by (_came), and in an input that is a dict by source block (_arriving)."""
    def renamed(source: tuple) -> tuple:
        return name_now(source[0]) or source[0], source[1]

    for port, came in list(kept.get(CAME, {}).items()):
        if isinstance(came, dict):
            keys = {key: renamed(source)[0] + key[len(source[0]):] for key, source in came.items()}
            if port in kept:
                kept[port] = {keys[key]: value for key, value in kept[port].items()}
            kept[CAME][port] = {keys[key]: renamed(source) for key, source in came.items()}
        else:
            kept[CAME][port] = [renamed(source) for source in came] if isinstance(came, list) else renamed(came)
    return kept


def _by_edge(value, came) -> dict:
    """What each connection brought ({(block, output): value}) out of an input's value and the connections it came
    by (_came)."""
    if isinstance(came, dict):
        return {source: value[key] for key, source in came.items()}
    if isinstance(came, list):
        return dict(zip(came, value))
    return {came: value}


class _Now:
    """What a full run would do now, by its rules, from what each block holds in a run's folder.

    A block holds its saved outputs, unless a block before it ran again on its own since, or a re-run
    of it ended before it did (it is stale): then a full run would run it again, so what it gives is
    not known, unless a full run would skip it now (e.g. an If before it took the other path).
    """

    def __init__(self, flow, registry, run_dir, run_id):
        self.flow, self.registry, self.run_dir, self.run_id = flow, registry, run_dir, run_id
        self.memo: dict = {}
        starts = _start_blocks(flow, registry)
        # A full run of a flow with start blocks never runs a block connected to none of them (it is off).
        self.on = _taking_part(flow, registry, starts)
        # The start blocks that started the run whose results the folder holds (that run, or the one a re-run
        # carried on from): a block outside their lines, with nothing saved, took no part in it.
        fired = {b for b in starts if STATUS in _saved(run_dir, b)}
        self.line = _line(flow, registry, fired) if fired else None

    def state(self, block: str) -> tuple[str, dict, str]:
        """(ran | failed | blocked | skipped | absent (it took no part) | unknown, saved outputs, why)."""
        if block not in self.memo and self.on is not None and block not in self.on:
            self.memo[block] = ("absent", {}, f"{block} is connected to no start block (it is off)")
        if block not in self.memo:
            saved = _saved(self.run_dir, block)
            if not saved.get(STALE):
                status = saved.get(STATUS)
                kind = {"success": "ran", "failed": "failed", BLOCKED: "blocked", SKIPPED: "skipped"}.get(status, "unknown")
                why = (f"{block} did not run in run #{self.run_id} (it was not reached, e.g. the run was cancelled "
                       "or ran another block on its own): run the whole flow instead" if status is None
                       else f"{block} was {status} in run #{self.run_id}: retry {block} first")
                if status is None and self.line is not None and block not in self.line:
                    kind, why = "absent", f"{block} took no part in run #{self.run_id}"
            else:
                verdict, why = self.inputs(block)
                kind = {"ready": "unknown", "blocked": "blocked", "skipped": "skipped", "unknown": "unknown"}[verdict]
                if verdict == "ready":  # a full run would run it again
                    why = f"{block} still holds what it made from older data: retry {block} first"
            self.memo[block] = (kind, saved, why if isinstance(why, str) else "")
        return self.memo[block]

    def inputs(self, block: str) -> tuple[str, object]:
        """(ready | skipped, {input: [(edge, saved outputs of its source)] or why it gets nothing}), or
        (blocked | unknown, why): the runner's rules for whether a block runs."""
        incoming = [e for e in self.flow.edges if e.dst == block and not from_inside(self.flow, e)
                    and not (e.dst_port == AFTER and self.state(e.src)[0] == "absent")]
        for edge in incoming:  # nothing downstream of a failure runs; error outputs are the way out
            kind = self.state(edge.src)[0]
            if kind in ("failed", BLOCKED) and edge.src_port != ERROR_PORT:
                return "blocked", (f"{block} would not run: "
                                   + (f"{edge.src}, before it, failed" if kind == "failed" else "something before it failed"))
        for edge in incoming:
            kind, _, why = self.state(edge.src)
            if kind == "unknown":
                return "unknown", why
        in_ports = input_ports(self.flow, self.registry, block)
        ports, ready, after_failure = {}, True, False
        for port in dict.fromkeys(e.dst_port for e in incoming):
            delivered, missing = [], []
            for edge in (e for e in incoming if e.dst_port == port):
                kind, saved, _ = self.state(edge.src)
                if kind in ("ran", "failed") and (edge.src_port in saved or edge.src_port in saved.get(WITHHELD, [])):
                    delivered.append((edge, saved))
                else:
                    missing.append(edge)
            if not delivered or (missing and not getattr(in_ports.get(port), "any_of", False)):
                ready = False
                after_failure |= any(self.state(e.src)[0] in ("failed", BLOCKED) for e in missing)
                ports[port] = f"nothing reached {block}.{port} in run #{self.run_id}"
            else:
                ports[port] = delivered
        if after_failure:
            return "blocked", f"{block} would not run: something before it failed"
        return ("ready" if ready else "skipped"), ports

    def lacking(self, block: str) -> list[str]:
        """The blocks connected into `block` (or, a Loop, into the blocks inside it) whose part of its inputs is old or
        missing; not those an input that takes any of its connections does without."""
        def gives(edge) -> bool:
            kind, saved, _ = self.state(edge.src)
            if edge.dst_port == AFTER:  # (the value it brings is not used: one not kept will do)
                if kind == "absent":
                    return True
                saved = {*saved, *saved.get(WITHHELD, [])}
            return (kind == "ran" or kind == "failed" and edge.src_port == ERROR_PORT) and edge.src_port in saved

        def spare(edge) -> bool:
            port = input_ports(self.flow, self.registry, edge.dst).get(edge.dst_port)
            return (edge.dst, edge.dst_port) in there and getattr(port, "any_of", False) and (
                self.state(edge.src)[0] in ("ran", "skipped", "absent"))

        incoming = [e for e in self.flow.edges if block in (e.dst, *containers(self.flow, e.dst))
                    and block not in (e.src, *containers(self.flow, e.src))]
        there = {(e.dst, e.dst_port) for e in incoming if gives(e)}
        return list(dict.fromkeys(e.src for e in incoming if not gives(e) and not spare(e)))


def blocks_from(flow: Flow, registry, block: str) -> set[str]:
    """What running from `block` on runs: it, and the blocks after it (with the blocks inside a Loop among them) that
    are on (a block connected to no start block is off)."""
    on = _taking_part(flow, registry, _start_blocks(flow, registry))
    after = _after(flow, registry, block)
    after |= {b for b in flow.blocks if any(loop in after or loop == block for loop in containers(flow, b))}
    return {block} | {b for b in after if on is None or b in on}


def _from_before(flow: Flow, registry, home, part: set, run_id: int | None, start: str) -> tuple[dict, set, dict, set]:
    """For running the blocks in `part` (block `start` and the blocks after or inside it): what the blocks before
    them, which do not run, hold in run `run_id` ({(block, output): value}); which of them failed (or did
    not run because something before them failed); for each of those, the failures behind it whose error
    reached no block that ran ({block: failures}); and the ones that took no part in that run. Refuses
    (ValueError) when what one holds is not current. (`start` has its inputs worked out already.)"""
    before = [e for e in flow.edges if e.dst in part and e.src not in part and e.dst != start]
    if run_id is None:
        if before:
            raise ValueError(f"{before[0].dst} needs what {before[0].src} holds: say which run's to use (--inputs-from)")
        return {}, set(), {}, set()
    cleaned = f"the files of run #{run_id} were cleaned up (Keep runs, keep_runs_for)"
    run_dir = run_folder(home, run_id, flow.result_ids())
    if not run_dir.is_dir():
        raise ValueError(f"{cleaned}: run the whole flow instead")

    def table(path: Path) -> Table:
        if not path.exists():
            raise ValueError(f"{cleaned}: run the whole flow instead")
        return Table(path)

    now, outputs, blocked, unhandled, absent = _Now(flow, registry, run_dir, run_id), {}, set(), {}, set()
    for edge in before:
        kind, saved, why = now.state(edge.src)
        if kind == "absent":
            absent.add(edge.src)
        if kind == "unknown":
            raise ValueError(f"{why}, or run from it")
        if kind in ("failed", BLOCKED):
            blocked.add(edge.src)  # as in a full run: nothing after it runs (but its error handlers)
            # A run it stops answers for these: it has failed unless an error handler of them runs in it.
            unhandled[edge.src] = _unhandled_failures(flow, now, edge.src)
        if kind in ("ran", "failed"):
            if edge.src_port in saved.get(WITHHELD, []):
                if edge.dst_port != AFTER:
                    raise ValueError(f"{edge.src}.{edge.src_port} {_why_not_kept(saved, edge.src_port)}, so it was "
                                     "not kept: run the whole flow instead")
                outputs[(edge.src, edge.src_port)] = None  # it arrived all the same: run after does not use its value
            if edge.src_port in saved:
                outputs[(edge.src, edge.src_port)] = _map_marks(saved[edge.src_port], table)
    return outputs, blocked, unhandled, absent


def _run_first(flow: Flow, registry, home, only: str, run_id: int) -> str:
    """What to do about `only` lacking inputs from run `run_id`: to run from the nearest block before it from which
    running gives it all it needs; when none does (it would be refused again), the blocks whose results it lacks."""
    now = _Now(flow, registry, run_folder(home, run_id, flow.result_ids()), run_id)
    again, todo, seen = [], [only], {only}  # again: the blocks whose results are old or missing, and that could run now
    while todo:
        block = todo.pop(0)
        lacking = now.lacking(block) if block == only or now.state(block)[0] not in ("ran", "failed") else []
        if block != only and not lacking:
            again.append(block)
        todo += [src for src in lacking if src not in seen]
        seen.update(lacking)
    sections = per_line(flow, registry)
    for block in reversed(order(flow, {only})) if again else ():
        part = blocks_from(flow, registry, block)
        if (block == only or not part.issuperset(again) or containers(flow, block)
                or per_line_of(sections, block)  # (only its Merger runs it)
                or block in _start_blocks(flow, registry)):  # (running from a start block is running the flow)
            continue
        try:
            inputs, missing, *_ = _block_inputs(flow, registry, home, block, run_id)
            _from_before(flow, registry, home, part, run_id, block)
            if missing:
                continue
            mixes = _mixes(now, block, run_part(flow, registry, only=block) - {block}, inputs, seen)
        except ValueError:
            continue  # refused from there too
        except Failed:  # (a Loop that gets no list now: what gives it has to run again too)
            again.extend(e.src for e in flow.edges if (e.dst, e.dst_port) == (block, ITEMS))
            continue
        if not mixes:
            return f'run from {block} ("Run from this block on" in its menu, or --from {block}); otherwise: '
        if flow.blocks[block].type == LOOP:
            return (f'run from {block}, all its items again ("Run from this block on" in its menu, then "Run all '
                    f'again" if it asks, or --from {block} --all-items); otherwise: ')
    return f"what it needs from {', '.join(again[:-1])} and {again[-1]} is old or missing: " if len(again) > 1 else ""


def _mixes(now: _Now, group: str, part: set[str], inputs: dict, lacking: set[str]) -> bool:
    """Whether running from `group`, a Loop or a Merger set to each line as it finishes (the blocks `part` it runs for
    each item or line, what it gets now: `inputs`), would mix old and new. It keeps what its items gave that succeeded
    and are the same now (_earlier_items): was one made otherwise than now (_made_of), or did a line's run not give what
    one of the blocks `lacking` an input takes? A Loop's other items that are the same go on after the
    blocks that worked there (_Runner._saved_tries): would one of those get something else now? (Any other block keeps
    nothing: no.)"""
    flow, run_dir, loop = now.flow, now.run_dir, now.flow.blocks[group].type == LOOP
    saved = now.state(group)[1]
    items = _items_now(flow, run_dir, group, inputs, saved.get(ITEM_RESULTS) or [])
    kept, made, ids = _earlier_items(run_dir, group, items), _made_of(flow, run_dir, group, part), flow.result_ids()
    leaving = set() if loop else {(e.src, e.src_port) for e in flow.edges if e.src in part and e.dst in lacking - part}

    def other(then: frozenset | None) -> set:  # (not known, in a run of an older version: all of it)
        return {of[:2] for of in made ^ (then or frozenset())} - {(ids[group], ITEMS)}

    for k, item in enumerate(items):
        folder = run_dir / group / "items" / str(k + 1)
        there = _saved(folder, (run_dir / group).name)  # ({}: a Merger's line, which has none)
        if k in kept:
            if other(_made_with(saved, k)) or any(source not in kept[k][0] for source in leaving):
                return True
        elif _began_with(there, {(group, ITEM): item}):
            worked = {ids[b] for b in part
                      if _saved(folder, (run_dir / b).name).get(STATUS) in ("success", SKIPPED)}
            if worked & {block for block, _ in other(there.get(MADE))}:
                return True
    return False


def _items_now(flow: Flow, run_dir: Path | RunFolder, group: str, inputs: dict, records: list) -> list:
    """What a Loop's items are now, by what it gets (`inputs`; typed ones: whatever they are now, as kept in its run's
    folder `run_dir`: in its `records`, or as an item that did not succeed began), or what each of a Merger's lines
    brings."""
    if flow.blocks[group].type == LOOP and ITEMS not in inputs:
        return [record[0] if record and record[1] == "success" else
                _saved(run_dir / group / "items" / str(k), (run_dir / group).name).get(ITEM, NO_VALUE)
                for k, record in enumerate(records, 1)]
    if flow.blocks[group].type == LOOP:
        return _items_of(inputs[ITEMS])
    lines = [e for e in flow.edges if e.dst == group and e.dst_port == LINES]
    values = _line_values(lines, inputs.get(LINES))
    return [values[k] if k in values else NO_VALUE for k in range(len(lines))]


def _unhandled_failures(flow: Flow, now: "_Now", block: str) -> set[str]:
    """`block` failed, or did not run because blocks before it failed: the failed blocks among those whose
    error reached no block that ran (an error handler that was skipped, or is off, handled nothing)."""
    def handled(failed: str) -> bool:
        return any(e.src == failed and e.src_port == ERROR_PORT and now.state(e.dst)[0] in ("ran", "failed")
                   for e in flow.edges)

    if now.state(block)[0] == "failed":
        return set() if handled(block) else {block}
    found, seen, todo = set(), {block}, [block]
    while todo:  # back through what stopped it: the error output of a failed block is the way out, but
        current = todo.pop()  # a block that did not run gave no error either (as in the runner's rules)
        for edge in flow.edges:
            if (edge.dst == current and edge.src not in seen
                    and (edge.src_port != ERROR_PORT or now.state(edge.src)[0] == BLOCKED)):
                seen.add(edge.src)
                kind = now.state(edge.src)[0]
                if kind == "failed" and not handled(edge.src):
                    found.add(edge.src)
                if kind == BLOCKED:
                    todo.append(edge.src)
    return found


def _only_inputs(flow: Flow, registry, home, only: str, run_id: int | None, given: dict, texts: dict,
                 params: dict) -> tuple[dict, dict, dict]:
    """The inputs for running just `only`: the ones you give, its typed values as they are now (filled in with the
    flow parameters `params`), the rest as they reached it in run `run_id`; the ones you typed (now, or for the
    inputs it keeps from that run), as you typed them; and the connections the others came by ({input: see _came})."""
    in_ports = input_ports(flow, registry, only)
    now = {hole: t for hole, t in flow.blocks[only].inputs.items() if hole not in given}  # (one you give wins)
    fresh = set(given) | set(now)  # the inputs it does not take from that run
    unknown = sorted(set(given) - set(in_ports))
    if unknown:
        raise ValueError(f"{only} has no input named '{unknown[0]}'")
    try:
        values, missing, typed, came = (_block_inputs(flow, registry, home, only, run_id) if run_id is not None
                                        else ({}, {}, {}, {}))
    except ValueError as e:
        raise ValueError(f"{e}: run the whole flow instead, or choose its inputs") from None
    if run_id is None and not given and any(e.dst == only and e.dst_port != AFTER for e in flow.edges):
        raise ValueError("say which run's inputs to use (--inputs-from), or give them (--input)")
    # Inputs it cannot have as they were then (and you did not give) are refused. With values you
    # give, a block that did not run then may still lack its `after` (it only sets the order).
    unresolved = [why for port, why in missing.items() if port not in fresh and not (given and port == AFTER)]
    if unresolved:
        instead = "run the whole flow instead"  # (a block before it that did not run: its reason ends so already)
        first = _run_first(flow, registry, home, only, run_id)
        raise ValueError(f"{unresolved[0].removesuffix(': ' + instead)}: {first}{instead}, or choose its inputs")
    values = {k: v for k, v in {**values, **given}.items() if v is not NO_VALUE}
    try:
        values |= _typed(now, params, values, set(in_ports) - {AFTER},
                         {e.dst_port for e in flow.edges if e.dst == only}, home.get_secret)
    except Failed as e:
        raise ValueError(f"{only}: {e}") from None
    needed = [name for name, port in in_ports.items() if port.required and name not in values]
    if needed:
        raise ValueError(f"{only}.{needed[0]} needs a value")
    typed = {k: t for k, t in typed.items() if k not in fresh} | {k: texts[k] for k in given if texts[k].strip()}
    return values, typed, {k: c for k, c in came.items() if k in values and k not in fresh}


def _table_file(path) -> "pl.DataFrame | pl.LazyFrame":
    """table('file.csv') or table('file.parquet') in an input value you type."""
    path = Path(path)
    if path.suffix.lower() == ".parquet":
        return pl.scan_parquet(path)  # copied into the run, so later changes to your file do not matter
    if path.suffix.lower() == ".csv":
        return pl.read_csv(path)
    raise ValueError(f"table() reads .csv and .parquet files, not {path.name}")


def _evaluate_inputs(texts: dict, params: dict) -> dict:
    """Input values you type (e.g. to test a block) are Python expressions; empty means no value."""
    namespace = {"pl": pl, "datetime": dt, "Decimal": decimal.Decimal, "Path": Path, "table": _table_file,
                 "params": params}
    values = {}
    for name, text in texts.items():
        if not text.strip():
            values[name] = NO_VALUE
            continue
        try:
            values[name] = eval(compile(text, f"<the value for {name}>", "eval"), dict(namespace))
        except Exception as e:
            raise ValueError(f"the value for {name} ({text}): {type(e).__name__}: {e}") from None
    return values


def _after(flow: Flow, registry, block: str) -> set[str]:
    """The blocks that come after `block` (directly or through others). A connection from outside a Loop into a block
    inside it orders the Loop after its source (the Loop runs its blocks): the Loop, and what comes after it, too.
    Likewise one into a block that a Merger set to each line as it finishes runs once per line."""
    sections, found, todo = per_line(flow, registry), set(), [block]
    while todo:
        for edge in flow.edges:
            if edge.src == todo[-1] and not from_inside(flow, edge):
                entered = [] if edge.dst not in flow.blocks or edge.src not in flow.blocks else [
                    loop for loop in containers(flow, edge.dst)
                    if loop != edge.src and loop not in containers(flow, edge.src)]
                entered += [m for m, runs in sections.items() if edge.dst in runs and edge.src not in runs | {m}]
                for b in [edge.dst, *entered]:
                    if b not in found:
                        found.add(b)
                        todo.insert(0, b)
        todo.pop()
    return found


def _as_tables(value, ctx, name: str):
    """`value` with each DataFrame in it (also inside dicts, lists and tuples, at any depth) stored as a Table, each
    in a file of its own (output.parquet; inside it by position, e.g. output.4.0.parquet). Other kinds of dicts and
    lists (e.g. a Counter) stay as they are."""
    if Table.is_frame(value):
        return Table.from_frame(value, ctx.new_path(f"{name}.parquet"))
    if type(value) is dict:
        return {k: _as_tables(v, ctx, f"{name}.{i}") for i, (k, v) in enumerate(value.items())}
    if type(value) in (list, tuple):
        return type(value)(_as_tables(v, ctx, f"{name}.{i}") for i, v in enumerate(value))
    return value


def _table_files(value, name: str) -> dict:
    """The file of each table in `value` (also inside lists and dicts) by where it is, e.g. output.by_region.north
    or output.parts[0]."""
    if isinstance(value, Table):
        return {name: str(value.path)}
    if isinstance(value, dict):
        parts = [(f"{name}.{k}", v) for k, v in value.items()]
    elif isinstance(value, (list, tuple)):
        parts = [(f"{name}[{i}]", v) for i, v in enumerate(value)]
    else:
        return {}
    return {where: path for part, v in parts for where, path in _table_files(v, part).items()}


def _scrub_tables(produced: dict, workspace: Path):
    """Each table among a block's outputs that the run keeps (in its folder `workspace`) whose text cells hold a
    password (forms_of) is written again with *** in its place: no file keeps one. A file outside the run's folder
    that a table was read from is not changed."""
    forms = forms_of(list(REVEALED))
    if not forms:
        return
    for name in produced:
        for path in map(Path, _table_files(produced[name], name).values()):
            if not path.is_relative_to(workspace):
                continue
            lazy = pl.scan_parquet(path)
            texts = [column for column, kind in lazy.collect_schema().items() if kind == pl.String]
            if not texts or not lazy.select(pl.any_horizontal(
                    pl.col(texts).str.contains_any(forms)).any()).collect().item():
                continue
            scrubbed = path.with_name(f"{path.name}.scrubbed")
            lazy.with_columns(pl.col(texts).str.replace_many(forms, ["***"] * len(forms), leftmost=True)
                              ).sink_parquet(scrubbed)
            os.replace(scrubbed, path)


def _tables_to_marks(value):
    """Tables (also inside lists and dicts) as {"__table__": path}, to save them."""
    if isinstance(value, Table):
        return {"__table__": str(value.path)}
    if isinstance(value, (list, tuple)):
        return type(value)(_tables_to_marks(v) for v in value)
    if isinstance(value, dict):  # (what left a Merger's runs is still by line when read again)
        return (PerLine if isinstance(value, PerLine) else dict)((k, _tables_to_marks(v)) for k, v in value.items())
    return value


def _map_marks(value, fn):
    """`value` with fn(path) applied to each saved table mark."""
    if isinstance(value, dict) and set(value) == {"__table__"}:
        return fn(Path(value["__table__"]))
    if isinstance(value, (list, tuple)):
        return type(value)(_map_marks(v, fn) for v in value)
    if isinstance(value, dict):
        return (PerLine if isinstance(value, PerLine) else dict)((k, _map_marks(v, fn)) for k, v in value.items())
    return value


def _carry_over(old: Path | RunFolder, new: Path, start: str, after_only: set[str], all_items: bool):
    """Copy the saved outputs (and inputs, and a Session's cookies) of every block of an earlier run into a new run's
    folder. Table files are hard-linked (no extra space; they outlive the old run's folder), or copied.
    Saved inputs of blocks after the one that runs (`start`) are left behind: its new outputs replace them. Its saved
    outputs, and theirs, are marked stale: its own until it ends, when what it saves takes their place. The outputs
    the blocks inside a Loop (or after a Merger set to each line as it finishes) saved for each item (or line) come
    too (and a Session's cookies there), for a Loop to carry on from (_saved_tries): not those of the blocks after
    `start`, nor, with `all_items` (every item runs again), those of `start`. The kept outcomes and steps come too:
    what may have happened outside stays so until a try of its block says otherwise (RL-15); what was done, where its
    block goes on from there (P2, P17); for one that runs anew, whose inputs may differ, only as earlier steps (P16):
    done again, over its own. All of it under the names the blocks have now (RunFolder); what a block not in the flow
    any more held stays behind when another block has its name."""
    anew = after_only | ({start} if all_items else set())
    old, name_now = _then_and_now(old)

    def today(parts: tuple) -> tuple:
        """A block's folder in the run's (see _outcome_folders), by the names now."""
        return tuple(name_now(part) if i % 3 == 0 else part for i, part in enumerate(parts))

    for then in _outcome_folders(old):
        if None in (parts := today(then)):
            continue
        was, now = old.joinpath(*then), new.joinpath(*parts)
        now.mkdir(parents=True, exist_ok=True)
        for name in [name for name in (KEPT_OUTCOME, KEPT_STEPS, KEPT_EARLIER) if (was / name).exists()]:
            data = _read_record(was / name)
            # Steps: their whole lines only. A last line a crash cut short (_read_steps leaves it out) would join the
            # first step the try going on keeps (_add_step), and that step would be lost.
            _write_record(now / name, data if name == KEPT_OUTCOME else data[:data.rfind(b"\n") + 1])
        if parts[0] in anew:
            _as_earlier(now)
    kept_files = [*old.glob(f"*/{KEPT_OUTPUTS}"), *old.glob(f"*/{KEPT_COOKIES}"),
                  *(f for f in old.glob(f"*/{KEPT_INPUTS}") if name_now(f.parent.name) not in after_only),
                  *(f for f in [*old.glob("*/items/**/*.pickle"), *old.glob("*/lines/**/*.pickle")]
                    if f.name in (KEPT_OUTPUTS, KEPT_COOKIES) and name_now(f.relative_to(old).parts[0]) not in anew)]
    for kept_file in sorted(kept_files):
        if None in (parts := today(kept_file.parent.relative_to(old).parts)):
            continue
        block, folder, copies = parts[-1], Path(*parts), iter(range(1_000_000))

        def relink(source: Path):
            if not source.exists():
                return {"__table__": str(source)}  # already cleaned up: using it is refused with a clear message
            target = new / folder / "kept" / kept_file.stem / f"{next(copies)}.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(source, target)
            except OSError:
                shutil.copy2(source, target)
            return {"__table__": str(target)}

        kept = _map_marks(pickle.loads(_read_record(kept_file)), relink)
        if kept_file.name == KEPT_INPUTS:
            kept = _sources_now(kept, name_now)
        if (block == start or block in after_only) and kept_file.name == KEPT_OUTPUTS:
            # Made before this run by the block that runs now (should the run end before it does, the blocks after it
            # must not take them), or by a block after it from those.
            kept[STALE] = True
        _write_record(new / folder / kept_file.name, pickle.dumps(kept))


def run_part(flow: Flow, registry, trigger: str | None = None, only: str | None = None,
             run_from: str | None = None) -> set[str]:
    """The blocks a run takes part in (its arguments as run_flow's): just `only`; `run_from` and the blocks after it;
    or the lines of the start blocks that start it."""
    if only:  # (a Loop runs with the blocks inside it, a Merger set to each line as it finishes with those it runs)
        if only in flow.blocks and flow.blocks[only].type == LOOP:
            return {only} | {b for b in blocks_from(flow, registry, only) if only in containers(flow, b)}
        if (runs := per_line(flow, registry).get(only)) is not None:
            return {only} | (blocks_from(flow, registry, only) & runs)
        return {only}
    if run_from:
        return blocks_from(flow, registry, run_from)
    return _line(flow, registry, _fired_triggers(flow, registry, trigger))


def _line(flow: Flow, registry, fired: set[str]) -> set[str]:
    """The blocks a run started by the start blocks `fired` takes part in (their lines; the other start
    blocks take no part). Every block, in a flow without start blocks."""
    part = _taking_part(flow, registry, fired)
    return set(flow.blocks) if part is None else part - (_start_blocks(flow, registry) - fired)


def lines(flow: Flow, registry) -> dict[str, set[str]]:
    """Each start block's line, in the flow's order: the blocks the runs it starts take part in."""
    starts = _start_blocks(flow, registry)
    return {b: _line(flow, registry, {b}) for b in flow.blocks if b in starts}


def _fired_triggers(flow: Flow, registry, trigger: str | None) -> set[str]:
    """Start blocks that fire: the Schedule block of a scheduled run; Manual Start blocks of a manual
    run, or every start block when the flow has no Manual Start (so pressing Run always runs it)."""
    starts = _start_blocks(flow, registry)
    if trigger is not None:
        if trigger not in starts:  # e.g. renamed since the scheduler read the flow: nothing would run
            raise ValueError(f"there is no start block named '{trigger}'")
        return {trigger}
    manual = {b for b in starts if flow.blocks[b].type == "trigger.manual"}
    return manual or starts


def _apply_retention(home, history: History):
    """Delete the runs that every start block they count for lets go, as its Keep runs says (each flow file's
    start blocks apart), and the runs that count for none and started longer ago than keep_runs_for: their
    folders, then their history.

    A start block keeps its runs as its flow's newest run had it: a change applies to earlier runs too. Runs still
    in progress (possibly in other processes) are never touched, nor counted in the last N. A run whose folder
    cannot be deleted yet (e.g. a file in it is open on Windows) stays in the history, to be deleted as a later
    run ends.
    """
    settings_since = runs_kept_since(home.settings()).isoformat()
    rules = {start: _rule(*keep, settings_since) for start, keep in history.keeps().items()}
    # Only these can go (there can be millions of runs): the runs that started before the latest time a start
    # block (or Settings) lets runs go, and the runs of a flow with a start block that keeps the last N.
    before = max([settings_since, *(since for _, _, since in rules.values() if since)])
    counted = sorted({flow_path for (flow_path, _), (_, last, _) in rules.items() if last is not None})
    newer, gone = {}, []  # (flow file, start block) -> how many of its finished runs are newer than the one at hand
    for run_id, flow_path, status, started, counts_for in history.finished_runs(before, counted):
        starts = [(flow_path, block) for block in counts_for]
        if (all(_lets_go(rules[s], newer.get(s, 0), status, started) for s in starts) if starts
                else started < settings_since):
            gone.append(run_id)
        for s in starts:
            newer[s] = newer.get(s, 0) + 1
    for run_id in gone:
        folder = home.runs_dir / str(run_id)
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            history.forget(run_id)


def _rule(keep: str | None, keep_failed: bool, settings_since: str) -> tuple[bool, int | None, str | None]:
    """A start block's Keep runs and Always keep failed runs as (failed runs are kept, the last N runs are kept,
    the runs that started before this go); None: not by number, or not by time."""
    if keep is None:  # as in Settings
        return keep_failed, None, settings_since
    kind, number = kept_runs(keep)
    return keep_failed, number if kind == "last" else None, None if kind in ("all", "last") else (
        before_now(number, kind).isoformat())


def _lets_go(rule: tuple, newer: int, status: str, started: str) -> bool:
    """Whether a start block's _rule lets one of its finished runs go, `newer` of its finished runs being newer."""
    failed, last, since = rule
    if failed and status == "failed":
        return False
    if last is not None:
        return newer >= last
    return since is not None and started < since
