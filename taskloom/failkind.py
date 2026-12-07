"""What kind of error a block's failure is, which says whether another try can help: one that can never work (a
wrong setting, a refused password), one that may pass later (the default), or one before anything was sent. And,
for a block that may change something outside, how far its failed try got (its outcome): nothing done, part done,
or it may have happened."""

from __future__ import annotations

NEVER = "can never work"
LATER = "may pass later"
UNSENT = "nothing sent yet"

# Whys of errors that can never work: a setting the block cannot do without (a connection or a secret that is not
# there); a setting that is wrong (e.g. a placeholder that cannot be filled in).
MISSING = "a setting is missing"
SETTINGS = "its settings are missing or wrong"

# Outcomes of a failed try of a block that may change something outside (the engine's _outcome): its work did not
# happen; some of its steps were done (Move, Copy and Delete Files, file by file); it may have happened.
NOTHING_DONE = "nothing done"
PART_DONE = "part done"
MAY_HAVE = "may have happened"


def mark(error: BaseException, kind: str, why: str = "", *, outcome: str | None = None,
         wait: float | None = None) -> BaseException:
    """Gives `error` its kind (and why, for NEVER) and returns it, as in `raise mark(...)`. `outcome`: how far the try
    got, where the engine's rule would guess wrong (e.g. NOTHING_DONE: the server refused it once it had it); `wait`:
    the seconds the server asked to wait before another try (Retry-After)."""
    error._failkind = (kind, why)
    if outcome is not None:
        error._outcome = outcome
    if wait is not None:
        error._wait = wait
    return error


def kind_of(error: BaseException) -> tuple[str, str]:
    """(kind, why) of `error` or of the first marked error it was raised from or while handling; (LATER, "") when
    none is marked."""
    return _first(error, "_failkind") or (LATER, "")


def outcome_of(error: BaseException) -> str | None:
    """The outcome `error` (or the first error it was raised from or while handling that has one) was marked with."""
    return _first(error, "_outcome")


def wait_of(error: BaseException) -> float | None:
    """The wait the server asked for that `error` (or the first error it came from that has one) was marked with."""
    return _first(error, "_wait")


def _first(error: BaseException, attribute: str):
    """`attribute` of `error` or of the first error it was raised from or while handling that has it; None if none."""
    seen, stack = set(), [error]
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        if (found := getattr(e, attribute, None)) is not None:
            return found
        stack += [getattr(e, "__context__", None), getattr(e, "__cause__", None)]  # (the cause is looked at first)
    return None
