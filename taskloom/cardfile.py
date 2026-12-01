"""A server's cards in one encrypted file, <Taskloom folder>/cards.sealed (stage 6; notes: the stage's design contract,
"The file"). Declarations only, so the tests can be collected; the implementation is still to be written."""

from __future__ import annotations


class CardFileError(Exception):
    """A refusal: `why` is wrong-key, damaged, newer or not-private; `message` is what Taskloom says."""

    def __init__(self, why: str, message: str):
        super().__init__(message)
        self.why, self.message = why, message


def seal(cards: dict, key: str) -> bytes:
    raise NotImplementedError("cardfile.seal")


def unseal(data: bytes, key: str) -> dict:
    raise NotImplementedError("cardfile.unseal")


def read(root, key: str) -> dict | None:
    raise NotImplementedError("cardfile.read")


def exists(root) -> bool:
    raise NotImplementedError("cardfile.exists")


def write(root, cards: dict, key: str) -> None:
    raise NotImplementedError("cardfile.write")


def merge(old: dict, sent: dict) -> tuple[dict, list, list, list]:
    raise NotImplementedError("cardfile.merge")
