---
trdd-id: 9LZHQIJD
title: Ticket requests are classified by jev and project changes are refused with a pointer to a TRDD
column: todo
status: tasked
created: 2026-12-07T08:26:30+0100
updated: 2026-12-07T08:33:17+0100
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
approval-datetime: 2026-12-07T08:26:30+0100
parent-trdd: EMCR753E
derived: true
---

# Ticket requests are classified by jev and project changes are refused with a pointer to a TRDD

Derived from TRDD-EMCR753E; the owner's words, scope and limits are in its body and in its section Scope and derived cards.

## Approval log

- 2026-12-07T08:26:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Requirements

- Owner order (TRDD-EMCR753E): a ticket asking for a project change, a project decision or a project code fix is refused, and the main agent writes a TRDD instead. This covers code-raised tickets too: PROJECT-domain kinds such as ledger-finding-project (scripts/lib/tickets.py KIND_REGISTRY) must stop being tickets and become proposal TRDDs or findings for the main agent, decided by code where the kind is code-owned; jev classifies only free-text requests, sent redacted. Overlapping cards to check: Q3SR1ZK2 (jev scoring via llm-ext classify), 5699V04I (jev auth). Done when: no PROJECT-domain ticket can be opened, a test proves each refusal path, and the refusal message names the TRDD route.
