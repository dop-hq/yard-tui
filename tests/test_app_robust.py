"""What the first QA pass broke: markup in labels and data, the hidden header, fast jobs, missing commands."""

import json
import sys
from pathlib import Path

from textual.widgets import DataTable

from yard_tui.app import ConfirmScreen, JobsScreen, KeysScreen, YardTuiApp, ViewPane, sort_key
from yard_tui.manifest import parse_manifest


def provider(tmp_path: Path, rows: list[dict], **extra) -> Path:
    (tmp_path / "rows.json").write_text(json.dumps(rows))
    return tmp_path


def manifest(tmp_path, view=None, actions=None, context=True, yard_tui=None):
    v = {
        "key": "1",
        "title": "Tasks [beta]",
        "source": {"command": ["cat", "rows.json"]},
        "columns": ["id", {"field": "title", "label": "[b]Title[/b]"}],
        "actions": actions or [],
    }
    v.update(view or {})
    data = {"yard-tui": {"title": "t [x]", **(yard_tui or {})}, "views": [v]}
    if context:
        (tmp_path / "ctx.json").write_text(json.dumps({"stages": [{"name": "a", "state": "done"}], "next": "go [/on]"}))
        data["context"] = {"command": ["cat", "ctx.json"]}
    return parse_manifest(data, tmp_path)


async def settle(pilot, until, tries=60):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


def test_sort_is_numeric_where_values_are_numbers():
    assert sorted([1, 10, 2, "9", "x"], key=sort_key) == [1, 2, "9", 10, "x"]


async def test_brackets_in_labels_and_rows_are_shown_as_typed(tmp_path):
    provider(tmp_path, [{"id": "[/x]", "title": "[b]bold[/b] [red]r[/red] end"}])
    m = manifest(tmp_path, actions=[{"key": "d", "label": "Deploy [/prod]", "run": ["echo", "{id}"], "confirm": "yes"}])
    app = YardTuiApp(m)
    async with app.run_test(size=(120, 30)) as pilot:
        pane = app.query_one(ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 1)
        assert str(table.get_cell_at((0, 0))) == "[/x]"
        assert str(table.get_cell_at((0, 1))) == "[b]bold[/b] [red]r[/red] end"
        assert "Deploy [/prod]" in str(pane.query_one(".hints").render())
        await pilot.press("d")
        await settle(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        assert "echo '[/x]'" in str(app.screen.query_one("#confirm-command").render())


async def test_the_header_stays_on_screen(tmp_path):
    provider(tmp_path, [{"id": str(i), "title": "t"} for i in range(100)])
    app = YardTuiApp(manifest(tmp_path))
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 100)
        await pilot.pause(0.3)
        assert app.query_one("#head").region.y == 0
        assert app.screen.scroll_y == 0
        assert app.screen.virtual_size.height <= 24


async def test_the_job_list_keeps_up_with_a_chatty_job(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    ticker = [sys.executable, "-u", "-c", "import time\nfor i in range(400):\n    print(i); time.sleep(0.002)"]
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "k", "label": "Tick", "run": ticker}]))
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        await pilot.press("k")
        await settle(pilot, lambda: app.jobs.all)
        await pilot.press("j")
        await settle(pilot, lambda: isinstance(app.screen, JobsScreen))
        await settle(pilot, lambda: app.jobs.all[0].ended, tries=200)
        await pilot.pause(TICK_WAIT)
        assert app.jobs.all[0].output[-2] == "399"
        assert str(app.screen.query_one("#jobs", DataTable).get_cell_at((0, 2))) == "ok"


TICK_WAIT = 0.7


async def test_a_detail_command_that_cannot_start_is_shown_not_fatal(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, view={"detail": ["./no-such-detail", "{id}"]}))
    async with app.run_test(size=(120, 30)) as pilot:
        pane = app.query_one(ViewPane)
        await settle(pilot, lambda: "could not start" in str(pane.query_one(".detail-body").render()))
        assert app.is_running


async def test_ctrl_p_opens_the_palette(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path))
    async with app.run_test(size=(120, 30)) as pilot:
        await pilot.press("ctrl+p")
        await settle(pilot, lambda: type(app.screen).__name__ == "CommandPalette")


async def test_question_mark_lists_the_views_actions_and_own_keys(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "b", "label": "Build", "run": ["true"]}]))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("question_mark")
        await settle(pilot, lambda: isinstance(app.screen, KeysScreen))
        text = str(app.screen.query_one("Static").render())
        assert "Build" in text and "Tasks [beta]" in text and "jobs" in text
        await pilot.press("b")  # keys of the view do nothing while the list is open
        assert app.jobs.all == []


async def test_quitting_with_a_running_job_asks_and_stops_it(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "s", "label": "Sleep", "run": ["sleep", "30"]}]))
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        await pilot.press("s")
        await settle(pilot, lambda: app.jobs.running and app.jobs.all[0]._proc is not None)
        await settle(pilot, lambda: app.query_one("#jobs-line").display)
        await pilot.press("q")
        await settle(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("n")
        await settle(pilot, lambda: not isinstance(app.screen, ConfirmScreen))
        assert app.is_running
        job = app.jobs.all[0]
        await pilot.press("q")
        await settle(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
    assert job.stopped


async def test_a_missing_agent_is_named_and_nothing_opens(tmp_path, monkeypatch):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    opened = []
    monkeypatch.setattr("yard_tui.agent.open_in_tmux", lambda argv, cwd: opened.append(argv))
    monkeypatch.setattr("yard_tui.agent.run_in_terminal", lambda argv, cwd: opened.append(argv))
    m = manifest(tmp_path, actions=[{"key": "c", "label": "Ask", "chat": "about {id}"}], yard_tui={"agent": ["no-such-agent-yard-tui"]})
    app = YardTuiApp(m)
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        await pilot.press("c")
        await pilot.pause(0.2)
        assert opened == []


async def test_ctrl_q_asks_about_running_jobs_like_q(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "s", "label": "Sleep", "run": ["sleep", "30"]}]))
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        await pilot.press("s")
        await settle(pilot, lambda: app.jobs.running and app.jobs.all[0]._proc is not None)
        await pilot.press("ctrl+q")
        await settle(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
    assert app.jobs.all[0].stopped


async def test_the_job_list_widens_the_state_column_when_a_state_grows(tmp_path):
    provider(tmp_path, [{"id": "1", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "e", "label": "Fail", "run": ["sh", "-c", "sleep 0.5; exit 123"]}]))
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        await pilot.press("e")
        await settle(pilot, lambda: app.jobs.all)
        await pilot.press("j")
        await settle(pilot, lambda: isinstance(app.screen, JobsScreen))
        await settle(pilot, lambda: app.jobs.all[0].ended, tries=100)
        await pilot.pause(TICK_WAIT)
        table = app.screen.query_one("#jobs", DataTable)
        assert str(table.get_cell_at((0, 2))) == "exit 123"
        state = next(c for c in table.columns.values() if str(c.label) == "State")
        assert state.content_width >= len("exit 123")


async def test_palette_search_keeps_actions_of_a_row_whose_id_looks_like_markup(tmp_path):
    from yard_tui.app import YardTuiCommands

    provider(tmp_path, [{"id": "[/x]", "title": "t"}])
    app = YardTuiApp(manifest(tmp_path, actions=[{"key": "d", "label": "Record", "run": ["echo", "{id}"]}]))
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(pilot, lambda: app.query_one(ViewPane).query_one(DataTable).row_count == 1)
        provider_ = YardTuiCommands(app.screen)
        hits = [hit async for hit in provider_.search("rec")]
        assert any("Record: [/x]" == hit.match_display.plain for hit in hits)
