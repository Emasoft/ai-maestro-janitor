---
trdd-id: SGC53HK2
title: Janitor marks findings HUMAN-ONLY instead of deciding itself, contradicting its unattended-continuity purpose
column: todo
status: tasked
created: 2026-12-03T17:32:02+0100
updated: 2026-12-04T01:44:35+0100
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
approval-datetime: 2026-12-03T17:32:02+0100
---

# Janitor marks findings HUMAN-ONLY instead of deciding itself, contradicting its unattended-continuity purpose

Owner, 2026-12-03 (verbatim): "why the janitor always open tickets saying that they need an human? the janitor exists to ensure continuity when the human is away and the agents are working unsupervised!! by definition it should not require human intervention but it should decide by itself!"

Writers of actor=human (measured 2026-12-03): daemon.py FLEET-DECLINE-STALL (recovery declined because the pane input field holds unsent text), dispatch.py iTerm automation alarm (macOS TCC toggle), hook-timeout-scan.py HOOK-001 for a hook the janitor does not ship, repo-state.py REPO-OUTSIDE-PUBLISH (commits not in a release). ledger-to-card.py files each as a LEDGER-003 needs-human card.

Plan: replace each with an autonomous remedy where one exists; keep human-only only where no software path exists (the TCC grant), and there record it once, never re-ticket.

## Approval log

- 2026-12-03T17:32:02+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-04 — owner order recorded on TRDD-JM1U649N: needs_human tickets go to a background evaluator agent instead of the human. This card's actor=human writers are the input side of that work.
2026-12-04 correction: the inventory also misses REPO-RELEASE-GAP (repo-state.py, listed in ledger-to-card _HUMAN_ONLY_CODES). HOOK-001 for a foreign hook was already on this card; an earlier note saying it was missing was wrong.
