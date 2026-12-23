---
trdd-id: UUAS4BOM
title: A janitor session that waits for a person holds the only slot and tickets starve the memory chores
column: testing
status: tasked
created: 2026-12-23T05:21:39+0100
updated: 2026-12-23T05:21:39+0100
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
---

# A janitor session that waits for a person holds the only slot and tickets starve the memory chores

Found on 2026-12-23 while closing TRDD-K5F7US68. In this project no memory chore finished after 2026-12-18 14:56 and seven were still pending, stamped from 2026-12-17 to 2026-12-19. FACTS: (1) every janitor session that claude agents lists from 2026-12-20 to 2026-12-23 was a ticket; a ticket always went first and one slot serves both. (2) scripts/lib/bg_launch.py counted a session in state blocked as running. The docs (agent view) say blocked always means the session needs something from a person, and nobody attends these sessions. T-RVZX688P ended its turn at 11:54 on 2026-12-20 and the next launch came at 14:34, three hours after its own launch, which is the slot age limit. 6 of 18 ticket sessions ended blocked. (3) From 2026-12-21 on the sessions also stood still for about 6 h between two api-request records, the freeze of TRDD-F6LC853D; its recheck setting ships in 3.13.3 and is not proven for these sessions. FIX, tests NOT RUN yet: a blocked session no longer holds the slot but its folder stays protected from the sweep; with a ticket and a chore both due, the lane of the last launch waits. The daily cap of 8 launches and the memory cap of 4 are unchanged. NOT FIXED: T-0RIAFWED, launched 2026-12-23 02:22, was still listed as working at 05:17 with no transcript, so it never started; it held the slot until the age limit. FIELD CHECK after a release: a memory chore is launched while tickets are due, and daemon.log shows no three-hour wait behind a blocked session.

## Approval log

- 2026-12-23T05:21:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
