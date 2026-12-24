"""The row filter behind `/`: which of a view's rows a query keeps.

A query is words, all of which a row must match (case ignored):

- `text` matches when any shown column's cell contains it;
- `column:text` matches when that column's cell contains it; `column` is a
  column's field or label (spaces left out), else the start of one, so
  `st:rot` reaches `state`; a `column` that names no column makes the word
  plain text;
- `field:=text` matches when the whole value of that field is it, also of a row field no
  column shows: `task:=T-1` leaves `T-12` out;
- a leading `!` turns a word round: `!kind:light` keeps the rows that are not;
- quotes keep spaces inside a word: `route:"lokal (nie)"`.
"""

from __future__ import annotations

import shlex
from collections.abc import Callable
from dataclasses import dataclass

from .manifest import Column


@dataclass(frozen=True)
class Term:
    """One word of a query: its text, the columns it looks in, and whether it is turned round."""

    text: str
    fields: tuple[str, ...]
    negated: bool
    whole: bool = False  # the value is the text, not only holds it


def _squash(name: str) -> str:
    return "".join(name.lower().split())


def _words(query: str) -> list[str]:
    try:
        return shlex.split(query)
    except ValueError:  # an open quote while typing
        return query.replace('"', "").replace("'", "").split()


def _columns_named(name: str, columns: list[Column]) -> tuple[str, ...]:
    """The fields a `name:` reaches: the columns it names, else those it starts."""
    key = _squash(name)
    names = [(c.field, _squash(c.field), _squash(c.label)) for c in columns]
    exact = tuple(field for field, f, label in names if key in (f, label))
    return exact or tuple(field for field, f, label in names if f.startswith(key) or label.startswith(key))


def parse_query(query: str, columns: list[Column]) -> list[Term]:
    """The terms of a query over a view's columns; an empty query has none and keeps every row."""
    every = tuple(c.field for c in columns)
    terms = []
    for word in _words(query):
        negated = word.startswith("!")
        word = word.removeprefix("!")
        name, sep, text = word.partition(":")
        fields = _columns_named(name, columns) if sep and name else ()
        whole = bool(sep and name and text.startswith("="))
        if whole:
            fields, text = fields or (name,), text.removeprefix("=")
        elif not fields:
            fields, text = every, word
        if text:
            terms.append(Term(text.lower(), fields, negated, whole))
    return terms


def row_matches(terms: list[Term], cell_of: Callable[[str], str]) -> bool:
    """Whether a row matches every term; `cell_of(field)` is its cell as the table shows it."""

    def holds(term: Term, value: str) -> bool:
        return value == term.text if term.whole else term.text in value

    return all(any(holds(term, cell_of(f).lower()) for f in term.fields) != term.negated for term in terms)
