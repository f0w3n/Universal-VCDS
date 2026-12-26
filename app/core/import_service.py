"""Entry point for importing a file. The CLI and the window both use it."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core.models import DecimalConvention, ImportDocument
from app.core.validation import validate_segment
from app.parsers.vcds.parser import parse


@dataclass(frozen=True)
class ImportOptions:
    """None means automatic detection."""

    encoding: str | None = None
    delimiter: str | None = None
    decimal: DecimalConvention | None = None


def import_file(
    path: str | Path,
    encoding: str | None = None,
    delimiter: str | None = None,
    decimal: DecimalConvention | None = None,
) -> ImportDocument:
    """Import a log. Explicit settings override detection.

    Raises OSError when the file cannot be read. Everything else that goes wrong
    is reported in the document's diagnostics.
    """
    path = Path(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    result = parse(data, path.name, encoding, delimiter, decimal)
    for segment in result.segments:
        segment.diagnostics += validate_segment(segment)
    return ImportDocument(
        id=digest[:12],
        path=path,
        size=len(data),
        sha256=digest,
        imported_at=datetime.now(),
        file_class=result.file_class,
        encoding=result.inspection.encoding,
        encoding_candidates=result.inspection.encoding_candidates,
        delimiter=result.inspection.delimiter,
        delimiter_candidates=result.inspection.delimiter_candidates,
        decimal=result.decimal,
        rows=result.inspection.rows,
        segments=result.segments,
        diagnostics=result.diagnostics,
        source_unchanged=hashlib.sha256(path.read_bytes()).hexdigest() == digest,
    )
