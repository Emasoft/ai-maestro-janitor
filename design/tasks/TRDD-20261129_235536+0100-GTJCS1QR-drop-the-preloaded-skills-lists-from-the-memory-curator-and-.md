---
trdd-id: GTJCS1QR
title: Drop the preloaded skills lists from the memory curator and security agents
column: todo
status: tasked
created: 2026-11-29T23:55:36+0100
updated: 2026-11-29T23:55:36+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T23:55:36+0100
---

# Drop the preloaded skills lists from the memory curator and security agents

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S4).

agents/janitor-memory-subconscious-agent.md frontmatter lists 12 skills (about 160 KB, roughly 40k tokens injected per launch) while its description says each launch loads only its chore's skill; agents/janitor-security-agent.md:7 preloads 8 skills (66 KB) while its body (:28-30) says not to load other domains. Fix: remove both skills: lists, keep the Skill tool; the dispatch prompt names the one skill to load.

## Approval log

- 2026-11-29T23:55:36+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
