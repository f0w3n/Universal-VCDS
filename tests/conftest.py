from pathlib import Path

import pytest

from app.core.import_service import import_file

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_path(name: str) -> Path:
    matches = [p for p in FIXTURES.rglob("*") if p.name == name]
    assert len(matches) == 1, f"fixture {name} not found"
    return matches[0]


@pytest.fixture(autouse=True)
def own_settings(tmp_path_factory, monkeypatch):
    """The tests must not touch the user's list of recent files."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("settings")))


@pytest.fixture
def load():
    return lambda name, **options: import_file(fixture_path(name), **options)


def codes(document) -> set[str]:
    return {d.code for d in document.all_diagnostics}


def channel(document, label):
    found = [c for c in document.channels if c.display_label == label]
    assert len(found) == 1, f"{label}: {len(found)} matches"
    return found[0]


def numbers(item) -> list:
    return [v.number for v in item.values]
