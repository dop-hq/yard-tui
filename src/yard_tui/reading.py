"""Markdown for reading: command output whose long lines stay in view.

Textual's code block keeps each line on one row and scrolls sideways, without a scrollbar that
says so. Logs, JSON and commands have lines longer than any window, so here they wrap.
"""

from __future__ import annotations

import re

from textual.content import Content
from textual.widgets import Markdown
from textual.widgets.markdown import MarkdownFence

PART = 6_000  # characters; a longer text is laid out in parts of about this size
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


FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
TOP_LEVEL = re.compile(r"[^\s\-+*\d>|]|\*\*|-{3}")  # a line that goes on no list, quote or table


def parts(text: str, size: int = PART) -> list[str]:
    """The text cut into parts of about `size` characters, each at a paragraph of its own and never in a code block.

    Laid out at once, a long log holds the app for seconds; part by part, there is time for a key in between.
    """
    found, part, fence, blank = [], "", "", False
    for line in text.splitlines(keepends=True):
        if len(part) >= size and blank and not fence and TOP_LEVEL.match(line):
            found.append(part)
            part = ""
        part += line
        blank = not line.strip()
        if mark := FENCE.match(line):
            if not fence:
                fence = mark[1]
            elif mark[1].startswith(fence) and line.strip() == mark[1]:
                fence = ""
    return [*found, part]
