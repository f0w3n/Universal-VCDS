"""PDF reports. Runs without a visible display."""

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QSizeF
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.analysis.events import EventKind, find_events
from app.core.import_service import import_file
from app.export.csv_export import ExportError
from app.ui import pdf_report
from app.ui.comparison_window import ComparisonWindow
from app.ui.pdf_report import MAX_ROWS, Report, ReportDialog, build_document, write_report
from app.ui.tables import TableData
from conftest import FIXTURES, fixture_path
from test_graph_view import show
from test_ui import qt, table, window  # noqa: F401  (fixtures)

AREA = QSizeF(1030, 680)


@pytest.fixture
def save(monkeypatch, tmp_path):
    """Go through the dialogs. Returns the PDF and the text of its document."""
    texts = []
    build = pdf_report.build_document

    def remember(report, area):
        document = build(report, area)
        texts.append(document.toPlainText())
        return document

    monkeypatch.setattr(pdf_report, "build_document", remember)

    def run(window, comment="", name="report.pdf"):
        def fill(dialog):
            dialog.comment.setPlainText(comment)
            return True

        monkeypatch.setattr(ReportDialog, "exec", fill)
        target = tmp_path / name
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
        window.export_report()
        return target.read_bytes(), texts[-1]

    return run


def pages(pdf):
    return len(re.findall(rb"/Type /Page\b", pdf))


def test_report_has_what_the_window_shows(window, save):
    graph = show(window, "cluster_driving.CSV", ["Vehicle Speed", "Oil Pressure Switch 2"])
    low = graph.series[0].x[5]
    graph.select((low, low + 10))
    window.events.add(find_events(graph.series[0], EventKind.PEAK, 0.5, graph.selection))
    pdf, text = save(window, "Loud <noise> & smoke\nafter start")
    assert pdf.startswith(b"%PDF") and pages(pdf) >= 1
    assert "Loud <noise> & smoke\nafter start" in text
    assert "1J0 920 826 C" in text and "cluster_driving.CSV" in text
    assert str(fixture_path("cluster_driving.CSV").parent) not in text
    assert "The tables cover the shaded range." in text
    for view in (window.statistics, window.states, window.events.table):
        for cell in (c for row in table(view) for c in row if c):
            assert cell in text
    assert text.count("\ufffc") == len(graph.panels) == 2
    assert window.statusBar().currentMessage().startswith("Saved ")


def test_graphs_are_lines_and_not_pictures(window, save):
    graph = show(window, "markers.csv", None)
    window.events.add(find_events(graph.series[0], EventKind.PEAK, 500))
    pdf, _ = save(window)
    assert b"/Subtype /Image" not in pdf


def test_dark_window_gives_a_white_report(window):
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base, QColor("#101010"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#f0f0f0"))
    window.graph.setPalette(palette)
    graph = show(window, "markers.csv", ["Engine Speed"])
    [panel] = graph.report_panels()
    assert panel.plot.backgroundBrush().color() == QColor("#ffffff")
    assert graph.panels[0].plot.backgroundBrush().color() == QColor("#101010")
    panel.close()


def test_zoomed_graph_is_mentioned(window, save):
    graph = show(window, "markers.csv", ["Engine Speed"])
    assert "show only" not in save(window)[1]
    graph._set_view(0.2, 0.8)
    assert "The graphs show only 0.2 to 0.8." in save(window)[1]
    [panel] = graph.report_panels()
    assert panel.box.viewRange()[0] == pytest.approx([0.2, 0.8])
    panel.close()


def test_nothing_is_left_open_after_saving(window, qt, save):
    show(window, "markers.csv", None)
    made = []
    original = window.graph.report_panels
    window.graph.report_panels = lambda: made.extend(original()) or made
    save(window)
    assert made and not any(p.isVisible() for p in made)


def test_comparison_report(qt, save):
    documents = [import_file(fixture_path(n))
                 for n in ("cluster_driving.CSV", "cluster_engine_start.CSV")]
    comparison = ComparisonWindow(documents)
    comparison.starts_button.click()
    comparison.difference_box.setChecked(True)
    pdf, text = save(comparison)
    assert pdf.startswith(b"%PDF")
    assert "cluster_driving.CSV" in text and "cluster_engine_start.CSV" in text
    assert "Same group and name" in text
    # The method is told once, in the table of calculated channels.
    assert text.count("Log 2 minus log 1.") == 1
    comparison.close()


def test_comparison_report_of_five_logs(qt, save):
    names = ["cluster_driving.CSV", "cluster_engine_start.CSV", "cluster_time_gap.CSV"]
    comparison = ComparisonWindow([import_file(fixture_path(n)) for n in (*names, *names[:2])])
    comparison.starts_button.click()
    _, text = save(comparison)
    assert "Comparison of 5 logs" in text and all(n in text for n in names)
    assert all(f"Log {n}: Vehicle Speed" in text for n in range(1, 6))
    comparison.close()


def test_original_log_is_never_overwritten(qt, tmp_path):
    log = tmp_path / "log.csv"
    log.write_bytes(b"data")
    with pytest.raises(ExportError, match="never overwritten"):
        write_report(log, Report("x"), [log])
    assert log.read_bytes() == b"data"


def test_failure_is_told_and_keeps_the_old_file(window, monkeypatch, save, tmp_path):
    show(window, "markers.csv", ["Engine Speed"])
    (tmp_path / "taken.pdf").mkdir()
    said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: said.append(a[2]))
    with pytest.raises(OSError):  # reading the result: there is none
        save(window, name="taken.pdf")
    assert said[0].startswith("The report was not saved.")


def test_long_table_says_what_is_left_out(qt):
    rows = [(str(i),) for i in range(MAX_ROWS + 5)]
    text = build_document(Report("x", tables=[("Events", TableData(("N",), rows))]), AREA)
    assert f"Only the first {MAX_ROWS} of {MAX_ROWS + 5} rows are shown." in text.toPlainText()


@pytest.mark.parametrize("start", range(0, 40, 10))
def test_heading_is_never_left_alone(qt, start):
    for length in range(start, start + 10):
        first = TableData(("A",), [("x",)] * (length + 1))
        second = TableData(("B",), [("first row",), ("y",)])
        document = build_document(Report("x", tables=[("One", first), ("Two", second)]), AREA)
        layout = document.documentLayout()

        def page(text):
            block = document.find(text).block()
            return (layout.blockBoundingRect(block).bottom() - 1) // AREA.height()

        assert page("Two") == page("first row"), length


@pytest.mark.parametrize(
    "path", sorted(p.name for p in FIXTURES.rglob("*") if p.suffix.lower() == ".csv")
)
def test_every_fixture_gives_a_report(window, save, path):
    window.show_document(import_file(fixture_path(path)))
    window.graph.show_choices(window.explorer.channels())
    assert window.report_action.isEnabled() == bool(window.graph.series)
    if window.graph.series:
        assert save(window)[0].startswith(b"%PDF")
