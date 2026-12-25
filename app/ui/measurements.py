"""Tables of statistics for the ticked channels."""

from __future__ import annotations

from collections.abc import Sequence

from app.analysis.graph_data import Series
from app.analysis.statistics import (
    Selection,
    numeric_statistics,
    sample_counts,
    state_statistics,
)
from app.ui.tables import TableData

_NUMERIC_HEADERS = (
    "Channel", "Unit", "Min", "Min at", "Max", "Max at", "Range", "Mean (samples)",
    "Mean (time)", "Median", "Std dev", "First", "Last", "Numbers", "Missing", "Not numeric",
)


def number(value: float | None) -> str:
    """Two decimals, or more digits for small numbers."""
    if value is None:
        return "-"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.2f}" if abs(value) >= 1 else f"{value:.3g}"


def numeric_table(series: Sequence[Series], selection: Selection | None) -> TableData:
    rows = []
    for item in series:
        if not item.is_numeric:
            continue
        counts = sample_counts(item, selection)
        result = numeric_statistics(item, selection)
        valid = result.valid if result else 0
        ending = (str(valid), str(counts.missing), str(counts.total - counts.missing - valid))
        start = (item.name, item.channel.original_unit or "")
        if result is None:
            rows.append((*start, *("-" for _ in range(11)), *ending))
            continue
        rows.append(
            (
                *start,
                number(result.minimum),
                item.moment(result.minimum_at),
                number(result.maximum),
                item.moment(result.maximum_at),
                number(result.range),
                number(result.mean),
                number(result.time_mean),
                number(result.median),
                number(result.deviation),
                number(result.first),
                number(result.last),
                *ending,
            )
        )
    columns = frozenset(range(2, len(_NUMERIC_HEADERS)))
    return TableData(_NUMERIC_HEADERS, rows, numeric_columns=columns)


def states_table(series: Sequence[Series], selection: Selection | None) -> TableData:
    rows = []
    for item in series:
        if not item.is_numeric and item.drawing is None:
            total = sample_counts(item, selection).total
            rows.append((item.name, f"Not listed: {item.not_drawn_reason}", str(total), "-", "-"))
            continue
        unit = item.stream.time_axis.display_unit if item.time is not None else ""
        for state in state_statistics(item, selection):
            duration = "-" if state.duration is None else f"{state.duration:.2f} {unit}"
            rows.append(
                (item.name, state.state, str(state.samples), duration, str(state.entries))
            )
    return TableData(
        ("Channel", "State", "Samples", "Time in state", "Changes to it"),
        rows,
        numeric_columns=frozenset({2, 3, 4}),
    )
