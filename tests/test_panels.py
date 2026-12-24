"""The detail's live field, its other view, the panel beside it, and the ordered output, against a small provider."""

import json
import sys
from pathlib import Path

import pytest
from textual.widgets import DataTable, Input, Static

from yard_tui import agent
from yard_tui.app import YardTuiApp, ViewPane
from yard_tui.manifest import ManifestError, load_manifest, parse_manifest
from yard_tui.outline import OutlineScreen, OutlineTree
from yard_tui.panels import styled_lines

PROVIDER = """
import json, pathlib, sys
if sys.argv[1] == "say":
    print(" ".join(sys.argv[2:]))
else:
    print(pathlib.Path(__file__).with_name(sys.argv[1]).read_text())
"""

ROWS = [
    {"id": "live", "detail": [[{"text": "lane", "tone": "live"}, " 3/9 [b]"], "second"], "axis": ["axis of live"], "load": ["load of live"]},
    {"id": "done"},
]

OUTLINE = {
    "title": "log",
    "note": "2 red",
    "live": True,
    "sections": [
        {"id": "a", "title": "first", "entries": [{"id": "ok", "title": "fine one"}]},
        {
            "id": "b",
            "title": "second",
            "entries": [
                {"id": "r1", "title": "red one", "red": True, "lines": ["why one"], "copy": "copy one", "file": "/x/a.py", "line": 7},
                {"id": "r2", "title": "red two", "red": True, "lines": ["why two"]},
            ],
        },
        {"id": "end", "title": "last lines", "open": True, "entries": [{"id": "1", "title": "the end"}]},
    ],
}


async def settle(pilot, until, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


@pytest.fixture
def provider(tmp_path):
    """Writes the provider's answers and gives the manifest's path."""
    (tmp_path / "p.py").write_text(PROVIDER)
    (tmp_path / "rows.json").write_text(json.dumps(ROWS))
    (tmp_path / "outline.json").write_text(json.dumps(OUTLINE))
    run = lambda *args: json.dumps([sys.executable, "p.py", *args])  # noqa: E731
    path = tmp_path / "yard-tui.toml"
    path.write_text(f"""
[yard-tui]
editor = ["edit", "{{file}}", "+{{line}}"]
[[views]]
title = "Runs"
source = {{ command = {run("rows.json")} }}
columns = ["id"]
[views.detail]
field = "detail"
command = {run("say", "detail of", "{id}")}
also = {{ key = "z", label = "Axis", field = "axis", command = {run("say", "axis of", "{id}")} }}
side = {{ key = "m", label = "Load", field = "load", command = {run("say", "load of", "{id}")} }}
[[views.actions]]
key = "L"
label = "Log"
run = {run("outline.json")}
raw = {run("say", "raw of", "{id}")}
show = "outline"
follow = 0.1
""")
    return path


def text_in(app, panel):
    return str(app.query_one(f"{panel} .detail-body", Static).render())


async def filled(pilot, app):
    pane = app.query_one("#view-1", ViewPane)
    await settle(pilot, lambda: pane.query_one(DataTable).row_count == 2)
    return pane


async def test_the_detail_shows_the_rows_field_and_asks_the_command_for_a_row_without_it(provider):
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        await filled(pilot, app)
        await settle(pilot, lambda: text_in(app, ".detail") == "lane 3/9 [b]\nsecond")
        rows = [{**ROWS[0], "detail": ["moved on"]}, ROWS[1]]
        (provider.parent / "rows.json").write_text(json.dumps(rows))
        await pilot.press("r")
        await settle(pilot, lambda: text_in(app, ".detail") == "moved on")
        await pilot.press("down")
        await settle(pilot, lambda: "detail of done" in text_in(app, ".detail"))


async def test_shift_and_an_arrow_scroll_the_detail_and_another_row_starts_at_the_top(provider):
    long = [{**ROWS[0], "detail": [f"line {i}" for i in range(80)]}, {"id": "done", "detail": [f"other {i}" for i in range(80)]}]
    (provider.parent / "rows.json").write_text(json.dumps(long))
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        pane = await filled(pilot, app)
        await settle(pilot, lambda: "line 79" in text_in(app, ".detail"))
        panel, table = app.query_one(".detail"), pane.query_one(DataTable)
        await pilot.press("shift+down", "shift+down")
        await settle(pilot, lambda: panel.scroll_y > 0)
        low = panel.scroll_y
        await pilot.press("shift+up")
        await settle(pilot, lambda: 0 < panel.scroll_y < low)
        assert table.cursor_row == 0
        await pilot.press("down")
        await settle(pilot, lambda: "other 79" in text_in(app, ".detail") and panel.scroll_y == 0)


async def test_a_key_turns_the_detail_to_its_other_view_and_back(provider):
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        await filled(pilot, app)
        await pilot.press("z")
        await settle(pilot, lambda: text_in(app, ".detail") == "axis of live")
        await pilot.press("down")
        await settle(pilot, lambda: "axis of done" in text_in(app, ".detail"))
        await pilot.press("z")
        await settle(pilot, lambda: "detail of done" in text_in(app, ".detail"))


async def test_the_side_panel_opens_on_its_key_and_is_remembered(provider):
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        await filled(pilot, app)
        assert app.query_one(".side").display is False
        await pilot.press("m")
        await settle(pilot, lambda: text_in(app, ".side") == "load of live")
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        await filled(pilot, app)
        assert app.query_one(".side").display is True
        await pilot.press("m")
        assert app.query_one(".side").display is False


async def open_outline(pilot, app):
    await filled(pilot, app)
    await pilot.press("L")
    await settle(pilot, lambda: isinstance(app.screen, OutlineScreen))
    return app.screen.query_one(OutlineTree)


def at(tree):
    return tree.cursor_node.data["path"] if tree.cursor_node and tree.cursor_node.data else None


async def test_the_outline_opens_at_the_first_red_and_n_goes_round_them(provider):
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        tree = await open_outline(pilot, app)
        await settle(pilot, lambda: at(tree) == "b/r1")
        assert tree.cursor_node.is_expanded
        for path in ("b/r2", "b/r1"):
            await pilot.press("n")
            await settle(pilot, lambda path=path: at(tree) == path)


async def test_the_outline_searches_edits_copies_and_shows_the_raw_output(provider, monkeypatch):
    app = YardTuiApp(load_manifest(provider))
    done = []
    monkeypatch.setattr(app, "open_agent", lambda argv, cwd: done.append(argv))
    monkeypatch.setattr(app, "copy_out", lambda text: done.append(text))
    async with app.run_test(size=(140, 40)) as pilot:
        tree = await open_outline(pilot, app)
        await settle(pilot, lambda: at(tree) == "b/r1")
        await pilot.press("e", "y")
        assert done == [["edit", "/x/a.py", "+7"], "copy one"]

        await pilot.press("slash", *"FINE", "enter")
        await settle(pilot, lambda: at(tree) == "a/ok")
        await pilot.press("escape")
        assert not app.screen.query_one(Input).has_class("open")

        await pilot.press("r")
        await settle(pilot, lambda: any("raw of live" in line.text for line in app.screen.query_one("#outline-raw").lines))
        await pilot.press("escape")
        assert isinstance(app.screen, OutlineScreen)
        await pilot.press("escape")
        assert not isinstance(app.screen, OutlineScreen)


async def test_a_live_outline_follows_and_keeps_what_the_reader_folded(provider):
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        tree = await open_outline(pilot, app)
        await settle(pilot, lambda: at(tree) == "b/r1")
        await pilot.press("enter")
        await settle(pilot, lambda: not tree.cursor_node.is_expanded)
        more = json.loads(json.dumps(OUTLINE))
        more["sections"][0]["entries"].append({"id": "new", "title": "new one"})
        (provider.parent / "outline.json").write_text(json.dumps(more))
        await settle(pilot, lambda: tree.find("a/new") is not None)
        await settle(pilot, lambda: at(tree) == "b/r1")
        assert not tree.cursor_node.is_expanded


async def test_an_outline_without_a_red_opens_at_its_end_and_runs_along(provider):
    calm = {**OUTLINE, "sections": [OUTLINE["sections"][2]]}
    (provider.parent / "outline.json").write_text(json.dumps(calm))
    app = YardTuiApp(load_manifest(provider))
    async with app.run_test(size=(140, 40)) as pilot:
        tree = await open_outline(pilot, app)
        await settle(pilot, lambda: at(tree) == "end/1")
        calm["sections"][0]["entries"] = [{"id": "1", "title": "the end"}, {"id": "2", "title": "further"}]
        (provider.parent / "outline.json").write_text(json.dumps(calm))
        await settle(pilot, lambda: at(tree) == "end/2")


def view(**over):
    return {"views": [{"title": "T", "source": {"command": ["a"]}, "columns": ["id"], **over}]}


@pytest.mark.parametrize(
    ("over", "said"),
    [
        ({"detail": {"format": "text"}}, "give a 'command', a row 'field', or both"),
        ({"detail": {"field": "d", "also": {"key": "q", "label": "A", "field": "x"}}}, "not one of yard-tui's own keys"),
        ({"detail": {"field": "d", "also": {"key": "z", "label": "A", "field": "x"}, "side": {"key": "z", "label": "B", "field": "y"}}}, "keys"),
        ({"detail": {"field": "d", "side": {"key": "z", "label": "A", "field": "x"}}, "actions": [{"key": "z", "label": "B", "run": ["a"]}]}, "keys"),
        ({"actions": [{"key": "L", "label": "Log", "run": ["a"], "show": True, "follow": 2}]}, "only an outline"),
    ],
)
def test_a_wrong_panel_or_outline_is_refused(over, said, tmp_path):
    with pytest.raises(ManifestError, match=said):
        parse_manifest(view(**over), tmp_path)


def test_supplied_text_is_never_markup():
    text = styled_lines([["[b]x[/b]", {"text": " y", "tone": "bad"}], "z"])
    assert text.plain == "[b]x[/b] y\nz"
    assert styled_lines("plain").plain == "plain"


def test_the_editor_opens_the_file_at_the_line(monkeypatch):
    monkeypatch.delenv("VISUAL", raising=False)
    monkeypatch.setenv("EDITOR", "nvim -p")
    assert agent.editor_argv((), "a.py", 7) == ["nvim", "-p", "+7", "a.py"]
    monkeypatch.setenv("VISUAL", "code --reuse-window")
    assert agent.editor_argv((), "a.py", 7) == ["code", "--reuse-window", "-g", "a.py:7"]
    assert agent.editor_argv((), "-cq", 1) == ["code", "--reuse-window", "-g", "./-cq:1"]
    assert agent.editor_argv(("my", "{file}", "{line}"), "a.py", 7) == ["my", "a.py", "7"]
    monkeypatch.delenv("VISUAL")
    monkeypatch.delenv("EDITOR")
    monkeypatch.setattr(agent.shutil, "which", lambda name: None)
    assert agent.editor_argv((), str(Path("a.py")), 7) is None
