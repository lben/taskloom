"""Sending email over SMTP, and run notifications.

An SMTP connection (`kind: smtp`) has host, port, security (none | starttls | ssl),
optional username/password, and sender (the From address).
"""

from __future__ import annotations

import html
import mimetypes
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

import polars as pl

from . import failkind
from .report import Html, email_document, html_table

# Not in Python's own table: without it, Windows (without Office) sends Excel files as unknown data.
mimetypes.add_type("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx")


def _addresses(value) -> list[str]:
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    return [a.strip() for item in items for a in re.split(r"[;,]", str(item)) if a.strip()]


def build_message(sender: str, to, subject: str, body: Html, attachments=(), cc=()) -> EmailMessage:
    """An HTML email with a plain-text fallback, inline images (cid:) and attachments."""
    if not _addresses(to):
        raise ValueError("no recipients (set 'to', or notify_email in settings)")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, ", ".join(_addresses(to)), subject
    if _addresses(cc):
        msg["Cc"] = ", ".join(_addresses(cc))
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid()
    document = email_document(body.html)
    visible = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", "", body.html)
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</(p|tr|h\d|div|li)>", "\n", visible))
    msg.set_content(html.unescape(re.sub(r"[ \t]+", " ", text)).strip() + "\n")
    msg.add_alternative(document, subtype="html")
    html_part = msg.get_payload()[1]
    for cid, path in body.images.items():
        html_part.add_related(Path(path).read_bytes(), "image", "png", cid=f"<{cid}>",
                              disposition="inline", filename=Path(path).name)
    for path in attachments:
        path = Path(path)
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    return msg


def security_of(conn: dict) -> str:
    """none, starttls or ssl; anything else is refused rather than sending in plain text."""
    value = conn.get("security") or "none"
    if value not in ("none", "starttls", "ssl"):
        raise ValueError(f"SMTP connection security must be none, starttls or ssl, not '{value}'")
    return value


class _Watched:
    """An SMTP connection that sees the message go: `sending` (if set) is called just before MAIL FROM, the first
    command of the message (`began`), and `ended` is set once its body went to its end (the line with a lone ".")."""
    sending = None
    began = ended = False

    def mail(self, *args, **kwargs):
        if self.sending:
            self.sending()
        self.began = True
        return super().mail(*args, **kwargs)

    def send(self, s):
        super().send(s)
        if self.began and isinstance(s, bytes) and s.endswith(b"\r\n.\r\n"):
            self.ended = True


class _Smtp(_Watched, smtplib.SMTP):
    pass


class _SmtpSsl(_Watched, smtplib.SMTP_SSL):
    pass


def send(conn: dict, msg: EmailMessage, timeout: float = 60, sending=None) -> dict:
    """Send the message; returns {address: (code, reply)} of the recipients the server refused. `sending` (if given)
    is called just before the message starts going (MAIL FROM, after the login). Its errors are marked (failkind): a
    missing setting or a refused login can never work; any other before the message started came before anything
    was sent; the server refusing it (the sender, every recipient, DATA, or its answer at the end of the message), or
    the connection failing before the message went to its end, did nothing. Only with no answer after its end may it
    have been sent. Once the server accepted it, a failed goodbye (QUIT, closing) is no failure."""
    for key in ("host", "sender"):
        if not conn.get(key):
            raise failkind.mark(ValueError(f"SMTP connection needs '{key}'"), failkind.NEVER, failkind.MISSING)
    security = security_of(conn)
    port = int(conn.get("port") or {"ssl": 465, "starttls": 587}.get(security, 25))
    server = refused = None
    try:
        if security == "ssl":
            server = _SmtpSsl(conn["host"], port, timeout=timeout, context=ssl.create_default_context())
        else:
            server = _Smtp(conn["host"], port, timeout=timeout)
        server.sending = sending
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if conn.get("username"):
                server.login(conn["username"], conn.get("password") or "")
            refused = server.send_message(msg)  # raises when it refuses every recipient
        return refused
    except smtplib.SMTPAuthenticationError as e:
        raise failkind.mark(e, failkind.NEVER, "a wrong password or a locked account")
    except Exception as e:
        if refused is not None:  # accepted: only the goodbye failed
            return refused
        if server and server.began and (not server.ended or isinstance(e, smtplib.SMTPResponseException)):
            failkind.mark(e, failkind.LATER, outcome=failkind.NOTHING_DONE)
        raise


# --- notifications ---------------------------------------------------------------------

def notify_settings(home, flow_notify: dict | None) -> tuple[list[str], list[str], str | None]:
    """(events, recipients, smtp connection name) for a flow: its notify: section over the settings."""
    settings = home.settings()
    flow_notify = flow_notify or {}
    events = flow_notify.get("when", settings["notify_on"])
    to = _addresses(flow_notify.get("to") or settings["notify_email"])
    return [events] if isinstance(events, str) else list(events), to, settings["smtp_connection"]  # one, or a list


def send_notice(home, flow_notify, event: str, subject: str, body: Html) -> bool:
    """Email the people to notify about this event, if the flow/settings ask for it."""
    events, to, conn_name = notify_settings(home, flow_notify)
    if event not in events or not to or not conn_name:
        return False
    connections = home.connections()
    if conn_name not in connections:
        raise ValueError(f"no connection named '{conn_name}' in connections.yaml")
    conn = home.resolve_secrets(connections[conn_name])
    send(conn, build_message(conn["sender"], to, subject, body))
    return True


def run_summary(history, run_id: int, look: dict | None = None) -> Html:
    """A run notice's body: the run, its blocks in a table (in the Table look in Settings, `look`), its last errors."""
    run, blocks, logs = history.run(run_id), history.blocks(run_id), history.logs(run_id)
    color = {"success": "#1f8a4c", "failed": "#c0392b"}.get(run["status"], "#5f6d7c")
    rows = pl.DataFrame(
        {"block": list(blocks), "status": [b["status"] for b in blocks.values()],
         "attempts": [b["attempts"] for b in blocks.values()],
         "result": [(b["error"] or b["summary"] or "")[:300] for b in blocks.values()]},
        schema={"block": pl.String, "status": pl.String, "attempts": pl.Int64, "result": pl.String})
    errors = [entry for entry in logs if entry["level"] == "ERROR"][-3:]
    error_html = "".join(
        f'<pre style="font-family:Consolas,monospace;font-size:12px;background:#f3f6f9;padding:8px;'
        f'white-space:pre-wrap;">{html.escape(e["message"][:3000])}</pre>' for e in errors)
    return Html(
        f'<p style="font-size:16px;margin:0 0 4px;"><b>{html.escape(run["flow"])}</b> '
        f'<span style="color:{color};font-weight:bold;">{run["status"]}</span></p>'
        f'<p style="color:#5f6d7c;margin:0 0 12px;">Run #{run_id} · started {run["started"][:19].replace("T", " ")}'
        f' · parameters {html.escape(run["params"])}</p>{html_table(rows, look=look)}{error_html}')
