"""DIAGNOSTIC, for a local branch only (try/editor-exit): why the editor started again by tests/test_find_bar.py now and
then ends with 0xC0000005 on Windows. Each test starts that program many times and always fails, to show its report: how
often each exit code came, and for each bad one its stderr, what it added to Taskloom's crash.log (the Python stacks of
all threads) and, in "native", the libraries' own stack."""

import collections
import ctypes
import json
import os
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import Qt

from tests.test_find_bar import NEXT_START, open_find, settle, show_log

HERE = os.environ.get("TRY_HERE")  # (tried on a Mac: fewer starts, the C library's exit in place of os._exit)
pytestmark = pytest.mark.skipif(sys.platform != "win32" and not HERE, reason="the crash is on Windows")

ENDS = '    return 0\n\n\nQApplication.exec = opened  # started: look at it instead of waiting to be closed\n' \
       'code = cli.main(["editor"])\nos._exit(code)\n'
assert NEXT_START.endswith(ENDS), NEXT_START[-300:]
BODY = NEXT_START.removesuffix(ENDS)
EXEC = "\n\nQApplication.exec = opened\n"
MARK = 'os.write(2, b"(the editor returned; now the process ends)\\n")\n'
EXIT = "import ctypes; ctypes.PyDLL(None).exit(code)\n" if HERE else "os._exit(code)\n"
AS_THE_TEST = BODY + "    return 0\n" + EXEC + 'code = cli.main(["editor"])\n' + MARK + EXIT
# As a person ends it: the window closed, then taskloom's own entry point (sys.exit).
PERSON = (BODY.replace("time.monotonic() + 10", "time.monotonic() + 2")
          + "    win.close()\n    settle(0.05)\n    return 0\n" + EXEC
          + 'sys.argv = ["taskloom", "editor"]\ncli.run_cli()\n')
NATIVE = BODY + "    return 0\n" + EXEC + 'code = cli.main(["editor"])\n' + r'''
import ctypes, traceback
from ctypes import wintypes as wt


class Module(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("size", wt.DWORD), ("entry", ctypes.c_void_p)]


class Record(ctypes.Structure):
    _fields_ = [("code", wt.DWORD), ("flags", wt.DWORD), ("next", ctypes.c_void_p), ("address", ctypes.c_void_p),
                ("n", wt.DWORD), ("info", ctypes.c_size_t * 15)]


class Pointers(ctypes.Structure):
    _fields_ = [("record", ctypes.POINTER(Record)), ("context", ctypes.c_void_p)]


k32, me, seen = None, ctypes.c_void_p(-1), []


def note(pointers):
    record = pointers.contents.record.contents
    if record.code == 0xC0000005 and len(seen) < 3:
        seen.append(1)
        trace = (ctypes.c_void_p * 200)()
        n = k32.RtlCaptureStackBackTrace(0, 200, trace, None)
        os.write(2, ("NATIVE " + json.dumps({"at": record.address, "does": list(record.info[:2]), "thread":
                 k32.GetCurrentThreadId(), "main": main, "frames": list(trace[:n])}) + "\n").encode())
    return 0  # (the search for a handler goes on, as without this one)


try:
    k32 = ctypes.WinDLL("kernel32")
    main = k32.GetCurrentThreadId()
    handles, need = (ctypes.c_void_p * 4096)(), wt.DWORD()
    k32.K32EnumProcessModules(me, handles, ctypes.sizeof(handles), ctypes.byref(need))
    modules = []
    for handle in handles[:need.value // ctypes.sizeof(ctypes.c_void_p)]:
        module, name = Module(), ctypes.create_unicode_buffer(1024)
        k32.K32GetModuleInformation(me, ctypes.c_void_p(handle), ctypes.byref(module), ctypes.sizeof(module))
        k32.K32GetModuleFileNameExW(me, ctypes.c_void_p(handle), name, 1024)
        modules.append([module.base, module.size, name.value])
    with open("modules.json", "w", encoding="utf-8") as f:
        json.dump(modules, f)
    handler = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.POINTER(Pointers))(note)
    k32.AddVectoredExceptionHandler.argtypes = (ctypes.c_ulong, ctypes.c_void_p)
    k32.AddVectoredExceptionHandler.restype = ctypes.c_void_p
    k32.AddVectoredExceptionHandler(0, ctypes.cast(handler, ctypes.c_void_p))  # (after faulthandler's own)
except Exception:
    traceback.print_exc()
''' + MARK + EXIT


class Symbol(ctypes.Structure):  # SYMBOL_INFOW
    _fields_ = [("SizeOfStruct", ctypes.c_uint32), ("TypeIndex", ctypes.c_uint32), ("Reserved", ctypes.c_uint64 * 2),
                ("Index", ctypes.c_uint32), ("Size", ctypes.c_uint32), ("ModBase", ctypes.c_uint64),
                ("Flags", ctypes.c_uint32), ("Value", ctypes.c_uint64), ("Address", ctypes.c_uint64),
                ("Register", ctypes.c_uint32), ("Scope", ctypes.c_uint32), ("Tag", ctypes.c_uint32),
                ("NameLen", ctypes.c_uint32), ("MaxNameLen", ctypes.c_uint32), ("Name", ctypes.c_wchar * 1)]


def named(line: str, modules: list) -> str:
    """The stack of a NATIVE line: each frame's library, its offset there, and the exported function just before it."""
    crash = json.loads(line.removeprefix("NATIVE "))
    try:
        dbghelp, us = ctypes.WinDLL("dbghelp"), ctypes.c_void_p(0x51515)
        dbghelp.SymSetOptions(0x2 | 0x4)  # undecorated names, loaded when asked for
        dbghelp.SymInitializeW(us, None, False)
        dbghelp.SymLoadModuleExW.restype = ctypes.c_uint64
        dbghelp.SymLoadModuleExW.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                             ctypes.c_uint64, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)
        dbghelp.SymFromAddrW.argtypes = (ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_void_p)
        for base, size, path in modules:
            dbghelp.SymLoadModuleExW(us, None, path, None, base, size, None, 0)
    except (OSError, AttributeError) as e:
        dbghelp = None
        print("no names:", e)

    def frame(address):
        found = next(((base, path) for base, size, path in modules if base <= (address or 0) < base + size), None)
        if found is None:
            return f"  {address or 0:#x} (in no library)"
        text = f"  {os.path.basename(found[1])}+{address - found[0]:#x}"
        if dbghelp is not None:
            room = ctypes.create_string_buffer(ctypes.sizeof(Symbol) + 2 * 1024)
            symbol, past = ctypes.cast(room, ctypes.POINTER(Symbol)).contents, ctypes.c_uint64()
            symbol.SizeOfStruct, symbol.MaxNameLen = ctypes.sizeof(Symbol), 1024
            if dbghelp.SymFromAddrW(us, address, ctypes.byref(past), room):
                text += f"  {ctypes.wstring_at(ctypes.addressof(room) + Symbol.Name.offset)[:160]} +{past.value:#x}"
        return text

    said = [f"access violation at:\n{frame(crash['at'])}",
            f"{'writing' if crash['does'][0] == 1 else 'reading'} address {crash['does'][1]:#x}, in "
            + ("the main thread" if crash["thread"] == crash["main"] else "another thread"),
            "the stack, innermost first:"]
    return "\n".join([*said, *map(frame, crash["frames"])])


@pytest.mark.parametrize("what, program, times, extra", [
    ("as the test", AS_THE_TEST, 40, {"TRY_NO_MEND": "1"}),
    ("native", NATIVE, 25, {"TRY_NO_MEND": "1"}),
    ("mended", AS_THE_TEST, 40, {}),
    ("a person quits", PERSON, 40, {"TRY_NO_MEND": "1"}),
    ("a person quits, Qt's own Windows platform", PERSON, 20, {"TRY_NO_MEND": "1", "QT_QPA_PLATFORM": "windows"}),
], ids=["as-the-test", "native", "mended", "person", "person-windows"])
def test_how_the_editor_ends(win, qtbot, tmp_path, what, program, times, extra):
    show_log(win, ["needle"])  # (all as the test does, before it starts the editor again)
    bar = open_find(win, qtbot, win.log.text)
    bar.set_toggles(regex=False, case=True)
    bar.key(Qt.Key_Escape)
    win.settings.sync()
    settle()
    if HERE:
        times, extra = int(HERE), {name: value for name, value in extra.items() if name != "QT_QPA_PLATFORM"}
    crash_log = win.home.root / "crash.log"
    codes, bad, began = collections.Counter(), [], time.monotonic()
    for start in range(times):
        before = crash_log.stat().st_size if crash_log.exists() else 0
        for marker in win.safety.recovery_dir.glob("editor-*.running"):  # (an earlier start's, which never closed its
            if marker != win.safety.marker:  # window: this one is to start as the test's does)
                marker.unlink()
        try:
            ended = subprocess.run(
                [sys.executable, "-c", program], cwd=tmp_path, capture_output=True, timeout=120,
                env={**os.environ, "TASKLOOM_HOME": str(win.home.root), "QT_QPA_PLATFORM": "offscreen",
                     "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring", **extra})
            code, out, err = ended.returncode, ended.stdout, ended.stderr
        except subprocess.TimeoutExpired as e:
            code, out, err = "did not end", e.stdout or b"", e.stderr or b""
        out, err = (text.decode("utf-8", "replace") for text in (out, err))
        codes[f"{code:#x}" if isinstance(code, int) else code] += 1
        if code != 0 or '"field"' not in out:
            added = crash_log.read_bytes()[before:].decode("utf-8", "replace") if crash_log.exists() else ""
            stacks = [line for line in err.splitlines() if line.startswith("NATIVE ")]
            if stacks:
                modules = json.loads((tmp_path / "modules.json").read_text(encoding="utf-8"))
                err = "\n".join([line for line in err.splitlines() if not line.startswith("NATIVE ")]
                                + [named(line, modules) for line in stacks])
            bad.append(f"---- start {start + 1}: exit code {code}\nstdout: {out[-600:]}\nstderr: {err[-16000:]}\n"
                       f"crash.log: {added[-6000:]}")
    pytest.fail("\n".join([f"RESULT {what}: {times} starts in {time.monotonic() - began:.0f} s, exit codes "
                           f"{dict(codes)}", *bad[:8], f"({len(bad)} bad in all)"]), pytrace=False)
