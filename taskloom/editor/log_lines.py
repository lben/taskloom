"""The Log's lines: what a run says, as it goes (its events) or from the run history, and the blocks a line is about."""

from __future__ import annotations

import json
from contextlib import closing
from dataclasses import dataclass, field
from operator import itemgetter

from ..engine import finished_text
from ..flow import blocks_about
from ..history import History, run_label

# Earlier runs too writes this many lines at a time, the window answering in between: by itself until LINES_AHEAD of
# them are there, then as you scroll up to the first.
LINES_AT_ONCE = 2_000
LINES_AHEAD = 20_000
# All the messages of the Log together: each is whole in memory. The runs that do not fit are in Run history only.
MAX_LOG_CHARACTERS = 50_000_000


def _started_line(run_id: int, ts: str, params: dict) -> dict:
    return {"ts": ts, "run_id": run_id, "level": "INFO", "header": True,
            "message": " ".join([f"{run_label(run_id, ts)} started", *(f"{k}={v}" for k, v in params.items())])}


def _finished_line(run_id: int, status: str, ts: str) -> dict:
    return {"ts": ts, "run_id": run_id, "level": "DONE" if status == "success" else "ERROR", "header": True,
            "message": f"run #{run_id} {status}"}


def _block_line(run_id: int, block: str, ts: str, result: dict) -> dict:
    """A finished block's line: it names its tables' files, to copy."""
    return {"ts": ts, "run_id": run_id, "block": block, "level": "INFO", "message": finished_text(result)}


def event_line(e: dict) -> dict | None:
    """The line of a run's event as it goes (None: it has none), the same as run_lines then has."""
    kind = e["event"]
    if kind == "log":
        return e
    if kind == "run_started":
        return _started_line(e["run_id"], e["ts"], e.get("params", {}))
    if kind == "block_finished" and e.get("tables") and not e.get("item"):  # (inside a Loop: once, over its items)
        return _block_line(e["run_id"], e["block"], e["ts"], e)
    if kind == "run_finished":
        return _finished_line(e["run_id"], e["status"], e["ts"])
    return None


@dataclass(frozen=True)
class Cleared:
    """What Run history held as you last chose Clear log (History.now): none of it comes back into the Log, and all
    that is written after it does. Told by the runs' numbers and their lines' places, which only grow, not by the
    clock, which can go back (as summer time ends, an hour comes twice). Cleared(): nothing was cleared."""
    newest: int = 0  # the newest run then: those after it began after Clear log
    going: dict = field(default_factory=dict)  # each run going then: (its last line's place, {block: finished}) then

    def ended(self, run_id: int) -> bool:
        """Whether the run had ended by then: nothing of it comes back."""
        return run_id <= self.newest and run_id not in self.going


class RunSoFar:
    """A run as the run history has it, read a look at a time while it goes: a run started elsewhere (the scheduler
    service, a terminal). `running` and `run_id` as a RunProcess has them; `part`: the blocks that take part in it, by
    the ids their results are kept by; `blocks`: what each has done until the last look (see History.blocks)."""

    def __init__(self, run_id: int, part=()):
        self.run_id, self.part = run_id, part
        self.running, self.blocks = True, {}
        self.more = False  # the last look did not read all there was
        self._read = 0  # the last line read (its place, see History.look)
        self._last = ""  # when the last line read was written (see _place)
        self._told: set[str] = set()  # the blocks whose tables' line was given
        self._told_start = False

    def look(self, history: History, since: Cleared = Cleared(), limit: int = -1) -> list[dict]:
        """What it has said since the last look, and after you last chose Clear log (`since`): that it started, its
        messages, at most `limit` of them, and the tables its blocks made, each where the run had it, and how it ended,
        if it has."""
        place, finished = since.going.get(self.run_id, (0, {}))  # (going then: what it had said and done until then)
        run, self.blocks, said, self._read = history.look(self.run_id, max(self._read, place), limit)
        if run is None:  # (its history was cleaned up)
            self.running = self.more = False
            return []
        self.more = len(said) == limit
        before, self._last = self._last or run["started"], said[-1]["ts"] if said else self._last
        tables = [_block_line(self.run_id, block, result["finished"], result) for block, result in self.blocks.items()
                  if block not in self._told and result["tables"] and result["status"] != "running"
                  and "items" not in result.get("doing", {})  # (inside a Loop: once, over its items)
                  and result["finished"] != finished.get(block)]  # (not as it had finished by Clear log)
        placed = [(at, line) for at, line in ((_place(said, line, before), line) for line in tables)
                  if at < len(said) or not self.more]  # (not past the lines read: lines still to read may come first)
        self._told.update(line["block"] for _, line in placed)
        told = self._told_start or self.run_id <= since.newest  # (it began before Clear log: so did its start line)
        lines = [] if told else [_started_line(self.run_id, run["started"], json.loads(run["params"]))]
        lines += _in_order([{**line, "run_id": self.run_id} for line in said], placed)
        self._told_start = True
        if run["finished"] and not self.more:
            lines.append(_finished_line(self.run_id, run["status"], run["finished"]))
            self.running = False
        ids = history.block_ids(self.run_id)
        return [] if since.ended(self.run_id) else [with_ids(line, ids) for line in lines]


def _place(said: list[dict], table: dict, before: str) -> int:
    """Where the line of a block's tables goes among a run's messages `said` (len(said): after them all), as the run
    told it. The block finished after the last of them it said; its line comes before the first message after that one
    which the run said after the block finished: the first stamped no earlier than the finish, or else the first said
    after the clock went back (stamped earlier than the message before it, or than `before` for the first: as summer
    time ends, an hour comes twice) if the finish is stamped no earlier than that message before. The order of the
    messages is the order the run said them in, which their stamps keep only while the clock does not go back."""
    own = [place for place, line in enumerate(said, 1) if line["block"] == table["block"]]
    for place in range(own[-1] if own else 0, len(said)):
        ts, previous = said[place]["ts"], said[place - 1]["ts"] if place else before
        if ts >= table["ts"] or ts < previous <= table["ts"]:
            return place
    return len(said)


def _in_order(said: list[dict], placed: list[tuple[int, dict]]) -> list[dict]:
    """A run's messages with the lines of its blocks' tables among them, each at its place (see _place); at one place,
    in the order the blocks finished."""
    return [line for *_, line in sorted([*((at, 0, line) for at, line in sorted(placed, key=lambda p: p[1]["ts"])),
                                         *((place, 1, line) for place, line in enumerate(said))], key=itemgetter(0, 1))]


def run_lines(history: History, run_id: int, since: Cleared = Cleared()) -> list[dict]:
    """What a run has said after you last chose Clear log (`since`), from the run history (see RunSoFar)."""
    return RunSoFar(run_id).look(history, since)


def earlier_lines(open_history, flow_path: str, but: set[int], since: Cleared, room: int):
    """What the flow's runs, all `but` those, have said after you last chose Clear log (`since`, see run_lines), a
    piece at a time: whole runs, together LINES_AT_ONCE lines or more, the newest piece first, the oldest line of each
    first. The first run whose messages do not fit in `room` characters with those of the newer ones ends it: the oldest
    line then says where that run and those before it are."""
    with closing(open_history()) as history:
        left = [run["id"] for run in reversed(history.runs(flow_path, limit=-1))  # (-1: all it keeps)
                if run["id"] not in but and not since.ended(run["id"])]
    while left:
        lines = []
        with closing(open_history()) as history:
            while left and len(lines) < LINES_AT_ONCE:
                said = run_lines(history, left.pop(), since)
                room -= sum(len(line["message"]) for line in said)
                if room >= 0:
                    lines = said + lines
                elif said:
                    left, first = [], said[0]
                    lines = [{"ts": first["ts"], "level": "INFO", "message":
                              f"The Log is full ({MAX_LOG_CHARACTERS // 1_000_000} million characters); run "
                              f"#{first['run_id']} and the runs before it are in Run history: double-click one there "
                              "to read it here."}, *lines]
        yield lines


def with_ids(line: dict, ids: dict[str, str]) -> dict:
    """The line, with the ids of the blocks that had another id than their name when it was said ({name then: id})."""
    return {**line, "ids": ids} if ids else line


def about(line: dict) -> set[str]:
    """The blocks a line is about, by the ids their results are kept by: the one that said it, else those the problem
    it tells of names (`about`: already read from it); none: the line is about the run or the whole flow."""
    if line.get("block"):
        named = {line["block"]}
    elif "about" in line:
        named = line["about"]
    else:
        named = blocks_about(line.get("message", "")) if line.get("level") in ("WARNING", "ERROR") else set()
    return {line.get("ids", {}).get(block, block) for block in named}
