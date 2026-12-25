"""Analysis profiles through the window."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from app.ui.profile_dialog import ProfileDialog
from test_graph_view import item_named, show
from test_ui import qt, window  # noqa: F401  (fixtures)


def use(window, monkeypatch, profile, tool, accept=True, act=None):
    """Go through the dialog as a user would and return it."""
    seen = []

    def fill(dialog):
        dialog.choose_tool(profile, tool)
        if act:
            act(dialog)
        seen.append((dialog.result.text(), dialog.show_button.isEnabled()))
        return accept and dialog.show_button.isEnabled()

    monkeypatch.setattr(ProfileDialog, "exec", fill)
    window.use_profile()
    return seen[0]


def shown_names(window):
    return [s.name for s in window.graph.series]


def row(dialog, name):
    return next(v for r, v in dialog._rows.items() if r.name == name)


def test_tool_shows_only_its_channels(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Fuel Level"])
    said, _ = use(window, monkeypatch, "Instrument cluster", "Oil and coolant temperature")
    result = "Oil Temperature - Coolant Temperature"
    assert said.startswith(f"Calculates {result}. A minus B.")
    assert set(shown_names(window)) == {
        "Oil Temperature", "Coolant Temperature", "Ambient Temperature", f"{result} (calculated)"
    }
    assert item_named(window, result).parent().text(0) == "Calculated"


def test_same_tool_twice_does_not_repeat_the_calculation(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Fuel Level"])
    count = len(window.explorer.channels())
    for _ in range(2):
        use(window, monkeypatch, "Instrument cluster", "Oil and coolant temperature")
    assert len(window.explorer.channels()) == count + 1
    assert len(shown_names(window)) == 4


def test_cancel_changes_nothing(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Fuel Level"])
    count = len(window.explorer.channels())
    use(window, monkeypatch, "Instrument cluster", "Oil and coolant temperature", accept=False)
    assert shown_names(window) == ["Fuel Level"] and len(window.explorer.channels()) == count


def test_missing_channels_are_told(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Fuel Level"])
    said, possible = use(window, monkeypatch, "Engine", "Boost: actual and specified")
    assert said == "Still needed: Boost, actual, Boost, specified." and not possible


def test_channel_can_be_changed_by_the_user(window, monkeypatch):
    show(window, "cluster_driving.CSV", ["Fuel Level"])

    def act(dialog):
        box, reason = row(dialog, "Outside temperature")
        assert reason.text() == "Found by name and unit."
        box.setCurrentIndex(0)
        assert reason.text() == "Chosen by you."

    use(window, monkeypatch, "Instrument cluster", "Oil and coolant temperature", act=act)
    assert "Ambient Temperature" not in shown_names(window)


def test_segment_of_the_graph_is_used_and_can_be_changed(window, monkeypatch):
    show(window, "appended_different_layout.csv", [])
    segments = window.document.segments
    start = window.graph.timeline.segment
    other = next(s for s in segments if s is not start)

    def act(dialog):
        assert dialog.segment is start
        dialog.segment_box.setCurrentIndex(segments.index(other))
        dialog.choose_tool("Electrical", "Battery voltage")
        # "Voltage" alone may be any voltage, so the user has to choose it.
        assert not dialog.show_button.isEnabled()
        row(dialog, "Battery voltage")[0].setCurrentIndex(1)

    _, possible = use(window, monkeypatch, "Electrical", "Battery voltage", act=act)
    assert possible and window.graph.timeline.segment is other
    assert shown_names(window) == ["RPM", "Voltage (column 8)"]


def test_action_needs_channels(window):
    assert not window.profile_action.isEnabled()
    show(window, "cluster_driving.CSV", ["Fuel Level"])
    assert window.profile_action.isEnabled()
