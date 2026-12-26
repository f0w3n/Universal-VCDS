"""Calculated channels, events and comments through the window."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app.analysis.calculations import Alignment, Operation
from app.analysis.events import EventKind
from app.core.import_service import import_file
from app.ui.calculation_dialog import CalculationDialog, positive_number
from app.ui.events_panel import FindEventsDialog
from conftest import fixture_path
from test_graph_view import item_named, show, shown_names
from test_ui import choose, qt, table, window  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def no_forgotten_question(monkeypatch):
    """Closing a window with comments asks a question, which would wait forever."""
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Discard)


def write(monkeypatch, text):
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a: (text, True))


def calculate(window, monkeypatch, operation, a=None, b=None):
    """Go through the dialog as a user would and return what it said."""
    said = []

    def fill(dialog):
        choose(dialog.operation, operation)
        for box, name in ((dialog.first, a), (dialog.second, b)):
            if name:
                box.setCurrentIndex(box.findText(name, Qt.MatchFlag.MatchStartsWith))
        said.append(dialog.result.text())
        return dialog.channel is not None

    monkeypatch.setattr(CalculationDialog, "exec", fill)
    window.calculate()
    return said[0]


def find(window, monkeypatch, kind, threshold):
    def fill(dialog):
        choose(dialog.kind, kind)
        dialog.threshold.setValue(threshold)
        return bool(dialog.found)

    monkeypatch.setattr(FindEventsDialog, "exec", fill)
    window.find_events()


def events(window):
    return [r[0] for r in table(window.events.table)]


def test_calculated_channel_is_listed_apart_and_drawn(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Oil Temperature"])
    said = calculate(
        window, monkeypatch, Operation.DIFFERENCE, "Oil Temperature", "Coolant Temperature"
    )
    name = "Oil Temperature - Coolant Temperature"
    assert said.startswith(f"{name} [°C]") and "same sample" in said
    item = item_named(window, name)
    assert item.parent().text(0) == "Calculated"
    assert shown_names(window.graph) == [["Oil Temperature", f"{name} (calculated)"]]
    assert table(window.statistics)[1][0] == f"{name} (calculated)"
    facts = window.panel.facts
    shown = [facts.itemAt(r, facts.ItemRole.FieldRole).widget().text() for r in range(3)]
    assert shown[:2] == ["Difference: A - B", "Oil Temperature and Coolant Temperature"]
    assert len(window.document.channels) == 12


def test_calculated_channel_can_be_used_again_and_removed(window, monkeypatch):
    show(window, "cluster_driving.CSV", [])
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    said = calculate(window, monkeypatch, Operation.AVERAGE, "Rate of Vehicle Speed")
    assert said.startswith("Average of Rate of Vehicle Speed (calculated), 10 s [km/h per s]")
    assert len(window.graph.series) == 2
    for left in (1, 0):
        assert window.remove_action.isEnabled()
        window.remove_calculated()
        if left:
            window.explorer.setCurrentItem(item_named(window, "Rate of Vehicle Speed"))
        assert len(window.graph.series) == left
    assert not window.remove_action.isEnabled()
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    assert len(window.graph.series) == 1


def test_dialog_explains_why_a_calculation_is_refused(window, monkeypatch):
    show(window, "cluster_driving.CSV", [])
    said = calculate(window, monkeypatch, Operation.DIFFERENCE, "Vehicle Speed", "Oil Temperature")
    assert said == "Not possible: The units differ: km/h and °C. Units are never converted."
    assert window.graph.series == []


def test_dialog_shows_only_the_settings_that_matter(window):
    show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    dialog = CalculationDialog(window.explorer.channels(), window.explorer.channels()[4], "c")
    assert dialog.first.currentText().startswith("Odometer (Group B)")
    assert "Oil Pressure Switch 2" not in [
        dialog.first.itemText(i) for i in range(dialog.first.count())
    ]
    # The channel with the same unit is offered first. It has another clock.
    assert dialog.second.currentText().startswith("Odometer (Group C)")
    assert dialog.form.isRowVisible(dialog.alignment)
    assert not dialog.form.isRowVisible(dialog.window_box)
    before = dialog.result.text()
    choose(dialog.alignment, Alignment.LINEAR)
    assert "nearest" in before and "interpolated" in dialog.result.text()
    choose(dialog.operation, Operation.AVERAGE)
    assert not dialog.form.isRowVisible(dialog.second)
    assert dialog.form.isRowVisible(dialog.window_box)
    assert dialog.window_box.text() == "10 s"


@pytest.mark.parametrize("typed, value", [("0.5", 0.5), ("0,5", 0.5), ("1200", 1200)])
def test_both_decimal_separators_can_be_typed(qt, typed, value):
    box = positive_number("test")
    box.selectAll()
    QTest.keyClicks(box, typed)
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert box.value() == value


def test_range_ends_accept_a_decimal_comma(window):
    graph = show(window, "markers.csv", ["Engine Speed"])
    graph.select((0.0, 1.0))
    graph.start_box.selectAll()
    QTest.keyClicks(graph.start_box, "0,25")
    QTest.keyClick(graph.start_box, Qt.Key.Key_Return)
    assert graph.selection == (0.25, 1.0)


def test_found_events_are_listed_drawn_and_not_repeated(window, monkeypatch):
    graph = show(window, "markers.csv", ["Engine Speed"])
    find(window, monkeypatch, EventKind.PEAK, 500)
    assert events(window) == ["Marker", "Marker", "Peak"]
    assert table(window.events.table)[2][1:5] == ["Engine Speed", "0.90 s", "11", "2500 /min"]
    find(window, monkeypatch, EventKind.PEAK, 400)
    assert events(window).count("Peak") == 1
    symbols = [i for i in graph.panels[0].plot.items() if getattr(i, "opts", {}).get("size") == 11]
    assert len(symbols) == 1


def test_events_follow_the_ticked_channels_and_the_range(window, monkeypatch):
    graph = show(window, "markers.csv", ["Engine Speed"])
    find(window, monkeypatch, EventKind.PEAK, 500)
    title = lambda: window.tabs.tabText(window.tabs.indexOf(window.events))
    assert title() == "Events (3)"
    graph.select((0.0, 0.5))
    assert events(window) == ["Marker"] and title() == "Events (1 of 3)"
    graph.select(None)
    item_named(window, "Engine Speed").setCheckState(0, Qt.CheckState.Unchecked)
    assert events(window) == ["Marker", "Marker"]


def test_clicking_an_event_moves_the_cursor_there(window, monkeypatch):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    find(window, monkeypatch, EventKind.LOW, 1)
    graph._set_view(510, 512)
    index = window.events.table.model().index(0, 0)
    window.events.table.clicked.emit(index)
    event = window.events.shown[0]
    assert graph.cursor_x == event.time[0]
    low, high = graph.panels[0].box.viewRange()[0]
    assert low <= graph.cursor_x <= high


def test_note_is_attached_to_the_sample_at_the_cursor(window, monkeypatch):
    graph = show(window, "markers.csv", ["Engine Speed"])
    write(monkeypatch, "  noise {here}\nstarts  ")
    window.add_note()
    assert "Note" not in events(window)  # the cursor is not in the graph yet
    graph.set_cursor(0.58)
    window.add_note()
    row = table(window.events.table)[1]
    assert (row[0], row[2], row[6]) == ("Note", "0.60 s", "noise {here} starts")
    window.events.reset()


def test_double_click_asks_for_a_note(window, qt, monkeypatch):
    graph = show(window, "markers.csv", ["Engine Speed"])
    window.show()
    qt.processEvents()
    write(monkeypatch, "here")
    view = graph.panels[0].plot.viewport()
    place = graph.panels[0].box.mapViewToScene(graph.panels[0].box.viewRect().center())
    graph.set_cursor(0.6)
    # Windows sends the double click in place of the second press.
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    spot = QPointF(place)
    for kind, held in (
        (QEvent.Type.MouseButtonPress, left),
        (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
        (QEvent.Type.MouseButtonDblClick, left),
        (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
    ):
        event = QMouseEvent(kind, spot, QPointF(view.mapToGlobal(spot)), left, held, none)
        qt.sendEvent(view, event)
    qt.processEvents()
    assert events(window).count("Note") == 1


def test_comments_are_kept_with_events(window, monkeypatch):
    show(window, "markers.csv", ["Engine Speed"])
    window.events.table.selectRow(0)
    assert window.events.comment_button.isEnabled()
    assert not window.events.remove_button.isEnabled()  # a marker is part of the log
    write(monkeypatch, "pedal down")
    window.events.edit_comment()
    assert table(window.events.table)[0][6] == "pedal down"
    assert window.events.unsaved
    window.events.table.selectRow(0)
    write(monkeypatch, "")
    window.events.edit_comment()
    assert not window.events.unsaved


def test_unsaved_comments_are_not_lost_silently(window, monkeypatch, tmp_path):
    graph = show(window, "markers.csv", ["Engine Speed"])
    graph.set_cursor(0.6)
    write(monkeypatch, "important")
    window.add_note()
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *a: buttons.Cancel)
    window.close_log()
    assert window.document is not None
    assert not window.close()
    # Saving is offered, and cancelling the file dialog keeps the log open.
    monkeypatch.setattr(QMessageBox, "question", lambda *a: buttons.Save)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    window.close_log()
    assert window.document is not None
    target = tmp_path / "work.uvcds"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.close_log()
    assert window.document is None
    assert "important" in target.read_text(encoding="utf-8")


def test_comments_saved_as_csv_are_not_asked_about(window, monkeypatch, tmp_path):
    graph = show(window, "markers.csv", ["Engine Speed"])
    graph.set_cursor(0.6)
    write(monkeypatch, "important")
    window.add_note()
    target = tmp_path / "events.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.export_events()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: pytest.fail("asked"))
    window.close_log()
    assert "important" in target.read_text(encoding="utf-8-sig")


def test_exported_events(window, monkeypatch, tmp_path):
    show(window, "markers.csv", ["Engine Speed"])
    find(window, monkeypatch, EventKind.PEAK, 500)
    target = tmp_path / "events.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.export_events()
    lines = target.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0] == "Event,Segment,Source line,Channel,Time,Time unit,Value,Details,Comment"
    assert lines[3] == "Peak,S1,11,Engine Speed,0.9,s,2500 /min,,"


def test_removing_a_channel_removes_its_events(window, monkeypatch):
    show(window, "cluster_driving.CSV", [])
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    find(window, monkeypatch, EventKind.PEAK, 0.5)
    assert events(window)
    window.remove_calculated()
    assert window.events.events == []


def test_new_log_starts_without_old_events_and_calculations(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    calculate(window, monkeypatch, Operation.RATE, "Vehicle Speed")
    find(window, monkeypatch, EventKind.PEAK, 0.5)
    window.show_document(import_file(fixture_path("markers.csv")))
    assert events(window) == ["Marker", "Marker"]
    assert len(window.explorer.channels()) == 2
