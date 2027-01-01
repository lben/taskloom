"""Proof: Run history says what came into the block you selected and what went out of it, a click on an earlier run
shows its results in Data preview, and a text that is HTML shows there as the page it is. See README.md here."""

import numpy as np
from PySide6.QtCore import QRect, Qt

from proofs.test_proof_failure_inputs import finished, open_flow, press_run_now
from proofs.test_proof_panels_in_context import bottom
from proofs.test_proof_preview_long_error import in_window
from proofs.test_proof_scheduler_start import click_tab
from tests import test_theme
from tests.test_api_request import serving
from tests.test_data_preview_html import (KB, PAGE, SOURCE, buttons, grey_box, in_tables, look_at, page_of, picture,
                                          press, reads, rows, says, shows)
from tests.test_lines import run_elsewhere
from tests.test_log_in_context import under
from tests.test_paths_editor_running import eventually, open_the_editor
from tests.test_run_history_values import (NONE, NOT_KEPT, SECRET, as_0_48_wrote_it, came, click_run, previewed_run,
                                           way_back, went)
from tests.test_panels_in_context import preview_data, runs_listed

as_found = test_theme.as_found
assert as_found  # (a fixture this proof uses: it leaves the application's theme as it was)

COLUMNS_ASKED = "Let's include input(s) and output(s) columns to the ‘Run history’ tab for all relevant blocks."
PAGE_ASKED = ("The data preview of html text should ideally be the rendered html. — [Of a page over 200 KB, which "
              "opens as Source:] A but give the option to open the page and wait anyway … a user can switch between "
              "Page and Source tabs at will.")


def python(code: str, x: int, takes=(), gives=(), y: int = 0) -> dict:
    return {"type": "logic.python", "ui": {"x": x, "y": y},
            "config": {"inputs": list(takes), "outputs": list(gives), "code": code}}


def orders_flow() -> dict:
    """The orders of the day, cleaned; a text with a stored key; and a Loop with a block inside, for each region."""
    clean = ("good = rows.scan().filter(pl.col('amount') > 0).collect()\nleft_out = len(rows) - len(good)\n"
             "login = f'Bearer {secret(\"SHOP.key\")}'")
    return {"blocks": {
        "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
        "load_orders": python("import polars as pl\nrows = pl.read_csv('orders.csv')\n"
                              "regions = rows['region'].unique(maintain_order=True).to_list()", 230,
                              gives=("rows", "regions")),
        "clean": python(f"import polars as pl\n{clean}", 480, ("rows",), ("good", "left_out", "login")),
        "each_region": {"type": "logic.loop", "ui": {"x": 480, "y": 190, "w": 420, "h": 170}},
        "greet": {**python("mail = f'Good morning, {region}'", 610, ("region",), ("mail",), y=235),
                  "inside": "each_region"}},
        "edges": ["start.start -> load_orders.after", "load_orders.rows -> clean.rows",
                  "load_orders.regions -> each_region.items", "each_region.item -> greet.region",
                  "greet.mail -> each_region.result"]}


def test_run_history_says_what_came_in_and_what_went_out(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("Run history says what came into a block and what went out of it", COLUMNS_ASKED)
    p.idea("With a block selected, each of its runs has two more columns: Inputs, with a line for each input that is "
           "connected or has a value typed in it, and Outputs, with a line for each output. A table is its size, a "
           "text its first 60 characters.")
    p.idea("A click on a run's row shows that run's results in Data preview, which names the run and has a button back "
           "to the latest. You stay on Run history.")
    p.idea("A password, or a value that secret() gave, is *** in both columns, as in the Log.")
    p.why_simplest("The run itself writes down what came in and what went out as a block runs, so a run by the "
                   "scheduler service or in a terminal says as much as yours, and an old row never changes when the "
                   "flow does.")
    p.alternative("Show what the blocks before it gave, in place of what came in",
                  "Nothing new would have to be kept. But a value typed on the input itself would be missing, and "
                  "after you change a connection an old run would show what never came in.")
    p.alternative("Show the run's results on a double-click only",
                  "A double-click already shows the whole run on the canvas, and a click that only marks the row would "
                  "look as if nothing had happened.")
    p.fits("With no block selected, Run history lists the runs of the flow as before, without these columns.")
    win.home.set_secret("SHOP.key", SECRET)
    data = tmp_path / "orders.csv"
    data.write_text("region,amount\nNorth,120\nSouth,45\n", encoding="utf-8")

    p.step("Run the flow orders.yaml once and close Taskloom. Its run history is then put back to what version 0.48.0 "
           "wrote, which kept nothing of what came in. Open Taskloom again, as after an update.")
    path = tmp_path / "orders.yaml"
    open_flow(win, monkeypatch, path, orders_flow())
    old = run_elsewhere(win, path)
    win.close()
    as_0_48_wrote_it(win.home.history_db)
    win = open_the_editor(qtbot, win.home)
    win.resize(1600, 1000)
    tab = win.open_flow(path)

    p.step("Run the flow. Then add an order of the region West and one that is 0 to the file, and run it again. Click "
           "the block clean, and Run history.")
    press_run_now(win)
    first = finished(qtbot, tab, 1)
    data.write_text(data.read_text(encoding="utf-8") + "West,80\nWest,0\n", encoding="utf-8")
    press_run_now(win)
    latest = finished(qtbot, tab, 2)
    click_tab(win.bottom_tabs, win.history_panel)
    under(win, qtbot, tab, "clean")
    table = win.history_panel.table
    qtbot.waitUntil(lambda: runs_listed(win) == [latest, first, old], timeout=10_000)
    p.shot(win, f"The runs of clean. ① In the latest, run {latest}, a table of 4 rows came in; a table of 3 rows, the "
                f"number left out and a text went out. The key in that text is ***. ② Run {first} got 2 rows. ③ Run "
                f"{old} is from before the update: what came in was not kept then, and it says so.",
           highlight=[cells(table, n) for n in range(3)], badges=True, zoom=runs_close_up(win, 9))
    p.check(f"Run {latest}: 4 rows came in, 3 went out, 1 was left out, and the key is *** (RH-1, RH-2)",
            (came(win, latest), went(win, latest)) == (
                ["rows: table, 4 rows × 2 columns"],
                ["good: table, 3 rows × 2 columns", "left_out: 1", "login: Bearer ***"]))
    p.check(f"Run {first}: 2 rows came in and 2 went out (RH-1)",
            (came(win, first), went(win, first)[:2]) == (["rows: table, 2 rows × 2 columns"],
                                                         ["good: table, 2 rows × 2 columns", "left_out: 0"]))
    p.check(f"Run {old}, of before the update: “not kept” for what came in, and what went out is there (RH-1)",
            came(win, old) == NOT_KEPT and "2 rows × 2 columns" in went(win, old)[0])

    p.step(f"Click the row of run {first}.")
    click_run(win, first)
    p.check("You are still on Run history (RH-3)", win.bottom_tabs.currentWidget() is win.history_panel)
    click_tab(win.bottom_tabs, win.preview)
    back = way_back(win)
    shown = in_window(win, win.preview)
    shown.setRight(in_window(win, back).right() + 60)  # (the rest of the panel is empty)
    p.shot(win, f"Data preview after that click: ① it shows what clean gave in run {first}, says so with the run's "
                "time, and ② has a button back to the latest run.",
           highlight=[shown, back], badges=True, zoom=bottom(win, win.preview, lines=7))
    p.check(f"① Data preview names run {first} with its time and shows its table, without West; ② the button is there "
            "(RH-3)", previewed_run(win) == first and "West" not in preview_data(win) and "South" in preview_data(win)
            and back is not None)

    p.step("Press Back to the latest.")
    press(win, "Back to the latest")
    p.check("Data preview shows the latest run's table again, with West, and the button is gone (RH-3)",
            previewed_run(win) is None and way_back(win) is None and "West" in preview_data(win))

    p.step("Click the block greet inside the Loop, and Run history.")
    click_tab(win.bottom_tabs, win.history_panel)
    under(win, qtbot, tab, "greet")
    qtbot.waitUntil(lambda: latest in runs_listed(win), timeout=10_000)
    p.shot(win, f"A block inside a Loop runs once for each item. ① In run {latest} it says what came in and went out "
                "for the last item to end, West, and that this was the last of 3.",
           highlight=[cells(table, 0)], badges=True, zoom=runs_close_up(win, 7))
    said = "\n".join(came(win, latest) + went(win, latest))
    p.check("It shows West's, and says “last of 3 items” (RH-1)",
            "region: West" in said and "mail: Good morning, West" in said and "last of 3 items" in said)
    under(win, qtbot, tab, "load_orders")
    qtbot.waitUntil(lambda: latest in runs_listed(win), timeout=10_000)
    p.check("load_orders, which nothing came into, has a dash there (RH-1)", came(win, latest) == NONE)


def cells(table, row: int) -> list:
    """The cells of a run, from Run to Outputs (after them comes Error, which takes the rest of the window)."""
    titles = [table.horizontalHeaderItem(column).text() for column in range(table.columnCount())]
    return [table.item(row, column) for column in range(titles.index("Outputs") + 1)]


def runs_close_up(win, lines: int) -> QRect:
    """The start of Run history, as wide as its columns, for a close-up."""
    table = win.history_panel.table
    last = table.visualItemRect(cells(table, 0)[-1])
    return bottom(win, win.history_panel, lines, table.viewport().mapTo(win.history_panel, last.topRight()).x())


REPORT = """<h2 style="color: #1f4e79">Orders of 29 December</h2>
<p>Good morning,<br>two regions sent their orders on time, <b>one is late</b>.</p>
<p><img src="{picture}" width="180" height="48" alt="The shop's sign"></p>
{{rows}}
<script>document.write("Written by a script");</script>
"""


def large_page() -> str:
    """A list of prices as a page well over the 200 KB from which one opens as Source."""
    lines = "\n".join(f"<tr><td>Article {n:05}</td><td>{n % 90 + 10}.50</td></tr>" for n in range(6_500))
    return f"<h2>All prices</h2>\n<table border=\"1\" cellpadding=\"3\">\n{lines}\n</table>\n"


def tables_in_tables() -> str:
    """A small page whose table of 100 rows is in 7 others, as old emails are laid out: slow to draw."""
    return "<h2>Stock of the week</h2>\n" + in_tables(rows(100, 3), 7)


def pages_flow(picture: str) -> dict:
    return {"blocks": {
        "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
        "load_orders": python("import polars as pl\nrows = pl.DataFrame({'Region': ['North', 'South', 'West'], "
                              "'Orders': [312, 204, 0]})", 230, gives=("rows",)),
        "daily_report": {"type": "reports.html_template", "ui": {"x": 480, "y": 0}, "config": {
            "names": {"load_orders.rows": "rows"}, "template": REPORT.replace("{picture}", picture)}},
        "price_list": python("page = open('prices.html', encoding='utf-8').read()", 230, gives=("page",), y=150),
        "stock_list": python("page = open('stock.html', encoding='utf-8').read()", 230, gives=("page",), y=300)},
        "edges": ["start.start -> load_orders.after", "load_orders.rows -> daily_report.data",
                  "start.start -> price_list.after", "start.start -> stock_list.after"]}


def test_a_text_that_is_html_shows_as_the_page_it_is(proof, win, qtbot, tmp_path, monkeypatch, as_found):
    p = proof("A text that is HTML shows in Data preview as the page it is", PAGE_ASKED)
    p.idea("A block whose output is HTML, such as an HTML Template or a Table Stylizer, shows it in Data preview as a "
           "page. The switch Page | Source over it shows the code instead.")
    p.idea("A page over 200 KB opens on Source, with its size and why. Page draws it all the same; that can take "
           "several seconds, in which Taskloom does not answer. So does a small page that is slow to draw, for its "
           "many table cells or its tables inside tables.")
    p.idea("Showing a page fetches nothing from the internet, reads no file and runs no script. A grey box stands "
           "where a picture would be.")
    p.why_simplest("The page is drawn by the reader of HTML that is in Taskloom's windows already. It has no scripts, "
                   "and one place decides what a page may load: nothing.")
    p.alternative("Open the page in your browser", "You would leave Taskloom for each look, and the browser would "
                  "fetch the pictures and run the scripts.")
    p.alternative("Put a browser into Taskloom", "The download would be several times as large, for a look at a page "
                  "that this reader shows well enough.")
    p.fits("Any other text shows as before, with no switch. A table stays a table.")
    p.note("This is not the picture of an email as each email program draws it: some looks differ there too.")
    (tmp_path / "prices.html").write_text(large_page(), encoding="utf-8")
    (tmp_path / "stock.html").write_text(tables_in_tables(), encoding="utf-8")
    with serving() as api:
        p.step("Run the flow, whose HTML Template names a picture on a web server and holds a script, and click its "
               "block daily_report. (For these pictures the window is made narrower and Data preview higher, so that "
               "all of it can be shown large.)")
        win.resize(940, 1000)
        tab = open_flow(win, monkeypatch, tmp_path / "report.yaml", pages_flow(f"{api.base}/sign.png"))
        press_run_now(win)
        finished(qtbot, tab, 1)
        win.bottom_tabs.setCurrentWidget(win.preview)
        win.resizeDocks([win.output], [430], Qt.Vertical)
        look_at(win, qtbot, tab, "daily_report")
        switch = [buttons(win)[PAGE], buttons(win)[SOURCE]]
        p.shot(win, "① What daily_report gave, as a page: its heading, its words and its table. The grey box stands "
                    "for the picture. ② The switch, on Page.",
               highlight=[beside_switch(win, page_of(win)), switch], badges=True, zoom=page_close_up(win))
        p.check("① It opens as a page, with the heading, the words and the table (HP-1)",
                shows(win) == PAGE and all(words in reads(win) for words in (
                    "Orders of 29 December", "one is late", "North", "312")) and "<h2" not in reads(win))
        wide, high = grey_box(picture(page_of(win))) or (0, 0)
        p.check("The grey box is as large as the page says the picture is, 180 × 48 (HP-2)",
                abs(wide - 180) <= 4 and abs(high - 48) <= 4)
        p.check("The script wrote nothing (HP-2)", "Written by a script" not in reads(win))

        p.step("Click Source.")
        press(win, SOURCE)
        p.shot(win, "The same text as ① the code that the block gave. ② The switch, on Source.",
               highlight=[beside_switch(win, win.preview.text), switch], badges=True, zoom=page_close_up(win))
        p.check("① Source shows the code, with the picture's address and the script in it (HP-1)",
                shows(win) == SOURCE and all(code in reads(win) for code in (
                    '<h2 style="color: #1f4e79">', f'<img src="{api.base}/sign.png"', "<script>")))

        p.step("Tools → Settings…: choose the theme Dark. Click Page.")
        test_theme.choose(win, "Dark")
        look_at(win, qtbot, tab, "daily_report")
        press(win, PAGE)
        p.shot(win, "In the dark theme ① the page stays white with dark words.",
               highlight=[beside_switch(win, page_of(win))], badges=True, zoom=page_close_up(win))
        points = picture(page_of(win)).reshape(-1, 3)
        p.check("① Most of the page is white, and there are dark words on it (HP-1)", shows(win) == PAGE
                and np.all(points == 255, axis=1).mean() > 0.5 and bool((points.max(axis=1) < 96).any()))
        test_theme.choose(win, "Light")

        size = f"{len(large_page().encode()) / KB:.0f} KB"
        p.step(f"Choose the theme Light again, and click the block price_list, whose page is {size} large.")
        look_at(win, qtbot, tab, "price_list")
        qtbot.wait(500)
        p.shot(win, "A large page opens as its code. ① Over it stands why, with the page's size, and that Page can "
                    "take several seconds.", highlight=[[win.preview.large, *switch]], badges=True,
               zoom=page_close_up(win))
        p.check(f"① It opens on Source and says that the page is large, {size}, and what Page can take (HP-1)",
                shows(win) == SOURCE and all(words in says(win) for words in ("large", size, "several seconds")))
        p.step("Click Page all the same, and wait.")
        press(win, PAGE)
        drawn = eventually(qtbot, lambda: shows(win) == PAGE, 60_000)
        p.shot(win, "And Page draws it: ① the whole list is there as a page.",
               highlight=[beside_switch(win, page_of(win))], badges=True, zoom=page_close_up(win))
        p.check("The page is there from its first article to its last (HP-1)",
                drawn and "Article 00000" in reads(win) and "Article 06499" in reads(win))

        size = f"{len(tables_in_tables().encode()) / KB:.0f} KB"
        p.step(f"Click the block stock_list. Its page is only {size}, but its table of 100 rows is inside 7 other "
               "tables.")
        look_at(win, qtbot, tab, "stock_list")
        qtbot.wait(500)
        p.shot(win, "It opens as its code too. ① Over it stands why: the page is slow to draw, for its tables inside "
                    "tables, and what Page can take.", highlight=[[win.preview.large, *switch]], badges=True,
               zoom=page_close_up(win, 160))
        p.check("① It opens on Source and says that the page is slow to draw, why, and what Page can take (HP-1)",
                shows(win) == SOURCE and "<h2>Stock of the week</h2>" in reads(win) and all(
                    words in says(win) for words in ("slow to draw", "tables inside tables", "several seconds")))
        p.step("Tools → Settings…: choose the theme Dark, and click the block again.")
        test_theme.choose(win, "Dark")
        look_at(win, qtbot, tab, "stock_list")
        qtbot.wait(500)
        p.shot(win, "The same in the dark theme.", highlight=[[win.preview.large, *switch]], badges=True,
               zoom=page_close_up(win, 160))
        p.check("① It says the same there (HP-1)", shows(win) == SOURCE and "slow to draw" in says(win))
        test_theme.choose(win, "Light")
        qtbot.wait(1000)  # (time for a request, if one were made)
        p.check("The web server that has the picture was asked for nothing in all this (HP-2)", api.requests == [])


def beside_switch(win, widget) -> QRect:
    """The page or its code, as far as the switch over its right end, so that no number covers Page or Source."""
    area = in_window(win, widget)
    area.setRight(in_window(win, buttons(win)[PAGE]).left() - 30)
    return area


def page_close_up(win, high: int = 400) -> QRect:
    """The top of Data preview, for a close-up."""
    area = in_window(win, win.preview)
    area.setHeight(min(area.height(), high))
    return area

