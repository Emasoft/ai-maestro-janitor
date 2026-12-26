---
trdd-id: WI9N0WYV
title: Decide whether pre_bash_safety is enabled by default
column: cancelled
status: archived
created: 2026-11-16T15:08:57+0100
updated: 2026-12-26T19:32:49+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-16T15:08:57+0100
---

# Decide whether pre_bash_safety is enabled by default

Owner decision, not an implementation task. Whether pre_bash_safety is enabled by default is not decided yet. It was deferred from TRDD-G14LKPEC (env dumps Bash guard, live-value matcher and agent-folder sweep for issue 354). The Deferred line of TRDD-G14LKPEC reads, verbatim:

Deferred, owner decisions: in-place redaction, Rust Aho-Corasick, shield needles (blocked on 2V7OAUPE), saved-login needles (rotator freeze), moving pat/cookie/oauth/bearer/key into the shield (Q6LPJTPO), enabling pre_bash_safety by default.

The owner decides this; no agent changes the default until the owner rules.

## Approval log

- 2026-11-16T15:08:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T19:32:49+0100 — CANCELLED by main-agent@ai-maestro-janitor. no change: the default stays opt-in; the owner may reverse it.

## Decision 2026-12-26

NO CHANGE. pre_bash_safety stays off by default; each user can switch it on.
Decided by the main agent, not by the owner, under the standing orders to decide itself and never to loosen the shield, widen access, spend more or change a default unasked. The owner can reverse it at any time: that would be a new card.
