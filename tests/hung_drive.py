"""A drive that does not answer for a while, as a network drive whose server is down, for tests: a folder that every
touch of waits for (its files' times, whether they are there, their real path, what they hold), in the program that has
it connected (Drive.connected). It only stands in Python's own functions for files, on Windows as on Linux and macOS:
what Qt or another program does with the folder does not wait."""

import builtins
import contextlib
import io
import math
import os
import re
import threading
import time
from pathlib import Path

TOUCHES = ((os, ("stat", "lstat", "open", "readlink", "scandir", "listdir", "access")),
           (os.path, ("realpath", "exists", "lexists", "isdir", "isfile", "islink")),
           (io, ("open",)), (builtins, ("open",)))
_stat = os.stat  # (the marks below are looked at also while the drive hangs)


class Drive:
    """The drive at `folder` (made here), the same one in each program that has it connected. A program's main thread
    waits `main_waits` seconds in all each time the drive hangs, then goes on as if it had answered: an editor whose
    window waits for the drive is then seen to, and the test still ends."""

    def __init__(self, folder: Path, main_waits: float = math.inf):
        folder.mkdir(exist_ok=True)
        self.folder, self.main_waits = folder, main_waits
        self._hangs = folder.with_name(f"{folder.name}.hangs")  # there while the drive does not answer
        self._waited = 0.0  # s, by the main thread, since the drive last stopped answering

    def stop_answering(self):
        self._waited = 0.0
        self._hangs.write_text("")

    def answer(self):
        self._hangs.unlink(missing_ok=True)

    def asked_by(self, pid: int) -> bool:
        """The program `pid` has touched the drive while it did not answer."""
        return self._asked(pid).exists()

    def _asked(self, pid: int) -> Path:
        return self.folder.with_name(f"{self.folder.name}.asked-{pid}")

    @contextlib.contextmanager
    def connected(self):
        """This program sees the drive."""
        real = [(module, name, getattr(module, name)) for module, names in TOUCHES for name in names]
        for module, name, touch in real:
            setattr(module, name, self._that_waits(touch))
        try:
            yield self
        finally:
            for module, name, touch in real:
                setattr(module, name, touch)

    def _that_waits(self, touch):
        def waits(*args, **kwargs):
            path = args[0] if args else kwargs.get("path")
            if (isinstance(path, (str, bytes, os.PathLike)) and self._is_hanging()
                    and self.folder.name in re.split(r"[\\/]", os.fsdecode(path))):
                self._wait()
            return touch(*args, **kwargs)
        return waits

    def _is_hanging(self) -> bool:
        try:
            _stat(self._hangs)
        except OSError:
            return False
        return True

    def _wait(self):
        self._asked(os.getpid()).write_text("")
        in_main = threading.current_thread() is threading.main_thread()
        last = time.monotonic()
        while self._is_hanging() and not (in_main and self._waited >= self.main_waits):
            time.sleep(0.02)
            now = time.monotonic()
            if in_main:
                self._waited += now - last
            last = now
