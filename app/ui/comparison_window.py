"""Window that compares the channels of two recordings."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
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
    Candidate,
    Pair,
    Recording,
    candidates,
    difference,
    matching_starts,
    paired_series,
)
from app.analysis.graph_data import Series, Timeline, build_series, clock_of
from app.core.models import ImportDocument
from app.ui.channel_explorer import plain_label
from app.ui.measurements import number, numeric_table, states_table
from app.ui.log_information import information, scope
from app.ui.number_box import NumberBox
from app.ui.pdf_report import Report, calculations_table, save_report
from app.ui.plot_area import Panel, PlotArea, Theme
from app.ui.tables import TableData, TableView

_ALIGNMENTS = {
    Alignment.NEAREST: "nearest sample",
    Alignment.LINEAR: "interpolated between samples",
}


class ComparisonView(PlotArea):
    """Each compared channel has a panel of its own. Log 1 decides the X axis."""

    hint = "Tick channels in the list on the left to compare them."

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Comparison graph", parent)
        self._recordings: tuple[Recording, Recording] | None = None
        self._pairs: list[Pair] = []
        self._drawn: list[Pair] = []
        self._shift = 0.0
        self._alignment: Alignment | None = None
        self._separate = False
        self._groups: list[tuple[Series, Series, Series | None]] = []
        self._failures: list[str] = []
        # How each difference was calculated.
        self.methods: list[str] = []
        self._rebuild()

    def show_pairs(
        self,
        recordings: tuple[Recording, Recording],
        pairs: list[Pair],
        shift: float,
        alignment: Alignment | None,
        separate: bool,
    ) -> None:
        """Without an `alignment` no difference is calculated."""
        if recordings != self._recordings:
            self.selection = self.cursor_x = None
        keep = recordings == self._recordings
        self._recordings, self._pairs, self._shift = recordings, pairs, shift
        self._alignment, self._separate = alignment, separate
        self._rebuild(keep_view=keep)

    def _make_series(self) -> list[Series]:
        self._groups, self.methods, self._failures = [], [], []
        # Seconds of different kinds of clocks cannot share an axis.
        clock = clock_of(self._pairs[0].first[0]) if self._pairs else None
        self._drawn = [p for p in self._pairs if clock_of(p.first[0]) == clock]
        for index, pair in enumerate(self._drawn):
            one, two = paired_series(*self._recordings, pair, self._shift)
            result = None
            label = one.name.removeprefix(one.prefix)
            if self._alignment and one.is_numeric and two.is_numeric:
                try:
                    result = difference(one, two, self._shift, self._alignment, f"difference{index}")
                    made = result.channel.derivation
                    self.methods.append(" ".join([f"{label}:", made.method, *made.notes]))
                except CalculationError as error:
                    self._failures.append(f"{label}: No difference: {error}")
            self._groups.append((one, two, result))
        return [s for group in self._groups for s in group if s is not None]

    def _make_panels(self, theme: Theme) -> list[Panel]:
        panels = []
        for one, two, result in self._groups:
            # Colours follow the log, so that log 1 looks the same in every panel.
            members = [(s, c) for s, c in zip((one, two), theme.colours) if s.drawing]
            if one.is_numeric and two.is_numeric and not self._separate:
                panels.append(Panel(members, theme))
            else:
                own = [Panel([member], theme) for member in members]
                if one.is_numeric and two.is_numeric:
                    values = np.concatenate([one.numbers, two.numbers])
                    for panel in own:
                        panel.fix_y(float(np.nanmin(values)), float(np.nanmax(values)))
                panels += own
            if result is not None:
                panels.append(Panel([(result, theme.colours[2])], theme))
        return panels

    def _x_label(self) -> str:
        timeline = self._groups[0][0].timeline
        label = f"{timeline.label} of log 1"
        if self._shift:
            label += f", log 2 moved by {number(self._shift)} {timeline.clock[1]}"
        return label

    def _notes(self) -> list[str]:
        notes = super()._notes()
        if left_out := len(self._pairs) - len(self._drawn):
            notes.append(f"{left_out} ticked channel(s) use another kind of clock.")
        if self._groups and not any(_overlap(one, two) for one, two, _ in self._groups):
            notes.append("The logs do not overlap in time. Move log 2 or choose Match starts.")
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


class PairList(QTreeWidget):
    """The channels of log 1, and what each is compared with in log 2."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName("Compared channels")
        self.setRootIsDecorated(False)
        self.setHeaderLabels(["Log 1", "Unit", "Log 2", "Match"])
        self.itemChanged.connect(lambda _item, column: column == 0 and self.changed.emit())
        self._rows: list[tuple[QTreeWidgetItem, tuple, QComboBox, list[Candidate]]] = []

    def show_recordings(
        self, first: Recording, second: Recording, wanted: frozenset[str] = frozenset()
    ) -> None:
        """Tick the `wanted` channels of log 1 that have a certain match."""
        self.blockSignals(True)
        self.clear()
        self._rows = []
        for stream, channel in first.channels():
            found = candidates(first, stream, channel, second)
            item = QTreeWidgetItem(
                self, [_name(first, stream, channel), channel.original_unit or ""]
            )
            item.setToolTip(0, item.text(0))
            box = _ChoiceBox()
            box.setAccessibleName(f"Log 2 channel for {item.text(0)}")
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(14)
            box.addItem("Choose..." if found else "None fits")
            for candidate in found:
                box.addItem(_name(second, candidate.stream, candidate.channel))
            box.setEnabled(bool(found))
            self.setItemWidget(item, 2, box)
            self._rows.append((item, (stream, channel), box, found))
            certain = bool(found) and found[0].certain
            if certain:
                box.setCurrentIndex(1)
            tick = certain and channel.id in wanted
            item.setCheckState(0, Qt.CheckState.Checked if tick else Qt.CheckState.Unchecked)
            self._show_match(len(self._rows) - 1)
            box.activated.connect(lambda _index, row=len(self._rows) - 1: self._chosen(row))
        if not self.pairs():
            certain = [i for i, _, _, found in self._rows if found and found[0].certain]
            if certain:
                certain[0].setCheckState(0, Qt.CheckState.Checked)
        for column, width in enumerate((160, 50, 160)):
            self.setColumnWidth(column, width)
        self.blockSignals(False)
        self.changed.emit()

    def _chosen(self, row: int) -> None:
        """Choosing a channel confirms the pair, so it is compared at once."""
        item, _, box, _ = self._rows[row]
        self.blockSignals(True)
        self._show_match(row)
        on = box.currentIndex() > 0
        item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.blockSignals(False)
        self.changed.emit()

    def _show_match(self, row: int) -> None:
        item, _, box, found = self._rows[row]
        index = box.currentIndex()
        if index > 0:
            candidate = found[index - 1]
            text = candidate.reason or "Only the unit is the same"
            if not candidate.certain:
                text = f"Chosen by you. {text}"
        elif found and found[0].reason:
            text = f"Please choose. {found[0].reason}"
        else:
            text = "Please choose" if found else "No channel with the same unit and clock"
        item.setText(3, text)
        item.setToolTip(3, text)
        flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable
        item.setFlags(flags if index > 0 else flags & ~Qt.ItemFlag.ItemIsUserCheckable)

    def pairs(self) -> list[Pair]:
        return [
            Pair(first, (found[i - 1].stream, found[i - 1].channel))
            for item, first, box, found in self._rows
            if item.checkState(0) is Qt.CheckState.Checked and (i := box.currentIndex()) > 0
        ]


    def table(self) -> TableData:
        """The compared channels and why they belong together."""
        rows = [
            (item.text(0), item.text(1), box.currentText(), item.text(3))
            for item, _, box, _ in self._rows
            if item.checkState(0) is Qt.CheckState.Checked and box.currentIndex() > 0
        ]
        return TableData(("Log 1", "Unit", "Log 2", "Match"), rows)


def _name(recording: Recording, stream, channel) -> str:
    return build_series(Timeline(recording.segment, None), stream, channel).name


class ComparisonWindow(QMainWindow):
    def __init__(
        self,
        first: ImportDocument,
        second: ImportDocument,
        ticked: frozenset[str] = frozenset(),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Compare {first.filename} and {second.filename}")
        self.resize(1300, 800)
        self._ticked = ticked
        export_menu = self.menuBar().addMenu("&Export")
        self.report_action = export_menu.addAction("&Report as PDF...", self.export_report)
        self.report_action.setShortcut(QKeySequence.StandardKey.Print)
        self.first_box = _segments("Log 1", first)
        self.second_box = _segments("Log 2", second)
        if first.sha256 == second.sha256 and self.second_box.count() > 1:
            self.second_box.setCurrentIndex(1)  # two parts of the same file
        self.facts = plain_label("")
        logs = QGroupBox("Logs")
        form = QFormLayout(logs)
        form.addRow("Log 1:", self.first_box)
        form.addRow("Log 2:", self.second_box)
        form.addRow(self.facts)

        self.pairs = PairList()
        self.view = ComparisonView()
        self.shift_box = NumberBox("Move log 2 by")
        self.shift_box.setRange(-1e7, 1e7)
        self.starts_button = QPushButton("Match starts")
        self.difference_box = QCheckBox("Difference (log 2 - log 1), using")
        self.alignment_box = QComboBox()
        self.alignment_box.setAccessibleName("Read log 2 from")
        for alignment, text in _ALIGNMENTS.items():
            self.alignment_box.addItem(text, alignment)
        self.alignment_box.setEnabled(False)
        self.separate_box = QCheckBox("Separate graphs")
        controls = QHBoxLayout()
        for item in (
            QLabel("Move log 2 by:"), self.shift_box, self.starts_button,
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
        left_layout.addWidget(self.pairs, stretch=1)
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
        self.pairs.changed.connect(self._show_pairs)
        self.shift_box.valueChanged.connect(self._show_pairs)
        self.starts_button.clicked.connect(self.match_starts)
        self.difference_box.toggled.connect(self.alignment_box.setEnabled)
        self.difference_box.toggled.connect(self._show_pairs)
        self.alignment_box.activated.connect(self._show_pairs)
        self.separate_box.toggled.connect(self._show_pairs)
        for box in (self.first_box, self.second_box):
            box.activated.connect(self._show_recordings)
        self._show_recordings()

    @property
    def recordings(self) -> tuple[Recording, Recording]:
        return self.first_box.currentData(), self.second_box.currentData()

    def _show_recordings(self) -> None:
        first, second = self.recordings
        self.facts.setText("\n".join(_facts(first, second)))
        # A move that suited the previous recordings means nothing for these.
        self.shift_box.blockSignals(True)
        self.shift_box.setValue(0)
        self.shift_box.blockSignals(False)
        self.pairs.show_recordings(first, second, self._ticked)

    def _show_pairs(self) -> None:
        pairs = self.pairs.pairs()
        self.starts_button.setEnabled(bool(pairs))
        self.report_action.setEnabled(bool(pairs))
        if pairs:
            unit = clock_of(pairs[0].first[0])[1]
            self.shift_box.setSuffix(f" {unit}")
        self.view.show_pairs(
            self.recordings,
            pairs,
            self.shift_box.value(),
            self.alignment_box.currentData() if self.difference_box.isChecked() else None,
            self.separate_box.isChecked(),
        )

    def match_starts(self) -> None:
        if pairs := self.pairs.pairs():
            self.shift_box.setValue(matching_starts(pairs))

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
        first, second = self.recordings
        shown = scope(selection, "whole logs")
        report = Report(
            "Comparison of two logs",
            facts=[
                (
                    f"{name}, segment {r.segment.id}" if len(r.document.segments) > 1 else name,
                    information(r.document),
                )
                for name, r in (("Log 1", first), ("Log 2", second))
            ],
            panels=self.view.report_panels(),
            # The methods are in the table of calculated channels.
            graph_notes=[n for n in self.view.report_notes() if n not in self.view.methods],
            tables=[
                (f"Statistics ({shown})", numeric_table(series, selection)),
                (f"States ({shown})", states_table(series, selection)),
                ("Compared channels", self.pairs.table()),
                ("Calculated channels", calculations_table(series)),
            ],
        )
        path = first.document.path
        message = save_report(
            self,
            report,
            f"{len(self.pairs.pairs())} compared channel(s), graphs as on the screen, "
            f"tables for {shown}",
            path.with_name(f"{path.stem}_comparison.pdf"),
            [first.document.path, second.document.path],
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


def _facts(first: Recording, second: Recording) -> Sequence[str]:
    facts = []
    for name, recording in (("Log 1", first), ("Log 2", second)):
        if when := recording.segment.context.recorded_at:
            facts.append(f"{name} recorded: {when}")
    if first.is_same(second):
        facts.append("Both are the same recording.")
    elif first.controller is None or second.controller is None:
        facts.append("The control unit is not known for both logs, so confirm each channel.")
    elif first.controller != second.controller:
        facts.append(
            f"Different control units ({first.controller} and {second.controller}), "
            "so confirm each channel."
        )
    else:
        facts.append(f"Same control unit: {first.controller}")
    return facts
