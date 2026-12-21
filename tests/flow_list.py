"""The list of flows at the bottom left of the editor (its button: MainWindow.running_flows), opened and read as a user
does: a click opens it, and what it says is read from its headings and labels on screen, row by row. Every test that
looks at the list does it through here, so what the list is made of is known in this one place."""

from collections import Counter
from dataclasses import dataclass

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QWidget


@dataclass
class Row:
    under: str  # the heading above it: "Running now" or "Waiting"
    icon: QPixmap | None
    name: str
    says: str  # its text after the name
    tips: str  # the tooltips of its labels
    labels: list[QLabel]  # the name's, and those after it

    @property
    def kind(self) -> str | None:
        """How its run was started, as its icon says: "editor", "terminal" or "schedule"."""
        return None if self.icon is None else drawn(self.icon)


def drawn(icon: QPixmap) -> str:
    """What the drawing on the icon's coloured square is, told by where its lines reach: a play sign ("editor") points
    to the right; a clock ("schedule") is round, so in no corner; >_ ("terminal") has its underscore at the bottom
    right."""
    image = icon.toImage().convertToFormat(QImage.Format_ARGB32)
    pixels = {(x, y): image.pixelColor(x, y) for y in range(image.height()) for x in range(image.width())}
    solid = {at: color.getRgb()[:3] for at, color in pixels.items() if color.alpha() == 255}
    (square, _), = Counter(solid.values()).most_common(1)
    unlike = {at: sum(abs(a - b) for a, b in zip(color, square)) for at, color in solid.items()}
    ink = [at for at, by in unlike.items() if by > max(unlike.values()) / 2]
    left, right = min(x for x, _ in ink), max(x for x, _ in ink)
    top, bottom = min(y for _, y in ink), max(y for _, y in ink)
    near = max((right - left) / 10, 1)

    def reaches(x, y) -> bool:
        return any(abs(a - x) <= near and abs(b - y) <= near for a, b in ink)

    if reaches(right, bottom) and not reaches(right, top):
        return "terminal"
    return {(True, True): "editor", (False, False): "schedule"}.get(
        (reaches(left, top), reaches(left, bottom)) if not reaches(right, top) else None, "none of the three")


def open_list(win, qtbot) -> QWidget:
    """Click the button; the list that opens."""
    opened = []

    def look():
        popup = QApplication.activePopupWidget()
        if popup is not None and popup not in opened:
            opened.append(popup)
            if isinstance(popup, QMenu):  # (a menu holds the click up until it closes)
                popup.close()

    looking = QTimer(interval=50)
    looking.timeout.connect(look)
    looking.start()
    QTest.mouseClick(win.running_flows, Qt.LeftButton)
    qtbot.waitUntil(lambda: bool(opened), timeout=5_000)
    looking.stop()
    return opened[-1]


def rows(popup: QWidget) -> list[Row]:
    """The rows of the open list, top to bottom, also those further down a long one."""
    if isinstance(popup, QMenu):
        return [Row("", None if action.icon().isNull() else action.icon().pixmap(18, 18),
                    *action.text().partition("  ·  ")[::2], "", []) for action in popup.actions()]
    labels = [label for label in popup.findChildren(QLabel) if label.isVisibleTo(popup)]
    at = {label: QRect(label.mapTo(popup, label.rect().topLeft()), label.size()) for label in labels}
    lines: list[list[QLabel]] = []
    for label in sorted(labels, key=lambda each: at[each].center().y()):
        if lines and at[label].center().y() - at[lines[-1][0]].center().y() < label.height() / 2:
            lines[-1].append(label)
        else:
            lines.append([label])
    found, heading = [], ""
    for line in lines:
        line.sort(key=lambda each: at[each].x())
        texts = [label for label in line if label.text()]
        if len(texts) == 1:
            heading = texts[0].text()
        elif texts:
            before = line[:line.index(texts[0])]  # left of the name
            icon = next((label.pixmap() for label in before if not label.pixmap().isNull()), None)
            found.append(Row(heading, icon, texts[0].text(), " ".join(label.text() for label in texts[1:]),
                             "\n".join(label.toolTip() for label in line), texts))
    return found


def listed(win, qtbot) -> list[Row]:
    """Open the list, read it, and close it again."""
    popup = open_list(win, qtbot)
    found = rows(popup)
    popup.close()
    return found


def the_row(found: list[Row], name: str) -> Row:
    (row,) = [r for r in found if r.name == name] or [None]
    assert row is not None, f"no row of {name}: {[(r.under, r.name, r.says) for r in found]}"
    return row


def click_flow(popup: QWidget, name: str):
    """Click the row of the flow `name` in the open list."""
    label = the_row(rows(popup), name).labels[0]
    QTest.mouseClick(popup.childAt(label.mapTo(popup, label.rect().center())), Qt.LeftButton)
