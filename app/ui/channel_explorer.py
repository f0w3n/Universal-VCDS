"""Tree of everything found in a log, and a panel showing one column of it."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from app.core.models import (
    Channel,
    ColumnInfo,
    ColumnRole,
    ImportDocument,
    MeasurementStream,
    RecordingSegment,
    ValueStatus,
)
from app.report import axis_summary, channel_identity, interval_summary
from app.ui.tables import TableData, TableView


@dataclass(frozen=True, eq=False)
class ChannelChoice:
    segment: RecordingSegment
    stream: MeasurementStream
    channel: Channel


@dataclass(frozen=True, eq=False)
class ColumnChoice:
    """A column that is not a channel but must stay inspectable."""

    segment: RecordingSegment
    column: ColumnInfo


Choice = ChannelChoice | ColumnChoice


class ChannelExplorer(QTreeWidget):
    chosen = Signal(object)
    # The channels ticked for drawing, in the order of the tree.
    ticked = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Channels")
        self.setHeaderLabels(["Channel", "Unit", "Type", "Valid"])
        self.setUniformRowHeights(True)
        self.currentItemChanged.connect(self._on_current)
        self.itemChanged.connect(self._on_changed)
        self._segments: dict[str, QTreeWidgetItem] = {}
        self._calculated: dict[str, QTreeWidgetItem] = {}

    def show_document(self, document: ImportDocument) -> None:
        """List a document and tick its first channel."""
        self.blockSignals(True)
        self.clear()
        self._segments, self._calculated = {}, {}
        first = None
        for segment in document.segments:
            top = QTreeWidgetItem(self, [f"Segment {segment.id}"])
            self._segments[segment.id] = top
            for stream in segment.streams:
                text = stream.label
                if stream.group_id and stream.group_id not in text:
                    text += f" ({stream.group_id})"
                branch = QTreeWidgetItem(top, [text])
                for channel in stream.channels:
                    leaf = _channel_item(branch, ChannelChoice(segment, stream, channel))
                    first = first or leaf
            unknown = [c for c in segment.columns if c.role is ColumnRole.UNKNOWN]
            if unknown:
                branch = QTreeWidgetItem(top, ["Unknown columns"])
                for column in unknown:
                    leaf = QTreeWidgetItem(
                        branch, [f"Column {column.index + 1}", "", "", str(column.non_empty_count)]
                    )
                    leaf.setData(0, Qt.ItemDataRole.UserRole, ColumnChoice(segment, column))
        self.expandAll()
        for column in range(self.columnCount()):
            self.resizeColumnToContents(column)
        self.blockSignals(False)
        if first:
            self.setCurrentItem(first)
            first.setCheckState(0, Qt.CheckState.Checked)

    def add_calculated(self, choice: ChannelChoice) -> None:
        """List a calculated channel apart from the recorded ones, and tick it."""
        leaf = self._add_leaf(choice)
        self.setCurrentItem(leaf)
        leaf.setCheckState(0, Qt.CheckState.Checked)

    def show_only(self, recorded: set[str], calculated: list[ChannelChoice]) -> None:
        """Tick the channels with these ids, add and tick the calculated ones, untick the rest."""
        for choice in calculated:
            self._add_leaf(choice)
        wanted = recorded | {c.channel.id for c in calculated}
        first = None
        self.blockSignals(True)
        items = QTreeWidgetItemIterator(self)
        while item := items.value():
            choice = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(choice, ChannelChoice):
                on = choice.channel.id in wanted
                item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                if on:
                    first = first or item
            items += 1
        self.blockSignals(False)
        # Starting from nothing makes the graph choose an axis that has these channels.
        self.ticked.emit([])
        self.ticked.emit(self.ticked_channels())
        if first:
            self.setCurrentItem(first)

    def _add_leaf(self, choice: ChannelChoice) -> QTreeWidgetItem:
        branch = self._calculated.get(choice.segment.id)
        if branch is None:
            branch = QTreeWidgetItem(self._segments[choice.segment.id], ["Calculated"])
            branch.setExpanded(True)
            self._calculated[choice.segment.id] = branch
        self.blockSignals(True)
        leaf = _channel_item(branch, choice)
        self.blockSignals(False)
        return leaf

    def remove_current(self) -> None:
        """Remove the current channel if it is a calculated one."""
        choice = self.current_channel
        if choice is None or choice.channel.derivation is None:
            return
        leaf = self.currentItem()
        branch = leaf.parent()
        branch.removeChild(leaf)
        if branch.childCount() == 0:
            branch.parent().removeChild(branch)
            del self._calculated[choice.segment.id]
        self.ticked.emit(self.ticked_channels())

    @property
    def current_channel(self) -> ChannelChoice | None:
        item = self.currentItem()
        choice = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return choice if isinstance(choice, ChannelChoice) else None

    def channels(self) -> list[ChannelChoice]:
        found = []
        items = QTreeWidgetItemIterator(self)
        while item := items.value():
            choice = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(choice, ChannelChoice):
                found.append(choice)
            items += 1
        return found

    def ticked_channels(self) -> list[ChannelChoice]:
        found = []
        items = QTreeWidgetItemIterator(self, QTreeWidgetItemIterator.IteratorFlag.Checked)
        while item := items.value():
            found.append(item.data(0, Qt.ItemDataRole.UserRole))
            items += 1
        return found

    def _on_changed(self, _item: QTreeWidgetItem, column: int) -> None:
        if column == 0:
            self.ticked.emit(self.ticked_channels())

    def _on_current(self, item: QTreeWidgetItem | None) -> None:
        choice = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if choice is not None:
            self.chosen.emit(choice)


def _channel_item(branch: QTreeWidgetItem, choice: ChannelChoice) -> QTreeWidgetItem:
    channel = choice.channel
    leaf = QTreeWidgetItem(
        branch,
        [
            channel.display_label,
            channel.original_unit or "",
            channel.measurement_type.value,
            f"{channel.valid_count}/{len(channel.values)}",
        ],
    )
    leaf.setToolTip(0, channel.display_label)
    leaf.setData(0, Qt.ItemDataRole.UserRole, choice)
    leaf.setCheckState(0, Qt.CheckState.Unchecked)
    return leaf


class ChannelPanel(QWidget):
    """Origin, data quality and every sample of the chosen column."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = QLabel()
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        self.title.setFont(font)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.facts = QFormLayout()
        self.samples = TableView("Samples", stretch=4)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addLayout(self.facts)
        layout.addWidget(self.samples, stretch=1)

    def show_choice(self, choice: Choice) -> None:
        if isinstance(choice, ChannelChoice):
            self._show_channel(choice)
        else:
            self._show_column(choice)

    def clear(self) -> None:
        self.title.clear()
        self._set_facts([])
        self.samples.show_table(TableData((), []))

    def _show_channel(self, choice: ChannelChoice) -> None:
        channel, stream = choice.channel, choice.stream
        self.title.setText(_with_unit(channel.display_label, channel.original_unit))
        identity = channel_identity(channel)
        if identity and identity.casefold() == stream.label.casefold():
            identity = None
        origin = [stream.label, identity, f"column {channel.column + 1}"]
        counts = {s: channel.count(s) for s in ValueStatus}
        source = [("Source:", ", ".join(filter(None, origin)))]
        if made := channel.derivation:
            source = [
                ("Calculated:", made.operation),
                ("From:", " and ".join(made.inputs)),
                ("Method:", made.method),
                ("Note:", "\n".join(made.notes)),
            ]
        self._set_facts(
            [
                *source,
                ("Type:", channel.measurement_type.value),
                ("Values:", ", ".join(f"{n} {s.value}" for s, n in counts.items() if n)),
                ("Time axis:", axis_summary(stream)),
                ("Interval:", interval_summary(stream)),
            ]
        )
        axis = stream.time_axis if stream.time_axis and stream.time_axis.is_usable else None
        times = [v.raw.strip() for v in axis.values] if axis else [""] * len(channel.values)
        rows = [
            (str(i), str(row.line), time, value.raw.strip(), value.status.value)
            for i, (row, time, value) in enumerate(
                zip(choice.segment.data_rows, times, channel.values), start=1
            )
        ]
        heading = f"Time [{axis.display_unit}]" if axis else "Time (none)"
        self.samples.show_table(
            TableData(
                ("Sample", "Line", heading, _with_unit("Value", channel.original_unit), "Status"),
                rows,
                numeric_columns=frozenset({0, 1, 2, 3}),
            )
        )

    def _show_column(self, choice: ColumnChoice) -> None:
        column = choice.column
        self.title.setText(f"Column {column.index + 1} (unknown)")
        header = " | ".join(c.strip() for c in column.header_cells if c.strip())
        self._set_facts(
            [
                ("Header cells:", header or "empty"),
                ("Values:", f"{column.non_empty_count} not empty"),
            ]
        )
        raws = choice.segment.raw_column(column.index)
        rows = [
            (str(i), str(row.line), "", raw.strip(), "missing" if not raw.strip() else "raw")
            for i, (row, raw) in enumerate(zip(choice.segment.data_rows, raws), start=1)
        ]
        self.samples.show_table(
            TableData(
                ("Sample", "Line", "Time (none)", "Value", "Status"),
                rows,
                numeric_columns=frozenset({0, 1, 2}),
            )
        )

    def _set_facts(self, facts: list[tuple[str, str | None]]) -> None:
        while self.facts.rowCount():
            self.facts.removeRow(0)
        for name, value in facts:
            if value:
                self.facts.addRow(name, plain_label(value))


def plain_label(text: str) -> QLabel:
    """Text from a file must never be interpreted as rich text."""
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _with_unit(text: str, unit: str | None) -> str:
    return f"{text} [{unit}]" if unit else text
