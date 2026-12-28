"""Proof: a block's list of connections says which type of connection it needs, and never that there are none when
there are some. See README.md here."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QToolButton

from proofs.conftest import choose
from proofs.test_proof_api_request import name_it, open_flow, properties_row
from proofs.test_proof_jdbc_fields import activate, answering
from proofs.test_proof_run_output import click, setting
from proofs.test_proof_settings_wording import choices, menu_action, row
from tests.test_docs_help import clean_all, window_with_blocks
from tests.test_paths_editor_editing import flow_file, press

ASKED = ("Bug: Connection shows \"(no connections yet: click New...)\" despite having registered connections under "
         "Tools -> Connections — And of the picture of the new list: \"Instead of Connection show: API Connection (no "
         "Web API connection type configured yet)\", and \"leave only the message I gave you earlier\", without the "
         "connections of other types.")
SERVERS = """\
app1: {kind: ssh, host: server01.example.com, username: me}
app2: {kind: ssh, host: server02.example.com, username: me}
"""
NO_API = "(no Web API connection type configured yet)"
MY_BLOCK = '''
from taskloom import Block, fields


class Fetch(Block):
    type_id = "my.fetch"
    title = "Fetch by FTP"
    description = "Fetches a file from an FTP server."
    category = "My Tools"
    config = {"connection": fields.Connection("ftp", help="The FTP server")}

    def run(self, ctx):
        return {}
'''


def at(type_id: str, x: int, y: int, **config) -> dict:
    return {"type": type_id, "config": config, "ui": {"x": x, "y": y}}


def connections(win, label: str) -> QComboBox:
    """The list of the selected block's setting `label`."""
    return setting(win, label)[1].findChild(QComboBox)


def shoot_list(p, win, qtbot, label: str, caption: str):
    """Open the list of the setting `label` as a click on it does, and shoot it: ① its name, ② its lines."""
    combo = connections(win, label)
    combo.showPopup()
    view = combo.view()
    qtbot.waitUntil(view.isVisible, timeout=5_000)
    p.shot(view.window(), caption, over=win, highlight=[setting(win, label)[0], view], badges=True,
           zoom=[properties_row(win, label), view])  # (the list, not its lines: Qt says they reach over New…)
    combo.hidePopup()
    qtbot.waitUntil(lambda: not view.isVisible(), timeout=5_000)


# `env` before `win`: its Taskloom folder is the editor's (the same temporary one), and it is made first.
def test_a_blocks_list_of_connections_says_which_type_it_needs(proof, env, win, qtbot, tmp_path, monkeypatch):
    p = proof("A block's list of connections says which type it needs", ASKED)
    p.idea("A block can only use a connection of the type it needs: an API Request a web API, Run Query a database. "
           "With two servers registered and no web API, an API Request said that there were no connections yet, which "
           "was false. Its list now says “(no Web API connection type configured yet)”, and nothing else.")
    p.idea("The setting is named by that type too: API Connection, Database Connection, Server Connection or Email "
           "Connection, instead of Connection for all.")
    p.idea("When the connections file, connections.yaml, cannot be read, the list says so and names the wrong entry. "
           "Before, it looked as if you had no connections.")
    p.idea("New… in Tools > Connections asks for the type first. Before, a new connection was a database until you "
           "changed its Kind.")
    p.why_simplest("The list was right to hold only the connections the block can use: only its words were wrong. So "
                   "only the words change: the setting's name, and the one line of a list with nothing in it.")
    p.why_simplest("The names of the four types are kept in one place. The setting's name, the list, the question of "
                   "New… and Kind in the Connections window all read them there, so they cannot disagree.")
    p.alternative("List the connections of other types too, greyed, with their type",
                  "That was the first picture of the new list. You chose the message alone: the list holds only what "
                  "the block can use.")
    p.alternative("Keep the name Connection, and say the type only in the message",
                  "Once a connection is chosen the message is gone, and nothing would say which type the block takes. "
                  "Validate's messages name the setting too: “Database Connection: no connection named …” says more.")
    p.alternative("Write each block's name and message by hand",
                  "They come from the type instead, so every block has them, the ones you write and the ones added "
                  "later too.")
    p.fits("It is the same for every block with a connection, also blocks of your own. The lists of where a file is "
           "(Path on, Source on, Destination on) keep their names and still offer This computer first.")
    p.fits("Validate and a run's errors name the setting as you see it, as they do for every other setting.")

    folder = win.home.root
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "connections.yaml"
    file.write_text(SERVERS, encoding="utf-8")
    path = flow_file(tmp_path / "daily-rates.yaml", {
        "get_rates": at("servers.api_request", 0, 0, url="https://api.example.com/v1/rates"),
        "run_script": at("servers.ssh_command", 260, 0, command="./load_rates.sh"),
        "read_sales": at("db.run_query", 520, 0, sql="SELECT * FROM sales"),
        "send_report": at("email.send", 780, 0, subject="Daily rates"),
        "old_rates": at("servers.api_request", 0, 170, url="/rates", connection="app1"),
        "lost_rates": at("servers.api_request", 260, 170, url="/rates", connection="shop_v1"),
    })

    # --- 1. your case (CN-1) ------------------------------------------------------------------------------------------
    p.step("Two servers, app1 and app2, are registered in Tools > Connections, and no web API. Open a flow, click "
           "get_rates, an API Request, and open its list of connections.")
    p.text("The connections (connections.yaml, in the Taskloom folder)", SERVERS.strip())
    tab = open_flow(win, monkeypatch, path)
    click(tab, "get_rates")
    combo = connections(win, "API Connection")
    shoot_list(p, win, qtbot, "API Connection",
               "Your case: ① the setting is named API Connection. ② Its list holds one line, “(no Web API connection "
               "type configured yet)”: it does not say that there are no connections, and the two servers are not in "
               "it.")
    p.check("The list of API Connection holds one line, (no Web API connection type configured yet), also shown "
            "while the list is closed (CN-1)", choices(combo) == [NO_API] and combo.currentText() == NO_API)

    # --- 2. the other types (CN-1) ------------------------------------------------------------------------------------
    p.step("Click run_script, which runs a command on a server, and open its list.")
    click(tab, "run_script")
    shoot_list(p, win, qtbot, "Server Connection",
               "① Here the setting is Server Connection. ② Its list holds the two servers, app1 and app2 (the empty "
               "line is none chosen yet).")
    p.check("The list of Server Connection holds app1 and app2 (CN-1)",
            choices(connections(win, "Server Connection")) == ["", "app1", "app2"])

    p.step("Click read_sales, a Run Query, then send_report, a Send Email.")
    for block, label, said, what in (
            ("read_sales", "Database Connection", "(no Database connection type configured yet)", "Run Query"),
            ("send_report", "Email Connection", "(no Email server connection type configured yet)", "Send Email")):
        click(tab, block)
        p.shot(win, f"{what}: ① its setting is {label}, and its list says {said}.",
               highlight=[properties_row(win, label)], badges=True, zoom=properties_row(win, label))
        p.check(f"{what}'s setting is {label}, and its list holds one line, {said} (CN-1)",
                choices(connections(win, label)) == [said])

    # --- 3. a connection the block already names (CN-1) ---------------------------------------------------------------
    p.step("Click old_rates, an API Request whose connection app1 is a server now, then lost_rates, whose connection "
           "shop_v1 was removed.")
    for block, shown, caption in (
            ("old_rates", "app1 (Server)", "① app1 is shown with its type, Server: it is there, but an API Request "
                                           "cannot use it. Before, it was said to be missing."),
            ("lost_rates", "shop_v1 (missing)", "① shop_v1 is in no list any more: it is shown as missing.")):
        click(tab, block)
        p.shot(win, f"{block}: {caption}", highlight=[properties_row(win, "API Connection")], badges=True,
               zoom=properties_row(win, "API Connection"))
        combo = connections(win, "API Connection")
        p.check(f"{block}'s API Connection shows {shown}, and the list otherwise only {NO_API} (CN-1)",
                combo.currentText() == shown and choices(combo) == [NO_API, shown])

    # --- 4. a connections file that cannot be read (CN-2) -------------------------------------------------------------
    wrong = SERVERS + "mailer: {kind: smtp, host: mail.example.com\n"
    file.write_text(wrong, encoding="utf-8")
    p.step("Now connections.yaml, edited by hand, has a mistake: the entry mailer has no closing }. Click get_rates "
           "again.")
    p.text("connections.yaml, with the mistake in its last line", wrong.strip())
    click(tab, "get_rates")
    combo = connections(win, "API Connection")
    said = "connections.yaml: the entry mailer cannot be read"
    example = "Write it like app1: {kind: ssh, host: server01}"
    p.shot(win, "① The list says which entry is wrong: “connections.yaml: the entry mailer cannot be read”. Before, "
                "it said that there were no connections yet.",
           highlight=[combo], badges=True, zoom=properties_row(win, "API Connection"))
    shoot_list(p, win, qtbot, "API Connection",
               "Open the list: ② under that line it shows how to write an entry. Neither line can be chosen.")
    p.check("The list says that connections.yaml's entry mailer cannot be read, and how to write one, and not that no "
            "connection is configured (CN-2)", choices(combo) == [said, example] and combo.currentText() == said)
    p.step("With the mistake still there, choose Tools > Settings….")

    def email_list(dialog):
        activate(qtbot, dialog)
        box = row(dialog, "Send them with")[1]
        p.shot(dialog, "① Send them with, the email connection of the notifications, says the same. Before, it was an "
                       "empty list.", highlight=[box], badges=True, zoom=list(row(dialog, "Send them with")))
        p.check("Send them with, in Settings, says the same two lines (CN-2)",
                choices(box) == [said, example] and box.currentText() == said)
        press(dialog, "Cancel")

    p.while_open(lambda: menu_action(win, "&Tools", "Settings…").trigger(), email_list)

    # --- 5. New… in Tools > Connections (CN-4) ------------------------------------------------------------------------
    file.write_text(SERVERS, encoding="utf-8")
    p.step("Put connections.yaml right again. Then choose Tools > Connections… and press New…: it asks for the type. "
           "Choose Web API (HTTP), name the connection shop, type its Base URL, and press Save.")
    offered = []

    def add_shop(dialog):
        activate(qtbot, dialog)

        def types(menu):
            offered.extend(a.text() for a in menu.actions())
            p.shot(menu, "New… asks first what the new connection connects to: a database, a server, an email server "
                         "or a web API.")
            choose(menu, "Web API (HTTP)")

        asked = answering(lambda: p.while_open(lambda: press(dialog, "New…"), types), name_it("shop"))
        p.check("New… offers Database (JDBC), Server (SSH), Email server (SMTP) and Web API (HTTP), then asks the "
                "name (CN-4)", asked == 1 and offered == ["Database (JDBC)", "Server (SSH)", "Email server (SMTP)",
                                                          "Web API (HTTP)"])
        activate(qtbot, dialog)
        base_url = row(dialog, "Base URL")[1]
        QTest.keyClicks(base_url, "https://api.example.com/v1")
        p.shot(dialog, "① shop is a Web API (HTTP) connection from the start, with a web API's fields.",
               highlight=[list(row(dialog, "Kind"))], badges=True)
        p.check("shop opens as a Web API (HTTP) connection (CN-4)",
                row(dialog, "Kind")[1].currentText() == "Web API (HTTP)")
        press(dialog, "Save")

    p.while_open(lambda: menu_action(win, "&Tools", "Connections…").trigger(), add_shop)
    QTest.qWait(100)  # (Properties, built again, is laid out)
    shoot_list(p, win, qtbot, "API Connection", "Back in the editor, get_rates is still selected: ① its API "
                                                "Connection ② now offers shop, still without the two servers.")
    p.check("get_rates's list offers none and shop, and no server (CN-1)",
            choices(connections(win, "API Connection")) == ["none", "shop"])

    # --- 6. New… beside a block's list (CN-4) -------------------------------------------------------------------------
    p.step("Click read_sales, the Run Query, and press New… beside its list. Name the connection warehouse and press "
           "Save.")
    click(tab, "read_sales")
    new = next(b for b in setting(win, "Database Connection")[1].findChildren(QToolButton) if b.text() == "New…")

    def save_warehouse(dialog):
        p.shot(dialog, "① It asks no type: warehouse opens as a Database (JDBC) connection, what a Run Query needs.",
               highlight=[list(row(dialog, "Kind"))], badges=True)
        p.check("The window opens on warehouse, a Database (JDBC) connection (CN-4)",
                row(dialog, "Kind")[1].currentText() == "Database (JDBC)")
        press(dialog, "Save")

    windows = answering(lambda: QTest.mouseClick(new, Qt.LeftButton), name_it("warehouse"), save_warehouse)
    p.check("New… beside the list asked for the name alone, then showed the connection (CN-4)", windows == 2)
    QTest.qWait(100)  # (Properties, built again, is laid out)
    p.shot(win, "Back in the editor: ① read_sales is still selected, and ② its Database Connection is warehouse.",
           highlight=["read_sales", properties_row(win, "Database Connection")], badges=True,
           zoom=properties_row(win, "Database Connection"))
    p.check("read_sales is still the block selected, and its connection is warehouse (CN-4)",
            [name for name, node in tab.scene.nodes.items() if node.isSelected()] == ["read_sales"]
            and connections(win, "Database Connection").currentText() == "warehouse"
            and tab.doc.blocks["read_sales"]["config"].get("connection") == "warehouse")

    # --- 7. blocks of your own, and Path on (CN-3) --------------------------------------------------------------------
    file.write_text("shop: {kind: api, base_url: https://api.example.com/v1}\n", encoding="utf-8")
    p.step("Open the editor with a block of your own that needs an FTP connection, a type Taskloom does not know, and "
           "with no server registered. Click your block, then clean_up, a Delete Files.")
    mine = window_with_blocks(win, qtbot, {"fetch.py": MY_BLOCK})
    mine.resize(win.size())
    tab = open_flow(mine, monkeypatch, flow_file(tmp_path / "files.yaml", {
        "fetch_file": at("my.fetch", 0, 0), "clean_up": at("files.delete", 260, 0, path="~/outbox/old.csv")}))
    click(tab, "fetch_file")
    p.shot(mine, "Your own block: ① its list says “(no ftp connection type configured yet)”, with the type as your "
                 "block writes it.",
           highlight=[properties_row(mine, "Connection")], badges=True, zoom=properties_row(mine, "Connection"))
    p.check("Your own block's list holds one line, (no ftp connection type configured yet) (CN-3)",
            choices(connections(mine, "Connection")) == ["(no ftp connection type configured yet)"])
    click(tab, "clean_up")
    shoot_list(p, mine, qtbot, "Path on",
               "Delete Files: ① Path on ② still offers This computer first, and says that no server is configured, in "
               "grey: that line cannot be chosen.")
    combo = connections(mine, "Path on")
    p.check("Path on offers This computer, and (no Server connection type configured yet), which cannot be chosen "
            "(CN-1, CN-3)", choices(combo) == ["This computer", "(no Server connection type configured yet)"]
            and combo.currentText() == "This computer" and not combo.model().item(1).isEnabled())
    clean_all()  # (the flows are not saved as the windows close)
