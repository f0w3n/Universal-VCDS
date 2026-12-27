"""Encoding, delimiter, decimal convention and file classification."""

import pytest

from app.core.import_service import import_file
from app.core.models import DecimalConvention, FileClass, ValueStatus
from app.parsers.vcds.value_parser import detect_decimal
from conftest import channel, codes, numbers


def test_t19_semicolon_and_decimal_comma(load):
    doc = load("semicolon_decimal_comma.csv")
    assert (doc.delimiter, doc.decimal) == (";", DecimalConvention.COMMA)
    assert numbers(channel(doc, "Boost Pressure"))[:2] == [1000.5, 1250.0]
    assert numbers(channel(doc, "Intake Temperature"))[:2] == [-5.0, -4.5]
    assert doc.segments[0].streams[0].time_axis.numbers[1] == 0.3


def test_t19_plain_table(load):
    doc = load("generic_semicolon.csv")
    assert doc.file_class is FileClass.GENERIC_CSV
    assert numbers(channel(doc, "Boost")) == [1000.5, 1250.0, 1400.2]


def test_t20_comma_and_decimal_point(load):
    doc = load("three_channels.csv")
    assert (doc.delimiter, doc.decimal) == (",", DecimalConvention.POINT)
    assert not doc.needs_decision


def test_t21_decimal_commas_split_by_comma_delimiter(load):
    doc = load("ambiguous_delimiter.csv")
    assert doc.needs_decision
    assert "DATA_WIDER_THAN_HEADER" in codes(doc)


def test_t21_ambiguous_decimal_is_not_converted(load):
    doc = load("ambiguous_decimal.csv")
    assert doc.decimal is DecimalConvention.AMBIGUOUS
    assert doc.needs_decision
    values = channel(doc, "Pressure").values
    assert {v.status for v in values} == {ValueStatus.AMBIGUOUS}
    assert [v.raw for v in values] == ["1,250", "1,300", "1,425"]


def test_t21_user_choice_resolves_ambiguity(load):
    doc = load("ambiguous_decimal.csv", decimal=DecimalConvention.COMMA)
    assert not doc.needs_decision
    assert numbers(channel(doc, "Pressure")) == [1.25, 1.3, 1.425]


def test_each_segment_is_read_with_its_own_decimal_separator(load):
    """VCDS continues with points in a log that a spreadsheet program saved with commas."""
    doc = load("mixed_decimal_segments.csv")
    assert doc.decimal is DecimalConvention.BY_SEGMENT
    assert [s.decimal for s in doc.segments] == [DecimalConvention.COMMA, DecimalConvention.POINT]
    assert not doc.needs_decision and "DECIMAL_BY_SEGMENT" in codes(doc)
    pressures = [c for c in doc.channels if c.display_label == "Pressure"]
    assert [numbers(c) for c in pressures] == [[1000.5, 1010.5, 1020.5], [1030.5, 1040.5, 1050.5]]
    assert [s.streams[0].time_axis.numbers for s in doc.segments] == [[0.1, 0.7, 1.3], [0.2, 0.8, 1.4]]


def test_a_chosen_decimal_separator_is_used_for_every_segment(load):
    doc = load("mixed_decimal_segments.csv", decimal=DecimalConvention.POINT)
    assert {s.decimal for s in doc.segments} == {doc.decimal} == {DecimalConvention.POINT}


def test_t21_equal_delimiters_are_not_guessed(tmp_path):
    path = tmp_path / "equal.csv"
    path.write_text("a;b\tc\n1;2\t3\n4;5\t6\n")
    doc = import_file(path)
    assert "AMBIGUOUS_DELIMITER" in codes(doc)
    assert doc.needs_decision and doc.segments == []


@pytest.mark.parametrize(
    ("cells", "delimiter", "expected"),
    [
        (["1.5", "2.25"], ",", DecimalConvention.POINT),
        (["1.234"], ",", DecimalConvention.POINT),
        (["1.234"], ";", DecimalConvention.AMBIGUOUS),
        (["0,998", "1,002"], ";", DecimalConvention.COMMA),
        (["1,5", "2.5"], ";", DecimalConvention.AMBIGUOUS),
        (["1", "2"], ";", DecimalConvention.NONE),
    ],
)
def test_decimal_evidence(cells, delimiter, expected):
    assert detect_decimal(cells, delimiter)[0] is expected


def test_t22_utf8_with_bom(load):
    doc = load("utf8_bom.csv")
    assert doc.encoding == "utf-8-sig"
    assert channel(doc, "Außentemperatur").original_unit == "°C"
    assert doc.segments[0].context.recorded_at.startswith("Monday")


def test_t23_windows_encoding(load):
    doc = load("location_ids_german.csv")
    assert doc.encoding == "cp1252"
    assert channel(doc, "Außentemperatur").original_unit == "°C"
    assert "ENCODING_UNCERTAIN" not in codes(doc)


def test_t23_uncertain_encoding_is_reported_and_can_be_chosen(load):
    assert "ENCODING_UNCERTAIN" in codes(load("cp1251_labels.csv"))
    doc = load("cp1251_labels.csv", encoding="cp1251")
    assert channel(doc, "Обороты двигателя").original_unit == "/min"


def test_wrong_encoding_choice_is_reported(load):
    doc = load("cp1251_labels.csv", encoding="utf-8")
    assert codes(doc) == {"ENCODING_FAILED"}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("blockmap-000-000-000-A.CSV", FileClass.VCDS_CHANNEL_MAP),
        ("adaptation_record.csv", FileClass.VCDS_ADAPTATION),
        ("basic_settings_record.csv", FileClass.VCDS_OTHER),
    ],
)
def test_t28_other_vcds_files_are_not_time_series(load, name, expected):
    doc = load(name)
    assert doc.file_class is expected
    assert doc.segments == []
    assert "NOT_A_TIME_SERIES" in codes(doc)
    assert doc.rows  # still inspectable


def test_t28_renamed_channel_map_is_not_a_vcds_time_series(load, tmp_path):
    path = tmp_path / "renamed.csv"
    path.write_bytes(load("blockmap-000-000-000-A.CSV").path.read_bytes())
    assert import_file(path).file_class is not FileClass.VCDS_TIME_SERIES


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "EMPTY_FILE"),
        (b"\x00\x01\x02", "BINARY_DATA"),
        (b"just some text\r\n", "NO_DELIMITER"),
        (b"hello, world\r\nmore, words\r\n", "UNSUPPORTED_LAYOUT"),
    ],
)
def test_unusable_files_are_explained(tmp_path, data, code):
    path = tmp_path / "file.csv"
    path.write_bytes(data)
    doc = import_file(path)
    assert code in codes(doc)
    assert doc.segments == []
