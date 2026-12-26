"""Window that compares the channels of several recordings."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.analysis.calculations import Alignment, CalculationError
from app.analysis.comparison import (
    MAX_LOGS,
    Candidate,
    Match,
    Recording,
    aligned_series,
    candidates,
    difference,
    matching_start,
)
from app.analysis.graph_data import Series, Timeline, build_series, clock_of
from app.core.models import Channel, ImportDocument, MeasurementStream
from app.ui.channel_explorer import plain_label
from app.ui.measurements import number, numeric_table, states_table
from app.ui.log_information import information, scope
from app.ui.number_box import NumberBox
from app.ui.pdf_report import Report, calculations_table, save_report
from app.ui.picture import save_picture
from app.ui.plot_area import Panel, PlotArea, Theme
from app.ui.tables import TableData, TableView
from app.workfile import ComparisonWork, SavedMatch

_ALIGNMENTS = {
    Alignment.NEAREST: "nearest sample",
    Alignment.LINEAR: "interpolated between samples",
}


class ComparisonView(PlotArea):
    """Each compared channel has a panel of its own. Log 1 decides the X axis."""

    hint = "Tick channels in the list on the left to compare them."

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Comparison graph", parent)
        self._recordings: tuple[Recording, ...] = ()
        self._matches: list[Match] = []
        self._drawn: list[Match] = []
        self._shifts: tuple[float, ...] = ()
        self._alignment: Alignment | None = None
        self._separate = False
        # For each match: one item per log, and the differences from log 1 by log.
        self._groups: list[tuple[list[Series | None], dict[int, Series]]] = []
        self._failures: list[str] = []
        # How each difference was calculated.
        self.methods: list[str] = []
        self._rebuild()

    def show_matches(
        self,
        recordings: tuple[Recording, ...],
        matches: list[Match],
        shifts: tuple[float, ...],
        alignment: Alignment | None,
        separate: bool,
    ) -> None:
        """Without an `alignment` no difference is calculated."""
        keep = recordings == self._recordings
        if not keep:
            self.selection = self.cursor_x = None
        self._recordings, self._matches, self._shifts = recordings, matches, shifts
        self._alignment, self._separate = alignment, separate
        self._rebuild(keep_view=keep)

    def _make_series(self) -> list[Series]:
        self._groups, self.methods, self._failures = [], [], []
        # Seconds of different kinds of clocks cannot share an axis.
        clock = clock_of(self._matches[0].places[0][0]) if self._matches else None
        self._drawn = [m for m in self._matches if clock_of(m.places[0][0]) == clock]
        for index, match in enumerate(self._drawn):
            logs = aligned_series(self._recordings, match, self._shifts)
            self._groups.append((logs, self._differences(index, logs)))
        return [
            s
            for logs, differences in self._groups
            for s in (*logs, *differences.values())
            if s is not None
        ]

    def _differences(self, index: int, logs: list[Series | None]) -> dict[int, Series]:
        one, found = logs[0], {}
        if not self._alignment or not one.is_numeric:
            return found
        label = one.name.removeprefix(one.prefix)
        for log, other in enumerate(logs[1:], start=1):
            if other is None or not other.is_numeric:
                continue
            key = f"difference{index}_{log}"
            try:
                result = difference(one, other, self._shifts[log], self._alignment, key)
                made = result.channel.derivation
                self.methods.append(" ".join([f"{label}:", made.method, *made.notes]))
                found[log] = result
            except CalculationError as error:
                self._failures.append(f"{label}: No difference: {error}")
        return found

    def _make_panels(self, theme: Theme) -> list[Panel]:
        panels = []

        def coloured(log: int, series: Series) -> tuple[Series, str]:
            # Colours follow the log, so that a log looks the same in every panel.
            return series, self._colour_of(series, theme.colours[log], theme)

        for logs, differences in self._groups:
            members = [coloured(i, s) for i, s in enumerate(logs) if s is not None and s.drawing]
            numeric = [m for m in members if m[0].is_numeric]
            if numeric and not self._separate:
                panels.append(Panel(numeric, theme))
                members = [m for m in members if not m[0].is_numeric]
            own = [(m, Panel([m], theme)) for m in members]
            if numeric and self._separate:
                values = np.concatenate([s.numbers for s, _ in numeric])
                for (series, _), panel in own:
                    if series.is_numeric:
                        panel.fix_y(float(np.nanmin(values)), float(np.nanmax(values)))
            panels += [panel for _, panel in own]
            if differences:
                panels.append(Panel([coloured(i, s) for i, s in differences.items()], theme))
        return panels

    def _colour_key(self, series: Series) -> int | None:
        """The position of the log. A difference has the colour of the other log."""
        places = (
            log
            for logs, differences in self._groups
            for log, item in (*enumerate(logs), *differences.items())
            if item is series
        )
        return next(places, None)

    def _colour_name(self, series: Series) -> str:
        log = self._colour_key(series)
        return f"Log {log + 1}: {self._recordings[log].document.filename}"

    def _x_label(self) -> str:
        timeline = self._groups[0][0][0].timeline
        label = f"{timeline.label} of log 1"
        if moved := self._moved():
            label += f", {moved[0]}" if len(moved) == 1 else ", other logs moved"
        return label

    def _moved(self) -> list[str]:
        unit = self._groups[0][0][0].timeline.clock[1]
        return [
            f"log {log} moved by {number(shift)} {unit}"
            for log, shift in enumerate(self._shifts, start=1)
            if shift
        ]

    def _notes(self) -> list[str]:
        notes = super()._notes()
        if left_out := len(self._matches) - len(self._drawn):
            notes.append(f"{left_out} ticked channel(s) use another kind of clock.")
        if self._groups:
            if len(moved := self._moved()) > 1:
                text = ", ".join(moved)
                notes.append(f"{text[0].upper()}{text[1:]}.")
            apart = []
            for log in range(1, len(self._recordings)):
                both = [(g[0], g[log]) for g, _ in self._groups if g[log] is not None]
                if both and not any(_overlap(one, other) for one, other in both):
                    apart.append(f"log {log + 1}")
            if apart:
                notes.append(
                    f"Log 1 and {', '.join(apart)} do not overlap in time. "
                    "Move the logs or choose Match starts."
                )
        return notes + self._failures + self.methods


def _overlap(one: Series, two: Series) -> bool:
    if np.isnan(one.x).all() or np.isnan(two.x).all():
        return False
    return bool(
        np.nanmin(one.x) <= np.nanmax(two.x) and np.nanmin(two.x) <= np.nanmax(one.x)
    )


class _ChoiceBox(QComboBox):
    def wheelEvent(self, event) -> None:
        """Scrolling the list must not change which channels are compared."""
        event.ignore()


@dataclass(frozen=True, eq=False)
class _Row:
    """A channel of log 1. The lists have one item for each of the other logs."""

    item: QTreeWidgetItem
    first: tuple[MeasurementStream, Channel]
    boxes: list[QComboBox]
    found: list[list[Candidate]]

    def chosen(self, position: int) -> Candidate | None:
        index = self.boxes[position].currentIndex()
        return self.found[position][index - 1] if index > 0 else None

    @property
    def is_used(self) -> bool:
        return any(box.currentIndex() > 0 for box in self.boxes)

    @property
    def is_ticked(self) -> bool:
        return self.is_used and self.item.checkState(0) is Qt.CheckState.Checked


class MatchList(QTreeWidget):
    """The channels of log 1, and what each is compared with in the other logs."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName("Compared channels")
        self.setRootIsDecorated(False)
        self.itemChanged.connect(lambda _item, column: column == 0 and self.changed.emit())
        self._rows: list[_Row] = []

    def show_recordings(
        self, recordings: Sequence[Recording], wanted: frozenset[str] = frozenset()
    ) -> None:
        """Tick the `wanted` channels of log 1 that have a certain match."""
        first, *others = recordings
        self.blockSignals(True)
        self.clear()
        self._rows = []
        names = [f"Log {n}" for n in range(1, len(recordings) + 1)]
        self.setHeaderLabels([names[0], "Unit", *names[1:], "Match"])
        for stream, channel in first.channels():
            item = QTreeWidgetItem(
                self, [_name(first, stream, channel), channel.original_unit or ""]
            )
            item.setToolTip(0, item.text(0))
            row = _Row(item, (stream, channel), [], [])
            for position, other in enumerate(others):
                found = candidates(first, stream, channel, other)
                box = _ChoiceBox()
                box.setAccessibleName(f"{names[position + 1]} channel for {item.text(0)}")
                box.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
                )
                box.setMinimumContentsLength(14)
                box.addItem("Choose..." if found else "None fits")
                for candidate in found:
                    box.addItem(_name(other, candidate.stream, candidate.channel))
                box.setEnabled(bool(found))
                if found and found[0].certain:
                    box.setCurrentIndex(1)
                box.activated.connect(lambda index, row=row: self._chosen(row, index > 0))
                self.setItemWidget(item, position + 2, box)
                row.boxes.append(box)
                row.found.append(found)
            self._rows.append(row)
            tick = row.is_used and channel.id in wanted
            item.setCheckState(0, Qt.CheckState.Checked if tick else Qt.CheckState.Unchecked)
            self._show_match(row)
        if not self.matches():
            # Start with the first channel that is in as many logs as possible.
            best = max(self._rows, key=lambda r: sum(b.currentIndex() > 0 for b in r.boxes))
            if best.is_used:
                best.item.setCheckState(0, Qt.CheckState.Checked)
        for column, width in enumerate((160, 50, *[160] * len(others))):
            self.setColumnWidth(column, width)
        self.blockSignals(False)
        self.changed.emit()

    def _chosen(self, row: _Row, added: bool) -> None:
        """Choosing a channel confirms the match, so it is compared at once."""
        self.blockSignals(True)
        on = added or row.is_ticked
        self._show_match(row)
        row.item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.blockSignals(False)
        self.changed.emit()

    def _show_match(self, row: _Row) -> None:
        logs: dict[str, list[str]] = {}
        for position, found in enumerate(row.found):
            if candidate := row.chosen(position):
                text = candidate.reason or "Only the unit is the same"
                if not candidate.certain:
                    text = f"Chosen by you. {text}"
            elif found and found[0].reason:
                text = f"Please choose. {found[0].reason}"
            else:
                text = "Please choose" if found else "No channel with the same unit and clock"
            logs.setdefault(text, []).append(f"Log {position + 2}")
        if len(logs) == 1:
            [text] = logs
        else:
            text = "; ".join(f"{', '.join(names)}: {reason}" for reason, names in logs.items())
        item = row.item
        column = len(row.boxes) + 2
        item.setText(column, text)
        item.setToolTip(column, text)
        flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable
        item.setFlags(flags if row.is_used else flags & ~Qt.ItemFlag.ItemIsUserCheckable)

    def matches(self) -> list[Match]:
        return [
            Match(
                (
                    row.first,
                    *(
                        (c.stream, c.channel) if (c := row.chosen(i)) else None
                        for i in range(len(row.boxes))
                    ),
                )
            )
            for row in self._rows
            if row.is_ticked
        ]

    def saved(self) -> tuple[SavedMatch, ...]:
        return tuple(
            SavedMatch(
                row.first[1].id,
                tuple(
                    c.channel.id if (c := row.chosen(i)) else None for i in range(len(row.boxes))
                ),
                row.is_ticked,
            )
            for row in self._rows
        )

    def restore(self, matches: Sequence[SavedMatch], wanted: frozenset[str]) -> list[str]:
        """Choose the saved channels again and return what is missing.

        Channels in `wanted` are ticked too, if they are compared with something.
        """
        problems = []
        rows = {row.first[1].id: row for row in self._rows}
        self.blockSignals(True)
        for match in matches:
            if (row := rows.get(match.channel)) is None:
                problems.append("A compared channel of log 1 is missing")
                continue
            for box, found, chosen in zip(row.boxes, row.found, match.chosen, strict=True):
                ids = [None, *(c.channel.id for c in found)]
                if chosen not in ids:
                    problems.append(f"A channel compared with {row.item.text(0)} is missing")
                box.setCurrentIndex(ids.index(chosen) if chosen in ids else 0)
            self._show_match(row)
            on = row.is_used and (match.ticked or match.channel in wanted)
            row.item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.blockSignals(False)
        return problems

    def table(self) -> TableData:
        """The compared channels and why they belong together."""
        last = self.columnCount() - 1
        rows = [
            (
                row.item.text(0),
                row.item.text(1),
                *(b.currentText() if b.currentIndex() > 0 else "-" for b in row.boxes),
                row.item.text(last),
            )
            for row in self._rows
            if row.is_ticked
        ]
        header = self.headerItem()
        return TableData(tuple(header.text(i) for i in range(last + 1)), rows)


def _name(recording: Recording, stream, channel) -> str:
    return build_series(Timeline(recording.segment, None), stream, channel).name


class ComparisonWindow(QMainWindow):
    save_requested = Signal()
    closed = Signal()

    def __init__(
        self,
        documents: Sequence[ImportDocument],
        ticked: frozenset[str] = frozenset(),
        parent: QWidget | None = None,
    ) -> None:
        """`ticked` are ids of channels in the first document, which is log 1."""
        super().__init__(parent)
        if not 2 <= len(documents) <= MAX_LOGS:
            raise ValueError(f"cannot compare {len(documents)} logs")
        names = [d.filename for d in documents]
        self.setWindowTitle(
            f"Compare {names[0]} and {names[1]}" if len(names) == 2 else f"Compare {len(names)} logs"
        )
        self.resize(1300, 800)
        self._ticked = ticked
        self._shifts = [0.0] * len(documents)
        file_menu = self.menuBar().addMenu("&File")
        self.save_action = file_menu.addAction("&Save work", self.save_requested.emit)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        file_menu.addAction("&Close", self.close)
        export_menu = self.menuBar().addMenu("&Export")
        self.report_action = export_menu.addAction("&Report as PDF...", self.export_report)
        self.report_action.setShortcut(QKeySequence.StandardKey.Print)
        self.picture_action = export_menu.addAction("&Graph as picture...", self.export_picture)
        self.picture_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self.log_boxes: list[QComboBox] = []
        logs = QGroupBox("Logs")
        form = QFormLayout(logs)
        for number, document in enumerate(documents, start=1):
            box = _segments(f"Log {number}", document)
            # The parts of one file are compared with each other.
            earlier = sum(d.sha256 == document.sha256 for d in documents[: number - 1])
            box.setCurrentIndex(min(earlier, box.count() - 1))
            box.activated.connect(self._show_recordings)
            form.addRow(f"Log {number}:", box)
            self.log_boxes.append(box)
        self.facts = plain_label("")
        form.addRow(self.facts)

        self.matches = MatchList()
        self.view = ComparisonView()
        self.move_box = QComboBox()
        self.move_box.setAccessibleName("Log to move")
        self.move_box.addItems([f"log {n}" for n in range(2, len(documents) + 1)])
        self.shift_box = NumberBox("Move by")
        self.shift_box.setRange(-1e7, 1e7)
        self.starts_button = QPushButton("Match starts")
        self.difference_box = QCheckBox("Difference from log 1, using")
        self.alignment_box = QComboBox()
        self.alignment_box.setAccessibleName("Read the other logs from")
        for alignment, text in _ALIGNMENTS.items():
            self.alignment_box.addItem(text, alignment)
        self.alignment_box.setEnabled(False)
        self.separate_box = QCheckBox("Separate graphs")
        controls = QHBoxLayout()
        for item in (
            QLabel("Move"), self.move_box, QLabel("by:"), self.shift_box, self.starts_button,
            self.difference_box, self.alignment_box,
        ):
            controls.addWidget(item)
        controls.addStretch()
        self.view.bar.insertWidget(1, self.separate_box)

        self.statistics = TableView("Statistics")
        self.states = TableView("States", stretch=1)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.statistics, "Statistics")
        self.tabs.addTab(self.states, "States")

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(logs)
        left_layout.addWidget(self.matches, stretch=1)
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addLayout(controls)
        top_layout.addWidget(self.view, stretch=1)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(top)
        right.addWidget(self.tabs)
        right.setSizes([560, 180])
        right.setStretchFactor(0, 1)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([550, 750])
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)

        self.view.changed.connect(self._show_measurements)
        self.matches.changed.connect(self._show_matches)
        self.move_box.activated.connect(self._show_shift)
        self.shift_box.valueChanged.connect(self._move)
        self.starts_button.clicked.connect(self.match_starts)
        self.difference_box.toggled.connect(self.alignment_box.setEnabled)
        self.difference_box.toggled.connect(self._show_matches)
        self.alignment_box.activated.connect(self._show_matches)
        self.separate_box.toggled.connect(self._show_matches)
        self._show_recordings()
        # The arrow keys then move along the graph at once.
        self.view.setFocus()

    @property
    def recordings(self) -> tuple[Recording, ...]:
        return tuple(box.currentData() for box in self.log_boxes)

    def _show_recordings(self) -> None:
        self.facts.setText("\n".join(_facts(self.recordings)))
        # Moves that suited the previous recordings mean nothing for these.
        self._shifts = [0.0] * len(self.log_boxes)
        self._show_shift()
        self.matches.show_recordings(self.recordings, self._ticked)

    def work(self) -> ComparisonWork:
        """Everything that `restore` needs to show the comparison like this again."""
        return ComparisonWork(
            tuple(r.segment.id for r in self.recordings),
            self.matches.saved(),
            tuple(self._shifts),
            self.difference_box.isChecked(),
            self.alignment_box.currentData().name,
            self.separate_box.isChecked(),
            self.view.selection,
            self.view.view,
            tuple(sorted(self.view.own_colours.items())),
        )

    def restore(self, work: ComparisonWork) -> list[str]:
        """Continue a saved comparison of the same logs. Returns what could not be restored."""
        for box, segment in zip(self.log_boxes, work.segments, strict=True):
            ids = [box.itemData(i).segment.id for i in range(box.count())]
            if segment not in ids:
                return [f"Segment {segment} of {box.currentText()} is missing"]
            box.setCurrentIndex(ids.index(segment))
        controls = (self.difference_box, self.alignment_box, self.separate_box)
        for item in controls:
            item.blockSignals(True)
        self.difference_box.setChecked(work.difference)
        self.alignment_box.setEnabled(work.difference)
        names = [a.name for a in _ALIGNMENTS]
        self.alignment_box.setCurrentIndex(
            names.index(work.alignment) if work.alignment in names else 0
        )
        self.separate_box.setChecked(work.separate)
        for item in controls:
            item.blockSignals(False)
        self._show_recordings()
        problems = self.matches.restore(work.matches, self._ticked)
        self._shifts = list(work.shifts)
        self.view.own_colours = dict(work.own_colours)
        self._show_shift()
        self._show_matches()
        self.view.select(work.selection)
        self.view.show_view(work.view)
        return problems

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self.closed.emit()

    def _show_shift(self) -> None:
        self.shift_box.blockSignals(True)
        self.shift_box.setValue(self._shifts[self.move_box.currentIndex() + 1])
        self.shift_box.blockSignals(False)

    def _move(self, shift: float) -> None:
        self._shifts[self.move_box.currentIndex() + 1] = shift
        self._show_matches()

    def _show_matches(self) -> None:
        matches = self.matches.matches()
        self.starts_button.setEnabled(bool(matches))
        self.report_action.setEnabled(bool(matches))
        self.picture_action.setEnabled(bool(matches))
        if matches:
            unit = clock_of(matches[0].places[0][0])[1]
            self.shift_box.setSuffix(f" {unit}")
        self.view.show_matches(
            self.recordings,
            matches,
            tuple(self._shifts),
            self.alignment_box.currentData() if self.difference_box.isChecked() else None,
            self.separate_box.isChecked(),
        )

    def match_starts(self) -> None:
        if matches := self.matches.matches():
            for log in range(1, len(self._shifts)):
                self._shifts[log] = matching_start(matches, log)
            self._show_shift()
            self._show_matches()

    def _show_measurements(self) -> None:
        series, selection = self.view.series, self.view.selection
        shown = scope(selection, "whole logs")
        self.statistics.show_table(numeric_table(series, selection))
        self.states.show_table(states_table(series, selection))
        self.tabs.setTabText(0, f"Statistics ({shown})")
        self.tabs.setTabText(1, f"States ({shown})")

    def export_report(self) -> None:
        """Save the comparison as it is shown now."""
        series, selection = self.view.series, self.view.selection
        if not series:
            return
        recordings = self.recordings
        shown = scope(selection, "whole logs")
        report = Report(
            f"Comparison of {len(recordings)} logs",
            facts=[
                (
                    f"Log {n}, segment {r.segment.id}"
                    if len(r.document.segments) > 1
                    else f"Log {n}",
                    information(r.document),
                )
                for n, r in enumerate(recordings, start=1)
            ],
            panels=self.view.report_panels(),
            # The methods are in the table of calculated channels.
            graph_notes=[n for n in self.view.report_notes() if n not in self.view.methods],
            tables=[
                (f"Statistics ({shown})", numeric_table(series, selection)),
                (f"States ({shown})", states_table(series, selection)),
                ("Compared channels", self.matches.table()),
                ("Calculated channels", calculations_table(series)),
            ],
        )
        path = recordings[0].document.path
        message = save_report(
            self,
            report,
            f"{len(self.matches.matches())} compared channel(s), graphs as on the screen, "
            f"tables for {shown}",
            path.with_name(f"{path.stem}_comparison.pdf"),
            [r.document.path for r in recordings],
        )
        if message:
            self.statusBar().showMessage(message, 10_000)


    def export_picture(self) -> None:
        """Save the graphs as they are shown now."""
        if not self.view.panels:
            return
        path = self.recordings[0].document.path
        message = save_picture(
            self,
            self.view,
            "\n".join(f"Log {n}: {r.title}" for n, r in enumerate(self.recordings, start=1)),
            path.with_name(f"{path.stem}_comparison.png"),
            [r.document.path for r in self.recordings],
        )
        if message:
            self.statusBar().showMessage(message, 10_000)


def comparable(document: ImportDocument) -> bool:
    return bool(_recordings(document))


def _recordings(document: ImportDocument) -> list[Recording]:
    return [Recording(document, s) for s in document.segments if s.data_rows and s.channels]


def _segments(name: str, document: ImportDocument) -> QComboBox:
    box = QComboBox()
    box.setAccessibleName(name)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(20)
    recordings = _recordings(document)
    for recording in recordings:
        several = f", segment {recording.segment.id}" if len(recordings) > 1 else ""
        box.addItem(document.filename + several, recording)
    box.setToolTip(str(document.path))
    return box


def _facts(recordings: Sequence[Recording]) -> list[str]:
    facts = []
    seen: list[tuple[int, Recording]] = []
    for number, recording in enumerate(recordings, start=1):
        if when := recording.segment.context.recorded_at:
            facts.append(f"Log {number} recorded: {when}")
        if same := next((n for n, r in seen if r.is_same(recording)), None):
            facts.append(f"Log {number} is the same recording as log {same}.")
        seen.append((number, recording))
    units = list(dict.fromkeys(r.controller for r in recordings))
    if None in units:
        facts.append("The control unit is not known for every log, so confirm the channels.")
    elif len(units) > 1:
        facts.append(
            f"Different control units ({', '.join(units)}), so confirm the channels where the unit "
            "is not that of log 1."
        )
    else:
        facts.append(f"Same control unit: {units[0]}")
    return facts
