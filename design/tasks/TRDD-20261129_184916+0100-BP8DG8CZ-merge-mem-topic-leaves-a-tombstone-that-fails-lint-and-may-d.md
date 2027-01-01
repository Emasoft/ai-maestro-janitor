---
trdd-id: BP8DG8CZ
title: merge-mem-topic leaves a tombstone that fails lint and may drop the retired page recall phrases
column: todo
status: tasked
created: 2026-11-29T18:49:16+0100
updated: 2026-12-26T21:20:06+0100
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
approval-datetime: 2026-11-29T18:49:16+0100
relevant-rules: [17, 18, 19, 20, 26]
---

# merge-mem-topic leaves a tombstone that fails lint and may drop the retired page recall phrases

## Found 2026-11-29 while verifying TRDD-6YXLIC18
- The tombstone that merge-mem-topic writes has the one-phrase description Merged into <survivor>, and memgrep lint reports page-description-too-few-phrases (WMPAGE-004, floor 4) on it. The unchanged memgrep 0.3.0 does the same, so this is older than TRDD-6YXLIC18.
- The tombstone carries no structural marker: no merged-into, status or redirect field (mem_merge.rs, merge_topic_compute). Lint has no exemption for it (memory.rs, lint_page_text_scoped).
- Not yet verified: whether the survivor's description absorbs the retired page's recall phrases. In the scratch test the survivor description matched its fixture text, but no snapshot was taken before the merge, so absorption is unknown. Rule janitor#331: a page description never shrinks the recall surface.
## Requirements
- Verify first with a merge of two pages whose descriptions hold distinct, known phrases. If the retired phrases are lost, union them into the survivor description (deduplicated) in the same write batch.
- Give the tombstone a structural frontmatter field (for example merged-into: <survivor slug>) and exempt pages carrying it from WMPAGE-004 only when the field names an existing live page and the tombstone holds no atoms; any other page carrying the field still gets WMPAGE-004 plus a finding for the bad marker. Do not pad or copy the old description onto the tombstone: hop-one recall would then land on a dead page.
- Tests for both, in the memgrep crate.
- The structural tombstone marker also lets scripts/memory_md_redirect.py enforce its order (refuse unless the retired page is absent or a tombstone); see TRDD-V4IV9153.
- PRRD rules (subject, then how it applies here): G17.1 wikimem page frontmatter and scope; applies: the tombstone is a page and keeps valid frontmatter. G18.1 the scope field guides indexing and edits; applies: a new merged-into field must not drop scope. G19.1 page identity and copies kept in step; applies: the tombstone keeps its page name (slug) and its publish-globally copies stay in step. G20.1 moving atoms between pages updates both pages together; applies: survivor and tombstone are written in one batch. G26.1 decide from verified facts; applies: absorption of the retired phrases is verified before any fix. Not applicable: G21.1 and G25.1 (they do not govern tombstones or the description lint).

## Approval log

- 2026-11-29T18:49:16+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29 — Found by the main agent while verifying TRDD-6YXLIC18; fixing every found defect is the owner's standing order.
2026-12-26, main-agent@ai-maestro-janitor: copied from the unmerged branch fix/issues-380-388. By reading mem_merge.rs: the page left behind by a merge now has a description of several phrases, so the first finding may be solved; a frontmatter marker such as merged-into is still missing. Whether the surviving page takes over the recall phrases is still unverified.
