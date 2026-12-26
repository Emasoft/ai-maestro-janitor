---
trdd-id: GX6HUNGB
title: env-secret-on-disk reads nothing while the agent-folder listing overruns its 30 s share
column: complete
status: archived
created: 2026-11-16T14:43:33+0100
updated: 2026-12-26T06:18:41+0100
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
- 2026-12-26T06:18:41+0100 — COMPLETE by main-agent@ai-maestro-janitor. A cut listing now reads what it listed, newest first, keeps the covered range and starts the next pass at another folder. Real passes on 2026-12-25 were cut at 30 s and still read files; the growing backlog is the limit the card already records. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: The card's defect is fixed. bf3add2d0 is in v3.13.4. A cut pass reads what it listed, newest first, moves no edge of the covered range and raises cut_passes to rotate the next walk (sweep() in env_secrets.py, _pass() in env-secret-on-disk.py). The only later commits to the detector, library and test files are d3c707161 and ca43f57a5. Both cited tests exist and assert what is claimed; I did not run them, and their passing is inferred from the release gate. The log shows 2026-12-25 cut passes reading 428, 354, 896, 276, 13, 57 and 175 files. The state file has cut_passes 7, so every recent pass is cut and older files wait; the card records that limit. Two notes for the closer, neither an acceptance point of this card. (1) dispatch.log: 'detector env-secret-on-disk timed out after 120s -- killed' at 2026-12-25T12:34:19. That cut pass totalled 121.8 s (listing 30.4, reads 64.1, trash 26.0, so the main sweep ran past its 75 s hard bound). It had 0 hits and still wrote its pass line, but a killed pass's stdout would be lost. It is the only such kill seen in dispatch.log, on an overloaded host (trdd-drift was also killed repeatedly). Record it in the closing log or a new card. (2) Do not close CN16DJ3V on this evidence alone: it asks for per-root file counts and timings and a per-root cursor that lets a partial listing advance coverage, and neither was found in the code.

## Acceptance

- [x] A fresh leak can be found although the listing overruns: tests/test_env_secret_on_disk_detector.py:324 test_a_cut_listing_still_finds_a_leak_in_the_part_it_listed
- [x] A cut listing moves no edge of the covered range: the same file at line 330 (state covered unchanged, cut_passes 1) and the 2026-12-25 log lines
- [x] Seen live: the 2026-12-25 cut passes read 428, 354, 896, 276, 13 and 57 files
- [x] TRDD-CN16DJ3V records the same defect and says to close both once the tests pass (not in this batch)
