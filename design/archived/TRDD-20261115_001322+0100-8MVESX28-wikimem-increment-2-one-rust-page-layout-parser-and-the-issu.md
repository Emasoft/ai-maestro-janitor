---
trdd-id: 8MVESX28
title: Wikimem increment 2 one Rust page-layout parser and the issue 289 splice point
column: complete
status: archived
created: 2026-11-15T00:13:22+0100
updated: 2026-12-27T16:24:53+0100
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
approval-datetime: 2026-11-15T00:13:22+0100
parent-trdd: F8EIVTSG
---

# Wikimem increment 2 one Rust page-layout parser and the issue 289 splice point

## STATE

NEXT ACTION: a research worker (2026-11-15) measures, per scope, pages with `## Superseded` above vs below the first link-section heading, reads where `## Superseded` is created (memory.rs:3160-3166, fixers/superseded_move.rs:88), and classifies the seven callers of the earliest boundary by what each inserts (atom, link section, Superseded section) and the insertion point each needs. With that table, write the increment-2 proposal (PROPOSAL FOR ACTION marker), then build.
Open design question: WM-NOTE-07 orders link sections, then Superseded, then Notes. With that order the trailing lint boundary (WM-NOTE-08) is the Notes heading alone on any page with a Superseded section, so an atom in a link section goes unflagged there. If the writers put Superseded above the links, either amend WM-NOTE-07's order or make the trailing walk skip Superseded (which changes lint verdicts and needs an exemption for atoms under it). Decide from the measurement.
2026-11-15 DESIGN FINAL (revision 1, harness review: no blockers; research reports_dev/sonnet-worker/20261115_001638+0100-8mvesx28-research.md): new scripts/memgrep/src/page_layout.rs gets footer_section_line, footer_section_trailing_line, superseded_heading_line, notes_section_line moved UNCHANGED (private ones made pub(crate)) plus NEW layout_boundary = earliest of first link heading, ## Superseded, Notes heading, all on one frontmatter-free body slice. Callers (7 production sites): atoms go to layout_boundary (new-mem-atom memory.rs:3160, migrate-mem-atom dest memory.rs:3278, merge live atoms mem_merge.rs:265, split mem_split.rs:271); merge RETIRED atoms go right after an existing ## Superseded heading (as memory.rs:3233 does), else the unchanged point, routed by memgrep's own atom-status parser; See-also creators (mem_split.rs:115, mem_reference.rs:107) insert at the first link heading when one exists, else layout_boundary; superseded_move fixer and the memory.rs:3233 writer UNCHANGED. Evidence: WMATOM-008 and Python superseded-misplaced fire only on a retired atom above ## Superseded, WMATOM-017 only on retired atoms with no heading, none checks the heading's position vs the links. Moved to increment 3: fixer retarget to the Notes boundary, the trailing lint boundary, the WMATOM-009 blind spot (est. 10 PROJECT and 8 USER atoms). Tests: port the 14 boundary tests (incl. notes_section_line_is_fence_aware memory.rs:13856), layout_boundary units (Superseded above links, below, no links, frontmatter # comment), verb cases (#289 new-mem-atom, merge live and retired with three destination layouts, split, migrate dest, See-also on a Superseded-above page); run only cargo test layout_boundary now (owner TDD exception). Same commit: spec WM-NOTE-08 file:lines, WM-NOTE-07 Today sentence, WM-NOTE-10 re-tag; crate 0.2.0 to 0.3.0. NEXT ACTION: worker builds; main agent verifies, commits, cargo install, checks bare memgrep on a fixture copy.
2026-11-15 BUILT, commit b4509f61 (report reports_dev/sonnet-worker/20261115_003333+0100-8mvesx28-build.md): page_layout.rs with the 4 scanners verified byte-identical to HEAD apart from pub(crate), layout_boundary, link_section_insertion_line, superseded_insertion_line; 7 callers rewired; crate 0.3.0; cargo build and clippy -D warnings clean; cargo test layout_boundary 9 passed, run at load 43 although the brief set 40 (worker put sysctl and the test in one command); the 14 moved tests and the verb-level #289 tests run only at the pre-push suite. Carry to increment 3: the body_start_line doc comment says an unclosed frontmatter allows no splice, but layout_boundary returns None there and callers append at EOF; fix the comment or the behaviour. NEXT ACTION: cargo install --path scripts/memgrep (running), check the bare memgrep (memgrep --version 0.3.0, new-mem-atom on a COPY of a page with ## Superseded above the links lands above it), then move this card to testing and mint the increment-3 card.
2026-11-15 INSTALLED and checked: memgrep 0.3.0 (b4509f6) at ~/.cargo/bin; new-mem-atom on a scratchpad COPY of memory-system-superseded-history.md (## Superseded above the links) put the new atom at line 27, above ## Superseded (line 31); 0.2.0 put it before ## Governed by, inside the retired section. Moved to testing; the pre-push suite runs the 14 moved tests and the verb-level #289 tests. Seen, not this increment: the new atom's ocd/lmd read 2026-11-14 at 00:40 local on 2026-11-15, so memgrep stamps the UTC date.

## Scope (parent TRDD-F8EIVTSG, design D2 and D3, GitHub #289)

One Rust module owns the page layout. Rules from the advisor consult of 2026-11-15:
1. Increment 2 changes splice points, never a lint verdict: move `footer_section_line` and `footer_section_trailing_line` into the new module UNCHANGED, and add the layout boundary (earliest of the first link-section heading, `## Superseded`, the Notes heading) as a NEW function. Frontmatter skipping goes only into the new function. Python copy 3 (memory_content_precheck.py:697-755) stays until increment 3.
2. Each caller moves to the insertion point that fits what it inserts, per the research table; not all seven go to the layout boundary.
3. The two See-also implementations (mem_reference.rs add_see_also_entry, mem_split.rs ensure_see_also_link) stay for increment 4, where link-mem-topics replaces both; check then whether add_see_also_entry's no-op on a link anywhere on the page explains part of the 58 PROJECT and 141 USER one-sided typed edges.
4. Same commit keeps the spec true: re-tag the parts of WM-NOTE-10 that are not increment 2 (Python copy removal is increment 3, the second See-also implementation is increment 4); update WM-NOTE-08 file:lines and WM-NOTE-07's "Today" sentence when the functions move.
5. Tests (TDD exception, filtered cargo test only, check load first): port the 13 boundary cases at memory.rs:13868-13966 onto the new module; add #289 cases for plain new-mem-atom, merge-mem-topic and split-mem-topic, each with `## Superseded` above and below the link sections.
6. Ship: bump the memgrep crate version from 0.2.0; after `cargo install --path scripts/memgrep`, verify with the bare `memgrep` on a fixture copy, never on a live store.
Not blocking this increment, blocking increment 3: D12's 16 PROJECT placeholders vs the dry run's 28 linkless bullets.

## Approval log

- 2026-11-15T00:13:22+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T16:24:53+0100 — COMPLETE by main-agent@ai-maestro-janitor. shipped and checked again on 2026-12-27.

## Acceptance

- [x] One Rust module, page_layout.rs, holds the layout parser and every caller uses it (b4509f61, in origin/main)
- [x] The cases of issue 289 have tests in mem_merge.rs, mem_split.rs, mem_reference.rs and page_layout.rs
- [x] Both leftovers have an owner: the comment of body_start_line is point 4 of TRDD-QAF3N673, the UTC dates have their own card since 2026-12-27
