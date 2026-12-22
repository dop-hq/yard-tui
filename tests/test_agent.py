from pathlib import Path

from yard_tui import agent


def test_the_prompt_is_the_last_argument():
    assert agent.agent_argv(("claude", "--model", "opus"), "fix T-1") == ["claude", "--model", "opus", "fix T-1"]
    assert agent.agent_argv(("claude",), "") == ["claude"]


def test_tmux_opens_a_pane_beside_yard_tui_in_the_manifest_cwd():
    argv = agent.tmux_argv(["claude", "fix T-1"], Path("/work"))
    assert argv == ["tmux", "split-window", "-h", "-c", "/work", "--", "claude", "fix T-1"]


def test_tmux_is_used_only_inside_tmux(monkeypatch):
    monkeypatch.delenv("TMUX", raising=False)
    assert agent.use_tmux(True) is False
    monkeypatch.setenv("TMUX", "/tmp/tmux-1/default,1,0")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/tmux")
    assert agent.use_tmux(True) is True
    assert agent.use_tmux(False) is False


def test_a_trailing_semicolon_survives_tmux():
    argv = agent.tmux_argv(["claude", "ends with semicolon;", "mid; x"], Path("/work"))
    assert argv[-2:] == [r"ends with semicolon\;", "mid; x"]


def test_available_checks_the_path_and_relative_executables(tmp_path):
    assert agent.available("sh", tmp_path)
    assert not agent.available("no-such-agent-yard-tui", tmp_path)
    script = tmp_path / "bin" / "agent"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\n")
    assert not agent.available("./bin/agent", tmp_path)
    script.chmod(0o755)
    assert agent.available("./bin/agent", tmp_path)
