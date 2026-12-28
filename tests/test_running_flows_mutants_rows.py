"""The rows of the list of running and scheduled flows as a user sees them: laid out and coloured as in picture 4 of
stage 8c (approved), their icons and tooltips, the row under the mouse, a run that began yesterday, a name written as
it is, and a narrow screen at 200 % (a sharp icon, a long name cut). These guard what the mutation run of the list
(docs/promises/running-flows.mutants.yaml) found no test looking at; tests/test_running_flows_bar.py has the rest."""

import contextlib
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QHelpEvent, QImage, QPalette, QPixmap, QTextDocument  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QToolTip, QWidget  # noqa: E402

from taskloom.history import History  # noqa: E402
from tests.flow_list import drawn, open_list, rows  # noqa: E402
from tests.test_paths_editor_running import MANUAL, printing, write_blocks  # noqa: E402
from tests.test_running_flows_bar import scheduled, says  # noqa: E402
from tests.test_theme import as_found, choose, most_common  # noqa: E402

assert as_found  # (a fixture these tests use: each leaves the look as it found it)

# Picture 4 (stage-08c-mockup): each row is its icon, an 18 px square 12 px from the list's left and 8 px before the
# name, then the name, 18 px before what the row says, which ends 14 px before the list's right; 5 px above and below
# each; the headings 10 px from the left, 4 px above and below, at 9/10 of the rows' size. The list's edge is 1 px wide
# at the sides, 6 px above and below.
ICON, ROW = 18, 28
EDGE, TOP = 1, 6
RUNNING = "#b7791f"  # an icon of a run that goes: the canvas's colour of a block that runs
WAITS = {"Light": "#8a939d", "Dark": "#7b838c"}  # an icon of a flow that waits
GREY = {"Light": "#6b7480", "Dark": "#9aa0a8"}  # the headings, what each row says, the names of the flows that wait
HEADINGS = ("Running now", "Waiting")


def flow(path: Path) -> Path:
    return write_blocks(path, {"manual": MANUAL, "work": printing("hi")}, ["manual.start -> work.after"])


def recorded_run(win, path: Path, started_from: str, started: dt.datetime):
    """A run of the flow `path` that goes on, begun at `started` from the editor, a terminal or a schedule, recorded
    as a run records itself: from its own process (this one, which goes on)."""
    with contextlib.closing(History(win.home.history_db)) as history:
        history.start_run(path.stem, str(path.resolve()), {}, started.isoformat(timespec="seconds"),
                          started_from=started_from)


def yesterday_evening() -> dt.datetime:
    return dt.datetime.combine(dt.date.today() - dt.timedelta(days=1), dt.time(23))


def two_and_two(win, qtbot, tmp_path) -> QWidget:
    """Two flows run (evening, from the editor since yesterday at 23:00, and stock_check, from a terminal for a minute)
    and two wait for their time (price_list and weekly_summary): the list, opened."""
    recorded_run(win, flow(tmp_path / "evening.yaml"), "editor", yesterday_evening())
    recorded_run(win, flow(tmp_path / "stock_check.yaml"), "terminal", dt.datetime.now() - dt.timedelta(minutes=1))
    scheduled(win, tmp_path / "price_list.yaml")
    scheduled(win, tmp_path / "weekly_summary.yaml")
    says(win, qtbot, "2 running · 2 scheduled")
    popup = open_list(win, qtbot)
    assert [(row.under, row.name) for row in rows(popup)] == [
        ("Running now", "stock_check"), ("Running now", "evening"), ("Waiting", "price_list"),
        ("Waiting", "weekly_summary")]
    return popup


# --- what is seen ----------------------------------------------------------------------------------------------------

def band(label: QLabel, popup: QWidget) -> QRect:
    """The label's place in the list: a row's labels fill its height."""
    return QRect(label.mapTo(popup, QPoint(0, 0)), label.size())


def box(label: QLabel, popup: QWidget) -> QRect:
    """Where the label writes its text, in the list: its place less its padding."""
    inside = label.contentsRect()
    return QRect(label.mapTo(popup, inside.topLeft()), inside.size())


def end(rect: QRect) -> tuple[int, int]:
    """Just right of and just below `rect`."""
    return rect.x() + rect.width(), rect.y() + rect.height()


def apart(a: QColor, b: QColor) -> int:
    return sum(abs(x - y) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))


def square(image: QImage, back: QColor, name: QLabel, popup: QWidget) -> QRect:
    """The icon's coloured square, left of the row's name: where the picture is not the list's background."""
    at = band(name, popup)
    inked = [(x, y) for y in range(at.top(), at.bottom() + 1) for x in range(EDGE, at.left())
             if apart(image.pixelColor(x, y), back) > 100]
    assert inked, f"no icon left of {name.text()}"
    xs, ys = [x for x, _ in inked], [y for _, y in inked]
    return QRect(QPoint(min(xs), min(ys)), QPoint(max(xs), max(ys)))


def rounded_alike(image: QImage, icon: QRect) -> bool:
    """The square's four edges are as one another, mirrored: its four corners rounded the same."""
    def at(x, y):
        return image.pixelColor(icon.x() + x, icon.y() + y)

    last = ICON - 1
    return all(apart(at(k, 0), at(last - k, 0)) <= 24 and apart(at(k, 0), at(k, last)) <= 24
               and apart(at(0, k), at(0, last - k)) <= 24 and apart(at(0, k), at(last, k)) <= 24 for k in range(ICON))


def ink(image: QImage, back: QColor, rect: QRect) -> QColor:
    """The colour of the text in `rect`: the one there most unlike the background."""
    found = (image.pixelColor(x, y) for y in range(rect.top(), rect.bottom() + 1)
             for x in range(rect.left(), rect.right() + 1))
    return max(found, key=lambda colour: apart(colour, back))


def lines_across(image: QImage, back: QColor) -> list[int]:
    """The heights at which a line goes across the whole list, inside its edge."""
    inside = range(EDGE, image.width() - EDGE)
    return [y for y in range(1, image.height() - 1) if apart(image.pixelColor(EDGE, y), back) > 30
            and all(image.pixelColor(x, y) == image.pixelColor(EDGE, y) for x in inside)]


def headings(popup: QWidget) -> dict[str, QLabel]:
    return {label.text(): label for label in popup.findChildren(QLabel) if label.text() in HEADINGS}


def icon_of(popup: QWidget, name: QLabel) -> QLabel:
    """The label of the icon left of a row's name."""
    at = band(name, popup)
    return popup.childAt(QPoint(EDGE + 12 + ICON // 2, at.center().y()))


def tip(widget: QWidget) -> str:
    """What shows when the mouse rests on `widget`: its tooltip's text, or "" if none shows."""
    for shown in QApplication.topLevelWidgets():  # (the tip shown before: as it goes, it fades for 300 ms)
        if shown.objectName() == "qtooltip_label":
            shown.hide()
    centre = widget.rect().center()
    QApplication.sendEvent(widget, QHelpEvent(QEvent.ToolTip, centre, widget.mapToGlobal(centre)))
    return QToolTip.text() if QToolTip.isVisible() else ""


def as_read(text: str) -> str:
    """A tooltip's text as it reads (it may be written as HTML)."""
    document = QTextDocument()
    document.setHtml(text)
    return document.toPlainText()


# --- the tests -------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
def test_the_list_is_laid_out_as_in_the_approved_picture(win, qtbot, tmp_path):
    """Two flows run and two wait: you open the list. Each row is its 18 px icon, 12 px from the left, then 8 px to
    its name, 18 px to what it says and 14 px to the list's right edge, 5 px above and below; the rows follow one
    another without a gap; the headings are 10 px from the left, 4 px above and below, smaller than the rows; one line
    across the list, between the two parts; the list ends 6 px below its last row. The icon's square has its four
    corners rounded alike."""
    popup = two_and_two(win, qtbot, tmp_path)
    image, found, titles = popup.grab().toImage(), rows(popup), headings(popup)
    back, height = most_common(image), max(ROW, found[0].labels[0].fontMetrics().height() + 10)
    texts = {title: box(label, popup) for title, label in titles.items()}
    assert sorted(texts) == sorted(HEADINGS)
    assert texts["Running now"].top() == TOP + 4, texts
    for title, text in texts.items():
        assert text.left() == EDGE + 10, (title, text)
        assert text.height() < found[0].labels[0].fontMetrics().height(), (title, "not smaller than the rows")
    before = None
    for row in found:
        name, said = row.labels[0], row.labels[-1]
        at, written, after = band(name, popup), box(name, popup), box(said, popup)
        where = (row.name, at, written, after)
        assert at.height() == height and (band(said, popup).top(), band(said, popup).height()) == (at.top(), height), \
            where
        assert (written.top(), end(written)[1]) == (at.top() + 5, end(at)[1] - 5), where
        assert (after.top(), end(after)[1]) == (at.top() + 5, end(at)[1] - 5), where
        assert written.left() == EDGE + 12 + ICON + 8, where
        assert after.left() - end(written)[0] == 18, where
        assert end(after)[0] + 14 + EDGE == popup.width(), (where, popup.width())
        icon = square(image, back, name, popup)
        assert (icon.left(), icon.width(), icon.height()) == (EDGE + 12, ICON, ICON), (row.name, icon)
        assert icon.top() == at.top() + (height - ICON) // 2, (row.name, icon, at)
        assert rounded_alike(image, icon), (row.name, "its square is not rounded alike at its four corners")
        first = before is None or before.under != row.under
        if first:
            assert at.top() == end(texts[row.under])[1] + 4, (row.name, "not 4 px under its heading", texts)
        else:
            assert at.top() == end(band(before.labels[0], popup))[1], (row.name, "a gap above it")
        before = row
    assert end(band(found[-1].labels[0], popup))[1] + TOP == popup.height(), popup.height()
    (line,) = lines_across(image, back) or [None]
    assert line is not None and len(lines_across(image, back)) == 1, lines_across(image, back)
    assert end(band(found[1].labels[0], popup))[1] <= line < band(titles["Waiting"], popup).top(), (line, texts)
    popup.close()


@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("theme", ["Light", "Dark"])
def test_the_list_has_the_colours_of_the_approved_picture(win, qtbot, tmp_path, theme):
    """In the light theme and in the dark one, two flows run and two wait: the icons of the runs are in the colour of
    a block that runs, those of the flows that wait in grey; the headings, what each row says and the names of the
    flows that wait are in the readable grey of the theme."""
    choose(win, theme)
    popup = two_and_two(win, qtbot, tmp_path)
    image, found = popup.grab().toImage(), rows(popup)
    back = most_common(image)
    for label in headings(popup).values():
        assert apart(ink(image, back, box(label, popup)), QColor(GREY[theme])) <= 40, (label.text(), theme)
    for row in found:
        name, said = row.labels[0], row.labels[-1]
        icon = square(image, back, name, popup)
        colour = most_common(image.copy(icon))
        assert apart(colour, QColor(RUNNING if row.under == "Running now" else WAITS[theme])) <= 6, (
            row.name, colour.name(), theme)
        assert apart(ink(image, back, box(said, popup)), QColor(GREY[theme])) <= 40, (row.name, row.says, theme)
        if row.under == "Waiting":
            assert apart(ink(image, back, box(name, popup)), QColor(GREY[theme])) <= 40, (row.name, theme)
    popup.close()


@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
def test_each_icon_says_on_hover_how_its_run_was_started_and_nothing_else_shows_an_empty_tip(win, qtbot, tmp_path):
    """Two flows run, one started from the editor and one from a terminal, and two wait: you rest the mouse on each
    icon, it says how (Started from the editor, Started from a terminal (taskloom run), Its schedule starts it); on a
    name, it shows the flow's file; on a heading and on what a row says, when there is nothing more to say, no tooltip
    shows (not even an empty one)."""
    popup = two_and_two(win, qtbot, tmp_path)
    expected = {"evening": "Started from the editor", "stock_check": "Started from a terminal (taskloom run)",
                "price_list": "Its schedule starts it", "weekly_summary": "Its schedule starts it"}
    for row in rows(popup):
        name, said = row.labels[0], row.labels[-1]
        assert tip(icon_of(popup, name)) == expected[row.name], row.name
        assert as_read(tip(name)) == str((tmp_path / f"{row.name}.yaml").resolve()), row.name
        assert tip(said) == "", (row.name, row.says)
    for label in headings(popup).values():
        assert tip(label) == "", label.text()
    popup.close()


@pytest.mark.invariant("RF-1")
def test_a_flow_running_since_yesterday_says_the_day_it_began(win, qtbot, tmp_path):
    """A flow was started from the editor yesterday at 23:00 and still runs: its row says the day and the time it
    began, as a time of today would be said without its day."""
    recorded_run(win, flow(tmp_path / "evening.yaml"), "editor", yesterday_evening())
    says(win, qtbot, "1 running")
    (row,) = rows(popup := open_list(win, qtbot))
    assert row.says == f"running since {yesterday_evening():%Y-%m-%d %H:%M:%S} (run #1)"
    popup.close()


@pytest.mark.invariant("RF-1")
@pytest.mark.invariant("RF-2")
def test_the_row_under_the_mouse_is_shaded_and_a_right_click_opens_nothing(win, qtbot, tmp_path):
    """Two flows run and two wait: you move the mouse onto the second row. It is shaded with the theme's highlight,
    across the whole list; the others are not. You right-click it: the list stays open and no flow opens."""
    popup = two_and_two(win, qtbot, tmp_path)
    current = win.current
    found = rows(popup)
    said = found[1].labels[-1]
    QTest.mouseMove(popup, said.mapTo(popup, said.rect().center()))
    highlight, back = popup.palette().color(QPalette.Highlight), popup.palette().color(QPalette.Base)
    shade = QColor(*(round(b + (h - b) * 50 / 255) for b, h in zip(back.getRgb()[:3], highlight.getRgb()[:3])))

    def shaded() -> list[bool]:
        image = popup.grab().toImage()
        return [apart(image.pixelColor(EDGE, band(row.labels[0], popup).center().y()), shade) <= 6 for row in found]

    qtbot.waitUntil(lambda: shaded() == [False, True, False, False], timeout=5_000)
    QTest.mouseClick(popup.childAt(said.mapTo(popup, said.rect().center())), Qt.RightButton)
    qtbot.wait(300)
    assert popup.isVisible() and win.current is current, "a right-click on a row opened its flow"
    popup.close()


@pytest.mark.invariant("RF-2")
def test_a_name_is_shown_as_it_is_written(win, qtbot, tmp_path):
    """A flow whose file's name reads as HTML would (R&lt;D) waits for its time: its row shows the name as written,
    not R<D."""
    name = "R&lt;D"
    scheduled(win, tmp_path / f"{name}.yaml")
    says(win, qtbot, "1 scheduled")
    popup = open_list(win, qtbot)
    (row,) = rows(popup)
    image = popup.grab().toImage()
    back, label = most_common(image), row.labels[0]
    written = box(label, popup)
    inked = [x for x in range(written.left(), written.right() + 1)
             if any(apart(image.pixelColor(x, y), back) > 60 for y in range(written.top(), written.bottom() + 1))]
    metrics = label.fontMetrics()
    assert abs(max(inked) + 1 - min(inked) - metrics.horizontalAdvance(name)) <= metrics.averageCharWidth(), (
        min(inked), max(inked), metrics.horizontalAdvance(name))
    popup.close()


ROOT = Path(__file__).resolve().parents[1]
NARROW = '''
import contextlib, datetime as dt, json, os, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication([sys.argv[0]])
from taskloom.config import Home
from taskloom.editor.window import MainWindow
from taskloom.history import History
from tests.flow_list import rows

for name in ("information", "warning", "question"):  # a message box would wait for a click
    setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.No))
MainWindow.start_scheduler = lambda self, by_you=False: None  # (no scheduler service: none is needed)
flow, out, began = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
home = Home(out / "home")
with contextlib.closing(History(home.history_db)) as history:  # a run of the flow from the editor: this process
    history.start_run(flow.stem, str(flow), {}, began, started_from="editor")
window = MainWindow(home)
window.show()
end = time.monotonic() + 60
while window.running_flows.text() != "1 running" and time.monotonic() < end:
    app.processEvents()
    time.sleep(0.05)
QTest.mouseClick(window.running_flows, Qt.LeftButton)
popup = QApplication.activePopupWidget()
(row,) = rows(popup) if popup is not None else [None]
if row is not None:
    row.icon.save(str(out / "icon.png"))
print(json.dumps({"button": window.running_flows.text(), "screen": app.primaryScreen().size().width(),
                  "name": row and row.name, "says": row and row.says, "ratio": row and row.icon.devicePixelRatio()}),
      flush=True)
os._exit(0)  # done: the window is left as it is (no closing it, no teardown)
'''


@pytest.mark.invariant("RF-1")
def test_on_a_narrow_screen_at_200_percent_the_icon_is_sharp_and_a_long_name_keeps_its_first_letters(tmp_path):
    """On a narrow screen (300 px across, scaled to 200 %), a flow with a long name runs since yesterday, started from
    the editor: you open the list. Its icon is 18 px across, drawn with the 36 pixels of the screen that are there, and
    shows the play sign whole; its name, cut short to leave room for what the row says, still shows its first letters
    (eight or more) before the …"""
    stem = "quarterly_sales_report_for_the_board"
    path = flow(tmp_path / f"{stem}.yaml").resolve()
    (tmp_path / "narrow.py").write_text(NARROW, encoding="utf-8")
    screen = {"name": "narrow", "x": 0, "y": 0, "width": 300, "height": 600, "logicalDpi": 96, "dpr": 2}
    (tmp_path / "screen.json").write_text(json.dumps({"screens": [screen]}), encoding="utf-8")
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen:configfile=screen.json",  # (a relative path: no C:)
                   "TASKLOOM_HOME": str(tmp_path / "home")}
    environment.pop("QT_SCALE_FACTOR", None)
    if sys.platform == "win32":  # Qt's offscreen platform finds no fonts there otherwise
        environment.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    began = yesterday_evening().isoformat(timespec="seconds")
    done = subprocess.run([sys.executable, "narrow.py", str(ROOT), str(path), str(tmp_path), began], env=environment,
                          cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    shown = json.loads(done.stdout.splitlines()[-1])
    assert (shown["button"], shown["screen"], shown["says"]) == (
        "1 running", 300, f"running since {yesterday_evening():%Y-%m-%d %H:%M:%S} (run #1)"), shown
    icon = QImage(str(tmp_path / "icon.png"))
    assert (icon.width() / shown["ratio"], icon.height() / shown["ratio"], shown["ratio"]) == (ICON, ICON, 2), (
        icon.size(), shown)
    assert drawn(QPixmap.fromImage(icon)) == "editor"
    cut = shown["name"].removesuffix("…")
    assert shown["name"].endswith("…") and len(cut) >= 8 and stem.startswith(cut), shown
