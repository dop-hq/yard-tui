"""The app against the demo provider, driven by Textual's pilot."""

from contextlib import contextmanager

from textual.widgets import DataTable, TabbedContent

from yard_tui.app import ConfirmScreen, JobsScreen, YardTuiApp, ShowScreen, ViewPane


async def settle(pilot, app, until, tries=50):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


async def test_views_fill_from_the_provider(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)
        stages = str(app.query_one("#stages").render())
        assert "build" in stages and "plan ✓" in stages
        assert app.query_one("#title").region.y == app.query_one("#stages").region.y
        assert not app.query_one("#jobs-line").display  # the header has no line for jobs while none runs

        await pilot.press("2")
        assert app.query_one(TabbedContent).active == "view-2"
        runs = app.query_one("#view-2", ViewPane)
        await settle(pilot, app, lambda: runs.query_one(DataTable).row_count == 3)
        assert runs.shown_rows[0]["run"] == "102"  # sort = "-run"


async def test_an_action_shows_its_command_and_runs_only_on_yes(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)

        await pilot.press("b")
        await settle(pilot, app, lambda: isinstance(app.screen, ConfirmScreen))
        assert app.screen.command == "./demo.py build T-1"
        await pilot.press("n")
        await settle(pilot, app, lambda: not isinstance(app.screen, ConfirmScreen))
        assert app.jobs.all == []

        await pilot.press("b")
        await settle(pilot, app, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await settle(pilot, app, lambda: app.jobs.all and app.jobs.all[0].ended, tries=100)
        job = app.jobs.all[0]
        assert job.exit_code == 0 and "T-1: done" in job.output

        await pilot.press("j")
        await settle(pilot, app, lambda: isinstance(app.screen, JobsScreen))


async def test_a_typed_confirm_runs_only_when_the_id_is_typed(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.press("2")
        runs = app.query_one("#view-2", ViewPane)
        await settle(pilot, app, lambda: runs.query_one(DataTable).row_count == 3)

        await pilot.press("x")
        await settle(pilot, app, lambda: isinstance(app.screen, ConfirmScreen))
        assert app.screen.expect == "102"
        await pilot.press("1", "0", "1", "enter")  # the wrong run
        await pilot.pause(0.1)
        assert isinstance(app.screen, ConfirmScreen) and app.jobs.all == []
        await pilot.press("1", "0", "2", "enter")
        await settle(pilot, app, lambda: app.jobs.all and app.jobs.all[0].ended, tries=100)
        assert app.jobs.all[0].output[1] == "would cancel run 102"


async def test_a_chat_action_hands_the_agent_the_filled_prompt(demo, monkeypatch):
    started = []
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr("yard_tui.agent.run_in_terminal", lambda argv, cwd: started.append(argv) or 0)
    monkeypatch.setattr("yard_tui.agent.available", lambda command, cwd: True)  # no agent needs to be installed
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)
        monkeypatch.setattr(app, "suspend", _no_suspend)
        await pilot.press("c")
        await settle(pilot, app, lambda: started)
    assert started == [["claude", "Look at task T-1 (Parse the config file) and tell me what blocks it."]]


@contextmanager
def _no_suspend():
    yield


async def test_the_detail_sits_under_the_table_and_space_folds_it(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)
        table, detail = tasks.query_one(DataTable), tasks.query_one(".below")
        assert detail.region.y >= table.region.bottom and detail.region.width == table.region.width

        await pilot.press("space")
        await pilot.pause(0.05)
        assert not detail.display
        assert table.region.bottom > detail.region.y  # the table took the room

        await pilot.press("2")
        runs = app.query_one("#view-2", ViewPane)
        await pilot.pause(0.05)
        assert not runs.query_one(".below").display  # folded in every view

        await pilot.press("space")
        await pilot.pause(0.05)
        assert runs.query_one(".below").display


async def test_a_show_action_opens_its_output_in_a_window_not_the_jobs(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)
        await pilot.press("v")
        await settle(pilot, app, lambda: isinstance(app.screen, ShowScreen))
        assert "T-1" in app.screen.text and app.screen.markdown
        assert app.jobs.all == []
        await pilot.press("escape")
        await settle(pilot, app, lambda: not isinstance(app.screen, ShowScreen))


async def test_a_preview_stands_in_the_confirm_dialog_and_a_refusing_one_runs_nothing(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        tasks = app.query_one("#view-1", ViewPane)
        await settle(pilot, app, lambda: tasks.query_one(DataTable).row_count == 4)
        await pilot.press("d")
        await settle(pilot, app, lambda: isinstance(app.screen, ConfirmScreen))
        assert "report/render.py" in app.screen.preview and app.screen.command == "./demo.py build T-1"
        await pilot.press("y")
        await settle(pilot, app, lambda: app.jobs.all and app.jobs.all[0].ended, tries=100)

        tasks.query_one(DataTable).move_cursor(row=3)  # T-4, whose build failed: the preview exits 1
        await pilot.press("d")
        await settle(pilot, app, lambda: isinstance(app.screen, ShowScreen))
        assert "cannot deploy" in app.screen.text and "nothing ran" in app.screen.text
        assert len(app.jobs.all) == 1


async def test_a_click_on_a_column_head_sorts_turns_round_and_lets_go(demo):
    app = YardTuiApp(demo)
    async with app.run_test(size=(140, 40)) as pilot:
        runs = app.query_one("#view-2", ViewPane)
        await pilot.press("2")
        await settle(pilot, app, lambda: runs.query_one(DataTable).row_count == 3)
        source = [r["run"] for r in runs.shown_rows]
        field = runs.view.columns[0].field
        header = DataTable.HeaderSelected
        table = runs.query_one(DataTable)
        key = table.ordered_columns[0].key

        def click() -> None:
            runs.sort_by_column(header(table, key, 0, table.columns[key].label))

        click()
        await pilot.pause(0.05)
        up = [str(r[field]) for r in runs.shown_rows]
        assert runs.sort_by == (field, False) and str(table.columns[key].label).endswith("▲")
        click()
        await pilot.pause(0.05)
        assert [str(r[field]) for r in runs.shown_rows] == up[::-1]
        click()
        await pilot.pause(0.05)
        assert runs.sort_by is None and [r["run"] for r in runs.shown_rows] == source


def test_numbers_with_a_unit_sort_by_their_number():
    from yard_tui.app import sort_key

    assert sorted(["100 MB", "20 MB", "#401 offen", "~8 min", "abc"], key=sort_key) == ["~8 min", "20 MB", "100 MB", "#401 offen", "abc"]
