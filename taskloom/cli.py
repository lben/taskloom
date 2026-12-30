"""Command line: taskloom run | validate | secret."""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import io
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import credentials, relay
from .config import REVEALED, Home
from .engine import HIDDEN, Cancelled, finished_text, forms_of, redact, run_flow, secret_forms, several_lines
from .flow import LOOP, FlowError, load_flow, needs_a_secret, real_path, validate
from .launch import ARGS_VARIABLE, frozen, relay_command
from .registry import discover, for_flow

EXIT_OK, EXIT_FAILED, EXIT_INVALID, EXIT_CANCELLED = 0, 1, 2, 130
FROM_THE_PC = "on a server the cards come from the PC: open Credentials on the PC and use Send to server…"
A_PC = "this is a PC: its cards are in Credentials; these commands are for a server"
NO_KEYBOARD = ("this flow needs the server's key to read its secrets, and there is no keyboard to type it on (it was "
               "started by another program): start it from a terminal, or let the server's scheduler run it")


def _print_event(event: dict):
    kind, ts = event["event"], event["ts"][11:19]
    # (a block inside a Loop: also the item, e.g. [item 2/5]; its Log lines say it in their message)
    block = f"[{event['block']}] " + (f"{event['item']} " if event.get("item") else "") if event.get("block") else ""
    if kind == "log":
        line = f"{ts} {block}{event['level']}: {event['message']}"
    elif kind == "block_started":
        line = f"{ts} {block}started (attempt {event['attempt']})"
    elif kind == "block_finished":
        line = f"{ts} {block}{finished_text(event)}"
    elif kind == "run_started":
        params = " ".join(f"{k}={v}" for k, v in event["params"].items())
        line = f"{ts} run #{event['run_id']} of {event['flow']} started" + (f" · {params}" if params else "")
    elif kind == "query":  # (kept in the run history, for Copy executed query)
        return
    elif kind == "waiting":  # (for the editor's countdown; the Log line before it says how long and until when)
        return
    elif kind == "progress":  # (a Loop's items, a Merger's lines, done and running, for the editor; the Log says it)
        return
    else:
        line = f"{ts} run #{event['run_id']} {event['status']}"
    print(line, file=sys.stderr, flush=True)


def _print_json(event: dict):
    _print(json.dumps(event, default=str), sys.stdout)


def _print(line: str, stream):
    try:
        print(line, file=stream, flush=True)
    except OSError:
        # Nothing reads it any more (e.g. the scheduler service that started the run was turned off, or has gone):
        # the run goes on, and what it prints from now on goes nowhere.
        devnull = os.open(os.devnull, os.O_WRONLY)
        for std in (sys.stdout, sys.stderr):
            os.dup2(devnull, std.fileno())
        os.close(devnull)


class StdinControl:
    """Commands from the editor or the scheduler service, one JSON object per line on stdin.

    {"cancel": true} cancels the run; {"ask_id": ..., "value": ...} answers a question.
    If stdin closes (the editor went away) the run is cancelled, unless `closing_cancels` is False: a scheduled run
    goes on when the service that started it stops.
    """

    def __init__(self, cancel: threading.Event, closing_cancels: bool = True):
        self.cancel, self.closing_cancels = cancel, closing_cancels
        self._answers: dict[str, queue.Queue] = {}
        self._lock = threading.Lock()
        threading.Thread(target=self._read, name="stdin-control", daemon=True).start()

    def _queue(self, ask_id) -> queue.Queue:
        with self._lock:
            return self._answers.setdefault(ask_id, queue.Queue())

    def _read(self):
        for line in _stdin_lines():
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("cancel"):
                self.cancel.set()
            elif "ask_id" in message:
                self._queue(message["ask_id"]).put(message.get("value"))
        if self.closing_cancels:
            self.cancel.set()

    def wait(self, ask_id: str, ctx):
        answers = self._queue(ask_id)
        while True:
            try:
                return answers.get(timeout=0.1)
            except queue.Empty:
                if ctx.cancelled:
                    raise Cancelled()


def _stdin_lines():
    """The lines that arrive on stdin, until it closes.

    On Windows, a read waiting on a pipe makes every other use of that pipe wait for it, and Java checks
    stdin as it starts: a query would never start. So from a pipe (the editor), only what has arrived is read."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32, fd = ctypes.windll.kernel32, sys.stdin.fileno()
        handle = msvcrt.get_osfhandle(fd)
        if kernel32.GetFileType(handle) == 3:  # FILE_TYPE_PIPE
            available, pending = wintypes.DWORD(), b""
            while kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(available), None):  # 0: closed
                if not available.value:
                    time.sleep(0.1)
                    continue
                *lines, pending = (pending + os.read(fd, available.value)).split(b"\n")
                yield from (line.decode("utf-8", "replace") for line in lines)
            return
    yield from sys.stdin


def _stdin_control(args, cancel: threading.Event) -> StdinControl | None:
    """What a run reads on stdin: from the editor (--interactive), cancel requests and answers, and closing it cancels
    the run; from the scheduler service (--scheduled), cancel requests only."""
    if args.interactive or args.scheduled:
        return StdinControl(cancel, closing_cancels=args.interactive)
    return None


def _parse_overrides(items) -> dict:
    overrides = {}
    for item in items or []:
        name, sep, value = item.partition("=")
        if not sep:
            raise ValueError(f"--param expects name=value, got {item!r}")
        overrides[name.strip()] = value
    return overrides


def _run_hiding_below_print(args, home: Home) -> int:
    """taskloom run (cmd_run), with what code writes below print hidden too (_hide_below_print)."""
    settle = _hide_below_print()
    try:
        return cmd_run(args, home)
    finally:
        settle()


def _hide_below_print():
    """What a run's blocks write below print (straight to file descriptors 1 and 2, to the bytes under sys.stdout and
    sys.stderr) and what a program they start prints to the output it shares with the run, shows with every secret
    this process has read as *** too (CR-5): file descriptors 1 and 2 become pipes, each read by a _Relay that writes
    on to where they went before. Returns what puts them back once all written so far has been written on."""
    relays = []
    for stream in (sys.stdout, sys.stderr):
        if not isinstance(stream, _Hiding):  # (None: no console; main called on its own, as some tests do)
            continue
        shown = stream._stream
        try:
            raw = getattr(shown.buffer, "raw", shown.buffer)  # (unbuffered, as the editor starts a run: no raw)
            fd, console = shown.fileno(), not isinstance(raw, io.FileIO)  # (a Windows console's)
        except (AttributeError, OSError):  # not a file
            continue
        with stream._lock:
            stream.flush()
            stream._relay = _Relay(fd, "utf-8" if console else shown.encoding, console)
            if console:  # (it writes to the console only): into the pipe as UTF-8, which the console's takes
                stream._stream = open(fd, "w", encoding="utf-8", errors=shown.errors, buffering=1, closefd=False)
        relays.append((stream, shown, stream._relay))

    def tell(value: str):  # (a secret read from now on: before code has it)
        for _, _, each in relays:
            each.learn(forms_of([value]))

    for _, _, each in relays:
        each.learn(secret_forms())
    for seen in (REVEALED, HIDDEN):
        seen.told.append(tell)

    def settle():
        for seen in (REVEALED, HIDDEN):
            seen.told.remove(tell)
        until = time.monotonic() + 3  # (a program started that still runs keeps a pipe open: what it writes is lost)
        for stream, shown, each in relays:
            with stream._lock:
                stream.flush()
                stream._relay = None
                each.put_back()
                stream._stream = shown
            each.end(until)

    return settle


class _Relay:
    """The relay process (taskloom/relay.py) of the file descriptor `fd`, which becomes a pipe it reads: it writes what
    comes on to where `fd` went before, in `encoding`, with every secret it is told of (learn) as ***. A process of
    its own, so what is written just before this process dies (a crash, os._exit) is written on too. flushed() waits
    until all written to `fd` before it has been written on (as a flush does)."""

    def __init__(self, fd: int, encoding: str, console: bool):
        token = os.urandom(relay.TOKEN).hex()
        self.fd, self.mark = fd, f"\0{token}\0".encode()
        self.lock = threading.RLock()  # (re-entered by a Ctrl+C handler that prints while it waits)
        self.before, (read, write), (self.acks, acked) = os.dup(fd), os.pipe(), os.pipe()
        try:
            self.process = subprocess.Popen(
                [*relay_command(), encoding, token], stdin=read, stdout=self.before, stderr=acked,
                creationflags=0 if console else getattr(subprocess, "CREATE_NO_WINDOW", 0))  # (a console's: shared)
        finally:
            os.close(read)
            os.close(acked)
        # (bytes as written, as to `fd` before: no \n made \r\n). os.name: where this process runs, also when tests
        # make this module's `sys` and `frozen` another program's (the packaged Windows Taskloom's, on any platform)
        if os.name == "nt":
            import msvcrt

            msvcrt.setmode(write, os.O_BINARY)
        os.dup2(write, fd)  # (on Windows also the handle that programs started from here get)
        os.close(write)

    def learn(self, forms: list[str]):
        """From here on each of `forms` is written as ***; told in the pipe, so before anything written after it."""
        with self.lock:
            for form in forms:
                data = form.encode("utf-8", "surrogatepass").hex().encode()
                records = [self.mark + b"+" + data[i:i + 2 * relay.PART] + self.mark
                           for i in range(0, len(data), 2 * relay.PART)]
                self._send(*records, self.mark + b"=" + self.mark)

    def flushed(self):
        with self.lock:
            if self._send(self.mark + self.mark):
                os.read(self.acks, 1)  # (nothing: the relay has ended)

    def _send(self, *records: bytes) -> bool:
        try:
            for record in records:  # (each whole: no other writing comes inside it)
                os.write(self.fd, record)
            return True
        except OSError:  # (the relay has ended)
            return False

    def put_back(self):
        """`fd` goes where it went before."""
        with self.lock:
            os.dup2(self.before, self.fd)
            os.close(self.before)

    def end(self, until: float):
        """Waits until `until` at most for the relay to write all on (a program started that still runs keeps the
        pipe open); then ends it."""
        try:
            self.process.wait(max(0.0, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        os.close(self.acks)


def cmd_run(args, home: Home) -> int:
    start_at = dt.datetime.fromisoformat(args.start_at) if args.start_at else None  # (local, or with a UTC offset)
    flow = load_flow(real_path(args.flow))
    # Relative paths in a flow are relative to the flow file, wherever it is run from.
    os.chdir(flow.path.parent)
    registry = for_flow(discover(home.blocks_dir), flow.local_blocks)
    if not credentials.ON_A_PC:
        if args.scheduled:
            _cards_line()
        else:
            _key_by_hand(flow, registry, home, args.notify)
    sinks = [_print_json] if args.json_events else [_print_event]
    cancel = threading.Event()

    def on_signal(signum, frame):
        if cancel.is_set():  # second Ctrl+C: stop immediately
            raise KeyboardInterrupt
        _print("cancelling… (press Ctrl+C again to force)", sys.stderr)  # (also when nothing reads it any more)
        cancel.set()

    signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)
    control = _stdin_control(args, cancel)
    answers = control if args.interactive else None
    # Its now() is when it begins, on this PC's clock: its --start-at, if it is to wait for that time.
    as_of = (dt.datetime.fromisoformat(args.as_of) if args.as_of
             else start_at.astimezone().replace(tzinfo=None) if start_at and start_at.timestamp() > time.time()
             else None)
    overrides = _parse_overrides(args.param)
    if args.input and not (args.only or args.run_from):
        raise ValueError("--input gives a value to an input of the block that --only (or --from) runs")
    if any("=" not in i for i in args.input):
        raise ValueError("write --input as NAME=VALUE, e.g. --input x=42")
    if args.only and args.run_from:
        raise ValueError("--only runs one block, --from a block and the blocks after it: use one of them")
    if args.run_from and args.run_from in flow.blocks and getattr(
            registry.get(flow.blocks[args.run_from].type), "is_trigger", False):
        args.trigger, args.run_from = args.run_from, None  # from a start block: the flow, started by it
    if args.all_items and getattr(flow.blocks.get(args.only or args.run_from), "type", None) != LOOP:
        raise ValueError("--all-items is for --from or --only on a Loop")
    if (args.only or args.run_from) and args.inputs_from:
        from .history import History

        history = History(home.history_db)
        try:
            earlier = history.run(args.inputs_from)
        finally:
            history.close()
        if earlier is None:
            raise ValueError(f"there is no run #{args.inputs_from} "
                             "(runs are deleted as Keep runs or keep_runs_for says)")
        if earlier["flow_path"] != str(flow.path):  # run numbers are shared by all flows
            raise ValueError(f"run #{args.inputs_from} is a run of {earlier['flow_path']}, not of this flow: "
                             "choose a run of this flow")
        if not overrides:  # same parameters as that run
            overrides = {k: v for k, v in json.loads(earlier["params"]).items() if k in flow.params}

    def wait_for_start():  # loaded and checked: it begins at --start-at
        while (left := start_at.timestamp() - time.time()) > 0:
            if cancel.wait(min(left, 1)):
                raise KeyboardInterrupt  # stopped before it began: nothing is recorded

    claim = _claim(home, flow, args, start_at) if args.if_scheduled else None
    try:
        result = run_flow(flow, registry, home, overrides, sinks=sinks, cancel=cancel,
                          answers=answers, as_of=as_of, trigger=args.trigger, only=args.only, inputs_from=args.inputs_from,
                          given=dict(i.split("=", 1) for i in args.input) if args.only or args.run_from else None,
                          run_from=args.run_from, before_start=wait_for_start if start_at else None,
                          scheduled=args.scheduled, claim=claim, all_items=args.all_items, repeat=args.repeat,
                          started_from="schedule" if args.scheduled is not None else
                          "editor" if args.interactive else "terminal")
    except FlowError:  # refused: e.g. a block file that did not load is why its block type is unknown
        for message in registry.warnings:
            print(f"warning: {message}", file=sys.stderr)
        raise
    if args.notify and result.status in ("success", "failed"):
        _notify(home, flow, result)
    return {"success": EXIT_OK, "failed": EXIT_FAILED, "cancelled": EXIT_CANCELLED}[result.status]


def _cards_line():
    """A scheduled run on a server: its cards are those of the first line the scheduler service wrote on its standard
    input, read before anything else reads it: {"cards": {...}}; {"locked": true}, or no line, and it is locked."""
    try:
        given = json.loads(sys.stdin.readline() or "null")
    except ValueError:
        given = None
    cards = given.get("cards") if isinstance(given, dict) else None
    credentials.use_server_cards(cards if isinstance(cards, dict) else None)


def _key_by_hand(flow, registry, home: Home, notify: bool):
    """A flow started by hand on a server (SV-5): if the server has its cards file and the flow needs a secret (its
    blocks', or with --notify the notice email's), the key is asked on the terminal, hidden, three tries at most, and
    the cards it opens are this run's. Without a terminal it stops at once."""
    from . import cardfile

    if not cardfile.exists(home.root) or not needs_a_secret(flow, registry, home, notify):
        return
    if not sys.stdin.isatty():
        raise credentials.CredentialError(NO_KEYBOARD)
    for tries in range(3):
        # (a try before was wrong: "wrong key" goes with the prompt, which getpass writes to the terminal itself, so
        # it shows before the key is asked again; printed, it would pass through the run's relay and could come later)
        key = getpass.getpass(("wrong key\n" if tries else "") + "Key for this server's cards: ")
        try:
            if key:  # (an empty one is a wrong try)
                credentials.use_server_cards(cardfile.read(home.root, key) or {})
                return
        except cardfile.CardFileError as e:
            if e.why != "wrong-key":
                raise credentials.CredentialError(e.message) from None
    raise credentials.CredentialError("wrong key")


def _claim(home: Home, flow, args, start_at):
    """What a run the scheduler service started claims as its run is recorded (History.start_run): the row the service
    saved for it (--if-scheduled). Refused, it says why, ends with exit code 3 (scheduler.NOT_DUE), and nothing is
    recorded (see claim_time)."""
    service, row, epoch, started = args.if_scheduled
    if start_at is None or args.scheduled is None or not (row.isdigit() and epoch.isdigit()):
        raise ValueError("--if-scheduled claims, for its --start-at time, the row ROW the scheduler service saved for "
                         "the run of its schedule (--scheduled): give --start-at and --scheduled, and whole numbers "
                         "for ROW and EPOCH")
    started = dt.datetime.fromisoformat(started).astimezone()  # (local, or with a UTC offset)
    from .scheduler import NOT_DUE, claim_time  # (now: at its time, it claims at once)

    def claim(db):
        if why := claim_time(home, flow.path, args.trigger, args.scheduled, start_at, service, int(row), int(epoch),
                             started, db):
            _print(f"not begun: {why}", sys.stderr)
            raise SystemExit(NOT_DUE)

    return claim


def _notify(home: Home, flow, result):
    from . import mail
    from .blocks.stylizer import table_look
    from .history import History

    try:
        look = table_look(home)
    except (ValueError, OSError):  # a refused or unreadable Table look: the notice still goes, in the built-in look
        look = {}
    history = History(home.history_db)
    try:
        event = "success" if result.status == "success" else "failure"
        subject = f"[Taskloom] {flow.name} {'succeeded' if event == 'success' else 'failed'}"
        if mail.send_notice(home, flow.notify, event, subject, mail.run_summary(history, result.run_id, look)):
            print(f"notified about run #{result.run_id}", file=sys.stderr)
    except Exception as e:  # a notification problem must not change the run's result
        print(f"warning: could not send the notification email: {e}", file=sys.stderr)
    finally:
        history.close()


def cmd_validate(args, home: Home) -> int:
    flow = load_flow(args.flow)
    registry = discover(home.blocks_dir)
    errors, warnings = validate(flow, registry, home)
    for message in registry.warnings + warnings:
        print(f"warning: {message}", file=sys.stderr)
    for message in errors:
        print(f"error: {message}", file=sys.stderr)
    if errors:
        return EXIT_INVALID
    print(f"{flow.name}: OK ({len(flow.blocks)} blocks)")
    return EXIT_OK


def cmd_check(args, home: Home) -> int:
    """What this version can fix in flows (fixed with --fix, after a backup) and what needs you."""
    from . import upgrade

    registry = discover(home.blocks_dir)
    for message in registry.warnings:  # e.g. a block file that did not load is why its block type is unknown
        print(f"warning: {message}", file=sys.stderr)
    paths = [Path(p) for p in args.flows] or home.scheduled_flows()
    if not paths:
        print("no flows to check: name them, e.g. taskloom check my-flow.yaml (without names: the scheduled flows)")
        return EXIT_OK
    left = False
    for path in paths:
        report = upgrade.check(path, registry, home)
        print(f"{path}: OK" if report.ok else f"{path}:")
        for text in report.fixes:
            print(f"  can fix: {text}")
        for text in report.problems:
            print(f"  needs you: {text}")
        for text in report.warnings:
            print(f"  warning: {text}")
        if report.fixes and args.fix:
            print(f"  fixed (backup: {upgrade.fix(report, home)})")
        left |= bool(report.problems) or (bool(report.fixes) and not args.fix)
    return EXIT_INVALID if left else EXIT_OK


def _on_a_pc():
    """taskloom secret set | list | delete: on a server the cards come only from the PC (SV-1)."""
    if not credentials.ON_A_PC:
        raise credentials.CredentialError(FROM_THE_PC)


def cmd_secret_set(args, home: Home) -> int:
    _on_a_pc()
    if args.value:  # (on the command line, others could see it while the command runs, and it stays in history)
        print("error: taskloom secret set never takes the value on the command line: it asks for it (hidden as you "
              "type), or reads it from standard input with --stdin", file=sys.stderr)
        return EXIT_INVALID
    credentials.split(args.reference)  # (refused before its value is asked for)
    if args.stdin:
        value = sys.stdin.buffer.read().decode("utf-8")
        value = value[:-2] if value.endswith("\r\n") else value.removesuffix("\n")
    else:
        value = getpass.getpass(f"Value for secret '{args.reference}': ")
    where = home.set_secret(args.reference, value)
    print(f"saved secret '{args.reference}' in {where}")
    return EXIT_OK


def cmd_secret_delete(args, home: Home) -> int:
    _on_a_pc()
    credentials.remove(home.root, args.reference)
    print(f"deleted {args.reference} and its values")
    return EXIT_OK


def cmd_secret_list(args, home: Home) -> int:
    _on_a_pc()
    for line in credentials.listing(home.root):
        print(line)
    return EXIT_OK


SERVER_FIELDS = {"receive": ("key", "cards"), "change-key": ("key", "new_key"), "start-over": ("new_key", "cards"),
                 "status": (), "unlock": ("key",)}


def cmd_secret_server(args, home: Home) -> int:
    """taskloom secret receive | change-key | start-over | status and taskloom scheduler unlock, run on a server by
    the PC over SSH: one JSON object on stdin (the key and the cards come only so: SV-2), one JSON line on stdout. Exit
    0: done; 1: refused; 2: bad input, or run on a PC. A refusal or bad input also says `error: <message>` on stderr.
    The commands that write the cards give the running scheduler the resulting key (taskloom.door); when it does not
    reach it, the reply says locked, as the scheduler is from its next check."""
    from . import cardfile, door

    def answer(code: int, reply: dict) -> int:
        print(json.dumps(reply))
        if not reply["ok"]:
            print(f"error: {reply['message']}", file=sys.stderr)
        return code

    try:
        if credentials.ON_A_PC:
            raise ValueError(A_PC)
        try:
            given = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        except ValueError:
            raise ValueError("what came on standard input is not one JSON object") from None
        command = args.server_command
        fields = SERVER_FIELDS[command]
        missing = [name for name in fields if not isinstance(given, dict) or name not in given]
        if missing:
            raise ValueError(f"what came on standard input has no {' and no '.join(missing)}")
        if any(not isinstance(given[name], str) for name in fields if name != "cards"):
            raise ValueError("a key is not text")
        if "cards" in fields:
            cardfile.check_cards(given["cards"])
        if command == "status":
            return answer(EXIT_OK, {"ok": True, "file": cardfile.exists(home.root), "scheduler": _scheduler_state(home)})
        if command == "unlock":
            reply = door.knock(home, given["key"])
            if reply is None and _scheduler_state(home) != "none":
                raise door.DoorError("the scheduler runs but its unlock door is not open: it told why when it started "
                                     "(in scheduler.log when the PC started it)")
            if reply is None:  # (no scheduler runs: the key is checked against the file)
                if cardfile.read(home.root, given["key"]) is None:
                    raise cardfile.CardFileError("no-cards", "there are no cards on this server yet")
                reply = {"ok": True, "scheduler": "none"}
            return answer(EXIT_OK if reply.get("ok") is True else EXIT_FAILED, reply)
        if command == "receive":
            added, replaced, left_alone = cardfile.receive(home.root, given["key"], given["cards"])
            reply, key = {"ok": True, "added": added, "replaced": replaced, "left_alone": left_alone}, given["key"]
        elif command == "change-key":
            cardfile.change_key(home.root, given["key"], given["new_key"])
            reply, key = {"ok": True}, given["new_key"]
        else:
            cardfile.write(home.root, given["cards"], given["new_key"])
            reply, key = {"ok": True}, given["new_key"]
        return answer(EXIT_OK, {**reply, "scheduler": _give_key(home, key)})
    except door.DoorError as e:
        return answer(EXIT_FAILED, {"ok": False, "why": "door", "message": str(e)})
    except cardfile.CardFileError as e:
        return answer(EXIT_FAILED, {"ok": False, "why": e.why, "message": e.message})
    except ValueError as e:
        return answer(EXIT_INVALID, {"ok": False, "why": "bad-input", "message": str(e)})


def _give_key(home: Home, key: str) -> str:
    """Gives the running scheduler the key of the cards just written (taskloom.door) and says what it is now: unlocked
    when it took the key, none when no scheduler runs, else locked."""
    from . import door

    try:
        given_to = door.knock(home, key)
    except door.DoorError:  # (it says why when unlocked: taskloom scheduler unlock)
        given_to = None
    if given_to and given_to.get("ok") is True:
        return "unlocked"
    # (a scheduler that runs holds no cards of the new file: locked from its next check)
    return "none" if _scheduler_state(home) == "none" else "locked"


def _scheduler_state(home: Home) -> str:
    """none | locked | unlocked: whether a scheduler service runs on this server (it holds the folder's lock) and
    whether it is locked, as its heartbeat says."""
    from .scheduler import service_running

    if not service_running(home):
        return "none"
    try:
        beat = (home.root / "scheduler.heartbeat").read_text(encoding="utf-8")
    except OSError:
        beat = ""
    return "locked" if beat.strip().endswith(" locked") else "unlocked"


def cmd_look_server(args, home: Home) -> int:
    """taskloom look status | receive, run on a server by the PC over SSH (Table look → Send to server…, TS-17): one
    JSON object on stdin, one JSON line on stdout: {"ok": true, "look": the Table look kept in this Taskloom folder ({}:
    none of its own; null: one this Taskloom refuses)}. receive first keeps the look given ({"look": {...}}; {}:
    Taskloom's own). Exit 0: done; 2: bad input, also said as `error: <message>` on stderr."""
    import yaml

    from .blocks.stylizer import LOOK_FILE, look_problems, table_look
    from .config import _write_whole

    try:
        try:
            given = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        except ValueError:
            raise ValueError("what came on standard input is not one JSON object") from None
        if args.look_command == "receive":
            look = given.get("look") if isinstance(given, dict) else None
            if not isinstance(look, dict):
                raise ValueError("what came on standard input has no look")
            problems = look_problems(look)
            if problems:
                raise ValueError("the look sent: " + "; ".join(problems))
            if look:
                home.root.mkdir(parents=True, exist_ok=True)
                _write_whole(home.root / LOOK_FILE, yaml.safe_dump(look, sort_keys=False, allow_unicode=True))
            else:  # (Taskloom's own look)
                (home.root / LOOK_FILE).unlink(missing_ok=True)
    except ValueError as e:
        print(json.dumps({"ok": False, "why": "bad-input", "message": str(e)}))
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INVALID
    try:
        kept = table_look(home)
    except ValueError:  # (not a look of this computer's: Send replaces it)
        kept = None
    print(json.dumps({"ok": True, "look": kept}))
    return EXIT_OK


def cmd_scheduler(args, home: Home) -> int:
    from . import scheduler

    try:
        if args.at_login:
            from . import entries

            path = entries.startup()
            if not frozen():
                raise RuntimeError("starting the scheduler at login needs the packaged Windows Taskloom (taskloomw.exe)")
            entries.set_entry(path, args.at_login == "on", Path(sys.executable).parent, home.root, entries.SCHEDULER)
            print(f"start at login {'enabled' if args.at_login == 'on' else 'disabled'}: {path}")
            return EXIT_OK
        if args.unless_paused and scheduler.paused(home):
            print("the scheduler service is off (you turned it off): not starting it (turn it on in the editor)")
            return EXIT_OK
        if not args.unless_paused:  # started by you, it is on (before it takes its lock: see Scheduler._take_requests)
            scheduler.set_paused(home, False)
        return scheduler.serve(home, args.headless, args.told)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_FAILED


def cmd_connection_test(args, home: Home) -> int:
    from .check import test_connection

    try:
        print(test_connection(home, args.name))
    except Exception as e:  # report any failure plainly: wrong password, unknown host, missing jar…
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_FAILED
    return EXIT_OK


def cmd_env(args, home: Home) -> int:
    from . import pyenv

    try:
        if args.env_command == "create":
            print(pyenv.create(home, args.python))
            return EXIT_OK
        if args.env_command == "pip":
            return pyenv.pip(home, args.pip_args)
        python = pyenv.env_python(home)
        print(f"{pyenv.env_dir(home)}: " + ("ready" if python.exists() else "not created yet"))
        return EXIT_OK
    except (OSError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_FAILED


def cmd_editor(args, home: Home) -> int:
    from .editor.window import main as editor_main  # Qt is only needed for the editor

    return editor_main(args.flows, args.told)


def _at_start(home: Home) -> list[str]:
    """At each start of the packaged Windows Taskloom (any command): its Start menu and Startup entries start the
    newest Taskloom (UP-2, UP-4), and older versions it installed are removed (UP-7). On a server: the files of an
    older Taskloom's credentials it no longer reads (SV-12). Returns what to tell."""
    if not credentials.ON_A_PC:
        return [f"{home.root / name} is from an older Taskloom and is no longer read: this server's cards are in "
                "cards.sealed, sent from the PC (Credentials → Send to server…); delete it"
                for name in ("secrets.yaml", "credentials.yaml") if (home.root / name).exists()]
    if not (frozen() and sys.platform == "win32"):
        return []
    from . import entries, update

    folder = Path(sys.executable).parent
    try:
        return entries.follow(folder) + update.clean_up(folder, home)
    except Exception as e:  # (Taskloom starts all the same; tried again at its next start)
        return [f"Could not see to Taskloom's Start menu and Startup entries and older versions: {update.plainly(e)}"]


def main(argv=None) -> int:
    from . import __version__

    parser = argparse.ArgumentParser(prog="taskloom", description="Run and check Taskloom flows.")
    parser.add_argument("--version", action="version", version=f"taskloom {__version__}")
    parser.add_argument("--home", metavar="FOLDER", help="the Taskloom folder (instead of TASKLOOM_HOME or ~/.taskloom)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="run a flow")
    p.add_argument("flow")
    p.add_argument("--param", action="append", metavar="NAME=VALUE", help="override a parameter (repeatable)")
    p.add_argument("--json-events", action="store_true", help="print events as JSON lines on stdout")
    p.add_argument("--as-of", metavar="DATETIME", help="compute parameters as if it were this local time (YYYY-MM-DD HH:MM)")
    p.add_argument("--only", metavar="BLOCK", help="run just this block, with the inputs it got in --inputs-from")
    p.add_argument("--from", dest="run_from", metavar="BLOCK",
                   help="run this block and every block after it; the blocks before them are not run again: "
                        "what they held in --inputs-from is used")
    p.add_argument("--inputs-from", metavar="RUN", type=int, help="the run whose inputs --only (or --from) uses")
    p.add_argument("--all-items", action="store_true",
                   help="with --from or --only on a Loop: run every item again (otherwise it carries on: only the "
                        "items that did not finish in --inputs-from run, each from the block where it stopped; --only, "
                        "when every item finished there, runs them all again)")
    p.add_argument("--repeat", action=argparse.BooleanOptionalAction, default=None,
                   help="with --from or --only: what may already have happened in --inputs-from (e.g. an email that "
                        "may have been sent) is done again (--repeat), or left as it is, needing you, while the rest "
                        "runs (--no-repeat); without either, such a run is refused, naming it")
    p.add_argument("--input", metavar="NAME=VALUE", action="append", default=[],
                   help="with --only or --from: give this input a value (a Python expression, e.g. 42, 'text', [1, 2], "
                        "table('data.csv'); empty for no value) instead of the one it got in --inputs-from")
    p.add_argument("--start-at", metavar="DATETIME",
                   help="load the flow and check it, then wait until this local time (YYYY-MM-DDTHH:MM:SS, or with "
                        "its UTC offset, e.g. +01:00) to begin the run; at once if it has passed (as for a run the "
                        "scheduler starts at its time)")
    p.add_argument("--if-scheduled", nargs=4, metavar=("SERVICE", "ROW", "EPOCH", "STARTED"),
                   help="as it begins, claim the row ROW that the scheduler service SERVICE saved for this run of the "
                        "flow's schedule (--scheduled, its --trigger) at the --start-at time, so it runs once: begin "
                        "only if that service is the one on and has not been turned off since it started this run (its "
                        "epoch EPOCH; while it is off, only a run waiting its turn for a flow you let finish begins), "
                        "that schedule is unchanged, the row is still there, no other run of the flow is going (unless "
                        "its Overlap is allow), and, for a run for its time, it begins at most 2 minutes after "
                        "STARTED, when that service started this process (with its UTC offset); else end with exit "
                        "code 3 (the scheduler sets it)")
    p.add_argument("--trigger", metavar="BLOCK", help="the Schedule block that started this run (the scheduler sets it)")
    p.add_argument("--scheduled", metavar="SCHEDULE",
                   help="the scheduler service started this run for the flow's schedule (its --trigger) SCHEDULE (e.g. "
                        "'cron 0 7 * * *'): its run history says so; it reads cancel requests as JSON lines on stdin "
                        "and goes on if stdin closes; and if its process stops unexpectedly, whoever finds it gone "
                        "tells you (the scheduler sets it)")
    p.add_argument("--notify", action="store_true",
                   help="email the result as the notify settings say (the scheduler does this)")
    p.add_argument("--interactive", action="store_true",
                   help="read cancel requests and answers to questions as JSON lines on stdin (used by the editor)")
    p.set_defaults(func=_run_hiding_below_print)
    p = sub.add_parser("validate", help="check a flow without running it")
    p.add_argument("flow")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("check", help="find what this version can fix in flows (and fix it with --fix) and what needs you")
    p.add_argument("flows", nargs="*", help="flow files (default: the scheduled flows)")
    p.add_argument("--fix", action="store_true", help="fix what can be fixed, after a backup into <Taskloom folder>/backups")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("scheduler", help="run scheduled flows (keeps running)")
    p.add_argument("--headless", action="store_true", help="no tray icon; for servers")
    p.add_argument("--at-login", choices=["on", "off"], help="start the scheduler when you log in (Windows)")
    p.add_argument("--unless-paused", action="store_true",
                   help="do not start if you turned the scheduler service off (how starting at login starts it)")
    p.set_defaults(func=cmd_scheduler)
    s = p.add_subparsers(dest="scheduler_command").add_parser(
        "unlock", help="on a server, run by the PC: give the running scheduler its key; reads one JSON object on "
                       "standard input")
    s.set_defaults(func=cmd_secret_server, server_command="unlock")
    p = sub.add_parser("editor", help="open the visual editor")
    p.add_argument("flows", nargs="*", help="flow files to open")
    p.set_defaults(func=cmd_editor)
    p = sub.add_parser("connection", help="manage connections")
    connection_sub = p.add_subparsers(dest="connection_command", required=True)
    c = connection_sub.add_parser("test", help="check that a connection connects and logs in")
    c.add_argument("name")
    c.set_defaults(func=cmd_connection_test)
    p = sub.add_parser("env", help="your Python environment for Python Code blocks")
    env_sub = p.add_subparsers(dest="env_command", required=True)
    e = env_sub.add_parser("create", help="create it (from the python setting, or a Python found here)")
    e.add_argument("--python", help="the Python to create it from")
    e = env_sub.add_parser("pip", help="run pip in it, e.g. taskloom env pip install requests")
    e.add_argument("pip_args", nargs=argparse.REMAINDER)
    env_sub.add_parser("info", help="where it is and whether it exists")
    p.set_defaults(func=cmd_env)
    p = sub.add_parser("secret", help="manage credentials: cards of keys, their values in the system's credential "
                                      "store")
    secret_sub = p.add_subparsers(dest="secret_command", required=True)
    s = secret_sub.add_parser("set", help="store the value of CARD.key, e.g. UAT.password (asks for it)")
    s.add_argument("reference", metavar="CARD.key")
    s.add_argument("value", nargs="*", help=argparse.SUPPRESS)  # (refused: never a value on the command line)
    s.add_argument("--stdin", action="store_true",
                   help="read the value from standard input (a line break at its end is left out)")
    s.set_defaults(func=cmd_secret_set)
    s = secret_sub.add_parser("list", help="the cards and their keys, never a value")
    s.set_defaults(func=cmd_secret_list)
    s = secret_sub.add_parser("delete", help="delete a key (CARD.key) or a whole card (CARD), and their values")
    s.add_argument("reference", metavar="CARD.key|CARD")
    s.set_defaults(func=cmd_secret_delete)
    for name, what in (("receive", "add the cards sent from the PC to this server's (makes its file with the key sent "
                                   "if there is none)"),
                       ("change-key", "seal this server's cards with a new key"),
                       ("start-over", "replace this server's cards, without its key, by those sent"),
                       ("status", "whether this server has cards, and whether its scheduler runs locked")):
        s = secret_sub.add_parser(name, help=f"on a server, run by the PC (Send to server…): {what}; reads one JSON "
                                             "object on standard input")
        s.set_defaults(func=cmd_secret_server, server_command=name)
    p = sub.add_parser("look", help="the Table look kept in the Taskloom folder")
    look_sub = p.add_subparsers(dest="look_command", required=True)
    for name, what in (("status", "the table look kept here, if any"), ("receive", "keep the table look sent")):
        look_sub.add_parser(name, help=f"on a server, run by the PC (Table look → Send to server…): {what}; reads one "
                                       "JSON object on standard input")
    p.set_defaults(func=cmd_look_server)

    args = parser.parse_args(argv)
    if args.home:  # (as TASKLOOM_HOME: also for the runs and services this process starts)
        os.environ["TASKLOOM_HOME"] = str(Path(args.home).resolve())
    try:
        home = Home.default()
        args.told = _at_start(home)
        if args.func is not cmd_editor:  # (the editor says it in its status bar)
            for line in args.told:
                print(line, file=sys.stderr)
        return args.func(args, home)
    except FlowError as e:
        for message in e.errors:
            print(f"error: {message}", file=sys.stderr)
        return EXIT_INVALID
    except credentials.CredentialError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_FAILED
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INVALID
    except KeyboardInterrupt:  # e.g. a second Ctrl+C during a run: it is recorded as cancelled
        print("stopped", file=sys.stderr)
        return EXIT_CANCELLED


class _Hiding:
    """A text stream that writes what it is given with every secret this process has read as *** (engine.redact):
    what a run prints (also what a block's code or a library writes straight to it, or logs with Python's logging),
    so what the editor's Log, the scheduler service and the terminal get; error lines; a connection's test. Whole
    lines at a time (the rest when flushed), so a secret written in parts is found too; lines that may begin a secret
    of several lines wait for the rest (relay.ready; at a flush in a run, in the relay below)."""

    def __init__(self, stream):
        self._stream, self._held = stream, ""
        self._lock = threading.RLock()  # (re-entered by a Ctrl+C handler that prints while a line is written)
        self._relay = None  # (a run's: see _hide_below_print)

    def write(self, text: str) -> int:
        with self._lock:
            whole = self._held + text
            end = relay.ready(whole, several_lines())
            self._held = whole[end:]
            if end:
                self._stream.write(redact(whole[:end]))
        return len(text)

    def flush(self):
        with self._lock:
            held, self._held = self._held, ""
            if held:
                self._stream.write(redact(held))
            self._stream.flush()
            if self._relay is not None:
                self._relay.flushed()

    def __getattr__(self, name):  # (fileno, encoding, isatty, …: the stream's own)
        return getattr(self._stream, name)


def run_cli(argv=None):
    """Entry point of the `taskloom` program."""
    # On Windows, printed into a pipe or a file, stdout is in the ANSI code page (e.g. cp1252): text it cannot
    # show (a flow named with → or 📈) is written escaped, as on stderr, instead of failing the command. The
    # editor reads the output as UTF-8, so started by the editor (its arguments in ARGS_VARIABLE) it writes UTF-8.
    encoding = "utf-8" if ARGS_VARIABLE in os.environ else None
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:  # None under pythonw (no console)
            stream.reconfigure(encoding=encoding, errors="backslashreplace")
    sys.stdout, sys.stderr = (None if stream is None else _Hiding(stream) for stream in (sys.stdout, sys.stderr))
    if ARGS_VARIABLE in os.environ:  # how the editor starts it (not passed on to the blocks of a run)
        argv = json.loads(os.environ.pop(ARGS_VARIABLE))
    code = main(argv)
    jpype = sys.modules.get("jpype")
    if jpype is not None and jpype.isJVMStarted():
        # Everything is saved by now. Python's shutdown can crash or hang once the Java bridge
        # has run in a worker thread ("FATAL: exception not rethrown"), so leave right away.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":  # python -m taskloom.cli: runs as the module taskloom.cli, as the taskloom program does
    import taskloom.cli  # (not as a second copy of it named __main__)

    taskloom.cli.run_cli()
