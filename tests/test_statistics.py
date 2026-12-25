import dataclasses
import statistics

import numpy as np
import pytest

from app.analysis.graph_data import Drawing, build_series, drawn_points, timelines
from app.analysis.statistics import numeric_statistics, sample_counts, state_statistics
from app.core.models import MeasurementType
from test_graph_data import all_series


def series_named(document, name, clock=True):
    return next(s for s in all_series(document, clock) if s.name == name)


def with_type(series, kind):
    channel = dataclasses.replace(series.channel, measurement_type=kind)
    return build_series(series.timeline, series.stream, channel)


def test_basic_statistics(load):
    result = numeric_statistics(series_named(load("markers.csv"), "Engine Speed"))
    values = [850, 900, 1500, 2500, 1200]
    assert (result.minimum, result.maximum, result.range) == (850, 2500, 1650)
    assert (result.minimum_at, result.maximum_at) == (0, 3)
    assert (result.first, result.last, result.valid) == (850, 1200, 5)
    assert result.mean == statistics.mean(values)
    assert result.median == 1200
    assert result.deviation == pytest.approx(statistics.stdev(values))
    # Evenly sampled: (850/2 + 900 + 1500 + 2500 + 1200/2) / 4
    assert result.time_mean == pytest.approx(1481.25)


def test_uneven_sampling_separates_the_two_means(load):
    series = all_series(load("irregular_times.csv"))[0]
    result = numeric_statistics(series)
    area = seconds = 0.0
    for i, linked in enumerate(series.linked):
        if linked:
            step = series.time[i + 1] - series.time[i]
            area += step * (series.numbers[i] + series.numbers[i + 1]) / 2
            seconds += step
    assert result.time_mean == pytest.approx(area / seconds)
    assert result.time_mean != pytest.approx(result.mean)


def test_time_mean_skips_recording_gaps(load):
    series = series_named(load("cluster_time_gap.CSV"), "Coolant Temperature")
    assert not series.linked.all()
    result = numeric_statistics(series)
    assert result.time_mean == pytest.approx(94)
    alone = numeric_statistics(series, (series.x[0], series.x[0]))
    assert (alone.valid, alone.time_mean, alone.deviation) == (1, None, None)


def test_range_ends_are_included(load):
    series = series_named(load("markers.csv"), "Engine Speed")
    result = numeric_statistics(series, (0.3, 0.9))
    assert (result.valid, result.first, result.last) == (3, 900, 2500)
    assert (result.minimum_at, result.maximum_at) == (1, 3)
    assert numeric_statistics(series, (0.31, 0.32)) is None


def test_range_follows_the_clock_of_each_stream(load):
    document = load("markers.csv")
    assert numeric_statistics(series_named(document, "Load"), (0.0, 0.3)).valid == 1
    assert numeric_statistics(series_named(document, "Engine Speed"), (0.0, 0.3)).valid == 2


def test_missing_invalid_and_text_samples_are_counted_not_averaged(load):
    document = load("status_values.csv")
    boost = series_named(document, "Boost Pressure")
    assert numeric_statistics(boost).mean == 1020
    assert sample_counts(boost).invalid == 1
    rail = series_named(document, "Rail Pressure")
    assert numeric_statistics(rail).valid == 5
    assert (sample_counts(rail).total, sample_counts(rail).missing) == (6, 0)


def test_numbers_of_unknown_kind_get_no_average(load):
    series = with_type(series_named(load("markers.csv"), "Engine Speed"), MeasurementType.UNKNOWN)
    result = numeric_statistics(series)
    assert (result.minimum, result.maximum) == (850, 2500)
    assert result.mean is result.median is result.time_mean is result.deviation is None
    assert series.drawing is Drawing.POINTS and not drawn_points(series).connect.any()


def test_states(load):
    brake = series_named(load("states.csv"), "Brake Switch")
    assert numeric_statistics(brake) is None
    off, on = state_statistics(brake)
    assert (off.state, off.samples, off.entries) == ("OFF", 4, 2)
    assert (on.state, on.samples, on.entries) == ("ON", 2, 1)
    # ON 0.0-0.3 and 0.9-1.2, OFF 0.3-0.9 and 1.2-1.5. The last sample has no length.
    assert (off.duration, on.duration) == (pytest.approx(0.9), pytest.approx(0.6))


def test_discrete_numbers_are_treated_as_states(load):
    series = with_type(series_named(load("markers.csv"), "Engine Speed"), MeasurementType.DISCRETE)
    assert [s.state for s in state_statistics(series)] == ["850", "900", "1200", "1500", "2500"]
    assert numeric_statistics(series).mean is None
    assert state_statistics(series_named(load("markers.csv"), "Engine Speed")) == []


def test_without_a_clock_there_are_no_durations(load):
    series = all_series(load("no_time_values.csv"), clock=False)[0]
    assert numeric_statistics(series).time_mean is None
    states = state_statistics(with_type(series, MeasurementType.DISCRETE))
    assert states and all(s.duration is None for s in states)


def test_sample_axis_still_weights_by_the_real_clock(load):
    document = load("irregular_times.csv")
    by_time = numeric_statistics(all_series(document)[0])
    by_sample = numeric_statistics(all_series(document, clock=False)[0])
    assert by_time == by_sample


def test_every_fixture_can_be_analysed():
    from app.core.import_service import import_file
    from conftest import FIXTURES

    for path in FIXTURES.rglob("*.[cC][sS][vV]"):
        document = import_file(path)
        for timeline in timelines(document):
            for stream in timeline.segment.streams:
                if not timeline.includes(timeline.segment, stream):
                    continue
                for channel in stream.channels:
                    series = build_series(timeline, stream, channel)
                    result = numeric_statistics(series)
                    if series.drawing:
                        points = drawn_points(series)
                        assert np.isfinite(points.x).all() and np.isfinite(points.y).all()
                    assert (result is not None) == series.is_numeric
                    state_statistics(series)
