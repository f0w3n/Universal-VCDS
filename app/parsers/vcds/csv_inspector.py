"""Raw file inspection: encoding, delimiter and lossless row splitting."""

from __future__ import annotations

import codecs
import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field

from app.core.models import ImportDiagnostic, RawRow, Severity
from app.parsers.vcds.tokens import count_header_tokens
from app.parsers.vcds.value_parser import looks_numeric

DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}
DELIMITER_NAMES = {v: k for k, v in DELIMITERS.items()}

_BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
_SAMPLE_ROWS = 400


@dataclass
class Inspection:
    encoding: str | None = None
    encoding_candidates: list[str] = field(default_factory=list)
    delimiter: str | None = None
    delimiter_candidates: list[str] = field(default_factory=list)
    rows: list[RawRow] = field(default_factory=list)
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)


def inspect(data: bytes, encoding: str | None = None, delimiter: str | None = None) -> Inspection:
    result = Inspection()
    text = _decode(data, encoding, result)
    if text is None:
        return result
    if not text.strip():
        result.diagnostics.append(
            ImportDiagnostic(Severity.ERROR, "EMPTY_FILE", "The file contains no data.")
        )
        return result
    _split(text, delimiter, result)
    return result


def _decode(data: bytes, override: str | None, result: Inspection) -> str | None:
    if override:
        result.encoding_candidates = [override]
        try:
            text = data.decode(override)
        except (UnicodeDecodeError, LookupError) as error:
            result.diagnostics.append(
                ImportDiagnostic(
                    Severity.ERROR,
                    "ENCODING_FAILED",
                    f"The file cannot be decoded as {override}: {error}",
                    suggestion="Choose another encoding.",
                    needs_decision=True,
                )
            )
            return None
        result.encoding = override
        return text.removeprefix("\ufeff")

    for bom, name in _BOMS:
        if data.startswith(bom):
            result.encoding_candidates = [name]
            try:
                text = data.decode(name)
            except UnicodeDecodeError:
                break
            result.encoding = name
            return text

    if b"\x00" in data:
        result.diagnostics.append(
            ImportDiagnostic(
                Severity.ERROR,
                "BINARY_DATA",
                "The file contains NUL bytes and does not look like a text CSV.",
                suggestion="If it is UTF-16 text, choose the encoding utf-16-le or utf-16-be.",
            )
        )
        return None

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return _decode_single_byte(data, result)
    result.encoding = "ascii" if text.isascii() else "utf-8"
    result.encoding_candidates = [result.encoding]
    if "\ufffd" in text:
        result.diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "REPLACEMENT_CHARACTERS",
                "The source already contains U+FFFD characters: some text was damaged "
                "before this import and cannot be recovered.",
            )
        )
    return text


def _decode_single_byte(data: bytes, result: Inspection) -> str:
    """Single-byte encodings always 'work', so agreement between them is the evidence."""
    decoded: dict[str, str] = {}
    for name in ("cp1252", "cp1250", "cp1251"):
        try:
            decoded[name] = data.decode(name)
        except UnicodeDecodeError:
            pass
    decoded.setdefault("latin-1", data.decode("latin-1"))
    result.encoding_candidates = list(decoded)
    result.encoding = "cp1252" if "cp1252" in decoded else "latin-1"
    text = decoded[result.encoding]

    # Symbols and German letters read the same in Western and Central European
    # code pages. Runs of high bytes suggest a non-Latin script.
    agreed = decoded.get("cp1250") == text
    non_latin = re.search(r"[À-ÿ]{4}", text) is not None
    if not agreed or non_latin:
        result.diagnostics.append(
            ImportDiagnostic(
                Severity.WARNING,
                "ENCODING_UNCERTAIN",
                f"The file is not UTF-8. It was read as {result.encoding}, but some letters "
                "would differ in another Windows code page.",
                suggestion="Check the channel names. If they look wrong, choose another encoding, "
                "such as cp1250 or cp1251.",
            )
        )
    return text


def _read_rows(text: str, delimiter: str) -> list[RawRow]:
    # newline="" keeps line endings intact so quoted line breaks survive.
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows: list[RawRow] = []
    line = 1
    for cells in reader:
        rows.append(RawRow(line, tuple(cells)))
        line = reader.line_num + 1
    return rows


@dataclass
class _Score:
    delimiter: str
    tokens: int
    width: int
    consistency: float
    numeric: float


def _score(text: str, delimiter: str) -> _Score | None:
    try:
        rows = _read_rows(text, delimiter)
    except csv.Error:
        return None
    rows = [r for r in rows if not r.is_blank][:_SAMPLE_ROWS]
    if not rows:
        return None
    width, matching = Counter(len(r.cells) for r in rows).most_common(1)[0]
    if max(len(r.cells) for r in rows) < 2:
        return None
    cells = [c for r in rows for c in r.cells if c.strip()]
    numeric = sum(looks_numeric(c) for c in cells) / len(cells)
    tokens = sum(count_header_tokens(r.cells) for r in rows)
    return _Score(delimiter, tokens, width, matching / len(rows), numeric)


def _split(text: str, override: str | None, result: Inspection) -> None:
    if override:
        result.delimiter = override
        result.delimiter_candidates = [override]
    else:
        scores = [s for d in DELIMITERS.values() if (s := _score(text, d))]
        # Header words standing alone in their cells are the strongest evidence,
        # then how much of the content becomes readable as numbers.
        scores.sort(key=lambda s: (s.tokens, s.consistency * s.numeric, s.width), reverse=True)
        result.delimiter_candidates = [s.delimiter for s in scores]
        if not scores:
            result.diagnostics.append(
                ImportDiagnostic(
                    Severity.ERROR,
                    "NO_DELIMITER",
                    "No comma, semicolon or tab separated columns were found.",
                )
            )
            return
        result.delimiter = scores[0].delimiter
        if len(scores) > 1:
            best, second = scores[0], scores[1]
            close = second.consistency * second.numeric >= 0.8 * best.consistency * best.numeric
            if best.tokens == second.tokens and close:
                result.diagnostics.append(_ambiguous_delimiter(best.delimiter, second.delimiter))

    try:
        result.rows = _read_rows(text, result.delimiter)
    except csv.Error as error:
        result.diagnostics.append(
            ImportDiagnostic(Severity.ERROR, "CSV_UNREADABLE", f"The CSV cannot be read: {error}")
        )
        return

    for row, following in zip(result.rows, result.rows[1:]):
        if following.line - row.line > 1:
            result.diagnostics.append(
                ImportDiagnostic(
                    Severity.WARNING,
                    "MULTILINE_FIELD",
                    f"A quoted field spans lines {row.line}-{following.line - 1}. "
                    "An unbalanced quotation mark can hide data rows.",
                    row=row.line,
                )
            )


def _ambiguous_delimiter(first: str, second: str) -> ImportDiagnostic:
    a, b = DELIMITER_NAMES[first], DELIMITER_NAMES[second]
    return ImportDiagnostic(
        Severity.ERROR,
        "AMBIGUOUS_DELIMITER",
        f"The file reads equally well with {a} and {b} as the delimiter.",
        suggestion=f"Choose the delimiter: {a} or {b}.",
        needs_decision=True,
    )
