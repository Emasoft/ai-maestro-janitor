---
trdd-id: MVNCC6VU
title: Detector for orphan slug directories under the Claude projects dir that match no project
column: todo
status: tasked
created: 2026-12-04T04:08:55+0100
updated: 2026-12-04T04:08:55+0100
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
approval-datetime: 2026-12-04T04:08:55+0100
---

# Detector for orphan slug directories under the Claude projects dir that match no project

Source: NEEDS-TRDD line in reports_dev/ticket-evaluator/T-LK6T8FXZ.md (background ticket evaluator, 2026-12-04). Ticket T-LK6T8FXZ (memgrep LOCAL scope follows the shell cwd and mints a bogus slug root) was closed superseded by TRDD-PDN00SEB; PDN00SEB CONSTRAINTS says a detector for slug directories that match no project is a SEPARATE card. This is that card.

Problem: when memgrep or scripts/lib/memory_scopes.py resolves the LOCAL scope from a raw cwd, a slug directory is created under ~/.claude/projects/ that corresponds to no real project (by the evaluator report, one such directory still exists on the reporting machine, slugged from a path that itself lies under the projects dir). Nothing reports these, so memory written there is stranded.

Wanted: a janitor detector that lists slug directories under the Claude projects dir holding a memory/ folder whose decoded path is not an existing directory, or lies under the projects dir itself, and records one finding per directory in the findings ledger. It reports only: it never deletes or moves a memory store (janitor-footprint rule). Remedy for a found directory is a separate decision (relocate the notes through memgrep verbs).

Open before dev: slug decoding is lossy (a dash may be a path separator or a literal dash), so the detector must not flag a slug whose path merely cannot be decoded unambiguously; verify the decoding rule against memory_scopes.py first. Related: TRDD-PDN00SEB (the source fix, waits on an owner choice of options A-D), TRDD-JM1U649N.

## Approval log

- 2026-12-04T04:08:55+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
