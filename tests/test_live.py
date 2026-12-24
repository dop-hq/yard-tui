"""Live views: a stream source, the lines above the table, times that count on, row colours, the option picker."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import pytest
from textual.widgets import DataTable, Static

import yard_tui.app as app_module
from yard_tui.app import ChooseScreen, YardTuiApp, ShowScreen, ViewPane, elapsed
from yard_tui.manifest import ManifestError, parse_manifest

# Prints what the test puts into doc.json, whenever it changes, until the test asks it to end.
STREAM = """
import json, os, pathlib, time
pathlib.Path("pids").open("a").write(f"{os.getpid()}\\n")
last = None
while not pathlib.Path("end").exists():
    text = pathlib.Path("doc.json").read_text()
    if text and text != last:
        print(text, flush=True)
        last = text
    time.sleep(0.02)
pathlib.Path("end").unlink()
raise SystemExit("gone")
"""


def say(tmp_path: Path, rows: list[dict], summary=None) -> None:
    (tmp_path / "next.json").write_text(json.dumps({"runs": rows, "summary": summary or []}))
    (tmp_path / "next.json").replace(tmp_path / "doc.json")


def live(tmp_path: Path, **view) -> YardTuiApp:
    (tmp_path / "stream.py").write_text(STREAM)
    v = {
        "key": "1",
        "title": "Runs",
        "source": {"stream": [sys.executable, "stream.py"], "rows": "runs"},
        "columns": ["id", "state"],
        "summary": "summary",
        **view,
    }
    return YardTuiApp(parse_manifest({"yard-tui": {"title": "t"}, "views": [v]}, tmp_path))


async def settle(pilot, until, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


def cells(app: YardTuiApp) -> list[list[str]]:
    table = app.query_one(DataTable)
    return [[str(c) for c in table.get_row_at(i)] for i in range(table.row_count)]


def said(app: YardTuiApp, selector: str) -> str:
    return str(app.query_one(ViewPane).query_one(selector, Static).render())


async def test_a_stream_updates_the_table_and_the_lines_above_and_ends_with_yard_tui(tmp_path):
    say(tmp_path, [{"id": "a", "state": "waits"}], ["profile [x]", "2 runs"])
    app = live(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: cells(app) == [["a", "waits"]])
        assert said(app, ".summary") == "profile [x]\n2 runs"
        say(tmp_path, [{"id": "b", "state": "runs"}, {"id": "a", "state": "green"}], "one line")
        await settle(pilot, lambda: cells(app) == [["b", "runs"], ["a", "green"]])
        assert said(app, ".summary") == "one line"
        # the cursor stays on the row the reader was on
        assert app.query_one(ViewPane).selected["id"] == "a"
        pid = int((tmp_path / "pids").read_text())
        os.kill(pid, 0)
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        await asyncio.sleep(0.02)  # the event loop reaps the ended process
    raise AssertionError("the stream outlived yard-tui")


async def test_a_stream_that_ends_says_so_keeps_its_rows_and_starts_again(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "STREAM_AGAIN", (0.3,))
    say(tmp_path, [{"id": "a", "state": "runs"}])
    app = live(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: cells(app) == [["a", "runs"]])
        (tmp_path / "end").touch()
        await settle(pilot, lambda: "ended (1): gone" in said(app, ".status"))
        assert cells(app) == [["a", "runs"]]
        await settle(pilot, lambda: "1 rows" in said(app, ".status"))
        assert len((tmp_path / "pids").read_text().split()) == 2


async def test_a_time_since_counts_on_between_reports_and_stands_still_at_its_end(tmp_path):
    now = time.time()
    say(tmp_path, [{"id": "a", "start": now - 65}, {"id": "b", "start": now - 100, "end": now - 40}, {"id": "c"}])
    columns = ["id", "start", {"since": "start", "until": "end", "label": "time"}]
    app = live(tmp_path, columns=columns)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: len(cells(app)) == 3)
        first = cells(app)
        assert first[0][2] in ("1:05", "1:06", "1:07")
        assert [first[1][2], first[2][2]] == ["1:00", "–"]
        await settle(pilot, lambda: cells(app)[0][2] > first[0][2])
        assert cells(app)[1][2] == "1:00"


def test_elapsed_reads_as_a_clock():
    assert [elapsed(s) for s in (-1, 5, 1753, 4445)] == ["0:00", "0:05", "29:13", "1:14:05"]


async def test_a_row_takes_the_colour_its_tone_names(tmp_path):
    say(tmp_path, [{"id": "a", "state": "x", "tone": "bad"}, {"id": "b", "state": "x", "tone": "?"}])
    app = live(tmp_path, tone="tone")
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: len(cells(app)) == 2)
        table = app.query_one(DataTable)
        assert [str(table.get_cell_at((i, 0)).style) for i in (0, 1)] == ["bold red", ""]
        say(tmp_path, [{"id": "a", "state": "x", "tone": "dim"}, {"id": "b", "state": "x"}])
        await settle(pilot, lambda: str(table.get_cell_at((0, 0)).style) == "dim")


def picker(tmp_path: Path, run: list[str]) -> dict:
    (tmp_path / "options.json").write_text(
        json.dumps(
            {
                "options": [{"id": "fast", "detail": "all away"}, {"id": "calm", "label": "Calm", "current": True}],
                "with": {"label": "how long", "options": [{"id": "60", "label": "1 h"}, {"id": "0", "label": "for good"}]},
            }
        )
    )
    return {"key": "p", "label": "Profile", "choose": ["cat", "options.json"], "run": run}


async def test_the_picker_marks_the_current_option_and_runs_the_pick_without_a_row(tmp_path):
    say(tmp_path, [])
    write = [sys.executable, "-c", "import sys; open('picked', 'w').write(' '.join(sys.argv[1:]))", "{choice}", "{with}"]
    app = live(tmp_path, actions=[picker(tmp_path, write)])
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: "0 rows" in said(app, ".status"))
        await pilot.press("p")
        await settle(pilot, lambda: isinstance(app.screen, ChooseScreen))
        options = app.screen.query_one("#choose-options")
        await settle(pilot, lambda: options.highlighted == 1)
        assert "● Calm" in str(options.get_option_at_index(1).prompt)
        await pilot.press("escape")
        await settle(pilot, lambda: not isinstance(app.screen, ChooseScreen))
        assert not (tmp_path / "picked").exists()
        await pilot.press("p")
        await settle(pilot, lambda: isinstance(app.screen, ChooseScreen))
        await pilot.press("up", "right")
        assert "for good" in str(app.screen.query_one("#choose-with").render())
        await pilot.press("enter")
        await settle(pilot, lambda: (tmp_path / "picked").exists() and (tmp_path / "picked").read_text() == "fast 0")
        assert app.jobs.all == []


async def test_a_pick_that_fails_shows_why(tmp_path):
    say(tmp_path, [])
    fail = [sys.executable, "-c", "raise SystemExit('policy is broken')", "{choice}"]
    app = live(tmp_path, actions=[picker(tmp_path, fail)])
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: "0 rows" in said(app, ".status"))
        await pilot.press("p")
        await settle(pilot, lambda: isinstance(app.screen, ChooseScreen))
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, ShowScreen))
        assert "policy is broken" in app.screen.text


@pytest.mark.parametrize(
    ("view", "message"),
    [
        ({"refresh": 3}, "a stream reports by itself"),
        ({"source": {"glob": "*.json"}}, "summary: only a 'command' or 'stream'"),
        ({"columns": [{"field": "a", "since": "b"}]}, "exactly one of 'field' or 'since'"),
        ({"columns": [{"field": "a", "until": "b"}]}, "only a 'since' column has an end"),
        ({"actions": [{"key": "p", "label": "P", "choose": ["x"], "chat": "hi"}]}, "only a 'run' action can use"),
        ({"actions": [{"key": "p", "label": "P", "choose": ["x"], "run": ["y"], "confirm": "yes"}]}, "picking is the confirmation"),
    ],
)
def test_a_wrong_live_view_names_the_place(tmp_path, view, message):
    with pytest.raises(ManifestError, match=message):
        live(tmp_path, **view)
