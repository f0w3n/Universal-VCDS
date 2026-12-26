"""Opening several files at once."""

import os
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app.core.models import DecimalConvention
from app.ui.comparison_window import ComparisonWindow
from app.ui.import_preview import ImportOptions, ImportPreview
from app.ui.import_several import ImportSeveral
from conftest import fixture_path
from test_comparison_window import drawn
from test_ui import choose, qt, window  # noqa: F401  (fixtures)

LOGS = ["cluster_driving.CSV", "cluster_engine_start.CSV", "cluster_time_gap.CSV"]


def paths(*names):
    return [fixture_path(n) for n in names]


def column(dialog, number):
    items = [dialog.list.topLevelItem(i) for i in range(dialog.list.topLevelItemCount())]
    return [i.text(number) for i in items]


def tick(dialog, row, on):
    state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
    dialog.list.topLevelItem(row).setCheckState(0, state)


def open_all(window, monkeypatch, names, act=lambda dialog: True):
    monkeypatch.setattr(ImportSeveral, "exec", act)
    monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                        lambda *a: ([str(p) for p in paths(*names)], ""))
    window.open_action.trigger()


def test_every_file_is_checked_first(qt, tmp_path):
    dialog = ImportSeveral(
        [*paths(LOGS[0], "ambiguous_decimal.csv", "blockmap-000-000-000-A.CSV"), tmp_path / "no.csv"], 8
    )
    status = column(dialog, 6)
    assert status[0].startswith("Ready") and status[1] == "Needs a setting. Choose Preview"
    assert status[2] == "No measurements" and status[3].startswith("Cannot be read")
    assert column(dialog, 1) == ["Log 1", "", "", ""]
    assert dialog.verdict.text() == "1 of 4 files will be opened."
    assert [d.filename for d, _ in dialog.accepted_logs] == [LOGS[0]]
    # A file that is not ready cannot be ticked.
    assert not dialog.list.topLevelItem(1).flags() & Qt.ItemFlag.ItemIsUserCheckable
    tick(dialog, 0, False)
    assert not dialog.open_button.isEnabled()


def test_setting_of_one_file_is_chosen_in_its_preview(qt, monkeypatch):
    dialog = ImportSeveral(paths(LOGS[0], "ambiguous_decimal.csv"), 8)

    def choose(preview):
        assert preview.path.name == "ambiguous_decimal.csv"
        preview._change(ImportOptions(decimal=DecimalConvention.COMMA))
        return preview.accept_button.isEnabled()

    monkeypatch.setattr(ImportPreview, "exec", choose)
    dialog.list.setCurrentItem(dialog.list.topLevelItem(1))
    dialog.preview_button.click()
    assert column(dialog, 1) == ["Log 1", "Log 2"]
    options = [o for _, o in dialog.accepted_logs]
    assert options == [ImportOptions(), ImportOptions(decimal=DecimalConvention.COMMA)]


def test_order_and_limit(qt):
    dialog = ImportSeveral(paths(*LOGS), 2, first_number=2)
    assert not dialog.open_button.isEnabled() and "Untick 1" in dialog.verdict.text()
    tick(dialog, 0, False)
    assert column(dialog, 1) == ["", "Log 2", "Log 3"] and dialog.open_button.isEnabled()
    dialog.list.setCurrentItem(dialog.list.topLevelItem(2))
    dialog.up_button.click()
    assert [d.filename for d, _ in dialog.accepted_logs] == [LOGS[2], LOGS[1]]


def test_several_logs_open_into_one_graph(window, monkeypatch):
    open_all(window, monkeypatch, LOGS)
    assert window.document.filename == LOGS[0]
    [comparison] = window.findChildren(ComparisonWindow)
    assert drawn(comparison) == [[f"Log {n}: Vehicle Speed" for n in (1, 2, 3)]]
    assert not window.log_box.isHidden() and window.log_box.count() == 3


def test_shown_log_can_be_switched(window, monkeypatch):
    open_all(window, monkeypatch, LOGS)
    window.log_box.setCurrentIndex(2)
    window.log_box.activated.emit(2)
    assert window.document.filename == LOGS[2] and window.log_box.currentIndex() == 2
    assert window.log_box.count() == 3
    # The shown log becomes log 1.
    window.compare_open_action.trigger()
    comparison = window.findChildren(ComparisonWindow)[-1]
    assert [r.document.filename for r in comparison.recordings] == [LOGS[2], LOGS[0], LOGS[1]]


def test_switching_keeps_the_notes_of_every_log(window, monkeypatch):
    asked = []
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or buttons.Cancel)
    open_all(window, monkeypatch, LOGS)
    window.graph.set_cursor(window.graph.series[0].x[3])
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a: ("look here", True))
    window.add_note()
    window.log_box.activated.emit(1)
    assert window.document.filename == LOGS[1] and window.events.events == []
    # The note of a log that is not shown must not be lost silently either.
    window.close_log()
    assert asked == ["Your notes and comments have not been saved. Save your work first?"]
    assert window.document is not None
    window.log_box.activated.emit(0)
    assert [e.comment for e in window.events.events] == ["look here"]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: buttons.Discard)
    window.close_log()
    assert window.document is None


def test_cancel_keeps_the_open_log(window, monkeypatch):
    open_all(window, monkeypatch, LOGS)
    first = window.document
    open_all(window, monkeypatch, LOGS[1:], act=lambda dialog: False)
    assert window.document is first and window.log_box.count() == 3


def test_settings_change_only_the_shown_log(window, monkeypatch):
    open_all(window, monkeypatch, LOGS)
    window.log_box.setCurrentIndex(1)
    window.log_box.activated.emit(1)
    old = window.document
    monkeypatch.setattr(ImportPreview, "exec", lambda self: True)
    window.settings_action.trigger()
    assert window.document is old  # nothing was changed

    def change(preview):
        choose(preview.encoding, "cp1250")
        return True

    monkeypatch.setattr(ImportPreview, "exec", change)
    window.settings_action.trigger()
    assert window.document is not old and window.document.filename == LOGS[1]
    assert [o.document.filename for o in window._logs] == LOGS
    assert [o.options.encoding for o in window._logs] == [None, "cp1250", None]


def test_open_log_is_compared_with_several(window, monkeypatch):
    open_all(window, monkeypatch, LOGS[:2])
    monkeypatch.setattr(QFileDialog, "getOpenFileNames",
                        lambda *a: ([str(p) for p in paths(*LOGS[1:])], ""))
    window.compare_action.trigger()
    comparison = window.findChildren(ComparisonWindow)[-1]
    assert [r.document.filename for r in comparison.recordings] == LOGS


def test_closing_forgets_every_log(window, monkeypatch):
    open_all(window, monkeypatch, LOGS)
    window.close_log()
    assert window._logs == [] and not window.compare_open_action.isEnabled()


def test_files_are_never_changed(window, monkeypatch, tmp_path):
    copies = [shutil.copy(p, tmp_path) for p in paths(*LOGS)]
    before = [open(c, "rb").read() for c in copies]
    monkeypatch.setattr(ImportSeveral, "exec", lambda dialog: True)
    window.open_paths([fixture_path(LOGS[0]).__class__(c) for c in copies])
    assert [open(c, "rb").read() for c in copies] == before
