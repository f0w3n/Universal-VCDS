"""List of markers, notes and found events, and the dialog that searches for them."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QModelIndex, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.analysis.events import (
    FOUND_KINDS,
    Event,
    EventKind,
    find_events,
    suggested_threshold,
)
from app.analysis.graph_data import Series, Timeline
from app.analysis.statistics import Selection
from app.core.models import Channel
from app.ui.calculation_dialog import positive_number
from app.ui.channel_explorer import plain_label
from app.ui.tables import TableData, TableView

_HEADERS = ("Event", "Channel", "Time", "Line", "Value", "Details", "Comment")


def events_table(events: Sequence[Event]) -> TableData:
    rows = [
        (e.kind.value, e.channel_name, e.moment, str(e.line), e.value, e.details, e.comment)
        for e in events
    ]
    return TableData(_HEADERS, rows, numeric_columns=frozenset({2, 3}))


class EventsPanel(QWidget):
    # Events were added, removed or commented.
    changed = Signal()
    # The user picked an event to look at.
    picked = Signal(object)
    search_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.events: list[Event] = []
        self.shown: list[Event] = []
        # True while a comment exists only in the program's memory.
        self.unsaved = False
        self.table = TableView("Events", stretch=6)
        self.table.clicked.connect(self._on_clicked)
        self.table.doubleClicked.connect(self.edit_comment)
        self.find_button = QPushButton("Find events...")
        self.find_button.clicked.connect(self.search_requested)
        self.comment_button = QPushButton("Comment...")
        self.comment_button.clicked.connect(self.edit_comment)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove_selected)
        self.table.selectionModel().selectionChanged.connect(self._refresh_buttons)
        buttons = QVBoxLayout()
        for button in (self.find_button, self.comment_button, self.remove_button):
            buttons.addWidget(button)
        buttons.addStretch()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table, stretch=1)
        layout.addLayout(buttons)
        self._refresh_buttons()

    def reset(self, events: Sequence[Event] = ()) -> None:
        self.events = list(events)
        self.unsaved = False
        self.changed.emit()

    def add(self, events: Sequence[Event]) -> int:
        """Add events that are not listed yet and return their number."""
        known = {_identity(e) for e in self.events}
        new = [e for e in events if e.kind is EventKind.NOTE or _identity(e) not in known]
        self.events += new
        self.unsaved |= any(e.comment for e in new)
        if new:
            self.changed.emit()
        return len(new)

    def remove_channel(self, channel: Channel) -> None:
        self._remove([e for e in self.events if e.channel is channel])

    def commented(self, channel: Channel) -> int:
        return sum(1 for e in self.events if e.channel is channel and e.comment)

    def refresh(
        self, ticked: set[str], timeline: Timeline | None, selection: Selection | None
    ) -> None:
        """Show the events of the ticked channels, inside the range if there is one."""
        order = {}
        self.shown = []
        for event in self.events:
            if event.kind in FOUND_KINDS and event.channel.id not in ticked:
                continue
            position = event.position(timeline) if timeline else None
            if selection and (position is None or not selection[0] <= position <= selection[1]):
                continue
            order[id(event)] = (event.segment.header_start, event.index)
            self.shown.append(event)
        self.shown.sort(key=lambda e: order[id(e)])
        data = events_table(self.shown)
        data.rows = [(*row[:-1], " ".join(row[-1].split())) for row in data.rows]
        self.table.show_table(data)
        self._refresh_buttons()

    @property
    def title(self) -> str:
        total, shown = len(self.events), len(self.shown)
        return f"Events ({shown})" if shown == total else f"Events ({shown} of {total})"

    def _selected(self) -> list[Event]:
        rows = {i.row() for i in self.table.selectionModel().selectedRows()}
        return [self.shown[r] for r in sorted(rows) if r < len(self.shown)]

    def _refresh_buttons(self) -> None:
        chosen = self._selected()
        self.comment_button.setEnabled(len(chosen) == 1)
        # Markers are part of the log.
        self.remove_button.setEnabled(
            bool(chosen) and all(e.kind is not EventKind.MARKER for e in chosen)
        )

    def _on_clicked(self, index: QModelIndex) -> None:
        self.picked.emit(self.shown[index.row()])

    def edit_comment(self) -> None:
        chosen = self._selected()
        if len(chosen) != 1:
            return
        event = chosen[0]
        text, accepted = QInputDialog.getMultiLineText(
            self, "Comment", f"{event.kind.value} at {event.moment}:", event.comment
        )
        if accepted and text.strip() != event.comment:
            event.comment = text.strip()
            self._comments_changed()

    def remove_selected(self) -> None:
        self._remove([e for e in self._selected() if e.kind is not EventKind.MARKER])

    def _remove(self, events: list[Event]) -> None:
        gone = {id(e) for e in events}
        if gone:
            self.events = [e for e in self.events if id(e) not in gone]
            if any(e.comment for e in events):
                self._comments_changed()
            else:
                self.changed.emit()

    def _comments_changed(self) -> None:
        self.unsaved = any(e.comment for e in self.events)
        self.changed.emit()


def _identity(event: Event) -> tuple:
    return event.kind, event.channel.id if event.channel else None, event.index


class FindEventsDialog(QDialog):
    """`found` holds the result of the search as it is set up."""

    def __init__(
        self, series: Sequence[Series], selection: Selection | None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Find events")
        self.resize(480, 0)
        self.found: list[Event] = []
        self._series = [s for s in series if s.is_numeric]
        self._selection = selection
        self.channel = QComboBox()
        self.channel.setAccessibleName("Channel")
        for item in self._series:
            self.channel.addItem(item.name)
        self.kind = QComboBox()
        self.kind.setAccessibleName("Event")
        for kind in FOUND_KINDS:
            self.kind.addItem(kind.value, kind)
        self.threshold = positive_number("Threshold")
        self.summary = plain_label("")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.add_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.add_button.setText("Add to list")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow("Channel:", self.channel)
        form.addRow("Find:", self.kind)
        form.addRow("At least:", self.threshold)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.summary, stretch=1)
        layout.addWidget(self.buttons)
        self.channel.currentIndexChanged.connect(self._suggest)
        self.kind.currentIndexChanged.connect(self._suggest)
        self.threshold.valueChanged.connect(self._search)
        self._suggest()

    def _suggest(self) -> None:
        if self._series:
            series, kind = self._series[self.channel.currentIndex()], self.kind.currentData()
            unit = series.channel.original_unit or ""
            if kind in (EventKind.RISE, EventKind.FALL) and series.time is not None:
                unit += f" per {series.stream.time_axis.display_unit}"
            self.threshold.setSuffix(f" {unit.strip()}" if unit else "")
            self.threshold.blockSignals(True)
            self.threshold.setValue(suggested_threshold(series, kind))
            self.threshold.blockSignals(False)
        self._search()

    def _search(self) -> None:
        self.found = []
        if not self._series:
            self.summary.setText("Tick a numeric channel first.")
        else:
            series, kind = self._series[self.channel.currentIndex()], self.kind.currentData()
            self.found = find_events(series, kind, self.threshold.value(), self._selection)
            place = "in the selected range" if self._selection else "in the whole log"
            if kind in (EventKind.PEAK, EventKind.LOW):
                rule = "The value must change by at least this much both before and after."
            elif series.time is None:
                rule = "The channel has no clock, so its rate of change is not known."
            else:
                rule = "The value must change at least this fast from one sample to the next."
            self.summary.setText(f"{rule}\n{len(self.found)} found {place}.")
        self.add_button.setEnabled(bool(self.found))
