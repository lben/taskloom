"""A block's list of connections in Properties, the one in Tools > Settings (Send them with), and New… beside a block's
and in Tools > Connections: through the real editor window, on a connections.yaml the user wrote or the Connections
window saved. The rules it checks are in
docs/promises/connection-lists.yaml (CN-1 to CN-4).

What the tests take as given:
- A connection setting is a row of Properties with a list and the buttons Edit… and New….
- A connection the block names that is of another type is a line with its name and its type's name (Database, Server,
  Email server, Web API, or a type of a block of your own as it is written).
- What is wrong with connections.yaml is a line of the list, with the wrong entry's name in it; the example of how to
  write it is in that line, in its tooltip or in the list's tooltip, as YAML: in one line, name: {kind: ...}, or in
  lines of its own.
- Path on, Source on and Destination on always offer This computer; with no server connection their list also says that
  none is configured, in a line that cannot be chosen.
- A line longer than its list has room for is cut there; what resting the mouse on the list shows (a card or a tooltip)
  and the open list have it whole.
- Send them with, in Settings, is a list as a block's optional connection is: its line for no connection is none.
- New… in the Connections window asks for the type in a window or a menu of its own: a menu, a list, a drop-down list,
  radio buttons or a button per type, each named as in the window (Database (JDBC), Server (SSH), ...)."""

import os
import re
import textwrap
from dataclasses import dataclass

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QDialogButtonBox, QFormLayout,  # noqa: E402
                               QLabel, QLineEdit, QListWidget, QMenu, QToolButton)

from taskloom.block import fields  # noqa: E402
from taskloom.config import Home  # noqa: E402
from tests.test_docs_help import (card_lines, clean_all, dismiss, native_tips, rest_mouse_on, shown_tip,  # noqa: E402
                                  text_width, visible_cards, window_with_blocks)
from tests.test_paths_editor_editing import (flow_file, labelled, menu, press, select_only, settle,  # noqa: E402
                                             taskloom)

TYPES = {"jdbc": "Database", "ssh": "Server", "smtp": "Email server", "api": "Web API"}
LABELS = {"jdbc": "Database Connection", "ssh": "Server Connection", "smtp": "Email Connection",
          "api": "API Connection"}
CONNECTIONS = {  # one of each type, and one of a type that only a block of your own takes
    "warehouse": {"kind": "jdbc", "driver": "org.h2.Driver", "url": "jdbc:h2:mem:sales"},
    "appserver": {"kind": "ssh", "host": "server01.example.com", "username": "me"},
    "mailer": {"kind": "smtp", "host": "mail.example.com", "sender": "me@example.com"},
    "shop": {"kind": "api", "base_url": "https://api.example.com/v1"},
    "files_ftp": {"kind": "ftp", "host": "ftp.example.com"},
}
MY_BLOCKS = '''
from taskloom import Block, fields


class Fetch(Block):
    type_id = "my.fetch"
    title = "Fetch by FTP"
    description = "Fetches a file from an FTP server."
    category = "My Tools"
    config = {"connection": fields.Connection("ftp", help="The FTP server")}

    def run(self, ctx):
        return {}


class Mirror(Block):
    type_id = "my.mirror"
    title = "Mirror by FTP"
    description = "Copies a folder from one FTP server to another."
    category = "My Tools"
    config = {"source": fields.Connection("ftp", label="FTP site", help="Where the files are"),
              "copy_to": fields.Connection("ftp", label="Second FTP site", required=False, help="Where they go")}

    def run(self, ctx):
        return {}


class Rates(Block):
    type_id = "my.rates"
    title = "Exchange rates"
    description = "Asks a web API for the exchange rates of the day."
    category = "My Tools"
    config = {"connection": fields.Connection("api", help="The web API")}

    def run(self, ctx):
        return {}
'''
# The four blocks the user knows the types by, each with a name in the flow.
ONE_OF_EACH = {"rates": {"type": "servers.api_request"}, "query": {"type": "db.run_query"},
               "command": {"type": "servers.ssh_command"}, "email": {"type": "email.send"}}
GOOD = "appserver: {kind: ssh, host: server01.example.com, username: me}\n"
BLOCK_FOR = {"jdbc": "db_run_query", "ssh": "servers_ssh_command", "smtp": "email_send", "api": "servers_api_request"}
# Files with one wrong entry, mailer, written by hand.
WRONG_ENTRY = {
    "no type": GOOD + "mailer: {host: mail.example.com, sender: me@example.com}\n",
    "an empty type": GOOD + "mailer: {kind: , host: mail.example.com}\n",
    "only a host": "mailer: mail.example.com\n" + GOOD,
    "a bracket never closed": GOOD + "mailer: {kind: smtp, host: mail.example.com\n"
                                     "shop: {kind: api, base_url: 'https://api.example.com'}\n",
    "a tab": GOOD + "mailer:\n\tkind: smtp\n\thost: mail.example.com\nshop:\n  kind: api\n",
    "a character no text has": GOOD + "mailer: {kind: smtp, host: mail\x07.example.com}\nshop: {kind: api}\n",
    "lines not under each other": GOOD + "mailer:\n  kind: smtp\n    host: mail.example.com\nshop:\n  kind: api\n",
}

# A name longer than the list has room for, in one word.
LONG = "the_sales_warehouse_of_the_northern_region_read_only_for_the_nightly_reports"


# --- helpers ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def mine(win, qtbot):
    """The editor window with blocks of your own among the others: two take an FTP connection, a type Taskloom does not
    know, one a web API."""
    window = window_with_blocks(win, qtbot, {"my_blocks.py": MY_BLOCKS})
    window.message_boxes = win.message_boxes
    assert window.registry.get("my.fetch") is not None, window.registry.warnings
    return window


def none_configured(kind: str) -> str:
    return f"(no {TYPES.get(kind, kind)} connection type configured yet)"


def connections_file(win):
    win.home.root.mkdir(parents=True, exist_ok=True)
    return win.home.root / "connections.yaml"


def configure(win, conns: dict):
    connections_file(win).write_text(yaml.safe_dump(conns, sort_keys=False), encoding="utf-8")


def connection_settings(cls) -> list:
    """The settings of a block that are a connection, Path on included: (key, field), as Properties lists them."""
    return [(key, f) for key, f in cls.config.items() if isinstance(f, fields.Connection)]


def every_block_with_a_connection(win, tmp_path, chosen=None):
    """Opens a flow with one of each block there is that has a connection setting, blocks of your own included, each of
    its connections set to `chosen`. Its tab, and its blocks: {name in the flow: class}."""
    blocks, classes = {}, {}
    for type_id, cls in win.registry.blocks.items():
        settings = connection_settings(cls)
        if settings:
            config = {other: values[0] for _, f in settings for other, values in f.only_if.items()}
            config.update({key: chosen for key, _ in settings if chosen})
            name = type_id.replace(".", "_")
            blocks[name], classes[name] = {"type": type_id, "config": config}, cls
    assert {"db_run_query", "servers_api_request", "servers_ssh_command", "email_send", "files_copy", "my_fetch",
            "my_mirror", "my_rates"} <= set(blocks), f"not every block is walked: {sorted(blocks)}"
    return win.open_flow(flow_file(tmp_path / "every.yaml", blocks)), classes


@dataclass
class Row:
    label: str
    list: QComboBox
    edit: QToolButton
    new: QToolButton

    def lines(self) -> list[str]:
        return [self.list.itemText(i) for i in range(self.list.count())]


def rows_shown(win) -> list[Row]:
    """The connection settings Properties shows now, top to bottom: the rows with a New… button beside a list."""
    rows = []
    for form in win.properties.widget().findChildren(QFormLayout):
        for r in range(form.rowCount()):
            label, shown = form.itemAt(r, QFormLayout.LabelRole), form.itemAt(r, QFormLayout.FieldRole)
            held = shown.widget() if shown else None
            buttons = {b.text(): b for b in held.findChildren(QToolButton)} if held else {}
            if "New…" in buttons:
                rows.append(Row(label.widget().text(), held.findChild(QComboBox), buttons["Edit…"], buttons["New…"]))
    return rows


def rows_of(win, tab, block: str) -> list[Row]:
    """The connection settings of `block`, as Properties shows them when the user clicks it (nothing selected before,
    so the list is made again)."""
    select_only(tab)
    select_only(tab, block)
    return rows_shown(win)


def walk(win, tab, classes):
    """Each connection setting of each block, on clicking the block: (block, key, field, its row, what to call it)."""
    for block, cls in classes.items():
        settings, rows = connection_settings(cls), rows_of(win, tab, block)
        assert len(rows) == len(settings), f"{cls.title}: {[r.label for r in rows]} for {[k for k, _ in settings]}"
        for (key, f), row in zip(settings, rows):
            yield block, key, f, row, f"{cls.title} › {row.label}"


def expected_lines(f, conns: dict) -> list[str]:
    """What the list of the setting `f` holds with these connections and none chosen."""
    names = [name for name, conn in conns.items() if conn["kind"] == f.kind]
    if isinstance(f, fields.Server):
        return ["This computer", *(names or [none_configured(f.kind)])]
    if not names:
        return [none_configured(f.kind)]
    return ["" if f.required else "none", *names]


# --- the list says what there is, by type -----------------------------------------------------------------------------

@pytest.mark.invariant("CN-1")
def test_with_only_server_connections_an_api_request_says_that_no_web_api_is_configured(win, tmp_path):
    """The user registered two servers under Tools > Connections and clicks an API Request: its list holds one line,
    that no Web API connection is configured yet, and not that there are no connections; the servers are not in it. A
    block that runs a command on a server lists both."""
    configure(win, {"app1": CONNECTIONS["appserver"], "app2": CONNECTIONS["appserver"]})
    tab = win.open_flow(flow_file(tmp_path / "rates.yaml", ONE_OF_EACH))

    (rates,) = rows_of(win, tab, "rates")
    assert rates.lines() == ["(no Web API connection type configured yet)"]
    assert rates.list.currentText() == "(no Web API connection type configured yet)"
    (command,) = rows_of(win, tab, "command")
    assert command.lines() == ["", "app1", "app2"]


@pytest.mark.invariant("CN-1")
@pytest.mark.parametrize("text", [None, "", "# my connections\n"], ids=["no file", "an empty file", "only a comment"])
def test_with_no_connections_each_block_says_which_type_it_needs(win, tmp_path, text):
    """The user has no connections, or an empty file of them, and clicks each block in turn: its list holds one line,
    with the type that block needs."""
    if text is not None:
        connections_file(win).write_text(text, encoding="utf-8")
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", ONE_OF_EACH))

    assert {block: [row.lines() for row in rows_of(win, tab, block)] for block in ONE_OF_EACH} == {
        "rates": [["(no Web API connection type configured yet)"]],
        "query": [["(no Database connection type configured yet)"]],
        "command": [["(no Server connection type configured yet)"]],
        "email": [["(no Email server connection type configured yet)"]]}


@pytest.mark.invariant("CN-1")
def test_the_setting_is_named_by_the_type_of_connection_the_block_needs(win, tmp_path):
    """The user clicks an API Request, a Run Query, a command on a server and a Send Email: the setting beside the list
    is named for what it connects to, and `taskloom validate` calls it the same."""
    written = {"rates": {"url": "/rates"}, "query": {"sql": "SELECT 1"}, "command": {"command": "ls"}, "email": {}}
    flow = flow_file(tmp_path / "each.yaml", {name: {**spec, "config": {"connection": "nowhere", **written[name]}}
                                              for name, spec in ONE_OF_EACH.items()})
    tab = win.open_flow(flow)
    named = {"rates": "API Connection", "query": "Database Connection", "command": "Server Connection",
             "email": "Email Connection"}

    assert {block: [row.label for row in rows_of(win, tab, block)] for block in ONE_OF_EACH} == {
        block: [name] for block, name in named.items()}
    said = taskloom(win, "validate", flow).stderr
    assert [f"{block}: {name}: " in said for block, name in named.items()] == [True] * 4, said


@pytest.mark.invariant("CN-1")
@pytest.mark.invariant("CN-3")
def test_every_blocks_connection_setting_is_named_by_its_type_or_as_the_block_says(mine, tmp_path):
    """The user clicks every block there is that takes a connection, blocks of their own included: each setting has the
    name the block gives it (Path on, FTP site), or else the name of the type it needs; Connection for a type Taskloom
    does not know."""
    tab, classes = every_block_with_a_connection(mine, tmp_path)
    wrong = []
    for _, _, f, row, where in walk(mine, tab, classes):
        wanted = f.label or LABELS.get(f.kind, "Connection")
        if row.label != wanted:
            wrong.append(f"{where}: should be named {wanted}")
    assert wrong == [], "\n".join(wrong)


@pytest.mark.invariant("CN-1")
@pytest.mark.invariant("CN-3")
def test_every_blocks_list_holds_the_connections_of_its_type_and_no_other(mine, tmp_path):
    """The user has no connections, one of each type alone, then one of every type, and clicks every block there is that
    takes a connection, blocks of their own included: each list holds the connections of the type that block needs, or
    the one line that none of that type is configured. An optional one starts with none, and Path on always offers
    This computer: with no server connection, that none is configured is its other line, which cannot be chosen."""
    tab, classes = every_block_with_a_connection(mine, tmp_path)
    wrong = []
    for conns in ({}, *({name: conn} for name, conn in CONNECTIONS.items()), CONNECTIONS):
        configure(mine, conns)
        for _, _, f, row, where in walk(mine, tab, classes):
            if row.lines() != expected_lines(f, conns) or row.list.currentIndex() != 0:
                wrong.append(f"{where}, with {list(conns) or 'no connections'}: shows {row.lines()}, "
                             f"not {expected_lines(f, conns)}")
            said = row.list.findText(none_configured(f.kind))
            if isinstance(f, fields.Server) and said >= 0 and row.list.model().item(said).isEnabled():
                wrong.append(f"{where}: {row.list.itemText(said)} can be chosen")
    assert wrong == [], "\n".join(wrong)


@pytest.mark.invariant("CN-1")
@pytest.mark.invariant("CN-3")
def test_a_chosen_connection_that_changed_type_is_shown_with_its_type_and_a_removed_one_as_missing(mine, tmp_path):
    """Every block names the connection main. The user makes main a connection of each type in turn, beside a second one
    of that type: a block of that type has it chosen, as any other; each other block shows main with its new type, not
    as missing, and not the second one. Then the user removes main: it is shown as missing. Each block still names
    main."""
    tab, classes = every_block_with_a_connection(mine, tmp_path, chosen="main")
    wrong = []
    for conns in (*({"main": conn, "second": conn} for conn in CONNECTIONS.values()),
                  {"second": CONNECTIONS["appserver"]}):
        configure(mine, conns)
        kind = conns["main"]["kind"] if "main" in conns else None
        for block, key, f, row, where in walk(mine, tab, classes):
            chosen, others = row.list.currentText(), row.lines()
            if kind == f.kind:
                right = chosen == "main"
            else:
                others.remove(chosen)
                right = (chosen == "main (missing)" if kind is None else
                         "main" in chosen and TYPES.get(kind, kind) in chosen and "missing" not in chosen)
            if not right or others != expected_lines(f, conns):
                wrong.append(f"{where}, main being {kind or 'removed'}: shows {chosen!r} of {row.lines()}")
            assert tab.doc.blocks[block]["config"][key] == "main"
    assert wrong == [], "\n".join(wrong)


# --- a connections file that cannot be read ---------------------------------------------------------------------------

def said_by(row: Row, line: str) -> list[str]:
    """What the user reads about a line of the list: the line, its tooltip and the list's."""
    tip = row.list.itemData(row.list.findText(line), Qt.ToolTipRole)
    return [line, shown_tip(tip or ""), shown_tip(row.list.toolTip())]


def examples_in(texts: list[str], written: str) -> list[str]:
    """The connections written as YAML in these texts, in one line or in lines of their own; not what is quoted from the
    file `written`."""
    found = []
    for text in texts:
        found += re.findall(r"[\w-]+: *\{[^{}]*\}", text)
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if re.fullmatch(r"\s*[\w-]+:\s*", line):
                deep = len(line) - len(line.lstrip())
                under = i + 1
                while under < len(lines) and len(lines[under]) - len(lines[under].lstrip()) > deep:
                    under += 1
                found.append(textwrap.dedent("\n".join(lines[i:under])))
    return [example for example in found if example not in written]


def read_by_taskloom(example: str, folder) -> dict:
    """The connections Taskloom reads from the example, put in a connections.yaml of its own; {} if it cannot."""
    folder.mkdir(exist_ok=True)
    (folder / "connections.yaml").write_text(example + "\n", encoding="utf-8")
    try:
        conns = Home(folder).connections()
    except ValueError:
        return {}
    return conns if conns and all(conn["kind"] in TYPES for conn in conns.values()) else {}


def usable_example(texts: list[str], written: str, folder) -> tuple[str, dict]:
    """The first example in these texts that Taskloom can read, and its connections."""
    examples = examples_in(texts, written)
    for example in examples:
        conns = read_by_taskloom(example, folder)
        if conns:
            return example, conns
    raise AssertionError(f"no example that Taskloom can read (found {examples}) in: {texts}")


@pytest.mark.invariant("CN-2")
@pytest.mark.invariant("CN-3")
@pytest.mark.parametrize("written", WRONG_ENTRY.values(), ids=WRONG_ENTRY)
def test_every_blocks_list_names_the_wrong_entry_of_the_connections_file_and_how_to_write_it(mine, tmp_path, written):
    """The user wrote connections.yaml by hand, and its entry mailer is wrong: it has no type, or cannot be read. Every
    block's list, Path on and blocks of their own included, names mailer as the wrong one and shows how to write it; it
    never says that no connection is configured, nor that the one the block names, which is in the file, is missing.
    With the entry written as shown, the list holds it."""
    connections_file(mine).write_text(written, encoding="utf-8")
    tab, classes = every_block_with_a_connection(mine, tmp_path, chosen="appserver")
    wrong, shown = [], []
    for block, key, f, row, where in walk(mine, tab, classes):
        lines = row.lines()
        about = [line for line in lines if re.search(r"\bmailer\b", line) and line.strip() != "mailer"]
        if len(about) != 1 or re.search(r"\bshop\b", about[0]):
            wrong.append(f"{where}: no line that says mailer is wrong: {lines}")
        else:
            shown.append((where, said_by(row, about[0])))
        if not examples_in(lines, written):
            wrong.append(f"{where}: no line that shows how to write an entry: {lines}")
        wrong += [f"{where}: says {line!r}" for line in lines if "configured yet" in line or "missing" in line]
        if isinstance(f, fields.Server) and "This computer" not in lines:
            wrong.append(f"{where}: does not offer This computer: {lines}")
        assert tab.doc.blocks[block]["config"][key] == "appserver"
    assert wrong == [], "\n".join(wrong)

    for where, texts in shown:
        example, conns = usable_example(texts, written, tmp_path / "example")
        connections_file(mine).write_text(GOOD + example + "\n" if "appserver" not in conns else example + "\n",
                                          encoding="utf-8")
        for name, conn in conns.items():
            (row,) = rows_of(mine, tab, BLOCK_FOR[conn["kind"]])
            assert name in row.lines(), f"{where}: written as it shows, {name} is not listed"


@pytest.mark.invariant("CN-2")
@pytest.mark.parametrize("written", ["- appserver\n- mailer\n", "appserver\n"], ids=["a list", "one word"])
def test_a_connections_file_with_no_entries_in_it_is_said_to_be_wrong_and_how_to_write_it(win, tmp_path, written):
    """The user wrote names alone in connections.yaml, so there is no entry to name: the list says that connections.yaml
    is wrong and shows how to write a connection, instead of looking empty."""
    connections_file(win).write_text(written, encoding="utf-8")
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", ONE_OF_EACH))
    for block in ONE_OF_EACH:
        (row,) = rows_of(win, tab, block)
        about = [line for line in row.lines() if "connections.yaml" in line]
        assert len(about) == 1 and "configured yet" not in " ".join(row.lines()), row.lines()
        assert row.list.currentText() == about[0]
        usable_example(said_by(row, about[0]), written, tmp_path / "example")


@pytest.mark.invariant("CN-2")
def test_a_connections_file_saved_in_another_encoding_is_said_to_be_so(win, tmp_path):
    """The user's program saved connections.yaml as UTF-16 (as Windows PowerShell does): the list says that the file
    cannot be read and to save it as UTF-8, instead of looking empty."""
    connections_file(win).write_bytes(GOOD.encode("utf-16"))
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", ONE_OF_EACH))
    for block in ONE_OF_EACH:
        (row,) = rows_of(win, tab, block)
        about = [line for line in row.lines() if "connections.yaml" in line]
        assert len(about) == 1 and "configured yet" not in " ".join(row.lines()), row.lines()
        assert "UTF-8" in " ".join(said_by(row, about[0]))


@pytest.mark.invariant("CN-2")
def test_a_connections_file_that_cannot_be_opened_is_said_to_be_so(win, tmp_path):
    """connections.yaml cannot be opened (here a folder has its name; on Windows another program may hold it): clicking
    the block says so in its list, instead of looking empty or failing."""
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", ONE_OF_EACH))
    connections_file(win).mkdir()
    (row,) = rows_of(win, tab, "rates")
    assert [line for line in row.lines() if "connections.yaml" in line], row.lines()
    assert "configured yet" not in " ".join(row.lines()), row.lines()


@pytest.mark.invariant("CN-2")
def test_a_chosen_connection_stays_when_the_connections_file_cannot_be_opened(win, tmp_path):
    """Each block names a connection, and connections.yaml cannot be opened: clicking the block still shows its setting
    with that connection chosen, not as missing, and its list says that the file cannot be opened."""
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", {
        name: {**spec, "config": {"connection": "main"}} for name, spec in ONE_OF_EACH.items()}))
    connections_file(win).mkdir()
    for block in ONE_OF_EACH:
        (row,) = rows_of(win, tab, block)
        assert row.list.currentText() == "main", (block, row.lines())
        assert [line for line in row.lines() if "connections.yaml" in line], (block, row.lines())


# --- a line longer than the list has room for -------------------------------------------------------------------------

LONG_LINES = {  # what makes a list's line long: (connections.yaml, the connection chosen)
    "none configured": ("", None),
    "a wrong entry": (WRONG_ENTRY["a bracket never closed"], None),
    "a wrong entry of a long name": (f"{LONG}: {{host: mail.example.com}}\n", None),
    "a long name of another type": (yaml.safe_dump({LONG: CONNECTIONS["files_ftp"]}), LONG),
    "a long name": (yaml.safe_dump({LONG: CONNECTIONS["mailer"], "second": CONNECTIONS["mailer"]}), LONG),
    "a long name that was removed": (yaml.safe_dump({"second": CONNECTIONS["mailer"]}), LONG)}


@pytest.mark.invariant("CN-1")
@pytest.mark.invariant("CN-2")
@pytest.mark.invariant("CN-3")
@pytest.mark.parametrize("written, chosen", [*LONG_LINES.values(), ("", f"{LONG}_and_{LONG}")],
                         ids=[*LONG_LINES, "a name longer than Properties"])
def test_no_line_of_a_list_makes_properties_wider_and_new_stays_in_sight(mine, tmp_path, written, chosen):
    """The user clicks every block there is that takes a connection, blocks of their own included, whose list has a
    line longer than it has room for: that none is configured, what is wrong with connections.yaml, or a connection of
    a long name, also one so long that the note under an API Request's list has no room for it. Properties does not get
    wider than its place in the window, so New… and the end of every other field stay in sight, without scrolling
    sideways."""
    connections_file(mine).write_text(written, encoding="utf-8")
    tab, classes = every_block_with_a_connection(mine, tmp_path, chosen=chosen)
    room, wrong = mine.properties.viewport().width, []
    for _, _, _, row, where in walk(mine, tab, classes):
        body = mine.properties.widget()
        ends = row.new.mapTo(body, QPoint(row.new.width(), 0)).x()
        if body.width() > room() or ends > room():
            wrong.append(f"{where}: Properties is {body.width()} px wide and New… ends at {ends}, where there is room "
                         f"for {room()}: {row.list.currentText()}")
    assert wrong == [], "\n".join(wrong)


def on_hover(qtbot, win, widget) -> str:
    """What resting the mouse on the widget shows, a card or a tooltip, as it reads; none of its lines is cut."""
    dismiss(qtbot, win)
    rest_mouse_on(win, widget)
    qtbot.waitUntil(lambda: bool(visible_cards(win) or native_tips()), timeout=3_000)
    said = []
    for tip in visible_cards(win) + native_tips():
        needs, has = text_width(tip)
        assert needs <= has + 1, f"a line of it is cut: it needs {needs:.0f} px and has {has}"
        said += card_lines(tip)
    dismiss(qtbot, win)
    return " ".join(" ".join(said).split())


@pytest.fixture(params=["as here", "Windows"])
def style(request):
    """The look of the lists: this system's, and one whose open list is only as wide as the list itself (as on
    Windows), whichever system the test runs on."""
    app = QApplication.instance()
    here = app.style().name()
    if request.param == "Windows":
        app.setStyle("Windows")
    yield request.param
    app.setStyle(here)


@pytest.mark.invariant("CN-1")
@pytest.mark.invariant("CN-2")
@pytest.mark.parametrize("written, chosen", LONG_LINES.values(), ids=LONG_LINES)
def test_a_line_too_long_for_its_list_is_whole_on_hover_and_in_the_open_list(win, qtbot, tmp_path, style, written,
                                                                             chosen):
    """The user clicks a Send Email whose list has a line longer than it has room for. Resting the mouse on the list
    shows the whole of it, and how to write an entry if one is wrong; the list, opened, is wide enough for each of its
    lines, on the screen."""
    connections_file(win).write_text(written, encoding="utf-8")
    config = {"connection": chosen} if chosen else {}
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send", "config": config}}))
    (row,) = rows_of(win, tab, "email")
    said = on_hover(qtbot, win, row.list)
    assert row.list.currentText() in said, said
    if "wrong entry" in " ".join(k for k, v in LONG_LINES.items() if v == (written, chosen)):
        assert usable_example([said], written, tmp_path / "example"), said

    QTest.mouseClick(row.list, Qt.LeftButton)
    view = row.list.view()
    qtbot.waitUntil(view.isVisible, timeout=3_000)
    room, screen = view.viewport().width(), row.list.screen().availableGeometry()
    cut = [line for line in row.lines() if view.fontMetrics().horizontalAdvance(line) > room]
    where = view.window().geometry()
    row.list.hidePopup()
    assert cut == [], f"the open list is {room} px wide"
    assert screen.left() <= where.left() and where.right() <= screen.right(), (where, screen)


@pytest.mark.invariant("CN-1")
def test_a_line_with_room_enough_is_not_said_again_on_hover(win, qtbot, tmp_path):
    """The user chose the connection mailer in a Send Email: resting the mouse on its list shows what the setting is
    for, as on any other, and not the name again."""
    configure(win, CONNECTIONS)
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send",
                                                                     "config": {"connection": "mailer"}}}))
    (row,) = rows_of(win, tab, "email")
    assert row.list.currentText() == "mailer"
    assert "mailer" not in on_hover(qtbot, win, row.list)


# --- Send them with, in Settings --------------------------------------------------------------------------------------

def in_settings(win, do):
    """Chooses Tools > Settings… and calls do(the window), which leaves it as it likes; it opened, and nothing else."""
    assert answering(menu(win, "Settings…").trigger, do) == 1
    assert win.message_boxes == []


def lines_of(box: QComboBox) -> list[tuple[str, bool, str]]:
    """Each line of a list: its text, whether it can be chosen and its tooltip."""
    return [(box.itemText(i), box.model().item(i).isEnabled(), box.itemData(i, Qt.ToolTipRole) or "")
            for i in range(box.count())]


def settings_file(win):
    return win.home.root / "settings.yaml"


@pytest.mark.invariant("CN-2")
@pytest.mark.parametrize("chosen", [None, "mailer"])
@pytest.mark.parametrize("written", [*WRONG_ENTRY.values(), "- appserver\n- mailer\n", None],
                         ids=[*WRONG_ENTRY, "a list", "a folder of its name"])
def test_settings_says_what_is_wrong_with_the_connections_file_as_a_blocks_list_does(win, tmp_path, written, chosen):
    """With a mistake in connections.yaml, or a file that cannot be opened, the user opens Tools > Settings: the list
    Send them with says it in the words of a Send Email's list, neither to be chosen. A connection chosen before stays
    chosen, and Save writes the same one, or none, never the message."""
    if written is None:
        connections_file(win).mkdir()
    else:
        connections_file(win).write_text(written, encoding="utf-8")
    before = {"notify_email": "me@example.com", **({"smtp_connection": chosen} if chosen else {})}
    settings_file(win).write_text(yaml.safe_dump(before), encoding="utf-8")
    config = {"connection": chosen} if chosen else {}
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send", "config": config}}))
    (row,) = rows_of(win, tab, "email")
    seen = []

    def look(window):
        box = labelled(window, "Send them with")
        seen.append((box.currentText(), lines_of(box)))
        press(window, "Save")

    in_settings(win, look)
    assert seen == [(row.list.currentText(), lines_of(row.list))]
    assert any("connections.yaml" in line for line, _, _ in seen[0][1]), seen
    assert yaml.safe_load(settings_file(win).read_text(encoding="utf-8")) == before


@pytest.mark.invariant("CN-1")
def test_settings_lists_the_email_connections_as_a_blocks_list_does(win):
    """The user opens Tools > Settings with no connections, one of each type alone, then all: Send them with holds the
    email servers after none, or the one line that none is configured. A connection chosen before that is of another
    type now, or removed, is shown so and stays chosen on Save; none, chosen, takes it away."""
    for conns in ({}, *({name: conn} for name, conn in CONNECTIONS.items()), CONNECTIONS):
        configure(win, conns)
        for chosen in (None, "mailer", "appserver"):
            settings_file(win).write_text(yaml.safe_dump({"smtp_connection": chosen} if chosen else {}),
                                          encoding="utf-8")
            wanted = ["none", "mailer"] if "mailer" in conns else [none_configured("smtp")]
            shown = wanted[0]
            if chosen:
                shown = ("mailer" if chosen == "mailer" and "mailer" in conns else
                         "appserver (Server)" if chosen in conns else f"{chosen} (missing)")
                wanted = wanted if shown in wanted else [*wanted, shown]

            def look(window, then=None):
                box = labelled(window, "Send them with")
                assert ([line for line, _, _ in lines_of(box)], box.currentText()) == (wanted, shown), list(conns)
                if then is not None:
                    box.setCurrentIndex(then)
                press(window, "Save")

            in_settings(win, look)
            assert win.home.settings()["smtp_connection"] == chosen
            in_settings(win, lambda window: look(window, 0))
            assert win.home.settings()["smtp_connection"] is None


@pytest.mark.invariant("CN-2")
def test_a_long_line_does_not_make_the_settings_window_wider_and_is_whole_on_hover(win, qtbot):
    """The user opens Tools > Settings with a wrong entry of a long name in connections.yaml: the window is as wide as
    with a right file, the list has room for the start of its line, and resting the mouse on it shows the whole of it,
    with how to write an entry."""
    seen = []

    def look(window):
        box = labelled(window, "Send them with")
        seen.append((window.width(), box.mapTo(window, QPoint(box.width(), 0)).x(), box.width()))
        if len(seen) == 2:
            seen.append((box.currentText(), on_hover(qtbot, win, box)))

    configure(win, {"mailer": CONNECTIONS["mailer"]})
    in_settings(win, look)
    connections_file(win).write_text(f"{LONG}: {{host: mail.example.com}}\n", encoding="utf-8")
    in_settings(win, look)
    (usual, _, _), (width, ends, room), (line, said) = seen
    assert width == usual and ends < width and room > 100, seen
    assert LONG in line and line in said and usable_example([said], "", win.home.root / "example"), seen


# --- the Connections window -------------------------------------------------------------------------------------------

def waiting():
    """The window or menu that waits for the user now, if any."""
    return QApplication.activePopupWidget() or QApplication.activeModalWidget()


def answering(action, *answers) -> int:
    """Does action(), as the user would. Each window or menu it opens and waits on is given to the next of `answers`;
    one left open after it, and any beyond them, is closed, so that nothing waits forever. How many opened."""
    already, seen, errors, busy = waiting(), [], [], [False]

    def poll():
        opened = waiting()
        if busy[0] or opened is None or opened is already or any(opened is s for s in seen):
            return
        busy[0] = True  # (an answer may open more windows and answer those itself)
        seen.append(opened)
        try:
            if len(seen) <= len(answers):
                answers[len(seen) - 1](opened)
        except BaseException as e:  # (raised below: not lost in Qt's event loop)
            errors.append(e)
        finally:
            busy[0] = False
        if opened.isVisible():
            opened.close() if isinstance(opened, QMenu) else opened.reject()

    timer = QTimer(interval=20)
    timer.timeout.connect(poll)
    timer.start()
    try:
        action()
    finally:
        timer.stop()
    settle()
    if errors:
        raise errors[0]
    return len(seen)


def visible(window, kind) -> list:
    return [w for w in window.findChildren(kind) if w.isVisible()]


def types_offered(question) -> dict:
    """The types a question offers: {kind: (whether it is chosen already, what chooses it)}, whether as a menu, a
    list, a drop-down list or buttons."""
    found = {}

    def offer(text, chosen, choose):
        for kind, name in TYPES.items():
            if text.replace("&", "").startswith(name):
                found[kind] = (chosen, choose)

    if isinstance(question, QMenu):
        for action in question.actions():
            offer(action.text(), False,
                  lambda a=action: (question.setActiveAction(a), QTest.keyClick(question, Qt.Key_Return)))
    for box in visible(question, QComboBox):
        for i in range(box.count()):
            offer(box.itemText(i), i == box.currentIndex(), lambda box=box, i=i: box.setCurrentIndex(i))
    for names in visible(question, QListWidget):
        for i in range(names.count()):
            offer(names.item(i).text(), names.item(i).isSelected(), lambda names=names, i=i: names.setCurrentRow(i))
    for button in visible(question, QAbstractButton):
        offer(button.text(), button.isChecked(), button.click)
    return found


def answer(question, asked: list, kind: str = "", name: str = ""):
    """Answers a question of New…: the type and the name, whichever it asks (an answer left out is not given), then OK.
    What it asked goes in `asked`: ("type", the types offered, those chosen already) or ("name",)."""
    types = types_offered(question)
    names = [e for e in visible(question, QLineEdit) if not isinstance(e.parentWidget(), QComboBox)]
    if types:
        asked.append(("type", set(types), [k for k, (chosen, _) in types.items() if chosen]))
        if kind:
            types[kind][1]()
    if names and question.isVisible():
        asked.append(("name",))
        QTest.keyClicks(names[0], name)
    if question.isVisible() and not isinstance(question, QMenu):
        question.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()


def type_shown(window) -> list[str]:
    """What the drop-down lists of the Connections window show: the type of the connection is one of them."""
    return [box.currentText() for box in visible(window, QComboBox)]


def listed(window) -> list[str]:
    names = window.findChild(QListWidget)
    return [names.item(i).text() for i in range(names.count())]


@pytest.mark.invariant("CN-2")
@pytest.mark.parametrize("written", WRONG_ENTRY.values(), ids=WRONG_ENTRY)
def test_the_connections_window_names_the_wrong_entry_and_leaves_the_file_as_it_is(win, tmp_path, written):
    """The user opens Tools > Connections, or presses New… beside a block's list, with a wrong entry, mailer, in
    connections.yaml: the entry is named, no empty window opens as if there were no connections, and the file stays as
    the user wrote it."""
    connections_file(win).write_text(written, encoding="utf-8")
    tab = win.open_flow(flow_file(tmp_path / "each.yaml", ONE_OF_EACH))
    for how in ("Tools > Connections", "New… beside the list"):
        (row,) = rows_of(win, tab, "command")
        said = []

        def look(window):
            said.extend(label.text() for label in visible(window, QLabel))
            said.extend(name for names in visible(window, QListWidget) for name in listed(window) if names)

        answering(row.new.click if how.startswith("New") else menu(win, "Connections…").trigger, look, look)
        said += [text for _, (_, text) in win.message_boxes]
        win.message_boxes.clear()
        assert any(re.search(r"\bmailer\b", text) for text in said), f"{how}: does not name mailer: {said}"
        assert not any("Click New… to add a connection" in text for text in said), f"{how}: opens empty: {said}"
        assert connections_file(win).read_text(encoding="utf-8") == written
    assert not (tab.doc.blocks["command"].get("config") or {}).get("connection")


@pytest.mark.invariant("CN-3")
@pytest.mark.invariant("CN-4")
def test_new_beside_every_blocks_list_opens_on_its_type_and_the_new_connection_is_chosen(mine, tmp_path):
    """The user presses New… beside the list of every block there is that takes a connection, blocks of their own
    included, gives a name and saves: it asks no type, the window shows a connection of the type that block needs, the
    block is still the one selected, and its list has the new connection chosen."""
    from taskloom.editor.dialogs import ConnectionsDialog

    tab, classes = every_block_with_a_connection(mine, tmp_path)
    settings = [(block, nth, key, f) for block, cls in classes.items()
                for nth, (key, f) in enumerate(connection_settings(cls))]
    try:
        for n, (block, nth, key, f) in enumerate(settings):
            configure(mine, {})
            name, asked, shown = f"made_{n}", [], []

            def use(window):
                if isinstance(window, ConnectionsDialog):
                    shown.extend(type_shown(window))
                    press(window, "Save")
                else:
                    answer(window, asked, name=name)

            answering(rows_of(mine, tab, block)[nth].new.click, use, use, use)

            where = f"{classes[block].title}, {key}"
            assert asked == [("name",)], f"{where}: New… asked {asked}"
            assert any(text.startswith(TYPES.get(f.kind, f.kind)) for text in shown), f"{where}: opens on {shown}"
            saved = {made: conn["kind"] for made, conn in mine.home.connections().items()}
            assert saved == {name: f.kind}, f"{where}: saved {saved}"
            assert [b for b, node in tab.scene.nodes.items() if node.isSelected()] == [block], where
            assert rows_shown(mine)[nth].list.currentText() == name, where
            assert tab.doc.blocks[block]["config"][key] == name, where
    finally:
        clean_all()


@pytest.mark.invariant("CN-4")
def test_new_in_the_connections_window_asks_for_the_type_before_anything_else(win):
    """The user opens Tools > Connections and presses New…: the first thing it asks is the type, of the four there are,
    none of them chosen for the user. The user chooses one and gives a name: the window shows a connection of that type.
    So for each type in turn; saved, each is of the type chosen."""
    wanted = {"shop": "api", "appserver": "ssh", "warehouse": "jdbc", "mailer": "smtp"}

    def in_the_window(window):
        for name, kind in wanted.items():
            asked = []

            def question(asking):
                answer(asking, asked, kind, name)

            answering(lambda: press(window, "New…"), question, question)
            assert asked, "New… asked nothing"
            assert asked[0][0] == "type", f"New… first asked for the {asked[0][0]}, not the type"
            assert asked == [("type", set(TYPES), []), ("name",)], f"New… asked {asked}"
            assert name in listed(window), listed(window)
            assert any(text.startswith(TYPES[kind]) for text in type_shown(window)), (kind, type_shown(window))
        press(window, "Save")

    assert answering(menu(win, "Connections…").trigger, in_the_window) == 1
    assert {name: conn["kind"] for name, conn in win.home.connections().items()} == wanted


@pytest.mark.invariant("CN-4")
@pytest.mark.parametrize("stopped_at", ["no type chosen", "the type cancelled", "the name cancelled"])
def test_new_in_the_connections_window_adds_nothing_without_a_type_and_a_name(win, stopped_at):
    """The user presses New… in Tools > Connections, then OK with no type chosen, or cancels the type or the name:
    no connection is added, so none has a type the user did not choose."""
    def in_the_window(window):
        asked = []

        def first(question):
            assert types_offered(question), "New… does not first ask for the type"
            if stopped_at == "the name cancelled":
                answer(question, asked, kind="ssh")
            elif stopped_at == "no type chosen":
                answer(question, asked)

        def then(question):
            if stopped_at != "the name cancelled":  # (it goes on all the same: a name, to see what comes of it)
                answer(question, asked, name="shop")

        answering(lambda: press(window, "New…"), first, then)
        assert listed(window) == []
        press(window, "Save")

    answering(menu(win, "Connections…").trigger, in_the_window)
    win.message_boxes.clear()  # (it may say that a type must be chosen)
    assert win.home.connections() == {}
