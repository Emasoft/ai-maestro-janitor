---
trdd-id: HZUV1NCX
title: PreToolUse runs six separate uv run hooks per tool call
column: complete
status: archived
created: 2026-12-07T12:36:41+0100
updated: 2026-12-26T06:20:28+0100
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
approval-datetime: 2026-12-07T12:36:41+0100
---

# PreToolUse runs six separate uv run hooks per tool call

GitHub issue Emasoft/ai-maestro-janitor#419. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: hooks/hooks.json PreToolUse: 6 scripts plus token-budget each go through hook-run.sh to uv run. Move to one dispatcher per event and cut janitor-control rewrites. Related TRDD-XFU1ACK1.

## Acceptance
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-23T09:33:44+0100: BUILT on this branch. scripts/hooks/pre-tool-dispatch.py is the only PreToolUse hook and runs the seven guards in one process; hook-run.sh got --only-if TEXT, used by the GitHub thread hook after a Bash call. MEASURED with hook-run.sh and uv, best of 3 to 5 runs, on a busy host: one Bash call 1040 ms CPU before (8 starts), about 207 ms now (158 plus 49). Old and new gave the same decision on 26 payloads, 13 with and 13 without the override options; 684 affected tests pass. SCALE, so nobody oversells it: in one hour with 20 sessions (641 Bash calls) this is 11 CPU minutes before and about 2.5 now, near 1 percent of a 14 core machine; the full CPU of that hour was other work. STILL OPEN from the issue: the frequent rewrites of small files in the janitor control folder (106258 change entries in 3 days on the reporter's machine).
- 2026-12-23T09:33:50+0100 — column → dev. hook part built, control-folder rewrites open
- 2026-12-23T09:47:39+0100: the rest of the issue is decided. The daemon beat during a job goes from 10 s to 30 s (128 daemon tests pass). Measured: 17 file changes in 50 s in the two control folders, 8 of them the beat. The other files are one per chore and each is read by another process, so they stay. Left: close the issue after the release that ships this.
- 2026-12-23T09:48:01+0100 — column → testing. code done, closes with the release
- 2026-12-26T06:20:28+0100 — COMPLETE by main-agent@ai-maestro-janitor. One PreToolUse hook runs the guards in one process, with a regression test, and the issue was closed after 3.13.4. On the mods branch the same guards run inside the mod: hooks/guards/register.ts guardsPreToolUse, composed by hooks/janitor-mods.ts. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix lands with a regression test: scripts/hooks/pre-tool-dispatch.py and tests/test_pre_tool_dispatch.py
Issue closed after the release that ships it: issue 419 CLOSED, its closing comment names 3.13.4
Second agent, by reading only, no tests run by it: Read pre-tool-dispatch.py at v3.13.4: seven guards in one process. hooks.json wires it as the only PreToolUse hook, the daemon tick is 30 s, and the regression test exists. Issue 419 is CLOSED and its closing comment names 3.13.4, so the unticked box is met. On W the same guards run through guardsPreToolUse in hooks/guards/register.ts, composed by hooks/janitor-mods.ts.
