---
name: janitor-resume
description: Wake the current Claude Code session NOW after a rate-limit, or when the keep-going cue is pending, without waiting for the next heartbeat cron fire. Runs the janitor dispatcher stub immediately and handles its stdout per the janitor-heartbeat-protocol rule, so a pending [janitor-resume] cue fires in seconds instead of up to 30 min (the SLOW cron floor). Typed automatically by the daemon rate-limit wake (opt-in), or by you with /janitor-resume to wake the session / fire a heartbeat on demand. Trigger with /janitor-resume, or by asking to resume now.
---

# Janitor resume

## Overview

After a rate-limit the REPL returns to **idle**. The only thing that wakes an idle
session is the janitor heartbeat cron fire, and on an idle session that cron has demoted
to the SLOW floor `*/30`, so the first wake can be **up to 30 minutes** away. This skill
is the push: it runs the dispatcher stub **now**, which re-enters the existing
rate-limit recovery phase (`dispatch.py::_phase_rate_limit_recovery`) and the keep-going
nudge (`dispatch.py::_phase_keep_going_nudge`), so a pending `[janitor-resume]` cue
fires in seconds.

It adds **no resume logic of its own**: running the stub runs the exact same code the
cron fire would have run (the pending-background-agent listing, the marker-mimicry
sanitization). It just runs it sooner.

## When to use

- The daemon rate-limit wake (`DAEMON_RATELIMIT_WAKE_ENABLED`, default off) typed
  `/janitor-resume` into this pane after the rate limit lifted.
- You type `/janitor-resume` to wake the session immediately, or to fire a heartbeat on
  demand (with nothing pending it degrades to a normal heartbeat, harmless).

## Instructions

1. **Run the dispatcher stub** and handle its stdout per the janitor-heartbeat-protocol
   rule (in `~/.claude/rules/`), exactly as a `[janitor-heartbeat]` cron fire would:

   ```bash
   uv run --script --quiet "${CLAUDE_PLUGIN_DATA}/dispatcher-stub.py" 2>&1
   ```

2. **Act on the stub's output per the heartbeat protocol.** The relevant case here is a
   bare `[janitor-resume]` line followed by a directive line: resume the pending task
   the directive names (read its STATE block first, as the directive says). If the stub
   prints nothing, there was nothing pending: reply with the empty string (the
   zero-output contract) and stop. Surface any other marker lines verbatim and act on
   them per the protocol.

If the janitor-heartbeat-protocol rule is not loaded, still run the stub and act on a
line that is exactly `[janitor-resume]` (resume the pending task; the next lines carry
the directive); warn that the rule is missing.

## Output

Whatever the resume cue directs (typically: continue the pending TRDD), or nothing when
the stub was quiet. This skill starts a fresh working turn; it writes no files of its
own.

## Scope

ONLY runs the dispatcher stub for THIS session and acts on its markers. Does NOT change
any plugin config, does NOT disarm the heartbeat, does NOT touch other sessions, does
NOT compact or clear the context.

## Resources

- `${CLAUDE_PLUGIN_DATA}/dispatcher-stub.py` — the auto-rolling stub this skill runs.
- `~/.claude/rules/janitor-heartbeat-protocol.md` — the marker-handling protocol.
