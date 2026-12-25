"""Decide what kind of file this is before anything is imported from it."""

from __future__ import annotations

from app.core.models import FileClass, RawRow
from app.parsers.vcds import tokens
from app.parsers.vcds.segment_detector import HeaderBlock

# Ross-Tech documents the names of these exports but not their columns.
_MAP_NAMES = {
    "blockmap-": FileClass.VCDS_CHANNEL_MAP,
    "adphex-": FileClass.VCDS_ADAPTATION,
}


def classify(
    rows: list[RawRow],
    headers: list[HeaderBlock],
    generic: HeaderBlock | None,
    filename: str,
) -> FileClass:
    if headers:
        return FileClass.VCDS_TIME_SERIES
    for prefix, file_class in _MAP_NAMES.items():
        if filename.casefold().startswith(prefix):
            return file_class
    first = next((r for r in rows if not r.is_blank), None)
    if first is None:
        return FileClass.UNKNOWN
    if tokens.normalise(first.cell(0)).startswith("address "):
        if any(tokens.normalise(c) == "adapted from" for c in first.cells):
            return FileClass.VCDS_ADAPTATION
        return FileClass.VCDS_OTHER
    if tokens.is_session_row(first.cells):
        return FileClass.UNKNOWN
    return FileClass.GENERIC_CSV if generic else FileClass.UNKNOWN
