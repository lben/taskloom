"""TS-12, the look import (stage 8b, release 0.47.0): how it reads a .css, .html, .eml or .msg file, which tables it
offers, and what it takes of a table's look and lists as not taken, word for word as Properties and the Table look
window show them.

Driven through look_import.read, look and rtf_to_html, the calls the Stylizer's import makes (look(reference, which))
and the Table look's (look(reference, which, no_columns=True)) (taskloom/editor/stylizer.py); the editor's own tests
drive those by clicks (tests/test_table_stylizer_import.py, tests/test_table_look.py). Each table below holds
made-up references and the exact result a user reads: a refusal's message and its list, the "Which table?" list (each
table by its first row's texts), the settings the import writes, "Taken: …" and each line of "Not taken:"
(what – why).
The .msg files are made by tests/table_stylizer_msg.py."""

import codecs
import time
from pathlib import Path

import pytest

from taskloom import look_import
from tests.table_stylizer_msg import compound_file, plain_rtf, write_msg

# The words of "Not taken:" a user reads.
OUTLOOK = "classic Outlook does not show it"
NOT_A_LOOK = "not one of the looks a table here can have"
# A value no browser reads (TS-22): it draws as if it were not there, and Not taken says how to write it.
IGNORED_SIZE = "a browser ignores it: write a length of 0 or more, as font-size: 12px"
FETCHED = "never fetched: only files beside the reference are read"
PICTURE = "a picture is not a look a table here can have"
CID = "a picture inside the email is not a look"
HOVER = "Outlook shows no hover, focus or text added before or after"
NO_COLUMNS = "it applies to some columns only, and this page has no columns"
WIDE = "a table here is as wide as its text or as the email"
AROUND = "a border around the table alone is not taken: its cells' borders are"
NO_ROWS = "the table has no body rows"


def column(what: str) -> str:
    return f"a column's {what} is not guessed: set it on the column"


def one_cell(what: str) -> str:
    return f"one row's or cell's {what} is not guessed"


ROWS = (("Ingest", "1240"), ("Billing", "860"), ("Search", "2315"), ("Reports", "97"))


def table(attrs: str = ' class="report"', head=("Team", "Runs"), rows=ROWS, th="<th>{}</th>", td="<td>{}</td>",
          before: str = "", after: str = "") -> str:
    """A table: a header row of `head` in a thead, the rows in a tbody, each cell written as `th` or `td` says (one
    for all, or one per column); `before` and `after` the thead and the tbody."""
    th, td = ((t,) * len(head) if isinstance(t, str) else t for t in (th, td))  # (or one per column)
    header = "".join(t.format(h) for t, h in zip(th, head))
    body = "".join("<tr>" + "".join(t.format(v) for t, v in zip(td, row)) + "</tr>" for row in rows)
    return f"<table{attrs}>{before}<thead><tr>{header}</tr></thead><tbody>{body}</tbody>{after}</table>"


def page(style: str, body: str, head: str = '<meta charset="utf-8">') -> str:
    """A page whose cells share their borders unless `style` says otherwise: a table that says nothing of the space
    between its cells has a browser's 2 px, taken too (TS-22, tests/test_table_stylizer_import_spacing.py)."""
    style = f"table {{ border-collapse: collapse }}\n{style}"
    return (f"<!DOCTYPE html>\n<html><head>{head}<title>Weekly numbers</title><style>\n{style}\n</style></head>\n"
            f"<body><p>Hello team, this week's numbers:</p>\n{body}\n</body></html>\n")


def late_charset() -> bytes:
    """A UTF-8 page naming no charset at its start, whose text names cp1251 too late to be read: the name's last
    letter is its 4097th byte, and only a page's first 4096 bytes are looked at for its charset."""
    before, after = page('th { font-family: "Шрифт", Arial; color: #ffffff }', table() + "<p>@</p>",
                         head="").split("@")
    named = '@charset "cp1251"'
    notes = ("Notes " * 1000)[:4096 - len(before.encode("utf-8")) - named.index("1\"")]
    return (before + notes + named + after).encode("utf-8")


def reference(tmp_path: Path, name: str, content) -> Path:
    """A made-up reference in its own folder: `content` text (UTF-8), bytes, or a function writing the file."""
    path = tmp_path / "refs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if callable(content):
        content(path)
    else:
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


# --- a file nothing is imported from ----------------------------------------------------------------------------------

def folder(path: Path):
    path.mkdir()


def broken_msg(path: Path):
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(2040))  # an Outlook message's first bytes, then none


REMOTE = ('<link rel="stylesheet" href="https://example.com/mail.css">'
          '<link rel="icon" href="https://example.com/i.ico"><link href="//example.com/print.css">')

REFUSED = [
    ("notes.txt", "Hello team", "only a .css, .html, .eml or .msg file can be imported.", {}),
    ("folder.html", folder, "it cannot be read ({strerror}).", {}),
    ("letter.html", page("p { color: #333333 }", "<p>No numbers this week.</p>", head=REMOTE), "it has no table.",
     {"https://example.com/mail.css": FETCHED}),
    ("bare.html", page("p { color: #333333 }", table(' border="1"')),
     "nothing in it is a look a table here can have.", {"border=1 on table": NOT_A_LOOK}),
    ("broken.msg", broken_msg, "it cannot be read as an Outlook message ({olefile}).", {}),
    ("rtf.msg", lambda p: write_msg(p, rtf=plain_rtf("Hello team, the numbers are attached.")),
     "its body is RTF with no HTML in it.", {}),
    ("text.msg", lambda p: write_msg(p, text="Hello team, the numbers are attached."),
     "its body is text with no HTML in it.", {}),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, why, not_taken", REFUSED, ids=[r[0] for r in REFUSED])
def test_a_file_nothing_is_imported_from_says_why_naming_it(tmp_path, name, content, why, not_taken):
    """A file of another kind, one that cannot be read, a page with no table or nothing a table here can have, and an
    Outlook message that is damaged or has no HTML body: the import says why, naming the file, and lists what it did
    not take (a stylesheet on the web; a table's border attribute)."""
    path = reference(tmp_path, name, content)
    with pytest.raises(look_import.Refused) as refused:
        look_import.look(look_import.read(path), 0)
    message = str(refused.value)
    if "{strerror}" in why:  # (the system's own words: "Is a directory", or "Permission denied" on Windows)
        with pytest.raises(OSError) as error:
            path.read_bytes()
        why = why.format(strerror=error.value.strerror)
    if "{olefile}" in why:  # (olefile's own words for the damage, between the brackets)
        start, end = why.split("{olefile}")
        assert message.startswith(f"Nothing imported from {name}: {start}") and message.endswith(end), message
        assert len(message) > len(f"Nothing imported from {name}: {start}{end}"), message
    else:
        assert message == f"Nothing imported from {name}: {why}"
    assert refused.value.not_taken == not_taken


# --- the tables a file offers -----------------------------------------------------------------------------------------

def html_text_msg(path: Path):
    """An Outlook message whose HTML body is kept as text (PR_HTML as Unicode), a letter of it damaged."""
    html = page("th { color: #ffffff }", table(head=("Caf\ud800", "Runs")))
    path.write_bytes(compound_file({"__substg1.0_1013001F": html.encode("utf-16-le", "surrogatepass")}))


def eml_unknown_charset(path: Path):
    """An email whose HTML part names a charset no one knows; its page says UTF-8."""
    html = page("th { color: #ffffff }", table(head=("Café", "Runs")))
    path.write_bytes(b"From: reports@example.com\nTo: team@example.com\nSubject: Weekly numbers\nMIME-Version: 1.0\n"
                     b'Content-Type: text/html; charset="x-made-up"\nContent-Transfer-Encoding: 8bit\n\n'
                     + html.encode("utf-8"))


def rows(n: int, first: int = 1) -> tuple:
    return tuple((f"Team {i}", str(i * 10)) for i in range(first, first + n))


NESTED_ROW = ("<tr><td>Team 11<table><tbody><tr><td>inner<table><tbody><tr><td>deeper</td></tr></tbody></table>"
              "</td></tr></tbody></table></td><td>110</td></tr>")
SALES = table(' class="sales"', head=("Region", "Sales"), rows=(("North", "12"), ("South", "7")))
CAFE = page("th { color: #ffffff }", table(head=("Café", "Runs")))
NO_META = page("th { color: #ffffff }", table(head=("Café", "Runs")), head="")
LAYOUT = ('<table role=presentation><tr><td>Logo</td></tr></table><table role="none"><tr><td>Week 49</td></tr></table>'
          '<table ROLE="Presentation"><tr><td>Banner</td></tr></table><table></table>'
          f'<table width=600><tr><td>{table(" class=report")}</td></tr></table>')

OFFERED = [
    ("two.html", page("th { color: #ffffff }", table() + SALES), ["Table 1: Team · Runs", "Table 2: Region · Sales"]),
    ("no-texts.html", page("td { color: #333333 }", "<table><tr><td></td><td> </td></tr><tr><td>a</td><td>b</td></tr>"
                                                     "</table>"), ["Table 1: no texts in its first row"]),
    ("bare-tags.html", "<table><tr><th>Team<th>Runs<tr><td>Ingest<td>1240<tr><td>Billing<td>860</table>",
     ["Table 1: Team · Runs"]),
    ("bare-tags-then-a-table.html", "<table><tr><th>Team<th>Runs<tr><td>Ingest<td>1240<tr><td>Billing<td>860</table>"
                                    f"<p>And by region:</p>{SALES}",
     ["Table 1: Team · Runs", "Table 2: Region · Sales"]),
    ("layout.html", page("th { color: #ffffff }", LAYOUT), ["Table 1: Team · Runs"]),
    ("presentation-only.html", page("td { color: #333333 }", '<table role="presentation"><tr><td>Logo</td>'
                                                              "<td>Week 49</td></tr></table>"),
     ["Table 1: Logo · Week 49"]),
    ("styles.html", '<html><head><STYLE>th { color: #ffffff }</STYLE><style>td { color: #333333 }</style></head>'
                    f'<body>{table()}<style>td {{ padding: 4px }}', ["Table 1: Team · Runs"]),
    ("columns.html", page("th { color: #ffffff }", table(before='<colgroup span="2" width="80"/><col width="80">'
                                                               '<colgroup width="120" / >')),
     ["Table 1: Team · Runs"]),
    ("link-no-href.html", page("th { color: #ffffff }", table(), head='<link rel="stylesheet">'),
     ["Table 1: Team · Runs"]),
    ("long-tbody.html", page("th { color: #ffffff }", table(rows=rows(12)) + SALES),
     ["Table 1: Team · Runs", "Table 2: Region · Sales"]),
    ("long-table.html", page("th { color: #ffffff }", "<table><tr><th>Team</th><th>Runs</th></tr>"
                             + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows(12)) + "</table>"
                             + SALES), ["Table 1: Team · Runs", "Table 2: Region · Sales"]),
    ("utf-16-le.html", codecs.BOM_UTF16_LE + CAFE.encode("utf-16-le"), ["Table 1: Café · Runs"]),
    ("utf-16-be.html", codecs.BOM_UTF16_BE + CAFE.encode("utf-16-be"), ["Table 1: Café · Runs"]),
    ("utf-8-bom.html", codecs.BOM_UTF8 + CAFE.replace("Café", "Caf#").encode("utf-8").replace(b"#", b"\xff"),
     ["Table 1: Caf� · Runs"]),
    ("cyrillic.html", page("th { color: #ffffff }", table(head=("Итог", "Runs")),
                           head='<meta charset="windows-1251">').encode("cp1251"), ["Table 1: Итог · Runs"]),
    ("no-meta.html", NO_META.encode("utf-8"), ["Table 1: Café · Runs"]),
    ("windows.html", NO_META.replace("Runs", "Runs#").encode("cp1252").replace(b"#", b"\x81"),
     ["Table 1: Café · Runs�"]),
    ("unknown-charset.eml", eml_unknown_charset, ["Table 1: Café · Runs"]),
    ("html-text.msg", html_text_msg, ["Table 1: Caf� · Runs"]),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, tables", OFFERED, ids=[o[0] for o in OFFERED])
def test_the_tables_a_file_offers_are_its_data_tables_by_their_first_rows_texts(tmp_path, name, content, tables):
    """"Which table?" lists each data table by its first row's texts, letters read as the file says (its byte-order
    mark, <meta> charset, else UTF-8, else Windows' own), a letter that cannot be read shown as �: not a table that
    lays out the page around another one, an empty one or one marked role presentation or none (unless all are);
    from pages HTML allows: end tags left out (a table ending at its </table>, the next table its own), attributes
    not in quotes, <STYLE>, a <style> left open, <col> and <colgroup/>, a stylesheet <link> with no href; past a
    part's first 10 rows, a page still read to its end."""
    assert look_import.read(reference(tmp_path, name, content)).tables == tables


# --- an Outlook message's RTF -----------------------------------------------------------------------------------------

RTF = [
    (rb"{\rtf1\ansi\fromhtml1 Caf\'e9}", "Café"),
    (rb"{\rtf1 \u8364?abc}", "€abc"),
    (rb"{\rtf1\ansi\ansicpg932 \'82\'a0}", "あ"),
    (rb"{\rtf1 \'81abc}", "�abc"),
    (rb"{\rtf1 \'e9\'81", "é�"),
    (rb"{\rtf1\ansi\fromhtml1 \htmlrtf {\*\htmltag84 <p>}hidden\'e9\u8364?\htmlrtf0 shown}", "<p>shown"),
    (rb"{\rtf1{\fonttbl{\f0 Arial;}}{\*\generator Made up;}Text}", "Text"),
    (rb"{\rtf1\ansi\ansicpg99999 Caf\'e9}", "Café"),
    (rb"{\rtf1 \uc2\u12354\'41\'42\'43}", "あC"),
    (rb"{\rtf1 \u-10179?\u-8704?}", "\U0001f600"),
    (rb"{\rtf1 \u-10240?x}", "�x"),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("rtf, html", RTF, ids=[r[1].encode("ascii", "backslashreplace").decode() for r in RTF])
def test_the_html_an_outlook_message_keeps_in_rtf_is_read_letter_for_letter(rtf, html):
    """The HTML a .msg keeps inside RTF: the text of its {\\*\\htmltag} groups, also within \\htmlrtf, and its text
    outside \\htmlrtf; no font table or other RTF destination; letters as \\'xx in the code page \\ansicpg names
    (Windows' own when none or one not known), as \\uN with the \\ucN letters after it skipped (1 unless said), and
    as two \\uN halves of one letter; a letter that cannot be read shown as �, never an error."""
    assert look_import.rtf_to_html(rtf) == html


# --- the look of a table ----------------------------------------------------------------------------------------------

NUMBERS = ("<td>{}</td>", '<td class="amount">{}</td>')  # (a column of amounts)
FOOT = ('<tfoot><tr><td style="background-image: url(logo.png)">Total</td>'
        '<td style="background: url(HTTP://EXAMPLE.COM/B.PNG)">4512</td></tr></tfoot>')
SPANS = ('<td valign="top"><span class="code"></span><span class="name">{}</span></td>',
         "<td><b>{}</b></td>")
HEADS = ("<table><tr><th>Team</th><th>Runs</th></tr><tr><td>Ingest</td><td>1240</td></tr>"
         "<tr><td>Billing</td><td>860</td></tr></table>",
         "<table><tr><td>Team</td><td>Runs</td></tr><tr><td>Ingest</td><td>1240</td></tr>"
         "<tr><td>Billing</td><td>860</td></tr></table>",
         "<table><thead><tr><td>Team</td><td>Runs</td></tr></thead><tbody><tr><td>Ingest</td><td>1240</td></tr>"
         "<tr><td>Billing</td><td>860</td></tr></tbody></table>",
         "<table><thead><tr><th>Team</th><th>Runs</th></tr><tr><th>Week</th><th>49</th></tr></thead>"
         "<tbody><tr><td>Ingest</td><td>1240</td></tr><tr><td>Billing</td><td>860</td></tr></tbody></table>")
LONG = ('<table class="report"><thead><tr><th>Team</th><th>Runs</th></tr></thead><tbody>'
        + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows(10)) + NESTED_ROW
        + '<tr><td>Team 12</td><td>120</td></tr></tbody><tbody><tr><td class="late">Late</td><td>1</td></tr></tbody>'
        "</table>")
ALIKE = (table(rows=rows(14), td='<td style="color: #333333">{}</td>')  # (every row's cells styled alike, then a line)
         + '\n<p style="color: #888888">Sent each Monday</p>')
FOOTER_FIRST = ("<table><tfoot><tr><td>Total</td><td>4512</td></tr></tfoot><tbody><tr><th>Team</th><th>Runs</th></tr>"
                + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in ROWS) + "</tbody></table>")  # (as HTML 4)
MAIL = ('<div class="mail"><div class="content"><p>Hi</p>'
        + table(' class="report" id="main"', th='<th data-tl="0">{}</th>', td='<td data-tl="0">{}</td>')
        + '<p style="box-shadow: 0 0 2px #999999">Thanks</p></div></div>')

LOOK = [
    ("fit-centred.html", page("table.report { width: auto; margin: 0 auto; border: 1px solid #000000; "
                              "border-collapse: collapse }\nth { color: #fff; background: #1f4e79; "
                              "font-weight: normal }\nth, td { border: none }\ntd { padding: 4px }", table()),
     0, False),
    ("attributes.html", page("table.Xreport { width: 600px; border: none }\nth { color: #ffffff }",
                             table(' class=Xreport align=center border=1 cellspacing="2"')), 0, False),
    ("not-looks.html", page("table.report { border-style: hidden }\nth { background-image: url(cid:logo@example.com); "
                            "box-shadow: 0 0 2px #999999; width: 120px; color: #ffffff }\n"
                            "td { white-space: nowrap; border-radius: 4px; "
                            "background-image: linear-gradient(#ffffff, #eeeeee); width: 80px }\n"
                            "td.amount { background-image: url(https://example.com/a.png) }",
                            table(' class="report" border cellspacing="0"', td=NUMBERS, after=FOOT,
                                  before='<colgroup width="120"><col width="80"></colgroup>')), 0, False),
    ("font-sizes.html", page("table.report { font-size: big }\ntbody { font-size: 20px }\n"
                             "th { font-size: 1.25em; background-color: rainbow }\n"
                             "td { font-size: 1.5em; line-height: 1.5 }", table()), 0, False),
    ("inside-cells.html", page("td > span.name { font-weight: bold }\nth { color: #ffffff }",
                               '<div style="vertical-align: bottom; color: #444444">' + table(td=SPANS) + "</div>"),
     0, False),
    ("borders.html", page("th { color: #1f4e79; border: 1px solid currentcolor }\n"
                          "td { font-size: 20px; border-bottom: 0.05em solid #000000; border-top-style: solid; "
                          "border-right-width: 2px; border-left-color: #ff0000 }", table()), 0, False),
    ("three-sides.html", page("td { border-top: 1px solid #000000; border-right: 1px solid #000000; "
                              "border-bottom: 1px solid #000000 }\nth { color: #ffffff }", table()), 0, False),
    ("stripes.html", page("th { background-color: #1f4e79; font-size: huge }\n"
                          "tbody tr:nth-child(odd) td { background-color: #ffffff }\n"
                          "tbody tr:nth-child(even) td { background-color: #f2f2f2 }\n"
                          "td { color: inherit; padding: big }\ntd.amount { color: #c00000 }",
                          table(td=NUMBERS, rows=ROWS[:3], after='<tfoot><tr><td>Total</td><td class="amount">4415'
                                                                 "</td></tr></tfoot>")), 0, False),
    ("columns.html", page("th.num, td.amount { text-align: right }\nth.num { font-style: italic }\n"
                          "td.amount { background-color: #ffff00 }\nth { color: #ffffff }",
                          table(th=("<th>{}</th>", '<th class="num">{}</th>'), td=NUMBERS)),
     0, False),
    ("columns-page.html", page("th.num, td.amount { text-align: right }\nth.num { font-style: italic }\n"
                               "td.amount { background-color: #ffff00 }\n"
                               "th { color: #ffffff }",
                               table(th=("<th>{}</th>", '<th class="num">{}</th>'), td=NUMBERS)), 0, True),
    ("hover.html", page("td:hover { background-color: #eeeeee }\nth { color: #ffffff }", table()), 0, False),
    *((f"heads-{n}.html", page("th { color: #ffffff; background-color: #1f4e79 }\ntd { color: #333333 }",
                               "".join(HEADS)), n, False) for n in range(4)),
    ("footer-first.html", page("th { color: #ffffff }\ntd { padding: 4px }\ntfoot td { font-weight: bold }",
                               FOOTER_FIRST), 0, False),
    ("holders.html", page(".mail .content th { color: #ffffff; background-color: #1f4e79 }\n"
                          "#main td { padding: 6px }", MAIL), 0, False),
    ("rows-past-ten.html", page("th { color: #ffffff }\ntd.late { box-shadow: 0 0 2px #999999 }", LONG), 0, False),
    ("rows-past-ten-alike.html", page("th { color: #ffffff }", ALIKE), 0, False),
    ("header-only.html", page("th { color: #ffffff }", "<table><tr><th>Team</th><th>Runs</th></tr></table>"), 0, False),
    ("stray-brace.html", page("th { color: #ffffff }\ntd { padding: 4px }",
                              table(td='<td style="color: #333333; {{">{}</td>')), 0, False),
    ("style-in-capitals.html", "<HTML><HEAD><STYLE>\ntable { border-collapse: collapse }\nth { color: #ffffff }\n"
     "</STYLE></HEAD><BODY>" + table() + "</BODY></HTML>", 0, False),
    ("rules-in-capitals.html", page("TH { COLOR: #ffffff }\nTD { COLOR: #333333 }",
                                    table(head=("Team", "Runs", "Week"), rows=tuple(r + ("49",) for r in rows(9)))),
     0, False),
    ("table-in-capitals.html", page("TH { COLOR: #ffffff }\nTD { COLOR: #333333 }",
                                    table(head=("Team", "Runs", "Week", "Owner", "Site"), th="<TH>{}</TH>",
                                          td="<TD>{}</TD>", rows=tuple(r + ("49", "Ana", "North") for r in rows(10)))),
     0, False),
    ("number-columns.html", page("th { color: #ffffff }\ntd:nth-child(n+2) { text-align: right }",
                                 table(head=("Team", "Runs", "Week"), rows=tuple(r + ("49",) for r in ROWS))),
     0, False),
    ("css-as-text.html", "<html><head><style>table { border-collapse: collapse } th { color: #ffffff }</style></head>"
                         "<body><p>Tip; "
                         "td { color: #ff0000 } in a stylesheet colours every cell.</p>" + table() + "</body></html>",
     0, False),
    ("mail.css", ".mail th { color: #ffffff; background-color: #1f4e79 }\ntable.report { width: 100% }\n"
                 "tr.total { font-weight: bold }\ntd.num.total { color: #c00000 }\n"
                 "th.sortable { text-decoration: underline }\n.amount { text-align: right }\n"
                 "#main td { padding: 4px }\ntable#main th { font-size: 14px }", 0, False),
    ("lists.css", ".report { width: 100% }\n.report th { color: #ffffff }\ntd.qty, td.price { text-align: right }\n"
                  "p.note { color: #555555 }", 0, False),
    ("capitals.css", ".mail TH { color: #ffffff }\nTABLE.report { width: 100% }\n#main TD { padding: 4px }", 0, False),
    ("hues.css", "th { color: hsl(400, 100%, 50%) }\ntd { color: hsl(-100deg 80% 40%) }", 0, False),
    ("body-font.css", "th { color: #ffffff }\nbody { font-family: Georgia }", 0, False),
    ("stripes.css", "th { color: #ffffff }\ntbody tr:nth-child(odd) td { background-color: #ffffff }\n"
                    "tbody tr:nth-child(even) td { background-color: #f2f2f2 }", 0, False),
    ("cyrillic.css",
     '@charset "windows-1251";\nth { font-family: "Шрифт", Arial; color: #ffffff }'.encode("cp1251"), 0, False),
    ("late-charset.html", late_charset(), 0, False),
]


def solid(width: int, colour: str = "#000000") -> dict:
    return {"width": width, "style": "solid", "color": colour}


TAKEN = {  # (the settings, what is not taken and why, the settings in words)
    "fit-centred.html": (
        {"table": {"width": "fit", "position": "center", "borders": "none"},
         "header": {"color": "#ffffff", "bold": False, "fill": "#1f4e79"},
         "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
        {"border 1px solid #000000 on table.report": AROUND},
        "Taken: whole table: width fit, position center, borders none · header row: color #ffffff, not bold, "
        "fill #1f4e79 · body: padding top 4 px, padding right 4 px, padding bottom 4 px, padding left 4 px."),
    "attributes.html": (
        {"table": {"position": "center"}, "header": {"color": "#ffffff"}},
        {"width 600px on table.Xreport": WIDE, "border=1 on table": NOT_A_LOOK},
        "Taken: whole table: position center · header row: color #ffffff."),
    "not-looks.html": (
        {"header": {"color": "#ffffff"}},
        {"width 120 on colgroup": column("width"), "width 80 on col": column("width"),
         "background-image url(cid:logo@example.com) on th": CID, "box-shadow 0 0 2px #999999 on th": OUTLOOK,
         "width 120px on th": column("width"), "white-space nowrap on td": NOT_A_LOOK,
         "border-radius 4px on td": OUTLOOK, "background-image linear-gradient(#ffffff, #eeeeee) on td": OUTLOOK,
         "width 80px on td": column("width"),
         "background-image url(https://example.com/a.png) on td.amount": FETCHED,
         "background-image url(logo.png) on a td": PICTURE,
         "background url(HTTP://EXAMPLE.COM/B.PNG) on a td": FETCHED,
         # (Chromium draws this page's bare border attribute as border="1": the same picture, 1 px black lines
         # between the body's cells, the edges hidden by border-style: hidden; listed as border=1 is)
         "border= on table": NOT_A_LOOK},
        "Taken: header row: color #ffffff."),
    "font-sizes.html": (
        {"header": {"size": 20}, "body": {"size": 30, "line_height": 45}},
        {"font-size big on table.report": IGNORED_SIZE,
         "background-color rainbow on th": "a browser ignores it: write a colour, as background-color: #f2f2f2"},
        "Taken: header row: size 20 px · body: size 30 px, line height 45 px."),
    "inside-cells.html": (
        {"header": {"color": "#ffffff"}, "body": {"color": "#444444", "bold": True}},
        {"valign top on td": column("valign")},
        "Taken: header row: color #ffffff · body: color #444444, bold."),
    "borders.html": (
        {"header": {"color": "#1f4e79", "border": solid(1, "#1f4e79")},
         "body": {"size": 20, "border_top": solid(3), "border_right": "none", "border_bottom": solid(1),
                  "border_left": "none"}},
        {},
        "Taken: header row: color #1f4e79, border 1 px solid #1f4e79 · body: size 20 px, "
        "border top 3 px solid #000000, border right none, border bottom 1 px solid #000000, border left none."),
    "three-sides.html": (
        {"header": {"color": "#ffffff"},
         "body": {"border_top": solid(1), "border_right": solid(1), "border_bottom": solid(1)}},
        {},
        "Taken: header row: color #ffffff · body: border top 1 px solid #000000, border right 1 px solid #000000, "
        "border bottom 1 px solid #000000."),
    "stripes.html": (
        {"header": {"fill": "#1f4e79"}, "body": {"fill": "#ffffff"}, "stripes": {"fill": "#f2f2f2"}},
        {"font-size huge on th": IGNORED_SIZE,
         "padding big on td": "a browser ignores it: write lengths of 0 or more, as padding: 4px",
         "color #c00000 on td.amount": column("color")},
        "Taken: header row: fill #1f4e79 · body: fill #ffffff · stripes: fill #f2f2f2."),
    "columns.html": (
        {"header": {"color": "#ffffff"}},
        {"background-color #ffff00 on td.amount": column("background-color"),
         "text-align right on th.num, td.amount": column("text-align"),
         "font-style italic on th.num": column("font-style")},
        "Taken: header row: color #ffffff."),
    "columns-page.html": (
        {"header": {"color": "#ffffff"}},
        {"background-color #ffff00 on td.amount": NO_COLUMNS, "text-align right on th.num, td.amount": NO_COLUMNS,
         "font-style italic on th.num": NO_COLUMNS},
        "Taken: header row: color #ffffff."),
    "hover.html": (
        {"header": {"color": "#ffffff"}},
        {"background-color #eeeeee on td:hover": HOVER},
        "Taken: header row: color #ffffff."),
    "heads-0.html": (
        {"header": {"color": "#ffffff", "fill": "#1f4e79"}, "body": {"color": "#333333"}},
        {},
        "Taken: header row: color #ffffff, fill #1f4e79 · body: color #333333."),
    "heads-1.html": (
        {"body": {"color": "#333333"}},
        {},
        "Taken: body: color #333333."),
    "heads-2.html": (
        {"table": {"color": "#333333"}},
        {},
        "Taken: whole table: color #333333."),
    "heads-3.html": (
        {"header": {"color": "#ffffff", "fill": "#1f4e79"}, "body": {"color": "#333333"}},
        {},
        "Taken: header row: color #ffffff, fill #1f4e79 · body: color #333333."),
    "footer-first.html": (
        {"header": {"color": "#ffffff"},
         "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
        {"font-weight bold on tfoot td": one_cell("font-weight")},
        "Taken: header row: color #ffffff · body: padding top 4 px, padding right 4 px, padding bottom 4 px, "
        "padding left 4 px."),
    "holders.html": (
        {"header": {"color": "#ffffff", "fill": "#1f4e79"},
         "body": {"padding_top": 6, "padding_right": 6, "padding_bottom": 6, "padding_left": 6}},
        {},
        "Taken: header row: color #ffffff, fill #1f4e79 · body: padding top 6 px, padding right 6 px, "
        "padding bottom 6 px, padding left 6 px."),
    "rows-past-ten.html": (
        {"header": {"color": "#ffffff"}},
        {"box-shadow 0 0 2px #999999 on td.late": OUTLOOK},
        "Taken: header row: color #ffffff."),
    "rows-past-ten-alike.html": (  # (the rows past 10 show what the first rows show; the line after is no row)
        {"header": {"color": "#ffffff"}, "body": {"color": "#333333"}},
        {},
        "Taken: header row: color #ffffff · body: color #333333."),
    "header-only.html": (
        {"header": {"color": "#ffffff"}},
        {"body": NO_ROWS, "stripes": NO_ROWS},
        "Taken: header row: color #ffffff."),
    "stray-brace.html": (
        {"header": {"color": "#ffffff"},
         "body": {"color": "#333333", "padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
        {},
        "Taken: header row: color #ffffff · body: color #333333, padding top 4 px, padding right 4 px, "
        "padding bottom 4 px, padding left 4 px."),
    "style-in-capitals.html": ({"header": {"color": "#ffffff"}}, {}, "Taken: header row: color #ffffff."),
    **dict.fromkeys(("rules-in-capitals.html", "table-in-capitals.html"), (
        {"header": {"color": "#ffffff"}, "body": {"color": "#333333"}}, {},
        "Taken: header row: color #ffffff · body: color #333333.")),
    "number-columns.html": (  # (two of its three columns: most of its body's cells)
        {"header": {"color": "#ffffff"}, "body": {"align": "right"}}, {},
        "Taken: header row: color #ffffff · body: align right."),
    "css-as-text.html": ({"header": {"color": "#ffffff"}}, {}, "Taken: header row: color #ffffff."),
    "mail.css": (
        {"table": {"width": "full"}, "header": {"size": 14, "color": "#ffffff", "fill": "#1f4e79"},
         "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
        {"text-decoration underline on th.sortable": column("text-decoration"),
         "text-align right on .amount": column("text-align"), "color #c00000 on td.num.total": column("color"),
         "font-weight bold on tr.total": one_cell("font-weight")},
        "Taken: whole table: width full · header row: size 14 px, color #ffffff, fill #1f4e79 · "
        "body: padding top 4 px, padding right 4 px, padding bottom 4 px, padding left 4 px."),
    "lists.css": (
        {"table": {"width": "full"}, "header": {"color": "#ffffff"}},
        {"text-align right on td.qty, td.price": column("text-align")},
        "Taken: whole table: width full · header row: color #ffffff."),
    "capitals.css": (
        {"table": {"width": "full"}, "header": {"color": "#ffffff"},
         "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
        {},
        "Taken: whole table: width full · header row: color #ffffff · body: padding top 4 px, padding right 4 px, "
        "padding bottom 4 px, padding left 4 px."),
    "hues.css": (  # (as hsl(40, 100%, 50%) and hsl(260, 80%, 40%): colorsys.hls_to_rgb gives the same)
        {"header": {"color": "#ffaa00"}, "body": {"color": "#4b14b8"}},
        {},
        "Taken: header row: color #ffaa00 · body: color #4b14b8."),
    "body-font.css": (  # (as a page with the same <style> gives it)
        {"table": {"font": "Georgia"}, "header": {"color": "#ffffff"}},
        {},
        "Taken: whole table: font Georgia · header row: color #ffffff."),
    "stripes.css": (  # (as stripes.html: by place, every other row's fill is the stripes', not also listed)
        {"header": {"color": "#ffffff"}, "body": {"fill": "#ffffff"}, "stripes": {"fill": "#f2f2f2"}},
        {},
        "Taken: header row: color #ffffff · body: fill #ffffff · stripes: fill #f2f2f2."),
    "cyrillic.css": (
        {"header": {"color": "#ffffff", "font": "Arial"}},
        {"font-family Шрифт": "not on every PC; Arial taken"},
        "Taken: header row: color #ffffff, font Arial."),
    "late-charset.html": (
        {"header": {"color": "#ffffff", "font": "Arial"}},
        {"font-family Шрифт": "not on every PC; Arial taken"},
        "Taken: header row: color #ffffff, font Arial."),
}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, which, no_columns", LOOK, ids=[case[0] for case in LOOK])
def test_a_tables_look_is_what_most_of_its_cells_have_and_the_rest_is_listed_with_why(tmp_path, name, content, which,
                                                                                       no_columns):
    """The table's settings as the Stylizer's import (look(reference, which)) and the Table look's (no_columns) take
    them, what they list as not taken, word for word, and "Taken: …": the table's width (fit, full) and place (centred
    by its margins or align=center); a border around the table alone, its border attribute and a width it cannot
    have, listed, its cellspacing not (its cells share their borders); pictures (in the email, beside it, on the web),
    what classic Outlook does not show, hover, and a column's width, listed; a size in em of the size around it (one
    that is not a size listed), a line height of the text's size; the text's look from what holds the table down to the
    first text in a cell, its vertical alignment from the table to the cell only; borders side by side, in the text's
    colour for currentcolor, one border for all four sides only when all four have it; the header as the thead, else a
    first row of th only (not a tfoot's row, written before the body as HTML 4 had it); stripes from the body's rows,
    not a tfoot's; what only some columns or one row have, listed (as for a page with no columns in the Table look);
    rules reaching the table through what holds it, and past a part's first 10 rows; rows past a part's first 10 styled
    as its first rows, and a line after the table, not listed; a .css's rules on a table made up for them (classes and
    ids above a cell on what holds it, a cell's class a column, a row's class a row, body's look what the cells show,
    every other row's fill by place the stripes', as on a page); a page's rule naming columns by place, taken when most
    of its body's cells show it (a page's table is the real one); a font not on every PC listed, the next one taken; a
    header row alone, its body and stripes listed; tags and selectors in capitals, on a table of any size; a style
    attribute with a stray brace; CSS written in a page's text, and a charset its text names past the page's first 4096
    bytes, not read; an hsl() hue past 360 or below 0 turned round, as a page turns it."""
    found = look_import.look(look_import.read(reference(tmp_path, name, content)), which,
                             **({"no_columns": True} if no_columns else {}))
    settings, not_taken, taken = TAKEN[name]
    assert found.settings == settings
    assert found.not_taken == not_taken
    assert found.taken == taken


# --- what only some cells, the inside of a cell, the footer or nothing has --------------------------------------------

ONE_EMPTY = (("Ingest", "1240"), ("Billing", ""), ("Search", "2315"), ("Reports", "97"))  # (one cell with no text)
NO_FILE = "it names no file"
NO_SELECTOR = "its rule has no selector, so it styles nothing"
AN_ID = "what an id alone styles is not guessed: name the table, row or cell"
SOME_CELLS = ("th { color: #ffffff }\nth.qty, th.price, th.amount { font-style: italic }\n"
              "td.qty, td.price, td.amount { text-align: right }\n"
              "tr.sub, tr.grand, tr.carry, tr.note, tr.spare { font-weight: bold }")
HEADER = "Taken: header row: color #ffffff."

UNTAKEN = [
    ("empty-cells.html", page("th { color: #ffffff }\ntd:empty { background-color: #eeeeee }\n"
                              "td:not(:empty) { color: #333333 }", table(rows=ONE_EMPTY)), False,
     {"header": {"color": "#ffffff"}, "body": {"color": "#333333"}},
     {"background-color #eeeeee on td:empty": one_cell("background-color")},
     "Taken: header row: color #ffffff · body: color #333333."),
    ("inside-cells.html", page("th { color: #ffffff }\nth div { background-color: #1f4e79 }\n"
                               "td span { background-color: #ffff00; padding: 2px; border: 1px solid #000000 }",
                               table(th="<th><div>{}</div></th>", td="<td><span>{}</span></td>")), False,
     {"header": {"color": "#ffffff"}},
     {"background-color #1f4e79 on th div": NOT_A_LOOK, "background-color #ffff00 on td span": NOT_A_LOOK,
      "padding 2px on td span": NOT_A_LOOK, "border 1px solid #000000 on td span": NOT_A_LOOK},
     HEADER),
    ("inside-cells-font.html", page("th { color: #ffffff }",
                                    table(td='<td><font bgcolor="#ffff00" color="#333333">{}</font></td>')), False,
     {"header": {"color": "#ffffff"}, "body": {"color": "#333333"}},
     {"bgcolor #ffff00 on font": NOT_A_LOOK},
     "Taken: header row: color #ffffff · body: color #333333."),
    ("font-size-word.html", page("th { color: #ffffff }\nfont { size: 3 }",
                                 table(td='<td><font size="big">{}</font></td>')), False,
     {"header": {"color": "#ffffff"}},
     {"size big on font": NOT_A_LOOK, "size 3 on font": NOT_A_LOOK},
     HEADER),
    ("cells-with-text.css", "th { color: #ffffff }\ntd:not(:empty) { background-color: #f2f2f2 }", False,
     {"header": {"color": "#ffffff"}, "body": {"fill": "#f2f2f2"}, "stripes": {"fill": "none"}},
     {},
     "Taken: header row: color #ffffff · body: fill #f2f2f2 · stripes: fill none."),
    ("some-cells.css", SOME_CELLS, False,
     {"header": {"color": "#ffffff"}},
     {"font-style italic on th.qty, th.price, th.amount": column("font-style"),
      "text-align right on td.qty, td.price, td.amount": column("text-align"),
      "font-weight bold on tr.sub, tr.grand, tr.carry, tr.note, tr.spare": one_cell("font-weight")},
     HEADER),
    ("some-cells-look.css", SOME_CELLS, True,
     {"header": {"color": "#ffffff"}},
     {"font-style italic on th.qty, th.price, th.amount": NO_COLUMNS,
      "text-align right on td.qty, td.price, td.amount": NO_COLUMNS,
      "font-weight bold on tr.sub, tr.grand, tr.carry, tr.note, tr.spare": one_cell("font-weight")},
     HEADER),
    ("third-column.css", "th { color: #ffffff }\ntd:nth-child(3) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:nth-child(3)": column("text-align")},
     HEADER),
    ("fifth-row.css", "th { color: #ffffff }\ntr:nth-child(5) td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr:nth-child(5) td": one_cell("color")},
     HEADER),
    ("empty-cells.css", "th { color: #ffffff }\ntd:empty { background-color: #eeeeee }", False,
     {"header": {"color": "#ffffff"}},
     {"background-color #eeeeee on td:empty": one_cell("background-color")},
     HEADER),
    ("first-column.css", "th { color: #ffffff }\ntd { text-align: right }\ntd:first-child { text-align: left }",
     False,
     {"header": {"color": "#ffffff"}, "body": {"align": "right"}},
     {"text-align left on td:first-child": column("text-align")},
     "Taken: header row: color #ffffff · body: align right."),
    ("column-101.css", "th { color: #ffffff }\ntd:nth-child(101) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:nth-child(101)": column("text-align")},
     HEADER),
    ("row-150.css", "th { color: #ffffff }\ntr:nth-child(150) td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr:nth-child(150) td": one_cell("color")},
     HEADER),
    ("row-class-above-cells.css", "th { color: #ffffff }\ntr.sub td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr.sub td": one_cell("color")},
     HEADER),
    ("row-class-line-height-rule.css", "th { color: #ffffff }\n"
                                       "tr.highlight td { background-color: #ffff00; mso-line-height-rule: exactly }",
     False,
     {"header": {"color": "#ffffff"}},
     {"background-color #ffff00 on tr.highlight td": one_cell("background-color")},  # (Taskloom writes the other)
     HEADER),
    ("rows-it-has-none-of.css", "th { color: #ffffff }\ntr.group th { background-color: #dddddd }\n"
                                "tr:nth-child(150) { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"background-color #dddddd on tr.group th": one_cell("background-color"),
      "color #ff0000 on tr:nth-child(150)": one_cell("color")},
     HEADER),
    ("column-101-look.css", "th { color: #ffffff }\ntd:nth-child(101) { text-align: right }", True,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:nth-child(101)": NO_COLUMNS},
     HEADER),
    ("header-and-total-row.css", "th, tr.total { font-weight: bold }", False,
     {"header": {"bold": True}},
     {"font-weight bold on th, tr.total": one_cell("font-weight")},
     "Taken: header row: bold."),
    ("header-and-fifth-column.css", "th, td:nth-child(5) { font-weight: bold }", False,
     {"header": {"bold": True}},
     {"font-weight bold on th, td:nth-child(5)": column("font-weight")},
     "Taken: header row: bold."),
    ("header-and-eleventh-row.css", "th, tr:nth-child(11) td { font-weight: bold }", False,
     {"header": {"bold": True}},
     {"font-weight bold on th, tr:nth-child(11) td": one_cell("font-weight")},
     "Taken: header row: bold."),
    ("body-and-number-headers.css", "th { color: #ffffff }\ntd, th.num { text-align: right }", False,
     {"header": {"color": "#ffffff"}, "body": {"align": "right"}},
     {"text-align right on td, th.num": column("text-align")},
     "Taken: header row: color #ffffff · body: align right."),
    ("four-number-columns.css", "th { color: #ffffff }\ntd { text-align: left }\n"
                                "td.qty, td.price, td.amount, td.tax { text-align: right }", False,
     {"header": {"color": "#ffffff"}, "body": {"align": "left"}},
     {"text-align right on td.qty, td.price, td.amount, td.tax": column("text-align")},
     "Taken: header row: color #ffffff · body: align left."),
    ("amount-negative.css", "th { color: #ffffff }\n.amount.negative { color: #c00000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #c00000 on .amount.negative": column("color")},
     HEADER),
    ("odd-rows.css", "th { color: #ffffff }\ntr:nth-child(odd) td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr:nth-child(odd) td": one_cell("color")},
     HEADER),
    ("second-column-with-text.css", "th { color: #ffffff }\ntd:nth-child(2):not(:empty) { font-weight: bold }", False,
     {"header": {"color": "#ffffff"}},
     {"font-weight bold on td:nth-child(2):not(:empty)": column("font-weight")},
     HEADER),
    ("capitals.css", "TH { COLOR: #ffffff }\nTR.total TD { FONT-WEIGHT: bold }\n"
                     "TH, TR:nth-child(5) TD { FONT-STYLE: italic }", False,
     {"header": {"color": "#ffffff", "italic": True}},
     {"font-weight bold on TR.total TD": one_cell("font-weight"),
      "font-style italic on TH, TR:nth-child(5) TD": one_cell("font-style")},
     "Taken: header row: color #ffffff, italic."),
    ("capitals-thirtieth-column.css", "TH { COLOR: #ffffff }\ntd:nth-child(30) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:nth-child(30)": column("text-align")},
     HEADER),
    ("header-and-total-row-cells.css", "th, tr.total td { font-weight: bold }", False,
     {"header": {"bold": True}},
     {"font-weight bold on th, tr.total td": one_cell("font-weight")},
     "Taken: header row: bold."),
    ("header-and-column-101.css", "th, td:nth-child(101) { font-weight: bold }", False,
     {"header": {"bold": True}},
     {"font-weight bold on th, td:nth-child(101)": column("font-weight")},
     "Taken: header row: bold."),
    ("odd-columns.css", "th { color: #ffffff }\ntd:nth-child(odd) { background-color: #f2f2f2 }", False,
     {"header": {"color": "#ffffff"}},
     {"background-color #f2f2f2 on td:nth-child(odd)": column("background-color")},
     HEADER),
    ("first-two-columns.css", "th { color: #ffffff }\ntd:nth-child(-n+2) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:nth-child(-n+2)": column("text-align")},
     HEADER),
    ("first-three-columns.css", "th { color: #ffffff }\ntd:nth-child(-n+3) { font-weight: bold }", False,
     {"header": {"color": "#ffffff"}},
     {"font-weight bold on td:nth-child(-n+3)": column("font-weight")},
     HEADER),
    ("number-column-headers.css", "th { color: #ffffff }\nth:nth-child(n+2) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on th:nth-child(n+2)": column("text-align")},
     HEADER),
    ("cells-past-the-first.css", "th { color: #ffffff }\ntr > :nth-child(n+2) { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on tr > :nth-child(n+2)": column("text-align")},
     HEADER),
    ("icon-column.css", "th { color: #ffffff }\ntd:first-child { background-image: url(icon.png) }", False,
     {"header": {"color": "#ffffff"}},
     {"background-image url(icon.png) on td:first-child": PICTURE},
     HEADER),
    ("odd-rows-and-total.css", "th { color: #ffffff }\ntr.total { font-weight: bold }\n"
                               "tr:nth-child(odd) td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr:nth-child(odd) td": one_cell("color"),
      "font-weight bold on tr.total": one_cell("font-weight")},
     HEADER),
    ("every-row-by-place.css", "th { color: #ffffff }\ntr:nth-child(n+1) td { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on tr:nth-child(n+1) td": one_cell("color")},
     HEADER),
    ("pointer.css", "th { color: #ffffff }\nth.sortable { cursor: pointer }\ntr.total { cursor: pointer }\n"
                    "td:nth-child(5) { cursor: pointer }", False,
     {"header": {"color": "#ffffff"}},
     {"cursor pointer on th.sortable": OUTLOOK, "cursor pointer on tr.total": OUTLOOK,
      "cursor pointer on td:nth-child(5)": OUTLOOK},
     HEADER),
    ("pointer-far.css", "th { color: #ffffff }\ntr:nth-child(11) td { cursor: pointer }\n"
                        "td:nth-child(101) { cursor: pointer }", False,
     {"header": {"color": "#ffffff"}},
     {"cursor pointer on tr:nth-child(11) td": OUTLOOK, "cursor pointer on td:nth-child(101)": column("cursor")},
     HEADER),
    ("amount-negative-pointer.css", "th { color: #ffffff }\n.amount.negative { cursor: pointer }", False,
     {"header": {"color": "#ffffff"}},
     {"cursor pointer on .amount.negative": OUTLOOK},
     HEADER),
    ("capitals-pointer.css", "TH { COLOR: #ffffff }\nTR:nth-child(6) TD { cursor: pointer }", False,
     {"header": {"color": "#ffffff"}},
     {"cursor pointer on TR:nth-child(6) TD": OUTLOOK},
     HEADER),
    ("pointer-past-the-made-up-table.css", "th { color: #ffffff }\np.note { color: #555555 }\n"
                                           "td + td + td + td { cursor: pointer }\n"
                                           "tr + tr + tr + tr + tr td { cursor: pointer }", False,
     {"header": {"color": "#ffffff"}},
     {"cursor pointer on td + td + td + td": column("cursor"),
      "cursor pointer on tr + tr + tr + tr + tr td": one_cell("cursor")},
     HEADER),
    ("any-cell-101.css", "th { color: #ffffff }\n:nth-child(101) { color: #ff0000 }", False,
     {"header": {"color": "#ffffff"}},
     {"color #ff0000 on :nth-child(101)": column("color")},
     HEADER),
    ("third-and-last-column.css", "th { color: #ffffff }\ntd:nth-child(3) { text-align: center }\n"
                                  "td:last-child { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align center on td:nth-child(3)": column("text-align"),
      "text-align right on td:last-child": column("text-align")},
     HEADER),
    ("last-and-third-column.css", "th { color: #ffffff }\ntd:last-child { text-align: right }\n"
                                  "td:nth-child(3) { text-align: center }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align right on td:last-child": column("text-align"),
      "text-align center on td:nth-child(3)": column("text-align")},
     HEADER),
    ("fourth-and-last-row.css", "th { color: #ffffff }\ntr:nth-child(4) td { text-align: center }\n"
                                "tr:last-child td { text-align: right }", False,
     {"header": {"color": "#ffffff"}},
     {"text-align center on tr:nth-child(4) td": one_cell("text-align"),
      "text-align right on tr:last-child td": one_cell("text-align")},
     HEADER),
    ("no-href.html", page("th { color: #ffffff }", table(), head='<meta charset="utf-8"><link rel="stylesheet">'),
     False, {"header": {"color": "#ffffff"}}, {'<link rel="stylesheet">': NO_FILE}, HEADER),
    ("no-selector.html", page("th { color: #ffffff }\n{ color: #ff0000 }", table()), False,
     {"header": {"color": "#ffffff"}}, {"color #ff0000": NO_SELECTOR}, HEADER),
    ("footer.html", page("th { color: #ffffff }\ntd { padding: 4px }\n"
                         "tfoot td { font-weight: bold; background-color: #eeeeee }",
                         table(after="<tfoot><tr><td>Total</td><td>4512</td></tr></tfoot>")), False,
     {"header": {"color": "#ffffff"},
      "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
     {"font-weight bold on tfoot td": one_cell("font-weight"),
      "background-color #eeeeee on tfoot td": one_cell("background-color")},
     "Taken: header row: color #ffffff · body: padding top 4 px, padding right 4 px, padding bottom 4 px, "
     "padding left 4 px."),
    ("an-id.css", "th { color: #ffffff }\n#totals { width: 100%; background-color: #eeeeee }", False,
     {"header": {"color": "#ffffff"}},
     {"width 100% on #totals": AN_ID, "background-color #eeeeee on #totals": AN_ID},
     HEADER),
    ("an-id-above-cells.css", "th { color: #ffffff }\n#report td { padding: 4px }\n#report { font-family: Arial }",
     False,
     {"table": {"font": "Arial"}, "header": {"color": "#ffffff"},
      "body": {"padding_top": 4, "padding_right": 4, "padding_bottom": 4, "padding_left": 4}},
     {},
     "Taken: whole table: font Arial · header row: color #ffffff · body: padding top 4 px, padding right 4 px, "
     "padding bottom 4 px, padding left 4 px."),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, no_columns, settings, not_taken, taken", UNTAKEN,
                         ids=[case[0] for case in UNTAKEN])
def test_what_only_some_cells_the_inside_of_a_cell_the_footer_or_nothing_has_is_listed_not_taken(
        tmp_path, name, content, no_columns, settings, not_taken, taken):
    """What a plain cell, a header cell or the table shows is taken; whatever else the file styles the table with is
    listed with why, by a name the user knows: a rule only an empty cell (or only a cell with text) shows, as on a page
    (a .css's cells have text); a fill, padding or border inside a cell (a bgcolor too, on a <font> as on any tag); a
    <font> size that is no size, a CSS size on the <font> too; a .css's rules for some cells (a column's, a row's, by
    their classes, one or more, or by their places, however far, every other row or every row, the first three columns
    alone, the header's cells or any cell past the first, for an empty cell or for a column's cells with text, a header
    row's, its tags in capitals or not, however far), which do not outvote its plain th and td rules, however many, and
    are never the body's, the header's or the table's look, whatever other rules it holds; a picture in a column by its
    place, listed as a picture; what classic Outlook does not show on a .css's header class, row class, two classes of
    any cell, fifth column or eleventh row, its tags in capitals or not, listed as that, but as a column's or a row's
    past the cells its made-up table has (past three columns and four rows, a rule for no cell adding none, the 100th by
    place, any cell's too); a .css's rule for a column or row by place that a rule for the last one overrides on its
    made-up table, in either order, each listed, as on a real table they may be different columns or rows; what a rule
    for the header and some cells gives those cells, each selector of its list on its own; a <link> naming no file; a
    rule with no selector; the footer's look; a .css's rule naming an id alone (not an id it names above a cell: the
    table's); not what Taskloom writes anyway (mso-line-height-rule: exactly), on a row's class too."""
    found = look_import.look(look_import.read(reference(tmp_path, name, content)), 0,
                             **({"no_columns": True} if no_columns else {}))
    assert found.settings == settings
    assert found.not_taken == not_taken
    assert found.taken == taken


# --- what is not taken is listed, never dropped -----------------------------------------------------------------------

ROW_12 = table(rows=rows(14)).replace("<tr><td>Team 12</td>", '<tr><td style="background-color: #ff0000">Team 12</td>')
BOLD_12 = table(rows=rows(14)).replace("<td>Team 12</td>", "<td><b>Team 12</b></td>")  # (a tag with no attributes)
AROUND_A_TBODY = ('<table class="report"><tr><th>Team</th><th>Runs</th></tr>'  # (the table's own rows, a tbody among)
                  + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows(9))
                  + '<tr><td style="background-color: #ff0000">Team 10</td><td>100</td></tr>'
                  + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows(1, 11))
                  + "<tbody><tr><td>Team 12</td><td>120</td></tr></tbody>"
                  + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows(2, 13)) + "</table>")
NEVER_DROPPED = [  # (a page, and each property it styles its table with that is not taken: its why, None for any)
    ("webkit-text-stroke.html", page("th { color: #ffffff }\ntd { -webkit-text-stroke: 1px #ff0000 }", table()),
     {"-webkit-text-stroke": OUTLOOK}),
    ("mso-border-alt.html", page("th { color: #ffffff }\ntd { mso-border-alt: solid #ff0000 3pt }", table()),
     {"mso-border-alt": NOT_A_LOOK}),
    ("column-fill.html", page("th { color: #ffffff }",
                              table(before='<colgroup><col style="background-color: #ffff00"><col></colgroup>')),
     {"background-color": column("background-color")}),
    ("body-word-spacing.html", page("th { color: #ffffff }\nbody { word-spacing: 20px }", table()),
     {"word-spacing": None}),
    ("row-12-fill.html", page("th { color: #ffffff }", ROW_12),
     {"background-color": one_cell("background-color")}),
    ("bold-row-12.html", page("th { color: #ffffff }", BOLD_12), {"font-weight": one_cell("font-weight")}),
    ("fill-past-ten-around-a-tbody.html", page("th { color: #ffffff }", AROUND_A_TBODY),
     {"background-color": one_cell("background-color")}),
    ("two-decorations.html", page("th { color: #ffffff }\ntd { text-decoration: line-through underline }", table()),
     {"text-decoration": None}),
    ("dotted-underline.html", page("th { color: #ffffff }\ntd { text-decoration: underline dotted #ff0000 }",
                                   table()),
     {"text-decoration": None}),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, listed", NEVER_DROPPED, ids=[case[0] for case in NEVER_DROPPED])
def test_what_a_page_styles_its_table_with_and_is_not_taken_is_listed_never_dropped(tmp_path, name, content, listed):
    """Whatever a page styles its table with and the import does not take is listed with why, never dropped (TS-12;
    design: "never guessed or dropped"): what only another engine reads (-webkit-: classic Outlook does not show it) or
    Outlook's own (mso-: not a look); a <col>'s fill (a column's); the page's word spacing, which reaches the cells; a
    fill or a bold tag on a row past the first 10, by which each part's look is read, the table's own rows too, with a
    tbody among them (one row's); the words of a text-decoration past the one taken (a second line, a style, a colour).
    Each is looked for by its property, at the start of a line of "Not taken:", with the why given, or any why."""
    found = look_import.look(look_import.read(reference(tmp_path, name, content)), 0)
    for prop, why in listed.items():
        whys = [w for what, w in found.not_taken.items() if what.startswith(prop)]
        assert whys, f"{prop} is neither taken nor listed: {found.not_taken}"
        assert all(whys) if why is None else all(w == why for w in whys), whys


# --- the rows past the first 10, read a chunk at a time ---------------------------------------------------------------

CHUNK = look_import._CHUNK  # (characters of the rows past a part's 10th read at a time, each chunk ending past a ">")
FILL, BLUE = '<td style="background-color: #ff0000">', '<td style="color: #0000ff">'
LONG_ROW = "<tr><td>" + "x" * CHUNK + "</td><td>1</td></tr>"  # (a chunk's end in its text: it ends past "</td>")


def past_ten(*later: str, after: str = "") -> str:
    """A page whose table has 10 rows, then the rows `later` as written (the first chunk starts at their first), then
    `after` the table."""
    return page("th { color: #ffffff }",
                table(rows=rows(10)).replace("</tbody>", "".join(later) + "</tbody>") + after)


CHUNKED = [  # (a page whose rows past the 10th, or what follows them, are longer than a chunk, and all it lists)
    ("comment-across-a-chunks-end.html",  # (the first chunk ends at the ">" in the comment: its <td> is no row's)
     past_ten("<tr><td><!-- " + "x" * CHUNK + " > " + FILL + "old</td> --></td><td>1</td></tr>",
              "<tr>" + BLUE + "Team 12</td><td>120</td></tr>"),
     {"color #0000ff on a td": one_cell("color")}),
    ("look-just-past-a-chunks-end.html",  # (the first chunk would end inside the fill's tag: it ends past it)
     past_ten("<tr><td>" + "x" * (CHUNK - len("<tr><td></td><td style=")) + "</td>" + FILL
              + '<span style="color: #0000ff">1</span></td></tr>'),
     {"background-color #ff0000 on a td": one_cell("background-color"),
      "color #0000ff on a span": one_cell("color")}),
    ("comment-left-open.html",  # (open to the end of the rows, across the first chunk's end)
     past_ten("<tr>" + BLUE + "Team 11</td><td>110</td></tr>",
              "<tr><td><!-- " + "x" * CHUNK + " > " + FILL + "old</td></tr>",
              '<tr><td style="background-color: #00ff00">Team 13</td><td>130</td></tr>'),
     {"color #0000ff on a td": one_cell("color")}),
    ("look-in-the-second-of-three-chunks.html",
     past_ten(LONG_ROW, "<tr>" + FILL + "Team 12</td><td>120</td></tr>", LONG_ROW,
              "<tr><td>Team 14</td><td>140</td></tr>"),
     {"background-color #ff0000 on a td": one_cell("background-color")}),
    ("a-comment-then-one-cut.html",  # (the first chunk ends at the ">" in the second comment: its <td> is no row's)
     past_ten("<tr><!-- week 11 --><!-- " + "x" * CHUNK + " > " + FILL + "old</td> -->"
              + "<td>Team 11</td><td>110</td></tr>", "<tr>" + BLUE + "Team 12</td><td>120</td></tr>"),
     {"color #0000ff on a td": one_cell("color")}),
    ("a-cell-right-after-a-cut-comment.html",  # (its last words a bold tag; a later row's comment holds a span's look)
     past_ten("<tr><!-- " + "x" * CHUNK + " > <b>-->" + BLUE + "Team 11</td><td>110</td></tr>",
              '<tr><td>Team 12<!-- <span style="color: #ff0000">checked</span> --></td><td>120</td></tr>'),
     {"color #0000ff on a td": one_cell("color")}),
    ("a-long-text-after-the-table.html",  # (the rows past the 10th shorter than a chunk, what follows longer)
     past_ten("<tr><td>Team 11</td><td>110</td></tr>", after='\n<p style="color: #888888">' + "x" * CHUNK + "</p>"),
     {}),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, not_taken", CHUNKED, ids=[case[0] for case in CHUNKED])
def test_the_rows_past_the_10th_are_read_a_chunk_at_a_time_as_if_at_once(tmp_path, name, content, not_taken):
    """A long table's rows past each part's first 10 are read a chunk at a time (256K characters), and their own look is
    listed as if read at once: a comment that a chunk's end cuts, with a ">" and a <td> in it, is no row's look, after a
    complete comment too, and what follows its "-->" is read from its first character, a later comment's "-->" being no
    end of it; a look just past a chunk's end, and one in the second of three chunks only, is listed; a comment left
    open, across a chunk's end, hides all after it, as a page shows it; a look in a comment is none, nor is what follows
    the rows, however long."""
    found = look_import.look(look_import.read(reference(tmp_path, name, content)), 0)
    assert found.settings == {"header": {"color": "#ffffff"}}
    assert found.not_taken == not_taken


@pytest.mark.invariant("TS-12")
def test_rows_of_2_mb_past_the_10th_are_read_within_2_seconds(tmp_path):
    """A table whose rows past the 10th are 2 MB (some 9 chunks) is read within 2 s, a second a megabyte, as the editor
    imports 20 MB within IMPORT_SECONDS, 20 s (test_table_stylizer_import.py, whose times mutation testing does not
    run): the pause between chunks is a millisecond. A fill in the last chunk is listed."""
    later = [LONG_ROW] * 8 + ["<tr>" + FILL + "Team 19</td><td>190</td></tr>"]
    path = reference(tmp_path, "two-mb.html", past_ten(*later))
    began = time.perf_counter()
    found = look_import.look(look_import.read(path), 0)
    took = time.perf_counter() - began
    assert found.not_taken == {"background-color #ff0000 on a td": one_cell("background-color")}
    assert took < 2, f"read in {took:.2f} s"


# --- comments, ended where a browser ends them (the HTML standard's comment states: 13.2.5.43 to 13.2.5.52) ---
ENDED = ["<!-->", "<!--->", "<!-- old --!>", "<!---->"]  # (empty, ended at once; ended by "--!>"; empty, by "-->")
BEFORE_A_FILL = {  # (a page with `comment` in a cell before a cell with a fill, by where the cells are)
    "first-rows": lambda comment: page("th { color: #ffffff }", table(rows=rows(4)).replace(
        "<td>Team 2</td>", f"<td>Team 2{comment}</td>").replace("<td>Team 3</td>", FILL + "Team 3</td>")),
    "past-the-10th": lambda comment: page("th { color: #ffffff }", table(rows=rows(14)).replace(
        "<td>Team 12</td>", f"<td>Team 12{comment}</td>").replace("<td>Team 13</td>", FILL + "Team 13</td>")),
    "at-a-chunks-end": lambda comment: past_ten(  # (the first chunk of the rows past the 10th ends with the comment)
        "<tr><td>" + "x" * (CHUNK - len("<tr><td>")) + comment + "</td>" + FILL + "110</td></tr>",
        "<tr><td>Team 12</td><td>120</td></tr>"),
}


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("where", BEFORE_A_FILL)
@pytest.mark.parametrize("comment", ENDED)
def test_a_comment_ends_where_a_browser_ends_it(tmp_path, comment, where):
    """A comment ends where a browser ends it: <!--> and <!---> are empty comments, ended at once, and "--!>" ends a
    comment as "-->" does (the HTML standard's abrupt-closing-of-empty-comment and incorrectly-closed-comment). So a
    fill on a cell after one is listed, as with no comment, in the first rows, past the 10th, and where a chunk of
    those ends; as after <!---->."""
    found = look_import.look(look_import.read(reference(tmp_path, f"{where}.html", BEFORE_A_FILL[where](comment))), 0)
    assert found.not_taken == {"background-color #ff0000 on a td": one_cell("background-color")}
    assert found.settings == {"header": {"color": "#ffffff"}}


def striped(comment: str) -> str:
    """A page whose table's 14 rows are striped, with `comment` in row 12 and a fill in row 13, then a styled line."""
    return page("th { color: #ffffff }\ntbody tr:nth-child(even) td { background-color: #eeeeee }",
                table(rows=rows(14)).replace("<td>Team 12</td>", f"<td>Team 12{comment}</td>")
                .replace("<td>Team 13</td>", FILL + "Team 13</td>")
                + '<p style="color: #888888">Sent by the weekly report</p><!-- footer -->')


def imported(tmp_path, name: str, content: str) -> tuple:
    """What importing a page shows: its tables, and its first table's look import, or why it is refused."""
    found = look_import.read(reference(tmp_path, name, content))
    try:
        return found.tables, look_import.look(found, 0)
    except look_import.Refused as refused:
        return found.tables, str(refused)


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("comment", ["<!-- </tbody> -->", "<!-- </table> -->", "<!-- <table> -->",
                                     "<!-- <thead> -->", "<!-->", "<!-- old --!>"])
def test_a_tables_tags_in_a_comment_past_the_10th_row_are_no_tags(tmp_path, comment):
    """A table's or a part's tag in a comment, in a row past the 10th, is no tag, as a browser reads it: the import is
    the same as with no comment (stripes taken, the fill after it listed, the styled line after the table not). Its
    comment ends where a browser ends it, so a part's end after <!--> or "--!>" still ends the rows."""
    without = imported(tmp_path, "without.html", striped(""))
    assert without[1].settings == {"header": {"color": "#ffffff"}, "stripes": {"fill": "#eeeeee"}}
    assert without[1].not_taken == {"background-color #ff0000 on a td": one_cell("background-color")}
    assert imported(tmp_path, "with.html", striped(comment)) == without


LATE = '{}<td style="background-color: #00ff00">late</td>'  # (a tag, then a cell with a fill)
SECOND_BODY = table(rows=rows(12), after="<tbody{}><tr><td>Team 13</td><td>130</td></tr></tbody>")
OVERRIDDEN = "th { color: #ffffff }\ntbody { color: #0000ff !important }"
HOLDING = "<tr><td><table><tr><th>Inner</th></tr><tr><td>1</td></tr></table></td></tr>"  # (a row holding a table)
NO_END = SECOND_BODY.replace("</tbody><tbody", "<tbody")  # (the second tbody's start tag ending the first)
LOOKS = table(rows=rows(14)).replace("<td>Team 12</td>", BLUE + "Team 12</td>").replace("<td>Team 13</td>",
                                                                                         FILL + "Team 13</td>")
SAME_AS = [  # (a page, and a page differing from it only in what a browser does not show)
    ("a-comment-first-in-row-11.html",  # (right after its <tr>)
     striped("").replace("<tr><td>Team 11</td>", "<tr><!-- </table> --><td>Team 11</td>"), striped("")),
    ("an-exclamation-mark-then-a-comment.html", striped("! <!-- </table> -->"), striped("!")),
    ("a-comment-before-the-table.html",  # (and one in row 12)
     striped("<!-- </table> -->").replace("<table", "<!-- intro --><table"), striped("<!-- </table> -->")),
    ("a-second-tbodys-style-overridden.html",  # (by its rule's !important)
     page(OVERRIDDEN, SECOND_BODY.format(' style="color: #ff0000"')), page(OVERRIDDEN, SECOND_BODY.format(""))),
    ("a-second-tbodys-style-overridden-right-after-row-12.html",  # (no </tbody> before it)
     page(OVERRIDDEN, NO_END.format(' style="color: #ff0000"')), page(OVERRIDDEN, NO_END.format(""))),
    ("a-stray-thead-end-past-the-10th-row.html",  # (between row 12's look and row 13's: a browser passes it over)
     page("th { color: #ffffff }", LOOKS.replace("<tr>" + FILL, "</thead><tr>" + FILL)),
     page("th { color: #ffffff }", LOOKS)),
    ("an-end-tag-running-on-past-tbody.html",  # (as the same tag renamed: so for each one below)
     striped("").replace("</tbody>", LATE.format("</tbody<!-- x -->")),
     striped("").replace("</tbody>", LATE.format("</tbodx<!-- x -->"))),
    ("a-tag-running-on-past-tbody.html", striped("<tbody-x>"), striped("<tbodx-x>")),
    ("a-tag-running-on-past-table.html", striped("<table-x>"), striped("<tablx-x>")),
    ("a-comment-right-after-the-tbody.html",  # (then a row holding a table: "Which table?" offers that one)
     page("th { color: #ffffff }", table(rows=rows(14)).replace("</tbody>", "</tbody><!-- x -->" + HOLDING)),
     page("th { color: #ffffff }", table(rows=rows(14)).replace("</tbody>", "</tbody>" + HOLDING))),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, same_as", SAME_AS, ids=[case[0] for case in SAME_AS])
def test_the_rows_past_the_10th_and_what_follows_import_as_a_browser_shows_them(tmp_path, name, content, same_as):
    """The rows past a part's 10th, and the part after them, import as a browser shows them: the same as a page that
    differs only in what a browser does not show. A comment holding a table's end, first in a row or after a "!" that
    starts none, or with a comment before the table; a comment right after a </tbody>; a second tbody's style that its
    rule's !important overrides, after a </tbody> or with none; a stray </thead> between rows past the 10th; a tag
    whose name runs on past a part's or a table's (a browser ends a tag's name only at a space, "/" or ">"), the same
    as that tag renamed."""
    assert imported(tmp_path, name, content) == imported(tmp_path, "same-as.html", same_as)


FILLED = '<td style="background-color: #00ff00">{}</td>'


def without_its_tr(n: int, i: int, tbody: bool = True) -> tuple:
    """A page whose table of n rows has row i's cells, the first with a fill, written with no <tr>, in a tbody or in a
    table with none; and the same page with the <tr> (and the <tbody>) a browser implies written."""
    row = FILLED.format(f"Team {i}") + f"<td>{i * 10}</td>"
    written = table(rows=rows(n)).replace(f"<tr><td>Team {i}</td><td>{i * 10}</td></tr>", f"<tr>{row}</tr>")
    bare = written.replace(f"<tr>{row}</tr>", row)
    return (page("th { color: #ffffff }", bare if tbody else bare.replace("<tbody>", "").replace("</tbody>", "")),
            page("th { color: #ffffff }", written))


def after_the_tbody(n: int) -> tuple:
    """A page whose table of n rows has a cell with a fill right after its </tbody>, with no <tr>; and the same page
    with the <tbody> and the <tr> a browser implies written."""
    plain, cell = table(rows=rows(n)), FILLED.format("late")
    return (page("th { color: #ffffff }", plain.replace("</tbody>", "</tbody>" + cell)),
            page("th { color: #ffffff }", plain.replace("</tbody>", f"</tbody><tbody><tr>{cell}</tr></tbody>")))


IMPLIED = [  # (a page with cells written with no <tr>, and the page with what a browser implies written)
    ("first-row-in-a-table-with-no-tbody.html", *without_its_tr(4, 1, tbody=False)),
    ("row-11-in-a-table-with-no-tbody.html", *without_its_tr(14, 11, tbody=False)),
    ("first-row-of-a-tbody.html", *without_its_tr(4, 1)),
    ("row-11-of-a-tbody.html", *without_its_tr(14, 11)),
    ("a-cell-after-a-tbody-of-4-rows.html", *after_the_tbody(4)),
    ("a-cell-after-a-tbody-of-14-rows.html", *after_the_tbody(14)),
    ("header-cells-in-a-thead.html",  # (with no <tr>: they are the header row, "Table 1: Team · Runs")
     page("th { color: #ffffff }", table().replace("<thead><tr>", "<thead>").replace("</tr></thead>", "</thead>")),
     page("th { color: #ffffff }", table())),
]


@pytest.mark.invariant("TS-12")
@pytest.mark.parametrize("name, content, written", IMPLIED, ids=[case[0] for case in IMPLIED])
def test_a_cell_with_no_row_is_read_in_the_row_a_browser_implies(tmp_path, name, content, written):
    """A cell written with no <tr> is read in the row a browser implies for it, in the tbody it implies when there is
    none open (HTML's "in table" and "in table body" insertion modes): the same as the page with them written, so its
    fill is listed, in the first rows, past the 10th and after a </tbody>; header cells in a thead are its header
    row."""
    assert imported(tmp_path, name, content) == imported(tmp_path, "written.html", written)


@pytest.mark.invariant("TS-12")
def test_which_table_shows_a_first_rows_texts_as_a_page_shows_them_however_much_space_comes_first(tmp_path):
    """'Which table?' shows each table's first row's texts as a page shows them: &nbsp; and runs of spaces are one
    space, read before a long text is cut."""
    tables = ("<table><tr><th>" + "&nbsp;" * 34 + "Team</th><th>Runs</th></tr><tr><td>Ingest</td><td>1240</td></tr>"
              "</table><table><tr><td>Ingest" + " " * 200 + "team</td><td>1240</td></tr>"
              "<tr><td>Billing</td><td>860</td></tr></table>")
    found = look_import.read(reference(tmp_path, "spaces.html", page("th { color: #ffffff }", tables)))
    assert found.tables == ["Table 1: Team · Runs", "Table 2: Ingest team · 1240"]
