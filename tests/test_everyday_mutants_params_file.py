"""A flow's file as you save it and open it again: its name, its letters and its line ends
(docs/promises/save-as-and-amend.yaml, SA-2; docs/promises/everyday-fixes.yaml, FX-8: what the file holds is not lost);
and a file that is no flow, refused word for word."""
import locale

import pytest

pytest.importorskip("PySide6")

from tests.test_paths_editor_editing import menu, param_rows, save_as, saved, type_in  # noqa: E402


@pytest.fixture
def no_utf8():
    """The computer's own encoding has no letter with an accent, as Windows' own has no ✓."""
    before = locale.setlocale(locale.LC_CTYPE)
    locale.setlocale(locale.LC_CTYPE, "C")
    yield
    locale.setlocale(locale.LC_CTYPE, before)


@pytest.mark.invariant("SA-2")
@pytest.mark.parametrize("typed, name", [(None, "orders"), ("Daily sales", "Daily sales")], ids=["no_name", "a_name"])
def test_a_new_flow_takes_the_name_of_its_first_file_unless_you_gave_it_one(win, tmp_path, monkeypatch, typed, name):
    """File > New flow, saved as orders.yaml: its name is orders, in the file and on the Flow tab. One you called Daily
    sales before keeps that name. Saved again, neither changes."""
    menu(win, "New flow").trigger()
    tab = win.current
    if typed:
        type_in(win.flow_settings.name, typed)
    save_as(monkeypatch, tmp_path / "orders.yaml")
    assert win.save(tab)

    assert saved(tmp_path / "orders.yaml")["name"] == name and win.flow_settings.name.text() == name
    type_in(win.flow_settings.description, "The orders of the day")
    assert win.save(tab)
    again = saved(tmp_path / "orders.yaml")
    assert (again["name"], again["description"]) == (name, "The orders of the day")
    assert {key.lower() for key in again} == set(again) and list(again).count("name") == 1


@pytest.mark.invariant("FX-8")
def test_a_flow_is_saved_as_utf_8_with_plain_line_ends_whatever_the_computers_own_encoding(win, tmp_path, no_utf8):
    """On a computer whose own encoding cannot write ñ or ✓ you change a parameter of a flow that has them and save. The
    file has them, in UTF-8, and ends its lines as Git wants them; opened again, so has the panel."""
    file = tmp_path / "orders.yaml"
    file.write_bytes("name: Ventas año\nparams:\n  region: {type: text, value: España}\n"
                     "blocks:\n  begin: {type: trigger.manual}\n".encode("utf-8"))
    tab = win.open_flow(file)
    win.parameters.table.item(0, 3).setText("España ✓")
    assert win.save(tab)

    text = file.read_bytes().decode("utf-8")
    assert "Ventas año" in text and "España ✓" in text and "\r" not in text
    assert win.close_tab(tab)
    win.open_flow(file)
    assert param_rows(win) == [("region", "text", "value", "España ✓", "España ✓")]


@pytest.mark.invariant("FX-8")
def test_a_file_that_is_no_flow_is_refused_naming_the_file_and_saying_so(win, tmp_path):
    """You open a file that has a list. The message says which file it is and that it is not a flow file."""
    file = tmp_path / "names.yaml"
    file.write_text("- rows\n- folder\n", encoding="utf-8")
    assert win.open_flow(file) is None
    assert win.message_boxes == [("warning", ("Cannot open flow", f"{file.resolve()}: not a flow file"))]
    win.message_boxes.clear()
