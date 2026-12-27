"""Write selected channels or events to a new CSV file."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from app.analysis.events import Event
from app.analysis.graph_data import Series, usable_axis
from app.analysis.statistics import Selection, selected
from app.core.models import DecimalConvention, ImportDocument


class ExportError(Exception):
    pass


def refuse_original(target: Path, originals: Sequence[Path]) -> None:
    """Raise ExportError if saving to `target` would replace a log."""
    if target.exists() and any(p.exists() and target.samefile(p) for p in originals):
        raise ExportError("The original log is never overwritten. Choose another file name.")


def export_csv(
    target: Path,
    document: ImportDocument,
    series: Sequence[Series],
    selection: Selection | None = None,
) -> int:
    """Write one row per source row and return the number of rows.

    Recorded cells are copied exactly as they stand in the source, with its delimiter.
    Calculated values use the same decimal separator. Each stream keeps its own time column.
    Where a stream's sample lies outside the selection, both its time and its values are left
    empty.
    """
    if not series:
        raise ExportError("No channels were chosen.")
    timeline = series[0].timeline
    if any(s.timeline is not timeline for s in series):
        raise ExportError("Channels from different recording segments cannot share a file.")
    segment = timeline.segment
    headers = ["Source line"]
    columns: list[list[str]] = [[str(r.line) for r in segment.data_rows]]
    if segment.markers:
        values = {m.row: m.value for m in segment.markers}
        headers.append("Marker")
        columns.append([values.get(r.line, "") for r in segment.data_rows])
    chosen = [False] * len(segment.data_rows)
    for stream in segment.streams:
        own = [s for s in series if s.stream is stream]
        if not own:
            continue
        inside = selected(own[0], selection).tolist()
        chosen = [a or b for a, b in zip(chosen, inside)]
        if axis := usable_axis(stream):
            headers.append(f"Time [{axis.display_unit}] ({stream.label})")
            columns.append(_cells(axis.values, inside))
        for item in own:
            unit = item.channel.original_unit
            headers.append(f"{item.name} [{unit}]" if unit else item.name)
            cells = _cells(item.channel.values, inside)
            if item.channel.derivation and segment.decimal is DecimalConvention.COMMA:
                cells = [c.replace(".", ",") for c in cells]
            columns.append(cells)

    rows = [row for row, keep in zip(zip(*columns), chosen) if keep]
    _write(target, document, [headers, *rows])
    return len(rows)


def export_events(target: Path, document: ImportDocument, events: Sequence[Event]) -> None:
    rows = [
        ["Event", "Segment", "Source line", "Channel", "Time", "Time unit", "Value", "Details",
         "Comment"]
    ]
    for event in events:
        time, unit = event.time or ("", "")
        text = f"{time:.10g}" if unit else ""
        if event.segment.decimal is DecimalConvention.COMMA:
            text = text.replace(".", ",")
        rows.append(
            [event.kind.value, event.segment.id, str(event.line), event.channel_name, text, unit,
             event.value, event.details, event.comment]
        )
    _write(target, document, rows)


def _write(target: Path, document: ImportDocument, rows: Sequence[Sequence[str]]) -> None:
    refuse_original(target, [document.path])
    # The BOM lets Excel recognise UTF-8.
    with target.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file, delimiter=document.delimiter or ",").writerows(rows)


def _cells(values, inside: list[bool]) -> list[str]:
    return [v.raw.strip() if keep else "" for v, keep in zip(values, inside)]
