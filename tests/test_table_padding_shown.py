"""The Table Stylizer's Padding row shows the padding the flow holds, also a side written 7.0 (TS-23).

Neither the form nor an import writes 7.0: the form's boxes hold whole numbers, and the import rounds what a reference
gives (7.0px, 7.4pt) to whole pixels. A flow file edited by hand (or written by another program) can hold it, and the
editor opens it: Table settings must then show that value, not 0 px. Driven through the real editor window with the
helpers of tests/test_table_stylizer_editor.py."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QAbstractSpinBox, QLabel  # noqa: E402

from tests.test_table_look import this_computer  # noqa: E402
from tests.test_table_stylizer_editor import flow, one, opened, plain, table_code, table_settings, visible  # noqa: E402

assert this_computer  # (a fixture these tests use: it runs by itself, the Taskloom folder a made-up one)

SIDES = ("top", "right", "bottom", "left")
DATA = table_code({"team": ["Ingest", "Billing", "Search"], "runs": [1240, 860, 2315]})


@pytest.mark.invariant("TS-23")
@pytest.mark.parametrize("px, box, words", [
    ((7.0, 7, 7, 7), "7 px", r"every side"),
    ((7.0, 7, 7, 8), "mixed", r"The sides differ: top 7(\.0)? px, right 7 px, bottom 7 px, left 8 px\. A number typed "
                              r"here sets all four\.")],
    ids=["all-four-7-one-written-7.0", "7.0-7-7-8"])
def test_a_padding_written_7_0_in_the_flow_file_shows_as_7_px(win, tmp_path, px, box, words):
    """A flow file whose Stylizer's padding_top was edited by hand to 7.0, the other sides 7, opened in the editor:
    Table settings' Padding box reads 7 px, then "every side" (the padding the file holds, not 0 px). With the sides
    7.0, 7, 7 and 8 the box reads "mixed", and the sentence beside it names each side's value."""
    path = flow(tmp_path / "report.yaml", DATA, {"table": {f"padding_{side}": n for side, n in zip(SIDES, px)}})
    assert "padding_top: 7.0\n" in path.read_text(encoding="utf-8"), "the test's flow file holds no 7.0"
    opened(win, path)
    shown = [w for w in dict.fromkeys(table_settings(win, "Padding:")) if visible(w)]
    said = " ".join(plain(w) for w in shown if isinstance(w, QLabel))
    read = one(shown, QAbstractSpinBox).text()
    assert read == box and re.fullmatch(words, said), f"the Padding row reads {read!r}, then {said!r}"


@pytest.mark.invariant("TS-23")
@pytest.mark.parametrize("px, words", [
    ((True, 1, 1, 1), r"The sides differ: top [Tt]rue px, right 1 px, bottom 1 px, left 1 px\. A number typed here "
                      r"sets all four\."),
    ((1, True, 1, 1), r"The sides differ: top 1 px, right [Tt]rue px, bottom 1 px, left 1 px\. A number typed here "
                      r"sets all four\.")],
    ids=["top-true-the-others-1", "right-true-the-others-1"])
def test_a_padding_side_written_true_is_no_number_so_the_sides_differ(win, tmp_path, px, words):
    """A flow file whose Stylizer's padding_top was edited by hand to true, the other sides 1, opened in the editor.
    Validate refuses true there (it is no whole number of pixels), so the flow does not run and no email draws it as
    1 px: the sides differ. Table settings' Padding box reads "mixed" and the sentence beside it names each side's
    value, true as written; never 0 px (the box's lowest) nor 1 px (the others') beside "every side". The same with
    the right side written true."""
    path = flow(tmp_path / "report.yaml", DATA, {"table": {f"padding_{side}": n for side, n in zip(SIDES, px)}})
    assert ": true\n" in path.read_text(encoding="utf-8"), "the test's flow file holds no true"
    opened(win, path)
    shown = [w for w in dict.fromkeys(table_settings(win, "Padding:")) if visible(w)]
    said = " ".join(plain(w) for w in shown if isinstance(w, QLabel))
    read = one(shown, QAbstractSpinBox).text()
    assert read == "mixed" and re.fullmatch(words, said), f"the Padding row reads {read!r}, then {said!r}"
