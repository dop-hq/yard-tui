# yard-tui

A terminal console for a pipeline of CLI scripts.

You have a set of scripts that plan, build, test and release something, and each one
prints JSON on request. yard-tui puts them behind one full-screen terminal UI: it shows where the
pipeline stands, lists what each script knows, shows the command an action will run before
it runs it, keeps long runs as background jobs, and hands the selected row to a coding agent
(Claude Code by default) with one key.

yard-tui knows nothing about your pipeline. A TOML **manifest** describes it: the views, where
their rows come from, and the actions on each row. Your scripts stay the source of truth;
everything yard-tui does, you can also type yourself.

```
┌───────────────────────────────────────────────────────────────────────────┐
│ demo · release pipeline  plan ✓ ─ [ build ● ] ─ test · ─ release ·        │
│ next: build T-3 in lane-b                                                 │
│ ⟳ Build 4s                                                                │
├─ 1 Tasks ─ 2 Runs ────────────────────────────────────────────────────────┤
│ id   status    owner   min  title               │ # T-2 · Retry flaky …  │
│ T-1  done      lane-a  12   Parse the config    │ - status: building     │
│ T-2  building  lane-a  6    Retry flaky downl…  │ ## Plan                │
│ T-3  waiting   lane-b  –    Export as CSV       │ 1. Write the failing … │
├───────────────────────────────────────────────────────────────────────────┤
│ b Build  c Ask the agent                                                  │
│ q Quit  r Reload  j Jobs  : Commands  ? Keys                              │
└───────────────────────────────────────────────────────────────────────────┘
```

## Install

yard-tui needs Python 3.11+ and runs on Linux and macOS (WSL works).

```bash
uv tool install git+https://github.com/dop-hq/yard-tui
# or, from a checkout:
uv tool install --editable .
```

Try it on the bundled demo:

```bash
git clone https://github.com/dop-hq/yard-tui && cd yard-tui
uv run yard-tui --manifest examples/demo/yard-tui.toml
```

## Keys

| Key | Does |
| --- | --- |
| `1`–`9` | switch view |
| `↑` `↓` | move through rows; the detail pane under the table follows |
| `Shift+↑` `Shift+↓` | scroll the detail |
| click a column head | sort by it (▲), again turns it round (▼), a third time gives the source's order back; numbers with a unit (`100 MB`, `#401`) sort by the number, empty cells stay below |
| `Space` | fold the detail pane (and the jobs output) away, or back; full width, so a terminal selection copies its lines whole |
| `/` | filter the rows: `text` anywhere, `column:text` in one column (a column's field or label, or their start), `field:=text` for the whole value of a field, shown or not, `!` turns a word round, quotes keep spaces; all words must match. Enter keeps the filter, `Esc` clears it |
| a view's action keys | shown in the bar under the table |
| `:` or `Ctrl+P` | command palette: views, global actions, the current row's actions |
| `j` | jobs: everything yard-tui started, with output; `x` stops one |
| `Enter` | what the view's `enter` names; the action's own key does the same |
| `r` | reload the view and the header |
| the switch's key | keep every view to the next value of the manifest's `[switch]`, then all again |
| `?` | every key that works right now |
| `q` | quit; jobs yard-tui started are asked to stop first |

## The manifest

yard-tui looks for it in `--manifest PATH`, then `$YARD_TUI_MANIFEST`, then `./yard-tui.toml`, then
`~/.config/yard-tui/yard-tui.toml`. `yard-tui --check` validates it and prints what it declares.

```toml
[yard-tui]
title = "my pipeline"
cwd = "."                  # relative to the manifest; every command runs here
agent = ["claude"]         # the coding agent; the prompt is its last argument
agent_in_tmux = true       # inside tmux, open the agent in a pane beside yard-tui
editor = ["vim", "+{line}", "{file}"]  # optional; without it $VISUAL, $EDITOR, or one that is installed

[context]                  # optional: the header
command = ["./tool", "status", "--json"]
stages = "stages"          # a list of {name, state}; state: done | active | failed | todo | skipped
next = "next"              # a string: what comes next
refresh = 10               # seconds; 0 = only on r

[switch]                   # optional: one key that turns every view to one project, team or stage
key = "P"
label = "project"          # stands in the header with the chosen value
field = "project"          # the row field that holds the value
values = ["web", "api"]    # the key goes all, web, api, all
all = "all"                # the word for no restriction

[[views]]
key = "1"
title = "Tasks"
source = { command = ["./tool", "tasks", "--json"], rows = "tasks" }
columns = ["id", "status", { field = "owner.name", label = "owner" }, "title"]
id = "id"                  # identifies a row (default: the first column)
detail = { command = ["./tool", "show", "{id}"], format = "markdown" }
refresh = 5
sort = "-id"               # a field; a leading - sorts descending
enter = "b"                # the action key that Enter starts too

[[views.actions]]
key = "b"
label = "Build"
run = ["./tool", "build", "{id}"]
confirm = "yes"            # none | yes | typed

[[views.actions]]
key = "c"
label = "Ask the agent"
chat = "Task {id} is {status}. Read `./tool show {id}` and tell me what blocks it."

[[views]]
key = "2"
title = "Runs"
source = { glob = "~/.cache/tool/runs/*.json", alive = "pid" }
columns = ["label", "state", { since = "started_at", label = "for" }, "progress"]

[[actions]]                # global: on every view and in the palette, no row placeholders
key = "R"
label = "Release"
run = ["./tool", "release"]
confirm = "typed"          # without a row, you type the action's key
```

**Sources.** `command` runs the argv and parses stdout as JSON; `rows` is a dotted path to
the list (empty: the output is the list). `glob` reads one JSON object per file; with
`alive = "<field>"` a row shows only while the process whose pid is in that field runs,
which suits a folder of "this run is live" notes.

**A live source.** `stream = ["./tool", "runs", "--watch"]` in place of `command` keeps the command
running: each line it prints is the whole JSON document again, and the table follows at once, with
no `refresh`. A stream that ends is started again; its last rows stay and the status line says why
it ended. It is asked to stop when yard-tui quits.

**Above the table.** `summary = "summary"` is a dotted path in the source's document to a string or
a list of strings, shown as lines above the table.

A line may also be `{"text": "3 running", "project": "web"}`, with the `[switch]`'s field: it shows only while
the switch lets that value through.

**The switch.** `[switch]` is for one console over several projects. Its key goes from all to each of `values`
and back, and every view keeps to the rows whose `field` has that value. A row without the field belongs to all of
them and stays, so a view that knows no project is left alone. The header names the choice, and a view that leaves
rows out says how many it shows. The filter and `goto` work on what the switch leaves. The choice is kept for the
next start, beside the panels; `:` offers each value by name.

**Times.** A column `{ since = "started_at", until = "ended_at", label = "for" }` shows the time
since an epoch in seconds and counts on every second by itself; `until` is optional, and once that
field is filled the time stands still.

**Colour.** `tone = "tone"` names a row field that colours the row: `good`, `bad`, `warn`, `live` or
`dim`; anything else leaves it plain.

**The detail.** `command` prints the selected row's detail. `field = "detail"` names a row field that
holds it: with a live source it moves with every line, without a process per row; a row without the
field falls back to `command`. The field is a string or a list of lines, and a line is a string,
`{"text", "tone"}`, or a list of both, with the tones above.

**More panels.** A detail can have another view on a key, and a panel beside it that a key opens and
closes. Both take `field`, `command` and `format` like the detail itself:

```toml
[views.detail]
field = "lanes"
command = ["./tool", "show", "{id}"]
also = { key = "z", label = "Timeline", field = "timeline" }
side = { key = "m", label = "Load", command = ["./tool", "load", "{id}"] }
```

yard-tui remembers which side panels were left open, in `$XDG_STATE_HOME/yard-tui/prefs.json`.

**Placeholders.** `{field}` (dotted paths work: `{owner.name}`) is filled from the selected
row into one argv element. Commands never go through a shell, so a value with spaces, quotes
or `;` stays one argument. `{{` and `}}` give literal braces. A missing field refuses the
action and says which one.

**The folder.** Commands and the agent run in `[yard-tui].cwd`. `cwd = "{folder}"` on a `run` or `chat` action
names another one from the row, for a console over several checkouts; it is relative to `[yard-tui].cwd`, and so
is a relative command to the folder itself. A confirm names the folder. A folder that is gone refuses the action.

**Confirm.** `yes` shows the exact command and runs on `y`. `typed` asks you to type the
row's id (or the field named in `confirm_field`) for the things that are hard to undo.

**Preview.** `preview = ["./tool", "plan", "{id}"]` on a `run` action runs that command first
and shows its output in the confirm dialog above the real command, for a step you want to read
before you say yes (what it touches, what it risks). A preview that exits non-zero refuses the
action: its output opens in a window and nothing runs. A preview implies `confirm = "yes"`.

**Choose.** `choose = ["./tool", "profiles", "--json"]` on a `run` action opens its options over the
view; `Enter` runs the command with the picked one, `Esc` leaves everything as it is. The command
prints `{"options": [{"id", "label", "detail", "current"}], "with": {"label", "options": [...]}}`;
the optional `with` is a second, smaller choice turned with `←` `→`. `run` takes the ids as
`{choice}` and `{with}`. Without row placeholders it works on an empty table too.

**Show.** `show = true` (or `"markdown"`) on a `run` action opens the command's output in a
window over the view instead of the jobs, for a look you read and close with `Esc`: a task,
a process's stats. The view reloads behind it.

**An ordered log.** `show = "outline"` opens the command's output as sections that fold, for a log too
long to read from top to bottom. It opens at the first red entry, or at the end. The command prints

```json
{"title": "verify", "note": "1 red", "live": true, "sections": [
  {"id": "unit", "title": "unit", "note": "41 of 42", "tone": "bad", "open": true, "entries": [
    {"id": "a", "title": "✗ adds up", "tone": "bad", "red": true, "open": true,
     "lines": ["expected 1 to be 2"], "copy": "a.test.ts:7", "file": "/work/a.test.ts", "line": 7}]}]}
```

| Key | Does |
| --- | --- |
| `n` | the next entry marked `red` |
| `/` | search; Enter goes to the next hit |
| `Enter` | fold or open |
| `e` | open the entry's `file` at its `line` in the editor |
| `y` | copy the entry's `copy` text, or its line |
| `r` | the output as it is, from the action's `raw = [...]` command, and back |

With `follow = 2` a document that says `"live": true` is read again every 2 seconds; what you folded
and where you are stays, and at the end it runs along.

**Go to another view.** `goto` opens another view on the rows that belong to this one:

```toml
[[views.actions]]
key = "g"
label = "Runs of this task"
goto = { view = "2", filter = "task:={id}" }
```

`view` is the other view's key, and `filter` is what you would type after `/`, filled from the row.
It stands in the filter box there: `Esc` clears it, and until then the same key leads back to where you
came from. Without a row to show, yard-tui stays and says so, in your words with
`empty = "This task has not run yet."` beside `filter`.

**Enter.** `enter = "s"` on a view names the action key that `Enter` starts too, for the one look you
take most. An action that opens a window makes a pair of it: `Enter` goes in, `Esc` comes out. A click
only selects the row.

**Markdown.** In a `markdown` detail or window, long lines in code blocks wrap, and a block marked
`diff` shows added and removed lines in colour.

**A window opens at once** and says that it loads until the command has printed. `Esc` closes it at any time; the
command then ends by itself. In the table, `Esc` also takes away the notices.

**The agent.** A `chat` action builds a prompt from the row. Inside tmux yard-tui opens
`agent + [prompt]` in a pane beside itself; outside tmux it hands the agent the terminal and
comes back when the agent exits. yard-tui does not embed or reimplement the agent.

## Principles

1. **Your CLI stays the truth.** yard-tui holds no state about your pipeline, only which panels you
   left open and where the switch stands; every action is a command you could type, and the confirm dialog shows it.
2. **JSON in, never scraped text.** Views read structured output, so your scripts' human
   output can change freely.
3. **yard-tui can die.** Long work belongs to your pipeline's own processes; yard-tui reads their
   traces (files, JSON) and shows them again when it starts.
4. **Hard to undo means typed.** Three confirm levels, chosen in the manifest.

## Roadmap

- A provider command that prints the manifest, so it never drifts from the CLI.
- Dry-run first for actions that declare one.
- Stats widgets (sparklines) over a column.
- An agent pane inside yard-tui over the Agent Client Protocol, as
  [Toad](https://github.com/batrachianai/toad) does, for when a tmux pane is not enough.

## Develop

```bash
uv sync
uv run pytest
```

MIT licensed.
