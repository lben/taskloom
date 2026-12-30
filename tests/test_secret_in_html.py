"""A secret with <, & or a quote in it stays hidden once it is put into HTML (docs/promises/credentials.yaml, CR-5).

HTML writes these characters in forms of its own: &lt;, &amp;, &quot; or &#34;, &#39; or &#x27;. The email that an HTML
Template makes therefore does not hold the secret letter by letter, and yet anyone can read it there. This never worked:
Taskloom 0.48 and every version before it looked for the value as it is, as Python and JSON write it and as a web
address holds it, so the email's text showed the secret in the editor and kept it in the run history.

Through Run now in the real editor and through `taskloom run`, with the tests' own credential store and a mail server of
this computer."""

import gc
import html
import http.server
import os
import threading
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskloom.config import Home  # noqa: E402
from tests.table_stylizer_output import python_table, stylizer  # noqa: E402
from tests.test_credentials_sinks import NOT_SCANNED, email_text, table_cells  # noqa: E402
from tests.test_data_preview_html import (PAGE, SOURCE, buttons, copied, flow_of, look_at, page_of, press,  # noqa: E402
                                          python, ran, reads, shows, template)
from tests.test_run_history_values import look_at as look_at_run  # noqa: E402
from tests.test_run_history_values import row_of  # noqa: E402

PIECES = ("Plumtree7", "Harbour3", "Riverside9")  # (none of them can occur by chance)
SECRET = "{}<Kv&{}\"Lq'{}".format(*PIECES)


def holds(text: str) -> list[str]:
    """The pieces of the secret that `text` holds, however HTML writes the characters between them."""
    return [piece for piece in PIECES if piece in text]


def files_holding(folder: Path) -> dict[str, list[str]]:
    """The files under `folder` (the Taskloom home with its run history, the runs' files, the flow) that hold a piece of
    the secret, a table's in its cells too; the tests' credential store itself left out."""
    gc.collect()  # (as test_credentials_sinks.stored_with: a history.db this process no longer uses is closed first)
    found = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.name not in NOT_SCANNED):
        text = path.read_bytes().decode("utf-8", "replace")
        if path.suffix == ".parquet":
            text += "\n".join(table_cells(path))
        if held := holds(text):
            found[str(path.relative_to(folder))] = held
    return found


def shown_of(win, qtbot, tab, blocks) -> dict[str, str]:
    """{where: what it shows} of what each of `blocks` gave in the last run: Data preview (a page also as its code) and
    Run history; and the Log of each, together."""
    seen, log, run = {}, "", tab.runs[-1].run_id
    for block in blocks:
        look_at(win, qtbot, tab, block)
        seen[f"Data preview, {block}"] = reads(win)
        log += win.log.text.toPlainText()  # (the block's own messages, while it is selected)
        for name in sorted({PAGE, SOURCE} & set(buttons(win))):
            press(win, name)
            seen[f"Data preview, {block}, {name}"] = reads(win) + (page_of(win).toHtml() if name == PAGE else "")
        look_at_run(win, qtbot, tab, block, run)
        seen[f"Run history, {block}"] = str(row_of(win, run))
    return {**seen, "the Log": log}


@pytest.fixture
def repeats():
    """The address of a web server of this computer whose answer is a page that shows the text it was sent, as a page
    about an error does."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            sent = self.rfile.read(int(self.headers["Content-Length"])).decode()
            page = f"<html><body><p>You sent: {html.escape(sent)}</p></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/orders"
    server.shutdown()
    server.server_close()


@pytest.mark.invariant("CR-5")
def test_a_secret_in_an_email_is_hidden_everywhere_in_the_editor_and_the_email_has_it(smtp, win, qtbot, tmp_path):
    """You put a stored password into an HTML Template with {{secret:SHOP.token}} and through a Python block's secret(),
    and into a Table Stylizer's table. Data preview (the page and its code), the Log of a block that prints the email,
    the Inputs, Outputs and Error of Run history, the error of a block that fails with the email in its message, and
    every file Taskloom keeps have *** in its place; the email that goes out has the password itself."""
    Home(win.home.root).set_secret("SHOP.token", SECRET)
    tab = ran(win, qtbot, flow_of(tmp_path / "email.yaml", {
        "reads": python("key = secret('SHOP.token')", gives=["key"]),
        "mail": template('<p>One: {{secret:SHOP.token}}</p><p title="{{key}}">Two: {{key}}</p>', key="reads.key"),
        "data": python_table("table = pl.DataFrame({'key': [secret('SHOP.token')]})"), "styled": stylizer(),
        "sends": {"type": "email.send", "config": {"connection": "mailer", "to": ["ana@example.com"],
                                                   "subject": "Keys"}},
        "prints": python("print(mail)\nagain = mail", ["mail"], ["again"]),
        "fails": python("raise ValueError(f'the server refused {mail}')", ["mail"])},
        ["reads.key -> mail.data", "data.table -> styled.table", "mail.html -> sends.body", "mail.html -> prints.mail",
         "mail.html -> fails.mail"]), ends="failed")

    [message] = smtp.messages
    assert html.unescape(message.get_body(("html",)).get_content()).count(SECRET) == 3

    seen = shown_of(win, qtbot, tab, ("reads", "mail", "styled", "prints", "fails"))
    assert {where: held for where, text in seen.items() if (held := holds(text))} == {}
    assert files_holding(tmp_path) == {}
    del seen["Run history, styled"]  # (the column shows the beginning of the text only, before the first cell)
    assert [where for where, text in seen.items() if "***" not in text] == []  # (each says that something was there)

    look_at(win, qtbot, tab, "mail")
    assert (shows(win), reads(win)) == (PAGE, "One: ***\nTwo: ***")
    press(win, SOURCE)
    assert copied(win) == '<p>One: ***</p><p title="***">Two: ***</p>'


@pytest.mark.invariant("CR-5")
def test_a_secret_is_hidden_in_every_form_that_html_gives_it(env, smtp):
    """In `taskloom run` a Python block writes the password that Ask User took from the credential store into HTML as
    Python's html.escape does, with and without the quotes, as a web page's template does (&#34; and &#39;), as XML does
    (&apos;) and as an attribute between double quotes has it; and an HTML Template puts it in. What the block prints
    and gives, an error with all of them in it, the files Taskloom keeps and the email about the failed run have *** in
    the place of each, also where the results are shown as Python or JSON writes them (a quote as \\")."""
    env.set_secret("SHOP.token", SECRET)
    (env.home / "settings.yaml").write_text("notify_email: me@example.com\nsmtp_connection: mailer\n")
    writes = r"""
import html
from xml.sax.saxutils import escape
forms = {
    "all": html.escape(key),
    "no_quotes": html.escape(key, quote=False),
    "numbers": escape(key, {'"': "&#34;", "'": "&#39;"}),
    "names": escape(key, {'"': "&quot;", "'": "&apos;"}),
    "attribute": escape(key, {'"': "&quot;"}),
    "template": str(mail),
}
for name, text in forms.items():
    print(f"{name}: {text} is the key")
"""
    names = ["all", "no_quotes", "numbers", "names", "attribute", "template"]
    flow = flow_of(env.root / "forms.yaml", {
        "asks": {"type": "logic.ask_user", "config": {"prompt": "Key?", "kind": "password", "secret": "SHOP.token"}},
        "mail": template("{{key}}", key="asks.answer"), "writes": python(writes, ["key", "mail"], ["forms"]),
        "fails": python("raise ValueError('refused: ' + ' '.join(forms.values()))", ["forms"])},
        ["asks.answer -> mail.data", "asks.answer -> writes.key", "mail.html -> writes.mail",
         "writes.forms -> fails.forms"])
    result = env.taskloom("run", flow, "--notify")
    said = result.stdout + result.stderr
    assert env.last_run()[1] == "failed", said

    shown = [line for line in said.splitlines() if " is the key" in line]
    assert [name for name in names if not any(f"{name}: *** is the key" in line for line in shown)] == [], shown
    assert holds(said) == []
    [message] = smtp.messages
    assert "refused: *** *** *** *** *** ***" in html.unescape(email_text(message)), email_text(message)
    assert holds(email_text(message)) == []
    assert files_holding(env.root) == {}


@pytest.mark.invariant("CR-5")
def test_a_secret_written_again_in_html_or_json_is_hidden_everywhere_in_the_editor(win, qtbot, tmp_path, repeats):
    """A page's text that goes into a page as words is written in HTML again (&lt; as &amp;lt;), and so is a dict that
    HTML Template shows (a quote is \\&#x27; there) and the text that a web server's page repeats; a list of JSON texts
    that is printed has a quote as \\\\". In each, Data preview, Run history, the Log and every file Taskloom keeps have
    *** in the secret's place."""
    Home(win.home.root).set_secret("SHOP.token", SECRET)
    blocks = {
        "mail": template("<p>Key: {{secret:SHOP.token}}</p>"), "words": python("text = str(mail)", ["mail"], ["text"]),
        "again": template("<p>It said: {{said}}</p>", said="words.text"),
        "values": python("found = {'key': secret('SHOP.token')}", gives=["found"]),
        "lists": template("<p>Found: {{found}}</p>", found="values.found"),
        "json": python("import json\nkept = [json.dumps({'key': secret('SHOP.token')})]\nprint(kept)", gives=["kept"]),
        "asks": {"type": "servers.api_request", "config": {"method": "POST", "url": repeats}},
        "tells": template("<p>It answered: {{page}}</p>", page="asks.response")}
    tab = ran(win, qtbot, flow_of(tmp_path / "again.yaml", blocks, [
        "mail.html -> words.mail", "words.text -> again.data", "values.found -> lists.data", "words.text -> asks.body",
        "asks.response -> tells.data"]))
    seen = shown_of(win, qtbot, tab, blocks)
    assert {where: held for where, text in seen.items() if (held := holds(text))} == {}
    assert files_holding(tmp_path) == {}
    del seen["Run history, tells"]  # (the column shows the beginning of the text only)
    assert [where for where, text in seen.items() if "***" not in text] == []  # (each says that something was there)
