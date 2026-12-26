"""Comparing the same channels of several recordings.

Log 1 decides the time axis. The others can be shifted along it, but no log changes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from app.analysis.calculations import (
    Alignment,
    CalculationError,
    calculated_channel,
    check_kinds,
    match_samples,
)
from app.analysis.graph_data import Series, Timeline, build_series, clock_of
from app.core.models import (
    Channel,
    Derivation,
    ImportDocument,
    MeasurementStream,
    RecordingSegment,
)

# One for each colour that can be told apart in a graph.
MAX_LOGS = 8


@dataclass(frozen=True, eq=False)
class Recording:
    """One recording segment of a log."""

    document: ImportDocument
    segment: RecordingSegment

    def channels(self) -> list[tuple[MeasurementStream, Channel]]:
        return [(s, c) for s in self.segment.streams for c in s.channels]

    @property
    def controller(self) -> str | None:
        return self.segment.context.part_number

    @property
    def title(self) -> str:
        parts = [self.document.filename]
        if len(self.document.segments) > 1:
            parts.append(f"segment {self.segment.id}")
        if when := self.segment.context.recorded_at:
            parts.append(f"recorded {when}")
        return ", ".join(parts)

    def is_same(self, other: Recording) -> bool:
        return (
            self.document.sha256 == other.document.sha256 and self.segment.id == other.segment.id
        )


@dataclass(frozen=True, eq=False)
class Candidate:
    """A channel of another log that may be the same measurement as one of log 1."""

    stream: MeasurementStream
    channel: Channel
    # Only a certain match may be used without the user confirming it.
    certain: bool
    # None if nothing but the unit fits.
    reason: str | None


@dataclass(frozen=True, eq=False)
class Match:
    """The same measurement in each log. The first is from log 1, and None means no channel."""

    places: tuple[tuple[MeasurementStream, Channel] | None, ...]


def candidates(
    first: Recording, stream: MeasurementStream, channel: Channel, second: Recording
) -> list[Candidate]:
    """Channels of `second` with the same unit and a clock like that of `stream`, best first.

    A name alone is never a certain match: another controller or group may use the same
    name for something else.
    """
    same_controller = first.controller is not None and first.controller == second.controller
    found = []
    for other_stream, other in second.channels():
        if _text(other.original_unit) != _text(channel.original_unit):
            continue
        if clock_of(stream) is None or clock_of(stream) != clock_of(other_stream):
            continue
        place = _same_place(channel, other)
        name = _text(channel.display_label) == _text(other.display_label)
        # In older logs a place is only a group, so it needs the name to mean anything.
        exact_place = place and bool(channel.location_id or channel.field_id)
        alone = (
            sum(_is_twin(channel, c) for _, c in first.channels()) == 1
            and sum(_is_twin(other, c) for _, c in second.channels()) == 1
        )
        certain = same_controller and place and name and alone
        if place and name:
            reason = f"Same {_place(channel)} and name"
        elif name:
            reason = "Same name, different or unknown place"
        elif exact_place:
            reason = f"Same {_place(channel)}, different name"
        else:
            reason = None
        if reason and not same_controller:
            unknown = first.controller is None or second.controller is None
            reason += ", controller " + ("unknown" if unknown else "differs")
        elif reason and place and name and not alone:
            reason += ", but there are several"
        rank = (not certain, not (place and name), not name, reason is None)
        found.append((rank, Candidate(other_stream, other, certain, reason)))
    return [c for _, c in sorted(found, key=lambda item: item[0])]


def _text(value: str | None) -> str:
    return " ".join((value or "").split())


def _same_place(a: Channel, b: Channel) -> bool:
    if a.location_id or b.location_id:
        return a.location_id == b.location_id
    return a.group_id is not None and (a.group_id, a.field_id) == (b.group_id, b.field_id)


def _is_twin(a: Channel, b: Channel) -> bool:
    """Whether nothing in the log tells the channels apart. A channel is its own twin."""
    return a is b or (
        _same_place(a, b)
        and _text(a.display_label) == _text(b.display_label)
        and _text(a.original_unit) == _text(b.original_unit)
    )


def _place(channel: Channel) -> str:
    if channel.location_id:
        return "location"
    return "group and field" if channel.field_id else "group"


def aligned_series(
    recordings: Sequence[Recording], match: Match, shifts: Sequence[float]
) -> list[Series | None]:
    """The channel of each log on log 1's time axis, each log moved by its shift.

    Each keeps its own clock, which is what readings and statistics show.
    """
    result = []
    for number, (recording, place, shift) in enumerate(
        zip(recordings, match.places, shifts, strict=True), start=1
    ):
        if place is None:
            result.append(None)
            continue
        stream, channel = place
        series = build_series(Timeline(recording.segment, clock_of(stream)), stream, channel)
        result.append(replace(series, x=series.x + shift, prefix=f"Log {number}: "))
    return result


def difference(
    one: Series, other: Series, shift: float, alignment: Alignment, channel_id: str
) -> Series:
    """Another log minus log 1 at the samples of log 1."""
    log = other.prefix.removesuffix(": ")
    notes = check_kinds(one, other)
    if one.channel.original_unit is None:
        notes.append("The channels have no units, so check that they measure the same thing.")
    values, how = match_samples(one, other, alignment, shift, ("log 1", log))
    if not np.isfinite(values).any():
        raise CalculationError(f"Log 1 and {log.lower()} do not overlap in time. Move {log.lower()}.")
    label = replace(one, prefix="").name
    derivation = Derivation(
        f"Difference: {log.lower()} - log 1",
        (one.name, other.name),
        f"{log} minus log 1. {how}",
        tuple(notes),
    )
    channel = calculated_channel(
        one,
        channel_id,
        f"{log} - log 1: {label}",
        one.channel.original_unit,
        values - one.numbers,
        derivation,
    )
    return build_series(one.timeline, one.stream, channel)


def matching_start(matches: Sequence[Match], log: int) -> float:
    """The shift that puts the first samples of a log (1 is log 2) where those of log 1 are."""
    both = [m for m in matches if m.places[log]]
    if not both:
        return 0.0
    starts = [
        min(t for m in both for t in m.places[i][0].time_axis.numbers if t is not None)
        for i in (0, log)
    ]
    return round(starts[0] - starts[1], 2)
