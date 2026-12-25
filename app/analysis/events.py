"""Events in a log: markers, the user's notes, and peaks or rapid changes found in a channel.

A found event is something to look at, not a fault.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum

import numpy as np

from app.analysis.graph_data import Series, Timeline, usable_axis
from app.analysis.statistics import Selection, selected
from app.core.models import Channel, ImportDocument, MeasurementStream, RecordingSegment


class EventKind(Enum):
    MARKER = "Marker"
    NOTE = "Note"
    PEAK = "Peak"
    LOW = "Low point"
    RISE = "Rapid rise"
    FALL = "Rapid fall"


FOUND_KINDS = (EventKind.PEAK, EventKind.LOW, EventKind.RISE, EventKind.FALL)


@dataclass(eq=False)
class Event:
    kind: EventKind
    segment: RecordingSegment
    index: int  # sample where it happens or starts
    # A marker belongs to the whole row, so it has neither a stream nor a channel.
    stream: MeasurementStream | None = None
    channel: Channel | None = None
    channel_name: str = ""
    value: str = ""
    details: str = ""
    comment: str = ""

    @property
    def line(self) -> int:
        return self.segment.data_rows[self.index].line

    @property
    def time(self) -> tuple[float, str] | None:
        """Time and its unit by the event's own clock; for a marker, the row's earliest."""
        streams = [self.stream] if self.stream else self.segment.streams
        times = [
            (axis.numbers[self.index], axis.display_unit)
            for s in streams
            if (axis := usable_axis(s)) and axis.numbers[self.index] is not None
        ]
        return min(times) if times else None

    @property
    def moment(self) -> str:
        return f"{self.time[0]:.2f} {self.time[1]}" if self.time else f"sample {self.index + 1}"

    def position(self, timeline: Timeline) -> float | None:
        """Where the event is on an X axis, or None if it does not belong there."""
        if self.segment is not timeline.segment:
            return None
        if timeline.clock is None:
            return self.index + 1.0
        streams = [self.stream] if self.stream else self.segment.streams
        times = [
            time
            for s in streams
            if timeline.includes(self.segment, s)
            and (time := s.time_axis.numbers[self.index]) is not None
        ]
        return min(times) if times else None


def marker_events(document: ImportDocument) -> list[Event]:
    found = []
    for segment in document.segments:
        rows = {row.line: i for i, row in enumerate(segment.data_rows)}
        labels = {s.id: s.label for s in segment.streams}
        for marker in segment.markers:
            times = ", ".join(f"{labels[i]}: {t:.2f}" for i, t in marker.timestamps.items())
            found.append(
                Event(
                    EventKind.MARKER,
                    segment,
                    rows[marker.row],
                    value=marker.value,
                    details=times or "no time",
                    comment=marker.comment or "",
                )
            )
    return found


def find_events(
    series: Series, kind: EventKind, threshold: float, selection: Selection | None = None
) -> list[Event]:
    """Search one numeric channel.

    A peak or low point needs a change of at least `threshold` before and after it. A
    rapid change needs a rate of at least `threshold` per unit of the channel's clock.
    """
    if threshold <= 0 or not series.is_numeric:
        return []
    if kind in (EventKind.PEAK, EventKind.LOW):
        return [
            _event(series, kind, i, _text(series, i), "")
            for i in _turning_points(series, kind, threshold, selection)
        ]
    return [
        _rapid_change(series, kind, start, end, fastest)
        for start, end, fastest in _rapid_changes(series, kind, threshold, selection)
    ]


def suggested_threshold(series: Series, kind: EventKind) -> float:
    """A starting point that finds only the clearest events."""
    if kind in (EventKind.PEAK, EventKind.LOW):
        numbers = series.numbers[np.isfinite(series.numbers)]
        size = float(np.ptp(numbers)) * 0.25 if len(numbers) else 0.0
    else:
        rates = _rates(series, None)
        rates = rates if kind is EventKind.RISE else -rates
        rates = rates[np.isfinite(rates) & (rates > 0)]
        size = float(rates.max()) * 0.5 if len(rates) else 0.0
    return float(f"{size:.2g}")


def _event(series: Series, kind: EventKind, index: int, value: str, details: str) -> Event:
    return Event(
        kind,
        series.timeline.segment,
        index,
        series.stream,
        series.channel,
        series.name,
        value,
        details,
    )


def _text(series: Series, index: int) -> str:
    unit = series.channel.original_unit
    number = f"{series.numbers[index]:.6g}"
    return f"{number} {unit}" if unit else number


def _runs(series: Series, selection: Selection | None) -> Iterator[np.ndarray]:
    """Unbroken stretches of numeric samples inside the selection."""
    present = selected(series, selection) & np.isfinite(series.numbers)
    if series.time is not None:
        present &= np.isfinite(series.time)
    run: list[int] = []
    for index in np.flatnonzero(present):
        if run and (index != run[-1] + 1 or not series.linked[run[-1]]):
            yield np.array(run)
            run = []
        run.append(int(index))
    if run:
        yield np.array(run)


def _turning_points(
    series: Series, kind: EventKind, threshold: float, selection: Selection | None
) -> list[int]:
    # A low point is a peak of the mirrored values.
    values = series.numbers if kind is EventKind.PEAK else -series.numbers
    found = []
    for run in _runs(series, selection):
        high = low = run[0]
        rising = False  # True once the value has climbed far enough from a low
        for i in run:
            if rising:
                if values[i] > values[high]:
                    high = i
                elif values[high] - values[i] >= threshold:
                    found.append(int(high))
                    rising, low = False, i
            elif values[i] < values[low]:
                low = i
            elif values[i] - values[low] >= threshold:
                rising, high = True, i
    return found


def _rates(series: Series, selection: Selection | None) -> np.ndarray:
    """Rate from each sample to the next, NaN where it is not known."""
    if series.time is None:
        return np.array([])
    inside = selected(series, selection)
    steps = np.diff(series.time)
    usable = inside[:-1] & inside[1:] & series.linked & (steps > 0)
    return np.where(usable, np.diff(series.numbers) / np.where(steps > 0, steps, 1), np.nan)


def _rapid_changes(
    series: Series, kind: EventKind, threshold: float, selection: Selection | None
) -> list[tuple[int, int, float]]:
    """(first sample, last sample, fastest rate) of each unbroken rapid change."""
    rates = _rates(series, selection)
    size = rates if kind is EventKind.RISE else -rates
    found: list[tuple[int, int, float]] = []
    for i in np.flatnonzero(size >= threshold):
        if found and found[-1][1] == i:
            start, _, fastest = found[-1]
            found[-1] = (start, int(i) + 1, max(fastest, float(size[i])))
        else:
            found.append((int(i), int(i) + 1, float(size[i])))
    return found


def _rapid_change(series: Series, kind: EventKind, start: int, end: int, fastest: float) -> Event:
    clock = series.stream.time_axis.display_unit
    unit = f" {series.channel.original_unit}" if series.channel.original_unit else ""
    change = series.numbers[end] - series.numbers[start]
    details = (
        f"from {series.numbers[start]:.6g} to {series.numbers[end]:.6g}{unit} in "
        f"{series.time[end] - series.time[start]:.2f} {clock}, "
        f"fastest {fastest:.3g}{unit} per {clock}"
    )
    return _event(series, kind, start, f"{change:+.6g}{unit}", details)
