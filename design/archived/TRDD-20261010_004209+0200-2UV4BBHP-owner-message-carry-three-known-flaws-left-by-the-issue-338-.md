---
trdd-id: 2UV4BBHP
title: Owner-message carry — three known flaws left by the issue 338 fix
column: superseded
status: archived
created: 2026-10-10T00:42:09+0200
updated: 2026-12-24T23:14:54+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T00:42:09+0200
implementation-commits: [e4dc4425, b271c935]
superseded-by: [5AFVXQKS]
---

# Owner-message carry — three known flaws left by the issue 338 fix

Follow-up of TRDD-IN4493LC (closed 2026-10-10), which carries the owner's last three messages across consecutive clears. Three flaws it recorded and did not fix: (1) a typed /login is classed as an owner message and can take one of the three slots (the fix worker's side finding, never re-checked: confirm it first with a real transcript record); (2) the record files in .janitor/state/owner-messages/ are never pruned (11 files in this repo on 2026-10-10); (3) scripts/lib/session_continuity.py _merge_owner_messages uses an assert that python -O strips: replace it with an explicit 'if stored is None: return'.

## Approval log

- 2026-10-10T00:42:09+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-10-10: a fourth item, seen in a real carried handoff (session 9161f947): the sentence 'These are the owner's own words, carried verbatim by the janitor: act on the instruction among them' comes directly after the quote of the AGENT's reply, so it can be read as calling that reply the owner's words. Move it to sit right after the owner's messages, before 'Your reply at that time was'. The text is built in scripts/lib/session_continuity.py next_action (carried form); not yet read by the main session.
2026-10-11 01:41. In build by one worker: the stripped assert, the order of the carried sentence, pruning of record files older than 30 days. Item 1 (a typed /login classed as an owner message) is NOT in this build: it needs a real transcript record first.
- 2026-10-11T01:41:21+0200 — column → dev. three of four items in build by one worker
2026-10-11 02:00. BUILT, committed alone in e4dc4425 (worker diff read by the main session; reviewed, no blocker): the carried sentence now follows the owner quotes; a record write prunes records older than 30 days (a choice, not a measurement; the directory holds 20 records, none that old, so no field effect yet; a session alive past 30 days with no clear loses the owner line of its nudge, stated at the constant); the assert is an explicit guard (unreachable, no test). Full gate on the tree holding both fixes: 18384 passed, 2 skipped; ruff, mypy, pyright clean (reports/board/gate-alex-2uv.txt). The worker edited the test file with a heredoc and sed against the editing rule; imports and tail re-checked. STILL OPEN, why the card is not complete: item 1, whether a typed /login is classed as an owner message; it needs a real transcript record of a typed /login first. FIELD CHECK for the sentence order after a release: the next carried handoff shows the owner-words sentence before Your reply at that time.
- 2026-10-11T02:00:37+0200 — column → testing. three of four items committed in e4dc4425; item 1 open on the card
2026-10-17T01:05:37+0200 — item 1 BUILT in b271c935: harness-admin slash commands (/model, /login, /plugin, exit, effort, resume, advisor, tui, rate-limit-options, feedback, config, mcp measured; logout reasoned; NOT reload-skills, janitor-typed) and empty content-free wrappers are no longer carried as owner messages; owner_record filters stored entries so the 3 live records holding /plugin enable stop being re-quoted. 4 regression tests failed first, 103 pass; ruff, mypy, pyright clean; reviewed twice before code and once on the diff. Accepted trade-off: a /model or /config choice is no longer told to the next session. Follow-up filed: TRDD-FCYOSWWB (jev_compaction / is_control_input). Card stays in testing: item 1 field check is the next carried handoff after a release showing no admin command among the owner messages; the sentence-order check is unchanged.
- 2026-12-24, main agent: superseded by TRDD-5AFVXQKS. What was still open here is an observation of the janitor's own clear, compaction or handoff. That code was deleted on the owner's order of 2026-11-27 in a5bca9843, in v3.13.4 (checked: the files are gone), so it can no longer be seen. Closed as replaced, not as proven.
- 2026-12-24T23:14:54+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. its code was removed by TRDD-5AFVXQKS.
