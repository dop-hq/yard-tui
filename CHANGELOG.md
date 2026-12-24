# Changelog

All notable changes to `yard-tui` are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and `yard-tui` adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - Unreleased

Initial public release of `yard-tui` under `dop-hq`.

- Terminal UI (Textual) for CLI script pipelines described by a TOML manifest.
- Views backed by JSON `command`, live `stream`, or `glob` sources.
- Row actions with `none`, `yes`, or `typed` confirmation, `preview`, `choose`, `show`, `outline`, and coding-agent `chat` handoff.
- `goto` actions that open another view filtered to the rows of the selected one, with the same key leading back; `enter` names the action that Enter starts too; `empty` says in your words that nothing belongs to the row; the filter word `field:=text` matches a whole value, also of a field no column shows.
- A detail longer than its panel scrolls with `Shift+↑` and `Shift+↓` while the cursor stays on its row; another row starts at the top.
- `[switch]`: one key that keeps every view to the rows of one value, such as a project, and all again; a summary line can belong to a value too.
- `cwd` on a `run` or `chat` action: the folder it runs in, filled from the row.
- Persistent side-panel and switch preferences under `$XDG_STATE_HOME/yard-tui/prefs.json`.
