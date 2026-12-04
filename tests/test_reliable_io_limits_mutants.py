"""Run Query's login and its Log, the connection's Login time limit, and the "If one fails" settings with their worst
case in Properties: what a user sees of them that the tests of stage 7a left unread (mutation run 2, group E), for
the promises RL-7, RL-11, RL-12 and RL-18 of docs/promises/reliable-io.yaml.

Through the real entry points only: `taskloom validate`, `taskloom connection test` and `taskloom run` against a
temporary Taskloom folder (and the tests' H2 database server where a database is needed), the engine's public run
(run_flow) in this process where what is left in the database after a run's end is read, and the editor window (the
`win` fixture) with its fields typed into, its lists picked from, the mouse rested on its rows and its buttons
clicked.
"""
import json
import os
import socket
import threading
import time
from collections import Counter

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QColor  # noqa: E402
from PySide6.QtWidgets import QDialogButtonBox, QLabel, QMessageBox  # noqa: E402

from tests.test_docs_help import card_lines, hover  # noqa: E402
from tests.test_group_properties import (GIVE_UP, IF_ONE_FAILS, TRIES, TRIES_REFUSED, TRY_AGAIN, WAIT,  # noqa: E402
                                         body, choose, lines_flow, loop_flow, plain, saved_config, sentence,
                                         sentences, type_into)
from tests.test_paths_database import add_connection, query_flow, write_flow  # noqa: E402
from tests.test_paths_editor_editing import clean, error_shown, field, select_only, settle  # noqa: E402
from tests import test_run_query_cancel  # noqa: E402
from tests.test_run_query_cancel import InProcess, login_limit_field, query_block  # noqa: E402

# Its fixtures: java, this process's JVM with H2's driver, and database, an H2 database of the test's own.
java, database = test_run_query_cancel.java, test_run_query_cancel.database

LIMIT_WORDS = "its Login time limit (login_timeout) must be a whole number of seconds, 1 or more, not"


def shown(win) -> set[str]:
    """Every line of text Properties shows now (row names, sentences, red lines), as written."""
    return {plain(label.text()) for label in body(win).findChildren(QLabel)
            if label.isVisibleTo(body(win)) and plain(label.text())}


# --- Tries and Give up after: which values are taken (RL-7) ---------------------------------------------------------

@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("written, said", [(2.5, "2.5"), (True, "True")])
def test_tries_written_as_a_fraction_or_as_true_in_a_flow_file_is_refused_saying_it_expects_a_whole_number(
        env, written, said):
    """RL-7: Tries is a whole number of tries. A flow file whose Loop has tries: 2.5 or tries: true (not 2, not 1) is
    refused by `taskloom validate` in words that say what it expected and what it got, and `taskloom run` runs
    nothing."""
    path = loop_flow(env.root, {"if_one_fails": TRY_AGAIN, "tries": written})

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    errors = [line for line in checked.stderr.splitlines() if line.startswith("error:")]
    assert checked.returncode != 0, checked.stdout + checked.stderr
    assert any("each" in line and f"Tries: expected an integer, got {said}" in line for line in errors), checked.stderr
    assert ran.returncode != 0
    assert not (env.root / "report.json").exists()


@pytest.mark.invariant("RL-7")
def test_give_up_after_of_one_second_is_taken_and_the_sentence_says_1_second(win, tmp_path):
    """RL-7: any time over 0 is a give-up time. Give up after typed as 1s shows no red line, the sentence says
    "tries again for at most 1 second", and the flow file keeps 1s."""
    path = loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN})
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, "each")
        type_into(win, GIVE_UP, "1s")

        assert error_shown(win) == ""
        assert sentence(win) == "up to 3 tries per item; tries again for at most 1 second after the first round"
        assert str(saved_config(win, tab, path, "each").get("give_up_after")) == "1s"
    finally:
        clean(win)


# --- the worst case in Properties: only it, grey, whole (RL-7, RL-18) -------------------------------------------------

@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-18")
def test_properties_shows_no_line_of_its_own_where_the_sentence_would_be_in_stop_or_with_tries_refused(win, tmp_path):
    """RL-7: the sentence on the worst case is the one line "try it again after the others" adds under If one fails,
    with Tries, Wait and Give up after. In stop, Properties shows nothing in its place; nor while Tries holds a value
    it refuses (a flow file's tries: 0), where the red line says why instead."""
    path = loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN, "tries": 0})
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, "each")
        refused, refused_line = shown(win), plain(error_shown(win))
        assert TRIES_REFUSED in refused_line, refused_line
        assert sentences(win) == []
        type_into(win, TRIES, "3")
        assert error_shown(win) == ""
        again, (said,) = shown(win), sentences(win)
        choose(win, IF_ONE_FAILS, "stop")
        stop = shown(win)

        assert refused - {refused_line} <= again, refused - again  # nothing but the red line in the sentence's place
        assert again - stop == {TRIES, WAIT, GIVE_UP, said}, again - stop
        assert stop <= again, stop - again  # stop adds no line of its own
    finally:
        clean(win)


def ink(label: QLabel) -> tuple[int, int]:
    """(the lightness of the label's background, of its text) as the screen shows them: the background is the colour
    most of its pixels have, the text the pixel that differs most from it."""
    image = label.grab().toImage()
    pixels = [image.pixel(x, y) for x in range(image.width()) for y in range(image.height())]
    background = QColor(Counter(pixels).most_common(1)[0][0]).lightness()
    text = max((QColor(p).lightness() for p in set(pixels)), key=lambda light: abs(light - background))
    return background, text


@pytest.mark.invariant("RL-7")
def test_the_worst_case_sentence_is_grey_lighter_than_the_names_of_the_rows(win, tmp_path):
    """RL-7: the sentence under If one fails is grey (the colour of a hint), set apart from the black names of the
    rows: its text stands out from the background clearly less than a row name's does."""
    tab = win.open_flow(loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN}))
    try:
        settle()
        select_only(tab, "each")
        said = next(label for label in body(win).findChildren(QLabel)
                    if label.isVisibleTo(body(win)) and "tries per item" in label.text())
        name = next(label for label in body(win).findChildren(QLabel)
                    if label.isVisibleTo(body(win)) and label.text() == TRIES)

        said_background, said_text = ink(said)
        name_background, name_text = ink(name)
        assert abs(said_text - said_background) + 40 < abs(name_text - name_background), (ink(said), ink(name))
    finally:
        clean(win)


@pytest.mark.invariant("RL-7")
def test_a_worst_case_sentence_wider_than_properties_wraps_and_is_read_whole_without_scrolling_sideways(
        win, tmp_path):
    """RL-7: the sentence is read whole however long it gets: with Tries 1234567890123 and Give up after 999999s it is
    wider than the Properties panel can be, and it goes on onto a second line, all of it in view, with no scrolling
    sideways."""
    tab = win.open_flow(loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN}))
    try:
        settle()
        select_only(tab, "each")
        type_into(win, TRIES, "1234567890123")
        type_into(win, GIVE_UP, "999999s")
        settle()
        said = next(label for label in body(win).findChildren(QLabel)
                    if label.isVisibleTo(body(win)) and "tries per item" in label.text())
        view = win.properties.viewport()

        assert sentence(win) == ("up to 1234567890123 tries per item; tries again for at most 999999 seconds after the "
                                 "first round")
        assert said.fontMetrics().horizontalAdvance(said.text()) > view.width()  # (on one line it could not fit)
        assert win.properties.horizontalScrollBar().maximum() == 0
        assert 0 <= said.mapTo(view, said.rect().topLeft()).x()
        assert said.mapTo(view, said.rect().topRight()).x() < view.width()
        assert said.height() >= 2 * said.fontMetrics().lineSpacing() - 2  # (on two lines)
    finally:
        clean(win)


@pytest.mark.invariant("RL-7")
@pytest.mark.parametrize("typed, said", [("1000000s", "1000000 seconds"), ("1234567s", "1234567 seconds")])
def test_a_give_up_time_of_a_million_seconds_or_more_is_said_in_plain_digits_in_the_worst_case_sentence(
        win, tmp_path, typed, said):
    """RL-7: the sentence says the give-up time as the number it is: Give up after typed as a million seconds or more,
    not whole minutes, shows that many seconds in plain digits ("1234567 seconds"), never cut short with an exponent
    ("1.23457e+06 seconds")."""
    tab = win.open_flow(loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN}))
    try:
        settle()
        select_only(tab, "each")
        type_into(win, GIVE_UP, typed)

        assert error_shown(win) == ""
        assert sentence(win) == f"up to 3 tries per item; tries again for at most {said} after the first round"
    finally:
        clean(win)


# --- the If one fails settings' help (RL-7, RL-18) -------------------------------------------------------------------

CARDS = {
    IF_ONE_FAILS: ["stop: no new line starts, those running end, then it fails; go on with the others: every line "
                   "runs once, then it passes on the lines that worked and lists the failed ones on its error output; "
                   "try it again after the others: as go on with the others, but each failed line is tried again once "
                   "the others have had their try, up to Tries times"],
    TRIES: ["How many tries each line has at most, the first one included: a whole number, 1 or more. A block's own "
            "Retry makes its attempts within each try.", "Examples: 2 · 3 · 5"],
    WAIT: ["How long after its failure a line is tried again at the earliest (0: as soon as the others have had their "
           "try), e.g. 30s, 10m or 1h.", "Examples: 0 · 1m · 10m"],
    GIVE_UP: ["How long after every line has had its first try a try again may still start, e.g. 30m or 2h; a try "
              "under way then runs to its end.", "Examples: 30m · 1h · 4h"],
}


@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-18")
def test_resting_the_mouse_on_each_if_one_fails_setting_shows_what_it_does_and_its_examples(win, qtbot, tmp_path):
    """RL-7, RL-18: resting the mouse on If one fails, Tries, Wait or Give up after of a Splitter in try it again after
    the others shows a card saying what the setting does, in words written for a line, and its examples."""
    tab = win.open_flow(lines_flow(tmp_path, split={"if_one_fails": TRY_AGAIN}))
    try:
        settle()
        select_only(tab, "split")
        cards = {label: card_lines(hover(qtbot, win, field(win, label), label, f"Splitter › {label}"))
                 for label in CARDS}

        for label, lines in CARDS.items():
            for line in lines:
                assert line in cards[label], (label, cards[label])
    finally:
        clean(win)


@pytest.mark.invariant("RL-7")
@pytest.mark.invariant("RL-18")
@pytest.mark.parametrize("kind, block, one", [("Loop", "each", "an item"), ("Splitter", "split", "a line")])
def test_the_wait_help_says_an_item_for_a_loop_and_a_line_for_a_splitter(win, qtbot, tmp_path, kind, block, one):
    """RL-7, RL-18: resting the mouse on Wait in try it again after the others says how long after its failure one of
    what the block runs is tried again, in good English for it: "an item" for a Loop, "a line" for a Splitter. No card
    of a Loop's If one fails settings says "a item"."""
    path = (loop_flow(tmp_path, {"if_one_fails": TRY_AGAIN}) if kind == "Loop"
            else lines_flow(tmp_path, split={"if_one_fails": TRY_AGAIN}))
    tab = win.open_flow(path)
    try:
        settle()
        select_only(tab, block)
        cards = {label: card_lines(hover(qtbot, win, field(win, label), label, f"{kind} › {label}"))
                 for label in CARDS}

        assert (f"How long after its failure {one} is tried again at the earliest (0: as soon as the others have had "
                "their try), e.g. 30s, 10m or 1h.") in cards[WAIT], cards[WAIT]
        assert not [line for lines in cards.values() for line in lines if " a item" in line], cards
    finally:
        clean(win)


# --- the Login time limit as written and as typed (RL-12) ------------------------------------------------------------

@pytest.mark.invariant("RL-12")
@pytest.mark.parametrize("written, said", [("true", "True"), ("2.5", "2.5")])
def test_a_login_time_limit_written_by_hand_as_true_or_a_fraction_is_refused_by_validate_naming_the_connection(
        env, written, said):
    """RL-12: a Login time limit is whole seconds, 1 or more. A connection in connections.yaml with login_timeout:
    true or 2.5 (not 1 s, not 2 s) is refused by `taskloom validate` for the Run Query using it, naming the connection
    and what it holds; `taskloom run` runs nothing."""
    env.write("home/connections.yaml", f"""
        slow_db:
          kind: jdbc
          driver: org.h2.Driver
          url: "jdbc:h2:tcp://127.0.0.1:9/mem:never"
          login_timeout: {written}
    """)
    path = query_flow(env, "select 1 as one", connection="slow_db")

    checked = env.taskloom("validate", path)
    ran = env.taskloom("run", path)

    errors = [line for line in checked.stderr.splitlines() if line.startswith("error:")]
    assert checked.returncode != 0, checked.stdout + checked.stderr
    assert any(f"the connection slow_db: {LIMIT_WORDS} {said}" in line for line in errors), checked.stderr
    assert ran.returncode != 0 and f"{LIMIT_WORDS} {said}" in ran.stderr, ran.stderr[-3000:]


@pytest.mark.invariant("RL-12")
def test_connections_refuses_a_login_time_limit_typed_as_a_word_in_a_box_over_the_dialog_and_saves_nothing(
        win, qtbot, tmp_path, monkeypatch):
    """RL-12: in Connections…, a database connection's Login time limit typed as "ten" (with its address changed too)
    is refused when Save is pressed: a box over the dialog, titled Not saved, names the connection and says why and
    that nothing is saved; connections.yaml is as it was and the dialog stays open."""
    from taskloom.editor.dialogs import ConnectionsDialog

    kept = tmp_path / "home" / "connections.yaml"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(yaml.safe_dump({"slow_db": {
        "kind": "jdbc", "driver": "org.h2.Driver", "url": "jdbc:h2:tcp://127.0.0.1:9/mem:never",
        "properties": {"user": "sa"}, "login_timeout": 5}}, sort_keys=False), encoding="utf-8")
    before = kept.read_text(encoding="utf-8")
    boxes, seen = [], {}
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: boxes.append(a) or QMessageBox.Ok))

    def edit(dialog):
        dialog.show()
        item = dialog.names.findItems("slow_db", Qt.MatchExactly)[0]
        qtbot.mouseClick(dialog.names.viewport(), Qt.LeftButton, pos=dialog.names.visualItemRect(item).center())
        dialog.edits["url"].setText("jdbc:h2:tcp://127.0.0.1:9/mem:elsewhere")
        limit = login_limit_field(dialog)
        limit.selectAll()
        qtbot.keyClick(limit, Qt.Key_Backspace)
        qtbot.keyClicks(limit, "ten")
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()
        seen.update(dialog=dialog, open=dialog.isVisible(), result=dialog.result())
        dialog.reject()
        return 0

    monkeypatch.setattr(ConnectionsDialog, "exec", edit)
    next(a for a in win.findChildren(QAction) if a.text() == "Connections…").trigger()  # Tools -> Connections…

    assert boxes == [(seen["dialog"], "Not saved", f"slow_db: {LIMIT_WORDS} 'ten'.\n\nNothing is saved.")], boxes
    assert seen["open"] and seen["result"] != ConnectionsDialog.Accepted
    assert kept.read_text(encoding="utf-8") == before


# --- logging in: the driver jars, Java, a login that comes late (RL-12) --------------------------------------------

@pytest.mark.invariant("RL-12")
def test_a_connection_test_names_every_driver_jar_that_is_missing(env):
    """RL-12 (logging in to a connection): a database connection whose two driver jars are not there fails its test,
    saying "JDBC driver jar(s) not found:" and both jars, each in full (as this computer writes a path), one after the
    other."""
    first, second = env.root / "drivers" / "first.jar", env.root / "drivers" / "second.jar"
    env.write("home/connections.yaml", f"""
        slow_db:
          kind: jdbc
          driver: org.h2.Driver
          url: "jdbc:h2:tcp://127.0.0.1:9/mem:never"
          jars: ["{first.as_posix()}", "{second.as_posix()}"]
    """)

    test = env.taskloom("connection", "test", "slow_db")

    assert test.returncode != 0
    assert f"JDBC driver jar(s) not found: {first}, {second}" in test.stderr, test.stderr


@pytest.mark.invariant("RL-12")
def test_logging_in_uses_the_java_named_by_the_java_home_setting_even_when_JAVA_HOME_names_another(jdbc_env, h2_server):
    """RL-12 (logging in to a connection; the guide: "set java_home in settings.yaml (or JAVA_HOME)"): the java_home
    setting is the Java used. Set to a folder without Java while JAVA_HOME names a real one, the connection's test
    fails saying Java was not found and to set java_home; it does not log in with the other Java."""
    nowhere = (jdbc_env.root / "no-java-here").as_posix()
    (jdbc_env.root / "no-java-here").mkdir()
    jdbc_env.write("home/settings.yaml", f"java_home: '{nowhere}'\n")
    jdbc_env.env["JAVA_HOME"] = h2_server["java_home"]

    test = jdbc_env.taskloom("connection", "test", "warehouse")

    assert test.returncode != 0, test.stdout
    assert "Java was not found" in test.stderr and "java_home" in test.stderr, test.stderr


class SlowDoor:
    """A way in to the tests' H2 server that lets a login through only `delay` seconds after it came: it takes the
    connection, waits, then passes everything on both ways. `answered`: when the database's first answer went back;
    `ended`: when the connection ended, from either side (time.monotonic(); None until then)."""

    def __init__(self, h2_port: int, name: str, delay: float):
        self.h2_port, self.delay = h2_port, delay
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.url = f"jdbc:h2:tcp://127.0.0.1:{self.sock.getsockname()[1]}/mem:{name}"
        self.answered = self.ended = None
        self._open = []
        threading.Thread(target=self._take, daemon=True).start()

    def _take(self):
        try:
            client, _ = self.sock.accept()
        except OSError:
            return
        time.sleep(self.delay)
        server = socket.create_connection(("localhost", self.h2_port))
        self._open += [client, server]
        threading.Thread(target=self._pass, args=(client, server, False), daemon=True).start()
        self._pass(server, client, True)

    def _pass(self, source, to, answers: bool):
        try:
            while data := source.recv(65536):
                if answers and self.answered is None:
                    self.answered = time.monotonic()
                to.sendall(data)
        except OSError:
            pass
        if self.ended is None:
            self.ended = time.monotonic()
        for end in (source, to):
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self):
        self.sock.close()
        for conn in self._open:
            conn.close()


@pytest.mark.invariant("RL-12")
def test_a_login_that_comes_after_the_login_limit_is_closed_and_leaves_no_session_in_the_database(
        jdbc_env, h2_server, java, database):
    """RL-12: a login past the connection's Login time limit fails the block ("could not log in to late_db within
    1 s"). When the database lets it in after all, 3 seconds later, while Taskloom still runs (here the engine's run in
    this process; in `taskloom run`, the rest of the run), that late login is closed at once: its connection ends,
    and the database is left with no session of it."""
    db = database()
    door = SlowDoor(h2_server["port"], db.name, delay=3)
    try:
        add_connection(jdbc_env, h2_server, "late_db", db.name, "", url=door.url, login_timeout=1)
        run = InProcess(jdbc_env, write_flow(jdbc_env, {"blocks": {"q": query_block("late_db", "select 1 as one")}}))
        result = run.finish(30)

        assert result.status == "failed"
        assert "could not log in to late_db within 1 s" in run.said("q"), run.said("q")
        assert db.wait(lambda: door.answered is not None, 20) is not None, "the database never answered the login"
        assert db.wait(lambda: door.ended is not None, 10) is not None, \
            f"the late login was never closed; the database has: {db.sessions()}"
        assert db.wait(db.idle, 5) is not None, f"the late login is still in the database: {db.sessions()}"
    finally:
        door.close()


# --- what Run Query's Log says of the rows (RL-11) ----------------------------------------------------------------

@pytest.mark.invariant("RL-11")
def test_the_log_counts_the_rows_streamed_so_far_after_each_chunk_and_the_rows_the_query_returned(jdbc_env):
    """RL-11 (the result written whole): a query of 120 rows read 50 at a time says in the Log, after each chunk, how
    many rows are written so far (50, 100, 120), then that the query returned 120 rows."""
    path = query_flow(jdbc_env, "select x as id from system_range(1, 120)", chunk_size=50)

    ran = jdbc_env.taskloom("run", path, "--json-events")

    assert ran.returncode == 0, ran.stderr[-3000:]
    events = [json.loads(line) for line in ran.stdout.splitlines() if line.startswith("{")]
    said = [e.get("message") for e in events if e["event"] == "log" and e.get("block") == "q"]
    assert [line for line in said if "rows" in str(line)] == [
        "streamed 50 rows to parquet", "streamed 100 rows to parquet", "streamed 120 rows to parquet",
        "query returned 120 rows"], said
