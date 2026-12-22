"""A window over a long output, put in order by the provider: sections that fold, entries under them, the reds one key apart.

The command prints one JSON document:

    {"title", "note", "live", "sections": [{"id", "title", "note", "tone", "open", "entries": [
        {"id", "title", "note", "tone", "open", "red", "lines": [...], "copy", "file", "line"}]}]}
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, RichLog, Static, Tree
from textual.widgets.tree import TreeNode

from .panels import styled


def head_of(part: dict) -> Text:
    """A section's or an entry's line: its title, and a note behind it."""
    tone = part.get("tone")
    text = styled({"text": part.get("title", ""), "tone": tone})
    if part.get("note"):
        text.append("   ")
        text.append_text(styled({"text": part["note"], "tone": "dim"}) if isinstance(part["note"], str) else styled(part["note"]))
    return text


class OutlineTree(Tree[dict]):
    """The document as a tree; a new version of it keeps what the reader folded and where they are."""

    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.show_root = False
        self.guide_depth = 3
        self.folds: dict[str, bool] = {}  # what the reader folded or opened, by path

    def build(self, document: dict) -> None:
        at = self.cursor_node.data["path"] if self.cursor_node and self.cursor_node.data else None
        last = at is not None and self.cursor_line >= self.last_line
        scroll = self.scroll_offset
        self.clear()
        for i, section in enumerate(document.get("sections") or []):
            self.grow(self.root, section, f"{section.get('id', i)}", section.get("entries") or [])
        self.root.expand()

        def back_in_place() -> None:
            node = None if last and document.get("live") else self.find(at) if at else None
            if node is not None:
                self.move_cursor(node)
                self.scroll_to(y=scroll.y, animate=False)
            elif at is None and (red := next(self.reds(), None)) is not None:
                self.go_to(red)
            elif at is None or last:  # the end, and it runs along there
                self.move_cursor_to_line(self.last_line)

        self.call_after_refresh(back_in_place)

    def grow(self, parent: TreeNode[dict], part: dict, path: str, below: list[dict]) -> None:
        lines = part.get("lines") or []
        leaf = not below and not lines
        data = {**part, "path": path}
        opened = self.folds.get(path, bool(part.get("open")))
        node = parent.add(head_of(part), data=data, expand=opened and not leaf, allow_expand=not leaf)
        for i, entry in enumerate(below):
            self.grow(node, entry, f"{path}/{entry.get('id', i)}", [])
        for i, line in enumerate(lines):
            node.add_leaf(styled(line), data={**{k: part[k] for k in ("copy", "file", "line") if k in part}, "path": f"{path}/line-{i}"})

    def nodes(self, below: TreeNode[dict] | None = None):
        for child in (below or self.root).children:
            yield child
            yield from self.nodes(child)

    def reds(self):
        return (node for node in self.nodes() if node.data and node.data.get("red"))

    def find(self, path: str) -> TreeNode[dict] | None:
        return next((node for node in self.nodes() if node.data and node.data["path"] == path), None)

    def go_to(self, node: TreeNode[dict]) -> None:
        """Moves to a node, opening what it is folded into, and the node itself."""
        above = node.parent
        while above is not None and above is not self.root:
            above.expand()
            above = above.parent
        if node.allow_expand:
            node.expand()

        def move() -> None:
            self.move_cursor(node)
            self.scroll_to_line(max(0, node.line), animate=False)

        self.call_after_refresh(move)

    def next_of(self, matches) -> TreeNode[dict] | None:
        """The first matching node behind the cursor, else the first at all."""
        nodes = list(self.nodes())
        here = nodes.index(self.cursor_node) if self.cursor_node in nodes else -1
        turned = nodes[here + 1 :] + nodes[: here + 1]
        return next((node for node in turned if matches(node)), None)

    @on(Tree.NodeExpanded)
    @on(Tree.NodeCollapsed)
    def folded(self, event: Tree.NodeExpanded[dict] | Tree.NodeCollapsed[dict]) -> None:
        if event.node.data:
            self.folds[event.node.data["path"]] = event.node.is_expanded


class OutlineScreen(ModalScreen[None]):
    """The ordered output; `n` next red, `/` search, `e` editor, `y` copy, `r` the raw output, Esc closes it."""

    BINDINGS = [
        Binding("escape", "back", "Close"),
        Binding("q", "close", "Close"),
        Binding("n", "next_red", "Next red"),
        Binding("slash", "search", "Search"),
        Binding("e", "edit", "Editor"),
        Binding("y", "copy", "Copy"),
        Binding("r", "raw", "Raw"),
    ]

    def __init__(
        self,
        document: dict,
        again: Callable[[], Awaitable[dict | None]],
        raw: Callable[[], Awaitable[str]] | None,
        follow: float,
    ) -> None:
        super().__init__()
        self.document, self.again, self.raw, self.follow = document, again, raw, follow
        self.asking = False

    def compose(self) -> ComposeResult:
        with Vertical(id="outline"):
            yield Static(id="outline-title")
            yield OutlineTree(id="outline-tree")
            yield RichLog(id="outline-raw", markup=False, wrap=True)
            yield Input(placeholder="search; Enter goes to the next hit", id="outline-search")
            keys = [("n", "next red"), ("/", "search"), ("⏎", "fold"), ("e", "editor"), ("y", "copy"), *([("r", "raw")] if self.raw else []), ("Esc", "close")]
            yield Label(Text("   ").join(Text.assemble((key, "bold"), f" {label}") for key, label in keys))

    def on_mount(self) -> None:
        self.take(self.document)
        self.tree_widget.focus()
        if self.follow:
            self.set_interval(self.follow, self.ask_again)

    @property
    def tree_widget(self) -> OutlineTree:
        return self.query_one(OutlineTree)

    def take(self, document: dict) -> None:
        self.document = document
        title = Text(str(document.get("title", "")), style="bold")
        if document.get("note"):
            title.append("   ")
            title.append_text(styled(document["note"]))
        self.query_one("#outline-title", Static).update(title)
        self.tree_widget.build(document)

    async def ask_again(self) -> None:
        if self.asking or not self.document.get("live"):
            return
        self.asking = True
        try:
            document = await self.again()
        finally:
            self.asking = False
        if document is not None and document != self.document and self.is_mounted:
            self.take(document)

    def action_next_red(self) -> None:
        node = self.tree_widget.next_of(lambda n: n.data and n.data.get("red"))
        if node is None:
            self.notify("nothing red")
        else:
            self.tree_widget.go_to(node)

    def action_search(self) -> None:
        box = self.query_one("#outline-search", Input)
        box.add_class("open")
        box.focus()

    @on(Input.Submitted, "#outline-search")
    def searched(self, event: Input.Submitted) -> None:
        event.stop()
        words = event.value.casefold()
        if not words:
            self.leave_search()
            return
        node = self.tree_widget.next_of(lambda n: words in str(n.label).casefold())
        if node is None:
            self.notify(f"no hit for '{event.value}'", severity="warning", markup=False)
        else:
            self.tree_widget.go_to(node)

    def leave_search(self) -> None:
        self.query_one("#outline-search").remove_class("open")
        self.tree_widget.focus()

    def marked(self, key: str) -> object:
        node = self.tree_widget.cursor_node
        return node.data.get(key) if node is not None and node.data else None

    def action_edit(self) -> None:
        file, line = self.marked("file"), self.marked("line")
        if file:
            self.app.open_editor(str(file), line if isinstance(line, int) else 1)
        else:
            self.notify("no file here", severity="warning")

    def action_copy(self) -> None:
        node = self.tree_widget.cursor_node
        text = self.marked("copy") or (str(node.label) if node is not None else "")
        if text:
            self.app.copy_out(str(text))
            self.notify("copied")

    async def action_raw(self) -> None:
        log = self.query_one("#outline-raw", RichLog)
        if self.has_class("raw"):
            self.remove_class("raw")
            self.tree_widget.focus()
        elif self.raw is not None:
            self.add_class("raw")
            log.focus()
            text = await self.raw()
            log.clear()
            log.write(Text.from_ansi(text))

    async def action_back(self) -> None:
        """Esc leaves the search first, then the raw output, then the window."""
        if self.query_one("#outline-search").has_class("open"):
            self.leave_search()
        elif self.has_class("raw"):
            await self.action_raw()
        else:
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
