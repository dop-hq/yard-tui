"""Jobs: the commands an action starts, run in the background and kept for the job list."""

from __future__ import annotations

import asyncio
import os
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .template import show_argv

MAX_LINE = 1 << 20  # one output line is cut at 1 MiB

@dataclass
class Job:
    number: int
    label: str
    argv: list[str]
    cwd: Path
    started: float = field(default_factory=time.time)
    ended: float | None = None
    exit_code: int | None = None
    stopped: bool = False
    output: list[str] = field(default_factory=list)
    _proc: asyncio.subprocess.Process | None = field(default=None, repr=False)

    @property
    def command(self) -> str:
        return show_argv(self.argv)

    @property
    def state(self) -> str:
        if self.ended is None:
            return "stopping" if self.stopped else "running"
        if self.stopped:
            return "stopped"
        return "ok" if self.exit_code == 0 else f"exit {self.exit_code}"

    @property
    def seconds(self) -> float:
        return (self.ended or time.time()) - self.started

    def stop(self) -> bool:
        """Ask a running job and its children to end (SIGTERM). True when there was one to ask."""
        if self._proc is None or self.ended is not None:
            return False
        try:
            os.killpg(self._proc.pid, signal.SIGTERM)  # the job leads its own session
        except ProcessLookupError:
            return False
        self.stopped = True
        return True


class Jobs:
    """Every job of this yard-tui session, newest last."""

    def __init__(self, on_change: Callable[[Job], None] | None = None) -> None:
        self.all: list[Job] = []
        self.on_change = on_change or (lambda job: None)

    @property
    def running(self) -> list[Job]:
        return [j for j in self.all if j.ended is None]

    async def run(self, label: str, argv: list[str], cwd: Path) -> Job:
        job = Job(len(self.all) + 1, label, argv, cwd)
        self.all.append(job)
        job.output.append(f"$ {job.command}")
        self.on_change(job)
        try:
            job._proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,  # a Ctrl-C in yard-tui does not reach the job
            )
        except OSError as error:
            job.output.append(f"yard-tui: could not start: {error}")
            job.exit_code, job.ended = 127, time.time()
            self.on_change(job)
            return job
        assert job._proc.stdout is not None
        # Read chunks, not lines: a line longer than the stream's limit (64 KiB) must not end the job's reader.
        pending = b""
        while chunk := await job._proc.stdout.read(65536):
            pending += chunk
            *lines, pending = pending.split(b"\n")
            if len(pending) > MAX_LINE:
                lines.append(pending[:MAX_LINE] + b" [...]")
                pending = b""
            for line in lines:
                job.output.append(line.decode(errors="replace").rstrip("\r"))
            if lines:
                self.on_change(job)
        if pending:
            job.output.append(pending.decode(errors="replace"))
        job.exit_code = await job._proc.wait()
        job.ended = time.time()
        job.output.append(f"[{job.state} after {job.seconds:.1f} s]")
        self.on_change(job)
        return job
