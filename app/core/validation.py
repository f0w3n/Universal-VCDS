"""Checks on imported segments. They only report: values are never changed."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from statistics import median

from app.core.models import (
    ImportDiagnostic,
    MeasurementStream,
    RecordingSegment,
    Severity,
    ValueStatus,
)

# An interval this many times the median counts as a gap in the recording.
GAP_FACTOR = 5.0
# Intervals outside median +/- this share count as irregular.
IRREGULAR_SHARE = 0.5


@dataclass(frozen=True)
class IntervalSummary:
    minimum: float
    median: float
    maximum: float


def sample_intervals(stream: MeasurementStream) -> list[tuple[int, float]]:
    """(row index, step from the previous readable timestamp)."""
    if stream.time_axis is None:
        return []
    steps = []
    previous: float | None = None
    for index, number in enumerate(stream.time_axis.numbers):
        if number is None:
            continue
        if previous is not None:
            steps.append((index, number - previous))
        previous = number
    return steps


def summarise_intervals(stream: MeasurementStream) -> IntervalSummary | None:
    steps = [s for _, s in sample_intervals(stream) if s > 0]
    if not steps:
        return None
    return IntervalSummary(min(steps), median(steps), max(steps))


def validate_segment(segment: RecordingSegment) -> list[ImportDiagnostic]:
    found: list[ImportDiagnostic] = []
    if not segment.data_rows:
        found.append(
            ImportDiagnostic(
                Severity.WARNING,
                "NO_DATA_ROWS",
                "The segment has a header but no measurements.",
                row=segment.header_end,
            )
        )
        return found
    for stream in segment.streams:
        found += _check_time(segment, stream)
    found += _check_offsets(segment)
    found += _check_channels(segment)
    return found


def _check_time(segment: RecordingSegment, stream: MeasurementStream) -> list[ImportDiagnostic]:
    axis = stream.time_axis
    if axis is None:
        return [
            ImportDiagnostic(
                Severity.WARNING,
                "NO_TIME_AXIS",
                f"{stream.label} has no time column. Its samples can only be numbered.",
            )
        ]
    if not axis.is_usable:
        if all(v.status is ValueStatus.MISSING for v in axis.values) and not stream.channels:
            return []  # a group that was not running
        if any(v.status is ValueStatus.AMBIGUOUS for v in axis.values):
            return []  # already reported as AMBIGUOUS_DECIMAL
        return [
            ImportDiagnostic(
                Severity.WARNING,
                "TIME_NOT_NUMERIC",
                f"{stream.label}: the time column has no usable values. "
                "Its samples can only be numbered.",
                column=axis.column,
            )
        ]

    found = []
    lines = [r.line for r in segment.data_rows]

    def report(severity: Severity, code: str, message: str, index: int) -> None:
        text = f"{stream.label}: {message}"
        found.append(ImportDiagnostic(severity, code, text, lines[index], axis.column))

    unreadable = [i for i, v in enumerate(axis.values) if v.number is None]
    if unreadable:
        text = f"{len(unreadable)} sample(s) have a missing or invalid time."
        report(Severity.WARNING, "INVALID_TIME", text, unreadable[0])

    steps = sample_intervals(stream)
    duplicates = [i for i, s in steps if s == 0]
    reversals = [i for i, s in steps if s < 0]
    if duplicates:
        text = f"{len(duplicates)} timestamp(s) repeat the previous one."
        report(Severity.WARNING, "DUPLICATE_TIME", text, duplicates[0])
    if reversals:
        text = f"time runs backwards at {len(reversals)} point(s)."
        report(Severity.WARNING, "REVERSED_TIME", text, reversals[0])

    summary = summarise_intervals(stream)
    if summary is None:
        return found
    typical = summary.median
    gaps = [(i, s) for i, s in steps if s > GAP_FACTOR * typical]
    if gaps:
        longest = max(s for _, s in gaps)
        text = (
            f"{len(gaps)} gap(s) in the recording, the longest {longest:.2f} "
            f"against a typical interval of {typical:.2f}."
        )
        report(Severity.WARNING, "TIME_GAP", text, gaps[0][0])
    uneven = [
        i
        for i, s in steps
        if 0 < s <= GAP_FACTOR * typical and abs(s - typical) > IRREGULAR_SHARE * typical
    ]
    if uneven:
        text = f"{len(uneven)} sampling interval(s) differ clearly from the typical {typical:.2f}."
        report(Severity.INFO, "IRREGULAR_INTERVAL", text, uneven[0])
    return found


def _check_offsets(segment: RecordingSegment) -> list[ImportDiagnostic]:
    """Rows look simultaneous but are not when each stream has its own clock."""
    axes = [s.time_axis.numbers for s in segment.streams if s.time_axis and s.time_axis.is_usable]
    if len(axes) < 2:
        return []
    largest = 0.0
    for row in zip(*axes):
        known = [t for t in row if t is not None]
        if len(known) > 1:
            largest = max(largest, max(known) - min(known))
    if largest == 0:
        return []
    return [
        ImportDiagnostic(
            Severity.INFO,
            "SEPARATE_TIME_AXES",
            f"The {len(axes)} streams have their own time axes. Values on the same row were "
            f"measured up to {largest:.2f} apart.",
        )
    ]


def _check_channels(segment: RecordingSegment) -> list[ImportDiagnostic]:
    found = []
    names = Counter(c.display_label for c in segment.channels)
    for name, count in names.items():
        if count > 1:
            found.append(
                ImportDiagnostic(
                    Severity.INFO,
                    "DUPLICATE_NAME",
                    f'"{name}" occurs {count} times. The channels were kept separate.',
                )
            )
    messages = {
        "NO_VALUES": (Severity.WARNING, "has no values."),
        "UNNAMED": (Severity.WARNING, "has no name in the source."),
        "INVALID_VALUES": (Severity.WARNING, "contains damaged numbers; they were marked invalid."),
        "MIXED_VALUES": (Severity.WARNING, "contains both numbers and text."),
        "LEADING_ZERO_CODES": (
            Severity.INFO,
            "has values with leading zeros; they were kept as text codes.",
        ),
        "NUMERIC_TYPE_UNDETERMINED": (
            Severity.INFO,
            "holds whole numbers without a unit; it could be a state, a counter or a measurement.",
        ),
        "CLOCK_TEXT": (Severity.INFO, "holds clock times and is not used as a time axis."),
    }
    for channel in segment.channels:
        for flag in channel.quality_flags:
            if flag in messages:
                severity, text = messages[flag]
                found.append(
                    ImportDiagnostic(
                        severity, flag, f'"{channel.display_label}" {text}', column=channel.column
                    )
                )
        if channel.missing_count and "NO_VALUES" not in channel.quality_flags:
            found.append(
                ImportDiagnostic(
                    Severity.INFO,
                    "MISSING_VALUES",
                    f'"{channel.display_label}" is missing {channel.missing_count} of '
                    f"{len(channel.values)} samples.",
                    column=channel.column,
                )
            )
    return found
