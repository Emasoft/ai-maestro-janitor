---
trdd-id: M1TUVX22
title: memory-librarian backlog of real corpus defects behind LEDGER-001 recurrence after the symlink double-count fix
column: backburner
status: tasked
created: 2026-11-27T01:12:47+0100
updated: 2026-11-27T01:12:47+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: audit
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-27T01:12:47+0100
---

# memory-librarian backlog of real corpus defects behind LEDGER-001 recurrence after the symlink double-count fix

Surfaced by janitor ticket T-WPSV73WR (LEDGER-001, producer memory-librarian). The producer false positives (symlinked PROJECT pages counted again under USER) were fixed in scripts/detectors/memory-librarian.py by _owned_note, with tests/test_memory_librarian_symlink_ownership.py. What remains is real content in the memory corpus: USER orphan pages (about 75 raw memgrep lines), one-sided links in USER and PROJECT, USER downward links to PROJECT pages that are not symlinks, and prose or code-span double-bracket examples such as wikilink, target, suppress and TRDD-id that memgrep parses as links. Repair is per-page judgment through memgrep verbs (update-mem-topic, reference-mem-topic) in the memory repair chore, not in the detector. A reciprocal link wired on a USER page that targets a PROJECT page manufactures a downward ERROR (memory ATOM-4H6Y-B9AI). Design question for memgrep: whether a code-spanned double-bracket is a hidden link (WMLINK-003 treats it as one today).

## Approval log

- 2026-11-27T01:12:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
