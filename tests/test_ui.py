"""The window shows what the importer found. Runs without a visible display."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QTextBrowser,
)

from app import __version__
from app.core.models import DecimalConvention
from app.ui import main_window
from app.ui.channel_explorer import ChannelChoice, ColumnChoice
from app.ui.import_preview import ImportOptions, ImportPreview
from app.ui.main_window import MainWindow
from conftest import FIXTURES, fixture_path


@pytest.fixture(scope="session")
def qt():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt):
    window = MainWindow()
    yield window
    window.close()


def table(view) -> list[list[str]]:
    model = view.model()
    return [
        [model.index(r, c).data() for c in range(model.columnCount())]
        for r in range(model.rowCount())
    ]


def leaves(explorer) -> list:
    found = []

    def visit(item):
        if item.data(0, Qt.ItemDataRole.UserRole) is not None:
            found.append(item)
        for i in range(item.childCount()):
            visit(item.child(i))

    for i in range(explorer.topLevelItemCount()):
        visit(explorer.topLevelItem(i))
    return found


def choose(box, value):
    box.setCurrentIndex(box.findData(value))
    box.activated.emit(box.currentIndex())


def test_preview_of_a_genuine_log(qt):
    preview = ImportPreview(fixture_path("cluster_time_gap.CSV"))
    assert preview.accept_button.isEnabled()
    assert preview.encoding.currentText() == "Automatic: cp1252"
    assert "12 channels, 3 time axes, 50 data rows" in preview.contents.text()
    columns = table(preview.columns)
    assert len(columns) == 16
    assert columns[4][1:4] == ["measurement", "Oil Pressure Switch 2", ""]
    source = table(preview.source)
    assert len(source) == len(preview.document.rows)
    assert [r[1] for r in source[6:8]] == ["S1 header", "S1 data"]


def test_preview_blocks_an_ambiguous_file_until_the_user_chooses(qt):
    preview = ImportPreview(fixture_path("ambiguous_decimal.csv"))
    assert not preview.accept_button.isEnabled()
    assert preview.tabs.currentWidget() is preview.messages
    choose(preview.decimal, DecimalConvention.COMMA)
    assert preview.accept_button.isEnabled()
    assert preview.options == ImportOptions(decimal=DecimalConvention.COMMA)
    assert preview.document.channels[0].values[0].number == 1.25
    choose(preview.decimal, None)
    assert not preview.accept_button.isEnabled()


def test_preview_encoding_can_be_changed(qt):
    preview = ImportPreview(fixture_path("cp1251_labels.csv"))
    choose(preview.encoding, "cp1251")
    assert table(preview.columns)[2][2] == "Обороты двигателя"


def test_preview_keeps_an_encoding_that_is_not_in_the_list(qt):
    preview = ImportPreview(fixture_path("one_channel.csv"), ImportOptions(encoding="latin-1"))
    assert preview.encoding.currentText() == "latin-1"


def test_preview_refuses_other_vcds_files(qt):
    preview = ImportPreview(fixture_path("adaptation_record.csv"))
    assert not preview.accept_button.isEnabled()
    assert table(preview.source)  # the rows can still be read


def test_preview_switches_between_segments(qt):
    preview = ImportPreview(fixture_path("appended_different_layout.csv"))
    first = table(preview.columns)
    preview.segment.setCurrentIndex(1)
    assert len(table(preview.columns)) > len(first)


@pytest.mark.parametrize(
    "path",
    sorted(p for p in FIXTURES.rglob("*") if p.suffix.lower() == ".csv"),
    ids=lambda p: p.name,
)
def test_every_channel_and_unknown_column_can_be_inspected(window, path):
    document = ImportPreview(path).document
    if not document.segments:
        return
    window.show_document(document)
    shown = []
    for item in leaves(window.explorer):
        window.explorer.setCurrentItem(item)
        choice = item.data(0, Qt.ItemDataRole.UserRole)
        rows = table(window.panel.samples)
        if isinstance(choice, ChannelChoice):
            shown.append(choice.channel.id)
            assert [r[3] for r in rows] == [v.raw.strip() for v in choice.channel.values]
        else:
            assert isinstance(choice, ColumnChoice)
            raws = choice.segment.raw_column(choice.column.index)
            assert [r[3] for r in rows] == [raw.strip() for raw in raws]
    assert shown == [c.id for c in document.channels]
    assert len(table(window.messages)) == len(document.all_diagnostics)


def test_samples_use_the_time_of_their_own_stream(window):
    window.show_document(ImportPreview(fixture_path("cluster_driving.CSV")).document)
    first_times = set()
    for item in leaves(window.explorer):
        window.explorer.setCurrentItem(item)
        first_times.add(table(window.panel.samples)[0][2])
    assert first_times == {"448.75", "449.13", "449.50"}


def test_markers_are_listed(window):
    window.show_document(ImportPreview(fixture_path("markers.csv")).document)
    assert [(r[0], r[4]) for r in table(window.events.table)] == [("Marker", "1"), ("Marker", "2")]


def test_cancel_keeps_the_open_log(window, monkeypatch):
    monkeypatch.setattr(ImportPreview, "exec", lambda self: 1)
    window.open_paths([fixture_path("markers.csv")])
    opened = window.document
    assert opened.filename == "markers.csv"
    monkeypatch.setattr(ImportPreview, "exec", lambda self: 0)
    window.open_paths([fixture_path("one_channel.csv")])
    assert window.document is opened


def test_import_settings_are_remembered(window, monkeypatch):
    seen = []
    monkeypatch.setattr(ImportPreview, "exec", lambda self: seen.append(self.options) or 1)
    chosen = ImportOptions(decimal=DecimalConvention.COMMA)
    window.open_paths([fixture_path("ambiguous_decimal.csv")], chosen)
    window.change_settings()
    assert seen == [chosen, chosen]


def test_many_logs_can_be_opened_in_a_row(window, qt):
    """Regression: replacing the table model crashed on the second log."""
    for name in ("markers.csv", "one_channel.csv", "cluster_driving.CSV") * 5:
        window.show_document(ImportPreview(fixture_path(name)).document)
        qt.processEvents()
        assert window.document.filename == name
        assert table(window.panel.samples)


def test_close_log(window):
    assert not window.close_action.isEnabled()
    window.show_document(ImportPreview(fixture_path("markers.csv")).document)
    window.close_log()
    assert window.document is None
    assert leaves(window.explorer) == [] and table(window.panel.samples) == []
    assert not window.settings_action.isEnabled()


def test_unreadable_file_is_reported(window, monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: shown.append(a[2]))
    window.open_paths([tmp_path / "missing.csv"])
    assert "cannot be read" in shown[0]
    assert window.document is None


def test_main_opens_the_window_with_the_given_settings(monkeypatch):
    from main import main

    calls = []
    monkeypatch.setattr(main_window, "run", lambda paths, options: calls.append((paths, options)) or 0)
    assert main([]) == 0
    assert main(["--window", "a.csv", "--decimal", "comma"]) == 0
    assert calls[0] == ([], ImportOptions())
    assert calls[1][0] == [Path("a.csv")]
    assert calls[1][1].decimal is DecimalConvention.COMMA


def test_packaged_program_opens_files_in_the_window(monkeypatch):
    """Logs dropped on the icon of the packaged program."""
    from main import main

    calls = []
    monkeypatch.setattr(main_window, "run", lambda paths, options: calls.append(paths) or 0)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert main(["a.csv"]) == main(["a.csv", "b.csv"]) == 0
    assert calls == [[Path("a.csv")], [Path("a.csv"), Path("b.csv")]]


def test_user_guide_is_shown(window, monkeypatch):
    texts = []

    def read(dialog):
        texts.append(dialog.findChild(QTextBrowser).toPlainText())

    monkeypatch.setattr(QDialog, "exec", read)
    window.show_guide()
    assert "Open one log" in texts[0] and "**" not in texts[0]


def test_about_shows_the_version(window, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "about", lambda *a: shown.append(a[2]))
    window.show_about()
    assert __version__ in shown[0]


def test_licences_are_shown(window, monkeypatch):
    texts = []

    def read(dialog):
        names = dialog.findChild(QListWidget)
        for row in range(names.count()):
            names.setCurrentRow(row)
            texts.append(dialog.findChild(QPlainTextEdit).toPlainText())

    monkeypatch.setattr(QDialog, "exec", read)
    window.show_licences()
    assert texts[0].startswith("Universal VCDS contains the following software")
    assert any("GNU LESSER GENERAL PUBLIC LICENSE" in t for t in texts)
    assert all(texts)


def test_icon_can_be_read(qt):
    sizes = {s.width() for s in QIcon(str(main_window._ICON)).availableSizes()}
    assert {16, 32, 256} <= sizes


def test_unexpected_errors_are_shown_once(qt, monkeypatch):
    shown = []

    def execute(box):
        shown.append(box.detailedText())
        fail()  # a second error while the box is open

    def fail():
        try:
            raise ValueError("test problem")
        except ValueError as error:
            main_window._show_unexpected_error(type(error), error, error.__traceback__)

    monkeypatch.setattr("sys.stderr", None)
    monkeypatch.setattr(QMessageBox, "exec", execute)
    fail()
    assert len(shown) == 1 and "ValueError: test problem" in shown[0]
    fail()
    assert len(shown) == 2
