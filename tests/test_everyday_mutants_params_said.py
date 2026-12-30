"""What is said of parameters written wrongly in a flow file, word for word (docs/promises/everyday-fixes.yaml, FX-8):
what is wrong, on which line, and an example made of what you wrote: your name, your type and your value where they are
right. Read on the Parameters panel, as tests/test_everyday_fixes.py, whose flow file these tests use."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from taskloom.flow import API_REQUEST  # noqa: E402
from tests.test_everyday_fixes import HEAD, REST  # noqa: E402
from tests.test_paths_editor_editing import clean, flow_file, settle  # noqa: E402
from tests.test_paths_editor_running import MANUAL  # noqa: E402

NO_TYPE = "needs a type, one of text, int, float, bool, date, datetime, list"
ONE_OF = "needs exactly one of 'value' or 'expr' (and only type/value/expr)"
WHOLE = "the flow's params: expected a mapping: each name followed by ':' and its value"
FIRST = len((HEAD + "params:\n").splitlines()) + 1  # the line of the file the first parameter is on
WORDS = "all orders of the day before and those that came late in the evening west"  # with it a line has 100 characters


def opened(win, folder, params: str):
    """The flow file with `params` as its parameters, opened, its Parameters panel in front: its tab."""
    file = folder / "orders.yaml"
    file.write_text(HEAD + params + REST, encoding="utf-8")
    tab = win.open_flow(file)
    assert tab is not None, win.message_boxes
    win.right_tabs.setCurrentWidget(win.parameters)
    settle()
    return tab


def said(win) -> str:
    """What the panel says in red is wrong ("": nothing)."""
    return "" if win.parameters.error.isHidden() else win.parameters.error.text()


# Each parameter as the file has it, what is wrong with it, and the example.
OF_ITS_VALUE = [
    ("rows: 7", NO_TYPE, "rows: {type: int, value: 7}"),
    ("rate: 1.25", NO_TYPE, "rate: {type: float, value: 1.25}"),
    ("region: west", NO_TYPE, "region: {type: text, value: west}"),
    ("late: false", NO_TYPE, "late: {type: bool, value: false}"),
    ("since: 2026-03-09", NO_TYPE, "since: {type: date, value: 2026-03-09}"),
    ("regions: [west, east]", NO_TYPE, "regions: {type: list, value: [west, east]}"),
    ("nothing:", NO_TYPE, "nothing: {type: text, value: some text}"),
    ("size: {value: 7}", NO_TYPE, "size: {type: int, value: 7}"),
    ("kind: {type: number, value: 7}", NO_TYPE, "kind: {type: int, value: 7}"),
    ("day: {expr: today()}", NO_TYPE, "day: {type: date, expr: today()}"),
]
OF_ITS_TYPE = [
    ("limit: {type: int, value: 7, unit: rows}", ONE_OF, "limit: {type: int, value: 7}"),
    ("both: {type: int, value: 7, expr: 1 + 1}", ONE_OF, "both: {type: int, value: 7}"),
    ("start: {type: date}", ONE_OF, "start: {type: date, value: 2026-01-31}"),
    ("month: {type: date, expr: today(), note: first}", ONE_OF, "month: {type: date, expr: today()}"),
    ("moment: {type: datetime, expr: today(), note: first}", ONE_OF, "moment: {type: datetime, expr: today()}"),
    ("total: {type: int, expr: 1 + 1, note: first}", ONE_OF, "total: {type: int, value: 5}"),
    ("pages: {type: int, value: [1, 2], note: first}", ONE_OF, "pages: {type: int, value: 5}"),
    ("nested: {type: text, value: {a: 1}, note: first}", ONE_OF, "nested: {type: text, value: some text}"),
    (r'lines: {type: text, value: "one\ntwo", note: first}', ONE_OF, r'lines: {type: text, value: "one\ntwo"}'),
    (f"full: {{value: {WORDS}}}", NO_TYPE, f"full: {{type: text, value: {WORDS}}}"),
    (f"wider: {{value: {WORDS}}}", NO_TYPE, "wider: {type: text, value: some text}"),
    ("names: {value: Málaga ✓}", NO_TYPE, "names: {type: text, value: Málaga ✓}"),
]
OF_ITS_NAME = [
    ("My region: {type: text, value: west}", "not a valid name", "My_region: {type: text, value: west}"),
    ('"": {type: text, value: west}', "not a valid name", "name: {type: text, value: west}"),
    ("12: {type: int, value: 7}", "not a valid name", "_12: {type: int, value: 7}"),
    ("a_b: {type: int, value: 7}", "", ""),
    ("a b: {type: int, value: 8}", "not a valid name", "a_b_1: {type: int, value: 8}"),
    ("many: {type: int, value: lots}", "", ""),  # (a value that cannot be worked out: said once the others are right)
]


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("written", [OF_ITS_VALUE, OF_ITS_TYPE, OF_ITS_NAME],
                         ids=["no_type", "not_one_of_value_or_expr", "no_name"])
def test_each_parameter_is_said_word_for_word_with_its_line_and_an_example_of_what_you_wrote(win, tmp_path, written):
    """A file with many parameters written wrongly. The panel says of each, one under another, what is wrong, its line
    and how to write it. The example keeps your name, or what is a name in it, another if there is one so already; your
    type, or that of your value; and your value if it is one of that type, on one line of up to 100 characters. Of the
    two written right it says nothing, though the value of one is no number."""
    opened(win, tmp_path, "params:\n" + "".join(f"  {line}\n" for line, _, _ in written))
    names = [line.partition(":")[0].strip('"') for line, _, _ in written]
    assert said(win).splitlines() == [
        f"params.{name}: {why}. It is on line {line} of the file. Write it like this: {example}"
        for line, (name, (_, why, example)) in enumerate(zip(names, written), FIRST) if why]
    assert max(len(example) for _, _, example in OF_ITS_TYPE) == 100


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("params, sentence", {
    "a_value_of_another_type": (
        "  folder: {type: text, value: inbox}\n  rows: {type: int, value: lots}\n",
        f"parameter 'rows': invalid literal for int() with base 10: 'lots'. It is on line {FIRST + 1} of the file. "
        "Write it like this: rows: {type: int, value: 5}"),
    "named_secret": (
        "  secret: {type: text, value: west}\n",
        "params.secret: a flow parameter cannot be named secret: {{secret:CARD.key}} is always a credential; rename "
        f"the parameter. It is on line {FIRST} of the file. Write it like this: secret_1: {{type: text, value: west}}"),
    "right": ("  day: {type: date, expr: today()}\n  next: {type: date, expr: next_business_day(day)}\n", ""),
}.values(), ids=["a_value_of_another_type", "named_secret", "right"])
def test_a_parameter_that_cannot_be_used_is_said_word_for_word(win, tmp_path, params, sentence):
    """All parameters are written right, but the value of one is no whole number; or one is named secret, as
    credentials are. The panel says so, with its line and an example. With nothing wrong it says nothing in red."""
    opened(win, tmp_path, "params:\n" + params)
    assert said(win) == sentence


# What the file has in place of parameters, and the lines of the example.
NO_PARAMETERS = {
    "one_word": ("params: rows\n", ["rows: {type: text, value: some text}"]),
    "names_in_one_line": ("params: Rows folder\n",
                          ["Rows: {type: text, value: some text}", "folder: {type: text, value: some text}"]),
    "a_sentence": ("params: rows is 5\n", ["rows: {type: text, value: some text}"]),
    "a_number": ("params: 5\n", ["day: {type: date, expr: today()}"]),
    "a_list_of_four_names": ("params:\n  - Rows\n  - folder\n  - region\n  - day\n",
                             ["Rows: {type: text, value: some text}", "folder: {type: text, value: some text}",
                              "region: {type: text, value: some text}"]),
    "a_list_of_names_with_values": ("params:\n  - rows: 7\n  - folder: inbox\n",
                                    ["rows: {type: int, value: 7}", "folder: {type: text, value: inbox}"]),
    "a_list_with_name_type_and_value": (
        "params:\n  - {name: rows, type: int, value: 7}\n  - {name: folder, type: text, value: inbox}\n",
        ["rows: {type: int, value: 7}", "folder: {type: text, value: inbox}"]),
    "no_space_after_the_colon": ("params:\n  - rows:7\n  - rate = 1.25\n  - lines=[1\n",
                                 ["rows: {type: int, value: 7}", "rate: {type: float, value: 1.25}",
                                  "lines: {type: text, value: '[1'}"]),
    "names_that_would_be_one": ("params:\n  - a b: 7\n  - a-b: 8\n  - a.b: 9\n",
                                ["a_b: {type: int, value: 7}", "a_b_1: {type: int, value: 8}",
                                 "a_b_1_1: {type: int, value: 9}"]),
    "named_secret": ("params:\n  - secret\n", ["secret_1: {type: text, value: some text}"]),
}


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("params, example", NO_PARAMETERS.values(), ids=NO_PARAMETERS)
def test_params_that_are_no_names_with_values_are_said_with_an_example_of_the_names_you_wrote(
        win, tmp_path, params, example):
    """Under `params:` the file has a text, a number or a list. The panel says so whole: what is expected, the line, the
    names it finds there (three at most) as they are to be written, and why Add and Remove are off."""
    opened(win, tmp_path, params)
    assert said(win) == "\n".join([f"{WHOLE}. It is on line {FIRST - 1} of the file. Write it like this:", "params:"]
                                  + [f"  {line}" for line in example]) + (
        "\n\nAdd and Remove are off, so that nothing the file holds there is lost: correct the file, then close this "
        "flow and open it again.")


@pytest.mark.invariant("FX-8")
def test_a_parameter_not_saved_yet_is_said_without_a_line_of_the_file(win, tmp_path):
    """You add a parameter, call it `my region` and, without saving, copy an API Request as curl. It cannot be: the
    message says what is wrong and how to write it, but no line, as the file does not have it."""
    call = {"type": API_REQUEST, "config": {"url": "https://127.0.0.1/orders"}}
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {"begin": MANUAL, "call": call},
                                  ["begin.start -> call.after"]))
    win.parameters.add_button.click()
    win.parameters.table.item(0, 0).setText("my region")
    settle()
    QApplication.clipboard().setText("nothing")

    copy = [a for a in win._block_menu_for(tab, "call").actions() if a.text().startswith("Copy as cURL")]
    copy[0].trigger()

    assert [text for _, (_, text) in win.message_boxes] == [
        "call cannot be copied as a curl command: params.my region: not a valid name. Write it like this: "
        "my_region: {type: text, value: ''}"]
    assert QApplication.clipboard().text() == "nothing"
    win.message_boxes.clear()
    clean(win)
