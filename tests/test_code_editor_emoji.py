"""A code box whose text holds an emoji, which Qt counts as two places and Python as one: the colours of what is behind
it, and Enter and Tab on its line."""

import pytest
from PySide6.QtCore import Qt

from test_code_editor import clean, code_box, color_at, duckdb, focus, keys, open_blocks, python, select, select_text
from test_field_undo_emoji import places

PLAIN, EMOJI = "k", "\U0001f600"
CODES = {
    "python": (python, "a['{0}'] = None  # why {0} so\nb = '{0}{0}' + str(12) if a else '''long {0} text {0}\n"
                       "ends {0} here''' or 3 and 'x'"),
    "sql": (duckdb, "select '{0}' as name, 12 from t -- why {0} so\n/* long {0} text\nends {0} here */ where b = 3")}


@pytest.mark.parametrize("language", CODES)
def test_what_is_behind_an_emoji_has_its_own_colours(win, tmp_path, language):
    """Every letter of a code with emoji in its strings and comments, also those of several lines, is shown in the
    colour that it has with a plain letter in the emoji's place."""
    block, code = CODES[language]
    texts = {sign: code.format(sign) for sign in (PLAIN, EMOJI)}
    tab = open_blocks(win, tmp_path / "flow.yaml", {name: block(text) for name, text in texts.items()})
    shown = {}
    for sign, text in texts.items():
        select(tab, sign)
        box = code_box(win)
        assert box.toPlainText() == text
        shown[sign] = [(letter, color_at(box, places(text[:i]))) for i, letter in enumerate(text)]
    clean(win)
    assert len({color for _, color in shown[PLAIN]}) == 5  # keyword, string, comment, number and the rest
    assert [(letter.replace(EMOJI, PLAIN), color) for letter, color in shown[EMOJI]] == shown[PLAIN]


# (what the box holds, the cursor or both ends of the selection being each |; the key; what it holds then)
KEYS = {
    "Enter before the line's colon": ("if d['{0}']|:", Qt.Key_Return, "if d['{0}']\n|:"),
    "Enter at the line's end, a colon": ("if d['{0}']:|", Qt.Key_Return, "if d['{0}']:\n    |"),
    "Enter in an indented line": ("    a = '{0}'| + b", Qt.Key_Return, "    a = '{0}'\n    | + b"),
    "Enter over the line's colon": ("d['{0}']|:b|", Qt.Key_Return, "d['{0}']\n|"),
    "Enter over what is behind the colon": ("if d['{0}']:| b|", Qt.Key_Return, "if d['{0}']:\n    |"),
    "Tab in a line": ("'{0}'|xy", Qt.Key_Tab, "'{0}' |xy"),
    "Tab at the line's end": ("'{0}'|", Qt.Key_Tab, "'{0}' |"),
    "Tab over a letter": ("'{0}'|x|yz", Qt.Key_Tab, "'{0}' |yz"),
    "Tab over two lines": ("|a = '{0}'\nb = '{0}'| + c", Qt.Key_Tab, "    |a = '{0}'\n    b = '{0}'| + c"),
}


@pytest.mark.parametrize("sign", [PLAIN, EMOJI], ids=["a plain letter", "an emoji"])
@pytest.mark.parametrize("held, pressed, then", KEYS.values(), ids=KEYS)
def test_enter_and_tab_behind_an_emoji_do_as_behind_any_letter(win, qtbot, tmp_path, held, pressed, then, sign):
    """Enter keeps the line's indentation, and goes one level deeper only when what is before the cursor ends in a
    colon; Tab goes to the next multiple of 4; the cursor (or the selection) is behind what was written."""
    tab = open_blocks(win, tmp_path / "flow.yaml", {"it": python("")})
    select(tab, "it")
    box = code_box(win)
    focus(win, qtbot, box)
    before, *selected, after = held.format(sign).split("|")
    box.setPlainText("".join([before, *selected, after]))

    def at(text):  # (line, column as Qt counts)
        return text.count("\n"), places(text.rpartition("\n")[2])

    select_text(box, at(before), at("".join([before, *selected])))
    keys(box, pressed)
    cursor = box.textCursor()
    ends = sorted({cursor.selectionStart(), cursor.selectionEnd()}, reverse=True)
    marked = box.toPlainText().encode("utf-16-le")
    for end in ends:
        marked = marked[:2 * end] + "|".encode("utf-16-le") + marked[2 * end:]
    clean(win)
    assert marked.decode("utf-16-le") == then.format(sign)
