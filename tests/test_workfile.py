"""The work file without a window."""

import dataclasses
import json
import shutil
from pathlib import Path

import pytest

from app.analysis.calculations import Alignment, Calculation, Operation, calculate, recalculate
from app.analysis.events import EventKind, find_events, marker_events
from app.analysis.graph_data import Timeline, build_series
from app.core.import_service import ImportOptions, import_file
from app.core.models import DecimalConvention, Recipe
from app.workfile import (
    ComparisonWork,
    LogWork,
    SavedCalculation,
    SavedLog,
    SavedMatch,
    WorkFileError,
    is_same_log,
    make_work,
    possible_places,
    read_work,
    restore,
    saved_events,
    write_work,
)
from conftest import fixture_path


def series_of(document, label):
    segment = document.segments[0]
    return next(
        build_series(Timeline(segment, None), s, c)
        for s in segment.streams
        for c in s.channels
        if c.display_label == label
    )


def as_series(source, channel):
    return build_series(source.timeline, source.stream, channel)


@pytest.fixture
def log(load):
    return load("cluster_driving.CSV")


@pytest.fixture
def saved(log, tmp_path):
    """A work file with everything in it."""
    speed = series_of(log, "Vehicle Speed")
    rate = calculate(Calculation(Operation.RATE, speed), "calculated-1")
    events = find_events(speed, EventKind.LOW, 1)
    events[0].comment = "höyry – 蒸気\nrivi 2"
    work = LogWork(
        (SavedCalculation("calculated-1", "S1", rate.derivation.recipe),),
        saved_events(events),
        ("calculated-1",),
        (("calculated-1", 2),),
        None,
        (0.1, 1 / 3),
        None,
    )
    comparison = ComparisonWork(
        ("S1", "S1"), (SavedMatch(speed.channel.id, (None,), False),), (0.0, -1.25), True,
        "LINEAR", False,
    )
    options = ImportOptions("cp1252", ",", DecimalConvention.POINT)
    logs = [(log, ImportOptions()), (log, options)]
    target = tmp_path / "my work.uvcds"
    made = make_work(tmp_path, [(logs[0], work), (logs[1], None)], 1, [(logs, True, comparison)])
    write_work(target, made)
    return target, made


def test_everything_comes_back_exactly(saved):
    target, made = saved
    assert read_work(target) == made
    assert made.logs[1].options == ImportOptions("cp1252", ",", DecimalConvention.POINT)
    assert "höyry – 蒸気" in target.read_text(encoding="utf-8")


def test_no_measurements_are_stored(saved, log):
    target, _ = saved
    raws = {v.raw.strip() for v in series_of(log, "Odometer").channel.values}
    text = target.read_text(encoding="utf-8")
    assert not [r for r in raws if len(r) > 4 and r in text]
    assert log.segments[0].context.part_number not in text


@pytest.mark.parametrize("operation", Operation)
@pytest.mark.parametrize("alignment", Alignment)
def test_recipe_gives_the_same_channel(log, operation, alignment):
    a = series_of(log, "Vehicle Speed")
    b = series_of(log, "Engine Speed") if operation is Operation.RATIO else as_series(
        a, calculate(Calculation(Operation.AVERAGE, a, window=5.0), "x")
    )
    channel = calculate(Calculation(operation, a, b, alignment, 2.5), "same")
    stream, again = recalculate(channel.derivation.recipe, log.segments[0], "same")
    assert again == channel and stream is a.stream


def test_channel_can_be_calculated_after_its_input_was_removed(log):
    a = series_of(log, "Vehicle Speed")
    rate = as_series(a, calculate(Calculation(Operation.RATE, a), "removed"))
    average = calculate(Calculation(Operation.AVERAGE, rate, window=2.0), "kept")
    recipe = average.derivation.recipe
    assert recipe.a == Recipe("RATE", a.channel.id)
    found = restore(log, LogWork((SavedCalculation("kept", "S1", recipe),)))
    assert found.calculated[0][2] == average and not found.problems


def test_only_what_matters_is_in_a_recipe(log):
    a, b = series_of(log, "Oil Temperature"), series_of(log, "Coolant Temperature")
    made = [
        calculate(Calculation(Operation.DIFFERENCE, a, b, alignment, window), "x").derivation
        for alignment, window in ((Alignment.NEAREST, 0.0), (Alignment.LINEAR, 10.0))
    ]
    assert made[0] == made[1]  # one clock, so the alignment was not used


def test_events_return_to_their_samples(load):
    document = load("markers.csv")
    events = marker_events(document)
    events[1].comment = "pedal"
    events += find_events(series_of(document, "Engine Speed"), EventKind.PEAK, 500)
    again = import_file(fixture_path("markers.csv"))
    found = restore(again, LogWork(events=saved_events(events)))
    assert not found.problems
    look = lambda items: [
        (e.kind, e.index, e.moment, e.channel_name, e.value, e.details, e.comment) for e in items
    ]
    assert look(found.events) == look(events)
    assert found.events[-1].channel is series_of(again, "Engine Speed").channel


def test_what_does_not_fit_is_reported_and_the_rest_is_kept(log):
    speed = series_of(log, "Vehicle Speed")
    good, other = saved_events(find_events(speed, EventKind.LOW, 1))[:2]
    work = LogWork(
        (
            SavedCalculation("a", "S1", Recipe("RATE", "S1.none")),
            SavedCalculation("b", "S9", Recipe("RATE", speed.channel.id)),
            SavedCalculation("c", "S1", Recipe("CUBE", speed.channel.id)),
            SavedCalculation("d", "S1", Recipe("RATE", speed.channel.id)),
        ),
        (
            good,
            dataclasses.replace(other, line=other.line + 1, comment="lost note"),
            dataclasses.replace(other, index=10**6),
            dataclasses.replace(other, channel="a"),
            dataclasses.replace(other, kind="FAULT"),
        ),
        ("a", "d", "S1.gone"),
    )
    found = restore(log, work)
    assert [c.id for _, _, c in found.calculated] == ["d"]
    assert len(found.events) == 1
    assert len(found.problems) == 3 + 4 + 1
    assert any("lost note" in p for p in found.problems)


@pytest.mark.parametrize("text", ["", "{", "[]", "Time;RPM", '{"program": "x"}', "[" * 100_000])
def test_other_files_are_refused(tmp_path, text):
    path = tmp_path / "other.uvcds"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(WorkFileError, match="is not a work file"):
        read_work(path)


def test_newer_format_is_refused(saved):
    target, _ = saved
    content = json.loads(target.read_text(encoding="utf-8")) | {"version": 2, "saved_by": "9.0"}
    target.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(WorkFileError, match=r"newer version of the program \(9.0\)"):
        read_work(target)


def places_in(data, path=()):
    items = data.items() if isinstance(data, dict) else enumerate(data)
    for key, value in items:
        yield (*path, key)
        if isinstance(value, (dict, list)):
            yield from places_in(value, (*path, key))


def test_damage_anywhere_is_an_explained_error(saved):
    """Whatever single value is replaced or removed, the file is read or clearly refused."""
    target, _ = saved
    original = target.read_text(encoding="utf-8")
    refused = 0
    for place in list(places_in(json.loads(original))):
        for damage in (None, -1, 10**400, "x", [], {}, True, "remove"):
            content = json.loads(original)
            parent = content
            for key in place[:-1]:
                parent = parent[key]
            if damage == "remove":
                del parent[place[-1]]
            else:
                parent[place[-1]] = damage
            target.write_text(json.dumps(content), encoding="utf-8")
            try:
                read_work(target)
            except WorkFileError:
                refused += 1
    assert refused > 300


def test_failed_save_keeps_the_earlier_file(saved, monkeypatch):
    target, made = saved
    before = target.read_bytes()

    def fail(*_):
        raise PermissionError("in use")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(PermissionError):
        write_work(target, made)
    assert target.read_bytes() == before
    assert [p.name for p in target.parent.iterdir()] == [target.name]


def test_a_log_can_never_be_the_target(saved, tmp_path):
    _, made = saved
    log = Path(shutil.copy(fixture_path("markers.csv"), tmp_path))
    before = log.read_bytes()
    with pytest.raises(WorkFileError):
        write_work(log, made)
    assert log.read_bytes() == before


def test_places_where_a_log_is_looked_for(tmp_path):
    log = SavedLog(r"C:\logs\a.CSV", r"..\logs\a.CSV", "0" * 64, None, None, None)
    found = possible_places(log, tmp_path, [Path(r"D:\new")])
    assert found == [
        tmp_path / r"..\logs\a.CSV", Path(r"C:\logs\a.CSV"), tmp_path / "a.CSV", Path(r"D:\new\a.CSV")
    ]


@pytest.mark.parametrize("path", [r"\\stranger\share\a.csv", "//stranger/share/a.csv",
                                  r"\\?\UNC\stranger\share\a.csv"])
def test_unknown_network_places_are_not_contacted(tmp_path, path):
    log = SavedLog(path, path, "0" * 64, None, None, None)
    assert possible_places(log, tmp_path) == [tmp_path / "a.csv"]
    # The user's own work file on the same share may use it.
    if "?" not in path:
        assert Path(path) in possible_places(log, Path(r"\\stranger\share\work"))


def test_changed_log_is_noticed(log, tmp_path):
    copy = Path(shutil.copy(log.path, tmp_path))
    saved = make_work(tmp_path, [((log, ImportOptions()), None)], 0, []).logs[0]
    assert is_same_log(saved, copy)
    copy.write_bytes(copy.read_bytes() + b"\r\n")
    assert not is_same_log(saved, copy) and not is_same_log(saved, tmp_path / "none.csv")
