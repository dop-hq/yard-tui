# Security Policy

`yard-tui` runs commands declared in the TOML manifest you pass to it, and renders output from those commands in the terminal.
Outputs and session prompts can hold source code, file contents, command output, and secrets printed by your pipeline's scripts.

## What yard-tui protects against and what it does not

- **No shell injection from row data:** manifest commands run as argv lists without a shell. Placeholders such as `{id}` fill one argv element, so spaces, quotes, or `;` in a row value cannot execute extra commands.
- **Untrusted manifests:** a manifest *does* specify executable commands that `yard-tui` runs on your behalf. Only open manifests from repositories and sources you trust.
- **Confirmation gates:** destructive actions should set `confirm = "yes"` or `confirm = "typed"` in the manifest. `preview` runs before confirmation and refuses the action if it exits non-zero.
- **State:** `yard-tui` writes only which side panels were left open, under `$XDG_STATE_HOME/yard-tui/prefs.json`.

## Reporting a vulnerability

Report security vulnerabilities privately through **GitHub's private vulnerability reporting** on this repository (`Security` -> `Advisories` -> `Report a vulnerability`).

**Do not** open a public issue, pull request, or discussion for a security vulnerability.

Include as much of the following as you can:

- The affected version or commit SHA
- Steps to reproduce or a minimal proof of concept
- The impact, and the platform or terminal setup it needs

We will acknowledge your report and coordinate a fix and disclosure before making details public.
