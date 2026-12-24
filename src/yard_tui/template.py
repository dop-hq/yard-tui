"""Filling `{field}` placeholders from the selected row.

Commands are argv lists and stay argv lists: a value is put into one argv
element and is never parsed by a shell, so a value with spaces, quotes or `;`
stays one argument. `{{` and `}}` give a literal brace.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping, Sequence

_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_.]*)\}")


class TemplateError(KeyError):
    """A placeholder names a field the row does not have."""

    def __str__(self) -> str:  # KeyError quotes its message otherwise
        return str(self.args[0])


def fill_text(text: str, row: Mapping[str, object], quoted: bool = False) -> str:
    """`quoted` keeps a value with spaces one word of a filter."""

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        name = match.group(1)
        value = lookup(row, name)
        if value is None:
            raise TemplateError(f"the row has no field '{name}'")
        filled = value if isinstance(value, str) else str(value)
        return shlex.quote(filled) if quoted else filled

    return _PLACEHOLDER.sub(replace, text)


def fill_argv(argv: Sequence[str], row: Mapping[str, object]) -> list[str]:
    return [fill_text(part, row) for part in argv]


def lookup(row: Mapping[str, object], dotted: str) -> object | None:
    """A field by dotted path (`a.b.c`); None when any step is missing."""
    value: object = row
    for step in dotted.split("."):
        if isinstance(value, Mapping) and step in value:
            value = value[step]
        elif isinstance(value, list) and step.isdigit() and int(step) < len(value):
            value = value[int(step)]
        else:
            return None
    return value


def show_argv(argv: Sequence[str]) -> str:
    """The command as a person would type it, for the confirm line and the job log."""
    return shlex.join(argv)
