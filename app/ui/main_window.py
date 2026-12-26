"""Main window: open a log, inspect its channels, draw and measure them."""

from __future__ import annotations

import sys
import traceback
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from uuid import uuid4

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QKeySequence,
)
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

from app import __version__, recent
from app.analysis.comparison import Recording
from app.analysis.events import Event, EventKind, marker_events
from app.core.models import ImportDocument
from app.export.csv_export import ExportError, export_csv, export_events
from app.ui.calculation_dialog import CalculationDialog
from app.ui.channel_explorer import ChannelChoice, ChannelExplorer, ChannelPanel, plain_label
from app.ui.comparison_window import MAX_LOGS, ComparisonWindow, comparable
from app.ui.events_panel import EventsPanel, FindEventsDialog, events_table
from app.ui.graph_view import GraphView
from app.ui.import_preview import ImportOptions, ImportPreview, read_log
from app.ui.import_several import Accepted, ImportSeveral
from app.ui.log_information import information, scope
from app.ui.measurements import numeric_table, states_table
from app.ui.pdf_report import Report, calculations_table, save_report
from app.ui.picture import save_picture
from app.ui.profile_dialog import ProfileDialog
from app.ui.tables import TableView, diagnostics_table
from app.workfile import (
    SUFFIX,
    ComparisonWork,
    LogWork,
    OpenedLog,
    SavedCalculation,
    SavedLog,
    Work,
    WorkFileError,
    is_same_log,
    make_work,
    possible_places,
    read_work,
    restore,
    saved_axis,
    saved_events,
    write_work,
)

_TITLE = "Universal VCDS"
# Where a standard VCDS installation saves its logs.
_VCDS_LOGS = Path("C:/Ross-Tech/VCDS/Logs")
_ICON = Path(__file__).with_name("icon.ico")
_GUIDE = Path(__file__).parents[2] / "docs" / "user_guide.md"
_ROOT = _GUIDE.parents[1]
# build.py puts the full set into the program. The source code has only the texts it needs to add.
_LICENCES = _ROOT / ("licenses" if getattr(sys, "frozen", False) else "release/licenses")
# More lines than this could make a message higher than the screen.
_MAX_LISTED = 12
# How many of the files that were opened last fit on the first page, and how wide a name or folder is.
_RECENT_ON_PAGE = 5
_RECENT_WIDTH = 320
_showing_error = False


@dataclass(eq=False)
class _OpenLog:
    document: ImportDocument
    options: ImportOptions
    # What was done with the log when it was last shown. None if it has not been shown.
    work: LogWork | None = None
    # True while a comment exists only in the program's memory.
    unsaved: bool = False


@dataclass(eq=False)
class _Comparison:
    logs: list[OpenedLog]
    # None once the user has closed it. The work stays, so that it can be continued.
    window: ComparisonWindow | None = None
    work: ComparisonWork | None = None

    def update(self) -> ComparisonWork:
        if self.window:
            self.work = self.window.work()
        return self.work


class _Cancelled(Exception):
    pass


class MainWindow(QMainWindow):
    # Files to open once the click or drop is over, because opening may ask questions.
    _chosen = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        # Every open log. One of them is shown.
        self._logs: list[_OpenLog] = []
        self._shown = 0
        self._comparisons: list[_Comparison] = []
        self._work_path: Path | None = None
        # A work file that was not restored completely, so it must not be replaced by accident.
        self._incomplete: Path | None = None
        # The laborious part of the work as it is in the work file.
        self._saved: tuple = ()
        self._folder = _VCDS_LOGS if _VCDS_LOGS.is_dir() else Path.home()
        self.setWindowTitle(_TITLE)
        self.resize(1400, 860)
        self.setAcceptDrops(True)
        self._chosen.connect(self._open_chosen, Qt.ConnectionType.QueuedConnection)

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
        self._show_recent()
        self._refresh_actions()

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        self.open_action = file_menu.addAction("&Open logs...", self.choose_files)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.recent_menu = file_menu.addMenu("Open &recent")
        self.recent_menu.triggered.connect(self._recent_chosen)
        # Another window of the program may have changed the list.
        file_menu.aboutToShow.connect(self._show_recent)
        file_menu.addSeparator()
        self.open_work_action = file_menu.addAction("Open &work...", self.choose_work)
        self.open_work_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.save_action = file_menu.addAction("&Save work", self.save_work)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_as_action = file_menu.addAction("Save work &as...", self.save_work_as)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        file_menu.addSeparator()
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
        self.picture_action = export_menu.addAction("&Graph as picture...", self.export_picture)
        self.picture_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        help_menu = self.menuBar().addMenu("&Help")
        guide_action = help_menu.addAction("&User guide", self.show_guide)
        guide_action.setShortcut(QKeySequence.StandardKey.HelpContents)
        help_menu.addAction("&Licences", self.show_licences)
        help_menu.addAction("&About", self.show_about)

    def _start_page(self) -> QWidget:
        page = QWidget()
        text = QLabel(
            "Open a VCDS log to see its channels, or several to compare them. You can also drag "
            "them here. Logs are only read, never changed."
        )
        button = QPushButton("Open logs...")
        button.clicked.connect(self.choose_files)
        work_button = QPushButton("Continue saved work...")
        work_button.clicked.connect(self.choose_work)
        layout = QVBoxLayout(page)
        layout.addStretch()
        layout.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(work_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.recent_list = QVBoxLayout()
        layout.addSpacing(16)
        layout.addLayout(self.recent_list)
        layout.addStretch()
        return page

    # Files opened last

    def _show_recent(self) -> None:
        """Show the list in the menu and on the first page."""
        self._recent = entries = recent.recent()
        for action in self.recent_menu.actions():
            # Not deleted at once, because it may be the one that was just chosen.
            self.recent_menu.removeAction(action)
            action.deleteLater()
        self.recent_menu.setEnabled(bool(entries))
        while item := self.recent_list.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        if entries:
            title = QLabel("Opened last:")
            self.recent_list.addWidget(title, alignment=Qt.AlignmentFlag.AlignHCenter)
        for number, entry in enumerate(entries, start=1):
            text = self._recent_text(entry)
            action = self.recent_menu.addAction(f"&{number}  {text}")
            action.setData(number)
            if number <= _RECENT_ON_PAGE:
                button = QPushButton(text)
                button.setFlat(True)
                button.setToolTip("\n".join(map(str, entry)))
                # A lambda with `self` in it would keep the window alive, and deleting the button
                # would then delete the window in the middle of it.
                button.clicked.connect(action.trigger)
                self.recent_list.addWidget(button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.recent_menu.addSeparator()
        self.recent_menu.addAction("&Clear list")

    def _recent_chosen(self, action: QAction) -> None:
        if number := action.data():
            self._chosen.emit(self._recent[number - 1])
        else:
            self._forget_recent()

    def _recent_text(self, entry: recent.Entry) -> str:
        name, folder = (
            self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, _RECENT_WIDTH)
            for text in (entry[0].name, str(entry[0].parent))
        )
        more = f" and {len(entry) - 1} more" if len(entry) > 1 else ""
        text = f"{name}{more}  ({folder})"
        # A single & would mark a shortcut key.
        return text.replace("&", "&&")

    def _remember(self, paths: Sequence[Path]) -> None:
        recent.remember(paths)
        self._show_recent()

    def _forget_recent(self) -> None:
        try:
            recent.forget_all()
        except OSError as error:
            self._say(f"The list was not cleared.\n\n{error}")
        self._show_recent()

    # Files dragged to the window

    @staticmethod
    def _dropped(data: QMimeData) -> list[Path]:
        return [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        # Only copying is offered: after a move, Windows would delete the original log.
        if (
            self._dropped(event.mimeData())
            and event.possibleActions() & Qt.DropAction.CopyAction
            and not QApplication.activeModalWidget()
        ):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = sorted(self._dropped(event.mimeData()), key=lambda p: p.name.casefold())
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        # The folder window waits until this returns.
        self._chosen.emit(paths)

    def _open_chosen(self, paths: Sequence[Path]) -> None:
        self.activateWindow()
        self.open_paths(paths)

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
        log = self._logs[self._shown]
        accepted = self._preview(log.document.path, log.options)
        if not accepted:
            return
        document, options = accepted
        if options == log.options and document.sha256 == log.document.sha256:
            return
        if not self._may_discard():
            return
        self._keep_shown()
        if any(log.work.effort):
            # The notes and calculations of this log are now only in the work file.
            self._incomplete, self._work_path = self._work_path or self._incomplete, None
        self._logs[self._shown] = _OpenLog(document, options)
        self._show_log(self._shown)

    def open_paths(self, paths: Sequence[Path], options: ImportOptions = ImportOptions()) -> None:
        """Check the files and show them if the user accepts. A cancel keeps the current logs."""
        if len(paths) == 1 and paths[0].suffix.lower() == SUFFIX:
            self.open_work(paths[0])
            return
        if any(p.suffix.lower() == SUFFIX for p in paths):
            self._say("Open a saved work alone, without other files.")
            return
        accepted = self._check(paths, MAX_LOGS, options)
        if not accepted or not self._may_discard():
            return
        self._start([_OpenLog(*log) for log in accepted])
        self._remember([document.path for document, _ in accepted])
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
            self._compare([self._shown_log, *accepted])

    def compare_open_logs(self) -> None:
        """Compare the shown log, as log 1, with the other open ones."""
        others = [(o.document, o.options) for i, o in enumerate(self._logs) if i != self._shown]
        self._compare([self._shown_log, *others])

    @property
    def _shown_log(self) -> OpenedLog:
        log = self._logs[self._shown]
        return log.document, log.options

    def _compare(self, logs: list[OpenedLog]) -> None:
        for document, _ in logs:
            if not comparable(document):
                QMessageBox.information(
                    self, _TITLE, f"{document.filename} has no measurements to compare."
                )
                return
        wanted = [(d.sha256, o) for d, o in logs]
        # A comparison of the same logs continues where the user closed it.
        comparison = next(
            (
                c
                for c in self._comparisons
                if c.window is None and [(d.sha256, o) for d, o in c.logs] == wanted
            ),
            None,
        )
        if comparison is None:
            comparison = _Comparison(logs)
            self._comparisons.append(comparison)
        problems = self._open_comparison(comparison, frozenset(self.graph.ticked_ids))
        if problems:
            self._say("Some of the earlier comparison could not be restored.", problems)

    def _open_comparison(
        self, comparison: _Comparison, ticked: frozenset[str] = frozenset()
    ) -> list[str]:
        """Show the window and return what could not be restored."""
        window = ComparisonWindow([d for d, _ in comparison.logs], ticked, self)
        problems = window.restore(comparison.work) if comparison.work else []
        comparison.window = window

        def closed() -> None:
            comparison.update()
            comparison.window = None

        window.closed.connect(closed)
        window.save_requested.connect(self.save_work)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.show()
        return problems

    # Open logs

    @property
    def document(self) -> ImportDocument | None:
        """The shown log."""
        return self._logs[self._shown].document if self._logs else None

    def show_document(
        self, document: ImportDocument, options: ImportOptions = ImportOptions()
    ) -> None:
        """Close the open logs and show this one."""
        self._start([_OpenLog(document, options)])

    def _start(self, logs: list[_OpenLog], shown: int = 0) -> None:
        """Replace the open logs. Earlier comparisons stay on the screen but not in the work."""
        for comparison in self._comparisons:
            if comparison.window:
                comparison.window.save_action.setEnabled(False)
        self._comparisons = []
        self._work_path = self._incomplete = None
        self._logs = logs
        if logs:
            self._show_log(shown)

    def _keep_shown(self) -> None:
        """Remember what has been done with the shown log."""
        log = self._logs[self._shown]
        log.unsaved = self.events.unsaved
        log.work = LogWork(
            tuple(
                SavedCalculation(c.channel.id, c.segment.id, c.channel.derivation.recipe)
                for c in self.explorer.channels()
                if c.channel.derivation
            ),
            saved_events(self.events.events),
            tuple(c.channel.id for c in self.explorer.ticked_channels()),
            tuple(self.graph.colours.items()),
            saved_axis(self.graph.timeline),
            self.graph.selection,
            self.graph.view,
            tuple(self.graph.own_colours.items()),
        )

    def _log_chosen(self, index: int) -> None:
        if index != self._shown:
            self._keep_shown()
            self._show_log(index)

    def _show_log(self, index: int) -> None:
        self._shown = index
        log = self._logs[index]
        document = log.document
        self.log_box.clear()
        self.log_box.addItems([o.document.filename for o in self._logs])
        self.log_box.setCurrentIndex(index)
        self.log_box.setVisible(len(self._logs) > 1)
        self._show_title()
        self._show_information(document)
        self.panel.clear()
        self.graph.show_document(document)
        self.explorer.show_document(document)
        if log.work is None:
            self.events.reset(marker_events(document))
        else:
            restored = restore(document, log.work)
            added = [ChannelChoice(*place) for place in restored.calculated]
            self.explorer.show_only(set(log.work.ticked), added)
            self.events.reset(restored.events)
            self.graph.restore(log.work)
        self.events.unsaved = log.unsaved

        messages = diagnostics_table(document)
        self.messages.show_table(messages)
        self.tabs.setTabText(self.tabs.indexOf(self.messages), f"Messages ({len(messages.rows)})")
        self.pages.setCurrentWidget(self.workspace)
        # The arrow keys then move along the graph at once.
        self.graph.setFocus()
        self._refresh_actions()

    def _show_title(self) -> None:
        parts = [_TITLE]
        if self.document:
            work = f" ({self._work_path.name})" if self._work_path else ""
            parts.insert(0, self.document.filename + work)
        self.setWindowTitle(" - ".join(parts))

    def close_log(self) -> None:
        if not self._may_discard():
            return
        self._start([])
        self._show_title()
        self.explorer.clear()
        self.graph.clear()
        self.events.reset()
        self.panel.clear()
        self.pages.setCurrentIndex(0)
        self._refresh_actions()

    # Work files

    def save_work(self) -> bool:
        """Save to the open work file, or ask for a name if there is none."""
        if not self.document:
            return False
        return self._write_work(self._work_path) if self._work_path else self.save_work_as()

    def save_work_as(self) -> bool:
        if not self.document:
            return False
        first = self._logs[0].document.path
        suggestion = self._work_path or first.with_name(first.stem + SUFFIX)
        if self._incomplete:
            suggestion = self._incomplete.with_name(f"{self._incomplete.stem}_2{SUFFIX}")
        name, _ = QFileDialog.getSaveFileName(
            self._front(), "Save work", str(suggestion), f"Universal VCDS work (*{SUFFIX})"
        )
        if not name:
            return False
        target = Path(name)
        if target.suffix.lower() != SUFFIX:
            # The file dialog has asked about replacing only the name that was typed.
            target = target.with_name(target.name + SUFFIX)
            if target.exists():
                self._say(f"{target.name} already exists. The work was not saved.")
                return False
        return self._write_work(target)

    def _write_work(self, target: Path) -> bool:
        self._keep_shown()
        work = make_work(
            target.parent,
            [((log.document, log.options), log.work) for log in self._logs],
            self._shown,
            [(c.logs, c.window is not None, c.update()) for c in self._comparisons],
        )
        try:
            write_work(target, work)
        except (WorkFileError, OSError) as error:
            self._say(f"The work was not saved.\n\n{error}", icon=QMessageBox.Icon.Critical)
            return False
        for log in self._logs:
            log.unsaved = False
        self.events.unsaved = False
        self._work_path, self._incomplete = target, None
        self._saved = self._effort()
        self._show_title()
        self._remember([target])
        for window in (self, *(c.window for c in self._comparisons if c.window)):
            window.statusBar().showMessage(f"Saved the work to {target}", 10_000)
        return True

    def _effort(self) -> tuple:
        """What would be laborious to do again. What is ticked or zoomed is not."""
        self._keep_shown()
        nothing = LogWork()
        return (
            *((log.work or nothing).effort for log in self._logs),
            *(c.update().effort for c in self._comparisons),
        )

    def choose_work(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self, "Open work", str(self._folder), f"Universal VCDS work (*{SUFFIX})"
        )
        if name:
            self.open_work(Path(name))

    def open_work(self, path: Path) -> None:
        """Open the logs of a work file and continue where it was saved."""
        if not self._may_discard():
            return
        try:
            work = read_work(path)
        except (WorkFileError, OSError) as error:
            self._say(f"The work cannot be opened.\n\n{error}", icon=QMessageBox.Icon.Critical)
            return
        problems: list[str] = []
        try:
            found = self._find_logs(work, path.absolute().parent, problems)
        except _Cancelled:
            return
        opened = [(o, _OpenLog(*found[o.log], o.work)) for o in work.open if o.log in found]
        if not opened:
            self._say("The work was not opened, because none of its logs is available.", problems)
            return
        self._folder = path.parent
        for saved, log in opened:
            if saved.work:
                problems += [
                    f"{log.document.filename}: {p}"
                    for p in restore(log.document, saved.work).problems
                ]
        # Another log is shown if the one that was shown is left out.
        self._remember([path])
        shown = next((i for i, (o, _) in enumerate(opened) if o is work.open[work.shown]), 0)
        self._start([log for _, log in opened], shown)
        for saved in work.comparisons:
            if not all(i in found for i in saved.logs):
                names = ", ".join(work.logs[i].name for i in saved.logs)
                problems.append(f"The comparison of {names} was left out")
                continue
            comparison = _Comparison([found[i] for i in saved.logs], work=saved.work)
            self._comparisons.append(comparison)
            if saved.is_open:
                problems += [f"Comparison: {p}" for p in self._open_comparison(comparison)]
        if problems:
            self._incomplete = path
            self._say(
                f"The work was opened, but not completely. {path.name} has not been changed. "
                "To keep it as it is, save the work under another name.",
                problems,
            )
        else:
            self._work_path = path
        self._saved = self._effort()
        self._show_title()

    def _find_logs(self, work: Work, folder: Path, problems: list[str]) -> dict[int, OpenedLog]:
        """The unchanged logs by their number. Adds to `problems` those that are left out."""
        found: dict[int, OpenedLog] = {}
        folders: list[Path] = []
        for number, saved in enumerate(work.logs):
            places = possible_places(saved, folder, folders)
            path = next((p for p in places if is_same_log(saved, p)), None)
            if path is None:
                path = self._locate(saved, any(p.is_file() for p in places))
                if path is None:
                    problems.append(f"{saved.name} was left out")
                    continue
                folders.append(path.parent)
            try:
                document = read_log(path, saved.options)
            except OSError as error:
                problems.append(f"{saved.name} cannot be read: {error}")
                continue
            if document.sha256 != saved.sha256 or document.needs_decision or not document.channels:
                problems.append(f"{saved.name} can no longer be read in the same way")
                continue
            found[number] = (document, saved.options)
        return found

    def _locate(self, log: SavedLog, changed: bool) -> Path | None:
        """Ask where a log is now. None leaves it out."""
        why = (
            "has changed since the work was saved, so the notes may no longer be in the right places."
            if changed
            else "is not where it was when the work was saved."
        )
        while True:
            box = QMessageBox(QMessageBox.Icon.Question, _TITLE, "", parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(f"{log.name} {why}\n\n{log.path}")
            find = box.addButton("Find the log...", QMessageBox.ButtonRole.AcceptRole)
            leave = box.addButton("Leave it out", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            answer = box.clickedButton()
            box.deleteLater()
            if answer is leave:
                return None
            if answer is not find:
                raise _Cancelled
            name, _ = QFileDialog.getOpenFileName(
                self, f"Find {log.name}", str(self._folder), "CSV logs (*.csv);;All files (*)"
            )
            if name:
                self._folder = Path(name).parent
                if is_same_log(log, Path(name)):
                    return Path(name)
                why = f"is not the same as {Path(name).name}, which has different contents."

    def _front(self) -> QWidget:
        """The window that a question belongs to: the comparison, if it asked for saving."""
        active = QApplication.activeWindow()
        return active if isinstance(active, ComparisonWindow) else self

    def _say(
        self,
        text: str,
        details: Sequence[str] = (),
        icon: QMessageBox.Icon = QMessageBox.Icon.Information,
    ) -> None:
        shown = list(details[:_MAX_LISTED])
        if more := len(details) - len(shown):
            shown.append(f"and {more} more")
        box = QMessageBox(icon, _TITLE, "", parent=self._front())
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("\n".join([text, *([""] if shown else []), *(f"- {d}" for d in shown)]))
        box.exec()
        box.deleteLater()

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
        self.save_action.setEnabled(self.document is not None)
        self.save_as_action.setEnabled(self.document is not None)
        self.settings_action.setEnabled(self.document is not None)
        self.close_action.setEnabled(self.document is not None)
        self.export_action.setEnabled(bool(self.graph.series))
        self.report_action.setEnabled(bool(self.graph.series))
        self.picture_action.setEnabled(bool(self.graph.panels))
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

    @staticmethod
    def _new_id() -> str:
        """Never used before, not even in a saved work."""
        return f"calculated-{uuid4().hex[:12]}"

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
                    shown.add(place.channel.id)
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

    def _may_discard(self) -> bool:
        """Offer to save work that would otherwise be lost. False cancels the action."""
        if not self._logs:
            return True
        if self._work_path:
            if self._effort() == self._saved:
                return True
            text = f"Save the changes to {self._work_path.name} first?"
        else:
            self._keep_shown()
            if not any(log.unsaved for log in self._logs):
                return True
            text = "Your notes and comments have not been saved. Save your work first?"
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, _TITLE, text, buttons.Save | buttons.Discard | buttons.Cancel
        )
        return self.save_work() if answer == buttons.Save else answer == buttons.Discard

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._may_discard():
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

    def export_picture(self) -> None:
        """Save the graphs as they are shown now."""
        if not self.document or not self.graph.panels:
            return
        path = self.document.path
        message = save_picture(
            self,
            self.graph,
            Recording(self.document, self.graph.timeline.segment).title,
            path.with_name(path.stem + "_graph.png"),
            [path],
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
