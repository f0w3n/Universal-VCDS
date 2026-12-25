"""Facts about a log, as shown in the windows and in reports."""

from __future__ import annotations

from collections.abc import Iterable

from app.analysis.statistics import Selection
from app.core.models import ImportDocument, RecordingSegment, Severity, TimeKind
from app.report import delimiter_name
from app.ui.measurements import number


def scope(selection: Selection | None, whole: str = "whole log") -> str:
    return f"{number(selection[0])} to {number(selection[1])}" if selection else whole


def information(document: ImportDocument) -> list[tuple[str, str]]:
    segments = document.segments
    controllers = _unique(
        " / ".join(filter(None, (s.context.part_number, s.context.component))) for s in segments
    )
    recorded = _unique(s.context.recorded_at or "" for s in segments)
    durations = [d for s in segments if (d := _duration(s)) is not None]
    problems = sum(1 for d in document.all_diagnostics if d.severity is not Severity.INFO)
    facts = [
        ("File:", document.filename),
        ("Type:", document.file_class.value),
        ("Controller:", "\n".join(controllers)),
        ("Recorded:", "\n".join(recorded)),
        ("Duration:", " + ".join(durations)),
        ("Segments:", str(len(segments))),
        ("Channels:", str(len(document.channels))),
        ("Data rows:", str(sum(len(s.data_rows) for s in segments))),
        (
            "Read as:",
            f"{document.encoding}, {delimiter_name(document.delimiter)} delimiter, "
            f"decimal {document.decimal.value}",
        ),
        ("Warnings:", str(problems)),
    ]
    return [(name, value) for name, value in facts if value]


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


def _duration(segment: RecordingSegment) -> str | None:
    """Span of the recorded times. Only for axes known to count seconds."""
    numbers = [
        n
        for s in segment.streams
        if s.time_axis and s.time_axis.kind is TimeKind.ELAPSED
        for n in s.time_axis.numbers
        if n is not None
    ]
    if not numbers:
        return None
    span = max(numbers) - min(numbers)
    if span < 60:
        return f"{span:.1f} s"
    minutes, seconds = divmod(round(span), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}"
