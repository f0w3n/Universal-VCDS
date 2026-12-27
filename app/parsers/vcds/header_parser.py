"""Turn a located header block into column descriptions and metadata."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.models import ControllerContext, RawRow
from app.parsers.vcds import tokens
from app.parsers.vcds.segment_detector import HeaderBlock, Layout, split_label_unit


@dataclass
class HeaderColumn:
    index: int
    header_cells: tuple[str, ...]  # every header row from the group row downwards
    label_parts: tuple[str, ...] = ()
    name: str = ""
    placeholder: str = ""
    unit: str | None = None
    group_id: str | None = None
    field_id: str | None = None
    location_id: str | None = None

    @property
    def is_described(self) -> bool:
        return bool(self.name or self.placeholder or self.unit)


@dataclass
class HeaderGroup:
    """A 'Group A:' block and the column it starts at."""

    column: int
    label: str
    group_id: str | None


def _first_table_row(block: HeaderBlock) -> int:
    candidates = (block.group_row, block.placeholder_row, *block.name_rows, block.end)
    return min(r for r in candidates if r is not None)


def parse_columns(rows: list[RawRow], block: HeaderBlock) -> list[HeaderColumn]:
    first = _first_table_row(block)
    header = rows[first : block.end + 1]
    width = max(len(r.cells) for r in header)
    groups = parse_groups(rows, block)
    columns = []
    for index in range(width):
        column = HeaderColumn(index, tuple(r.cell(index) for r in header))
        columns.append(column)
        if index in block.time_columns:
            continue
        column.label_parts = tuple(rows[r].cell(index) for r in block.name_rows)
        column.name = " ".join(p.strip() for p in column.label_parts if p.strip())
        if block.unit_row is not None:
            column.unit = rows[block.unit_row].cell(index).strip() or None
        if block.layout is Layout.GENERIC and column.unit is None:
            column.name, column.unit = split_label_unit(column.name)
        if block.placeholder_row is not None:
            column.placeholder = rows[block.placeholder_row].cell(index).strip()
        _identify(column, rows, block, groups)
    return columns


def _identify(
    column: HeaderColumn, rows: list[RawRow], block: HeaderBlock, groups: list[HeaderGroup]
) -> None:
    if groups:
        owner = [g for g in groups if g.column <= column.index]
        column.group_id = owner[-1].group_id if owner else None
        return
    if match := tokens.GROUP_FIELD.fullmatch(column.placeholder):
        column.group_id, column.field_id = match[1].zfill(3), match[2]
    if match := tokens.LOCATION_ID.fullmatch(column.placeholder):
        column.location_id = match[1]
    if block.group_row is not None:
        row = rows[block.group_row]
        if match := tokens.GROUP_NUMBER.fullmatch(row.cell(column.index).strip()):
            column.group_id = column.group_id or match[1].zfill(3)
            # The field code sits one cell to the right, above the next time column.
            code = tokens.FIELD_CODE.fullmatch(row.cell(column.index + 1).strip())
            if code and column.field_id is None:
                column.field_id = code[1]


def parse_groups(rows: list[RawRow], block: HeaderBlock) -> list[HeaderGroup]:
    if block.group_row is None:
        return []
    row = rows[block.group_row]
    groups = []
    for index, cell in enumerate(row.cells):
        if match := tokens.GROUP_LETTER.fullmatch(cell.strip()):
            value = row.cell(index + 1).strip()
            number = tokens.LETTER_GROUP_NUMBER.fullmatch(value)
            label = f"Group {match[1]}"
            if value and not number:
                label += f": {value}"  # e.g. "Not Running"
            groups.append(HeaderGroup(index, label, number[1].zfill(3) if number else None))
    return groups


def parse_context(rows: list[RawRow], block: HeaderBlock) -> ControllerContext:
    top = _first_table_row(block)
    preamble = rows[block.start : top]
    context = ControllerContext(original_rows=list(preamble))
    for row in preamble:
        if row.is_blank:
            continue
        if tokens.is_session_row(row.cells):
            _read_session(row, context)
        elif context.part_number is None:
            context.part_number = row.cell(0).strip() or None
            # Column 1 can hold a block type such as ADVMB; the name follows it.
            context.component = row.cell(2).strip() or row.cell(1).strip() or None
    return context


def _read_session(row: RawRow, context: ControllerContext) -> None:
    for index, cell in enumerate(row.cells):
        text = cell.strip()
        if match := tokens.SESSION_CLOCK.fullmatch(text):
            date = [c.strip() for c in row.cells[:index] if c.strip()]
            context.recorded_at = " ".join([*date, match[1]])
            context.has_vcid = "VCID:" in text
        elif match := re.fullmatch(r"VCDS Version:\s*(.+)", text):
            context.vcds_version = match[1]
        elif match := re.fullmatch(r"Data version:\s*(.+)", text):
            context.data_version = match[1]
