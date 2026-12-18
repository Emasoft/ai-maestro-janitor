---
trdd-id: D3R3DVFV
title: secret-shield tool.call needs a catch so an error cannot fail open
column: complete
status: archived
created: 2026-11-29T23:55:36+0100
updated: 2026-12-18T14:11:50+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T23:55:36+0100
implementation-commits: [89df3e370, 239e78587]
---

# secret-shield tool.call needs a catch so an error cannot fail open

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S5).

hooks/secret-shield/register.ts:68-106 has no .catch; a throw before next lets a blocked read proceed, a throw after next leaves the tool's own record unredacted. Fix: add a .catch that returns a deny withholding the unscanned result when next.called, otherwise denies for a secret file, else next(e).

## Approval log

- 2026-11-29T23:55:36+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-18T11:36:07+0100 — main-agent ruling under the owner delegation of 2026-12-12 ('decide yourself from now on'); the owner can veto: the catch withholds in every branch and never calls next(e); this overrides the 'else next(e)' wording above (fail closed).
- 2026-12-18T11:44:36+0100 — known cost of withholding in every branch: a shield bug that throws before next refuses every tool call in each session that loads the mod, until the mod is disabled. The owner can veto.
- 2026-12-18T12:27:12+0100 — limits of what landed: the after-next test has no successful output to withhold (its stub throws); and when next(e) rejects for the tool's own reason, the model sees the shield's deny text instead of that error.
- 2026-12-18T14:11:50+0100 — COMPLETE by main-agent@ai-maestro-janitor. catch landed and its tests pass.

## Acceptance

- [x] tool.call has a .catch that withholds in every branch and never calls next; tests pass (secret-shield runner 1375 pass, 0 fail)
