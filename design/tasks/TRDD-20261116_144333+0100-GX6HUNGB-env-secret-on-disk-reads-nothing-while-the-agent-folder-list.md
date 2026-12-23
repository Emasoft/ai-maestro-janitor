---
trdd-id: GX6HUNGB
title: env-secret-on-disk reads nothing while the agent-folder listing overruns its 30 s share
column: dev
status: tasked
created: 2026-11-16T14:43:33+0100
updated: 2026-12-23T04:31:46+0100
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
approval-datetime: 2026-11-16T14:43:33+0100
---

# env-secret-on-disk reads nothing while the agent-folder listing overruns its 30 s share

## Problem
- 2026-11-16T14:41:31+0100, the first scheduled pass after release 3.9.8 on the development checkout: the listing of the agent folders took 30.2 s, over LISTING_BUDGET_S (30 s), so the pass read 0 files and kept the covered range; the trash tier read 23,504 files in 15.0 s; 46.2 s in total.
- The pass at 13:28:03 the same day listed in 23.9 s with 654,199 files left for later passes, and it already counted both full scratch copies of the repo (about 199,000 files each): reports_dev/zanq1qw0/mutation (created 10:33:52) and reports_dev/zanq1qw0/schedule (created 12:28:07). The rise from 23.9 s to 30.2 s between the two passes is not measured; load and file-system churn (fseventsd at about 105 percent CPU, the boot disk 98 percent full) are candidates, not findings.
- While the listing overruns, every hourly pass reads nothing, so a fresh leak in an agent folder is never found on this host. Only the once-a-day coverage line and the pass log line (listing cut after 30 s, covered range kept) signal the stall.
- Design constraint from TRDD-ZANQ1QW0: an mtime edge may move only over a complete listing, so a cut listing must not move state.
- Options to weigh: (a) the owner moves or removes the two scratch copies (an owner decision; _dev contents are never deleted by an agent); (b) a listing that resumes across passes from a saved position, which needs a design that keeps the complete-listing rule; (c) a larger listing share inside the 75 s main hard bound; (d) skip known scratch-copy subtrees.
- Related: TRDD-ZANQ1QW0 (archived), TRDD-G14LKPEC, issue 354.
- 2026-11-19, by the orchestrator, unverified unless stated: the detector makes no progress at all on this host. The log line reads "the listing of the agent folders took over 30 s and was cut: no agent-folder file was read this pass and the covered range did not move (TRDD-ZANQ1QW0)". Appended under TRDD-IP23RNLY / PRRD G34.1 instead of a new card.
- 2026-12-23T04:31:39+0100: fix written for janitor#354 in scripts/lib/env_secrets.py and scripts/detectors/env-secret-on-disk.py; tests NOT RUN yet. A pass whose listing is cut now reads what it listed, newest first, moves no edge of the covered range, and the next pass starts at another folder (cut_passes in the state file). Counted in the detector log: 145 of 147 passes from 2026-11-17 to 2026-12-06 were cut and read no agent folder; since 2026-12-07 it was 1 of 74; the pass of 2026-12-23 04:11 listed in 25.2 s of the 30 s budget. Limit: on a tree that never lists in time, old files may wait long. TRDD-CN16DJ3V describes the same defect.

## Approval log

- 2026-11-16T14:43:33+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
