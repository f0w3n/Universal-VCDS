"""Moving along a graph with the arrow keys, and colours chosen by the user."""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog

from app.core.import_service import import_file
from app.ui.plot_area import Theme, _contrast
from app.workfile import WorkFileError, read_work
from conftest import fixture_path
from test_comparison_window import compare  # noqa: F401  (fixture)
from test_graph_view import item_named, show
from test_saved_work import comparisons, logs, open_logs, said, save_as, windows  # noqa: F401
from test_ui import qt, window  # noqa: F401  (fixtures)

RED, BLUE = "#c00000", "#0000c0"
CONTROL = Qt.KeyboardModifier.ControlModifier


def press(graph, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(graph, key, modifier)
    return graph.cursor_x


def choose(monkeypatch, colour):
    """Answer the next colour dialogs. Returns their titles."""
    asked = []
    monkeypatch.setattr(
        QColorDialog, "getColor", lambda old, parent, title: asked.append(title) or QColor(colour)
    )
    return asked


def pick(area, text):
    area.colour_menu.aboutToShow.emit()
    next(a for a in area.colour_menu.actions() if a.text().startswith(text)).trigger()


def colours(area):
    return {s.name: c for p in area.panels for s, c in p.members}


# Arrow keys


def test_home_and_end_go_to_the_first_and_last_sample(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    x = graph.series[0].x
    assert press(graph, Qt.Key.Key_End) == x.max()
    assert press(graph, Qt.Key.Key_Right) == x.max()
    assert press(graph, Qt.Key.Key_Home) == x.min()


def test_control_moves_the_visible_part_and_the_cursor(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    first, last = graph._full_view()
    graph.show_view((first + 10, first + 30))
    graph.set_cursor(first + 15)
    assert press(graph, Qt.Key.Key_Right, CONTROL) == pytest.approx(first + 17)
    assert graph.view == pytest.approx((first + 12, first + 32))
    for _ in range(60):
        press(graph, Qt.Key.Key_Right, CONTROL)
    assert graph.view == pytest.approx((last - 20, last))
    assert graph.cursor_x == graph.series[0].x.max()
    for _ in range(60):
        press(graph, Qt.Key.Key_Left, CONTROL)
    assert graph.view == pytest.approx((first, first + 20))
    assert graph.cursor_x == graph.series[0].x.min()


def test_control_moves_only_the_cursor_when_everything_is_visible(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    graph.set_cursor(480)
    assert press(graph, Qt.Key.Key_Left, CONTROL) < 480
    assert graph.view is None


def test_arrow_keys_work_without_clicking_the_graph(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed", "Oil Temperature"])
    assert window.focusWidget() is graph
    window.explorer.setFocus()
    box = graph.panels[1].box
    graph._mouse_handler(graph.panels[1])(box.sceneBoundingRect().center())
    assert window.focusWidget() is graph


def test_moving_the_mouse_does_not_interrupt_typing(window):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    graph.range_button.click()
    graph.start_box.setFocus()
    graph._mouse_handler(graph.panels[0])(graph.panels[0].box.sceneBoundingRect().center())
    assert window.focusWidget() is graph.start_box


def test_arrow_keys_work_at_once_in_a_comparison(compare):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV", ticked=["Oil Temperature"])
    assert window.focusWidget() is window.view


# Colours


def test_colour_is_chosen_for_one_channel(window, monkeypatch):
    names = ["Oil Temperature", "Coolant Temperature"]
    graph = show(window, "cluster_driving.CSV", names)
    graph.show_view((460, 480))
    before = colours(graph)
    asked = choose(monkeypatch, RED)
    pick(graph, "Oil Temperature")
    assert asked == ["Colour of Oil Temperature"]
    assert colours(graph) == before | {"Oil Temperature": RED}
    assert graph.view == pytest.approx((460, 480))
    # Reports and pictures have it too.
    assert RED in [c for p in graph.report_panels() for _, c in p.members]

    # It is still there after the channel has been hidden for a while.
    item = item_named(window, "Oil Temperature")
    item.setCheckState(0, Qt.CheckState.Unchecked)
    item.setCheckState(0, Qt.CheckState.Checked)
    assert colours(graph)["Oil Temperature"] == RED

    pick(graph, "Use original colours")
    assert RED not in colours(graph).values()
    graph.colour_menu.aboutToShow.emit()
    assert not graph.colour_menu.actions()[-1].isEnabled()


def test_cancelling_keeps_the_colour(window, monkeypatch):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    before = colours(graph)
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a: QColor())
    pick(graph, "Vehicle Speed")
    assert colours(graph) == before and not graph.own_colours


def test_clicking_the_colour_above_the_graph_changes_it(window, monkeypatch):
    graph = show(window, "cluster_driving.CSV", ["Oil Temperature", "Coolant Temperature"])
    asked = choose(monkeypatch, BLUE)
    [panel] = graph.panels
    second = panel.members[1][0].name
    assert 'href="1"' in panel.title.text()
    panel.title.linkActivated.emit("1")
    QApplication.processEvents()
    assert asked == [f"Colour of {second}"]
    assert colours(graph)[second] == BLUE


def test_another_log_starts_with_the_original_colours(window, monkeypatch):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    choose(monkeypatch, RED)
    pick(graph, "Vehicle Speed")
    window.show_document(import_file(fixture_path("cluster_engine_start.CSV")))
    assert not graph.own_colours and RED not in colours(graph).values()


def test_log_has_the_chosen_colour_in_every_graph_of_a_comparison(compare, monkeypatch):
    window = compare("cluster_driving.CSV", "cluster_engine_start.CSV",
                     ticked=["Oil Temperature", "Coolant Temperature"])
    window.difference_box.setChecked(True)
    before = colours(window.view)
    asked = choose(monkeypatch, RED)
    pick(window.view, "Log 2")
    assert asked == ["Colour of Log 2: cluster_engine_start.CSV"]
    changed = {n for n, c in colours(window.view).items() if c != before[n]}
    assert changed == {n for n in before if not n.startswith("Log 1:")}
    # Log 1 has position 0, which must not be taken for nothing.
    choose(monkeypatch, BLUE)
    pick(window.view, "Log 1")
    assert set(colours(window.view).values()) == {RED, BLUE}


@pytest.mark.parametrize("background, text", [("#ffffff", "#000000"), ("#1e1e1e", "#ffffff")])
@pytest.mark.parametrize("colour", ["#ffffff", "#ffff00", "#000000", "#1e1e1e", RED, "#808080"])
def test_line_can_always_be_seen(background, text, colour):
    shown = Theme(background, text, []).visible(colour)
    assert _contrast(QColor(shown), QColor(background)) >= 1.5
    if _contrast(QColor(colour), QColor(background)) >= 1.5:
        assert shown == colour


# Saved work


def test_colours_are_saved_with_the_work(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    [comparison] = comparisons(window)
    choose(monkeypatch, RED)
    name = next(iter(colours(window.graph)))
    pick(window.graph, name)
    choose(monkeypatch, BLUE)
    pick(comparison.view, "Log 1")
    target = tmp_path / "colours.uvcds"
    assert save_as(window, monkeypatch, target)

    again = windows()
    again.open_work(target)
    assert colours(again.graph)[name] == RED
    [comparison] = comparisons(again)
    assert comparison.view.own_colours == {0: BLUE}
    assert BLUE in colours(comparison.view).values()


def test_work_saved_before_colours_existed_can_be_opened(windows, monkeypatch, logs, tmp_path):
    window = windows()
    open_logs(window, monkeypatch, logs[:2])
    target = tmp_path / "old.uvcds"
    assert save_as(window, monkeypatch, target)
    content = json.loads(target.read_text(encoding="utf-8"))
    works = [o["work"] for o in content["open"] if o["work"]]
    works += [c["work"] for c in content["comparisons"]]
    assert len(works) >= 2
    for work in works:
        del work["own_colours"]
    target.write_text(json.dumps(content), encoding="utf-8")
    again = windows()
    again.open_work(target)
    assert again.document and len(comparisons(again)) == 1


@pytest.mark.parametrize("colour", ["red", "#fff", "#c00000;x", "", "\"><img src=x>"])
def test_unreadable_colour_in_a_work_file_is_refused(windows, monkeypatch, logs, tmp_path, colour):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    target = tmp_path / "bad.uvcds"
    assert save_as(window, monkeypatch, target)
    content = json.loads(target.read_text(encoding="utf-8"))
    content["open"][0]["work"]["own_colours"] = [["S1", colour]]
    target.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(WorkFileError, match="damaged"):
        read_work(target)
