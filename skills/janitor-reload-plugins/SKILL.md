---
name: janitor-reload-plugins
description: Run /reload-plugins --force for this Claude Code session so freshly auto-updated plugin hooks/skills take effect, without the human typing it. Invoke on a [janitor-reload] heartbeat marker, or when plugin code changed on disk and the session must pick it up. SOFT by default (enqueues after the turn); --hard interrupts now. Trigger with /janitor-reload-plugins [--hard].
---

# Janitor reload-plugins

## Overview

After the global janitor daemon auto-updates the plugin (a new GitHub release),
the cron stub rolls to the new code on its next fire, but the RUNNING session is
still using the OLD cached hooks and skills until `/reload-plugins` runs. The
heartbeat surfaces a bare `[janitor-reload]` marker for exactly this — but the
agent cannot run a built-in slash command via the Skill tool (it refuses
`/reload-plugins`, `/compact`, `/clear`). This skill is the working path. It asks the
janitor's own tool `mcp__ai-maestro-janitor__run` (hooks/harness-command) to run
`/reload-plugins --force` inside the harness; only where that tool is not loaded it
types the command into this session's own terminal pane (iTerm via osascript, or tmux
via `send-keys`). `--force` is ALWAYS sent (user directive 2026-07-10): without
it, a plugin whose code is mid-use can refuse the reload and silently stay on the
old cached version.

Reloading plugins does NOT discard the conversation — it swaps plugin code in place.

**It may stop background agents that are running** (#461). One report: a workflow
agent ended seconds after a reload and lost its test run (read from the times, not
reproduced). One observation the other way: an ordinary background agent survived a
reload. Until that is settled, treat a running agent as at risk. The heartbeat holds
`[janitor-reload]` back while it sees agents running.

**But something else IS lost: agents from plugins the reload did not rescan.**
MEASURED 2026-08-29 (TRDD-HREGVXYP): a reload fired for ONE updated plugin reported
`1 plugin · 1 skill · 43 agents` and the harness then dropped **36 agent types across
nine ENABLED plugins** — including all three this plugin dispatches to
(`janitor-memory-subconscious-agent`, `janitor-repair-agent`,
`janitor-security-agent`), plus `fable-advisor:advisor` and every CPV agent. The
registry is REPLACED by what the rescanned plugin contributes, not merged into what
was already registered.

Nothing is uninstalled — `enabledPlugins` is untouched and every agent file is still
in the plugin cache — but for the rest of the session those agents cannot be spawned.
So a reload has TWO costs, not one: the prompt-cache invalidation (the next turn
re-caches the whole conversation at write price), and this capability loss. Weigh
both before reloading a session that still has agent work to dispatch; a restart
restores the registry.

**If agents go missing after a reload, do NOT reload again to fix it** — that is the
operation under suspicion, and `janitor-heartbeat-protocol`'s "no `ai-maestro-janitor:*`
agents listed ⇒ the plugin is unavailable, try `/reload-plugins`" branch misreads this
case and sends you in a circle. Check `enabledPlugins` in `settings.json` and the
plugin cache's `agents/` dir: both intact means the install is fine and only the
session's registry is thin.

## When to use

- A `[janitor-reload]` heartbeat marker appeared (the daemon auto-updated the
  plugin; the session must reload to use the new hooks/skills).
- You changed plugin source on disk this session and need it live.
- The user asks you to reload plugins.

Not while background agents of your own are still running: wait for them to finish.
If the user asks anyway, tell them the reload may stop those agents and let them decide.

## Instructions

1. **Call the tool `mcp__ai-maestro-janitor__run`** with `command` set to
   `reload-plugins` and `args` set to `--force`, as the LAST call of the turn. It
   runs the command inside this process, in any terminal, with no typing. Emit one
   short line like *"Reloading plugins to pick up the update."* first, then call it:
   - A `queued: /reload-plugins --force ...` answer → END YOUR TURN IMMEDIATELY and
     call no more tools: the reload runs once the turn ends and the session is idle.
     Do not report an outcome, it has not run yet.
   - A refusal (the janitor kill switch, `harness-command-off.flag`, or any other
     reason) → tell the user the reason in one line and stop. Do NOT go on to the
     script: the refusal is the answer, and the script would go around the switch.

   `--hard` belongs to the script. The tool needs none: the turn that asks for the
   reload is the turn that ends.

2. **Only when that tool is not in your tool list, run the backing script** (fires
   the detached /reload-plugins at this pane after a short delay). The default is
   SOFT (TRDD-0GPQROC1): the command is typed without ESC, so it enqueues and runs
   after the current turn ends — the turn is not cut short. That protects the turn
   only, not background agents (see Overview). Add `--hard` only when the reload
   must happen NOW at the cost of the in-flight turn:

   ```bash
   # SOFT (default): enqueue /reload-plugins --force (no ESC — runs after the
   # current turn ends; background agents still running then may be stopped)
   uv run --script --quiet "${CLAUDE_PLUGIN_ROOT}/scripts/reload_trigger.py"

   # HARD (opt-in): ESC → /reload-plugins --force (interrupts the current turn;
   # a reload is rarely that urgent)
   uv run --script --quiet "${CLAUDE_PLUGIN_ROOT}/scripts/reload_trigger.py" --hard
   ```

   Read the one-word result:
   - `RELOAD_FIRED` → the reload is queued at your pane (iTerm or tmux); proceed to
     step 3.
   - `NO_ITERM` → this session is not in an automatable terminal (iTerm or tmux),
     so self-trigger isn't available. Tell the user: *"Plugins were auto-updated —
     please run `/reload-plugins --force` now (auto-trigger works in iTerm and tmux)."*
     Then stop.

3. **END YOUR TURN IMMEDIATELY.** The script fired a *detached* keystroke sender
   that, after ~2 s, types `/reload-plugins --force` to your pane. In SOFT mode
   (the default) the command enqueues and runs the moment your turn ends — so
   stopping now is what makes it run promptly. Emit one short line like
   *"Reloading plugins to pick up the update."* and stop. (In `--hard` mode the
   ESC interrupts your in-flight turn anyway, but a clean stop is better.) After
   the reload the conversation continues normally.

## Output

One short line to the user, then the turn ends. Side effect with the tool: the
command waits in the harness until the session is idle, then runs. Side effect with
the script: a detached keystroke sender (osascript in iTerm, `tmux send-keys` in
tmux) types `/reload-plugins --force` into this session's own pane — SOFT mode
(default) sends no ESC (enqueue, runs after the current turn ends), `--hard`
prepends a raw ESC (interrupt now).

## Done when (terminating conditions)

This skill fires once and ends the turn — it never loops or polls. It is complete
when ONE of these holds:

- [ ] **queued** — `mcp__ai-maestro-janitor__run` answered `queued: ...`: the one
  short line is out, END THE TURN IMMEDIATELY (call no more tools). STOP.
- [ ] **refused** — the tool refused: tell the user its reason, then STOP. The
  script is not a second try.
- [ ] **RELOAD_FIRED** — `reload_trigger.py` queued the detached
  `/reload-plugins --force` at this pane: emit one short line (e.g. "Reloading
  plugins to pick up the update.") and END THE TURN IMMEDIATELY (call no more
  tools). STOP.
- [ ] **NO_ITERM** — not in an automatable terminal (iTerm/tmux), or `osascript`
  unavailable: tell the user to run `/reload-plugins --force` manually, then STOP.

## Being at the keyboard is not an outcome

There is no `USER_PRESENT` result, and typing while this runs cancels nothing
(owner directive 2026-08-02). Presence is handled one layer down, by the injector:
it waits for an empty input field, stops the instant a key is pressed, pushes the
send 8 s further out on every keystroke, and **never stops trying**. So a reload
fired while you are mid-sentence lands a few seconds after you finish, instead of
being abandoned. Do not add a presence check on top of it.

## Error handling

- `NO_ITERM` → not in an automatable terminal (iTerm/tmux); ask the user to run
  `/reload-plugins --force` manually. The script also rolls the reload ack back on
  this path, so a later heartbeat re-emits `[janitor-reload]` — the reload is not
  silently forgotten just because it could not be typed.
- The script never blocks: it returns immediately and the keystrokes fire detached.
- If no automatable terminal is detected (e.g. plain Apple Terminal / VS Code, or
  `osascript` unavailable on non-macOS), the keystroke send degrades — ask the
  user to `/reload-plugins --force` manually.

## Scope

ONLY triggers `/reload-plugins` on THIS session's own pane (matched by
`$ITERM_SESSION_ID` UUID in iTerm, or `$TMUX_PANE` in tmux — never other panes, so
concurrent Claude instances are untouched). Records NO state, writes NO files,
does NOT change plugin config, does NOT disarm the heartbeat, does NOT touch other
sessions.

## Resources

- `mcp__ai-maestro-janitor__run` — the tool of hooks/harness-command, the first
  choice; off with `~/.claude/janitor-control/harness-command-off.flag` or the
  janitor kill switch.
- `${CLAUDE_PLUGIN_ROOT}/scripts/reload_trigger.py` — backing script (fires the
  detached /reload-plugins send; soft/enqueue by default, `--hard` for ESC-now), for
  sessions without that tool.
