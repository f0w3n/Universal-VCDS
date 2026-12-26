"""New channels calculated from recorded ones. The recorded channels never change.

A result has one value per sample of channel A and uses A's clock. The definitions are
explained in docs/analysis_definitions.md.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

import numpy as np

from app.analysis.graph_data import Series, Timeline, build_series, clock_of
from app.core.models import (
    Channel,
    Derivation,
    MeasurementStream,
    MeasurementType,
    ParsedValue,
    Recipe,
    RecordingSegment,
    ValueStatus,
)
from app.core.validation import summarise_intervals

# These scales have no true zero, so 20 degrees is not "twice" 10 degrees.
_NO_TRUE_ZERO = {"°c", "°f", "degc", "degf", "deg c", "deg f"}


class Operation(Enum):
    DIFFERENCE = "Difference: A - B"
    PERCENT = "Difference in percent: (A - B) / |B|"
    RATIO = "Ratio: A / B"
    RATE = "Rate of change of A"
    AVERAGE = "Moving average of A"

    @property
    def needs_b(self) -> bool:
        return self in (Operation.DIFFERENCE, Operation.PERCENT, Operation.RATIO)


class Alignment(Enum):
    """How B is read at A's times when the two have different clocks."""

    NEAREST = "Nearest sample of B"
    LINEAR = "Interpolate B between its samples"


class CalculationError(Exception):
    """The calculation would not mean anything. The message is shown to the user."""


@dataclass(frozen=True)
class Calculation:
    operation: Operation
    a: Series
    b: Series | None = None
    alignment: Alignment = Alignment.NEAREST
    # Length of the moving average: seconds of A's clock, or samples without a clock.
    window: float = 0.0


def needs_alignment(a: Series, b: Series) -> bool:
    return a.stream is not b.stream


def calculate(request: Calculation, channel_id: str) -> Channel:
    a, b = request.a, request.b
    operation = request.operation
    notes = check_kinds(a, b) if operation.needs_b and b else check_kinds(a)
    if operation.needs_b:
        if b is None:
            raise CalculationError("Choose channel B.")
        if a.channel is b.channel:
            raise CalculationError("Choose two different channels.")
        if a.timeline.segment is not b.timeline.segment:
            raise CalculationError("The channels are in different recording segments.")
        unit, more = _result_unit(operation, a.channel.original_unit, b.channel.original_unit)
        notes += more
        if needs_alignment(a, b):
            other, how = match_samples(a, b, request.alignment)
        else:
            other, how = b.numbers, "Both values are from the same sample."
        values, label, method = _combine(operation, a, b, other)
        method += f" {how}"
        inputs = (a.name, b.name)
    elif operation is Operation.RATE:
        values, unit = _rate(a)
        label = f"Rate of {a.name}"
        method = "Change from the previous sample divided by the time between them."
        inputs = (a.name,)
    else:
        values = _average(a, request.window)
        unit = a.channel.original_unit
        length = f"{request.window:g} {_window_unit(a)}"
        label = f"Average of {a.name}, {length}"
        method = (
            f"Mean of the samples within a window of {length} centred on each sample. "
            "The window is shorter at the ends and beside gaps."
        )
        inputs = (a.name,)

    derivation = Derivation(operation.value, inputs, method, tuple(notes), _recipe(request))
    return calculated_channel(a, channel_id, label, unit, values, derivation)


def _recipe(request: Calculation) -> Recipe:
    def source(series: Series) -> str | Recipe:
        made = series.channel.derivation
        return made.recipe if made and made.recipe else series.channel.id

    a, b = request.a, request.b if request.operation.needs_b else None
    return Recipe(
        request.operation.name,
        source(a),
        source(b) if b else None,
        request.alignment.name if b and needs_alignment(a, b) else None,
        request.window if request.operation is Operation.AVERAGE else None,
    )


def recalculate(
    recipe: Recipe, segment: RecordingSegment, channel_id: str
) -> tuple[MeasurementStream, Channel]:
    """Make a channel again from the recorded values. The stream is that of channel A."""
    timeline = Timeline(segment, None)

    def series(source: str | Recipe) -> Series:
        if isinstance(source, Recipe):
            return build_series(timeline, *recalculate(source, segment, channel_id))
        for stream in segment.streams:
            for channel in stream.channels:
                if channel.id == source:
                    return build_series(timeline, stream, channel)
        raise CalculationError(f"The log has no channel {source}.")

    try:
        operation = Operation[recipe.operation]
        alignment = Alignment[recipe.alignment] if recipe.alignment else Alignment.NEAREST
    except KeyError as error:
        raise CalculationError(f"This version does not know the calculation {error}.") from None
    a = series(recipe.a)
    b = series(recipe.b) if recipe.b else None
    request = Calculation(operation, a, b, alignment, recipe.window or 0.0)
    return a.stream, calculate(request, channel_id)


def calculated_channel(
    a: Series,
    channel_id: str,
    label: str,
    unit: str | None,
    values: np.ndarray,
    derivation: Derivation,
) -> Channel:
    """A channel with one calculated value for each sample of `a`."""
    usable = np.isfinite(values)
    if not usable.any():
        raise CalculationError("No sample could be calculated from these channels.")
    if lost := int((np.isfinite(a.numbers) & ~usable).sum()):
        note = f"{lost} of {len(values)} samples could not be calculated."
        derivation = replace(derivation, notes=(*derivation.notes, note))
    return Channel(
        id=channel_id,
        stream_id=a.stream.id,
        column=a.channel.column,
        label_parts=(),
        display_label=label,
        original_unit=unit,
        group_id=None,
        field_id=None,
        location_id=None,
        measurement_type=MeasurementType.CONTINUOUS,
        values=[_value(v) for v in values],
        derivation=derivation,
    )


def _value(number: float) -> ParsedValue:
    if not np.isfinite(number):
        return ParsedValue("", ValueStatus.MISSING)
    # Ten digits hide binary rounding such as 2.2000000000000455.
    return ParsedValue(f"{number:.10g}", ValueStatus.NUMERIC, float(number))


def check_kinds(*inputs: Series) -> list[str]:
    notes = []
    for item in inputs:
        if not item.is_numeric:
            raise CalculationError(f"{item.name} has no numbers to calculate with.")
        if item.channel.measurement_type is not MeasurementType.CONTINUOUS:
            notes.append(
                f"It is not known what kind of number {item.name} holds. "
                "The result means nothing if it is a code or a state."
            )
    return notes


def _result_unit(
    operation: Operation, a: str | None, b: str | None
) -> tuple[str | None, list[str]]:
    notes = []
    if (a is None) != (b is None):
        notes.append("One of the channels has no unit, so check that they can be combined.")
    elif a is None:
        notes.append("The channels have no units, so check that they measure the same thing.")
    if operation is not Operation.RATIO and a and b and a != b:
        raise CalculationError(f"The units differ: {a} and {b}. Units are never converted.")
    if operation is Operation.DIFFERENCE:
        return a or b, notes
    if any(u and u.strip().casefold() in _NO_TRUE_ZERO for u in (a, b)):
        raise CalculationError(
            "Percentages and ratios of temperatures in °C or °F mean nothing, because their "
            "zero is arbitrary. Use the difference."
        )
    if operation is Operation.PERCENT:
        return "%", notes
    return (None if a == b else f"{a or 'no unit'} per {b or 'no unit'}"), notes


def _combine(
    operation: Operation, a: Series, b: Series, other: np.ndarray
) -> tuple[np.ndarray, str, str]:
    top = a.numbers
    if operation is Operation.DIFFERENCE:
        return top - other, f"{a.name} - {b.name}", "A minus B."
    divisor = np.where(other == 0, np.nan, other)
    if operation is Operation.RATIO:
        return top / divisor, f"{a.name} / {b.name}", "A divided by B."
    return (
        (top - other) / np.abs(divisor) * 100,
        f"{a.name} vs {b.name}",
        "A minus B, in percent of the size of B.",
    )


def match_samples(
    a: Series,
    b: Series,
    alignment: Alignment,
    shift: float = 0.0,
    names: tuple[str, str] = ("A", "B"),
) -> tuple[np.ndarray, str]:
    """B's values at A's samples, and a description of how they were matched.

    `shift` is added to B's times first. `names` are used in the description.
    """
    if a.time is None or b.time is None or clock_of(a.stream) != clock_of(b.stream):
        raise CalculationError(
            "The channels have no common clock, so their samples cannot be matched."
        )
    for item in (a, b):
        known = item.time[np.isfinite(item.time)]
        if (np.diff(known) < 0).any():
            raise CalculationError(
                f"The clock of {item.name} runs backwards, so its samples cannot be matched."
            )
    rows = np.flatnonzero(np.isfinite(b.time))
    times = b.time[rows] + shift
    result = np.full(len(a.time), np.nan)
    known = np.flatnonzero(np.isfinite(a.time))
    after = np.searchsorted(times, a.time[known])  # first sample of B at or after A's time

    if alignment is Alignment.LINEAR:
        for target, right in zip(known, after):
            moment = a.time[target]
            if right < len(rows) and times[right] == moment:
                result[target] = b.numbers[rows[right]]
            elif 0 < right < len(rows):
                i, j = rows[right - 1], rows[right]
                # Only between two consecutive samples without a gap.
                if j == i + 1 and b.linked[i]:
                    share = (moment - times[right - 1]) / (times[right] - times[right - 1])
                    result[target] = b.numbers[i] + share * (b.numbers[j] - b.numbers[i])
        return result, (
            f"{names[1]} is interpolated linearly between its two surrounding samples."
        )

    summary = summarise_intervals(b.stream)
    limit = summary.median if summary else 0.0
    farthest = 0.0
    for target, right in zip(known, after):
        around = [k for k in (right - 1, right) if 0 <= k < len(rows)]
        nearest = min(around, key=lambda k: abs(times[k] - a.time[target]))
        distance = abs(times[nearest] - a.time[target])
        if distance <= limit:
            result[target] = b.numbers[rows[nearest]]
            farthest = max(farthest, distance)
    unit = a.stream.time_axis.display_unit
    return result, (
        f"{names[1]} is its nearest sample, measured up to {farthest:.2f} {unit} from {names[0]}."
    )


def _rate(a: Series) -> tuple[np.ndarray, str]:
    if a.time is None:
        raise CalculationError(f"{a.name} has no clock, so its rate of change is not known.")
    values = np.full(len(a.numbers), np.nan)
    steps = np.diff(a.time)
    usable = a.linked & (steps > 0)
    values[1:][usable] = np.diff(a.numbers)[usable] / steps[usable]
    return values, rate_unit(a)


def rate_unit(a: Series) -> str:
    clock = a.stream.time_axis.display_unit if a.time is not None else "sample"
    return f"{a.channel.original_unit or 'no unit'} per {clock}"


def _window_unit(a: Series) -> str:
    return "samples" if a.time is None else a.stream.time_axis.display_unit


def _average(a: Series, window: float) -> np.ndarray:
    if window <= 0:
        raise CalculationError("The window must be longer than zero.")
    values = np.full(len(a.numbers), np.nan)
    position = np.arange(len(a.numbers), dtype=float) if a.time is None else a.time
    present = np.isfinite(a.numbers) & np.isfinite(position)
    # The window never reaches across a gap or a backward jump of the clock.
    edges = [0, *(np.flatnonzero(~a.linked) + 1), len(values)]
    for start, end in zip(edges[:-1], edges[1:]):
        rows = start + np.flatnonzero(present[start:end])
        where, numbers = position[rows], a.numbers[rows]
        # The margin keeps binary rounding from dropping a sample exactly on the edge.
        first = np.searchsorted(where, where - window / 2 - 1e-9)
        last = np.searchsorted(where, where + window / 2 + 1e-9, side="right")
        for row, low, high in zip(rows, first, last):
            values[row] = numbers[low:high].mean()
    return values
