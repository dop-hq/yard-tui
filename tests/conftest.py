from pathlib import Path

import pytest

from yard_tui.manifest import load_manifest

DEMO = Path(__file__).resolve().parent.parent / "examples" / "demo" / "yard-tui.toml"


@pytest.fixture
def demo():
    return load_manifest(DEMO)


@pytest.fixture(autouse=True)
def own_state(tmp_path_factory, monkeypatch):
    """No test reads or writes what the reader's own yard-tui remembers."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("state")))
