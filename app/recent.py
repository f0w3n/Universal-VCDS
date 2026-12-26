"""The files that were opened last. The list is kept only on this computer."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path

from app.workfile import replace_file

# The logs that were opened together, or one saved work.
Entry = tuple[Path, ...]

_LIMIT = 8


def _place() -> Path | None:
    folder = os.environ.get("LOCALAPPDATA")
    return Path(folder) / "Universal VCDS" / "recent.json" if folder else None


def recent() -> list[Entry]:
    """The latest first. Files are not looked for, because a network place could be slow."""
    try:
        listed = json.loads(_place().read_text(encoding="utf-8"))["files"]
        entries = [tuple(Path(name) for name in names) for names in listed]
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        # No list yet, or an unreadable one. It is only a help, so start again.
        return []
    return [e for e in entries if e][:_LIMIT]


def remember(paths: Iterable[Path]) -> None:
    """Put the files first in the list."""
    entry = tuple(p.absolute() for p in paths)
    entries = [entry, *(e for e in recent() if _key(e) != _key(entry))][:_LIMIT]
    text = json.dumps(
        {"files": [[str(p) for p in e] for e in entries]}, ensure_ascii=False, indent=1
    )
    if place := _place():
        try:
            place.parent.mkdir(parents=True, exist_ok=True)
            replace_file(place, text)
        except OSError:
            pass  # The files are open. That the list is not updated is not worth a message.


def forget_all() -> None:
    if place := _place():
        place.unlink(missing_ok=True)


def _key(entry: Entry) -> list[str]:
    return [os.path.normcase(p) for p in entry]
