---
name: janitor-auto-commit-on
description: Turns the janitor's turn-end auto-commit back on in this project after a /janitor-auto-commit-off, by clearing its pause and its permanent opt-out. Idempotent. Callable by any agent mid-task once the uncommittable work is done. Trigger with /janitor-auto-commit-on, "resume auto-commit", "turn auto-commit back on", "commit every turn again".
---

# Janitor auto-commit on

## Overview

Clears the pause and the permanent opt-out that `/janitor-auto-commit-off` set in THIS project,
so the janitor commits the repo again at the end of every main-agent turn (TRDD-NK0MF1P1). A
pause also ends on its own (TTL or session end); this skill ends it now.

It does not commit anything itself: the next turn end makes the next checkpoint, with every
control still applied (secret shield, merge or rebase in progress, index lock, running workers).

## Prerequisites

- The project folder is inside a git repository.

## Instructions

1. Clear the pause and the opt-out:

   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py" on --by "<who you are>"
   ```

2. Report the line it printed. Act on a `Note:` line if there is one: the machine-wide switch is
   off (`auto_commit_cli.py config set enabled on`), or a `.no-auto-commit` file at the repo root
   still opts the repo out (delete it to commit here).

## Output

One line, `Auto-commit: ON in <repo> (cleared the pause by <who>).` or `(it was already on).`,
plus a `Note:` line when something else still keeps commits off. The event is written to
`.janitor/logs/auto-commit.log`.

## Error Handling

- The folder is not inside a git repository → exit 2, `error: ... is not inside a git repository`.
- A corrupt settings store is rewritten by this command (runs skip while it is unreadable).
- Re-run while already on → idempotent, `(it was already on)`.

## Examples

```text
User: /janitor-auto-commit-on
User: the secret work is done, resume auto-commit
User: turn auto-commit back on in this repo
```

## Scope

ONLY this project's pause and opt-out. It does not change the machine-wide setting, other
projects, or any commit.

## Resources

- `${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py` — the switch.
- `${CLAUDE_PLUGIN_ROOT}/scripts/lib/auto_commit.py` — every control and why it exists.
- `/janitor-auto-commit-off`, `/janitor-auto-commit-status` — the other two switches.

## Checklist

Copy this checklist and track your progress:

- [ ] Clear the pause and the opt-out
- [ ] Act on any `Note:` line
- [ ] Report the one-line result
