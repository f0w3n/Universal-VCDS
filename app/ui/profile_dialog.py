"""Dialog for choosing a tool of an analysis profile and the channels it uses."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from app.analysis.graph_data import Timeline, build_series
from app.core.models import ImportDocument, RecordingSegment
from app.profiles.matching import (
    READY,
    Fit,
    Place,
    Prepared,
    Role,
    Tool,
    availability,
    fit_roles,
    prepare,
)
from app.profiles.profiles import PROFILES
from app.ui.channel_explorer import plain_label

_NONE = "(none)"


class ProfileDialog(QDialog):
    """`prepared` holds what to show once the dialog has been accepted."""

    def __init__(
        self,
        document: ImportDocument,
        segment: RecordingSegment | None,
        new_id: Callable[[], str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Analysis profiles")
        self.resize(860, 560)
        self.prepared: Prepared | None = None
        self.title = ""
        self._new_id = new_id
        self._segments = [s for s in document.segments if s.channels]
        self._names: dict[str, str] = {}
        self._fits: dict[Role, Fit] = {}
        self._rows: dict[Role, tuple[QComboBox, QLabel]] = {}

        self.segment_box = QComboBox()
        self.segment_box.setAccessibleName("Recording segment")
        for item in self._segments:
            self.segment_box.addItem(f"Segment {item.id}")
        if segment in self._segments:
            self.segment_box.setCurrentIndex(self._segments.index(segment))
        self.segment_box.setVisible(len(self._segments) > 1)
        self.tools = QTreeWidget()
        self.tools.setAccessibleName("Tools")
        self.tools.setHeaderLabels(["Tool", "Channels"])
        self.description = plain_label("")
        self.form = QFormLayout()
        self.result = plain_label("")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.show_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.show_button.setText("Show")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        left = QVBoxLayout()
        left.addWidget(self.segment_box)
        left.addWidget(self.tools)
        right = QVBoxLayout()
        right.addWidget(self.description)
        right.addSpacing(8)
        right.addLayout(self.form)
        right.addSpacing(8)
        right.addWidget(self.result)
        right.addStretch()
        columns = QHBoxLayout()
        columns.addLayout(left, stretch=5)
        columns.addLayout(right, stretch=6)
        layout = QVBoxLayout(self)
        layout.addLayout(columns)
        layout.addWidget(self.buttons)

        self.tools.currentItemChanged.connect(self._tool_changed)
        self.segment_box.currentIndexChanged.connect(self._fill_tools)
        self._fill_tools()

    @property
    def segment(self) -> RecordingSegment:
        return self._segments[self.segment_box.currentIndex()]

    @property
    def tool(self) -> Tool | None:
        item = self.tools.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def choose_tool(self, profile: str, tool: str) -> None:
        for branch in self.tools.findItems(profile, Qt.MatchFlag.MatchExactly):
            for index in range(branch.childCount()):
                if branch.child(index).text(0) == tool:
                    self.tools.setCurrentItem(branch.child(index))

    def _fill_tools(self) -> None:
        """List every tool and tell which ones this segment has the channels for."""
        segment = self.segment
        timeline = Timeline(segment, None)
        self._names = {}
        for stream in segment.streams:
            for channel in stream.channels:
                name = build_series(timeline, stream, channel).name
                unit = channel.original_unit
                self._names[channel.id] = f"{name} [{unit}]" if unit else name

        self.tools.blockSignals(True)
        self.tools.clear()
        for profile in PROFILES:
            branch = QTreeWidgetItem(self.tools, [profile.name])
            branch.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for tool in profile.tools:
                state = availability(tool, fit_roles(tool, segment))
                leaf = QTreeWidgetItem(branch, [tool.name, state])
                leaf.setToolTip(0, tool.name)
                leaf.setData(0, Qt.ItemDataRole.UserRole, tool)
        self.tools.expandAll()
        self.tools.resizeColumnToContents(1)
        self.tools.header().setStretchLastSection(False)
        self.tools.header().setSectionResizeMode(0, self.tools.header().ResizeMode.Stretch)
        self.tools.blockSignals(False)

        leaves = []
        items = QTreeWidgetItemIterator(self.tools)
        while item := items.value():
            if item.parent():
                leaves.append(item)
            items += 1
        self.tools.setCurrentItem(next((i for i in leaves if i.text(1) == READY), leaves[0]))

    def _tool_changed(self) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self._rows = {}
        tool = self.tool
        if tool is None:
            self.description.clear()
            self._update()
            return
        self.description.setText(tool.description)
        self._fits = fit_roles(tool, self.segment)
        for role in tool.roles:
            fit = self._fits[role]
            box = QComboBox()
            box.setAccessibleName(role.name)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(20)
            box.addItem(_NONE)
            for place in fit.options:
                box.addItem(self._names[place.channel.id], place)
            if fit.suggested:
                box.setCurrentIndex(fit.options.index(fit.suggested) + 1)
            box.setEnabled(bool(fit.options))
            box.currentIndexChanged.connect(self._update)
            reason = plain_label("")
            field = QVBoxLayout()
            field.setSpacing(1)
            field.addWidget(box)
            field.addWidget(reason)
            optional = "" if role in tool.required or tool.at_least else " (optional)"
            self.form.addRow(f"{role.name}{optional}:", field)
            self._rows[role] = (box, reason)
        self._update()

    def _update(self) -> None:
        """Work out the result with the channels chosen now."""
        self.prepared = None
        tool = self.tool
        chosen: dict[Role, Place] = {}
        for role, (box, reason) in self._rows.items():
            fit, place = self._fits[role], box.currentData()
            if place:
                chosen[role] = place
            by_user = place is not fit.suggested
            reason.setText(f"{'Chosen by you' if by_user else fit.reason}.")
        if tool is None:
            self.result.setText("Choose a tool.")
        elif problem := tool.missing(chosen):
            self.result.setText(problem)
        else:
            self.title = tool.name
            self.prepared = prepare(tool, chosen, self.segment, self._new_id)
            lines = []
            for place in self.prepared.calculated:
                channel = place.channel
                lines.append(f"Calculates {channel.display_label}. {channel.derivation.method}")
                lines += [f"Note: {n}" for n in channel.derivation.notes]
            lines += [f"Cannot be calculated: {p}" for p in self.prepared.problems]
            lines.append("The graph will show only these channels.")
            self.result.setText("\n".join(lines))
        self.show_button.setEnabled(self.prepared is not None)
