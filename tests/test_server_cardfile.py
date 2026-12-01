"""Credentials on a server (docs/promises/server-credentials.yaml, SV-*): the server's encrypted file of cards,
<Taskloom folder>/cards.sealed, through taskloom.cardfile's public functions (seal, unseal, read, exists, write,
merge). Rows C1, C2, C5, C6, D1-D8 and G2 of the stage's combinations table; the commands that use this file are
tested in tests/test_server_credentials.py.

What the tests take as given (the stage's design contract, "The file"):
- Bytes: magic TLCARDS\\0 (8) | format 1 (1) | salt (16) | scrypt log2 n, r, p (1 byte each; Taskloom writes 17, 8, 1
  and reads 14..18, 1..8, 1..4) | key check (32) | nonce (12) | AES-256-GCM sealed text, with all the bytes before it
  as associated data | SHA-256 of everything before it (32). Every later format keeps the magic, the format byte at
  offset 8 and the trailer.
- scrypt of the key (Unicode NFC, then UTF-8) gives 64 bytes: the first 32 are the AES key, the last 32 a check key;
  key check = HMAC-SHA256(check key, b"taskloom key check" + the bytes before the key check).
- The sealed text is UTF-8 JSON {"cards": {CARD: {"uses": "X" | null, "rows": {key: null | "CARD.key"},
  "values": {key: "value"}}}}; read and unseal give back that "cards" dict.
- Refusals raise CardFileError(why, message), read in this order: not-private (mode & 0o077), damaged (too short, bad
  magic or checksum), newer (format > 1), damaged (format 0, settings out of range), wrong-key (the key check), damaged
  (the seal does not open, the JSON is not of the shape). The error has .why and .message.

The tests write files of their own as the contract says (with the fastest settings it allows, log2 n = 14), to read
what Taskloom wrote and to make files changed on purpose. Servers are never Windows, so neither are these tests.
"""

import hashlib
import hmac
import json
import os
import sys
import unicodedata

import pytest

if sys.platform == "win32":
    pytest.skip("a server is never Windows: the cards file is a server's", allow_module_level=True)

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt  # noqa: E402

from taskloom import __version__, cardfile, credentials  # noqa: E402

MAGIC = b"TLCARDS\0"
KEY = "Correct horse 7"
CARDS = {
    "UAT": {"uses": None, "rows": {"password": None, "host": None},
            "values": {"password": "Uat-Pässwort-1", "host": "uat-db-7"}},
    "DEFAULT": {"uses": "UAT", "rows": {"archive": "PROD.password"}, "values": {}},
    "PROD": {"uses": None, "rows": {"password": None}, "values": {"password": "Prod-Secret-2\nline two"}},
}
OTHER_CARDS = {"OPS": {"uses": None, "rows": {"token": None}, "values": {"token": "ops-token-3"}}}
# Where each part of a format-1 file is (offsets as the contract gives them; the sealed bytes run to the trailer).
PARTS = {"magic": 0, "format": 8, "salt": 9, "log2 n": 25, "r": 26, "p": 27, "key check": 28, "nonce": 60,
         "sealed bytes (first)": 72, "sealed bytes (last)": -33, "checksum": -1}


@pytest.fixture(autouse=True)
def on_a_server(monkeypatch):
    monkeypatch.setattr(credentials, "ON_A_PC", False)


# --- the test's own reading and writing of the format -----------------------------------------------------------

def derive(key: str, salt: bytes, log2n: int, r: int, p: int) -> tuple[bytes, bytes]:
    """(AES key, check key) of `key` with these scrypt settings."""
    out = Scrypt(salt=salt, length=64, n=2 ** log2n, r=r, p=p).derive(unicodedata.normalize("NFC", key).encode("utf-8"))
    return out[:32], out[32:]


def make(cards: dict | None, key: str, fmt: int = 1, settings=(14, 8, 1), text: bytes | None = None) -> bytes:
    """A file made as the contract says, by the test: the cards (or `text` as the sealed text) sealed with `key`."""
    salt, nonce = os.urandom(16), os.urandom(12)
    aes, check = derive(key, salt, *settings)
    head = MAGIC + bytes([fmt]) + salt + bytes(settings)
    head += hmac.new(check, b"taskloom key check" + head, hashlib.sha256).digest() + nonce
    plain = json.dumps({"cards": cards}).encode("utf-8") if text is None else text
    body = head + AESGCM(aes).encrypt(nonce, plain, head)
    return body + hashlib.sha256(body).digest()


def opened(data: bytes, key: str) -> tuple[int, tuple, dict]:
    """The test's own reading of a file as the contract says: (format, (log2 n, r, p), the sealed JSON)."""
    assert data[:8] == MAGIC
    assert hashlib.sha256(data[:-32]).digest() == data[-32:]
    settings = tuple(data[25:28])
    aes, check = derive(key, data[9:25], *settings)
    assert hmac.compare_digest(hmac.new(check, b"taskloom key check" + data[:28], hashlib.sha256).digest(), data[28:60])
    return data[8], settings, json.loads(AESGCM(aes).decrypt(data[60:72], data[72:-32], data[:72]).decode("utf-8"))


def checksum_fixed(data: bytes) -> bytes:
    """The file with its checksum made right again, as someone who changed it on purpose would."""
    return data[:-32] + hashlib.sha256(data[:-32]).digest()


def changed(data: bytes, at: int, byte: int | None = None) -> bytes:
    """The file with the byte at `at` changed (to `byte`, else its bits flipped)."""
    out = bytearray(data)
    out[at] = out[at] ^ 0xFF if byte is None else byte
    return bytes(out)


def sealed(root) -> os.PathLike:
    return root / "cards.sealed"


def plant(root, data: bytes, mode: int = 0o600):
    path = sealed(root)
    path.write_bytes(data)
    path.chmod(mode)
    return path


def refused(root, key: str, why: str) -> cardfile.CardFileError:
    with pytest.raises(cardfile.CardFileError) as e:
        cardfile.read(root, key)
    assert e.value.why == why, (e.value.why, e.value.message)
    return e.value


def damaged(path) -> str:
    return (f"{path} is damaged or was changed since Taskloom wrote it: it is not used (Start over, in Send to server… "
            "on the PC, replaces it)")


def leftovers(root) -> list[str]:
    return sorted(p.name for p in root.iterdir() if p.name.endswith(".tmp"))


# --- C1, C2: the key ---------------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-1")
@pytest.mark.invariant("SV-6")
@pytest.mark.invariant("SV-10")
def test_cards_written_with_a_key_open_with_that_key_exactly_from_a_file_only_its_owner_can_read(tmp_path):
    """C1: write, then read with the same key, gives the cards as written; the file is cards.sealed, mode 0600, in the
    format of the contract (format 1, scrypt 17/8/1, the key check, AES-GCM, the checksum: the test's own reading
    opens it); exists() says it is there."""
    assert cardfile.exists(tmp_path) is False

    cardfile.write(tmp_path, CARDS, KEY)

    assert cardfile.read(tmp_path, KEY) == CARDS
    assert cardfile.exists(tmp_path) is True
    assert sealed(tmp_path).stat().st_mode & 0o777 == 0o600
    assert opened(sealed(tmp_path).read_bytes(), KEY) == (1, (17, 8, 1), {"cards": CARDS})
    assert cardfile.unseal(sealed(tmp_path).read_bytes(), KEY) == CARDS


@pytest.mark.invariant("SV-1")
@pytest.mark.invariant("SV-6")
def test_sealed_bytes_open_only_with_their_key_and_each_seal_is_new(tmp_path):
    """C1, C2 for seal and unseal: what seal gives unseals with its key; sealing the same cards again gives other
    bytes (a new salt and nonce); another key is refused as wrong-key."""
    first, second = cardfile.seal(CARDS, KEY), cardfile.seal(CARDS, KEY)

    assert cardfile.unseal(first, KEY) == CARDS == cardfile.unseal(second, KEY)
    assert first[9:25] != second[9:25] and first[60:72] != second[60:72]
    with pytest.raises(cardfile.CardFileError) as e:
        cardfile.unseal(first, KEY + "!")
    assert (e.value.why, e.value.message) == ("wrong-key", "wrong key")


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("wrong", ["Correct horse 8", "correct horse 7", "Correct horse 7 ", ""],
                         ids=["another", "other case", "a space more", "empty"])
def test_a_wrong_key_is_refused_saying_wrong_key_and_the_file_is_left_as_it_was(tmp_path, wrong):
    """C2: read with another key: CardFileError wrong-key, "wrong key"; the file's bytes are as they were."""
    cardfile.write(tmp_path, CARDS, KEY)
    before = sealed(tmp_path).read_bytes()

    error = refused(tmp_path, wrong, "wrong-key")

    assert error.message == "wrong key"
    assert sealed(tmp_path).read_bytes() == before


@pytest.mark.invariant("SV-2")
@pytest.mark.invariant("SV-5")
@pytest.mark.parametrize("written, typed", [("NFC", "NFD"), ("NFD", "NFC")])
def test_a_key_of_non_english_letters_is_the_same_key_however_its_letters_are_composed(tmp_path, written, typed):
    """C5: a key written with composed letters (as Windows types them) and typed with decomposed ones (as some
    terminals give them), and the other way round: the same key."""
    key = "Grüße-Ключ-ñandú-Øre"
    assert unicodedata.normalize("NFD", key) != unicodedata.normalize("NFC", key)

    cardfile.write(tmp_path, CARDS, unicodedata.normalize(written, key))

    assert cardfile.read(tmp_path, unicodedata.normalize(typed, key)) == CARDS


@pytest.mark.invariant("SV-2")
def test_a_key_of_200_characters_works_and_one_character_less_is_wrong(tmp_path):
    """C6."""
    key = ("Lang-Schlüssel-𝄞-" * 20)[:200]
    assert len(key) == 200

    cardfile.write(tmp_path, CARDS, key)

    assert cardfile.read(tmp_path, key) == CARDS
    assert refused(tmp_path, key[:199], "wrong-key").message == "wrong key"


# --- D1-D6: the file ---------------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-1")
def test_with_no_file_there_are_no_cards_and_reading_makes_nothing(tmp_path):
    """D1: no cards.sealed: read gives None, exists() False, and the folder is left empty."""
    assert cardfile.read(tmp_path, KEY) is None
    assert cardfile.exists(tmp_path) is False
    assert list(tmp_path.iterdir()) == []


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("cut", [0, 1, 8, 9, 28, 60, 72, 100, -32, -1], ids=lambda n: f"cut to {n}")
def test_an_empty_or_cut_short_file_is_refused_as_damaged_naming_it(tmp_path, cut):
    """D2 (empty: cut to 0), D3 (cut short anywhere: in the magic, after it, inside the settings, after the nonce, in
    the sealed bytes, without its checksum, one byte short)."""
    whole = cardfile.seal(CARDS, KEY)
    path = plant(tmp_path, whole[:cut])

    error = refused(tmp_path, KEY, "damaged")

    assert error.message == damaged(path)
    assert path.read_bytes() == whole[:cut]


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("part", list(PARTS))
def test_one_byte_changed_in_any_part_is_refused_as_damaged_naming_the_file(tmp_path, part):
    """D4: one byte changed (its bits flipped) in the magic, the format number, the salt, each scrypt setting, the key
    check, the nonce, the sealed bytes or the checksum, as damage changes it: damaged, never wrong key, never cards."""
    path = plant(tmp_path, changed(cardfile.seal(CARDS, KEY), PARTS[part]))

    assert refused(tmp_path, KEY, "damaged").message == damaged(path)


ON_PURPOSE = {"magic": (0, None), "format 0": (8, 0),
              "log2 n 13": (25, 13), "log2 n 19": (25, 19), "log2 n 255": (25, 255),
              "r 0": (26, 0), "r 9": (26, 9), "p 0": (27, 0), "p 5": (27, 5),
              "nonce": (60, None), "sealed bytes": (72, None), "the seal's tag": (-33, None)}


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("at, byte", list(ON_PURPOSE.values()), ids=list(ON_PURPOSE))
def test_a_file_changed_on_purpose_with_its_checksum_made_right_is_refused_as_damaged(tmp_path, at, byte):
    """D4 for a deliberate change, the checksum computed again: another magic, a format 0, scrypt settings outside
    14..18, 1..8, 1..4 (refused before they are used: n = 2**255 is never computed), and a changed nonce or sealed byte
    (the key check still matches, the seal does not open): damaged, naming the file; never wrong key, never cards."""
    path = plant(tmp_path, checksum_fixed(changed(make(CARDS, KEY), at, byte)))

    assert refused(tmp_path, KEY, "damaged").message == damaged(path)


AS_A_WRONG_KEY = {"salt": (9, None), "log2 n 15": (25, 15), "r 7": (26, 7), "p 2": (27, 2), "key check": (28, None)}


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("at, byte", list(AS_A_WRONG_KEY.values()), ids=list(AS_A_WRONG_KEY))
def test_a_change_on_purpose_to_the_salt_a_setting_or_the_key_check_reads_as_a_wrong_key_and_gives_no_cards(
        tmp_path, at, byte):
    """SV-6's limit: the salt, an scrypt setting within its range or the key check changed on purpose, the checksum
    computed again. The right key then fails the key check, which nothing can tell apart from a wrong key: refused
    as wrong key, never cards, and the file is left as it is."""
    planted = checksum_fixed(changed(make(CARDS, KEY), at, byte))
    path = plant(tmp_path, planted)

    assert refused(tmp_path, KEY, "wrong-key").message == "wrong key"
    assert path.read_bytes() == planted


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("cut", [8, 87], ids=["the magic alone", "one byte shorter than the shortest file"])
@pytest.mark.parametrize("key", [KEY, "not the key"], ids=["the key", "a wrong key"])
def test_a_file_cut_short_with_its_checksum_made_right_is_refused_as_damaged_whatever_the_key(tmp_path, cut, key):
    """D3 for a file cut short on purpose, its checksum computed again over what is left: the magic alone (40 bytes),
    or a format-1 file one byte shorter than the shortest one (its head, the seal's tag and the checksum: 120 bytes):
    damaged, with the key and with a wrong one; never newer, never wrong key."""
    body = make(CARDS, KEY)[:-32][:cut]
    path = plant(tmp_path, body + hashlib.sha256(body).digest())

    assert refused(tmp_path, key, "damaged").message == damaged(path)


@pytest.mark.invariant("SV-6")
def test_the_shortest_file_answers_a_wrong_key_with_wrong_key(tmp_path):
    """D3's other side: a file of the shortest length (120 bytes: its sealed text empty) is not cut short: a wrong key
    is answered "wrong key"; with the key the seal opens, and an empty text is not cards: damaged."""
    data = make(None, KEY, text=b"")
    assert len(data) == 120
    path = plant(tmp_path, data)

    assert refused(tmp_path, "not the key", "wrong-key").message == "wrong key"
    assert refused(tmp_path, KEY, "damaged").message == damaged(path)


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("text", [
    b"\xff\xfe not UTF-8", b"not JSON", b"[1, 2]", b'{"other": {}}', b'{"cards": [1]}',
    b'{"cards": {"UAT": "a card that is text"}}',
    b'{"cards": {"UAT": {"uses": null, "rows": {}, "values": {}}, "uat": {"uses": null, "rows": {}, "values": {}}}}',
    b'{"cards": {"UAT": {"uses": null, "rows": {}, "values": {}, "note": "x"}}}',
    b'{"cards": {"UAT": {"uses": null, "rows": [], "values": {}}}}',
    b'{"cards": {"UAT": {"uses": null, "rows": {"token": null, "TOKEN": null}, "values": {}}}}',
    b'{"cards": {"UAT": {"uses": null, "rows": {"token": 5}, "values": {}}}}',
], ids=["not UTF-8", "not JSON", "a list", "no cards", "cards a list", "a card that is text",
        "a card twice in other case", "a card with a field more", "rows a list", "a key twice in other case",
        "a pointer that is a number"])
def test_a_sealed_text_that_is_not_cards_is_refused_as_damaged(tmp_path, text):
    """The seal opens with the key, but what it holds is not of the shape {"cards": {CARD: {...}}} (as the PC would
    send it: no name twice in any case, uses, rows and values only, rows a mapping, a pointer CARD.key): damaged."""
    path = plant(tmp_path, make(None, KEY, text=text))

    assert refused(tmp_path, KEY, "damaged").message == damaged(path)


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("settings", [(14, 8, 1), (15, 2, 4), (18, 2, 1), (14, 1, 1)],
                         ids=["log2 n 14", "log2 n 15, r 2, p 4", "log2 n 18", "r 1"])
def test_a_file_with_other_scrypt_settings_in_range_opens(tmp_path, settings):
    """Settings inside 14..18, 1..8, 1..4, the ends included, are read as the file says (a later Taskloom may choose
    them). (Not r 1 with log2 n 16 or more: scrypt itself refuses those, n must be below 2 ** (16 r); log2 n 18 with
    r 2 needs 64 MiB.)"""
    plant(tmp_path, make(CARDS, KEY, settings=settings))

    assert cardfile.read(tmp_path, KEY) == CARDS
    assert refused(tmp_path, "not the key", "wrong-key").message == "wrong key"


@pytest.mark.invariant("SV-6")
@pytest.mark.parametrize("fmt", [2, 255])
@pytest.mark.parametrize("body", ["of format 1's layout", "of another layout", "of the format byte alone"])
def test_a_file_from_a_newer_taskloom_is_refused_saying_so_with_this_version(tmp_path, fmt, body):
    """D5: a format above 1 with its checksum right, whether the rest is laid out as format 1, otherwise, or not there
    at all (the magic, the format byte and the checksum: the shortest file a later format can have): newer, naming
    the file and this Taskloom's version; never damaged."""
    data = (make(CARDS, KEY, fmt=fmt) if body == "of format 1's layout"
            else checksum_fixed(MAGIC + bytes([fmt]) + os.urandom(150) + bytes(32)) if body == "of another layout"
            else checksum_fixed(MAGIC + bytes([fmt]) + bytes(32)))
    path = plant(tmp_path, data)

    error = refused(tmp_path, KEY, "newer")

    assert error.message == (f"{path} was made by a newer Taskloom: this one ({__version__}) cannot read it; update "
                             "Taskloom here")


@pytest.mark.invariant("SV-10")
@pytest.mark.parametrize("mode", [0o640, 0o644, 0o604, 0o620], ids=oct)
def test_a_file_others_can_read_is_refused_saying_why_and_opens_once_only_its_owner_can(tmp_path, mode):
    """D6: group or others may read (or write) it: not-private, with the message, before the key is even looked at
    (a wrong key gets the same answer); after chmod 600 it opens."""
    cardfile.write(tmp_path, CARDS, KEY)
    path = sealed(tmp_path)
    path.chmod(mode)

    error = refused(tmp_path, KEY, "not-private")
    assert refused(tmp_path, "not the key", "not-private").message == error.message

    assert error.message == f"{path} can be read by others: it is not used until only you can read it (chmod 600 {path})"
    path.chmod(0o600)
    assert cardfile.read(tmp_path, KEY) == CARDS


# --- D7, SV-8: a write is all or nothing --------------------------------------------------------------------------

@pytest.mark.invariant("SV-8")
def test_temporary_files_left_by_a_killed_write_are_ignored_and_the_next_write_removes_them(tmp_path):
    """D7: a write killed half way leaves a .cards.sealed.<random>.tmp (here one half-written and one whole, holding
    other cards): read still opens the old file and gives the old cards; the next write removes them all and leaves
    no temporary file of its own."""
    cardfile.write(tmp_path, CARDS, KEY)
    whole = cardfile.seal(OTHER_CARDS, KEY)
    for name, data in ((".cards.sealed.k3j9x2qa.tmp", whole[:50]), (".cards.sealed.0f3e9a7b11c2.tmp", whole)):
        (tmp_path / name).write_bytes(data)
        (tmp_path / name).chmod(0o600)

    assert cardfile.read(tmp_path, KEY) == CARDS

    cardfile.write(tmp_path, OTHER_CARDS, KEY)

    assert cardfile.read(tmp_path, KEY) == OTHER_CARDS
    assert leftovers(tmp_path) == []


@pytest.mark.invariant("SV-8")
def test_a_write_replaces_the_file_whole_so_a_reader_that_opened_it_before_reads_the_whole_old_file(tmp_path):
    """SV-8, B5: the file is never written in place: a reader that opened it before a write still reads every byte of
    the old file, which still opens; the new file holds only the new cards."""
    cardfile.write(tmp_path, CARDS, KEY)
    before = sealed(tmp_path).read_bytes()

    with open(sealed(tmp_path), "rb") as reader:
        cardfile.write(tmp_path, OTHER_CARDS, KEY)
        old = reader.read()

    assert old == before
    assert cardfile.unseal(old, KEY) == CARDS
    assert cardfile.read(tmp_path, KEY) == OTHER_CARDS
    assert sealed(tmp_path).stat().st_mode & 0o777 == 0o600
    assert leftovers(tmp_path) == []


# --- D8: nothing readable ----------------------------------------------------------------------------------------

@pytest.mark.invariant("SV-1")
def test_the_file_holds_no_card_name_key_name_value_or_key_in_readable_form(tmp_path):
    """D8: grep every file the write leaves in the folder for each card name, key name, value and the key, in UTF-8
    and UTF-16, as written and in lower case."""
    key = "Pangolin-Schlüssel-88"
    cards = {"ZEBRACARD": {"uses": None, "rows": {"quokkakey": None, "Ibis-Row": None},
                           "values": {"quokkakey": "narwhal-value-77", "Ibis-Row": "Axolotl-Wert-ä-99"}},
             "OKAPICARD": {"uses": "ZEBRACARD", "rows": {"tapirkey": "ZEBRACARD.quokkakey"}, "values": {}}}

    cardfile.write(tmp_path, cards, key)

    words = ["ZEBRACARD", "OKAPICARD", "quokkakey", "Ibis-Row", "tapirkey", "narwhal-value-77", "Axolotl-Wert-ä-99", key]
    found = [(p.name, w, encoding)
             for p in tmp_path.rglob("*") if p.is_file()
             for w in words for form in {w, w.lower()} for encoding in ("utf-8", "utf-16-le")
             if form.encode(encoding) in p.read_bytes()]
    assert found == []
    assert cardfile.read(tmp_path, key) == cards


# --- G2: merging what is sent into what is there -----------------------------------------------------------------

@pytest.mark.invariant("SV-7")
def test_merge_replaces_sent_cards_whole_adds_new_ones_and_leaves_the_others_alone(tmp_path):
    """G2: the server has UAT (two rows), PROD and DEFAULT; the PC sends uat (one row, written in other case) and OPS.
    uat replaces UAT whole, in the spelling sent (no row of the old UAT is kept); OPS is added; PROD and DEFAULT are
    left alone, as they were."""
    sent = {"uat": {"uses": None, "rows": {"token": None}, "values": {"token": "new-token-5"}}, **OTHER_CARDS}

    new, added, replaced, left_alone = cardfile.merge(CARDS, sent)

    assert new == {"uat": sent["uat"], "OPS": OTHER_CARDS["OPS"], "PROD": CARDS["PROD"], "DEFAULT": CARDS["DEFAULT"]}
    assert sorted(added) == ["OPS"]
    assert sorted(n.casefold() for n in replaced) == ["uat"]
    assert sorted(left_alone) == ["DEFAULT", "PROD"]
