---
trdd-id: 55NZ3T47
title: Hung janitor ticket sessions pile up because an expired slot never stops its session
column: todo
status: tasked
created: 2026-12-22T14:31:47+0100
updated: 2026-12-22T15:32:23+0100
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
approval-datetime: 2026-12-22T14:31:47+0100
---

# Hung janitor ticket sessions pile up because an expired slot never stops its session

Found 2026-12-22. claude agents --json listed nine live janitor-T sessions, the oldest 27 h old, while MAX_CONCURRENT is 1. Cause, read in scripts/lib/bg_launch.py launch(): a session older than SLOT_MAX_AGE_S (3 h) stops counting toward the cap and is never stopped, so every hang adds one more session, up to 8 a day. daemon.log records the dropped slots. Three of the nine were measured at 0.9 to 2.9 percent CPU, so they are not shown to be the cause of the host overload; they still hold memory and one launch each. The process reaper leaves parked blocked sessions alone by design (TRDD-JM1U649N). To find first: why the sessions hang. Then decide how the launcher treats a hung session: stop only a session it started itself, only after its transcript shows no progress, and never one holding uncommitted work; until then a hang must block or alert, not silently open another slot.

## Approval log

- 2026-12-22T14:31:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22 finding: eight of the nine transcripts hold no assistant entry and the ninth (T-1G72VITX) holds one, while the seven ticket sessions launched on 2026-12-20 that were compared hold 7 to 23. So the ticket queue has done no work since the first hang, launched 2026-12-21 at about 11:37. The end of the one transcript read (T-N595EMRS) shows only session records and notices that a ui.render hook of two plugins ran past its 30 s budget. Lead, not proven: startup hooks or mods on an overloaded host. Useful signal for the launcher: a session with no assistant entry has done no model work.
2026-12-22T15:23 correction: at this recount T-S53TDZRE holds 2 assistant entries (0 at about 14:31) and its transcript grew and was written at 15:22, so it is progressing about a day after launch. The other eight transcripts have the same size as at about 14:30; T-1G72VITX still holds 1 entry and the other seven hold 0. Their file times moved by about an hour with no growth, so a file time is not a progress signal; size or entry count is. Hung at startup is therefore not proven: extremely slow startup on an overloaded host fits too. The launcher must not treat age alone as a hang.
2026-12-22 about 15:27 (harness measurement): T-7UFOC5BB now holds 2 assistant entries and T-S53TDZRE 3, so two sessions have started after many hours; T-1G72VITX holds 1 and six hold 0. More evidence for slow startup under load. The launcher is still unfixed: a slot frees after 3 h and up to 8 launches a day continue, so the pile can grow. Proposed first fix: while an earlier session is alive and unfinished, launch no new one, and raise one finding when that lasts more than 3 h; do not launch at all while the host is above the load limit.
2026-12-22 gap in the proposed fix above: two older sessions (T-RVZX688P, T-0R4PS5KD) are listed as blocked with no pid, a state _FINISHED_STATES does not count as finished, so waiting for every unfinished session would stop the queue for good. The fix must count only sessions with a live pid that are not blocked, and needs an upper bound after which a session with no new transcript entry gives up the slot and raises a finding. Until that bound is chosen, do not implement the wait alone.
