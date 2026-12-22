"""`yard-tui [--manifest PATH] [--check]`."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .manifest import ManifestError, find_manifest, load_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yard-tui",
        description="A terminal console for a pipeline of CLI scripts, described by a manifest.",
    )
    parser.add_argument("--manifest", "-m", help="the manifest (default: $YARD_TUI_MANIFEST, ./yard-tui.toml, ~/.config/yard-tui/yard-tui.toml)")
    parser.add_argument("--check", action="store_true", help="validate the manifest, print what it declares, and exit")
    parser.add_argument("--version", action="version", version=f"yard-tui {__version__}")
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(find_manifest(args.manifest))
    except ManifestError as error:
        print(f"yard-tui: {error}", file=sys.stderr)
        return 2

    if args.check:
        print(f"{manifest.path}: ok · {manifest.title} · cwd {manifest.cwd}")
        for view in manifest.views:
            keys = " ".join(a.key for a in view.actions) or "-"
            print(f"  view {view.key} {view.title}: {view.source.kind} source, {len(view.columns)} columns, actions {keys}")
        for action in manifest.actions:
            print(f"  global action {action.key} {action.label} ({action.kind})")
        return 0

    from .app import run  # Textual loads only when the UI starts

    return run(manifest)


if __name__ == "__main__":
    sys.exit(main())
