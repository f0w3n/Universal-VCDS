"""Saving the user's work on logs to a file, and continuing it later.

A work file has notes, comments, found events, recipes of calculated channels and what was
shown. It has no measurements: they are always read from the logs, which must be unchanged.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from types import NoneType, UnionType
from typing import Any, get_args, get_origin, get_type_hints

from app import __version__
from app.analysis.calculations import CalculationError, recalculate
from app.analysis.comparison import MAX_LOGS
from app.analysis.events import FOUND_KINDS, Event, EventKind, marker_events
from app.analysis.graph_data import Timeline, build_series
from app.core.import_service import ImportOptions
from app.core.models import (
    Channel,
    DecimalConvention,
    ImportDocument,
    MeasurementStream,
    Recipe,
    RecordingSegment,
)

SUFFIX = ".uvcds"
_PROGRAM = "Universal VCDS work"
# Raise this when an older program could misread the file.
_VERSION = 1

OpenedLog = tuple[ImportDocument, ImportOptions]


class WorkFileError(Exception):
    """The message is shown to the user."""


# Contents of the file. Its keys are the names of these fields.


def _added_later() -> Any:
    """A list that files of older versions do not have."""
    return field(default=(), metadata={"optional": True})


@dataclass(frozen=True)
class SavedCalculation:
    id: str
    segment: str
    recipe: Recipe


@dataclass(frozen=True)
class SavedEvent:
    kind: str
    segment: str
    index: int
    line: int  # proves that the sample is still the same one
    stream: str | None
    channel: str | None
    value: str
    details: str
    comment: str


@dataclass(frozen=True)
class SavedAxis:
    segment: str
    clock: tuple[str, str] | None  # None numbers the samples


@dataclass(frozen=True)
class LogWork:
    """What the user has done with one log."""

    calculated: tuple[SavedCalculation, ...] = ()
    # Notes, found events, and the markers that have a comment.
    events: tuple[SavedEvent, ...] = ()
    ticked: tuple[str, ...] = ()
    colours: tuple[tuple[str, int], ...] = ()
    axis: SavedAxis | None = None
    selection: tuple[float, float] | None = None
    view: tuple[float, float] | None = None
    # Chosen by the user: channel and colour.
    own_colours: tuple[tuple[str, str], ...] = _added_later()

    @property
    def effort(self) -> tuple:
        """The part that would be laborious to do again."""
        return self.calculated, self.events


@dataclass(frozen=True)
class SavedMatch:
    channel: str  # of log 1
    chosen: tuple[str | None, ...]  # of each other log
    ticked: bool


@dataclass(frozen=True)
class ComparisonWork:
    segments: tuple[str, ...]
    matches: tuple[SavedMatch, ...]
    shifts: tuple[float, ...]
    difference: bool
    alignment: str
    separate: bool
    selection: tuple[float, float] | None = None
    view: tuple[float, float] | None = None
    # Chosen by the user: position of the log and colour.
    own_colours: tuple[tuple[int, str], ...] = _added_later()

    @property
    def effort(self) -> tuple:
        chosen = tuple((m.channel, m.chosen) for m in self.matches)
        return self.segments, chosen, self.shifts, self.difference, self.alignment


@dataclass(frozen=True)
class SavedLog:
    path: str
    relative: str | None  # to the folder of the work file
    sha256: str
    encoding: str | None
    delimiter: str | None
    decimal: str | None

    @property
    def name(self) -> str:
        return Path(self.path).name

    @property
    def options(self) -> ImportOptions:
        decimal = DecimalConvention[self.decimal] if self.decimal else None
        return ImportOptions(self.encoding, self.delimiter, decimal)


@dataclass(frozen=True)
class SavedOpenLog:
    log: int  # position in the list of logs
    work: LogWork | None  # None if the log was never shown


@dataclass(frozen=True)
class SavedComparison:
    logs: tuple[int, ...]
    is_open: bool
    work: ComparisonWork


@dataclass(frozen=True)
class Work:
    logs: tuple[SavedLog, ...]
    open: tuple[SavedOpenLog, ...]
    shown: int  # position in the list of open logs
    comparisons: tuple[SavedComparison, ...] = ()


# Writing and reading


def make_work(
    folder: Path,
    opened: Sequence[tuple[OpenedLog, LogWork | None]],
    shown: int,
    comparisons: Sequence[tuple[Sequence[OpenedLog], bool, ComparisonWork]],
) -> Work:
    """`folder` is where the work file will be."""
    logs: list[SavedLog] = []

    def place(log: OpenedLog) -> int:
        saved = _saved_log(log, folder)
        if saved not in logs:
            logs.append(saved)
        return logs.index(saved)

    return Work(
        open=tuple(SavedOpenLog(place(log), work) for log, work in opened),
        shown=shown,
        comparisons=tuple(
            SavedComparison(tuple(place(log) for log in several), is_open, work)
            for several, is_open, work in comparisons
        ),
        logs=tuple(logs),
    )


def _saved_log(log: OpenedLog, folder: Path) -> SavedLog:
    document, options = log
    path = document.path.absolute()
    try:
        relative = os.path.relpath(path, folder.absolute())
    except ValueError:  # another drive
        relative = None
    return SavedLog(
        str(path),
        relative,
        document.sha256,
        options.encoding,
        options.delimiter,
        options.decimal.name if options.decimal else None,
    )


def write_work(target: Path, work: Work) -> None:
    """Replace the file only once the new one is complete.

    Raises OSError or WorkFileError, and then an earlier file is as it was.
    """
    if target.suffix.lower() != SUFFIX:
        raise WorkFileError(f"The name of a work file must end in {SUFFIX}.")
    content = {"program": _PROGRAM, "version": _VERSION, "saved_by": __version__, **asdict(work)}
    replace_file(target, json.dumps(content, ensure_ascii=False, indent=1, allow_nan=False))


def replace_file(target: Path, text: str) -> None:
    """Write the text so that a failure leaves an earlier file as it was."""
    unfinished = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        with unfinished.open("x", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(unfinished, target)
    finally:
        unfinished.unlink(missing_ok=True)


def read_work(path: Path) -> Work:
    """Raises OSError or WorkFileError."""
    try:
        content = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (ValueError, RecursionError):
        content = None
    if not isinstance(content, dict) or content.get("program") != _PROGRAM:
        raise WorkFileError(f"{path.name} is not a work file of this program.")
    version = content.get("version")
    if type(version) is int and version > _VERSION:
        raise WorkFileError(
            f"{path.name} was saved by a newer version of the program "
            f"({content.get('saved_by')}). Open it with that version."
        )
    try:
        work = _decode(Work, content)
        _check(work)
    except (ValueError, KeyError, OverflowError, RecursionError) as error:
        raise WorkFileError(f"{path.name} is damaged and cannot be opened.\n\n{error}") from None
    return work


def _decode(kind: Any, data: Any) -> Any:
    """Build `kind` from JSON data and refuse everything that does not fit its type hints."""
    if is_dataclass(kind):
        if not isinstance(data, dict):
            raise ValueError(f"{kind.__name__} is missing")
        optional = {f.name for f in fields(kind) if f.metadata.get("optional")}
        hints = {n: h for n, h in get_type_hints(kind).items() if n in data or n not in optional}
        if missing := hints.keys() - data.keys():
            raise ValueError(f"{kind.__name__} has no {', '.join(sorted(missing))}")
        return kind(**{name: _decode(hint, data[name]) for name, hint in hints.items()})
    if get_origin(kind) is UnionType:
        if data is None and NoneType in get_args(kind):
            return None
        options = [k for k in get_args(kind) if k is not NoneType]
        fitting = [k for k in options if is_dataclass(k) == isinstance(data, dict)]
        return _decode((fitting or options)[0], data)
    if get_origin(kind) is tuple:
        parts = get_args(kind)
        if not isinstance(data, list):
            raise ValueError("a list was expected")
        if parts[-1] is Ellipsis:
            parts = parts[:1] * len(data)
        return tuple(_decode(part, item) for part, item in zip(parts, data, strict=True))
    if kind is float and type(data) in (int, float):
        if not math.isfinite(data):
            raise ValueError("a number is not finite")
        return float(data)
    if type(data) is not kind:
        raise ValueError(f"{kind.__name__} was expected, not {type(data).__name__}")
    return data


def _check(work: Work) -> None:
    """The parts must fit together."""
    used = [o.log for o in work.open] + [i for c in work.comparisons for i in c.logs]
    if not all(0 <= i < len(work.logs) for i in used) or not 0 <= work.shown < len(work.open):
        raise ValueError("a log is missing from the list")
    if len(work.open) > MAX_LOGS or any(len(c.logs) > MAX_LOGS for c in work.comparisons):
        raise ValueError("there are too many logs")
    works = [o.work for o in work.open if o.work] + [c.work for c in work.comparisons]
    if not all(re.fullmatch("#[0-9a-f]{6}", c) for w in works for _, c in w.own_colours):
        raise ValueError("a colour is not readable")
    for log in work.logs:
        log.options  # an unknown decimal separator raises KeyError
    for comparison in work.comparisons:
        count = len(comparison.logs)
        saved = comparison.work
        if count < 2 or {len(saved.segments), len(saved.shifts)} != {count}:
            raise ValueError("a comparison has the wrong number of logs")
        if any(len(m.chosen) != count - 1 for m in saved.matches):
            raise ValueError("a comparison has the wrong number of channels")


# Finding the logs again


def possible_places(log: SavedLog, folder: Path, others: Sequence[Path] = ()) -> list[Path]:
    """Where the log may be now: beside the work file first, so that they can be moved together.

    `others` are more folders to look in.
    """
    places = [folder / log.relative] if log.relative else []
    places += [Path(log.path), *(f / log.name for f in (folder, *others))]
    # A file from someone else must not make Windows contact a computer that they chose.
    trusted = {p.drive.casefold() for p in (folder.absolute(), *others)}
    return list(
        dict.fromkeys(
            p
            for p in places
            if not p.drive.startswith(("\\\\", "//")) or p.drive.casefold() in trusted
        )
    )


def is_same_log(log: SavedLog, path: Path) -> bool:
    """Whether the file has exactly the contents that the work was done with."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == log.sha256
    except OSError:
        return False


# The work on one log


def saved_axis(timeline: Timeline | None) -> SavedAxis | None:
    if timeline is None:
        return None
    clock = (timeline.clock[0].name, timeline.clock[1]) if timeline.clock else None
    return SavedAxis(timeline.segment.id, clock)


def saved_events(events: Sequence[Event]) -> tuple[SavedEvent, ...]:
    return tuple(
        SavedEvent(
            e.kind.name,
            e.segment.id,
            e.index,
            e.line,
            e.stream.id if e.stream else None,
            e.channel.id if e.channel else None,
            e.value,
            e.details,
            e.comment,
        )
        for e in events
        # The other markers come from the log.
        if e.kind is not EventKind.MARKER or e.comment
    )


@dataclass
class Restored:
    calculated: list[tuple[RecordingSegment, MeasurementStream, Channel]] = field(
        default_factory=list
    )
    events: list[Event] = field(default_factory=list)
    # What could not be brought back, and why.
    problems: list[str] = field(default_factory=list)


def restore(document: ImportDocument, work: LogWork) -> Restored:
    """Calculate the channels again and attach the events to their samples."""
    result = Restored(events=marker_events(document))
    segments = {s.id: s for s in document.segments}
    channels = {
        c.id: (segment, stream, c)
        for segment in document.segments
        for stream in segment.streams
        for c in stream.channels
    }
    for saved in work.calculated:
        try:
            if saved.id in channels:
                raise CalculationError("It is in the file twice.")
            if saved.segment not in segments:
                raise CalculationError(f"The log has no segment {saved.segment}.")
            segment = segments[saved.segment]
            channels[saved.id] = (segment, *recalculate(saved.recipe, segment, saved.id))
            result.calculated.append(channels[saved.id])
        except CalculationError as error:
            result.problems.append(f"A calculated channel is missing: {error}")

    markers = {(e.segment.id, e.index): e for e in result.events}
    for saved in work.events:
        event = _event(saved, segments, channels, markers)
        if event is None:
            what = f"The event at line {saved.line} is missing"
            result.problems.append(f"{what}: {saved.comment}" if saved.comment else what)
        elif event.kind is EventKind.MARKER:
            event.comment = saved.comment
        else:
            result.events.append(event)
    known = channels.keys() | {c.id for c in work.calculated}
    if lost := sum(i not in known for i in work.ticked):
        result.problems.append(f"{lost} ticked channel(s) are missing")
    return result


def _event(
    saved: SavedEvent,
    segments: dict[str, RecordingSegment],
    channels: dict[str, tuple[RecordingSegment, MeasurementStream, Channel]],
    markers: dict[tuple[str, int], Event],
) -> Event | None:
    """The event on its own sample, or None if there is no such place in the log."""
    segment = segments.get(saved.segment)
    if segment is None or not 0 <= saved.index < len(segment.data_rows):
        return None
    if segment.data_rows[saved.index].line != saved.line:
        return None
    if saved.kind == EventKind.MARKER.name:
        return markers.get((saved.segment, saved.index))
    if saved.kind == EventKind.NOTE.name:
        stream = next((s for s in segment.streams if s.id == saved.stream), None)
        if stream is None:
            return None
        return Event(EventKind.NOTE, segment, saved.index, stream, comment=saved.comment)
    if saved.kind not in {k.name for k in FOUND_KINDS} or saved.channel not in channels:
        return None
    home, stream, channel = channels[saved.channel]
    if home is not segment:
        return None
    return Event(
        EventKind[saved.kind],
        segment,
        saved.index,
        stream,
        channel,
        build_series(Timeline(segment, None), stream, channel).name,
        saved.value,
        saved.details,
        saved.comment,
    )
