"""Time axes belong to streams and are never invented or repaired."""

from app.core.models import TimeKind, ValueStatus
from app.core.validation import summarise_intervals
from conftest import channel, codes


def test_t11_each_stream_has_its_own_axis(load):
    streams = load("cluster_driving.CSV").segments[0].streams
    assert [s.time_axis.column for s in streams] == [1, 6, 11]
    assert [s.time_axis.numbers[0] for s in streams] == [448.75, 449.13, 449.50]
    assert all(s.time_axis.kind is TimeKind.ELAPSED for s in streams)


def test_t11_row_order_of_streams_varies_between_logs(load):
    streams = load("cluster_time_gap.CSV").segments[0].streams
    first = [s.time_axis.numbers[0] for s in streams]
    assert first[1] < first[2] < first[0]


def test_controller_clock_is_a_channel_not_the_time_axis(load):
    doc = load("cluster_driving.CSV")
    clock = channel(doc, "Time")
    assert clock.values[0].raw == "12:00"
    assert "CLOCK_TEXT" in clock.quality_flags
    assert len(doc.segments[0].streams) == 3


def test_t24_invalid_times_keep_their_samples(load):
    doc = load("invalid_times.csv")
    axis = doc.segments[0].streams[0].time_axis
    assert axis.numbers == [0.0, None, 0.6, None, 1.2]
    assert [v.status for v in axis.values][1::2] == [ValueStatus.MISSING, ValueStatus.TEXT]
    assert doc.channels[0].valid_count == 5
    assert "INVALID_TIME" in codes(doc)


def test_t24_without_times_samples_are_numbered(load):
    doc = load("no_time_values.csv")
    assert doc.segments[0].streams[0].x_axis_label == "Sample"
    assert "TIME_NOT_NUMERIC" in codes(doc)


def test_t25_irregular_intervals_and_gaps(load):
    doc = load("irregular_times.csv")
    assert {"IRREGULAR_INTERVAL", "TIME_GAP"} <= codes(doc)
    summary = summarise_intervals(doc.segments[0].streams[0])
    assert round(summary.median, 2) == 0.3 and round(summary.maximum, 2) == 7.2


def test_t25_genuine_gap(load):
    doc = load("cluster_time_gap.CSV")
    gaps = [d for d in doc.all_diagnostics if d.code == "TIME_GAP"]
    assert len(gaps) == 3 and len({d.row for d in gaps}) == 1


def test_regular_genuine_log_has_no_gap(load):
    assert "TIME_GAP" not in codes(load("cluster_driving.CSV"))


def test_t26_duplicate_and_reversed_times_are_reported_not_sorted(load):
    doc = load("duplicate_reversed_times.csv")
    assert {"DUPLICATE_TIME", "REVERSED_TIME"} <= codes(doc)
    assert doc.segments[0].streams[0].time_axis.numbers == [0, 0.3, 0.3, 0.6, 0.2, 0.9, 1.2]
