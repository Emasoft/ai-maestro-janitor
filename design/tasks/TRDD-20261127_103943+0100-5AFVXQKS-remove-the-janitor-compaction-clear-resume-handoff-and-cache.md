---
trdd-id: 5AFVXQKS
title: Remove the janitor compaction, clear, resume, handoff and cache-expiry machinery and leave Claude Code auto-compact alone
column: todo
status: tasked
created: 2026-11-27T10:39:43+0100
updated: 2026-12-27T16:05:29+0100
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
- 2026-12-25T09:28:50+0100 — column → dev by main-agent@ai-maestro-janitor.
- 2026-12-25T11:54:18+0100 — column → todo by main-agent@ai-maestro-janitor.

## Decisions 2026-11-27

Inventory: reports_dev/sonnet-worker/20261127_111441+0100-compaction-removal-inventory.md (main-agent read of sections 0-1). Its importer lists come from grep sweeps against the tool contract, so every module deletion below is preceded by tldr impact/references on that module in the increment that deletes it. Decisions (main-agent reading of the owner order, open to owner veto): (D1) [janitor-resume] and the /janitor-resume skill stay ONLY for the two non-compaction emitters: rate-limit recovery (dispatch _phase_rate_limit_recovery, daemon _resume_wake_pass, default off) and the keep-going nudge; their compaction and clear emitters (_phase_compact_resume, _phase_late_summary_drift, _phase_clear_resume, clear_trigger, resume_trigger, post-compact-resume push, reload shrink chain) go, and the skill text loses every compaction line. (D2) dispatch argv --run-cold-cache-clear is answered with a non-zero exit and a message, never a silent full heartbeat, because the ai-maestro server may still call it. (D3) external_clear.newest_owner_message and the session_continuity helpers the keep-going nudge uses move to a kept module first; the resume-directive bits of the nudge go. (D4) janitor-agent keeps autoCompactWindow as a per-launch passthrough (it sets nothing by itself). (D5) keepalive files are daemon supervision, all KEEP (inventory trap a). (D6) the reload-ack generation dedupe stays; only the shrink-first path of janitor-reload-plugins and reload triggers goes. (D7) scope adds the inventory F10 list (janitor-expand skill, post-model-switch hook, jevctx vendored lib, session_continuity, transcript_roles, jev_condense/expand/shadow_log, handoff_clear_verify, compose_agent_handoff, token-budget compact grace, session-staleness capture, dispatch summary-hold, orphaned_resume lib and detector). (D8) no call site shrinks context after the removal; if one is ever needed it types the standard /compact through terminal_trigger.send_self_command, nothing else. Increments: A unhook (hooks.json, skills, plugin.json options, daemon task, dispatch phases, stop and pre-tool guards, argv refusal) with tests converted, no file deleted; B move the shared helpers (D3); C delete modules with zero importers left, each checked with tldr impact; D docs, rules, wikimem supersede, machine leftovers; then release.
A1 landed in a98b0732e (hooks.json entries, four skills, cold-cache daemon task, options, argv refusal). The worker broke the tool contract while writing the refusal test, its docstring, janitor-resume SKILL.md and its report; the main agent reviewed the diff, ran ruff, pyright, both JSON parses, test_dispatch_phases.py (284 passed) and the changed test files, and accepted the content. Server check (main agent, ~/ai-maestro/lib/cold-cache-clear.ts:75-125): the lane runs only when AIM_COLD_CACHE_CLEAR=1, detects the launcher by the string run-cold-cache-clear in the newest cached dispatch.py, and treats a non-zero rc as a log line (beat rc=N), never a failure; so exit 2 is safe. Follow-up for the server owner: retire that lane. Dangling references to the deleted skills remain until A2 (idle-clear nudge, stop-hook clear, context guard, user_intent, plugin.json option texts, README).
- Step B done 2026-11-28: the nudge's owner-message reader and its age, timestamp and quote helpers moved to the new kept module scripts/lib/owner_message.py; dispatch.py imports it at its three sites. D3 deviation: the lineage-record read (session_continuity.owner_record) was dropped, not moved, because its only writer (clear_fields with a state dir) ran from the unhooked post-clear SessionStart hook, so nothing kept writes owner-messages/ any more. Leftover state-dir owner-messages/*.json files join step D's machine leftovers. Verified: tests/test_dispatch_phases.py plus tests/test_owner_message.py 202 passed; the new and old readers agreed on 25 of 25 real transcripts; ruff, mypy and pyright clean.
- 2026-11-28: step C done (a5bca9843; full suite 18393 passed, pyright, mypy, ruff clean). The release goes out now under the owner's order "i need the new janitor published and installed asap!", with step D still open: docstrings in kept code (jsonl_walk, transcript_roles, transcript_redact, cron_period, terminal_trigger, token_meter, orphaned_memory_maint, state pane-key docstring, on-session-end) that name deleted modules; README; rules and the heartbeat-protocol row; wikimem pages; machine leftovers (owner-messages/*.json, resume flags). Follow-up: the daemon still writes daemon-wake-covered.ts, which nothing reads after step C. Step A2's own verification (629 passed in 25 files) was partial; the full suite caught the gaps, fixed in 3988938d5.

## STATE

Step D defect found 2026-11-29 (verified at HEAD): claudemd_queue.drain_if_queued() has no caller left; its only caller was scripts/hooks/post-compact-resume.py (line 864 before a5bca9843), which step C removed, so scripts/detectors/claudemd-migration-queue.py now queues a CLAUDE.md wikimem-index write that nothing performs, and its proposals (fastedit TRDD-D2PY6EQT) would rewrite CLAUDE.md on approval and reset every session's prompt cache. The queue ALSO failed to drain before 3.10.0 (fastedit saw it recurring since 2026-09-14 and CLAUDE.md unchanged after a 3.9.9 compaction), for a cause not yet found. Fix in step D: retire the queue detector and its proposal, or give the write a consumer that runs at a moment that already pays the invalidation; first find why it did not drain on 3.9.9.
- 2026-12-24, decided for step D: the queue is retired, not given a new consumer. scripts/detectors/claudemd-migration-queue.py and scripts/lib/claudemd_queue.py only record that CLAUDE.md is stale and print that it 'will drain on next compaction'; nothing in scripts/ or hooks/ calls drain_if_queued (checked again today). A new consumer would write CLAUDE.md by itself and reset the prompt cache of every session, which the owner wanted to stop. Why it did not drain on 3.9.9 no longer matters once the code is gone. The index can still be written by hand (claudemd_slim.py). In the same step: remove what is left without a caller in scripts/lib/transcript_roles.py after the handoff code went (is_heartbeat_reply, is_heartbeat_status_reply, heartbeat_run_key, each checked with tldr references first). This also ends the test owed on the archived TRDD-IYNS7H83 (its bracket-tag rule had no test against real dispatcher output). Start after the storm watch worker has finished with dispatch.py.
2026-12-25: step D starts after the release, not before it: each removal is a full-suite risk that would only show inside publish.py. The worker was stopped partway. Its change (queue detector, library and test deleted, dispatch.py entries removed) is saved as reports_dev/main-agent/step-d-partial-20261225.patch and the worktree is back at HEAD. Still to do in step D also: the daemon write of daemon-wake-covered.ts, which nothing reads any more.

## Leftovers taken over 2026-12-26

2026-12-26 more leftovers for step D, found while closing the replaced cards: scripts/lib/session_title.py:110-123 still reads the newest .janitor/state/agent-handoff*.md of any session to build a title, and nothing writes those files any more (the mods branch has the same reader in hooks/turns/presence.ts); stale comments about the removed clear in scripts/lib/terminal_trigger.py, scripts/lib/user_intent.py:178-181 and tests/conftest.py:104-108.
2026-12-27, taken over from 1BF2XSHM: the old state files that nothing writes or reads any more join the machine leftovers of step D: late-summary-noted-*.txt (15 in .janitor/state of this project today), clear-successor-*.txt, late-summary-skip files, and the late-summary-held keys in the seen file of the drift lines. From VZT4MY0T: its open question about the context-usage and token-spike warnings before a tool call was never answered by the owner; those warnings stay as they are.
