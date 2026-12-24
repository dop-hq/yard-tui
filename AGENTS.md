# yard-tui

- **Scope:** `yard-tui` is a terminal console (Textual TUI) for a pipeline of CLI scripts described by a TOML manifest. It knows nothing about any specific pipeline.
- **Principles:** the CLI stays the truth (no pipeline state stored, only UI panel preferences); JSON in, never scraped text; `yard-tui` can die without losing long-running jobs; hard-to-undo actions require typed confirmation.
- **Terms:** use the canonical terms in [CONTEXT.md](CONTEXT.md) (`manifest`, `view`, `source`, `stream`, `action`, `switch`, `detail`, `side panel`, `outline`, `job`, `chat`), one term per concept.
- **Safety:** commands run as argv lists without a shell (`shell=False`); placeholders fill one argv element at a time. Unknown manifest keys are rejected.
- **Language:** code comments, docstrings, docs, and commit messages are in English.
- **Present tense:** describe `yard-tui` as it behaves now, named by what it does; record history and migration notes in commit bodies and `CHANGELOG.md`.
- **Docs:** when changing the manifest schema, CLI options, keybindings, or behaviour, follow [docs/contributing/documentation.md](docs/contributing/documentation.md) in the same commit.
- **Checks and commits:** run `uv run yard-tui --check --manifest examples/demo/yard-tui.toml && uv run pytest -q` and format commits per [CONTRIBUTING.md](CONTRIBUTING.md).
