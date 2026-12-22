---
trdd-id: SBA97UCG
title: hook-run.sh retries uv EINTR and fails open only for UserPromptSubmit (GitHub issue 449)
column: testing
status: tasked
created: 2026-12-19T13:32:44+0100
updated: 2026-12-22T13:14:38+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-19T13:32:44+0100
---

# hook-run.sh retries uv EINTR and fails open only for UserPromptSubmit (GitHub issue 449)

## Approval log

- 2026-12-19T13:32:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22: the fix is released in v3.13.0 through v3.13.2 (git tag --contains a5a9e3190). Stays in testing for the field check only: no EINTR launch failure has been observed since, and none can be forced. Unchanged limit: the event match is an unanchored grep over the payload.
2026-12-22 correction to the line above: whether an EINTR launch failure happened since the release was not checked. Only the release state was checked.

## Findings 2026-12-19

GitHub issue 449: uv own launch error Interrupted system call (os error 4) exits 2, the blocking code, so a UserPromptSubmit prompt was dropped. Fixed by a sonnet worker in hooks/hook-run.sh and tests/test_hook_fail_open_guard.py, committed by the worker as 0d0e1bbe4, 412d56c3d, a5a9e3190 (probably the worker, not proven; the commit author is the owner identity). Behaviour read by me in the final script: up to 3 launches when exit is 2 and stderr holds the anchored text; after that exit 0 only when the buffered stdin payload matches the UserPromptSubmit event name; every other event replays the original stdout, stderr and exit 2. I ran the one test file myself: 15 passed. LIMITS: the event match is an unanchored grep over the whole payload (a nested key of that name could match); the tests use a fake uv, never a real harness payload; no backoff between retries; the temp dir is not removed on a signal. NOT in the published 3.12.0. Field check after the next release: a prompt is not dropped on an EINTR launch error.
