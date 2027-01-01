---
trdd-id: LAANID8O
title: Secret shield skips tokens that are already masked by more than half instead of loosening its patterns
column: blocked
status: tasked
created: 2026-12-17T21:54:35+0100
updated: 2026-12-27T17:32:49+0100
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
approval-datetime: 2026-12-17T21:54:35+0100
blocked-by: [RYFF7ZZR]
pre-block-column: todo
---

# Secret shield skips tokens that are already masked by more than half instead of loosening its patterns

## Owner order (2026-12-17, verbatim on card S6GX1DHN, Owner decisions)
The pattern loosening of issue 410 must not be done where a secret could be missed. False positives are reduced by better patterns and a heuristic. A token or key truncated or ellipsed for more than 50 percent of its original length is already redacted and is not a secret to redact again, like a card number that shows only its last four digits.

## Rules for the change
- The shield never gets weaker on a real secret. A full key, a key with a short mask, and a key whose visible part is 50 percent or more of the token stay flagged.
- The heuristic applies only to the matched token itself: a mask run (an ellipsis character, three dots, stars, x or X runs, or a bullet run) inside the token that covers more than 50 percent of its total length.
- Every new rule has a test that fails when the rule is removed, plus tests that real secrets in the same shapes are still caught. A mutation check proves it.
- The held loosening in the stash is dropped once this lands. It is not committed.
- One shared runtime library is still the order of card RYFF7ZZR, so the rule is written where that library can take it.

## Evidence
Issue 410 and its tests. Worker report path will be added here.

## Approval log

- 2026-12-17T21:54:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T17:32:35+0100 by main-agent@ai-maestro-janitor: waits for TRDD-RYFF7ZZR: the owner ordered one shared library, so the rule is not written into the copy of the janitor a second time.
- 2026-12-27T17:32:49+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for the shared shield library

## Acceptance

- [ ] A provider token or key of which more than half is masked (stars, x runs, bullets, an ellipsis character or three dots) stays as it is, in the copy of the shield that the janitor runs. By the report of a reading agent the library rule covers assignment values only: provider tokens and keys cut with an ellipsis stay hidden there
- [ ] The owner has said which ruling holds for keys cut with an ellipsis: the order of 2026-12-17 on this card, or the one of 2026-12-22 that the library session reports
- [ ] A full key, a key with a short mask, and a key with half or more of it visible are still hidden, each with a test that fails when the rule is taken out
- [ ] The loosening held back for issue 410 is not in any released version. Whether the stash that holds it can go is asked of the owner, never done alone
