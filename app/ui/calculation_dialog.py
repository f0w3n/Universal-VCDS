"""Dialog for calculating a new channel from recorded ones."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QVBoxLayout,
    QWidget,
)

from app.analysis.calculations import (
    Alignment,
    Calculation,
    CalculationError,
    Operation,
    calculate,
    needs_alignment,
)
from app.analysis.graph_data import Series, Timeline, build_series
from app.core.models import Channel
from app.ui.channel_explorer import ChannelChoice, plain_label
from app.ui.number_box import NumberBox

_DEFAULT_WINDOW = 10.0


def positive_number(name: str) -> NumberBox:
    box = NumberBox(name)
    box.setDecimals(6)
    box.setRange(0.0, 1e12)
    box.setStepType(NumberBox.StepType.AdaptiveDecimalStepType)
    box.setKeyboardTracking(True)
    return box


class CalculationDialog(QDialog):
    """`channel` and `source` hold the result once the dialog has been accepted."""

    def __init__(
        self,
        choices: Sequence[ChannelChoice],
        current: ChannelChoice | None,
        channel_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Calculate channel")
        self.resize(560, 0)
        self.channel: Channel | None = None
        self.source: ChannelChoice | None = None
        self._id = channel_id
        self._choices: dict[str, tuple[ChannelChoice, Series]] = {}
        for choice in choices:
            timeline = Timeline(choice.segment, None)
            series = build_series(timeline, choice.stream, choice.channel)
            if series.is_numeric:
                self._choices[choice.channel.id] = (choice, series)
        self._several = len({c.segment.id for c, _ in self._choices.values()}) > 1

        self.operation = _box("Operation")
        for operation in Operation:
            self.operation.addItem(operation.value, operation)
        self.first = _box("Channel A")
        self.second = _box("Channel B")
        self.alignment = _box("Matching")
        for alignment in Alignment:
            self.alignment.addItem(alignment.value, alignment)
        self.window_box = positive_number("Window")
        self.window_box.setValue(_DEFAULT_WINDOW)
        self.result = plain_label("")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.add_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.add_button.setText("Add channel")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        self.form = QFormLayout()
        self.form.addRow("Calculate:", self.operation)
        self.form.addRow("A:", self.first)
        self.form.addRow("B:", self.second)
        self.form.addRow("Read B from:", self.alignment)
        self.form.addRow("Window:", self.window_box)
        layout = QVBoxLayout(self)
        layout.addLayout(self.form)
        layout.addWidget(self.result, stretch=1)
        layout.addWidget(self.buttons)

        for key in self._choices:
            self.first.addItem(self._label(key), key)
        if current and current.channel.id in self._choices:
            self.first.setCurrentIndex(self.first.findData(current.channel.id))
        self._fill_second()
        self.first.currentIndexChanged.connect(self._first_changed)
        for box in (self.operation, self.second, self.alignment):
            box.currentIndexChanged.connect(self._update)
        self.window_box.valueChanged.connect(self._update)
        self._update()

    def _label(self, key: str) -> str:
        choice, series = self._choices[key]
        unit = series.channel.original_unit
        text = f"{series.name} [{unit}]" if unit else series.name
        return f"{choice.segment.id}: {text}" if self._several else text

    def _fill_second(self) -> None:
        """Offer the channels of A's segment, those with A's unit first."""
        key = self.first.currentData()
        kept = self.second.currentData()
        self.second.blockSignals(True)
        self.second.clear()
        if key is not None:
            choice, series = self._choices[key]
            others = [
                k
                for k, (c, _) in self._choices.items()
                if k != key and c.segment is choice.segment
            ]
            unit = series.channel.original_unit
            others.sort(key=lambda k: self._choices[k][1].channel.original_unit != unit)
            for other in others:
                self.second.addItem(self._label(other), other)
            if kept in others:
                self.second.setCurrentIndex(self.second.findData(kept))
        self.second.blockSignals(False)

    def _first_changed(self) -> None:
        self._fill_second()
        self._update()

    def _series(self, box: QComboBox) -> Series | None:
        key = box.currentData()
        return self._choices[key][1] if key is not None else None

    def _update(self) -> None:
        operation = self.operation.currentData()
        a, b = self._series(self.first), self._series(self.second)
        self.form.setRowVisible(self.second, operation.needs_b)
        self.form.setRowVisible(
            self.alignment,
            operation.needs_b and a is not None and b is not None and needs_alignment(a, b),
        )
        self.form.setRowVisible(self.window_box, operation is Operation.AVERAGE)
        self.channel = self.source = None
        if a is None:
            self.result.setText("The log has no numeric channels.")
        else:
            timed = a.time is not None
            unit = a.stream.time_axis.display_unit if timed else "samples"
            self.window_box.setSuffix(f" {unit}")
            request = Calculation(
                operation,
                a,
                b if operation.needs_b else None,
                self.alignment.currentData(),
                self.window_box.value(),
            )
            try:
                self.channel = calculate(request, self._id)
                self.source = self._choices[self.first.currentData()][0]
                derivation = self.channel.derivation
                unit = self.channel.original_unit or "no unit"
                self.result.setText(
                    "\n".join(
                        [
                            f"{self.channel.display_label} [{unit}]",
                            derivation.method,
                            *(f"Note: {n}" for n in derivation.notes),
                        ]
                    )
                )
            except CalculationError as error:
                self.result.setText(f"Not possible: {error}")
        self.add_button.setEnabled(self.channel is not None)


def _box(name: str) -> QComboBox:
    box = QComboBox()
    box.setAccessibleName(name)
    # Long channel names must not decide the width of the dialog.
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(30)
    return box
