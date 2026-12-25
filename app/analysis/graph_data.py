"""Channels placed on an X axis, ready for drawing and calculating.

Every channel keeps the clock of its own stream. Nothing is interpolated or aligned.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from functools import cached_property

import numpy as np

from app.core.models import (
    Channel,
    ImportDocument,
    MeasurementStream,
    MeasurementType,
    RecordingSegment,
    TimeAxis,
    TimeKind,
    ValueStatus,
)
from app.core.validation import GAP_FACTOR, summarise_intervals

# More different texts than this cannot be read from an axis.
MAX_STATES = 12
_OFF_WORDS = {"off", "no", "false", "inactive", "aus", "nein"}


def usable_axis(stream: MeasurementStream) -> TimeAxis | None:
    axis = stream.time_axis
    return axis if axis is not None and axis.is_usable else None


@dataclass(frozen=True, eq=False)
class Timeline:
    """An X axis that its channels can share: one segment and one kind of clock.

    Segments are never combined, because a resumed recording may restart its clock.
    """

    segment: RecordingSegment
    # None numbers the samples instead of using a clock.
    clock: tuple[TimeKind, str] | None

    @property
    def label(self) -> str:
        return f"Time [{self.clock[1]}]" if self.clock else "Sample"

    def includes(self, segment: RecordingSegment, stream: MeasurementStream) -> bool:
        if segment is not self.segment:
            return False
        return self.clock is None or _clock(stream) == self.clock

    def marker_positions(self) -> list[tuple[float, str]]:
        """A marker belongs to a row, so it is placed at the row's earliest time."""
        rows = {row.line: i for i, row in enumerate(self.segment.data_rows, start=1)}
        own = {s.id for s in self.segment.streams if self.includes(self.segment, s)}
        found = []
        for marker in self.segment.markers:
            if self.clock is None:
                found.append((float(rows[marker.row]), marker.value))
            elif times := [t for i, t in marker.timestamps.items() if i in own]:
                found.append((min(times), marker.value))
        return found


def _clock(stream: MeasurementStream) -> tuple[TimeKind, str] | None:
    axis = usable_axis(stream)
    return (axis.kind, axis.display_unit) if axis else None


def timelines(document: ImportDocument) -> list[Timeline]:
    found = []
    for segment in document.segments:
        if segment.data_rows and segment.channels:
            clocks = dict.fromkeys(c for s in segment.streams if s.channels and (c := _clock(s)))
            found += [Timeline(segment, clock) for clock in (*clocks, None)]
    return found


class Drawing(Enum):
    LINE = "line"
    STEPS = "steps"  # numeric, held until the next sample
    POINTS = "points"  # numbers of an unknown kind: no line is implied between them
    STATES = "states"


@dataclass(frozen=True, eq=False)
class Series:
    """One channel on a timeline. All arrays have one item per sample."""

    timeline: Timeline
    stream: MeasurementStream
    channel: Channel
    x: np.ndarray  # NaN where the time cannot be read
    time: np.ndarray | None  # the stream's own clock, also when x counts samples
    numbers: np.ndarray  # NaN where the value is not a number
    # linked[i]: no known gap or backward jump between samples i and i + 1.
    linked: np.ndarray

    @cached_property
    def name(self) -> str:
        label = self.channel.display_label
        same = [c for c in self.timeline.segment.channels if c.display_label == label]
        if len(same) == 1:
            return label
        if sum(c.stream_id == self.stream.id for c in same) == 1:
            return f"{label} ({self.stream.label})"
        return f"{label} (column {self.channel.column + 1})"

    @cached_property
    def texts(self) -> list[str | None]:
        """Readable values as written in the source."""
        readable = (ValueStatus.NUMERIC, ValueStatus.TEXT)
        return [v.raw.strip() if v.status in readable else None for v in self.channel.values]

    @cached_property
    def states(self) -> list[str]:
        found = list(dict.fromkeys(t for t in self.texts if t is not None))
        if np.isfinite(self.numbers).any() and self.channel.count(ValueStatus.TEXT) == 0:
            numbers = dict(zip(self.texts, self.numbers))
            return sorted(found, key=lambda t: numbers[t])
        return sorted(found, key=lambda t: t.casefold() not in _OFF_WORDS)

    @property
    def is_numeric(self) -> bool:
        kind = self.channel.measurement_type
        textual = kind in (MeasurementType.BOOLEAN, MeasurementType.CATEGORICAL)
        return not textual and bool(np.isfinite(self.numbers).any())

    @cached_property
    def drawing(self) -> Drawing | None:
        if self.is_numeric:
            return {
                MeasurementType.CONTINUOUS: Drawing.LINE,
                MeasurementType.DISCRETE: Drawing.STEPS,
            }.get(self.channel.measurement_type, Drawing.POINTS)
        return Drawing.STATES if 0 < len(self.states) <= MAX_STATES else None

    @property
    def not_drawn_reason(self) -> str | None:
        if self.drawing:
            return None
        count = len(self.states)
        return f"it has {count} different text values" if count else "it has no readable values"

    @cached_property
    def y(self) -> np.ndarray:
        """Numbers, or positions in `states` for text."""
        if self.is_numeric:
            return self.numbers
        order = {state: float(i) for i, state in enumerate(self.states)}
        return np.array([order.get(t, np.nan) for t in self.texts], dtype=float)

    def moment(self, index: int) -> str:
        """When a sample was taken, by its own stream's clock."""
        if self.time is None or np.isnan(self.time[index]):
            return f"sample {index + 1}"
        return f"{self.time[index]:.2f} {self.stream.time_axis.display_unit}"

    def nearest(self, x: float) -> int | None:
        """Sample closest to x, or None outside the recording and inside its gaps."""
        distance = np.abs(self.x - x)
        if np.isnan(distance).all():
            return None
        index = int(np.nanargmin(distance))
        return index if distance[index] <= self._reach else None

    @cached_property
    def _reach(self) -> float:
        """Half the longest step that does not count as a gap."""
        if self.timeline.clock is None:
            return 0.5
        summary = summarise_intervals(self.stream)
        return GAP_FACTOR * summary.median / 2 if summary else 0.0


def build_series(timeline: Timeline, stream: MeasurementStream, channel: Channel) -> Series:
    numbers = _array(v.number for v in channel.values)
    axis = usable_axis(stream)
    time = _array(axis.numbers) if axis else None
    linked = np.ones(max(len(numbers) - 1, 0), dtype=bool)
    if time is not None and (summary := summarise_intervals(stream)):
        steps = np.diff(time)
        # Comparisons with NaN are false: an unreadable time is not a known gap.
        linked = ~((steps < 0) | (steps > GAP_FACTOR * summary.median))
    x = np.arange(1.0, len(numbers) + 1) if timeline.clock is None else time
    return Series(timeline, stream, channel, x, time, numbers, linked)


def _array(numbers: Iterable[float | None]) -> np.ndarray:
    return np.array([np.nan if n is None else n for n in numbers], dtype=float)


@dataclass(frozen=True)
class DrawnPoints:
    x: np.ndarray
    y: np.ndarray
    connect: np.ndarray  # connect[i]: draw a line from point i to point i + 1
    # Samples without a line on either side. They would vanish if only lines were drawn.
    alone_x: np.ndarray
    alone_y: np.ndarray


def drawn_points(series: Series) -> DrawnPoints:
    x, y = series.x, series.y
    present = np.isfinite(x) & np.isfinite(y)
    joined = present[:-1] & present[1:] & series.linked
    if series.drawing is Drawing.POINTS:
        joined[:] = False
    alone = present.copy()
    alone[:-1] &= ~joined
    alone[1:] &= ~joined
    connect = np.append(joined, False)
    alone_x, alone_y = x[alone], y[alone]
    if series.drawing in (Drawing.STEPS, Drawing.STATES):
        # A corner after each sample holds its value until the next one.
        x, y = np.repeat(x, 2), np.repeat(y, 2)
        x[1:-1:2] = series.x[1:]
        connect = np.repeat(connect, 2)
        present = np.repeat(present, 2)
        present[1::2] = connect[1::2]
    # A dropped point is never connected, so removing it cannot join its neighbours.
    return DrawnPoints(x[present], y[present], connect[present], alone_x, alone_y)
