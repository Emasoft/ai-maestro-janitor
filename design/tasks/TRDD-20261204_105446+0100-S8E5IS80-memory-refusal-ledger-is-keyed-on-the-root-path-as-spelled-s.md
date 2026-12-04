---
trdd-id: S8E5IS80
title: Memory refusal ledger is keyed on the root path as spelled so a symlinked spelling gets a second ledger
column: todo
status: tasked
created: 2026-12-04T10:54:46+0100
updated: 2026-12-04T10:54:46+0100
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
approval-datetime: 2026-12-04T10:54:46+0100
parent-trdd: 2LQSWNHW
---

# Memory refusal ledger is keyed on the root path as spelled so a symlinked spelling gets a second ledger

## Defect

scripts/lib/memory_refusals.py::_ledger_path (62-69) names the ledger file from sha256 of str(root). The same memory folder reached through two spellings (a volume path and a home-folder symlink to it) hashes to two names, so a refusal recorded under one spelling is not seen under the other and the chore is dispatched again.

## Evidence (2026-12-04, main session)

- sha256 prefix of the volume spelling of this repository's PROJECT memory root is 0b281ace6d67; of the spelling through the home-folder Code symlink it is 8123fc866f05. Both files exist in the plugin-data global-state folder: memory-maint-relocate-PROJECT-8123fc866f05.refusals.json (written 2026-10-05 07:55) and memory-maint-relocate-PROJECT-0b281ace6d67.refusals.json (written 2026-12-04 08:25).
- The 2026-10-05 relocate report's claim line shows the symlink spelling; every later report shows the volume spelling. The 2026-10-06 pass re-judged and re-refused pages the 2026-10-05 pass had refused one day earlier, with no commit to those pages in between.
- That folder holds 15 relocate-PROJECT ledger files. The other 13 were not matched to a root.

## Not checked

- Whether the last-run stamp (memory_settings._stamp_path, said by the docstring to be keyed identically) splits the same way.
- Where the root string comes from on each path (claim step, scheduler, CLI --root) and which of them can still produce the symlink spelling today.
- TRDD-K5F7US68 mentions a symlinked root; it was found by search and not read, so overlap is possible.
- Other chores' ledgers (consolidate, conflict, repair, atomize, enrich, split-atom).

## Fix direction (agent's reading, not decided)

Resolve the root to its real path before hashing, in one place, and decide what happens to records in ledgers written under an old spelling (read both for one TTL, or let them lapse).

## Acceptance

- A unit test records a refusal under one spelling of a symlinked folder and finds it live under the other.
- The stamp path is checked and, if it splits, fixed in the same change or carded.

## Approval log

- 2026-12-04T10:54:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
