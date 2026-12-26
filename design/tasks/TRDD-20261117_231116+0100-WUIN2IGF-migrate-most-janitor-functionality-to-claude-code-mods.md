---
trdd-id: WUIN2IGF
title: Migrate most janitor functionality to Claude Code mods
column: dev
status: tasked
created: 2026-11-17T23:11:16+0100
updated: 2026-12-26T05:46:27+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-17T23:11:16+0100
eht: [A42NUWKO, HYHUEHDK, B5EPNXD9, V69O716G, OM29HYP7]
---

# Migrate most janitor functionality to Claude Code mods

Owner 2026-11-17 (verbatim): "convert those issues into TRDDs to solve all those issues and improve the whole janitor system migrating to mods most of its functionalities. but those TRDDs must be written now and handled later."

## Goal
Improve the whole janitor by moving most of its functionality out of the cron heartbeat, the dispatcher stub and the terminal-typing clear chain, and into Claude Code mods, where hooks and panes run inside the harness without keystrokes or a session-scoped cron. Several open issues (the clear chain, the goal re-send, heartbeat noise in the agent conversation) involve that outside-in design; that this design is their cause is a hypothesis for the inventory to test, not a finding.

## First step, inventory only
Classify each item below as: move to a mod hooks module, move to a mod pane or band, or stay as is, with the reason for each.
- the hooks in hooks/hooks.json;
- the heartbeat detectors in scripts/detectors/ (about 80);
- the skills in skills/ (about 65);
- the status and token meters (janitor-show-global-status, janitor-token-report, janitor-token-attribution).

## Known state
- The secret shield in hooks/secret-shield/ is already a mod, not yet wired (TRDD-2V7OAUPE).
- Prior mod cards: TRDD-M7RALXUW (probe of what a mod can do, complete), TRDD-R9NLNV3W (liveness mod), TRDD-I6FUQ4SD (daemon reader for mod-liveness state files and pruning of ended session files), TRDD-8FYNVBWL (hand the 3-pillars rules, detectors and hook over to the 3-pillars plugin).
- Mod terms: read the skill mods-expert-developer-plugin:mods-doc-mods-overview before the inventory.

## Done means
The inventory table is written, each row has a decision and a reason, and one follow-up card per move exists. This card does no migration itself.

Owner 2026-11-17: written now, handled later; the secrets-shield scanner (TRDD-BAQB9SYO) has priority.

## Approval log

- 2026-11-17T23:11:16+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner order 2026-12-23 and decisions

Owner 2026-12-23 (verbatim): "I told you to migrate all possible scripts into mods, so the janitor would reduce the external scripts to a minimum. But I still see a lot of calls to external scripts. I understand that the janitor daemon is a global process, so it does not depend on a specific claude instance, and cannot be a mod. But everything else you can migrate from scripts to mods, just do it."
This replaces "written now, handled later": the migration starts now, on branch feat/mods-migration, and does not hold back the release of the finished fixes.
Count on 2026-12-23: hooks.json starts 21 Python hooks. Over 24 hours release 3.13.3 started about 164,000 hook processes on this Mac (134,262 before tool calls, 23,069 after them, 3,920 for prompts, 2,656 at turn ends). The next release brings that to about 31,000. Goal of the migration: near zero.
Decision: all 21 hooks move into the mod. Cards: TRDD-A42NUWKO (tool calls), TRDD-HYHUEHDK (prompts, turn ends, subagents), TRDD-B5EPNXD9 (session start and end, file watch).
Decision: the heartbeat stops being a cron prompt. TRDD-OM29HYP7 covers it: the 79 detectors are Python scans of a project or of the machine, so the daemon runs them for every open project, and the mod of each session shows a finding and starts a turn only when there is work.
Decision: skills that only run a script become mod commands and tools: TRDD-V69O716G.
What stays outside a mod, with the reason: the daemon and what it runs (global, no session), memgrep (a Rust program that several projects use), the git commit hooks (git starts them, not Claude Code), and the release script (runs by hand).
Order: tool calls first, because they are 96 percent of the process starts.
Correction, same day: the count of 164,000 is an estimate. It multiplies the tool calls, prompts and turn ends found in the transcripts by the hooks of release 3.13.3, as if every session ran that release, and leaves out session and subagent hooks. The 21 hook entries are backed by 27 Python scripts, because one entry runs seven guards.
Open point: the 79 heartbeat detectors stay Python scripts that the daemon starts. Each one is to be checked: what looks only at the session or at a few project files can move into the mod, what scans the machine, the network or a whole project stays with the daemon.
State 2026-12-23 18:15: all three hook groups are built and committed on feat/mods-migration, none is wired in. Next: (1) a fresh builder closes the open guard points (TRDD-A42NUWKO), (2) the daemon parts of TRDD-B5EPNXD9 and TRDD-HYHUEHDK in Python, (3) wire the three groups into hooks/janitor-mods.ts, remove the hooks.json entries, the Python hooks and their tests, (4) the heartbeat (TRDD-OM29HYP7), (5) the skills (TRDD-V69O716G).

## Wiring decisions 2026-12-23

1. All three groups go into hooks/janitor-mods.ts in one step, and all 21 entries of the hooks key of hooks.json go in the same commit. Both together would judge each call twice.
2. Order inside an event: nudge, harness-command, then the group that owns the event. The prompt handler of the turns group stands outside contained() and has its own catch: after a throw a private text must not reach Claude.
3. YAML files (guards report, decision 1): when the small reader cannot follow a file, the edit is allowed if every top-level line of a guarded setting is the same in the old and the new text; else it is refused with the reason. This ends the refusal of sound files (8 of 11 forms). It can be weaker than Python only for a file that no YAML parser reads. Accepted, because pnpm and yarn refuse such a file too.
4. Turn-end commit: the mod writes the request of scripts/lib/commit_requests.py and falls back to the Python worker as designed on TRDD-HYHUEHDK.
5. Silent loss of the guards: a Claude Code build older than 2.1.353, mods switched off, or an organisation that blocks classic events would leave a session without any guard and without a word. The mod writes one stamp per session, .janitor/state/mod-alive/<session id>, at session start and again at a prompt. The heartbeat (dispatch.py) prints one line when its own session has no stamp, with the minimum version and the three causes. This is the only new Python.
6. The Python hooks and their tests are deleted in a second commit, after the wired mod has passed its tests and a live check, so that one revert brings them back.
7. _OAUTH_RECOVERY_GRACE_S becomes 0 with the first commit.

## Before the mods branch is published

2026-12-25: the secret scan of feat/mods-migration names 17 lines in 3 older commits: 0671532ba (hooks/tests/guards-world.ts), f122ca910 (fixture post-edit-safety.ts) and f8fc9bdf9 (fixture pre-tool-token-budget.ts). They are test fixtures. Most rows show option names beside plain numbers, and ssh public keys in attack examples; that every value is made up is likely but not checked value by value, so check that first. The scan blocks a publish, so they need made-up values that it accepts, in the files and in those unpushed commits. A public key is not a secret by itself, but the scan does not know that.

## Leftovers taken over 2026-12-26

2026-12-26 before the Python SessionStart hook is deleted: no TypeScript port of its _migrate_local_design was found on the mods branch (found while closing TRDD-TAPZ5XNV). Port it or decide to drop it.
