"""The flow being edited: the YAML data, saving, and undo/redo."""

from __future__ import annotations

import copy
import itertools
import re
import reprlib
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from pathlib import Path

import yaml
from PySide6.QtCore import QObject, Signal

from ..block import IDENTIFIER, RESERVED_INPUTS, fields
from ..blocks.logic import PythonCode
from ..engine import lines as start_lines
from ..flow import (_EDGE, ONE_AFTER_ANOTHER, FlowError, flow_file_data, flow_from_data, keep_source_names, lines_run,
                    new_id, per_line, result_ids, splitter_lines)
from ..registry import LOCAL, for_flow

UNDO_LIMIT = 200


@dataclass(frozen=True)
class ById:
    """A block by the id its results are kept by, in place of its name: one a run speaks of that is not in the flow
    now. What is kept of it (ByBlock) shows again if Undo brings the block back."""
    kept_by: str


class ByBlock(MutableMapping):
    """What is kept of each block (e.g. its result), found by the name it has now (or ById): a renamed block keeps it,
    and a new block that takes another's name has none of it."""

    def __init__(self, doc: "FlowDocument", kept: dict | None = None):
        self.doc = doc
        self._kept = {doc.kept_by(block): value for block, value in (kept or {}).items()}

    def __getitem__(self, block):
        return self._kept[self.doc.kept_by(block)]

    def __setitem__(self, block, value):
        self._kept[self.doc.kept_by(block)] = value

    def __delitem__(self, block):
        del self._kept[self.doc.kept_by(block)]

    def __iter__(self):
        now = {kept_by: block for block, kept_by in self.doc.result_ids().items()}
        return iter([now.get(kept_by) or ById(kept_by) for kept_by in self._kept])

    def __len__(self):
        return len(self._kept)


# --- which row of a list is which, for as long as Taskloom runs (field_undo: a row has its own steps) ----------------

_new_rows = itertools.count(-1, -1)  # the number of a row added; those that the file had are numbered 0, 1, 2…
_files: dict[Path, tuple[dict, dict]] = {}  # each flow file's lists and their rows' numbers, as last read or saved here


def _named(row) -> str | None:
    """What a row is called: a parameter, a name and its value; None for one without a name (a rule)."""
    return row[0] if isinstance(row, tuple) else row.get("key") if isinstance(row, dict) else None


def _as_key(value):
    """What stands for `value` as the key of a dict, which a list, a map or a set cannot be: equal for equal ones."""
    if isinstance(value, dict):
        return dict, frozenset((key, _as_key(held)) for key, held in value.items())
    if isinstance(value, set):
        return frozenset(value)
    return tuple(map(_as_key, value)) if isinstance(value, list | tuple) else value


def _numbered(numbers: list[int], old: list, new: list) -> list[int]:
    """The numbers of the rows `new`, which were `old` with `numbers`: a row that is there still keeps its own (moved,
    renamed or changed too), an added one gets a new one. Of rows alike, the first goes for the first."""
    most = min(len(old), len(new))
    before = next((i for i in range(most) if old[i] != new[i]), most)
    after = next((i for i in range(most - before) if old[-1 - i] != new[-1 - i]), most - before)
    left = dict(list(zip(numbers, old))[before:len(old) - after])
    rows = new[before:len(new) - after]
    found, as_many = [None] * len(rows), len(left) == len(rows)
    # By what a row is found again: all of it, its name, that it is one of as many (None: not by that).
    for by in (lambda row: (_as_key(row),), lambda row: _as_key(_named(row)), lambda row: as_many or None):
        alike = {}  # the numbers left, the last first (looked up: a comparison of each row with each takes seconds)
        for n, was in reversed(left.items()):
            alike.setdefault(by(was), []).append(n)
        for i, row in enumerate(rows):
            if found[i] is None and (key := by(row)) is not None and alike.get(key):
                found[i] = alike[key].pop()
                del left[found[i]]
    return [*numbers[:before], *(next(_new_rows) if n is None else n for n in found), *numbers[len(old) - after:]]


# --- what is on the canvas beside the blocks: the flow file's `notes`, each a text or a shape (an arrow or a Box) -----

NOTE_SIZES = (6.0, 300.0)  # points: the smallest and largest text
THICKNESS = (1, 20)  # px, of an arrow's line and a Box's frame
FAR = 100_000  # px: no text or shape is further out, nor larger (painting a canvas without an end never ends)


@dataclass(frozen=True)
class NoteKey:
    """A key of a text or a shape in the flow file: what is drawn without it, which values are right, that in words, and
    one of them as it is written."""
    default: object
    right: Callable[[object], bool]
    what: str
    example: str


def _is_number(value, least: float, most: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and least <= value <= most


def _pixels(default: int | None, least: int, example: int) -> NoteKey:
    return NoteKey(default, lambda v: _is_number(v, least, FAR), f"a number of pixels from {least:,} to {FAR:,}",
                   str(example))


_PLACE = {"x": _pixels(0, -FAR, 120), "y": _pixels(0, -FAR, 200)}
_LOOK = {
    "color": NoteKey(None, lambda v: isinstance(v, str) and re.fullmatch("#[0-9a-fA-F]{6}", v) is not None,
                     "a colour: # and six digits or letters a to f, in quotes (without them, # starts a comment)",
                     "'#ff8c00'"),
    "thickness": NoteKey(2, lambda v: isinstance(v, int) and _is_number(v, *THICKNESS),
                         "a whole number of pixels from {} to {}".format(*THICKNESS), "3"),
    "dashed": NoteKey(False, lambda v: v in (True, False), "true or false", "true"),
}
# The keys of each kind that are read this way. An arrow goes from x, y to width px right and height px down of there,
# where its head is (negative: left, up).
NOTE_KEYS = {
    "text": {**_PLACE, "width": _pixels(None, 1, 240),
             "size": NoteKey(None, lambda v: _is_number(v, *NOTE_SIZES),
                             "a number of points from {:.0f} to {:.0f}".format(*NOTE_SIZES), "16")},
    "arrow": {**_PLACE, "width": _pixels(160, -FAR, 200), "height": _pixels(0, -FAR, 120),
              "heads": NoteKey("one", lambda v: v in ("one", "both", "none"), "one, both or none", "both"), **_LOOK},
    "box": {**_PLACE, "width": _pixels(240, 0, 240), "height": _pixels(160, 0, 160), **_LOOK},
}


def read_note(note: dict) -> tuple[dict, list[str]]:
    """A text or a shape as it is drawn: its values, and its `kind` (a key of NOTE_KEYS), a wrong value taken as not
    there. And what is wrong in the flow file: a line for each such value, with how to write it."""
    kind, wrong = "text", []
    if "shape" in note:
        kind = note["shape"]
        if kind not in ("arrow", "box"):
            wrong.append(f"{_written('shape', kind)}. It must be arrow or box; until then a Box is drawn. "
                         "Write it like shape: box")
            kind = "box"
    values = {**note, "kind": kind}
    for key, about in NOTE_KEYS[kind].items():
        if key in note and not about.right(note[key]):
            wrong.append(f"{_written(key, note[key])}. It must be {about.what}; until then this line is not used. "
                         f"Write it like {key}: {about.example}")
        if key not in note or not about.right(note[key]):
            values[key] = about.default
    return values, wrong


def _written(key: str, value) -> str:
    """What the flow file has there; a long value shortened."""
    return f"In the flow file, {key} " + ("has nothing after it" if value is None else f"is {reprlib.repr(value)}")


DEFAULT_NAME = "untitled"  # a new flow's, until it is saved as a file


def new_flow_data(name: str = DEFAULT_NAME) -> dict:
    return {"taskloom": 1, "name": name, "params": {}, "blocks": {}, "edges": []}


def flow_text(data: dict) -> str:
    """The text of the flow file holding `data`, as File → Save writes it."""
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def same_code(definition, other) -> bool:
    """Whether two Local block definitions run the same code: their Python Code settings (inputs, outputs,
    use_environment and code) as their copies run them, one left out taking its default; not their title or help. One
    that cannot run (a problem in it) has no code."""
    try:
        return PythonCode.local_block("x", definition).python_code == PythonCode.local_block("x", other).python_code
    except ValueError:
        return False


def parse_edge(text: str) -> tuple[str, str, str, str] | None:
    match = _EDGE.match(text)
    return match.groups() if match else None


def edge_text(src, src_port, dst, dst_port) -> str:
    return f"{src}.{src_port} -> {dst}.{dst_port}"


def _port_changes(old: list, new: list) -> tuple[dict, set]:
    """How a list of port names changed: {old name: new name} of those renamed (another name in the same place), and
    the names removed."""
    renamed = ({o: n for o, n in zip(old, new) if o != n and o not in new and n not in old}
               if len(old) == len(new) else {})
    return renamed, set(old) - set(new) - set(renamed)


class FlowDocument(QObject):
    """Every change goes through a method here so it can be undone and saved."""

    changed = Signal()

    def __init__(self, data: dict | None = None, path: Path | None = None):
        super().__init__()
        self.data = data if data is not None else new_flow_data()
        self._fill_in_lists()
        self.path = path
        self.text = ""  # what its file says, as last loaded or saved: for the lines its problems are on
        self.dirty = False
        self.renamed: dict[str, str] = {}  # old block name -> new, until the canvas has followed it
        # The blocks folder's block types (registry.discover), once a tab shows the flow: then `registry` holds them and
        # the flow's own Local blocks, and connecting, removing, renaming and pasting also keep the names a block gives
        # what is connected into it (fields.SourceNames) in step, in the same step.
        self.block_types = None
        self._registry = None  # (the local_blocks and block types it was made from, and the registry: see registry)
        self._place_unpositioned()
        self._undo: list[dict] = []
        self._redo: list[dict] = []
        self._rows: dict[tuple, list[int]] = {}  # by list (_lists): its rows' numbers, if other than 0, 1, 2…
        self._undo_rows, self._redo_rows = [], []  # those at each step of _undo and _redo

    def _fill_in_lists(self):
        """`params:`, `blocks:`, `edges:` or a block's `config:` with nothing after it (YAML reads None): none, as the
        runner reads it. Anything else written under `params:` stays, for the Parameters panel to say what is wrong
        with it."""
        if self.data.get("params") in (None, []):
            self.data["params"] = {}
        for key, empty in (("blocks", {}), ("edges", [])):
            self.data[key] = self.data.get(key) or empty
        for spec in self.blocks.values():
            if "config" in spec:
                spec["config"] = spec["config"] or {}
        # Of blocks with one id in the file (written by hand), all but the first get their own (see result_ids): saved
        # with the next change.
        for block, kept_by in result_ids(self.blocks).items():
            if self.kept_by(block) != kept_by:
                self.blocks[block]["id"] = kept_by

    def _place_unpositioned(self):
        """Give blocks without a saved position one, in columns by how far along the flow they are."""
        missing = [b for b, spec in self.blocks.items() if not (spec.get("ui") or {}).keys() >= {"x", "y"}]
        if not missing:
            return
        depth = {b: 0 for b in self.blocks}
        for _ in range(len(self.blocks)):
            for src, _, dst, _ in self.edges():
                if src in depth and dst in depth and depth[dst] <= depth[src]:
                    depth[dst] = depth[src] + 1
        rows: dict[int, int] = {}
        for block_id in missing:
            d = depth[block_id]
            row = rows[d] = rows.get(d, -1) + 1
            self.blocks[block_id]["ui"] = {"x": d * 250, "y": row * 150}

    @classmethod
    def load(cls, path: Path) -> "FlowDocument":
        raw = Path(path).read_bytes()
        data = flow_file_data(raw) or {}
        if not isinstance(data, dict):
            raise ValueError(f"{path}: not a flow file")
        doc = cls(data, Path(path))
        doc.text = raw.decode("utf-8")
        (was, doc._rows), lists = _files.get(doc.path, ({}, {})), doc._lists()
        doc._follow({of: rows for of, rows in was.items() if of in lists})  # (else its type's own, not known yet)
        _files[doc.path] = copy.deepcopy(was | lists), doc._rows
        return doc

    def save(self, path: Path | None = None):
        path = Path(path or self.path)
        data = self.data
        if path != self.path and data.get("name") == DEFAULT_NAME:  # saved as a file (first time, Save as): its name
            data = {**data, "name": path.stem}
        text = flow_text(data)
        path.write_text(text, encoding="utf-8", newline="\n")
        # Only once written: a file that cannot be written leaves the flow as it was.
        self.data, self.path, self.text = data, path, text
        _files[path] = copy.deepcopy(self._lists()), self._rows
        self.dirty = False
        self.changed.emit()

    def save_copy(self, path: Path) -> tuple["FlowDocument", list[str]]:
        """Save as: the flow as it is now, saved as the file `path`; this document stays as it is. The copy does not run
        by itself: Active is unticked in its Schedule blocks, and a `triggers:` list (written by hand, it has no Active)
        is left out. Returns the copy's document and, in words, which of the two it took."""
        copied, off = FlowDocument(copy.deepcopy(self.data)), []
        schedules = [spec for spec in copied.blocks.values() if spec.get("type") == "trigger.schedule"]
        for spec in schedules:
            config = spec.get("config") or {}
            if isinstance(config, dict):  # (another value, written by hand, schedules nothing)
                spec["config"] = {**config, "active": False}
        if schedules:
            off.append("Active is unticked in its Schedule blocks")
        if copied.data.pop("triggers", None):
            off.append("the triggers: list is left out")
        copied.save(path)
        return copied, off

    @property
    def registry(self):
        """The block types of the flow as it is now (None until a tab shows it): the blocks folder's and the flow's own
        Local blocks (registry.for_flow), made again after any change to either (an edit, undo, a version restored)."""
        if self.block_types is None:
            return None
        local, known = self.data.get("local_blocks"), self.block_types.blocks
        if self._registry is None or self._registry[:2] != (local, known):
            self._registry = copy.deepcopy(local), dict(known), for_flow(self.block_types, local)
        return self._registry[2]

    @property
    def params(self) -> dict:
        """The flow's parameters, by name (none, when what its file holds under `params:` is no names)."""
        return self.data["params"] if isinstance(self.data["params"], dict) else {}

    @property
    def title(self) -> str:
        return self.path.name if self.path else f"{self.data.get('name') or 'untitled'} (unsaved)"

    # --- undo ------------------------------------------------------------------

    def _change(self):
        """Call before every modification."""
        self._undo.append(copy.deepcopy(self.data))
        self._undo_rows.append(self._rows)
        del self._undo[:-UNDO_LIMIT], self._undo_rows[:-UNDO_LIMIT]
        self._redo.clear()
        self._redo_rows.clear()
        self._was = self._lists()

    def _done(self):
        self._follow(self._was)
        self._tell()

    def _tell(self):
        self.dirty = True
        self.changed.emit()

    def _keep_names(self, moved: dict | None = None, within: set | None = None):
        """Also called before an edit that changes edges, block or output names or parameters: an output with no name
        stored (a file written by hand) then keeps the one it had, as a default depends on all of them."""
        if self.registry is not None:
            keep_source_names(self.data, self.registry, moved, within)

    def undo(self):
        if self._undo:
            self._redo.append(self.data)
            self._redo_rows.append(self._rows)
            self.data, self._rows = self._undo.pop(), self._undo_rows.pop()
            self._tell()

    def redo(self):
        if self._redo:
            self._undo.append(self.data)
            self._undo_rows.append(self._rows)
            self.data, self._rows = self._redo.pop(), self._redo_rows.pop()
            self._tell()

    def _lists(self) -> dict[tuple, list]:
        """The rows of the flow's lists that have fields to type in: by what it is of (the id a block's results are kept
        by; None: the flow) and its name."""
        lists, registry = {(None, "params"): list(self.params.items()), (None, "edges"): self.edges()}, self.registry
        for block, kept_by in self.result_ids().items():
            cls = registry and registry.get(str(self.blocks[block].get("type")))
            settings = {**({key: f.default for key, f in cls.config.items()} if cls else {}), **self.settings(block)}
            lists |= {(kept_by, key): list(rows) for key, rows in settings.items() if isinstance(rows, list)}
        return lists

    def _follow(self, was: dict):
        """The lists were `was`: their rows keep their numbers, those added get new ones."""
        now = self._lists()
        self._rows = {**self._rows, **{of: _numbered(self._numbers(of, len(was.get(of, []))), was.get(of, []),
                                                     now.get(of, []))
                                       for of in was | now if was.get(of, []) != now.get(of, [])}}

    def _numbers(self, of: tuple, rows: int) -> list[int]:
        known = self._rows.get(of, [])
        return known if len(known) == rows else list(range(rows))

    def numbers(self, block: str | None, key: str, rows: int) -> list[int]:
        """The numbers of the `rows` rows of the block's setting `key` (None: of the flow's params or edges)."""
        return self._numbers((self.kept_by(block), key), rows)

    def input_number(self, block: str, hole: str) -> int | str:
        """The number of an input that the block's settings name; an input that is always there: its name."""
        cls, lists = self.registry.get(self.blocks[block].get("type")), self._lists()
        for key, f in cls.config.items() if cls else ():
            names = lists.get((self.kept_by(block), key), [])
            if isinstance(f, fields.Names) and f.reserved == RESERVED_INPUTS and hole in names:
                return self.numbers(block, key, len(names))[names.index(hole)]
        return hole

    # --- reading -----------------------------------------------------------------

    @property
    def blocks(self) -> dict:
        return self.data["blocks"]

    def kept_by(self, block: str | ById | None) -> str | None:
        """The id the block's results are kept by: its `id` line, or its name (flow.result_ids; of None: None)."""
        if isinstance(block, ById):
            return block.kept_by
        own = (self.blocks.get(block) or {}).get("id")
        return own if isinstance(own, str) else block

    def result_ids(self) -> dict[str, str]:
        """Each block's id its results are kept by, by its name now."""
        return {block: self.kept_by(block) for block in self.blocks}

    def block_kept_by(self, kept_by: str) -> str | ById:
        """The block whose results are kept by the id `kept_by`, by its name now."""
        return next((block for block, own in self.result_ids().items() if own == kept_by), None) or ById(kept_by)

    def edges(self) -> list[tuple[str, str, str, str]]:
        return [e for e in (parse_edge(t) for t in self.data["edges"]) if e]

    def containers(self, block_id: str) -> list[str]:
        """The Loops (and Sessions) a block is inside, the innermost first (as flow.containers; they end at a name that
        is no block)."""
        found, loop = [], (self.blocks.get(block_id) or {}).get("inside")
        while isinstance(loop, str) and loop in self.blocks and loop not in found:
            found.append(loop)
            loop = self.blocks[loop].get("inside")
        return found

    def within(self, loop: str) -> list[str]:
        """The blocks inside a Loop, also those inside a Loop inside it."""
        return [b for b in self.blocks if loop in self.containers(b)]

    # --- Local blocks: definitions in the flow file (local_blocks), each shared by its copies, blocks of type
    # local.<name> (registry.for_flow) ---------------------------------------------------------------------------

    def local_name(self, block_id: str) -> str | None:
        """The name of the Local block the block is a copy of (None: it is no copy, or the flow file has no definition
        of it)."""
        type_id, local = (self.blocks.get(block_id) or {}).get("type"), self.data.get("local_blocks")
        name = type_id[len(LOCAL):] if isinstance(type_id, str) and type_id.startswith(LOCAL) else None
        return name if isinstance(local, dict) and isinstance(local.get(name), dict) else None

    def copies(self, name: str) -> list[str]:
        """The copies of the Local block `name`."""
        return [b for b, spec in self.blocks.items() if spec.get("type") == f"{LOCAL}{name}"]

    def settings(self, block_id: str) -> dict:
        """The block's settings as the flow file holds them: its config, or a copy's Local block's definition, which
        all its copies share (an edit there changes every copy)."""
        name = self.local_name(block_id)
        return self.data["local_blocks"][name] if name is not None else self.blocks[block_id].get("config") or {}

    def _settings_to_edit(self, block_id: str) -> dict:
        """settings, its config put in place when it has none."""
        name = self.local_name(block_id)
        return self.data["local_blocks"][name] if name is not None else self.blocks[block_id].setdefault("config", {})

    def _definitions(self) -> dict:
        """The flow file's local_blocks, put in place (before its blocks) when it has none."""
        if not isinstance(self.data.get("local_blocks"), dict):
            items = [(k, v) for k, v in self.data.items() if k != "local_blocks"]
            at = [k for k, _ in items].index("blocks")
            self.data = dict(items[:at] + [("local_blocks", {})] + items[at:])
        return self.data["local_blocks"]

    def _drop_unused_definitions(self):
        """Only the definitions of Local blocks that have a copy stay in the flow file."""
        local = self.data.get("local_blocks")
        if isinstance(local, dict):
            for name in [n for n in local if not self.copies(n)]:
                del local[name]
            if not local:
                del self.data["local_blocks"]

    def make_local(self, block_id: str, name: str, definition: dict):
        """Keep `definition` in the flow file as its Local block `name`, the block its first copy (of type local.<name>,
        with no config of its own; its name, place, lines and typed values stay), in one step."""
        self._change()
        self._keep_names()
        self._definitions()[name] = definition
        spec = self.blocks[block_id]
        spec["type"] = f"{LOCAL}{name}"
        spec.pop("config", None)
        spec.pop("version", None)
        self._done()

    def promote(self, name: str, type_id: str):
        """Every copy of the Local block `name` becomes a block of type `type_id` (the global block made from it), and
        its definition leaves the flow file, in one step."""
        self._change()
        for block_id in self.copies(name):
            self.blocks[block_id]["type"] = type_id
        self._drop_unused_definitions()
        self._done()

    def _add_definitions(self, blocks: dict, local_blocks: dict) -> dict[str, str]:
        """Pasting `blocks`: the definitions (`local_blocks`, as copied) of the Local blocks they are copies of. One the
        flow has under that name with the same code (same_code; its title and help may differ) joins it, the flow's
        definition kept as it is; one it has with other code, or whose name or title a Global block has (block_types),
        is kept under the first free name <name>_2, <name>_3, ..., titled so too. Returns {name: the name it is kept
        as} of those renamed."""
        names = {spec["type"][len(LOCAL):] for spec in blocks.values()
                 if isinstance(spec, dict) and str(spec.get("type")).startswith(LOCAL)}
        known = self.block_types.blocks if self.block_types is not None else {}
        renamed = {}
        for name in sorted(n for n in names if isinstance(local_blocks.get(n), dict)):
            mine = self.data.get("local_blocks") if isinstance(self.data.get("local_blocks"), dict) else {}
            n, new, wanted = 1, name, copy.deepcopy(local_blocks[name])
            while not same_code(mine.get(new), wanted):
                if new not in mine and f"user.{new}" not in known and wanted.get("title") not in {
                        cls.title for cls in known.values() if cls.title}:
                    self._definitions()[new] = wanted
                    break
                n += 1
                new = f"{name}_{n}"
                wanted = {**copy.deepcopy(local_blocks[name]), "title": f"{local_blocks[name].get('title') or name} {n}"}
            if new != name:
                renamed[name] = new
        return renamed

    def lines(self, registry) -> dict[str, set[str]]:
        """Each start block's line as the flow is now: the blocks its runs take part in ({} while it cannot be read)."""
        try:
            return start_lines(flow_from_data(self.data, self.path or Path("flow.yaml")), registry)
        except FlowError:
            return {}

    def numbered_lines(self, registry) -> dict[str, dict[str, int]]:
        """The Splitters that run their lines one after another, with the number of each of their lines by its first
        block, in line order ({} while the flow cannot be read)."""
        try:
            flow = flow_from_data(self.data, self.path or Path("flow.yaml"))
        except FlowError:
            return {}
        return {splitter: {first: number for number, (first, _) in enumerate(its_lines, 1)}
                for splitter, its_lines in splitter_lines(flow).items()
                if lines_run(flow, registry, splitter)[0] == ONE_AFTER_ANOTHER}

    def per_line(self, registry) -> dict[str, set[str]]:
        """Each Merger set to each line as it finishes, with the blocks it runs once per line (flow.per_line), as the
        flow is now ({} while it cannot be read)."""
        try:
            return per_line(flow_from_data(self.data, self.path or Path("flow.yaml")), registry)
        except FlowError:
            return {}

    # --- editing -----------------------------------------------------------------

    # --- texts and shapes on the canvas ---------------------------------------------------

    @property
    def notes(self) -> dict[str, dict]:
        """The texts and shapes on the canvas, by id: {text, x, y, and optionally width, style, size, bold, italic,
        underline, font} or {shape, x, y, width, height, and optionally heads, color, thickness, dashed} (see
        read_note). What is neither in the flow file is left out (see wrong_notes)."""
        written = self.data.get("notes")
        return {i: note for i, note in written.items() if isinstance(note, dict)} if isinstance(written, dict) else {}

    @property
    def takes_notes(self) -> bool:
        """Whether a text or a shape can be added: not while `notes` has something else in the flow file."""
        return isinstance(self.data.get("notes") or {}, dict)

    def wrong_notes(self) -> list[str]:
        """What `notes` has in the flow file that is no text or shape, so is not drawn, and how to write it."""
        written, shape = self.data.get("notes") or {}, "{shape: box, x: 120, y: 200, width: 240, height: 160}"
        if not self.takes_notes:
            return [f"{_written('notes', written)}. No text or shape in it is drawn, and it stays in the file as it is."
                    f" Give each one a name, like notes: {{note_1: {shape}}}"]
        return [f"{_written(f'{i} (under notes)', note)}. That is no text or shape, so it is not drawn, and it stays "
                f"in the file as it is. Write it like {i}: {shape}"
                for i, note in written.items() if not isinstance(note, dict)]

    def new_note_id(self) -> str:
        """One that no text or shape has, nor had before a change (a new text's Ctrl+Z brings back no deleted text's
        words: field_undo)."""
        had = {note_id for data in (*self._undo, self.data) for note_id in data.get("notes") or {}}
        n = 1
        while f"note_{n}" in had:
            n += 1
        return f"note_{n}"

    def add_note(self, x: float, y: float, text: str = "Text") -> str:
        return self._add_note({"text": text, "x": round(x), "y": round(y)})

    def add_shape(self, shape: str, x: float, y: float) -> str:
        """Add an arrow or a Box (`shape`: arrow or box) of the usual size, its middle at x, y."""
        width, height = (NOTE_KEYS[shape][side].default for side in ("width", "height"))
        return self._add_note({"shape": shape, "x": round(x - width / 2), "y": round(y - height / 2), "width": width,
                               "height": height})

    def _add_note(self, note: dict) -> str:
        self._change()
        note_id = self.new_note_id()
        self.data["notes"] = {**(self.data.get("notes") or {}), note_id: note}  # (`notes:` with nothing after it: None)
        self._done()
        return note_id

    def set_note_value(self, note_id: str, key: str, value):
        self.set_note_values(note_id, {key: value})

    def set_note_values(self, note_id: str, values: dict):
        """Set values of a text or a shape in one step. None, "" or False removes one (its default applies: normal
        style, the usual font or colour)."""
        note = self.notes[note_id]
        removed = {k for k, v in values.items() if v is None or v is False or v == ""}
        new = {k: v for k, v in (note | values).items() if k not in removed}
        if new == note:
            return
        self._change()
        note.clear()
        note.update(new)
        self._done()

    def new_block_id(self, type_id: str) -> str:
        base = re.sub(r"\W", "_", type_id.split(".")[-1]) or "block"
        if not IDENTIFIER.match(base):
            base = f"b_{base}"
        candidate, n = base, 2
        while candidate in self.blocks:
            candidate, n = f"{base}_{n}", n + 1
        return candidate

    def add_block(self, type_id: str, x: float, y: float, config: dict | None = None, inside: str | None = None) -> str:
        """Add a block (`inside`: the Loop it is added in)."""
        self._change()
        block_id = self.new_block_id(type_id)
        self.blocks[block_id] = {"type": type_id, "config": dict(config or {}), "ui": {"x": round(x), "y": round(y)},
                                 **({"inside": inside} if inside else {}), "id": new_id()}
        self._done()
        return block_id

    def paste_blocks(self, blocks: dict, edges: list[str], notes: dict, x: float, y: float,
                     local_blocks: dict | None = None) -> tuple[list[str], list[str], dict[str, str]]:
        """Add copies of blocks (new ids) and the edges between them, and of texts (new ids), in one step, in their
        layout, with the group's top-left corner (its smallest x and y) at x, y; a copy is inside the copy of the Loop
        it was inside (copied with it), or in none. Copies of Local blocks come with their definitions (`local_blocks`,
        as copied: see _add_definitions). Returns the new block ids and note ids, and {name: the name it is kept as} of
        the Local blocks pasted under another name."""
        read = [read_note(note)[0] for note in notes.values()]
        spots = [(spec.get("ui") or {}) for spec in blocks.values()] + read
        dx, dy = x - min(s.get("x", 0) for s in spots), y - min(s.get("y", 0) for s in spots)
        self._change()
        kept_as = self._add_definitions(blocks, local_blocks or {})
        renamed = {}
        for old_id, spec in blocks.items():
            spec = copy.deepcopy(spec)
            if str(spec.get("type")).startswith(LOCAL) and spec["type"][len(LOCAL):] in kept_as:
                spec["type"] = f"{LOCAL}{kept_as[spec['type'][len(LOCAL):]]}"
            spec["id"] = new_id()  # (a new block: nothing of the copied one's runs)
            copy_id = self.new_block_id(old_id)
            ui = spec.setdefault("ui", {})
            ui["x"], ui["y"] = round(ui.get("x", 0) + dx), round(ui.get("y", 0) + dy)
            self.blocks[copy_id] = spec
            renamed[old_id] = copy_id
        for copy_id in renamed.values():
            spec = self.blocks[copy_id]
            if "inside" in spec:
                if spec["inside"] in renamed:
                    spec["inside"] = renamed[spec["inside"]]
                else:
                    del spec["inside"]
        moved = {}  # the copies' names of what is connected into them follow the copied blocks
        for text in edges:
            e = parse_edge(text)
            if e and e[0] in renamed and e[2] in renamed:
                self.data["edges"].append(edge_text(renamed[e[0]], e[1], renamed[e[2]], e[3]))
                moved[f"{e[0]}.{e[1]}"] = f"{renamed[e[0]]}.{e[1]}"
        self._keep_names(moved, set(renamed.values()))
        if notes:
            self.data["notes"] = self.data.get("notes") or {}  # (a flow without texts and shapes has no `notes:`)
        new_notes = []
        for note, at in zip(notes.values(), read):
            note_id = self.new_note_id()
            self.data["notes"][note_id] = {**copy.deepcopy(note), "x": round(at["x"] + dx), "y": round(at["y"] + dy)}
            new_notes.append(note_id)
        self._done()
        return list(renamed.values()), new_notes, kept_as

    def remove(self, block_ids=(), edges=(), notes=()):
        """Remove blocks (with their connections), connections and texts, in one step. The blocks inside a Loop
        removed stay, inside the Loop it was inside, or in none; a Local block's definition goes with its last copy."""
        self._change()
        self._keep_names()
        gone = set(block_ids)
        for block_id, spec in self.blocks.items():
            if block_id not in gone and spec.get("inside") in gone:
                left = next((c for c in self.containers(block_id) if c not in gone), None)
                if left is None:
                    del spec["inside"]
                else:
                    spec["inside"] = left
        for block_id in block_ids:
            self.blocks.pop(block_id, None)
        for note_id in notes:
            self.data["notes"].pop(note_id, None)
        if "notes" in self.data and not self.data["notes"]:
            del self.data["notes"]
        gone = set(block_ids)
        drop = {parse_edge(t) for t in edges}  # compare parsed, so spacing in the file doesn't matter
        self.data["edges"] = [t for t in self.data["edges"]
                              if not ((e := parse_edge(t)) and (e in drop or e[0] in gone or e[2] in gone))]
        self._drop_unused_definitions()  # (the last copy of a Local block removed: its definition with it)
        self._keep_names()
        self._done()

    def connect(self, src, src_port, dst, dst_port, many: bool = False):
        """Connect an output to an input. Most inputs take one edge, so an older one is replaced;
        a `many` input (e.g. email attachments) keeps them all. The line replaces the input's typed value, in the same
        step."""
        if src == dst or (src, src_port, dst, dst_port) in self.edges():
            return
        self._change()
        if not many:
            self.data["edges"] = [t for t in self.data["edges"]
                                  if not ((e := parse_edge(t)) and e[2] == dst and e[3] == dst_port)]
        self.data["edges"].append(edge_text(src, src_port, dst, dst_port))
        typed = (self.blocks.get(dst) or {}).get("inputs") or {}
        if dst_port in typed:
            self._set_typed_values(dst, {hole: t for hole, t in typed.items() if hole != dst_port})
        self._keep_names()
        self._done()

    def _set_typed_values(self, block_id: str, typed: dict):
        """A block's typed values ({input: {type, value}}): none leaves no `inputs:` behind."""
        if typed:
            self.blocks[block_id]["inputs"] = typed
        else:
            self.blocks[block_id].pop("inputs", None)

    def move_blocks(self, positions: dict, inside: dict | None = None, notes: dict | None = None):
        """Move blocks ({block: (x, y)}) and, in the same step, put some inside a Loop or in none ({block: the Loop,
        or None}) and move texts and shapes (`notes`: {note id: (x, y)})."""
        self._change()
        for note_id, (x, y) in (notes or {}).items():
            self.notes[note_id].update(x=round(x), y=round(y))
        for block_id, (x, y) in positions.items():
            self.blocks[block_id].setdefault("ui", {}).update(x=round(x), y=round(y))
        for block_id, loop in (inside or {}).items():
            if loop:
                self.blocks[block_id]["inside"] = loop
            else:
                self.blocks[block_id].pop("inside", None)
        self._done()

    def set_box(self, block_id: str, width: float, height: float):
        """A Loop's box resized: its size from its top-left (as the flow file has it, ui x and y)."""
        ui = self.blocks[block_id].setdefault("ui", {})
        size = {"width": max(round(width), 1), "height": max(round(height), 1)}
        if all(ui.get(k) == v for k, v in size.items()):
            return
        self._change()
        ui.update(size)
        self._done()

    def rename_block(self, old: str, new: str):
        if new == old:
            return
        if not IDENTIFIER.match(new) or new == "error":
            raise ValueError(f"'{new}' is not a valid block name (letters, digits and _)")
        if new in self.blocks:
            raise ValueError(f"a block named '{new}' already exists")
        self._change()
        self._keep_names()
        moved = {f"{old}.{port}": f"{new}.{port}" for src, port, _, _ in self.edges() if src == old}
        self.renamed[old] = new  # (the canvas keeps it selected under its new name)
        self.data["blocks"] = {(new if k == old else k): v for k, v in self.blocks.items()}
        self.blocks[new].setdefault("id", old)  # (its results are found by it: see result_ids)
        for spec in self.blocks.values():  # (a Loop: the blocks inside it are inside it under its new name)
            if spec.get("inside") == old:
                spec["inside"] = new
        edges = []
        for text in self.data["edges"]:
            e = parse_edge(text)
            if e:
                src, sp, dst, dp = e
                text = edge_text(new if src == old else src, sp, new if dst == old else dst, dp)
            edges.append(text)
        self.data["edges"] = edges
        self._keep_names(moved)
        self._done()

    def set_block_value(self, block_id: str, key: str, value, section: str | None = "config"):
        """Set config[key] (section="config"; a copy's: in its Local block's definition, see settings), the typed value
        of the input `key` (section="inputs": {type, value}, see flow.BLOCK_KEYS; the canvas and Properties both set it
        here), or a top-level block key like retry/timeout (section=None).

        None or "" removes the key so the block's default applies (an input: it has no value).
        """
        spec = self.blocks[block_id]
        if section == "inputs":
            target = spec.get("inputs") or {}  # (put in place by _set_typed_values, only if a value is left)
        elif section == "config":
            target = self._settings_to_edit(block_id)
        else:
            target = spec.setdefault(section, {}) if section else spec
        if target.get(key) == value or (value in (None, "") and key not in target):
            return
        self._change()
        if value in (None, ""):
            target.pop(key, None)
        else:
            target[key] = value
        if section == "inputs":
            self._set_typed_values(block_id, target)
        self._done()

    def set_port_names(self, block_id: str, key: str, value, old: list, new: list, outputs: bool):
        """Set a list of a block's input or output names (e.g. a Python Code block's outputs) and
        update their connections, and an input's typed value: a renamed one (another name in the same place) keeps
        them, a removed one loses them. `old` and `new` are the names in effect before and after. A copy's are its
        Local block's (settings): every copy's follow, and removing an input a copy has a line or a typed value on is
        refused (ValueError naming each such copy and what it has there), nothing changed."""
        renamed, removed = _port_changes(old, new)
        name = self.local_name(block_id)
        blocks = self.copies(name) if name is not None else [block_id]
        if name is not None and not outputs:
            self._refuse_removing(blocks, [hole for hole in old if hole in removed])
        self._change()
        self._keep_names()
        spec = self._settings_to_edit(block_id)
        if value in (None, ""):
            spec.pop(key, None)
        else:
            spec[key] = value
        edges = []
        for text in self.data["edges"]:
            e = parse_edge(text)
            if e:
                src, sp, dst, dp = e
                block, port = (src, sp) if outputs else (dst, dp)
                if block in blocks and port in removed:
                    continue
                if block in blocks and port in renamed:
                    sp, dp = (renamed[sp], dp) if outputs else (sp, renamed[dp])
                    text = edge_text(src, sp, dst, dp)
            edges.append(text)
        self.data["edges"] = edges
        for block in blocks if not outputs else ():
            typed = self.blocks[block].get("inputs") or {}
            self._set_typed_values(block, {renamed.get(hole, hole): t for hole, t in typed.items()
                                           if hole not in removed})
        self._keep_names({f"{block}.{o}": f"{block}.{n}" for block in blocks for o, n in renamed.items()}
                         if outputs else None)
        self._done()

    def _refuse_removing(self, copies: list[str], holes: list[str]):
        """Raises ValueError when one of the `copies` has a line or a typed value on one of its input `holes`, saying
        which and what it has."""
        why = []
        for hole in holes:
            has = [f"{dst} has a line from {src}.{sp}" for src, sp, dst, dp in self.edges()
                   if dst in copies and dp == hole]
            has += [f"{block} has a typed value" for block in copies if hole in (self.blocks[block].get("inputs") or {})]
            if has:
                why.append(f"Cannot remove the input {hole}: {'; '.join(has)}.")
        if why:
            raise ValueError(" ".join(why) + " Delete those lines and clear those values (right-click the input → "
                                             "Clear value) first: every copy of a Local block has its inputs.")

    def add_manual_start(self, registry) -> str:
        """Add a Manual Start, connected to the flow's first blocks (it then runs as before: every block)."""
        from ..upgrade import add_manual_start

        self._change()
        name = add_manual_start(self.data, registry)
        self._done()
        return name

    def set_block_values(self, block_id: str, values: dict, top: dict | None = None):
        """Set several config values of a block in one step (None or "" removes one), and in the same step the
        top-level block keys in `top` (e.g. timeout)."""
        spec = self.blocks[block_id]
        config = spec.setdefault("config", {})
        changes = [(config, k, v) for k, v in values.items()] + [(spec, k, v) for k, v in (top or {}).items()]
        if all(target.get(k) == v or (v in (None, "") and k not in target) for target, k, v in changes):
            return
        self._change()
        for target, key, value in changes:
            if value in (None, ""):
                target.pop(key, None)
            else:
                target[key] = value
        self._done()

    def set_flow_value(self, key: str, value):
        if self.data.get(key) == value or (value in (None, "") and key not in self.data):
            return
        self._change()
        if value in (None, ""):
            self.data.pop(key, None)
        else:
            self.data[key] = value
        self._done()

    def restore(self, data: dict) -> dict:
        """Put back recovered unsaved changes, or a version from the Git history (unsaved until you save), in one
        step; blocks without a place get one, as on opening. Returns that step's undo (see in_effect)."""
        self._change()
        undo = self._undo[-1]
        self.data = data
        self._fill_in_lists()
        self._place_unpositioned()
        self._done()
        return undo

    def in_effect(self, undo: dict) -> bool:
        """Whether the step that restore returned `undo` for is in the flow (as far back as Undo reaches): not undone,
        or redone since."""
        return any(step is undo for step in self._undo)

    def set_params(self, params: dict):
        if params == self.data["params"]:
            return
        self._change()
        self._keep_names()
        self.data["params"] = params
        self._done()
