"""Tests only: whether a Taskloom program a test starts acts as a PC or as a server, and os._exit in one with Qt.

Python imports this file as it starts, because this folder is on every program's PYTHONPATH (tests/conftest.py puts it
there). With the environment variable TEST_ON_A_PC set to "1" (a PC) or "0" (a server), taskloom.credentials.ON_A_PC is
set from it as soon as that module has been imported, before any of Taskloom reads it. conftest sets TEST_ON_A_PC=1, so
on every system the programs act as a PC; a server-side test sets TEST_ON_A_PC=0 for the programs it starts
(tests/sshserver.py does for every command it runs).

On Windows, a program with Qt that a test ends with os._exit, its window left as it is, ends there and then, as on Linux
and macOS. Windows' own os._exit still runs every library's clean-up: PySide's destroys the widgets one by one, and the
editor's event filters, called meanwhile, now and then crash it (0xC0000005 instead of its exit code). Taskloom's own
editor never ends so: taskloom.cli.run_cli ends it with sys.exit.
"""

import os
import sys

_ROLE = os.environ.get("TEST_ON_A_PC")

if _ROLE in ("0", "1"):

    class _SetsTheRole:
        """An import hook for taskloom.credentials only: it lets the other finders find the module, then sets ON_A_PC
        right after the module's own code has run."""

        def find_spec(self, name, path=None, target=None):
            if name != "taskloom.credentials":
                return None
            for finder in sys.meta_path:
                if finder is self or not hasattr(finder, "find_spec"):
                    continue
                spec = finder.find_spec(name, path, target)
                if spec is not None:
                    break
            else:
                return None
            loader, on_a_pc = spec.loader, _ROLE == "1"
            run_module = loader.exec_module

            def exec_module(module):
                run_module(module)
                module.ON_A_PC = on_a_pc

            loader.exec_module = exec_module
            return spec

    sys.meta_path.insert(0, _SetsTheRole())

if sys.platform == "win32" and not os.environ.get("TRY_NO_MEND"):  # (TRY_NO_MEND: the diagnostic's runs without it)
    _clean_up_and_exit = os._exit

    def _exit(code):
        if "PySide6.QtWidgets" in sys.modules:
            import ctypes
            ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), ctypes.c_uint(code))  # (-1: this process)
        _clean_up_and_exit(code)

    os._exit = _exit
