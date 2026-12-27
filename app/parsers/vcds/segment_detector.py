"""Locate header blocks. Each one starts a new recording segment."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import Enum

from app.core.models import ImportDiagnostic, RawRow, Severity
from app.parsers.vcds import tokens
from app.parsers.vcds.value_parser import looks_numeric

# A complete VCDS header is seven rows; allow one extra blank line.
_MAX_HEADER_ROWS = 8


class Layout(Enum):
    GROUPED = "grouped header (Marker/STAMP on the unit row)"
    PER_CHANNEL = "field header (Marker/TIME above the channel names)"
    GENERIC = "single header row"


@dataclass
class HeaderBlock:
    """Row positions are indexes into the row list, not source line numbers."""

    layout: Layout
    start: int
    end: int
    group_row: int | None
    placeholder_row: int | None
    name_rows: list[int]
    unit_row: int | None
    time_columns: list[int]
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)


def find_headers(rows: list[RawRow]) -> list[HeaderBlock]:
    blocks: list[HeaderBlock] = []
    for index in range(1, len(rows)):
        if not _is_anchor(rows, index):
            continue
        first_free = blocks[-1].end + 1 if blocks else 0
        blocks.append(_build(rows, index, first_free))
    return blocks


def _is_anchor(rows: list[RawRow], index: int) -> bool:
    """STAMP directly below TIME in the same column occurs only in headers."""
    above = rows[index - 1]
    return any(
        tokens.is_stamp(cell) and tokens.is_time(above.cell(column))
        for column, cell in enumerate(rows[index].cells)
    )


def _build(rows: list[RawRow], stamp: int, first_free: int) -> HeaderBlock:
    diagnostics: list[ImportDiagnostic] = []
    time_columns = [c for c, cell in enumerate(rows[stamp].cells) if tokens.is_stamp(cell)]
    data_follows = stamp + 1 < len(rows) and looks_numeric(rows[stamp + 1].cell(time_columns[0]))

    if any(tokens.is_marker(c) for c in rows[stamp].cells):
        grouped = True
    elif any(tokens.is_marker(c) for c in rows[stamp - 1].cells):
        grouped = False
    else:
        grouped = data_follows
        diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "HEADER_LAYOUT_UNCERTAIN",
                "The header has no Marker column, so its layout was inferred from where "
                "the data starts. Check the channel names and units.",
                row=rows[stamp].line,
            )
        )

    group_row = _find_group_row(rows, stamp, first_free)
    if grouped:
        top = stamp - 2 if group_row is None else group_row + 1
        name_rows = [i for i in range(max(top, first_free), stamp) if not is_data_like(rows[i])]
        placeholder_row, unit_row, end = None, stamp, stamp
    else:
        name_rows, placeholder_row = [stamp], stamp - 1
        has_unit_row = stamp + 1 < len(rows) and not data_follows
        unit_row = stamp + 1 if has_unit_row else None
        end = stamp + 1 if has_unit_row else stamp
        if not has_unit_row:
            diagnostics.append(
                ImportDiagnostic(
                    Severity.WARNING,
                    "NO_UNIT_ROW",
                    "The header has no unit row.",
                    row=rows[stamp].line,
                )
            )

    top_row = min([stamp - 1, *name_rows] + ([group_row] if group_row is not None else []))
    start = _find_start(rows, stamp, top_row, first_free, time_columns)
    return HeaderBlock(
        Layout.GROUPED if grouped else Layout.PER_CHANNEL,
        start,
        end,
        group_row,
        placeholder_row,
        name_rows,
        unit_row,
        time_columns,
        diagnostics,
    )


def align_names(
    rows: list[RawRow], block: HeaderBlock, body: list[RawRow]
) -> tuple[list[RawRow], HeaderBlock]:
    """Put the names of a grouped header above their values.

    When Group A is not running, VCDS writes the names and units of the groups after it further to
    the right than their values. The group row is still right. The names are moved only if the
    times in the data confirm it; otherwise nothing in the header can be trusted.
    Returns the rows and the header to read names from. The given ones are not changed.
    """
    if block.layout is not Layout.GROUPED or block.group_row is None:
        return rows, block
    groups = [
        c for c, cell in enumerate(rows[block.group_row].cells)
        if tokens.GROUP_LETTER.fullmatch(cell.strip())
    ]
    times = block.time_columns
    data = [r for r in body if is_data_like(r)]
    if not groups or groups == times or not data:
        return rows, block

    aligned = list(rows)
    fits = len(groups) == len(times)
    for index in range(block.group_row + 1, block.end + 1):
        cells = _move_groups(rows[index].cells, times, groups) if fits else None
        fits = cells is not None
        if cells is not None:
            aligned[index] = replace(rows[index], cells=cells)
    if fits and _are_clocks(data, groups) and not _are_clocks(data, times):
        found = ImportDiagnostic(
            Severity.WARNING,
            "HEADER_SHIFTED",
            "The names and units in the header were not above their values. They were placed by "
            "the group row, and the times in the data confirm it.",
            row=rows[block.end].line,
        )
        return aligned, replace(
            block, time_columns=groups, diagnostics=[*block.diagnostics, found]
        )
    found = ImportDiagnostic(
        Severity.ERROR,
        "HEADER_MISALIGNED",
        "The groups and the time columns of the header are in different places, so it is not "
        "certain which name belongs to which value.",
        row=rows[block.end].line,
        suggestion="Record the log again with VCDS, or keep it as a sample for a new test case.",
        needs_decision=True,
    )
    return rows, replace(block, diagnostics=[*block.diagnostics, found])


def _move_groups(
    cells: Sequence[str], sources: list[int], targets: list[int]
) -> tuple[str, ...] | None:
    """Move each group's cells to its new column. None if a name would be lost."""
    width = max(len(cells), targets[-1] + max(len(cells) - sources[-1], 0))
    before = min(sources[0], targets[0])
    if any(c.strip() for c in cells[before : sources[0]]):
        return None
    moved = [*cells[:before], *[""] * (width - len(cells[:before]))]
    ends = zip([*sources[1:], len(cells)], [*targets[1:], width])
    for source, target, (source_end, target_end) in zip(sources, targets, ends):
        for offset, cell in enumerate(cells[source:source_end]):
            if target + offset < target_end:
                moved[target + offset] = cell
            elif cell.strip():
                return None
    return tuple(moved)


def _are_clocks(data: list[RawRow], columns: list[int]) -> bool:
    """Whether these columns are empty or increase like elapsed time, and one is not empty."""
    found = False
    for column in columns:
        texts = [t for r in data if (t := r.cell(column).strip())]
        if not texts:
            continue
        numbers = [float(t.replace(",", ".")) for t in texts if looks_numeric(t)]
        rising = sum(b > a for a, b in zip(numbers, numbers[1:]))
        if len(numbers) * 2 < len(texts) or rising * 2 <= len(numbers):
            return False
        found = True
    return found


def is_data_like(row: RawRow) -> bool:
    filled = [c for c in row.cells if c.strip()]
    return bool(filled) and sum(looks_numeric(c) for c in filled) * 2 >= len(filled)


def _find_group_row(rows: list[RawRow], stamp: int, first_free: int) -> int | None:
    for index in range(stamp - 1, max(first_free, stamp - 5) - 1, -1):
        for cell in rows[index].cells:
            text = cell.strip()
            if tokens.GROUP_LETTER.fullmatch(text) or tokens.GROUP_NUMBER.fullmatch(text):
                return index
    return None


def _find_start(
    rows: list[RawRow], stamp: int, top_row: int, first_free: int, time_columns: list[int]
) -> int:
    lowest = max(first_free, stamp - _MAX_HEADER_ROWS)
    for index in range(top_row - 1, lowest - 1, -1):
        if tokens.is_session_row(rows[index].cells):
            return index
    # Without a session row accept only blank lines and a controller row. Anything
    # else could be a damaged data row of the previous segment.
    start = top_row
    for index in range(top_row - 1, lowest - 1, -1):
        row = rows[index]
        controller = row.cell(0).strip() and not row.cell(time_columns[0]).strip()
        if not row.is_blank and (not controller or is_data_like(row)):
            break
        start = index
    return start


def find_generic_header(rows: list[RawRow]) -> HeaderBlock | None:
    """A plain table: one row of labels, optionally units, then mostly numbers."""
    filled = [i for i, r in enumerate(rows) if not r.is_blank]
    if len(filled) < 2:
        return None
    header, second = filled[0], filled[1]
    labels = [c for c in rows[header].cells if c.strip()]
    if len(labels) < 2 or any(looks_numeric(c) for c in labels):
        return None
    unit_row = None
    first_data = second
    if len(filled) > 2 and not any(looks_numeric(c) for c in rows[second].cells):
        if is_data_like(rows[filled[2]]):
            unit_row, first_data = second, filled[2]
    if not is_data_like(rows[first_data]):
        return None
    return HeaderBlock(
        Layout.GENERIC,
        start=0,
        end=unit_row if unit_row is not None else header,
        group_row=None,
        placeholder_row=None,
        name_rows=[header],
        unit_row=unit_row,
        time_columns=[
            c
            for c, cell in enumerate(rows[header].cells)
            if tokens.is_time(split_label_unit(cell)[0])
        ],
    )


def split_label_unit(label: str) -> tuple[str, str | None]:
    """'Speed [km/h]' -> ('Speed', 'km/h'). Used for generic tables only."""
    text = label.strip()
    for opening, closing in ("[]", "()"):
        if text.endswith(closing) and opening in text:
            name, _, unit = text[:-1].rpartition(opening)
            if name.strip() and unit.strip():
                return name.strip(), unit.strip()
    return text, None
