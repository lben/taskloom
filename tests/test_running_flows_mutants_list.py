"""The list of flows at the bottom left of the editor as a user works it and sees it (docs/promises/running-flows.yaml,
RF-2; mutation survivors of taskloom/editor/running_flows.py FlowList): its keys, as a menu's (the arrow keys go from
row to row and round, the list scrolling to the row reached; Enter opens its flow; Esc closes the list); where it
opens, just above its button and all on the screen, also on a screen that is not the first; how wide and how tall it
is, with and without its scroll bar; its look in the approved mockup 4 (its own background inside a 1-pixel border,
#9a9a9a, #6b7078 in the dark theme); and a click outside it.

The editor is the real window (offscreen), driven and read as tests/test_running_flows_bar.py does, with its helpers.
On two screens it is a program of its own, on the offscreen platform given two screens."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLabel  # noqa: E402

from taskloom.config import Home  # noqa: E402
from tests.flow_list import open_list, rows  # noqa: E402
from tests.test_paths_editor_running import MANUAL, YEARLY, eventually, printing, write_blocks  # noqa: E402
from tests.test_running_flows_bar import OFFSCREEN, SOON, open_on_the_screen, says, scheduled, service_on  # noqa: E402
from tests.test_theme import as_found, choose, in_place, most_common  # noqa: E402

assert as_found  # (a fixture these tests use: each leaves the look as it found it)

ROOT = Path(__file__).resolve().parents[1]
FLOWS = ("alpha", "bravo", "charlie")
NINE = [f"flow{n}" for n in range(9)]  # a list of more than 250 pixels


def waiting(win, qtbot, tmp_path, names) -> list[Path]:
    """The flows `names`, each waiting for its time (the same one): in the list in the order of their names."""
    flows = [scheduled(win, tmp_path / f"{name}.yaml") for name in names]
    says(win, qtbot, f"{len(flows)} scheduled")
    return flows


def press(popup, *keys):
    """`keys` typed with the list open: it has the keyboard, as an open menu has."""
    for key in keys:
        QTest.keyClick(popup.windowHandle(), key)


def opens(win, qtbot, flow: Path):
    assert eventually(qtbot, lambda: win.current is not None and win.current.doc.path == flow.resolve()), \
        win.current and win.current.doc.path


def area_of(popup) -> QAbstractScrollArea:
    (area,) = popup.findChildren(QAbstractScrollArea)
    return area


def in_view(label: QLabel, area: QAbstractScrollArea) -> bool:
    """All of `label` is in the list's view, none of it scrolled away."""
    view = area.viewport()
    return view.rect().contains(QRect(label.mapTo(view, QPoint(0, 0)), label.size()))


def heading(popup) -> QLabel:
    return next(label for label in popup.findChildren(QLabel) if label.text() == "Waiting")


def on_screen(widget) -> QRect:
    return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())


def click_in(win, widget, point: QPoint):
    """A click at `point` of `widget`, as the window system brings it, so that an open list sees it first."""
    QTest.mouseClick(win.windowHandle(), Qt.LeftButton, Qt.NoModifier, widget.mapTo(win, point))


# --- its keys ---------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_the_arrow_keys_go_from_row_to_row_and_enter_opens_the_flow(win, qtbot, tmp_path):
    """Three flows wait for their time: alpha, bravo, charlie. In the open list, Down reaches the first row and Up the
    last; each goes on from the row reached, round from the last row to the first and back; Return or Enter opens the
    flow of the row reached and closes the list. Return before a row is reached does nothing; Esc closes the list and
    opens nothing, also with a row reached."""
    alpha, bravo, charlie = waiting(win, qtbot, tmp_path, FLOWS)
    down, up = Qt.Key_Down, Qt.Key_Up
    with service_on(win):
        for keys, flow in [((down,), alpha), ((up,), charlie), ((down, down), bravo), ((down,) * 4, alpha),
                           ((up, up), bravo), ((down, up), charlie), ((down, down, up), alpha)]:
            popup = open_list(win, qtbot)
            press(popup, *keys, Qt.Key_Enter if flow == charlie else Qt.Key_Return)
            opens(win, qtbot, flow)
            assert not popup.isVisible(), keys
        popup = open_list(win, qtbot)
        press(popup, Qt.Key_Return)
        qtbot.wait(300)
        assert QApplication.activePopupWidget() is popup and win.current.doc.path == alpha.resolve()
        press(popup, Qt.Key_Up, Qt.Key_Escape)
        assert eventually(qtbot, lambda: not popup.isVisible(), 2_000)
        qtbot.wait(300)
        assert win.current.doc.path == alpha.resolve()


@pytest.mark.invariant("RF-2")
def test_a_long_list_opens_at_its_top_and_scrolls_a_row_at_a_time_to_the_row_reached(win, qtbot, tmp_path):
    """31 flows wait for their time, the editor down to 800 pixels below the screen's top: the list scrolls. It opens at
    its top, its heading whole in view. Up reaches the last row: the list scrolls down to it. Down goes round to the
    first row, the list up to it, then row by row to the last: each row reached is whole in view, and when the list
    moves, it moves no further than to show it, with less than a row more below it. Closed and opened again, the list
    is at its top."""
    waiting(win, qtbot, tmp_path, [f"flow{n:02}" for n in range(31)])
    with service_on(win):
        popup = open_on_the_screen(win, qtbot, OFFSCREEN)
        area = area_of(popup)
        bar, view = area.verticalScrollBar(), area.viewport()
        assert bar.maximum() > 0 and in_view(heading(popup), area), bar.value()
        found = rows(popup)
        press(popup, Qt.Key_Up)
        assert in_view(found[-1].labels[0], area), bar.value()
        press(popup, Qt.Key_Down)
        assert in_view(found[0].labels[0], area), bar.value()
        for row in found[1:]:
            was = bar.value()
            press(popup, Qt.Key_Down)
            name = row.labels[0]
            assert in_view(name, area), (row.name, bar.value())
            if bar.value() != was:
                below = view.height() - name.mapTo(view, QPoint(0, name.height())).y()
                assert 0 <= below < name.height(), (row.name, below)
        press(popup, Qt.Key_Escape)
        popup = open_list(win, qtbot)
        assert in_view(heading(popup), area_of(popup)), area_of(popup).verticalScrollBar().value()
        popup.close()


@pytest.mark.invariant("RF-2")
def test_in_a_list_wider_than_the_screen_a_row_reached_is_shown_from_its_start(win, qtbot, tmp_path):
    """With text five times its size (on a screen 800 pixels wide; on a wider one, as many times more), a row is wider
    than the screen: the list is as wide as the screen and scrolls sideways. Scrolled to its right end, it goes back to
    its left end when an arrow key reaches a row, so that the row's clock and name are in view."""
    app = QApplication.instance()
    font = app.font()
    big = QFont(font)
    big.setPointSizeF(font.pointSizeF() * 5 * win.screen().availableGeometry().width() / OFFSCREEN)
    waiting(win, qtbot, tmp_path, FLOWS)
    app.setFont(big)
    try:
        assert eventually(qtbot, lambda: win.running_flows.font().pointSizeF() == big.pointSizeF())
        with service_on(win):
            popup = open_list(win, qtbot)
            across = area_of(popup).horizontalScrollBar()
            assert popup.width() == win.screen().availableGeometry().width() and across.isVisible()
            across.setValue(across.maximum())
            assert across.value() > 1
            press(popup, Qt.Key_Down)
            assert across.value() == 0
            popup.close()
    finally:
        app.setFont(font)


@pytest.mark.invariant("RF-2")
def test_the_row_reached_stays_reached_while_the_rows_change(win, qtbot, tmp_path):
    """Three flows wait for their time; in the open list, Up reaches the last row, charlie's. Charlie is then taken off
    its schedule: within 3 seconds the list, still open, shows alpha and bravo, and the row reached is the last of
    them: Enter opens bravo."""
    alpha, bravo, charlie = waiting(win, qtbot, tmp_path, FLOWS)
    with service_on(win):
        popup = open_list(win, qtbot)
        press(popup, Qt.Key_Up)
        win.home.set_scheduled(charlie.resolve(), False)
        assert eventually(qtbot, lambda: [row.name for row in rows(popup)] == ["alpha", "bravo"], SOON), \
            [row.name for row in rows(popup)]
        assert QApplication.activePopupWidget() is popup
        press(popup, Qt.Key_Return)
        opens(win, qtbot, bravo)


# --- its look ---------------------------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
@pytest.mark.parametrize("theme, border", [("Light", "#9a9a9a"), ("Dark", "#6b7078")])
def test_the_list_has_a_one_pixel_grey_border_round_its_own_background(win, qtbot, tmp_path, theme, border):
    """In the light and in the dark theme, as the approved mockup 4 draws it: the list's outermost pixels, on all four
    sides, are its border's grey (#9a9a9a, #6b7078 in the dark theme), and inside the border, above the first heading
    and below the last row, is the list's own background, that of its rows."""
    choose(win, theme)
    waiting(win, qtbot, tmp_path, FLOWS)
    with service_on(win):
        popup = open_list(win, qtbot)
        image = in_place(popup)
        w, h = image.width(), image.height()
        ring = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for x in (0, w - 1) for y in range(h)]
        assert {image.pixelColor(x, y).name() for x, y in ring} == {border}
        inside = [(x, y) for x in range(1, w - 1) for y in (*range(1, 6), *range(h - 6, h - 1))]
        assert {image.pixelColor(x, y).name() for x, y in inside} == {most_common(image).name()}
        popup.close()


# --- where it opens, and its size -------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_the_list_opens_just_above_its_button_and_all_on_the_screen(win, qtbot, tmp_path):
    """Three flows wait for their time. With the editor on the screen, the list opens just above the button, as a menu
    does: its left edge 2 pixels right of the button's, 2 pixels between its bottom and the button. With the editor's
    bottom 100 pixels below the screen's, the list ends at the screen's bottom edge, as near the button as the screen
    lets it be; with the button 40 pixels from the screen's right edge, the list ends at that edge. All of it is on
    the screen each time."""
    waiting(win, qtbot, tmp_path, FLOWS)
    with service_on(win):
        screen = win.screen().availableGeometry()
        popup = open_on_the_screen(win, qtbot)
        button = on_screen(win.running_flows)
        assert (popup.geometry().left(), popup.geometry().bottom()) == (button.left() + 2, button.top() - 3), \
            (popup.geometry(), button)
        popup.close()
        win.move(win.pos() + QPoint(0, 100))
        popup = open_list(win, qtbot)
        assert popup.geometry().bottom() == screen.bottom() and screen.contains(popup.geometry()), popup.geometry()
        popup.close()
        win.move(win.pos() + QPoint(screen.right() - 40 - on_screen(win.running_flows).left(), 0))
        popup = open_list(win, qtbot)
        assert popup.width() > 40
        assert popup.geometry().right() == screen.right() and screen.contains(popup.geometry()), popup.geometry()
        popup.close()


@pytest.mark.invariant("RF-2")
def test_with_room_for_it_the_list_is_just_as_high_as_its_lines(win, qtbot, tmp_path):
    """Three flows wait for their time, and there is room for their list above the button. The list is just as high
    as its lines: its heading is drawn as high as it needs, its rows all of one height (that of the tallest thing in a
    row), and there is no scroll bar."""
    waiting(win, qtbot, tmp_path, FLOWS)
    with service_on(win):
        popup = open_on_the_screen(win, qtbot)
        assert not area_of(popup).verticalScrollBar().isVisible()
        assert heading(popup).height() == heading(popup).sizeHint().height()
        heights = [label.height() for row in rows(popup) for label in row.labels]
        assert len(heights) == 6 and len(set(heights)) == 1, heights


# --- a click outside it -----------------------------------------------------------------------------------------------

@pytest.mark.invariant("RF-2")
def test_a_click_outside_the_list_closes_it_and_goes_on_to_what_is_there(win, qtbot, tmp_path):
    """With the list open, a click elsewhere in the editor (on its status bar) closes the list, and the list lets the
    click go on to what is there, as a click outside an open menu goes on; a click on the list's own button only closes
    the list: it does not go on to the button, which would open the list again. (On Windows and Linux, Qt hands such a
    click on to what is under it unless the list says not to, by Qt.WA_NoMouseReplay; the offscreen platform the tests
    run on hands no click on, so the test reads what the list says.)"""
    waiting(win, qtbot, tmp_path, FLOWS)
    with service_on(win):
        popup = open_list(win, qtbot)
        bar = win.statusBar()
        click_in(win, bar, QPoint(bar.width() - 10, bar.height() // 2))
        assert eventually(qtbot, lambda: QApplication.activePopupWidget() is None, 2_000)
        assert not popup.testAttribute(Qt.WA_NoMouseReplay)
        popup = open_list(win, qtbot)
        click_in(win, win.running_flows, win.running_flows.rect().center())
        qtbot.wait(500)
        assert QApplication.activePopupWidget() is None and popup.testAttribute(Qt.WA_NoMouseReplay)


# --- on a second screen, and with little room above the button ------------------------------------------------------
# (In a second program, with two screens. The offscreen platform the tests run on puts a window whose top is less than 2
# pixels down the desktop 2 pixels lower, as a list that reaches the top of the first screen: the second starts lower.)

SCREENS = [{"name": "first", "x": 0, "y": 0, "width": 800, "height": 800, "dpr": 1},
           {"name": "second", "x": 800, "y": 100, "width": 800, "height": 800, "dpr": 2}]  # (right of the first)
ROOMS = [600, -5, 200, 199]  # pixels of the second screen above the button, less 2 (-5: 5 fewer than the list needs)
ON_THE_SECOND_SCREEN = """
import json, sys, time
from pathlib import Path
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QMessageBox
from taskloom.config import Home
from taskloom.editor.window import MainWindow
from tests.flow_list import rows

app = QApplication([])
shown = []  # (a message box would wait for a click)
for name in ("information", "warning", "question"):
    setattr(QMessageBox, name, staticmethod(lambda *a, **k: shown.append(a[1:3]) or QMessageBox.No))
MainWindow.start_scheduler = lambda self, by_you=False: None  # (no real scheduler service, as in the tests' editor)
win = MainWindow(Home(Path(sys.argv[1])))
win.resize(700, 500)
win.show()


def until(check):
    end = time.monotonic() + 60
    while not check():
        if time.monotonic() > end:
            sys.exit(f"timed out: {win.running_flows.text()!r}, {shown}")
        app.processEvents()
        time.sleep(0.02)


def seen_in(popup):
    (area,) = popup.findChildren(QAbstractScrollArea)
    bar, view = area.verticalScrollBar(), area.viewport()
    texts = [row.labels[-1] for row in rows(popup)]
    return {"list": popup.geometry().getRect(), "scrolls": bar.isVisible(),
            "across": area.horizontalScrollBar().isVisible(),
            "end": bar.mapTo(popup, QPoint(0, 0)).x() if bar.isVisible() else popup.width() - 1,
            "widest": max(label.sizeHint().width() for label in texts),
            "texts": sorted({(label.width(), label.mapTo(popup, QPoint(label.width(), 0)).x()) for label in texts}),
            "whole": all(view.rect().contains(QRect(row.labels[0].mapTo(view, QPoint(0, 0)), row.labels[0].size()))
                         for row in rows(popup)),
            "icons": [(row.icon.width(), row.icon.devicePixelRatio()) for row in rows(popup) if row.icon is not None]}


screen = app.screens()[1].availableGeometry()
until(lambda: win.running_flows.text() == sys.argv[2])
seen, full = [], 0
for room in json.loads(sys.argv[3]):
    room = full + room if room < 0 else room
    for _ in range(2):  # (a window put less than 2 pixels down the desktop lands 2 lower; moved again, it is right)
        button = win.running_flows.mapToGlobal(QPoint(0, 0))
        win.move(screen.left() + 20, win.y() + screen.top() + room + 2 - button.y())
    until(lambda: win.screen() == app.screens()[1])
    QTest.mouseClick(win.running_flows, Qt.LeftButton)
    until(lambda: QApplication.activePopupWidget() is not None)
    popup = QApplication.activePopupWidget()
    end = time.monotonic() + 0.3
    until(lambda: time.monotonic() > end)
    button = QRect(win.running_flows.mapToGlobal(QPoint(0, 0)), win.running_flows.size())
    seen.append({"room": room, "screen": screen.getRect(), "button": button.getRect(), **seen_in(popup)})
    full = full or popup.height()
    popup.close()
print(json.dumps({"seen": seen, "message boxes": shown}))
"""


@pytest.fixture(scope="module")
def on_the_second_screen(tmp_path_factory):
    """Nine flows wait for their time, and the editor is on the second screen; for each of ROOMS, the editor is moved
    to have that room above its button, and the list is opened and read."""
    folder = tmp_path_factory.mktemp("second_screen")
    home = Home(folder / "home")
    for name in NINE:
        flow = write_blocks(folder / f"{name}.yaml", {"manual": MANUAL, "timer": YEARLY, "work": printing("hi")},
                            ["manual.start -> work.after", "timer.start -> work.after"])
        home.set_scheduled(flow.resolve(), True)
    config = folder / "screens.json"
    config.write_text(json.dumps({"screens": [{**each, "logicalDpi": 96, "logicalBaseDpi": 96} for each in SCREENS]}))
    # (Qt splits the platform's options at each colon, so the config file is named bare, from its own folder: a full
    # path on Windows has one after its drive. Qt's own fatal message goes to stderr, not to a debugger, on Windows too.)
    env = {**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={config.name}", "QT_FORCE_STDERR_LOGGING": "1",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")]))}
    program = [sys.executable, "-c", ON_THE_SECOND_SCREEN, str(home.root), "9 scheduled", json.dumps(ROOMS)]
    done = subprocess.run(program, cwd=folder, env=env, capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, done.stderr[-3000:]
    told = json.loads(done.stdout.strip().splitlines()[-1])
    assert told["message boxes"] == []
    return told["seen"]


def as_wide_as_its_rows(seen):
    """Nothing of a row is cut on the right (there is no scroll bar across), and there is no room to spare: the longest
    text after a name, with its own margin, ends where the scroll bar starts, else at the border."""
    assert not seen["across"] and seen["texts"] == [[seen["widest"], seen["end"]]], seen


@pytest.mark.invariant("RF-2")
def test_on_a_second_screen_the_list_is_on_it_with_sharp_icons(on_the_second_screen):
    """Two screens: the second right of the first, with twice as many pixels to a point. Nine flows wait for their
    time, and the editor is on the second screen. However much room there is above the button, the list opens on
    that screen, all of it on it. With room for it, it is just above the button, its clocks drawn for that screen: 36
    pixels across for their 18 points, so they are sharp. (Once it has shown a window, the offscreen platform says it
    has 1 pixel to a point, so the clocks are read the first time the list opens.)"""
    for seen in on_the_second_screen:
        assert QRect(*seen["screen"]) == QRect(800, 100, 800, 800)
        assert QRect(*seen["screen"]).contains(QRect(*seen["list"])), seen
    roomy = on_the_second_screen[0]
    assert roomy["icons"] and set(map(tuple, roomy["icons"])) == {(36, 2.0)}, roomy["icons"]
    shown, button = QRect(*roomy["list"]), QRect(*roomy["button"])
    assert (shown.left(), shown.bottom()) == (button.left() + 2, button.top() - 3), (shown, button)


@pytest.mark.invariant("RF-2")
def test_with_little_room_above_its_button_the_list_opens_over_it(on_the_second_screen):
    """Nine flows wait for their time: their list is more than 250 pixels high. With room for it above the button, it
    has no scroll bar and is as wide as its rows. With 5 pixels too few, and with 200, it takes the room there is,
    just above the button, and scrolls, as wide as its rows and its scroll bar. With 199, it opens at the top of the
    screen at its full height, every row whole in view, over the button, rather than as a strip of a few rows."""
    roomy, *short, least = on_the_second_screen
    full = roomy["list"][3]
    assert full > 250 and not roomy["scrolls"]
    as_wide_as_its_rows(roomy)
    for seen in short:
        room, button = seen["room"], QRect(*seen["button"])
        assert button.top() - 2 - seen["screen"][1] == room, seen
        assert QRect(*seen["list"]) == QRect(button.left() + 2, button.top() - 2 - room, seen["list"][2], room), seen
        assert seen["scrolls"], seen
        as_wide_as_its_rows(seen)
    assert [seen["room"] for seen in short] == [full - 5, 200]
    screen = QRect(*least["screen"])
    assert least["room"] == 199 and QRect(*least["button"]).top() - 2 - screen.top() == 199, least
    assert (least["list"][1], least["list"][3]) == (screen.top(), full), least
    assert not least["scrolls"] and least["whole"], least
