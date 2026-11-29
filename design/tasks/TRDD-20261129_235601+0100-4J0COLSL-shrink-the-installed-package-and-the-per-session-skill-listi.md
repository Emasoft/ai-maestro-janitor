---
trdd-id: 4J0COLSL
title: Shrink the installed package and the per-session skill listing
column: todo
status: tasked
created: 2026-11-29T23:56:01+0100
updated: 2026-11-29T23:56:01+0100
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
approval-datetime: 2026-11-29T23:56:01+0100
---

# Shrink the installed package and the per-session skill listing

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding N2 N3 N5).

the install ships design/ (13 MB), tests/ (13 MB), root CLAUDE.md and .claude/project/memory/ (cache 3.11.1 holds 3021 files, 50 MB); 61 skill descriptions total about 31 KB in every session's listing (person-only skills could set disable-model-invocation true); a Bash call starts 8 uv run hook processes and an Edit 7 (latency unmeasured). Fix: ship runtime files only (release branch or git-subdir source), mark person-only skills, measure hook latency.

## Approval log

- 2026-11-29T23:56:01+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
