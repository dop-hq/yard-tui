"""The yard-tui terminal app.

Everything a provider or a manifest supplies (labels, titles, row values,
command output) is shown as plain text, never parsed as markup: a `[` in a
task title must neither vanish nor crash the console.
"""

from __future__ import annotations

import asyncio
import re
import json
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.content import Content
from textual.markup import escape
from textual.message import Message
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import DataTable, Footer, Input, Label, OptionList, RichLog, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from . import agent
from .filter import parse_query, row_matches
from .manifest import Action, Column, Manifest, View
from .outline import OutlineScreen
from .panels import TONES, DETAIL_TIMEOUT, DetailPanel
from .prefs import keep_side, keep_switch, side_open, switched_to
from .reading import ReadingMarkdown, parts
from .runner import Job, Jobs
from .sources import SourceError, kill, load_document, pick_rows, run_json, stream_json
from .template import TemplateError, fill_argv, fill_text, lookup, show_argv

STAGE_MARKS = {"done": "✓", "active": "●", "failed": "✗", "todo": "·", "skipped": "–"}
TICK = 0.5  # how often the job line and the job list catch up with running jobs
STREAM_AGAIN = (1.0, 2.0, 5.0, 10.0)  # how long a stream that ended waits before each new start


def cell(value: object) -> str:
    if value is None or value == "":
        return "–"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(cell(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def elapsed(seconds: float) -> str:
    """1:05, 29:13, 1:14:05."""
    whole = max(0, int(seconds))
    hours, minutes = whole // 3600, whole // 60 % 60
    return f"{hours}:{minutes:02}:{whole % 60:02}" if hours else f"{minutes}:{whole % 60:02}"


def seconds_since(column: Column, row: dict, now: float) -> float | None:
    """How long a `since` column's time runs or ran; None without a start."""
    start, end = lookup(row, column.field), lookup(row, column.until) if column.until else None
    if isinstance(start, bool) or not isinstance(start, (int, float)):
        return None
    return (end if isinstance(end, (int, float)) and not isinstance(end, bool) else now) - start


def column_text(column: Column, row: dict, now: float) -> str:
    if not column.since:
        return cell(lookup(row, column.field))
    seconds = seconds_since(column, row, now)
    return cell(None) if seconds is None else elapsed(seconds)


LEADING_NUMBER = re.compile(r"^[~#↑↓≈]?\s*(-?\d+(?:[.,]\d+)?)(?![\d:])")


def sort_key(value: object) -> tuple:
    """Numbers before text, numbers by value: 2 before 10."""
    if isinstance(value, bool):
        return (1, str(value))
    if isinstance(value, (int, float)):
        return (0, value)
    if isinstance(value, str):
        try:
            return (0, float(value))
        except ValueError:
            pass
        # a number in front of a unit or mark sorts by the number: "100 MB" after "20 MB", "#401 offen", "~8 min"
        lead = LEADING_NUMBER.match(value)
        if lead:
            return (0, float(lead.group(1)), value)
        return (1, value.casefold())
    return (2, cell(value))


def render_stages(stages: list[dict]) -> Text:
    text = Text()
    for i, stage in enumerate(stages):
        if i:
            text.append(" ─ ", style="dim")
        state = str(stage.get("state", "todo"))
        name = str(stage.get("name", "?"))
        mark = STAGE_MARKS.get(state, "·")
        if state == "active":
            text.append(f"[ {name} {mark} ]", style="bold reverse")
        elif state == "failed":
            text.append(f"{name} {mark}", style="bold red")
        elif state == "done":
            text.append(f"{name} {mark}", style="green")
        else:
            text.append(f"{name} {mark}", style="dim")
    return text


def key_line(pairs: list[tuple[str, str]]) -> Text:
    text = Text()
    for i, (key, label) in enumerate(pairs):
        if i:
            text.append("  ")
        text.append(key, style="bold")
        text.append(f" {label}")
    return text


def action_pairs(view: View) -> list[tuple[str, str]]:
    """The keys of a view's actions with their labels; Enter stands with the key it repeats."""
    return [(f"Enter/{a.key}" if a.key == view.enter else a.key, a.label) for a in view.actions]


@dataclass(frozen=True)
class Jump:
    """The way a `goto` action took, for as long as the reader stays on what it showed."""

    key: str  # the action's key, which leads back
    origin: str  # the view it started from
    target: str
    query: str  # the filter it set there
    before: str  # the target's filter before the jump


class RowTable(DataTable):
    """A view's table. Enter on a row is a message of its own: a click selects a row too, and only moves there."""

    class Entered(Message):
        pass

    def action_select_cursor(self) -> None:
        self.post_message(self.Entered())


class Stepper(Static):
    """The provider's pipeline stages, from [context]."""


class ConfirmScreen(ModalScreen[bool]):
    """Shows the real command before it runs, and a preview's output above it; `typed` asks for the row's id to be typed."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, label: str, command: str, expect: str = "", verb: str = "runs", preview: str = "") -> None:
        super().__init__()
        self.label, self.command, self.expect, self.verb, self.preview = label, command, expect, verb, preview

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm"):
            yield Label(Text(self.label, style="bold"))
            if self.preview:
                with VerticalScroll(id="confirm-preview"):
                    yield Static(Text(self.preview))
            yield Static(Text(f"{self.verb}: {self.command}"), id="confirm-command")
            if self.expect:
                yield Label(Text(f"Type '{self.expect}' and press Enter to go ahead, Esc to cancel."))
                yield Input(placeholder=self.expect, id="confirm-input")
            else:
                yield Label(key_line([("y", "yes"), ("n", "no")]))

    def on_key(self, event) -> None:
        if self.expect or event.key not in ("y", "n"):
            return
        event.stop()
        self.dismiss(event.key == "y")

    @on(Input.Submitted, "#confirm-input")
    def submitted(self, event: Input.Submitted) -> None:
        if event.value == self.expect:
            self.dismiss(True)
        else:
            self.query_one(Input).value = ""
            self.notify(f"Not done: that is not '{self.expect}'.", severity="warning", markup=False)

    def action_cancel(self) -> None:
        self.dismiss(False)


class ChooseScreen(ModalScreen[dict | None]):
    """A `choose` action's options under the head, the current one marked; ← → turns the second choice."""

    BINDINGS = [
        Binding("escape,q", "cancel", "Cancel"),
        Binding("left", "turn(-1)", "Before"),
        Binding("right", "turn(1)", "Next"),
    ]

    def __init__(self, label: str, options: list[dict], with_label: str, with_options: list[dict]) -> None:
        super().__init__()
        self.label, self.options, self.with_label, self.with_options = label, options, with_label, with_options
        self.turned = next((i for i, o in enumerate(with_options) if o.get("current")), 0)

    def compose(self) -> ComposeResult:
        width = max(len(cell(o.get("label", o["id"]))) for o in self.options)
        with Vertical(id="choose"):
            yield Label(Text(self.label, style="bold"))
            lines = []
            for option in self.options:
                text = Text("● " if option.get("current") else "  ", style="bold" if option.get("current") else "")
                text.append(f"{cell(option.get('label', option['id'])):<{width}}")
                if option.get("detail"):
                    text.append(f"   {option['detail']}", style="dim")
                lines.append(Option(text))
            yield OptionList(*lines, id="choose-options")
            if self.with_options:
                yield Static(self.with_line(), id="choose-with")
            yield Label(key_line([("Enter", "ok"), ("Esc", "cancel")]))

    def on_mount(self) -> None:
        options = self.query_one(OptionList)
        options.highlighted = next((i for i, o in enumerate(self.options) if o.get("current")), 0)
        options.focus()

    def with_line(self) -> Text:
        option = self.with_options[self.turned]
        text = Text(f"{self.with_label}  ")
        text.append(f"‹ {cell(option.get('label', option['id']))} ›", style="bold")
        text.append("  ← →", style="dim")
        return text

    def action_turn(self, by: int) -> None:
        if self.with_options:
            self.turned = (self.turned + by) % len(self.with_options)
            self.query_one("#choose-with", Static).update(self.with_line())

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        turned = self.with_options[self.turned] if self.with_options else {}
        self.dismiss({"choice": self.options[event.option_index], "with": turned})

    def action_cancel(self) -> None:
        self.dismiss(None)


class ShowScreen(ModalScreen[None]):
    """A `show` action's output in a window over the view; Esc or q closes it."""

    BINDINGS = [Binding("escape,q", "close", "Close")]

    def __init__(self, label: str, text: str, markdown: bool = False) -> None:
        super().__init__()
        self.label, self.text, self.markdown = label, text, markdown

    def compose(self) -> ComposeResult:
        with Vertical(id="show"):
            yield Label(Text(self.label, style="bold"))
            with VerticalScroll(id="show-body"):
                if not self.markdown:
                    yield Static(Text(self.text))
            yield Label(Text("Esc closes this.", style="dim"))

    def on_mount(self) -> None:
        if self.markdown:
            self.lay_out()

    @work
    async def lay_out(self) -> None:
        body = self.query_one("#show-body")
        for part in parts(self.text):
            await body.mount(ReadingMarkdown(part))
            await asyncio.sleep(0.01)  # time for a key

    def action_close(self) -> None:
        self.dismiss(None)


class WaitScreen(ModalScreen[None]):
    """Stands where a command's output will be while the command runs, so that a key has its answer at once.

    Esc closes it. The command then ends by itself and its output is not shown; it may be one that changes something.
    """

    BINDINGS = [Binding("escape,q", "close", "Close")]

    def __init__(self, label: str) -> None:
        super().__init__()
        self.label = label
        self.output: Screen | None = None
        self.over = False

    def compose(self) -> ComposeResult:
        with Vertical(id="show"):
            yield Label(Text(self.label, style="bold"))
            with VerticalScroll(id="show-body"):
                yield Static(Text("Loading …", style="dim"))
            yield Label(Text("Esc closes this.", style="dim"))

    @property
    def closed(self) -> bool:
        return self not in self.app.screen_stack

    def give_way(self, output: Screen | None = None) -> None:
        """The output, if there is one, takes this place; under another window (the command palette) only once that is closed."""
        self.output, self.over = output, True
        if self.app.screen is self:
            self.on_screen_resume()

    def on_screen_resume(self) -> None:
        if not self.over:
            return
        self.over = False  # its own opening may still be told to it afterwards
        if self.output is not None:
            self.app.switch_screen(self.output)
        else:
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class KeysScreen(ModalScreen[None]):
    """Every key that works on the current view."""

    BINDINGS = [Binding("escape,question_mark,q", "dismiss_keys", "Close")]

    def __init__(self, sections: list[tuple[str, list[tuple[str, str]]]]) -> None:
        super().__init__()
        self.sections = sections

    def compose(self) -> ComposeResult:
        text = Text()
        for title, pairs in self.sections:
            if not pairs:
                continue
            text.append(f"{title}\n", style="bold underline")
            for key, label in pairs:
                text.append(f"  {key:<8}", style="bold")
                text.append(f"{label}\n")
            text.append("\n")
        text.append("Esc closes this.", style="dim")
        with VerticalScroll(id="keys"):
            yield Static(text)

    def action_dismiss_keys(self) -> None:
        self.dismiss(None)


class JobsScreen(Screen):
    """Every job yard-tui started in this session, with its output."""

    BINDINGS = [
        Binding("escape,j", "app.pop_screen", "Back"),
        Binding("x", "stop", "Stop job"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.ready = False
        self.shown: tuple[int, int] | None = None  # (job number, lines written)

    def compose(self) -> ComposeResult:
        yield Static(Text("Jobs", style="bold"), classes="title")
        with Vertical():
            yield DataTable(id="jobs", cursor_type="row", zebra_stripes=True)
            yield RichLog(id="job-output", wrap=True, markup=False, auto_scroll=True)
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#jobs", DataTable)
        for label in ("#", "Job", "State", "Seconds"):
            table.add_column(label, key=label)
        self.ready = True
        self.tick()
        table.focus()

    def tick(self) -> None:
        """Catch up with the jobs: new rows, changed states, new output lines. Cheap when nothing changed."""
        if not self.ready or not self.query("#jobs"):  # not there yet, or closing
            return
        table = self.query_one("#jobs", DataTable)
        known = {row.value for row in table.rows}
        on_newest = self.selected_job() is None or self.selected_job().number == max((int(k) for k in known), default=0)
        for job in self.app.jobs.all:
            key = str(job.number)
            values = (Text(key), Text(job.label), Text(job.state), Text(f"{job.seconds:.0f}"))
            if key not in known:
                table.add_row(*values, key=key)
                if on_newest:  # follow new jobs, unless the reader is on an older one
                    table.move_cursor(row=table.get_row_index(key))
            else:
                table.update_cell(key, "State", values[2], update_width=True)
                table.update_cell(key, "Seconds", values[3], update_width=True)
        self.write_output()

    def selected_job(self) -> Job | None:
        table = self.query_one("#jobs", DataTable)
        if table.row_count == 0:
            return None
        key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        return next((j for j in self.app.jobs.all if str(j.number) == key), None)

    @on(DataTable.RowHighlighted, "#jobs")
    def write_output(self) -> None:
        log = self.query_one("#job-output", RichLog)
        job = self.selected_job()
        if job is None:
            return
        if self.shown is None or self.shown[0] != job.number:
            log.clear()
            self.shown = (job.number, 0)
        lines = len(job.output)
        if lines > self.shown[1]:
            log.write("\n".join(job.output[self.shown[1] : lines]))
            self.shown = (job.number, lines)

    def action_stop(self) -> None:
        job = self.selected_job()
        if job and job.stop():
            self.notify(f"Asked job {job.number} to stop.", markup=False)


class ViewPane(TabPane):
    """One manifest view: the table, the selected row's detail, the view's action keys."""

    def __init__(self, view: View) -> None:
        super().__init__(Content(f"{view.key} {view.title}"), id=f"view-{view.key}")
        self.view = view
        self.source_rows: list[dict] = []
        self.source_summary: list[object] = []  # its lines; one that is a table may name the switch's field
        self.shown_rows: list[dict] = []  # the filter's pick of source_rows, in the table's order
        self.on_also = False  # whether the detail shows its other view
        self.detail_of: object = None  # id of the row the detail was last opened on
        self.query_text = ""
        self.sort_by: tuple[str, bool] | None = None  # (column key, descending) from a click on a column head

    def compose(self) -> ComposeResult:
        if self.view.summary:
            yield Static("", classes="summary")
        yield Static("", classes="status")
        yield Input(placeholder="filter: text  column:text  !text", classes="filter")
        # The detail sits under the table, full width, so a terminal selection of its lines copies them whole.
        with Vertical():
            yield RowTable(cursor_type="row", zebra_stripes=True)
            detail, cwd = self.view.detail, self.app.manifest.cwd
            with Horizontal(classes="below"):
                yield DetailPanel(detail, cwd, classes="detail")
                if detail and detail.side:
                    side = DetailPanel(detail.side, cwd, classes="side")
                    side.border_title = f"{detail.side.label}  {detail.side.key}"
                    side.display = side_open(self.app.manifest.path, self.view.key)
                    yield side
        yield Static(self.hints(), classes="hints")

    def hints(self) -> Text:
        pairs = action_pairs(self.view)
        for panel in self.view.detail.keyed if self.view.detail else ():
            pairs.append((panel.key, panel.label))
        return key_line(pairs) if pairs else Text("no actions", style="dim")

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        for column in self.view.columns:
            table.add_column(Text(column.label), key=column.key)
        if self.view.refresh:
            self.set_interval(self.view.refresh, self.refresh_if_shown)
        if any(column.since for column in self.view.columns):
            self.set_interval(1.0, self.count_on)

    def refresh_if_shown(self) -> None:
        if self.app.active_view() is self and self.app.screen is self.app.screen_stack[0]:
            self.reload()

    def table(self) -> DataTable | None:
        """The view's table; None once the app is closing and a worker wakes after it went."""
        tables = self.query(DataTable)
        return tables.first() if tables else None

    @property
    def filtering(self) -> bool:
        return bool(self.query_text.strip())

    @property
    def selected(self) -> dict | None:
        table = self.table()
        if table is None or table.row_count == 0:
            return None
        return self.shown_rows[table.cursor_row] if table.cursor_row < len(self.shown_rows) else None

    def start(self) -> None:
        """The first load; a stream then stays open for as long as yard-tui runs."""
        if self.view.source.kind == "stream":
            self.follow()
        else:
            self.reload()

    def reload(self, force_detail: bool = False) -> None:
        if self.view.source.kind != "stream":
            self.load(force_detail)
        elif force_detail:  # the rows are always the latest; only the detail can be asked again
            self.load_details()

    @work(exclusive=True, group="load")
    async def load(self, force_detail: bool) -> None:
        await self.fetch(force_detail)

    async def fetch(self, force_detail: bool = False) -> None:
        """Reads the source once and shows its rows, or why it cannot; a stream's rows are always the latest."""
        if self.view.source.kind == "stream":
            return
        try:
            data, rows = await load_document(self.view.source, self.app.manifest.cwd)
        except SourceError as error:
            self.show_error(error)
            return
        self.take(data, rows, force_detail)

    @work(exclusive=True, group="load")
    async def follow(self) -> None:
        """Shows each document the stream prints; one that ends is started again, the last rows stay meanwhile."""
        source, failures = self.view.source, 0
        while True:
            try:
                async for data in stream_json(source.stream, self.app.manifest.cwd):
                    self.take(data, pick_rows(data, source.rows))
                    failures = 0
            except SourceError as error:
                self.show_error(error)
            await asyncio.sleep(STREAM_AGAIN[min(failures, len(STREAM_AGAIN) - 1)])
            failures += 1

    def show_error(self, error: SourceError) -> None:
        for status in self.query(".status").results(Static):
            status.update(Text(f"✗ {error}", style="red"))

    def take(self, data: object, rows: list[dict], force_detail: bool = False) -> None:
        if self.view.summary:
            said = lookup(data, self.view.summary) if isinstance(data, dict) else None
            self.source_summary = said if isinstance(said, list) else [said] if said else []
            self.show_summary()
        if self.view.sort:
            field, reverse = self.view.sort.removeprefix("-"), self.view.sort.startswith("-")
            rows.sort(key=lambda r: sort_key(lookup(r, field)), reverse=reverse)
        self.source_rows = rows
        if self.table() is not None:
            self.show_rows(force_detail)

    def show_summary(self) -> None:
        lines = [cell(line.get("text")) if isinstance(line, dict) else str(line) for line in self.source_summary if self.app.switched_in(line)]
        for summary in self.query(".summary").results(Static):
            summary.update(Text("\n".join(lines)))

    def switched(self) -> list[dict]:
        """The rows the switch leaves; every row without one."""
        return [row for row in self.source_rows if self.app.switched_in(row)]

    def matching(self, query: str) -> list[dict]:
        terms = parse_query(query, self.view.columns)
        return [row for row in self.switched() if row_matches(terms, lambda field, row=row: cell(lookup(row, field)))]

    def kept(self) -> list[dict]:
        rows = self.matching(self.query_text)
        if self.sort_by is None:
            return rows
        key, descending = self.sort_by
        column = next(c for c in self.view.columns if c.key == key)
        now = time.time()

        def value(row: dict) -> object:
            return seconds_since(column, row, now) if column.since else lookup(row, column.field)

        # empty cells stay at the bottom either way
        filled = [r for r in rows if cell(value(r)) not in ("", "–", "-")]
        empty = [r for r in rows if cell(value(r)) in ("", "–", "-")]
        return sorted(filled, key=lambda r: sort_key(value(r)), reverse=descending) + empty

    @on(DataTable.HeaderSelected)
    def sort_by_column(self, event: DataTable.HeaderSelected) -> None:
        """A click on a column head sorts by it, a second one turns the order round, a third gives the source's order back."""
        event.stop()
        field = event.column_key.value
        if self.sort_by is None or self.sort_by[0] != field:
            self.sort_by = (field, False)
        elif not self.sort_by[1]:
            self.sort_by = (field, True)
        else:
            self.sort_by = None
        table = self.query_one(DataTable)
        for column in self.view.columns:
            mark = ""
            if self.sort_by and self.sort_by[0] == column.key:
                mark = " ▼" if self.sort_by[1] else " ▲"
            table.columns[column.key].label = Text(column.label + mark)
        table.refresh()
        self.show_rows()

    def show_rows(self, force_detail: bool = False) -> None:
        """Puts the filter's rows into the table, keeping the reader's place; `force_detail` runs the detail again."""
        rows = self.kept()
        status = self.query_one(".status", Static)
        table = self.query_one(DataTable)
        ids = [cell(lookup(row, self.view.id_field)) for row in rows]
        now = time.time()
        same_rows = table.row_count == len(rows) and ids == [cell(lookup(row, self.view.id_field)) for row in self.shown_rows]
        before = self.selected
        keep = cell(lookup(before, self.view.id_field)) if before else None
        old_rows = self.shown_rows
        self.shown_rows = rows
        if same_rows:
            # The same rows in the same order, as on most timer refreshes: change the cells in place,
            # so the cursor and the scroll (sideways too) stay where the reader left them. Only a cell
            # whose text moved is written: each write measures the column and repaints the table.
            for index, (old, row) in enumerate(zip(old_rows, rows, strict=True)):
                repaint = self.tone(row) != self.tone(old)
                for column in self.view.columns:
                    text = column_text(column, row, now)
                    if repaint or text != str(table.get_cell(str(index), column.key)):
                        table.update_cell(str(index), column.key, Text(text, style=self.tone(row)), update_width=True)
        else:
            scroll_x, scroll_y = table.scroll_x, table.scroll_y
            table.clear()  # scrolls home
            for index, row in enumerate(rows):
                table.add_row(*(Text(column_text(c, row, now), style=self.tone(row)) for c in self.view.columns), key=str(index))
            if keep is not None and keep in ids:
                table.move_cursor(row=ids.index(keep), scroll=False)

            def back_in_place() -> None:
                table.scroll_to(x=scroll_x, y=scroll_y, animate=False)
                if table.size.height:  # behind another view it has none, and any row would count as out of view
                    table.move_cursor(row=table.cursor_row, animate=False)  # scrolls only if the row left the view

            self.call_after_refresh(back_in_place)
        kept_by = [self.app.switch_word] if len(self.switched()) < len(self.source_rows) else []
        kept_by += [f"filter: {self.query_text}"] if self.filtering else []
        count = f"{len(rows)} of {len(self.source_rows)} rows" if kept_by else f"{len(rows)} rows"
        status.update(Text(" · ".join([count, *kept_by]), style="dim"))
        if not rows:
            for panel in self.panels():
                panel.load(None)
        elif same_rows and (force_detail or self.selected != before):
            # No highlight fires. The detail command runs again only when the selected row moved on (its
            # log tail with it) or on `r`: a timer tick over an unchanged row starts no process.
            if force_detail:
                self.load_details()
            else:
                for panel in self.panels():
                    panel.follow(self.selected)

    def tone(self, row: dict) -> str:
        return TONES.get(str(lookup(row, self.view.tone)), "") if self.view.tone else ""

    def count_on(self) -> None:
        """Lets the running times count on between two reports of the source."""
        table = self.table()
        if table is None or self.app.active_view() is not self:
            return
        now = time.time()
        for index, row in enumerate(self.shown_rows[: table.row_count]):
            for column in self.view.columns:
                if column.since and not (column.until and lookup(row, column.until)):
                    text = column_text(column, row, now)
                    if text != str(table.get_cell(str(index), column.key)):
                        table.update_cell(str(index), column.key, Text(text, style=self.tone(row)), update_width=True)

    def panels(self) -> list[DetailPanel]:
        """The detail, and the panel beside it while it is open."""
        return [panel for panel in self.query(DetailPanel) if panel.has_class("detail") or panel.display]

    def load_details(self) -> None:
        for panel in self.panels():
            panel.load(self.selected)

    def press_panel_key(self, key: str) -> bool:
        """Turns the detail to its other view and back, or opens and closes the panel beside it."""
        detail = self.view.detail
        if detail and detail.also and detail.also.key == key:
            self.on_also = not self.on_also
            self.query_one(".detail", DetailPanel).turn_to(detail.also if self.on_also else detail, self.selected)
            return True
        if detail and detail.side and detail.side.key == key:
            side = self.query_one(".side", DetailPanel)
            side.display = not side.display
            keep_side(self.app.manifest.path, self.view.key, side.display)
            if side.display:
                side.load(self.selected)
            return True
        return False

    def filter_box(self) -> Input:
        return self.query_one(".filter", Input)

    def open_filter(self) -> None:
        self.filter_box().add_class("open")
        self.filter_box().focus()

    @on(Input.Changed, ".filter")
    def filter_changed(self, event: Input.Changed) -> None:
        self.query_text = event.value
        self.show_rows()

    def filter_by(self, query: str) -> None:
        """Puts a query into the filter box as if it were typed; an empty one hides the box."""
        box = self.filter_box()
        box.set_class(bool(query), "open")
        box.value = query

    @on(Input.Submitted, ".filter")
    def filter_kept(self) -> None:
        self.leave_filter(clear=not self.filtering)

    def leave_filter(self, clear: bool) -> None:
        """Back to the table; `clear` empties the filter (Changed shows every row again) and hides the box."""
        box = self.filter_box()
        if clear:
            box.value = ""
            box.remove_class("open")
        self.query_one(DataTable).focus()

    @on(DataTable.RowHighlighted)
    def highlighted(self) -> None:
        at = lookup(self.selected, self.view.id_field) if self.selected else None
        if at != self.detail_of:
            self.detail_of = at
            for panel in self.panels():
                panel.scroll_home(animate=False)  # another row reads from its top
        self.load_details()

    @on(RowTable.Entered)
    def entered(self) -> None:
        action = next((a for a in self.view.actions if a.key == self.view.enter), None)
        if action is not None:
            self.app.trigger_on(self, action)


class YardTuiCommands(Provider):
    """The command palette: views, global actions, and the current row's actions."""

    def entries(self) -> list[tuple[str, str, object]]:
        app: YardTuiApp = self.app  # type: ignore[assignment]
        found: list[tuple[str, str, object]] = []
        for view in app.manifest.views:
            found.append((f"Go to {view.title}", f"key {view.key}", partial(app.show_view, view.key)))
        if switch := app.manifest.switch:
            for value in ("", *switch.values):
                found.append((f"{switch.label}: {value or switch.all}", f"key {switch.key}", partial(app.switch_to, value)))
        for action in app.manifest.actions:
            found.append((action.label, f"key {action.key}", partial(app.trigger, action, None)))
        pane = app.active_view()
        if pane is not None and pane.selected is not None:
            row_id = cell(lookup(pane.selected, pane.view.id_field))
            for action in pane.view.actions:
                found.append((f"{action.label}: {row_id}", f"key {action.key} · {pane.view.title}", partial(app.trigger, action, pane.selected)))
        found.append(("Jobs", "key j", app.action_jobs))
        found.append(("Reload", "key r", app.action_reload))
        return found

    async def discover(self) -> Hits:
        for name, help_text, callback in self.entries():
            yield DiscoveryHit(Text(name), callback, help=help_text)

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for name, help_text, callback in self.entries():
            score = matcher.match(name)
            if score > 0:
                yield Hit(score, matcher.highlight(escape(name)), callback, help=help_text)


class YardTuiApp(App):
    CSS_PATH = "yard_tui.tcss"
    COMMANDS = App.COMMANDS | {YardTuiCommands}
    BINDINGS = [
        Binding("q", "quit_yard_tui", "Quit"),
        Binding("r", "reload", "Reload"),
        Binding("j", "jobs", "Jobs"),
        Binding("colon,ctrl+p", "command_palette", "Commands"),
        Binding("question_mark", "keys", "Keys"),
        Binding("space", "toggle_detail", "Detail"),
        Binding("shift+up", "scroll_detail(-1)", "Detail up", show=False),
        Binding("shift+down", "scroll_detail(1)", "Detail down", show=False),
    ]

    def __init__(self, manifest: Manifest) -> None:
        super().__init__()
        self.manifest = manifest
        self.title = manifest.title
        self.jobs = Jobs()
        self.jobs_line = ""
        self.jump: Jump | None = None
        left_on = switched_to(manifest.path) if manifest.switch else ""
        self.switch_value = left_on if manifest.switch and left_on in manifest.switch.values else ""  # "" shows all

    def compose(self) -> ComposeResult:
        with Vertical(id="head"):
            with Horizontal(id="where"):
                yield Static(Text(self.manifest.title, style="bold"), id="title")
                if self.manifest.switch:
                    yield Static(self.switch_line(), id="switch")
                if self.manifest.context:
                    yield Stepper("", id="stages")
            if self.manifest.context:
                yield Static("", id="next")
            yield Static("", id="jobs-line")
        with TabbedContent(id="views"):
            for view in self.manifest.views:
                yield ViewPane(view)
        yield Footer()

    def on_mount(self) -> None:
        for pane in self.query(ViewPane):
            pane.start()
        if self.manifest.context:
            self.load_context()
            if self.manifest.context.refresh:
                self.set_interval(self.manifest.context.refresh, self.load_context)
        self.set_interval(TICK, self.tick)
        self.tick()
        self.query(ViewPane).first().query_one(DataTable).focus()

    # -- head -------------------------------------------------------------

    @work(exclusive=True, group="context")
    async def load_context(self) -> None:
        context = self.manifest.context
        assert context is not None
        stages, next_line = self.query_one("#stages", Stepper), self.query_one("#next", Static)
        try:
            data = await run_json(context.command, self.manifest.cwd)
            stages.update(render_stages(pick_rows(data, context.stages)))
        except SourceError as error:
            stages.update(Text(f"✗ context: {error}", style="red"))
            return
        nxt = lookup(data, context.next) if isinstance(data, dict) else None
        next_line.update(Text(f"next: {cell(nxt)}" if nxt else "", style="italic"))

    def tick(self) -> None:
        running = self.jobs.running
        line = "  ".join(f"⟳ {j.label} {j.seconds:.0f}s" for j in running)
        if line != self.jobs_line:  # twice a second: repaint only a line that changed
            self.jobs_line = line
            jobs_line = self.query_one("#jobs-line", Static)
            jobs_line.update(Text(line, style="dim"))
            jobs_line.display = bool(running)
        if isinstance(self.screen, JobsScreen):
            self.screen.tick()

    # -- the switch -------------------------------------------------------

    @property
    def switch_word(self) -> str:
        switch = self.manifest.switch
        return f"{switch.label}: {self.switch_value or switch.all}" if switch else ""

    def switch_line(self) -> Text:
        assert self.manifest.switch is not None
        return Text.assemble((self.manifest.switch.key, "bold"), " ", self.switch_word)

    def switched_in(self, item: object) -> bool:
        """Whether the switch leaves a row or a summary line; one that does not have the field belongs to every value."""
        switch = self.manifest.switch
        if switch is None or not self.switch_value or not isinstance(item, dict):
            return True
        value = lookup(item, switch.field)
        return value is None or value == "" or cell(value) == self.switch_value

    def turn_switch(self) -> None:
        assert self.manifest.switch is not None
        round_ = ("", *self.manifest.switch.values)
        self.switch_to(round_[(round_.index(self.switch_value) + 1) % len(round_)])

    def switch_to(self, value: str) -> None:
        self.switch_value = value
        keep_switch(self.manifest.path, value)
        self.query_one("#switch", Static).update(self.switch_line())
        for pane in self.query(ViewPane):
            pane.show_summary()
            pane.show_rows()

    # -- views ------------------------------------------------------------

    def active_view(self) -> ViewPane | None:
        pane = self.query_one("#views", TabbedContent).active_pane
        return pane if isinstance(pane, ViewPane) else None

    def show_view(self, key: str) -> None:
        if self.jump is not None and key != self.jump.target:
            self.jump = None
        self.query_one("#views", TabbedContent).active = f"view-{key}"
        pane = self.active_view()
        if pane is not None:
            pane.query_one(DataTable).focus()

    def on_key(self, event) -> None:
        if self.screen is not self.screen_stack[0]:
            return  # a dialog or the job list has the keys
        pane = self.active_view()
        if pane is not None:
            in_box = self.focused is pane.filter_box()
            if event.key == "escape" and (in_box or pane.filtering):
                event.stop()
                pane.leave_filter(clear=True)
                return
            if event.key == "escape":
                self.clear_notifications()
                return
            if in_box:
                return  # the filter box takes the typing
            if event.character == "/":
                event.stop()
                pane.open_filter()
                return
        key = event.character or event.key
        if pane is not None and self.leads_back(pane, key):
            event.stop()
            self.go_back(pane)
            return
        if key and key in "123456789" and any(v.key == key for v in self.manifest.views):
            event.stop()
            self.show_view(key)
            return
        if self.manifest.switch and key == self.manifest.switch.key:
            event.stop()
            self.turn_switch()
            return
        if pane is not None:
            if key and pane.press_panel_key(key):
                event.stop()
                return
            for action in pane.view.actions:
                if action.key == key:
                    event.stop()
                    self.trigger_on(pane, action)
                    return
        for action in self.manifest.actions:
            if action.key == key:
                event.stop()
                self.trigger(action, None)
                return

    def action_reload(self) -> None:
        pane = self.active_view()
        if pane is not None:
            pane.reload(force_detail=True)
        if self.manifest.context:
            self.load_context()

    def action_toggle_detail(self) -> None:
        """Folds the detail panel away in every view and the jobs screen, or brings it back."""
        self.toggle_class("detail-folded")

    def action_scroll_detail(self, way: int) -> None:
        """Half a panel up or down in the detail, while the cursor stays on its row."""
        pane = self.active_view()
        if pane is None or len(self.screen_stack) > 1:
            return
        for panel in pane.query(".detail").results(DetailPanel):
            panel.scroll_relative(y=way * max(panel.size.height // 2, 1), animate=False)

    def action_jobs(self) -> None:
        self.push_screen(JobsScreen())

    def action_keys(self) -> None:
        pane, switch = self.active_view(), self.manifest.switch
        sections = [
            ("Views", [(v.key, v.title) for v in self.manifest.views]),
            (f"On a row of {pane.view.title}" if pane else "On a row", action_pairs(pane.view) if pane else []),
            ("Panels", [(d.key, d.label) for d in pane.view.detail.keyed] if pane and pane.view.detail else []),
            ("Anywhere", [*([(switch.key, f"{switch.label}: {' → '.join((switch.all, *switch.values))}")] if switch else []), *((a.key, a.label) for a in self.manifest.actions)]),
            (
                "yard-tui",
                [("↑ ↓", "move; the detail follows"), ("shift+↑ ↓", "scroll the detail"), ("space", "fold the detail away or back"), ("/", "filter the rows; Esc clears it"), (": ^p", "command palette"), ("j", "jobs (x stops one)"), ("r", "reload"), ("?", "these keys"), ("q", "quit")],
            ),
        ]
        self.push_screen(KeysScreen(sections))

    async def action_quit(self) -> None:
        """Ctrl+Q and the palette's Quit ask about running jobs like q does."""
        self.action_quit_yard_tui()

    def action_quit_yard_tui(self) -> None:
        running = self.jobs.running
        if not running:
            self.exit()
            return

        def answer(stop: bool | None) -> None:
            if stop:
                for job in running:
                    job.stop()
                self.exit()

        names = ", ".join(j.label for j in running)
        self.push_screen(ConfirmScreen(f"{len(running)} job(s) still running: {names}", "stop them and quit", verb="yard-tui will"), answer)

    # -- actions ----------------------------------------------------------

    def trigger_on(self, pane: ViewPane, action: Action) -> None:
        if pane.selected is None and action.needs_row:
            self.notify("No row selected.", severity="warning")
        else:
            self.trigger(action, pane.selected)

    def trigger(self, action: Action, row: dict | None) -> None:
        row = row or {}
        if action.goto:
            self.go(action, row)
            return
        if action.choose:
            self.choose(action, row)
            return
        try:
            cwd = self.folder_of(action, row)
            if action.kind == "run":
                argv = fill_argv(action.run, row)
            else:
                argv = agent.agent_argv(self.manifest.agent, fill_text(action.chat, row))
        except TemplateError as error:
            self.notify(f"{action.label}: {error}", severity="error", markup=False)
            return

        def go(confirmed: bool | None = True) -> None:
            if not confirmed:
                self.notify(f"Not run: {action.label}", markup=False)
                return
            if action.show == "outline":
                self.show_outline(action, argv, row, cwd)
            elif action.show:
                self.show_output(action, argv, cwd)
            elif action.kind == "run":
                self.start_job(action.label, argv, cwd)
            else:
                self.open_agent(argv, cwd)

        if action.confirm == "none":
            go()
            return
        expect = ""
        if action.confirm == "typed":
            field = action.confirm_field or self.active_view_id_field()
            expect = cell(lookup(row, field)) if row else action.key
        if action.preview:
            try:
                preview = fill_argv(action.preview, row)
            except TemplateError as error:
                self.notify(f"{action.label}: {error}", severity="error", markup=False)
                return
            self.confirm_with_preview(action, argv, preview, expect, go, cwd)
            return
        self.push_screen(ConfirmScreen(action.label, self.command_line(argv, cwd), expect), go)

    def command_line(self, argv: list[str], cwd: Path) -> str:
        """The command as a confirm shows it, with its folder when that is not the manifest's."""
        return show_argv(argv) if cwd == self.manifest.cwd else f"{show_argv(argv)}\nin: {cwd}"

    def folder_of(self, action: Action, row: dict) -> Path:
        """Where the action runs: the folder it names, relative to the manifest's; a missing one is refused here."""
        if not action.cwd:
            return self.manifest.cwd
        folder = self.manifest.cwd / Path(fill_text(action.cwd, row)).expanduser()
        if not folder.is_dir():
            raise TemplateError(f"the folder {folder} is gone")
        return folder

    @work(exclusive=True, group="goto")
    async def go(self, action: Action, row: dict) -> None:
        """Opens the other view on the rows that belong to this one; without any it stays and says so."""
        origin, target = self.active_view(), self.query_one(f"#view-{action.goto}", ViewPane)
        try:
            query = fill_text(action.goto_filter, row, quoted=True)
        except TemplateError as error:
            self.notify(action.goto_empty or f"{action.label}: {error}", severity="warning", markup=False)
            return
        await target.fetch()
        if origin is None or self.active_view() is not origin:
            return  # the reader went elsewhere meanwhile
        if not target.matching(query):
            self.notify(action.goto_empty or f"{target.view.title} has no row for this one ({query})", severity="warning", markup=False)
            return
        self.jump = Jump(action.key, origin.view.key, target.view.key, query, target.query_text)
        target.filter_by(query)
        self.show_view(target.view.key)

    def leads_back(self, pane: ViewPane, key: str) -> bool:
        """Whether the key takes the reader back: until they change the filter the jump set, or leave the view."""
        return self.jump is not None and (key, pane.view.key, pane.query_text) == (self.jump.key, self.jump.target, self.jump.query)

    def go_back(self, pane: ViewPane) -> None:
        jump, self.jump = self.jump, None
        assert jump is not None
        pane.filter_by(jump.before)
        self.show_view(jump.origin)

    @work(group="preview")
    async def confirm_with_preview(self, action: Action, argv: list[str], preview: list[str], expect: str, go, cwd: Path) -> None:
        """Runs the preview, then asks with its output in the dialog; a preview that exits non-zero refuses the action and shows why."""
        code, text = await self.capture(action.label, preview, cwd)
        if code is None:
            return
        if code:
            self.push_screen(ShowScreen(f"Not run: {action.label}", f"{text.rstrip()}\n\n[{preview[0]} exited {code}: nothing ran]"))
            return
        self.push_screen(ConfirmScreen(action.label, self.command_line(argv, cwd), expect, preview=text.rstrip()), go)

    @work(exclusive=True, group="choose")
    async def choose(self, action: Action, row: dict) -> None:
        """Reads the options, lets the reader pick, runs the command with the pick; only a failure opens a window."""
        try:
            cwd = self.folder_of(action, row)
            data = await run_json(fill_argv(action.choose, row), cwd)
            options = pick_rows(data, "options")
            turns = lookup(data, "with") if isinstance(data, dict) else None
            with_options = pick_rows(turns, "options") if turns else []
        except (SourceError, TemplateError) as error:
            self.notify(f"{action.label}: {error}", severity="error", markup=False)
            return
        if not options or any("id" not in option for option in (*options, *with_options)):
            self.notify(f"{action.label}: every option needs an id, and there must be one", severity="error", markup=False)
            return
        with_label = cell(turns.get("label")) if isinstance(turns, dict) else ""
        picked = await self.push_screen_wait(ChooseScreen(action.label, options, with_label, with_options))
        if picked is None:
            return
        choice, turned = picked["choice"], picked["with"]
        try:
            argv = fill_argv(action.run, {**row, "choice": choice["id"], "with": turned.get("id", "")})
        except TemplateError as error:
            self.notify(f"{action.label}: {error}", severity="error", markup=False)
            return
        code, text = await self.capture(action.label, argv, cwd)
        if code:
            self.push_screen(ShowScreen(f"Not done: {action.label}", f"$ {show_argv(argv)}\n{text.rstrip()}\n\n[{argv[0]} exited {code}]"))
        elif code == 0:
            said = " · ".join(cell(o.get("label", o["id"])) for o in (choice, turned) if o)
            self.notify(f"{action.label}: {said}", markup=False)
            pane = self.active_view()
            if pane is not None:
                pane.reload()

    async def capture(self, label: str, argv: list[str], cwd: Path) -> tuple[int | None, str]:
        """A short command's exit code and output (stdout and stderr); None after a notified failure to start or a timeout."""
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as error:
            self.notify(f"{label}: could not start {argv[0]}: {error.strerror or error}", severity="error", markup=False)
            return None, ""
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), DETAIL_TIMEOUT)
        except TimeoutError:
            kill(proc)
            self.notify(f"{label}: no answer within {DETAIL_TIMEOUT:.0f} s", severity="error", markup=False)
            return None, ""
        return proc.returncode, out.decode(errors="replace")

    def active_view_id_field(self) -> str:
        pane = self.active_view()
        return pane.view.id_field if pane else "id"

    @work(group="show")
    async def show_output(self, action: Action, argv: list[str], cwd: Path) -> None:
        self.push_screen(wait := WaitScreen(action.label))
        code, text = await self.capture(action.label, argv, cwd)
        if code is None:
            if not wait.closed:
                wait.give_way()
            return
        if code:
            text += f"\n[{argv[0]} exited {code}]"
        if not wait.closed:
            wait.give_way(ShowScreen(action.label, text, markdown=action.show == "markdown"))
        elif code:
            self.notify(f"{action.label}: {argv[0]} exited {code}", severity="error", markup=False)
        pane = self.active_view()
        if pane is not None:
            pane.reload()  # a show action may change what the view lists (a stopped process)

    @work(group="show")
    async def show_outline(self, action: Action, argv: list[str], row: dict, cwd: Path) -> None:
        """Opens the ordered output; a live one is read again every `follow` seconds while it stays open."""
        self.push_screen(wait := WaitScreen(action.label))
        outline: OutlineScreen | None = None
        try:
            outline = await self.outline_of(action, argv, row, cwd)
        finally:
            if not wait.closed:
                wait.give_way(outline)

    async def outline_of(self, action: Action, argv: list[str], row: dict, cwd: Path) -> OutlineScreen | None:
        """The window of the ordered output; None after a notice of what went wrong."""
        try:
            raw = fill_argv(action.raw, row)
            document = await run_json(argv, cwd)
        except (SourceError, TemplateError) as error:
            self.notify(f"{action.label}: {error}", severity="error", markup=False)
            return None
        if not isinstance(document, dict):
            self.notify(f"{action.label}: an outline is one JSON object", severity="error", markup=False)
            return None

        async def again() -> dict | None:
            try:
                data = await run_json(argv, cwd)
            except SourceError:
                return None  # the last one stays; the next try comes by itself
            return data if isinstance(data, dict) else None

        async def as_it_is() -> str:
            return (await self.capture(action.label, raw, cwd))[1]

        return OutlineScreen(document, again, as_it_is if raw else None, action.follow)

    def open_editor(self, file: str, line: int) -> None:
        argv = agent.editor_argv(self.manifest.editor, file, line)
        if argv is None:
            self.notify("no editor found (set $EDITOR or [yard-tui].editor)", severity="error", markup=False)
        elif agent.has_window(argv[0]):
            self.start_job(f"Editor: {file}", argv, self.manifest.cwd)
        else:
            self.open_agent(argv, self.manifest.cwd)

    def copy_out(self, text: str) -> None:
        """To the terminal's clipboard. tmux keeps a program's own request to itself, so it is asked there."""
        if not (agent.use_tmux(True) and agent.copy_in_tmux(text)):
            self.copy_to_clipboard(text)

    @work(group="jobs")
    async def start_job(self, label: str, argv: list[str], cwd: Path) -> None:
        self.notify(f"Started: {label}", markup=False)
        job = await self.jobs.run(label, argv, cwd)
        severity = "information" if job.exit_code == 0 or job.stopped else "error"
        self.notify(f"{label}: {job.state} after {job.seconds:.0f} s (j for the output)", severity=severity, markup=False)
        self.tick()
        pane = self.active_view()
        if pane is not None:
            pane.reload()

    def open_agent(self, argv: list[str], cwd: Path) -> None:
        if not cwd.is_dir():
            self.notify(f"the working directory {cwd} is gone", severity="error", markup=False)
            return
        if not agent.available(argv[0], cwd):
            self.notify(f"{argv[0]}: command not found (set [yard-tui].agent in the manifest)", severity="error", markup=False)
            return
        if agent.use_tmux(self.manifest.agent_in_tmux):
            try:
                agent.open_in_tmux(argv, cwd)
                return
            except Exception as error:  # noqa: BLE001 - fall back to the terminal handover
                self.notify(f"tmux split failed ({error}); handing over the terminal.", severity="warning", markup=False)
        with self.suspend():
            agent.run_in_terminal(argv, cwd)
        self.action_reload()


def run(manifest: Manifest) -> int:
    app = YardTuiApp(manifest)
    app.run()
    return app.return_code or 0
