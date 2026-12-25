"""Main window: open a log, inspect its channels, draw and measure them."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Iterable
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.analysis.statistics import Selection
from app.core.models import ImportDocument, RecordingSegment, Severity, TimeKind
from app.export.csv_export import ExportError, export_csv
from app.report import delimiter_name
from app.ui.channel_explorer import ChannelExplorer, ChannelPanel, plain_label
from app.ui.graph_view import GraphView
from app.ui.import_preview import ImportOptions, ImportPreview
from app.ui.measurements import number, numeric_table, states_table
from app.ui.tables import TableData, TableView, diagnostics_table

_TITLE = "Universal VCDS"
# Where a standard VCDS installation saves its logs.
_VCDS_LOGS = Path("C:/Ross-Tech/VCDS/Logs")
_ICON = Path(__file__).with_name("icon.ico")
_GUIDE = Path(__file__).parents[2] / "docs" / "user_guide.md"
_showing_error = False


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.document: ImportDocument | None = None
        self._options = ImportOptions()
        self._folder = _VCDS_LOGS if _VCDS_LOGS.is_dir() else Path.home()
        self.setWindowTitle(_TITLE)
        self.resize(1400, 860)

        self._build_menu()
        self.information = QFormLayout()
        box = QGroupBox("Log information")
        box.setLayout(self.information)
        self.explorer = ChannelExplorer()
        self.panel = ChannelPanel()
        self.explorer.chosen.connect(self.panel.show_choice)
        self.graph = GraphView()
        self.explorer.ticked.connect(self.graph.show_choices)
        self.graph.changed.connect(self._show_measurements)
        self.views = QTabWidget()
        self.views.addTab(self.graph, "Graph")
        self.views.addTab(self.panel, "Samples")
        self.statistics = TableView("Statistics")
        self.states = TableView("States", stretch=1)
        self.messages = TableView("Messages", stretch=3, wrap=True)
        self.markers = TableView("Markers", stretch=3)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.statistics, "Statistics")
        self.tabs.addTab(self.states, "States")
        self.tabs.addTab(self.messages, "Messages")
        self.tabs.addTab(self.markers, "Markers")

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(box)
        left_layout.addWidget(self.explorer, stretch=1)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.views)
        right.addWidget(self.tabs)
        right.setSizes([540, 180])
        right.setStretchFactor(0, 1)
        self.workspace = QSplitter()
        self.workspace.addWidget(left)
        self.workspace.addWidget(right)
        self.workspace.setSizes([460, 740])
        self.workspace.setStretchFactor(1, 1)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._start_page())
        self.pages.addWidget(self.workspace)
        self.setCentralWidget(self.pages)
        self._refresh_actions()

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self.open_action = file_menu.addAction("&Open log...", self.choose_file)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.settings_action = file_menu.addAction("&Import settings...", self.change_settings)
        self.close_action = file_menu.addAction("&Close log", self.close_log)
        self.close_action.setShortcut(QKeySequence("Ctrl+W"))
        file_menu.addSeparator()
        file_menu.addAction("E&xit", self.close)
        export_menu = self.menuBar().addMenu("&Export")
        self.export_action = export_menu.addAction("&Ticked channels as CSV...", self.export)
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        help_menu = self.menuBar().addMenu("&Help")
        guide_action = help_menu.addAction("&User guide", self.show_guide)
        guide_action.setShortcut(QKeySequence.StandardKey.HelpContents)
        help_menu.addAction("&About", self.show_about)

    def _start_page(self) -> QWidget:
        page = QWidget()
        text = QLabel("Open a VCDS log to see its channels. The file is only read, never changed.")
        button = QPushButton("Open log...")
        button.clicked.connect(self.choose_file)
        layout = QVBoxLayout(page)
        layout.addStretch()
        layout.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        return page

    def choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, "Open log", str(self._folder), "CSV logs (*.csv);;All files (*)"
        )
        if name:
            self.open_path(Path(name))

    def change_settings(self) -> None:
        if self.document:
            self.open_path(self.document.path, self._options)

    def open_path(self, path: Path, options: ImportOptions = ImportOptions()) -> None:
        """Preview a file and show it if the user accepts. A cancel keeps the current log."""
        try:
            preview = ImportPreview(path, options, self)
        except OSError as error:
            QMessageBox.critical(self, _TITLE, f"The file cannot be read.\n\n{error}")
            return
        self._folder = path.parent
        if preview.exec():
            self.show_document(preview.document, preview.options)
        preview.deleteLater()

    def show_document(
        self, document: ImportDocument, options: ImportOptions = ImportOptions()
    ) -> None:
        self.document = document
        self._options = options
        self.setWindowTitle(f"{document.filename} - {_TITLE}")
        self._show_information(document)
        self.panel.clear()
        self.graph.show_document(document)
        self.explorer.show_document(document)

        messages = diagnostics_table(document)
        self.messages.show_table(messages)
        self.tabs.setTabText(self.tabs.indexOf(self.messages), f"Messages ({len(messages.rows)})")
        markers = _markers_table(document)
        self.markers.show_table(markers)
        self.tabs.setTabText(self.tabs.indexOf(self.markers), f"Markers ({len(markers.rows)})")
        self.pages.setCurrentWidget(self.workspace)
        self._refresh_actions()

    def close_log(self) -> None:
        self.document = None
        self._options = ImportOptions()
        self.setWindowTitle(_TITLE)
        self.explorer.clear()
        self.graph.clear()
        self.panel.clear()
        self.pages.setCurrentIndex(0)
        self._refresh_actions()

    def show_guide(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("User guide")
        dialog.resize(720, 640)
        text = QTextBrowser()
        text.setMarkdown(_GUIDE.read_text(encoding="utf-8"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(text)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {_TITLE}",
            f"<h3>{_TITLE} {__version__}</h3>"
            "<p>Offline analysis of measuring logs saved by VCDS. "
            "Logs are only read, never changed or sent anywhere.</p>"
            "<p>An independent program, not made or endorsed by Ross-Tech.</p>"
            "<p>Built with Python, Qt for Python (LGPL), pyqtgraph and NumPy. "
            "Their licences are in the program's licenses folder.</p>",
        )

    def _refresh_actions(self) -> None:
        self.settings_action.setEnabled(self.document is not None)
        self.close_action.setEnabled(self.document is not None)
        self.export_action.setEnabled(bool(self.graph.series))

    def _show_measurements(self) -> None:
        series, selection = self.graph.series, self.graph.selection
        scope = _scope(selection)
        self.statistics.show_table(numeric_table(series, selection))
        self.states.show_table(states_table(series, selection))
        self.tabs.setTabText(self.tabs.indexOf(self.statistics), f"Statistics ({scope})")
        self.tabs.setTabText(self.tabs.indexOf(self.states), f"States ({scope})")
        self._refresh_actions()

    def export(self) -> None:
        """Save the ticked channels of the shown X axis, limited to the selected range."""
        series, selection = self.graph.series, self.graph.selection
        if not self.document or not series:
            return
        ending = "_range" if selection else "_export"
        suggestion = self.document.path.with_name(self.document.path.stem + ending + ".csv")
        name, _ = QFileDialog.getSaveFileName(
            self, f"Export {len(series)} channel(s), {_scope(selection)}", str(suggestion),
            "CSV (*.csv)",
        )
        if not name:
            return
        try:
            rows = export_csv(Path(name), self.document, series, selection)
        except (ExportError, OSError) as error:
            QMessageBox.critical(self, _TITLE, f"The file was not saved.\n\n{error}")
            return
        self.statusBar().showMessage(f"Saved {rows} rows to {name}", 10_000)

    def _show_information(self, document: ImportDocument) -> None:
        while self.information.rowCount():
            self.information.removeRow(0)
        for name, value in _information(document):
            self.information.addRow(name, plain_label(value))


def _scope(selection: Selection | None) -> str:
    return f"{number(selection[0])} to {number(selection[1])}" if selection else "whole log"


def _information(document: ImportDocument) -> list[tuple[str, str]]:
    segments = document.segments
    controllers = _unique(
        " / ".join(filter(None, (s.context.part_number, s.context.component))) for s in segments
    )
    recorded = _unique(s.context.recorded_at or "" for s in segments)
    durations = [d for s in segments if (d := _duration(s)) is not None]
    problems = sum(1 for d in document.all_diagnostics if d.severity is not Severity.INFO)
    facts = [
        ("File:", document.filename),
        ("Type:", document.file_class.value),
        ("Controller:", "\n".join(controllers)),
        ("Recorded:", "\n".join(recorded)),
        ("Duration:", " + ".join(durations)),
        ("Segments:", str(len(segments))),
        ("Channels:", str(len(document.channels))),
        ("Data rows:", str(sum(len(s.data_rows) for s in segments))),
        (
            "Read as:",
            f"{document.encoding}, {delimiter_name(document.delimiter)} delimiter, "
            f"decimal {document.decimal.value}",
        ),
        ("Warnings:", str(problems)),
    ]
    return [(name, value) for name, value in facts if value]


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def _duration(segment: RecordingSegment) -> str | None:
    """Span of the recorded times. Only for axes known to count seconds."""
    numbers = [
        n
        for s in segment.streams
        if s.time_axis and s.time_axis.kind is TimeKind.ELAPSED
        for n in s.time_axis.numbers
        if n is not None
    ]
    if not numbers:
        return None
    span = max(numbers) - min(numbers)
    if span < 60:
        return f"{span:.1f} s"
    minutes, seconds = divmod(round(span), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}"


def _markers_table(document: ImportDocument) -> TableData:
    rows = []
    for segment in document.segments:
        labels = {s.id: s.label for s in segment.streams}
        for marker in segment.markers:
            times = ", ".join(f"{labels[i]}: {t:.2f}" for i, t in marker.timestamps.items())
            rows.append((marker.value, segment.id, str(marker.row), times or "no time"))
    return TableData(
        ("Marker", "Segment", "Line", "Time in each stream"), rows, numeric_columns=frozenset({2})
    )


def _show_unexpected_error(
    kind: type[BaseException], error: BaseException, trace: TracebackType | None
) -> None:
    """Without a console an error would otherwise pass unnoticed."""
    if sys.stderr is not None:
        sys.__excepthook__(kind, error, trace)
    global _showing_error
    if _showing_error:  # a drawing error would otherwise open a new box on every repaint
        return
    _showing_error = True
    box = QMessageBox(
        QMessageBox.Icon.Critical,
        _TITLE,
        "Something went wrong in the program. Your log has not been changed.\n\n"
        "Results shown after this may be incomplete, so open the log again.",
    )
    box.setDetailedText("".join(traceback.format_exception(kind, error, trace)))
    box.exec()
    _showing_error = False


def run(path: Path | None = None, options: ImportOptions = ImportOptions()) -> int:
    application = QApplication.instance() or QApplication(sys.argv[:1])
    application.setApplicationName(_TITLE)
    application.setApplicationVersion(__version__)
    application.setWindowIcon(QIcon(str(_ICON)))
    sys.excepthook = _show_unexpected_error
    window = MainWindow()
    window.show()
    if path:
        window.open_path(path, options)
    return application.exec()
