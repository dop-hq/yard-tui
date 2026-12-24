"""The switch: one key that keeps every view to the rows of one value, and the folder an action runs in."""

import json
import sys

import pytest
from textual.widgets import Static

from yard_tui import agent
from yard_tui.app import ConfirmScreen, ShowScreen, YardTuiApp
from yard_tui.manifest import ManifestError, parse_manifest

UNITS = {
    "summary": ["for all", {"text": "about a", "project": "a"}, {"text": "about b", "project": "b"}],
    "rows": [
        {"id": "u1", "project": "a", "lane": "one", "folder": "a"},
        {"id": "u2", "project": "b", "lane": "one", "folder": "b"},
        {"id": "u3", "project": "trial", "lane": "two", "folder": "gone"},
        {"id": "u4", "lane": "two"},
    ],
}
RUNS = {"rows": [{"id": "r1", "project": "a", "lane": "one"}, {"id": "r2", "project": "b", "lane": "one"}]}
FOLDER = [sys.executable, "-c", "import os; print('in', os.path.basename(os.getcwd()))"]


@pytest.fixture(autouse=True)
def own_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def data(tmp_path) -> dict:
    for name in ("a", "b"):
        (tmp_path / name).mkdir(exist_ok=True)
    for name, doc in (("units", UNITS), ("runs", RUNS)):
        (tmp_path / f"{name}.json").write_text(json.dumps(doc))

    def source(name: str) -> dict:
        return {"command": [sys.executable, "-c", f"print(open('{name}.json').read())"], "rows": "rows"}

    return {
        "yard-tui": {"title": "t"},
        "switch": {"key": "P", "label": "project", "field": "project", "values": ["a", "b"]},
        "views": [
            {
                "key": "1", "title": "Units", "source": source("units"), "columns": ["id"], "summary": "summary",
                "actions": [
                    {"key": "g", "label": "Runs", "goto": {"view": "2", "filter": "lane:={lane}"}},
                    {"key": "s", "label": "Show", "run": FOLDER, "show": True, "cwd": "{folder}"},
                    {"key": "b", "label": "Build", "run": FOLDER, "cwd": "{folder}"},
                    {"key": "c", "label": "Ask", "chat": "about {id}", "cwd": "{folder}"},
                ],
            },
            {"key": "2", "title": "Runs", "source": source("runs"), "columns": ["id"]},
        ],
    }


def app_of(tmp_path, **switch) -> YardTuiApp:
    raw = data(tmp_path)
    raw["switch"].update(switch)
    return YardTuiApp(parse_manifest(raw, tmp_path, tmp_path / "yard-tui.toml"))


async def settle(pilot, until, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


async def loaded(app, pilot):
    await settle(pilot, lambda: all(pane.source_rows for pane in app.query("ViewPane")))


def shown(app, key: str) -> list[str]:
    return [row["id"] for row in app.query_one(f"#view-{key}").shown_rows]


def text(app, where: str) -> str:
    return str(app.query(where).first(Static).render())


async def test_the_key_cycles_all_and_each_value_in_every_view(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        assert shown(app, "1") == ["u1", "u2", "u3", "u4"]
        assert "project: all" in text(app, "#switch")
        await pilot.press("P")
        # a row without the field belongs to every value; one with another value only to all
        assert (shown(app, "1"), shown(app, "2")) == (["u1", "u4"], ["r1"])
        assert "project: a" in text(app, "#switch")
        assert text(app, "#view-1 .status") == "2 of 4 rows · project: a"
        await pilot.press("P")
        assert (shown(app, "1"), shown(app, "2")) == (["u2", "u4"], ["r2"])
        await pilot.press("P")
        assert shown(app, "1") == ["u1", "u2", "u3", "u4"]
        assert text(app, "#view-1 .status") == "4 rows"


async def test_a_view_whose_rows_the_switch_all_keeps_says_nothing_of_it(tmp_path):
    raw = data(tmp_path)
    (tmp_path / "runs.json").write_text(json.dumps({"rows": [{"id": "r1"}]}))
    app = YardTuiApp(parse_manifest(raw, tmp_path, tmp_path / "yard-tui.toml"))
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("P")
        assert text(app, "#view-2 .status") == "1 rows"


async def test_the_summary_keeps_the_lines_of_the_value_and_those_of_none(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        assert text(app, "#view-1 .summary").split("\n") == ["for all", "about a", "about b"]
        await pilot.press("P", "P")
        assert text(app, "#view-1 .summary").split("\n") == ["for all", "about b"]


async def test_the_switch_holds_beside_the_filter_and_through_a_jump(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("P", "g")
        await settle(pilot, lambda: app.active_view().view.key == "2")
        assert shown(app, "2") == ["r1"]  # r2 has the same lane in the other project
        await pilot.press("escape")
        assert shown(app, "2") == ["r1"]


async def test_the_choice_is_kept_between_starts_until_the_manifest_drops_the_value(tmp_path):
    first = app_of(tmp_path)
    async with first.run_test(size=(100, 30)) as pilot:
        await loaded(first, pilot)
        await pilot.press("P", "P")
    second = app_of(tmp_path)
    async with second.run_test(size=(100, 30)) as pilot:
        await loaded(second, pilot)
        assert shown(second, "2") == ["r2"]
    third = app_of(tmp_path, values=["a", "c"])
    async with third.run_test(size=(100, 30)) as pilot:
        await loaded(third, pilot)
        assert shown(third, "2") == ["r1", "r2"]


async def test_an_action_runs_in_the_folder_of_the_row(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("down", "s")
        await settle(pilot, lambda: isinstance(app.screen, ShowScreen))
        assert "in b" in app.screen.text
        await pilot.press("escape", "b")
        await settle(pilot, lambda: app.jobs.all and app.jobs.all[0].ended is not None)
        assert "in b" in "\n".join(app.jobs.all[0].output)


async def test_the_agent_opens_in_the_folder_of_the_row(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(agent, "available", lambda command, cwd: True)
    monkeypatch.setattr(agent, "use_tmux", lambda prefer: True)
    monkeypatch.setattr(agent, "open_in_tmux", lambda argv, cwd: opened.append((argv[-1], cwd)))
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("down", "c")
        assert opened == [("about u2", tmp_path / "b")]


async def test_a_confirm_names_the_folder_of_the_row(tmp_path):
    raw = data(tmp_path)
    raw["views"][0]["actions"][2]["confirm"] = "yes"
    app = YardTuiApp(parse_manifest(raw, tmp_path, tmp_path / "yard-tui.toml"))
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("down", "b")
        await settle(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        assert f"in: {tmp_path / 'b'}" in str(app.screen.query_one("#confirm-command", Static).render())


def test_tmux_reads_no_format_in_a_folder(tmp_path):
    argv = agent.tmux_argv(["claude"], tmp_path / "x#(touch pwned)")
    assert argv[argv.index("-c") + 1] == str(tmp_path / "x##(touch pwned)")


async def test_a_folder_that_is_gone_or_unnamed_starts_nothing_and_says_so(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("down", "down", "b")
        await pilot.pause()
        assert any("gone" in n.message for n in app._notifications)
        await pilot.press("down", "b")
        await pilot.pause()
        assert any("no field 'folder'" in n.message for n in app._notifications)
        assert app.jobs.all == []


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"values": []}, "values"),
        ({"values": ["a", "a"]}, "twice"),
        ({"key": "j"}, "own keys"),
        ({"key": "g"}, "also"),
    ],
)
def test_a_switch_that_cannot_work_is_refused(tmp_path, change, says):
    raw = data(tmp_path)
    raw["switch"].update(change)
    with pytest.raises(ManifestError, match=says):
        parse_manifest(raw, tmp_path)


def test_a_global_action_has_no_row_to_take_a_folder_from(tmp_path):
    raw = data(tmp_path) | {"actions": [{"key": "n", "label": "Next", "run": ["true"], "cwd": "{folder}"}]}
    with pytest.raises(ManifestError, match="has no row"):
        parse_manifest(raw, tmp_path)


def test_a_jump_runs_nothing_and_takes_no_folder(tmp_path):
    raw = data(tmp_path)
    raw["views"][0]["actions"][0]["cwd"] = "{folder}"
    with pytest.raises(ManifestError, match="cwd"):
        parse_manifest(raw, tmp_path)
