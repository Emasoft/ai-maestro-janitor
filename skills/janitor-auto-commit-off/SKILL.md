---
name: janitor-auto-commit-off
description: Pauses the janitor's turn-end auto-commit in this project before an agent does something that must not be committed (secrets work, a half-done migration, an experiment). Needs a reason and records who paused and when. It turns itself back on after a TTL (default 2 h, at most 24 h) or when the session ends, so a forgotten off never leaves commits disabled; --permanent is the per-project opt-out. Callable by any agent mid-task. Trigger with /janitor-auto-commit-off, "pause auto-commit", "stop committing every turn", "do not commit this".
---

# Janitor auto-commit off

## Overview

The janitor commits the project repo at the end of every main-agent turn (TRDD-NK0MF1P1): a
why-less checkpoint with the trailer `Auto-commit: ai-maestro-janitor`. This skill pauses that in
THIS project. Any agent may call it mid-task, and must call it BEFORE it makes the change that
must not be committed.

A pause always ends: after `--ttl` (default 2 h, at most 24 h), or with `--until-session-end`
when this session ends (and at most after 24 h). `--permanent` is the per-project opt-out
instead: it has no expiry, `/janitor-auto-commit-status` shows it, and only
`/janitor-auto-commit-on` clears it. The switch never touches your own `git commit`s.

## Prerequisites

- The project folder is inside a git repository.

## Instructions

1. Pause, with a real reason and your own name (main agent, or your worker name):

   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py" off \
     --reason "<what must not be committed, and why>" \
     --by "<who you are>" --session "${CLAUDE_SESSION_ID}"
   ```

   Add at most one of: `--ttl 30m` (any duration from 60 s to 24 h), `--until-session-end`,
   `--permanent`. A worker without the Skill tool runs the same line with the plugin path
   its prompt gives.

2. The command waits up to 2 minutes for a checkpoint run that started before the pause. When it
   returns with exit 0, no change you make from now on can be committed by the janitor. Exit 1
   means such a run was still going; it can only commit changes made before the pause.

3. Report the one line it printed. When the work is done, run `/janitor-auto-commit-on`, or let
   the pause expire.

## Output

One line, for example `Auto-commit: PAUSED in <repo>: paused by main-agent at <time> until
<time>, 120 min left: <reason>.` The event is also written to `.janitor/logs/auto-commit.log`.

## Error Handling

- No `--reason`, or `--permanent` together with `--ttl` or `--until-session-end` → exit 2.
- A duration under 60 s or over 24 h → exit 2, `error: a pause lasts 60 s to 86400 s, got ...`.
- `--until-session-end` without a session id → exit 2.
- The folder is not inside a git repository → exit 2, `error: ... is not inside a git repository`.

## Examples

```text
User: /janitor-auto-commit-off I am about to paste the staging credentials into a fixture
User: pause auto-commit until this session ends, I am trying a risky refactor
User: stop committing every turn in this repo for good
```

## Scope

ONLY this project's pause or opt-out. It does not touch other projects, the machine-wide setting
(`auto_commit_cli.py config set enabled off`), git history or the index, and it never removes a
commit already made.

## Resources

- `${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py` — the switch (`off`, `on`, `status`, `config`).
- `${CLAUDE_PLUGIN_ROOT}/scripts/lib/auto_commit.py` — every control and why it exists.
- `/janitor-auto-commit-on`, `/janitor-auto-commit-status` — the other two switches.

## Checklist

Copy this checklist and track your progress:

- [ ] Pause BEFORE making the change that must not be committed
- [ ] Give a real reason and your own name
- [ ] Check the exit code (0 = no later change can be committed)
- [ ] Turn it back on, or let it expire, when the work is done
