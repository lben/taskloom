"""Three things found wrong beside the last release's own work (docs/promises/everyday-fixes.yaml), through the editor
window as you meet them:

FX-7: a tab's icon shows a run going in its flow whoever started it: a terminal, the scheduler service, another editor
window or this one; within 3 s of its start, and of its end.
FX-8: a flow file whose `params:` is written wrongly opens, and the Parameters panel and Validate both say on which line
it is wrong and how to write it, with an example you can paste; what the file holds there is not lost.
FX-9: Run only this block, refused because nothing reached an input, names the block before it to run from, so that
running from that block gives the refused block its input.
"""
import contextlib
import datetime as dt
import json
import os
import re
import textwrap
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QLabel, QPlainTextEdit, QTableWidget, QTextEdit,  # noqa: E402
                               QWidget)

from taskloom.editor.panels import status_icon  # noqa: E402
from taskloom.scheduler import Scheduler  # noqa: E402
from tests.test_carry_on import CARRY_ON, RUN_ALL  # noqa: E402
from tests.test_connection_lists import examples_in  # noqa: E402
from tests.test_docs_help import shown_tip  # noqa: E402
from tests.test_history_list_scheduled import scheduler_service  # noqa: E402
from tests.test_lines import tab_icon_is  # noqa: E402
from tests.test_load_state import answering  # noqa: E402
from tests.test_log_in_context import all_blocks  # noqa: E402
from tests.test_log_runs_from_elsewhere import SOON, TWO_LOOKS, going  # noqa: E402
from tests.test_loop_container import inside, python  # noqa: E402
from tests.test_merger_each_line import ALL, EACH, merger  # noqa: E402
from tests.test_paths_editor_editing import (error_shown, field, flow_file, menu, saved, select_only,  # noqa: E402
                                             settle, taskloom, type_in)
from tests.test_paths_editor_running import (MANUAL, eventually, open_the_editor, printing, running_run,  # noqa: E402
                                             runs_of, write_blocks)
from tests.test_rerun_carries_on import RUN_ON, RUN_ONLY, choose, received, run_now  # noqa: E402

FRAMES = 8  # the pictures of the turning circle on a tab whose flow runs


# --- FX-7: the tab's icon --------------------------------------------------------------------------------------------

# The first run of the flow waits for the file first.txt beside it, the second for second.txt.
IN_TURN = """import os, time
me = 'second' if os.path.exists('first.here') else 'first'
open(f'{me}.here', 'w').close()
while not os.path.exists(f'{me}.txt'):
    time.sleep(0.05)
if os.path.exists(f'{me}.fails'):
    raise ValueError('told to fail')
"""


def waiting_flow(path: Path, start: dict = MANUAL) -> Path:
    """A flow whose runs go on until the test lets them end (see IN_TURN)."""
    return write_blocks(path, {"begin": start, "work": python(IN_TURN, (), ())}, ["begin.start -> work.after"])


def let_end(flow: Path, which: str = "first"):
    (flow.parent / f"{which}.txt").write_text("")


def shows_running(win, tab) -> bool:
    """The icon of the flow's tab is the turning circle of a run that goes, in any of its positions (with or without
    the clock of a scheduled flow beside it)."""
    size = win.tabs.iconSize()
    icon = win.tabs.tabIcon(win.tabs.indexOf(tab)).pixmap(size).toImage()
    return any(icon == status_icon("running", frame, clock=clock).pixmap(size).toImage()
               for frame in range(FRAMES) for clock in (False, True))


def begun(win, qtbot, flow: Path, runs: int = 1):
    """Wait until `runs` runs of the flow have begun, the last at its waiting block."""
    here = flow.parent / f"{'second' if runs == 2 else 'first'}.here"
    qtbot.waitUntil(lambda: running_run(win, flow) is not None and here.exists(), timeout=60_000)


def soon_shows_running(win, qtbot, tab, why: str):
    assert eventually(qtbot, lambda: shows_running(win, tab), SOON * 1000), f"{why}: the tab's icon shows no run"


def soon_shows_ended(win, qtbot, tab, flow: Path, status: str):
    """The run's end is in the run history; within 3 s the tab's icon says how it ended."""
    qtbot.waitUntil(lambda: running_run(win, flow) is None, timeout=60_000)
    said = eventually(qtbot, lambda: tab_icon_is(win, tab, status), SOON * 1000)
    assert said, f"the tab's icon does not say {status}"


@pytest.mark.invariant("FX-7")
@pytest.mark.parametrize("ends", ["success", "failed"])
def test_a_tab_shows_a_run_started_in_a_terminal_until_it_ends(win, qtbot, tmp_path, ends):
    """You run the open flow with `taskloom run`. Within 3 s its tab has the turning circle; within 3 s of the run's end
    the icon says how it ended."""
    flow = waiting_flow(tmp_path / "orders.yaml")
    if ends == "failed":
        (tmp_path / "first.fails").write_text("")
    tab = win.open_flow(flow)
    assert not shows_running(win, tab)
    with going(win, flow, gates=("first",)):
        begun(win, qtbot, flow)
        soon_shows_running(win, qtbot, tab, "a run started in a terminal")
        let_end(flow)
        soon_shows_ended(win, qtbot, tab, flow, ends)


@pytest.mark.invariant("FX-7")
def test_only_the_tab_whose_flow_runs_shows_it_though_another_tab_is_in_front(win, qtbot, tmp_path):
    """Two flows are open; the one behind is run in a terminal. Its tab shows the run within 3 s and stops within 3 s of
    its end; the tab in front never shows a run."""
    flow = waiting_flow(tmp_path / "behind.yaml")
    behind = win.open_flow(flow)
    front = win.open_flow(write_blocks(tmp_path / "front.yaml", {"begin": MANUAL, "work": printing("hi")},
                                       ["begin.start -> work.after"]))
    assert win.current is front
    with going(win, flow, gates=("first",)):
        begun(win, qtbot, flow)
        soon_shows_running(win, qtbot, behind, "the tab behind")
        assert win.current is front and not shows_running(win, front)
        let_end(flow)
        soon_shows_ended(win, qtbot, behind, flow, "success")
    assert not shows_running(win, front)


@pytest.mark.invariant("FX-7")
def test_a_tab_shows_a_run_the_scheduler_service_started_until_it_ends(win, qtbot, tmp_path):
    """The scheduler service starts the open flow, which runs every minute: its tab shows the run within 3 s, and within
    3 s of its end that it went well."""
    flow = waiting_flow(tmp_path / "every_minute.yaml", {"type": "trigger.schedule", "config": {"every": "1 minute"}})
    tab = win.open_flow(flow)
    assert win.save(tab)  # saved with its Schedule block: listed for the scheduler service
    with scheduler_service(win, qtbot):
        try:
            begun(win, qtbot, flow)
            soon_shows_running(win, qtbot, tab, "a run of the scheduler service")
        finally:
            let_end(flow)
            let_end(flow, "second")  # (another minute may begin)
        soon_shows_ended(win, qtbot, tab, flow, "success")


@pytest.mark.invariant("FX-7")
def test_a_tab_shows_a_run_started_in_another_editor_window(win, qtbot, tmp_path):
    """The same flow is open in two editor windows and you press Run now in one. The other's tab shows the run within
    3 s, and its end within 3 s."""
    flow = waiting_flow(tmp_path / "orders.yaml")
    tab = win.open_flow(flow)
    other = open_the_editor(qtbot, win.home)
    there = other.open_flow(flow)
    other.run_flow(there)
    try:
        begun(win, qtbot, flow)
        soon_shows_running(win, qtbot, tab, "a run started in another window")
    finally:
        let_end(flow)
        qtbot.waitUntil(lambda: not there.running, timeout=60_000)
    soon_shows_ended(win, qtbot, tab, flow, "success")


@pytest.mark.invariant("FX-7")
def test_a_tab_shows_a_run_started_in_this_window_until_it_ends(win, qtbot, tmp_path):
    """You press Run now: the tab shows the run within 3 s, and within 3 s of its end how it ended. (It does today.)"""
    flow = waiting_flow(tmp_path / "orders.yaml")
    tab = win.open_flow(flow)
    win.run_action.trigger()
    begun(win, qtbot, flow)
    soon_shows_running(win, qtbot, tab, "a run started here")
    let_end(flow)
    soon_shows_ended(win, qtbot, tab, flow, "success")


@pytest.mark.invariant("FX-7")
@pytest.mark.parametrize("second", ["started_here", "started_in_a_terminal"])
def test_with_two_runs_at_once_the_tab_shows_a_run_until_the_last_of_them_ends(win, qtbot, tmp_path, second):
    """A run of the open flow goes in a terminal, and a second one is started beside it, here or in a terminal too. The
    second ends first: the tab goes on showing a run. The other ends: within 3 s the tab says how."""
    flow = waiting_flow(tmp_path / "orders.yaml")
    tab = win.open_flow(flow)
    with going(win, flow, gates=("first", "second")), contextlib.ExitStack() as also:
        begun(win, qtbot, flow)
        if second == "started_here":
            win.run_action.trigger()
        else:
            also.enter_context(going(win, flow, gates=("first", "second")))
        begun(win, qtbot, flow, runs=2)
        let_end(flow, "second")
        qtbot.waitUntil(lambda: sorted(r["status"] for r in runs_of(win, flow)) == ["running", "success"],
                        timeout=60_000)
        qtbot.wait(TWO_LOOKS)  # the editor knows of that end
        assert not tab.running and shows_running(win, tab), "a run still goes: the tab's icon shows none"
        let_end(flow)
        soon_shows_ended(win, qtbot, tab, flow, "success")


@pytest.mark.invariant("FX-7")
def test_a_tab_stops_showing_a_run_whose_process_was_killed(win, qtbot, tmp_path):
    """The process of a run started in a terminal is killed: within 3 s its tab shows no run any more, but that it
    failed."""
    flow = waiting_flow(tmp_path / "orders.yaml")
    tab = win.open_flow(flow)
    with going(win, flow, gates=("first",)) as proc:
        begun(win, qtbot, flow)
        soon_shows_running(win, qtbot, tab, "a run started in a terminal")
        proc.kill()
        proc.wait(30)
        assert eventually(qtbot, lambda: tab_icon_is(win, tab, "failed"), SOON * 1000), "the tab does not say failed"


@pytest.mark.invariant("FX-7")
def test_a_flow_opened_while_it_runs_shows_it_on_its_tab(win, qtbot, tmp_path):
    """The flow already runs in a terminal when you open it: its tab shows that within 3 s, and its end within 3 s."""
    flow = waiting_flow(tmp_path / "orders.yaml")
    with going(win, flow, gates=("first",)):
        begun(win, qtbot, flow)
        tab = win.open_flow(flow)
        soon_shows_running(win, qtbot, tab, "a run that began before the flow was opened")
        let_end(flow)
        soon_shows_ended(win, qtbot, tab, flow, "success")


# --- FX-8: `params:` written wrongly ---------------------------------------------------------------------------------

HEAD = "# Written by hand.\n# Loads the day's orders.\nname: orders\n"
REST = 'blocks:\n  begin: {type: trigger.manual}\n  work: {type: logic.python, config: {code: "output = 1"}}\n' \
       "edges: [begin.start -> work.after]\n"
RIGHT = "  folder: {type: text, value: inbox}\n"

# What the file has for its parameters, and the name whose line is wrong.
WRONG = {
    "a_list": ("params:\n  - rows\n  - folder\n", "params"),
    "a_text": ("params: rows is 5\n", "params"),
    "a_number": ("params: 5\n", "params"),
    "a_name_without_its_colon": ("params:\n  rows\n", "params"),
    "no_space_after_the_colon": ("params:\n  rows:5\n", "params"),
    "nothing_after_the_name": (f"params:\n{RIGHT}  rows:\n", "rows"),
    "only_a_number": (f"params:\n{RIGHT}  rows: 5\n", "rows"),
    "only_a_text": (f"params:\n{RIGHT}  rows: hello\n", "rows"),
    "only_a_list": (f"params:\n{RIGHT}  rows: [1, 2]\n", "rows"),
    "no_type": (f"params:\n{RIGHT}  rows:\n    value: 5\n", "rows"),
    "a_list_where_one_number_is_expected": (f"params:\n{RIGHT}  rows: {{type: int, value: [1, 2]}}\n", "rows"),
}
written_wrongly = pytest.mark.parametrize(("params", "wrong"), WRONG.values(), ids=WRONG)


def lines_of_entry(text: str, name: str) -> range:
    """The lines of the file `text`, counted from 1, that hold `name` and what is written under it."""
    lines = text.splitlines()

    def under(line: str) -> bool:
        spaces = len(line) - len(line.lstrip())
        return spaces > deep or spaces == deep and line.lstrip().startswith("- ")

    first = next(i for i, line in enumerate(lines) if re.match(rf"\s*{name}\b", line))
    deep = len(lines[first]) - len(lines[first].lstrip())
    last = first
    while last + 1 < len(lines) and under(lines[last + 1]):
        last += 1
    return range(first + 1, last + 2)


def on_the_parameters_panel(win) -> str:
    """All that can be read on the Parameters panel: its labels, its text boxes and its table's cells."""
    win.right_tabs.setCurrentWidget(win.parameters)
    settle()
    read = []
    for part in win.parameters.findChildren(QWidget):
        if not part.isVisibleTo(win.parameters):
            continue
        if isinstance(part, QLabel):
            read.append(shown_tip(part.text()))
        elif isinstance(part, (QTextEdit, QPlainTextEdit)):
            read.append(part.toPlainText())
        elif isinstance(part, QTableWidget):
            read += [part.item(row, column).text() for row in range(part.rowCount())
                     for column in range(part.columnCount()) if part.item(row, column)]
    return "\n".join(read)


def validated(win) -> str:
    """Press Validate: what the window it opens says ('': it opens none, no problem)."""
    win.message_boxes.clear()
    menu(win, "Validate").trigger()
    settle()
    said = "\n".join(shown_tip(text) for _, (_, text) in win.message_boxes)
    win.message_boxes.clear()
    return said


def names_the_line(said: str, file: Path, wrong: str):
    """The text says on which line of the file the wrong entry is, as `line N`, and names no other line."""
    lines = {int(n) for n in re.findall(r"\blines? (\d+)", said)}
    there = lines_of_entry(file.read_text(encoding="utf-8"), wrong)
    assert lines and lines <= set(there), f"{wrong} is on line {there[0]}; it says lines {sorted(lines)}: {said}"


def pasted(text: str, wrong: str, example: str) -> str:
    """The file `text` with the example in place of the wrong entry (of all of `params:`, when it begins with that)."""
    whole = example.startswith("params:")
    if not whole:
        example = textwrap.indent(example, "  ")
        if wrong == "params":
            example = f"params:\n{example}"
    there, lines = lines_of_entry(text, "params" if whole else wrong), text.splitlines()
    return "\n".join([*lines[:there[0] - 1], example, *lines[there[-1]:]]) + "\n"


def opens_without_a_problem(win, file: Path) -> bool:
    """Taskloom opens the file, Validate finds no problem and the Parameters panel lists each of its parameters."""
    win.message_boxes.clear()
    try:
        names = set(yaml.safe_load(file.read_text(encoding="utf-8"))["params"])
    except (yaml.YAMLError, TypeError):
        return False
    tab = win.open_flow(file)
    win.message_boxes.clear()
    return tab is not None and not validated(win) and names <= set(on_the_parameters_panel(win).splitlines())


@pytest.mark.invariant("FX-8")
@written_wrongly
def test_parameters_written_wrongly_are_said_with_their_line_and_an_example_that_works(win, tmp_path, params, wrong):
    """You wrote the parameters in the flow file by hand, and wrongly. The flow opens; the Parameters panel and Validate
    each say on which line of the file it is wrong and show how to write it. Pasted in its place, the example makes a
    flow that Validate finds nothing wrong with, its parameters listed on the panel."""
    text = HEAD + params + REST
    file = tmp_path / "orders.yaml"
    file.write_text(text, encoding="utf-8")

    tab = win.open_flow(file)

    assert tab is not None and set(tab.scene.nodes) == {"begin", "work"}, win.message_boxes
    for place, said in (("panel", on_the_parameters_panel(win)), ("Validate", validated(win))):
        names_the_line(said, file, wrong)
        examples = examples_in([said], text)
        working = []
        for k, example in enumerate(examples):
            fixed = tmp_path / f"{place}_{k}.yaml"
            fixed.write_text(pasted(text, wrong, example), encoding="utf-8")
            working += [example] * opens_without_a_problem(win, fixed)
        assert working, f"{place}: no example that works when pasted (found {examples}): {said}"
        win.tabs.setCurrentWidget(tab)
        settle()
    assert file.read_text(encoding="utf-8") == text  # looked at only: the file is as you wrote it


MOMENT, MONDAY = dt.datetime(2026, 3, 9, 6, 15), dt.date(2026, 3, 9)
# Every kind of value YAML reads, as you write it straight after a parameter's name, and the value it is.
BY_HAND = {
    "date_with_time": (" 2026-03-09 06:15:00", MOMENT),
    "text": (" inbox", "inbox"),
    "whole_number": (" 7", 7),
    "number": (" 1.25", 1.25),
    "true_or_false": (" false", False),
    "date": (" 2026-03-09", MONDAY),
    "with_time_zone": (" 2026-03-09 06:15:00+02:00", MOMENT.replace(tzinfo=dt.timezone(dt.timedelta(hours=2)))),
    "list": (" [north, 7]", ["north", 7]),
    "list_of_dates": (" [2026-03-09, 2026-03-09 06:15:00]", [MONDAY, MOMENT]),
    "text_in_quotes": (""" 'North: 50% #1, it''s "new"'""", 'North: 50% #1, it\'s "new"'),
    "date_as_text": (" '2026-03-09 06:15:00'", "2026-03-09 06:15:00"),
    "text_of_several_lines": (" |\n    North\n      and south\n", "North\n  and south\n"),
}
# These hold no value a parameter can have: the example has one that can be there.
NO_VALUE = {"nothing": "", "map": " {north: 1, south: 2}", "only_a_type": " {type: datetime}"}


@pytest.mark.invariant("FX-8")
def test_examples_for_parameters_written_as_only_a_value_are_as_you_would_write_them_and_keep_the_value(win, tmp_path):
    """A flow file whose parameters are each only a value, of every kind. The Parameters panel and `taskloom validate`
    give an example for each, and the scheduler service for the first, with none of YAML's own tags (!!timestamp), which
    nobody writes. With the examples in place of what was wrong nothing is said, and a run gets the values you meant."""
    written = {name: value for name, (value, _) in BY_HAND.items()} | NO_VALUE
    got = "import json\nopen('got.txt', 'w').write(json.dumps({name: repr(params[name]) for name in params}))"
    text = "params:\n" + "".join(f"  {name}:{value}\n" for name, value in written.items()) + yaml.safe_dump(
        {"blocks": {"begin": MANUAL, "work": python(got, (), ())}, "edges": ["begin.start -> work.after"]})
    file = tmp_path / "orders.yaml"
    file.write_text(text, encoding="utf-8")
    win.home.set_scheduled(file, True)
    told = []

    win.open_flow(file)
    Scheduler(win.home, lambda title, message: told.append(message)).tick(MOMENT)

    for place, said, names in [("the scheduler service", "\n".join(told), {"date_with_time"}),
                               ("the terminal", taskloom(win, "validate", file).stderr, set(written)),
                               ("the panel", on_the_parameters_panel(win), set(written))]:
        examples = {example.partition(":")[0]: example for example in examples_in([said], text)}
        assert set(examples) == names and "!!" not in said, f"{place}: {said}"
    fixed = text
    for name, example in examples.items():
        fixed = pasted(fixed, name, example)
    win.home.set_scheduled(file, False)
    file = tmp_path / "fixed.yaml"
    file.write_text(fixed, encoding="utf-8")
    assert opens_without_a_problem(win, file), fixed
    assert taskloom(win, "run", file).returncode == 0
    values = json.loads((tmp_path / "got.txt").read_text())
    assert set(values) == set(written)
    assert {name: values[name] for name in BY_HAND} == {name: repr(value) for name, (_, value) in BY_HAND.items()}


@pytest.mark.invariant("FX-8")
@written_wrongly
def test_parameters_written_wrongly_are_kept_when_you_save_another_change(win, tmp_path, params, wrong):
    """You change the flow's description and save. What the file held under `params:` is still there, whatever it was;
    the panel and Validate name the line where it is wrong now."""
    file = tmp_path / "orders.yaml"
    file.write_text(HEAD + params + REST, encoding="utf-8")
    tab = win.open_flow(file)
    type_in(win.flow_settings.description, "The orders of the day")

    assert win.save(tab)

    assert saved(file)["description"] == "The orders of the day"
    assert saved(file)["params"] == yaml.safe_load(params)["params"]
    names_the_line(on_the_parameters_panel(win), file, wrong)
    names_the_line(validated(win), file, wrong)


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("kind", ["a_list", "a_text", "only_a_number", "only_a_list", "nothing_after_the_name"])
def test_parameters_written_wrongly_are_kept_when_you_use_the_panel(win, tmp_path, kind):
    """On the Parameters panel you change the value of the parameter that is right, if it lists one, and press Add, as
    far as it lets you; then you save. What was written wrongly is still in the file."""
    params, wrong = WRONG[kind]
    file = tmp_path / "orders.yaml"
    file.write_text(HEAD + params + REST, encoding="utf-8")
    before = saved(file)["params"]
    tab = win.open_flow(file)
    win.right_tabs.setCurrentWidget(win.parameters)
    settle()

    table = win.parameters.table
    for cell in table.findItems("inbox", Qt.MatchExactly):
        if table.isVisibleTo(win) and table.isEnabled() and cell.flags() & Qt.ItemIsEditable:
            cell.setText("outbox")
    (add,) = [b for b in win.parameters.findChildren(QAbstractButton) if b.text().replace("&", "") == "Add"]
    if add.isVisibleTo(win):
        add.click()
    settle()
    assert win.save(tab)

    after = saved(file)["params"]
    if wrong == "params":
        assert after == before
    else:
        assert after["rows"] == before["rows"] and "folder" in after, after


@pytest.mark.invariant("FX-8")
@pytest.mark.parametrize("kind", ["a_list", "a_number", "only_a_number"])
def test_a_blocks_properties_work_while_parameters_are_written_wrongly(win, tmp_path, kind):
    """You select an HTML Template, whose names Properties checks against the flow's parameters. Its settings show as
    usual, with what is wrong in them: its text shows {{chart}}, and its input is named figures. You name the input
    chart: nothing is wrong any more. You change Max table rows, rename the block before it, and save: the file has your
    changes, and under `params:` what it had."""
    params, _ = WRONG[kind]
    blocks = {"begin": MANUAL, "sales": python("output = 1", ()), "body": {
        "type": "reports.html_template", "config": {"names": {"sales.output": "figures"}, "template": "{{chart}}"}}}
    file = flow_file(tmp_path / "orders.yaml", blocks, ["begin.start -> sales.after", "sales.output -> body.data"])
    file.write_text(params + file.read_text(encoding="utf-8"), encoding="utf-8")
    tab = win.open_flow(file)

    select_only(tab, "body")
    assert field(win, "from sales.output").text() == "figures" and "{{chart}} is not an input" in error_shown(win)
    type_in(field(win, "from sales.output"), "chart")
    settle()
    assert error_shown(win) == ""
    type_in(field(win, "Max table rows"), "20")
    select_only(tab, "sales")
    type_in(field(win, "Name"), "orders")
    settle()
    select_only(tab, "body")
    assert field(win, "from orders.output").text() == "chart" and error_shown(win) == ""
    assert win.save(tab)

    assert saved(file)["blocks"]["body"]["config"] == {"names": {"orders.output": "chart"}, "template": "{{chart}}",
                                                       "max_rows": 20}
    assert saved(file)["params"] == yaml.safe_load(params)["params"]


@pytest.mark.invariant("FX-8")
def test_params_with_nothing_after_it_is_a_flow_without_parameters(win, tmp_path):
    """`params:` with nothing under it holds nothing that could be wrong, and such flows run today: Validate finds no
    problem, and the panel names no line. (It is so today.)"""
    file = tmp_path / "orders.yaml"
    file.write_text(HEAD + "params:\n" + REST, encoding="utf-8")
    tab = win.open_flow(file)
    assert tab is not None and validated(win) == ""
    assert not re.search(r"\bline \d", on_the_parameters_panel(win))


# --- FX-9: Run only this block, refused ------------------------------------------------------------------------------

# sales reads its number from sales.txt (it fails without it), after waiting while hold.txt is there.
SALES = "import os, time\nopen('sales_began.txt', 'w').close()\nwhile os.path.exists('hold.txt'):\n" \
        "    time.sleep(0.05)\noutput = int(open('sales.txt').read())"


def step(name: str, x: int) -> dict:
    """A block that passes on what it gets, and notes it in <name>_got.txt."""
    return python(f"with open('{name}_got.txt', 'a') as f:\n    f.write(f'{{value}}\\n')\noutput = value", ("value",),
                  x=x)


def chain(win, folder: Path, *names: str):
    """begin -> sales -> each of `names` in turn, opened: its tab."""
    blocks = {"begin": MANUAL, "sales": python(SALES, (), x=250)}
    edges = ["begin.start -> sales.after"]
    for k, name in enumerate(names):
        blocks[name] = step(name, 500 + 250 * k)
        edges.append(f"{names[k - 1] if k else 'sales'}.output -> {name}.value")
    return win.open_flow(flow_file(folder / "orders.yaml", blocks, edges))


def add(win, tab, name: str, block: dict, y: int, inside: str | None = None):
    """You put a new block on the canvas (in the Loop `inside`) and call it `name` in Properties."""
    new = tab.doc.add_block(block["type"], 380, y, block["config"], inside)
    select_only(tab, new)
    type_in(field(win, "Name"), name)


def sells(folder: Path, number: int):
    (folder / "sales.txt").write_text(str(number))


def refused(win, qtbot, tab, block: str) -> str:
    """Right-click the block > Run only this block: it does not run. What the Log says of it."""
    got = received(tab.doc.path.parent, block)
    lines = len(all_blocks(win))
    tried = choose(win, qtbot, tab, block, RUN_ONLY)
    said = [line.message for line in all_blocks(win)[lines:] if line.level == "ERROR"]
    assert tried.run is None and received(tab.doc.path.parent, block) == got, f"{block} ran: {tried}"
    assert len(said) == 1, f"no single reason in the Log: {said}"
    return said[0]


def told_to_run_from(tab, said: str) -> str:
    """The block the refusal says to run from: the name after "run from" (also: 'choose "Run from this block on" on
    NAME'); with "run from it" or "run from there", the last block it names before."""
    blocks = "|".join(map(re.escape, sorted(tab.doc.blocks, key=len, reverse=True)))
    says = re.search(r"\brun from\b", said, re.IGNORECASE)
    assert says, f"it does not say which block to run from: {said}"
    after = re.match(rf"\W*(?:(?:this|that) block on\W.*?)?({blocks})\b", said[says.end():], re.DOTALL)
    named = [after[1]] if after else re.findall(rf"\b({blocks})\b", said[:says.start()])
    assert named, f"it names no block to run from: {said}"
    return named[-1]


def run_from(win, qtbot, tab, block: str, answer: str = CARRY_ON):
    """Do what the refusal says: right-click that block > Run from this block on (a Loop's question: `answer`)."""
    with answering(answer):
        run = choose(win, qtbot, tab, block, RUN_ON)
    assert run.status == "success", run.said


def refused_then_run_from(win, qtbot, tab, block: str, source: str, fix=lambda: None):
    """Run only `block` is refused and says to run from `source`; after `fix`, running from there works."""
    said = refused(win, qtbot, tab, block)
    assert told_to_run_from(tab, said) == source, said
    fix()
    run_from(win, qtbot, tab, source)


@pytest.mark.invariant("FX-9")
def test_run_only_this_block_names_the_block_before_it_that_never_ran(win, qtbot, tmp_path):
    """After a run you put a new block, clean, between sales and report, and run only report. It is refused: clean has
    not run; it says to run from clean. Doing so gives report its input."""
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "report")
    assert run_now(win, qtbot, tab).status == "success"
    add(win, tab, "clean", step("clean", 0), 150)
    tab.doc.connect("sales", "output", "clean", "value")
    tab.doc.connect("clean", "output", "report", "value")

    refused_then_run_from(win, qtbot, tab, "report", "clean")

    assert received(tmp_path, "report") == ["10", "10"]


@pytest.mark.invariant("FX-9")
def test_run_only_this_block_names_the_block_before_it_that_was_changed_since_it_ran(win, qtbot, tmp_path):
    """After a run you give sales another output, total, connect it to clean's input and run only clean. It is refused:
    nothing came from sales.total; it says to run from sales. Doing so gives clean the total."""
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "clean")
    assert run_now(win, qtbot, tab).status == "success"
    tab.doc.set_block_value("sales", "code", SALES + "\ntotal = output * 100")
    tab.doc.set_block_value("sales", "outputs", ["output", "total"])
    tab.doc.connect("sales", "total", "clean", "value")

    refused_then_run_from(win, qtbot, tab, "clean", "sales")

    assert received(tmp_path, "clean") == ["10", "1000"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize(("sales_was", "block"), [("failed", "clean"), ("failed", "report"), ("stopped", "report")])
def test_run_only_this_block_names_the_block_that_failed_or_was_stopped_however_far_back(win, qtbot, tmp_path,
                                                                                         sales_was, block):
    """sales failed, or you stopped the run while it went, so clean and report after it got nothing. Run only one of
    them is refused and says to run from sales, also for report, two blocks further on. Once sales can work, doing so
    gives the block its input."""
    tab = chain(win, tmp_path, "clean", "report")
    if sales_was == "failed":
        assert run_now(win, qtbot, tab).status == "failed"
    else:
        (tmp_path / "hold.txt").write_text("")
        win.run_action.trigger()
        qtbot.waitUntil((tmp_path / "sales_began.txt").exists, timeout=60_000)
        menu(win, "Stop").trigger()
        qtbot.waitUntil(lambda: not tab.running, timeout=60_000)
        (tmp_path / "hold.txt").unlink()

    refused_then_run_from(win, qtbot, tab, block, "sales", fix=lambda: sells(tmp_path, 10))

    assert received(tmp_path, block) == ["10"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("block", ["report", "send"])
def test_run_only_this_block_names_the_block_whose_result_is_old_however_far_back(win, qtbot, tmp_path, block):
    """After a run sales is run again alone, with another number: clean, after it, still has what it made of the old
    one. Run only report, or send after it, is refused and says to run from clean. Doing so gives the block the new
    number."""
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "clean", "report", "send")
    assert run_now(win, qtbot, tab).status == "success"
    sells(tmp_path, 12)
    assert choose(win, qtbot, tab, "sales", RUN_ONLY).status == "success"

    refused_then_run_from(win, qtbot, tab, block, "clean")

    assert received(tmp_path, block) == ["10", "12"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("block", ["clean", "report"])
def test_run_only_a_block_that_an_if_left_out_says_to_run_from_the_if(win, qtbot, tmp_path, block):
    """An If, big_enough, sent nothing to clean, so clean and report after it did not run. Run only one of them is
    refused. Running from clean would give nothing again: it says to run from big_enough. With the condition changed,
    doing so gives the block its input."""
    sells(tmp_path, 10)
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {
        "begin": MANUAL, "sales": python(SALES, (), x=250),
        "big_enough": {"type": "logic.if", "config": {"condition": "value > 100"}, "ui": {"x": 500, "y": 0}},
        "clean": step("clean", 750), "report": step("report", 1000)},
        ["begin.start -> sales.after", "sales.output -> big_enough.value", "big_enough.true -> clean.value",
         "clean.output -> report.value"]))
    assert run_now(win, qtbot, tab).status == "success" and received(tmp_path, "clean") == []

    refused_then_run_from(win, qtbot, tab, block, "big_enough",
                          fix=lambda: tab.doc.set_block_value("big_enough", "condition", "value > 5"))

    assert received(tmp_path, block) == ["10"]


@pytest.mark.invariant("FX-9")
def test_run_only_the_block_after_a_loop_says_to_run_from_the_loop_not_from_a_block_inside_it(win, qtbot, tmp_path):
    """One item of the Loop per_region failed in its block fetch, so report after the Loop got nothing. Run only report
    is refused. A block inside a Loop cannot be run from: it says to run from per_region. Once fetch can work, doing so
    gives report every item."""
    fetch = "import os\nif item == 2 and not os.path.exists('fixed.txt'):\n    raise ValueError\noutput = item"
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {
        "begin": MANUAL, "regions": python("output = [1, 2, 3]", (), x=250),
        "per_region": {"type": "logic.loop", "ui": {"x": 500, "y": 0}},
        "fetch": inside("per_region", python(fetch, ("item",), x=60, y=110)), "report": step("report", 1400)},
        ["begin.start -> regions.after", "regions.output -> per_region.items", "per_region.item -> fetch.item",
         "fetch.output -> per_region.result", "per_region.results -> report.value"]))
    assert run_now(win, qtbot, tab).status == "failed" and received(tmp_path, "report") == []

    refused_then_run_from(win, qtbot, tab, "report", "per_region", fix=lambda: (tmp_path / "fixed.txt").write_text(""))

    assert received(tmp_path, "report") == ["[1, 2, 3]"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("told_in", ["the_editor", "a_terminal"])
def test_run_only_the_block_after_a_loop_you_added_a_block_to_says_what_gives_it_every_item(win, qtbot, tmp_path,
                                                                                            told_in):
    """The second item of the Loop per_region failed in its block fetch, the others succeeded. You mend fetch, add clean
    after it, inside the Loop, and run only report, after the Loop. Carrying on from the Loop would keep the items that
    succeeded as they were, without clean. Doing what the refusal says, in the editor or in a terminal, gives report
    what clean made of every item."""
    fetch = "import os\nif item == 2 and not os.path.exists('fixed.txt'):\n    raise ValueError\noutput = item"
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {
        "begin": MANUAL, "regions": python("output = [1, 2, 3]", (), x=250),
        "per_region": {"type": "logic.loop", "ui": {"x": 500, "y": 0}},
        "fetch": inside("per_region", python(fetch, ("item",), x=60, y=110)), "report": step("report", 1400)},
        ["begin.start -> regions.after", "regions.output -> per_region.items", "per_region.item -> fetch.item",
         "fetch.output -> per_region.result", "per_region.results -> report.value"]))
    failed = run_now(win, qtbot, tab)
    assert failed.status == "failed"
    (tmp_path / "fixed.txt").write_text("")
    add(win, tab, "clean", python("output = input * 10"), 250, inside="per_region")
    tab.doc.connect("fetch", "output", "clean", "input")
    tab.doc.connect("clean", "output", "per_region", "result")

    said = refused(win, qtbot, tab, "report")

    assert told_to_run_from(tab, said) == "per_region", said
    if told_in == "the_editor":
        run_from(win, qtbot, tab, "per_region", RUN_ALL if RUN_ALL in said else CARRY_ON)
    else:
        options = re.search(r"--from per_region(?: --[\w-]+)*", said)[0].split()
        ran = taskloom(win, "run", tab.doc.path, *options, "--inputs-from", failed.run)
        assert ran.returncode == 0, ran.stdout + ran.stderr
    assert received(tmp_path, "report") == ["[10, 20, 30]"], said


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("succeeded", ["both_lines", "one_line"])
def test_run_only_a_block_after_one_added_to_the_runs_of_a_merger_says_what_gives_it_every_line(win, qtbot, tmp_path,
                                                                                                succeeded):
    """merge, a Merger set to each line as it finishes, ran check for sales and for costs; both succeeded, or costs
    failed. You add clean after check, and a second Merger, gather, that waits for all lines, with report after it, and
    run only gather in a terminal. Running from merge would keep the runs that succeeded as they were, without clean,
    and gather would get nothing. Doing what the refusal says gives report what clean made of both lines."""
    check = "import os\nif input == 4 and not os.path.exists('fixed.txt'):\n    raise ValueError\noutput = input"
    tab = win.open_flow(flow_file(tmp_path / "orders.yaml", {
        "begin": MANUAL, "sales": python("output = 10", (), x=250), "costs": python("output = 4", (), x=250, y=150),
        "merge": merger(EACH, x=500), "check": python(check, x=750)},
        ["begin.start -> sales.after", "begin.start -> costs.after", "sales.output -> merge.lines",
         "costs.output -> merge.lines", "merge.value -> check.input"]))
    if succeeded == "both_lines":
        (tmp_path / "fixed.txt").write_text("")
    before = run_now(win, qtbot, tab)
    assert before.status == ("success" if succeeded == "both_lines" else "failed")
    (tmp_path / "fixed.txt").write_text("")
    add(win, tab, "clean", python("output = input * 10"), 300)
    add(win, tab, "gather", merger(ALL), 450)
    report = "open('report_got.txt', 'a').write(f'{sorted(input.values())}\\n')"
    add(win, tab, "report", python(report, outputs=()), 600)
    tab.doc.connect("check", "output", "clean", "input")
    tab.doc.connect("clean", "output", "gather", "lines")
    tab.doc.connect("gather", "value", "report", "input")

    menu(win, "Save").trigger()

    said = taskloom(win, "run", tab.doc.path, "--only", "gather", "--inputs-from", before.run).stderr

    if re.search(r"\brun from\b", said):
        run_from(win, qtbot, tab, told_to_run_from(tab, said))
    else:
        assert "run the whole flow" in said and run_now(win, qtbot, tab).status == "success", said
    assert received(tmp_path, "report") == ["[40, 100]"], said


@pytest.mark.invariant("FX-9")
def test_run_only_this_block_with_several_inputs_missing_names_the_first_block(win, qtbot, tmp_path):
    """After a run you connect to report a new output of sales and then a new one of clean, which comes after sales. Run
    only report is refused and says to run from sales, the first. Doing so gives report both."""
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "clean", "report")
    assert run_now(win, qtbot, tab).status == "success"
    for block, output in (("sales", "total"), ("clean", "stock")):
        code = tab.doc.blocks[block]["config"]["code"]
        tab.doc.set_block_value(block, "code", f"{code}\n{output} = output * 100")
        tab.doc.set_block_value(block, "outputs", ["output", output])
    tab.doc.set_block_value("report", "code", "open('report_got.txt', 'a').write(f'{total} {stock} {value}\\n')")
    tab.doc.set_block_value("report", "outputs", [])
    tab.doc.set_block_value("report", "inputs", ["total", "stock", "value"])
    tab.doc.connect("sales", "total", "report", "total")
    tab.doc.connect("clean", "stock", "report", "stock")

    refused_then_run_from(win, qtbot, tab, "report", "sales")

    assert received(tmp_path, "report") == ["10", "1000 1000 10"]


@pytest.mark.invariant("FX-9")
@pytest.mark.parametrize("south_comes", ["straight_to_report", "through_clean"])
def test_run_only_a_block_that_running_from_no_one_block_can_feed_says_to_run_the_whole_flow(win, qtbot, tmp_path,
                                                                                            south_comes):
    """After a run you add two blocks, north and south, that both lead to report: south straight, or through clean, new
    too. Run only report is refused. Running from north would be refused for want of south, and from south for want of
    north, so it says neither: it names both blocks without a result (for south: it or clean, which brings its result)
    and says to run the whole flow. Run now gives report everything at the first try."""
    sells(tmp_path, 10)
    tab = chain(win, tmp_path, "report")
    assert run_now(win, qtbot, tab).status == "success"
    for y, (name, number) in enumerate((("north", 20), ("south", 30)), 1):
        add(win, tab, name, python(f"output = {number}", ()), 150 * y)
        tab.doc.connect("begin", "start", name, "after")
    tab.doc.set_block_value("report", "code", "open('report_got.txt', 'a').write(f'{value} {north} {south}\\n')")
    tab.doc.set_block_value("report", "outputs", [])
    tab.doc.set_block_value("report", "inputs", ["value", "north", "south"])
    if south_comes == "through_clean":
        add(win, tab, "clean", step("clean", 0), 450)
        tab.doc.connect("south", "output", "clean", "value")
    tab.doc.connect("north", "output", "report", "north")
    tab.doc.connect("clean" if south_comes == "through_clean" else "south", "output", "report", "south")

    said = refused(win, qtbot, tab, "report")

    assert re.search(r"\bnorth\b", said), f"north has no result: {said}"
    assert re.search(r"\b(south|clean)\b" if south_comes == "through_clean" else r"\bsouth\b", said), \
        f"south has no result either: {said}"
    assert re.search(r"\brun the whole flow\b", said, re.IGNORECASE), said
    assert not re.search(r"\brun from\b", said, re.IGNORECASE), f"running from there is refused again: {said}"
    assert run_now(win, qtbot, tab).status == "success"
    assert received(tmp_path, "report") == ["10", "10 20 30"]


@pytest.mark.invariant("FX-9")
def test_the_refusal_names_a_renamed_block_by_the_name_it_has_now(win, qtbot, tmp_path):
    """sales failed; you call it orders in Properties, then run only clean. The refusal says to run from orders, the
    name you see, and does not say sales. Doing so gives clean its input."""
    tab = chain(win, tmp_path, "clean")
    assert run_now(win, qtbot, tab).status == "failed"
    select_only(tab, "sales")
    type_in(field(win, "Name"), "orders")

    said = refused(win, qtbot, tab, "clean")

    assert told_to_run_from(tab, said) == "orders" and not re.search(r"\bsales\b", said), said
    sells(tmp_path, 10)
    run_from(win, qtbot, tab, "orders")
    assert received(tmp_path, "clean") == ["10"]
