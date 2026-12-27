"""Words and patterns that VCDS writes into its header rows.

Only spellings seen in real files or in published descriptions of them are
listed. See docs/supported_formats.md for the evidence behind each one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

TIME_WORDS = {"time", "zeit"}
STAMP_WORDS = {"stamp", "marke"}
MARKER_WORDS = {"marker", "markierung"}

GROUP_LETTER = re.compile(r"Group ([A-Z]):")
# After "Group A:". VCDS writes '001; a spreadsheet program drops the apostrophe.
LETTER_GROUP_NUMBER = re.compile(r"'?(\d{1,3})")
GROUP_NUMBER = re.compile(r"(?:G|Group )(\d{1,3})")
FIELD_CODE = re.compile(r"F(\d{1,2})")
GROUP_FIELD = re.compile(r"Group (\d{1,3}) - Field (\d{1,2})")
LOCATION_ID = re.compile(r"(?:Loc\. ?)?(IDE\d+)")

# "16:03:03:00000" or "16:03:03:00000-VCID:..."
SESSION_CLOCK = re.compile(r"(\d{1,2}:\d{2}:\d{2}):\d+(-VCID:.*)?")


def normalise(cell: str) -> str:
    return cell.strip().casefold()


def is_time(cell: str) -> bool:
    return normalise(cell) in TIME_WORDS


def is_stamp(cell: str) -> bool:
    return normalise(cell) in STAMP_WORDS


def is_marker(cell: str) -> bool:
    return normalise(cell) in MARKER_WORDS


def count_header_tokens(cells: Sequence[str]) -> int:
    return sum(is_time(c) or is_stamp(c) or is_marker(c) for c in cells)


def is_session_row(cells: Sequence[str]) -> bool:
    """The first row of a VCDS log: weekday, date, clock and version details."""
    if not cells or normalise(cells[0]).startswith("address"):
        return False
    return any(SESSION_CLOCK.fullmatch(c.strip()) for c in cells)
