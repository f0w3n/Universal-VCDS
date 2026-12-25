"""Command-line importer: explain the structure of a VCDS CSV log."""

from __future__ import annotations

import argparse
import sys

from app.core.import_service import import_file
from app.core.models import DecimalConvention
from app.parsers.vcds.csv_inspector import DELIMITERS
from app.report import format_report

EXIT_OK = 0
EXIT_NOT_IMPORTED = 1
EXIT_DECISION_NEEDED = 3  # argparse itself uses 2


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="universal-vcds", description="Inspect a VCDS CSV log without modifying it."
    )
    parser.add_argument("file", help="path to the CSV file")
    parser.add_argument("--encoding", help="override the detected encoding, e.g. cp1250")
    parser.add_argument("--delimiter", choices=DELIMITERS, help="override the field delimiter")
    parser.add_argument(
        "--decimal", choices=("point", "comma"), help="override the decimal separator"
    )
    options = parser.parse_args(arguments)

    # A console that cannot show a character must not stop the report.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        document = import_file(
            options.file,
            encoding=options.encoding,
            delimiter=DELIMITERS.get(options.delimiter),
            decimal=DecimalConvention(options.decimal) if options.decimal else None,
        )
    except OSError as error:
        print(f"Cannot read the file: {error}", file=sys.stderr)
        return EXIT_NOT_IMPORTED

    print(format_report(document))
    if document.needs_decision:
        return EXIT_DECISION_NEEDED
    return EXIT_OK if document.segments else EXIT_NOT_IMPORTED


if __name__ == "__main__":
    sys.exit(main())
