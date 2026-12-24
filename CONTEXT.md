# Context

Canonical terms used in `yard-tui`. Use one term per concept across code, docs, and manifests.

## Manifest

The TOML file (`yard-tui.toml` or `--manifest PATH` / `$YARD_TUI_MANIFEST`) that describes a pipeline's header context, views, sources, and actions.

## View

One numbered screen (`1`–`9`) displaying rows from a source as a sortable, filterable table with an optional detail pane.

## Source

Where a view's rows come from: a JSON `command`, a live line-delimited JSON `stream`, or a `glob` of JSON files (optionally filtered by `alive = "<pid-field>"`).

## Action

A command (`run`), coding-agent handoff (`chat`) or jump to the matching rows of another view (`goto`) bound to a key on a view row; `run` and `chat` also globally across views.

## Switch

One key (`[switch]`) that keeps every view to the rows whose `field` has the chosen value, or shows all.

## Detail

The pane below (or beside) the table showing the selected row's content from a `field` or `command`.

## Outline

A foldable, section-based output view (`show = "outline"`) for long logs with red-entry jumping (`n`), search (`/`), editor jump (`e`), copy (`y`), and optional live `follow`.

## Job

A background process started by `yard-tui`, listed in the `j` Jobs view with its output until it exits or is stopped.
