"""Markdown for reading: command output whose long lines stay in view.

Textual's code block keeps each line on one row and scrolls sideways, without a scrollbar that
says so. Logs, JSON and commands have lines longer than any window, so here they wrap.
"""

from __future__ import annotations

from textual.content import Content
from textual.widgets import Markdown
from textual.widgets.markdown import MarkdownFence

DIFF_STYLES = {"+": "$text-success", "-": "$text-error", "@": "$text-muted"}


class WrappedFence(MarkdownFence):
    """A code block that wraps long lines, colours a `diff`, and guesses no language it was not given."""

    DEFAULT_CSS = """
    WrappedFence {
        overflow: hidden hidden;
        & > Label { width: 1fr; }
    }
    """

    @property
    def allow_horizontal_scroll(self) -> bool:
        return False

    @classmethod
    def highlight(cls, code: str, language: str, ansi: bool = False, dark: bool = False) -> Content:
        code = code.rstrip("\n")
        if language == "diff":
            return Content("\n").join(Content.styled(line, DIFF_STYLES.get(line[:1], "")) for line in code.split("\n"))
        if not language:
            return Content(code)
        return super().highlight(code, language, ansi=ansi, dark=dark)


class ReadingMarkdown(Markdown):
    """Markdown with `WrappedFence` code blocks."""

    BLOCKS = {**Markdown.BLOCKS, "fence": WrappedFence}
