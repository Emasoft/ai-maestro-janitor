---
trdd-id: JHEZCK1P
title: Check cloud trust rules for the numeric GitHub repository ids
column: todo
status: tasked
created: 2026-12-24T18:26:06+0100
updated: 2026-12-24T18:26:06+0100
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
approval-datetime: 2026-12-24T18:26:06+0100
---

# Check cloud trust rules for the numeric GitHub repository ids

From the study of a deployment demo project on 2026-12-24 (reports/main-agent, two-projects-studied). An AWS trust policy for GitHub Actions that names the repository only as repo:OWNER/REPO keeps trusting whoever gets that name after a rename or a deleted account, and does not match repositories whose token carries the numeric ids of the owner and of the repository beside their names. lib/secret_rotation_patterns.py already reads these policies for a missing or wide sub rule. Add one finding of low severity: a sub rule with names only. Check the exact token format in the GitHub documentation first; it is known here only from that project.

## Approval log

- 2026-12-24T18:26:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
