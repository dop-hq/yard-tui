"""What the reader set on the screen itself and expects to find again: which side panels are open, where the switch stands.

It says nothing about the pipeline, so losing the file loses no work.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def prefs_file() -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state / "yard-tui" / "prefs.json"


def _read() -> dict:
    try:
        data = json.loads(prefs_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _of(manifest: Path | None) -> dict:
    """What is kept for one manifest: a view's key says whether its side panel is open, `switch` the chosen value."""
    own = _read().get(str(manifest))
    return own if isinstance(own, dict) else {}


def side_open(manifest: Path | None, view: str) -> bool:
    """Whether the view's side panel was left open; closed until the reader opens it."""
    return _of(manifest).get(view) is True


def keep_side(manifest: Path | None, view: str, is_open: bool) -> None:
    _keep(manifest, view, is_open)


def switched_to(manifest: Path | None) -> str:
    """The value the switch was left on; "" for all."""
    value = _of(manifest).get("switch")
    return value if isinstance(value, str) else ""


def keep_switch(manifest: Path | None, value: str) -> None:
    _keep(manifest, "switch", value)


def _keep(manifest: Path | None, name: str, value: bool | str) -> None:
    data = {**_read(), str(manifest): {**_of(manifest), name: value}}
    path = prefs_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.tmp")
        part.write_text(json.dumps(data), encoding="utf-8")
        part.replace(path)
    except OSError:
        pass  # the panel still opens and the switch still turns, it is only not remembered
