---
trdd-id: Y7Q6KESF
title: split-mem-atom cannot divide an oversized atom written on one physical line, so split abstains forever
column: todo
status: tasked
created: 2026-11-26T21:14:57+0100
updated: 2026-11-26T21:14:57+0100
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
approval-datetime: 2026-11-26T21:14:57+0100
---

# split-mem-atom cannot divide an oversized atom written on one physical line, so split abstains forever

Observed 2026-11-26: the janitor-memory-split chore found no page over the 36000-byte cap and took the atom branch; the oversized atom ATOM-WVHB-8CAJ is one physical line, and split-mem-atom divides only at line boundaries, so the chore abstained (outcome noop reason=failed). Report: reports_dev/janitor-memory-subconscious-agent/20261126_211243+0100-split-project.md. Every later split dispatch will hit the same atom and abstain again.

## Acceptance
- [ ] split-mem-atom can divide a one-line atom at sentence boundaries, or the split candidate step skips atoms it cannot divide and reports them once
- [ ] a memgrep test covers a one-line oversized atom
- [ ] ATOM-WVHB-8CAJ is split or explicitly excluded

## Approval log

- 2026-11-26T21:14:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
