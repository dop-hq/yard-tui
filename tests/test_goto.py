"""The jump from a row to the rows of another view that belong to it, and Enter on a row."""

import json
import sys

import pytest
from textual.widgets import DataTable

from yard_tui.app import KeysScreen, ShowScreen, WaitScreen, YardTuiApp
from yard_tui.manifest import ManifestError, parse_manifest
from yard_tui.outline import OutlineScreen

UNITS = [{"id": "u1", "folder": "lane-1", "tests": 2}, {"id": "u2", "folder": "lane 2"}, {"id": "u3", "folder": "none"}, {"id": "u4"}]
RUNS = [
    {"run": "r1", "state": "red", "folder": "lane-1"},
    {"run": "r2", "state": "green", "folder": "lane 2"},
    {"run": "r3", "state": "green", "folder": "lane-1"},
    {"run": "r4", "state": "green", "folder": "lane-12"},
]


def prints(tmp_path, name, rows) -> list[str]:
    (tmp_path / f"{name}.json").write_text(json.dumps(rows))
    return [sys.executable, "-c", f"print(open('{name}.json').read())"]


def data(tmp_path) -> dict:
    goto = {"key": "g", "label": "Runs of the unit", "goto": {"view": "2", "filter": "folder:={folder}"}}
    show = {"key": "s", "label": "Show", "run": [sys.executable, "-c", "print('all of {id}')"], "show": True}
    back = {"key": "g", "label": "Unit of the run", "goto": {"view": "1", "filter": "folder:={folder}"}}
    return {
        "yard-tui": {"title": "t"},
        "views": [
            {"key": "1", "title": "Units", "source": {"command": prints(tmp_path, "units", UNITS)}, "columns": ["id"], "enter": "s", "actions": [goto, show]},
            {"key": "2", "title": "Runs", "source": {"command": prints(tmp_path, "runs", RUNS)}, "columns": ["run", "state"], "actions": [back]},
        ],
    }


def app_of(tmp_path) -> YardTuiApp:
    return YardTuiApp(parse_manifest(data(tmp_path), tmp_path))


async def settle(pilot, until, tries=100):
    for _ in range(tries):
        await pilot.pause(0.05)
        if until():
            return
    raise AssertionError("the app did not get there")


def ids(app, field) -> list[str]:
    return [row[field] for row in app.active_view().shown_rows]


def at(app) -> tuple[str, list[str]]:
    pane = app.active_view()
    return pane.view.key, ids(app, pane.view.id_field)


async def loaded(app, pilot):
    await settle(pilot, lambda: all(pane.source_rows for pane in app.query("ViewPane")))


async def test_goto_shows_the_rows_that_belong_to_the_row_and_the_same_key_leads_back(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("g")
        # the whole value counts, of a field no column shows: lane-12 is another folder
        await settle(pilot, lambda: at(app) == ("2", ["r1", "r3"]))
        assert app.focused is app.active_view().query_one(DataTable)
        assert app.active_view().filter_box().value == "folder:=lane-1"
        await pilot.press("g")
        await settle(pilot, lambda: at(app) == ("1", ["u1", "u2", "u3", "u4"]))
        assert app.active_view().selected["id"] == "u1"
        await pilot.press("2")
        await settle(pilot, lambda: at(app) == ("2", ["r1", "r2", "r3", "r4"]))


async def test_escape_shows_every_row_and_the_key_is_the_views_own_again(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("down", "g")
        await settle(pilot, lambda: at(app) == ("2", ["r2"]))  # a value with a space stays one value
        await pilot.press("escape")
        await settle(pilot, lambda: at(app) == ("2", ["r1", "r2", "r3", "r4"]))
        assert app.active_view().selected["run"] == "r2"
        await pilot.press("g")
        await settle(pilot, lambda: at(app) == ("1", ["u2"]))


async def test_the_way_back_gives_the_filter_back_that_stood_there(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("slash", "u", "1", "enter")
        await settle(pilot, lambda: at(app) == ("1", ["u1"]))
        await pilot.press("g")
        await settle(pilot, lambda: at(app) == ("2", ["r1", "r3"]))
        await pilot.press("g")
        await settle(pilot, lambda: at(app) == ("1", ["u1"]))
        assert app.active_view().query_text == "u1"


@pytest.mark.parametrize(
    ("downs", "says"),
    [(2, "Runs has no row for this one (folder:=none)"), (3, "Runs of the unit: the row has no field 'folder'")],
)
async def test_goto_without_a_match_stays_and_says_so(tmp_path, downs, says):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press(*["down"] * downs, "g")
        await settle(pilot, lambda: says in [n.message for n in app._notifications])
        assert at(app) == ("1", ["u1", "u2", "u3", "u4"])


async def test_goto_looks_at_the_rows_as_they_are_now(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        prints(tmp_path, "runs", [*RUNS, {"run": "r5", "state": "waits", "folder": "none"}])
        await pilot.press("down", "down", "g")
        await settle(pilot, lambda: at(app) == ("2", ["r5"]))


async def test_enter_does_what_its_key_does_and_a_click_does_not(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        table = app.active_view().query_one(DataTable)
        await pilot.click(table, offset=(3, 2))
        await pilot.pause(0.3)
        assert not isinstance(app.screen, ShowScreen)
        assert app.active_view().selected["id"] == "u2"
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, ShowScreen))
        assert "all of u2" in app.screen.text
        await pilot.press("escape")
        await settle(pilot, lambda: not isinstance(app.screen, ShowScreen))
        assert "Enter/s Show" in str(app.active_view().hints())
        await pilot.press("question_mark")
        await settle(pilot, lambda: isinstance(app.screen, KeysScreen))
        assert ("Enter/s", "Show") in [pair for _, pairs in app.screen.sections for pair in pairs]


async def test_enter_does_nothing_in_a_view_without_it(tmp_path):
    app = app_of(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("2", "enter")
        await pilot.pause(0.2)
        assert app.screen is app.screen_stack[0]


def broken(tmp_path, change) -> str:
    d = data(tmp_path)
    change(d)
    with pytest.raises(ManifestError) as error:
        parse_manifest(d, tmp_path)
    return str(error.value)


def test_the_manifest_refuses_a_jump_or_enter_that_leads_nowhere(tmp_path):
    def goto(**change):
        return lambda d: d["views"][0]["actions"][0]["goto"].update(change)

    assert "goto.view: no other view has the key '7'" in broken(tmp_path, goto(view="7"))
    assert "goto.view: no other view has the key '1'" in broken(tmp_path, goto(view="1"))
    assert "goto.filter" in broken(tmp_path, goto(filter=""))
    assert "unknown key 'filtr'" in broken(tmp_path, goto(filtr="x"))
    assert "exactly one of" in broken(tmp_path, lambda d: d["views"][0]["actions"][0].update(run=["x"]))
    assert "only a 'run' or 'chat' action is confirmed" in broken(tmp_path, lambda d: d["views"][0]["actions"][0].update(confirm="yes"))
    assert "enter: no action of the view has the key 'z'" in broken(tmp_path, lambda d: d["views"][0].update(enter="z"))
    glob = {"key": "G", "label": "Go", "goto": {"view": "2", "filter": "x"}}
    assert "global action 'G': a jump starts from a row" in broken(tmp_path, lambda d: d.update(actions=[glob]))


async def test_a_jump_to_nothing_says_so_in_the_manifests_words_and_esc_takes_the_notice_away(tmp_path):
    raw = data(tmp_path)
    raw["views"][0]["actions"][0]["goto"]["empty"] = "Not run yet."
    app = YardTuiApp(parse_manifest(raw, tmp_path))
    async with app.run_test(size=(100, 30), notifications=True) as pilot:
        await loaded(app, pilot)
        for steps in (["down", "down"], ["down"]):  # u3: no run in its folder; u4: no folder
            await pilot.press(*steps, "g")
            await settle(pilot, lambda: [n.message for n in app._notifications] == ["Not run yet."])
            await pilot.press("escape")
            await settle(pilot, lambda: not app._notifications and not app.query("Toast"))
        assert at(app)[0] == "1"


def slow_show(tmp_path, code: str = "print('all of it')", **more) -> YardTuiApp:
    """Enter runs a command that ends once the file `go` is there."""
    raw = data(tmp_path)
    wait = "import os, time\nwhile not os.path.exists('go'): time.sleep(.02)\n"
    raw["views"][0]["actions"][1] |= {"run": [sys.executable, "-c", wait + code], **more}
    return YardTuiApp(parse_manifest(raw, tmp_path))


@pytest.mark.parametrize(("more", "code", "screen"), [({}, "print('all of it')", ShowScreen), ({"show": "outline"}, "print('{\"sections\": []}')", OutlineScreen)])
async def test_a_window_opens_before_its_command_ends_and_only_once(tmp_path, more, code, screen):
    app = slow_show(tmp_path, code, **more)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("enter", "enter", "enter")
        await settle(pilot, lambda: isinstance(app.screen, WaitScreen))
        assert len(app.screen_stack) == 2
        (tmp_path / "go").touch()
        await settle(pilot, lambda: isinstance(app.screen, screen))
        assert len(app.screen_stack) == 2
        await pilot.press("escape")
        await settle(pilot, lambda: len(app.screen_stack) == 1)


async def test_esc_closes_a_window_that_still_loads_and_its_output_does_not_come_later(tmp_path):
    app = slow_show(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, WaitScreen))
        await pilot.press("escape")
        await settle(pilot, lambda: len(app.screen_stack) == 1)
        (tmp_path / "go").touch()
        await settle(pilot, lambda: not [w for w in app.workers if w.group == "show"])
        assert len(app.screen_stack) == 1


async def test_a_command_that_cannot_start_leaves_no_window(tmp_path):
    raw = data(tmp_path)
    raw["views"][0]["actions"][1]["run"] = ["no-such-command-here"]
    app = YardTuiApp(parse_manifest(raw, tmp_path))
    async with app.run_test(size=(100, 30)) as pilot:
        await loaded(app, pilot)
        await pilot.press("enter")
        await settle(pilot, lambda: any("could not start" in n.message for n in app._notifications))
        await settle(pilot, lambda: len(app.screen_stack) == 1)
