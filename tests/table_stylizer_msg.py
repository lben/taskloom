"""Made-up Outlook .msg files for the Table Stylizer's import tests (TS-12): a small writer of compound files
(MS-CFB, version 3, every stream in the mini stream) and of the RTF in which Outlook keeps an HTML body (MS-OXRTFEX).

- write_msg(path, html=..., rtf=...): a message whose HTML body is its PR_HTML stream (`html`, bytes), or whose body
  is compressed RTF (`rtf`, compressed here with compressed_rtf.compress), as Outlook saves them.
- html_in_rtf(html, codepage): `html` as Outlook keeps it in RTF: each tag, and the CSS of a <style>, in a
  {\\*\\htmltagN ...} group, the text between tags as RTF text, letters outside ASCII as \\'xx in `codepage` when it has
  them and as \\uN (with a ? for readers that do not know \\u) when it does not. `hidden` adds, after each <style>'s
  CSS, RTF that only an RTF reader shows (in \\htmlrtf ... \\htmlrtf0, and in a group that \\htmlrtf hides to its end).
- plain_rtf(text): an RTF body with no HTML in it.

The writer is the tests' own; olefile (what Taskloom reads .msg files with) reads what it writes."""

from __future__ import annotations

import re
import struct
from pathlib import Path

import compressed_rtf

SECTOR, MINI, CUTOFF = 512, 64, 4096
FREE, END, FAT_SECTOR, NONE = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF
STORAGE, STREAM, ROOT = 1, 2, 5


def _chunks(data: bytes, size: int) -> list[bytes]:
    return [data[i:i + size].ljust(size, b"\0") for i in range(0, len(data), size)]


def _order(name: str):
    """MS-CFB's order of names in a storage: shorter first, then by their upper-case letters."""
    return len(name), name.upper()


def compound_file(streams: dict[str, bytes], storages: dict[str, dict[str, bytes]] | None = None) -> bytes:
    """A compound file holding `streams` in its root and each storage of `storages` with its own streams. Every
    stream is under 4096 bytes, so all of them are in the mini stream."""
    entries = [{"name": "Root Entry", "kind": ROOT, "children": []}]

    def add(parent: int, name: str, kind: int, data: bytes = b"") -> int:
        assert len(name) < 32 and len(data) < CUTOFF, (name, len(data))
        entries.append({"name": name, "kind": kind, "data": data, "children": []})
        entries[parent]["children"].append(len(entries) - 1)
        return len(entries) - 1

    for name, data in streams.items():
        add(0, name, STREAM, data)
    for name, inside in (storages or {}).items():
        folder = add(0, name, STORAGE)
        for child, data in inside.items():
            add(folder, child, STREAM, data)

    # the mini stream: each stream from a whole number of 64-byte mini sectors, chained in the mini FAT
    mini_stream, mini_fat = b"", []
    for entry in entries[1:]:
        data = entry.get("data", b"")
        entry["start"], entry["size"] = END, len(data)
        if entry["kind"] == STREAM and data:
            first, count = len(mini_fat), len(_chunks(data, MINI))
            entry["start"] = first
            mini_fat += [first + i + 1 for i in range(count - 1)] + [END]
            mini_stream += b"".join(_chunks(data, MINI))
    entries[0]["size"] = len(mini_stream)

    # each storage's children as a tree of siblings (in order: each one's right sibling is the next)
    for entry in entries:
        entry.update(left=NONE, right=NONE, child=NONE)
    for entry in entries:
        children = sorted(entry["children"], key=lambda i: _order(entries[i]["name"]))
        if children:
            entry["child"] = children[0]
            for a, b in zip(children, children[1:]):
                entries[a]["right"] = b

    directory_sectors = -(-len(entries) * 128 // SECTOR)
    mini_fat_sectors = -(-len(mini_fat) * 4 // SECTOR) if mini_fat else 0
    stream_sectors = -(-len(mini_stream) // SECTOR)
    fat_sectors = 1
    while fat_sectors * SECTOR // 4 < fat_sectors + directory_sectors + mini_fat_sectors + stream_sectors:
        fat_sectors += 1
    assert fat_sectors <= 109, "too big for a header's FAT list"
    first_directory = fat_sectors
    first_mini_fat = first_directory + directory_sectors
    first_stream = first_mini_fat + mini_fat_sectors
    entries[0]["start"] = first_stream if mini_stream else END

    fat = [FAT_SECTOR] * fat_sectors
    for first, count in ((first_directory, directory_sectors), (first_mini_fat, mini_fat_sectors),
                         (first_stream, stream_sectors)):
        fat += [first + i + 1 for i in range(count - 1)] + [END] if count else []
    fat += [FREE] * (fat_sectors * SECTOR // 4 - len(fat))

    def directory_entry(entry) -> bytes:
        name = entry["name"].encode("utf-16-le") + b"\0\0"
        return struct.pack("<64sHBB3I16sI8s8sIQ", name, len(name), entry["kind"], 1, entry["left"], entry["right"],
                           entry["child"], b"\0" * 16, 0, b"\0" * 8, b"\0" * 8,
                           entry["start"] if entry["kind"] != STORAGE else 0, entry["size"])

    unused = struct.pack("<64sHBB3I16sI8s8sIQ", b"", 0, 0, 0, NONE, NONE, NONE, b"\0" * 16, 0, b"\0" * 8, b"\0" * 8,
                         0, 0)
    directory = b"".join(directory_entry(e) for e in entries)
    directory += unused * (directory_sectors * SECTOR // 128 - len(entries))
    mini_fat_data = struct.pack(f"<{len(mini_fat)}I", *mini_fat) if mini_fat else b""
    mini_fat_data += struct.pack("<I", FREE) * (mini_fat_sectors * SECTOR // 4 - len(mini_fat))

    header = struct.pack("<8s16sHHHHH6sIIIIIIIII", bytes.fromhex("D0CF11E0A1B11AE1"), b"\0" * 16, 0x3E, 3, 0xFFFE,
                         9, 6, b"\0" * 6, 0, fat_sectors, first_directory, 0, CUTOFF,
                         first_mini_fat if mini_fat_sectors else END, mini_fat_sectors, END, 0)
    header += struct.pack("<109I", *range(fat_sectors), *[FREE] * (109 - fat_sectors))
    assert len(header) == SECTOR
    body = struct.pack(f"<{len(fat)}I", *fat) + directory + mini_fat_data + b"".join(_chunks(mini_stream, SECTOR))
    return header + body


# --- the message ------------------------------------------------------------------------------------------------------

PT_LONG, PT_UNICODE, PT_BINARY = 0x0003, 0x001F, 0x0102
SUBJECT, MESSAGE_CLASS, BODY, RTF_COMPRESSED, HTML, NATIVE_BODY = 0x0037, 0x001A, 0x1000, 0x1009, 0x1013, 0x1016


def write_msg(path: Path, html: bytes | None = None, rtf: bytes | None = None, text: str = "Weekly numbers",
              subject: str = "Weekly numbers") -> Path:
    """A made-up Outlook message at `path`: its subject and plain-text body, and its HTML body as `html` (the PR_HTML
    stream) or its body as the RTF `rtf` (compressed, the PR_RTF_COMPRESSED stream)."""
    values = {(SUBJECT, PT_UNICODE): subject.encode("utf-16-le"), (MESSAGE_CLASS, PT_UNICODE): "IPM.Note".encode(
        "utf-16-le"), (BODY, PT_UNICODE): text.encode("utf-16-le")}
    if html is not None:
        values[HTML, PT_BINARY] = html
    if rtf is not None:
        values[RTF_COMPRESSED, PT_BINARY] = compressed_rtf.compress(rtf)
    native = 3 if html is not None else 2  # PR_NATIVE_BODY_INFO: 3 HTML, 2 RTF
    properties = struct.pack("<8sIIII8s", b"", 0, 0, 0, 0, b"")  # (no recipients, no attachments)
    properties += struct.pack("<IIi4s", NATIVE_BODY << 16 | PT_LONG, 2, native, b"")
    streams = {"__properties_version1.0": None}
    for (tag, kind), data in values.items():
        size = len(data) + 2 if kind == PT_UNICODE else len(data)
        properties += struct.pack("<IIII", tag << 16 | kind, 6, size, 0)
        streams[f"__substg1.0_{tag:04X}{kind:04X}"] = data
    streams["__properties_version1.0"] = properties
    storages = {"__nameid_version1.0": {"__substg1.0_00020102": b"", "__substg1.0_00030102": b"",
                                        "__substg1.0_00040102": b""}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(compound_file(streams, storages))
    return path


# --- RTF --------------------------------------------------------------------------------------------------------------

def _rtf_text(text: str, codepage: int) -> str:
    """`text` as RTF text: \\ { } escaped, a line end as \\par, letters outside ASCII as \\'xx in the code page or \\uN."""
    out = []
    for ch in text:
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\par\n")
        elif ord(ch) < 128:
            out.append(ch)
        else:
            try:
                byte = ch.encode(f"cp{codepage}")
            except UnicodeEncodeError:
                byte = b""
            if len(byte) == 1:
                out.append(f"\\'{byte[0]:02x}")
            else:
                n = ord(ch)
                out.append(f"\\u{n if n < 32768 else n - 65536}?")
    return "".join(out)


HIDDEN_CSS = "th { background-color: #ff0000 } td { color: #ff0000 }"


def html_in_rtf(html: str, codepage: int = 1252, hidden: bool = True) -> bytes:
    """`html` kept in RTF as Outlook keeps an HTML body (MS-OXRTFEX). With `hidden`, RTF only an RTF reader shows
    follows each <style>'s CSS: HIDDEN_CSS after \\htmlrtf (up to \\htmlrtf0), and again in a group that \\htmlrtf
    hides to the group's end. Read as the HTML it holds, the hidden RTF is not there."""
    out = [f"{{\\rtf1\\ansi\\ansicpg{codepage}\\fromhtml1 \\deff0{{\\fonttbl{{\\f0\\fswiss Arial;}}"
           "{\\f1\\fmodern Courier New;}}{\\colortbl\\red0\\green0\\blue0;\\red0\\green0\\blue255;}\n"
           "\\uc1\\pard\\plain\\deftab360 \\f0\\fs24 \n"]
    in_style = False
    for part in re.split(r"(<[^>]*>)", html):
        if not part:
            continue
        if part.startswith("<"):
            name = re.match(r"</?\s*([a-zA-Z0-9]*)", part).group(1).lower()
            closing = part.startswith("</")
            if closing and name == "style" and hidden:
                out.append(f"\\htmlrtf {_rtf_text(HIDDEN_CSS, codepage)}\\htmlrtf0 ")
                out.append(f"{{\\htmlrtf \\b {_rtf_text(HIDDEN_CSS, codepage)}}}")
            if closing and name in ("td", "th"):
                out.append("\\htmlrtf }\\htmlrtf0 ")  # (ends the cell's RTF group)
            out.append(f"{{\\*\\htmltag{64 if name in ('td', 'th', 'tr') else 241} {_rtf_text(part, codepage)}}}")
            if name in ("td", "th"):  # an RTF reader's cell, bold; the HTML has its own look
                out.append("\\htmlrtf \\cell\\htmlrtf0 " if closing else "\\htmlrtf {\\b\\htmlrtf0 ")
            elif name == "tr" and closing:
                out.append("\\htmlrtf \\row\\htmlrtf0 ")
            in_style = name == "style" and not closing
            out.append("\n")
        elif in_style:
            out.append(f"{{\\*\\htmltag241 {_rtf_text(part, codepage)}}}\n")
        else:
            out.append(_rtf_text(part, codepage))
    out.append("}")
    return "".join(out).encode("ascii")


def plain_rtf(text: str) -> bytes:
    """An RTF body as Outlook keeps a message written in RTF: no HTML in it."""
    return ("{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fswiss Arial;}}\\f0\\fs20 "
            + _rtf_text(text, 1252) + "\\par}").encode("ascii")
