"""Cell values and the kind of data a channel holds."""

import pytest

from app.core.models import DecimalConvention, MeasurementType, ValueStatus
from app.parsers.vcds.value_parser import parse_value
from conftest import channel, codes, numbers


@pytest.mark.parametrize(
    ("raw", "decimal", "status", "number"),
    [
        ("-12.5", DecimalConvention.POINT, ValueStatus.NUMERIC, -12.5),
        (" 7 ", DecimalConvention.NONE, ValueStatus.NUMERIC, 7),
        ("1.5E-3", DecimalConvention.POINT, ValueStatus.NUMERIC, 0.0015),
        ("-12,5", DecimalConvention.COMMA, ValueStatus.NUMERIC, -12.5),
        ("12,5", DecimalConvention.POINT, ValueStatus.INVALID, None),
        ("1.2.3", DecimalConvention.POINT, ValueStatus.INVALID, None),
        ("1e999", DecimalConvention.POINT, ValueStatus.INVALID, None),
        ("12,5", DecimalConvention.AMBIGUOUS, ValueStatus.AMBIGUOUS, None),
        ("  ", DecimalConvention.POINT, ValueStatus.MISSING, None),
        ("nan", DecimalConvention.POINT, ValueStatus.TEXT, None),
        ("Not Available", DecimalConvention.POINT, ValueStatus.TEXT, None),
    ],
)
def test_parse_value(raw, decimal, status, number):
    value = parse_value(raw, decimal)
    assert (value.raw, value.status, value.number) == (raw, status, number)


def test_t14_empty_cells_are_missing_not_zero(load):
    doc = load("empty_cells.csv")
    assert numbers(channel(doc, "Engine Speed")) == [850, None, 870, 880, None]
    assert channel(doc, "Engine Speed").missing_count == 2
    assert channel(doc, "Oil Temperature").missing_count == 1


def test_t15_status_text_and_damaged_numbers(load):
    doc = load("status_values.csv")
    rail, boost = channel(doc, "Rail Pressure"), channel(doc, "Boost Pressure")
    assert rail.values[1].status is ValueStatus.TEXT
    assert rail.values[1].raw == "Not Available"
    assert rail.measurement_type is MeasurementType.CONTINUOUS
    assert boost.values[5].status is ValueStatus.INVALID
    assert {"MIXED_VALUES", "INVALID_VALUES"} <= codes(doc)


def test_t27_sparse_rpm_only(load):
    doc = load("sparse_rpm_only.csv")
    assert numbers(channel(doc, "Engine Speed")) == [850, 1200, 1450, 900]
    load_channel = channel(doc, "Load")
    assert load_channel.measurement_type is MeasurementType.UNKNOWN
    assert load_channel.valid_count == 0


def test_t29_boolean_and_categorical(load):
    doc = load("states.csv")
    assert channel(doc, "Brake Switch").measurement_type is MeasurementType.BOOLEAN
    assert channel(doc, "Operating Mode").measurement_type is MeasurementType.CATEGORICAL


def test_t29_genuine_switch(load):
    switch = channel(load("cluster_engine_start.CSV"), "Oil Pressure Switch 2")
    assert switch.measurement_type is MeasurementType.CATEGORICAL
    assert {v.raw for v in switch.values} == {"Oil Pr. 2 <min", "Oil Pr. 2 OK"}


def test_bit_patterns_keep_their_zeros(load):
    readiness = channel(load("states.csv"), "Readiness")
    assert readiness.values[0].raw == "00010010"
    assert readiness.values[0].number is None


def test_whole_numbers_without_unit_are_not_guessed(load):
    gear = channel(load("missing_units.csv"), "Selected Gear")
    assert gear.measurement_type is MeasurementType.UNKNOWN
    assert numbers(gear) == [1, 1, 2, 2, 3, 3]
