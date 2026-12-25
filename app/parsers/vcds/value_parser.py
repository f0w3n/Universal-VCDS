"""Cell values: decimal convention, numeric parsing and measurement types."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable

from app.core.models import (
    DecimalConvention,
    MeasurementType,
    ParsedValue,
    ValueStatus,
)

_NUMBER = re.compile(r"[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?")
_WITH_SEPARATOR = re.compile(r"[+-]?(\d*)([.,])(\d*)([eE][+-]?\d+)?")
_BROKEN_NUMBER = re.compile(r"[+-]?[\d.,]*\d[\d.,]*([eE][+-]?\d*)?")
_LEADING_ZERO = re.compile(r"0\d+")
_CLOCK = re.compile(r"\d{1,2}:\d{2}(:\d{2})?")

_BOOLEAN_PAIRS = (
    {"on", "off"},
    {"yes", "no"},
    {"true", "false"},
    {"active", "inactive"},
    {"ein", "aus"},
    {"ja", "nein"},
)

# One separator must account for this share of the decimal values before the
# other one is treated as stray damage instead of a competing convention.
_DOMINANT_SHARE = 0.95
# Share of numeric cells a mixed column needs to still count as numeric.
_NUMERIC_SHARE = 0.8


def looks_numeric(text: str) -> bool:
    """True for a number under either decimal convention."""
    return _NUMBER.fullmatch(text.strip()) is not None


def is_clock(text: str) -> bool:
    return _CLOCK.fullmatch(text.strip()) is not None


def detect_decimal(cells: Iterable[str], delimiter: str) -> tuple[DecimalConvention, bool]:
    """Return the convention and whether stray values use the other separator."""
    seen: Counter[str] = Counter()
    decisive: Counter[str] = Counter()
    for cell in cells:
        match = _WITH_SEPARATOR.fullmatch(cell.strip())
        if not match or not (match[1] or match[3]):
            continue
        whole, separator, fraction, exponent = match.groups()
        seen[separator] += 1
        # "1,234" may be a grouped integer; "0,123", "1,23" and "1234,567" cannot.
        grouped = len(fraction) == 3 and 1 <= len(whole) <= 3 and whole[0] != "0"
        if not grouped or exponent:
            decisive[separator] += 1

    if not seen:
        return DecimalConvention.NONE, False
    names = {".": DecimalConvention.POINT, ",": DecimalConvention.COMMA}
    if len(seen) == 1:
        separator = next(iter(seen))
        native = delimiter == "," and separator == "."
        if decisive[separator] or native:
            return names[separator], False
        return DecimalConvention.AMBIGUOUS, False
    separator, count = seen.most_common(1)[0]
    if count / sum(seen.values()) >= _DOMINANT_SHARE and decisive[separator]:
        return names[separator], True
    return DecimalConvention.AMBIGUOUS, False


def parse_value(raw: str, decimal: DecimalConvention) -> ParsedValue:
    text = raw.strip()
    if not text:
        return ParsedValue(raw, ValueStatus.MISSING)
    if not _NUMBER.fullmatch(text):
        broken = _BROKEN_NUMBER.fullmatch(text) is not None
        return ParsedValue(raw, ValueStatus.INVALID if broken else ValueStatus.TEXT)

    if "." in text or "," in text:
        if decimal is DecimalConvention.AMBIGUOUS:
            return ParsedValue(raw, ValueStatus.AMBIGUOUS)
        expected = "," if decimal is DecimalConvention.COMMA else "."
        if expected not in text:
            return ParsedValue(raw, ValueStatus.INVALID)
        text = text.replace(",", ".")
    number = float(text)
    if not math.isfinite(number):
        return ParsedValue(raw, ValueStatus.INVALID)
    return ParsedValue(raw, ValueStatus.NUMERIC, number)


def parse_channel(
    raws: list[str], unit: str | None, decimal: DecimalConvention
) -> tuple[list[ParsedValue], MeasurementType, list[str]]:
    """Parse a measurement column and decide what kind of data it holds.

    The type stays UNKNOWN whenever the values do not settle the question.
    """
    present = [r.strip() for r in raws if r.strip()]
    # "00010010" is a bit pattern or a code. Reading it as 10010 would destroy it.
    if any(_LEADING_ZERO.fullmatch(p) for p in present):
        values = [
            ParsedValue(r, ValueStatus.TEXT if r.strip() else ValueStatus.MISSING) for r in raws
        ]
        return values, MeasurementType.CATEGORICAL, ["LEADING_ZERO_CODES"]

    values = [parse_value(r, decimal) for r in raws]
    counts = Counter(v.status for v in values)
    if not present:
        return values, MeasurementType.UNKNOWN, ["NO_VALUES"]
    if counts[ValueStatus.AMBIGUOUS]:
        return values, MeasurementType.UNKNOWN, ["AMBIGUOUS_DECIMAL"]

    flags: list[str] = []
    numeric = counts[ValueStatus.NUMERIC]
    if counts[ValueStatus.INVALID]:
        flags.append("INVALID_VALUES")
    if numeric and counts[ValueStatus.TEXT]:
        flags.append("MIXED_VALUES")

    if numeric:
        if numeric / len(present) < _NUMERIC_SHARE:
            return values, MeasurementType.UNKNOWN, flags
        has_fraction = any(
            v.status is ValueStatus.NUMERIC and ("." in v.raw or "," in v.raw) for v in values
        )
        if unit or has_fraction:
            return values, MeasurementType.CONTINUOUS, flags
        # Bare integers could be a gear, a counter, a bit or a coarse measurement.
        return values, MeasurementType.UNKNOWN, flags + ["NUMERIC_TYPE_UNDETERMINED"]

    if counts[ValueStatus.INVALID]:
        return values, MeasurementType.UNKNOWN, flags
    if all(is_clock(p) for p in present):
        return values, MeasurementType.UNKNOWN, flags + ["CLOCK_TEXT"]
    distinct = {p.casefold() for p in present}
    if any(distinct <= pair for pair in _BOOLEAN_PAIRS):
        return values, MeasurementType.BOOLEAN, flags
    return values, MeasurementType.CATEGORICAL, flags
