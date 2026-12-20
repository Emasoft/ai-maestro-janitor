---
trdd-id: 5CL130XL
title: Janitor mod that auto-kills duplicate old janitor processes and zombies like rest-in-pid
column: backburner
status: tasked
created: 2026-12-20T17:27:00+0100
updated: 2026-12-20T17:27:00+0100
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
approval-datetime: 2026-12-20T17:27:00+0100
---

# Janitor mod that auto-kills duplicate old janitor processes and zombies like rest-in-pid

Owner order 2026-12-20 (verbatim): "immediately implement a new chore in the janitor to kill old processes like that or zombie processes of any kind (there is a mod installed that kills zombie processes, but it doesn't do it automatically.. instead the janitor should.. it is called /rest-in-pid .. study it with the mods-expert agent and ask the mods-expert agent to create a mood for the janitor that do the same thing automatically.. one mod that kills both those old duplicate instances of chron/daemon/background processes, and the zombie processes". Spawned a mods-expert agent (background). Safety: kill only provably janitor-owned duplicates and zombies; dry-run and kill switch. Open: the shield wiring gate allows only the nudge modules path; daemon chore is the fallback.

## Approval log

- 2026-12-20T17:27:00+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
