"""How to start Taskloom's own programs as new processes, from source or from a packaged build.

A packaged build has two programs side by side: `taskloom` (command line, used for runs
and the scheduler) and `taskloomw` (no console window; opens the editor by default).
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

from . import relay

EXE =".exe" if sys.platform == "win32" else ""
ARGS_VARIABLE = "TASKLOOM_ARGS"  # the command line program's arguments (a JSON list), instead of its own
RELAY_ARGUMENT = "--relay"  # the packaged command line program as a run's relay (taskloom/relay.py)


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def runner_command() -> list[str]:
    """The command line program; it prints to a console, so runs report back through stdout."""
    if frozen():
        return [str(Path(sys.executable).with_name(f"taskloom{EXE}"))]
    return [sys.executable, "-m", "taskloom.cli"]


def windowed_command() -> list[str]:
    """For things started with no console window: the scheduler at login, the editor from the tray."""
    if frozen():
        windowed = Path(sys.executable).with_name(f"taskloomw{EXE}")
        return [str(windowed if windowed.exists() else Path(sys.executable).with_name(f"taskloom{EXE}"))]
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return [str(pythonw if pythonw.exists() else sys.executable), "-m", "taskloom.cli"]


def not_started(program, said: str) -> str:
    """What to tell when `program` could not be started; `said`: the system's reason."""
    return (f"{program} could not be started. The system said: {said.strip().rstrip('.')}. Check that the file is "
            "there and may be run; an antivirus program may have blocked it.")


# (taskloom/relay.py by itself, as the module it is: not the package, whose start takes long)
_RELAY_START = ("import importlib.util, sys; "
                "spec = importlib.util.spec_from_file_location('taskloom.relay', sys.argv[1]); "
                "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); "
                "sys.exit(module.main(*sys.argv[2:4]))")


def relay_command() -> list[str]:
    """How to start the relay of a run's output: the packaged program with --relay, or taskloom/relay.py by itself
    (-I: not the folder it starts in, nor PYTHONPATH; the installed packages, as a copy mutation testing makes of it
    imports one)."""
    if frozen():
        return [*runner_command(), RELAY_ARGUMENT]
    return [sys.executable, "-I", "-c", _RELAY_START, relay.__file__]


def _to_look_into(pid: int) -> tuple[int, bool]:
    """Windows: a handle to ask about the process `pid` (0: none), and whether there is one that Windows does not let
    this user look into (another user's, or one of higher rights)."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    return handle, not handle and ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED


def pid_alive(pid: int) -> bool:
    """Whether the process `pid` is running (e.g. a run's, recorded in its history)."""
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        import ctypes

        handle, refused = _to_look_into(pid)
        if not handle:
            return refused
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def run_alive(pid: int | None, began: float | None) -> bool:
    """Whether a run is still going, from its run history (History.running): its process `pid` runs, and it is the
    run's, as it began by `began`, the moment the run began (seconds since 1970). Once a process has ended, another
    program may get its number (after a restart, any program). Not known (None): not going."""
    since = process_began(pid) if pid and isinstance(began, (int, float)) and pid_alive(pid) else None
    return since is not None and since <= began


def process_began(pid: int) -> float | None:
    """When the process `pid` began (seconds since 1970, UTC); None if that cannot be told."""
    import ctypes

    try:
        if sys.platform == "win32":
            from ctypes import wintypes

            handle, refused = _to_look_into(pid)
            if not handle:
                return _began_in_the_list(pid) if refused else None
            times = [wintypes.FILETIME() for _ in range(4)]  # creation, exit, kernel, user
            try:
                if not ctypes.windll.kernel32.GetProcessTimes(handle, *map(ctypes.byref, times)):
                    return None
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            return _since_1970(times[0].dwHighDateTime << 32 | times[0].dwLowDateTime)
        if sys.platform.startswith("linux"):  # ticks after the boot, which /proc/stat gives in seconds since 1970
            ticks = int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19])
            boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines()
                        if line.startswith("btime "))
            return boot + ticks / os.sysconf("SC_CLK_TCK")
        if sys.platform == "darwin":  # sysctl kern.proc.pid.<pid>: a kinfo_proc, which starts with when it began
            sysctl = ctypes.CDLL(None).sysctl
            sysctl.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                               ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
            info, size = ctypes.create_string_buffer(1024), ctypes.c_size_t(1024)
            if sysctl((ctypes.c_int * 4)(1, 14, 1, pid), 4, info, ctypes.byref(size), None, 0) or size.value < 16:
                return None  # (none: no such process)
            seconds, microseconds = struct.unpack_from("qi", info)  # struct timeval
            return seconds + microseconds / 10 ** 6
    except (OSError, ValueError, IndexError, StopIteration):  # e.g. it has just ended
        return None
    return None


def _since_1970(filetime: int) -> float:
    """Windows' time (in 100 ns since 1601) in seconds since 1970."""
    return filetime / 10 ** 7 - 11644473600


def _began_in_the_list(pid: int) -> float | None:
    """Windows: when the process `pid` began, from the list of all processes, which any user may read, as Task Manager
    does, also of a process that it may not open. None: not in the list."""
    import ctypes

    query, size = ctypes.windll.ntdll.NtQuerySystemInformation, ctypes.c_ulong(1 << 20)
    while True:
        processes = ctypes.create_string_buffer(size.value)
        status = query(5, processes, size, ctypes.byref(size)) & 0xffffffff  # SystemProcessInformation
        if status != 0xc0000004:  # STATUS_INFO_LENGTH_MISMATCH: too small for them all, `size` says how much it takes
            break
        size.value += 1 << 16  # (and more may start meanwhile)
    if status:
        return None
    at = 0
    while True:  # each a SYSTEM_PROCESS_INFORMATION: where the next one is, when it began, its number
        further, began, number = (struct.unpack_from(kind, processes, at + where)[0]
                                  for kind, where in (("I", 0), ("q", 32), ("P", 56 + 3 * struct.calcsize("P"))))
        if number == pid:
            return _since_1970(began)
        if not further:
            return None
        at += further
