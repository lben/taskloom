"""Tests only: whether a Taskloom program a test starts acts as a PC or as a server.

Python imports this file as it starts, because this folder is on every program's PYTHONPATH (tests/conftest.py puts it
there). With the environment variable TEST_ON_A_PC set to "1" (a PC) or "0" (a server), taskloom.credentials.ON_A_PC is
set from it as soon as that module has been imported, before any of Taskloom reads it. Without the variable this file
imports nothing and changes nothing. conftest sets TEST_ON_A_PC=1, so on every system the programs act as a PC; a
server-side test sets TEST_ON_A_PC=0 for the programs it starts (tests/sshserver.py does for every command it runs).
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
