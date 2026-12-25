import numpy as np
import pytest

from app.analysis.graph_data import Drawing, build_series, drawn_points, timelines
from app.core.models import MeasurementType


def all_series(document, clock=True):
    """Every channel on the first timeline of its segment that suits it."""
    return [
        build_series(t, stream, c)
        for t in timelines(document)
        if (t.clock is not None) is clock
        for stream in t.segment.streams
        if t.includes(t.segment, stream)
        for c in stream.channels
    ]


def lines(series):
    """The drawn line pieces as ((x, y), (x, y)) pairs."""
    points = drawn_points(series)
    xy = list(zip(points.x.tolist(), points.y.tolist()))
    return [(xy[i], xy[i + 1]) for i in np.flatnonzero(points.connect)]


def test_each_stream_keeps_its_own_clock(load):
    series = all_series(load("cluster_driving.CSV"))
    assert {s.x[0] for s in series} == {448.75, 449.13, 449.50}


def test_sample_axis_is_always_available_and_labelled_as_such(load):
    found = timelines(load("no_time_values.csv"))
    assert [t.label for t in found] == ["Sample"]
    assert [t.label for t in timelines(load("three_channels.csv"))] == ["Time [s]", "Sample"]
    series = all_series(load("three_channels.csv"), clock=False)[0]
    assert series.x[:3].tolist() == [1, 2, 3]
    assert series.time[0] == 0.0


def test_segments_are_never_on_the_same_timeline(load):
    found = timelines(load("resumed_same_layout.csv"))
    assert [(t.segment.id, t.label) for t in found] == [
        ("S1", "Time [s]"), ("S1", "Sample"), ("S2", "Time [s]"), ("S2", "Sample"),
    ]
    first, second = found[0], found[2]
    assert not first.includes(second.segment, second.segment.streams[0])


def test_line_is_broken_at_a_gap_in_time(load):
    document = load("cluster_time_gap.CSV")
    for clock in (True, False):
        for series in all_series(document, clock):
            assert (~series.linked).sum() == 1
            if series.drawing is Drawing.LINE:
                assert len(lines(series)) == len(series.x) - 2


def test_text_among_numbers_is_a_gap_not_a_zero(load):
    rail = next(s for s in all_series(load("status_values.csv")) if s.name == "Rail Pressure")
    points = drawn_points(rail)
    assert points.y.tolist() == [300, 310, 315, 320, 325]
    # The first sample has no neighbour, so it is drawn as a point.
    assert (points.alone_x.tolist(), points.alone_y.tolist()) == ([0.1], [300])
    assert lines(rail)[0] == ((0.7, 310), (1.0, 315))


def test_samples_without_a_readable_time_are_not_placed(load):
    series = all_series(load("invalid_times.csv"))[0]
    points = drawn_points(series)
    assert points.alone_x.tolist() == [0.0, 0.6, 1.2]
    assert not points.connect.any()
    assert series.moment(1) == "sample 2"


def test_time_running_backwards_is_not_joined(load):
    series = all_series(load("duplicate_reversed_times.csv"))[0]
    assert ((0.6, 903), (0.2, 904)) not in lines(series)
    assert ((0.3, 901), (0.3, 902)) in lines(series)


def test_states_hold_until_the_next_sample(load):
    brake = next(s for s in all_series(load("states.csv")) if s.name == "Brake Switch")
    assert brake.channel.measurement_type is MeasurementType.BOOLEAN
    assert brake.states == ["OFF", "ON"]
    assert lines(brake)[:3] == [((0, 1), (0.3, 1)), ((0.3, 1), (0.3, 0)), ((0.3, 0), (0.6, 0))]


def test_channels_that_cannot_be_drawn_say_why(load):
    clock = next(s for s in all_series(load("cluster_driving.CSV")) if s.name == "Time")
    assert (clock.drawing is None) == (len(clock.states) > 12)
    empty = [s for s in all_series(load("empty_cells.csv")) if not s.states]
    assert all(s.not_drawn_reason == "it has no readable values" for s in empty)


def test_duplicate_names_are_told_apart(load):
    names = [s.name for s in all_series(load("cluster_driving.CSV"))]
    assert len(set(names)) == len(names)
    assert "Engine Speed (Group A)" in names


def test_nearest_sample(load):
    speed = all_series(load("three_channels.csv"))[0]
    assert speed.nearest(speed.x[2] + 0.01) == 2
    assert speed.nearest(speed.x[-1] + 100) is None
    gap = all_series(load("cluster_time_gap.CSV"))[0]
    before = int(np.flatnonzero(~gap.linked)[0])
    assert gap.nearest((gap.x[before] + gap.x[before + 1]) / 2) is None


def test_markers_are_placed_at_the_earliest_time_of_their_row(load):
    by_time, by_sample = timelines(load("markers.csv"))
    assert by_time.marker_positions() == [(0.3, "1"), (0.9, "2")]
    assert by_sample.marker_positions() == [(2.0, "1"), (4.0, "2")]


@pytest.mark.parametrize("name", ["sparse_rpm_only.csv", "one_channel.csv", "generic_semicolon.csv"])
def test_every_readable_sample_is_drawn(load, name):
    for series in all_series(load(name), clock=False):
        if series.drawing in (Drawing.LINE, Drawing.POINTS):
            assert drawn_points(series).y.tolist() == [n for n in series.numbers if n == n]
