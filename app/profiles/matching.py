"""Finds the channels that a profile needs. Independent of any vehicle system.

A channel is suggested only if both its name and its unit fit. Everything else is left for the
user to choose, and a missing channel is reported as missing.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from app.analysis.calculations import Calculation, CalculationError, Operation, calculate
from app.analysis.graph_data import Timeline, build_series
from app.core.models import Channel, MeasurementStream, RecordingSegment, ValueStatus


@dataclass(frozen=True, eq=False)
class Place:
    """A channel and the stream it is in."""

    stream: MeasurementStream
    channel: Channel


@dataclass(frozen=True)
class Role:
    """A measurement that a tool uses. `names` are patterns for a whole `plain_name`."""

    name: str
    # Units in lower case. None: the channel holds states, and any channel may be chosen.
    units: frozenset[str] | None
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    required: tuple[Role, ...] = ()
    optional: tuple[Role, ...] = ()
    # How many of the optional channels are needed at least.
    at_least: int = 0
    calculations: tuple[tuple[Operation, Role, Role], ...] = ()

    @property
    def roles(self) -> tuple[Role, ...]:
        return self.required + self.optional

    def missing(self, chosen: Mapping[Role, Place]) -> str | None:
        """What still has to be chosen, or None if the tool can be used."""
        if absent := [r.name for r in self.required if r not in chosen]:
            return f"Still needed: {', '.join(absent)}."
        if sum(r in chosen for r in self.optional) < self.at_least:
            count = "one channel" if self.at_least == 1 else f"{self.at_least} channels"
            return f"Choose at least {count}{' more' if self.required else ''}."
        if len({p.channel.id for p in chosen.values()}) < len(chosen):
            return "The same channel is chosen twice."
        pairs = [(a, b) for _, a, b in self.calculations]
        if pairs and not any(a in chosen and b in chosen for a, b in pairs):
            names = " or ".join(f"{a.name} and {b.name}" for a, b in pairs)
            return f"Choose both channels of a pair: {names}."
        return None


@dataclass(frozen=True)
class Profile:
    name: str
    tools: tuple[Tool, ...]


@dataclass(frozen=True)
class Fit:
    # Channels that may be chosen, those with a fitting name first.
    options: list[Place]
    suggested: Place | None
    reason: str


READY, CHOOSE, ABSENT = "Ready", "Choose yourself", "Not in this log"

_ABBREVIATIONS = {
    "act": "actual", "spec": "specified", "temp": "temperature", "temperatur": "temperature",
    "pres": "pressure", "press": "pressure", "acc": "acceleration", "outp": "output",
    "transm": "transmission", "istwert": "actual", "sollwert": "specified",
}
# VAG component codes, such as G62 for the coolant temperature sensor. B and S are not among them:
# "B2-S1" means bank 2, sensor 1.
_CODE = re.compile(r"[ac-rt-z]\d{1,3}")
# Older controllers have the normal range in the name: "Coolant temp 80-110°C".
_NORMAL_RANGE = re.compile(r"\s(\d{2,}-\d{2,}\s*(°c)?|°c)$")


def plain_name(label: str) -> str:
    """Lower-case words without punctuation, component codes, abbreviations and normal range."""
    text = _NORMAL_RANGE.sub("", label.lower().strip())
    words = [w for w in re.split(r"[\W_]+", text) if w and not _CODE.fullmatch(w)]
    text = " ".join(_ABBREVIATIONS.get(w, w) for w in words)
    return re.sub(r"\b(specified|actual) value\b", r"\1", text)


def availability(tool: Tool, fits: Mapping[Role, Fit]) -> str:
    """Whether the tool can be used at once, needs choices, or cannot be used."""
    if tool.missing({r: f.suggested for r, f in fits.items() if f.suggested}) is None:
        return READY
    possible = {r for r, f in fits.items() if f.options}
    enough = sum(r in possible for r in tool.optional) >= tool.at_least
    return CHOOSE if enough and possible.issuperset(tool.required) else ABSENT


def fit_roles(tool: Tool, segment: RecordingSegment) -> dict[Role, Fit]:
    """Suggest a channel for each role of a tool, or say why none is suggested."""
    named: dict[Role, list[Place]] = {}
    options: dict[Role, list[Place]] = {}
    for role in tool.roles:
        possible = [
            Place(s, c) for s in segment.streams for c in s.channels if _unit_fits(role, c)
        ]
        by_name = [p for p in possible if _name_fits(role, p.channel)]
        others = [p for p in possible if p not in by_name]
        options[role] = by_name + others
        named[role] = by_name
    sure = {r: p[0] for r, p in named.items() if len(p) == 1 and _unit_known(r, p[0])}
    streams = {p.stream.id for p in sure.values()}
    result = {}
    for role in tool.roles:
        found, suggested = named[role], sure.get(role)
        if suggested:
            reason = "Found by name and unit" if role.units else "Found by name"
        elif len(found) > 1:
            # The same measurement is often in several groups. One clock is better than two.
            near = [p for p in found if p.stream.id in streams and _unit_known(role, p)]
            reason = f"{len(found)} channels fit. Please choose"
            if len(near) == 1:
                suggested = near[0]
                reason = f"{len(found)} channels fit. This one is in the same group as the others"
        elif found:
            reason = "The name fits, but the log has no unit. Choose it if it is right"
        elif not options[role]:
            reason = "Not in this log"
        else:
            reason = "Not recognised. Choose it yourself if the log has it"
        result[role] = Fit(options[role], suggested, reason)
    return result


def _unit_known(role: Role, place: Place) -> bool:
    return not role.units or bool(place.channel.original_unit)


def _unit_fits(role: Role, channel: Channel) -> bool:
    if role.units is None:
        return True
    if channel.count(ValueStatus.NUMERIC) == 0:
        return False
    # A missing unit is not proof against the channel, so it stays on offer.
    unit = (channel.original_unit or "").strip().lower()
    return not unit or unit in role.units


def _name_fits(role: Role, channel: Channel) -> bool:
    return any(re.fullmatch(p, plain_name(channel.display_label)) for p in role.names)


@dataclass
class Prepared:
    """What to show for a tool."""

    recorded: list[Place] = field(default_factory=list)
    calculated: list[Place] = field(default_factory=list)
    # Why a calculation could not be made.
    problems: list[str] = field(default_factory=list)


def prepare(
    tool: Tool,
    chosen: Mapping[Role, Place],
    segment: RecordingSegment,
    new_id: Callable[[], str],
) -> Prepared:
    """Make the tool's calculations from the chosen channels. Recorded channels never change."""
    result = Prepared([chosen[r] for r in tool.roles if r in chosen])
    for operation, a, b in tool.calculations:
        if a not in chosen or b not in chosen:
            continue
        timeline = Timeline(segment, None)
        series = [build_series(timeline, p.stream, p.channel) for p in (chosen[a], chosen[b])]
        try:
            channel = calculate(Calculation(operation, *series), new_id())
            result.calculated.append(Place(chosen[a].stream, channel))
        except CalculationError as error:
            result.problems.append(f"{a.name} and {b.name}: {error}")
    return result
