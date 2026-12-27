"""Assemble the import stages into recording segments."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.models import (
    Channel,
    ColumnInfo,
    ColumnRole,
    DecimalConvention,
    FileClass,
    ImportDiagnostic,
    MarkerEvent,
    MeasurementStream,
    RawRow,
    RecordingSegment,
    Severity,
    TimeAxis,
    TimeKind,
)
from app.parsers.vcds import tokens
from app.parsers.vcds.csv_inspector import Inspection, inspect
from app.parsers.vcds.detector import classify
from app.parsers.vcds.header_parser import (
    HeaderColumn,
    parse_columns,
    parse_context,
    parse_groups,
)
from app.parsers.vcds.segment_detector import (
    HeaderBlock,
    Layout,
    align_names,
    find_generic_header,
    find_headers,
    is_data_like,
)
from app.parsers.vcds.value_parser import detect_decimal, is_clock, parse_channel, parse_value


@dataclass
class ParseResult:
    inspection: Inspection
    file_class: FileClass = FileClass.UNKNOWN
    decimal: DecimalConvention = DecimalConvention.NONE
    segments: list[RecordingSegment] = field(default_factory=list)
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)


def parse(
    data: bytes,
    filename: str,
    encoding: str | None = None,
    delimiter: str | None = None,
    decimal: DecimalConvention | None = None,
) -> ParseResult:
    inspection = inspect(data, encoding, delimiter)
    result = ParseResult(inspection, diagnostics=list(inspection.diagnostics))
    rows = inspection.rows
    if not rows or any(d.needs_decision for d in inspection.diagnostics):
        return result

    headers = find_headers(rows)
    generic = None if headers else find_generic_header(rows)
    result.file_class = classify(rows, headers, generic, filename)
    if result.file_class is FileClass.GENERIC_CSV and generic:
        headers = [generic]
        result.diagnostics.append(
            ImportDiagnostic(
                Severity.INFO,
                "GENERIC_TABLE",
                "No VCDS header was found. The file was read as a plain table with one header row.",
            )
        )
    if not headers:
        result.diagnostics.append(_not_imported(result.file_class))
        return result

    if any(not r.is_blank for r in rows[: headers[0].start]):
        result.diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "ROWS_BEFORE_HEADER",
                f"Lines 1-{rows[headers[0].start].line - 1} come before the first recognised "
                "header and were not interpreted.",
                row=1,
            )
        )

    ends = [h.start - 1 for h in headers[1:]] + [len(rows) - 1]
    bodies = [rows[h.end + 1 : end + 1] for h, end in zip(headers, ends)]
    if decimal:
        result.decimal, decimals = decimal, [decimal] * len(bodies)
    else:
        result.decimal, decimals = _decimals(bodies, inspection.delimiter, result.diagnostics)
    for number, (header, body, own) in enumerate(zip(headers, bodies, decimals), start=1):
        result.segments.append(_build_segment(f"S{number}", rows, header, body, own))
    return result


def _not_imported(file_class: FileClass) -> ImportDiagnostic:
    if file_class is FileClass.UNKNOWN:
        return ImportDiagnostic(
            Severity.ERROR,
            "UNSUPPORTED_LAYOUT",
            "No supported measuring-log header was found, so nothing was imported.",
            suggestion="If this is a VCDS measuring log, keep it as a sample for a new test case.",
        )
    return ImportDiagnostic(
        Severity.ERROR,
        "NOT_A_TIME_SERIES",
        f"This is not a measuring log ({file_class.value}), so nothing was imported.",
    )


def _decimals(
    bodies: list[list[RawRow]], delimiter: str | None, diagnostics: list[ImportDiagnostic]
) -> tuple[DecimalConvention, list[DecimalConvention]]:
    """The decimal separator of the file and of each segment."""

    def detect(parts: list[list[RawRow]]) -> tuple[DecimalConvention, bool]:
        return detect_decimal((c for p in parts for r in p for c in r.cells), delimiter or ",")

    decimal, stray = detect(bodies)
    if stray or decimal is DecimalConvention.AMBIGUOUS:
        # VCDS continues with points in a log that a spreadsheet program saved with commas.
        found = [detect([body]) for body in bodies]
        used = {d for d, _ in found} - {DecimalConvention.NONE}
        if used == {DecimalConvention.POINT, DecimalConvention.COMMA}:
            names = ", ".join(f"S{n} {d.value}" for n, (d, _) in enumerate(found, start=1))
            diagnostics.append(
                ImportDiagnostic(
                    Severity.INFO,
                    "DECIMAL_BY_SEGMENT",
                    f"The recording segments use different decimal separators ({names}). "
                    "Each was read with its own.",
                )
            )
            for number, (own, own_stray) in enumerate(found, start=1):
                if own_stray:
                    diagnostics.append(_stray_decimals(own, f"In S{number} the"))
            return DecimalConvention.BY_SEGMENT, [d for d, _ in found]
    if decimal is DecimalConvention.AMBIGUOUS:
        diagnostics.append(
            ImportDiagnostic(
                Severity.ERROR,
                "AMBIGUOUS_DECIMAL",
                "It is not clear whether the point or the comma is the decimal separator. "
                "Affected values were not converted to numbers.",
                suggestion="Choose the decimal separator: point or comma.",
                needs_decision=True,
            )
        )
    elif stray:
        diagnostics.append(_stray_decimals(decimal, "The"))
    return decimal, [decimal] * len(bodies)


def _stray_decimals(decimal: DecimalConvention, start: str) -> ImportDiagnostic:
    return ImportDiagnostic(
        Severity.WARNING,
        "MIXED_DECIMAL_SEPARATORS",
        f"{start} decimal separator is the {decimal.value}, but a few values use the other "
        "one. Those values were marked invalid.",
    )


def _build_segment(
    segment_id: str,
    rows: list[RawRow],
    header: HeaderBlock,
    body: list[RawRow],
    decimal: DecimalConvention,
) -> RecordingSegment:
    header_rows = rows[header.start : header.end + 1]
    rows, header = align_names(rows, header, body)
    diagnostics = list(header.diagnostics)
    data_rows: list[RawRow] = []
    unparsed: list[RawRow] = []
    in_header = False
    for row in body:
        if row.is_blank:
            continue
        if tokens.is_session_row(row.cells) or tokens.count_header_tokens(row.cells):
            in_header = True
        elif in_header and is_data_like(row):
            in_header = False
        (unparsed if in_header else data_rows).append(row)
    if unparsed:
        diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "INCOMPLETE_HEADER",
                f"{len(unparsed)} row(s) look like part of a header but do not form a complete "
                "one. They were kept apart from the measurements.",
                row=unparsed[0].line,
            )
        )

    columns = parse_columns(rows, header)
    header_width = len(columns)
    width = max([header_width, *(len(r.cells) for r in data_rows)])
    columns += [HeaderColumn(i, ()) for i in range(header_width, width)]

    marker_column = _marker_column(columns)
    infos: list[ColumnInfo] = []
    channel_columns: list[HeaderColumn] = []
    for column in columns:
        filled = sum(1 for r in data_rows if r.cell(column.index).strip())
        role = _role(column, header, marker_column, filled)
        infos.append(ColumnInfo(column.index, role, column.header_cells, filled))
        if role is ColumnRole.MEASUREMENT:
            channel_columns.append(column)
        elif role is ColumnRole.UNKNOWN:
            diagnostics.append(
                ImportDiagnostic(
                    Severity.WARNING,
                    "UNKNOWN_COLUMN",
                    f"Column {column.index + 1} has {filled} value(s) but no name or unit. "
                    "It was kept as an unknown column.",
                    column=column.index,
                )
            )

    # The group row can run past the last channel, so it does not set the row width.
    used = [c.index for c in columns if c.is_described or c.index in header.time_columns]
    _check_width(data_rows, header_width, max(used) + 1, diagnostics)
    streams = _build_streams(
        segment_id, rows, header, data_rows, channel_columns, marker_column, decimal
    )
    return RecordingSegment(
        id=segment_id,
        header_start=rows[header.start].line,
        header_end=rows[header.end].line,
        data_end=body[-1].line if body else rows[header.end].line,
        layout=header.layout.value,
        context=parse_context(rows, header),
        header_rows=header_rows,
        data_rows=data_rows,
        unparsed_rows=unparsed,
        columns=infos,
        streams=streams,
        markers=_build_markers(segment_id, data_rows, marker_column, streams),
        diagnostics=diagnostics,
        decimal=decimal,
    )


def _marker_column(columns: list[HeaderColumn]) -> int | None:
    for column in columns:
        if any(tokens.is_marker(c) for c in column.header_cells):
            return column.index
    return None


def _role(
    column: HeaderColumn, header: HeaderBlock, marker_column: int | None, filled: int
) -> ColumnRole:
    if column.index in header.time_columns:
        return ColumnRole.TIME
    if column.index == marker_column:
        return ColumnRole.MARKER
    if column.is_described:
        return ColumnRole.MEASUREMENT
    return ColumnRole.UNKNOWN if filled else ColumnRole.PLACEHOLDER


def _check_width(
    data_rows: list[RawRow],
    header_width: int,
    used_width: int,
    diagnostics: list[ImportDiagnostic],
) -> None:
    wider = [r for r in data_rows if any(c.strip() for c in r.cells[header_width:])]
    shorter = [r for r in data_rows if len(r.cells) < used_width]
    if wider and len(wider) * 2 >= len(data_rows):
        diagnostics.append(
            ImportDiagnostic(
                Severity.ERROR,
                "DATA_WIDER_THAN_HEADER",
                f"{len(wider)} of {len(data_rows)} rows have more values than the header has "
                "columns. Decimal commas may have been split into separate columns, so the "
                "values cannot be trusted.",
                row=wider[0].line,
                suggestion="Export the log again, or choose another delimiter.",
                needs_decision=True,
            )
        )
    elif wider:
        diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "ROW_TOO_LONG",
                f"{len(wider)} row(s) have more values than the header has columns.",
                row=wider[0].line,
            )
        )
    if shorter:
        diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "ROW_TOO_SHORT",
                f"{len(shorter)} row(s) have fewer columns than the header. "
                "The absent cells count as missing.",
                row=shorter[0].line,
            )
        )


def _build_streams(
    segment_id: str,
    rows: list[RawRow],
    header: HeaderBlock,
    data_rows: list[RawRow],
    channel_columns: list[HeaderColumn],
    marker_column: int | None,
    decimal: DecimalConvention,
) -> list[MeasurementStream]:
    # A channel belongs to the nearest time column on its left.
    owned: dict[int | None, list[HeaderColumn]] = {c: [] for c in header.time_columns}
    for column in channel_columns:
        left = [c for c in header.time_columns if c < column.index]
        owned.setdefault(left[-1] if left else None, []).append(column)

    groups = parse_groups(rows, header)
    ordered = sorted(owned.items(), key=lambda item: -1 if item[0] is None else item[0])
    streams = []
    for number, (time_column, members) in enumerate(ordered, start=1):
        stream_id = f"{segment_id}.{number}"
        axis = None
        if time_column is not None:
            axis = _build_axis(stream_id, rows, header, data_rows, time_column, decimal)
        channels = [_build_channel(stream_id, c, data_rows, decimal) for c in members]
        ids = {c.group_id for c in channels}
        group_id = ids.pop() if len(ids) == 1 else None
        label = next((g.label for g in groups if g.column == time_column), None)
        if label is None:
            label = f"Group {group_id}" if group_id else f"Stream {number}"
            if group_id and len(channels) == 1 and channels[0].field_id:
                label += f" field {channels[0].field_id}"
        streams.append(
            MeasurementStream(
                stream_id, segment_id, label, group_id, axis, marker_column, channels
            )
        )
    return streams


def _build_axis(
    stream_id: str,
    rows: list[RawRow],
    header: HeaderBlock,
    data_rows: list[RawRow],
    column: int,
    decimal: DecimalConvention,
) -> TimeAxis:
    raws = [r.cell(column) for r in data_rows]
    values = [parse_value(r, decimal) for r in raws]
    present = [r for r in raws if r.strip()]
    unit = None
    if header.layout is Layout.GENERIC:
        label = rows[header.name_rows[0]].cell(column).strip()
        kind = TimeKind.UNKNOWN
        if header.unit_row is not None:
            unit = rows[header.unit_row].cell(column).strip() or None
    else:
        # Ross-Tech: this column counts seconds from the start of the log.
        # TIME sits on the row directly above STAMP in both layouts.
        time_row = header.end - 1 if header.layout is Layout.GROUPED else header.name_rows[0] - 1
        label = rows[time_row].cell(column).strip()
        kind = TimeKind.ELAPSED
    if present and all(is_clock(p) for p in present):
        kind = TimeKind.TIMESTAMP
    return TimeAxis(f"{stream_id}.t", column, label, unit, kind, values)


def _build_channel(
    stream_id: str,
    column: HeaderColumn,
    data_rows: list[RawRow],
    decimal: DecimalConvention,
) -> Channel:
    values, kind, flags = parse_channel(
        [r.cell(column.index) for r in data_rows], column.unit, decimal
    )
    label = column.name or column.placeholder or f"Column {column.index + 1}"
    if not column.name:
        flags = [*flags, "UNNAMED"]
    return Channel(
        id=f"{stream_id}.c{column.index}",
        stream_id=stream_id,
        column=column.index,
        label_parts=column.label_parts,
        display_label=label,
        original_unit=column.unit,
        group_id=column.group_id,
        field_id=column.field_id,
        location_id=column.location_id,
        measurement_type=kind,
        values=values,
        quality_flags=flags,
    )


def _build_markers(
    segment_id: str,
    data_rows: list[RawRow],
    marker_column: int | None,
    streams: list[MeasurementStream],
) -> list[MarkerEvent]:
    if marker_column is None:
        return []
    markers = []
    for index, row in enumerate(data_rows):
        value = row.cell(marker_column).strip()
        if not value:
            continue
        times = {}
        for stream in streams:
            if stream.time_axis and (t := stream.time_axis.values[index].number) is not None:
                times[stream.id] = t
        markers.append(
            MarkerEvent(f"{segment_id}.m{len(markers) + 1}", segment_id, row.line, value, times)
        )
    return markers
