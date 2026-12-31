"""The colours of the levels in the Log's lines, long messages or not: what mutation testing of long outputs
(docs/promises/long-output.mutants.yaml) found no test for. In the real editor (the `win` fixture), with a run written
to the run history as a run writes it."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor  # noqa: E402

from taskloom.editor.canvas import STATUS_COLORS  # noqa: E402
from taskloom.history import History  # noqa: E402
from tests.test_log_in_context import log_lines, one_job  # noqa: E402
from tests.test_long_output_mutants import drawn  # noqa: E402


def test_a_warning_and_a_retry_are_amber_in_the_log_and_the_runs_done_green_as_on_the_canvas(win, tmp_path):
    """You open a flow whose latest run said a line, a warning and that it tries again, and ended well. In the Log the
    words WARNING and RETRY have the amber of a block that runs, DONE the green of one that ended well; INFO is
    written as the message after it is."""
    flow, t = one_job(tmp_path / "levels.yaml"), "2026-11-20T09:00:00.000"
    history = History(win.home.history_db)
    try:
        run_id = history.start_run(flow.stem, str(flow.resolve()), {}, t, "manual")
        for level, message in (("INFO", "plain words"), ("WARNING", "disk nearly full"), ("RETRY", "tries again")):
            history({"event": "log", "run_id": run_id, "ts": t, "block": "job", "level": level, "message": message})
        history({"event": "run_finished", "run_id": run_id, "ts": t, "status": "success"})
    finally:
        history.close()
    win.open_flow(flow)

    assert [line.level for line in log_lines(win)] == ["INFO", "INFO", "WARNING", "RETRY", "DONE"]
    colours = {word: drawn(win, word).foreground().color() for word in ("WARNING", "RETRY", "DONE")}
    running, success = QColor(STATUS_COLORS["running"]), QColor(STATUS_COLORS["success"])
    assert colours == {"WARNING": running, "RETRY": running, "DONE": success}
    assert drawn(win, "INFO").foreground() == drawn(win, "plain words").foreground()
