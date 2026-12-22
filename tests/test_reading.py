"""Markdown output in the detail and in a show window: long lines wrap, a diff has its colours."""

import pytest
from textual.app import App
from textual.widgets import Label

from yard_tui.app import ShowScreen
from yard_tui.reading import WrappedFence

LONG = " ".join(f"word{i}" for i in range(60))


async def fence_of(pilot, app, text):
    app.push_screen(ShowScreen("Log", text, markdown=True))
    for _ in range(50):
        await pilot.pause(0.05)
        if found := list(app.screen.query(WrappedFence)):
            return found[0]
    raise AssertionError("no code block")


@pytest.mark.parametrize("language", ["", "json", "diff"])
async def test_a_long_line_in_a_code_block_wraps_inside_the_window(language):
    app = App()
    async with app.run_test(size=(80, 40)) as pilot:
        fence = await fence_of(pilot, app, f"```{language}\n{LONG}\n```")
        label = fence.query_one(Label)
        assert label.region.width <= fence.region.width
        assert label.region.height > len(LONG) // 80  # every wrapped row has its place
        assert fence.region.height >= label.region.height


async def test_a_diff_colours_its_lines_and_a_plain_block_stays_plain():
    diff = WrappedFence.highlight(" same\n-old\n+new\n", "diff")
    assert diff.plain == " same\n-old\n+new"
    assert {diff.plain[s.start : s.end] for s in diff.spans} == {"-old", "+new"}
    plain = WrappedFence.highlight("539 lines, [x] {y}", "")
    assert plain.plain == "539 lines, [x] {y}" and not plain.spans
