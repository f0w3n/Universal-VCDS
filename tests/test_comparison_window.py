"""The comparison window. Runs without a visible display."""

import dataclasses
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.analysis.calculations import Alignment
from app.core.import_service import import_file
from app.ui.comparison_window import ComparisonWindow
from app.ui.import_preview import ImportPreview
from conftest import FIXTURES, fixture_path
from test_ui import choose, qt, table, window  # noqa: F401  (fixtures)


@pytest.fixture
def compare(qt):
    opened = []

    def make(first, second, ticked=(), part_number="same"):
        documents = [import_file(fixture_path(n)) for n in (first, second)]
        if part_number != "same":
            for segment in documents[1].segments:
                segment.context = dataclasses.replace(segment.context, part_number=part_number)
        ids = {c.id for c in documents[0].channels if c.display_label in ticked}
        opened.append(ComparisonWindow(*documents, frozenset(ids)))
        return opened[-1]

    yield make
    for item in opened:
        item.close()


def row(window, name):
    return next(r for r in window.pairs._rows if r[0].text(0) == name)


def pick(window, name, index):
    box = row(window, name)[2]
    box.setCurrentIndex(index)
    box.activated.emit(index)


def drawn(window):
    return [[s.name for s, _ in p.members] for p in window.view.panels]


def test_ticked_channels_are_compared_at_once(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV",
                     ["Oil Temperature", "Coolant Temperature"])
    # Each pair has its own panel although the units are the same.
    assert drawn(window) == [
        ["Log 1: Oil Temperature", "Log 2: Oil Temperature"],
        ["Log 1: Coolant Temperature", "Log 2: Coolant Temperature"],
    ]
    names = [r[0] for r in table(window.statistics)]
    assert names == [n for panel in drawn(window) for n in panel]
    assert "Same control unit: 1J0 920 826 C" in window.facts.text()


def test_first_certain_channel_is_shown_when_nothing_was_ticked(compare):
    assert drawn(compare("cluster_driving.CSV", "cluster_engine_start.CSV")) == [
        ["Log 1: Vehicle Speed", "Log 2: Vehicle Speed"]
    ]


@pytest.mark.parametrize("part_number, words", [("999", "Different control units"),
                                               (None, "not known for both")])
def test_uncertain_channels_wait_for_the_user(compare, part_number, words):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", ["Vehicle Speed"],
                     part_number)
    assert words in window.facts.text()
    assert drawn(window) == [] and window.view.hint in [
        w.text() for w in window.view.scroll.widget().children() if hasattr(w, "text")
    ]
    item, _, box, _ = row(window, "Vehicle Speed")
    assert box.currentText() == "Choose..." and item.text(3).startswith("Please choose.")
    assert not item.flags() & Qt.ItemFlag.ItemIsUserCheckable
    pick(window, "Vehicle Speed", 1)
    assert drawn(window) == [["Log 1: Vehicle Speed", "Log 2: Vehicle Speed"]]
    assert item.text(3).startswith("Chosen by you.")
    pick(window, "Vehicle Speed", 0)
    assert drawn(window) == []


def test_moving_log_2(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", ["Vehicle Speed"])
    assert "do not overlap" in window.view.notice.text()
    window.starts_button.click()
    one, two = window.view.series
    assert one.x[0] == pytest.approx(two.x[0], abs=0.006)
    assert window.shift_box.value() == pytest.approx(one.time[0] - two.time[0], abs=0.006)
    assert "do not overlap" not in window.view.notice.text()
    label = window.view.panels[-1].plot.getAxis("bottom").labelText
    assert label.startswith("Time [s] of log 1, log 2 moved by")
    window.shift_box.setValue(-3)
    assert window.view.series[1].x[0] == pytest.approx(two.time[0] - 3)


def test_difference_names_its_method(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", ["Vehicle Speed"])
    window.difference_box.setChecked(True)
    assert "No difference: The logs do not overlap" in window.view.notice.text()
    window.starts_button.click()
    assert drawn(window)[1] == ["Log 2 - log 1: Vehicle Speed (calculated)"]
    assert "nearest sample" in window.view.notice.text()
    choose(window.alignment_box, Alignment.LINEAR)
    assert "interpolated linearly" in window.view.notice.text()
    assert len(table(window.statistics)) == 3


def test_separate_graphs_have_the_same_scale(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", ["Engine Speed"])
    window.separate_box.setChecked(True)
    assert [len(p) for p in drawn(window)] == [1, 1, 1, 1]  # the name is in two groups
    first, second = (p.box.viewRange()[1] for p in window.view.panels[:2])
    assert first == second


def test_states_are_never_drawn_on_the_same_scale(compare):
    name = "Oil Pressure Switch 2"
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", [name])
    assert drawn(window) == [[f"Log 1: {name}"], [f"Log 2: {name}"]]
    assert {r[0] for r in table(window.states)} == {f"Log 1: {name}", f"Log 2: {name}"}


def test_log_1_keeps_its_colour_in_every_panel(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV",
                     ["Oil Temperature", "Vehicle Speed"])
    colours = [[c for _, c in p.members] for p in window.view.panels]
    assert colours[0] == colours[1] and len(set(colours[0])) == 2


def test_range_limits_the_statistics(compare):
    window = compare("markers.csv", "markers.csv", ["Engine Speed"])
    assert "Both are the same recording." in window.facts.text()
    window.shift_box.setValue(0.3)
    window.view.select((0.6, 0.9))
    assert window.tabs.tabText(0) == "Statistics (0.6 to 0.9)"
    assert [r[13] for r in table(window.statistics)] == ["2", "2"]


def test_two_segments_of_one_file(compare):
    window = compare("resumed_same_layout.csv", "resumed_same_layout.csv")
    assert window.first_box.count() == 2
    first, second = window.recordings
    assert (first.segment.id, second.segment.id) == ("S1", "S2")
    window.shift_box.setValue(5)
    window.second_box.setCurrentIndex(0)
    window.second_box.activated.emit(0)
    assert window.shift_box.value() == 0
    assert "same recording" in window.facts.text()


def test_opened_from_the_main_window(window, monkeypatch):
    window.show_document(import_file(fixture_path("cluster_driving.CSV")))
    monkeypatch.setattr(ImportPreview, "exec", lambda self: True)
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda *a: (str(fixture_path("cluster_engine_start.CSV")), ""))
    window.compare_action.trigger()
    [comparison] = window.findChildren(ComparisonWindow)
    assert drawn(comparison) == [["Log 1: Vehicle Speed", "Log 2: Vehicle Speed"]]
    # The open log stays as it was.
    assert window.document.filename == "cluster_driving.CSV"
    window.close_log()
    comparison.starts_button.click()
    assert len(comparison.view.series) == 2


def test_file_without_measurements_is_explained(window, monkeypatch):
    window.show_document(import_file(fixture_path("cluster_driving.CSV")))
    said = []
    monkeypatch.setattr(ImportPreview, "exec", lambda self: True)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: said.append(a[2]))
    empty = next(p for p in sorted(FIXTURES.rglob("*.*"))
                 if p.suffix.lower() == ".csv" and not import_file(p).channels)
    window.compare_with(empty)
    assert said == [f"{empty.name} has no measurements to compare."]
    assert window.findChildren(ComparisonWindow) == []


@pytest.mark.parametrize("path", sorted(p.name for p in FIXTURES.rglob("*") if p.suffix.lower() == ".csv"))
def test_every_fixture_can_be_compared_with_itself(compare, path):
    document = import_file(fixture_path(path))
    if any(s.data_rows and s.channels for s in document.segments):
        window = compare(path, path)
        # Draw once with everything chosen, not again after each channel.
        window.pairs.changed.disconnect()
        names = [r[0].text(0) for r in window.pairs._rows if r[3]]
        for name in names:
            pick(window, name, 1)
        assert len(window.pairs.pairs()) == len(names)
        window.difference_box.setChecked(True)
        assert len({s.channel.id for s in window.view.series}) >= len(names)
        window.separate_box.setChecked(True)
