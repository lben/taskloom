"""What is wrong is written in red, and only that (docs/promises/everyday-fixes.yaml, FX-8): on the Parameters panel, on
the Flow tab and in a question's box, in the light and in the dark theme; what a block's result is written in; and what
the Parameters panel keeps when you change the theme. As pixels, as the window paints them."""
from collections import Counter

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QColor, QImage, QRegion  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLineEdit  # noqa: E402

from taskloom.editor.canvas import FOOTER_H  # noqa: E402
from tests.test_ask_user_fields import asked  # noqa: E402
from tests.test_code_editor import contrast  # noqa: E402
from tests.test_everyday_mutants_params_said import FIRST, opened, said  # noqa: E402
from tests.test_paths_editor_editing import clean, flow_file, press, settle  # noqa: E402
from tests.test_paths_editor_running import MANUAL  # noqa: E402
from tests.test_theme import as_found, choose  # noqa: E402

assert as_found  # (a fixture these tests use)


def ink(widget, rect: QRect | None = None) -> QColor:
    """The colour that what is written in `rect` of `widget` (all of it, without) is painted in: the one that stands out
    most, drawn four times as large, so that thin letters show their colour whole."""
    settle()
    top, rect = widget.window(), (rect or widget.rect()).intersected(widget.rect())
    image = QImage(rect.size() * 4, QImage.Format_RGB32)
    image.setDevicePixelRatio(4)
    top.render(image, QPoint(), QRegion(QRect(widget.mapTo(top, rect.topLeft()), rect.size())))
    colours = Counter(image.pixel(x, y) for y in range(image.height()) for x in range(image.width()))
    behind = QColor.fromRgb(colours.most_common(1)[0][0])
    return max(map(QColor.fromRgb, colours), key=lambda colour: contrast(colour, behind))


def is_red(colour: QColor) -> bool:
    return colour.red() > max(colour.green(), colour.blue()) + 80


@pytest.mark.invariant("FX-8")
def test_what_is_wrong_is_red_in_both_themes_and_what_is_not_wrong_is_not(win, tmp_path):
    """A parameter's value is no whole number; the flow's schedule is right. In Light, in Dark and back in Light, chosen
    while both are shown: what is wrong with the parameter is written in red; when the flow runs next is not. The red
    text has the value just as the file has it, though it looks like HTML."""
    tab = opened(win, tmp_path, "params:\n  rows: {type: int, value: <b>7</b>}\n")
    tab.doc.add_block("trigger.schedule", 0, 200, {"cron": "0 7 * * *"})
    settle()
    red, schedule = win.parameters.error, win.flow_settings.schedule
    assert "Next scheduled run" in schedule.text()
    for theme in ("Light", "Dark", "Light"):
        choose(win, theme)
        win.right_tabs.setCurrentWidget(win.parameters)
        assert is_red(ink(red)), (theme, ink(red).name())
        win.right_tabs.setCurrentWidget(win.flow_settings)
        assert not is_red(ink(schedule)), (theme, ink(schedule).name())
    red.setSelection(0, len(red.text()))
    assert red.selectedText() == said(win) == (
        f"parameter 'rows': invalid literal for int() with base 10: '<b>7</b>'. It is on line {FIRST} of the file. "
        "Write it like this: rows: {type: int, value: 5}")
    clean(win)


@pytest.mark.invariant("FX-8")
def test_a_change_of_theme_leaves_what_the_parameters_panel_says_and_takes_what_you_type_next(win, tmp_path):
    """One value is wrong, its Preview in red. You give a parameter the name of another: the panel says that it is
    taken. You choose the other theme: it still says so. Then you type the right value: the flow has it."""
    tab = opened(win, tmp_path, "params:\n  rows: {type: int, value: lots}\n  region: {type: text, value: west}\n")
    choose(win, "Light")
    table = win.parameters.table
    table.item(1, 0).setText("rows")
    note = win.parameters.note.text()
    assert note.startswith("'rows' is the name of another parameter\n")

    choose(win, "Dark")

    assert win.parameters.note.text() == note
    table.item(0, 3).setText("7")
    assert tab.doc.data["params"]["rows"] == {"type": "int", "value": "7"} and table.item(0, 4).text() == "7"
    clean(win)


@pytest.mark.invariant("FX-8")
def test_a_question_for_a_number_answered_with_none_says_in_red_to_type_one(win, qtbot, tmp_path):
    """An Ask User block asks how many. You press OK with nothing typed: under the box it says in red to type a number,
    with an example, and still asks. You type 7: the run goes on and ends."""
    ask = {"type": "logic.ask_user", "config": {"prompt": "How many?", "kind": "number"}}
    tab = win.open_flow(flow_file(tmp_path / "ask.yaml", {"begin": MANUAL, "ask": ask}, ["begin.start -> ask.after"]))
    win.run_flow(tab)
    box = asked(qtbot, win, tab)
    assert not box.why.isVisible()

    press(box, "OK")

    assert box.isVisible() and box.why.isVisible() and box.why.text() == "Type a number, e.g. 12 or 2.5"
    assert is_red(ink(box.why)), ink(box.why).name()
    QTest.keyClicks(box.findChild(QLineEdit), "7")
    press(box, "OK")
    qtbot.waitUntil(lambda: not tab.running, timeout=60_000)
    assert tab.runs[-1].status == "success"


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("theme", ["Light", "Dark"])
def test_a_blocks_result_is_green_red_or_when_skipped_the_same_grey_as_an_old_one(win, tmp_path, theme):
    """Under a block that succeeded its result is written in green, under one that failed in red. Under one that was
    skipped it is in a grey: the one it is still in when the result is old."""
    choose(win, theme)
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {
        name: {"type": "logic.python", "config": {"code": "output = 1"}, "ui": {"x": 0, "y": 160 * k}}
        for k, name in enumerate(("load", "clean", "send"))}))

    def written(block: str) -> QColor:
        tab.scene.clearSelection()
        tab.view.centerOn(tab.scene.nodes[block])
        frame = tab.scene.nodes[block].drawn_rect()
        line = frame.adjusted(8, frame.height() - FOOTER_H + 2, -24, -5)  # (not the block's border)
        return ink(tab.view.viewport(), tab.view.mapFromScene(line).boundingRect())

    for block, status in (("load", "success"), ("clean", "failed"), ("send", "skipped")):
        tab.scene.set_status(block, status, f"{status} · 1 s")
    settle()  # (the canvas shows the flow just opened whole: it moves)
    green, red, grey = map(written, ("load", "clean", "send"))
    assert green.green() > max(green.red(), green.blue()) + 50, green.name()
    assert is_red(red), red.name()
    assert max(grey.getRgb()[:3]) - min(grey.getRgb()[:3]) < 12, grey.name()
    tab.scene.set_old({"send": ("load", 1)})
    assert written("send") == grey, (written("send").name(), grey.name())
    clean(win)
