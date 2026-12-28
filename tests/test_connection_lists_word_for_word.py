"""The connection lists read word for word: the names of the settings, what a block's list says of a connections.yaml
that cannot be read, Edit… and New… beside a list, and the windows they open. Through the real editor window, as
tests/test_connection_lists.py does, whose helpers these tests use. The rules they check are in
docs/promises/connection-lists.yaml (CN-1 to CN-4)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QFormLayout, QListWidget, QMessageBox, QWidget  # noqa: E402

from tests.test_connection_lists import (CONNECTIONS, GOOD, WRONG_ENTRY, answer, answering, configure,  # noqa: E402
                                         connections_file, on_hover, rows_of, rows_shown, usable_example)
from tests.test_docs_help import window_with_blocks  # noqa: E402
from tests.test_paths_editor_editing import flow_file, labelled, menu, press  # noqa: E402
from tests.test_settings_wording_and_drivers import setting_labels  # noqa: E402

# A block of your own whose settings are named by their keys: a connection string it calls connection, and an id.
LOOKUP = '''
from taskloom import Block, fields


class Lookup(Block):
    type_id = "my.lookup"
    title = "Look up an order"
    description = "Looks up an order by its number."
    category = "My Tools"
    config = {"connection": fields.Text(help="The connection string of the orders database"),
              "order_id": fields.Text(help="The number of the order")}

    def run(self, ctx):
        return {}
'''
SMTP = CONNECTIONS["mailer"]
WRONG = "connections.yaml: the entry mailer cannot be read"
# connections.yaml written by hand, and the first line of a Send Email's list about it, word for word.
SAID = {
    "a bracket never closed": (WRONG_ENTRY["a bracket never closed"], WRONG),
    "a blank first line": ("\n" + WRONG_ENTRY["a bracket never closed"], WRONG),
    "a line less indented than the one above": (GOOD + "mailer:\n    kind: smtp\n  host: mail.example.com\n", WRONG),
    "a type that is a number": (GOOD + "mailer: {kind: 25, host: mail.example.com}\n",
                                "connections.yaml: connection 'mailer' needs a 'kind'"),
    "a type that is a list": (GOOD + "mailer: {kind: [smtp], host: mail.example.com}\n",
                              "connections.yaml: connection 'mailer' needs a 'kind'"),
    "no entry, a bracket never closed": ("[appserver, mailer\n", "connections.yaml: cannot be read"),
}


@pytest.mark.invariant("CN-1")
def test_settings_are_named_with_url_pid_and_id_in_capitals_and_a_text_called_connection_as_it_is(win, qtbot,
                                                                                                    tmp_path):
    """The user clicks a Health Check, then a block of their own whose settings are a text called connection (a
    connection string) and an order_id: Properties names them Server Connection, URL and PID file, then Connection and
    Order ID."""
    window = window_with_blocks(win, qtbot, {"my_blocks.py": LOOKUP})
    tab = window.open_flow(flow_file(tmp_path / "names.yaml", {"check": {"type": "servers.health_check"},
                                                                "lookup": {"type": "my.lookup"}}))
    rows_of(window, tab, "check")
    assert {"Server Connection", "URL", "PID file"} <= setting_labels(window), setting_labels(window)
    rows_of(window, tab, "lookup")
    assert setting_labels(window) == {"Connection", "Order ID"}


@pytest.mark.invariant("CN-2")
@pytest.mark.parametrize("written, said", SAID.values(), ids=SAID)
def test_a_send_emails_list_says_in_two_lines_what_is_wrong_with_the_file_and_how_to_write_an_entry(win, tmp_path,
                                                                                                    written, said):
    """The user wrote connections.yaml by hand with a mistake in it and clicks a Send Email: its list has two lines,
    the first saying word for word which entry is wrong (by its whole name, nothing of its values, with the file named
    by its name alone), or that the file cannot be read when no entry can be named; the second, how to write an entry,
    as Taskloom reads it."""
    connections_file(win).write_text(written, encoding="utf-8")
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send"}}))
    (row,) = rows_of(win, tab, "email")
    lines = row.lines()
    assert len(lines) == 2 and lines[0] == said, lines
    usable_example([lines[1]], written, tmp_path / "example")


@pytest.mark.invariant("CN-2")
def test_a_connections_file_that_cannot_be_opened_is_said_so_with_the_systems_reason_alone(win, tmp_path):
    """A folder has the name connections.yaml, so the file cannot be opened: a Send Email's list says that
    connections.yaml cannot be opened and why, in the system's words, with no error number or folder of the user's."""
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send"}}))
    connections_file(win).mkdir()
    with pytest.raises(OSError) as opening:  # (what the system says of it)
        connections_file(win).read_text(encoding="utf-8")
    (row,) = rows_of(win, tab, "email")
    assert row.lines() == [f"connections.yaml cannot be opened: {opening.value.strerror}"]


def placed(win, widget) -> tuple[int, int, int, int]:
    """Where a widget of Properties is: its left, top, right and bottom, in pixels of the panel."""
    at = widget.mapTo(win.properties.widget(), QPoint(0, 0))
    return at.x(), at.y(), at.x() + widget.width(), at.y() + widget.height()


def name_of(win, field):
    """The name of the row of Properties that `field` is in, as a label."""
    for form in win.properties.widget().findChildren(QFormLayout):
        for r in range(form.rowCount()):
            name, held = form.itemAt(r, QFormLayout.LabelRole), form.itemAt(r, QFormLayout.FieldRole)
            if name and held and held.widget() and (held.widget() is field or held.widget().isAncestorOf(field)):
                return name.widget()
    raise AssertionError(f"{field} is in no row of Properties")


@pytest.mark.invariant("CN-1")
def test_a_connection_settings_list_and_buttons_line_up_with_its_name_and_the_url_under_it(win, tmp_path):
    """The user clicks an API Request: its API Connection row lines up with the URL row under it. The list starts as
    far from the setting's name as the URL box from its own, New… ends where the URL box ends, the tallest of the
    list and its buttons has the top and the height of the name, and the note under the row is as far below them as
    the URL box is below Method, the row above it: no pixel more around them, whatever the system's fonts."""
    configure(win, {"shop": CONNECTIONS["shop"]})
    tab = win.open_flow(flow_file(tmp_path / "rates.yaml", {"rates": {"type": "servers.api_request", "config": {
        "connection": "shop", "url": "/rates"}}}))
    (row,) = rows_of(win, tab, "rates")
    body = win.properties.widget()
    url = labelled(body, "URL")
    parts = [placed(win, part) for part in (row.list, row.edit, row.new)]
    name, url_at, url_name = placed(win, name_of(win, row.list)), placed(win, url), placed(win, name_of(win, url))
    assert parts[0][0] - name[2] == url_at[0] - url_name[2], (parts, name, url_at, url_name)
    assert parts[-1][2] == url_at[2], (parts, url_at)
    assert (min(p[1] for p in parts), max(p[3] for p in parts)) == (name[1], name[3]), (parts, name)
    # (a name is at most 7/4 of its text's height, so with some fonts it is shorter than its row: the space under the
    # row is what shows a pixel more in it)
    shown = [placed(win, w) for w in body.findChildren(QWidget) if w.parentWidget() is body and w.isVisibleTo(win)]
    bottom = max(p[3] for p in parts)
    under = min(top for _, top, _, _ in shown if top >= bottom)
    over_url = max(end for _, _, _, end in shown if end <= url_at[1])
    assert under - bottom == url_at[1] - over_url, (parts, under, url_at, over_url)


@pytest.mark.invariant("CN-1")
def test_a_line_with_room_enough_leaves_the_card_saying_only_what_the_setting_is_for(win, qtbot, tmp_path):
    """The user chose mailer in a Send Email, a name the list has room for: resting the mouse on the list shows the
    card of the setting, its name and what it is for, and no line "In the list: …", which the card has only for a line
    the list cuts."""
    configure(win, {"mailer": SMTP})
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send",
                                                                     "config": {"connection": "mailer"}}}))
    (row,) = rows_of(win, tab, "email")
    what = " ".join(win.registry.get("email.send").config["connection"].help.split())
    said = on_hover(qtbot, win, row.list)
    assert said.startswith(f"{row.label} {what} ") and "In the list" not in said, said


@pytest.mark.invariant("CN-4")
def test_edit_beside_a_list_opens_the_connections_window_on_the_connection_chosen(win, tmp_path):
    """Two email connections, and two Send Emails: one names the second connection, relay, the other none. Edit…
    beside the list of the one that names relay can be pressed and opens Tools > Connections with relay selected, in
    front of the editor window; beside the other, with nothing to edit, it cannot be pressed."""
    configure(win, {"mailer": SMTP, "relay": SMTP})
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send",
                                                                     "config": {"connection": "relay"}},
                                                           "draft": {"type": "email.send"}}))
    (row,) = rows_of(win, tab, "email")
    assert row.edit.isEnabled()
    seen = []

    def look(window):
        seen.append((window.windowTitle(), window.findChild(QListWidget).currentItem().text(),
                     window.windowHandle().transientParent() == win.windowHandle()))

    assert answering(row.edit.click, look) == 1
    assert seen == [("Connections", "relay", True)]
    (row,) = rows_of(win, tab, "draft")
    assert not row.edit.isEnabled()


@pytest.mark.invariant("CN-4")
def test_new_beside_a_list_asks_for_a_new_connection_and_cancelled_changes_nothing(win, tmp_path):
    """The user presses New… beside a Send Email's list: a question titled New connection asks the name; the user gives
    one, then cancels the Connections window. The block names no connection, its list shows its empty line chosen,
    and connections.yaml has no new connection."""
    configure(win, {"mailer": SMTP})
    tab = win.open_flow(flow_file(tmp_path / "mail.yaml", {"email": {"type": "email.send"}}))
    (row,) = rows_of(win, tab, "email")
    titles, asked = [], []

    def name(question):
        titles.append(question.windowTitle())
        answer(question, asked, name="relay")

    def cancel(window):
        titles.append(window.windowTitle())
        press(window, "Cancel")

    assert answering(row.new.click, name, cancel) == 2
    assert asked == [("name",)] and titles == ["New connection", "Connections"]
    assert not (tab.doc.blocks["email"].get("config") or {}).get("connection")
    assert rows_shown(win)[0].list.currentText() == ""
    assert list(win.home.connections()) == ["mailer"]


@pytest.mark.invariant("CN-2")
def test_a_wrong_connections_file_is_said_in_a_message_over_the_editor_window(win, monkeypatch):
    """The user opens Tools > Connections with a wrong entry in connections.yaml: instead of the window, a message
    titled Mistake in a settings file, in front of the editor window, says which entry it is."""
    connections_file(win).write_text(WRONG_ENTRY["no type"], encoding="utf-8")
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda parent, title, text, *a, **k: shown.append((parent is win, title, text)) or QMessageBox.Ok))
    assert answering(menu(win, "Connections…").trigger) == 0
    assert [(over, title) for over, title, _ in shown] == [(True, "Mistake in a settings file")], shown
    assert "mailer" in shown[0][2]

