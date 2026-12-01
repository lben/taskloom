"""A server's cards in one encrypted file, <Taskloom folder>/cards.sealed (stage 6; notes: the stage's design contract,
"The file"). Only a server has it: the PC sends the cards and their values (taskloom secret receive), sealed with a
key that only the PC and the server's processes it is given to know.

The bytes: magic TLCARDS\\0 (8) | format 1 (1) | salt (16) | scrypt log2 n, r, p (1 byte each) | key check (32) | nonce
(12) | AES-256-GCM sealed text, with all the bytes before it as associated data | SHA-256 of everything before it (32).
Every later format keeps the magic, the format byte at offset 8 and the trailer. scrypt of the key (Unicode NFC, then
UTF-8) gives 64 bytes: the AES key, then a check key; key check = HMAC-SHA256(check key, b"taskloom key check" + the
bytes before it), so a wrong key is told apart from a file changed after it was written. The sealed text is UTF-8 JSON
{"cards": {CARD: {"uses": X | null, "rows": {key: null | "CARD.key"}, "values": {key: "value"}}}}.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import secrets
import unicodedata
from pathlib import Path

from . import __version__, credentials

NAME = "cards.sealed"
MAGIC = b"TLCARDS\0"
FORMAT = 1
SETTINGS = (17, 8, 1)  # scrypt log2 n, r, p as written; read: 14..18, 1..8, 1..4
_CHECK = b"taskloom key check"
_SUM = 32  # the trailer: SHA-256
_HEAD = 72  # magic, format, salt, settings, key check, nonce
_TAG = 16  # AES-GCM's


class CardFileError(Exception):
    """A refusal: `why` is wrong-key, damaged, newer, not-private (or no-cards); `message` is what Taskloom says."""

    def __init__(self, why: str, message: str):
        super().__init__(message)
        self.why, self.message = why, message


def _keys(key: str, salt: bytes, log2n: int, r: int, p: int) -> tuple[bytes, bytes]:
    """(AES key, check key) of `key`; ValueError for settings scrypt itself refuses."""
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    out = Scrypt(salt=salt, length=64, n=2 ** log2n, r=r, p=p).derive(unicodedata.normalize("NFC", key).encode("utf-8"))
    return out[:32], out[32:]


def seal(cards: dict, key: str) -> bytes:
    """The cards sealed with `key`, a new salt and nonce each time. ValueError for an empty key (C3)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not key:
        raise ValueError("the key is empty: choose a key of at least one character")
    salt, nonce = os.urandom(16), os.urandom(12)
    aes, check = _keys(key, salt, *SETTINGS)
    head = MAGIC + bytes([FORMAT]) + salt + bytes(SETTINGS)
    head += hmac.new(check, _CHECK + head, hashlib.sha256).digest() + nonce
    body = head + AESGCM(aes).encrypt(nonce, json.dumps({"cards": cards}).encode("utf-8"), head)
    return body + hashlib.sha256(body).digest()


def unseal(data: bytes, key: str, path="cards.sealed") -> dict:
    """The cards `data` holds, opened with `key`; CardFileError (naming `path`) if it cannot be."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    damaged = CardFileError("damaged", f"{path} is damaged or was changed since Taskloom wrote it: it is not used "
                                       "(Start over, in Send to server… on the PC, replaces it)")
    if (len(data) < len(MAGIC) + 1 + _SUM or data[:8] != MAGIC
            or not hmac.compare_digest(hashlib.sha256(data[:-_SUM]).digest(), data[-_SUM:])):
        raise damaged
    if data[8] > FORMAT:
        raise CardFileError("newer", f"{path} was made by a newer Taskloom: this one ({__version__}) cannot read it; "
                                     "update Taskloom here")
    log2n, r, p = data[25:28]
    if data[8] == 0 or len(data) < _HEAD + _TAG + _SUM or not (14 <= log2n <= 18 and 1 <= r <= 8 and 1 <= p <= 4):
        raise damaged
    try:
        aes, check = _keys(key, data[9:25], log2n, r, p)
    except ValueError:  # (settings scrypt refuses: r 1 with log2 n 16 or more)
        raise damaged from None
    if not hmac.compare_digest(hmac.new(check, _CHECK + data[:28], hashlib.sha256).digest(), data[28:60]):
        raise CardFileError("wrong-key", "wrong key")
    try:
        found = json.loads(AESGCM(aes).decrypt(data[60:_HEAD], data[_HEAD:-_SUM], data[:_HEAD]).decode("utf-8"))
        cards = found["cards"] if isinstance(found, dict) else None
        check_cards(cards)
    except (InvalidTag, ValueError, KeyError):
        raise damaged from None
    return cards


def check_cards(cards) -> None:
    """ValueError saying why `cards` is not {CARD: {"uses": X | None, "rows": {key: None | "CARD.key"}, "values":
    {key: text}}}, names as credentials.check_name allows, none twice (upper and lower case are one name)."""
    try:
        if not isinstance(cards, dict):
            raise ValueError("the cards are not a mapping of card names to cards")
        for name, card in cards.items():
            credentials.check_name(name, "card")
            if [n.casefold() for n in cards].count(name.casefold()) > 1:
                raise ValueError(f"the card {name} is there twice (upper and lower case are one name)")
            if not isinstance(card, dict) or set(card) != {"uses", "rows", "values"}:
                raise ValueError(f"card {name}: give its uses, rows and values, and nothing else")
            rows, values = card["rows"], card["values"]
            if not isinstance(rows, dict) or not isinstance(values, dict):
                raise ValueError(f"card {name}: its rows and values are mappings of key names")
            if card["uses"] is not None:
                credentials.check_name(card["uses"], "card it uses")
            for key, pointer in rows.items():
                credentials.check_name(key, "key")
                if [k.casefold() for k in rows].count(key.casefold()) > 1:
                    raise ValueError(f"card {name}: the key {key} is there twice (upper and lower case are one name)")
                if pointer is not None:
                    credentials.split(pointer if isinstance(pointer, str) else repr(pointer))
            for key, value in values.items():
                credentials.check_name(key, "key")
                if not isinstance(value, str):
                    raise ValueError(f"card {name}: the value of {key} is not text")
    except credentials.CredentialError as e:
        raise ValueError(str(e)) from None


def exists(root) -> bool:
    return (Path(root) / NAME).exists()


def read(root, key: str) -> dict | None:
    """The cards in <root>/cards.sealed, opened with `key`; None when there is no file. CardFileError if it cannot
    be opened: not-private before anything else, so a wrong key gets the same answer then."""
    return opened(root, key)[0]


def opened(root, key: str) -> tuple[dict | None, tuple | None]:
    """(the cards, as read gives them; the stamp of the very file they were opened from), (None, None) with no file."""
    path = Path(root) / NAME
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return None, None
    with f:
        found = os.fstat(f.fileno())
        if found.st_mode & 0o077:
            raise CardFileError("not-private", f"{path} can be read by others: it is not used until only you can "
                                               f"read it (chmod 600 {path})")
        return unseal(f.read(), key, path), _stamp(found)


def stamp(root) -> tuple | None:
    """Which file <root>/cards.sealed is now, None when there is none: its device, inode, size and modification time.
    Every write makes a new file (_replace), so a stamp that differs from one taken earlier means it was replaced."""
    try:
        return _stamp(os.stat(Path(root) / NAME))
    except FileNotFoundError:
        return None


def _stamp(found: os.stat_result) -> tuple:
    return found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns


def write(root, cards: dict, key: str) -> None:
    """<root>/cards.sealed replaced by the cards sealed with `key` (start over)."""
    data = seal(cards, key)
    with _locked(root):
        _replace(root, data)


def receive(root, key: str, sent: dict) -> tuple[list, list, list]:
    """The cards `sent` merged into the file's (merge), opened and written with `key`; with no file, one is made with
    it. Returns (added, replaced, left_alone). All under the file's lock, so two at once lose no card."""
    with _locked(root):
        new, added, replaced, left_alone = merge(read(root, key) or {}, sent)
        _replace(root, seal(new, key))
    return added, replaced, left_alone


def change_key(root, key: str, new_key: str) -> None:
    """The file's cards, opened with `key`, sealed again with `new_key`. CardFileError no-cards if there is no file."""
    with _locked(root):
        cards = read(root, key)
        if cards is None:
            raise CardFileError("no-cards", "there are no cards on this server yet")
        _replace(root, seal(cards, new_key))


def merge(old: dict, sent: dict) -> tuple[dict, list, list, list]:
    """(new cards, added, replaced, left_alone): each sent card replaces the card of its name whole, in the sent
    spelling (names compared whatever their case), or is added; the others are left as they were."""
    unmatched = {name.casefold(): name for name in sent}
    new, replaced, left_alone = {}, [], []
    for name, card in old.items():
        match = unmatched.pop(name.casefold(), None)
        if match is None:
            new[name] = card
            left_alone.append(name)
        else:
            new[match] = sent[match]
            replaced.append(match)
    added = list(unmatched.values())
    new.update((name, sent[name]) for name in added)
    return new, added, replaced, left_alone


@contextlib.contextmanager
def _locked(root):
    """Held while the file is read for a change and written: an flock on <root>/cards.sealed.lock."""
    import fcntl  # (servers only: never Windows)

    Path(root).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(root) / f"{NAME}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _replace(root, data: bytes):
    """<root>/cards.sealed replaced whole by `data` (SV-8): the file is always the old one or the new one. Temporary
    files a killed write left are removed first (D7)."""
    root = Path(root)
    for left in root.glob(f".{NAME}.*.tmp"):
        left.unlink(missing_ok=True)
    temporary = root / f".{NAME}.{secrets.token_hex(8)}.tmp"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, root / NAME)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    folder = os.open(root, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
