import dataclasses

import numpy as np
import pytest

from app.analysis.calculations import (
    Alignment,
    Calculation,
    CalculationError,
    Operation,
    calculate,
)
from app.analysis.graph_data import build_series, drawn_points
from app.analysis.statistics import numeric_statistics
from app.core.models import MeasurementType, ParsedValue, ValueStatus
from app.export.csv_export import export_csv
from test_graph_data import all_series


def run(operation, a, b=None, **options):
    return calculate(Calculation(operation, a, b, **options), "S1.calc1")


def result(operation, a, b=None, **options):
    return [v.number for v in run(operation, a, b, **options).values]


def altered(series, numbers=None, unit="same", kind=None):
    """The same channel with other values, unit or type."""
    channel = series.channel
    if numbers is not None:
        values = [
            ParsedValue("", ValueStatus.MISSING)
            if n is None
            else ParsedValue(str(n), ValueStatus.NUMERIC, float(n))
            for n in numbers
        ]
        channel = dataclasses.replace(channel, values=values)
    if unit != "same":
        channel = dataclasses.replace(channel, original_unit=unit)
    if kind:
        channel = dataclasses.replace(channel, measurement_type=kind)
    return build_series(series.timeline, series.stream, dataclasses.replace(channel))


@pytest.fixture
def pair(load):
    """Two streams: A at 0.0, 0.3, 0.6, 0.9, 1.2 and B 0.1 later."""
    a, b = all_series(load("markers.csv"))
    return altered(a, [10, 20, 30, 40, 50], "bar"), altered(b, [1, 2, 0, -4, 5], "bar")


@pytest.fixture
def same_stream(load):
    a, b = [s for s in all_series(load("cluster_driving.CSV")) if s.stream.label == "Group B"][1:3]
    return a, b


def test_difference_uses_the_nearest_sample_and_says_how_far_it_was(pair):
    channel = run(Operation.DIFFERENCE, *pair)
    assert [v.number for v in channel.values] == [9, 18, 30, 44, 45]
    assert channel.original_unit == "bar"
    assert channel.derivation.inputs == ("Engine Speed", "Load")
    assert "nearest sample, measured up to 0.10 s from A" in channel.derivation.method


def test_interpolation_only_when_asked_and_only_between_samples(pair):
    values = result(Operation.DIFFERENCE, *pair, alignment=Alignment.LINEAR)
    assert values[0] is None  # before B's first sample
    # B at 0.3 is two thirds of the way from 1 (0.1 s) to 2 (0.4 s).
    assert values[1] == pytest.approx(20 - (1 + 2 / 3))


def test_percent_and_ratio(pair):
    assert result(Operation.PERCENT, *pair) == [900, 900, None, 1100, 900]
    assert result(Operation.RATIO, *pair) == [10, 10, None, -10, 10]
    channel = run(Operation.RATIO, *pair)
    assert channel.original_unit is None
    assert "1 of 5 samples could not be calculated." in channel.derivation.notes


def test_channels_of_one_stream_need_no_alignment(same_stream):
    a, b = same_stream
    channel = run(Operation.RATIO, a, b)
    assert channel.original_unit == "l per ohms"
    assert "same sample" in channel.derivation.method
    assert channel.values[0].number == pytest.approx(a.numbers[0] / b.numbers[0])


def test_units_are_checked(pair):
    a, b = pair
    for operation in (Operation.DIFFERENCE, Operation.PERCENT):
        with pytest.raises(CalculationError, match="units differ: bar and hPa"):
            run(operation, a, altered(b, unit="hPa"))
    assert run(Operation.RATIO, a, altered(b, unit="hPa")).original_unit == "bar per hPa"
    assert "no unit" in run(Operation.DIFFERENCE, a, altered(b, unit=None)).derivation.notes[0]


def test_ratio_of_temperatures_is_refused(pair):
    a, b = (altered(s, unit="°C") for s in pair)
    assert run(Operation.DIFFERENCE, a, b).original_unit == "°C"
    for operation in (Operation.PERCENT, Operation.RATIO):
        with pytest.raises(CalculationError, match="zero is arbitrary"):
            run(operation, a, b)


def test_values_of_unknown_kind_come_with_a_warning(pair):
    a, b = pair
    channel = run(Operation.DIFFERENCE, altered(a, kind=MeasurementType.UNKNOWN), b)
    assert "code or a state" in channel.derivation.notes[0]


def test_text_channels_are_refused(load):
    series = {s.name: s for s in all_series(load("states.csv"))}
    with pytest.raises(CalculationError, match="no numbers"):
        run(Operation.RATE, series["Brake Switch"])


def test_a_missing_sample_of_b_is_not_replaced_by_another(pair):
    a, b = pair
    values = result(Operation.DIFFERENCE, a, altered(b, [1, None, 0, -4, 5]))
    assert values == [9, None, 30, 44, 45]


def test_segments_and_missing_clocks_are_refused(load):
    first, second = all_series(load("resumed_same_layout.csv"))
    with pytest.raises(CalculationError, match="different recording segments"):
        run(Operation.DIFFERENCE, first, second)
    untimed = all_series(load("no_time_values.csv"), clock=False)[0]
    with pytest.raises(CalculationError, match="no clock"):
        run(Operation.RATE, untimed)
    with pytest.raises(CalculationError, match="two different"):
        run(Operation.DIFFERENCE, first, first)
    with pytest.raises(CalculationError, match="Choose channel B"):
        run(Operation.DIFFERENCE, first)


def test_a_backward_clock_cannot_be_aligned(pair):
    a, b = pair
    axis = dataclasses.replace(
        b.stream.time_axis,
        values=[ParsedValue(str(t), ValueStatus.NUMERIC, t) for t in (0.1, 0.4, 0.2, 0.7, 1.0)],
    )
    stream = dataclasses.replace(b.stream, time_axis=axis)
    with pytest.raises(CalculationError, match="runs backwards"):
        run(Operation.DIFFERENCE, a, build_series(b.timeline, stream, b.channel))


def test_rate_of_change(pair):
    channel = run(Operation.RATE, altered(pair[0], [10, 13, None, 7, 7]))
    assert channel.original_unit == "bar per s"
    values = [v.number for v in channel.values]
    assert values[:4] == [None, pytest.approx(10), None, None]
    assert values[4] == 0


def test_rate_is_not_calculated_over_gaps_or_repeated_times(load):
    gap = all_series(load("cluster_time_gap.CSV"))[0]
    after = int(np.flatnonzero(~gap.linked)[0]) + 1
    values = result(Operation.RATE, gap)
    assert values[0] is None and values[after] is None and values[after + 1] is not None
    # Times 0.0 0.3 0.3 0.6 0.2 0.9: neither the repeat nor the jump back has a rate.
    odd = result(Operation.RATE, all_series(load("duplicate_reversed_times.csv"))[0])
    assert [v is None for v in odd[:5]] == [True, False, True, False, True]


def test_moving_average(pair):
    a = altered(pair[0], [10, 20, 60, 40, 50])
    assert result(Operation.AVERAGE, a, window=0.6) == [15, 30, 40, 50, 45]
    assert result(Operation.AVERAGE, a, window=0.1) == [10, 20, 60, 40, 50]
    with_hole = altered(a, [10, None, 60, 40, 50])
    assert result(Operation.AVERAGE, with_hole, window=0.6) == [10, None, 50, 50, 45]
    with pytest.raises(CalculationError, match="longer than zero"):
        run(Operation.AVERAGE, a, window=0)


def test_moving_average_does_not_cross_a_gap(load):
    gap = all_series(load("cluster_time_gap.CSV"))[0]
    last = int(np.flatnonzero(~gap.linked)[0])
    numbers = np.where(np.arange(len(gap.numbers)) <= last, 0.0, 100.0)
    values = result(Operation.AVERAGE, altered(gap, numbers.tolist()), window=1e6)
    assert set(values) == {0, 100}


def test_moving_average_without_a_clock_counts_samples(load):
    series = all_series(load("no_time_values.csv"), clock=False)[0]
    channel = run(Operation.AVERAGE, series, window=2)
    assert channel.values[1].number == pytest.approx(series.numbers[:3].mean())
    assert "2 samples" in channel.display_label


def test_a_result_works_like_any_channel(pair, load, tmp_path):
    a, b = pair
    channel = run(Operation.DIFFERENCE, a, b)
    series = build_series(a.timeline, a.stream, channel)
    assert series.name == "Engine Speed - Load (calculated)"
    assert numeric_statistics(series).maximum == 45
    assert len(drawn_points(series).x) == 5
    again = run(Operation.AVERAGE, series, window=0.6)
    assert again.derivation.inputs == (series.name,)
    assert channel not in a.timeline.segment.channels


def test_export_uses_the_decimal_separator_of_the_log(load, tmp_path):
    document = load("semicolon_decimal_comma.csv")
    a = next(s for s in all_series(document) if s.channel.measurement_type is MeasurementType.CONTINUOUS)
    channel = run(Operation.AVERAGE, a, window=0.7)
    channel.values[0] = ParsedValue("1.5", ValueStatus.NUMERIC, 1.5)
    target = tmp_path / "out.csv"
    export_csv(target, document, [build_series(a.timeline, a.stream, channel)])
    lines = target.read_text(encoding="utf-8-sig").splitlines()
    assert "(calculated)" in lines[0]
    assert lines[1].endswith(";1,5")


def test_export_uses_the_decimal_separator_of_the_segment(load, tmp_path):
    document = load("mixed_decimal_segments.csv")
    pressures = [s for s in all_series(document) if s.name.startswith("Pressure")]
    lines = []
    for number, a in enumerate(pressures):
        channel = run(Operation.AVERAGE, a, window=0.7)
        channel.values[0] = ParsedValue("1.5", ValueStatus.NUMERIC, 1.5)
        target = tmp_path / f"{number}.csv"
        export_csv(target, document, [build_series(a.timeline, a.stream, channel)])
        lines.append(target.read_text(encoding="utf-8-sig").splitlines()[1])
    first, second = lines
    assert first.endswith(',"1,5"') and second.endswith(",1.5")
