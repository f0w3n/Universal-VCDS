"""Cut a short, anonymised excerpt from a genuine VCDS measuring log.

Usage: python tools/anonymize_log.py SOURCE TARGET --first 1 --rows 60

The source is only read. Removed or replaced: VCID, recording date and time, the
number after the session clock, odometer readings and controller clock values.
Everything else, including encoding and line endings, stays byte-for-byte the same.
Always read the result before sharing it: a log can hold identifying values that
this script does not know about.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.parsers.vcds import tokens
from app.parsers.vcds.header_parser import parse_columns
from app.core.models import RawRow
from app.parsers.vcds.segment_detector import align_names, find_headers

_ODOMETER_NAMES = {"odometer"}
_ODOMETER_START = 100000
_CLOCK_START = 12 * 60


def anonymise(data: bytes, first: int, count: int) -> bytes:
    # latin-1 maps every byte to one character, so nothing is lost on the way back.
    text = data.decode("latin-1")
    if '"' in text:
        raise ValueError("Quoted fields are not supported by this tool.")
    lines = text.splitlines(keepends=True)
    rows = [RawRow(i, tuple(l.rstrip("\r\n").split(","))) for i, l in enumerate(lines, start=1)]
    headers = find_headers(rows)
    if len(headers) != 1 or headers[0].start != 0:
        raise ValueError("Expected exactly one header, at the start of the file.")
    header = headers[0]
    columns = parse_columns(*align_names(rows, header, rows[header.end + 1 :]))
    odometers = [c.index for c in columns if c.name.casefold() in _ODOMETER_NAMES]
    clocks = [c.index for c in columns if tokens.is_time(c.name)]

    start = header.end + first
    body = rows[start : start + count]
    if not body:
        raise ValueError("The requested range has no data rows.")
    base = {c: int(body[0].cell(c)) for c in odometers}
    clock_base = {c: _minutes(body[0].cell(c)) for c in clocks}

    kept = []
    for row in rows[: header.end + 1]:
        cells = _clean_session(row.cells) if tokens.is_session_row(row.cells) else row.cells
        kept.append((row, cells))
    for row in body:
        cells = list(row.cells)
        for c in odometers:
            cells[c] = str(int(cells[c]) - base[c] + _ODOMETER_START)
        for c in clocks:
            minutes = (_minutes(cells[c]) - clock_base[c] + _CLOCK_START) % (24 * 60)
            cells[c] = f"{minutes // 60:02d}:{minutes % 60:02d}"
        kept.append((row, tuple(cells)))

    output = []
    for row, cells in kept:
        original = lines[row.line - 1]
        output.append(",".join(cells) + original[len(original.rstrip("\r\n")) :])
    return "".join(output).encode("latin-1")


def _minutes(clock: str) -> int:
    hours, minutes = clock.strip().split(":")
    return int(hours) * 60 + int(minutes)


def _clean_session(cells: tuple[str, ...]) -> tuple[str, ...]:
    clock = next(i for i, c in enumerate(cells) if tokens.SESSION_CLOCK.fullmatch(c.strip()))
    vcid = "-VCID:" + "0" * 20 if "VCID:" in cells[clock] else ""
    rest = tuple(re.sub(r"VCID:\w+", "VCID:0", c) for c in cells[clock + 1 :])
    date = ("Monday", "01", "January", "2024")[: clock]
    return (*date, "12:00:00:00000" + vcid, *rest)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--first", type=int, default=1, help="first data row to keep, from 1")
    parser.add_argument("--rows", type=int, default=60, help="number of data rows to keep")
    options = parser.parse_args()
    if options.target.exists():
        parser.error(f"{options.target} already exists")
    options.target.write_bytes(anonymise(options.source.read_bytes(), options.first, options.rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
