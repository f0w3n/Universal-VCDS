"""Start the window, or print an import report when given a file."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app import __version__
from app.core.import_service import import_file
from app.core.models import DecimalConvention
from app.parsers.vcds.csv_inspector import DELIMITERS
from app.report import format_report

EXIT_OK = 0
EXIT_NOT_IMPORTED = 1
EXIT_DECISION_NEEDED = 3  # argparse itself uses 2


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="universal-vcds",
        description="Inspect a VCDS CSV log without modifying it. "
        "Without a file the program opens its window.",
    )
    parser.add_argument("--version", action="version", version=f"Universal VCDS {__version__}")
    parser.add_argument("files", nargs="*", metavar="file", help="CSV files to print a report about")
    parser.add_argument("--window", action="store_true", help="open the files in the window instead")
    parser.add_argument("--encoding", help="override the detected encoding, e.g. cp1250")
    parser.add_argument("--delimiter", choices=DELIMITERS, help="override the field delimiter")
    parser.add_argument(
        "--decimal", choices=("point", "comma"), help="override the decimal separator"
    )
    options = parser.parse_args(arguments)
    delimiter = DELIMITERS.get(options.delimiter)
    decimal = DecimalConvention(options.decimal) if options.decimal else None
    # The packaged program has no console, so a log dropped on its icon opens in the window.
    packaged = getattr(sys, "frozen", False)
    if options.window or not options.files or packaged:
        # Imported here so that reports work without Qt installed.
        from app.ui.import_preview import ImportOptions
        from app.ui.main_window import run

        settings = ImportOptions(options.encoding, delimiter, decimal)
        return run([Path(f) for f in options.files], settings)

    # A console that cannot show a character must not stop the report.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    # With several files the first problem decides the exit code.
    codes = [
        _report(name, options.encoding, delimiter, decimal) for name in options.files
    ]
    return next((c for c in codes if c != EXIT_OK), EXIT_OK)


def _report(
    name: str, encoding: str | None, delimiter: str | None, decimal: DecimalConvention | None
) -> int:
    try:
        document = import_file(name, encoding, delimiter, decimal)
    except OSError as error:
        print(f"Cannot read the file: {error}", file=sys.stderr)
        return EXIT_NOT_IMPORTED

    print(format_report(document))
    if document.needs_decision:
        return EXIT_DECISION_NEEDED
    return EXIT_OK if document.segments else EXIT_NOT_IMPORTED


if __name__ == "__main__":
    sys.exit(main())
