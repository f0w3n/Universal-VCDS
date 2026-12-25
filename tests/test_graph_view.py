"""Graphs, cursor, range and export through the window. Runs without a visible display."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.core.import_service import import_file
from app.ui.measurements import number
from conftest import FIXTURES, fixture_path
from test_ui import leaves, qt, table, window  # noqa: F401  (fixtures)


def show(window, name, tick=()):
    """Open a fixture with exactly the named channels ticked (all when `tick` is None)."""
    window.show_document(import_file(fixture_path(name)))
    for item in leaves(window.explorer):
        choice = item.data(0, Qt.ItemDataRole.UserRole)
        if hasattr(choice, "channel"):
            on = tick is None or item.text(0) in tick
            item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
    return window.graph


def item_named(window, name):
    return next(i for i in leaves(window.explorer) if i.text(0) == name)


def shown_names(graph):
    return [[s.name for s, _ in p.members] for p in graph.panels]


def test_first_channel_is_drawn_when_a_log_opens(window):
    window.show_document(import_file(fixture_path("cluster_driving.CSV")))
    assert shown_names(window.graph) == [["Vehicle Speed"]]
    assert [r[0] for r in table(window.statistics)] == ["Vehicle Speed"]


def test_same_unit_shares_a_panel_and_other_units_do_not(window):
    names = ["Vehicle Speed", "Oil Temperature", "Coolant Temperature", "Oil Pressure Switch 2"]
    graph = show(window, "cluster_driving.CSV", names)
    assert shown_names(graph) == [
        ["Vehicle Speed"],
        ["Oil Pressure Switch 2"],
        ["Oil Temperature", "Coolant Temperature"],
    ]


def test_colour_stays_with_a_channel(window):
    temperatures = ["Ambient Temperature", "Oil Temperature", "Coolant Temperature"]
    graph = show(window, "cluster_driving.CSV", temperatures)
    before = {s.name: c for s, c in graph.panels[0].members}
    assert len(set(before.values())) == 3
    item_named(window, "Ambient Temperature").setCheckState(0, Qt.CheckState.Unchecked)
    after = {s.name: c for s, c in graph.panels[0].members}
    assert after == {k: v for k, v in before.items() if k != "Ambient Temperature"}


def test_ticking_a_channel_of_another_segment_switches_the_axis(window):
    graph = show(window, "resumed_same_layout.csv")
    first, second = leaves(window.explorer)
    first.setCheckState(0, Qt.CheckState.Checked)
    assert graph.axis_box.currentText() == "Segment S1: Time [s]"
    second.setCheckState(0, Qt.CheckState.Checked)
    assert graph.axis_box.currentText() == "Segment S2: Time [s]"
    assert len(graph.series) == 1
    assert "another X axis" in graph.notice.text()


def test_sample_axis(window):
    graph = show(window, "markers.csv", None)
    graph.select((0.0, 0.5))
    graph.axis_box.setCurrentIndex(1)
    graph.axis_box.activated.emit(1)
    assert graph.selection is None
    assert graph.panels[-1].plot.getAxis("bottom").labelText == "Sample"
    assert "not measured at the same moment" in graph.notice.text()


def test_cursor_shows_the_source_value_and_its_own_time(window):
    graph = show(window, "markers.csv", None)
    graph.set_cursor(0.62)
    titles = [p.title.text() for p in graph.panels]
    assert "<b>1500 /min</b> at 0.60 s" in titles[0]
    assert "<b>45.5 %</b> at 0.70 s" in titles[1]
    graph.set_cursor(500)
    assert "no sample here" in graph.panels[0].title.text()


def test_arrow_keys_step_through_the_samples(window):
    graph = show(window, "markers.csv", ["Engine Speed"])
    seen = []
    for key in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Left):
        QTest.keyClick(graph, key)
        seen.append(graph.cursor_x)
    assert seen == [0.0, 0.3, 0.6, 0.3]


def test_labels_from_a_file_are_not_interpreted(window):
    graph = show(window, "markers.csv", None)
    series = graph.panels[0].members[0][0]
    series.channel.display_label = "<img src=x>"
    graph._rebuild()
    assert "&lt;img" in graph.panels[0].title.text()
    assert "<img" not in graph.panels[0].title.text()


def test_marker_text_with_braces(window):
    document = import_file(fixture_path("markers.csv"))
    object.__setattr__(document.segments[0].markers[0], "value", "{0} {x")
    window.show_document(document)
    lines = [i for i in window.graph.panels[0].plot.items() if hasattr(i, "label")]
    assert "{0} {x" in [i.label.toPlainText() for i in lines if hasattr(i.label, "toPlainText")]


def test_range_limits_the_statistics(window):
    graph = show(window, "markers.csv", ["Engine Speed"])
    assert table(window.statistics)[0][2:6] == ["850", "0.00 s", "2500", "0.90 s"]
    graph.select((0.6, 0.3))  # given backwards
    assert table(window.statistics)[0][2:6] == ["900", "0.30 s", "1500", "0.60 s"]
    assert window.tabs.tabText(0) == "Statistics (0.3 to 0.6)"
    assert graph.panels[0].region.getRegion() == (0.3, 0.6)
    graph.end_box.setValue(0.9)
    assert graph.selection == (0.3, 0.9)
    graph.range_button.click()
    assert graph.selection is None and not graph.panels[0].region.isVisible()
    assert window.tabs.tabText(0) == "Statistics (whole log)"


def test_dragging_a_range_edge_moves_it_in_every_panel(window):
    graph = show(window, "markers.csv", None)
    graph.range_button.click()
    graph.panels[1].region.setRegion((0.2, 0.7))
    assert graph.selection == (0.2, 0.7)
    assert graph.panels[0].region.getRegion() == (0.2, 0.7)
    assert (graph.start_box.value(), graph.end_box.value()) == (0.2, 0.7)
    graph.zoom_to_selection()
    for panel in graph.panels:
        assert panel.box.viewRange()[0] == pytest.approx([0.2, 0.7])


def test_states_table(window):
    show(window, "states.csv", ["Brake Switch"])
    assert table(window.states) == [
        ["Brake Switch", "OFF", "4", "0.90 s", "2"],
        ["Brake Switch", "ON", "2", "0.60 s", "1"],
    ]
    assert table(window.statistics) == []


def test_mouse_moves_the_cursor_and_the_wheel_zooms_every_panel(window, qt):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed", "Oil Temperature"])
    window.show()
    qt.processEvents()
    view = graph.panels[0].plot.viewport()
    middle = view.rect().center()
    place = QPointF(middle)
    everywhere = QPointF(view.mapToGlobal(middle))
    none = Qt.MouseButton.NoButton
    move = QMouseEvent(
        QEvent.Type.MouseMove, place, everywhere, none, none, Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(view, move)
    low, high = graph.panels[0].box.viewRange()[0]
    assert low < graph.cursor_x < high
    assert "at " in graph.panels[1].title.text()

    turn = QWheelEvent(
        place, everywhere, QPoint(), QPoint(0, 240), none, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False,
    )
    QApplication.sendEvent(view, turn)
    zoomed = [p.box.viewRange()[0] for p in graph.panels]
    assert zoomed[0][1] - zoomed[0][0] < high - low
    assert zoomed[0] == pytest.approx(zoomed[1])
    graph.show_all()
    assert graph.panels[1].box.viewRange()[0] == pytest.approx([low, high])


def test_dragging_the_mouse_pans(window, qt):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    window.show()
    graph.select((450.0, 460.0))
    graph.zoom_to_selection()
    graph.select(None)
    qt.processEvents()
    view = graph.panels[0].plot.viewport()
    start = view.rect().center()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    for step in range(1, 9):
        place = start - QPoint(10 * step, 0)
        event = QMouseEvent(
            QEvent.Type.MouseMove, QPointF(place), QPointF(view.mapToGlobal(place)),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(view, event)
        QTest.qWait(15)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=place)
    low, high = graph.panels[0].box.viewRange()[0]
    assert low > 450.1 and high - low == pytest.approx(10)


def test_zoom_is_kept_when_another_channel_is_ticked(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    graph._set_view(450, 455)
    item_named(window, "Oil Temperature").setCheckState(0, Qt.CheckState.Checked)
    assert [p.box.viewRange()[0] for p in graph.panels] == [[450, 455], [450, 455]]


def test_ticking_a_channel_with_later_samples_shows_them_all(window):
    """Regression: the view stayed at the limits of the first channel."""
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    item_named(window, "Oil Temperature").setCheckState(0, Qt.CheckState.Checked)
    low, high = graph.panels[0].box.viewRange()[0]
    for series in graph.series:
        assert low < series.x.min() and series.x.max() < high


def test_export_from_the_window(window, monkeypatch, tmp_path):
    graph = show(window, "markers.csv", ["Engine Speed"])
    graph.select((0.3, 0.6))
    target = tmp_path / "out.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    window.export()
    assert len(target.read_text(encoding="utf-8-sig").splitlines()) == 3
    assert "Saved 2 rows" in window.statusBar().currentMessage()


def test_export_onto_the_log_is_refused(window, monkeypatch):
    show(window, "markers.csv", ["Engine Speed"])
    source = fixture_path("markers.csv")
    before, shown = source.read_bytes(), []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(source), ""))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: shown.append(a[2]))
    window.export()
    assert "never overwritten" in shown[0]
    assert source.read_bytes() == before


def test_export_needs_a_ticked_channel(window):
    assert not window.export_action.isEnabled()
    graph = show(window, "markers.csv", ["Engine Speed"])
    assert window.export_action.isEnabled()
    item_named(window, "Engine Speed").setCheckState(0, Qt.CheckState.Unchecked)
    assert not window.export_action.isEnabled() and graph.panels == []
    window.close_log()
    assert graph.timeline is None


@pytest.mark.parametrize(
    "path",
    sorted(p for p in FIXTURES.rglob("*") if p.suffix.lower() == ".csv"),
    ids=lambda p: p.name,
)
def test_every_fixture_can_be_drawn_on_every_axis(window, qt, path):
    document = import_file(path)
    if not document.channels:
        return
    window.show()
    show(window, path.name, None)
    graph = window.graph
    for index in range(graph.axis_box.count()):
        graph.axis_box.setCurrentIndex(index)
        graph.axis_box.activated.emit(index)
        graph.set_cursor(1.0)
        graph.range_button.click()
        qt.processEvents()
        drawn = sum(len(p.members) for p in graph.panels)
        assert drawn == sum(1 for s in graph.series if s.drawing)
    assert not window.grab().isNull()


@pytest.mark.parametrize(
    "value, text",
    [(None, "-"), (0.0, "0"), (3000.0, "3000"), (69.7512, "69.75"), (0.01234, "0.0123"), (-2.5, "-2.50")],
)
def test_number_format(value, text):
    assert number(value) == text
