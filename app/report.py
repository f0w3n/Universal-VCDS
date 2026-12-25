"""Plain-text import report and the wording it shares with the UI."""

from __future__ import annotations

from itertools import islice

from app.core.models import (
    Channel,
    ColumnRole,
    ImportDiagnostic,
    ImportDocument,
    MeasurementStream,
    RecordingSegment,
    Severity,
    TimeAxis,
    TimeKind,
)
from app.core.validation import summarise_intervals
from app.parsers.vcds.csv_inspector import DELIMITER_NAMES

_PREVIEW_VALUES = 3


def format_report(document: ImportDocument) -> str:
    segments = document.segments
    streams = [s for segment in segments for s in segment.streams]
    axes = [s for s in streams if s.time_axis is not None]
    lines = [
        "UNIVERSAL VCDS - IMPORT REPORT",
        "",
        f"File: {document.filename} ({document.size} bytes)",
        f"Classification: {document.file_class.value}",
        f"Encoding: {_chosen(document.encoding, document.encoding_candidates)}",
        "Delimiter: "
        + _chosen(
            delimiter_name(document.delimiter),
            [delimiter_name(d) for d in document.delimiter_candidates],
        ),
    ]
    if segments:
        lines += [
            f"Decimal convention: {document.decimal.value}",
            "",
            f"Recording segments: {len(segments)}",
            f"Measurement streams: {len(streams)}",
            f"Channels detected: {len(document.channels)}",
            f"Time axes detected: {len(axes)}",
            f"Markers detected: {sum(len(s.markers) for s in segments)}",
            f"Data rows: {sum(len(s.data_rows) for s in segments)}",
        ]
    for number, segment in enumerate(segments, start=1):
        lines += ["", *_segment(number, segment)]

    own = document.diagnostics
    lines += ["", *_diagnostics("Diagnostics", own)] if own else []
    if not document.all_diagnostics:
        lines += ["", "Diagnostics: none"]
    lines += ["", f"Source file modified: {'No' if document.source_unchanged else 'YES'}"]
    if document.needs_decision:
        lines += [
            "",
            "DECISION NEEDED before these values can be used: follow the suggestions above with",
            "--encoding, --delimiter or --decimal, for example --decimal comma.",
        ]
    return "\n".join(lines)


def _chosen(value: str | None, candidates: list[str]) -> str:
    others = [c for c in candidates if c != value]
    text = value or "not determined"
    return f"{text} (other candidates: {', '.join(others)})" if others else text


def delimiter_name(value: str | None) -> str | None:
    return DELIMITER_NAMES.get(value, repr(value)) if value else None


def _segment(number: int, segment: RecordingSegment) -> list[str]:
    context = segment.context
    lines = [
        f"Segment {number}: header lines {segment.header_start}-{segment.header_end}, "
        f"data to line {segment.data_end}, {len(segment.data_rows)} rows",
        f"  Layout: {segment.layout}",
    ]
    for label, value in (
        ("Controller", " / ".join(filter(None, (context.part_number, context.component)))),
        ("Recorded", context.recorded_at),
        ("VCDS version", context.vcds_version),
        ("VCID", "present (not shown)" if context.has_vcid else None),
    ):
        if value:
            lines.append(f"  {label}: {value}")
    for stream in segment.streams:
        lines += ["", *_stream(stream)]
    other = [c for c in segment.columns if c.role in (ColumnRole.UNKNOWN, ColumnRole.PLACEHOLDER)]
    if other:
        text = ", ".join(f"{c.index + 1} ({c.role.value})" for c in other)
        lines += ["", f"  Other columns: {text}"]
    if segment.markers:
        lines += ["", "  Markers:"]
        for marker in segment.markers:
            times = ", ".join(f"{t:.2f}" for t in marker.timestamps.values()) or "no time"
            lines.append(f"    - {marker.value} at line {marker.row} ({times})")
    if segment.diagnostics:
        lines += ["", *("  " + line for line in _diagnostics("Diagnostics", segment.diagnostics))]
    return lines


def axis_unit(axis: TimeAxis) -> str:
    """Unit to show for a time axis. VCDS elapsed time is in seconds."""
    return "s" if axis.kind is TimeKind.ELAPSED else axis.original_unit or "[unit unknown]"


def axis_summary(stream: MeasurementStream) -> str:
    axis = stream.time_axis
    if axis is None or not axis.is_usable:
        return f"none usable (X axis: {stream.x_axis_label})"
    numbers = [n for n in axis.numbers if n is not None]
    return (
        f"{axis.original_label} in column {axis.column + 1}, {axis.kind.value}, "
        f"{min(numbers):.2f} to {max(numbers):.2f} {axis_unit(axis)}"
    )


def interval_summary(stream: MeasurementStream) -> str | None:
    summary = summarise_intervals(stream)
    if summary is None or stream.time_axis is None:
        return None
    return (
        f"min {summary.minimum:.2f}, median {summary.median:.2f}, "
        f"max {summary.maximum:.2f} {axis_unit(stream.time_axis)}"
    )


def channel_identity(channel: Channel) -> str | None:
    if channel.location_id:
        return channel.location_id
    if channel.group_id and channel.field_id:
        return f"group {channel.group_id} field {channel.field_id}"
    return None


def first_values(raws: list[str]) -> str:
    present = (r.strip() for r in raws if r.strip())
    return " | ".join(islice(present, _PREVIEW_VALUES))


def _stream(stream: MeasurementStream) -> list[str]:
    lines = [f"  Stream {stream.id} - {stream.label}"]
    if stream.group_id:
        lines.append(f"    Group: {stream.group_id}")
    lines.append(f"    Time axis: {axis_summary(stream)}")
    if intervals := interval_summary(stream):
        lines.append(f"    Interval: {intervals}")
    if not stream.channels:
        lines.append("    Channels: none")
        return lines
    lines.append("    Channels:")
    lines += [f"      - {_channel(c)}" for c in stream.channels]
    return lines


def _channel(channel: Channel) -> str:
    details = [channel.measurement_type.value, f"{channel.valid_count}/{len(channel.values)} valid"]
    if identity := channel_identity(channel):
        details.insert(0, identity)
    text = f"{channel.display_label} [{channel.original_unit or 'no unit'}] - " + ", ".join(details)
    if preview := first_values([v.raw for v in channel.values]):
        text += f", first values: {preview}"
    return text


def sort_diagnostics(diagnostics: list[ImportDiagnostic]) -> list[ImportDiagnostic]:
    order = [Severity.ERROR, Severity.WARNING, Severity.INFO]
    return sorted(diagnostics, key=lambda d: order.index(d.severity))


def _diagnostics(title: str, diagnostics: list[ImportDiagnostic]) -> list[str]:
    lines = [f"{title}:"]
    for d in sort_diagnostics(diagnostics):
        where = f" (line {d.row})" if d.row else ""
        lines.append(f"  - {d.severity.value.upper()} {d.code}: {d.message}{where}")
        if d.suggestion:
            lines.append(f"      -> {d.suggestion}")
    return lines
