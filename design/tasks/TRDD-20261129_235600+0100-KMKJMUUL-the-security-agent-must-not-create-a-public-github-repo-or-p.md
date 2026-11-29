---
trdd-id: KMKJMUUL
title: The security agent must not create a public GitHub repo or push without asking
column: todo
status: tasked
created: 2026-11-29T23:56:00+0100
updated: 2026-11-29T23:56:00+0100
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
approval-datetime: 2026-11-29T23:56:00+0100
---

# The security agent must not create a public GitHub repo or push without asking

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding G-2).

agents/janitor-security-agent.md:37 lists the WORKFLOW-CREATE domain; skills/janitor-github-workflow-create/SKILL.md:25 step 2 creates a public repo and pushes when none exists, an outward-facing irreversible act and a CI-model choice (PRRD G35.1). No automatic path names the domain. Fix: remove the domain from the agent; in the skill ask for visibility (default private) and confirm before any push.

## Approval log

- 2026-11-29T23:56:00+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
