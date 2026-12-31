"""Running flows from the editor: each run is a separate `taskloom run` process.

A crash, hang or out-of-memory in a flow cannot take the editor down. The process
reports events as JSON lines on stdout and takes commands (cancel, answers) on stdin.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from collections import deque

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from ..config import Home
from ..history import History
from ..launch import ARGS_VARIABLE, not_started, runner_command

KILL_AFTER_MS = 6000  # after asking a run to stop, kill it if it is still going
TELL_SECONDS = 0.1  # the lines of a run told at a time: then the window answers before the next
# How long it then has for everything else. Over 20: Qt on Windows takes a shorter timer before what you do and before
# the other timers, which could then wait until the last line is told.
PAUSE_MS = 25


def on_not_started(proc: QProcess, then):
    """`then(why)` if the program of `proc` cannot be started (its file is gone, blocked, ...): Qt says so as an error,
    and never that the program finished. It is told once start() has returned: on Windows Qt says it inside start()."""
    def failed(error):
        if error == QProcess.FailedToStart:
            said = proc.errorString().rpartition(": ")[2]  # (after Qt's own words: "Process failed to start: ...")
            QTimer.singleShot(0, proc, lambda: then(not_started(proc.program(), said)))

    proc.errorOccurred.connect(failed)


class RunProcess(QObject):
    # The event as it came (as a dict signal, Qt would sort its keys: e.g. a block's tables, which come in the order of
    # its outputs, the first of them the one Data preview shows).
    event = Signal(object)
    # Text printed outside of events, with its level: ERROR for Taskloom's own errors, OUTPUT for what other
    # programs print (e.g. a database driver's or a library's messages).
    output = Signal(str, str)
    finished = Signal(str)  # final status: success | failed | cancelled

    def __init__(self, flow_path: str, overrides: dict, home: Home, parent=None, extra_args=()):
        super().__init__(parent)
        self.flow_path, self.overrides, self.home = flow_path, overrides, home
        self.extra_args = list(extra_args)
        self.began = dt.datetime.now().isoformat()
        self.run_id: int | None = None
        self.ids: dict[str, str] = {}  # its blocks whose results are kept by another id than their name then
        self.status: str | None = None
        self.not_started: str | None = None  # why its program could not be started: it is no run then, and has no lines
        self.asking: dict = {}  # ask_id -> the box of its question, while it waits for your answer
        self._pieces = []  # of the line being read: what came of it so far
        # The lines read and not told yet (of stderr: with their level, as text). Many can come at once: on Windows Qt
        # reads what a run prints as fast as it comes, also while the window is busy.
        self._waiting: deque[bytes | tuple[str, str]] = deque()
        self._telling = QTimer(self, singleShot=True, interval=PAUSE_MS)
        self._telling.timeout.connect(self._tell)
        self._exit_code: int | None = None  # of its process, once it has ended, until its last line is told
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("TASKLOOM_HOME", str(home.root))
        env.insert("PYTHONUNBUFFERED", "1")
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self._read_stdout)
        self.proc.readyReadStandardError.connect(self._read_stderr)
        self.proc.finished.connect(self._on_finished)
        on_not_started(self.proc, self._on_not_started)

    def start(self):
        program, *args = runner_command()
        run_args = ["run", self.flow_path, "--json-events", "--interactive"]
        for name, value in self.overrides.items():
            run_args += ["--param", f"{name}={value}"]
        # In the environment, not as arguments: on macOS Qt decomposes a program's arguments (é becomes e and
        # an accent), so an accented flow path or value would not reach the run as written.
        env = self.proc.processEnvironment()
        env.insert(ARGS_VARIABLE, json.dumps(run_args + self.extra_args))
        self.proc.setProcessEnvironment(env)
        self.proc.start(program, args)

    @property
    def running(self) -> bool:
        """Until `finished`: its process goes, or has ended and the last lines are still to be told."""
        return self.going or self._exit_code is not None

    @property
    def going(self) -> bool:
        """Whether its process is there, to be told or stopped."""
        return self.proc.state() != QProcess.NotRunning

    @property
    def again(self) -> str | None:
        """The block it runs again, alone or with what follows it; None: a run of the flow."""
        return self.extra_args[1] if self.extra_args[:1] in (["--only"], ["--from"]) else None

    def _send(self, message: dict):
        if self.going:
            self.proc.write((json.dumps(message) + "\n").encode())

    def stop(self):
        """Ask the run to cancel; kill it if it does not stop in time."""
        self._send({"cancel": True})
        QTimer.singleShot(KILL_AFTER_MS, self._kill_if_running)

    def _kill_if_running(self):
        if self.going:
            self.proc.kill()

    def answer(self, ask_id: str, value):
        self.asking.pop(ask_id, None)
        self._send({"ask_id": ask_id, "value": value})

    def _read_stdout(self):
        data = bytes(self.proc.readAllStandardOutput())
        self._pieces.append(data)
        if b"\n" not in data:  # a long line comes in many reads: joined once, when its end is here
            return
        *lines, rest = b"".join(self._pieces).split(b"\n")
        self._pieces = [rest]
        self._take(lines)

    def _take(self, lines):
        self._waiting += lines
        if not self._telling.isActive():  # (else they are told in their turn, after those before them)
            self._tell()

    def _tell(self):
        """Tell the lines waiting, for TELL_SECONDS: the rest once the window has answered. After the last line of a run
        whose process has ended, it has."""
        until = time.monotonic() + TELL_SECONDS
        while self._waiting and time.monotonic() < until:
            self._tell_line(self._waiting.popleft())
        if self._waiting:
            self._telling.start()
        elif self._exit_code is not None:
            self._end()

    def _tell_line(self, line: bytes | tuple[str, str]):
        if isinstance(line, tuple):
            self.output.emit(*line)
            return
        try:
            event = json.loads(line)
        except ValueError:  # not JSON, or not UTF-8 (a library's own line, in another encoding)
            event = None
        if not isinstance(event, dict):  # (a library's own line can be JSON too, as a number is)
            # (on Windows a line ends \r\n: the \r is its ending too, not a character of its text)
            self.output.emit("OUTPUT", line.removesuffix(b"\r").decode(errors="replace"))
            return
        if event.get("event") == "run_started":
            self.run_id, self.ids = event["run_id"], event["ids"]
        elif event.get("event") == "run_finished":
            self.status = event["status"]
        self.event.emit(event)

    def _read_stderr(self):
        # With --json-events, the runner prints only its errors here ("error: ...", a word the Log's ERROR says already,
        # and the "warning: ..." before them when it refuses a run); anything else is what the blocks' libraries print.
        self._take([("ERROR" if line.startswith(("error: ", "warning: ")) else "OUTPUT", line.removeprefix("error: "))
                    for line in bytes(self.proc.readAllStandardError()).decode(errors="replace").splitlines()])

    def _on_not_started(self, why: str):
        self.not_started, self.status = why, "failed"
        self.finished.emit(self.status)

    def _on_finished(self, exit_code, exit_status):
        self._read_stdout()
        self._exit_code = exit_code
        if self._waiting:
            self._record_crash()  # (at once: you may quit before its last lines are told)
        else:
            self._end()

    def _end(self):
        """Its process has ended and its last line is told."""
        exit_code, self._exit_code = self._exit_code, None
        if self.status is None:
            self._record_crash()
            if self.run_id is not None:
                self.output.emit("ERROR", f"the run process stopped unexpectedly (exit code {exit_code})")
            self.status = "failed"
        self.finished.emit(self.status)

    def _record_crash(self):
        """If the process died before finishing (killed or crashed): record that. (If it finished, the run recorded its
        end itself, and the line that says so may still wait.)"""
        if self.status is None and self.run_id is not None:
            history = History(self.home.history_db)
            history.mark_crashed(self.run_id, dt.datetime.now().isoformat(timespec="milliseconds"))
            history.close()
