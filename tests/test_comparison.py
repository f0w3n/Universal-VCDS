import dataclasses

import numpy as np
import pytest

from app.analysis.calculations import Alignment, CalculationError
from app.analysis.comparison import (
    Match,
    Recording,
    aligned_series,
    candidates,
    difference,
    matching_start,
)
from app.analysis.statistics import numeric_statistics
from test_calculations import altered


def recording(document, segment=0):
    return Recording(document, document.segments[segment])


def matches(first, name, second):
    stream, channel = next((s, c) for s, c in first.channels() if c.display_label == name)
    return candidates(first, stream, channel, second)


def pair_of(first, second, name):
    stream, channel = next((s, c) for s, c in first.channels() if c.display_label == name)
    best = candidates(first, stream, channel, second)[0]
    return Match(((stream, channel), (best.stream, best.channel)))


def with_controller(document, part_number):
    segment = document.segments[0]
    context = dataclasses.replace(segment.context, part_number=part_number)
    return Recording(document, dataclasses.replace(segment, context=context))


def test_same_place_and_name_in_the_same_controller_is_certain(load):
    first, second = recording(load("cluster_driving.CSV")), recording(load("cluster_engine_start.CSV"))
    best, *others = matches(first, "Engine Speed", second)
    assert best.certain and best.reason == "Same group and name"
    assert best.channel.group_id == "001"
    # The same name in another group is offered, but never as certain.
    assert [(o.certain, o.reason) for o in others] == [
        (False, "Same name, different or unknown place")
    ]


def test_column_order_does_not_matter(load):
    first, second = recording(load("three_channels.csv")), recording(load("three_channels_reordered.csv"))
    for stream, channel in first.channels():
        best = candidates(first, stream, channel, second)[0]
        assert best.certain and best.channel.display_label == channel.display_label
        assert best.reason == "Same group and field and name"


@pytest.mark.parametrize("part, words", [("999", "controller differs"), (None, "controller unknown")])
def test_another_controller_is_never_certain(load, part, words):
    first = recording(load("cluster_driving.CSV"))
    second = with_controller(load("cluster_driving.CSV"), part)
    best = matches(first, "Vehicle Speed", second)[0]
    assert not best.certain and words in best.reason


def test_channels_that_cannot_be_told_apart_are_not_certain(load):
    first, second = (recording(load("grouped_duplicate_names.csv")) for _ in range(2))
    names = [c.display_label for _, c in first.channels()]
    twice = [
        (s, c)
        for s, c in first.channels()
        if sum(
            (o.display_label, o.group_id, o.original_unit)
            == (c.display_label, c.group_id, c.original_unit)
            for _, o in first.channels()
        ) > 1
    ]
    for stream, channel in twice:
        best = candidates(first, stream, channel, second)[0]
        assert not best.certain and "several" in best.reason
    assert names


def test_other_units_are_not_offered(load):
    first, second = recording(load("cluster_driving.CSV")), recording(load("cluster_engine_start.CSV"))
    offered = matches(first, "Oil Temperature", second)
    assert {c.channel.original_unit for c in offered} == {"°C"}
    assert [c.reason for c in offered if c.channel.display_label != "Oil Temperature"] == [None, None]


def test_channels_without_a_clock_are_not_offered(load):
    first = recording(load("no_time_values.csv"))
    for stream, channel in first.channels():
        assert candidates(first, stream, channel, first) == []


def test_shift_moves_the_axis_but_not_the_clock(load):
    first, second = recording(load("cluster_driving.CSV")), recording(load("cluster_engine_start.CSV"))
    pair = pair_of(first, second, "Vehicle Speed")
    one, two = aligned_series((first, second), pair, (0.0, 100.0))
    assert one.x is not one.time and np.array_equal(one.x, one.time)
    assert np.allclose(two.x, two.time + 100)
    assert two.moment(0) == f"{two.time[0]:.2f} s"
    assert (one.name, two.name) == ("Log 1: Vehicle Speed", "Log 2: Vehicle Speed")


def test_range_is_measured_on_the_shared_axis(load):
    first = recording(load("markers.csv"))
    pair = pair_of(first, first, "Engine Speed")
    one, two = aligned_series((first, first), pair, (0.0, 0.3))
    assert numeric_statistics(one, (0.6, 0.9)).first == 1500
    assert numeric_statistics(two, (0.6, 0.9)).first == 900


@pytest.fixture
def shaped(load):
    """The same channel twice, at 0.0, 0.3 ... 1.2, with chosen values."""
    first = recording(load("markers.csv"))
    pair = pair_of(first, first, "Engine Speed")

    def make(one, two, shift):
        a, b = aligned_series((first, first), pair, (0.0, shift))
        result = []
        for series, numbers, name in ((a, one, "Log 1: "), (b, two, "Log 2: ")):
            new = altered(series, numbers)
            result.append(dataclasses.replace(new, x=series.x, prefix=name))
        return result

    return make


def test_difference_is_log_2_minus_log_1(shaped):
    one, two = shaped([1, 2, 3, 4, 5], [10, 20, 30, 40, 50], 0.0)
    result = difference(one, two, 0.0, Alignment.NEAREST, "d")
    assert result.numbers.tolist() == [9, 18, 27, 36, 45]
    assert result.name == "Log 2 - log 1: Engine Speed (calculated)"
    assert result.channel.derivation.inputs == ("Log 1: Engine Speed", "Log 2: Engine Speed")


def test_difference_follows_the_shift(shaped):
    one, two = shaped([0, 0, 0, 0, 0], [10, 20, 30, 40, 50], 0.6)
    result = difference(one, two, 0.6, Alignment.NEAREST, "d")
    assert [v.number for v in result.channel.values] == [None, 10, 10, 20, 30]
    linear = difference(one, two, 0.45, Alignment.LINEAR, "d")
    assert [v.number for v in linear.channel.values] == [
        None, None, pytest.approx(15), pytest.approx(25), pytest.approx(35),
    ]
    assert "Log 2 is interpolated" in linear.channel.derivation.method


def test_logs_that_do_not_overlap_have_no_difference(shaped):
    one, two = shaped([0, 0, 0, 0, 0], [1, 1, 1, 1, 1], 500.0)
    with pytest.raises(CalculationError, match="do not overlap"):
        difference(one, two, 500.0, Alignment.NEAREST, "d")


def test_matching_starts(load):
    first, second = recording(load("cluster_driving.CSV")), recording(load("markers.csv"))
    one = first.channels()[0]
    assert matching_start([Match((one, second.channels()[0]))], 1) == 448.75
    assert matching_start([Match((one, second.channels()[1]))], 1) == 448.65


def test_the_same_recording_is_recognised(load):
    document = load("resumed_same_layout.csv")
    again = load("resumed_same_layout.csv")
    assert recording(document).is_same(recording(again))
    assert not recording(document).is_same(recording(again, 1))


def test_three_logs_share_the_axis_of_log_1(load):
    first, second = recording(load("cluster_driving.CSV")), recording(load("cluster_engine_start.CSV"))
    pair = pair_of(first, second, "Vehicle Speed")
    logs = (first, second, second, first)
    match = Match((*pair.places, None, pair.places[0]))
    one, two, none, four = aligned_series(logs, match, (0.0, 100.0, 5.0, -2.0))
    assert none is None
    assert np.allclose(two.x, two.time + 100) and np.allclose(four.x, one.x - 2)
    assert four.name == "Log 4: Vehicle Speed"
    assert difference(one, four, 0.0, Alignment.NEAREST, "d").name.startswith("Log 4 - log 1: ")
    # A log without the channel cannot be lined up by it.
    assert matching_start([match], 2) == 0 and matching_start([match], 3) == 0
    assert matching_start([match], 1) == pytest.approx(one.time[0] - two.time[0], abs=0.006)
