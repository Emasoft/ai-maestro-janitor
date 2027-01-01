---
trdd-id: DZ5YCLSC
title: memgrep write gate refuses an atom id already on another page of the scope
column: complete
status: archived
created: 2026-11-29T17:51:43+0100
updated: 2026-12-26T21:31:00+0100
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
approval-datetime: 2026-11-29T17:51:43+0100
---

# memgrep write gate refuses an atom id already on another page of the scope

Source: janitor#380. Defect: scripts/memgrep/src/pre_write.rs refuse_cross_page_duplicate_ids (lines 192-258) builds old_pages and pages_per_id only from the pages in the write batch, so a single-page write never sees an id that lives on a page outside the batch; only memgrep lint reports the duplicate afterwards. Fix: in prepare_batch_gated scan the owning scope root for other pages and refuse any id the batch mints that already exists outside the batch, naming id and page; keep inherited duplicates repairable (same floor rule as lines 226-231); unit test in pre_write.rs; update the TRDD-XI10BA5D boundary note. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T21:31:00+0100 — COMPLETE by main-agent@ai-maestro-janitor. released in v3.13.4; the note on XI10BA5D was the last step.

## Acceptance

- [x] The gate looks at the other pages of the scope and names the id and the page: refuse_reused_corpus_ids in pre_write.rs, commit 9eac2966d, in v3.13.4
- [x] A duplicate that already exists stays editable: only newly made ids are checked
- [x] Unit test: gate_refuses_an_id_that_already_lives_on_another_page
- [x] The boundary note on TRDD-XI10BA5D is updated (2026-12-26)
