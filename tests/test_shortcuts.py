"""Dragging files to the window, files opened last and the graph as a picture."""


import gc
import os
import shutil
import weakref
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage, QPalette
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton, QWidget

from app import recent
from app.core.import_service import import_file
from app.ui.comparison_window import ComparisonWindow
from app.ui.main_window import MainWindow

from conftest import FIXTURES, fixture_path
from test_graph_view import item_named, show
from test_saved_work import logs, open_logs, said, save_as, windows  # noqa: F401  (fixtures)
from test_ui import qt, window  # noqa: F401  (fixtures)

COPY, MOVE = Qt.DropAction.CopyAction, Qt.DropAction.MoveAction


# Files opened last


def test_latest_is_first_and_not_listed_twice(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    for paths in ([a], [a, b], [b], [Path(str(a).upper())]):
        recent.remember(paths)
    assert recent.recent() == [(Path(str(a).upper()),), (b,), (a, b)]
    recent.forget_all()
    recent.forget_all()
    assert recent.recent() == []


def test_list_stays_short(tmp_path):
    for n in range(12):
        recent.remember([tmp_path / f"{n}.csv"])
    assert [e[0].name for e in recent.recent()] == [f"{n}.csv" for n in range(11, 3, -1)]


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"files": 3}', '{"files": [[1]]}', "\udcff"])
def test_unreadable_list_is_started_again(tmp_path, content):
    recent.remember([tmp_path / "a.csv"])
    place = next(Path(os.environ["LOCALAPPDATA"]).rglob("recent.json"))
    place.write_bytes(content.encode("utf-8", "surrogateescape"))
    assert recent.recent() == []
    recent.remember([tmp_path / "ä.csv"])
    assert recent.recent() == [(tmp_path / "ä.csv",)]


def test_no_place_for_the_list(tmp_path, monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA")
    recent.remember([tmp_path / "a.csv"])
    recent.forget_all()
    assert recent.recent() == []
    file = tmp_path / "file"
    file.write_text("x")
    monkeypatch.setenv("LOCALAPPDATA", str(file))
    recent.remember([tmp_path / "a.csv"])
    assert recent.recent() == []


def listed(window):
    window._show_recent()
    return [a.text() for a in window.recent_menu.actions() if a.text()]


def buttons(window):
    return [
        b for b in window.pages.widget(0).findChildren(QPushButton) if b.isFlat() and not b.isHidden()
    ]


def test_opened_logs_and_works_are_opened_again(windows, qt, monkeypatch, logs, tmp_path):
    window = windows()
    assert not window.recent_menu.isEnabled() and not buttons(window)
    open_logs(window, monkeypatch, logs[:1])
    open_logs(window, monkeypatch, logs)
    save_as(window, monkeypatch, tmp_path / "R&D.uvcds")

    other = windows()
    texts = listed(other)
    assert [t.split("  (")[0] for t in texts] == [
        "&1  R&&D.uvcds", "&2  cluster_driving.CSV and 2 more", "&3  cluster_driving.CSV",
        "&Clear list",
    ]
    assert len(buttons(other)) == 3
    other.recent_menu.actions()[1].trigger()
    qt.processEvents()
    assert len(other._logs) == 3
    other.close_log()
    buttons(other)[-1].click()
    qt.processEvents()
    assert [o.document.filename for o in other._logs] == ["cluster_driving.CSV"]
    other.close_log()
    other.open_work(tmp_path / "R&D.uvcds")
    assert "(R&D.uvcds)" in other.windowTitle()
    next(a for a in other.recent_menu.actions() if a.text() == "&Clear list").trigger()
    assert recent.recent() == [] and not buttons(other) and not other.recent_menu.isEnabled()


def test_window_is_not_kept_alive_by_the_list(qt, tmp_path):
    """Deleting the last button once deleted the window too, which crashed the program."""
    recent.remember([tmp_path / "a.csv"])
    window = MainWindow()
    alive = weakref.ref(window)
    page = window.pages.widget(0)
    recent.forget_all()
    window._show_recent()
    window.close()
    del window, page
    gc.collect()
    assert alive() is None
    qt.processEvents()


def test_cancelled_log_is_not_listed(windows, monkeypatch, logs):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    from app.ui.import_preview import ImportPreview

    monkeypatch.setattr(ImportPreview, "exec", lambda self: False)
    window.open_paths(logs[1:2])
    assert len(recent.recent()) == 1


def test_missing_file_is_told(windows, qt, monkeypatch, logs):
    window = windows()
    open_logs(window, monkeypatch, logs[:1])
    window.close_log()
    logs[0].unlink()
    told = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: told.append(a[2]))
    buttons(window)[0].click()
    qt.processEvents()
    assert told and told[0].startswith("The file cannot be read.")
    assert window.document is None


# Dragging


def drag(paths, actions=COPY | MOVE):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) if isinstance(p, Path) else QUrl(p) for p in paths])
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(QPoint(9, 9), actions, data, left, none)
    enter.ignore()
    drop = QDropEvent(QPointF(9, 9), actions, data, left, none)
    drop.setDropAction(MOVE)
    enter.data = drop.data = data  # Qt does not keep it alive
    return enter, drop


def test_dropped_logs_are_opened(windows, qt, monkeypatch, logs):
    window = windows()
    opened = []
    monkeypatch.setattr(window, "open_paths", lambda paths: opened.append(paths))
    enter, drop = drag(reversed(logs))
    window.dragEnterEvent(enter)
    # Were a move accepted, Windows would delete the original logs.
    assert enter.isAccepted() and enter.dropAction() == COPY
    window.dropEvent(drop)
    assert drop.isAccepted() and drop.dropAction() == COPY
    assert not opened
    qt.processEvents()
    assert opened == [logs]


def test_what_cannot_be_opened_is_not_accepted(windows, logs):
    window = windows()
    for enter, _ in (drag(["https://example.com/a.csv"]), drag([]), drag(logs, MOVE)):
        window.dragEnterEvent(enter)
        assert not enter.isAccepted()


def test_nothing_is_dropped_behind_a_dialog(windows, monkeypatch, logs):
    window = windows()
    monkeypatch.setattr(QApplication, "activeModalWidget", lambda: window)
    enter, _ = drag(logs)
    window.dragEnterEvent(enter)
    assert not enter.isAccepted()


def test_no_part_of_the_window_takes_the_files_first(window, monkeypatch):
    show(window, "markers.csv", ["Engine Speed"])
    window.graph.range_button.click()
    enter, _ = drag([fixture_path("markers.csv")])
    reached = []
    monkeypatch.setattr(window, "_dropped", lambda data: reached.append(data))
    parts = [p for p in window.findChildren(QWidget) if p.acceptDrops() and p.window() is window]
    assert parts
    for number, part in enumerate(parts, start=1):
        enter.ignore()
        QApplication.sendEvent(part, enter)
        assert len(reached) == number, part


def test_work_is_opened_alone(windows, said, logs, tmp_path):
    window = windows()
    window.open_paths([logs[0], tmp_path / "work.uvcds"])
    assert said == ["Open a saved work alone, without other files."]
    assert window.document is None


# Graph as a picture


@pytest.fixture
def picture(monkeypatch, tmp_path):
    def run(window, name="graph.png"):
        asked = []
        target = tmp_path / name
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName", lambda *a: asked.append(a) or (str(target), "")
        )
        window.export_picture()
        return QImage(str(target)), Path(asked[0][2]).name

    return run


def test_picture_of_the_graph(window, picture):
    show(window, "cluster_driving.CSV", ["Vehicle Speed", "Oil Temperature"])
    count = len(window.graph.panels)
    image, suggestion = picture(window)
    assert image.width() == 2000 and image.height() > count * 420
    assert suggestion == "cluster_driving_graph.png"
    assert "Saved a picture" in window.statusBar().currentMessage()
    colours = {image.pixelColor(x, y).name() for y in range(0, image.height(), 3)
               for x in range(0, 2000, 3)}
    assert {c for _, c in window.graph.report_panels()[0].members} <= colours


def test_dark_window_gives_a_white_picture(window, picture):
    dark = window.graph.palette()
    dark.setColor(QPalette.ColorRole.Base, Qt.GlobalColor.black)
    dark.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.white)
    window.graph.setPalette(dark)
    show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    image, _ = picture(window)
    assert image.pixelColor(1000, 2).name() == "#ffffff"
    corner = image.pixelColor(1980, image.height() - 200).name()
    assert corner != "#000000"


def test_picture_of_a_comparison(qt, picture):
    names = ["cluster_driving.CSV", "cluster_engine_start.CSV"]
    comparison = ComparisonWindow([import_file(fixture_path(n)) for n in names])
    image, suggestion = picture(comparison)
    assert not image.isNull() and suggestion == "cluster_driving_comparison.png"
    comparison.close()


def test_long_legend_continues_on_the_next_row(qt):
    from app.ui.pdf_report import _legend, legend_height

    names = ["cluster_driving.CSV", "cluster_engine_start.CSV", "cluster_time_gap.CSV"]
    comparison = ComparisonWindow([import_file(fixture_path(n)) for n in (names * 3)[:8]])
    panels = comparison.view.report_panels()
    places = _legend(968, panels[0])
    assert [p[0] for p in places] == [s.name for s, _ in panels[0].members]
    assert all(x + 20 + width <= 968 for _, _, x, width, _ in places)
    assert legend_height(968, panels[0]) > legend_height(5000, panels[0])
    for panel in panels:
        panel.close()
    comparison.close()


def test_too_many_graphs_are_refused(window, monkeypatch, picture, tmp_path):
    from app.ui import picture as module

    show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    told = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: told.append(a[2]))
    monkeypatch.setattr(module, "_MAX_HEIGHT", 100)
    picture(window)
    assert "too many for one picture" in told[0] and not (tmp_path / "graph.png").exists()


def test_picture_never_replaces_the_log(window, monkeypatch, picture, tmp_path):
    log = Path(shutil.copy(fixture_path("cluster_driving.CSV"), tmp_path / "log.csv"))
    before = log.read_bytes()
    window.show_document(import_file(log))
    item_named(window, "Vehicle Speed").setCheckState(0, Qt.CheckState.Checked)
    told = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: told.append(a[2]))
    picture(window, "log.csv")
    assert "never overwritten" in told[0] and log.read_bytes() == before


def test_picture_needs_a_graph(window):
    assert not window.picture_action.isEnabled()
    window.export_picture()
    show(window, "cluster_driving.CSV", ["Vehicle Speed"])
    assert window.picture_action.isEnabled()
    window.close_log()
    assert not window.picture_action.isEnabled()


@pytest.mark.parametrize("path", sorted(FIXTURES.rglob("*.[cC][sS][vV]")), ids=lambda p: p.name)
def test_every_fixture_gives_a_picture(window, picture, path):
    document = import_file(path)
    if document.needs_decision or not document.channels:
        pytest.skip("nothing to draw")
    show(window, path.name, None)
    if window.graph.panels:
        image, _ = picture(window)
        assert not image.isNull()
