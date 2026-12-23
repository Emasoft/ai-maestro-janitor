---
trdd-id: UUAS4BOM
title: A janitor session that waits for a person holds the only slot and tickets starve the memory chores
column: verify_assumptions
status: tasked
created: 2026-12-23T05:21:39+0100
updated: 2026-12-23T05:56:06+0100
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
approval-datetime: 2026-12-23T05:21:39+0100
implementation-commits: [dff6a497f, 206a4cb99, 1262a3d43, 3d2ccffe4]
---

# A janitor session that waits for a person holds the only slot and tickets starve the memory chores

Found on 2026-12-23 while closing TRDD-K5F7US68. In this project no memory chore finished after 2026-12-18 14:56 and seven were still pending, stamped from 2026-12-17 to 2026-12-19. FACTS: (1) every janitor session that claude agents lists from 2026-12-20 to 2026-12-23 was a ticket; a ticket always went first and one slot serves both. (2) scripts/lib/bg_launch.py counted a session in state blocked as running. The docs (agent view) say blocked always means the session needs something from a person, and nobody attends these sessions. T-RVZX688P ended its turn at 11:54 on 2026-12-20 and the next launch came at 14:34, three hours after its own launch, which is the slot age limit. 6 of 18 ticket sessions ended blocked. (3) From 2026-12-21 on the sessions also stood still for about 6 h between two api-request records, the freeze of TRDD-F6LC853D; its recheck setting ships in 3.13.3 and is not proven for these sessions. FIX, tests NOT RUN yet: a blocked session no longer holds the slot but its folder stays protected from the sweep; with a ticket and a chore both due, the lane of the last launch waits. The daily cap of 8 launches and the memory cap of 4 are unchanged. NOT FIXED: T-0RIAFWED, launched 2026-12-23 02:22, was still listed as working at 05:17 with no transcript, so it never started; it held the slot until the age limit. FIELD CHECK after a release: a memory chore is launched while tickets are due, and daemon.log shows no three-hour wait behind a blocked session.

## Approval log

- 2026-12-23T05:21:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-23T05:34:47+0100: CAUSE CORRECTED. The main cause is the order, not the waiting sessions. The daemon has launched memory chores only since 3.12.0 (acb1ae735); 3.11.1 ran on this host until 2026-12-20, so no memory launch could exist before. All 18 sessions launched since then were tickets, because a ticket always went first; when the daily cap of 8 was spent both lanes were deferred, which daemon.log.1 shows as two waiting lines per beat. A read-only run of memory_launch.due_records on this project returns five chores that could launch now. Of the 6 blocked sessions only T-RVZX688P clearly held the slot after its turn had ended; the others were frozen for hours (TRDD-F6LC853D). ADDED: when the two newest sessions both end blocked, the newest keeps the slot until the 3 h age limit, because blocked also covers an expired login and would otherwise start a session at every beat until the cap. OPEN: two beats of 2026-12-22 could not write memory-launched.json in agents-discipline and tldr-code (Operation not permitted); the cause is not known.
- 2026-12-23T05:44:24+0100: THE CAUSE GIVEN ABOVE IS WRONG AS THE MAIN CAUSE, found by the harness review. Counted in the daemon logs: of the 148 ticket-launch beats after 2026-12-22 12:46, 145 logged no launch, no wait and no error, so neither lane asked for anything. At 05:38 today the same scan run from a shell saw 18 projects, tickets due in all four that were checked and memory chores due in 14 of the 18. So the running daemon does not see the projects, or not their state; why is NOT known. Ruled out: the undecodable-output bug (3.13.2 sees the same projects from a shell, also in a bare environment) and a held launch lock (free when checked). LEADS: macOS may refuse the daemon the external drive (its only write errors are Operation not permitted on that drive, and two of its sessions, T-0NMPKQTO and T-N595EMRS, could not write reports there but could write in the home folder; both were also told no such ticket), though the system log shows no refusal; or lsof gives no folder for the processes on a loaded host. Both were dropped in silence. ADDED: a beat that sees no project, or a process without a folder, or a folder the OS refuses, writes one line with those counts. That line decides the cause after the next release. Taking turns and freeing the slot stay in: they matter in the beats that do see projects, but they are not shown to be enough.
- 2026-12-23T05:50:44+0100: POSITION. Cause unknown and intermittent: of the three beats after 2026-12-22 12:46 that logged anything, 22:56 and 23:07 failed to write in two projects and 02:21 launched a ticket, so the daemon sees some projects at times. Evidence for a macOS refusal is weak: the two sessions wrote in their own working folder, which a Claude Code sandbox alone also explains, and the system log was searched for 12 minutes only, with no refusal in it. EVERY beat now logs the projects seen, processes without a folder, folders the OS hides, and state folders it cannot list, plus both early exits. NEXT: read those lines after the release that carries them.
- 2026-12-23T05:50:49+0100 — column → verify_assumptions by main-agent@ai-maestro-janitor. the main cause is unknown; waits for the new log lines
