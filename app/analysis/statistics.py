"""Statistics over a whole channel or a selected range of its samples.

The definitions are explained in docs/analysis_definitions.md.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.analysis.graph_data import Series
from app.core.models import MeasurementType, ValueStatus

Selection = tuple[float, float]


@dataclass(frozen=True)
class SampleCounts:
    total: int
    missing: int
    invalid: int


@dataclass(frozen=True)
class NumericStatistics:
    valid: int
    minimum: float
    minimum_at: int  # sample index; the first one if several share the value
    maximum: float
    maximum_at: int
    first: float
    last: float
    # The rest only for continuous channels: an average of codes or gears means nothing.
    mean: float | None = None
    time_mean: float | None = None
    median: float | None = None
    deviation: float | None = None

    @property
    def range(self) -> float:
        return self.maximum - self.minimum


@dataclass(frozen=True)
class StateStatistics:
    state: str
    samples: int
    duration: float | None  # None without a clock
    entries: int  # observed changes into this state


def selected(series: Series, selection: Selection | None) -> np.ndarray:
    """Mask of the samples inside the selection, ends included."""
    if selection is None:
        return np.ones(len(series.x), dtype=bool)
    start, end = selection
    return (series.x >= start) & (series.x <= end)


def sample_counts(series: Series, selection: Selection | None = None) -> SampleCounts:
    chosen = selected(series, selection)
    statuses = [v.status for v, inside in zip(series.channel.values, chosen) if inside]
    return SampleCounts(
        len(statuses),
        statuses.count(ValueStatus.MISSING),
        statuses.count(ValueStatus.INVALID),
    )


def numeric_statistics(
    series: Series, selection: Selection | None = None
) -> NumericStatistics | None:
    if not series.is_numeric:
        return None
    present = selected(series, selection) & np.isfinite(series.numbers)
    indexes = np.flatnonzero(present)
    if not len(indexes):
        return None
    values = series.numbers[indexes]
    low, high = int(np.argmin(values)), int(np.argmax(values))
    basic = dict(
        valid=len(values),
        minimum=float(values[low]),
        minimum_at=int(indexes[low]),
        maximum=float(values[high]),
        maximum_at=int(indexes[high]),
        first=float(values[0]),
        last=float(values[-1]),
    )
    if series.channel.measurement_type is not MeasurementType.CONTINUOUS:
        return NumericStatistics(**basic)
    return NumericStatistics(
        **basic,
        mean=float(np.mean(values)),
        time_mean=_time_mean(series, present),
        median=float(np.median(values)),
        deviation=float(np.std(values, ddof=1)) if len(values) > 1 else None,
    )


def _durations(series: Series, present: np.ndarray) -> np.ndarray | None:
    """Time from each sample to the next. Zero where the pair is not usable."""
    if series.time is None:
        return None
    usable = present[:-1] & present[1:] & series.linked
    return np.where(usable, np.nan_to_num(np.diff(series.time)), 0.0)


def _time_mean(series: Series, present: np.ndarray) -> float | None:
    durations = _durations(series, present)
    if durations is None or not durations.sum() > 0:
        return None
    middles = np.nan_to_num((series.numbers[:-1] + series.numbers[1:]) / 2)
    return float((middles * durations).sum() / durations.sum())


def state_statistics(series: Series, selection: Selection | None = None) -> list[StateStatistics]:
    """How often and how long each state was seen. Empty for continuous channels."""
    kind = series.channel.measurement_type
    if series.is_numeric and kind is not MeasurementType.DISCRETE:
        return []
    texts = np.array(series.texts, dtype=object)
    present = selected(series, selection) & np.array([t is not None for t in texts], dtype=bool)
    # A state lasts until the next sample, whatever that sample shows.
    durations = _durations(series, present)
    seen = texts[present]
    entered = [b for a, b in zip(seen[:-1], seen[1:]) if a != b]
    found = []
    for state in series.states:
        here = present & (texts == state)
        if here.any():
            duration = None if durations is None else float(durations[here[:-1]].sum())
            found.append(
                StateStatistics(state, int(here.sum()), duration, entered.count(state))
            )
    return found
