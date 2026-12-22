"""What the reader set on the screen itself and expects to find again: which side panels are open.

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


def side_open(manifest: Path | None, view: str) -> bool:
    """Whether the view's side panel was left open; closed until the reader opens it."""
    views = _read().get(str(manifest))
    return isinstance(views, dict) and views.get(view) is True


def keep_side(manifest: Path | None, view: str, is_open: bool) -> None:
    data = _read()
    views = data.get(str(manifest))
    data[str(manifest)] = {**(views if isinstance(views, dict) else {}), view: is_open}
    path = prefs_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.tmp")
        part.write_text(json.dumps(data), encoding="utf-8")
        part.replace(path)
    except OSError:
        pass  # the panel still opens and closes, it is only not remembered
