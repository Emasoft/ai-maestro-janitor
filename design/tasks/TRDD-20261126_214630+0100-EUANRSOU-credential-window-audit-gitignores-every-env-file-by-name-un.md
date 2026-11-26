---
trdd-id: EUANRSOU
title: credential-window-audit gitignores every .env* file by name, untracking committed templates such as .env.example
column: todo
status: tasked
created: 2026-11-26T21:46:30+0100
updated: 2026-11-26T21:46:30+0100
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
approval-datetime: 2026-11-26T21:46:30+0100
---

# credential-window-audit gitignores every .env* file by name, untracking committed templates such as .env.example

Owner question 2026-11-26 (verbatim): "i'm not sure why some files are going to be added to gitignore just becaude they looks like secrets. investigate."

Found: skills/janitor-credential-window-audit/SKILL.md, remediation for the finding class ".env* not in .gitignore", tells the security agent to append the pattern .env* to .gitignore and git rm --cached any tracked match. The decision is by file NAME only. .env* also matches templates that are meant to be committed and hold no secret (.env.example, .env.sample, .env.template, .env.dist), so the auto-fix untracks them and every new clone loses its configuration template.

Fix: ignore only real env files (.env, .env.local, .env.*.local, or each named file the scan found) and add negations for template names (!.env.example and the others); never git rm --cached a template; decide on content, not name, when a tracked .env-like file holds no credential (the shield scan can say).

## Acceptance
- [ ] remediation text and any script implementing it spare template names
- [ ] a test or worked example shows .env.example stays tracked while .env is ignored
- [ ] the security agent's report names each file it untracked and why

## Approval log

- 2026-11-26T21:46:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
