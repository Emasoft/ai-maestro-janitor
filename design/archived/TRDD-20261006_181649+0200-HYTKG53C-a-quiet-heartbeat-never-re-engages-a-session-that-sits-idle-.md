---
trdd-id: HYTKG53C
title: A quiet heartbeat never re-engages a session that sits idle with work still in flight
column: complete
status: archived
created: 2026-10-06T18:16:49+0200
updated: 2026-12-26T06:19:54+0100
current-owner: main-agent@ai-maestro-janitor
created-by: lean-worker#cd372946-645f-4e16-a8a0-7013e0d8c5b6
task-type: bugfix
min-approval-requirement: none
assignee: lean-worker#cd372946-645f-4e16-a8a0-7013e0d8c5b6
mandate: true
mandated-by: none
approved: true
approval-judge: lean-worker#cd372946-645f-4e16-a8a0-7013e0d8c5b6
approval-datetime: 2026-10-06T18:16:49+0200
parent-trdd: K60FT7PJ
derived: true
derived-kind: eht
implementation-commits: [79255d6e]
---

# A quiet heartbeat never re-engages a session that sits idle with work still in flight

## Problem
A quiet heartbeat fire makes the session reply only 'janitor heartbeat' with no tool calls, so a session that sits idle with work still in flight is never re-engaged. Idle-after-quiet is compliant behavior under the shipped rule, not agent misbehavior.

## Evidence (from reports/continuity-build/20261006_180000+0200-k60ft7pj-ownership-measure.md)
- VERIFIED dispatch.py:1055-1073 _emit_quiet_if_idle prints [janitor-quiet] iff no action decision fired (called from the terminal no-action exit ~4574).
- VERIFIED dispatch.py ~1541 _phase_background_worker_progress prints a note only for in-flight background workers (TRDD-I63GQJTK); no-op for an idle session.
- VERIFIED rules/janitor-heartbeat-protocol.md:21-27 (reply exactly 'janitor heartbeat', no tool calls) and :42 (table row).
- VERIFIED no existing phase detects 'idle with in-flight work'; resume flags are consumed only by the compact/clear resume phases and sweepers.
- Observed 2026-10-06: a 29 min idle case. The guardian cannot see it: the transcript advances on each quiet fire, so the session reads as healthy.
- Any cue must use the existing [janitor-resume] token or the rule text must change. Cheap interim: _emit_quiet_if_idle emits [janitor-resume] when an unconsumed resume flag exists (overlaps card 1).

## Approval log

- 2026-10-06T18:16:49+0200 — MANDATE issued by lean-worker#cd372946-645f-4e16-a8a0-7013e0d8c5b6 (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-10-09 STAYS in testing (board drain, wave 3; fix commits are ancestors of the v3.8.11 tag and the card's tests pass on a re-run by the assessing worker). Field event not yet seen: an idle session in a pane the owner is not typing in receiving a resume within two fires; the 49 'keep-going: nudge emitted' lines are proxies. Assessment: reports/board/20261009_232631+0200-wave3-batchG.md.
2026-10-10 DETECT (board drain step iv): NO DETECT POSSIBLE: whether an idle session received and acted on a resume is not logged; the 'keep-going: nudge emitted' line in .janitor/logs/dispatch.log (dispatch.py:4228) is a proxy only.
2026-10-10 03:51 the step (iv) line 'NO DETECT POSSIBLE: receipt not logged' needs a second look: the daemon does log every resume injection as FIRED or FIRE-FAILED (107 failed, 23 fired since 2026-10-07T18:24; TRDD-C0RSMPRG). Whether one of those lines is this card's awaited event has not been judged.
- 2026-12-26T06:19:54+0100 — COMPLETE by main-agent@ai-maestro-janitor. An idle session received the keep-going resume and continued working. The stricter wording of the named check (owner typing in another pane at that moment) was not established; that part rests on the per-pane presence code. In the mods branch the nudge is scripts/dispatch.py:4027, deferring to the nudge mod at :4012. Board review of 2026-12-26, confirmed by a second agent..

## STATE

2026-10-06 (superseded by the line below): design with the advisor.
2026-10-06: ROOT CAUSE found by the advisor and verified in dispatch.log: the wake already exists (_phase_keep_going_nudge, dispatch.py ~3767-3972) but its user-idle check read the machine-global presence file, which a prompt in ANY session bumps, so every session's nudge was muted while the owner typed anywhere (2530 "keep-going: suppressed (user active" lines; all five quiet fires of the 29 min idle). Fixed in 79255d6e: both presence readers use the per-pane file when a pane key resolves (absent = idle, no global fallback), global only with no pane id. No new detector, no heartbeat-rule change, no new token. NEXT ACTION: none on code. NAMED LIVE CHECK after the release carrying 79255d6e: with the owner typing in another pane, an idle session whose last reply ended on a question gets [janitor-resume] within two fires and dispatch.log shows a keep-going line without "suppressed (user active"; also check one session in another project and note any nudge onto a card it does not own.
2026-10-06: shipped in v3.7.5 (carries 79255d6e). The owner was told of the same-project collision risk (TRDD-LH84WTL5) before publishing and had not replied; the release went out on the standing "publish as soon as possible" instruction for the resume problem. Caveat for the live check: task-notification turns count as user presence (the hook filters only [janitor-...] prompts), so a session whose background agents keep reporting will still log "suppressed (user active"; run the check in a quiet session in another pane (e.g. the WEBDESIGN or ORCHESTRATOR agent session) while the owner types elsewhere.
2026-10-07 live check (a worker's read of the logs, not re-read by the main agent): verdict: NOT PROVEN for the named live check, so the card stays in testing. R2 (per-pane presence, no global fallback) PROVEN in code: installed 3.8.2 scripts/dispatch.py:3686-3712 _presence_last_input_epoch reads only the per-pane file when a pane key resolves; fix 79255d6e is in tag v3.7.5 (and v3.8.0, v3.8.1); version-update.log:341 '[2026-10-06T19:39:43+0200] [s:74eb4890] state: running=3.7.5 latest_installed=3.7.5 latest_published=3.7.5'. R3 first half (the cross-pane mute is gone for idle panes) PROVEN: keep-going lines before/after 2026-10-06T19:33 split by 'user active' in other projects: CLAUDE-PLUGIN-VALIDATION pre user=1377 other=133, post user=8 other=79; llm-externalizer pre user=2755 other=362, post user=6 other=82; EMASOFT-ASSISTANT-MANAGER pre user=1757 other=204, post user=2 other=84; 8 other projects have 0 post-window lines. Discriminating pair: other project [2026-10-07T04:05:36+0200] [s:67043313] keep-going: suppressed (no pending agents, no dev/todo card) while this project logged [2026-10-07T04:04:45+0200] [s:932fc367] keep-going: suppressed (user active 235s ago), with the owner's typing bumping the machine-wide user-presence.json meanwhile; under the old global reader the other session would also have logged 'user active'. This project has 2626 'suppressed (user active' lines (the STATE count of 2530 grew), all after 19:33 from the owner's active panes. R1/R3 second half (a [janitor-resume] reaching an idle session) NOT YET OBSERVABLE; no nudge is logged anywhere because the emit path writes no log line (see the new card that tracks it), so the evidence must come from the session transcript. R4 gate PROVEN, nudge onto a foreign card NOT YET OBSERVABLE; R5 (task-notification turns count as presence) not tested. Not verified: any transcript, and whether session 67043313 ran 3.7.5 or later. Still waits on: one idle session (more than 600 s, in a pane the owner is not typing in) with a workable dev or todo card or a stale pending agent receiving [janitor-resume] within two fires, confirmed from that session's transcript or from a log line on the emit branch.
2026-10-07: the missing log line is tracked on TRDD-VP4UJ947.
2026-10-11 01:24. CORRECTION: the earlier line NO DETECT POSSIBLE, receipt not logged, is too strong. The daemon log records each injection attempt: 120 resume-wake FIRE-FAILED and 24 FIRED lines (recounted by the main session today over global-state/daemon.log*). What is still not recorded is whether the session then acted, and whether it was idle with the owner away. FIRE-FAILED there means any outcome that is not DONE, a policy refusal included (TRDD-C0RSMPRG). Stays in testing.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: 79255d6e is in v3.13.4, and _presence_last_input_epoch there reads only the per-pane file when a pane key resolves. dispatch.log has 'nudge emitted' at 12-07 20:35:19, and transcript 0882d678 receives [janitor-resume] at 20:35:34 and resumes work; the log tags the session 3b31a48a, so the match is by time. The stricter check the why left open is also met: history.jsonl shows human prompts typed in three other projects at 20:25:00, 20:32:06 and 20:34:48, the last 31 s before the nudge. On W, dispatch.py only adds a 120 s deferral to the nudge mod.

## Acceptance

- [x] A quiet session with work in flight is re-engaged: dispatch.log 2026-12-07T20:35:19 plus the transcript reply at 20:35:41
- [x] Another pane's typing no longer mutes it: scripts/dispatch.py _presence_last_input_epoch (:3666) reads only the per-pane file
