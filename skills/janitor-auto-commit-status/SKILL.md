---
name: janitor-auto-commit-status
description: Shows the state of the janitor's turn-end auto-commit in this project - ON, PAUSED (by whom, when, why, until when), OPTED OUT or OFF machine-wide - its settings, a second auto-commit plugin that would also commit, and the last runs with every skip reason. Read-only. Trigger with /janitor-auto-commit-status, "is auto-commit on", "why was nothing committed", "who paused auto-commit".
---

# Janitor auto-commit status

## Overview

Read-only report of the turn-end auto-commit (TRDD-NK0MF1P1) for THIS project: the switch, who
paused it, when, why and until when, the settings, a warning when another auto-commit plugin
(autocommit@claude-autocommit) is enabled too, whether a run is in progress, and the last runs
from `.janitor/logs/auto-commit.log`, each with its skip reason.

## Prerequisites

- The project folder is inside a git repository.

## Instructions

1. Print the status (add `--tail 20` for more runs):

   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py" status
   ```

2. Show the lines to the user as printed. If a run says `skipped:`, the text after it is the
   control that stopped the commit (for example `secret shield blocked the checkpoint: <file>:<line>`,
   `a git operation is in progress (MERGE_HEAD)`, `1 background task(s) may still be writing`).

## Output

Lines like:

```text
Auto-commit in <repo>: ON
Settings: protected branches: none; new files allowed: none; excluded: design/*; max files 100; pause default 120 min, max 1440 min
Last runs:
  [<time>] committed 1a2b3c4d5e6f (3 file(s))
  [<time>] skipped: 2 background task(s) may still be writing: subagent cheap-worker
```

## Error Handling

- The folder is not inside a git repository → exit 2.
- An unreadable settings store shows as `SKIPPING every turn (settings store unreadable ...)`;
  `/janitor-auto-commit-on` rewrites it.

## Examples

```text
User: /janitor-auto-commit-status
User: why was nothing committed at the end of the last turn
User: who paused auto-commit here
```

## Scope

Reads only. It changes no setting, no pause and no commit.

## Resources

- `${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py` — `status`, and `config list` for every setting.
- `${CLAUDE_PLUGIN_ROOT}/scripts/lib/auto_commit.py` — every control and why it exists.
- `/janitor-auto-commit-on`, `/janitor-auto-commit-off` — the switches.

## Checklist

Copy this checklist and track your progress:

- [ ] Run the status command
- [ ] Show its lines as printed
- [ ] Explain any `skipped:` reason that matters to the user
