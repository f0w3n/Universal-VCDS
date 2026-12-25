"""Write selected channels to a new CSV file."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from app.analysis.graph_data import Series, usable_axis
from app.analysis.statistics import Selection, selected
from app.core.models import ImportDocument


class ExportError(Exception):
    pass


def export_csv(
    target: Path,
    document: ImportDocument,
    series: Sequence[Series],
    selection: Selection | None = None,
) -> int:
    """Write one row per source row and return the number of rows.

    Cells are copied exactly as they stand in the source, with its delimiter. Each
    stream keeps its own time column. Where a stream's sample lies outside the
    selection, both its time and its values are left empty.
    """
    if not series:
        raise ExportError("No channels were chosen.")
    timeline = series[0].timeline
    if any(s.timeline is not timeline for s in series):
        raise ExportError("Channels from different recording segments cannot share a file.")
    if target.exists() and target.samefile(document.path):
        raise ExportError("The original log is never overwritten. Choose another file name.")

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
            columns.append(_cells(item.channel.values, inside))

    rows = [row for row, keep in zip(zip(*columns), chosen) if keep]
    # The BOM lets Excel recognise UTF-8.
    with target.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=document.delimiter or ",")
        writer.writerow(headers)
        writer.writerows(rows)
    return len(rows)


def _cells(values, inside: list[bool]) -> list[str]:
    return [v.raw.strip() if keep else "" for v, keep in zip(values, inside)]
