"""Headers, channels, streams, segments and markers."""

import hashlib
import re

import pytest

from app.core.import_service import import_file
from app.core.models import ColumnRole, FileClass
from conftest import FIXTURES, channel, codes, fixture_path, numbers

ALL_FIXTURES = sorted(p for p in FIXTURES.rglob("*") if p.suffix.lower() == ".csv")
GENUINE = sorted((FIXTURES / "genuine").glob("*.CSV"))
# The logs with groups 001, 002 and 050 of the instrument cluster.
CLUSTER = [p for p in GENUINE if p.stem in ("cluster_driving", "cluster_engine_start", "cluster_time_gap")]


@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.name)
def test_nothing_is_lost_and_the_source_is_untouched(path):
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    doc = import_file(path)
    assert doc.source_unchanged
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before

    # Every non-blank row of an imported file is in exactly one place.
    if doc.segments:
        placed = [
            r.line
            for s in doc.segments
            for r in s.header_rows + s.data_rows + s.unparsed_rows
            if not r.is_blank
        ]
        assert sorted(placed) == [r.line for r in doc.rows if not r.is_blank]
    # Every column has a role and every channel keeps one value per data row.
    for segment in doc.segments:
        width = max(len(r.cells) for r in segment.header_rows[-3:] + segment.data_rows)
        assert [c.index for c in segment.columns] == list(range(len(segment.columns)))
        assert len(segment.columns) >= width
        for item in segment.channels:
            assert [v.raw for v in item.values] == segment.raw_column(item.column)


def test_t01_one_channel(load):
    doc = load("one_channel.csv")
    assert doc.file_class is FileClass.VCDS_TIME_SERIES
    assert [c.display_label for c in doc.channels] == ["Engine Speed"]
    assert numbers(doc.channels[0]) == [850, 1200, 1800, 2400, 2900, 3100]
    assert "ROW_TOO_SHORT" not in codes(doc)


def test_t02_three_channels(load):
    doc = load("three_channels.csv")
    assert [(c.display_label, c.original_unit) for c in doc.channels] == [
        ("Engine Speed", "/min"),
        ("Boost Pressure (actual)", "hPa"),
        ("Intake Temperature", "°C"),
    ]


def test_t04_order_does_not_change_the_channels(load):
    def by_name(doc):
        return {
            c.display_label: (c.original_unit, c.group_id, c.field_id, numbers(c))
            for c in doc.channels
        }

    first, second = load("three_channels.csv"), load("three_channels_reordered.csv")
    assert [c.display_label for c in first.channels] != [c.display_label for c in second.channels]
    assert by_name(first) == by_name(second)


@pytest.mark.parametrize("path", CLUSTER, ids=lambda p: p.name)
def test_t03_t05_t06_t07_genuine_grouped_log(path):
    doc = import_file(path)
    segment = doc.segments[0]
    assert [(s.label, s.group_id) for s in segment.streams] == [
        ("Group A", "001"),
        ("Group B", "002"),
        ("Group C", "050"),
    ]
    assert [[(c.display_label, c.original_unit) for c in s.channels] for s in segment.streams] == [
        [
            ("Vehicle Speed", "km/h"),
            ("Engine Speed", "/min"),
            ("Oil Pressure Switch 2", None),
            ("Time", None),
        ],
        [
            ("Odometer", "km"),
            ("Fuel Level", "l"),
            ("Fuel Sender Resistance", "ohms"),
            ("Ambient Temperature", "°C"),
        ],
        [
            ("Odometer", "km"),
            ("Engine Speed", "/min"),
            ("Oil Temperature", "°C"),
            ("Coolant Temperature", "°C"),
        ],
    ]
    assert channel(doc, "Oil Pressure Switch 2").label_parts == ("Oil Pressure", "Switch 2")
    assert segment.context.part_number == "1J0 920 826 C"
    assert segment.context.component == "KOMBI+WEGFAHRSP VDO V13"
    assert segment.context.address is None  # the file does not state it


def test_t08_numeric_groups_with_one_shared_time_column(load):
    doc = load("shared_time.csv")
    (stream,) = doc.segments[0].streams
    assert [(c.group_id, c.field_id) for c in stream.channels] == [
        ("056", "0"),
        ("086", "0"),
        ("346", "0"),
    ]
    assert stream.group_id is None
    # Group codes after the last channel are filler, not channels.
    roles = [c.role for c in doc.segments[0].columns[5:]]
    assert set(roles) == {ColumnRole.PLACEHOLDER}


def test_t09_group_identifiers(load):
    doc = load("three_channels.csv")
    assert [(c.group_id, c.field_id) for c in doc.channels] == [("002", "0"), ("011", "3"), ("007", "1")]


def test_t10_location_identifiers(load):
    doc = load("location_ids_german.csv")
    assert [(c.location_id, c.group_id, c.display_label) for c in doc.channels] == [
        ("IDE00021", "004", "Motordrehzahl"),
        ("IDE00190", "026", "Ladedruck: Sollwert"),
        ("IDE00191", "027", "Ladedruck: Istwert"),
        ("IDE00025", "035", "Außentemperatur"),
    ]
    assert doc.segments[0].streams[0].time_axis.original_label == "Zeit"


def test_t12_duplicate_names_stay_separate(load):
    doc = load("grouped_duplicate_names.csv")
    voltages = [c for c in doc.channels if c.display_label == "Voltage"]
    assert len({c.id for c in voltages}) == 4
    assert numbers(voltages[0]) != numbers(voltages[1])
    assert "DUPLICATE_NAME" in codes(doc)


def test_group_that_was_not_running(load):
    stream = load("grouped_duplicate_names.csv").segments[0].streams[2]
    assert stream.label == "Group C: Not Running"
    assert (stream.group_id, stream.channels) == (None, [])


def test_names_follow_the_values_when_group_a_was_not_running(load):
    doc = load("cluster_group_a_not_running.CSV")
    first, second, third = doc.segments[0].streams
    assert (first.label, first.channels) == ("Group A: Not Running", [])
    assert [(s.group_id, s.time_axis.numbers[:2]) for s in (second, third)] == [
        ("003", [0.65, 1.35]), ("002", [0.34, 1.01]),
    ]
    assert [(c.display_label, c.original_unit, c.values[0].raw) for c in doc.channels] == [
        ("Coolant Temperature", "°C", "5.0"),
        ("Oil Level", None, "OK"),
        ("Oil Temperature", "°C", "8.0"),
        ("Odometer", "km", "100000"),
        ("Fuel Level", "l", "48.0"),
        ("Fuel Sender Resistance", "ohms", "253"),
        ("Ambient Temperature", "°C", "5.0"),
    ]
    assert "HEADER_SHIFTED" in codes(doc) and not doc.needs_decision
    # The original header stays inspectable.
    assert doc.segments[0].header_rows[-1].cell(12) == "STAMP"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # Times that stand still, and a name that would have no place.
        (rb"(?m)^,,,,,,[\d.]+,", b",,,,,,1.00,"),
        (rb"(?m)^,TIME,,,,,,,", b",TIME,,,,,,Lost,"),
    ],
)
def test_names_are_not_trusted_if_the_data_does_not_confirm_their_place(tmp_path, old, new):
    path = tmp_path / "log.csv"
    data, count = re.subn(old, new, fixture_path("cluster_group_a_not_running.CSV").read_bytes())
    assert count
    path.write_bytes(data)
    doc = import_file(path)
    assert "HEADER_MISALIGNED" in codes(doc)
    assert doc.needs_decision


def test_group_numbers_survive_a_spreadsheet_program(load):
    resaved, original = load("mixed_decimal_segments.csv").segments
    for segment in (resaved, original):
        assert [(s.label, s.group_id) for s in segment.streams] == [
            ("Group A", "001"), ("Group B", "002"),
        ]


def test_genuine_single_fields(load):
    doc = load("engine_single_fields.CSV")
    assert [(c.group_id, c.field_id, c.original_unit) for c in doc.channels] == [
        ("001", "0", "/min"), ("001", "1", "mg/str"), ("001", "3", "°C"),
        ("007", "0", "°C"), ("007", "2", "°C"),
    ]
    assert len(doc.segments[0].streams) == 5


def test_t13_missing_units(load):
    doc = load("missing_units.csv")
    assert [c.original_unit for c in doc.channels] == [None, None, "V"]


def test_t16_markers(load):
    segment = load("markers.csv").segments[0]
    assert [(m.value, m.row, m.timestamps) for m in segment.markers] == [
        ("1", 9, {"S1.1": 0.3, "S1.2": 0.4}),
        ("2", 11, {"S1.1": 0.9, "S1.2": 1.0}),
    ]


def test_t17_repeated_header_starts_a_segment(load):
    doc = load("resumed_same_layout.csv")
    assert [(s.header_start, s.header_end, s.data_end) for s in doc.segments] == [
        (1, 7, 13),
        (14, 20, 24),
    ]
    assert [len(s.data_rows) for s in doc.segments] == [6, 4]
    assert len({c.id for c in doc.channels}) == 2


def test_t17_damaged_last_row_is_not_taken_for_a_header(load):
    first, second = load("resumed_without_session_row.csv").segments
    assert first.data_rows[-1].line == 14
    assert second.header_start == 15


def test_t18_appended_segment_with_another_layout(load):
    first, second = load("appended_different_layout.csv").segments
    assert first.layout != second.layout
    assert [c.display_label for c in first.channels] == ["Engine Speed", "Load"]
    assert len(second.channels) == 8


def test_incomplete_header_is_kept_apart(load):
    doc = load("incomplete_header.csv")
    segment = doc.segments[0]
    assert "INCOMPLETE_HEADER" in codes(doc)
    assert len(segment.data_rows) == 6 and len(segment.unparsed_rows) == 2
    assert segment.markers == []


def test_t30_unknown_column_is_preserved(load):
    doc = load("unknown_column.csv")
    segment = doc.segments[0]
    unknown = [c for c in segment.columns if c.role is ColumnRole.UNKNOWN]
    assert len(unknown) == 1
    assert segment.raw_column(unknown[0].index)[0] == "extra7"
    assert "UNKNOWN_COLUMN" in codes(doc)


def test_quoted_delimiters_and_quotes(load):
    doc = load("quoted_fields.csv")
    assert [c.display_label for c in doc.channels] == ["Pressure, actual", 'The "raw" value']


def test_fixtures_hold_no_vehicle_identifiers():
    for path in GENUINE:
        first = path.read_bytes().split(b"\r\n")[0]
        assert b"VCID:" + b"0" * 20 + b"," in first
        assert first.startswith(b"Monday,01,January,2024,12:00:00:00000")
        for item in import_file(path).channels:
            if item.original_unit == "km":
                assert min(numbers(item)) == 100000


