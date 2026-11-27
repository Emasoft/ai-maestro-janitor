---
trdd-id: 5AFVXQKS
title: Remove the janitor compaction, clear, resume, handoff and cache-expiry machinery and leave Claude Code auto-compact alone
column: design
status: tasked
created: 2026-11-27T10:39:43+0100
updated: 2026-11-27T10:39:43+0100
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
approval-datetime: 2026-11-27T10:39:43+0100
---

# Remove the janitor compaction, clear, resume, handoff and cache-expiry machinery and leave Claude Code auto-compact alone

Owner order 2026-11-27 (verbatim): "afterr all this time the janitor compaction is still a failure. the new session has no memory, no goal, no todo list,it remembers no instructions or warnings, and does not even know were to resume the work. At this point just remove the compaction functionality from the janitor. just replace it with a call to the standard /compact command, so it will trigger the harness built it compaction, annd nothing else. remove all the commands like resume, or the hooks to handoff, or the emergency compaction hooks or the /clear commands. even the expired cache checks must be remived from the plugin, along with the auto compaction triggered by the cache expiration. restore the original plain auto compact functionality of claude code, no strings attached. There are already 2 mods i've installed that will handle the cache expiration, so the janitor can stop handling that things."

Scope (inventory 2026-11-27, to be confirmed by a full sweep before deleting):
- hooks/hooks.json entries: PreCompact pre-compact-handoff.py, PostCompact post-compact-resume.py, SessionStart on-session-start-cold-cache-clear.py and on-session-start-post-clear-compact.py, plus the clear, handoff, summarizer, reload-ack and keepalive steps inside on-session-start.py.
- skills: janitor-compact-context, janitor-handoff-and-clear, janitor-write-handoff, janitor-resume; the shrink-first path of janitor-reload-plugins.
- scripts: clear_trigger.py, compose_agent_handoff.py, external_handoff_clear.py, handoff_clear_verify.py, jev_compact.py, llm_ext_compact.py, resume_trigger.py, summarize_previous_session.py, daemon_keepalive_entry.py, keepalive_install.sh; lib cold_cache_clear_task.py, cold_cache_compact.py, external_clear.py, handoff_files.py, jev_compaction.py, jev_compaction_lane.py, keepalive_boot.py, keepalive_stage.py, launchd_keepalive.py, llm_ext_summary.py, orphaned_resume.py, reload_shrink.py; detectors orphaned-resume-flag.py; the dispatch.py compact-resume phase and the [janitor-resume] token; daemon tasks for idle clear, cold-cache clear and keepalive; the context guard and compaction floor gate; the plugin.json options for these.
- Replacement: where the janitor still needs to shrink context it calls the standard /compact command and nothing else.
- Claude Code's own auto-compact stays on (autoCompactEnabled true in user settings, measured 2026-11-27); the janitor sets nothing on it.
- Rules and docs that tell agents about these features (janitor-heartbeat-protocol [janitor-resume] row, CLAUDE.md, wikimem pages) are updated in the same release.

## Acceptance
- [ ] sweep of every reference (code, hooks.json, skills, commands, plugin.json options, rules, docs, tests) recorded on this card before deletion
- [ ] all listed functionality removed; deleted files committed first so git can restore them
- [ ] the only compaction action left in the janitor is the standard /compact command
- [ ] lint (ruff, mypy, pyright) clean and the affected test files pass; the full suite runs at the pre-push gate
- [ ] released through scripts/publish.py and installed locally

## Approval log

- 2026-11-27T10:39:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
