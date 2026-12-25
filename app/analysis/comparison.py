"""Comparing the same channels of two recordings.

Log 1 decides the time axis. Log 2 can be shifted along it, but neither log changes.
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

    def is_same(self, other: Recording) -> bool:
        return (
            self.document.sha256 == other.document.sha256 and self.segment.id == other.segment.id
        )


@dataclass(frozen=True, eq=False)
class Candidate:
    """A channel of log 2 that may be the same measurement as one of log 1."""

    stream: MeasurementStream
    channel: Channel
    # Only a certain match may be used without the user confirming it.
    certain: bool
    # None if nothing but the unit fits.
    reason: str | None


@dataclass(frozen=True, eq=False)
class Pair:
    first: tuple[MeasurementStream, Channel]
    second: tuple[MeasurementStream, Channel]


def candidates(
    first: Recording, stream: MeasurementStream, channel: Channel, second: Recording
) -> list[Candidate]:
    """Channels of log 2 with the same unit and a clock like that of `stream`, best first.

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


def paired_series(
    first: Recording, second: Recording, pair: Pair, shift: float
) -> tuple[Series, Series]:
    """Both channels on log 1's time axis, log 2 moved by `shift`.

    Each keeps its own clock, which is what readings and statistics show.
    """
    result = []
    for recording, (stream, channel), move, prefix in (
        (first, pair.first, 0.0, "Log 1: "),
        (second, pair.second, shift, "Log 2: "),
    ):
        series = build_series(Timeline(recording.segment, clock_of(stream)), stream, channel)
        result.append(replace(series, x=series.x + move, prefix=prefix))
    return result[0], result[1]


def difference(
    one: Series, two: Series, shift: float, alignment: Alignment, channel_id: str
) -> Series:
    """Log 2 minus log 1 at the samples of log 1."""
    notes = check_kinds(one, two)
    if one.channel.original_unit is None:
        notes.append("The channels have no units, so check that they measure the same thing.")
    values, how = match_samples(one, two, alignment, shift, ("log 1", "Log 2"))
    if not np.isfinite(values).any():
        raise CalculationError("The logs do not overlap in time. Shift log 2 to compare them.")
    label = replace(one, prefix="").name
    derivation = Derivation(
        "Difference: log 2 - log 1",
        (one.name, two.name),
        f"Log 2 minus log 1. {how}",
        tuple(notes),
    )
    channel = calculated_channel(
        one,
        channel_id,
        f"Log 2 - log 1: {label}",
        one.channel.original_unit,
        values - one.numbers,
        derivation,
    )
    return build_series(one.timeline, one.stream, channel)


def matching_starts(pairs: Sequence[Pair]) -> float:
    """The shift that puts the first samples of the compared channels at the same place."""
    starts = [
        min(
            t
            for pair in pairs
            for t in (pair.first if log == 0 else pair.second)[0].time_axis.numbers
            if t is not None
        )
        for log in (0, 1)
    ]
    return round(starts[0] - starts[1], 2)
