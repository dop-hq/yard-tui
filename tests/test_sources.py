import asyncio
import json
import os
import subprocess
import sys

import pytest

from yard_tui.manifest import Source
from yard_tui.sources import SourceError, kill, load_rows, pick_rows, read_glob


def test_pick_rows_follows_the_path_or_takes_the_document():
    assert pick_rows({"data": {"items": [{"a": 1}]}}, "$.data.items") == [{"a": 1}]
    assert pick_rows([{"a": 1}, 2], "") == [{"a": 1}, {"value": 2}]
    with pytest.raises(SourceError, match="no 'tasks'"):
        pick_rows({"other": []}, "tasks")
    with pytest.raises(SourceError, match="not a list"):
        pick_rows({"tasks": {}}, "tasks")


async def test_a_command_source_reads_json(tmp_path):
    script = 'import json; print(json.dumps({"rows": [{"id": 1}, {"id": 2}]}))'
    rows = await load_rows(Source(command=(sys.executable, "-c", script), rows="rows"), tmp_path)
    assert [r["id"] for r in rows] == [1, 2]


async def test_a_failing_command_reports_its_exit_and_stderr(tmp_path):
    script = 'import sys; print("board is locked", file=sys.stderr); sys.exit(3)'
    with pytest.raises(SourceError, match="exited 3: board is locked"):
        await load_rows(Source(command=(sys.executable, "-c", script)), tmp_path)


async def test_output_that_is_not_json_is_named(tmp_path):
    with pytest.raises(SourceError, match="not JSON"):
        await load_rows(Source(command=(sys.executable, "-c", "print('hello')")), tmp_path)


async def test_a_missing_command_is_named(tmp_path):
    with pytest.raises(SourceError, match="command not found"):
        await load_rows(Source(command=("no-such-tool-yard-tui",)), tmp_path)


def test_a_glob_source_reads_one_row_per_file_and_skips_broken_ones(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({"id": "a"}))
    (tmp_path / "b.json").write_text("{half")
    (tmp_path / "c.json").write_text("[1, 2]")
    rows = read_glob("*.json", tmp_path)
    assert [r["id"] for r in rows] == ["a"]
    assert rows[0]["_file"].endswith("a.json")


def test_alive_hides_rows_whose_process_is_gone(tmp_path):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    (tmp_path / "live.json").write_text(json.dumps({"id": "live", "pid": os.getpid()}))
    (tmp_path / "dead.json").write_text(json.dumps({"id": "dead", "pid": dead.pid}))
    (tmp_path / "none.json").write_text(json.dumps({"id": "none"}))
    assert [r["id"] for r in read_glob("*.json", tmp_path, alive="pid")] == ["live"]


async def test_a_command_that_ended_at_the_moment_of_the_kill_is_no_error():
    proc = await asyncio.create_subprocess_exec(sys.executable, "-c", "")
    await proc.wait()
    with pytest.raises(ProcessLookupError):
        proc.kill()
    kill(proc)
