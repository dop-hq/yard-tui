# Contributing to yard-tui

Thank you for contributing to `yard-tui`.
Read [AGENTS.md](https://github.com/dop-hq/yard-tui/blob/main/AGENTS.md) before making changes.

## Setup

`yard-tui` requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
```

Verify your environment:

```bash
uv run yard-tui --check --manifest examples/demo/yard-tui.toml
uv run yard-tui --manifest examples/demo/yard-tui.toml
```

## Checks

Work test-first: add a failing test for the missing behaviour, then implement the change that makes it pass.

Run the manifest check and the test suite before opening a pull request:

```bash
uv run yard-tui --check --manifest examples/demo/yard-tui.toml && uv run pytest -q
```

## Documentation

Code comments, docstrings, and docs are written in English and in the present tense (see [AGENTS.md](https://github.com/dop-hq/yard-tui/blob/main/AGENTS.md)).
Where a change is documented, the page style and links follow [Writing the docs](https://github.com/dop-hq/yard-tui/blob/main/docs/contributing/documentation.md).

## Commit form

Release notes are generated from commit messages, so every commit follows this structure:

1. **Subject:** one line, imperative mood, at most 72 characters, no trailing period, and no task ID in the subject.
2. **Blank line**, then the **body**:
   - State what changed (named by what the code does now, not by a task or PR number), why it changed, and what it means for existing users.
   - Write each paragraph as a single **unwrapped** line without hard line breaks; separate paragraphs with a blank line. Use plain text, without markdown headings.
3. **Blank line**, then optional **trailers** (`Key: value`), such as `Fixes: #42` or `Breaking-Change: ...`.

## Proposing a change

- **Bug fixes and small improvements:** open a pull request directly, with tests and passing checks.
- **New features or changes to the manifest schema, CLI options, or keybindings:** open an issue first to discuss the design.

## Versioning

`yard-tui` follows semantic versioning and is currently in `0.x`:

- During `0.x`, a **minor** version (`0.y.0`) may change manifest keys or CLI options. Every such change must include a `CHANGELOG.md` entry explaining what changed.
- **Patch** versions (`0.x.z`) contain backwards-compatible fixes and documentation updates.
