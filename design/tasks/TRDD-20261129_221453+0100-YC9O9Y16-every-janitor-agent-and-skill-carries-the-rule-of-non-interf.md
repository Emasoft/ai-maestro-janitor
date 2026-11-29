---
trdd-id: YC9O9Y16
title: Every janitor agent and skill carries the rule of non-interference
column: backburner
status: tasked
created: 2026-11-29T22:14:53+0100
updated: 2026-11-29T22:20:19+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: docs
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T22:14:53+0100
---

# Every janitor agent and skill carries the rule of non-interference

Owner rule of 2026-11-29 (recorded verbatim as a golden PRRD rule, number 35): the janitor never takes design or development decisions; it writes only maintenance chores, formatting fixes, security or secret redaction or quarantine, dependency updates, standard config entries and predefined rulesets; when it must fill a decision or design void it asks the main agent first by SendMessage. Work: put the rule, with its PRRD citation, into every janitor agent definition (agents/*.md) and the procedure skills those agents load (janitor-support-work-ticket, the security and memory chore skills, and the worktree review skill when it exists); add a test that every agents/*.md cites the rule; review each existing chore that writes to a user project against the rule and list any that decides instead of asking.

## Approval log

- 2026-11-29T22:14:53+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Related

- TRDD-3Q2S97DT phase C: the new agents/janitor-worktree-agent.md and skill janitor-worktree-review must cite golden rule G35.1 too.
- Scope (owner, 2026-11-29, golden rule G36.1): G35.1 binds the janitor plugin, its machinery, subagents and background agents, not the main agent that develops the plugin; every agent file citing G35.1 must also say this.
