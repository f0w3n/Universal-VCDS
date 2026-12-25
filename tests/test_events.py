import numpy as np
import pytest

from app.analysis.events import (
    EventKind,
    find_events,
    marker_events,
    suggested_threshold,
)
from app.analysis.graph_data import timelines
from test_calculations import altered
from test_graph_data import all_series


@pytest.fixture
def shaped(load):
    """A channel with a clock of 60 even samples whose values can be chosen."""
    base = all_series(load("cluster_driving.CSV"))[0]

    def make(*numbers):
        padded = list(numbers) + [numbers[-1]] * (len(base.numbers) - len(numbers))
        return altered(base, padded)

    return make


def indexes(events):
    return [e.index for e in events]


def test_peaks_need_a_change_on_both_sides(shaped):
    series = shaped(0, 5, 10, 4, 6, 3, 20, 20, 1)
    assert indexes(find_events(series, EventKind.PEAK, 5)) == [2, 6]
    assert indexes(find_events(series, EventKind.PEAK, 2)) == [2, 4, 6]
    assert indexes(find_events(series, EventKind.PEAK, 15)) == [6]
    assert find_events(series, EventKind.PEAK, 50) == []


def test_low_points(shaped):
    series = shaped(0, 5, 10, 4, 6, 3, 20, 20, 1)
    assert indexes(find_events(series, EventKind.LOW, 5)) == [5]
    event = find_events(series, EventKind.LOW, 5)[0]
    assert (event.value, event.channel_name) == ("3 km/h", "Vehicle Speed")
    assert event.moment == series.moment(5)


def test_the_edge_of_a_recording_is_not_a_peak(shaped):
    assert find_events(shaped(100, 50, 0), EventKind.PEAK, 10) == []
    assert find_events(shaped(0, 50, 100), EventKind.PEAK, 10) == []


def test_missing_samples_split_the_search(shaped):
    # The fall after 10 was not seen, so 10 is not known to be a peak.
    assert find_events(shaped(0, 10, None, 0), EventKind.PEAK, 5) == []


def test_rapid_changes_are_joined(shaped):
    series = shaped(0, 20, 60, 61, 61, 30, 30)
    (rise,) = find_events(series, EventKind.RISE, 10)
    assert (rise.index, rise.value) == (0, "+60 km/h")
    assert rise.details.startswith("from 0 to 60 km/h in ")
    fastest = 40 / (series.time[2] - series.time[1])
    assert f"fastest {fastest:.3g} km/h per s" in rise.details
    (fall,) = find_events(series, EventKind.FALL, 10)
    assert (fall.index, fall.value) == (4, "-31 km/h")


def test_a_gap_is_not_a_rapid_change(load):
    gap = all_series(load("cluster_time_gap.CSV"))[0]
    last = int(np.flatnonzero(~gap.linked)[0])
    numbers = [0.0 if i <= last else 1e9 for i in range(len(gap.numbers))]
    assert find_events(altered(gap, numbers), EventKind.RISE, 0.001) == []


def test_search_can_be_limited_to_a_range(shaped):
    series = shaped(0, 10, 0, 10, 0)
    chosen = (series.x[2], series.x[4])
    assert indexes(find_events(series, EventKind.PEAK, 5)) == [1, 3]
    assert indexes(find_events(series, EventKind.PEAK, 5, chosen)) == [3]


def test_suggested_thresholds_find_the_largest_event(shaped):
    series = shaped(0, 30, 0, 10, 0)
    for kind in (EventKind.PEAK, EventKind.RISE, EventKind.FALL):
        assert 0 in indexes(find_events(series, kind, suggested_threshold(series, kind))) or 1 in (
            indexes(find_events(series, kind, suggested_threshold(series, kind)))
        )
    flat = shaped(5)
    assert suggested_threshold(flat, EventKind.PEAK) == 0
    assert find_events(flat, EventKind.PEAK, 0) == []


def test_markers_are_placed_at_the_earliest_time_of_their_row(load):
    document = load("markers.csv")
    by_time, by_sample = timelines(document)
    events = marker_events(document)
    assert [(e.position(by_time), e.value) for e in events] == [(0.3, "1"), (0.9, "2")]
    assert [e.position(by_sample) for e in events] == [2.0, 4.0]
    assert events[0].details == "Group 001 field 0: 0.30, Group 002 field 0: 0.40"
    assert events[0].line == document.segments[0].markers[0].row


def test_an_event_belongs_to_its_segment(load):
    document = load("resumed_same_layout.csv")
    first, _, second, _ = timelines(document)
    series = altered(all_series(document)[0], [0, 9, 0, 0, 0, 0])
    (event,) = find_events(series, EventKind.PEAK, 5)
    assert event.position(first) == 0.3
    assert event.position(second) is None
