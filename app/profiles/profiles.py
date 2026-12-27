"""The profiles of the program.

The names come from the label files of VCDS, from the VCDS notes of ECUxPlot and from genuine logs;
see docs/profiles.md. Where no name was found, the role has none and the user chooses the channel.
A name is never added by guessing.
"""

from __future__ import annotations

from app.analysis.calculations import Operation
from app.profiles.matching import Profile, Role, Tool

_RPM = frozenset({"/min", "rpm", "1/min"})
_SPEED = frozenset({"km/h", "mph"})
_TEMPERATURE = frozenset({"°c", "°f"})
_PRESSURE = frozenset({"mbar", "hpa", "bar", "kpa", "psi"})
_VOLT = frozenset({"v"})
_AMPERE = frozenset({"a", "ma"})
_PERCENT = frozenset({"%"})
_ANGLE = frozenset({"°", "deg"})
_MASS = frozenset({"g"})
# Lambda has no unit, or is written as such.
_LAMBDA = frozenset({"lambda", "λ"})

ENGINE_SPEED = Role(
    "Engine speed", _RPM,
    ("engine speed( actual| rpm)?", "engine rpm", "rpm", "crankshaft speed rpm", "motordrehzahl"),
)
VEHICLE_SPEED = Role(
    "Vehicle speed", _SPEED,
    ("vehicle speed( actual| current)?", "(actual|current) (vehicle|driving) speed",
     "(driving|road) speed"),
)
COOLANT = Role("Coolant temperature", _TEMPERATURE, ("(engine )?coolant temperature",))
OIL = Role("Oil temperature", _TEMPERATURE, ("oil temperature",))
INTAKE_AIR = Role("Intake air temperature", _TEMPERATURE, ("intake( air)? temperature",))
OUTSIDE = Role(
    "Outside temperature", _TEMPERATURE,
    ("(ambient|outside)( air)? temperature", "außentemperature?"),
)

BOOST = Role("Boost, actual", _PRESSURE, ("(boost pressure|ladedruck) actual", "actual intake pressure"))
BOOST_WANTED = Role(
    "Boost, specified", _PRESSURE,
    ("(boost pressure|ladedruck) specified", "specified intake pressure"),
)
RAIL = Role("Fuel pressure, actual", _PRESSURE, ("(fuel )?rail pressure actual",))
RAIL_WANTED = Role("Fuel pressure, specified", _PRESSURE, ("(fuel )?rail pressure specified",))
LAMBDA = Role("Lambda, actual", _LAMBDA, ("lambda (control bank 1|sensor( b1 s1)?) actual",))
LAMBDA_WANTED = Role("Lambda, specified", _LAMBDA, ("lambda (control bank 1|sensor( b1 s1)?) specified",))

GEAR = Role("Gear", None, ("(selected|engaged|current) gear( actual)?",))
INPUT_SPEED = Role("Input speed", _RPM, ("(actual )?trans(mission)? input (rpm|speed)",))
OUTPUT_SPEED = Role("Output speed", _RPM, ("(actual )?trans(mission)? output (rpm|speed)",))
FLUID = Role(
    "Transmission fluid temperature", _TEMPERATURE,
    ("transmission fluid temperature( atf)?", "atf temperature"),
)


def _wheel(place: str) -> Role:
    return Role(f"{place} wheel speed", _SPEED, (f"(wheel speed|speed sensor) {place.lower()}",))


FRONT_LEFT, FRONT_RIGHT = _wheel("Front left"), _wheel("Front right")
REAR_LEFT, REAR_RIGHT = _wheel("Rear left"), _wheel("Rear right")
_WHEELS = (FRONT_LEFT, FRONT_RIGHT, REAR_LEFT, REAR_RIGHT)
STEERING = Role("Steering angle", _ANGLE, ("steering angle( sensor)?",))
YAW = Role("Yaw rate", frozenset({"°/s", "deg/s"}), ("(rotation rate )?yaw rate",))
LATERAL = Role(
    "Lateral acceleration", frozenset({"m/s²", "m/s2", "g"}), ("lateral acceleration( sensor)?",)
)
BRAKE = Role("Brake pressure", _PRESSURE, ("brake pressure( sensor)?( 1)?",))

BATTERY = Role(
    "Battery voltage", _VOLT,
    ("(battery |supply )?voltage terminal 30", "battery voltage( actual)?",
     "term 30 battery voltage"),
)
CHARGE_LOAD = Role("Generator load", _PERCENT, ("generator load( signal)?",))
BATTERY_CURRENT = Role("Battery current", _AMPERE, ("current (value from|term 30) battery",))

CABIN = Role("Cabin temperature", _TEMPERATURE, ("interior temperature( sensor)?",))
EVAPORATOR = Role(
    "Evaporator temperature", _TEMPERATURE,
    ("evaporator( outflow)? temperature", "temperature at evaporator",
     "outlet temperature evaporator"),
)
COMPRESSOR = Role("Compressor state", None, ("a c compressor( status)?", "compressor status"))
FLAP = Role("Flap position, actual", _PERCENT)
FLAP_WANTED = Role("Flap position, specified", _PERCENT)

FILTER_PRESSURE = Role("Filter differential pressure", _PRESSURE)
SOOT = Role("Soot mass", _MASS, ("soot quantity",))
SOOT_OTHER = Role("Another soot mass", _MASS)
EXHAUST_1 = Role(
    "Exhaust temperature 1", _TEMPERATURE,
    ("exhaust( gas)? temperature( bank 1)?", "exhaust gas temperature before cat"),
)
EXHAUST_2 = Role("Exhaust temperature 2", _TEMPERATURE, ("exhaust( gas)? temperature bank 2",))
REGENERATION = Role("Regeneration state", None)

FUEL_LEVEL = Role("Fuel level", frozenset({"l"}), ("fuel level( l)?", "tank content"))
FUEL_SENDER = Role(
    "Fuel sender resistance", frozenset({"ohms", "ohm", "ω"}), ("fuel sender( 1)? resistance",)
)
OIL_SWITCH = Role("Oil pressure switch", None, ("oil pressure switch( 2)?",))

_DIFFERENCE = Operation.DIFFERENCE

PROFILES = (
    Profile("Engine", (
        Tool(
            "Boost: actual and specified",
            "Draws both pressures and the difference actual - specified. They also differ for a "
            "moment in a healthy engine when the load changes quickly.",
            (BOOST, BOOST_WANTED), (ENGINE_SPEED,),
            calculations=((_DIFFERENCE, BOOST, BOOST_WANTED),),
        ),
        Tool(
            "Fuel pressure: actual and specified",
            "Draws both pressures and the difference actual - specified.",
            (RAIL, RAIL_WANTED), (ENGINE_SPEED,),
            calculations=((_DIFFERENCE, RAIL, RAIL_WANTED),),
        ),
        Tool(
            "Lambda: actual and specified",
            "Draws both values and the difference actual - specified. Suggests bank 1; choose the "
            "channels yourself for another bank.",
            (LAMBDA, LAMBDA_WANTED), (ENGINE_SPEED,),
            calculations=((_DIFFERENCE, LAMBDA, LAMBDA_WANTED),),
        ),
        Tool(
            "Temperatures",
            "Draws the temperatures of the engine together.",
            optional=(COOLANT, OIL, INTAKE_AIR, OUTSIDE), at_least=1,
        ),
    )),
    Profile("Transmission", (
        Tool(
            "Gear over time",
            "Draws the gear with the speeds. The States tab shows the time in each gear and the "
            "number of changes.",
            (GEAR,), (VEHICLE_SPEED, ENGINE_SPEED),
        ),
        Tool(
            "Input and output speed",
            "Draws both speeds and the ratio input / output, which is steady while a gear is held. "
            "The ratio is missing while the car stands still.",
            (INPUT_SPEED, OUTPUT_SPEED), (GEAR,),
            calculations=((Operation.RATIO, INPUT_SPEED, OUTPUT_SPEED),),
        ),
        Tool(
            "Clutch or converter slip",
            "Draws engine speed - input speed. That is slip only if the input speed is measured "
            "after the clutch or torque converter. Slip is normal when starting and shifting.",
            (ENGINE_SPEED, INPUT_SPEED), (GEAR,),
            calculations=((_DIFFERENCE, ENGINE_SPEED, INPUT_SPEED),),
        ),
        Tool(
            "Fluid temperature",
            "Draws the temperature of the transmission fluid.",
            (FLUID,), (VEHICLE_SPEED,),
        ),
    )),
    Profile("ABS / ESP", (
        Tool(
            "Wheel speeds",
            "Draws the wheel speeds in one graph.",
            optional=(*_WHEELS, VEHICLE_SPEED), at_least=2,
        ),
        Tool(
            "Left and right wheels",
            "Draws left - right for each axle. The wheels also turn at different speeds in a bend.",
            optional=_WHEELS, at_least=2,
            calculations=(
                (_DIFFERENCE, FRONT_LEFT, FRONT_RIGHT), (_DIFFERENCE, REAR_LEFT, REAR_RIGHT),
            ),
        ),
        Tool(
            "Front and rear wheels",
            "Draws front - rear for each side.",
            optional=_WHEELS, at_least=2,
            calculations=(
                (_DIFFERENCE, FRONT_LEFT, REAR_LEFT), (_DIFFERENCE, FRONT_RIGHT, REAR_RIGHT),
            ),
        ),
        Tool(
            "Steering angle and yaw rate",
            "Draws how the car turns next to how it is steered.",
            (STEERING,), (YAW, LATERAL, VEHICLE_SPEED), at_least=1,
        ),
        Tool("Brake pressure", "Draws the brake pressure.", (BRAKE,), (VEHICLE_SPEED,)),
    )),
    Profile("Electrical", (
        Tool(
            "Battery voltage",
            "Draws the voltage. Select a range, such as the start of the engine, to see how low it "
            "falls there.",
            (BATTERY,), (ENGINE_SPEED,),
        ),
        Tool(
            "Charging",
            "Draws the voltage with the load of the generator and the battery current.",
            (BATTERY,), (CHARGE_LOAD, BATTERY_CURRENT, ENGINE_SPEED), at_least=1,
        ),
    )),
    Profile("Climate control", (
        Tool(
            "Temperatures",
            "Draws the temperatures. Select a range to see how much they change in it.",
            optional=(CABIN, EVAPORATOR, OUTSIDE), at_least=1,
        ),
        Tool(
            "Compressor",
            "Draws the state of the compressor with the evaporator temperature.",
            (COMPRESSOR,), (EVAPORATOR, ENGINE_SPEED),
        ),
        Tool(
            "Flap position: actual and specified",
            "Draws both positions and the difference actual - specified.",
            (FLAP, FLAP_WANTED),
            calculations=((_DIFFERENCE, FLAP, FLAP_WANTED),),
        ),
    )),
    Profile("Exhaust / emissions", (
        Tool(
            "Particulate filter pressure",
            "Draws the pressure difference over the filter. It rises with the exhaust flow, so "
            "compare it at similar engine speeds.",
            (FILTER_PRESSURE,), (ENGINE_SPEED,),
        ),
        Tool("Soot mass", "Draws one or two soot masses.", (SOOT,), (SOOT_OTHER,)),
        Tool(
            "Exhaust temperatures",
            "Draws one or two exhaust temperatures.",
            optional=(EXHAUST_1, EXHAUST_2), at_least=1,
        ),
        Tool(
            "Regeneration",
            "Draws the state of the regeneration with the exhaust temperature. The States tab "
            "shows how long it lasted.",
            (REGENERATION,), (EXHAUST_1, SOOT),
        ),
    )),
    Profile("Instrument cluster", (
        Tool(
            "Oil and coolant temperature",
            "Draws both temperatures and the difference oil - coolant.",
            (OIL, COOLANT), (OUTSIDE,),
            calculations=((_DIFFERENCE, OIL, COOLANT),),
        ),
        Tool(
            "Vehicle and engine speed",
            "Draws the vehicle speed and the engine speed.",
            (VEHICLE_SPEED, ENGINE_SPEED),
        ),
        Tool(
            "Fuel level and sender",
            "Draws the fuel level with the resistance that it is calculated from.",
            (FUEL_LEVEL, FUEL_SENDER), (VEHICLE_SPEED,),
        ),
        Tool(
            "Oil pressure switch",
            "Draws the state of the switch with the engine speed. The States tab shows how long "
            "each state lasted.",
            (OIL_SWITCH, ENGINE_SPEED),
        ),
    )),
)
