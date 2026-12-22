---
trdd-id: WKBE4X3F
title: Fix every issue open on the GitHub repo
column: dev
status: tasked
created: 2026-12-22T23:46:45+0100
updated: 2026-12-23T00:25:04+0100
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
approval-datetime: 2026-12-22T23:46:45+0100
---

# Fix every issue open on the GitHub repo

OWNER 2026-12-22 (verbatim): 'read the issues still open on the github repo. fix all of them.' 97 open issues saved on 2026-12-22, comments included. Step 1: four workers read all of them and check each against the current code (FIXED, DUPLICATE, REAL, NOT-CODE, UNCLEAR), then group the real ones into work packages that share no file. Step 2: fix by harm: leaked secrets and lost data first, then blocked work, then wasted tokens, then noise; one card per package. Step 3: each issue is closed only with a reply that names the commit and the release that holds it. Needs an owner decision before any change, because the fix would loosen the secret scan: issues 402, 410 and 443. Work happens on release/next-3.13.4 in .claude/worktrees/next-release while 3.13.3 is being released.

## Approval log

- 2026-12-22T23:46:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-23 correction: issue 443 does not loosen the secret scan. It reports a miss (a secret passed as a call argument), so its fix tightens the scan and needs no owner decision. Only 402 and 410 wait for the owner.
