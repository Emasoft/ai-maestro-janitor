---
trdd-id: X0M029N7
title: Janitor recognises LOCAL TRDDs by the _localscope.md file-name suffix as well as by LOCAL root
column: todo
status: tasked
created: 2026-11-28T04:46:02+0100
updated: 2026-11-28T04:46:02+0100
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
approval-datetime: 2026-11-28T04:46:02+0100
---

# Janitor recognises LOCAL TRDDs by the _localscope.md file-name suffix as well as by LOCAL root

USER rule 2026-11-28, recorded verbatim on 3-pillars TRDD-HTWXJ3HD and relayed by the 3-pillars-tasks-management session (implemented there in 3d6a504, c1e913c, 2a3f2d6, 40193ce, not yet pushed): "A TRDD is LOCAL when it lies in a LOCAL root OR its file name ends in `_localscope.md` (USER, 2026-11-28); every LOCAL TRDD name ends in it." Suffixed cards may sit inside the project design/ tree and are gitignored (`**/design/**/*_localscope.md`).

The janitor copy of rules/trdd-design-tasks.md says scope is the path, and its detectors (trdd-drift, trdd-state-reconciliation, anything that lists LOCAL cards or derives scope from the path, trdd_common.trdd_files) read only the LOCAL roots, so a suffixed card under design/ reads as PROJECT here.

## Acceptance
- [ ] janitor scope classification treats a *_localscope.md name as LOCAL wherever it lies, with a test
- [ ] shipped rules/trdd-design-tasks.md matches the 3-pillars text once it is pushed
- [ ] no janitor detector reports a suffixed LOCAL card as a PROJECT card

## Approval log

- 2026-11-28T04:46:02+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
