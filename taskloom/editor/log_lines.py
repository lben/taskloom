"""The Log's lines: what a run says, as it goes (its events) or from the run history, and the blocks a line is about."""

from __future__ import annotations

import heapq
from contextlib import closing

from ..engine import finished_text
from ..flow import blocks_about
from ..history import History, run_label

# Earlier runs too writes this many lines at a time, the window answering in between: by itself until LINES_AHEAD of
# them are there, then as you scroll up to the first.
LINES_AT_ONCE = 2_000
LINES_AHEAD = 20_000
# All the messages of the Log together: each is whole in memory. The runs that do not fit are in Run history only.
MAX_LOG_CHARACTERS = 50_000_000


def _started_line(run_id: int, ts: str, params: str = "") -> dict:
    return {"ts": ts, "run_id": run_id, "level": "INFO", "header": True,
            "message": f"{run_label(run_id, ts)} started" + (f" {params}" if params else "")}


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
        return _started_line(e["run_id"], e["ts"], " ".join(f"{k}={v}" for k, v in e.get("params", {}).items()))
    if kind == "block_finished" and e.get("tables") and not e.get("item"):  # (inside a Loop: once, over its items)
        return _block_line(e["run_id"], e["block"], e["ts"], e)
    if kind == "run_finished":
        return _finished_line(e["run_id"], e["status"], e["ts"])
    return None


def run_lines(history: History, run_id: int, since: str = "") -> list[dict]:
    """What a run has said after the moment `since`, from the run history: that it started, its messages and the
    tables its blocks made, each where the run had it, and how it ended, if it has."""
    run = history.run(run_id)
    if run is None:
        return []
    said = [{**line, "run_id": run_id} for line in history.logs(run_id)]
    tables = [_block_line(run_id, result["block"], result["finished"], result)
              for result in history.finished_blocks(run_id) if result["tables"]]
    lines = [_started_line(run_id, run["started"]), *heapq.merge(said, tables, key=lambda line: line["ts"])]
    if run["finished"]:
        lines.append(_finished_line(run_id, run["status"], run["finished"]))
    ids = history.block_ids(run_id)
    return [with_ids(line, ids) for line in lines if line["ts"] > since]


def earlier_lines(open_history, flow_path: str, but: set[int], since: str, room: int):
    """What the flow's runs, all `but` those, have said after the moment `since` (see run_lines), a piece at a time:
    whole runs, together LINES_AT_ONCE lines or more, the newest piece first, the oldest line of each first. It ends
    before the first run whose messages do not fit in `room` characters with those of the newer ones."""
    with closing(open_history()) as history:
        left = [run["id"] for run in reversed(history.runs(flow_path, limit=-1))  # (-1: all it keeps)
                if run["id"] not in but and (run["finished"] is None or run["finished"] > since)]
    while left:
        lines = []
        with closing(open_history()) as history:
            while left and len(lines) < LINES_AT_ONCE:
                said = run_lines(history, left.pop(), since)
                room -= sum(len(line["message"]) for line in said)
                if room < 0:
                    left = []
                else:
                    lines = said + lines
        yield lines


def with_ids(line: dict, ids: dict[str, str]) -> dict:
    """The line, with the ids of the blocks that had another id than their name when it was said ({name then: id})."""
    return {**line, "ids": ids} if ids else line


def about(line: dict) -> set[str]:
    """The blocks a line is about, by the ids their results are kept by: the one that said it, else those the problem
    it tells of names; none: the line is about the run or the whole flow."""
    if line.get("block"):
        named = {line["block"]}
    else:
        named = blocks_about(line.get("message", "")) if line.get("level") in ("WARNING", "ERROR") else set()
    return {line.get("ids", {}).get(block, block) for block in named}
