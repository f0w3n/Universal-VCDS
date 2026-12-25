"""Plain-text import report."""

from __future__ import annotations

from app.core.models import (
    Channel,
    ColumnRole,
    ImportDiagnostic,
    ImportDocument,
    MeasurementStream,
    RecordingSegment,
    Severity,
    TimeKind,
    ValueStatus,
)
from app.core.validation import summarise_intervals

_DELIMITER_NAMES = {",": "comma", ";": "semicolon", "\t": "tab"}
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
            _delimiter(document.delimiter),
            [_delimiter(d) for d in document.delimiter_candidates],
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
        lines += ["", "DECISION NEEDED: see the suggestions above before using these values."]
    return "\n".join(lines)


def _chosen(value: str | None, candidates: list[str]) -> str:
    others = [c for c in candidates if c != value]
    text = value or "not determined"
    return f"{text} (other candidates: {', '.join(others)})" if others else text


def _delimiter(value: str | None) -> str | None:
    return _DELIMITER_NAMES.get(value, repr(value)) if value else None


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


def _stream(stream: MeasurementStream) -> list[str]:
    lines = [f"  Stream {stream.id} - {stream.label}"]
    if stream.group_id:
        lines.append(f"    Group: {stream.group_id}")
    axis = stream.time_axis
    if axis is None or not axis.is_usable:
        lines.append(f"    Time axis: none usable (X axis: {stream.x_axis_label})")
    else:
        numbers = [n for n in axis.numbers if n is not None]
        unit = " s" if axis.kind is TimeKind.ELAPSED else f" {axis.original_unit or '[unit unknown]'}"
        lines.append(
            f"    Time axis: {axis.original_label} in column {axis.column + 1}, "
            f"{axis.kind.value}, {min(numbers):.2f} to {max(numbers):.2f}{unit}"
        )
        if summary := summarise_intervals(stream):
            lines.append(
                f"    Interval: min {summary.minimum:.2f}, median {summary.median:.2f}, "
                f"max {summary.maximum:.2f}{unit}"
            )
    if not stream.channels:
        lines.append("    Channels: none")
        return lines
    lines.append("    Channels:")
    lines += [f"      - {_channel(c)}" for c in stream.channels]
    return lines


def _channel(channel: Channel) -> str:
    identity = channel.location_id or (
        f"group {channel.group_id} field {channel.field_id}"
        if channel.group_id and channel.field_id
        else None
    )
    preview = [v.raw.strip() for v in channel.values if v.status is not ValueStatus.MISSING]
    details = [channel.measurement_type.value, f"{channel.valid_count}/{len(channel.values)} valid"]
    if identity:
        details.insert(0, identity)
    text = f"{channel.display_label} [{channel.original_unit or 'no unit'}] - " + ", ".join(details)
    if preview:
        text += f", first values: {' | '.join(preview[:_PREVIEW_VALUES])}"
    return text


def _diagnostics(title: str, diagnostics: list[ImportDiagnostic]) -> list[str]:
    order = [Severity.ERROR, Severity.WARNING, Severity.INFO]
    lines = [f"{title}:"]
    for d in sorted(diagnostics, key=lambda d: order.index(d.severity)):
        where = f" (line {d.row})" if d.row else ""
        lines.append(f"  - {d.severity.value.upper()} {d.code}: {d.message}{where}")
        if d.suggestion:
            lines.append(f"      -> {d.suggestion}")
    return lines
