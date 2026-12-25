"""Main window: open a log, inspect its channels, draw and measure them."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QInputDialog,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.analysis.events import Event, EventKind, marker_events
from app.core.models import ImportDocument
from app.export.csv_export import ExportError, export_csv, export_events
from app.ui.calculation_dialog import CalculationDialog
from app.ui.channel_explorer import ChannelChoice, ChannelExplorer, ChannelPanel, plain_label
from app.ui.comparison_window import MAX_LOGS, ComparisonWindow, comparable
from app.ui.events_panel import EventsPanel, FindEventsDialog, events_table
from app.ui.graph_view import GraphView
from app.ui.import_preview import ImportOptions, ImportPreview
from app.ui.import_several import Accepted, ImportSeveral
from app.ui.log_information import information, scope
from app.ui.measurements import numeric_table, states_table
from app.ui.pdf_report import Report, calculations_table, save_report
from app.ui.profile_dialog import ProfileDialog
from app.ui.tables import TableView, diagnostics_table

_TITLE = "Universal VCDS"
# Where a standard VCDS installation saves its logs.
_VCDS_LOGS = Path("C:/Ross-Tech/VCDS/Logs")
_ICON = Path(__file__).with_name("icon.ico")
_GUIDE = Path(__file__).parents[2] / "docs" / "user_guide.md"
_ROOT = _GUIDE.parents[1]
# build.py puts the full set into the program. The source code has only the texts it needs to add.
_LICENCES = _ROOT / ("licenses" if getattr(sys, "frozen", False) else "release/licenses")
_showing_error = False


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.document: ImportDocument | None = None
        self._options = ImportOptions()
        # Every open log. One of them is shown.
        self._logs: list[Accepted] = []
        self._calculations = 0
        self._folder = _VCDS_LOGS if _VCDS_LOGS.is_dir() else Path.home()
        self.setWindowTitle(_TITLE)
        self.resize(1400, 860)

        self._build_menu()
        self.information = QFormLayout()
        box = QGroupBox("Log information")
        box.setLayout(self.information)
        self.log_box = QComboBox()
        self.log_box.setAccessibleName("Shown log")
        self.log_box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.log_box.activated.connect(self._log_chosen)
        self.log_box.hide()
        self.explorer = ChannelExplorer()
        self.panel = ChannelPanel()
        self.explorer.chosen.connect(self.panel.show_choice)
        self.graph = GraphView()
        self.explorer.ticked.connect(self.graph.show_choices)
        self.graph.changed.connect(self._show_measurements)
        # Queued, so that the mouse click is over before the question opens.
        self.graph.note_requested.connect(self.add_note, Qt.ConnectionType.QueuedConnection)
        self.events = EventsPanel()
        self.events.changed.connect(self._events_changed)
        self.events.picked.connect(self._go_to_event)
        self.events.search_requested.connect(self.find_events)
        self.explorer.currentItemChanged.connect(self._refresh_actions)
        self.views = QTabWidget()
        self.views.addTab(self.graph, "Graph")
        self.views.addTab(self.panel, "Samples")
        self.statistics = TableView("Statistics")
        self.states = TableView("States", stretch=1)
        self.messages = TableView("Messages", stretch=3, wrap=True)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.statistics, "Statistics")
        self.tabs.addTab(self.states, "States")
        self.tabs.addTab(self.events, "Events")
        self.tabs.addTab(self.messages, "Messages")

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.log_box)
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
        self.open_action = file_menu.addAction("&Open logs...", self.choose_files)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.settings_action = file_menu.addAction("&Import settings...", self.change_settings)
        self.close_action = file_menu.addAction("&Close", self.close_log)
        self.close_action.setShortcut(QKeySequence("Ctrl+W"))
        file_menu.addSeparator()
        file_menu.addAction("E&xit", self.close)
        analysis_menu = self.menuBar().addMenu("&Analysis")
        self.profile_action = analysis_menu.addAction("&Profiles...", self.use_profile)
        self.profile_action.setShortcut(QKeySequence("Ctrl+R"))
        analysis_menu.addSeparator()
        self.calculate_action = analysis_menu.addAction("&Calculate channel...", self.calculate)
        self.calculate_action.setShortcut(QKeySequence("Ctrl+K"))
        self.remove_action = analysis_menu.addAction(
            "&Remove calculated channel", self.remove_calculated
        )
        analysis_menu.addSeparator()
        self.find_action = analysis_menu.addAction("&Find events...", self.find_events)
        self.find_action.setShortcut(QKeySequence.StandardKey.Find)
        self.note_action = analysis_menu.addAction("Add &note at cursor...", self.add_note)
        self.note_action.setShortcut(QKeySequence("Ctrl+M"))
        analysis_menu.addSeparator()
        self.compare_action = analysis_menu.addAction(
            "Compare with other &logs...", self.choose_comparison
        )
        self.compare_open_action = analysis_menu.addAction(
            "C&ompare open logs", self.compare_open_logs
        )
        export_menu = self.menuBar().addMenu("&Export")
        self.export_action = export_menu.addAction("&Ticked channels as CSV...", self.export)
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_events_action = export_menu.addAction(
            "&Shown events as CSV...", self.export_events
        )
        export_menu.addSeparator()
        self.report_action = export_menu.addAction("&Report as PDF...", self.export_report)
        self.report_action.setShortcut(QKeySequence.StandardKey.Print)
        help_menu = self.menuBar().addMenu("&Help")
        guide_action = help_menu.addAction("&User guide", self.show_guide)
        guide_action.setShortcut(QKeySequence.StandardKey.HelpContents)
        help_menu.addAction("&Licences", self.show_licences)
        help_menu.addAction("&About", self.show_about)

    def _start_page(self) -> QWidget:
        page = QWidget()
        text = QLabel(
            "Open a VCDS log to see its channels, or several to compare them. "
            "Files are only read, never changed."
        )
        button = QPushButton("Open logs...")
        button.clicked.connect(self.choose_files)
        layout = QVBoxLayout(page)
        layout.addStretch()
        layout.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        return page

    def choose_files(self) -> None:
        if paths := self._ask_logs("Open logs (hold Ctrl to choose several)"):
            self.open_paths(paths)

    def _ask_logs(self, title: str) -> list[Path]:
        names, _ = QFileDialog.getOpenFileNames(
            self, title, str(self._folder), "CSV logs (*.csv);;All files (*)"
        )
        return sorted((Path(n) for n in names), key=lambda p: p.name.casefold())

    def change_settings(self) -> None:
        """Read the shown log again with other settings. Other open logs stay."""
        if not self.document:
            return
        accepted = self._preview(self.document.path, self._options)
        if accepted and self._may_discard_comments():
            index = self.log_box.currentIndex()
            self._logs[index] = accepted
            self._show_log(index)

    def open_paths(self, paths: Sequence[Path], options: ImportOptions = ImportOptions()) -> None:
        """Check the files and show them if the user accepts. A cancel keeps the current logs."""
        accepted = self._check(paths, MAX_LOGS, options)
        if not accepted or not self._may_discard_comments():
            return
        self._logs = accepted
        self._show_log(0)
        if len(accepted) > 1:
            self.compare_open_logs()

    def _check(
        self,
        paths: Sequence[Path],
        limit: int,
        options: ImportOptions = ImportOptions(),
        first_number: int = 1,
    ) -> list[Accepted]:
        if len(paths) == 1:
            accepted = self._preview(paths[0], options)
            return [accepted] if accepted else []
        dialog = ImportSeveral(paths, limit, options, first_number, self)
        self._folder = paths[0].parent
        accepted = dialog.accepted_logs if dialog.exec() else []
        dialog.deleteLater()
        return accepted

    def _preview(
        self, path: Path, options: ImportOptions = ImportOptions()
    ) -> Accepted | None:
        try:
            preview = ImportPreview(path, options, self)
        except OSError as error:
            QMessageBox.critical(self, _TITLE, f"The file cannot be read.\n\n{error}")
            return None
        self._folder = path.parent
        accepted = (preview.document, preview.options) if preview.exec() else None
        preview.deleteLater()
        return accepted

    def choose_comparison(self) -> None:
        if self.document and (
            paths := self._ask_logs("Choose the logs to compare with (hold Ctrl to choose several)")
        ):
            self.compare_with(paths)

    def compare_with(self, paths: Sequence[Path]) -> None:
        """Open a window that compares the current log, as log 1, with other files."""
        if accepted := self._check(paths, MAX_LOGS - 1, first_number=2):
            self._compare([self.document, *(document for document, _ in accepted)])

    def compare_open_logs(self) -> None:
        """Compare the shown log, as log 1, with the other open ones."""
        others = [document for document, _ in self._logs if document is not self.document]
        self._compare([self.document, *others])

    def _compare(self, documents: list[ImportDocument]) -> None:
        for document in documents:
            if not comparable(document):
                QMessageBox.information(
                    self, _TITLE, f"{document.filename} has no measurements to compare."
                )
                return
        comparison = ComparisonWindow(documents, frozenset(self.graph.ticked_ids), self)
        comparison.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        comparison.show()

    def _show_log(self, index: int) -> None:
        self.show_document(*self._logs[index])

    def _log_chosen(self, index: int) -> None:
        shown = next(i for i, (d, _) in enumerate(self._logs) if d is self.document)
        if index == shown:
            return
        if self._may_discard_comments():
            self._show_log(index)
        else:
            self.log_box.setCurrentIndex(shown)

    def show_document(
        self, document: ImportDocument, options: ImportOptions = ImportOptions()
    ) -> None:
        self.document = document
        self._options = options
        if not any(d is document for d, _ in self._logs):
            self._logs = [(document, options)]
        self.log_box.clear()
        self.log_box.addItems([d.filename for d, _ in self._logs])
        self.log_box.setCurrentIndex([d is document for d, _ in self._logs].index(True))
        self.log_box.setVisible(len(self._logs) > 1)
        self.setWindowTitle(f"{document.filename} - {_TITLE}")
        self._show_information(document)
        self.panel.clear()
        self._calculations = 0
        self.graph.show_document(document)
        self.explorer.show_document(document)
        self.events.reset(marker_events(document))

        messages = diagnostics_table(document)
        self.messages.show_table(messages)
        self.tabs.setTabText(self.tabs.indexOf(self.messages), f"Messages ({len(messages.rows)})")
        self.pages.setCurrentWidget(self.workspace)
        self._refresh_actions()

    def close_log(self) -> None:
        if not self._may_discard_comments():
            return
        self.document = None
        self._options = ImportOptions()
        self._logs = []
        self.setWindowTitle(_TITLE)
        self.explorer.clear()
        self.graph.clear()
        self.events.reset()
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
            "See Help > Licences.</p>",
        )

    def show_licences(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Licences")
        dialog.resize(820, 600)
        names = QListWidget()
        names.setAccessibleName("Licences")
        text = QPlainTextEdit()
        text.setReadOnly(True)
        files = [p for p in _LICENCES.rglob("*") if p.is_file()]
        # The list of everything comes first, then short paths before long ones.
        files.sort(key=lambda p: (p.name != "THIRD-PARTY.txt", len(p.parts), str(p).lower()))
        names.currentRowChanged.connect(
            lambda row: text.setPlainText(files[row].read_text(encoding="utf-8", errors="replace"))
        )
        names.addItems([p.relative_to(_LICENCES).as_posix() for p in files])
        names.setCurrentRow(0)
        views = QSplitter()
        views.addWidget(names)
        views.addWidget(text)
        views.setSizes([240, 580])
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(views)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def _refresh_actions(self) -> None:
        self.settings_action.setEnabled(self.document is not None)
        self.close_action.setEnabled(self.document is not None)
        self.export_action.setEnabled(bool(self.graph.series))
        self.report_action.setEnabled(bool(self.graph.series))
        self.export_events_action.setEnabled(bool(self.events.shown))
        self.calculate_action.setEnabled(self.document is not None)
        self.profile_action.setEnabled(bool(self.document and self.document.channels))
        self.compare_action.setEnabled(self.document is not None)
        self.compare_open_action.setEnabled(len(self._logs) > 1)
        self.find_action.setEnabled(self.document is not None)
        self.events.find_button.setEnabled(self.document is not None)
        self.note_action.setEnabled(bool(self.graph.panels))
        current = self.explorer.current_channel
        self.remove_action.setEnabled(bool(current and current.channel.derivation))

    def _show_measurements(self) -> None:
        series, selection = self.graph.series, self.graph.selection
        shown = scope(selection)
        self.statistics.show_table(numeric_table(series, selection))
        self.states.show_table(states_table(series, selection))
        self.tabs.setTabText(self.tabs.indexOf(self.statistics), f"Statistics ({shown})")
        self.tabs.setTabText(self.tabs.indexOf(self.states), f"States ({shown})")
        self._show_events()

    def _show_events(self) -> None:
        self.events.refresh(self.graph.ticked_ids, self.graph.timeline, self.graph.selection)
        self.tabs.setTabText(self.tabs.indexOf(self.events), self.events.title)
        self._refresh_actions()

    def _events_changed(self) -> None:
        self.graph.show_events(self.events.events)
        self._show_events()

    def _go_to_event(self, event: Event) -> None:
        timeline = self.graph.timeline
        if timeline and (position := event.position(timeline)) is not None:
            self.graph.go_to(position)

    def calculate(self) -> None:
        if not self.document:
            return
        dialog = CalculationDialog(
            self.explorer.channels(),
            self.explorer.current_channel,
            self._new_id(),
            self,
        )
        if dialog.exec() and dialog.channel:
            source = dialog.source
            self.explorer.add_calculated(
                ChannelChoice(source.segment, source.stream, dialog.channel)
            )
        dialog.deleteLater()

    def _new_id(self) -> str:
        self._calculations += 1
        return f"calculated{self._calculations}"

    def use_profile(self) -> None:
        """Show the channels of a profile's tool, and only them."""
        if not self.document or not self.document.channels:
            return
        timeline = self.graph.timeline
        dialog = ProfileDialog(
            self.document, timeline.segment if timeline else None, self._new_id, self
        )
        if dialog.exec() and dialog.prepared:
            segment = dialog.segment
            shown = {p.channel.id for p in dialog.prepared.recorded}
            before = {
                c.channel.derivation: c.channel.id
                for c in self.explorer.channels()
                if c.segment is segment and c.channel.derivation
            }
            added = []
            for place in dialog.prepared.calculated:
                # The same calculation is not listed twice.
                if place.channel.derivation in before:
                    shown.add(before[place.channel.derivation])
                else:
                    added.append(ChannelChoice(segment, place.stream, place.channel))
            self.explorer.show_only(shown, added)
            self.views.setCurrentWidget(self.graph)
            self.statusBar().showMessage(f"Showing: {dialog.title}", 10_000)
        dialog.deleteLater()

    def remove_calculated(self) -> None:
        current = self.explorer.current_channel
        if not current or not current.channel.derivation:
            return
        if count := self.events.commented(current.channel):
            answer = QMessageBox.question(
                self,
                _TITLE,
                f"{count} commented event(s) of this channel will be removed too. Continue?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.explorer.remove_current()
        self.events.remove_channel(current.channel)

    def find_events(self) -> None:
        if not self.document:
            return
        dialog = FindEventsDialog(self.graph.series, self.graph.selection, self)
        if dialog.exec():
            added = self.events.add(dialog.found)
            self.tabs.setCurrentWidget(self.events)
            self.statusBar().showMessage(f"Added {added} event(s)", 10_000)
        dialog.deleteLater()

    def add_note(self) -> None:
        """Attach a note to the sample at the cursor."""
        x = self.graph.cursor_x
        places = (
            (s, i) for s in self.graph.series if x is not None and (i := s.nearest(x)) is not None
        )
        series, index = next(places, (None, None))
        if series is None:
            self.statusBar().showMessage("Move the cursor to a sample in the graph first", 10_000)
            return
        text, accepted = QInputDialog.getMultiLineText(
            self, "Add note", f"Note at {series.moment(index)}:"
        )
        if accepted and text.strip():
            segment = series.timeline.segment
            note = Event(EventKind.NOTE, segment, index, series.stream, comment=text.strip())
            self.events.add([note])

    def _may_discard_comments(self) -> bool:
        """Offer to save comments that would otherwise be lost. False cancels the action."""
        if not self.events.unsaved:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            _TITLE,
            "Your notes and comments have not been saved. Save them as CSV first?",
            buttons.Save | buttons.Discard | buttons.Cancel,
        )
        if answer == buttons.Save:
            self._save_events(self.events.events)
            return not self.events.unsaved
        return answer == buttons.Discard

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._may_discard_comments():
            super().closeEvent(event)
        else:
            event.ignore()

    def export_events(self) -> None:
        self._save_events(self.events.shown)

    def _save_events(self, events: list[Event]) -> None:
        if not self.document or not events:
            return
        name = self._ask_target(f"Export {len(events)} event(s)", "_events")
        if not name:
            return
        try:
            export_events(Path(name), self.document, events)
        except (ExportError, OSError) as error:
            QMessageBox.critical(self, _TITLE, f"The file was not saved.\n\n{error}")
            return
        saved = {id(e) for e in events}
        if all(id(e) in saved for e in self.events.events if e.comment):
            self.events.unsaved = False
        self.statusBar().showMessage(f"Saved {len(events)} event(s) to {name}", 10_000)

    def _ask_target(self, title: str, ending: str) -> str:
        path = self.document.path
        suggestion = path.with_name(path.stem + ending + ".csv")
        return QFileDialog.getSaveFileName(self, title, str(suggestion), "CSV (*.csv)")[0]

    def export(self) -> None:
        """Save the ticked channels of the shown X axis, limited to the selected range."""
        series, selection = self.graph.series, self.graph.selection
        if not self.document or not series:
            return
        name = self._ask_target(
            f"Export {len(series)} channel(s), {scope(selection)}",
            "_range" if selection else "_export",
        )
        if not name:
            return
        try:
            rows = export_csv(Path(name), self.document, series, selection)
        except (ExportError, OSError) as error:
            QMessageBox.critical(self, _TITLE, f"The file was not saved.\n\n{error}")
            return
        self.statusBar().showMessage(f"Saved {rows} rows to {name}", 10_000)

    def export_report(self) -> None:
        """Save what the graph and the tables show now."""
        document, series = self.document, self.graph.series
        if not document or not series:
            return
        shown = scope(self.graph.selection)
        report = Report(
            "Measurement report",
            facts=[("Log", information(document))],
            panels=self.graph.report_panels(),
            graph_notes=self.graph.report_notes(),
            tables=[
                (f"Statistics ({shown})", numeric_table(series, self.graph.selection)),
                (f"States ({shown})", states_table(series, self.graph.selection)),
                ("Calculated channels", calculations_table(series)),
                (self.events.title, events_table(self.events.shown)),
                ("Import messages", diagnostics_table(document)),
            ],
        )
        message = save_report(
            self,
            report,
            f"{len(series)} ticked channel(s), graphs as on the screen, tables for {shown}, "
            f"{len(self.events.shown)} event(s)",
            document.path.with_name(document.path.stem + "_report.pdf"),
            [document.path],
        )
        if message:
            self.statusBar().showMessage(message, 10_000)

    def _show_information(self, document: ImportDocument) -> None:
        while self.information.rowCount():
            self.information.removeRow(0)
        for name, value in information(document):
            self.information.addRow(name, plain_label(value))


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


def run(paths: Sequence[Path] = (), options: ImportOptions = ImportOptions()) -> int:
    application = QApplication.instance() or QApplication(sys.argv[:1])
    application.setApplicationName(_TITLE)
    application.setApplicationVersion(__version__)
    application.setWindowIcon(QIcon(str(_ICON)))
    sys.excepthook = _show_unexpected_error
    window = MainWindow()
    window.show()
    if paths:
        window.open_paths(paths, options)
    return application.exec()
