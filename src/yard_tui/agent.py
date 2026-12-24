"""Handing the selected context to a coding agent (Claude Code by default).

yard-tui does not embed the agent. Inside tmux it opens the agent in a pane beside
yard-tui; otherwise it hands the agent the whole terminal and comes back when the
agent exits.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .template import fill_argv


def agent_argv(agent: tuple[str, ...], prompt: str) -> list[str]:
    return [*agent, prompt] if prompt else list(agent)


def tmux_argv(argv: list[str], cwd: Path) -> list[str]:
    # tmux reads an argument that ends in ";" as its command separator; "\;" keeps it literal.
    safe = [part[:-1] + "\\;" if part.endswith(";") else part for part in argv]
    folder = str(cwd).replace("#", "##")  # tmux expands its formats in the folder, "#(…)" among them
    return ["tmux", "split-window", "-h", "-c", folder, "--", *safe]


def available(command: str, cwd: Path) -> bool:
    """Whether the agent command can start: on the PATH, or a path (relative to cwd) to an executable."""
    if "/" in command:
        path = Path(command) if Path(command).is_absolute() else cwd / command
        return path.is_file() and os.access(path, os.X_OK)
    return shutil.which(command) is not None


def use_tmux(prefer: bool) -> bool:
    return prefer and bool(os.environ.get("TMUX")) and shutil.which("tmux") is not None


def open_in_tmux(argv: list[str], cwd: Path) -> None:
    subprocess.run(tmux_argv(argv, cwd), check=True)


def run_in_terminal(argv: list[str], cwd: Path) -> int:
    """Run the agent in the foreground; the caller has suspended its own UI."""
    try:
        return subprocess.run(argv, cwd=cwd).returncode
    except FileNotFoundError:
        print(f"yard-tui: {argv[0]}: command not found (set [yard-tui].agent in the manifest)")
        input("Press Enter to return to yard-tui.")
        return 127


EDITORS = ("vim", "vi", "nano")  # tried in this order when nothing names one
WINDOWED = ("code", "code-insiders", "cursor", "windsurf", "codium", "zed", "subl")  # open a window of their own


def has_window(command: str) -> bool:
    return Path(command).name in WINDOWED


def editor_argv(editor: tuple[str, ...], file: str, line: int) -> list[str] | None:
    """The editor on a file at a line: the manifest's command, $VISUAL, $EDITOR, or one that is installed."""
    if file.startswith(("-", "+")):
        file = f"./{file}"  # a file of that name, never an option of the editor
    if editor:
        return fill_argv(editor, {"file": file, "line": line})
    named = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    base = shlex.split(named) if named else [next((e for e in EDITORS if shutil.which(e)), "")]
    if not base[0]:
        return None
    name = Path(base[0]).name
    if name in ("zed", "subl"):
        return [*base, f"{file}:{line}"]
    if name in WINDOWED:
        return [*base, "-g", f"{file}:{line}"]
    return [*base, f"+{line}", file]


def copy_in_tmux(text: str) -> bool:
    """Into tmux's buffer and, with -w, on to the terminal's clipboard."""
    try:
        return subprocess.run(["tmux", "load-buffer", "-w", "-"], input=text.encode(), capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
