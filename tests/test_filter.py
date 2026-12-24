"""`/` filters a view's rows: words a row must all match, by column or anywhere."""

import json

from textual.widgets import DataTable, Input

from yard_tui.app import YardTuiApp, ViewPane
from yard_tui.filter import parse_query, row_matches
from yard_tui.manifest import Column, parse_manifest

COLUMNS = [Column("state", "state"), Column("kind", "kind"), Column("who", "Unit/Task"), Column("route", "route")]
ROWS = [
    {"state": "grün", "kind": "light test", "who": "TASK-1", "route": "lokal (nie)"},
    {"state": "rot (1)", "kind": "light test", "who": "–", "route": "lokal (benannte Dateien)"},
    {"state": "rot (1)", "kind": "related", "who": "TASK-2", "route": "RWX"},
]


def keep(query: str) -> list[int]:
    terms = parse_query(query, COLUMNS)
    return [i for i, row in enumerate(ROWS) if row_matches(terms, lambda f, row=row: row[f])]


def test_an_empty_query_keeps_every_row():
    assert keep("") == [0, 1, 2]


def test_a_bare_word_matches_any_column_and_case_is_ignored():
    assert keep("rwx") == [2]
    assert keep("task") == [0, 2]


def test_a_column_word_matches_only_that_column_by_field_label_or_their_start():
    assert keep("state:rot") == [1, 2]
    assert keep("st:rot kind:light") == [1]
    assert keep("unit/task:task-2") == [2]


def test_a_bang_turns_a_word_round():
    assert keep("!kind:light") == [2]
    assert keep("!rot") == [0]


def test_quotes_keep_spaces_and_an_unknown_column_is_plain_text():
    assert keep('route:"lokal (nie)"') == [0]
    assert keep("nope:x") == []
    assert keep('route:"lokal') == [0, 1]  # an open quote while typing


async def settle(pilot, until, tries=60):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


async def test_slash_filters_the_table_and_esc_shows_every_row_again(tmp_path):
    (tmp_path / "rows.json").write_text(json.dumps([{"id": i, **row} for i, row in enumerate(ROWS)]))
    manifest = parse_manifest(
        {"yard-tui": {"title": "t"}, "views": [{"key": "1", "title": "T", "source": {"command": ["cat", "rows.json"]}, "columns": ["id", "state", "kind"]}]},
        tmp_path,
    )
    app = YardTuiApp(manifest)
    async with app.run_test(size=(80, 20)) as pilot:
        pane = app.query_one(ViewPane)
        table = pane.query_one(DataTable)
        await settle(pilot, lambda: table.row_count == 3)
        await pilot.press("/")
        assert isinstance(app.focused, Input)
        await pilot.press(*"state:rot", "enter")
        await settle(pilot, lambda: table.row_count == 2)
        assert app.focused is table
        assert pane.selected["state"] == "rot (1)"
        (tmp_path / "rows.json").write_text(json.dumps([{"id": i, **row, "kind": "x"} for i, row in enumerate(ROWS)]))
        pane.reload()  # a refresh keeps the filter
        await settle(pilot, lambda: pane.source_rows[0]["kind"] == "x")
        assert table.row_count == 2
        await pilot.press("escape")  # from the table: clears the kept filter
        await settle(pilot, lambda: table.row_count == 3)


def test_a_whole_value_is_asked_for_with_equals_also_of_a_field_no_column_shows():
    def kept(query, row):
        terms = parse_query(query, [Column("id", "id"), Column("where", "place")])
        return row_matches(terms, lambda field: str(row.get(field, "–")))

    row = {"id": "a", "where": "lane-1", "folder": "Tree 12"}
    assert kept("place:=lane-1", row) and kept("where:=LANE-1", row)
    assert not kept("place:=lane", row)
    assert kept("folder:='tree 12'", row) and not kept("folder:=tree", row)
    assert kept("!folder:=tree", row)
    assert kept("folder:=", row)  # nothing typed after it yet
