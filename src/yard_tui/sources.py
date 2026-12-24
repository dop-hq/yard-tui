"""Loading a view's rows."""

from __future__ import annotations

import asyncio
import glob as globlib
import json
import os
import signal
from collections import deque
from collections.abc import AsyncIterator
from pathlib import Path

from .manifest import Source
from .template import lookup


STREAM_LINE = 16 << 20  # the longest line a stream may print


class SourceError(RuntimeError):
    """The rows could not be read; the message says what to look at."""


async def run_json(command: tuple[str, ...] | list[str], cwd: Path, timeout: float = 30.0) -> object:
    """Run a command and parse its stdout as JSON."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as error:
        if not Path(cwd).is_dir():
            raise SourceError(f"the working directory {cwd} is gone") from error
        raise SourceError(f"{command[0]}: command not found") from error
    except PermissionError as error:
        raise SourceError(f"{command[0]}: not executable") from error
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError as error:
        kill(proc)
        await proc.wait()
        raise SourceError(f"{command[0]}: no answer within {timeout:.0f} s") from error
    if proc.returncode != 0:
        tail = err.decode(errors="replace").strip().splitlines()[-3:]
        raise SourceError(f"{command[0]} exited {proc.returncode}: {' / '.join(tail) or 'no stderr'}")
    try:
        return json.loads(out)
    except json.JSONDecodeError as error:
        raise SourceError(f"{command[0]}: stdout is not JSON ({error.msg} at {error.pos})") from error


async def stream_json(command: tuple[str, ...], cwd: Path) -> AsyncIterator[object]:
    """Each JSON line a running command prints; ends in a SourceError, since a stream is meant to stay."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=STREAM_LINE,
            start_new_session=True,  # its helpers end with it
        )
    except OSError as error:
        raise SourceError(f"{command[0]}: {error.strerror or error}") from error
    assert proc.stdout is not None and proc.stderr is not None
    said: deque[str] = deque(maxlen=3)

    async def listen() -> None:
        async for line in proc.stderr:
            said.append(line.decode(errors="replace").strip())

    listener = asyncio.create_task(listen())
    try:
        while line := await proc.stdout.readline():
            try:
                yield json.loads(line)
            except json.JSONDecodeError as error:
                raise SourceError(f"{command[0]}: a line is not JSON ({error.msg} at {error.pos})") from error
        code = await proc.wait()
        await listener
        raise SourceError(f"{command[0]} ended ({code}): {' / '.join(said) or 'no stderr'}")
    except ValueError as error:
        raise SourceError(f"{command[0]}: a line is longer than {STREAM_LINE >> 20} MiB") from error
    finally:
        listener.cancel()
        stop_group(proc)
        proc._transport.close()  # nobody reads its pipes any more; left open, they complain once the loop is gone


def kill(proc: asyncio.subprocess.Process) -> None:
    """Ends a command that ran out of time; one that ended by itself in the same moment is no error."""
    try:
        proc.kill()
    except ProcessLookupError:
        pass


def stop_group(proc: asyncio.subprocess.Process) -> None:
    """Asks a process started in its own session, and its children, to end."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass


def pick_rows(data: object, path: str) -> list[dict]:
    """The list of rows at `path` (dotted; empty means the document itself)."""
    path = path.removeprefix("$").removeprefix(".")
    value = lookup(data, path) if path and isinstance(data, dict) else data
    if value is None:
        raise SourceError(f"the output has no '{path}'")
    if not isinstance(value, list):
        raise SourceError(f"'{path or 'the output'}' is not a list")
    return [row if isinstance(row, dict) else {"value": row} for row in value]


def read_glob(pattern: str, cwd: Path, alive: str = "") -> list[dict]:
    """One row per JSON file matching `pattern`; with `alive`, only rows whose pid in that field runs."""
    full = os.path.expanduser(pattern)
    if not os.path.isabs(full):
        full = str(cwd / full)
    rows: list[dict] = []
    for name in sorted(globlib.glob(full)):
        try:
            data = json.loads(Path(name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # a file being written or removed right now
        if not isinstance(data, dict):
            continue
        if alive and not pid_alive(data.get(alive)):
            continue
        rows.append({"_file": name, **data})
    return rows


def pid_alive(pid: object) -> bool:
    if isinstance(pid, str) and pid.isdigit():
        pid = int(pid)
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def load_document(source: Source, cwd: Path) -> tuple[object, list[dict]]:
    """What a view's source says now, whole and as rows; a glob has no document of its own."""
    if source.kind == "command":
        data = await run_json(source.command, cwd)
        return data, pick_rows(data, source.rows)
    return None, await asyncio.to_thread(read_glob, source.glob, cwd, source.alive)


async def load_rows(source: Source, cwd: Path) -> list[dict]:
    return (await load_document(source, cwd))[1]
