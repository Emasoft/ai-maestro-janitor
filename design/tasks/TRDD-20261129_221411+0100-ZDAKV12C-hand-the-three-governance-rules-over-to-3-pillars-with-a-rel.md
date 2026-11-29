---
trdd-id: ZDAKV12C
title: Hand the three governance rules over to 3-pillars with a relinquished list
column: todo
status: tasked
created: 2026-11-29T22:14:11+0100
updated: 2026-11-29T22:19:33+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T22:14:11+0100
---

# Hand the three governance rules over to 3-pillars with a relinquished list

The janitor still ships and installs prrd-design-rules.md, trdd-design-tasks.md and universal-kanban.md and their references from its rules folder (true of 3.11.1). The 3-pillars-tasks-management project will own them; its setup mod backs up and replaces files that carry the janitor installed-rule or rule-stamp markers (its step 2, on hold on its card TRDD-8A0PDOEK until a janitor release ships this). Work: stop shipping the three rules and their references; ship a relinquished list so the janitor rules installer and its orphaned-rule sweep leave those files to 3-pillars and never re-install or delete them; verify the claim that the installer re-writes them on every SessionStart (scripts/lib/rules_installer.py should_install) before and after; message the 3-pillars main agent the release version that ships it.

## Approval log

- 2026-11-29T22:14:11+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29T22:19:26+0100 — column → todo by main-agent@ai-maestro-janitor. a peer project is blocked on it

## Acceptance

- [ ] the janitor stops shipping the three rules and ships a relinquished list
- [ ] the 3-pillars main agent is told the janitor version that ships it (its card TRDD-8A0PDOEK waits on that message)
