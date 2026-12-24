"""The manifest: what a provider tells yard-tui about its pipeline.

A manifest is a TOML file. It names the views (a table filled from a command's
JSON output or from a folder of JSON files), the detail shown beside the
selected row, and the actions a key starts. yard-tui knows nothing else about the
provider.
"""

from __future__ import annotations

import difflib
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIRM_LEVELS = ("none", "yes", "typed")
RESERVED_KEYS = set("0123456789") | set("qjr:?/")

KNOWN = {
    "manifest": ("yard-tui", "context", "switch", "views", "actions"),
    "yard-tui": ("title", "cwd", "agent", "agent_in_tmux", "editor"),
    "context": ("command", "stages", "next", "refresh"),
    "switch": ("key", "label", "field", "values", "all"),
    "view": ("key", "title", "source", "columns", "id", "detail", "actions", "refresh", "sort", "summary", "tone", "enter"),
    "source": ("command", "stream", "rows", "glob", "alive"),
    "detail": ("command", "format", "field", "also", "side"),
    "panel": ("key", "label", "command", "format", "field"),
    "action": ("key", "label", "run", "chat", "confirm", "confirm_field", "show", "raw", "follow", "preview", "choose", "goto", "cwd"),
    "goto": ("view", "filter", "empty"),
    "column": ("field", "label", "since", "until"),
}


class ManifestError(ValueError):
    """A manifest yard-tui cannot use; the message names the place and the fix."""


@dataclass(frozen=True)
class Column:
    field: str  # what the cell shows; with `since`, the field holding the start (epoch seconds)
    label: str
    since: bool = False  # the cell is the time since `field`, counted on by yard-tui itself every second
    until: str = ""  # the field holding the end; filled, the time stands still

    @property
    def key(self) -> str:
        """Tells the column apart in the table: a start may be shown both as it is and as the time since."""
        return f"since {self.field}" if self.since else self.field


@dataclass(frozen=True)
class Source:
    """Where a view's rows come from: a command's JSON, a running command's JSON lines, or one JSON file per row."""

    command: tuple[str, ...] = ()
    stream: tuple[str, ...] = ()  # keeps running; each line it prints is the whole document again
    rows: str = ""
    glob: str = ""
    alive: str = ""

    @property
    def kind(self) -> str:
        return "command" if self.command else "stream" if self.stream else "glob"


@dataclass(frozen=True)
class Detail:
    """What a panel shows of the selected row; a detail can have another view on a key and a panel beside it."""

    command: tuple[str, ...] = ()
    format: str = "text"
    field: str = ""  # the row field with the text, live with the row; the command answers for a row without it
    key: str = ""  # of `also` and `side`: the key that turns to it or opens it
    label: str = ""
    also: Detail | None = None
    side: Detail | None = None

    @property
    def keyed(self) -> tuple[Detail, ...]:
        return tuple(d for d in (self.also, self.side) if d)


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    run: tuple[str, ...] = ()
    chat: str = ""
    confirm: str = "none"
    confirm_field: str = ""
    show: str = ""  # "", "text", "markdown" or "outline": the command's output opens in a window instead of the jobs
    raw: tuple[str, ...] = ()  # of an outline: the command that prints the same output as it is
    follow: float = 0.0  # of an outline: how often a live one is read again, in seconds
    preview: tuple[str, ...] = ()  # a command whose output the confirm dialog shows; a non-zero exit refuses the action
    choose: tuple[str, ...] = ()  # a command that prints the options; the picked one fills {choice} and {with}
    goto: str = ""  # the key of the view it opens on the rows `goto_filter` keeps
    goto_filter: str = ""
    goto_empty: str = ""  # what to say when nothing there belongs to the row
    cwd: str = ""  # the folder it runs in, filled from the row; empty: the manifest's

    @property
    def needs_row(self) -> bool:
        """Whether any placeholder is filled from the row."""
        text = " ".join((*self.run, *self.preview, *self.choose, self.chat, self.cwd)).replace("{choice}", "").replace("{with}", "")
        return "{" in text or self.confirm == "typed" or not self.choose

    @property
    def kind(self) -> str:
        return "run" if self.run else "goto" if self.goto else "chat"


@dataclass(frozen=True)
class View:
    key: str
    title: str
    source: Source
    columns: tuple[Column, ...]
    id_field: str
    detail: Detail | None = None
    actions: tuple[Action, ...] = ()
    refresh: float = 0.0
    sort: str = ""
    summary: str = ""  # dotted path to the lines shown above the table: a string or a list of strings
    tone: str = ""  # the row field naming its colour
    enter: str = ""  # the key of the action that Enter starts too


@dataclass(frozen=True)
class Context:
    command: tuple[str, ...]
    stages: str = "stages"
    next: str = "next"
    refresh: float = 0.0


@dataclass(frozen=True)
class Switch:
    """One key that keeps every view to the rows whose `field` has the chosen value; "" stands for all."""

    key: str
    label: str
    field: str
    values: tuple[str, ...]
    all: str = "all"  # the word for no restriction


@dataclass(frozen=True)
class Manifest:
    title: str
    cwd: Path
    agent: tuple[str, ...]
    agent_in_tmux: bool
    views: tuple[View, ...]
    actions: tuple[Action, ...] = ()
    context: Context | None = None
    editor: tuple[str, ...] = ()  # opens {file} at {line}; empty: $VISUAL, $EDITOR, or one that is installed
    path: Path | None = field(default=None, compare=False)
    switch: Switch | None = None


def find_manifest(explicit: str | None, cwd: Path | None = None) -> Path:
    """The manifest to load: the flag, then $YARD_TUI_MANIFEST, then ./yard-tui.toml, then the user's config."""
    cwd = cwd or Path.cwd()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    elif os.environ.get("YARD_TUI_MANIFEST"):
        candidates.append(Path(os.environ["YARD_TUI_MANIFEST"]).expanduser())
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        candidates += [cwd / "yard-tui.toml", config / "yard-tui" / "yard-tui.toml"]
    for path in candidates:
        if path.is_file():
            return path.resolve()
    tried = ", ".join(str(p) for p in candidates)
    raise ManifestError(f"no manifest found (tried {tried}); pass --manifest PATH")


def load_manifest(path: Path) -> Manifest:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(f"{path}: not valid TOML: {error}") from error
    try:
        return parse_manifest(data, base=path.parent, path=path)
    except ManifestError as error:
        raise ManifestError(f"{path}: {error}") from error


def parse_manifest(data: dict, base: Path, path: Path | None = None) -> Manifest:
    _known(data, "manifest", "the manifest")
    head = _table(data.get("yard-tui", {}), "[yard-tui]", "yard-tui")
    title = _str(head.get("title", "yard-tui"), "[yard-tui].title")
    cwd = (base / Path(_str(head.get("cwd", "."), "[yard-tui].cwd")).expanduser()).resolve()
    if not cwd.is_dir():
        raise ManifestError(f"[yard-tui].cwd: {cwd} is not a directory (it is relative to the manifest)")
    agent = _argv(head.get("agent", ["claude"]), "[yard-tui].agent")
    agent_in_tmux = bool(head.get("agent_in_tmux", True))
    editor = _argv(head["editor"], "[yard-tui].editor") if "editor" in head else ()

    context = None
    if "context" in data:
        ctx = _table(data["context"], "[context]", "context")
        context = Context(
            command=_argv(ctx.get("command"), "[context].command"),
            stages=_str(ctx.get("stages", "stages"), "[context].stages"),
            next=_str(ctx.get("next", "next"), "[context].next"),
            refresh=_number(ctx.get("refresh", 0), "[context].refresh"),
        )

    switch = _switch(data["switch"]) if "switch" in data else None

    raw_views = data.get("views", [])
    if not isinstance(raw_views, list) or not raw_views:
        raise ManifestError("the manifest needs at least one [[views]] table")
    views = tuple(_view(v, i) for i, v in enumerate(raw_views))
    _unique([v.key for v in views], "view keys")

    actions = tuple(_action(a, f"[[actions]] #{i + 1}") for i, a in enumerate(data.get("actions", [])))
    for action in actions:
        if action.goto:
            raise ManifestError(f"global action '{action.key}': a jump starts from a row, so it belongs to a view")
        if action.confirm_field or (action.needs_row if action.choose else any("{" in part for part in (*action.run, *action.preview, action.chat, action.cwd))):
            raise ManifestError(f"global action '{action.key}': has no row, so it cannot use {{field}} placeholders")
    _unique([a.key for a in actions], "global action keys")
    if switch and switch.key in {a.key for a in actions}:
        raise ManifestError(f"[switch].key: '{switch.key}' is also a global action key")
    for view in views:
        for action in view.actions:
            if action.goto and action.goto not in {v.key for v in views if v is not view}:
                raise ManifestError(f"view '{view.title}': action '{action.label}'.goto.view: no other view has the key '{action.goto}'")
        panels = {d.key for d in (view.detail.keyed if view.detail else ())}
        clash = ({a.key for a in view.actions} | panels) & {a.key for a in actions}
        if clash:
            raise ManifestError(f"view '{view.title}': action keys {sorted(clash)} are also global action keys")
        if switch and switch.key in {a.key for a in view.actions} | panels:
            raise ManifestError(f"view '{view.title}': the key '{switch.key}' is also the key of the [switch]")

    return Manifest(title, cwd, agent, agent_in_tmux, views, actions, context, editor, path, switch)


def _switch(raw: object) -> Switch:
    s = _table(raw, "[switch]", "switch")
    key = _str(s.get("key"), "[switch].key")
    _action_key(key, "[switch]")
    values = s.get("values")
    if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
        raise ManifestError('[switch].values: list the values to turn to, e.g. ["web", "api"]')
    _unique(values, "[switch].values")
    name = _str(s.get("field"), "[switch].field")
    if not name:
        raise ManifestError("[switch].field: name the row field that holds the value")
    return Switch(key, _str(s.get("label", name), "[switch].label"), name, tuple(values), _str(s.get("all", "all"), "[switch].all"))


def _view(raw: object, index: int) -> View:
    where = f"[[views]] #{index + 1}"
    v = _table(raw, where, "view")
    title = _str(v.get("title"), f"{where}.title")
    where = f"view '{title}'"
    key = _str(v.get("key", str(index + 1)), f"{where}.key")
    if key not in "123456789" or len(key) != 1:
        raise ManifestError(f"{where}.key: must be one digit 1-9, got '{key}'")

    src = _table(v.get("source"), f"{where}.source", "source")
    if sum(kind in src for kind in ("command", "stream", "glob")) != 1:
        raise ManifestError(f"{where}.source: give exactly one of 'command', 'stream' or 'glob'")
    source = Source(
        command=_argv(src["command"], f"{where}.source.command") if "command" in src else (),
        stream=_argv(src["stream"], f"{where}.source.stream") if "stream" in src else (),
        rows=_str(src.get("rows", ""), f"{where}.source.rows"),
        glob=_str(src.get("glob", ""), f"{where}.source.glob"),
        alive=_str(src.get("alive", ""), f"{where}.source.alive"),
    )
    if source.kind == "glob" and not source.glob.strip():
        raise ManifestError(f"{where}.source.glob: give a pattern, e.g. \"runs/*.json\"")

    if source.kind == "stream" and v.get("refresh"):
        raise ManifestError(f"{where}.refresh: a stream reports by itself; leave refresh out")
    if source.kind == "glob" and "summary" in v:
        raise ManifestError(f"{where}.summary: only a 'command' or 'stream' source has a document to read it from")

    raw_columns = v.get("columns")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ManifestError(f"{where}.columns: list the fields to show, e.g. [\"id\", \"status\"]")
    columns = tuple(_column(c, f"{where}.columns") for c in raw_columns)
    id_field = _str(v.get("id", columns[0].field), f"{where}.id")

    detail = None
    if "detail" in v:
        raw_detail = v["detail"]
        if isinstance(raw_detail, list):
            detail = Detail(_argv(raw_detail, f"{where}.detail"))
        else:
            detail = _detail(raw_detail, f"{where}.detail")

    actions = tuple(_action(a, f"{where} action #{i + 1}") for i, a in enumerate(v.get("actions", [])))
    enter = _str(v.get("enter", ""), f"{where}.enter")
    if enter and enter not in {a.key for a in actions}:
        raise ManifestError(f"{where}.enter: no action of the view has the key '{enter}'")
    _unique([a.key for a in actions] + [d.key for d in (detail.keyed if detail else ())], f"{where} action and panel keys")

    return View(
        key=key,
        title=title,
        source=source,
        columns=columns,
        id_field=id_field,
        detail=detail,
        actions=actions,
        refresh=_number(v.get("refresh", 0), f"{where}.refresh"),
        sort=_str(v.get("sort", ""), f"{where}.sort"),
        summary=_str(v.get("summary", ""), f"{where}.summary"),
        tone=_str(v.get("tone", ""), f"{where}.tone"),
        enter=enter,
    )


def _detail(raw: object, where: str, kind: str = "detail") -> Detail:
    d = _table(raw, where, kind)
    fmt = _str(d.get("format", "text"), f"{where}.format")
    if fmt not in ("text", "markdown"):
        raise ManifestError(f"{where}.format: 'text' or 'markdown', got '{fmt}'")
    if "command" not in d and "field" not in d:
        raise ManifestError(f"{where}: give a 'command', a row 'field', or both")
    key = ""
    if kind == "panel":
        key = _str(d.get("key"), f"{where}.key")
        _action_key(key, where)
    return Detail(
        command=_argv(d["command"], f"{where}.command") if "command" in d else (),
        format=fmt,
        field=_str(d.get("field", ""), f"{where}.field"),
        key=key,
        label=_str(d.get("label"), f"{where}.label") if kind == "panel" else "",
        also=_detail(d["also"], f"{where}.also", "panel") if "also" in d else None,
        side=_detail(d["side"], f"{where}.side", "panel") if "side" in d else None,
    )


def _action_key(key: str, where: str) -> None:
    if len(key) != 1 or not key.isprintable() or key.isspace() or key in RESERVED_KEYS:
        raise ManifestError(f"{where}.key: one character, not one of yard-tui's own keys (0-9 q j r : ? /), got '{key}'")


def _action(raw: object, where: str) -> Action:
    a = _table(raw, where, "action")
    key = _str(a.get("key"), f"{where}.key")
    label = _str(a.get("label"), f"{where}.label")
    where = f"action '{label}'"
    _action_key(key, where)
    if sum(kind in a for kind in ("run", "chat", "goto")) != 1:
        raise ManifestError(f"{where}: give exactly one of 'run' (a command), 'chat' (a prompt for the agent) or 'goto' (another view)")
    if "goto" in a and ("confirm" in a or "confirm_field" in a):
        raise ManifestError(f"{where}: only a 'run' or 'chat' action is confirmed")
    if "goto" in a and "cwd" in a:
        raise ManifestError(f"{where}.cwd: a jump runs nothing, so it has no folder")
    goto = _table(a.get("goto", {}), f"{where}.goto", "goto")
    confirm = a.get("confirm", "none")
    if confirm is True:
        confirm = "yes"
    if confirm is False:
        confirm = "none"
    if confirm not in CONFIRM_LEVELS:
        raise ManifestError(f"{where}.confirm: one of {', '.join(CONFIRM_LEVELS)}, got '{confirm}'")
    show = a.get("show", "")
    if show is True:
        show = "text"
    if show is False:
        show = ""
    if show not in ("", "text", "markdown", "outline"):
        raise ManifestError(f"{where}.show: true, 'text', 'markdown' or 'outline', got '{show}'")
    if show != "outline" and ("raw" in a or "follow" in a):
        raise ManifestError(f"{where}: only an outline (show = \"outline\") has 'raw' and 'follow'")
    if show and "run" not in a:
        raise ManifestError(f"{where}.show: only a 'run' action has output to show")
    if "preview" in a and "run" not in a:
        raise ManifestError(f"{where}.preview: only a 'run' action is previewed")
    if "choose" in a and "run" not in a:
        raise ManifestError(f"{where}.choose: only a 'run' action can use what is picked")
    if "choose" in a and (show or "preview" in a or confirm != "none"):
        raise ManifestError(f"{where}.choose: picking is the confirmation; leave confirm, preview and show out")
    if "preview" in a and confirm == "none":
        confirm = "yes"  # a preview is read in the confirm dialog
    return Action(
        key=key,
        label=label,
        show=show,
        raw=_argv(a["raw"], f"{where}.raw") if "raw" in a else (),
        follow=_number(a.get("follow", 0), f"{where}.follow"),
        run=_argv(a["run"], f"{where}.run") if "run" in a else (),
        chat=_str(a.get("chat", ""), f"{where}.chat"),
        confirm=confirm,
        confirm_field=_str(a.get("confirm_field", ""), f"{where}.confirm_field"),
        preview=_argv(a["preview"], f"{where}.preview") if "preview" in a else (),
        choose=_argv(a["choose"], f"{where}.choose") if "choose" in a else (),
        goto=_str(goto.get("view"), f"{where}.goto.view") if "goto" in a else "",
        goto_filter=_goto_filter(goto.get("filter"), f"{where}.goto.filter") if "goto" in a else "",
        goto_empty=_str(goto["empty"], f"{where}.goto.empty") if "empty" in goto else "",
        cwd=_str(a.get("cwd", ""), f"{where}.cwd"),
    )


def _goto_filter(value: object, where: str) -> str:
    text = _str(value, where) if value else ""
    if not text.strip():
        raise ManifestError(f"{where}: say which rows belong to this one, e.g. \"task:={{id}}\"")
    return text


def _column(raw: object, where: str) -> Column:
    if isinstance(raw, str):
        return Column(raw, raw)
    c = _table(raw, where, "column")
    if ("field" in c) == ("since" in c):
        raise ManifestError(f"{where}: give a column exactly one of 'field' or 'since'")
    if "until" in c and "since" not in c:
        raise ManifestError(f"{where}.until: only a 'since' column has an end")
    name = _str(c.get("field", c.get("since")), f"{where}.field")
    return Column(name, _str(c.get("label", name), f"{where}.label"), "since" in c, _str(c.get("until", ""), f"{where}.until"))


def _table(value: object, where: str, kind: str = "") -> dict:
    if not isinstance(value, dict):
        raise ManifestError(f"{where}: expected a table")
    if kind:
        _known(value, kind, where)
    return value


def _known(table: dict, kind: str, where: str) -> None:
    """Refuse a key yard-tui does not know: a typo like `confrim` must not drop a confirm silently."""
    for key in table:
        if key not in KNOWN[kind]:
            close = difflib.get_close_matches(key, KNOWN[kind], n=1)
            hint = f"did you mean '{close[0]}'?" if close else f"known keys: {', '.join(KNOWN[kind])}"
            raise ManifestError(f"{where}: unknown key '{key}' ({hint})")


def _str(value: object, where: str) -> str:
    if not isinstance(value, str) or (value == "" and where.endswith(("title", "key", "label"))):
        raise ManifestError(f"{where}: expected a non-empty string")
    return value


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ManifestError(f"{where}: expected seconds as a number >= 0")
    return float(value)


def _argv(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or not all(isinstance(p, str) for p in value):
        raise ManifestError(f"{where}: expected a command as a list of strings, e.g. [\"tool\", \"list\", \"--json\"]")
    return tuple(value)


def _unique(keys: list[str], what: str) -> None:
    seen: set[str] = set()
    for key in keys:
        if key in seen:
            raise ManifestError(f"{what}: '{key}' is used twice")
        seen.add(key)
