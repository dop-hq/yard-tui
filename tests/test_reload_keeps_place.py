"""A view that refreshes on a timer must not move the reader: not the cursor, not the scroll."""

import json

from textual.widgets import DataTable

from yard_tui.app import YardTuiApp, ViewPane
from yard_tui.manifest import parse_manifest


async def settle(pilot, until, tries=60):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


def rows(n: int, note: str = "x") -> list[dict]:
    return [{"id": f"r{i}", "title": "a long title " * 8, "note": f"{note}{i}"} for i in range(n)]


def wide_manifest(tmp_path):
    (tmp_path / "rows.json").write_text(json.dumps(rows(60)))
    data = {
        "yard-tui": {"title": "t"},
        "views": [{"key": "1", "title": "T", "source": {"command": ["cat", "rows.json"]}, "columns": ["id", "title", "note"]}],
    }
    return parse_manifest(data, tmp_path)


async def test_a_reload_keeps_the_horizontal_and_vertical_scroll_and_the_cursor(tmp_path):
    app = YardTuiApp(wide_manifest(tmp_path))
    async with app.run_test(size=(60, 20)) as pilot:
        pane = app.query_one(ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 60)
        table.move_cursor(row=40, animate=False)
        await pilot.pause(0.1)
        table.scroll_to(x=30, animate=False)
        await pilot.pause(0.1)
        x, y = table.scroll_x, table.scroll_y
        assert x > 0 and y > 0

        (tmp_path / "rows.json").write_text(json.dumps(rows(60, note="changed")))
        pane.reload()
        await settle(pilot, lambda: str(table.get_cell_at((0, 2))) == "changed0")
        await pilot.pause(0.2)
        assert (table.scroll_x, table.scroll_y) == (x, y)
        assert table.cursor_row == 40


async def test_a_reload_with_other_rows_keeps_the_scroll_and_follows_the_selected_row(tmp_path):
    app = YardTuiApp(wide_manifest(tmp_path))
    async with app.run_test(size=(60, 20)) as pilot:
        pane = app.query_one(ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 60)
        table.move_cursor(row=10, animate=False)
        await pilot.pause(0.1)
        table.scroll_to(x=30, animate=False)
        await pilot.pause(0.1)
        x = table.scroll_x

        (tmp_path / "rows.json").write_text(json.dumps(rows(70)[5:]))  # five gone at the top, ten new below
        pane.reload()
        await settle(pilot, lambda: table.row_count == 65)
        await pilot.pause(0.2)
        assert table.scroll_x == x
        assert pane.selected["id"] == "r10"


async def test_a_reload_runs_the_detail_again_only_when_the_selected_row_changed_or_on_r(tmp_path):
    """A timer tick over an unchanged row starts no detail process; a changed row or `r` does."""
    (tmp_path / "rows.json").write_text(json.dumps(rows(3)))
    (tmp_path / "detail.sh").write_text('echo run >> calls.txt; echo "detail {id}"\n')
    data = {
        "yard-tui": {"title": "t"},
        "views": [{
            "key": "1", "title": "T", "source": {"command": ["cat", "rows.json"]}, "columns": ["id", "note"],
            "detail": {"command": ["sh", "detail.sh"]},
        }],
    }
    app = YardTuiApp(parse_manifest(data, tmp_path))
    calls = tmp_path / "calls.txt"
    count = lambda: len(calls.read_text().splitlines()) if calls.exists() else 0  # noqa: E731
    async with app.run_test(size=(60, 20)) as pilot:
        pane = app.query_one(ViewPane)
        await settle(pilot, lambda: count() == 1)
        pane.reload()  # the same rows
        await pilot.pause(0.6)
        assert count() == 1
        (tmp_path / "rows.json").write_text(json.dumps(rows(3, note="moved")))
        pane.reload()
        await settle(pilot, lambda: count() == 2)
        await pilot.press("r")
        await settle(pilot, lambda: count() == 3)


async def test_a_new_row_above_shows_when_the_reader_is_at_the_top(tmp_path):
    app = YardTuiApp(wide_manifest(tmp_path))
    async with app.run_test(size=(60, 20)) as pilot:
        pane = app.query_one(ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 60)
        for count in (1, 2):
            new = [{"id": f"new{i}", "title": "t", "note": "n"} for i in range(count, 0, -1)]
            (tmp_path / "rows.json").write_text(json.dumps([*new, *rows(60)]))
            pane.reload()
            await settle(pilot, lambda count=count: table.row_count == 60 + count)
            await pilot.pause(0.2)
            assert table.scroll_y == 0
            assert pane.selected["id"] == "r0"


async def test_a_new_row_that_comes_while_the_view_is_hidden_does_not_scroll_it(tmp_path):
    (tmp_path / "rows.json").write_text(json.dumps(rows(60)))
    view = {"source": {"command": ["cat", "rows.json"]}, "columns": ["id", "title", "note"]}
    app = YardTuiApp(parse_manifest({"views": [{"key": "1", "title": "A", **view}, {"key": "2", "title": "B", **view}]}, tmp_path))
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.press("2")
        pane = app.query_one("#view-2", ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 60)
        await pilot.press("1")
        await pilot.pause(0.2)
        (tmp_path / "rows.json").write_text(json.dumps([{"id": "new", "title": "t", "note": "n"}, *rows(60)]))
        pane.reload()
        await settle(pilot, lambda: table.row_count == 61)
        await pilot.pause(0.2)
        await pilot.press("2")
        await pilot.pause(0.3)
        assert table.scroll_y == 0
