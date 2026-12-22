#!/usr/bin/env python3
"""A made-up release pipeline, so yard-tui has something to show without a real provider.

    ./demo.py status --json     the stages and what comes next
    ./demo.py tasks --json      the tasks
    ./demo.py show <id>         one task, as markdown
    ./demo.py plan <id>         what a deploy of a task would touch; exit 1 for a task that cannot deploy
    ./demo.py build <id>        pretends to build a task (prints for a few seconds)
"""

import json
import sys
import time

STAGES = [
    {"name": "plan", "state": "done"},
    {"name": "build", "state": "active"},
    {"name": "test", "state": "todo"},
    {"name": "release", "state": "todo"},
]

TASKS = [
    {"id": "T-1", "status": "done", "owner": "lane-a", "title": "Parse the config file", "minutes": 12},
    {"id": "T-2", "status": "building", "owner": "lane-a", "title": "Retry flaky downloads", "minutes": 6},
    {"id": "T-3", "status": "waiting", "owner": "lane-b", "title": "Export as CSV", "minutes": None},
    {"id": "T-4", "status": "failed", "owner": "lane-b", "title": "Dark mode for the report", "minutes": 9},
]


def main(argv: list[str]) -> int:
    if argv[:1] == ["status"]:
        print(json.dumps({"stages": STAGES, "next": "build T-3 in lane-b"}))
    elif argv[:1] == ["tasks"]:
        print(json.dumps({"tasks": TASKS}))
    elif argv[:1] == ["show"] and len(argv) == 2:
        task = next((t for t in TASKS if t["id"] == argv[1]), None)
        if task is None:
            print(f"no task {argv[1]}", file=sys.stderr)
            return 1
        print(f"# {task['id']} · {task['title']}\n\n- status: **{task['status']}**\n- owner: {task['owner']}\n")
        print("## Plan\n\n1. Write the failing test.\n2. Make it pass.\n3. Tidy up.")
    elif argv[:1] == ["plan"] and len(argv) == 2:
        task = next((t for t in TASKS if t["id"] == argv[1]), None)
        if task is None or task["status"] == "failed":
            print(f"{argv[1]} cannot deploy: {'no such task' if task is None else 'its build failed'}")
            return 1
        print(f"{task['id']} deploys from {task['owner']}, touching:\n  report/render.py\n  report/theme.css")
    elif argv[:1] == ["build"] and len(argv) == 2:
        for step in ("checkout", "compile", "test"):
            print(f"{argv[1]}: {step} …", flush=True)
            time.sleep(0.3)
        print(f"{argv[1]}: done")
    else:
        print(__doc__, file=sys.stderr)
        return 64
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
