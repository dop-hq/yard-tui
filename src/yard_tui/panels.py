"""A panel over the selected row: text from a field of the row, which moves with it, or a command's output."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.timer import Timer
from textual.widgets import Markdown, Static

from .manifest import Detail
from .reading import ReadingMarkdown
from .sources import kill
from .template import TemplateError, fill_argv, lookup

DETAIL_TIMEOUT = 30.0
DETAIL_EVERY = 3.0  # how often at most a panel's command follows a selected row that keeps changing
TONES = {"dim": "dim", "good": "green", "bad": "bold red", "warn": "yellow", "live": "bold"}


def styled(value: object) -> Text:
    """Text a provider supplies: a string, `{"text", "tone"}`, or a list of them making up one line. Never markup."""
    if isinstance(value, list):
        return Text.assemble(*(styled(part) for part in value))
    if isinstance(value, dict):
        return Text(str(value.get("text", "")), style=TONES.get(str(value.get("tone")), ""))
    return Text("" if value is None else str(value))


def styled_lines(value: object) -> Text:
    """A field with a panel's content: a string, or a list with one entry per line."""
    return Text("\n").join(styled(line) for line in value) if isinstance(value, list) else styled(value)


class DetailPanel(VerticalScroll):
    """Shows what its Detail says about a row; without one, the row's fields as JSON."""

    def __init__(self, detail: Detail | None, cwd: Path, **kwargs) -> None:
        super().__init__(**kwargs)
        self.detail, self.cwd = detail, cwd
        self.shown: str | Text | None = None  # what stands in the panel now
        self.asked_at = 0.0  # when the command last started
        self.later: Timer | None = None  # a changed row's command, waiting for DETAIL_EVERY

    def compose(self) -> ComposeResult:
        yield Static("", classes="detail-body")
        yield ReadingMarkdown("", classes="detail-markdown")

    def turn_to(self, detail: Detail | None, row: dict | None) -> None:
        """Another view of the same row, at once and from its top."""
        self.detail = detail
        self.scroll_home(animate=False)
        self.load(row)

    def told(self, row: dict) -> Text | None:
        """What the row itself says; None when the command has to be asked."""
        value = lookup(row, self.detail.field) if self.detail and self.detail.field else None
        return styled_lines(value) if value else None

    def follow(self, row: dict | None) -> None:
        """The selected row changed under the cursor: its field at once, a command at most every DETAIL_EVERY."""
        if row is None:
            self.load(None)
            return
        told = self.told(row)
        if told is not None:
            self.workers.cancel_group(self, "detail")
            self.show(told)
            return
        if self.later is not None:
            return
        wait = self.asked_at + DETAIL_EVERY - time.monotonic()
        if wait <= 0:
            self.load(row)
            return

        def due() -> None:
            self.later = None
            self.load(self.screen_row())

        self.later = self.set_timer(wait, due)

    def screen_row(self) -> dict | None:
        """The row the pane has selected once the wait is over."""
        pane = next((node for node in self.ancestors if hasattr(node, "selected")), None)
        return pane.selected if pane is not None else None

    @work(exclusive=True, group="detail")
    async def load(self, row: dict | None) -> None:
        if row is None:
            self.show("")
            return
        told = self.told(row)
        if told is not None:
            self.show(told)
            return
        await asyncio.sleep(0.15)  # moving the cursor fast starts one command, not ten
        self.asked_at = time.monotonic()
        if self.detail is None:
            shown = {k: v for k, v in row.items() if not k.startswith("_")}
            self.show(json.dumps(shown, indent=2, ensure_ascii=False))
            return
        if not self.detail.command:
            self.show("")
            return
        try:
            argv = fill_argv(self.detail.command, row)
        except TemplateError as error:
            self.show(f"detail: {error}")
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=self.cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as error:
            self.show(f"detail: could not start {argv[0]}: {error.strerror or error}")
            return
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), DETAIL_TIMEOUT)
        except (TimeoutError, asyncio.CancelledError) as error:
            if proc.returncode is None:
                kill(proc)
            if isinstance(error, asyncio.CancelledError):
                raise  # the cursor moved on; a newer detail is on its way
            self.show(f"detail: {argv[0]} gave no answer within {DETAIL_TIMEOUT:.0f} s")
            return
        text = out.decode(errors="replace")
        if proc.returncode:
            text += f"\n[{argv[0]} exited {proc.returncode}]"
        self.show(text)

    def show(self, content: str | Text) -> None:
        if content == self.shown or not self.query(".detail-body"):
            return  # the same again: no re-render, the reader's scroll in it stays; no body: yard-tui is closing
        self.shown = content
        markdown = isinstance(content, str) and self.detail is not None and self.detail.format == "markdown"
        plain, reading = self.query_one(".detail-body", Static), self.query_one(".detail-markdown", Markdown)
        plain.display, reading.display = not markdown, markdown
        if markdown:
            reading.update(content)
        else:
            plain.update(content if isinstance(content, Text) else Text(content))
