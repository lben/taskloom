"""What kind of error a block's failure is, which says whether another try can help: one that can never work (a
wrong setting, a refused password), one that may pass later (the default), or one before anything was sent."""

from __future__ import annotations

NEVER = "can never work"
LATER = "may pass later"
UNSENT = "nothing sent yet"

# Whys of errors that can never work: a setting the block cannot do without (a connection or a secret that is not
# there); a setting that is wrong (e.g. a placeholder that cannot be filled in).
MISSING = "a setting is missing"
SETTINGS = "its settings are missing or wrong"


def mark(error: BaseException, kind: str, why: str = "") -> BaseException:
    """Gives `error` its kind (and why, for NEVER) and returns it, as in `raise mark(...)`."""
    error._failkind = (kind, why)
    return error


def kind_of(error: BaseException) -> tuple[str, str]:
    """(kind, why) of `error` or of the first marked error it was raised from or while handling; (LATER, "") when
    none is marked."""
    seen, stack = set(), [error]
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        if (found := getattr(e, "_failkind", None)) is not None:
            return found
        stack += [getattr(e, "__context__", None), getattr(e, "__cause__", None)]  # (the cause is looked at first)
    return LATER, ""
