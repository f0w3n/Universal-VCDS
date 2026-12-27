"""Normalised data model shared by importers, analysis tools and the UI.

Nothing in this module knows about a particular controller or measurement.
Row numbers are 1-based line numbers in the source file; column indexes are
0-based positions in the parsed row.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path


class FileClass(Enum):
    VCDS_TIME_SERIES = "VCDS time-series log"
    VCDS_CHANNEL_MAP = "VCDS controller channel map"
    VCDS_ADAPTATION = "VCDS adaptation record"
    VCDS_OTHER = "Other VCDS record (not a time series)"
    GENERIC_CSV = "Generic CSV"
    UNKNOWN = "Unknown or unsupported"


class DecimalConvention(Enum):
    POINT = "point"
    COMMA = "comma"
    NONE = "none (no decimal values found)"
    AMBIGUOUS = "ambiguous"
    # Of a whole file only. Each segment then has its own.
    BY_SEGMENT = "different in each segment"


class ColumnRole(Enum):
    MEASUREMENT = "measurement"
    TIME = "time"
    MARKER = "marker"
    PLACEHOLDER = "placeholder"
    UNKNOWN = "unknown"


class MeasurementType(Enum):
    CONTINUOUS = "continuous"
    DISCRETE = "discrete"
    BOOLEAN = "boolean"
    CATEGORICAL = "categorical"
    EVENT = "event"
    UNKNOWN = "unknown"


class ValueStatus(Enum):
    NUMERIC = "numeric"
    TEXT = "text"
    MISSING = "missing"
    INVALID = "invalid"  # resembles a number but cannot be read as one
    AMBIGUOUS = "ambiguous"  # depends on an undecided decimal convention


class TimeKind(Enum):
    ELAPSED = "elapsed time"
    TIMESTAMP = "timestamp"
    CONTROLLER = "controller time"
    UNKNOWN = "unknown"


class Severity(Enum):
    INFO = "information"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class ImportDiagnostic:
    severity: Severity
    code: str
    message: str
    row: int | None = None
    column: int | None = None
    suggestion: str | None = None
    # True when the user has to choose before the data can be trusted.
    needs_decision: bool = False


@dataclass(frozen=True)
class RawRow:
    """One parsed CSV record, exactly as found in the source."""

    line: int
    cells: tuple[str, ...]

    def cell(self, index: int) -> str:
        return self.cells[index] if 0 <= index < len(self.cells) else ""

    @property
    def is_blank(self) -> bool:
        return not any(c.strip() for c in self.cells)


@dataclass(frozen=True)
class ParsedValue:
    raw: str
    status: ValueStatus
    number: float | None = None


@dataclass
class ControllerContext:
    """Header metadata. Every field stays None when the file does not say."""

    address: str | None = None
    part_number: str | None = None
    component: str | None = None
    recorded_at: str | None = None
    vcds_version: str | None = None
    data_version: str | None = None
    has_vcid: bool = False
    original_rows: list[RawRow] = field(default_factory=list)


@dataclass
class TimeAxis:
    id: str
    column: int
    original_label: str
    original_unit: str | None
    kind: TimeKind
    values: list[ParsedValue]

    @property
    def numbers(self) -> list[float | None]:
        return [v.number for v in self.values]

    @property
    def is_usable(self) -> bool:
        return any(v.number is not None for v in self.values)

    @property
    def display_unit(self) -> str:
        """VCDS elapsed time is in seconds, whatever the header says."""
        return "s" if self.kind is TimeKind.ELAPSED else self.original_unit or "unit unknown"


@dataclass(frozen=True)
class Recipe:
    """What is needed to calculate a channel again.

    An input is the id of a recorded channel, or the recipe of a calculated one.
    """

    operation: str
    a: str | Recipe
    b: str | Recipe | None = None
    # Only where the result depends on them.
    alignment: str | None = None
    window: float | None = None


@dataclass(frozen=True)
class Derivation:
    """How a calculated channel was made."""

    operation: str
    inputs: tuple[str, ...]
    method: str
    notes: tuple[str, ...] = ()
    # None if the channel cannot be an input or be saved, as in a comparison of logs.
    recipe: Recipe | None = None


@dataclass
class Channel:
    id: str
    stream_id: str
    column: int
    label_parts: tuple[str, ...]  # untouched header cells
    display_label: str
    original_unit: str | None
    group_id: str | None
    field_id: str | None
    location_id: str | None
    measurement_type: MeasurementType
    values: list[ParsedValue]
    quality_flags: list[str] = field(default_factory=list)
    # None for a recorded channel. A calculated one is never part of a segment.
    derivation: Derivation | None = None

    def count(self, status: ValueStatus) -> int:
        return sum(1 for v in self.values if v.status is status)

    @property
    def missing_count(self) -> int:
        return self.count(ValueStatus.MISSING)

    @property
    def valid_count(self) -> int:
        """Samples that carry a readable value, numeric or text."""
        return self.count(ValueStatus.NUMERIC) + self.count(ValueStatus.TEXT)


@dataclass
class MeasurementStream:
    id: str
    segment_id: str
    label: str
    group_id: str | None
    time_axis: TimeAxis | None
    marker_column: int | None
    channels: list[Channel]

    @property
    def x_axis_label(self) -> str:
        """Without a usable time axis the only honest X axis is the sample number."""
        if self.time_axis is not None and self.time_axis.is_usable:
            return self.time_axis.original_label
        return "Sample"


@dataclass(frozen=True)
class MarkerEvent:
    id: str
    segment_id: str
    row: int
    value: str
    # A marker belongs to a source row. Each stream has its own time for that row.
    timestamps: dict[str, float]
    comment: str | None = None


@dataclass(frozen=True)
class ColumnInfo:
    """Every source column, including the ones that are not channels."""

    index: int
    role: ColumnRole
    header_cells: tuple[str, ...]
    non_empty_count: int


@dataclass
class RecordingSegment:
    id: str
    header_start: int
    header_end: int
    data_end: int
    layout: str
    context: ControllerContext
    header_rows: list[RawRow]
    data_rows: list[RawRow]
    unparsed_rows: list[RawRow]
    columns: list[ColumnInfo]
    streams: list[MeasurementStream]
    markers: list[MarkerEvent]
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)
    decimal: DecimalConvention = DecimalConvention.NONE

    @property
    def channels(self) -> list[Channel]:
        return [c for s in self.streams for c in s.channels]

    def raw_column(self, index: int) -> list[str]:
        """Original cell text of any column, whatever role it was given."""
        return [r.cell(index) for r in self.data_rows]


@dataclass
class ImportDocument:
    id: str
    path: Path
    size: int
    sha256: str
    imported_at: datetime
    file_class: FileClass
    encoding: str | None
    encoding_candidates: list[str]
    delimiter: str | None
    delimiter_candidates: list[str]
    decimal: DecimalConvention
    rows: list[RawRow]
    segments: list[RecordingSegment]
    diagnostics: list[ImportDiagnostic]
    source_unchanged: bool = True

    @property
    def filename(self) -> str:
        return self.path.name

    @property
    def all_diagnostics(self) -> list[ImportDiagnostic]:
        return self.diagnostics + [d for s in self.segments for d in s.diagnostics]

    @property
    def needs_decision(self) -> bool:
        return any(d.needs_decision for d in self.all_diagnostics)

    @property
    def channels(self) -> list[Channel]:
        return [c for s in self.segments for c in s.channels]
