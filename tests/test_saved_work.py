"""Saving work in the window and continuing it in another one."""

import os
import shutil
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app.analysis.calculations import Alignment, Operation
from app.analysis.events import EventKind
from app.core.models import DecimalConvention
from app.ui.comparison_window import ComparisonWindow
from app.ui.import_preview import ImportOptions, ImportPreview
from app.ui.import_several import ImportSeveral
from app.ui.main_window import MainWindow
from conftest import fixture_path
from test_analysis_ui import calculate, find
from test_comparison_window import drawn, pick
from test_graph_view import item_named
from test_ui import choose, qt, table  # noqa: F401  (fixtures)

LOGS = ["cluster_driving.CSV", "cluster_engine_start.CSV", "cluster_time_gap.CSV"]
BUTTONS = QMessageBox.StandardButton


@pytest.fixture
def said(monkeypatch):
    """Messages shown to the user. A question that no test expects fails instead of waiting."""
    texts = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: texts.append(box.text()))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: pytest.fail(a[2]))
    return texts


@pytest.fixture
def windows(qt, said, monkeypatch):
    opened = []

    def make():
        opened.append(MainWindow())
        return opened[-1]

    yield make
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTONS.Discard)
    for item in opened:
        item.close()


@pytest.fixture
def logs(tmp_path):
    folder = tmp_path / "logs"
    folder.mkdir()
    return [Path(shutil.copy(fixture_path(n), folder)) for n in LOGS]


def open_logs(window, monkeypatch, paths, options=ImportOptions()):
    monkeypatch.setattr(ImportSeveral, "exec", lambda self: True)
    monkeypatch.setattr(ImportPreview, "exec", lambda self: True)
    window.open_paths(paths, options)


def save_as(window, monkeypatch, target):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    return window.save_work_as()


def note(window, monkeypatch, sample, text):
    window.graph.set_cursor(window.graph.series[0].x[sample])
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a: (text, True))
    window.add_note()


def switch(window, index):
    window.log_box.setCurrentIndex(index)
    window.log_box.activated.emit(index)


def comparisons(window):
    return [c.window for c in window._comparisons if c.window]


def look(window):
    """What the user sees of the shown log."""
    graph = window.graph
    return {
        "document": window.document.sha256,
        "channels": [c.channel for c in window.explorer.channels()],
        "graphs": [[(s.name, c) for s, c in p.members] for p in graph.panels],
        "numbers": [np.nan_to_num(s.numbers, nan=-1e9).tolist() for s in graph.series],
        "axis": graph.axis_box.currentText(),
        "range": graph.selection,
        "view": graph.view,
        "statistics": table(window.statistics),
        "events": table(window.events.table),
    }


def test_work_on_one_log_is_continued(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    for name in ("Oil Temperature", "Coolant Temperature"):
        item_named(window, name).setCheckState(0, Qt.CheckState.Checked)
    item_named(window, "Vehicle Speed").setCheckState(0, Qt.CheckState.Unchecked)
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    calculate(window, monkeypatch, Operation.AVERAGE, "Rate of Vehicle Speed")
    # A calculated channel that is listed but not ticked stays that way.
    item_named(window, "Rate of Vehicle Speed").setCheckState(0, Qt.CheckState.Unchecked)
    find(window, monkeypatch, EventKind.PEAK, 0.1)
    note(window, monkeypatch, 5, "ääni alkaa")
    low, high = window.graph._full_view()
    window.graph._set_view(low + 10, high - 10)
    window.graph.select((round(low + 12, 2), round(high - 12, 2)))
    before = look(window)
    assert before["view"] and before["events"] and len(before["graphs"]) == 2

    target = tmp_path / "work.uvcds"
    assert save_as(window, monkeypatch, target)
    assert not window.events.unsaved
    assert window.windowTitle() == "cluster_driving.CSV (work.uvcds) - Universal VCDS"
    other = windows()
    other.open_work(target)
    after = look(other)
    assert after.pop("view") == pytest.approx(before.pop("view"))
    assert after == before
    assert other.windowTitle() == window.windowTitle()


def test_several_logs_and_their_comparison(windows, said, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs)
    [comparison] = comparisons(window)
    comparison.starts_button.click()
    comparison.move_box.setCurrentIndex(1)
    comparison.move_box.activated.emit(1)
    comparison.shift_box.setValue(comparison.shift_box.value() + 1.5)
    comparison.difference_box.setChecked(True)
    choose(comparison.alignment_box, Alignment.LINEAR)
    pick(comparison, "Vehicle Speed", 0, log=2)
    pick(comparison, "Oil Temperature", 1, log=3)
    comparison.separate_box.setChecked(True)
    x = comparison.view.series[0].x
    comparison.view.select((round(x[2], 2), round(x[9], 2)))
    note(window, monkeypatch, 3, "first")
    switch(window, 2)
    note(window, monkeypatch, 4, "third")
    before = (drawn(comparison), table(comparison.statistics), comparison.view.notes,
              comparison.matches.table(), comparison.work())

    target = tmp_path / "work.uvcds"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    comparison.save_action.trigger()  # saving works from the comparison too
    assert target.exists() and "work.uvcds" in comparison.statusBar().currentMessage()

    other = windows()
    other.open_paths([target])  # as when the file is dropped on the program
    assert said == []
    assert other.document.filename == LOGS[2] and other.log_box.count() == 3
    assert [e.comment for e in other.events.events] == ["third"]
    [again] = comparisons(other)
    assert (drawn(again), table(again.statistics), again.view.notes, again.matches.table(),
            again.work()) == before
    assert again.alignment_box.isEnabled()
    switch(other, 0)
    assert [e.comment for e in other.events.events] == ["first"]
    switch(other, 1)
    assert other.events.events == [] and len(other.graph.series) == 1
    other.close_log()  # looking around is not a change that needs saving


def test_settings_of_the_import_are_kept(windows, monkeypatch, tmp_path):
    window = windows()
    log = Path(shutil.copy(fixture_path("ambiguous_decimal.csv"), tmp_path))
    open_logs(window, monkeypatch, [log], ImportOptions(decimal=DecimalConvention.COMMA))
    before = look(window)
    save_as(window, monkeypatch, tmp_path / "work.uvcds")
    other = windows()
    other.open_work(tmp_path / "work.uvcds")
    assert look(other) == before
    assert other._logs[0].options.decimal is DecimalConvention.COMMA


def test_changes_are_asked_about_and_saved(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    target = tmp_path / "work.uvcds"
    save_as(window, monkeypatch, target)
    item_named(window, "Oil Temperature").setCheckState(0, Qt.CheckState.Checked)
    assert window._may_discard()  # a tick is quick to do again
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or BUTTONS.Cancel)
    window.close_log()
    assert asked == ["Save the changes to work.uvcds first?"] and window.document
    monkeypatch.setattr(QMessageBox, "question", lambda *a: BUTTONS.Save)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: pytest.fail("asked a name"))
    window.close_log()
    assert window.document is None
    window.open_work(target)
    assert len(window.graph.series) == 3


def test_closed_comparison_can_be_continued(windows, said, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    [comparison] = comparisons(window)
    comparison.shift_box.setValue(4.5)
    comparison.close()
    assert comparisons(window) == []
    target = tmp_path / "work.uvcds"
    save_as(window, monkeypatch, target)
    other = windows()
    other.open_work(target)
    assert comparisons(other) == [] and other.findChildren(ComparisonWindow) == []
    item_named(other, "Oil Temperature").setCheckState(0, Qt.CheckState.Checked)
    other.compare_open_action.trigger()
    [again] = comparisons(other)
    assert again.shift_box.value() == 4.5
    assert {n for p in drawn(again) for n in p} >= {"Log 2: Vehicle Speed", "Log 2: Oil Temperature"}
    assert len(other._comparisons) == 1 and said == []


def test_folder_can_be_moved_with_its_logs(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    save_as(window, monkeypatch, logs[0].parent / "work.uvcds")
    moved = tmp_path / "moved ä"
    shutil.move(logs[0].parent, moved)
    other = windows()
    other.open_work(moved / "work.uvcds")
    assert [o.document.path.resolve().parent for o in other._logs] == [moved.resolve()] * 2


class Answer:
    """Clicks the named buttons of the question about a missing log, one at a time."""

    def __init__(self, monkeypatch, *names):
        self.names, self.texts, self.clicked = list(names), [], None
        monkeypatch.setattr(QMessageBox, "exec", lambda box: self.execute(box))
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda _box: self.clicked)

    def execute(self, box):
        self.texts.append(box.text())
        wanted = self.names.pop(0) if self.names else "OK"
        self.clicked = next((b for b in box.buttons() if b.text().replace("&", "") == wanted), None)


@pytest.fixture
def work_without_logs(windows, monkeypatch, logs, tmp_path):
    """The logs are now in another folder than the work file says."""
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    note(window, monkeypatch, 3, "keep me")
    target = tmp_path / "work" / "work.uvcds"
    target.parent.mkdir()
    save_as(window, monkeypatch, target)
    shutil.move(logs[0].parent, tmp_path / "elsewhere")
    return target, tmp_path / "elsewhere"


def test_moved_logs_are_asked_for_once(windows, monkeypatch, work_without_logs):
    target, folder = work_without_logs
    window = windows()
    answer = Answer(monkeypatch, "Find the log...", "Find the log...")
    # The first choice is a wrong file, and the second log is found beside the first.
    chosen = iter([folder / LOGS[1], folder / LOGS[0]])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(next(chosen)), ""))
    window.open_work(target)
    assert "is not where it was" in answer.texts[0]
    assert "is not the same as cluster_engine_start.CSV" in answer.texts[1]
    assert len(answer.texts) == 2 and window.log_box.count() == 2
    assert [e.comment for e in window.events.events] == ["keep me"]


def test_cancel_keeps_what_was_open(windows, monkeypatch, work_without_logs):
    target, _ = work_without_logs
    window = windows()
    open_logs(window, monkeypatch, [fixture_path("markers.csv")])
    Answer(monkeypatch, "Cancel")
    window.open_work(target)
    assert window.document.filename == "markers.csv"


def test_incomplete_work_does_not_replace_the_file(windows, monkeypatch, work_without_logs):
    target, folder = work_without_logs
    before = target.read_bytes()
    shutil.copy(folder / LOGS[1], target.parent)
    window = windows()
    answer = Answer(monkeypatch, "Leave it out")
    window.open_work(target)
    assert window.document.filename == LOGS[1] and window.log_box.count() == 1
    assert "cluster_driving.CSV was left out" in answer.texts[1]
    assert "The comparison of" in answer.texts[1]
    offered = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: offered.append(a[2]) or ("", ""))
    assert not window.save_work()
    assert Path(offered[0]).name == "work_2.uvcds"
    assert target.read_bytes() == before


def test_nothing_opens_when_every_log_is_left_out(windows, monkeypatch, work_without_logs):
    window = windows()
    answer = Answer(monkeypatch, "Leave it out", "Leave it out")
    window.open_work(work_without_logs[0])
    assert window.document is None and "none of its logs" in answer.texts[2]


def test_changed_log_is_not_used(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    save_as(window, monkeypatch, tmp_path / "work.uvcds")
    logs[0].write_bytes(logs[0].read_bytes().replace(b"0", b"1"))
    other = windows()
    answer = Answer(monkeypatch, "Cancel")
    other.open_work(tmp_path / "work.uvcds")
    assert "has changed since" in answer.texts[0] and other.document is None


def test_unreadable_work_is_explained(windows, said, monkeypatch, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, [fixture_path("markers.csv")])
    wrong = tmp_path / "wrong.uvcds"
    wrong.write_text("Time;RPM\n0,1;800\n", encoding="utf-8")
    window.open_work(wrong)
    window.open_work(tmp_path / "missing.uvcds")
    assert "is not a work file" in said[0] and "cannot be opened" in said[1]
    assert window.document.filename == "markers.csv"


def test_name_without_the_ending(windows, said, monkeypatch, logs):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    before = logs[0].read_bytes()
    assert save_as(window, monkeypatch, logs[0])  # the log itself was chosen as the target
    assert logs[0].read_bytes() == before
    assert window._work_path.name == "cluster_driving.CSV.uvcds"
    assert not save_as(window, monkeypatch, logs[0])
    assert "already exists" in said[0]


def test_failed_save_is_not_taken_for_saved(windows, said, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    note(window, monkeypatch, 3, "important")
    assert not save_as(window, monkeypatch, tmp_path / "no folder" / "work.uvcds")
    assert "was not saved" in said[0] and window.events.unsaved and window._work_path is None


def test_new_settings_do_not_replace_the_notes_in_the_file(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    note(window, monkeypatch, 3, "important")
    save_as(window, monkeypatch, tmp_path / "work.uvcds")

    def change(preview):
        choose(preview.encoding, "cp1250")
        return True

    monkeypatch.setattr(ImportPreview, "exec", change)
    window.settings_action.trigger()
    assert window.events.events == [] and window._work_path is None


def test_new_logs_do_not_go_into_the_old_work(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    [comparison] = comparisons(window)
    save_as(window, monkeypatch, tmp_path / "work.uvcds")
    open_logs(window, monkeypatch, logs[2:])
    assert window._work_path is None and window._comparisons == []
    assert not comparison.save_action.isEnabled()
    comparison.starts_button.click()
    assert len(comparison.view.series) == 2


def test_saving_needs_an_open_log(windows):
    window = windows()
    assert not window.save_action.isEnabled() and not window.save_as_action.isEnabled()
    assert window.open_work_action.isEnabled() and not window.save_work()
