"""Proofs: the box in which you type an input's value stays beside it and closes with Esc or a click; the hand button,
Fit, each flow's own zoom and place, and a Loop's menu; and the shapes under Annotations. See README.md here."""

import json

import pytest
import yaml
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit

from proofs.conftest import choose, menu_item
from proofs.test_proof_failure_inputs import finished, open_flow, press_run_now
from proofs.test_proof_preview_long_error import in_window
from tests.test_canvas_hand_and_view import (ADD_TEXT, PASTE, assert_view, click_fit, drag, fit_button, hand,
                                             hand_button, look_at, on_canvas, started_again, view_of)
from tests.test_paths_editor_editing import clean, menu
from tests.test_shapes import grab, handle, press_key, pull, put, row, select, set_look
from tests.test_theme import as_found
from tests.test_theme import choose as choose_theme
from tests.test_typed_values_editor import VALUE_FIELD, box_for, check_beside, fill_in, open_box, settle, zoom
from tests.test_zoom_panes import closed

assert as_found  # (a fixture these proofs use: it leaves the look as it found it)
BLUE = "#0070c0"  # one of the colours the colour button lists


def python(code: str, x: int, y: int, holes=(), **more) -> dict:
    return {"type": "logic.python", "ui": {"x": x, "y": y}, **more,
            "config": {"inputs": list(holes), "outputs": ["output"], "code": f"output = {code}"}}


FLOW = {"blocks": {
    "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
    "load_orders": python("[12, 45, 7, 31]", 260, 0),
    "late_orders": python("[o for o in orders if o > days]", 560, 0, ["orders", "days"], inputs={
        "days": {"type": "int", "value": 10}})},
    "edges": ["start.start -> load_orders.after", "load_orders.output -> late_orders.orders"]}
LOOPED = {"blocks": {
    **FLOW["blocks"],
    "each_order": {"type": "logic.loop", "ui": {"x": 260, "y": 260, "width": 760, "height": 360}},
    "ask_for_it": python("f'where is {item}?'", 520, 380, ["item"], inside="each_order")},
    "edges": [*FLOW["edges"], "late_orders.output -> each_order.items", "each_order.item -> ask_for_it.item",
              "ask_for_it.output -> each_order.result"]}
SHOP = {"blocks": {
    "start": {"type": "trigger.manual", "ui": {"x": 0, "y": 0}},
    "load_orders": python("[12, 45, 7, 31]", 260, 0),
    "clean": python("sorted(orders)", 520, 0, ["orders"]),
    "report": python("len(orders)", 780, 0, ["orders"])},
    "edges": ["start.start -> load_orders.after", "load_orders.output -> clean.orders",
              "clean.output -> report.orders"]}


def places(tab) -> dict:
    """Where each block is on the canvas, as the flow holds it."""
    return {name: (block["ui"]["x"], block["ui"]["y"]) for name, block in tab.doc.blocks.items()}


def middle(tab, block: str) -> QPointF:
    return tab.scene.nodes[block].sceneBoundingRect().center()


def on_screen(win, tab) -> dict:
    """Where the middle of each block is in the window."""
    corner = in_window(win, tab.view).topLeft()
    return {name: corner + tab.view.mapFromScene(middle(tab, name)) for name in tab.doc.blocks}


def test_the_value_box_stays_beside_its_input_and_closes(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("The box in which you type an input's value stays beside it, and closes with Esc or a click",
              "I expect that if I hit Esc or if I click outside it on the canvas it needs to dissapear. Also if I move "
              "around the canvas or resize it doesn't move alongside its block, it should be by the blocks side at "
              "any time its open")
    p.idea("The box that a double-click on an input's hole opens stays beside that hole: while you move or zoom the "
           "canvas, make the window smaller, or move the block. With the hole out of view it hides, and it comes back "
           "with it, with what you had typed.")
    p.idea("Esc closes it, wherever you were typing in the window, and so does a click anywhere on the canvas. What "
           "you typed and did not keep with Enter is then dropped.")
    p.why_simplest("The box is put beside its hole again each time the canvas scrolls, zooms or changes its size, or "
                   "something on it changes. That is one rule for every button, key and drag that moves the canvas or "
                   "the block.")
    p.alternative("Close the box as soon as the canvas moves",
                  "You often move the canvas to look at another block for the value you are typing, and you would lose "
                  "it.")
    p.alternative("Keep what you typed when you click on the canvas",
                  "A click elsewhere would then change the flow without your saying so. Enter keeps it, as before.")
    p.fits("An open menu or find bar takes the first Esc, as everywhere; the next one closes the box.")

    p.step("Open late.yaml and double-click the hole days of the block late_orders, whose value is 10. Type 25, and do "
           "not press Enter.")
    tab = open_flow(win, monkeypatch, tmp_path / "late.yaml", FLOW)
    menu(win, "Save").trigger()
    box = box_for(qtbot, win, tab, "late_orders", "days")
    fill_in(box, "int", "25")
    held = {"days": {"type": "int", "value": 10}}
    p.shot(win, "① The box is beside the hole days of ② late_orders, with 25 typed in it.",
           highlight=[box, "late_orders"], badges=True, zoom=[box, "late_orders"])
    check_beside(tab, box, "late_orders", "days")

    p.step("Drag the canvas with the middle mouse button, zoom to 140%, and drag the block down.")
    empty = QPoint(200, tab.view.viewport().height() - 60)
    drag(tab, empty, empty + QPoint(90, -40), Qt.MiddleButton)
    zoom(tab, 140)
    tab.view.centerOn(middle(tab, "late_orders") + QPointF(-60, 60))
    settle()
    title = tab.view.mapFromScene(tab.scene.nodes["late_orders"].mapToScene(QPointF(60, 10)))
    drag(tab, title, title + QPoint(-40, 60))
    box = open_box(win)
    p.shot(win, "The canvas and the block are elsewhere now, and larger: ① the box is still beside the hole of ② "
                "late_orders, with what you typed.", highlight=[box, "late_orders"], badges=True,
           zoom=[box, "late_orders"])
    check_beside(tab, box, "late_orders", "days")
    p.check("① The box is beside its hole and still holds 25", box.findChild(QLineEdit, VALUE_FIELD).text() == "25")

    p.step("Scroll until the block is out of view, and back.")
    down = tab.view.verticalScrollBar()
    top = down.value()
    down.setValue(top + tab.view.viewport().height())
    settle()
    p.check("With its hole out of view, the box does not show", open_box(win) is None)
    down.setValue(top)
    settle()
    p.check("Back in view, the box is there again with 25",
            open_box(win) is not None and open_box(win).findChild(QLineEdit, VALUE_FIELD).text() == "25")
    check_beside(tab, open_box(win), "late_orders", "days")

    p.step("Click into the search box of the Blocks list, at the top left, and press Esc.")
    search = win.palette_panel.findChild(QLineEdit)
    QTest.mouseClick(search, Qt.LeftButton)
    p.check("The keyboard is in the search box, not in the value's", win.focusWidget() is search)
    QTest.keyClick(search, Qt.Key_Escape)
    settle()
    p.shot(win, "① Esc closed the box, though the keyboard was in ② the search box: late_orders shows no box, and its "
                "input days still holds 10.", highlight=["late_orders", search], badges=True, zoom=["late_orders"])
    p.check("① The box is closed and the value is the one before, 10",
            open_box(win) is None and tab.doc.blocks["late_orders"]["inputs"] == held)

    p.step("Open the box again, type 25, and click an empty part of the canvas.")
    fill_in(box_for(qtbot, win, tab, "late_orders", "days"), "int", "25")
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(30, tab.view.viewport().height() - 30))
    settle()
    p.check("The click closed it too, and the value is still 10",
            open_box(win) is None and tab.doc.blocks["late_orders"]["inputs"] == held)
    clean(win)


def test_move_the_canvas_with_a_hand_and_find_it_as_you_left_it(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("A hand to move the canvas, Fit, and each flow at the zoom and place you left it",
              "Add a pan button (hand icon) to the left of the zoom controls, off by default so that I can select when "
              "pan is off but can pan over the canvas when pan is on (similar to mouse middle button click) — "
              "Remember the zoom(s) amounts across app restarts (including updates) across the whole app")
    p.idea("Left of the zoom is a hand. Off, the mouse selects and moves blocks, as before. On, dragging with the left "
           "button moves the canvas from wherever you start, also on a block, and changes nothing in the flow.")
    p.idea("Fit, beside it, shows the whole flow. A flow you never opened before opens so.")
    p.idea("Each flow opens with the zoom and at the place you left it, also after Taskloom is closed, started again "
           "or updated.")
    p.idea("A right-click on any empty part inside a Loop opens the Loop's menu, not only on its title, and that menu "
           "has Add text here and Paste too, which put the text, or what you copied, where you clicked.")
    p.why_simplest("The hand is off in every flow that opens, so a click never surprises you. The middle button moves "
                   "the canvas with the hand on and off.")
    p.why_simplest("The zoom and the place are kept by flow file with the editor's other settings, not in the flow: "
                   "looking at a flow does not change it.")
    p.alternative("Keep one zoom for all flows",
                  "A large flow and a small one need different ones: you would set it again on each tab.")
    p.alternative("Hold the space bar to move the canvas, as drawing programs do",
                  "It is nowhere on the screen, so you have to know it. You asked for a button.")
    p.fits("If the place you left has nothing to see any more, e.g. somebody else moved the blocks, the flow opens "
           "whole.")
    tab = open_flow(win, monkeypatch, tmp_path / "late.yaml", LOOPED)
    menu(win, "Save").trigger()
    look_at(tab, 100, middle(tab, "load_orders") + QPointF(160, 120))
    kept = tab.doc.path.read_bytes()

    p.step("Open late.yaml, set its zoom to 100%, click the hand, and drag from the block load_orders to the left and "
           "up.")
    was, seen = places(tab), on_screen(win, tab)
    p.check("The hand is off as the flow opens", not hand_button(tab).isChecked())
    hand(tab, True)
    start = tab.view.mapFromScene(middle(tab, "load_orders"))
    drag(tab, start, start + QPoint(-110, -60))
    p.shot(win, "① The hand is on, left of the zoom. ② Dragging from load_orders moved the whole canvas: every block "
                "went the same way, and none was moved in the flow or selected.",
           highlight=[hand_button(tab), "load_orders"], badges=True, zoom=[tab.view.zoom_bar])
    now = on_screen(win, tab)
    p.check("② load_orders is where the mouse took it on the screen, 110 pixels left and 60 up, and every other block "
            "went the same way", all((now[b] - seen[b] - QPoint(-110, -60)).manhattanLength() <= 4 for b in seen))
    p.check("Nothing in the flow changed, and nothing is selected",
            places(tab) == was and not tab.doc.dirty and tab.scene.selected_block_ids() == [])

    p.step("Click the hand again to turn it off, then Fit.")
    hand(tab, False)
    click_fit(tab)
    p.shot(win, "① Fit shows the whole flow: every block is in view.", highlight=[fit_button(tab)], badges=True,
           zoom=[tab.view.zoom_bar])
    canvas = tab.view.viewport().rect()
    p.check("① Every block is in view", all(
        canvas.contains(tab.view.mapFromScene(node.drawn_rect()).boundingRect()) for node in tab.scene.nodes.values()))

    p.step("Set the zoom to 100% again, and right-click an empty part inside the Loop each_order, far from its title.")
    look_at(tab, 100, middle(tab, "ask_for_it"))
    spot = QPointF(420, 560)

    def in_the_menu(shown):
        items = [a.text() for a in shown.actions() if not a.isSeparator()]
        p.shot(shown, "The Loop's own menu opens there, ① with Add text here and Paste at its end.", over=win,
               highlight=[[menu_item(shown, ADD_TEXT), menu_item(shown, PASTE)]], badges=True, zoom=[shown])
        p.check("It is the Loop's menu, ① with Add text here and Paste at its end",
                "Results of this block…" in items and items[-2:] == [ADD_TEXT, PASTE])
        choose(shown, ADD_TEXT)

    p.while_open(lambda: right_click_at(tab, spot), in_the_menu)
    (note,) = tab.doc.notes.values()
    p.check("Add text here put a text where you clicked",
            abs(note["x"] - spot.x()) <= 2 and abs(note["y"] - spot.y()) <= 2)
    menu(win, "Undo").trigger()

    p.step("Zoom in on ask_for_it, to 170%, and quit Taskloom. Start it again.")
    look_at(tab, 170, middle(tab, "ask_for_it"))
    menu(win, "Save").trigger()
    left = view_of(tab)
    closed(win)
    again = started_again(qtbot, win.home.root)
    try:
        assert_view(again.current, left, "the flow, in Taskloom started again,")
        p.shot(again, "Taskloom started again: late.yaml is open as you left it, ① at 170% and ② on ask_for_it.",
               highlight=[again.current.view.zoom_bar, "ask_for_it"], badges=True, zoom=[again.current.view.zoom_bar])
        p.check("The zoom and the place are those you left", again.current.view.zoom_bar.percent.text() == "170%")
        p.check("The flow file does not hold them: it is as it was saved",
                again.current.doc.path.read_bytes() == kept)
    finally:
        closed(again)


def right_click_at(tab, spot: QPointF):
    """Right-click the canvas at the flow's `spot` (opens a menu, which waits: see Proof.while_open)."""
    at, viewport = on_canvas(tab, spot), tab.view.viewport()
    QApplication.sendEvent(viewport, QContextMenuEvent(QContextMenuEvent.Mouse, at, viewport.mapToGlobal(at)))


@pytest.mark.usefixtures(as_found.__name__)
def test_an_arrow_and_a_box_explain_a_flow(proof, win, qtbot, tmp_path, monkeypatch):
    p = proof("An arrow and a Box on the canvas, to explain a flow",
              "Add drawing tools like arrows under the Notes group — My bad, remove box and ellipse and just keep "
              "rounded box from those 3")
    p.idea("The group Notes of the Blocks list is now Annotations: Text, as before, and with it Arrow and Box, a frame "
           "with rounded corners. You drag them onto the canvas, or double-click them, like a block.")
    p.idea("Properties sets a shape's colour and thickness, a dashed line, and an arrow's heads. Drag its handles to "
           "size it.")
    p.idea("A shape never runs and takes no line. It is in the flow file, so whoever opens the flow sees it.")
    p.idea("A Box is behind the blocks and you grab it by its frame, so a click inside it reaches what is there. "
           "Moving it moves what lies wholly inside.")
    p.why_simplest("Shapes are kept where the texts were already kept, so copy, paste, Undo, Save and Commit History "
                   "treat them as they do a text.")
    p.alternative("A drawing mode, with a toolbar of its own",
                  "One more mode to go into and out of, when dragging from the list is how a block or a text gets on "
                  "the canvas.")
    p.alternative("A Box that you grab anywhere inside",
                  "Every click on the empty canvas between the blocks in it would grab the Box instead.")
    p.alternative("Tie a Box to its blocks when you draw it",
                  "You would have to add and take out blocks. What lies inside is what you see inside.")
    p.fits("A shape with no colour of its own is drawn in one that reads well in the light and in the dark theme.")
    tab = open_flow(win, monkeypatch, tmp_path / "shop.yaml", SHOP)
    menu(win, "Save").trigger()
    look_at(tab, 75, QPointF(480, 100))
    was = places(tab)

    p.step("Open shop.yaml, set its zoom to 75%, and drag Box, at the end of the Blocks list, under Annotations, onto "
           "the canvas. Then drag its corners until it is around load_orders and clean, and choose blue as its Colour "
           "in Properties.")
    put(win, tab, "Box", QPointF(480, 160))
    (box,) = tab.doc.notes
    select(win, tab, tab.doc.notes[box])
    for which, x, y in (("top left", 230, -60), ("bottom right", 730, 140)):
        a = handle(tab.doc.notes[box], which)
        pull(tab, a, (QPointF(x, y) - a).toPoint() * 0.75)  # (the canvas is at 75%)
    select(win, tab, tab.doc.notes[box])
    set_look(win, "Colour", BLUE)
    win.palette_panel.tree.scrollToBottom()
    settle()
    p.shot(win, "① The group Annotations of the Blocks list, with Text, Arrow and Box. ② The Box is around load_orders "
                "and clean, in blue, and behind them.",
           highlight=[annotations(win), shown_at(win, tab, box)], badges=True, zoom=[shown_at(win, tab, box)])
    p.check("② The Box has your colour, lies behind the blocks, and those are where they were",
            tab.doc.notes[box]["color"] == BLUE and places(tab) == was
            and tab.scene.note_items[box].zValue() < tab.scene.nodes["clean"].zValue())

    p.step("Drag Arrow onto the canvas, under report.")
    put(win, tab, "Arrow", QPointF(860, 200))
    settle()
    (arrow,) = set(tab.doc.notes) - {box}
    parts = {part.text(): part for kind in (QLabel, QCheckBox) for part in win.properties.findChildren(kind)}
    panel = in_window(win, win.properties)
    panel.setBottom(in_window(win, parts["Dashed"]).bottom())
    p.shot(win, "① The arrow, just put on the canvas, is selected, and ② Properties shows what you can set of it: its "
                "heads, its colour, its thickness and Dashed.",
           highlight=[shown_at(win, tab, arrow), panel], badges=True, zoom=[shown_at(win, tab, arrow), panel])
    p.check("① The arrow is selected; ② Properties has its heads, colour, thickness and Dashed",
            tab.scene.note_items[arrow].isSelected() and {"Heads", "Colour", "Thickness", "Dashed"} <= set(parts))

    p.step("Click clean, inside the Box. Then drag the Box by the top of its frame, down.")
    QTest.mouseClick(tab.view.viewport(), Qt.LeftButton, Qt.NoModifier, tab.view.mapFromScene(middle(tab, "clean")))
    settle()
    p.check("A click inside the Box reaches the block there", tab.scene.selected_block_ids() == ["clean"])
    pull(tab, grab(tab.doc.notes[box]), QPoint(0, 75))
    now = places(tab)
    p.shot(win, "① The Box took load_orders and clean with it, as they lie inside it. ② start and ③ report stayed.",
           highlight=[shown_at(win, tab, box), "start", "report"], badges=True)
    p.check("load_orders and clean moved by the same way down; start and report did not move",
            now["start"] == was["start"] and now["report"] == was["report"]
            and {now[b][1] - was[b][1] for b in ("load_orders", "clean")} == {100}
            and all(now[b][0] == was[b][0] for b in ("load_orders", "clean")))

    p.step("Save the flow, choose Tools > Settings…, and Dark as the Theme.")
    menu(win, "Save").trigger()
    tab.scene.clearSelection()
    settle()
    light = tones(win, shown_at(win, tab, arrow))
    choose_theme(win, "Dark")
    settle()
    p.shot(win, "The dark theme: ① the Box keeps the blue you chose; ② the arrow, which has no colour of its own, is "
                "drawn lighter, so it reads on the dark canvas.",
           highlight=[shown_at(win, tab, box), shown_at(win, tab, arrow)], badges=True,
           zoom=[shown_at(win, tab, box), shown_at(win, tab, arrow)])
    dark = tones(win, shown_at(win, tab, arrow))
    p.check("② The arrow was dark on a light canvas, and is light on the dark one",
            light[0] > 160 and light[1] < 96 and dark[0] < 96 and dark[1] > 160)
    p.check("Neither shape changed in the flow", tab.doc.notes[box]["color"] == BLUE
            and "color" not in tab.doc.notes[arrow] and not tab.doc.dirty)
    choose_theme(win, "Light")

    p.step("Choose the theme Light again, and press ▶ Run now. Then click the Box and the arrow, delete each with Del, "
           "save, and press ▶ Run now again.")
    held = yaml.safe_load(tab.doc.path.read_text(encoding="utf-8"))
    press_run_now(win)
    runs = [finished(qtbot, tab, 1)]
    results = [gave(tab, runs[0])]
    win.activateWindow()  # (Del is a shortcut: it works in the active window)
    qtbot.waitUntil(lambda: QApplication.activeWindow() is win, timeout=5_000)
    for note in (box, arrow):
        select(win, tab, tab.doc.notes[note])
        press_key(tab, Qt.Key_Delete)
    menu(win, "Save").trigger()
    press_run_now(win)
    runs.append(finished(qtbot, tab, 2))
    results.append(gave(tab, runs[1]))
    p.text("The shapes in the flow file, before you deleted them", yaml.safe_dump({"notes": held["notes"]},
                                                                                 sort_keys=False))
    p.text("What each block gave, with the two shapes and without them", "\n".join(
        f"{name:<14}{with_them:<36}{without}" for name, with_them, without in [
            ("", f"run {runs[0]}, with them", f"run {runs[1]}, without them"),
            *((name, results[0].get(name, "-"), results[1].get(name, "-")) for name in was)]))
    without = yaml.safe_load(tab.doc.path.read_text(encoding="utf-8"))
    p.check("The second flow file is the first one without the shapes",
            len(held["notes"]) == 2 and not without.pop("notes", None)
            and without == {key: value for key, value in held.items() if key != "notes"})
    p.check("The run with the shapes knows only the blocks: all four succeeded, and the shapes are not in it",
            {name: said.split(":")[0] for name, said in results[0].items()} == dict.fromkeys(was, "success"))
    p.check("Each block ended the same in both runs and gave the same", runs[0] != runs[1] and results[0] == results[1]
            and results[0]["report"] == "success: 4")


def gave(tab, run: int) -> dict[str, str]:
    """How each block ended in the run, and what it gave (not of the start block: it gives the time)."""
    return {name: ": ".join([info["status"], *(json.dumps(json.loads(given)) for given in info["previews"].values()
                                               if name != "start")])
            for name, info in tab.block_info.items() if info["run_id"] == run}


def annotations(win) -> QRect:
    """The group Annotations of the list of blocks, with its heading, in the window's pixels."""
    tree, rect = win.palette_panel.tree, QRect()
    for item in (row(win, "Text").parent(), *(row(win, title) for title in ("Text", "Arrow", "Box"))):
        rect |= tree.visualItemRect(item)
    return rect.adjusted(-rect.left(), 7, 0, 0).translated(in_window(win, tree.viewport()).topLeft())


def tones(win, place: QRect) -> tuple[int, int]:
    """How light the canvas is in a part of the window, 0 to 255, and what is drawn there."""
    image = win.grab(place).toImage()
    seen = sorted(image.pixelColor(x, y).lightness() for x in range(image.width()) for y in range(image.height()))
    canvas = seen[len(seen) // 2]
    return canvas, max(seen[0], seen[-1], key=lambda tone: abs(tone - canvas))


def shown_at(win, tab, note: str) -> QRect:
    """Where a shape is drawn, in the window's pixels."""
    held = tab.doc.notes[note]
    corner = QPointF(held["x"], held["y"])
    rect = QRect(tab.view.mapFromScene(corner),
                 tab.view.mapFromScene(corner + QPointF(held["width"], held["height"]))).normalized()
    return rect.translated(in_window(win, tab.view.viewport()).topLeft()).adjusted(-6, -6, 6, 6)
