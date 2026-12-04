---
trdd-id: R0PHE058
title: Reject newly introduced downward memory links before content writes
column: todo
status: tasked
created: 2026-11-30T04:41:06+0100
updated: 2026-12-04T05:16:45+0100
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
approval-datetime: 2026-11-30T04:41:06+0100
relevant-rules: [34.1]
---

# Reject newly introduced downward memory links before content writes

Tracks https://github.com/Emasoft/ai-maestro-janitor/issues/398 under PRRD G34.1. Make content-write preflight enforce the same downward-scope restriction as lint. Check new, replace and update paths. Preserve valid upward links, same-scope reciprocity and the ability to repair old pages. Acceptance requires a focused rejection test with synthetic, isolated memory roots, plus a positive control.

## Approval log

- 2026-11-30T04:41:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## State 2026-12-04

2026-12-04 05:06 (main agent): this card sat untracked since 2026-11-30 and was labelled not-mine in session summaries; that label was wrong by the evidence found today: the main session transcript holds the trddgrep new call for this title and fastedit calls on pre_write.rs (transcript line counts only, text not read). Uncommitted work in the main checkout that matches this card, content NOT reviewed and tests NOT run: staged scripts/lib/memory_content_precheck.py (+20 -3) and tests/test_memory_candidates_cli.py (+45), last written 2026-12-01 08:23 and 04:33; unstaged scripts/memgrep/src/memory.rs and scripts/memgrep/src/pre_write.rs (367 insertions, 35 deletions together), last written 2026-12-01 04:37 and 04:38. Whether all four files belong to this card is not established. NEXT: read both diffs whole, split by card, commit what is sound; no memgrep build from the dirty tree until then.
2026-12-04 05:16 CORRECTION to the line above and to the message of commit 5513293e: the two STAGED files do NOT belong to this card. Their staged diff, read whole by the main agent (95 lines), makes atomize_defect and enrich_pages skip merge tombstones (is_merge_tombstone) and adds test_atomize_ignores_merge_tombstone and test_enrich_ignores_merge_tombstones_in_scheduler_and_cli; nothing in it concerns downward links. Their owning card or ticket and their writer are not identified; lineage candidate: commits 3c83badd4 and b89c7ab02 of ticket T-69GF2ZXV. They must not be committed under this card. Only scripts/memgrep/src/memory.rs and scripts/memgrep/src/pre_write.rs remain candidates for this card, by a review lead (a function named refuse_introduced_downward_links), not yet read by the main agent. The claim that this session wrote any of the four files rests on transcript line counts that cannot tell an edit from a read; treat the writer as unknown. This section should become the STATE head block when the card is pulled.
