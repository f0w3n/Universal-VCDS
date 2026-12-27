"""Analysis profiles: finding their channels and calculating from them.

The instrument cluster and the boost of a diesel engine have genuine logs. The other logs are built here with names from the label
files of VCDS, so they test the matching but not what a real controller sends.
"""

import re
from pathlib import Path

import pytest

from app.core.import_service import import_file
from app.profiles.matching import ABSENT, CHOOSE, READY, availability, fit_roles, plain_name, prepare
from app.profiles.profiles import PROFILES
from app.profiles import profiles as names
from conftest import numbers


def tool(profile, name):
    return next(t for p in PROFILES if p.name == profile for t in p.tools if t.name == name)


def write_log(folder, columns):
    """A log in the layout of single measurements. Columns: name, unit, values."""
    rows = [
        ["Monday,01,January,2024,12:00:00:00000-VCID:00000000000000000000,"
         "VCDS Version: Release 24.7.0 (x64),Data version: 20240101 DS000.0"],
        ["000 000 000 A,ADVMB,TEST CONTROLLER 0001,"],
        [","] + [f",G{i:03},F0" for i in range(1, len(columns) + 1)],
        [""],
        ["Marker"] + [f",TIME,Loc. IDE{i:05}" for i in range(1, len(columns) + 1)],
        [""] + [f",STAMP,{name}" for name, _, _ in columns],
        [""] + [f",, {unit}" for _, unit, _ in columns],
    ]
    rows[2][0] = ""
    for n in range(len(columns[0][2])):
        rows.append([""] + [f",{n * 0.5 + i * 0.05:.2f},{c[2][n]}" for i, c in enumerate(columns)])
    path = folder / "built.csv"
    path.write_text("\n".join("".join(r) for r in rows) + "\n", encoding="cp1252")
    document = import_file(path)
    assert [c.display_label for c in document.channels] == [c[0] for c in columns]
    return document


def suggestions(chosen_tool, segment):
    fits = fit_roles(chosen_tool, segment)
    return {r: f.suggested for r, f in fits.items() if f.suggested}


def run(chosen_tool, document):
    segment = document.segments[0]
    chosen = suggestions(chosen_tool, segment)
    assert chosen_tool.missing(chosen) is None
    return prepare(chosen_tool, chosen, segment, lambda: "new")


@pytest.mark.parametrize(
    "role, label",
    [
        (names.ENGINE_SPEED, "Engine Speed (G28)"),
        (names.ENGINE_SPEED, "Motordrehzahl"),
        (names.ENGINE_SPEED, "Engine speed 790-870"),
        (names.COOLANT, "Coolant Temp. (G62)"),
        (names.COOLANT, "Coolant temp 80-110°C"),
        (names.COOLANT, "Coolant temp - 80-110°C"),
        (names.COOLANT, "Coolant temp °C"),
        (names.INTAKE_AIR, "Intake Air Temperature (G42)"),
        (names.OUTSIDE, "Außentemperatur"),
        (names.BOOST, "Ladedruck: Istwert"),
        (names.BOOST_WANTED, "Boost Pressure (specified)"),
        (names.BOOST, "Actual intake press. 1900-2150"),
        (names.BOOST_WANTED, "Spec. intake press. 1900-2150"),
        (names.RAIL_WANTED, "Fuel Rail Pressure (spec.)"),
        (names.LAMBDA, "Lambda Control Bank 1 (actual)"),
        (names.LAMBDA, "Lambda Sensor B1-S1 (actual)"),
        (names.INPUT_SPEED, "Transmission Input Speed (G182)"),
        (names.OUTPUT_SPEED, "Transmission Outp. Speed (G195)"),
        (names.FLUID, "Transmission Fluid Temp. (ATF/G93)"),
        (names.REAR_LEFT, "Speed Sensor Rear Left (G46)"),
        (names.YAW, "Rotation Rate (G202) Yaw Rate"),
        (names.LATERAL, "Lateral Acc. Sensor (G200)"),
        (names.BATTERY, "Supply Voltage (Terminal 30)"),
        (names.EVAPORATOR, "Outlet Temperature Evaporator (G263)"),
        (names.COMPRESSOR, "A/C Compressor"),
        (names.EXHAUST_2, "Exhaust Gas Temp. Bank 2"),
    ],
)
def test_names_from_vcds_are_recognised(role, label):
    assert any(re.fullmatch(p, plain_name(label)) for p in role.names)


@pytest.mark.parametrize(
    "role, label",
    [
        (names.ENGINE_SPEED, "Engine Speed (specified)"),
        (names.ENGINE_SPEED, "Engine Speed Threshold"),
        (names.VEHICLE_SPEED, "Vehicle Speed (specified)"),
        (names.BOOST, "Boost Pressure (specified)"),
        (names.BOOST, "Boost Pressure"),
        (names.BOOST, "Intake air press. 1900-2150"),
        (names.BOOST, "Spec. intake press. 1900-2150"),
        (names.ENGINE_SPEED, "Engine Speed 1-2"),
        (names.LAMBDA, "Lambda Sensor B2-S1 (actual)"),
        (names.LAMBDA, "Lambda Control Bank 2 (actual)"),
        (names.COOLANT, "Coolant Temp. Correction Factor"),
        (names.BATTERY, "Voltage (Terminal 15)"),
        (names.FRONT_LEFT, "Wheel Speed Front Right"),
        (names.GEAR, "Reverse Gear"),
    ],
)
def test_similar_names_are_not_taken_for_the_same(role, label):
    assert not any(re.fullmatch(p, plain_name(label)) for p in role.names)


def test_cluster_log_offers_what_it_has(load):
    segment = load("cluster_driving.CSV").segments[0]
    state = {
        (p.name, t.name): availability(t, fit_roles(t, segment)) for p in PROFILES for t in p.tools
    }
    assert {t for (p, t), s in state.items() if p == "Instrument cluster" and s == READY} == {
        "Oil and coolant temperature", "Vehicle and engine speed", "Fuel level and sender",
        "Oil pressure switch",
    }
    assert state["Engine", "Boost: actual and specified"] == ABSENT
    assert state["Electrical", "Battery voltage"] == ABSENT
    # No state is named as a gear, but the user may know better.
    assert state["Transmission", "Gear over time"] == CHOOSE


def test_the_same_group_is_preferred_when_a_measurement_is_repeated(load):
    segment = load("cluster_driving.CSV").segments[0]
    chosen_tool = tool("Instrument cluster", "Vehicle and engine speed")
    fits = fit_roles(chosen_tool, segment)
    speed, engine = fits[names.VEHICLE_SPEED], fits[names.ENGINE_SPEED]
    assert engine.suggested.stream is speed.suggested.stream
    assert "2 channels fit" in engine.reason


def test_boost_of_a_genuine_engine_log(load):
    document = load("engine_boost.CSV")
    boost = tool("Engine", "Boost: actual and specified")
    assert availability(boost, fit_roles(boost, document.segments[0])) == READY
    prepared = run(boost, document)
    assert {p.stream.group_id for p in prepared.recorded} == {"011"}
    assert numbers(prepared.calculated[0].channel)[0] == pytest.approx(1336.2 - 1275.0)


def test_difference_uses_the_recorded_values(load):
    document = load("cluster_driving.CSV")
    before = [[v.raw for v in c.values] for c in document.channels]
    prepared = run(tool("Instrument cluster", "Oil and coolant temperature"), document)
    oil, coolant = (p.channel for p in prepared.recorded[:2])
    result = prepared.calculated[0].channel
    assert oil.display_label == "Oil Temperature" and result.original_unit == "°C"
    for a, b, c in zip(numbers(oil), numbers(coolant), numbers(result)):
        assert c == pytest.approx(a - b)
    assert [[v.raw for v in c.values] for c in document.channels] == before


def test_german_boost_log(load):
    prepared = run(tool("Engine", "Boost: actual and specified"), load("location_ids_german.csv"))
    assert [p.channel.display_label for p in prepared.recorded] == [
        "Ladedruck: Istwert", "Ladedruck: Sollwert", "Motordrehzahl"
    ]
    derivation = prepared.calculated[0].channel.derivation
    assert derivation.inputs == ("Ladedruck: Istwert", "Ladedruck: Sollwert")
    assert "nearest sample" in derivation.method


def test_wheel_speeds(tmp_path):
    document = write_log(tmp_path, [
        ("Wheel Speed Front Left (G47)", "km/h", [10, 20, 30]),
        ("Wheel Speed Front Right (G45)", "km/h", [10, 18, 30]),
        ("Wheel Speed Rear Left (G46)", "km/h", [10, 20, 29]),
        ("Wheel Speed Rear Right (G44)", "km/h", [10, 20, 25]),
    ])
    sides = run(tool("ABS / ESP", "Left and right wheels"), document)
    assert [numbers(p.channel) for p in sides.calculated] == [[0, 2, 0], [0, 0, 4]]
    axles = run(tool("ABS / ESP", "Front and rear wheels"), document)
    assert [numbers(p.channel) for p in axles.calculated] == [[0, 0, 1], [0, -2, 5]]


def test_transmission(tmp_path):
    document = write_log(tmp_path, [
        ("Engine Speed (actual)", "/min", [800, 2000, 2100]),
        ("Transmission Input Speed (G182)", "/min", [0, 1900, 2100]),
        ("Transmission Output Speed (G195)", "/min", [0, 950, 2100]),
        ("Selected Gear", "", [1, 2, 3]),
    ])
    ratio = run(tool("Transmission", "Input and output speed"), document).calculated[0].channel
    # Standing still there is no ratio, instead of a division by zero.
    assert numbers(ratio) == [None, 2, 1]
    slip = run(tool("Transmission", "Clutch or converter slip"), document)
    assert numbers(slip.calculated[0].channel) == [800, 100, 0]
    gear = run(tool("Transmission", "Gear over time"), document)
    assert gear.recorded[0].channel.display_label == "Selected Gear" and not gear.calculated


def test_wrong_unit_is_not_offered_and_missing_unit_is_not_trusted(tmp_path):
    chosen_tool = tool("Electrical", "Battery voltage")
    segment = write_log(tmp_path, [("Battery Voltage", "%", [1, 2])]).segments[0]
    fit = fit_roles(chosen_tool, segment)[names.BATTERY]
    assert fit.options == [] and fit.suggested is None and fit.reason == "Not in this log"
    segment = write_log(tmp_path, [("Battery Voltage", "", [12, 13])]).segments[0]
    fit = fit_roles(chosen_tool, segment)[names.BATTERY]
    assert len(fit.options) == 1 and fit.suggested is None and "no unit" in fit.reason


def test_two_equal_channels_are_left_to_the_user(tmp_path):
    segment = write_log(
        tmp_path, [("Battery Voltage", "V", [12, 13]), ("Battery Voltage", "V", [11, 14])]
    ).segments[0]
    fit = fit_roles(tool("Electrical", "Battery voltage"), segment)[names.BATTERY]
    assert fit.suggested is None and "2 channels fit" in fit.reason


def test_what_is_missing_is_told(tmp_path):
    document = write_log(tmp_path, [
        ("Wheel Speed Front Left", "km/h", [10, 20]),
        ("Wheel Speed Rear Right", "km/h", [10, 18]),
    ])
    segment = document.segments[0]
    sides = tool("ABS / ESP", "Left and right wheels")
    found = suggestions(sides, segment)
    assert "Choose both channels of a pair" in sides.missing(found)
    left = found[names.FRONT_LEFT]
    assert sides.missing({names.FRONT_LEFT: left}) == "Choose at least 2 channels."
    twice = {names.FRONT_LEFT: left, names.FRONT_RIGHT: left}
    assert sides.missing(twice) == "The same channel is chosen twice."
    boost = tool("Engine", "Boost: actual and specified")
    assert boost.missing({}) == "Still needed: Boost, actual, Boost, specified."


def test_a_failed_calculation_is_told_and_the_channels_still_shown(tmp_path):
    document = write_log(tmp_path, [
        ("Boost Pressure (actual)", "mbar", [1000, 1200]),
        ("Boost Pressure (specified)", "bar", [1, 1.2]),
    ])
    prepared = run(tool("Engine", "Boost: actual and specified"), document)
    assert len(prepared.recorded) == 2 and prepared.calculated == []
    assert prepared.problems and "Boost, actual" in prepared.problems[0]


def test_every_tool_is_complete():
    for profile in PROFILES:
        assert len({t.name for t in profile.tools}) == len(profile.tools)
        for t in profile.tools:
            assert t.required or t.at_least
            assert len(set(t.roles)) == len(t.roles)
            for _, a, b in t.calculations:
                assert a in t.roles and b in t.roles
            for role in t.roles:
                for pattern in role.names:
                    re.compile(pattern)


def test_nothing_else_depends_on_the_profiles():
    root = Path(__file__).parents[1] / "app"
    users = {
        p.relative_to(root).as_posix()
        for p in root.rglob("*.py")
        if "app.profiles" in p.read_text(encoding="utf-8")
    }
    assert {u for u in users if not u.startswith("profiles/")} == {"ui/profile_dialog.py"}
